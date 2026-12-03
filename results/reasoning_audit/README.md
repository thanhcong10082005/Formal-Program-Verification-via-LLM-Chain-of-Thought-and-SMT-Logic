# Offline audit of LLM reasoning steps (PROPOSED_LLM, 250 programs)

```
pip install -e . matplotlib          # matplotlib only for the two figures
python tools/analyze_reasoning_audit.py
```

Offline and deterministic (seed 20261204; two consecutive runs gave identical
files on one machine). About 3-4 minutes. It reads `results/benchmark_250/` and
`dataset_250/` and writes only here. `tables.md` and `summary.json` collect the
numbers; each table is also a CSV. (`literature_check.md` is not produced by
this script.)

## Data and method

* 1135 claim results = 250 source asserts + 885 LLM-proposed claims ("steps"):
  804 `llm_claim_i_Ln` and 81 `llm_claim_i_Ln_verified_by_feedback`. There are no
  template or fallback invariants among claim results.
* **Rounds.** The feedback loop overwrites a repaired claim, but it only runs
  after a replay-confirmed COUNTEREXAMPLE and renames the result. So the
  first-round *status* of all 885 steps is recoverable. The first-round *text
  and inputs* of the 81 repaired steps are lost. RQ1-RQ3 use first-round status.
* **False step** = first-round COUNTEREXAMPLE. UNSUPPORTED, TRANSLATION_ERROR,
  UNKNOWN_TIMEOUT and UNREACHABLE are not counted as false. "Decided" =
  VERIFIED or COUNTEREXAMPLE.
* Claim text is never `eval`-ed by the audit: a whitelisted AST is compiled to
  closures. The optional cross-check calls the pipeline's own replay (which does
  use `eval` in a subprocess) only on text that passed that whitelist.
* Timing follows the claim prompt: a claim on line L is checked immediately
  before L; on a `while` header, before every condition test.
* **Execution search:** boundary grid plus 1500 seeded random inputs per
  program, 2000 loop iterations per run. A violation is a concrete witness. No
  violation is *not* a proof, so every "falsified" count is a lower bound.

## Read this first: the auditor is not sound on VERIFIED loop claims

Execution falsifies **44 of 523** final VERIFIED steps (34 of 442 first-round,
10 of 81 feedback-refined). All 44 are on loops; 0 of 300 VERIFIED claims on
straight-line, branch or after-loop lines were falsified.

| Where | Falsified / VERIFIED | Cause (checked by reading source and witnesses) |
|---|---|---|
| `while` header | 32 / 164 (22 "complete paths", 10 feedback-refined) | the claim is only checked at loop entry; all 32 fail on a later visit |
| loop body | 12 / 59 (all loop-invariant route) | the claim is checked on the loop-exit state; all 12 fail on the first visit |

Examples: `x >= 0` on `while x >= 0:` (loops/p0145) and `x >= 0` on `x = x + 1`
when x starts at -1 (loops/p0016) are both reported VERIFIED. The pipeline was
not changed. This must be fixed, or disclosed, before the tool is presented as a
sound auditor. In addition 26 of 99 UNKNOWN_TIMEOUT steps are false by execution.

## RQ1: step verdicts and error rate (n = 885)

| First round | all | arithmetic (102) | conditionals (131) | loops (571) | unreachable (81) |
|---|---|---|---|---|---|
| VERIFIED | 442 | 45 | 80 | 273 | 44 |
| COUNTEREXAMPLE | 216 | 17 | 22 | 174 | 3 |
| UNREACHABLE | 15 | 0 | 0 | 0 | 15 |
| UNSUPPORTED | 92 | 40 | 24 | 11 | 17 |
| TRANSLATION_ERROR | 21 | 0 | 5 | 14 | 2 |
| UNKNOWN_TIMEOUT | 99 | 0 | 0 | 99 | 0 |
| refuted / all | 24.4% | 16.7% | 16.8% | 30.5% | 3.7% |
| refuted / decided | 32.8% | 27.4% | 21.6% | 38.9% | 6.4% |

| Error-rate variant (first round) | over all steps | over decided |
|---|---|---|
| refuted | 216/885 = 24.4% (Wilson 21.7-27.3; program bootstrap 21.3-27.6) | 216/658 = 32.8% (29.3-36.5) |
| without 22 tautologies | 216/863 = 25.0% | 216/638 = 33.9% |
| without tautologies and 105 initial-value copies | 216/758 = 28.5% | 216/567 = 38.1% |
| without 127 restatements of the program assert | 179/758 = 23.6% | 179/540 = 33.1% |
| refuted or "VERIFIED" but falsified | 250/885 = 28.2% | 250/658 = 38.0% |
| plus falsified UNKNOWN steps | 276/885 = 31.2% | - |
| forgiving 29 timing slips (below) | 187/885 = 21.1% | - |

* After feedback (the logged final state): VERIFIED 523, COUNTEREXAMPLE 135
  (15.3% of all, 20.5% of 658 decided). Do not report this as the LLM's error
  rate.
* Tautologies = valid with every name free. 20 of the 442 first-round VERIFIED
  are tautologies (VERIFIED share 49.9% -> 422/863 = 48.9% without them). The 81
  refined claims add 7 more (final VERIFIED 523/885 = 59.1% -> 496/856 = 57.9%).
  A repaired step's lost original was refuted, so it was not a tautology.
* **Timing slips.** The prompt asks for pre-state claims. Of the 135 refuted
  steps with logged text, 29 are true on every sampled run immediately *after*
  their line (10 on assignments, 19 on early-return guards `if not P: return`
  claiming P). The 81 lost originals cannot be checked. Many "false steps" are
  therefore line-placement errors, not wrong beliefs about values.

## RQ2 and RQ3: there is no same-call LLM verdict

The PROPOSED_LLM program verdict is Z3's answer on the source assert (250/250
correct). The reply schema holds only `cot_trace` and `claims`. **A true RQ2/RQ3
cannot be computed from this log.**

### Cross-run proxy (steps and verdict come from different generations)

LLM-only columns of `verdicts.csv`: C, D, F, G, H, M. Primary, declared before
the join: **D** (direct judgement from source, same model, no solver). D has one
non-LLM element, a boundary-witness replay that can force COUNTEREXAMPLE; the
number of overrides was not determined. The unreachable category is excluded
(n = 220) because these baselines get none of it right by construction.
Predictor: at least one refuted first-round step that does not restate the assert.

| Baseline | RQ2: P(false step, given verdict right) | wrong, with false step | wrong, without | Fisher p | MH OR by category (p) | MH OR by category and label (p) | Holm p |
|---|---|---|---|---|---|---|---|
| **D (primary)** | 93/181 = 51.4% [44.1, 58.6] | 25/118 | 14/102 | 0.16 | 1.66 (0.20) | 1.30 (0.58) | 0.40 |
| C | 87/174 = 50.0% | 31/118 | 15/102 | 0.046 | 2.25 (0.037) | 1.54 (0.35) | 0.15 |
| F (sees test runs) | 102/200 = 51.0% | 16/118 | 4/102 | 0.017 | 3.57 (0.013) | 3.39 (0.043) | 0.067 |
| G | 71/146 = 48.6% | 47/118 | 27/102 | 0.045 | 1.87 (0.051) | 1.53 (0.20) | 0.15 |
| H | 102/196 = 52.0% | 16/118 | 8/102 | 0.20 | 1.82 (0.26) | 1.36 (0.65) | 0.40 |
| M | 75/160 = 46.9% | 43/118 | 17/102 | 0.0013 | 2.94 (0.001) | 2.22 (0.041) | 0.006 |

* Primary: risk difference 7.5 points, Newcombe 95% [-2.8, 17.3]. **No
  association is established.** Loops only: 20/95 vs 8/55 (p = 0.39); loop-free:
  5/23 vs 6/47 (p = 0.49). RQ2 differs strongly by category: 75/122 = 61.5% in
  loops, 18/59 = 30.5% loop-free.
* All six point estimates are positive within category; only M survives Holm.
  M was not pre-declared, and adding the ground-truth label as a stratum weakens
  every estimate. Excluding timing slips leaves D unchanged in substance
  (RQ2 82/181 = 45.3%, p = 0.16).
* Including all 250 programs flips the crude sign for D (28/121 vs 41/129), a
  category-mix (Simpson) effect.
* **Cannot be concluded:** that a model gave a right answer *through* a wrong
  step; that wrong steps cause wrong answers; anything about faithfulness of
  reasoning. At best this says whether programs where one generation produced a
  false claim are also programs where another generation misjudged.

### Same-call signal (exploratory only)

In 94 programs the claim call restated the assert on the assert's own line. If
that is read as "the assert holds" (an assumption; these programs are
self-selected), the endorsement is right in 67 and wrong in 27, and 26/67 =
38.8% [28.0, 50.8] of the right ones have another refuted step. Wrong given a
refuted other step 12/38, otherwise 15/56 (p = 0.65). The restated claim's own
status mirrors the label by construction and is excluded from the predictor.

### Where false steps sit

| Location | refuted / all | refuted / decided | refuted or falsified / all |
|---|---|---|---|
| straight line | 61/286 = 21.3% | 28.6% | 21.3% |
| inside branch | 30/104 = 28.8% | 41.1% | 28.8% |
| loop header | 53/250 = 21.2% | 30.3% | 30.0% |
| loop body | 15/103 = 14.6% | 23.8% | 26.2% |
| after a loop | 57/136 = 41.9% | 42.5% | 41.9% |

Location is confounded with category and with UNKNOWN (all in loops), and the
loop rows depend on the soundness defect above. See `rq3_location.csv` for the
per-category split. Per program: 139 of 250 have a refuted step (111 none, 81
one, 41 two, 17 three or more). Shuffling within category predicts 146.8
(one-sided p = 0.035 for concentration); no single category is significant.

## CPython replay of counterexamples

* **135/135** final COUNTEREXAMPLE steps reproduce at the exact anchor node.
* The pipeline's own replay, rerun on the same inputs, confirms 131. The other 4
  (`x2 >= 0`, `x3 >= 0` in loops/p0055 and p0122) are false at loop entry, but
  the program never terminates and that replay waits for termination.
* This rate is selected: the pipeline already demotes unconfirmed models when
  coverage is incomplete. One such demoted model (loops/p0085, `i <= LARGE_INT +
  1`) also fails to reproduce here. By hand: it is a havoc loop state with
  `i > LARGE_INT`, unreachable because the assert inside the loop fails first.
  An auditor artefact, correctly demoted.
* The 81 repaired steps' original counterexamples were not logged and are not
  independently replayable.

## Feedback loop, observational only

212 steps were sent to feedback; 81 (38.2%) became VERIFIED, 73 hit the
iteration limit, 29 returned "verified" but failed the soundness gate, 25
rejected the counterexample, 4 errored. Of the 81 refined claims: 7 are
tautologies, 10 are falsified by execution (17 are one or the other), 53 contain
`or`. Many look like weakening rather than repair; `per_round_refined_claims.csv`
has an empty column for a human label. This is not an on/off comparison.

## UNSUPPORTED audit aid (n = 92)

| Anchor-gate rule (re-run) | claims | AI preliminary view |
|---|---|---|
| uses a name that this very line assigns | 78 | correct under pre-state rules; all 78 hold right after the line |
| uses a name never defined | 4 | correct |
| outside the expression subset (`in`, nonlinear `*`) | 4 | correct |
| no statement on the cited line | 6 | unclear |

`unsupported_audit_sample.csv` holds a seeded sample of 50. `human_label` and
`human_note` are empty and are preserved if the script is rerun. Columns starting
`AI_` are **AI preliminary judgements, not a human audit**. A claim such as
`x == _initial_x` on the line `x = _initial_x` is rejected correctly under the
declared pre-state semantics even though it is true afterwards.

## RQ4 (prepared, not run)

`tools/run_rq4_ablation.py` with `tools/rq4_ablation_config.json`: arms LLM off,
LLM without feedback, LLM with feedback, sharing replayed replies; logs every
call, round-one claims and a same-call `final_verdict`. Dry run by default;
`--execute` is needed to call a model. Only tested with a fake LLM. Asking for a
final verdict changes the prompt, so it is a new run, not a replica. It uses the
current pipeline and therefore inherits the loop soundness defect.

## Other caveats

* One model, one run, at most 4 prompted claims per program; steps are not a
  full chain of thought, and steps within a program are not independent.
* `provenance.json` records that the logged run used a base commit plus a local
  patch; current `src/` may differ from the code that produced the log.
* Pre-state timing penalises line-placement errors the same as wrong values.
* Several specifications were examined; only the primary one was pre-declared.
* Z3 integer division differs from Python's for negative divisors. No violation
  found here was attributed to it, but it remains a gap.
* The 15 UNREACHABLE steps were never reached by the search (consistent with,
  not proof of, unreachability).
