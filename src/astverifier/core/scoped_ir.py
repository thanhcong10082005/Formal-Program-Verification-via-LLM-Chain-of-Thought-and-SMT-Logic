"""Typed scoped obligations: structural descriptions and exact block transitions.

No LLM Python, SMT strings, invariants or reference labels enter this module.
All source relations and substitutions are constructed from the trusted AST.
"""

from __future__ import annotations

import ast
import copy
from typing import Any, Literal

import z3
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from ..shared.schemas import PRE_STATE_PREFIX
from ..shared.subset import check_and_normalize
from .binding import _definite_after_statement, supports_post
from .claim_ir import compile_claim, compile_ir, point_catalog, symbol_sorts
from .executor import SymState
from .invariants import LoopInvariantGenerator
from .obligations import _claim_to_z3
from .pipeline import run_pipeline


class Obligation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal[
        "STATE", "UNREACHABLE", "CODE_TEST", "CODE_ASSERT", "TRANSITION", "CONTROL"
    ]
    evidence: str = Field(min_length=1)
    line: StrictInt = Field(gt=0)
    phase: Literal["PRE", "POST"] = "PRE"
    predicate: Any = None
    assumption: Any = None
    end_line: StrictInt | None = None
    controller_line: StrictInt | None = None
    controller_kind: Literal["IF", "WHILE"] | None = None
    branch: Literal["body", "orelse"] | None = None
    effect: Literal["ENTER", "SKIP"] | None = None
    statement_kind: Literal["ASSIGN", "RETURN", "ASSERT", "IF", "WHILE"] | None = None


class Bundle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    obligations: list[Obligation] = Field(min_length=1, max_length=12)


def _source(source):
    gate = check_and_normalize(source)
    if not gate.accepted:
        raise ValueError(f"Source outside trusted subset: {gate.rejected_reason}")
    return ast.parse(source)


def _node(tree, line):
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.stmt) and n.lineno == line]
    if len(nodes) != 1:
        raise ValueError(f"Ambiguous/missing statement L{line}")
    return nodes[0]


def _pure(node, shadowed):
    if supports_post(node, shadowed_builtins=shadowed):
        return True
    return (
        isinstance(node, ast.If)
        and supports_post(
            ast.Assign(
                targets=[ast.Name(id="_guard", ctx=ast.Store())], value=node.test
            ),
            shadowed_builtins=shadowed,
        )
        and all(_pure(n, shadowed) for n in node.body + node.orelse)
    )


def regions(source):
    """Only total assignment/if regions in one statement list; never cross loops."""
    tree = _source(source)
    shadowed = {
        n.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
    } | {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}
    out = []
    for parent in ast.walk(tree):
        for _, value in ast.iter_fields(parent):
            if (
                not isinstance(value, list)
                or not value
                or not all(isinstance(n, ast.stmt) for n in value)
            ):
                continue
            for i in range(len(value)):
                for j in range(i, min(len(value), i + 8)):
                    block = value[i : j + 1]
                    if not _pure(value[j], shadowed):
                        break
                    out.append((block[0].lineno, block[-1].end_lineno, block))
    return out


def catalog(source):
    tree = _source(source)
    points = point_catalog(source)
    return {
        "points": points,
        "regions": [{"start_line": a, "end_line": b} for a, b, _ in regions(source)],
        "control_edges": [
            {
                "controller_line": n.lineno,
                "controller_kind": type(n).__name__.upper(),
                "branch": branch,
                "direct_statement_lines": [x.lineno for x in getattr(n, branch)],
            }
            for n in ast.walk(tree)
            if isinstance(n, ast.If | ast.While)
            for branch in ("body", "orelse")
            if getattr(n, branch)
        ],
    }


def _substitute(expr, env, *, resolve_snapshots=False):
    class Replace(ast.NodeTransformer):
        def visit_Call(self, node):  # noqa: N802 - AST protocol
            node.args = [self.visit(x) for x in node.args]
            return node

        def visit_Name(self, node):  # noqa: N802 - AST protocol
            if node.id.startswith(PRE_STATE_PREFIX):
                return (
                    ast.Name(node.id[len(PRE_STATE_PREFIX) :], ast.Load())
                    if resolve_snapshots
                    else node
                )
            return copy.deepcopy(env.get(node.id, node))

    return ast.fix_missing_locations(Replace().visit(copy.deepcopy(expr)))


def _wp(block, expr):
    for stmt in reversed(block):
        if isinstance(stmt, ast.Assign):
            expr = _substitute(expr, {stmt.targets[0].id: stmt.value})
        elif isinstance(stmt, ast.If):
            expr = ast.IfExp(
                copy.deepcopy(stmt.test),
                _wp(stmt.body, copy.deepcopy(expr)),
                _wp(stmt.orelse, copy.deepcopy(expr)),
            )
        else:
            raise ValueError("Non-total region")
    return expr


def _entry_aliases(value):
    """At PRE/assumption entry, pre(x) and bare x denote the same entry value.

    This is a phase-defined identity, not correction using source RHS/truth.
    POST/transition predicates keep their distinct snapshots unchanged.
    """
    if isinstance(value, list):
        if len(value) == 2 and value[0] == "pre" and isinstance(value[1], str):
            return value[1]
        return [_entry_aliases(x) for x in value]
    return value


def _leaf_aliases(value, symbols):
    if isinstance(value, list):
        if len(value) == 1 and isinstance(value[0], str) and value[0] in symbols:
            return value[0]
        return [_leaf_aliases(x, symbols) for x in value]
    return value


def compile_obligation(source, raw):
    obj = Obligation.model_validate(raw)
    tree = _source(source)
    node = _node(tree, obj.line)
    symbols = symbol_sorts(source)
    if any(n.startswith(PRE_STATE_PREFIX) for n in symbols):
        raise ValueError("Reserved snapshot namespace collision")
    point = next(p for p in point_catalog(source) if p["line"] == obj.line)
    obj.predicate = (
        False if obj.kind == "UNREACHABLE" else _leaf_aliases(obj.predicate, symbols)
    )
    obj.assumption = _leaf_aliases(obj.assumption, symbols)
    data = obj.model_dump(mode="json")
    control_fields = (
        obj.controller_line,
        obj.controller_kind,
        obj.branch,
        obj.effect,
        obj.statement_kind,
    )
    if obj.kind != "CONTROL" and any(v is not None for v in control_fields):
        raise ValueError("Control fields only belong to CONTROL")
    if obj.kind != "TRANSITION" and obj.end_line is not None:
        raise ValueError("end_line only belongs to TRANSITION")
    if obj.kind in ("STATE", "UNREACHABLE"):
        basic = {k: data[k] for k in ("kind", "line", "phase", "predicate")}
        if obj.phase == "PRE":
            basic["predicate"] = _entry_aliases(basic["predicate"])
        _, expression = compile_claim(source, basic)
        if obj.kind == "STATE" and type(obj.predicate) is bool:
            raise ValueError("Bare Boolean does not capture a substantive state claim")
        data.update(expression=expression, proof_line=obj.line, proof_phase=obj.phase)
    elif obj.kind == "TRANSITION":
        if obj.phase != "POST" or obj.end_line is None:
            raise ValueError("TRANSITION requires POST and end_line")
        matches = [
            b for a, e, b in regions(source) if a == obj.line and e == obj.end_line
        ]
        if len(matches) != 1:
            raise ValueError("Transition must match one catalog region exactly")
        block = matches[0]
        visible = set(point["PRE"])
        for stmt in block:
            visible = _definite_after_statement(stmt, visible)
        expression = compile_ir(obj.predicate, symbols, allow_pre_snapshot=True)
        for name in _names(expression):
            if name.startswith(PRE_STATE_PREFIX):
                if name[len(PRE_STATE_PREFIX) :] not in point["PRE"]:
                    raise ValueError("Snapshot variable unavailable at region entry")
            elif name not in visible:
                raise ValueError("Variable unavailable at region exit")
        if type(obj.predicate) is bool:
            raise ValueError("Bare Boolean transition")
        lowered = _wp(block, ast.parse(expression, mode="eval").body)
        lowered = _substitute(lowered, {}, resolve_snapshots=True)
        data.update(
            expression=expression,
            proof_expression=ast.unparse(ast.fix_missing_locations(lowered)),
            proof_line=obj.line,
            proof_phase="PRE",
        )
    else:
        if obj.phase != "PRE" or obj.assumption is not None or obj.end_line is not None:
            raise ValueError(
                "Structural obligations require PRE without assumption/end_line"
            )
        expected = ast.Assert if obj.kind == "CODE_ASSERT" else (ast.If, ast.While)
        if obj.kind == "CONTROL":
            if (
                obj.controller_line is None
                or obj.controller_kind is None
                or obj.branch is None
                or obj.effect is None
            ):
                raise ValueError(
                    "CONTROL requires controller_line, controller_kind, branch, effect"
                )
            controller = _node(tree, obj.controller_line)
            if not isinstance(controller, ast.If | ast.While):
                raise ValueError("Controller is not a conditional")
            if obj.controller_kind == "WHILE":
                raise ValueError(
                    "Loop execution relations need termination semantics, unsupported"
                )
            # Predicate names belong to the controller PRE, not target PRE.
            point = next(
                p for p in point_catalog(source) if p["line"] == obj.controller_line
            )
        elif not isinstance(node, expected):
            # A wrong stated statement kind is a falsifiable structural claim.
            data["statement_type_matches"] = False
        expression = compile_ir(_entry_aliases(obj.predicate), symbols)
        if not _names(expression) <= set(point["PRE"]):
            raise ValueError("Structural predicate uses unavailable variables")
        data["expression"] = expression
    if obj.assumption is not None:
        if obj.kind == "UNREACHABLE" or obj.phase != "PRE" and obj.kind != "TRANSITION":
            raise ValueError("Assumptions apply to PRE state / region entry only")
        assumption = compile_ir(_entry_aliases(obj.assumption), symbols)
        if not _names(assumption) <= set(point["PRE"]):
            raise ValueError("Assumption variables unavailable at entry")
        data["assumption_expression"] = assumption
    return data


def _names(expression):
    return {
        n.id
        for n in ast.walk(ast.parse(expression, mode="eval"))
        if isinstance(n, ast.Name) and n.id not in {"abs", "min", "max"}
    }


def _align_evidence(quote, evidence):
    if evidence in quote:
        return evidence
    # Formatting-only alignment: ignore Markdown backticks/whitespace and an
    # optional trailing punctuation mark. Never paraphrase/add/remove words.
    candidate = evidence.rstrip(" .!?;:")
    wanted = "".join(c for c in candidate if c != "`" and not c.isspace())
    offsets = [i for i, c in enumerate(quote) if c != "`" and not c.isspace()]
    dense = "".join(quote[i] for i in offsets)
    index = dense.find(wanted) if wanted else -1
    if index < 0:
        raise ValueError(
            "Obligation evidence must be an exact substring of fixed excerpt (formatting-only alignment allowed)"
        )
    return quote[offsets[index] : offsets[index + len(wanted) - 1] + 1]


def compile_bundle(source, quote, raw):
    bundle = Bundle.model_validate(raw)
    obligations = []
    for obj in bundle.obligations:
        obj.evidence = _align_evidence(quote, obj.evidence)
        obligations.append(compile_obligation(source, obj.model_dump(mode="json")))
    return {
        "ir": {
            "obligations": [
                {k: o[k] for k in Obligation.model_fields} for o in obligations
            ]
        },
        "obligations": obligations,
        "canonical_meaning": [meaning(o) for o in obligations],
    }


def meaning(o):
    scope = f"integer function inputs [-12,12]; assume {o.get('assumption_expression', 'True')} at entry"
    if o["kind"] == "TRANSITION":
        return f"{scope}; PRE L{o['line']} -> POST L{o['end_line']}: {o['expression']}; every pre_x is frozen at L{o['line']} entry; checked at every visit"
    if o["kind"] == "CONTROL":
        return f"Code has {o['controller_kind']} L{o['controller_line']}: when ({o['expression']}), {o['effect']} {o['branch']} statement L{o['line']} of kind {o['statement_kind'] or 'any'}"
    if o["kind"] in ("CODE_TEST", "CODE_ASSERT"):
        return f"Code at L{o['line']} {'tests' if o['kind'] == 'CODE_TEST' else 'asserts'} predicate ({o['expression']}); does NOT claim predicate always true"
    if o["kind"] == "UNREACHABLE":
        return f"For function inputs [-12,12], statement L{o['line']} NEVER EXECUTES. This is a dead-statement assertion, NOT a state formula holding at a live point."
    return f"{scope}; STATE {o['phase']} L{o['line']}: the Boolean formula ({o['expression']}) IS TRUE at EVERY reachable visit. It is NOT just the expression tested by the code. At least one visit must exist."


def _state_check(source, line, phase, expression, kind="STATE"):
    fn = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef))
    domain = " and ".join(f"-12 <= {a.arg} <= 12" for a in fn.args.args) or "True"
    result = run_pipeline(
        source,
        precondition=domain,
        suggested_claims=[
            {"line": line, "phase": phase, "expression": expression, "kind": kind}
        ],
        enable_feedback=False,
        feedback_on_asserts=False,
        invariant_generator=LoopInvariantGenerator(llm_client=None, use_llm=False),
        do_replay=True,
    )
    item = next(r for r in result.claim_results if r.claim_id.startswith("llm_claim_"))
    # A satisfiable SMT model is a valid counterexample; replay is supplementary.
    label = "UNKNOWN" if item.aligned is None else "TRUE" if item.aligned else "FALSE"
    return {"label": label, "solver": item.model_dump(mode="json")}


def verify_obligation(source, o):
    kind = o["kind"]
    if kind in ("CODE_TEST", "CODE_ASSERT", "CONTROL"):
        tree = _source(source)
        node = _node(tree, o["line"])
        symbols = symbol_sorts(source)
        state = SymState(
            {k: z3.Int(k) if s == "int" else z3.Bool(k) for k, s in symbols.items()}
        )
        expected = _claim_to_z3(
            ast.parse(o["expression"], mode="eval").body, state=state
        )
        structural = True
        if kind == "CONTROL":
            controller = _node(tree, o["controller_line"])
            structural = isinstance(controller, ast.If) and node in getattr(
                controller, o["branch"]
            )
            if o["statement_kind"]:
                structural &= type(node).__name__.upper() == o["statement_kind"]
            actual = _claim_to_z3(controller.test, state=state)
            if (o["branch"] == "orelse") != (o["effect"] == "SKIP"):
                actual = z3.Not(actual)
        elif isinstance(
            node, ast.Assert if kind == "CODE_ASSERT" else (ast.If, ast.While)
        ):
            actual = _claim_to_z3(node.test, state=state)
        else:
            structural, actual = False, z3.BoolVal(False)
        solver = z3.Solver()
        solver.set(timeout=5000)
        mismatch = z3.Or(z3.BoolVal(not structural), z3.Xor(expected, actual))
        solver.add(mismatch)
        status = solver.check()
        return {
            "label": "TRUE"
            if status == z3.unsat
            else "FALSE"
            if status == z3.sat
            else "UNKNOWN",
            "solver": {
                "query": "structural mismatch OR predicate XOR",
                "status": str(status),
                "structural_match": bool(structural),
                "actual_predicate": str(actual),
                "counterexample": str(solver.model()) if status == z3.sat else None,
            },
        }
    expression = o.get("proof_expression", o["expression"])
    line, phase = o["proof_line"], o["proof_phase"]
    proofs = []
    if "assumption_expression" in o:
        assumption = o["assumption_expression"]
        # Existence of a state satisfying A is refutation of universal not(A).
        witness = _state_check(source, line, "PRE", f"not ({assumption})")
        proofs.append({"role": "assumption_witness", **witness})
        if (
            witness["solver"]["status"] == "VERIFIED"
            or witness["solver"]["status"] == "UNREACHABLE"
        ):
            return {
                "label": "FALSE",
                "proofs": proofs,
                "reason": "no reachable assumption witness",
            }
        if witness["solver"]["status"] != "COUNTEREXAMPLE":
            return {"label": "UNKNOWN", "proofs": proofs}
        expression = f"not ({assumption}) or ({expression})"
    result = _state_check(
        source,
        line,
        phase,
        expression,
        "UNREACHABLE" if kind == "UNREACHABLE" else "STATE",
    )
    return {**result, "proofs": proofs}


def aggregate(labels):
    return (
        "FALSE" if "FALSE" in labels else "UNKNOWN" if "UNKNOWN" in labels else "TRUE"
    )
