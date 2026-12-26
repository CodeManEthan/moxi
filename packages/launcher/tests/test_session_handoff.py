"""The line about a session, kept at a turn's end from the handoff it wrote
(`listen_handoff.describe`): whose seat is read, which file counts as the session's, each
stop, the line as the file holds it, and what sessions is handed."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import handoffs, listen_handoff, listen_ready, listeners, store

HARNESS = "claude"
FIRST = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
SECOND = "9a8b7c6d-1111-4222-8333-444455556666"
HERE = "1000@1.000000"
ELSEWHERE = "2000@2.000000"
DAY = "2026-10-29"


@dataclass
class Event:
    """A session event as turns hands one to a listener."""

    event: str
    session_id: str | None
    env: dict[str, str] = field(default_factory=dict)
    source: str | None = None
    harness: str = HARNESS
    cwd: str | None = None
    reason: str | None = None
    reply_text: str | None = None


@pytest.fixture(autouse=True)
def alone(monkeypatch):
    """notes not installed, one endpoint that has heard nothing yet, and no parent."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))
    monkeypatch.setattr(listeners, "endpoint_id", lambda: HERE)
    monkeypatch.setattr(listeners, "endpoint_parent", lambda: None)
    reloaded(monkeypatch)


@pytest.fixture
def conn():
    conn = store.connect()
    yield conn
    conn.close()


def launched(conn, request_id="r1", *, session_id=FIRST, name="lead", ago_s=1000.0, **more):
    """A launch made `ago_s` seconds ago, held by this endpoint."""
    fields = {"request_id": request_id, "by": "someone", "harness": HARNESS,
              "target": "slot", "cwd": "/work", "values": {"mode": "interactive"},
              "argv": ["claude"], "env": {}, "posture": "operator", "session_id": session_id,
              "preset_kind": "seat", "preset_name": name, "at": at(ago_s), **more}
    store.insert(conn, **fields)
    store.claim(conn, request_id, harness=fields["harness"], session_id=session_id,
                endpoint=HERE)


def at(ago_s: float) -> str:
    return store.stamp(datetime.fromtimestamp(time.time() - ago_s, timezone.utc))


def write(key="lead", count=1, *, ago_s=0.0, date=DAY, text="where the work is\n",
          handoff_dir=None):
    """A handoff of `key`, last written `ago_s` seconds ago."""
    path = (handoff_dir or handoffs.own_handoffs_dir()) / handoffs.file_name(key, date, count)
    path.write_text(text, encoding="utf-8", newline="")
    written_s = time.time() - ago_s
    os.utime(path, (written_s, written_s))
    return path


def stamped(kind, session_id=FIRST, request_id="r1", **more):
    return Event(kind, session_id, {listeners.REQUEST_ENV: request_id}, **more)


def by_hand(kind, session_id=FIRST, name="planner", **more):
    env = {"PWD": "/work"}
    if name is not None:
        env["MOXI_COMMS_NAME"] = name
    return Event(kind, session_id, env, **more)


def reloaded(monkeypatch) -> None:
    """The plugins were reloaded: a new endpoint, which has heard nothing yet."""
    for name in ("_started", "_returned", "_looked_at"):
        monkeypatch.setattr(listen_handoff, name, {})
    monkeypatch.setattr(listen_handoff, "_forks", set())
    monkeypatch.setattr(listen_handoff, "_fault_logged", False)


def heard(event, *, ago_s: float) -> None:
    """Tell the row of a `ready` or a `load` as if it came `ago_s` seconds ago."""
    assert listen_handoff.describe(event) is None
    session = (event.harness, event.session_id)
    for times in (listen_handoff._started, listen_handoff._returned):
        if session in times:
            times[session] -= ago_s


def looked(event):
    """The handoff the row finds for `event`, or None."""
    found = listen_handoff._new_handoff(event, (event.harness, event.session_id))
    return None if found is None else found.path


# -- a launched session --------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["turn", "gone"])
def test_a_handoff_written_in_the_session_is_its_own_once_for_each_write(conn, kind):
    launched(conn)
    mine = write(ago_s=100)
    assert looked(stamped(kind)) == mine
    assert looked(stamped(kind)) is None
    write(ago_s=50)
    assert looked(stamped(kind)) == mine


def test_a_waiting_handoff_older_than_the_session_is_not_its_own(conn):
    write(ago_s=2000)
    launched(conn)
    assert looked(stamped("turn")) is None


def test_the_newest_handoff_counts_and_not_an_older_one_written_again(conn):
    launched(conn)
    write(count=1, ago_s=10)
    write(count=2, ago_s=2000)
    assert looked(stamped("turn")) is None


@pytest.mark.parametrize("how", ["given", "taken", "shown"])
def test_a_handoff_already_picked_gives_nothing_however_late_its_last_edit(conn, how):
    launched(conn)
    path = write(ago_s=10)
    store.add_pick(conn, str(path), "lead", how)
    assert looked(stamped("turn")) is None


def test_a_pick_of_a_same_named_file_elsewhere_is_another_handoff(
        conn, tmp_path):
    launched(conn)
    path = write(ago_s=10)
    store.add_pick(conn, str(tmp_path / path.name), "lead", "taken")
    assert looked(stamped("turn")) == path


def test_a_cleared_session_leaves_the_handoff_of_the_one_before_it(conn):
    launched(conn)
    write(ago_s=100)
    store.learn_session(conn, "r1", SECOND, "clear", at=at(50))
    assert looked(stamped("turn", SECOND)) is None
    newer = write(count=2, ago_s=10)
    assert looked(stamped("turn", SECOND)) == newer


@pytest.mark.parametrize("source", ["resume", "clear"])
def test_a_session_somebody_returns_to_leaves_the_handoff_written_in_between(conn, source):
    launched(conn)
    write(ago_s=100)
    heard(stamped("ready", source=source), ago_s=50)
    assert looked(stamped("turn")) is None
    newer = write(count=2, ago_s=10)
    assert looked(stamped("turn")) == newer


def test_a_reload_after_a_resume_leaves_the_handoff_written_in_between(conn, monkeypatch):
    launched(conn)
    store.learn_session(conn, "r1", SECOND, "clear", at=at(500))
    write(ago_s=100)
    heard(stamped("ready", source="resume"), ago_s=50)
    assert looked(stamped("turn")) is None
    reloaded(monkeypatch)
    heard(stamped("load"), ago_s=30)
    assert looked(stamped("turn")) is None
    newer = write(count=2, ago_s=10)
    assert looked(stamped("turn")) == newer


def test_a_load_told_after_the_first_ready_does_not_move_the_beginning(conn):
    launched(conn)
    heard(stamped("ready", source="resume"), ago_s=50)
    mine = write(ago_s=10)
    heard(stamped("load"), ago_s=0)
    assert looked(stamped("turn")) == mine


@pytest.mark.parametrize("source", ["startup", "compact"])
def test_a_startup_or_a_compaction_does_not_move_a_launched_sessions_beginning(conn, source):
    launched(conn)
    mine = write(ago_s=100)
    heard(stamped("ready", source=source), ago_s=50)
    assert looked(stamped("turn")) == mine


@pytest.mark.parametrize("fields", [
    {"target": "headless"},
    {"fork_of": "r0"},
    {"preset_kind": "project", "preset_name": "alpha", "project_key": "lead"},
])
def test_a_headless_launch_a_fork_and_a_projects_launch_have_none(conn, fields):
    launched(conn, **fields)
    write(ago_s=10)
    assert looked(stamped("turn")) is None


def test_a_launch_with_a_comms_name_is_read_under_it(conn):
    launched(conn, preset_kind="project", preset_name="alpha", project_key="alpha",
             identity="planner@alpha")
    write("alpha", ago_s=10)
    mine = write("planner", ago_s=10)
    assert looked(stamped("turn")) == mine


def test_a_session_started_from_inside_the_launched_one_has_none(conn, monkeypatch):
    launched(conn)
    write(ago_s=10)
    monkeypatch.setattr(listeners, "endpoint_id", lambda: ELSEWHERE)
    assert looked(stamped("turn", SECOND)) is None
    assert looked(stamped("turn")) is None


def test_an_id_the_launch_was_never_told_stops_and_reads_no_transcript(conn, monkeypatch):
    launched(conn)
    write(ago_s=10)
    monkeypatch.setattr(modules, "load", lambda name, **_: pytest.fail(f"loaded {name}"))
    assert looked(stamped("turn", SECOND)) is None


def test_a_launch_notes_gives_no_notes_dir_has_none(conn, monkeypatch):
    launched(conn)
    write(ago_s=10)
    homeless = SimpleNamespace(state=modules.PRESENT, reason="", api=SimpleNamespace(
        handoffs_dir=lambda path, *, create=False, override=None: None))
    monkeypatch.setattr(modules, "available", lambda name: name == "notes")
    monkeypatch.setattr(modules, "load", lambda name, interface=None: homeless)
    assert looked(stamped("turn")) is None


def no_disk(path, *, create=False, override=None):
    raise OSError("disk gone")


@pytest.mark.parametrize("found, why", [
    ({"state": modules.BROKEN, "reason": "it offers 0", "api": None},
     "notes can't be read (it offers 0)"),
    ({"state": modules.PRESENT, "reason": "", "api": SimpleNamespace(handoffs_dir=no_disk)},
     "OSError: disk gone"),
])
@pytest.mark.parametrize("by", ["launch", "hand"])
def test_notes_that_cannot_be_read_costs_one_log_line(conn, monkeypatch, caplog, found, why,
                                                      by):
    turn = stamped("turn") if by == "launch" else by_hand("turn")
    if by == "launch":
        launched(conn)
    else:
        heard(by_hand("ready", source="startup"), ago_s=50)
    real_available, real_load = modules.available, modules.load
    monkeypatch.setattr(modules, "available",
                        lambda name: name == "notes" or real_available(name))
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: (
        SimpleNamespace(**found) if name == "notes" else real_load(name, interface=interface)))
    for _ in range(3):
        assert listen_handoff.describe(turn) is None
    assert [r.getMessage() for r in caplog.records] == [
        f"no line kept from the handoff of claude session {FIRST}: {why}"]


# -- two seats, one file name --------------------------------------------------------------


def both_seats_looked(conn, *, lead_2_launched: bool):
    """What seat `lead`, launched, and seat `lead-2`, launched or started by hand, find at
    a turn's end."""
    launched(conn, "r1", session_id=FIRST, name="lead")
    if lead_2_launched:
        launched(conn, "r2", session_id=SECOND, name="lead-2")
        turn = stamped("turn", SECOND, "r2")
    else:
        heard(by_hand("ready", SECOND, "lead-2", source="startup"), ago_s=1000)
        turn = by_hand("turn", SECOND, "lead-2")
    return looked(stamped("turn", FIRST, "r1")), looked(turn)


def test_a_counted_name_without_the_plain_one_is_a_launched_counted_seats(conn):
    lead_before = write("lead", ago_s=200, date="2026-10-28")
    shared = write("lead-2", ago_s=10)
    assert shared.name == handoffs.file_name("lead", DAY, 2)
    assert both_seats_looked(conn, lead_2_launched=True) == (lead_before, shared)


def test_a_counted_name_without_the_plain_one_is_both_seats_while_only_one_is_known(conn):
    # A `lead-2` only ever started by hand looks the same as `lead` numbering its own.
    write("lead", ago_s=200, date="2026-10-28")
    shared = write("lead-2", ago_s=10)
    assert both_seats_looked(conn, lead_2_launched=False) == (shared, shared)


def test_a_seat_that_counts_on_with_no_plain_name_gives_its_line(conn, saved):
    launched(conn, name="keeper")
    write("keeper", 60, ago_s=100, date="2026-10-28", text=about("sixty"))
    write("keeper", 61, ago_s=10, text=about(LINE))
    listen_handoff.describe(stamped("turn"))
    assert saved == [(HARNESS, FIRST, LINE)]


def test_a_running_count_that_names_a_launched_seat_is_that_seats_alone(conn, saved):
    launched(conn, "r1", session_id=FIRST, name="keeper")
    launched(conn, "r2", session_id=SECOND, name="keeper-61")
    write("keeper", 61, ago_s=10, text=about(LINE))
    listen_handoff.describe(stamped("turn", FIRST, "r1"))
    listen_handoff.describe(stamped("turn", SECOND, "r2"))
    assert saved == [(HARNESS, SECOND, LINE)]


@pytest.mark.parametrize("known_by", ["launch", "taken"])
def test_a_counted_name_beside_the_plain_one_is_neithers_when_both_are_seats(
        conn, tmp_path, known_by):
    lead_own = write("lead", ago_s=100)
    lead_2_before = write("lead-2", ago_s=200, date="2026-10-28")
    write("lead-2", ago_s=10)
    if known_by == "taken":
        store.add_pick(conn, str(tmp_path / "2026-10-01-lead-2.md"), "lead-2", "taken")
    assert both_seats_looked(conn, lead_2_launched=known_by == "launch") \
        == (lead_own, lead_2_before)


def test_a_counted_name_beside_the_plain_one_is_the_plain_seats_when_only_it_is_known(conn):
    write("lead", ago_s=100)
    second = write("lead", 2, ago_s=10)
    assert both_seats_looked(conn, lead_2_launched=False) == (second, None)


def test_a_numbered_seats_own_second_handoff_is_its_own(conn):
    launched(conn, name="lead-2")
    write("lead-2", ago_s=100)
    second = write("lead-2", 2, ago_s=10)
    assert looked(stamped("turn")) == second


# -- a session started by hand -------------------------------------------------------------


@pytest.mark.parametrize("source", ["startup", "resume", "clear"])
def test_a_session_started_by_hand_begins_at_the_ready_this_endpoint_heard(source):
    heard(by_hand("ready", source=source), ago_s=50)
    write("planner", ago_s=100)
    assert looked(by_hand("turn")) is None
    mine = write("planner", 2, ago_s=10)
    assert looked(by_hand("turn")) == mine


def test_a_session_by_hand_this_endpoint_heard_no_start_of_has_none():
    write("planner", ago_s=10)
    assert looked(by_hand("turn")) is None
    heard(by_hand("ready", source="compact"), ago_s=50)
    heard(by_hand("ready", source="fork"), ago_s=50)
    assert looked(by_hand("turn")) is None


def test_a_session_by_hand_gives_a_handoff_written_after_a_reload(monkeypatch):
    heard(by_hand("ready", source="startup"), ago_s=100)
    write("planner", ago_s=50)
    reloaded(monkeypatch)
    heard(by_hand("load"), ago_s=30)
    assert looked(by_hand("turn")) is None
    mine = write("planner", 2, ago_s=10)
    assert looked(by_hand("turn")) == mine


@pytest.mark.parametrize("kinds", [("load", "ready"), ("ready", "load")])
def test_a_fork_by_hand_has_none_until_somebody_returns_to_it(kinds):
    for kind in kinds:
        heard(by_hand(kind, source="fork" if kind == "ready" else None), ago_s=50)
    write("planner", ago_s=30)
    assert looked(by_hand("turn")) is None
    heard(by_hand("ready", source="resume"), ago_s=20)
    mine = write("planner", 2, ago_s=10)
    assert looked(by_hand("turn")) == mine


def test_a_session_by_hand_with_no_name_has_none():
    heard(by_hand("ready", name=None, source="startup"), ago_s=50)
    write("planner", ago_s=10)
    assert looked(by_hand("turn", name=None)) is None


# -- what a turn's end costs ---------------------------------------------------------------


def test_a_turns_end_with_no_new_handoff_loads_nothing_opens_none_and_writes_nothing(
        conn, monkeypatch):
    launched(conn)
    path = write(ago_s=2000)
    listen_ready.observe(stamped("ready", source="startup"))
    before = conn.execute("PRAGMA data_version").fetchone()
    monkeypatch.setattr(modules, "load", lambda name, **_: pytest.fail(f"loaded {name}"))
    monkeypatch.setattr(store, "_writing", lambda conn: pytest.fail("wrote the launch log"))
    real_open = open

    def opened(file, *args, **kwargs):
        assert os.fspath(file) != str(path), "opened a handoff"
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr("builtins.open", opened)
    monkeypatch.setattr("io.open", opened)
    listen_handoff.describe(stamped("turn"))
    listen_handoff.describe(stamped("gone"))
    assert conn.execute("PRAGMA data_version").fetchone() == before


def test_with_no_launch_log_none_is_made():
    listen_handoff.describe(stamped("turn"))
    heard(by_hand("ready", source="startup"), ago_s=50)
    listen_handoff.describe(by_hand("turn"))
    assert not store.path().exists()


def test_a_look_that_fails_raises_nothing_and_is_logged_once(conn, monkeypatch, caplog):
    launched(conn)

    def broken(*args, **kwargs):
        raise OSError("the words of a fault")

    monkeypatch.setattr(handoffs, "handoffs", broken)
    for _ in range(3):
        assert listen_handoff.describe(stamped("turn")) is None
    assert [r.getMessage() for r in caplog.records] == [
        f"no line kept from the handoff of claude session {FIRST}: OSError"]


def test_an_event_with_no_session_id_is_passed_over():
    for kind in ("ready", "turn", "gone"):
        assert listen_handoff.describe(stamped(kind, None, source="startup")) is None
    assert listen_handoff._started == {}


# -- the line in the file ------------------------------------------------------------------

LINE = "Moved the checkout form; tests pass."


@pytest.mark.parametrize("line", [
    f"About this session: {LINE}",
    f"about THIS session:{LINE}",
    f"  About this session : {LINE}  ",
    f"# About this session: {LINE}",
    f"## About this session: {LINE} ##",
    f"- About this session: {LINE}",
    f"* About this session: {LINE}",
    f"1. About this session: {LINE}",
    f"> About this session: {LINE}",
    f"**About this session:** {LINE}",
    f"**About this session**: {LINE}",
    f"__About this session:__ {LINE}",
    f"**About this session: {LINE}**",
    f"> - **About this session:** {LINE}",
    f"## **About this session: {LINE}** ##",
])
def test_the_line_is_found_after_any_marks_and_loses_the_ones_that_close(line):
    path = write(text=f"# lead handoff\n{line}\n\nWhere the work is.\n")
    assert handoffs.about_session(path).strip() == LINE


@pytest.mark.parametrize("line, text", [
    ("About this session: renamed `a_b` to **b**", "renamed `a_b` to **b**"),
    ("**About this session:** renamed it to **b**", "renamed it to **b**"),
    ("# About this session: ported it to C#", "ported it to C#"),
    ("About this session: one: two", "one: two"),
])
def test_marks_that_belong_to_the_text_stay(line, text):
    assert handoffs.about_session(write(text=line)).strip() == text


@pytest.mark.parametrize("ending", ["\r\n", "\r", "\n"])
def test_the_line_ends_at_any_systems_line_end(ending):
    path = write()
    path.write_bytes(ending.join(["\ufeff# lead", f"About this session: {LINE}", "More."])
                     .encode("utf-8"))
    assert handoffs.about_session(path) == f" {LINE}"


def test_a_byte_order_mark_before_the_line_is_passed_over():
    path = write()
    path.write_bytes(f"\ufeffAbout this session: {LINE}".encode("utf-8"))
    assert handoffs.about_session(path) == f" {LINE}"


def test_the_first_such_line_counts():
    path = write(text=f"About this session: {LINE}\nAbout this session: another\n")
    assert handoffs.about_session(path) == f" {LINE}"


@pytest.mark.parametrize("text", [
    "", "# lead handoff\n\nWhere the work is.\n", "What I know about this session: much\n",
    "About this session\nit went well\n", "About these sessions: many\n",
])
def test_a_handoff_without_the_line_gives_no_text(text):
    assert handoffs.about_session(write(text=text)) == ""


OTHERS = "About this session: another session's"


@pytest.mark.parametrize("block", [
    f"```\n{OTHERS}\n```",
    f"~~~\n{OTHERS}\n~~~",
    f"```markdown\n# lead handoff\n{OTHERS}\n```",
    f"   `````\n{OTHERS}\n```\n{OTHERS}\n~~~~~\n{OTHERS}\n  ``````  ",
    f"~~~ `md`\n{OTHERS}\n~~~ md\n{OTHERS}\n    ~~~\n{OTHERS}\n~~~",
    f"- ```\n  {OTHERS}\n  ```",
    f"12. ~~~sh\n    {OTHERS}\n\n    ~~~",
    f"  - * ```\n      {OTHERS}\n      ```",
    f"```\n\t```\n{OTHERS}\n```",
    f"```\n\u00a0```\n{OTHERS}\n```",
    f"- ```\n\t{OTHERS}\n  ```",
    f"-\t```\n\t{OTHERS}\n\t```",
])
def test_a_line_inside_a_fenced_block_does_not_count(block):
    assert handoffs.about_session(write(text=f"# lead\n{block}\nThe work.\n")) == ""
    after = write(text=f"# lead\n{block}\nAbout this session: {LINE}\n")
    assert handoffs.about_session(after) == f" {LINE}"


def test_a_fence_never_closed_runs_to_the_end():
    path = write(text=f"# lead\n```\n{OTHERS}\n\nAbout this session: {LINE}\n")
    assert handoffs.about_session(path) == ""


@pytest.mark.parametrize("before", ["``` one `line` of code ```", "    ```", "``", "~~ ~"])
def test_what_opens_no_fenced_block_hides_nothing(before):
    path = write(text=f"{before}\nAbout this session: {LINE}\n")
    assert handoffs.about_session(path) == f" {LINE}"


def test_a_block_opened_in_a_list_item_ends_with_the_item():
    path = write(text=f"- ```\n  {OTHERS}\n\nAbout this session: {LINE}\n")
    assert handoffs.about_session(path) == f" {LINE}"


def test_an_indented_line_still_counts():
    path = write(text=f"# lead\n\n      About this session: {LINE}\n")
    assert handoffs.about_session(path) == f" {LINE}"


def test_only_the_start_of_a_long_handoff_is_read():
    line = f"About this session: {LINE}\n"
    room = handoffs.ABOUT_READ_BYTES - len(line)
    assert handoffs.about_session(write(text="x" * (room - 1) + "\n" + line + "more")) \
        == f" {LINE}"
    cut_off = write(text="x" * room + "\n" + line + "more")
    assert handoffs.about_session(cut_off) == ""
    assert handoffs.about_session(write(text="About this session: " + "x" * 70000)) == ""


def test_a_long_line_of_marks_is_passed_over_quickly():
    text = "- " * 10000 + "\n" + " " * 20000 + "\n" + "1" * 20000 + "\n"
    started = time.monotonic()
    assert handoffs.about_session(write(text=text)) == ""
    assert time.monotonic() - started < 5


# -- what sessions is handed ---------------------------------------------------------------


@pytest.fixture
def saved(monkeypatch):
    """sessions at `save_description`'s interface, as a stand-in that keeps the calls."""
    calls = []

    def save_description(harness, session_id, text):
        calls.append((harness, session_id, text.strip()))
        return calls.answer

    calls = type("Calls", (list,), {"answer": True})()
    stand_in(monkeypatch, state=modules.PRESENT, ok=True, reason="",
             api=SimpleNamespace(save_description=save_description))
    return calls


def stand_in(monkeypatch, **found):
    """`modules.load` finds `found` for sessions at the interface the row asks for."""
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: (
        SimpleNamespace(**found) if name == "sessions" and interface == 22
        else real(name, interface=interface)))


def about(text: str) -> str:
    return f"# lead handoff\nAbout this session: {text}\n\nWhere the work is.\n"


def test_sessions_keeps_the_line_for_the_session_that_wrote_the_handoff(conn):
    api = modules.load("sessions", interface=listen_handoff.SESSIONS_INTERFACE).api
    launched(conn)
    write(ago_s=100, text=about(LINE))
    assert listen_handoff.describe(stamped("turn")) is None
    store.learn_session(conn, "r1", SECOND, "clear", at=at(50))
    listen_handoff.describe(stamped("turn", SECOND))
    keys = [(HARNESS, FIRST), (HARNESS, SECOND)]
    assert api.descriptions(keys, timeout_s=30.0) == {(HARNESS, FIRST): LINE}


def test_a_changed_line_replaces_the_one_before_it_at_the_next_turns_end(conn, saved):
    launched(conn)
    write(ago_s=100, text=about("one"))
    listen_handoff.describe(stamped("turn"))
    listen_handoff.describe(stamped("turn"))
    write(ago_s=50, text=about("two"))
    listen_handoff.describe(stamped("turn"))
    listen_handoff.describe(stamped("gone"))
    assert saved == [(HARNESS, FIRST, "one"), (HARNESS, FIRST, "two")]


def test_a_session_by_hand_gives_its_line_too(saved):
    heard(by_hand("ready", source="startup"), ago_s=50)
    write("planner", ago_s=10, text=about(LINE))
    listen_handoff.describe(by_hand("turn"))
    assert saved == [(HARNESS, FIRST, LINE)]


@pytest.mark.parametrize("text", ["# lead handoff\n\nWhere the work is.\n", about("  ")])
def test_a_handoff_with_no_line_or_a_blank_one_never_reaches_sessions(conn, monkeypatch,
                                                                      text):
    launched(conn)
    write(ago_s=10, text=text)
    monkeypatch.setattr(modules, "load", lambda name, **_: pytest.fail(f"loaded {name}"))
    listen_handoff.describe(stamped("turn"))


def test_the_handoff_the_launcher_writes_for_a_stopped_session_has_no_line(tmp_path):
    path = handoffs.write_pointer_handoff(tmp_path, "lead", FIRST, began_at=at(100),
                                          stopped_at=at(10), sessions_installed=True)
    assert handoffs.about_session(path) == ""


@pytest.mark.parametrize("found, lines", [
    ({"state": modules.ABSENT, "ok": False, "api": None, "reason": "not installed"}, []),
    ({"state": modules.BROKEN, "ok": False, "api": None, "reason": "it offers 21"},
     [f"no line kept from the handoff of claude session {FIRST}: it offers 21"]),
])
def test_without_sessions_or_with_an_older_one_nothing_is_kept_and_no_turn_fails(
        conn, monkeypatch, caplog, found, lines):
    launched(conn)
    stand_in(monkeypatch, **found)
    for ago_s in (30, 20, 10):
        write(ago_s=ago_s, text=about(LINE))
        assert listen_handoff.describe(stamped("turn")) is None
    assert [r.getMessage() for r in caplog.records] == lines


def test_a_line_sessions_does_not_keep_is_not_handed_over_again(conn, saved, caplog):
    launched(conn)
    saved.answer = False
    write(ago_s=10, text=about(LINE))
    listen_handoff.describe(stamped("turn"))
    listen_handoff.describe(stamped("turn"))
    assert saved == [(HARNESS, FIRST, LINE)]
    assert caplog.records == []


def test_a_fault_in_sessions_is_logged_without_the_text(conn, monkeypatch, caplog):
    def save_description(harness, session_id, text):
        raise RuntimeError(text)

    launched(conn)
    stand_in(monkeypatch, state=modules.PRESENT, ok=True, reason="",
             api=SimpleNamespace(save_description=save_description))
    write(ago_s=10, text=about(LINE))
    assert listen_handoff.describe(stamped("turn")) is None
    assert [r.getMessage() for r in caplog.records] == [
        f"no line kept from the handoff of claude session {FIRST}: RuntimeError"]


def test_a_slow_save_holds_up_neither_the_turn_nor_the_other_rows(conn, monkeypatch):
    turns = pytest.importorskip("moxi_turns.listeners")
    entered, release, order = threading.Event(), threading.Event(), []

    def save_description(harness, session_id, text):
        entered.set()
        assert release.wait(30)
        order.append(text.strip())
        return True

    launched(conn)
    stand_in(monkeypatch, state=modules.PRESENT, ok=True, reason="",
             api=SimpleNamespace(save_description=save_description))
    rows = turns.Registry(listeners=tuple(
        turns.Listener("launcher", frozenset(events), target)
        for events, target, *_ in listeners.LISTENERS
        if target.startswith("moxi_launcher.listen_handoff:")), order=("launcher",))
    before = set(threading.enumerate())
    try:
        write(ago_s=100, text=about("one"))
        assert turns.ask(rows, stamped("turn"), 30.0) is None
        assert entered.wait(30)
        # The turn's end has returned with the save still running. A stop and a start are
        # answered beside it, and the next turn's end returns at once as well.
        turns.ask(rows, stamped("stop"), 30.0)
        assert listen_handoff.answer(stamped("start", source="startup")) is not None
        write(ago_s=50, text=about("two"))
        assert turns.ask(rows, stamped("turn"), 30.0) is None
        assert order == []
    finally:
        release.set()
        for thread in set(threading.enumerate()) - before:
            thread.join(30)
    assert order == ["one", "two"]
