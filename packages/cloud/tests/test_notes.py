"""Interface 2, the session notes verb, the watcher prepare and the listener."""

from __future__ import annotations

import datetime
import json
import os
import random
import signal
import string
import subprocess
import types

import pytest
from moxi import modules
from moxi.paths import Layout

from moxi_cloud import api, cli, listener, listeners, marker, notessession, notesverb
from moxi_cloud import session, setup, watch

IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]


def git(*args, cwd):
    done = subprocess.run(["git", *IDENTITY, *args], cwd=cwd, check=True,
                          capture_output=True)
    return done.stdout.decode().strip()


def marker_text(name="api", *, project_name="acme/api"):
    return json.dumps({
        "format": 1, "name": name, "made": "2026-01-01T00:00:00Z", "source": "x",
        "files": 1, "left_out": 0, "include_binaries": False,
        "catalogue": [{"name": name, "repo": None, "url": None,
                       "project": project_name, "made": "2026-01-01T00:00:00Z"}]})


def export_remote(tmp_path, name="api"):
    bare = tmp_path / f"{name}.git"
    git("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    clone = tmp_path / f"{name}-source"
    git("clone", "-q", str(bare), str(clone), cwd=tmp_path)
    (clone / "notes").mkdir()
    (clone / "notes" / "a.md").write_text("hello\n")
    (clone / marker.MARKER).write_text(marker_text(name))
    git("add", "-A", cwd=clone)
    git("commit", "-qm", "export", cwd=clone)
    git("push", "-q", "origin", "main", cwd=clone)
    return bare, clone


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


def test_task_line_has_the_opt_out_and_own_server_pull(monkeypatch, tmp_path):
    own = export_row("api")
    pick = export_row("web", repo=None, url="https://git.example/web-notes.git")
    stub_notes(monkeypatch, exports_list=[own, pick], own=own,
               exported=[exported_row("api", own=True),
                         exported_row("web", repo=None,
                                      url="https://git.example/web-notes.git")])
    found = api.start(root=project(tmp_path), notes=("web",), own_notes=False)
    from urllib.parse import unquote
    task = unquote(found.link)
    assert ("Run moxi cloud setup --no-own-notes: this session leaves its project's "
            "notes out. After moxi cloud setup, run: moxi cloud notes web") in task


def test_start_refuses_the_notes_repo(monkeypatch, tmp_path):
    root = project(tmp_path)
    notes_api = stub_notes(monkeypatch, exports_list=[export_row("api")])
    notes_api.root = lambda: str(root)
    found = api.start(root=root)
    assert found.refused.startswith("refused: ")
    assert "a cloud session there would get every note" in found.refused


def test_marker_read_and_format():
    assert marker.FORMAT == 1 and marker.MARKER == "moxi-notes-export.json"


def test_listener_noop_outside_cloud(monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    event = types.SimpleNamespace(env={}, source="startup")
    assert listener.ready(event) is None


def test_turns_registration_keeps_the_ledger_and_notes_rows():
    assert listeners.LISTENERS == (
        (("after-tool",), "moxi_cloud.ledger:on_tool",
         {"tools": [listeners.LEDGER_TOOL]}),
        (("ready", "turn"), "moxi_cloud.listener:ready"),
    )


def test_watch_refuses_outside_cloud(capsys):
    assert cli.main(["watch"]) == 1


def test_watch_cli_starts_the_background_watcher(monkeypatch, capsys):
    monkeypatch.setenv(session.REMOTE_ENV, "true")
    started = []
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: False)
    monkeypatch.setattr(watch, "run_loop",
                        lambda *args, **kwargs: pytest.fail("bare watch ran the loop"))
    monkeypatch.setattr(
        watch, "start_background",
        lambda env=None, starter="setup", cwd=None: started.append(starter) or True)
    assert cli.main(["watch"]) == 0
    assert started == ["watch"]
    assert capsys.readouterr().out == "notes watcher: started\n"


def test_setup_notes_and_hook_start_through_the_watch_parser(monkeypatch, tmp_path):
    monkeypatch.setenv(session.REMOTE_ENV, "true")
    starters = []
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: False)
    monkeypatch.setattr(
        watch, "run_loop",
        lambda env=None, starter="script": starters.append(starter) or 0)

    def popen(argv, **kwargs):
        assert argv[1:6] == ["-P", "-m", "moxi", "cloud", "watch"]
        assert cli.main(argv[5:]) == 0
        return types.SimpleNamespace()

    monkeypatch.setattr(watch.subprocess, "Popen", popen)
    monkeypatch.setattr(watch, "wait_for_watcher", lambda env=None, timeout_s=2.0: True)
    monkeypatch.setattr(watch, "doctor_lines", lambda env=None: [])
    monkeypatch.setattr(watch, "record_hook", lambda env=None, source="": None)
    monkeypatch.setattr(notessession, "cleanup_staging", lambda env=None: None)
    monkeypatch.setattr(notessession, "find_present", lambda cwd=None, env=None: [])
    monkeypatch.setattr(notessession, "catalogue", lambda markers, env=None: ([], ""))

    env = dict(os.environ)
    lines = []
    setup._notes(lines.append, types.SimpleNamespace(repo=None), session.Record(), env,
                 str(tmp_path), no_own_notes=False)
    assert cli.main(["notes"]) == 0
    listener.ready(types.SimpleNamespace(env=env, source="startup"))
    assert starters == ["setup", "notes", "hook"]


def test_notes_verb_refuses_outside_cloud(capsys):
    assert cli.main(["notes"]) == 1


def test_watch_once_pushes_to_session_branch(tmp_path, monkeypatch):
    # git has just written the clone's index, and a pass by hand waits that second out.
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    bare, clone = export_remote(tmp_path)
    rng = random.Random(7)
    old_token = "".join(("AK", "IA", "".join(rng.choice(string.ascii_uppercase
                                                          + string.digits)
                                                for _ in range(16))))
    new_token = "".join(("gh", "p_", "".join(rng.choice(string.ascii_letters
                                                          + string.digits)
                                                for _ in range(36))))
    (clone / "notes" / "a.md").write_text(f"token = {old_token}\n")
    git("add", "notes/a.md", cwd=clone)
    git("commit", "-qm", "tip credential", cwd=clone)
    git("push", "-q", "origin", "main", cwd=clone)
    (clone / "notes" / "a.md").write_text(f"token = {old_token}\nmore\n")
    (clone / "notes" / "b.md").write_text(f"token = {new_token}\n")
    state = watch.one_pass(cwd=str(clone))
    assert state["watching"] == 1
    held, = state["clones"][os.path.realpath(clone)]["held"]
    assert (held["path"], held["rule"]) == ("notes/b.md", "dropped: credentials/github-pat")
    assert git("log", "-1", "--format=%s", "--branches=notes-cloud/*",
               cwd=clone).startswith("notes: 1 paths ")
    assert (clone / "notes" / "b.md").exists()
    remote = subprocess.run(["git", "ls-remote", str(bare)], capture_output=True,
                            text=True).stdout
    assert "notes-cloud/" in remote


def test_a_second_url_pull_keeps_the_placed_clone_and_its_note(tmp_path):
    bare, _ = export_remote(tmp_path)
    state, path, _ = notessession.place_clone("work", str(bare))
    assert state == "cloned"
    note = os.path.join(path, "notes", "from-session.md")
    with open(note, "w", encoding="utf-8") as fh:
        fh.write("keep me\n")
    again, again_path, _ = notessession.place_clone("work", str(bare))
    assert (again, again_path) == ("placed", path)
    assert open(note, encoding="utf-8").read() == "keep me\n"


def test_place_clone_refuses_an_occupied_destination(tmp_path):
    bare, _ = export_remote(tmp_path, name="work")
    occupied = notessession.notes_dir() / "work"
    occupied.mkdir(parents=True)
    sentinel = occupied / "mine.md"
    sentinel.write_text("keep me\n")
    state, path, line = notessession.place_clone("work", str(bare))
    assert (state, path) == ("occupied", str(occupied))
    assert line.endswith("it was left unchanged")
    assert sentinel.read_text() == "keep me\n"


def test_a_staging_run_holds_its_dir_and_cleanup_leaves_it(monkeypatch):
    from moxi import files

    stage = notessession.staging_dir() / "one"
    stage.mkdir(parents=True)
    with files.lock(stage / "held", timeout_s=0):
        notessession.cleanup_staging()
        assert stage.exists()

    seen = []

    def failed(argv, **_):
        target = os.path.dirname(argv[-1])
        seen.append(os.path.exists(os.path.join(target, "held")))
        return types.SimpleNamespace(ok=False, line=lambda: "no")

    monkeypatch.setattr(notessession.git, "run", failed)
    assert notessession.place_clone("two", "https://git.example/two.git")[0] == \
        "clone-failed"
    assert seen == [True]


def test_discover_skips_another_users_clone_and_the_session_project(monkeypatch):
    item = notessession.Present("api", "/work/api", marker.Marker("api", "2026-01-01"),
                               "acme/api", "https://github.com/acme/api.git")
    monkeypatch.setattr(notessession, "find_present", lambda *a, **k: [item])
    monkeypatch.setattr(watch, "_is_data_repo", lambda *a, **k: False)
    monkeypatch.setattr(session, "read", lambda env=None: session.Record(project=""))
    monkeypatch.setattr(watch, "_owned_by_watcher", lambda path: False)
    found, skipped = watch._discovery()
    skip = skipped[os.path.realpath("/work/api")]
    assert found == [] and skip["reason"] == "clone owned by another user"
    assert skip["unsaved"] is True

    monkeypatch.setattr(watch, "_owned_by_watcher", lambda path: True)
    monkeypatch.setattr(session, "read",
                        lambda env=None: session.Record(project="acme/api"))
    found, skipped = watch._discovery()
    assert found == []
    skip = skipped[os.path.realpath("/work/api")]
    assert skip["reason"] == "the session project clone is never watched"
    assert "unsaved" not in skip


def test_settling_waits_for_stillness_or_the_first_seen_bound(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(watch, "time", types.SimpleNamespace(time=lambda: now[0]))

    def ready(at, changed_at, **more):
        now[0] = at
        return bool(watch._is_ready({"changed_at": changed_at, "unsaved_since": 100, **more}))

    assert [ready(at, 100) for at in (100, 114, 115)] == [False, False, True]
    assert [ready(at, 130) for at in (144, 145)] == [False, True]
    assert ready(100, 100, at_once=True)
    # A clock set back holds nothing up.
    assert ready(50, 100)


@pytest.mark.skipif(not hasattr(signal, "setitimer"),
                    reason="setitimer is not available on this system")
def test_shutdown_pass_uses_the_thirty_second_bound(monkeypatch):
    calls = []
    monkeypatch.setattr(watch.signal, "signal",
                        lambda sig, fn: calls.append(("signal", sig, fn)) or "old")
    monkeypatch.setattr(watch.signal, "setitimer",
                        lambda which, value: calls.append(("timer", which, value)))
    monkeypatch.setattr(watch, "one_pass", lambda *a, **k: calls.append(("pass",)))
    watch._stop_pass({}, "test")
    assert ("timer", watch.signal.ITIMER_REAL, watch.STOP_PASS_TIMEOUT_S) in calls
    assert ("timer", watch.signal.ITIMER_REAL, 0) in calls
    assert ("pass",) in calls


def test_shutdown_pass_without_an_alarm_runs_once_and_swallows_a_fault(monkeypatch):
    calls = []
    monkeypatch.delattr(watch.signal, "SIGALRM", raising=False)
    monkeypatch.delattr(watch.signal, "setitimer", raising=False)
    monkeypatch.setattr(
        watch.signal, "signal",
        lambda *args: pytest.fail("set a signal handler without an alarm"))

    def fail(*args, **kwargs):
        calls.append((args, kwargs))
        raise RuntimeError("broken")

    monkeypatch.setattr(watch, "one_pass", fail)
    watch._stop_pass({}, "test")
    assert calls == [(({},), {"cwd": None, "starter": "test", "last": True})]


def test_a_discovery_fault_is_recorded_and_the_loop_reaches_shutdown(monkeypatch,
                                                                      tmp_path):
    env = {session.REMOTE_ENV: "true", "MOXI_HOME": str(tmp_path / "moxi")}
    handlers = {}
    monkeypatch.setattr(watch.signal, "signal",
                        lambda sig, fn: handlers.setdefault(sig, fn))
    monkeypatch.setattr(watch, "one_pass",
                        lambda env=None, **kwargs: (_ for _ in ()).throw(RuntimeError("broken")))
    monkeypatch.setattr(watch, "_stop_pass", lambda env, starter, cwd: None)
    monkeypatch.setattr(watch.time, "sleep",
                        lambda seconds: handlers[watch.signal.SIGTERM]())
    assert watch.run_loop(env, starter="test") == 0
    assert watch.read_state(env)["last_error"] == "RuntimeError: broken"


def test_the_watcher_uses_only_posix_names_the_system_has(monkeypatch, tmp_path):
    clone = tmp_path / "clone"
    clone.mkdir()
    monkeypatch.delattr(watch.os, "getuid", raising=False)
    assert watch._owned_by_watcher(str(clone))

    monkeypatch.delattr(watch.signal, "SIGHUP", raising=False)
    env = {session.REMOTE_ENV: "true", "MOXI_HOME": str(tmp_path / "moxi")}
    handlers = {}
    stopped = []
    monkeypatch.setattr(watch.signal, "signal",
                        lambda sig, fn: handlers.setdefault(sig, fn))
    monkeypatch.setattr(watch, "one_pass",
                        lambda env=None, **kwargs: (_ for _ in ()).throw(RuntimeError("broken")))
    monkeypatch.setattr(watch, "_stop_pass",
                        lambda env, starter, cwd: stopped.append(starter))
    monkeypatch.setattr(watch.time, "sleep",
                        lambda seconds: handlers[watch.signal.SIGTERM]())
    assert watch.run_loop(env, starter="test") == 0
    assert set(handlers) == {watch.signal.SIGTERM, watch.signal.SIGINT}
    assert stopped == ["test"]


def test_only_the_loop_pid_identity_can_be_stopped(monkeypatch):
    watch._write_state(None, {"watching": 0})
    assert not (Layout("cloud").state_dir() / watch.PID_FILE).exists()
    pid_file = Layout("cloud").state_dir() / watch.PID_FILE
    pid_file.write_text(json.dumps({"pid": 1234, "started": 10.0}))
    monkeypatch.setattr("moxi.proc.alive", lambda ident: False)
    monkeypatch.setattr(watch.os, "kill", lambda *a: pytest.fail("signalled a reused pid"))
    assert watch.stop_watcher() is False


def test_run_once_refuses_while_the_watcher_holds_the_lock(monkeypatch):
    from moxi import files

    monkeypatch.setattr(watch, "one_pass",
                        lambda *args, **kwargs: pytest.fail("ran while locked"))
    lock = watch.lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    with files.lock(lock, timeout_s=0):
        assert watch.run_once() is False


def test_wait_for_watcher_stops_at_the_first_running_probe(monkeypatch):
    probes = iter((False, True))
    sleeps = []
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: next(probes))
    monkeypatch.setattr(watch.time, "sleep", sleeps.append)
    assert watch.wait_for_watcher(timeout_s=1.0) is True
    assert sleeps == [0.05]


def test_one_pass_keeps_the_first_push_error_time(tmp_path, monkeypatch):
    _, clone = export_remote(tmp_path)
    (clone / "notes" / "b.md").write_text("new\n")
    refusals = iter(("denied", "denied for another reason"))
    repo_api = types.SimpleNamespace(
        Spec=lambda **kwargs: kwargs,
        commit=lambda spec, wait_s: types.SimpleNamespace(
            status="committed", left=(), pushed=(), pushed_part=(),
            push_error=next(refusals)))
    monkeypatch.setattr(watch, "_repo_api", lambda: repo_api)
    ticks = iter(datetime.datetime(2026, 1, 1, 0, minute, tzinfo=datetime.UTC)
                 for minute in range(60))

    class Clock(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return next(ticks)

    monkeypatch.setattr(watch, "datetime",
                        types.SimpleNamespace(datetime=Clock, UTC=datetime.UTC))
    # No id is written first: the first pass makes it, and the second must find it.
    first = watch.one_pass(cwd=str(clone))
    second = watch.one_pass(cwd=str(clone))
    first, second = (state["clones"][os.path.realpath(clone)] for state in (first, second))
    assert first["push_error"] == "denied"
    assert second["push_error"] == "denied for another reason"
    assert first["push_error_since"].startswith("2026-01-01T00:")
    assert second["push_error_since"] == first["push_error_since"]
    assert first["id"] == second["id"]


def test_notes_json_is_only_objects_and_present_own_is_marked(tmp_path, monkeypatch):
    monkeypatch.setenv(session.REMOTE_ENV, "true")
    bare, _ = export_remote(tmp_path)
    state, placed, _ = notessession.place_clone("api", str(bare))
    assert state == "cloned"
    session.path().parent.mkdir(parents=True, exist_ok=True)
    session.path().write_text('project = "acme/api"\n')
    monkeypatch.setattr(watch, "start_background", lambda *a, **k: False)
    lines = []
    args = types.SimpleNamespace(names=["api"], json=True)
    assert notesverb.run(args, cwd=placed, say=lines.append) == 0
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["state"] == "placed" and "(this project's own)" in row["line"]


def test_owner_name_attached_without_a_marker_is_not_an_export(tmp_path, monkeypatch):
    monkeypatch.setenv(session.REMOTE_ENV, "true")
    attached = project(tmp_path)
    monkeypatch.setattr(watch, "start_background", lambda *a, **k: False)
    lines = []
    args = types.SimpleNamespace(names=["acme/api"], json=False)
    assert notesverb.run(args, cwd=attached, say=lines.append) == 3
    assert lines == ["notes: acme/api is not a notes export"]


def test_hook_check_uses_turns_interface_two_and_preserves_the_source(monkeypatch):
    asked = []
    launched = []
    turns = types.SimpleNamespace(launch_additions=lambda *args, **kwargs:
                                  launched.append((args, kwargs)))
    loaded = types.SimpleNamespace(ok=True, reason="", api=turns)
    monkeypatch.setattr(modules, "available", lambda name: True)
    monkeypatch.setattr(modules, "load",
                        lambda name, **kw: asked.append((name, kw)) or loaded)
    monkeypatch.setattr(modules, "extensions",
                        lambda group: [types.SimpleNamespace(name="cloud")])
    assert watch.read_hook() == {"on": True}
    assert asked == [("turns", {"interface": 2})]
    assert launched and launched[0][0] == ("claude",)
    watch.record_hook(source="startup")
    watch.record_hook(source="")
    assert watch.read_hook()["source"] == "startup"


def test_the_watchers_lines_say_since_when_a_push_is_refused(monkeypatch):
    old = "2026-01-01T00:00:00Z"
    monkeypatch.setattr(watch, "read_state", lambda env=None: {
        "since": old, "started_by": "setup", "watching": 1,
        "clones": {"/work/api": {"path": "/work/api", "name": "api", "mark": "", "held": [],
                            "push_error": "denied", "push_error_since": old}}})
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    monkeypatch.setattr(watch, "read_hook", lambda env=None: {
        "on": True, "last": old, "source": "startup"})
    lines = watch.doctor_lines()
    assert any(line.startswith("/work/api: push refused since ") and line.endswith(": denied")
               for line in lines)
    assert lines[-1].endswith(", startup)")


def test_cli_start_notes_flags(monkeypatch, tmp_path, capsys):
    asked = []
    root = project(tmp_path)
    monkeypatch.chdir(root)
    monkeypatch.setattr(
        api, "start",
        lambda **kwargs: asked.append(kwargs) or api.Started(
            ok=False, how=api.LINK, refused="picked refusal", code=7))
    assert cli.main(["start", "--notes", "a,b", "--notes", "c"]) == 1
    assert asked == [{"root": str(root), "task": None, "how": api.LINK,
                      "notes": ("a", "b", "c"), "own_notes": True}]
    assert capsys.readouterr().err == "moxi cloud start: picked refusal\n"
