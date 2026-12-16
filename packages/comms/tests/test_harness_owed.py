"""Reply reminders on Codex and OpenCode through turns' stop handler."""

from __future__ import annotations

import itertools

import pytest
from conftest import clock_reads_warm, frame_kinds, wait_until

from moxi_comms import codex_threads, owed
from moxi_comms.adapters.codex import CodexAdapter
from moxi_comms.adapters.codex_roster import CodexAgent
from fake_turns import FakeSession, fake_find
from opencode_host_kit import fast_backoff, hosted_adapter

CODEX = "planner@proj-a"
OPENCODE = "coder@proj-a"
PASSWORD = "test-password"


@pytest.fixture(autouse=True)
def _gate_reads_warm(monkeypatch):
    clock_reads_warm(monkeypatch, "codex", "opencode")


def injected(rig, identity, msg) -> None:
    assert wait_until(lambda: rig.daemon.injected_through.get(identity) == msg.id)


def unanswered(rig):
    with rig.daemon._lock:
        return {key[1]: dict(value) for key, value in rig.daemon.unanswered.items()}


@pytest.fixture
def codex(rig, tmp_path):
    session = FakeSession()
    row = CodexAgent(qualified=CODEX, name="planner", scope="proj-a",
                     cwd=str(tmp_path), thread_file=codex_threads.path(CODEX))
    adapter = CodexAdapter(row, find=fake_find(session), autoreconnect=False,
                           clock=rig.clock)
    adapter.fake = session
    adapter.start()
    yield adapter
    adapter.stop()


def codex_owes(rig, adapter, text="ship it"):
    msg = rig.post_as_operator([CODEX], text)
    assert wait_until(lambda: msg.id in adapter.reply_ledger.debts)
    assert wait_until(lambda: adapter.fake.open_turn is not None)
    injected(rig, CODEX, msg)
    return msg


def test_a_codex_debt_reads_back_through_the_claim_sockets_mail(rig, codex):
    msg = codex_owes(rig, codex)
    owed_rows = codex.claims.dispatch("mail", None)["owed"]
    assert [(row["message_id"], row["why"]) for row in owed_rows] == [(msg.id, "operator")]
    assert owed_rows[0]["delivered_at"] is not None


def test_an_owing_stop_with_no_work_is_held_by_turns_holder(rig, codex):
    msg = codex_owes(rig, codex)
    debt = codex.reply_ledger.debts[msg.id]
    answer = codex.fake.stop(stop_hook_active=False, task_types=(), crons=0)
    assert answer == owed.reminder_text([debt], rig.clock())
    assert codex.blocked and debt.pending


def test_a_codex_session_taught_tools_only_is_reminded_without_a_command(rig, codex):
    from moxi_comms import context

    codex.layer_form = context.TOOLS_ONLY
    msg = codex_owes(rig, codex)
    debt = codex.reply_ledger.debts[msg.id]
    answer = codex.fake.stop(stop_hook_active=False, task_types=(), crons=0)
    assert answer == owed.reminder_text([debt], rig.clock(), context.TOOLS_ONLY)
    assert "the reply tool" in answer and "moxi comms" not in answer


def test_the_next_stop_counts_the_reminder_and_the_turn_end_reports_unanswered(
        rig, codex, frames):
    msg = codex_owes(rig, codex)
    codex.fake.stop(stop_hook_active=False, task_types=(), crons=0)
    assert codex.fake.stop(stop_hook_active=True, task_types=(), crons=0) is None
    codex.fake.end_turn("answer")
    assert wait_until(lambda: msg.id in unanswered(rig))
    # The stop recorded it unanswered; the turn end settles later, on the adapter's own
    # thread, so wait for its frame and the cleared block before reading them.
    assert wait_until(lambda: not codex.blocked and any(
        f["handled_ids"] == [msg.id] for f in frame_kinds(frames, "turn")))
    assert unanswered(rig)[msg.id]["owing"] == CODEX
    assert codex.reply_ledger.debts == {} and not codex.blocked
    assert frame_kinds(frames, "turn")[-1]["handled_ids"] == [msg.id]


def test_background_work_lets_the_stop_pass_without_a_reminder(rig, codex):
    msg = codex_owes(rig, codex)
    assert codex.fake.stop(stop_hook_active=False,
                           task_types=("background-terminal",), crons=0) is None
    codex.fake.end_turn("answer")
    assert wait_until(lambda: msg.id in codex.reply_ledger.debts)
    assert not codex.blocked and unanswered(rig) == {}


def test_a_new_turn_voids_a_pending_reminder(rig, codex):
    msg = codex_owes(rig, codex)
    codex.fake.stop(stop_hook_active=False, task_types=(), crons=0)
    assert codex.blocked
    codex.fake.start_turn()
    assert wait_until(lambda: not codex.blocked)
    debt = codex.reply_ledger.debts[msg.id]
    assert not debt.pending and not debt.counted


def test_an_interrupted_turn_voids_the_reminder_and_marks_the_digest_unhandled(
        rig, codex, frames):
    msg = codex_owes(rig, codex)
    codex.fake.stop(stop_hook_active=False, task_types=(), crons=0)
    codex.fake.end_turn("aborted")
    assert wait_until(lambda: not codex.blocked)
    debt = codex.reply_ledger.debts[msg.id]
    assert not debt.pending and not debt.counted
    assert frame_kinds(frames, "turn")[-1]["unhandled_ids"] == [msg.id]
    assert unanswered(rig) == {}


# OpenCode: reply reminders through turns' stop handler (the hosted body the Codex
# cases above already drive; what is OpenCode's own is the window's `/new`).

@pytest.fixture
def opencode(rig, tmp_path):
    adapter, _session = hosted_adapter(
        rig, tmp_path, qualified=OPENCODE, autoreconnect=True,
        backoff=fast_backoff())
    adapter.start()
    yield adapter
    adapter.stop()


def opencode_owes(rig, adapter, text="ship it"):
    msg = rig.post_as_operator([OPENCODE], text)
    assert wait_until(lambda: msg.id in adapter.reply_ledger.debts)
    assert wait_until(lambda: adapter.fake.open_turn is not None)
    injected(rig, OPENCODE, msg)
    return msg


def test_an_opencode_debt_reads_back_through_the_claim_sockets_mail(rig, opencode):
    msg = opencode_owes(rig, opencode)
    owed_rows = opencode.claims.dispatch("mail", None)["owed"]
    assert [(row["message_id"], row["why"]) for row in owed_rows] == [(msg.id, "operator")]
    assert owed_rows[0]["delivered_at"] is not None


def test_an_owing_opencode_stop_is_held_by_turns_holder(rig, opencode):
    msg = opencode_owes(rig, opencode)
    debt = opencode.reply_ledger.debts[msg.id]
    answer = opencode.fake.stop(stop_hook_active=False, task_types=(), crons=0)
    assert answer == owed.reminder_text([debt], rig.clock())
    assert opencode.blocked and debt.pending


def test_a_window_clear_empties_the_debts_and_ends_the_reminder(rig, opencode, frames):
    opencode_owes(rig, opencode)
    sid = opencode.thread_id
    opencode.fake.stop(stop_hook_active=False, task_types=(), crons=0)
    assert wait_until(lambda: opencode.blocked)
    opencode.fake.clear()
    assert wait_until(lambda: [f for f in frame_kinds(frames, "ready")
                               if f.get("source") == "clear"])
    assert opencode.thread_id != sid
    assert opencode.reply_ledger.debts == {} and not opencode.blocked
    assert unanswered(rig) == {}
