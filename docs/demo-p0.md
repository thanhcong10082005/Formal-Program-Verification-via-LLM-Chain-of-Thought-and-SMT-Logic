# P0 demo workbench

The default catalogue has three featured cases: p0102, p0037, p0012. Six reserve/basic cases remain under Details. The interface uses three presentation stages, with at most five task controls while Details is closed; home, stage navigation and header language selection are separate navigation controls. Vietnamese wording and the unchanged original English claims are displayed together. The compact VI/EN selector in the header syncs with Details and remembers the preference in localStorage when available; professional verdicts retain both a human label and their English code.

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

Server events and the presenter's stage/frame remain independent. Receiving a final result does not advance the presentation. The single contextual player moves through before-line trace frames and stops before the final conclusion. Changing case or selecting another catalogue claim clears old evidence and timers. Late responses do not overwrite a newer selection. Pausing animation does not cancel server work.

Selecting another claim in a live, assertion or saved-profile run retains the same result, event history, run ID and source mode, resetting only the presentation position and timers. The selector and Next claim use that run's own claim IDs. In verify_saved mode, selecting another catalogued claim starts an empty context requiring fresh verification. Explicitly selecting a catalogue case or opening a saved profile synchronizes the advanced-mode selector.

Details contains independent Configuration, Technical evidence and Event log disclosures. The log initially shows stage summaries, with individual events inside a separate closed disclosure. All content uses the page's vertical scroll. Technical variable names retain their original spelling in code font; durations are rounded only for display, while Raw JSON preserves exact values. A completed trace event reconciles the matching claim/attempt operation in the presentation model without modifying historical events.

The refined catalogue shows only a short title and description per case; technical controls are hidden until an example is chosen. The workspace retains file name and code line numbers; claim IDs and run IDs are in Details, with only a positional claim counter in the main view. A single-claim run offers Change example instead of Next claim. Entering a new claim or stage defaults Details to Configuration at the first stage and Technical evidence at later stages; manual disclosure choices persist across ordinary renders. The log uses neutral stage nouns and singular/plural English counts. Playback stops on an actual violating frame without advancing to Conclusion. Motion honors prefers-reduced-motion; content grows naturally rather than being clipped into vertically scrolling subpanels.

The catalogue content is vertically centered below the 64px header with natural overflow on short viewports. Claim wording follows the chosen interface language in actual DOM reading order and emphasis: Vietnamese first in VI, English first in EN. An unreviewed live translation notice stays secondary to the original English even in VI. Both original texts and lang attributes remain intact. The bounded integer-input scope is a compact chip beside the source immediately below the wording, rather than in the action footer.

Only confirmed COUNTEREXAMPLE traces are played. VERIFIED, UNREACHABLE and UNKNOWN do not receive invented traces. Arithmetic facts are computed by a small display-only AST evaluator from the actual backend locals; no client-side `eval` or fixed witness numbers are used. Generated live English claims without a reviewed matching translation show an explicit Vietnamese notice rather than an invented translation. All 27 prepared claims have Vietnamese wording.

The displayed UNKNOWN label includes internal UNDECIDED outcomes; the original status and reasons remain available in Details. Saved single-judge alignment, fresh verification, fresh LLM generation and saved-profile viewing remain distinct. Benchmark 2/3 figures are not attached to these demo runs.

## Validation and release

Run `python -m pytest -q` and the Node/jsdom tests described in `tests/web/README.md`. Test catalogue allowlists, stale assets, no-LLM rechecking, real witness replay, before-line arithmetic, bilingual labels, five-control states, premature verdict disclosure, late responses, failures and saved fallback.

Release to a feature-branch Preview only. Visually exercise it using computer-use at emulated CSS viewports 1366×768 and 1920×1080, including trace playback and VERIFIED without a trace. Production promotion requires the user's later instruction.
