"""Freeze quote provenance and forbid truth-guided translation repair."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import run_scoped_ir_pilot as pilot

from astverifier.baselines.llm import StubClient


def setup(monkeypatch, tmp_path):
    folder = tmp_path / "dataset_250"
    folder.mkdir()
    (folder / "example.py").write_text("def main(n):\n    assert n > 0\n")
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    quote = "The code asserts n > 0."
    batch = {
        "narrative": quote,
        "narrative_sha256": hashlib.sha256(quote.encode()).hexdigest(),
        "segments": {"7": {"quote": quote, "proposed_raw": "FALSE"}},
    }
    bundle = {
        "obligations": [
            {
                "kind": "CODE_ASSERT",
                "evidence": quote,
                "line": 2,
                "predicate": ["gt", "n", 0],
            }
        ]
    }
    check = {
        **dict.fromkeys(pilot.ALIGNMENT_CHECKS, True),
        "explicit_unreachable": False,
    }
    return batch, bundle, check


def test_structural_assertion_keeps_original_ids_and_no_reference_leaks(
    tmp_path, monkeypatch
):
    batch, bundle, check = setup(monkeypatch, tmp_path)
    client = StubClient(
        [json.dumps({"claims": {"7": bundle}}), json.dumps({"checks": {"7": check}})]
    )
    result = pilot.verify(pilot.gather(client, "example.py", batch, tmp_path))
    assert result["rows"]["7"]["label"] == "TRUE"
    assert set(result["rows"]) == {"7"} and result["narrative"] == batch["narrative"]
    assert all(
        "proposed_raw" not in p and "reference_label" not in p for p in client.calls
    )
    pilot.gather(client, "example.py", batch, tmp_path)
    assert len(client.calls) == 2


def test_unsupported_gets_diagnostic_repair_without_solver_outcomes(
    tmp_path, monkeypatch
):
    batch, bundle, check = setup(monkeypatch, tmp_path)
    client = StubClient(
        [
            json.dumps({"claims": {"7": {"unsupported": "reason"}}}),
            json.dumps({"claims": {"7": bundle}}),
            json.dumps({"checks": {"7": check}}),
        ]
    )
    result = pilot.gather(client, "example.py", batch, tmp_path)
    assert result["rows"]["7"]["audit_pass"]
    assert "Reconsider unsupported" in client.calls[1]
    assert "counterexample" not in client.calls[1].lower()


def test_semantic_repair_preserves_evidence_and_is_reaudited(tmp_path, monkeypatch):
    batch, bundle, check = setup(monkeypatch, tmp_path)
    rejected = {**check, "same_scope": False, "reason": "missing clause"}
    client = StubClient(
        [
            json.dumps({"claims": {"7": bundle}}),
            json.dumps({"checks": {"7": rejected}}),
            json.dumps({"claims": {"7": bundle}}),
            json.dumps({"checks": {"7": check}}),
        ]
    )
    result = pilot.gather(client, "example.py", batch, tmp_path)
    assert result["rows"]["7"]["audit_pass"] and len(client.calls) == 4
    assert "audit_diagnostic" in client.calls[2]
    assert result["rows"]["7"]["source_span"] == {
        "start": 0,
        "end": len(batch["narrative"]),
    }


def test_intent_gate_blocks_check_as_state():
    source = "def main(n):\n    if n > 0:\n        n = n\n"
    quote = "The code checks if n > 0."
    with pytest.raises(ValueError, match="structural obligation"):
        pilot.prepare(
            source,
            quote,
            {
                "obligations": [
                    {
                        "kind": "STATE",
                        "evidence": quote,
                        "line": 2,
                        "predicate": ["gt", "n", 0],
                    }
                ]
            },
        )


def test_nonverbatim_rejected_before_api(tmp_path, monkeypatch):
    batch, _, _ = setup(monkeypatch, tmp_path)
    batch["segments"]["7"]["quote"] = "invented"
    client = StubClient()
    with pytest.raises(ValueError, match="verbatim"):
        pilot.gather(client, "example.py", batch, tmp_path)
    assert not client.calls


def test_negative_condition_cannot_be_only_a_code_description():
    source = "def main(n):\n    if n > 5 and n < 0:\n        assert False\n"
    quote = "The condition will always evaluate to False."
    raw = {
        "obligations": [
            {
                "kind": "CODE_TEST",
                "evidence": quote,
                "line": 2,
                "predicate": ["and", ["gt", "n", 5], ["lt", "n", 0]],
            }
        ]
    }
    with pytest.raises(ValueError, match="universal state claim"):
        pilot.prepare(source, quote, raw)
    raw["obligations"][0]["kind"] = "STATE"
    with pytest.raises(ValueError, match="positive compound"):
        pilot.prepare(source, quote, raw)
    raw["obligations"][0]["predicate"] = ["not", raw["obligations"][0]["predicate"]]
    assert pilot.prepare(source, quote, raw)["obligations"][0]["kind"] == "STATE"


def test_conditional_effect_must_keep_its_antecedent():
    source = "def main(n,m):\n    if n > m:\n        m = n\n"
    quote = "If the condition is true, m becomes n."
    raw = {
        "obligations": [
            {
                "kind": "TRANSITION",
                "evidence": quote,
                "line": 2,
                "end_line": 3,
                "phase": "POST",
                "predicate": ["eq", "m", "n"],
            }
        ]
    }
    with pytest.raises(ValueError, match="unconditional whole-if"):
        pilot.prepare(source, quote, raw)
    raw["obligations"][0]["assumption"] = ["gt", "n", "m"]
    assert (
        pilot.prepare(source, quote, raw)["obligations"][0]["assumption_expression"]
        == "n > m"
    )


def test_dead_statement_is_not_a_conditional_skip():
    source = "def main(n):\n    if n > 0:\n        assert False\n"
    quote = "The assertion will never execute."
    raw = {
        "obligations": [
            {
                "kind": "CONTROL",
                "evidence": quote,
                "line": 3,
                "controller_line": 2,
                "controller_kind": "IF",
                "branch": "body",
                "effect": "SKIP",
                "predicate": ["le", "n", 0],
            }
        ]
    }
    with pytest.raises(ValueError, match="needs UNREACHABLE"):
        pilot.prepare(source, quote, raw)


def test_skipping_if_body_cannot_silently_become_skipping_else():
    source = "def main(n):\n    if n > 0:\n        n = n + 1\n"
    quote = "If false, this block is skipped"
    raw = {
        "obligations": [
            {
                "kind": "CONTROL",
                "evidence": quote,
                "line": 3,
                "controller_line": 2,
                "controller_kind": "IF",
                "branch": "orelse",
                "effect": "SKIP",
                "predicate": ["le", "n", 0],
            }
        ]
    }
    with pytest.raises(ValueError, match="SKIP body"):
        pilot.prepare(source, quote, raw)
    raw["obligations"][0]["branch"] = "body"
    assert pilot.prepare(source, quote, raw)["obligations"][0]["effect"] == "SKIP"


def test_control_does_not_cover_a_quoted_value_update():
    source = "def main(n,m):\n    if n > m:\n        m = n\n"
    quote = "If true, line3 executes, updating m to n"
    raw = {
        "obligations": [
            {
                "kind": "CONTROL",
                "evidence": quote,
                "line": 3,
                "controller_line": 2,
                "controller_kind": "IF",
                "branch": "body",
                "effect": "ENTER",
                "predicate": ["gt", "n", "m"],
            }
        ]
    }
    with pytest.raises(ValueError, match="omits the quoted value"):
        pilot.prepare(source, quote, raw)


def test_explicit_input_scope_cannot_disappear_from_state_claim():
    source = "def main(n):\n    if n < 0:\n        n = n\n"
    quote = "For non-negative inputs, the condition is false."
    raw = {
        "obligations": [
            {
                "kind": "STATE",
                "evidence": quote,
                "line": 2,
                "predicate": ["not", ["lt", "n", 0]],
            }
        ]
    }
    with pytest.raises(ValueError, match="input restriction"):
        pilot.prepare(source, quote, raw)
    raw["obligations"][0]["assumption"] = ["ge", "n", 0]
    assert (
        pilot.prepare(source, quote, raw)["obligations"][0]["assumption_expression"]
        == "n >= 0"
    )


def test_transport_error_keeps_quote_unknown_and_is_logged(tmp_path):
    class Down:
        def complete(self, *args, **kwargs):
            raise RuntimeError("HTTP 503 unavailable")

    path = tmp_path / "checkpoint.json"
    response = pilot.stage(
        Down(),
        path,
        "test",
        "Prompt\n" + json.dumps({"excerpts": {"7": "fixed"}}),
        "claims",
        {"7"},
    )
    assert response["7"]["unsupported"].startswith("UPSTREAM_ERROR:")
    data = json.loads(path.read_text())
    assert data["upstream_errors"][0]["id"] == "7"
    checks = pilot.stage(
        Down(),
        path,
        "test_audit",
        "Prompt\n" + json.dumps({"excerpts": {"7": "fixed"}}),
        "checks",
        {"7"},
    )
    assert "upstream_error" in checks["7"]
