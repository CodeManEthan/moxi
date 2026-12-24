"""comms' `mail` section of the connector's `startup` tool: the lines, their counts, their
redaction, what is said when the mail can't be counted, that it leaves the mail unread,
and the provider's interface fallback; and that `check_messages` pages, with nothing
cleared, show ten long texts and their question whole."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_comms import connector
from moxi_comms import chat_redaction, envelope, machine_line
from moxi_comms.client import DaemonError, DaemonOffline, DaemonTimeout
from moxi_comms.connector import mail, tools as tools_mod
from moxi_comms.connector.link import Link
from moxi_comms.daemon import WINDOW
from moxi_comms.paths import comms_db
from moxi_comms.store import books as books_mod

from conftest import store_rows, wait_until
from connector_kit import interface_3

_host = modules.load("connector", interface=2)
if not _host.ok:
    pytest.skip(f"the connector module with interface 2 is not installed: {_host.reason}",
                allow_module_level=True)
provider_api = _host.api
Reading = provider_api.Reading
ME = "claude-app"
NOW = 1_800_000_000.0


def stamp(seconds_ago: float) -> str:
    import time

    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - seconds_ago))


def fake_link(pending=(), *, bound=True, identity=ME):
    """A link whose daemon has no `unread`: the line is read from its pushed mail."""
    return SimpleNamespace(bound=bound, identity=identity, pending=lambda: list(pending))


def msg(mid, author, seconds_ago=None):
    p = {"message_id": str(mid), "author": {"name": author}, "text": "the body"}
    if seconds_ago is not None:
        p["timestamp"] = stamp(seconds_ago)
    return p


def plain():
    return (lambda text: text), None


def read(link, **kw):
    kw.setdefault("redact", plain)
    if hasattr(link, "timer"):
        kw.setdefault("timer", link.timer)
    return mail.read(link, Reading, clock=lambda: NOW, **kw)


class Unread:
    """A bound link whose daemon has `unread`. The read with front `only` answers
    `total`, `front_total`, `oldest_at` and `front`; any other read lists `listed`. Each
    call is recorded with its timeout, moves the fake `timer` on by its `took` seconds,
    and raises its `fail`, if any (`fail` and `took` are keyed by the call's number, from
    1). `on_fail` runs just before a failure is raised."""

    def __init__(self, *, total=0, front_total=0, oldest_ago=None, front=(), listed=(),
                 pending=(), fail=None, took=None, on_fail=None, identity=ME):
        self.bound, self.identity, self.has_unread = True, identity, True
        self.total, self.front_total, self.oldest_ago = total, front_total, oldest_ago
        self.front, self.listed, self._pending = list(front), list(listed), list(pending)
        self.fail, self.took, self.on_fail = fail or {}, took or {}, on_fail
        self.calls, self.now = [], 0.0

    def timer(self):
        return self.now

    def pending(self):
        return list(self._pending)

    def unread(self, params=None, *, timeout=None):
        params = dict(params or {})
        self.calls.append((params, timeout))
        number = len(self.calls)
        self.now += self.took.get(number, 0.0)
        if number in self.fail:
            if self.on_fail is not None:
                self.on_fail(self)
            raise self.fail[number]
        front = params.get("front") == "only"
        return {"messages": list(self.front if front else self.listed),
                "total": self.total, "front_total": self.front_total,
                "oldest_at": None if self.oldest_ago is None else stamp(self.oldest_ago),
                "newest_at": None, "backlog_upto": None, "unlisted": []}


def brief(mid, author, kind=None, seconds_ago=60):
    """A message as a brief `unread` lists it, with a text a brief one wouldn't carry, so
    a line that showed it would fail the tests."""
    return {"message_id": str(mid), "author": {"name": author},
            "timestamp": stamp(seconds_ago), "kind": kind, "text": "the body"}


def mixed(*authors):
    return [brief(4000 + i, a) for i, a in enumerate(authors)]


# --------------------------------------------------------------------------- the line

def test_no_mail_names_the_identity_and_counts_zero():
    got = read(fake_link())
    assert got.state == "ok"
    assert got.lines == (f"You are {ME} in comms. No mail waits.",)
    assert got.counts == {"waiting": 0}


def test_waiting_mail_is_counted_with_the_oldest_age_and_the_senders():
    got = read(fake_link([msg(7, "planner", 14 * 60), msg(9, "reviewer", 30),
                          msg(11, "planner", 5)]))
    assert got.lines == (f"You are {ME} in comms. 3 messages wait, the oldest 14 minutes "
                         "old, from planner and reviewer.",)
    assert got.counts == {"waiting": 3}


def test_one_message_reads_in_the_singular():
    got = read(fake_link([msg(1, "planner", 2 * 3600 + 5)]))
    assert got.lines == (f"You are {ME} in comms. 1 message waits, 2 hours old, from "
                         "planner.",)


def test_a_fresh_message_is_under_a_minute_old_and_an_unknown_time_says_no_age():
    got = read(fake_link([msg(1, "planner", 10)]))
    assert "1 message waits, under a minute old, from planner." in got.lines[0]
    got = read(fake_link([msg(1, "planner"), msg(2, "lead")]))
    assert got.lines[0].endswith("2 messages wait, from planner and lead.")


def test_past_four_senders_the_rest_are_counted():
    names = ["a", "b", "c", "d", "e", "f"]
    got = read(fake_link([msg(i, n, 60) for i, n in enumerate(names)]))
    assert got.lines[0].endswith("from a, b, c, d and 2 more.")


def test_a_full_push_window_says_more_may_wait():
    got = read(fake_link([msg(i, "planner", 60) for i in range(WINDOW)]))
    assert f"{WINDOW} or more messages wait" in got.lines[0]
    assert got.counts == {"waiting": WINDOW}


def test_no_message_text_or_id_reaches_the_line():
    got = read(fake_link([msg(4242, "planner", 60)]))
    assert "the body" not in got.lines[0] and "4242" not in got.lines[0]


def test_an_unbound_link_says_comms_is_unreachable_with_no_count():
    for link in (fake_link(bound=False), None):
        got = read(link)
        assert got.state == "ok"
        assert got.lines == (mail.UNREACHABLE,)
        assert got.counts == {}


def test_a_daemon_without_unread_keeps_the_full_windows_words_exactly():
    got = read(fake_link([msg(i, "planner", 3600 - i) for i in range(WINDOW)]))
    assert got.lines == (f"You are {ME} in comms. {WINDOW} or more messages wait, the "
                         "oldest 1 hour old, from planner.",)
    assert got.counts == {"waiting": WINDOW}


# --------------------------------------------------------------------------- the count from `unread`

def test_the_count_the_age_and_the_senders_come_from_unread():
    listed = [brief(i, ("planner", "reviewer", "lead")[i % 3], seconds_ago=16 * 3600 - i)
              for i in range(130)]
    link = Unread(total=130, oldest_ago=16 * 3600 + 30, listed=listed,
                  pending=[msg(1, "someone-else", 60)])
    got = read(link)
    assert got.lines == (f"You are {ME} in comms. 130 messages wait, the oldest 16 hours "
                         "old, from planner, reviewer and lead.",)
    assert got.counts == {"waiting": 130, "front": 0}
    assert [params for params, _ in link.calls] == [
        {"front": "only", "brief": True}, {"order": "oldest", "brief": True}]


def test_one_message_from_unread_reads_in_the_singular():
    got = read(Unread(total=1, oldest_ago=2 * 3600 + 5,
                      listed=[brief(1, "planner", seconds_ago=2 * 3600 + 5)]))
    assert got.lines == (f"You are {ME} in comms. 1 message waits, 2 hours old, from "
                         "planner.",)
    assert got.counts == {"waiting": 1, "front": 0}


def test_no_unread_mail_makes_one_read_and_says_none_waits():
    link = Unread(pending=[msg(1, "planner", 60)])
    got = read(link)
    assert got.lines == (f"You are {ME} in comms. No mail waits.",)
    assert got.counts == {"waiting": 0, "front": 0}
    assert len(link.calls) == 1


def test_an_unknown_oldest_time_says_no_age():
    got = read(Unread(total=2, listed=mixed("planner", "lead")))
    assert got.lines == (f"You are {ME} in comms. 2 messages wait, from planner and "
                         "lead.",)


def test_past_four_senders_from_unread_the_rest_are_counted():
    got = read(Unread(total=6, oldest_ago=60, listed=mixed(*"abcdef")))
    assert got.lines[0].endswith("the oldest 1 minute old, from a, b, c, d and 2 more.")


def test_fewer_listed_than_counted_says_some_of_them_and_none_listed_names_no_one():
    got = read(Unread(total=5, oldest_ago=14 * 60, listed=mixed("planner", "reviewer")))
    assert got.lines == (f"You are {ME} in comms. 5 messages wait, the oldest 14 minutes "
                         "old, some of them from planner and reviewer.",)
    assert got.counts == {"waiting": 5, "front": 0}
    got = read(Unread(total=5, oldest_ago=14 * 60))
    assert got.lines == (f"You are {ME} in comms. 5 messages wait, the oldest 14 minutes "
                         "old.",)


# --------------------------------------------------------------------------- the front line

FIRST = "First on your next send or check_messages: "


@pytest.mark.parametrize(("kinds", "front_total", "words"), [
    (["reply", "reply"], 2, "2 late replies"),
    (["urgent"], 1, "1 urgent message"),
    (["reply", "urgent", "reply"], 3, "2 late replies and 1 urgent message"),
    (["reply", "urgent"], 2, "1 late reply and 1 urgent message"),
    (["reply"], 3, "1 late reply and 2 late replies or urgent messages"),
    ([], 1, "1 late reply or urgent message"),
])
def test_the_front_line_counts_front_mail_by_kind(kinds, front_total, words):
    front = [brief(i, "planner", kind) for i, kind in enumerate(kinds)]
    link = Unread(total=4, front_total=front_total, oldest_ago=3600, front=front,
                  listed=mixed("planner", "lead", "planner", "lead"))
    got = read(link)
    assert got.lines == (f"You are {ME} in comms. 4 messages wait, the oldest 1 hour "
                         "old, from planner and lead.", f"{FIRST}{words}.")
    assert got.counts == {"waiting": 4, "front": front_total}


def test_no_front_line_without_front_mail_even_beside_an_urgent_message_a_day_old():
    old = brief(1, "planner", "urgent", seconds_ago=25 * 3600)
    got = read(Unread(total=1, oldest_ago=25 * 3600, listed=[old]))
    assert got.lines == (f"You are {ME} in comms. 1 message waits, 1 day old, from "
                         "planner.",)
    assert got.counts == {"waiting": 1, "front": 0}


def test_both_lines_stay_whole_under_the_connectors_200_characters():
    front = [brief(1, "planner@proj-a", "reply"), brief(2, "reviewer@proj-b", "urgent")]
    link = Unread(total=12, front_total=2, oldest_ago=16 * 3600, front=front,
                  listed=mixed("planner@proj-a", "reviewer@proj-b", "lead@proj-c",
                               "worker@proj-d", "tester@proj-e"))
    got = read(link)
    assert got.lines == (
        f"You are {ME} in comms. 12 messages wait, the oldest 16 hours old, some of them "
        "from planner@proj-a, reviewer@proj-b, lead@proj-c, worker@proj-d and 1 more.",
        f"{FIRST}1 late reply and 1 urgent message.")
    assert all(len(line) <= 200 for line in got.lines)


def test_with_a_long_name_and_long_senders_the_front_line_is_still_whole():
    name = "n" * 64
    senders = [f"{c * 30}@{c * 30}" for c in "abcd"]
    front = [brief(1, senders[0], "reply"), brief(2, senders[1], "urgent")]
    got = read(Unread(total=40, front_total=12, oldest_ago=60, front=front,
                      listed=mixed(*senders), identity=name))
    assert got.lines[0].startswith(f"You are {name} in comms. 40 messages wait")
    assert got.lines[1] == (f"{FIRST}1 late reply and 1 urgent message and 10 late "
                            "replies or urgent messages.")
    assert len(got.lines[1]) <= 200


def test_no_message_text_or_id_reaches_either_line():
    front = [brief(4242, "planner", "reply"), brief(4343, "planner", "urgent")]
    got = read(Unread(total=3, front_total=2, oldest_ago=60, front=front,
                      listed=front + [brief(4444, "lead")]))
    assert len(got.lines) == 2
    for line in got.lines:
        assert "the body" not in line
        assert not any(mid in line for mid in ("4242", "4343", "4444"))


# --------------------------------------------------------------------------- redaction of the two lines

def test_each_line_goes_through_the_redaction_by_itself():
    seen = []

    def redact():
        return (lambda text: seen.append(text) or text.replace("planner", "[REDACTED]")), None

    front = [brief(1, "planner", "urgent")]
    got = read(Unread(total=1, front_total=1, oldest_ago=60, front=front, listed=front),
               redact=redact)
    assert seen == [f"You are {ME} in comms. 1 message waits, 1 minute old, from planner.",
                    f"{FIRST}1 urgent message."]
    assert got.lines == (f"You are {ME} in comms. 1 message waits, 1 minute old, from "
                         "[REDACTED].", f"{FIRST}1 urgent message.")


def test_an_unscanned_line_of_two_is_dropped_and_counted_and_the_other_shows():
    front = [brief(1, "planner", "urgent")]
    link = Unread(total=1, front_total=1, oldest_ago=60, front=front, listed=front)

    def first_unscanned():
        return (lambda text: mail.UNSCANNED if text.startswith("You are") else text), None

    got = read(link, redact=first_unscanned)
    assert got.state == "ok" and got.unscanned == 1
    assert got.lines == (f"{FIRST}1 urgent message.",)
    assert got.counts == {"waiting": 1, "front": 1}


def test_no_read_of_the_daemon_while_the_redaction_cant_run():
    link = Unread(total=3, oldest_ago=60)
    got = read(link, redact=lambda: (None, "the secrets module is absent"))
    assert (got.state, got.lines) == ("off", ())
    assert link.calls == []


# --------------------------------------------------------------------------- when it can't be read

PUSHED = [msg(7, "planner", 14 * 60), msg(9, "reviewer", 30), msg(11, "planner", 5)]


@pytest.mark.parametrize("exc", [DaemonTimeout("timeout waiting for unread"),
                                 DaemonOffline("comms offline: gone"),
                                 DaemonError("internal")])
def test_a_failed_first_read_falls_back_to_the_pushed_mail_as_or_more(exc, caplog):
    link = Unread(total=99, pending=PUSHED, fail={1: exc})
    with caplog.at_level(logging.WARNING, logger="comms.connector.mail"):
        got = read(link)
    assert got.lines == (f"You are {ME} in comms. 3 or more messages wait, the oldest 14 "
                         "minutes old, from planner and reviewer.",)
    assert got.counts == {"waiting": 3}
    assert len(link.calls) == 1
    [record] = caplog.records
    assert "\n" not in record.getMessage() and "the body" not in record.getMessage()


def test_a_failed_first_read_with_no_pushed_mail_says_it_couldnt_be_counted():
    got = read(Unread(fail={1: DaemonTimeout("timeout waiting for unread")}))
    assert got.lines == (f"You are {ME} in comms. Your mail couldn't be counted now; "
                         "check_messages reads it.",)
    assert got.counts == {}


def test_a_failed_first_read_on_a_link_unbound_by_then_says_unreachable():
    def unbind(link):
        link.bound = False

    link = Unread(pending=PUSHED, fail={1: DaemonOffline("comms offline")}, on_fail=unbind)
    got = read(link)
    assert got.lines == (mail.UNREACHABLE,) and got.counts == {}


def test_a_failed_capability_check_falls_back_like_a_failed_read():
    def gone(_self):
        raise DaemonOffline("comms offline: the connector's binding isn't connected")

    link = type("Gone", (), {"has_unread": property(gone), "bound": True,
                             "identity": ME, "pending": lambda _self: list(PUSHED)})()
    got = read(link)
    assert got.lines[0].startswith(f"You are {ME} in comms. 3 or more messages wait")


def test_a_failed_second_read_leaves_the_line_without_senders_and_the_front_line():
    front = [brief(1, "planner", "reply")]
    link = Unread(total=3, front_total=1, oldest_ago=14 * 60, front=front,
                  fail={2: DaemonTimeout("timeout waiting for unread")})
    got = read(link)
    assert got.lines == (f"You are {ME} in comms. 3 messages wait, the oldest 14 minutes "
                         "old.", f"{FIRST}1 late reply.")
    assert got.counts == {"waiting": 3, "front": 1}


def test_an_answer_that_isnt_a_count_falls_back_and_never_raises():
    link = Unread(pending=PUSHED)
    link.unread = lambda params=None, *, timeout=None: {"total": "many"}
    got = read(link)
    assert got.lines[0].startswith(f"You are {ME} in comms. 3 or more messages wait")


def test_the_two_reads_share_one_bound_and_the_second_gets_what_is_left():
    link = Unread(total=2, oldest_ago=60, listed=mixed("planner", "lead"), took={1: 0.4})
    got = read(link)
    assert [timeout for _, timeout in link.calls] == [mail.READ_WAIT_S,
                                                      pytest.approx(mail.READ_WAIT_S - 0.4)]
    assert got.lines[0].endswith("from planner and lead.")


def test_the_second_read_isnt_made_when_the_first_used_the_whole_bound():
    front = [brief(1, "planner", "urgent")]
    link = Unread(total=2, front_total=1, oldest_ago=60, front=front,
                  listed=mixed("planner", "lead"), took={1: mail.READ_WAIT_S})
    got = read(link)
    assert len(link.calls) == 1
    assert got.lines == (f"You are {ME} in comms. 2 messages wait, the oldest 1 minute "
                         "old.", f"{FIRST}1 urgent message.")


# --------------------------------------------------------------------------- redaction

def test_every_line_goes_through_the_redaction():
    def redact():
        return (lambda text: text.replace("reviewer", "[REDACTED:name]")), None

    got = read(fake_link([msg(1, "reviewer", 60)]), redact=redact)
    assert "reviewer" not in got.lines[0] and "[REDACTED:name]" in got.lines[0]


def test_redaction_that_cant_run_turns_the_section_off():
    got = read(fake_link([msg(1, "planner", 60)]),
               redact=lambda: (None, "the secrets module is absent"))
    assert (got.state, got.why, got.lines) == ("off", "secrets can't be checked", ())


def test_redaction_that_raises_turns_the_section_off():
    def boom(_text):
        raise RuntimeError("a chat set failed")

    got = read(fake_link([msg(1, "planner", 60)]), redact=lambda: (boom, None))
    assert (got.state, got.why, got.lines) == ("off", "secrets can't be checked", ())


def test_an_unscanned_line_is_dropped_and_counted():
    got = read(fake_link([msg(1, "planner", 60)]),
               redact=lambda: ((lambda _t: mail.UNSCANNED), None))
    assert got.state == "ok" and got.lines == () and got.unscanned == 1
    assert got.counts == {"waiting": 1}


def test_the_redaction_is_secrets_chat_redact_through_moxi_modules(monkeypatch):
    chat_redact, why = mail.redaction()
    assert why is None and chat_redact("") == ""
    absent = SimpleNamespace(ok=False, api=None, state="absent", reason="not installed")
    monkeypatch.setattr(chat_redaction.modules, "load", lambda name, interface=None: absent)
    chat_redact, why = mail.redaction()
    assert chat_redact is None and "absent" in why


def test_the_connector_extra_alone_brings_secrets_and_its_chat_sets():
    import re
    from importlib import metadata

    def parsed(text):
        # One Requires-Dist line: a name, maybe [extras], specifiers, and then
        # "; extra == '<name>'" when an extra brings it. Any other marker fails the test,
        # so a line this reading can't judge is never skipped by mistake.
        spec, _, marker = text.partition(";")
        name, extras = re.match(r"\s*([A-Za-z0-9._-]+)\s*(?:\[([^\]]*)\])?", spec).groups()
        extras = {e.strip() for e in (extras or "").split(",") if e.strip()}
        if not marker.strip():
            return name, extras, None
        found = re.fullmatch(r"""\s*extra\s*==\s*(['"])([^'"]+)\1\s*""", marker)
        assert found, f"a marker this test does not read: {marker!r}"
        return name, extras, found.group(2)

    def brought(extra, seen=frozenset()):
        out = {}
        for text in metadata.requires("moxi-comms") or []:
            name, extras, of = parsed(text)
            if of != extra:
                continue
            if name == "moxi-comms":
                for inner in extras - seen:
                    out.update(brought(inner, seen | {extra}))
            else:
                out[name] = extras
        return out

    got = brought("connector")
    assert "moxi-connector" in got and "python-stdnum" in got
    assert "personal-data" in got.get("moxi-secrets", set())


# --------------------------------------------------------------------------- with comms

@pytest.fixture
def link(rig):
    got = Link(ME, backoff=lambda: iter(lambda: 0.05, None), held_retry=0.2)
    got.start()
    yield got
    got.stop()


def test_the_section_counts_pending_mail_and_leaves_it_unread(rig, link):
    assert wait_until(lambda: link.bound)
    ids = [str(rig.post_as("planner@proj-a", [ME], f"m{i}").id) for i in range(2)]
    assert wait_until(lambda: len(link.pending()) == 2)
    got = mail.read(link, Reading)
    assert got.counts == {"waiting": 2, "front": 0}
    assert got.lines[0].startswith(f"You are {ME} in comms. 2 messages wait")
    assert got.lines[0].endswith("from planner@proj-a.")
    # Nothing was opened or acked: the same mail is still pending and check_messages
    # returns it.
    assert [p["message_id"] for p in link.pending()] == ids
    b = rig.daemon.bindings[ME]
    assert {str(i) for i in b.delivered - b.handled} >= set(ids)
    t = tools_mod.Tools(link, result=provider_api.Result,
                        on_refused=provider_api.Result.refused, wait_default_s=2,
                        wait_max=5, record=rig.record)

    class Ctx:
        def after_answer(self, fn):
            self.after = fn

        def log(self, **_fields):
            pass

    async def go():
        ctx = Ctx()
        got = await t.check_messages({}, ctx)
        written = True
        await ctx.after(written)
        return got

    got = asyncio.run(go())
    assert [m["id"] for m in got.structured["messages"]] == list(reversed(ids))


def _state(rig):
    """The daemon's rows, cursor, window and overflow for the identity."""
    b = rig.daemon.bindings[ME]
    return (rig.daemon.books.rows(ME), rig.daemon.books.cursor(ME), set(b.window),
            dict(b.window_payloads), dict(b.overflow))


def _check_messages(rig, link):
    t = tools_mod.Tools(link, result=provider_api.Result,
                        on_refused=provider_api.Result.refused, wait_default_s=2,
                        wait_max=5, record=rig.record)

    class Ctx:
        def after_answer(self, fn):
            self.after = fn

        def log(self, **_fields):
            pass

    async def go():
        ctx = Ctx()
        got = await t.check_messages({}, ctx)
        written = True
        await ctx.after(written)
        return got

    return asyncio.run(go())


def test_more_mail_than_the_window_is_counted_whole_and_left_as_it_was(rig, link):
    assert wait_until(lambda: link.bound)
    ids = [str(rig.post_as("planner@proj-a", [ME], f"m{i}").id) for i in range(70)]
    assert wait_until(lambda: len(link.unread({"brief": True})["messages"]) == 70)
    before = _state(rig)
    assert len(before[3]) == WINDOW and len(before[4]) == 70 - WINDOW
    got = mail.read(link, Reading)
    assert got.lines == (f"You are {ME} in comms. 70 messages wait, the oldest under a "
                         "minute old, from planner@proj-a.",)
    assert got.counts == {"waiting": 70, "front": 0}
    assert _state(rig) == before
    got = _check_messages(rig, link)
    shown = [m["id"] for m in got.structured["messages"]]
    assert shown and set(shown) <= set(ids)
    assert not any(m.get("may_repeat") for m in got.structured["messages"])
    assert "may repeat" not in got.text


def test_mail_held_back_or_in_an_open_digest_is_counted_once(rig, link):
    assert wait_until(lambda: link.bound)
    first = str(rig.post_as("planner@proj-a", [ME], "in a digest").id)
    second = str(rig.post_as("planner@proj-a", [ME], "handed").id)
    held = str(rig.post_as("planner@proj-a", [ME], "next turn", next_turn=True).id)
    assert wait_until(lambda: {first, second} <= set(link.buffer))
    assert wait_until(lambda: (held, ME, books_mod.WAITING) in store_rows(ME))
    digest = link.open_digest([first])["digest"]
    before = _state(rig)
    got = mail.read(link, Reading)
    assert got.lines == (f"You are {ME} in comms. 3 messages wait, the oldest under a "
                         "minute old, some of them from planner@proj-a.",)
    assert got.counts == {"waiting": 3, "front": 0}
    assert _state(rig) == before, "the read released nothing and closed no digest"

    # The digest put back and the held message released: all three handed, the released
    # one both queued and handed, and each still counted once.
    getattr(link, "settle")(digest, handled=False)
    assert wait_until(lambda: all(state == books_mod.HANDED
                                  for mid, _, state in store_rows(ME)))
    b = rig.daemon.bindings[ME]
    assert held in rig.daemon.queue[ME] and held in b.window
    got = mail.read(link, Reading)
    assert got.lines == (f"You are {ME} in comms. 3 messages wait, the oldest under a "
                         "minute old, from planner@proj-a.",)
    assert got.counts == {"waiting": 3, "front": 0}


def test_front_mail_on_the_rig_gets_its_own_line(rig, link):
    assert wait_until(lambda: link.bound)
    body = machine_line.compose(["planner@proj-a"], "status?",
                                posture=machine_line.POSTURE_ONCE)
    asked = str(rig.record.post_as_identity(ME, rig.names_channel, body).id)
    rig.post_as("planner@proj-a", [ME], "the answer", reply_to=asked)
    urgent = machine_line.compose([ME], "look now", interrupt=True)
    rig.record.post_as_identity("planner@proj-a", rig.names_channel, urgent)
    rig.post_as("planner@proj-a", [ME], "ordinary")
    assert wait_until(lambda: link.unread({"brief": True, "front": "only"})["front_total"]
                      == 2 and len(link.unread({"brief": True})["messages"]) == 3)
    got = mail.read(link, Reading)
    assert got.lines[1:] == (f"{FIRST}1 late reply and 1 urgent message.",)
    assert got.counts == {"waiting": 3, "front": 2}


#: Characters in each of ten texts, as long as a module's words sent in parts take
#: (14,000 of the words and a line before and after them).
PART_CHARS = 14_219


def _long_texts() -> list[str]:
    """Ten texts of `PART_CHARS`, each with a first and a last line of its own, then a
    question that names them: what one long request sends, in order."""
    texts = []
    for number in range(1, 11):
        head = f"Part {number} of 10 of request 42, a module's, about: a timer."
        tail = f"End of part {number} of 10 of request 42."
        fill = PART_CHARS - len(head) - len(tail) - 2
        body = "".join(chr(ord("a") + (number + n) % 26) for n in range(fill))
        texts.append(f"{head}\n{body}\n{tail}")
    texts.append("A module asks: a timer. The whole text is in the 10 parts before this "
                 "one, request 42, parts 1 to 10. Read all of them, in order.")
    return texts


def _page(rig, link, args) -> tuple[str, list]:
    """One `check_messages` with `args`, answered: its text and the ids it shows."""
    t = tools_mod.Tools(link, result=provider_api.Result,
                        on_refused=provider_api.Result.refused, wait_default_s=2,
                        wait_max=5, record=rig.record)

    class Ctx:
        def after_answer(self, fn):
            self.after = fn

        def log(self, **_fields):
            pass

    async def go():
        ctx = Ctx()
        got = await t.check_messages(dict(args), ctx)
        written = True
        await ctx.after(written)
        return got

    got = asyncio.run(go())
    shown = (got.structured.get("front") or []) + (got.structured.get("messages") or [])
    return got.text, [str(m["id"]) for m in shown]


@pytest.mark.parametrize("order", ["newest", "oldest"])
@pytest.mark.parametrize("around", ["older", "newer"])
def test_paging_alone_shows_every_long_text_and_its_question_whole(rig, link, around,
                                                                   order):
    assert wait_until(lambda: link.bound)

    def others() -> list[str]:
        return [str(rig.post_as("planner@proj-a", [ME], f"other {n}").id)
                for n in range(15)]

    texts = _long_texts()
    before = others() if around == "older" else []
    ids = []
    for number, text in enumerate(texts, 1):
        posture = (machine_line.POSTURE_NONE if number < len(texts)
                   else machine_line.POSTURE_OPEN)
        body = machine_line.compose([ME], text, posture=posture)
        ids.append(str(rig.post_as("planner@proj-a", body, raw=True).id))
    after = others() if around == "newer" else []
    assert wait_until(lambda: len(link.pending()) == len(before) + len(ids) + len(after))
    whole: dict[str, bool] = {}
    for _ in range(10):
        text, shown = _page(rig, link, {"order": order})
        if not shown:
            break
        for mid in shown:
            if mid in ids:
                framed = "\n".join(envelope.body(texts[ids.index(mid)]))
                whole[mid] = f"{framed}\nEnd of msg {mid}." in text
    assert whole == dict.fromkeys(ids, True)


# --------------------------------------------------------------------------- the provider

def test_the_provider_declares_the_mail_section_keyed_on_the_identifier(rig, link):
    comms, provider = connector.build(provider_api,
                                      make_link=lambda identity, operator: link,
                                      record=rig.record)
    section = provider.section
    assert isinstance(section, provider_api.Section) and section.keyed is True
    assert (section.kind, section.title) == ("mail", "Mail for you")
    assert provider_api.section_problem(section) is None
    assert "mail" in provider_api.SECTION_KINDS
    # Before start there is no link: the section reads unreachable, and never raises.
    assert section.read(ME).lines == (mail.UNREACHABLE,)
    asyncio.run(provider.start({"MOXI_COMMS_HOME": str(Path(comms_db()).parents[1])}))
    assert wait_until(lambda: link.bound)
    got = section.read("any-chat")
    assert isinstance(got, Reading) and got.counts == {"waiting": 0, "front": 0}


def test_on_a_host_older_than_interface_6_the_section_is_unkeyed(rig, link):
    comms, provider = connector.build(interface_3(provider_api),
                                      make_link=lambda identity, operator: link,
                                      record=rig.record)
    assert provider.section.keyed is False
    assert provider.section.read().lines == (mail.UNREACHABLE,)


def _older_api():
    """The host's interface 1 as an older host offers it: no Section, no Reading, and a
    Provider that takes no section."""
    def provider(**kw):
        assert "section" not in kw
        return provider_api.Provider(**kw)

    names = ("Result", "StatusRow", "Tool", "Gate", "Ctx")
    return SimpleNamespace(Provider=provider, **{n: getattr(provider_api, n) for n in names})


def test_with_only_interface_1_the_provider_serves_its_tools_without_a_section(rig, link):
    older = _older_api()
    assert not connector.has_sections(older)
    comms, provider = connector.build(older, make_link=lambda identity, operator: link,
                                      record=rig.record)
    assert provider.section is None
    assert [t.name for t in provider.tools] == list(tools_mod.NAMES)
    assert all(r.name != "mail section" for r in provider.status())


def test_interface_falls_back_to_1_when_the_host_offers_no_2(monkeypatch):
    sentinel = object()

    def load(name, interface=None):
        if interface == 2:
            return SimpleNamespace(ok=False, api=None, state="broken",
                                   reason="offers interfaces {1}; the caller speaks 2")
        return SimpleNamespace(ok=True, api=sentinel, state="present", reason=None)

    monkeypatch.setattr(connector.modules, "load", load)
    assert connector._interface() is sentinel


def test_the_status_says_why_the_mail_section_is_off(monkeypatch, rig, link):
    comms, provider = connector.build(provider_api,
                                      make_link=lambda identity, operator: link,
                                      record=rig.record)
    assert all(r.name != "mail section" for r in provider.status())
    monkeypatch.setattr(mail, "redaction",
                        lambda: (None, "the secrets module is absent"))
    [row] = [r for r in provider.status() if r.name == "mail section"]
    assert row.level == "warn" and "secrets module is absent" in row.text
