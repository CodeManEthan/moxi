"""`GET /api/agents`: one list of agents from seat presets, project presets, the launch log
and agent projects, joined by name and written nowhere."""

from __future__ import annotations

import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_page import get, write_presets

from moxi_launcher import agents_read, api, first, page, pagehandlers, presets, slots, store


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
    found = agents_read.logged(log)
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
