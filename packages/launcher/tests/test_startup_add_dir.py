"""Claude Code's question about a directory passed with `--add-dir`, in a slot launch: "Yes,
add it" goes only to a screen that names exactly this launch's own scratch folder.

The first part launches through the launcher's stand-in for slots; the second runs the
startup watch over slots' own reader and keys, on a fake pane that draws the screen.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as exits

import launcher_fake_slots as fake
from moxi_launcher import api, scratch, startup, targets
from moxi_launcher.api import LaunchRequest
from test_launch_guards import (BRIEF, SID, direct, events, harness, no_key_sent, request, rig,
                                row, settings_file, turns, work)
from test_slot import Clock, conn, real_slots


pytestmark = pytest.mark.touches("packages/launcher/src/moxi_launcher/startup*",
                                 "packages/launcher/src/moxi_launcher/targets*")
__all__ = ["conn", "harness", "real_slots", "rig", "turns", "work"]  # fixtures

NAME = startup.ADD_DIR_SCREEN
OTHER_DIR = "/work/other"
ASKS_OWN = {"screen": NAME, "dirs": ["own"], "rows": [" Adding a new directory:"]}
GONE = [{"outcome": "gone", "keys": ["Down", "Enter"]}]


def asks(*dirs: str) -> dict:
    return {"screen": NAME, "dirs": list(dirs), "rows": [" Adding a new directory:", *dirs]}


# -- through a launch -------------------------------------------------------------------------


@pytest.mark.slot_target
def test_the_launchs_own_folder_is_added_and_the_first_turn_goes(work, harness, rig, turns):
    settings_file()  # every startup setting off
    rig.plan(frames=[ASKS_OWN, {"screen": None}], answers=GONE)
    got = api.launch(request(work, brief=BRIEF))
    assert (got.state, got.exit_code) == ("first-sent", exits.OK)
    own_dir = str(scratch.place_of("r1"))
    [answer] = rig.calls("answer_screen")
    assert answer["screen"] == NAME and answer["own_dirs"] == list(startup.own_dirs(own_dir))
    assert answer["own_dirs"][0] == own_dir and Path(own_dir).is_dir()
    # It is the folder the session was told to add, after every other.
    argv = rig.calls("start")[0]["argv"]
    assert [word for word in argv if own_dir in word]
    [seen] = events(kind=startup.EVENT)
    assert (seen.detail["screen"], seen.detail["outcome"], seen.detail["keys"],
            seen.detail["scratch_dir"]) == (NAME, "gone", ["Down", "Enter"], own_dir)
    assert len(turns.calls("deliver")) == 1


@pytest.mark.slot_target
@pytest.mark.parametrize("dirs", [[OTHER_DIR], ["own", OTHER_DIR], [OTHER_DIR, "own"], []],
                         ids=["other", "own-and-other", "other-and-own", "unread"])
def test_any_other_folder_fails_the_launch_at_once(work, harness, rig, turns, dirs):
    settings_file(trust_dialog=True, dev_channels_dialog=True, bypass_warning=True)
    rig.plan(frames=[asks(*dirs)], answers=GONE)
    got = api.launch(request(work, brief=BRIEF))
    assert (got.state, got.reason, got.exit_code) == (
        "failed", startup.SCREEN_NOT_ANSWERED, exits.ERROR)
    assert f"the {NAME} screen showed and it names " in got.line
    assert "this launch's own scratch folder" in got.line and "slot 1" in got.line
    assert "attach to the slot and answer it" in got.line and "trust it there" in got.line
    assert OTHER_DIR not in dirs or OTHER_DIR in got.line
    assert len(rig.calls("read_screen")) == 1 and no_key_sent(rig)
    assert turns.calls("deliver") == []
    [seen] = events(kind=startup.EVENT)
    assert (seen.detail["screen"], seen.detail["outcome"], seen.detail["setting"]) == (
        NAME, startup.NOT_ANSWERED, None)
    assert row().reason == startup.SCREEN_NOT_ANSWERED


@pytest.mark.slot_target
def test_another_folder_asked_about_after_the_own_one_is_not_added(work, harness, rig, turns):
    settings_file()
    rig.plan(frames=[ASKS_OWN, asks(OTHER_DIR)], answers=GONE)
    got = api.launch(request(work, brief=BRIEF))
    assert (got.state, got.reason) == ("failed", startup.SCREEN_NOT_ANSWERED)
    assert len(rig.calls("answer_screen")) == 1 and turns.calls("deliver") == []


@pytest.mark.slot_target
def test_a_screen_that_came_to_name_another_folder_is_not_a_mismatch(work, harness, rig):
    """slots pressed nothing, since the name changed between the read and its answer."""
    settings_file()
    rig.plan(frames=[ASKS_OWN, asks(OTHER_DIR)],
             answers=[{"outcome": "mismatch", "why": f"it names {OTHER_DIR!r}"}])
    got = api.launch(request(work))
    assert (got.state, got.reason) == ("failed", startup.SCREEN_NOT_ANSWERED)
    assert OTHER_DIR in got.line and len(rig.calls("answer_screen")) == 1


@pytest.mark.slot_target
def test_a_launch_the_queue_made_is_told_no_slot_to_attach_to(work, harness, rig):
    settings_file(trust_dialog=True)
    rig.plan(frames=[asks(OTHER_DIR)])
    asked = LaunchRequest(typed={"target": "slot"}, cwd=str(work), request_id="r1",
                          session_id=SID, actor="ann", queued=True)
    got = api.launch(asked)
    assert got.state == "failed" and "attach" not in got.line
    assert OTHER_DIR in got.line and "trust it there" in got.line


def test_a_launch_with_no_scratch_folder_never_adds_one(work, rig):
    settings_file()
    rig.plan(frames=[asks("/cache/launch-r1")])
    started, now = direct(work)  # composed with no scratch folder in its environment
    assert (started.state, started.reason) == ("failed", startup.SCREEN_NOT_ANSWERED)
    assert "the launcher never answers it" in started.line and no_key_sent(rig)
    assert now.reason == startup.SCREEN_NOT_ANSWERED


@pytest.mark.slot_target
@pytest.mark.parametrize("dirs, sent", [(["own"], True), ([OTHER_DIR], False)])
def test_a_relaunch_adds_its_own_new_folder_alone(work, harness, rig, turns, dirs, sent):
    settings_file()
    rig.plan(slots={"1": {"state": "free", "launchable": True}})
    assert api.launch(request(work, slot="1")).state == "started"
    rig.plan(slots={"1": {"state": "ended", "launchable": True, "pane_id": "%7"}},
             frames=[asks(*dirs), {"screen": None}], answers=GONE)
    fake.reset()
    got = api.launch(api.ReplayRequest(
        row=row("r1"), request_id="r2", session_id="6a7b8c9d-0e1f-4a2b-9c3d-4e5f6a7b8c9d",
        actor="ann", relaunch_of="r1", respawn=True, posture="relaunched", brief=BRIEF))
    answers = rig.calls("answer_screen")
    if sent:
        assert got.state == "first-sent" and len(turns.calls("deliver")) == 1
        # The folder of the launch it replaces is another launch's.
        [answer] = answers
        assert answer["own_dirs"][0] == str(scratch.place_of("r2"))
        assert str(scratch.place_of("r1")) not in answer["own_dirs"]
    else:
        assert answers == [] and turns.calls("deliver") == []
        assert got.state == "started" and OTHER_DIR in got.line
        [flag] = events("r2", kind=targets.FLAGGED)
        assert flag.detail["code"] == startup.SCREEN_NOT_ANSWERED


# -- the folder's spellings -------------------------------------------------------------------


def test_the_own_folder_is_also_known_with_the_links_above_it_resolved(tmp_path):
    real_dir = tmp_path / "real"
    (real_dir / "launch-r1").mkdir(parents=True)
    link = tmp_path / "link"
    try:
        link.symlink_to(real_dir, target_is_directory=True)
    except OSError:
        pytest.skip("this account can't make links")
    resolved = os.path.realpath(real_dir)
    assert startup.own_dirs(str(link / "launch-r1")) == (
        str(link / "launch-r1"), os.path.join(resolved, "launch-r1"))
    assert startup.own_dirs(os.path.join(resolved, "launch-r1")) == (
        os.path.join(resolved, "launch-r1"),)
    assert startup.own_dirs(None) == startup.own_dirs("") == ()


def test_a_link_in_the_own_folders_place_is_not_followed(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link = tmp_path / "launch-r1"
    try:
        link.symlink_to(elsewhere, target_is_directory=True)
    except OSError:
        pytest.skip("this account can't make links")
    assert not any("elsewhere" in own_dir for own_dir in startup.own_dirs(str(link)))


# -- over slots' own reader and keys ----------------------------------------------------------

#: A scratch folder's path as long as a real one, and the one of another launch.
OWN_DIR = "/home/you/.cache/moxi/launcher/scratch/launch-0f1e2d3c-4b5a-4697-8877-665544332211"
ANOTHER_LAUNCH = OWN_DIR.replace("0f1e2d3c", "1f1e2d3c")


class Pane:
    """A slot's pane on a fake clock, showing one add-dir question for each of `asked` (the
    rows that name its directory), then a prompt. Down and Up move the marker, and Enter
    goes on to the next."""

    def __init__(self, clock: Clock, asked: list[list[str]], frame, *, width: int = 120,
                 marked: int = 0):
        self.frame = frame  # slots' own shape of one read
        self.clock, self.asked, self.width, self.marked = clock, list(asked), width, marked
        self.keys: list[tuple[str, int]] = []

    def now(self) -> float:
        return self.clock.now

    def sleep(self, seconds: float) -> None:
        self.clock.sleep(seconds)

    def read(self):
        rule = "─" * self.width
        if not self.asked:
            return self.frame("\n".join([rule, "❯ ", rule, "  ready", ""]), self.width)
        choices = [(" ❯ " if i == self.marked else "   ") + text
                   for i, text in enumerate(("No, start without it", "Yes, add it"))]
        return self.frame("\n".join([
            rule, " Adding a new directory:", "", *self.asked[0], "",
            " This session hasn't worked here before.", "", " Learn more", "", *choices, "",
            " enter to confirm · esc to exit", ""]), self.width)

    def send(self, key: str) -> None:
        self.keys.append((key, self.marked))
        if key == "Enter":
            self.asked.pop(0)
            self.marked = 0
        else:
            self.marked = min(max(self.marked + (1 if key == "Down" else -1), 0), 1)

    def ansi(self) -> str:
        return self.read().text


def slots_module(real_slots, name: str):
    """slots' module `name`, reached through its API, since the launcher reads slots only
    through that."""
    return sys.modules[f"{real_slots.answer_screen.__module__.rpartition('.')[0]}.{name}"]


@pytest.fixture
def watched(conn, real_slots, monkeypatch):
    """Run the startup watch of launch r1 over slots' own calls on a `Pane`."""
    answer = slots_module(real_slots, "answer")
    backend = slots_module(real_slots, "backend")

    def run(*asked: list[str], width: int = 120, marked: int = 0):
        clock = Clock()
        pane = Pane(clock, list(asked), answer.Frame, width=width, marked=marked)
        monkeypatch.setattr(answer, "_run_pane", lambda slot: (1, "%7"))
        monkeypatch.setattr(backend, "current",
                            lambda: SimpleNamespace(open_pane=lambda number, pane_id: pane))
        off = {key: False for key, _ in startup.SCREENS["claude"] if key is not None}
        screens = startup.listed("claude", real_slots, off, scratch_dir=OWN_DIR)
        got = startup.watch(conn, "r1", 1, screens, api=real_slots, wait_s=20, clock=clock,
                            sleep=clock.sleep, ready=lambda timeout: not pane.asked)
        return got, pane, clock

    return run


def wrapped(path: str, width: int) -> list[str]:
    step = width - 2
    return [" " + path[i:i + step] for i in range(0, len(path), step)]


@pytest.mark.parametrize("width", [200, 120, 80, 60])
def test_the_own_folder_takes_one_down_then_enter(watched, width):
    got, pane, _ = watched(wrapped(OWN_DIR, width), width=width)
    assert got.ended == "ready" and got.answered == ((NAME, "gone"),)
    assert pane.keys == [("Down", 0), ("Enter", 1)]


def test_the_marker_already_on_yes_takes_enter_alone(watched):
    got, pane, _ = watched([" " + OWN_DIR], marked=1)
    assert got.ended == "ready" and pane.keys == [("Enter", 1)]


@pytest.mark.parametrize("marked", [0, 1])
@pytest.mark.parametrize("width, dir_rows", [
    (120, [" " + OTHER_DIR]),
    (120, [" " + OTHER_DIR, " " + OWN_DIR]),
    (120, [" " + OWN_DIR, " " + OTHER_DIR]),
    (120, [" " + OWN_DIR, "", " " + OTHER_DIR]),
    (120, [" " + OWN_DIR[:-6] + "…"]),
    (120, [" " + OWN_DIR[:-6]]),
    (120, [" " + OWN_DIR + "0"]),
    (120, [" " + OWN_DIR + "/plugins"]),
    (120, [" " + ANOTHER_LAUNCH]),
    (60, wrapped(OWN_DIR, 60)[:1]),
    (60, wrapped(OWN_DIR, 60)[1:]),
    (60, [*wrapped(OWN_DIR, 60), " more"]),
    (60, wrapped(ANOTHER_LAUNCH, 60)),
    (60, wrapped(OWN_DIR + "-2", 60)),
], ids=["other", "other-own", "own-other", "own-blank-other", "cut-marked", "cut",
        "only-starts-like-it", "below-it", "another-launch", "wrapped-first-row-only",
        "wrapped-last-row-only", "wrapped-and-more", "wrapped-another-launch",
        "wrapped-longer"])
def test_a_screen_that_does_not_name_exactly_the_own_folder_gets_no_key(watched, width,
                                                                      dir_rows, marked):
    got, pane, clock = watched(dir_rows, width=width, marked=marked)
    assert (got.ended, got.reason, got.screen) == ("failed", startup.SCREEN_NOT_ANSWERED, NAME)
    assert pane.keys == [] and got.answered == () and got.rows
    assert clock.now == 0.0  # at once: the first read decided


def test_a_persons_folder_asked_about_after_the_own_one_gets_no_key(watched):
    got, pane, _ = watched([" " + OWN_DIR], [" " + OTHER_DIR])
    assert (got.ended, got.reason) == ("failed", startup.SCREEN_NOT_ANSWERED)
    assert got.answered == ((NAME, "gone"),) and repr(OTHER_DIR) in got.why
    assert pane.keys == [("Down", 0), ("Enter", 1)] and pane.asked == [[" " + OTHER_DIR]]


def test_a_persons_folder_asked_about_first_leaves_the_own_one_unasked(watched):
    got, pane, _ = watched([" " + OTHER_DIR], [" " + OWN_DIR])
    assert got.reason == startup.SCREEN_NOT_ANSWERED and pane.keys == []


def test_a_conversation_that_quotes_the_question_is_no_screen(real_slots):
    quoted = Pane(Clock(), [[" " + OWN_DIR]],
                  slots_module(real_slots, "answer").Frame).read().text
    find = slots_module(real_slots, "screens").find
    screens = [e.screen for e in startup.listed(
        "claude", real_slots, {key: True for key, _ in startup.SCREENS["claude"] if key},
        scratch_dir=OWN_DIR)]
    box = "\n".join(["─" * 120, "❯ ", "─" * 120, "  ? for shortcuts", ""])
    assert find(screens, quoted, 120) is not None
    assert find(screens, f"⏺ Slot 3 shows:\n{quoted}\n{box}", 120) is None


def test_the_hints_of_the_question():
    assert startup.HINTS[NAME].endswith(startup.ADD_DIR_HINT)
    assert startup.QUEUED_HINTS[NAME] == startup.ADD_DIR_HINT
    entry = startup.Listed(NAME, None, None, answer=True)
    said = startup.held_words(entry, 2, queued=True)
    assert "could not answer it in time" in said
