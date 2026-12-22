"""The chat's address: `chat-address.json`, written by startup's session hand-off through
comms' provider, its lock, the ring state it leaves alone, the note and the status row."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from moxi import modules

from conftest import write_config

from moxi_comms import connector, ring
from moxi_comms import chat_address as address

ME = "claude-app"
OTHER = "claude-call"
T0 = 1_800_000_000.0
A = "session_" + "a1" * 12
A_CSE = "cse_" + "a1" * 12
B = "session_" + "b2" * 12
C = "session_" + "c3" * 12


#: The names the calls here act for: `ME` first, so its file is `chat-address.json`.
NAMES = (ME, OTHER)


def record(session, t, identity=ME, names=NAMES):
    address.record_session(identity, session, names=names, clock=lambda: t)


def read(name=ME):
    return address.read(name=name, names=NAMES)


def update(fn, name=ME):
    return address.update(fn, name=name, names=NAMES)


def path_of(name=ME):
    return address.address_path(name=name, names=NAMES)


def status_rows(name=ME, names=NAMES):
    return address.status_rows(name, names=names)


def ring_state(doc):
    return {k: v for k, v in doc.items() if k not in address.ADDRESS_FIELDS}


# --------------------------------------------------------------------------- the file

def test_the_first_call_writes_the_address_and_an_empty_ring_state():
    record(A, T0)
    doc = read()
    assert path_of().name == "chat-address.json"
    assert (doc["identity"], doc["session"], doc["stale"]) == (ME, A, None)
    assert doc["at"] == doc["changed_at"] == address.stamp(T0)
    assert ring_state(doc) == address.RING_DEFAULTS


def test_the_newest_call_wins_and_a_new_session_sets_changed_at():
    record(A, T0)
    record(B, T0 + 60)
    doc = read()
    assert doc["session"] == B
    assert doc["at"] == doc["changed_at"] == address.stamp(T0 + 60)


def test_the_same_session_in_its_other_form_refreshes_keeps_the_form_and_clears_stale():
    record(A, T0)
    update(lambda old: {**old, "stale": {"at": address.stamp(T0 + 5),
                                                  "reason": "Session not found"}})
    record(A_CSE, T0 + 60)
    doc = read()
    assert doc["session"] == A_CSE
    assert doc["at"] == address.stamp(T0 + 60)
    assert doc["changed_at"] == address.stamp(T0)
    assert doc["stale"] is None
    assert address.same_session(A, A_CSE) and not address.same_session(A, B)


def test_a_new_session_changes_no_part_of_the_ring_state_an_open_attempt_included():
    record(A, T0)
    ring = {"messages": {"101": {"state": "open", "tries": 1, "seq": 7},
                         "99": {"state": "done", "tries": 0, "seq": 6}},
            "floor": 50, "seq": 7, "fails": 1,
            "attempt": {"seq": 7, "by": "link", "session": A, "at": address.stamp(T0 + 1)},
            "next_ring_at": address.stamp(T0 + 120), "last_at": address.stamp(T0 - 60)}
    update(lambda old: {**old, **ring})
    record(B, T0 + 30)
    doc = read()
    assert doc["session"] == B
    assert ring_state(doc) == ring


def test_another_identitys_file_is_written_for_this_identity():
    # The file a connector started as another-app wrote, read after a start as ME.
    record(A, T0, identity="another-app", names=("another-app",))
    assert status_rows(names=(ME,))[0][2].startswith(f"none recorded for {ME}")
    record(A, T0 + 60, names=(ME,))
    doc = read()
    assert doc["identity"] == ME
    assert doc["changed_at"] == address.stamp(T0 + 60)


def test_an_unreadable_file_is_written_afresh():
    path = path_of()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[not an object", encoding="utf-8")
    assert read() is None
    record(A, T0)
    assert read()["session"] == A


_WRITER = """
import sys
from moxi_comms import chat_address as address

def bump(old):
    doc = dict(old or address.RING_DEFAULTS)
    doc["seq"] = doc.get("seq", 0) + 1
    doc["by_" + sys.argv[1]] = doc.get("by_" + sys.argv[1], 0) + 1
    return doc

for _ in range(int(sys.argv[2])):
    address.update(bump, name="claude-app", names=("claude-app",))
    address.record_session("claude-app", sys.argv[3], names=("claude-app",))
"""


def test_two_writers_under_the_lock_leave_one_whole_file():
    rounds = 40
    procs = [subprocess.Popen([sys.executable, "-c", _WRITER, tag, str(rounds), session],
                              env=dict(os.environ))
             for tag, session in (("one", A), ("two", B))]
    for proc in procs:
        assert proc.wait(timeout=60) == 0
    doc = json.loads(path_of().read_text(encoding="utf-8"))
    # Every read-change-write of both processes landed: none was lost to the other's.
    assert doc["seq"] == 2 * rounds
    assert (doc["by_one"], doc["by_two"]) == (rounds, rounds)
    assert doc["session"] in (A, B) and doc["identity"] == ME


def test_a_second_names_file_is_kept_apart_under_chat_addresses():
    record(A, T0)
    record(B, T0, identity=OTHER)
    assert path_of().name == "chat-address.json"
    other_path = path_of(OTHER)
    assert other_path.parent.name == "chat-addresses"
    assert other_path.name == "claude-call.json"
    assert read()["session"] == A and read(OTHER)["session"] == B
    assert read()["session"] == A
    # A stale mark and a ring-state write on one name touch no other name's file.
    update(lambda old: {**old, "stale": {"at": address.stamp(T0 + 5),
                                                  "reason": "Session not found"}},
           OTHER)
    assert read(OTHER)["stale"] is not None
    assert read()["stale"] is None
    [mine] = status_rows()
    [other] = status_rows(OTHER)
    assert mine[0] == "chat address" and other[0] == "chat address: claude-call"
    assert other[1] == "warn"


def test_a_name_not_in_names_gets_no_path_and_nothing_is_made():
    state = path_of().parent
    for call in (lambda: address.address_path(name="carol-app", names=(ME,)),
                 lambda: address.read(name="carol-app", names=(ME,)),
                 lambda: address.update(lambda old: {}, name="carol-app", names=(ME,)),
                 lambda: address.record_session("carol-app", A, names=(ME,)),
                 lambda: address.status_rows("carol-app", names=(ME,))):
        with pytest.raises(address.NotListed, match="carol-app isn't a name"):
            call()
    assert not (state / address.ADDRESSES_DIR).exists()
    assert not path_of().exists()


def test_the_first_of_names_has_chat_address_json_whatever_the_config_says():
    # Nothing here reads the config: an identity it names, or a config that can't be
    # read, moves no name's file.
    write_config(None, '[connector]\nidentity = "carol-app"\nwait_max_s = 0\n')
    names = ("bob-app",)
    assert address.address_path(name="bob-app", names=names).name == "chat-address.json"
    address.record_session("bob-app", A, names=names)
    assert address.read(name="bob-app", names=names)["session"] == A
    assert not (path_of().parent / address.ADDRESSES_DIR).exists()


# --------------------------------------------------------------------------- the wake state

ENDED = {"works": address.ACCEPTED, "gone": address.GONE, "bad": address.BAD,
         "no-start": address.NO_START}


def after(*steps, doc=None, t=T0):
    """The fields after `steps`, a minute apart: an id is startup giving it, a pair is a
    ring to an id ending that way, a bool is a look that found the command or didn't."""
    for n, step in enumerate(steps):
        now = t + 60 * n
        if isinstance(step, str):
            doc = address.with_session(doc, ME, step, now)
        elif isinstance(step, bool):
            address.command_seen(doc, ME, now, found=step)
        else:
            address.ended(doc, step[0], ENDED[step[1]], now, "archived")
    return doc


def state(doc):
    return address.wake_state(doc, ME)


OK_A, BAD_A, GONE_A, DEAD_A = (A, "works"), (A, "bad"), (A, "gone"), (A, "no-start")
OK_B, BAD_B, GONE_B = (B, "works"), (B, "bad"), (B, "gone")
WORKING = (A, OK_A)


@pytest.mark.parametrize(("steps", "word", "session"), [
    # startup's id, and a ring's first end
    ((A,), "untried", A),
    ((A, OK_A), "works", A),
    ((A, BAD_A), "failing", A),
    ((A, GONE_A), "stale", A),
    ((A, DEAD_A), "no-command", A),
    ((A, False), "no-command", A),
    # an id that has worked takes three ends in a row
    ((*WORKING, BAD_A), "works", A),
    ((*WORKING, BAD_A, BAD_A), "works", A),
    ((*WORKING, BAD_A, BAD_A, BAD_A), "failing", A),
    ((*WORKING, BAD_A, BAD_A, OK_A, BAD_A, BAD_A), "works", A),
    ((*WORKING, GONE_A), "stale", A),
    ((*WORKING, DEAD_A), "no-command", A),
    # out of each state
    ((A, BAD_A, BAD_A), "failing", A),
    ((A, BAD_A, OK_A), "works", A),
    ((A, BAD_A, GONE_A), "stale", A),
    ((A, GONE_A, A), "untried", A),
    ((A, GONE_A, A, OK_A), "works", A),
    ((A, GONE_A, B), "untried", B),
    ((A, BAD_A, A), "untried", A),
    ((A, DEAD_A, OK_A), "works", A),
    ((A, DEAD_A, BAD_A), "failing", A),
    ((*WORKING, DEAD_A, BAD_A), "works", A),
    ((A, False, True), "untried", A),
    ((*WORKING, False, False, True), "works", A),
    ((A, BAD_A, False, True), "failing", A),
    ((A, DEAD_A, True), "no-command", A),          # found, but it still can't start
    ((A, GONE_A, False), "stale", A),              # the chat can repair a stale one
    ((A, False, A), "no-command", A),              # and an id repairs no command
    # an id that works is kept beside a new one
    ((*WORKING, B), "untried", B),
    ((*WORKING, B, OK_B), "works", B),
    ((*WORKING, B, GONE_B), "fell-back", A),
    ((*WORKING, B, BAD_B), "failing", B),
    ((*WORKING, B, BAD_B, GONE_B), "fell-back", A),
    ((*WORKING, B, A), "works", A),
    ((*WORKING, B, C, (C, "gone")), "fell-back", A),
    ((*WORKING, B, OK_B, GONE_B), "stale", B),     # an accepted id is the only one
    ((*WORKING, False, B, GONE_B), "fell-back", A),
    ((A, BAD_A, B, GONE_B), "stale", B),           # one that doesn't work isn't kept
    # the kept id back: the first accepted ring ends it, one return per id given
    ((*WORKING, B, GONE_B, OK_A), "works", A),
    ((*WORKING, B, GONE_B, GONE_A), "stale", A),
    ((*WORKING, B, GONE_B, BAD_A, BAD_A), "fell-back", A),
    ((*WORKING, B, GONE_B, BAD_A, BAD_A, BAD_A), "failing", A),
    ((*WORKING, B, GONE_B, A), "works", A),
    ((*WORKING, B, GONE_B, B), "untried", B),
    # a ring to an id startup has replaced changes nothing, but for the kept one
    ((A, B, OK_A), "untried", B),
    ((A, B, BAD_A), "untried", B),
    ((A, B, GONE_A), "untried", B),
    ((A, B, DEAD_A), "untried", B),
    ((*WORKING, B, GONE_A, GONE_B), "stale", B),
    ((*WORKING, B, BAD_A, GONE_B), "fell-back", A),
    ((*WORKING, BAD_A, BAD_A, B, BAD_A, GONE_B), "stale", B),
    ((*WORKING, BAD_A, BAD_A, B, OK_A, BAD_A, GONE_B), "fell-back", A),
])
def test_each_way_from_one_wake_state_to_another(steps, word, session):
    doc = after(*steps)
    assert (state(doc), doc["session"]) == (word, session)
    assert state(doc) in {*address.CANT_WAKE, "works", "untried", "fell-back"}


def test_a_missing_address_and_a_file_from_before_the_state():
    assert state(None) == state({}) == "missing"
    other = address.with_session(None, "another-app", A, T0)
    assert state(other) == "missing"
    assert not address.command_seen(other, ME, T0, found=False)
    old = {"identity": ME, "session": A, "at": "x", "changed_at": "x", "stale": None,
           **address.RING_DEFAULTS}
    assert state(old) == "works"
    assert state(after(BAD_A, BAD_A, doc=dict(old))) == "works"
    assert state(after(B, GONE_B, doc=dict(old))) == "fell-back"
    gone = {**old, "stale": {"at": "x", "reason": "archived"}}
    assert state(gone) == "stale"
    assert state(after(B, GONE_B, doc=dict(gone))) == "stale"


def test_another_identitys_state_is_not_taken_over():
    doc = address.with_session(after(*WORKING, B, GONE_B), "another-app", C, T0)
    assert (doc["wake"], doc["kept"], doc["refused"], doc["alert"]) == (
        "untried", None, None, None)


def test_the_last_refused_id_is_remembered_until_it_works():
    doc = after(*WORKING, B, GONE_B)
    assert address.same_session(doc["refused"]["session"], B)
    doc = after(B, OK_B, doc=doc)
    assert state(doc) == "works" and doc["refused"] is None


@pytest.mark.parametrize(("steps", "alerts"), [
    ((A,), []),
    (WORKING, []),
    ((*WORKING, BAD_A, BAD_A, BAD_A, BAD_A), ["failing"]),
    ((A, BAD_A, GONE_A), ["failing"]),                       # one time, one alert
    ((A, GONE_A, A, GONE_A), ["stale"]),                     # the same id is no new one
    ((A, GONE_A, B, GONE_B), ["stale", "stale"]),
    ((A, BAD_A, OK_A, GONE_A), ["failing", "stale"]),
    ((*WORKING, B, GONE_B, OK_A), ["fell-back"]),
    ((*WORKING, False, False, True, False), ["no-command", "no-command"]),
    ((A, DEAD_A, DEAD_A), ["no-command"]),
    # another kind of trouble is told too, each kind once until the address works
    ((*WORKING, B, GONE_B, GONE_A), ["fell-back", "stale"]),
    ((*WORKING, B, GONE_B, False), ["fell-back", "no-command"]),
    ((A, False, True, GONE_A), ["no-command", "stale"]),
    ((A, DEAD_A, BAD_A, DEAD_A, BAD_A, GONE_A), ["no-command", "failing"]),
])
def test_each_time_owes_one_alert_for_each_kind_of_trouble(steps, alerts):
    doc, owed = None, []
    for n, step in enumerate(steps):
        doc = after(step, doc=doc, t=T0 + 60 * n)
        if doc["alert"]:
            owed.append(doc["alert"]["state"])
            doc["alert"] = None                              # posted
    assert owed == alerts


@pytest.mark.parametrize(("steps", "word", "minute"), [
    ((*WORKING, B, GONE_B, GONE_A), "stale", 4),
    ((A, BAD_A, GONE_A), "stale", 2),
    ((A, BAD_A, BAD_A), "failing", 1),                       # since its first bad end
    ((A, GONE_A, B), "stale", 1)])
def test_an_alert_not_yet_posted_says_the_last_trouble(steps, word, minute):
    alert = after(*steps)["alert"]
    assert (alert["state"], alert["at"]) == (word, address.stamp(T0 + 60 * minute))


@pytest.mark.parametrize(("steps", "said"), [
    ((A,), None),
    (WORKING, None),
    ((A, False), None),                                      # nothing the chat can repair
    ((A, BAD_A), "the last ring to it failed"),
    ((A, GONE_A), "the session id last given was refused"),
    ((*WORKING, B, GONE_B), "not this one: the session id last given was refused"),
])
def test_the_line_a_chat_gets_in_each_state(steps, said):
    assert "no session id is recorded" in address.wake_line(ME, names=NAMES)
    update(lambda old: after(*steps))
    line = address.wake_line(ME, names=NAMES)
    if said is None:
        assert line is None
        return
    assert said in line and "\n" not in line
    assert f"If your startup identifier is {ME}, call startup" in line
    assert not address.SESSION_ID.search(line)


# --------------------------------------------------------------------------- startup's word

LEGACY = {"identity": ME, "session": A, "at": "x", "changed_at": "x", "stale": None,
          **address.RING_DEFAULTS}
LEGACY_STALE = {**LEGACY, "stale": {"at": "x", "reason": "archived"}}


@pytest.mark.parametrize(("before", "given", "word"), [
    ((), A, "not-tested"),
    ((A,), A, "not-tested"),
    (WORKING, A, "works"),
    (WORKING, B, "not-tested"),
    ((*WORKING, BAD_A), A, "not-tested"),                    # its last ring wasn't accepted
    ((*WORKING, BAD_A, OK_A), A, "works"),
    ((*WORKING, BAD_A, BAD_A, BAD_A), A, "not-tested"),
    # no claude command: nothing can ring any id, a new one included
    ((*WORKING, False), A, "no-command"),
    ((*WORKING, False), B, "no-command"),
    ((*WORKING, B, False), A, "no-command"),
    ((A, False), A, "no-command"),
    ((A, DEAD_A), A, "no-command"),
    ((A, DEAD_A), B, "no-command"),
    ((*WORKING, False, True), A, "works"),
    ((A, False, True), A, "not-tested"),
    ((A, DEAD_A, OK_A), A, "works"),
    ((A, GONE_A, A, False), A, "refused-before"),            # the chat can give its own id
    # refused, whatever took its place, until a ring to it is accepted
    ((A, GONE_A), A, "refused-before"),
    ((A, GONE_A, A), A, "refused-before"),
    ((A, GONE_A), B, "not-tested"),
    ((A, GONE_A, B), A, "refused-before"),
    ((A, GONE_A, A, BAD_A), A, "refused-before"),
    ((A, GONE_A, A, OK_A), A, "works"),
    ((*WORKING, GONE_A), A, "refused-before"),
    ((*WORKING, B, GONE_B), B, "refused-before"),
    ((*WORKING, B, GONE_B, B, OK_B), B, "works"),
    # the kept id keeps its own last end
    ((*WORKING, B), A, "works"),
    ((*WORKING, B, GONE_B), A, "works"),
    ((*WORKING, BAD_A, B), A, "not-tested"),
    ((*WORKING, BAD_A, B, OK_A), A, "works"),
    ((*WORKING, B, BAD_A), A, "not-tested"),
    ((*WORKING, B, GONE_A), A, "refused-before"),
])
def test_startups_word_for_an_id(before, given, word):
    other_form = "cse_" + given.partition("_")[2]
    old = after(*before)
    for same in (given, other_form):
        assert address.startup_word(after(*before, same), state(old)) == word
        path_of().unlink(missing_ok=True)
        if old is not None:
            update(lambda _: old)
        assert address.record_session(ME, same, names=NAMES) == word
        assert read()["session"] == same


@pytest.mark.parametrize(("doc", "before", "given", "word"), [
    (LEGACY, (), A, "not-tested"),
    (LEGACY, (A,), A, "not-tested"),                         # still so at the second call
    (LEGACY, (BAD_A,), A, "not-tested"),
    (LEGACY, (OK_A,), A, "works"),
    (LEGACY, (B, GONE_B), A, "not-tested"),
    (LEGACY_STALE, (), A, "refused-before"),
    (LEGACY_STALE, (A,), A, "refused-before"),
    (LEGACY_STALE, (B,), A, "refused-before"),
    (LEGACY_STALE, (), B, "not-tested"),
])
def test_startups_word_from_a_file_older_than_the_state(doc, before, given, word):
    assert address.startup_word(after(*before, given, doc=dict(doc))) == word


# --------------------------------------------------------------------------- the status row

def test_the_status_row_says_when_and_never_shows_the_id():
    [row] = status_rows()
    assert row[:2] == ("chat address", "ok") and "none recorded" in row[2]
    record(A, T0)
    record(B, T0 + 60)
    [row] = status_rows()
    assert row[1] == "ok"
    assert row[2] == (f"recorded {address.stamp(T0 + 60)}, "
                      f"last changed {address.stamp(T0 + 60)}")
    update(lambda old: {**old, "stale": {"at": address.stamp(T0 + 90),
                                                  "reason": "Session not found"}})
    [row] = status_rows()
    assert row[1] == "warn" and "stale since" in row[2] and "Session not found" in row[2]
    assert all(s.partition("_")[2] not in row[2] for s in (A, B))
    for steps, why in (((A, BAD_A), "the last ring to it failed"),
                       ((*WORKING, B, GONE_B), "the one before it is back"),
                       ((A, False), "claude command can't be found")):
        update(lambda old, steps=steps: after(*steps))
        [row] = status_rows()
        assert row[1] == "warn" and why in row[2] and not address.SESSION_ID.search(row[2])


# --------------------------------------------------------------------------- the provider

_host = modules.load("connector", interface=3)
needs_3 = pytest.mark.skipif(
    not _host.ok, reason=f"the connector module with interface 3 is not installed: "
                         f"{_host.reason}")


def fake_link(identity, operator):
    return SimpleNamespace(identity=identity, bound=True, start=lambda: None,
                           stop=lambda: None, status=lambda: [("identity", "ok", identity)],
                           waiter=asyncio.Event, forget=lambda event: None,
                           pending=lambda: [])


@needs_3
def test_under_interface_3_the_provider_takes_the_session_and_gives_its_note():
    api = _host.api
    comms, provider = connector.build(api, make_link=fake_link)
    assert provider.note == connector.NOTE
    assert api.note_problem(provider.note) is None
    assert provider.on_chat_session == comms.take_session
    with pytest.raises(RuntimeError):
        provider.on_chat_session(A)
    asyncio.run(provider.start(dict(os.environ)))
    started = time.monotonic()
    provider.on_chat_session(A)
    assert time.monotonic() - started < 1.0
    assert read()["session"] == A
    rows = {r.name: r for r in provider.status()}
    assert rows["chat address"].level == "ok"
    assert A not in rows["chat address"].text


@needs_3
def test_the_started_identity_keeps_its_file_when_the_config_changes_or_breaks():
    write_config(None, '[connector]\nidentity = "bob-app"\n')
    comms, provider = connector.build(_host.api, make_link=fake_link)
    asyncio.run(provider.start(dict(os.environ)))
    provider.on_chat_session(A)
    state = path_of().parent

    def looked():
        doc = comms.tools.ringer.look(time.time())
        return doc.get("session"), ring.address_ok(doc, "bob-app")

    def address_row():
        return {r.name: r for r in provider.status()}["chat address"]

    assert looked() == (A, None)
    # A bad edit while running: the connector keeps acting from the file it started with.
    write_config(None, '[connector]\nidentity = "bob-app"\nwait_max_s = 0\n')
    assert looked() == (A, None)
    assert address_row().text.startswith("recorded ")
    # identity changed, before the restart its start-read asks for: the same.
    write_config(None, '[connector]\nidentity = "carol-app"\n')
    assert looked() == (A, None)
    provider.on_chat_session(B)
    assert looked() == (B, None)
    assert json.loads((state / address.FILE).read_text(encoding="utf-8"))["identity"] \
        == "bob-app"
    assert not (state / address.ADDRESSES_DIR).exists()


def _open_attempt_long_ago(name):
    then = time.time() - 24 * 3600
    record(A, then, identity=name)
    update(lambda old: (lambda d: (ring.claim(d, identity=name, session=A, ids=["7"],
                                               now=then), d)[1])(ring.view(old)), name)
    assert ring.view(read(name))["attempt"] is not None


@needs_3
def test_start_closes_an_aged_attempt_in_each_listed_names_file():
    write_config(None, '[connector]\nidentities = ["claude-call"]\n')
    for name in NAMES:
        _open_attempt_long_ago(name)
    comms, provider = connector.build(_host.api, make_link=fake_link)
    asyncio.run(provider.start(dict(os.environ)))
    for name in NAMES:
        closed = ring.view(read(name))
        assert closed["attempt"] is None, name
        assert closed["messages"]["7"]["state"] == ring.DONE, name


@needs_3
def test_status_gives_an_address_row_for_each_listed_name():
    write_config(None, '[connector]\nidentities = ["claude-call"]\n')
    comms, provider = connector.build(_host.api, make_link=fake_link)
    asyncio.run(provider.start(dict(os.environ)))
    record(B, T0, identity=OTHER)
    rows = {r.name: r for r in provider.status()}
    assert rows["chat address"].text.startswith(f"none recorded for {ME}")
    assert rows["chat address: claude-call"].text.startswith("recorded ")
    assert B not in rows["chat address: claude-call"].text


@pytest.mark.parametrize("rings", [True, False])
def test_startup_is_told_the_word_while_ringing_is_on_and_nothing_is_rung(rings, monkeypatch):
    words = getattr(_host.api, "SESSION_WORDS", None)
    if words is None:
        pytest.skip("the connector module has no SESSION_WORDS")
    ran = []
    monkeypatch.setattr(connector.ring_mod, "ring_chat", lambda **kw: ran.append(kw))
    comms, provider = connector.build(_host.api, make_link=fake_link)
    comms.config = SimpleNamespace(identity=ME, names=(ME,), ring_chat=rings)
    comms.env = dict(os.environ)
    said = [provider.on_chat_session(A)]
    update(lambda old: after(OK_A, doc=old))
    said.append(provider.on_chat_session(A))
    update(lambda old: after(GONE_A, doc=old))
    said.append(provider.on_chat_session(A))
    update(lambda old: after(DEAD_A, doc=old))
    said.append(provider.on_chat_session(B))
    assert said == (["not-tested", "works", "refused-before", "no-command"] if rings
                    else [None] * 4)
    assert set(said) <= {*words, None}
    assert read()["session"] == B and read()["attempt"] is None
    assert ran == []


@needs_3
def test_a_connector_without_the_words_gets_no_answer_and_the_id_is_kept():
    api = _host.api
    older = SimpleNamespace(**{n: getattr(api, n) for n in (
        "Gate", "NOTE_MAX_CHARS", "Provider", "Reading", "Result", "Section", "StatusRow",
        "Tool")})
    comms, provider = connector.build(older, make_link=fake_link)
    comms.config = SimpleNamespace(identity=ME, names=(ME,), ring_chat=True)
    comms.env = dict(os.environ)
    assert provider.on_chat_session(A) is None
    assert read()["session"] == A


def test_under_interface_2_the_provider_takes_no_session_and_gives_no_note():
    api2 = modules.load("connector", interface=2).api
    if api2 is None:
        pytest.skip("the connector module is not installed")

    def provider(**kw):
        assert "on_chat_session" not in kw and "note" not in kw
        return api2.Provider(**kw)

    names = ("Result", "StatusRow", "Tool", "Gate", "Ctx", "Section", "Reading")
    older = SimpleNamespace(Provider=provider, **{n: getattr(api2, n) for n in names})
    assert connector.has_sections(older) and not connector.takes_sessions(older)
    comms, built = connector.build(older, make_link=fake_link)
    assert built.on_chat_session is None and built.note is None
    asyncio.run(built.start(dict(os.environ)))
    assert all(r.name != "chat address" for r in built.status())


def test_interface_falls_back_from_9_to_3_to_2_then_1(monkeypatch):
    offered = {3: object(), 2: object(), 1: object()}

    def load(name, interface=None):
        api = offered.get(interface)
        if api is None:
            return SimpleNamespace(ok=False, api=None, state="broken",
                                   reason=f"the caller speaks {interface}")
        return SimpleNamespace(ok=True, api=api, state="present", reason=None)

    monkeypatch.setattr(connector.modules, "load", load)
    assert connector._interface() is offered[3]
    del offered[3]
    assert connector._interface() is offered[2]
    del offered[2]
    assert connector._interface() is offered[1]
    del offered[1]
    with pytest.raises(ImportError, match="interface 9, 3, 2 or 1"):
        connector._interface()
