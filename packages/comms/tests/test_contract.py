"""The module contract checks over this package.

It runs with the package's suite, so `moxi-dev check` and CI hold every change to it.
"""

import ast
from pathlib import Path

from moxi_dev.contract import check

ROOT = Path(__file__).resolve().parents[1]
RETIRED_OPENCODE_MODULES = (
    "moxi_comms.adapters.opencode",
    "moxi_comms.adapters.opencode_server",
    "moxi_comms.adapters.opencode_window",
    "moxi_comms.adapters.window",
)


def _package_of(path: Path) -> str:
    parts = []
    package_dir = path.parent
    while (package_dir / "__init__.py").is_file():
        parts.append(package_dir.name)
        package_dir = package_dir.parent
    return ".".join(reversed(parts))


def _resolved_module(node: ast.ImportFrom, package: str) -> str | None:
    if node.level == 0:
        return node.module
    if not package:
        return node.module
    anchor = package.split(".")
    if node.level > 1:
        anchor = anchor[: -(node.level - 1)]
        if not anchor:
            return node.module
    if node.module:
        return ".".join([*anchor, *node.module.split(".")])
    return ".".join(anchor)


def _imports_retired_opencode(node: ast.AST, package: str = "") -> bool:
    if isinstance(node, ast.Import):
        modules = [name.name for name in node.names]
    elif isinstance(node, ast.ImportFrom):
        module = _resolved_module(node, package)
        modules = ([module] if module else []) + [
            f"{module}.{name.name}" for name in node.names if module
        ]
    else:
        return False
    return any(
        module == retired or module.startswith(f"{retired}.")
        for module in modules
        for retired in RETIRED_OPENCODE_MODULES
    )


def test_the_repo_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_nothing_imports_the_retired_opencode_modules():
    imports = []
    for source_dir in (ROOT / "scripts", ROOT / "src", ROOT / "tests"):
        for path in sorted(source_dir.rglob("*.py")):
            package = _package_of(path)
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            imports.extend(
                f"{path.relative_to(ROOT)}:{node.lineno}"
                for node in ast.walk(tree)
                if _imports_retired_opencode(node, package)
            )
    assert imports == []
