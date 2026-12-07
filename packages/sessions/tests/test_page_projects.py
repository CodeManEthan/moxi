"""`/api/projects`: the sessions folded into projects by projects' read API, which the
page server loads at interface 2.

projects is stood in for at the core's loader, as `pagehandlers` reaches it, so no test
here imports projects or its kit. One test loads the projects this workspace installs,
with no store, to show the real interface 2 answers.
"""

from __future__ import annotations

import logging
import os
import time
from types import SimpleNamespace

import pytest
from moxi_dev.testing import toml_string

from moxi_sessions import catalog as catalog_module, lists, pagehandlers
from moxi_sessions.testing import ClaudeTranscript, CodexRollout, OpenCodeDb

from conftest import write_config
from test_page import LB, ROUTES, read, refused
from test_page_list import (DAY, HOUR, changed_at, claude, fresh_catalog,  # noqa: F401
                            roots, sid, tid)

ROUTE = "/api/projects"


class Projects:
    """projects' read API as the loader hands it over: `for_paths` answers from `keys`,
    a folder to the key of the project holding it, and records each call."""

    def __init__(self, keys: dict[str, str] | None = None, *, offers=(1, 2),
                 raises: Exception | None = None):
        self.keys = keys or {}
        self.offers = set(offers)
        self.raises = raises
        self.calls: list[list[str]] = []
        self.asked: list[int | None] = []

    def for_paths(self, paths):
        paths = list(paths)
        self.calls.append(paths)
        if self.raises is not None:
            raise self.raises
        return {path: self.keys.get(path) for path in paths}

    def load(self, name, *, interface=None):
        self.asked.append(interface)
        if interface is not None and interface not in self.offers:
            return SimpleNamespace(ok=False, api=None, state="broken",
                                   reason=f"projects offers {sorted(self.offers)}")
        return SimpleNamespace(ok=True, api=self, state="present", reason="")


@pytest.fixture
def stand_in(monkeypatch):
    def put(projects: Projects | None) -> Projects | None:
        real = pagehandlers.modules.load

        def load(name, **kwargs):
            if name != "projects":
                return real(name, **kwargs)
            if projects is None:
                return SimpleNamespace(ok=False, api=None, state="absent",
                                       reason="not installed")
            return projects.load(name, **kwargs)

        monkeypatch.setattr(pagehandlers.modules, "load", load)
        return projects
    return put


def _leaves(shape: dict, at: str, marked: str | None = None):
    mark = shape.get("mark") or marked
    if shape["type"] == "string":
        yield at, mark
    elif shape["type"] == "list":
        yield from _leaves(shape["items"], at + "[]", mark)
    elif shape["type"] == "table":
        for key, sub in shape["items"].items():
            yield from _leaves(sub, f"{at}.{key}", mark)


# -- the table ------------------------------------------------------------------------------

def test_the_route_is_a_read_with_no_query_and_none_of_it_the_gateways():
    route = {r["path"]: r for r in LB.export(ROUTES)["routes"]}[ROUTE]
    assert route["kind"] == "read" and not route["query"]
    assert not (route["gateway"] or route["stream"] or route["confirmed"])
    leaves = {}
    for key, shape in route["returns"].items():
        leaves.update(dict(_leaves(shape, key)))
    assert {k for k, v in leaves.items() if v == "path"} == {"home", "folders[].folder"}
    assert {k for k, v in leaves.items() if v is None} == {
        "today", "state", "detail", "projects[].key", "projects[].week[]",
        "projects[].recent[]"}


# -- the fold -------------------------------------------------------------------------------

def test_each_project_gets_its_newest_change_its_count_and_its_claims(roots, stand_in):
    now = time.time()
    claude(roots, 1, now - 600, cwd="/work/moxi")                    # recent
    claude(roots, 2, now - 2 * HOUR, cwd="/work/moxi/packages/ui")   # this week
    claude(roots, 3, now - 300, cwd="/work/moxi", program=True)       # a program's
    claude(roots, 4, now - 10 * DAY, cwd="/work/moxi")               # older
    claude(roots, 5, now - 3 * DAY, cwd="/work/notes")
    projects = stand_in(Projects({"/work/moxi": "moxi", "/work/moxi/packages/ui": "moxi",
                                  "/work/notes": "notes"}))

    answer = read(ROUTE)

    assert answer["state"] == "up" and answer["detail"] is None
    assert answer["recently_s"] == 3600 and answer["shape"] == 1
    assert answer["folders"] == [] and answer["more"] == 0
    by_key = {p["key"]: p for p in answer["projects"]}
    assert list(by_key) == ["moxi", "notes"]
    moxi = by_key["moxi"]
    assert moxi["all"] == 4
    assert moxi["at"] == pytest.approx(now - 300, abs=1)        # the program's counts here
    assert moxi["week"] == [f"claude/{sid(1)}", f"claude/{sid(2)}"]
    assert moxi["recent"] == [f"claude/{sid(1)}"]
    assert by_key["notes"] == {"key": "notes", "at": pytest.approx(now - 3 * DAY, abs=1),
                               "all": 1, "week": [f"claude/{sid(5)}"], "recent": []}
    assert projects.asked == [2]
    assert projects.calls == [["/work/moxi", "/work/moxi/packages/ui", "/work/notes"]]


def test_a_project_of_old_or_program_sessions_only_has_empty_claims(roots, stand_in):
    now = time.time()
    claude(roots, 1, now - 60, cwd="/work/cron", program=True)
    claude(roots, 2, now - 30 * DAY, cwd="/work/old")
    stand_in(Projects({"/work/cron": "cron", "/work/old": "old"}))

    found = {p["key"]: p for p in read(ROUTE)["projects"]}

    assert found["cron"]["all"] == 1 and found["cron"]["week"] == found["cron"]["recent"] == []
    assert found["old"]["all"] == 1 and found["old"]["week"] == []


def test_a_claim_names_each_harness_and_the_id_it_writes(roots, stand_in):
    now = time.time()
    claude(roots, 1, now - 60, cwd="/work/moxi")
    rollout = CodexRollout(roots["codex"], thread_id=tid(1), cwd="/work/moxi")
    rollout.turn()
    rollout.user("Do the thing.")
    rollout.assistant("Done.")
    stamp = int((now - 120) * 1e9)
    path = rollout.write()
    os.utime(path, ns=(stamp, stamp))
    db = OpenCodeDb(roots["opencode"])
    opencode = db.session(title="t", work_dir="/work/moxi", at=now - 180)
    opencode.user("Do the thing.", at=now - 180)
    db.write()
    stand_in(Projects({"/work/moxi": "moxi"}))

    (moxi,) = read(ROUTE)["projects"]

    # Claude Code's session id is its transcript's name; a Codex thread id is the one its
    # rollout file is named by.
    assert f"{sid(1)}.jsonl" in [p.name for p in roots["claude"].rglob("*.jsonl")]
    assert path.name.endswith(f"-{tid(1)}.jsonl")
    assert moxi["recent"] == [f"claude/{sid(1)}", f"codex/{tid(1)}",
                              f"opencode/{opencode.id}"]
    assert all(claim.split("/", 1)[0] in ("claude", "codex", "opencode")
               for claim in moxi["week"])


def test_recent_follows_the_setting(roots, stand_in, own_config):
    now = time.time()
    claude(roots, 1, now - 600, cwd="/work/moxi")
    claude(roots, 2, now - 1800, cwd="/work/moxi")
    stand_in(Projects({"/work/moxi": "moxi"}))
    write_config(own_config, "[list]\nrecent_s = 900\n")

    answer = read(ROUTE)

    assert answer["recently_s"] == 900
    assert answer["projects"][0]["recent"] == [f"claude/{sid(1)}"]


# -- work dirs in no project-----------------------------------------------------------------

def test_a_work_dir_no_project_holds_is_listed_with_this_weeks_count(roots, stand_in):
    now = time.time()
    claude(roots, 1, now - 600, cwd="/work/scratch")
    claude(roots, 2, now - 2 * DAY, cwd="/work/scratch")
    claude(roots, 3, now - 20 * DAY, cwd="/work/scratch")
    claude(roots, 4, now - HOUR, cwd="/work/probe")
    claude(roots, 5, now - 60, cwd="/work/cron", program=True)    # a program's only
    claude(roots, 6, now - 9 * DAY, cwd="/work/stale")            # not this week
    claude(roots, 7, now - 60, cwd="/work/moxi")
    stand_in(Projects({"/work/moxi": "moxi"}))

    answer = read(ROUTE)

    assert [(f["folder"], f["week"]) for f in answer["folders"]] == [
        ("/work/scratch", 2), ("/work/probe", 1)]
    assert answer["folders"][0]["at"] == pytest.approx(now - 600, abs=1)
    assert answer["more"] == 0
    assert [p["key"] for p in answer["projects"]] == ["moxi"]


def test_loose_work_dirs_stop_at_twenty_and_more_counts_the_rest(roots, stand_in):
    now = time.time()
    for n in range(1, 24):
        claude(roots, n, now - n * 60, cwd=f"/work/f{n:02d}")
    stand_in(Projects())

    answer = read(ROUTE)

    assert [f["folder"] for f in answer["folders"]] == [f"/work/f{n:02d}" for n in range(1, 21)]
    assert answer["more"] == 3
    assert lists.LOOSE_DIRS_MAX == 20


# -- when projects can't answer -------------------------------------------------------------

def test_without_projects_the_state_is_off_and_nothing_is_read(roots, stand_in):
    claude(roots, 1, time.time() - 60, cwd="/work/moxi")
    stand_in(None)

    answer = read(ROUTE)

    assert answer["state"] == "off" and answer["detail"] == pagehandlers.PROJECTS_OFF
    assert (answer["projects"], answer["folders"], answer["more"]) == ([], [], 0)


def test_projects_at_interface_one_only_reads_as_absent(roots, stand_in):
    claude(roots, 1, time.time() - 60, cwd="/work/moxi")
    projects = stand_in(Projects({"/work/moxi": "moxi"}, offers=(1,)))

    answer = read(ROUTE)

    assert answer["state"] == "off" and answer["projects"] == []
    assert projects.asked == [2] and projects.calls == []


def test_a_store_projects_cant_read_is_an_error_with_a_fixed_sentence(roots, stand_in,
                                                                       caplog):
    claude(roots, 1, time.time() - 60, cwd="/work/moxi")
    secret = "/home/someone/.local/share/moxi/projects/projects.db is not a database"
    stand_in(Projects(raises=RuntimeError(secret)))
    pagehandlers._logged.clear()

    with caplog.at_level(logging.ERROR, logger="moxi.sessions.page"):
        first = read(ROUTE)
        second = read(ROUTE)

    for answer in (first, second):
        assert answer["state"] == "error"
        assert answer["detail"] == pagehandlers.PROJECTS_UNREADABLE
        assert secret not in str(answer)
        assert (answer["projects"], answer["folders"], answer["more"]) == ([], [], 0)
    assert len([r for r in caplog.records if r.name == "moxi.sessions.page"]) == 1


# -- when a harness's root can't be read ---------------------------------------------------

def test_a_root_that_exists_and_cannot_be_read_is_an_error_with_a_fixed_sentence(
        roots, stand_in, caplog):
    claude(roots, 1, time.time() - 60, cwd="/work/moxi")
    (roots["opencode"] / "opencode.db").write_text("not a database")
    stand_in(Projects({"/work/moxi": "moxi"}))
    pagehandlers._logged.clear()

    with caplog.at_level(logging.ERROR, logger="moxi.sessions.page"):
        first = read(ROUTE)
        second = read(ROUTE)

    for answer in (first, second):
        # Its sessions would be missing from every count, so no count is sent.
        assert answer["state"] == "error"
        assert answer["detail"] == pagehandlers.SESSIONS_UNREADABLE
        assert str(roots["opencode"]) not in str(answer)
        assert (answer["projects"], answer["folders"], answer["more"]) == ([], [], 0)
    logged = [r for r in caplog.records if r.name == "moxi.sessions.page"]
    assert len(logged) == 1 and "opencode" in logged[0].getMessage()


def test_a_configured_root_that_does_not_exist_is_an_error(roots, stand_in, tmp_path,
                                                            own_config):
    claude(roots, 1, time.time() - 60, cwd="/work/moxi")
    stand_in(Projects({"/work/moxi": "moxi"}))
    write_config(own_config, f'[codex]\nsessions = {toml_string(tmp_path / "nowhere")}\n')

    answer = read(ROUTE)

    assert answer["state"] == "error" and answer["projects"] == []


def test_a_harness_that_is_not_on_the_machine_has_no_sessions(roots, stand_in, tmp_path,
                                                             monkeypatch):
    claude(roots, 1, time.time() - 60, cwd="/work/moxi")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "nowhere"))
    stand_in(Projects({"/work/moxi": "moxi"}))

    answer = read(ROUTE)

    assert answer["state"] == "up" and answer["detail"] is None
    assert [(p["key"], p["recent"]) for p in answer["projects"]] == [
        ("moxi", [f"claude/{sid(1)}"])]
    assert "roots" not in answer


not_root = pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0,
                              reason="Windows has no POSIX modes to take a read away with, "
                                     "and root reads a folder or file without permission")
TWO = {"/work/moxi": "moxi", "/work/notes": "notes"}


@pytest.fixture
def locked():
    """`locked(path)` takes every permission off a folder or file until the test ends."""
    taken = []

    def lock(path):
        taken.append((path, path.stat().st_mode))
        path.chmod(0)

    yield lock
    for path, mode in reversed(taken):
        path.chmod(mode)


def _short(answer, caplog, *words):
    """The answer is the error with its fixed sentence and no count, and one line was
    logged over the reads, naming each of `words`."""
    assert answer["state"] == "error"
    assert answer["detail"] == pagehandlers.SESSIONS_UNREADABLE
    assert (answer["projects"], answer["folders"], answer["more"]) == ([], [], 0)
    logged = [r.getMessage() for r in caplog.records if r.name == "moxi.sessions.page"]
    assert len(logged) == 1
    assert all(word in logged[0] for word in words), logged


@not_root
def test_a_claude_project_dir_that_cannot_be_listed_is_an_error(roots, stand_in,
                                                                   locked, caplog):
    now = time.time()
    claude(roots, 1, now - 60, cwd="/work/moxi", project="-work-moxi")
    claude(roots, 2, now - 120, cwd="/work/notes", project="-work-notes")
    stand_in(Projects(TWO))
    locked(roots["claude"] / "-work-notes")
    pagehandlers._logged.clear()

    with caplog.at_level(logging.ERROR, logger="moxi.sessions.page"):
        first = read(ROUTE)
        second = read(ROUTE)

    # notes' session is in no count, so notes would read as not used yet.
    for answer in (first, second):
        _short(answer, caplog, "claude", "-work-notes", "Permission denied")
        assert "-work-notes" not in str(answer)


@not_root
def test_a_claude_transcript_that_cannot_be_read_is_an_error(roots, stand_in, locked,
                                                             caplog):
    now = time.time()
    claude(roots, 1, now - 60, cwd="/work/moxi", project="-work-moxi")
    claude(roots, 2, now - 120, cwd="/work/notes", project="-work-notes")
    stand_in(Projects(TWO))
    locked(next(roots["claude"].glob(f"-work-notes/{sid(2)}.jsonl")))
    pagehandlers._logged.clear()

    with caplog.at_level(logging.ERROR, logger="moxi.sessions.page"):
        first = read(ROUTE)
        second = read(ROUTE)

    for answer in (first, second):
        _short(answer, caplog, "1 of claude's sessions", sid(2), "Permission denied")


@not_root
def test_a_codex_rollout_that_cannot_be_opened_is_an_error(roots, stand_in, locked,
                                                           caplog):
    claude(roots, 1, time.time() - 60, cwd="/work/moxi", project="-work-moxi")
    rollout = CodexRollout(roots["codex"], thread_id=tid(1), cwd="/work/notes")
    rollout.turn()
    rollout.user("Do the thing.")
    rollout.assistant("Done.")
    stand_in(Projects(TWO))
    locked(rollout.write())
    pagehandlers._logged.clear()

    with caplog.at_level(logging.ERROR, logger="moxi.sessions.page"):
        first = read(ROUTE)
        second = read(ROUTE)

    for answer in (first, second):
        _short(answer, caplog, "1 of codex's sessions", tid(1), "Permission denied")


@not_root
def test_a_subagents_dir_that_cannot_be_listed_still_answers_every_count(
        roots, stand_in, locked, caplog):
    now = time.time()
    claude(roots, 1, now - 60, cwd="/work/moxi", project="-work-moxi")
    t = ClaudeTranscript(roots["claude"], session_id=sid(2), cwd="/work/notes",
                         project="-work-notes")
    t.user("Do the thing.", origin="human")
    t.subagent("a0190b0000000001").user("look")
    path = t.write()
    changed_at(path, now - 120)
    stand_in(Projects(TWO))
    locked(path.with_suffix("") / "subagents")
    pagehandlers._logged.clear()

    with caplog.at_level(logging.ERROR, logger="moxi.sessions.page"):
        answer = read(ROUTE)

    # A subagents folder holds no session of its own: no count is short.
    assert answer["state"] == "up" and answer["detail"] is None
    assert [(p["key"], p["all"], p["week"], p["recent"]) for p in answer["projects"]] == [
        ("moxi", 1, [f"claude/{sid(1)}"], [f"claude/{sid(1)}"]),
        ("notes", 1, [f"claude/{sid(2)}"], [f"claude/{sid(2)}"])]
    assert [r for r in caplog.records if r.name == "moxi.sessions.page"] == []


def test_a_session_gone_since_its_root_was_listed_is_no_error(roots, stand_in):
    now = time.time()
    claude(roots, 1, now - 60, cwd="/work/moxi", project="-work-moxi")
    claude(roots, 2, now - 120, cwd="/work/notes", project="-work-notes")
    stand_in(Projects(TWO))
    path = next(roots["claude"].glob(f"-work-notes/{sid(2)}.jsonl"))
    real = catalog_module.Catalog.gather

    def gather_then_remove(self):
        gathered = real(self)
        if path.exists():
            path.unlink()
        return gathered

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(catalog_module.Catalog, "gather", gather_then_remove)
        answer = read(ROUTE)

    assert answer["state"] == "up"
    assert [p["key"] for p in answer["projects"]] == ["moxi"]


def test_a_root_with_no_sessions_answers_empty_lists_without_asking_projects(roots,
                                                                              stand_in):
    projects = stand_in(Projects())

    answer = read(ROUTE)

    assert answer["state"] == "up" and answer["projects"] == answer["folders"] == []
    assert projects.calls == []


def test_a_config_that_cannot_be_read_is_refused(roots, stand_in, own_config):
    stand_in(Projects())
    write_config(own_config, "[list\n")
    assert "config cannot be read" in refused(ROUTE, "")


def test_the_installed_projects_with_no_store_holds_no_work_dir(roots):
    claude(roots, 1, time.time() - 60, cwd="/work/moxi")

    answer = read(ROUTE)

    assert answer["state"] == "up"
    assert answer["projects"] == []
    assert [(f["folder"], f["week"]) for f in answer["folders"]] == [("/work/moxi", 1)]


# -- the project filter on the list routes -------------------------------------------------

def _seed_projects(roots):
    now = time.time()
    claude(roots, 1, now - 600, cwd="/work/moxi")
    claude(roots, 2, now - 2 * HOUR, cwd="/work/moxi/packages/ui")
    claude(roots, 3, now - 3 * DAY, cwd="/work/notes")
    claude(roots, 4, now - 4 * DAY, cwd="/work/loose")
    return now


def test_the_project_filter_keeps_the_sessions_the_project_holds(roots, stand_in):
    now = _seed_projects(roots)
    projects = stand_in(Projects({"/work/moxi": "moxi", "/work/moxi/packages/ui": "moxi",
                                  "/work/notes": "notes"}))

    moxi = read("/api/list", "project=moxi")
    assert moxi["total"] == 2 and moxi["all"] == 4
    assert [r["session"] for r in moxi["groups"][0]["rows"]] == [sid(1)]
    days = [r["session"] for g in moxi["groups"][1:] for r in g.get("rows", [])]
    assert days == [sid(2)]
    # One call for the filter, over every folder; one for the rows' projects.
    assert projects.calls == [["/work/loose", "/work/moxi", "/work/moxi/packages/ui",
                               "/work/notes"], ["/work/moxi", "/work/moxi/packages/ui"]]

    listed = read("/api/folders", "project=moxi")["folders"]
    assert [f["folder"] for f in listed] == ["/work/moxi", "/work/moxi/packages/ui"]

    day = lists.local_day(now - 3 * DAY)
    more = read("/api/more", f"group={day}&project=notes&now={now}")
    assert [r["session"] for r in more["rows"]] == [sid(3)]
    assert read("/api/list", "project=nobody")["total"] == 0


def test_the_project_filter_is_refused_without_projects(roots, stand_in):
    _seed_projects(roots)
    stand_in(None)
    for route, query in (("/api/list", "project=moxi"), ("/api/folders", "project=moxi"),
                         ("/api/more", "group=recent&project=moxi")):
        assert refused(route, query) == pagehandlers.PROJECTS_OFF
    stand_in(Projects(offers=(1,)))
    assert refused("/api/list", "project=moxi") == pagehandlers.PROJECTS_OFF
    assert read("/api/list", "")["total"] == 4          # without the filter, no refusal


def test_the_project_filter_is_refused_with_a_fixed_sentence_when_projects_fails(
        roots, stand_in):
    _seed_projects(roots)
    secret = "/home/someone/.local/share/moxi/projects/projects.db is not a database"
    stand_in(Projects(raises=RuntimeError(secret)))
    pagehandlers._logged.clear()
    assert refused("/api/list", "project=moxi") == pagehandlers.PROJECTS_UNREADABLE


# -- a row's project, and the projects the folders answer names --------------------------

def _rows(answer: dict) -> dict[str, str | None]:
    return {row["session"]: row["project"]
            for group in answer["groups"] for row in group.get("rows", [])}


def test_each_row_names_the_project_that_holds_its_work_dir_from_one_call(roots, stand_in):
    now = _seed_projects(roots)
    claude(roots, 5, now - 5 * DAY, cwd="/work/moxi/")      # a slash at its end
    projects = stand_in(Projects({"/work/moxi": "moxi", "/work/moxi/packages/ui": "moxi",
                                  "/work/notes": "notes"}))

    answer = read("/api/list")
    assert _rows(answer) == {sid(1): "moxi", sid(2): "moxi", sid(3): "notes",
                             sid(4): None, sid(5): "moxi"}
    assert projects.calls == [["/work/loose", "/work/moxi", "/work/moxi/packages/ui",
                               "/work/notes"]]

    day = lists.local_day(now - 3 * DAY)
    more = read("/api/more", f"group={day}&now={now}")
    assert [(r["session"], r["project"]) for r in more["rows"]] == [(sid(3), "notes")]
    assert projects.calls[-1] == ["/work/notes"]
    earlier = read("/api/more", f"group=earlier&now={now}")
    assert all("project" in row for g in earlier["groups"] for row in g["rows"])

    opened = read("/api/session", f"harness=claude&session={sid(2)}")
    assert opened["project"] == "moxi"
    assert projects.calls[-1] == ["/work/moxi/packages/ui"]


def test_without_projects_every_row_has_no_project_and_nothing_is_refused(roots, stand_in):
    _seed_projects(roots)
    stand_in(None)
    answer = read("/api/list")
    assert answer["total"] == 4 and set(_rows(answer).values()) == {None}
    assert read("/api/session", f"harness=claude&session={sid(1)}")["project"] is None
    projects = stand_in(Projects({"/work/moxi": "moxi"}, offers=(1,)))
    assert set(_rows(read("/api/list")).values()) == {None}
    assert projects.calls == []


def test_a_row_has_no_project_when_projects_fails_and_the_list_still_answers(
        roots, stand_in, caplog):
    _seed_projects(roots)
    secret = "/home/someone/.local/share/moxi/projects/projects.db is not a database"
    stand_in(Projects(raises=RuntimeError(secret)))
    pagehandlers._logged.clear()
    with caplog.at_level(logging.ERROR):
        answer = read("/api/list")
        read("/api/list")
    assert answer["total"] == 4 and set(_rows(answer).values()) == {None}
    assert secret not in str(answer)
    assert sum("couldn't fold the sessions into projects" in r.getMessage()
               for r in caplog.records) == 1


def test_the_work_dirs_answer_names_the_projects_under_the_filters(roots, stand_in):
    now = _seed_projects(roots)
    rollout = CodexRollout(roots["codex"], thread_id=tid(1), cwd="/work/notes")
    rollout.turn()
    rollout.user("Do the thing.")
    rollout.assistant("Done.")
    changed_at(rollout.write(), now - 5 * DAY)
    projects = stand_in(Projects({"/work/moxi": "moxi", "/work/moxi/packages/ui": "moxi",
                                  "/work/notes": "notes"}))

    answer = read("/api/folders")
    assert [f["folder"] for f in answer["folders"]][:2] == ["/work/moxi",
                                                           "/work/moxi/packages/ui"]
    moxi, notes = answer["projects"]
    assert (moxi["key"], moxi["count"]) == ("moxi", 2)
    assert moxi["changed"] == pytest.approx(now - 600, abs=1)
    assert (notes["key"], notes["count"]) == ("notes", 2)
    assert notes["changed"] == pytest.approx(now - 3 * DAY, abs=1)
    assert answer["projects_detail"] is None
    assert projects.calls[-1] == ["/work/loose", "/work/moxi", "/work/moxi/packages/ui",
                                  "/work/notes"]

    claude_only = read("/api/folders", "harness=codex")["projects"]
    assert [(p["key"], p["count"]) for p in claude_only] == [("notes", 1)]
    found = read("/api/folders", "find=ui")["projects"]
    assert [(p["key"], p["count"]) for p in found] == [("moxi", 1)]
    week = read("/api/folders", f"since={now - 2 * DAY}")["projects"]
    assert [p["key"] for p in week] == ["moxi"]


def test_the_work_dirs_answer_says_why_it_names_no_projects(roots, stand_in):
    _seed_projects(roots)
    stand_in(None)
    answer = read("/api/folders")
    assert len(answer["folders"]) == 4
    assert (answer["projects"], answer["projects_detail"]) == (None,
                                                              pagehandlers.PROJECTS_OFF)
    stand_in(Projects(raises=RuntimeError("the store is busy")))
    pagehandlers._logged.clear()
    answer = read("/api/folders")
    assert len(answer["folders"]) == 4
    assert (answer["projects"], answer["projects_detail"]) == (
        None, pagehandlers.PROJECTS_UNREADABLE)


def test_the_new_fields_carry_no_mark_and_none_is_the_gateways():
    routes = {r["path"]: r for r in LB.export(ROUTES)["routes"]}
    route = routes["/api/folders"]
    assert not route["gateway"]
    leaves = {}
    for key, shape in route["returns"].items():
        leaves.update(dict(_leaves(shape, key)))
    assert leaves["projects[].key"] is None and leaves["projects_detail"] is None
    for path in ("/api/list", "/api/more", "/api/session"):
        assert not routes[path]["gateway"]
        leaves = {}
        for key, shape in routes[path]["returns"].items():
            leaves.update(dict(_leaves(shape, key)))
        project = [mark for at, mark in leaves.items() if at.endswith("project")]
        assert project and set(project) == {None}, path
