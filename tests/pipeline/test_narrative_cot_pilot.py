"""Preserve narrative evidence and extraction timing before calling the solver."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import run_narrative_cot_pilot as pilot

from astverifier.baselines.llm import StubClient

SOURCE = "def main(x):\n    if x < 0 and x >= 0:\n        return 1\n    return 0\n"
NARRATIVE = "The condition at line 2 is contradictory, so line 3 never executes."


def candidate(**updates):
    return {
        "source_quote": NARRATIVE,
        "text": "Line 3 is unreachable.",
        "kind": "UNREACHABLE",
        "line": 3,
        "expression": "False",
        **updates,
    }


def test_candidates_require_verbatim_evidence_and_exact_anchor():
    rows = pilot.prepare_rows(
        [
            candidate(),
            candidate(source_quote="line 4 never executes"),
            candidate(line=99),
            candidate(kind="REACHABLE"),
        ],
        NARRATIVE,
        SOURCE,
    )
    assert "unsupported_reason" not in rows["1"]
    assert all("unsupported_reason" in rows[str(i)] for i in (2, 3, 4))


def test_unreachable_requires_explicit_assertion_in_audit():
    row = candidate()
    judgment = dict.fromkeys(pilot.ALIGNMENT_CHECKS, True)
    assert not pilot.audit_passes(row, judgment)
    judgment["explicit_unreachable"] = True
    assert pilot.audit_passes(row, judgment)
    judgment["same_scope"] = False
    assert not pilot.audit_passes(row, judgment)


def test_audit_sees_solver_false_instead_of_misleading_extractor_paraphrase():
    rows = {
        "1": {
            "sentence": "The guard always evaluates to False.",
            "normalized_text": "The guard is always false.",
            "kind": "STATE",
            "line": 2,
            "expression": "False",
        }
    }
    candidate = pilot.audit_candidates(rows)["1"]
    assert candidate["canonical_meaning"] == (
        "Immediately before EVERY execution of line 2, "
        "the Boolean expression (False) is TRUE."
    )
    assert "normalized_text" not in candidate
    assert candidate["source_quote"] == rows["1"]["sentence"]


def test_false_guard_is_neither_a_dead_guard_line_nor_the_constant_false():
    quote = "The condition at line 2 always evaluates to False."
    rows = pilot.prepare_rows(
        [
            candidate(source_quote=quote, kind="UNREACHABLE", line=2),
            candidate(source_quote=quote, kind="STATE", line=2, expression="False"),
            candidate(
                source_quote=quote,
                kind="STATE",
                line=2,
                expression="not (x < 0 and x >= 0)",
            ),
        ],
        quote,
        SOURCE,
    )
    assert "unsupported_reason" in rows["1"]
    assert "unsupported_reason" in rows["2"]
    assert "unsupported_reason" not in rows["3"]


def test_frozen_prose_then_variable_extraction_and_cached_rerun(tmp_path, monkeypatch):
    dataset = tmp_path / "dataset_250"
    dataset.mkdir()
    (dataset / "example.py").write_text(SOURCE)
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    extraction = {"claims": [candidate()], "omissions": []}
    checks = {
        "1": {
            **dict.fromkeys(pilot.ALIGNMENT_CHECKS, True),
            "explicit_unreachable": True,
        }
    }
    client = StubClient(
        [NARRATIVE, json.dumps(extraction), json.dumps({"checks": checks})]
    )
    batch = pilot.gather(client, "example.py", tmp_path)
    assert len(client.calls) == 3
    assert "three ordinary sentences" not in client.calls[0]
    assert NARRATIVE in client.calls[1] and NARRATIVE in client.calls[2]
    assert batch["narrative"] == NARRATIVE
    assert len(batch["rows"]) == 1
    batch = pilot.score(batch)
    assert batch["rows"]["1"]["aligned"] is True
    assert batch["rows"]["1"]["predicate"]["status"] == "UNREACHABLE"
    again = pilot.gather(client, "example.py", tmp_path)
    assert len(client.calls) == 3
    assert again["narrative_sha256"] == batch["narrative_sha256"]


def test_failed_audit_does_not_reach_solver(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("Unfaithful extraction reached solver")

    monkeypatch.setattr(pilot, "verify_claim", fail)
    batch = {
        "program": "unreachable/p0009.py",
        "rows": {
            "1": {**candidate(), "nli_pass": False},
        },
    }
    row = pilot.score(batch)["rows"]["1"]
    assert row["aligned"] is None
    assert row["text_with_fix"] == "UNDECIDED"
