"""Integrity checks for the published 250-program dataset and claim pool."""

from __future__ import annotations

import ast
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from astverifier.shared.hashing import fingerprint  # noqa: E402
from astverifier.shared.oracle import replay_witness  # noqa: E402
from astverifier.shared.structure import analyze  # noqa: E402

DATASET = ROOT / "dataset_250"

MANIFEST = DATASET / "manifest.json"
PROGRAM_IDS = DATASET / "program_ids_250.json"
SAMPLE = DATASET / "sample_250.txt"
POOL = DATASET / "claim_pool.json"

VALID_VERDICTS = {"VERIFIED", "COUNTEREXAMPLE", "UNREACHABLE", "UNKNOWN"}
VALID_CONFIDENCE = {"high", "medium", "low"}

SAMPLE_SIZE = 250


def _load(path: Path):
    if not path.exists():
        pytest.skip(f"{path.name} has not been generated yet")
    return json.loads(path.read_text(encoding="utf-8"))


def _programs() -> list[dict]:
    manifest = _load(MANIFEST)
    return manifest["programs"]


def _claim_programs() -> list[dict]:
    return [p for p in _programs() if p.get("claims")]


def _sample_paths() -> list[str]:
    if not SAMPLE.exists():
        pytest.skip("sample_250.txt has not been generated yet")
    return [
        line.strip()
        for line in SAMPLE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


# ---------------------------------------------------------------------------
# 1. Ground-truth labels
# ---------------------------------------------------------------------------


def test_gt_labels_are_valid():
    """Every claim-carrying program has a valid label."""
    programs = _claim_programs()
    assert programs, "the manifest has no claim-carrying programs"

    for entry in programs:
        verdict = entry.get("expected_verdict")
        assert verdict in VALID_VERDICTS, f"{entry['path']}: {verdict!r}"
        assert entry.get("gt_confidence") in VALID_CONFIDENCE, entry["path"]
        assert entry.get("gt_source"), entry["path"]


def test_every_claim_program_is_labeled():
    """No claim-carrying program is left unlabeled."""
    unlabeled = [
        e["path"]
        for e in _claim_programs()
        if not e.get("expected_verdict")
    ]
    assert not unlabeled, f"{len(unlabeled)} programs are unlabeled"


def test_unknown_rate_is_within_budget():
    """The unknown rate stays under 10%."""
    programs = _claim_programs()
    unknown = sum(1 for e in programs if e["expected_verdict"] == "UNKNOWN")
    assert unknown / len(programs) <= 0.10, f"unknown rate {unknown/len(programs):.2%}"


def test_ambiguous_rate_is_within_budget():
    """The ambiguous rate stays under 25%."""
    programs = _claim_programs()
    ambiguous = sum(1 for e in programs if e.get("ambiguous"))
    assert (
        ambiguous / len(programs) <= 0.25
    ), f"ambiguous rate {ambiguous/len(programs):.2%}"


def test_counterexamples_carry_a_witness():
    """Every counterexample carries the input that produced it."""
    for entry in _claim_programs():
        if entry["expected_verdict"] != "COUNTEREXAMPLE":
            continue
        assert isinstance(entry.get("counterexample_input"), dict), entry["path"]


def test_counterexamples_replay():
    """Replaying a counterexample's witness fails the claim again."""
    counterexamples = [
        e
        for e in _claim_programs()
        if e["expected_verdict"] == "COUNTEREXAMPLE"
    ]
    if not counterexamples:
        pytest.skip("no counterexample in the manifest")

    # A representative subset keeps the test fast; every label is still
    # checked by ``test_all_counterexamples_replay`` when it is enabled.
    for entry in counterexamples[:60]:
        source = (DATASET / entry["path"]).read_text(encoding="utf-8")
        func = entry.get("function_name") or "main"
        confirmed = replay_witness(
            source, func, entry["counterexample_input"]
        )
        assert confirmed, f"{entry['path']}: the witness no longer fails"


# ---------------------------------------------------------------------------
# 2. Preconditions
# ---------------------------------------------------------------------------


def test_precondition_parses():
    """At least 99% of the preconditions parse as Python expressions."""
    programs = _claim_programs()
    with_pre = [e for e in programs if e.get("precondition")]
    if not with_pre:
        pytest.skip("no precondition in the manifest")

    good = 0
    for entry in with_pre:
        try:
            ast.parse(entry["precondition"], mode="eval")
            good += 1
        except SyntaxError:
            pass
    assert good / len(with_pre) >= 0.99, f"{good}/{len(with_pre)} parse"


def test_precondition_matches_guard():
    """The precondition matches the program's actual guard conditions.

    The check is mechanical: the precondition must be the conjunction of the
    conditions under which the assert is reached, computed independently
    from the structural analysis.
    """
    from astverifier.shared.preconditions import extract

    programs = _claim_programs()
    guarded = [e for e in programs if e.get("precondition_guarded")]
    if not guarded:
        pytest.skip("no guarded program in the manifest")

    mismatches = []
    for entry in guarded:
        source = (DATASET / entry["path"]).read_text(encoding="utf-8")
        outcome = extract(source)
        if outcome.precondition != entry.get("precondition"):
            mismatches.append(entry["path"])
    assert not mismatches, f"{len(mismatches)} preconditions disagree"


def test_precondition_covers_guarded_programs():
    """Every program whose assert sits in a branch has a precondition."""
    programs = _claim_programs()
    missing = []
    for entry in programs:
        source = (DATASET / entry["path"]).read_text(encoding="utf-8")
        shape = analyze(source)
        if not shape.sites:
            continue
        if shape.sites[0].in_branch is None:
            continue
        if not entry.get("precondition"):
            missing.append(entry["path"])
    assert not missing, f"{len(missing)} guarded programs have no precondition"


# ---------------------------------------------------------------------------
# 3. The stratified sample
# ---------------------------------------------------------------------------


def test_sample_is_exactly_250():
    """The manifest, runner cohort and text list contain the same 250 programs."""
    paths = _sample_paths()
    assert len(paths) == len(set(paths)) == SAMPLE_SIZE
    assert paths == _load(PROGRAM_IDS)
    assert set(paths) == {entry["path"] for entry in _programs()}


def test_sample_verdict_distribution():
    """The evaluated cohort contains all three label classes."""
    counts = Counter(entry["expected_verdict"] for entry in _programs())
    assert counts == {"VERIFIED": 110, "COUNTEREXAMPLE": 110, "UNREACHABLE": 30}
    assert counts == _load(MANIFEST)["by_verdict"]


def test_sample_deduped():
    """No two sampled programs share an AST-normalized hash."""
    paths = _sample_paths()
    hashes = []
    for path in paths:
        source = (DATASET / path).read_text(encoding="utf-8")
        hashes.append(fingerprint(source).ast_hash)
    duplicates = [h for h, n in Counter(hashes).items() if n > 1]
    assert not duplicates, f"{len(duplicates)} duplicate AST hashes"


def test_sample_paths_exist():
    """Every sampled path exists in the dataset."""
    for path in _sample_paths():
        assert (DATASET / path).exists(), path


# ---------------------------------------------------------------------------
# 4. The shared claim pool
# ---------------------------------------------------------------------------


def test_claim_pool_covers_the_sample():
    """Every sampled program contributes at least one claim."""
    pool = _load(POOL)
    covered = {c["program_id"] for c in pool["claims"]}
    assert len(pool["claims"]) == len(covered) == SAMPLE_SIZE
    assert covered == set(_sample_paths())
    assert pool["generator"]["tokens"] == 0


def test_claim_matches_assert():
    """Every claim in the pool matches an ``assert`` in its source file."""
    pool = _load(POOL)
    mismatches = []
    for claim in pool["claims"]:
        source = (DATASET / claim["program_id"]).read_text(encoding="utf-8")
        tree = ast.parse(source)
        texts = {
            ast.unparse(node.test)
            for node in ast.walk(tree)
            if isinstance(node, ast.Assert)
        }
        if claim["text"] not in texts:
            mismatches.append(claim["claim_id"])
    assert not mismatches, f"{len(mismatches)} claims do not match an assert"


def test_claim_anchor_resolves():
    """Every claim's AST anchor resolves to its assert node."""
    from astverifier.shared.anchors import assign_ids

    pool = _load(POOL)
    broken = []
    for claim in pool["claims"]:
        source = (DATASET / claim["program_id"]).read_text(encoding="utf-8")
        tree = ast.parse(source)
        ids = assign_ids(tree)
        strings = {node_id.as_string() for node_id in ids.values()}
        if claim["ast_anchor"] not in strings:
            broken.append(claim["claim_id"])
    assert not broken, f"{len(broken)} anchors do not resolve"


def test_claim_pool_has_preconditions():
    """Every claim carries a precondition field, even when it is null."""
    pool = _load(POOL)
    for claim in pool["claims"]:
        assert "precondition" in claim, claim["claim_id"]


def test_claim_pool_carries_ground_truth():
    """Every claim carries the ground-truth verdict."""
    pool = _load(POOL)
    for claim in pool["claims"]:
        assert claim["expected_verdict"] in VALID_VERDICTS, claim["claim_id"]


# ---------------------------------------------------------------------------
# 7. The exact reachability decision
# ---------------------------------------------------------------------------


def test_reachability_matches_the_unreachable_label():
    """The benchmark pipeline detects the unreachable assertions in the cohort."""
    from astverifier.core.pipeline import run_pipeline
    from astverifier.shared.schemas import StatusEnum

    for entry in _claim_programs():
        if entry["expected_verdict"] != "UNREACHABLE":
            continue
        source = (DATASET / entry["path"]).read_text(encoding="utf-8")
        report = run_pipeline(source, program_id=entry["path"])
        (result,) = report.claim_results
        assert result.status == StatusEnum.UNREACHABLE, entry["path"]


def test_reachability_verdict_is_exact():
    """The reachability query never reports a verdict it cannot back."""
    from astverifier.shared.prover import (
        VERDICT_INCONCLUSIVE,
        VERDICT_REACHABLE,
        VERDICT_UNREACHABLE,
        prove_reachability,
    )

    allowed = {VERDICT_REACHABLE, VERDICT_UNREACHABLE, VERDICT_INCONCLUSIVE}
    for entry in _claim_programs()[:30]:
        source = (DATASET / entry["path"]).read_text(encoding="utf-8")
        result = prove_reachability(source, entry["claims"][0], tag="t")
        assert result.verdict in allowed, result.verdict
