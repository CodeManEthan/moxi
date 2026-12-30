"""A module's request that no agent asks (`ask_approval(no_agent=True)`): the module's
words alone go under the launcher's send-only name, marked as taking replies, to the chat
or the operator's lane; only the user's own answer counts; nobody is told; a yes typed to
an agent counts only from when its session was shown the request; and the mark comes off
when the request is over."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from moxi import exit as exits

from moxi_launcher import allow, api, approvals, first, store
from test_approvals import (CONNECTOR, DIGEST, ME, MODULE, OTHER, SID, WORDS, FakeComms,
                            FakeSessions, answer_cli, message, reply, row_of)
from test_approvals import isolated  # noqa: F401 -- the autouse stand-ins

COMMAND = ["moxi", "services", "enable", "nightly"]


class MarkComms(FakeComms):
    """comms at interface 13: `tell` keeps `replies_until` and gives it back on the send
    (None with `unmarked`), `keeps_marked_replies` says `keeps_marks` (raising it when it
    is an exception), each key is told once, and `end_replies` is kept."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.keeps_marks: object = True
        self.unmarked = False
        self.state = "sent"
        self.keys: dict = {}
        self.ended: list = []

    def keeps_marked_replies(self, **kwargs):
        if isinstance(self.keeps_marks, BaseException):
            raise self.keeps_marks
        return self.keeps_marks

    def tell(self, module, name, key, to, text, *, replies_until=None, **kwargs):
        key = tuple(key)
        if key in self.keys:
            return SimpleNamespace(**{**vars(self.keys[key]), "already_told": True})
        self.told.append(SimpleNamespace(key=key, to=list(to), text=text, name=name,
                                         replies_until=replies_until))
        sends = ((SimpleNamespace(message_id=self.new_id(), state="sent",
                                  replies_until=None if self.unmarked else replies_until),)
                 if self.state == "sent" else ())
        told = SimpleNamespace(key=key, state=self.state, why="", sends=sends,
                               already_told=False)
        self.keys[key] = told
        return told

    def end_replies(self, module, name, message_id, **kwargs):
        self.ended.append((module, name, str(message_id)))
        return True


@pytest.fixture
def marks(monkeypatch) -> MarkComms:
    found = MarkComms(own=None)
    monkeypatch.setattr(allow, "comms_api", lambda interface=None: (found, ""))
    return found


@pytest.fixture
def quoting(monkeypatch, marks):
    sessions = FakeSessions()
    monkeypatch.setattr(allow, "sessions_api", lambda interface=None: sessions)
    monkeypatch.setattr(allow, "session_here",
                        lambda env=None: allow.Session("claude", SID, window=True))
    return sessions


def unattended(**kwargs):
    return approvals.ask_approval(MODULE, kwargs.pop("words", WORDS), DIGEST, COMMAND,
                                  env={}, no_agent=True, **kwargs)


def agent_ask(env=None, **kwargs):
    return approvals.ask_approval(MODULE, "the agent's own words", DIGEST, COMMAND,
                                  env=env or {}, **kwargs)


def declarations() -> list[store.Declaration]:
    conn = store.connect()
    try:
        return [row for row in store.declarations_asked(conn)]
    finally:
        conn.close()


def tick(marks):
    conn = store.connect()
    try:
        lines = allow.read_at_tick(conn, found={}, api=marks)
        return lines + allow.tell_at_tick(conn, marks, api=marks)
    finally:
        conn.close()


# -- the send ------------------------------------------------------------------------------


def test_it_sends_the_module_s_words_alone_marked_until_the_request_ends(marks):
    asked = unattended()
    assert (asked.outcome, asked.state, asked.replies, asked.asker) == (
        approvals.ASKED, allow.ASKED, True, None)
    [told] = marks.told
    assert (told.name, told.to, told.text) == (allow.SENDER, [CONNECTOR], WORDS)
    assert told.key == ("allow", asked.id, "ask", "1")
    row = row_of(asked.id)
    assert told.replies_until == allow.until_of(row, {}).timestamp()
    assert (row.allow_to, row.allow_door, row.allow_ask) == (
        allow.SENDER, CONNECTOR, marks.told and str(marks.next_id))
    assert (row.allow_asker, allow.shown_of(row)) == (None, {})
    assert marks.sent == [] and [r.what for r in marks.rings] == [allow.RING_REQUEST]


def test_the_operator_s_lane_takes_it_unrung_and_a_door_naming_an_agent_is_passed(marks):
    unattended(found={allow.DOOR: "operator"})
    assert marks.told[-1].to == ["operator"] and marks.rings == []
    approvals.end_approval(MODULE, marks.told[-1].key[1], "test")
    unattended(found={allow.DOOR: OTHER})
    assert marks.told[-1].to == [CONNECTOR]


@pytest.mark.parametrize("change", ["no-keeps", "keeps-false", "terminal", "no-connector",
                                    "no-comms"])
def test_where_it_can_t_go_for_good_nothing_is_sent_or_kept(marks, monkeypatch, change):
    found = {}
    if change == "no-keeps":
        monkeypatch.delattr(MarkComms, "keeps_marked_replies")
    elif change == "keeps-false":
        marks.keeps_marks = False
    elif change == "terminal":
        found = {allow.DOOR: allow.TERMINAL}
    elif change == "no-connector":
        marks.connector = None
    else:
        monkeypatch.setattr(allow, "comms_api",
                            lambda interface=None: (None, "comms is not installed"))
    asked = unattended(found=found)
    assert (asked.id, asked.outcome, asked.later) == (None, approvals.NO_DOOR, False)
    assert asked.why and marks.told == [] and declarations() == []


def test_with_comms_down_it_stays_untold_and_the_next_call_sends_the_same_request(marks):
    marks.keeps_marks = OSError("comms' daemon is not running")
    first = unattended()
    assert (first.outcome, first.state, first.later) == (
        approvals.NO_DOOR, allow.UNTOLD, True)
    assert marks.told == []
    marks.keeps_marks = True
    again = unattended()
    assert (again.id, again.outcome, again.state) == (first.id, approvals.ASKED, allow.ASKED)
    assert len(marks.told) == 1


def test_a_try_comms_ended_with_nothing_posted_is_followed_by_the_next_key(marks):
    marks.state = "incomplete"
    first = unattended()
    assert (first.outcome, first.later) == (approvals.NO_DOOR, True)
    marks.state = "sent"
    again = unattended()
    assert again.id == first.id and again.outcome == approvals.ASKED
    assert [t.key[-1] for t in marks.told] == ["1", "2"]
    assert unattended().outcome == approvals.AGAIN and len(marks.told) == 2


def test_a_send_posted_without_its_mark_reads_as_no_reply(marks):
    marks.unmarked = True
    asked = unattended()
    assert (asked.outcome, asked.replies, asked.door) == (approvals.ASKED, False, None)
    assert any(line.startswith("no reply is read: ") for line in asked.lines)
    assert row_of(asked.id).allow_door == allow.TERMINAL


# -- the answer ----------------------------------------------------------------------------


def test_the_user_s_plain_yes_counts_nobody_is_told_and_the_mark_comes_off(marks):
    asked = unattended()
    reply(marks, row_of(asked.id), "yes", author="operator")
    told_before = len(marks.told)
    lines = tick(marks)
    assert f"allow list: request {asked.id} allowed" in lines
    assert len(marks.told) == told_before
    assert marks.ended == [(allow.MODULE, allow.SENDER, row_of(asked.id).allow_ask)]
    used = approvals.use_approval(MODULE, asked.id, DIGEST)
    assert used.outcome == approvals.USED and len(marks.ended) == 2


def test_the_chat_s_yes_counts_only_with_the_person_s_words(marks):
    asked = unattended()
    reply(marks, row_of(asked.id), "yes", author=CONNECTOR, tier="agent", person=False)
    assert approvals.read_approval(MODULE, asked.id).state == allow.ASKED
    reply(marks, row_of(asked.id), 'yes, they said "yes turn it on"', author=CONNECTOR,
          tier="agent", person=False)
    assert approvals.read_approval(MODULE, asked.id).state == allow.ALLOWED


@pytest.mark.parametrize("door", [None, OTHER])
@pytest.mark.parametrize("text", ["yes", 'yes, they said "yes"'])
def test_an_agent_s_reply_is_never_a_yes(marks, door, text):
    asked = unattended(found={allow.DOOR: door} if door else {})
    reply(marks, row_of(asked.id), text, author=OTHER, tier="agent", person=False)
    found = approvals.read_approval(MODULE, asked.id)
    assert found.state == allow.ASKED


def test_an_end_and_an_expiry_take_the_mark_off_and_tell_nobody(marks):
    asked = unattended()
    ended = approvals.end_approval(MODULE, asked.id, "the row changed", teller=marks)
    assert ended.outcome == approvals.ENDED and len(marks.ended) == 1
    assert "nobody was told: no agent asked it" in ended.lines
    other = approvals.ask_approval(MODULE, WORDS, "sha256:other", COMMAND, env={},
                                   no_agent=True)
    later = store.parse_time(row_of(other.id).created_at).timestamp() + 25 * 3600
    from datetime import datetime, timezone

    found = approvals.read_approval(MODULE, other.id,
                                    at=datetime.fromtimestamp(later, timezone.utc))
    assert found.state == allow.EXPIRED and len(marks.ended) == 2


# -- who asks ------------------------------------------------------------------------------


def test_a_typed_yes_counts_only_after_an_agent_was_shown_the_request(capsys, quoting,
                                                                      marks):
    asked = unattended()
    quoting.records = [message("yes", time.time() + 1)]
    code, out, err = answer_cli(capsys, asked.id, "yes", "--said", "yes")
    out += err
    assert code == exits.REFUSED
    assert ("Not counted: no agent asked this here: show it to them first with "
            f"{api._shell_command(COMMAND)}, then ask.") in out
    assert row_of(asked.id).allow == allow.ASKED
    before = time.time() - 30
    taken = agent_ask()
    assert (taken.id, taken.outcome, taken.asker) == (asked.id, approvals.AGAIN, ME)
    assert len(marks.told) == 1 and marks.sent == []
    quoting.records = [message("yes", before)]
    code, out, err = answer_cli(capsys, asked.id, "yes", "--said", "yes")
    assert code == exits.REFUSED and "they sent that message before the request" in out + err
    quoting.records = [message("yes", before), message("yes", time.time() + 5)]
    code, out, err = answer_cli(capsys, asked.id, "yes", "--said", "yes")
    assert code == exits.OK, out + err
    assert approvals.read_approval(MODULE, asked.id).state == allow.ALLOWED


def test_a_session_with_no_comms_name_is_known_by_its_id_not_the_user_s_name(
        capsys, quoting, marks, monkeypatch):
    """Two sessions of one OS user with no comms name: a yes typed in the one that never
    showed the request doesn't count from the other's showing."""
    here = {"id": "session-a"}
    monkeypatch.setattr(first, "actor", lambda env=None: "the-os-user")
    monkeypatch.setattr(first, "comms_name", lambda env=None: None)
    monkeypatch.setattr(allow, "session_here",
                        lambda env=None: allow.Session("claude", here["id"], window=True))
    asked = unattended()
    taken = agent_ask()
    assert (taken.id, taken.outcome) == (asked.id, approvals.AGAIN)
    assert set(allow.shown_of(row_of(asked.id))) == {"session:session-a"}
    here["id"] = "session-b"
    quoting.records = [message("yes", time.time() + 5)]
    code, out, err = answer_cli(capsys, asked.id, "yes", "--said", "yes")
    assert code == exits.REFUSED and "no agent asked this here" in out + err
    assert row_of(asked.id).allow == allow.ASKED
    here["id"] = "session-a"
    code, out, err = answer_cli(capsys, asked.id, "yes", "--said", "yes")
    assert code == exits.OK, out + err
    assert approvals.read_approval(MODULE, asked.id).state == allow.ALLOWED


def test_with_neither_a_session_id_nor_a_comms_name_nothing_is_noted(marks, monkeypatch):
    monkeypatch.setattr(first, "actor", lambda env=None: "the-os-user")
    monkeypatch.setattr(first, "comms_name", lambda env=None: None)
    monkeypatch.setattr(allow, "session_here",
                        lambda env=None: allow.Session("claude", None))
    asked = unattended()
    agent_ask()
    row = row_of(asked.id)
    assert (row.allow_asker, allow.shown_of(row)) == ("the-os-user", {})
    assert allow.shown_since(row, None, None) is None


def test_the_agent_that_takes_it_on_is_told_of_the_answer(marks):
    asked = unattended()
    agent_ask(env={"ASKER": OTHER})
    agent_ask(env={"ASKER": ME})
    assert row_of(asked.id).allow_asker == OTHER
    reply(marks, row_of(asked.id), "no", author="operator")
    conn = store.connect()
    try:
        assert allow.read_at_tick(conn, found={}, api=marks) == [
            f"allow list: request {asked.id} refused"]
        assert marks.ended == []
        assert all(t.key[2] == "ask" for t in marks.told)
    finally:
        conn.close()
    assert tick(marks) == []
    assert marks.ended == [(allow.MODULE, allow.SENDER, row_of(asked.id).allow_ask)]
    [told] = [t for t in marks.told if t.key[:2] == ("allow", asked.id)
              and t.key[2] != "ask"]
    assert told.to == [OTHER] and told.text.startswith("refused: ")


def test_an_agent_s_untold_request_is_sent_now_by_the_call_no_agent_makes(marks,
                                                                          monkeypatch):
    plain = FakeComms(own=None, connector=None)
    monkeypatch.setattr(allow, "comms_api", lambda interface=None: (plain, ""))
    first = agent_ask()
    assert first.state == allow.UNTOLD
    monkeypatch.setattr(allow, "comms_api", lambda interface=None: (marks, ""))
    sent = unattended()
    assert (sent.id, sent.outcome, sent.asker) == (first.id, approvals.ASKED, ME)
    assert marks.told[0].text == "the agent's own words"


def test_an_agent_s_request_waiting_at_a_door_is_given_back_and_nothing_sent(marks):
    marks.own = ME
    first = agent_ask()
    assert first.state == allow.ASKED and len(marks.sent) == 1
    again = unattended()
    assert (again.id, again.outcome, again.asker, again.replies) == (
        first.id, approvals.AGAIN, ME, True)
    assert marks.told == [] and len(marks.sent) == 1
