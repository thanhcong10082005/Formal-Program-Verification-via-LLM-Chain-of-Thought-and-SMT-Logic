"""The public demo uses trusted claims and real verifier evidence, without LLM calls."""
import copy
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import app as web
import verification_catalog as catalog
import run_cot_pilot as pilot


def test_catalog_features_bilingual_claims_and_allows_every_published_case():
    samples = catalog.catalog_samples()
    assert len(samples) == 9
    assert [s["program_id"] for s in samples if s["featured"]] == ["loops/p0102.py", "loops/p0037.py", "loops/p0012.py"]
    for sample in samples:
        assert sample["source_sha256"] == catalog.digest(sample["source"].encode())
        assert sample["featured_claim_id"] in sample["claims"]
        for key, claim in sample["claims"].items():
            original = catalog.prediction_data()["programs"][sample["program_id"]]["rows"][key]
            assert claim["en"] == original["sentence"]
            assert claim["vi"] and claim["vi"] != claim["en"]
        catalog.trusted_case(sample["case_id"], sample["featured_claim_id"])


def test_loading_catalog_does_not_replay_or_call_models(monkeypatch):
    import verification_timeline
    catalog.catalog_samples.cache_clear()
    monkeypatch.setattr(verification_timeline, "replay_counterexample", lambda *a, **k: pytest.fail("GET must not replay"))
    monkeypatch.setattr(pilot, "ask", lambda *a, **k: pytest.fail("GET must not call LLM"))
    assert len(catalog.catalog_samples()) == 9


@pytest.mark.parametrize("case_id", ["loop_modulo_branches", "loop_delayed_error", "loop_synchronized", "loop_update_order", "loop_counter", "loop_guarded_count"])
def test_all_eighteen_frozen_claims_reverify_against_independent_labels(case_id, monkeypatch):
    monkeypatch.setattr(pilot, "ask", lambda *a, **k: pytest.fail("verify_saved must not call LLM"))
    before = copy.deepcopy(catalog.prediction_data())
    events = []
    result = catalog.verify_saved(case_id, emit=events.append)
    case = catalog.trusted_case(case_id)
    references = json.loads((ROOT / "benchmarks/behavior_250/reachability/reference_labels.json").read_text(encoding="utf-8"))["programs"][case["program_id"]]
    for claim in result["claims"]:
        assert claim["verdict"] == {"TRUE": "VERIFIED", "FALSE": "COUNTEREXAMPLE"}[references[claim["id"]]["label"]]
        if claim["verdict"] == "COUNTEREXAMPLE":
            trace = claim["trace"]
            assert trace["confirmed"] and trace["frames"][-1]["predicate_result"] is False
            assert trace["frames"][-1]["line"] in claim["anchor_lines"]
            assert all(frame["phase"] == "before_line" for frame in trace["frames"])
        else:
            assert not claim.get("trace")
    assert result["source_info"]["verification"] == "fresh"
    assert result["source_info"]["llm_called"] is False
    assert result["mode"] == "verify_saved"
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert any(e["type"] == "solver_query" or e["stage"] == "loop_proof" for e in events)
    assert catalog.prediction_data() == before


def test_old_verdicts_and_witnesses_are_not_reused_as_fresh_results(monkeypatch):
    monkeypatch.setattr(pilot, "score", lambda *a, **k: None)
    result = catalog.verify_saved("loop_modulo_branches", "2")
    claim = result["claims"][0]
    assert claim["verdict"] == "UNDECIDED" and claim["witness"] is None
    assert not claim.get("trace")


def test_display_facts_follow_backend_values_and_never_execute_calls():
    expr = "(not (x % 3 == 1)) or y == 0"
    facts = catalog.predicate_facts(expr, {"x": 7, "y": 9})
    assert [(f["left"], f["right"], f["holds"]) for f in facts] == [(1, 1, True), (9, 0, False)]
    assert catalog.predicate_facts("__import__('os').system('x') == 0", {}) == []
    assert catalog.predicate_facts("unknown == 1", {}) == []
    assert catalog.predicate_facts("x // 2 == -4", {"x": -7})[0]["holds"] is True


@pytest.mark.parametrize("sample", catalog.catalog_samples(), ids=lambda s: s["case_id"])
def test_every_case_routes_through_the_same_api_allowlist(sample, monkeypatch):
    captured = []
    def verify(case_id, claim_id, emit):
        captured.append((case_id, claim_id))
        return sample["result"]
    monkeypatch.setattr(web, "verify_saved", verify)
    response = TestClient(web.app).post("/api/analyze", json={"mode": "verify_saved", "case_id": sample["case_id"], "claim_id": sample["featured_claim_id"]})
    assert response.status_code == 200
    assert captured == [(sample["case_id"], sample["featured_claim_id"])]


@pytest.mark.parametrize("payload", [
    {"case_id": "../../outside", "claim_id": "2"},
    {"case_id": "loop_modulo_branches", "claim_id": "99"},
    {"case_id": "loop_modulo_branches", "claim_id": True},
    {"case_id": "loop_modulo_branches", "claim_id": "2", "expression": "evil()"},
    {"case_id": "loop_modulo_branches", "source": "def f(): pass"},
])
def test_untrusted_case_claim_or_submitted_code_is_rejected(payload):
    response = TestClient(web.app).post("/api/analyze", json={"mode": "verify_saved", **payload})
    assert response.status_code == 422


def test_changed_source_hash_invalidates_catalog(tmp_path, monkeypatch):
    data = copy.deepcopy(catalog.manifest())
    data["cases"][0]["source_sha256"] = "bad"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(catalog, "MANIFEST", path)
    catalog.manifest.cache_clear()
    try:
        with pytest.raises(ValueError, match="Mã nguồn"):
            catalog.manifest()
    finally:
        catalog.manifest.cache_clear()


def test_profile_provenance_and_trace_are_truthful():
    for sample in catalog.catalog_samples():
        result = sample["result"]
        assert result["mode"] == "saved" and result["source_info"]["verification"] == "saved"
        assert not result["source_info"]["llm_called"]
        for claim in result["claims"]:
            if claim["verdict"] != "COUNTEREXAMPLE":
                assert not claim.get("trace")


def test_real_api_runs_selected_claim_without_provider_configuration(monkeypatch):
    monkeypatch.setattr(web, "configured_client", lambda: None)
    response = TestClient(web.app).post("/api/analyze", json={"mode": "verify_saved", "case_id": "loop_modulo_branches", "claim_id": "2"})
    events = [json.loads(line) for line in response.text.splitlines()]
    assert response.status_code == 200 and events[-1]["type"] == "result"
    result = events[-1]["result"]
    assert len(result["claims"]) == 1 and result["claims"][0]["id"] == "2"
    assert result["claims"][0]["trace"]["confirmed"]


def test_local_http_entrypoint_uses_the_same_trusted_catalog():
    import httpx
    from threading import Thread
    from http.server import ThreadingHTTPServer
    from verification_app import AppHandler
    server = ThreadingHTTPServer(("127.0.0.1", 0), AppHandler)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        response = httpx.post(f"http://127.0.0.1:{server.server_port}/api/analyze",
                              json={"mode": "verify_saved", "case_id": "loop_synchronized", "claim_id": "2"}, timeout=20)
        assert response.status_code == 200
        assert response.json()["mode"] == "verify_saved"
        assert response.json()["claims"][0]["verdict"] == "VERIFIED"
    finally:
        server.shutdown()
        server.server_close()
        worker.join(2)
