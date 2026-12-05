"""Independently check solver predicates over the full bounded input domain.

This checks SMT/replay correctness, not English-to-IR fidelity, and never changes
predictions or uses concrete success to turn UNKNOWN into TRUE.
"""

import argparse
import itertools
import json
from pathlib import Path

from astverifier.shared.concrete_probes import LOOP_BUDGET, Probe, Runner

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = json.loads(args.result.read_text())
    checks = {}
    for program, batch in result["programs"].items():
        probes = []
        totals = {}
        for key, row in batch["rows"].items():
            pred = row.get("predicate")
            if not pred or not pred["anchor"]["node_ids"]:
                continue
            post = row.get("phase") == "POST"
            probes.append(
                Probe(
                    key,
                    pred["anchor"]["node_ids"][0],
                    row["expression"],
                    mode="post" if post else "pre",
                    capture_pre=post,
                )
            )
            totals[key] = {
                "visits": 0,
                "violation_witness": None,
                "evaluation_errors": 0,
                "status": pred["status"],
                "kind": row["kind"],
            }
        source = (ROOT / "dataset_250" / program).read_text()
        runner = Runner(source, probes)
        assert set(totals) <= runner.placed
        incomplete = 0
        cases = 0
        for values in itertools.product(range(-12, 13), repeat=len(runner.params)):
            inputs = dict(zip(runner.params, values, strict=True))
            records, end = runner.run(inputs, totals, LOOP_BUDGET)
            cases += 1
            if end == "budget_exceeded" or end.startswith("runtime_error"):
                incomplete += 1
            for key, total in totals.items():
                record = records[key]
                total["visits"] += record["visits"]
                total["evaluation_errors"] += record["error"] is not None
                if (
                    record["violation"] is not None
                    and total["violation_witness"] is None
                ):
                    total["violation_witness"] = {
                        "inputs": inputs,
                        "state": record["state"],
                        "visit": record["violation"],
                    }
        disagreements = []
        for key, t in totals.items():
            matches = None
            if t["status"] == "VERIFIED":
                matches = t["visits"] > 0 and t["violation_witness"] is None
            elif t["status"] == "UNREACHABLE":
                matches = t["visits"] == 0
            elif t["status"] == "COUNTEREXAMPLE":
                matches = t["violation_witness"] is not None
            if matches is False or t["evaluation_errors"]:
                disagreements.append(key)
        checks[program] = {
            "inputs_checked": cases,
            "incomplete_inputs": incomplete,
            "solver_disagreements": disagreements,
            "claims": totals,
        }
    output = {
        "input_domain": [-12, 12],
        "programs": checks,
        "inputs_checked": sum(b["inputs_checked"] for b in checks.values()),
        "incomplete_inputs": sum(b["incomplete_inputs"] for b in checks.values()),
        "solver_disagreements": {
            p: b["solver_disagreements"]
            for p, b in checks.items()
            if b["solver_disagreements"]
        },
        "scope": "Concrete checks validate predicates and phase semantics, not the English translation; UNKNOWN predictions remain unchanged.",
    }
    args.output.write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps({k: v for k, v in output.items() if k != "programs"}, indent=2))
    if output["incomplete_inputs"] or output["solver_disagreements"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
