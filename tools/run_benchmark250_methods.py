"""Paired evaluation of frozen whole-CoTs; reference must be locked beforehand."""

from __future__ import annotations

import argparse
import ast
import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from benchmark_narrative_250 import DEFAULT_OUT, ROOT, check_sources, client, load, sha
from run_narrative_baseline_a import ContextClient, save
from run_scoped_ir_pilot import gather, verify

from astverifier.baselines.a_direct_smt import SatLMDirectBaseline
from astverifier.baselines.base import ProgramSpec
from astverifier.shared.claims import Claim

SMT_LOCK = threading.Lock()


class SerialSatLM(SatLMDirectBaseline):
    def _decide(self, claim, payload):
        # Transport calls stay parallel. Every operation in the native Z3
        # global context (including Proposed verification) shares this lock.
        with SMT_LOCK:
            return super()._decide(claim, payload)


class JournalClient:
    def __init__(self, inner, path):
        self.inner = inner
        self.path = path
        self.records = load(path) if path.exists() else []

    def complete(self, prompt, *, system="", temperature=0):
        started = time.monotonic()
        rec = {"prompt_sha256": sha((system + "\n" + prompt).encode())}
        try:
            reply = self.inner.complete(prompt, system=system, temperature=temperature)
            rec.update(
                tokens_in=reply.tokens_in,
                tokens_out=reply.tokens_out,
                finish_reason=getattr(reply, "finish_reason", None),
            )
            if getattr(reply, "finish_reason", None) == "length":
                raise RuntimeError("OUTPUT_TRUNCATED")
            return reply
        except Exception as exc:
            rec["error_type"] = type(exc).__name__
            raise
        finally:
            rec["elapsed_seconds"] = time.monotonic() - started
            self.records.append(rec)
            save(self.path, self.records)


def identity(out, program):
    return program.replace("/", "_") + ".json"


def get_reference_lock(out):
    path = out / "reference.json"
    if not path.exists():
        raise ValueError("Independent reference must be locked before method execution")
    ref = load(path)
    if ref.get("status") != "LOCKED_BEFORE_METHODS":
        raise ValueError("Reference is not locked")
    if ref["cohort_sha256"] != sha((out / "cohort.json").read_bytes()) or ref[
        "protocol_sha256"
    ] != sha((out / "protocol.json").read_bytes()):
        raise ValueError("Reference/cohort/protocol digest mismatch")
    return sha(path.read_bytes())


def run_job(llm, out, method, program, batch, config_hash):
    folder = out / "methods" / method
    result_path = folder / "results" / identity(out, program)
    if result_path.exists():
        row = load(result_path)
        if (
            row["config_sha256"] != config_hash
            or row["narrative_sha256"] != batch["narrative_sha256"]
        ):
            raise ValueError("Method cache identity mismatch")
        return {"cached": row}
    start = time.monotonic()
    journal = JournalClient(llm, folder / "requests" / identity(out, program))
    if method == "proposed_scoped_ir":
        checkpoints = folder / "checkpoints"
        checkpoints.mkdir(parents=True, exist_ok=True)
        payload = gather(journal, program, batch, checkpoints)
        return {
            "program": program,
            "method": method,
            "batch": payload,
            "started": start,
        }
    source = (ROOT / "dataset_250" / program).read_text()
    fn = ast.parse(source).body[0]
    bounds = (
        " and ".join(f"(-12 <= {a.arg} and {a.arg} <=12)" for a in fn.args.args)
        or "True"
    )
    text = batch["narrative"]
    job = {
        "program": program,
        "step": "__cot__",
        "quote": text,
        "narrative": text,
        "source": source,
        "bounds": bounds,
    }
    recorder = ContextClient(
        journal, job, folder / "checkpoints" / identity(out, program)
    )
    spec = ProgramSpec(
        program_id=program,
        source=source,
        source_path="dataset_250/" + program,
        precondition=bounds,
        claims=[
            Claim(claim_id="__cot__", program_id=program, text=text, source_line=0)
        ],
    )
    result = SerialSatLM(llm=recorder).run(spec)
    (item,) = result.claim_results
    row = {
        "program": program,
        "method": method,
        "label": {"VERIFIED": "TRUE", "COUNTEREXAMPLE": "FALSE"}.get(
            item.status.value, "UNKNOWN"
        ),
        "unknown_cause": item.status.value
        if item.status.value not in ("VERIFIED", "COUNTEREXAMPLE")
        else None,
        "narrative_sha256": batch["narrative_sha256"],
        "config_sha256": config_hash,
        "elapsed_seconds": time.monotonic() - start,
        "result": result.model_dump(mode="json"),
    }
    save(result_path, row)
    return {"cached": row}


def finish_proposed(out, job, config_hash):
    with SMT_LOCK:
        result = verify(job["batch"])
    row = result["rows"]["__cot__"]
    cause = None
    if row["label"] == "UNKNOWN":
        cause = (
            "UPSTREAM_API"
            if str(row.get("unsupported_reason", "")).startswith("UPSTREAM_ERROR:")
            else "COMPILE_INTENT_SCOPE"
            if row.get("unsupported_reason")
            else "FIDELITY_AUDIT"
            if not row["audit_pass"]
            else "SMT_OR_COVERAGE"
        )
    output = {
        "program": job["program"],
        "method": job["method"],
        "label": row["label"],
        "unknown_cause": cause,
        "narrative_sha256": result["narrative_sha256"],
        "config_sha256": config_hash,
        "elapsed_seconds": time.monotonic() - job["started"],
        "result": result,
    }
    save(
        out / "methods" / job["method"] / "results" / identity(out, job["program"]),
        output,
    )
    return output


def run(out, keyfile):
    config, manifest = check_sources(out)
    reference_hash = get_reference_lock(out)
    cohort = load(out / "cohort.json")
    if set(cohort["programs"]) != set(manifest):
        raise ValueError("Cohort must contain all250 programs")
    run_config = {
        "protocol_sha256": sha((out / "protocol.json").read_bytes()),
        "cohort_sha256": sha((out / "cohort.json").read_bytes()),
        "reference_sha256": reference_hash,
        "runner_sha256": sha(Path(__file__).read_bytes()),
        "methods": config["methods"],
        "schedule": "seeded shuffled paired jobs, shared limiter and Z3 mutex",
        "whole_cot_adaptation": "Existing scoped IR on one __cot__ excerpt equal to the entire CoT, without dropping text or introducing selected-only summaries. Existing Baseline A whole-CoT adaptation.",
    }
    path = out / "method_run_config.json"
    if path.exists() and load(path) != run_config:
        raise ValueError("Method run config changed")
    save(path, run_config)
    config_hash = sha(json.dumps(run_config, sort_keys=True).encode())
    jobs = [(m, p) for p in manifest for m in config["methods"]]
    random.Random(20261205).shuffle(jobs)
    llm = client(config, keyfile)
    rows = {}
    errors = {}
    with ThreadPoolExecutor(max_workers=config["workers"]) as pool:
        futures = {
            pool.submit(run_job, llm, out, m, p, cohort["programs"][p], config_hash): (
                m,
                p,
            )
            for m, p in jobs
        }
        for future in as_completed(futures):
            m, p = futures[future]
            key = m + "::" + p
            try:
                payload = future.result()
                row = (
                    payload["cached"]
                    if "cached" in payload
                    else finish_proposed(out, payload, config_hash)
                )
                rows[key] = row
                print("method", len(rows), "/500", m, p, row["label"], flush=True)
            except Exception as exc:
                # No program is removed from evaluation; orchestration failures
                # remain distinct and require resume before final metrics.
                errors[key] = type(exc).__name__
                print("failed method", m, p, type(exc).__name__, flush=True)
            save(
                out / "method_status.json",
                {"completed": len(rows), "total": 500, "errors": errors},
            )
    if errors:
        raise SystemExit("Resume unresolved method requests before scoring")
    if sha((out / "reference.json").read_bytes()) != reference_hash:
        raise ValueError("Reference changed during methods")
    save(
        out / "predictions.json",
        {
            "config_sha256": config_hash,
            "rows": sorted(rows.values(), key=lambda r: (r["program"], r["method"])),
            "errors": errors,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--api-key-file", type=Path, default=ROOT / "amdapi.txt")
    args = parser.parse_args()
    run(args.out, args.api_key_file)


if __name__ == "__main__":
    main()
