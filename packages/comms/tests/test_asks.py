"""The questions a send puts to the user: `--ask`, `--asks` and `--on`, the gate on a
message to a person that wants an answer, and the hand-off of a reply from a person or
that carries the operator's words.

comms records no question itself: a module plugs into `moxi.comms.asks`. Every test here
plugs in a stub provider, so comms is tested alone.
"""

from __future__ import annotations

import json
import logging
import os
from importlib.metadata import entry_points
from types import SimpleNamespace

import pytest
from conftest import wait_until, write_config

from moxi import modules
from moxi import store as moxi_store
from moxi_comms import api, asks, kept_asks, sending, store, words
from moxi_comms.claimhold import ClaimServer
from moxi_comms.config import APP_NAMES
from moxi_comms.mcp import tools as mcp_tools

PLANNER = dict(name="planner")
BLOCK = ("Questions kept in rounds (answer by id):\nNew, recorded as this message is "
         "sent:\n- Which branch?")

#: The group's real read, kept before the autouse fixture `no_asks_provider` stands it in.
REAL_ENTRIES = asks._entries


@pytest.fixture
def backend():
    """The operator's lane is the local backend's."""
    return "local"


class Stub:
    """A provider: answers as told, and keeps every call."""

    def __init__(self):
        self.calls = []
        self.uses_rounds = True
        self.refusal = None
        self.block = BLOCK
        self.notes = []
        self.recorded = {"lines": ["recorded as moxi P7"], "failed": None, "commands": []}
        self.marked = {"lines": ["marked answered: moxi P7"], "failed": None,
                       "commands": []}
        #: Whether its answer says it read the request's `see`; None leaves the key out.
        self.see = None

    def prepare(self, request):
        self.calls.append(("prepare", request))
        answer = {"refusal": self.refusal, "uses_rounds": self.uses_rounds,
                  "block": self.block, "notes": list(self.notes), "plan": {"n": 1}}
        if self.see is not None:
            answer["see"] = self.see
        return answer

    def record(self, plan, message_id):
        self.calls.append(("record", plan, message_id))
        return self.recorded

    def replied(self, reply):
        self.calls.append(("replied", reply))
        return self.marked

    def of(self, kind):
        return [c for c in self.calls if c[0] == kind]


class Entry:
    name = "stub"

    def __init__(self, target):
        self.target = target

    def load(self):
        return self.target


@pytest.fixture
def stub(monkeypatch):
    found = Stub()
    monkeypatch.setattr(asks, "_entries", lambda: [Entry(found)])
    monkeypatch.setattr(asks, "_found", [])
    return found


@pytest.fixture
def no_provider(monkeypatch):
    monkeypatch.setattr(asks, "_entries", lambda: [])
    monkeypatch.setattr(asks, "_found", [])


def operator_env() -> dict:
    return {"MOXI_COMMS_OPERATOR": "900001"}


def posted(rig):
    return rig.record.history(rig.names_channel)


def body_of(msg) -> str:
    return msg.content.split("\n", 1)[1]


def send(rig, to, *flags, posture="once", text="Which branch should I take?"):
    return rig.send(to, text, *flags, sender=PLANNER, posture=posture,
                    env={"MOXI_COMMS_GLOBAL": "1"})


@pytest.fixture
def planner(rig):
    return rig.shim(name="planner", global_=True)


def speech_binding(name="operator"):
    """`name` bound as voice binds the user: the `speech` kind, a person."""
    return ClaimServer(name, "global", kind="speech", global_=True, arm=True).start()


# --------------------------------------------------------------------------- the gate

@pytest.mark.parametrize("posture", ["once", "open", "optional"])
def test_a_message_to_the_user_that_wants_an_answer_names_its_questions(
        rig, stub, planner, posture):
    before = len(posted(rig))
    code, out = send(rig, "operator", posture=posture)
    assert code == 3, out
    assert "operator is a person" in out and "--ask" in out and "--posture none" in out
    assert "A reply with no --posture is never checked." in out
    assert out.rstrip().endswith("Nothing was sent.")
    assert len(posted(rig)) == before
    (call,) = stub.of("prepare")
    assert call[1]["ask"] == [] and call[1]["asks"] == []
    assert call[1]["folder"] == os.getcwd()


def test_posture_none_passes_and_asks_nothing(rig, stub, planner):
    code, out = send(rig, "operator", posture="none")
    assert code == 0, out
    assert stub.calls == []


def test_an_agent_recipient_is_never_gated(rig, stub, planner):
    rig.shim(name="reviewer", global_=True)
    code, out = send(rig, "reviewer")
    assert code == 0, out
    assert stub.calls == []


def test_the_chat_alone_is_not_the_user(rig, stub, planner):
    code, out = send(rig, "claude-app", "--new-name")
    assert code == 0, out
    assert stub.calls == []


def test_the_chat_with_the_user_is_gated(rig, stub, planner):
    code, out = send(rig, "claude-app,operator", "--new-name")
    assert code == 3 and "operator is a person" in out, out


def test_a_connector_kind_binding_is_the_chat(rig, stub, planner):
    server = ClaimServer("phone", "global", kind="connector", global_=True,
                         arm=True).start()
    try:
        code, out = send(rig, "phone")
    finally:
        server.stop()
    assert code == 0, out
    assert stub.calls == []


@pytest.mark.parametrize("listed", [True, False])
def test_every_name_the_connector_acts_for_sends_as_the_chat(rig, stub, planner, listed):
    """A name of `[connector] identities` is one of the chat's, as `identity` and the app
    names are: its sends count as a person's, so its question to the user isn't gated."""
    rig.shim(name="claude-call", global_=True)      # bound before the config names it
    if listed:
        write_config(None, '[connector]\nidentities = ["claude-call"]\n')
    assert sending._chat_names(SimpleNamespace(env=dict(os.environ))) == (
        {"claude-app", "claude-call"} if listed else {"claude-app"}) | set(APP_NAMES)
    code, out = rig.cli(["send", "--posture", "once", "operator",
                         "Which branch should I take?"], name="claude-call",
                        env={"MOXI_COMMS_GLOBAL": "1"})
    if listed:
        assert code == 0, out
    else:
        assert code == 3 and "operator is a person" in out, out


def test_the_user_bound_as_speech_is_gated(rig, stub, planner):
    server = speech_binding()
    try:
        assert wait_until(lambda: "operator" in rig.daemon.bindings)
        code, out = send(rig, "operator")
    finally:
        server.stop()
    assert code == 3 and "operator is a person" in out, out


def test_a_binding_of_another_person_kind_is_gated(rig, stub, planner):
    server = speech_binding("listener")
    try:
        code, out = send(rig, "listener")
    finally:
        server.stop()
    assert code == 3 and "listener is a person" in out, out


def test_a_reply_with_no_typed_posture_is_never_checked(rig, stub, planner):
    code, out = rig.cli(["send", "planner", "which one?", "--posture", "once"],
                        env=operator_env())
    assert code == 0, out
    ask = posted(rig)[-1].id
    code, out = rig.cli(["reply", ask, "the first"], name="planner",
                        env={"MOXI_COMMS_GLOBAL": "1"})
    assert code == 0, out
    assert stub.of("prepare") == []


def test_a_reply_with_a_typed_posture_is_gated(rig, stub, planner):
    code, out = rig.cli(["send", "planner", "status?", "--posture", "once"],
                        env=operator_env())
    assert code == 0, out
    note = posted(rig)[-1].id
    code, out = rig.cli(["send", "operator", "which one?", "--reply-to", note,
                         "--posture", "once"], name="planner",
                        env={"MOXI_COMMS_GLOBAL": "1"})
    assert code == 3 and "operator is a person" in out, out


def test_no_provider_leaves_the_gate_off_and_refuses_ask(rig, no_provider, planner):
    code, out = send(rig, "operator")
    assert code == 0, out
    code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 2 and "--ask: no module records questions" in out, out


def test_the_setting_off_leaves_the_gate_off_and_refuses_ask(rig, stub, planner):
    write_config(None, '[asks]\nperson_answers = "off"\n')
    code, out = send(rig, "operator")
    assert code == 0, out
    code, out = send(rig, "operator", "--asks", "moxi:P3")
    assert code == 2 and "--asks: no module records questions" in out, out
    assert stub.calls == []


def test_no_target_posts_with_the_note_and_question_lines(rig, stub, planner):
    stub.uses_rounds = False
    code, out = send(rig, "operator")
    assert code == 0, out
    assert asks.NO_TARGET_NOTE in out
    code, out = send(rig, "operator", "--ask", "Which branch?", "--ask", "And when?")
    assert code == 0, out
    assert body_of(posted(rig)[-1]).endswith(
        "\n\nQuestion: Which branch?\nQuestion: And when?")
    assert BLOCK not in posted(rig)[-1].content
    assert stub.of("record") == []


def test_a_failed_prepare_refuses_a_gated_send(rig, stub, planner):
    def broken(request):
        raise OSError("disk")

    stub.prepare = broken
    before = len(posted(rig))
    code, out = send(rig, "operator")
    assert code == 1, out
    assert "OSError: disk" in out
    assert out.rstrip().endswith("Nothing was sent.")
    assert len(posted(rig)) == before


# --------------------------------------------------------------------------- naming

def test_ask_is_checked_posted_with_the_block_and_recorded(rig, stub, planner):
    code, out = send(rig, "operator", "--ask", "Which branch?", "--on", "moxi")
    assert code == 0, out
    (prep,) = stub.of("prepare")
    assert prep[1] == {"sender": "planner", "ask": ["Which branch?"], "asks": [],
                       "on": "moxi", "folder": os.getcwd(), "to": ["operator"]}
    msg = posted(rig)[-1]
    assert body_of(msg) == "Which branch should I take?\n\n" + BLOCK
    (rec,) = stub.of("record")
    assert rec[1] == {"n": 1} and rec[2] == str(msg.id)
    lines = out.splitlines()
    assert lines[0].startswith(f"sent {msg.id}") and lines[1] == "recorded as moxi P7"


def test_the_request_names_every_recipient_the_send_resolved_once(rig, stub, planner):
    code, out = send(rig, "operator,herald,operator", "--ask", "Which branch?")
    assert code == 0, out
    (prep,) = stub.of("prepare")
    assert prep[1]["to"] == ["operator", "herald"]


def test_a_completed_call_reaches_a_provider_that_takes_it_and_no_other(
        monkeypatch, caplog):
    call = {"identity": "claude-app", "tool": "agents", "request": "r1", "start": 1.0,
            "end": 2.0, "seq": 2}
    without = Stub()
    monkeypatch.setattr(asks, "active", lambda env=None: without)
    asks.completed(call)
    assert without.calls == []
    got = []
    taker = Stub()
    taker.completed = got.append
    monkeypatch.setattr(asks, "active", lambda env=None: taker)
    asks.completed(call)
    assert got == [call] and got[0] is not call

    def fails(_call):
        raise RuntimeError("down")

    taker.completed = fails
    asks.completed(call)
    assert "the asks provider's completed failed" in caplog.text
    monkeypatch.setattr(asks, "active", lambda env=None: None)
    asks.completed(call)


def test_asks_refs_are_split_and_handed_on(rig, stub, planner):
    code, out = send(rig, "operator", "--asks", "moxi/cloud:Q2,moxi:P3", "--asks",
                     "moxi:P4")
    assert code == 0, out
    (prep,) = stub.of("prepare")
    assert prep[1]["asks"] == ["moxi/cloud:Q2", "moxi:P3", "moxi:P4"]
    assert len(stub.of("record")) == 1


def test_a_refusal_of_the_provider_posts_nothing(rig, stub, planner):
    stub.refusal = "moxi/ui-pages Q7 asked this already and is ruled as C36: x; leave it out"
    before = len(posted(rig))
    code, out = send(rig, "operator", "--ask", "Which Sessions prototype is the base?")
    assert code == 3, out
    assert "ruled as C36" in out and out.rstrip().endswith("Nothing was sent.")
    assert len(posted(rig)) == before
    assert stub.of("record") == []


def test_a_sentence_over_one_line_is_refused(rig, stub, planner):
    code, out = send(rig, "operator", "--ask", "Which?\nAnd when?")
    assert code == 2 and "runs over more than one line" in out, out
    assert stub.calls == []


def test_a_sentence_with_a_carriage_return_is_refused(rig, stub, planner):
    code, out = send(rig, "operator", "--ask", "First line\rSecond line")
    assert code == 2 and "runs over more than one line" in out, out
    assert stub.calls == []


def test_a_record_that_fails_after_the_post_says_so_and_exits_1(rig, stub, planner):
    stub.recorded = {"lines": [], "failed": "the round's log is locked",
                     "commands": ["moxi rounds ask moxi \"Which branch?\" --from comms:1"]}
    code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 1, out
    lines = out.splitlines()
    assert lines[0].startswith("sent ")
    assert "NOT recorded: the round's log is locked" in lines
    assert "moxi rounds ask moxi \"Which branch?\" --from comms:1" in lines


def kept_rows() -> dict:
    """The store's `kept_asks`: message id to who keeps its questions."""
    conn = store.open_read(check_step=True)
    try:
        return {str(mid): by for mid, by in conn.execute(
            "SELECT message_id, kept_by FROM kept_asks")}
    finally:
        conn.close()


def test_an_ask_the_provider_recorded_is_marked_as_kept_by_it(rig, stub, planner):
    code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 0, out
    assert kept_rows() == {str(posted(rig)[-1].id): "stub"}


def test_an_ask_recorded_in_part_is_marked_as_kept(rig, stub, planner):
    stub.recorded = {"lines": ["recorded as moxi P7"], "failed": "the round is closed",
                     "commands": ["moxi rounds ask moxi \"And when?\" --from comms:1"]}
    code, out = send(rig, "operator", "--ask", "Which branch?", "--ask", "And when?")
    assert code == 1 and "NOT recorded: the round is closed" in out, out
    assert kept_rows() == {str(posted(rig)[-1].id): "stub"}


def test_an_ask_whose_recording_failed_whole_is_not_marked(rig, stub, planner):
    stub.recorded = {"lines": [], "failed": "the round's log is locked", "commands": []}
    code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 1, out
    assert kept_rows() == {}


def test_an_ask_whose_record_raised_is_not_marked(rig, stub, planner, monkeypatch):
    def broken(plan, message_id):
        raise RuntimeError("the log moved")

    monkeypatch.setattr(stub, "record", broken)
    code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 1 and "NOT recorded: RuntimeError: the log moved" in out, out
    assert kept_rows() == {}


def test_an_ask_sent_where_nothing_keeps_questions_is_not_marked(rig, stub, planner):
    stub.uses_rounds = False
    code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 0, out
    assert stub.of("record") == [] and kept_rows() == {}


def test_a_mark_that_cant_be_written_leaves_the_send_as_it_was(rig, stub, planner,
                                                                 monkeypatch, caplog):
    # A store a newer comms wrote refuses every open of this one: the ask stays counted
    # by comms, and the send says and exits what it would have.
    def too_new(*a, **k):
        raise moxi_store.StoreTooNew("comms.db", 14, 13)

    monkeypatch.setattr(kept_asks, "open_write", too_new)
    with caplog.at_level(logging.WARNING, logger="comms.kept_asks"):
        code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 0 and "recorded as moxi P7" in out, out
    assert kept_rows() == {}
    assert "couldn't mark message" in caplog.text


def test_a_store_from_before_the_mark_reads_no_marks(tmp_path):
    # An older comms' store has no `kept_asks`: every ask there is counted by comms.
    conn = moxi_store.connect(tmp_path / "comms.db")
    try:
        moxi_store.migrate(conn, store.STEPS[:12])
        assert kept_asks.kept(conn, ["4611686018427387905"]) == {}
    finally:
        conn.close()


def test_a_mark_never_makes_a_store(tmp_path):
    target = tmp_path / "store" / "comms.db"
    assert not kept_asks.keep("4611686018427387905", "rounds", target=target)
    assert not target.parent.exists()


def test_check_prepares_and_records_nothing(rig, stub, planner):
    before = len(posted(rig))
    code, out = send(rig, "operator", "--ask", "Which branch?", "--check")
    assert code == 0 and out.startswith("would send"), out
    assert len(stub.of("prepare")) == 1 and stub.of("record") == []
    assert len(posted(rig)) == before


def test_the_providers_notes_are_said(rig, stub, planner):
    stub.notes = ["not checked against 2 round logs that couldn't be read"]
    code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 0 and "not checked against 2 round logs" in out, out


# --------------------------------------------------------------------------- references

def test_see_without_ask_is_refused_before_anything_is_asked(rig, stub, planner):
    before = len(posted(rig))
    code, out = send(rig, "operator", "--asks", "moxi:P3", "--see", "comms:41")
    assert code == 2, out
    assert "--see gives references to the questions this message asks with --ask" in out
    assert "moxi rounds ask <round> Q<n> --see PTR" in out
    assert out.rstrip().endswith("Nothing was sent.")
    assert stub.calls == [] and len(posted(rig)) == before


def test_see_goes_to_the_provider_with_the_questions(rig, stub, planner):
    stub.see = True
    code, out = send(rig, "operator", "--ask", "Which branch?", "--see",
                     "file:design.md#branch", "--see", " comms:41 ")
    assert code == 0, out
    (prep,) = stub.of("prepare")
    assert prep[1]["see"] == ["file:design.md#branch", "comms:41"]
    assert len(stub.of("record")) == 1


def test_a_send_without_see_sends_the_provider_no_see_key(rig, stub, planner):
    code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 0, out
    (prep,) = stub.of("prepare")
    assert "see" not in prep[1]


@pytest.mark.parametrize("answered", [None, False, "yes"])
def test_a_provider_that_doesnt_read_see_refuses_the_send(rig, stub, planner, answered):
    stub.see = answered
    before = len(posted(rig))
    code, out = send(rig, "operator", "--ask", "Which branch?", "--see", "comms:41")
    assert code == 3, out
    assert "the module that records questions doesn't take references yet" in out
    assert out.rstrip().endswith("Nothing was sent.")
    assert len(posted(rig)) == before and stub.of("record") == []


def test_with_no_target_the_references_go_as_one_see_line(rig, stub, planner):
    stub.uses_rounds = False
    code, out = send(rig, "operator", "--ask", "Which branch?", "--ask", "And when?",
                     "--see", "file:design.md#branch", "--see", "comms:41")
    assert code == 0, out
    assert body_of(posted(rig)[-1]).endswith(
        "\n\nQuestion: Which branch?\nQuestion: And when?\n"
        "See: file:design.md#branch comms:41")


def test_the_api_and_the_tools_take_see(rig, stub, planner):
    stub.see = True
    with rig.session_holding(sending.SenderIdentity(qualified="planner", scope="global",
                                                    name="planner")) as path:
        got = api.send(api.Sender.socket(path), "operator", "x", posture="once",
                       ask="Which branch?", see="comms:41")
        refused = api.check(api.Sender.socket(path), "operator", "x", posture="once",
                            see=["comms:41"])
    assert got.outcome == "sent", got.lines()
    assert stub.of("prepare")[0][1]["see"] == ["comms:41"]
    assert refused.outcome == "refused" and refused.refusal.code == "ask-shape"
    with pytest.raises(TypeError):
        api.check(api.Sender.socket("x"), "operator", "x", posture="once", see=[1])
    for tool in ("send", "reply"):
        props = mcp_tools.INPUTS[tool]["properties"]
        assert props["see"] == {"type": "array", "items": {"type": "string"}, **(
            {"description": props["see"]["description"]} if tool == "send" else {})}
    args = mcp_tools._args({"text": "x", "ask": ["Which?"], "see": ["comms:41"]},
                           message_id="1")
    assert args.see == ["comms:41"]
    assert mcp_tools._args({"text": "x"}, message_id="1").see == []
    assert "ask, asks, see and on work as in send" in mcp_tools.descriptions()["reply"]


# --------------------------------------------------------------------------- persons

def test_a_persons_own_send_is_never_checked(rig, stub, planner):
    server = speech_binding("listener")
    try:
        got = api.send(api.Sender.claim(server), "operator", "which one?",
                       posture="once")
    finally:
        server.stop()
    assert got.outcome == "sent", got.lines()
    assert stub.of("prepare") == []


def test_a_persons_reply_is_handed_to_the_provider(rig, stub, planner):
    code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 0, out
    ask = posted(rig)[-1].id
    code, out = rig.cli(["reply", ask, "main"], env=operator_env())
    assert code == 0, out
    reply = posted(rig)[-1].id
    (call,) = stub.of("replied")
    assert call[1] == {"reply_id": str(reply), "referent_id": str(ask), "by": "operator",
                       "cures": "cli"}
    assert "marked answered: moxi P7" in out.splitlines()


def test_a_failed_mark_never_fails_the_persons_reply(rig, stub, planner):
    stub.marked = {"lines": [], "failed": "lock held",
                   "commands": ["moxi rounds rule moxi P7 --text ..."]}
    code, out = send(rig, "operator", "--ask", "Which branch?")
    ask = posted(rig)[-1].id
    code, out = rig.cli(["reply", ask, "main"], env=operator_env())
    assert code == 0, out
    assert "not marked: lock held" in out.splitlines()
    assert "moxi rounds rule moxi P7 --text ..." in out.splitlines()


#: A provider's answer about a reply that marked one question and failed on another.
PART_MARKED = {"lines": ["moxi P7 marked answered; planner told"], "failed": "lock held",
               "commands": ["moxi rounds rule moxi P8 --text TEXT --record comms:9"]}
#: What a send says of `PART_MARKED` where the sender can run a command.
PART_MARKED_SAID = ["moxi P7 marked answered; planner told", "not marked: lock held",
                    "moxi rounds rule moxi P8 --text TEXT --record comms:9"]


def test_the_terminals_reply_prints_the_providers_lines_and_its_failure(rig, stub,
                                                                        planner):
    code, out = send(rig, "operator", "--ask", "Which branch?")
    ask = posted(rig)[-1].id
    code, plain = rig.cli(["reply", ask, "main"], env=operator_env())
    assert code == 0, plain
    assert plain.splitlines()[-1] == "marked answered: moxi P7"
    stub.marked = PART_MARKED
    code, out = rig.cli(["reply", ask, "main"], env=operator_env())
    assert code == 0, out
    # The verb prints each line once, bare, after the send's own lines.
    assert out.splitlines()[-3:] == PART_MARKED_SAID
    assert len(out.splitlines()) == len(plain.splitlines()) + 2
    assert sending.STILL_OPEN not in out
    assert [call[1]["cures"] for call in stub.of("replied")] == ["cli", "cli"]


def test_the_api_keeps_the_providers_lines_about_a_reply_among_its_notes(rig, stub,
                                                                         planner):
    code, out = send(rig, "operator", "--ask", "Which branch?")
    ask = posted(rig)[-1].id
    stub.marked = PART_MARKED
    got = api.send(api.Sender.operator("900001"), None, "main", posture=None,
                   reply_to=str(ask))
    assert got.outcome == "sent" and got.exit_code == 0, got.lines()
    assert list(got.notes)[-3:] == PART_MARKED_SAID
    assert got.lines()[-3:] == PART_MARKED_SAID


def test_the_tools_reply_shows_the_providers_lines_and_its_failure(rig, stub,
                                                                   bind_answered):
    from conftest import projects_root, warm_session

    from moxi_comms.mcp import tokens

    client, answer = bind_answered(
        name="desk", scope="global", adapter="claude-shim", session_id=warm_session(),
        projects_root=str(projects_root()), turned=True, claim="asks-desk-1")
    client.mcp_token(tokens.digest(tokens.mint()))
    # The session's name is one of the chat's, so its reply is a person's.
    write_config(None, '[connector]\nidentities = ["desk"]\n')
    ask = rig.post_as("builder@proj-a", ["desk"], "which branch?").id
    stub.marked = PART_MARKED
    result = mcp_tools.Tools(rig.daemon).reply("desk", "asks-desk-1", {
        "message_id": str(ask), "text": "main"})
    assert not result.is_error, result.content[0].text
    (call,) = stub.of("replied")
    assert call[1] == {"reply_id": result.structured_content["message_id"],
                       "referent_id": str(ask), "by": "desk", "cures": "tool"}
    shown = result.content[0].text.splitlines()
    at = shown.index(PART_MARKED_SAID[0])
    assert shown[at:at + 3] == PART_MARKED_SAID
    assert [shown.count(line) for line in PART_MARKED_SAID] == [1, 1, 1]
    notes = result.structured_content["notes"]
    assert [line for line in notes if line in PART_MARKED_SAID] == PART_MARKED_SAID


def test_a_provider_that_reads_no_cures_marks_as_before(rig, stub, planner):
    class Older(Stub):
        def replied(self, reply):
            known = {key: reply[key] for key in ("reply_id", "referent_id", "by")}
            self.calls.append(("replied", known))
            return {"lines": [f"marked answered by {known['by']}"], "failed": None,
                    "commands": []}

    older = Older()
    stub.replied = older.replied
    code, out = send(rig, "operator", "--ask", "Which branch?")
    ask = posted(rig)[-1].id
    code, out = rig.cli(["reply", ask, "main"], env=operator_env())
    assert code == 0, out
    assert out.splitlines()[-1] == "marked answered by operator"
    assert older.of("replied") == [("replied", {
        "reply_id": str(posted(rig)[-1].id), "referent_id": str(ask), "by": "operator"})]


@pytest.mark.parametrize("door", ["api", "connector", "page"])
def test_a_reply_that_raises_in_the_provider_says_so_at_every_door(
        rig, stub, planner, door):
    def replied(reply):
        raise RuntimeError("no lock")

    stub.replied = replied
    failure = "not marked: RuntimeError: no lock"
    reply_notes = [failure, "What was not marked is still open."]
    if door == "connector":
        pytest.importorskip("moxi_connector")
        from moxi_comms.connector.link import Link

        from test_connector_tools import ME, call, fast, make_tools

        link = Link(ME, backoff=fast, held_retry=0.2)
        link.start()
        try:
            assert wait_until(lambda: link.bound)
            ask = rig.post_as("planner", [ME], "Which branch?").id
            got, _ = call(make_tools(rig, link, 5), "send",
                          {"to": "planner", "text": "main", "reply_to": str(ask)})
        finally:
            link.stop()
        assert not got.is_error, got.text
        shown = got.text.splitlines()
        at = shown.index(failure)
        assert shown[at:at + 2] == reply_notes
        assert [shown.count(line) for line in reply_notes] == [1, 1]
        assert "moxi rounds" not in got.text
        return

    code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 0, out
    ask = posted(rig)[-1].id
    if door == "page":
        from test_page_acts import send as page_send

        answer = page_send(to="planner", text="main", reply_to=str(ask))
        assert answer["outcome"] == "sent"
        assert answer["reply_notes"] == reply_notes
        return

    got = api.send(api.Sender.operator("900001"), None, "main", posture=None,
                   reply_to=str(ask))
    assert got.outcome == "sent" and got.exit_code == 0, got.lines()
    assert got.notes[-1] == failure


def test_what_a_send_says_of_a_reply_names_a_command_only_where_one_can_run():
    lines, failed, commands = (PART_MARKED[key] for key in ("lines", "failed", "commands"))
    assert sending._reply_lines(lines, failed, commands,
                                runs_commands=True) == PART_MARKED_SAID
    assert sending._reply_lines(lines, failed, commands, runs_commands=False) == [
        *PART_MARKED_SAID[:2], sending.STILL_OPEN]
    assert sending._reply_lines(lines, None, commands, runs_commands=False) == lines
    assert sending._reply_lines([], None, [], runs_commands=True) == []
    assert "moxi " not in sending.STILL_OPEN and "--" not in sending.STILL_OPEN


def test_an_agents_reply_is_not_handed_on(rig, stub, planner):
    code, out = rig.cli(["send", "planner", "which one?", "--posture", "once"],
                        env=operator_env())
    ask = posted(rig)[-1].id
    code, out = rig.cli(["reply", ask, "the first"], name="planner",
                        env={"MOXI_COMMS_GLOBAL": "1"})
    assert code == 0, out
    assert stub.of("replied") == []


#: The operator's words a reply carries, on its words line.
SAID = ["main, then the docs."]


def file_reply(rig, tmp_path, referent, *flags, said=SAID, **who):
    """`moxi comms reply` to `referent` with a message file that carries `said` (none
    for None), as `who` sends it."""
    from moxi_comms import message_file

    carried = {"mark": message_file.MARK, "text": "main"}
    if said is not None:
        carried["said"] = list(said)
    path = tmp_path / "reply.json"
    path.write_text(json.dumps(carried), encoding="utf-8")
    return rig.cli(["reply", str(referent), "--message-file", str(path), *flags], **who)


def agents_ask(rig) -> str:
    """The operator's message to the planner that wants an answer: its id."""
    code, out = rig.cli(["send", "planner", "which one?", "--posture", "once"],
                        env=operator_env())
    assert code == 0, out
    return posted(rig)[-1].id


def test_an_agents_reply_with_words_is_handed_on_once(rig, stub, planner, tmp_path):
    ask = agents_ask(rig)
    code, out = file_reply(rig, tmp_path, ask, name="planner",
                           env={"MOXI_COMMS_GLOBAL": "1"})
    assert code == 0, out
    reply = posted(rig)[-1].id
    assert body_of(posted(rig)[-1]).rstrip().endswith(
        words.compose(words.Words(tuple(SAID))))
    assert [call[1] for call in stub.of("replied")] == [{
        "reply_id": str(reply), "referent_id": str(ask), "by": "planner", "cures": "cli"}]
    # The provider's line comes back at the terminal, once.
    assert out.splitlines().count("marked answered: moxi P7") == 1, out


def test_an_agents_reply_without_words_by_file_is_not_handed_on(rig, stub, planner,
                                                                 tmp_path):
    ask = agents_ask(rig)
    code, out = file_reply(rig, tmp_path, ask, said=None, name="planner",
                           env={"MOXI_COMMS_GLOBAL": "1"})
    assert code == 0, out
    assert stub.of("replied") == []
    assert "marked answered" not in out


def test_a_persons_reply_with_words_is_handed_on_once(rig, stub, planner, tmp_path):
    code, out = send(rig, "operator", "--ask", "Which branch?")
    assert code == 0, out
    ask = posted(rig)[-1].id
    code, out = file_reply(rig, tmp_path, ask, env=operator_env())
    assert code == 0, out
    reply = posted(rig)[-1].id
    assert [call[1] for call in stub.of("replied")] == [{
        "reply_id": str(reply), "referent_id": str(ask), "by": "operator", "cures": "cli"}]
    assert out.splitlines().count("marked answered: moxi P7") == 1, out


def test_an_agents_reply_with_words_is_still_gated(rig, stub, planner, tmp_path):
    code, out = rig.cli(["send", "planner", "status?", "--posture", "once"],
                        env=operator_env())
    assert code == 0, out
    note = posted(rig)[-1].id
    before = len(posted(rig))
    code, out = file_reply(rig, tmp_path, note, "--posture", "once", name="planner",
                           env={"MOXI_COMMS_GLOBAL": "1"})
    assert code == 3 and "operator is a person" in out, out
    assert len(posted(rig)) == before
    assert stub.of("replied") == []


def test_the_tools_hand_on_an_agents_reply_with_words(rig, stub, bind_answered):
    from conftest import projects_root, warm_session

    from moxi_comms.mcp import tokens

    client, answer = bind_answered(
        name="desk", scope="global", adapter="claude-shim", session_id=warm_session(),
        projects_root=str(projects_root()), turned=True, claim="asks-desk-2")
    client.mcp_token(tokens.digest(tokens.mint()))
    tools = mcp_tools.Tools(rig.daemon)
    ask = rig.post_as("builder@proj-a", ["desk"], "which branch?").id
    result = tools.reply("desk", "asks-desk-2", {"message_id": str(ask), "text": "main"})
    assert not result.is_error, result.content[0].text
    assert stub.of("replied") == [], "an agent's reply with no words is not handed on"
    result = tools.reply("desk", "asks-desk-2", {
        "message_id": str(ask), "text": "main", "words": SAID})
    assert not result.is_error, result.content[0].text
    assert [call[1] for call in stub.of("replied")] == [{
        "reply_id": result.structured_content["message_id"], "referent_id": str(ask),
        "by": "desk", "cures": "tool"}]
    assert result.content[0].text.splitlines().count("marked answered: moxi P7") == 1
    assert "marked answered: moxi P7" in result.structured_content["notes"]


def test_a_reply_with_words_to_a_message_with_no_question_says_nothing_new(
        rig, stub, planner, tmp_path):
    # The provider answers nothing for a message that put no question.
    stub.marked = {"lines": [], "failed": None, "commands": []}
    ask = agents_ask(rig)
    code, out = file_reply(rig, tmp_path, ask, name="planner",
                           env={"MOXI_COMMS_GLOBAL": "1"})
    assert code == 0, out
    assert len(stub.of("replied")) == 1
    write_config(None, '[asks]\nperson_answers = "off"\n')
    code, unhanded = file_reply(rig, tmp_path, ask, name="planner",
                                env={"MOXI_COMMS_GLOBAL": "1"})
    assert code == 0, unhanded
    assert len(stub.of("replied")) == 1
    # The same reply, handed over or not, says the same lines.
    assert ([line for line in out.splitlines() if not line.startswith("sent ")] ==
            [line for line in unhanded.splitlines() if not line.startswith("sent ")])


def test_no_reply_is_handed_on_with_the_setting_off(rig, stub, planner):
    write_config(None, '[asks]\nperson_answers = "off"\n')
    code, out = rig.cli(["send", "operator", "q", "--posture", "none"], name="planner",
                        env={"MOXI_COMMS_GLOBAL": "1"})
    msg = posted(rig)[-1].id
    code, out = rig.cli(["reply", msg, "fine"], env=operator_env())
    assert code == 0, out
    assert stub.calls == []


# --------------------------------------------------------------------------- the seam

def test_two_providers_are_none(monkeypatch):
    monkeypatch.setattr(asks, "_entries", lambda: [Entry(Stub()), Entry(Stub())])
    monkeypatch.setattr(asks, "_found", [])
    assert asks.provider() is None


def test_a_provider_that_doesnt_load_is_none_and_says_why(monkeypatch, caplog):
    missing = modules.Extension(module="rounds", name="rounds",
                                target="moxi_no_such_provider:PROVIDER",
                                distribution="moxi-rounds")
    monkeypatch.setattr(asks, "_entries", lambda: [missing])
    monkeypatch.setattr(asks, "_found", [])
    with caplog.at_level(logging.WARNING, logger="comms.asks"):
        assert asks.provider() is None
    assert [r.getMessage() for r in caplog.records if r.name == "comms.asks"] == [
        "moxi.comms.asks's provider rounds doesn't load: ModuleNotFoundError: No module "
        "named 'moxi_no_such_provider'"]


def test_the_installed_group_is_read_as_its_metadata_declares(monkeypatch):
    """No stand-in: the entries are this environment's, and one that answers is used."""
    monkeypatch.setattr(asks, "_entries", REAL_ENTRIES)
    raw = list(entry_points(group=asks.GROUP))
    assert [(e.name, e.target, e.distribution) for e in asks._entries()] == sorted(
        (ep.name, ep.value, ep.dist.metadata["Name"]) for ep in raw)
    monkeypatch.setattr(asks, "_found", [])
    got = asks.provider()
    assert got is (raw[0].load() if len(raw) == 1 else None)


def test_a_provider_missing_a_function_is_none(monkeypatch):
    class Half:
        def prepare(self, request):
            return {}

    monkeypatch.setattr(asks, "_entries", lambda: [Entry(Half())])
    monkeypatch.setattr(asks, "_found", [])
    assert asks.provider() is None


def test_the_api_takes_ask_asks_and_on(rig, stub, planner):
    with rig.session_holding(sending.SenderIdentity(qualified="planner", scope="global",
                                                    name="planner")) as path:
        got = api.send(api.Sender.socket(path), "operator", "x", posture="once",
                       ask="Which branch?", asks=["moxi:P3"], on="moxi")
    assert got.outcome == "sent", got.lines()
    (prep,) = stub.of("prepare")
    assert prep[1]["ask"] == ["Which branch?"] and prep[1]["asks"] == ["moxi:P3"]
    assert prep[1]["on"] == "moxi" and prep[1]["folder"] == os.getcwd()
    with pytest.raises(TypeError):
        api.check(api.Sender.socket("x"), "operator", "x", posture="once", ask=[1])


def test_the_tools_take_ask_asks_and_on_and_never_the_daemons_cwd():
    for tool in ("send", "reply"):
        props = mcp_tools.INPUTS[tool]["properties"]
        assert props["ask"]["type"] == "array" and props["asks"]["type"] == "array"
        assert props["on"]["type"] == "string"
    args = mcp_tools._args({"text": "x", "ask": ["Which?"], "asks": None, "on": "moxi"},
                           message_id="1")
    assert args.ask == ["Which?"] and args.asks == [] and args.on == "moxi"
    assert sending._work_dir_of(args) is None


# ------------------------------------------------------------ the binding's folder

def test_a_binding_keeps_the_work_dir_its_own_register_named(rig, bind_answered, tmp_path):
    _client, answer = bind_answered(name="planner", scope="proj-a", adapter="claude-shim",
                                    work_dir=str(tmp_path))
    q = answer["identity"]["qualified"]
    assert rig.daemon.bindings[q].work_dir == str(tmp_path)
    assert rig.daemon.binding_work_dir(q) == str(tmp_path)


def test_a_relative_or_missing_work_dir_is_none(rig, bind_answered):
    _client, answer = bind_answered(name="planner", scope="proj-a", adapter="claude-shim",
                                    work_dir="relative/dir")
    assert rig.daemon.binding_work_dir(answer["identity"]["qualified"]) is None
    _client, answer = bind_answered(name="coder", scope="proj-a", adapter="claude-shim")
    assert rig.daemon.binding_work_dir(answer["identity"]["qualified"]) is None
    assert rig.daemon.binding_work_dir("nobody@proj-a") is None


def test_only_the_register_sets_the_work_dir(rig, bind_answered, tmp_path):
    client, answer = bind_answered(name="planner", scope="proj-a", adapter="claude-shim",
                                   work_dir=str(tmp_path))
    q = answer["identity"]["qualified"]
    client.notify("activity", {"folder": str(tmp_path / "elsewhere")})
    client.call("agents", {})       # the notification has been read
    assert rig.daemon.binding_work_dir(q) == str(tmp_path)


def test_the_claude_shim_registers_its_work_dir(rig):
    shim = rig.shim(name="planner", scope="proj-a")
    assert wait_until(lambda: "planner@proj-a" in rig.daemon.bindings)
    assert rig.daemon.binding_work_dir("planner@proj-a") == os.getcwd()
    assert shim.work_dir == os.getcwd()


def test_a_claim_server_registers_its_work_dir(rig):
    server = ClaimServer("voice-bot", "global", kind="speech", global_=True,
                         arm=True).start()
    try:
        assert wait_until(lambda: "voice-bot" in rig.daemon.bindings)
        assert rig.daemon.binding_work_dir("voice-bot") == os.getcwd()
    finally:
        server.stop()


def test_the_tools_send_from_the_binding_work_dir(rig, stub, bind_answered, tmp_path):
    from conftest import projects_root, warm_session

    from moxi_comms.mcp import tokens

    client, answer = bind_answered(
        name="planner", scope="proj-a", adapter="claude-shim", session_id=warm_session(),
        projects_root=str(projects_root()), turned=True, claim="asks-planner-1",
        work_dir=str(tmp_path))
    client.mcp_token(tokens.digest(tokens.mint()))
    tools = mcp_tools.Tools(rig.daemon)
    result = tools.send("planner@proj-a", "asks-planner-1", {
        "to": "operator", "text": "x", "posture": "once", "ask": ["Which branch?"]})
    assert not result.is_error, result.content[0].text
    (prep,) = stub.of("prepare")
    assert prep[1]["folder"] == str(tmp_path) != os.getcwd()
    tools.reply("planner@proj-a", "asks-planner-1", {
        "message_id": result.structured_content["message_id"], "text": "y",
        "posture": "once", "ask": ["And the tag?"]})
    assert stub.of("prepare")[-1][1]["folder"] == str(tmp_path)


# ------------------------------------------------------------------ the taught line

def test_the_taught_line_is_the_designed_one():
    assert asks.TAUGHT == ("A message that wants the user's answer names its questions "
                           "with --ask \"<sentence>\" or --asks <ref>; they're kept in "
                           "rounds.")
    assert "ask" in asks.TAUGHT_TOOL and "--" not in asks.TAUGHT_TOOL


@pytest.mark.parametrize("form", [None, "tools", "tools-only"])
def test_the_context_block_teaches_only_with_a_provider(no_provider, monkeypatch, form):
    from moxi_comms import context

    line = asks.TAUGHT if form is None else asks.TAUGHT_TOOL
    without = context.layer_one_block(("lead",), form)
    assert asks.TAUGHT not in without and asks.TAUGHT_TOOL not in without
    monkeypatch.setattr(asks, "_entries", lambda: [Entry(Stub())])
    monkeypatch.setattr(asks, "_found", [])
    taught = context.layer_one_block(("lead",), form)
    assert taught == f"{without} {line}"
    assert context.layer_one_block((), form).endswith(f" {line}")


def test_the_context_block_teaches_nothing_with_the_setting_off(stub):
    from moxi_comms import context

    write_config(None, '[asks]\nperson_answers = "off"\n')
    assert asks.TAUGHT not in context.layer_one_block(())


def test_the_tool_descriptions_teach_only_with_a_provider(no_provider, monkeypatch):
    plain = mcp_tools.descriptions()
    assert all(asks.TAUGHT_TOOL not in text for text in plain.values())
    taught = mcp_tools.descriptions(taught=True)
    for name in ("send", "reply"):
        assert taught[name] == f"{plain[name]} {asks.TAUGHT_TOOL}"
    assert {k: v for k, v in taught.items() if k not in ("send", "reply")} == \
        {k: v for k, v in plain.items() if k not in ("send", "reply")}


def test_the_served_tools_teach_with_a_provider_within_the_bound(stub):
    import asyncio
    import json

    from mcp.server.mcpserver import MCPServer

    server = MCPServer("comms")
    mcp_tools.Tools(daemon=None).add(server)
    listed = [t.model_dump(mode="json", by_alias=True, exclude_none=True)
              for t in asyncio.run(server.list_tools())]
    texts = {t["name"]: t["description"] for t in listed}
    assert texts["send"].endswith(asks.TAUGHT_TOOL)
    assert texts["reply"].endswith(asks.TAUGHT_TOOL)
    assert len(json.dumps(listed)) <= 7900


@pytest.mark.parametrize("verb", ["send", "reply"])
def test_help_teaches_beside_the_options_only_with_a_provider(no_provider, monkeypatch,
                                                              capsys, verb):
    from moxi_comms import cli

    def help_text():
        with pytest.raises(SystemExit):
            cli.build_parser().parse_args([verb, "--help"])
        return " ".join(capsys.readouterr().out.split())

    without = help_text()
    assert "--ask SENTENCE" in without and asks.TAUGHT not in without
    monkeypatch.setattr(asks, "_entries", lambda: [Entry(Stub())])
    monkeypatch.setattr(asks, "_found", [])
    taught = help_text()
    assert asks.TAUGHT in taught
    head, _, rest = taught.partition(asks.TAUGHT)
    assert "--ask SENTENCE" in rest and "--on ROUND|PROJECT" in rest
