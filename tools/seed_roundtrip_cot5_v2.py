"""Preserve answered draws while correcting the initial adapter's schema handling.

Comparators are unchanged; reuse their exact final outputs. Roundtrip reuses each
successful original T1 response, then applies the version2 bounded syntax repair.
No successful T1 is regenerated and no original CoT/reference is changed.
"""

import json
import shutil

from benchmark_narrative_250 import ROOT, load, sha
from run_narrative_baseline_a import save
from run_roundtrip_cot5 import OUT, frozen


def seed():
    original = ROOT / "benchmarks/roundtrip_cot5_20261206"
    _, programs, digest = frozen(OUT)
    records = []
    for program in programs:
        stem = program.replace("/", "_") + ".json"
        for method in ("proposed_scoped_ir", "baseline_a"):
            src = original / "methods" / method / "results" / stem
            if not src.exists():
                raise ValueError("Original comparator run not complete")
            row = load(src)
            if row["narrative_sha256"] != programs[program]["narrative_sha256"]:
                raise ValueError("CoT changed")
            target = OUT / "methods" / method / "results" / stem
            row["source_result"] = {
                "path": str(src.relative_to(ROOT)),
                "sha256": sha(src.read_bytes()),
                "config_sha256": row["config_sha256"],
            }
            row["config_sha256"] = digest
            if target.exists() and load(target) != row:
                raise ValueError("Comparator already differs")
            save(target, row)
            for folder in ("checkpoints", "requests"):
                p = original / "methods" / method / folder / stem
                if p.exists():
                    dest = OUT / "methods" / method / folder / stem
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(p, dest)
            records.append(
                {
                    "method": method,
                    "program": program,
                    "reused": "exact completed comparator output",
                }
            )
        src = (
            original
            / "methods/roundtrip/checkpoints"
            / program.replace("/", "_")
            / "T1_0.json"
        )
        if src.exists():
            old = load(src)
            if old.get("raw") and not old.get("error"):
                dest = (
                    OUT
                    / "methods/roundtrip/checkpoints"
                    / program.replace("/", "_")
                    / "T1_0.json"
                )
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
                records.append(
                    {
                        "method": "roundtrip",
                        "program": program,
                        "reused": "original successful T1 response; no resampling",
                        "source_sha256": sha(src.read_bytes()),
                    }
                )
    save(
        OUT / "seed_provenance.json",
        {
            "reason": "Implementation bug: absent coverage_complete was incorrectly treated as declared unsupported, suppressing syntax repair. Version2 distinguishes malformed response from honest abstention. Syntax repair budget3; all raw responses retained. No verdict-based prompt/CoT/label changes.",
            "rows": records,
        },
    )
    print(json.dumps(records, indent=2))


if __name__ == "__main__":
    seed()
