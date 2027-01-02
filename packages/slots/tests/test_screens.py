"""The screens as data and the matcher, over every captured fixture and a few made ones.

The fixtures in `fixtures/screens/` are real Claude Code captures, `capture-pane -p`
(`.plain.txt`) or `-p -e` (`.ansi.txt`), named `claude-<version>-<what>-<width>[x<height>]`.
Each runs against the matcher on every run; a new version's capture is added here.

A capture is cropped to a few rows above the last full-width rule before it is added: the
matcher reads only below that rule, and the history above it carries the capturing
machine's paths, prompts and status line. A capture of a screen drawn with no rule (the
2.1.326 first-run screens) is kept whole, since its region is the whole pane, and so is the
2.1.340 exit capture, whose only rule is a row of `▔`. Below the rule, a row that names the capturing
user's own things (paths, skills, a custom status line, a task's text) is rewritten or taken
out; a rewritten task text keeps its length and where it wraps.
"""

from __future__ import annotations

import re
import textwrap
from pathlib import Path

import pytest

from moxi_slots import api, cli, screens
from moxi_slots.screens import (AGY_CARD, AGY_FILE_ACCESS, AGY_QUOTA, AGY_TRUST_DIR,
                                CLAUDE_ADD_DIR, CLAUDE_BYPASS_WARNING, CLAUDE_CHROME_DIALOG,
                                CLAUDE_DEV_CHANNELS, CLAUDE_EXIT_DIALOG, CLAUDE_THEME_PICKER,
                                CLAUDE_TRUST_DIR, CLAUDE_WELCOME, SCREENS, Items, Screen,
                                bare, find, match, plain, region)

pytestmark = pytest.mark.touches("packages/slots/src/moxi_slots/screens*")

FIXTURES = Path(__file__).parent / "fixtures" / "screens"
AGY_CAPTURES = Path(__file__).parent / "fixtures" / "agy-1.5.28-captures.txt"
AGY_CARD_CAPTURES = Path(__file__).parent / "fixtures" / "agy-1.5.30-card-captures.txt"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def agy_capture(name: str) -> str:
    captures = AGY_CAPTURES.read_text(encoding="utf-8")
    marker = f"=== {name} ===\n"
    body = captures.split(marker, 1)[1]
    return body.split("=== ", 1)[0].rstrip("\n") + "\n"


def agy_card_capture(name: str) -> str:
    captures = AGY_CARD_CAPTURES.read_text(encoding="utf-8")
    marker = f"=== {name} ===\n"
    body = captures.split(marker, 1)[1]
    return body.split("=== ", 1)[0].rstrip("\n") + "\n"


def width_of(name: str) -> int:
    return int(re.search(r"-(\d+)(?:x\d+)?\.(?:plain|ansi)\.txt$", name).group(1))


#: name -> (screen expected present or None, full, the marked row's text (None: no row is
#: marked), its why's start)
EXPECTED = {
    "claude-2.1.326-theme-picker-200x50.plain.txt":
        (CLAUDE_THEME_PICKER, True, "✔ Auto (match terminal)", ""),
    "claude-2.1.326-theme-picker-200x50.ansi.txt":
        (CLAUDE_THEME_PICKER, True, "✔ Auto (match terminal)", ""),
    "claude-2.1.326-welcome-200x50.plain.txt": (CLAUDE_WELCOME, True, None, ""),
    "claude-2.1.326-welcome-200x50.ansi.txt": (CLAUDE_WELCOME, True, None, ""),
    "claude-2.1.326-chrome-dialog-200x50.plain.txt":
        (CLAUDE_CHROME_DIALOG, True, "No, keep browser tools off", ""),
    "claude-2.1.326-chrome-dialog-200x50.ansi.txt":
        (CLAUDE_CHROME_DIALOG, True, "No, keep browser tools off", ""),
    "claude-2.1.325-trust-200.plain.txt": (CLAUDE_TRUST_DIR, True, "No, exit", ""),
    "claude-2.1.325-bypass-warning-200.plain.txt":
        (CLAUDE_BYPASS_WARNING, True, "No, exit", ""),
    "claude-2.1.314-trust-120x40.plain.txt": (CLAUDE_TRUST_DIR, True, "No, exit", ""),
    "claude-2.1.314-trust-120x40.ansi.txt": (CLAUDE_TRUST_DIR, True, "No, exit", ""),
    "claude-2.1.314-trust-on-option-120x40.plain.txt":
        (CLAUDE_TRUST_DIR, True, "Yes, I trust this folder", ""),
    "claude-2.1.314-trust-on-option-120x40.ansi.txt":
        (CLAUDE_TRUST_DIR, True, "Yes, I trust this folder", ""),
    # The folder trust screen in its 2.1.353 wording, headed "Trust this folder?".
    "claude-2.1.354-trust-120x40.plain.txt": (CLAUDE_TRUST_DIR, True, "No, exit", ""),
    "claude-2.1.354-trust-120x40.ansi.txt": (CLAUDE_TRUST_DIR, True, "No, exit", ""),
    "claude-2.1.354-trust-200x50.plain.txt": (CLAUDE_TRUST_DIR, True, "No, exit", ""),
    "claude-2.1.354-trust-200x50.ansi.txt": (CLAUDE_TRUST_DIR, True, "No, exit", ""),
    "claude-2.1.354-trust-on-option-120x40.plain.txt":
        (CLAUDE_TRUST_DIR, True, "Yes, I trust this folder", ""),
    "claude-2.1.354-trust-on-option-120x40.ansi.txt":
        (CLAUDE_TRUST_DIR, True, "Yes, I trust this folder", ""),
    "claude-2.1.354-trust-on-option-200x50.plain.txt":
        (CLAUDE_TRUST_DIR, True, "Yes, I trust this folder", ""),
    "claude-2.1.354-trust-on-option-200x50.ansi.txt":
        (CLAUDE_TRUST_DIR, True, "Yes, I trust this folder", ""),
    # The question about a directory passed with --add-dir. Bound to none, it never fully
    # matches.
    **{f"claude-2.1.357-add-dir-{stem}.{kind}.txt":
       (CLAUDE_ADD_DIR, False, marked_text, "it names '/")
       for kind in ("plain", "ansi")
       for stem, marked_text in (
           ("120x40", "No, start without it"),
           ("200x50", "No, start without it"),
           ("60x40", "No, start without it"),
           ("on-option-120x40", "Yes, add it"),
           ("on-option-200x50", "Yes, add it"),
           ("on-option-60x40", "Yes, add it"),
           ("no-exit-120x40", "No, exit"),
           ("first-of-two-120x40", "No, start without it"),
           ("second-of-two-120x40", "No, start without it"))},
    # The same question in a pane too short for it: its heading is cut away.
    "claude-2.1.357-add-dir-cut-40x15.plain.txt": (None, False, None, ""),
    "claude-2.1.314-dev-channels-120x40.plain.txt":
        (CLAUDE_DEV_CHANNELS, True, "I am using this for local development", ""),
    "claude-2.1.314-dev-channels-120x40.ansi.txt":
        (CLAUDE_DEV_CHANNELS, True, "I am using this for local development", ""),
    "claude-2.1.314-prompt-120x40.ansi.txt": (None, False, None, ""),
    "claude-2.1.314-exit-shell-120x40.plain.txt":
        (CLAUDE_EXIT_DIALOG, True, "Exit and stop tasks", ""),
    "claude-2.1.314-exit-shell-120x40.ansi.txt":
        (CLAUDE_EXIT_DIALOG, True, "Exit and stop tasks", ""),
    "claude-2.1.296-exit-shell-160.ansi.txt":
        (CLAUDE_EXIT_DIALOG, True, "Exit and stop tasks", ""),
    "claude-2.1.296-exit-monitor-160.ansi.txt":
        (CLAUDE_EXIT_DIALOG, True, "Exit and stop tasks", ""),
    "claude-2.1.296-exit-shell-and-monitor-160.plain.txt":
        (CLAUDE_EXIT_DIALOG, True, "Exit and stop tasks", ""),
    "claude-2.1.296-exit-subagent-160.plain.txt":
        (CLAUDE_EXIT_DIALOG, False, "Exit and stop tasks", "the item row 'subagent"),
    # The exit dialog's bottom rows with a scheduled task listed, below a row of `▔`.
    "claude-exit-scheduled-task-120.plain.txt":
        (CLAUDE_EXIT_DIALOG, True, "Exit and stop tasks", ""),
    # The whole pane of a 2.1.340 exit: no `─` anywhere, the dialog below a row of `▔`.
    "claude-2.1.340-exit-scheduled-task-200x50.plain.txt":
        (CLAUDE_EXIT_DIALOG, True, "Exit and stop tasks", ""),
    # An 80-column 2.1.346 exit, cropped at its rule: the scheduled task's kind is padded
    # to a column and wraps onto a second row.
    "claude-2.1.346-exit-scheduled-task-wrapped-80.plain.txt":
        (CLAUDE_EXIT_DIALOG, True, "Exit and stop tasks", ""),
    "claude-2.1.289-prompt-200.ansi.txt": (None, False, None, ""),
    "claude-2.1.289-permission-200.ansi.txt": (None, False, None, ""),
    "claude-2.1.289-five-shells-200.ansi.txt": (None, False, None, ""),
    "claude-2.1.289-slash-menu-200.ansi.txt": (None, False, None, ""),
}


def test_every_fixture_has_an_expectation():
    assert sorted(p.name for p in FIXTURES.iterdir()) == sorted(EXPECTED)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_the_matcher_over_each_fixture(name):
    want, full, marked_text, why = EXPECTED[name]
    held = find(SCREENS, fixture(name), width_of(name))
    if want is None:
        assert held is None
        return
    assert held.screen is want
    assert held.full is full, held.why
    assert held.why.startswith(why)
    if marked_text is None:
        assert held.marked is None
    else:
        assert bare(held.rows[held.marked]) == marked_text
    assert bare(held.rows[held.option]) == want.option


#: The screens 2.1.326 draws on a first run and once onboarding is done, by their captures.
FIRST_RUN = {CLAUDE_THEME_PICKER: "theme-picker", CLAUDE_WELCOME: "welcome",
             CLAUDE_CHROME_DIALOG: "chrome-dialog"}
EARLIER = (CLAUDE_EXIT_DIALOG, CLAUDE_TRUST_DIR, CLAUDE_DEV_CHANNELS, CLAUDE_BYPASS_WARNING)


@pytest.mark.parametrize("screen", list(FIRST_RUN), ids=lambda s: s.name)
def test_each_2_1_326_screen_matches_its_capture_and_no_other(screen):
    own = [name for name in EXPECTED if f"-{FIRST_RUN[screen]}-" in name]
    assert len(own) == 2
    for name in EXPECTED:
        held = match(screen, fixture(name), width_of(name))
        if name in own:
            assert held.present and held.full, (name, held.why)
        else:
            assert not held.present, name


@pytest.mark.parametrize("screen", EARLIER, ids=lambda s: s.name)
def test_no_earlier_screen_matches_a_2_1_326_capture(screen):
    for name in EXPECTED:
        if name.startswith("claude-2.1.326-"):
            assert not match(screen, fixture(name), width_of(name)).present, name


def test_the_first_run_screens_draw_no_rule_and_are_read_over_the_whole_pane():
    for stem in ("theme-picker", "welcome"):
        text = fixture(f"claude-2.1.326-{stem}-200x50.plain.txt")
        assert region(text, 200) is None
        assert region(text, 200, ruled=False)[0] == "Welcome to Claude Code v2.1.326"
    assert not CLAUDE_THEME_PICKER.ruled and not CLAUDE_WELCOME.ruled
    assert CLAUDE_CHROME_DIALOG.ruled


def test_a_ruled_screen_reads_only_below_the_rule_of_a_rule_less_capture():
    ruled = Screen("X", CLAUDE_WELCOME.phrases, CLAUDE_WELCOME.option, move=False,
                   then="gone")
    held = match(ruled, fixture("claude-2.1.326-welcome-200x50.plain.txt"), 200)
    assert not held.present and held.why == "no full-width rule on screen"


def test_the_seven_read_only_screens_are_never_answerable():
    assert {s.name for s in SCREENS if not s.answerable} == \
        {"AGY_CARD", "AGY_FILE_ACCESS", "AGY_QUOTA", "AGY_TRUST_DIR", "CLAUDE_THEME_PICKER",
         "CLAUDE_WELCOME", "CLAUDE_CHROME_DIALOG"}
    assert CLAUDE_CHROME_DIALOG.option == "No, keep browser tools off"
    assert all(s.to_json()["answerable"] is False for s in FIRST_RUN)


@pytest.mark.parametrize(("name", "width"), [
    ("trust-200-root", 200),
    ("trust-200-subdir", 200),
    ("trust-80", 80),
])
def test_agy_trust_matches_each_capture_at_the_captured_widths(name, width):
    held = match(AGY_TRUST_DIR, agy_capture(name), width)
    assert held.present and held.full, held.why
    assert held.rows[held.option].startswith("> Yes, I trust this folder")


def agy_file_access_capture(width: int) -> str:
    rule = "─" * width
    footer = "esc to cancel"
    tail = "auto · Gemini 4 Neon · high"
    footer += " " * max(1, width - len(footer) - len(tail)) + tail
    return ("● Explored 1 file (.git) (ctrl+o to expand)\n"
            "File access\n" + rule + "\nRead: /home/you/work/.git\n"
            "Allow access to this file?\n> 1. Yes, allow access\n"
            "  2. No, deny access\n"
            "  ↑/↓ Navigate\n" + footer + "\n")


@pytest.mark.parametrize("width", [160, 80, 200])
def test_agy_file_access_matches_at_captured_widths(width):
    held = match(AGY_FILE_ACCESS, agy_file_access_capture(width), width)
    assert held.present and held.full, held.why
    assert bare(held.rows[held.option], ">") == "Yes, allow access"


def synthetic_wrapped_card(width: int) -> str:
    rule = "─" * width
    footer = "esc to cancel"
    tail = "auto · Gemini 4 Neon · high"
    footer += " " * max(1, width - len(footer) - len(tail)) + tail
    body = [
        "Allow creation of this file?",
        "> 1. Yes, allow creation",
        "  2. Yes, and always allow non-workspace",
        "     access",
        "  3. No, deny creation",
    ]
    return "\n".join(["Card", rule, *body, "  ↑/↓ Navigate", footer, ""])


@pytest.mark.parametrize("name", ["command-200", "create-200"])
def test_agy_card_matches_each_real_capture(name):
    held = match(AGY_CARD, agy_card_capture(name), 200)
    assert held.present and held.full, held.why
    assert held.rows[held.option].lstrip().startswith("> 1.")


def test_agy_card_matches_the_1_6_7_command_capture():
    name = "agy-1.6.7-command-211x47.plain.txt"
    text = (FIXTURES.parent / name).read_text(encoding="utf-8")
    held = match(AGY_CARD, text, width_of(name))
    assert held.present and held.full, held.why
    assert held.rows[held.marked] == "> 1. Yes, run command"


def test_agy_card_matches_a_synthetic_wrapped_option():
    held = match(AGY_CARD, synthetic_wrapped_card(80), 80)
    assert held.present and held.full, held.why


def test_agy_file_access_wins_before_the_general_card():
    held = find(SCREENS, agy_file_access_capture(200), 200)
    assert held.screen is AGY_FILE_ACCESS


LIVE_CARD = (
    "⚠ Individual quota reached. Please upgrade your subscription to increase your",
    "limits. Resets in 41h26m2s.",
    "Error ID: 00000000-0000-0000-0000-000000000000-1",
)

LIVE_CARD_160 = (
    "⚠ You've reached your Google AI Pro quota limit. Resets 10:47 PM.",
    "Upgrade to AI Ultra:",
    "https://antigravity.google/g1-upgrade?utm_campaign=argon_cli_limit",
    "Error ID: 00000000-0000-0000-0000-000000000000-1",
)


def foot_pane(block, *, width: int = 80, head=(), with_input_box: bool = True) -> str:
    rule = "─" * width
    lines = [*head, *block, ""]
    if with_input_box:
        lines += [rule,
                  "> Auto mode: edits & safe commands auto-approved (shift+tab to cycle)",
                  rule, "? for shortcuts"]
    else:
        lines += [rule, "? for shortcuts"]
    return "\n".join(lines) + "\n"


def test_agy_quota_does_not_match_the_1_5_30_cards_without_an_input_box():
    text = (Path(__file__).parent / "fixtures" / "agy-1.5.30-quota-card.txt").read_text(encoding="utf-8")
    held = match(AGY_QUOTA, text, 80)
    assert not held.present and not held.full
    assert held.why == "no quota card at the transcript's foot"
    assert text.count("Individual quota reached") == 2
    assert text.count("Error ID:") == 2


def test_agy_quota_matches_the_live_card_above_the_input_box():
    text = (Path(__file__).parent / "fixtures" / "agy-1.5.32-quota-card.txt").read_text(encoding="utf-8")
    held = match(AGY_QUOTA, text, 80)
    assert held.present and held.full, held.why
    assert find(SCREENS, text, 80).screen is AGY_QUOTA
    assert held.rows == LIVE_CARD
    assert "limits. Resets in 41h26m2s." in held.rows
    assert held.rows[-1].startswith("Error ID:")


def test_agy_quota_matches_the_2026_12_13_words_laid_out_as_the_live_pane():
    block = (
        "⚠ Individual quota reached. Please upgrade your subscription to increase your",
        "limits. Resets in 104h43m",
        "Error ID: quota-2026-12-13-a",
    )
    text = foot_pane(block, head=["working", "─" * 60, ""])
    held = match(AGY_QUOTA, text, 80)
    assert held.present and held.full, held.why
    assert held.rows == block
    assert find(SCREENS, text, 80).screen is AGY_QUOTA


def test_agy_quota_reads_no_card_quoted_in_the_transcript():
    text = foot_pane(
        ["ready"],
        head=['He said "Individual quota reached" and "Resets in 104h43m" yesterday.'])
    held = match(AGY_QUOTA, text, 80)
    assert not held.present and not held.full
    assert held.why == "no quota card at the transcript's foot"


def test_agy_quota_reads_no_card_in_an_echoed_brief():
    text = foot_pane(
        ["ready"],
        head=["> Brief: fix a card that says Individual quota reached, Resets in 104h43m."])
    held = match(AGY_QUOTA, text, 80)
    assert not held.present and not held.full
    assert held.why == "no quota card at the transcript's foot"


def test_agy_quota_reads_no_older_card_above_later_output():
    text = foot_pane(["later output", "still working"], head=[*LIVE_CARD, ""])
    held = match(AGY_QUOTA, text, 80)
    assert not held.present and not held.full
    assert held.why == "no quota card at the transcript's foot"


def test_agy_quota_reads_no_card_on_a_pane_with_no_input_box():
    text = foot_pane(LIVE_CARD, with_input_box=False)
    held = match(AGY_QUOTA, text, 80)
    assert not held.present and not held.full
    assert held.why == "no quota card at the transcript's foot"


def test_agy_quota_reads_no_card_with_no_error_id_row():
    block = (LIVE_CARD[0], LIVE_CARD[1], "some other last row")
    held = match(AGY_QUOTA, foot_pane(block), 80)
    assert not held.present and not held.full
    assert held.why == "no quota card at the transcript's foot"


def test_agy_quota_reads_no_card_whose_reset_wraps_away_from_resets_in():
    block = (LIVE_CARD[0], "limits. Resets in", "41h26m2s.", LIVE_CARD[2])
    held = match(AGY_QUOTA, foot_pane(block), 80)
    assert not held.present and not held.full
    assert held.why == "no quota card at the transcript's foot"


def test_agy_quota_matches_the_live_1_6_0_card_with_the_picker_open():
    text = (Path(__file__).parent / "fixtures" / "agy-1.6.0-quota-card.txt").read_text(encoding="utf-8")
    held = match(AGY_QUOTA, text, 80)
    assert held.present and held.full, held.why
    assert held.rows == LIVE_CARD_160
    assert find(SCREENS, text, 80).screen is AGY_QUOTA


def test_agy_quota_matches_a_1_6_0_card_whose_reset_text_is_free():
    block = ("⚠ You've reached your Google AI Pro quota limit. Resets Dec 18, 10:47 PM.",
             "Upgrade to AI Ultra:", LIVE_CARD_160[2], LIVE_CARD_160[3])
    held = match(AGY_QUOTA, foot_pane(block), 80)
    assert held.present and held.full, held.why
    assert held.rows == block


def test_agy_quota_reads_no_1_6_0_card_whose_clock_reset_wraps():
    block = ("⚠ You've reached your Google AI Pro quota limit. Resets 10:47",
             "PM.", "Upgrade to AI Ultra:", LIVE_CARD_160[3])
    held = match(AGY_QUOTA, foot_pane(block), 80)
    assert not held.present and not held.full
    assert held.why == "no quota card at the transcript's foot"


def test_agy_quota_reads_no_1_6_0_card_whose_first_row_wraps_before_quota_limit():
    block = ("⚠ You've reached your Google AI Pro",
             "quota limit. Resets 10:47 PM.", "Upgrade to AI Ultra:", LIVE_CARD_160[3])
    held = match(AGY_QUOTA, foot_pane(block), 80)
    assert not held.present and not held.full
    assert held.why == "no quota card at the transcript's foot"


def test_agy_quota_reads_no_mixed_form_card():
    block = ("⚠ You've reached your Google AI Pro quota limit.",
             "limits. Resets in 41h26m2s.", LIVE_CARD_160[3])
    held = match(AGY_QUOTA, foot_pane(block), 80)
    assert not held.present and not held.full
    assert held.why == "no quota card at the transcript's foot"
    block_15 = (LIVE_CARD[0], "limits. Resets 10:47 PM.", LIVE_CARD[2])
    held = match(AGY_QUOTA, foot_pane(block_15), 80)
    assert not held.present and not held.full
    assert held.why == "no quota card at the transcript's foot"


def test_the_1_6_0_picker_alone_below_the_box_reads_neither_quota_nor_card():
    rule = "─" * 80
    text = "\n".join([
        "working", "", rule,
        "> Auto mode: edits & safe commands auto-approved (shift+tab to cycle)",
        rule, "Antigravity CLI  quota limit reached",
        "Quota limit reached  (Google AI Pro)", "", "> Upgrade to AI Ultra",
        "  Higher rate limits and faster quota refreshes", "  Add AI credits",
        "  Purchase top-up credits in your browser", "  Switch model",
        "  Continue with another available model (/model)", "  Not now",
        "  Wait until quota resets 10:47 PM", "",
        "Keyboard: ↑/↓ Navigate  enter Select  esc Close", "",
        "                                                     auto · Gemini 4 Neon · high",
        ""])
    assert not match(AGY_QUOTA, text, 80).present
    assert not match(AGY_CARD, text, 80).present
    assert find(SCREENS, text, 80) is None


def test_agy_card_counts_markers_only_on_numbered_option_rows():
    held = match(AGY_CARD, agy_card_capture("command-200"), 200)
    assert held.full, held.why
    assert held.rows[held.marked].strip() == "> 1. Yes, run command"


def test_agy_card_refuses_two_marked_option_rows():
    text = agy_card_capture("create-200").replace(
        "  2. Yes, and always", "> 2. Yes, and always")
    held = match(AGY_CARD, text, 200)
    assert held.present and not held.full
    assert "2 option rows are marked" in held.why


def test_agy_card_does_not_match_ready_working_survey_trust_or_model_output():
    # B9's live working pane has a full-width rule directly above its input box and
    # another directly above this `esc to cancel` footer; it has no navigation row.
    working = "\n".join([
        "Generating...", "─" * 80,
        "> Auto mode: edits & safe commands auto-approved", "─" * 80,
        "esc to cancel" + " " * 39 + "auto · Gemini 4 Neon · high", ""])
    survey = ("How's the CLI experience so far? Help us improve:\n"
              "[1] Good  [2] Fine  [3] Bad  [0] Skip\n")
    model = "\n".join([
        "Could this be a card?", "1. Yes", "2. No", "↑/↓ Navigate", "esc to cancel",
        "─" * 80, "> Auto mode: edits & safe commands auto-approved", "─" * 80,
        "? for shortcuts", ""])
    agy_panes = [(agy_capture(name), width) for name, width in (
        ("ready-200", 200),
        ("trust-200-root", 200),
        ("trust-200-subdir", 200),
        ("trust-80", 80),
    )]
    panes = [*agy_panes, (working, 80), (survey, 80), (model, 80)]
    for text, width in panes:
        assert not match(AGY_CARD, text, width).present


def test_agy_card_matches_no_claude_capture():
    for name in EXPECTED:
        assert not match(AGY_CARD, fixture(name), width_of(name)).present, name


@pytest.mark.parametrize("name", ["command-200", "create-200"])
def test_no_claude_screen_matches_an_agy_card(name):
    text = agy_card_capture(name)
    for screen in SCREENS:
        if screen.name.startswith("CLAUDE_"):
            assert not match(screen, text, 200).present, screen.name


def test_agy_file_access_does_not_match_other_panes():
    assert not match(AGY_FILE_ACCESS, agy_capture("ready-200"), 200).present
    assert not match(AGY_FILE_ACCESS, agy_capture("trust-200-root"), 200).present
    survey = "How's the CLI experience so far? Help us improve:\n[1] Good  [2] Fine  [3] Bad  [0] Skip\n"
    assert not match(AGY_FILE_ACCESS, survey, 80).present
    assert not match(CLAUDE_TRUST_DIR, agy_file_access_capture(160), 160).present


def test_agy_trust_does_not_match_agys_ready_screen_or_a_quoted_first_turn():
    assert not match(AGY_TRUST_DIR, agy_capture("ready-200"), 200).present
    quoted = ("A first turn quoted Accessing workspace: and then "
              "Do you trust the contents of this project?\n> ready\n")
    assert not match(AGY_TRUST_DIR, quoted, 80).present


def test_agy_trust_does_not_match_when_a_phrase_wraps_over_two_rows():
    text = agy_capture("trust-80").replace("execute files here.", "execute files\nhere.")
    assert not match(AGY_TRUST_DIR, text, 80).present


@pytest.mark.parametrize("name", ["claude-2.1.325-trust-200.plain.txt",
                                  "claude-2.1.354-trust-200x50.plain.txt"])
def test_claude_and_agy_trust_screens_do_not_match_each_other(name):
    claude = fixture(name)
    agy = agy_capture("trust-200-root")
    assert not match(AGY_TRUST_DIR, claude, 200).present
    assert not match(CLAUDE_TRUST_DIR, agy, 200).present


@pytest.mark.parametrize(("screen", "name", "width"), [
    (CLAUDE_EXIT_DIALOG, "claude-2.1.314-exit-shell-120x40.plain.txt", 120),
    (CLAUDE_TRUST_DIR, "claude-2.1.325-trust-200.plain.txt", 200),
    (CLAUDE_TRUST_DIR, "claude-2.1.354-trust-200x50.plain.txt", 200),
    (CLAUDE_DEV_CHANNELS, "claude-2.1.314-dev-channels-120x40.plain.txt", 120),
])
def test_a_claude_dialog_wins_when_agy_trust_text_is_above_it(screen, name, width):
    text = agy_capture("trust-200-root") + fixture(name)
    assert find(SCREENS, text, width).screen is screen


def test_the_screen_command_names_agy_trust(monkeypatch, capsys):
    def read_screen(slot, choices):
        assert slot == 1 and AGY_TRUST_DIR in choices
        return api.Seen(AGY_TRUST_DIR, full=True, why="")

    monkeypatch.setattr("moxi_slots.answer.read_screen", read_screen)
    assert cli.main(["screen", "1"]) == 0
    assert capsys.readouterr().out.strip() == "AGY_TRUST_DIR: full match"


def test_an_answerable_screen_still_needs_one_marked_row():
    text = fixture("claude-2.1.326-welcome-200x50.plain.txt")
    answerable = Screen("X", CLAUDE_WELCOME.phrases, CLAUDE_WELCOME.option, move=False,
                        then="gone", ruled=False)
    held = match(answerable, text, 200)
    assert held.present and not held.full
    assert held.why == "0 rows are marked with '❯', not one"


@pytest.mark.parametrize(("screen", "name"), [
    (CLAUDE_TRUST_DIR, "claude-2.1.325-trust-200.plain.txt"),
    (CLAUDE_BYPASS_WARNING, "claude-2.1.325-bypass-warning-200.plain.txt")])
def test_each_2_1_325_capture_needs_one_down(screen, name):
    held = match(screen, fixture(name), width_of(name))
    assert held.full, held.why
    assert held.option - held.marked == 1


@pytest.mark.parametrize(("screen", "other"), [
    (CLAUDE_TRUST_DIR, "claude-2.1.325-bypass-warning-200.plain.txt"),
    (CLAUDE_BYPASS_WARNING, "claude-2.1.325-trust-200.plain.txt")])
def test_the_bypass_warning_and_the_trust_screen_never_match_each_other(screen, other):
    held = match(screen, fixture(other), width_of(other))
    assert not held.present and not held.full


def test_the_bypass_warning_is_in_no_other_fixture():
    for name in EXPECTED:
        if "bypass-warning" in name:
            continue
        assert not match(CLAUDE_BYPASS_WARNING, fixture(name), width_of(name)).present, name


def test_the_trust_capture_needs_one_down():
    held = match(CLAUDE_TRUST_DIR, fixture("claude-2.1.314-trust-120x40.plain.txt"), 120)
    assert held.option - held.marked == 1


def test_the_plain_and_colour_captures_give_one_region():
    for stem in ("trust-120x40", "dev-channels-120x40", "exit-shell-120x40"):
        a = region(fixture(f"claude-2.1.314-{stem}.plain.txt"), 120)
        b = region(fixture(f"claude-2.1.314-{stem}.ansi.txt"), 120)
        assert a == b


def test_colour_between_the_words_of_a_phrase_still_matches():
    text = fixture("claude-2.1.314-trust-120x40.ansi.txt")
    assert "Accessing workspace:" not in text
    assert "Accessing workspace:" in plain(text)


def test_a_rule_narrower_than_the_pane_is_not_full_width():
    text = fixture("claude-2.1.314-dev-channels-120x40.plain.txt")
    assert region(text, 121) is None
    assert find(SCREENS, text, 121) is None
    assert find(SCREENS, text, 120).screen is CLAUDE_DEV_CHANNELS


def test_a_dialog_above_a_later_rule_is_history_and_does_not_match():
    text = fixture("claude-2.1.296-exit-shell-160.ansi.txt").rstrip("\n")
    text += "\n" + "─" * 160 + "\n❯ \n" + "─" * 160 + "\n  ? for shortcuts\n"
    assert find(SCREENS, text, 160) is None


def dialog(*rows: str, width: int = 40) -> str:
    return "\n".join(["some history", "─" * width, *rows, ""])


TRUST_ROWS = (" Accessing workspace:", "", " ❯ No, exit", "   Yes, I trust this folder", "",
              " Enter to confirm · Esc to cancel")


def test_the_marker_position_is_not_part_of_the_match():
    held = match(CLAUDE_TRUST_DIR, dialog(*TRUST_ROWS), 40)
    assert held.full and (held.marked, held.option) == (2, 3)


def test_copy_mode_is_never_a_full_match():
    held = match(CLAUDE_TRUST_DIR, dialog(*TRUST_ROWS), 40, in_mode=True)
    assert held.present and not held.full and "copy mode" in held.why


def test_two_marked_rows_or_none_is_not_a_full_match():
    two = [r.replace("   Yes", " ❯ Yes") for r in TRUST_ROWS]
    assert "2 rows are marked" in match(CLAUDE_TRUST_DIR, dialog(*two), 40).why
    none = [r.replace("❯", " ") for r in TRUST_ROWS]
    assert "0 rows are marked" in match(CLAUDE_TRUST_DIR, dialog(*none), 40).why


def test_a_missing_option_row_is_not_a_full_match():
    rows = [r.replace("Yes, I trust this folder", "Yes, trust it") for r in TRUST_ROWS]
    held = match(CLAUDE_TRUST_DIR, dialog(*rows), 40)
    assert held.present and not held.full and "no row is the option" in held.why


def test_an_option_row_with_extra_words_is_not_the_option():
    rows = [r.replace("Yes, I trust this folder", "Yes, I trust this folder and its parent")
            for r in TRUST_ROWS]
    assert not match(CLAUDE_TRUST_DIR, dialog(*rows), 40).full


def test_phrases_out_of_order_are_not_present():
    rows = (" Enter to confirm · Esc to cancel", " Accessing workspace:", " ❯ No, exit",
            "   Yes, I trust this folder")
    held = match(CLAUDE_TRUST_DIR, dialog(*rows), 40)
    assert not held.present and "'Enter to confirm'" in held.why


def test_no_rule_no_region():
    held = match(CLAUDE_TRUST_DIR, "\n".join(TRUST_ROWS), 40)
    assert not held.present and held.why == "no full-width rule on screen"


def test_a_no_break_space_reads_as_a_space():
    rows = [r.replace("❯ No", "❯ No") for r in TRUST_ROWS]
    held = match(CLAUDE_TRUST_DIR, dialog(*rows), 40)
    assert held.full and bare(held.rows[held.marked]) == "No, exit"


def test_an_osc_link_is_removed():
    assert plain("\x1b]8;;https://example.com\x07Security guide\x1b]8;;\x07") == \
        "Security guide"
    assert plain("\x1b]8;;https://example.com\x1b\\guide\x1b]8;;\x1b\\") == "guide"


# -- the folder trust screen in its 2.1.353 wording -----------------------------------------


NEW_TRUST = [f"claude-2.1.354-trust-{stem}.plain.txt" for stem in
             ("120x40", "200x50", "on-option-120x40", "on-option-200x50")]
OLD_TRUST = "claude-2.1.314-trust-120x40.plain.txt"
LEARN_MORE = ("Files here can run code without asking. Learn more: "
              "https://code.claude.com/docs/en/permissions")


def new_trust_rows(width: int, *, on_option: bool = False) -> list[str]:
    """The 2.1.354 trust screen's rows as a pane `width` columns wide draws them, its
    "Learn more" line wrapped to fit."""
    no, yes = ("   ", " ❯ ") if on_option else (" ❯ ", "   ")
    return [" Trust this folder?", "", " /work/proj", "",
            *(" " + row for row in textwrap.wrap(LEARN_MORE, width - 1)), "",
            no + "No, exit", yes + "Yes, I trust this folder", "",
            " enter to confirm · esc to cancel"]


@pytest.mark.parametrize("name", NEW_TRUST)
def test_each_new_trust_capture_takes_one_down_or_none(name):
    held = match(CLAUDE_TRUST_DIR, fixture(name), width_of(name))
    assert held.full, held.why
    assert held.option - held.marked == (0 if "on-option" in name else 1)


@pytest.mark.parametrize("name", NEW_TRUST)
def test_the_new_plain_and_colour_captures_give_one_region(name):
    ansi = name.replace(".plain.", ".ansi.")
    assert region(fixture(name), width_of(name)) == region(fixture(ansi), width_of(name))


@pytest.mark.parametrize("width", [120, 80, 60, 40])
@pytest.mark.parametrize("on_option", [False, True])
def test_a_narrow_pane_that_wraps_the_learn_more_line_still_matches(width, on_option):
    rows = new_trust_rows(width, on_option=on_option)
    assert (len(rows) > 10) is (width < len(LEARN_MORE) + 1)
    held = find(SCREENS, dialog(*rows, width=width), width)
    assert held.screen is CLAUDE_TRUST_DIR and held.full, held.why
    assert held.option - held.marked == (0 if on_option else 1)


def test_the_two_wordings_do_not_mix():
    new = new_trust_rows(120)
    old_head = [r.replace("Trust this folder?", "Accessing workspace:") for r in new]
    old_foot = [r.replace("enter to confirm", "Enter to confirm") for r in new]
    for rows in (old_head, old_foot):
        held = match(CLAUDE_TRUST_DIR, dialog(*rows, width=120), 120)
        assert not held.present
        assert held.why.endswith(", of another wording"), held.why


@pytest.mark.parametrize("name", [OLD_TRUST, *NEW_TRUST])
def test_a_conversation_that_quotes_the_trust_screen_does_not_match(name):
    quoted = region(fixture(name), width_of(name))
    box = ["─" * 120, "❯ ", "─" * 120, "  ? for shortcuts"]
    in_reply = ["⏺ The screen read:", *quoted, "", *box]
    in_prompt = ["⏺ Done.", "─" * 120, "❯ It said:", *quoted, "─" * 120,
                 "  ? for shortcuts"]
    for rows in (in_reply, in_prompt):
        assert find(SCREENS, "\n".join([*rows, ""]), 120) is None


# -- the question about an added directory ----------------------------------------------

#: The directory each add-dir capture names, but the first of two, which names OTHER_DIR.
OWN_DIR = "/home/you/.cache/moxi/launcher/scratch/launch-0f1e2d3c-4b5a-4697-8877-665544332211"
OTHER_DIR = "/work/other"
ADD_DIR = [name for name in EXPECTED if "-add-dir-" in name and "-cut-" not in name]
ADD_DIR_OWN = [name for name in ADD_DIR if "-first-of-two-" not in name]
QUESTION = ("This session hasn't worked here before. Is this a directory you created or one "
            "you trust?")
TERMS = ("Claude Code'll be able to read, edit, and execute files here. Your answer holds "
         "for this session.")


def add_dir_rows(*dir_rows: str, width: int = 120, on_option: bool = False) -> list[str]:
    """The question's rows with `dir_rows` where it names the directory, its other text
    wrapped to a pane `width` columns wide."""
    no, yes = ("   ", " ❯ ") if on_option else (" ❯ ", "   ")
    return [" Adding a new directory:", "", *dir_rows, "",
            *(" " + row for row in textwrap.wrap(QUESTION, width - 2)),
            *(" " + row for row in textwrap.wrap(TERMS, width - 2)), "", " Learn more", "",
            no + "No, start without it", yes + "Yes, add it", "",
            " enter to confirm · esc to exit"]


def wrapped(path: str, width: int) -> list[str]:
    """`path` as Claude Code draws it in a pane `width` columns wide: one column in, and
    broken at the last column but one."""
    step = width - 2
    return [" " + path[i:i + step] for i in range(0, len(path), step)]


def own_match(*dir_rows: str, width: int = 120, own: tuple[str, ...] = (OWN_DIR,), **kw):
    rows = add_dir_rows(*dir_rows, width=width)
    return match(CLAUDE_ADD_DIR.for_dir(*own), dialog(*rows, width=width), width, **kw)


@pytest.mark.parametrize("name", ADD_DIR_OWN)
def test_each_add_dir_capture_fully_matches_for_own_dir_alone(name):
    text, width = fixture(name), width_of(name)
    held = match(CLAUDE_ADD_DIR.for_dir(OWN_DIR), text, width)
    assert held.full and held.names_own is True, held.why
    assert held.option - held.marked == (0 if "on-option" in name else 1)
    for other in (OTHER_DIR, OWN_DIR[:-1], OWN_DIR + "0", OWN_DIR + "/", OWN_DIR.upper()):
        held = match(CLAUDE_ADD_DIR.for_dir(other), text, width)
        assert held.present and not held.full and held.names_own is False, other
        assert OWN_DIR in held.why


@pytest.mark.parametrize("kind", ["plain", "ansi"])
def test_two_added_dirs_are_asked_about_one_screen_each(kind):
    first, second = (fixture(f"claude-2.1.357-add-dir-{which}-of-two-120x40.{kind}.txt")
                     for which in ("first", "second"))
    held = match(CLAUDE_ADD_DIR.for_dir(OWN_DIR), first, 120)
    assert held.present and held.names_own is False and repr(OTHER_DIR) in held.why
    assert OWN_DIR not in first and OTHER_DIR not in second
    assert match(CLAUDE_ADD_DIR.for_dir(OWN_DIR), second, 120).full


@pytest.mark.parametrize("name", [name for name in ADD_DIR if ".plain." in name])
def test_the_add_dir_plain_and_colour_captures_give_one_region(name):
    ansi = name.replace(".plain.", ".ansi.")
    assert region(fixture(name), width_of(name)) == region(fixture(ansi), width_of(name))


def test_the_unbound_add_dir_screen_is_read_and_never_fully_matches():
    held = match(CLAUDE_ADD_DIR, dialog(*add_dir_rows(" " + OWN_DIR), width=120), 120)
    assert held.present and not held.full and held.names_own is None
    assert held.why == (f"it names {OWN_DIR!r}, and was given no directory to be answered "
                        "for")


@pytest.mark.parametrize("width", [120, 80, 70, 60, 50, 41])
def test_a_wrapped_own_dir_is_put_together_from_its_rows(width):
    rows = wrapped(OWN_DIR, width)
    assert (len(rows) > 1) is (width < len(OWN_DIR) + 2)
    assert own_match(*rows, width=width).full


@pytest.mark.parametrize("dir_rows", [
    [" " + OTHER_DIR],
    [" " + OWN_DIR, " " + OTHER_DIR],
    [" " + OTHER_DIR, " " + OWN_DIR],
    [" " + OWN_DIR, "", " " + OTHER_DIR],
    [" " + OWN_DIR, " " + OWN_DIR],
    [" " + OWN_DIR + ", " + OTHER_DIR],
    [" " + OWN_DIR + " and 1 more"],
    [" - " + OWN_DIR],
    [" " + OWN_DIR[:60] + "…"],
    [" …" + OWN_DIR[30:]],
    [" ~" + OWN_DIR[len("/home/you"):]],
    [" " + OWN_DIR + "-2"],
    [" " + OWN_DIR + "/skills"],
    [" " + OWN_DIR.replace("0f1e2d3c", "0f1e2d3d")],
    [" " + OWN_DIR.rsplit("/", 1)[0]],
    # Broken before the pane's edge, so the rows may be two names.
    [" " + OWN_DIR[:40], " " + OWN_DIR[40:]],
    [],
], ids=lambda rows: " | ".join(rows)[:60] or "none")
def test_any_other_name_is_not_own_dir(dir_rows):
    held = own_match(*dir_rows)
    assert held.present and not held.full and held.names_own is False
    assert "not exactly the directory it may be answered for" in held.why


@pytest.mark.parametrize("change", [
    lambda rows: [*rows[:-1], rows[-1][:-1]],                  # its end cut away
    lambda rows: rows[:-1],                                    # its last row cut away
    lambda rows: rows[1:],                                     # its first row cut away
    lambda rows: [rows[0], "", *rows[1:]],                     # a blank row inside it
    lambda rows: [*rows, " more"],                             # a row left over
    lambda rows: [rows[0][:-1], *rows[1:]],                    # a character missing
], ids=["end", "last-row", "first-row", "blank", "left-over", "character"])
def test_a_wrapped_name_that_is_not_whole_is_not_own_dir(change):
    held = own_match(*change(wrapped(OWN_DIR, 60)), width=60)
    assert held.present and not held.full and held.names_own is False


def test_a_row_that_starts_as_a_path_is_a_name_of_its_own():
    """A name broken right before a `/` reads the same as two directories, the first
    filling its row, so it is not read for sure."""
    rows = wrapped(OWN_DIR, 40)
    assert rows[1].startswith(" /launch-")
    held = own_match(*rows, width=40)
    assert held.present and held.names_own is False


def test_a_name_with_a_space_at_the_wrap_is_not_read_for_sure():
    spaced = "/home/you/a-cache-folder-with-a-long-name of mine/launch-1"
    head, tail = spaced.split(" ", 1)
    assert own_match(" " + spaced, own=(spaced,)).full
    for width in (len(head) + 2, len(head) + 3):
        held = own_match(" " + head, " " + tail, width=width, own=(spaced,))
        assert held.present and held.names_own is False


def test_a_screen_bound_to_two_spellings_takes_either_and_no_third():
    linked = "/mnt/data/cache/launch-1"
    for shown, full in ((OWN_DIR, True), (linked, True), (OTHER_DIR, False)):
        assert own_match(" " + shown, own=(OWN_DIR, linked)).full is full


def test_copy_mode_is_no_full_match_and_still_says_whether_it_names_own_dir():
    held = own_match(" " + OWN_DIR, in_mode=True)
    assert not held.full and held.names_own is True and "copy mode" in held.why


@pytest.mark.parametrize("name", ADD_DIR)
def test_a_conversation_that_quotes_the_add_dir_question_does_not_match(name):
    quoted = region(fixture(name), width_of(name))
    box = ["─" * 120, "❯ ", "─" * 120, "  ? for shortcuts"]
    in_reply = ["⏺ The screen read:", *quoted, "", *box]
    in_fence = ["⏺ It is stuck:", "  ```text", *("  " + row for row in quoted), "  ```", *box]
    in_prompt = ["⏺ Done.", "─" * 120, "❯ It said:", *quoted, "─" * 120,
                 "  ? for shortcuts"]
    for rows in (in_reply, in_fence, in_prompt):
        text = "\n".join([*rows, ""])
        assert find([CLAUDE_ADD_DIR.for_dir(OWN_DIR, OTHER_DIR), *SCREENS], text, 120) is None


def test_the_add_dir_question_and_the_other_claude_screens_never_match_each_other():
    for name in EXPECTED:
        text, width = fixture(name), width_of(name)
        assert match(CLAUDE_ADD_DIR, text, width).present is (name in ADD_DIR), name
        if name in ADD_DIR:
            assert not any(match(screen, text, width).present for screen in SCREENS
                           if screen is not CLAUDE_ADD_DIR), name


def test_only_a_screen_with_named_dir_is_bound():
    bound = CLAUDE_ADD_DIR.for_dir(OWN_DIR)
    assert bound != CLAUDE_ADD_DIR and bound.name == CLAUDE_ADD_DIR.name
    assert bound == CLAUDE_ADD_DIR.for_dir(OWN_DIR) and CLAUDE_ADD_DIR.own_dirs == ()
    assert bound.to_json()["own_dirs"] == [OWN_DIR]
    assert bound.to_json()["named_dir"] == {"after": "Adding a new directory:",
                                            "before": "This session hasn't worked"}
    assert CLAUDE_TRUST_DIR.to_json()["named_dir"] is None
    assert CLAUDE_ADD_DIR.for_dir(r"C:\Users\you\launch-1").own_dirs
    with pytest.raises(ValueError, match="names a directory"):
        CLAUDE_TRUST_DIR.for_dir(OWN_DIR)
    with pytest.raises(ValueError, match="takes the directory's path"):
        CLAUDE_ADD_DIR.for_dir()
    for bad in ("", "launch-1"):
        with pytest.raises(ValueError, match="absolute"):
            CLAUDE_ADD_DIR.for_dir(bad)


def test_the_trust_screen_keeps_its_older_phrases_first_in_its_json():
    found = CLAUDE_TRUST_DIR.to_json()
    assert found["phrases"] == ["Accessing workspace:", "Enter to confirm"]
    assert found["other_phrases"] == [["Trust this folder?", "enter to confirm"]]
    assert CLAUDE_DEV_CHANNELS.to_json()["other_phrases"] == []


def test_a_screen_with_another_wording_needs_each_set_whole():
    with pytest.raises(ValueError, match="phrases"):
        Screen(name="X", phrases=("a",), option="b", move=True, then=screens.GONE,
               other_phrases=((),))


EXIT_ROWS = ("  Background work is running", "", "  The following will stop when you exit:",
             "", "  shell · sleep 600", "  monitor · tail -f log", "",
             "  ❯ 1. Exit and stop tasks", "    2. Move to background and exit",
             "    3. Stay", "", "  Enter to confirm · Esc to cancel")


def test_exit_dialog_items_of_allowed_kinds():
    assert match(CLAUDE_EXIT_DIALOG, dialog(*EXIT_ROWS, width=50), 50).full


@pytest.mark.parametrize("row", ["  subagent · Run it", "  sleep 600", "  shells · x",
                                 "  scheduled · x", "  scheduled tasks · x"])
def test_exit_dialog_item_of_another_kind_is_not_a_full_match(row):
    rows = list(EXIT_ROWS)
    rows[5] = row
    held = match(CLAUDE_EXIT_DIALOG, dialog(*rows, width=50), 50)
    assert held.present and not held.full and "the item row" in held.why


SCHEDULED = "claude-exit-scheduled-task-120.plain.txt"


def test_exit_dialog_with_a_scheduled_task_is_a_full_match_on_its_first_option():
    held = match(CLAUDE_EXIT_DIALOG, dialog(*fixture(SCHEDULED).split("\n"), width=120),
                 120)
    assert held.full, held.why
    assert held.marked == held.option
    assert held.rows[held.marked].strip() == "❯ 1. Exit and stop tasks"


def test_exit_dialog_with_an_unknown_kind_beside_a_scheduled_task_is_not_a_full_match():
    rows = fixture(SCHEDULED).split("\n")
    assert rows[4].startswith("  scheduled task · ")
    replaced = [*rows[:4], "  subagent · Run the hourly sweep", *rows[5:]]
    added = [*rows[:5], "  subagent · Run the hourly sweep", *rows[5:]]
    for listed in (replaced, added):
        held = match(CLAUDE_EXIT_DIALOG, dialog(*listed, width=120), 120)
        assert held.present and not held.full
        assert held.why.startswith("the item row 'subagent")


WRAPPED = "claude-2.1.346-exit-scheduled-task-wrapped-80.plain.txt"
KINDS = "shell, monitor, scheduled task"


def test_the_wrapped_exit_table_is_a_full_match_on_its_first_option():
    found = fixture(WRAPPED).split("\n")
    assert found[4].startswith("  scheduled     · ") and found[5].startswith("  task   ")
    held = match(CLAUDE_EXIT_DIALOG, fixture(WRAPPED), 80)
    assert held.full, held.why
    assert held.marked == held.option
    assert held.rows[held.marked].strip() == "❯ 1. Exit and stop tasks"


def test_the_same_table_unwrapped_is_a_full_match():
    found = fixture(WRAPPED).split("\n")
    text = found[4].split(" · ", 1)[1] + " " + found[5].strip().split(None, 1)[1]
    unwrapped = [*found[:4], f"  scheduled task · {text}", *found[6:]]
    held = match(CLAUDE_EXIT_DIALOG, "\n".join(unwrapped), 80)
    assert held.full, held.why


def test_a_wrapped_kind_the_table_does_not_know_is_not_a_full_match():
    found = fixture(WRAPPED).split("\n")
    agent = [*found[:5], found[5].replace("task ", "agent", 1), *found[6:]]
    assert agent[5].startswith("  agent        ")
    held = match(CLAUDE_EXIT_DIALOG, "\n".join(agent), 80)
    assert held.present and not held.full
    assert held.why == (f"the item row {found[4].strip()!r} (read as 'scheduled agent' "
                        f"over 2 rows) is not of the kinds {KINDS}")


def test_a_wrapped_row_holding_a_separator_in_its_text_is_still_a_wrap():
    found = fixture(WRAPPED).split("\n")
    wrapped = [*found[:5], "  task         ones · w…", *found[6:]]
    held = match(CLAUDE_EXIT_DIALOG, "\n".join(wrapped), 80)
    assert held.full, held.why


def test_a_wrapped_text_cell_holding_a_separator_in_a_narrow_pane_is_still_a_wrap():
    rows = ("  Background work is running", "", "  The following will stop when you exit:",
            "", "  scheduled     · runs once in", "  task         3h · check the",
            "               open ones", "", "  ❯ 1. Exit and stop tasks",
            "    2. Move to background and exit", "    3. Stay", "",
            "  Enter to confirm · Esc to cancel")
    held = match(CLAUDE_EXIT_DIALOG, dialog(*rows, width=36), 36)
    assert held.full, held.why


def test_a_wrapped_shell_whose_text_holds_a_separator_is_still_a_wrap():
    rows = list(EXIT_ROWS)
    rows[4] = "  shell         · echo a · b and"
    rows[5] = "               c · d"
    held = match(CLAUDE_EXIT_DIALOG, dialog(*rows, width=50), 50)
    assert held.full, held.why


def test_a_new_unpadded_item_after_a_padded_one_is_not_a_wrap():
    rows = list(EXIT_ROWS)
    rows[4] = "  shell         · sleep 600"
    rows[5] = "  subagent · Run it"
    held = match(CLAUDE_EXIT_DIALOG, dialog(*rows, width=50), 50)
    assert held.present and not held.full
    assert held.why.startswith("the item row 'subagent")


def test_a_new_item_with_a_longer_kind_is_not_a_wrap_of_a_short_one():
    rows = list(EXIT_ROWS)
    rows[5] = "  scheduled agent · Run it"
    held = match(CLAUDE_EXIT_DIALOG, dialog(*rows, width=50), 50)
    assert held.present and not held.full
    assert held.why == f"the item row 'scheduled agent · Run it' is not of the kinds {KINDS}"


def test_a_wrapped_unknown_kind_whose_text_holds_a_separator_keeps_its_kind():
    found = fixture(WRAPPED).split("\n")
    agent = [*found[:5], "  agent        ones · w…", *found[6:]]
    held = match(CLAUDE_EXIT_DIALOG, "\n".join(agent), 80)
    assert held.present and not held.full
    assert held.why == (f"the item row {found[4].strip()!r} (read as 'scheduled agent' "
                        f"over 2 rows) is not of the kinds {KINDS}")


def test_a_row_with_no_separator_after_an_item_wraps_that_item():
    rows = list(EXIT_ROWS)
    rows[5] = "  sleep 600"
    held = match(CLAUDE_EXIT_DIALOG, dialog(*rows, width=50), 50)
    assert held.present and not held.full
    assert held.why == ("the item row 'shell · sleep 600' (read as 'shell sleep' over 2 rows) "
                        f"is not of the kinds {KINDS}")


def test_a_row_with_no_separator_before_any_item_is_not_an_item():
    rows = list(EXIT_ROWS)
    rows[4] = "  sleep 600"
    held = match(CLAUDE_EXIT_DIALOG, dialog(*rows, width=50), 50)
    assert held.present and not held.full
    assert held.why == f"the item row 'sleep 600' is not of the kinds {KINDS}"


def test_a_row_with_no_separator_after_a_blank_row_is_not_an_item():
    rows = [*EXIT_ROWS[:6], "", "  task", *EXIT_ROWS[6:]]
    held = match(CLAUDE_EXIT_DIALOG, dialog(*rows, width=50), 50)
    assert held.present and not held.full
    assert held.why == f"the item row 'task' is not of the kinds {KINDS}"


def test_an_unknown_kind_of_one_row_keeps_its_why():
    rows = list(EXIT_ROWS)
    rows[5] = "  scheduled · x"
    held = match(CLAUDE_EXIT_DIALOG, dialog(*rows, width=50), 50)
    assert held.why == f"the item row 'scheduled · x' is not of the kinds {KINDS}"


LIVE = "claude-2.1.340-exit-scheduled-task-200x50.plain.txt"


def test_the_2_1_340_exit_capture_has_no_dash_rule_and_matches_below_its_top_rule():
    text = fixture(LIVE)
    assert "─" not in text
    found = text.split("\n")
    assert found[39] == "▔" * 200
    held = match(CLAUDE_EXIT_DIALOG, text, 200)
    assert held.full, held.why
    assert held.rows[0] == "  Background work is running"
    assert held.marked == held.option
    assert held.rows[held.marked].strip() == "❯ 1. Exit and stop tasks"


def test_a_top_rule_narrower_than_the_pane_is_not_full_width():
    text = fixture(LIVE)
    assert region(text, 201) is None
    assert find(SCREENS, text, 201) is None


def top_ruled(*rows: str, width: int = 40) -> str:
    return "\n".join(["some history", "▔" * width, *rows, ""])


def test_a_top_rule_holds_the_region_as_a_dash_rule_does():
    assert region(top_ruled(*EXIT_ROWS, width=50), 50) == region(dialog(*EXIT_ROWS, width=50),
                                                                  50)
    assert match(CLAUDE_EXIT_DIALOG, top_ruled(*EXIT_ROWS, width=50), 50).full


def test_the_last_rule_of_either_kind_starts_the_region():
    under_dash = "\n".join(["▔" * 40, "  old", "─" * 40, *TRUST_ROWS, ""])
    under_top = "\n".join(["─" * 40, "  old", "▔" * 40, *TRUST_ROWS, ""])
    for text in (under_dash, under_top):
        assert region(text, 40)[0] == TRUST_ROWS[0]
        assert match(CLAUDE_TRUST_DIR, text, 40).full


def test_a_row_of_both_rule_characters_is_not_a_rule():
    assert region("\n".join(["─▔" * 20, *TRUST_ROWS, ""]), 40) is None


@pytest.mark.parametrize("row", ["  subagent · Run it", "  sleep 600", "  shells · x",
                                 "  scheduled · x", "  scheduled tasks · x"])
def test_exit_dialog_below_a_top_rule_with_another_kind_is_not_a_full_match(row):
    rows = list(EXIT_ROWS)
    rows[5] = row
    held = match(CLAUDE_EXIT_DIALOG, top_ruled(*rows, width=50), 50)
    assert held.present and not held.full and "the item row" in held.why


def test_the_2_1_340_exit_capture_with_a_subagent_listed_is_not_a_full_match():
    found = fixture(LIVE).split("\n")
    assert found[43].startswith("  scheduled task · ")
    replaced = [*found[:43], "  subagent · noop", *found[44:]]
    added = [*found[:44], "  subagent · noop", *found[44:]]
    for listed in (replaced, added):
        held = match(CLAUDE_EXIT_DIALOG, "\n".join(listed), 200)
        assert held.present and not held.full
        assert held.why.startswith("the item row 'subagent")


def test_the_index_is_dropped_from_an_option_row():
    assert bare("  ❯ 1. Exit and stop tasks") == "Exit and stop tasks"
    assert bare("    12. Stay") == "Stay"
    assert bare(" ❯ No, exit") == "No, exit"


def test_the_screen_shapes():
    assert CLAUDE_EXIT_DIALOG.move is False and CLAUDE_EXIT_DIALOG.then == "ended"
    assert CLAUDE_EXIT_DIALOG.items == Items("will stop when you exit",
                                             ("shell", "monitor", "scheduled task"))
    assert CLAUDE_TRUST_DIR.move and CLAUDE_TRUST_DIR.then == "gone"
    assert CLAUDE_DEV_CHANNELS.move and CLAUDE_DEV_CHANNELS.then == "gone"
    assert CLAUDE_BYPASS_WARNING.move and CLAUDE_BYPASS_WARNING.then == "gone"
    assert CLAUDE_BYPASS_WARNING.option == "Yes, I accept"
    assert AGY_TRUST_DIR.move and AGY_TRUST_DIR.then == "gone"
    assert AGY_TRUST_DIR.marker == ">" and not AGY_TRUST_DIR.ruled
    assert AGY_FILE_ACCESS.move and AGY_FILE_ACCESS.then == "gone"
    assert AGY_FILE_ACCESS.marker == ">" and AGY_FILE_ACCESS.ruled
    assert not AGY_FILE_ACCESS.answerable
    assert AGY_QUOTA.move is False and AGY_QUOTA.then == "gone"
    assert AGY_QUOTA.marker == ">" and not AGY_QUOTA.ruled
    assert AGY_QUOTA.foot and not AGY_CARD.foot and not AGY_FILE_ACCESS.foot
    assert not AGY_QUOTA.answerable and AGY_QUOTA.option is None
    assert AGY_CARD.move and AGY_CARD.then == "gone"
    assert AGY_CARD.marker == ">" and AGY_CARD.ruled and AGY_CARD.card
    assert not AGY_CARD.answerable
    assert {s.marker for s in SCREENS} == {">", "❯"}


def test_the_api_re_exports_the_screens():
    assert api.AGY_CARD is AGY_CARD
    assert api.AGY_FILE_ACCESS is AGY_FILE_ACCESS
    assert api.AGY_QUOTA is AGY_QUOTA
    assert api.AGY_TRUST_DIR is AGY_TRUST_DIR
    assert api.CLAUDE_ADD_DIR is CLAUDE_ADD_DIR
    assert api.CLAUDE_TRUST_DIR is CLAUDE_TRUST_DIR
    assert api.CLAUDE_DEV_CHANNELS is CLAUDE_DEV_CHANNELS
    assert api.CLAUDE_EXIT_DIALOG is CLAUDE_EXIT_DIALOG
    assert api.CLAUDE_BYPASS_WARNING is CLAUDE_BYPASS_WARNING
    assert api.Screen is Screen
    assert api.CLAUDE_THEME_PICKER is CLAUDE_THEME_PICKER
    assert api.CLAUDE_WELCOME is CLAUDE_WELCOME
    assert api.CLAUDE_CHROME_DIALOG is CLAUDE_CHROME_DIALOG


def test_a_screen_checks_its_then():
    with pytest.raises(ValueError):
        Screen("X", ("a",), "b", move=False, then="maybe")
    with pytest.raises(ValueError):
        Screen("X", (), "b", move=False, then="gone")
    with pytest.raises(ValueError, match="card screen is read, never answered"):
        Screen("X", ("a",), "b", move=False, then="gone", card=True)
    with pytest.raises(ValueError, match="foot screen is read, never answered"):
        Screen("X", ("a",), "b", move=False, then="gone", foot=True)


def test_the_first_present_screen_is_returned():
    text = fixture("claude-2.1.314-trust-120x40.plain.txt")
    assert find([CLAUDE_DEV_CHANNELS, CLAUDE_TRUST_DIR], text, 120).screen \
        is CLAUDE_TRUST_DIR
    assert find([CLAUDE_DEV_CHANNELS], text, 120) is None
    assert screens.find([], text, 120) is None
