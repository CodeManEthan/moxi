"""`moxi cloud setup`: the refusal outside a session, the block, the clones, the project
and its record, the attach lines, loadout's lines, memory and a second run."""

from __future__ import annotations

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from moxi import config
from moxi.paths import Layout, claude_home, home

from moxi_cloud import block, cli, clones, session, setup, watch

PROXY = "http://local_proxy@127.0.0.1:41917/git/"


def git(*args, cwd):
    done = subprocess.run(["git", "-c", "user.name=Test", "-c",
                           "user.email=test@example.invalid", *args], cwd=cwd, check=True,
                          capture_output=True)
    return done.stdout


def clone(path, origin=None):
    path.mkdir(parents=True, exist_ok=True)
    git("init", "-q", cwd=path)
    if origin is not None:
        git("remote", "add", "origin", origin, cwd=path)
    return path


#: The tests after which a notes watcher still ran, each stopped then.
LEFT_RUNNING: list[str] = []


@pytest.fixture(scope="module", autouse=True)
def none_left_running():
    """After the file's last test: no test left a notes watcher running."""
    yield
    assert LEFT_RUNNING == [], f"a notes watcher was left running by {LEFT_RUNNING}"


@pytest.fixture(autouse=True)
def no_watcher(monkeypatch, request, none_left_running):
    """setup's notes watcher is not started; one that runs after the test is stopped and
    named."""
    monkeypatch.setattr(watch, "start_background", lambda *args, **kwargs: False)
    yield
    if watch.watcher_running():
        watch.stop_watcher(timeout_s=10)
        LEFT_RUNNING.append(request.node.name)


def write_config(text):
    path = Layout("cloud").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def vm(monkeypatch):
    """A session VM: the block in CLAUDE.md, the project's clone as the working folder,
    the loadout clone, the config and session record the script writes."""
    monkeypatch.setenv(session.REMOTE_ENV, "true")
    root = home()
    project = clone(root / "api", PROXY + "acme/api")
    lo = clone(root / "loadout", PROXY + "acme/loadout")
    loadout_dir = lo / "dot" / "loadout"
    (loadout_dir / "skills" / "hello").mkdir(parents=True)
    (loadout_dir / "loadout.toml").write_text('[global]\nmode = "managed"\n[user]\n'
                                         'skills = ["hello"]\n')
    (loadout_dir / "skills" / "hello" / "SKILL.md").write_text(
        "---\nname: hello\ndescription: says hello\n---\nhello\n")
    (loadout_dir / "global.md").write_text("shared text\n")
    (loadout_dir / "global.claude.md").write_text("claude text\n")
    git("add", "-A", cwd=lo)
    git("commit", "-qm", "loadout", cwd=lo)
    md = claude_home() / block.FILE
    md.parent.mkdir(parents=True, exist_ok=True)
    md.write_text(block.text())
    write_config('loadout_repo = "acme/loadout"\n')
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory" }', by="test")
    session.path().write_text('made = "2026-12-08T10:00:00Z"\nloadout_path = "dot/loadout"\n')
    return {"project": project, "loadout": loadout_dir, "md": md}


def run(cwd):
    lines = []
    assert setup.run(cwd=str(cwd), say=lines.append) == 0
    return lines


def test_a_moxi_step_starts_this_python_with_dash_p(monkeypatch):
    from moxi import proc

    seen = []
    monkeypatch.setattr(proc, "run", lambda argv, **kwargs: seen.append(list(argv)) or
                        SimpleNamespace(returncode=0, stdout=b"said", stderr=b""))
    assert setup._moxi(["loadout", "install"], timeout_s=5) == (0, "said", "")
    assert seen == [[sys.executable, "-P", "-m", "moxi", "loadout", "install"]]


def test_it_refuses_outside_a_cloud_session(capsys):
    assert cli.main(["setup"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("moxi cloud setup: runs only inside a Claude Code cloud "
                                   "session (CLAUDE_CODE_REMOTE is not true here)")


def test_a_whole_session_then_a_second_run(vm):
    lines = run(vm["project"])
    text = "\n".join(lines)
    assert lines[0].startswith("block: done (removed ")
    assert not vm["md"].exists() or block.START not in vm["md"].read_text()
    assert "project: done (acme/api, recorded)" in lines
    assert session.read().project == "acme/api"
    assert "attach: acme/api-memory (not attached)" in lines
    assert f"loadout: done (source {vm['loadout']})" in lines
    assert any(line.startswith("loadout: placed skill hello for claude") for line in lines)
    assert any(line.startswith("loadout global: done (loadout's managed mode placed ")
               for line in lines)
    assert f"read: {vm['loadout'] / 'global.md'}" in lines
    assert f"read: {vm['loadout'] / 'global.claude.md'}" in lines
    assert ("notes: skipped (no notes catalogue in this session; moxi cloud notes "
            "OWNER/NAME or URL brings an export in by its repo)") in lines
    assert ("memory: skipped (acme/api-memory is not attached; attach it, then run setup "
            "again)") in lines
    summary = lines[-1]
    assert summary.startswith("cloud: moxi ") and "cloud " in summary
    assert "project acme/api; 1 repo to attach" in summary
    assert f"script made {setup._script_made(session.Record(made='2026-12-08T10:00:00Z'))}" in summary
    assert "@" + str(vm["loadout"] / "global.md") in vm["md"].read_text()
    assert git("status", "--porcelain", cwd=vm["loadout"]) == b""
    # The memory clone attached, the second run picks it up.
    clone(home() / "api-memory", PROXY + "acme/api-memory")
    again = run(vm["project"])
    assert again[0].startswith("block: skipped (")
    assert "project: done (acme/api, as recorded)" in again
    assert not any(line.startswith("attach: ") for line in again)
    assert any(line.startswith("memory: ") and "not attached" not in line for line in again)
    assert again[-1].endswith("0 repos to attach")
    assert "loadout global: done" in "\n".join(again)
    assert text.count("read: ") == 2


def test_notes_opt_out_waits_for_the_watcher_and_records_the_choice(vm, monkeypatch):
    waited = []
    monkeypatch.setattr(watch, "start_background", lambda *a, **k: True)
    monkeypatch.setattr(watch, "wait_for_watcher",
                        lambda env=None, timeout_s=2.0: waited.append(timeout_s) or True)
    monkeypatch.setattr(watch, "doctor_lines", lambda env=None: [
        "notes watcher: running since now, watching 0 clones, 0 paths not pushed",
        "session-start hook: on (never fired in this VM)"])
    lines = []
    assert setup.run(cwd=str(vm["project"]), say=lines.append,
                     no_own_notes=True) == 0
    assert waited == [2.0]
    assert "notes: this project's own notes left out at launch" in lines
    assert session.read().no_own_notes is True
    assert "script made Record(" not in lines[-1]
    assert f"script made {setup._script_made(session.read())}" in lines[-1]


def test_the_mode_off_places_no_global_file(vm):
    (vm["loadout"] / "loadout.toml").write_text('[global]\nmode = "off"\n[user]\n'
                                                'skills = ["hello"]\n')
    lines = run(vm["project"])
    assert "loadout global: skipped (loadout's global mode is off)" in lines
    assert not any(line.startswith("read: ") for line in lines)


def test_no_project_without_one_clear_clone(vm):
    clone(home() / "web", PROXY + "acme/web")
    lines = run(vm["project"])
    found = next(line for line in lines if line.startswith("project: "))
    assert found.startswith("project: skipped (more than one attached clone could be the "
                            "project: ") and "acme/api" in found and "acme/web" in found
    assert session.read().project == ""
    assert any(line.startswith("memory: skipped (the session's project isn't known")
               for line in lines)
    assert lines[-1].endswith("project unknown; 0 repos to attach")


def test_an_unattached_loadout_repo_is_named(vm):
    write_config('loadout_repo = "acme/other-loadout"\n')
    lines = run(vm["project"])
    assert "attach: acme/other-loadout (not attached)" in lines
    assert ("loadout: skipped (acme/other-loadout is not attached; attach it, then run "
            "setup again)") in lines


def test_clones_are_found_by_origin(tmp_path):
    work = tmp_path / "work"
    clone(work / "api", "https://github.com/acme/api.git")
    clone(work / "plain")
    clone(work / "elsewhere", "https://user:" + "token@gitlab.example/acme/api.git")
    clone(work / "again", "git@github.com:acme/API.git")
    (work / "not-git").mkdir()
    found, skipped = clones.find(clones.roots(work / "api", tmp_path / "nohome"))
    assert [(c.repo, os.path.basename(c.path)) for c in found] == [("acme/api", "api")]
    why = {os.path.basename(s.path): s.why for s in skipped}
    assert why["plain"] == "it has no origin remote"
    assert "token" not in why["elsewhere"] and "gitlab.example/acme/api.git" in why["elsewhere"]


@pytest.mark.parametrize(("content", "rest", "found"), [
    (block.text(), "", True),
    ("mine\n" + block.text() + "also mine\n", "mine\nalso mine\n", True),
    ("mine\n", "mine\n", False),
    (block.START + "\nno end\n", block.START + "\nno end\n", False),
])
def test_the_block_comes_out(content, rest, found):
    assert block.without(content) == (rest, found)


def test_the_block_markers_are_not_loadouts():
    assert "moxi loadout" not in block.START and "moxi loadout" not in block.END
    assert block.START != block.END


# -- the guards line ---------------------------------------------------------------------------

def hook_state(**fields):
    from moxi import modules

    return modules.load("turns", interface=setup.TURNS_INTERFACE).api.CloudHook(**fields)


def test_the_guards_line_in_each_state():
    assert setup.guards_line(hook_state(is_placed=True, is_deciding=True, guards=5)) == (
        "guards: deciding here (5 guards)")
    assert setup.guards_line(hook_state(is_placed=True, is_deciding=True, guards=1)) == (
        "guards: deciding here (1 guard)")
    assert setup.guards_line(hook_state(
        is_placed=True, is_deciding=False, guards=5,
        why="turns.removal: guards.removal isn't what\nthe script set")) == (
        "guards: refusing only (turns.removal: guards.removal isn't what the script set). "
        "Claude Code asks as usual. Put the setting back, or print and paste the script "
        "again.")
    for state in (hook_state(is_placed=False, is_deciding=False, why="the hook isn't placed"),
                  None):
        assert setup.guards_line(state) == "guards: not placed; Claude Code asks as usual"


def test_the_guards_line_comes_before_the_last_and_never_fails(vm, monkeypatch):
    lines = run(vm["project"])
    assert lines[-2] == "guards: not placed; Claude Code asks as usual"
    from moxi import modules

    def broken(*, env=None):
        raise RuntimeError("the hook broke")

    api = modules.load("turns", interface=setup.TURNS_INTERFACE).api
    monkeypatch.setattr(api, "cloud_hook", broken)
    assert run(vm["project"])[-2] == "guards: not placed; Claude Code asks as usual"
    monkeypatch.setattr(setup, "_hook_state", lambda env: hook_state(
        is_placed=True, is_deciding=True, guards=3))
    assert run(vm["project"])[-2] == "guards: deciding here (3 guards)"


def test_the_guards_line_where_cloud_s_config_does_not_read(vm):
    write_config("modules = 3\n")
    lines = run(vm["project"])
    assert lines[-2] == "guards: not placed; Claude Code asks as usual"
    assert lines[-1].endswith("setup stopped at cloud's config")


def test_a_sessions_repo_gets_one_line_and_no_attach_line(vm):
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory", sessions_repo = "acme/api-sessions"'
                        ', sessions_folders = ["/home/you/api"], sessions_days = 30 }',
                        by="test")
    lines = run(vm["project"])
    assert ("past sessions: moxi cloud past-sessions lists this project's from the last 30 "
            "days") in lines
    assert not any("acme/api-sessions" in line for line in lines if line.startswith("attach"))
    assert lines[-1].endswith("1 repo to attach")


def test_without_a_sessions_repo_no_line_is_said(vm):
    lines = run(vm["project"])
    assert not any(line.startswith("past sessions") for line in lines)


def test_the_sessions_repo_is_a_data_repo():
    from moxi_cloud import gate, repos, settings

    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory", sessions_repo = "acme/api-sessions"'
                        ' }', by="test")
    assert "acme/api-sessions" in setup.data_repos(settings.read(), repos.rows())
    assert "acme/api-sessions" in gate.data_repos()
    assert setup.needed("acme/api", settings.read(), repos.rows()) == ("", "acme/api-memory")
