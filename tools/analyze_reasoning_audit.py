#!/usr/bin/env python3
"""Offline audit of the LLM's step-by-step claims in the PROPOSED_LLM log.

Deterministic, no LLM calls, no network. Reads ``results/benchmark_250`` and
``dataset_250`` (never writes to them) and writes CSV / markdown tables and two
figures under ``results/reasoning_audit/``.

    python tools/analyze_reasoning_audit.py

Terminology
-----------
* *step*: one LLM-proposed claim (``claim_id`` starting ``llm_claim_``).
* *first round*: the verdict the step had before the feedback loop. The log
  overwrites a repaired claim, but renames it ``..._verified_by_feedback``,
  and the pipeline only does that after a replay-confirmed COUNTEREXAMPLE, so
  the first-round *status* is recoverable (the first-round *text* is not).
"""
from __future__ import annotations

import argparse
import ast
import csv
import json
import math
import operator
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

import z3  # noqa: E402

from astverifier.core.binding import bind_llm_claims  # noqa: E402
from astverifier.core.executor import SymState, TrustedSymbolicExecutor  # noqa: E402
from astverifier.llm.gemini import SuggestedClaim  # noqa: E402
from astverifier.shared.anchors import assign_ids  # noqa: E402
from astverifier.shared.oracle import build_input_grid  # noqa: E402
from astverifier.shared.replay import replay_counterexample  # noqa: E402
from astverifier.shared.subset import validate_expression  # noqa: E402

BENCH = ROOT / "results" / "benchmark_250"
DATASET = ROOT / "dataset_250"
DEFAULT_OUT = ROOT / "results" / "reasoning_audit"

SEED = 20261204
RANDOM_INPUTS = 1500
LOOP_BUDGET = 2000          # loop iterations per run while searching
REPLAY_LOOP_BUDGET = 200_000  # loop iterations per counterexample replay
MAX_BITS = 4096             # largest integer a run may build
AUDIT_SAMPLE = 50
BOOTSTRAP = 5000

CATEGORIES = ("arithmetic", "conditionals", "loops", "unreachable")
STATUSES = (
    "VERIFIED", "COUNTEREXAMPLE", "UNREACHABLE",
    "UNSUPPORTED", "TRANSLATION_ERROR", "UNKNOWN_TIMEOUT",
)
FEEDBACK_SUFFIX = "_verified_by_feedback"

# Verdict columns of verdicts.csv whose final verdict is the model's own answer
# (no SMT solver or search engine decides). See README for the caveats of each.
LLM_ONLY = {
    "C": "HoarePrompt (upstream)",
    "D": "LLM-as-a-Judge",
    "F": "Agentic multi-step (sees test runs)",
    "G": "Self-consistency vote",
    "H": "Self-Refine (upstream)",
    "M": "Hoare triple in natural language",
}
# Declared before any join was computed: D is the plain "ask the model for a
# verdict" protocol on the program source, so it is the closest stand-in for
# the verdict the claim-generating call never gave. (Its only non-LLM element
# is a boundary-witness replay that can turn an answer into COUNTEREXAMPLE.)
PRIMARY_BASELINE = "D"


# --- Whitelisted claim evaluation ------------------------------------------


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

    def __init__(self, key: str, node_id: str, text: str, mode: str = "pre"):
        self.key, self.node_id, self.text, self.mode = key, node_id, text, mode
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
        }
        exec(code, self.namespace)  # trusted dataset source, not model text
        self.function = self.namespace[name]

    def _hook(self, key, env):
        record = self.run_record[key]
        record["visits"] += 1
        probe = self.probes[key]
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


def search_inputs(program_id: str, params: list[str], extra: list[dict]) -> list[dict]:
    """Deterministic input set: logged models, boundary grid, seeded random."""
    rng = random.Random(f"{SEED}:{program_id}")
    cases = list(extra) + build_input_grid(params, max_grid=1024)
    for index in range(RANDOM_INPUTS):
        low, high = ((-3, 6), (-12, 30), (-120, 220))[index % 3]
        cases.append({p: rng.randint(low, high) for p in params})
    return cases


def falsify(source: str, program_id: str, probes: list[Probe], extra: list[dict]):
    """Search for concrete violations. A miss is not a proof."""
    summary = {
        p.key: {"visited_runs": 0, "evaluated": 0, "witness": None, "visit": None,
                "errors": 0, "unsupported": p.unsupported, "last_error": ""}
        for p in probes
    }
    if not probes:
        return summary
    runner = Runner(source, probes)
    open_keys = {p.key for p in probes if p.key in runner.placed}
    for inputs in search_inputs(program_id, runner.params, extra):
        if not open_keys:
            break
        if set(inputs) != set(runner.params):
            continue
        records, _ = runner.run(inputs, open_keys, LOOP_BUDGET)
        for key in list(open_keys):
            record, total = records[key], summary[key]
            total["visited_runs"] += bool(record["visits"])
            total["evaluated"] += record["held"]
            if record["error"]:
                total["errors"] += 1
                total["last_error"] = record["error"]
            if record["violation"] is not None:
                total["witness"], total["visit"] = inputs, record["violation"]
                open_keys.discard(key)
    return summary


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


# --- Static classification --------------------------------------------------


def tautology_kind(text: str) -> str:
    """``tautology`` if valid with every name free, else a trivial-copy tag or ''."""
    try:
        node = ast.parse(text, mode="eval").body
    except (SyntaxError, ValueError):
        return ""
    if validate_expression(node) is not None:
        return ""
    state = SymState({n.id: z3.Int(n.id) for n in ast.walk(node)
                      if isinstance(n, ast.Name)})
    executor = TrustedSymbolicExecutor(ast.Module(body=[], type_ignores=[]), {})
    try:
        value = executor._eval_expr(node, state)
        if not z3.is_bool(value):
            value = value != 0
        solver = z3.Solver()
        solver.set("timeout", 5000)
        solver.add(z3.Not(value))
        if solver.check() == z3.unsat:
            return "tautology"
    except Exception:  # noqa: BLE001 - untranslatable claims are not tautologies
        return ""
    parts = node.values if (isinstance(node, ast.BoolOp)
                            and isinstance(node.op, ast.And)) else [node]
    if all(
        isinstance(p, ast.Compare) and len(p.ops) == 1 and isinstance(p.ops[0], ast.Eq)
        and isinstance(p.left, ast.Name) and isinstance(p.comparators[0], ast.Name)
        and {p.left.id, p.comparators[0].id}
        in ({p.left.id.removeprefix("_initial_"),
             "_initial_" + p.left.id.removeprefix("_initial_")},
            {p.comparators[0].id.removeprefix("_initial_"),
             "_initial_" + p.comparators[0].id.removeprefix("_initial_")})
        for p in parts
    ):
        return "initial_value_copy"
    return ""


def normal_form(text: str) -> str:
    try:
        return ast.dump(ast.parse(text, mode="eval").body)
    except (SyntaxError, ValueError):
        return text


def parents_of(tree: ast.AST) -> dict:
    return {child: node for node in ast.walk(tree)
            for child in ast.iter_child_nodes(node)}


def classify_location(source: str, line: int, node_id: str) -> str:
    """Where in the control flow the claim's line sits (loops take priority)."""
    tree = ast.parse(source)
    ids = assign_ids(tree)
    matches = [n for n, i in ids.items()
               if (i.as_string() == node_id if node_id else i.lineno == line)]
    if not matches:
        return "no_statement"
    node, parents = matches[0], parents_of(tree)
    if isinstance(node, ast.FunctionDef):
        return "straight_line"
    if isinstance(node, (ast.While, ast.For)):
        return "loop_header"
    chain, current = [], node
    while current in parents:
        current = parents[current]
        chain.append(current)
    if any(isinstance(a, (ast.While, ast.For)) for a in chain):
        return "loop_body"
    if any(isinstance(a, ast.If) for a in chain):
        return "branch"
    if any(isinstance(n, (ast.While, ast.For)) and n.end_lineno < node.lineno
           for n in ast.walk(tree)):
        return "after_loop"
    return "straight_line"


def gate_rejection(source: str, line: int, text: str) -> tuple[str, str]:
    """Re-run the anchor gate and say which of its rules rejected the claim."""
    tree = ast.parse(source)
    ids = assign_ids(tree)
    (claim,) = bind_llm_claims(tree, ids, [SuggestedClaim(line=line, expression=text)])
    if claim.status == "ANCHORED":
        return "not_rejected_on_rerun", ""
    if claim.expr_node is None:
        return "unparseable_expression", ""
    problem = validate_expression(claim.expr_node)
    if problem is not None:
        return "outside_expression_subset", problem
    nodes = [n for n, i in ids.items() if i.lineno == line]
    if not nodes:
        return "no_statement_on_line", ""
    if len(nodes) > 1:
        return "several_statements_on_line", ""
    node = nodes[0]
    if isinstance(node, ast.FunctionDef):
        return "function_header_line", ""
    from astverifier.core.binding import _enclosing_function, _names_initialized_before

    function = _enclosing_function(node, parents_of(tree))
    used = {n.id for n in ast.walk(claim.expr_node) if isinstance(n, ast.Name)}
    unknown = sorted(used - _names_initialized_before(function, node)
                     - {"abs", "min", "max", "range", "len"})
    stored = {n.id for n in ast.walk(node)
              if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    anywhere = {n.id for n in ast.walk(function)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    params = {a.arg for a in function.args.args}
    detail = "names: " + " ".join(unknown)
    if any(u not in anywhere | params for u in unknown):
        return "name_never_defined", detail
    if isinstance(node, (ast.Assign, ast.AugAssign)) and set(unknown) <= stored:
        return "name_assigned_by_this_line", detail
    return "name_not_definitely_assigned_before_line", detail


# --- Statistics (standard library only) -------------------------------------


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((centre - half) / (1 + z * z / n), (centre + half) / (1 + z * z / n))


def cluster_bootstrap(pairs: list[tuple[int, int]], seed: int = SEED):
    """95% percentile interval for sum(k)/sum(n), resampling whole programs."""
    pairs = [p for p in pairs if p[1]]
    if not pairs:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    values = []
    for _ in range(BOOTSTRAP):
        draw = rng.choices(pairs, k=len(pairs))
        values.append(sum(k for k, _ in draw) / sum(n for _, n in draw))
    values.sort()
    return (values[int(0.025 * BOOTSTRAP)], values[int(0.975 * BOOTSTRAP) - 1])


def newcombe(k1, n1, k2, n2) -> tuple[float, float]:
    """Newcombe interval for the difference k1/n1 - k2/n2."""
    if not n1 or not n2:
        return (float("nan"), float("nan"))
    p1, p2 = k1 / n1, k2 / n2
    l1, u1 = wilson(k1, n1)
    l2, u2 = wilson(k2, n2)
    return (p1 - p2 - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2),
            p1 - p2 + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2))


def exact_test(tables: list[tuple[int, int, int, int]]) -> float:
    """Two-sided exact conditional test of no association across 2x2 strata.

    With one stratum this is Fisher's exact test. Each table is ``(a, b, c, d)``
    with rows = exposed/unexposed and columns = outcome yes/no.
    """
    distribution, observed = {0: 1.0}, 0
    for a, b, c, d in tables:
        row, col, n = a + b, a + c, a + b + c + d
        if n == 0:
            continue
        low, high = max(0, row + col - n), min(row, col)
        pmf = {x: math.comb(col, x) * math.comb(n - col, row - x) / math.comb(n, row)
               for x in range(low, high + 1)}
        combined: dict[int, float] = defaultdict(float)
        for s, p in distribution.items():
            for x, q in pmf.items():
                combined[s + x] += p * q
        distribution, observed = combined, observed + a
    limit = distribution.get(observed, 0.0) * (1 + 1e-7)
    return min(1.0, sum(p for p in distribution.values() if p <= limit))


def mantel_haenszel(tables):
    """Pooled odds ratio with the Robins-Breslow-Greenland 95% interval."""
    r = s = pr = ps_qr = qs = 0.0
    for a, b, c, d in tables:
        n = a + b + c + d
        if n == 0:
            continue
        ri, si, p, q = a * d / n, b * c / n, (a + d) / n, (b + c) / n
        r, s = r + ri, s + si
        pr, ps_qr, qs = pr + p * ri, ps_qr + p * si + q * ri, qs + q * si
    if r == 0 or s == 0:
        return (None, None, None)
    odds = r / s
    se = math.sqrt(pr / (2 * r * r) + ps_qr / (2 * r * s) + qs / (2 * s * s))
    return (odds, odds * math.exp(-1.959964 * se), odds * math.exp(1.959964 * se))


# --- IO helpers --------------------------------------------------------------


def write_csv(path: Path, rows: list[dict], fields: list[str] | None = None):
    fields = fields or (list(rows[0]) if rows else ["empty"])
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n",
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def markdown(rows: list[dict]) -> str:
    if not rows:
        return "_no rows_\n"
    fields = list(rows[0])
    cell = lambda v: str(v).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    lines = ["| " + " | ".join(fields) + " |", "|" + "---|" * len(fields)]
    lines += ["| " + " | ".join(cell(r.get(f, "")) for f in fields) + " |" for r in rows]
    return "\n".join(lines) + "\n"


def pct(k, n) -> str:
    return f"{100 * k / n:.1f}" if n else "NA"


def interval(bounds) -> str:
    return f"[{100 * bounds[0]:.1f}, {100 * bounds[1]:.1f}]"


# --- Loading -----------------------------------------------------------------


def load(bench: Path, dataset: Path):
    runs = [json.loads(line) for line in
            (bench / "raw" / "PROPOSED_LLM.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    manifest = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    programs = {p["path"]: p for p in manifest["programs"]}
    with (bench / "verdicts.csv").open(encoding="utf-8-sig", newline="") as handle:
        verdicts = {r["program_id"]: r for r in csv.DictReader(handle)}
    return runs, programs, verdicts


def build_steps(runs, programs) -> list[dict]:
    steps = []
    for run in runs:
        pid, source = run["program_id"], run["source_text"]
        asserts = [c for c in run["claim_results"] if c["claim_id"].startswith("assert_")]
        assert_forms = {normal_form(c["claim_text"]) for c in asserts}
        lines = source.splitlines()
        for claim in run["claim_results"]:
            cid = claim["claim_id"]
            if cid.startswith("assert_"):
                continue
            if not cid.startswith("llm_claim_"):
                raise ValueError(f"unexpected claim id {cid!r} in {pid}")
            repaired = cid.endswith(FEEDBACK_SUFFIX)
            counter = claim.get("counterexample") or {}
            if repaired and claim["status"] != "VERIFIED":
                raise ValueError(f"unexpected repaired status in {pid}/{cid}")
            original_id = cid.removesuffix(FEEDBACK_SUFFIX)
            line = int(original_id.rsplit("_L", 1)[1])
            node_ids = claim["anchor"]["node_ids"]
            node_id = node_ids[0] if node_ids else ""
            first = "COUNTEREXAMPLE" if repaired else claim["status"]
            steps.append({
                "program_id": pid, "category": programs[pid]["category"],
                "expected_verdict": programs[pid]["expected_verdict"],
                "claim_id": cid, "line": line, "node_id": node_id,
                "claim_text": claim["claim_text"],
                "first_round_status": first, "final_status": claim["status"],
                "first_round_text_logged": "no" if repaired else "yes",
                "repaired_by_feedback": "yes" if repaired else "no",
                "feedback_calls": counter.get("feedback_iterations", ""),
                "feedback_resolution": (
                    "verified_and_replaced" if repaired
                    else counter.get("feedback_resolution") or ""),
                "location": classify_location(source, line, node_id),
                # A repaired step's original text is lost; it was refuted, so it
                # cannot have been a tautology.
                "triviality": "" if repaired else tautology_kind(claim["claim_text"]),
                "restates_program_assert": (
                    "unknown" if repaired else
                    "yes" if normal_form(claim["claim_text"]) in assert_forms else "no"),
                "reason": claim["reason"],
                "source_line_text": lines[line - 1].strip()
                if 0 < line <= len(lines) else "",
                "_model": counter.get("z3_model"),
                "_logged_replay": counter.get("replay_verdict"),
                "_source": source,
            })
    return steps


# --- Analyses ----------------------------------------------------------------


def rq1(steps):
    distribution, rates = [], []
    for view, key in (("first_round", "first_round_status"),
                      ("final_after_feedback", "final_status")):
        for scope in ("all", *CATEGORIES):
            group = [s for s in steps if scope in ("all", s["category"])]
            counts = Counter(s[key] for s in group)
            row = {"view": view, "category": scope, "steps": len(group)}
            for status in STATUSES:
                row[status] = counts[status]
                row[status + "_pct"] = pct(counts[status], len(group))
            distribution.append(row)
    variants = (
        ("all_steps", lambda s: True),
        ("without_tautologies", lambda s: s["triviality"] != "tautology"),
        ("without_tautologies_or_initial_copies", lambda s: not s["triviality"]),
        ("without_assert_restatements", lambda s: s["restates_program_assert"] != "yes"),
    )
    definitions = (
        ("z3_refuted", lambda s: s["first_round_status"] == "COUNTEREXAMPLE"),
        ("z3_refuted_plus_concretely_falsified_verified",
         lambda s: s["first_round_status"] == "COUNTEREXAMPLE" or s["_falsified"]),
        ("any_execution_evidence_incl_falsified_undecided",
         lambda s: s["first_round_status"] == "COUNTEREXAMPLE" or s["_falsified"]
         or s["_falsified_unknown"]),
    )
    for definition, is_false in definitions:
        for variant, keep in variants:
            for scope in ("all", *CATEGORIES):
                group = [s for s in steps
                         if scope in ("all", s["category"]) and keep(s)]
                for denominator, in_denominator in (
                    ("all_steps", lambda s: True),
                    ("decided_VERIFIED_or_COUNTEREXAMPLE",
                     lambda s: s["first_round_status"] in ("VERIFIED", "COUNTEREXAMPLE")),
                ):
                    base = [s for s in group if in_denominator(s)]
                    k = sum(is_false(s) for s in base)
                    clusters = defaultdict(lambda: [0, 0])
                    for s in base:
                        clusters[s["program_id"]][0] += is_false(s)
                        clusters[s["program_id"]][1] += 1
                    rates.append({
                        "false_definition": definition, "claim_set": variant,
                        "category": scope, "denominator": denominator,
                        "false": k, "n": len(base), "rate_pct": pct(k, len(base)),
                        "wilson95_pct": interval(wilson(k, len(base))),
                        "program_bootstrap95_pct": interval(cluster_bootstrap(
                            [tuple(v) for _, v in sorted(clusters.items())])),
                    })
    triviality = []
    for scope in ("all", *CATEGORIES):
        group = [s for s in steps if scope in ("all", s["category"])]
        verified = [s for s in group if s["first_round_status"] == "VERIFIED"]
        triviality.append({
            "category": scope, "steps": len(group), "first_round_VERIFIED": len(verified),
            "tautologies": sum(s["triviality"] == "tautology" for s in group),
            "tautologies_VERIFIED": sum(s["triviality"] == "tautology" for s in verified),
            "initial_value_copies": sum(
                s["triviality"] == "initial_value_copy" for s in group),
            "initial_value_copies_VERIFIED": sum(
                s["triviality"] == "initial_value_copy" for s in verified),
            "restate_program_assert": sum(
                s["restates_program_assert"] == "yes" for s in group),
        })
    return distribution, rates, triviality


def soundness_check(steps):
    """Try to falsify, by execution, what the solver accepted."""
    by_program = defaultdict(list)
    for s in steps:
        by_program[s["program_id"]].append(s)
    rows = []
    for pid, group in sorted(by_program.items()):
        targets = [s for s in group if s["final_status"]
                   in ("VERIFIED", "UNREACHABLE", "UNKNOWN_TIMEOUT")]
        for s in group:
            s["_falsified"] = s["_falsified_unknown"] = False
        if not targets:
            continue
        probes = []
        for s in targets:
            # An UNREACHABLE verdict is contradicted by any visit at all.
            text = "False" if s["final_status"] == "UNREACHABLE" else s["claim_text"]
            probes.append(Probe(s["claim_id"], s["node_id"], text))
        source = group[0]["_source"]
        params = [a.arg for a in ast.parse(source).body[0].args.args]
        extra = [{p: int(s["_model"].get(p, 0)) for p in params}
                 for s in group if s["_model"]]
        found = falsify(source, pid, probes, extra)
        for s in targets:
            result = found[s["claim_id"]]
            falsified = result["witness"] is not None
            # Only an unrepaired VERIFIED claim says something about round one.
            s["_falsified"] = (falsified and s["first_round_status"] == "VERIFIED")
            s["_falsified_unknown"] = (
                falsified and s["first_round_status"] == "UNKNOWN_TIMEOUT")
            outcome = (
                "violation_found" if falsified
                else "not_checkable" if result["unsupported"]
                else "never_evaluated" if not (result["visited_runs"])
                or not (result["evaluated"] or s["final_status"] == "UNREACHABLE")
                else "no_violation_found")
            if s["final_status"] == "UNREACHABLE" and not falsified:
                outcome = "never_reached_in_search"
            rows.append({
                "program_id": pid, "claim_id": s["claim_id"], "category": s["category"],
                "line": s["line"], "location": s["location"],
                "source_line_text": s["source_line_text"], "claim_text": s["claim_text"],
                "pipeline_status": s["final_status"],
                "repaired_by_feedback": s["repaired_by_feedback"],
                "proof_route": "loop_invariant" if "summarised" in s["reason"]
                else "feedback" if s["repaired_by_feedback"] == "yes"
                else "complete_paths" if s["final_status"] == "VERIFIED"
                else "undecided" if s["final_status"] == "UNKNOWN_TIMEOUT"
                else "unsat_paths",
                "outcome": outcome,
                "witness_inputs": json.dumps(result["witness"]) if falsified else "",
                "violating_visit": result["visit"] or "",
                "runs_reaching_line": result["visited_runs"],
            })
    return rows


def replay_all(steps, crosscheck: bool):
    rows = []
    for s in steps:
        # also replay solver models the pipeline itself demoted to UNKNOWN
        demoted = s["final_status"] == "UNKNOWN_TIMEOUT" and s["_model"]
        if s["final_status"] != "COUNTEREXAMPLE" and not demoted:
            continue
        result = replay_claim(s["_source"], s["node_id"], s["claim_text"], s["_model"])
        row = {
            "program_id": s["program_id"], "claim_id": s["claim_id"],
            "pipeline_status": s["final_status"],
            "category": s["category"], "line": s["line"], "location": s["location"],
            "source_line_text": s["source_line_text"], "claim_text": s["claim_text"],
            "logged_pipeline_replay": s["_logged_replay"], **result,
        }
        if crosscheck:
            # The pipeline's own replay calls eval(); only hand it text that the
            # whitelist compiler has already accepted.
            if result["inputs"] and not Probe("c", "", s["claim_text"]).unsupported:
                function = ast.parse(s["_source"]).body[0].name
                old = replay_counterexample(
                    s["_source"], function, json.loads(result["inputs"]), timeout=20.0,
                    target_line=s["line"], claim_expression=s["claim_text"])
                row["pipeline_replay_rerun"] = (
                    "confirmed" if old.success else "not_confirmed")
            else:
                row["pipeline_replay_rerun"] = "skipped"
        rows.append(row)
    return rows


def timing_check(steps):
    """Would a refuted step be true if read as holding AFTER its line?

    The prompt declares pre-state semantics. A claim that fails before an
    assignment (or before an early-return guard) but survives every sampled run
    right after it is more likely a line/timing-convention slip than wrong
    reasoning about values.
    """
    candidates, kind = defaultdict(list), {}
    refuted = [s for s in steps if s["final_status"] == "COUNTEREXAMPLE"]
    for s in refuted:
        ids = assign_ids(ast.parse(s["_source"]))
        node = next((n for n, i in ids.items() if i.as_string() == s["node_id"]), None)
        key = (s["program_id"], s["claim_id"])
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            kind[key] = "assignment"
        elif (isinstance(node, ast.If) and not node.orelse
              and all(isinstance(x, ast.Return) for x in node.body)):
            kind[key] = "early_return_guard"
        if key in kind:
            candidates[s["program_id"]].append(s)
    result = {}
    for pid, group in sorted(candidates.items()):
        found = falsify(group[0]["_source"], pid, [
            Probe(s["claim_id"], s["node_id"], s["claim_text"], "post")
            for s in group], [])
        for s in group:
            r = found[s["claim_id"]]
            result[(pid, s["claim_id"])] = (
                "violated_after_line" if r["witness"] is not None
                else "held_after_line_on_all_samples"
                if r["evaluated"] and not r["errors"] else "inconclusive")
    for s in refuted:
        s["_slip"] = result.get(
            (s["program_id"], s["claim_id"])) == "held_after_line_on_all_samples"
    rows = [{
        "program_id": s["program_id"], "claim_id": s["claim_id"],
        "category": s["category"], "line": s["line"], "location": s["location"],
        "source_line_text": s["source_line_text"], "claim_text": s["claim_text"],
        "line_kind": kind.get((s["program_id"], s["claim_id"]), "other"),
        "post_state_check": result.get(
            (s["program_id"], s["claim_id"]), "not_applicable"),
    } for s in refuted]
    summary = []
    for scope in ("all", *CATEGORIES):
        part = [r for r in rows if scope in ("all", r["category"])]
        counts = Counter(r["post_state_check"] for r in part)
        slips = counts["held_after_line_on_all_samples"]
        total = sum(s["first_round_status"] == "COUNTEREXAMPLE"
                    for s in steps if scope in ("all", s["category"]))
        size = sum(scope in ("all", s["category"]) for s in steps)
        summary.append({
            "category": scope, "refuted_steps_with_logged_text": len(part),
            "held_after_line_on_all_samples": slips,
            "held_on_assignment_lines": sum(
                r["line_kind"] == "assignment"
                and r["post_state_check"] == "held_after_line_on_all_samples"
                for r in part),
            "held_on_guard_lines": sum(
                r["line_kind"] == "early_return_guard"
                and r["post_state_check"] == "held_after_line_on_all_samples"
                for r in part),
            "violated_after_line": counts["violated_after_line"],
            "inconclusive": counts["inconclusive"],
            "not_applicable": counts["not_applicable"],
            "first_round_refuted": total,
            "refuted_rate_if_slips_forgiven_pct": pct(total - slips, size),
        })
    return rows, summary


def proxy_join(steps, programs, verdicts):
    """Cross-run proxy: steps from PROPOSED_LLM, verdict from another LLM run."""
    by_program = defaultdict(list)
    for s in steps:
        by_program[s["program_id"]].append(s)
    predictors = {
        # primary: a step that merely repeats the assert is graded by the same
        # query as the program label, so it would leak the outcome.
        "false_step_excl_assert_restatements": lambda s: (
            s["first_round_status"] == "COUNTEREXAMPLE"
            and s["restates_program_assert"] != "yes"),
        "false_step_any": lambda s: s["first_round_status"] == "COUNTEREXAMPLE",
        "false_step_excl_restatements_and_timing_slips": lambda s: (
            s["first_round_status"] == "COUNTEREXAMPLE"
            and s["restates_program_assert"] != "yes" and not s.get("_slip")),
        "false_step_incl_falsified_verified_excl_restatements": lambda s: (
            (s["first_round_status"] == "COUNTEREXAMPLE" or s["_falsified"])
            and s["restates_program_assert"] != "yes"),
    }
    rows, strata_rows = [], []
    for baseline, label in LLM_ONLY.items():
        for predictor, is_false in predictors.items():
            for population, keep in (
                ("non_unreachable_220", lambda p: p["category"] != "unreachable"),
                ("loops_only", lambda p: p["category"] == "loops"),
                ("loop_free", lambda p: p["category"] in ("arithmetic", "conditionals")),
                ("decided_verdicts_only", lambda p: p["category"] != "unreachable"),
                ("all_250", lambda p: True),
            ):
                data = []
                for pid in sorted(verdicts):
                    program, verdict = programs[pid], verdicts[pid][baseline]
                    if not keep(program):
                        continue
                    if population == "decided_verdicts_only" and verdict not in (
                            "VERIFIED", "COUNTEREXAMPLE", "UNREACHABLE"):
                        continue
                    data.append((program, verdict == program["expected_verdict"],
                                 any(is_false(s) for s in by_program[pid])))
                right = [d for d in data if d[1]]
                k_rwr = sum(d[2] for d in right)
                a = sum(e and not ok for _, ok, e in data)
                b = sum(e and ok for _, ok, e in data)
                c = sum(not e and not ok for _, ok, e in data)
                d_ = sum(not e and ok for _, ok, e in data)

                def stratified(key, rows_=data):
                    strata = defaultdict(lambda: [0, 0, 0, 0])
                    for program, ok, exposed in rows_:
                        strata[key(program)][(0 if exposed else 2) + (1 if ok else 0)] += 1
                    return [tuple(v) for _, v in sorted(strata.items())]

                by_cat = stratified(lambda p: p["category"])
                by_cat_label = stratified(
                    lambda p: (p["category"], p["expected_verdict"]))
                mh, mh2 = mantel_haenszel(by_cat), mantel_haenszel(by_cat_label)
                fmt = lambda t: ("NA" if t[0] is None  # noqa: E731
                                 else f"{t[0]:.2f} [{t[1]:.2f}, {t[2]:.2f}]")
                diff = newcombe(a, a + b, c, c + d_)
                rows.append({
                    "baseline": baseline, "name": label,
                    "primary": "yes" if (
                        baseline == PRIMARY_BASELINE and population == "non_unreachable_220"
                        and predictor == "false_step_excl_assert_restatements") else "",
                    "predictor": predictor, "population": population,
                    "programs": len(data), "verdict_correct": len(right),
                    "RQ2_correct_with_false_step": k_rwr,
                    "RQ2_pct": pct(k_rwr, len(right)),
                    "RQ2_wilson95_pct": interval(wilson(k_rwr, len(right))),
                    "wrong_given_false_step": f"{a}/{a + b}",
                    "wrong_given_false_step_pct": pct(a, a + b),
                    "wrong_given_no_false_step": f"{c}/{c + d_}",
                    "wrong_given_no_false_step_pct": pct(c, c + d_),
                    "risk_difference_pp": "NA" if not (a + b and c + d_)
                    else f"{100 * (a / (a + b) - c / (c + d_)):.1f}",
                    "risk_difference_newcombe95_pp": interval(diff),
                    "fisher_p": f"{exact_test([(a, b, c, d_)]):.4g}",
                    "MH_OR_by_category": fmt(mh),
                    "exact_p_by_category": f"{exact_test(by_cat):.4g}",
                    "MH_OR_by_category_and_label": fmt(mh2),
                    "exact_p_by_category_and_label": f"{exact_test(by_cat_label):.4g}",
                })
                if population == "all_250":
                    for category in CATEGORIES:
                        part = [x for x in data if x[0]["category"] == category]
                        ok = [x for x in part if x[1]]
                        strata_rows.append({
                            "baseline": baseline, "predictor": predictor,
                            "category": category, "programs": len(part),
                            "correct_and_false_step": sum(x[2] for x in ok),
                            "correct": len(ok),
                            "wrong_and_false_step": sum(x[2] for x in part if not x[1]),
                            "wrong": len(part) - len(ok),
                        })
    # Holm correction over the six baselines for the headline specification.
    head = [r for r in rows if r["population"] == "non_unreachable_220"
            and r["predictor"] == "false_step_excl_assert_restatements"]
    running = 0.0
    for rank, row in enumerate(
            sorted(head, key=lambda r: float(r["exact_p_by_category"]))):
        running = max(running, min(
            1.0, float(row["exact_p_by_category"]) * (len(head) - rank)))
        row["holm_p_by_category"] = f"{running:.4g}"
    for row in rows:
        row.setdefault("holm_p_by_category", "")
    return rows, strata_rows


def locations(steps):
    rows = []
    groups = (
        ("loop_header", ("loop_header",)), ("loop_body", ("loop_body",)),
        ("branch", ("branch",)), ("straight_line", ("straight_line",)),
        ("after_loop", ("after_loop",)), ("no_statement", ("no_statement",)),
        ("ANY_inside_loop", ("loop_header", "loop_body")),
    )
    for scope in ("all", *CATEGORIES):
        for name, members in groups:
            g = [s for s in steps
                 if scope in ("all", s["category"]) and s["location"] in members]
            if not g:
                continue
            counts = Counter(s["first_round_status"] for s in g)
            false, decided = counts["COUNTEREXAMPLE"], (
                counts["COUNTEREXAMPLE"] + counts["VERIFIED"])
            extra = sum(s["_falsified"] for s in g)
            rows.append({
                "category": scope, "location": name, "steps": len(g),
                **{k: counts[k] for k in STATUSES},
                "refuted_pct_of_all": pct(false, len(g)),
                "wilson95_pct": interval(wilson(false, len(g))),
                "refuted_pct_of_decided": pct(false, decided),
                "VERIFIED_but_falsified": extra,
                "refuted_or_falsified_pct_of_all": pct(false + extra, len(g)),
            })
    return rows


def clustering(steps):
    """Are refuted steps concentrated in a few programs? (permutation check)"""
    rows = []
    rng = random.Random(SEED)
    for scope in ("all", *CATEGORIES):
        group = [s for s in steps if scope in ("all", s["category"])]
        sizes = Counter(s["program_id"] for s in group)
        category_of = {s["program_id"]: s["category"] for s in group}
        strata = {c: [s["first_round_status"] == "COUNTEREXAMPLE"
                      for s in group if s["category"] == c] for c in CATEGORIES}
        per = Counter(s["program_id"] for s in group
                      if s["first_round_status"] == "COUNTEREXAMPLE")
        observed = len(per)
        simulated = []
        for _ in range(BOOTSTRAP):
            hit = 0
            # shuffle within category so category mix cannot fake clustering
            for category, flags in strata.items():
                rng.shuffle(flags)
                start = 0
                for pid in sorted(p for p in sizes if category_of[p] == category):
                    hit += any(flags[start:start + sizes[pid]])
                    start += sizes[pid]
            simulated.append(hit)
        histogram = Counter(per.get(pid, 0) for pid in sizes)
        rows.append({
            "category": scope, "programs_with_steps": len(sizes),
            "refuted_steps": sum(sum(f) for f in strata.values()),
            "programs_with_0": histogram[0], "programs_with_1": histogram[1],
            "programs_with_2": histogram[2],
            "programs_with_3plus": sum(v for k, v in histogram.items() if k >= 3),
            "programs_with_any": observed,
            "expected_if_scattered_at_random": f"{sum(simulated) / len(simulated):.1f}",
            "one_sided_p_more_concentrated": f"""{
                (1 + sum(x <= observed for x in simulated)) / (1 + len(simulated)):.4g}""",
        })
    return rows


def feedback_observational(steps, soundness):
    """What the log shows about the feedback loop (not a controlled comparison)."""
    fed = [s for s in steps if s["feedback_calls"] not in ("", None, 0)
           or s["repaired_by_feedback"] == "yes"]
    resolution = Counter(s["feedback_resolution"] for s in fed)
    rows = [{"feedback_resolution": k, "steps": v, "pct_of_fed_back": pct(v, len(fed))}
            for k, v in sorted(resolution.items())]
    checked = {(r["program_id"], r["claim_id"]): r for r in soundness}
    refined = []
    for s in steps:
        if s["repaired_by_feedback"] != "yes":
            continue
        gate = gate_rejection(s["_source"], s["line"], s["claim_text"])[0]
        node = ast.parse(s["claim_text"], mode="eval").body
        refined.append({
            "program_id": s["program_id"], "category": s["category"], "line": s["line"],
            "source_line_text": s["source_line_text"],
            "refined_claim_text": s["claim_text"],
            "refined_is_tautology": "yes"
            if tautology_kind(s["claim_text"]) == "tautology" else "no",
            "refined_contains_or": "yes" if any(
                isinstance(n, ast.Or) for n in ast.walk(node)) else "no",
            "refined_would_pass_anchor_gate": "yes"
            if gate == "not_rejected_on_rerun" else "no: " + gate,
            "restates_program_assert": "yes" if normal_form(s["claim_text"]) in {
                normal_form(ast.unparse(a.test))
                for a in ast.walk(ast.parse(s["_source"]))
                if isinstance(a, ast.Assert)} else "no",
            "execution_search": checked[(s["program_id"], s["claim_id"])]["outcome"],
            "human_label_weakened_or_repaired": "",
        })
    return len(fed), rows, refined


def same_call_endorsement(steps, programs):
    """Programs where the claim-generating call itself restated the assert."""
    by_program = defaultdict(list)
    for s in steps:
        by_program[s["program_id"]].append(s)
    rows = []
    for pid, group in sorted(by_program.items()):
        assert_lines = {
            n.lineno for n in ast.walk(ast.parse(group[0]["_source"]))
            if isinstance(n, ast.Assert)}
        # only a claim placed on the assert's own line is about the same state
        same = [s for s in group if s["restates_program_assert"] == "yes"
                and s["line"] in assert_lines]
        if not same:
            continue
        others = [s for s in group if s not in same]
        rows.append({
            "program_id": pid, "category": programs[pid]["category"],
            "ground_truth": programs[pid]["expected_verdict"],
            "assert_restated_as_claim": same[0]["claim_text"],
            "restated_claim_status": same[0]["first_round_status"],
            "other_steps": len(others),
            "other_steps_refuted": sum(
                s["first_round_status"] == "COUNTEREXAMPLE" for s in others),
        })
    return rows


def same_call_summary(rows):
    """RQ2/RQ3 on the one verdict-like signal that shares the generation.

    Restating the assert on its own line is read as "the assert holds"; that
    reading is an assumption, and these programs are self-selected.
    """
    out = []
    for scope, keep in (("all_endorsing_programs", lambda r: True),
                        ("loops_only", lambda r: r["category"] == "loops"),
                        ("loop_free", lambda r: r["category"] != "loops")):
        part = [r for r in rows if keep(r)]
        right = [r for r in part if r["ground_truth"] == "VERIFIED"]
        wrong = [r for r in part if r["ground_truth"] != "VERIFIED"]
        a = sum(r["other_steps_refuted"] > 0 for r in wrong)
        b = sum(r["other_steps_refuted"] > 0 for r in right)
        c, d = len(wrong) - a, len(right) - b
        tables = []
        for category in CATEGORIES:
            t = [0, 0, 0, 0]
            for r in part:
                if r["category"] == category:
                    t[(0 if r["other_steps_refuted"] else 2)
                      + (1 if r["ground_truth"] == "VERIFIED" else 0)] += 1
            tables.append(tuple(t))
        out.append({
            "scope": scope, "programs": len(part),
            "implicit_endorsement_correct": len(right),
            "RQ2_correct_with_false_other_step": b,
            "RQ2_pct": pct(b, len(right)),
            "RQ2_wilson95_pct": interval(wilson(b, len(right))),
            "wrong_given_false_step": f"{a}/{a + b}",
            "wrong_given_no_false_step": f"{c}/{c + d}",
            "risk_difference_pp": "NA" if not (a + b and c + d)
            else f"{100 * (a / (a + b) - c / (c + d)):.1f}",
            "risk_difference_newcombe95_pp": interval(newcombe(a, a + b, c, c + d)),
            "fisher_p": f"{exact_test([(a, b, c, d)]):.4g}",
            "exact_p_by_category": f"{exact_test(tables):.4g}",
        })
    return out


def unsupported_audit(steps, out: Path):
    rejected = [s for s in steps if s["first_round_status"] == "UNSUPPORTED"]
    probes = defaultdict(list)
    for s in rejected:
        s["_rejection"], s["_detail"] = gate_rejection(
            s["_source"], s["line"], s["claim_text"])
        tree = ast.parse(s["_source"])
        for node, nid in assign_ids(tree).items():
            if nid.lineno == s["line"] and not isinstance(node, ast.FunctionDef):
                probes[s["program_id"]].append(
                    (s, Probe("pre:" + s["claim_id"], nid.as_string(), s["claim_text"])))
                if isinstance(node, (ast.Assign, ast.AugAssign)):
                    probes[s["program_id"]].append((s, Probe(
                        "post:" + s["claim_id"], nid.as_string(), s["claim_text"],
                        "post")))
                break
    for pid, items in sorted(probes.items()):
        found = falsify(items[0][0]["_source"], pid, [p for _, p in items], [])
        for s, probe in items:
            r = found[probe.key]
            verdict = ("violated" if r["witness"] is not None
                       else "not_checkable" if r["unsupported"]
                       else "held_on_all_samples" if r["evaluated"] and not r["errors"]
                       else "held_when_defined" if r["evaluated"]
                       else "never_evaluable" if r["visited_runs"] else "not_reached")
            s["_" + probe.mode] = verdict
    rows = []
    for s in rejected:
        pre, post = s.get("_pre", "no_node"), s.get("_post", "not_applicable")
        rule = s["_rejection"]
        if rule == "name_assigned_by_this_line":
            judgement = "correct_rejection"
            note = ("pre-state of this line lacks the name; the text "
                    + ("holds on samples AFTER the line (off-by-one line)"
                       if post == "held_on_all_samples" else f"is '{post}' after it"))
        elif rule in ("name_never_defined", "outside_expression_subset"):
            judgement = "correct_rejection"
            note = f"{rule}: {s['_detail']}"
        elif pre == "held_on_all_samples":
            judgement = "possible_false_rejection"
            note = "name always defined whenever sampled runs reach the line"
        elif pre == "violated":
            judgement = "correct_rejection"
            note = "claim is also false on a sampled run"
        else:
            judgement = "unclear"
            note = f"pre-state check: {pre}"
            if s["_detail"]:
                note += f"; {s['_detail']}"
        rows.append({
            "program_id": s["program_id"], "claim_id": s["claim_id"],
            "category": s["category"], "line": s["line"],
            "claim_text": s["claim_text"], "gate_rule": rule,
            "gate_detail": s["_detail"], "dynamic_pre_state": pre,
            "dynamic_post_state": post,
            "AI_preliminary_judgement_NOT_human_audit": judgement,
            "AI_preliminary_note_NOT_human_audit": note,
        })
    breakdown = []
    for rule, count in sorted(Counter(r["gate_rule"] for r in rows).items()):
        part = [r for r in rows if r["gate_rule"] == rule]
        breakdown.append({
            "gate_rule": rule, "claims": count, "pct": pct(count, len(rows)),
            **{f"AI_prelim_{j}": sum(
                r["AI_preliminary_judgement_NOT_human_audit"] == j for r in part)
               for j in ("correct_rejection", "possible_false_rejection", "unclear")},
            "holds_after_the_line": sum(
                r["dynamic_post_state"] == "held_on_all_samples" for r in part),
        })

    chosen = random.Random(SEED).sample(
        range(len(rows)), min(AUDIT_SAMPLE, len(rows)))
    path = out / "unsupported_audit_sample.csv"
    kept = {}
    if path.exists():  # never wipe labels a person has already entered
        with path.open(encoding="utf-8-sig", newline="") as handle:
            kept = {(r["program_id"], r["claim_id"]):
                    (r.get("human_label", ""), r.get("human_note", ""))
                    for r in csv.DictReader(handle)}
    sample = []
    for index in sorted(chosen):
        row, s = rows[index], rejected[index]
        lines = s["_source"].splitlines()
        low, high = max(0, s["line"] - 4), min(len(lines), s["line"] + 2)
        snippet = "\n".join(
            f"{'>' if i + 1 == s['line'] else ' '}{i + 1:3d} | {lines[i]}"
            for i in range(low, high))
        label, comment = kept.get((row["program_id"], row["claim_id"]), ("", ""))
        sample.append({
            "program_id": row["program_id"], "claim_id": row["claim_id"],
            "line": row["line"], "source_snippet": snippet,
            "claim_text": row["claim_text"],
            "rejection_reason": f"{row['gate_rule']} {row['gate_detail']}".strip(),
            "human_label": label, "human_note": comment,
            **{k: v for k, v in row.items() if k.startswith(("dynamic_", "AI_"))},
        })
    write_csv(path, sample)
    return rows, breakdown, sample


# --- Figures -----------------------------------------------------------------


def figures(distribution, location_rows, out: Path) -> bool:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed: figures skipped", file=sys.stderr)
        return False
    ink, muted = "#191919", "#666666"
    colors = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#6a4ce2")
    labels = ("Verified", "Refuted", "Unreachable", "Unsupported",
              "Translation error", "Unknown")
    rows = [r for r in distribution if r["view"] == "first_round"]
    figure, axis = plt.subplots(figsize=(9, 3.8), dpi=160)
    for y, row in enumerate(rows):
        left = 0.0
        for status, color, label in zip(STATUSES, colors, labels, strict=True):
            width = 100 * row[status] / row["steps"]
            axis.barh(y, width, left=left, color=color, edgecolor="white",
                      linewidth=1.2, height=0.62, label=label if y == 0 else None)
            if width >= 5:
                axis.text(left + width / 2, y, f"{width:.0f}", ha="center",
                          va="center", fontsize=8, color=ink)
            left += width
    axis.set_yticks(range(len(rows)),
                    [f"{r['category']} (n={r['steps']})" for r in rows])
    axis.invert_yaxis()
    axis.set_xlim(0, 100)
    axis.set_xlabel("% of LLM-proposed steps (first round)", color=muted)
    axis.set_title("Solver verdict on LLM reasoning steps", color=ink, loc="left")
    axis.legend(ncol=6, fontsize=7.5, frameon=False, loc="upper center",
                bbox_to_anchor=(0.42, -0.2))
    for side in ("top", "right"):
        axis.spines[side].set_visible(False)
    figure.tight_layout()
    figure.savefig(out / "fig1_step_verdicts.png", metadata={"Software": None})
    plt.close(figure)

    names = ("straight_line", "branch", "loop_header", "loop_body", "after_loop")
    chosen = {r["location"]: r for r in location_rows if r["category"] == "all"}
    names = [n for n in names if n in chosen]
    figure, axis = plt.subplots(figsize=(8, 3.6), dpi=160)
    for y, name in enumerate(names):
        r = chosen[name]
        k, n = r["COUNTEREXAMPLE"], r["steps"]
        low, high = wilson(k, n)
        rate = 100 * k / n
        both = float(r["refuted_or_falsified_pct_of_all"])
        axis.barh(y - 0.19, rate, height=0.34, color=colors[0],
                  label="Refuted by solver" if y == 0 else None)
        axis.barh(y + 0.19, both, height=0.34, color=colors[1],
                  label="Refuted, or 'verified' but falsified by execution"
                  if y == 0 else None)
        axis.errorbar(rate, y - 0.19, xerr=[[rate - 100 * low], [100 * high - rate]],
                      color=ink, linewidth=1, capsize=2)
        axis.text(max(100 * high, rate) + 1, y - 0.19, f"{rate:.0f}%", va="center",
                  fontsize=8, color=ink)
        axis.text(both + 1, y + 0.19, f"{both:.0f}%", va="center", fontsize=8,
                  color=ink)
    axis.set_yticks(range(len(names)),
                    [f"{n.replace('_', ' ')} (n={chosen[n]['steps']})" for n in names])
    axis.invert_yaxis()
    axis.set_xlabel("% of all steps at that location (bars: 95% Wilson interval)",
                    color=muted)
    axis.set_title("Where false reasoning steps sit", color=ink, loc="left")
    axis.legend(fontsize=7.5, frameon=False, loc="upper center",
                bbox_to_anchor=(0.4, -0.2), ncol=2)
    axis.set_xlim(0, max(float(chosen[n]["refuted_or_falsified_pct_of_all"])
                         for n in names) + 15)
    for side in ("top", "right"):
        axis.spines[side].set_visible(False)
    figure.tight_layout()
    figure.savefig(out / "fig2_false_steps_by_location.png",
                   metadata={"Software": None})
    plt.close(figure)
    return True


# --- Main --------------------------------------------------------------------


def run(out: Path, *, bench: Path = BENCH, dataset: Path = DATASET,
        crosscheck: bool = True, plots: bool = True) -> dict:
    resolved = out.resolve()
    for protected in (bench.resolve(), dataset.resolve()):
        if resolved == protected or protected in resolved.parents:
            raise ValueError(f"refusing to write inside {protected}")
    out.mkdir(parents=True, exist_ok=True)
    runs, programs, verdicts = load(bench, dataset)
    for r in runs:
        text = (dataset / r["program_id"]).read_text(encoding="utf-8")
        if text.replace("\r\n", "\n") != r["source_text"].replace("\r\n", "\n"):
            raise ValueError(f"log source differs from dataset: {r['program_id']}")
    steps = build_steps(runs, programs)

    soundness = soundness_check(steps)
    distribution, rates, triviality = rq1(steps)
    replay = replay_all(steps, crosscheck)
    timing, timing_summary = timing_check(steps)
    proxy, proxy_strata = proxy_join(steps, programs, verdicts)
    location_rows = locations(steps)
    cluster_rows = clustering(steps)
    fed_count, feedback_rows, refined = feedback_observational(steps, soundness)
    endorsement = same_call_endorsement(steps, programs)
    endorsement_summary = same_call_summary(endorsement)
    rejected, rejection_rows, sample = unsupported_audit(steps, out)

    sound_summary = []
    for status in ("VERIFIED", "UNREACHABLE", "UNKNOWN_TIMEOUT"):
        for route in sorted({r["proof_route"] for r in soundness
                             if r["pipeline_status"] == status}):
            part = [r for r in soundness
                    if r["pipeline_status"] == status and r["proof_route"] == route]
            c = Counter(r["outcome"] for r in part)
            sound_summary.append({
                "pipeline_status": status, "proof_route": route, "claims": len(part),
                "violation_found": c["violation_found"],
                "no_violation_found": c["no_violation_found"],
                "never_reached_or_evaluated": c["never_evaluated"]
                + c["never_reached_in_search"],
                "not_checkable": c["not_checkable"],
            })
    sound_location = []
    for location in sorted({r["location"] for r in soundness}):
        part = [r for r in soundness
                if r["location"] == location and r["pipeline_status"] == "VERIFIED"]
        if part:
            bad = [r for r in part if r["outcome"] == "violation_found"]
            sound_location.append({
                "location": location, "verified_claims": len(part),
                "violation_found": len(bad),
                "violated_only_after_first_visit": sum(
                    int(r["violating_visit"]) > 1 for r in bad),
            })

    replay_summary = []
    for (status, o, reason), n in sorted(Counter(
            (r["pipeline_status"], r["outcome"], r["reason"]) for r in replay).items()):
        total = sum(r["pipeline_status"] == status for r in replay)
        replay_summary.append({
            "pipeline_status": status, "outcome": o, "reason": reason,
            "claims": n, "of": total, "pct": pct(n, total)})
    demoted = [r for r in replay if r["pipeline_status"] != "COUNTEREXAMPLE"]
    replay = [r for r in replay if r["pipeline_status"] == "COUNTEREXAMPLE"]

    public = [{k: v for k, v in s.items() if not k.startswith("_")}
              | {"verified_but_falsified_by_execution": "yes" if s["_falsified"] else "",
                 "undecided_but_falsified_by_execution":
                 "yes" if s["_falsified_unknown"] else ""}
              for s in steps]
    tables = {
        "claims": public,
        "rq1_status_distribution": distribution,
        "rq1_error_rates": rates,
        "rq1_triviality": triviality,
        "auditor_soundness_claims": soundness,
        "auditor_soundness_summary": sound_summary,
        "auditor_soundness_by_location": sound_location,
        "counterexample_replay": replay,
        "counterexample_replay_demoted": demoted,
        "refuted_timing_check": timing,
        "refuted_timing_summary": timing_summary,
        "counterexample_replay_summary": replay_summary,
        "rq2_rq3_cross_run_proxy": proxy,
        "rq2_rq3_proxy_by_category": proxy_strata,
        "rq3_location": location_rows,
        "rq3_program_clustering": cluster_rows,
        "per_round_feedback_resolution": feedback_rows,
        "per_round_refined_claims": refined,
        "same_call_assert_restatements": endorsement,
        "rq2_rq3_same_call_exploratory": endorsement_summary,
        "unsupported_all": rejected,
        "unsupported_reasons": rejection_rows,
    }
    for name, rows in tables.items():
        write_csv(out / f"{name}.csv", rows)

    primary = next(r for r in proxy if r["primary"] == "yes")
    headline = [r for r in proxy if r["population"] == "non_unreachable_220"
                and r["predictor"] == "false_step_excl_assert_restatements"]
    sections = [
        "# Reasoning audit tables (generated by tools/analyze_reasoning_audit.py)\n",
        "## RQ1 step verdicts\n", markdown([
            dict(r) for r in distribution]),
        "## RQ1 step error rate (all categories)\n",
        markdown([r for r in rates if r["category"] == "all"]),
        "## RQ1 step error rate per category (all steps in the claim set)\n",
        markdown([r for r in rates if r["claim_set"] == "all_steps"
                  and r["category"] != "all"]),
        "## Trivial steps\n", markdown(triviality),
        "## RQ2 / RQ3 CROSS-RUN PROXY (steps and verdict are different generations)\n",
        "Headline specification, all six LLM-only baselines (primary = "
        f"{PRIMARY_BASELINE}):\n\n", markdown(headline),
        "All specifications for the primary baseline:\n\n",
        markdown([r for r in proxy if r["baseline"] == PRIMARY_BASELINE]),
        "## RQ2 / RQ3 same-call signal, EXPLORATORY (assert restated on its line)\n",
        markdown(endorsement_summary),
        "## RQ3 location\n", markdown(location_rows),
        "## RQ3 per-program clustering\n", markdown(cluster_rows),
        "## Counterexample replay\n", markdown(replay_summary),
        "## Refuted steps re-read as post-state claims (sensitivity)\n",
        markdown(timing_summary),
        "## Execution search against accepted and undecided steps\n",
        markdown(sound_summary),
        "\n", markdown(sound_location),
        "## Feedback loop, as far as the log shows\n", markdown(feedback_rows),
        "## UNSUPPORTED rejection rules (judgements are AI preliminary)\n",
        markdown(rejection_rows),
    ]
    (out / "tables.md").write_text("\n".join(sections), encoding="utf-8", newline="\n")

    ce = Counter(r["outcome"] for r in replay)
    summary = {
        "steps": len(steps),
        "first_round": dict(sorted(Counter(
            s["first_round_status"] for s in steps).items())),
        "final": dict(sorted(Counter(s["final_status"] for s in steps).items())),
        "falsified_first_round_verified": sum(s["_falsified"] for s in steps),
        "falsified_undecided": sum(s["_falsified_unknown"] for s in steps),
        "tautologies": sum(s["triviality"] == "tautology" for s in steps),
        "initial_value_copies": sum(
            s["triviality"] == "initial_value_copy" for s in steps),
        "replay": dict(sorted(ce.items())),
        "replay_total": len(replay),
        "replay_demoted": dict(sorted(Counter(r["outcome"] for r in demoted).items())),
        "replay_crosscheck": dict(sorted(Counter(
            r.get("pipeline_replay_rerun", "off") for r in replay).items())),
        "refuted_timing": timing_summary[0],
        "same_call_exploratory": endorsement_summary,
        "assert_restatement_detail": {
            truth: {
                "programs": len(part),
                "restated_claim_status": dict(sorted(Counter(
                    r["restated_claim_status"] for r in part).items())),
                "with_another_refuted_step": sum(
                    r["other_steps_refuted"] > 0 for r in part),
            }
            for truth in ("VERIFIED", "COUNTEREXAMPLE")
            for part in [[r for r in endorsement if r["ground_truth"] == truth]]
        },
        "repaired_tautology_or_falsified": sum(
            r["refined_is_tautology"] == "yes"
            or r["execution_search"] == "violation_found" for r in refined),
        "fed_back_steps": fed_count,
        "repaired_steps": len(refined),
        "repaired_tautologies": sum(r["refined_is_tautology"] == "yes" for r in refined),
        "repaired_falsified": sum(
            r["execution_search"] == "violation_found" for r in refined),
        "repaired_with_or": sum(r["refined_contains_or"] == "yes" for r in refined),
        "repaired_fail_gate": sum(
            r["refined_would_pass_anchor_gate"] != "yes" for r in refined),
        "unsupported": len(rejected),
        "unsupported_sample": len(sample),
        "assert_restatement_programs": len(endorsement),
        "assert_restatement_by_truth": dict(sorted(Counter(
            r["ground_truth"] for r in endorsement).items())),
        "primary_proxy": primary,
        "seed": SEED,
    }
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    if plots:
        figures(distribution, location_rows, out)
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--no-crosscheck", action="store_true",
                        help="skip re-running the pipeline's own replay subprocess")
    parser.add_argument("--no-figures", action="store_true")
    args = parser.parse_args(argv)
    summary = run(args.out, crosscheck=not args.no_crosscheck,
                  plots=not args.no_figures)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
