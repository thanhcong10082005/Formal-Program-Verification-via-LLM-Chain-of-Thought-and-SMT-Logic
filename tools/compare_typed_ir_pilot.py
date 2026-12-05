"""Compare typed IR predictions against the fixed prior72-excerpt benchmark."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from score_narrative_baselines import metrics


def compare(cohort, reference, result, previous):
    if result.get("errors") or set(result["programs"]) != set(cohort["programs"]):
        raise ValueError("All15 programs must finish before comparing metrics")
    rows = []
    for program, batch in cohort["programs"].items():
        new = result["programs"][program]
        if (
            new["narrative"] != batch["narrative"]
            or new["narrative_sha256"] != batch["narrative_sha256"]
        ):
            raise ValueError("CoT changed")
        if set(new["rows"]) != set(batch["segments"]):
            raise ValueError("Excerpt IDs changed")
        for step, segment in batch["segments"].items():
            row = new["rows"][step]
            if (
                row["sentence"] != segment["quote"]
                or reference["programs"][program]["segments"][step]["quote"]
                != segment["quote"]
            ):
                raise ValueError("Excerpt text changed")
            stage = None
            if row["label"] == "UNKNOWN":
                stage = (
                    "ir_or_scope_unsupported"
                    if row.get("unsupported_reason")
                    else "fidelity_audit"
                    if not row["audit_pass"]
                    else row.get("predicate", {}).get("status", "no_solver_result")
                )
            rows.append(
                {
                    "program": program,
                    "id": step,
                    "quote": segment["quote"],
                    "reference": reference["programs"][program]["segments"][step][
                        "label"
                    ],
                    "previous": segment["proposed_raw"],
                    "typed_ir": row["label"],
                    "kind": row.get("kind"),
                    "phase": row.get("phase"),
                    "line": row.get("line"),
                    "expression": row.get("expression"),
                    "unknown_stage": stage,
                    "unsupported_reason": row.get("unsupported_reason"),
                    "audit": row.get("audit"),
                    "solver": row.get("predicate"),
                }
            )
    truth = [r["reference"] for r in rows]
    old_stats = metrics(truth, [r["previous"] for r in rows])
    new_stats = metrics(truth, [r["typed_ir"] for r in rows])
    if old_stats != previous["segment_metrics"]["proposed"]:
        raise ValueError("Prior metric reproduction differs")
    return {
        "programs": len(cohort["programs"]),
        "excerpts": len(rows),
        "unknown_policy": "UNKNOWN -> FALSE",
        "positive_class": "TRUE",
        "previous": old_stats,
        "typed_ir": new_stats,
        "unknown_reduction": old_stats["unknown_mapped_to_false"]
        - new_stats["unknown_mapped_to_false"],
        "unknown_stages": dict(
            Counter(r["unknown_stage"] for r in rows if r["unknown_stage"])
        ),
        "unknown_to_decided": [
            r for r in rows if r["previous"] == "UNKNOWN" and r["typed_ir"] != "UNKNOWN"
        ],
        "decided_to_unknown": [
            r for r in rows if r["previous"] != "UNKNOWN" and r["typed_ir"] == "UNKNOWN"
        ],
        "changed_labels": [r for r in rows if r["previous"] != r["typed_ir"]],
        "rows": rows,
        "caveat": "Same fixed CoT, excerpts and existing agent-reviewed reference. New IR, phase-aware grounding and phase/domain-aware audit form a combined change, not a single-factor ablation; this small cohort cannot establish general gains or perfect translation fidelity.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--benchmark",
        type=Path,
        default=Path("benchmarks/narrative_cot_baselines_20261205"),
    )
    args = parser.parse_args()
    cohort_path = args.benchmark / "cohort.json"
    reference = json.loads((args.benchmark / "reference.json").read_text())
    result = json.loads(args.result.read_text())
    digest = hashlib.sha256(cohort_path.read_bytes()).hexdigest()
    if result["cohort_sha256"] != digest or reference["cohort_sha256"] != digest:
        parser.error("Cohort hash mismatch")
    output = compare(
        json.loads(cohort_path.read_text()),
        reference,
        result,
        json.loads((args.benchmark / "metrics.json").read_text()),
    )
    output["cohort_sha256"] = digest
    output["reference_sha256"] = hashlib.sha256(
        (args.benchmark / "reference.json").read_bytes()
    ).hexdigest()
    args.output.write_text(json.dumps(output, indent=2) + "\n")
    for name in ("previous", "typed_ir"):
        stat = output[name]
        print(name, json.dumps(stat))
    print("Unknown reduction:", output["unknown_reduction"])


if __name__ == "__main__":
    main()
