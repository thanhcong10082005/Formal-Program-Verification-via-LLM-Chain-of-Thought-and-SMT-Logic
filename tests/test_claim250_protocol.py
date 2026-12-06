"""Claim-level benchmark preserves input spans, pairing, context and reference lock."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import benchmark_claim250 as corpus
import run_claim250_methods as methods
from run_narrative_baseline_a import save


def test_mining_keeps_verbatim_quotes_and_never_sends_code_or_gold(tmp_path):
    seen = []

    def complete(prompt, **kwargs):
        seen.append(prompt)
        return SimpleNamespace(
            text=json.dumps(
                {
                    "claims": [
                        {"source_quote": "x increases by one.", "text": "increment"}
                    ],
                    "nonclaims": [],
                }
            ),
            tokens_in=1,
            tokens_out=1,
            finish_reason="stop",
        )

    b = {
        "narrative": "First, x increases by one. Then it stops.",
        "narrative_sha256": "cot",
    }
    row = corpus.mine_one(SimpleNamespace(complete=complete), tmp_path, "p.py", b)
    segment = row["segments"]["1"]
    start, end = segment["source_span"].values()
    assert b["narrative"][start:end] == segment["quote"]
    assert "def main" not in seen[0] and "reference_label" not in seen[0]
    assert corpus.mine_one(None, tmp_path, "p.py", b) == row


def test_mining_rejects_paraphrased_quote(tmp_path):
    llm = SimpleNamespace(
        complete=lambda *a, **k: SimpleNamespace(
            text=json.dumps({"claims": [{"source_quote": "invented"}]}),
            tokens_in=1,
            tokens_out=1,
            finish_reason="stop",
        )
    )
    with pytest.raises(ValueError, match="Unresolved"):
        corpus.mine_one(
            llm, tmp_path, "p.py", {"narrative": "original", "narrative_sha256": "hash"}
        )
    assert not (tmp_path / "extraction/p.py.json").exists()


def test_proposed_receives_one_claim_with_identical_full_context(tmp_path, monkeypatch):
    seen = []

    def gather(client, program, batch, folder):
        seen.append(batch)
        return {"rows": {"2": {"label": "TRUE", "audit_pass": True}}}

    monkeypatch.setattr(methods, "gather", gather)
    monkeypatch.setattr(methods, "verify", lambda batch: batch)
    b = {
        "narrative": "First claim. Second claim.",
        "narrative_sha256": "cot",
        "segments": {"1": {"quote": "First claim."}, "2": {"quote": "Second claim."}},
    }
    r = methods.run_one(None, tmp_path, "proposed_scoped_ir", "p.py", "2", b, "config")
    assert set(seen[0]["segments"]) == {"2"}
    assert seen[0]["narrative"] == b["narrative"]
    assert r["claim_id"] == "2" and r["quote"] == "Second claim."
    assert r["label"] == "TRUE"
    # Resume uses exactly this result, not another model draw.
    assert (
        methods.run_one(None, tmp_path, "proposed_scoped_ir", "p.py", "2", b, "config")
        == r
    )
    with pytest.raises(ValueError, match="Cached"):
        methods.run_one(None, tmp_path, "proposed_scoped_ir", "p.py", "2", b, "other")


def test_invalid_ir_is_unknown_not_dropped_or_retried(tmp_path, monkeypatch):
    def fail(*a, **k):
        raise StopIteration

    monkeypatch.setattr(methods, "gather", fail)
    b = {
        "narrative": "text",
        "narrative_sha256": "cot",
        "segments": {"1": {"quote": "text"}},
    }
    row = methods.run_one(
        None, tmp_path, "proposed_scoped_ir", "p.py", "1", b, "config"
    )
    assert row["label"] == "UNKNOWN"
    assert row["unknown_cause"] == "IR_OR_CHECKER_EXCEPTION"
    assert (tmp_path / "methods/proposed_scoped_ir/results/p.py__claim_1.json").exists()


def test_reference_must_be_claim_locked_before_methods(tmp_path):
    save(tmp_path / "reference.json", {"status": "draft"})
    with pytest.raises(ValueError, match="must be locked"):
        methods.reference_lock(tmp_path)


def test_cluster_scoring_uses_identical_claims_and_distinguishes_unknown_tn():
    from score_claim250 import METHODS, compare

    cohort = {"p": {"segments": {"1": {}, "2": {}}}, "q": {"segments": {"1": {}}}}
    ref = {
        "p": {"segments": {"1": {"label": "TRUE"}, "2": {"label": "FALSE"}}},
        "q": {"segments": {"1": {"label": "TRUE"}}},
    }
    pred = {}
    for m, labels in zip(
        METHODS,
        [["TRUE", "UNKNOWN", "UNKNOWN"], ["FALSE", "TRUE", "TRUE"]],
        strict=True,
    ):
        for (p, k), label in zip(
            [("p", "1"), ("p", "2"), ("q", "1")], labels, strict=True
        ):
            pred[m, p, k] = {"label": label, "unknown_cause": "test"}
    result = compare(["p", "q"], cohort, ref, pred, bootstrap=100)
    proposed = result["methods"][METHODS[0]]
    assert result["claims"] == 3 and result["programs"] == 2
    assert (proposed["tp"], proposed["fp"], proposed["tn"], proposed["fn"]) == (
        1,
        0,
        1,
        1,
    )
    assert proposed["tn_from_unknown"] == 1 and proposed["tn_from_false"] == 0
    assert proposed["program_macro_accuracy"] == 0.5
    assert "program_cluster_bootstrap_95_percentile_delta" in result


def test_nonclaim_header_error_does_not_discard_valid_factual_quotes():
    b = {"narrative": "x is zero.", "narrative_sha256": "cot"}
    record = corpus.compile_extraction(
        "p",
        b,
        {
            "claims": [{"source_quote": "x is zero."}],
            "nonclaims": [{"source_quote": "Frozen walkthrough:", "reason": "header"}],
        },
    )
    assert record["segments"]["1"]["quote"] == "x is zero."
    assert (
        record["invalid_nonclaim_metadata"][0]["source_quote"] == "Frozen walkthrough:"
    )


def test_whole_cot_false_never_propagates_to_every_claim(tmp_path, monkeypatch):
    out = tmp_path / "new"
    old = tmp_path / "old"
    pilot = tmp_path / "pilot"
    monkeypatch.setattr(corpus, "ORIGINAL", old)
    monkeypatch.setattr(corpus, "PILOT", pilot)
    monkeypatch.setattr(corpus, "check", lambda path: ({}, {"p.py": {}}, {}))
    save(
        old / "reference.json",
        {
            "programs": {
                "p.py": {
                    "label": "FALSE",
                    "false_quote": "x is negative.",
                    "reason": "x=0",
                    "witness": {"x": 0},
                }
            }
        },
    )
    save(pilot / "reference.json", {"programs": {}})
    save(
        out / "extraction/p.py.json",
        {"segments": {"1": {"quote": "x is zero."}, "2": {"quote": "x is negative."}}},
    )
    corpus.seed_reference(out)
    refs = json.loads((out / "reference_draft.json").read_text())["programs"]["p.py"][
        "segments"
    ]
    assert "1" not in refs  # Requires its own independent review, not FALSE.
    assert refs["2"]["label"] == "FALSE"


def test_shared_stage_lock_prevents_duplicate_api_processes(tmp_path):
    with (
        corpus.exclusive_run(tmp_path, "mining"),
        pytest.raises(RuntimeError, match="already owns"),
        corpus.exclusive_run(tmp_path, "methods"),
    ):
        raise AssertionError("must never acquire duplicate lock")
    with corpus.exclusive_run(tmp_path, "resume"):
        pass


def test_eligibility_excludes_only_nonfacts_and_covered_fragments(tmp_path):
    save(
        tmp_path / "extraction/p.py.json",
        {
            "program": "p.py",
            "segments": {
                "1": {"quote": "Line99 contains an assertion."},
                "2": {"quote": "line99", "added_by_coverage_audit": True},
                "3": {
                    "quote": "This assertion is critical for understanding the program's behavior."
                },
                "4": {"quote": "At this point x is zero."},
                "5": {"quote": "x is zero.", "added_by_coverage_audit": True},
            },
        },
    )
    corpus.audit_eligibility(tmp_path)
    ex = corpus.exclusions(tmp_path)["p.py"]
    assert set(ex) == {"2", "3", "5"}
    assert "1" not in ex  # A possibly FALSE factual location claim must remain.


def test_lock_rejects_reintroducing_whole_cot_as_one_claim(tmp_path, monkeypatch):
    b = {
        "narrative": "First fact. Second fact.",
        "segments": {
            "__cot__": {
                "quote": "First fact. Second fact.",
                "source_span": {"start": 0, "end": 24},
            }
        },
    }
    monkeypatch.setattr(corpus, "check", lambda out: ({}, {"p.py": {}}, {"p.py": b}))
    save(tmp_path / "cohort.json", {"programs": {"p.py": b}})
    save(
        tmp_path / "reference_draft.json",
        {
            "programs": {
                "p.py": {
                    "segments": {
                        "__cot__": {
                            "quote": b["narrative"],
                            "label": "TRUE",
                            "evidence": "proof",
                        }
                    }
                }
            }
        },
    )
    with pytest.raises(ValueError, match="Whole-CoT bundles"):
        corpus.lock(tmp_path)
