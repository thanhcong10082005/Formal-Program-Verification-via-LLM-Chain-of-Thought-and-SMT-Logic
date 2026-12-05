"""Freeze natural code walkthroughs, then extract, audit and verify claims."""

import argparse
import ast
import concurrent.futures
import hashlib
import json
import re
from pathlib import Path

from run_cot_pilot import (
    ALIGNMENT_CHECKS,
    MODEL,
    ROOT,
    RULES,
    confirmed_status,
    parse,
    passes_alignment,
    save,
    verify_claim,
)

from astverifier.baselines.llm import (
    OpenAICompatibleClient,
    RateLimitedClient,
    parse_json,
)
from astverifier.shared.schemas import ClaimKind

PROTOCOL = "narrative_cot_v1"
EXPLICIT_DEAD_STATEMENT = re.compile(
    r"\bunreachable\b|\b(?:never|cannot|can't|won't|will not|does not)\s+"
    r"(?:be\s+)?(?:execute[ds]?|run|reached|reach)\b|\bimpossible to reach\b",
    re.IGNORECASE,
)
GENERATION_PROMPT = """Explain how this Python program works for integer inputs in [-12,12],
as if you were reading and checking the code for another developer. Relate the
explanation to the relevant line numbers, follow variable values through branches
and loops, and explain which parts can or cannot execute and why when relevant.
Write a natural, connected explanation in prose. Do not output a list of claims,
verification expressions, labels, or JSON. There is no required number of facts
or sentences. Keep the explanation focused on this program, about 150-300 words.

Numbered program:
"""

EXTRACTION_PROMPT = """Extract independently checkable factual assertions from the frozen
code explanation below. Do not solve the program, correct the explanation, or add
anything it does not explicitly assert. Its assertions may be false. Extract a
variable number of atomic claims, not a fixed number. Avoid duplicate meanings.
Each claim must retain its conditions, quantifiers and timing, with a verbatim
source_quote that is an EXACT contiguous substring of the explanation.

A claim is either:
- STATE: a fact about variable values immediately BEFORE an executable statement
  at line L, on EVERY visit to L. Use only names already assigned there. A fact
  described AFTER an assignment can be anchored before a later statement only
  if its timing and branch conditions are preserved. Preserve conditional facts
  as implications. Do not silently assert a branch guard on every visit to its
  if/while line, or omit the final while condition test.
- UNREACHABLE: the explanation EXPLICITLY says a particular line or statement
  cannot execute. Anchor that dead statement itself, expression "False".
  A guard being false does not by itself authorize inventing a dead-line claim.

Do not weaken a transition, return-value or temporal claim into an inequivalent
state claim. Put claims that cannot be represented faithfully into omissions,
with their source_quote and reason. Claims about what a condition tests are not
claims that the condition always holds. Use the code ONLY to locate the stated
program point, identify variables, and preserve timing, never to repair a fact.
The normalized text must state the complete meaning of the atomic assertion.
Return ONLY valid JSON:
{"claims":[{"source_quote":"exact excerpt", "text":"normalized meaning",
"kind":"STATE", "line":5, "expression":"x >= 0"}],
"omissions":[{"source_quote":"exact excerpt", "reason":"why not representable"}]}.
"""

AUDIT_PROMPT = """Audit extraction fidelity, NOT factual correctness of the program.
The frozen explanation can contain errors; preserve those errors. For each
candidate, check that its full meaning, conditions, quantifiers, location and
timing match an atomic assertion explicitly present in the quoted text IN ITS
FULL EXPLANATION CONTEXT. Reject invented claims or claims strengthened by
dropping conditions. Do not assume a branch guard holds before every execution
of an if/while. A loop header includes the final failed test. Use code only to
understand program-point timing; do not use program truth to repair a claim.

The ONLY candidate meaning is canonical_meaning, generated directly from the
actual expression sent to Z3. Do not substitute a nicer natural-language
paraphrase for that expression. Compare meanings on arbitrary integer states
at the program point, without assuming the code makes either assertion true.
Examples of INVALID extractions:
- "the program tests g" does NOT assert that g is true at every visit;
- "g always evaluates to False" means not(g), NEVER the constant False;
- "after x = n + 1, x equals n + 1" is not a claim before that assignment;
- "this guard is always false" does not say the guard LINE is unreachable.

For STATE interpret the candidate as: immediately before EVERY execution of the
specified line, its expression holds. For UNREACHABLE interpret it as: the stated
line is never executed (not as the state proposition False). Check both semantic
directions between the atomic assertion and the candidate, polarity and scope.
Also set explicit_unreachable=true ONLY if the explanation explicitly states
that the candidate's target line/statement cannot execute. A fact about a guard
alone is insufficient. Return concise reasons and ONLY valid JSON:
{"checks":{"1":{"source_implies_reverse":true,"reverse_implies_source":true,
"same_polarity":true,"same_scope":true,"explicit_unreachable":false,
"reason":"short reason"}}}. Use null for any uncertain Boolean.
"""


def quoted(candidate, narrative):
    quote = candidate.get("source_quote")
    return isinstance(quote, str) and bool(quote.strip()) and quote in narrative


def prepare_rows(candidates, narrative, source):
    lines = {
        n.lineno
        for n in ast.walk(ast.parse(source))
        if isinstance(n, ast.stmt) and not isinstance(n, ast.FunctionDef)
    }
    rows = {}
    for index, candidate in enumerate(candidates, 1):
        if not isinstance(candidate, dict):
            candidate = {"invalid_candidate": candidate}
        row = {
            "sentence": candidate.get("source_quote", ""),
            "normalized_text": candidate.get("text"),
            "kind": candidate.get("kind"),
            "line": candidate.get("line"),
            "expression": candidate.get("expression"),
            "extracted_candidate": candidate,
        }
        reason = None
        if not quoted(candidate, narrative):
            reason = "No exact source quote in the frozen narrative"
        elif candidate.get("kind") not in (ClaimKind.STATE, ClaimKind.UNREACHABLE):
            reason = "Unsupported claim kind"
        elif type(row["line"]) is not int or row["line"] not in lines:
            reason = "No exact executable statement anchor"
        elif (
            not isinstance(row["normalized_text"], str)
            or not row["normalized_text"].strip()
        ):
            reason = "Missing normalized meaning"
        else:
            if row["kind"] == ClaimKind.UNREACHABLE:
                row["expression"] = "False"
            _, reason = parse(row["expression"])
            if (
                not reason
                and row["kind"] == ClaimKind.UNREACHABLE
                and not EXPLICIT_DEAD_STATEMENT.search(row["sentence"])
            ):
                reason = "No explicit dead-statement wording; a false guard does not imply its line is dead"
            if (
                not reason
                and row["kind"] == ClaimKind.STATE
                and isinstance(
                    ast.parse(row["expression"], mode="eval").body, ast.Constant
                )
                and ast.literal_eval(row["expression"]) is False
                and re.search(
                    r"\b(?:condition|guard|expression)\b",
                    row["sentence"],
                    re.IGNORECASE,
                )
                and re.search(r"\bfalse\b", row["sentence"], re.IGNORECASE)
            ):
                reason = "The quoted falsity of a condition/expression cannot be encoded as the constant False"
        if reason:
            row["unsupported_reason"] = reason
        rows[str(index)] = row
    return rows


def audit_passes(row, judgment):
    if not passes_alignment(judgment, ALIGNMENT_CHECKS):
        return False
    return (
        row["kind"] != ClaimKind.UNREACHABLE
        or judgment.get("explicit_unreachable") is True
    )


def audit_candidates(rows):
    """Expose only the actual solver proposition, never the extractor's paraphrase."""
    return {
        key: {
            "source_quote": row["sentence"],
            "kind": row["kind"],
            "line": row["line"],
            "expression": row["expression"],
            "canonical_meaning": (
                f"Line {row['line']} is never executed."
                if row["kind"] == ClaimKind.UNREACHABLE
                else f"Immediately before EVERY execution of line {row['line']}, "
                f"the Boolean expression ({row['expression']}) is TRUE."
            ),
        }
        for key, row in rows.items()
    }


def gather(client, program, output):
    source = (ROOT / "dataset_250" / program).read_text()
    numbered = "\n".join(f"{i}: {s}" for i, s in enumerate(source.splitlines(), 1))
    path = output / (program.replace("/", "_") + ".json")
    checkpoint = (
        json.loads(path.read_text())
        if path.exists()
        else {
            "protocol": PROTOCOL,
            "program": program,
            "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
            "stages": {},
        }
    )
    if (
        checkpoint["protocol"] != PROTOCOL
        or checkpoint["source_sha256"] != hashlib.sha256(source.encode()).hexdigest()
    ):
        raise ValueError("Checkpoint protocol or source differs")
    stages = checkpoint["stages"]

    def stage(name, prompt, validate):
        if name in stages and "error" not in stages[name]:
            return stages[name]["data"]
        attempts = stages.get(name, {}).get("attempts", [])
        for attempt in range(2):
            request = prompt + (
                "\nReturn only the requested valid JSON, no commentary."
                if attempt and name != "narrative"
                else ""
            )
            reply = client.complete(request, temperature=0)
            record = {
                "prompt": request,
                "raw": reply.text,
                "tokens_in": reply.tokens_in,
                "tokens_out": reply.tokens_out,
            }
            attempts.append(record)
            try:
                data = (
                    reply.text.strip()
                    if name == "narrative"
                    else parse_json(reply.text)
                )
                if not validate(data):
                    raise ValueError("Invalid stage schema")
                stages[name] = {"data": data, "attempts": attempts}
                save(path, checkpoint)
                print(program, name, "ok", flush=True)
                return data
            except (ValueError, TypeError) as exc:
                record["error"] = str(exc)
                stages[name] = {"attempts": attempts, "error": str(exc)}
                save(path, checkpoint)
        raise ValueError(f"Invalid JSON/schema at {name}")

    narrative = stage(
        "narrative",
        GENERATION_PROMPT + numbered,
        lambda value: isinstance(value, str) and bool(value.strip()),
    )
    extraction = stage(
        "extraction",
        EXTRACTION_PROMPT
        + "\n"
        + RULES
        + "\nNumbered program:\n"
        + numbered
        + "\nFROZEN EXPLANATION:\n"
        + narrative,
        lambda value: isinstance(value, dict)
        and isinstance(value.get("claims"), list)
        and isinstance(value.get("omissions"), list),
    )
    rows = prepare_rows(extraction["claims"], narrative, source)
    eligible = {k: r for k, r in rows.items() if "unsupported_reason" not in r}
    audits = {}
    if eligible:
        audit = stage(
            "audit_v2",
            AUDIT_PROMPT
            + "\nNumbered program:\n"
            + numbered
            + "\nFROZEN EXPLANATION:\n"
            + narrative
            + "\nCANDIDATES:\n"
            + json.dumps(audit_candidates(eligible)),
            lambda value: isinstance(value, dict)
            and isinstance(value.get("checks"), dict)
            and set(eligible) <= value["checks"].keys(),
        )
        audits = audit["checks"]
    for key, row in rows.items():
        judgment = audits.get(key)
        row["nli"] = judgment
        row["nli_pass"] = key in eligible and audit_passes(row, judgment)
    return {
        "program": program,
        "narrative": narrative,
        "narrative_sha256": hashlib.sha256(narrative.encode()).hexdigest(),
        "rows": rows,
        "omissions": extraction["omissions"],
    }


def score(batch):
    source = (ROOT / "dataset_250" / batch["program"]).read_text()
    function = ast.parse(source).body[0]
    bounds = " and ".join(f"-12 <= {a.arg} <= 12" for a in function.args.args)
    for row in batch["rows"].values():
        row.update(aligned=None, text_with_fix="UNDECIDED")
        if not row["nli_pass"]:
            continue
        item = verify_claim(
            source,
            batch["program"],
            bounds,
            row["line"],
            row["expression"],
            kind=row["kind"],
            loop_target_invariants=True,
        )
        if item is not None:
            row["predicate"] = item.model_dump(mode="json")
        status = confirmed_status(item)
        row["text_with_fix"] = status
        if item is not None and status != "UNDECIDED":
            row["aligned"] = item.aligned
    return batch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program-ids", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--api-key-file", type=Path, required=True)
    parser.add_argument("--base-url", default="https://api.tokenlab.amd.com/v1")
    parser.add_argument("--rpm", type=float, default=30)
    args = parser.parse_args()
    if args.rpm <= 0:
        parser.error("rpm must be positive")
    programs = json.loads(args.program_ids.read_text())
    known = json.loads((ROOT / "dataset_250/program_ids_250.json").read_text())
    if (
        not programs
        or len(set(programs)) != len(programs)
        or set(programs) - set(known)
    ):
        parser.error("Expected distinct dataset_250 program IDs")
    key = args.api_key_file.read_text().strip()
    if key.startswith("TOKENLAB_API_KEY="):
        key = key.split("=", 1)[1].strip().strip("\"'")
    if not key or "\n" in key:
        parser.error("Expected one API key")
    client = RateLimitedClient(
        OpenAICompatibleClient(
            base_url=args.base_url,
            api_key=key,
            model=MODEL,
            max_tokens=4000,
            timeout=120,
            max_retries=2,
        ),
        rpm=args.rpm,
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    results, errors = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(gather, client, p, args.out_dir): p for p in programs}
        for future in concurrent.futures.as_completed(futures):
            program = futures[future]
            try:
                results[program] = score(future.result())
                print("completed", program, flush=True)
            except Exception as exc:
                errors[program] = str(exc).replace(key, "[REDACTED]")
                print("failed", program, type(exc).__name__, flush=True)
            save(
                args.out_dir / "results_fixed.json",
                {
                    "protocol": PROTOCOL,
                    "model": MODEL,
                    "base_url": args.base_url,
                    "rpm": args.rpm,
                    "input_domain": [-12, 12],
                    "generation_mode": "frozen_narrative_then_extraction",
                    "loop_target_invariants": True,
                    "alignment_mode": "strict_extraction_audit",
                    "extraction_audit_stage": "audit_v2",
                    "local_evidence_gate": "explicit_dead_statement_and_false_guard_v1",
                    "programs": results,
                    "errors": errors,
                },
            )
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
