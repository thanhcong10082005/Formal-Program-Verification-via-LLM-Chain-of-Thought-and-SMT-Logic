import json
import sys
from queue import Empty, Queue
from threading import Lock, Thread
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
sys.path[:0] = [str(ROOT / "src"), str(TOOLS)]

from verification_app import MAX_REQUEST, WEB, analyze, configured_client, saved_samples
from verification_timeline import error_event, terminal_event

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

    if not isinstance(payload, dict) or payload.get("mode") not in ("asserts", "live"):
        return JSONResponse({"error": "Chọn chế độ Assert + Z3 hoặc LLM + Z3."}, status_code=400)

    mode = payload["mode"]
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
    if trusted_source is None:
        return JSONResponse(
            {"error": "Chọn một mẫu đã lưu hoặc dùng ca assert đã chuẩn bị."}, status_code=422
        )

    if not ANALYSIS_LOCK.acquire(blocking=False):
        return JSONResponse({"error": "Một lượt phân tích đang chạy. Hãy thử lại sau."}, status_code=409)

    events = Queue()
    previous = {}

    def send(message):
        previous.clear()
        previous.update(message)
        events.put(message)

    def process():
        try:
            result = analyze(trusted_source, mode, client, emit=send)
            events.put(terminal_event(result))
        except ValueError:
            events.put(error_event("Mẫu này chưa được hỗ trợ để kiểm chứng.", previous))
        except Exception:
            events.put(error_event("Chưa hoàn tất kiểm chứng. Kiểm tra kết nối mô hình hoặc mở mẫu đã lưu.", previous))
        finally:
            ANALYSIS_LOCK.release()

    try:
        Thread(target=process, daemon=True).start()
    except Exception:
        ANALYSIS_LOCK.release()
        raise

    def stream():
        while True:
            try:
                message = events.get(timeout=10)
            except Empty:
                yield event({})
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
