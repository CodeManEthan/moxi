"""The key rule of `answer_screen`, on a fake pane with its own clock, and the mismatches
store.

The fake draws a dialog and, like the real ones, redraws a set delay after each key
(300 ms unless a test says otherwise), so a key decided on the frame before the redraw
fails these tests. Its clock moves only when the code under test sleeps.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from moxi_slots import answer, places
from moxi_slots.answer import Frame, drive, prune, save_mismatch
from moxi_slots.model import NOT_SETTLED
from moxi_slots.errors import UsageError
from moxi_slots.screens import (AGY_CARD, AGY_FILE_ACCESS, AGY_QUOTA, AGY_TRUST_DIR,
                                CLAUDE_ADD_DIR, CLAUDE_BYPASS_WARNING, CLAUDE_CHROME_DIALOG,
                                CLAUDE_DEV_CHANNELS, CLAUDE_EXIT_DIALOG, CLAUDE_THEME_PICKER,
                                CLAUDE_TRUST_DIR, CLAUDE_WELCOME)

pytestmark = pytest.mark.touches("packages/slots/src/moxi_slots/answer.py",
                                 "packages/slots/src/moxi_slots/screens*")

WIDTH = 60


class FakeDialog:
    """A dialog on a fake pane.

    `head` rows come first, then the choice rows (the marker on `marked`), then `foot`.
    `on_enter`: `die` (the pane dies), `leave` (the dialog is replaced by a prompt),
    `ignore`. `moves`: whether Up/Down move the marker (`wrong` moves it the other way).
    `torn`: seconds after each key during which a read shows a half-drawn frame.
    `dead_at`: the clock time the pane dies by itself. `rule`: the character of the
    full-width row the dialog is drawn below."""

    def __init__(self, head, choices, foot, *, marked=0, delay=0.3, on_enter="leave",
                 moves="yes", torn=0.0, dead_at=None, in_mode=False, rule="─"):
        self.head, self.choices, self.foot = list(head), list(choices), list(foot)
        self.rule = rule
        self.marked = marked
        self.delay, self.on_enter, self.moves, self.torn = delay, on_enter, moves, torn
        self.dead_at, self.in_mode = dead_at, in_mode
        self.t = 0.0
        self.pending: list[tuple[float, str]] = []
        self.keys: list[tuple[float, str, int]] = []   # (time, key, marked row at the key)
        self.reads = 0
        self.dead = False
        self.left = False
        self.last_key_at = None

    # The clock.
    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += max(seconds, 0.0)
        self._apply()

    def _apply(self) -> None:
        for due, key in sorted(self.pending):
            if due > self.t:
                continue
            self.pending.remove((due, key))
            if key == "Enter":
                if self.on_enter == "die":
                    self.dead = True
                elif self.on_enter == "leave":
                    self.left = True
            elif self.moves != "no":
                step = 1 if key == "Down" else -1
                if self.moves == "wrong":
                    step = -step
                self.marked = min(max(self.marked + step, 0), len(self.choices) - 1)
        if self.dead_at is not None and self.t >= self.dead_at:
            self.dead = True

    def text(self) -> str:
        if self.left:
            return "\n".join(["─" * WIDTH, "❯ ", "─" * WIDTH, "  ready", ""])
        if self.last_key_at is not None and self.t - self.last_key_at < self.torn:
            return "\n".join(["history", "", ""])
        rows = ["history", self.rule * WIDTH, *self.head]
        rows += [(" ❯ " if i == self.marked else "   ") + c for i, c in enumerate(self.choices)]
        return "\n".join([*rows, *self.foot, ""])

    # The pane.
    def read(self) -> Frame:
        self.reads += 1
        self._apply()
        return Frame(self.text(), WIDTH, self.dead, self.in_mode)

    def send(self, key: str) -> None:
        assert key in answer.KEYS
        self.keys.append((self.t, key, self.marked))
        self.last_key_at = self.t
        self.pending.append((self.t + self.delay, key))

    def ended(self, timeout: float) -> bool:
        end = self.t + timeout
        while self.t < end and not self.dead:
            self.sleep(0.1)
        return self.dead

    def sent(self) -> list[str]:
        return [k for _, k, _ in self.keys]


def trust(**kw) -> FakeDialog:
    return FakeDialog([" Accessing workspace:", "", " /work", ""],
                      ["No, exit", "Yes, I trust this folder"],
                      ["", " Enter to confirm · Esc to cancel"], **kw)


def trust_new(**kw) -> FakeDialog:
    """The folder trust screen in its 2.1.353 wording, its "Learn more" line wrapped to the
    fake pane's width."""
    return FakeDialog([" Trust this folder?", "", " /work/proj", "",
                       " Files here can run code without asking. Learn more:",
                       " https://code.claude.com/docs/en/permissions", ""],
                      ["No, exit", "Yes, I trust this folder"],
                      ["", " enter to confirm · esc to cancel"], **kw)


OWN_DIR = "/home/you/.cache/launch-1"
OWN = CLAUDE_ADD_DIR.for_dir(OWN_DIR)


def add_dir(shown: str = OWN_DIR, **kw) -> FakeDialog:
    """Claude Code's question about the added directory `shown`."""
    return FakeDialog([" Adding a new directory:", "", " " + shown, "",
                       " This session hasn't worked here before. Is this a directory",
                       " you created or one you trust?", "", " Learn more", ""],
                      ["No, start without it", "Yes, add it"],
                      ["", " enter to confirm · esc to exit"], **kw)


def dev(**kw) -> FakeDialog:
    return FakeDialog(["  WARNING: Loading development channels", ""],
                      ["1. I am using this for local development", "2. Exit"],
                      ["", "  Enter to confirm · Esc to cancel"], **kw)


def bypass(**kw) -> FakeDialog:
    return FakeDialog(["  WARNING: Claude Code running in Bypass Permissions mode", "",
                       "  By proceeding, you accept all responsibility.", ""],
                      ["No, exit", "Yes, I accept"],
                      ["", "  Enter to confirm · Esc to cancel"], **kw)


def exit_dialog(items=("shell · sleep 600",), **kw) -> FakeDialog:
    kw.setdefault("on_enter", "die")
    return FakeDialog(["  Background work is running", "",
                       "  The following will stop when you exit:", "",
                       *("  " + i for i in items), ""],
                      ["1. Exit and stop tasks", "2. Move to background and exit", "3. Stay"],
                      ["", "  Enter to confirm · Esc to cancel"], **kw)


def test_the_trust_screen_gets_one_down_then_enter_on_the_settled_read():
    pane = trust()
    done = drive(pane, CLAUDE_TRUST_DIR, 5)
    assert (done.outcome, done.why) == ("gone", "")
    assert pane.sent() == ["Down", "Enter"]
    (down_at, _, _), (enter_at, _, marked_at_enter) = pane.keys
    # Enter went after the redraw, on the option, with the new row held 0.3 s.
    assert marked_at_enter == 1
    assert enter_at >= down_at + pane.delay + answer.SETTLE_GAP


def test_the_new_trust_screen_gets_one_down_then_enter():
    pane = trust_new()
    done = drive(pane, CLAUDE_TRUST_DIR, 5)
    assert (done.outcome, done.why) == ("gone", "")
    assert pane.sent() == ["Down", "Enter"]
    (down_at, _, _), (enter_at, _, marked_at_enter) = pane.keys
    assert marked_at_enter == 1
    assert enter_at >= down_at + pane.delay + answer.SETTLE_GAP


def test_the_new_trust_screen_with_the_marker_on_the_option_is_enter_alone():
    pane = trust_new(marked=1)
    done = drive(pane, CLAUDE_TRUST_DIR, 5)
    assert (done.outcome, done.why) == ("gone", "")
    assert pane.sent() == ["Enter"] and pane.keys[0][2] == 1


def test_the_trust_screen_with_the_marker_on_the_option_is_enter_alone():
    pane = trust(marked=1)
    done = drive(pane, CLAUDE_TRUST_DIR, 5)
    assert (done.outcome, done.why) == ("gone", "")
    assert pane.sent() == ["Enter"]


def test_the_own_directory_gets_one_down_then_enter():
    pane = add_dir()
    done = drive(pane, OWN, 5)
    assert (done.outcome, done.why) == ("gone", "")
    assert pane.sent() == ["Down", "Enter"]
    (down_at, _, _), (enter_at, _, marked_at_enter) = pane.keys
    assert marked_at_enter == 1
    assert enter_at >= down_at + pane.delay + answer.SETTLE_GAP


def test_the_own_directory_with_the_marker_on_the_option_is_enter_alone():
    pane = add_dir(marked=1)
    done = drive(pane, OWN, 5)
    assert (done.outcome, done.why) == ("gone", "")
    assert pane.sent() == ["Enter"] and pane.keys[0][2] == 1


@pytest.mark.parametrize("wait", [0, 2])
@pytest.mark.parametrize("marked", [0, 1])
@pytest.mark.parametrize("screen", [OWN, CLAUDE_ADD_DIR], ids=["bound", "unbound"])
def test_another_directory_gets_no_key(screen, marked, wait):
    pane = add_dir("/work/other", marked=marked)
    done = drive(pane, screen, wait)
    assert done.outcome == "mismatch" and "it names '/work/other'" in done.why
    assert pane.sent() == []


class Swapped(FakeDialog):
    """The own directory's question until `at`, then another directory's."""

    at = 0.0

    def text(self) -> str:
        shown = super().text()
        return shown if self.t < self.at else shown.replace(OWN_DIR, "/work/other")


def swapped(at: float) -> Swapped:
    pane = add_dir()
    pane.__class__ = Swapped
    pane.at = at
    return pane


def test_a_name_that_changes_before_the_first_key_gets_no_key():
    pane = swapped(0.4)  # the first read, at 0 s, names the own directory
    done = drive(pane, OWN, 2)
    assert done.outcome == "mismatch" and pane.sent() == []


def test_a_name_that_changes_after_down_gets_no_enter():
    pane = swapped(0.9)
    done = drive(pane, OWN, 5)
    assert done.outcome == "mismatch" and "it names '/work/other'" in done.why
    assert pane.sent() == ["Down"] and pane.keys[0][0] < 0.9


def test_the_next_directorys_question_means_the_own_one_is_gone():
    """Claude Code asks about the next directory right after the answer."""
    class Next(FakeDialog):
        def text(self) -> str:
            if not self.left:
                return super().text()
            return add_dir("/work/other").text()

    pane = add_dir()
    pane.__class__ = Next
    done = drive(pane, OWN, 5)
    assert (done.outcome, done.why) == ("gone", "")
    assert pane.sent() == ["Down", "Enter"]


def test_the_add_dir_screen_is_refused_unbound_before_any_read(monkeypatch):
    def no_read(slot):
        raise AssertionError("the pane was looked up")

    monkeypatch.setattr(answer, "_run_pane", no_read)
    with pytest.raises(UsageError, match="names a directory: bind it"):
        answer.answer_screen(1, CLAUDE_ADD_DIR, wait_s=5)


def test_the_bypass_warning_gets_one_down_then_enter():
    pane = bypass()
    done = drive(pane, CLAUDE_BYPASS_WARNING, 5)
    assert (done.outcome, done.why) == ("gone", "")
    assert pane.sent() == ["Down", "Enter"]
    assert pane.keys[-1][2] == 1


def test_a_slow_redraw_is_waited_for_not_answered_early():
    pane = trust(delay=1.2)
    done = drive(pane, CLAUDE_TRUST_DIR, 5)
    assert done.outcome == "gone" and pane.sent() == ["Down", "Enter"]


def test_the_first_key_waits_for_two_full_reads_half_a_second_apart():
    pane = dev()
    done = drive(pane, CLAUDE_DEV_CHANNELS, 5)
    assert done.outcome == "gone" and pane.sent() == ["Enter"]
    assert pane.keys[0][0] >= answer.STABLE


def test_dev_channels_marker_on_the_option_is_enter_alone():
    pane = dev()
    assert drive(pane, CLAUDE_DEV_CHANNELS, 5).outcome == "gone"
    assert pane.sent() == ["Enter"]


def test_exit_dialog_with_wait_zero_is_one_read_then_enter():
    pane = exit_dialog()
    done = drive(pane, CLAUDE_EXIT_DIALOG, 0)
    assert done.outcome == "ended"
    assert pane.sent() == ["Enter"]
    assert pane.keys[0][0] == 0.0 and pane.reads == 1


def test_exit_dialog_marker_off_the_option_sends_nothing():
    pane = exit_dialog(marked=2)
    done = drive(pane, CLAUDE_EXIT_DIALOG, 0)
    assert done.outcome == "mismatch" and "Enter alone" in done.why
    assert pane.sent() == []


def test_exit_dialog_with_a_subagent_row_sends_nothing():
    pane = exit_dialog(items=("subagent · Run sleep 90",))
    done = drive(pane, CLAUDE_EXIT_DIALOG, 0)
    assert done.outcome == "mismatch" and "subagent" in done.why
    assert pane.sent() == []


def test_exit_dialog_with_a_scheduled_task_row_is_one_read_then_enter():
    pane = exit_dialog(items=("scheduled task · 3,13,23,33,43,53 * * * * · Run the sweep",))
    done = drive(pane, CLAUDE_EXIT_DIALOG, 0)
    assert (done.outcome, done.why) == ("ended", "")
    assert pane.sent() == ["Enter"]
    assert pane.keys[0][2] == 0


def test_exit_dialog_with_a_scheduled_task_and_a_subagent_row_sends_nothing():
    pane = exit_dialog(items=("scheduled task · 3,13,23,33,43,53 * * * * · Run the sweep",
                              "subagent · Run sleep 90"))
    done = drive(pane, CLAUDE_EXIT_DIALOG, 0)
    assert done.outcome == "mismatch" and "subagent" in done.why
    assert pane.sent() == []


def test_exit_dialog_below_a_top_rule_is_one_read_then_enter():
    pane = exit_dialog(items=("scheduled task · 7 3 1 1 * · noop",), rule="▔")
    done = drive(pane, CLAUDE_EXIT_DIALOG, 0)
    assert (done.outcome, done.why) == ("ended", "")
    assert pane.sent() == ["Enter"]
    assert pane.keys[0][2] == 0


def test_exit_dialog_below_a_top_rule_with_a_subagent_row_sends_nothing():
    pane = exit_dialog(items=("scheduled task · 7 3 1 1 * · noop", "subagent · Run sleep 90"),
                       rule="▔")
    done = drive(pane, CLAUDE_EXIT_DIALOG, 0)
    assert done.outcome == "mismatch" and "subagent" in done.why
    assert pane.sent() == []


class CapturedExit(FakeDialog):
    """The pane holds a whole captured exit dialog until Enter ends it."""

    def __init__(self, name: str, width: int):
        super().__init__((), (), (), on_enter="die")
        path = Path(__file__).parent / "fixtures" / "screens" / name
        self.capture, self.width = path.read_text(encoding="utf-8"), width

    def read(self) -> Frame:
        self.reads += 1
        self._apply()
        return Frame(self.capture, self.width, self.dead, self.in_mode)


def test_the_2_1_340_exit_capture_is_answered_with_enter_on_exit_and_stop_tasks():
    pane = CapturedExit("claude-2.1.340-exit-scheduled-task-200x50.plain.txt", 200)
    done = drive(pane, CLAUDE_EXIT_DIALOG, 0)
    assert (done.outcome, done.why) == ("ended", "")
    assert pane.sent() == ["Enter"]
    assert done.match.rows[done.match.marked].strip() == "❯ 1. Exit and stop tasks"


def test_exit_dialog_that_ignores_enter_is_not_ended():
    pane = exit_dialog(on_enter="ignore")
    done = drive(pane, CLAUDE_EXIT_DIALOG, 0)
    assert done.outcome == "not-ended" and pane.sent() == ["Enter"]


def test_a_key_that_never_takes_effect_is_not_settled_and_no_enter_follows():
    pane = trust(moves="no")
    done = drive(pane, CLAUDE_TRUST_DIR, 5)
    assert done.outcome == "mismatch"
    assert done.why.startswith(NOT_SETTLED) and "stayed on row" in done.why
    assert pane.sent() == ["Down"]


def test_a_torn_frame_inside_the_settle_window_keeps_polling():
    pane = trust(torn=0.25)
    done = drive(pane, CLAUDE_TRUST_DIR, 5)
    assert done.outcome == "gone" and pane.sent() == ["Down", "Enter"]


def test_a_frame_torn_to_the_bound_is_not_settled():
    pane = trust(torn=10.0)
    done = drive(pane, CLAUDE_TRUST_DIR, 5)
    assert done.outcome == "mismatch" and done.why.startswith(NOT_SETTLED)
    assert "no longer fully matches" in done.why
    assert pane.sent() == ["Down"]


def test_a_marker_that_moves_away_ends_the_call():
    pane = trust(moves="wrong", marked=0)
    pane.choices.insert(0, "Maybe later")
    pane.marked = 1
    done = drive(pane, CLAUDE_TRUST_DIR, 5)
    assert done.outcome == "mismatch" and "moved away" in done.why
    assert pane.sent() == ["Down"]


def test_a_dead_pane_is_never_a_settled_read():
    pane = trust(dead_at=0.0)
    done = drive(pane, CLAUDE_TRUST_DIR, 5)
    assert done.outcome == "ended-without-screen" and pane.sent() == []
    pane = exit_dialog(dead_at=0.0)
    assert drive(pane, CLAUDE_EXIT_DIALOG, 0).outcome == "ended-without-screen"
    assert pane.sent() == []


def test_a_pane_that_dies_after_a_move_gets_no_further_key():
    pane = trust(dead_at=0.7)
    done = drive(pane, CLAUDE_TRUST_DIR, 5)
    assert done.outcome == "ended-without-screen" and pane.sent() == ["Down"]


def test_wait_bounds_the_whole_call():
    pane = trust(delay=1.5)
    done = drive(pane, CLAUDE_TRUST_DIR, 1.0)
    assert done.outcome == "mismatch" and done.why.startswith(NOT_SETTLED)
    assert "Enter" not in pane.sent()
    assert pane.now() <= 1.0 + 1e-9


def test_no_key_is_sent_without_time_to_settle_it():
    pane = trust()
    done = drive(pane, CLAUDE_TRUST_DIR, 0)
    assert done.outcome == "mismatch" and done.why.startswith(NOT_SETTLED)
    assert pane.sent() == []


def test_a_screen_that_never_settles_in_wait_is_a_mismatch():
    pane = trust(in_mode=True)
    done = drive(pane, CLAUDE_TRUST_DIR, 2)
    assert done.outcome == "mismatch" and "copy mode" in done.why
    assert pane.sent() == [] and pane.now() <= 2.0


def test_a_screen_that_stays_after_enter_is_a_mismatch():
    pane = dev(on_enter="ignore")
    done = drive(pane, CLAUDE_DEV_CHANNELS, 5)
    assert done.outcome == "mismatch" and "still there" in done.why
    assert pane.sent() == ["Enter"]


def test_a_gone_screen_whose_pane_dies_after_enter_is_a_mismatch():
    pane = dev(on_enter="die")
    done = drive(pane, CLAUDE_DEV_CHANNELS, 5)
    assert done.outcome == "mismatch" and "ended after Enter" in done.why


def test_one_call_presses_enter_at_most_once():
    for make, screen, wait in ((trust, CLAUDE_TRUST_DIR, 5), (trust_new, CLAUDE_TRUST_DIR, 5),
                               (add_dir, OWN, 5),
                               (dev, CLAUDE_DEV_CHANNELS, 5),
                               (exit_dialog, CLAUDE_EXIT_DIALOG, 0)):
        pane = make(on_enter="ignore")
        drive(pane, screen, wait)
        assert pane.sent().count("Enter") == 1


def test_a_gone_pane_is_no_pane():
    class Gone:
        def read(self):
            return None

        now = staticmethod(lambda: 0.0)
        sleep = staticmethod(lambda s: None)

    assert drive(Gone(), CLAUDE_TRUST_DIR, 5).outcome == "no-pane"


@pytest.mark.parametrize("screen", [AGY_CARD, AGY_FILE_ACCESS, AGY_QUOTA, AGY_TRUST_DIR, CLAUDE_THEME_PICKER, CLAUDE_WELCOME,
                                    CLAUDE_CHROME_DIALOG], ids=lambda s: s.name)
def test_a_read_only_screen_is_refused_before_any_read(screen, monkeypatch):
    def no_read(slot):
        raise AssertionError("the pane was looked up")

    monkeypatch.setattr(answer, "_run_pane", no_read)
    with pytest.raises(UsageError, match=f"the {screen.name} screen is read, never "
                                         "answered"):
        answer.answer_screen(1, screen, wait_s=5)


# -- the mismatches store ---------------------------------------------------------------

def test_a_mismatch_saves_the_region_plain_and_with_colour():
    text = "history\n" + "─" * 20 + "\n ❯ No, exit\n   Yes\n\n\n"
    ansi = "\x1b[1mhistory\x1b[0m\n\x1b[33m" + "─" * 20 + "\x1b[0m\n \x1b[1m❯\x1b[0m No, exit\n" \
           "   Yes\n\n"
    path = save_mismatch(CLAUDE_TRUST_DIR, "no row is the option", Frame(text, 20), ansi)
    assert path.parent == places.mismatches_dir()
    if sys.platform != "win32":
        assert oct(path.stat().st_mode & 0o777) == "0o600"
        assert oct(path.parent.stat().st_mode & 0o777) == "0o700"
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["screen"] == "CLAUDE_TRUST_DIR" and record["width"] == 20
    assert record["plain"] == [" ❯ No, exit", "   Yes"]
    assert record["ansi"] == [" \x1b[1m❯\x1b[0m No, exit", "   Yes"]
    assert "history" not in json.dumps(record)


def test_a_mismatch_below_a_top_rule_saves_the_rows_below_it():
    text = "history\n" + "─" * 20 + "\nolder\n" + "▔" * 20 + "\n ❯ No, exit\n   Yes\n\n"
    path = save_mismatch(CLAUDE_TRUST_DIR, "no row is the option", Frame(text, 20), text)
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["plain"] == record["ansi"] == [" ❯ No, exit", "   Yes"]


def test_the_store_keeps_the_last_twenty():
    frame = Frame("─" * 10 + "\nx\n", 10)
    paths = [save_mismatch(CLAUDE_DEV_CHANNELS, f"n{i}", frame, "") for i in range(25)]
    kept = sorted(os.listdir(places.mismatches_dir()))
    assert len(kept) == answer.KEEP == 20
    assert kept == sorted(p.name for p in paths[-20:])


def test_prune_of_no_store_is_nothing():
    assert prune() == []
