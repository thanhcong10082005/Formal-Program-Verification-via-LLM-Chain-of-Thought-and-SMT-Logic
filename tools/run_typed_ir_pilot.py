"""Re-formalize the fixed 72 excerpts using typed IR, without regenerating CoT."""

import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from run_cot_pilot import (
    ALIGNMENT_CHECKS,
    MODEL,
    ROOT,
    confirmed_status,
    passes_alignment,
    save,
)
from run_narrative_cot_pilot import EXPLICIT_DEAD_STATEMENT

from astverifier.baselines.llm import (
    OpenAICompatibleClient,
    RateLimitedClient,
    parse_json,
)
from astverifier.core.claim_ir import compile_claim, point_catalog, symbol_sorts
from astverifier.core.invariants import LoopInvariantGenerator
from astverifier.core.pipeline import run_pipeline

EXTRACT = """Translate the supplied frozen CoT excerpts into a typed claim IR.
The original explanation and quotes are IMMUTABLE and may contain factual errors.
Do NOT solve the program or correct a false statement using the source code.
Use source code only to identify variables, statement points and PRE/POST timing.
Produce one complete formalization per ORIGINAL excerpt ID, not a new claim pool.
Interpret the quote in its FULL CoT context; preserve all conditions and clauses.

Reply only JSON {"claims":{"1":{"kind":"STATE","line":3,"phase":"POST",
"predicate":["eq","q",["div","n",11]]},"2":{"unsupported":"reason"}}}.
Keep every requested ID, including unsupported ones. If the complete excerpt
cannot be faithfully expressed, return unsupported; do not weaken or omit parts.

IR language: leaves are integer literals, true/false Boolean literals, or actual
variable names as JSON strings. Operator nodes are JSON arrays:
- ["eq"|"ne", A,B]: same sort; ["lt"|"le"|"gt"|"ge", A,B]: integers.
- ["add"|"sub"|"mul", A,B]: integers; ["div"|"mod", A, positive integer literal].
- ["neg"|"abs", A], ["min"|"max", A,B,...]: integers.
- ["and"|"or", BoolA,BoolB,...], ["not", BoolA], ["implies", BoolA,BoolB].
- ["pre", "variable_name"] reads that variable immediately BEFORE the target
  assignment, and is allowed only in a POST predicate. All bare variable names
  in POST predicates denote their AFTER-assignment value.
The predicate MUST be Boolean. Never output Python/SMT syntax strings, old_x,
functions, return, or undeclared names. Symbols' sorts come from the trusted code.

STATE PRE L is immediately BEFORE EVERY execution of L (including the final
failed while test). STATE POST L is immediately AFTER EVERY execution of L;
POST is available only at the simple assignments listed in program_points.
An assignment effect is a POST fact, not PRE on its first assignment.
For `q = n // 11` on L3 and quote 'q is calculated by integer division on L3',
use POST L3 with ["eq","q",["div","n",11]]. This is an example, not an
instruction to copy the actual RHS if the quoted description says otherwise.
For 'i is incremented by2 on L5', use POST L5 with
["eq","i",["add",["pre","i"],2]]. NEVER write i == i+2 using two POST i values.
Use pre snapshots also for branch conditions whose variables the assignment changes.
A transition involving multiple different statement snapshots that cannot be
encoded faithfully at one program point is unsupported.
Initialization is POST initialization, not an invariant on ALL loop visits.
Use a branch-specific POST point or retain branch conditions at a merge.
Never move a guard across an assignment that changes its variables.

For a quote about a guard ALWAYS BEING FALSE, use STATE with ["not", guardIR];
this is NOT the constant false predicate, and NOT an unreachable guard line.
UNREACHABLE is allowed only for an EXPLICIT dead-statement assertion: kind
UNREACHABLE, phase PRE, predicate false, anchored at the stated DEAD statement.
Describing what code 'tests' or 'asserts' is not claiming that its predicate
always holds: such structural descriptions are unsupported in this STATE IR.
Do not fabricate True as their state predicate. Integer inputs are [-12,12].
"""

AUDIT = """Audit fidelity of a typed formalization against the original CoT, NOT
whether its proposition is true in the code. The CoT may be factually false;
preserve its false claims. Each candidate's canonical_meaning is generated
from the actual compiled predicate and phase, not a model paraphrase.
All claims are scoped to integer FUNCTION INPUTS in [-12,12]. Never interpret
EVERY execution as unrestricted inputs beyond this domain. Use the full frozen
CoT to resolve pronouns, clauses, branch conditions and timing.

PRE L means immediately before every execution of L; a while header includes
the last failed condition test. POST L means immediately after every execution
of that exact simple assignment. An assignment description can be formalized
by its value effect at POST that assignment; do NOT reject POST merely because
the CoT says 'on line L' instead of 'after'. A branch-specific POST point only
applies to executions of that branch, not all inputs at the branch merge.
Check every substantive condition and clause, not only a convenient consequence.
Code is supplied for program-point timing only; do not assume code truths to
make an inequivalent formula match the English. Do not repair a false CoT.

For STATE, 'the guard g is always false' means not g, NEVER the constant False;
'the code tests/asserts g' does NOT mean g always holds; True does not capture
the structural claim. For UNREACHABLE, the stated statement itself must be
explicitly said not to execute, rather than its guard merely being false.
Initial values are not automatically invariants over ALL loop-header visits.
In a POST candidate, __claim_pre_x denotes an immutable snapshot of x BEFORE
the target assignment, whereas bare x denotes AFTER. new=old+delta matches an
increment; new=new+delta does not. Never reinterpret a bare POST variable as old.
If a variable changes, don't mistake post-state guards for old guard values.

Return ONLY JSON {"checks":{"1":{"source_implies_reverse":true,
"reverse_implies_source":true,"same_polarity":true,"same_scope":true,
"explicit_unreachable":false,"reason":"short reason, maximum25 words"}}}.
Use false if mismatched, null if unsure. The4 Boolean flags and reason must
agree; do not mark False while explaining that the candidate matches.
"""


def stage(client, path, name, prompt, key, ids):
    checkpoint = json.loads(path.read_text()) if path.exists() else {"stages": {}}
    digest = hashlib.sha256(prompt.encode()).hexdigest()
    old = checkpoint["stages"].get(name, {})
    if old.get("prompt_sha256") == digest and "data" in old:
        return old["data"]
    attempts = old.get("attempts", []) if old.get("prompt_sha256") == digest else []
    for attempt in range(2):
        request = prompt
        if attempts and attempts[-1].get("error"):
            request += (
                "\nYour previous response failed parsing/schema validation. Correct the serialization/schema only, preserve the original source meaning.\n"
                + json.dumps(
                    {
                        "diagnostic": attempts[-1]["error"],
                        "previous_response": attempts[-1]["raw"],
                    }
                )
            )
        reply = client.complete(
            request
            + (
                "\nONLY the required JSON with every original ID, no commentary."
                if attempt
                else ""
            ),
            temperature=0,
            system="Output the requested JSON only. Do not generate or rewrite any explanation.",
        )
        record = {
            "request": request,
            "raw": reply.text,
            "tokens_in": reply.tokens_in,
            "tokens_out": reply.tokens_out,
        }
        attempts.append(record)
        try:
            data = parse_json(reply.text)[key]
            if not isinstance(data, dict) or not set(ids) <= data.keys():
                raise ValueError("Missing original excerpt IDs")
            selected = {s: data[s] for s in ids}
            checkpoint["stages"][name] = {
                "prompt": prompt,
                "prompt_sha256": digest,
                "data": selected,
                "attempts": attempts,
            }
            save(path, checkpoint)
            print(path.stem, name, "ok", flush=True)
            return selected
        except (ValueError, TypeError, KeyError) as exc:
            record["error"] = str(exc)
            try:
                json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", reply.text.strip()))
            except json.JSONDecodeError as decode_error:
                record["error"] += f"; JSON decoder: {decode_error}"
            checkpoint["stages"][name] = {
                "prompt": prompt,
                "prompt_sha256": digest,
                "attempts": attempts,
                "error": str(exc),
            }
            save(path, checkpoint)
    raise ValueError(f"Invalid JSON at {name}")


def prepare(source, quote, raw):
    if not isinstance(raw, dict):
        raise ValueError("IR entry must be an object")
    if "unsupported" in raw:
        return {"ir": raw, "unsupported_reason": str(raw["unsupported"])}
    claim, expression = compile_claim(source, raw)

    def has_pre(node):
        return isinstance(node, list) and (
            node[:1] == ["pre"] or any(has_pre(x) for x in node[1:])
        )

    if re.search(
        r"\b(?:increment(?:s|ed|ing)?|decrement(?:s|ed|ing)?)\b", quote, re.IGNORECASE
    ) and not has_pre(claim.predicate):
        raise ValueError(
            "A delta/transition excerpt requires explicit PRE snapshots in the POST predicate, not two copies of the POST variable"
        )
    if claim.kind == "UNREACHABLE" and not EXPLICIT_DEAD_STATEMENT.search(quote):
        raise ValueError("No explicit dead-statement wording in the original excerpt")
    if claim.kind == "STATE" and type(claim.predicate) is bool:
        raise ValueError(
            "A bare Boolean constant does not preserve a substantive excerpt"
        )
    return {
        "ir": claim.model_dump(mode="json"),
        "expression": expression,
        "kind": claim.kind.value,
        "phase": claim.phase.value,
        "line": claim.line,
        "canonical_meaning": f"For function inputs in [-12,12], immediately {claim.phase.value} every execution of L{claim.line}, ({expression}) holds."
        if claim.kind == "STATE"
        else f"For function inputs in [-12,12], statement L{claim.line} is never executed.",
    }


def gather(client, program, batch, out):
    source = (ROOT / "dataset_250" / program).read_text()
    quotes = {k: r["quote"] for k, r in batch["segments"].items()}
    if any(not quote or quote not in batch["narrative"] for quote in quotes.values()):
        raise ValueError("Every fixed excerpt must occur verbatim in the frozen CoT")
    payload = {
        "numbered_code": "\n".join(
            f"{i}: {s}" for i, s in enumerate(source.splitlines(), 1)
        ),
        "frozen_cot": batch["narrative"],
        "excerpts": quotes,
        "symbol_sorts": symbol_sorts(source),
        "program_points": point_catalog(source),
    }
    path = out / (program.replace("/", "_") + ".json")
    raw = stage(
        client,
        path,
        "typed_extraction_v2",
        EXTRACT + "\n" + json.dumps(payload),
        "claims",
        quotes,
    )
    compiled, invalid = {}, {}
    for key, candidate in raw.items():
        try:
            compiled[key] = prepare(source, quotes[key], candidate)
        except (ValueError, TypeError) as exc:
            invalid[key] = {
                "candidate": candidate,
                "diagnostic": str(exc),
                "quote": quotes[key],
            }
    if invalid:
        repaired = stage(
            client,
            path,
            "type_repair_v2",
            EXTRACT
            + "\nRepair only these invalid IR entries from compiler diagnostics. "
            "Keep the same source meaning; no solver outcomes are provided.\n"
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
        for key, candidate in repaired.items():
            try:
                compiled[key] = prepare(source, quotes[key], candidate)
            except (ValueError, TypeError) as exc:
                compiled[key] = {"ir": candidate, "unsupported_reason": str(exc)}
    eligible = {
        k: {"source_quote": quotes[k], **r}
        for k, r in compiled.items()
        if "unsupported_reason" not in r
    }
    checks = {}
    if eligible:
        checks = stage(
            client,
            path,
            "typed_audit_v2",
            AUDIT + "\n" + json.dumps({**payload, "candidates": eligible}),
            "checks",
            eligible,
        )
    rows = {}
    for key in quotes:
        start = batch["narrative"].index(quotes[key])
        row = {
            "sentence": quotes[key],
            "source_span": {"start": start, "end": start + len(quotes[key])},
            **compiled[key],
            "audit": checks.get(key),
            "aligned": None,
            "label": "UNKNOWN",
        }
        row["audit_pass"] = key in eligible and passes_alignment(
            checks.get(key), ALIGNMENT_CHECKS
        )
        if row.get("kind") == "UNREACHABLE":
            row["audit_pass"] = (
                row["audit_pass"]
                and checks.get(key, {}).get("explicit_unreachable") is True
            )
        rows[key] = row
    return {
        "program": program,
        "narrative": batch["narrative"],
        "narrative_sha256": batch["narrative_sha256"],
        "rows": rows,
    }


def verify(batch):
    import ast

    source = (ROOT / "dataset_250" / batch["program"]).read_text()
    fn = ast.parse(source).body[0]
    domain = " and ".join(f"-12 <= {a.arg} <= 12" for a in fn.args.args) or "True"
    for row in batch["rows"].values():
        if not row["audit_pass"]:
            continue
        result = run_pipeline(
            source,
            program_id=batch["program"],
            precondition=domain,
            suggested_claims=[
                {k: row[k] for k in ("line", "kind", "phase", "expression")}
            ],
            enable_feedback=False,
            invariant_generator=LoopInvariantGenerator(llm_client=None, use_llm=False),
            do_replay=True,
        )
        item = next(
            r for r in result.claim_results if r.claim_id.startswith("llm_claim_")
        )
        row["predicate"] = item.model_dump(mode="json")
        if confirmed_status(item) != "UNDECIDED":
            row["aligned"] = item.aligned
            row["label"] = "TRUE" if item.aligned else "FALSE"
    return batch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--api-key-file", type=Path, required=True)
    parser.add_argument("--rpm", type=float, default=30)
    args = parser.parse_args()
    if args.rpm <= 0:
        parser.error("rpm must be positive")
    cohort = json.loads(args.cohort.read_text())
    if cohort["input_domain"] != [-12, 12]:
        parser.error("Expected frozen [-12,12] cohort")
    original = json.loads((ROOT / cohort["source"]).read_text())
    for p, b in cohort["programs"].items():
        if (
            b["narrative"] != original["programs"][p]["narrative"]
            or hashlib.sha256(b["narrative"].encode()).hexdigest()
            != b["narrative_sha256"]
        ):
            parser.error("Frozen CoT hash mismatch")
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
            max_tokens=4000,
            timeout=120,
            max_retries=2,
        ),
        rpm=args.rpm,
    )
    results, errors = {}, {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {
            pool.submit(gather, client, p, b, args.out): p
            for p, b in cohort["programs"].items()
        }
        for job in as_completed(jobs):
            program = jobs[job]
            try:
                results[program] = verify(job.result())
                print("completed", program, flush=True)
            except Exception as exc:
                errors[program] = str(exc).replace(key, "[REDACTED]")
                print("failed", program, type(exc).__name__, flush=True)
            save(
                args.out / "results.json",
                {
                    "protocol": "typed_ir_pre_post_v2",
                    "model": MODEL,
                    "rpm": args.rpm,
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
