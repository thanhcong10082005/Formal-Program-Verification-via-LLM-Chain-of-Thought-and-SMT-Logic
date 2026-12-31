"""Serve the local verification workbench."""

from __future__ import annotations

import argparse
import ast
import json
import os
from contextlib import suppress
from functools import cache
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from time import perf_counter, monotonic
from verification_timeline import Timeline, error_event, terminal_event
from verification_failures import ModelResponseError, RUN_BUDGET_SECONDS, failure_event

from run_cot_pilot import (
    JOINT_GENERATION_STAGE,
    MODEL,
    ROOT,
    confirmed_status,
    gather,
    integer_bounds,
    load_dotenv,
    make_model_client,
    score,
)

from astverifier.core.invariants import LoopInvariantGenerator
from astverifier.core.pipeline import run_pipeline
from astverifier.shared.expressions import (
    ALLOWED_BINOPS,
    ALLOWED_BOOLOPS,
    ALLOWED_BUILTINS,
    ALLOWED_COMPARATORS,
    ALLOWED_EXPR_TYPES,
    ALLOWED_UNARYOPS,
)

WEB = Path(__file__).with_name("verification_web")
STATIC = {
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/timeline.js": ("timeline.js", "text/javascript"),
    "/presentation.js": ("presentation.js", "text/javascript"),
    "/styles.css": ("styles.css", "text/css"),
}
SAMPLES = {
    "unreachable/p0020.py": "Điều kiện rẽ nhánh",
    "loops/p0120.py": "Trạng thái trong vòng lặp",
    "arithmetic/p0029.py": "Phép chia nguyên",
}
MAX_SOURCE = 12_000
MAX_REQUEST = 128_000
ANALYSIS_LOCK = Lock()
STATEMENTS = (
    ast.Assign,
    ast.AugAssign,
    ast.If,
    ast.While,
    ast.For,
    ast.Assert,
    ast.Return,
    ast.Break,
    ast.Continue,
    ast.Pass,
)
SUPPORTED_NODES = (
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Load,
    ast.Store,
    *STATEMENTS,
    *ALLOWED_EXPR_TYPES,
    *ALLOWED_BINOPS,
    *ALLOWED_BOOLOPS,
    *ALLOWED_COMPARATORS,
    *ALLOWED_UNARYOPS,
)


def parse_program(source):
    if not isinstance(source, str) or not source.strip() or len(source) > MAX_SOURCE:
        raise ValueError(f"Nhập mã Python từ 1 đến {MAX_SOURCE:,} ký tự.")
    try:
        tree = ast.parse(source)
        compile(tree, "<editor>", "exec")
    except SyntaxError as exc:
        raise ValueError(f"Lỗi cú pháp ở dòng {exc.lineno}. {exc.msg}") from exc

    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise ValueError("Nhập đúng một hàm Python ở cấp mô-đun.")
    function = tree.body[0]
    args = function.args
    def supported_annotation(annotation):
        return annotation is None or isinstance(annotation, ast.Name) and annotation.id == "int"

    if (
        function.decorator_list
        or not supported_annotation(function.returns)
        or getattr(function, "type_params", ())
        or args.posonlyargs
        or args.kwonlyargs
        or args.vararg
        or args.kwarg
        or args.defaults
        or any(not supported_annotation(arg.annotation) for arg in args.args)
        or function.name in ALLOWED_BUILTINS
    ):
        raise ValueError(
            "Dùng hàm Python đơn giản với tham số nguyên và không có giá trị mặc định."
        )

    nodes = list(ast.walk(tree))
    if len(nodes) > 800:
        raise ValueError("Chương trình vượt quá kích thước hỗ trợ của bản demo.")
    for node in nodes:
        if not isinstance(node, SUPPORTED_NODES) or (
            isinstance(node, ast.FunctionDef) and node is not function
        ):
            raise ValueError(
                f"Cú pháp chưa được hỗ trợ ở dòng {getattr(node, 'lineno', '?')} "
                f"({type(node).__name__})."
            )
        if isinstance(node, ast.Call) and (
            not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_BUILTINS
        ):
            raise ValueError(f"Lời gọi hàm ở dòng {node.lineno} nằm ngoài tập hỗ trợ.")
        name = getattr(node, "id", getattr(node, "arg", getattr(node, "name", "")))
        if name == "locals" or name.startswith("__"):
            raise ValueError(f"Tên {name!r} nằm ngoài tập hỗ trợ.")
    return [arg.arg for arg in args.args]


def evidence(predicate, concrete, parameters):
    if concrete:
        return {
            "method": "concrete",
            "inputs": concrete["input"],
            "state": concrete.get("state"),
            "visit": concrete.get("visit"),
        }
    counterexample = predicate.get("counterexample") or {}
    if counterexample.get("replay_verdict") is not True:
        return None
    model = counterexample["z3_model"]
    return {
        "method": "replay",
        "inputs": {name: model[name] for name in parameters if name in model},
        "state": counterexample.get("replay_failing_state"),
        "visit": counterexample.get("replay_iteration_count"),
    }


def claim_view(key, sentence, expression, verdict, predicate, parameters, **extra):
    anchor = predicate.get("anchor") or {}
    if verdict == "UNDECIDED" and predicate.get("status") == "UNREACHABLE":
        verdict = "UNREACHABLE"
    return {
        "id": key,
        "sentence": sentence,
        "expression": expression,
        "verdict": verdict,
        "solver_status": predicate.get("status"),
        "reason": predicate.get("reason"),
        "node_ids": anchor.get("node_ids", []),
        "anchor_lines": anchor.get("source_lines", [])
        if anchor.get("has_grounding")
        else [],
        "witness": evidence(predicate, extra.pop("concrete", None), parameters),
        **extra,
    }


def behavior_claims(data, parameters):
    claims = []
    for key, row in data["rows"].items():
        alternate = "alternate_predicate" in row or (
            row.get("alternate_nli_pass") and not row.get("nli_pass")
        )
        predicate = row.get("alternate_predicate" if alternate else "predicate") or {}
        expression = row.get("blind_expression" if alternate else "expression")
        if expression is None:
            expression = (
                data.get("blind", {}).get(key)
                if alternate
                else row.get("initial_expression")
            )
        judgment = row.get("alternate_nli" if alternate else "nli") or {}
        aligned = row.get("alternate_nli_pass" if alternate else "nli_pass")
        claims.append(
            claim_view(
                key,
                row["sentence"],
                expression,
                row.get("text_with_fix", "UNDECIDED"),
                predicate,
                parameters,
                proposed_line=row.get("line"),
                aligned=aligned,
                alignment_reason=judgment.get("reason"),
                unsupported_reason=row.get("unsupported_reason"),
                concrete=row.get("concrete_witness"),
            )
        )
    return claims


@cache
def saved_samples():
    path = ROOT / "benchmarks/behavior_250/predictions/proposed.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    samples = []
    for program, title in SAMPLES.items():
        source = (ROOT / "dataset_250" / program).read_text(encoding="utf-8")
        params = [arg.arg for arg in ast.parse(source).body[0].args.args]
        claims = behavior_claims(data["programs"][program], params)
        timeline = Timeline()
        timeline.add(type="run_started", data={"mode": "saved", "label": "Hồ sơ đã lưu; không có lịch sử truy vấn Z3/LLM của lượt gốc."})
        for claim in claims:
            timeline.add(type="claim_candidate", stage="claims", claim_id=claim["id"], data=claim)
            timeline.add(type="anchor", stage="anchor", claim_id=claim["id"],
                         data={"line": next(iter(claim["anchor_lines"]), None), "node_id": next(iter(claim["node_ids"]), None),
                               "label": "Điểm neo trong hồ sơ đã lưu"})
            timeline.evidence(source, claim)
            timeline.add(type="claim_final", stage="conclusion", claim_id=claim["id"], data=claim)
        samples.append(
            {
                "id": program,
                "title": title,
                "source": source,
                "result": {
                    "mode": "saved",
                    "model": data["model"],
                    "domain": data["input_domain"],
                    "claims": claims,
                    "events": timeline.events,
                    "provenance": "Hồ sơ đã lưu, judge đơn. Trace được tái chạy bằng CPython từ witness; không có lịch sử truy vấn của lượt gốc.",
                },
            }
        )
    return samples


@cache
def configured_client():
    url = os.environ.get("TOKENLAB_BASE_URL")
    key = os.environ.get("TOKENLAB_API_KEY")
    if url and key:
        return make_model_client(MODEL, url, key, rpm=10,
                                 profile={"max_tokens": 1800, "timeout": 65, "max_retries": 1})
    return None


STAGE_LABELS = {
    JOINT_GENERATION_STAGE: "LLM sinh claim và biểu thức Python",
    "repair": "Sửa cú pháp biểu thức",
    "reverse": "Dịch ngược biểu thức thành mô tả",
    "strict_nli": "Đối chiếu ngữ nghĩa",
    "strict_blind_translation": "Dịch lại các claim cần kiểm tra thêm",
    "strict_alternate_reverse": "Dịch ngược biểu thức mới",
    "strict_alternate_nli": "Đối chiếu lại ngữ nghĩa",
}


def analyze(source, mode, client, emit=None):
    timeline = Timeline(emit)

    def progress(**event):
        timeline.add(data={"label": event.get("step", "")}, **event)

    timeline.add(type="run_started", status="running", data={"mode": mode, "domain": [-12, 12], "label": "Kiểm tra cú pháp và dựng AST"})
    params = parse_program(source)
    timeline.add(stage="prepare", data={"label": "Cú pháp hợp lệ; miền số nguyên [-12, 12]"})
    start = perf_counter()
    invariants = LoopInvariantGenerator(use_llm=False)
    if mode == "live":
        if hasattr(client, "with_deadline"):
            client = client.with_deadline(monotonic() + RUN_BUDGET_SECONDS)
        def llm_stage(name):
            timeline.add(stage=name, status="running", step=STAGE_LABELS[name], data={"label": STAGE_LABELS[name]})

        try:
            data = gather(
                client,
                "editor.py",
                None,
                source=source,
                joint_cot=True,
                on_stage=llm_stage,
                on_stage_end=lambda name, status: timeline.add(stage=name, status=status, data={"label": STAGE_LABELS[name]}),
                on_generated=lambda texts: timeline.add(type="sentences", stage="claims", sentences=texts, data={"sentences": texts}),
            )
        except ValueError as exc:
            raise ModelResponseError("Invalid generated claims") from exc
        if data["stage_errors"]:
            timeline.add(stage="claims", status="failed", data={"label": "LLM chưa hoàn tất tất cả các bước"})
            raise ModelResponseError("The model did not complete all requested stages.")
        claims = []
        rows = data["rows"]
        for index, (key, row) in enumerate(rows.items(), 1):
            progress(step=f"Kiểm chứng claim {index}/{len(rows)}")
            timeline.add(type="claim_candidate", stage="claims", claim_id=key,
                         data={"sentence": row["sentence"], "expression": row.get("expression"), "proposed_line": row.get("line")})

            def observe(event):
                if event["type"] == "claim_candidate":
                    event = {**event, "data": {**event["data"], "sentence": row["sentence"]}}
                timeline.add(**event)

            single = {**data, "rows": {key: row}}
            score(
                single,
                source=source,
                loop_target_invariants=True,
                invariant_generator=invariants,
                on_event=observe,
            )
            claims.extend(behavior_claims(single, params))
            # The sentence in the pilot row is authoritative; core sees only predicates.
            timeline.add(type="claim_candidate", stage="claims", claim_id=key, data=claims[-1])
            timeline.evidence(source, claims[-1])
            timeline.add(type="claim_final", stage="conclusion", claim_id=key, data=claims[-1], claim=claims[-1])
    else:
        timeline.add(stage="claims", status="skipped", data={"label": "Lấy phát biểu từ assert; không gọi LLM"})
        result = run_pipeline(
            source,
            program_id="editor.py",
            do_replay=True,
            enable_feedback=False,
            precondition=integer_bounds(params) or "True",
            invariant_generator=invariants,
            on_event=lambda event: timeline.add(**event),
        )
        if result.rejected_by_subset:
            raise ValueError(result.subset_rejection_reason)
        claims = []
        for item in result.claim_results:
            predicate = item.model_dump(mode="json")
            line = next(iter(item.anchor.source_lines), None)
            claims.append(
                claim_view(
                    item.claim_id,
                    f"assert {item.claim_text}",
                    item.claim_text,
                    confirmed_status(item),
                    predicate,
                    params,
                    proposed_line=line,
                )
            )
            timeline.evidence(source, claims[-1])
            timeline.add(type="claim_final", stage="conclusion", claim_id=item.claim_id, data=claims[-1], claim=claims[-1])
    return {
        "mode": mode,
        "model": MODEL if mode == "live" else None,
        "domain": [-12, 12],
        "elapsed_seconds": round(perf_counter() - start, 2),
        "claims": claims,
        "events": timeline.events,
        "provenance": ("MiniCPM trực tiếp; đối chiếu nghĩa bằng judge đơn, không dùng bỏ phiếu 2/3."
                       if mode == "live" else "Đọc assert trực tiếp từ mã; Z3 và CPython, không gọi LLM."),
    }


class AppHandler(BaseHTTPRequestHandler):
    def respond(self, body, content_type, status=HTTPStatus.OK):
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, payload, status=HTTPStatus.OK):
        self.respond(
            json.dumps(payload, ensure_ascii=False).encode(), "application/json", status
        )

    def check_host(self):
        port = self.server.server_port
        if self.headers.get("Host") in {f"localhost:{port}", f"127.0.0.1:{port}"}:
            return True
        self.json_response(
            {"error": "App chỉ phục vụ trên máy này."}, HTTPStatus.FORBIDDEN
        )
        return False

    def do_GET(self):
        if not self.check_host():
            return
        if self.path == "/api/demo":
            self.json_response(
                {
                    "samples": saved_samples(),
                    "live_available": configured_client() is not None,
                }
            )
        elif self.path in STATIC:
            filename, mime = STATIC[self.path]
            self.respond((WEB / filename).read_bytes(), mime)
        else:
            self.json_response(
                {"error": "Đường dẫn không tồn tại."}, HTTPStatus.NOT_FOUND
            )

    def do_POST(self):
        if not self.check_host():
            return
        if self.path != "/api/analyze":
            self.json_response(
                {"error": "Đường dẫn không tồn tại."}, HTTPStatus.NOT_FOUND
            )
            return
        if self.headers.get_content_type() != "application/json":
            self.json_response(
                {"error": "Yêu cầu phải ở dạng JSON."},
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
            )
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= MAX_REQUEST:
                raise ValueError("Kích thước yêu cầu không hợp lệ.")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict) or payload.get("mode") not in (
                "live",
                "asserts",
            ):
                raise ValueError("Chế độ phân tích không hợp lệ.")
            mode = payload["mode"]
            client = configured_client() if mode == "live" else None
            if mode == "live" and client is None:
                raise ValueError(
                    "Cần TOKENLAB_BASE_URL và TOKENLAB_API_KEY để sinh claim trực tiếp."
                )
        except (ValueError, RecursionError) as exc:
            self.json_response({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        if not ANALYSIS_LOCK.acquire(blocking=False):
            self.json_response(
                {"error": "Một lượt phân tích đang chạy."}, HTTPStatus.CONFLICT
            )
            return
        try:
            self.run_analysis(payload.get("source"), mode, client)
        except (BrokenPipeError, ConnectionResetError):
            return
        finally:
            ANALYSIS_LOCK.release()

    def send_event(self, event):
        if "seq" in event:
            self._event_meta = event
        self.wfile.write((json.dumps(event, ensure_ascii=False) + "\n").encode())
        self.wfile.flush()

    def run_analysis(self, source, mode, client):
        self._event_meta = {}
        streaming = self.headers.get("Accept") == "application/x-ndjson"
        if streaming:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
        try:
            result = analyze(
                source, mode, client, self.send_event if streaming else None
            )
        except (BrokenPipeError, ConnectionResetError):
            raise
        except ValueError as exc:
            result = {"error": str(exc)}
            status = HTTPStatus.UNPROCESSABLE_ENTITY
        except Exception as exc:
            self.log_error("Analysis failed (%s)", type(exc).__name__)
            result = {"error": failure_event(exc, self._event_meta)["error"]}
            status = HTTPStatus.BAD_GATEWAY
        else:
            status = HTTPStatus.OK
        if streaming:
            self.send_event(terminal_event(result) if status == HTTPStatus.OK else error_event(result["error"], self._event_meta))
        else:
            self.json_response(result, status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    load_dotenv()
    with ThreadingHTTPServer(("127.0.0.1", args.port), AppHandler) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        with suppress(KeyboardInterrupt):
            server.serve_forever()


if __name__ == "__main__":
    main()
