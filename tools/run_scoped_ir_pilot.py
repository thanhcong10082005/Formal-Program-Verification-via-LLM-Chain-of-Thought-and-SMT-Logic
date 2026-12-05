"""Evaluate scoped typed IR on unchanged CoTs, quotes and reference cohort."""

import argparse
import ast
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from run_cot_pilot import ALIGNMENT_CHECKS, MODEL, ROOT, passes_alignment, save
from run_narrative_cot_pilot import EXPLICIT_DEAD_STATEMENT
from run_typed_ir_pilot import stage as _stage

from astverifier.baselines.llm import OpenAICompatibleClient, RateLimitedClient
from astverifier.core.claim_ir import symbol_sorts
from astverifier.core.scoped_ir import (
    aggregate,
    catalog,
    compile_bundle,
    verify_obligation,
)

EXTRACT = """Translate frozen CoT excerpts into typed scoped IR. NEVER rewrite the CoT,
fix factual errors, or infer what it ought to say from code. Code identifies program
points, variable sorts and timing ONLY. Preserve false assertions as false ones.
Reply ONLY {"claims":{"original_id":{"obligations":[...]},"other_id":{"unsupported":"specific reason"}}}.
VALID JSON EXAMPLE for quote "x increases by one":
{"claims":{"1":{"obligations":[{"kind":"TRANSITION","evidence":"x increases by one","line":2,"end_line":2,"phase":"POST","predicate":["eq","x",["add",["pre","x"],1]]}]}}}
All operator names MUST be double-quoted JSON strings. Always include evidence
inside EVERY obligation. The following operator grammar is a description,
not valid JSON to copy; never write unquoted [eq,x,y].
Every original ID must appear. Each obligation carries evidence: an EXACT substring
of that ID's quote. Together obligations must capture ALL substantive clauses.
Do not replace a multi-clause quote with one convenient consequence.

Common fields: kind, evidence, line, phase (PRE default), predicate (typed tree).
IR leaves: integer, Boolean or declared variable string. Nodes:
[eq|ne,A,B], [lt|le|gt|ge,A,B], [add|sub|mul,A,B], [div|mod,A,positiveLiteral],
[neg|abs,A], [min|max,A,B,...], [and|or,Bool,Bool,...], [not,Bool], [implies,Bool,Bool].
For POST/TRANSITION, [pre,"x"] reads x frozen at entry; bare x is exit value.
No Python/SMT strings, return pseudo-expression or undeclared names.

Kinds:
STATE: line, phase PRE/POST, predicate. PRE before every visit, POST after exact
single assignment. Not every arbitrary program state. Scope is inputs [-12,12].
Optional assumption is a typed predicate at PRE entry; use ONLY restrictions
explicit in the quoted CoT/full context (e.g. negative inputs). An assumption
requires a reachable witness, so impossible antecedents never prove by vacuity.
Initializations belong after initialization, not every visit of a loop header.
Use a merge PRE point to express facts across ALL branches, e.g. always ok=1.
A branch-specific POST alone cannot express a quote covering both branches.

TRANSITION: line=start_line, end_line, phase=POST, predicate. Choose one exact
region from catalog.regions. PRE is BEFORE start, POST is AFTER end; pre(x) is
frozen before start (not before the final assignment). Can cover contiguous
assignments or entire pure if/else regions. For 'x increments1 and y increments2'
over L12-L13: line12,end_line13,predicate and(eq(x,add(pre(x),1)),eq(y,add(pre(y),2))).
Do not anchor this at L13 alone. Region before/after belongs to the SAME visit.
For 'if guard then change' use TRANSITION on the described branch plus a CONTROL
obligation for the guard and branch relationship. Use assumption guard for whole-if transitions that describe only its true case.
For 'if false skip, m unchanged'
use TRANSITION on the whole if with assumption not(guard), predicate eq(m,pre(m)).
A quote assigning three locals can be one TRANSITION with three equalities.
For a returned variable at a later point prefer STATE if no delta is claimed.

CODE_TEST: line of if/while, PRE, predicate the condition CoT says code TESTS.
CODE_ASSERT: line of assert, PRE, predicate the condition CoT says code ASSERTS.
These mean 'code tests/asserts g', NOT 'g always holds' or 'assert always passes'.
Use STATE separately if the quote ALSO explicitly says g is true/false/pass.
Logical descriptions of what a named condition means can use CODE_TEST.

CONTROL: line=target statement, controller_line, controller_kind IF, branch
body/orelse, effect ENTER/SKIP, predicate=condition CoT says causes that effect.
Optional statement_kind RETURN/ASSERT/ASSIGN/IF/WHILE describes the target type.
ENTER body uses the true condition; ENTER orelse uses its negation; SKIP reverses.
Only immediate statements in an IF arm have this relation. Preserve the CoT's
claimed controller even when AST contradicts it. E.g. CoT falsely describes a
while-else as belonging to an if: encode the claimed IF/orelse relation; DON'T
correct it or mark it unsupported merely because code disagrees. Checker decides.
Do not claim conditional if-else semantics for an actual loop just to match code.

UNREACHABLE: PRE at explicitly claimed dead statement, predicate false. Guard
always false is STATE not(guard), not a dead guard line. 'never triggered' assert
can mean UNREACHABLE when full CoT says its branch is impossible.

Compile-supported abs/min/max/ranges/copies are NOT unsupported. Use max(a,b,c)
for 'largest' and both equality-to-abs and nonnegative for absolute-value quotes.
Unsupported only for genuinely unexpressible meaning; explain exact missing
construct. Avoid literal placeholder 'reason'. Never add input restrictions or
weaken multi-branch/all-path claims. Keep the original quote IDs unchanged.
"""
AUDIT = """Audit ENGLISH -> IR fidelity, not program truth. False CoT must stay false.
Reply ONLY {"checks":{"id":{"source_implies_reverse":true,
"reverse_implies_source":true,"same_polarity":true,"same_scope":true,
"explicit_unreachable":false,"reason":"brief concrete reason"}}}.
The candidate canonical_meaning is generated by trusted code. Compare its FULL
bundle against the FULL quoted excerpt using frozen CoT for context. Every
substantive clause must be represented; duplicate quote IDs remain independent.
Use true/false/null. Do not accept because the candidate is true in code.
All state claims quantify only function inputs [-12,12] and every visit of target.
CODE_TEST/ASSERT describes the tested expression, not safety or state truth.
'Checks if g' MUST NOT become STATE g. 'assert g' alone does NOT claim g holds.
Do not reject correct POST assignment effects merely for being assignment facts.
For TRANSITION pre(x) is frozen BEFORE START line, bare x is AFTER END line.
Reject snapshots anchored after any of the described updates. Both sides of a
multi-variable transition must cover the stated source region, same visit.
If quote covers all branches, a single branch POST is incomplete; use a merge
or whole-if transition or obligations for both arms with the claimed conditions.
Input/branch assumptions must come from the quote/full CoT, never from solver
outcomes. Same domain [-12,12] is explicit even if CoT says 'all' input values.
CONTROL must reflect the relation ASSERTED BY CoT; if code contradicts it,
that is NOT a fidelity defect. Let trusted verifier refute the false CoT.
Return/skip is control flow, not a Boolean False state. Require its obligations.
A quote saying code checks/asserts AND separately claims it holds/passes needs
BOTH structural and state obligations. Check scope, timing and omitted clauses.
"""


def stage(client, path, name, prompt, key, ids):
    # One fixed quote per HTTP request reduces nested JSON/ID serialization errors.
    # Full unchanged CoT remains context; neither previous predictions nor labels enter.
    boundary = prompt.rfind("\n{")
    payload = json.loads(prompt[boundary + 1 :])
    prefix = prompt[:boundary]
    result = {}
    for quote_id in ids:
        single = dict(payload)
        for field in ("excerpts", "candidates", "invalid_entries", "mismatches"):
            if field in single:
                single[field] = {quote_id: single[field][quote_id]}
        request = prefix + "\n" + json.dumps(single)
        request += (
            "\nOnly process original ID "
            + json.dumps(quote_id)
            + ". Return ONLY JSON with top-level key "
            + json.dumps(key)
            + ", containing exactly this ID. Include exact evidence in every obligation. No placeholder IDs. Every operator name is a JSON string."
        )
        try:
            result.update(
                _stage(client, path, name + "_id_" + quote_id, request, key, {quote_id})
            )
        except (ValueError, RuntimeError) as exc:
            token = getattr(getattr(client, "_inner", None), "api_key", "")
            diagnostic = str(exc).replace(token, "[REDACTED]") if token else str(exc)
            checkpoint = (
                json.loads(path.read_text()) if path.exists() else {"stages": {}}
            )
            checkpoint.setdefault("upstream_errors", []).append(
                {"stage": name, "id": quote_id, "error": diagnostic}
            )
            save(path, checkpoint)
            result[quote_id] = (
                {"unsupported": "UPSTREAM_ERROR: " + diagnostic}
                if key == "claims"
                else {"upstream_error": diagnostic}
            )
    return result


def prepare(source, quote, raw):
    if not isinstance(raw, dict):
        raise ValueError("Expected bundle object")
    if "unsupported" in raw:
        return {"ir": raw, "unsupported_reason": str(raw["unsupported"])}
    compiled = compile_bundle(source, quote, raw)
    kinds = {o["kind"] for o in compiled["obligations"]}
    if "UNREACHABLE" in kinds and not (
        EXPLICIT_DEAD_STATEMENT.search(quote)
        or re.search(r"\bnever\s+(?:be\s+)?triggered\b", quote, re.I)
    ):
        raise ValueError(
            "Unreachable requires explicit dead-statement wording, not just a false guard"
        )
    # All diagnostics below depend on original wording/timing, never SMT verdicts.
    if (
        re.search(r"\bcondition\b.*\brequires\b", quote, re.I)
        and "CODE_TEST" not in kinds
    ):
        raise ValueError(
            "A description of what a condition requires is CODE_TEST, not a claim that it always holds"
        )
    negative = re.search(
        r"\balways\b.*\bfalse\b|\b(?:never|cannot|can't)\b.*\btrue\b", quote, re.I
    )
    if negative and "STATE" not in kinds:
        raise ValueError(
            "The excerpt explicitly says the condition is always FALSE; CODE_TEST/CONTROL alone omits its universal state claim. Add STATE of the NEGATED stated condition"
        )
    if negative and all(
        o["kind"] != "STATE"
        or (
            isinstance(ast.parse(o["expression"], mode="eval").body, ast.BoolOp)
            and not any(
                isinstance(n, ast.Not)
                for n in ast.walk(ast.parse(o["expression"], mode="eval"))
            )
        )
        for o in compiled["obligations"]
    ):
        raise ValueError(
            "Explicit negative claim translated as a positive compound formula. STATE means its formula IS TRUE; represent always-false by an explicit negation, preserving the described condition"
        )
    dead = EXPLICIT_DEAD_STATEMENT.search(quote) or re.search(
        r"\bnever\s+(?:be\s+)?triggered\b", quote, re.I
    )
    if dead and not negative and "UNREACHABLE" not in kinds:
        raise ValueError(
            "Explicit never-executes claim needs UNREACHABLE, not merely a conditional SKIP relation"
        )
    if quote.lstrip().lower().startswith(("if ", "otherwise")):
        tree = ast.parse(source)
        for o in compiled["obligations"]:
            entry = next(
                n
                for n in ast.walk(tree)
                if isinstance(n, ast.stmt) and n.lineno == o["line"]
            )
            if (
                o["kind"] == "TRANSITION"
                and isinstance(entry, ast.If)
                and o["assumption"] is None
                and "otherwise" not in quote.lower()
            ):
                raise ValueError(
                    "Conditional branch effect became an unconditional whole-if transition; retain its antecedent as entry assumption or use the branch-specific region plus CONTROL"
                )
    input_scope = re.search(r"\b(?:non[- ]negative|negative)\s+inputs\b", quote, re.I)
    if input_scope and (
        "STATE" not in kinds
        or any(
            o["kind"] == "STATE" and o["assumption"] is None
            for o in compiled["obligations"]
        )
    ):
        raise ValueError(
            "The quote restricts "
            + input_scope.group()
            + "; preserve that input restriction as an explicit entry assumption on the original input, not a universal STATE over all inputs"
        )
    controls = [o for o in compiled["obligations"] if o["kind"] == "CONTROL"]
    if (
        re.search(
            r"\b(?:updat(?:e|es|ing)|sett?ing|assigned|assigns|retains)\b", quote, re.I
        )
        and controls
        and not kinds & {"STATE", "TRANSITION"}
    ):
        raise ValueError(
            "CONTROL alone omits the quoted value update/retention; add a STATE or TRANSITION obligation for that clause"
        )
    for o in controls:
        if (
            o["effect"] == "SKIP"
            and o["branch"] == "orelse"
            and not re.search(r"\belse\b", quote, re.I)
        ):
            raise ValueError(
                "Skipping this if-block is SKIP body, not SKIP orelse. Preserve an explicit else claim only when the CoT actually describes else"
            )
        antecedent = re.split(r"[,;]", quote, maxsplit=1)[0]
        if antecedent.lower().startswith("if "):
            stated_vars = set(re.findall(r"`([A-Za-z_]\w*)`", antecedent))
            predicate_vars = {
                n.id
                for n in ast.walk(ast.parse(o["expression"], mode="eval"))
                if isinstance(n, ast.Name)
            }
            if not stated_vars <= predicate_vars:
                raise ValueError(
                    "CONTROL predicate omits explicitly named antecedent variables: "
                    + str(sorted(stated_vars - predicate_vars))
                )
    # Deterministic intent gate supplements the LLM audit, without truth labels.
    structural_only = re.search(
        r"\b(?:checks? if|checking if|assertion on line|asserts? that)\b", quote, re.I
    )
    if structural_only and not kinds & {
        "CODE_TEST",
        "CODE_ASSERT",
        "CONTROL",
        "UNREACHABLE",
    }:
        raise ValueError(
            "Test/assert description needs a structural obligation; STATE alone changes speech act"
        )
    if re.search(r"\b(?:increment\w*|decrement\w*)\b", quote, re.I) and not any(
        o["kind"] == "TRANSITION" and '["pre",' in json.dumps(o["predicate"])
        for o in compiled["obligations"]
    ):
        raise ValueError(
            "Delta quote requires explicit entry/exit TRANSITION snapshots"
        )
    return compiled


def gather(client, program, batch, out):
    source = (ROOT / "dataset_250" / program).read_text()
    quotes = {k: r["quote"] for k, r in batch["segments"].items()}
    if any(not q or q not in batch["narrative"] for q in quotes.values()):
        raise ValueError("All quotes must remain verbatim")
    payload = {
        "numbered_code": "\n".join(
            f"{i}: {s}" for i, s in enumerate(source.splitlines(), 1)
        ),
        "frozen_cot": batch["narrative"],
        "excerpts": quotes,
        "symbol_sorts": symbol_sorts(source),
        "catalog": catalog(source),
    }
    path = out / (program.replace("/", "_") + ".json")
    raw = stage(
        client,
        path,
        "scoped_extraction_v3",
        EXTRACT + "\n" + json.dumps(payload),
        "claims",
        quotes,
    )
    compiled, invalid = {}, {}
    for k, entry in raw.items():
        try:
            compiled[k] = prepare(source, quotes[k], entry)
            if compiled[k].get("unsupported_reason"):
                invalid[k] = {
                    "candidate": entry,
                    "diagnostic": compiled[k]["unsupported_reason"],
                }
        except (ValueError, TypeError) as exc:
            invalid[k] = {"candidate": entry, "diagnostic": str(exc)}
    if invalid:
        repaired = stage(
            client,
            path,
            "scope_repair_v3",
            EXTRACT
            + "\nReconsider unsupported and repair compiler/intent diagnostics. No solver results are available. Preserve original meaning.\n"
            + json.dumps(
                {
                    **payload,
                    "invalid_entries": invalid,
                    "excerpts": {k: quotes[k] for k in invalid},
                }
            ),
            "claims",
            invalid,
        )
        for k, entry in repaired.items():
            try:
                compiled[k] = prepare(source, quotes[k], entry)
            except (ValueError, TypeError) as exc:
                compiled[k] = {"ir": entry, "unsupported_reason": str(exc)}
    eligible = {
        k: {"source_quote": quotes[k], **c}
        for k, c in compiled.items()
        if not c.get("unsupported_reason")
    }
    checks = (
        stage(
            client,
            path,
            "scoped_audit_v3",
            AUDIT + "\n" + json.dumps({**payload, "candidates": eligible}),
            "checks",
            eligible,
        )
        if eligible
        else {}
    )
    failed = {
        k: {"candidate": raw.get(k), "compiled": c, "audit_diagnostic": checks.get(k)}
        for k, c in eligible.items()
        if not passes_alignment(checks.get(k), ALIGNMENT_CHECKS)
        and not checks.get(k, {}).get("upstream_error")
    }
    if failed:
        repairs = stage(
            client,
            path,
            "fidelity_repair_v3",
            EXTRACT
            + "\nRepair ONLY semantic translation mismatches below. Do not change the CoT, remove conditions or fix its factual errors. There are NO SMT outcomes or reference labels.\n"
            + json.dumps(
                {
                    **payload,
                    "mismatches": failed,
                    "excerpts": {k: quotes[k] for k in failed},
                }
            ),
            "claims",
            failed,
        )
        reaudit = {}
        for k, entry in repairs.items():
            try:
                compiled[k] = prepare(source, quotes[k], entry)
                if not compiled[k].get("unsupported_reason"):
                    reaudit[k] = {"source_quote": quotes[k], **compiled[k]}
            except (ValueError, TypeError) as exc:
                compiled[k] = {"ir": entry, "unsupported_reason": str(exc)}
        if reaudit:
            checks.update(
                stage(
                    client,
                    path,
                    "repair_audit_v3",
                    AUDIT + "\n" + json.dumps({**payload, "candidates": reaudit}),
                    "checks",
                    reaudit,
                )
            )
    rows = {}
    for k, q in quotes.items():
        start = batch["narrative"].index(q)
        c = compiled[k]
        passed = not c.get("unsupported_reason") and passes_alignment(
            checks.get(k), ALIGNMENT_CHECKS
        )
        rows[k] = {
            "sentence": q,
            "source_span": {"start": start, "end": start + len(q)},
            **c,
            "audit": checks.get(k),
            "audit_pass": passed,
            "label": "UNKNOWN",
        }
    return {
        "program": program,
        "narrative": batch["narrative"],
        "narrative_sha256": batch["narrative_sha256"],
        "rows": rows,
    }


def verify(batch):
    source = (ROOT / "dataset_250" / batch["program"]).read_text()
    for row in batch["rows"].values():
        if row["audit_pass"]:
            row["verification"] = [
                verify_obligation(source, o) for o in row["obligations"]
            ]
            row["label"] = aggregate([r["label"] for r in row["verification"]])
    return batch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--api-key-file", type=Path, required=True)
    parser.add_argument("--rpm", type=float, default=30)
    args = parser.parse_args()
    cohort = json.loads(args.cohort.read_text())
    original = json.loads((ROOT / cohort["source"]).read_text())
    if cohort["input_domain"] != [-12, 12]:
        parser.error("Unexpected domain")
    for p, b in cohort["programs"].items():
        if (
            b["narrative"] != original["programs"][p]["narrative"]
            or hashlib.sha256(b["narrative"].encode()).hexdigest()
            != b["narrative_sha256"]
        ):
            parser.error("CoT changed")
    args.out.mkdir(parents=True, exist_ok=True)
    key = args.api_key_file.read_text().strip()
    if key.startswith("TOKENLAB_API_KEY="):
        key = key.split("=", 1)[1].strip().strip("\"'")
    if not key or "\n" in key:
        parser.error("Expected one API key")
    client = RateLimitedClient(
        OpenAICompatibleClient(
            base_url="https://api.tokenlab.amd.com/v1",
            api_key=key,
            model=MODEL,
            response_format={"type": "json_object"},
            max_tokens=2500,
            timeout=60,
            max_retries=2,
        ),
        rpm=min(args.rpm, 18),
    )
    results, errors = {}, {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {
            pool.submit(gather, client, p, b, args.out): p
            for p, b in cohort["programs"].items()
        }
        for job in as_completed(jobs):
            p = jobs[job]
            try:
                results[p] = verify(job.result())
                print("completed", p, flush=True)
            except Exception as exc:
                errors[p] = str(exc).replace(key, "[REDACTED]")
                print("failed", p, type(exc).__name__, flush=True)
            save(
                args.out / "results.json",
                {
                    "protocol": "scoped_ir_v4",
                    "model": MODEL,
                    "requested_rpm": args.rpm,
                    "rpm": min(args.rpm, 18),
                    "input_domain": [-12, 12],
                    "cohort_sha256": hashlib.sha256(
                        args.cohort.read_bytes()
                    ).hexdigest(),
                    "programs": results,
                    "errors": errors,
                },
            )
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
