"""The Claude plugins inside the package: their layout as a
folder marketplace, `claude plugin validate` on each, and their own tests under
`claude plugin test`. The last two need Claude Code on PATH and are skipped without it;
the plugin tests take most of a minute, so they are `slow` and come back into
`moxi-dev check` when a plugin's files change."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import moxi_turns

CLAUDE_DIR = Path(moxi_turns.__file__).parent / "claude"
PLUGINS = ("moxi-turns", "moxi-turns-gate", "moxi-turns-previous")
#: Each plugin's hooks module.
MODULES = {"moxi-turns": "register.ts", "moxi-turns-gate": "register.ts",
           "moxi-turns-previous": "register.tsx"}

needs_claude = pytest.mark.skipif(shutil.which("claude") is None, reason="Claude Code is not on PATH")


@pytest.fixture(autouse=True)
def stub_claude():
    """These tests run Claude Code's own plugin checks on the package's folders, so they
    keep the `claude` PATH finds in place of conftest's stand-in. Each runs in the fence's
    tmp home."""


def test_the_local_marketplace_lists_both_plugins_by_relative_path():
    doc = json.loads((CLAUDE_DIR / ".claude-plugin" / "marketplace.json").read_text())
    assert doc["name"] == "moxi-turns"
    assert [(p["name"], p["source"]) for p in doc["plugins"]] == [
        ("moxi-turns", "./moxi-turns"), ("moxi-turns-gate", "./moxi-turns-gate"),
        ("moxi-turns-previous", "./moxi-turns-previous")]
    for name in PLUGINS:
        manifest = json.loads((CLAUDE_DIR / name / ".claude-plugin" / "plugin.json").read_text())
        assert manifest["name"] == name
        hooks = json.loads((CLAUDE_DIR / name / "hooks" / "hooks.json").read_text())
        assert hooks == {"modules": [f"./{MODULES[name]}"]}


def test_the_runner_reports_the_version_its_manifest_names():
    manifest = json.loads((CLAUDE_DIR / "moxi-turns" / ".claude-plugin" / "plugin.json").read_text())
    source = (CLAUDE_DIR / "moxi-turns" / "hooks" / "register.ts").read_text()
    assert f"const MOD_VERSION = '{manifest['version']}'" in source


#: The runner version that speaks each leg, the latest when a leg had several. Claude Code
#: runs a user-scope plugin from a cache kept per version, so a runner on a new leg, or a
#: runner changed on the same leg, needs a new version, or an install made before it keeps
#: running the old one.
RUNNER_VERSION_OF_LEG = {6: "0.3.25"}


def test_the_runner_speaks_the_endpoints_leg_under_the_version_named_for_it():
    from moxi_turns import claude_setup
    from moxi_turns.claude_leg import LEG

    manifest = json.loads((CLAUDE_DIR / "moxi-turns" / ".claude-plugin" / "plugin.json").read_text())
    source = (CLAUDE_DIR / "moxi-turns" / "hooks" / "register.ts").read_text()
    found = claude_setup._LEG_LINE.search(source)       # as the doctor reads a cached copy
    assert found is not None and int(found.group(1)) == LEG
    assert manifest["version"] == RUNNER_VERSION_OF_LEG[LEG]


def test_the_runner_names_no_event_an_older_claude_code_lacks():
    """Claude Code refuses a whole module that names an event it doesn't have, and the
    runner holds turns' guards: it hears the state only through `session.*`."""
    source = (CLAUDE_DIR / "moxi-turns" / "hooks" / "register.ts").read_text()
    for name in ("session.state", "tool.run", "session.stop"):
        assert f"on('{name}'" not in source and f'on("{name}"' not in source
    assert "on('session.*', { status: ['busy', 'waiting', 'idle'] }" in source


#: The oldest Claude Code read to know the event `turn.step`: its table of hook sites names
#: it, and its changelog speaks of the hook at 2.1.290.
TURN_STEP_SINCE = (2, 1, 296)


def test_the_runner_names_turn_step_only_where_every_version_turns_passed_knows_it():
    """Claude Code refuses a whole module that names an event it doesn't know, so the
    runner names `turn.step` only while every version turns supports has it."""
    from moxi_turns.claude_setup import PASSED_VERSIONS

    source = (CLAUDE_DIR / "moxi-turns" / "hooks" / "register.ts").read_text()
    assert "on('turn.step'" in source
    oldest = min(tuple(int(part) for part in v.split(".")) for v in PASSED_VERSIONS)
    assert oldest >= TURN_STEP_SINCE
    for name in ("moxi-turns-gate", "moxi-turns-previous"):
        assert "turn.step" not in (CLAUDE_DIR / name / "hooks" / MODULES[name]).read_text()


def test_only_the_previous_plugin_names_a_pane_event():
    """A Claude Code older than panes refuses a whole module that names `ui.render`, so
    the runner and the gate name no `ui.` event and load there as before; `/previous`'s
    plugin, loaded only on a Claude Code with panes, is the one that draws a pane."""
    import re

    for name in ("moxi-turns", "moxi-turns-gate"):
        source = (CLAUDE_DIR / name / "hooks" / MODULES[name]).read_text()
        assert not re.search(r"""on\(\s*['"]ui\.""", source), name
    manifest = json.loads((CLAUDE_DIR / "moxi-turns-previous" / ".claude-plugin"
                           / "plugin.json").read_text())
    assert manifest["dependencies"] == ["moxi-turns"]


def test_the_wheel_keeps_every_plugin_but_their_tests():
    """The wheel holds the package's `claude/` folder whole but each plugin's tests, so an
    installed turns carries all three plugins."""
    import tomllib

    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    wheel = project["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["packages"] == ["src/moxi_turns"]
    assert wheel["exclude"] == ["src/moxi_turns/claude/*/tests"]
    assert "only-include" not in wheel and "include" not in wheel


def test_endpoint_json_is_never_tracked():
    ignore = (Path(__file__).parents[1] / ".gitignore").read_text().splitlines()
    assert "src/moxi_turns/claude/moxi-turns/endpoint.json" in ignore


def _claude(*args: str, timeout: int = 240) -> subprocess.CompletedProcess:
    return subprocess.run(["claude", "plugin", *args], capture_output=True, text=True,
                          timeout=timeout, stdin=subprocess.DEVNULL)


@needs_claude
@pytest.mark.parametrize("plugin_dir", ["", *PLUGINS])
def test_claude_plugin_validate_passes(plugin_dir):
    out = _claude("validate", str(CLAUDE_DIR / plugin_dir))
    assert out.returncode == 0, out.stdout + out.stderr
    assert "Validation passed" in out.stdout


@needs_claude
@pytest.mark.slow
@pytest.mark.touches("packages/turns/src/moxi_turns/claude/**",
                     "packages/turns/tests/test_claude_plugins.py")
@pytest.mark.parametrize("name", PLUGINS)
def test_claude_plugin_test_passes(name):
    out = _claude("test", str(CLAUDE_DIR / name), timeout=420)
    assert out.returncode == 0, (out.stdout + out.stderr)[-4000:]
    assert " 0 fail" in out.stdout + out.stderr


def test_the_runners_copy_of_the_removal_pre_filter_is_the_guards():
    import re

    from moxi_turns.guards import REMOVAL_MATCH

    source = (CLAUDE_DIR / "moxi-turns" / "hooks" / "register.ts").read_text()
    found = re.search(r"export const REMOVAL_MATCH = String\.raw`([^`]*)`", source)
    assert found is not None and found.group(1) == REMOVAL_MATCH


def test_the_runners_stand_in_reasons_are_the_guards():
    import re

    from moxi_turns.guards import seen

    source = (CLAUDE_DIR / "moxi-turns" / "hooks" / "register.ts").read_text()
    for name, fact in (("NO_TABLE_REMOVAL_DENY", "removal"),
                       ("NO_TABLE_NESTED_DENY", "no_nested_agents"),
                       ("NO_TABLE_ASK_DENY", "ask_step")):
        found = re.search(rf'export const {name} = "([^"]*)"', source)
        assert found is not None and found.group(1) == seen.STAND_IN_REASONS[fact], name
