"""rounds' start preview: the start lines a launch's agent would get and the skill's line
its tool lists, for turns' start count, read as a start reads them less what writes,
runs git or asks about a launch that exists, and changing nothing."""

from __future__ import annotations

import logging
import os
import sqlite3
import subprocess
import sys
import threading
from collections import Counter
from contextlib import ExitStack, closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import own_path
from test_queue_read import job as queue_job
from test_queue_read import stand_in
from test_start_lines import Seats

from moxi import modules, paths, store
from moxi_rounds import index, listener, log, opening, queue_read, start_lines, start_preview
from moxi_rounds import paths as own_paths
from moxi_rounds.errors import UnfencedTest

turns = pytest.importorskip("moxi_turns")

LEAD = "lead-a"
NAME_ENV = start_lines.COMMS_NAME_ENV
ENV = {NAME_ENV: f"{LEAD}@home"}
#: The bound of a start whose `next_line` is held, and of a preview beside it.
HELD_BOUND_S = 1.0
#: The bound of a preview that is meant to run out.
SHORT_BOUND_S = 0.3
#: The bound of every other preview here, so a slow machine's first reads fit in it.
ROOMY_BOUND_S = 60.0
SKILL_DIR = Path(start_preview.__file__).parent / "skills" / start_preview.SKILL


@pytest.fixture(autouse=True)
def roomy_bound(monkeypatch):
    """No test runs out of a start's own bound by chance; one about the bound sets its own."""
    monkeypatch.setattr(start_lines, "_bound_s", lambda: ROOMY_BOUND_S)


@pytest.fixture
def held(monkeypatch):
    """`held(value)`: a read that waits until the test ends, then gives `value`. The
    reads left running are let go and waited for before the stand-ins go."""
    gate = threading.Event()

    def hold(value=None):
        def waiting(*args, **kwargs):
            gate.wait(60)
            return value(*args, **kwargs) if callable(value) else value
        return waiting

    yield hold
    gate.set()
    for worker in threading.enumerate():
        if worker.name == start_lines.THREAD:
            worker.join(60)


@pytest.fixture
def turns_config(tmp_path, fenced):
    """`turns_config(text)`: write `text` as turns' config file."""
    def write(text: str) -> None:
        path = own_path(paths.Layout("turns").config_file(), tmp_path, fenced)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    return write


@pytest.fixture
def listed(turns_config):
    """rounds on turns' start list."""
    turns_config('[start]\norder = ["launcher", "rounds"]\n')


@pytest.fixture
def rounds_of(tmp_path, add_project, write_config, capsys, listed):
    """`rounds_of(*slugs, lead=LEAD)`: open rounds of `proj-a` led by `lead`."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    write_config("")

    def open_them(*slugs, lead=LEAD):
        for slug in slugs:
            opening.open_round(f"proj-a/{slug}", description="a placeholder round",
                               by="planner", lead=lead)
        capsys.readouterr()

    return open_them


@pytest.fixture
def no_tender(monkeypatch):
    monkeypatch.setattr(start_lines, "_is_tender", lambda key: False)


@pytest.fixture
def a_held_start(monkeypatch, held):
    """A start whose `next_line` is held past the bound, so each round shown has its
    short line; the preview's bound is the same."""
    from moxi_rounds import next_step

    monkeypatch.setattr(next_step, "next_line", held({"line": "next: never shown"}))
    monkeypatch.setattr(start_lines, "_bound_s", lambda: HELD_BOUND_S)


def request(name=None, *, env=None, harness="claude", **settings):
    return turns.PreviewRequest(harness, "/work", name, settings,
                                {**os.environ, **(ENV if env is None else env)})


def started(env=ENV):
    """What `listener.start` gives a start of the session whose environment is `env`."""
    return listener.start(SimpleNamespace(event="start", source="startup", env=env,
                                          cwd="/work"))


def parts(found, kind):
    return [part for part in found or () if part.kind == kind]


def text_of(found):
    [part] = parts(found, "text") or [None]
    return None if part is None else part.text


def same(req=None, env=ENV):
    """The start's text and the preview's, for one name."""
    start_text = started(env)
    found = start_preview.preview(request(env=env) if req is None else req)
    return start_text, found


def place_skill(skills_dir: Path, text: str | None = None) -> Path:
    """Place the skill in `skills_dir`, with the package's own words or `text`."""
    file = skills_dir / start_preview.SKILL / start_preview.SKILL_FILE
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text((SKILL_DIR / "SKILL.md").read_text(encoding="utf-8") if text is None
                    else text, encoding="utf-8")
    return file


def own_line() -> str:
    return start_preview.skill_line((SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"))


def skills_dir_of(harness: str, env=None) -> Path:
    from moxi import place

    return place.harnesses(env=env)[0][harness].skills


# -- the lines are the start's ---------------------------------------------------------------


def test_a_lead_with_two_open_rounds_gets_the_starts_lines(rounds_of, monkeypatch,
                                                           no_tender, a_held_start):
    rounds_of("one", "two")
    stand_in(monkeypatch, Seats())

    start_text, found = same()

    assert start_text.startswith("rounds: you lead 2 open rounds.\n")
    [part] = parts(found, "text")
    assert part.text == start_text
    assert (part.note, part.if_off) == ("the rounds it leads",
                                         "it won't be told where its rounds stand")
    assert (part.route, part.kept, part.most_chars, part.later_text) == (
        "start-list", False, None, "")


def test_past_the_rounds_shown_the_rest_are_counted_as_at_a_start(
        rounds_of, monkeypatch, write_config, no_tender, a_held_start):
    rounds_of("one", "two", "three")
    write_config("[start_lines]\nrounds = 2\n")
    stand_in(monkeypatch, Seats())

    start_text, found = same()

    assert start_text.splitlines()[-1] == f"and 1 more: moxi rounds list --lead {LEAD}"
    assert text_of(found) == start_text


def test_start_lines_max_holds_as_at_a_start(rounds_of, monkeypatch, write_config,
                                             no_tender, a_held_start):
    rounds_of("one", "two", "three", "four")
    write_config("[start_lines]\nmax = 3\n")
    stand_in(monkeypatch, Seats([queue_job("job-9", "failed", name="proj-a/one",
                                           ended_at=log.stamp())]))

    start_text, found = same()

    assert len(start_text.splitlines()) == 3
    assert text_of(found) == start_text


def test_a_round_whose_log_cant_be_read_says_so_as_at_a_start(
        rounds_of, monkeypatch, no_tender, tmp_path, a_held_start):
    from moxi import cli

    rounds_of("one", lead=None)
    rounds_of("two")
    assert cli.main(["projects", "set", "proj-a", "--lead", f"{LEAD}@home"]) == 0
    with log.round_log(tmp_path / "notes" / "rounds" / "one").open("ab") as fh:
        fh.write(b"not an event\n")
    stand_in(monkeypatch, Seats())

    start_text, found = same()

    assert "rounds: proj-a/one unreadable" in start_text.splitlines()
    assert text_of(found) == start_text


def test_a_landing_and_a_failed_job_of_the_last_day_as_at_a_start(
        rounds_of, monkeypatch, no_tender, a_held_start):
    rounds_of("one")
    now = log.stamp()
    stand_in(monkeypatch, Seats([queue_job("job-9", "failed", name="proj-a/one",
                                           ended_at=now)]))
    real = log.read_round
    monkeypatch.setattr(log, "read_round", lambda path: [
        *real(path), {"type": "finish.done", "stage": "B2", "at": now}])

    start_text, found = same()

    assert start_text.splitlines()[-1] == (
        "in the last day: landed proj-a/one B2; failed job-9 (proj-a/one B1 build)")
    assert text_of(found) == start_text


def test_a_handoff_the_start_reads_is_not_read_by_the_preview(rounds_of, monkeypatch,
                                                              no_tender, a_held_start):
    rounds_of("one")
    now = log.stamp()
    seats = stand_in(monkeypatch, Seats(
        [queue_job("job-9", "failed", name="proj-a/one", ended_at=now)],
        handoff={"path": "/notes/handoffs/x.md", "written_at": now}))

    found = start_preview.preview(request())

    assert text_of(found).splitlines()[-1].startswith("in the last day: failed job-9")
    assert seats.handoffs_asked == []


@pytest.mark.parametrize("own_rounds", [True, False])
def test_the_tenders_lines_as_at_a_start(rounds_of, monkeypatch, a_held_start, own_rounds):
    rounds_of("one", lead=LEAD if own_rounds else "someone-else")
    monkeypatch.setattr(start_lines, "_is_tender", lambda key: key == LEAD)
    stand_in(monkeypatch, Seats(
        [queue_job("job-1", "running", name="proj-a/one")],
        notices=[{"id": 1, "job_id": "job-7"}, {"id": 2, "job_id": "job-8"}]))

    start_text, found = same()

    assert start_text.startswith("queue: 2 need you in the last day; first: job-7, job-8\n"
                                 "rounds waiting on the queue: 1")
    [part] = parts(found, "text")
    assert part.text == start_text
    assert part.note == ("the rounds it leads" if own_rounds
                         else "what the queue needs from it")


# -- who gets lines ---------------------------------------------------------------------------


def test_no_name_or_a_name_that_leads_nothing_gets_no_lines(rounds_of, monkeypatch,
                                                            no_tender):
    rounds_of("one", lead="someone-else")
    stand_in(monkeypatch, Seats())
    bare = {k: v for k, v in os.environ.items() if k != NAME_ENV}

    assert start_preview.preview(turns.PreviewRequest("claude", "/work", None, {},
                                                      bare)) is None
    assert start_preview.preview(request()) is None
    assert started() is None


def test_a_headless_launch_gets_no_lines(rounds_of, monkeypatch, no_tender):
    rounds_of("one")
    stand_in(monkeypatch, Seats())

    assert start_preview.preview(request(target="headless")) is None
    assert text_of(start_preview.preview(request(target="window"))).startswith(
        "rounds: you lead 1 open round.")


@pytest.mark.parametrize("order", [None, '["launcher", "fleet"]'])
def test_off_the_start_list_no_round_is_read_and_no_lines_are_given(
        rounds_of, monkeypatch, no_tender, turns_config, order):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    # No order set is the shipped list, which doesn't hold rounds.
    turns_config("" if order is None else f"[start]\norder = {order}\n")
    asked = []
    monkeypatch.setattr(start_lines, "_Reading",
                        lambda *a, **k: asked.append(a) or pytest.fail("a read ran"))
    monkeypatch.setattr(queue_read, "read", lambda *a, **k: asked.append(a))
    monkeypatch.setattr(index, "glance", lambda *a, **k: asked.append(a))

    assert start_preview.preview(request()) is None
    assert asked == []


def test_a_start_list_that_cant_be_read_is_read_as_holding_rounds(rounds_of, monkeypatch,
                                                                  no_tender, turns_config):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    turns_config("[start\n")

    assert start_lines.listed() is True
    assert text_of(start_preview.preview(request())).startswith("rounds: you lead 1 ")


def test_the_start_list_is_read_from_the_requests_env(rounds_of, monkeypatch,
                                                      no_tender, tmp_path):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    moved = {**ENV, "MOXI_TURNS_CONFIG_HOME": str(tmp_path / "other-config")}
    path = paths.Layout("turns").config_file({**os.environ, **moved})
    assert tmp_path in path.parents
    path.parent.mkdir(parents=True)
    path.write_text('[start]\norder = ["fleet"]\n', encoding="utf-8")

    assert start_lines.listed() is True
    assert start_lines.listed({**os.environ, **moved}) is False
    assert start_preview.preview(request(env=moved)) is None
    assert text_of(start_preview.preview(request()))


def test_the_requests_name_comes_before_the_environments_any_scope_left_off(
        rounds_of, monkeypatch, no_tender):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    nobody = {NAME_ENV: "nobody@home"}

    assert text_of(start_preview.preview(request(f"{LEAD}@elsewhere", env=nobody)))
    assert start_preview.preview(request("nobody", env=ENV)) is None
    assert text_of(start_preview.preview(request(None, env=ENV)))


def test_without_comms_the_environments_name_alone_counts(rounds_of, monkeypatch,
                                                         no_tender):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    real = modules.available
    monkeypatch.setattr(modules, "available",
                        lambda name: False if name == "comms" else real(name))

    assert start_preview.preview(request(LEAD, env={})) is None
    assert text_of(start_preview.preview(request("nobody", env=ENV)))


# -- only reads ---------------------------------------------------------------------------------


class Watched(Seats):
    """`Seats` whose launch reads fail the test: a preview asks neither."""

    def seat_handoff(self, key, *, cwd=None):
        raise AssertionError("seat_handoff was called")

    def start_skipped(self, env):
        raise AssertionError("start_skipped was called")


def no_process(*_args, **_kwargs):
    raise PermissionError("no process may start here")


def test_next_line_seat_handoff_start_skipped_and_ready_are_never_called_and_no_process(
        rounds_of, monkeypatch, no_tender):
    from moxi_rounds import next_step

    rounds_of("one", "two")
    stand_in(monkeypatch, Watched())
    called = []
    monkeypatch.setattr(next_step, "next_line",
                        lambda *a, **k: called.append("next_line") or {"line": "x"})
    monkeypatch.setattr(listener, "ready", lambda *a, **k: called.append("ready"))
    monkeypatch.setattr(listener, "_spawn", lambda *a, **k: called.append("spawn"))
    monkeypatch.setattr(subprocess, "Popen", no_process)
    for name in ("posix_spawn", "posix_spawnp", "fork", "system"):
        if hasattr(os, name):
            monkeypatch.setattr(os, name, no_process)

    found = start_preview.preview(request())

    assert text_of(found).startswith("rounds: you lead 2 open rounds.\n")
    assert all(line.endswith(" (from the index)") for line in text_of(found).splitlines()[1:])
    assert called == []


def snapshot(*roots: Path, ignore: frozenset[Path] = frozenset()) -> dict[str, bytes]:
    found = {}
    for root in roots:
        for top, _dirs, files in os.walk(root):
            for name in files:
                path = Path(top, name)
                if path in ignore:
                    continue
                found[str(path)] = path.read_bytes() if not path.is_symlink() else b"->"
            found[top] = b"<dir>"
    return found


@pytest.mark.parametrize("indexed", [True, False])
def test_a_preview_changes_no_file_and_logs_nothing(rounds_of, monkeypatch, tmp_path,
                                                    fence, caplog, indexed):
    rounds_of("one", "two")
    place_skill(skills_dir_of("claude"))
    monkeypatch.setattr(start_lines, "_is_tender", lambda key: True)
    stand_in(monkeypatch, Seats([queue_job("job-9", "failed", name="proj-a/one",
                                           ended_at=log.stamp())],
                                notices=[{"id": 1, "job_id": "job-7"}]))
    index_db = own_paths.index_file()
    if not indexed:
        index_db.unlink()
    sidecars = frozenset(index_db.with_name(index_db.name + suffix) for suffix in ("-wal", "-shm"))
    roots = (tmp_path, fence.short)
    before = snapshot(*roots, ignore=sidecars)
    caplog.set_level(logging.DEBUG)

    found = start_preview.preview(request())

    assert [p.kind for p in found] == ["text", "skill"]
    assert snapshot(*roots, ignore=sidecars) == before
    assert index_db.exists() is indexed
    assert caplog.records == []


@pytest.mark.parametrize("mode", ["idle", "pending", "delete"])
def test_the_preview_reads_real_stores_quietly(rounds_of, monkeypatch, caplog, mode):
    launcher_store = pytest.importorskip("moxi_launcher.store")
    queue_store = pytest.importorskip("moxi_launcher.queue_store")
    rounds_of("one")
    monkeypatch.setattr(start_lines, "_is_tender", lambda key: True)
    index_db, launcher_db = own_paths.index_file(), launcher_store.path()
    with ExitStack() as writers:
        if mode == "delete":
            with closing(sqlite3.connect(index_db)) as conn:
                assert conn.execute("PRAGMA journal_mode = DELETE").fetchone() == ("delete",)
        if mode == "pending":
            index_conn = writers.enter_context(closing(store.connect(index_db, create=False)))
            index_conn.execute("PRAGMA wal_autocheckpoint = 0")
            index_conn.execute("CREATE TABLE pending (value TEXT)")
        with ExitStack() as setup:
            keep = writers if mode == "pending" else setup
            launcher_conn = keep.enter_context(closing(launcher_store.connect()))
            launcher_conn.execute("PRAGMA wal_autocheckpoint = 0")
            job = queue_store.add(launcher_conn, job_id="job-1", by=LEAD, work="build",
                                  harness="claude", chain="chain-1", notify=None, cwd="/work",
                                  brief="Build it.", settings={})
            queue_store.add_event(launcher_conn, job, "notice",
                                  {"text": "Read this.", "needs": "tender", "to": [LEAD]})

        databases = (index_db, launcher_db)
        stores = {db.parent for db in databases}
        files_before = {path for parent in stores for path in parent.iterdir()}
        sidecars = {db.with_name(db.name + suffix)
                    for db in databases for suffix in ("-wal", "-shm")}
        pending = {db.with_name(db.name + "-wal") for db in databases
                   if mode == "pending"}
        before = {path: path.read_bytes() for path in {*databases, *pending}}
        if mode == "pending":
            assert all(before[path] for path in pending)

        # Record which real opener is used, even if SQLite removes a sidecar on close.
        opened = Counter()
        connect_read_only = store.connect_read_only

        def read_only(path, **kwargs):
            opened[Path(path)] += 1
            return connect_read_only(path, **kwargs)

        monkeypatch.setattr(store, "connect_read_only", read_only)
        caplog.set_level(logging.DEBUG)
        caplog.clear()
        found = start_preview.preview(request())

        assert "first: job-1" in text_of(found)
        assert "rounds: you lead 1 open round." in text_of(found)
        assert caplog.records == []
        assert opened == {index_db: 1, launcher_db: 2}
        files_after = {path for parent in stores for path in parent.iterdir()}
        assert files_before - sidecars == files_after - sidecars
        assert {path: path.read_bytes() for path in before} == before


# -- what can't be read is unknown --------------------------------------------------------------


def other_preview(_request):
    return [turns.StartPart(kind="text", text="x" * 10, route="launch", note="other")]


def only(monkeypatch, names, more=()):
    """Keep turns' groups to the entries of the modules `names`, and the stand-ins `more`."""
    real = modules.extensions

    def extensions(group, *, module=None):
        found = real(group, module=module)
        if group not in ("moxi.turns.start_previews", "moxi.turns.listeners"):
            return found
        kept = [one for one in found if one.module in names]
        return kept + (list(more) if group == "moxi.turns.start_previews" else [])

    monkeypatch.setattr(modules, "extensions", extensions)


def other_entry():
    return SimpleNamespace(name="other", load=lambda: other_preview)


def test_a_read_past_the_bound_raises_and_turns_counts_rounds_unknown(
        rounds_of, monkeypatch, no_tender, held, caplog):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    monkeypatch.setattr(queue_read, "read", held(queue_read.Read(queue_read.READ)))
    monkeypatch.setattr(start_lines, "_bound_s", lambda: SHORT_BOUND_S)
    only(monkeypatch, {"rounds"}, [other_entry()])
    caplog.set_level(logging.DEBUG)

    with pytest.raises(start_lines.Late):
        start_preview.preview(request())
    cost = turns.start_cost(turns.start_parts(request()))
    rows = {row.name: row for row in cost.rows}
    assert rows["rounds"].is_known is False
    assert rows["rounds"].reason == "its preview raised Late"
    assert (rows["other"].chars, rows["other"].is_known) == (10, True)
    assert [r for r in caplog.records if r.name.startswith("moxi.rounds")] == []

    # A start in the same case says what it said before and logs nothing of it.
    assert started().splitlines() == [
        "rounds: you lead 1 open round.", started().splitlines()[1],
        "in the last day: not read in time"]
    assert [r for r in caplog.records if r.name.startswith("moxi.rounds")] == []


def test_an_index_read_that_fails_raises_and_turns_counts_rounds_unknown(
        rounds_of, monkeypatch, no_tender, caplog):
    rounds_of("one")
    stand_in(monkeypatch, Seats())

    def broken(*_args, **_kwargs):
        raise OSError("the index is locked")

    monkeypatch.setattr(index, "glance", broken)
    only(monkeypatch, {"rounds"}, [other_entry()])
    caplog.set_level(logging.DEBUG)

    with pytest.raises(OSError, match="the index is locked"):
        start_preview.preview(request())
    rows = {row.name: row for row in turns.start_cost(turns.start_parts(request())).rows}
    assert rows["rounds"].reason == "its preview raised OSError"
    assert (rows["other"].chars, rows["other"].is_known) == (10, True)
    assert [r for r in caplog.records if r.name.startswith("moxi.rounds")] == []

    # A start in the same case gives nothing and logs why.
    assert started() is None
    [record] = [r for r in caplog.records if r.name.startswith("moxi.rounds")]
    assert record.getMessage() == "the rounds could not be listed: the index is locked"


@pytest.mark.parametrize("queue_late", [True, False])
def test_the_index_fence_refusal_survives_a_late_or_failed_queue(
        monkeypatch, listed, no_tender, held, queue_late):
    refused = UnfencedTest("the index was not fenced")
    indexed = threading.Event()
    held_queue = held(queue_read.Read(queue_read.READ))

    class Reading(start_lines._Reading):
        def _index_reads(self, key):
            raise refused

        def _index(self, key):
            super()._index(key)
            indexed.set()

    def failed_queue(_since):
        raise OSError("could not read the queue")

    def queue(since):
        assert indexed.wait(5)
        read = held_queue if queue_late else failed_queue
        return read(since)

    monkeypatch.setattr(start_lines, "_Reading", Reading)
    monkeypatch.setattr(start_lines, "_bound_s", lambda: HELD_BOUND_S)
    monkeypatch.setattr(queue_read, "read", queue)

    with pytest.raises(UnfencedTest) as caught:
        start_preview.preview(request())

    assert caught.value is refused


def test_a_slow_bound_read_cannot_accept_work_completed_after_the_deadline(
        monkeypatch, listed, no_tender):
    now = 100.0
    finished = threading.Event()

    class Reading(start_lines._Reading):
        def run(self):
            super().run()
            finished.set()

    def queue(_since):
        nonlocal now
        now += HELD_BOUND_S * 2
        return queue_read.Read(queue_read.READ)

    def bound():
        assert finished.wait(5)
        return HELD_BOUND_S

    clock = SimpleNamespace(monotonic=lambda: now)
    monkeypatch.setattr(start_lines, "time", clock)
    monkeypatch.setattr(start_preview, "time", clock)
    monkeypatch.setattr(start_lines, "_Reading", Reading)
    monkeypatch.setattr(start_lines, "_bound_s", bound)
    monkeypatch.setattr(queue_read, "read", queue)

    with pytest.raises(start_lines.Late):
        start_preview.preview(request())


# -- the skill ----------------------------------------------------------------------------------


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_the_skill_placed_for_the_agents_tool_gives_its_line(monkeypatch, harness):
    place_skill(skills_dir_of(harness))

    [part] = start_preview.preview(request(env={}, harness=harness))

    assert (part.kind, part.text, part.note, part.if_off) == (
        "skill", own_line(), "a skill's name and line", "")
    assert own_line().startswith(f"- {start_preview.SKILL}: The judgment a round")
    assert "\n" not in part.text


def test_a_skill_not_placed_gives_no_part(monkeypatch):
    place_skill(skills_dir_of("codex"))

    assert start_preview.preview(request(env={}, harness="claude")) is None
    assert start_preview.preview(request(env={}, harness="grok")) is None


@pytest.mark.parametrize(("fields", "line"), [
    ("name: moxi-rounds\ndescription: >-\n  Words of the\n  person's own.\n",
     "- moxi-rounds: Words of the person's own."),
    ("name: custom # the name\ndescription: Plain description # metadata comment\n",
     "- custom: Plain description"),
    ('name: "custom"\ndescription: "A \\"quoted\\" line."\n',
     '- custom: A "quoted" line.'),
    ("name: custom\ndescription: |-\n  First line.\n  Second line.\n",
     "- custom: First line.\nSecond line."),
])
def test_the_placed_files_words_count_not_the_packages(fields, line):
    place_skill(skills_dir_of("claude"), f"---\n{fields}---\n\n# Rounds\n")

    [part] = start_preview.preview(request(env={}))

    assert part.text == line


def test_a_skills_dir_of_the_persons_own_setting_is_read(monkeypatch, tmp_path, fenced):
    own_dir = tmp_path / "my-tool-skills"
    core = own_path(paths.core().config_file(), tmp_path, fenced)
    core.parent.mkdir(parents=True, exist_ok=True)
    core.write_text('harnesses = [\n  { name = "claude", skills = "", agents = "" },\n'
                    f'  {{ name = "mytool", skills = {str(own_dir)!r}, agents = "" }},\n]\n'
                    .replace("'", '"'), encoding="utf-8")
    assert skills_dir_of("mytool") == own_dir
    place_skill(own_dir)

    [part] = start_preview.preview(request(env={}, harness="mytool"))

    assert part.text == own_line()


@pytest.mark.parametrize("switch", [None,
                                    ("OPENCODE_DISABLE_CLAUDE_CODE", "1"),
                                    ("OPENCODE_DISABLE_CLAUDE_CODE_SKILLS", "true"),
                                    ("OPENCODE_DISABLE_EXTERNAL_SKILLS", "1"),
                                    ("OPENCODE_DISABLE_EXTERNAL_SKILLS", "0")])
def test_opencode_reads_claude_codes_skills_dir_in_the_home_unless_switched_off(
        monkeypatch, switch):
    place_skill(paths.home() / ".claude" / "skills")
    env = {} if switch is None else dict([switch])

    found = start_preview.preview(request(env=env, harness="opencode"))

    if switch is None or switch[1] == "0":
        assert [p.text for p in parts(found, "skill")] == [own_line()]
    else:
        assert found is None


@pytest.mark.parametrize(("kept", "given"), [
    (None, True), ([], True), (["moxi-rounds"], True), (["other", "moxi-rounds"], True),
    (["other"], False)])
def test_the_launchs_kept_skills_decide(monkeypatch, kept, given):
    place_skill(skills_dir_of("claude"))
    settings = {} if kept is None else {"skills": kept}

    found = start_preview.preview(request(env={}, **settings))

    assert bool(parts(found, "skill")) is given


@pytest.mark.parametrize("text", [
    "# Rounds\n", "---\nname: moxi-rounds\n---\n", "---\ndescription: a line\n---\n",
    "---\nname: moxi-rounds\ndescription: a line\n"])
def test_a_placed_file_with_no_name_or_description_raises(monkeypatch, text):
    place_skill(skills_dir_of("claude"), text)

    with pytest.raises(ValueError):
        start_preview.preview(request(env={}))


@pytest.mark.parametrize("fields", [
    "name: rounds\ndescription: [a, list]\n",
    "name: rounds\ndescription: null\n",
    'name: rounds\ndescription: "unclosed\n',
    'name: rounds\ndescription: "  "\n',
    "name: 42\ndescription: a line\n",
    "[rounds, a line]\n",
])
def test_invalid_or_non_text_skill_metadata_raises(fields):
    place_skill(skills_dir_of("claude"), f"---\n{fields}---\n")

    with pytest.raises(ValueError):
        start_preview.preview(request(env={}))


def test_a_placed_file_that_cant_be_read_raises(monkeypatch):
    file = place_skill(skills_dir_of("claude"))
    file.write_bytes(b"---\nname: moxi-rounds\ndescription: \xff\n---\n")

    with pytest.raises(UnicodeError):
        start_preview.preview(request(env={}))
    file.unlink()
    file.mkdir()
    with pytest.raises(OSError):
        start_preview.preview(request(env={}))


def test_an_agent_that_leads_nothing_has_the_skill_alone(rounds_of, monkeypatch,
                                                         no_tender, turns_config):
    rounds_of("one", lead="someone-else")
    stand_in(monkeypatch, Seats())
    place_skill(skills_dir_of("claude"))

    for env in ({}, ENV):
        assert [p.kind for p in start_preview.preview(request(env=env))] == ["skill"]
    turns_config('[start]\norder = ["launcher"]\n')
    assert [p.kind for p in start_preview.preview(request())] == ["skill"]


# -- through turns ------------------------------------------------------------------------------


def test_the_entry_is_installed():
    [entry] = [one for one in modules.extensions("moxi.turns.start_previews")
               if one.name == "rounds"]

    assert entry.target == "moxi_rounds.start_preview:preview"


def rounds_rows(cost):
    return {row.kind: row for row in cost.rows if row.name == "rounds"}


def test_turns_counts_the_lines_and_the_skill(rounds_of, monkeypatch, no_tender):
    rounds_of("one", "two")
    stand_in(monkeypatch, Seats())
    place_skill(skills_dir_of("claude"))
    only(monkeypatch, {"rounds"})
    text = text_of(start_preview.preview(request()))

    got = turns.start_parts(request())
    rows = rounds_rows(turns.start_cost(got))
    off = rounds_rows(turns.start_cost(got, off=("rounds",)))

    assert rows["text"].chars == len(text) and rows["text"].is_known
    assert (rows["text"].note, rows["text"].if_off) == (
        "the rounds it leads", "it won't be told where its rounds stand")
    assert rows["skill"].chars == len(own_line())
    assert rows["skill"].note == "a skill's name and line"
    assert (off["text"].chars, off["text"].is_off) == (0, True)
    assert off["skill"].chars == len(own_line())


def test_off_the_start_list_turns_names_rounds_unlisted_and_counts_the_skill(
        rounds_of, monkeypatch, no_tender, turns_config):
    rounds_of("one", "two")
    stand_in(monkeypatch, Seats())
    place_skill(skills_dir_of("claude"))
    turns_config('[start]\norder = ["launcher"]\n')
    only(monkeypatch, {"rounds"})

    cost = turns.start_cost(turns.start_parts(request()))

    assert set(rounds_rows(cost)) == {"skill"}
    assert "rounds" in cost.unlisted


@pytest.mark.parametrize("found", [
    SimpleNamespace(ok=False, api=None, reason="moxi-turns is not installed"),
    SimpleNamespace(ok=False, api=None, reason="it offers 2 to 15")])
def test_with_no_turns_or_an_older_one_the_preview_gives_none(rounds_of, monkeypatch,
                                                              no_tender, found):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    place_skill(skills_dir_of("claude"))
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: found
                        if name == "turns" else real(name, interface=interface))

    assert start_preview.preview(request()) is None


def test_the_preview_loads_the_standard_library_alone_when_imported():
    code = ("import sys; before = set(sys.modules); import moxi_rounds.start_preview; "
            "print('\\n'.join(sorted(set(sys.modules) - before)))")
    loaded = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                            text=True, check=True).stdout.split()
    outside = [name for name in loaded
               if name.partition(".")[0] not in sys.stdlib_module_names
               and name not in ("moxi_rounds", "moxi_rounds.start_preview")]

    assert outside == []
