"""A module's request whose words are longer than one message takes (`allow.in_parts`):
the words go out whole, in parts that take no reply, then a question of their own that
holds none of them; the row reads `untold` until that question went; a part not taken
leaves it `untold` naming the part, and a later call sends only what is missing; one
call at a time sends it. comms is a stand-in, as in test_approvals."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from moxi import exit as exits

from moxi_launcher import allow, approvals, cli, store
from test_approvals import (CONNECTOR, DIGEST, ME, MODULE, FakeComms, ask, reply, row_of,
                            set_row)
from test_approvals import comms, isolated  # noqa: F401 -- the stand-ins
from test_ask_no_agent import MarkComms, marks, unattended  # noqa: F401 -- the stand-ins

#: The most characters comms takes in one message, its own lines included.
COMMS_CAP = 16000


def letters(count: int) -> str:
    return "".join(chr(ord("a") + n % 26) for n in range(count))


def between(text: str) -> str:
    """What a part holds between the launcher's first and last line."""
    return "\n".join(text.split("\n")[1:-1])


def parts_and_question(sent) -> tuple[list, object]:
    *parts, question = sent
    return parts, question


class Comms(FakeComms):
    """comms as test_approvals' stand-in, which refuses the parts named in `refuse` once,
    calls `on_part(number)` before it takes a part, answers `replies_to` only with the
    replies to the message asked about, and can be called from two threads."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.refuse: set[int] = set()
        self.on_part = None
        self.lock = threading.RLock()

    def send(self, sender, to, text, *, posture, reply_to=None, **kwargs):
        number = int(text.split(" ", 2)[1]) if text.startswith("Part ") else None
        if number is not None and self.on_part is not None:
            self.on_part(number)
        if number in self.refuse:
            self.refuse.discard(number)
            return SimpleNamespace(message_id=None, outcome="refused", refusal=SimpleNamespace(
                code="too-long", text="the message is too long"))
        time.sleep(0.005)
        with self.lock:
            return super().send(sender, to, text, posture=posture, reply_to=reply_to)

    def new_id(self) -> str:
        with self.lock:
            return super().new_id()

    def replies_to(self, identity, reply_to, author, **kwargs):
        return tuple(r for r in self.replies.get(author, ()) if r["reply_to"] == reply_to)


class Killed(BaseException):
    """The process is stopped where this is raised."""


@pytest.fixture
def parted(monkeypatch) -> Comms:
    found = Comms()
    monkeypatch.setattr(allow, "comms_api", lambda: (found, ""))
    return found


# -- the cut -------------------------------------------------------------------------------


def test_words_one_message_takes_go_as_one_message(parted):
    words = letters(allow.PART_CAP)
    asked = ask(words=words)
    [sent] = parted.sent
    assert asked.outcome == approvals.ASKED and words in sent.text
    assert row_of(asked.id).allow_parts is None


def test_one_character_more_goes_in_two_parts_whole_at_the_border(parted):
    words = letters(allow.PART_CAP - 1) + "\n" + " tail"
    asked = ask(words=words)
    parts, question = parts_and_question(parted.sent)
    assert (asked.outcome, asked.state) == (approvals.ASKED, allow.ASKED)
    assert [between(p.text) for p in parts] == [words[:allow.PART_CAP],
                                                words[allow.PART_CAP:]]
    assert between(parts[0].text).endswith("\n") and between(parts[1].text) == " tail"
    for number, part in enumerate(parts, 1):
        assert part.text.startswith(f"Part {number} of 2 of request {asked.id}, {MODULE}'s")
        assert part.text.endswith(f"\nEnd of part {number} of 2 of request {asked.id}.")
        assert part.posture == allow.POSTURE_NONE and part.to == CONNECTOR
        assert len(part.text) <= COMMS_CAP
    assert question.posture == allow.POSTURE_OPEN
    assert "The whole text is in the 2 parts before this one" in question.text
    held = json.loads(row_of(asked.id).allow_parts)
    assert held == {"door": CONNECTOR, "n": 2,
                    "taken": {"1": str(int(parted.next_id) - 2),
                              "2": str(int(parted.next_id) - 1)}}
    assert f"its words went first in 2 parts: comms:{held['taken']['1']}" in "\n".join(
        asked.lines)
    assert [r.what for r in parted.rings] == [allow.RING_REQUEST]


def test_the_longest_words_fill_ten_parts_and_each_stays_under_comms_cap(parted):
    words = letters(approvals.words_limit())
    ask(words=words)
    parts, _question = parts_and_question(parted.sent)
    assert len(parts) == allow.PARTS_CAP
    assert max(len(p.text) for p in parts) <= COMMS_CAP


# -- the question --------------------------------------------------------------------------


LONG = "/usr/bin/python3 -m http.server " + " ".join(f"--flag-{n}" for n in range(4000))
SERVICES = "\n".join(["services/nightly, a timer", f"  runs:  {LONG}",
                      "  when:  every 30m"])
#: The core's words for a change of a setting, in its own form: what, the setting, and
#: both whole values, the new one long.
CORE = ("An agent asks to change a setting that starts programs on a schedule.\n"
        "setting: services timers\nbefore: not set (the default)\n"
        f"after: {json.dumps({'nightly': LONG})}")
WATCH = "\n".join(["services/nightly is running and you never approved it. It runs:",
                   f"    runs:  {LONG}", "Moxi left it running.",
                   "Answer yes to this message and Moxi approves it as shown here."])


@pytest.mark.parametrize("words", [SERVICES, CORE, WATCH], ids=["services", "core",
                                                                 "watch"])
def test_the_question_names_what_and_the_parts_and_holds_none_of_the_block(parted, words):
    asked = ask(words=words)
    parts, question = parts_and_question(parted.sent)
    first, *rest = words.split("\n")
    assert question.text.startswith(f"{MODULE} asks: {first}\nThe whole text is in the "
                                    f"{len(parts)} parts before this one, request {asked.id}")
    assert "Read all of them, in order, and put them to the user" in question.text
    assert "A yes is to all of it." in question.text
    assert 'says to answer "this message", answer this question' in question.text
    assert f"moxi launcher answer {asked.id} yes (or no)" in question.text
    for line in rest:
        assert line.strip()[:40] not in question.text
    assert "".join(between(p.text) for p in parts) == words


def test_a_first_line_over_the_cap_is_cut_and_points_at_part_one(parted):
    words = "w" * 300 + "\n" + letters(allow.PART_CAP)
    ask(words=words)
    parts, question = parts_and_question(parted.sent)
    head = question.text.split("\n")[0]
    assert head == (f"{MODULE} asks: {'w' * allow.SUBJECT_CAP}... (cut here; the whole is "
                    "in part 1)")
    assert "w" * (allow.SUBJECT_CAP + 1) not in question.text


def test_a_yes_to_the_question_counts_and_a_reply_to_a_part_is_not_read(parted):
    asked = ask(words=letters(allow.PART_CAP + 1))
    row = row_of(asked.id)
    part = json.loads(row.allow_parts)["taken"]["1"]
    to_part = reply(parted, row, "yes")
    to_part["reply_to"] = part
    assert approvals.read_approval(MODULE, asked.id).state == allow.ASKED
    reply(parted, row, "yes")
    assert approvals.read_approval(MODULE, asked.id).state == allow.ALLOWED
    assert approvals.use_approval(MODULE, asked.id, DIGEST).outcome == approvals.USED


# -- a stop in the middle ------------------------------------------------------------------


def test_a_part_not_taken_leaves_it_untold_and_a_later_ask_sends_only_what_is_missing(
        parted):
    words = letters(2 * allow.PART_CAP + 1)
    parted.refuse = {2}
    first = ask(words=words)
    assert (first.outcome, first.state, first.later) == (approvals.NO_DOOR, allow.UNTOLD,
                                                         True)
    assert "part 2 of 3 was not taken by claude-app (too-long" in first.why
    assert [p.text.split(" ", 2)[1] for p in parted.sent] == ["1"]
    again = ask(words=words)
    assert (again.outcome, again.id, again.state) == (approvals.ASKED, first.id,
                                                      allow.ASKED)
    parts, question = parts_and_question(parted.sent)
    assert [p.text.split(" ", 2)[1] for p in parts] == ["1", "2", "3"]
    assert "".join(between(p.text) for p in parts) == words
    assert question.posture == allow.POSTURE_OPEN


def test_a_new_door_gets_every_part_again(parted):
    words = letters(2 * allow.PART_CAP + 1)
    parted.refuse = {3}
    first = ask(words=words)
    assert first.outcome == approvals.NO_DOOR
    parted.connector = "claude-web"
    parted.sent.clear()
    again = ask(words=words)
    assert again.id == first.id and again.outcome == approvals.ASKED
    assert [p.to for p in parted.sent] == ["claude-web"] * 4
    assert json.loads(row_of(first.id).allow_parts)["door"] == "claude-web"


def test_a_stop_after_some_parts_leaves_it_untold_never_asked(parted):
    words = letters(3 * allow.PART_CAP)

    def stop(number):
        if number == 3:
            raise Killed

    parted.on_part = stop
    with pytest.raises(Killed):
        ask(words=words)
    conn = store.connect()
    try:
        [row] = store.requests_open(conn, module=MODULE, digest=DIGEST)
    finally:
        conn.close()
    assert (row.allow, row.allow_why) == (allow.UNTOLD, approvals.PARTS_WHY)
    assert sorted(json.loads(row.allow_parts)["taken"]) == ["1", "2"]
    parted.on_part = None
    again = ask(words=words)
    assert (again.outcome, again.id) == (approvals.ASKED, row.declaration_id)
    assert [p.text.split(" ", 2)[1] for p in parted.sent[:-1]] == ["1", "2", "3"]


def test_two_callers_at_once_send_each_part_once(parted):
    words = letters(2 * allow.PART_CAP)
    got: list = []
    calls = [threading.Thread(target=lambda: got.append(ask(words=words)))
             for _ in range(2)]
    for call in calls:
        call.start()
    for call in calls:
        call.join(30)
    assert sorted(a.outcome for a in got) == [approvals.AGAIN, approvals.ASKED]
    assert len({a.id for a in got}) == 1
    parts, question = parts_and_question(parted.sent)
    assert [p.text.split(" ", 2)[1] for p in parts] == ["1", "2"]
    assert question.posture == allow.POSTURE_OPEN


#: Words that fit one message, about the act a long request asks about: the agent's own
#: block, where the watch's message about it carries more.
SHORT = "services/nightly, a timer\n  runs:  nightly-backup\n  when:  every 30m"


def numbers(sent) -> list[str]:
    """The numbers of the parts in `sent`, in the order they went."""
    return [m.text.split(" ", 2)[1] for m in sent if m.text.startswith("Part ")]


def waits_for_the_lock(monkeypatch, name: str) -> threading.Event:
    """Set once the thread `name` asks for the parts lock."""
    waits = threading.Event()
    parts_lock = approvals._parts_lock

    def lock():
        if threading.current_thread().name == name:
            waits.set()
        return parts_lock()

    monkeypatch.setattr(approvals, "_parts_lock", lock)
    return waits


def held_at_part_one(parted, until: threading.Event) -> threading.Event:
    """Set when the thread `long` is about to send part 1, which it then holds until
    `until` is set (or 5 s)."""
    sending = threading.Event()

    def on_part(number):
        if threading.current_thread().name == "long" and number == 1:
            sending.set()
            until.wait(5)

    parted.on_part = on_part
    return sending


def calls(got: dict, short_digest: str = DIGEST) -> dict[str, threading.Thread]:
    """A call with long words and one with `SHORT` under `short_digest`, not yet started;
    each puts its outcome in `got` under its name."""
    words = letters(2 * allow.PART_CAP)
    return {
        "long": threading.Thread(name="long", target=lambda: got.update(
            long=ask(words=words))),
        "short": threading.Thread(name="short", target=lambda: got.update(
            short=ask(words=SHORT, digest=short_digest))),
    }


def test_a_shorter_call_under_the_same_digest_sends_no_part_and_gets_again(
        parted, monkeypatch):
    got: dict = {}
    threads = calls(got)
    sending = held_at_part_one(parted, waits_for_the_lock(monkeypatch, "short"))
    threads["long"].start()
    assert sending.wait(10)
    threads["short"].start()
    for thread in threads.values():
        thread.join(30)
    assert numbers(parted.sent) == ["1", "2"]
    assert got["long"].outcome == approvals.ASKED
    assert (got["short"].outcome, got["short"].id) == (approvals.AGAIN, got["long"].id)
    assert got["short"].state == allow.ASKED
    assert "its question was not sent" not in "\n".join(got["short"].lines)


def test_a_shorter_call_that_looked_before_the_long_row_was_made_sends_no_part(
        parted, monkeypatch):
    got: dict = {}
    threads = calls(got)
    sending = held_at_part_one(parted, waits_for_the_lock(monkeypatch, "short"))
    inside = threading.Event()
    own_ask = approvals._ask

    def looked_first(*args, **kwargs):
        if threading.current_thread().name == "short" and not inside.is_set():
            inside.set()
            sending.wait(10)
        return own_ask(*args, **kwargs)

    monkeypatch.setattr(approvals, "_ask", looked_first)
    threads["short"].start()
    assert inside.wait(10)
    threads["long"].start()
    for thread in threads.values():
        thread.join(30)
    assert numbers(parted.sent) == ["1", "2"]
    assert got["long"].outcome == approvals.ASKED
    assert (got["short"].outcome, got["short"].id) == (approvals.AGAIN, got["long"].id)


def test_a_short_question_about_another_act_waits_for_no_long_one(parted):
    got: dict = {}
    threads = calls(got, short_digest="sha256:9a8b7c6d")
    answered = threading.Event()
    sending = held_at_part_one(parted, answered)
    threads["long"].start()
    assert sending.wait(10)
    threads["short"].start()
    threads["short"].join(4)
    shorter_first = "short" in got
    answered.set()
    threads["long"].join(30)
    assert shorter_first
    assert (got["short"].outcome, got["long"].outcome) == (approvals.ASKED,
                                                           approvals.ASKED)
    assert got["short"].id != got["long"].id
    assert numbers(parted.sent) == ["1", "2"]


class TwoDaysOn(datetime):
    """The clock two days on, past any request's wait."""

    @classmethod
    def now(cls, tz=None):
        return datetime.now(tz) + timedelta(days=2)


@pytest.mark.parametrize("meanwhile", ["ended", "answered", "out of time"])
def test_a_request_over_before_its_question_gets_none(parted, monkeypatch, meanwhile):
    words = letters(2 * allow.PART_CAP)
    note_parts = allow._note_parts

    def noted(row, door, count, taken):
        done = note_parts(row, door, count, taken)
        if len(taken) == count:
            if meanwhile == "ended":
                approvals.end_approval(MODULE, row.declaration_id, "not needed now")
            elif meanwhile == "out of time":
                monkeypatch.setattr(allow, "datetime", TwoDaysOn)
            else:
                set_row(row.declaration_id, allow=allow.ALLOWED, allow_why=None)
        return done

    monkeypatch.setattr(allow, "_note_parts", noted)
    asked = ask(words=words)
    assert (asked.outcome, asked.later) == (approvals.NO_DOOR, False)
    lines = "\n".join(asked.lines)
    assert f"request {asked.id} is " in lines and "its question was not sent" in lines
    assert ("is out of time now" in lines) == (meanwhile == "out of time")
    assert all(p.posture == allow.POSTURE_NONE for p in parted.sent)
    assert parted.rings == []


# -- through the teller, and with no agent ---------------------------------------------------


class TellerComms(Comms):
    """comms with no name of the caller's: the parts and the notice go by the teller."""

    def tell_operator(self, module, name, key, text, ring_line, *, ring=True):
        self.told.append(SimpleNamespace(key=tuple(key), to=[self.connector], text=text,
                                         ring=ring, name=name))
        return SimpleNamespace(why="", told=SimpleNamespace(
            key=tuple(key), state="sent", why="", already_told=False,
            sends=(SimpleNamespace(message_id=self.new_id(), state="sent"),)))


def test_with_no_name_of_its_own_the_parts_go_by_the_teller_unrung(monkeypatch):
    teller = TellerComms(own=None)
    monkeypatch.setattr(allow, "comms_api", lambda: (teller, ""))
    words = "services/nightly, a timer\n" + letters(allow.PART_CAP)
    asked = ask(words=words)
    assert (asked.outcome, asked.state) == (approvals.ASKED, allow.ASKED)
    *parts, notice = teller.told
    assert [p.key for p in parts] == [("allow", asked.id, "part", CONNECTOR, str(n), "1")
                                      for n in (1, 2)]
    assert {(p.name, p.ring) for p in parts} == {(allow.SENDER, False)}
    assert "".join(between(p.text) for p in parts) == words
    assert notice.key == ("allow", asked.id, "notice")
    assert notice.text.startswith(f"{MODULE} asks: ") and words[:200] not in notice.text
    assert teller.sent == [] and [r.what for r in teller.rings] == [allow.RING_REQUEST]


def test_with_no_agent_the_parts_take_no_reply_and_the_question_does(marks):  # noqa: F811
    words = "services/nightly, a timer\n" + letters(allow.PART_CAP)
    asked = unattended(words=words)
    assert (asked.outcome, asked.state, asked.replies) == (approvals.ASKED, allow.ASKED,
                                                           True)
    *parts, question = marks.told
    assert [p.replies_until for p in parts] == [None, None]
    assert [p.key[2] for p in parts] == ["part", "part"]
    row = row_of(asked.id)
    assert question.key == ("allow", asked.id, "ask", "1")
    assert question.replies_until == allow.until_of(row, {}).timestamp()
    assert allow.QUOTE_THEM in question.text and words[:200] not in question.text
    assert "".join(between(p.text) for p in parts) == words
    assert row.allow_ask == str(marks.next_id)
    assert [r.what for r in marks.rings] == [allow.RING_REQUEST]


def test_the_log_shows_a_long_request_s_first_line_and_its_length(capsys, parted):
    asked = ask(words=SERVICES)
    capsys.readouterr()
    assert cli.main(["log", "--table", "declarations"]) == exits.OK
    line = next(line for line in capsys.readouterr().out.splitlines() if asked.id in line)
    assert (f"request of {MODULE}: services/nightly, a timer ({len(SERVICES)} characters)"
            in line)
    assert "--flag-1" not in line and ME
