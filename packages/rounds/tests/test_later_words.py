"""The advisory put-off work lines in folds and verdicts."""

import pytest

import test_fold as folds
import test_verdict as verdicts
from moxi_rounds import later_words
from moxi_rounds.cli import main
from test_fold import round_dir_fixture  # noqa: F401 -- fixture


@pytest.mark.parametrize("words", ["a later round", "a later stage", "a later build",
                                   "a later fold", "the next fold", "left for later",
                                   "a follow-up round", "a follow-up stage", "a follow-up build"])
def test_the_words_are_seen_in_prose(tmp_path, words):
    report = tmp_path / "read.md"
    report.write_text(f"# Findings\n\nKeep it for {words}.\n", encoding="utf-8")
    notes = later_words.notes(report, "proj-a")
    assert notes[1] == f"  {report}:3: {words}"
    assert "moxi rounds later add proj-a" in notes[2]
    assert "small-fix list" in notes[3] and "moxi rounds fix add proj-a" in notes[3]


@pytest.mark.parametrize("record", ["D4", "B7", "Q3", "N2", "C5", "S9"])
def test_an_id_anywhere_in_the_same_paragraph_is_enough(tmp_path, record):
    report = tmp_path / "read.md"
    report.write_text(f"Keep this for a later round.\nThe record is `{record}`.\n", encoding="utf-8")
    assert later_words.notes(report, "proj-a") == []


def test_quotes_code_and_a_sixth_place_are_skipped(tmp_path):
    report = tmp_path / "read.md"
    report.write_text("# Findings\n\n> a later stage\nleft for later\n\n"
                      "```text\na later stage\n```\n\n"
                      "~~~\na later stage\n~~~~\n\n"
                      "    a later build\n\n"
                      "One.\nA later\nround.\n\n"
                      + "Next. A follow-up build.\n\n" * 5, encoding="utf-8")
    places = later_words.notes(report, "proj-a")[1:-2]
    assert len(places) == 5
    assert places[0] == f"  {report}:17: A later round"
    assert all("a later stage" not in place for place in places)


def test_unreadable_files_leave_the_command_alone(tmp_path):
    report = tmp_path / "read.md"
    assert later_words.notes(report, "proj-a") == []
    report.write_bytes(b"\xff")
    assert later_words.notes(report, "proj-a") == []


def test_fold_points_out_only_new_paragraphs_and_still_freezes(round_dir, capsys):
    old = "That can go in a later stage."
    folds.design(round_dir, prose=f"{old}\n\nOther work is here.")
    folds.fold()
    new = "The cleanup goes in a later round."
    folds.design(round_dir, prose=f"Other work is here.\n\n{new}\n\n{old}")
    assert main(["fold", folds.ROUND, "--as", "scout"]) == 0
    got = capsys.readouterr()
    assert "as v2" in got.out
    line = folds.line_with(round_dir, new)
    assert f"design-v2.md:{line}: a later round" in got.err
    assert "a later stage" not in got.err


def test_verdict_records_the_report_and_points_out_its_unlisted_work(round_dir, capsys):
    verdicts.fold(round_dir)
    report = verdicts.report(round_dir, prose="This is left for later.")
    assert main(["verdict", verdicts.ROUND, str(report), "--as", "critic"]) == 0
    got = capsys.readouterr()
    assert "publishable" in got.out
    assert f"{report}:3: left for later" in got.err
