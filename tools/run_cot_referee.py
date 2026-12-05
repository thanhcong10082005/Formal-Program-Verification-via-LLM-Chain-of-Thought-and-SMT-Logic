"""Run ReFEree and its published G-Eval adaptation on frozen Python descriptions."""

import argparse
import ast
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

from cot_reachability import REACHABILITY_RULE
from run_cot_pilot import (
    MODEL,
    ROOT,
    OpenAICompatibleClient,
    RateLimitedClient,
    ask,
    load_dotenv,
    save,
)


class JsonEvaluator:
    def __init__(self, client, score_codes="10?"):
        self.client = client
        self.score_codes = score_codes

    def complete(self, prompt, *, temperature):
        return self.client.complete(
            prompt,
            temperature=temperature,
            system=(
                'Return exactly one compact JSON object with a "judgments" object. '
                f"Map each program ID to a score string using only {self.score_codes}. "
                "Do not restate the task, provide explanations, or use Markdown."
            ),
        )


def upstream_prompt(archive, method="referee"):
    with ZipFile(archive) as release:
        tree = ast.parse(release.read("src/prompt.py").decode("utf-8"))
        scorer = ast.parse(release.read("src/score_calculation.py").decode("utf-8"))
    prompts = {}
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target = statement.targets[0]
            if isinstance(target, ast.Name) and target.id in {
                "OURS",
                "CASE",
                "DEMON",
                "USER_PROMPT",
                "LaaJ",
            }:
                prompts[target.id] = ast.literal_eval(statement.value)
    if method == "geval":
        return {"G-Eval": prompts["LaaJ"]["laaj4"].split("### PYTHON CODE:", 1)[0]}
    builder = next(
        node
        for node in scorer.body
        if isinstance(node, ast.FunctionDef) and node.name == "get_llm_input_inference"
    )
    # Load the released prompt builder in isolation. Preserve original line
    # numbering rather than letting the upstream AST unparser change it.
    prompts.update(tqdm=iter, remove_comments=lambda code: code)
    exec(
        compile(
            ast.Module(body=[builder], type_ignores=[]),
            "ReFEree/score_calculation.py",
            "exec",
        ),
        prompts,
    )
    build = prompts["get_llm_input_inference"]
    marker = {"input": "__CODE__", "segmented_hallucinated_summary": "__SENTENCE__"}
    return {
        criterion: build(
            [marker], {}, "code_all_summ_seg", "ver4", "zeroshot", criterion, ""
        )[0].split("### PYTHON CODE:", 1)[0]
        for criterion in prompts["CASE"]
    }


def verdict(scores):
    if any(
        scores[name] == 0
        for name in (
            "Name inconsistency",
            "Type inconsistency",
            "Functionality inconsistency",
        )
    ):
        return "FALSE"
    if all(score == 1 for score in scores.values()):
        return "TRUE"
    return "UNKNOWN"


def judge(client, cases, criterion, rules, output):
    first, last = next(iter(cases)), next(reversed(cases))
    cache = output / f"batch_{criterion.split()[0].lower()}_{first}_{last}.json"
    geval = criterion == "G-Eval"
    decoded = (
        dict(zip("12345", range(1, 6), strict=True))
        if geval
        else {"1": 1, "0": 0, "?": -1}
    )

    def valid(mapping):
        return isinstance(mapping, dict) and all(
            type(value) is int and value in decoded.values()
            for value in mapping.values()
        )

    def complete(data):
        return set(data) == set(cases) and all(
            valid(data[key]) and data[key].keys() == case["sentences"].keys()
            for key, case in cases.items()
        )

    def split_batch():
        items = list(cases.items())
        middle = len(items) // 2
        return judge(client, dict(items[:middle]), criterion, rules, output) | judge(
            client, dict(items[middle:]), criterion, rules, output
        )

    if cache.exists():
        saved = json.loads(cache.read_text())
        if saved["cases"] == cases:
            if complete(saved["reply"]["data"]):
                return saved["reply"]["data"]
            if len(cases) > 1:
                return split_batch()

    if geval:
        prompt = (
            'Return JSON of fixed-format ratings, e.g. {"judgments":{"p001":"153","p002":"544"}}. '
            "Each character is one rating in the order of the displayed sentence IDs.\n\n"
            + rules
            + "\n\nEvaluate each sentence independently using its program's numbered source code. "
            + REACHABILITY_RULE
            + " Use 1 for a clearly incorrect description, including an unreachable "
            "line, 2 for likely incorrect, 3 to abstain, 4 for likely correct, "
            "and 5 for fully supported. "
            "Return only the JSON ratings.\n" + json.dumps(cases)
        )
    else:
        prompt = (
            "Return a JSON form for all input cases. Each program key maps to a score "
            "string ordered by the displayed sentence IDs, using only 1, 0, and ?. "
            'For example, {"judgments":{"p001":"10?","p002":"111"}}. Do not write analysis.\n\n'
            + rules
            + "\n\nApply this criterion independently to each sentence below. "
            + REACHABILITY_RULE
            + " For Functionality inconsistency, use 0 if the line is unreachable or "
            "there is a reachable violation; use ? if you cannot decide. For other "
            "criteria, assess only the named criterion. Use 1 when there is no "
            "inconsistency or the criterion does not apply, 0 for inconsistency, "
            "and ? if you cannot decide. Return only JSON. "
            "For each program key return a string of scores in the order the sentence "
            "IDs are shown. Use characters 1, 0 and ? (for -1), with no separators. "
            'For example, {"judgments":{"p001":"10?","p002":"111"}}.\n'
            + json.dumps(cases)
        )
    lengths = {len(case["sentences"]) for case in cases.values()}
    reply = ask(
        client,
        prompt + f"\nEach program in this batch has {', '.join(map(str, sorted(lengths)))} sentence ratings. Return a separate character for every sentence.",
        "judgments",
        cases,
        validate=lambda value: (
            isinstance(value, str) and len(value) in lengths and set(value) <= decoded.keys()
        ),
    )
    reply["data"] = {
        key: dict(
            zip(cases[key]["sentences"], (decoded[c] for c in encoded), strict=True)
        )
        for key, encoded in reply["data"].items()
        if len(encoded) == len(cases[key]["sentences"])
    }
    save(cache, {"cases": cases, "reply": reply})
    if not complete(reply["data"]):
        if len(cases) > 1:
            return split_batch()
        case = cases[first]
        if len(case["sentences"]) == 1:
            raise ValueError(f"Incomplete {criterion} judgment for {first}")
        results = {}
        for step, sentence in case["sentences"].items():
            key = f"{first}_{step}"
            single = {key: {"code": case["code"], "sentences": {step: sentence}}}
            results[step] = judge(client, single, criterion, rules, output)[key][step]
        reply["data"] = {first: results}
        save(cache, {"cases": cases, "reply": reply})
    print(criterion, first, last, len(cases), flush=True)
    return reply["data"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sentences", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--upstream", type=Path, required=True, help="ReFEree's released model.zip"
    )
    parser.add_argument("--batch-size", type=int, default=25)
    parser.add_argument("--json-mode", action="store_true")
    parser.add_argument("--method", choices=("referee", "geval"), default="referee")
    args = parser.parse_args()
    frozen = json.loads(args.sentences.read_text())
    if frozen["input_domain"] != [-12, 12] or args.batch_size < 1:
        parser.error("Expected the frozen [-12, 12] cohort and a positive batch size")
    args.output.mkdir(parents=True, exist_ok=True)
    rules = upstream_prompt(args.upstream, args.method)
    load_dotenv()
    client = JsonEvaluator(
        RateLimitedClient(
            OpenAICompatibleClient(
                base_url=os.environ["TOKENLAB_BASE_URL"],
                api_key=os.environ["TOKENLAB_API_KEY"],
                model=MODEL,
                max_tokens=650,
                timeout=35,
                max_retries=2,
                reasoning_effort="none",
                response_format={"type": "json_object"} if args.json_mode else None,
            ),
            rpm=12,
        ),
        "12345" if args.method == "geval" else "10?",
    )
    cases, programs = {}, {}
    for index, (program, sentences) in enumerate(sorted(frozen["programs"].items()), 1):
        key = f"p{index:03d}"
        programs[key] = program
        source = (ROOT / "dataset_250" / program).read_text()
        code = "\n".join(
            f"{i}: {line}" for i, line in enumerate(source.splitlines(), 1)
        )
        cases[key] = {"code": code, "sentences": sentences}
    items = list(cases.items())
    batches = [
        dict(items[i : i + args.batch_size])
        for i in range(0, len(items), args.batch_size)
    ]
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {criterion: [] for criterion in rules}
        for batch in batches:
            for criterion, prompt in rules.items():
                jobs[criterion].append(
                    pool.submit(judge, client, batch, criterion, prompt, args.output)
                )
        predictions = {
            criterion: {
                key: value for job in tasks for key, value in job.result().items()
            }
            for criterion, tasks in jobs.items()
        }
    rows = []
    for key, program in programs.items():
        for step, sentence in cases[key]["sentences"].items():
            scores = {
                criterion: judgments[key][step]
                for criterion, judgments in predictions.items()
            }
            row = {
                "program": program,
                "step": step,
                "sentence": sentence,
                "criteria": scores,
            }
            if args.method == "geval":
                rating = scores["G-Eval"]
                row["geval"] = ("FALSE", "FALSE", "UNKNOWN", "TRUE", "TRUE")[rating - 1]
            else:
                row["referee"] = verdict(scores)
            rows.append(row)
    save(
        args.output / "comparison.json",
        {
            "method": args.method,
            "criteria": list(rules),
            "model": MODEL,
            "upstream_sha256": hashlib.sha256(args.upstream.read_bytes()).hexdigest(),
            "rows": rows,
        },
    )


if __name__ == "__main__":
    main()
