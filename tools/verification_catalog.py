"""Trusted demo catalogue and fresh verification of frozen, aligned LLM claims.

This adapter does not change the verifier or the original benchmark artifacts.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
from functools import cache
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tools/verification_web/demo-cases.json"
PROFILES = ROOT / "tools/demo_data/profiles.json"
PREDICTIONS = ROOT / "benchmarks/behavior_250/predictions/proposed.json"
ROW_INPUTS = {"sentence", "initial_expression", "line", "property", "expression", "nli", "nli_pass",
              "alternate_nli", "alternate_nli_pass", "expected_guard_negation", "anchor_source",
              "unsupported_reason", "repaired", "back_translation", "alternate_back_translation"}


def digest(value):
    raw = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def frozen_input(program):
    return {"program": program["program"], "strict_alignment": program.get("strict_alignment", False),
            "blind": copy.deepcopy(program.get("blind", {})),
            "rows": {key: {k: copy.deepcopy(v) for k, v in row.items() if k in ROW_INPUTS}
                     for key, row in program["rows"].items()}}


@cache
def prediction_data():
    return json.loads(PREDICTIONS.read_text(encoding="utf-8"))


@cache
def manifest():
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if data["predictions_sha256"] != digest(prediction_data()):
        raise ValueError("Hồ sơ nhận xét đã thay đổi. Cần tạo lại danh mục demo.")
    ids = [c["case_id"] for c in data["cases"]]
    if len(ids) != len(set(ids)):
        raise ValueError("Trùng định danh ví dụ.")
    for case in data["cases"]:
        path = (ROOT / "dataset_250" / case["program_id"]).resolve()
        if not path.is_relative_to((ROOT / "dataset_250").resolve()):
            raise ValueError("Nguồn demo không hợp lệ.")
        if digest(path.read_text(encoding="utf-8").encode()) != case["source_sha256"]:
            raise ValueError("Mã nguồn đã thay đổi. Cần tạo lại hồ sơ demo.")
        program = prediction_data()["programs"][case["program_id"]]
        if digest(frozen_input(program)) != case["input_sha256"]:
            raise ValueError("Nhận xét không khớp hồ sơ đã duyệt.")
    return data


def trusted_case(case_id, claim_id=None):
    if not isinstance(case_id, str):
        raise ValueError("Chọn một ví dụ hợp lệ trong danh mục.")
    case = next((c for c in manifest()["cases"] if c["case_id"] == case_id), None)
    if case is None or (claim_id is not None and (not isinstance(claim_id, str) or claim_id not in case["claims"])):
        raise ValueError("Ví dụ hoặc nhận xét không thuộc danh mục đã duyệt.")
    return case


@cache
def catalog_samples():
    data = manifest()
    profiles = json.loads(PROFILES.read_text(encoding="utf-8"))
    if profiles["manifest_sha256"] != digest(data):
        raise ValueError("Hồ sơ xem lại không khớp danh mục demo.")
    samples = []
    for case in data["cases"]:
        result = profiles["results"][case["case_id"]]
        samples.append({**case, "id": case["program_id"], "title": case["title_vi"],
                        "source": (ROOT / "dataset_250" / case["program_id"]).read_text(encoding="utf-8"),
                        "result": result})
    return samples


def verify_saved(case_id, claim_id=None, emit=None, *, building=False):
    # Imports stay inside the adapter to keep the local HTTP server compatible.
    from astverifier.core.invariants import LoopInvariantGenerator
    from run_cot_pilot import score
    from verification_app import behavior_claims, parse_program
    from verification_timeline import Timeline

    case = trusted_case(case_id, claim_id)
    source = (ROOT / "dataset_250" / case["program_id"]).read_text(encoding="utf-8")
    params = parse_program(source)
    data = frozen_input(prediction_data()["programs"][case["program_id"]])
    if claim_id is not None:
        data["rows"] = {claim_id: data["rows"][claim_id]}
    timeline = Timeline(emit)
    start = perf_counter()
    timeline.add(type="run_started", status="running", data={"mode": "verify_saved", "case_id": case_id,
                 "domain": [-12, 12], "label": "Kiểm tra nhận xét AI đã lưu / Checking a saved AI claim"})
    timeline.add(stage="prepare", data={"label": "Mã nguồn và hồ sơ khớp / Source and profile match"})
    timeline.add(stage="claims", status="skipped", data={"label": "Dùng bản đối chiếu nghĩa đã lưu; không gọi LLM / Reusing saved alignment; no LLM call"})
    claims = []
    invariants = LoopInvariantGenerator(use_llm=False)
    for key, row in data["rows"].items():
        timeline.add(type="claim_candidate", stage="claims", claim_id=key,
                     data={"sentence": row["sentence"], "expression": row.get("expression"), "proposed_line": row.get("line")})

        def observe(event):
            if event["type"] == "claim_candidate":
                event = {**event, "data": {**event["data"], "sentence": row["sentence"]}}
            timeline.add(**event)

        single = {**data, "rows": {key: row}}
        score(single, source=source, loop_target_invariants=True, invariant_generator=invariants, on_event=observe)
        claim = behavior_claims(single, params)[0]
        claim["sentence_vi"] = case["claims"][key]["vi"]
        timeline.evidence(source, claim)
        timeline.add(type="claim_final", stage="conclusion", claim_id=key, data=claim)
        claims.append(claim)
    return {"mode": "saved" if building else "verify_saved", "case_id": case_id,
            "model": prediction_data()["model"], "domain": [-12, 12],
            "elapsed_seconds": round(perf_counter() - start, 3), "claims": claims, "events": timeline.events,
            "provenance": "Hồ sơ kiểm chứng đã lưu / Saved verification" if building else "Nhận xét AI đã lưu · Kiểm chứng vừa chạy / Saved AI claim · Fresh verification",
            "source_info": {"alignment": "saved_single_judge", "llm_called": False,
                            "verification": "saved" if building else "fresh", "source_sha256": case["source_sha256"],
                            "input_sha256": case["input_sha256"], "profile_created_at": manifest()["created_at"]}}


def predicate_facts(expression, values):
    """Evaluate a tiny display-only AST subset; never execute source or use eval."""
    import operator
    arithmetic = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
                  ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}
    comparisons = {ast.Eq: (operator.eq, "="), ast.NotEq: (operator.ne, "≠"), ast.Lt: (operator.lt, "<"),
                   ast.LtE: (operator.le, "≤"), ast.Gt: (operator.gt, ">"), ast.GtE: (operator.ge, "≥")}

    def evaluate(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, bool):
            return node.value
        if isinstance(node, ast.Name) and type(values.get(node.id)) in (int, bool):
            return values[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -evaluate(node.operand)
        if isinstance(node, ast.BinOp) and type(node.op) in arithmetic:
            return arithmetic[type(node.op)](evaluate(node.left), evaluate(node.right))
        raise ValueError("Unsupported display operand")

    try:
        tree = ast.parse(expression or "", mode="eval")
        if len(list(ast.walk(tree))) > 150:
            return []
        facts = []
        ordered = sorted((node for node in ast.walk(tree) if isinstance(node, ast.Compare)),
                         key=lambda node: (node.lineno, node.col_offset))
        for node in ordered:
            if len(node.ops) != 1 or type(node.ops[0]) not in comparisons:
                continue
            left, right = evaluate(node.left), evaluate(node.comparators[0])
            op, symbol = comparisons[type(node.ops[0])]
            facts.append({"expression": ast.unparse(node), "left": left, "right": right,
                          "operator": symbol, "holds": bool(op(left, right))})
        return facts[:6]
    except (SyntaxError, ValueError, ArithmeticError, TypeError, RecursionError):
        return []
