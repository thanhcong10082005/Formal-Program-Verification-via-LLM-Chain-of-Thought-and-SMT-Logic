"""Frozen 250-program benchmark; references locked before either evaluated method.

Stages are explicit: init -> generate -> export-review -> lock-reference -> run -> score.
Reference labels must be independently reviewed, never produced by either method.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from run_narrative_baseline_a import save
from run_narrative_cot_pilot import GENERATION_PROMPT

from astverifier.baselines.llm import OpenAICompatibleClient, RateLimitedClient

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "benchmarks/narrative_cot_250_20261205"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_text())


def source_files():
    return [
        "src/astverifier/core/scoped_ir.py",
        "src/astverifier/core/claim_ir.py",
        "src/astverifier/core/executor.py",
        "src/astverifier/core/pipeline.py",
        "src/astverifier/core/obligations.py",
        "src/astverifier/core/binding.py",
        "src/astverifier/shared/prover.py",
        "src/astverifier/shared/schemas.py",
        "src/astverifier/baselines/a_direct_smt.py",
        "tools/run_scoped_ir_pilot.py",
        "tools/run_narrative_baseline_a.py",
    ]


def init(out):
    ids = load(ROOT / "dataset_250/program_ids_250.json")
    if len(ids) != 250 or len(set(ids)) != 250:
        raise ValueError("Expected250 unique programs")
    pilot = load(ROOT / "benchmarks/narrative_cot_baselines_20261205/cohort.json")
    manifest = {
        p: {
            "source_sha256": sha((ROOT / "dataset_250" / p).read_bytes()),
            "category": p.split("/")[0],
            "split": "development15" if p in pilot["programs"] else "evaluation235",
        }
        for p in ids
    }
    config = {
        "protocol": "narrative_250_v1",
        "input_domain": [-12, 12],
        "primary_unit": "entire frozen natural-language CoT, all factual assertions",
        "programs": 250,
        "splits": {"development15": 15, "evaluation235": 235},
        "unknown_prediction_mapping": "FALSE",
        "positive_class": "TRUE",
        "methods": ["proposed_scoped_ir", "baseline_a"],
        "reference_source": "Assistant semantic review of frozen prose and actual code, with independent CPython checks. AI-reviewed, not human gold; no method predictions/votes used.",
        "reference_lock_required_before_methods": True,
        "model": "MiniCPM-V-4.7-35B-A3B",
        "base_url": "https://api.tokenlab.amd.com/v1",
        "temperature": 0,
        "seed": 42,
        "requested_rpm_ceiling": 30,
        "effective_rpm": 15,
        "workers": 4,
        "generation_max_tokens": 1200,
        "method_max_tokens": 3000,
        "generation_prompt": GENERATION_PROMPT,
        "reuse_15_narratives_from": "benchmarks/narrative_cot_baselines_20261205/cohort.json",
        "no_tuning_on_evaluation235": True,
        "report": [
            "all250",
            "evaluation235",
            "development15",
            "by_category",
            "raw_UNKNOWN_causes",
            "confusion_matrix",
            "accuracy",
            "f1_TRUE",
            "macro_F1",
            "per_method_latency_tokens_requests",
        ],
        "source_sha256": {p: sha((ROOT / p).read_bytes()) for p in source_files()},
    }
    for name, value in [("manifest.json", manifest), ("protocol.json", config)]:
        path = out / name
        if path.exists() and load(path) != value:
            raise ValueError("Frozen manifest/protocol differs; use new directory")
        save(path, value)
    narratives = out / "narratives"
    narratives.mkdir(exist_ok=True)
    for p, b in pilot["programs"].items():
        path = narratives / (p.replace("/", "_") + ".json")
        value = {
            "program": p,
            "source_sha256": manifest[p]["source_sha256"],
            "narrative": b["narrative"],
            "narrative_sha256": sha(b["narrative"].encode()),
            "reused_from": config["reuse_15_narratives_from"],
        }
        if path.exists() and load(path) != value:
            raise ValueError("Reused narrative changed")
        save(path, value)
    print("Frozen250 programs; reused15 CoTs;235 remaining.", flush=True)


class MetadataClient(OpenAICompatibleClient):
    def _parse_response(self, data):
        reply = super()._parse_response(data)
        reply.finish_reason = (data.get("choices") or [{}])[0].get("finish_reason")
        return reply


def client(config, keyfile, *, narrative=False):
    key = keyfile.read_text().strip()
    if key.startswith("TOKENLAB_API_KEY="):
        key = key.split("=", 1)[1].strip().strip("\"'")
    if not key or "\n" in key:
        raise ValueError("Expected one API key")
    return RateLimitedClient(
        MetadataClient(
            base_url=config["base_url"],
            model=config["model"],
            api_key=key,
            max_tokens=config["generation_max_tokens"]
            if narrative
            else config["method_max_tokens"],
            timeout=60,
            max_retries=2,
            seed=config["seed"],
            reasoning_effort="none",
            response_format=None if narrative else {"type": "json_object"},
        ),
        rpm=config["effective_rpm"],
    )


def check_sources(out):
    config = load(out / "protocol.json")
    manifest = load(out / "manifest.json")
    for p, row in manifest.items():
        if sha((ROOT / "dataset_250" / p).read_bytes()) != row["source_sha256"]:
            raise ValueError("Dataset changed: " + p)
    for p, h in config["source_sha256"].items():
        if sha((ROOT / p).read_bytes()) != h:
            raise ValueError("Frozen implementation changed: " + p)
    return config, manifest


def generate_one(llm, out, config, program, row):
    path = out / "narratives" / (program.replace("/", "_") + ".json")
    if path.exists():
        data = load(path)
        if (
            data["source_sha256"] != row["source_sha256"]
            or sha(data["narrative"].encode()) != data["narrative_sha256"]
        ):
            raise ValueError("Narrative/source cache hash mismatch")
        return data
    source = (ROOT / "dataset_250" / program).read_text()
    prompt = config["generation_prompt"] + "\n".join(
        f"{i}: {s}" for i, s in enumerate(source.splitlines(), 1)
    )
    started = time.monotonic()
    reply = llm.complete(
        prompt,
        system="Write only the requested natural code explanation. Do not emit JSON.",
        temperature=0,
    )
    text = reply.text.strip()
    # Never silently repair/truncate the source CoT. Incomplete generation is a
    # transport failure; successful text is immutable and reused on every resume.
    record = {
        "program": program,
        "source_sha256": row["source_sha256"],
        "prompt": prompt,
        "raw": reply.text,
        "tokens_in": reply.tokens_in,
        "tokens_out": reply.tokens_out,
        "finish_reason": getattr(reply, "finish_reason", None),
        "elapsed_seconds": time.monotonic() - started,
    }
    if not text or getattr(reply, "finish_reason", None) == "length":
        save(
            out
            / "generation_failures"
            / (program.replace("/", "_") + f"_{time.time_ns()}.json"),
            record,
        )
        raise ValueError("Empty or output-truncated narrative; no CoT frozen")
    record.update(narrative=text, narrative_sha256=sha(text.encode()))
    save(path, record)
    return record


def generate(out, keyfile):
    config, manifest = check_sources(out)
    llm = client(config, keyfile, narrative=True)
    errors = {}
    completed = 0
    with ThreadPoolExecutor(max_workers=config["workers"]) as pool:
        jobs = {
            pool.submit(generate_one, llm, out, config, p, r): p
            for p, r in manifest.items()
        }
        for future in as_completed(jobs):
            p = jobs[future]
            try:
                future.result()
                completed += 1
                print("CoT", completed, "/250", p, flush=True)
            except Exception as exc:
                # No credentials or response headers are serialized here.
                errors[p] = type(exc).__name__
                token = llm._inner.api_key
                detail = str(exc).replace(token, "[REDACTED]") if token else str(exc)
                save(
                    out
                    / "generation_failures"
                    / (p.replace("/", "_") + f"_transport_{time.time_ns()}.json"),
                    {"program": p, "error_type": type(exc).__name__, "detail": detail},
                )
                print("failed", p, type(exc).__name__, flush=True)
            save(
                out / "generation_status.json",
                {"completed": completed, "total": 250, "errors": errors},
            )
    if errors:
        raise SystemExit("Generation incomplete; rerun to reuse frozen successes")
    programs = {}
    for p in manifest:
        n = load(out / "narratives" / (p.replace("/", "_") + ".json"))
        programs[p] = {
            "narrative": n["narrative"],
            "narrative_sha256": n["narrative_sha256"],
            "source_sha256": manifest[p]["source_sha256"],
            "split": manifest[p]["split"],
            "segments": {"__cot__": {"quote": n["narrative"]}},
        }
    cohort = {
        "input_domain": [-12, 12],
        "protocol": "narrative_250_v1",
        "programs": programs,
    }
    path = out / "cohort.json"
    if path.exists() and load(path) != cohort:
        raise ValueError("Frozen cohort differs")
    save(path, cohort)
    print("Frozen250 complete CoTs; cohort sha256", sha(path.read_bytes()), flush=True)


def export_review(out, start, stop, unreviewed=False):
    manifest = load(out / "manifest.json")
    ids = list(manifest)
    if unreviewed:
        reviewed = (
            load(out / "reference_draft.json")["programs"]
            if (out / "reference_draft.json").exists()
            else {}
        )
        ids = [
            p
            for p in ids
            if p not in reviewed
            and (out / "narratives" / (p.replace("/", "_") + ".json")).exists()
        ]
    ids = ids[start:stop]
    for p in ids:
        path = out / "narratives" / (p.replace("/", "_") + ".json")
        if not path.exists():
            continue
        print("\n===", p, manifest[p]["split"])
        print(
            "\n".join(
                f"{i}: {s}"
                for i, s in enumerate(
                    (ROOT / "dataset_250" / p).read_text().splitlines(), 1
                )
            )
        )
        print("COT:", load(path)["narrative"])
        evidence_path = out / "reference_evidence" / path.name
        if evidence_path.exists():
            evidence = load(evidence_path)
            print(
                "CPYTHON:",
                json.dumps(
                    {
                        k: evidence.get(k)
                        for k in (
                            "inputs_tried",
                            "exhaustive_inputs",
                            "all_executions_finished",
                            "outcomes",
                            "witnesses",
                        )
                    }
                ),
            )


def lock_reference(out):
    config, manifest = check_sources(out)
    cohort = load(out / "cohort.json")
    ref = load(out / "reference_draft.json")
    if set(ref["programs"]) != set(manifest):
        raise ValueError("Reference must cover all250 without exclusions")
    for p, r in ref["programs"].items():
        if (
            r["label"] not in ("TRUE", "FALSE")
            or not r.get("reason")
            or r.get("narrative_sha256") != cohort["programs"][p]["narrative_sha256"]
        ):
            raise ValueError("Invalid independent review: " + p)
        if r["label"] == "FALSE" and not r.get("false_quote"):
            raise ValueError("FALSE reference needs exact offending quote")
        if (
            r.get("false_quote")
            and r["false_quote"] not in cohort["programs"][p]["narrative"]
        ):
            raise ValueError("Nonverbatim false evidence")
    if (out / "methods").exists():
        raise ValueError("Cannot first lock labels after method execution")
    locked = {
        **ref,
        "cohort_sha256": sha((out / "cohort.json").read_bytes()),
        "protocol_sha256": sha((out / "protocol.json").read_bytes()),
        "status": "LOCKED_BEFORE_METHODS",
    }
    path = out / "reference.json"
    if path.exists() and load(path) != locked:
        raise ValueError("Reference already locked")
    save(path, locked)
    print(
        "Reference locked",
        dict(Counter(r["label"] for r in ref["programs"].values())),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage", choices=["init", "generate", "review", "lock-reference"]
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--api-key-file", type=Path, default=ROOT / "amdapi.txt")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--unreviewed", action="store_true")
    parser.add_argument("--stop", type=int, default=10)
    args = parser.parse_args()
    if args.stage == "init":
        init(args.out)
    elif args.stage == "generate":
        generate(args.out, args.api_key_file)
    elif args.stage == "review":
        export_review(args.out, args.start, args.stop, args.unreviewed)
    elif args.stage == "lock-reference":
        lock_reference(args.out)


if __name__ == "__main__":
    main()
