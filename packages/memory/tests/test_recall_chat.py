"""The chat recall: the conversation's pieces from its launches' reports (collected once,
stale by calls, dropped, cut by handed lines), its start as the launcher's chat-recall
child, its caps (counting a launch until the launcher says its child's session ended) and
bounded lock waits, its start checks, and the earlier recalls' log it still reads."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from memory_fake_launcher import FakeLauncher, install, needs_interface
from moxi import files

from moxi_memory import recall_chat, recalls
from moxi_memory import settings as memory_settings

CONV = "kiosk-approver-1530"
KEY = recall_chat.KEY_PREFIX + CONV
DROP_S = 900.0


@pytest.fixture(autouse=True)
def nothing_held():
    """Pieces held by an open call live in the process: each test starts with none."""
    recall_chat._held.clear()
    yield
    recall_chat._held.clear()


@pytest.fixture
def launcher(monkeypatch):
    fake = FakeLauncher()
    install(monkeypatch, fake)
    return fake


def chat_settings(**over):
    read = memory_settings.read()
    out = {name: read[name] for name, spec in memory_settings.schema().keys.items()
           if spec.retired is None}
    out.update(over)
    return out


def start(launcher, conv=CONV, words="the kiosk approver", call=1, **kw):
    return recall_chat.start(conv, words, kw.pop("context", "kiosk talk"), call=call,
                             settings=kw.pop("settings", chat_settings()),
                             launcher=launcher, **kw)


def collect(launcher=None, *, has_words=False, **kw):
    return recall_chat.collect(CONV, has_words=has_words, drop_after_s=kw.pop("drop", DROP_S),
                               launcher=launcher, **kw)


def ids(got):
    return [p.id for p in got.pieces]


def a_report(launcher, text, *, call=1, words="the kiosk approver"):
    """A chat recall launched for `words` at `call`, its report passed with `text`."""
    record, skip = start(launcher, words=words, call=call)
    assert skip is None
    launcher.report(record["recall"], "passed", text)
    return record["recall"]


def test_the_key_is_the_label_and_a_bad_label_is_refused():
    assert recall_chat.key(CONV) == KEY
    assert recall_chat.conversation_of(KEY) == CONV
    assert recall_chat.conversation_of("0190b000-0000-7000-8000-000000000001") is None
    for bad in ("short", "Kiosk-approver", "-kiosk-approver", "k" * 41, "kiosk approver"):
        with pytest.raises(ValueError):
            recall_chat.key(bad)


# -- the start ----------------------------------------------------------------------------

@needs_interface
def test_a_start_launches_the_chat_recall_child_with_the_words_then_the_context(launcher):
    record, skip = start(launcher, call=3)
    assert skip is None and record == {"recall": "launch-1", "invocation": "inv-launch-1"}
    [launched] = launcher.launched
    assert launched.name == recall_chat.PRESET == "chat-recall"
    assert launched.parent is None
    assert launched.text == ("the kiosk approver\n\n" + recall_chat.CONTEXT_LINE
                             + "\nkiosk talk")
    assert launched.cwd == str(recall_chat.chat_dir())
    state = recall_chat.read_state(CONV)
    assert state["launches"]["launch-1"]["call"] == 3
    assert state["launches"]["launch-1"]["head"] == "the kiosk approver"
    assert state["launches"]["launch-1"]["session"] == "session-1"
    assert "launch-1" in state["started"]
    assert recall_chat.running(KEY) == 1 and recall_chat.running_chats() == 1
    assert recall_chat.started_since(time.time() - 60) == 1


def test_with_no_context_the_text_is_the_words():
    assert recall_chat.chat_text(" the approver ", "  ") == "the approver"


@needs_interface
def test_running_max_two_a_third_start_is_busy(launcher):
    for _ in range(2):
        assert start(launcher)[1] is None
    record, skip = start(launcher)
    assert record is None and skip.reason == recall_chat.BUSY
    assert len(launcher.launched) == 2


@needs_interface
def test_at_the_cap_over_every_conversation_a_start_is_busy(launcher):
    for i in range(recall_chat.CHATS_RUNNING_MAX):
        assert start(launcher, conv=f"other-label-{i}")[1] is None
    record, skip = start(launcher)
    assert record is None and skip.reason == recall_chat.BUSY


def fill_other_conversation(launcher):
    """`CHATS_RUNNING_MAX` launches of other conversations, none of them collected."""
    for i in range(recall_chat.CHATS_RUNNING_MAX):
        assert start(launcher, conv=f"other-label-{i}")[1] is None


@needs_interface
def test_a_launch_whose_child_the_launcher_says_ended_frees_the_cap(launcher):
    fill_other_conversation(launcher)
    asked = []

    def alive(session_id):
        asked.append(session_id)
        return session_id != "session-2"

    launcher.alive = alive
    record, skip = start(launcher)
    assert skip is None and record["recall"] == "launch-5"
    assert "session-2" in asked and all(a.startswith("session-") for a in asked)
    assert recall_chat.running_chats(alive=alive) == recall_chat.CHATS_RUNNING_MAX
    assert recall_chat.running("chat-other-label-1", alive=alive) == 0


@needs_interface
class Busy(Exception):
    """A stand-in for the launcher's `Busy`: its launch log held past the ask's wait."""


@pytest.mark.parametrize("answer", ["none", "raises", "busy", "no-alive"])
def test_a_launch_counts_when_the_launcher_cannot_say_its_child_ended(launcher, answer):
    fill_other_conversation(launcher)
    if answer == "none":
        launcher.alive = lambda session_id: None
    elif answer in ("raises", "busy"):
        def alive(session_id, *, timeout_s=5.0):
            if answer == "busy":
                raise Busy("the launch log is busy")
            raise RuntimeError("the launch log can't be read")

        launcher.alive = alive
    assert (answer == "no-alive") == (recall_chat.alive_of(launcher) is None)
    record, skip = start(launcher)
    assert record is None and skip.reason == recall_chat.BUSY


@needs_interface
def test_a_launch_with_no_session_id_counts_whatever_the_launcher_says(launcher):
    fill_other_conversation(launcher)
    for name in recall_chat.read_state("other-label-0")["launches"]:
        state = recall_chat.read_state("other-label-0")
        del state["launches"][name]["session"]
        with recalls.session_lock("chat-other-label-0"):
            recall_chat.write_state("other-label-0", state)
    launcher.alive = lambda session_id: False if session_id == "session-1" else True
    assert recall_chat.running("chat-other-label-0", alive=launcher.alive) == 1
    record, skip = start(launcher)
    assert record is None and skip.reason == recall_chat.BUSY


@needs_interface
def test_two_calls_on_two_labels_released_together_start_exactly_one(launcher):
    for i in range(recall_chat.CHATS_RUNNING_MAX - 1):
        start(launcher, conv=f"other-label-{i}")
    gate = threading.Barrier(2)
    out = []

    def go(conv):
        gate.wait()
        out.append(start(launcher, conv=conv))

    threads = [threading.Thread(target=go, args=(c,)) for c in ("first-label", "second-label")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(skip is None for _, skip in out) == [False, True]
    assert [skip.reason for _, skip in out if skip] == [recall_chat.BUSY]


@needs_interface
def test_a_launch_the_launcher_refuses_or_ends_at_once_is_refused_with_its_words(launcher):
    launcher.refuse = "child.chat-recall: tool_limit_list can't be had on codex"
    record, skip = start(launcher)
    assert record is None and skip.reason == recall_chat.REFUSED
    assert "can't be had on codex" in skip.detail
    launcher.refuse, launcher.end, launcher.reason = None, "launch-failed", "no claude"
    record, skip = start(launcher)
    assert record is None and skip.reason == recall_chat.REFUSED
    assert "launch-failed: no claude" in skip.detail
    assert recall_chat.running(KEY) == 0


def hold_in_another_process(path):
    code = ("import sys, time; from moxi import files; "
            "ctx = files.lock(sys.argv[1]); ctx.__enter__(); print('held', flush=True); "
            "time.sleep(30)")
    holder = subprocess.Popen([sys.executable, "-c", code, str(path)],
                              stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline().strip() == "held"
    return holder


@needs_interface
def test_with_the_start_lock_held_elsewhere_a_start_is_busy_within_its_budget(launcher):
    recall_chat.chat_dir().mkdir(parents=True, exist_ok=True)
    holder = hold_in_another_process(recall_chat.chat_dir() / recall_chat.START_LOCK)
    try:
        began = time.monotonic()
        record, skip = start(launcher, deadline=time.monotonic() + 0.5)
        assert time.monotonic() - began < 2
        assert record is None and skip.reason == recall_chat.BUSY
    finally:
        holder.kill()
        holder.wait()
    assert launcher.launched == []


def test_the_start_lock_waits_again_when_a_timed_acquire_returns_early(monkeypatch):
    """The lock asks again for the time left when its first timed acquire gives up with half the
    budget left. The clock is the test's own, so no sleep's precision decides it."""
    now_s = [100.0]
    timeouts = []

    class EarlyGate:
        def acquire(self, *, timeout):
            timeouts.append(timeout)
            now_s[0] += timeout / 2 if len(timeouts) == 1 else timeout
            return False

    monkeypatch.setattr(recall_chat, "time", SimpleNamespace(monotonic=lambda: now_s[0]))
    monkeypatch.setattr(recall_chat, "_start_gate", EarlyGate())
    with pytest.raises(files.LockTimeout), recall_chat.start_lock(100.2):
        pass
    assert timeouts == pytest.approx([0.2, 0.1])
    assert now_s[0] == pytest.approx(100.2)


# -- collecting ---------------------------------------------------------------------------

@needs_interface
def test_a_report_still_pending_stays_and_one_that_ended_without_text_is_forgotten(launcher):
    for _ in range(2):
        start(launcher)
    assert ids(collect(launcher)) == [] and recall_chat.running(KEY) == 2
    launcher.report("launch-1", "nothing-found")
    launcher.report("launch-2", "child-gone")
    assert ids(collect(launcher)) == []
    state = recall_chat.read_state(CONV)
    assert state["launches"] == {} and state["reports"] == {}
    assert recall_chat.started_since(0) == 2


@needs_interface
def test_with_no_launcher_running_launches_stay_and_a_refused_read_forgets_one(launcher):
    start(launcher)
    launcher.report("launch-1", "passed", "the approver is Dana")
    assert ids(collect(None)) == [] and recall_chat.running(KEY) == 1
    assert ids(collect(launcher)) == ["launch-1"]
    state = recall_chat.read_state(CONV)
    state["launches"]["launch-gone"] = {"at": time.time(), "call": 1, "head": "x"}
    with recalls.session_lock(KEY):
        recall_chat.write_state(CONV, state)
    collect(launcher)
    assert "launch-gone" not in recall_chat.read_state(CONV)["launches"]


@needs_interface
def test_a_piece_is_returned_once_when_written_and_again_when_not(launcher):
    a_report(launcher, "Recalled: the approver is the kiosk lead")
    first = collect(launcher)
    assert ids(first) == ["launch-1"]
    assert first.pieces[0].for_words == "the kiosk approver"
    recall_chat.settle(CONV, first.pieces, written=False)
    again = collect(launcher)
    assert ids(again) == ["launch-1"]
    recall_chat.settle(CONV, again.pieces, written=True)
    assert ids(collect(launcher)) == []
    assert recall_chat.read_state(CONV)["reports"] == {}


@needs_interface
def test_two_calls_at_once_never_return_the_same_piece(launcher):
    a_report(launcher, "point one")
    first, second = collect(launcher), collect(launcher)
    assert ids(first) == ["launch-1"] and ids(second) == []
    recall_chat.settle(CONV, first.pieces, written=False)
    assert ids(collect(launcher)) == ["launch-1"]


def stale_of(got):
    return {p.id: p.stale for p in got.pieces}


@needs_interface
def test_stale_by_calls_with_a_call_that_starts_no_recall(launcher):
    call1 = collect(launcher, has_words=True)              # call 1 starts recall A
    assert call1.call == 1
    a_report(launcher, "A's point", call=1)
    call2 = collect(launcher)                              # no words
    assert stale_of(call2) == {"launch-1": False}
    recall_chat.settle(CONV, call2.pieces, written=False)
    call3 = collect(launcher, has_words=True)              # no-keyword or busy: no recall
    assert call3.call == 2 and stale_of(call3) == {"launch-1": False}   # its own words don't
    recall_chat.settle(CONV, call3.pieces, written=False)
    assert stale_of(collect(launcher)) == {"launch-1": True}       # call 4


@needs_interface
def test_stale_by_calls_with_a_later_recall(launcher):
    collect(launcher, has_words=True)
    a_report(launcher, "A's point", call=1)
    call2 = collect(launcher, has_words=True)              # call 2 starts recall B
    recall_chat.release(CONV, ids(call2))
    a_report(launcher, "B's point", call=2)
    assert stale_of(collect(launcher)) == {"launch-1": True, "launch-2": False}


@needs_interface
def test_past_drop_after_s_a_piece_is_dropped_and_never_returned(launcher):
    a_report(launcher, "an old point")
    collect(launcher, has_words=False, drop=DROP_S, now=time.time() - 120)
    recall_chat.release(CONV, ["launch-1"])
    assert ids(collect(launcher, drop=60)) == []
    assert "launch-1" in recall_chat.read_state(CONV)["dropped"]
    assert ids(collect(launcher, drop=DROP_S)) == []


@needs_interface
def test_nothing_is_never_a_piece(launcher):
    a_report(launcher, "NOTHING")
    a_report(launcher, "a point")
    got = collect(launcher)
    assert ids(got) == ["launch-2"] and got.pieces[0].text == "a point"
    assert "launch-1" in recall_chat.read_state(CONV)["pieces"]


@needs_interface
def test_a_handed_line_is_cut_from_a_later_piece(launcher):
    a_report(launcher, "the approver is Dana\nthe kiosk runs on 4.2")
    got = collect(launcher)
    recall_chat.settle(CONV, got.pieces, written=True)
    a_report(launcher, "the approver is Dana\nthe rollout is Friday", call=2)
    later = collect(launcher)
    assert [p.text for p in later.pieces] == ["the rollout is Friday"]
    recall_chat.settle(CONV, later.pieces, written=True)
    a_report(launcher, "the kiosk runs on 4.2", call=3)     # nothing new: counted as handed
    assert ids(collect(launcher)) == []
    assert "launch-3" in recall_chat.read_state(CONV)["pieces"]


def test_at_most_twenty_pieces_go_in_one_answer():
    now = time.time()
    state = recall_chat.read_state(CONV)
    state["reports"] = {f"launch-{i}": {"at": now - 100 + i, "call": 1, "head": "x",
                                        "text": f"point {i}"} for i in range(25)}
    with recalls.session_lock(KEY):
        recall_chat.write_state(CONV, state)
    got = collect()
    assert len(got.pieces) == 20 and got.waiting == 5 and "5 more" in got.notes[0]
    assert ids(got)[0] == "launch-0"


def test_with_the_conversations_lock_held_elsewhere_a_call_answers_within_its_budget():
    holder = hold_in_another_process(recalls.recall_dir() / recalls.LOCKS
                                     / f"{KEY}.lock")
    try:
        began = time.monotonic()
        got = collect(has_words=True, deadline=time.monotonic() + 0.5)
        assert time.monotonic() - began < 2
        assert got.pieces == [] and not got.held and got.call is None and got.notes
    finally:
        holder.kill()
        holder.wait()


# -- the checks ---------------------------------------------------------------------------

@needs_interface
def test_each_check_gives_its_reason_in_order(monkeypatch):
    off = chat_settings(**{"recall.chat.enabled": False})
    on = chat_settings(**{"recall.chat.enabled": True})
    assert recall_chat.why_not(off).reason == recall_chat.OFF
    install(monkeypatch, None)
    skip = recall_chat.why_not(on)
    assert skip.reason == recall_chat.NO_LAUNCHER and "not installed" in skip.detail
    fake = FakeLauncher()
    install(monkeypatch, fake)
    skip, ctx = recall_chat.checked(on)
    assert skip is None and ctx.launcher is fake


def test_a_new_check_joins_the_list_as_one_entry():
    def closed(ctx):
        return recall_chat.Skip("closed")

    checks = (*recall_chat.START_CHECKS[:1], closed)
    on = chat_settings(**{"recall.chat.enabled": True})
    assert recall_chat.why_not(on, checks=checks).reason == "closed"


# -- the log: lines an earlier chat recall wrote ------------------------------------------

def test_headless_sessions_names_every_earlier_chat_recalls_agent():
    path = recalls.log_path(KEY)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [{"recall": "c1", "state": "open", "harness": "claude", "headless_session": "s-1"},
             {"recall": "c2", "state": "open", "harness": "claude"}]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    assert recalls.headless_sessions() == frozenset({("claude", "s-1")})
