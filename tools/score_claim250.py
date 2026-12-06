"""Paired claim metrics with program-cluster bootstrap; UNKNOWN maps to FALSE."""

import json
import random
from collections import Counter

from benchmark_claim250 import OUT, check
from benchmark_narrative_250 import load
from run_claim250_methods import reference_lock
from run_narrative_baseline_a import save
from score_narrative_baselines import metrics

METHODS = ("proposed_scoped_ir", "baseline_a")


def confusion_scores(counts):
    tp, fp, tn, fn = counts

    def divide(x, y):
        return x / y if y else 0

    f1t = divide(2 * tp, 2 * tp + fp + fn)
    f1f = divide(2 * tn, 2 * tn + fp + fn)
    return {
        "accuracy": divide(tp + tn, tp + fp + tn + fn),
        "f1_true": f1t,
        "macro_f1": (f1t + f1f) / 2,
    }


def compare(programs, cohort, ref, pred, bootstrap=2000):
    keys = [(p, k) for p in programs for k in cohort[p]["segments"]]
    truth = [ref[p]["segments"][k]["label"] for p, k in keys]
    result = {
        m: metrics(truth, [pred[m, p, k]["label"] for p, k in keys]) for m in METHODS
    }
    program_counts = {m: [] for m in METHODS}
    for m in METHODS:
        for p in programs:
            ks = list(cohort[p]["segments"])
            s = metrics(
                [ref[p]["segments"][k]["label"] for k in ks],
                [pred[m, p, k]["label"] for k in ks],
            )
            program_counts[m].append([s[k] for k in ["tp", "fp", "tn", "fn"]])
        result[m]["program_macro_accuracy"] = sum(
            confusion_scores(c)["accuracy"] for c in program_counts[m]
        ) / len(programs)
        decided = [(p, k) for p, k in keys if pred[m, p, k]["label"] != "UNKNOWN"]
        result[m]["decision_coverage"] = len(decided) / len(keys)
        result[m]["decided_accuracy"] = (
            sum(
                (pred[m, p, k]["label"] == "TRUE")
                == (ref[p]["segments"][k]["label"] == "TRUE")
                for p, k in decided
            )
            / len(decided)
            if decided
            else None
        )
        result[m]["tn_from_unknown"] = sum(
            ref[p]["segments"][k]["label"] == "FALSE"
            and pred[m, p, k]["label"] == "UNKNOWN"
            for p, k in keys
        )
        result[m]["tn_from_false"] = sum(
            ref[p]["segments"][k]["label"] == "FALSE"
            and pred[m, p, k]["label"] == "FALSE"
            for p, k in keys
        )
    rng = random.Random(20261206)
    draws = {s: [] for s in ["accuracy", "f1_true", "macro_f1"]}
    for _ in range(bootstrap):
        indices = rng.choices(range(len(programs)), k=len(programs))
        scores = {
            m: confusion_scores(
                [sum(program_counts[m][i][j] for i in indices) for j in range(4)]
            )
            for m in METHODS
        }
        for s in draws:
            draws[s].append(scores[METHODS[0]][s] - scores[METHODS[1]][s])
    intervals = {}
    for s, vs in draws.items():
        vs.sort()
        intervals[s] = [
            vs[int(0.025 * (bootstrap - 1))],
            vs[int(0.975 * (bootstrap - 1))],
        ]
    return {
        "programs": len(programs),
        "claims": len(keys),
        "reference_counts": dict(Counter(truth)),
        "methods": result,
        "dummy_baselines": {
            label: metrics(truth, [label] * len(keys)) for label in ["TRUE", "FALSE"]
        },
        "proposed_minus_a": {
            s: result[METHODS[0]][s] - result[METHODS[1]][s] for s in draws
        },
        "program_cluster_bootstrap_95_percentile_delta": intervals,
        "unknown_causes": {
            m: dict(
                Counter(
                    pred[m, p, k]["unknown_cause"]
                    for p, k in keys
                    if pred[m, p, k]["label"] == "UNKNOWN"
                )
            )
            for m in METHODS
        },
    }


def score(out=OUT):
    _, manifest, _ = check(out)
    cohort = load(out / "cohort.json")["programs"]
    reference = load(out / "reference.json")
    run_config = load(out / "method_run_config.json")
    if reference_lock(out) != run_config["reference_sha256"]:
        raise ValueError("Reference changed")
    data = load(out / "predictions.json")
    if data["errors"]:
        raise ValueError("Incomplete run")
    expected = {
        (m, p, k) for p, b in cohort.items() for k in b["segments"] for m in METHODS
    }
    rows = data["rows"]
    pred = {(r["method"], r["program"], r["claim_id"]): r for r in rows}
    if len(rows) != len(expected) or set(pred) != expected:
        raise ValueError("Every claim needs exactly one verdict from each method")
    for (_, p, k), r in pred.items():
        if (
            r["quote"] != cohort[p]["segments"][k]["quote"]
            or r["narrative_sha256"] != cohort[p]["narrative_sha256"]
        ):
            raise ValueError("Methods saw different claims/context")
    ref = reference["programs"]
    groups = {
        "all250": list(manifest),
        **{
            s: [p for p, r in manifest.items() if r["split"] == s]
            for s in ["evaluation235", "development15"]
        },
    }
    result = {
        "unit": "individual frozen extracted claim",
        "primary_analysis": "evaluation235",
        "unknown_policy": "UNKNOWN -> FALSE",
        "reference_provenance": reference["label_source"],
        "reference_sha256": run_config["reference_sha256"],
        "cohort_sha256": run_config["cohort_sha256"],
        "subsets": {s: compare(ps, cohort, ref, pred) for s, ps in groups.items()},
        "by_category": {
            cat: compare(
                [p for p in groups["evaluation235"] if manifest[p]["category"] == cat],
                cohort,
                ref,
                pred,
            )
            for cat in sorted({r["category"] for r in manifest.values()})
        },
        "resource_usage": {},
    }
    result["sensitivity"] = {}
    for name, reject in [
        ("exclude_wording_sensitive", lambda r: r.get("wording_sensitive", False)),
        (
            "exclude_line_anchor_only",
            lambda r: r.get("error_type") == "line_anchor_only",
        ),
    ]:
        filtered = {
            p: {
                **cohort[p],
                "segments": {
                    k: v
                    for k, v in cohort[p]["segments"].items()
                    if not reject(ref[p]["segments"][k])
                },
            }
            for p in groups["evaluation235"]
        }
        programs = [p for p, b in filtered.items() if b["segments"]]
        if programs:
            result["sensitivity"][name] = compare(programs, filtered, ref, pred)
    for m in METHODS:
        counts = Counter()
        for path in (out / "methods" / m / "requests").glob("*.json"):
            for r in load(path):
                counts["recorded_calls"] += 1
                counts["responses"] += int("tokens_out" in r)
                counts["tokens_in"] += r.get("tokens_in", 0)
                counts["tokens_out"] += r.get("tokens_out", 0)
                counts["call_errors"] += int("error_type" in r)
        result["resource_usage"][m] = dict(counts)
    save(out / "metrics.json", result)
    print(json.dumps(result["subsets"]["evaluation235"], indent=2))
    lines = [
        "# Claim benchmark on 250 unchanged CoTs",
        "",
        "This experiment supersedes the interrupted whole-CoT adaptation. One extracted quote/claim is one evaluation unit; the full unchanged CoT accompanies every quote. All claims are identical across both methods. Integer input domain [-12,12]. UNKNOWN maps to FALSE, TRUE is positive.",
        "",
        "The 15 development programs reuse the exact72 pilot excerpts and reference labels. The235 remaining CoTs receive truth-blind factual extraction plus a separate coverage audit; there is no fixed claim count or filter for SMT representability. Unsupported claims remain in evaluation. AI-reviewed references are locked before method verdicts; they are not human gold. Existing whole-CoT TRUE reviews support verbatim constituent claims; exact previously reviewed false assertions retain their counterexamples. Other claims in incorrect CoTs are independently reviewed. Whole-CoT FALSE is never propagated to all its subclaims.",
        "",
        "Frozen source, CoT, quote, reference and runner hashes prevent silent resume changes. Every Proposed job receives exactly one quote, with its own IR bundle; the12-obligation cap applies per quote, never to the entire walkthrough. Baseline A receives the same raw quote and full context, without Proposed IR or reference labels. Existing prompts, bounded repairs, audits and SMT algorithms remain unchanged. Output truncations, invalid program points and exhausted transport failures are UNKNOWN, not dropped or resampled.",
        "",
        "## Results",
        "",
    ]
    for subset, group in result["subsets"].items():
        lines += [
            f"### {subset}: {group['programs']} programs, {group['claims']} claims",
            "",
            f"Reference distribution: {group['reference_counts']}.",
            "",
            "| Method | Accuracy | F1 TRUE | Macro F1 | UNKNOWN | TP/FP/TN/FN |",
            "|---|---:|---:|---:|---:|---|",
        ]
        for method, stats in [
            *group["methods"].items(),
            *[
                (f"always_{label}", stats)
                for label, stats in group["dummy_baselines"].items()
            ],
        ]:
            lines.append(
                f"| {method} | {stats['accuracy']:.2%} | {stats['f1_true']:.2%} | {stats['macro_f1']:.2%} | {stats['unknown_mapped_to_false']} | {stats['tp']}/{stats['fp']}/{stats['tn']}/{stats['fn']} |"
            )
        lines += [
            "",
            "95% bootstrap intervals for Proposed minus A (resampling entire programs to preserve within-program claim dependence):",
            "",
            "```json",
            json.dumps(
                group["program_cluster_bootstrap_95_percentile_delta"], indent=2
            ),
            "```",
            "",
        ]
    lines += [
        "## Limitations",
        "",
        "The original72 pilot excerpts were selected earlier and can be easier than exhaustive new extraction. Development and evaluation results must remain separate. Extraction/coverage auditing is model-assisted and does not prove that all CoT facts were captured. Gold references are AI-reviewed and can contain interpretation mistakes. No single whole-CoT label is inferred from selected-claim metrics. Previous whole-CoT predictions were observed before correcting the evaluation unit, so this is a corrected protocol, not a pristine new blind test. No test-derived change to IR or method prompts is introduced. Bootstrap intervals describe program sampling variation, not reference-label or model-seed uncertainty.",
        "",
        "## Reproduce",
        "",
        "```sh",
        ".venv/bin/python tools/benchmark_claim250.py init",
        ".venv/bin/python tools/benchmark_claim250.py mine",
        ".venv/bin/python tools/benchmark_claim250.py seed-reference",
        "# Review every remaining factual claim against code and full context; populate reference_draft.json.",
        ".venv/bin/python tools/benchmark_claim250.py audit-eligibility",
        ".venv/bin/python tools/benchmark_claim250.py seed-reference",
        ".venv/bin/python tools/benchmark_claim250.py finalize-claims",
        ".venv/bin/python tools/benchmark_claim250.py lock-reference",
        "# Commit the locked corpus/reference before evaluated-method requests.",
        ".venv/bin/python tools/run_claim250_experiment.py",
        ".venv/bin/python tools/score_claim250.py",
        "```",
        "",
        "Never regenerate the source CoTs. Existing successful extraction, references and verdicts are immutable on resume. TokenLab extraction has a shared30/minute ceiling; evaluated methods share a conservative18/minute limiter with8 HTTP workers to avoid the endpoint20/minute behavior observed earlier. Both include internal HTTP retries and remain below the requested30/minute ceiling.",
        "",
    ]
    lines += [
        "",
        "## Reference sensitivity",
        "",
        "Selected wording-dependent and line-anchor-only references are flagged before verdicts. Sensitivity analyses excluding those claims appear in metrics.json; no predictions or references are regraded.",
        "",
        "Nonfactual discourse and duplicate coverage fragments are logged in nonclaim_exclusions.json. Unsupported factual assertions remain in the benchmark. All raw extraction/coverage responses and manual quote bindings are retained.",
        "",
    ]
    (out / "README.md").write_text("\n".join(lines))


if __name__ == "__main__":
    score()
