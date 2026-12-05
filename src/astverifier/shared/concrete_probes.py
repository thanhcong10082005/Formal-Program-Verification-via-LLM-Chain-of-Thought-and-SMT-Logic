"""Bounded concrete probes for checking claims at Python statement anchors."""

from __future__ import annotations

import ast
import json
import operator
from collections import defaultdict

from .anchors import assign_ids
from .schemas import PRE_STATE_PREFIX

LOOP_BUDGET = 2_000
REPLAY_LOOP_BUDGET = 200_000
MAX_BITS = 4_096


class UnsupportedClaimError(Exception):
    """The claim uses a construct the safe evaluator does not allow."""


class EvalError(Exception):
    """The claim could not be evaluated in a concrete state."""


class _Budget(BaseException):
    """The concrete run exceeded its deterministic budget."""


class _Done(BaseException):
    """Every probe has its answer; stop the run early."""


_BIN = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
}
_CMP = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
    ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
}
_CALLS = {"abs": abs, "min": min, "max": max}


def compile_claim(text: str):
    """Compile a claim into ``f(env) -> value`` using a whitelist of AST nodes.

    No ``eval``/``exec`` is ever applied to model-written text.
    """
    try:
        tree = ast.parse(text, mode="eval")
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise UnsupportedClaimError(f"unparseable: {type(exc).__name__}") from exc
    if len(text) > 2000:
        raise UnsupportedClaimError("claim too long")

    def build(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, bool):
            value = node.value
            return lambda env: value
        if isinstance(node, ast.Name):
            name = node.id

            def read(env):
                if name not in env:
                    raise EvalError(f"name {name!r} undefined")
                return env[name]
            return read
        if isinstance(node, ast.UnaryOp):
            inner = build(node.operand)
            op = {ast.Not: operator.not_, ast.USub: operator.neg,
                  ast.UAdd: operator.pos}.get(type(node.op))
            if op:
                return lambda env: op(inner(env))
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            left, right, op = build(node.left), build(node.right), _BIN[type(node.op)]

            def binop(env):
                a, b = left(env), right(env)
                if max(a.bit_length(), b.bit_length()) > MAX_BITS:
                    raise EvalError("integer too large")
                try:
                    return op(a, b)
                except ZeroDivisionError as exc:
                    raise EvalError("division by zero") from exc
            return binop
        if isinstance(node, ast.BoolOp):
            parts = [build(v) for v in node.values]
            is_and = isinstance(node.op, ast.And)

            def boolop(env):
                value = None
                for part in parts:
                    value = part(env)
                    if bool(value) != is_and:
                        break
                return value
            return boolop
        if isinstance(node, ast.Compare) and all(type(o) in _CMP for o in node.ops):
            first = build(node.left)
            rest = [(_CMP[type(o)], build(c))
                    for o, c in zip(node.ops, node.comparators, strict=True)]

            def compare(env):
                left = first(env)
                for op, getter in rest:
                    right = getter(env)
                    if not op(left, right):
                        return False
                    left = right
                return True
            return compare
        if isinstance(node, ast.IfExp):
            test, body, other = build(node.test), build(node.body), build(node.orelse)
            return lambda env: body(env) if test(env) else other(env)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in _CALLS and not node.keywords):
            func, args = _CALLS[node.func.id], [build(a) for a in node.args]

            def call(env):
                try:
                    return func(*[a(env) for a in args])
                except TypeError as exc:
                    raise EvalError(str(exc)) from exc
            return call
        raise UnsupportedClaimError(f"construct {type(node).__name__} not whitelisted")

    return build(tree.body)


# --- Concrete execution with probes ----------------------------------------


class Probe:
    """One claim observed at one program point."""

    def __init__(self, key: str, node_id: str, text: str, mode: str = "pre",
                 capture_pre: bool = False, snapshot_node_id: str | None = None):
        self.key, self.node_id, self.text, self.mode = key, node_id, text, mode
        self.capture_pre = capture_pre
        self.snapshot_node_id = snapshot_node_id
        try:
            self.fn, self.unsupported = compile_claim(text), None
        except UnsupportedClaimError as exc:
            self.fn, self.unsupported = None, str(exc)


def _call(name: str, *args: ast.expr) -> ast.Call:
    return ast.Call(func=ast.Name(id=name, ctx=ast.Load()), args=list(args), keywords=[])


def instrument(source: str, probes: list[Probe]):
    """Compile ``source`` with a hook at every probed node.

    ``pre`` means immediately before the statement runs; at a ``while`` header
    the hook is part of the loop test, so it fires at entry and before every
    condition test (the semantics the claim prompt declares). ``post`` means
    immediately after a simple statement.
    """
    tree = ast.parse(source)
    ids = {node: nid.as_string() for node, nid in assign_ids(tree).items()}
    wanted: dict[str, list[Probe]] = defaultdict(list)
    for probe in probes:
        wanted[probe.node_id].append(probe)
    snapshots: dict[str, list[Probe]] = defaultdict(list)
    for probe in probes:
        if probe.capture_pre and probe.snapshot_node_id:
            snapshots[probe.snapshot_node_id].append(probe)
    placed: set[str] = set()

    def hook(probe: Probe) -> ast.Call:
        placed.add(probe.key)
        return _call("__audit_hook__", ast.Constant(probe.key), _call("locals"))

    def block(statements: list[ast.stmt]) -> list[ast.stmt]:
        out: list[ast.stmt] = []
        for stmt in statements:
            here = wanted.get(ids.get(stmt, ""), [])
            pre = [p for p in here if p.mode == "pre"]
            post = [p for p in here if p.mode == "post"]
            for field in ("body", "orelse"):
                if getattr(stmt, field, None) and not isinstance(stmt, ast.IfExp):
                    setattr(stmt, field, block(getattr(stmt, field)))
            if isinstance(stmt, (ast.While, ast.For)):
                stmt.body.insert(0, ast.Expr(_call("__audit_tick__", _call("locals"))))
            if isinstance(stmt, ast.While) and pre:
                stmt.test = ast.BoolOp(
                    op=ast.And(), values=[*[hook(p) for p in pre], stmt.test])
            else:
                out.extend(ast.Expr(hook(p)) for p in pre)
            snapshot_probes = (
                [p for p in post if p.capture_pre and not p.snapshot_node_id]
                + snapshots.get(ids.get(stmt, ""), [])
            )
            out.extend(
                ast.Expr(_call("__audit_snapshot__", ast.Constant(p.key), _call("locals")))
                for p in snapshot_probes
            )
            out.append(stmt)
            out.extend(ast.Expr(hook(p)) for p in post)
        return out

    function = next(s for s in tree.body if isinstance(s, ast.FunctionDef))
    tree.body = block(tree.body)
    ast.fix_missing_locations(tree)
    code = compile(tree, "<audited>", "exec")
    params = [a.arg for a in function.args.args]
    return code, function.name, params, placed


class Runner:
    """Run one trusted dataset program and record what each probe saw."""

    def __init__(self, source: str, probes: list[Probe]):
        self.probes = {p.key: p for p in probes}
        code, name, self.params, self.placed = instrument(source, probes)
        self.namespace = {
            "__builtins__": {"AssertionError": AssertionError, "abs": abs, "min": min,
                             "max": max, "range": range, "len": len, "locals": locals},
            "__audit_hook__": self._hook,
            "__audit_tick__": self._tick,
            "__audit_snapshot__": self._snapshot,
        }
        exec(code, self.namespace)  # trusted dataset source, not model text
        self.function = self.namespace[name]

    def _hook(self, key, env):
        record = self.run_record[key]
        record["visits"] += 1
        probe = self.probes[key]
        if probe.capture_pre:
            env = {**env, **{PRE_STATE_PREFIX + name: value for name, value in self.pre_snapshots.get(key, {}).items()}}
        if probe.fn is None or record["violation"] is not None:
            return True
        try:
            holds = bool(probe.fn(env))
        except EvalError as exc:
            record["error"] = str(exc)
            return True
        if holds:
            record["held"] += 1
        else:
            record["violation"] = record["visits"]
            record["state"] = {k: v for k, v in env.items() if type(v) in (int, bool)}
            if all(r["violation"] is not None for r in self.run_record.values()):
                raise _Done
        return True

    def _snapshot(self, key, env):
        self.pre_snapshots[key] = dict(env)

    def _tick(self, env):
        self.iterations += 1
        if self.iterations > self.budget or any(
            type(v) is int and v.bit_length() > MAX_BITS for v in env.values()
        ):
            raise _Budget

    def run(self, inputs: dict[str, int], keys, budget: int):
        """Return ``(per-probe records, how the run ended)``."""
        self.run_record = defaultdict(
            lambda: {"visits": 0, "held": 0, "violation": None, "error": None,
                     "state": None})
        for key in keys:
            self.run_record[key]
        self.iterations, self.budget = 0, budget
        self.pre_snapshots = {}
        try:
            self.function(**inputs)
            end = "returned"
        except _Done:
            end = "stopped_after_violation"
        except _Budget:
            end = "budget_exceeded"
        except AssertionError:
            end = "assertion_error"
        except Exception as exc:  # noqa: BLE001 - reported, never hidden
            end = f"runtime_error:{type(exc).__name__}"
        return self.run_record, end


def replay_claim(source: str, node_id: str, text: str, model: dict | None) -> dict:
    """Replay one logged counterexample at the claim's exact anchor node."""
    probe = Probe("c", node_id, text)
    result = {"outcome": "not_replayable", "reason": "", "inputs": "",
              "filled_params": "", "violation_visit": "", "visits": "", "run_end": ""}
    if model is None:
        result["reason"] = "no counterexample model logged"
        return result
    if probe.unsupported:
        result["reason"] = probe.unsupported
        return result
    runner = Runner(source, [probe])
    if "c" not in runner.placed:
        result["reason"] = "anchor node not found"
        return result
    missing = [p for p in runner.params if p not in model]
    inputs = {p: int(model.get(p, 0)) for p in runner.params}
    records, end = runner.run(inputs, ["c"], REPLAY_LOOP_BUDGET)
    record = records["c"]
    result.update(inputs=json.dumps(inputs), filled_params=" ".join(missing),
                  visits=record["visits"], run_end=end)
    if record["violation"] is not None:
        result.update(outcome="confirmed", violation_visit=record["violation"])
    elif end == "budget_exceeded":
        result["reason"] = "step budget exhausted before any violation"
    elif record["error"]:
        result["reason"] = "claim evaluation error: " + record["error"]
    elif end.startswith("runtime_error"):
        result["reason"] = end
    else:
        result["outcome"] = "not_reproduced"
        result["reason"] = (
            "claim held at every visit of the anchor" if record["visits"]
            else "anchor not reached"
            + (" (an earlier assert failed)" if end == "assertion_error" else ""))
    return result
