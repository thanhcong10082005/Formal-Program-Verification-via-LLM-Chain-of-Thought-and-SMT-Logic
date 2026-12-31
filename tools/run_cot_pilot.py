"""Fresh CoT benchmark with one syntax repair and blind semantic fallback."""

import argparse
import ast
import concurrent.futures
import hashlib
import itertools
import json
import os
import re
from pathlib import Path

import z3

from astverifier.baselines.llm import OpenAICompatibleClient, RateLimitedClient
from astverifier.core.pipeline import run_pipeline
from astverifier.shared.concrete_probes import LOOP_BUDGET, Probe, Runner
from astverifier.shared.expressions import validate_expression
from astverifier.shared.symexec import SymExecError, eval_expr

ROOT = Path(__file__).resolve().parents[1]

PROGRAMS = (
    "arithmetic/p0026.py",
    "arithmetic/p0015.py",
    "conditionals/p0011.py",
    "conditionals/p0018.py",
    "loops/p0029.py",
    "unreachable/p0003.py",
)
DEFAULT_OUTPUT = ROOT / "results" / "behavior_250"
MODEL = "MiniCPM-V-4.7-35B-A3B"
JUDGE_STREAM_PROFILES = {
    "qwen3.8-27b": {"reasoning_effort": "low"},
    "deepseek-v4-flash": {"reasoning_effort": "low"},
    "gemma-4-31b-it": {},
}
JOINT_GENERATION_STAGE = "joint_values_v3"
PREFIX = re.compile(r"Before every execution of line (\d+), (.+)", re.DOTALL)
EXPLICIT_PRE_STATE = re.compile(
    r"Before (?:every execution of )?line ([0-9]+)\s*,\s*(\S.*)",
    re.IGNORECASE | re.DOTALL,
)
OUTSIDE_STATE_SCOPE = re.compile(
    r"\b(?:already returned|(?:never|will not) reach(?:es)?|(?:is|has) not yet (?:been )?assigned)\b",
    re.IGNORECASE,
)
NEVER_TRUE_GUARD = re.compile(
    r"\b(?:condition|guard)\b(?:\s+(?:that|which))?\s+"
    r"(?:(?:can|will)\s+never\s+be\s+true|is\s+always\s+false)\b",
    re.IGNORECASE,
)
IMPLICATIONS = ("source_implies_reverse", "reverse_implies_source")
ALIGNMENT_CHECKS = (*IMPLICATIONS, "same_polarity", "same_scope")
ALIGNMENT_PROMPT = (
    "Check whether the candidate preserves the full meaning of the source. The source "
    "may be factually false. Do not infer facts from the program or assume its guards "
    "always hold. For each pair check source_implies_reverse and reverse_implies_source, "
    "same_polarity (including words like never, impossible, and always false), and "
    "same_scope (referents, guard conditions, timing, and all substantive clauses). "
    "Related wording does not imply equivalence. Look for a state or execution that "
    "distinguishes the meanings. For example, 'the condition z > 0 can never be true' "
    "asserts its negation, whereas 'z is positive' asserts the condition itself. "
    "Each value is an object with those four fields as Booleans or null if uncertain, "
    "and a short reason identifying any lost or added meaning.\n"
)
RULES = (
    "Use plain Python Boolean expressions over integer variables and constants, "
    "with comparisons, and/or/not, arithmetic, abs/min/max; no implies token, "
    "membership, lists or sets. For implication use (not C) or P. Preserve "
    "strictness and guards. Return null if unsupported or ambiguous."
)


def load_dotenv(env_path: Path | None = None) -> dict[str, str]:
    """Load simple ``KEY=VALUE`` pairs from ``.env`` into ``os.environ``.

    Existing environment variables are never overwritten.
    """
    path = env_path or (ROOT / ".env")
    loaded: dict[str, str] = {}
    if not path.exists():
        return loaded
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val
            loaded[key] = val
    return loaded


def save(path, obj):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
    temp.replace(path)


def ask(client, prompt, key, ids, attempts=2, *, validate=None):
    suffix = f'\nReturn ONLY a JSON object with a "{key}" object with these exact keys: {list(ids)}.'
    for _ in range(attempts):
        reply = client.complete(prompt + suffix, temperature=0)
        decoder = json.JSONDecoder()
        for index, char in enumerate(reply.text):
            if char != "{":
                continue
            try:
                obj, _ = decoder.raw_decode(reply.text[index:])
            except ValueError:
                continue
            data = obj.get(key, obj)
            if isinstance(data, dict) and set(ids) <= data.keys():
                selected = {i: data[i] for i in ids}
                if validate is None or all(
                    validate(value) for value in selected.values()
                ):
                    return {"data": selected, "raw": reply.text}
    return {"data": {}, "raw": reply.text, "error": "Invalid JSON response schema"}


def ask_alignment(client, prompt, pairs, *, split_invalid=False):
    def valid(judgment):
        return isinstance(judgment, dict) and all(
            field in judgment
            and (judgment[field] is None or type(judgment[field]) is bool)
            for field in ALIGNMENT_CHECKS
        )

    def request(selected, attempts):
        return ask(
            client, prompt + json.dumps(selected), "checks", selected,
            attempts=attempts, validate=valid,
        )

    result = request(pairs, 1 if split_invalid and len(pairs) > 1 else 2)
    if result["data"] or not split_invalid or len(pairs) <= 1:
        return result

    split = {}
    data = {}
    for key, pair in pairs.items():
        try:
            split[key] = request({key: pair}, 1)
        except RuntimeError as exc:
            split[key] = {"data": {}, "error": str(exc)}
        data.update(split[key]["data"])
    result.update(data=data, split=split)
    if len(data) == len(pairs):
        result.pop("error")
    return result


def parse(expression):
    if not isinstance(expression, str):
        return None, "Expected an expression string"
    try:
        node = ast.parse(expression, mode="eval").body
    except SyntaxError as err:
        return None, err.msg
    return node, validate_expression(node)


def compare(left, right):
    nodes = []
    for expression in (left, right):
        node, error = parse(expression)
        if error:
            return {"status": "INVALID_OR_MISSING"}
        if any(
            isinstance(part, ast.BinOp)
            and isinstance(part.op, (ast.Mod, ast.FloorDiv))
            and (
                not isinstance(part.right, ast.Constant)
                or type(part.right.value) is not int
                or part.right.value <= 0
            )
            for part in ast.walk(node)
        ):
            return {"status": "UNSUPPORTED_DIVISOR"}
        nodes.append(node)
    names = sorted(
        {
            n.id
            for node in nodes
            for n in ast.walk(node)
            if isinstance(n, ast.Name) and n.id not in {"max", "min", "abs"}
        }
    )
    env = {name: z3.Int(name) for name in names}
    try:
        a, b = [eval_expr(node, env) for node in nodes]
        if not (z3.is_bool(a) and z3.is_bool(b)):
            return {"status": "NON_BOOLEAN"}
        solver = z3.Solver()
        solver.set(timeout=1500)
        solver.add(z3.Xor(a, b))
        check = solver.check()
        if check == z3.sat:
            model = solver.model()
            return {
                "status": "DIFFERENT",
                "state": {
                    k: model.eval(v, model_completion=True).as_long()
                    for k, v in env.items()
                },
            }
        return {"status": "EQUIVALENT" if check == z3.unsat else "UNKNOWN"}
    except (z3.Z3Exception, SymExecError):
        return {"status": "UNSUPPORTED"}


def passes_alignment(judgment, fields):
    return isinstance(judgment, dict) and all(
        judgment.get(field) is True for field in fields
    )


def validate_judge_models(models):
    names = [model.strip().casefold() for model in models]
    identities = {name.rsplit("/", 1)[-1] for name in names}
    if len(names) != 3 or len(identities) != 3 or "" in identities:
        raise ValueError("Provide exactly three distinct semantic judge model IDs")
    if any("minicpm" in name for name in names):
        raise ValueError("MiniCPM is reserved for generation and translation")
    return tuple(model.strip() for model in models)


def streaming_judge_profile(model):
    preset = JUDGE_STREAM_PROFILES.get(model.casefold().rsplit("/", 1)[-1])
    if preset is None:
        return None
    return {"max_tokens": 4096, "stream": True, "timeout": 45, "stream_timeout": 210, **preset}


def make_model_client(model, base_url, api_key, *, rpm, profile=None, share_with=None):
    options = {"max_retries": 2, **(profile if profile is not None else {"max_tokens": 1800, "timeout": 65})}
    return RateLimitedClient(
        OpenAICompatibleClient(
            base_url=base_url, api_key=api_key, model=model, **options
        ),
        rpm=rpm,
        share_with=share_with,
    )


def alignment_vote(judgments, fields):
    votes = {}
    for model, judgment in judgments.items():
        if passes_alignment(judgment, fields):
            vote = "accept"
        elif isinstance(judgment, dict) and any(
            judgment.get(field) is False for field in fields
        ):
            vote = "reject"
        else:
            vote = "abstain"
        votes[model] = {"vote": vote, "judgment": judgment}
    accepted = sum(vote["vote"] == "accept" for vote in votes.values())
    return {"votes": votes, "accepted": accepted >= 2}


def expected_guard_negation(property_text, guard):
    if guard is None or not NEVER_TRUE_GUARD.search(property_text):
        return None
    return f"not ({ast.unparse(guard)})"


def gather(
    client,
    program,
    output,
    *,
    source=None,
    on_stage=None,
    on_generated=None,
    on_stage_end=None,
    natural_cot=False,
    guided_cot=False,
    value_cot=False,
    joint_cot=False,
    legacy_alignment=False,
    fixed_anchors=False,
    judge_clients=None,
    judge_endpoints=(),
    judge_profiles=None,
):
    """Generate and align claims with optional on-disk benchmark checkpoints."""
    judges = {} if judge_clients is None else judge_clients
    profiles = {} if judge_profiles is None else judge_profiles
    if judges:
        validate_judge_models(judges)
        if legacy_alignment:
            raise ValueError("Majority voting requires strict semantic alignment")
    path = None if output is None else output / (program.replace("/", "_") + ".json")
    stages = json.loads(path.read_text()) if path is not None and path.exists() else {}
    judge_config = {
        "models": list(judges),
        "endpoints": list(judge_endpoints),
        "fixed_anchors": fixed_anchors,
    }
    if profiles:
        judge_config["profiles"] = profiles
    if stages and stages.get("semantic_judges") != (judge_config if judges else None):
        raise ValueError("Use a new output directory when changing the semantic judges")
    if judges:
        stages["semantic_judges"] = judge_config
    generation_stages = {
        "joint",
        "natural_sentences",
        "guided_sentences",
        "value_sentences",
        "joint_values",
        "joint_values_v2",
        JOINT_GENERATION_STAGE,
    }
    generation_stage = "joint"
    if joint_cot:
        generation_stage = JOINT_GENERATION_STAGE
    elif value_cot:
        generation_stage = "value_sentences"
    elif natural_cot:
        generation_stage = "guided_sentences" if guided_cot else "natural_sentences"
    if (generation_stages - {generation_stage}) & stages.keys():
        raise ValueError("Use a new output directory for a different generation prompt")
    if source is None:
        source = ((ROOT / "dataset_250") / program).read_text()
    tree = ast.parse(source)
    lines = {
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.stmt) and not isinstance(node, ast.FunctionDef)
    }
    guards = {
        node.lineno: node.test
        for node in ast.walk(tree)
        if isinstance(node, (ast.If, ast.While))
    }
    strict_alignment = bool(natural_cot or joint_cot or judges) and not legacy_alignment
    alignment_fields = ALIGNMENT_CHECKS if strict_alignment else IMPLICATIONS

    def stage(name, prompt, key, ids, attempts=2, *, validate=None, judge=None, split_invalid=False):
        if not ids:
            return {}
        if fixed_anchors and name not in generation_stages:
            name = f"fixed_{name}"
        cached = stages.get(name, {})
        request_text = prompt + json.dumps(ids) if judge is not None else prompt
        request = hashlib.sha256(request_text.encode()).hexdigest() if judges else None
        if not cached or "error" in cached or cached.get("request") != request:
            if on_stage:
                on_stage(name)
            if judge is None:
                result = ask(client, prompt, key, ids, attempts, validate=validate)
            else:
                try:
                    result = ask_alignment(judge, prompt, ids, split_invalid=split_invalid)
                except RuntimeError as exc:
                    result = {"data": {}, "error": str(exc)}
                result["judge_stage"] = True
            if request is not None:
                result["request"] = request
            stages[name] = result
            if on_stage_end:
                on_stage_end(name, "failed" if "error" in result else "completed")
            if path is not None:
                save(path, stages)
                print(program, name, len(result["data"]), flush=True)
        data = stages[name]["data"]
        return {key: data[key] for key in ids if key in data}

    def check_alignment(name, prompt, pairs):
        if not judges:
            return stage(name, prompt + json.dumps(pairs), "checks", pairs)

        per_model = {
            model: stage(
                f"{name}_judge_{index}", prompt, "checks", pairs, judge=judge,
                split_invalid=model in profiles,
            )
            for index, (model, judge) in enumerate(judges.items(), 1)
        }
        return {
            key: alignment_vote(
                {model: answers.get(key) for model, answers in per_model.items()},
                ALIGNMENT_CHECKS,
            )
            for key in pairs
        }

    def alignment_pass(judgment):
        if judges:
            return bool(judgment and judgment["accepted"])
        return passes_alignment(judgment, alignment_fields)

    numbered = "\n".join(
        f"{n}: {line}" for n, line in enumerate(source.splitlines(), 1)
    )
    if natural_cot:
        guidance = (
            "State one concrete behavior per sentence. Name the relevant variables. "
            "State when it applies and any condition that limits it, including the "
            "relevant branch or loop phase when needed. Keep the descriptions in prose.\n"
            if guided_cot
            else ""
        )
        prompt = (
            "Explain in plain English how this Python function behaves for integer "
            "arguments in [-12,12]. Describe the steps you find important. Write "
            "three ordinary sentences, as you would explain the code to another developer. "
            "Do not output claims or formulas separately. Each JSON value is a sentence.\n"
            + guidance
        )
        if value_cot:
            prompt = (
                "For integer inputs in [-12,12], describe three distinct facts about "
                "the actual values of variables during execution of the Python function. "
                "Write one plain English sentence per fact. Name the variables and the "
                "executable line immediately before which the fact holds. If it only "
                "holds under a condition, state that condition explicitly. Use only "
                "values already available at that point. A loop header can be visited "
                "multiple times, including its final condition test. Describe the value "
                "or relation that actually holds, rather than what an if or assert tests "
                "or how values changed over time. Write prose only, with no separate "
                "Python expressions. For example: Before line 8, whenever x is negative, "
                "y is zero. Choose facts supported by this particular program.\n"
            )
        frozen = stage(
            generation_stage,
            prompt + numbered,
            "sentences",
            ("1", "2", "3"),
        )
        if len(frozen) != 3 or any(
            not isinstance(text, str) or not text.strip() for text in frozen.values()
        ):
            raise ValueError("Expected three nonempty source sentences")
        anchored = {}
        if fixed_anchors:
            for key, sentence in frozen.items():
                match = EXPLICIT_PRE_STATE.fullmatch(sentence.strip())
                if match:
                    anchored[key] = (int(match[1]), match[2])
        anchored_inputs = {
            key: {"line": line, "description": description}
            for key, (line, description) in anchored.items()
            if line in lines
        }
        fixed_expressions = stage(
            "anchor_expressions",
            "Translate each description to a Python Boolean expression evaluated immediately "
            "before the given executable line. The line is fixed. Each ID must map to an "
            "expression string or null if the description cannot be represented as a "
            "fact about variables at that point. The source description may be false. "
            "Preserve all conditions and do not infer facts from the code. A description "
            "of a test or of an assignment that occurs at the given line is not a "
            "before-state fact. "
            + RULES
            + "\n"
            + numbered
            + "\nDescriptions with fixed lines: "
            + json.dumps(anchored_inputs),
            "expressions",
            anchored_inputs,
            validate=lambda value: value is None or isinstance(value, str),
        )
        unanchored = {
            key: sentence for key, sentence in frozen.items() if key not in anchored
        }
        translated = stage(
            "natural_translation",
            "Translate each frozen description into an equivalent Python Boolean claim "
            "before every execution of ONE statement, on integer inputs in [-12,12]. "
            "Return an object with line and expression per ID, or null if no equivalent "
            "claim can represent the complete sentence. A description may be false; "
            "preserve it instead of inferring what should be true from the code. "
            "For an assignment description, a before-state at a later line is valid "
            "only when it captures the same event and conditions. Do not drop branches, "
            "conditions, return behavior, or temporal details. "
            + RULES
            + ' Use JSON like {"anchors":{"1":{"line":5,"expression":"x > 0"},"2":null}}. '
            "Each non-null value must be a JSON object with both fields, with an integer "
            "line number and a Python expression string."
            + "\n"
            + numbered
            + "\nFrozen sentences: "
            + json.dumps(unanchored),
            "anchors",
            unanchored,
            validate=lambda value: (
                value is None
                or (
                    isinstance(value, dict)
                    and type(value.get("line")) is int
                    and isinstance(value.get("expression"), str)
                )
            ),
        )
        if len(translated) != len(unanchored) or len(fixed_expressions) != len(
            anchored_inputs
        ):
            raise ValueError("Expected one translation or explicit null per sentence")
        initial = {
            key: {
                **(translated[key] if isinstance(translated.get(key), dict) else {}),
                "text": sentence,
            }
            for key, sentence in frozen.items()
        }
        for key, (line, description) in anchored.items():
            initial[key].update(
                line=line, expression=fixed_expressions.get(key), property=description
            )
    else:
        step_ids = ("1", "2", "3") if joint_cot else ("1", "2")
        count_text = "3" if joint_cot else "TWO"
        joint_guidance = (
            "Choose facts that explain a consequence of computation, a relationship "
            "between variables, or a value at a meaningful branch or loop point. "
            "Use different variables, conditions, or line numbers across the three facts "
            "where possible. Replace repeated meanings, including when one sentence "
            "rephrases another as a disjunction. Skip identities such as x equals x, "
            "restatements of an input binding, and expressions true for arbitrary integer "
            "states. Keep a genuine guard "
            "when the fact only holds under a condition. A sentence must state what "
            "actually holds at the given line on every applicable visit. Saying that "
            "the program tests a property is not a value fact. Before returning the "
            "pairs, check that the English and Python agree on negation, strict versus "
            "non-strict inequalities, and all conditions. A claim of the form 'if A then B' "
            "has the same meaning as '(not A) or B'. "
            if joint_cot
            else ""
        )
        initial = stage(
            generation_stage,
            f"Work only with integer inputs in [-12,12]. Produce {count_text} short English reasoning "
            "steps about different facts of the actual program. For each, pick an executable "
            "line L and a single Boolean fact about the current values of named variables "
            "already assigned before L. State a comparison or a comparison under one explicit "
            "condition, using actual variable names. Express only one fact per sentence. "
            'Start each sentence exactly with "Before every execution of line L, " and replace '
            "L with the actual line number. For a loop header, include the final guard test. "
            "Avoid pronouns, input bounds, types, copying asserts, reachability, returning, "
            "previous iterations and values assigned by line L itself. "
            "Write the sentence first, then a Python expression with exactly the same meaning. "
            "If a proposed fact needs unavailable state or unsupported syntax, choose a "
            "different useful fact before writing the sentence. "
            + joint_guidance
            + 'Example {"items":{"1":{"text":"Before every execution of line 5, x is positive.",'
            '"expression":"x > 0"},"2":{"text":"Before every execution of line 8, if n '
            'is negative then y equals zero.","expression":"(not (n < 0)) or y == 0"}}}. '
            + RULES
            + "\n"
            + numbered,
            "items",
            step_ids,
            validate=(
                lambda item: (
                    isinstance(item, dict)
                    and isinstance(item.get("text"), str)
                    and PREFIX.fullmatch(item["text"].strip()) is not None
                    and isinstance(item.get("expression"), str)
                )
            )
            if joint_cot
            else None,
        )
        if joint_cot and len(initial) != len(step_ids):
            raise ValueError("Expected three source sentences with paired expressions")
        if joint_cot and on_generated:
            on_generated([initial[key]["text"] for key in step_ids])
    rows = {}
    invalid = {}
    for key, item in initial.items():
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            continue
        source_text = item["text"]
        match = PREFIX.fullmatch(source_text.strip())
        row = {"sentence": source_text, "initial_expression": item.get("expression")}
        if "property" in item:
            row["anchor_source"] = "explicit"
        rows[key] = row
        line = item.get("line") if natural_cot else (int(match[1]) if match else None)
        if type(line) is not int or line not in lines:
            row["unsupported_reason"] = "No supported statement anchor."
            continue
        property_text = item.get("property", source_text) if natural_cot else match[2]
        row.update(line=line, property=property_text)
        if OUTSIDE_STATE_SCOPE.search(property_text):
            row["unsupported_reason"] = (
                "The statement describes control flow or assignment history."
            )
            continue
        _, error = parse(item.get("expression"))
        if not error:
            row["expression"] = item["expression"]
        elif item.get("expression") is not None:
            invalid[key] = {
                "sentence": source_text,
                "previous": item["expression"],
                "error": error,
            }
    repaired = stage(
        "repair",
        "Repair each invalid expression from its source sentence. "
        "Keep the sentence meaning even if false in the program. "
        + RULES
        + "\n"
        + json.dumps(invalid),
        "expressions",
        invalid,
        attempts=1,
    )
    for key, expr in repaired.items():
        if parse(expr)[1] is None:
            rows[key]["expression"] = expr
            rows[key]["repaired"] = True
    inputs = {k: r["expression"] for k, r in rows.items() if "expression" in r}
    back = stage(
        "reverse",
        "Describe each Python Boolean expression as a precise English "
        "property. Keep identifiers and all qualifiers or alternatives. "
        "Use no information about the program. Values must be English strings.\n"
        + json.dumps(inputs),
        "sentences",
        inputs,
    )
    pairs = {
        k: {"source": rows[k]["property"], "reverse": v}
        for k, v in back.items()
        if isinstance(v, str)
    }
    checks = check_alignment(
        "strict_nli" if strict_alignment else "nli",
        (
            ALIGNMENT_PROMPT
            if strict_alignment
            else "For each pair, does source imply reverse? Does reverse imply source? "
            "Use arbitrary integer states. Each value must have two Booleans "
            "named source_implies_reverse and reverse_implies_source, or null when unclear. "
            "Judge each direction carefully.\n"
        ),
        pairs,
    )
    pending = {}
    for key in inputs:
        row = rows[key]
        judgment = checks.get(key)
        row["back_translation"] = back.get(key)
        row["nli"] = judgment
        row["nli_pass"] = alignment_pass(judgment)
        expected = (
            expected_guard_negation(row["property"], guards.get(row["line"]))
            if strict_alignment
            else None
        )
        if expected is not None:
            row["expected_guard_negation"] = expected
        if not row["nli_pass"] or expected is not None:
            pending[key] = row["property"]
    second = stage(
        "strict_blind_translation" if strict_alignment else "blind_translation",
        "Translate each English property to one Python Boolean "
        "expression over exactly the variable names in the text. Return an expression "
        "string per ID. Do not assume anything about program state. "
        + RULES
        + "\n"
        + json.dumps(pending),
        "expressions",
        pending,
    )
    alternate_candidates = {
        key: expression
        for key, expression in second.items()
        if parse(expression)[1] is None
    }
    alternate_back = stage(
        "strict_alternate_reverse" if strict_alignment else "alternate_reverse",
        "Describe each given Python Boolean expression in precise English. "
        "Keep all negations and distinguish 'and' from 'or'. Keep variable names.\n"
        + json.dumps(alternate_candidates),
        "sentences",
        alternate_candidates,
    )
    alternate_pairs = {
        k: {"source": rows[k]["property"], "reverse": value}
        for k, value in alternate_back.items()
        if isinstance(value, str)
    }
    alternate_checks = check_alignment(
        "strict_alternate_nli" if strict_alignment else "alternate_nli",
        (
            ALIGNMENT_PROMPT
            if strict_alignment
            else "On arbitrary integer states, compare source and reverse in both directions. "
            "For each ID return source_implies_reverse and reverse_implies_source as Boolean fields. "
            "Only mark true if the implication holds for every state.\n"
        ),
        alternate_pairs,
    )
    for k, pair in alternate_pairs.items():
        row = rows[k]
        judgment = alternate_checks.get(k)
        row["alternate_back_translation"] = pair["reverse"]
        row["alternate_nli"] = judgment
        row["alternate_nli_pass"] = alignment_pass(judgment)
    return {
        "program": program,
        "rows": rows,
        "blind": second,
        "strict_alignment": strict_alignment,
        "stage_errors": {
            k: v["error"] for k, v in stages.items() if "error" in v and not v.get("judge_stage")
        },
    }


def confirmed_status(item):
    if item is None:
        return "UNDECIDED"
    status = item.status.value
    if status == "VERIFIED":
        return status
    if (
        status == "COUNTEREXAMPLE"
        and item.counterexample
        and item.counterexample.replay_verdict is True
    ):
        return status
    return "UNDECIDED"


def verify_claim(
    source,
    program,
    bounds,
    line,
    expression,
    *,
    loop_target_invariants=True,
    invariant_generator=None,
    on_event=None,
):
    result = run_pipeline(
        source,
        program_id=program,
        precondition=bounds or "True",
        suggested_claims=[{"line": line, "expression": expression}],
        use_llm=False,
        enable_feedback=False,
        enable_loop_target_invariants=loop_target_invariants,
        invariant_generator=invariant_generator,
        do_replay=True,
        on_event=on_event,
    )
    return next(
        (v for v in result.claim_results if v.claim_id.startswith("llm_claim_")), None
    )


def concrete_search(source, node_id, expression):
    probe = Probe("claim", node_id, expression)
    if probe.unsupported:
        return None
    runner = Runner(source, [probe])
    if probe.key not in runner.placed:
        return None
    values = (0, -1, 1, -12, 12)
    for case in itertools.islice(
        itertools.product(values, repeat=len(runner.params)), 40
    ):
        inputs = dict(zip(runner.params, case, strict=True))
        records, _ = runner.run(inputs, [probe.key], LOOP_BUDGET)
        record = records[probe.key]
        if record["violation"] is not None:
            return {
                "input": inputs,
                "state": record["state"],
                "visit": record["violation"],
            }
    return None


def integer_bounds(parameters):
    return " and ".join(f"(-12 <= {name} and {name} <= 12)" for name in parameters)


def score(data, *, loop_target_invariants=False, source=None, invariant_generator=None, on_event=None):
    program = data["program"]
    if source is None:
        source = ((ROOT / "dataset_250") / program).read_text()
    (fn,) = ast.parse(source).body
    bounds = integer_bounds(a.arg for a in fn.args.args)
    strict = data.get("strict_alignment", False)
    for key, row in data["rows"].items():
        attempt = 1

        def observe(event):
            if on_event and str(event.get("claim_id", "")).startswith("llm_claim_"):
                on_event({**event, "claim_id": key, "attempt": attempt})
        row["text_nli_only"] = row["text_with_fallback"] = row["text_with_fix"] = (
            "UNDECIDED"
        )
        if "expression" not in row:
            continue
        expression = row["expression"]
        expected = row.get("expected_guard_negation")
        if expected is not None:
            row["guard_alignment"] = compare(expression, expected)
            row["nli_pass"] &= row["guard_alignment"]["status"] == "EQUIVALENT"
            if row.get("alternate_nli_pass"):
                row["alternate_guard_alignment"] = compare(data["blind"][key], expected)
                row["alternate_nli_pass"] = (
                    row["alternate_guard_alignment"]["status"] == "EQUIVALENT"
                )
        if not row["nli_pass"]:
            row["blind_expression"] = data["blind"].get(key)
            row["fallback"] = compare(expression, row["blind_expression"])
            if strict and not row.get("alternate_nli_pass"):
                continue
        item = None
        if not strict or row["nli_pass"]:
            item = verify_claim(
                source,
                program,
                bounds,
                row["line"],
                expression,
                loop_target_invariants=loop_target_invariants,
                invariant_generator=invariant_generator,
                on_event=observe,
            )
        if item is not None:
            row["predicate"] = item.model_dump(mode="json")
        status = confirmed_status(item)
        equivalent = (
            not strict and row.get("fallback", {}).get("status") == "EQUIVALENT"
        )
        if row["nli_pass"]:
            row["text_nli_only"] = status
        if row["nli_pass"] or equivalent:
            row["text_with_fallback"] = status
            row["text_with_fix"] = status
        else:
            if not row.get("alternate_nli_pass"):
                continue
            expression = row["blind_expression"]
            attempt = 2
            item = verify_claim(
                source,
                program,
                bounds,
                row["line"],
                expression,
                loop_target_invariants=loop_target_invariants,
                invariant_generator=invariant_generator,
                on_event=observe,
            )
            if item is not None:
                row["alternate_predicate"] = item.model_dump(mode="json")
            row["text_with_fix"] = confirmed_status(item)
        if (
            item is not None
            and item.anchor.node_ids
            and (
                item.status.value in {"VERIFIED", "UNKNOWN_TIMEOUT"}
                or (
                    item.status.value == "COUNTEREXAMPLE"
                    and row["text_with_fix"] == "UNDECIDED"
                )
            )
        ):
            if on_event:
                on_event({"type": "stage", "stage": "concrete_search", "status": "running", "claim_id": key,
                          "attempt": attempt, "data": {"backend_status": item.status.value}})
            witness = concrete_search(source, item.anchor.node_ids[0], expression)
            if on_event:
                on_event({"type": "stage", "stage": "concrete_search", "status": "completed", "claim_id": key,
                          "attempt": attempt, "data": {"violation_found": witness is not None}})
            if witness is not None:
                row["concrete_witness"] = witness
                row["text_with_fix"] = "COUNTEREXAMPLE"
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output and checkpoint directory. Use a new directory for fresh CoT.",
    )
    parser.add_argument(
        "--program-ids", type=Path, help="JSON list of dataset program IDs."
    )
    parser.add_argument(
        "--rpm", type=float, default=10, help="Request limit per minute per endpoint."
    )
    prompt_options = parser.add_mutually_exclusive_group()
    prompt_options.add_argument(
        "--natural-cot",
        action="store_true",
        help="Freeze natural-language descriptions before translating them.",
    )
    prompt_options.add_argument(
        "--guided-cot",
        action="store_true",
        help="Freeze prose with one behavior per sentence and explicit conditions.",
    )
    prompt_options.add_argument(
        "--value-cot",
        action="store_true",
        help="Freeze prose descriptions of actual variable values at a specific line.",
    )
    prompt_options.add_argument(
        "--joint-cot",
        action="store_true",
        help="Generate three prose descriptions and their Python expressions together.",
    )
    parser.add_argument(
        "--legacy-alignment",
        action="store_true",
        help="Use the original alignment checks for a controlled comparison.",
    )
    parser.add_argument(
        "--fixed-anchors",
        action="store_true",
        help="Keep the line number stated explicitly in each natural-language description.",
    )
    parser.add_argument(
        "--loop-target-invariants",
        action="store_true",
        help="Prove claims at loop headers and body statements with induction and Spacer.",
    )
    parser.add_argument(
        "--judge-model",
        action="append",
        default=[],
        help="Repeat with three distinct model IDs to enable semantic majority voting",
    )
    args = parser.parse_args()
    judge_models = ()
    if args.judge_model:
        try:
            judge_models = validate_judge_models(args.judge_model)
        except ValueError as exc:
            parser.error(str(exc))
        if args.legacy_alignment:
            parser.error("--judge-model requires strict alignment")
    natural_cot = args.natural_cot or args.guided_cot or args.value_cot
    if args.fixed_anchors and not natural_cot:
        parser.error("--fixed-anchors requires a natural-language CoT prompt")
    if args.rpm <= 0:
        parser.error("--rpm must be positive")
    programs = PROGRAMS
    if args.program_ids:
        programs = tuple(json.loads(args.program_ids.read_text()))
        known = set(
            json.loads((ROOT / "dataset_250" / "program_ids_250.json").read_text())
        )
        if not programs or len(set(programs)) != len(programs) or set(programs) - known:
            parser.error("--program-ids must contain distinct IDs from dataset_250")

    results_path = args.out_dir / "results_fixed.json"
    load_dotenv()

    tokenlab_url = os.environ["TOKENLAB_BASE_URL"]
    tokenlab_key = os.environ["TOKENLAB_API_KEY"]
    client = make_model_client(MODEL, tokenlab_url, tokenlab_key, rpm=args.rpm)
    limits = {tokenlab_url.rstrip("/"): client}
    judge_clients = {}
    judge_endpoints = []
    judge_profiles = {}
    for index, model in enumerate(judge_models, 1):
        override = os.environ.get(f"COT_JUDGE_{index}_BASE_URL")
        base_url = override or tokenlab_url
        key = os.environ.get(f"COT_JUDGE_{index}_API_KEY", None if override else tokenlab_key)
        endpoint = base_url.rstrip("/")
        profile = streaming_judge_profile(model)
        if profile is not None:
            judge_profiles[model] = profile
        judge_clients[model] = make_model_client(
            model, base_url, key, rpm=args.rpm, profile=profile, share_with=limits.get(endpoint)
        )
        limits.setdefault(endpoint, judge_clients[model])
        judge_endpoints.append(hashlib.sha256(endpoint.encode()).hexdigest())
    if results_path.exists():
        previous = json.loads(results_path.read_text())
        if (
            previous.get("semantic_judges", []) != list(judge_models)
            or previous.get("semantic_judge_endpoints", []) != judge_endpoints
            or previous.get("semantic_judge_profiles", {}) != judge_profiles
        ):
            parser.error("Use a new output directory when changing the semantic judges")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    errors, results = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(
                gather,
                client,
                p,
                args.out_dir,
                natural_cot=natural_cot,
                guided_cot=args.guided_cot,
                value_cot=args.value_cot,
                joint_cot=args.joint_cot,
                legacy_alignment=args.legacy_alignment,
                fixed_anchors=args.fixed_anchors,
                judge_clients=judge_clients,
                judge_endpoints=judge_endpoints,
                judge_profiles=judge_profiles,
            ): p
            for p in programs
        }
        for future in concurrent.futures.as_completed(futures):
            p = futures[future]
            try:
                batch = future.result()
                if args.joint_cot and batch["stage_errors"]:
                    raise ValueError(f"Failed model stages: {batch['stage_errors']}")
                results[p] = score(
                    batch, loop_target_invariants=args.loop_target_invariants
                )
            except Exception as exc:
                errors[p] = str(exc)
                print(p, exc, flush=True)
            save(
                results_path,
                {
                    "model": MODEL,
                    "input_domain": [-12, 12],
                    "generation_mode": (
                        "joint_values"
                        if args.joint_cot
                        else "natural_frozen"
                        if natural_cot
                        else "structured_joint"
                    ),
                    "generation_stage": JOINT_GENERATION_STAGE
                    if args.joint_cot
                    else None,
                    "guided_cot": args.guided_cot,
                    "value_cot": args.value_cot,
                    "fixed_anchors": args.fixed_anchors,
                    "loop_target_invariants": args.loop_target_invariants,
                    "alignment_mode": "strict"
                    if (natural_cot or args.joint_cot or judge_models) and not args.legacy_alignment
                    else "legacy",
                    "semantic_judges": list(judge_models),
                    "semantic_judge_endpoints": judge_endpoints,
                    "semantic_judge_profiles": judge_profiles,
                    "programs": results,
                    "errors": errors,
                },
            )
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
