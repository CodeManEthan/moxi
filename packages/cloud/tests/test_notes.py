"""Interface 2, the session notes verb, the watcher prepare and the listener."""

from __future__ import annotations

import json
import os
import subprocess
import types

import pytest
from moxi import modules
from moxi.paths import Layout

from moxi_cloud import api, cli, listener, marker, watch

IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]


def git(*args, cwd):
    done = subprocess.run(["git", *IDENTITY, *args], cwd=cwd, check=True,
                          capture_output=True)
    return done.stdout.decode().strip()


def project(tmp_path, origin="https://github.com/acme/api.git"):
    root = tmp_path / "api"
    root.mkdir(parents=True, exist_ok=True)
    git("init", "-q", cwd=root)
    git("remote", "add", "origin", origin, cwd=root)
    return root


def stub_notes(monkeypatch, *, exports_list=(), exported=(), own=None, catalogue_rows=()):
    exp_api = types.SimpleNamespace(
        exports=lambda: list(exports_list),
        export_for=lambda root: own,
        export=lambda names, own_root=None, push=True, inline=False: list(exported),
        catalogue=lambda: list(catalogue_rows),
        root=lambda: "/nonexistent-notes",
        MARKER="moxi-notes-export.json", FORMAT=1)
    stub = types.SimpleNamespace(ok=True, reason="", state="present", api=exp_api)
    real = modules.load
    monkeypatch.setattr(modules, "load",
                        lambda name, **kw: stub if name == "notes" else real(name, **kw))
    monkeypatch.setattr(modules, "available", lambda name: True)
    return exp_api


def export_row(name, **kw):
    base = dict(name=name, folder=name, clone="", remote=None, repo="acme/api-notes",
                url=None, include_binaries=False, exclude=(), listed=True,
                made="2026-01-01T00:00:00Z", problem=None)
    base.update(kw)
    return types.SimpleNamespace(**base)


def exported_row(name, **kw):
    base = dict(name=name, own=False, state="done", repo="acme/api-notes", url=None,
                line=f"exported {name}: 1 files", files=1, left_out=(), commit="abc")
    base.update(kw)
    return types.SimpleNamespace(**base)


def test_notes_choices_without_notes(monkeypatch):
    real = modules.load
    absent = types.SimpleNamespace(ok=False, reason="x", state="absent", api=None)
    monkeypatch.setattr(modules, "load",
                        lambda name, **kw: absent if name == "notes" else real(name, **kw))
    found = api.notes_choices()
    assert not found.available and found.reason == "install notes to pick notes"
    assert found.choices == ()


def test_notes_choices_own_first_and_reasons(monkeypatch, tmp_path):
    own = export_row("api")
    other = export_row("web", repo=None, url=None, made=None)
    stub_notes(monkeypatch, exports_list=[other, own], own=own)
    found = api.notes_choices(root=project(tmp_path))
    assert found.available and found.choices[0].name == "api" and found.choices[0].own
    web = [c for c in found.choices if c.name == "web"][0]
    assert not web.pickable and web.reason == "never exported"


def test_start_refuses_unknown_pick(monkeypatch, tmp_path):
    stub_notes(monkeypatch, exports_list=[export_row("api")], own=None)
    found = api.start(root=project(tmp_path), notes=("nope",))
    assert found.refused and "no export named nope" in found.refused


def test_start_attaches_github_export_and_picks(monkeypatch, tmp_path):
    own = export_row("api", repo="acme/api-notes")
    pick = export_row("web", repo="acme/web-notes")
    stub_notes(monkeypatch, exports_list=[own, pick],
               exported=[exported_row("api", own=True),
                         exported_row("web", repo="acme/web-notes")], own=own)
    found = api.start(root=project(tmp_path), notes=("web",))
    assert found.ok and found.data_repos[-2:] == ("acme/api-notes", "acme/web-notes")
    assert [g.given for g in found.notes] == ["attached", "attached"]


def test_start_no_own_notes_task_line(monkeypatch, tmp_path):
    own = export_row("api")
    stub_notes(monkeypatch, exports_list=[own],
               exported=[exported_row("api", own=True)], own=own)
    found = api.start(root=project(tmp_path), task="do it", own_notes=False)
    assert found.ok and found.notes[0].given == "left-out"
    from urllib.parse import unquote
    assert "moxi cloud setup --no-own-notes" in unquote(found.link)


def test_marker_read_and_format():
    assert marker.FORMAT == 1 and marker.MARKER == "moxi-notes-export.json"


def test_listener_noop_outside_cloud(monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    event = types.SimpleNamespace(env={}, source="startup")
    assert listener.ready(event) is None


def test_watch_refuses_outside_cloud(capsys):
    assert cli.main(["watch"]) == 1


def test_notes_verb_refuses_outside_cloud(capsys):
    assert cli.main(["notes"]) == 1


def test_watch_once_pushes_to_session_branch(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    bare = tmp_path / "bare.git"
    git("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    clone = tmp_path / "exp"
    git("clone", "-q", str(bare), str(clone), cwd=tmp_path)
    (clone / "notes").mkdir()
    (clone / "notes" / "a.md").write_text("hello\n")
    (clone / "moxi-notes-export.json").write_text(json.dumps({
        "format": 1, "name": "api", "made": "2026-01-01T00:00:00Z", "source": "x",
        "files": 1, "left_out": 0, "include_binaries": False,
        "catalogue": [{"name": "api", "repo": None, "url": None, "project": "acme/api",
                       "made": "2026-01-01T00:00:00Z"}]}))
    git("add", "-A", cwd=clone)
    git("commit", "-qm", "export", cwd=clone)
    git("push", "-q", "origin", "main", cwd=clone)
    (clone / "notes" / "b.md").write_text("session note\n")
    state = watch.one_pass(cwd=str(clone))
    assert state["watching"] == 1
    remote = subprocess.run(["git", "ls-remote", str(bare)], capture_output=True,
                            text=True).stdout
    assert "notes-cloud/" in remote


def test_cli_start_notes_flags(monkeypatch, tmp_path):
    # --notes parsing reaches api.start (refused here as unknown in the real notes)
    monkeypatch.chdir(project(tmp_path))
    code = cli.main(["start", "--notes", "a,b", "--notes", "c"])
    assert code == 1  # refused: unknown / never exported with the real notes rows
