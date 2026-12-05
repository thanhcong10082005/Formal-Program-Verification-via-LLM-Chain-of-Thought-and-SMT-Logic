"""Benchmark safety: immutable references, paired scoring and no truncated CoTs."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import benchmark_narrative_250 as corpus
from run_benchmark250_methods import JournalClient, get_reference_lock
from score_benchmark250 import METHODS, compare


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def test_reference_lock_rejects_missing_and_changed_cohort(tmp_path):
    with pytest.raises(ValueError, match="must be locked"):
        get_reference_lock(tmp_path)
    write(tmp_path / "cohort.json", {"programs": {}})
    write(tmp_path / "protocol.json", {"domain": [-12, 12]})
    ref = {
        "status": "LOCKED_BEFORE_METHODS",
        "cohort_sha256": corpus.sha((tmp_path / "cohort.json").read_bytes()),
        "protocol_sha256": corpus.sha((tmp_path / "protocol.json").read_bytes()),
    }
    write(tmp_path / "reference.json", ref)
    assert get_reference_lock(tmp_path) == corpus.sha(
        (tmp_path / "reference.json").read_bytes()
    )
    write(tmp_path / "cohort.json", {"modified": True})
    with pytest.raises(ValueError, match="digest mismatch"):
        get_reference_lock(tmp_path)


def test_generation_reuses_success_without_model_and_detects_tamper(tmp_path):
    p = "x/p.py"
    row = {"source_sha256": "source"}
    file = tmp_path / "narratives/x_p.py.json"
    write(
        file,
        {**row, "narrative": "original", "narrative_sha256": corpus.sha(b"original")},
    )
    assert corpus.generate_one(None, tmp_path, {}, p, row)["narrative"] == "original"
    data = json.loads(file.read_text())
    data["narrative"] = "changed"
    write(file, data)
    with pytest.raises(ValueError, match="cache hash mismatch"):
        corpus.generate_one(None, tmp_path, {}, p, row)


def test_truncated_generation_never_becomes_frozen(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "ROOT", tmp_path)
    source = tmp_path / "dataset_250/x.py"
    source.parent.mkdir()
    source.write_text("def main(): pass")
    llm = SimpleNamespace(
        complete=lambda *a, **k: SimpleNamespace(
            text="unfinished", tokens_in=1, tokens_out=2, finish_reason="length"
        )
    )
    with pytest.raises(ValueError, match="output-truncated"):
        corpus.generate_one(
            llm,
            tmp_path,
            {"generation_prompt": "Explain"},
            "x.py",
            {"source_sha256": "source"},
        )
    assert not (tmp_path / "narratives/x.py.json").exists()
    assert len(list((tmp_path / "generation_failures").glob("*.json"))) == 1


def test_method_truncation_is_recorded_not_accepted(tmp_path):
    llm = SimpleNamespace(
        complete=lambda *a, **k: SimpleNamespace(
            tokens_in=1, tokens_out=2, finish_reason="length"
        )
    )
    journal = JournalClient(llm, tmp_path / "requests.json")
    with pytest.raises(RuntimeError, match="OUTPUT_TRUNCATED"):
        journal.complete("prompt")
    assert (
        json.loads((tmp_path / "requests.json").read_text())[0]["error_type"]
        == "RuntimeError"
    )


def test_paired_metrics_distinguish_unknown_from_refutation():
    ids = ["a", "b", "c", "d"]
    truth = dict(zip(ids, ["TRUE", "FALSE", "FALSE", "TRUE"], strict=True))
    predictions = {}
    for method, labels in zip(
        METHODS,
        [["TRUE", "UNKNOWN", "FALSE", "UNKNOWN"], ["FALSE", "TRUE", "FALSE", "TRUE"]],
        strict=True,
    ):
        for p, label in zip(ids, labels, strict=True):
            predictions[method, p] = {"label": label, "unknown_cause": "test"}
    result = compare(ids, truth, predictions, bootstrap=100)
    proposed = result["methods"][METHODS[0]]
    assert (proposed["tp"], proposed["tn"], proposed["fp"], proposed["fn"]) == (
        1,
        2,
        0,
        1,
    )
    assert proposed["true_negatives_from_unknown"] == 1
    assert proposed["true_negatives_from_false"] == 1
    assert proposed["decision_coverage"] == 0.5
    assert result["paired_correctness"]["proposed_only_correct"] == 2
    assert result["paired_correctness"]["a_only_correct"] == 1


def test_reference_requires_complete_reviews_verbatim_false_and_no_leakage(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(corpus, "check_sources", lambda out: ({}, {"p.py": {}}))
    write(tmp_path / "protocol.json", {})
    write(
        tmp_path / "cohort.json",
        {"programs": {"p.py": {"narrative": "text", "narrative_sha256": "hash"}}},
    )
    write(tmp_path / "reference_draft.json", {"programs": {}})
    with pytest.raises(ValueError, match="without exclusions"):
        corpus.lock_reference(tmp_path)
    ref = {
        "programs": {
            "p.py": {
                "label": "FALSE",
                "reason": "proof",
                "narrative_sha256": "hash",
                "false_quote": "invented",
            }
        }
    }
    write(tmp_path / "reference_draft.json", ref)
    with pytest.raises(ValueError, match="Nonverbatim"):
        corpus.lock_reference(tmp_path)
    ref["programs"]["p.py"]["false_quote"] = "text"
    write(tmp_path / "reference_draft.json", ref)
    (tmp_path / "methods").mkdir()
    with pytest.raises(ValueError, match="after method execution"):
        corpus.lock_reference(tmp_path)
