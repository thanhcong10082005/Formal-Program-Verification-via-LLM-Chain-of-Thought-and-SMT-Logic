"""Label frozen CoT sentences by CPython using reviewed local reference predicates."""

import argparse
import ast
import hashlib
import itertools
import json
import sys
from collections import Counter
from pathlib import Path

from run_cot_pilot import PREFIX, ROOT, save


class TraceBudgetError(Exception):
    pass


def sentence_digest(programs):
    encoded = json.dumps(programs, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def reference_labels(source, sentences, reference, domain, *, input_limit=None):
    """Evaluate trusted, manually reviewed expressions at their pre-state anchors."""
    namespace = {}
    exec(compile(source, "<dataset program>", "exec"), namespace)
    function = namespace[ast.parse(source).body[0].name]
    targets, results = {}, {}
    checks_every_visit = set()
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
            if visit == "all":
                checks_every_visit.add(step)
            targets.setdefault(line, []).append(
                (step, visit, compile(spec, "<reviewed reference>", "eval"))
            )
    if not targets:
        for record in results.values():
            record.update(label="UNKNOWN", incomplete_inputs=0)
        return results
    domain = tuple(domain)
    cases = itertools.product(domain, repeat=function.__code__.co_argcount)
    incomplete = 0
    if input_limit is not None:
        incomplete = max(len(domain) ** function.__code__.co_argcount - input_limit, 0)
        cases = itertools.islice(cases, input_limit)
    for inputs in cases:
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
                        {
                            "__builtins__": {
                                "type": type,
                                "int": int,
                                "abs": abs,
                                "min": min,
                                "max": max,
                            }
                        },
                        {**state, "_state": state, "_previous": previous},
                    )
                except (NameError, TypeError, ArithmeticError, ValueError):
                    record["evaluation_errors"] += 1
                    continue
                if type(holds) is not bool:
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
    for step, record in results.items():
        if "witness" in record:
            record.update(label="FALSE", reason="COUNTEREXAMPLE")
        elif not incomplete and step in checks_every_visit and not record["visits"]:
            record.update(label="FALSE", reason="UNREACHABLE")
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
    parser.add_argument(
        "--referee", type=Path, help="ReFEree judgments on the same frozen cohort"
    )
    parser.add_argument(
        "--geval", type=Path, help="G-Eval judgments on the same frozen cohort"
    )
    parser.add_argument(
        "--satlm", type=Path, help="SatLM judgments on the same frozen cohort"
    )
    parser.add_argument(
        "--precomputed-labels",
        type=Path,
        help="Independent CPython labels for the exact frozen cohort",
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
    if args.precomputed_labels:
        precomputed = json.loads(args.precomputed_labels.read_text())
        if precomputed.get("input_domain") != [-12, 12] or precomputed.get(
            "sentences_sha256"
        ) != sentence_digest(grouped):
            parser.error(
                "Precomputed labels must match the frozen sentences and input domain"
            )
        truth = precomputed["programs"]
        if set(truth) != set(grouped) or any(
            set(truth[p]) != set(grouped[p]) for p in grouped
        ):
            parser.error("Precomputed labels do not cover the frozen cohort")
    else:
        truth = {
            p: reference_labels(
                (ROOT / "dataset_250" / p).read_text(),
                rows,
                reference[p],
                range(-12, 13),
            )
            for p, rows in grouped.items()
        }
    methods = ["direct_judge", "trace_judge", "proposed"]
    cohort = {(r["program"], r["step"]) for r in comparison["rows"]}
    for method, path in (
        ("etf", args.etf),
        ("referee", args.referee),
        ("geval", args.geval),
        ("satlm", args.satlm),
    ):
        if path is None:
            continue
        results = json.loads(path.read_text())
        if results.get("errors"):
            parser.error(f"{method} run contains failed programs.")
        predictions = {(r["program"], r["step"]): r for r in results["rows"]}
        if set(predictions) != cohort or len(results["rows"]) != len(cohort):
            parser.error(f"{method} results must match the frozen cohort exactly.")
        for row in comparison["rows"]:
            prediction = predictions[row["program"], row["step"]]
            if prediction["sentence"] != row["sentence"]:
                parser.error(f"{method} results contain a different source sentence.")
            label = prediction.get(method)
            if label not in ("TRUE", "FALSE", "UNKNOWN"):
                parser.error(f"{method} results contain an invalid verdict.")
            row[method] = label
        methods.append(method)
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
