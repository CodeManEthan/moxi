"""loadout's doctor rows, and their place in the core's doctor run."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import loadout_kit as kit
import pytest
from moxi_dev.testing import console_script, timed_slack, toml_string

from moxi import config
from moxi_loadout import doctor, harness, install, planner


@pytest.fixture
def lo(loadout_dir):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    return loadout_dir


def by_name(rows) -> dict:
    return {r.name: r for r in rows}


def test_a_clean_install_reads_ok(lo):
    kit.manifest(lo, '[user]\nskills = ["review"]\n[global]\nmode = "off"\n')
    assert install.install().code == 0
    rows = by_name(doctor.rows())
    assert rows["manifest"].state == "ok" and "1 item listed" in rows["manifest"].detail
    assert rows["harness claude"].state == "ok"
    assert rows["harness codex"].state == "ok"
    assert rows["global"].state == "ok" and rows["global"].detail.startswith("mode off")
    assert rows["hooks"].state == "off"
    assert rows["codex"].state == "ok"


def test_no_manifest_yet_is_ok(loadout_dir):
    kit.configure(loadout_dir)
    rows = by_name(doctor.rows())
    assert rows["manifest"].state == "ok" and "yet" in rows["manifest"].detail
    assert "no [global] mode" in rows["global"].detail


def test_an_unknown_key_fails_and_is_named(lo):
    kit.manifest(lo, '[user]\nskils = ["review"]\n')
    rows = list(doctor.rows())
    assert [r.name for r in rows] == ["manifest"]
    assert rows[0].state == "fail" and "skils" in rows[0].detail
    assert "did you mean" in rows[0].detail


def test_a_harness_with_items_not_ok_warns(lo):
    kit.manifest(lo, '[user]\nskills = ["review"]\n')
    occupied = kit.claude() / "review"
    occupied.mkdir(parents=True)
    (occupied / "SKILL.md").write_text("theirs\n")
    rows = by_name(doctor.rows())
    assert rows["harness claude"].state == "warn"
    assert "blocked" in rows["harness claude"].detail
    assert rows["harness claude"].fix == "moxi loadout status"
    assert rows["harness codex"].state == "warn"
    assert rows["harness codex"].fix == "moxi loadout install"


def test_a_rule_that_holds_partly_is_a_line_with_what_mends_it(lo):
    config.add_item("moxi", "harnesses", {"name": "opencode",
                                          "skills": "~/.config/opencode/skills",
                                          "agents": "~/.config/opencode/agents"}, by="test")
    path = harness.home("opencode") / "opencode.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"permission": {"bash": {"mine": "deny"}, "b*": "allow"}}))
    kit.manifest(lo, '[user]\npermissions = ["push"]\n[permissions.push]\n'
                     'deny = [{ shell = ["git", "push"] }]\nharnesses = ["claude", "opencode"]\n')
    assert install.install().code == 0
    rows = by_name(doctor.rows())
    row = rows["harness opencode"]
    assert row.state == "warn" and row.detail.startswith("1 partly: permissions push, ")
    assert "move yours above it" in row.detail and row.fix == "mend it as its reason says"
    assert rows["harness claude"].detail == "every item is ok or off"


def test_doctor_shows_groks_agent_limit_and_global_text(lo):
    kit.use_grok()
    kit.agent(lo / "agents" / "reader.md", "reader",
              extra="tools: Read\npermissionMode: plan\n")
    kit.manifest(lo, '[user]\nagents = ["reader"]\n[global]\nmode = "managed"\n')
    (lo / "global.md").write_text("Shared instructions.\n", encoding="utf-8")
    assert install.install().code == 0
    rows = by_name(doctor.rows())
    assert "1 partly: agent reader" in rows["harness grok"].detail
    assert "permissionMode: plan" in rows["harness grok"].detail
    assert "grok ok (global.md)" in rows["global"].detail


def test_doctor_says_which_parts_grok_reads_from_claudes_global_file(lo):
    kit.use_grok()
    kit.manifest(lo, '[global]\nmode = "if-absent"\n')
    for name in ("global.md", "global.claude.md", "global.grok.md"):
        (lo / name).write_text(f"Instructions from {name}.\n", encoding="utf-8")
    assert install.install().code == 0

    row = by_name(doctor.rows())["global"]
    assert (row.state, row.fix) == ("warn", "moxi loadout global show --diff")
    assert "grok partly (reads the shared text in " in row.detail
    assert "CLAUDE.md" in row.detail
    assert "it also reads " in row.detail and "global.claude.md" in row.detail
    assert "it skips " in row.detail and "global.grok.md" in row.detail


def test_doctor_names_the_parts_when_grok_reads_its_own_global_file(lo):
    kit.use_grok()
    kit.manifest(lo, '[global]\nmode = "if-absent"\n')
    claude = kit.claude().parent
    claude.mkdir(parents=True, exist_ok=True)
    (claude / "CLAUDE.md").write_text("My Claude instructions.\n", encoding="utf-8")
    (claude / "more.md").write_text("Imported instructions.\n", encoding="utf-8")
    (lo / "global.md").write_text("Shared instructions.\n@more.md\n", encoding="utf-8")
    (lo / "global.grok.md").write_text("Grok instructions.\n", encoding="utf-8")
    assert install.install().code == 0

    row = by_name(doctor.rows())["global"]
    assert "grok partly (global.md, global.grok.md)" in row.detail
    assert "only Claude follows @ imports" in row.detail


def test_an_item_that_holds_partly_and_cannot_be_mended_is_no_fault_and_is_named(lo):
    kit.manifest(lo, '[user]\nskills = ["review"]\n[global]\nmode = "managed"\n')
    outcome = SimpleNamespace(global_lines=[], rows=[
        planner.Row("user", "skill", "review", "claude", "ok"),
        planner.Row("user", "agent", "lead", "claude", "partly", "one tool stays on"),
        planner.Row("user", "global", "global", "claude", "partly", "one part is cut")])
    [row] = doctor._harnesses(outcome)
    assert (row.state, row.fix) == ("ok", None)
    assert row.detail == "nothing to mend; 1 partly: agent lead, one tool stays on"
    from moxi_loadout import manifest

    assert doctor._global(manifest.load(lo), outcome).state == "ok"


def test_a_modified_entry_warns_for_its_harness(lo):
    kit.manifest(lo, '[user]\nhooks = ["guard"]\n[hook.guard]\nevent = "PreToolUse"\n'
                     'matcher = "Bash"\ncommand = "true"\nharnesses = ["claude"]\n')
    assert install.install().code == 0
    path = kit.claude().parent / "settings.json"
    data = json.loads(path.read_text())
    data["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] = 99
    path.write_text(json.dumps(data))
    rows = by_name(doctor.rows())
    assert rows["harness claude"].state == "warn"
    assert "modified" in rows["harness claude"].detail


def test_a_hook_program_that_does_not_resolve_warns(lo):
    kit.manifest(lo, '[user]\nhooks = ["guard", "gone"]\n'
                     '[hook.guard]\nevent = "PreToolUse"\ncommand = "true"\n'
                     '[hook.gone]\nevent = "PreToolUse"\n'
                     'command = "X=1 python3 {source}/hooks/gone.py"\n')
    row = by_name(doctor.rows())["hooks"]
    assert row.state == "warn"
    assert "hook gone" in row.detail and "gone.py is not there" in row.detail
    (lo / "hooks").mkdir()
    (lo / "hooks" / "gone.py").write_text("")
    assert by_name(doctor.rows())["hooks"].state == "ok"


@pytest.mark.parametrize("command", [
    "~/bin/guard.sh",                      # the shell expands the home
    "$HOME/bin/guard.sh",                  # and its variables
    "cd /nowhere-made-up && guard.sh",     # a builtin, then an operator
    "exit 0",
    "guard.sh | tee /nowhere-made-up/log",
])
def test_a_hook_command_the_shell_runs_does_not_warn(lo, command):
    script = os.path.join(os.environ["HOME"], "bin", "guard.sh")
    os.makedirs(os.path.dirname(script))
    with open(script, "w") as fh:
        fh.write("#!/bin/sh\n")
    os.chmod(script, 0o755)
    kit.manifest(lo, '[user]\nhooks = ["guard"]\n[hook.guard]\nevent = "PreToolUse"\n'
                     f'command = {toml_string(command)}\n')
    row = by_name(doctor.rows())["hooks"]
    assert row.state == "ok", row.detail


def test_a_key_section_without_projects_warns(lo, site):
    kit.manifest(lo, '[project.app]\nskills = ["review"]\n')
    row = by_name(doctor.rows())["projects"]
    assert row.state == "warn" and "app" in row.detail
    assert row.needs is None
    kit.manifest(lo, '[user]\nskills = ["review"]\n')
    row = by_name(doctor.rows())["projects"]
    assert row.state == "off" and row.needs == "projects"


def test_the_projects_row_needs_nothing_with_projects_installed(lo):
    row = by_name(doctor.rows())["projects"]
    assert row.state == "ok" and row.needs is None


def test_a_generated_file_no_agent_uses_warns(lo):
    from moxi_loadout import stores

    kit.agent(lo / "agents" / "helper.md", "helper")
    kit.manifest(lo, '[user]\nagents = ["helper"]\n')
    assert install.install().code == 0
    assert "generated" not in by_name(doctor.rows())
    generated = stores.generated_dir() / "codex" / "helper.toml"
    with open(generated, "a", encoding="utf-8") as fh:
        fh.write("# my edit\n")
    kit.manifest(lo, '[user]\n')
    assert install.install().code == 0
    row = by_name(doctor.rows())["generated"]
    assert row.state == "warn"
    assert str(generated) in row.detail and "edited by hand" in row.detail
    assert "delete it" in row.fix
    os.unlink(generated)
    assert "generated" not in by_name(doctor.rows())


def test_codex_switches_are_noted(lo):
    kit.manifest(lo, '[user]\nhooks = ["guard"]\n[hook.guard]\nevent = "PreToolUse"\n'
                     'command = "true"\n')
    config = kit.codex_agents().parent / "config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text('external-agent-import-sync-enabled = true\n'
                      '[agents]\nenabled = false\n')
    row = by_name(doctor.rows())["codex"]
    assert row.state == "ok"
    assert "agents.enabled = false" in row.detail
    assert "desktop import is on" in row.detail
    assert "trust" not in row.detail   # the hook's own row says it


def test_an_adopted_skill_whose_module_is_gone_reads_off(lo, site):
    kit.manifest(lo, '[user]\nskills = ["launcher/moxi-handoff"]\n')
    row = by_name(doctor.rows())["module launcher"]
    assert row.state == "off"
    assert "launcher/moxi-handoff" in row.detail
    assert row.fix == "moxi install launcher"
    assert row.needs == "launcher"


def test_an_adopted_skill_whose_module_is_broken_needs_nothing(lo, site):
    from moxi import modules

    site.module("launcher")
    site.write("moxi_launcher/module.py", "raise RuntimeError('broken here')\n")
    modules.reset()
    kit.manifest(lo, '[user]\nskills = ["launcher/moxi-handoff"]\n')
    row = by_name(doctor.rows())["module launcher"]
    assert row.state == "off" and row.fix == "moxi install launcher"
    assert row.needs is None


def test_the_announcement_names_the_rows(lo):
    import importlib

    from moxi import modules
    from moxi.doctor import Row

    found = modules.load("loadout")
    assert found.doctor == "moxi_loadout.doctor:rows"
    module, _, name = found.doctor.partition(":")
    rows = list(getattr(importlib.import_module(module), name)())
    assert rows and all(isinstance(r, Row) and r.module == "loadout" for r in rows)


def test_the_doctor_gives_git_short_calls(lo, monkeypatch):
    from moxi import proc

    seen = []
    real = proc.run

    def run(argv, **kwargs):
        if Path(argv[0]).stem == "git":
            seen.append(kwargs["timeout_s"])
        return real(argv, **kwargs)

    monkeypatch.setattr(proc, "run", run)
    kit.manifest(lo, '[user]\nskills = ["review"]\n')
    list(doctor.rows())
    assert seen and max(seen) <= doctor.GIT_SECONDS


#: How long the doctor's rows may take while git hangs.
DOCTOR_S = 8.0
#: The land-check tests' bound, five times `DOCTOR_S`: load alone doesn't fail it, and a
#: git call that was never cut off does, since the stand-in git sleeps twice as long.
DOCTOR_LOOSE_S = 5 * DOCTOR_S


def _rows_while_git_hangs(lo, tmp_path, monkeypatch, *, occupied: bool):
    """The doctor's rows, by name, while git doesn't answer, and how long they took;
    `occupied` puts the user's own folder at the skill's target first."""
    if occupied:
        kit.skill(kit.claude(), "review", "The user's own.\n")
    bin_dir = tmp_path / "slow-bin"
    bin_dir.mkdir()
    console_script(bin_dir, "git", "import time\ntime.sleep(80)\n")
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    kit.manifest(lo, '[user]\nskills = ["review"]\n')
    start = time.monotonic()
    rows = by_name(doctor.rows())
    return rows, time.monotonic() - start


def _blocked_by_git(rows) -> None:
    row = rows["harness claude"]
    assert row.state == "warn" and "blocked" in row.detail
    assert "git did not answer in time" in row.detail


def test_the_rows_finish_inside_the_doctors_time_while_git_hangs(lo, tmp_path, monkeypatch):
    rows, took = _rows_while_git_hangs(lo, tmp_path, monkeypatch, occupied=False)
    assert took < DOCTOR_LOOSE_S, took
    assert rows["would-commit"].state == "warn"


@pytest.mark.timed
def test_the_rows_finish_inside_the_doctors_time_while_git_hangs_in_time(
        lo, tmp_path, monkeypatch, timed_reading):
    rows, took = _rows_while_git_hangs(lo, tmp_path, monkeypatch, occupied=False)
    timed_reading(took, DOCTOR_S, "s")
    assert took < DOCTOR_S * timed_slack(), took
    assert rows["would-commit"].state == "warn"


def test_an_occupant_with_git_hanging_still_finishes_inside_the_doctors_time(
        lo, tmp_path, monkeypatch):
    """The core's tracked check gets the doctor's short git time too: the user's own
    folder at a target reads blocked, saying git did not answer, inside the time."""
    rows, took = _rows_while_git_hangs(lo, tmp_path, monkeypatch, occupied=True)
    assert took < DOCTOR_LOOSE_S, took
    _blocked_by_git(rows)


@pytest.mark.timed
def test_an_occupant_with_git_hanging_still_finishes_inside_the_doctors_time_in_time(
        lo, tmp_path, monkeypatch, timed_reading):
    rows, took = _rows_while_git_hangs(lo, tmp_path, monkeypatch, occupied=True)
    timed_reading(took, DOCTOR_S, "s")
    assert took < DOCTOR_S * timed_slack(), took
    _blocked_by_git(rows)
