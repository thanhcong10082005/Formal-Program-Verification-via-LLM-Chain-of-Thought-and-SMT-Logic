"""Offline checks for the frozen-English adapter around Baseline A."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from run_narrative_baseline_a import digest, make_jobs, run_job

from astverifier.baselines.llm import StubClient


def test_jobs_keep_english_and_exclude_proposed_metadata(tmp_path):
    (tmp_path / "example.py").write_text("def main(x):\n    assert x == x\n")
    narrative = "The code asserts x equals x."
    cohort = {"programs": {"example.py": {
        "narrative": narrative, "narrative_sha256": digest(narrative.encode()),
        "segments": {"1": {"quote": narrative, "proposed_raw": "SECRET_LABEL"}},
        "proposed_whole_raw": "SECRET_LABEL",
    }}}
    jobs = make_jobs(cohort, tmp_path)
    assert len(jobs) == 2
    assert {j["step"] for j in jobs} == {"1", "__cot__"}
    assert "SECRET_LABEL" not in json.dumps(jobs)
    assert jobs[0]["bounds"] == "(-12 <= x and x <= 12)"
    cohort["programs"]["example.py"]["segments"]["1"]["quote"] = "invented"
    with pytest.raises(ValueError, match="Non-verbatim"):
        make_jobs(cohort, tmp_path)


def test_existing_solver_runs_with_context_and_checkpoint_resume(tmp_path):
    client = StubClient(json.dumps({
        "smt": ["(declare-fun x () Int)", "(assert (>= x 0))"],
        "claim": "(>= x 0)",
    }))
    job = {"program": "example.py", "step": "1", "quote": "x is nonnegative",
           "narrative": "The code sets x to zero; x is nonnegative.",
           "source": "def main():\n    x = 0\n    assert x >= 0\n", "bounds": "True"}
    row = run_job(client, job, tmp_path, "config")
    assert row["baseline_a"] == "TRUE"
    assert job["narrative"] in client.calls[0]
    assert "(line 0)" not in client.calls[0]
    assert run_job(client, job, tmp_path, "config") == row
    assert len(client.calls) == 1


def test_null_translation_keeps_unknown_instead_of_claiming_false(tmp_path):
    client = StubClient('{"smt": [], "claim": null}')
    job = {"program": "example.py", "step": "__cot__", "quote": "complex text",
           "narrative": "complex text", "source": "def main(x):\n    pass\n",
           "bounds": "-12 <= x and x <= 12"}
    row = run_job(client, job, tmp_path, "config")
    assert row["baseline_a"] == "UNKNOWN"
    assert row["status"] == "TRANSLATION_ERROR"
    assert len(client.calls) == 2  # Existing Baseline A's one repair attempt.


def test_reuse_keeps_original_config_provenance_without_another_request(tmp_path):
    client = StubClient('{"smt": ["(declare-fun x () Int)"], "claim": "true"}')
    job = {"program": "example.py", "step": "1", "quote": "x equals x",
           "narrative": "x equals x", "source": "def main(x):\n    pass\n",
           "bounds": "-12 <= x and x <= 12"}
    initial, resumed = tmp_path / "initial", tmp_path / "resumed"
    first = run_job(client, job, initial, "initial_config")
    assert run_job(client, job, resumed, "new_config", initial) == first
    assert len(client.calls) == 1
    record = json.loads(next((resumed / "checkpoints").glob("*.json")).read_text())
    assert record["original_config_sha256"] == "initial_config"
    assert record["config_sha256"] == "new_config"
    assert record["reused_from"].startswith(str(initial))
