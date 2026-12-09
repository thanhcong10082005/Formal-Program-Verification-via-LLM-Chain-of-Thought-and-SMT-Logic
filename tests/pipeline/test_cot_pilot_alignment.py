"""Regression tests for the natural-language claim alignment gate."""

import ast
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import run_cot_pilot as pilot
from label_cot_reference import predicate_for
from score_cot_behavior import reference_labels


@pytest.mark.parametrize("alternate_pass", [False, True])
def test_guard_polarity_cannot_be_bypassed_by_matching_translations(
    alternate_pass, monkeypatch
):
    source = "def main(x):\n    if x > 0 and x < 0:\n        assert False\n"
    guard = ast.parse(source).body[0].body[0].test
    sentence = "This condition can never be true."
    expected = pilot.expected_guard_negation(sentence, guard)
    assert pilot.compare("x <= 0 or x >= 0", expected)["status"] == "EQUIVALENT"

    row = {
        "line": 2,
        "expression": "x > 0 and x < 0",
        "nli_pass": True,
        "alternate_nli_pass": alternate_pass,
        "expected_guard_negation": expected,
    }
    monkeypatch.setattr(Path, "read_text", lambda self: source)
    monkeypatch.setattr(
        pilot, "verify_claim", lambda *args: pytest.fail("Unaligned claim reached Z3")
    )
    pilot.score(
        {
            "program": "example.py",
            "strict_alignment": True,
            "rows": {"1": row},
            "blind": {"1": row["expression"]},
        }
    )
    assert row["guard_alignment"]["status"] == "DIFFERENT"
    assert row["fallback"]["status"] == "EQUIVALENT"
    assert row["text_with_fix"] == "UNDECIDED"


def test_explicit_pre_state_line_is_fixed_and_removed_from_property(
    tmp_path, monkeypatch
):
    dataset = tmp_path / "dataset_250"
    dataset.mkdir()
    (dataset / "example.py").write_text("def main(x):\n    n = x\n    assert n == x\n")
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    sentences = {
        "1": "Before line 3, n equals x.",
        "2": "Before line 99, n equals x.",
        "3": "Before every execution of line 3, n is not negative.",
    }
    replies = iter(
        (
            {"sentences": sentences},
            {"expressions": {"1": "n == x", "3": None}},
            {"sentences": {"1": "n equals x."}},
            {"checks": {"1": dict.fromkeys(pilot.ALIGNMENT_CHECKS, True)}},
        )
    )

    def complete(prompt, *, temperature):
        reply = next(replies)
        if "fixed lines" in prompt:
            assert '"line": 3' in prompt
            assert '"line": 99' not in prompt
        return SimpleNamespace(text=json.dumps(reply))

    client = SimpleNamespace(complete=complete)
    rows = pilot.gather(
        client, "example.py", tmp_path, natural_cot=True, fixed_anchors=True
    )["rows"]
    assert {key: row["sentence"] for key, row in rows.items()} == sentences
    assert rows["1"]["line"] == rows["3"]["line"] == 3
    assert rows["1"]["property"] == "n equals x."
    assert rows["1"]["nli_pass"] is True
    assert "unsupported_reason" in rows["2"]
    assert "expression" not in rows["3"]


def test_reference_keeps_implication_and_checks_every_input():
    source = "def main(n):\n    x = n + 1\n    pass\n"
    tree = ast.parse(source).body[0]
    sentence = "Before every execution of line 3, if n is negative then x is positive."
    spec = predicate_for(sentence, {3: tree.body[1]}, {"n", "x"})
    assert spec["expression"] == "not n < 0 or x > 0"
    labels = reference_labels(source, {"1": sentence}, {"1": spec}, (0, -1, 1))
    assert labels["1"]["label"] == "FALSE"
    assert labels["1"]["witness"]["inputs"] == (-1,)
    limited = reference_labels(
        source, {"1": sentence}, {"1": spec}, (0, -1, 1), input_limit=1
    )
    assert limited["1"]["label"] == "UNKNOWN"


def test_reference_rejects_ambiguous_compound_arithmetic_prose():
    sentence = "Before every execution of line 3, if a + b is even then a equals b."
    assert "expression" not in predicate_for(sentence, {3: ast.Pass()}, {"a", "b"})


def test_majority_requires_two_whole_claim_approvals():
    fields = pilot.ALIGNMENT_CHECKS
    yes = dict.fromkeys(fields, True)
    uncertain = dict.fromkeys(fields, None)
    split = {
        "model-a": {**yes, "same_scope": False},
        "model-b": {**yes, "same_polarity": False},
        "model-c": yes,
    }
    assert not pilot.alignment_vote(split, fields)["accepted"]
    two_yes = {"model-a": yes, "model-b": yes, "model-c": uncertain}
    result = pilot.alignment_vote(two_yes, fields)
    assert result["accepted"]
    assert result["votes"]["model-c"]["vote"] == "abstain"
    assert not pilot.alignment_vote(
        {"model-a": yes, "model-b": None, "model-c": uncertain}, fields
    )["accepted"]


def test_invalid_judge_batch_retries_each_pair_and_preserves_valid_votes():
    pairs = {"1": {"source": "x is positive", "reverse": "x > 0"},
             "2": {"source": "x is nonnegative", "reverse": "x > 0"}}
    judgment = dict.fromkeys(pilot.ALIGNMENT_CHECKS, True)
    responses = iter((
        SimpleNamespace(text='{"checks":'),
        SimpleNamespace(text=json.dumps({"checks": {"1": judgment}})),
        RuntimeError("stream unavailable"),
    ))

    def complete(prompt, *, temperature):
        reply = next(responses)
        if isinstance(reply, RuntimeError):
            raise reply
        return reply

    client = SimpleNamespace(complete=complete)
    result = pilot.ask_alignment(client, pilot.ALIGNMENT_PROMPT, pairs, split_invalid=True)
    assert result["data"] == {"1": judgment}
    assert result["split"]["2"]["error"] == "stream unavailable"
    assert "error" in result


@pytest.mark.parametrize("models", [
    ["model-a", "model-b"],
    ["model-a", "org/MODEL-A", "model-c"],
    ["model-a", "model-b", "org/MiniCPM-V-4.7-35B-A3B"],
])
def test_majority_requires_three_distinct_non_minicpm_models(models):
    with pytest.raises(ValueError):
        pilot.validate_judge_models(models)


def test_majority_checks_both_translations_with_same_judges(tmp_path, monkeypatch):
    dataset = tmp_path / "dataset_250"
    dataset.mkdir()
    (dataset / "example.py").write_text("def main(x):\n    n = x\n    assert n == x\n")
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    source = "Before every execution of line 3, n equals x."
    generation = iter((
        {"items": {"1": {"text": source, "expression": "n >= x"}, "2": {}}},
        {"sentences": {"1": "n is at least x."}},
        {"expressions": {"1": "n == x"}},
        {"sentences": {"1": "n equals x."}},
    ))
    generator = SimpleNamespace(
        complete=lambda prompt, *, temperature: SimpleNamespace(text=json.dumps(next(generation)))
    )
    calls = {name: [] for name in ["model-a", "model-b", "model-c"]}

    def judge(name):
        def complete(prompt, *, temperature):
            calls[name].append(prompt)
            if name == "model-c":
                raise RuntimeError("unavailable")
            reply = dict.fromkeys(pilot.ALIGNMENT_CHECKS, True)
            if "n is at least x." in prompt and name == "model-b":
                reply["reverse_implies_source"] = False
            return SimpleNamespace(text=json.dumps({"checks": {"1": reply}}))
        return SimpleNamespace(complete=complete)

    judges = {name: judge(name) for name in calls}
    data = pilot.gather(generator, "example.py", tmp_path, judge_clients=judges)
    row = data["rows"]["1"]
    assert len(calls["model-a"]) == len(calls["model-b"]) == len(calls["model-c"]) == 2
    assert calls["model-a"] == calls["model-b"] == calls["model-c"]
    assert data["stage_errors"] == {}
    assert not row["nli_pass"]
    assert row["alternate_nli_pass"]
    assert row["alternate_nli"]["votes"]["model-c"]["vote"] == "abstain"
    assert pilot.score(data)["rows"]["1"]["text_with_fix"] == "VERIFIED"
    with pytest.raises(ValueError, match="new output directory"):
        pilot.gather(generator, "example.py", tmp_path, judge_clients={
            **{name: judges[name] for name in ("model-a", "model-b")}, "model-d": judge("model-d"),
        })
