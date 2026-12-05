"""Typed IR and native POST semantics, including loop visits and CE replay."""

import ast

import pytest

from astverifier.core.claim_ir import Sort, compile_claim, compile_ir
from astverifier.core.pipeline import run_pipeline
from astverifier.shared.schemas import ClaimPhase, StatusEnum


def check(
    source, line, expression, phase="POST", precondition="-12 <= n <= 12", **kwargs
):
    result = run_pipeline(
        source,
        suggested_claims=[
            {"line": line, "expression": expression, "phase": phase, **kwargs}
        ],
        precondition=precondition,
        enable_feedback=False,
    )
    return next(r for r in result.claim_results if r.claim_id.startswith("llm_claim_"))


def test_post_first_assignment_is_supported_but_pre_is_not():
    source = "def main(n):\n    q = n // 11\n    return q\n"
    assert check(source, 2, "q == n // 11", "PRE").status == StatusEnum.UNSUPPORTED
    result = check(source, 2, "q == n // 11")
    assert result.status == StatusEnum.VERIFIED and result.phase == ClaimPhase.POST
    assert result.anchor.source_lines == [2]


def test_wrong_description_is_not_replaced_by_the_actual_assignment():
    source = "def main(n):\n    q = n // 11\n    return q\n"
    result = check(source, 2, "q == n // 12")
    assert result.status == StatusEnum.COUNTEREXAMPLE
    assert result.counterexample.replay_verdict is True
    state = result.counterexample.replay_failing_state
    assert state["q"] != state["n"] // 12


def test_input_domain_is_evaluated_before_the_assignment_changes_parameter():
    source = "def main(n):\n    n = n + 1\n    return n\n"
    assert (
        check(source, 2, "n == 1", precondition="n == 0").status == StatusEnum.VERIFIED
    )
    result = check(source, 2, "n == n + 1", precondition="n == 0")
    assert result.status == StatusEnum.COUNTEREXAMPLE
    assert result.counterexample.replay_verdict is True


def test_post_snapshots_use_old_values_and_replay_captures_them():
    source = "def main(n):\n    n = n + 2\n    return n\n"
    correct = check(source, 2, "n == __claim_pre_n + 2")
    assert correct.status == StatusEnum.VERIFIED
    wrong = check(source, 2, "n == __claim_pre_n + 3")
    assert wrong.status == StatusEnum.COUNTEREXAMPLE
    assert wrong.counterexample.replay_verdict is True
    state = wrong.counterexample.replay_failing_state
    assert state["n"] == state["__claim_pre_n"] + 2


def test_loop_snapshot_is_refreshed_for_each_visit():
    source = (
        "def main(n):\n    i = 0\n    while i < n:\n        i = i + 1\n    return i\n"
    )
    assert check(source, 4, "i == __claim_pre_i + 1").status == StatusEnum.VERIFIED
    result = check(source, 4, "i == __claim_pre_i + 2")
    assert result.status == StatusEnum.COUNTEREXAMPLE
    assert result.counterexample.replay_verdict is True


def test_post_branch_is_not_moved_to_the_merge_and_dead_state_is_false():
    source = "def main(n):\n    if n < 0:\n        ax = -n\n    else:\n        ax = n\n    return ax\n"
    assert check(source, 3, "ax == -n").status == StatusEnum.VERIFIED
    dead = check(source, 3, "ax == -n", precondition="0 <= n <= 12")
    assert dead.status == StatusEnum.UNREACHABLE and dead.aligned is False


@pytest.mark.parametrize(
    "expression,status",
    [
        ("i >= 1", StatusEnum.VERIFIED),
        ("i <= 1", StatusEnum.COUNTEREXAMPLE),
    ],
)
def test_post_loop_body_checks_all_visits_with_spacer(expression, status):
    source = (
        "def main(n):\n    i = 0\n    while i < n:\n        i = i + 1\n    return i\n"
    )
    result = check(source, 4, expression)
    assert result.status == status
    if status == StatusEnum.COUNTEREXAMPLE:
        assert result.counterexample.replay_verdict is True
        assert result.counterexample.replay_failing_state["i"] > 1


def test_post_replay_without_any_function_inputs():
    source = "def main():\n    x = 1\n    return x\n"
    result = check(source, 2, "x == 2", precondition="True")
    assert result.status == StatusEnum.COUNTEREXAMPLE
    assert result.counterexample.replay_verdict is True
    assert result.counterexample.replay_failing_state["x"] == 1


@pytest.mark.parametrize(
    "source,line",
    [
        ("def main(n):\n    __claim_pre_n = 100\n    n = n + 1\n    return n\n", 3),
        ("def main(n, __claim_pre_n):\n    n = n + 1\n    return n\n", 2),
    ],
)
def test_source_cannot_impersonate_the_reserved_snapshot_namespace(source, line):
    assert (
        check(source, line, "n == __claim_pre_n + 1").status == StatusEnum.UNSUPPORTED
    )


def test_unsupported_post_statement_and_unreachable_post_are_rejected():
    source = "def main(n):\n    x = n\n    return x\n"
    assert check(source, 3, "x == n").status == StatusEnum.UNSUPPORTED
    assert (
        check(source, 2, "False", kind="UNREACHABLE").status == StatusEnum.UNSUPPORTED
    )


def test_shadowed_source_builtin_does_not_fabricate_a_reachable_post_state():
    source = "def main(n, abs):\n    q = abs(n)\n    return q\n"
    assert check(source, 2, "q >= 0").status == StatusEnum.UNSUPPORTED


def test_wp_does_not_substitute_a_state_variable_for_a_builtin_operator():
    source = "def main(n):\n    abs = 1\n    return abs\n"
    result = check(source, 2, "abs == abs(n)")
    assert result.status == StatusEnum.COUNTEREXAMPLE
    assert result.counterexample.replay_verdict is True


@pytest.mark.parametrize(
    "tree",
    [
        ["add", True, 1],
        ["implies", 1, True],
        ["eq", "n", False],
        ["abs", "n", 1],
        ["div", "n", 0],
        ["div", "n", "n"],
        ["unknown", "n"],
        "old_n",
        ["return", "n"],
    ],
)
def test_ill_typed_or_unavailable_ir_is_rejected(tree):
    with pytest.raises(ValueError):
        compile_ir(tree, {"n": Sort.INT})


def test_implication_and_multi_argument_max_lowering_are_local_and_typed():
    symbols = {"a": Sort.INT, "b": Sort.INT, "c": Sort.INT}
    expression = compile_ir(
        ["implies", ["lt", "a", 0], ["eq", "c", ["max", "a", "b", "c"]]], symbols
    )
    tree = ast.parse(expression, mode="eval")
    assert not any(isinstance(n, ast.Call) and len(n.args) != 2 for n in ast.walk(tree))
    assert isinstance(tree.body, ast.BoolOp)


def test_compile_claim_validates_phase_visibility_and_boolean_result():
    source = "def main(n):\n    q = n // 11\n    return q\n"
    raw = {
        "kind": "STATE",
        "line": 2,
        "phase": "POST",
        "predicate": ["eq", "q", ["div", "n", 11]],
    }
    claim, expression = compile_claim(source, raw)
    assert claim.phase == ClaimPhase.POST and expression == "q == n // 11"
    with pytest.raises(ValueError):
        compile_claim(source, {**raw, "phase": "PRE"})
    with pytest.raises(ValueError):
        compile_claim(source, {**raw, "predicate": ["add", "q", 1]})


def test_ir_snapshots_require_post_phase_and_an_initialized_old_variable():
    source = "def main(n):\n    q = n // 11\n    return q\n"
    raw = {
        "kind": "STATE",
        "line": 2,
        "phase": "POST",
        "predicate": ["eq", "q", ["div", ["pre", "n"], 11]],
    }
    _, expression = compile_claim(source, raw)
    assert expression == "q == __claim_pre_n // 11"
    with pytest.raises(ValueError):
        compile_claim(source, {**raw, "predicate": ["eq", "q", ["pre", "q"]]})
    with pytest.raises(ValueError):
        compile_ir(["eq", "n", ["pre", "n"]], {"n": Sort.INT})
