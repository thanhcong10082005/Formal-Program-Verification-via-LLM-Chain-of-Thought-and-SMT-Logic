"""Reproduce the Chapter 6 tables from the archived predictions without API calls."""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks" / "behavior_250"
EXP = BENCH / "reachability"
GROUPS = ("arithmetic", "conditionals", "loops", "unreachable")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def key(row):
    return row["program"], row["step"]


def merge(judges, votes, labels):
    """Replace the archived single-judge column only after checking the cohort."""
    by_key = {key(v): v for v in votes}
    expected = {(p, s) for p, steps in labels.items() for s in steps}
    if len(votes) != len(expected) or by_key.keys() != expected:
        raise ValueError("Missing, duplicate or unexpected majority-vote IDs")
    if len(judges) != len(expected) or {key(r) for r in judges} != expected:
        raise ValueError("Missing, duplicate or unexpected comparison IDs")
    rows = []
    for row in judges:
        program, step = key(row)
        vote = by_key[program, step]
        if (
            row["sentence"] != vote["sentence"]
            or row["proposed"] != vote["old"]
            or vote["reference"] != labels[program][step]["label"]
            or vote["old"] not in {"TRUE", "FALSE", "UNKNOWN"}
            or vote["new"] not in {"TRUE", "FALSE", "UNKNOWN"}
        ):
            raise ValueError(f"Inconsistent data for {program}, step {step}")
        rows.append({**row, "single": vote["old"], "proposed": vote["new"]})
    return rows


def score():
    rows = merge(
        read(EXP / "predictions/judges.json")["rows"],
        read(BENCH / "semantic_vote_250/report.json")["outcomes"],
        read(EXP / "reference_labels.json")["programs"],
    )
    with TemporaryDirectory() as tmp:
        comparison = Path(tmp) / "comparison.json"
        scores = Path(tmp) / "scores.json"
        comparison.write_text(json.dumps({"rows": rows}), encoding="utf-8")
        command = [
            sys.executable,
            ROOT / "tools/score_cot_behavior.py",
            comparison,
            BENCH / "reference/expressions.json",
            scores,
            "--precomputed-labels",
            EXP / "reference_labels.json",
            "--satlm",
            EXP / "satlm_250/predictions.json",
        ]
        for name in ("etf", "referee", "geval"):
            command.extend([f"--{name}", EXP / "predictions" / f"{name}.json"])
        subprocess.run(command, cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
        return read(scores)


def show_table(headers, rows):
    """Keep columns aligned when the report is checked in a terminal."""
    formatted = [[str(cell) for cell in row] for row in [headers, *rows]]
    widths = [max(map(len, col)) for col in zip(*formatted, strict=True)]
    print()
    for first, *rest in formatted:
        print(
            first.ljust(widths[0]),
            *(s.rjust(w) for s, w in zip(rest, widths[1:], strict=True)),
        )


def main():
    data = score()
    programs = data["reference"]
    rows = [r for r in data["rows"] if r["reference"] != "UNKNOWN"]
    active = {r["program"] for r in rows}

    def reason(row):
        return programs[row["program"]][row["step"]].get("reason")

    print(
        f"Scored {len(rows)}/{len(data['rows'])} statements from {len(active)}/{len(programs)} programs"
    )
    distribution = []
    for group in GROUPS:
        sources = {p for p in programs if p.startswith(group + "/")}
        cohort = [r for r in rows if r["program"] in sources]
        labels = Counter(reason(r) or r["reference"] for r in cohort)
        distribution.append(
            [
                group,
                len(sources),
                len(sources & active),
                labels["TRUE"],
                labels["COUNTEREXAMPLE"],
                labels["UNREACHABLE"],
                len(cohort),
            ]
        )
    show_table(
        ["Group", "Source", "Scored", "True", "Counterexample", "Unreachable", "Total"],
        distribution,
    )

    results, by_group = [], []
    for method in [*data["methods"], "single"]:
        correct = [r for r in rows if r[method] == r["reference"]]
        wrong = Counter(
            r[method] for r in rows if r[method] not in (r["reference"], "UNKNOWN")
        )
        decided = len(correct) + wrong.total()
        groups = Counter(r["program"].split("/")[0] for r in correct)
        results.append(
            [
                method,
                len(correct),
                wrong.total(),
                len(rows) - decided,
                f"{len(correct) / len(rows):.1%}",
                f"{decided / len(rows):.1%}",
                f"{len(correct) / decided:.1%}" if decided else "n/a",
                wrong["TRUE"],
                wrong["FALSE"],
            ]
        )
        by_group.append(
            [
                method,
                *(groups[g] for g in GROUPS),
                sum(reason(r) == "UNREACHABLE" for r in correct),
            ]
        )
    show_table(
        [
            "Method",
            "Right",
            "Wrong",
            "Unknown",
            "Right/N",
            "Coverage",
            "Right/decided",
            "FalseAccept",
            "FalseReject",
        ],
        results,
    )
    show_table(["Right by group", *GROUPS, "Rejected unreachable claims"], by_group)


if __name__ == "__main__":
    main()
