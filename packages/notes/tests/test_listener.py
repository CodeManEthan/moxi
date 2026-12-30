"""The turns listeners: the start line, its cost, and the snapshot trigger."""

from __future__ import annotations

import importlib.metadata
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import moxi.paths
import moxi.proc
import pytest
from moxi_dev.testing import timed_slack, wait_for
from moxi_turns import SessionEvent

from moxi_notes import api, listener, listeners
from moxi_notes.resolve import PROJECTS_UNREADABLE

from notes_kit import configure, git_env, home, repo

SOURCES = ("startup", "resume", "clear", "compact")


def begin(env: dict, **fields) -> SessionEvent:
    """A `start` event of one session, as turns hands it to the listener."""
    return SessionEvent("start", "claude", "s-1", env=env, **fields)


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)


@pytest.fixture
def alpha() -> Path:
    return repo(home() / "code" / "alpha")


def expected(alpha) -> str:
    return f"Notes directory: {home() / 'notes' / 'code' / 'alpha'}"


# --- the table ---------------------------------------------------------------------------

def test_notes_registers_its_two_rows_with_turns():
    found = [e for e in importlib.metadata.entry_points(group="moxi.turns.listeners")
             if e.name == "notes"]
    assert [e.value for e in found] == ["moxi_notes.listeners"]
    assert listeners.LISTENERS == ((("start",), "moxi_notes.listener:start"),
                                   (("turn", "gone"), "moxi_notes.listener:fire"))


def test_the_table_imports_nothing():
    code = ("import sys; before = set(sys.modules); import moxi_notes.listeners; "
            "print(sorted(set(sys.modules) - before))")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, timeout=30, check=True)
    assert json.loads(done.stdout.replace("'", '"')) == ["moxi_notes",
                                                         "moxi_notes.listeners"]


# --- the start line ----------------------------------------------------------------------

def test_every_start_source_gives_the_same_line(alpha):
    lines = {listener.start(begin({"PWD": str(alpha)}, source=source)) for source in SOURCES}
    assert lines == {expected(alpha)}


def test_the_sessions_override_wins(alpha):
    there = home() / "elsewhere" / "alpha"
    event = begin({"PWD": str(alpha), "MOXI_NOTES_DIR": str(there)}, source="startup")
    assert listener.start(event) == f"Notes directory: {there}"


def test_the_processs_own_override_is_not_the_sessions(alpha, monkeypatch):
    monkeypatch.setenv("MOXI_NOTES_DIR", str(home() / "elsewhere"))
    event = begin({"PWD": str(alpha)}, source="startup")
    assert listener.start(event) == expected(alpha)


def test_no_notes_dir_gives_no_line():
    event = begin({"PWD": str(home())}, source="startup")
    assert listener.start(event) is None


def test_the_dir_is_the_events_cwd_then_pwd_then_the_process(alpha, monkeypatch):
    beta = repo(home() / "code" / "beta")
    beta_line = f"Notes directory: {home() / 'notes' / 'code' / 'beta'}"
    assert listener.start(begin({"PWD": str(beta)}, cwd=str(alpha))) == expected(alpha)
    for cwd in (None, "relative/alpha", str(home() / "gone")):
        assert listener.start(begin({"PWD": str(beta)}, cwd=cwd)) == beta_line
    monkeypatch.chdir(alpha)
    for pwd in (None, "relative", str(home() / "gone")):
        env = {} if pwd is None else {"PWD": pwd}
        assert listener.start(begin(env)) == expected(alpha)


def test_the_projects_warning_rides_on_the_line(alpha, monkeypatch):
    from moxi_notes import resolve

    monkeypatch.setattr(resolve, "_project", lambda path: (None, PROJECTS_UNREADABLE))
    line = listener.start(begin({"PWD": str(alpha)}))
    assert line == f"{expected(alpha)} ({PROJECTS_UNREADABLE})"


START_COST = r"""
import json, sys, time
t0 = time.perf_counter()
from moxi_notes.listener import start
class E:
    event = "start"; source = "startup"; env = {"PWD": sys.argv[1]}
line = start(E())
print(json.dumps([time.perf_counter() - t0, line]))
"""


@pytest.mark.timed
def test_the_start_line_costs_under_its_budget_at_the_95th_percentile(alpha, timed_reading):
    share = {"win32": 0.150}.get(sys.platform, 0.050)
    budget = share * timed_slack()
    costs = []
    for _ in range(20):
        done = subprocess.run([sys.executable, "-c", START_COST, str(alpha)],
                              capture_output=True, text=True, timeout=30, check=True)
        cost, line = json.loads(done.stdout)
        assert line == expected(alpha)
        costs.append(cost)
    costs.sort()
    timed_reading(costs[int(len(costs) * 0.95) - 1], share, "s", clock="child")
    assert costs[int(len(costs) * 0.95) - 1] < budget, costs


# --- the start preview -------------------------------------------------------------------

def ask(cwd, env=None):
    """notes' preview for a launch in `cwd` whose environment is `env` (this process's by
    default)."""
    from moxi_turns import PreviewRequest

    return listener.preview(PreviewRequest("claude", cwd,
                                           env=dict(os.environ if env is None else env)))


def previewed(cwd, env=None):
    parts = ask(cwd, env)
    return None if parts is None else "\n".join(p.text for p in parts)


def test_notes_registers_its_preview_with_turns_start_count():
    found = [e for e in importlib.metadata.entry_points(group="moxi.turns.start_previews")
             if e.name == "notes"]
    assert [e.value for e in found] == ["moxi_notes.listener:preview"]


def test_the_preview_is_the_start_line_as_one_part(alpha):
    [part] = ask(str(alpha))
    assert part.text == listener.start(begin({}, cwd=str(alpha))) == expected(alpha)
    assert (part.kind, part.route, part.kept, part.most_chars) == (
        "text", "start-list", False, None)
    assert part.note == "where its notes go"
    assert part.if_off == "it won't be told where its notes go"


def test_the_preview_of_a_project_with_its_own_notes_root_is_its_start(alpha):
    from notes_kit import add_project

    kept = home() / "notes" / "alpha-notes"
    add_project("alpha", alpha, "--notes-root", str(kept))
    assert previewed(str(alpha)) == listener.start(begin({}, cwd=str(alpha))) == (
        f"Notes directory: {kept}")


def test_a_path_in_no_project_previews_none():
    assert ask(str(home())) is None
    assert listener.start(begin({}, cwd=str(home()))) is None


def test_the_override_is_the_requests_never_the_processs(alpha, monkeypatch):
    there = home() / "elsewhere" / "alpha"
    monkeypatch.setenv("MOXI_NOTES_DIR", str(home() / "the-process-own"))
    env = {**os.environ, "MOXI_NOTES_DIR": str(there)}
    assert previewed(str(alpha), env) == listener.start(begin(env, cwd=str(alpha))) == (
        f"Notes directory: {there}")
    env.pop("MOXI_NOTES_DIR")
    assert previewed(str(alpha), env) == listener.start(begin(env, cwd=str(alpha))) == (
        expected(alpha))


def test_the_projects_warning_rides_on_the_previews_line(alpha, monkeypatch):
    from moxi_notes import resolve

    monkeypatch.setattr(resolve, "_project", lambda path: (None, PROJECTS_UNREADABLE))
    assert previewed(str(alpha)) == listener.start(begin({}, cwd=str(alpha))) == (
        f"{expected(alpha)} ({PROJECTS_UNREADABLE})")


@pytest.mark.parametrize("below", [("new",), ("src", "deep", "new")], ids=["one", "deep"])
def test_a_cwd_not_there_yet_previews_the_line_its_start_gets_once_made(alpha, below):
    later = alpha.joinpath(*below)
    parts = ask(str(later))
    later.mkdir(parents=True)
    assert "\n".join(p.text for p in parts) == listener.start(begin({}, cwd=str(later)))
    assert parts[0].text == expected(alpha)


def test_a_cwd_not_there_yet_outside_any_repository_previews_its_own_notes():
    later = home() / "code" / "fresh"
    parts = ask(str(later))
    later.mkdir(parents=True)
    assert parts[0].text == listener.start(begin({}, cwd=str(later))) == (
        f"Notes directory: {home() / 'notes' / 'code' / 'fresh'}")


@pytest.mark.parametrize("cwd", ["", "relative/alpha", "~/code/alpha"],
                         ids=["empty", "relative", "tilde"])
def test_an_empty_or_relative_cwd_previews_none_and_never_reads_pwd(alpha, monkeypatch,
                                                                      cwd):
    monkeypatch.chdir(alpha)
    assert ask(cwd, {**os.environ, "PWD": str(alpha)}) is None


def test_a_config_that_cannot_be_read_raises(alpha):
    from moxi.config import ConfigError
    from moxi.paths import Layout

    path = Layout("notes").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('prefix = "/abs"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        ask(str(alpha))


def _tree(*roots):
    found = {}
    for root in roots:
        for path in sorted(root.rglob("*")):
            if path.is_symlink():
                found[str(path)] = ("link", os.readlink(path))
            elif path.is_dir():
                found[str(path)] = "dir"
            elif path.is_file():
                found[str(path)] = path.read_bytes()
            else:
                found[str(path)] = path.lstat().st_mode
    return found


def test_the_preview_changes_nothing_starts_nothing_and_logs_nothing(alpha, caplog,
                                                                    tmp_path, fence):
    import logging

    from notes_kit import add_project, no_subprocess, projects_store

    add_project("beta", repo(home() / "code" / "beta"))
    roots = (tmp_path.resolve(), fence.short)
    store = projects_store()
    caplog.set_level(logging.DEBUG)
    before = _tree(*roots)
    assert str(store) in before
    caplog.clear()
    with no_subprocess():
        assert ask(str(alpha)) is not None
        assert ask(str(home() / "code" / "beta" / "not-yet")) is not None
    assert [r.getMessage() for r in caplog.records] == []
    after = _tree(*roots)
    shm, wal = f"{store}-shm", f"{store}-wal"
    if isinstance(after.get(shm), bytes):
        before[shm] = after[shm]
    if wal not in before and after.get(wal) == b"":
        before[wal] = b""
    assert after == before


def test_turns_counts_notes_and_shows_its_row_off_with_its_words(alpha):
    from moxi_turns import PreviewRequest, start_cost, start_parts

    parts = start_parts(PreviewRequest("claude", str(alpha), env=dict(os.environ)))
    assert parts.answers["notes"].reason is None
    [on] = [r for r in start_cost(parts).rows if r.name == "notes"]
    [off] = [r for r in start_cost(parts, off=("notes",)).rows if r.name == "notes"]
    assert (on.is_off, on.chars, on.note) == (False, len(expected(alpha)),
                                              "where its notes go")
    assert (off.is_off, off.chars, off.if_off) == (True, 0,
                                                   "it won't be told where its notes go")


def test_the_listener_imports_without_turns():
    code = ("import sys; sys.modules['moxi_turns'] = None; import moxi_notes.listener; "
            "print('imported')")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, timeout=30, check=True)
    assert done.stdout.strip() == "imported"


def test_the_listeners_import_loads_the_resolver_and_the_settings_alone_of_notes():
    code = ("import sys, json; import moxi_notes.listener; "
            "print(json.dumps(sorted(m for m in sys.modules if m.startswith('moxi_notes'))))")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, timeout=30, check=True)
    assert json.loads(done.stdout) == ["moxi_notes", "moxi_notes.listener",
                                       "moxi_notes.resolve", "moxi_notes.settings"]
    assert listener.NOTES_DIR_ENV is api.NOTES_DIR_ENV


# --- the trigger -------------------------------------------------------------------------

@pytest.fixture
def notes_repo():
    from moxi_notes import spec

    root = repo(home() / "notes", commit=True)
    spec.ensure_saved(spec.build())
    return root


@pytest.fixture
def spawned(monkeypatch):
    calls = []

    def spawn(argv, **kw):
        calls.append((list(argv), kw))
        return 4242

    monkeypatch.setattr(moxi.proc, "spawn", spawn)
    return calls


def turn():
    return SessionEvent("turn", "claude", "s-1", turn_id="t-1", outcome="completed")


def gone():
    return SessionEvent("gone", "claude", "s-1", reason="exit")


def fired() -> Path:
    return moxi.paths.Layout("notes").runtime_dir() / "fired"


def test_fire_starts_the_settling_pass_detached_and_returns(notes_repo, spawned):
    assert listener.fire(gone()) is None
    [(argv, kw)] = spawned
    assert argv == [str(moxi.paths.script("moxi-notes-snapshot")), "--settle"]
    assert kw == {"detached": True, "output": os.devnull, "cwd": str(notes_repo)}


def test_a_turn_within_a_minute_of_the_last_fired_one_starts_nothing(notes_repo, spawned):
    listener.fire(turn())
    listener.fire(turn())
    assert len(spawned) == 1
    old = time.time() - 61
    os.utime(fired(), (old, old))
    listener.fire(turn())
    assert len(spawned) == 2


def test_gone_is_never_debounced(notes_repo, spawned):
    listener.fire(turn())
    listener.fire(gone())
    listener.fire(gone())
    assert len(spawned) == 3


def test_nothing_fires_without_agreement(spawned):
    root = home() / "notes"
    root.mkdir()
    listener.fire(gone())
    assert spawned == []
    repo(root)
    listener.fire(gone())
    listener.fire(turn())
    assert spawned == []
    assert not fired().exists()


def test_nothing_fires_with_auto_off(notes_repo, spawned):
    configure(snapshot__session_end=False)
    listener.fire(gone())
    listener.fire(turn())
    assert spawned == []
    assert not fired().exists()


def test_a_fired_pass_runs_in_its_own_process(notes_repo, monkeypatch):
    pids = []
    real = moxi.proc.spawn

    def spawn(argv, **kw):
        pids.append(real(argv, **kw))
        return pids[-1]

    monkeypatch.setattr(moxi.proc, "spawn", spawn)
    (notes_repo / "a.md").write_text("alpha\n", encoding="utf-8")
    listener.fire(gone())
    [pid] = pids
    codes = []
    wait_for(lambda: codes.append(moxi.proc.status(pid)) or codes[-1] is not None,
             timeout=60)
    assert codes[-1] == 0
    state = json.loads((notes_repo / ".git" / "moxi-repo" / "state.json").read_text())
    assert "notes/snapshot" in state["specs"]
