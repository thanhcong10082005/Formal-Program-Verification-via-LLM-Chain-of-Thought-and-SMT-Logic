"""Small typed claim IR compiled locally to trusted Python expression ASTs.

    leaves: integer, boolean, or a declared variable name
    nodes: [operator, operand, ...]

The model supplies neither Python syntax nor SMT-LIB. This compiler validates
sorts/arity and lowers implication and multi-argument extrema deterministically.
"""

from __future__ import annotations

import ast
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from ..shared.schemas import PRE_STATE_PREFIX, ClaimKind, ClaimPhase
from .binding import (
    _definite_after_statement,
    _enclosing_function,
    _names_initialized_before,
    _parent_map,
    supports_post,
)


class Sort(StrEnum):
    INT = "int"
    BOOL = "bool"


class IRClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ClaimKind
    line: StrictInt = Field(gt=0)
    phase: ClaimPhase
    predicate: Any


def compile_ir(
    value: Any, symbols: dict[str, Sort], *, allow_pre_snapshot: bool = False
) -> str:
    """Reject ill-typed trees before creating an expression for the core solver."""
    budget = 256

    def build(node, depth=0):
        nonlocal budget
        budget -= 1
        if budget < 0 or depth > 32:
            raise ValueError("IR expression exceeds size/depth limit")
        if type(node) is bool:
            return ast.Constant(node), Sort.BOOL
        if type(node) is int:
            if node.bit_length() > 256:
                raise ValueError("Integer literal is too large")
            return ast.Constant(node), Sort.INT
        if isinstance(node, str):
            if node not in symbols:
                raise ValueError(f"Unknown or ambiguously typed variable: {node}")
            return ast.Name(node, ast.Load()), symbols[node]
        if not isinstance(node, list) or not node or not isinstance(node[0], str):
            raise ValueError("Expected literal, declared variable, or [operator, ...]")
        op, operands = node[0], node[1:]
        if op == "pre":
            if (
                not allow_pre_snapshot
                or len(operands) != 1
                or not isinstance(operands[0], str)
                or operands[0] not in symbols
            ):
                raise ValueError(
                    "pre requires one declared variable and a POST program point"
                )
            return ast.Name(PRE_STATE_PREFIX + operands[0], ast.Load()), symbols[
                operands[0]
            ]
        args = [build(arg, depth + 1) for arg in operands]

        def require(sort, arity=None, minimum=None):
            if arity is not None and len(args) != arity:
                raise ValueError(f"{op} requires {arity} operands")
            if minimum is not None and len(args) < minimum:
                raise ValueError(f"{op} requires at least {minimum} operands")
            if any(s != sort for _, s in args):
                raise ValueError(f"{op} requires {sort} operands")

        nodes = [n for n, _ in args]
        arithmetic = {
            "add": ast.Add,
            "sub": ast.Sub,
            "mul": ast.Mult,
            "div": ast.FloorDiv,
            "mod": ast.Mod,
        }
        if op in arithmetic:
            require(Sort.INT, arity=2)
            if op in ("div", "mod") and (
                type(operands[1]) is not int or operands[1] <= 0
            ):
                raise ValueError(
                    "div/mod currently require a positive integer literal divisor"
                )
            return ast.BinOp(nodes[0], arithmetic[op](), nodes[1]), Sort.INT
        if op in ("eq", "ne", "lt", "le", "gt", "ge"):
            if len(args) != 2 or args[0][1] != args[1][1]:
                raise ValueError(f"{op} requires two operands of the same sort")
            if op not in ("eq", "ne"):
                require(Sort.INT, arity=2)
            comparison = {
                "eq": ast.Eq,
                "ne": ast.NotEq,
                "lt": ast.Lt,
                "le": ast.LtE,
                "gt": ast.Gt,
                "ge": ast.GtE,
            }
            return ast.Compare(nodes[0], [comparison[op]()], [nodes[1]]), Sort.BOOL
        if op in ("and", "or"):
            require(Sort.BOOL, minimum=2)
            return ast.BoolOp(ast.And() if op == "and" else ast.Or(), nodes), Sort.BOOL
        if op == "not":
            require(Sort.BOOL, arity=1)
            return ast.UnaryOp(ast.Not(), nodes[0]), Sort.BOOL
        if op == "implies":
            require(Sort.BOOL, arity=2)
            return ast.BoolOp(
                ast.Or(), [ast.UnaryOp(ast.Not(), nodes[0]), nodes[1]]
            ), Sort.BOOL
        if op == "neg":
            require(Sort.INT, arity=1)
            return ast.UnaryOp(ast.USub(), nodes[0]), Sort.INT
        if op == "abs":
            require(Sort.INT, arity=1)
            return ast.Call(ast.Name("abs", ast.Load()), nodes, []), Sort.INT
        if op in ("min", "max"):
            require(Sort.INT, minimum=2)
            result = nodes[0]
            for other in nodes[1:]:
                result = ast.Call(ast.Name(op, ast.Load()), [result, other], [])
            return result, Sort.INT
        raise ValueError(f"Unsupported IR operator: {op}")

    expression, sort = build(value)
    if sort != Sort.BOOL:
        raise ValueError("A claim predicate must have Boolean sort")
    return ast.unparse(ast.fix_missing_locations(expression))


def symbol_sorts(source: str) -> dict[str, Sort]:
    """Infer scalar sorts from trusted source, never from model declarations."""
    tree = ast.parse(source)
    result = {n.arg: Sort.INT for n in ast.walk(tree) if isinstance(n, ast.arg)}
    ambiguous = set()

    def infer(node):
        if isinstance(node, ast.Name):
            return result.get(node.id)
        if isinstance(node, ast.Constant):
            return (
                Sort.BOOL
                if type(node.value) is bool
                else Sort.INT
                if type(node.value) is int
                else None
            )
        if (
            isinstance(node, ast.Compare | ast.BoolOp)
            or isinstance(node, ast.UnaryOp)
            and isinstance(node.op, ast.Not)
        ):
            return Sort.BOOL
        if isinstance(node, ast.UnaryOp):
            return infer(node.operand)
        if isinstance(node, ast.BinOp):
            return (
                Sort.INT if infer(node.left) == infer(node.right) == Sort.INT else None
            )
        if isinstance(node, ast.Call):
            return (
                Sort.INT
                if isinstance(node.func, ast.Name)
                and node.func.id in {"abs", "min", "max"}
                and all(infer(a) == Sort.INT for a in node.args)
                else None
            )
        return None

    assignments = [n for n in ast.walk(tree) if isinstance(n, ast.Assign)]
    for _ in range(len(assignments) + 1):
        before = dict(result)
        for assignment in assignments:
            sort = infer(assignment.value)
            for target in assignment.targets:
                if (
                    not isinstance(target, ast.Name)
                    or sort is None
                    or target.id in ambiguous
                ):
                    continue
                if target.id in result and result[target.id] != sort:
                    ambiguous.add(target.id)
                    result.pop(target.id, None)
                else:
                    result[target.id] = sort
        if before == result:
            break
    return result


def point_catalog(source: str) -> list[dict]:
    """Give extraction/audit exact statements and definite variable availability."""
    tree = ast.parse(source)
    parents = _parent_map(tree)
    shadowed_builtins = {
        n.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
    } | {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}
    points = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.stmt) or isinstance(node, ast.FunctionDef):
            continue
        function = _enclosing_function(node, parents)
        visible = _names_initialized_before(function, node)
        point = {
            "line": node.lineno,
            "statement": ast.unparse(node),
            "PRE": sorted(visible),
        }
        if supports_post(node, shadowed_builtins=shadowed_builtins):
            point["POST"] = sorted(_definite_after_statement(node, visible))
        points.append(point)
    return sorted(points, key=lambda p: p["line"])


def compile_claim(source: str, raw: dict) -> tuple[IRClaim, str]:
    claim = IRClaim.model_validate(raw)
    points = [p for p in point_catalog(source) if p["line"] == claim.line]
    if len(points) != 1 or claim.phase.value not in points[0]:
        raise ValueError("Unsupported or ambiguous program point/phase")
    if claim.kind == ClaimKind.UNREACHABLE and (
        claim.phase != ClaimPhase.PRE or claim.predicate is not False
    ):
        raise ValueError("UNREACHABLE requires PRE and literal false predicate")
    symbols = symbol_sorts(source)
    if any(name.startswith(PRE_STATE_PREFIX) for name in symbols):
        raise ValueError("Source variable collides with reserved snapshot namespace")
    expression = compile_ir(
        claim.predicate, symbols, allow_pre_snapshot=claim.phase == ClaimPhase.POST
    )
    names = {
        n.id
        for n in ast.walk(ast.parse(expression, mode="eval"))
        if isinstance(n, ast.Name) and n.id not in {"abs", "min", "max"}
    }
    snapshots = (
        {
            name
            for name in names
            if name.startswith(PRE_STATE_PREFIX)
            and name[len(PRE_STATE_PREFIX) :] in points[0]["PRE"]
        }
        if claim.phase == ClaimPhase.POST
        else set()
    )
    if not names <= set(points[0][claim.phase.value]) | snapshots:
        raise ValueError(
            f"Variables unavailable at {claim.phase} L{claim.line}: {sorted(names - set(points[0][claim.phase.value]))}"
        )
    return claim, expression
