"""Completed model truncation is an UNKNOWN outcome, never a new model draw."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from benchmark_narrative_250 import sha
from finalize_benchmark250_failures import finalize
from run_narrative_baseline_a import save


def test_truncation_retained_and_transport_remains_pending(tmp_path):
    save(tmp_path / "protocol.json", {})
    save(
        tmp_path / "cohort.json",
        {
            "programs": {
                "p.py": {"narrative_sha256": "cot"},
                "q.py": {"narrative_sha256": "other"},
            }
        },
    )
    save(
        tmp_path / "reference.json",
        {
            "status": "LOCKED_BEFORE_METHODS",
            "cohort_sha256": sha((tmp_path / "cohort.json").read_bytes()),
            "protocol_sha256": sha((tmp_path / "protocol.json").read_bytes()),
        },
    )
    original = (tmp_path / "reference.json").read_bytes()
    save(tmp_path / "method_run_config.json", {"reference_sha256": sha(original)})
    save(
        tmp_path / "method_status.json",
        {
            "errors": {
                "baseline_a::p.py": "RuntimeError",
                "baseline_a::q.py": "RuntimeError",
            }
        },
    )
    save(
        tmp_path / "methods/baseline_a/requests/p.py.json",
        [{"finish_reason": "length", "elapsed_seconds": 4}],
    )
    save(
        tmp_path / "methods/baseline_a/requests/q.py.json",
        [{"error_type": "RuntimeError", "elapsed_seconds": 2}],
    )
    finalize(tmp_path)
    row = json.loads((tmp_path / "methods/baseline_a/results/p.py.json").read_text())
    assert row["label"] == "UNKNOWN"
    assert row["unknown_cause"] == "OUTPUT_TRUNCATED"
    assert not (tmp_path / "methods/baseline_a/results/q.py.json").exists()
    assert (tmp_path / "reference.json").read_bytes() == original
    finalize(tmp_path)
    assert (
        json.loads((tmp_path / "methods/baseline_a/results/p.py.json").read_text())
        == row
    )


def test_deterministic_grounding_exception_is_retained_without_resampling(
    tmp_path, monkeypatch
):
    def failed_compile(*args, **kwargs):
        raise StopIteration

    monkeypatch.setattr("finalize_benchmark250_failures.gather", failed_compile)
    save(tmp_path / "protocol.json", {})
    save(tmp_path / "cohort.json", {"programs": {"p.py": {"narrative_sha256": "cot"}}})
    save(
        tmp_path / "reference.json",
        {
            "status": "LOCKED_BEFORE_METHODS",
            "cohort_sha256": sha((tmp_path / "cohort.json").read_bytes()),
            "protocol_sha256": sha((tmp_path / "protocol.json").read_bytes()),
        },
    )
    save(
        tmp_path / "method_run_config.json",
        {"reference_sha256": sha((tmp_path / "reference.json").read_bytes())},
    )
    save(
        tmp_path / "method_status.json",
        {"errors": {"proposed_scoped_ir::p.py": "StopIteration"}},
    )
    save(
        tmp_path / "methods/proposed_scoped_ir/requests/p.py.json",
        [{"finish_reason": "stop", "elapsed_seconds": 1}],
    )
    finalize(tmp_path)
    row = json.loads(
        (tmp_path / "methods/proposed_scoped_ir/results/p.py.json").read_text()
    )
    assert row["label"] == "UNKNOWN"
    assert row["unknown_cause"] == "IR_COMPILE_EXCEPTION"
