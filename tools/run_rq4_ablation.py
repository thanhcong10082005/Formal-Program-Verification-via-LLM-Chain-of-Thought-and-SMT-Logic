#!/usr/bin/env python3
"""RQ4 ablation: LLM claims on/off and feedback on/off, with full call logging.

Nothing is sent to a model unless ``--execute`` is given; the default is a dry
run that only prints the plan. ``src/`` and ``run_benchmark.py`` keep their
behaviour: this script only wraps them.

Per program, three arms share the same model replies (replayed from a cache),
so they differ only in the switch under study:

* ``llm_off``             source asserts only, template invariants, no feedback
* ``llm_on_no_feedback``  LLM claims and LLM invariants (this is round one)
* ``llm_on_feedback``     the same, plus the retrospective feedback loop

Every request and reply is stored, so round-one claim texts and counterexamples
survive, and (``ask_final_verdict``) the claim-generating call also states its
own verdict on the program, which the benchmark log never captured.

    python tools/run_rq4_ablation.py                      # dry run
    python tools/run_rq4_ablation.py --execute --limit 5  # costs LLM calls
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "src", ROOT / "tools"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from astverifier.core.feedback import (  # noqa: E402
    FEEDBACK_SYSTEM_PROMPT,
    RetrospectiveFeedbackLoop,
)
from astverifier.core.invariants import LoopInvariantGenerator  # noqa: E402
from astverifier.core.pipeline import (  # noqa: E402
    BASELINE_AST_ANCHORED,
    run_pipeline,
)
from astverifier.llm.gemini import SYSTEM_PROMPT, LLMVerificationPlan  # noqa: E402

DEFAULT_CONFIG = ROOT / "tools" / "rq4_ablation_config.json"
ARMS = ("llm_off", "llm_on_no_feedback", "llm_on_feedback")
FINAL_VERDICTS = ("VERIFIED", "COUNTEREXAMPLE", "UNREACHABLE")

FINAL_VERDICT_REQUEST = (
    "\nAlso add a key \"final_verdict\": your own judgement of the program's "
    "assert statement over all inputs, exactly one of \"VERIFIED\" (it always "
    "holds when reached), \"COUNTEREXAMPLE\" (some input violates it) or "
    "\"UNREACHABLE\" (no input reaches it)."
)


def claim_request(source: str, ask_final_verdict: bool) -> tuple[str, str]:
    """The claim-generation request of ``run_benchmark``, optionally extended.

    A unit test asserts that with ``ask_final_verdict=False`` this is
    byte-identical to what ``_run_proposed_llm_with_client`` sends.
    """
    numbered = "\n".join(
        f"{index + 1:3d} | {line}" for index, line in enumerate(source.splitlines()))
    prompt = (
        f"Here is the Python program to verify:\n\n"
        f"```python\n{numbered}\n```\n\n"
        "Please analyze the function, provide a concise Chain-of-Thought reasoning "
        "trace (at most 4 sentences) about its state transitions and invariants, and "
        "suggest up to 4 key verification claims tied to the correct line numbers "
        "(remembering that a claim on line L holds in the PRE-STATE immediately "
        "before line L executes)."
    )
    system = (
        SYSTEM_PROMPT
        + "\n\nKeep cot_trace concise (<= 4 sentences) and output at most 4 claims.\n"
        "Respond ONLY with a valid compact JSON object matching this schema:\n"
        '{"cot_trace": "<concise reasoning>", "claims": [{"line": <int>, '
        '"expression": "<python boolean expr>"}]}'
    )
    if ask_final_verdict:
        system += FINAL_VERDICT_REQUEST
    return prompt, system


class RecordingClient:
    """Log every call; answer a repeated request from the cache.

    The cache is keyed on the request and on how often the current arm has
    already sent it, so a retry inside an arm is a fresh sample while the next
    arm replays the same sequence.
    """

    def __init__(self, inner):
        self.inner = inner
        self.cache: dict = {}
        self.log: list[dict] = []
        self.arm = ""
        self._seen: dict = {}

    def start_arm(self, arm: str):
        self.arm, self._seen = arm, {}

    def complete(self, prompt: str, *, system: str = "", temperature: float = 0.0):
        request = (system, prompt, temperature)
        ordinal = self._seen.get(request, 0)
        self._seen[request] = ordinal + 1
        key = (*request, ordinal)
        cached = key in self.cache
        kind = (
            "feedback" if system == FEEDBACK_SYSTEM_PROMPT
            else "claims" if self.arm == "claims" else "invariant_or_other")
        if not cached:
            try:
                self.cache[key] = self.inner.complete(
                    prompt, system=system, temperature=temperature)
            except Exception as exc:
                self.log.append({"arm": self.arm, "kind": kind, "prompt": prompt,
                                 "system": system, "error": str(exc)})
                raise
        reply = self.cache[key]
        self.log.append({
            "arm": self.arm, "kind": kind, "cached": cached, "prompt": prompt,
            "system": system, "temperature": temperature, "reply": reply.text,
            "tokens_in": reply.tokens_in, "tokens_out": reply.tokens_out,
            "model": reply.model,
        })
        return reply


def run_program(program_id: str, source: str, client, config: dict) -> dict:
    """Run all arms for one program against ``client`` (any ``LLMClient``)."""
    recorder = RecordingClient(client)
    recorder.start_arm("claims")
    prompt, system = claim_request(source, config.get("ask_final_verdict", True))
    claims, cot, verdict, error = None, "", None, None
    tokens = (0, 0)
    try:
        reply = recorder.complete(
            prompt, system=system, temperature=config.get("temperature", 0.1))
        tokens = (reply.tokens_in, reply.tokens_out)
        data = reply.json()
        plan = LLMVerificationPlan.model_validate(data)
        claims, cot = list(plan.claims), plan.cot_trace
        stated = str(data.get("final_verdict", "")).strip().upper()
        verdict = stated if stated in FINAL_VERDICTS else None
    except Exception as exc:  # noqa: BLE001 - recorded in the output
        error = str(exc)

    record = {
        "program_id": program_id,
        "llm_error": error,
        "llm_final_verdict": verdict,
        "cot_trace": cot,
        "round1_claims": [c.model_dump() for c in claims or []],
        "arms": {},
    }
    for arm in config.get("arms", ARMS):
        recorder.start_arm(arm)
        common = {
            "program_id": program_id, "source_path": program_id,
            "baseline": BASELINE_AST_ANCHORED, "do_replay": True, "use_llm": False,
            "feedback_on_asserts": False, "enable_invariants": True,
        }
        if arm == "llm_off":
            result = run_pipeline(
                source, enable_feedback=False,
                invariant_generator=LoopInvariantGenerator(
                    llm_client=None, use_llm=False),
                **common)
        elif arm in ("llm_on_no_feedback", "llm_on_feedback"):
            feedback = arm == "llm_on_feedback"
            result = run_pipeline(
                source, suggested_claims=claims, llm_error_message=error,
                cot_trace=cot, tokens_in=tokens[0], tokens_out=tokens[1],
                enable_feedback=feedback,
                feedback_loop=RetrospectiveFeedbackLoop(
                    llm_client=recorder,
                    max_iterations=config.get("feedback_max_iterations", 2),
                ) if feedback else None,
                invariant_generator=LoopInvariantGenerator(
                    llm_client=recorder,
                    max_attempts=config.get("invariant_max_attempts", 1),
                    use_llm=True),
                **common)
        else:
            raise ValueError(f"unknown arm {arm!r}")
        record["arms"][arm] = result.model_dump(mode="json")
    record["calls"] = recorder.log
    return record


def completed_ids(path: Path) -> set[str]:
    """Programs already recorded without any failed call (resume support)."""
    done = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                if not record["llm_error"] and not any(
                        "error" in call for call in record["calls"]):
                    done.add(record["program_id"])
    return done


def output_path(config: dict, override: str | None) -> Path:
    path = Path(override or config["out_dir"])
    path = (path if path.is_absolute() else ROOT / path).resolve()
    for protected in (ROOT / "results" / "benchmark_250", ROOT / "dataset_250"):
        if path == protected.resolve() or protected.resolve() in path.parents:
            raise ValueError(f"refusing to write inside {protected}")
    return path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--execute", action="store_true",
                        help="really call the model (default: dry run)")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--out-dir")
    args = parser.parse_args(argv)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    dataset = ROOT / config["dataset_dir"]
    ids = json.loads((dataset / config["id_list"]).read_text(encoding="utf-8"))
    ids = ids["program_ids"] if isinstance(ids, dict) else ids
    if args.limit:
        ids = ids[: args.limit]
    out = output_path(config, args.out_dir)
    log = out / "records.jsonl"
    pending = [i for i in ids if i not in completed_ids(log)]
    print(json.dumps({
        "mode": "EXECUTE" if args.execute else "DRY RUN (no model calls)",
        "provider": config["provider"], "model": config["model"],
        "arms": config.get("arms", ARMS), "programs": len(ids),
        "pending": len(pending), "output": str(log),
        "ask_final_verdict": config.get("ask_final_verdict", True),
    }, indent=2))
    if not args.execute:
        return 0

    import run_benchmark

    run_benchmark.load_dotenv()
    client, _ = run_benchmark.build_llm_client(argparse.Namespace(
        provider=config["provider"], model=config["model"], base_url=None,
        api_key=None, timeout=config.get("timeout", 120.0),
        retry_base_delay=config.get("retry_base_delay", 5.0),
        seed=config.get("seed", 42), max_tokens=config.get("max_tokens", 0),
        reasoning_effort=config.get("reasoning_effort", ""),
        rpm=config.get("rpm", 0)))
    out.mkdir(parents=True, exist_ok=True)
    for number, program_id in enumerate(pending, 1):
        source = (dataset / program_id).read_text(encoding="utf-8")
        record = run_program(program_id, source, client, config)
        with log.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(f"[{number}/{len(pending)}] {program_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
