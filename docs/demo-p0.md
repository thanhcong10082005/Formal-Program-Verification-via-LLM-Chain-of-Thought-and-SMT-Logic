# P0 demo workbench

The default catalogue has three featured cases: p0102, p0037, p0012. Six reserve/basic cases remain under Details. The interface uses three presentation stages, with at most five visible controls while Details is closed. Vietnamese wording and the unchanged original English claims are displayed together. The interface language selector is in Details; professional verdicts retain both a human label and their English code.

## Data and execution

- `tools/demo_case_metadata.py`: reviewed Vietnamese wording, titles, featured claim and focus variables. Review wording again if a source sentence changes; never repair a benchmark sentence in this file.
- `tools/verification_web/demo-cases.json`: generated catalogue. Source digests use UTF-8 text with normalized line endings so a Windows checkout and Vercel have the same digest. Prediction/input digests use canonical JSON.
- `tools/demo_data/profiles.json`: separately generated saved verification profiles, including actual verifier events and CPython traces. It is not a new LLM run or the benchmark's original solver-query history.
- `POST /api/analyze` with `mode=verify_saved`, `case_id`, optional `claim_id`: reads trusted frozen LLM/alignment inputs and runs the current verifier and replay. Source/expressions supplied by a client are rejected in this mode. Computed verdicts, witnesses and predicates from the old run are not passed to scoring.
- `live` and `asserts` retain their existing meanings and support approved source snapshots from the same catalogue.

Rebuild assets offline from the repository root:

```powershell
$env:PYTHONPATH = 'src;tools'
python tools/build_demo_profiles.py
```

The builder reads the original predictions and dataset; it never modifies them or calls an LLM. The generated saved profiles include source/input hashes and timestamps. API catalogue loading only reads/validates files; it never spawns replay subprocesses. If a source, profile or benchmark input no longer matches, rebuild/review the assets before deployment.

## Presentation contracts

Server events and the presenter's stage/frame remain independent. Receiving a final result does not advance the presentation. The single contextual player moves through before-line trace frames and stops before the final conclusion. Changing case/claim clears old evidence and timers. Late responses do not overwrite a newer selection. Pausing animation does not cancel server work.

Only confirmed COUNTEREXAMPLE traces are played. VERIFIED, UNREACHABLE and UNKNOWN do not receive invented traces. Arithmetic facts are computed by a small display-only AST evaluator from the actual backend locals; no client-side `eval` or fixed witness numbers are used. Generated live English claims without a reviewed matching translation show an explicit Vietnamese notice rather than an invented translation. All 27 prepared claims have Vietnamese wording.

The displayed UNKNOWN label includes internal UNDECIDED outcomes; the original status and reasons remain available in Details. Saved single-judge alignment, fresh verification, fresh LLM generation and saved-profile viewing remain distinct. Benchmark 2/3 figures are not attached to these demo runs.

## Validation and release

Run `python -m pytest -q` and the Node/jsdom tests described in `tests/web/README.md`. Test catalogue allowlists, stale assets, no-LLM rechecking, real witness replay, before-line arithmetic, bilingual labels, five-control states, premature verdict disclosure, late responses, failures and saved fallback.

Release to a feature-branch Preview only. Visually exercise it using computer-use at emulated CSS viewports 1366×768 and 1920×1080, including trace playback and VERIFIED without a trace. Production promotion requires the user's later instruction.
