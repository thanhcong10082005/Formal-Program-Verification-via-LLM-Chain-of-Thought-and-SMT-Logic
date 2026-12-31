"""Public failure categories. Never include provider bodies, credentials or prompts."""

import logging
import urllib.error

LOG = logging.getLogger("verification")
RUN_BUDGET_SECONDS = 240


class ModelResponseError(RuntimeError):
    pass


def public_failure(exc):
    chain, current = [], exc
    while current is not None and current not in chain:
        chain.append(current)
        current = current.__cause__ or current.__context__ or (
            current.reason if isinstance(current, urllib.error.URLError) and isinstance(current.reason, Exception) else None
        )
    http = next((item.code for item in chain if isinstance(item, urllib.error.HTTPError)), None)
    if http in (401, 403):
        code, message = "provider_auth", "TokenLab từ chối xác thực API (401/403). Cần kiểm tra key và quyền truy cập mô hình."
    elif http == 429:
        code, message = "provider_rate_limit", "TokenLab đang giới hạn lượt gọi (429). Hãy chờ rồi thử lại hoặc mở kết quả đã lưu."
    elif http and http >= 500:
        code, message = "provider_unavailable", "TokenLab đang gặp lỗi dịch vụ. Hãy thử lại sau hoặc mở kết quả đã lưu."
    elif any(isinstance(item, TimeoutError) for item in chain):
        code, message = "provider_timeout", "API mô hình phản hồi quá lâu hoặc lượt chạy đã hết thời gian cho phép. Hãy thử lại hoặc mở kết quả đã lưu."
    elif isinstance(exc, ModelResponseError):
        code, message = "model_format", "Mô hình chưa trả đủ dữ liệu đúng cấu trúc sau khi thử lại. Hãy chạy lại hoặc mở kết quả đã lưu."
    elif http:
        code, message = "provider_request", "API mô hình từ chối yêu cầu. Cần kiểm tra cấu hình mô hình và endpoint."
    elif any(isinstance(item, (urllib.error.URLError, ConnectionError)) for item in chain):
        code, message = "provider_connection", "Không kết nối được API mô hình. Hãy thử lại hoặc mở kết quả đã lưu."
    elif isinstance(exc, ValueError):
        code, message = "unsupported", "Mẫu này chưa được hỗ trợ để kiểm chứng."
    else:
        code, message = "analysis_failed", "Chưa hoàn tất kiểm chứng. Hãy thử lại hoặc mở kết quả đã lưu."
    return code, message, http


def failure_event(exc, previous):
    from verification_timeline import error_event
    code, message, http = public_failure(exc)
    LOG.warning("analysis_failed run=%s stage=%s code=%s http=%s exception=%s",
                previous.get("run_id"), previous.get("stage"), code, http, type(exc).__name__)
    event = error_event(message, previous)
    event["data"]["code"] = code
    return event
