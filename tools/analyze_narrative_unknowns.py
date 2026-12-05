"""Diagnose the frozen 55 UNKNOWNs and run explicitly reviewed offline examples.

This experiment does not repair production extraction or replace benchmark scores.
"""

import argparse
import ast
import hashlib
import json
from collections import Counter
from pathlib import Path

from astverifier.core.pipeline import run_pipeline

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "benchmarks/narrative_cot_baselines_20261205"

# Manual semantic review of the frozen audit failures; IDs refer to unchanged CoTs.
AUDIT_SUBTYPES = {
    "assignment_after_mapped_to_before": {
        "arithmetic/p0026.py": ("1", "2", "3", "5"),
        "conditionals/p0011.py": ("1",),
        "conditionals/p0018.py": ("1",),
        "loops/p0029.py": ("1",),
        "unreachable/p0001.py": ("4",),
        "unreachable/p0005.py": ("1",),
        "unreachable/p0007.py": ("1", "2"),
        "unreachable/p0009.py": ("1", "2", "3"),
        "unreachable/p0012.py": ("1",),
        "unreachable/p0018.py": ("2", "3"),
        "unreachable/p0023.py": ("1", "2", "3"),
    },
    "code_description_is_not_state_truth": {
        "arithmetic/p0026.py": ("4",),
        "conditionals/p0018.py": ("2", "5", "8"),
        "loops/p0080.py": ("7",),
        "unreachable/p0001.py": ("1",),
        "unreachable/p0012.py": ("8",),
    },
    "transition_needs_pre_and_post_state": {
        "loops/p0029.py": ("3", "4"),
        "loops/p0080.py": ("4",),
    },
    "initial_visit_strengthened_to_every_visit": {"loops/p0080.py": ("2",)},
    "audit_lost_fixed_input_domain": {"unreachable/p0012.py": ("7", "9")},
    "audit_flags_contradict_valid_mapping_and_reason": {"unreachable/p0030.py": ("3",)},
}

# Manually reviewed alternative formalizations, not an automatic repair algorithm.
# No source quote, CoT, reference label or original extraction is overwritten.
TRIALS = [
    (
        "arithmetic/p0026.py",
        "2",
        4,
        "q == n // 11",
        "STATE",
        "after assignment L3, before L4 in the same basic block",
    ),
    (
        "unreachable/p0018.py",
        "1",
        5,
        "s1 == a + b",
        "STATE",
        "after assignment L4, before L5; s1 is now initialized",
    ),
    (
        "unreachable/p0012.py",
        "2",
        3,
        "(not (-12 <= _initial_x <= -1)) or (x < 0)",
        "STATE",
        "encode Boolean implication as not A or B; no timing change",
    ),
    (
        "unreachable/p0007.py",
        "3",
        4,
        "not (r >= 5)",
        "STATE",
        "guard falsity is a STATE claim at the guard, not UNREACHABLE at its line",
    ),
    (
        "unreachable/p0001.py",
        "2",
        3,
        "not (a > 10 and a < 5)",
        "STATE",
        "negate the stated guard instead of substituting the constant False",
    ),
    (
        "unreachable/p0012.py",
        "7",
        9,
        "0 <= c <= 12",
        "STATE",
        "unchanged predicate and anchor; explicitly apply the fixed input domain",
    ),
    (
        "unreachable/p0012.py",
        "9",
        9,
        "not (c < 0 or c > 100)",
        "STATE",
        "unchanged predicate and anchor; the bounded domain was already supplied to Z3",
    ),
    (
        "unreachable/p0030.py",
        "3",
        10,
        "m == max(a, b, c)",
        "STATE",
        "unchanged predicate and anchor; exact post-branch/pre-L10 state",
    ),
    (
        "unreachable/p0030.py",
        "3",
        10,
        "m == max(a, max(b, c))",
        "STATE",
        "equivalent integer max lowering to two-argument calls; the current SMT translator rejects max with three arguments",
    ),
    (
        "unreachable/p0023.py",
        "5",
        7,
        "not (ok == 0)",
        "STATE",
        "the operand is a Boolean comparison, so E is False can be normalized to not E",
    ),
    (
        "unreachable/p0009.py",
        "2",
        7,
        "(not (x < 0)) or (ax == -x)",
        "STATE",
        "move to branch merge while retaining the source condition x<0",
    ),
]
NEGATIVE_CONTROLS = [
    (
        "unreachable/p0009.py",
        "2",
        7,
        "ax == -x",
        "STATE",
        "UNFAITHFUL: moving to merge without retaining x<0 strengthens the CoT",
    ),
    (
        "conditionals/p0018.py",
        "2",
        6,
        "b > m",
        "STATE",
        "UNFAITHFUL: the code tests b>m, which does not say it is always true",
    ),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    cohort = json.loads((BASE / "cohort.json").read_text())
    pilot_path = ROOT / cohort["source"]
    pilot_bytes = pilot_path.read_bytes()
    pilot = json.loads(pilot_bytes)
    subtype = {
        (program, step): name
        for name, programs in AUDIT_SUBTYPES.items()
        for program, steps in programs.items()
        for step in steps
    }
    rows = []
    for program, batch in cohort["programs"].items():
        for step, segment in batch["segments"].items():
            if segment["proposed_raw"] != "UNKNOWN":
                continue
            row = pilot["programs"][program]["rows"][step]
            reason = row.get("unsupported_reason")
            predicate = row.get("predicate")
            if predicate:
                category, detail = "anchor_gate", "assignment_after_mapped_to_before"
            elif reason == "invalid syntax":
                category, detail = "syntax", "non_python_implication_or_control_flow"
            elif reason == "comparison operator Is not allowed":
                category, detail = (
                    "boolean_identity_subset",
                    "typed_boolean_identity_can_be_normalized",
                )
            elif reason and "constant False" in reason:
                category, detail = (
                    "guard_false_constant",
                    "falsity_of_expression_is_not_False",
                )
            elif reason and "dead-statement wording" in reason:
                category = "reachability_translation_or_wording"
                detail = (
                    "false_guard_misclassified_as_dead_line"
                    if program != "unreachable/p0030.py"
                    else "never_triggered_wording_ambiguous"
                )
            else:
                category, detail = "semantic_audit", subtype[program, step]
            rows.append(
                {
                    "program": program,
                    "id": step,
                    "quote": segment["quote"],
                    "kind": row["kind"],
                    "line": row["line"],
                    "expression": row["expression"],
                    "blocked_stage": category,
                    "root_cause": detail,
                    "unsupported_reason": reason,
                    "audit": row.get("nli"),
                    "pipeline_result": predicate,
                    "reached_z3": bool(predicate and predicate.get("z3_stats")),
                }
            )
    assert len(rows) == 55
    assert (
        sum(r["blocked_stage"] == "semantic_audit" for r in rows) == len(subtype) == 34
    )
    assert not any(r["reached_z3"] for r in rows)
    trials = []
    for control, entries in ((False, TRIALS), (True, NEGATIVE_CONTROLS)):
        for program, step, line, expression, kind, rationale in entries:
            source = (ROOT / "dataset_250" / program).read_text()
            function = ast.parse(source).body[0]
            domain = (
                " and ".join(f"-12 <= {a.arg} <= 12" for a in function.args.args)
                or "True"
            )
            result = run_pipeline(
                source,
                program_id=program,
                precondition=domain,
                suggested_claims=[
                    {"line": line, "expression": expression, "kind": kind}
                ],
                enable_feedback=False,
                enable_invariants=False,
                do_replay=True,
            )
            item = next(
                r for r in result.claim_results if r.claim_id.startswith("llm_claim_")
            )
            original = pilot["programs"][program]["rows"][step]
            trials.append(
                {
                    "program": program,
                    "id": step,
                    "quote": original["sentence"],
                    "negative_control": control,
                    "rationale": rationale,
                    "original_candidate": {
                        k: original[k] for k in ("kind", "line", "expression")
                    },
                    "reviewed_candidate": {
                        "kind": kind,
                        "line": line,
                        "expression": expression,
                    },
                    "result": item.model_dump(mode="json"),
                }
            )
            print(
                program,
                step,
                "negative_control" if control else "reviewed_example",
                item.status.value,
            )
    assert pilot_path.read_bytes() == pilot_bytes
    args.out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "cohort_sha256": hashlib.sha256(
            (BASE / "cohort.json").read_bytes()
        ).hexdigest(),
        "original_pilot_sha256": hashlib.sha256(pilot_bytes).hexdigest(),
        "unknowns": len(rows),
        "blocked_stage_counts": dict(Counter(r["blocked_stage"] for r in rows)),
        "root_cause_counts": dict(Counter(r["root_cause"] for r in rows)),
        "z3_unknown_or_timeout": 0,
        "reached_z3": 0,
        "reviewed_examples": len(TRIALS),
        "negative_controls": len(NEGATIVE_CONTROLS),
        "reviewed_example_statuses": dict(
            Counter(t["result"]["status"] for t in trials if not t["negative_control"])
        ),
        "negative_control_statuses": dict(
            Counter(t["result"]["status"] for t in trials if t["negative_control"])
        ),
        "scope": "Manual diagnostic examples, not an automatic repair evaluation; no original CoT, candidate, prediction or metric was overwritten.",
    }
    for name, value in (
        ("summary", summary),
        ("unknowns", rows),
        ("reviewed_trials", trials),
    ):
        (args.out_dir / f"{name}.json").write_text(json.dumps(value, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
