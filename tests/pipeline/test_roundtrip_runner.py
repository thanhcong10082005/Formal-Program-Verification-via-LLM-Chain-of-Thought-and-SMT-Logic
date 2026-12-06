"""End-to-end stages with deterministic fixtures, independent of API behavior."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import run_roundtrip_cot5 as runner


def test_roundtrip_pass_is_not_program_verdict(monkeypatch, tmp_path):
    candidate = {
        "claims": [
            {
                "id": "c1",
                "span_id": "p1",
                "kind": "STATE",
                "line": 5,
                "phase": "PRE",
                "formula": "(<= r 9)",
            }
        ],
        "unsupported": [],
        "coverage_complete": True,
    }
    stages = []

    def reply(llm, out, program, stage, system, payload):
        stages.append(stage)
        return (
            {"reconstruction": "At line5, r is always at most9."}
            if stage.startswith("T2")
            else candidate
        )

    monkeypatch.setattr(runner, "request", reply)
    row = runner.run_roundtrip(
        None,
        tmp_path,
        "arithmetic/p0026.py",
        {"narrative": "At line5, r is always at most9.", "narrative_sha256": "fixture"},
        "fixture",
    )
    assert stages == ["T1_0", "T2_0", "T3_0"]
    assert row["roundtrip_pass"] is True
    assert row["label"] == "FALSE"
    assert row["verification"][0]["solver"]["status"] == "COUNTEREXAMPLE"
