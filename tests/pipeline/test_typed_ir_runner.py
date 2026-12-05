"""Frozen inputs, schema repair and a phase-aware audit in the IR experiment."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import run_typed_ir_pilot as pilot

from astverifier.baselines.llm import StubClient


def test_gather_keeps_quote_ids_and_does_not_send_old_predictions(
    tmp_path, monkeypatch
):
    source = "def main(n):\n    q = n // 11\n    return q\n"
    dataset = tmp_path / "dataset_250"
    dataset.mkdir()
    (dataset / "example.py").write_text(source)
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    quote = "Line2 calculates q by integer division of n by11."
    batch = {
        "narrative": quote,
        "narrative_sha256": hashlib.sha256(quote.encode()).hexdigest(),
        "segments": {"7": {"quote": quote, "proposed_raw": "UNKNOWN"}},
    }
    ir = {
        "kind": "STATE",
        "line": 2,
        "phase": "POST",
        "predicate": ["eq", "q", ["div", ["pre", "n"], 11]],
    }
    judgment = {
        **dict.fromkeys(pilot.ALIGNMENT_CHECKS, True),
        "explicit_unreachable": False,
    }
    client = StubClient(
        [json.dumps({"claims": {"7": ir}}), json.dumps({"checks": {"7": judgment}})]
    )
    result = pilot.gather(client, "example.py", batch, tmp_path)
    assert result["narrative"] == quote and set(result["rows"]) == {"7"}
    assert all(
        '"proposed_raw"' not in prompt and '"reference_label"' not in prompt
        for prompt in client.calls
    )
    result = pilot.verify(result)
    assert result["rows"]["7"]["label"] == "TRUE"
    assert result["rows"]["7"]["predicate"]["phase"] == "POST"
    pilot.gather(client, "example.py", batch, tmp_path)
    assert len(client.calls) == 2


def test_json_retry_uses_parser_diagnostics_and_cache(tmp_path):
    client = StubClient(
        [
            '{"claims":{"7":]',
            json.dumps({"claims": {"7": {"unsupported": "outside IR scope"}}}),
        ]
    )
    data = pilot.stage(
        client,
        tmp_path / "checkpoint.json",
        "test",
        "Original fixed prompt",
        "claims",
        {"7"},
    )
    assert data == {"7": {"unsupported": "outside IR scope"}}
    assert "JSON decoder" in client.calls[1] and "previous_response" in client.calls[1]
    pilot.stage(
        client,
        tmp_path / "checkpoint.json",
        "test",
        "Original fixed prompt",
        "claims",
        {"7"},
    )
    assert len(client.calls) == 2


def test_nonverbatim_excerpt_is_rejected_before_any_request(tmp_path, monkeypatch):
    dataset = tmp_path / "dataset_250"
    dataset.mkdir()
    (dataset / "example.py").write_text("def main(n):\n    return n\n")
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    client = StubClient()
    with pytest.raises(ValueError, match="verbatim"):
        pilot.gather(
            client,
            "example.py",
            {"narrative": "Returns n.", "segments": {"1": {"quote": "Returns0."}}},
            tmp_path,
        )
    assert not client.calls
