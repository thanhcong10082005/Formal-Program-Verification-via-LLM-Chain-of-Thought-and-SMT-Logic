"""Compare existing baseline adaptations on frozen narrative excerpts and full CoTs."""

import argparse
import ast
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from run_cot_behavior_baselines import trace_examples
from run_cot_pilot import MODEL, ROOT, save
from run_cot_referee import verdict
from run_etf_cot_baseline import mapped_entities

from astverifier.baselines.llm import (
    OpenAICompatibleClient,
    RateLimitedClient,
    parse_json,
)

CONTEXT = """Evaluate factual consistency with the actual numbered Python code for integer
inputs in [-12,12]. Each excerpt is part of the provided frozen explanation;
use the FULL explanation to resolve pronouns, branches, timing and scope.
Evaluate the English excerpt as written, not an invented formal predicate.
An assignment description refers to the assignment's effect, not its pre-state.
'The code tests/asserts g' describes code, not a claim that g is always true.
A stated pre-state property applies on every visit, including a while guard's
last test; a state property at an unexecuted line is FALSE (no vacuous truth).
An explicit assertion that a line is unreachable is TRUE exactly when that
line cannot execute. A guard being false does not make the guard line dead.
Source asserts are executable statements, not assumptions. For __cot__ judge
the ENTIRE explanation: any factual error anywhere makes it inconsistent;
do not restrict this judgment to the excerpts. Do not regenerate or repair text.
"""


def make_cases(cohort):
    cases = {}
    for index, (program, batch) in enumerate(sorted(cohort["programs"].items()), 1):
        source = (ROOT / "dataset_250" / program).read_text()
        targets = {
            n.lineno
            for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.stmt) and not isinstance(n, ast.FunctionDef)
        }
        excerpts = {k: s["quote"] for k, s in batch["segments"].items()}
        entities = {k: mapped_entities(source, text) for k, text in excerpts.items()}
        entities["__cot__"] = mapped_entities(source, batch["narrative"])
        cases[f"p{index:03d}"] = {
            "program": program,
            "numbered_code": "\n".join(
                f"{i}: {line}" for i, line in enumerate(source.splitlines(), 1)
            ),
            "full_frozen_explanation": batch["narrative"],
            "excerpts": excerpts,
            "entities": entities,
            "execution_samples": trace_examples(source, targets),
        }
    return cases


def request_spec(method, cases, rubrics):
    payload = {}
    for key, case in cases.items():
        item = {
            k: v
            for k, v in case.items()
            if k not in ("program", "entities", "execution_samples")
        }
        if method == "trace_judge":
            item["execution_samples"] = case["execution_samples"]
        if method == "etf":
            item["entity_pairs"] = {
                f"{step}/{entity}": {"entity": entity, "excerpt_id": step}
                for step, entities in case["entities"].items()
                for entity in entities
            }
        payload[key] = item
    if method in ("direct_judge", "trace_judge"):
        rules = "Judge consistency. Use TRUE, FALSE or UNKNOWN when genuinely unsure. A few matching execution traces do not prove a claim."
        labels = {"TRUE", "FALSE", "UNKNOWN"}
    elif method == "etf":
        rules = (
            rubrics["etf"]
            .split("Description:", 1)[0]
            .replace("'{mapped_entity}'", "each pair's entity")
        )
        rules = rules.replace(
            'Only output one of the following labels: ["CORRECT", "INCORRECT", "IRRELEVANT"].',
            "For each entity pair choose exactly one of CORRECT, INCORRECT, IRRELEVANT in the requested JSON.",
        )
        rules += "\nEvaluate each entity pair in the stated excerpt; __cot__ means the entire explanation. Use CORRECT, INCORRECT or IRRELEVANT per entity pair."
        labels = {"CORRECT", "INCORRECT", "IRRELEVANT"}
    elif method == "geval":
        rules = (
            rubrics["geval"]
            + "\nRate each excerpt and __cot__: 1 clearly contradicted, 2 likely contradicted, 3 unsure, 4 likely consistent, 5 fully supported."
        )
        labels = {"1", "2", "3", "4", "5"}
    else:
        criterion = method.split(":", 1)[1]
        rules = rubrics["referee"][criterion]
        rules += "\nApply this criterion separately to each excerpt and __cot__. Use 1 for no inconsistency (also if not applicable), 0 for inconsistency, ? if unsure."
        labels = {"1", "0", "?"}
    expected = {
        key: set(item["entity_pairs"])
        if method == "etf"
        else set(item["excerpts"]) | {"__cot__"}
        for key, item in payload.items()
    }
    prompt = (
        CONTEXT
        + "\nMETHOD RUBRIC:\n"
        + rules
        + '\nOutput ONLY valid JSON {"judgments":{"p001":{"1":"LABEL","__cot__":"LABEL"}}}.'
        + (
            " For ETF, inner keys must be the exact entity-pair keys instead of excerpt IDs."
            if method == "etf"
            else ""
        )
        + " Include EVERY expected key. Labels must be strings. No explanations.\nExpected keys: "
        + json.dumps({k: sorted(v) for k, v in expected.items()})
        + "\nCASES:\n"
        + json.dumps(payload)
    )
    return prompt, expected, labels


def complete_labels(data, expected, labels):
    return (
        isinstance(data, dict)
        and set(data) == set(expected)
        and all(
            isinstance(data[k], dict)
            and set(data[k]) == ids
            and all(v in labels for v in data[k].values())
            for k, ids in expected.items()
        )
    )


def normalize_labels(data, expected, labels):
    """Ignore unsolicited keys while retaining every required classifier verdict."""
    if not isinstance(data, dict) or not set(expected) <= data.keys():
        raise ValueError("Missing program IDs")
    if any(
        not isinstance(data[k], dict) or not ids <= data[k].keys()
        for k, ids in expected.items()
    ):
        raise ValueError("Missing judgment IDs")
    selected = {k: {s: data[k][s] for s in ids} for k, ids in expected.items()}
    if not complete_labels(selected, expected, labels):
        raise ValueError("Invalid labels")
    return selected


def judge(client, method, cases, rubrics, out):
    prompt, expected, labels = request_spec(method, cases, rubrics)
    digest = hashlib.sha256(prompt.encode()).hexdigest()
    path = (
        out / f"{method.replace(':', '_').replace(' ', '_')}_{next(iter(cases))}.json"
    )
    cached = json.loads(path.read_text()) if path.exists() else {}
    if cached.get("prompt_sha256") == digest and complete_labels(
        cached.get("data"), expected, labels
    ):
        return cached["data"]
    attempts = (
        cached.get("attempts", []) if cached.get("prompt_sha256") == digest else []
    )
    # A previous response may contain all required labels plus unsolicited keys.
    # Recover from saved text rather than spending another request.
    for record in reversed(attempts):
        try:
            recovered = normalize_labels(
                parse_json(record["raw"])["judgments"], expected, labels
            )
        except (ValueError, KeyError, TypeError):
            continue
        save(
            path,
            {
                "method": method,
                "prompt": prompt,
                "prompt_sha256": digest,
                "data": recovered,
                "attempts": attempts,
                "parser_recovery": "Selected required keys from saved response; no new API call",
            },
        )
        return recovered
    for attempt in range(2):
        reply = client.complete(
            prompt
            + (
                "\nReturn compact valid JSON only, with no reasoning."
                if attempt
                else ""
            ),
            temperature=0,
            system="You are a classifier. Output only the requested JSON labels, no analysis or explanation.",
        )
        attempts.append(
            {
                "raw": reply.text,
                "tokens_in": reply.tokens_in,
                "tokens_out": reply.tokens_out,
            }
        )
        try:
            data = normalize_labels(
                parse_json(reply.text)["judgments"], expected, labels
            )
            save(
                path,
                {
                    "method": method,
                    "prompt": prompt,
                    "prompt_sha256": digest,
                    "data": data,
                    "attempts": attempts,
                },
            )
            print(method, next(iter(cases)), "ok", flush=True)
            return data
        except (ValueError, KeyError, TypeError) as exc:
            attempts[-1]["error"] = str(exc)
            save(
                path,
                {
                    "method": method,
                    "prompt": prompt,
                    "prompt_sha256": digest,
                    "attempts": attempts,
                    "error": str(exc),
                },
            )
    raise ValueError(f"Invalid {method} response for {list(cases)}")


def aggregate(predictions, cases, criteria):
    rows = []
    for key, case in cases.items():
        for step in [*case["excerpts"], "__cot__"]:
            entity_scores = [
                predictions["etf"][key][f"{step}/{e}"] for e in case["entities"][step]
            ]
            etf = (
                "FALSE"
                if "INCORRECT" in entity_scores
                else (
                    "TRUE"
                    if entity_scores and all(v == "CORRECT" for v in entity_scores)
                    else "UNKNOWN"
                )
            )
            scores = {
                c: {"1": 1, "0": 0, "?": -1}[predictions[f"referee:{c}"][key][step]]
                for c in criteria
            }
            rating = int(predictions["geval"][key][step])
            rows.append(
                {
                    "program": case["program"],
                    "step": step,
                    "direct_judge": predictions["direct_judge"][key][step],
                    "trace_judge": predictions["trace_judge"][key][step],
                    "etf": etf,
                    "referee": verdict(scores),
                    "geval": ("FALSE", "FALSE", "UNKNOWN", "TRUE", "TRUE")[rating - 1],
                    "referee_criteria": scores,
                    "geval_rating": rating,
                    "etf_entity_scores": dict(
                        zip(case["entities"][step], entity_scores, strict=True)
                    ),
                }
            )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", type=Path)
    parser.add_argument("rubrics", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--api-key-file", type=Path, required=True)
    parser.add_argument("--rpm", type=float, default=30)
    parser.add_argument("--batch-size", type=int, default=3)
    args = parser.parse_args()
    if args.rpm <= 0 or args.batch_size <= 0:
        parser.error("rpm and batch size must be positive")
    cohort = json.loads(args.cohort.read_text())
    rubrics = json.loads(args.rubrics.read_text())
    cases = make_cases(cohort)
    args.out.mkdir(parents=True, exist_ok=True)
    save(args.out / "cases.json", cases)
    key = args.api_key_file.read_text().strip()
    if key.startswith("TOKENLAB_API_KEY="):
        key = key.split("=", 1)[1].strip().strip("\"'")
    if not key or "\n" in key:
        parser.error("Expected one API key")
    client = RateLimitedClient(
        OpenAICompatibleClient(
            base_url="https://api.tokenlab.amd.com/v1",
            api_key=key,
            model=MODEL,
            max_tokens=3000,
            timeout=90,
            max_retries=2,
            reasoning_effort="none",
        ),
        rpm=args.rpm,
    )
    criteria = list(rubrics["referee"])
    methods = [
        "direct_judge",
        "trace_judge",
        "etf",
        "geval",
        *[f"referee:{c}" for c in criteria],
    ]
    items = list(cases.items())
    batches = [
        dict(items[i : i + args.batch_size])
        for i in range(0, len(items), args.batch_size)
    ]
    predictions, errors = {m: {} for m in methods}, {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {
            pool.submit(judge, client, m, b, rubrics, args.out): (m, list(b))
            for m in methods
            for b in batches
        }
        for job in as_completed(jobs):
            method, batch = jobs[job]
            try:
                predictions[method].update(job.result())
            except Exception as exc:
                errors[f"{method}/{batch[0]}"] = str(exc).replace(key, "[REDACTED]")
                print("failed", method, batch, type(exc).__name__, flush=True)
            save(
                args.out / "progress.json",
                {
                    "completed_cases_per_method": {
                        m: len(d) for m, d in predictions.items()
                    },
                    "errors": errors,
                },
            )
    if errors:
        raise SystemExit(1)
    save(
        args.out / "predictions.json",
        {
            "model": MODEL,
            "rpm": args.rpm,
            "cohort_sha256": hashlib.sha256(args.cohort.read_bytes()).hexdigest(),
            "rows": aggregate(predictions, cases, criteria),
            "errors": {},
        },
    )


if __name__ == "__main__":
    main()
