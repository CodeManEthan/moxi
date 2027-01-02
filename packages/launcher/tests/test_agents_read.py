"""`GET /api/agents`: one list of agents from seat presets, project presets, the launch log
and agent projects, joined by name and written nowhere. Each has `again`, the newest launch
under its name that the reader may run again, found in SQL by the rule of
`pagehandlers.made_again` and in as many queries however many names the log holds."""

from __future__ import annotations

import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_page import get, post, write_presets

from moxi_launcher import (agents_read, api, first, page, pagehandlers, presets, slots, store,
                           waiter)


@pytest.fixture(autouse=True)
def fresh_handlers(monkeypatch):
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "links", lambda name: False)
    monkeypatch.setattr(api, "running", lambda **kwargs: ())


@pytest.fixture
def log():
    conn = store.connect()
    yield conn
    conn.close()


def launched(conn, request_id: str, at: str, identity: str | None, **more) -> None:
    args = {"request_id": request_id, "by": first.actor(), "harness": "codex",
            "target": "terminal", "cwd": "/work", "values": {}, "argv": ["codex"],
            "env": {}, "posture": "operator", "at": at, "identity": identity}
    store.insert(conn, **{**args, **more})


def _project(key: str, root, *, kind: str = "project", lead: str | None = None,
             associated: tuple[str, ...] = ()):
    return SimpleNamespace(key=key, root=str(root), kind=kind, lead=lead,
                           associated=associated)


def with_projects(monkeypatch, *rows) -> None:
    monkeypatch.setattr(slots, "links", lambda name: name == "projects")
    monkeypatch.setattr(presets, "projects_api", lambda what="this", avail=None:
                        SimpleNamespace(list_projects=lambda: list(rows)))


def agents(query: str = "") -> dict:
    status, said, _ = get("/api/agents", query)
    assert status == 200 and said["state"] == "up", said
    return said


def named(said: dict) -> dict[str, dict]:
    return {row["name"]: row for row in said["agents"]}


def test_nothing_installed_and_nothing_written_reads_an_empty_list():
    said = agents()
    assert said == {"state": "up", "detail": None, "agents": [], "total": 0, "more": 0,
                    "projects": False, "unread": None}
    assert not store.path().exists()
    assert not presets.path().exists()


def test_a_name_in_two_sources_is_one_row_that_names_both(log, monkeypatch, tmp_path):
    (tmp_path / "atlas").mkdir()
    with_projects(monkeypatch, _project("atlas", tmp_path / "atlas", lead="atlas-lead",
                                        associated=("atlas-review",)))
    write_presets('[seat.planner]\nidentity = "atlas-lead"\nproject = "atlas"\n'
                  '[project.atlas]\nproject = "atlas"\n')
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "atlas-lead", project_key="atlas")
    rows = named(agents())
    assert set(rows) == {"atlas-lead", "atlas-review"}
    lead = rows["atlas-lead"]
    assert (lead["settings"], lead["sources"], lead["seat"]) == (
        "seat", ["seat", "preset", "log"], "planner")
    assert lead["presets"] == [{"name": "atlas", "project": "atlas"}]
    assert (lead["project_key"], lead["works"], lead["folder_missing"]) == (
        "atlas", "project", False)
    assert lead["last_started"] == "2026-01-01T09:00:00.000000Z"
    assert lead["last_request"] == "r1"
    # The pattern's helper and workers past the project's own names are left out.
    assert rows["atlas-review"]["sources"] == ["preset"]


def test_case_joins_only_across_sources(log):
    write_presets('[seat.one]\nidentity = "Scout"\n[seat.two]\nidentity = "scout"\n')
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "SCOUT")
    launched(log, "r2", "2026-01-01T10:00:00.000000Z", "scout")
    rows = named(agents())
    # Two seats differing in case stay two rows; the log's `scout` joins the seat spelled
    # the same way, and its `SCOUT` the first seat it differs from only in case.
    assert set(rows) == {"Scout", "scout"}
    assert rows["Scout"]["last_request"] == "r1"
    assert rows["scout"]["last_request"] == "r2"
    assert rows["Scout"]["sources"] == rows["scout"]["sources"] == ["seat", "log"]


def test_two_log_names_differing_in_case_stay_two_rows(log):
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "Ghost")
    launched(log, "r2", "2026-01-01T10:00:00.000000Z", "ghost")
    assert [row["name"] for row in agents()["agents"]] == ["ghost", "Ghost"]


def test_a_name_only_the_log_knows_and_failed_launches(log):
    launched(log, "old", "2026-01-01T09:00:00.000000Z", "drifter", cwd="/gone/away")
    launched(log, "new", "2026-01-01T11:00:00.000000Z", "drifter", cwd="/gone/later")
    launched(log, "bad", "2026-01-01T12:00:00.000000Z", "nobody")
    store.set_state(log, "bad", "failed", reason="exited")
    launched(log, "anon", "2026-01-01T13:00:00.000000Z", None)
    rows = named(agents())
    assert set(rows) == {"drifter"}
    row = rows["drifter"]
    assert (row["settings"], row["seat"], row["presets"]) == ("log", None, [])
    assert (row["cwd"], row["works"], row["folder_missing"]) == ("/gone/later", "folder", False)
    assert (row["last_request"], row["harness"], row["running"]) == ("new", "codex", 0)


def test_an_agent_whose_work_dir_is_gone_says_so(monkeypatch, tmp_path):
    with_projects(monkeypatch, _project("scribe", tmp_path / "scribe", kind="agent"),
                  _project("atlas", tmp_path, lead="atlas-lead"))
    write_presets(f'[seat.walker]\nidentity = "walker"\ncwd = "{(tmp_path / "nope").as_posix()}"\n'
                  f'[seat.scribe]\nidentity = "scribe"\n')
    rows = named(agents())
    assert set(rows) == {"walker", "scribe"}
    assert (rows["walker"]["works"], rows["walker"]["folder_missing"]) == ("folder", True)
    scribe = rows["scribe"]
    assert (scribe["settings"], scribe["sources"]) == ("seat", ["seat", "agent"])
    assert (scribe["project_key"], scribe["works"], scribe["folder_missing"]) == (
        "scribe", "own", True)


def test_running_first_newest_start_first_then_last_started(log, monkeypatch):
    write_presets('[seat.idle]\nidentity = "idle"\n')
    for number, name in enumerate(("a", "b", "c", "d")):
        launched(log, f"r-{name}", f"2026-01-01T1{number}:00:00.000000Z", name)
    live = [api.Running(request_id=f"r-{name}", harness="claude", session_id=f"s-{name}",
                        target="terminal", slot=None, project_key=None, cwd="/work",
                        name=name, identity=name, created_at=f"2026-01-01T1{number}:00:00.000000Z",
                        live=True)
            for number, name in ((0, "a"), (1, "b"))]
    monkeypatch.setattr(api, "running", lambda **kwargs: tuple(live))
    said = agents()
    assert [row["name"] for row in said["agents"]] == ["b", "a", "d", "c", "idle"]
    b = said["agents"][0]
    assert (b["running"], b["open"], b["session"], b["harness"]) == (1, "r-b", "claude/s-b",
                                                                    "claude")


def test_log_only_names_stop_at_the_limit_and_count_the_rest(log):
    write_presets('[seat.kept]\nidentity = "kept"\n')
    for number in range(5):
        launched(log, f"r{number}", f"2026-01-01T1{number}:00:00.000000Z", f"w-{number}")
    said = agents("limit=2")
    assert [row["name"] for row in said["agents"]] == ["w-4", "w-3", "kept"]
    assert (said["total"], said["more"]) == (6, 3)


def test_without_projects_and_with_a_broken_one(monkeypatch, tmp_path):
    write_presets('[seat.walker]\nidentity = "walker"\nproject = "atlas"\n')
    row = named(agents())["walker"]
    assert (row["project_key"], row["works"], row["cwd"]) == ("atlas", "project", None)

    def broken():
        raise RuntimeError("no database")
    monkeypatch.setattr(slots, "links", lambda name: name == "projects")
    monkeypatch.setattr(presets, "projects_api", lambda what="this", avail=None:
                        SimpleNamespace(list_projects=broken))
    said = agents()
    assert said["projects"] is True and "projects can't be read" in said["unread"]
    assert set(named(said)) == {"walker"}


def test_a_presets_file_that_cant_be_read_costs_only_its_rows(log):
    write_presets("this is = not toml [")
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "survivor")
    said = agents()
    assert set(named(said)) == {"survivor"}
    assert said["unread"].startswith("the presets file can't be read")


def test_a_project_preset_that_names_no_project_starts_its_stem_lead():
    write_presets('[project.kestrel]\ncwd = "/work/kestrel"\n'
                  '[project.fixed]\nidentity = "solo"\n')
    rows = named(agents())
    assert set(rows) == {"kestrel-lead", "solo"}
    assert rows["kestrel-lead"]["presets"] == [{"name": "kestrel", "project": None}]


def test_the_log_read_is_one_pass_over_a_large_log(log):
    rows = [(f"r{n}", f"2026-01-01T00:00:{n % 60:02d}.{n:06d}Z", first.actor(), "codex",
             "terminal", "/work", f"w-{n % 900}", "{}", "[]", "{}", "operator", "started",
             f"2026-01-01T00:00:00.{n:06d}Z")
            for n in range(15_000)]
    log.executemany(
        "INSERT INTO launches (request_id, created_at, actor, harness, target, cwd, identity,"
        " values_json, argv_json, env_json, posture, state, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    log.commit()
    began = time.perf_counter()
    found = agents_read.logged(log, first.actor())
    took_s = time.perf_counter() - began
    assert len(found) == 900
    assert took_s < 2.0


def test_two_seats_with_one_identity_are_one_row_that_lists_both():
    write_presets('[seat.planner-codex]\nidentity = "planner"\nharness = "codex"\n'
                  '[seat.planner-claude]\nidentity = "planner"\nharness = "claude"\n'
                  '[seat.planner]\nharness = "claude"\ncwd = "/work/plain"\n')
    said = agents()
    assert [row["name"] for row in said["agents"]] == ["planner"]
    row = said["agents"][0]
    # Every seat under the name, in name order; its settings are the first whose identity
    # the name is, as Home's box opens it, not the seat that sets none.
    assert row["seats"] == ["planner", "planner-claude", "planner-codex"]
    assert (row["seat"], row["harness"], row["works"], row["cwd"]) == (
        "planner-claude", "claude", None, None)


def test_a_seat_with_no_identity_has_its_own_place_when_alone():
    write_presets('[seat.drafter]\ncwd = "/work/drafts"\n')
    row = named(agents())["drafter"]
    assert (row["seat"], row["seats"], row["works"], row["cwd"]) == (
        "drafter", ["drafter"], "folder", "/work/drafts")


def test_the_page_widens_its_read_no_further_than_the_route_takes():
    model = Path(__file__).resolve().parents[1] / "web" / "src" / "agents-model.ts"
    said = re.search(r"^export const AGENTS_MAX = ([\d_]+);", model.read_text(encoding="utf-8"), re.M)
    assert said is not None
    assert int(said.group(1).replace("_", "")) == page.AGENTS_MAX


def test_a_negative_limit_counts_as_none(log):
    for number in range(3):
        launched(log, f"r{number}", f"2026-01-01T1{number}:00:00.000000Z", f"w-{number}")
    said = agents("limit=-2")
    assert (said["agents"], said["total"], said["more"]) == ([], 3, 3)


#: Values of a launch that recorded where they came from, so it can be run again.
SOURCED = {"sources": {"harness": "request"}}


def again_launches(conn) -> dict[str, str]:
    """Launches under `scout`, oldest first, by what each is: one that can run again, then
    every kind that can't, each newer than it. Returns each kind's request id."""
    me = first.actor()
    kinds = {
        "good": {},
        "failed": {},
        "relaunch": {"relaunch_of": "r-good"},
        "resume": {"resume_of": "r-good"},
        "fork": {"fork_of": "s-good"},
        "scratch": {"values": {**SOURCED, "scratch": True}},
        "other-user": {"by": f"not-{me}"},
        "no-sources": {"values": {}},
        "sources-no-table": {"values": {"sources": "request"}},
    }
    for number, (kind, more) in enumerate(kinds.items()):
        launched(conn, f"r-{kind}", f"2026-01-01T1{number}:00:00.000000Z", "scout",
                 **{"values": SOURCED, **more})
    store.set_state(conn, "r-failed", "failed", reason="exited")
    return {kind: f"r-{kind}" for kind in kinds}


def test_again_is_the_newest_launch_that_can_run_again_past_every_kind_that_cant(log):
    ids = again_launches(log)
    row = named(agents())["scout"]
    # The row's newest launch is one that can't run again; `again` is the one before them.
    assert row["last_request"] == ids["sources-no-table"]
    assert row["again"] == ids["good"]
    # A newer one that can run again takes its place.
    launched(log, "r-newer", "2026-01-02T09:00:00.000000Z", "scout", values=SOURCED)
    assert named(agents())["scout"]["again"] == "r-newer"


def test_again_is_null_when_no_launch_under_the_name_can_run_again(log):
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "drifter")
    launched(log, "r2", "2026-01-01T10:00:00.000000Z", "drifter", values=SOURCED,
             resume_of="r1")
    write_presets('[seat.idle]\nidentity = "idle"\n')
    rows = named(agents())
    assert rows["drifter"]["last_request"] == "r2"
    assert rows["drifter"]["again"] is None
    assert rows["idle"]["again"] is None


def test_again_agrees_with_made_again_on_every_launch(log):
    again_launches(log)
    launched(log, "r-odd", "2026-01-03T09:00:00.000000Z", "scout",
             values={**SOURCED, "scratch": 1})
    me = first.actor()
    rows = store.log(log, limit=100)
    assert len(rows) == 10
    by_rule = {row.request_id for row in rows if pagehandlers.made_again(row, me)}
    by_sql = {request_id for (request_id,) in log.execute(
        f"SELECT request_id FROM launches WHERE state != 'failed' AND {agents_read.AGAIN}",
        (me,))}
    assert by_sql == by_rule == {"r-good", "r-odd"}
    # And the read gives the newest of them.
    newest = max((row for row in rows if row.request_id in by_rule), key=lambda row: row.created_at)
    assert agents_read.logged(log, me)[0].again == newest.request_id == "r-odd"


def test_again_is_the_newest_over_every_spelling_a_row_joins(log):
    write_presets('[seat.one]\nidentity = "Scout"\n')
    launched(log, "r-lower", "2026-01-01T09:00:00.000000Z", "scout", values=SOURCED)
    launched(log, "r-upper", "2026-01-01T10:00:00.000000Z", "SCOUT", values=SOURCED)
    launched(log, "r-own", "2026-01-01T08:00:00.000000Z", "Scout", values=SOURCED)
    launched(log, "r-late", "2026-01-01T11:00:00.000000Z", "Scout", values=SOURCED, resume_of="r-own")
    rows = named(agents())
    assert set(rows) == {"Scout"}
    assert (rows["Scout"]["last_request"], rows["Scout"]["again"]) == ("r-late", "r-upper")


@pytest.mark.parametrize("names", [3, 300])
def test_the_log_is_read_in_as_many_queries_however_many_names_it_holds(log, names):
    for number in range(names):
        launched(log, f"r{number}", f"2026-01-01T10:00:00.{number:06d}Z", f"w-{number}",
                 values=SOURCED)
    log.commit()
    seen: list[str] = []
    with store.reading(timeout=1.0) as conn:
        conn.set_trace_callback(seen.append)
        found = agents_read.logged(conn, first.actor())
        conn.set_trace_callback(None)
    assert len(found) == names and all(one.again == one.request_id for one in found)
    assert len([text for text in seen if text.lstrip().upper().startswith("SELECT")]) == 1, seen


# -- what the run queue uses isn't listed ------------------------------------------------------

#: A project preset no lane names, a project preset a lane names, and the lane.
QUEUE_FILE = ('[project.mine]\ncwd = "/work/mine"\n'
              '[project.codex-queue]\ncwd = "/work/queue"\n'
              '[rotation.codex]\nharness = "codex"\npreset = "project.codex-queue"\n')


def through(preset: str, *, queued: bool | None = None, by: str | None = None,
            **more) -> dict:
    """A launch's columns and values as it went through the preset `kind.name`, the
    queue's mark as given (none: a row from before the mark)."""
    kind, _, name = preset.partition(".")
    values = dict(more.pop("values", SOURCED))
    if queued is not None:
        values[waiter.QUEUED] = queued
    return {"preset_kind": kind, "preset_name": name, "values": values,
            **({"by": by} if by is not None else {}), **more}


def listed_of() -> dict[str, bool]:
    status, said, _ = get("/api/presets")
    assert status == 200, said
    return {f"{p['kind']}.{p['name']}": p["listed"] for p in said["presets"]}


def test_a_setup_no_lane_names_is_listed_with_its_names_and_those_launched_through_it(log):
    write_presets(QUEUE_FILE)
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "mine-helper",
             **through("project.mine", queued=False))
    launched(log, "r2", "2026-01-01T10:00:00.000000Z", "mine-worker-1",
             **through("project.mine", queued=False, by="some-agent"))
    rows = named(agents())
    assert {"mine-lead", "mine-helper", "mine-worker-1"} <= set(rows)
    assert rows["mine-lead"]["presets"] == [{"name": "mine", "project": None}]
    assert listed_of()["project.mine"] is True


def test_a_setup_a_lane_names_and_the_names_the_queue_starts_are_not_listed(log):
    write_presets(QUEUE_FILE)
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "codex-queue-lead",
             **through("project.codex-queue", queued=True))
    launched(log, "r2", "2026-01-01T10:00:00.000000Z", "codex-queue-helper",
             **through("project.codex-queue", queued=True))
    rows = named(agents())
    assert not {name for name in rows if name.startswith("codex-queue")}
    # Every setup is still sent, saying whether it is listed.
    assert listed_of() == {"project.codex-queue": False, "project.mine": True}


def test_a_lane_counts_while_its_table_is_in_the_file_in_rotation_or_not(log):
    write_presets(QUEUE_FILE.replace('preset = "project.codex-queue"\n',
                                     'preset = "project.codex-queue"\nin_rotation = false\n'))
    assert "codex-queue-lead" not in named(agents())
    assert listed_of()["project.codex-queue"] is False


def test_listed_true_keeps_a_lanes_setup_and_the_names_the_queue_starts(log):
    write_presets(QUEUE_FILE.replace('cwd = "/work/queue"\n',
                                     'cwd = "/work/queue"\nlisted = true\n'))
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "codex-queue-helper",
             **through("project.codex-queue", queued=True))
    rows = named(agents())
    assert {"codex-queue-lead", "codex-queue-helper"} <= set(rows)
    assert rows["codex-queue-lead"]["presets"] == [{"name": "codex-queue", "project": None}]
    # Its row keeps no Run again on a launch of the queue's.
    assert rows["codex-queue-helper"]["again"] is None
    assert listed_of()["project.codex-queue"] is True


@pytest.mark.parametrize("lane", [True, False], ids=["lane", "no-lane"])
def test_listed_false_leaves_a_setup_out_with_a_lane_or_none(log, lane):
    text = QUEUE_FILE.replace('cwd = "/work/mine"\n', 'cwd = "/work/mine"\nlisted = false\n')
    if lane:
        text += '[rotation.mine]\nharness = "codex"\npreset = "project.mine"\n'
    write_presets(text)
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "mine-helper",
             **through("project.mine", queued=True))
    rows = named(agents())
    assert "mine-lead" not in rows and "mine-helper" not in rows
    assert listed_of()["project.mine"] is False


def test_a_listed_seat_keeps_a_name_of_a_setup_that_isnt_listed_without_its_line(log):
    write_presets(QUEUE_FILE + '[seat.keeper]\nidentity = "codex-queue-lead"\n')
    rows = named(agents())
    row = rows["codex-queue-lead"]
    assert (row["settings"], row["seat"], row["presets"]) == ("seat", "keeper", [])


def test_a_name_the_person_launched_through_a_setup_that_isnt_listed_stays(log):
    write_presets(QUEUE_FILE)
    launched(log, "r-queue", "2026-01-01T09:00:00.000000Z", "codex-queue-helper",
             **through("project.codex-queue", queued=True))
    launched(log, "r-hand", "2026-01-01T08:00:00.000000Z", "codex-queue-lead",
             **through("project.codex-queue", queued=False))
    rows = named(agents())
    assert "codex-queue-helper" not in rows
    row = rows["codex-queue-lead"]
    assert (row["sources"], row["presets"], row["again"]) == (["log"], [], "r-hand")


def test_a_job_the_person_queued_is_not_their_own_launch_and_the_same_setup_by_hand_is(log):
    write_presets(QUEUE_FILE)
    me = first.actor()
    # The queue's launch carries the name of the person who queued the job.
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "codex-queue-lead",
             **through("project.codex-queue", queued=True, by=me))
    assert "codex-queue-lead" not in named(agents())
    launched(log, "r2", "2026-01-01T10:00:00.000000Z", "codex-queue-lead",
             **through("project.codex-queue", queued=False, by=me))
    row = named(agents())["codex-queue-lead"]
    assert (row["last_request"], row["again"]) == ("r2", "r2")


def test_an_agents_launch_through_a_setup_that_isnt_listed_gives_no_name(log):
    write_presets(QUEUE_FILE)
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "codex-queue-lead",
             **through("project.codex-queue", queued=False, by="some-agent"))
    assert "codex-queue-lead" not in named(agents())


def test_a_setup_that_isnt_listed_and_was_never_launched_gives_no_name(log):
    write_presets(QUEUE_FILE)
    rows = named(agents())
    assert set(rows) == {"mine-lead"}


def test_a_setup_no_lane_names_and_never_launched_gives_its_first_name_and_associated(
        log, monkeypatch, tmp_path):
    (tmp_path / "atlas").mkdir()
    with_projects(monkeypatch, _project("atlas", tmp_path / "atlas",
                                        associated=("atlas-review",)))
    write_presets('[project.atlas]\nproject = "atlas"\n'
                  '[project.atlas-queue]\nproject = "atlas"\nidentity = "atlas-runner"\n'
                  '[rotation.atlas]\nharness = "codex"\npreset = "project.atlas-queue"\n')
    rows = named(agents())
    assert {"atlas-lead", "atlas-review"} <= set(rows) and "atlas-runner" not in rows


def test_a_setup_only_a_queued_job_names_is_listed_and_the_queues_names_stay_out(log):
    write_presets('[project.mine]\ncwd = "/work/mine"\n')
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "mine-helper",
             **through("project.mine", queued=True))
    rows = named(agents())
    assert "mine-lead" in rows and "mine-helper" not in rows
    assert listed_of()["project.mine"] is True


@pytest.mark.parametrize("how", ["resume_of", "relaunch_of", "fork_of"])
def test_a_resume_relaunch_or_fork_of_the_queues_agent_by_the_person_stays_out(log, how):
    write_presets('[project.mine]\ncwd = "/work/mine"\n')
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "mine-helper",
             **through("project.mine", queued=True))
    launched(log, "r2", "2026-01-01T10:00:00.000000Z", "mine-helper",
             **through("project.mine", queued=True, **{how: "r1"}))
    assert "mine-helper" not in named(agents())


def test_a_lane_taken_away_lists_its_setup_again_and_the_queues_names_stay_out(log):
    write_presets(QUEUE_FILE)
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "codex-queue-helper",
             **through("project.codex-queue", queued=True))
    assert "codex-queue-lead" not in named(agents())
    write_presets(QUEUE_FILE.split("[rotation.codex]")[0])
    rows = named(agents())
    assert "codex-queue-lead" in rows and "codex-queue-helper" not in rows
    assert listed_of()["project.codex-queue"] is True


def test_a_lane_and_its_setup_both_taken_away_leave_the_queues_names_out(log):
    write_presets(QUEUE_FILE)
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "codex-queue-helper",
             **through("project.codex-queue", queued=True))
    launched(log, "r2", "2026-01-01T10:00:00.000000Z", "gone-helper",
             **through("project.gone", queued=False))
    write_presets('[project.mine]\ncwd = "/work/mine"\n')
    rows = named(agents())
    assert "codex-queue-helper" not in rows and "codex-queue-lead" not in rows
    # A launch of the person's through a setup the file no longer has still counts.
    assert "gone-helper" in rows
    assert "project.codex-queue" not in listed_of()


def test_a_lane_that_names_a_seat_leaves_it_out_and_listed_true_keeps_it(log):
    text = ('[seat.runner]\nidentity = "runner"\n'
            '[rotation.claude]\nharness = "claude"\npreset = "seat.runner"\n')
    write_presets(text)
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "runner",
             **through("seat.runner", queued=True))
    assert "runner" not in named(agents())
    assert listed_of()["seat.runner"] is False
    write_presets(text.replace('identity = "runner"\n', 'identity = "runner"\nlisted = true\n'))
    row = named(agents())["runner"]
    assert (row["seat"], row["sources"], row["again"]) == ("runner", ["seat", "log"], None)
    assert listed_of()["seat.runner"] is True


def test_a_presets_file_that_cant_be_read_leaves_the_queues_names_out(log):
    write_presets("[project.mine\n")
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "mine-helper",
             **through("project.mine", queued=True))
    launched(log, "r2", "2026-01-01T10:00:00.000000Z", "mine-lead",
             **through("project.mine", queued=False))
    said = agents()
    assert said["unread"].startswith("the presets file can't be read")
    assert set(named(said)) == {"mine-lead"}


def test_a_row_from_before_the_mark_is_read_by_its_wall_clock_bound(log):
    write_presets('[project.mine]\ncwd = "/work/mine"\n')
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "mine-helper",
             **through("project.mine", values={**SOURCED, waiter.BOUND: 3600}))
    launched(log, "r2", "2026-01-01T10:00:00.000000Z", "mine-worker-1",
             **through("project.mine"))
    rows = named(agents())
    assert "mine-helper" not in rows
    assert rows["mine-worker-1"]["again"] == "r2"


def test_again_is_never_a_launch_of_the_queues(log):
    write_presets('[seat.keeper]\nidentity = "scout"\n')
    launched(log, "r-hand", "2026-01-01T09:00:00.000000Z", "scout",
             **through("seat.keeper", queued=False))
    launched(log, "r-queue", "2026-01-01T10:00:00.000000Z", "scout",
             **through("seat.keeper", queued=True))
    row = named(agents())["scout"]
    assert row["again"] == "r-hand"


def test_listed_is_no_launch_setting_and_a_value_not_true_or_false_is_an_error(
        log, tmp_path):
    mine = (tmp_path / "mine").as_posix()
    write_presets(f'[project.mine]\ncwd = "{mine}"\nlisted = "yes"\n'
                  '[rotation.mine]\nharness = "codex"\npreset = "project.mine"\n'
                  '[defaults]\nlisted = true\n')
    problems = presets.check()
    assert [(p.where, p.key, p.level) for p in problems if p.key == presets.LISTED] == [
        ("defaults", presets.LISTED, presets.ERROR),
        ("project.mine", presets.LISTED, presets.ERROR)]
    # A value that is not true or false reads as unset: the lane leaves the setup out.
    assert listed_of()["project.mine"] is False
    write_presets(f'[project.mine]\ncwd = "{mine}"\nlisted = true\n')
    resolved = presets.resolve(api.LaunchRequest(project_preset="mine", cwd=str(tmp_path)),
                               available=lambda name: False)
    assert presets.LISTED not in resolved.values
    assert presets.LISTED not in resolved.sources


@pytest.mark.parametrize("names", [3, 300])
def test_the_rule_reads_the_log_in_as_many_queries_however_many_names_it_holds(log, names):
    write_presets(QUEUE_FILE)
    for number in range(names):
        launched(log, f"r{number}", f"2026-01-01T10:00:00.{number:06d}Z", f"w-{number}",
                 **through("project.codex-queue" if number % 2 else "project.mine",
                           queued=bool(number % 3)))
    log.commit()
    found_presets = presets.read()
    seen: list[str] = []
    with store.reading(timeout=1.0) as conn:
        conn.set_trace_callback(seen.append)
        found = agents_read.logged(conn, first.actor(), found_presets)
        conn.set_trace_callback(None)
    # The queue's launches (number % 3) give no name, through either setup; the reader's
    # own count through both.
    assert {one.name for one in found} == {f"w-{n}" for n in range(names) if not n % 3}
    assert len([text for text in seen if text.lstrip().upper().startswith("SELECT")]) == 1, seen


def test_the_log_read_with_lanes_set_is_one_pass_over_a_large_log(log):
    write_presets(QUEUE_FILE)
    rows = [(f"r{n}", f"2026-01-01T00:00:{n % 60:02d}.{n:06d}Z", first.actor(), "codex",
             "terminal", "/work", f"w-{n % 900}", "project",
             "codex-queue" if n % 2 else "mine",
             '{"queued": true}' if n % 3 else '{"queued": false}', "[]", "{}", "operator",
             "started", f"2026-01-01T00:00:00.{n:06d}Z")
            for n in range(15_000)]
    log.executemany(
        "INSERT INTO launches (request_id, created_at, actor, harness, target, cwd, identity,"
        " preset_kind, preset_name, values_json, argv_json, env_json, posture, state,"
        " updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    log.commit()
    found_presets = presets.read()
    began = time.perf_counter()
    found = agents_read.logged(log, first.actor(), found_presets)
    took_s = time.perf_counter() - began
    # Only the names of the launches by hand, w-0, w-3 and on, are given.
    assert len(found) == 300
    assert took_s < 2.0


def test_a_running_queue_agent_keeps_its_line_while_all_agents_leaves_its_name_out(
        log, monkeypatch):
    write_presets(QUEUE_FILE)
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", "codex-queue-helper",
             **through("project.codex-queue", queued=True))
    live = api.Running(request_id="r1", harness="codex", session_id="s1", target="terminal",
                       slot=None, project_key=None, cwd="/work", name="codex-queue-helper",
                       identity="codex-queue-helper", created_at="2026-01-01T09:00:00.000000Z",
                       live=True)
    monkeypatch.setattr(api, "running", lambda **kwargs: (live,))
    assert "codex-queue-helper" not in named(agents())
    status, said, _ = get("/api/running")
    assert status == 200, said
    assert [row["request_id"] for row in said["sessions"]] == ["r1"]


def test_the_page_sets_and_clears_listed_and_another_edit_keeps_it(log, tmp_path):
    queue = (tmp_path / "queue").as_posix()
    write_presets(QUEUE_FILE.replace("/work/queue", queue))
    status, saved = post("/api/preset", {
        "kind": "project", "name": "codex-queue", "values": {"listed": "true"},
        "was": {"cwd": queue}})
    assert status == 200 and saved["refused"] is None, saved
    assert saved["preset"]["listed"] is True
    assert presets.read().get("project", "codex-queue").values[presets.LISTED] is True
    assert listed_of()["project.codex-queue"] is True
    status, saved = post("/api/preset", {
        "kind": "project", "name": "codex-queue", "values": {"model": "gpt-5"},
        "was": {"cwd": queue, "listed": "true"}})
    assert status == 200 and saved["refused"] is None, saved
    assert presets.read().get("project", "codex-queue").values[presets.LISTED] is True
    status, saved = post("/api/preset", {
        "kind": "project", "name": "codex-queue", "cleared": ["listed"],
        "was": {"cwd": queue, "listed": "true", "model": "gpt-5"}})
    assert status == 200 and saved["refused"] is None, saved
    assert saved["preset"]["listed"] is False
    assert presets.LISTED not in presets.read().get("project", "codex-queue").values


def test_the_page_is_refused_a_listed_that_is_not_true_or_false(log, tmp_path):
    queue = (tmp_path / "queue").as_posix()
    write_presets(QUEUE_FILE.replace("/work/queue", queue))
    status, saved = post("/api/preset", {
        "kind": "project", "name": "codex-queue", "values": {"listed": "yes"},
        "was": {"cwd": queue}})
    assert status == 200 and saved["refused"] is not None, saved
    assert [p["key"] for p in saved["problems"] if p["level"] == presets.ERROR] == ["listed"]
    assert presets.LISTED not in presets.read().get("project", "codex-queue").values
