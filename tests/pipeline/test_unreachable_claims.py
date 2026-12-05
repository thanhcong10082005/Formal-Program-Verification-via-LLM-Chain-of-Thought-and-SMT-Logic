"""Explicit dead-line claims have different alignment from state claims."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from astverifier.core.pipeline import run_pipeline
from astverifier.llm.gemini import SuggestedClaim
from astverifier.shared.schemas import (
    AnchorInfo,
    ClaimKind,
    ClaimResult,
    StatusEnum,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import run_cot_pilot as pilot


@pytest.mark.parametrize("kind", list(ClaimKind))
@pytest.mark.parametrize("status", list(StatusEnum))
def test_alignment_matrix_and_serialization(kind, status):
    result = ClaimResult(
        claim_id="test",
        claim_text="False",
        kind=kind,
        status=status,
        anchor=AnchorInfo(node_ids=[], source_lines=[3], has_grounding=False),
    )
    expected = None
    if status in (
        StatusEnum.VERIFIED,
        StatusEnum.COUNTEREXAMPLE,
        StatusEnum.UNREACHABLE,
    ):
        expected = status == (
            StatusEnum.VERIFIED if kind == ClaimKind.STATE else StatusEnum.UNREACHABLE
        )
    assert result.aligned is expected
    assert ClaimResult.model_validate_json(result.model_dump_json()) == result


def verify(source, line, *, kind=ClaimKind.UNREACHABLE, expression="False", **kwargs):
    result = run_pipeline(
        source,
        suggested_claims=[{"line": line, "kind": kind, "expression": expression}],
        precondition="-12 <= _initial_x and _initial_x <= 12",
        enable_feedback=False,
        **kwargs,
    )
    return next(r for r in result.claim_results if r.claim_id.startswith("llm_claim_"))


@pytest.mark.parametrize("line, dead", [(8, True), (4, False)])
@pytest.mark.parametrize("kind", list(ClaimKind))
def test_real_dataset_false_at_dead_and_live_lines(line, dead, kind):
    source = (pilot.ROOT / "dataset_250/unreachable/p0009.py").read_text()
    result = verify(source, line, kind=kind)
    assert result.kind == kind
    assert result.status == (
        StatusEnum.UNREACHABLE if dead else StatusEnum.COUNTEREXAMPLE
    )
    assert result.aligned is (dead if kind == ClaimKind.UNREACHABLE else False)
    if not dead:
        assert result.counterexample.replay_verdict is True


def test_unreachable_normalizes_expression_but_bare_false_stays_state():
    claim = SuggestedClaim(line=8, kind="UNREACHABLE", expression="undefined > 0")
    assert claim.expression == "False"
    assert SuggestedClaim(line=8, expression="False").kind == ClaimKind.STATE
    source = (pilot.ROOT / "dataset_250/unreachable/p0009.py").read_text()
    result = verify(source, 8, expression="undefined > 0")
    assert result.claim_text == "False"
    assert result.aligned is True


def test_bad_anchor_preserves_kind_without_binary_label():
    result = verify("def main(_initial_x):\n    return _initial_x\n", 99)
    assert result.kind == ClaimKind.UNREACHABLE
    assert result.status == StatusEnum.UNSUPPORTED
    assert result.aligned is None


def test_unknown_reachability_does_not_become_false(monkeypatch):
    monkeypatch.setattr(
        "astverifier.core.pipeline.run_reachability", lambda _: ("unknown", 0.0, None)
    )
    result = verify("def main(_initial_x):\n    return _initial_x\n", 2)
    assert result.kind == ClaimKind.UNREACHABLE
    assert result.status == StatusEnum.UNKNOWN_TIMEOUT
    assert result.aligned is None


def test_feedback_cannot_replace_the_original_unreachable_claim():
    feedback = SimpleNamespace(
        run_loop=lambda **kwargs: pytest.fail("Dead-line claims must not be refined")
    )
    result = verify(
        "def main(_initial_x):\n    return _initial_x\n",
        2,
        feedback_loop=feedback,
    )
    assert result.status == StatusEnum.COUNTEREXAMPLE
    assert result.claim_text == "False"
    assert result.aligned is False


def test_all_incoming_paths_are_checked():
    source = """def main(_initial_x):
    if _initial_x < 0:
        y = -_initial_x
    else:
        y = _initial_x
    if y == 1:
        return y
    return 0
"""
    result = verify(source, 7)
    assert result.status == StatusEnum.COUNTEREXAMPLE
    assert result.aligned is False
    assert result.counterexample.replay_verdict is True


@pytest.mark.parametrize("condition, dead", [("i < 0", True), ("i == 10", False)])
def test_loop_target_is_checked_beyond_bounded_iterations(condition, dead):
    source = f"""def main(_initial_x):
    i = 0
    while i < _initial_x:
        if {condition}:
            return i
        i = i + 1
    return i
"""
    result = verify(source, 5)
    assert result.status == (
        StatusEnum.UNREACHABLE if dead else StatusEnum.COUNTEREXAMPLE
    )
    assert result.aligned is dead
    if dead:
        assert "Spacer" in result.reason
    else:
        assert result.counterexample.replay_verdict is True


@pytest.mark.parametrize(
    "sentence, line",
    [
        ("Line 8 is unreachable.", 8),
        ("Execution never reaches line 8.", 8),
        ("The program will not reach line 8.", 8),
        ("Before every execution of line 8, this line is never reached.", 8),
        ("Before line 7, line 8 is unreachable.", None),
        ("Line 8 is unreachable when x < 0.", None),
        ("This condition can never be true.", None),
        ("Before line 8, x is negative.", None),
    ],
)
def test_only_explicit_unconditional_dead_line_sentences_are_recognized(sentence, line):
    assert pilot.unreachable_line(sentence) == line


@pytest.mark.parametrize("natural", [False, True])
def test_pilot_gathers_and_scores_explicit_unreachable_without_state_nli(
    tmp_path, monkeypatch, natural
):
    dataset = tmp_path / "dataset_250"
    dataset.mkdir()
    (dataset / "example.py").write_text(
        "def main(x):\n    if x < 0 and x >= 0:\n        return x\n    return 0\n"
    )
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    sentences = {"1": "Line 3 is unreachable.", "2": "Line 4 is never reached."}
    if natural:
        sentences["3"] = "Line 99 is unreachable."

    def complete(prompt, *, temperature):
        assert "unreachable" in prompt
        payload = (
            {"sentences": sentences}
            if natural
            else {
                "items": {
                    k: {"text": v, "expression": "True"} for k, v in sentences.items()
                }
            }
        )
        return SimpleNamespace(text=json.dumps(payload))

    data = pilot.gather(
        SimpleNamespace(complete=complete), "example.py", tmp_path, natural_cot=natural
    )
    assert data["rows"]["1"]["expression"] == "False"
    assert data["rows"]["1"]["kind"] == "UNREACHABLE"
    data = pilot.score(data)
    assert data["rows"]["1"]["aligned"] is True
    assert data["rows"]["2"]["aligned"] is False
    assert data["rows"]["1"]["text_with_fix"] == "UNREACHABLE"
    assert data["rows"]["2"]["text_with_fix"] == "COUNTEREXAMPLE"
    if natural:
        assert data["rows"]["3"]["aligned"] is None


def test_old_prompt_cache_is_rejected(tmp_path):
    (tmp_path / "example.py.json").write_text(json.dumps({"joint": {"data": {}}}))
    with pytest.raises(ValueError, match="new output directory"):
        pilot.gather(None, "example.py", tmp_path)
