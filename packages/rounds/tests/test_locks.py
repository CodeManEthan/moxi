"""The lock files: where they are, what the core's lock does with one, the order two are
taken in, and what a verb does when one is held past its wait."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from moxi import exit as exits
from moxi import files
from moxi_rounds import log, paths, write
from moxi_rounds.errors import Locked, RoundsError

OPENED = {"description": "a placeholder round", "flow": "fix",
          "steps": [{"step": "build", "by": "builder"}]}
DONE = {"stage": "B1", "tip": "0" * 40}

@pytest.fixture
def where(tmp_path):
    """The round `proj-a/a-round`, opened, in a rounds folder of the test's own."""
    rounds_dir = tmp_path / "rounds"
    (rounds_dir / "a-round").mkdir(parents=True)
    where = write.Where("proj-a", rounds_dir, "a-round")
    log.append(where.round_log, "round.opened", OPENED, by="planner")
    return where


def done(view, result):
    return write.Entry("finish.done", DONE)


def shown(view, result):
    return write.Entry("ruling.shown", {"ids": ["S1"], "record": "comms:12"},
                       log=write.PROJECT)


def files_under(root_dir):
    return sorted(path.relative_to(root_dir).as_posix() for path in root_dir.rglob("*")
                  if path.is_file())


# -- the core's lock ---------------------------------------------------------------------

def test_the_cores_lock_locks_the_file_it_is_given_and_writes_the_holders_pid(
        tmp_path, holder):
    locks_dir = tmp_path / "locks"
    path = locks_dir / "a.lock"
    proc = holder(path)

    assert files_under(locks_dir) == ["a.lock"]
    assert path.read_text().split() == [str(proc.own_pid)]
    with files.lock(locks_dir / "another.lock", timeout_s=0):
        pass  # only the file given is locked, not its folder


def test_the_cores_lock_names_the_holders_pid_when_the_wait_runs_out(tmp_path, holder):
    path = tmp_path / "locks" / "a.lock"
    proc = holder(path)

    started = time.monotonic()
    with pytest.raises(files.LockTimeout) as caught:
        with files.lock(path, timeout_s=0.2):
            pass

    assert time.monotonic() - started >= 0.2
    assert caught.value.holder == proc.own_pid and caught.value.path == path
    assert f"pid {proc.own_pid}" in str(caught.value)


def test_the_cores_lock_is_free_again_once_its_holder_is_gone(tmp_path, holder):
    path = tmp_path / "locks" / "a.lock"
    proc = holder(path)
    proc.communicate(timeout=30)

    with files.lock(path, timeout_s=0):
        assert path.read_text().split() != [str(proc.own_pid)]


def test_a_render_lock_waits_again_when_a_timed_acquire_returns_early(
        tmp_path, monkeypatch):
    """The render lock retries on a test-owned clock when a timed acquire ends early."""
    now_s = [100.0]
    timeouts = []

    class EarlyGate:
        def acquire(self, *, timeout):
            timeouts.append(timeout)
            now_s[0] += timeout / 2 if len(timeouts) == 1 else timeout
            return False

    path = tmp_path / "render.lock"
    monkeypatch.setattr(write, "time", SimpleNamespace(monotonic=lambda: now_s[0]))
    monkeypatch.setitem(write._RENDER_GATES, path, EarlyGate())
    with pytest.raises(write._RenderLocked), write._render_lock(path, 0.2):
        pass
    assert timeouts == pytest.approx([0.2, 0.1])
    assert now_s[0] == pytest.approx(100.2)


# -- where the lock files are ------------------------------------------------------------

def test_a_rounds_lock_and_a_projects_lock_are_in_the_state_dir(tmp_path):
    env = {"MOXI_ROUNDS_STATE_HOME": str(tmp_path / "state")}
    locks = tmp_path / "state" / "rounds" / "locks"

    assert (write.round_lock("proj-a", "a-round", env)
            == locks / "rounds" / "proj-a" / "a-round.lock")
    assert write.project_lock("proj-a", env) == locks / "projects" / "proj-a.lock"
    assert (write.round_render_lock("proj-a", "a-round", env)
            == locks / "round-renders" / "proj-a" / "a-round.lock")
    assert (write.project_render_lock("proj-a", env)
            == locks / "project-renders" / "proj-a.lock")


def test_no_projects_key_puts_one_lock_at_or_inside_another(holder):
    # A key may hold dots, so one project's key can end in the very words another
    # project's lock file is named with.
    keys = ["x", "x.project.lock", "x.lock", "projects", "rounds"]
    locks = ([write.project_lock(key) for key in keys]
             + [write.project_render_lock(key) for key in keys]
             + [write.round_lock(key, slug) for key in keys for slug in ("a-round", "x")]
             + [write.round_render_lock(key, slug)
                for key in keys for slug in ("a-round", "x")])

    assert len(set(locks)) == len(locks)
    for one in locks:
        for other in locks:
            assert one is other or not one.is_relative_to(other)

    held = [holder(path) for path in locks]

    assert all(path.is_file() and path.read_text().split() == [str(proc.own_pid)]
               for path, proc in zip(locks, held, strict=True))


def test_a_project_keyed_like_anothers_lock_file_is_written_beside_it(tmp_path, holder):
    lock_dirs = {key: tmp_path / key for key in ("x", "x.project.lock")}
    for key, lock_dir in lock_dirs.items():
        holder(write.project_lock(key))
        (lock_dir / "a-round").mkdir(parents=True)

    for key, lock_dir in lock_dirs.items():
        written = write.record(write.Where(key, lock_dir, "a-round"), by="planner",
                               opens=True, wait_s=0,
                               event=lambda view, result: write.Entry("round.opened",
                                                                      OPENED))
        assert written.events[0]["n"] == 1


def test_a_write_leaves_no_lock_file_in_the_rounds_dir(where):
    write.record(where, by="planner", event=done)
    write.record(where, by="planner", event=shown, with_project=True)
    write.record(write.Where("proj-a", where.rounds_dir), by="planner", event=shown)

    assert files_under(where.rounds_dir) == [
        "a-round/round-note.md", "a-round/round.jsonl", "project.jsonl",
        "questions.md", "rulings.md"]
    assert files_under(paths.locks_dir()) == [
        "project-renders/proj-a.lock", "projects/proj-a.lock",
        "round-renders/proj-a/a-round.lock", "rounds/proj-a/a-round.lock"]
    assert not where.rounds_dir.is_relative_to(paths.locks_dir())


def test_a_lock_file_holds_nothing_once_the_write_is_over(where):
    write.record(where, by="planner", event=done)

    assert write.round_lock("proj-a", "a-round").read_bytes() == b""


# -- which locks, in which order ---------------------------------------------------------

@pytest.fixture
def taken(monkeypatch):
    """The lock files `write` takes and frees through the core's lock, in order, as
    `("take", name)` and `("free", name)`."""
    seen = []
    real = files.lock

    class Recorded:
        def __init__(self, path, **options):
            self.path, self.lock = path, real(path, **options)

        def __enter__(self):
            self.lock.__enter__()
            seen.append(("take", self.path.relative_to(paths.locks_dir()).as_posix()))

        def __exit__(self, *raised):
            seen.append(("free", self.path.relative_to(paths.locks_dir()).as_posix()))
            return self.lock.__exit__(*raised)

    monkeypatch.setattr(write.files, "lock", Recorded)
    return seen


def test_a_verb_that_writes_both_logs_takes_the_rounds_lock_first(where, taken):
    write.record(where, by="planner", event=shown, with_project=True)

    assert taken == [
        ("take", "rounds/proj-a/a-round.lock"),
        ("take", "projects/proj-a.lock"),
        ("free", "projects/proj-a.lock"),
        ("free", "rounds/proj-a/a-round.lock"),
        ("take", "round-renders/proj-a/a-round.lock"),
        ("free", "round-renders/proj-a/a-round.lock"),
        ("take", "project-renders/proj-a.lock"),
        ("free", "project-renders/proj-a.lock"),
    ]


def test_a_verb_on_a_round_alone_takes_only_the_rounds_lock(where, taken):
    write.record(where, by="planner", event=done)

    assert taken == [
        ("take", "rounds/proj-a/a-round.lock"),
        ("free", "rounds/proj-a/a-round.lock"),
        ("take", "round-renders/proj-a/a-round.lock"),
        ("free", "round-renders/proj-a/a-round.lock"),
    ]


def test_a_verb_on_a_project_alone_takes_only_the_projects_lock(where, taken):
    write.record(write.Where("proj-a", where.rounds_dir), by="planner", event=shown)

    assert taken == [
        ("take", "projects/proj-a.lock"),
        ("free", "projects/proj-a.lock"),
        ("take", "project-renders/proj-a.lock"),
        ("free", "project-renders/proj-a.lock"),
    ]


def test_a_verb_refused_on_the_projects_lock_lets_the_rounds_lock_go(
        where, holder, taken):
    holder(write.project_lock("proj-a"))

    with pytest.raises(Locked) as caught:
        write.record(where, by="planner", event=shown, with_project=True, wait_s=0.1)

    assert caught.value.file == write.project_lock("proj-a")
    assert taken == [
        ("take", "rounds/proj-a/a-round.lock"),
        ("free", "rounds/proj-a/a-round.lock"),
    ]
    assert not where.project_log.exists()


# -- a lock that is held -----------------------------------------------------------------

def test_a_verb_that_finds_the_lock_held_refuses_after_its_wait_and_names_the_pid(
        where, holder):
    proc = holder(write.round_lock("proj-a", "a-round"))
    before = where.round_log.read_bytes()

    started = time.monotonic()
    with pytest.raises(Locked) as caught:
        write.record(where, by="planner", event=done, wait_s=0.2)
    waited = time.monotonic() - started

    error = caught.value
    assert 0.2 <= waited < 10
    assert error.holder == proc.own_pid and error.waited_s == 0.2
    assert error.file == write.round_lock("proj-a", "a-round")
    assert f"pid {proc.own_pid}" in error.reason and f"pid {proc.own_pid}" in error.fix
    assert isinstance(error, RoundsError) and error.exit_code == exits.REFUSED == 3
    assert where.round_log.read_bytes() == before


def test_a_held_lock_stops_the_verb_before_its_gates_and_its_act(where, holder):
    holder(write.round_lock("proj-a", "a-round"))
    ran = []

    with pytest.raises(Locked):
        write.record(where, by="planner", event=done, wait_s=0,
                     gates=[lambda view: ran.append("gate")],
                     act=lambda view: ran.append("act"),
                     facts=lambda where: ran.append("facts"))

    assert ran == []


def test_a_verb_waits_thirty_seconds_unless_told_otherwise():
    assert write.WAIT_S == 30


def test_a_held_project_lock_does_not_stop_a_verb_on_the_round_alone(where, holder):
    holder(write.project_lock("proj-a"))

    written = write.record(where, by="planner", event=done, wait_s=0)

    assert [event["n"] for event in written.events] == [2]


def test_a_held_project_lock_stops_a_verb_on_the_project(where, holder):
    proc = holder(write.project_lock("proj-a"))

    with pytest.raises(Locked) as caught:
        write.record(write.Where("proj-a", where.rounds_dir), by="planner", event=shown,
                     wait_s=0)

    assert caught.value.holder == proc.own_pid
    assert not where.project_log.exists()


def test_one_rounds_lock_does_not_hold_another_round(where, holder):
    holder(write.round_lock("proj-a", "a-round"))
    (where.rounds_dir / "b-round").mkdir()
    other = write.Where("proj-a", where.rounds_dir, "b-round")

    written = write.record(other, by="planner", opens=True, wait_s=0,
                           event=lambda view, result: write.Entry("round.opened", OPENED))

    assert written.events[0]["n"] == 1
