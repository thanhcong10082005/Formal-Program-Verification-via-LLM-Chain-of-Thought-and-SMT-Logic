"""Offline tests for the reasoning audit and the RQ4 ablation wrapper."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import analyze_reasoning_audit as audit  # noqa: E402
import run_benchmark  # noqa: E402
import run_rq4_ablation as ablation  # noqa: E402

from astverifier.baselines.llm import StubClient  # noqa: E402
from astverifier.shared.anchors import assign_ids  # noqa: E402

COUNT_UP = """def main():
    x = 0
    while x < 3:
        x = x + 1
    assert x == 3
"""


def node_id(source: str, line: int) -> str:
    import ast

    return next(
        i.as_string() for n, i in assign_ids(ast.parse(source)).items()
        if i.lineno == line)


@pytest.mark.parametrize("text", [
    "__import__('os').system('echo x')", "x.__class__", "sum(range(x))",
    "x ** 99999999", "[x for x in y]", "lambda: 1", "x in [1, 2]", "'a' == 'a'",
])
def test_claim_evaluator_rejects_non_whitelisted_text(text):
    with pytest.raises(audit.UnsupportedClaimError):
        audit.compile_claim(text)


def test_claim_evaluator_uses_python_semantics():
    claim = audit.compile_claim("0 <= x < 5 and -7 // x == -4 and -7 % x == 1")
    assert claim({"x": 2}) is True
    with pytest.raises(audit.EvalError):
        claim({"x": 0})
    with pytest.raises(audit.EvalError):
        audit.compile_claim("missing == 1")({})


def test_while_header_claim_is_checked_before_every_condition_test():
    confirmed = audit.replay_claim(COUNT_UP, node_id(COUNT_UP, 3), "x < 3", {})
    assert confirmed["outcome"] == "confirmed"
    assert confirmed["violation_visit"] == 4
    held = audit.replay_claim(COUNT_UP, node_id(COUNT_UP, 3), "x <= 3", {})
    assert held["outcome"] == "not_reproduced"
    assert held["visits"] == 4


def test_statement_claim_uses_pre_state():
    assert audit.replay_claim(
        COUNT_UP, node_id(COUNT_UP, 4), "x <= 2", {})["outcome"] == "not_reproduced"
    assert audit.replay_claim(
        COUNT_UP, node_id(COUNT_UP, 2), "x == 0", {})["outcome"] == "not_replayable"


def test_nonterminating_replay_stops_on_budget(monkeypatch):
    monkeypatch.setattr(audit, "REPLAY_LOOP_BUDGET", 50)
    source = "def main():\n    x = 1\n    while x > 0:\n        x = 1\n    x = 2\n"
    result = audit.replay_claim(source, node_id(source, 5), "x == 0", {})
    assert result["outcome"] == "not_replayable"
    assert "budget" in result["reason"]


def test_triviality_classification():
    assert audit.tautology_kind("_initial_x == _initial_x") == "tautology"
    assert audit.tautology_kind("x > 0 or x <= 0") == "tautology"
    assert audit.tautology_kind("x == _initial_x") == "initial_value_copy"
    assert audit.tautology_kind("x == _initial_y") == ""
    assert audit.tautology_kind("x > 0") == ""


def test_exact_test_matches_fisher():
    assert audit.exact_test([(3, 1, 1, 3)]) == pytest.approx(34 / 70)
    assert audit.exact_test([(0, 0, 0, 0)]) == 1.0


def test_log_inventory_and_first_round_reconstruction():
    runs, programs, _ = audit.load(audit.BENCH, audit.DATASET)
    steps = audit.build_steps(runs, programs)
    assert len(steps) == 885
    assert Counter(s["first_round_status"] for s in steps) == {
        "VERIFIED": 442, "COUNTEREXAMPLE": 216, "UNKNOWN_TIMEOUT": 99,
        "UNSUPPORTED": 92, "TRANSLATION_ERROR": 21, "UNREACHABLE": 15,
    }
    assert sum(s["repaired_by_feedback"] == "yes" for s in steps) == 81


def test_audit_refuses_to_write_into_the_benchmark():
    with pytest.raises(ValueError):
        audit.run(audit.BENCH / "reasoning")
    with pytest.raises(ValueError):
        ablation.output_path({"out_dir": "results/benchmark_250/raw"}, None)


def test_ablation_request_matches_benchmark_runner():
    seen = []

    class Capture(StubClient):
        def complete(self, prompt, *, system="", temperature=0.0):
            seen.append((prompt, system))
            return super().complete(prompt, system=system, temperature=temperature)

    run_benchmark._run_proposed_llm_with_client(
        "p.py", COUNT_UP, Capture('{"cot_trace": "t", "claims": []}'))
    assert ablation.claim_request(COUNT_UP, False) == seen[0]


def test_ablation_with_fake_llm_keeps_round_one():
    plan = json.dumps({
        "cot_trace": "counts up", "final_verdict": "verified",
        "claims": [{"line": 3, "expression": "x > n"}],
    })

    class Fake(StubClient):
        def complete(self, prompt, *, system="", temperature=0.0):
            self.replies = [plan if "final_verdict" in system else "{}"]
            return super().complete(prompt, system=system, temperature=temperature)

    fake = Fake()
    # a parameter gives the solver a model, which the pipeline needs for replay
    source = """def main(n: int):
    x = n
    assert x == n
"""
    record = ablation.run_program("p.py", source, fake, {})
    assert record["llm_final_verdict"] == "VERIFIED"
    assert record["round1_claims"] == [{"line": 3, "expression": "x > n"}]
    assert set(record["arms"]) == set(ablation.ARMS)

    def llm_claims(arm):
        return [c for c in record["arms"][arm]["claim_results"]
                if c["claim_id"].startswith("llm_claim_")]

    assert llm_claims("llm_off") == []
    assert llm_claims("llm_on_no_feedback")[0]["status"] == "COUNTEREXAMPLE"
    kinds = Counter(c["kind"] for c in record["calls"])
    assert kinds["claims"] == 1 and kinds["feedback"] >= 1
    assert all(c["arm"] == "llm_on_feedback"
               for c in record["calls"] if c["kind"] == "feedback")
    # replayed (cached) calls never reach the model a second time
    assert len(fake.calls) == sum(not c["cached"] for c in record["calls"])


def test_ablation_defaults_to_dry_run(monkeypatch, capsys, tmp_path):
    def forbidden(*args, **kwargs):
        raise AssertionError("dry run must not build a client")

    monkeypatch.setattr(run_benchmark, "build_llm_client", forbidden)
    assert ablation.main(["--out-dir", str(tmp_path / "out")]) == 0
    assert "DRY RUN" in capsys.readouterr().out
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("program", "line", "inputs", "first_violation", "expected"),
    [
        ("loops/p0145.py", 3, {}, 102, "UNKNOWN_TIMEOUT"),
        ("loops/p0016.py", 6, {"_initial_x": -1}, 1, "COUNTEREXAMPLE"),
    ],
)
def test_pipeline_does_not_prove_a_false_loop_claim(
    program, line, inputs, first_violation, expected
):
    from astverifier.core.pipeline import run_pipeline

    source = (audit.DATASET / program).read_text()
    result = run_pipeline(
        source,
        program_id=program,
        suggested_claims=[{"line": line, "expression": "x >= 0"}],
        enable_feedback=False,
    )
    claim = next(row for row in result.claim_results if row.claim_id.startswith("llm_claim_"))
    assert claim.status.value == expected
    if claim.counterexample:
        assert claim.counterexample.replay_verdict is True
    concrete = audit.replay_claim(source, claim.anchor.node_ids[0], "x >= 0", inputs)
    assert concrete["outcome"] == "confirmed"
    assert concrete["violation_visit"] == first_violation


def test_cot_pilot_keeps_control_flow_sentence_out_of_state_verification(tmp_path):
    import run_cot_pilot

    checkpoint = tmp_path / "loops_p0016.py.json"
    checkpoint.write_text(json.dumps({"joint": {"data": {"1": {
        "text": "Before every execution of line 5, if x is non-negative, the program has already returned.",
        "expression": "x >= 0",
    }}}}))
    data = run_cot_pilot.gather(None, "loops/p0016.py", tmp_path)
    row = run_cot_pilot.score(data)["rows"]["1"]
    assert row["unsupported_reason"]
    assert row["text_with_fix"] == "UNDECIDED"
    assert "predicate" not in row
