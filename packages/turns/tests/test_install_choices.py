"""The install list reads hook placement files without starting a harness."""

import json
import os
import subprocess

import pytest

from moxi import _settle, choices, modules, paths
from moxi_dev.testing import console_script
from moxi_turns import (claude_setup, codex_user, config, grok_user, install_choices,
                        opencode_plugin, pi_setup)


@pytest.fixture
def hook_files(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("claude", "opencode", "pi"):
        console_script(bin_dir, name)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    monkeypatch.setattr(codex_user, "find_program", lambda env: "stub")
    monkeypatch.setattr(grok_user, "find_program", lambda env: "stub")

    def no_process(*args, **kwargs):
        pytest.fail("Reading the install list started a process")

    monkeypatch.setattr(subprocess, "Popen", no_process)
    return os.environ


def test_the_list_omits_harnesses_without_hooks(hook_files):
    assert install_choices.lines(hook_files) == []


def test_the_list_reads_claude_and_codex_placements(hook_files, tmp_path):
    home = paths.claude_home(hook_files)
    plugin = f"{claude_setup.RUNNER}@{claude_setup.MARKETPLACE}"
    cached = tmp_path / "cached"
    hooks_dir = cached / "hooks"
    hooks_dir.mkdir(parents=True)
    (hooks_dir / "hooks.json").write_text('{"modules": ["./register.ts"]}', encoding="utf-8")
    (hooks_dir / "register.ts").touch()
    ledger = home / "plugins" / "installed_plugins.json"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(json.dumps({"plugins": {
        plugin: [{"scope": "user", "installPath": str(cached)}],
    }}), encoding="utf-8")
    codex_user.place(hook_files)

    [entry] = install_choices.lines(hook_files)
    assert entry == choices.Choice("turns", "on", "Hooks in Claude Code and Codex", None)

    (home / "settings.json").write_text(json.dumps({"enabledPlugins": {plugin: False}}),
                                       encoding="utf-8")
    [entry] = install_choices.lines(hook_files)
    assert entry.words == "Hooks in Codex"

    trust = codex_user.codex_dir(hook_files) / codex_user.CONFIG_FILE
    with trust.open("a", encoding="utf-8") as fh:
        fh.write("\n[features]\nhooks = false\n")
    assert install_choices.lines(hook_files) == []

    trust.write_text("", encoding="utf-8")
    assert install_choices.lines(hook_files) == []


def test_the_list_reads_grok_opencode_and_pi_placements(hook_files):
    grok_user.grok_dir(hook_files).mkdir(parents=True, exist_ok=True)
    grok_user.place(hook_files)
    opencode_plugin.place(hook_files)
    pi_setup.place(hook_files)

    [entry] = install_choices.lines(hook_files)
    assert entry.words == "Hooks in Grok Build, OpenCode and Pi"

    grok_user.hook_path(hook_files).write_text("{}", encoding="utf-8")
    pi_setup.remove(hook_files)
    [entry] = install_choices.lines(hook_files)
    assert entry.words == "Hooks in OpenCode"

    opencode_plugin.remove(hook_files)
    assert install_choices.lines(hook_files) == []


@pytest.mark.parametrize("before", [None, "0.2.11"])
def test_the_core_lists_each_guard_with_its_install_value(hook_files, before, monkeypatch):
    def no_input(prompt):
        pytest.fail(f"Settling turns asked {prompt!r}")

    monkeypatch.setattr("builtins.input", no_input)
    found = modules.load("turns")
    step = _settle.Settle("turns", found, before=before)
    _settle.settle_choices(step)
    removal_on = before is None
    assert step.chosen and config.load()["guards.removal"] is removal_on
    listed, problems = choices.read(["turns"])
    assert problems == []
    assert len(listed) == 4
    assert {entry.key: entry.state for entry in listed} == {
        "guards.no_nested_agents": "off",
        "guards.question_mode": "off",
        "guards.removal": "on" if removal_on else "off",
        "kill_guard.enabled": "off",
    }
