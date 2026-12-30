"""The performance targets, timed over one builder-made corpus sized like a heavy user's
machine: 8,300 files and about 280,000 requests. A `slow` test: a plain pytest run leaves
them out; `pytest -m slow -s` runs them and shows what each measured.

The corpus is built once per module, under the run's tmp, with sessions' testing
builders: Claude main transcripts with their subagent files, a few sessions that repeat
another's opening requests (so claims have work to do), one long session whose main agent
makes 6,000 requests across three compactions, and Codex rollouts, some of them imported,
every request carrying its limits. Each file's mtime is its last line's time.
The first pass over it is made once too; each test starts from a copy of that index.
The corpus is removed when the module ends.

Each timed test is held back by `moxi-dev check` and run by `moxi-dev timed`, and reports
what it measured through `timed_reading`.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import math
import os
import random
import shutil
import sqlite3
import statistics
import subprocess
import sys
import time
import types
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from moxi_dev.check import cpu_count
from moxi_dev.testing import timed_slack

from moxi_sessions import api as sessions
from moxi_usage import index, limits, reports, store, thresholds

pytestmark = pytest.mark.slow

ClaudeTranscript = sessions.testing.ClaudeTranscript
CodexRollout = sessions.testing.CodexRollout
usage = sessions.testing.usage
token_usage = sessions.testing.token_usage
rate_limits = sessions.testing.rate_limits
write_imports = sessions.testing.write_imports

HOUR = 3600.0
DAY = 86_400.0
#: The core's own table in every store it opens, outside each package's numbered schema.
OWNER_TABLE = "_moxi_store_owner"

#: The corpus: Claude main transcripts, their subagent files, one long session (below),
#: Codex rollouts (of which some are imported), and the Claude requests spread over the
#: Claude files.
MAINS = 3_350
SUBAGENTS = 4_600
ROLLOUTS = 350
IMPORTED = 140
FILES = MAINS + SUBAGENTS + 1 + ROLLOUTS
CLAUDE_REQUESTS = 276_000
#: The long session: one main transcript of `LONG_REQUESTS` requests (of the Claude
#: requests above) in `LONG_PARTS` runs with a compaction between each two, started
#: `LONG_AGO` before now.
LONG_SESSION = "0190b000-0000-7000-9000-000000006000"
LONG_REQUESTS = 6_000
LONG_PARTS = 4
LONG_AGO = 10 * DAY
#: Main sessions that open by repeating the first requests of an earlier session.
REPEATS = 100
#: How far back the corpus reaches.
SPAN_DAYS = 100
#: The files a test grows, as a busy hour grows the sessions it touches.
GROWN = 13

CLAUDE_MODELS = ("claude-opus-4-5", "claude-sonnet-4-5", "claude-haiku-4-5")
CODEX_MODELS = ("gpt-5-codex", "gpt-5")

#: A tool result as a coding session's tools return one: source text, with the quotes and
#: newlines JSON escapes.
CODE = ('def read(path):\n    """Read \\"one\\" file."""\n'
        '    with open(path) as f:\n        return {"text": f.read(), "path": path}\n') * 8


def median_ms(run: Callable[[], object], times: int) -> float:
    taken = []
    for _ in range(times):
        start = time.perf_counter()
        run()
        taken.append(time.perf_counter() - start)
    return statistics.median(taken) * 1000


def _split(total: int, parts: int, rnd: random.Random) -> list[int]:
    """`total` split into `parts` counts of at least 1, skewed as sessions are: most
    short, a few long."""
    weights = [rnd.expovariate(1.0) + 0.05 for _ in range(parts)]
    scale = (total - parts) / sum(weights)
    counts = [1 + int(w * scale) for w in weights]
    counts[-1] += total - sum(counts)
    return counts


def _claude_requests(t: ClaudeTranscript, n: int, rnd: random.Random, ids: Iterator[int],
                     model: str, repeat: list[tuple[str, str]] = ()) -> list[tuple[str, str]]:
    """Add `n` requests to `t`, each a prompt, a tool call and its result; the first ones
    reuse the ids in `repeat`. Returns the ids it used."""
    used = []
    for m in range(n):
        if m < len(repeat):
            request_id, message_id = repeat[m]
        else:
            serial = next(ids)
            request_id, message_id = f"req_{serial:08d}", f"msg_{serial:08d}"
        used.append((request_id, message_id))
        if m % 4 == 0:
            t.user("Look at the module and say what is left.")
        req = t.request(request_id=request_id, message_id=message_id, model=model,
                        usage_block=usage(input_tokens=rnd.randint(1, 20),
                                          cache_read=rnd.randint(5_000, 150_000),
                                          cache_write=rnd.randint(0, 4_000),
                                          output=rnd.randint(20, 2_000)))
        call = req.tool_use("Read", {"file_path": f"/work/project/src/m{m % 50}.py"})
        t.tool_result(call, CODE)
    return used


def _settle(path: Path, last: float) -> None:
    os.utime(path, (last, last))


@dataclass
class Corpus:
    """The built corpus and the index of its first pass."""

    root: Path
    now: float
    claude: Path
    codex: Path
    state: Path
    grow: list[ClaudeTranscript] = field(default_factory=list)
    files: int = 0
    requests: int = 0
    bytes: int = 0
    built_s: float = 0.0
    indexed_s: float = 0.0
    index_bytes: int = 0
    readings_bytes: int = 0

    def env(self, home: Path) -> dict[str, str]:
        """The fenced environment for a process over this corpus, its homes in `home`."""
        return {"PATH": os.environ.get("PATH", ""), "HOME": str(home),
                "XDG_CONFIG_HOME": str(home / ".config"),
                "XDG_DATA_HOME": str(home / ".local/share"),
                "XDG_STATE_HOME": str(home / ".local/state"),
                "XDG_CACHE_HOME": str(home / ".cache"),
                "CLAUDE_CONFIG_DIR": str(self.claude.parent),
                "CODEX_HOME": str(self.codex.parent),
                "MOXI_USAGE_HOME": str(self.state), "TMPDIR": str(home),
                **self.windows_env(home)}

    @staticmethod
    def windows_env(home: Path) -> dict[str, str]:
        """On Windows, the profile's folders under `home`, its temporary folder there
        (SQLite's temp store is written in TEMP, not TMPDIR) and the system's own
        variables; nothing elsewhere."""
        if os.name != "nt":
            return {}
        from moxi_dev.testing import WINDOWS_HOMES, WINDOWS_KEPT_ENV

        env = {key: os.environ[key] for key in WINDOWS_KEPT_ENV if key in os.environ}
        env.update({key: str(home if rel == "." else home / rel)
                    for key, rel in WINDOWS_HOMES.items()})
        # Windows' temp folder must exist.
        home.mkdir(parents=True, exist_ok=True)
        env["TEMP"] = env["TMP"] = str(home)
        return env

    def copy_index(self, env: dict[str, str] | None = None) -> None:
        """Put this corpus's index and readings where `env` (the test's) keeps them."""
        to = store.index_path(env).parent
        to.mkdir(parents=True, exist_ok=True)
        for name in (store.INDEX_FILE, "readings.db"):
            shutil.copyfile(self._master / name, to / name)

    def adopt(self) -> None:
        """Take the test's index as the corpus's, after a test changed the corpus."""
        source = store.index_path().parent
        for name in (store.INDEX_FILE, "readings.db"):
            shutil.copyfile(source / name, self._master / name)

    @property
    def _master(self) -> Path:
        return store.index_path(self.env(self.root / "home")).parent


def build(root: Path, now: float) -> Corpus:
    rnd = random.Random(20261031)
    home = root / "home"
    claude = root / "harness" / ".claude" / "projects"
    codex = root / "harness" / ".codex" / "sessions"
    corpus = Corpus(root=root, now=now, claude=claude, codex=codex, state=root / "usage")
    ids = iter(range(1, 10**9))
    start = time.perf_counter()

    per_file = _split(CLAUDE_REQUESTS - LONG_REQUESTS, MAINS + SUBAGENTS, rnd)
    owners = sorted(rnd.randrange(MAINS) for _ in range(SUBAGENTS))
    children: dict[int, int] = {}
    for owner in owners:
        children[owner] = children.get(owner, 0) + 1
    starts = sorted(now - rnd.uniform(2 * HOUR, SPAN_DAYS * DAY) for _ in range(MAINS))
    opened: list[list[tuple[str, str]]] = []
    counts = iter(per_file)
    for n in range(MAINS):
        model = rnd.choice(CLAUDE_MODELS)
        t = ClaudeTranscript(claude, session_id=f"0190b000-0000-7000-8000-{n:012d}",
                             project=f"-work-p{n % 60}", cwd=f"/work/p{n % 60}",
                             start=starts[n], step=float(rnd.randint(5, 40)))
        repeat = (opened[rnd.randrange(len(opened))][:10]
                  if n >= MAINS - REPEATS * 30 and n % 30 == 0 and opened else [])
        main_count = max(next(counts), len(repeat) + 1)
        opened.append(_claude_requests(t, main_count, rnd, ids, model, repeat))
        kids = []
        for k in range(children.get(n, 0)):
            child = t.subagent(f"a{n:08x}{k:08x}")
            _claude_requests(child, next(counts), rnd, ids, model)
            kids.append(child)
        t.write()
        _settle(t.path, t.clock - t.step)
        for child in kids:
            _settle(child.path, child.clock - child.step)
        if n >= MAINS - GROWN * 7 and n % 7 == 0 and len(corpus.grow) < GROWN:
            corpus.grow.append(t)
        corpus.files += 1 + len(kids)

    # its own random, so the files after it draw what they drew without it
    long_rnd = random.Random(LONG_REQUESTS)
    t = ClaudeTranscript(claude, session_id=LONG_SESSION, project="-work-long",
                         cwd="/work/long", start=now - LONG_AGO, step=10.0)
    for part in range(LONG_PARTS):
        if part:
            t.compaction(trigger="auto", pre_tokens=160_000)
        _claude_requests(t, LONG_REQUESTS // LONG_PARTS, long_rnd, ids, CLAUDE_MODELS[0])
    t.write()
    _settle(t.path, t.clock - t.step)
    corpus.files += 1

    imported = []
    picked = set(rnd.sample(range(ROLLOUTS), IMPORTED))
    rollout_starts = sorted(now - rnd.uniform(2 * HOUR, SPAN_DAYS * DAY)
                            for _ in range(ROLLOUTS))
    for n, began in enumerate(rollout_starts):
        thread = f"0190c000-0000-7000-8000-{n:012d}"
        is_imported = n in picked
        r = CodexRollout(codex, thread_id=thread, start=began,
                         step=float(rnd.randint(5, 40)), imported=is_imported,
                         cwd=f"/work/p{n % 60}")
        model = rnd.choice(CODEX_MODELS)
        for _turn in range(rnd.randint(1, 5)):
            r.turn(model)
            r.user("Fix the failing test.")
            for _ in range(rnd.randint(1, 8)):
                five = rnd.uniform(0, 100)
                spent = token_usage(input_tokens=rnd.randint(2_000, 120_000),
                                    cached=rnd.randint(0, 1_900),
                                    output=rnd.randint(20, 3_000))
                windows = rate_limits(primary=(five, 300, r.clock + 2 * HOUR),
                                      secondary=(five / 4, 10_080, r.clock + 3 * DAY))
                r.request(spent, response_id=f"resp_{n:05d}_{next(ids):08d}", limits=windows)
            r.assistant("Done.")
            r.turn_end()
        r.write()
        _settle(r.path, r.clock - r.step)
        if is_imported:
            imported.append(thread)
        corpus.files += 1
    write_imports(codex, imported)
    corpus.built_s = time.perf_counter() - start
    corpus.bytes = sum(p.stat().st_size for p in root.joinpath("harness").rglob("*.jsonl"))
    return corpus


@pytest.fixture(scope="module")
def corpus(tmp_path_factory) -> Iterator[Corpus]:
    """The corpus and its first pass, made once for the module and removed when it ends.
    This fixture runs outside the per-test fence, so it sets the environment itself, every
    home inside its tmp, before the pass runs."""
    root = tmp_path_factory.mktemp("bench")
    now = float(int(time.time() // HOUR) * HOUR)
    made = build(root, now)
    env = made.env(root / "home")
    with pytest.MonkeyPatch.context() as patch:
        for key in list(os.environ):
            if key not in env:
                patch.delenv(key)
        for key, value in env.items():
            patch.setenv(key, value)
        started = time.perf_counter()
        result = index.pass_(now=now, projects=None, workers=0, env=env)
        made.indexed_s = time.perf_counter() - started
        conn = store.connect(env=env, create=False)
        try:
            made.requests = conn.execute("SELECT count(*) FROM requests").fetchone()[0]
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()
        made.index_bytes = store.index_path(env).stat().st_size
        made.readings_bytes = (store.index_path(env).parent / "readings.db").stat().st_size
    assert (result.read, result.excluded, made.files) == (FILES - IMPORTED, IMPORTED, FILES)
    print(f"\ncorpus: {made.files} files, {made.requests} requests, "
          f"{made.bytes / 1e6:.0f} MB, built in {made.built_s:.1f} s; first pass "
          f"({result.workers} workers) {made.indexed_s:.1f} s; index.db "
          f"{made.index_bytes / 1e6:.1f} MB, readings.db {made.readings_bytes / 1e6:.1f} MB")
    yield made
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def bench(corpus, monkeypatch, fence) -> Corpus:
    """The test reads the corpus's harness roots and starts from a copy of its index."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(corpus.claude.parent))
    monkeypatch.setenv("CODEX_HOME", str(corpus.codex.parent))
    corpus.copy_index()
    return corpus


class Opens:
    """Counts the files this process opens under each of the corpus's roots while
    armed."""

    def __init__(self):
        self.roots: dict[str, int] = {}
        self.armed = False
        sys.addaudithook(self._hook)

    def _hook(self, event, args):
        if not self.armed or event != "open" or not args:
            return
        path = args[0]
        if isinstance(path, (str, bytes, os.PathLike)):
            text = os.fsdecode(path)
            for root in self.roots:
                if text.startswith(root):
                    self.roots[root] += 1


OPENS = Opens()


def _pass(corpus: Corpus, **kw) -> index.PassResult:
    kw.setdefault("now", corpus.now)
    kw.setdefault("projects", None)
    return index.pass_(**kw)


def test_the_index_of_the_corpus_and_its_size(bench):
    conn = store.connect(create=False)
    try:
        assert store.check(conn) == []
        files = conn.execute("SELECT count(*) FROM files").fetchone()[0]
        won = conn.execute("SELECT count(*) FROM requests WHERE won = 1").fetchone()[0]
    finally:
        conn.close()
    print(f"\nindex: {files} files, {bench.requests} requests ({won} claimed), "
          f"index.db {bench.index_bytes / 1e6:.1f} MB "
          f"({bench.index_bytes / bench.requests:.0f} bytes a request)")
    assert files == FILES


def worst(*pairs: tuple[float, float]) -> tuple[float, float]:
    """Of a test's (reading, budget) pairs, the one nearest its budget: what it reports."""
    return max(pairs, key=lambda pair: pair[0] / pair[1])


@pytest.mark.timed
def test_a_pass_with_nothing_changed_stats_each_source_and_takes_about_600_ms(bench, timed_reading):
    OPENS.roots = {str(bench.claude): 0, str(bench.codex): 0}
    OPENS.armed = True
    try:
        result = _pass(bench)
    finally:
        OPENS.armed = False
    assert (result.read, result.reused) == (0, FILES)
    opened = dict(OPENS.roots)
    taken = median_ms(lambda: _pass(bench), 5)
    print(f"\npass with nothing changed over {FILES} sources: {taken:.0f} ms; files "
          f"opened: claude {opened[str(bench.claude)]}, codex {opened[str(bench.codex)]}")
    timed_reading(taken, 600, "ms")
    assert opened[str(bench.claude)] == 0
    assert taken < 600 * timed_slack()


@pytest.mark.timed
def test_a_30_day_daily_over_the_stored_claims_takes_under_300_ms(bench, timed_reading):
    since = bench.now - 30 * DAY

    def daily():
        return reports.report("daily", since=since, fresh=False)

    first = daily()
    assert first.rows
    taken = median_ms(daily, 7)
    conn = store.connect(create=False)
    try:
        bare = median_ms(lambda: reports.daily(conn, since=since), 7)
        utc = median_ms(lambda: reports.daily(conn, since=since, tz="UTC"), 7)
        requests = conn.execute("SELECT count(*) FROM requests WHERE won = 1 AND ts >= ?",
                                (since,)).fetchone()[0]
    finally:
        conn.close()
    print(f"\n30-day daily over {requests} claimed requests: {taken:.0f} ms through "
          f"report(); {bare:.0f} ms on an open connection, {utc:.0f} ms in UTC")
    timed_reading(taken, 300, "ms")
    assert taken < 300 * timed_slack()


@pytest.mark.timed
@pytest.mark.parametrize("by", reports.TERMS_BY)
def test_a_30_day_terms_takes_under_300_ms_by_any_key(bench, by, timed_reading):
    since = bench.now - 30 * DAY
    session = LONG_SESSION if by == "agent" else None   # by agent reads one session

    def terms():
        return reports.report("terms", since=since, by=by, session=session, fresh=False)

    first = terms()
    assert first.rows and all(row["groups"] for row in first.rows)
    taken = median_ms(terms, 7)
    print(f"\n30-day terms by {by}: {taken:.0f} ms through report(), {len(first.rows)} rows")
    timed_reading(taken, 300, "ms")
    assert taken < 300 * timed_slack()


@pytest.mark.timed
def test_terms_over_all_time_by_model_takes_under_1_5_s(bench, timed_reading):
    def terms():
        return reports.report("terms", by="model", fresh=False)

    first = terms()
    models = reports.report("models", fresh=False)
    assert {row["model"] for row in first.rows} == {row["model"] for row in models.rows}
    assert first.total["requests"] == models.total["requests"] > 250_000
    taken = median_ms(terms, 5)
    print(f"\nterms by model over all time, {first.total['requests']} claimed requests: "
          f"{taken:.0f} ms through report()")
    timed_reading(taken, 1500, "ms")
    assert taken < 1500 * timed_slack()


@pytest.mark.timed
def test_the_requests_of_an_agent_of_6000_requests_take_under_150_ms(bench, timed_reading):
    def requests():
        return reports.report("requests", session=LONG_SESSION, fresh=False)

    first = requests()
    assert [row["n"] for row in first.rows] == list(range(1, LONG_REQUESTS + 1))
    assert all(row["split"] for row in first.rows)
    assert [mark["after"] for mark in first.total["marks"]] == [
        part * LONG_REQUESTS // LONG_PARTS for part in range(1, LONG_PARTS)]
    assert first.total["turns"] and first.total["marks_known"]
    taken = median_ms(requests, 7)
    print(f"\nrequests of one agent, {len(first.rows)} rows, {first.total['turns']} turns, "
          f"{len(first.total['marks'])} compactions: {taken:.0f} ms through report()")
    timed_reading(taken, 150, "ms")
    assert taken < 150 * timed_slack()


@pytest.mark.timed
def test_the_status_over_the_corpus_takes_under_1_s(bench, timed_reading):
    # the index pass, `moxi usage status` and the doctor all print it; a query that reads
    # every claimed row once per file takes minutes here
    first = time.perf_counter()
    got = reports.report("status", fresh=False)
    first = time.perf_counter() - first
    assert got.total["files"] == FILES and got.total["duplicate_files"] == 0
    conn = store.connect(create=False)
    try:
        bare = median_ms(lambda: reports.status(conn), 5)
        dup = median_ms(lambda: store.duplicates(conn), 5)
    finally:
        conn.close()
    print(f"\nstatus over {FILES} files: {first * 1000:.0f} ms through report(); "
          f"{bare:.0f} ms on an open connection, of which the duplicates {dup:.0f} ms")
    timed_reading(*worst((first * 1000, 1000), (bare, 1000)), "ms")
    assert first < 1 * timed_slack() and bare < 1000 * timed_slack()


@pytest.mark.timed
def test_the_claim_step_after_a_pass_that_read_13_files_takes_under_50_ms(
        bench, monkeypatch, timed_reading):
    rnd = random.Random(13)
    ids = iter(range(900_000_000, 10**10))
    for t in bench.grow:
        _claude_requests(t, 3, rnd, ids, CLAUDE_MODELS[0])
        t.flush()
    spent: list[tuple[float, int]] = []
    claim = store.claim

    def timed(conn, keys):
        keys = list(keys)
        start = time.perf_counter()
        changed = claim(conn, keys)
        spent.append((time.perf_counter() - start, len(keys)))
        return changed

    with monkeypatch.context() as patch:
        patch.setattr(store, "claim", timed)
        started = time.perf_counter()
        result = _pass(bench)
        whole = time.perf_counter() - started
    bench.adopt()
    assert (result.read, result.reused) == (GROWN, FILES - GROWN)
    conn = store.connect(create=False)
    try:
        assert store.check(conn) == []
    finally:
        conn.close()
    taken = sum(s for s, _ in spent) * 1000
    keys = sum(k for _, k in spent)
    print(f"\nclaim step after a pass that read {result.read} files: {taken:.1f} ms over "
          f"{keys} keys in {len(spent)} transactions (slowest {max(spent)[0] * 1000:.1f} "
          f"ms); the whole pass {whole * 1000:.0f} ms")
    timed_reading(taken, 50, "ms")
    assert taken < 50 * timed_slack()


def spare_cores(cpus: int) -> int:
    """The cores a rebuild's 4 workers can have to themselves on a machine of `cpus` CPUs:
    half of the CPUs are cores (two threads a core), one core is left for the test's own
    process and the machine's other work, and 4 workers use at most 4. A count, not a
    reading of which cores are idle. Fewer than two skips the test."""
    free = min(cpus // 2 - 1, 4)
    if free < 2:
        pytest.skip(f"fewer than two cores to spare by this machine's count ({cpus} CPUs)")
    return free


@pytest.mark.parametrize(("cpus", "free"), [(16, 4), (32, 4), (8, 3), (6, 2)])
def test_a_rebuild_counts_one_core_less_than_the_machine_has_and_at_most_4(cpus, free):
    assert spare_cores(cpus) == free


def test_a_rebuild_skips_with_fewer_than_two_cores_to_spare():
    with pytest.raises(pytest.skip.Exception, match="fewer than two cores to spare"):
        spare_cores(4)


@pytest.mark.timed
def test_a_rebuild_on_4_workers_takes_under_two_over_the_cores_of_one_workers(bench,
                                                                              monkeypatch,
                                                                              timed_reading):
    """A 4-worker rebuild takes under `2 / free` of a one-worker one, `free` being the
    cores the workers can have to themselves (`spare_cores`), half the CPUs this process
    may run on less one, at most 4. With 4 that is under half, not a quarter: the workers
    only read, and this process writes every row and runs the claim over every key alone,
    which takes more than a quarter of a one-worker rebuild whatever the workers do. With
    3 it is under two thirds. A ratio of two times of one run, its bound read from the
    machine's count, so no timed slack."""
    free = spare_cores(cpu_count())
    parent: dict[str, float] = {}

    def timing(name):
        real = getattr(store, name)

        def timed(*args, **kw):
            start = time.perf_counter()
            try:
                return real(*args, **kw)
            finally:
                parent[name] = parent.get(name, 0.0) + time.perf_counter() - start
        monkeypatch.setattr(store, name, timed)

    for name in ("upsert_file", "update_file", "upsert_requests", "delete_requests",
                 "claim_all"):
        timing(name)
    taken: dict[int, float] = {}
    spent: dict[int, dict[str, float]] = {}
    for workers in (1, 4):
        parent.clear()
        start = time.perf_counter()
        result = _pass(bench, rebuild=True, workers=workers)
        taken[workers] = time.perf_counter() - start
        spent[workers] = dict(parent)
        assert (result.read, result.excluded) == (FILES - IMPORTED, IMPORTED)
    conn = store.connect(create=False)
    try:
        assert store.check(conn) == []
    finally:
        conn.close()
    for workers in (1, 4):
        parts = ", ".join(f"{k} {v:.1f} s" for k, v in sorted(spent[workers].items()))
        print(f"\nrebuild on {workers} worker(s): {taken[workers]:.1f} s; in this "
              f"process: {parts}", end="")
    print(f"\nratio 4/1: {taken[4] / taken[1]:.2f}, under {2 / free:.2f} on {free} spare cores")
    timed_reading(taken[4] / taken[1], 2 / free, "x")
    assert taken[4] < taken[1] * 2 / free


def to_version_1() -> None:
    """Take the test's index back to version 1, as usage 0.1.0 left it: every table,
    column, index and view a later schema step added is gone, and `claimed` is version
    1's view again. It checks the result against a store made by `store.SCHEMA_1` alone."""
    conn = store.connect(create=False)
    try:
        # The views first: a column a view reads can't be dropped.
        conn.execute("DROP VIEW claimed_loads")
        conn.execute("DROP VIEW claimed")
        conn.execute("DROP INDEX files_source_root")
        conn.execute("DROP INDEX files_usage_account")
        conn.execute("ALTER TABLE files DROP COLUMN usage_account_id")
        conn.execute("ALTER TABLE files DROP COLUMN source_root")
        conn.execute("DROP TABLE loads")
        conn.execute("ALTER TABLE files DROP COLUMN loads_read")
        conn.execute("ALTER TABLE files DROP COLUMN carried_read")
        conn.execute("ALTER TABLE requests DROP COLUMN carried")
        conn.execute("DROP TABLE prompts")
        conn.execute("ALTER TABLE files DROP COLUMN prompts_read")
        conn.execute("DROP TABLE marks")
        conn.execute("ALTER TABLE files DROP COLUMN marks_read")
        conn.execute("ALTER TABLE requests DROP COLUMN context_window")
        conn.execute(store.SCHEMA_1[store.SCHEMA_1.index("CREATE VIEW claimed"):])
        conn.execute("UPDATE meta SET value = '1' WHERE key = 'index_version'")
        conn.execute("PRAGMA user_version = 1")
        conn.commit()
        assert _shape(conn) == _version_1_shape()
    finally:
        conn.close()


def _shape(conn) -> dict[tuple[str, str], list[str]]:
    """Each table, index and view of `conn` by type and name, with its columns; the core's
    `OWNER_TABLE` left out."""
    names = conn.execute("SELECT type, name FROM sqlite_master "
                         "WHERE name NOT LIKE 'sqlite_%'").fetchall()
    return {(kind, name): [row[1] for row in conn.execute(f'PRAGMA table_info("{name}")')]
            for kind, name in names if name != OWNER_TABLE}


def _version_1_shape() -> dict[tuple[str, str], list[str]]:
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(store.SCHEMA_1)
        return _shape(conn)
    finally:
        conn.close()


def _marks() -> int:
    conn = store.connect(create=False)
    try:
        assert store.check(conn) == []
        return conn.execute("SELECT count(*) FROM marks").fetchone()[0]
    finally:
        conn.close()


@pytest.mark.timed
def test_the_first_pass_after_the_upgrade_takes_under_1_2_times_a_rebuild(bench, timed_reading):
    """The upgrade's pass is a rebuild that also writes the marks; both run with the
    configured workers over the same files, already in the page cache."""
    start = time.perf_counter()
    rebuilt = _pass(bench, rebuild=True)
    rebuild = time.perf_counter() - start
    assert (rebuilt.read, rebuilt.excluded) == (FILES - IMPORTED, IMPORTED)
    assert _marks() == LONG_PARTS - 1
    to_version_1()
    start = time.perf_counter()
    upgraded = _pass(bench)
    upgrade = time.perf_counter() - start
    assert upgraded.migrated == (1, store.INDEX_VERSION) and upgraded.rebuild
    assert upgraded.read == FILES - IMPORTED
    assert _marks() == LONG_PARTS - 1
    print(f"\nrebuild ({rebuilt.workers} workers) {rebuild:.1f} s; the first pass after "
          f"the upgrade ({upgraded.workers} workers) {upgrade:.1f} s; "
          f"ratio {upgrade / rebuild:.2f}")
    timed_reading(upgrade / rebuild, 1.2, "x")
    assert upgrade < 1.2 * rebuild


@pytest.mark.timed
def test_limits_with_no_pull_over_the_corpus_takes_under_100_ms(bench, timed_reading):
    first = time.perf_counter()
    got = limits.limits(now=bench.now, pull=False)
    first = (time.perf_counter() - first) * 1000
    assert any(row.harness == "codex" and row.state == "fresh" for row in got.rows)
    taken = median_ms(lambda: limits.limits(now=bench.now, pull=False), 7)
    print(f"\nlimits() with no pull: {taken:.1f} ms (the first call {first:.1f} ms)")
    timed_reading(taken, 100, "ms")
    assert taken < 100 * timed_slack()


# --- the page's reads ----------------------------------------------------------------------
#
# Each is timed through the page server's own app as a browser asks it, in a new process
# over the test's homes, so nothing is kept: no catalog of the sessions module, no price
# table, no module loaded on first use. The sessions module names the sessions from the
# corpus's roots, as it does in a page server's process. The same process then waits out
# the catalog's reuse of its gather and reads again, so the roots are listed again while
# the heads read before are kept, as a later answer finds them.

#: Runs of each read, each in a process of its own; a bound holds the median run.
READ_RUNS = 3
#: How long the sessions module's catalog reuses a gather, in seconds.
GATHER_REUSE_S = 2.0
#: The bounds, in ms: about four times the slowest of ten runs on a quiet machine (the
#: opening reads 790 ms with nothing kept and 680 ms after the reuse, the sessions 470
#: and 430 ms), so that they hold on a loaded one.
OPENING_COLD_MS = 3_000
OPENING_LAPSED_MS = 3_000
SESSIONS_COLD_MS = 1_800
SESSIONS_LAPSED_MS = 1_800


def opening_reads(today: dt.date) -> list[tuple[str, dict[str, str]]]:
    """The reads the page sends as it opens at its own address with no filter set, on an
    install with projects: the limits, the status and Cost's 90 days; then, once the
    status has answered, the last 30 days' chart, projects, models and terms, the closed
    Sessions row's dearest session, and today's two dearest for Cost. All are sent at
    once here, which asks more of the server than the page does. Prices is left out: the
    page asks it only once the terms have answered, and it reads no index."""
    day = today.isoformat()
    month = {"since": (today - dt.timedelta(days=29)).isoformat(), "until": day}
    return [("/api/limits", {}), ("/api/status", {}),
            ("/api/daily", {"since": (today - dt.timedelta(days=89)).isoformat(),
                            "until": day}),
            ("/api/daily", {"by": "day", **month}), ("/api/projects", month),
            ("/api/models", month), ("/api/terms", {"by": "model", **month}),
            ("/api/sessions", {**month, "top": "1"}),
            ("/api/sessions", {"since": day, "until": day, "top": "2"})]


def sessions_reads(today: dt.date) -> list[tuple[str, dict[str, str]]]:
    """The first list of the Sessions section, opened over the last 30 days: the ten
    dearest."""
    return [("/api/sessions", {"since": (today - dt.timedelta(days=29)).isoformat(),
                               "until": today.isoformat(), "top": "10"})]


def _named(answer: dict) -> None:
    """Every session the answer sends was found by the sessions module."""
    assert answer["rows"] and all(row["known"] for row in answer["rows"]), answer["rows"]


def time_reads(which: str) -> None:
    """Run in a new process: send `which` reads together, once with nothing kept and
    again once the gather's reuse has lapsed, check the answers, and print the two times
    in ms as JSON."""
    from test_page import ask, served

    reads = {"opening": opening_reads, "sessions": sessions_reads}[which](dt.date.today())
    app = served()

    async def all_of_them():
        return await asyncio.gather(*(ask(app, path, query) for path, query in reads))

    def once() -> float:
        start = time.perf_counter()
        answers = asyncio.run(all_of_them())
        taken = (time.perf_counter() - start) * 1000
        assert [status for status, _ in answers] == [200] * len(reads), answers
        for (path, query), (_, body) in zip(reads, answers):
            if path == "/api/sessions" and query["top"] != "2":
                _named(body)
                assert len(body["rows"]) == int(query["top"]) < body["count"]
        return taken

    cold = once()
    time.sleep(GATHER_REUSE_S + 0.5)
    print(json.dumps({"cold": cold, "lapsed": once()}))


def _in_new_processes(which: str, cwd: Path) -> tuple[list[float], list[float]]:
    cold, lapsed = [], []
    code = (f"import sys; sys.path.insert(0, {str(Path(__file__).parent)!r}); "
            f"import test_bench; test_bench.time_reads({which!r})")
    for _ in range(READ_RUNS):
        done = subprocess.run([sys.executable, "-c", code], cwd=cwd, env=dict(os.environ),
                              capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        taken = json.loads(done.stdout.strip().splitlines()[-1])
        cold.append(taken["cold"])
        lapsed.append(taken["lapsed"])
    return cold, lapsed


def _runs(taken: list[float]) -> str:
    return f"median {statistics.median(taken):.0f} ms (" + ", ".join(
        f"{ms:.0f}" for ms in taken) + ")"


@pytest.mark.timed
def test_the_pages_opening_reads_sent_together_take_under_3_s_kept_or_not(bench, tmp_path,
                                                                          timed_reading):
    cold, lapsed = _in_new_processes("opening", tmp_path)
    print(f"\nthe page's {len(opening_reads(dt.date.today()))} opening reads sent together:"
          f" nothing kept {_runs(cold)}; after the gather's reuse {_runs(lapsed)}")
    timed_reading(*worst((statistics.median(cold), OPENING_COLD_MS),
                        (statistics.median(lapsed), OPENING_LAPSED_MS)), "ms", clock="child")
    assert statistics.median(cold) < OPENING_COLD_MS * timed_slack()
    assert statistics.median(lapsed) < OPENING_LAPSED_MS * timed_slack()


@pytest.mark.timed
def test_the_sessions_of_30_days_at_top_10_take_under_1_8_s_kept_or_not(bench, tmp_path,
                                                                        timed_reading):
    cold, lapsed = _in_new_processes("sessions", tmp_path)
    print(f"\n/api/sessions over 30 days at top=10: nothing kept {_runs(cold)}; after the "
          f"gather's reuse {_runs(lapsed)}")
    timed_reading(*worst((statistics.median(cold), SESSIONS_COLD_MS),
                        (statistics.median(lapsed), SESSIONS_LAPSED_MS)), "ms", clock="child")
    assert statistics.median(cold) < SESSIONS_COLD_MS * timed_slack()
    assert statistics.median(lapsed) < SESSIONS_LAPSED_MS * timed_slack()


#: turns' guard loader, which is the one importer of usage's guard declarations.
TURNS_GUARDS = "moxi_turns.guards"
GUARDS_FRESH = pytest.mark.xfail(
    strict=True, reason="a known miss: the declarations are turns' own Guard values, so "
    "importing them imports turns' guard module, which loads logging, dataclasses, re "
    "and tomllib (about 20-35 ms here); in turns' endpoint, the one importer, that is "
    "loaded already, and the next test holds the declarations alone to the budget")


def import_ms(module: str, cwd: Path, *, before: str = "", times: int = 15) -> float:
    """The median cost of importing `module` in a fresh interpreter, less the median of
    the same interpreter without it; `before` is imported first in both."""
    def run(code: str) -> float:
        start = time.perf_counter()
        subprocess.run([sys.executable, "-c", code], cwd=cwd, check=True)
        return time.perf_counter() - start

    first = f"import {before}; " if before else ""
    bare, loaded = [], []
    for _ in range(times):
        bare.append(run(first + "pass"))
        loaded.append(run(f"{first}import {module}"))
    return (statistics.median(loaded) - statistics.median(bare)) * 1000


@pytest.mark.timed
@pytest.mark.parametrize(("module", "budget"), [
    ("moxi_usage.listeners", 10.0), ("moxi_usage.mark", 10.0),
    ("moxi_usage.ceiling", 10.0),
    pytest.param("moxi_usage.guards", 10.0, marks=GUARDS_FRESH),
    ("moxi_usage.api", 15.0)])
def test_importing_a_hook_path_module_takes_under_its_budget(module, budget, tmp_path,
                                                              timed_reading):
    taken = import_ms(module, tmp_path)
    print(f"\nimport {module}: {taken:.1f} ms over a bare interpreter")
    timed_reading(taken, budget, "ms")
    assert taken < budget * timed_slack()


@pytest.mark.timed
def test_importing_the_guard_declarations_beside_turns_loader_takes_under_10_ms(tmp_path,
                                                                                timed_reading):
    turns = import_ms(TURNS_GUARDS, tmp_path)
    taken = import_ms("moxi_usage.guards", tmp_path, before=f"{TURNS_GUARDS}, moxi.modules")
    print(f"\nimport moxi_usage.guards: {taken:.1f} ms over an interpreter that holds "
          f"turns' guard loader and the core's modules (the loader alone {turns:.1f} ms)")
    timed_reading(taken, 10.0, "ms")
    assert taken < 10.0 * timed_slack()


# --- the hook path: the warn-at listener and the worker ceiling's judge -----------------
#
# Each is timed as turns calls it, one event or call at a time, over a long session as
# the hook path meets it: a main transcript of about 35 MB with an agent's file beside it,
# and the model rows in the test's tmp. The time is the function's own work; turns' round
# trip to the endpoint is not in it.
#
# The listener works each reader's restart point out from its own calls. As in the mark
# tests, the starting growth's weight is set so large that g stays the starting growth,
# and each chain's first four calls sit at its first context with a warm read of half of
# it, so S is that context, P half of it, and each mark's threshold is known exactly. A
# reader's first reads only catch up; a timed call is one after the reader has caught
# up, and reads the one request written since the call before, with its tool result.

HOOK_SESSION = "0190b000-0000-7000-8000-0000000005c1"
HOOK_AGENT = "a0190b00000005c1"
HOOK_MODEL = "claude-opus-5-5"
#: The price rows that give the model's `r` (0.05), with no write prices (`w` 1.0).
HOOK_PRICES = f"""
[[model]]
id = "{HOOK_MODEL}"
input = 10.0
output = 50.0
cache_read = 0.5
"""
#: The first context of the main chain and of the agent's: each one's S, and twice its P.
MAIN_FIRST, AGENT_FIRST = 40_000, 20_000


def _mark_at(first: int, mark_name: str) -> float:
    return thresholds.mark_exact(first, first / 2, thresholds.STARTING_GROWTH_TOKENS, 1.0,
                                 0.05, mark_name)


#: The main chain's 1x threshold (about 75,500), its floor (halfway from S), and the
#: agent's 1x threshold (about 45,100).
ONE_X = math.ceil(_mark_at(MAIN_FIRST, "1x"))
FLOOR_1X = math.floor(MAIN_FIRST + (_mark_at(MAIN_FIRST, "1x") - MAIN_FIRST) / 2)
AGENT_ONE_X = math.ceil(_mark_at(AGENT_FIRST, "1x"))
#: The long session: its requests, each with a tool result of about 11 KB.
HOOK_REQUESTS = 1_200
HOOK_RESULT = CODE * 13
#: The agent's requests, with the same results (about 6 MB).
AGENT_REQUESTS = 200
#: The ceiling's thresholds, in tokens of an agent's growth.
CEILING_WARN, CEILING_HARD = 100_000, 150_000
#: Calls per timed batch, and batches; a measure is the median batch's mean, or the
#: fastest batch's where a test passes `take=min`.
CALLS, BATCHES = 200, 7
OFF_CALLS = 20_000


def per_call_ms(run: Callable[[], object], calls: int = CALLS, batches: int = BATCHES, *,
                take: Callable[[list[float]], float] = statistics.median) -> float:
    """The milliseconds a call of `run` takes: `take` (the median by default) of the
    means of `batches` batches of `calls` calls each."""
    means = []
    for _ in range(batches):
        start = time.perf_counter()
        for _ in range(calls):
            run()
        means.append((time.perf_counter() - start) / calls)
    return take(means) * 1000


def test_a_per_call_measure_is_the_median_batch_mean_or_the_fastest_on_request(monkeypatch):
    def clock() -> Callable[[], float]:
        # Three batches of two calls that take 6, 2 and 4 ms: means of 3, 1 and 2 ms.
        ticks = iter([0.0, 0.006, 1.0, 1.002, 2.0, 2.004])
        return lambda: next(ticks)

    monkeypatch.setattr(time, "perf_counter", clock())
    assert per_call_ms(lambda: None, 2, 3) == pytest.approx(2.0)
    monkeypatch.setattr(time, "perf_counter", clock())
    assert per_call_ms(lambda: None, 2, 3, take=min) == pytest.approx(1.0)


class LongSession:
    """A Claude main transcript of `HOOK_REQUESTS` requests whose context climbs from
    `MAIN_FIRST` to `last`, with one agent of `AGENT_REQUESTS` requests whose context
    climbs from `agent_base` to `agent_last`. Each chain's first four calls sit at its
    first context, the first of them reading half of it from cache."""

    def __init__(self, *, last: int, agent_base: int = AGENT_FIRST,
                 agent_last: int = 40_000):
        self.t = ClaudeTranscript(Path(sessions.root("claude")), session_id=HOOK_SESSION,
                                  start=1793400000.0, step=5.0)
        self.last, self.agent_last = last, agent_last
        self._requests(self.t, HOOK_REQUESTS, MAIN_FIRST, last)
        self.child = self.t.subagent(HOOK_AGENT)
        self._requests(self.child, AGENT_REQUESTS, agent_base, agent_last)
        self.t.write()
        self.bytes = self.t.path.stat().st_size
        self.agent_bytes = self.child.path.stat().st_size

    @staticmethod
    def _request(t: ClaudeTranscript, context: int, m: int, result: str, *,
                 read: int | None = None) -> None:
        if m % 4 == 0:
            t.user("Look at the module and say what is left.")
        read = context - 1_003 if read is None else read
        req = t.request(model=HOOK_MODEL,
                        usage_block=usage(input_tokens=3, cache_read=read,
                                          cache_write=context - read - 3, output=400))
        call = req.tool_use("Read", {"file_path": f"/work/project/src/m{m % 50}.py"})
        t.tool_result(call, result)

    @classmethod
    def _requests(cls, t: ClaudeTranscript, n: int, first: int, last: int) -> None:
        settle = thresholds.SETTLE_CALL
        for m in range(n):
            climb = max(0, m - settle + 1)
            context = first + (last - first) * climb // max(1, n - settle)
            cls._request(t, context, m, HOOK_RESULT, read=first // 2 if m == 0 else None)

    def more(self, *, result: str = HOOK_RESULT) -> None:
        """Append one more request to each chain, at its last context, with its tool
        result: what a reader reads at its next call."""
        self._request(self.t, self.last, HOOK_REQUESTS, result)
        self.t.flush()
        self._request(self.child, self.agent_last, AGENT_REQUESTS, HOOK_RESULT)
        self.child.flush()

    def event(self, *, env: dict[str, str], agent_id: str | None = None):
        """An after-tool event of the session, its environment this process's with `env`
        over it, as a real event carries its process's whole environment."""
        return types.SimpleNamespace(
            event="after-tool", harness="claude", session_id=HOOK_SESSION,
            env={**os.environ, **env},
            agent_id=agent_id, tool="Read", tool_use_id="toolu_1", is_error=False,
            point="after", record_path=str(self.t.path), cwd="/work/project")

    def call(self, tool: str = "Grep", tool_input: dict | None = None):
        return types.SimpleNamespace(
            harness="claude", session_id=HOOK_SESSION, agent_id=HOOK_AGENT, tool=tool,
            tool_use_id="toolu_1", input=tool_input or {}, cwd="/work/project",
            record_path=str(self.t.path), env={}, prompts=())


def reader_of(event):
    """The listener's reader for `event`'s main session or agent."""
    from moxi_usage import mark

    return mark._session("claude", HOOK_SESSION).reader(event.agent_id)


def caught_up(event) -> str | None:
    """Call the listener with `event` until its reader has read the whole file and caught
    up (a 35 MB file takes several reads, and a first read only catches up); the answer
    of the call that did. Every call before it answers None."""
    from moxi_usage import mark

    for _ in range(64):
        got = mark.on_tool(event)
        if reader_of(event).caught_up:
            return got
        assert got is None
    raise AssertionError("the reader never caught up")


def again(event, cursor: str) -> Callable[[], str | None]:
    """A listener call that reads what was written after `cursor`, as each call reads
    the request written since the one before: the reader's cursor is put back first."""
    from moxi_usage import mark

    held = reader_of(event)

    def run() -> str | None:
        held.cursor = cursor
        return mark.on_tool(event)

    return run


@pytest.fixture
def hook(monkeypatch):
    """The price rows and usage's config in the test's tmp; g held at the starting
    growth; the listener's and the judge's state empty; no crossing handlers."""
    from moxi_usage import ceiling, mark

    from conftest import write_config

    def config(extra: str = "") -> None:
        write_config(HOOK_PRICES + extra)

    mark.reset()
    ceiling.reset()
    config()
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)
    monkeypatch.setattr(mark, "handlers", lambda: [])
    yield config
    mark.reset()
    ceiling.reset()


@pytest.mark.timed
def test_the_warn_at_listener_takes_under_1_ms_a_call_when_marked(hook, timed_reading):
    from moxi_usage import mark

    below = LongSession(last=70_000)
    assert below.last < ONE_X and below.agent_last < AGENT_ONE_X
    marked = {mark.WARN_AT_ENV: "1x", mark.CROSSING_AT_ENV: "1.5x"}
    main, agent = below.event(env=marked), below.event(env=marked, agent_id=HOOK_AGENT)
    assert caught_up(main) is None and caught_up(agent) is None
    assert mark.floor(main) == FLOOR_1X
    at, agent_at = reader_of(main).cursor, reader_of(agent).cursor
    below.more()
    call, agent_call = again(main, at), again(agent, agent_at)
    assert call() is None and agent_call() is None
    armed = per_call_ms(call)
    agents = per_call_ms(agent_call)
    floor = per_call_ms(lambda: mark.floor(main))
    assert mark.floor(main) == FLOOR_1X
    # Where a call's time goes: the read of the new request, the point its fold gives,
    # the selection.
    source = sessions.Source("claude", str(below.t.path), HOOK_SESSION)
    most = int(mark.READ_MAX_MIB * 1024 * 1024)
    read = per_call_ms(lambda: sessions.records_since(source, at, kinds=("request",),
                                                      max_bytes=most))
    state = reader_of(main).fold
    point = per_call_ms(lambda: thresholds.point(state, marks=["1.5x", "1x"]))
    select = per_call_ms(lambda: mark.selected(marked))

    mark.reset()
    past = LongSession(last=160_000)
    main = past.event(env=marked)
    assert caught_up(main) == mark.notice_line(160_000, "1x", HOOK_MODEL)
    at = reader_of(main).cursor
    past.more()
    call = again(main, at)
    assert call() is None                                # fired: said once per rise
    fired = per_call_ms(call)
    fired_floor = per_call_ms(lambda: mark.floor(main))
    assert mark.floor(main) == 0                         # its re-arm must be seen
    print(f"\nwarn-at listener over a {below.bytes / 1e6:.0f} MB transcript, both marks "
          f"stamped, each call reading one new request: {armed:.3f} ms a call below the "
          f"mark, {fired:.3f} ms past it (fired); an agent's call over its "
          f"{below.agent_bytes / 1e6:.0f} MB file {agents:.3f} ms; floor {floor:.3f} ms "
          f"below, {fired_floor:.4f} ms fired. Of a call: records_since {read:.3f} ms, "
          f"the point {point:.3f} ms, the selection {select:.4f} ms")
    timed_reading(max(armed, fired, agents, floor, fired_floor), 1.0, "ms")
    assert max(armed, fired, agents, floor, fired_floor) < 1.0 * timed_slack()


#: A large tool result: on a heavy user's machine about one in 160 is over 100 KB.
LARGE_RESULT_KB = 150


@pytest.mark.timed
def test_the_warn_at_listener_takes_under_1_ms_a_call_after_a_large_tool_result(hook,
                                                                                timed_reading):
    from moxi_usage import mark

    large = CODE * (LARGE_RESULT_KB * 1024 // len(CODE))
    s = LongSession(last=70_000)
    main = s.event(env={mark.WARN_AT_ENV: "1x"})
    assert caught_up(main) is None
    at = reader_of(main).cursor
    s.more(result=large)                     # the next call reads both
    call = again(main, at)
    assert call() is None
    taken = per_call_ms(call)
    source = sessions.Source("claude", str(s.t.path), HOOK_SESSION)
    most = int(mark.READ_MAX_MIB * 1024 * 1024)
    read = per_call_ms(lambda: sessions.records_since(source, at, kinds=("request",),
                                                      max_bytes=most))
    print(f"\nwarn-at listener after a {len(large) // 1024} KB tool result: {taken:.3f} ms "
          f"a call, of which records_since {read:.3f} ms")
    timed_reading(taken, 1.0, "ms")
    assert taken < 1.0 * timed_slack()


@pytest.mark.timed
def test_the_warn_at_listener_with_both_purposes_off_takes_about_10_microseconds(hook,
                                                                                 timed_reading):
    from moxi_usage import mark

    s = LongSession(last=160_000, agent_base=20_000, agent_last=20_000)
    unstamped, stamped_off = s.event(env={}), s.event(env={mark.WARN_AT_ENV: "off"})
    agent = s.event(env={}, agent_id=HOOK_AGENT)
    for e in (unstamped, stamped_off, agent):
        assert mark.on_tool(e) is None
    assert mark.floor(unstamped) == mark.floor(stamped_off) == mark.NEVER
    # Each path's fastest batch: the code's cost, not a slow moment on the machine. A timed
    # record kept before this test took the minimum holds medians, so its older readings
    # run higher than these and aren't compared with them.
    times = {name: per_call_ms(run, OFF_CALLS, take=min) for name, run in (
        ("unstamped", lambda: mark.on_tool(unstamped)),
        ("stamped off", lambda: mark.on_tool(stamped_off)),
        ("an agent's", lambda: mark.on_tool(agent)),
        ("floor", lambda: mark.floor(unstamped)))}
    assert mark._sessions == {}
    print("\nwarn-at listener with both purposes off, per call, fastest batch: " + ", ".join(
        f"{name} {ms * 1000:.1f} us" for name, ms in times.items()))
    timed_reading(max(times.values()), 0.01, "ms")
    assert max(times.values()) < 0.01 * timed_slack()


@pytest.mark.timed
def test_the_ceiling_judge_takes_under_2_ms_a_call_below_the_band_and_past_the_hard_mark(
        hook, tmp_path, timed_reading):
    from moxi_usage import ceiling

    handoff = tmp_path / "handoff"
    handoff.mkdir()
    hook(f"\n[ceiling]\nwarn_tokens = {CEILING_WARN}\nhard_tokens = {CEILING_HARD}\n"
         f"handoff_roots = [{json.dumps(str(handoff))}]\n")
    below = LongSession(last=90_000, agent_base=20_000, agent_last=50_000)
    call = below.call()
    assert ceiling.judge(call) is None
    under = per_call_ms(lambda: ceiling.judge(call))
    returning = below.call("StructuredOutput")
    returns = per_call_ms(lambda: ceiling.judge(returning))

    ceiling.reset()
    past = LongSession(last=90_000, agent_base=20_000, agent_last=20_000 + CEILING_HARD)
    refused, report = past.call(), past.call(
        "Write", {"file_path": str(handoff / "report.md"), "content": "done"})
    first = ceiling.judge(refused)
    assert type(first).__name__ == "Deny", first
    assert ceiling.judge(report) is None
    denied = per_call_ms(lambda: ceiling.judge(refused))
    allowed = per_call_ms(lambda: ceiling.judge(report))
    print(f"\nceiling judge over a {below.agent_bytes / 1e6:.0f} MB agent file: "
          f"{under:.3f} ms a call below the band, {returns:.4f} ms for a return tool; "
          f"past the hard mark {denied:.3f} ms a refused call, {allowed:.3f} ms a "
          f"hand-off write the allowlist lets through")
    timed_reading(max(under, denied, allowed), 2.0, "ms")
    assert under < 2.0 * timed_slack()
    assert max(denied, allowed) < 2.0 * timed_slack()          # BUDGETS' hook_ms
