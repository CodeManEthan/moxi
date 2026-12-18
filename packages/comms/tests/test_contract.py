"""The module contract checks over this package.

It runs with the package's suite, so `moxi-dev check` and CI hold every change to it.
"""

import ast
from pathlib import Path

from moxi_dev.contract import check

ROOT = Path(__file__).resolve().parents[1]
OLD_OPENCODE_MODULE = "moxi_comms.adapters.opencode"


def _imports_old_opencode(node: ast.AST) -> bool:
    if isinstance(node, ast.Import):
        return any(
            name.name == OLD_OPENCODE_MODULE
            or name.name.startswith(f"{OLD_OPENCODE_MODULE}.")
            for name in node.names
        )
    if not isinstance(node, ast.ImportFrom):
        return False
    if node.module == "moxi_comms.adapters":
        return any(name.name == "opencode" for name in node.names)
    return node.module == OLD_OPENCODE_MODULE or (node.module or "").startswith(
        f"{OLD_OPENCODE_MODULE}."
    )


def test_the_repo_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_nothing_imports_the_retired_opencode_adapter():
    imports = []
    for source_dir in (ROOT / "scripts", ROOT / "src", ROOT / "tests"):
        for path in sorted(source_dir.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            imports.extend(
                f"{path.relative_to(ROOT)}:{node.lineno}"
                for node in ast.walk(tree)
                if _imports_old_opencode(node)
            )
    assert imports == []
