"""Retain completed truncations and deterministic IR exceptions as UNKNOWN.

Run only after the initial runner has exited. This is orchestration bookkeeping:
no new LLM/SMT calls, no reference edits, no change to either evaluated algorithm.
Transport failures without a completed response remain pending for resume.
"""

import json
import traceback
from pathlib import Path

from benchmark_narrative_250 import DEFAULT_OUT, load, sha
from run_benchmark250_methods import get_reference_lock, identity
from run_narrative_baseline_a import save
from run_scoped_ir_pilot import gather


class OfflineOnly:
    def complete(self, *args, **kwargs):
        raise ValueError("Offline diagnostic refuses a new model call")


def finalize(out=DEFAULT_OUT):
    config = load(out / "method_run_config.json")
    if get_reference_lock(out) != config["reference_sha256"]:
        raise ValueError("Reference changed")
    config_hash = sha(json.dumps(config, sort_keys=True).encode())
    cohort = load(out / "cohort.json")
    status = load(out / "method_status.json")
    retention_path = out / "completed_failure_retention.json"
    retained = load(retention_path)["retained"] if retention_path.exists() else []
    for key in status["errors"]:
        method, program = key.split("::", 1)
        folder = out / "methods" / method
        dest = folder / "results" / identity(out, program)
        if dest.exists():
            continue
        path = folder / "requests" / identity(out, program)
        records = load(path) if path.exists() else []
        cause = (
            "IR_COMPILE_EXCEPTION"
            if method == "proposed_scoped_ir"
            and status["errors"][key] == "StopIteration"
            else "OUTPUT_TRUNCATED"
            if records and records[-1].get("finish_reason") == "length"
            else None
        )
        if cause is None:
            continue
        if cause == "IR_COMPILE_EXCEPTION":
            try:
                gather(
                    OfflineOnly(),
                    program,
                    cohort["programs"][program],
                    folder / "checkpoints",
                )
            except StopIteration:
                save(
                    folder / "failure_diagnostics" / identity(out, program),
                    {"traceback": traceback.format_exc(), "offline_reproduced": True},
                )
            else:
                raise ValueError(
                    "Compiler failure was not reproduced offline: " + program
                )
        row = {
            "program": program,
            "method": method,
            "label": "UNKNOWN",
            "unknown_cause": cause,
            "narrative_sha256": cohort["programs"][program]["narrative_sha256"],
            "config_sha256": config_hash,
            "elapsed_seconds": sum(c["elapsed_seconds"] for c in records),
            "result": {
                "reason": (
                    "IR compiler raised StopIteration at a nonexistent point_catalog line (reproduced offline from the existing checkpoint)."
                    if cause == "IR_COMPILE_EXCEPTION"
                    else "A completed response hit the frozen output-token limit."
                )
                + " Retained as UNKNOWN without another model request. No SMT verdict was produced.",
                "recorded_calls": records,
            },
            "orchestration_note": "Post-run bookkeeping only; completed truncation/deterministic compiler failure is not a transient transport retry.",
        }
        save(dest, row)
        if key not in retained:
            retained.append(key)
    save(
        out / "completed_failure_retention.json",
        {
            "policy": "Completed output truncations and deterministic IR compiler exceptions -> UNKNOWN, without resampling. Original method_status and request journals retained. Other transport failures require ordinary resume.",
            "retained": retained,
            "script_sha256": sha(Path(__file__).read_bytes()),
        },
    )
    print("Retained completed failure outcomes", len(retained))


if __name__ == "__main__":
    finalize()
