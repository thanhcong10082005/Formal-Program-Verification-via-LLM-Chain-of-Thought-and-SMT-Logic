"""Roundtrip SMT claim front-end adapter; trusted program semantics stay in scoped_ir.

Paper: https://arxiv.org/html/2604.25031v3
The LLM supplies Boolean SMT terms only, not code semantics or declarations.
Roundtrip equivalence is distinct from truth against the actual program.
"""

from __future__ import annotations

import ast
import json
import re
from collections import defaultdict

import z3

from .claim_ir import symbol_sorts
from .scoped_ir import compile_obligation

METADATA = (
    "kind",
    "line",
    "phase",
    "end_line",
    "controller_line",
    "controller_kind",
    "branch",
    "effect",
    "statement_kind",
)


def declarations(source):
    sorts = symbol_sorts(source)
    return {
        **{k: str(v) for k, v in sorts.items()},
        **{"pre__" + k: str(v) for k, v in sorts.items()},
    }


def parse_term(text, source):
    if not isinstance(text, str) or len(text) > 16000:
        raise ValueError("Expected bounded SMT Boolean term")
    if any(c in text for c in (";", "|", '"')) or re.search(
        r"\(\s*(?:assert|declare[^\s()]*|define[^\s()]*|check-sat|get-[^\s()]*|set-[^\s()]*|push|pop|reset|exit|echo)\b",
        text,
    ):
        raise ValueError("SMT commands/comments/quoted symbols are forbidden")
    # Reject commands/quantifiers/undeclared functions, never run an SMT script.
    decls = {
        k: z3.Int(k) if v == "int" else z3.Bool(k)
        for k, v in declarations(source).items()
    }
    try:
        parsed = z3.parse_smt2_string("(assert " + text + ")", decls=decls)
    except z3.Z3Exception as exc:
        raise ValueError("Invalid SMT term: " + str(exc)[:350]) from exc
    if len(parsed) != 1 or not z3.is_bool(parsed[0]):
        raise ValueError("Expected exactly one Boolean term, no SMT commands")
    term = parsed[0]

    def validate(n, depth=0):
        if depth > 32 or z3.is_quantifier(n):
            raise ValueError(
                "Quantifier/depth outside supported scalar claim interface"
            )
        if z3.is_app(n):
            if n.decl().kind() == z3.Z3_OP_UNINTERPRETED and (
                n.num_args() or str(n) not in decls
            ):
                raise ValueError("Undeclared SMT symbol/function")
            for child in n.children():
                validate(child, depth + 1)

    validate(term)
    return term


def expand_integer_ite(term, budget=20):
    if budget <= 0:
        raise ValueError("Integer ite expansion exceeds budget")

    def find(n):
        if z3.is_app_of(n, z3.Z3_OP_ITE) and not z3.is_bool(n):
            return n
        for child in n.children():
            found = find(child)
            if found is not None:
                return found
        return None

    ite = find(term)
    if ite is None:
        return term
    c, a, b = ite.children()
    return z3.Or(
        z3.And(c, expand_integer_ite(z3.substitute(term, (ite, a)), budget - 1)),
        z3.And(
            z3.Not(c), expand_integer_ite(z3.substitute(term, (ite, b)), budget - 1)
        ),
    )


def to_tree(term):
    if z3.is_true(term):
        return True
    if z3.is_false(term):
        return False
    if z3.is_int_value(term):
        return term.as_long()
    if z3.is_const(term) and term.decl().kind() == z3.Z3_OP_UNINTERPRETED:
        name = str(term)
        return ["pre", name[5:]] if name.startswith("pre__") else name
    op = term.decl().kind()
    args = [to_tree(c) for c in term.children()]
    mapping = {
        z3.Z3_OP_EQ: "eq",
        z3.Z3_OP_LT: "lt",
        z3.Z3_OP_LE: "le",
        z3.Z3_OP_GT: "gt",
        z3.Z3_OP_GE: "ge",
        z3.Z3_OP_NOT: "not",
        z3.Z3_OP_AND: "and",
        z3.Z3_OP_OR: "or",
        z3.Z3_OP_IMPLIES: "implies",
        z3.Z3_OP_UMINUS: "neg",
        z3.Z3_OP_IDIV: "div",
        z3.Z3_OP_MOD: "mod",
    }
    if op in (z3.Z3_OP_ADD, z3.Z3_OP_MUL, z3.Z3_OP_SUB):
        name = {z3.Z3_OP_ADD: "add", z3.Z3_OP_MUL: "mul", z3.Z3_OP_SUB: "sub"}[op]
        if len(args) == 1:
            return ["neg", args[0]] if name == "sub" else args[0]
        out = [name, args[0], args[1]]
        for a in args[2:]:
            out = [name, out, a]
        return out
    if op == z3.Z3_OP_DISTINCT:
        return (
            ["and", *[["ne", a, b] for i, a in enumerate(args) for b in args[i + 1 :]]]
            if len(args) > 2
            else ["ne", *args]
        )
    if op == z3.Z3_OP_ITE:
        cond, a, b = args
        if z3.is_bool(term):
            return ["or", ["and", cond, a], ["and", ["not", cond], b]]
        # Integer ITE is deliberately not approximated by a different arithmetic term.
        raise ValueError("Integer ite outside existing trusted predicate compiler")
    if op not in mapping:
        raise ValueError("Unsupported SMT operator: " + str(term.decl()))
    if op in (z3.Z3_OP_AND, z3.Z3_OP_OR) and len(args) == 1:
        return args[0]
    return [mapping[op], *args]


def compile_formalization(source, payload, spans):
    if not isinstance(payload, dict) or set(payload) - {
        "claims",
        "unsupported",
        "coverage_complete",
    }:
        raise ValueError("Expected claims/unsupported/coverage_complete object")
    if type(payload.get("coverage_complete")) is not bool or not isinstance(
        payload.get("unsupported"), list
    ):
        raise ValueError(
            "SCHEMA: top-level requires claims:list, unsupported:list, coverage_complete:Boolean. Missing fields are malformed output, not an abstention."
        )
    if payload["unsupported"]:
        raise ValueError("WHOLE_COT_UNSUPPORTED: " + str(payload["unsupported"])[:450])
    if payload["coverage_complete"] is not True:
        raise ValueError(
            "SCHEMA: incomplete coverage needs explicit unsupported reasons, never silently drop clauses."
        )
    diagnostics = []
    for index, raw in enumerate(payload.get("claims", [])):
        if not isinstance(raw, dict):
            diagnostics.append(f"claim {index}: expected object")
            continue
        if raw.get("span_id") not in spans:
            diagnostics.append(
                f"claim {index}: span_id must be a paragraph ID string in {list(spans)}, not a source line number"
            )
        if raw.get("phase") not in ("PRE", "POST"):
            diagnostics.append(f"claim {index}: explicit phase PRE/POST required")
        try:
            parse_term(raw.get("formula"), source)
        except ValueError as exc:
            diagnostics.append(
                f"claim {index}: raw SMT prefix Boolean term required ({exc}); no Python/English/infix equality"
            )
    if diagnostics:
        raise ValueError("SCHEMA_OR_SMT: " + "; ".join(diagnostics)[:3000])
    claims = payload.get("claims")
    if not isinstance(claims, list) or not claims or len(claims) > 100:
        raise ValueError("Expected 1..100 claims for entire CoT")
    seen = set()
    covered = set()
    compiled = []
    for raw in claims:
        if not isinstance(raw, dict) or set(raw) - set(METADATA) - {
            "id",
            "span_id",
            "formula",
            "assumption",
        }:
            raise ValueError("Unexpected claim fields")
        if raw.get("id") in seen or not isinstance(raw.get("id"), str):
            raise ValueError("Claim IDs must be unique strings")
        seen.add(raw["id"])
        if raw.get("span_id") not in spans:
            raise ValueError("Missing exact frozen span ID")
        covered.add(raw["span_id"])
        if type(raw.get("line")) is not int:
            raise ValueError("Integer line required")
        term = parse_term(raw.get("formula"), source)
        assumption = (
            parse_term(raw["assumption"], source)
            if raw.get("assumption") is not None
            else None
        )
        if raw.get("kind") == "UNREACHABLE" and not z3.is_false(term):
            raise ValueError(
                "UNREACHABLE must carry false, never silently overwrite formula"
            )
        data = {k: raw[k] for k in METADATA if k in raw}
        data.update(
            evidence=spans[raw["span_id"]], predicate=to_tree(expand_integer_ite(term))
        )
        if assumption is not None:
            data["assumption"] = to_tree(expand_integer_ite(assumption))
        try:
            o = compile_obligation(source, data)
        except (StopIteration, ValueError, TypeError) as exc:
            raise ValueError("GROUNDING_OR_COMPILE: " + str(exc)) from exc
        compiled.append(
            {"raw": raw, "term": term, "assumption": assumption, "compiled": o}
        )
    if covered != set(spans):
        raise ValueError("Not every nonempty paragraph is represented")
    return compiled


def equivalent(source, first, second):
    def groups(items):
        out = defaultdict(list)
        for item in items:
            raw = item["raw"]
            # Assumption is part of scoped speech act, not just a material implication.
            a = item["assumption"]
            key = json.dumps(
                {
                    **{k: raw.get(k) for k in METADATA},
                    "assumption": a.sexpr() if a is not None else None,
                },
                sort_keys=True,
            )
            out[key].append(item["term"])
        return out

    a, b = groups(first), groups(second)
    if set(a) != set(b):
        return {
            "status": "SAT",
            "reason": "Different program point/phase/kind/control/assumption scopes",
        }
    diffs = [z3.Xor(z3.And(a[k]), z3.And(b[k])) for k in a]
    solver = z3.Solver()
    solver.set(timeout=5000)
    # Fidelity check deliberately excludes code transition/invariant constraints.
    args = ast.parse(source).body[0].args.args
    for arg in args:
        var = z3.Int(arg.arg)
        solver.add(var >= -12, var <= 12)
    solver.add(z3.Or(diffs))
    result = solver.check()
    return {
        "status": str(result).upper(),
        "counterexample": str(solver.model()) if result == z3.sat else None,
        "reason": solver.reason_unknown() if result == z3.unknown else None,
    }
