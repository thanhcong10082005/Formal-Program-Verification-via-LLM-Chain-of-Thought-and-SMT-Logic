"""Paired metrics, uncertainty and reference-sensitivity for the frozen benchmark."""

import argparse
import json
import math
import random
from collections import Counter
from pathlib import Path

from benchmark_narrative_250 import DEFAULT_OUT, check_sources, load, sha
from run_narrative_baseline_a import save
from score_narrative_baselines import metrics

METHODS = ("proposed_scoped_ir", "baseline_a")


def compare(ids, truth, pred, *, bootstrap=2000):
    result = {
        m: metrics([truth[p] for p in ids], [pred[m, p]["label"] for p in ids])
        for m in METHODS
    }
    correct = {
        m: [(pred[m, p]["label"] == "TRUE") == (truth[p] == "TRUE") for p in ids]
        for m in METHODS
    }
    wins = sum(
        a and not b
        for a, b in zip(correct[METHODS[0]], correct[METHODS[1]], strict=True)
    )
    losses = sum(
        b and not a
        for a, b in zip(correct[METHODS[0]], correct[METHODS[1]], strict=True)
    )
    discordant = wins + losses
    pvalue = (
        min(
            1,
            2
            * sum(math.comb(discordant, k) for k in range(min(wins, losses) + 1))
            / 2**discordant,
        )
        if discordant
        else 1.0
    )
    delta = {
        key: result[METHODS[0]][key] - result[METHODS[1]][key]
        for key in ("accuracy", "f1_true", "macro_f1")
    }
    rng = random.Random(20261205)
    samples = {key: [] for key in delta}
    for _ in range(bootstrap):
        draw = rng.choices(ids, k=len(ids))
        stats = {
            m: metrics([truth[p] for p in draw], [pred[m, p]["label"] for p in draw])
            for m in METHODS
        }
        for key in samples:
            samples[key].append(stats[METHODS[0]][key] - stats[METHODS[1]][key])
    intervals = {}
    for key, values in samples.items():
        values.sort()
        intervals[key] = [
            values[int(0.025 * (bootstrap - 1))],
            values[int(0.975 * (bootstrap - 1))],
        ]
    for m in METHODS:
        decided = [p for p in ids if pred[m, p]["label"] != "UNKNOWN"]
        result[m]["decision_coverage"] = len(decided) / len(ids)
        result[m]["decided_accuracy"] = (
            sum(
                (pred[m, p]["label"] == "TRUE") == (truth[p] == "TRUE") for p in decided
            )
            / len(decided)
            if decided
            else None
        )
        result[m]["true_negatives_from_unknown"] = sum(
            truth[p] == "FALSE" and pred[m, p]["label"] == "UNKNOWN" for p in ids
        )
        result[m]["true_negatives_from_false"] = sum(
            truth[p] == "FALSE" and pred[m, p]["label"] == "FALSE" for p in ids
        )
        result[m]["false_refutations_of_true"] = sum(
            truth[p] == "TRUE" and pred[m, p]["label"] == "FALSE" for p in ids
        )
    return {
        "dummy_baselines": {
            label: metrics([truth[p] for p in ids], [label] * len(ids))
            for label in ("TRUE", "FALSE")
        },
        "n": len(ids),
        "reference_counts": dict(Counter(truth[p] for p in ids)),
        "methods": result,
        "proposed_minus_a": delta,
        "paired_bootstrap_95_percentile_delta": intervals,
        "paired_correctness": {
            "proposed_only_correct": wins,
            "a_only_correct": losses,
            "mcnemar_exact_two_sided_p": pvalue,
        },
        "unknown_causes": {
            m: dict(
                Counter(
                    pred[m, p]["unknown_cause"]
                    for p in ids
                    if pred[m, p]["label"] == "UNKNOWN"
                )
            )
            for m in METHODS
        },
    }


def score(out):
    _, manifest = check_sources(out)
    reference = load(out / "reference.json")
    run_config = load(out / "method_run_config.json")
    if sha((out / "reference.json").read_bytes()) != run_config["reference_sha256"]:
        raise ValueError("Reference changed after method lock")
    data = load(out / "predictions.json")
    if data["errors"]:
        raise ValueError("Resolve orchestration errors first")
    rows = data["rows"]
    pred = {(r["method"], r["program"]): r for r in rows}
    expected = {(m, p) for m in METHODS for p in manifest}
    if len(rows) != 500 or set(pred) != expected:
        raise ValueError("Must retain exactly500 paired outcomes")
    truth = {p: r["label"] for p, r in reference["programs"].items()}
    cohort = load(out / "cohort.json")
    for (_m, p), r in pred.items():
        if r["narrative_sha256"] != cohort["programs"][p]["narrative_sha256"]:
            raise ValueError("Methods saw different CoT")
    groups = {
        "all250": list(manifest),
        **{
            s: [p for p, r in manifest.items() if r["split"] == s]
            for s in ("evaluation235", "development15")
        },
    }
    output = {
        "primary_analysis": "evaluation235",
        "unit": "entire frozen CoT",
        "unknown_policy": "UNKNOWN -> FALSE",
        "reference_provenance": reference["label_source"],
        "reference_sha256": run_config["reference_sha256"],
        "cohort_sha256": run_config["cohort_sha256"],
        "subsets": {key: compare(ids, truth, pred) for key, ids in groups.items()},
        "evaluation235_by_category": {},
        "sensitivity": {},
        "resource_usage": {},
    }
    for cat in sorted({r["category"] for r in manifest.values()}):
        ids = [
            p
            for p, r in manifest.items()
            if r["category"] == cat and r["split"] == "evaluation235"
        ]
        output["evaluation235_by_category"][cat] = compare(ids, truth, pred)
    for name, exclude in [
        ("exclude_wording_sensitive", lambda r: r.get("wording_sensitive", False)),
        (
            "exclude_line_anchor_only",
            lambda r: r.get("error_type") == "line_anchor_only",
        ),
    ]:
        ids = [
            p for p in groups["evaluation235"] if not exclude(reference["programs"][p])
        ]
        if ids:
            output["sensitivity"][name] = compare(ids, truth, pred)
    for m in METHODS:
        calls = []
        for path in (out / "methods" / m / "requests").glob("*.json"):
            calls.extend(load(path))
        output["resource_usage"][m] = {
            "recorded_calls": len(calls),
            "responses": sum("tokens_out" in c for c in calls),
            "request_failures": sum("error_type" in c for c in calls),
            "tokens_in": sum(c.get("tokens_in", 0) for c in calls),
            "tokens_out": sum(c.get("tokens_out", 0) for c in calls),
            "sum_observed_request_seconds": sum(c["elapsed_seconds"] for c in calls),
            "sum_job_seconds": sum(pred[m, p]["elapsed_seconds"] for p in manifest),
            "note": "HTTP attempts hidden inside network-client retries are not counted as model responses; summed latencies include shared-rate waiting and are not wall-clock runtime.",
        }
    save(out / "metrics.json", output)
    print(json.dumps(output["subsets"]["evaluation235"], indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    score(args.out)


if __name__ == "__main__":
    main()
