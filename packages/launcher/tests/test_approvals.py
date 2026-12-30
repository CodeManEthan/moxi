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
    """comms at interface 11 as the allow list calls it: every call is kept, and the
    messages in `marked` carry the person mark."""

    def __init__(self, *, own: str | None = ME, connector: str | None = CONNECTOR):
        self.own, self.connector = own, connector
        self.marked: set[str] = set()
        self.keeps = True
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

    def attributed(self, message_id, **kwargs):
        return {"message_id": message_id, "person": message_id in self.marked}

    def keeps_person_mark(self, **kwargs):
        return self.keeps


def reply(comms: FakeComms, row, text, *, author=CONNECTOR, tier="operator",
          person=True):
    """A verified reply to `row`'s request, by the user's own name, with comms' person
    mark unless `person` is false."""
    found = {"message_id": comms.new_id(), "posture": "open", "open_mark": False,
             "reply_to": row.allow_ask, "text": text, "timestamp": "2026-12-01T12:00:00Z",
             "author": {"name": author, "tier": tier, "attribution": "verified"}}
    if person:
        comms.marked.add(found["message_id"])
    comms.replies.setdefault(author, []).append(found)
    return found


class FakeSessions:
    """sessions at interface 20: one session's messages."""

    def __init__(self):
        self.records: list = []
        #: Records given in the record's own order, read back as written, not by time.
        self.ordered = False
        self.hits = True

    def find(self, harness, session_id, root=None):
        source = SimpleNamespace(agent_id=None, path="x", session_id=session_id)
        return SimpleNamespace(hits=(SimpleNamespace(source=source, compressed=False),)
                               if self.hits else ())

    def records_back(self, source, kinds=None):
        if self.ordered:
            return iter(list(reversed(self.records)))
        return iter(sorted(self.records, key=lambda r: -r.time))

    @staticmethod
    def writer(record):
        return record.writer


def message(text, when, *, writer="person", sent=...):
    """A message whose line was written at `when` and sent at `sent` (`when` unless
    given)."""
    return SimpleNamespace(kind="message", text=text, time=when, writer=writer,
                           agent_id=None, sent=when if sent is ... else sent)


# -- fixtures --------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """An agent's process (`claude`), the allow list as shipped (off), no comms unless a
    test gives one, and the asker named by `ASKER` in the env given (else `ME`), as its
    comms name."""
    fake_turns.hide(monkeypatch)
    monkeypatch.setattr(allow, "_WHO", allow.Who("claude"))
    monkeypatch.setattr(allow, "person", lambda: False)
    monkeypatch.setattr(presets, "comms_api", lambda: None)
    monkeypatch.setattr(allow, "comms_api", lambda: (None, "comms is not installed"))
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(first, "actor", lambda env=None: (env or {}).get("ASKER", ME))
    monkeypatch.setattr(first, "comms_name",
                        lambda env=None: (env or {}).get("ASKER", ME))


@pytest.fixture
def comms(monkeypatch) -> FakeComms:
    found = FakeComms()
    monkeypatch.setattr(allow, "comms_api", lambda: (found, ""))
    return found


@pytest.fixture
def user(monkeypatch):
    """Make this process the user's own, at their terminal."""
    monkeypatch.setattr(allow, "_WHO", allow.Who())
    monkeypatch.setattr(allow, "person", lambda: True)


@pytest.fixture
def quoting(monkeypatch, comms):
    sessions = FakeSessions()
    monkeypatch.setattr(allow, "sessions_api", lambda interface=None: sessions)
    monkeypatch.setattr(allow, "session_here",
                        lambda env=None: allow.Session("claude", SID, window=True))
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
    dict(words="   "), dict(words="x" * 140001), dict(command=[]), dict(command="moxi go"),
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


def test_two_askers_of_the_same_act_meet_one_request_and_the_digest_decides(comms):
    one = ask()
    two = ask(env={"ASKER": OTHER})
    assert (two.id, two.outcome) == (one.id, approvals.AGAIN) and len(comms.sent) == 1
    assert two.asker == ME
    reply(comms, row_of(one.id), "yes")
    stale = approvals.use_approval(MODULE, two.id, "sha256:moved-on")
    assert (stale.outcome, stale.stopped) == (approvals.REFUSED, approvals.OTHER_DIGEST)
    assert approvals.use_approval(MODULE, one.id, DIGEST).outcome == approvals.USED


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
    assert code == exits.REFUSED and f"Not counted: {allow.NOT_HELD}." in err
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


# -- who may answer a module's request ----------------------------------------------------


def launch_row(comms: FakeComms, *, door=CONNECTOR) -> store.Declaration:
    """A launch's request, asked through `door`, as `declare` leaves it."""
    conn = store.connect()
    try:
        row = store.add_declaration(conn, name="ops-lead", by=ME, owner="none",
                                    kind="one-off", seat=False, new=False,
                                    allow={"allow": allow.ASKED})
        store.set_allow(conn, row.declaration_id, states=(allow.ASKED,), allow_door=door,
                        allow_ask=comms.new_id(), allow_to=ME)
        return store.get_declaration(conn, row.declaration_id)
    finally:
        conn.close()


def said(capsys, request, words):
    return answer_cli(capsys, request, "yes", "--said", words)


def test_at_the_terminal_a_module_s_request_needs_the_person_test(capsys, comms,
                                                                  monkeypatch):
    asked = ask()
    monkeypatch.setattr(allow, "_WHO", allow.Who())
    code, out, err = answer_cli(capsys, asked.id, "yes")
    assert code == exits.REFUSED and "[not-at-terminal]" in err
    assert "to a module's request only at their own terminal" in err
    assert row_of(asked.id).allow == allow.ASKED
    monkeypatch.setattr(allow, "person", lambda: True)
    code, out, err = answer_cli(capsys, asked.id, "yes")
    assert code == exits.OK, err
    assert row_of(asked.id).allow == allow.ALLOWED


def test_at_the_terminal_a_launch_s_request_is_unchanged(capsys, comms, monkeypatch):
    row = launch_row(comms)
    monkeypatch.setattr(allow, "_WHO", allow.Who())
    code, out, err = answer_cli(capsys, row.declaration_id, "yes")
    assert code == exits.OK, err
    assert row_of(row.declaration_id).allow == allow.ALLOWED
    other = launch_row(comms)
    monkeypatch.setattr(allow, "_WHO", allow.Who("claude"))
    monkeypatch.setattr(allow, "person", lambda: True)
    code, out, err = answer_cli(capsys, other.declaration_id, "yes")
    assert code == exits.REFUSED and "[not-at-terminal]" in err


def test_an_operator_reply_counts_for_a_module_s_request_only_with_the_mark(comms):
    asked = ask()
    unmarked = reply(comms, row_of(asked.id), "yes", person=False)
    found = approvals.read_approval(MODULE, asked.id)
    assert found.state == allow.ASKED
    assert any(allow.NO_MARK in line for line in found.lines), found.lines
    assert row_of(asked.id).allow_quoted_by is None
    comms.marked.add(unmarked["message_id"])
    assert approvals.read_approval(MODULE, asked.id).state == allow.ALLOWED


@pytest.mark.parametrize("old", ["no-keeps", "no-calls"])
def test_an_older_comms_keeps_no_mark_and_its_operator_reply_is_not_counted(comms,
                                                                           monkeypatch,
                                                                           old):
    asked = ask()
    if old == "no-keeps":
        comms.keeps = False
    else:
        monkeypatch.delattr(FakeComms, "attributed")
    reply(comms, row_of(asked.id), "yes", person=False)
    found = approvals.read_approval(MODULE, asked.id)
    assert found.state == allow.ASKED
    assert any(allow.OLD_MARK in line for line in found.lines), found.lines


def test_comms_that_can_t_say_whether_it_marked_is_not_read_now(comms, monkeypatch):
    asked = ask()
    reply(comms, row_of(asked.id), "yes", person=False)

    def down(message_id, **kwargs):
        raise OSError("comms is down")

    monkeypatch.setattr(comms, "attributed", down)
    found = approvals.read_approval(MODULE, asked.id)
    assert found.state == allow.ASKED


def test_a_launch_s_operator_reply_counts_with_no_mark(comms):
    row = launch_row(comms)
    reply(comms, row, "yes", person=False)
    assert allow.answer_of(row, api=comms).row.allow == allow.ALLOWED


AGENT_DOOR = "helper-agent"


@pytest.mark.parametrize("text, state", [
    ("yes", allow.ASKED),
    ('Yes, they said "yes, go ahead"', allow.ALLOWED),
    ('Yes, they said "yes, but wait until I have read it"', allow.ASKED)])
def test_a_door_that_is_an_agent_counts_only_the_person_s_quoted_yes(comms, text, state):
    write_config(f'[allow]\ndoor = "{AGENT_DOOR}"\n')
    asked = ask()
    [sent] = comms.sent
    assert sent.to == AGENT_DOOR and "a reply without their words is no answer" in sent.text
    reply(comms, row_of(asked.id), text, author=AGENT_DOOR, tier="chosen", person=False)
    found = approvals.read_approval(MODULE, asked.id)
    assert found.state == state
    if state == allow.ASKED:
        assert any(allow.NOT_QUOTED_DOOR in line for line in found.lines), found.lines


def test_a_launch_s_door_that_is_an_agent_still_counts_a_plain_yes(comms):
    row = launch_row(comms, door=AGENT_DOOR)
    reply(comms, row, "yes", author=AGENT_DOOR, tier="chosen", person=False)
    assert allow.answer_of(row, api=comms).row.allow == allow.ALLOWED


@pytest.mark.parametrize("typed", [
    "Yes, but wait until I have checked the script",
    "No, not yet. I'd say yes once the test passes"])
def test_yes_quoted_out_of_a_message_that_isn_t_a_plain_yes_is_not_counted(capsys,
                                                                           quoting, typed):
    asked = ask()
    quoting.records = [message(typed, after(row_of(asked.id)))]
    code, out, err = said(capsys, asked.id, "yes")
    assert code == exits.REFUSED
    assert f"Not counted: {allow.NOT_PLAIN_YES.format(text=typed)}." in err
    assert "Tell them so now, and ask them again here." in err
    assert row_of(asked.id).allow == allow.ASKED


def test_of_two_messages_that_hold_the_words_the_newer_is_judged(capsys, quoting):
    asked = ask()
    row = row_of(asked.id)
    quoting.records = [message("yes, open it", after(row, 10)),
                       message("yes, but wait", after(row, 20))]
    code, out, err = said(capsys, asked.id, "yes")
    assert code == exits.REFUSED and "doesn't say a plain yes" in err
    assert row_of(asked.id).allow == allow.ASKED


@pytest.mark.parametrize("sent, reason", [
    (-30.0, allow.SENT_BEFORE), (None, allow.NOT_TIMED)])
def test_a_yes_sent_before_the_request_or_with_no_sending_time_is_not_counted(
        capsys, quoting, sent, reason):
    asked = ask()
    row = row_of(asked.id)
    quoting.records = [message("yes", after(row, 40),
                               sent=None if sent is None else after(row, sent))]
    code, out, err = said(capsys, asked.id, "yes")
    assert code == exits.REFUSED and f"Not counted: {reason}." in err
    assert row_of(asked.id).allow == allow.ASKED


def test_a_message_sent_before_the_request_between_two_after_it_is_read_past(capsys,
                                                                            quoting):
    asked = ask()
    row = row_of(asked.id)
    quoting.records = [message("yes", after(row, 10)),
                       message("yes", after(row, 20), sent=after(row, -5)),
                       message("thanks", after(row, 30))]
    code, out, err = said(capsys, asked.id, "yes")
    assert code == exits.OK, err
    assert row_of(asked.id).allow_reply == pointer_at(row, 10)


def pointer_at(row, seconds) -> str:
    """The pointer a yes found `seconds` after `row`'s request is recorded with."""
    when = datetime.fromtimestamp(after(row, seconds), timezone.utc)
    return f"{SID}@{when.strftime('%Y-%m-%dT%H:%M:%SZ')}"


def waiting_prompt_records(row, order, line):
    """A session's record, in its own order: the yes typed mid-turn after the request,
    and a yes typed before it that waited. In order 1 the older prompt joins after the yes,
    its line at `line` seconds from the request; in order 2 it stands before it."""
    turn = message("working on it", after(row, 5), writer="model")
    the_yes = message("yes", after(row, 30))
    older = message("yes", after(row, line), sent=after(row, -10))
    done = message("done", after(row, 50), writer="model")
    if order == 1:
        return [turn, the_yes, done, older]
    return [older, turn, the_yes, done]


@pytest.mark.parametrize("order, line", [(1, 60.0), (1, -10.0), (2, -10.0), (2, 1.0)])
def test_the_yes_is_found_whichever_side_an_older_waiting_prompt_stands(capsys, quoting,
                                                                        order, line):
    asked = ask()
    row = row_of(asked.id)
    quoting.ordered = True
    quoting.records = waiting_prompt_records(row, order, line)
    code, out, err = said(capsys, asked.id, "yes")
    assert code == exits.OK, err
    found = row_of(asked.id)
    assert (found.allow, found.allow_quote_check) == (allow.ALLOWED, "found")
    assert found.allow_reply == pointer_at(row, 30)


def test_only_a_line_no_person_wrote_older_than_the_request_ends_the_reading(quoting):
    asked = ask()
    row = row_of(asked.id)
    quoting.ordered = True
    quoting.records = [message("yes", after(row, 30)),
                       message("earlier work", after(row, -60), writer="model")]
    session = allow.Session("claude", SID, window=True)
    with pytest.raises(allow.NotCounted) as caught:
        allow.check_typed("yes", store.parse_time(row.created_at), session,
                          sessions=quoting)
    assert caught.value.reason == allow.NOT_HELD
    quoting.records = [message("yes", after(row, 30)),
                       message("an older prompt", after(row, -60))]
    assert allow.check_typed("yes", store.parse_time(row.created_at), session,
                             sessions=quoting) == after(row, 30)


def reason_setup(reason, quoting, monkeypatch, row):
    """Make a quoted "yes" to `row` fail for `reason`."""
    session = allow.Session("claude", SID, window=True)
    records = [message("yes", after(row))]
    if reason == allow.NOT_HELD:
        records = [message("sure", after(row))]
    elif reason == allow.SENT_BEFORE:
        records = [message("yes", after(row), sent=after(row, -1))]
    elif reason == allow.NOT_TIMED:
        records = [message("yes", after(row), sent=None)]
    elif reason == allow.NOT_PLAIN_YES:
        records = [message("yes, but wait", after(row))]
    elif reason == allow.NO_WRITER:
        session = allow.Session("codex", SID, window=True)
    elif reason == allow.OLD_SESSIONS:
        monkeypatch.setattr(allow, "sessions_api", lambda interface=None: None)
    elif reason == allow.NO_RECORD:
        quoting.hits = False
    elif reason == allow.NO_WINDOW:
        session = allow.Session("claude", SID, window=False)
    quoting.records = records
    monkeypatch.setattr(allow, "session_here", lambda env=None: session)


REASONS = [allow.NOT_HELD, allow.SENT_BEFORE, allow.NOT_TIMED, allow.NOT_PLAIN_YES,
           allow.NO_WRITER, allow.OLD_SESSIONS, allow.NO_RECORD, allow.NO_WINDOW]


@pytest.mark.parametrize("then", ["door", "terminal"])
@pytest.mark.parametrize("reason", REASONS)
def test_each_reason_records_nothing_and_the_door_and_terminal_still_count(
        capsys, quoting, comms, monkeypatch, reason, then):
    asked = ask()
    row = row_of(asked.id)
    reason_setup(reason, quoting, monkeypatch, row)
    code, out, err = said(capsys, asked.id, "yes")
    assert code == exits.REFUSED, err
    assert err.startswith("Not counted: "), err
    assert f"Request {asked.id} is still waiting, and nothing was recorded." in err
    assert ("Tell them so now" in err) == (reason in allow.ASK_AGAIN)
    assert f"They can answer where it was sent: {CONNECTOR}." in err
    assert f"At their own terminal: moxi launcher answer {asked.id} yes" in err
    now = row_of(asked.id)
    assert (now.allow, now.allow_quoted_by, now.allow_words) == (allow.ASKED, None, None)
    if then == "door":
        reply(comms, now, "yes")
        assert approvals.read_approval(MODULE, asked.id).state == allow.ALLOWED
    else:
        monkeypatch.setattr(allow, "_WHO", allow.Who())
        monkeypatch.setattr(allow, "person", lambda: True)
        code, out, err = answer_cli(capsys, asked.id, "yes")
        assert code == exits.OK, err
        assert row_of(asked.id).allow == allow.ALLOWED


def test_a_session_with_no_window_is_not_counted(capsys, quoting, monkeypatch):
    asked = ask()
    quoting.records = [message("yes", after(row_of(asked.id)))]
    for window in (False, None):
        monkeypatch.setattr(allow, "session_here",
                            lambda env=None, w=window: allow.Session("claude", SID, window=w))
        code, out, err = said(capsys, asked.id, "yes")
        assert code == exits.REFUSED and f"Not counted: {allow.NO_WINDOW}." in err


def test_services_own_request_names_its_command_last(capsys, quoting):
    asked = approvals.ask_approval("services", WORDS, DIGEST,
                                   ["moxi", "services", "approve", "it"], env={})
    quoting.records = [message("sure", after(row_of(asked.id)))]
    code, out, err = said(capsys, asked.id, "yes")
    assert code == exits.REFUSED
    from moxi_launcher.api import _shell_command

    own = _shell_command(["moxi", "services", "approve", "it"])
    assert err.rstrip().splitlines()[-1] == f"Or there: {own}"


def test_a_launch_s_quote_is_unchanged_with_no_sending_time_or_window(quoting, comms,
                                                                      monkeypatch):
    row = launch_row(comms)
    write_config("[allow]\nenabled = true\n")
    quoting.records = [message("Yes, and thanks", after(row), sent=None)]
    monkeypatch.setattr(allow, "session_here",
                        lambda env=None: allow.Session("claude", SID))
    now, lines = allow.quote(row, "Yes", api=comms, sessions=quoting, env={})
    assert (now.allow, now.allow_quote_check) == (allow.ALLOWED, "found")


def test_typed_yes_says_found_and_window_and_why_not(quoting, monkeypatch):
    asked = ask()
    row = row_of(asked.id)
    monkeypatch.setattr(allow, "session_here",
                        lambda env=None: allow.Session("claude", SID, window=True))
    assert approvals.typed_yes() == allow.TypedYes(found=True, window=True, why="")
    for reason in (allow.NO_WRITER, allow.OLD_SESSIONS, allow.NO_RECORD):
        reason_setup(reason, quoting, monkeypatch, row)
        assert approvals.typed_yes() == allow.TypedYes(found=False, window=True,
                                                       why=reason)
        quoting.hits = True
        monkeypatch.setattr(allow, "sessions_api", lambda interface=None: quoting)
    monkeypatch.setattr(allow, "session_here",
                        lambda env=None: allow.Session("claude", None, window=True))
    assert approvals.typed_yes() == allow.TypedYes(found=False, window=True,
                                                   why=allow.NO_RECORD)
    monkeypatch.setattr(allow, "session_here",
                        lambda env=None: allow.Session("claude", SID, window=False))
    assert approvals.typed_yes() == allow.TypedYes(found=True, window=False,
                                                   why=allow.NO_WINDOW)

    def broken(env=None):
        raise RuntimeError("turns fell over")

    monkeypatch.setattr(allow, "session_here", broken)
    found = approvals.typed_yes()
    assert (found.found, found.window) == (False, False) and "turns fell over" in found.why


def test_typed_yes_asks_sessions_for_the_sending_times(monkeypatch):
    asked_for = []
    monkeypatch.setattr(allow, "session_here",
                        lambda env=None: allow.Session("claude", SID, window=True))
    monkeypatch.setattr(allow, "sessions_api",
                        lambda interface=None: asked_for.append(interface))
    assert approvals.typed_yes().why == allow.OLD_SESSIONS
    assert asked_for == [allow.SENT_INTERFACE]


def test_replies_says_whether_a_reply_at_the_door_is_read(comms, monkeypatch):
    asked = ask()
    assert (asked.replies, asked.door) == (True, CONNECTOR)
    assert approvals.read_approval(MODULE, asked.id).replies
    comms.own = None
    write_config(f'[allow]\ndoor = "{AGENT_DOOR}"\n')
    notice = ask(digest="sha256:notice")
    assert notice.outcome == approvals.ASKED, (notice.why, notice.lines)
    assert (notice.replies, notice.door) == (False, None)
    comms.own = ME
    write_config('[allow]\ndoor = "terminal"\n')
    at_terminal = ask(digest="sha256:terminal")
    assert (at_terminal.replies, at_terminal.door) == (False, None)
    monkeypatch.setattr(allow, "comms_api", lambda: (None, "comms is not installed"))
    none = ask(digest="sha256:none")
    assert none.outcome == approvals.NO_DOOR and (none.replies, none.door) == (False, None)
    reply(comms, row_of(asked.id), "yes")
    monkeypatch.setattr(allow, "comms_api", lambda: (comms, ""))
    assert approvals.read_approval(MODULE, asked.id).replies is False


# -- ending a request -------------------------------------------------------------------------


def ended_told(comms, request):
    return [t for t in comms.told if t.key == ("allow", request, approvals.ENDED)]


@pytest.mark.parametrize("state", ["asked", "untold", "allowed"])
def test_end_closes_a_request_that_waits_or_holds_an_unused_yes(comms, monkeypatch, state):
    if state == "untold":
        monkeypatch.setattr(allow, "comms_api", lambda: (None, "comms is not installed"))
    asked = ask()
    if state == "allowed":
        reply(comms, row_of(asked.id), "yes")
        assert approvals.read_approval(MODULE, asked.id).state == allow.ALLOWED
    monkeypatch.setattr(allow, "comms_api", lambda: (comms, ""))
    ended = approvals.end_approval(MODULE, asked.id, "the profile was removed")
    assert (ended.outcome, ended.state) == (approvals.ENDED, approvals.ENDED)
    assert ended.why == "ended: the profile was removed"
    assert f"ended by {MODULE}: the profile was removed" in ended.lines[0]
    [told] = ended_told(comms, asked.id)
    assert told.to == [ME] and "no answer to it counts now" in told.text
    again = approvals.end_approval(MODULE, asked.id, "again")
    assert (again.outcome, again.stopped) == (approvals.REFUSED, approvals.ENDED)
    assert len(ended_told(comms, asked.id)) == 1
    reply(comms, row_of(asked.id), "yes")
    assert approvals.read_approval(MODULE, asked.id).state == approvals.ENDED
    used = approvals.use_approval(MODULE, asked.id, DIGEST)
    assert (used.outcome, used.stopped) == (approvals.REFUSED, approvals.ENDED)
    fresh = ask()
    assert fresh.outcome == approvals.ASKED and fresh.id != asked.id
    assert row_of(asked.id).allow == allow.EXPIRED


def test_an_ended_request_takes_no_quoted_or_terminal_answer(capsys, quoting, comms,
                                                             monkeypatch):
    asked = ask()
    approvals.end_approval(MODULE, asked.id, "not needed")
    quoting.records = [message("yes", after(row_of(asked.id)))]
    code, out, err = said(capsys, asked.id, "yes")
    assert code != exits.OK
    monkeypatch.setattr(allow, "_WHO", allow.Who())
    monkeypatch.setattr(allow, "person", lambda: True)
    code, out, err = answer_cli(capsys, asked.id, "yes")
    assert code != exits.OK
    assert approvals.read_approval(MODULE, asked.id).state == approvals.ENDED


@pytest.mark.parametrize("state", [allow.REFUSED, allow.EXPIRED, approvals.USED])
def test_end_of_a_request_that_is_over_does_nothing_and_says_so(comms, state):
    asked = ask()
    at = None
    if state == allow.REFUSED:
        reply(comms, row_of(asked.id), "no")
        approvals.read_approval(MODULE, asked.id)
    elif state == approvals.USED:
        reply(comms, row_of(asked.id), "yes")
        approvals.use_approval(MODULE, asked.id, DIGEST)
    else:
        at = datetime.now(timezone.utc) + timedelta(hours=25)
    before = row_of(asked.id)
    found = approvals.end_approval(MODULE, asked.id, "late", at=at)
    assert (found.outcome, found.stopped) == (approvals.REFUSED, state)
    assert ended_told(comms, asked.id) == []
    assert row_of(asked.id).allow_why == before.allow_why


def test_end_of_another_module_s_id_or_none_is_unknown(comms):
    asked = ask()
    for module, rid in (("services", asked.id), (MODULE, "nope")):
        found = approvals.end_approval(module, rid, "mine")
        assert (found.outcome, found.state) == (approvals.REFUSED, approvals.UNKNOWN)
    assert row_of(asked.id).allow == allow.ASKED and ended_told(comms, asked.id) == []


def test_a_yes_quoted_without_its_message_found_is_not_used(comms):
    asked = ask()
    set_row(asked.id, allow=allow.ALLOWED, allow_quoted_by=ME,
            allow_quote_check="unchecked: the session's records can't be read",
            allow_at=store.stamp(datetime.now(timezone.utc)))
    used = approvals.use_approval(MODULE, asked.id, DIGEST)
    assert (used.outcome, used.stopped) == (approvals.REFUSED, approvals.UNCHECKED)


def test_words_up_to_the_limit_are_sent_whole_in_parts_then_the_question(comms):
    words = "".join(chr(ord("a") + n % 26) for n in range(approvals.words_limit()))
    asked = ask(words=words)
    assert approvals.words_limit() == 140000
    assert (asked.outcome, asked.state) == (approvals.ASKED, allow.ASKED)
    assert row_of(asked.id).allow_question == words
    *parts, question = comms.sent
    assert len(parts) == 10 and {p.posture for p in parts} == {allow.POSTURE_NONE}
    assert "".join("\n".join(p.text.split("\n")[1:-1]) for p in parts) == words
    assert question.posture == allow.POSTURE_OPEN and words[:1000] not in question.text
    with pytest.raises(catalog.BadValue):
        ask(words=words + "w", digest="sha256:more")
    assert len(comms.sent) == 11
