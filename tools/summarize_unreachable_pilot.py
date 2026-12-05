"""Summarize a pilot and independently enumerate concrete line reachability."""

import argparse
import ast
import csv
import itertools
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def concrete_reachability(source, domain):
    namespace = {}
    exec(compile(source, "<pilot-oracle>", "exec"), namespace)
    function = namespace[ast.parse(source).body[0].name]
    visited, witnesses = set(), {}
    cases, incomplete = 0, 0
    for inputs in itertools.product(domain, repeat=function.__code__.co_argcount):
        events = 0

        def trace(frame, event, arg, inputs=inputs):
            nonlocal events
            if frame.f_code is not function.__code__:
                return None
            if event == "line":
                events += 1
                if events > 20_000:
                    raise TimeoutError("oracle trace budget")
                visited.add(frame.f_lineno)
                witnesses.setdefault(frame.f_lineno, inputs)
            return trace

        previous = sys.gettrace()
        sys.settrace(trace)
        try:
            function(*inputs)
        except AssertionError:
            pass  # A failed source assertion terminates this execution normally.
        except Exception:
            incomplete += 1
        finally:
            sys.settrace(previous)
        cases += 1
    return visited, witnesses, cases, incomplete


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.results.read_text())
    rows, oracle_runs = [], {}
    for program, batch in data["programs"].items():
        source = (ROOT / "dataset_250" / program).read_text()
        visited, witnesses, cases, incomplete = concrete_reachability(
            source, range(data["input_domain"][0], data["input_domain"][1] + 1)
        )
        oracle_runs[program] = {
            "inputs_checked": cases,
            "incomplete_inputs": incomplete,
        }
        for key, row in batch["rows"].items():
            kind = row.get("kind", "STATE")
            line = row.get("line")
            dead = None if line is None or incomplete else line not in visited
            predicate = row.get("alternate_predicate", row.get("predicate", {}))
            rows.append(
                {
                    "program": program,
                    "id": key,
                    "sentence": row["sentence"],
                    "normalized_text": row.get("normalized_text"),
                    "kind": kind,
                    "line": line,
                    "expression": row.get("expression"),
                    "solver_status": predicate.get("status"),
                    "text_status": row.get("text_with_fix"),
                    "aligned": row.get("aligned"),
                    "oracle_dead": dead,
                    "unreachable_claim_correct": dead
                    if kind == "UNREACHABLE"
                    and (
                        data.get("protocol") != "narrative_cot_v1"
                        or row.get("nli_pass") is True
                    )
                    else None,
                    "reachable_witness": witnesses.get(line),
                    "unsupported_reason": row.get("unsupported_reason"),
                    "extraction_audit_pass": row.get("nli_pass"),
                    "extraction_audit_reason": (row.get("nli") or {}).get("reason"),
                }
            )
    dead_candidates = [r for r in rows if r["kind"] == "UNREACHABLE"]
    narrative_protocol = data.get("protocol") == "narrative_cot_v1"
    # A rejected extraction is not evidence that the narrative asserted a dead line.
    dead_claims = [
        r
        for r in dead_candidates
        if not narrative_protocol or r["extraction_audit_pass"] is True
    ]
    summary = {
        "model": data["model"],
        "input_domain": data["input_domain"],
        "programs_completed": len(data["programs"]),
        "programs_attempted": len(data["programs"]) + len(data["errors"]),
        "errors": data["errors"],
        "claims": len(rows),
        "counting_unit": "extracted candidates including rejected extractions"
        if narrative_protocol
        else "claim rows",
        "kinds": dict(Counter(r["kind"] for r in rows)),
        "aligned": dict(Counter(str(r["aligned"]) for r in rows)),
        "alignment_by_kind": {
            kind: dict(Counter(str(r["aligned"]) for r in rows if r["kind"] == kind))
            for kind in sorted({r["kind"] for r in rows}, key=str)
        },
        "solver_statuses": dict(Counter(str(r["solver_status"]) for r in rows)),
        "unreachable_claims": {
            "extracted_candidates": len(dead_candidates),
            "rejected_extractions": len(dead_candidates) - len(dead_claims),
            "total": len(dead_claims),
            "correct_by_exhaustive_oracle": sum(
                r["oracle_dead"] is True for r in dead_claims
            ),
            "incorrect_by_exhaustive_oracle": sum(
                r["oracle_dead"] is False for r in dead_claims
            ),
            "inconclusive_oracle": sum(r["oracle_dead"] is None for r in dead_claims),
            "solver_oracle_disagreements": [
                r
                for r in dead_claims
                if r["aligned"] is not None
                and r["oracle_dead"] is not None
                and r["aligned"] != r["oracle_dead"]
            ],
        },
        "oracle_runs": oracle_runs,
        "extraction_audit": dict(
            Counter(str(r["extraction_audit_pass"]) for r in rows)
        ),
        "passed_extraction_gate": sum(r["extraction_audit_pass"] is True for r in rows),
        "omitted_assertions": sum(
            len(b.get("omissions", [])) for b in data["programs"].values()
        ),
        "state_claims_at_dead_lines": [
            r for r in rows if r["kind"] == "STATE" and r["oracle_dead"] is True
        ],
        "oracle_scope": "Reachability only, independently traced over all inputs; state predicate truth and English translation are not independently labelled.",
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    if any("narrative" in batch for batch in data["programs"].values()):
        sections = [
            "# Frozen model explanations\n\nExact generated prose; no manual edits.\n"
        ]
        for program, batch in sorted(data["programs"].items()):
            source = (ROOT / "dataset_250" / program).read_text()
            numbered = "\n".join(
                f"{n:2}  {line}" for n, line in enumerate(source.splitlines(), 1)
            )
            sections.append(
                f"## {program}\n\n```text\n{numbered}\n```\n\n{batch.get('narrative', '')}\n"
            )
        (args.out_dir / "narratives.md").write_text("\n".join(sections))
    with (args.out_dir / "claims.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(
        json.dumps({k: v for k, v in summary.items() if k != "oracle_runs"}, indent=2)
    )


if __name__ == "__main__":
    main()
