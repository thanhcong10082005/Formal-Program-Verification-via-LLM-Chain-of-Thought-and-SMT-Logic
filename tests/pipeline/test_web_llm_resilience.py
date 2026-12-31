import io
import json
import sys
import time
import urllib.error
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[2] / "tools")]
import app as web
from astverifier.baselines.llm import OpenAICompatibleClient, RateLimitedClient
from verification_failures import ModelResponseError, failure_event


def test_production_environment_constructs_client_and_serves_samples(monkeypatch):
    from verification_app import configured_client
    configured_client.cache_clear()
    monkeypatch.setenv("TOKENLAB_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("TOKENLAB_API_KEY", "test-key")
    try:
        client = configured_client()
        assert client._inner.max_retries == 1
        response = TestClient(web.app).get("/api/demo")
        assert response.status_code == 200
        assert response.json()["live_available"] is True
        assert len(response.json()["samples"]) == 3
    finally:
        configured_client.cache_clear()


@pytest.mark.parametrize("status,code", [(401, "provider_auth"), (403, "provider_auth"), (429, "provider_rate_limit"), (503, "provider_unavailable"), (404, "provider_request")])
def test_provider_errors_are_actionable_and_do_not_leak_secrets(status, code, caplog):
    upstream = urllib.error.HTTPError("https://secret.example", status, "SECRET", {}, io.BytesIO(b"SECRET"))
    try:
        raise RuntimeError("SECRET") from upstream
    except RuntimeError as exc:
        event = failure_event(exc, {"run_id": "test", "stage": "strict_nli", "seq": 4})
    assert event["data"]["code"] == code
    assert event["seq"] == 5 and event["stage"] == "strict_nli"
    assert "SECRET" not in json.dumps(event) + caplog.text


def test_retry_after_cannot_exceed_analysis_budget(monkeypatch):
    calls = []
    def request(req, timeout):
        calls.append(timeout)
        raise urllib.error.HTTPError(req.full_url, 429, "busy", {"Retry-After": "999"}, None)
    monkeypatch.setattr("urllib.request.urlopen", request)
    client = OpenAICompatibleClient(deadline=time.monotonic() + 2, max_retries=1)
    with pytest.raises(TimeoutError):
        client.complete("test")
    assert len(calls) == 1 and 0 < calls[0] <= 2


def test_expired_run_makes_no_provider_request_and_does_not_poison_next_run(monkeypatch):
    base = RateLimitedClient(OpenAICompatibleClient(), rpm=10)
    expired = base.with_deadline(time.monotonic() - 1)
    fresh = base.with_deadline(time.monotonic() + 100)
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: pytest.fail("Unexpected API call"))
    with pytest.raises(TimeoutError):
        expired.complete("test")
    assert base._inner.deadline is None
    assert fresh._inner.deadline > time.monotonic()
    assert fresh._pace == base._pace


def test_stream_budget_ends_waiting_but_does_not_unlock_a_running_worker(monkeypatch):
    release, finished = Event(), Event()
    def blocked(*args, **kwargs):
        try:
            release.wait(2)
            raise TimeoutError()
        finally:
            finished.set()
    monkeypatch.setattr(web, "analyze", blocked)
    monkeypatch.setattr(web, "RUN_BUDGET_SECONDS", -4.97)
    try:
        response = TestClient(web.app).post("/api/analyze", json={"source": web.DEMO_ASSERT, "mode": "asserts"})
        event = json.loads(response.text.splitlines()[-1])
        assert event["data"]["code"] == "provider_timeout"
        assert web.ANALYSIS_LOCK.locked()
    finally:
        release.set()
        assert finished.wait(2)
        for _ in range(100):
            if not web.ANALYSIS_LOCK.locked():
                break
            time.sleep(0.01)
    assert not web.ANALYSIS_LOCK.locked()


def test_invalid_model_format_is_not_misreported_as_invalid_source():
    event = failure_event(ModelResponseError("SECRET"), {})
    assert event["data"]["code"] == "model_format"


def test_url_error_with_timeout_reason_is_classified_correctly():
    event = failure_event(urllib.error.URLError(TimeoutError()), {})
    assert event["data"]["code"] == "provider_timeout"


def test_every_published_demo_sample_is_accepted_including_integer_annotation():
    from verification_app import saved_samples, parse_program, analyze
    for sample in saved_samples():
        assert parse_program(sample["source"])
    loop = next(s for s in saved_samples() if s["id"] == "loops/p0120.py")
    result = analyze(loop["source"], "asserts", None)
    assert result["claims"][0]["verdict"] == "COUNTEREXAMPLE"
    assert result["claims"][0]["trace"]["confirmed"]


@pytest.mark.parametrize("annotation", ["str", "list[int]", "danger()", "'int'"])
def test_unsupported_annotations_remain_rejected(annotation):
    from verification_app import parse_program
    with pytest.raises(ValueError):
        parse_program(f"def f(x: {annotation}):\n    return x\n")
