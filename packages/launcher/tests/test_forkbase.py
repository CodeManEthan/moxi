"""The run queue's fork bases: the table's checks, repository identity, the base job and
the candidates that buy it, forks of an eligible base under every gate, fresh fallbacks,
eligibility readings, the build budget and the failure latch, and the paired gate."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import times as moxi_times
from moxi_dev.testing import assert_no_raw_times, time_settings

from launcher_fake_harness import Harness
from moxi_launcher import (api, cli, forkbase, live, presets, queue, queue_store,
                           rotation, store, targets, tick, wrapup)
from moxi_launcher import brief as brief_result

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
FLAG = "--exclude-dynamic-system-prompt-sections"
#: The real cache reading, before the `world` fixture stands one in.
CACHE_KIND = forkbase.cache_kind


# -- the world ----------------------------------------------------------------------------


def git(work: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c",
                           "user.email=t@example.invalid", *args], check=True,
                          capture_output=True, text=True).stdout.strip()


class World:
    """A repository with sibling worktrees, a base brief and inputs, a fork-base table on
    one Claude entry, the fake harness on PATH and the real launcher."""

    def __init__(self, root: Path, monkeypatch) -> None:
        self.root = root
        self.repo = root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "AGENTS.md").write_text("Read me.\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "one")
        self.brief_file = root / "base-brief.md"
        self.brief_file.write_text("Read the repository's rules.\n")
        self.rule = root / "check-rule.md"
        self.rule.write_text("Check carefully.\n")
        self.job_brief = root / "job.md"
        self.job_brief.write_text("Check one thing.\n")
        self.harness = Harness.on_path(root, monkeypatch)
        self.spawned: list[dict] = []
        self.ids = 0

        def spawn(argv, **kw):
            self.spawned.append({"argv": list(argv), **kw})
            return 999999

        monkeypatch.setattr(targets, "_spawn", spawn)
        monkeypatch.setattr(live, "alive", lambda row: True)

    def worktree(self, name: str) -> Path:
        path = self.root / name
        if not path.exists():
            git(self.repo, "worktree", "add", "-q", "-b", name, str(path))
        return path

    def table(self, **over) -> str:
        values = {"work": "check", "repo": str(self.repo), "ref": "refs/heads/main",
                  "brief_file": str(self.brief_file), "inputs": [str(self.rule)],
                  "max_age_s": 3300, "min_jobs": 6, **over}
        return "\n[[rotation.c1.fork_base]]\n" + "".join(
            f"{k} = {_toml(v)}\n" for k, v in values.items())

    def write(self, *, table: str | None = None, max_running: int = 20,
              extra: str = "", account: str | None = None) -> None:
        text = (f"[rotation.c1]\nharness = \"claude\"\nmax_running = {max_running}\n"
                f"accepts = [\"check\", \"build\"]\n"
                + (f"usage_account = \"{account}\"\n" if account else "")
                + (self.table() if table is None else table) + extra)
        file = presets.path()
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def add(self, job_id: str, *flags: str, reuse: bool | None = None,
            worktree: str | None = None, **asked) -> queue_store.Job:
        cwd = self.repo if worktree == "." else self.worktree(worktree or f"wt-{job_id}")
        asked.setdefault("work", "check")
        said = queue.add(queue.Asked(brief_file=str(self.job_brief), job_id=job_id,
                                     harness="claude", cwd=str(cwd),
                                     caller_cwd=str(self.root), reuse=reuse, **asked))
        return find(said.data["job"]["job_id"])


def _toml(value) -> str:
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\") + '"'
    if isinstance(value, list):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    return str(value).lower() if isinstance(value, bool) else str(value)


@pytest.fixture
def world(tmp_path, monkeypatch) -> World:
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda env=None: True)
    monkeypatch.setattr(forkbase, "reuse_unavailable", lambda: None)
    monkeypatch.setattr(forkbase, "cache_kind", lambda row, session_id, env: None)
    return World(tmp_path, monkeypatch)


class Room:
    def room(self, harness, rule):
        return {"has_room": True, "wrap": False, "reason": "room", "why": "room"}

    def check_rule(self, harness, rule):
        return []


class AccountRoom(Room):
    """usage's room, account and job interfaces: each account has its own Claude home."""

    ACCOUNT_ENV = "MOXI_USAGE_ACCOUNT"
    JobStart = SimpleNamespace

    def __init__(self, homes: Path) -> None:
        self.homes = homes

    def account_home(self, harness, account, *, env=None):
        home = self.homes / account
        return SimpleNamespace(usage_account_id=account, harness=harness,
                               variable="CLAUDE_CONFIG_DIR", value=str(home),
                               source_root=str(home / "projects"))

    def state_home(self, *, env=None):
        return str(self.homes / "usage-state")

    def begin_job(self, run_id, entry, harness, account, work, model, started_at, *,
                  env=None):
        values = {"run_id": run_id, "usage_account_id": account}
        return SimpleNamespace(as_dict=lambda: values)

    def finish_job(self, start, ended_at, outcome, session_id, *, env=None):
        return SimpleNamespace(as_dict=lambda: {"run_id": start.run_id})


def run(at: datetime = T0, launch=None, room=None) -> tick.Ticked:
    return tick.tick(room_api=room or Room(), teller=None, launch=launch, at=at)


def find(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.find(conn, job_id)
    finally:
        conn.close()


def jobs() -> list[queue_store.Job]:
    conn = store.connect()
    try:
        return queue_store.jobs(conn)
    finally:
        conn.close()


def builds() -> list[queue_store.Base]:
    conn = store.connect()
    try:
        return [queue_store.get_base(conn, i) for (i,) in
                conn.execute("SELECT id FROM queue_bases ORDER BY id")]
    finally:
        conn.close()


def base_job() -> queue_store.Job | None:
    return next((j for j in reversed(jobs()) if j.settings.get("base")), None)


def finish(job: queue_store.Job, state: str = "done") -> None:
    """End a job's last run: its hand-off, its brief turn's result and its end."""
    run_ = job.last_run
    path = tick.handoff_path(job, run_)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"state: {state}\n")
    result = brief_result.result_path(run_["request_id"])
    result.parent.mkdir(parents=True, exist_ok=True)
    result.write_text('{"outcome": "answer", "error": null, "turn": "brief", '
                      '"brief_completed": true}\n')
    conn = store.connect()
    try:
        store.add_event(conn, "ended", {"status": 0, "signal": None, "at": store.now()},
                        request_id=run_["request_id"])
    finally:
        conn.close()


def launch_row(request_id: str) -> store.LaunchRow:
    conn = store.connect()
    try:
        return store.get(conn, request_id)
    finally:
        conn.close()


def built(world: World, *, ids=("a", "b", "c", "d", "e", "f"), account=None,
          room=None) -> queue_store.Base:
    """Six candidates queued and a base built for them, ready."""
    world.write(account=account)
    for job_id in ids:
        world.add(job_id)
    run(room=room)
    base = base_job()
    assert base is not None and base.state == "running"
    finish(base)
    run(T0 + timedelta(seconds=60), room=room)
    return builds()[-1]


# -- the table's checks --------------------------------------------------------------------


def test_no_entry_has_a_base_without_a_table(world):
    world.write(table="")
    item = rotation.entries(presets.read())[0]
    assert item.fork_bases == () and item.fork_base_for("check") is None
    assert item.as_json()["fork_base"] == []


def test_a_table_reads_with_its_defaults(world):
    world.write(table=world.table(min_jobs=6).replace("min_jobs = 6\n", ""))
    found = presets.read()
    item = rotation.entries(found)[0]
    base = item.fork_base_for("check")
    assert (base.min_jobs, base.builds_per_day, base.max_age_s) == (6, 8, 3300)
    assert rotation.check_entry(item, found) == []


@pytest.mark.parametrize(("over", "key", "code"), [
    ({"work": "draft"}, "fork_base[0].work", "fork-base-work"),
    ({"ref": "-x"}, "fork_base[0].ref", "bad-value"),
    ({"repo": "relative/repo"}, "fork_base[0].repo", "bad-value"),
    ({"brief_file": "brief.md"}, "fork_base[0].brief_file", "bad-value"),
    ({"inputs": ["input.md"]}, "fork_base[0].inputs", "bad-value"),
    ({"max_age_s": 0}, "fork_base[0].max_age_s", "bad-value"),
    ({"min_jobs": 1}, "fork_base[0].min_jobs", "bad-value"),
    ({"min_jobs": 21}, "fork_base[0].min_jobs", "bad-value"),
    ({"builds_per_day": 97}, "fork_base[0].builds_per_day", "bad-value"),
    ({"surprise": 1}, "fork_base[0].surprise", "unknown-key"),
])
def test_each_bad_table_value_is_refused(world, over, key, code):
    world.write(table=world.table(**over))
    found = presets.read()
    problems = rotation.check_entry(rotation.entries(found)[0], found)
    assert [(p.key, p.code, p.level) for p in problems] == [(key, code, presets.ERROR)]


@pytest.mark.parametrize(("over", "key", "code"), [
    ({"ref": "refs/heads/nowhere"}, "fork_base[0].ref", "fork-base-ref"),
    ({"repo": "/no/such/repo"}, "fork_base[0].repo", rotation.UNREADABLE),
    ({"brief_file": "/no/such/brief.md"}, "fork_base[0].brief_file", rotation.UNREADABLE),
    ({"inputs": ["/no/such/input.md"]}, "fork_base[0].inputs", rotation.UNREADABLE),
])
def test_a_table_whose_files_or_ref_cant_be_read_now_is_a_warning(world, over, key, code):
    world.write(table=world.table(**over))
    found = presets.read()
    problems = rotation.check_entry(rotation.entries(found)[0], found)
    assert [(p.key, p.code, p.level) for p in problems] == [(key, code, presets.WARNING)]
    assert "start fresh" in problems[0].problem


@pytest.mark.parametrize("lost", ["input", "brief", "repo", "ref"])
def test_a_table_that_cant_be_read_at_tick_time_sends_only_its_jobs_fresh(world, lost):
    world.write()
    for job_id in "abcdef":
        world.add(job_id)
    world.add("other", work="build")  # a work no table serves
    if lost == "input":
        world.rule.unlink()
    elif lost == "brief":
        world.brief_file.unlink()
    elif lost == "repo":
        world.write(table=world.table(repo=str(world.root / "gone")))
    else:
        world.write(table=world.table(ref="refs/heads/gone"))
    done = run()
    assert base_job() is None
    other = find("other")
    assert other.state == "running" and "fresh_because" not in other.last_run
    a = find("a")
    assert a.state == "running" and a.entry == "c1"
    [why] = a.last_run["fresh_because"]
    assert why and why != "another repository"
    assert any(line.startswith("fork base c1/check in ") and why in line
               for line in done.lines)


def test_only_an_in_rotation_claude_headless_entry_takes_a_table(world):
    table = world.table().replace("rotation.c1", "rotation.x1")
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("[rotation.x1]\nharness = \"codex\"\naccepts = [\"check\"]\n" + table)
    found = presets.read()
    codes = [p.code for p in rotation.check_entry(rotation.entries(found)[0], found)]
    assert "fork-base-entry" in codes


def test_one_table_per_repository_and_work(world):
    sibling = world.worktree("wt-sibling")
    world.write(table=world.table() + world.table(repo=str(sibling)))
    found = presets.read()
    codes = [p.code for p in rotation.check_entry(rotation.entries(found)[0], found)]
    assert codes == ["fork-base-twice"]


def test_a_table_in_each_repository_serves_its_own_jobs(world):
    other = world.root / "other"
    other.mkdir()
    git(other, "init", "-q", "-b", "main")
    (other / "x.md").write_text("x\n")
    git(other, "add", ".")
    git(other, "commit", "-q", "-m", "one")
    world.write(table=world.table(min_jobs=2) + world.table(min_jobs=2, repo=str(other)))
    found = presets.read()
    assert rotation.check_entry(rotation.entries(found)[0], found) == []
    for job_id in "pq":
        wt = world.root / f"o-{job_id}"
        git(other, "worktree", "add", "-q", "-b", job_id, str(wt))
        queue.add(queue.Asked(brief_file=str(world.job_brief), job_id=job_id,
                              harness="claude", cwd=str(wt), caller_cwd=str(world.root),
                              work="check"))
    run()
    base = base_job()
    assert base is not None and base.cwd == str(other)
    [build] = builds()
    assert build.common_dir == forkbase.common_dir(str(other))
    assert find("p").reason == f"base-building {base.job_id}"
    finish(base)
    run(T0 + timedelta(seconds=60))
    assert builds()[0].state == "ready"
    assert find("p").last_run["fork_of"] == builds()[0].session_id
    # A job of the first repository is decided by the first table, not the second.
    world.add("a")
    run(T0 + timedelta(seconds=120))
    assert find("a").last_run["fresh_because"] == ["1 of min_jobs 2 jobs wait"]


def test_fork_base_is_not_set_one_key_at_a_time():
    with pytest.raises(rotation.BadValue):
        rotation.parse_value("fork_base", "[]")


# -- repository identity -------------------------------------------------------------------


def test_sibling_worktrees_and_a_symlink_share_one_git_common_dir(world):
    one, two = world.worktree("wt-one"), world.worktree("wt-two")
    assert forkbase.common_dir(str(one)) == forkbase.common_dir(str(two)) \
        == forkbase.common_dir(str(world.repo))
    if os.name == "posix":
        link = world.root / "link"
        link.symlink_to(two)
        assert forkbase.common_dir(str(link)) == forkbase.common_dir(str(one))
    assert forkbase.common_dir(str(world.root)) is None


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_paths_compare_without_case_on_windows_and_macos(monkeypatch, tmp_path, platform):
    monkeypatch.setattr(sys, "platform", platform)
    assert forkbase.canonical("/Some/Repo/.git") == forkbase.canonical("/some/repo/.GIT")
    assert forkbase.same_dir(str(tmp_path / "Nowhere"), str(tmp_path / "nowhere"))


def test_paths_keep_case_on_linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert forkbase.canonical("/Some/Repo") != forkbase.canonical("/some/repo")


# -- the base job and its candidates ---------------------------------------------------------


def test_six_candidates_make_one_base_job_that_resolves_from_the_entry(world):
    world.write()
    for job_id in "abcdef":
        world.add(job_id)
    done = run()
    base = base_job()
    assert base is not None and base.state == "running" and base.entry == "c1"
    assert base.actor == "queue" and base.cwd == str(world.repo)
    assert {k: base.settings.get(k) for k in ("preset", "model", "effort", "add_dir",
                                              "max_budget_usd", "declaration",
                                              "wall_clock_s")} == dict.fromkeys(
        ("preset", "model", "effort", "add_dir", "max_budget_usd", "declaration",
         "wall_clock_s"))
    assert base.last_run["bound_from"] == "entry"
    assert "Read the repository's rules." in base.brief and "state: done" in base.brief
    assert str(world.rule) in base.brief and "Check one thing." not in base.brief
    row = launch_row(base.last_run["request_id"])
    assert row.values[api.STABLE_PREFIX] is True and row.values.get("warn_at") == "2x"
    assert FLAG in world.spawned[-1]["argv"]
    held = [j for j in jobs() if not j.settings.get("base")]
    assert {j.state for j in held} == {"waiting"}
    assert {j.reason for j in held} == {f"base-building {base.job_id}"}
    [build] = builds()
    assert (build.cause, build.state, build.job_id) == ("first", "building", base.job_id)
    assert any("made base job" in line for line in done.lines)


def test_fewer_than_min_jobs_candidates_start_fresh_and_say_why(world):
    world.write()
    for job_id in "abcde":
        world.add(job_id)
    run()
    assert base_job() is None and builds() == []
    # Each job is counted at its own decision, so the count falls as jobs start.
    for n, job in enumerate(jobs()):
        assert job.state == "running"
        assert job.last_run["fresh_because"] == [f"{5 - n} of min_jobs 6 jobs wait"]
        assert "fork_of" not in job.last_run


def test_a_job_whose_first_entry_is_another_is_no_candidate(world):
    other = ("\n[rotation.c0]\nharness = \"claude\"\nmax_running = 1\n"
             "accepts = [\"check\"]\n")
    file_text = other + "".join(
        ["[rotation.c1]\nharness = \"claude\"\nmax_running = 20\n",
         "accepts = [\"check\"]\n", world.table(min_jobs=2)])
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(file_text)
    for job_id in "abc":
        world.add(job_id)
    run()
    # a went to c0, its entry by order; b and c were walked to c1 only because c0 was
    # full, so neither counts, and they start fresh.
    assert base_job() is None
    assert [find(j).entry for j in "abc"] == ["c0", "c1", "c1"]
    assert find("b").last_run["fresh_because"] == ["0 of min_jobs 2 jobs wait"]


def test_a_candidate_counts_even_when_its_entry_is_full(world):
    world.write(table=world.table(min_jobs=2), max_running=1)
    world.add("a")
    world.add("b")
    run()
    base = base_job()
    # b counted though c1 then had no place: the base took the entry's one place.
    assert base is not None and base.state == "running"
    assert find("a").reason == f"base-building {base.job_id}"
    assert find("b").state == "waiting" and find("b").reason.startswith("full c1")


def test_a_no_reuse_job_is_never_counted_held_or_forked(world):
    world.write()
    for job_id in "abcde":
        world.add(job_id)
    world.add("ctl", reuse=False)
    run()
    assert base_job() is None
    assert find("ctl").last_run["fresh_because"] == ["reuse off"]


def test_a_base_job_waits_on_a_busy_place_like_any_job(world):
    world.write()
    world.add("inside", worktree=".", work="build")  # the repository itself, running
    for job_id in "abcdef":
        world.add(job_id)
    run()
    base = base_job()
    assert find("inside").state == "running"
    assert base.state == "waiting" and base.reason == "folder-busy inside"


def test_a_base_job_walks_at_the_place_of_the_job_that_made_it(world):
    world.write()
    world.add("inside", worktree=".", work="build")  # the repository itself, running
    world.add("early", worktree=".", work="build")  # queued before, waits on the folder
    for job_id in "abcdef":
        world.add(job_id)
    run()
    base = base_job()
    assert base.state == "waiting" and base.reason == "folder-busy inside"
    order = [j.job_id for j in queue_store.walk_order(jobs()) if j.state == "waiting"]
    assert order == ["early", base.job_id, *"abcdef"]
    assert queue_store.positions(jobs())[base.seq] < queue_store.positions(jobs())[
        find("a").seq]


def test_a_base_job_walks_at_its_makers_current_rank(world):
    world.write()
    world.add("inside", worktree=".", work="build")  # the repository itself, running
    world.add("early", worktree=".", work="build")  # queued before, waits on the folder
    for job_id in "abcdef":
        world.add(job_id)
    conn = store.connect()
    try:
        queue_store.write_first_ranks(conn, ["inside", "a"])
        run()
        base = base_job()
        assert base.state == "waiting" and base.reason == "folder-busy inside"
        queue_store.write_first_ranks(conn, ["inside", "a"], clear=True)
        queue_store.write_first_ranks(conn, ["f"])
        order = [j.job_id for j in queue_store.walk_order(jobs()) if j.state == "waiting"]
        # a lost its rank, so the base walks just before a in added order, behind f.
        assert order == ["f", "early", base.job_id, *"abcde"]
        queue_store.update(conn, find("a").seq, state="held", reason="by hand")
        order = [j.job_id for j in queue_store.walk_order(jobs()) if j.state == "waiting"]
        # a is no longer walked, so the base walks at its own place.
        assert order == ["f", "early", *"bcde", base.job_id]
    finally:
        conn.close()


def test_an_again_copy_of_a_base_job_is_an_ordinary_job(world):
    world.write()
    for job_id in "abcdef":
        world.add(job_id)
    run()
    base = base_job()
    finish(base, "left")
    run(T0 + timedelta(seconds=60))
    assert find(base.job_id).state == "failed"
    said = queue.add(queue.Asked(again=base.job_id, job_id="again",
                                 caller_cwd=str(world.root)))
    copy = find(said.data["job"]["job_id"])
    assert "base" not in copy.settings and copy.cwd == str(world.repo)
    assert copy.work == "check" and copy.settings.get("again_of") == base.job_id


def test_a_base_job_never_continues(world):
    world.write()
    for job_id in "abcdef":
        world.add(job_id, notify=f"lead-{job_id}")
    run()
    base = base_job()
    finish(base, "left")
    run(T0 + timedelta(seconds=60))
    ended = find(base.job_id)
    assert (ended.state, ended.reason) == ("failed", "base-not-done")
    conn = store.connect()
    try:
        [told] = [e for e in queue_store.events(conn, ended.seq) if e.kind == "notice"]
    finally:
        conn.close()
    # A base job tells the chains of the jobs holding for it.
    assert told.detail["to"] == [f"lead-{j}" for j in "abcdef"]
    assert "base-not-done" in told.detail["text"]
    build = builds()[-1]
    assert build.state == "failed" and "failed" in (build.why or "")
    # Its held jobs were released and start fresh, naming the failed build.
    a = find("a")
    assert a.state == "running"
    assert a.last_run["fresh_because"] == [f"its base build {base.job_id} failed"]


def test_a_wrap_mark_does_not_put_a_base_build_in_the_failure_wait_or_latch(
        world, monkeypatch):
    class WrapRoom(Room):
        def room(self, harness, rule):
            return {"has_room": True, "wrap": True, "reason": "room",
                    "why": "5h at 85%"}

    class Turns:
        def __init__(self):
            self.steers = []

        def find(self, **where):
            return self

        def steer(self, text, **where):
            self.steers.append(text)
            return SimpleNamespace(wait_started=lambda timeout_s:
                                   SimpleNamespace(KIND="started"))

        def close(self):
            pass

    turns = Turns()
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    limit = ('\n[rotation.c1.limit]\nmarks = [{ window = "5h", percent = 90 }]\n'
             'wrap_marks = [{ window = "5h", percent = 80 }]\n')
    world.write(extra=limit)
    for job_id in "abcdef":
        world.add(job_id)
    tick.tick(room_api=WrapRoom(), teller=None, launch=None, at=T0)
    base = base_job()
    assert base is not None
    if turns.steers:
        # Model the failure from the drift probe: a steered base writes `state: left`.
        finish(base, "left")
    tick.tick(room_api=WrapRoom(), teller=None, launch=None,
              at=T0 + timedelta(seconds=60))
    found = builds()
    assert turns.steers == []
    assert len(found) == 1 and found[0].state == "building"
    assert queue_store.failures_in_a_row(found, found[0].generation) == []
    assert {find(job_id).reason for job_id in "abcdef"} == {
        f"base-building {base.job_id}"}
    conn = store.connect()
    try:
        assert not any((event.once_key or "").startswith("base-latched:")
                       for event in queue_store.events_log(conn))
    finally:
        conn.close()


# -- forks ----------------------------------------------------------------------------------


def test_six_jobs_fork_a_ready_base_each_with_its_own_run(world):
    build = built(world)
    assert build.state == "ready" and build.session_id
    forked = [find(j) for j in "abcdef"]
    seen_ids, cwds = set(), set()
    for job in forked:
        run_ = job.last_run
        assert job.state == "running" and run_["n"] == 1
        assert run_["fork_of"] == build.session_id and "fresh_because" not in run_
        row = launch_row(run_["request_id"])
        assert row.fork_of == build.session_id and row.session_id != build.session_id
        assert row.values[api.STABLE_PREFIX] is True and row.values["warn_at"] == "2x"
        assert run_["session_id"] == row.session_id
        assert row.values["handoff_to"] == str(tick.handoff_path(job, run_))
        assert run_["bound_s"] == 14400
        seen_ids.add(row.session_id)
        cwds.add(row.cwd)
    assert len(seen_ids) == 6 and len(cwds) == 6
    argv = world.spawned[-1]["argv"]
    assert argv[argv.index("--resume") + 1] == build.session_id
    assert "--fork-session" in argv and FLAG in argv
    assert "Check one thing." in " ".join(argv)


def test_a_job_with_its_own_model_starts_fresh_naming_the_row(world):
    built(world, ids=("a", "b", "c", "d", "e", "f"))
    world.add("own", model="claude-opus-5-5")
    run(T0 + timedelta(seconds=120))
    assert find("own").last_run["fresh_because"] == ["model"]


def test_a_no_reuse_control_runs_fresh_beside_an_eligible_base_with_equal_rows(world):
    build = built(world)
    world.add("ctl", reuse=False)
    world.add("twin")
    run(T0 + timedelta(seconds=120))
    ctl, twin = find("ctl"), find("twin")
    assert ctl.last_run["fresh_because"] == ["reuse off"] and "fork_of" not in ctl.last_run
    assert twin.last_run["fork_of"] == build.session_id
    ctl_row = launch_row(ctl.last_run["request_id"])
    twin_row = launch_row(twin.last_run["request_id"])
    for name in ("model", "effort", "tools", "permission_mode", "extra_flags",
                 api.STABLE_PREFIX, "warn_at"):
        assert ctl_row.values.get(name) == twin_row.values.get(name), name


def test_a_refused_fork_launches_the_same_run_fresh(world):
    built(world, ids=("a", "b", "c", "d", "e", "f"))
    world.add("g")
    seen = []

    def launch(request, *, env=None):
        seen.append(request)
        if request.reuse is not None:
            raise api.ReuseMismatch(["model"])
        return api.launch(request, env=env)

    run(T0 + timedelta(seconds=120), launch=launch)
    g = find("g")
    assert [r.request_id for r in seen] == [g.last_run["request_id"]] * 2
    assert seen[1].reuse is None and g.last_run["fresh_because"] == ["reuse-mismatch"]
    assert g.last_run.get("fork_of") is None and g.state == "running"


def test_a_continuation_forks_the_base_again(world):
    build = built(world)
    a = find("a")
    finish(a, "left")
    run(T0 + timedelta(seconds=120))
    a = find("a")
    assert len(a.runs) == 2 and a.last_run["fork_of"] == build.session_id
    row = launch_row(a.last_run["request_id"])
    assert row.values.get("handoff") == str(tick.handoff_path(a, a.runs[0]))


# -- eligibility ---------------------------------------------------------------------------


def eligible(world: World, build: queue_store.Base, at: datetime, room=None
             ) -> str | None:
    conn = store.connect()
    try:
        ticking = tick._Tick(conn, env=None, room_api=room or Room(), teller=None,
                             launch=None, at=at)
        ticking._load_rotation()
        item = ticking.entries[0]
        bases = forkbase.Bases(ticking)
        now = bases.table_now(item, item.fork_base_for("check"))
        return bases.eligible(queue_store.get_base(conn, build.id), now)
    finally:
        conn.close()


@pytest.mark.parametrize(("kind", "ok"), [("warm", True), ("cold", False),
                                          ("unknown", False), ("load-failed", False),
                                          (None, True)])
def test_cache_readings_decide_warmth(world, monkeypatch, kind, ok):
    build = built(world)
    monkeypatch.setattr(forkbase, "cache_kind", lambda row, session_id, env: kind)
    why = eligible(world, build, T0 + timedelta(seconds=120))
    assert (why is None) == ok
    if not ok:
        assert kind in why


class RootedCache:
    """Cache's interface as far as the base reading uses it: it records each read and
    says where Claude writes transcripts."""

    def __init__(self) -> None:
        self.reads: list[tuple] = []

    @staticmethod
    def projects_root(env):
        return env["CLAUDE_CONFIG_DIR"] + "/projects"

    def read(self, harness, session_id, **kw):
        self.reads.append((harness, session_id, kw))
        return type("Clock", (), {"kind": "warm"})()


def test_cache_reads_the_base_session_under_its_launch_roots(world, monkeypatch):
    from moxi import modules

    seat = world.root / "seat"
    seat.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(seat))
    build = built(world)
    cache = RootedCache()
    available, load = modules.available, modules.load
    monkeypatch.setattr(modules, "available",
                        lambda name: name == "cache" or available(name))
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: type(
        "Found", (), {"ok": True, "api": cache})() if name == "cache"
        else load(name, interface=interface))
    monkeypatch.setattr(forkbase, "cache_kind", CACHE_KIND)
    assert eligible(world, build, T0 + timedelta(seconds=120)) is None
    [(harness, session_id, kw)] = cache.reads
    assert (harness, session_id) == ("claude", build.session_id)
    assert launch_row(build.request_id).session_id == build.session_id
    assert Path(kw["projects_root"]) == seat / "projects"


def test_without_cache_the_configured_age_decides(world):
    build = built(world)
    assert eligible(world, build, T0 + timedelta(seconds=60 + 3299)) is None
    assert "max_age_s" in eligible(world, build, T0 + timedelta(seconds=60 + 3300))


def test_a_moved_ref_changed_inputs_or_rows_make_a_new_generation(world):
    build = built(world)
    world.rule.write_text("Check differently.\n")
    assert eligible(world, build, T0 + timedelta(seconds=90)) == \
        "its brief or inputs changed"
    world.rule.write_text("Check carefully.\n")
    (world.repo / "more.md").write_text("more\n")
    git(world.repo, "add", ".")
    git(world.repo, "commit", "-q", "-m", "two")
    assert "moved from" in eligible(world, build, T0 + timedelta(seconds=90))
    git(world.repo, "reset", "-q", "--hard", "HEAD~1")
    world.write(extra='\n[defaults]\nmodel = "claude-sonnet-5-5"\n')
    assert eligible(world, build, T0 + timedelta(seconds=90)) == \
        "its resolved rows changed"


def test_a_changed_usage_account_makes_a_new_generation_its_jobs_dont_fork(world):
    room = AccountRoom(world.root / "accounts")
    build = built(world, account="one", room=room)
    a = find("a")
    assert a.last_run["fork_of"] == build.session_id and a.last_run["usage_account"] == "one"
    assert eligible(world, build, T0 + timedelta(seconds=90), room) is None
    world.write(account="two")
    assert eligible(world, build, T0 + timedelta(seconds=90), room) == \
        "its resolved rows changed"
    world.add("g")
    run(T0 + timedelta(seconds=120), room=room)
    g = find("g")
    assert g.state == "running" and g.last_run["usage_account"] == "two"
    assert g.last_run.get("fork_of") is None
    assert g.last_run["fresh_because"] == ["1 of min_jobs 6 jobs wait"]
    row = launch_row(g.last_run["request_id"])
    assert row.fork_of is None


def test_an_expired_base_is_rebuilt_for_expiry_and_a_new_commit_for_generation(world):
    built(world)
    for job_id in "ghijkl":
        world.add(job_id)
    run(T0 + timedelta(seconds=60 + 3300))
    assert builds()[-1].cause == "expiry"
    finish(base_job())
    run(T0 + timedelta(seconds=60 + 3360))
    (world.repo / "more.md").write_text("more\n")
    git(world.repo, "add", ".")
    git(world.repo, "commit", "-q", "-m", "two")
    for job_id in "mnopqr":
        world.add(job_id)
    run(T0 + timedelta(seconds=60 + 3420))
    assert [b.cause for b in builds()] == ["first", "expiry", "generation"]


# -- budget and failures ---------------------------------------------------------------------


def add_build(world: World, state: str, minutes: int, generation_of=None) -> None:
    """A finished build of the table's current generation, `minutes` after T0."""
    conn = store.connect()
    try:
        ticking = tick._Tick(conn, env=None, room_api=Room(), teller=None, launch=None,
                             at=T0)
        ticking._load_rotation()
        item = ticking.entries[0]
        now = forkbase.Bases(ticking).table_now(item, item.fork_base_for("check"))
        at = store.stamp(T0 + timedelta(minutes=minutes))
        job, base = queue_store.add_base(
            conn, key=now.key, generation=generation_of or now.generation, oid=now.oid,
            inputs_digest=now.inputs, rows_digest=now.rows_digest, cause="first",
            job_id=f"b-{minutes}", harness="claude", cwd=str(world.repo), brief="b",
            settings=forkbase.base_settings(item, item.fork_base_for("check")), at=at)
        queue_store.update(conn, job.seq, state="failed", at=at)
        queue_store.end_base(conn, base.id, state, why="test", at=at)
    finally:
        conn.close()


def test_a_spent_budget_sends_jobs_fresh_with_one_notice(world):
    time_settings("Asia/Kolkata", "12-hour")
    world.write(table=world.table(builds_per_day=2))
    add_build(world, "ready", 0, generation_of="old")
    add_build(world, "ready", 10, generation_of="older")
    for job_id in "abcdef":
        world.add(job_id)
    run(T0 + timedelta(minutes=20))
    assert base_job().job_id.startswith("b-")  # no new base job
    assert find("a").last_run["fresh_because"] == ["builds_per_day spent"]
    conn = store.connect()
    try:
        notes = [e for e in queue_store.events_log(conn) if e.kind == "notice"
                 and (e.once_key or "").startswith("base-budget:")]
    finally:
        conn.close()
    assert len(notes) == 1 and "2 first" in notes[0].detail["text"]
    leaves = (T0 + timedelta(days=1)).timestamp()
    assert f"until {moxi_times.moment(leaves, show_seconds=True)}, when the oldest build leaves" in notes[0].detail["text"]


@pytest.mark.parametrize(("clock", "until"), [("12-hour", "2026-12-02 5:30:00 PM"),
                                              ("24-hour", "2026-12-02 17:30:00")])
def test_the_budget_notice_says_when_it_frees_in_the_setting(world, clock, until):
    time_settings("Asia/Kolkata", clock)
    world.write(table=world.table(builds_per_day=2))
    add_build(world, "ready", 0, generation_of="old")
    add_build(world, "ready", 10, generation_of="older")
    for job_id in "abcdef":
        world.add(job_id)
    run(T0 + timedelta(minutes=20))
    conn = store.connect()
    try:
        [note] = [e for e in queue_store.events_log(conn) if e.kind == "notice"
                  and (e.once_key or "").startswith("base-budget:")]
    finally:
        conn.close()
    text = note.detail["text"]
    assert f"its jobs start fresh until {until}, when the oldest build" in text
    assert_no_raw_times(text, clock)


@pytest.mark.parametrize(("failures", "minutes_after", "made"), [
    (1, 0.5, False), (1, 1.5, True), (2, 4, False), (2, 6, True), (3, 600, False)])
def test_failures_wait_60_then_300_seconds_and_latch_at_the_third(
        world, failures, minutes_after, made):
    world.write()
    for n in range(failures):
        add_build(world, "failed", n)
    for job_id in "abcdef":
        world.add(job_id)
    run(T0 + timedelta(minutes=failures - 1 + minutes_after))
    assert (len(builds()) == failures + 1) == made
    if failures == 3:
        assert find("a").last_run["fresh_because"] == ["generation latched"]


def test_a_success_resets_the_failure_count(world):
    world.write()
    add_build(world, "failed", 0)
    add_build(world, "failed", 1)
    add_build(world, "ready", 2)
    add_build(world, "failed", 3)
    add_build(world, "failed", 4)
    for job_id in "abcdef":
        world.add(job_id)
    run(T0 + timedelta(minutes=10))
    assert builds()[-1].state == "building" and builds()[-1].cause == "retry"


def test_the_third_failure_in_a_row_latches_with_one_notice(world):
    world.write()
    add_build(world, "failed", 0)
    add_build(world, "failed", 1)
    for job_id in "abcdef":
        world.add(job_id)
    run(T0 + timedelta(minutes=10))
    base = base_job()
    finish(base, "blocked: no")
    run(T0 + timedelta(minutes=11))
    conn = store.connect()
    try:
        notes = [e for e in queue_store.events_log(conn)
                 if (e.once_key or "").startswith("base-latched:")]
    finally:
        conn.close()
    assert len(notes) == 1 and "reuse is off for that generation" in notes[0].detail["text"]
    assert find("a").last_run["fresh_because"] == [f"its base build {base.job_id} failed"]


def test_the_sweep_keeps_a_latched_generation(world):
    world.write()
    for n in range(3):
        add_build(world, "failed", n)
    add_build(world, "failed", 3, generation_of="other")
    conn = store.connect()
    try:
        gone = queue_store.sweep(conn, 1, at=store.stamp(T0 + timedelta(days=3)))
    finally:
        conn.close()
    assert gone["queue_bases"] == 1 and len(builds()) == 3


# -- the switch and the verb -----------------------------------------------------------------


def test_reuse_unavailable_sends_every_job_fresh(world, monkeypatch):
    monkeypatch.setattr(forkbase, "reuse_unavailable", lambda: "usage interface 8 can't "
                        "be loaded")
    world.write()
    for job_id in "abcdef":
        world.add(job_id)
    run()
    assert base_job() is None
    assert find("a").last_run["fresh_because"] == ["usage interface 8 can't be loaded"]


def test_reuse_needs_the_layout_flag_usage_8_and_turns(monkeypatch):
    from moxi import modules

    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda env=None: False)
    assert FLAG in forkbase.reuse_unavailable()
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda env=None: True)
    loads = {}

    def load(name, *, interface=None):
        loads[name] = interface
        return type("Found", (), {"ok": name != "turns", "api": object()})()

    monkeypatch.setattr(modules, "load", load)
    assert forkbase.reuse_unavailable() == "turns interface 2 can't be loaded"
    assert loads == {"usage": 8, "turns": 2}
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: type(
        "Found", (), {"ok": True, "api": object()})())
    assert forkbase.reuse_unavailable() is None


def test_queue_add_no_reuse_is_a_setting_shown_and_refused_on_a_command(world, capsys):
    world.write()
    job = world.add("ctl", reuse=False)
    assert job.settings["reuse"] is False
    assert any("reuse False" in line for line in queue.show("ctl").lines)
    with pytest.raises(queue.QueueRefused) as refused:
        queue.add(queue.Asked(command=True, argv=["true"], reuse=False,
                              caller_cwd=str(world.root)))
    assert refused.value.code == "command-takes-no-reuse"
    assert cli.main(["queue", "add", "--brief-file", str(world.job_brief), "--id", "c2",
                     "--work", "check", "--cwd", str(world.root), "--no-reuse"]) == 0
    assert find("c2").settings["reuse"] is False


# -- the paired gate ---------------------------------------------------------------------------


def gate_runs(*, fresh_write=180_000, fork_write=125_000, base_write=100_000,
              fallback: str | None = None) -> list[forkbase.GateRun]:
    def at(minute: int) -> str:
        return store.stamp(T0 + timedelta(minutes=minute))

    out = [forkbase.GateRun(c, "fresh", f"f{c}", 9, 7_750_000, fresh_write, at(n), at(n + 1))
           for n, c in enumerate("ABC")]
    out.append(forkbase.GateRun(None, "base", "base", 5, 1_750_000, base_write, at(10),
                                at(11), base_cause="first"))
    out += [forkbase.GateRun(c, "fork", f"k{c}", 7, 6_075_000, fork_write, at(12), at(20),
                             fresh_because=(fallback,) if fallback and c == "F" else ())
            for c in "ABCDEF"]
    out += [forkbase.GateRun(c, "fresh", f"f{c}", 9, 7_750_000, fresh_write, at(30 + n),
                             at(31 + n)) for n, c in enumerate("DEF")]
    return out


def test_the_modeled_cohort_passes_the_gate():
    record = forkbase.gate(gate_runs())
    assert record["verdict"] == "pass" and record["base_builds"] == 1
    assert record["fork_write_per_check"] == pytest.approx((100_000 + 6 * 125_000) / 6)
    assert record["forks"] == 6 and record["fresh_fallbacks"] == []


def test_a_rebuild_and_a_fresh_fallback_are_charged_to_the_fork_side():
    runs = gate_runs(fork_write=125_000, fallback="model")
    runs.append(forkbase.GateRun(None, "base", "base2", 5, 1_750_000, 100_000,
                                 runs[3].started_at, runs[3].ended_at,
                                 base_cause="expiry"))
    record = forkbase.gate(runs)
    assert record["verdict"] == "fail" and record["rebuilds"] == 1
    assert record["builds_by_cause"] == {"first": 1, "expiry": 1}
    assert record["fresh_fallbacks"] == [{"check": "F", "session_id": "kF",
                                          "fresh_because": ["model"]}]


def test_changed_inputs_or_overlapping_phases_are_inconclusive():
    assert forkbase.gate(gate_runs(), generations=["g1", "g2"])["verdict"] == \
        "inconclusive"
    runs = gate_runs()
    late = runs[-1]
    runs[-1] = forkbase.GateRun(late.check, late.side, late.session_id, 1, 1, 1,
                                runs[4].started_at, late.ended_at)
    record = forkbase.gate(runs)
    assert record["verdict"] == "inconclusive" and record["why"] == ["the phases overlap"]
