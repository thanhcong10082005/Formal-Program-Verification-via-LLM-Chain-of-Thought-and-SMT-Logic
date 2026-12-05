"""Adapt the direct SMT baseline to frozen natural-language behavior descriptions."""

import argparse
import ast
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from cot_reachability import REACHABILITY_RULE
from run_cot_pilot import MODEL, PREFIX, ROOT, ask, load_dotenv, save
from score_cot_behavior import sentence_digest

from astverifier.baselines.a_direct_smt import SatLMDirectBaseline
from astverifier.baselines.llm import OpenAICompatibleClient, RateLimitedClient
from astverifier.shared.claims import Claim

PROMPT = (
    "Translate each English sentence and its Python source into SMT-LIB2. "
    "Return the declarative encoding, not a verdict. "
    + REACHABILITY_RULE
    + "\nFor each sentence ID return an object with smt (a list of one-line commands) "
    "and claim (one Boolean SMT-LIB2 term). Encode all and only the states just "
    "before its indicated line, including every iteration if the line is inside "
    "a loop. Distinguish states at the guard from those inside the body. "
    "Use only declare-fun and assert. Declare each original function parameter "
    "as an Int under its exact name. Its [-12,12] bounds will be added separately. "
    "Encode branches, previous assertions and early exits. Use fresh symbols for "
    "assigned values. Keep the English property out of the constraints and "
    "translate it faithfully, including when it is false. Use (assert true) if "
    "there are no other necessary constraints. If the line is unreachable, encode "
    "the contradictory path guards independently of the property. If an exact "
    "encoding is unavailable, return {\"smt\":[],\"claim\":null}. "
    'Example output for a reachable line immediately after i = n + 1 and the '
    'sentence "i exceeds n": {"items":{"1":{"smt":["(declare-fun n () Int)",'
    '"(declare-fun i () Int)","(assert (= i (+ n 1)))"],"claim":"(> i n)"}}}.'
)
PREDICTIONS = {"VERIFIED": "TRUE", "COUNTEREXAMPLE": "FALSE", "UNREACHABLE": "FALSE"}


def single_expression(text):
    if not isinstance(text, str) or not text or any(c in text for c in ';|"\n\r'):
        return False
    depth = 0
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0 or (depth == 0 and index != len(text) - 1):
                return False
    return text.startswith("(") and depth == 0


def bound_translation(translation, parameters):
    commands = translation.get("smt")
    claim = translation.get("claim")
    if not commands or not isinstance(commands, list) or not isinstance(claim, str):
        return {}
    if not all(
        isinstance(command, str)
        and re.match(r"\((?:assert|declare-fun)\s", command.strip())
        and single_expression(command.strip())
        for command in commands
    ) or not single_expression(f"(assert (not {claim.strip()}))"):
        return {}
    integer_symbols = {
        match[1]
        for command in commands
        if (match := re.fullmatch(r"\(declare-fun\s+([^\s()]+)\s+\(\s*\)\s+Int\s*\)", command.strip()))
    }
    if not integer_symbols.issuperset(parameters):
        return {}
    bounds = [
        f"(assert (and (<= (- 12) {name}) (<= {name} 12)))" for name in parameters
    ]
    return {"smt": commands + bounds, "claim": claim}


def verify_program(client, program, sentences, output):
    cache = output / (program.replace("/", "_") + ".json")
    if cache.exists():
        stored = json.loads(cache.read_text())
        if stored.get("sentences") == sentences:
            return stored["rows"]

    source = (ROOT / "dataset_250" / program).read_text()
    function = ast.parse(source).body[0]
    parameters = [arg.arg for arg in function.args.args]
    numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(source.splitlines(), 1))
    reply = ask(
        client,
        f"{PROMPT}\n\nCODE:\n{numbered}\n\nSENTENCES:\n{json.dumps(sentences)}",
        "items",
        sentences,
        validate=lambda value: isinstance(value, dict),
    )
    baseline = SatLMDirectBaseline()
    rows = []
    for step, sentence in sentences.items():
        line = PREFIX.fullmatch(sentence.strip())
        translation = reply["data"].get(step, {})
        claim = Claim(step, program, sentence, int(line[1]) if line else 0)
        payload = bound_translation(translation, parameters) if line else {}
        decision = baseline.evaluate_translation(claim, payload, classify_unreachable=True)
        status = decision.status.value
        rows.append(
            {
                "program": program,
                "step": step,
                "sentence": sentence,
                "satlm": PREDICTIONS.get(status, "UNKNOWN"),
                "solver_status": status,
                "reason": decision.reason,
                "translation": translation,
            }
        )
    save(cache, {"sentences": sentences, "rows": rows})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sentences", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--program-ids", type=Path, help="JSON list for a pilot subset")
    parser.add_argument("--rpm", type=float, default=12, help="Requests per minute")
    parser.add_argument("--workers", type=int, default=3, help="Concurrent requests")
    args = parser.parse_args()
    if args.rpm <= 0 or args.workers < 1:
        parser.error("--rpm and --workers must be positive")
    frozen = json.loads(args.sentences.read_text())
    dataset = ROOT / "dataset_250"
    known_ids = set(json.loads((dataset / "program_ids_250.json").read_text()))
    programs = frozen["programs"]
    if frozen["input_domain"] != [-12, 12] or set(programs) - known_ids:
        parser.error("Expected frozen benchmark sentences from the [-12, 12] cohort")
    if args.program_ids:
        selected = json.loads(args.program_ids.read_text())
        if not selected or len(selected) != len(set(selected)) or set(selected) - programs.keys():
            parser.error("--program-ids must contain distinct IDs from the frozen set")
        programs = {program: programs[program] for program in selected}

    args.output.mkdir(parents=True, exist_ok=True)
    load_dotenv()
    client = RateLimitedClient(
        OpenAICompatibleClient(
            base_url=os.environ["TOKENLAB_BASE_URL"],
            api_key=os.environ["TOKENLAB_API_KEY"],
            model=MODEL,
            max_tokens=2400,
            timeout=90,
            max_retries=2,
            reasoning_effort="none",
            response_format={"type": "json_object"},
        ),
        rpm=args.rpm,
    )
    results, failures = {}, {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        jobs = {
            pool.submit(verify_program, client, program, sentences, args.output): program
            for program, sentences in sorted(programs.items())
        }
        for job in as_completed(jobs):
            program = jobs[job]
            try:
                results[program] = job.result()
            except (RuntimeError, OSError) as error:
                failures[program] = str(error)
                print(f"{program}: {error}", flush=True)
                continue
            print(f"{len(results)}/{len(programs)} {program}", flush=True)
    if failures:
        save(args.output / "failures.json", failures)
        raise SystemExit(f"{len(failures)} programs failed; resume using this output directory.")
    (args.output / "failures.json").unlink(missing_ok=True)
    rows = [row for program in sorted(results) for row in results[program]]
    save(
        args.output / "comparison.json",
        {
            "model": MODEL,
            "input_domain": frozen["input_domain"],
            "sentences_sha256": sentence_digest(programs),
            "rows": rows,
        },
    )


if __name__ == "__main__":
    main()
