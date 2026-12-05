"""Render paired benchmark metrics without modifying frozen references or methods."""

import json

from benchmark_narrative_250 import DEFAULT_OUT


def report(out=DEFAULT_OUT):
    data = json.loads((out / "metrics.json").read_text())
    methods = [
        ("proposed_scoped_ir", "Proposed scoped IR"),
        ("baseline_a", "Baseline A"),
    ]
    lines = [
        "# Benchmark 250 frozen natural CoTs",
        "",
        "Experiment started 2026-12-05 and continued 2026-12-06. Corpus and references were committed and pushed in `b96468b4` before either method ran. Branch: `codex/benchmark-250-ir-vs-a`.",
        "",
        "## Protocol",
        "",
        "- Same 250 Python programs and identical frozen natural explanations for both methods; integer function inputs in [-12,12].",
        "- Primary unit: **entire explanation**, including all factual assertions. This differs from the earlier 72-excerpt pilot; those scores are not directly comparable.",
        "- Primary analysis: 235 evaluation programs. The 15 development programs used to tune the IR/prompt are reported separately.",
        "- Reference: assistant semantic review of original source and frozen prose, supported by independent CPython observations. **AI-reviewed references, not human gold.** Every FALSE includes an exact quote and code/input witness. See `REFERENCE_RUBRIC.md` for treatment of conditionals, self-corrections and line anchors.",
        "- UNKNOWN maps to FALSE for classification. TRUE is the positive class. Raw UNKNOWN and actual FALSE are also reported separately.",
        "- Same TokenLab model MiniCPM-V-4.7-35B-A3B, temperature 0, seed 42. Requested limit 30 requests/minute; actual shared ceiling 15/minute (including HTTP retries), 4 HTTP workers. Native Z3 operations are serialized.",
        "- Existing Proposed extraction, compiler diagnostics, bounded repair and fidelity audit are unchanged. Whole prose is one `__cot__` excerpt; no selective sentence removal. Existing Baseline A whole-CoT adaptation and one translation repair are unchanged. End-to-end methods have different call counts; this is not an equal-call-budget ablation.",
        "- Successful generation and method outputs are cached. Infrastructure exceptions cannot drop programs; scoring requires exactly 500 paired predictions with matching hashes. References and implementation are frozen before prediction.",
        "",
        "## Results",
        "",
    ]
    for subset, title in [
        ("evaluation235", "Primary: 235 evaluation programs"),
        ("all250", "All 250 programs"),
        ("development15", "15 development programs"),
    ]:
        group = data["subsets"][subset]
        lines += [
            f"### {title}",
            "",
            f"Reference counts: {group['reference_counts']}.",
            "",
            "| Method | Accuracy | F1 TRUE | Macro F1 | Balanced accuracy | UNKNOWN | TP / FP / TN / FN |",
            "|---|---:|---:|---:|---:|---:|---|",
        ]
        for key, name in methods:
            m = group["methods"][key]
            lines.append(
                f"| {name} | {m['accuracy']:.2%} | {m['f1_true']:.2%} | {m['macro_f1']:.2%} | {m['balanced_accuracy']:.2%} | {m['unknown_mapped_to_false']} | {m['tp']} / {m['fp']} / {m['tn']} / {m['fn']} |"
            )
        for label, m in group["dummy_baselines"].items():
            lines.append(
                f"| Always {label} | {m['accuracy']:.2%} | {m['f1_true']:.2%} | {m['macro_f1']:.2%} | {m['balanced_accuracy']:.2%} | 0 | {m['tp']} / {m['fp']} / {m['tn']} / {m['fn']} |"
            )
        paired = group["paired_correctness"]
        lines += [
            "",
            f"Paired correctness: Proposed-only correct {paired['proposed_only_correct']}; A-only correct {paired['a_only_correct']}; exact two-sided McNemar p={paired['mcnemar_exact_two_sided_p']:.6g}.",
            "",
            "| Proposed minus A | Difference | Paired bootstrap 95% interval |",
            "|---|---:|---|",
        ]
        for key, delta in group["proposed_minus_a"].items():
            lo, hi = group["paired_bootstrap_95_percentile_delta"][key]
            lines.append(
                f"| {key} | {100 * delta:+.2f} pp | [{100 * lo:+.2f}, {100 * hi:+.2f}] pp |"
            )
        lines += [""]
    lines += [
        "### Evaluation categories",
        "",
        "| Category | n | Method | Accuracy | F1 TRUE | Macro F1 | UNKNOWN |",
        "|---|---:|---|---:|---:|---:|---:|",
    ]
    for cat, group in data["evaluation235_by_category"].items():
        for key, name in methods:
            m = group["methods"][key]
            lines.append(
                f"| {cat} | {group['n']} | {name} | {m['accuracy']:.2%} | {m['f1_true']:.2%} | {m['macro_f1']:.2%} | {m['unknown_mapped_to_false']} |"
            )
    lines += [
        "",
        "### Decision coverage and negative evidence (235 evaluation programs)",
        "",
        "| Method | Decided | Accuracy on decided | TN from UNKNOWN | TN from SMT FALSE | Raw FALSE on reference TRUE |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    group = data["subsets"]["evaluation235"]
    for key, name in methods:
        m = group["methods"][key]
        acc = m["decided_accuracy"]
        lines.append(
            f"| {name} | {m['decision_coverage']:.2%} | {format(acc, '.2%') if acc is not None else 'N/A'} | {m['true_negatives_from_unknown']} | {m['true_negatives_from_false']} | {m['false_refutations_of_true']} |"
        )
    lines += [
        "",
        "UNKNOWN→FALSE true negatives are a scoring policy, not successful logical refutations.",
        "",
        "UNKNOWN causes (primary set):",
        "",
        "```json",
        json.dumps(group["unknown_causes"], indent=2),
        "```",
        "",
        "### Reference sensitivity",
        "",
        "| Exclusion | Remaining n | Method | Accuracy | Macro F1 | UNKNOWN |",
        "|---|---:|---|---:|---:|---:|",
    ]
    for exclusion, group in data["sensitivity"].items():
        for key, name in methods:
            m = group["methods"][key]
            lines.append(
                f"| {exclusion} | {group['n']} | {name} | {m['accuracy']:.2%} | {m['macro_f1']:.2%} | {m['unknown_mapped_to_false']} |"
            )
    lines += [
        "",
        "### Resources (all 250 programs)",
        "",
        "| Method | Recorded model calls | Response tokens | Prompt tokens | Request failures |",
        "|---|---:|---:|---:|---:|",
    ]
    for key, name in methods:
        r = data["resource_usage"][key]
        lines.append(
            f"| {name} | {r['recorded_calls']} | {r['tokens_out']} | {r['tokens_in']} | {r['request_failures']} |"
        )
    lines += [
        "",
        "Call counts include extraction/repair/audit calls but not separate HTTP attempts hidden inside a retried call. Summed job/request latency includes shared limiter waiting and is not wall-clock runtime.",
        "",
        "## Interpretation limits",
        "",
        "The evaluation set was not used to tune the frozen IR or prompts, but the labels remain a single assistant review rather than blind human adjudication. Sensitivity analyses address selected wording/line-anchor choices; they do not eliminate annotation bias. One generated explanation and one method run per program do not estimate model-seed variance. Program-level bootstrap intervals estimate sampling variation only. Category sizes and label imbalance should be read alongside the dummy baselines.",
        "",
        "A whole-CoT TRUE requires faithful coverage of every factual assertion. Solver success alone cannot establish translation fidelity; selected-clause translations can produce optimistic TRUE predictions. UNKNOWN can originate before SMT (unsupported intent, compiler or fidelity gate) or inside checking. This benchmark evaluates the frozen end-to-end implementation; no test-set repairs were added.",
        "",
        "## Reproduce",
        "",
        "From the repository root, with the project environment and an untracked `amdapi.txt`:",
        "",
        "```sh",
        ".venv/bin/pytest tests/test_benchmark250_protocol.py -q",
        "# Existing corpus/reference are reused; do not regenerate them.",
        ".venv/bin/python tools/run_benchmark250_methods.py",
        ".venv/bin/python tools/score_benchmark250.py",
        ".venv/bin/python tools/report_benchmark250.py",
        "```",
        "",
        "To regenerate a new experiment, choose a fresh `--out` directory: initialize, generate, review every reference independently, lock references, commit that freeze, then run methods. Never copy evaluated predictions into the reference annotation.",
        "",
        "Artifacts: `protocol.json`, `manifest.json`, `cohort.json`, `narratives/`, `reference.json`, `reference_evidence/`, `freeze_manifest.json`, `method_run_config.json`, `methods/*/{checkpoints,requests,results}/`, `predictions.json`, `metrics.json`. No credentials are included.",
        "",
    ]
    (out / "README.md").write_text("\n".join(lines))


if __name__ == "__main__":
    report()
