"""The run queue's fork bases: the table's checks, repository identity, the base job and
the asks that make it, forks of an eligible base under every gate, fresh starts that never
wait, displacement, eligibility readings, the build budget and the failure latch, and the
paired gate."""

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
from moxi_launcher import (api, catalog, cli, forkbase, live, presets, queue, queue_store,
                           rotation, store, targets, tick, wrapup)
from moxi_launcher import brief as brief_result
from moxi_launcher import round_step

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
FLAG = "--exclude-dynamic-system-prompt-sections"
#: The real cache reading and reuse check, before the `world` fixture stands them in.
CACHE_CLOCK = forkbase.cache_clock
REUSE_UNAVAILABLE = forkbase.reuse_unavailable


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
                  **over}
        return "\n[[rotation.c1.fork_base]]\n" + "".join(
            f"{k} = {_toml(v)}\n" for k, v in values.items())

    def write(self, *, table: str | None = None, max_running: int = 20,
              accepts: tuple[str, ...] = ("check", "build"), extra: str = "",
              wall_clock_s: int | None = None, account: str | None = None,
              preset: str | None = None) -> None:
        text = (f"[rotation.c1]\nharness = \"claude\"\nmax_running = {max_running}\n"
                f"accepts = {_toml(list(accepts))}\n"
                + (f"preset = \"{preset}\"\n" if preset else "")
                + (f"wall_clock_s = {wall_clock_s}\n" if wall_clock_s is not None else "")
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
    monkeypatch.setattr(forkbase, "cache_clock", reads("warm"))
    return World(tmp_path, monkeypatch)


def reads(kind: str | None, age_s: float | None = None):
    """A stand-in for cache's reading of every session: `kind`, with a clock of `age_s`
    (0 for `warm` and `cold` when not given); no cache at all for None."""
    if kind is None:
        return lambda row, session_id, env: None
    if age_s is None and kind in ("warm", "cold"):
        age_s = 0.0
    return lambda row, session_id, env: forkbase.Reading(kind, age_s)


class Room:
    def room(self, harness, rule, *, usage_account=None):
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


def assert_queue_marks(row: store.LaunchRow, job: queue_store.Job, run_) -> None:
    """The run was given the queue marks, whose way out is the
    queue and whose hand-off file is the run's own."""
    assert (row.values["warn_at"], row.values["stop_at"]) == ("1x", "1.5x")
    assert run_["marks"] == {"warn_at": "1x", "stop_at": "1.5x"}
    assert (row.env["MOXI_USAGE_WARN_AT"], row.env["MOXI_USAGE_STOP_AT"]) == ("1x", "1.5x")
    assert row.env["MOXI_USAGE_STOP_WAY_OUT"] == "queue"
    assert row.env["MOXI_USAGE_STOP_HANDOFF"] == str(tick.handoff_path(job, run_))
    # The self-relaunch stop's folder is usage's own to derive; the queue gives the file.
    assert "MOXI_USAGE_STOP_HANDOFFS" not in row.env
    assert "MOXI_USAGE_CROSSING_AT" not in row.env


def built(world: World, *, ids=("a", "b", "c", "d", "e", "f"), account=None,
          room=None) -> queue_store.Base:
    """A base made on the first job's ask and built, ready; then `ids` queued and walked,
    each forking it."""
    world.write(account=account)
    world.add("first")
    run(room=room)
    base = base_job()
    assert base is not None and base.state == "running"
    finish(base)
    for job_id in ids:
        world.add(job_id)
    run(T0 + timedelta(seconds=60), room=room)
    return builds()[-1]


def asked() -> list[queue_store.Demand]:
    conn = store.connect()
    try:
        return queue_store.demands(conn)
    finally:
        conn.close()


def make_version_11(conn) -> None:
    """Put the current test log's two base tables back in their version 11 shape, and
    take off the launch log's later column that no step before it rebuilds."""
    conn.executescript("""
        ALTER TABLE launches DROP COLUMN title;
        CREATE TABLE queue_bases_old (
          id INTEGER PRIMARY KEY AUTOINCREMENT, entry TEXT NOT NULL, work TEXT NOT NULL,
          common_dir TEXT NOT NULL, generation TEXT NOT NULL, oid TEXT NOT NULL,
          inputs_digest TEXT NOT NULL, rows_digest TEXT NOT NULL, cause TEXT NOT NULL,
          state TEXT NOT NULL CHECK (state IN
            ('building','ready','failed','expired','displaced')),
          why TEXT, job_seq INTEGER, job_id TEXT, request_id TEXT, session_id TEXT,
          started_at TEXT NOT NULL, ended_at TEXT
        );
        INSERT INTO queue_bases_old
          SELECT id, entry, work, common_dir, generation, oid, inputs_digest, rows_digest,
            cause, state, why, job_seq, job_id, request_id, session_id, started_at, ended_at
          FROM queue_bases ORDER BY id;
        DROP TABLE queue_bases;
        ALTER TABLE queue_bases_old RENAME TO queue_bases;
        CREATE INDEX queue_bases_key ON queue_bases(entry, work, common_dir, id);
        CREATE TABLE queue_base_demand_old (
          entry TEXT NOT NULL, work TEXT NOT NULL, common_dir TEXT NOT NULL,
          cause TEXT NOT NULL, job_id TEXT, notify TEXT, at TEXT NOT NULL,
          PRIMARY KEY (entry, work, common_dir)
        );
        INSERT INTO queue_base_demand_old
          SELECT entry, work, common_dir, cause, job_id, notify, at
          FROM queue_base_demand;
        DROP TABLE queue_base_demand;
        ALTER TABLE queue_base_demand_old RENAME TO queue_base_demand;
        PRAGMA user_version = 11;
    """)


# -- the table's checks --------------------------------------------------------------------


def test_no_entry_has_a_base_without_a_table(world):
    world.write(table="")
    item = rotation.entries(presets.read())[0]
    assert item.fork_bases == () and item.fork_bases_for("check") == ()
    assert item.as_json()["fork_base"] == []


def test_a_table_reads_with_its_defaults(world):
    world.write()
    found = presets.read()
    item = rotation.entries(found)[0]
    [base] = item.fork_bases_for("check")
    assert base.model is None and base.builds_per_day == 8
    assert set(base.as_json()) == set(rotation.FORK_BASE_KEYS)
    assert rotation.check_entry(item, found) == []


@pytest.mark.parametrize("over", [
    {"min_jobs": 6}, {"max_age_s": 3300}, {"min_jobs": 1}, {"min_jobs": 21},
    {"max_age_s": 0}, {"max_age_s": -5}, {"min_jobs": "many"},
    {"min_jobs": 6, "max_age_s": 3300},
])
def test_old_min_jobs_and_max_age_s_are_warned_and_ignored(world, over):
    world.write(table=world.table(**over))
    found = presets.read()
    item = rotation.entries(found)[0]
    problems = rotation.check_entry(item, found)
    assert sorted((p.key, p.code, p.level) for p in problems) == sorted(
        (f"fork_base[0].{key}", rotation.IGNORED, presets.WARNING) for key in over)
    assert all("ignored" in p.problem for p in problems)
    # Nothing of either is kept: the table reads as one without them.
    world.write()
    [plain] = rotation.entries(presets.read())[0].fork_bases_for("check")
    assert item.fork_bases_for("check") == (plain,)
    assert not hasattr(plain, "min_jobs") and not hasattr(plain, "max_age_s")


@pytest.mark.parametrize(("over", "key", "code"), [
    ({"work": "draft"}, "fork_base[0].work", "fork-base-work"),
    ({"ref": "-x"}, "fork_base[0].ref", "bad-value"),
    ({"repo": "relative/repo"}, "fork_base[0].repo", "bad-value"),
    ({"brief_file": "brief.md"}, "fork_base[0].brief_file", "bad-value"),
    ({"inputs": ["input.md"]}, "fork_base[0].inputs", "bad-value"),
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


def test_one_repository_and_work_takes_one_table_per_model(world):
    world.write(table=world.table(model="opus") + world.table(model="sonnet"))
    found = presets.read()
    item = rotation.entries(found)[0]
    assert rotation.check_entry(item, found) == []
    assert [table.as_json()["model"] for table in item.fork_bases] == ["opus", "sonnet"]

    for tables in ((world.table(model="opus") + world.table(model="opus")),
                   (world.table() + world.table()),
                   (world.table() + world.table(model=""))):
        world.write(table=tables)
        problems = rotation.check_entry(rotation.entries(presets.read())[0], presets.read())
        assert [(problem.key, problem.code) for problem in problems] == [
            ("fork_base[1].model", "fork-base-twice")]


def test_a_table_model_is_checked_as_a_launch_model(world):
    world.write(table=world.table(model=1))
    [problem] = rotation.check_entry(rotation.entries(presets.read())[0], presets.read())
    with pytest.raises(catalog.BadValue) as caught:
        catalog.row("claude", "model").check(1)
    assert (problem.key, problem.code, problem.problem, problem.hint) == (
        "fork_base[0].model", caught.value.code, caught.value.problem, caught.value.hint)


def test_a_model_table_builds_on_that_model_and_two_models_keep_separate_bases(
        world, monkeypatch):
    world.write(table=world.table(model="opus") + world.table(model="sonnet"))
    world.add("opus-ask", model="opus")
    world.add("sonnet-ask", model="sonnet")
    done = run()
    first_job = base_job()
    assert f"made base job {first_job.job_id} for c1/check model opus (first)" in done.lines
    assert first_job.settings["model"] == "opus"
    assert [(base.model, base.state) for base in builds()] == [("opus", "building")]
    assert [(demand.model, demand.cause) for demand in asked()] == [("sonnet", "first")]

    finish(first_job)
    run(T0 + timedelta(seconds=60))
    second_job = base_job()
    assert second_job.job_id != first_job.job_id and second_job.settings["model"] == "sonnet"
    finish(second_job)
    run(T0 + timedelta(seconds=120))
    assert [(base.model, base.state) for base in builds()] == [
        ("opus", "ready"), ("sonnet", "ready")]

    monkeypatch.setattr(api, "reuse_mismatch", lambda request, request_id, env=None: ())
    monkeypatch.setattr(api, "_mismatches",
                        lambda request, resolved, parent_request_id, env=None: ())
    world.add("opus-fork", model="opus")
    world.add("sonnet-fork", model="sonnet")
    run(T0 + timedelta(seconds=180))
    by_model = {base.model: base for base in builds()}
    opus_run = find("opus-fork").last_run
    sonnet_run = find("sonnet-fork").last_run
    assert opus_run["fork_base"] is not None, opus_run.get("fresh_because")
    assert sonnet_run["fork_base"] is not None, sonnet_run
    assert opus_run["fork_base"]["base"] == by_model["opus"].id
    assert sonnet_run["fork_base"]["base"] == by_model["sonnet"].id


@pytest.mark.parametrize("models", [(None, "opus"), ("opus", None)])
def test_the_first_of_a_no_model_and_default_model_pair_serves_the_jobs(world, models):
    project = '\n[project.p]\nharness = "claude"\nmodel = "opus"\n'
    tables = [world.table() if model is None else world.table(model=model)
              for model in models]
    world.write(table="".join(tables), preset="project.p", extra=project)
    world.add("ask")
    run()
    [base] = builds()
    assert base.model == (models[0] or "")
    assert base_job().settings.get("model") == models[0]
    assert asked() == []


def test_a_job_in_another_repository_names_the_repository_not_the_model(world):
    other = world.root / "other"
    other.mkdir()
    git(other, "init", "-q", "-b", "main")
    (other / "x.md").write_text("x\n")
    git(other, "add", ".")
    git(other, "commit", "-q", "-m", "one")
    world.write(table=world.table(model="opus") + world.table(model="sonnet"))
    queue.add(queue.Asked(brief_file=str(world.job_brief), job_id="away",
                          harness="claude", cwd=str(other), caller_cwd=str(world.root),
                          work="check", model="opus"))
    run()
    assert find("away").last_run["fresh_because"] == ["another repository"]
    assert builds() == [] and asked() == []


def two_models_built(world, monkeypatch, *, ready: int) -> queue_store.Job:
    """Tables for opus and sonnet, the first `ready` of their bases ready, no ordinary job
    left running. Returns the last base job."""
    monkeypatch.setattr(api, "reuse_mismatch", lambda request, request_id, env=None: ())
    monkeypatch.setattr(api, "_mismatches",
                        lambda request, resolved, parent_request_id, env=None: ())
    world.write(table=world.table(model="opus") + world.table(model="sonnet"))
    for model in ("opus", "sonnet"):
        world.add(f"{model}-ask", model=model)
    run()
    for job_id in ("opus-ask", "sonnet-ask"):
        finish(find(job_id))
    finish(base_job())
    run(T0 + timedelta(seconds=60))
    if ready == 2:
        finish(base_job())
        run(T0 + timedelta(seconds=120))
    return base_job()


def test_a_cold_base_of_one_model_expires_and_the_others_is_forked(world, monkeypatch):
    two_models_built(world, monkeypatch, ready=2)
    opus, sonnet = builds()
    assert [(opus.model, opus.state), (sonnet.model, sonnet.state)] == [
        ("opus", "ready"), ("sonnet", "ready")]
    monkeypatch.setattr(forkbase, "cache_clock", by_session({
        opus.session_id: forkbase.Reading("cold", 400.0),
        sonnet.session_id: forkbase.Reading("warm", 30.0)}))
    world.add("opus-next", model="opus")
    world.add("sonnet-next", model="sonnet")
    run(T0 + timedelta(seconds=180))
    states = {base.id: base.state for base in builds()}
    assert (states[opus.id], states[sonnet.id]) == ("expired", "ready")
    assert find("opus-next").last_run.get("fork_base") is None
    assert find("sonnet-next").last_run["fork_base"]["base"] == sonnet.id


def test_displacing_the_base_of_one_model_leaves_the_others_ready(world, monkeypatch):
    building = two_models_built(world, monkeypatch, ready=1)
    assert building.settings["model"] == "sonnet" and building.state == "running"
    world.write(table=world.table(model="opus") + world.table(model="sonnet"),
                max_running=1)
    world.add("j", model="opus")
    run(T0 + timedelta(seconds=120))
    assert [(base.model, base.state) for base in builds()] == [
        ("opus", "ready"), ("sonnet", "displaced")]
    assert find("j").last_run["fork_base"]["base"] == builds()[0].id
    assert [demand.model for demand in asked()] == ["sonnet"]


def test_an_alias_table_does_not_match_a_job_naming_a_full_model_id(world):
    world.write(table=world.table(model="opus"))
    world.add("full", model="claude-opus-5-5")
    run()
    assert find("full").last_run["fresh_because"] == ["model"]
    assert builds() == [] and asked() == []


def test_models_keep_separate_budgets_failures_and_latches(world):
    world.write(table=world.table(model="opus", builds_per_day=3)
                + world.table(model="sonnet", builds_per_day=1))
    conn = store.connect()
    try:
        ticking = tick._Tick(conn, env=None, room_api=Room(), teller=None, launch=None,
                             at=T0)
        ticking._load_rotation()
        item = ticking.entries[0]
        bases = forkbase.Bases(ticking)
        tables = {table.model: bases.table_now(item, table) for table in item.fork_bases}
        opus, sonnet = tables["opus"], tables["sonnet"]
        for n in range(3):
            _, built_base = bases.make(opus, "retry")
            queue_store.end_base(conn, built_base.id, "failed", why=f"failure {n}",
                                 at=store.stamp(T0 + timedelta(seconds=n)))
        assert bases.blocked(queue_store.bases(conn, opus.key), opus) == "generation latched"
        assert queue_store.bases(conn, sonnet.key) == []
        assert bases.blocked([], sonnet) is None

        _, sonnet_base = bases.make(sonnet, "first")
        queue_store.end_base(conn, sonnet_base.id, "ready", request_id="request",
                             session_id="session", at=store.stamp(T0))
        assert bases.blocked(queue_store.bases(conn, sonnet.key), sonnet) \
            == "builds_per_day spent"
        assert queue_store.bases(conn, opus.key)[0].state == "failed"
    finally:
        conn.close()


def test_a_ready_no_model_base_is_forked_after_the_version_12_migration(
        world, monkeypatch):
    build = built(world, ids=())
    assert build.state == "ready" and build.model == ""
    conn = store.connect()
    try:
        make_version_11(conn)
    finally:
        conn.close()

    monkeypatch.setattr(api, "reuse_mismatch", lambda request, request_id, env=None: ())
    monkeypatch.setattr(api, "_mismatches",
                        lambda request, resolved, parent_request_id, env=None: ())
    world.add("after-migration")
    run(T0 + timedelta(seconds=120))
    assert find("after-migration").last_run["fork_base"]["base"] == build.id


def test_a_waiting_base_is_still_checked_against_its_own_table_after_migration(world):
    world.write()
    world.add("ask")
    run()
    waiting = base_job()
    conn = store.connect()
    try:
        waiting = queue_store.update(
            conn, waiting.seq, state="waiting", entry=None, request_id=None, place=None,
            runs=[])
        make_version_11(conn)
    finally:
        conn.close()

    conn = store.connect()
    try:
        ticking = tick._Tick(conn, env=None, room_api=Room(), teller=None, launch=None,
                             at=T0 + timedelta(seconds=60))
        ticking._load_rotation()
        migrated = queue_store.get(conn, waiting.seq)
        assert migrated.state == "waiting"
        assert forkbase.Bases(ticking).refusal(migrated) is None
        [base] = builds()
        assert base.model == "" and base.job_seq == migrated.seq
    finally:
        conn.close()


def test_a_table_in_each_repository_serves_its_own_jobs(world):
    other = world.root / "other"
    other.mkdir()
    git(other, "init", "-q", "-b", "main")
    (other / "x.md").write_text("x\n")
    git(other, "add", ".")
    git(other, "commit", "-q", "-m", "one")
    world.write(table=world.table() + world.table(repo=str(other)))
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
    assert find("p").last_run["fresh_because"] == ["no base yet"]
    finish(base)
    wt = world.root / "o-r"
    git(other, "worktree", "add", "-q", "-b", "r", str(wt))
    queue.add(queue.Asked(brief_file=str(world.job_brief), job_id="r", harness="claude",
                          cwd=str(wt), caller_cwd=str(world.root), work="check"))
    run(T0 + timedelta(seconds=60))
    assert builds()[0].state == "ready"
    assert find("r").last_run["fork_of"] == builds()[0].session_id
    # A job of the first repository is decided by the first table, not the second.
    world.add("a")
    run(T0 + timedelta(seconds=120))
    first = base_job()
    assert first.cwd == str(world.repo) and builds()[-1].common_dir == \
        forkbase.common_dir(str(world.repo))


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


def test_jobs_with_no_base_start_fresh_at_once_and_their_ask_makes_one_base_job(world):
    world.write()
    for job_id in "abcdef":
        world.add(job_id, notify=f"lead-{job_id}")
    done = run()
    for job_id in "abcdef":
        job = find(job_id)
        assert job.state == "running" and job.reason is None
        assert job.last_run["fresh_because"] == ["no base yet"]
    base = base_job()
    assert base is not None and base.state == "running" and base.entry == "c1"
    assert base.actor == "queue" and base.cwd == str(world.repo)
    assert {k: base.settings.get(k) for k in ("preset", "model", "effort", "add_dir",
                                              "max_budget_usd", "declaration",
                                              "wall_clock_s")} == dict.fromkeys(
        ("preset", "model", "effort", "add_dir", "max_budget_usd", "declaration",
         "wall_clock_s"))
    assert base.last_run["bound_from"] == "entry"
    # Its notices go to the first job that asked.
    assert base.notify == "lead-a" and set(base.settings["base"]) == {"id", "entry"}
    assert "Read the repository's rules." in base.brief and "state: done" in base.brief
    assert str(world.rule) in base.brief and "Check one thing." not in base.brief
    row = launch_row(base.last_run["request_id"])
    assert row.values[api.STABLE_PREFIX] is True
    assert_queue_marks(row, base, base.last_run)
    assert FLAG in world.spawned[-1]["argv"]
    [build] = builds()
    assert (build.cause, build.state, build.job_id) == ("first", "building", base.job_id)
    assert asked() == []
    assert any(line.startswith(f"made base job {base.job_id}") for line in done.lines)


def test_a_no_reuse_job_makes_no_base_and_is_never_held_or_forked(world):
    world.write()
    world.add("ctl", reuse=False)
    run()
    assert base_job() is None and builds() == [] and asked() == []
    assert find("ctl").last_run["fresh_because"] == ["reuse off"]


def test_a_base_job_waits_on_a_busy_place_like_any_job(world):
    world.write()
    world.add("inside", worktree=".", work="build")  # the repository itself, running
    for job_id in "abcdef":
        world.add(job_id)
    run()
    base = base_job()
    assert find("inside").state == "running"
    assert {find(j).state for j in "abcdef"} == {"running"}
    assert base.state == "waiting" and base.reason == "folder-busy inside"


def test_a_base_job_walks_after_ordinary_jobs_in_added_order(world):
    world.write()
    world.add("inside", worktree=".", work="build")  # the repository itself, running
    world.add("a")
    run()
    base = base_job()
    assert base.state == "waiting" and base.reason == "folder-busy inside"
    world.add("late", worktree=".", work="build")  # queued after the base, same folder
    conn = store.connect()
    try:
        queue_store.write_first_ranks(conn, ["late"])
    finally:
        conn.close()
    order = [j.job_id for j in queue_store.walk_order(jobs()) if j.state == "waiting"]
    assert order == ["late", base.job_id]
    # The folder frees: the ordinary job takes it first, the base waits behind it.
    finish(find("inside"))
    run(T0 + timedelta(seconds=60))
    assert find("late").state == "running"
    assert find(base.job_id).reason == "folder-busy late"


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
    world.add("g")
    run(T0 + timedelta(seconds=30))
    ended = find(base.job_id)
    assert (ended.state, ended.reason) == ("failed", "base-not-done")
    conn = store.connect()
    try:
        [told] = [e for e in queue_store.events(conn, ended.seq) if e.kind == "notice"]
    finally:
        conn.close()
    # A base job tells the first job that asked for it.
    assert told.detail["to"] == ["lead-a"]
    assert "base-not-done" in told.detail["text"]
    build = builds()[-1]
    assert build.state == "failed" and "failed" in (build.why or "")
    # A later job starts fresh at once, inside the failed build's wait, and asks nothing.
    g = find("g")
    assert g.state == "running" and g.last_run["fresh_because"] == [
        "a failed build waits 60 s"]
    assert asked() == [] and len(builds()) == 1


def test_a_wrap_mark_does_not_put_a_base_build_in_the_failure_wait_or_latch(
        world, monkeypatch):
    class WrapRoom(Room):
        def room(self, harness, rule, *, usage_account=None):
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
    if (find(base.job_id).last_run or {}).get(wrapup.EVENT):
        # Model the failure from the drift probe: a steered base writes `state: left`.
        finish(base, "left")
    tick.tick(room_api=WrapRoom(), teller=None, launch=None,
              at=T0 + timedelta(seconds=60))
    found = builds()
    # The ordinary jobs run beside the base and may be asked; the base never is.
    assert not (find(base.job_id).last_run or {}).get(wrapup.EVENT)
    assert len(found) == 1 and found[0].state == "building"
    assert queue_store.failures_in_a_row(found, found[0].generation) == []
    assert {find(job_id).state for job_id in "abcdef"} == {"running"}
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
        assert row.values[api.STABLE_PREFIX] is True
        assert_queue_marks(row, job, run_)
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


def test_a_forked_build_job_is_stamped_with_its_own_build_rows(world):
    build = built(world)
    root = world.root / "hand-in"
    root.mkdir()
    round_name = "p/r"
    world.job_brief.write_text(
        f"Brief for round {round_name}, stage B1, role build; lead planner; "
        f"round folder {root}.\n\nBuild one slice.\n")
    world.add("own", hand_in_root=str(root), stop_at_commit=True)
    run(T0 + timedelta(seconds=120))
    own = find("own")
    assert own.last_run["fork_of"] == build.session_id
    row = launch_row(own.last_run["request_id"])
    assert (row.values["hand_in_root"], row.values["stop_at_commit"]) == (str(root), True)
    assert row.env["MOXI_USAGE_STOP_ROOT"] == str(root)
    assert row.env["MOXI_USAGE_STOP_AT_COMMIT"] == "1"
    assert_queue_marks(row, own, own.last_run)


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


def stopped(job: queue_store.Job, monkeypatch) -> None:
    """End a job's last run as its queue stop leaves it: the brief turn completed,
    no hand-off written, and usage reading the stop fired inside the run."""
    run_ = job.last_run
    path = tick.handoff_path(job, run_)
    assert not path.exists()
    result = brief_result.result_path(run_["request_id"])
    result.parent.mkdir(parents=True, exist_ok=True)
    result.write_text('{"outcome": "answer", "error": null, "turn": "brief", '
                      '"brief_completed": true}\n')
    row = launch_row(run_["request_id"])
    fired_at = store.parse_time(row.created_at).timestamp()
    monkeypatch.setattr(tick, "marks_fired", lambda row_, end: tick.MarksFired(
        fired_at, fired_at) if row_.request_id == row.request_id else tick.MarksFired())
    conn = store.connect()
    try:
        store.add_event(conn, "ended", {"status": 0, "signal": None, "at": store.now()},
                        request_id=run_["request_id"])
    finally:
        conn.close()


def test_a_fork_stopped_with_no_hand_off_forks_the_clean_base_again(world, monkeypatch):
    build = built(world)
    a = find("a")
    child = a.last_run["session_id"]
    stopped(a, monkeypatch)
    run(T0 + timedelta(seconds=120))
    a = find("a")
    first, second = a.runs
    assert first["end"]["outcome"] == "context-stop"
    assert first["context_handoff"].keys() == {"notice_at", "stop_at"}
    # The continuation forks the clean base, not the stopped child, with no hand-off to
    # carry, and is marked again from its own restart point.
    assert second["fork_of"] == build.session_id and second["session_id"] != child
    row = launch_row(second["request_id"])
    assert row.fork_of == build.session_id and not row.values.get("handoff")
    assert_queue_marks(row, a, second)


def test_a_base_whose_queue_stop_fired_without_done_fails(world, monkeypatch):
    world.write()
    world.add("first")
    run()
    base = base_job()
    stopped(base, monkeypatch)
    run(T0 + timedelta(seconds=30))
    ended = find(base.job_id)
    assert (ended.state, ended.reason) == ("failed", "base-not-done")
    assert builds()[-1].state == "failed"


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
        [table] = item.fork_bases_for("check")
        now = bases.table_now(item, table)
        return bases.eligible(queue_store.get_base(conn, build.id), now)
    finally:
        conn.close()


@pytest.mark.parametrize(("kind", "ok"), [("warm", True), ("cold", False),
                                          ("unknown", False), ("fresh", False),
                                          ("no-cache", False), ("load-failed", False),
                                          (None, False)])
def test_only_a_warm_reading_is_eligible(world, monkeypatch, kind, ok):
    build = built(world)
    monkeypatch.setattr(forkbase, "cache_clock", reads(kind))
    why = eligible(world, build, T0 + timedelta(seconds=120))
    assert (why is None) == ok
    if not ok:
        assert (kind or "can't read") in why


def test_warm_is_eligible_at_any_age(world):
    build = built(world)
    assert eligible(world, build, T0 + timedelta(days=30)) is None


@pytest.mark.parametrize("broken", ["raises", "no-clock"])
def test_a_reading_that_raises_or_has_no_clock_is_cold(world, monkeypatch, broken):
    from moxi import modules

    build = built(world)

    class Cache:
        @staticmethod
        def projects_root(env):
            return str(world.root / "projects")

        def read(self, harness, session_id, **kw):
            if broken == "raises":
                raise RuntimeError("no transcript")
            return object()

    available, load = modules.available, modules.load
    monkeypatch.setattr(modules, "available",
                        lambda name: name == "cache" or available(name))
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: type(
        "Found", (), {"ok": True, "api": Cache()})() if name == "cache"
        else load(name, interface=interface))
    monkeypatch.setattr(forkbase, "cache_clock", CACHE_CLOCK)
    assert eligible(world, build, T0 + timedelta(seconds=120)) == "cache reads it unknown"


def test_a_base_cache_cant_read_warm_when_it_ends_is_a_failed_build(world, monkeypatch):
    world.write()
    world.add("a")
    run()
    base = base_job()
    monkeypatch.setattr(forkbase, "cache_clock", reads("unknown"))
    finish(base)
    run(T0 + timedelta(seconds=60))
    [build] = builds()
    assert build.state == "failed" and build.why == "cache reads it unknown"
    # It counts toward the latch and waits like any failed build.
    assert queue_store.failures_in_a_row(builds()[::-1], build.generation) == [build]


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
    monkeypatch.setattr(forkbase, "cache_clock", CACHE_CLOCK)
    assert eligible(world, build, T0 + timedelta(seconds=120)) is None
    (harness, session_id, kw), *forks = cache.reads
    assert (harness, session_id) == ("claude", build.session_id)
    assert launch_row(build.request_id).session_id == build.session_id
    assert Path(kw["projects_root"]) == seat / "projects"
    assert [s for _, s, _ in forks] == fork_sessions(*"abcdef")


# -- warmth through live forks -------------------------------------------------------------


def by_session(readings: dict[str, forkbase.Reading | None], seen: list | None = None):
    """A stand-in for cache's reading that gives each session its own reading (a session
    not named reads `unknown`, no clock) and records the sessions read."""
    def read(row, session_id, env):
        if seen is not None:
            seen.append(session_id)
        return readings.get(session_id, forkbase.Reading("unknown"))
    return read


def fork_sessions(*job_ids: str) -> list[str]:
    return [launch_row(find(j).last_run["request_id"]).session_id for j in job_ids]


def test_a_live_forks_newer_warm_clock_keeps_a_cold_base_eligible(world, monkeypatch):
    build = built(world, ids=("a", "b"))
    a, b = fork_sessions("a", "b")
    monkeypatch.setattr(forkbase, "cache_clock", by_session({
        build.session_id: forkbase.Reading("cold", 400.0),
        a: forkbase.Reading("cold", 350.0), b: forkbase.Reading("warm", 120.0)}))
    assert eligible(world, build, T0 + timedelta(seconds=500)) is None


def test_the_newest_clock_decides_even_over_an_older_warm_one(world, monkeypatch):
    build = built(world, ids=("a",))
    [a] = fork_sessions("a")
    monkeypatch.setattr(forkbase, "cache_clock", by_session({
        build.session_id: forkbase.Reading("warm", 200.0),
        a: forkbase.Reading("cold", 30.0)}))
    assert eligible(world, build, T0 + timedelta(seconds=500)) == "cache reads it cold"


@pytest.mark.parametrize("fork_reads", [forkbase.Reading("unknown"), forkbase.Reading("fresh"),
                                        forkbase.Reading("warm"), None])
def test_a_fork_with_no_clock_is_passed_over(world, monkeypatch, fork_reads):
    build = built(world, ids=("a", "b"))
    a, b = fork_sessions("a", "b")
    readings = {build.session_id: forkbase.Reading("cold", 400.0), a: fork_reads}
    monkeypatch.setattr(forkbase, "cache_clock", by_session(readings))
    assert eligible(world, build, T0 + timedelta(seconds=500)) == "cache reads it cold"
    readings[b] = forkbase.Reading("warm", 60.0)
    assert eligible(world, build, T0 + timedelta(seconds=500)) is None


def test_with_no_clock_anywhere_the_base_reading_expires_it(world, monkeypatch):
    built(world, ids=("a", "b"))
    monkeypatch.setattr(forkbase, "cache_clock", reads("unknown"))
    assert eligible(world, builds()[-1], T0 + timedelta(seconds=500)) == \
        "cache reads it unknown"
    world.add("g")
    run(T0 + timedelta(seconds=500))
    g = find("g")
    assert g.last_run.get("fork_of") is None
    assert builds()[0].state == "expired" and builds()[0].why == "cache reads it unknown"


def test_an_ended_fork_counts_and_a_fork_whose_session_no_longer_resolves_does_not(
        world, monkeypatch):
    build = built(world, ids=("a", "b"))
    a, b = fork_sessions("a", "b")
    finish(find("a"))
    run(T0 + timedelta(seconds=90))
    assert find("a").state == "done"
    seen: list[str] = []
    monkeypatch.setattr(forkbase, "cache_clock", by_session({
        build.session_id: forkbase.Reading("cold", 400.0),
        a: forkbase.Reading("warm", 100.0), b: forkbase.Reading("warm", 10.0)}, seen))
    assert eligible(world, build, T0 + timedelta(seconds=500)) is None
    assert seen == [build.session_id, a, b]
    conn = store.connect()
    try:
        with conn:
            conn.execute("DELETE FROM session_ids WHERE session_id IN (?, ?)", (a, b))
    finally:
        conn.close()
    seen.clear()
    assert eligible(world, build, T0 + timedelta(seconds=500)) == "cache reads it cold"
    assert seen == [build.session_id]


def test_only_forks_of_this_build_count(world, monkeypatch):
    first = built(world, ids=("a",))
    [a] = fork_sessions("a")
    # A hand-made fork of the base session is no queue run of the build.
    conn = store.connect()
    try:
        store.insert(conn, request_id="hand-fork", by="t", harness="claude",
                     target="headless", cwd=str(world.repo), values={}, argv=["claude"],
                     env={}, posture="go", session_id="hand-fork-session",
                     fork_of=first.session_id)
    finally:
        conn.close()
    readings = {first.session_id: forkbase.Reading("cold", 400.0),
                "hand-fork-session": forkbase.Reading("warm", 5.0)}
    monkeypatch.setattr(forkbase, "cache_clock", by_session(readings))
    assert eligible(world, first, T0 + timedelta(seconds=500)) == "cache reads it cold"
    # The build's own fork counts for it, and not for the next generation's build.
    readings[a] = forkbase.Reading("warm", 60.0)
    assert eligible(world, first, T0 + timedelta(seconds=500)) is None
    (world.repo / "more.md").write_text("more\n")
    git(world.repo, "add", ".")
    git(world.repo, "commit", "-q", "-m", "two")
    world.add("g")
    run(T0 + timedelta(seconds=600))
    assert find("g").last_run.get("fork_of") is None
    rebuild = base_job()
    readings[launch_row(rebuild.last_run["request_id"]).session_id] = \
        forkbase.Reading("warm", 5.0)
    finish(rebuild)
    run(T0 + timedelta(seconds=660))
    second = builds()[-1]
    assert second.cause == "generation" and second.state == "ready"
    readings[second.session_id] = forkbase.Reading("cold", 400.0)
    assert eligible(world, second, T0 + timedelta(seconds=700)) == "cache reads it cold"


def test_a_warm_fork_never_keeps_an_out_of_date_base(world, monkeypatch):
    build = built(world, ids=("a",))
    [a] = fork_sessions("a")
    seen: list[str] = []
    monkeypatch.setattr(forkbase, "cache_clock", by_session({
        build.session_id: forkbase.Reading("cold", 400.0),
        a: forkbase.Reading("warm", 1.0)}, seen))
    (world.repo / "more.md").write_text("more\n")
    git(world.repo, "add", ".")
    git(world.repo, "commit", "-q", "-m", "two")
    assert "moved from" in eligible(world, build, T0 + timedelta(seconds=90))
    assert seen == []


class AgedCache(RootedCache):
    """Cache's interface giving each session its own clock, by session id."""

    def __init__(self, ages: dict[str, tuple[str, float]]) -> None:
        super().__init__()
        self.ages = ages

    def read(self, harness, session_id, **kw):
        self.reads.append((harness, session_id, kw))
        kind, age = self.ages.get(session_id, ("unknown", None))
        return type("Clock", (), {"kind": kind, "age_s": age})()


def test_each_fork_is_read_under_its_own_launch_roots(world, monkeypatch):
    from moxi import modules

    seat, other = world.root / "seat", world.root / "other"
    seat.mkdir()
    other.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(seat))
    build = built(world, ids=())
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(other))
    world.add("a")
    run(T0 + timedelta(seconds=90))
    assert find("a").last_run["fork_of"] == build.session_id
    [a] = fork_sessions("a")
    cache = AgedCache({build.session_id: ("cold", 400.0), a: ("warm", 30.0)})
    available, load = modules.available, modules.load
    monkeypatch.setattr(modules, "available",
                        lambda name: name == "cache" or available(name))
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: type(
        "Found", (), {"ok": True, "api": cache})() if name == "cache"
        else load(name, interface=interface))
    monkeypatch.setattr(forkbase, "cache_clock", CACHE_CLOCK)
    assert eligible(world, build, T0 + timedelta(seconds=500)) is None
    roots = {session_id: Path(kw["projects_root"]) for _, session_id, kw in cache.reads}
    assert roots == {build.session_id: seat / "projects", a: other / "projects"}


def test_one_tick_reads_a_bases_warmth_once(world, monkeypatch):
    build = built(world, ids=("a",))
    seen: list[str] = []
    monkeypatch.setattr(forkbase, "cache_clock", by_session({
        build.session_id: forkbase.Reading("warm", 10.0)}, seen))
    for job_id in "ghi":
        world.add(job_id)
    run(T0 + timedelta(seconds=120))
    assert all(find(j).last_run["fork_of"] == build.session_id for j in "ghi")
    assert seen.count(build.session_id) == 1


def test_newest_picks_the_smallest_age_among_clocks():
    base = forkbase.Reading("cold", 400.0)
    assert forkbase.newest(base, []) is base
    assert forkbase.newest(base, [None, forkbase.Reading("unknown")]) is base
    warm = forkbase.Reading("warm", 3.0)
    assert forkbase.newest(base, [forkbase.Reading("warm", 9.0), warm]) is warm
    assert forkbase.newest(None, []) is None
    assert forkbase.newest(None, [warm]) is warm
    assert not forkbase.Reading("warm").has_clock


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
    assert g.last_run["fresh_because"] == [
        "its base is out of date: its resolved rows changed"]
    row = launch_row(g.last_run["request_id"])
    assert row.fork_of is None


def test_an_expired_base_is_rebuilt_for_expiry_and_a_new_commit_for_generation(
        world, monkeypatch):
    built(world)
    for job_id in "ghijkl":
        world.add(job_id)
    monkeypatch.setattr(forkbase, "cache_clock", reads("cold"))
    run(T0 + timedelta(seconds=60 + 3300))
    assert builds()[-1].cause == "expiry"
    monkeypatch.setattr(forkbase, "cache_clock", reads("warm"))
    finish(base_job())
    run(T0 + timedelta(seconds=60 + 3360))
    (world.repo / "more.md").write_text("more\n")
    git(world.repo, "add", ".")
    git(world.repo, "commit", "-q", "-m", "two")
    for job_id in "mnopqr":
        world.add(job_id)
    run(T0 + timedelta(seconds=60 + 3420))
    assert [b.cause for b in builds()] == ["first", "expiry", "generation"]


# -- no wait, and displacement ---------------------------------------------------------------


def running_base(world: World, *, max_running: int = 1) -> queue_store.Job:
    """A base job running in its entry, asked for by a job that has since ended."""
    world.write(max_running=max_running)
    world.add("asker")
    run()
    finish(find("asker"))
    run(T0 + timedelta(seconds=30))
    base = base_job()
    assert base is not None and base.state == "running"
    assert find("asker").state == "done"
    return base


def kinds(job_id: str) -> list[str]:
    conn = store.connect()
    try:
        return [e.kind for e in queue_store.events(conn, find(job_id).seq)]
    finally:
        conn.close()


def test_with_one_lane_the_ask_waits_for_an_idle_lane_and_never_holds_the_job(world):
    world.write(max_running=1)
    world.add("asker")
    run()
    # The only lane is taken: the ask is kept, and no base job is made to wait for it.
    assert find("asker").state == "running" and base_job() is None
    assert [d.cause for d in asked()] == ["first"]
    finish(find("asker"))
    run(T0 + timedelta(seconds=30))
    assert base_job().state == "running" and asked() == []


def test_one_free_lane_makes_only_one_of_two_demanded_bases(world):
    world.write(max_running=2,
                table=world.table(work="check") + world.table(work="build"))
    occupant = world.add("occupant", reuse=False)
    run()
    assert find("occupant").state == "running"
    common_dir = forkbase.common_dir(str(world.repo))
    conn = store.connect()
    try:
        for work in ("check", "build"):
            queue_store.demand(conn, ("c1", work, common_dir, "", ""), "first",
                               job=occupant, at=store.stamp(T0))
    finally:
        conn.close()

    run(T0 + timedelta(seconds=30))

    [build] = builds()
    assert build.state == "building"
    assert base_job().state == "running"
    [waiting] = asked()
    assert {build.work, waiting.work} == {"check", "build"}


class NoRoom(Room):
    def room(self, harness, rule, *, usage_account=None):
        return {"has_room": False, "wrap": False, "reason": "at-mark", "why": "at mark"}


def ask(world: World, work: str, job: queue_store.Job, at: datetime) -> None:
    conn = store.connect()
    try:
        queue_store.demand(conn, ("c1", work, forkbase.common_dir(str(world.repo)), "", ""),
                           "first", job=job, at=store.stamp(at))
    finally:
        conn.close()


def test_a_base_left_waiting_keeps_a_later_ask_from_a_second_build(world):
    world.write(max_running=2,
                table=world.table(work="check") + world.table(work="build"),
                extra='\n[rotation.c1.limit]\nmarks = [{ window = "5h", percent = 90 }]\n')
    occupant = world.add("occupant", reuse=False)
    run()
    ask(world, "check", occupant, T0)
    # No room: the check base is made on the free lane and waits.
    tick.tick(room_api=NoRoom(), teller=None, launch=None, at=T0 + timedelta(seconds=30))
    [first] = builds()
    assert first.work == "check" and find(first.job_id).state == "waiting"
    ask(world, "build", occupant, T0 + timedelta(seconds=40))

    run(T0 + timedelta(seconds=60))

    assert [b.id for b in builds()] == [first.id]
    assert find(first.job_id).state == "running"
    assert [d.work for d in asked()] == ["build"]
    finish(find(first.job_id))
    run(T0 + timedelta(seconds=90))
    assert [b.work for b in builds()] == ["check", "build"]
    assert find(builds()[-1].job_id).state == "running" and asked() == []


@pytest.mark.parametrize("lost", ["table", "work-and-table"])
def test_a_waiting_base_its_entry_cannot_start_ends_and_another_is_made(world, lost):
    world.write(max_running=2,
                table=world.table(work="check") + world.table(work="build"),
                extra='\n[rotation.c1.limit]\nmarks = [{ window = "5h", percent = 90 }]\n')
    occupant = world.add("occupant", reuse=False)
    run()
    ask(world, "check", occupant, T0)
    tick.tick(room_api=NoRoom(), teller=None, launch=None, at=T0 + timedelta(seconds=30))
    [stranded] = builds()
    assert find(stranded.job_id).state == "waiting"
    ask(world, "build", occupant, T0 + timedelta(seconds=40))
    accepts = ("build",) if lost == "work-and-table" else ("check", "build")
    world.write(max_running=2, accepts=accepts, table=world.table(work="build"))

    run(T0 + timedelta(seconds=60))

    ended = find(stranded.job_id)
    assert (ended.state, ended.reason) == ("removed", "no-entry-accepts check")
    assert [(b.work, b.state) for b in builds()] == [("check", "displaced"),
                                                     ("build", "building")]
    assert find(builds()[-1].job_id).state == "running" and asked() == []


LIMIT = '\n[rotation.c1.limit]\nmarks = [{ window = "5h", percent = 90 }]\n'


def no_room(at: datetime) -> tick.Ticked:
    return tick.tick(room_api=NoRoom(), teller=None, launch=None, at=at)


def test_one_base_counts_per_entry_and_only_it_starts(world):
    # Each base in a folder of its own, so only the count keeps the second back.
    two = world.table(work="check") + world.table(work="build",
                                                  repo=str(world.worktree("b-build")))
    world.write(max_running=3, table=two, extra=LIMIT)
    occupant = world.add("occupant", reuse=False)
    run()
    ask(world, "check", occupant, T0)
    no_room(T0 + timedelta(seconds=30))
    first = base_job()
    # Held by hand, it counts for nothing, so the build table's base is made.
    conn = store.connect()
    try:
        queue_store.update(conn, first.seq, state="held")
    finally:
        conn.close()
    ask(world, "build", occupant, T0 + timedelta(seconds=40))
    no_room(T0 + timedelta(seconds=50))
    second = base_job()
    assert second.work == "build" and second.state == "waiting"
    conn = store.connect()
    try:
        queue_store.update(conn, first.seq, state="waiting")
    finally:
        conn.close()

    run(T0 + timedelta(seconds=60))

    # Two lanes are free; only the base that counts, the first in walk order, starts.
    assert find(first.job_id).state == "running"
    assert (find(second.job_id).state, find(second.job_id).reason) == (
        "waiting", "entry-has-base c1")


def test_a_base_no_entry_accepts_ends_with_no_failure_wait_or_latch(world):
    world.write(max_running=2, extra=LIMIT)
    add_build(world, "failed", -60)
    add_build(world, "failed", -59)
    occupant = world.add("occupant", reuse=False, notify="lead-o")
    run()
    ask(world, "check", occupant, T0)
    no_room(T0 + timedelta(seconds=30))
    stranded = builds()[-1]
    assert find(stranded.job_id).state == "waiting"
    world.write(max_running=2, table="", extra=LIMIT)

    run(T0 + timedelta(seconds=60))

    ended = find(stranded.job_id)
    assert (ended.state, ended.reason) == ("removed", "no-entry-accepts check")
    assert (builds()[-1].state, builds()[-1].why) == ("displaced", "no-entry-accepts check")
    assert asked() == []
    conn = store.connect()
    try:
        [told] = [e for e in queue_store.events(conn, ended.seq) if e.kind == "notice"]
    finally:
        conn.close()
    assert told.detail["to"] == ["lead-o"] and "no-entry-accepts check" in told.detail["text"]
    # The table back, a new ask builds at once: the ended base added no failure.
    world.write(max_running=2, extra=LIMIT)
    ask(world, "check", occupant, T0 + timedelta(seconds=65))
    run(T0 + timedelta(seconds=70))
    found = builds()[::-1]
    assert len(queue_store.failures_in_a_row(found[1:], found[0].generation)) == 2
    assert found[0].state == "building" and find(found[0].job_id).state == "running"


#: A run limit that a 600 s entry bound would cut short: the pair a base job, which sets
#: neither side of its own, is passed over on.
PAIR = "\n[defaults]\nrun_limit_s = 600\n"
UNDER = "its base can't run on c1: wall_clock_s 600 is at or under run_limit_s 600"


def test_no_base_is_made_or_asked_for_while_the_entrys_bound_would_pass_it_over(world):
    world.write(wall_clock_s=600, extra=PAIR)
    # Its own bound lets the job run on the entry; a base job would have none.
    world.add("a", wall_clock_s=900)

    run()

    job = find("a")
    assert job.state == "running" and job.last_run["fresh_because"] == [UNDER]
    assert builds() == [] and asked() == [] and base_job() is None
    # Once the pair holds, the next job asks and its base is made and runs.
    world.write(wall_clock_s=900, extra=PAIR)
    world.add("b")
    run(T0 + timedelta(seconds=60))
    assert find("b").last_run["fresh_because"] == ["no base yet"]
    [build] = builds()
    assert build.state == "building" and find(build.job_id).state == "running"


def test_a_waiting_base_its_entrys_bound_passes_over_ends_with_no_failure(world):
    world.write(max_running=2, extra=LIMIT)
    occupant = world.add("occupant", reuse=False, notify="lead-o")
    run()
    ask(world, "check", occupant, T0)
    no_room(T0 + timedelta(seconds=30))
    stranded = builds()[-1]
    assert find(stranded.job_id).state == "waiting"
    world.write(max_running=2, wall_clock_s=600, extra=LIMIT + PAIR)

    run(T0 + timedelta(seconds=60))

    why = "row-refused c1: run_limit_s"
    ended = find(stranded.job_id)
    assert (ended.state, ended.reason) == ("removed", why)
    assert (builds()[-1].state, builds()[-1].why) == ("displaced", why)
    assert asked() == []
    conn = store.connect()
    try:
        [told] = [e for e in queue_store.events(conn, ended.seq) if e.kind == "notice"]
    finally:
        conn.close()
    assert told.detail["to"] == ["lead-o"] and why in told.detail["text"]
    assert "run limit" in told.detail["text"]
    # A later job starts fresh naming the pair, and asks for no base.
    world.add("late", wall_clock_s=900)
    run(T0 + timedelta(seconds=90))
    assert find("late").last_run["fresh_because"] == [UNDER]
    assert [b.state for b in builds()] == ["displaced"] and asked() == []


BROKEN = {"not-toml": "[rotation.c1\n", "invalid": "[bogus]\nx = 1\n", "missing": None}


def break_presets(kind: str) -> None:
    file = presets.path()
    if BROKEN[kind] is None:
        file.unlink()
    else:
        file.write_text(BROKEN[kind])


@pytest.mark.parametrize("kind", sorted(BROKEN))
def test_a_tick_that_cant_read_its_entries_changes_no_base(world, kind):
    base = running_base(world, max_running=2)
    world.write(max_running=2, table=world.table(work="check") + world.table(work="build"))
    ask(world, "build", find("asker"), T0 + timedelta(seconds=40))
    finish(find(base.job_id))
    break_presets(kind)

    run(T0 + timedelta(seconds=60))

    # Its job settled, but its build is read only once the entries read again.
    assert find(base.job_id).state == "done"
    assert [(b.work, b.state) for b in builds()] == [("check", "building")]
    assert [d.work for d in asked()] == ["build"]
    world.write(max_running=2, table=world.table(work="check") + world.table(work="build"))
    run(T0 + timedelta(seconds=90))
    assert [(b.work, b.state) for b in builds()] == [("check", "ready"),
                                                     ("build", "building")]
    assert find(builds()[-1].job_id).state == "running"


@pytest.mark.parametrize("kind", sorted(BROKEN))
def test_a_waiting_base_waits_out_unreadable_presets_and_launches_once_restored(
        world, kind):
    world.write(max_running=2, extra=LIMIT)
    occupant = world.add("occupant", reuse=False)
    run()
    ask(world, "check", occupant, T0)
    no_room(T0 + timedelta(seconds=30))
    [build] = builds()
    break_presets(kind)

    run(T0 + timedelta(seconds=60))

    assert find(build.job_id).state == "waiting"
    world.write(max_running=2, extra=LIMIT)
    run(T0 + timedelta(seconds=90))
    assert find(build.job_id).state == "running"
    assert [b.state for b in builds()] == ["building"]
    assert [j.job_id for j in jobs() if j.state == "failed"] == []


def test_a_launching_base_waits_out_unreadable_presets(world):
    base = running_base(world)
    runs = [dict(r) for r in base.runs]
    runs[-1]["request_id"] = "never-launched"
    conn = store.connect()
    try:
        queue_store.update(conn, base.seq, state="launching", request_id="never-launched",
                           runs=runs)
    finally:
        conn.close()
    break_presets("not-toml")
    done = run(T0 + timedelta(seconds=60))
    assert f"{base.job_id}: launching again once presets.toml can be read" in done.lines
    assert find(base.job_id).state == "launching"
    world.write(max_running=1)
    run(T0 + timedelta(seconds=90))
    assert find(base.job_id).state == "running" and launch_row("never-launched") is not None
    assert [b.state for b in builds()] == ["building"]


def test_a_running_base_keeps_a_second_tables_ask_beside_free_lanes(world):
    base = running_base(world, max_running=3)
    world.write(max_running=3,
                table=world.table(work="check") + world.table(work="build"))
    ask(world, "build", find("asker"), T0 + timedelta(seconds=40))

    run(T0 + timedelta(seconds=60))

    assert [b.work for b in builds()] == ["check"]
    assert find(base.job_id).state == "running"
    assert [d.work for d in asked()] == ["build"]


def test_with_one_lane_a_running_base_is_displaced_and_the_job_starts_that_tick(world):
    base = running_base(world)
    world.add("j", notify="lead-j")
    done = run(T0 + timedelta(seconds=60))
    j = find("j")
    assert j.state == "running" and j.entry == "c1" and j.reason is None
    assert j.last_run["fresh_because"] == ["its base build was displaced"]
    assert "waits" not in kinds("j") and "hold" not in kinds("j")
    ended = find(base.job_id)
    assert (ended.state, ended.reason) == ("removed", "displaced")
    [build] = builds()
    assert (build.state, build.why) == ("displaced", "displaced by j")
    # Asked for again, for its cause, and not built again in the tick that displaced it.
    assert [d.cause for d in asked()] == ["first"]
    assert any(line.startswith(f"{base.job_id}: displaced by j; its run: ")
               for line in done.lines)
    conn = store.connect()
    try:
        [told] = [e for e in queue_store.events(conn, ended.seq) if e.kind == "notice"]
    finally:
        conn.close()
    assert told.detail["to"] == ["lead-j"]
    assert base.job_id in told.detail["text"] and "j could take its lane" in told.detail["text"]
    # The next idle lane builds it again; the displaced build was spent.
    finish(j)
    run(T0 + timedelta(seconds=120))
    assert [(b.state, b.cause) for b in builds()] == [("displaced", "first"),
                                                     ("building", "first")]
    assert base_job().state == "running"


def test_a_base_is_not_ended_for_a_round_step_whose_tier_refuses_its_lane(world):
    base = running_base(world)
    job = world.add("j")
    step = {"round": "p/r", "stage": "B2", "step": "check"}
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, settings={
            **job.settings, round_step.ROUND_STEP: step,
            round_step.ROUND_TIER: {"tier": "second", "models": {"claude": "opus"}}})
    finally:
        conn.close()
    asked = []

    def step_launch(*named):
        asked.append(named)
        return {**step, "cwd": job.cwd, "branch": "b", "tier": "second",
                "models": {"codex": "sol"}, "default_model": None, "role": "checker",
                "lead": None, "work": "check"}

    tick.tick(room_api=Room(), teller=None, at=T0 + timedelta(seconds=60),
              rounds_api=SimpleNamespace(step_launch=step_launch, queue_work=list))
    assert asked and find("j").state == "waiting"
    assert find(base.job_id).state == "running"


def test_with_one_lane_a_launching_base_is_cancelled_before_its_harness_starts(world):
    base = running_base(world)
    runs = [dict(r) for r in base.runs]
    runs[-1]["request_id"] = "never-launched"
    conn = store.connect()
    try:
        queue_store.update(conn, base.seq, state="launching", request_id="never-launched",
                           runs=runs)
    finally:
        conn.close()
    world.add("j")
    spawned = len(world.spawned)
    done = run(T0 + timedelta(seconds=60))
    assert find("j").state == "running"
    assert (find(base.job_id).state, find(base.job_id).reason) == ("removed", "displaced")
    assert len(world.spawned) == spawned + 1  # j's alone
    assert launch_row("never-launched") is None
    assert f"{base.job_id}: displaced by j; its run: cancelled before its harness " \
        "started" in done.lines


def test_a_launching_base_no_job_needs_is_launched_again(world):
    base = running_base(world)
    runs = [dict(r) for r in base.runs]
    runs[-1]["request_id"] = "never-launched"
    conn = store.connect()
    try:
        queue_store.update(conn, base.seq, state="launching", request_id="never-launched",
                           runs=runs)
    finally:
        conn.close()
    done = run(T0 + timedelta(seconds=60))
    assert f"{base.job_id}: launching again with its request id" in done.lines
    assert find(base.job_id).state == "running" and launch_row("never-launched") is not None


def test_a_failed_end_is_said_and_never_gives_the_base_its_lane_back(world, monkeypatch):
    base = running_base(world)
    monkeypatch.setattr(queue, "end_launch", lambda row, env=None: "failed: it still runs")
    world.add("j")
    world.add("k")
    done = run(T0 + timedelta(seconds=60))
    assert find("j").state == "running"
    assert find(base.job_id).state == "removed" and builds()[-1].state == "displaced"
    assert any(line.startswith(f"{base.job_id}: base cleanup problem") for line in done.lines)
    # j holds the one lane; k waits on j, not on the base.
    assert find("k").reason == "full c1"
    run(T0 + timedelta(seconds=90))
    assert find("k").reason == "full c1" and find(base.job_id).state == "removed"


def test_with_spare_lanes_a_base_runs_beside_ordinary_jobs(world):
    base = running_base(world, max_running=2)
    world.add("j")
    run(T0 + timedelta(seconds=60))
    assert find("j").state == "running" and find(base.job_id).state == "running"
    assert builds()[-1].state == "building"


def test_a_job_that_needs_the_bases_place_displaces_it_beside_spare_lanes(world):
    base = running_base(world, max_running=3)
    world.add("inside", worktree=".", work="build")  # the base's own folder
    run(T0 + timedelta(seconds=60))
    assert find("inside").state == "running"
    assert (find(base.job_id).state, builds()[-1].state) == ("removed", "displaced")


def test_a_no_reuse_control_is_never_held_back_for_a_base(world):
    world.write(max_running=1)
    world.add("a")
    world.add("ctl", reuse=False)
    run()
    finish(find("a"))
    run(T0 + timedelta(seconds=30))
    ctl = find("ctl")
    assert ctl.state == "running" and ctl.last_run["fresh_because"] == ["reuse off"]
    assert base_job() is None and [d.job_id for d in asked()] == ["a"]


def test_a_stored_base_building_hold_is_released(world):
    world.write()
    job = world.add("old")
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, reason="base-building fork-base-check-gone")
    finally:
        conn.close()
    run()
    old = find("old")
    assert old.state == "running" and old.reason is None
    assert old.last_run["fresh_because"] == ["no base yet"]
    assert "base-building" not in tick.HOLDS and "base-building" not in tick.NOT_STALLS
    assert not hasattr(forkbase, "HOLD") and not hasattr(queue_store, "walked_by_seq")


@pytest.mark.parametrize("state", ["building", "cold", "out-of-date"])
def test_a_job_starts_fresh_at_once_beside_a_base_that_cant_serve_it(
        world, monkeypatch, state):
    if state == "building":
        running_base(world, max_running=5)
    else:
        built(world, ids=())
    if state == "cold":
        monkeypatch.setattr(forkbase, "cache_clock", reads("cold"))
    elif state == "out-of-date":
        (world.repo / "more.md").write_text("more\n")
        git(world.repo, "add", ".")
        git(world.repo, "commit", "-q", "-m", "two")
    world.add("j")
    done = run(T0 + timedelta(seconds=120))
    j = find("j")
    assert j.state == "running" and j.reason is None and "waits" not in kinds("j")
    [why] = j.last_run["fresh_because"]
    if state == "building":
        assert why == "its base is building" and len(builds()) == 1
        return
    old, new = builds()
    assert old.state == "expired" and why.startswith(
        "its base expired: cache reads it cold" if state == "cold"
        else "its base is out of date: refs/heads/main moved from")
    assert any(line.startswith(f"fork base c1/check build {old.id} expired: ")
               for line in done.lines)
    # Its replacement was asked for and built in an idle lane.
    assert (new.state, new.cause) == ("building", "expiry" if state == "cold"
                                      else "generation")


def test_a_base_out_of_date_as_it_ends_is_expired_not_failed(world):
    world.write()
    world.add("a")
    run()
    base = base_job()
    (world.repo / "more.md").write_text("more\n")
    git(world.repo, "add", ".")
    git(world.repo, "commit", "-q", "-m", "two")
    finish(base)
    run(T0 + timedelta(seconds=60))
    [build] = builds()
    assert build.state == "expired" and "moved from" in build.why
    assert queue_store.failures_in_a_row(builds()[::-1], build.generation) == []


# -- budget and failures ---------------------------------------------------------------------


def add_build(world: World, state: str, minutes: int, generation_of=None) -> None:
    """A finished build of the table's current generation, `minutes` after T0."""
    conn = store.connect()
    try:
        ticking = tick._Tick(conn, env=None, room_api=Room(), teller=None, launch=None,
                             at=T0)
        ticking._load_rotation()
        item = ticking.entries[0]
        [table] = item.fork_bases_for("check")
        now = forkbase.Bases(ticking).table_now(item, table)
        at = store.stamp(T0 + timedelta(minutes=minutes))
        job, base = queue_store.add_base(
            conn, key=now.key, generation=generation_of or now.generation, oid=now.oid,
            inputs_digest=now.inputs, rows_digest=now.rows_digest, cause="first",
            job_id=f"b-{minutes}", harness="claude", cwd=str(world.repo), brief="b",
            settings=forkbase.base_settings(item, table), at=at)
        queue_store.update(conn, job.seq, state="failed", at=at)
        if state == "displaced":
            conn.execute("UPDATE queue_bases SET state = 'displaced', why = 'test', "
                         "ended_at = ? WHERE id = ?", (at, base.id))
        else:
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


def test_displaced_builds_spend_the_budget(world):
    world.write(table=world.table(builds_per_day=2))
    add_build(world, "displaced", 0)
    add_build(world, "displaced", 1)
    world.add("a")
    run(T0 + timedelta(minutes=5))
    assert find("a").last_run["fresh_because"] == ["builds_per_day spent"]
    assert len(builds()) == 2


@pytest.mark.parametrize(("between", "latched"), [("displaced", True), ("expired", False)])
def test_a_displaced_build_leaves_a_run_of_failures_and_an_expired_one_ends_it(
        world, between, latched):
    world.write()
    add_build(world, "failed", 0)
    add_build(world, between, 1)
    add_build(world, "failed", 2)
    add_build(world, "failed", 3)
    found = builds()[::-1]
    assert len(queue_store.failures_in_a_row(found, found[0].generation)) == (
        3 if latched else 2)
    world.add("a")
    run(T0 + timedelta(minutes=60))
    assert (find("a").last_run["fresh_because"] == ["generation latched"]) == latched
    assert (builds()[-1].state == "building") != latched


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
    world.add("a", notify="lead-a")
    run(T0 + timedelta(minutes=10))
    base = base_job()
    assert find("a").last_run["fresh_because"] == ["its last base build failed: test"]
    finish(base, "blocked: no")
    world.add("g")
    run(T0 + timedelta(minutes=11))
    conn = store.connect()
    try:
        notes = [e for e in queue_store.events_log(conn)
                 if (e.once_key or "").startswith("base-latched:")]
    finally:
        conn.close()
    assert len(notes) == 1 and "reuse is off for that generation" in notes[0].detail["text"]
    # The latch is told to the job that asked for the build.
    assert notes[0].detail["to"] == ["lead-a"]
    assert find("g").last_run["fresh_because"] == ["generation latched"]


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


def test_reuse_needs_the_layout_flag_usage_8_turns_and_cache(monkeypatch):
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
    available = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "cache" and available(name))
    assert forkbase.reuse_unavailable() == "cache is not installed"
    monkeypatch.setattr(modules, "available", lambda name: True)
    assert forkbase.reuse_unavailable() is None
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: type(
        "Found", (), {"ok": name != "cache", "api": object()})())
    assert forkbase.reuse_unavailable() == "cache interface 1 can't be loaded"


def test_without_cache_no_base_is_built_and_every_job_starts_fresh(world, monkeypatch):
    from moxi import modules

    available = modules.available
    monkeypatch.setattr(forkbase, "reuse_unavailable", REUSE_UNAVAILABLE)
    monkeypatch.setattr(modules, "available", lambda name: name != "cache" and available(name))
    assert REUSE_UNAVAILABLE() == "cache is not installed"
    world.write()
    for job_id in "abc":
        world.add(job_id)
    run()
    assert base_job() is None and builds() == []
    assert {find(j).last_run["fresh_because"][0] for j in "abc"} == {"cache is not installed"}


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


# -- a base a job names ------------------------------------------------------------------------


def base_file(world: World, name: str = "stage-base.md", text: str = "Read the stage.\n"
              ) -> Path:
    path = world.root / name
    path.write_text(text)
    return path


def ready_named(world: World, file: Path, *, asker: str = "s1", **written) -> queue_store.Base:
    """The base of `file`, asked for by job `asker` and built, ready at T0 + 60."""
    world.write(**written)
    world.add(asker, base_brief_file=str(file))
    run()
    finish(base_job())
    run(T0 + timedelta(seconds=60))
    [build] = builds()
    assert build.state == "ready"
    return build


def test_jobs_naming_one_base_file_fork_one_base_made_of_the_file_alone(world):
    file = base_file(world)
    world.write()
    world.add("s1", base_brief_file=str(file), notify="lead-s1")
    run()
    assert find("s1").state == "running"
    assert find("s1").last_run["fresh_because"] == ["no base yet"]
    base = base_job()
    assert base.notify == "lead-s1" and base.cwd == str(world.repo)
    assert base.brief.startswith("Read the stage.\n") and "state: done" in base.brief
    assert "repository's rules" not in base.brief and str(world.rule) not in base.brief
    finish(base)
    # A copy of the file elsewhere is the same base: its bytes decide, not its path.
    copy = base_file(world, "copy.md")
    world.add("s2", base_brief_file=str(file))
    world.add("s3", base_brief_file=str(copy))
    run(T0 + timedelta(seconds=60))
    [build] = builds()
    assert build.state == "ready" and build.oid == ""
    assert build.base_file == forkbase.read_named(str(file)).digest
    for job_id in ("s2", "s3"):
        assert find(job_id).last_run["fork_of"] == build.session_id
        assert find(job_id).last_run["fork_base"]["base"] == build.id


def test_jobs_naming_two_files_and_jobs_naming_none_never_share_a_base(world):
    one, two = base_file(world), base_file(world, "other.md", "Read the other stage.\n")
    mine = ready_named(world, one)
    world.add("other", base_brief_file=str(two))
    world.add("plain")
    world.add("s2", base_brief_file=str(one))
    run(T0 + timedelta(seconds=90))
    assert find("s2").last_run["fork_of"] == mine.session_id
    for job_id in ("other", "plain"):
        assert find(job_id).last_run["fresh_because"] == ["no base yet"]
    # One base is built at a time on an entry: the table's own, then the other file's.
    for second in (120, 150, 180, 210):
        if (base := base_job()).state == "running":
            finish(base)
        run(T0 + timedelta(seconds=second))
    found = builds()
    assert {b.state for b in found} == {"ready"} and asked() == []
    assert {b.base_file for b in found} == {
        "", *(forkbase.read_named(str(f)).digest for f in (one, two))}
    of = {b.base_file: b.session_id for b in found}
    world.add("other-2", base_brief_file=str(two))
    world.add("plain-2")
    run(T0 + timedelta(seconds=240))
    assert find("other-2").last_run["fork_of"] == of[forkbase.read_named(str(two)).digest]
    assert find("plain-2").last_run["fork_of"] == of[""]


def test_a_commit_or_a_moved_ref_keeps_a_named_base_and_a_changed_file_does_not(world):
    file = base_file(world)
    build = ready_named(world, file)
    stage = world.worktree("wt-s1")
    (stage / "slice.md").write_text("slice one\n")
    git(stage, "add", ".")
    git(stage, "commit", "-q", "-m", "slice one")
    git(world.repo, "update-ref", "refs/heads/main", git(stage, "rev-parse", "HEAD"))
    world.add("s2", base_brief_file=str(file))
    run(T0 + timedelta(seconds=90))
    assert find("s2").last_run["fork_of"] == build.session_id
    file.write_text("Read the stage again.\n")
    world.add("s3", base_brief_file=str(file))
    run(T0 + timedelta(seconds=120))
    assert find("s3").last_run["fresh_because"] == ["no base yet"]
    assert [b.state for b in builds()] == ["ready", "building"]
    assert builds()[1].generation != build.generation


def test_changed_rows_make_a_new_generation_of_a_named_base(world):
    file = base_file(world)
    ready_named(world, file)
    world.write(extra='\n[defaults]\nmodel = "claude-sonnet-5-5"\n')
    world.add("s2", base_brief_file=str(file))
    run(T0 + timedelta(seconds=90))
    assert find("s2").last_run["fresh_because"] == [
        "its base is out of date: its resolved rows changed"]
    assert [(b.state, b.cause) for b in builds()] == [("expired", "first"),
                                                     ("building", "generation")]


def test_a_named_base_needs_neither_the_tables_brief_inputs_nor_ref(world):
    world.brief_file.unlink()
    world.rule.unlink()
    file = base_file(world)
    build = ready_named(world, file, table=world.table(ref="refs/heads/gone"))
    world.add("s2", base_brief_file=str(file))
    run(T0 + timedelta(seconds=90))
    assert find("s2").last_run["fork_of"] == build.session_id


def test_a_job_naming_a_base_where_no_table_serves_its_work_starts_fresh(world):
    world.write()
    world.add("b1", work="build", base_brief_file=str(base_file(world)))
    world.add("b2", work="build")
    run()
    assert find("b1").state == "running"
    assert find("b1").last_run["fresh_because"] == ["no-fork-base-table"]
    assert "fresh_because" not in find("b2").last_run
    assert builds() == [] and asked() == []


def test_a_continuation_forks_the_named_base_again_with_the_prior_hand_off(world):
    file = base_file(world)
    build = ready_named(world, file)
    world.add("s2", base_brief_file=str(file))
    run(T0 + timedelta(seconds=90))
    first = find("s2").last_run
    finish(find("s2"), "left")
    run(T0 + timedelta(seconds=120))
    job = find("s2")
    assert job.state == "running" and len(job.runs) == 2
    again = launch_row(job.last_run["request_id"])
    assert again.fork_of == build.session_id != first["session_id"]
    assert again.session_id not in (build.session_id, first["session_id"])
    assert again.values.get("handoff") == str(tick.handoff_path(job, first))


@pytest.mark.parametrize(("kind", "why"), [
    ("building", "its base is building"),
    ("cold", "its base expired: cache reads it cold"),
    ("failed", "its last base build failed: its base job ended failed"),
    ("gone", "can't be used"),
])
def test_a_job_whose_named_base_cant_be_forked_starts_fresh_at_once(
        world, monkeypatch, kind, why):
    file = base_file(world)
    world.write()
    world.add("s1", base_brief_file=str(file))
    run()
    if kind != "building":
        finish(base_job(), "blocked: no" if kind == "failed" else "done")
        run(T0 + timedelta(seconds=60))
    world.add("s2", base_brief_file=str(file))
    if kind == "cold":
        monkeypatch.setattr(forkbase, "cache_clock", reads("cold"))
    if kind == "gone":
        file.unlink()
    run(T0 + timedelta(seconds=180))
    job = find("s2")
    assert job.state == "running" and job.last_run.get("fork_of") is None
    assert why in job.last_run["fresh_because"][0]
    assert "hold" not in kinds("s2") and "waits" not in kinds("s2")


def test_a_displaced_named_base_is_built_again_from_its_file(world):
    file = base_file(world)
    world.write(max_running=2)
    world.add("s1", base_brief_file=str(file))
    run()
    displaced = base_job()
    assert displaced.state == "running"
    world.add("s2", base_brief_file=str(file))
    run(T0 + timedelta(seconds=60))
    assert find("s2").last_run["fresh_because"] == ["its base build was displaced"]
    [ask_] = asked()
    assert ask_.base_file == forkbase.read_named(str(file)).digest
    finish(find("s1"))
    run(T0 + timedelta(seconds=90))
    assert [b.state for b in builds()] == ["displaced", "building"]
    assert base_job().brief == displaced.brief


def test_an_ask_no_unfinished_job_names_any_more_is_dropped(world):
    file = base_file(world)
    world.write(max_running=1)
    world.add("s1", base_brief_file=str(file))
    run()
    assert [d.cause for d in asked()] == ["first"]
    finish(find("s1"))
    run(T0 + timedelta(seconds=30))
    assert find("s1").state == "done"
    assert asked() == [] and builds() == []


def test_named_bases_spend_the_tables_builds_per_day(world):
    files = [base_file(world, f"{n}.md", f"Read stage {n}.\n") for n in range(2)]
    ready_named(world, files[0], table=world.table(builds_per_day=1))
    world.add("other", base_brief_file=str(files[1]))
    world.add("plain")
    run(T0 + timedelta(seconds=90))
    for job_id in ("other", "plain"):
        assert find(job_id).last_run["fresh_because"] == ["builds_per_day spent"]
    assert len(builds()) == 1


def test_two_models_naming_one_base_file_get_two_bases_with_separate_budgets(
        world, monkeypatch):
    monkeypatch.setattr(api, "reuse_mismatch", lambda request, request_id, env=None: ())
    monkeypatch.setattr(api, "_mismatches",
                        lambda request, resolved, parent_request_id, env=None: ())
    # Neither table's own brief, inputs nor ref is needed for a named base.
    world.brief_file.unlink()
    world.rule.unlink()
    file = base_file(world, "shared.md", "Read the shared stage.\n")
    other = base_file(world, "second.md", "Read the second stage.\n")
    digest = forkbase.read_named(str(file)).digest
    world.write(
        table=(world.table(model="opus", builds_per_day=1, ref="refs/heads/gone")
               + world.table(model="sonnet", builds_per_day=2, ref="refs/heads/gone")))

    world.add("opus-1", model="opus", base_brief_file=str(file), notify="lead-opus")
    world.add("sonnet-1", model="sonnet", base_brief_file=str(file), notify="lead-sonnet")
    run()
    for job_id in ("opus-1", "sonnet-1"):
        assert find(job_id).last_run["fresh_because"] == ["no base yet"]
    # One base builds at a time per entry; while sonnet-1 still runs, sonnet's ask stays
    # alive and builds right after opus's base finishes.
    finish(base_job())
    run(T0 + timedelta(seconds=60))
    finish(base_job())
    for job_id in ("opus-1", "sonnet-1"):
        finish(find(job_id))
    run(T0 + timedelta(seconds=120))

    found = builds()
    assert [(b.model, b.base_file, b.state) for b in found] == [
        ("opus", digest, "ready"), ("sonnet", digest, "ready")]
    opus_base, sonnet_base = found
    assert opus_base.session_id != sonnet_base.session_id

    # Later jobs of each model naming the same file fork their own model's base.
    world.add("opus-2", model="opus", base_brief_file=str(file))
    world.add("sonnet-2", model="sonnet", base_brief_file=str(file))
    run(T0 + timedelta(seconds=180))
    assert find("opus-2").last_run["fork_of"] == opus_base.session_id
    assert find("opus-2").last_run["fork_base"]["base"] == opus_base.id
    assert find("sonnet-2").last_run["fork_of"] == sonnet_base.session_id
    assert find("sonnet-2").last_run["fork_base"]["base"] == sonnet_base.id
    for job_id in ("opus-2", "sonnet-2"):
        finish(find(job_id))

    # Budgets are per model: opus's named base spent its 1/day budget, while sonnet
    # still has room for a second base (and each spent table gets its own budget notice).
    world.add("opus-3", model="opus", base_brief_file=str(other), notify="lead-opus")
    world.add("sonnet-3", model="sonnet", base_brief_file=str(other), notify="lead-sonnet")
    run(T0 + timedelta(seconds=240))
    assert find("opus-3").last_run["fresh_because"] == ["builds_per_day spent"]
    assert find("sonnet-3").last_run["fresh_because"] == ["no base yet"]
    finish(find("opus-3"))
    finish(find("sonnet-3"))
    finish(base_job())
    run(T0 + timedelta(seconds=300))
    assert [(b.model, b.state) for b in builds()] == [
        ("opus", "ready"), ("sonnet", "ready"), ("sonnet", "ready")]

    # Spending sonnet's budget too produces a second budget notice, even if both
    # oldest builds had the same timestamp.
    conn = store.connect()
    try:
        conn.execute("UPDATE queue_bases SET started_at = ?", (store.stamp(T0),))
        conn.commit()
    finally:
        conn.close()
    third = base_file(world, "third.md", "Read the third stage.\n")
    world.add("sonnet-4", model="sonnet", base_brief_file=str(third), notify="lead-sonnet")
    run(T0 + timedelta(seconds=360))
    assert find("sonnet-4").last_run["fresh_because"] == ["builds_per_day spent"]
    conn = store.connect()
    try:
        notes = [e for e in queue_store.events_log(conn) if e.kind == "notice"
                 and (e.once_key or "").startswith("base-budget:")]
    finally:
        conn.close()
    assert len(notes) == 2
    assert {e.detail["to"][0] for e in notes} == {"lead-opus", "lead-sonnet"}


def test_a_named_base_with_unmatched_model_names_model_without_reading_tables_ref(world):
    world.brief_file.unlink()
    world.rule.unlink()
    file = base_file(world)
    world.write(table=world.table(model="opus", ref="refs/heads/gone"))
    world.add("wrong-model", model="sonnet", base_brief_file=str(file))
    run()
    assert find("wrong-model").last_run["fresh_because"] == ["model"]
    assert builds() == [] and asked() == []

    # A waiting named base job for opus is accepted without reading the table's ref,
    # and refused once the opus table is replaced by one for sonnet.
    world.add("opus-ask", model="opus", base_brief_file=str(file))
    run(T0 + timedelta(seconds=60))
    waiting = base_job()
    conn = store.connect()
    try:
        waiting = queue_store.update(
            conn, waiting.seq, state="waiting", entry=None, request_id=None, place=None,
            runs=[])
        ticking = tick._Tick(conn, env=None, room_api=Room(), teller=None, launch=None,
                             at=T0 + timedelta(seconds=120))
        ticking._load_rotation()
        assert forkbase.Bases(ticking).refusal(waiting) is None
        world.write(table=world.table(model="sonnet", ref="refs/heads/gone"))
        ticking = tick._Tick(conn, env=None, room_api=Room(), teller=None, launch=None,
                             at=T0 + timedelta(seconds=180))
        ticking._load_rotation()
        assert forkbase.Bases(ticking).refusal(waiting) == "no-entry-accepts check"
    finally:
        conn.close()


def test_a_named_bases_failures_latch_it_alone(world):
    file = base_file(world)
    world.write()
    for minute in (0, 10, 20):
        # The last failure is read, then its wait passes before the next job asks.
        run(T0 + timedelta(minutes=minute))
        world.add(f"n{minute}", base_brief_file=str(file), notify="lead")
        run(T0 + timedelta(minutes=minute + 6))
        finish(base_job(), "blocked: no")
    run(T0 + timedelta(minutes=30))
    assert [b.state for b in builds()] == ["failed"] * 3
    conn = store.connect()
    try:
        [told] = [e for e in queue_store.events_log(conn)
                  if (e.once_key or "").startswith("base-latched:")]
    finally:
        conn.close()
    assert "until the base brief the jobs name or the resolved rows change" \
        in told.detail["text"]
    world.add("late", base_brief_file=str(file))
    world.add("plain")
    run(T0 + timedelta(minutes=31))
    assert find("late").last_run["fresh_because"] == ["generation latched"]
    assert find("plain").last_run["fresh_because"] == ["no base yet"]


def test_queue_add_base_is_a_setting_shown_and_copied(world, capsys):
    file = base_file(world)
    world.write()
    assert cli.main(["queue", "add", "--brief-file", str(world.job_brief), "--id", "s1",
                     "--work", "check", "--harness", "claude", "--cwd", str(world.root),
                     "--base", str(file)]) == 0
    job = find("s1")
    assert job.settings["base_brief_file"] == str(file)
    assert any(f"base_brief_file {file}" in line for line in queue.show("s1").lines)
    queue.remove("s1")

    def copy(job_id: str, again: str, **flags) -> dict:
        said = queue.add(queue.Asked(again=again, job_id=job_id, **flags))
        queue.remove(job_id)
        return said.data["job"]["settings"]

    assert copy("s2", "s1")["base_brief_file"] == str(file)
    fresh = copy("s3", "s1", reuse=False)
    assert fresh["reuse"] is False and "base_brief_file" not in fresh
    named = copy("s4", "s3", base_brief_file=str(file))
    assert named["base_brief_file"] == str(file) and "reuse" not in named


@pytest.mark.parametrize(("flags", "code"), [
    ({"command": True, "argv": ["true"]}, "command-takes-no-base-brief"),
    ({"reuse": False}, "base-without-reuse"),
    ({"base_brief_file": "gone.md"}, "no-base-brief"),
    ({"base_brief_file": "empty.md"}, "no-base-brief"),
    ({"base_brief_file": "huge.md"}, "no-base-brief"),
])
def test_queue_add_refuses_a_base_it_cant_use_and_writes_nothing(world, flags, code):
    base_file(world, "empty.md", " \n")
    base_file(world, "huge.md", "x" * store.CAP)
    world.write()
    with pytest.raises(queue.QueueRefused) as refused:
        queue.add(queue.Asked(**{
            "brief_file": None if "command" in flags else str(world.job_brief),
            "base_brief_file": str(base_file(world)), "caller_cwd": str(world.root),
            **flags}))
    assert refused.value.code == code
    assert jobs() == []


# -- the paired gate ---------------------------------------------------------------------------


def _at(minute: int) -> str:
    return store.stamp(T0 + timedelta(minutes=minute))


def gate_runs(pairs: int = 6, *, before: int | None = None, fresh=(1_000_000, 100_000, 10_000),
              fork=(1_200_000, 20_000, 5_000), base=(200_000, 60_000, 2_000),
              fallback: str | None = None) -> list[forkbase.GateRun]:
    """`pairs` checks: `before` controls (half by default) ahead of the base build and the
    fork side, the rest after; each side's (cache read, cache write, output)."""
    checks = [f"c{n}" for n in range(pairs)]
    before = pairs // 2 if before is None else before

    def control(c: str, minute: int) -> forkbase.GateRun:
        return forkbase.GateRun(c, "fresh", f"f{c}", 9, fresh[0], fresh[1], _at(minute),
                                _at(minute + 1), output=fresh[2], no_reuse=True)

    out = [control(c, n) for n, c in enumerate(checks[:before])]
    out.append(forkbase.GateRun(None, "base", "base", 5, base[0], base[1], _at(100),
                                _at(101), base_cause="first", output=base[2]))
    out += [forkbase.GateRun(c, "fork", f"k{c}", 7, fork[0], fork[1], _at(102), _at(110),
                             fresh_because=(fallback,) if fallback and c == checks[-1] else (),
                             output=fork[2])
            for c in checks]
    out += [control(c, 200 + n) for n, c in enumerate(checks[before:])]
    return out


def cost(read: int, write: int, output: int) -> float:
    return 0.10 * read + 1.25 * write + 5.00 * output


@pytest.mark.parametrize("pairs", [1, 2, 6, 7, 13])
def test_the_gate_takes_any_number_of_pairs(pairs):
    record = forkbase.gate(gate_runs(pairs))
    assert record["checks"] == pairs and record["base_builds"] == 1
    base, fork, fresh = cost(200_000, 60_000, 2_000), cost(1_200_000, 20_000, 5_000), \
        cost(1_000_000, 100_000, 10_000)
    assert record["fork_write_per_check"] == pytest.approx((60_000 + pairs * 20_000) / pairs)
    assert record["fork_weighted_cost_per_check"] == pytest.approx((base + pairs * fork) / pairs)
    assert record["fresh_weighted_cost_per_check"] == pytest.approx(fresh)
    assert record["forks"] == pairs and record["fresh_fallbacks"] == []
    write = (60_000 + pairs * 20_000) / pairs / 100_000
    priced = (base + pairs * fork) / pairs / fresh
    assert record["verdict"] == ("pass" if write <= 0.80 and priced <= 0.80 else "fail")
    # One pair carries the whole base and fails; from two pairs on the saving shows.
    assert record["verdict"] == ("fail" if pairs <= 2 else "pass")


def test_the_controls_may_all_come_before_or_all_after_the_fork_side():
    assert forkbase.gate(gate_runs(4, before=0))["verdict"] == "pass"
    assert forkbase.gate(gate_runs(4, before=4))["verdict"] == "pass"


def test_reads_are_no_mark():
    # Forks read more than fresh checks, yet cost and writes pass.
    record = forkbase.gate(gate_runs(6, fork=(1_500_000, 20_000, 5_000)))
    assert record["read_share"] > 1.0 and record["verdict"] == "pass"


def _two_marks(write_share: float, cost_share: float) -> list[forkbase.GateRun]:
    """One pair and no base whose fork side is exactly these shares of the fresh side:
    fresh writes 100,000 (cost 125,000) and the rest of the cost in output."""
    fresh_cost = 1_000_000.0
    write = 100_000 * write_share
    output = (fresh_cost * cost_share - 1.25 * write) / 5.00
    runs = [forkbase.GateRun("x", "fresh", "fx", 1, 0, 100_000, _at(0), _at(1),
                             output=int((fresh_cost - 125_000) / 5.00), no_reuse=True),
            forkbase.GateRun("x", "fork", "kx", 1, 0, int(write), _at(2), _at(3),
                             output=int(output))]
    return runs


@pytest.mark.parametrize(("write_share", "cost_share", "verdict"), [
    (0.80, 0.80, "pass"),
    (0.80001, 0.50, "fail"),
    (0.50, 0.80001, "fail"),
    (0.79, 0.79, "pass"),
])
def test_both_marks_apply_at_eighty_percent(write_share, cost_share, verdict):
    record = forkbase.gate(_two_marks(write_share, cost_share))
    assert record["verdict"] == verdict, record


def test_a_rebuild_and_a_fresh_fallback_are_charged_to_the_fork_side():
    runs = gate_runs(6, fallback="model")
    runs.append(forkbase.GateRun(None, "base", "base2", 5, 200_000, 60_000,
                                 _at(103), _at(104), base_cause="expiry", output=2_000))
    record = forkbase.gate(runs)
    assert record["rebuilds"] == 1 and record["builds_by_cause"] == {"first": 1, "expiry": 1}
    assert record["fork_write_per_check"] == pytest.approx((2 * 60_000 + 6 * 20_000) / 6)
    assert record["fork_weighted_cost_per_check"] == pytest.approx(
        (2 * cost(200_000, 60_000, 2_000) + 6 * cost(1_200_000, 20_000, 5_000)) / 6)
    assert record["forks"] == 5
    assert record["fresh_fallbacks"] == [{"check": "c5", "session_id": "kc5",
                                          "fresh_because": ["model"]}]


@pytest.mark.parametrize("broken", ["generation", "none", "missing", "duplicate",
                                    "overlap", "reuse-on"])
def test_a_broken_window_is_inconclusive(broken):
    runs, generations = gate_runs(4), ["g1"]
    if broken == "generation":
        generations = ["g1", "g2"]
    elif broken == "none":
        runs = [r for r in runs if r.side == "base"]
    elif broken == "missing":
        runs = [r for r in runs if not (r.side == "fresh" and r.check == "c3")]
    elif broken == "duplicate":
        runs.append(runs[0])
    elif broken == "overlap":
        late = runs[-1]
        runs[-1] = forkbase.GateRun(late.check, "fresh", late.session_id, 1, 1, 1,
                                    _at(105), _at(106), no_reuse=True)
    else:
        first = runs[0]
        runs[0] = forkbase.GateRun(first.check, "fresh", first.session_id, 9, 1, 1,
                                   first.started_at, first.ended_at)
    record = forkbase.gate(runs, generations=generations)
    assert record["verdict"] == "inconclusive", record
    assert len(record["why"]) == 1
