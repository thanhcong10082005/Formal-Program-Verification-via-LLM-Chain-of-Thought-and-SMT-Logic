"""Diagnostic grouping of frozen predictions; never changes labels or verdicts."""

from collections import Counter

from benchmark_narrative_250 import DEFAULT_OUT, load
from run_narrative_baseline_a import save


def proposed_cause(row):
    if "rows" not in row["result"]:
        return row["unknown_cause"]
    item = row["result"]["rows"]["__cot__"]
    reason = str(item.get("unsupported_reason", ""))
    if "at most 12 items" in reason:
        return "BUNDLE_LIMIT_12"
    if reason.startswith("UPSTREAM_ERROR:"):
        return "UPSTREAM_API_OR_PARSE"
    if "Explicit never-executes claim needs UNREACHABLE" in reason:
        return "GLOBAL_DEAD_INTENT_GATE"
    if "validation error" in reason:
        return "IR_SCHEMA_VALIDATION"
    if reason:
        return "OTHER_COMPILE_OR_INTENT"
    if not item.get("audit_pass"):
        return "FIDELITY_AUDIT"
    return "SMT_OR_COVERAGE"


def analyze(out=DEFAULT_OUT):
    data = load(out / "predictions.json")
    refs = load(out / "reference.json")["programs"]
    manifest = load(out / "manifest.json")
    diagnostics = []
    for row in data["rows"]:
        p = row["program"]
        truth = refs[p]["label"]
        label = row["label"]
        record = {
            "program": p,
            "method": row["method"],
            "split": manifest[p]["split"],
            "reference": truth,
            "raw_prediction": label,
            "binary_prediction": "TRUE" if label == "TRUE" else "FALSE",
            "correct_under_unknown_false": (label == "TRUE") == (truth == "TRUE"),
        }
        if label == "UNKNOWN":
            record["diagnostic_group"] = (
                proposed_cause(row)
                if row["method"] == "proposed_scoped_ir"
                else row["unknown_cause"]
            )
        if row["method"] == "proposed_scoped_ir" and "rows" in row["result"]:
            item = row["result"].get("rows", {}).get("__cot__", {})
            record["detail"] = (
                row["result"].get("reason")
                or item.get("unsupported_reason")
                or item.get("audit")
                or item.get("verification")
            )
        else:
            record["detail"] = row["result"].get("claim_results", row["result"])
        diagnostics.append(record)
    save(
        out / "diagnostics.json",
        {
            "note": "Descriptive post-run grouping, no regrading, annotation changes or method tuning. Groups do not establish semantic translation correctness.",
            "rows": diagnostics,
            "unknown_by_method_evaluation235": {
                m: dict(
                    Counter(
                        r["diagnostic_group"]
                        for r in diagnostics
                        if r["method"] == m
                        and r["split"] == "evaluation235"
                        and r["raw_prediction"] == "UNKNOWN"
                    )
                )
                for m in ("proposed_scoped_ir", "baseline_a")
            },
            "misclassifications_evaluation235": [
                {k: v for k, v in r.items() if k != "detail"}
                for r in diagnostics
                if r["split"] == "evaluation235"
                and not r["correct_under_unknown_false"]
            ],
        },
    )


if __name__ == "__main__":
    analyze()
