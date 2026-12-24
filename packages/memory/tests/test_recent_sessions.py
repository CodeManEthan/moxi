"""The `Recent sessions` section memory's provider gives the connector's `startup`: both
halves, one, none; the project by key, by its only agent, and none for two; at most four
lines; last, and the first cut; off with no store, another version's store, redaction off
and no rows; and a slow store that never holds `startup`."""

import asyncio
import datetime as dt
import os
import time

import pytest
from moxi import modules

from moxi_memory import links, state, table
from moxi_memory.connector import recent
from moxi_memory.connector.redaction import Gate

HOST = modules.load("connector", interface=6)
if not HOST.ok:
    pytest.skip("the connector offers no keyed sections here", allow_module_level=True)
API = HOST.api
HIDDEN = "zebrafishsecret"


class Secrets:
    """A chat redaction that hides `HIDDEN`, and answers unscanned for `unscannable`."""

    def chat_redact(self, text, *, between=None):
        if "unscannable" in text:
            return "[REDACTED:unscanned]"
        out = text.replace(HIDDEN, "[REDACTED:fake]")
        return out if between is None else between(out).replace(HIDDEN, "[REDACTED:fake]")


class NoSecrets:
    def chat_redact(self, text, *, between=None):
        raise RuntimeError("no sets")


@pytest.fixture
def conn():
    c = state.connect()
    yield c
    c.close()


def listed(conn, sid, *, identity=None, label="alpha", harness="claude", newest=10.0):
    table.write_start(conn, harness, sid, label, now=1.0)
    if identity is not None:
        table.write_identity(conn, harness, sid, identity, now=1.0)
    table.write_read(conn, harness, sid, newest=newest, settled=True, now=2.0)


def read(identifier="planner", *, label="alpha", secrets=None, env=None, projects=None):
    section = recent.Recent(API.Reading, lambda: dict(os.environ) if env is None else env,
                            Gate(load=lambda: secrets or Secrets()),
                            projects=projects or (lambda _identifier: label))
    return section(identifier)


def ids(reading):
    return [line.split(": ", 1)[1].split(",", 1)[0] for line in reading.lines]


# -- the halves -------------------------------------------------------------------------

def test_both_halves_share_four_lines_two_and_two(conn):
    for i in range(3):
        listed(conn, f"own{i}", identity="planner", newest=100.0 + i)
        listed(conn, f"other{i}", identity="builder", newest=50.0 + i)
    reading = read()
    assert reading.state == "ok"
    assert ids(reading) == ["own2", "own1", "other2", "other1"]
    assert reading.lines[0].startswith("yours: own2, ")
    assert reading.lines[2].startswith("alpha: other2, ") and reading.lines[2].endswith(
        ", builder")


def test_a_half_with_fewer_gives_its_place_to_the_other(conn):
    for i in range(5):
        listed(conn, f"own{i}", identity="planner", newest=100.0 + i)
    listed(conn, "other", newest=50.0)
    assert ids(read()) == ["own4", "own3", "own2", "other"]
    assert read().lines[-1].endswith(", claude")       # no identity: the harness


def test_with_no_project_the_own_half_fills_the_four_lines(conn):
    for i in range(6):
        listed(conn, f"own{i}", identity="planner", label="beta", newest=100.0 + i)
    reading = read(label=None)
    assert ids(reading) == ["own5", "own4", "own3", "own2"]


def test_a_chat_with_no_own_sessions_gets_its_projects(conn):
    for i in range(6):
        listed(conn, f"other{i}", identity="builder", newest=50.0 + i)
    reading = read()
    assert ids(reading) == ["other5", "other4", "other3", "other2"]


def test_the_project_half_leaves_out_the_chats_own_sessions(conn):
    listed(conn, "own", identity="planner", newest=100.0)
    listed(conn, "other", identity="builder", newest=50.0)
    assert ids(read()) == ["own", "other"]


def test_no_rows_is_off_and_shows_nothing(conn):
    listed(conn, "other", identity="builder", label="beta")
    reading = read()
    assert reading.state == "off" and reading.why == recent.WHY_NO_ROWS
    assert reading.lines == ()


def test_scratch_and_unsettled_sessions_are_never_listed(conn):
    listed(conn, "kept", identity="planner")
    table.write_start(conn, "claude", "fresh", "alpha", now=1.0)
    table.write_identity(conn, "claude", "fresh", "planner", now=1.0)
    table.write_start(conn, "claude", "scratch", "alpha", now=1.0)
    table.write_identity(conn, "claude", "scratch", "planner", now=1.0)
    table.write_read(conn, "claude", "scratch", newest=99.0, kind="scratch", settled=True)
    assert ids(read()) == ["kept"]


# -- the project ------------------------------------------------------------------------

class Projects:
    """projects' interface 1 over a few made-up projects."""

    class NotFound(Exception):
        pass

    def __init__(self, *projects):
        self.projects = projects

    def get(self, key):
        for p in self.projects:
            if p.key.casefold() == key.casefold():
                return p
        raise self.NotFound(key)

    def list_projects(self):
        return list(self.projects)


class Project:
    def __init__(self, key, root, agents=()):
        self.key, self.root, self.agents = key, root, tuple(agents)


@pytest.fixture
def projects_link(monkeypatch):
    def use(*projects):
        monkeypatch.setattr(links, "projects",
                            lambda: links.Link(links.READY, Projects(*projects)))
    return use


def test_the_project_of_the_identifiers_key(projects_link, tmp_path):
    projects_link(Project("planner", str(tmp_path / "alpha"), ["builder"]),
                  Project("beta", str(tmp_path / "beta"), ["planner"]))
    assert recent.project_label("planner") == "alpha"


def test_the_only_project_that_names_the_identifier(projects_link, tmp_path):
    projects_link(Project("alpha", str(tmp_path / "alpha-root"), ["planner"]),
                  Project("beta", str(tmp_path / "beta"), ["builder"]))
    assert recent.project_label("planner") == "alpha-root"


def test_two_projects_that_name_the_identifier_give_no_project(projects_link, tmp_path):
    projects_link(Project("alpha", str(tmp_path / "alpha"), ["planner"]),
                  Project("beta", str(tmp_path / "beta"), ["planner"]))
    assert recent.project_label("planner") is None


def test_without_projects_there_is_no_project_half(monkeypatch, conn):
    monkeypatch.setattr(links, "projects", lambda: links.Link(links.NONE, reason="absent"))
    assert recent.project_label("planner") is None
    listed(conn, "own", identity="planner")
    listed(conn, "other", identity="builder")
    reading = recent.Recent(API.Reading, lambda: dict(os.environ),
                            Gate(load=Secrets))("planner")
    assert ids(reading) == ["own"]


# -- redaction and off ------------------------------------------------------------------

def test_every_line_is_redacted_the_project_and_agent_names_included(conn):
    listed(conn, "own", identity="planner", label=f"a{HIDDEN}")
    listed(conn, "other", identity=f"b{HIDDEN}", label=f"a{HIDDEN}")
    reading = read(label=f"a{HIDDEN}")
    assert reading.state == "ok" and len(reading.lines) == 2
    assert not any(HIDDEN in line for line in reading.lines)


def test_a_line_that_comes_back_unscanned_is_dropped_and_counted(conn):
    listed(conn, "own", identity="planner", label="unscannable")
    listed(conn, "other", identity="builder", label="unscannable")
    reading = read(label="unscannable")
    assert ids(reading) == ["own"] and reading.unscanned == 1


def test_redaction_off_is_off_with_no_lines(conn):
    listed(conn, "own", identity="planner")
    reading = read(secrets=NoSecrets())
    assert reading.state == "off" and reading.why == recent.WHY_REDACTION
    assert reading.lines == ()


def test_no_store_is_off_and_none_is_made():
    reading = read()
    assert reading.state == "off" and reading.why == recent.WHY_NO_STORE
    assert not state.path().exists()


def test_a_store_another_version_wrote_is_off(conn):
    listed(conn, "own", identity="planner")
    conn.execute(f"PRAGMA user_version = {len(state.SCHEMA) + 1}")
    reading = read()
    assert reading.state == "off" and reading.why == recent.WHY_OTHER_VERSION


def test_before_the_provider_starts_the_section_is_off():
    section = recent.Recent(API.Reading, lambda: None, Gate(load=Secrets))
    assert section("planner").why == recent.WHY_NOT_STARTED


def test_the_why_lines_are_fixed_short_text():
    for why in (recent.WHY_LATE, recent.WHY_NOT_STARTED, recent.WHY_NO_ROWS,
                recent.WHY_NO_STORE, recent.WHY_OTHER_VERSION, recent.WHY_REDACTION):
        assert len(why) <= API.WHY_MAX_CHARS and "\n" not in why


# -- the bounds -------------------------------------------------------------------------

SLOW = ("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) "
        "SELECT count(*) FROM n")


def test_a_slow_store_is_off_well_inside_startups_wait(monkeypatch, conn):
    listed(conn, "own", identity="planner")

    def slow(c, *args, **kwargs):
        c.execute(SLOW).fetchone()

    monkeypatch.setattr(table, "agent_sessions", slow)
    started = time.monotonic()
    reading = read()
    took = time.monotonic() - started
    assert reading.state == "off" and reading.why == recent.WHY_LATE
    assert took < 1.5, took


def test_a_slow_projects_lookup_costs_its_half_only(conn):
    listed(conn, "own", identity="planner")
    listed(conn, "other", identity="builder")

    def slow(_identifier):
        time.sleep(3)
        return "alpha"

    started = time.monotonic()
    reading = read(projects=slow)
    assert time.monotonic() - started < 1.5
    assert ids(reading) == ["own"]


# -- in startup -------------------------------------------------------------------------

startup = pytest.importorskip("moxi_connector.startup")


class Ctx:
    grant_identity = None

    def log(self, **fields):
        self.fields = fields


def _full(kind):
    """A section of six lines, long enough that four of them nearly fill `startup`."""
    def reading():
        return API.Reading(lines=tuple(f"{kind} {i} " + "x" * 80 for i in range(6)))
    return API.Section(kind, f"The {kind}", reading)


def _startup(sections):
    tool = startup.Startup(lambda: sections, clock=lambda: dt.datetime(2026, 1, 1, tzinfo=dt.UTC))
    return asyncio.run(tool.call({"identifier": "planner"}, Ctx())).text


def _memory_section(**kw):
    from moxi_memory import connector

    memory, prov = connector.build(gate=Gate(load=Secrets), sections=API,
                                   recent={"projects": lambda _i: "alpha"}, **kw)
    asyncio.run(memory.start(dict(os.environ)))
    assert prov.section.kind == recent.KIND and prov.section.keyed is True
    return ("memory", prov.section)


def test_the_section_shows_in_startup_and_stands_last(conn):
    listed(conn, "own", identity="planner")
    sections = [_memory_section(), ("rounds", API.Section("questions", "Questions",
                                                            lambda: API.Reading(lines=("q",))))]
    text = _startup(startup.ordered(sections))
    assert "Recent sessions\nyours: own, " in text
    assert text.index("Questions") < text.index("Recent sessions")


def test_with_every_section_full_it_is_the_one_cut(conn):
    for i in range(4):
        listed(conn, f"own{i}", identity="planner", newest=100.0 + i)
    others = [(m, _full(kind)) for m, kind in (("comms", "mail"), ("launcher", "work"),
                                                ("rounds", "questions"), ("usage", "usage"))]
    text = _startup(startup.ordered([_memory_section(), *others]))
    assert len(text.split("Start-up context\n", 1)[1]) <= startup.TEXT_MAX_CHARS
    assert "Left out for length: Recent sessions." in text
    for kind in ("mail", "work", "questions", "usage"):
        assert f"The {kind}\n" in text


def test_an_older_host_gets_the_tools_and_no_section():
    from moxi_memory import connector

    _memory, prov = connector.build(gate=Gate(load=Secrets), sections=None)
    assert prov.section is None
    assert {t.name for t in prov.tools} == {"search_memory", "recall"}


def test_the_texts_tell_a_chat_nothing_to_do():
    for text in (recent.TITLE, recent.WHY_LATE, recent.WHY_NOT_STARTED, recent.WHY_NO_ROWS,
                 recent.WHY_NO_STORE, recent.WHY_OTHER_VERSION, recent.WHY_REDACTION):
        lowered = text.lower()
        assert "read" not in lowered.split() and "handoff" not in lowered
