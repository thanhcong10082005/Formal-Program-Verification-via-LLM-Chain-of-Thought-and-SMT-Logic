"""Validation for claim expressions and literal arithmetic used by the solver."""

from __future__ import annotations

import ast

ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.FloorDiv, ast.Mod)
ALLOWED_UNARYOPS = (ast.USub, ast.Not)
ALLOWED_COMPARATORS = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)
ALLOWED_BOOLOPS = (ast.And, ast.Or)
ALLOWED_EXPR_TYPES = (
    ast.Name,
    ast.Constant,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.IfExp,
    ast.Call,
)

ALLOWED_BUILTINS = {"abs", "min", "max", "range", "len"}



class _ExpressionVisitor(ast.NodeVisitor):
    def _reject(self, reason: str, node: ast.AST) -> None:
        raise _ExpressionRejectedError(reason)

    def _ok(self, node: ast.AST) -> None:
        self.generic_visit(node)

    def visit(self, node: ast.AST):
        if isinstance(node, ast.expr) and not isinstance(node, ALLOWED_EXPR_TYPES):
            self._reject(f"expression type {type(node).__name__} not supported", node)
        return super().visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if not isinstance(node.value, (int, bool, type(None))):
            self._reject(
                f"constant of type {type(node.value).__name__} not allowed (strings/lists/dicts violate QF-LIA)",
                node,
            )

    def visit_BinOp(self, node: ast.BinOp) -> None:
        if not isinstance(node.op, ALLOWED_BINOPS):
            self._reject(
                f"binary operator {type(node.op).__name__} not allowed", node
            )
        if isinstance(node.op, ast.Mult):
            if not (constant_integer(node.left) is not None or constant_integer(node.right) is not None):
                self._reject(
                    "nonlinear multiplication is not part of the QF-LIA subset",
                    node,
                )
        elif isinstance(node.op, (ast.FloorDiv, ast.Mod)):
            divisor = constant_integer(node.right)
            if divisor is None or divisor == 0:
                self._reject(
                    "floor division and modulo require a nonzero constant divisor",
                    node,
                )
        self._ok(node)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> None:
        if not isinstance(node.op, ALLOWED_UNARYOPS):
            self._reject(
                f"unary operator {type(node.op).__name__} not allowed", node
            )
        self._ok(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        if not isinstance(node.op, ALLOWED_BOOLOPS):
            self._reject(
                f"boolean operator {type(node.op).__name__} not allowed", node
            )
        self._ok(node)

    def visit_Compare(self, node: ast.Compare) -> None:
        for op in node.ops:
            if not isinstance(op, ALLOWED_COMPARATORS):
                self._reject(
                    f"comparison operator {type(op).__name__} not allowed", node
                )
        self._ok(node)

    def visit_Call(self, node: ast.Call) -> None:
        # Only allow calls to bare names in ALLOWED_BUILTINS.
        if not isinstance(node.func, ast.Name):
            self._reject("only bare-name function calls allowed (no methods)", node)
        if node.func.id not in ALLOWED_BUILTINS:
            self._reject(
                f"function {node.func.id!r} not in builtin whitelist {sorted(ALLOWED_BUILTINS)}",
                node,
            )
        if node.keywords:
            self._reject("keyword arguments not allowed", node)
        self._ok(node)

    def visit_IfExp(self, node: ast.IfExp) -> None:
        self._ok(node)  # ternary expression: a if c else b


class _ExpressionRejectedError(Exception):
    """An unsupported part of a claim expression."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def constant_integer(node: ast.AST) -> int | None:
    """Evaluate the small constant subset needed for linearity checks."""
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = constant_integer(node.operand)
        return -value if value is not None else None
    if isinstance(node, ast.BinOp):
        left = constant_integer(node.left)
        right = constant_integer(node.right)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.FloorDiv) and right != 0:
            return left // right
        if isinstance(node.op, ast.Mod) and right != 0:
            return left % right
    return None


def validate_expression(expr: ast.expr) -> str | None:
    """Return why a standalone expression is unsupported, if any."""
    try:
        _ExpressionVisitor().visit(expr)
    except _ExpressionRejectedError as rejection:
        return rejection.reason
    return None
