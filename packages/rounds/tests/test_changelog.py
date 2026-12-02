"""The unreleased notes say what this version does."""

from pathlib import Path

_CHANGELOG = Path(__file__).parents[1] / "CHANGELOG.md"


def test_the_unreleased_summary_does_not_count_rulings_to_read_back():
    text = _CHANGELOG.read_text(encoding="utf-8")
    unreleased = text.split("## 0.1.5", 1)[0]
    folded = " ".join(unreleased.split())
    assert "rulings to read back" not in folded
