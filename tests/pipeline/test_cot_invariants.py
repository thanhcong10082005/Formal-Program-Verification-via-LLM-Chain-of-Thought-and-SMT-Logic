"""Regression tests for statement-level loop proofs and concrete witnesses."""

import json
import sys
from pathlib import Path

import pytest

from astverifier.shared.anchors import assign_ids
from astverifier.shared.concrete_probes import replay_claim

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "dataset_250"
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))


def node_id(source: str, line: int) -> str:
    import ast

    return next(
        i.as_string() for n, i in assign_ids(ast.parse(source)).items()
        if i.lineno == line)


@pytest.mark.parametrize(
    ("program", "line", "inputs", "first_violation", "expected"),
    [
        ("loops/p0145.py", 3, {}, 102, "COUNTEREXAMPLE"),
        ("loops/p0016.py", 6, {"_initial_x": -1}, 1, "COUNTEREXAMPLE"),
    ],
)
def test_pipeline_does_not_prove_a_false_loop_claim(
    program, line, inputs, first_violation, expected
):
    from astverifier.core.pipeline import run_pipeline

    source = (DATASET / program).read_text()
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
    concrete = replay_claim(source, claim.anchor.node_ids[0], "x >= 0", inputs)
    assert concrete["outcome"] == "confirmed"
    assert concrete["violation_visit"] == first_violation


def test_loop_invariant_proves_body_claim_and_checks_final_guard():
    from astverifier.core.pipeline import run_pipeline

    source = (DATASET / "loops/p0029.py").read_text()
    claims = [{"line": 5, "expression": "i % 2 == 1"}, {"line": 4, "expression": "i <= j"}]
    result = run_pipeline(source, suggested_claims=claims, enable_feedback=False)
    body, header = [c for c in result.claim_results if c.claim_id.startswith("llm_claim_")]
    assert body.status.value == "VERIFIED"
    assert "induction proved" in body.reason
    assert header.status.value == "COUNTEREXAMPLE"
    assert header.counterexample.replay_failing_state == {"i": 9, "j": 6}

    disabled = run_pipeline(
        source, suggested_claims=claims[:1], enable_feedback=False, enable_invariants=False
    )
    claim = next(c for c in disabled.claim_results if c.claim_id.startswith("llm_claim_"))
    assert claim.status.value == "UNKNOWN_TIMEOUT"


def test_loop_invariant_uses_branch_guards_and_the_state_before_the_target():
    from astverifier.core.pipeline import run_pipeline

    source = """def main(limit):
    i = 1
    while i < limit:
        i += 2
        if i >= 3:
            pass
        if i < 0:
            pass
"""
    claims = [
        {"line": 6, "expression": "i >= 3 and i % 2 == 1"},
        {"line": 8, "expression": "False"},
    ]
    result = run_pipeline(
        source, suggested_claims=claims, precondition="4 <= limit <= 12", enable_feedback=False
    )
    body, unreachable = [c for c in result.claim_results if c.claim_id.startswith("llm_claim_")]
    assert body.status.value == "VERIFIED"
    assert unreachable.status.value == "UNREACHABLE"


@pytest.mark.parametrize(
    ("program", "line", "expression"),
    [
        ("loops/p0080.py", 9, "i >= 0"),
        ("loops/p0086.py", 6, "i >= 0"),
        ("loops/p0091.py", 6, "x < 100"),
    ],
)
def test_loop_invariant_handles_else_return_and_enclosing_if(program, line, expression):
    from astverifier.core.pipeline import run_pipeline

    result = run_pipeline(
        (DATASET / program).read_text(),
        suggested_claims=[{"line": line, "expression": expression}],
        enable_feedback=False,
    )
    claim = next(c for c in result.claim_results if c.claim_id.startswith("llm_claim_"))
    assert claim.status.value == "VERIFIED"


def test_loop_witness_preserves_negative_parameters():
    import ast

    from astverifier.shared.prover import prove_loop_target

    source = (DATASET / "loops/p0102.py").read_text()
    target = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.If) and n.lineno == 9)
    expression = "x % 3 != 1 or y == 0"
    proof = prove_loop_target(
        source,
        target,
        ast.parse(expression, mode="eval").body,
        precondition="_initial_bound_1 == 2 and _initial_x == 0 and _initial_nd_1 == -1",
    )
    assert proof.verdict == "COUNTEREXAMPLE"
    assert proof.witness == {"_initial_bound_1": 2, "_initial_x": 0, "_initial_nd_1": -1}
    concrete = replay_claim(source, node_id(source, 9), expression, proof.witness)
    assert concrete["outcome"] == "confirmed"


def test_cot_pilot_keeps_control_flow_sentence_out_of_state_verification(tmp_path):
    import run_cot_pilot

    checkpoint = tmp_path / "loops_p0016.py.json"
    checkpoint.write_text(json.dumps({"joint_reachability_v1": {"data": {"1": {
        "text": "Before every execution of line 5, if x is non-negative, the program has already returned.",
        "expression": "x >= 0",
    }}}}))
    data = run_cot_pilot.gather(None, "loops/p0016.py", tmp_path)
    row = run_cot_pilot.score(data)["rows"]["1"]
    assert row["unsupported_reason"]
    assert row["text_with_fix"] == "UNDECIDED"
    assert "predicate" not in row
