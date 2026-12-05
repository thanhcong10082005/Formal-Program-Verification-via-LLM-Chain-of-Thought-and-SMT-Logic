"""Scoped IR must preserve errors, timing, clauses and non-vacuity."""

import pytest

from astverifier.core.scoped_ir import (
    aggregate,
    compile_bundle,
    compile_obligation,
    verify_obligation,
)


def check(source, **raw):
    raw.setdefault("evidence", "claim")
    return verify_obligation(source, compile_obligation(source, raw))


@pytest.mark.parametrize(
    "kind,line,predicate,label",
    [
        ("CODE_TEST", 2, ["gt", "n", 0], "TRUE"),
        ("CODE_TEST", 2, ["lt", "n", 0], "FALSE"),
        ("CODE_ASSERT", 4, ["gt", "n", 0], "TRUE"),
        ("CODE_ASSERT", 4, ["ge", "n", 0], "FALSE"),
        ("CODE_ASSERT", 2, ["gt", "n", 0], "FALSE"),
    ],
)
def test_code_description_is_not_safety(kind, line, predicate, label):
    source = "def main(n):\n    if n > 0:\n        n = n\n    assert n > 0\n"
    assert check(source, kind=kind, line=line, predicate=predicate)["label"] == label


def test_multi_statement_snapshots_and_wrong_delta():
    source = "def main(x,y):\n    x = x + 1\n    y = y + 2\n    return x\n"
    raw = {
        "kind": "TRANSITION",
        "line": 2,
        "end_line": 3,
        "phase": "POST",
        "predicate": [
            "and",
            ["eq", "x", ["add", ["pre", "x"], 1]],
            ["eq", "y", ["add", ["pre", "y"], 2]],
        ],
    }
    assert check(source, **raw)["label"] == "TRUE"
    raw["predicate"][1][-1][-1] = 2
    assert check(source, **raw)["label"] == "FALSE"
    raw["line"] = 3
    assert check(source, **raw)["label"] == "FALSE"


def test_region_copies_and_multiple_clauses():
    source = "def main(a,b):\n    x = a\n    y = b\n    return y\n"
    assert (
        check(
            source,
            kind="TRANSITION",
            line=2,
            end_line=3,
            phase="POST",
            predicate=["and", ["eq", "x", "a"], ["eq", "y", "b"]],
        )["label"]
        == "TRUE"
    )
    assert aggregate(["TRUE", "UNKNOWN"]) == "UNKNOWN"
    assert aggregate(["TRUE", "FALSE", "UNKNOWN"]) == "FALSE"


def test_transition_if_merge_and_assumed_skip():
    source = "def main(n,m):\n    if n > m:\n        m = n\n    return m\n"
    assert (
        check(
            source,
            kind="TRANSITION",
            line=2,
            end_line=3,
            phase="POST",
            assumption=["not", ["gt", "n", "m"]],
            predicate=["eq", "m", ["pre", "m"]],
        )["label"]
        == "TRUE"
    )
    assert (
        check(
            source,
            kind="TRANSITION",
            line=2,
            end_line=3,
            phase="POST",
            predicate=["eq", "m", ["pre", "m"]],
        )["label"]
        == "FALSE"
    )


def test_assumption_must_have_reachable_witness():
    source = "def main(n):\n    x = n\n    return x\n"
    base = {"kind": "STATE", "line": 3, "predicate": ["eq", "x", "n"]}
    assert check(source, **base, assumption=["lt", "n", 0])["label"] == "TRUE"
    assert check(source, **base, assumption=["lt", "n", -12])["label"] == "FALSE"


@pytest.mark.parametrize(
    "branch,effect,predicate,label",
    [
        ("body", "ENTER", ["lt", "n", 0], "TRUE"),
        ("body", "SKIP", ["ge", "n", 0], "TRUE"),
        ("body", "ENTER", ["ge", "n", 0], "FALSE"),
        ("orelse", "ENTER", ["ge", "n", 0], "FALSE"),
    ],
)
def test_control_return_and_missing_arm(branch, effect, predicate, label):
    source = "def main(n):\n    if n < 0:\n        return\n    x = 0\n"
    assert (
        check(
            source,
            kind="CONTROL",
            line=3,
            controller_line=2,
            controller_kind="IF",
            branch=branch,
            effect=effect,
            predicate=predicate,
            statement_kind="RETURN",
        )["label"]
        == label
    )


def test_while_else_is_not_an_if_else():
    source = "def main(n):\n    while n > 0:\n        n = n - 1\n        if n > 5:\n            x = 1\n    else:\n        x = 2\n    return x\n"
    assert (
        check(
            source,
            kind="CONTROL",
            line=7,
            controller_line=4,
            controller_kind="IF",
            branch="orelse",
            effect="ENTER",
            predicate=["le", "n", 5],
        )["label"]
        == "FALSE"
    )


def test_transition_rejects_cross_branch_and_loop_regions():
    source = (
        "def main(n):\n    x = 0\n    while x < n:\n        x = x + 1\n    return x\n"
    )
    with pytest.raises(ValueError, match="catalog region"):
        check(
            source,
            kind="TRANSITION",
            line=2,
            end_line=4,
            phase="POST",
            predicate=["eq", "x", 0],
        )


def test_target_before_loop_has_complete_return_prefix():
    source = "def main(n):\n    if n < 0:\n        return\n    i = 0\n    while i < n:\n        i = i + 1\n    return i\n"
    assert (
        check(source, kind="STATE", line=4, phase="POST", predicate=["eq", "i", 0])[
            "label"
        ]
        == "TRUE"
    )
    # A later loop target must still cover every iteration, not just first visit.
    assert (
        check(source, kind="STATE", line=6, phase="POST", predicate=["eq", "i", 1])[
            "label"
        ]
        == "FALSE"
    )


def test_exact_evidence_and_strict_schema():
    source = "def main(n):\n    x = n\n"
    with pytest.raises(ValueError, match="exact substring"):
        compile_bundle(
            source,
            "original",
            {
                "obligations": [
                    {
                        "kind": "STATE",
                        "line": 2,
                        "phase": "POST",
                        "predicate": ["eq", "x", "n"],
                        "evidence": "invented",
                    }
                ]
            },
        )
    with pytest.raises(ValueError):
        compile_obligation(
            source,
            {
                "kind": "STATE",
                "line": 2,
                "phase": "POST",
                "predicate": ["eq", "x", "n"],
                "evidence": "claim",
                "surprise": 1,
            },
        )


def test_region_concrete_snapshots_pair_entry_and_exit_on_every_iteration():
    import ast

    from astverifier.shared.anchors import assign_ids
    from astverifier.shared.concrete_probes import Probe, Runner

    source = "def main(n):\n    x = 0\n    y = 0\n    while x < n:\n        x = x + 1\n        y = y + 2\n    return y\n"
    ids = {
        node.lineno: nid.as_string()
        for node, nid in assign_ids(ast.parse(source)).items()
        if isinstance(node, ast.stmt)
    }
    probes = [
        Probe(
            "correct",
            ids[6],
            "x == __claim_pre_x + 1 and y == __claim_pre_y + 2",
            mode="post",
            capture_pre=True,
            snapshot_node_id=ids[5],
        ),
        Probe(
            "wrong",
            ids[6],
            "x == __claim_pre_x + 2",
            mode="post",
            capture_pre=True,
            snapshot_node_id=ids[5],
        ),
    ]
    runner = Runner(source, probes)
    records, end = runner.run({"n": 3}, ["correct", "wrong"], 100)
    assert end == "returned"
    assert records["correct"]["visits"] == 3 and records["correct"]["violation"] is None
    assert records["wrong"]["violation"] == 1


def test_if_region_exit_hook_observes_both_arms():
    import ast

    from astverifier.shared.anchors import assign_ids
    from astverifier.shared.concrete_probes import Probe, Runner

    source = "def main(n,m):\n    if n > m:\n        m = n\n    return m\n"
    nid = next(
        i.as_string()
        for n, i in assign_ids(ast.parse(source)).items()
        if isinstance(n, ast.If)
    )
    runner = Runner(
        source,
        [
            Probe(
                "c",
                nid,
                "m == max(__claim_pre_m, __claim_pre_n)",
                mode="post",
                capture_pre=True,
                snapshot_node_id=nid,
            )
        ],
    )
    for n in (-1, 1):
        records, _ = runner.run({"n": n, "m": 0}, ["c"], 100)
        assert records["c"]["visits"] == 1 and records["c"]["violation"] is None


def test_entry_pre_alias_is_identity_but_post_snapshot_stays_distinct():
    source = "def main(n,m):\n    if n > m:\n        m = n\n    return m\n"
    assert (
        check(source, kind="CODE_TEST", line=2, predicate=["gt", "n", ["pre", "m"]])[
            "label"
        ]
        == "TRUE"
    )
    assert (
        check(
            source,
            kind="TRANSITION",
            line=2,
            end_line=3,
            phase="POST",
            assumption=["not", ["gt", "n", ["pre", "m"]]],
            predicate=["eq", "m", ["pre", "m"]],
        )["label"]
        == "TRUE"
    )
    with pytest.raises(ValueError, match="Unknown"):
        check(source, kind="STATE", line=2, predicate=["eq", ["pre", "x"], 0])


def test_syntactic_variable_aliases_and_fixed_unreachable_payload():
    source = "def main(n):\n    x = n\n    if x > 12:\n        assert False\n"
    assert (
        check(source, kind="STATE", line=2, phase="POST", predicate=["eq", "x", ["n"]])[
            "label"
        ]
        == "TRUE"
    )
    assert (
        check(source, kind="UNREACHABLE", line=4, predicate=["false"])["label"]
        == "TRUE"
    )
    assert (
        check(source, kind="UNREACHABLE", line=2, predicate=["false"])["label"]
        == "FALSE"
    )


def test_evidence_formatting_alignment_changes_no_words():
    source = "def main(n):\n    x = n\n"
    quote = "Variable `x` becomes `n`"
    raw = {
        "obligations": [
            {
                "kind": "STATE",
                "line": 2,
                "phase": "POST",
                "predicate": ["eq", "x", "n"],
                "evidence": "Variable x becomes n.",
            }
        ]
    }
    bundle = compile_bundle(source, quote, raw)
    assert bundle["ir"]["obligations"][0]["evidence"] in quote
    raw["obligations"][0]["evidence"] = "Variable x becomes zero."
    with pytest.raises(ValueError, match="exact substring"):
        compile_bundle(source, quote, raw)
