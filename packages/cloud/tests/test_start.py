"""`api.start` and `moxi cloud start` with the link: the refusals, the project, the loadout
check against a real remote, memory's export, the notes line and the link."""

from __future__ import annotations

import os
import subprocess
import types
from urllib.parse import parse_qs, urlsplit

import pytest
from moxi import config, modules
from moxi.paths import Layout

from moxi_cloud import api, cli, session
from moxi_cloud import start as start_mod

IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]


def git(*args, cwd):
    done = subprocess.run(["git", *IDENTITY, *args], cwd=cwd, check=True,
                          capture_output=True)
    return done.stdout.decode().strip()


def write_config(text):
    path = Layout("cloud").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def project(tmp_path, origin="https://github.com/acme/api.git"):
    root = tmp_path / "api"
    (root / "src").mkdir(parents=True)
    git("init", "-q", cwd=root)
    if origin:
        git("remote", "add", "origin", origin, cwd=root)
    return root


@pytest.fixture
def loadout(tmp_path):
    """loadout's folder, a clone whose GitHub origin is a bare repo here, pushed."""
    bare = tmp_path / "loadout.git"
    git("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    loadout_dir = tmp_path / "loadout"
    loadout_dir.mkdir()
    git("init", "-q", "-b", "main", cwd=loadout_dir)
    git("config", f"url.{bare}.insteadOf", "https://github.com/acme/loadout.git",
        cwd=loadout_dir)
    git("remote", "add", "origin", "https://github.com/acme/loadout.git", cwd=loadout_dir)
    (loadout_dir / "loadout.toml").write_text("[user]\n")
    git("add", "-A", cwd=loadout_dir)
    git("commit", "-qm", "first", cwd=loadout_dir)
    git("push", "-q", "origin", "main", cwd=loadout_dir)
    config.set_value("loadout", "source", str(loadout_dir), by="test")
    write_config('loadout_repo = "acme/loadout"\n')
    return types.SimpleNamespace(loadout_dir=loadout_dir, bare=bare)


def by_piece(started, piece):
    return [line for line in started.lines if line.piece == piece]


def test_it_refuses_inside_a_cloud_session(tmp_path, monkeypatch):
    monkeypatch.setenv(session.REMOTE_ENV, "true")
    found = api.start(root=project(tmp_path))
    assert not found.ok and found.code == 1 and "not in a cloud session" in found.refused


@pytest.mark.parametrize(("kw", "words"), [
    ({"how": "tmux"}, "it is link or cli"),
    ({}, "not neither"),
    ({"key": "api", "root": "."}, "not both"),
])
def test_it_refuses_bad_arguments(kw, words):
    found = api.start(**kw)
    assert found.refused.endswith(words) and found.project is None and found.how == "link"


def test_it_refuses_a_path_outside_git(tmp_path):
    assert "is in no git work tree" in api.start(root=tmp_path).refused


def test_it_refuses_an_origin_that_is_not_github(tmp_path):
    found = api.start(root=project(tmp_path, "https://gitlab.example/acme/api.git"))
    assert "https://gitlab.example/acme/api.git" in found.refused
    assert "names no GitHub repo" in found.refused and "git@github.com:" in found.refused
    assert "has no origin remote" in api.start(root=project(tmp_path / "b", None)).refused


@pytest.mark.skipif(os.name == "nt", reason="the stand-in ssh is a shell script")
def test_an_origin_through_an_ssh_alias_names_the_repo_its_host_leads_to(
        tmp_path, monkeypatch, capsys):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "ssh"
    fake.write_text('#!/bin/sh\ncase "$2" in work-gh) h=ssh.github.com ;; *) h="$2" ;; esac\n'
                    'printf "user git\\nhostname %s\\nport 443\\n" "$h"\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    found = api.start(root=project(tmp_path / "a", "work-gh:acme/api.git"))
    assert found.ok and found.project == "acme/api"
    assert found.link.startswith("https://claude.ai/code?repositories=acme/api")
    monkeypatch.chdir(project(tmp_path / "b", "ssh://git@work-gh/acme/web.git") / "src")
    assert cli.main(["start"]) == 0
    assert "repositories=acme/web" in capsys.readouterr().out.splitlines()[-1]
    found = api.start(root=project(tmp_path / "c", "elsewhere:acme/api.git"))
    assert "names no GitHub repo" in found.refused and "ssh.github.com" in found.refused


def test_a_key_needs_projects(monkeypatch):
    monkeypatch.setattr(modules, "available", lambda name: name != "projects")
    found = api.start(key="api")
    assert "install projects, or run start in the project's checkout" in found.refused


def test_a_key_names_the_root_through_projects(tmp_path, monkeypatch, loadout):
    root = project(tmp_path)

    class ProjectsError(Exception):
        pass

    def get(key):
        if key != "api":
            raise ProjectsError(f"no project has the key {key}")
        return types.SimpleNamespace(root=str(root / "src"))

    stub = types.SimpleNamespace(ok=True, reason="", api=types.SimpleNamespace(
        get=get, ProjectsError=ProjectsError))
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: stub if name == "projects"
                        else real(name, **kw))
    assert api.start(key="api").project == "acme/api"
    assert api.start(key="web").refused == "no project has the key web"


def test_the_link_with_a_current_loadout(tmp_path, loadout):
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory", environment = "env 1" }',
                        by="test")
    found = api.start(root=project(tmp_path) / "src", task="fix the build & ship")
    assert found.ok and found.code == 0 and found.refused is None
    assert found.project == "acme/api"
    assert found.data_repos == ("acme/loadout", "acme/api-memory")
    [check] = by_piece(found, "loadout")
    assert check.state == "done" and check.text.startswith("loadout: current (")
    memory = by_piece(found, "memory export")
    if os.name == "nt":
        assert [line.text for line in memory] == [
            "memory export: skipped (moxi cloud start leaves this step out on Windows)"]
    else:
        assert memory and memory[-1].state in ("done", "warning")
    notes = by_piece(found, "notes")
    assert [(line.state, line.text) for line in notes] == [
        ("skipped", "notes: skipped (this project has no notes export; moxi config set "
                    "notes exports.<key> ...)")]
    parts = urlsplit(found.link)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://claude.ai/code"
    assert "repositories=acme/api,acme/loadout,acme/api-memory" in parts.query
    assert parse_qs(parts.query) == {
        "repositories": ["acme/api,acme/loadout,acme/api-memory"],
        "environment": ["env 1"], "prompt": ["fix the build & ship"]}


def test_a_project_without_a_row(tmp_path, loadout):
    found = api.start(root=project(tmp_path))
    assert found.data_repos == ("acme/loadout",)
    assert found.link == "https://claude.ai/code?repositories=acme/api,acme/loadout"
    [memory] = by_piece(found, "memory export")
    assert memory.state == "skipped" and "sets a memory_repo" in memory.text


def test_an_unpushed_and_dirty_loadout_gets_the_fix(tmp_path, loadout):
    (loadout.loadout_dir / "loadout.toml").write_text("[user]\nskills = []\n")
    git("commit", "-qam", "second", cwd=loadout.loadout_dir)
    (loadout.loadout_dir / "loadout.toml").write_text("[user]\nskills = [\"x\"]\n")
    lines = by_piece(api.start(root=project(tmp_path)), "loadout")
    assert [line.state for line in lines] == ["warning", "warning"]
    assert "has uncommitted changes" in lines[0].text and "fix: " in lines[0].text
    assert "has commits acme/loadout main lacks on GitHub" in lines[1].text


def test_a_failed_read_of_the_remote_is_not_checked(tmp_path, loadout):
    # Moved, not removed: git writes its objects read-only, and Windows refuses to delete a
    # read-only file.
    loadout.bare.rename(tmp_path / "moved.git")
    found = api.start(root=project(tmp_path))
    assert found.ok
    [line] = by_piece(found, "loadout")
    assert line.state == "not-checked" and line.text.startswith("loadout: not checked: ")


def test_a_loadout_clone_with_no_remote_for_the_repo(tmp_path, loadout):
    git("remote", "remove", "origin", cwd=loadout.loadout_dir)
    [line] = by_piece(api.start(root=project(tmp_path)), "loadout")
    assert line.state == "warning" and "has no remote for acme/loadout" in line.text


def test_no_loadout_repo_is_a_warning(tmp_path):
    [line] = by_piece(api.start(root=project(tmp_path)), "loadout")
    assert line.state == "warning" and "loadout_repo is not set" in line.text


@pytest.mark.parametrize(("enabled", "words"), [
    (True, "moxi loadout push"),
    (False, "loadout's push is off: repo is not installed; no secrets scan checks a git "
            "push"),
])
def test_the_fix_follows_loadouts_push(monkeypatch, enabled, words):
    state = types.SimpleNamespace(enabled=enabled, why=None if enabled else
                                  "repo is not installed")
    stub = types.SimpleNamespace(ok=True, reason="", state="present",
                                 api=types.SimpleNamespace(push_state=lambda: state))
    monkeypatch.setattr(modules, "load", lambda name, **kw: stub)
    fix = start_mod._push_fix("/work/loadout", "origin", "main")
    assert words in fix
    if not enabled:
        assert fix.startswith("commit, then git -C /work/loadout push origin HEAD:main")


def test_memory_is_skipped_on_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(start_mod.os, "name", "nt")
    found = start_mod.Found(repo="acme/api", root=str(tmp_path), cloud=None,
                            row=types.SimpleNamespace(memory_repo="acme/api-memory"))
    [line] = start_mod.export_memory(found)
    assert line.text == ("memory export: skipped (moxi cloud start leaves this step out on "
                         "Windows)")


def test_a_failed_export_goes_on(tmp_path, monkeypatch):
    done = types.SimpleNamespace(ok=False, lines=("memory export: refused: no folder",))
    stub = types.SimpleNamespace(ok=True, reason="", api=types.SimpleNamespace(
        export=lambda root: done))
    monkeypatch.setattr(modules, "available", lambda name: True)
    monkeypatch.setattr(modules, "load", lambda name, **kw: stub)
    found = start_mod.Found(repo="acme/api", root=str(tmp_path), cloud=None,
                            row=types.SimpleNamespace(memory_repo="acme/api-memory"))
    with monkeypatch.context() as patch:
        # Windows skips the export before memory is asked; this test is of what follows.
        patch.setattr(start_mod.os, "name", "posix")
        lines = start_mod.export_memory(found)
    assert [line.state for line in lines] == ["warning", "warning"]
    assert lines[0].text == "memory export: refused: no folder"


def test_an_export_refusal_is_carried_and_the_start_goes_on(tmp_path, loadout,
                                                             monkeypatch):
    """The same shape as any other export refusal: the line is in the start, and the
    start still returns its link."""
    import json

    root = project(tmp_path)
    bare = tmp_path / "mem.git"
    git("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    clone = tmp_path / "mem"
    git("clone", "-q", str(bare), str(clone), cwd=tmp_path)
    git("checkout", "-q", "-b", "main", cwd=clone)
    git("remote", "set-url", "origin", "https://example.invalid/acme/api-memory.git",
        cwd=clone)
    mem = Layout("memory").config_file()
    mem.parent.mkdir(parents=True, exist_ok=True)
    key = os.path.realpath(root)
    mem.write_text("[export.dirs]\n"
                   f"{json.dumps(key)} = {json.dumps(os.path.realpath(clone))}\n")
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory" }', by="test")
    monkeypatch.setattr("moxi_repo.api.reads_anonymously", lambda url: True)
    found = api.start(root=root / "src")
    assert found.ok and found.refused is None and found.link
    memory = by_piece(found, "memory export")
    if os.name == "nt":
        assert [line.text for line in memory] == [
            "memory export: skipped (moxi cloud start leaves this step out on Windows)"]
        return
    assert [line.state for line in memory] == ["warning", "warning"]
    assert "reads with no credentials" in memory[0].text
    assert "https://example.invalid/acme/api-memory" in memory[0].text
    assert memory[1].text == ("memory export: the session gets the last pushed export")
    assert not (clone / "export.json").exists()


def test_cli_prints_the_lines_and_the_link(tmp_path, loadout, monkeypatch, capsys):
    monkeypatch.chdir(project(tmp_path) / "src")
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    assert cli.main(["start", "--task", "go", "--open"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-1] == "https://claude.ai/code?repositories=acme/api,acme/loadout&prompt=go"
    assert any(line.startswith("loadout: current (") for line in out)
    assert opened == [out[-1]]


def test_cli_refusal_exits_1(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["start"]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err.startswith("moxi cloud start: ")


def test_cli_takes_the_cli_flag(capsys):
    assert cli.main(["start", "--cli"]) == 1
    assert "--cli needs --task" in capsys.readouterr().err


# -- the trigger gate on start's own task ------------------------------------------

LINE = "round acme/gate   stage B2   flow full"


def gated(monkeypatch, *, round_on=True, agent=True):
    """cloud's round switch set, the agent test stood in for, and B2 of acme/gate an open
    build in acme/api."""
    from moxi_cloud import gate

    write_config(f"[triggers_guard]\nround = {str(round_on).lower()}\n")
    monkeypatch.setattr(start_mod, "under_agent", lambda: agent)

    def stage_build(round_name, stage_id):
        return {"state": "empty", "why": "nothing yet", "repo": "api",
                "origin": "git@github.com:acme/api.git", "origin_why": None,
                "lead": "gate-lead"}

    monkeypatch.setattr(gate, "stage_reader", lambda: (stage_build, ""))


def gate_records(name):
    import json

    from moxi_cloud import gate

    path = gate.state_dir() / name
    return [json.loads(line) for line in path.read_text().splitlines()] \
        if path.exists() else []


def test_an_agents_build_with_no_line_is_refused(tmp_path, monkeypatch):
    gated(monkeypatch)
    found = api.start(root=project(tmp_path), task="fix the parser")
    assert not found.ok and found.code == 1 and found.project == "acme/api"
    assert found.refused.startswith("refused (cloud.triggers): ")
    assert "acme/api" in found.refused and found.link is None
    assert [r["via"] for r in gate_records("refusals.jsonl")] == ["start"]


def test_an_agents_commissioned_build_is_admitted(tmp_path, monkeypatch):
    gated(monkeypatch)
    found = api.start(root=project(tmp_path), task=f"{LINE}\nbuild the parser")
    assert found.ok and found.refused is None and found.link
    [one] = gate_records("admitted.jsonl")
    assert (one["via"], one["round"], one["stage"], one["lead"]) == (
        "start", "acme/gate", "B2", "gate-lead")


@pytest.mark.parametrize(("round_on", "agent", "task"), [
    (False, True, "fix the parser"),
    (True, False, "fix the parser"),
    (True, True, None),
])
def test_start_is_not_judged_off_a_switch_an_agent_or_a_task(tmp_path, monkeypatch,
                                                             round_on, agent, task):
    gated(monkeypatch, round_on=round_on, agent=agent)
    found = api.start(root=project(tmp_path), task=task)
    assert found.ok and found.refused is None
    assert gate_records("refusals.jsonl") == []


def test_a_broken_gate_refuses_naming_the_doctor(tmp_path, monkeypatch):
    from moxi_cloud import gate

    gated(monkeypatch)

    def broken():
        raise RuntimeError("rounds blew up")

    monkeypatch.setattr(gate, "stage_reader", broken)
    found = api.start(root=project(tmp_path), task="fix the parser")
    assert "rounds blew up" in found.refused and "moxi doctor cloud" in found.refused


def test_cli_prints_the_gates_refusal_and_exits_1(tmp_path, monkeypatch, capsys):
    gated(monkeypatch)
    monkeypatch.chdir(project(tmp_path) / "src")
    assert cli.main(["start", "--task", "fix the parser"]) == 1
    captured = capsys.readouterr()
    assert "refused (cloud.triggers): " in captured.err and captured.out == ""


def test_the_sessions_repo_is_not_in_the_link(tmp_path, loadout):
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory", sessions_repo = "acme/api-sessions"'
                        ', sessions_folders = ["/home/you/api"] }', by="test")
    found = api.start(root=project(tmp_path) / "src")
    assert found.ok and found.data_repos == ("acme/loadout", "acme/api-memory")
    assert "acme/api-sessions" not in found.link
