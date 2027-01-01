import json
import sys
from queue import Empty, Queue
from threading import Lock, Thread
from pathlib import Path
from time import monotonic

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
sys.path[:0] = [str(ROOT / "src"), str(TOOLS)]

from verification_app import MAX_REQUEST, WEB, analyze, configured_client, saved_samples
from verification_timeline import terminal_event
from verification_failures import failure_event, RUN_BUDGET_SECONDS, LOG
from verification_catalog import trusted_case, verify_saved

app = FastAPI(title="AST Verifier")
DEMO_ASSERT = "def f(x):\n    assert x > 0\n    return x\n"
ANALYSIS_LOCK = Lock()


def normalize(source: str) -> str:
    return source.replace("\r\n", "\n").rstrip()


def event(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


@app.get("/api/demo")
def demo():
    return {"samples": saved_samples(), "live_available": configured_client() is not None}


@app.post("/api/analyze")
async def run(request: Request):
    body = await request.body()
    if not 0 < len(body) <= MAX_REQUEST:
        return JSONResponse({"error": "Kích thước yêu cầu không hợp lệ."}, status_code=413)

    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        return JSONResponse({"error": "Yêu cầu cần ở dạng JSON hợp lệ."}, status_code=400)

    if not isinstance(payload, dict) or payload.get("mode") not in ("asserts", "live", "verify_saved"):
        return JSONResponse({"error": "Chọn một chế độ kiểm tra hợp lệ / Choose a supported verification mode."}, status_code=400)

    mode = payload["mode"]
    case_id, claim_id = payload.get("case_id"), payload.get("claim_id")
    if mode == "verify_saved":
        try:
            trusted_case(case_id, claim_id)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        if any(key in payload for key in ("source", "expression", "claims", "rows")):
            return JSONResponse({"error": "Chỉ dùng nhận xét trong danh mục / Use a catalogued claim."}, status_code=422)
    client = configured_client() if mode == "live" else None
    if mode == "live" and client is None:
        return JSONResponse({"error": "Chưa cấu hình kết nối TokenLab."}, status_code=503)

    submitted = payload.get("source")
    trusted_source = None
    if isinstance(submitted, str):
        approved = [item["source"] for item in saved_samples()] + [DEMO_ASSERT]
        trusted_source = next(
            (item for item in approved if normalize(item) == normalize(submitted)), None
        )
    if trusted_source is None and mode != "verify_saved":
        return JSONResponse(
            {"error": "Chọn một mẫu đã lưu hoặc dùng ca assert đã chuẩn bị."}, status_code=422
        )

    if not ANALYSIS_LOCK.acquire(blocking=False):
        return JSONResponse({"error": "Một lượt phân tích đang chạy. Hãy thử lại sau."}, status_code=409)

    events = Queue()
    previous = {}
    started = monotonic()

    def send(message):
        previous.clear()
        previous.update(message)
        events.put(message)
        if message.get("type") == "stage":
            LOG.warning("analysis_stage run=%s stage=%s status=%s elapsed=%.1f",
                        message.get("run_id"), message.get("stage"), message.get("status"), monotonic() - started)

    def process():
        try:
            result = verify_saved(case_id, claim_id, emit=send) if mode == "verify_saved" else analyze(trusted_source, mode, client, emit=send)
            events.put(terminal_event(result))
        except Exception as exc:
            events.put(failure_event(exc, previous))
        finally:
            ANALYSIS_LOCK.release()

    try:
        Thread(target=process, daemon=True).start()
    except Exception:
        ANALYSIS_LOCK.release()
        raise

    def stream():
        while True:
            if monotonic() - started >= RUN_BUDGET_SECONDS + 5:
                yield event(failure_event(TimeoutError(), previous))
                return
            try:
                message = events.get(timeout=min(10, max(0.01, RUN_BUDGET_SECONDS + 5 - (monotonic() - started))))
            except Empty:
                yield event({"type": "heartbeat", "elapsed_seconds": round(monotonic() - started, 1), "stage": previous.get("stage")})
                continue
            yield event(message)
            if "result" in message or "error" in message:
                return

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


# Khai báo API trước, rồi dùng thư mục giao diện cho các đường dẫn còn lại.
app.mount("/", StaticFiles(directory=str(WEB), html=True), name="workbench")
