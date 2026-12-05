"""The descriptive clone audit must preserve program operators and constants."""

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from benchmark250_clone_audit import AlphaNames


def canonical(source):
    return ast.dump(AlphaNames().visit(ast.parse(source)), include_attributes=False)


def test_alpha_audit_ignores_renaming_but_preserves_behavior():
    a = "def main(x: int):\n y = x + 1\n assert y > x"
    b = "def main(first):\n second = first + 1\n assert second > first"
    assert canonical(a) == canonical(b)
    assert canonical(a) != canonical(b.replace("+ 1", "+ 2"))
    assert canonical(a) != canonical(b.replace("> first", "< first"))
