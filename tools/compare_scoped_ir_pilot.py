"""Compare same fixed72 excerpts against the preceding typed IR experiment."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from score_narrative_baselines import metrics


def compare(cohort, reference, previous, new):
    if previous.get("errors") or new.get("errors"):
        raise ValueError("Incomplete experiment")
    if set(cohort["programs"]) != set(previous["programs"]) or set(
        cohort["programs"]
    ) != set(new["programs"]):
        raise ValueError("Programs differ")
    rows = []
    for p, b in cohort["programs"].items():
        for result in (previous, new):
            got = result["programs"][p]
            if (
                got["narrative"] != b["narrative"]
                or got["narrative_sha256"] != b["narrative_sha256"]
                or set(got["rows"]) != set(b["segments"])
            ):
                raise ValueError("Frozen CoT/IDs changed")
        for i, s in b["segments"].items():
            old = previous["programs"][p]["rows"][i]
            cur = new["programs"][p]["rows"][i]
            ref = reference["programs"][p]["segments"][i]
            if (
                old["sentence"] != s["quote"]
                or cur["sentence"] != s["quote"]
                or ref["quote"] != s["quote"]
            ):
                raise ValueError("Quote changed")
            stage = None
            if cur["label"] == "UNKNOWN":
                stage = (
                    "upstream_api_or_serialization"
                    if str(cur.get("unsupported_reason", "")).startswith(
                        "UPSTREAM_ERROR:"
                    )
                    or (cur.get("audit") or {}).get("upstream_error")
                    else "compiler_or_scope"
                    if cur.get("unsupported_reason")
                    else "fidelity_audit"
                    if not cur["audit_pass"]
                    else "verifier"
                )
            rows.append(
                {
                    "program": p,
                    "id": i,
                    "quote": s["quote"],
                    "reference": ref["label"],
                    "previous": old["label"],
                    "scoped_ir": cur["label"],
                    "unknown_stage": stage,
                    "unsupported_reason": cur.get("unsupported_reason"),
                    "ir": cur.get("ir"),
                    "audit": cur.get("audit"),
                    "verification": cur.get("verification"),
                }
            )
    truth = [r["reference"] for r in rows]
    old = metrics(truth, [r["previous"] for r in rows])
    cur = metrics(truth, [r["scoped_ir"] for r in rows])
    return {
        "programs": len(cohort["programs"]),
        "excerpts": len(rows),
        "unknown_policy": "UNKNOWN -> FALSE",
        "previous_typed_ir": old,
        "scoped_ir": cur,
        "unknown_reduction": old["unknown_mapped_to_false"]
        - cur["unknown_mapped_to_false"],
        "unknown_stages": dict(
            Counter(r["unknown_stage"] for r in rows if r["unknown_stage"])
        ),
        "recovered": [
            r
            for r in rows
            if r["previous"] == "UNKNOWN" and r["scoped_ir"] != "UNKNOWN"
        ],
        "regressions": [
            r
            for r in rows
            if r["previous"] != "UNKNOWN" and r["scoped_ir"] == "UNKNOWN"
        ],
        "reference_disagreements": [
            r
            for r in rows
            if r["scoped_ir"] != "UNKNOWN" and r["scoped_ir"] != r["reference"]
        ],
        "rows": rows,
        "caveat": "Reference disagreement does not by itself identify a translation error. Inspect full quote, bundle, source and obligations. Same72 excerpts; extended semantic kinds, scoped compilation, prompts and repair all changed together.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--previous",
        type=Path,
        default=Path(
            "benchmarks/typed_ir_cot_pilot_15_20261205/checkpoints/results.json"
        ),
    )
    args = parser.parse_args()
    base = Path("benchmarks/narrative_cot_baselines_20261205")
    paths = {
        "cohort": base / "cohort.json",
        "reference": base / "reference.json",
        "previous": args.previous,
        "new": args.result,
    }
    loaded = {k: json.loads(p.read_text()) for k, p in paths.items()}
    digest = hashlib.sha256(paths["cohort"].read_bytes()).hexdigest()
    assert all(
        loaded[k]["cohort_sha256"] == digest for k in ("reference", "previous", "new")
    )
    out = compare(**loaded)
    out["file_sha256"] = {
        k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in paths.items()
    }
    args.output.write_text(json.dumps(out, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: v
                for k, v in out.items()
                if k
                in (
                    "previous_typed_ir",
                    "scoped_ir",
                    "unknown_reduction",
                    "unknown_stages",
                )
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
