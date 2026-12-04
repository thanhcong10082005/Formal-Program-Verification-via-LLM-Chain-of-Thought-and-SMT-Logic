"""Run an ETF adaptation on frozen English descriptions of Python behavior."""

import argparse
import ast
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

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
ETF_LABELS = {"CORRECT", "INCORRECT", "IRRELEVANT"}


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


def assess_program(client, program, batch, template, output):
    path = output / (program.replace("/", "_") + ".json")
    if path.exists():
        cached = json.loads(path.read_text())
        if {step: row["sentence"] for step, row in cached["rows"].items()} == {
            step: row["sentence"] for step, row in batch["rows"].items()
        }:
            for step, row in cached["rows"].items():
                row["proposed"] = PIPELINE_LABELS[batch["rows"][step]["text_with_fix"]]
            save(path, cached)
            return cached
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
            "proposed": PIPELINE_LABELS[row["text_with_fix"]],
            "etf": "UNKNOWN",
        }
        for entity in entities:
            checks[f"{step}/{entity}"] = {"entity": entity, "description": sentence}
    raw = None
    if checks:
        # Reuse the published verification instruction and share identical code
        # across entity--sentence pairs to fit one request per program.
        instruction = template.split("Description:", 1)[0]
        instruction = instruction.replace("'{mapped_entity}'", "each pair's entity")
        instruction = instruction.replace(
            'Only output one of the following labels: ["CORRECT", "INCORRECT", "IRRELEVANT"].',
            "Use exactly one of CORRECT, INCORRECT or IRRELEVANT for each pair.",
        )
        raw = ask(
            client,
            instruction
            + "\nAssume integer parameters in [-12,12]. Each line description "
            "refers to every visit immediately before the indicated statement. "
            + "\nPairs:\n"
            + json.dumps(checks)
            + "\n[CODE]\n"
            + numbered
            + "\n[/CODE]",
            "verification",
            checks,
        )
        if raw.get("error") or any(
            not isinstance(v, str) or v not in ETF_LABELS for v in raw["data"].values()
        ):
            raise ValueError(f"{program}: invalid ETF entity judgments")
        for step, row in rows.items():
            labels = {e: raw["data"][f"{step}/{e}"] for e in row["entities"]}
            row["entity_labels"] = labels
            if "INCORRECT" in labels.values():
                row["etf"] = "FALSE"
            elif labels and all(v == "CORRECT" for v in labels.values()):
                row["etf"] = "TRUE"
    result = {"program": program, "rows": rows, "reply": raw}
    save(path, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--etf-upstream", required=True, type=Path)
    args = parser.parse_args()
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
                max_tokens=800,
                timeout=40,
                max_retries=2,
                reasoning_effort="none",
            ),
            rpm=12,
        )
    )
    rows, failures = [], {}
    with ThreadPoolExecutor(max_workers=3) as workers:
        jobs = {
            workers.submit(
                assess_program, client, pid, batch, template, args.output
            ): pid
            for pid, batch in sorted(pilot["programs"].items())
        }
        for task, pid in jobs.items():
            try:
                batch = task.result()
            except (RuntimeError, ValueError) as exc:
                failures[pid] = str(exc)
                print(pid, exc, flush=True)
                continue
            print(pid, len(batch["rows"]), flush=True)
            rows.extend(
                {"program": pid, "step": step, **row}
                for step, row in batch["rows"].items()
            )
    save(
        args.output / "comparison.json",
        {
            "etf_revision": ETF_REVISION,
            "model": MODEL,
            "rows": rows,
            "errors": failures,
        },
    )
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
