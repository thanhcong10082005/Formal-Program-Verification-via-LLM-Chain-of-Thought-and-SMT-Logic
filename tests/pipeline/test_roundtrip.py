"""Roundtrip consistency must not be confused with claim truth or coverage."""

import pytest
import z3

from astverifier.core.roundtrip import (
    compile_formalization,
    equivalent,
    expand_integer_ite,
    parse_term,
    to_tree,
)
from astverifier.core.scoped_ir import verify_obligation

SOURCE = "def main(_initial_x):\n    x = _initial_x\n    x = x + 1\n    assert x > _initial_x\n"
SPANS = {"p1": "x increases by two"}


def formal(formula, **extra):
    return {
        "claims": [
            {
                "id": "c1",
                "span_id": "p1",
                "kind": "TRANSITION",
                "line": 3,
                "end_line": 3,
                "phase": "POST",
                "formula": formula,
                **extra,
            }
        ],
        "unsupported": [],
        "coverage_complete": True,
    }


def test_faithful_false_claim_roundtrip_passes_but_code_refutes():
    a = compile_formalization(SOURCE, formal("(= x (+ pre__x 2))"), SPANS)
    b = compile_formalization(SOURCE, formal("(= (- x pre__x) 2)"), SPANS)
    assert equivalent(SOURCE, a, b)["status"] == "UNSAT"
    assert verify_obligation(SOURCE, a[0]["compiled"])["label"] == "FALSE"


def test_dropped_clause_and_wrong_scope_cannot_be_equivalent():
    a = compile_formalization(SOURCE, formal("(and (= x (+ pre__x 1)) (> x 0))"), SPANS)
    b = compile_formalization(SOURCE, formal("(= x (+ pre__x 1))"), SPANS)
    assert equivalent(SOURCE, a, b)["status"] == "SAT"
    b[0]["raw"]["phase"] = "PRE"
    assert equivalent(SOURCE, a, b)["status"] == "SAT"


@pytest.mark.parametrize(
    "text",
    [
        "(forall ((u Int)) (= u u))",
        "(= ghost 1)",
        "true) (check-sat) ;",
        "(assert true)",
        '(= x "bad")',
    ],
)
def test_reject_nonclaim_smt(text):
    with pytest.raises(ValueError):
        parse_term(text, SOURCE)


def test_whole_cot_cannot_silently_drop_paragraph_or_unsupported_clause():
    payload = formal("(= x (+ pre__x 1))")
    with pytest.raises(ValueError, match="paragraph"):
        compile_formalization(SOURCE, payload, {**SPANS, "p2": "additional claim"})
    payload["unsupported"] = ["missing meaning"]
    with pytest.raises(ValueError, match="WHOLE_COT_UNSUPPORTED"):
        compile_formalization(SOURCE, payload, SPANS)


def test_integer_ite_expansion_preserves_formula():
    original = parse_term("(= x (ite (< pre__x 0) (- pre__x) pre__x))", SOURCE)
    expanded = expand_integer_ite(original)
    solver = z3.Solver()
    solver.add(z3.Xor(original, expanded))
    assert solver.check() == z3.unsat
    assert to_tree(expanded)[0] == "or"


def test_grounding_exception_is_controlled_failure():
    payload = formal("(= x 1)")
    payload["claims"][0].update(kind="STATE", line=1, phase="PRE")
    del payload["claims"][0]["end_line"]
    with pytest.raises(ValueError, match="GROUNDING_OR_COMPILE"):
        compile_formalization(SOURCE, payload, SPANS)


def test_missing_coverage_fields_is_repairable_schema_error_not_honest_abstention():
    payload = formal("(= x (+ pre__x 1))")
    del payload["coverage_complete"]
    with pytest.raises(ValueError, match="SCHEMA:") as exc:
        compile_formalization(SOURCE, payload, SPANS)
    assert "WHOLE_COT_UNSUPPORTED" not in str(exc.value)
