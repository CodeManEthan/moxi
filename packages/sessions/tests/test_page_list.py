"""The list routes of sessions' page server, in process, through loopback's strict app:
`/api/list`, `/api/more`, `/api/session` and `/api/folders`.

The app is the one `test_page` serves: strict projection, so an answer with a key its
route does not declare, a value of another type, or a null where none is declared fails
here as a 500. The roots are the ones the test's environment names, written with
`moxi_sessions.testing`; the page server's one catalog is made anew for each test.
"""

from __future__ import annotations

import os
import re
import threading
import time
from urllib.parse import quote

import pytest
from moxi_dev.testing import time_settings, toml_string

from moxi_sessions import catalog as catalog_module, page, typedfind
from moxi_sessions.testing import ClaudeTranscript, CodexRollout, OpenCodeDb

from conftest import write_config
from test_page import LB, ROUTES, get, read, refused

HOUR = 3600.0
DAY = 24 * HOUR
LIST_ROUTES = ("/api/list", "/api/more", "/api/session", "/api/folders")


def sid(n: int) -> str:
    return f"0190b000-0000-7000-8000-{n:012x}"


def tid(n: int) -> str:
    return f"0190c000-0000-7000-8000-{n:012x}"


@pytest.fixture(autouse=True)
def fresh_catalog():
    """Each test meets a page server that has read and asked nothing, showing times in
    UTC."""
    time_settings("UTC", "24-hour")
    catalog_module.reset()
    typedfind.reset()
    yield
    catalog_module.reset()
    typedfind.reset()


@pytest.fixture
def roots(tmp_path, monkeypatch):
    """A root per harness, each empty, named by the environment the page server reads."""
    claude_home = tmp_path / "claude-home"
    codex_home = tmp_path / "codex-home"
    data = tmp_path / "data"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    (claude_home / "projects").mkdir(parents=True)
    (codex_home / "sessions").mkdir(parents=True)
    OpenCodeDb(data / "opencode").write()
    return {"claude": claude_home / "projects", "codex": codex_home / "sessions",
            "opencode": data / "opencode"}


def changed_at(path, at: float) -> None:
    stamp = int(at * 1_000_000_000)
    os.utime(path, ns=(stamp, stamp))


def claude(roots, n: int, at: float, *, program: bool = False, cwd: str = "/work/proj-a",
           project: str = "-work-proj-a") -> ClaudeTranscript:
    t = ClaudeTranscript(roots["claude"], session_id=sid(n), cwd=cwd, project=project,
                         entrypoint="sdk-cli" if program else "cli")
    t.user("Do the thing.", origin=None if program else "human")
    t.assistant("Done.")
    changed_at(t.write(), at)
    return t


LONG = 70_000        # more bytes than one message is sent with


def seed(roots) -> dict:
    """A root of every kind of session the list meets, timed from now:

    * a Claude session started in a terminal, ten minutes old, named, with a prompt and
      a reply each longer than an answer carries and two subagents;
    * a program's Claude session twenty minutes old;
    * a Claude session whose record says nothing, two days old;
    * a Codex session a day old, and a compressed rollout beside it;
    * an OpenCode session;
    * a Claude session on each of the days three to nine days back.
    """
    now = time.time()
    named = ClaudeTranscript(roots["claude"], session_id=sid(1), cwd="/work/proj-a",
                             project="-work-proj-a")
    named.title("fix the tests")
    named.user("please fix them " + "é" * (LONG // 2), origin="human")
    for agent, words in (("a0190b0000000001", "x" * 200 + "é" * 200),
                         ("a0190b0000000002", "Nothing found.")):
        sub = named.subagent(agent, agent_type="scout", description=f"look at {agent[-1]}")
        sub.user("look")
        sub.assistant(words)
    named.assistant("All fixed. " + "é" * (LONG // 2), model="claude-model-y")
    changed_at(named.write(), now - 600)

    claude(roots, 2, now - 1200, program=True)

    silent = ClaudeTranscript(roots["claude"], session_id=sid(3), project="-work-proj-b")
    silent.other("mode", mode="default")
    changed_at(silent.write(), now - 2 * DAY)

    rollout = CodexRollout(roots["codex"], thread_id=tid(1), cwd="/work/proj-b")
    rollout.turn()
    rollout.user("Do the thing.")
    rollout.assistant("Done.")
    changed_at(rollout.write(), now - DAY)
    rollout.path.with_name(f"rollout-2026-10-30T10-00-00-{tid(2)}.jsonl.zst").write_bytes(
        b"not read")

    db = OpenCodeDb(roots["opencode"])
    opencode = db.session(title="a title the harness made", work_dir="/work/proj-c",
                          at=now - 5 * HOUR)
    opencode.user("Do the thing.", at=now - 5 * HOUR)
    db.write()

    for back in range(3, 10):
        claude(roots, 10 + back, now - back * DAY)
    return {"now": now, "opencode": opencode.id}


def group(answer: dict, key: str) -> dict:
    return next(g for g in answer["groups"] if g["key"] == key)


def rows(answer: dict) -> dict[str, dict]:
    return {row["session"]: row for g in answer["groups"] for row in g.get("rows", ())}


# -- the table ------------------------------------------------------------------------------

def routes() -> dict[str, dict]:
    return {r["path"]: r for r in LB.export(ROUTES)["routes"]}


def test_the_list_routes_are_reads_and_none_is_the_gateways():
    found = routes()
    for path in LIST_ROUTES:
        route = found[path]
        assert route["kind"] == "read", path
        assert not (route["gateway"] or route["stream"] or route["confirmed"]), path
    assert set(found["/api/list"]["query"]) == {"harness", "since", "until", "folder",
                                                "find", "project", "typed"}
    assert set(found["/api/more"]["query"]) == {"group", "kind", "before", "now",
                                                "harness", "since", "until", "folder",
                                                "find", "project", "typed"}
    assert set(found["/api/session"]["query"]) == {"archived", "harness", "session"}
    assert set(found["/api/folders"]["query"]) == {"harness", "since", "until", "find",
                                                   "project", "typed"}
    assert found["/api/more"]["query"]["kind"]["values"] == ["main", "program"]
    for path in ("/api/list", "/api/more", "/api/folders"):
        typed = found[path]["query"]["typed"]
        assert (typed["type"], typed["values"], typed["required"]) == ("enum", ["1"],
                                                                       False), path


def _leaves(shape: dict, at: str, marked: str | None = None):
    """Each string leaf of an exported shape, by its dotted place (`[]` a list's item),
    with the nearest mark on its way down."""
    mark = shape.get("mark") or marked
    if shape["type"] == "string":
        yield at, mark
    elif shape["type"] == "list":
        yield from _leaves(shape["items"], at + "[]", mark)
    elif shape["type"] == "table":
        for key, sub in shape["items"].items():
            yield from _leaves(sub, f"{at}.{key}", mark)


def every_leaf() -> dict[str, str | None]:
    out = {}
    for path in LIST_ROUTES:
        for key, shape in routes()[path]["returns"].items():
            out.update({f"{path} {k}": v for k, v in _leaves(shape, key)})
    return out


#: Within one row: the string leaves that are an id, a word of a fixed set, a model's name,
#: a gap's time or a link sessions makes from a cloud session's id, and so carry no mark;
#: the ones a person or a model wrote; and the paths.
ROW_PLAIN = {"app", "harness", "session", "held_in", "link", "model", "activity.who", "project",
             "gaps[].since", "gaps[].until", "gaps[].found_at"}
ROW_REDACT = {"name", "title", "activity.text", "prompt.text"}
ROW_PATH = {"path", "folder"}
#: Where a row sits in the four answers.
ROW_AT = ("/api/list groups[].rows[]", "/api/more rows[]", "/api/more groups[].rows[]",
          "/api/session ")
#: The rows that carry a prompt match's line, a prompt's text: a list's, not a session's.
TYPED_TEXT_AT = {f"{at}.typed.text" for at in ROW_AT if at != "/api/session "}


def _in_rows(leaves: set[str]) -> set[str]:
    return {f"{at}{'' if at.endswith(' ') else '.'}{leaf}" for at in ROW_AT
            for leaf in leaves}


def test_every_string_leaf_is_plain_only_for_an_id_a_key_or_a_word():
    plain = _in_rows(ROW_PLAIN) | {
        "/api/list today", "/api/session today", "/api/list roots[].harness",
        "/api/list harnesses[].harness",
        "/api/list harness_names.claude", "/api/list harness_names.codex",
        "/api/list harness_names.opencode", "/api/list harness_names.muse",
        "/api/list harness_names.grok", "/api/list harness_names.antigravity",
        "/api/list harness_names.pi", "/api/list harness_names.copilot",
        "/api/list harness_names.chat",
        "/api/list groups[].key", "/api/list groups[].before",
        "/api/more group", "/api/more kind", "/api/more before",
        "/api/more groups[].key", "/api/more groups[].before",
        "/api/session subagents[].agent_type", "/api/session resume.command",
        "/api/session start_hooks[].event", "/api/session start_hooks[].label",
        "/api/session start_hooks[].outcome", "/api/session start_hooks[].unknown[]",
        "/api/folders projects[].key", "/api/folders projects_detail"}
    assert {k for k, v in every_leaf().items() if v is None} == plain


def test_what_a_person_or_a_model_wrote_is_redact_and_every_work_dir_and_path_is_path():
    found = every_leaf()
    assert {k for k, v in found.items() if v == "redact"} == _in_rows(ROW_REDACT) | (
        TYPED_TEXT_AT) | {
        "/api/list roots[].reason", "/api/session reply.text",
        "/api/session subagents[].description", "/api/session subagents[].last",
        "/api/session start_hooks[].text"}
    assert {k for k, v in found.items() if v == "path"} == _in_rows(ROW_PATH) | {
        "/api/list roots[].root", "/api/list home", "/api/session resume.folder",
        "/api/session archive_root", "/api/session home", "/api/folders folders[].folder"}


# -- the list -------------------------------------------------------------------------------

def test_the_list_answers_its_counts_and_groups_on_a_seeded_root(roots):
    seeded = seed(roots)

    answer = read("/api/list")

    assert answer["shape"] == 1
    assert seeded["now"] <= answer["now"] <= time.time()
    assert answer["today"] == time.strftime("%Y-%m-%d", time.gmtime(answer["now"]))
    assert answer["all"] == answer["total"] == 12
    assert answer["unreadable"] == 1 and answer["roots"] == []
    assert answer["harnesses"] == [{"harness": "claude", "count": 10},
                                   {"harness": "codex", "count": 1},
                                   {"harness": "opencode", "count": 1}]
    keys = [g["key"] for g in answer["groups"]]
    assert keys[0] == "recent" and keys[-1] == "earlier" and len(keys) == 9
    assert keys[1:-1] == sorted(keys[1:-1], reverse=True)
    recent = group(answer, "recent")
    assert [row["session"] for row in recent["rows"]] == [sid(1)]
    assert (recent["count"], recent["before"]) == (1, None) and "program" not in recent
    days = answer["groups"][1:-1]
    assert all(set(day) == {"key", "count", "rows", "before", "program"} for day in days)
    assert all(set(day["program"]) == {"count"} for day in days)
    assert sum(day["program"]["count"] for day in days) == 1
    assert sid(2) not in rows(answer)
    earlier = group(answer, "earlier")
    assert set(earlier) == {"key", "count", "oldest", "before"}
    assert earlier["count"] >= 1 and earlier["before"] is not None
    assert answer["total"] == (sum(g["count"] for g in answer["groups"])
                               + sum(day["program"]["count"] for day in days))


def test_a_row_carries_what_was_read_and_null_for_what_was_not(roots):
    seeded = seed(roots)

    found = rows(read("/api/list"))

    named = found[sid(1)]
    assert named["name"] == "fix the tests" and named["folder"] == "/work/proj-a"
    assert named["subagents"] == 2 and named["recent"] is True
    assert named["by_program"] is False and named["model"] == "claude-model-y"
    assert named["path"].endswith(f"{sid(1)}.jsonl") and named["size"] > LONG
    assert named["activity"]["who"] == "agent"
    assert named["activity"]["text"].startswith("All fixed. é")
    assert len(named["activity"]["text"].encode()) <= 300
    assert named["prompt"]["truncated"] is True
    assert len(named["prompt"]["text"].encode()) == page.TEXT_MAX
    assert named["prompt"]["text"].startswith("please fix them é")

    silent = found[sid(3)]
    for key in ("folder", "started", "by_program", "name", "model", "activity",
                "prompt"):
        assert silent[key] is None, key
    assert silent["subagents"] == 0 and silent["recent"] is False

    codex = found[tid(1)]
    assert codex["folder"] == "/work/proj-b" and codex["name"] is None
    assert codex["prompt"] is None and codex["activity"]["who"] == "agent"

    opencode = found[seeded["opencode"]]
    assert opencode["size"] is None and opencode["name"] is None
    assert opencode["folder"] == "/work/proj-c"
    assert opencode["prompt"] is None


def test_a_configured_root_that_does_not_exist_is_named_and_the_others_answer(
        roots, tmp_path, own_config):
    seed(roots)
    write_config(own_config, f'[codex]\nsessions = {toml_string(tmp_path / "nowhere")}\n')

    answer = read("/api/list")

    assert answer["all"] == 11 and answer["unreadable"] is None
    assert [(r["harness"], r["root"]) for r in answer["roots"]] == [
        ("codex", str(tmp_path / "nowhere"))]
    assert "does not exist" in answer["roots"][0]["reason"]
    assert [h["harness"] for h in answer["harnesses"]] == ["claude", "opencode"]


def test_a_harness_that_is_not_on_the_machine_is_no_failure_and_has_no_row(
        roots, tmp_path, monkeypatch):
    seed(roots)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "nowhere"))

    answer = read("/api/list")

    assert answer["all"] == 11 and answer["roots"] == []
    assert answer["unreadable"] is None
    assert [h["harness"] for h in answer["harnesses"]] == ["claude", "opencode"]


def test_a_machine_with_no_harness_answers_the_empty_list(tmp_path, monkeypatch):
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME"):
        monkeypatch.setenv(name, str(tmp_path / "nowhere"))

    answer = read("/api/list")

    assert (answer["all"], answer["total"]) == (0, 0)
    assert answer["roots"] == [] and answer["harnesses"] == []
    assert [(g["key"], g["count"]) for g in answer["groups"]] == [("recent", 0)]
    work_dirs = read("/api/folders")
    assert (work_dirs["shape"], work_dirs["folders"], work_dirs["more"]) == (answer["shape"], [], 0)
    # No folder is in a project, whether or not projects is installed here.
    assert not work_dirs["projects"]


def test_a_default_root_that_exists_and_cannot_be_read_is_named(roots):
    seed(roots)
    database = roots["opencode"] / "opencode.db"
    database.write_text("not a database")

    answer = read("/api/list")

    assert [r["harness"] for r in answer["roots"]] == ["opencode"]
    assert answer["roots"][0]["reason"]
    assert [h["harness"] for h in answer["harnesses"]] == ["claude", "codex"]


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0,
                    reason="Windows has no POSIX modes to take a read away with, "
                           "and root lists a folder without permission")
def test_parts_that_could_not_be_listed_are_said_and_a_count_not_read_is_null(roots):
    now = time.time()
    claude(roots, 1, now - 600)
    hidden = claude(roots, 2, now - 700, project="-work-proj-b")
    agents = hidden.path.parent / sid(3) / "subagents"
    agents.mkdir(parents=True)
    claude(roots, 3, now - 800, project="-work-proj-b")
    unlisted = roots["claude"] / "-work-proj-c"
    unlisted.mkdir()
    unlisted.chmod(0)
    agents.chmod(0)
    try:
        answer = read("/api/list")
        opened = read("/api/session", f"harness=claude&session={sid(3)}")
    finally:
        unlisted.chmod(0o700)
        agents.chmod(0o700)

    assert answer["roots"] == [{"harness": "claude", "root": str(roots["claude"]),
                                "reason": None, "parts": 2}]
    found = rows(answer)
    assert found[sid(3)]["subagents"] is None and found[sid(1)]["subagents"] == 0
    assert opened["subagents"] is None and opened["more"] is None


def test_a_config_that_cannot_be_read_is_refused_with_the_reason(roots, own_config):
    write_config(own_config, "[list\n")

    assert "config cannot be read" in refused("/api/list", "")


def test_the_filters_narrow_the_list_and_keep_the_counts_exact(roots):
    seeded = seed(roots)

    by_harness = read("/api/list", "harness=codex")
    assert (by_harness["all"], by_harness["total"]) == (12, 1)
    assert [h["count"] for h in by_harness["harnesses"]] == [10, 1, 1]
    assert list(rows(by_harness)) == [tid(1)]

    by_work_dir = read("/api/list", "folder=" + quote("/work/proj-b", safe=""))
    assert by_work_dir["total"] == 1 and list(rows(by_work_dir)) == [tid(1)]

    since = read("/api/list", f"since={seeded['now'] - 2 * HOUR:.3f}")
    assert since["total"] == 2
    until = read("/api/list", f"until={int(seeded['now'] - 2 * HOUR)}")
    assert until["total"] == 10

    found = read("/api/list", "find=PROJ-C")
    assert [g["key"] for g in found["groups"]] == ["found"]
    assert group(found, "found")["count"] == 1
    assert list(rows(found)) == [seeded["opencode"]]
    by_id = read("/api/list", f"find={sid(2)[:30]}")
    assert set(rows(by_id)) >= {sid(2)} and rows(by_id)[sid(2)]["by_program"] is True
    by_name = read("/api/list", "find=" + quote("THE TESTS"))
    assert list(rows(by_name)) == [sid(1)] and rows(by_name)[sid(1)]["name"] == "fix the tests"
    assert read("/api/list", "find=" + quote("fix them"))["total"] == 0     # a prompt is not
    assert read("/api/folders", "find=" + quote("the tests"))["folders"] == [
        {"folder": "/work/proj-a", "count": 1, "changed": rows(by_name)[sid(1)]["changed"]}]


def test_the_setting_decides_what_counts_as_recent(roots, own_config):
    seed(roots)
    assert [r["session"] for r in group(read("/api/list"), "recent")["rows"]] == [sid(1)]

    write_config(own_config, "[list]\nrecent_s = 60\n")
    narrow = read("/api/list")
    assert group(narrow, "recent")["count"] == 0
    assert rows(narrow)[sid(1)]["recent"] is False

    write_config(own_config, f"[list]\nrecent_s = {int(6 * HOUR)}\n")
    wide = group(read("/api/list"), "recent")
    assert wide["count"] == 2 and all(row["recent"] for row in wide["rows"])
    assert sid(2) not in [row["session"] for row in wide["rows"]]


def test_a_filter_that_is_not_one_is_refused(roots):
    seed(roots)

    assert "2 characters" in refused("/api/list", "find=a")
    assert "absolute path" in refused("/api/list", "folder=proj-a")
    for query in ("since=yesterday", "until=-5", "since=1e9", "since="):
        assert "epoch seconds" in refused("/api/list", query), query
    assert get("/api/list", "harness=other")[0] == 400
    assert get("/api/list", "limit=5")[0] == 400


# -- more -----------------------------------------------------------------------------------

def test_more_pages_a_day_by_kind_and_earlier_by_whole_days(roots):
    seeded = seed(roots)
    listed = read("/api/list")
    now = f"now={listed['now']!r}"
    days = listed["groups"][1:-1]
    with_program = next(day for day in days if day["program"]["count"])

    program = read("/api/more", f"group={with_program['key']}&kind=program&{now}")
    assert set(program) == {"shape", "group", "kind", "rows", "before"}
    assert (program["group"], program["kind"]) == (with_program["key"], "program")
    assert [row["session"] for row in program["rows"]] == [sid(2)]
    assert program["rows"][0]["by_program"] is True and program["before"] is None
    assert program["rows"][0]["prompt"] is None

    main = read("/api/more", f"group={with_program['key']}&{now}")
    assert main["kind"] == "main"
    assert [r["session"] for r in main["rows"]] == [r["session"]
                                                      for r in with_program["rows"]]

    earlier = group(listed, "earlier")
    older = read("/api/more",
                 f"group=earlier&before={quote(earlier['before'], safe='')}&{now}")
    assert set(older) == {"shape", "groups", "before", "left"}
    assert sum(g["count"] + g["program"]["count"] for g in older["groups"]) == (
        earlier["count"])
    assert older["left"] == 0 and older["before"] is None
    assert all(set(g) == {"key", "count", "rows", "before", "program"}
               for g in older["groups"])

    found = read("/api/more", "group=found&find=proj-c")
    assert found["kind"] is None
    assert [row["session"] for row in found["rows"]] == [seeded["opencode"]]


def test_more_cuts_recent_at_the_now_it_is_given(roots):
    seed(roots)
    listed = read("/api/list")

    then = read("/api/more", f"group=recent&now={listed['now']!r}")
    assert [row["session"] for row in then["rows"]] == [sid(1)]
    later = read("/api/more", f"group=recent&now={listed['now'] + 2 * HOUR!r}")
    assert later["rows"] == [] and later["before"] is None


def test_more_refuses_what_it_cannot_answer(roots):
    seed(roots)

    assert "place in the list" in refused("/api/more", "group=recent&before=nonsense")
    assert "place in the list" in refused("/api/more",
                                          "group=recent&before=12:other:abc")
    assert "only a day" in refused("/api/more", "group=recent&kind=program")
    assert "group is" in refused("/api/more", "group=someday")
    assert "group is" in refused("/api/more", "group=2026-13-45")
    assert "2 characters" in refused("/api/more", "group=found&find=a")
    assert "found" in refused("/api/more", "group=found")
    assert "epoch seconds" in refused("/api/more", "group=recent&now=soon")
    assert get("/api/more", "group=recent&kind=other")[0] == 400
    assert get("/api/more", "")[0] == 400


def test_the_list_and_an_opened_session_carry_the_accounts_home_dir(roots, monkeypatch,
                                                                    tmp_path):
    seed(roots)
    home = str(tmp_path / "alice")
    monkeypatch.setenv("HOME", home)
    monkeypatch.setenv("USERPROFILE", home)  # what `~` reads on Windows

    assert read("/api/list")["home"] == home
    assert read("/api/session", f"harness=claude&session={sid(1)}")["home"] == home


def test_an_opened_session_carries_the_servers_today_as_the_list_does(roots):
    seed(roots)

    opened = read("/api/session", f"harness=claude&session={sid(1)}")

    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", opened["today"])
    assert opened["today"] == read("/api/list")["today"]


def test_an_account_with_no_home_dir_answers_a_null_home(roots, monkeypatch):
    seed(roots)

    def no_home():
        raise RuntimeError("no home folder")

    monkeypatch.setattr("moxi_sessions.pagehandlers.Path.home", no_home)

    assert read("/api/list")["home"] is None
    assert read("/api/session", f"harness=claude&session={sid(1)}")["home"] is None


# -- one session ----------------------------------------------------------------------------

def test_an_opened_session_carries_its_reply_subagents_and_resume_command(roots):
    seed(roots)

    opened = read("/api/session", f"harness=claude&session={sid(1)}")

    assert opened["shape"] == 1 and opened["name"] == "fix the tests"
    assert opened["prompt"]["truncated"] is True
    reply = opened["reply"]
    assert reply["truncated"] is True and reply["text"].startswith("All fixed. é")
    assert len(reply["text"].encode()) in (page.TEXT_MAX, page.TEXT_MAX - 1)
    assert opened["more"] == 0
    first, second = sorted(opened["subagents"], key=lambda sub: sub["description"])
    assert first["description"] == "look at 1" and first["agent_type"] == "scout"
    assert first["last"] == "x" * 200 + "é" * 50          # 300 bytes, on a character
    assert second["last"] == "Nothing found."
    assert first["started"] is not None and first["last_at"] is not None
    assert opened["resume"] == {"command": f"claude --resume {sid(1)}",
                                "folder": "/work/proj-a"}


def relisting() -> catalog_module.Catalog:
    """The page server's catalog, made to list its roots again on every call, so a file
    that grew is seen at once."""
    catalog_module._shared = catalog_module.Catalog(reuse_s=0)
    return catalog_module._shared


def test_an_opened_session_counts_the_messages_a_person_wrote_and_none_else(roots):
    seed(roots)
    t = ClaudeTranscript(roots["claude"], session_id=sid(5), cwd="/work/proj-a",
                         project="-work-proj-a")
    t.user("the first prompt", origin="human")
    t.assistant("A reply.")
    t.user("mail from a peer", origin="peer")
    t.user("a channel delivery", origin="channel")
    t.user("a hook's text", origin="human", isMeta=True)
    t.user("a summary", origin="human", isCompactSummary=True)
    t.user("who sent this")
    t.user("the second prompt", origin="human")
    t.assistant("Done.")
    t.write()

    opened = read("/api/session", f"harness=claude&session={sid(5)}")

    assert opened["prompts"] == 2
    assert opened["prompt"]["text"] == "the second prompt"


def test_the_prompt_count_is_read_on_from_where_it_was_counted(roots):
    t = ClaudeTranscript(roots["claude"], session_id=sid(5), cwd="/work/proj-a",
                         project="-work-proj-a")
    t.user("the first prompt", origin="human")
    for n in range(12):
        t.user(f"notice {n} " + "x" * 400, origin="task-notification")
        t.assistant(f"Reply {n}.")
    t.write()
    cat = relisting()
    query = f"harness=claude&session={sid(5)}"
    assert read("/api/session", query)["prompts"] == 1
    reads, whole = cat.prompt_reads, cat.prompt_whole

    assert read("/api/session", query)["prompts"] == 1
    assert (cat.prompt_reads, cat.prompt_whole) == (reads, whole)    # nothing grew

    t.user("the second prompt", origin="human")
    t.assistant("Done.")
    t.flush()
    assert read("/api/session", query)["prompts"] == 2
    assert (cat.prompt_reads, cat.prompt_whole) == (reads + 1, whole)  # read on


def test_an_opened_session_carries_the_hooks_before_its_first_turn(roots):
    t = ClaudeTranscript(roots["claude"], session_id=sid(5), cwd="/work/proj-a",
                         project="-work-proj-a")
    t.other("mode", mode="default")
    t.hook_added("the rules " + "é" * (LONG // 2), "who you are", event="SessionStart")
    t.hook_added("a later start text", event="SessionStart", label=None)
    t.user("the first prompt", origin="human")
    t.hook_added("a turn's text")
    t.assistant("Done.")
    t.write()
    cat = relisting()
    query = f"harness=claude&session={sid(5)}"

    hooks = read("/api/session", query)["start_hooks"]

    assert [(h["event"], h["outcome"]) for h in hooks] == [("SessionStart", "added")] * 3
    first, second, third = hooks
    assert first["label"] == "SessionStart" and first["truncated"] is True
    assert first["text_bytes"] == len(("the rules " + "é" * (LONG // 2)).encode())
    assert len(first["text"].encode()) <= page.TEXT_MAX
    assert second["text"] == "who you are" and second["truncated"] is False
    assert second["time"] is not None and second["unknown"] == []
    assert third["label"] is None and third["text"] == "a later start text"

    done = cat.start_reads
    t.hook_added("another turn's text")
    t.flush()
    assert read("/api/session", query)["start_hooks"] == hooks
    assert cat.start_reads == done           # the first turn had begun: nothing read


def test_the_start_hooks_of_a_session_with_no_turn_yet_grow_with_it(roots):
    t = ClaudeTranscript(roots["claude"], session_id=sid(5), cwd="/work/proj-a",
                         project="-work-proj-a")
    t.hook_added("the rules", event="SessionStart")
    t.write()
    relisting()
    query = f"harness=claude&session={sid(5)}"
    assert [h["text"] for h in read("/api/session", query)["start_hooks"]] == ["the rules"]

    t.hook_blocked("not yet", event="SessionStart")
    t.user("the first prompt", origin="human")
    t.hook_added("a turn's text")
    t.flush()

    hooks = read("/api/session", query)["start_hooks"]
    assert [(h["text"], h["outcome"]) for h in hooks] == [("the rules", "added"),
                                                         ("not yet", "refused")]


def test_codex_start_hooks_grow_after_task_started_until_the_first_response(roots):
    r = CodexRollout(roots["codex"], thread_id=tid(5))
    r.turn()
    r.user("the start context", role="developer", kinds=["hooks.additional_context"])
    r.user("the first prompt", kinds=["user.text"])
    r.event("item_completed", item={"type": "UserMessage", "id": "user-1"})
    r.write()
    cat = relisting()
    query = f"harness=codex&session={tid(5)}"

    assert [h["text"] for h in read("/api/session", query)["start_hooks"]] == [
        "the start context"]

    r.user("prompt context", role="developer", kinds=["hooks.additional_context"])
    r.reasoning()
    r.flush()

    hooks = read("/api/session", query)["start_hooks"]

    assert [(h["event"], h["label"], h["outcome"], h["text"]) for h in hooks] == [
        (None, None, "added", "the start context"),
        (None, None, "added", "prompt context"),
    ]
    assert all(h["truncated"] is False and h["unknown"] == [] for h in hooks)

    done = cat.start_reads
    r.user("turn context", role="developer", kinds=["hooks.additional_context"])
    r.flush()
    assert read("/api/session", query)["start_hooks"] == hooks
    assert cat.start_reads == done


def test_codex_start_hooks_stop_at_an_aborted_first_turn(roots):
    r = CodexRollout(roots["codex"], thread_id=tid(6))
    r.turn()
    r.user("the start context", role="developer", kinds=["hooks.additional_context"])
    r.user("the first prompt", kinds=["user.text"])
    r.event("turn_aborted", turn_id=r.turn_id, reason="interrupted")
    r.turn()
    r.user("the next turn's context", role="developer",
           kinds=["hooks.additional_context"])
    r.reasoning()
    r.write()
    relisting()
    query = f"harness=codex&session={tid(6)}"

    assert [h["text"] for h in read("/api/session", query)["start_hooks"]] == [
        "the start context"]


def test_codex_start_hooks_take_the_first_turn_from_its_start_alone(roots):
    # A thread may open with a turn context of its own before the first turn starts.
    # One whose text names a hook mark is decoded, yet it opens no turn of the read's.
    r = CodexRollout(roots["codex"], thread_id=tid(7))
    r.turn_context(turn_id="auto-compact-0",
                   developer_instructions="A hook's context is hooks.additional_context.")
    r.write()
    relisting()
    query = f"harness=codex&session={tid(7)}"

    assert read("/api/session", query)["start_hooks"] == []

    r.turn()
    r.user("the start context", role="developer", kinds=["hooks.additional_context"])
    r.user("the first prompt", kinds=["user.text"])
    r.reasoning()
    r.flush()

    assert [h["text"] for h in read("/api/session", query)["start_hooks"]] == [
        "the start context"]
    relisting()                          # the whole rollout, read from its start
    assert [h["text"] for h in read("/api/session", query)["start_hooks"]] == [
        "the start context"]


def test_an_opened_session_with_nothing_read_is_nulls(roots):
    seeded = seed(roots)

    silent = read("/api/session", f"harness=claude&session={sid(3)}")
    for key in ("folder", "started", "name", "model", "activity", "prompt", "reply"):
        assert silent[key] is None, key
    assert silent["subagents"] == [] and silent["more"] == 0
    assert silent["prompts"] == 0 and silent["start_hooks"] == []
    assert silent["resume"] is None        # its command needs a folder that was not read

    codex = read("/api/session", f"harness=codex&session={tid(1)}")
    assert codex["reply"] == {"at": codex["reply"]["at"], "text": "Done.",
                              "truncated": False}
    assert codex["resume"] == {"command": f"codex resume {tid(1)}", "folder": None}
    assert codex["prompts"] is None and codex["start_hooks"] == []

    opencode = read("/api/session", f"harness=opencode&session={seeded['opencode']}")
    assert opencode["reply"] is None and opencode["size"] is None
    assert opencode["prompts"] is None and opencode["start_hooks"] is None
    program = read("/api/session", f"harness=claude&session={sid(2)}")
    assert program["prompts"] is None and program["start_hooks"] == []


def test_an_opened_session_says_by_program_only_where_its_head_was_read(roots):
    seeded = seed(roots)

    def by_program(harness: str, session: str):
        return read("/api/session", f"harness={harness}&session={session}")["by_program"]

    assert by_program("claude", sid(1)) is False         # a head that names `cli`
    assert by_program("claude", sid(2)) is True          # a head that names `sdk-cli`
    assert by_program("claude", sid(3)) is None          # a head that names nothing
    assert by_program("codex", tid(1)) is None
    assert by_program("opencode", seeded["opencode"]) is None


def test_an_id_the_list_does_not_hold_is_refused(roots):
    seed(roots)

    assert "holds no claude session" in refused("/api/session",
                                                "harness=claude&session=a0190b0000000001")
    assert "holds no codex session" in refused("/api/session",
                                               f"harness=codex&session={sid(1)}")


# -- folders --------------------------------------------------------------------------------

def test_work_dirs_are_counted_under_the_filters_newest_first(roots):
    seed(roots)

    answer = read("/api/folders")
    assert answer["shape"] == 1 and answer["more"] == 0
    assert [(f["folder"], f["count"]) for f in answer["folders"]] == [
        ("/work/proj-a", 9), ("/work/proj-c", 1), ("/work/proj-b", 1)]
    assert all(isinstance(f["changed"], float) for f in answer["folders"])

    codex = read("/api/folders", "harness=codex")
    assert [(f["folder"], f["count"]) for f in codex["folders"]] == [("/work/proj-b", 1)]
    assert "2 characters" in refused("/api/folders", "find=a")
    assert get("/api/folders", "folder=/work/proj-a")[0] == 400


# -- the catalog between requests -----------------------------------------------------------

def test_the_server_keeps_what_one_request_read_for_the_next(roots):
    seed(roots)

    read("/api/list")
    cat = catalog_module.shared()
    heads, tails = cat.head_reads, cat.tail_reads
    read("/api/list")
    read("/api/session", f"harness=codex&session={tid(1)}")

    assert catalog_module.shared() is cat
    assert (cat.head_reads, cat.tail_reads) == (heads, tails)


def test_two_work_dir_requests_at_once_read_each_head_once(roots, monkeypatch):
    now = time.time()
    for n in range(1, 21):
        claude(roots, n, now - n * HOUR, cwd=f"/work/proj-{n % 2}")
    seen: list[str] = []
    real = catalog_module.read_head

    def slow(listed, imports=None):
        seen.append(listed.source.path)
        time.sleep(0.002)
        return real(listed, imports)

    monkeypatch.setattr(catalog_module, "read_head", slow)
    start = threading.Barrier(2)
    answers: list[tuple[int, dict | None]] = []

    def ask(work_dir: str) -> None:
        start.wait()
        answers.append(get("/api/list", "folder=" + quote(work_dir, safe="")))

    threads = [threading.Thread(target=ask, args=(f"/work/proj-{n}",)) for n in (0, 1)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert [status for status, _ in answers] == [200, 200]
    assert sorted(body["total"] for _, body in answers) == [10, 10]
    assert len(seen) == 20 and len(set(seen)) == 20
    assert catalog_module.shared().head_reads == 20


# -- the prompts a person typed: `typed=1` --------------------------------------------------

from test_typedfind import LIMIT_S, Entry, Memory, Typed, until  # noqa: E402


@pytest.fixture
def memory(monkeypatch):
    """Puts a stand-in entry of the typed-prompt group, answering through `Memory`, and
    an asker with the times given; with no call, the group has no entry."""
    listed: list = []
    real = typedfind.modules.extensions
    monkeypatch.setattr(typedfind.modules, "extensions",
                        lambda group, **kw: (list(listed) if group == typedfind.GROUP
                                             else real(group, **kw)))
    made: list[Memory] = []

    def put(answer=None, *, gated: bool = False, wait_s: float = LIMIT_S) -> Memory:
        found = Memory(answer, gated=gated)
        made.append(found)
        listed[:] = [Entry(found)]
        typedfind.reset(wait_s=wait_s)
        return found
    yield put
    for found in made:
        found.stop.set()


def matched(*keys, text: str = "please fix them all") -> dict:
    return {key: Typed(1000.0 + n, text) for n, key in enumerate(keys)}


def without_now(answer: dict) -> dict:
    assert isinstance(answer.pop("now", 0.0), float)
    return answer


#: The reads of each route a page sends today, none with `typed`.
TODAYS = (("/api/list", ""), ("/api/list", "find=fix"), ("/api/more", "group=recent"),
          ("/api/more", "group=found&find=fix"), ("/api/folders", ""),
          ("/api/folders", "find=fix"))


def test_without_typed_each_route_answers_as_before_and_asks_nothing(roots, memory):
    seed(roots)
    before = {asked: without_now(read(*asked)) for asked in TODAYS}

    stand_in = memory(lambda text: matched(("claude", sid(3))))
    after = {asked: without_now(read(*asked)) for asked in TODAYS}

    assert after == before
    assert stand_in.calls == []
    for (path, _), answer in after.items():
        assert not {"finds_typed", "typed_late"} & set(answer), path
        listed = [row for g in answer.get("groups", ()) for row in g.get("rows", ())]
        assert all("typed" not in row for row in listed + answer.get("rows", [])), path
    assert [g["key"] for g in after[("/api/list", "find=fix")]["groups"]] == ["found"]


def test_typed_1_adds_a_group_of_the_sessions_found_by_a_prompt_alone(roots, memory):
    seed(roots)
    prompt = "a long prompt " * 30 + "where I asked to fix it " + "and more " * 30
    stand_in = memory(lambda text: {
        **matched(("claude", sid(1)), ("claude", sid(3)), ("codex", tid(1)),
                  ("claude", sid(13)), text=prompt),
        ("claude", sid(77)): Typed(1.0, prompt)})

    answer = read("/api/list", "find=" + quote("  Fix ") + "&typed=1")

    assert stand_in.calls == [("Fix", 10.0)]
    assert (answer["finds_typed"], answer["typed_late"]) == (True, False)
    assert [g["key"] for g in answer["groups"]] == ["found", "typed"]
    found, by_prompt = group(answer, "found"), group(answer, "typed")
    assert [r["session"] for r in found["rows"]] == [sid(1)]
    assert [r["session"] for r in by_prompt["rows"]] == [tid(1), sid(3), sid(13)]
    assert answer["total"] == found["count"] + by_prompt["count"] == 4
    line = found["rows"][0]["typed"]
    assert line["at"] == 1000.0 and "fix it" in line["text"]
    assert line["text"].startswith("…") and line["text"].endswith("…")
    assert len(line["text"]) <= typedfind.LINE_CHARS + 2
    assert all(row["typed"]["text"] == line["text"] for row in by_prompt["rows"])


def test_the_list_without_find_asks_the_empty_text_and_more_and_work_dirs_ask_nothing(
        roots, memory):
    seed(roots)
    stand_in = memory()

    listed = read("/api/list", "typed=1")
    assert stand_in.calls == [("", 10.0)]
    assert (listed["finds_typed"], listed["typed_late"]) == (True, False)
    assert [g["key"] for g in listed["groups"]] == [
        g["key"] for g in read("/api/list")["groups"]]
    assert all(row["typed"] is None for row in rows(listed).values())

    more = read("/api/more", "group=recent&typed=1")
    work_dirs = read("/api/folders", "typed=1")
    assert stand_in.calls == [("", 10.0)]
    assert more["typed_late"] is False and work_dirs["typed_late"] is False
    assert all(row["typed"] is None for row in more["rows"])


def test_no_entry_answers_the_empty_group_and_finds_typed_false(roots, memory):
    seed(roots)
    typedfind.reset(wait_s=LIMIT_S)     # the group is read on the ask's own thread

    answer = read("/api/list", "find=fix&typed=1")

    assert (answer["finds_typed"], answer["typed_late"]) == (False, False)
    assert group(answer, "typed") == {"key": "typed", "count": 0, "rows": [],
                                      "before": None}
    assert [r["session"] for r in group(answer, "found")["rows"]] == [sid(1)]


def test_more_pages_the_typed_group_past_thirty_rows(roots, memory):
    now = time.time()
    for n in range(1, 41):
        claude(roots, n, now - n * HOUR)
    memory(lambda text: matched(*(("claude", sid(n)) for n in range(1, 41))))

    listed = read("/api/list", "find=words&typed=1")
    by_prompt = group(listed, "typed")
    assert by_prompt["count"] == 40 and len(by_prompt["rows"]) == 30
    seen = [r["session"] for r in by_prompt["rows"]]
    before = by_prompt["before"]
    while before is not None:
        more = read("/api/more", f"group=typed&find=words&typed=1&now={listed['now']!r}"
                                 f"&before={quote(before, safe='')}")
        assert set(more) == {"shape", "group", "kind", "rows", "before", "typed_late"}
        assert more["kind"] is None and more["typed_late"] is False
        seen += [r["session"] for r in more["rows"]]
        before = more["before"]
    assert seen == [sid(n) for n in range(1, 41)]


def test_the_filters_work_on_prompt_matches_alike(roots, memory):
    seeded = seed(roots)
    memory(lambda text: matched(("claude", sid(3)), ("codex", tid(1)),
                                ("claude", sid(13)), ("opencode", seeded["opencode"])))

    def typed_ids(query: str) -> list[str]:
        return [r["session"] for r in group(read("/api/list", query + "&find=fix&typed=1"),
                                            "typed")["rows"]]

    assert typed_ids("harness=codex") == [tid(1)]
    assert typed_ids("folder=" + quote("/work/proj-b", safe="")) == [tid(1)]
    assert typed_ids(f"since={seeded['now'] - 1.5 * DAY:.3f}") == [seeded["opencode"],
                                                                   tid(1)]
    assert typed_ids(f"until={int(seeded['now'] - 1.5 * DAY)}") == [sid(3), sid(13)]
    by_harness = read("/api/list", "harness=claude&find=fix&typed=1")
    assert by_harness["harnesses"] == [{"harness": "claude", "count": 3},
                                       {"harness": "codex", "count": 1},
                                       {"harness": "opencode", "count": 1}]
    assert by_harness["total"] == 3


def test_the_work_dirs_count_prompt_matches_in_from_one_ask_for_both_passes(
        roots, memory, monkeypatch):
    from types import SimpleNamespace

    from moxi_sessions import pagehandlers

    seed(roots)
    stand_in = memory(lambda text: matched(("codex", tid(1)), ("claude", sid(13))))
    keys = {"/work/proj-a": "a", "/work/proj-b": "b"}
    projects = SimpleNamespace(for_paths=lambda paths: {p: keys.get(p) for p in paths})
    real = pagehandlers.modules.load
    monkeypatch.setattr(pagehandlers.modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=True, api=projects) if name == "projects" else real(name, **kw)))

    answer = read("/api/folders", "find=fix&typed=1")

    assert len(stand_in.calls) == 1 and answer["typed_late"] is False
    assert [(f["folder"], f["count"]) for f in answer["folders"]] == [
        ("/work/proj-a", 2), ("/work/proj-b", 1)]
    assert [(p["key"], p["count"]) for p in answer["projects"]] == [("a", 2), ("b", 1)]
    today = read("/api/folders", "find=fix")
    assert [(f["folder"], f["count"]) for f in today["folders"]] == [("/work/proj-a", 1)]


def test_a_late_answer_says_so_and_is_there_at_the_next_read(roots, memory):
    seed(roots)
    stand_in = memory(lambda text: matched(("claude", sid(3))), gated=True, wait_s=0.05)

    late = read("/api/list", "find=fix&typed=1")
    assert late["typed_late"] is True and group(late, "typed")["count"] == 0
    assert [r["session"] for r in group(late, "found")["rows"]] == [sid(1)]
    stand_in.release()
    until(lambda: typedfind.shared().asks_out() == 0)

    kept = read("/api/list", "find=fix&typed=1")
    assert kept["typed_late"] is False and kept["finds_typed"] is True
    assert [r["session"] for r in group(kept, "typed")["rows"]] == [sid(3)]
    more = read("/api/more", "group=typed&find=fix&typed=1")
    assert more["typed_late"] is False and [r["session"] for r in more["rows"]] == [sid(3)]


def test_an_entry_that_never_returns_leaves_find_by_name_going(roots, memory):
    seed(roots)
    stand_in = memory(gated=True, wait_s=0.02)

    for n in range(6):
        answer = read("/api/list", "find=" + quote("the tests") + f"&typed=1&since={n}")
        assert answer["typed_late"] is True and answer["finds_typed"] is False
        assert [r["session"] for r in group(answer, "found")["rows"]] == [sid(1)]
    for n in range(5):
        assert read("/api/list", f"find=text-{n}&typed=1")["typed_late"] is True
    assert len(stand_in.calls) == 4 and typedfind.shared().asks_out() == 4


def test_typed_refusals(roots, memory):
    seed(roots)
    stand_in = memory()

    assert "found" in refused("/api/more", "group=typed&typed=1")
    assert "group is" in refused("/api/more", "group=typed&find=fix")
    assert "2 characters" in refused("/api/list", "find=a&typed=1")
    assert "2 characters" in refused("/api/folders", "find=%20a%20&typed=1")
    assert stand_in.calls == []
    for path, query in (("/api/list", ""), ("/api/more", "group=recent&"),
                        ("/api/folders", "")):
        assert get(path, query + "typed=2")[0] == 400, path


def test_the_api_asks_nothing_and_answers_as_before(roots, memory):
    from moxi_sessions import api

    seed(roots)

    def reads() -> list:
        return [without_now(api.sessions_list(find="fix")),
                api.sessions_more(group="found", find="fix"),
                api.session_dirs(find="fix")]

    before = reads()
    stand_in = memory(lambda text: matched(("claude", sid(3))))
    assert reads() == before
    assert stand_in.calls == []


def test_a_rows_typed_line_is_redact_and_its_time_has_no_mark():
    list_row = routes()["/api/list"]["returns"]["groups"]["items"]["items"]["rows"]["items"]
    more_row = routes()["/api/more"]["returns"]["rows"]["items"]
    for row in (list_row, more_row):
        typed = row["items"]["typed"]
        assert typed["nullable"] is True
        assert typed["items"]["text"]["mark"] == "redact"
        assert typed["items"]["at"]["type"] == "float"
        assert not typed["items"]["at"].get("mark")
    session = routes()["/api/session"]["returns"]
    assert "typed" not in session
    for path in ("/api/list", "/api/more", "/api/folders"):
        assert routes()[path]["returns"]["typed_late"]["type"] == "bool"
    assert routes()["/api/list"]["returns"]["finds_typed"]["type"] == "bool"
