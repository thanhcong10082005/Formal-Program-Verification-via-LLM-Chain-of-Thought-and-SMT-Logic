"""Judge the same natural-language behavior descriptions with and without CPython traces."""

import argparse
import ast
import json
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cot_reachability import REACHABILITY_RULE, proposed_verdict
from run_cot_pilot import (
    MODEL,
    ROOT,
    OpenAICompatibleClient,
    RateLimitedClient,
    ask,
    load_dotenv,
    save,
)

LABELS = {"TRUE", "FALSE", "UNKNOWN"}
PIPELINE_LABELS = {
    "VERIFIED": "TRUE",
    "COUNTEREXAMPLE": "FALSE",
    "UNDECIDED": "UNKNOWN",
}


def trace_examples(source, target_lines):
    """Capture bounded pre-state samples from a trusted dataset program."""
    namespace = {}
    exec(compile(source, "<dataset program>", "exec"), namespace)
    function = next(v for v in namespace.values() if callable(v))
    param_count = len(ast.parse(source).body[0].args.args)
    examples = []

    class TraceLimitError(Exception):
        pass

    for inputs in dict.fromkeys(tuple([v] * param_count) for v in (0, -12, 12)):
        steps = 0
        states = {str(line): [] for line in sorted(target_lines)}

        def trace(frame, event, arg, states=states):
            nonlocal steps
            if frame.f_code is not function.__code__:
                return None
            if event == "line":
                steps += 1
                if steps > 500:
                    raise TraceLimitError
                samples = states.get(str(frame.f_lineno))
                if samples is not None and len(samples) < 4:
                    samples.append(
                        {
                            k: v
                            for k, v in frame.f_locals.items()
                            if type(v) in (int, bool) and abs(v) < 10**9
                        }
                    )
            return trace

        previous = sys.gettrace()
        sys.settrace(trace)
        try:
            function(*inputs)
        except (AssertionError, ArithmeticError, TraceLimitError):
            pass
        finally:
            sys.settrace(previous)
        examples.append(
            {"arguments_in_order": inputs, "observed_states_before_lines": states}
        )
    return examples


def judge_batch(client, cases, with_trace, out):
    method = "trace_judge" if with_trace else "direct_judge"
    path = out / f"{method}_{cases[0]['id']}_{cases[-1]['id']}.json"
    payload = {
        case["id"]: {
            "code": case["code"],
            "sentences": case["sentences"],
            **({"execution_samples": case["traces"]} if with_trace else {}),
        }
        for case in cases
    }
    expected_ids = {id_: set(case["sentences"]) for id_, case in payload.items()}

    def valid_labels(value):
        return isinstance(value, dict) and all(
            isinstance(label, str) and label in LABELS for label in value.values()
        )

    def complete_labels(data):
        return all(
            valid_labels(data.get(case)) and set(data[case]) == step_ids
            for case, step_ids in expected_ids.items()
        )

    if path.exists():
        cached = json.loads(path.read_text())
        if "error" not in cached and complete_labels(cached["data"]):
            return cached["data"]
    prompt = (
        "Judge each natural-language sentence about its Python function. "
        + REACHABILITY_RULE
        + " Map correct to TRUE, incorrect to FALSE, and abstain to UNKNOWN. "
        'Each program key maps to an object like {"1":"TRUE","2":"UNKNOWN"} using its '
        "original statement IDs. Judge the natural-language text as written.\n"
        + json.dumps(payload)
    )

    class JsonClassifier:
        def complete(self, prompt, *, temperature):
            return client.complete(
                prompt,
                temperature=temperature,
                system="You are a classifier. Output the JSON verdicts only. No explanation, prose, or analysis.",
            )

    reply = ask(JsonClassifier(), prompt, "judgments", payload, validate=valid_labels)
    if not reply.get("error") and not complete_labels(reply["data"]):
        reply["error"] = "Invalid sentence IDs"
    save(path, reply)
    if "error" in reply:
        if len(cases) > 1:
            middle = len(cases) // 2
            return judge_batch(client, cases[:middle], with_trace, out) | judge_batch(
                client, cases[middle:], with_trace, out
            )
        case = cases[0]
        if len(case["sentences"]) == 1:
            raise ValueError(f"{method}: missing judgments for {list(payload)}")
        verdicts = {}
        for step, sentence in case["sentences"].items():
            case_id = f"{case['id']}_{step}"
            single = {**case, "id": case_id, "sentences": {step: sentence}}
            verdicts.update(judge_batch(client, [single], with_trace, out)[case_id])
        reply = {"data": {case["id"]: verdicts}}
        save(path, reply)
    print(method, list(payload), flush=True)
    return reply["data"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--rpm", type=float, default=12)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if min(args.rpm, args.workers, args.batch_size) <= 0:
        parser.error("--rpm, --workers and --batch-size must be positive")
    args.out.mkdir(parents=True, exist_ok=True)
    pilot = json.loads(args.pilot.read_text())
    if pilot.get("errors") or pilot.get("input_domain") != [-12, 12]:
        parser.error("Use a complete frozen pilot with input domain [-12, 12]")
    load_dotenv()
    client = RateLimitedClient(
        OpenAICompatibleClient(
            base_url=os.environ["TOKENLAB_BASE_URL"],
            api_key=os.environ["TOKENLAB_API_KEY"],
            model=MODEL,
            max_tokens=1200,
            timeout=35,
            max_retries=1,
            reasoning_effort="none",
        ),
        rpm=args.rpm,
    )
    cases = []
    for index, (program, batch) in enumerate(sorted(pilot["programs"].items())):
        source = (ROOT / "dataset_250" / program).read_text()
        targets = {
            row["line"]
            for row in batch["rows"].values()
            if type(row.get("line")) is int
        }
        if pilot.get("generation_mode") in {"natural_frozen", "joint_values"}:
            targets = {
                node.lineno
                for node in ast.walk(ast.parse(source))
                if isinstance(node, ast.stmt) and not isinstance(node, ast.FunctionDef)
            }
        cases.append(
            {
                "id": f"p{index + 1:02}",
                "program": program,
                "code": "\n".join(
                    f"{i}: {line}" for i, line in enumerate(source.splitlines(), 1)
                ),
                "sentences": {k: row["sentence"] for k, row in batch["rows"].items()},
                "traces": trace_examples(source, targets),
            }
        )
    save(args.out / "cases.json", cases)
    batches = [
        cases[i : i + args.batch_size]
        for i in range(0, len(cases), args.batch_size)
    ]
    judgments = {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        jobs = {"direct_judge": [], "trace_judge": []}
        for batch in batches:
            for method, trace in (("direct_judge", False), ("trace_judge", True)):
                jobs[method].append(
                    pool.submit(judge_batch, client, batch, trace, args.out)
                )
        for method, futures in jobs.items():
            judgments[method] = {k: v for f in futures for k, v in f.result().items()}
    rows = []
    for case in cases:
        for step, sentence in case["sentences"].items():
            program = case["program"]
            row = {"program": program, "step": step, "sentence": sentence}
            row["proposed"] = proposed_verdict(
                pilot["programs"][program]["rows"][step], PIPELINE_LABELS
            )
            for method, verdicts in judgments.items():
                replies = verdicts.get(case["id"])
                label = replies.get(step) if isinstance(replies, dict) else None
                if not isinstance(label, str) or label not in LABELS:
                    raise ValueError(
                        f"invalid result for {method} {program} step {step}: {label!r}"
                    )
                row[method] = label
            rows.append(row)
    summary = {m: dict(Counter(r[m] for r in rows)) for m in (*judgments, "proposed")}
    save(args.out / "behavior_comparison.json", {"batch_size": args.batch_size, "summary": summary, "rows": rows})
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
