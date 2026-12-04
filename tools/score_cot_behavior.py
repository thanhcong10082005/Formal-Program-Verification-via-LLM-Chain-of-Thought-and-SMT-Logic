"""Label frozen CoT sentences by CPython using reviewed local reference predicates."""

import argparse
import ast
import itertools
import json
import sys
from collections import Counter
from pathlib import Path

from run_cot_pilot import PREFIX, ROOT, save


class TraceBudgetError(Exception):
    pass


def reference_labels(source, sentences, reference, domain):
    """Evaluate trusted, manually reviewed expressions at their pre-state anchors."""
    namespace = {}
    exec(compile(source, "<dataset program>", "exec"), namespace)
    function = namespace[ast.parse(source).body[0].name]
    targets, results = {}, {}
    for step, sentence in sentences.items():
        spec = reference[step]
        anchor = PREFIX.fullmatch(sentence.strip())
        line = int(anchor[1]) if anchor else None
        visit = "all"
        note = None
        if isinstance(spec, dict):
            line = spec.get("line")
            visit = spec.get("visit", "all")
            note = spec.get("note")
            spec = spec.get("expression")
        results[step] = {
            "line": line,
            "predicate": spec,
            "visits": 0,
            "evaluation_errors": 0,
        }
        if note:
            results[step]["note"] = note
        if line is not None and spec is not None:
            targets.setdefault(line, []).append(
                (step, visit, compile(spec, "<reviewed reference>", "eval"))
            )
    incomplete = 0
    for inputs in itertools.product(domain, repeat=function.__code__.co_argcount):
        events = 0
        previous_visits = {}

        def trace(frame, event, arg, inputs=inputs, previous_visits=previous_visits):
            nonlocal events
            if frame.f_code is not function.__code__:
                return None
            if event != "line":
                return trace
            events += 1
            if events > 2000:
                raise TraceBudgetError
            checks = targets.get(frame.f_lineno)
            if not checks:
                return trace
            state = dict(frame.f_locals)
            previous = previous_visits.get(frame.f_lineno)
            previous_visits[frame.f_lineno] = state
            for step, visit, expression in checks:
                if (visit == "first" and previous is not None) or (
                    visit == "after_first" and previous is None
                ):
                    continue
                record = results[step]
                record["visits"] += 1
                try:
                    holds = eval(
                        expression,
                        {"__builtins__": {"type": type, "int": int}},
                        {**state, "_state": state, "_previous": previous},
                    )
                except (NameError, TypeError, ArithmeticError):
                    record["evaluation_errors"] += 1
                    continue
                if holds is False and "witness" not in record:
                    record["witness"] = {
                        "inputs": inputs,
                        "line": frame.f_lineno,
                        "state": state,
                    }
            return trace

        previous = sys.gettrace()
        sys.settrace(trace)
        try:
            function(*inputs)
        except (AssertionError, ArithmeticError):
            pass
        except TraceBudgetError:
            incomplete += 1
        finally:
            sys.settrace(previous)
    for record in results.values():
        if "witness" in record:
            record["label"] = "FALSE"
        elif not incomplete and record["visits"] and not record["evaluation_errors"]:
            record["label"] = "TRUE"
        else:
            record["label"] = "UNKNOWN"
        record["incomplete_inputs"] = incomplete
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--etf", type=Path, help="ETF judgments on the same frozen cohort"
    )
    args = parser.parse_args()
    comparison = json.loads(args.comparison.read_text())
    reference = json.loads(args.reference.read_text())
    grouped = {}
    for row in comparison["rows"]:
        grouped.setdefault(row["program"], {})[row["step"]] = row["sentence"]
    if set(grouped) != set(reference) or any(
        set(rows) != set(reference[p]) for p, rows in grouped.items()
    ):
        parser.error("The reference must annotate exactly the frozen set of sentences.")
    truth = {
        p: reference_labels(
            (ROOT / "dataset_250" / p).read_text(), rows, reference[p], range(-12, 13)
        )
        for p, rows in grouped.items()
    }
    methods = ["direct_judge", "trace_judge", "proposed"]
    if args.etf:
        etf = json.loads(args.etf.read_text())
        if etf.get("errors"):
            parser.error("ETF run contains failed programs.")
        predictions = {(r["program"], r["step"]): r for r in etf["rows"]}
        cohort = {(r["program"], r["step"]) for r in comparison["rows"]}
        if set(predictions) != cohort or len(etf["rows"]) != len(cohort):
            parser.error("ETF results must match the frozen cohort exactly.")
        for row in comparison["rows"]:
            prediction = predictions[row["program"], row["step"]]
            if prediction["sentence"] != row["sentence"]:
                parser.error("ETF results contain a different source sentence.")
            row["etf"] = prediction["etf"]
        methods.append("etf")
    summary = {method: Counter() for method in methods}
    for row in comparison["rows"]:
        label = truth[row["program"]][row["step"]]["label"]
        row["reference"] = label
        if label == "UNKNOWN":
            continue
        for method in methods:
            decision = row[method]
            if decision == "UNKNOWN":
                summary[method]["abstained"] += 1
            elif decision == label:
                summary[method]["correct"] += 1
                summary[method]["correct_" + label] += 1
            else:
                summary[method]["wrong"] += 1
                summary[method]["wrong_" + decision] += 1
    labels = Counter(r["reference"] for r in comparison["rows"])
    save(
        args.output,
        {
            "reference_labels": labels,
            "methods": summary,
            "reference": truth,
            "rows": comparison["rows"],
        },
    )
    print(json.dumps({"reference_labels": labels, "methods": summary}, indent=2))


if __name__ == "__main__":
    main()
