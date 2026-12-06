"""Frozen exploratory whole-CoT pilot: Roundtrip vs unchanged Proposed and A.

Adaptation of https://arxiv.org/html/2604.25031v3; not the authors' legal-domain
implementation. Original CoT and labels are immutable; no new narratives.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from benchmark_narrative_250 import (
    DEFAULT_OUT as OLD,
)
from benchmark_narrative_250 import (
    ROOT,
    check_sources,
    client,
    load,
    sha,
)
from run_benchmark250_methods import finish_proposed, run_job
from run_narrative_baseline_a import save
from score_narrative_baselines import metrics

from astverifier.baselines.llm import parse_json
from astverifier.core.claim_ir import symbol_sorts
from astverifier.core.roundtrip import compile_formalization, declarations, equivalent
from astverifier.core.scoped_ir import aggregate, catalog, meaning, verify_obligation

OUT = ROOT / "benchmarks/roundtrip_cot5_20261206_v2"
METHODS = ("roundtrip", "proposed_scoped_ir", "baseline_a")
TRANSLATE = """Translate the ENTIRE frozen natural CoT into scoped SMT claims. Never correct
its factual mistakes using code. Code provides symbols, executable points and timing.
Preserve every factual assertion, scope/condition, negation and false statement.
A description of what code tests/asserts is not a claim that it always holds.
Return only JSON {"claims":[...],"unsupported":[],"coverage_complete":true}.
Each claim: id (unique string), span_id from supplied paragraphs, kind, line, phase,
formula (one raw Boolean SMT-LIB TERM, no declarations/assert/commands).
Kinds and metadata:
STATE: PRE before EVERY visit or POST after an exact simple assignment, formula
asserted true on all reachable visits; at least one visit must exist. Input [-12,12].
UNREACHABLE: PRE at the explicitly dead statement, formula "false". A guard always
false is STATE (not guard), not an unreachable guard. Never infer unreachable.
CODE_TEST/CODE_ASSERT: PRE at actual if/while/assert, formula is what code TESTS
or ASSERTS according to prose. This does not assert it always passes.
TRANSITION: POST, line and end_line MUST match a catalog region exactly. formula
relates bare variables at exit to pre__NAME snapshots at region entry. May cover
contiguous assignments or total pure if/else, never a loop region.
CONTROL: PRE at target statement plus controller_line, controller_kind "IF",
branch "body"/"orelse", effect "ENTER"/"SKIP", optional statement_kind.
formula is the condition the CoT says causes this effect. Only direct IF arms.
Optional assumption is a Boolean SMT TERM, for STATE PRE or TRANSITION only,
representing restrictions EXPLICIT in the CoT. Do not add code-derived assumptions.
No end_line except TRANSITION, no controller fields except CONTROL. No line1
function definition as a state. POST available only where catalog lists it.
Symbols/types from schema only. pre__NAME is frozen at exact region/assignment
entry (allowed only POST/TRANSITION). Raw names denote state at chosen point.
Operators = distinct < <= > >= + - * div mod and or not => ite; div/mod only positive
integer literal divisor. No quantifiers, arbitrary functions or return pseudo-var.
Do not fabricate return values. Every supplied paragraph must be represented by
claims, but every factual clause INSIDE it must also be captured. Unlimited small
claims, not a single convenient consequence. Use extra claims for both state AND
structural assertions. Non-factual prose/function introduction need no fake predicate.
If any substantive clause cannot be represented, put exact missing meaning and
span_id in unsupported and coverage_complete=false; do not approximate or omit it.
Conjunctive updates can be one formula. Keep statements about checks distinct from
statements about safety. Explicit wrong line numbers must remain wrong, not fixed.
"""
BACK = """Reconstruct ALL supplied scoped SMT claims as connected natural prose.
You see only the formulas, source interface and compiled meanings, NOT original CoT.
Preserve kind, target line, PRE/POST timing, exact transition region, all clauses,
assumptions, comparisons, snapshots, conditional effects, code-test descriptions
and dead-statement assertions. Do not solve code or correct a false claim.
Return only JSON {"reconstruction":"complete prose with clear paragraph breaks"}.
"""
DIAG = """A roundtrip failed. Diagnose the FIRST semantic mismatch among T1 (original
CoT->F1), T2(F1->reconstructed NL), T3(reconstructed NL->F2). Return JSON
{"stage":1|2|3,"reason":"specific mismatch, preserving original false claims"}.
Compare to the ORIGINAL TEXT, not to what would be true of code. Never repair
based on a code verification verdict. Different source points/kinds/phases count.
"""


def spans(text):
    return {
        f"p{i}": p for i, p in enumerate(re.split(r"\n\s*\n", text), 1) if p.strip()
    }


def frozen(out):
    config, manifest = check_sources(OLD)
    old = load(ROOT / "benchmarks/narrative_cot_baselines_20261205/cohort.json")
    ids = sorted(old["programs"])[:5]
    cohort = load(OLD / "cohort.json")
    ref = load(OLD / "reference.json")
    programs = {p: cohort["programs"][p] for p in ids}
    for p, b in programs.items():
        assert b["narrative"] == old["programs"][p]["narrative"]
        assert sha(b["narrative"].encode()) == b["narrative_sha256"]
    settings = {
        "selection": "First five lexicographically sorted IDs from original15, not selected by method outcomes",
        "programs": ids,
        "unit": "entire frozen CoT",
        "reference_source": "Exact locked whole-CoT labels from narrative250; no relabeling",
        "model": config["model"],
        "base_url": config["base_url"],
        "seed": 42,
        "temperature": 0,
        "method_max_tokens": 3000,
        "requested_rpm_ceiling": 30,
        "effective_rpm": 15,
        "max_roundtrip_repairs": 3,
        "syntax_repairs_per_stage": 3,
        "version": "v2: missing coverage fields are schema errors eligible for repair, not unsupported. Initial successful T1 responses and unchanged comparator results reused from v1; all retained for audit.",
        "unknown_policy": "UNKNOWN -> FALSE",
        "adaptation": "Direct Boolean SMT terms over trusted symbol/state interface; parse into existing trusted obligation compiler, no12-obligation bundle cap. Existing Proposed/A unchanged. No auxiliary NLI gating.",
        "fidelity_check": "Point/kind/phase/control/assumption scope plus SMT equivalence without program constraints; does not certify original NL coverage",
        "evaluation": "Exploratory development pilot, assistant-reviewed fidelity after verdicts, not human gold",
        "source_sha256": {p: manifest[p]["source_sha256"] for p in ids},
        "implementation_sha256": {
            p: sha((ROOT / p).read_bytes())
            for p in [
                "src/astverifier/core/roundtrip.py",
                "tools/run_roundtrip_cot5.py",
            ]
        },
        "original_method_sha256": config["source_sha256"],
    }
    artifacts = {
        "protocol.json": settings,
        "cohort.json": {"programs": programs},
        "reference.json": {"programs": {p: ref["programs"][p] for p in ids}},
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, value in artifacts.items():
        path = out / name
        if path.exists() and load(path) != value:
            raise ValueError("Frozen pilot differs: " + name)
        save(path, value)
    digest = sha(json.dumps(artifacts, sort_keys=True).encode())
    return settings, programs, digest


def request(llm, out, program, stage, system, payload):
    path = (
        out
        / "methods/roundtrip/checkpoints"
        / program.replace("/", "_")
        / (stage + ".json")
    )
    prompt = json.dumps(payload, ensure_ascii=False)
    prompt_hash = sha((system + "\n" + prompt).encode())
    if path.exists():
        record = load(path)
        if record["prompt_sha256"] != prompt_hash:
            raise ValueError("Checkpoint prompt changed")
        if record.get("error"):
            raise ValueError(record["error"])
        return record["parsed"]
    started = time.monotonic()
    record = {"system": system, "prompt": prompt, "prompt_sha256": prompt_hash}
    try:
        reply = llm.complete(prompt, system=system, temperature=0)
        record.update(
            raw=reply.text,
            tokens_in=reply.tokens_in,
            tokens_out=reply.tokens_out,
            finish_reason=getattr(reply, "finish_reason", None),
        )
        if not reply.text.strip() or getattr(reply, "finish_reason", None) == "length":
            raise ValueError("OUTPUT_TRUNCATED_OR_EMPTY")
        parsed = parse_json(reply.text)
        if not isinstance(parsed, dict):
            raise ValueError("Expected JSON object")
        record["parsed"] = parsed
    except Exception as exc:
        token = getattr(getattr(llm, "_inner", None), "api_key", "")
        detail = str(exc).replace(token, "[REDACTED]") if token else str(exc)
        record["error"] = type(exc).__name__ + ": " + detail[:600]
        raise ValueError(record["error"]) from exc
    finally:
        record["elapsed_seconds"] = time.monotonic() - started
        save(path, record)
    return parsed


def run_roundtrip(llm, out, program, batch, digest):
    source = (ROOT / "dataset_250" / program).read_text()
    interface = {
        "numbered_source": "\n".join(
            f"{i}: {s}" for i, s in enumerate(source.splitlines(), 1)
        ),
        "catalog": catalog(source),
        "symbol_sorts": {k: str(v) for k, v in symbol_sorts(source).items()},
        "SMT_symbols": declarations(source),
        "input_domain": [-12, 12],
    }
    history = []
    diagnostic = None

    def formalize(text, stage, repair=None):
        payload = {**interface, "frozen_text": text, "paragraphs": spans(text)}
        if repair:
            payload["semantic_repair"] = repair
        candidate = None
        error = ""
        for attempt in range(4):
            name = stage + (f"_syntax_repair{attempt}" if attempt else "")
            if attempt:
                payload = {
                    **payload,
                    "invalid_candidate": candidate,
                    "compiler_diagnostic": error,
                    "instruction": "Repair translation only. Never change original false assertions or add missing code preconditions.",
                }
            candidate = request(llm, out, program, name, TRANSLATE, payload)
            try:
                return candidate, compile_formalization(source, candidate, spans(text))
            except ValueError as exc:
                error = str(exc)
                # Honest explicit inability is abstention, not a reason to force a weaker formula.
                if "WHOLE_COT_UNSUPPORTED" in error or attempt == 3:
                    raise
        raise AssertionError("unreachable")

    def reconstruct(raw, compiled, stage, repair=None):
        payload = {
            **interface,
            "formalization": raw,
            "canonical_meanings": [meaning(x["compiled"]) for x in compiled],
        }
        if repair:
            payload["semantic_repair"] = repair
        result = request(llm, out, program, stage, BACK, payload)
        if (
            not isinstance(result.get("reconstruction"), str)
            or not result["reconstruction"].strip()
        ):
            raise ValueError("Empty reconstruction")
        return result["reconstruction"]

    try:
        first, cf = formalize(batch["narrative"], "T1_0")
        reconstructed = reconstruct(first, cf, "T2_0")
        second, cs = formalize(reconstructed, "T3_0")
        for iteration in range(4):
            eq = equivalent(source, cf, cs)
            history.append(
                {
                    "iteration": iteration,
                    "F1": first,
                    "reconstructed_nl": reconstructed,
                    "F2": second,
                    "equivalence": eq,
                }
            )
            if eq["status"] == "UNSAT":
                break
            if eq["status"] != "SAT" or iteration == 3:
                raise ValueError("ROUNDTRIP_NOT_EQUIVALENT: " + str(eq))
            diagnostic = request(
                llm,
                out,
                program,
                f"D_{iteration}",
                DIAG,
                {
                    "original_cot": batch["narrative"],
                    "F1": first,
                    "reconstructed_nl": reconstructed,
                    "F2": second,
                    "equivalence": eq,
                },
            )
            stage = diagnostic.get("stage")
            if type(stage) is not int or stage not in (1, 2, 3):
                raise ValueError("INVALID_DIAGNOSIS")
            # Rebuild downstream artifacts after repairing a stage.
            if stage == 1:
                first, cf = formalize(
                    batch["narrative"], f"T1_{iteration + 1}", diagnostic
                )
            if stage <= 2:
                reconstructed = reconstruct(
                    first, cf, f"T2_{iteration + 1}", diagnostic if stage == 2 else None
                )
            second, cs = formalize(
                reconstructed, f"T3_{iteration + 1}", diagnostic if stage == 3 else None
            )
        verified = [verify_obligation(source, x["compiled"]) for x in cf]
        label = aggregate([r["label"] for r in verified])
        result = {
            "label": label,
            "unknown_cause": "SMT_OR_COVERAGE" if label == "UNKNOWN" else None,
            "roundtrip_pass": True,
            "formalization": first,
            "canonical_meanings": [meaning(x["compiled"]) for x in cf],
            "verification": verified,
            "history": history,
        }
    except Exception as exc:
        result = {
            "label": "UNKNOWN",
            "unknown_cause": str(exc),
            "roundtrip_pass": False,
            "history": history,
            "last_diagnostic": diagnostic,
        }
    return {
        "program": program,
        "method": "roundtrip",
        "narrative_sha256": batch["narrative_sha256"],
        "config_sha256": digest,
        **result,
    }


def run(out, keyfile):
    settings, programs, digest = frozen(out)
    cfg = load(OLD / "protocol.json")
    cfg.update(effective_rpm=15, method_max_tokens=3000)
    llm = client(cfg, keyfile)
    rows = []
    for program, batch in programs.items():
        for method in METHODS:
            path = (
                out
                / "methods"
                / method
                / "results"
                / (program.replace("/", "_") + ".json")
            )
            if path.exists():
                row = load(path)
                if (
                    row["config_sha256"] != digest
                    or row["narrative_sha256"] != batch["narrative_sha256"]
                ):
                    raise ValueError("Changed result identity")
            else:
                started = time.monotonic()
                if method == "roundtrip":
                    row = run_roundtrip(llm, out, program, batch, digest)
                else:
                    try:
                        job = run_job(llm, out, method, program, batch, digest)
                        row = (
                            job["cached"]
                            if "cached" in job
                            else finish_proposed(out, job, digest)
                        )
                    except Exception as exc:
                        row = {
                            "program": program,
                            "method": method,
                            "label": "UNKNOWN",
                            "unknown_cause": type(exc).__name__,
                            "narrative_sha256": batch["narrative_sha256"],
                            "config_sha256": digest,
                            "result": {"error": type(exc).__name__},
                        }
                row["elapsed_seconds"] = time.monotonic() - started
                save(path, row)
            rows.append(row)
            print(
                "completed", len(rows), "/15", method, program, row["label"], flush=True
            )
            save(out / "status.json", {"completed": len(rows), "total": 15})
    ref = load(out / "reference.json")["programs"]
    stats = {}
    for method in METHODS:
        selected = [r for r in rows if r["method"] == method]
        stats[method] = metrics(
            [ref[r["program"]]["label"] for r in selected],
            [r["label"] for r in selected],
        )
    save(out / "predictions.json", {"config_sha256": digest, "rows": rows})
    save(out / "metrics.json", stats)
    print(json.dumps(stats, indent=2), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--api-key-file", type=Path, default=ROOT / "amdapi.txt")
    p.add_argument("--freeze-only", action="store_true")
    a = p.parse_args()
    if a.freeze_only:
        _, programs, _ = frozen(a.out)
        print("Frozen", list(programs))
    else:
        run(a.out, a.api_key_file)


if __name__ == "__main__":
    main()
