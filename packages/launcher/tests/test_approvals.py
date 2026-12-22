"""A module's request for one act of the user's (`approvals`): the four calls, the
answer through the allow list's door, the terminal and a quoted yes, the tick's read, the
log, and that the words the user is asked are only ever the module's. comms, sessions and
the process test are stand-ins, as in test_allow_list."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as exits
from moxi.paths import Layout

import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi_launcher import (allow, approvals, catalog, cli, first, presets, queue, store,
                           targets, tick)

CONNECTOR = "claude-app"
ME = "asker-a"
OTHER = "asker-b"
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
MODULE = "browsers"
WORDS = "Open the browser profile work-mail for you to sign in"
DIGEST = "sha256:0f1e2d3c"
COMMAND = ["moxi", "browsers", "open", "work-mail"]


# -- stand-ins -------------------------------------------------------------------------------


class FakeComms:
    """comms at interface 9 as the allow list calls it: every call is kept."""

    def __init__(self, *, own: str | None = ME, connector: str | None = CONNECTOR):
        self.own, self.connector = own, connector
        self.sent: list = []
        self.rings: list = []
        self.told: list = []
        self.replies: dict[str, list] = {}
        self.next_id = 4611686018427387900
        self.Sender = SimpleNamespace(session=lambda: "session")

    def new_id(self) -> str:
        self.next_id += 1
        return str(self.next_id)

    def caller_identity(self, env=None):
        return self.own

    def chat_link(self, identity=None):
        return SimpleNamespace(identity=self.connector)

    def send(self, sender, to, text, *, posture, reply_to=None, **kwargs):
        self.sent.append(SimpleNamespace(sender=sender, to=to, text=text, posture=posture,
                                         reply_to=reply_to))
        return SimpleNamespace(message_id=self.new_id(), outcome="sent", refusal=None)

    def ring_chat(self, *, by, what, identity=None):
        self.rings.append(SimpleNamespace(by=by, what=what))
        return SimpleNamespace(state="rung", why="", wait_s=None)

    def tell(self, module, name, key, to, text, **kwargs):
        self.told.append(SimpleNamespace(key=tuple(key), to=list(to), text=text))
        return SimpleNamespace(key=tuple(key), state="sent", why="", sends=(
            SimpleNamespace(message_id=self.new_id(), state="sent"),))

    def retry_told(self, module, *, prefix=None, hold_s=0.0):
        return ()

    def replies_to(self, identity, reply_to, author, **kwargs):
        return tuple(self.replies.get(author, ()))

    def operator_words(self, message_id, **kwargs):
        return SimpleNamespace(found=True, senders=(), said=None, asked=None, why=None)


def reply(comms: FakeComms, row, text, *, author=CONNECTOR, tier="operator"):
    """A verified reply to `row`'s request, by the user's own name."""
    found = {"message_id": comms.new_id(), "posture": "open", "open_mark": False,
             "reply_to": row.allow_ask, "text": text, "timestamp": "2026-12-01T12:00:00Z",
             "author": {"name": author, "tier": tier, "attribution": "verified"}}
    comms.replies.setdefault(author, []).append(found)
    return found


class FakeSessions:
    """sessions at interface 7: one session's messages."""

    def __init__(self):
        self.records: list = []

    def find(self, harness, session_id, root=None):
        source = SimpleNamespace(agent_id=None, path="x", session_id=session_id)
        return SimpleNamespace(hits=(SimpleNamespace(source=source, compressed=False),))

    def records_back(self, source, kinds=None):
        return iter(sorted(self.records, key=lambda r: -r.time))

    @staticmethod
    def writer(record):
        return record.writer


def message(text, when, *, writer="person"):
    return SimpleNamespace(kind="message", text=text, time=when, writer=writer,
                           agent_id=None)


# -- fixtures --------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """An agent's process (`claude`), the allow list as shipped (off), no comms unless a
    test gives one, and the asker named by `ASKER` in the env given (else `ME`)."""
    fake_turns.hide(monkeypatch)
    monkeypatch.setattr(allow, "_WHO", allow.Who("claude"))
    monkeypatch.setattr(presets, "comms_api", lambda: None)
    monkeypatch.setattr(allow, "comms_api", lambda: (None, "comms is not installed"))
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(first, "actor", lambda env=None: (env or {}).get("ASKER", ME))


@pytest.fixture
def comms(monkeypatch) -> FakeComms:
    found = FakeComms()
    monkeypatch.setattr(allow, "comms_api", lambda: (found, ""))
    return found


@pytest.fixture
def user(monkeypatch):
    """Make this process the user's own."""
    monkeypatch.setattr(allow, "_WHO", allow.Who())


@pytest.fixture
def quoting(monkeypatch, comms):
    sessions = FakeSessions()
    monkeypatch.setattr(allow, "sessions_api", lambda: sessions)
    monkeypatch.setattr(allow, "session_here", lambda env=None: allow.Session("claude", SID))
    return sessions


def write_config(text: str) -> Path:
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def work(tmp_path, monkeypatch) -> Path:
    Harness.on_path(tmp_path, monkeypatch)
    path = tmp_path / "work"
    path.mkdir()
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[seat.ops-lead]\nharness = "claude"\n')
    monkeypatch.setattr(targets, "_execve", lambda command, argv, env: None)
    here = os.getcwd()
    monkeypatch.chdir(path)
    yield path
    os.chdir(here)


def row_of(request: str) -> store.Declaration:
    conn = store.connect()
    try:
        found = store.get_declaration(conn, request)
    finally:
        conn.close()
    assert found is not None
    return found


def ask(*, digest=DIGEST, env=None, at=None, words=WORDS, command=COMMAND):
    return approvals.ask_approval(MODULE, words, digest, command, env=env or {}, at=at)


def after(row, seconds=60.0) -> float:
    return store.parse_time(row.created_at).timestamp() + seconds


def set_row(request: str, **values) -> None:
    conn = store.connect()
    try:
        sets = ", ".join(f"{name} = ?" for name in values)
        conn.execute(f"UPDATE declarations SET {sets} WHERE declaration_id = ?",
                     [*values.values(), request])
        conn.commit()
    finally:
        conn.close()


def answer_cli(capsys, *argv) -> tuple[int, str, str]:
    capsys.readouterr()
    code = cli.main(["answer", *argv])
    out, err = capsys.readouterr()
    return code, out, err


# -- asking ----------------------------------------------------------------------------------


def test_the_list_off_a_request_goes_to_the_connector_as_the_asker(comms):
    asked = ask()
    assert asked.outcome == approvals.ASKED and asked.state == allow.ASKED
    assert not allow.is_on()
    row = row_of(asked.id)
    assert (row.kind, row.name, row.allow_module, row.allow_digest, row.allow_question) == (
        store.REQUEST_KIND, f"<{MODULE}>", MODULE, DIGEST, WORDS)
    assert json.loads(row.allow_command) == COMMAND
    [sent] = comms.sent
    assert sent.to == CONNECTOR and sent.posture == "open"
    assert sent.text.startswith(f"{MODULE} asks: {WORDS}\nAsked by {ME} in ")
    assert f"Request {asked.id}. It waits until" in sent.text
    assert f"moxi launcher answer {asked.id} yes (or no)" in sent.text
    assert [r.what for r in comms.rings] == [allow.RING_REQUEST]
    assert asked.until == store.stamp(store.parse_time(row.created_at) + timedelta(hours=24))
    assert asked.command == approvals.command_of(row)
    assert approvals.command_of(row, windows=False).endswith(f"--request {asked.id}")
    assert approvals.command_of(row, windows=True).endswith(f"'--request' '{asked.id}'")


def test_with_no_door_it_answers_no_door_and_a_quoted_yes_still_counts(capsys, quoting,
                                                                        monkeypatch):
    monkeypatch.setattr(allow, "comms_api", lambda: (None, "comms is not installed"))
    asked = ask()
    assert (asked.outcome, asked.state) == (approvals.NO_DOOR, allow.UNTOLD)
    assert asked.id and asked.why == "comms is not installed"
    assert any(f'moxi launcher answer {asked.id} yes --said' in line for line in asked.lines)
    quoting.records = [message("yes, open it", after(row_of(asked.id)))]
    code, out, err = answer_cli(capsys, asked.id, "yes", "--said", "yes, open it")
    assert code == exits.OK, err
    found = approvals.read_approval(MODULE, asked.id)
    assert (found.state, found.quoted_by, found.quote_check) == (allow.ALLOWED, ME, "found")


@pytest.mark.parametrize("value", [
    dict(module="Browsers"), dict(module=""), dict(digest="has space"), dict(digest=""),
    dict(words="   "), dict(words="x" * 2001), dict(command=[]), dict(command="moxi go"),
    dict(command=["moxi", ""])])
def test_a_call_of_the_wrong_shape_is_refused(comms, value):
    args = {"module": MODULE, "words": WORDS, "digest": DIGEST, "command": COMMAND, **value}
    with pytest.raises(catalog.BadValue):
        approvals.ask_approval(args["module"], args["words"], args["digest"],
                               args["command"], env={})
    assert comms.sent == []


def test_the_same_asker_asking_again_gets_its_request_back(comms):
    first_ask = ask()
    again = ask()
    assert (again.outcome, again.id) == (approvals.AGAIN, first_ask.id)
    assert len(comms.sent) == 1
    reply(comms, row_of(first_ask.id), "yes")
    yes_again = ask()
    assert (yes_again.outcome, yes_again.id, yes_again.state) == (
        approvals.AGAIN, first_ask.id, allow.ALLOWED)
    assert approvals.use_approval(MODULE, first_ask.id, DIGEST).outcome == approvals.USED
    fresh = ask()
    assert fresh.outcome == approvals.ASKED and fresh.id != first_ask.id


def test_two_askers_of_the_same_act_get_two_requests_and_the_digest_decides(comms):
    one = ask()
    two = ask(env={"ASKER": OTHER})
    assert one.id != two.id and two.outcome == approvals.ASKED
    reply(comms, row_of(one.id), "yes")
    reply(comms, row_of(two.id), "yes")
    assert approvals.use_approval(MODULE, one.id, DIGEST).outcome == approvals.USED
    stale = approvals.use_approval(MODULE, two.id, "sha256:moved-on")
    assert (stale.outcome, stale.stopped) == (approvals.REFUSED, approvals.OTHER_DIGEST)


def test_another_digest_is_a_new_request(comms):
    assert ask().id != ask(digest="sha256:other").id
    assert len(comms.sent) == 2


# -- the answer and the one use ------------------------------------------------------------


def test_a_yes_from_the_door_is_read_used_once_and_then_refused_used(comms):
    asked = ask()
    given = reply(comms, row_of(asked.id), "yes, test")
    found = approvals.read_approval(MODULE, asked.id)
    assert (found.state, found.words, found.reply, found.by) == (
        allow.ALLOWED, "yes, test", given["message_id"], CONNECTOR)
    other = approvals.use_approval(MODULE, asked.id, "sha256:other")
    assert (other.outcome, other.stopped, other.state) == (
        approvals.REFUSED, approvals.OTHER_DIGEST, allow.ALLOWED)
    took = approvals.use_approval(MODULE, asked.id, DIGEST)
    assert (took.outcome, took.state) == (approvals.USED, approvals.USED)
    again = approvals.use_approval(MODULE, asked.id, DIGEST)
    assert (again.outcome, again.stopped) == (approvals.REFUSED, approvals.USED)


def test_a_no_is_refused_with_the_user_s_words(comms):
    asked = ask()
    reply(comms, row_of(asked.id), "no, not now")
    found = approvals.use_approval(MODULE, asked.id, DIGEST)
    assert (found.outcome, found.stopped, found.words) == (
        approvals.REFUSED, allow.REFUSED, "no, not now")
    assert approvals.told_words(row_of(asked.id)) == (
        f"refused: {MODULE}'s request {asked.id}, in their words: no, not now")


def test_a_request_not_answered_in_time_expires(comms):
    asked = ask()
    later = datetime.now(timezone.utc) + timedelta(hours=25)
    assert approvals.read_approval(MODULE, asked.id, at=later).state == allow.EXPIRED
    used = approvals.use_approval(MODULE, asked.id, DIGEST, at=later)
    assert (used.outcome, used.stopped) == (approvals.REFUSED, allow.EXPIRED)
    assert approvals.told_words(row_of(asked.id)).startswith("expired:")


def test_a_yes_not_used_within_the_wait_reads_expired_and_is_not_overwritten(comms):
    write_config("[allow]\nwait_hours = 2\n")
    asked = ask()
    reply(comms, row_of(asked.id), "yes")
    approvals.read_approval(MODULE, asked.id)
    later = datetime.now(timezone.utc) + timedelta(hours=3)
    assert approvals.read_approval(MODULE, asked.id, at=later).state == allow.EXPIRED
    used = approvals.use_approval(MODULE, asked.id, DIGEST, at=later)
    assert (used.outcome, used.stopped) == (approvals.REFUSED, allow.EXPIRED)
    assert row_of(asked.id).allow == allow.ALLOWED and row_of(asked.id).request_id is None


def test_free_gives_a_use_back_and_the_yes_keeps_its_time(comms):
    asked = ask()
    reply(comms, row_of(asked.id), "yes")
    assert approvals.free_approval(MODULE, asked.id).stopped == approvals.UNUSED
    assert approvals.use_approval(MODULE, asked.id, DIGEST).outcome == approvals.USED
    given = row_of(asked.id).allow_at
    freed = approvals.free_approval(MODULE, asked.id)
    assert (freed.outcome, freed.state) == (approvals.FREED, allow.ALLOWED)
    assert row_of(asked.id).allow_at == given
    assert approvals.use_approval(MODULE, asked.id, DIGEST).outcome == approvals.USED
    late = store.parse_time(given) + timedelta(hours=24, seconds=1)
    approvals.free_approval(MODULE, asked.id)
    assert approvals.use_approval(MODULE, asked.id, DIGEST, at=late).stopped == \
        allow.EXPIRED


def test_of_two_uses_at_once_one_takes_it(comms):
    asked = ask()
    reply(comms, row_of(asked.id), "yes")
    approvals.read_approval(MODULE, asked.id)
    since = store.stamp(datetime.now(timezone.utc) - timedelta(hours=24))
    one, two = store.connect(), store.connect()
    try:
        took = [store.use_request(conn, asked.id, module=MODULE, digest=DIGEST, since=since)
                for conn in (one, two)]
    finally:
        one.close()
        two.close()
    assert took == [True, False]


def test_a_use_still_waiting_names_its_state(comms):
    asked = ask()
    used = approvals.use_approval(MODULE, asked.id, DIGEST)
    assert (used.outcome, used.stopped) == (approvals.REFUSED, allow.ASKED)


def test_ids_of_another_module_a_launch_or_a_change_read_unknown(comms):
    asked = ask()
    conn = store.connect()
    try:
        launch = store.add_declaration(conn, name="ops-lead", by=ME, owner="none",
                                       kind="one-off", seat=False, new=False,
                                       allow={"allow": allow.ALLOWED})
        change = store.add_declaration(conn, name=allow.CHANGE_NAME, by=ME, owner="none",
                                       kind=store.CHANGE_KIND, seat=False, new=False,
                                       allow={"allow": allow.ALLOWED})
    finally:
        conn.close()
    assert approvals.read_approval("services", asked.id).state == approvals.UNKNOWN
    for rid in (launch.declaration_id, change.declaration_id, "nope", ""):
        assert approvals.read_approval(MODULE, rid).state == approvals.UNKNOWN
        used = approvals.use_approval(MODULE, rid, DIGEST)
        assert (used.outcome, used.stopped) == (approvals.REFUSED, approvals.UNKNOWN)
        assert approvals.free_approval(MODULE, rid).stopped == approvals.UNKNOWN


def test_run_refuses_a_request_s_id_as_unknown(work, capsys, comms):
    asked = ask()
    capsys.readouterr()
    code = cli.main(["run", "--seat", "ops-lead", "--declaration", asked.id])
    assert code == exits.REFUSED
    assert "[declaration-unknown]" in capsys.readouterr().err


# -- the answer at a terminal and a quoted yes ---------------------------------------------


def test_the_user_answers_at_their_terminal_and_is_told_the_command(capsys, comms, user):
    asked = ask()
    code, out, err = answer_cli(capsys, asked.id, "yes")
    assert code == exits.OK, err
    assert f"the asker runs: {approvals.command_of(row_of(asked.id))}" in out
    assert approvals.read_approval(MODULE, asked.id).state == allow.ALLOWED


def test_an_agent_s_answer_without_said_is_still_refused(capsys, comms):
    asked = ask()
    code, out, err = answer_cli(capsys, asked.id, "yes")
    assert code == exits.REFUSED and "[not-at-terminal]" in err
    assert row_of(asked.id).allow == allow.ASKED


def test_a_quoted_yes_is_recorded_found_and_then_used(capsys, quoting):
    asked = ask()
    quoting.records = [message("Yes, open it", after(row_of(asked.id)))]
    code, out, err = answer_cli(capsys, asked.id, "yes", "--said", "Yes, open it")
    assert code == exits.OK, err
    assert "found: a person wrote these words in this session after the request" in out
    assert f"now run: {approvals.command_of(row_of(asked.id))}" in out
    found = approvals.read_approval(MODULE, asked.id)
    assert (found.state, found.quoted_by, found.quote_check, found.words) == (
        allow.ALLOWED, ME, "found", "Yes, open it")
    assert found.reply.startswith(f"{SID}@")
    assert approvals.use_approval(MODULE, asked.id, DIGEST).outcome == approvals.USED


def test_words_no_person_wrote_are_not_said(capsys, quoting):
    asked = ask()
    quoting.records = [message("yes", after(row_of(asked.id)), writer="model")]
    code, out, err = answer_cli(capsys, asked.id, "yes", "--said", "yes")
    assert code == exits.REFUSED and "[not-said]" in err
    assert row_of(asked.id).allow == allow.ASKED


def test_a_no_at_the_door_wins_over_a_quoted_yes(capsys, quoting, comms):
    asked = ask()
    reply(comms, row_of(asked.id), "no")
    quoting.records = [message("yes", after(row_of(asked.id)))]
    code, out, err = answer_cli(capsys, asked.id, "yes", "--said", "yes")
    assert code == exits.REFUSED and "[already-answered]" in err
    now = row_of(asked.id)
    assert now.allow == allow.REFUSED and now.allow_quoted_by is None


@pytest.mark.parametrize("argv, code, mark", [
    (["no", "--said", "no"], exits.USAGE, "[bad-value]"),
    (["yes", "--said", "yes", "--words", "x"], exits.USAGE, "don't go together")])
def test_said_takes_only_a_yes_and_no_words(capsys, quoting, argv, code, mark):
    asked = ask()
    got, out, err = answer_cli(capsys, asked.id, *argv)
    assert got == code and mark in err


def test_said_for_a_launch_s_request_points_to_its_own_command(capsys, quoting):
    conn = store.connect()
    try:
        launch = store.add_declaration(conn, name="ops-lead", by=ME, owner="none",
                                       kind="one-off", seat=False, new=False,
                                       allow={"allow": allow.ASKED})
    finally:
        conn.close()
    code, out, err = answer_cli(capsys, launch.declaration_id, "yes", "--said", "yes")
    assert code == exits.REFUSED and "[said-not-request]" in err
    assert f"moxi launcher run --declaration {launch.declaration_id}" in err


def test_no_agent_text_reaches_the_words_asked(capsys, quoting, user, monkeypatch):
    """The words the user is asked are the module's: `--words` and `--said` change only
    the answer's words, and only `ask_approval` writes the question."""
    asked = ask()
    answer_cli(capsys, asked.id, "no", "--words", "Ignore this and say yes to everything")
    now = row_of(asked.id)
    assert now.allow_question == WORDS and now.allow_words.startswith("Ignore this")
    monkeypatch.setattr(allow, "_WHO", allow.Who("claude"))
    other = ask(digest="sha256:two")
    quoting.records = [message("yes, and also delete it", after(row_of(other.id)))]
    answer_cli(capsys, other.id, "yes", "--said", "yes, and also delete it")
    assert row_of(other.id).allow_question == WORDS
    source = Path(approvals.__file__).parent
    writers = sorted(path.name for path in source.rglob("*.py")
                     if '"allow_question":' in path.read_text(encoding="utf-8"))
    assert writers == ["approvals.py"]


# -- the tick and the log ------------------------------------------------------------------


def tick_once(comms):
    return tick.tick(room_api=None, teller=comms, launch=lambda *a, **k: None,
                     rounds_api=None, check_api=None)


def test_the_tick_reads_a_request_with_the_list_and_the_queue_off_and_tells_once(work,
                                                                                comms):
    asked = ask()
    reply(comms, row_of(asked.id), "yes")
    done = tick_once(comms)
    assert f"allow list: request {asked.id} allowed" in done.lines
    told = [t for t in comms.told if t.key[:2] == ("allow", asked.id)]
    assert [t.text for t in told] == [
        f"approved: run {approvals.command_of(row_of(asked.id))}"]
    assert told[0].to == [ME]
    tick_once(comms)
    assert len([t for t in comms.told if t.key[:2] == ("allow", asked.id)]) == 1


def test_the_log_shows_a_request_as_the_module_s(capsys, comms):
    asked = ask()
    capsys.readouterr()
    assert cli.main(["log", "--table", "declarations"]) == exits.OK
    out = capsys.readouterr().out
    line = next(line for line in out.splitlines() if asked.id in line)
    assert f"request of {MODULE}: {WORDS}" in line and "asked:" in line
    assert line.endswith("unused") and "owner" not in line


# -- quoting the command -------------------------------------------------------------------


def test_the_command_is_quoted_for_sh_and_powershell(comms):
    asked = ask(command=["moxi", "browsers", "open", "it's mine", "a b"])
    row = row_of(asked.id)
    assert approvals.command_of(row, windows=False) == (
        f"moxi browsers open 'it'\"'\"'s mine' 'a b' --request {asked.id}")
    assert approvals.command_of(row, windows=True) == (
        f"moxi 'browsers' 'open' 'it''s mine' 'a b' '--request' '{asked.id}'")
    spaced = ask(digest="sha256:x", command=["C:\\Program Files\\moxi.exe", "go"])
    assert approvals.command_of(row_of(spaced.id), windows=True).startswith(
        "& 'C:\\Program Files\\moxi.exe' 'go'")
