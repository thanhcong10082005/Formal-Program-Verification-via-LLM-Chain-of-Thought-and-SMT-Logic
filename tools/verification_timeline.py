"""Presentation events and bounded, independently confirmed CPython evidence."""

from __future__ import annotations

import ast
import json
from time import perf_counter
from uuid import uuid4

from astverifier.shared.replay import replay_counterexample


class Timeline:
    def __init__(self, emit=None):
        self.run_id = uuid4().hex
        self.started = perf_counter()
        self.events = []
        self.emit = emit
        self.trace_bytes = 0

    def add(
        self, type="stage", stage="prepare", status="completed", data=None, **extra
    ):
        event = {
            "schema_version": 1,
            "run_id": self.run_id,
            "seq": len(self.events) + 1,
            "type": type,
            "stage": stage,
            "status": status,
            "claim_id": None,
            "path_id": None,
            "attempt": 1,
            "elapsed_ms": round((perf_counter() - self.started) * 1000),
            "data": data or {},
            **extra,
        }
        self.events.append(event)
        if self.emit:
            self.emit(event)
        return event

    def evidence(self, source, claim):
        witness = claim.get("witness")
        lines = claim.get("anchor_lines", [])
        if not witness or not lines or not claim.get("expression"):
            return
        self.add(
            stage="trace",
            status="running",
            claim_id=claim["id"],
            data={"label": "Thu trace CPython từ đầu vào phản ví dụ"},
        )
        replay = replay_counterexample(
            source,
            ast.parse(source).body[0].name,
            witness["inputs"],
            target_line=lines[0],
            claim_expression=claim["expression"],
            capture_state=True,
            capture_trace=True,
        )
        # Never splice a truncated prefix onto a remote final state. The observed
        # before-line state must match the actual witness (including all its keys).
        matches = [
            i
            for i, frame in enumerate(replay.frames)
            if frame["line"] == lines[0]
            and frame.get("predicate_result") is False
            and witness.get("state")
            and all(frame["locals"].get(k) == v for k, v in witness["state"].items())
            and replay.failing_variable_state
            and all(
                frame["locals"].get(k) == v
                for k, v in replay.failing_variable_state.items()
            )
        ]
        frames = replay.frames[: matches[-1] + 1] if replay.success and matches else []
        from verification_catalog import predicate_facts
        for frame in frames:
            if frame.get("predicate_result") is not None:
                frame["facts"] = predicate_facts(claim["expression"], frame["locals"])
        size = len(json.dumps(frames).encode("utf-8"))
        if self.trace_bytes + size > 128 * 1024:
            frames = []
        self.trace_bytes += size if frames else 0
        trace = {
            "frames": frames,
            "confirmed": bool(frames),
            "truncated": replay.trace_truncated,
            "phase": "before_line",
            "inputs": witness["inputs"],
            "note": (
                "Trace CPython thật; trạng thái tại neo khớp phản ví dụ."
                if frames
                else "Không có trace khớp đầy đủ với trạng thái vi phạm; xem bằng chứng cuối."
            ),
        }
        claim["trace"] = trace
        self.add(type="trace", stage="evidence", claim_id=claim["id"], data=trace)


def terminal_event(result):
    events = result.get("events", [])
    last = events[-1] if events else {}
    return {
        "schema_version": 1,
        "run_id": last.get("run_id"),
        "seq": last.get("seq", 0) + 1,
        "type": "result",
        "stage": "conclusion",
        "status": "completed",
        "data": {},
        "result": result,
    }


def error_event(message, previous=None):
    previous = previous or {}
    return {
        "schema_version": 1,
        "run_id": previous.get("run_id"),
        "seq": previous.get("seq", 0) + 1,
        "type": "error",
        "stage": previous.get("stage", "prepare"),
        "status": "failed",
        "data": {"label": message},
        "error": message,
    }
