"""Score frozen narrative comparisons with prediction UNKNOWN mapped to FALSE."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

METHODS = (
    "proposed",
    "direct_judge",
    "trace_judge",
    "etf",
    "referee",
    "geval",
    "always_true",
)


def binary_prediction(label):
    if label not in ("TRUE", "FALSE", "UNKNOWN"):
        raise ValueError(f"Invalid prediction label: {label!r}")
    return label == "TRUE"


def metrics(reference, predictions):
    if len(reference) != len(predictions) or not reference:
        raise ValueError("Expected equally sized nonempty reference/prediction lists")
    if any(label not in ("TRUE", "FALSE") for label in reference):
        raise ValueError(
            "Reference labels must be established independently as TRUE/FALSE"
        )
    pairs = [
        (t == "TRUE", binary_prediction(p))
        for t, p in zip(reference, predictions, strict=True)
    ]
    tp = sum(t and p for t, p in pairs)
    tn = sum(not t and not p for t, p in pairs)
    fp = sum(not t and p for t, p in pairs)
    fn = sum(t and not p for t, p in pairs)

    def divide(a, b):
        return a / b if b else 0.0

    f1_true = divide(2 * tp, 2 * tp + fp + fn)
    f1_false = divide(2 * tn, 2 * tn + fp + fn)
    return {
        "n": len(pairs),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "accuracy": (tp + tn) / len(pairs),
        "precision_true": divide(tp, tp + fp),
        "recall_true": divide(tp, tp + fn),
        "f1_true": f1_true,
        "f1_false": f1_false,
        "macro_f1": (f1_true + f1_false) / 2,
        "balanced_accuracy": (divide(tp, tp + fn) + divide(tn, tn + fp)) / 2,
        "raw_predictions": dict(Counter(predictions)),
        "unknown_mapped_to_false": predictions.count("UNKNOWN"),
        "binary_predictions": dict(
            Counter("TRUE" if binary_prediction(p) else "FALSE" for p in predictions)
        ),
    }


def score(cohort, reference, baseline):
    predictions = {(r["program"], r["step"]): r for r in baseline["rows"]}
    expected = {
        (p, s)
        for p, b in cohort["programs"].items()
        for s in [*b["segments"], "__cot__"]
    }
    if set(predictions) != expected or len(predictions) != len(baseline["rows"]):
        raise ValueError("Baseline predictions must cover the exact frozen cohort")
    segment_rows, whole_rows = [], []
    for program, batch in cohort["programs"].items():
        ref = reference["programs"][program]
        if set(ref["segments"]) != set(batch["segments"]):
            raise ValueError("Reference segment IDs differ from cohort")
        for step, segment in batch["segments"].items():
            record = ref["segments"][step]
            if record["quote"] != segment["quote"]:
                raise ValueError("Reference quote differs from frozen text")
            segment_rows.append(
                {
                    "program": program,
                    "step": step,
                    "quote": segment["quote"],
                    "reference": record["label"],
                    "proposed": segment["proposed_raw"],
                    **{
                        m: predictions[program, step][m]
                        for m in METHODS
                        if m not in ("proposed", "always_true")
                    },
                    "always_true": "TRUE",
                }
            )
        whole_rows.append(
            {
                "program": program,
                "step": "__cot__",
                "reference": ref["whole_cot"]["label"],
                "proposed": batch["proposed_whole_raw"],
                **{
                    m: predictions[program, "__cot__"][m]
                    for m in METHODS
                    if m not in ("proposed", "always_true")
                },
                "always_true": "TRUE",
            }
        )

    def summarize(rows):
        return {
            m: metrics([r["reference"] for r in rows], [r[m] for r in rows])
            for m in METHODS
        }

    sensitivity = [r for r in whole_rows if r["program"] != "conditionals/p0011.py"]
    return {
        "prediction_unknown_policy": "UNKNOWN -> FALSE; not an automatic error if the reference is FALSE",
        "positive_class": "TRUE",
        "zero_division": 0,
        "segment_reference_counts": dict(Counter(r["reference"] for r in segment_rows)),
        "whole_cot_reference_counts": dict(Counter(r["reference"] for r in whole_rows)),
        "segment_metrics": summarize(segment_rows),
        "whole_cot_metrics": summarize(whole_rows),
        "whole_cot_sensitivity_excluding_wording_sensitive_case": summarize(
            sensitivity
        ),
        "segments": segment_rows,
        "whole_cots": whole_rows,
        "excluded_nonverbatim_candidates": cohort["excluded_candidates"],
        "limitations": [
            "Agent-reviewed semantic reference, not independent human annotations.",
            "Segment cohort is strongly imbalanced and misses errors elsewhere in the original CoTs.",
            "Whole-CoT Proposed uses a conservative conjunction over all original extracted candidates; it does not prove extraction completeness.",
            "Whole-CoT conditionals/p0011.py is wording-sensitive; the 14-program sensitivity is reported separately.",
            "Same MiniCPM family generated and judged explanations; baseline variants adapt the published rubrics and use full context.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cohort = json.loads(args.cohort.read_text())
    reference = json.loads(args.reference.read_text())
    baseline = json.loads(args.predictions.read_text())
    digest = hashlib.sha256(args.cohort.read_bytes()).hexdigest()
    if reference["cohort_sha256"] != digest or baseline["cohort_sha256"] != digest:
        parser.error("Cohort hash mismatch")
    if baseline.get("errors"):
        parser.error("Baseline run has unresolved errors")
    result = score(cohort, reference, baseline)
    result["cohort_sha256"] = digest
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    for method, stats in result["segment_metrics"].items():
        print(
            method,
            "accuracy",
            round(stats["accuracy"] * 100, 2),
            "P",
            round(stats["precision_true"] * 100, 2),
            "R",
            round(stats["recall_true"] * 100, 2),
            "F1",
            round(stats["f1_true"] * 100, 2),
            "macroF1",
            round(stats["macro_f1"] * 100, 2),
        )


if __name__ == "__main__":
    main()
