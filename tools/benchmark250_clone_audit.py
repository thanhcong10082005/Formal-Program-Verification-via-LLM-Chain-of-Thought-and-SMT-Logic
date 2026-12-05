"""Descriptive alpha-renaming clone audit, independent of predictions and labels."""

import ast
from collections import defaultdict

from benchmark_narrative_250 import DEFAULT_OUT, ROOT, load, sha
from run_narrative_baseline_a import save


class AlphaNames(ast.NodeTransformer):
    def __init__(self):
        self.names = {}

    def name(self, text):
        if text not in self.names:
            self.names[text] = f"v{len(self.names)}"
        return self.names[text]

    def visit_arg(self, node):
        node.arg = self.name(node.arg)
        node.annotation = None
        return node

    def visit_Name(self, node):  # noqa: N802
        node.id = self.name(node.id)
        return node

    def visit_FunctionDef(self, node):  # noqa: N802
        node.name = "main"
        node.returns = None
        return self.generic_visit(node)


def audit(out=DEFAULT_OUT):
    manifest = load(out / "manifest.json")
    families = defaultdict(list)
    for p in manifest:
        tree = AlphaNames().visit(ast.parse((ROOT / "dataset_250" / p).read_text()))
        canonical = ast.dump(tree, include_attributes=False)
        families[sha(canonical.encode())].append(p)
    overlap = []
    groups = []
    for digest, programs in families.items():
        dev = [p for p in programs if manifest[p]["split"] == "development15"]
        evaluation = [p for p in programs if manifest[p]["split"] == "evaluation235"]
        if dev:
            overlap.extend(evaluation)
        groups.append(
            {
                "canonical_ast_sha256": digest,
                "programs": programs,
                "development": dev,
                "evaluation": evaluation,
            }
        )
    save(
        out / "clone_audit.json",
        {
            "method": "Exact Python AST shape modulo alpha-renaming, function annotations and source locations. Constants/operators/control flow preserved. Descriptive syntactic clones, not full semantic equivalence. Computed before final metrics; no label or prediction used.",
            "programs": len(manifest),
            "families": len(families),
            "evaluation_programs_in_development_clone_families": sorted(overlap),
            "groups": groups,
        },
    )
    print(
        "Alpha-normalized families:",
        len(families),
        "evaluation clones of dev:",
        len(overlap),
    )


if __name__ == "__main__":
    audit()
