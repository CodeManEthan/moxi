"""The unreleased notes say what this version does."""

import re
from pathlib import Path

_CHANGELOG = Path(__file__).parents[1] / "CHANGELOG.md"
#: A dated version heading, `## 0.1.3 (2026-11-23)`: the newest one ends the notes.
_DATED = re.compile(r"^## \S+ \(\d{4}-\d{2}-\d{2}\)[ \t]*$", re.MULTILINE)
#: A version heading: the stacked ones above the newest dated heading, before the sweep.
_VERSION = re.compile(r"^## \d[^\n]*\n", re.MULTILINE)


def unreleased_notes(text: str) -> str:
    """The text above the newest dated heading, the unreleased notes whether they sit
    under `## Unreleased` or under stacked undated version headings."""
    match = _DATED.search(text)
    return text if match is None else text[:match.start()]


def folded(text: str) -> str:
    """`text` with its headings out and its white space joined, for comparing notes."""
    text = _VERSION.sub("", text).replace("## Unreleased\n", "")
    return " ".join(text.split())


def test_the_unreleased_summary_does_not_count_rulings_to_read_back():
    unreleased = unreleased_notes(_CHANGELOG.read_text(encoding="utf-8"))
    assert "rulings to read back" not in folded(unreleased)


def test_the_notes_are_the_same_before_and_after_the_sweep():
    unswept = ("# Changelog\n\n## 0.1.6 (unreleased)\n\n- six\n\n"
               "## 0.1.5 (unreleased)\n\n- five\n\n## 0.1.4 (2026-11-23)\n\n- four\n")
    swept = ("# Changelog\n\n## Unreleased\n\n- six\n\n- five\n\n"
             "## 0.1.4 (2026-11-23)\n\n- four\n")
    assert folded(unreleased_notes(unswept)) == folded(unreleased_notes(swept))
    assert folded(unreleased_notes(swept)) == "# Changelog - six - five"
