"""The keep-sorted check over this package: marked lists stay sorted, one entry per line,
and the README's headings carry no number."""

from pathlib import Path

from moxi_dev import keep_sorted

ROOT = Path(__file__).resolve().parents[1]


def test_marked_lists_stay_sorted():
    assert [str(hit) for hit in keep_sorted.check(ROOT)] == []


def test_the_words_api_list_is_guarded():
    source = (ROOT / "src" / "moxi" / "words.py").read_text(encoding="utf-8")
    assert "__all__ = [\n    # keep-sorted start\n" in source
