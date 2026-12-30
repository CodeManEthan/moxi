"""The doctor's rows, the announcement, and the additions contribution."""

import os

import pytest
from moxi import modules, units
from moxi.doctor import Row
from moxi.terminal import pasted_line
from moxi_secrets import REDACT_VERSION
from moxi_sessions import api

from moxi_memory import additions, doctor, ingest, links, module, settings, state, table

T = api.testing
#: With comms, the launcher and notes absent, as the fixture below has them, each link is
#: a row of its own and there is no `links` row.
NAMES = ["index", "ingest", "folders", "sets", "export", "start", "sessions", "comms link",
         "launcher link", "notes link", "retention", "recall"]


def write_config(name, text):
    from moxi.paths import Layout

    path = Layout(name).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def by_name():
    rows = list(doctor.rows())
    assert all(isinstance(r, Row) and r.module == "memory" for r in rows)
    return {r.name: r for r in rows}


def parts(row):
    """A row's sentence, its words and its command, as a person reads them."""
    return row.problem, row.fix_words, row.fix_command


@pytest.fixture(autouse=True)
def no_links(monkeypatch):
    monkeypatch.setattr(links, "comms", lambda: links.Link(links.NONE,
                                                           reason="comms is not installed"))
    monkeypatch.setattr(links, "launcher", lambda: links.Link(
        links.NONE, reason="launcher is not installed"))
    monkeypatch.setattr(links, "notes", lambda: links.Link(
        links.NONE, reason="notes is not installed"))


def ingest_one():
    t = T.ClaudeTranscript(api.root("claude"), session_id="0190b000-0000-7000-8000-00000000c1a0")
    t.user("how do the widgets render")
    t.request().text("they render twice")
    t.write()
    report = ingest.run("walk", None, None, launcher=links.Link(links.NONE),
                        then=lambda args: None)
    assert not report.busy and report.sources == 1


# -- the doctor -------------------------------------------------------------------------------

def test_a_fresh_home_gives_every_row_and_writes_nothing():
    rows = by_name()
    assert list(rows) == NAMES
    assert rows["index"].state == "warn" and "no index yet" in rows["index"].detail
    assert rows["ingest"].state == "warn"
    # the same command search and status name for a missing index
    from moxi_memory.setup import SETUP_LINE

    assert pasted_line(list(doctor.SETUP_COMMAND)) == SETUP_LINE
    assert parts(rows["index"]) == ("Memory is not set up yet, so there is nothing to search",
                                    "Set memory up", "moxi install memory --setup-only")
    assert parts(rows["ingest"]) == ("No session is read into memory yet, as there is no "
                                     "index", "Set memory up",
                                     "moxi install memory --setup-only")
    assert rows["sets"].state == "ok" and "credentials, broad" in rows["sets"].detail
    assert rows["sessions"].state == "ok" and "no session table yet" in rows["sessions"].detail
    assert rows["retention"].state == "ok"
    assert not state.path().exists()


def test_a_harness_with_no_root_does_not_keep_the_index_filling():
    ingest_one()                      # the Codex and OpenCode roots are not there
    rows = by_name()
    assert "old sessions: read" in rows["index"].detail


def test_an_index_whose_first_read_has_not_finished_is_still_filling():
    ingest_one()
    from moxi_memory import index

    with index.writer() as w:
        index.meta_set(w.connect(), "first_read", 0)
    row = by_name()["index"]
    assert row.state == "ok" and "old sessions: not finished, 1 of 1 so far" in row.detail


def test_a_live_root_that_could_not_be_listed_holds_the_first_read_open():
    from moxi_memory import index, roots

    ingest_one()
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 0)
        root = str(api.root("claude"))
        roots.write(conn, "claude", [roots.Root(root, why=roots.OFFLINE)])
    rows = by_name()
    assert rows["index"].state == "warn"
    assert f"old sessions: not finished, couldn't list the folder {root}" in rows["index"].detail
    assert rows["folders"].state == "warn"


def test_turning_old_sessions_off_is_not_an_index_warning():
    from moxi_memory import index
    from moxi_memory.clock import show
    from moxi_memory.old_sessions import read_moment

    ingest_one()
    write_config("memory", "[ingest]\nold_sessions = false\n")
    with index.writer() as w:
        index.meta_set(w.connect(), "first_read", 0)
    row = by_name()["index"]
    assert row.state == "ok" and f"old sessions: off (from before {show(read_moment())})" in row.detail


def test_after_an_ingest_the_index_and_ingest_rows_say_what_is_there():
    write_config("memory", 'harnesses = ["claude"]\n')
    ingest_one()
    rows = by_name()
    index_row = rows["index"]
    assert index_row.state == "ok"
    assert "generation 1" in index_row.detail and "schema 5" in index_row.detail
    assert "2 messages and calls" in index_row.detail
    assert "old sessions: read" in index_row.detail
    assert "claude: last walk " in rows["ingest"].detail
    assert "0 sources changed since" in rows["ingest"].detail
    sessions = rows["sessions"]
    assert sessions.detail.startswith("1 session, 0 with an identity, 1 settled")


def test_the_ingest_row_counts_what_status_counts_as_backlog():
    write_config("memory", 'harnesses = ["claude"]\n')
    t = T.ClaudeTranscript(api.root("claude"), session_id="0190b000-0000-7000-8000-00000000c1a0")
    t.user("how do the widgets render")
    t.write()
    ingest.run("walk", None, None, launcher=links.Link(links.NONE),
               then=lambda args: None)
    sub = t.subagent("a0190b0000000001")        # subagents are off: no backlog
    sub.user("subagent work item")
    sub.write()
    from moxi_memory import status

    assert status.status().backlog == {"claude": 0}
    assert "claude: last walk " in by_name()["ingest"].detail
    assert "0 sources changed since" in by_name()["ingest"].detail


def test_a_killed_rebuild_is_a_warn_on_the_index_row_until_a_rebuild_finishes():
    ingest_one()
    conn = state.connect()
    try:
        state.write_unfinished(conn, 1_700_000_000.0)
    finally:
        conn.close()
    row = by_name()["index"]
    assert row.state == "warn" and "did not finish" in row.detail
    assert parts(row) == ("A rebuild of the index stopped before it finished, and none has "
                          "finished since", "Build the index again from the session files",
                          "moxi memory reindex")
    ingest.run("rebuild", launcher=links.Link(links.NONE), then=lambda args: None)
    row = by_name()["index"]
    assert row.state == "ok" and "did not finish" not in row.detail


def test_the_index_row_names_the_reindex_for_a_generation_made_before_delivered_rows():
    from moxi_memory import index

    ingest_one()
    row = by_name()["index"]
    assert row.state == "ok" and "delivered messages" not in row.detail
    with index.writer() as w:
        conn = w.connect()
        try:
            with conn:
                conn.execute("DELETE FROM meta WHERE key = ?", (index.DELIVERED_KEY,))
        finally:
            conn.close()
    row = by_name()["index"]
    assert "made before memory kept delivered messages" in row.detail
    assert "moxi memory reindex" in row.detail
    ingest.run("rebuild", launcher=links.Link(links.NONE), then=lambda args: None)
    assert "delivered messages" not in by_name()["index"].detail


def test_the_index_row_shows_the_redact_version_and_warns_while_it_is_below_secrets():
    from moxi_memory import index

    ingest_one()
    row = by_name()["index"]
    assert row.state == "ok" and f"redact version {REDACT_VERSION}" in row.detail
    with index.writer() as w:
        conn = w.connect()
        try:
            conn.execute("DELETE FROM meta WHERE key = ?", (index.REDACT_VERSION_KEY,))
        finally:
            conn.close()
    row = by_name()["index"]
    assert row.state == "warn" and "redact version 1" in row.detail
    assert f"secrets' redact version {REDACT_VERSION} catches" in row.detail
    assert parts(row) == ("Rows stored under an older redaction may hold secrets that the "
                          "installed one hides",
                          "Build the index again, which redacts every stored row anew",
                          "moxi memory reindex")
    ingest.run("rebuild", launcher=links.Link(links.NONE), then=lambda args: None)
    row = by_name()["index"]
    assert row.state == "ok" and f"redact version {REDACT_VERSION}" in row.detail
    assert "redacted again the rows stored under redact version 1" in row.detail
    assert "dropped no session" in row.detail


def ask(kind, asked):
    conn = state.connect()
    try:
        state.ask(conn, kind, asked)
    finally:
        conn.close()


def test_a_waiting_request_is_said_and_a_warn_only_when_no_child_started_it():
    import time

    from moxi import files

    from moxi_memory import index

    write_config("memory", 'harnesses = ["claude"]\n')
    ingest_one()
    ask("rebuild", time.time())
    row = by_name()["ingest"]
    assert row.state == "ok" and "a rebuild request waiting since" in row.detail
    with files.lock(index.rebuild_lock_path()):
        row = by_name()["ingest"]
    assert row.state == "ok" and "queued behind the rebuild running since" in row.detail
    ask("relabel", time.time() - doctor.WAITING_WARN - 60)
    with files.lock(index.rebuild_lock_path()):
        assert by_name()["ingest"].state == "ok"   # behind a rebuild: nothing to do
    row = by_name()["ingest"]
    assert row.state == "warn" and "a relabel request waiting since" in row.detail
    assert parts(row) == ("A request to read sessions has waited too long, as no ingest has "
                          "taken it up", "Start an ingest, which takes up the waiting request",
                          "moxi memory ingest")


def test_a_harness_with_no_root_is_not_a_walk_missing():
    ingest_one()                      # the Codex and OpenCode roots are not there
    row = by_name()["ingest"]
    assert row.state == "ok", row.detail
    assert "codex: nothing to read, no root at " in row.detail
    assert "opencode: nothing to read, no root at " in row.detail
    assert "pi: nothing to read, no root at " in row.detail
    os.makedirs(api.root("codex"), exist_ok=True)
    row = by_name()["ingest"]
    assert row.state == "warn" and "codex: no walk yet" in row.detail


def test_the_sessions_row_counts_identities_and_kinds():
    conn = state.connect()
    table.write_start(conn, "claude", "a", "shop")
    table.write_identity(conn, "claude", "a", "planner")
    table.write_read(conn, "claude", "a", newest=5.0, kind="scratch", settled=True)
    table.write_start(conn, "codex", "b", "shop")
    conn.close()
    detail = by_name()["sessions"].detail
    assert detail == "2 sessions, 1 with an identity, 1 settled; kinds: none 1, scratch 1"


def test_a_set_secrets_does_not_have_fails_the_sets_row():
    write_config("memory", '[redact]\nsets = ["credentials", "no-such-set"]\n')
    row = by_name()["sets"]
    assert row.state == "fail" and "no-such-set" in row.detail
    assert parts(row) == ("Memory names a redaction set secrets does not have, so every "
                          "ingest stops", "Take the unknown set out of memory's redaction sets",
                          "moxi config set memory redact.sets --remove no-such-set")
    assert "credentials" in row.detail.split("Secrets' sets:")[1]
    write_config("memory", '[redact]\nsets = ["credentials", "no-such", "nor-this"]\n')
    assert parts(by_name()["sets"]) == (
        "Memory names redaction sets secrets does not have, so every ingest stops",
        "Take the first unknown set out of memory's redaction sets, then each other the "
        "detail names the same way", "moxi config set memory redact.sets --remove no-such")
    write_config("memory", '[redact]\nsets = ["no-such-set"]\n')
    assert parts(by_name()["sets"]) == (
        "Memory names a redaction set secrets does not have, so every ingest stops",
        "Go back to memory's default redaction sets", "moxi config unset memory redact.sets")


def test_a_set_that_cannot_run_fails_the_sets_row_with_secrets_own_checks(monkeypatch):
    import moxi_secrets

    def redact(text, sets):
        raise moxi_secrets.SetUnavailable("its library is missing")

    monkeypatch.setattr(moxi_secrets, "redact", redact)
    write_config("memory", '[export]\ndirs = {"/a/project" = "/an/export"}\n')
    rows = by_name()
    assert rows["sets"].state == rows["export"].state == "fail"
    assert parts(rows["sets"]) == ("A redaction set cannot run, so every ingest stops",
                                   "See what secrets' own checks find", "moxi doctor secrets")
    assert parts(rows["export"]) == ("A redaction set of the export cannot run, so every "
                                     "export stops", "See what secrets' own checks find",
                                     "moxi doctor secrets")


ASKED = "turns asks memory at each start for its start line and lists"
OFF_LIST = "; memory is not on turns' start.order, which only sets their place"


def with_plans(monkeypatch, plans, *, interfaces=frozenset({20})) -> None:
    """Stands start plans the test writes in for turns': `plans` maps a harness to the
    names of its plan's entries and its skipped pairs; a harness it leaves out has no
    start, as turns says it."""
    import types

    import moxi_turns

    def start_plan(harness):
        if harness not in plans:
            raise ValueError(f"harness {harness!r} has no start")
        entries, skipped = plans[harness]
        return types.SimpleNamespace(
            entries=tuple(types.SimpleNamespace(name=name) for name in entries),
            skipped=tuple(skipped))

    monkeypatch.setattr(moxi_turns, "start_plan", start_plan)
    turns = modules.Found(name="turns", state=modules.PRESENT, api=moxi_turns,
                          interfaces=interfaces)
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        turns if name == "turns" else real(name, **kw)))


def listener_rows() -> str:
    from moxi_memory.listeners import LISTENERS

    return f"; {len(LISTENERS)} listener rows import"


def test_the_start_row_is_ok_on_turns_start_list():
    row = by_name()["start"]
    assert row.state == "ok", row.detail
    assert row.detail == ASKED + listener_rows() and row.fix is None


def test_the_start_row_is_quiet_for_memory_off_the_list():
    write_config("turns", '[start]\norder = ["comms"]\n')
    row = by_name()["start"]
    assert row.state == "ok", row.detail
    assert row.detail in (ASKED + listener_rows(), ASKED + OFF_LIST + listener_rows())
    assert row.fix is None and "--add" not in row.detail


def test_the_start_row_is_quiet_where_the_plan_skips_memory_as_not_listed(monkeypatch):
    not_listed = [("memory", "registers a start row but is not on start.order")]
    with_plans(monkeypatch, {"claude": (["comms"], not_listed),
                             "codex": (["comms"], not_listed)})
    row = by_name()["start"]
    assert row.state == "ok", row.detail
    assert row.detail == ASKED + OFF_LIST + listener_rows() and row.fix is None


@pytest.mark.parametrize("skipped", [
    (),
    (("memory", "registers a start row but is not on start.order"),),
])
def test_the_start_row_warns_for_unlisted_memory_on_older_turns(monkeypatch, skipped):
    with_plans(monkeypatch, {"claude": (["comms"], skipped)}, interfaces=frozenset({19}))
    row = by_name()["start"]
    assert row.state == "warn" and "claude (" in row.detail
    assert "not on start.order" in row.detail
    assert parts(row) == ("Turns skips memory when a harness's session starts, so memory adds "
                          "nothing there", "Add memory to turns' start order",
                          "moxi config set turns start.order --add memory")


def test_the_start_row_is_quiet_where_the_plan_holds_unlisted_memory_as_an_entry(
        monkeypatch):
    with_plans(monkeypatch, {"claude": (["comms", "memory"], []),
                             "codex": (["comms", "memory"], [])})
    row = by_name()["start"]
    assert row.state == "ok", row.detail
    assert row.detail == ASKED + listener_rows() and row.fix is None


def test_the_start_row_warns_with_the_plans_reason_for_each_harness_it_skips(monkeypatch):
    with_plans(monkeypatch, {
        "claude": (["comms"], [("memory", "named in a setting that silences it")]),
        "codex": (["comms", "memory"], [])})
    row = by_name()["start"]
    assert row.state == "warn"
    assert row.detail == ("turns skips memory, so it adds no start line or lists for "
                          "claude (named in a setting that silences it)")
    assert parts(row) == ("Turns skips memory when a harness's session starts, so memory adds "
                          "nothing there", None, None)
    assert row.fix is None


@pytest.mark.parametrize(("is_broken", "why"), [
    (True, "its listener registration does not load"),
    (False, "registers no start row"),
])
def test_the_start_row_names_the_install_for_a_registration_turns_cannot_use(
        monkeypatch, is_broken, why):
    from types import SimpleNamespace

    write_config("turns", '[start]\norder = ["memory"]\n')
    registration = SimpleNamespace(LISTENERS=None if is_broken else ())
    entry = SimpleNamespace(name="memory", load=lambda: registration)
    extensions = modules.extensions
    monkeypatch.setattr(modules, "extensions", lambda group, **kw: (
        [entry] if group == "moxi.turns.listeners" else extensions(group, **kw)))
    row = by_name()["start"]
    assert row.state == "warn"
    assert f"claude ({why}), codex ({why})" in row.detail
    assert parts(row) == ("Turns skips memory when some harnesses' sessions start, so memory "
                          "adds nothing there", "Install memory again", "moxi install memory")


def test_a_listener_row_that_does_not_import_fails_the_start_row(monkeypatch):
    from moxi_memory import listeners

    monkeypatch.setattr(listeners, "LISTENERS", (("start", "moxi_memory.no_such:row"),))
    row = by_name()["start"]
    assert row.state == "fail" and "moxi_memory.no_such:row" in row.detail
    assert parts(row) == ("Memory's start hooks cannot be loaded, so it adds nothing when a "
                          "session starts", "Install memory again", "moxi install memory")


def test_the_start_row_reads_past_a_not_listed_word_to_the_skip(monkeypatch):
    with_plans(monkeypatch, {"claude": ([], [
        ("memory", "registers a start row but is not on start.order"),
        ("memory", "off for this launch")])})
    row = by_name()["start"]
    assert row.state == "warn" and "claude (off for this launch)" in row.detail
    assert "not on start.order" not in row.detail


def test_the_readme_names_start_left_out_as_the_way_to_turn_the_start_text_off():
    from pathlib import Path

    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(
        encoding="utf-8")
    said = " ".join(readme.split())
    assert "moxi config set turns start.left_out --add memory" in said
    assert "turns still asks memory at each start, so memory still records the session" in said
    assert "take `memory` off turns' `start.order`" not in said
    row = next(line for line in readme.splitlines() if line.startswith("| `start` |"))
    assert "`start.left_out`" in row and "off the list" in row


def link_rows():
    return {name: row for name, row in by_name().items() if "link" in name}


def test_each_absent_link_is_an_off_row_that_needs_its_module():
    rows = link_rows()
    assert list(rows) == ["comms link", "launcher link", "notes link"]
    assert rows["comms link"] == Row(
        "memory", "comms link", "off", "comms not linked (comms is not installed): no "
        "identities: no agent list, and the project list names harnesses", needs="comms")
    assert rows["launcher link"] == Row(
        "memory", "launcher link", "off", "launcher not linked (launcher is not "
        "installed): no launch kinds: every session is searched by default and may be "
        "listed", needs="launcher")
    assert rows["notes link"] == Row(
        "memory", "notes link", "off", "notes not linked (notes is not installed): a "
        "recall reads past sessions only, no notes", needs="notes")


def test_one_absent_link_is_its_own_row_beside_the_links_row(monkeypatch):
    monkeypatch.setattr(links, "comms", lambda: links.Link(links.READY, object()))
    monkeypatch.setattr(links, "launcher", lambda: links.Link(links.READY, object()))
    rows = link_rows()
    assert list(rows) == ["links", "notes link"]
    assert rows["links"] == Row("memory", "links", "ok", "comms loads; launcher loads")
    assert rows["notes link"].state == "off" and rows["notes link"].needs == "notes"
    assert rows["notes link"].detail.startswith("notes not linked (notes is not installed)")


def test_a_module_without_the_interface_stays_in_the_links_row(monkeypatch):
    monkeypatch.setattr(links, "comms", lambda: links.Link(
        links.NONE, reason=f"comms 0.2.0 {links.NO_INTERFACE} 2"))
    rows = link_rows()
    assert list(rows) == ["links", "launcher link", "notes link"]
    assert rows["links"] == Row(
        "memory", "links", "ok", f"comms not linked (comms 0.2.0 {links.NO_INTERFACE} "
        "2): no identities: no agent list, and the project list names harnesses")


def test_a_link_that_fails_to_load_warns_in_the_links_row(monkeypatch):
    monkeypatch.setattr(links, "comms", lambda: links.Link(links.READY, object()))
    monkeypatch.setattr(links, "launcher",
                        lambda: links.Link(links.FAILING, reason="it broke"))
    monkeypatch.setattr(links, "notes", lambda: links.Link(links.READY, object()))
    rows = link_rows()
    assert list(rows) == ["links"]
    row = rows["links"]
    assert row.state == "warn" and row.needs is None
    assert row.detail == ("comms loads; launcher fails to load (it broke): no launch "
                          "kinds: every session is searched by default and may be "
                          "listed; notes loads")
    assert parts(row) == ("Launcher is installed but does not load, so memory works without "
                          "it", "See why launcher does not load", "moxi doctor launcher")
    monkeypatch.setattr(links, "notes", lambda: links.Link(links.FAILING, reason="gone"))
    row = link_rows()["links"]
    assert parts(row) == ("Some modules memory links to do not load, so memory works without "
                          "them", "See why launcher does not load. See why notes does not "
                          "load (moxi doctor notes)", "moxi doctor launcher")


def test_the_retention_row_is_sessions_brief_and_warns_where_sessions_does():
    path = os.path.join(os.environ["CODEX_HOME"], "config.toml")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write("[features]\nlocal_thread_store_compression = true\n")
    row = by_name()["retention"]
    assert row.state == "warn"
    assert parts(row) == ("A harness may delete its transcripts, and a rebuild of the index "
                          "then drops those sessions", "See what sessions' own checks find",
                          "moxi doctor sessions")
    os.makedirs(api.root("muse"))           # the other three have no store here
    row = by_name()["retention"]
    harnesses = set(settings.read()["harnesses"]) - {"grok", "antigravity", "copilot"}
    items = api.retention()
    assert row.detail == "; ".join(item.brief for item in items if item.harness in harnesses)
    assert "Muse Code" in row.detail and "Grok Build" not in row.detail
    assert "Antigravity" not in row.detail


# -- Grok, Muse and Antigravity --------------------------------------------------------------

def test_no_row_names_one_of_the_four_where_it_has_no_store():
    said = [by_name()]
    ingest_one()
    said.append(by_name())
    for rows in said:
        for name, row in rows.items():
            text = f"{row.detail} {row.fix}".lower()
            assert not any(h in text for h in ("grok", "muse", "antigravity", "copilot")), name
    assert said[1]["ingest"].state == said[1]["folders"].state == said[1]["start"].state == "ok"
    write_config("memory", 'harnesses = ["grok"]\n')
    rows = by_name()
    assert rows["ingest"].detail == rows["retention"].detail == doctor.NONE_HERE
    assert rows["ingest"].state == rows["start"].state == "ok"


def test_a_grok_or_muse_store_is_said_and_so_is_one_gone_that_the_index_still_holds():
    made = T.GrokSession(api.root("grok"))
    made.user("hello")
    made.assistant("there", turn_id="p1")
    made.write()
    ingest_one_more = ingest.run("walk", None, None, launcher=links.Link(links.NONE),
                                 then=lambda args: None)
    assert ingest_one_more.sources == 1
    assert "grok: last walk " in by_name()["ingest"].detail
    assert by_name()["start"].state == "ok"         # turns has no start for it
    os.rename(api.root("grok"), f"{api.root('grok')}-away")
    assert "grok: nothing to read, no root at " in by_name()["ingest"].detail


def test_a_store_a_too_old_sessions_cant_read_right_is_a_warn_to_update_it(monkeypatch):
    from types import SimpleNamespace

    from moxi import modules

    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: (
        SimpleNamespace(api=None, reason="older", state="failing")
        if name == "sessions" and (interface or 0) > 12 else real(name, interface=interface)))
    os.makedirs(api.root("grok"))
    row = by_name()["ingest"]
    assert "no index yet" in row.detail and "update sessions" in row.detail
    assert parts(row) == ("Some sessions are not read into memory, for the reasons the detail "
                          "gives", "Update sessions. Set memory up (moxi install memory "
                          "--setup-only)", "moxi install sessions")
    ingest_one()
    row = by_name()["ingest"]
    assert row.state == "warn"
    assert parts(row) == ("Memory leaves out a harness's sessions, as the installed sessions "
                          "is too old to read them", "Update sessions", "moxi install sessions")
    assert row.detail.startswith("grok: not read, since the sessions installed doesn't offer "
                                 "interface 13; update sessions; ")
    assert "muse" not in row.detail and "antigravity" not in row.detail
    os.makedirs(api.root("antigravity"))
    assert ("antigravity: not read, since the sessions installed doesn't offer interface 15"
            in by_name()["ingest"].detail)


# -- the announcement -----------------------------------------------------------------------

def test_the_announcement_names_every_part():
    assert module.API == "moxi_memory.api"
    assert module.CLI == "moxi_memory.cli:main"
    assert module.SETUP == "moxi_memory.setup:setup"
    assert module.TEARDOWN == "moxi_memory.setup:teardown"
    assert module.DOCTOR == "moxi_memory.doctor:rows"
    assert set(module.OPTIONAL) == {"comms", "launcher", "connector", "secrets", "notes",
                                     "projects", "repo"}
    timer = module.TIMERS["ingest"]
    assert timer == {
        "command": "moxi-memory-ingest", "args": ["--walk"], "every": "1h",
        "switch": "ingest.timer.enabled", "title": "Memory catch-up read",
        "purpose": "Reads the session transcripts that changed since the last walk into "
                   "memory's index, so they can be searched.",
        "doc": "read the transcripts that changed since the last walk (sessions that "
               "run no hooks, such as Claude Desktop's Cowork sessions, are searched "
               "only after a walk)"}
    assert module.SHORT_SUMMARY == "searches your past sessions"
    assert module.ANNOUNCES == 6
    assert modules.words_schema_problem("TIMERS['ingest']", "timer", timer,
                                        module.ANNOUNCES) is None
    # The words ride along: no unit file and no digest changes with them.
    bare = {k: v for k, v in timer.items() if k not in ("title", "purpose")}
    assert units.digest(timer) == units.digest(bare)
    from moxi_memory import settings

    assert "ingest.timer.enabled" in settings.schema().keys


def test_the_index_is_a_declared_rebuildable_store_and_the_session_table_is_kept():
    from moxi.modules import load
    from moxi_memory import index, settings

    stores = load("memory").stores
    entry = stores["index"]
    assert entry["kind"] == "dir" and entry["rebuildable"] is True
    assert settings.cache_dir() / entry["path"] == index.index_dir()
    assert stores["sessions"]["rebuildable"] is False
    ingest_one()
    assert index.db_path(index.current()).parent == index.index_dir()
    assert {p.name for p in settings.cache_dir().iterdir()} == {entry["path"]}


# -- the additions -----------------------------------------------------------------------------

def test_the_additions_let_the_three_commands_run_in_claude_and_opencode():
    got = additions.additions(object())
    assert got == {"tool_permissions": {
        "claude": ("Bash(moxi memory search:*)", "Bash(moxi memory list:*)",
                   "Bash(moxi sessions read:*)"),
        "opencode": ("bash moxi memory search*", "bash moxi memory list*",
                     "bash moxi sessions read*")}}


def test_turns_puts_the_additions_into_a_launch(monkeypatch):
    import moxi_turns as turns

    adds = turns.launch_additions("claude", cwd="/", env={})
    assert "--allowedTools=Bash(moxi memory search:*)" in adds.argv
    assert "--allowedTools=Bash(moxi memory list:*)" in adds.argv
    assert "--allowedTools=Bash(moxi sessions read:*)" in adds.argv
    codex = turns.launch_additions("codex", cwd="/", env={})
    assert not any("moxi memory" in a for a in codex.argv)


def test_a_state_store_that_cant_be_read_is_a_warn_on_the_sessions_row():
    ingest_one()
    path = state.path()
    for suffix in ("-wal", "-shm"):
        if os.path.exists(f"{path}{suffix}"):
            os.remove(f"{path}{suffix}")
    path.write_bytes(b"not a database " * 200)
    rows = by_name()
    assert rows["sessions"].state == "warn"
    assert rows["sessions"].problem in (
        "Memory's session table cannot be opened, so which sessions it knows is unknown",
        "Memory's session table cannot be read, so which sessions it knows is unknown")
    assert rows["sessions"].fix is None
    assert "the check failed" not in rows["sessions"].detail
    assert rows["index"].state == "ok"


# -- the chat recall --------------------------------------------------------------------

def test_the_recall_row_is_off_until_the_chat_recall_is_turned_on():
    row = by_name()["recall"]
    assert row.state == "ok" and "the chat recall is off" in row.detail
    assert doctor.CHAT_ON in row.detail


def test_the_recall_row_warns_with_the_reason_none_can_start(monkeypatch):
    from moxi_memory import recall_chat

    write_config("memory", "[recall.chat]\nenabled = true\n")
    monkeypatch.setattr(recall_chat, "why_not", lambda config: recall_chat.Skip(
        recall_chat.NO_LAUNCHER, "launcher is not installed"))
    row = by_name()["recall"]
    assert row.state == "warn"
    assert row.detail == ("the chat recall is on, but none can start: no-launcher "
                          "(launcher is not installed)")
    assert parts(row) == ("The chat recall is on, but none can start, as the detail says",
                          None, None)
    monkeypatch.setattr(recall_chat, "why_not", lambda config: None)
    row = by_name()["recall"]
    assert row.state == "ok" and recall_chat.PRESET in row.detail


def test_the_recall_row_is_left_out_while_the_config_cant_be_read():
    write_config("memory", "this is = = not toml\n")
    rows = by_name()
    assert "recall" not in rows and rows["config"].state == "fail"
    assert parts(rows["config"]) == ("Memory's settings cannot be read, so memory cannot run "
                                     "as set", "Show memory's settings to find what is wrong, "
                                     "then correct it", "moxi config memory")


def test_a_check_that_raises_is_a_failing_row_that_says_so(monkeypatch):
    def broken():
        raise RuntimeError("it broke")

    monkeypatch.setattr(doctor, "_sessions", broken)
    row = by_name()["sessions"]
    assert row.state == "fail" and row.detail == "the check failed: it broke"
    assert parts(row) == ("This check stopped on an error, so what it looks at is unknown",
                          None, None)


# -- each fault's words --------------------------------------------------------------------

@pytest.mark.parametrize("source", ["/srv/my exports/memory", r"C:\Users\me\my exports"])
def test_a_gone_imported_index_names_the_import_with_its_source_quoted_once(monkeypatch,
                                                                           source):
    from types import SimpleNamespace

    from moxi_memory import search

    scope = SimpleNamespace(imported_from=source, before=None)
    monkeypatch.setattr(search, "missing_index", lambda scope, env=None: (
        "The imported index is gone.", "moxi memory import (by hand)"))
    fault = doctor._missing(scope)
    row = doctor._faults_row("index", "warn", "no index yet", [fault], "")
    assert parts(row) == ("The index imported from an export is gone, so there is nothing to "
                          "search", "Import the export again",
                          pasted_line(["moxi", "memory", "import", source]))
    assert row.fix == f"Import the export again. Run: {row.fix_command}"


@pytest.mark.parametrize(("fix", "wanted"), [
    ("moxi memory ingest", ("No session has been read into the index yet, so there is nothing "
                            "to search", "Start an ingest, which reads what changed into the "
                            "index", "moxi memory ingest")),
    ("moxi doctor memory", ("There is no index yet, and memory cannot read its setup record "
                            "to say why", None, None)),
])
def test_each_case_of_a_missing_index_has_its_own_words(monkeypatch, fix, wanted):
    from types import SimpleNamespace

    from moxi_memory import search, setup

    assert setup.INGEST_LINE == pasted_line(list(doctor.INGEST_COMMAND))
    monkeypatch.setattr(search, "missing_index", lambda scope, env=None: ("said", fix))
    fault = doctor._missing(SimpleNamespace(imported_from=None, before=1.0))
    assert parts(doctor._faults_row("index", "warn", "no index yet", [fault], "")) == wanted


def root_record(path, **kw):
    from moxi_memory import roots

    return roots.Root(path, run_at=1_700_000_000.0, **kw)


#: Each kind of folder the folders row tells apart, with its sentence and words.
ROOT_FAULTS = {
    "archive": (dict(held_in="archive", why="offline", reason="no answer"),
                "An archive folder was not read whole on the last run, so its sessions may be "
                "out of date", doctor.ANSWER_FIX),
    "live": (dict(why="offline", reason="no answer"),
             "A live sessions folder did not answer the last run, so its newest sessions may "
             "be missing", doctor.LIVE_FIX),
    "emptied": (dict(held_in="archive", why="empty", reason="lists nothing"),
                "An archive folder lists nothing, though it held sessions before",
                doctor.EMPTIED_FIX),
    "removed": (dict(in_config=False, answered=True),
                "A folder read before is no longer named in sessions' config, so its sessions "
                "may leave", doctor.REMOVED_FIX),
    "unlisted": (dict(run_at=None),
                 "No walk has listed a sessions folder yet, so its sessions are not in the "
                 "index yet", "Start an ingest, which reads what changed into the index"),
}


def roots_row(monkeypatch, records):
    from moxi_memory import roots, status

    ingest_one()
    monkeypatch.setattr(roots, "read_all", lambda conn: {"claude": records})
    monkeypatch.setattr(status, "against_config", lambda found: found)
    return by_name()["folders"]


@pytest.mark.parametrize("kind", list(ROOT_FAULTS))
def test_each_kind_of_root_fault_has_its_own_sentence_and_words(monkeypatch, kind):
    from moxi_memory import roots

    fields, problem, words = ROOT_FAULTS[kind]
    if fields.get("run_at", 1) is None:
        record = roots.Root("/srv/sessions folder", **fields)
    else:
        record = root_record("/srv/sessions folder", **fields)
    row = roots_row(monkeypatch, [record])
    assert row.state == "warn" and "/srv/sessions folder" in row.detail
    command = "moxi memory ingest" if kind == "unlisted" else None
    assert parts(row) == (problem, words, command)


@pytest.mark.parametrize(("first", "second"), [
    ("archive", "live"), ("emptied", "removed"), ("live", "unlisted"), ("archive", "emptied")])
def test_two_kinds_of_root_fault_give_one_sentence_and_the_words_of_both(monkeypatch, first,
                                                                          second):
    from moxi_memory import roots

    made = []
    for n, kind in enumerate((first, second)):
        fields = ROOT_FAULTS[kind][0]
        make = roots.Root if fields.get("run_at", 1) is None else root_record
        made.append(make(f"/srv/folder {n}", **fields))
    row = roots_row(monkeypatch, made)
    order = [kind for kind in ROOT_FAULTS if kind in (first, second)]
    if order[0] == "unlisted" or order[1] == "unlisted":
        order = ["unlisted"] + [kind for kind in order if kind != "unlisted"]
    words = [ROOT_FAULTS[kind][2] for kind in order]
    if order[0] == "unlisted":
        command = "moxi memory ingest"
    else:
        command = None
        words = [w if w != ROOT_FAULTS["unlisted"][2] else f"{w} (moxi memory ingest)"
                 for w in words]
    assert parts(row) == ("Some sessions folders were not read as set, for the reasons the "
                          "detail gives", ". ".join(words), command)


def test_two_roots_of_one_kind_are_said_together(monkeypatch):
    row = roots_row(monkeypatch, [root_record("/a", held_in="archive", why="offline"),
                                    root_record("/b", held_in="archive", why="offline")])
    assert parts(row) == ("Some archive folders were not read whole on the last run, so their "
                          "sessions may be out of date", doctor.ANSWER_FIX, None)


def test_compressed_rollouts_and_an_unwalked_harness_warn_the_ingest_row(monkeypatch):
    write_config("memory", 'harnesses = ["claude"]\n')
    ingest_one()
    monkeypatch.setattr(ingest, "not_read", lambda conn: 2)
    row = by_name()["ingest"]
    # No ingest reads a compressed rollout: there is nothing to run.
    assert parts(row) == ("Some Codex sessions are not searchable, as Codex compressed them in "
                          "a form sessions cannot read", None, None)
    write_config("memory", 'harnesses = ["claude", "codex"]\n')
    os.makedirs(api.root("codex"), exist_ok=True)
    row = by_name()["ingest"]
    assert row.state == "warn" and "codex: no walk yet" in row.detail
    assert parts(row) == ("Some sessions may be missing from memory, for the reasons the "
                          "detail gives", "Start an ingest, which reads what changed into the "
                          "index", "moxi memory ingest")
    monkeypatch.setattr(ingest, "not_read", lambda conn: 0)
    assert parts(by_name()["ingest"]) == (
        "No walk has read a harness's sessions yet, so its newest may be missing",
        "Start an ingest, which reads what changed into the index", "moxi memory ingest")


def test_the_export_row_tells_its_kinds_apart_and_names_repo_s_install(monkeypatch, tmp_path):
    from moxi_memory import export

    monkeypatch.setattr(links, "repo", lambda: links.Link(links.NONE,
                                                          reason="repo is not installed"))
    project = tmp_path / "a project"
    project.mkdir()
    out = tmp_path / "an export"
    out.mkdir()
    write_config("memory", f'[export.dirs]\n"{project.as_posix()}" = "{out.as_posix()}"\n')
    monkeypatch.setattr(export, "project_root", lambda root: str(project))
    monkeypatch.setattr(export, "_own_checkout", lambda place, root: (False, None))
    monkeypatch.setattr(export, "_push_place", lambda *a, **kw: export._PushPlace())
    row = by_name()["export"]
    assert pasted_line(list(doctor.REPO_INSTALL_COMMAND)) == export.REPO_INSTALL
    assert parts(row) == ("Repo is not linked, so an export writes its files and you commit "
                          "and push them", "Install repo beside memory",
                          "moxi install memory --with repo")
    monkeypatch.setattr(export, "_own_checkout", lambda place, root: (True, None))
    assert parts(by_name()["export"]) == (
        "Some exports cannot go as set, for the reasons the detail gives",
        "Clone the project's private export repo into a folder of its own, and name that "
        "folder in memory's export.dirs. Install repo beside memory (moxi install memory "
        "--with repo)", None)

    def refused(root):
        raise export.Refused("not a project")

    monkeypatch.setattr(export, "project_root", refused)
    monkeypatch.setattr(links, "repo", lambda: links.Link(links.READY, object()))
    assert parts(by_name()["export"]) == (
        "A project of the export settings cannot be exported, as the detail says", None, None)


@pytest.mark.parametrize("lines", [1, 2])
def test_the_export_row_counts_what_git_could_not_say(monkeypatch, tmp_path, lines):
    from moxi_memory import export

    monkeypatch.setattr(links, "repo", lambda: links.Link(links.NONE,
                                                          reason="repo is not installed"))
    project = tmp_path / "a project"
    project.mkdir()
    out = tmp_path / "an export"
    out.mkdir()
    write_config("memory", f'[export.dirs]\n"{project.as_posix()}" = "{out.as_posix()}"\n')
    monkeypatch.setattr(export, "project_root", lambda root: str(project))
    monkeypatch.setattr(export, "_own_checkout", lambda place, root: (False, None))
    unread = tuple(f"git couldn't say thing {n}" for n in range(lines))
    monkeypatch.setattr(export, "_push_place",
                        lambda *a, **kw: export._PushPlace(unread=unread))
    row = by_name()["export"]
    if lines == 1:
        sentence = "Git could not say where an export pushes to, so whether that is safe is " \
                   "unknown"
        words = "Check that origin of the export folder the detail names is not the " \
                "project's own repo before you push"
    else:
        sentence = "Git could not say where some exports push to, so whether that is safe " \
                   "is unknown"
        words = "Check that origin of each export folder the detail names is not the " \
                "project's own repo before you push"
    assert all(line in row.detail for line in unread)
    assert parts(row) == ("Some exports cannot go as set, for the reasons the detail gives",
                          f"{words}. Install repo beside memory (moxi install memory --with "
                          "repo)", None)
    assert doctor._export_fault(doctor._EXPORT_UNREAD, lines) == doctor._Fault(sentence, words)


@pytest.mark.parametrize("kind", ["damaged", "newer", "other"])
def test_a_stopped_ingest_leaves_a_record_with_its_sentence_and_words(monkeypatch, kind):
    import json

    from moxi import doctor as core_doctor

    from moxi_memory import old_sessions

    def run(*args, **kw):
        if kind == "damaged":
            raise old_sessions.PartialDamage(RuntimeError("a page is torn"), None)
        if kind == "newer":
            raise old_sessions.IndexStays("written by memory 9", is_newer=True)
        raise RuntimeError("the disk is full")

    monkeypatch.setattr(ingest, "run", run)
    assert ingest.main(["--walk"]) == 1
    records = json.loads((settings.state_dir() / core_doctor.RECORDS_FILE).read_text())
    entry = records[ingest.RECORD]
    if kind == "damaged":
        assert entry["problem"] == "An ingest stopped, as the index in use is damaged in part"
        assert entry["fix"].startswith("To build it anew from your session files")
        assert "fix_words" not in entry and "fix_command" not in entry
    elif kind == "newer":
        assert entry["problem"] == "An ingest stopped, as a newer memory wrote the index"
        assert (entry["fix_words"], entry["fix_command"]) == ("Update memory",
                                                              ["moxi", "install", "memory"])
    else:
        assert entry["problem"] == ("An ingest stopped before it finished, so recent "
                                    "sessions may not be searchable")
        assert (entry["fix_words"], entry["fix_command"]) == ("Start an ingest again",
                                                              ["moxi", "memory", "ingest"])
        assert entry["text"] == "an ingest (walk) stopped: the disk is full"
