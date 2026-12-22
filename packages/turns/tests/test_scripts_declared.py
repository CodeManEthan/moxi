"""Every console script Moxi's code runs by name is one a package declares.

Comms and the launcher exec turns' hosts by name through `moxi.paths.script`, which looks
only in the environment's scripts directory. A name no package's `[project.scripts]`
declares is never installed, and every launch through it fails, so a declaration dropped
from a `pyproject.toml` fails here first.
"""

from __future__ import annotations

import ast
import tomllib
from importlib.metadata import entry_points
from pathlib import Path

import pytest

from moxi_turns import claude_host

#: The workspace's packages folder, when these tests run in a checkout of it.
PACKAGES_DIR = Path(__file__).resolve().parents[2]

#: turns' hosts, each the module whose `main` its console script runs.
HOSTS = {"moxi-turns-claude-host": "moxi_turns.claude_host:main",
         "moxi-turns-codex-host": "moxi_turns.codex_host:main",
         "moxi-turns-opencode-host": "moxi_turns.opencode_host:main",
         "moxi-turns-terminal-host": "moxi_turns.terminal.host:main"}


def _workspace() -> list[Path]:
    found = sorted(path.parent for path in PACKAGES_DIR.glob("*/pyproject.toml"))
    if not any(path.name == "turns" for path in found):
        pytest.skip("these tests run outside the workspace checkout")
    return found


def _declared(packages: list[Path]) -> dict[str, str]:
    """Every console script the workspace's packages declare, with its package."""
    declared: dict[str, str] = {}
    for package in packages:
        data = tomllib.loads((package / "pyproject.toml").read_text(encoding="utf-8"))
        for group in ("scripts", "gui-scripts"):
            for name in (data.get("project") or {}).get(group) or {}:
                declared[name] = package.name
    return declared


def _constants(tree: ast.Module) -> dict[str, str]:
    """A module's top-level `NAME = "text"` assignments."""
    found: dict[str, str] = {}
    for node in tree.body:
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target] if isinstance(node, ast.AnnAssign) else [])
        value = getattr(node, "value", None)
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            for target in targets:
                if isinstance(target, ast.Name):
                    found[target.id] = value.value
    return found


def _is_script_call(node: ast.AST) -> bool:
    """Whether `node` calls `moxi.paths.script` (as `script`, `paths.script`,
    `moxi_paths.script` or `moxi.paths.script`)."""
    if not isinstance(node, ast.Call) or len(node.args) != 1:
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == "script"
    if not isinstance(func, ast.Attribute) or func.attr != "script":
        return False
    owner = func.value
    return (isinstance(owner, ast.Name) and owner.id.endswith("paths")
            or isinstance(owner, ast.Attribute) and owner.attr == "paths")


def run_by_name(package: Path) -> list[tuple[str, str]]:
    """The script names `package`'s code hands `moxi.paths.script`, as (name, where),
    for each argument that is a string, a module constant, or another module's constant
    (`codex_hooks.PING_SCRIPT`). An argument computed at run time is left out."""
    trees = {path: ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
             for path in (package / "src").rglob("*.py")}
    constants = {path: _constants(tree) for path, tree in trees.items()}
    by_module: dict[str, dict[str, str]] = {}
    for path, values in constants.items():
        by_module.setdefault(path.stem, {}).update(values)
    found: list[tuple[str, str]] = []
    for path, tree in trees.items():
        for node in ast.walk(tree):
            if not _is_script_call(node):
                continue
            arg = node.args[0]
            name = None
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                name = arg.value
            elif isinstance(arg, ast.Name):
                name = constants[path].get(arg.id)
            elif isinstance(arg, ast.Attribute) and isinstance(arg.value, ast.Name):
                name = by_module.get(arg.value.id, {}).get(arg.attr)
            if name is not None:
                found.append((name, f"{path.relative_to(PACKAGES_DIR)}:{node.lineno}"))
    return found


def test_every_script_the_code_runs_by_name_is_declared():
    packages = _workspace()
    declared = _declared(packages)
    named = [found for package in packages for found in run_by_name(package)]
    missing = [f"{name} ({where})" for name, where in named if name not in declared]
    assert not missing, ("run by name but declared by no package's [project.scripts]: "
                         + ", ".join(missing))


def test_the_scan_sees_the_hosts_comms_and_the_launcher_exec():
    """The scan reads the constants comms and the launcher hand `moxi.paths.script`; a
    scan that missed them would pass the test above with nothing checked."""
    packages = _workspace()
    named = {name for package in packages for name, _ in run_by_name(package)}
    assert {"moxi-turns-claude-host", "moxi-turns-codex-host",
            "moxi-turns-endpoint", "moxi-turns-ping"} <= named


def test_turns_declares_each_host_with_its_main():
    _workspace()
    data = tomllib.loads((PACKAGES_DIR / "turns" / "pyproject.toml").read_text("utf-8"))
    scripts = data["project"]["scripts"]
    for name, target in HOSTS.items():
        assert scripts.get(name) == target, name


def test_this_install_holds_the_claude_host():
    """The install these tests run in was made from the declaration, so the
    host comms execs is there to find."""
    found = {e.name: e.value for e in entry_points(group="console_scripts")}
    assert found.get(claude_host.PROG) == HOSTS[claude_host.PROG]
