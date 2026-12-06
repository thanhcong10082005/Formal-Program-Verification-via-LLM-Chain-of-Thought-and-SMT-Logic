"""Same raw claims/context for Proposed scoped IR and Baseline A, no whole-CoT bundle."""

from __future__ import annotations

import argparse
import ast
import json
import random
import threading
import time
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from benchmark_claim250 import OUT, ROOT, check, exclusive_run, identity
from benchmark_narrative_250 import client, load, sha
from run_narrative_baseline_a import ContextClient, save
from run_scoped_ir_pilot import gather, verify

from astverifier.baselines.a_direct_smt import SatLMDirectBaseline
from astverifier.baselines.base import ProgramSpec
from astverifier.shared.claims import Claim

SMT_LOCK = threading.Lock()


class SerialA(SatLMDirectBaseline):
    def _decide(self, claim, payload):
        with SMT_LOCK:
            return super()._decide(claim, payload)


class Journal:
    def __init__(self, inner, path):
        self.inner = inner
        self.path = path
        self.records = load(path) if path.exists() else []

    def complete(self, prompt, *, system="", temperature=0):
        started = time.monotonic()
        r = {"prompt": prompt, "system": system}
        try:
            reply = self.inner.complete(prompt, system=system, temperature=temperature)
            r.update(
                raw=reply.text,
                tokens_in=reply.tokens_in,
                tokens_out=reply.tokens_out,
                finish_reason=getattr(reply, "finish_reason", None),
            )
            if r["finish_reason"] == "length":
                raise RuntimeError("OUTPUT_TRUNCATED")
            return reply
        except Exception as exc:
            r["error_type"] = type(exc).__name__
            raise
        finally:
            r["elapsed_seconds"] = time.monotonic() - started
            self.records.append(r)
            save(self.path, self.records)


def result_name(p, k):
    return identity(p)[:-5] + "__claim_" + k + ".json"


def reference_lock(out):
    ref = load(out / "reference.json")
    if ref.get("status") != "LOCKED_BEFORE_METHODS":
        raise ValueError("Claim references must be locked before methods")
    for name in ["cohort", "protocol"]:
        if ref[name + "_sha256"] != sha((out / (name + ".json")).read_bytes()):
            raise ValueError("Reference identity mismatch")
    freeze_path = out / "freeze_manifest.json"
    if sha(freeze_path.read_bytes()) != ref["freeze_manifest_sha256"]:
        raise ValueError("Freeze manifest changed")
    for p, h in load(freeze_path)["files_sha256"].items():
        if sha((ROOT / p).read_bytes()) != h:
            raise ValueError("Frozen implementation changed: " + p)
    return sha((out / "reference.json").read_bytes())


def run_one(llm, out, m, p, k, b, config_hash):
    folder = out / "methods" / m
    name = result_name(p, k)
    dest = folder / "results" / name
    quote = b["segments"][k]["quote"]
    qh = sha(quote.encode())
    if dest.exists():
        row = load(dest)
        if (
            row["config_sha256"] != config_hash
            or row["quote_sha256"] != qh
            or row["narrative_sha256"] != b["narrative_sha256"]
        ):
            raise ValueError("Cached method input differs")
        return row
    started = time.monotonic()
    journal = Journal(llm, folder / "requests" / name)
    row = {
        "program": p,
        "claim_id": k,
        "method": m,
        "quote": quote,
        "quote_sha256": qh,
        "narrative_sha256": b["narrative_sha256"],
        "config_sha256": config_hash,
    }
    stage = "translation"
    try:
        if m == "proposed_scoped_ir":
            # Every HTTP request sees ONE claim, and exactly the original full
            # CoT for context, as in the 15-program scoped-IR experiment.
            batch = {**b, "segments": {k: b["segments"][k]}}
            payload = gather(
                journal, p, batch, folder / "checkpoints" / identity(p) / k
            )
            stage = "verification"
            with SMT_LOCK:
                result = verify(payload)
            item = result["rows"][k]
            label = item["label"]
            reason = item.get("unsupported_reason")
            cause = (
                (
                    "UPSTREAM_API_OR_SERIALIZATION"
                    if str(reason or "").startswith("UPSTREAM_ERROR:")
                    else "COMPILE_OR_INTENT"
                    if reason
                    else "FIDELITY_AUDIT"
                    if not item.get("audit_pass")
                    else "SMT_OR_COVERAGE"
                )
                if label == "UNKNOWN"
                else None
            )
            row.update(label=label, unknown_cause=cause, result=result)
        else:
            source = (ROOT / "dataset_250" / p).read_text()
            fn = ast.parse(source).body[0]
            bounds = (
                " and ".join(
                    f"(-12 <= {a.arg} and {a.arg} <= 12)" for a in fn.args.args
                )
                or "True"
            )
            job = {
                "program": p,
                "step": k,
                "quote": quote,
                "narrative": b["narrative"],
                "source": source,
                "bounds": bounds,
            }
            recorder = ContextClient(journal, job, folder / "checkpoints" / name)
            spec = ProgramSpec(
                program_id=p,
                source=source,
                source_path="dataset_250/" + p,
                precondition=bounds,
                claims=[Claim(claim_id=k, program_id=p, text=quote, source_line=0)],
            )
            result = SerialA(llm=recorder).run(spec)
            (item,) = result.claim_results
            label = {"VERIFIED": "TRUE", "COUNTEREXAMPLE": "FALSE"}.get(
                item.status.value, "UNKNOWN"
            )
            row.update(
                label=label,
                unknown_cause=item.status.value if label == "UNKNOWN" else None,
                result=result.model_dump(mode="json"),
            )
    except Exception as exc:
        # Failed translations/checks remain explicit UNKNOWN outcomes for BOTH
        # methods, including invalid lines, truncation and exhausted HTTP retries.
        # No verdict is resampled and no exception is silently dropped.
        truncated = any(c.get("finish_reason") == "length" for c in journal.records)
        row.update(
            label="UNKNOWN",
            unknown_cause="OUTPUT_TRUNCATED"
            if truncated
            else "IR_OR_CHECKER_EXCEPTION"
            if isinstance(exc, StopIteration | ValueError | TypeError | KeyError)
            else "UPSTREAM_API_OR_RUNTIME",
            result={
                "failed_stage": stage,
                "exception_type": type(exc).__name__,
                "traceback_frames": traceback.format_tb(exc.__traceback__),
            },
        )
    row["elapsed_seconds"] = time.monotonic() - started
    save(dest, row)
    return row


def run(out, keyfile):
    config, manifest, _ = check(out)
    rh = reference_lock(out)
    cohort = load(out / "cohort.json")["programs"]
    if set(cohort) != set(manifest):
        raise ValueError("All250 programs required")
    run_config = {
        "protocol_sha256": sha((out / "protocol.json").read_bytes()),
        "cohort_sha256": sha((out / "cohort.json").read_bytes()),
        "reference_sha256": rh,
        "runner_sha256": sha(Path(__file__).read_bytes()),
        "methods": config["methods"],
        "unit": "individual frozen claim; both see identical raw quote and full context; no whole-CoT verdicts",
        "failure_policy": "Every failed translation/check including deterministic compiler exceptions and output truncation is UNKNOWN; no resampling completed outputs.",
    }
    path = out / "method_run_config.json"
    if path.exists() and load(path) != run_config:
        raise ValueError("Run config changed")
    save(path, run_config)
    ch = sha(json.dumps(run_config, sort_keys=True).encode())
    jobs = [
        (m, p, k)
        for p, b in cohort.items()
        for k in b["segments"]
        for m in config["methods"]
    ]
    random.Random(20261206).shuffle(jobs)
    llm = client({**config, "effective_rpm": config["method_rpm"]}, keyfile)
    rows = []
    errors = {}
    counts = Counter()
    with ThreadPoolExecutor(max_workers=config["method_workers"]) as pool:
        futures = {
            pool.submit(run_one, llm, out, m, p, k, cohort[p], ch): (m, p, k)
            for m, p, k in jobs
        }
        for future in as_completed(futures):
            m, p, k = futures[future]
            try:
                r = future.result()
                rows.append({key: value for key, value in r.items() if key != "result"})
                counts[m + ":" + r["label"]] += 1
                print(
                    "claim verdict",
                    len(rows),
                    "/",
                    len(jobs),
                    m,
                    p,
                    k,
                    r["label"],
                    flush=True,
                )
            except Exception as exc:
                errors[m + "::" + p + "::" + k] = type(exc).__name__
            save(
                out / "method_status.json",
                {
                    "completed": len(rows),
                    "total": len(jobs),
                    "unit": "method-claim verdicts; 2 per claim",
                    "programs": 250,
                    "claims": len(jobs) // 2,
                    "counts": dict(counts),
                    "orchestration_errors": errors,
                },
            )
    if errors:
        raise SystemExit("Resolve orchestration errors; no claim may be dropped")
    check(out)
    if reference_lock(out) != rh:
        raise ValueError("Reference changed during run")
    save(
        out / "predictions.json",
        {
            "config_sha256": ch,
            "rows": sorted(
                rows, key=lambda r: (r["program"], r["claim_id"], r["method"])
            ),
            "errors": {},
        },
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--api-key-file", type=Path, default=ROOT / "amdapi.txt")
    a = p.parse_args()
    with exclusive_run(a.out, "claim method evaluation"):
        run(a.out, a.api_key_file)


if __name__ == "__main__":
    main()
