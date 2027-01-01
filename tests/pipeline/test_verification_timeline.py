"""Evidence and streaming contracts for the presentation workbench (no paid API)."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import app as web
import run_cot_pilot as pilot
from verification_app import analyze, saved_samples
from verification_timeline import Timeline, terminal_event
from astverifier.core.pipeline import run_pipeline
from astverifier.shared.replay import replay_counterexample
from fastapi.testclient import TestClient


def test_real_queries_unreachable_skip_validity_and_observer_does_not_change_verdict():
    source = (
        "def f(x):\n    if x > 0 and x < 0:\n        assert x == 1\n    assert x == x\n"
    )
    events = []
    plain = run_pipeline(source, enable_feedback=False)
    observed = run_pipeline(source, enable_feedback=False, on_event=events.append)
    assert [(c.claim_id, c.status) for c in plain.claim_results] == [
        (c.claim_id, c.status) for c in observed.claim_results
    ]
    unreachable = next(
        c.claim_id for c in observed.claim_results if c.status.value == "UNREACHABLE"
    )
    queries = [
        e
        for e in events
        if e["claim_id"] == unreachable and e["type"] == "solver_query"
    ]
    assert any(
        e["stage"] == "reachability" and e["data"].get("solver_status") == "UNSAT"
        for e in queries
    )
    assert any(e["stage"] == "validity" and e["status"] == "skipped" for e in queries)
    assert not any(
        e["stage"] == "validity" and e["status"] == "running" for e in queries
    )
    broken = run_pipeline(source, enable_feedback=False, on_event=lambda _: 1 / 0)
    assert [c.status for c in broken.claim_results] == [
        c.status for c in plain.claim_results
    ]


def test_trace_is_before_line_and_matches_witness():
    result = analyze(web.DEMO_ASSERT, "asserts", None)
    claim = result["claims"][0]
    frames = claim["trace"]["frames"]
    assert claim["verdict"] == "COUNTEREXAMPLE"
    assert frames and frames[-1]["line"] == claim["anchor_lines"][0]
    assert frames[-1]["locals"] == claim["witness"]["state"]
    assert frames[-1]["locals"]["x"] <= 0
    assert all(f["phase"] == "before_line" for f in frames)
    events = result["events"]
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert len({e["run_id"] for e in events}) == 1
    assert next(
        i for i, e in enumerate(events) if e["type"] == "backend_result"
    ) < next(i for i, e in enumerate(events) if e["type"] == "claim_final")
    assert terminal_event(result)["seq"] == len(events) + 1


def test_truncated_trace_never_splices_in_a_remote_violation():
    source = "def f(x):\n    y = 0\n    while y < 200:\n        y += 1\n    return y\n"
    replay = replay_counterexample(
        source,
        "f",
        {"x": 0},
        target_line=5,
        claim_expression="y < 200",
        capture_state=True,
        capture_trace=True,
    )
    assert replay.success and replay.trace_truncated and len(replay.frames) == 150
    assert not any(f["line"] == 5 for f in replay.frames)
    timeline = Timeline()
    claim = {
        "id": "long",
        "anchor_lines": [5],
        "expression": "y < 200",
        "witness": {"inputs": {"x": 0}, "state": {"x": 0, "y": 200}},
    }
    timeline.evidence(source, claim)
    assert not claim["trace"]["frames"] and claim["trace"]["truncated"]


def test_mismatched_state_never_yields_a_presentable_trace():
    claim = {
        "id": "wrong",
        "anchor_lines": [2],
        "expression": "x > 0",
        "witness": {"inputs": {"x": 0}, "state": {"x": 99}},
    }
    Timeline().evidence(web.DEMO_ASSERT, claim)
    assert not claim["trace"]["confirmed"] and not claim["trace"]["frames"]


def test_saved_profiles_have_real_trace_and_explicit_saved_provenance():
    for sample in saved_samples():
        result = sample["result"]
        assert result["source_info"]["alignment"] == "saved_single_judge"
        assert result["source_info"]["verification"] == "saved"
        assert any(e["type"] == "solver_query" or e["stage"] == "loop_proof" for e in result["events"])
        counterexamples = [
            c for c in result["claims"] if c["verdict"] == "COUNTEREXAMPLE"
        ]
        assert counterexamples and all(c["trace"]["confirmed"] for c in counterexamples)
        assert all(
            not c.get("trace")
            for c in result["claims"]
            if c["verdict"] == "UNREACHABLE"
        )


@pytest.mark.parametrize("annotation", ["", ": int"])
def test_fake_llm_exercises_actual_gather_alignment_solver_and_replay(annotation):
    source = f"def f(x{annotation}):\n    y = x + 1\n    return y\n"
    expressions = {"1": "y == x + 1", "2": "y > 0", "3": "y <= x"}
    texts = {
        k: f"Before every execution of line 3, {v}." for k, v in expressions.items()
    }
    replies = iter(
        [
            {
                "items": {
                    k: {"text": texts[k], "expression": v}
                    for k, v in expressions.items()
                }
            },
            {"sentences": {k: v for k, v in expressions.items()}},
            {
                "checks": {
                    k: dict.fromkeys(pilot.ALIGNMENT_CHECKS, True) for k in expressions
                }
            },
        ]
    )

    def complete(prompt, *, temperature):
        return SimpleNamespace(text=json.dumps(next(replies)))

    result = analyze(source, "live", SimpleNamespace(complete=complete))
    assert [c["verdict"] for c in result["claims"]] == [
        "VERIFIED",
        "COUNTEREXAMPLE",
        "COUNTEREXAMPLE",
    ]
    assert {e["claim_id"] for e in result["events"] if e["type"] == "claim_final"} == {
        "1",
        "2",
        "3",
    }
    assert any(e["type"] == "solver_query" for e in result["events"])
    events = result["events"]
    assert next(i for i, e in enumerate(events) if e["type"] == "sentences") < next(
        i for i, e in enumerate(events) if e["stage"] == "reverse"
    )
    assert "judge" in result["provenance"]
    with pytest.raises(StopIteration):
        next(replies)


def test_concrete_search_revision_is_visible(monkeypatch):
    source = "def f(x):\n    return x\n"
    result = SimpleNamespace(
        status=SimpleNamespace(value="VERIFIED"),
        anchor=SimpleNamespace(node_ids=["node"]),
        model_dump=lambda **_: {"status": "VERIFIED"},
    )
    monkeypatch.setattr(pilot, "verify_claim", lambda *a, **k: result)
    monkeypatch.setattr(
        pilot,
        "concrete_search",
        lambda *a: {"input": {"x": 0}, "state": {"x": 0}, "visit": 1},
    )
    row = {"line": 2, "expression": "x > 0", "nli_pass": True}
    events = []
    pilot.score(
        {"program": "test", "rows": {"claim-string": row}},
        source=source,
        on_event=events.append,
    )
    assert (
        row["predicate"]["status"] == "VERIFIED"
        and row["text_with_fix"] == "COUNTEREXAMPLE"
    )
    assert [e["status"] for e in events] == ["running", "completed"]
    assert events[-1]["data"]["violation_found"] is True


def test_http_stream_and_validation(monkeypatch):
    monkeypatch.setattr(web, "configured_client", lambda: None)
    client = TestClient(web.app)
    assert client.get("/timeline.js").status_code == 200
    assert (
        client.post(
            "/api/analyze", json={"source": web.DEMO_ASSERT, "mode": "live"}
        ).status_code
        == 503
    )
    assert (
        client.post(
            "/api/analyze", json={"source": "import os", "mode": "asserts"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/analyze", content="[", headers={"Content-Type": "application/json"}
        ).status_code
        == 400
    )
    assert (
        client.post("/api/analyze", content="x" * (web.MAX_REQUEST + 1)).status_code
        == 413
    )
    web.ANALYSIS_LOCK.acquire()
    try:
        assert (
            client.post(
                "/api/analyze", json={"source": web.DEMO_ASSERT, "mode": "asserts"}
            ).status_code
            == 409
        )
    finally:
        web.ANALYSIS_LOCK.release()
    response = client.post(
        "/api/analyze", json={"source": web.DEMO_ASSERT, "mode": "asserts"}
    )
    events = [json.loads(line) for line in response.text.splitlines()]
    assert (
        events[-1]["type"] == "result"
        and events[-1]["result"]["claims"][0]["trace"]["confirmed"]
    )
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    monkeypatch.setattr(
        web, "analyze", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("SECRET"))
    )
    failure = client.post(
        "/api/analyze", json={"source": web.DEMO_ASSERT, "mode": "asserts"}
    )
    assert "SECRET" not in failure.text and "error" in json.loads(failure.text)
    assert not web.ANALYSIS_LOCK.locked()
