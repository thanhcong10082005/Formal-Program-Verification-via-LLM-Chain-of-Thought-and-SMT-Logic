"""Build versioned demo assets offline without changing benchmark predictions."""

import ast
import json
from datetime import datetime, timezone

from demo_case_metadata import CASES
import verification_catalog as catalog


def main():
    predictions = catalog.prediction_data()
    cases = []
    for case_id, program_id, featured, claim_id, vi, en, desc_vi, desc_en, focus, translations in CASES:
        source_path = catalog.ROOT / "dataset_250" / program_id
        source = source_path.read_text(encoding="utf-8")
        program = predictions["programs"][program_id]
        claims = {key: {"en": row["sentence"], "vi": translations[int(key) - 1], "line": row.get("line")}
                  for key, row in program["rows"].items()}
        cases.append({"case_id": case_id, "program_id": program_id, "featured": featured,
                      "featured_claim_id": claim_id, "title_vi": vi, "title_en": en,
                      "description_vi": desc_vi, "description_en": desc_en, "focus_variables": focus,
                      "source_sha256": catalog.digest(source.encode()), "input_sha256": catalog.digest(catalog.frozen_input(program)),
                      "claims": claims, "domain": [-12, 12], "line_count": len(source.splitlines()),
                      "parameter_count": len(ast.parse(source).body[0].args.args)})
    manifest = {"schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
                "predictions_sha256": catalog.digest(predictions), "cases": cases}
    catalog.MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    catalog.manifest.cache_clear()
    results = {}
    for case in cases:
        print("Building", case["program_id"], flush=True)
        results[case["case_id"]] = catalog.verify_saved(case["case_id"], building=True)
    catalog.PROFILES.parent.mkdir(exist_ok=True)
    catalog.PROFILES.write_text(json.dumps({"manifest_sha256": catalog.digest(manifest), "results": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Built", len(results), "offline profiles; no LLM calls.")


if __name__ == "__main__":
    main()
