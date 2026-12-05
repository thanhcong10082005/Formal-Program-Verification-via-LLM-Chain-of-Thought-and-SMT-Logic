"""Build independent reference labels from frozen prose and CPython traces."""

import argparse
import ast
import json
import re
from collections import Counter
from pathlib import Path

from run_cot_pilot import PREFIX, ROOT, save
from score_cot_behavior import reference_labels, sentence_digest

COMPARISONS = {
    r"(?:is |are )?(?:greater than or equal to|no less than|at least)": ">=",
    r"(?:is |are )?(?:less than or equal to|no greater than|at most)": "<=",
    r"(?:is |are )?not (?:greater|more) than": "<=",
    r"(?:is |are )?not less than": ">=",
    r"(?:is |are )?(?:strictly )?(?:greater|larger|more) than": ">",
    r"(?:is |are )?(?:strictly )?(?:less|smaller) than": "<",
    r"(?:is |are )?(?:not equal to|different from)|(?:does|do) not equal": "!=",
    r"(?:is |are )?(?:equal to|the same as)|equals?": "==",
    r"plus": "+",
    r"minus": "-",
    r"times|multiplied by": "*",
    r"modulo|mod": "%",
}
PROPERTIES = {
    "positive": "> 0",
    "negative": "< 0",
    "non-negative": ">= 0",
    "non-positive": "<= 0",
    "non-zero": "!= 0",
    "zero": "== 0",
    "odd": "% 2 == 1",
    "even": "% 2 == 0",
    "not odd": "% 2 == 0",
    "not even": "% 2 == 1",
    "not negative": ">= 0",
    "not zero": "!= 0",
    "not positive": "<= 0",
}
NUMBERS = dict(
    zip(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
        ],
        range(13),
        strict=True,
    )
)
EXPR_NODES = (
    ast.Name,
    ast.Load,
    ast.Constant,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.UnaryOp,
    ast.Not,
    ast.USub,
    ast.UAdd,
    ast.BinOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Mod,
    ast.FloorDiv,
    ast.Compare,
    ast.Eq,
    ast.NotEq,
    ast.Gt,
    ast.GtE,
    ast.Lt,
    ast.LtE,
    ast.Call,
)
BUILTINS = {"abs", "min", "max"}


def normalize(clause, at_line):
    """Convert only the supported prose grammar, preserving conditional scope."""
    clause = clause.strip().removesuffix(".").strip().replace("`", "")
    if match := re.fullmatch(r"if (.+?)(?:,? then |, )(.+)", clause, re.I):
        return (
            f"not ({normalize(match[1], at_line)}) or ({normalize(match[2], at_line)})"
        )
    if match := re.fullmatch(r"(.+?) implies (.+)", clause, re.I):
        return (
            f"not ({normalize(match[1], at_line)}) or ({normalize(match[2], at_line)})"
        )
    if match := re.fullmatch(r"(.+?) if (.+)", clause, re.I):
        return (
            f"not ({normalize(match[2], at_line)}) or ({normalize(match[1], at_line)})"
        )
    if match := re.fullmatch(
        r"the boolean value of (.+?) is (?:equivalent to|the same as) the boolean value of (.+)",
        clause,
        re.I,
    ):
        return f"({normalize(match[1], at_line)}) == ({normalize(match[2], at_line)})"
    if " only when " not in clause.lower() and (
        match := re.fullmatch(r"(.+?) when (.+)", clause, re.I)
    ):
        return (
            f"not ({normalize(match[2], at_line)}) or ({normalize(match[1], at_line)})"
        )
    if isinstance(at_line, ast.Assert) and (
        match := re.fullmatch(
            r"(?:the )?(?:assertion(?: condition)?|assert condition) (holds(?: true)?|is true|is false|fails)",
            clause,
            re.I,
        )
    ):
        condition = ast.unparse(at_line.test)
        return (
            f"not ({condition})"
            if match[1].lower() in {"is false", "fails"}
            else condition
        )
    if match := re.fullmatch(
        r"(?:the )?condition (.+?) (is true|is false|holds(?: true)?)", clause, re.I
    ):
        condition = normalize(match[1], at_line)
        return f"not ({condition})" if match[2].lower() == "is false" else condition
    if isinstance(at_line, (ast.If, ast.While, ast.Assert)) and (
        match := re.fullmatch(
            r"the (?:(?:loop |assertion )?condition|loop guard) (?:is |must be )?(true|false)",
            clause,
            re.I,
        )
    ):
        condition = ast.unparse(at_line.test)
        return f"not ({condition})" if match[1].lower() == "false" else condition
    if match := re.fullmatch(r"(.+?) is (true|false)", clause, re.I):
        condition = normalize(match[1], at_line)
        return f"not ({condition})" if match[2].lower() == "false" else condition
    if match := re.fullmatch(r"(?:it is )?not the case that (.+)", clause, re.I):
        return f"not ({normalize(match[1], at_line)})"
    if match := re.fullmatch(
        r"([A-Za-z_]\w*) is between (\S+) and (\S+) inclusive", clause, re.I
    ):
        return f"({match[2]} <= {match[1]} <= {match[3]})"
    if match := re.fullmatch(
        r"([A-Za-z_]\w*) is (an integer in|in the range) \[(-?\d+), ?(-?\d+)\]",
        clause,
        re.I,
    ):
        interval = f"{match[3]} <= {match[1]} <= {match[4]}"
        return (
            f"(type({match[1]}) is int and {interval})"
            if match[2].lower() == "an integer in"
            else interval
        )
    if match := re.fullmatch(r"([A-Za-z_]\w*) is an integer", clause, re.I):
        return f"type({match[1]}) is int"
    if match := re.fullmatch(r"([A-Za-z_]\w*) is either (\S+) or (\S+)", clause, re.I):
        return normalize(
            f"{match[1]} equals {match[2]} or {match[1]} equals {match[3]}", at_line
        )
    clause = re.sub(r"\b(?:the )?variable (?=[A-Za-z_]\w*)", "", clause, flags=re.I)
    clause = re.sub(r"\b(?:is |are )always\b", "is", clause, flags=re.I)
    clause = re.sub(r"\bthe input (?=_initial_)", "", clause, flags=re.I)
    clause = re.sub(
        r"\bnegative (one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b",
        r"-\1",
        clause,
        flags=re.I,
    )
    clause = re.sub(
        r"\bthe (sum|product) of (\w+) and (\w+)\b",
        lambda m: f"({m[2]} {'+' if m[1].lower() == 'sum' else '*'} {m[3]})",
        clause,
        flags=re.I,
    )
    clause = re.sub(
        r"\bthe absolute value of ([A-Za-z_]\w*)\b", r"abs(\1)", clause, flags=re.I
    )
    clause = re.sub(
        r"\bthe remainder of (\w+) divided by (\d+)\b", r"(\1 % \2)", clause, flags=re.I
    )
    clause = re.sub(
        r"\b(\w+) divided by (\d+) using integer division\b",
        r"(\1 // \2)",
        clause,
        flags=re.I,
    )
    atom_start = r"(^|\(|\b(?:and|or)\s+)"
    clause = re.sub(
        atom_start + r"([A-Za-z_]\w*) is divisible by (\d+)\b",
        r"\1(\2 % \3 == 0)",
        clause,
        flags=re.I,
    )
    for prop, operator in PROPERTIES.items():
        clause = re.sub(
            atom_start + rf"([A-Za-z_]\w*) is {prop}\b",
            rf"\1(\2 {operator})",
            clause,
            flags=re.I,
        )
    for pattern, operator in COMPARISONS.items():
        clause = re.sub(rf"\b(?:{pattern})\b", f" {operator} ", clause, flags=re.I)
    if " and " in clause and " or " in clause:
        raise ValueError("Ambiguous mixed conjunction and disjunction")
    return re.sub(
        r"\b(?:" + "|".join(NUMBERS) + r")\b",
        lambda m: str(NUMBERS[m[0].lower()]),
        clause,
        flags=re.I,
    )


def is_predicate(node):
    if isinstance(node, ast.BoolOp):
        return all(is_predicate(value) for value in node.values)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return is_predicate(node.operand)
    return isinstance(node, ast.Compare) or (
        isinstance(node, ast.Constant) and type(node.value) is bool
    )


def predicate_for(sentence, anchors, names):
    match = PREFIX.fullmatch(sentence.strip())
    if not match or int(match[1]) not in anchors:
        return {"note": "No unique executable line was identified in the text."}
    line = int(match[1])
    try:
        expression = normalize(match[2], anchors[line]).strip()
        node = ast.parse(expression, mode="eval").body
        nodes = list(ast.walk(node))
        supported = EXPR_NODES + (
            ast.Is,
        )  # Used by the explicit integer-range template.
        if any(not isinstance(n, supported) for n in nodes):
            raise ValueError
        if not is_predicate(node):
            raise ValueError
        if any(
            isinstance(n, ast.Name) and n.id not in names | BUILTINS | {"type", "int"}
            for n in nodes
        ):
            raise ValueError
        if any(
            isinstance(n, ast.Call)
            and (
                not isinstance(n.func, ast.Name) or n.func.id not in BUILTINS | {"type"}
            )
            for n in nodes
        ):
            raise ValueError
        if any(
            isinstance(n, ast.Constant) and type(n.value) not in (int, bool)
            for n in nodes
        ):
            raise ValueError
    except (SyntaxError, ValueError):
        return {
            "line": line,
            "note": "Sentence is outside the reference grammar or needs manual review.",
        }
    return {
        "line": line,
        "expression": ast.unparse(node),
        "note": "Independently normalized from the frozen sentence.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sentences", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--overrides",
        type=Path,
        help="Reviewed predicates written independently from the original sentences.",
    )
    parser.add_argument("--input-limit", type=int, default=100_000)
    args = parser.parse_args()
    if args.input_limit < 1:
        parser.error("--input-limit must be positive")
    data = json.loads(args.sentences.read_text())
    if data["input_domain"] != [-12, 12]:
        parser.error("Expected the frozen [-12, 12] cohort")
    overrides = json.loads(args.overrides.read_text()) if args.overrides else {}
    cohort_digest = sentence_digest(data["programs"])
    truth, reference = {}, {}
    for program, sentences in data["programs"].items():
        source = (ROOT / "dataset_250" / program).read_text()
        func = ast.parse(source).body[0]
        lines = Counter(n.lineno for n in ast.walk(func) if isinstance(n, ast.stmt))
        anchors = {
            n.lineno: n
            for n in ast.walk(func)
            if isinstance(n, ast.stmt) and n is not func and lines[n.lineno] == 1
        }
        names = {n.id for n in ast.walk(func) if isinstance(n, ast.Name)} | {
            n.arg for n in ast.walk(func) if isinstance(n, ast.arg)
        }
        reference[program] = {
            step: predicate_for(sentence, anchors, names)
            for step, sentence in sentences.items()
        }
        reference[program].update(overrides.get(program, {}))
        if set(reference[program]) != set(sentences):
            parser.error(f"Unexpected override IDs for {program}")
        # Center and boundaries first so budget-limited cases can find useful witnesses.
        domain = [0, -12, 12, *[n for n in range(-11, 12) if n]]
        truth[program] = reference_labels(
            source, sentences, reference[program], domain, input_limit=args.input_limit
        )
        count = len(truth)
        if count % 10 == 0 or count == len(data["programs"]):
            labels = Counter(
                row["label"] for batch in truth.values() for row in batch.values()
            )
            save(
                args.output / "reference_labels.json",
                {
                    "input_domain": data["input_domain"],
                    "input_limit": args.input_limit,
                    "sentences_sha256": cohort_digest,
                    "programs": truth,
                    "counts": labels,
                },
            )
            print(count, dict(labels), flush=True)
    save(args.output / "reference.json", reference)


if __name__ == "__main__":
    main()
