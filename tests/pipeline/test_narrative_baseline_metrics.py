"""Unknown is a negative prediction, not an unconditional scoring error."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from run_narrative_baselines import complete_labels, normalize_labels, request_spec
from score_narrative_baselines import metrics


def test_unknown_maps_to_false_and_can_be_a_true_negative():
    result = metrics(["TRUE", "FALSE"], ["UNKNOWN", "UNKNOWN"])
    assert result["tp"] == result["fp"] == 0
    assert result["tn"] == result["fn"] == 1
    assert result["accuracy"] == 0.5
    assert result["unknown_mapped_to_false"] == 2
    assert result["f1_false"] == pytest.approx(2 / 3)
    assert result["macro_f1"] == pytest.approx(1 / 3)


def test_metrics_for_mixed_predictions_and_degenerate_classifiers():
    result = metrics(
        ["TRUE", "TRUE", "FALSE", "FALSE"], ["TRUE", "UNKNOWN", "TRUE", "FALSE"]
    )
    assert (result["tp"], result["fn"], result["fp"], result["tn"]) == (1, 1, 1, 1)
    assert result["precision_true"] == result["recall_true"] == result["f1_true"] == 0.5
    assert metrics(["TRUE", "FALSE"], ["FALSE", "FALSE"])["precision_true"] == 0
    with pytest.raises(ValueError):
        metrics(["UNKNOWN"], ["TRUE"])
    with pytest.raises(ValueError):
        metrics(["TRUE"], ["BAD_LABEL"])


def test_baselines_receive_original_context_but_no_proposed_or_reference_labels():
    explanation = "It tests x. The assertion is never executed."
    cases = {
        "p001": {
            "program": "test.py",
            "numbered_code": "1: pass",
            "full_frozen_explanation": explanation,
            "excerpts": {"1": "It tests x."},
            "entities": {"1": ["x"], "__cot__": ["x"]},
            "execution_samples": [],
        }
    }
    prompt, expected, labels = request_spec("direct_judge", cases, {})
    payload = json.loads(prompt.split("\nCASES:\n", 1)[1])
    assert payload["p001"]["full_frozen_explanation"] == explanation
    assert "proposed" not in prompt and "reference_label" not in prompt
    assert expected == {"p001": {"1", "__cot__"}}
    assert complete_labels(
        {"p001": {"1": "TRUE", "__cot__": "UNKNOWN"}}, expected, labels
    )
    assert not complete_labels({"p001": {"1": "TRUE"}}, expected, labels)


def test_unsolicited_labels_can_be_ignored_but_missing_required_labels_cannot():
    expected = {"p001": {"1/x", "__cot__/x"}}
    raw = {"p001": {"1/x": "CORRECT", "__cot__/x": "INCORRECT", "__cot__": "CORRECT"}}
    result = normalize_labels(raw, expected, {"CORRECT", "INCORRECT", "IRRELEVANT"})
    assert result == {"p001": {"1/x": "CORRECT", "__cot__/x": "INCORRECT"}}
    with pytest.raises(ValueError):
        normalize_labels({"p001": {"1/x": "CORRECT"}}, expected, {"CORRECT"})
