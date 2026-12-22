"""Every flag whose help speaks of asking has a reason on record before a launch passes it
on. `fixtures/harness-help` holds the options of each installed harness's recorded
`--help`, one option per line, with the version it was read from."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from moxi_launcher import catalog

RECORDED = Path(__file__).parent / "fixtures" / "harness-help"
HARNESSES = ("claude", "codex", "grok", "muse", "opencode")
SPEAKS_OF_ASKING = re.compile(
    r"approv|permission|trust|sandbox|\brules?\b|feature|hook|plugin|agent|instruction|"
    r"setting|tool|\bmcp|config|shell", re.IGNORECASE)
_SPELLED = re.compile(r"-{1,2}[A-Za-z][\w-]*(?:,? -{1,2}[A-Za-z][\w-]*)*")


def recorded(harness: str) -> dict[str, str]:
    """Each flag of the harness's recorded help, with the text of its option."""
    found: dict[str, str] = {}
    files = sorted(RECORDED.glob(f"{harness}*.txt"))
    assert files, harness
    for file in files:
        for line in file.read_text(encoding="utf-8").splitlines()[1:]:
            spelled = _SPELLED.match(line)
            assert spelled is not None, line
            for flag in re.split(r",? ", spelled.group(0)):
                found[flag] = f"{found.get(flag, '')} {line}"
    return found


def reasons(harness: str, flag: str) -> set[str]:
    """Every reason on record for `flag`."""
    named = {name for name, flags in catalog.PASSTHROUGH_REASONS[harness].items()
             if flag in flags}
    if any(flag in (row.flag, *row.aliases, *(one.flag for one in row.modes.values()))
           for row in catalog.load(harness)):
        named.add("row")
    if flag in catalog.POSTURE_FLAGS.get(harness, {}):
        named.add("turns asking off")
    if flag in catalog.HELD_FLAGS.get(harness, {}):
        named.add("held")
    if flag in catalog.UNJUDGED_FLAGS.get(harness, ()):
        named.add("can't tell")
    if catalog.PASSTHROUGH_FLAG_CLASSES[harness].get(flag) == "prompt":
        named.add("prompt")
    return named


@pytest.mark.parametrize("harness", HARNESSES)
def test_every_flag_whose_help_speaks_of_asking_has_a_reason(harness):
    missing = {flag: text for flag, text in recorded(harness).items()
               if SPEAKS_OF_ASKING.search(text) and not reasons(harness, flag) - {"silent"}}
    assert missing == {}


@pytest.mark.parametrize("harness", HARNESSES)
def test_every_flag_the_table_holds_has_one_reason(harness):
    assert catalog._unreasoned(harness) == set()
    table = catalog.PASSTHROUGH_FLAG_CLASSES[harness]
    for name, flags in catalog.PASSTHROUGH_REASONS[harness].items():
        for flag in flags:
            # A flag with a row of its own as well answers `row` beside its one reason.
            assert flag in table and reasons(harness, flag) - {"row"} == {name}, flag


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_flag_without_a_reason_needs_the_launchs_word(harness, monkeypatch):
    table = {**catalog.PASSTHROUGH_FLAG_CLASSES[harness], "--newly-listed": "none"}
    monkeypatch.setitem(catalog.PASSTHROUGH_FLAG_CLASSES, harness, table)
    with pytest.raises(catalog.UnjudgedFlag):
        catalog.refuse_passthrough(harness, ["--newly-listed"])
    catalog.refuse_passthrough(harness, ["--newly-listed"], off_posture=True)


@pytest.mark.parametrize(("harness", "flag"), [
    (harness, flag) for harness, flags in catalog.UNJUDGED_FLAGS.items()
    for flag in sorted(flags)])
def test_a_flag_moxi_cannot_judge_needs_the_launchs_word(harness, flag):
    words = [flag] if catalog._passthrough_flag_class(harness, flag) == "none" else [
        f"{flag}=x"]
    with pytest.raises(catalog.UnjudgedFlag):
        catalog.refuse_passthrough(harness, words)
    collected: list = []
    catalog.refuse_passthrough(harness, words, off_posture=True, unjudged=collected)
    assert collected == [(flag, "unknown to Moxi")]


def test_the_flags_nobody_has_shown_harmless_are_named():
    assert {"--restricted", "--safe-mode", "--setting-sources", "--print", "-p"} <= (
        catalog.UNJUDGED_FLAGS["claude"])
    assert {"--trust", "--ignore-user-config"} <= catalog.UNJUDGED_FLAGS["codex"]
    assert "--search" not in catalog.UNJUDGED_FLAGS["codex"]
    assert "--tools" in catalog.UNJUDGED_FLAGS["grok"]
    assert "--enable-shell-tool" in catalog.UNJUDGED_FLAGS["muse"]


def test_the_codex_search_row_needs_no_launch_word(tmp_path):
    from moxi_launcher import presets

    asked = {"harness": "codex", "search": True}
    got = presets.resolve(presets.Request(typed=asked), available=lambda name: False)
    assert got.values["search"] is True and not got.off_posture
    file = tmp_path / "presets.toml"
    file.write_text('[seat.s]\nharness = "codex"\nsearch = true\n', encoding="utf-8")
    got = presets.resolve(presets.Request(seat="s"), presets=presets.read(file),
                          available=lambda name: False)
    assert got.values["search"] is True and not got.off_posture


def test_the_codex_search_flag_passed_on_needs_no_launch_word():
    collected: list = []
    catalog.refuse_passthrough("codex", ["--search"], unjudged=collected)
    assert collected == []
    assert reasons("codex", "--search") == {"tried", "row"}


def test_the_codex_profile_row_still_needs_the_launchs_word():
    from moxi_launcher import presets

    asked = {"harness": "codex", "profile": "x"}
    with pytest.raises(presets.OffPosture):
        presets.resolve(presets.Request(typed=asked), available=lambda name: False)
