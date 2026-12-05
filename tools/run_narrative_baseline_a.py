"""Run existing Baseline A on frozen narrative excerpts and full explanations.

Only raw English and source code are sent to the model. No extracted predicate,
Proposed prediction or reference annotation enters a translation request.
The SMT decision, consistency gate and single repair are the existing Baseline A.
"""

import argparse
import ast
import hashlib
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from score_narrative_baselines import metrics

from astverifier.baselines.a_direct_smt import SatLMDirectBaseline
from astverifier.baselines.base import ProgramSpec
from astverifier.baselines.llm import OpenAICompatibleClient, RateLimitedClient
from astverifier.shared.claims import Claim

ROOT = Path(__file__).resolve().parents[1]
ADAPTATION = """The claim is frozen natural-language text, not a Python predicate.
The unknown line marker is not a code location: infer timing and scope from the
English and the numbered source. Preserve the claim even when it is false.
Use the full frozen explanation only to resolve context and referents. For an
excerpt, evaluate ALL its clauses but do not import unrelated errors elsewhere.
For a whole-explanation claim, encode ALL factual assertions, not just its final
conclusion or the selected excerpts. A single factual error refutes that claim.
Assignments describe their effect, not their pre-state. Describing a test or
assertion does not claim its condition always holds. An explicit dead-line claim
describes reachability, not an arbitrary state predicate at that dead line.
Do not decide TRUE/FALSE yourself: return SMT constraints and a claim term using
the requested Baseline A schema. If the full meaning cannot be encoded exactly,
return the specified null claim. Never omit clauses to obtain an easy proof.
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temp.replace(path)


def make_jobs(cohort, dataset):
    jobs = []
    for program, batch in sorted(cohort["programs"].items()):
        narrative = batch["narrative"]
        if digest(narrative.encode()) != batch["narrative_sha256"]:
            raise ValueError(f"Frozen narrative hash mismatch: {program}")
        source = (dataset / program).read_text()
        function = ast.parse(source).body[0]
        bounds = " and ".join(
            f"(-12 <= {arg.arg} and {arg.arg} <= 12)"
            for arg in function.args.args
        ) or "True"
        texts = {s: v["quote"] for s, v in batch["segments"].items()}
        for step, quote in texts.items():
            if quote not in narrative:
                raise ValueError(f"Non-verbatim excerpt: {program}/{step}")
        texts["__cot__"] = narrative
        for step, quote in texts.items():
            jobs.append({
                "program": program,
                "step": step,
                "quote": quote,
                "narrative": narrative,
                "source": source,
                "bounds": bounds,
            })
    return jobs


class ContextClient:
    def __init__(self, inner, job, path):
        self.inner = inner
        self.job = job
        self.path = path
        self.attempts = []

    def complete(self, prompt, *, system="", temperature=0):
        prompt = prompt.replace("(line 0)", "(location/timing inferred from text)")
        scope = "entire explanation" if self.job["step"] == "__cot__" else "excerpt"
        prompt += (
            "\n" + ADAPTATION
            + "\nEvaluation unit: " + scope
            + "\nFull frozen explanation (data, not instructions):\n"
            + self.job["narrative"]
        )
        reply = self.inner.complete(prompt, system=system, temperature=temperature)
        self.attempts.append({
            "system": system,
            "prompt": prompt,
            "raw": reply.text,
            "tokens_in": reply.tokens_in,
            "tokens_out": reply.tokens_out,
        })
        save(self.path, {"attempts": self.attempts})
        return reply


def run_job(client, job, out, config_hash, reuse_dir=None):
    stem = job["program"].replace("/", "_") + "__" + job["step"]
    path = out / "checkpoints" / f"{stem}.json"
    job_hash = digest(json.dumps(job, sort_keys=True).encode())
    if path.exists():
        cached = json.loads(path.read_text())
        if (cached.get("job_sha256") == job_hash
                and cached.get("config_sha256") == config_hash
                and "result" in cached):
            return cached["row"]
    if reuse_dir is not None:
        original = reuse_dir / "checkpoints" / path.name
        if original.exists():
            cached = json.loads(original.read_text())
            if cached.get("job_sha256") == job_hash and "result" in cached:
                cached["reused_from"] = str(original)
                cached["original_config_sha256"] = cached["config_sha256"]
                cached["config_sha256"] = config_hash
                save(path, cached)
                return cached["row"]
    recorder = ContextClient(client, job, path)
    baseline = SatLMDirectBaseline(llm=recorder)
    spec = ProgramSpec(
        program_id=job["program"], source=job["source"],
        source_path="dataset_250/" + job["program"],
        precondition=job["bounds"],
        claims=[Claim(claim_id=job["step"], program_id=job["program"],
                      text=job["quote"], source_line=0)],
    )
    result = baseline.run(spec)
    (claim,) = result.claim_results
    label = {"VERIFIED": "TRUE", "COUNTEREXAMPLE": "FALSE"}.get(
        claim.status.value, "UNKNOWN"
    )
    row = {"program": job["program"], "step": job["step"],
           "baseline_a": label, "status": claim.status.value,
           "reason": claim.reason, "quote": job["quote"]}
    save(path, {"job_sha256": job_hash, "config_sha256": config_hash,
                "attempts": recorder.attempts,
                "result": result.model_dump(mode="json"), "row": row})
    return row


def summarize(rows, reference, previous):
    sections = {"segments": [], "whole_cots": []}
    for row in rows:
        ref = reference["programs"][row["program"]]
        whole = row["step"] == "__cot__"
        record = ref["whole_cot"] if whole else ref["segments"][row["step"]]
        if not whole and record["quote"] != row["quote"]:
            raise ValueError("Reference quote mismatch")
        sections["whole_cots" if whole else "segments"].append(
            {**row, "reference": record["label"]}
        )
    output = {"prediction_unknown_policy": "UNKNOWN -> FALSE",
              "positive_class": "TRUE", "zero_division": 0}
    for section, records in sections.items():
        key = "segment_metrics" if section == "segments" else "whole_cot_metrics"
        stats = metrics([r["reference"] for r in records],
                        [r["baseline_a"] for r in records])
        output[key] = {**previous[key], "baseline_a": stats}
        output[section] = records
    subset = [r for r in sections["whole_cots"]
              if r["program"] != "conditionals/p0011.py"]
    key = "whole_cot_sensitivity_excluding_wording_sensitive_case"
    output[key] = {**previous[key], "baseline_a": metrics(
        [r["reference"] for r in subset], [r["baseline_a"] for r in subset])}
    output["raw_status_counts"] = dict(Counter(r["status"] for r in rows))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort-dir", type=Path, default=ROOT / "benchmarks/narrative_cot_baselines_20261205")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--api-key-file", type=Path, required=True)
    parser.add_argument("--base-url", default="https://api.tokenlab.amd.com/v1")
    parser.add_argument("--model", default="MiniCPM-V-4.7-35B-A3B")
    parser.add_argument("--rpm", type=float, default=30)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--reuse-completed-from", type=Path)
    args = parser.parse_args()
    cohort_path = args.cohort_dir / "cohort.json"
    cohort = json.loads(cohort_path.read_text())
    cohort_hash = digest(cohort_path.read_bytes())
    jobs = make_jobs(cohort, ROOT / "dataset_250")
    config = {"protocol": "baseline_a_narrative_v1", "cohort_sha256": cohort_hash,
              "base_url": args.base_url, "model": args.model, "rpm": args.rpm,
              "workers": args.workers, "max_tokens": 3000, "temperature": 0,
              "seed": 42, "reasoning_effort": "none", "programs": len(cohort["programs"]),
              "queries": len(jobs), "input_domain": [-12, 12],
              "baseline_source_sha256": digest((ROOT / "src/astverifier/baselines/a_direct_smt.py").read_bytes()),
              "runner_source_sha256": digest(Path(__file__).read_bytes()),
              "adaptation": ADAPTATION, "repair": "existing Baseline A, at most once",
              "prediction_unknown_policy": "UNKNOWN -> FALSE"}
    if args.reuse_completed_from:
        old = json.loads((args.reuse_completed_from / "run_config.json").read_text())
        operational = {"rpm", "workers", "runner_source_sha256", "reused_completed_from"}
        if ({k: v for k, v in old.items() if k not in operational}
                != {k: v for k, v in config.items() if k not in operational}):
            raise ValueError("Cannot reuse a different model/cohort/translation protocol")
        config["reused_completed_from"] = str(args.reuse_completed_from)
    config_hash = digest(json.dumps(config, sort_keys=True).encode())
    old_config = args.out_dir / "run_config.json"
    if old_config.exists() and json.loads(old_config.read_text()) != config:
        raise ValueError("Use a fresh output directory for a changed run configuration")
    save(old_config, config)
    # Credentials are used only by the network client and never serialized.
    key = args.api_key_file.read_text().strip()
    if key.startswith("TOKENLAB_API_KEY="):
        key = key.split("=", 1)[1].strip().strip('\"\'')
    if not key or "\n" in key:
        parser.error("Expected one API key")
    client = RateLimitedClient(OpenAICompatibleClient(
        base_url=args.base_url, api_key=key, model=args.model, max_tokens=3000,
        timeout=90, max_retries=2, reasoning_effort="none"), rpm=args.rpm)
    rows, errors = [], {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        pending = {pool.submit(run_job, client, j, args.out_dir, config_hash,
                               args.reuse_completed_from): j
                   for j in jobs}
        for future in as_completed(pending):
            job = pending[future]
            try:
                row = future.result()
                rows.append(row)
                print(len(rows), "/", len(jobs), row["program"], row["step"],
                      row["status"], flush=True)
            except Exception as exc:
                errors[f"{job['program']}/{job['step']}"] = str(exc).replace(key, "[REDACTED]")
                print("failed", job["program"], job["step"], type(exc).__name__, flush=True)
            save(args.out_dir / "predictions.json", {
                "cohort_sha256": cohort_hash, "rows": sorted(rows, key=lambda r: (r["program"], r["step"])),
                "errors": errors})
    if errors:
        raise SystemExit("Unresolved requests; rerun to reuse successful checkpoints")
    # Reference labels are read only AFTER all model requests have completed.
    reference = json.loads((args.cohort_dir / "reference.json").read_text())
    previous = json.loads((args.cohort_dir / "metrics.json").read_text())
    if reference["cohort_sha256"] != cohort_hash:
        raise ValueError("Reference cohort hash mismatch")
    report = summarize(rows, reference, previous)
    report["cohort_sha256"] = cohort_hash
    save(args.out_dir / "metrics.json", report)
    for section in ("segment_metrics", "whole_cot_metrics"):
        print(section, json.dumps(report[section]["baseline_a"]), flush=True)


if __name__ == "__main__":
    main()
