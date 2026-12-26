"""`moxi-dev settle-changelogs`: a build's CHANGELOG lines in a merge over a release stay
under `## Unreleased`, whichever side is checked out, and everything else is as git
merged it. Each test merges two real branches of a small workspace."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_release import (add_line, commit, edit, git, landing, on_main,  # noqa: F401 -- fixtures
                          placed, release_alpha, release_alpha_with_bump, ws)

from moxi_dev import cli, settle_changelogs

LOG = "packages/alpha/CHANGELOG.md"
RELEASED = "## 0.2.1 (2026-02-01)\n\n- landed\n\n## 0.2.0 (2026-01-01)\n\n- The first release.\n"


def rev(root: Path, name: str = "HEAD") -> str:
    return git(root, "rev-parse", name).strip()


def merge(root: Path, monkeypatch, *, into: str = "main") -> tuple[int, str]:
    """`build` and main merged with `into` checked out, stopped before the commit, and
    the command run over it: its exit code and alpha's CHANGELOG."""
    target, tip = rev(root, "main"), rev(root, "build")
    git(root, "checkout", "-q", into)
    git(root, "merge", "--no-ff", "--no-commit", "build" if into == "main" else "main")
    monkeypatch.chdir(root)
    code = cli.main(["settle-changelogs", "--target", target, "--tip", tip])
    return code, (root / LOG).read_text()


@pytest.mark.parametrize("into", ["main", "build"])
def test_a_builds_line_stays_unreleased_over_a_release(ws, landing, monkeypatch, capsys,
                                                       into):
    target = on_main(ws, release_alpha_with_bump)
    add_line(ws, "- built,\n  told in two lines")
    commit(ws)
    git(ws, "checkout", "-q", "main")
    git(ws, "merge", "-q", "--no-ff", "--no-commit", "build")
    # What the command is for: git's own merge puts the line under the release.
    assert placed(ws, target, target) != []
    git(ws, "merge", "--abort")
    code, text = merge(ws, monkeypatch, into=into)
    assert code == 0
    assert text == ("# Changelog\n\n## Unreleased\n\n- built,\n  told in two lines\n\n"
                    + RELEASED)
    assert LOG in capsys.readouterr().out
    assert placed(ws, target, target) == []


def test_the_targets_unreleased_lines_stay_and_the_builds_stand_above_them(
        ws, landing, monkeypatch):
    def release_and_more(root):
        release_alpha_with_bump(root)
        add_line(root, "- after the release\n")

    on_main(ws, release_and_more)
    add_line(ws, "- second")
    add_line(ws, "- first")
    commit(ws)
    assert merge(ws, monkeypatch) == (
        0, "# Changelog\n\n## Unreleased\n\n- first\n- second\n- after the release\n\n"
        + RELEASED)


def test_with_no_release_on_the_target_gits_merge_stands(ws, landing, monkeypatch, capsys):
    on_main(ws, lambda root: add_line(root, "- theirs"))
    add_line(ws, "- built")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0 and capsys.readouterr().out == ""
    assert text == git(ws, "show", f":{LOG}")
    assert "- built" in text and "- theirs" in text


def test_a_line_the_build_writes_under_a_released_version_is_left_for_the_check(
        ws, landing, monkeypatch):
    target = on_main(ws, release_alpha_with_bump)
    edit(ws / LOG, "## 0.2.0 (2026-01-01)\n\n", "## 0.2.0 (2026-01-01)\n\n- a wrong place\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0 and text == git(ws, "show", f":{LOG}")
    [said] = placed(ws, target, target)
    assert "the line '- a wrong place' lands under ## 0.2.0 (2026-01-01)" in said


def test_a_wrong_line_beside_a_right_one_is_still_refused(ws, landing, monkeypatch):
    target = on_main(ws, release_alpha_with_bump)
    edit(ws / LOG, "## 0.2.0 (2026-01-01)\n\n", "## 0.2.0 (2026-01-01)\n\n- a wrong place\n")
    add_line(ws, "- built")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text.startswith("# Changelog\n\n## Unreleased\n\n- built\n\n## 0.2.1 ")
    assert text.count("- built") == text.count("- a wrong place") == 1
    [said] = placed(ws, target, target)
    assert "- a wrong place" in said


@pytest.mark.parametrize("more", [False, True], ids=["alone", "beside a new line"])
def test_a_released_line_the_build_rewords_is_reworded_where_it_stands(
        ws, landing, monkeypatch, more):
    edit(ws / LOG, "- landed\n", "- a long entry that landed before the build began\n")
    commit(ws)
    git(ws, "branch", "-f", "main", "build")
    target = on_main(ws, release_alpha_with_bump)
    edit(ws / LOG, "landed before the build began", "landed before this build began")
    if more:
        add_line(ws, "- built")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == ("# Changelog\n\n## Unreleased\n\n" + "- built\n\n" * more
                    + RELEASED.replace("- landed", "- a long entry that landed before this "
                                                   "build began"))
    assert placed(ws, target, target) == []


def test_a_line_both_sides_reword_keeps_both_wordings_the_builds_unreleased(ws, landing, monkeypatch):
    edit(ws / LOG, "- landed\n", "- a long entry that landed before the build began\n")
    commit(ws)
    git(ws, "branch", "-f", "main", "build")

    def reword_and_release(root):
        edit(root / LOG, "a long entry", "a very long entry")
        release_alpha_with_bump(root)

    target = on_main(ws, reword_and_release)
    edit(ws / LOG, "landed before the build began", "landed before this build began")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == (
        "# Changelog\n\n## Unreleased\n\n- a long entry that landed before this build began\n\n"
        + RELEASED.replace("- landed", "- a very long entry that landed before the build began"))
    assert placed(ws, target, target) == []


def test_a_line_the_build_moves_up_from_a_version_is_unreleased(ws, landing, monkeypatch):
    # The mend of a line that landed under a version, made in a build of its own.
    edit(ws / LOG, "- The first release.\n", "- misplaced\n- The first release.\n")
    commit(ws)
    git(ws, "branch", "-f", "main", "build")
    target = on_main(ws, release_alpha_with_bump)
    edit(ws / LOG, "- misplaced\n", "")
    add_line(ws, "- misplaced")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == "# Changelog\n\n## Unreleased\n\n- misplaced\n\n" + RELEASED
    assert placed(ws, target, target) == []


ONE, TWO = "- one entry\n", "- another\n  in two lines\n"


@pytest.mark.parametrize(("build", "unreleased", "released"), [
    pytest.param("- new\n" + ONE + TWO, "- new\n", ONE + TWO, id="put in"),
    pytest.param(ONE + ONE + TWO, ONE, ONE + TWO, id="put in, with the text of an old one"),
    pytest.param(ONE + "- another\n  in 2 lines\n", "", ONE + "- another\n  in 2 lines\n",
                 id="one line of an entry reworded"),
    pytest.param("- nothing like it\n" + TWO, "", "- nothing like it\n" + TWO,
                 id="another in the place of an old one"),
    pytest.param("- new\n- one entry, reworded\n" + TWO, "- new\n",
                 "- one entry, reworded\n" + TWO, id="put in above a reworded one"),
    pytest.param("- another\n  in two rows\n" + ONE, "- another\n  in two rows\n", ONE,
                 id="taken out, and one like it put in elsewhere"),
    pytest.param("- both\n", "", "- both\n", id="two made one"),
    pytest.param(TWO + ONE, "", ONE + TWO, id="moved"),
    pytest.param(TWO, "", TWO, id="the first taken out"),
    pytest.param(ONE, "", ONE, id="the last taken out"),
])
def test_what_a_build_did_is_read_by_place(ws, landing, monkeypatch, build, unreleased,
                                           released):
    edit(ws / LOG, "- landed\n", ONE + TWO)
    commit(ws)
    git(ws, "branch", "-f", "main", "build")
    target = on_main(ws, release_alpha_with_bump)
    edit(ws / LOG, ONE + TWO, build)
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == ("# Changelog\n\n## Unreleased\n\n" + unreleased + "\n" * bool(unreleased)
                    + RELEASED.replace("- landed\n", released or "\n").replace("\n\n\n\n", "\n\n"))
    assert placed(ws, target, target) == []


def test_two_entries_of_one_text_reworded_lose_neither_wording(ws, landing, monkeypatch):
    edit(ws / LOG, "- landed\n", ONE + TWO + ONE)
    commit(ws)
    git(ws, "branch", "-f", "main", "build")

    def drop_one_and_release(root):
        edit(root / LOG, ONE + TWO + ONE, TWO + ONE)
        release_alpha_with_bump(root)

    target = on_main(ws, drop_one_and_release)
    edit(ws / LOG, ONE + TWO + ONE, "- told first\n" + TWO + "- told last\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == ("# Changelog\n\n## Unreleased\n\n- told last\n\n"
                    + RELEASED.replace("- landed\n", TWO + "- told first\n"))
    assert placed(ws, target, target) == []


@pytest.mark.parametrize(("release", "build", "unreleased", "released"), [
    pytest.param("- b\n", "- b\n- a\n- a\n", "- a\n- a\n", "- b\n",
                 id="a second copy, the target has none"),
    pytest.param("- a\n- b\n", "- b\n- a\n- a\n", "- a\n", "- a\n- b\n",
                 id="a second copy, the target has one"),
    pytest.param("- b\n", "- b\n- a\n", "- a\n", "- b\n",
                 id="moved, the target has none"),
    pytest.param("- a\n- b\n- a\n", "- b\n- a\n", "", "- a\n- b\n- a\n",
                 id="moved, the target has two"),
])
def test_an_entry_is_moved_only_while_the_target_holds_it(ws, landing, monkeypatch, release,
                                                          build, unreleased, released):
    edit(ws / LOG, "- landed\n", "- a\n- b\n")
    commit(ws)
    git(ws, "branch", "-f", "main", "build")

    def reword_and_release(root):
        edit(root / LOG, "- a\n- b\n", release)
        release_alpha_with_bump(root)

    target = on_main(ws, reword_and_release)
    edit(ws / LOG, "- a\n- b\n", build)
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == ("# Changelog\n\n## Unreleased\n\n" + unreleased + "\n" * bool(unreleased)
                    + RELEASED.replace("- landed\n", released))
    assert placed(ws, target, target) == []


def test_an_entry_copied_up_from_a_version_that_keeps_it_is_unreleased(ws, landing,
                                                                       monkeypatch):
    # The build's own diff can show the version's heading as what moved, with the kept
    # entry put in under it.
    old = "## 0.2.0 (2026-01-01)\n\n"
    edit(ws / LOG, "- landed\n\n", "")
    edit(ws / LOG, old + "- The first release.\n", old + "- moved\n- copied\n")
    commit(ws)
    git(ws, "branch", "-f", "main", "build")

    target = on_main(ws, release_alpha)
    edit(ws / LOG, old + "- moved\n- copied\n", "- moved\n- copied\n\n" + old + "- copied\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == ("# Changelog\n\n## Unreleased\n\n- moved\n- copied\n\n"
                    "## 0.2.1 (2026-02-01)\n\n- next\n\n" + old + "- copied\n")
    assert placed(ws, target, target) == []


def test_a_builds_lines_settle_alike_beside_another_builds_like_ones(ws, landing,
                                                                     monkeypatch):
    # Another build of the batch is merged first, as the queue does, with a line much like
    # the one this build rewords and the one it adds.
    edit(ws / LOG, "- landed\n", ONE + TWO)
    commit(ws)
    git(ws, "branch", "-f", "main", "build")

    def release_and_another(root):
        release_alpha_with_bump(root)
        add_line(root, "- one entry, retold\n- one entry, new\n")

    target = on_main(ws, release_and_another)
    edit(ws / LOG, ONE, "- one entry, news\n- one entry, told\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == ("# Changelog\n\n## Unreleased\n\n- one entry, news\n- one entry, retold\n"
                    "- one entry, new\n\n"
                    + RELEASED.replace("- landed\n", "- one entry, told\n" + TWO))
    assert placed(ws, target, target) == []


def test_a_line_the_release_dropped_does_not_come_back(ws, landing, monkeypatch):
    def reword_and_release(root):
        edit(root / LOG, "- landed\n", "- told anew\n")
        release_alpha_with_bump(root)

    on_main(ws, reword_and_release)
    add_line(ws, "- built")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text.startswith("# Changelog\n\n## Unreleased\n\n- built\n\n"
                           "## 0.2.1 (2026-02-01)\n\n- told anew\n\n## 0.2.0")
    assert "- landed" not in text


def test_a_line_under_a_heading_of_its_own_keeps_the_heading(ws, landing, monkeypatch):
    def release_and_more(root):
        release_alpha_with_bump(root)
        add_line(root, "- plain\n\n### Fixed\n\n- theirs\n")

    on_main(ws, release_and_more)
    edit(ws / LOG, "- landed\n", "- landed\n\n### Fixed\n\n- ours\n\n### Added\n\n- new\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == ("# Changelog\n\n## Unreleased\n\n- plain\n\n### Fixed\n\n- ours\n"
                    "- theirs\n\n### Added\n\n- new\n\n" + RELEASED)


def test_a_file_with_windows_line_endings_keeps_them(ws, landing, monkeypatch):
    on_main(ws, release_alpha_with_bump)
    add_line(ws, "- built")
    commit(ws)
    target, tip = rev(ws, "main"), rev(ws, "build")
    git(ws, "checkout", "-q", "main")
    git(ws, "merge", "--no-ff", "--no-commit", "build")
    text = (ws / LOG).read_bytes().replace(b"\r\n", b"\n")
    (ws / LOG).write_bytes(text.replace(b"\n", b"\r\n"))
    assert settle_changelogs.settle(ws, target, tip) == [LOG]
    data = (ws / LOG).read_bytes()
    assert data.count(b"\n") == data.count(b"\r\n")
    assert b"## Unreleased\r\n\r\n- built\r\n\r\n## 0.2.1 " in data


def test_a_revision_that_is_not_there_and_unrelated_histories_exit_2(ws, landing,
                                                                     monkeypatch, capsys):
    monkeypatch.chdir(ws)
    assert cli.main(["settle-changelogs", "--target", "0" * 40, "--tip", "HEAD"]) == 2
    assert "names no commit here" in capsys.readouterr().err
    tree = rev(ws, "HEAD^{tree}")
    alone = git(ws, "commit-tree", tree, "-m", "alone").strip()
    assert cli.main(["settle-changelogs", "--target", alone, "--tip", "HEAD"]) == 2
    assert "share no history here" in capsys.readouterr().err


@pytest.mark.parametrize(("drop", "extra"), [
    pytest.param(False, "- ours\n", id="kept entry, with new entry"),
    pytest.param(True, "- ours\n", id="dropped entry, with new entry"),
    pytest.param(False, "", id="kept entry, no new entry"),
    pytest.param(True, "", id="dropped entry, no new entry"),
])
def test_a_heading_added_above_an_existing_entry_stays_out_of_the_release(
        ws, landing, monkeypatch, drop, extra):
    def release_side(root):
        if drop:
            edit(root / LOG, "- landed\n", "- kept\n")
        release_alpha_with_bump(root)

    target = on_main(ws, release_side)
    edit(ws / LOG, "- landed\n", f"### Fixed\n\n{extra}- landed\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    unreleased = f"### Fixed\n\n{extra}\n" if extra else ""
    released = RELEASED.replace("- landed\n", "- kept\n") if drop else RELEASED
    assert text == f"# Changelog\n\n## Unreleased\n\n{unreleased}{released}"
    assert placed(ws, target, target) == []


@pytest.mark.parametrize("with_entry", [False, True], ids=["alone", "beside a new entry"])
def test_an_empty_heading_under_unreleased_is_not_brought(ws, landing, monkeypatch,
                                                          with_entry):
    target = on_main(ws, release_alpha_with_bump)
    added = "### Fixed\n\n- ours\n\n### Empty\n\n" if with_entry else "### Empty\n\n"
    edit(ws / LOG, "- landed\n", f"{added}- landed\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    unreleased = "### Fixed\n\n- ours\n\n" if with_entry else ""
    assert text == f"# Changelog\n\n## Unreleased\n\n{unreleased}{RELEASED}"
    assert placed(ws, target, target) == []


def test_a_heading_changed_under_a_released_version_is_still_merged(ws, landing, monkeypatch):
    edit(ws / LOG, "## 0.2.0 (2026-01-01)\n\n",
         "## 0.2.0 (2026-01-01)\n\n### Old\n\n")
    commit(ws)
    git(ws, "branch", "-f", "main", "build")
    on_main(ws, release_alpha_with_bump)
    edit(ws / LOG, "### Old\n", "### Renamed\n")
    add_line(ws, "- built")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text.startswith("# Changelog\n\n## Unreleased\n\n- built\n\n## 0.2.1 (2026-02-01)\n")
    assert "### Renamed\n" in text.split("## 0.2.0 (2026-01-01)", 1)[1]


def test_new_headings_keep_the_builds_order(ws, landing, monkeypatch):
    target = on_main(ws, release_alpha_with_bump)
    edit(ws / LOG, "- landed\n",
         "- landed\n\n### Added\n\n- a\n\n### Changed\n\n- c\n\n### Fixed\n\n- f\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == ("# Changelog\n\n## Unreleased\n\n### Added\n\n- a\n\n"
                    "### Changed\n\n- c\n\n### Fixed\n\n- f\n\n" + RELEASED)
    assert placed(ws, target, target) == []


def test_an_added_paragraph_keeps_a_blank_line_above_an_existing_bullet(ws, landing,
                                                                        monkeypatch):
    def release_and_more(root):
        release_alpha_with_bump(root)
        add_line(root, "- theirs\n")

    target = on_main(ws, release_and_more)
    add_line(ws, "A standalone paragraph.\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == ("# Changelog\n\n## Unreleased\n\nA standalone paragraph.\n\n- theirs\n\n"
                    + RELEASED)
    assert placed(ws, target, target) == []


@pytest.mark.parametrize("blank", ["   ", "\t"], ids=["spaces", "tab"])
def test_a_whitespace_line_after_unreleased_does_not_overshoot_into_the_release(
        ws, landing, monkeypatch, blank):
    def release_with_blank(root):
        release_alpha_with_bump(root)
        edit(root / LOG, "## Unreleased\n\n", f"## Unreleased\n{blank}\n")

    target = on_main(ws, release_with_blank)
    edit(ws / LOG, "- landed\n", "- landed\n\n### Fixed\n\n- ours\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == ("# Changelog\n\n## Unreleased\n\n### Fixed\n\n- ours\n\n" + RELEASED)
    assert placed(ws, target, target) == []


@pytest.mark.parametrize("pad", ["", "  "], ids=["margin", "two spaces"])
def test_indented_bullets_keep_their_sub_bullets_and_continuations(ws, landing, monkeypatch,
                                                                   pad):
    edit(ws / LOG, "- landed\n", f"{pad}- landed\n")
    commit(ws)
    git(ws, "branch", "-f", "main", "build")
    target = on_main(ws, release_alpha_with_bump)
    entry = f"{pad}- built,\n{pad}  continued on the next line\n{pad}  - a sub-bullet\n"
    edit(ws / LOG, f"{pad}- landed\n", f"{entry}{pad}- landed\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text == (f"# Changelog\n\n## Unreleased\n\n{entry}\n"
                    + RELEASED.replace("- landed\n", f"{pad}- landed\n"))
    assert placed(ws, target, target) == []


def test_an_entry_moved_down_into_a_version_is_refused_when_the_target_dropped_it(
        ws, landing, monkeypatch):
    edit(ws / LOG, "- landed\n", "- a\n- b\n")
    commit(ws)
    git(ws, "branch", "-f", "main", "build")

    def drop_and_release(root):
        edit(root / LOG, "- a\n- b\n", "- b\n")
        release_alpha_with_bump(root)

    target = on_main(ws, drop_and_release)
    edit(ws / LOG, "- a\n- b\n", "- b\n")
    edit(ws / LOG, "- The first release.\n", "- a\n- The first release.\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text.startswith("# Changelog\n\n## Unreleased\n\n## 0.2.1 (2026-02-01)\n\n- b\n")
    assert text.endswith("## 0.2.0 (2026-01-01)\n\n- a\n- The first release.\n")
    [said] = placed(ws, target, target)
    assert "the line '- a' lands under ## 0.2.0 (2026-01-01)" in said


def test_a_misplaced_duplicate_under_a_version_is_refused_and_not_lifted(
        ws, landing, monkeypatch):
    edit(ws / LOG, "- landed\n", "- a\n- b\n")
    commit(ws)
    git(ws, "branch", "-f", "main", "build")
    target = on_main(ws, release_alpha_with_bump)
    edit(ws / LOG, "- a\n- b\n", "- b\n- a\n")
    edit(ws / LOG, "- The first release.\n", "- a\n- The first release.\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text.startswith("# Changelog\n\n## Unreleased\n\n## 0.2.1 (2026-02-01)\n\n- a\n- b\n")
    assert text.endswith("## 0.2.0 (2026-01-01)\n\n- a\n- The first release.\n")
    [said] = placed(ws, target, target)
    assert "the line '- a' lands under ## 0.2.0 (2026-01-01)" in said


@pytest.mark.parametrize("also_add", [False, True], ids=["reorder only", "reorder and add"])
def test_reordering_within_a_released_version_keeps_the_targets_drop(
        ws, landing, monkeypatch, also_add):
    edit(ws / LOG, "- The first release.\n", "- x\n- y\n")
    commit(ws)
    git(ws, "branch", "-f", "main", "build")

    def drop_old_and_release(root):
        edit(root / LOG, "- x\n- y\n", "- y\n")
        release_alpha_with_bump(root)

    target = on_main(ws, drop_old_and_release)
    edit(ws / LOG, "- x\n- y\n", "- y\n- x\n")
    if also_add:
        add_line(ws, "- x")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    unreleased = "- x\n\n" if also_add else ""
    assert text == (f"# Changelog\n\n## Unreleased\n\n{unreleased}"
                    + RELEASED.replace("- The first release.\n", "- y\n"))
    assert placed(ws, target, target) == []


def test_moved_down_entry_is_not_covered_by_an_untouched_older_copy(ws, landing, monkeypatch):
    edit(ws / LOG, "- landed\n", "- a\n- b\n")
    edit(ws / LOG, "- The first release.\n", "- a\n- The first release.\n")
    commit(ws)
    git(ws, "branch", "-f", "main", "build")

    def drop_new_and_release(root):
        edit(root / LOG, "- a\n- b\n", "- b\n")
        release_alpha_with_bump(root)

    target = on_main(ws, drop_new_and_release)
    edit(ws / LOG, "- a\n- b\n", "- b\n")
    edit(ws / LOG, "- a\n- The first release.\n", "- a\n- a\n- The first release.\n")
    commit(ws)
    code, text = merge(ws, monkeypatch)
    assert code == 0
    assert text.count("- a") == 2
    [said] = placed(ws, target, target)
    assert "the line '- a' lands under ## 0.2.0 (2026-01-01)" in said
