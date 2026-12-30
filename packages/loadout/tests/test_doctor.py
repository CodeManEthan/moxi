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
    assert rows[0].problem == "The loadout manifest cannot be used as it is"
    assert rows[0].fix_command is None and "loadout.toml" in rows[0].fix_words


def test_a_harness_with_items_not_ok_warns(lo):
    kit.manifest(lo, '[user]\nskills = ["review"]\n')
    occupied = kit.claude() / "review"
    occupied.mkdir(parents=True)
    (occupied / "SKILL.md").write_text("theirs\n")
    rows = by_name(doctor.rows())
    assert rows["harness claude"].state == "warn"
    assert "blocked" in rows["harness claude"].detail
    assert rows["harness claude"].problem == "An item for this harness still needs you"
    assert rows["harness claude"].fix_words == "See each item and what to do about it"
    assert rows["harness claude"].fix_command == "moxi loadout status"
    assert rows["harness codex"].state == "warn"
    assert rows["harness codex"].problem == "An item for this harness still needs you"
    assert rows["harness codex"].fix_words == (
        "Install again so loadout places what is missing or out of date")
    assert rows["harness codex"].fix_command == "moxi loadout install"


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
    assert "move yours above it" in row.detail
    assert row.problem == "An item for this harness still needs you"
    assert row.fix_words == "Mend it as its reason says" and row.fix_command is None
    assert row.fix == "Mend it as its reason says"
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


def test_doctor_shows_muse_agent_and_global_limits(lo):
    path = harness.home("muse") / "settings.json"
    path.parent.mkdir(parents=True)
    path.write_text('{"schema_version": 1}', encoding="utf-8")
    kit.agent(lo / "agents" / "reader.md", "reader",
              extra="tools: Read\npermissionMode: plan\n")
    kit.manifest(lo, '[user]\nagents = ["reader"]\n[global]\nmode = "managed"\n')
    (lo / "global.md").write_text("Read these instructions.\n" * 1500, encoding="utf-8")
    assert install.install().code == 0

    rows = by_name(doctor.rows())
    assert "1 partly: agent reader" in rows["harness muse"].detail
    assert "permissionMode: plan" in rows["harness muse"].detail
    assert "muse partly (global.md)" in rows["global"].detail
    assert "31,727" in rows["global"].detail


def test_doctor_says_which_parts_grok_reads_from_claudes_global_file(lo):
    kit.use_grok()
    kit.manifest(lo, '[global]\nmode = "if-absent"\n')
    for name in ("global.md", "global.claude.md", "global.grok.md"):
        (lo / name).write_text(f"Instructions from {name}.\n", encoding="utf-8")
    assert install.install().code == 0

    row = by_name(doctor.rows())["global"]
    assert row.state == "warn"
    assert row.problem == ("A harness is not using the global instructions the way "
                           "loadout set them")
    assert row.fix_words == "Compare each harness file with what loadout would write"
    assert row.fix_command == "moxi loadout global show --diff"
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
    assert row.problem == "A hook names a command that cannot be run here"
    assert row.fix_command is None
    assert row.fix_words == ("Install the missing program, or correct the hook's "
                             "command in loadout.toml")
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
    assert row.problem == ("Project sections named by key are skipped, because "
                           "projects is not installed")
    assert row.fix_words == "Install projects, or name each section by its folder"
    assert row.fix_command == "moxi install projects"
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
    assert row.problem == "A generated agent file no agent uses was edited by hand"
    assert "delete it" in row.fix and row.fix_command is None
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

    from moxi_loadout import module as loadout_module

    found = modules.load("loadout")
    assert found.doctor == "moxi_loadout.doctor:rows"
    assert loadout_module.SHORT_SUMMARY == "your skills, agents and settings, per harness"
    assert found.short_summary == loadout_module.SHORT_SUMMARY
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
    assert row.problem in ("An item for this harness still needs you",
                           "Some items for this harness still need you")
    assert row.fix_words == "See each item and what to do about it"
    assert row.fix_command == "moxi loadout status"


def _would_commit(row) -> None:
    assert row.state == "warn"
    assert row.problem == ("Loadout could not tell whether git would commit a placed "
                           "file")
    assert row.fix_words == ("Run the check again, which gives git longer than the "
                             "doctor does")
    assert row.fix_command == "moxi loadout status"


def test_the_rows_finish_inside_the_doctors_time_while_git_hangs(lo, tmp_path, monkeypatch):
    rows, took = _rows_while_git_hangs(lo, tmp_path, monkeypatch, occupied=False)
    assert took < DOCTOR_LOOSE_S, took
    _would_commit(rows["would-commit"])


@pytest.mark.timed
def test_the_rows_finish_inside_the_doctors_time_while_git_hangs_in_time(
        lo, tmp_path, monkeypatch, timed_reading):
    rows, took = _rows_while_git_hangs(lo, tmp_path, monkeypatch, occupied=False)
    timed_reading(took, DOCTOR_S, "s")
    assert took < DOCTOR_S * timed_slack(), took
    _would_commit(rows["would-commit"])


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


def test_unreadable_settings_fail_the_config_row(lo, monkeypatch):
    from moxi.config import ConfigError

    from moxi_loadout import settings

    def boom():
        raise ConfigError("loadout.toml", "source", "not toml", "set it again")

    monkeypatch.setattr(settings, "read", boom)
    rows = list(doctor.rows())
    assert [r.name for r in rows] == ["config"]
    assert rows[0].state == "fail" and rows[0].problem == "Loadout's settings cannot be read"
    assert rows[0].fix == "set it again" and rows[0].fix_command is None
    assert "not toml" in rows[0].detail


def test_an_unreadable_ledger_fails_that_row(lo, monkeypatch):
    from moxi_loadout import ledger

    kit.manifest(lo, "[user]\n")

    def boom():
        raise ledger.LedgerError("torn")

    monkeypatch.setattr(ledger, "read", boom)
    rows = list(doctor.rows())
    assert [r.name for r in rows] == ["manifest", "ledger"]
    assert rows[1].state == "fail"
    assert rows[1].problem == "Loadout's record of what it placed cannot be read"
    assert rows[1].fix_command is None and "torn" in rows[1].detail
    assert rows[1].fix_words.startswith("Move that record aside")


def test_a_status_failure_is_its_own_row_and_the_others_still_run(lo, monkeypatch):
    kit.manifest(lo, "[user]\n")

    def boom(**kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(install, "status", boom)
    rows = by_name(doctor.rows())
    assert rows["status"].state == "fail"
    assert rows["status"].problem == "Loadout could not check what is placed"
    assert rows["status"].fix_words == "Run the check again"
    assert rows["status"].fix_command == "moxi loadout status"
    assert "boom" in rows["status"].detail
    assert rows["hooks"].state == "off"
    assert "projects" in rows and "git hook" in rows and "push" in rows


def test_an_unreadable_codex_config_warns(lo):
    kit.manifest(lo, "[user]\n")
    config_path = kit.codex_agents().parent / "config.toml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("agents = [\n")
    row = by_name(doctor.rows())["codex"]
    assert row.state == "warn"
    assert row.problem == ("Codex's settings cannot be read, so loadout cannot tell "
                           "whether Codex uses the agents it places")
    assert row.fix_words == "Correct that file so it can be read"
    assert row.fix_command is None
    assert "config.toml" in row.detail


def test_a_git_hook_reading_that_raises_warns(lo, monkeypatch):
    from moxi_loadout import repo_link

    kit.manifest(lo, "[user]\n")

    def boom(*args, **kwargs):
        raise RuntimeError("no link")

    monkeypatch.setattr(repo_link, "state", boom)
    row = by_name(doctor.rows())["git hook"]
    assert row.state == "warn"
    assert row.problem == ("Loadout could not check whether a commit or a merge "
                           "reinstalls the folder")
    assert row.fix_words == "See why the git hook link could not be read"
    assert row.fix_command == "moxi doctor"
    assert "no link" in row.detail


def test_a_push_reading_that_raises_warns(lo, monkeypatch):
    from moxi_loadout import push

    kit.manifest(lo, "[user]\n")

    def boom(**kwargs):
        raise RuntimeError("no push")

    monkeypatch.setattr(push, "push_state", boom)
    row = by_name(doctor.rows())["push"]
    assert row.state == "warn"
    assert row.problem == "Loadout could not read whether the folder can be pushed"
    assert row.fix_words == "See why the push could not be read"
    assert row.fix_command == "moxi doctor"
    assert "no push" in row.detail


def test_the_sections_row_names_ignore_files_and_refused_sections():
    ignore = planner.Row("user", "ignore", "a.gitignore", "*", "modified", "edited")
    section = planner.Row("app", "section", "app", "*", "blocked", "unknown key")
    stray = planner.Row("user", "skill", "x", "*", "blocked", "stray")
    one, = doctor._sections(SimpleNamespace(rows=[ignore]))
    assert one.problem == ("An ignore file loadout wrote was changed, so install leaves "
                           "it")
    assert one.fix_command == "moxi loadout status"
    several, = doctor._sections(SimpleNamespace(rows=[ignore, ignore]))
    assert several.problem == ("Ignore files loadout wrote were changed, so install "
                               "leaves them")
    refused, = doctor._sections(SimpleNamespace(rows=[section]))
    assert refused.problem == ("A project section was refused, so its items stay as "
                               "they are")
    mixed, = doctor._sections(SimpleNamespace(rows=[section, ignore]))
    assert mixed.problem == ("A project section was refused, and an ignore file "
                             "loadout wrote was changed")
    both, = doctor._sections(SimpleNamespace(rows=[section, section, ignore, ignore]))
    assert both.problem == ("Project sections were refused, and ignore files loadout "
                            "wrote were changed")
    other, = doctor._sections(SimpleNamespace(rows=[stray]))
    assert other.problem == "Something listed for every harness still needs you"


def test_projects_that_will_not_load_and_a_section_that_will_not_resolve(lo, monkeypatch):
    from moxi_loadout import manifest, projects_link

    kit.manifest(lo, "[user]\n")
    found = manifest.load(lo)
    monkeypatch.setattr(projects_link, "api",
                        lambda: (None, "projects can't be loaded (boom)"))
    row = doctor._projects(found, None)
    assert row.state == "warn"
    assert row.problem == "The projects module is installed but loadout cannot use it"
    assert row.fix_words == "See why projects will not load"
    assert row.fix_command == "moxi doctor"
    assert "boom" in row.detail
    monkeypatch.setattr(projects_link, "api", lambda: (object(), None))
    refused = planner.Row("app", "section", "app", "*", "blocked", "no such project")
    row = doctor._projects(found, SimpleNamespace(rows=[refused]))
    assert row.problem == "A project section named by key could not be resolved"
    assert row.fix_words == "List the projects loadout can see"
    assert row.fix_command == "moxi projects list"
    two = planner.Row("lib", "section", "lib", "*", "blocked", "also missing")
    row = doctor._projects(found, SimpleNamespace(rows=[refused, two]))
    assert row.problem == "Project sections named by key could not be resolved"


def test_an_unedited_generated_file_is_removed_by_install():
    row, = doctor._orphans(SimpleNamespace(orphans=[("helper.toml", "ok")]))
    assert row.problem == "A generated agent file is left over from an agent that is gone"
    assert row.fix_words == "Install again so loadout deletes what no agent uses"
    assert row.fix_command == "moxi loadout install"
    several, = doctor._orphans(SimpleNamespace(orphans=[("a.toml", "ok"),
                                                        ("b.toml", "ok")]))
    assert several.problem == ("Generated agent files are left over from agents that "
                               "are gone")
    edited, = doctor._orphans(SimpleNamespace(orphans=[("helper.toml", "modified"),
                                                       ("other.toml", "ok")]))
    assert edited.problem == "A generated agent file no agent uses was edited by hand"
    assert edited.fix_command is None and "delete it" in edited.fix


def test_an_unreadable_global_file_on_its_own_names_that():
    unread = planner.Row("user", "global", "global", "claude", "bad-source",
                         "global.md can't be read")
    assert doctor._global_problem([], {"claude": unread}) == (
        "Loadout cannot read a global file, so it leaves the harness files as they are")
    blocked = planner.Row("user", "global", "global", "codex", "blocked", "one file")
    assert doctor._global_problem([], {"claude": unread, "codex": blocked}) == (
        "A harness is not using the global instructions the way loadout set them")
    assert doctor._global_problem(["Codex reads the override"], {"claude": unread}) == (
        "A harness is not using the global instructions the way loadout set them")
