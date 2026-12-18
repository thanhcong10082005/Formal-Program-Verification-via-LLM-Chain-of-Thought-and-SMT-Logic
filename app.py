import json
import sys
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
sys.path[:0] = [str(ROOT / "src"), str(TOOLS)]

from verification_app import MAX_REQUEST, WEB, analyze, saved_samples

app = FastAPI(title="AST Verifier")
DEMO_ASSERT = "def f(x):\n    assert x > 0\n    return x\n"


def normalize(source: str) -> str:
    return source.replace("\r\n", "\n").rstrip()


def event(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


@app.get("/api/demo")
def demo():
    return {"samples": saved_samples(), "live_available": False}


@app.post("/api/analyze")
async def run(request: Request):
    body = await request.body()
    if not 0 < len(body) <= MAX_REQUEST:
        return JSONResponse({"error": "Kích thước yêu cầu không hợp lệ."}, status_code=413)

    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        return JSONResponse({"error": "Yêu cầu cần ở dạng JSON hợp lệ."}, status_code=400)

    if not isinstance(payload, dict) or payload.get("mode") != "asserts":
        return JSONResponse({"error": "Chọn chế độ Assert + Z3."}, status_code=400)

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

    def stream():
        yield event({"step": "Kiểm tra cú pháp và dựng AST"})
        yield event({"step": "Kiểm chứng assert bằng Z3"})
        try:
            result = analyze(trusted_source, "asserts", None)
        except ValueError as exc:
            yield event({"error": str(exc)})
        except Exception:
            yield event({"error": "Chưa nhận được kết quả kiểm chứng. Hãy mở mẫu đã lưu."})
        else:
            yield event({"result": result})

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


# Khai báo API trước, rồi dùng thư mục giao diện cho các đường dẫn còn lại.
app.mount("/", StaticFiles(directory=str(WEB), html=True), name="workbench")
