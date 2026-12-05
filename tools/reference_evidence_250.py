"""Independent CPython observations for semantic reference review, never SMT labels.

Full finite grid for <=3 inputs when all runs finish within budget; deterministic
capped sampling for wider inputs. A budget observation is NOT a termination proof.
"""

import argparse
import ast
import itertools
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from run_narrative_baseline_a import save

from astverifier.shared.anchors import assign_ids
from astverifier.shared.concrete_probes import Probe, Runner

ROOT = Path(__file__).resolve().parents[1]
VALUES = [0, 1, -1, 2, -2, 12, -12, *range(3, 12), *range(-11, -2)]


class Observe(Runner):
    def _hook(self, key, env):
        self.current_last = {
            "line": int(key),
            "state": {k: v for k, v in env.items() if type(v) in (int, bool)},
        }
        return super()._hook(key, env)


def evidence(program):
    source = (ROOT / "dataset_250" / program).read_text()
    tree = ast.parse(source)
    probes = [
        Probe(str(n.lineno), nid.as_string(), "True")
        for n, nid in assign_ids(tree).items()
        if isinstance(n, ast.stmt) and not isinstance(n, ast.FunctionDef)
    ]
    runner = Observe(source, probes)
    total = 25 ** len(runner.params)
    cap = total if len(runner.params) <= 3 else min(total, 4096)
    counts = {}
    witnesses = {}
    lines = set()
    tried = 0
    for values in itertools.islice(
        itertools.product(VALUES, repeat=len(runner.params)), cap
    ):
        inputs = dict(zip(runner.params, values, strict=True))
        runner.current_last = None
        records, end = runner.run(inputs, [p.key for p in probes], 2000)
        tried += 1
        counts[end] = counts.get(end, 0) + 1
        for key, record in records.items():
            if record["visits"]:
                lines.add(int(key))
        if end not in witnesses:
            witnesses[end] = {"inputs": inputs, "last_observed": runner.current_last}
        if counts.get("budget_exceeded", 0) >= 32:
            break
    return {
        "program": program,
        "domain": [-12, 12],
        "domain_size": total,
        "inputs_tried": tried,
        "exhaustive_inputs": tried == total,
        "all_executions_finished": not any(
            k == "budget_exceeded" or k.startswith("runtime_error") for k in counts
        ),
        "outcomes": counts,
        "witnesses": witnesses,
        "reached_lines": sorted(lines),
        "note": "CPython observations only; no CoT labels, SMT formula, or method verdict used. Step-budget exhaustion is not proof of nontermination.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "benchmarks/narrative_cot_250_20261205/reference_evidence",
    )
    args = parser.parse_args()
    ids = json.loads((ROOT / "dataset_250/program_ids_250.json").read_text())
    pending = [
        p for p in ids if not (args.out / (p.replace("/", "_") + ".json")).exists()
    ]
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = {pool.submit(evidence, p): p for p in pending}
        for future in as_completed(jobs):
            p = jobs[future]
            try:
                result = future.result()
            except Exception as exc:
                result = {
                    "program": p,
                    "error": type(exc).__name__,
                    "note": "Evidence unavailable; manual semantic review still required.",
                }
            save(args.out / (p.replace("/", "_") + ".json"), result)
            print(
                "evidence",
                p,
                result.get("inputs_tried"),
                result.get("outcomes", result.get("error")),
                flush=True,
            )


if __name__ == "__main__":
    main()
