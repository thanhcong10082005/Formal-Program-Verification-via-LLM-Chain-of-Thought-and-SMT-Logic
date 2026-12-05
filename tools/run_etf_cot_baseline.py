"""Run an ETF adaptation on frozen English descriptions of Python behavior."""

import argparse
import ast
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from cot_reachability import REACHABILITY_RULE, proposed_verdict
from run_cot_behavior_baselines import PIPELINE_LABELS
from run_cot_pilot import (
    MODEL,
    PREFIX,
    ROOT,
    OpenAICompatibleClient,
    RateLimitedClient,
    ask,
    load_dotenv,
    save,
)

ETF_REVISION = "e1fba184f38d0b751e5d1bdf770a663d361923d9"
ETF_LABELS = {
    "C": "CORRECT",
    "I": "INCORRECT",
    "?": "IRRELEVANT",
    "CORRECT": "CORRECT",
    "INCORRECT": "INCORRECT",
    "IRRELEVANT": "IRRELEVANT",
}


def upstream_prompt(checkout):
    notebook = subprocess.check_output(
        [
            "git",
            "-C",
            str(checkout),
            "show",
            f"{ETF_REVISION}:Intent-Verification-GPT.ipynb",
        ],
        text=True,
    )
    for cell in json.loads(notebook)["cells"]:
        source = "".join(cell.get("source", []))
        if "{mapped_entity}" not in source or "{relevant_sent}" not in source:
            continue
        for statement in ast.parse(source).body:
            if (
                isinstance(statement, ast.Assign)
                and isinstance(statement.value, ast.Constant)
                and all(
                    isinstance(t, ast.Name) and t.id == "prompt"
                    for t in statement.targets
                )
            ):
                return statement.value.value.replace("JAVA code", "Python code").strip()
    raise ValueError("ETF intent-verification template not found")


def mapped_entities(source, sentence):
    """Map explicit entity mentions to Python AST identifiers."""
    tree = ast.parse(source)
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.FunctionDef):
            names.add(node.name)
    match = PREFIX.fullmatch(sentence.strip())
    property_text = match[2] if match else sentence
    return sorted(names.intersection(re.findall(r"\b[A-Za-z_]\w*\b", property_text)))


class Classifier:
    def __init__(self, client):
        self.client = client

    def complete(self, prompt, *, temperature):
        return self.client.complete(
            prompt,
            temperature=temperature,
            system="Return only the requested JSON labels. Do not write explanations.",
        )


def prepare_program(program, batch):
    source = (ROOT / "dataset_250" / program).read_text()
    numbered = "\n".join(
        f"{n}: {line}" for n, line in enumerate(source.splitlines(), 1)
    )
    rows, checks = {}, {}
    for step, row in batch["rows"].items():
        sentence = row["sentence"]
        entities = mapped_entities(source, sentence)
        rows[step] = {
            "sentence": sentence,
            "entities": entities,
            "proposed": proposed_verdict(row, PIPELINE_LABELS),
            "etf": "UNKNOWN",
        }
        for entity in entities:
            checks[f"{step}/{entity}"] = {"entity": entity, "description": sentence}
    return rows, {"code": numbered, "pairs": checks}


def assess_batch(client, programs, template, output):
    results, pending, payload = {}, {}, {}
    for program, batch in programs:
        path = output / (program.replace("/", "_") + ".json")
        rows, case = prepare_program(program, batch)
        if path.exists():
            cached = json.loads(path.read_text())
            if {step: row["sentence"] for step, row in cached["rows"].items()} == {
                step: row["sentence"] for step, row in rows.items()
            }:
                results[program] = cached
                continue
        pending[program] = (path, rows)
        if case["pairs"]:
            payload[program] = case

    reply = {"data": {}}
    if payload:
        instruction = template.split("Description:", 1)[0]
        instruction = instruction.replace("'{mapped_entity}'", "each pair's entity")
        instruction = instruction.replace(
            'Only output one of the following labels: ["CORRECT", "INCORRECT", "IRRELEVANT"].',
            "Classify each entity-description pair independently.",
        )
        reply = ask(
            client,
            instruction
            + "\n"
            + REACHABILITY_RULE
            + " Judge each program independently from its own code. For a mapped "
            "entity, never give CORRECT if the line is unreachable. Use INCORRECT "
            "for proven unreachability or a concrete contradiction involving the "
            "entity. Use IRRELEVANT for an unrelated entity or when you cannot decide. "
            "Return a JSON object called verification. Each program ID maps to an "
            "object mapping the displayed pair IDs to C for CORRECT, I for INCORRECT "
            "or ? for IRRELEVANT. Copy each program and pair ID exactly. "
            'For example: {"verification":{"arithmetic/p0001.py":{"1/x":"C"}}}.\n'
            + json.dumps(payload),
            "verification",
            payload,
            validate=lambda value: (
                isinstance(value, dict)
                and bool(value)
                and all(isinstance(label, str) and label in ETF_LABELS for label in value.values())
            ),
        )
    retry = []
    for program, (path, rows) in pending.items():
        case = payload.get(program)
        labels_by_pair = {}
        if case:
            labels = reply["data"].get(program, {})
            if labels.keys() != case["pairs"].keys():
                retry.append(program)
                continue
            labels_by_pair = {pair: ETF_LABELS[label] for pair, label in labels.items()}
        results[program] = save_program(path, program, rows, labels_by_pair)
    if retry:
        if len(programs) == 1:
            program = retry[0]
            path, rows = pending[program]
            case = payload[program]
            labels_by_pair = {}
            for pair, check in case["pairs"].items():
                single = ask(
                    client,
                    instruction
                    + "\n"
                    + REACHABILITY_RULE
                    + " Use INCORRECT for an unreachable line or a contradicting visit, "
                    "CORRECT for a supported description of the entity, or IRRELEVANT "
                    "when irrelevant or uncertain. Put that label under the exact pair ID.\n"
                    + json.dumps({"code": case["code"], "pairs": {pair: check}}),
                    "verification",
                    [pair],
                    validate=lambda label: isinstance(label, str) and label in ETF_LABELS,
                )
                if single.get("error"):
                    raise ValueError(f"{program}: invalid ETF judgment for {pair}")
                labels_by_pair[pair] = ETF_LABELS[single["data"][pair]]
            results[program] = save_program(path, program, rows, labels_by_pair)
        else:
            remaining = [item for item in programs if item[0] in retry]
            middle = (len(remaining) + 1) // 2
            print(f"ETF retrying {len(retry)} incomplete programs", flush=True)
            for group in (remaining[:middle], remaining[middle:]):
                if group:
                    results.update(assess_batch(client, group, template, output))
    return results


def save_program(path, program, rows, labels_by_pair):
    for step, row in rows.items():
        labels = {entity: labels_by_pair[f"{step}/{entity}"] for entity in row["entities"]}
        row["entity_labels"] = labels
        if "INCORRECT" in labels.values():
            row["etf"] = "FALSE"
        elif labels and all(label == "CORRECT" for label in labels.values()):
            row["etf"] = "TRUE"
    result = {"program": program, "rows": rows}
    save(path, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--etf-upstream", required=True, type=Path)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--rpm", type=float, default=12)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if min(args.rpm, args.workers, args.batch_size) <= 0:
        parser.error("--rpm, --workers and --batch-size must be positive")
    pilot = json.loads(args.pilot.read_text())
    if pilot.get("errors") or pilot.get("input_domain") != [-12, 12]:
        parser.error("Use a complete frozen pilot with input domain [-12, 12]")
    template = upstream_prompt(args.etf_upstream)
    args.output.mkdir(parents=True, exist_ok=True)
    load_dotenv()
    client = Classifier(
        RateLimitedClient(
            OpenAICompatibleClient(
                base_url=os.environ["TOKENLAB_BASE_URL"],
                api_key=os.environ["TOKENLAB_API_KEY"],
                model=MODEL,
                max_tokens=1800,
                timeout=40,
                max_retries=2,
                reasoning_effort="none",
            ),
            rpm=args.rpm,
        )
    )
    programs = sorted(pilot["programs"].items())
    batches = [programs[i : i + args.batch_size] for i in range(0, len(programs), args.batch_size)]
    predictions, failures = {}, {}
    with ThreadPoolExecutor(max_workers=args.workers) as workers:
        jobs = {
            workers.submit(assess_batch, client, batch, template, args.output): batch
            for batch in batches
        }
        for task in as_completed(jobs):
            try:
                results = task.result()
            except (RuntimeError, ValueError) as exc:
                for pid, _ in jobs[task]:
                    failures[pid] = str(exc)
                print(jobs[task][0][0], exc, flush=True)
                continue
            predictions.update(results)
            print("ETF", len(predictions), "/", len(programs), flush=True)
    rows = [
        {"program": program, "step": step, **row}
        for program, result in sorted(predictions.items())
        for step, row in result["rows"].items()
    ]
    save(
        args.output / "comparison.json",
        {
            "etf_revision": ETF_REVISION,
            "batch_size": args.batch_size,
            "model": MODEL,
            "rows": rows,
            "errors": failures,
        },
    )
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
