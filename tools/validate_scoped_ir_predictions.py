"""Check state/transition SMT verdicts against actual region PRE/POST execution.

Structural checks are recorded separately. No concrete result changes predictions.
"""

import argparse
import ast
import itertools
import json
from pathlib import Path

from astverifier.core.scoped_ir import regions
from astverifier.shared.anchors import assign_ids
from astverifier.shared.concrete_probes import LOOP_BUDGET, Probe, Runner
from astverifier.shared.schemas import PRE_STATE_PREFIX

ROOT = Path(__file__).resolve().parents[1]


def old_expression(text):
    class Old(ast.NodeTransformer):
        def visit_Call(self, node):  # noqa: N802
            node.args = [self.visit(x) for x in node.args]
            return node

        def visit_Name(self, node):  # noqa: N802
            return ast.Name(PRE_STATE_PREFIX + node.id, ast.Load())

    return ast.unparse(
        ast.fix_missing_locations(Old().visit(ast.parse(text, mode="eval").body))
    )


def validate(result):
    checks = {}
    for program, batch in result["programs"].items():
        source = (ROOT / "dataset_250" / program).read_text()
        tree = ast.parse(source)
        ids = assign_ids(tree)
        by_line = {
            n.lineno: nid.as_string()
            for n, nid in ids.items()
            if isinstance(n, ast.stmt)
        }
        region_list = regions(source)
        probes = []
        totals = {}
        structural = []
        for quote_id, row in batch["rows"].items():
            for index, (o, v) in enumerate(
                zip(
                    row.get("obligations", []),
                    row.get("verification", []),
                    strict=False,
                )
            ):
                key = f"{quote_id}:{index}"
                if o["kind"] in ("CODE_TEST", "CODE_ASSERT", "CONTROL"):
                    structural.append(key)
                    continue
                expression = o["expression"]
                post = o["phase"] == "POST"
                start = o["line"]
                end = start
                if o["kind"] == "TRANSITION":
                    block = next(
                        b
                        for a, e, b in region_list
                        if a == start and e == o["end_line"]
                    )
                    end = block[-1].lineno
                assumption = o.get("assumption_expression")
                if assumption:
                    probes.append(
                        Probe(key + ":witness", by_line[start], f"not ({assumption})")
                    )
                    expression = f"not ({old_expression(assumption) if post else assumption}) or ({expression})"
                probes.append(
                    Probe(
                        key,
                        by_line[end],
                        expression,
                        mode="post" if post else "pre",
                        capture_pre=post,
                        snapshot_node_id=by_line[start] if post else None,
                    )
                )
                totals[key] = {
                    "quote_id": quote_id,
                    "kind": o["kind"],
                    "label": v["label"],
                    "visits": 0,
                    "violation_witness": None,
                    "evaluation_errors": 0,
                    "assumption_witness": False if assumption else None,
                }
        if not probes:
            checks[program] = {
                "inputs_checked": 0,
                "structural_obligations": structural,
                "claims": {},
                "incomplete_inputs": 0,
                "disagreements": [],
            }
            continue
        runner = Runner(source, probes)
        assert {p.key for p in probes} <= runner.placed
        cases = incomplete = 0
        for values in itertools.product(range(-12, 13), repeat=len(runner.params)):
            inputs = dict(zip(runner.params, values, strict=True))
            records, end = runner.run(inputs, [p.key for p in probes], LOOP_BUDGET)
            cases += 1
            incomplete += end == "budget_exceeded" or end.startswith("runtime_error")
            for key, total in totals.items():
                rec = records[key]
                total["visits"] += rec["visits"]
                total["evaluation_errors"] += rec["error"] is not None
                if rec["violation"] is not None and total["violation_witness"] is None:
                    total["violation_witness"] = {
                        "inputs": inputs,
                        "state": rec["state"],
                    }
                if (
                    total["assumption_witness"] is not None
                    and records[key + ":witness"]["violation"] is not None
                ):
                    total["assumption_witness"] = True
        disagreements = []
        for key, t in totals.items():
            concrete = (
                (t["visits"] == 0)
                if t["kind"] == "UNREACHABLE"
                else (
                    t["visits"] > 0
                    and t["violation_witness"] is None
                    and t["assumption_witness"] is not False
                )
            )
            if t["evaluation_errors"] or (
                t["label"] != "UNKNOWN" and concrete != (t["label"] == "TRUE")
            ):
                disagreements.append(key)
        checks[program] = {
            "inputs_checked": cases,
            "incomplete_inputs": incomplete,
            "structural_obligations": structural,
            "claims": totals,
            "disagreements": disagreements,
        }
    return {
        "inputs_checked": sum(b["inputs_checked"] for b in checks.values()),
        "incomplete_inputs": sum(b["incomplete_inputs"] for b in checks.values()),
        "disagreements": {
            p: b["disagreements"] for p, b in checks.items() if b["disagreements"]
        },
        "programs": checks,
        "scope": "Actual region entry snapshots and exit predicates, all bounded inputs. Validates SMT formulas/timing, not English fidelity. Structural checks separate; UNKNOWN never promoted.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = validate(json.loads(args.result.read_text()))
    args.output.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "programs"}, indent=2))
    if out["incomplete_inputs"] or out["disagreements"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
