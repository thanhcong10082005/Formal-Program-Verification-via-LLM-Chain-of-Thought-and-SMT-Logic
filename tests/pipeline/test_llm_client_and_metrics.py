"""Offline unit tests for OpenAICompatibleClient, and extended Metrics."""

from __future__ import annotations

import io
import json
import urllib.request

import pytest

from astverifier.baselines.llm import (  # noqa: E402
    LLMClient,
    OpenAICompatibleClient,
    RateLimitedClient,
    StubClient,
)
from astverifier.shared.metrics import aggregate, resolve_pricing  # noqa: E402
from astverifier.shared.schemas import (  # noqa: E402
    AnchorInfo,
    ClaimResult,
    CounterexampleInfo,
    ProgramResult,
    StatusEnum,
)


class _FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self._buf = io.BytesIO(json.dumps(payload).encode("utf-8"))

    def read(self) -> bytes:
        return self._buf.read()

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *exc) -> None:
        return None


def test_openai_compatible_client_parses_chat_completion(monkeypatch):
    captured: dict = {}

    def fake_urlopen(req: urllib.request.Request, timeout: float = 0.0):
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["body"] = json.loads(req.data.decode("utf-8"))
        captured["timeout"] = timeout
        return _FakeHTTPResponse(
            {
                "model": "qwen2.5-coder:7b",
                "choices": [
                    {"message": {"role": "assistant", "content": '{"verdict": "VERIFIED"}'}}
                ],
                "usage": {"prompt_tokens": 120, "completion_tokens": 35},
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    client = OpenAICompatibleClient(
        base_url="http://127.0.0.1:11434/v1/",
        model="qwen2.5-coder:7b",
        api_key="test-key",
        timeout=30.0,
        seed=7,
        max_tokens=512,
        reasoning_effort="none",
    )
    assert isinstance(client, LLMClient)
    reply = client.complete("Check assert x > 0", system="Be strict.", temperature=0.1)

    assert captured["url"] == "http://127.0.0.1:11434/v1/chat/completions"
    assert captured["auth"] == "Bearer test-key"
    assert captured["body"]["model"] == "qwen2.5-coder:7b"
    assert captured["body"]["temperature"] == 0.1
    assert captured["body"]["seed"] == 7
    assert captured["body"]["max_tokens"] == 512
    assert captured["body"]["reasoning_effort"] == "none"
    assert captured["body"]["messages"][0] == {"role": "system", "content": "Be strict."}
    assert captured["body"]["messages"][1] == {"role": "user", "content": "Check assert x > 0"}
    assert reply.tokens_in == 120
    assert reply.tokens_out == 35
    assert reply.json() == {"verdict": "VERIFIED"}

    # Optional fields omitted when None
    client_minimal = OpenAICompatibleClient(
        base_url="http://127.0.0.1:11434/v1",
        model="qwen2.5-coder:7b",
        max_tokens=None,
        reasoning_effort=None,
    )
    client_minimal.complete("ping")
    assert "max_tokens" not in captured["body"]
    assert "reasoning_effort" not in captured["body"]


def test_openai_compatible_stream_retries_incomplete_response(monkeypatch):
    bodies = []
    partial = b'data: {"choices":[{"delta":{"content":"broken"}}]}\n'
    complete = (
        b'data: {"choices":[{"delta":{"reasoning_content":"private"}}]}\n'
        b'data: {"choices":[{"delta":{"content":"{"}}]}\n'
        b'data: {"choices":[{"delta":{"content":"}"},"finish_reason":"stop"}]}\n'
        b'data: {"choices":[],"usage":{"prompt_tokens":4,"completion_tokens":8}}\n'
        b'data: [DONE]\n'
    )
    responses = iter((io.BytesIO(partial), io.BytesIO(complete)))

    def urlopen(req, timeout):
        bodies.append(json.loads(req.data))
        return next(responses)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr("time.sleep", lambda _: None)
    reply = OpenAICompatibleClient(stream=True, max_retries=1).complete("ping")
    assert reply.text == "{}"
    assert (reply.tokens_in, reply.tokens_out) == (4, 8)
    assert len(bodies) == 2
    assert bodies[0]["stream"] is True
    assert bodies[0]["stream_options"] == {"include_usage": True}


def test_rate_limited_clients_can_share_one_endpoint_pace(monkeypatch):
    now = 0.0
    times = []

    def sleep(seconds):
        nonlocal now
        now += seconds

    def urlopen(req, timeout):
        times.append(now)
        return _FakeHTTPResponse({"choices": [{"message": {"content": "{}"}}]})

    monkeypatch.setattr("time.monotonic", lambda: now)
    monkeypatch.setattr("time.sleep", sleep)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    first = RateLimitedClient(OpenAICompatibleClient(), rpm=12)
    second = RateLimitedClient(OpenAICompatibleClient(), rpm=12, share_with=first)
    first.complete("first")
    second.complete("second")
    assert times == [0.0, 5.0]


def test_rate_limited_client_delegates():
    stub = StubClient('{"verdict": "VERIFIED"}')
    wrapped = RateLimitedClient(stub, rpm=6000.0)
    assert isinstance(wrapped, LLMClient)
    reply = wrapped.complete("hello")
    assert reply.json()["verdict"] == "VERIFIED"
    assert len(stub.calls) == 1

    with pytest.raises(ValueError):
        RateLimitedClient(stub, rpm=0)


@pytest.mark.parametrize(("status", "minimum_gap"), [(503, 5), (429, 15)])
def test_rate_limiter_also_paces_http_retries(monkeypatch, status, minimum_gap):
    import time
    import urllib.error

    now = 0.0
    attempts = []

    def sleep(seconds):
        nonlocal now
        now += seconds

    def urlopen(req, timeout):
        attempts.append(now)
        if len(attempts) == 1:
            raise urllib.error.HTTPError(req.full_url, status, "retry", {}, None)
        return _FakeHTTPResponse({"choices": [{"message": {"content": "{}"}}]})

    monkeypatch.setattr(time, "monotonic", lambda: now)
    monkeypatch.setattr(time, "sleep", sleep)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    client = RateLimitedClient(OpenAICompatibleClient(max_retries=1), rpm=12)
    assert client.complete("ping").json() == {}
    assert attempts == [0.0, minimum_gap]


def test_extended_metrics_pricing_and_counts():
    r1 = ProgramResult(
        program_id="loops/p1.py",
        source_path="loops/p1.py",
        n_claims=1,
        n_verified=1,
        claim_results=[
            ClaimResult(
                claim_id="c1",
                claim_text="x >= 0",
                status=StatusEnum.VERIFIED,
                anchor=AnchorInfo(node_ids=["n1"], source_lines=[3], has_grounding=True),
            )
        ],
        elapsed_seconds=0.4,
        total_tokens_in=1000,
        total_tokens_out=500,
        baseline="PROPOSED",
    )
    r2 = ProgramResult(
        program_id="loops/p2.py",
        source_path="loops/p2.py",
        n_claims=1,
        n_counterexample=1,
        claim_results=[
            ClaimResult(
                claim_id="c2",
                claim_text="x > 0",
                status=StatusEnum.COUNTEREXAMPLE,
                anchor=AnchorInfo(node_ids=["n2"], source_lines=[3], has_grounding=True),
                counterexample=CounterexampleInfo(z3_model={"x": 0}, replay_verdict=True),
            )
        ],
        elapsed_seconds=0.6,
        total_tokens_in=2000,
        total_tokens_out=500,
        baseline="PROPOSED",
    )
    gt = {"loops/p1.py": "VERIFIED", "loops/p2.py": "COUNTEREXAMPLE"}
    p_in, p_out = resolve_pricing("gemini-3.5-flash-lite")
    m = aggregate([r1, r2], gt, price_in_per_1m=p_in, price_out_per_1m=p_out)

    assert m.accuracy == 1.0
    assert m.fdr == 0.0
    assert m.crvr == 1.0
    assert m.crvr_confirmed == 1
    assert m.crvr_total == 1
    assert m.hr == 0.0
    assert m.n_verified == 1
    assert m.n_counterexample == 1
    assert m.total_tokens_in == 3000
    assert m.total_tokens_out == 1000
    assert m.latency_avg_s == pytest.approx(0.5)
    assert m.total_cost_usd == pytest.approx((3000 * 0.30 + 1000 * 2.50) / 1_000_000)

    assert resolve_pricing("qwen2.5-coder:7b", provider="ollama") == (0.0, 0.0)
