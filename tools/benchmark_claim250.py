"""Claim-level corpus, independent references and pre-verdict locking for 250 CoTs."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from pathlib import Path

from benchmark_narrative_250 import ROOT, client, load, sha, source_files
from run_narrative_baseline_a import save

from astverifier.baselines.llm import parse_json

OUT = ROOT / "benchmarks/claim_cot_250_20261206"
ORIGINAL = ROOT / "benchmarks/narrative_cot_250_20261205"
PILOT = ROOT / "benchmarks/narrative_cot_baselines_20261205"
MINE = """Extract the factual assertions from this FROZEN code walkthrough, including
its incorrect statements. Do NOT judge truth, consult code, correct, rewrite or
add facts. Extract every explicit factual assertion, not just easy state facts:
assignments, conditions being tested, branches, loop counts, invariants, failure
conditions, termination, reachability and conclusions. No fixed number of claims.
Split independent assertions where a contiguous exact substring permits this,
but retain all antecedents, quantifiers, timing and referents in their original
context. Never turn a conditional conclusion into an unconditional claim.
source_quote MUST be a nonempty EXACT CONTIGUOUS substring of the walkthrough.
The full unchanged walkthrough will accompany every quote in later evaluation.
Do not output predicates, SMT, IR, truth labels or new explanations. Keep false
statements and explicit self-corrections as written, with context. Deduplicate
identical meanings, not distinct conditions. Only nonfactual/meta prose may be
listed as nonclaims; do not omit hard-to-formalize facts.
Return JSON {"claims":[{"source_quote":"exact substring","text":"brief meaning"}],
"nonclaims":[{"source_quote":"exact substring","reason":"nonfactual or duplicate"}]}.
Frozen walkthrough:\n"""


COVERAGE = """Audit ONLY extraction coverage of factual assertions in a frozen walkthrough.
Do not judge factual correctness, consult code, or generate IR/SMT/labels. Check
whether explicit factual meaning is omitted from the selected quotes. Include
conclusions, loop counts, failure cases, statements later self-corrected, and
hard-to-formalize facts. Do not add duplicate meanings already covered in context.
Return JSON {"additional_claims":[{"source_quote":"exact contiguous substring",
"text":"brief meaning"}],"reason":"coverage findings"}. An empty list is allowed.
"""


@contextmanager
def exclusive_run(out, stage):
    out.mkdir(parents=True, exist_ok=True)
    with (out / ".active-run.lock").open("a+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(
                "Another claim-benchmark process already owns the shared API stage lock"
            ) from exc
        handle.seek(0)
        handle.truncate()
        handle.write(json.dumps({"pid": os.getpid(), "stage": stage}))
        handle.flush()
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def init(out):
    base = load(ORIGINAL / "cohort.json")
    manifest = load(ORIGINAL / "manifest.json")
    config = {
        "protocol": "claim_250_v1",
        "unit": "one frozen extracted quote/claim with full unchanged CoT context",
        "input_domain": [-12, 12],
        "positive_class": "TRUE",
        "unknown_mapping": "FALSE",
        "base_url": "https://api.tokenlab.amd.com/v1",
        "model": "MiniCPM-V-4.7-35B-A3B",
        "seed": 42,
        "effective_rpm": 18,
        "initial_mining_rpm": 30,
        "requested_rpm_ceiling": 30,
        "workers": 4,
        "method_workers": 8,
        "method_rpm": 18,
        "method_pacing_reason": "Requested ceiling30; conservative18 avoids the endpoint20/minute behavior observed in the prior run. Extraction remains capped30 with4 workers.",
        "generation_max_tokens": 6000,
        "method_max_tokens": 3000,
        "splits": {"development15": 15, "evaluation235": 235},
        "legacy_15": "Reuse exact 72 original pilot quotes and labels; report separately from new extraction on235.",
        "mining_prompt": MINE,
        "coverage_prompt": COVERAGE,
        "reference_protocol": "Assistant reviews original source and raw quotes with full CoT context before either method; no method verdict or IR used.",
        "original_corpus_sha256": sha((ORIGINAL / "cohort.json").read_bytes()),
        "source_sha256": {p: sha((ROOT / p).read_bytes()) for p in source_files()},
        "methods": ["proposed_scoped_ir", "baseline_a"],
        "whole_cot_previous_run": "Interrupted, not pooled with claim-level results.",
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, value in [("protocol.json", config), ("manifest.json", manifest)]:
        path = out / name
        if path.exists() and load(path) != value:
            raise ValueError("Existing protocol differs")
        save(path, value)
    pilot = load(PILOT / "cohort.json")
    for p, b in pilot["programs"].items():
        if b["narrative"] != base["programs"][p]["narrative"]:
            raise ValueError("Pilot CoT mismatch")
        segments = {
            k: {
                "quote": s["quote"],
                "normalized_text": None,
                "source_span": span(b["narrative"], s["quote"]),
            }
            for k, s in b["segments"].items()
        }
        record = {
            "program": p,
            "narrative_sha256": b["narrative_sha256"],
            "segments": segments,
            "nonclaims": [],
            "reused_pilot": True,
        }
        dest = out / "extraction" / identity(p)
        if dest.exists() and load(dest) != record:
            raise ValueError("Pilot claims changed")
        save(dest, record)
    print("Initialized claim-level250; exact72 pilot claims reused", flush=True)


def identity(program):
    return program.replace("/", "_") + ".json"


def span(text, quote):
    if not isinstance(quote, str) or not quote.strip() or quote not in text:
        raise ValueError("Claim must be an exact nonempty quote")
    start = text.index(quote)
    return {"start": start, "end": start + len(quote)}


def check(out):
    config = load(out / "protocol.json")
    manifest = load(out / "manifest.json")
    if sha((ORIGINAL / "cohort.json").read_bytes()) != config["original_corpus_sha256"]:
        raise ValueError("Original CoT corpus changed")
    for p, r in manifest.items():
        if sha((ROOT / "dataset_250" / p).read_bytes()) != r["source_sha256"]:
            raise ValueError("Code changed")
    for p, h in config["source_sha256"].items():
        if sha((ROOT / p).read_bytes()) != h:
            raise ValueError("Evaluated implementation changed")
    return config, manifest, load(ORIGINAL / "cohort.json")["programs"]


def parse_extraction_json(raw):
    try:
        return parse_json(raw)
    except ValueError:
        # Serialization-only: invalid JSON escapes in literal LaTeX (e.g. \_)
        # retain their backslash. Source quotes still require exact span matches.
        repaired = re.sub(
            r'\\(?!["\\/bfnrt]|u[0-9A-Fa-f]{4})', lambda match: "\\\\", raw
        )
        if repaired == raw:
            raise
        return parse_json(repaired)


def compile_extraction(p, b, data):
    if not isinstance(data.get("claims"), list) or not data["claims"]:
        raise ValueError("Missing nonempty claims")
    segments, seen = {}, set()
    for item in data["claims"]:
        q = item["source_quote"]
        try:
            source_span = span(b["narrative"], q)
        except ValueError as exc:
            raise ValueError(
                "Nonverbatim factual quote; copy its complete contiguous original text without ellipses: "
                + repr(q)
            ) from exc
        if q in seen:
            continue
        seen.add(q)
        segments[str(len(segments) + 1)] = {
            "quote": q,
            "normalized_text": item.get("text"),
            "source_span": source_span,
        }
    nonclaims, invalid_metadata = [], []
    for item in data.get("nonclaims", []):
        if (
            isinstance(item, dict)
            and isinstance(item.get("source_quote"), str)
            and item["source_quote"] in b["narrative"]
        ):
            nonclaims.append(item)
        else:
            invalid_metadata.append(item)
    return {
        "program": p,
        "narrative_sha256": b["narrative_sha256"],
        "segments": segments,
        "nonclaims": nonclaims,
        "invalid_nonclaim_metadata": invalid_metadata,
        "reused_pilot": False,
    }


def mine_one(llm, out, p, b):
    dest = out / "extraction" / identity(p)
    if dest.exists():
        r = load(dest)
        if r["narrative_sha256"] != b["narrative_sha256"]:
            raise ValueError("Cached CoT mismatch")
        for s in r["segments"].values():
            if span(b["narrative"], s["quote"]) != s["source_span"]:
                raise ValueError("Cached quote changed")
        return r
    request_path = out / "mining_requests" / identity(p)
    attempts = load(request_path) if request_path.exists() else []
    prompt = MINE + b["narrative"]
    if attempts:
        old = attempts[-1]
        try:
            if old.get("finish_reason") == "length":
                raise ValueError("Truncated extraction")
            record = compile_extraction(p, b, parse_extraction_json(old["raw"]))
            save(dest, record)
            return record
        except (ValueError, TypeError, KeyError) as exc:
            prompt += (
                "\nRepair quotation/JSON only; preserve all existing factual assertions. Diagnostic: "
                + str(exc)
                + "\nPrevious response:\n"
                + old["raw"]
            )
    for _ in range(2):
        reply = llm.complete(
            prompt,
            system="Extract quoted factual assertions; do not decide their truth.",
            temperature=0,
        )
        attempts.append(
            {
                "prompt": prompt,
                "raw": reply.text,
                "finish_reason": getattr(reply, "finish_reason", None),
                "tokens_in": reply.tokens_in,
                "tokens_out": reply.tokens_out,
            }
        )
        save(request_path, attempts)
        try:
            if getattr(reply, "finish_reason", None) == "length":
                raise ValueError("Truncated extraction")
            record = compile_extraction(p, b, parse_extraction_json(reply.text))
            save(dest, record)
            return record
        except (ValueError, TypeError, KeyError) as exc:
            prompt = (
                MINE
                + b["narrative"]
                + "\nRepair extraction serialization/quotation only: "
                + str(exc)
                + "\nPrevious response:\n"
                + reply.text
            )
    raise ValueError("Unresolved claim extraction; no program omitted")


def validate_coverage(raw, narrative, finish_reason):
    if finish_reason == "length":
        raise ValueError("Coverage response truncated")
    data = parse_extraction_json(raw)
    if not isinstance(data.get("additional_claims"), list):
        raise ValueError("Expected additional_claims list")
    for item in data["additional_claims"]:
        q = item["source_quote"]
        try:
            span(narrative, q)
        except ValueError as exc:
            raise ValueError(
                "Copy the complete exact original quote, without paraphrase or ellipsis: "
                + repr(q)
            ) from exc
    return data


def mine_and_audit(llm, out, p, b):
    record = mine_one(llm, out, p, b)
    if record.get("reused_pilot") or record.get("coverage_audited"):
        return record
    path = out / "coverage_requests" / identity(p)
    prompt = (
        COVERAGE
        + "\n"
        + json.dumps(
            {
                "frozen_walkthrough": b["narrative"],
                "selected_quotes": [v["quote"] for v in record["segments"].values()],
            }
        )
    )
    digest = sha(prompt.encode())
    saved = load(path) if path.exists() else {}
    if saved.get("prompt_sha256") != digest:
        saved = {}
    attempts = saved.get("attempts", [])
    if not attempts and saved.get("raw"):
        attempts = [{k: v for k, v in saved.items() if k not in ("data", "attempts")}]
    data, diagnostic = None, None
    if saved.get("raw"):
        try:
            data = validate_coverage(
                saved["raw"], b["narrative"], saved.get("finish_reason")
            )
        except (ValueError, KeyError, TypeError) as exc:
            diagnostic = str(exc)
    if data is None:
        for _ in range(2):
            request = prompt
            if diagnostic and attempts:
                request += (
                    "\nRepair JSON/quotation only. Preserve factual assertions and never correct the CoT. Diagnostic: "
                    + diagnostic
                    + "\nPrevious response:\n"
                    + attempts[-1]["raw"]
                )
            reply = llm.complete(
                request, system="Audit extraction coverage, never truth.", temperature=0
            )
            attempt = {
                "prompt": request,
                "raw": reply.text,
                "finish_reason": getattr(reply, "finish_reason", None),
                "tokens_in": reply.tokens_in,
                "tokens_out": reply.tokens_out,
            }
            attempts.append(attempt)
            saved = {
                **attempt,
                "prompt_sha256": digest,
                "base_prompt": prompt,
                "attempts": attempts,
            }
            save(path, saved)
            try:
                data = validate_coverage(
                    reply.text, b["narrative"], getattr(reply, "finish_reason", None)
                )
                break
            except (ValueError, KeyError, TypeError) as exc:
                diagnostic = str(exc)
    if data is None:
        raise ValueError("Unresolved coverage quotation/schema: " + str(diagnostic))
    saved["data"] = data
    save(path, saved)
    seen = {s["quote"] for s in record["segments"].values()}
    for item in data["additional_claims"]:
        q = item["source_quote"]
        if q not in seen:
            record["segments"][str(len(record["segments"]) + 1)] = {
                "quote": q,
                "normalized_text": item.get("text"),
                "source_span": span(b["narrative"], q),
                "added_by_coverage_audit": True,
            }
            seen.add(q)
    record["coverage_audited"] = True
    record["coverage_reason"] = data.get("reason")
    save(out / "extraction" / identity(p), record)
    return record


def mine(out, key):
    config, manifest, base = check(out)
    llm = client(config, key, narrative=True)
    errors = {}
    with ThreadPoolExecutor(max_workers=config["workers"]) as pool:
        futures = {
            pool.submit(mine_and_audit, llm, out, p, base[p]): p for p in manifest
        }
        done = 0
        for f in as_completed(futures):
            p = futures[f]
            try:
                r = f.result()
                done += 1
                print("extract", done, "/250", p, len(r["segments"]), flush=True)
            except Exception as exc:
                errors[p] = type(exc).__name__
                print("failed", p, type(exc).__name__, flush=True)
            save(
                out / "extraction_status.json",
                {"completed": done, "total": 250, "errors": errors},
            )
    if errors:
        raise SystemExit("Resume failed extractions; no CoT regenerated")
    programs = {
        p: {**base[p], "segments": load(out / "extraction" / identity(p))["segments"]}
        for p in manifest
    }
    cohort = {
        "protocol": "claim_250_v1",
        "input_domain": [-12, 12],
        "programs": programs,
    }
    path = out / "cohort.json"
    if path.exists() and load(path) != cohort:
        raise ValueError("Claim corpus already frozen")
    save(path, cohort)
    print(
        "Frozen claims", sum(len(b["segments"]) for b in programs.values()), flush=True
    )


def exclusions(out):
    path = out / "nonclaim_exclusions.json"
    return load(path)["programs"] if path.exists() else {}


def audit_eligibility(out):
    # Truth-blind rules: reject no hard state/temporal/structural proposition.
    # Only standalone location fragments and pure discourse invitations/opinions.
    excluded = exclusions(out)
    line_fragment = re.compile(
        r"(?:on )?lines?\s*\d+(?:\s*(?:-|through|to|and|,)\s*\d+)*\.?", re.I
    )
    pure_meta = re.compile(
        r"(?:let['’]s trace (?:the values|this|the behavior)(?: for inputs in the range \[-12, ?12\])?\.|this assertion is critical for understanding the program['’]s behavior\.)",
        re.I,
    )
    for path in (out / "extraction").glob("*.json"):
        ext = load(path)
        if ext.get("reused_pilot"):
            continue
        p = ext["program"]
        for k, r in ext["segments"].items():
            q = r["quote"].strip()
            contained_duplicate = r.get("added_by_coverage_audit") and any(
                other_id != k
                and q.removesuffix(".") in other["quote"].strip().removesuffix(".")
                for other_id, other in ext["segments"].items()
            )
            if (
                contained_duplicate
                or line_fragment.fullmatch(q)
                or pure_meta.fullmatch(q)
            ):
                excluded.setdefault(p, {})[k] = {
                    "quote": r["quote"],
                    "reason": (
                        "Coverage-audit quote is already contained in another retained full quote; both methods must check all clauses of that full quote. Removed duplicate meaning without consulting labels."
                        if contained_duplicate
                        else "Truth-blind eligibility rule: bare source-location fragment or pure discourse/importance statement, not an independently asserted program proposition."
                    ),
                    "reviewer": "assistant-defined factual-claim eligibility rule",
                }
    save(out / "nonclaim_exclusions.json", {"programs": excluded})
    print("Nonfactual/fragments excluded", sum(len(v) for v in excluded.values()))


def finalize_claims(out):
    if (out / "reference.json").exists() or (out / "methods").exists():
        raise ValueError(
            "Cannot change claim eligibility after reference lock or methods"
        )
    _, manifest, base = check(out)
    excluded = exclusions(out)
    programs = {}
    for p in manifest:
        ext = load(out / "extraction" / identity(p))
        if not (ext.get("reused_pilot") or ext.get("coverage_audited")):
            raise ValueError("Coverage audit incomplete: " + p)
        for k, r in excluded.get(p, {}).items():
            if r["quote"] != ext["segments"][k]["quote"] or not r.get("reason"):
                raise ValueError("Invalid nonfactual exclusion")
        segments = {
            k: r for k, r in ext["segments"].items() if k not in excluded.get(p, {})
        }
        if not segments:
            raise ValueError("Every program must retain factual claims")
        programs[p] = {**base[p], "segments": segments}
    save(
        out / "cohort.json",
        {"protocol": "claim_250_v1", "input_domain": [-12, 12], "programs": programs},
    )
    print(
        "Final claim eligibility",
        sum(len(b["segments"]) for b in programs.values()),
        "nonfactual exclusions",
        sum(len(v) for v in excluded.values()),
    )


def seed_reference(out):
    _, manifest, base = check(out)
    old = load(ORIGINAL / "reference.json")["programs"]
    pilot = load(PILOT / "reference.json")["programs"]
    path = out / "reference_draft.json"
    ref = (
        load(path)
        if path.exists()
        else {
            "label_source": "Assistant semantic reference review before methods; AI-reviewed, not human gold",
            "programs": {},
        }
    )
    excluded = exclusions(out)
    for p in manifest:
        ep = out / "extraction" / identity(p)
        if not ep.exists():
            continue
        ext = load(ep)
        rows = ref["programs"].setdefault(p, {"segments": {}})["segments"]
        for k, s in ext["segments"].items():
            if k in excluded.get(p, {}):
                rows.pop(k, None)
                continue
            if k in rows:
                continue
            if p in pilot:
                r = pilot[p]["segments"][k]
                if r["quote"] != s["quote"]:
                    raise ValueError("Pilot quote mismatch")
                rows[k] = {**r, "review_method": "unchanged pilot reference"}
            elif old[p]["label"] == "TRUE":
                rows[k] = {
                    "label": "TRUE",
                    "quote": s["quote"],
                    "evidence": old[p]["reason"],
                    "review_method": "Inherited from prior assistant review finding the entire unchanged CoT correct; verbatim subclaim with full context",
                    "wording_sensitive": old[p].get("wording_sensitive", False),
                }
            elif old[p]["false_quote"] in s["quote"]:
                rows[k] = {
                    "label": "FALSE",
                    "quote": s["quote"],
                    "evidence": old[p]["reason"],
                    "witness": old[p]["witness"],
                    "error_type": old[p].get("error_type"),
                    "review_method": "Contains exact offending assertion from independent prior review",
                    "wording_sensitive": old[p].get("wording_sensitive", False),
                }
    save(path, ref)
    print(
        "Seeded references",
        sum(len(b["segments"]) for b in ref["programs"].values()),
        flush=True,
    )


def review(out, limit):
    _, manifest, base = check(out)
    ref = load(out / "reference_draft.json")["programs"]
    shown = 0
    excluded = exclusions(out)
    prior = load(ORIGINAL / "reference.json")["programs"]
    for p in manifest:
        if prior[p]["label"] == "TRUE":
            continue
        ep = out / "extraction" / identity(p)
        if not ep.exists():
            continue
        ext = load(ep)
        missing = {
            k: s
            for k, s in ext["segments"].items()
            if k not in ref.get(p, {}).get("segments", {})
            and k not in excluded.get(p, {})
        }
        if not missing:
            continue
        print(
            "\n===",
            p,
            "\nSOURCE:\n" + (ROOT / "dataset_250" / p).read_text(),
            "\nFULL COT:\n" + base[p]["narrative"],
            "\nUNREVIEWED CLAIMS:",
            json.dumps({k: s["quote"] for k, s in missing.items()}, ensure_ascii=False),
        )
        shown += 1
        if shown >= limit:
            break


def lock(out):
    config, manifest, base = check(out)
    cohort = load(out / "cohort.json")
    ref = load(out / "reference_draft.json")
    if (out / "methods").exists():
        raise ValueError("Cannot first lock after verdicts")
    if set(cohort["programs"]) != set(manifest) or set(ref["programs"]) != set(
        manifest
    ):
        raise ValueError("All250 programs required")
    for p, b in cohort["programs"].items():
        if b["narrative"] != base[p]["narrative"]:
            raise ValueError("CoT changed")
        rs = ref["programs"][p]["segments"]
        if set(rs) != set(b["segments"]):
            raise ValueError("Unreviewed claims: " + p)
        for k, s in b["segments"].items():
            if k == "__cot__" or s["quote"] == b["narrative"]:
                raise ValueError(
                    "Whole-CoT bundles are forbidden in the claim benchmark"
                )
            if span(b["narrative"], s["quote"]) != s["source_span"]:
                raise ValueError("Claim source span changed")
            r = rs[k]
            if (
                r["label"] not in ("TRUE", "FALSE")
                or r["quote"] != s["quote"]
                or not r.get("evidence")
            ):
                raise ValueError("Invalid claim reference")
    tracked = subprocess.run(
        ["git", "ls-files", "src"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.splitlines()
    dependencies = sorted(
        set(
            source_files()
            + [p for p in tracked if p.endswith(".py")]
            + [
                "tools/benchmark_claim250.py",
                "tools/run_claim250_methods.py",
                "tools/benchmark_narrative_250.py",
                "tools/run_claim250_experiment.py",
                "tools/run_typed_ir_pilot.py",
                "tools/run_cot_pilot.py",
                "tools/run_narrative_cot_pilot.py",
            ]
        )
    )
    support = {
        str(path.relative_to(ROOT)): sha(path.read_bytes())
        for path in [
            ORIGINAL / "reference.json",
            ORIGINAL / "cohort.json",
            PILOT / "reference.json",
            PILOT / "cohort.json",
        ]
    }
    save(
        out / "freeze_manifest.json",
        {
            "status": "BEFORE_CLAIM_METHOD_VERDICTS",
            "files_sha256": {p: sha((ROOT / p).read_bytes()) for p in dependencies},
            "supporting_reviews_sha256": support,
        },
    )
    result = {
        **ref,
        "status": "LOCKED_BEFORE_METHODS",
        "freeze_manifest_sha256": sha((out / "freeze_manifest.json").read_bytes()),
        "cohort_sha256": sha((out / "cohort.json").read_bytes()),
        "protocol_sha256": sha((out / "protocol.json").read_bytes()),
    }
    path = out / "reference.json"
    if path.exists() and load(path) != result:
        raise ValueError("Reference is immutable")
    save(path, result)
    print("All claim references locked", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        choices=[
            "init",
            "mine",
            "seed-reference",
            "review",
            "audit-eligibility",
            "finalize-claims",
            "lock-reference",
        ],
    )
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--api-key-file", type=Path, default=ROOT / "amdapi.txt")
    parser.add_argument("--limit", type=int, default=3)
    args = parser.parse_args()
    if args.stage == "init":
        init(args.out)
    elif args.stage == "mine":
        with exclusive_run(args.out, "claim extraction"):
            mine(args.out, args.api_key_file)
    elif args.stage == "seed-reference":
        seed_reference(args.out)
    elif args.stage == "audit-eligibility":
        audit_eligibility(args.out)
    elif args.stage == "finalize-claims":
        finalize_claims(args.out)
    elif args.stage == "review":
        review(args.out, args.limit)
    else:
        lock(args.out)


if __name__ == "__main__":
    main()
