# Claim benchmark250 — paused during preparation

Paused at the user's explicit request on2026-12-06. No claim-level method predictions have been run. Do not launch API work until the user resumes.

Snapshot:115 programs have extraction files;111 have a coverage review or the unchanged pilot extraction. There are1428 raw candidate quotes,1383 after the current nonfactual/duplicate exclusions, and1277 assigned claim references (1229 TRUE,48 FALSE). Counts are provisional; extraction, eligibility review and annotation are incomplete. No claim-level accuracy/F1/UNKNOWN count exists yet.

All250 original CoTs remain unchanged in the original corpus. The15 development programs reuse the exact72 pilot quotes and reference labels. For235 other programs, extraction and coverage auditing operate on raw original text without method verdicts. Both evaluated methods will receive the same individual quote and the full original CoT as context. Normalized extractor paraphrases are not evaluated. Unsupported factual claims remain in scope; only nonfactual discourse and duplicate coverage fragments are excluded with reasons.

References are AI-reviewed, not human gold. Verbatim subclaims of previously reviewed TRUE CoTs inherit their supporting evidence. A FALSE whole-CoT label is never propagated to every subclaim: exact previously identified false assertions retain their counterexamples, and other claims are inspected individually. Ambiguous wording is flagged before method verdicts for sensitivity analysis. Reference review is not yet complete or locked.

Raw extraction/coverage responses, source spans, manual quotation bindings and manual coverage reviews are retained. Successful extractions are reused. API/serialization failures remain in status/checkpoints and are resolved without changing source CoTs. The original whole-CoT benchmark is retained separately; its partial metrics are explicitly deprecated in `pause_metrics_snapshot.json`.

Next steps after an explicit resume: continue extraction from cache; finish eligibility and per-claim annotation; finalize the claim cohort; lock and commit references before either method; then run the paired experiment and scoring. The new runner processes exactly one quote per IR bundle, retains deterministic translation/checker failures as UNKNOWN, and maps UNKNOWN to FALSE only for classification metrics. A shared API stage lock prevents duplicate runs.

TokenLab ceiling30 requests/minute includes internal HTTP retries. Current conservative pacing18/minute addresses prior endpoint limits. Evaluated methods are configured for8 HTTP workers and serialized native Z3 operations. No evaluated-method requests have been made.

Implementation and checkpoints are saved for resume. The serialization recovery added most recently still needs its focused regression test before reference locking and the method run.
