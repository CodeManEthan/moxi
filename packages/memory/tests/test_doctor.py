"""The doctor's rows, the announcement, and the additions contribution."""

import os

import pytest
from moxi import modules
from moxi.doctor import Row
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
    assert rows["index"].fix == rows["ingest"].fix == "moxi install memory --setup-only"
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
    assert row.fix == "moxi memory reindex"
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
    assert row.fix == "moxi memory reindex"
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
    assert row.fix == "moxi memory ingest"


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
    assert row.fix == "moxi config set memory redact.sets --remove no-such-set"
    assert "credentials" in row.detail.split("Secrets' sets:")[1]
    write_config("memory", '[redact]\nsets = ["no-such-set"]\n')
    assert by_name()["sets"].fix == "moxi config unset memory redact.sets"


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
    assert row.fix == "moxi config set turns start.order --add memory"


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
    assert row.fix == "moxi install memory"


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


def test_the_retention_row_is_sessions_brief_and_warns_where_sessions_does():
    path = os.path.join(os.environ["CODEX_HOME"], "config.toml")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write("[features]\nlocal_thread_store_compression = true\n")
    row = by_name()["retention"]
    assert row.state == "warn"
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
    assert row.fix == "moxi install sessions; moxi install memory --setup-only"
    ingest_one()
    row = by_name()["ingest"]
    assert row.state == "warn" and row.fix == "moxi install sessions"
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
    assert module.TIMERS["ingest"] == {
        "command": "moxi-memory-ingest", "args": ["--walk"], "every": "1h",
        "switch": "ingest.timer.enabled",
        "doc": "read the transcripts that changed since the last walk (sessions that "
               "run no hooks, such as Claude Desktop's Cowork sessions, are searched "
               "only after a walk)"}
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
    monkeypatch.setattr(recall_chat, "why_not", lambda config: None)
    row = by_name()["recall"]
    assert row.state == "ok" and recall_chat.PRESET in row.detail


def test_the_recall_row_is_left_out_while_the_config_cant_be_read():
    write_config("memory", "this is = = not toml\n")
    rows = by_name()
    assert "recall" not in rows and rows["config"].state == "fail"
