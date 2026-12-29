"""comms' page's acts, `/api/check`, `/api/send` and `/api/take-back`, through loopback's strict app over a
rig's daemon and record.

Each act runs the send verb's own path as the operator's lane, so these tests pin what the
page adds: his user id (the page server's `MOXI_COMMS_OPERATOR`, else the directory's one
operator row), the body's fields reaching the verb, `new_name` set, and answers that carry
an outcome and a code but no text of the verb's, apart from what the module that keeps
questions said of a reply. The rig runs on the local backend, whose
token store holds his credential; the strict app fails a value outside its declared shape.
"""

from __future__ import annotations

import asyncio
import gc
import json
import logging
import sqlite3
import threading
import warnings

import pytest
from claim_kit import World
from conftest import wait_until
from moxi import modules
from moxi.store import transaction
from moxi_comms import (api, asks, machine_line, page, pageacts, pagereads, sending, store,
                        words)
from moxi_comms.paths import comms_db

from test_page import PORT, TOKEN, run, served
from test_page_messages import MAIN, backend, set_row  # noqa: F401 -- a fixture, found by name


KEYS = ["outcome", "message_id", "recipients", "refusal", "reply_notes"]
RECIPIENT = ["qualified", "delivery", "cold_at", "steers"]


@pytest.fixture(autouse=True)
def fresh_log(monkeypatch):
    monkeypatch.setattr(pageacts, "_logged", set())
    monkeypatch.delenv("MOXI_COMMS_OPERATOR", raising=False)


def act_scope(path: str, size: int) -> dict:
    return {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1", "server": ("127.0.0.1", PORT),
        "client": ("127.0.0.1", 50000), "scheme": "http", "method": "POST",
        "root_path": "", "path": path, "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": [(b"host", b"127.0.0.1:%d" % PORT), (b"x-moxi-token", TOKEN.encode()),
                    (b"content-type", b"application/json"),
                    (b"content-length", str(size).encode())],
        "state": {},
    }


async def post_raw(path: str, raw: bytes) -> tuple[int, dict | None]:
    sent = {"status": 0, "body": b""}
    asked = [False]

    async def receive():
        if not asked[0]:
            asked[0] = True
            return {"type": "http.request", "body": raw, "more_body": False}
        await asyncio.sleep(3600)

    async def send(message):
        if message["type"] == "http.response.start":
            sent["status"] = message["status"]
        elif message["type"] == "http.response.body":
            sent["body"] += message.get("body", b"")

    await served()(act_scope(path, len(raw)), receive, send)
    return sent["status"], json.loads(sent["body"]) if sent["body"] else None


def body(to=MAIN, text="hello", posture="none", *, held=False, **more) -> dict:
    return {"to": to, "text": text, "posture": posture, "held": held, **more}


def act(path: str, **fields) -> dict:
    status, answer = run(post_raw(path, json.dumps(body(**fields)).encode()))
    assert status == 200, answer
    # The page server's own refusal is made without the verb's result: no `reply_notes`.
    assert list(answer) == (KEYS if "reply_notes" in answer else KEYS[:-1])
    assert answer.get("reply_notes", []) == [] or answer["outcome"] == "sent"
    for r in answer["recipients"]:
        assert list(r) == RECIPIENT
    return answer


def check(**fields) -> dict:
    return act("/api/check", **fields)


def send(**fields) -> dict:
    return act("/api/send", **fields)


def newest(rig) -> str | None:
    found = rig.record.history(rig.names_channel)
    return found[-1].id if found else None


def operators(*user_ids: str) -> None:
    """Make the directory's operator rows exactly `user_ids`."""
    conn = store.open_write()
    try:
        with transaction(conn):
            row = conn.execute("SELECT * FROM operators LIMIT 1").fetchone()
            cols = [d[0] for d in conn.execute("SELECT * FROM operators LIMIT 0").description]
            conn.execute("DELETE FROM operators")
            for i, user_id in enumerate(user_ids):
                values = dict(zip(cols, row, strict=True))
                values.update(user_id=user_id, name=f"{values['name']}-{i}" if i else
                              values["name"])
                marks = ", ".join("?" * len(cols))
                conn.execute(f"INSERT INTO operators ({', '.join(cols)}) VALUES ({marks})",
                             [values[c] for c in cols])
    finally:
        conn.close()


# --- the table ---------------------------------------------------------------------------

def test_the_acts_declare_their_body_and_answer_and_are_not_the_gateways():
    routes = {r.path: r for r in page.PAGE.routes}
    for path in ("/api/check", "/api/send"):
        route = routes[path]
        assert (route.kind, route.gateway, route.confirmed) == ("act", False, False)
        assert list(route.body) == ["to", "text", "posture", "held", "reply_to", "steer"]
        assert [k for k, f in route.body.items() if not f.required] == ["reply_to", "steer"]
        assert route.body["to"].max == 200 and route.body["text"].max == 16_000
        assert route.body["posture"].values == ("none", "optional", "once", "open")
        assert route.body_cap == 128 * 1024
        assert dict(route.returns) == page.SENT and list(route.returns) == KEYS
    assert pageacts.ACT_TIMEOUT_S == 10.0


# --- check ---------------------------------------------------------------------------------

def test_check_posts_nothing_and_says_how_it_would_go(rig):
    before = newest(rig)
    answer = check(posture="once")
    assert (answer["outcome"], answer["message_id"], answer["refusal"]) == (
        "would-send", None, None)
    assert [(r["qualified"], r["delivery"]) for r in answer["recipients"]] == [
        (MAIN, "unbound")]
    assert newest(rig) == before


def test_check_with_the_daemon_stopped_is_offline_with_a_code(rig):
    rig.daemon.stop()
    answer = check()
    assert answer["outcome"] == "offline" and answer["refusal"]["code"] == "offline"
    assert answer["recipients"] == [] and answer["message_id"] is None


# --- send ----------------------------------------------------------------------------------

def test_send_posts_as_him_with_the_posture_and_no_hold(rig):
    answer = send(text="ship it", posture="once")
    assert answer["outcome"] == "sent" and answer["refusal"] is None
    assert answer["message_id"] == newest(rig) and answer["message_id"].isdigit()
    assert [(r["qualified"], r["delivery"]) for r in answer["recipients"]] == [
        (MAIN, "unbound")]
    line = machine_line.parse(rig.record.get_message(answer["message_id"]).content)
    assert (line.recipients, line.text, line.posture, line.held) == (
        (MAIN,), 'ship it\n::words {"said": ["ship it"]}', "once", False)
    found = api.attributed(answer["message_id"])
    assert found["author"] == {"name": "operator", "tier": "operator",
                               "attribution": "verified"}


# --- the operator's words ----------------------------------------------------------------------

#: What the box holds, and the quotes it sends: each line with something in it, exactly
#: as typed (embedded double quotes, an emoji, characters outside cp1252), or none for a
#: text past what one words line carries.
BOXES = [
    pytest.param('Yes, "B" first. 🚀 да, 好的 Ω', ('Yes, "B" first. 🚀 да, 好的 Ω',),
                 id="one line"),
    pytest.param('First "a".\n\n \t\nship it 🚀\r\n\r\n  да, 好的 Ω\n',
                 ('First "a".', "ship it 🚀", "  да, 好的 Ω"), id="lines and empty lines"),
    pytest.param("\n".join(f"point {n}" for n in range(1, 10)), None, id="nine lines"),
    pytest.param("a" * 1801, None, id="past 1800 characters"),
]


@pytest.fixture
def verbs(monkeypatch):
    """The words each act passes to the verb, by the verb's name (the page's send is
    `api._page_send`, `send` with the page's mark)."""
    seen = []
    for name, attr in (("check", "check"), ("send", "_page_send")):
        real = getattr(api, attr)

        def spy(*args, _real=real, _name=name, **kwargs):
            seen.append((_name, kwargs.get("words"), kwargs.get("asked")))
            return _real(*args, **kwargs)

        monkeypatch.setattr(api, attr, spy)
    return seen


@pytest.mark.parametrize("text, said", BOXES)
def test_check_and_send_pass_the_box_as_the_operators_words(rig, verbs, text, said):
    before = newest(rig)
    checked = check(text=text)
    assert (checked["outcome"], checked["refusal"]) == ("would-send", None)
    assert newest(rig) == before
    answer = send(text=text)
    assert (answer["outcome"], answer["refusal"]) == ("sent", None)
    passed = None if said is None else list(said)
    assert verbs == [("check", passed, None), ("send", passed, None)]
    found = api.operator_words(answer["message_id"])
    assert (found.author, found.tier) == ("operator", "operator")
    stored = api.attributed(answer["message_id"])["text"]
    if said is None:
        assert stored == text and found.said is None
        assert "a message of this length carries none" in found.why
        assert "a shorter message from the page's send box" in found.why
    else:
        assert stored.startswith(text) and (found.said, found.asked, found.why) == (
            said, None, None)


def test_a_box_of_only_spaces_carries_no_words():
    assert words.quotes(" \n\t\n") is None and words.quotes("") is None
    assert not words.too_long(" \n" * 20) and words.too_long("x\n" * 9)


def test_held_puts_the_hold_on_line_zero_only_when_asked(rig):
    rig.shim(name="main", scope="proj-a")
    assert wait_until(lambda: MAIN in rig.daemon.bindings)
    for held, delivery in ((True, "held-flag"), (False, "live")):
        answer = send(held=held)
        line = machine_line.parse(rig.record.get_message(answer["message_id"]).content)
        assert line.held is held
        assert [r["delivery"] for r in answer["recipients"]] == [delivery]


def test_reply_to_reaches_the_line(rig):
    first = send(text="first")["message_id"]
    answer = send(text="again", reply_to=first)
    line = machine_line.parse(rig.record.get_message(answer["message_id"]).content)
    assert line.reply_to == first


class Marker:
    """A stand-in for the module that keeps questions: it answers a reply as told, and
    keeps what it was handed."""

    name = "stub"

    def __init__(self):
        self.marked = {"lines": [], "failed": None, "commands": []}
        self.replies = []

    def load(self):
        return self

    def prepare(self, request):
        return {"refusal": None, "uses_rounds": False, "block": "", "notes": [],
                "plan": None}

    def record(self, plan, message_id):
        return {"lines": [], "failed": None, "commands": []}

    def replied(self, reply):
        self.replies.append(reply)
        return self.marked


@pytest.fixture
def marker(monkeypatch):
    found = Marker()
    monkeypatch.setattr(asks, "_entries", lambda: [found])
    monkeypatch.setattr(asks, "_found", [])
    return found


MARKED = "moxi P7 marked answered; main told"
COMMAND = "moxi rounds rule moxi P8 --text TEXT --record comms:9"


def test_a_send_that_answers_a_message_carries_what_was_said_of_the_reply(rig, marker):
    first = send(text="first")["message_id"]
    assert check(text="again", reply_to=first)["reply_notes"] == []
    marker.marked = {"lines": [MARKED], "failed": None, "commands": []}
    answer = send(text="again", reply_to=first)
    assert answer["outcome"] == "sent"
    assert answer["reply_notes"] == [MARKED]
    assert marker.replies == [{"reply_id": answer["message_id"], "referent_id": first,
                               "by": "operator", "cures": "cli"}]


def test_a_reply_that_marked_nothing_says_so_and_carries_no_command(rig, marker):
    first = send(text="first")["message_id"]
    marker.marked = {"lines": [MARKED], "failed": "lock held", "commands": [COMMAND]}
    answer = send(text="again", reply_to=first)
    assert answer["outcome"] == "sent"
    assert answer["reply_notes"] == [MARKED, "not marked: lock held", sending.STILL_OPEN]
    assert "moxi rounds" not in json.dumps(answer)


def test_the_page_servers_own_refusal_leaves_reply_notes_out(rig):
    assert "reply_notes" not in pageacts.refused("request-shape")
    assert "reply_notes" not in send(to="  ")
    assert "reply_notes" in page.SENT


def test_a_send_that_answers_no_message_carries_no_reply_notes(rig, marker):
    marker.marked = {"lines": [MARKED], "failed": None, "commands": []}
    assert send(text="first")["reply_notes"] == []
    assert marker.replies == []


def test_the_answer_carries_only_the_lines_about_the_reply_of_the_verbs_text(rig, marker,
                                                                             monkeypatch):
    marker.marked = {"lines": [MARKED], "failed": None, "commands": []}
    first = send(text="first")["message_id"]
    seen = []
    real = api._page_send

    def page_send(*args, **kwargs):
        seen.append(real(*args, **kwargs))
        return seen[-1]

    monkeypatch.setattr(api, "_page_send", page_send)
    answer = send(text="again", to="newcomer@proj-a", reply_to=first)
    (result,) = seen
    assert result.reply_notes == (MARKED,) and MARKED in result.notes
    assert [note for note in result.notes if note != MARKED]
    assert answer["reply_notes"] == [MARKED]


def test_a_name_never_bound_is_sent_since_the_page_sets_new_name(rig):
    to = "newcomer@proj-a"
    bare = api.send(api.Sender.operator(rig.prov.operator_user_id), [to], "hi",
                    posture="none")
    assert (bare.outcome, bare.refusal.code) == ("refused", "never-bound")
    answer = send(to=to)
    assert answer["outcome"] == "sent"
    assert [(r["qualified"], r["delivery"]) for r in answer["recipients"]] == [
        (to, "unbound")]


def test_a_refusal_answers_its_code_and_no_text(rig):
    before = newest(rig)
    long = "x" * 16_000
    for answer in (check(text=long), send(text=long)):
        assert answer == {"outcome": "refused", "message_id": None, "recipients": [],
                          "refusal": {"code": "too-long"}, "reply_notes": []}
    assert newest(rig) == before


# --- his user id ---------------------------------------------------------------------------

@pytest.mark.parametrize("rows", [(), ("900001", "900002")])
def test_no_operator_row_or_two_is_operator_unknown_and_posts_nothing(rig, rows):
    operators(*rows)
    before = newest(rig)
    for answer in (check(), send()):
        assert answer == pageacts.refused("operator-unknown")
    assert newest(rig) == before


def test_the_page_servers_operator_variable_wins_over_the_operator_rows(rig, monkeypatch):
    operators("900001", "900002")
    monkeypatch.setenv("MOXI_COMMS_OPERATOR", rig.prov.operator_user_id)
    assert send()["outcome"] == "sent"
    monkeypatch.setenv("MOXI_COMMS_OPERATOR", "  ")
    assert send()["refusal"] == {"code": "operator-unknown"}, "a blank one is not set"


def test_a_blank_variable_falls_back_to_the_one_operator_row(rig, monkeypatch):
    monkeypatch.setenv("MOXI_COMMS_OPERATOR", "")
    assert pageacts.operator_id() == rig.prov.operator_user_id
    assert send()["outcome"] == "sent"


def test_no_store_is_operator_unknown_and_makes_no_file():
    assert check() == pageacts.refused("operator-unknown")
    assert not comms_db().exists()


def test_a_store_that_cannot_be_read_fails_with_a_code():
    comms_db().parent.mkdir(parents=True, exist_ok=True)
    comms_db().write_bytes(b"not a database " * 100)
    assert send() == pageacts.refused("record-unreadable", "failed")


# --- inside a session ----------------------------------------------------------------------

# --- the person mark ----------------------------------------------------------------------

@pytest.fixture
def page_mark(monkeypatch):
    """ui's mark on the request the act answers, as `held[0]` says."""
    ui_api = modules.load("ui", interface=4).api
    held = [True]
    monkeypatch.setattr(ui_api, "person", lambda: held[0])
    return held


@pytest.mark.parametrize("marked", [True, False])
def test_a_send_carries_the_pages_mark_only_when_the_request_has_it(rig, page_mark, marked):
    page_mark[0] = marked
    answer = send(text="approve amber fox")
    assert answer["outcome"] == "sent", answer
    assert api.attributed(answer["message_id"])["person"] is marked


def test_a_page_signed_in_without_the_mark_posts_with_none(rig, page_mark):
    """A page opened from an agent's session (`moxi ui open --print`) has no mark on its
    requests: it posts on his lane as before, and the message approves nothing."""
    page_mark[0] = False
    answer = send(text="approve amber fox")
    assert answer["outcome"] == "sent"
    assert api.attributed(answer["message_id"])["person"] is False


def test_a_ui_without_the_mark_gives_none(rig, monkeypatch):
    load = modules.load
    monkeypatch.setattr(modules, "load", lambda name, interface=None: (
        type("Missing", (), {"ok": False, "api": None})() if name == "ui" and interface == 4
        else load(name) if interface is None else load(name, interface=interface)))
    assert pageacts.page_person() is False
    answer = send(text="hello")
    assert answer["outcome"] == "sent"
    assert api.attributed(answer["message_id"])["person"] is False


def test_a_mark_that_cannot_be_read_is_none(monkeypatch):
    ui_api = modules.load("ui", interface=4).api

    def broken():
        raise LookupError("no request")

    monkeypatch.setattr(ui_api, "person", broken)
    assert pageacts.page_person() is False


def test_inside_an_agents_session_both_acts_refuse_his_lane(rig):
    world = World()
    try:
        world.real("alice")          # this process is inside alice's session
        before = newest(rig)
        for answer in (check(), send()):
            assert answer == {**pageacts.refused("operator-in-session"), "reply_notes": []}
        assert newest(rig) == before
    finally:
        world.stop()


def test_an_agents_claim_beside_his_lane_is_operator_and_claim(rig, monkeypatch):
    monkeypatch.setenv("MOXI_COMMS_NAME", "alice")
    for answer in (check(), send()):
        assert answer == {**pageacts.refused("operator-and-claim"), "reply_notes": []}


# --- the body ------------------------------------------------------------------------------

@pytest.mark.parametrize("fields", [
    {"text": "x" * 16_001}, {"to": "x" * 201}, {"posture": "loud"}, {"held": "yes"},
    {"reply_to": 5},
])
def test_a_body_the_page_never_sends_is_refused_by_the_route(rig, fields):
    before = newest(rig)
    for path in ("/api/check", "/api/send"):
        status, _ = run(post_raw(path, json.dumps(body(**fields)).encode()))
        assert status == 400
    assert newest(rig) == before


def test_a_body_without_held_or_posture_is_refused_by_the_route(rig):
    for missing in ("held", "posture", "to", "text"):
        fields = body()
        del fields[missing]
        status, _ = run(post_raw("/api/send", json.dumps(fields).encode()))
        assert status == 400, missing


def test_a_body_over_the_cap_is_refused_before_the_handler(rig, monkeypatch):
    called = []
    monkeypatch.setattr(pageacts, "operator_id", lambda: called.append(1))
    raw = json.dumps(body(text="é" * 16_000, extra="y" * 40_000)).encode()
    assert len(raw) > page.SEND_BODY_CAP_BYTES
    status, _ = run(post_raw("/api/send", raw))
    assert status == 413 and called == []


def test_sixteen_thousand_escaped_characters_fit_the_cap(rig):
    raw = json.dumps(body(text=" " * 16_000)).encode()
    assert len(raw) == len(json.dumps(body(text="")).encode()) + 6 * 16_000
    status, answer = run(post_raw("/api/check", raw))
    assert status == 200 and answer["refusal"] == {"code": "too-long"}


def test_a_blank_to_is_refused_as_a_request_the_page_never_sends(rig, monkeypatch):
    monkeypatch.setattr(pageacts, "operator_id", lambda: pytest.fail("read"))
    assert check(to="  ") == pageacts.refused("request-shape")
    assert send(to="") == pageacts.refused("request-shape")


@pytest.mark.parametrize("err", [ValueError, TypeError])
def test_a_value_or_type_error_after_the_post_may_have_sent(rig, monkeypatch, err):
    real = api._page_send
    posted = []

    def breaks_after_the_post(*a, **kw):
        posted.append(real(*a, **kw).message_id)
        raise err("after the post")

    monkeypatch.setattr(api, "_page_send", breaks_after_the_post)
    monkeypatch.setattr(api, "check", lambda *a, **kw: (_ for _ in ()).throw(err("check")))
    assert send() == pageacts.refused("page-error", "unknown")
    assert posted[0] is not None and newest(rig) == str(posted[0])
    assert check() == pageacts.refused("page-error", "failed")


# --- failures and secrets ------------------------------------------------------------------

def test_a_failure_past_the_verb_answers_a_code_and_logs_no_text(rig, monkeypatch, caplog):
    secret = rig.operator_token

    def broken(*a, **kw):
        raise RuntimeError(f"broke holding {secret}")

    monkeypatch.setattr(api, "check", broken)
    monkeypatch.setattr(api, "_page_send", broken)
    with caplog.at_level(logging.DEBUG):
        assert check() == pageacts.refused("page-error", "failed")
        assert send() == pageacts.refused("page-error", "unknown")
    assert "RuntimeError" in caplog.text and secret not in caplog.text
    assert len([r for r in caplog.records if "send box failed" in r.getMessage()]) == 1


def test_his_credential_is_in_no_answer_and_no_log_line(rig, monkeypatch, caplog, capsys):
    secret = rig.operator_token
    assert secret
    rig.shim(name="main", scope="proj-a")
    with caplog.at_level(logging.DEBUG):
        answers = [check(), send(), send(text="x" * 16_000), check(to="nobody@proj-a")]
        operators("900001", "900002")
        answers.append(send())
        operators(rig.prov.operator_user_id)
        rig.daemon.stop()
        answers.append(send())
    assert [a["outcome"] for a in answers] == [
        "would-send", "sent", "refused", answers[3]["outcome"], "refused", "offline"]
    said = json.dumps(answers) + caplog.text + "".join(capsys.readouterr())
    assert secret not in said


# --- take-back -----------------------------------------------------------------------------

TAKEN_KEYS = ["outcome", "withdrawn", "delivered", "expired", "refusal"]


def take_back(message_id) -> dict:
    status, answer = run(post_raw("/api/take-back",
                                  json.dumps({"message_id": message_id}).encode()))
    assert status == 200, answer
    assert list(answer) == TAKEN_KEYS
    return answer


def books_row(mid, name=MAIN):
    conn = store.open_read()
    try:
        row = conn.execute("SELECT state FROM queue WHERE message_id = ? AND name = ?",
                           (int(mid), name)).fetchone()
        gone = conn.execute("SELECT reason FROM dropped WHERE message_id = ? AND name = ?",
                            (int(mid), name)).fetchone()
    finally:
        conn.close()
    return (row[0] if row else None), (gone[0] if gone else None)


def test_take_back_declares_its_body_and_answer():
    route = {r.path: r for r in page.PAGE.routes}["/api/take-back"]
    assert (route.kind, route.gateway, route.confirmed) == ("act", False, False)
    assert list(route.body) == ["message_id"] and route.body["message_id"].max == 19
    assert dict(route.returns) == page.TAKEN and list(route.returns) == TAKEN_KEYS


def test_take_back_before_a_digest_withdraws_it(rig):
    mid = send(to=MAIN)["message_id"]
    assert wait_until(lambda: books_row(mid)[0] == "waiting")
    assert take_back(mid) == {"outcome": "deleted", "withdrawn": [MAIN], "delivered": [],
                              "expired": [], "refusal": None}
    assert books_row(mid) == (None, "withdrawn")


def test_take_back_after_a_digest_is_already_delivered(rig):
    mid = send(to=MAIN)["message_id"]
    assert wait_until(lambda: books_row(mid)[0] == "waiting")
    set_row(mid, MAIN, state="in_digest", digested_once=1)
    answer = take_back(mid)
    assert answer == {"outcome": "refused", "withdrawn": [], "delivered": [MAIN],
                      "expired": [], "refusal": {"code": "already-delivered"}}
    assert books_row(mid)[0] == "in_digest"


def test_take_back_of_anothers_message_or_none_is_refused_with_its_code(rig):
    theirs = rig.post_as("planner@proj-a", [MAIN], "mine").id
    assert take_back(theirs)["refusal"] == {"code": "not-sender"}
    assert take_back("4611686018427399999")["refusal"] == {"code": "unknown-message"}


@pytest.mark.parametrize("mid", ["12a", "", " 5", "-1", "9223372036854775808"])
def test_a_message_id_that_is_not_digits_is_refused_before_anything_is_read(
        rig, monkeypatch, mid):
    monkeypatch.setattr(pageacts, "operator_id", lambda: pytest.fail("read"))
    assert take_back(mid) == pageacts.taken("message-id-shape")


def test_a_message_id_over_nineteen_characters_is_refused_by_the_route(rig):
    status, _ = run(post_raw("/api/take-back", json.dumps({"message_id": "1" * 20}).encode()))
    assert status == 400
    status, _ = run(post_raw("/api/send", json.dumps(body(reply_to="1" * 20)).encode()))
    assert status == 400


def test_the_largest_message_id_is_one_and_one_past_it_is_not():
    assert pagereads.is_message_id(str(pagereads.MESSAGE_ID_MAX))
    assert not pagereads.is_message_id(str(pagereads.MESSAGE_ID_MAX + 1))


def test_a_reply_to_past_sqlites_integer_is_refused_before_anything_is_read(rig, monkeypatch):
    monkeypatch.setattr(pageacts, "operator_id", lambda: pytest.fail("read"))
    for act_ in (check, send):
        assert act_(reply_to="9223372036854775808") == pageacts.refused("message-id-shape")


def test_take_back_with_no_operator_is_operator_unknown(rig):
    mid = send()["message_id"]
    operators()
    assert take_back(mid) == pageacts.taken("operator-unknown")
    assert wait_until(lambda: books_row(mid)[0] == "waiting")


def test_take_back_inside_an_agents_session_is_no_identity(rig):
    mid = send()["message_id"]
    world = World()
    try:
        world.real("alice")
        assert take_back(mid) == pageacts.taken("no-identity")
    finally:
        world.stop()


def test_take_back_with_the_daemon_stopped_is_offline(rig):
    mid = send()["message_id"]
    rig.daemon.stop()
    answer = take_back(mid)
    assert answer["outcome"] == "offline" and answer["withdrawn"] == []


def test_a_take_back_that_breaks_may_have_acted_and_logs_no_text(rig, monkeypatch,
                                                                 caplog):
    secret = rig.operator_token

    def broken(*a, **kw):
        raise RuntimeError(f"broke holding {secret}")

    monkeypatch.setattr(api, "delete", broken)
    with caplog.at_level(logging.DEBUG):
        assert take_back("5") == pageacts.taken("page-error", "unknown")
    assert "RuntimeError" in caplog.text and secret not in caplog.text


def test_his_credential_is_in_no_take_back_answer_or_log_line(rig, caplog, capsys):
    secret = rig.operator_token
    with caplog.at_level(logging.DEBUG):
        mid = send()["message_id"]
        assert wait_until(lambda: books_row(mid)[0] == "waiting")
        answers = [take_back(mid), take_back(mid), take_back("12a")]
    said = json.dumps(answers) + caplog.text + "".join(capsys.readouterr())
    assert secret and secret not in said


# --- connections ---------------------------------------------------------------------------

def test_no_connection_stays_open_after_each_act_answers(rig, monkeypatch):
    # Every connection opened on a thread while it runs an act's verb is kept, and each
    # must be closed by the time the act answers. With the cyclic collector off, one left
    # open would also warn when collected. The daemon's own connections open on its
    # threads and are not counted.
    acting = threading.local()
    opened: list[sqlite3.Connection] = []
    connect = sqlite3.connect

    def counted(*a, **kw):
        conn = connect(*a, **kw)
        if getattr(acting, "on", False):
            opened.append(conn)
        return conn

    def run_as_act(verb):
        def wrapped(*a, **kw):
            acting.on = True
            try:
                return verb(*a, **kw)
            finally:
                acting.on = False
        return wrapped

    def still_open() -> int:
        count = 0
        for conn in opened:
            try:
                conn.execute("SELECT 1")
            except sqlite3.ProgrammingError:
                continue
            count += 1
        return count

    monkeypatch.setattr(sqlite3, "connect", counted)
    for name in ("check", "send", "delete"):
        monkeypatch.setattr(api, name, run_as_act(getattr(api, name)))
    gc.collect()
    gc.disable()
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            assert check()["outcome"] == "would-send"
            assert opened and still_open() == 0
            mid = send()["message_id"]
            assert mid and still_open() == 0
            assert wait_until(lambda: books_row(mid)[0] == "waiting")
            seen = len(opened)
            assert take_back(mid)["outcome"] == "deleted"
            assert len(opened) > seen and still_open() == 0
            gc.collect()
        assert [str(w.message) for w in caught if issubclass(w.category, ResourceWarning)] == []
    finally:
        gc.enable()
