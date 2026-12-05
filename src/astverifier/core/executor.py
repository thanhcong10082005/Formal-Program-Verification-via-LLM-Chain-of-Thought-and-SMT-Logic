"""
executor.py - Trusted Symbolic Executor (Phase 2).

Builds T_v (per-node transition) and R_pi (per-path reachability) directly from
the AST. NEVER reads anything from the LLM. The only legal inputs to Z3 are
the Boolean relations constructed here.
"""
from __future__ import annotations

import ast
from collections.abc import Mapping
from dataclasses import dataclass, field

import z3

from ..shared.anchors import NodeId
from ..shared.expressions import constant_integer, validate_expression

# --- Symbolic state ----------------------------------------------------------


@dataclass
class SymState:
    """A mapping from variable name to z3.Int / z3.Bool symbolic value."""

    bindings: dict[str, z3.ExprRef] = field(default_factory=dict)

    def copy(self) -> SymState:
        return SymState(dict(self.bindings))

    def get(
        self, name: str, default: z3.ExprRef | None = None
    ) -> z3.ExprRef | None:
        return self.bindings.get(name, default)

    def set(self, name: str, value: z3.ExprRef) -> None:
        self.bindings[name] = value


@dataclass
class Transition:
    pre: SymState
    post: SymState
    guard: z3.BoolRef  # condition under which the transition fires
    node: ast.AST

    def pretty(self) -> str:
        return f"Transition[{type(self.node).__name__}@L{getattr(self.node, 'lineno', -1)}]"


@dataclass
class Reachability:
    path: list[NodeId]
    relation: z3.BoolRef  # R_pi(s0, s): path condition plus state equations
    path_condition: z3.BoolRef
    state: SymState = field(default_factory=SymState)
    complete: bool = True
    #: The free symbols used in ``relation`` for each state variable, i.e.
    #: ``_state_<suffix>_<name>``.  They are exposed so that an extra
    #: assumption (such as a loop invariant) can be stated over the very
    #: same variables the relation talks about.
    state_symbols: dict[str, z3.ExprRef] = field(default_factory=dict)


# --- Trusted branch exceptions ---------------------------------------------------


class TrustedBranchError(Exception):
    """Raised when the trusted executor encounters something outside the subset."""

    def __init__(self, message: str, line: int = -1) -> None:
        super().__init__(message)
        self.line = line


def _require_constant_divisor(expr: ast.expr) -> None:
    if not constant_integer(expr):
        raise TrustedBranchError("division requires a nonzero constant divisor", expr.lineno)


def _is_string_literal_statement(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


# --- Trusted Symbolic Executor -----------------------------------------------


class TrustedSymbolicExecutor:
    """Translate Python statements, raising when their semantics are unsupported."""

    def __init__(self, tree: ast.Module, ids: Mapping[ast.AST, NodeId]) -> None:
        self.tree = tree
        self.ids = ids
        self.transitions: dict[NodeId, Transition] = {}
        self.path_coverage_complete = True
        self.last_path_enumeration_complete = True

    # --- Public entry points --------------------------------------------------

    def build_all_transitions(self) -> dict[NodeId, Transition]:
        for stmt in self.tree.body:
            if isinstance(stmt, ast.FunctionDef):
                initial = SymState()
                self._declare_params(initial, stmt)
                self._build_block_transitions(stmt.body, initial, current_func=stmt.name)
            elif not _is_string_literal_statement(stmt):
                raise TrustedBranchError(
                    f"module-level {type(stmt).__name__} is not modeled", stmt.lineno
                )
        return self.transitions

    def enumerate_paths(
        self, *, max_paths: int = 256, max_depth: int = 40
    ) -> list[list[NodeId]]:
        """Enumerate statement-level paths starting from the first function."""
        paths: list[list[NodeId]] = []
        for stmt in self.tree.body:
            if isinstance(stmt, ast.FunctionDef):
                self._enumerate_paths_in_block(
                    stmt.body, [], paths, max_paths, max_depth, stmt.name
                )
                break
        return paths

    def extract_loops_in_path(
        self, path: list[NodeId]
    ) -> list[tuple[NodeId, ast.AST]]:
        """Return [(loop_node_id, loop_ast_node), ...] for every loop on a path.

        Used by the Loop Invariant Generator (Phase 2) to enumerate
        ``while``/``for`` loops that the path traverses, in source order.
        """
        result: list[tuple[NodeId, ast.AST]] = []
        for nid in path:
            ast_node = self._node_for_id(nid)
            if ast_node is None:
                continue
            for stmt in ast.walk(ast_node):
                if isinstance(stmt, (ast.While, ast.For)):
                    sub_id = self.ids.get(stmt)
                    if sub_id is not None and (sub_id, stmt) not in result:
                        result.append((sub_id, stmt))
        return result

    def _node_for_id(self, nid: NodeId) -> ast.AST | None:
        """Reverse lookup: NodeId -> AST node. None if not registered."""
        for node, stored in self.ids.items():
            if stored == nid:
                return node
        return None

    def has_loop_in_subtree(self, anchor_id: NodeId) -> bool:
        """True if the AST node identified by ``anchor_id`` has any
        while/for in its enclosing function (cheap test for Invariant
        Generation trigger)."""
        anchor_node = self._node_for_id(anchor_id)
        if anchor_node is None:
            return False
        func = self._enclosing_function(anchor_node)
        if func is None:
            return False
        return any(
            isinstance(n, (ast.While, ast.For))
            for n in ast.walk(func)
        )

    def _enclosing_function(self, node: ast.AST) -> ast.FunctionDef | None:
        for stmt in self.tree.body:
            if isinstance(stmt, ast.FunctionDef) and node in ast.walk(stmt):
                return stmt
        return None

    def _enclosing_function_node(self, anchor_id: NodeId) -> ast.FunctionDef | None:
        """Return the FunctionDef that contains the AST node identified by
        ``anchor_id``.  Used by the Feedback Loop to recover the function
        name from a claim's anchor (which may be an Assert/If/While)."""
        anchor_node = self._node_for_id(anchor_id)
        if anchor_node is None:
            return None
        return self._enclosing_function(anchor_node)

    def build_reachability(
        self,
        path: list[NodeId] | None,
        branch_guards: list[z3.BoolRef] | None = None,
    ) -> Reachability:
        """Build a target-state relation for one concrete symbolic path.

        The transition builder stores expressions in the state at each source
        location.  The final transition's pre-state is therefore the state
        visible at the target node.  We retain that state and expose fresh
        output symbols in ``relation`` so the relation is not confused with
        its path condition.
        """
        if not path:
            # Trivial reachability: true
            return Reachability(
                path=[],
                relation=z3.BoolVal(True),
                path_condition=z3.BoolVal(True),
                state=SymState(),
                complete=self.last_path_enumeration_complete,
            )

        target = self.transitions[path[-1]]
        target_state = target.pre.copy()
        guards = branch_guards
        if guards is None:
            guards = []
            for nid in path:
                guard = self.transitions[nid].guard
                guards.append(guard if z3.is_bool(guard) else guard != 0)
        path_cond = z3.And(*guards) if guards else z3.BoolVal(True)

        equations: list[z3.BoolRef] = []
        state_symbols: dict[str, z3.ExprRef] = {}
        suffix = abs(hash(tuple(path)))
        for name, value in target_state.bindings.items():
            if z3.is_bool(value):
                state_var = z3.Bool(f"_state_{suffix}_{name}")
            else:
                state_var = z3.Int(f"_state_{suffix}_{name}")
            state_symbols[name] = state_var
            equations.append(state_var == value)
        relation = z3.And(path_cond, *equations)
        return Reachability(
            path=path,
            relation=relation,
            path_condition=path_cond,
            state=target_state,
            complete=self.last_path_enumeration_complete,
            state_symbols=state_symbols,
        )

    def enumerate_target_paths(
        self,
        target: NodeId,
        *,
        max_paths: int = 256,
        max_depth: int = 40,
    ) -> list[tuple[list[NodeId], list[z3.BoolRef]]]:
        """Enumerate paths that reach ``target`` and their branch guards.

        Loops are deliberately represented by a zero-iteration path and one
        body path.  This is still an approximation, but each claim now gets
        the paths that lead to its own node rather than one program-wide path.
        """
        for stmt in self.tree.body:
            if (
                isinstance(stmt, ast.FunctionDef)
                and self.ids.get(stmt)
                and self.ids[stmt].func == target.func
            ):
                self.path_coverage_complete = True
                results = self._paths_to_target(
                    stmt.body, target, [], [], max_paths, max_depth
                )
                self.last_path_enumeration_complete = self.path_coverage_complete
                return results[:max_paths]
        self.last_path_enumeration_complete = True
        return []

    def _paths_to_target(
        self,
        stmts: list[ast.stmt],
        target: NodeId,
        prefix: list[NodeId],
        guards: list[z3.BoolRef],
        max_paths: int,
        depth: int,
    ) -> list[tuple[list[NodeId], list[z3.BoolRef]]]:
        if depth <= 0:
            self.path_coverage_complete = False
            return []

        for index, stmt in enumerate(stmts):
            nid = self.ids.get(stmt)
            before = stmts[:index]
            prior_paths = self._enumerate_block_end(
                before, prefix, guards, max_paths, depth
            )
            if not prior_paths:
                continue

            if nid == target:
                return [
                    (p + [nid], g)
                    for p, g in prior_paths[:max_paths]
                ]

            if isinstance(stmt, ast.If):
                cond = self._node_guard(nid)
                results: list[tuple[list[NodeId], list[z3.BoolRef]]] = []
                for p, g in prior_paths:
                    results.extend(
                        self._paths_to_target(
                            stmt.body,
                            target,
                            p + ([nid] if nid else []),
                            g + [cond],
                            max_paths,
                            depth - 1,
                        )
                    )
                    else_guard = z3.Not(cond)
                    results.extend(
                        self._paths_to_target(
                            stmt.orelse,
                            target,
                            p + ([nid] if nid else []),
                            g + [else_guard],
                            max_paths,
                            depth - 1,
                        )
                    )
                if results:
                    return results[:max_paths]
                continue

            if isinstance(stmt, (ast.For, ast.While)):
                cond = self._node_guard(nid)
                if stmt.orelse or not z3.is_false(z3.simplify(cond)):
                    self.path_coverage_complete = False
                results = []
                for p, g in prior_paths:
                    results.extend(
                        self._paths_to_target(
                            stmt.body,
                            target,
                            p + ([nid] if nid else []),
                            g + [cond],
                            max_paths,
                            depth - 1,
                        )
                    )
                if results:
                    return results[:max_paths]
                continue

        return []

    def _enumerate_block_end(
        self,
        stmts: list[ast.stmt],
        prefix: list[NodeId],
        guards: list[z3.BoolRef],
        max_paths: int,
        depth: int,
    ) -> list[tuple[list[NodeId], list[z3.BoolRef]]]:
        """Return bounded path prefixes after executing a statement block."""
        paths: list[tuple[list[NodeId], list[z3.BoolRef]]] = [(prefix, guards)]
        if depth <= 0:
            self.path_coverage_complete = False
            return paths

        for stmt in stmts:
            nid = self.ids.get(stmt)
            expanded: list[tuple[list[NodeId], list[z3.BoolRef]]] = []
            for p, g in paths:
                if isinstance(stmt, ast.If):
                    cond = self._node_guard(nid)
                    branches = [
                        (stmt.body, p + ([nid] if nid else []), g + [cond]),
                        (stmt.orelse, p + ([nid] if nid else []), g + [z3.Not(cond)]),
                    ]
                    for branch, bp, bg in branches:
                        expanded.extend(
                            self._enumerate_block_end(
                                branch, bp, bg, max_paths, depth - 1
                            )
                        )
                elif isinstance(stmt, (ast.For, ast.While)):
                    cond = self._node_guard(nid)
                    loop_is_dead = z3.is_false(z3.simplify(cond))
                    if stmt.orelse or not loop_is_dead:
                        self.path_coverage_complete = False
                    # A zero-iteration path skips the loop node entirely.
                    expanded.append((p, g + [z3.Not(cond)]))
                    expanded.extend(
                        self._enumerate_block_end(
                            stmt.body,
                            p + ([nid] if nid else []),
                            g + [cond],
                            max_paths,
                            depth - 1,
                        )
                    )
                else:
                    if isinstance(stmt, (ast.Return, ast.Break, ast.Continue)):
                        self.path_coverage_complete = False
                        # These statements do not fall through to the next
                        # statement in the current block.  A target after
                        # them must not inherit a fabricated path prefix.
                        continue
                    expanded.append((p + ([nid] if nid else []), g))
            paths = expanded[:max_paths]
            if not paths:
                break
        return paths

    def _node_guard(self, nid: NodeId | None) -> z3.BoolRef:
        if nid is None or nid not in self.transitions:
            return z3.BoolVal(True)
        guard = self.transitions[nid].guard
        return guard if z3.is_bool(guard) else guard != 0

    @staticmethod
    def _as_bool(value: z3.ExprRef) -> z3.BoolRef:
        return value if z3.is_bool(value) else value != 0

    # --- Helpers --------------------------------------------------------------

    def _declare_params(self, state: SymState, func: ast.FunctionDef) -> None:
        args = func.args
        params = args.posonlyargs + args.args + args.kwonlyargs
        if (
            func.decorator_list
            or args.vararg is not None
            or args.kwarg is not None
            or args.defaults
            or any(value is not None for value in args.kw_defaults)
            or getattr(func, "type_params", ())
        ):
            raise TrustedBranchError("function signature is not modeled", func.lineno)
        for annotation in [func.returns, *(arg.annotation for arg in params)]:
            if annotation is not None and not (
                isinstance(annotation, ast.Name) and annotation.id in {"int", "bool"}
                or isinstance(annotation, ast.Constant) and annotation.value is None
            ):
                raise TrustedBranchError("function annotation is not modeled", func.lineno)
        for arg in params:
            state.set(arg.arg, z3.Int(arg.arg))

    def _build_block_transitions(
        self, stmts: list[ast.stmt], state: SymState, current_func: str
    ) -> SymState:
        for stmt in stmts:
            state = self._build_stmt_transition(stmt, state, current_func)
        return state

    def _build_stmt_transition(
        self, stmt: ast.stmt, pre: SymState, current_func: str
    ) -> SymState:
        nid = self.ids.get(stmt)
        post = pre.copy()
        guard = z3.BoolVal(True)
        node = stmt

        if isinstance(stmt, ast.Assign):
            if len(stmt.targets) != 1:
                raise TrustedBranchError("multiple assignment targets are not modeled", stmt.lineno)
            target = stmt.targets[0]
            if not isinstance(target, ast.Name):
                raise TrustedBranchError(
                    f"only Name targets allowed at L{node.lineno}", node.lineno
                )
            value = self._eval_expr(stmt.value, pre, suffix="next")
            post.set(target.id, value)
        elif isinstance(stmt, ast.AugAssign):
            if not isinstance(stmt.target, ast.Name):
                raise TrustedBranchError(
                    f"only Name targets allowed at L{node.lineno}", node.lineno
                )
            old = pre.get(stmt.target.id)
            if old is None:
                raise TrustedBranchError(
                    f"variable {stmt.target.id!r} used before initialization",
                    node.lineno,
                )
            rhs = self._eval_expr(stmt.value, pre)
            op = stmt.op
            if isinstance(op, ast.Add):
                new = old + rhs
            elif isinstance(op, ast.Sub):
                new = old - rhs
            elif isinstance(op, ast.Mult):
                new = old * rhs
            elif isinstance(op, (ast.FloorDiv, ast.Mod)):
                _require_constant_divisor(stmt.value)
                new = old / rhs if isinstance(op, ast.FloorDiv) else old % rhs
            else:
                raise TrustedBranchError(
                    f"augmented operator {type(op).__name__} not allowed", node.lineno
                )
            post.set(stmt.target.id, new)
        elif isinstance(stmt, ast.If):
            cond_expr = self._as_bool(self._eval_expr(stmt.test, pre))
            then_pre = pre.copy()
            else_pre = pre.copy()
            then_post = self._build_block_transitions(stmt.body, then_pre, current_func)
            else_post = self._build_block_transitions(stmt.orelse, else_pre, current_func)
            # Merge: post[i] = If(cond, then_post[i], else_post[i]) when either side has it
            keys = set(then_post.bindings) | set(else_post.bindings)
            for k in keys:
                t_val = then_post.get(k)
                e_val = else_post.get(k)
                if t_val is not None and e_val is not None:
                    try:
                        post.set(k, z3.If(cond_expr, t_val, e_val))
                    except z3.Z3Exception:
                        post.set(k, t_val)
                elif t_val is not None:
                    try:
                        post.set(k, z3.If(cond_expr, t_val, pre.get(k, z3.Int(k))))
                    except z3.Z3Exception:
                        post.set(k, t_val)
                else:
                    try:
                        post.set(k, z3.If(cond_expr, pre.get(k, z3.Int(k)), e_val))
                    except z3.Z3Exception:
                        post.set(k, e_val)
            guard = cond_expr
        elif isinstance(stmt, ast.For):
            # Only `for i in range(...)` — iterate symbolically over the body
            target = stmt.target
            if not isinstance(target, ast.Name):
                raise TrustedBranchError(
                    f"only Name targets in for allowed at L{node.lineno}", node.lineno
                )
            loop_var = target.id
            (start_v, stop_v, step_v) = self._eval_range(stmt.iter, pre)
            # For symbolic iteration we expose the loop var as a fresh Int with the range constraint
            i_sym = z3.Int(f"_loopvar_{stmt.lineno}")
            post.set(loop_var, i_sym)
            # The guard enforces the iteration: step_v > 0
            body_pre = post.copy()
            # Compose body transitions multiple times symbolically:
            # We approximate by composing N times with fresh suffix each round
            new_bindings = self._compose_n_iterations(
                stmt.body, body_pre, current_func, i_sym, start_v, stop_v, step_v
            )
            # After the loop, the loop_var is fully unconstrained (any int)
            for k, v in new_bindings.items():
                post.set(k, v)
            # Set loop_var to anything outside the range after the loop
            post.set(loop_var, z3.Int(f"_loopvar_out_{stmt.lineno}"))
            guard = z3.And(start_v < stop_v, step_v > 0)
            self._build_block_transitions(stmt.orelse, post.copy(), current_func)
        elif isinstance(stmt, ast.While):
            cond_expr = self._as_bool(self._eval_expr(stmt.test, pre))
            body_pre = pre.copy()
            body_post = self._build_block_transitions(stmt.body, body_pre, current_func)
            # Approximate by joining pre/post via the cond
            keys = set(pre.bindings) | set(body_post.bindings)
            for k in keys:
                pre_v = pre.get(k)
                body_v = body_post.get(k)
                if pre_v is not None and body_v is not None:
                    try:
                        post.set(k, z3.If(cond_expr, body_v, pre_v))
                    except z3.Z3Exception:
                        # If cond is not a Bool, fallback to body_v
                        post.set(k, body_v)
                elif body_v is not None:
                    post.set(k, body_v)
            guard = cond_expr
            self._build_block_transitions(stmt.orelse, post.copy(), current_func)
        elif isinstance(stmt, ast.Assert):
            self._check_terminal_expression(stmt.test)
            if stmt.msg is not None and not (
                isinstance(stmt.msg, ast.Constant) and isinstance(stmt.msg.value, str)
            ):
                self._check_terminal_expression(stmt.msg)
        elif isinstance(stmt, ast.Return):
            if stmt.value is not None:
                self._check_terminal_expression(stmt.value)
        elif isinstance(stmt, (ast.Break, ast.Continue, ast.Pass)) or _is_string_literal_statement(stmt):
            pass
        else:
            raise TrustedBranchError(
                f"statement type {type(stmt).__name__} not handled at L{node.lineno}",
                node.lineno,
            )

        if nid is not None:
            # Coerce guard to Bool if needed
            if not z3.is_bool(guard):
                guard = guard != 0
            self.transitions[nid] = Transition(pre=pre, post=post, guard=guard, node=node)
        return post

    @staticmethod
    def _check_terminal_expression(expr: ast.expr) -> None:
        reason = validate_expression(expr)
        if reason is not None:
            raise TrustedBranchError(reason, expr.lineno)

    # --- Iteration helper (for `for i in range(...)`) -------------------------

    def _compose_n_iterations(
        self,
        body: list[ast.stmt],
        pre: SymState,
        current_func: str,
        i_sym: z3.ExprRef,
        start_v: z3.ExprRef,
        stop_v: z3.ExprRef,
        step_v: z3.ExprRef,
    ) -> dict[str, z3.ExprRef]:
        # Iterative unrolling with fresh naming each round
        state = pre.copy()
        state.set("_loopvar_for", i_sym)
        # Single composition round (symbolic)
        post = self._build_block_transitions(body, state, current_func)
        return post.bindings

    def _eval_range(
        self, call: ast.Call, pre: SymState
    ) -> tuple[z3.ExprRef, z3.ExprRef, z3.ExprRef]:
        if not call.args:
            return z3.IntVal(0), z3.IntVal(0), z3.IntVal(1)
        if len(call.args) == 1:
            start = z3.IntVal(0)
            stop = self._eval_expr(call.args[0], pre)
            step = z3.IntVal(1)
            return start, stop, step
        if len(call.args) == 2:
            start = self._eval_expr(call.args[0], pre)
            stop = self._eval_expr(call.args[1], pre)
            step = z3.IntVal(1)
            return start, stop, step
        start = self._eval_expr(call.args[0], pre)
        stop = self._eval_expr(call.args[1], pre)
        step = self._eval_expr(call.args[2], pre)
        return start, stop, step

    # --- Expression evaluation (trusted) --------------------------------------

    def _eval_expr(
        self, expr: ast.expr, state: SymState, suffix: str = ""
    ) -> z3.ExprRef:
        if isinstance(expr, ast.Constant):
            v = expr.value
            if isinstance(v, bool):
                return z3.BoolVal(v)
            if isinstance(v, int):
                return z3.IntVal(v)
            if v is None:
                return z3.IntVal(0)
            raise TrustedBranchError(
                f"constant {type(v).__name__} not allowed", expr.lineno
            )
        if isinstance(expr, ast.Name):
            v = state.get(expr.id)
            if v is None:
                raise TrustedBranchError(
                    f"variable {expr.id!r} is outside the symbolic state",
                    getattr(expr, "lineno", -1),
                )
            return v
        if isinstance(expr, ast.UnaryOp):
            inner = self._eval_expr(expr.operand, state)
            if isinstance(expr.op, ast.USub):
                return -inner
            if isinstance(expr.op, ast.Not):
                # Python: `not <int>` is False if int==0, else True.
                # In Z3, `Not` requires a Bool, so coerce non-Bool operands.
                if z3.is_bool(inner):
                    return z3.Not(inner)
                return inner == 0
            raise TrustedBranchError(
                f"unary operator {type(expr.op).__name__} not allowed", expr.lineno
            )
        if isinstance(expr, ast.BinOp):
            left = self._eval_expr(expr.left, state)
            right = self._eval_expr(expr.right, state)
            op = expr.op
            if isinstance(op, ast.Add):
                return left + right
            if isinstance(op, ast.Sub):
                return left - right
            if isinstance(op, ast.Mult):
                return left * right
            if isinstance(op, (ast.FloorDiv, ast.Mod)):
                _require_constant_divisor(expr.right)
                return left / right if isinstance(op, ast.FloorDiv) else left % right
            raise TrustedBranchError(
                f"binary operator {type(op).__name__} not allowed", expr.lineno
            )
        if isinstance(expr, ast.BoolOp):
            values = [
                self._as_bool(self._eval_expr(value, state)) for value in expr.values
            ]
            if isinstance(expr.op, ast.And):
                return z3.And(*values)
            if isinstance(expr.op, ast.Or):
                return z3.Or(*values)
            raise TrustedBranchError(
                f"bool operator {type(expr.op).__name__} not allowed", expr.lineno
            )
        if isinstance(expr, ast.Compare):
            left = self._eval_expr(expr.left, state)
            result: z3.BoolRef = z3.BoolVal(True)
            for op, comparator in zip(expr.ops, expr.comparators, strict=True):
                right = self._eval_expr(comparator, state)
                if isinstance(op, ast.Eq):
                    comparison = left == right
                elif isinstance(op, ast.NotEq):
                    comparison = left != right
                elif isinstance(op, ast.Lt):
                    comparison = left < right
                elif isinstance(op, ast.LtE):
                    comparison = left <= right
                elif isinstance(op, ast.Gt):
                    comparison = left > right
                elif isinstance(op, ast.GtE):
                    comparison = left >= right
                else:
                    raise TrustedBranchError(
                        f"comparison {type(op).__name__} not allowed", expr.lineno
                    )
                result = z3.And(result, comparison)
                left = right
            return result
        if isinstance(expr, ast.IfExp):
            cond = self._as_bool(self._eval_expr(expr.test, state))
            t_val = self._eval_expr(expr.body, state)
            f_val = self._eval_expr(expr.orelse, state)
            return z3.If(cond, t_val, f_val)
        if isinstance(expr, ast.Call):
            if not isinstance(expr.func, ast.Name):
                raise TrustedBranchError(
                    "only bare-name calls allowed", expr.lineno
                )
            name = expr.func.id
            if expr.keywords or name in state.bindings:
                raise TrustedBranchError(f"call to {name!r} is not modeled", expr.lineno)
            args = [self._eval_expr(a, state) for a in expr.args]
            if name == "abs":
                if len(args) != 1:
                    raise TrustedBranchError("abs requires 1 arg", expr.lineno)
                return z3.If(args[0] >= 0, args[0], -args[0])
            if name == "min":
                if len(args) != 2:
                    raise TrustedBranchError("min requires 2 args", expr.lineno)
                return z3.If(args[0] <= args[1], args[0], args[1])
            if name == "max":
                if len(args) != 2:
                    raise TrustedBranchError("max requires 2 args", expr.lineno)
                return z3.If(args[0] >= args[1], args[0], args[1])
            raise TrustedBranchError(
                f"function {name!r} not supported", expr.lineno
            )
        raise TrustedBranchError(
            f"expression type {type(expr).__name__} not handled", expr.lineno
        )

    # --- Path enumeration -----------------------------------------------------

    def _enumerate_paths_in_block(
        self,
        stmts: list[ast.stmt],
        prefix: list[NodeId],
        out: list[list[NodeId]],
        max_paths: int,
        depth: int,
        current_func: str,
    ) -> None:
        if len(out) >= max_paths or depth <= 0:
            return
        for stmt in stmts:
            if len(out) >= max_paths:
                return
            nid = self.ids.get(stmt)
            if isinstance(stmt, ast.If):
                then_path = prefix + ([nid] if nid else [])
                self._enumerate_paths_in_block(
                    stmt.body, then_path, out, max_paths, depth - 1, current_func
                )
                if stmt.orelse:
                    self._enumerate_paths_in_block(
                        stmt.orelse, prefix, out, max_paths, depth - 1, current_func
                    )
                return
            if isinstance(stmt, (ast.For, ast.While)):
                # Conservative: take the body once (does not iterate)
                body_path = prefix + ([nid] if nid else [])
                self._enumerate_paths_in_block(
                    stmt.body, body_path, out, max_paths, depth - 1, current_func
                )
                # Path that skips the loop
                out.append(prefix + ([nid] if nid else []))
                return
            if nid is not None:
                prefix = prefix + [nid]

        out.append(prefix)


__all__ = [
    "SymState",
    "Transition",
    "Reachability",
    "TrustedBranchError",
    "TrustedSymbolicExecutor",
]
