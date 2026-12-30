"""`hand-in`: the block a build or fix pass leaves, read from a hand-off file or a
report's last `## Hand-in` section; the count of the files the build changed, read from
git; the verb's record, its refusals and its one record per job's run; and where the
record is shown: `next`, the check brief and `show`."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from moxi_rounds import briefing, hand_in, log, next_step, opening, places, showing
from moxi_rounds import settings as own
from moxi_rounds.cli import main
from moxi_rounds.gitreads import Git

ROUND = "proj-a/a-fix"


# -- the block ---------------------------------------------------------------------------

def test_a_hand_off_file_gives_its_state_and_keys_and_ignores_the_prose_after():
    block = hand_in.parse("state: left\nleft: the README part\nowed: none\n\n"
                          "The tests of slice 2 pass.\nleft: not a key line any more\n")
    assert block == hand_in.Block(state="left", left="the README part", owed="",
                                  files_typed=None, where=hand_in.HAND_OFF)


def test_the_last_hand_in_section_of_a_report_is_read_with_its_fence_skipped():
    text = ("# B1 build\n\n## Hand-in\n\nstate: left\n\n## Slice 2\n\nmore work\n\n"
            "## Hand-in\n\n```\nstate: done\nowed: a run on the Windows test machine\n"
            "owed: the switch for the new key\n```\n\nAll slices are in.\n")
    block = hand_in.parse(text)
    assert (block.state, block.left, block.where) == ("done", "", hand_in.REPORT)
    assert block.owed == ("a run on the Windows test machine; the switch for the new "
                          "key")


def test_a_blocked_state_is_kept_as_written_and_a_typed_files_line_is_kept_apart():
    block = hand_in.parse("state: blocked: the test machine does not answer\n"
                          "files: 12\nleft: none\n")
    assert block.state == "blocked: the test machine does not answer"
    assert (block.files_typed, block.left) == ("12", "")


@pytest.mark.parametrize("text", [
    "", "\n\n", "# B1 build\n\nAll done.\n", "left: none\nstate: done\n", "state:\n",
    "# B1 build\n\n## Hand-in\n\nAll done.\n"])
def test_text_whose_first_line_is_no_state_line_holds_no_block(text):
    assert hand_in.parse(text) is None


# -- the count ---------------------------------------------------------------------------

def _branch(git_repo):
    """A branch `work` off `main` changing six paths: a source of five lines, a
    one-line edit, a new one-line file, a generated file, a binary file and a deleted
    file of three lines. Gives the base and the tip."""
    git_repo.commit("old.py", "one\ntwo\nthree")
    git_repo.commit("edit.py", "first")
    base = git_repo.rev()
    git_repo.switch("work", new_from="main")
    git_repo.commit("src/a.py", "\n".join(f"line {n}" for n in range(5)))
    git_repo.commit("edit.py", "second")
    git_repo.commit("new.txt", "x")
    git_repo.commit("web/out/page.html", "\n".join(f"<p>{n}</p>" for n in range(9)))
    (git_repo.root / "logo.png").write_bytes(b"\x89PNG\x00\x01\x02" * 20)
    git_repo.git("add", "logo.png")
    git_repo.git("rm", "-q", "old.py")
    git_repo.git("commit", "-q", "-m", "a binary file, one file gone")
    tip = git_repo.rev()
    git_repo.switch("main")
    return base, tip


def test_the_count_leaves_out_generated_paths_and_one_line_edits_and_counts_binaries(
        git_repo):
    base, tip = _branch(git_repo)
    found = hand_in.count(Git(git_repo.root), base, tip, ["web/out/*"])
    assert found == {"count": 3, "generated": 1, "one_line": 2, "binary": 1,
                     "total": 6}
    by_hand = git_repo.git("diff", "--numstat", base, tip).splitlines()
    kept = [line.split("\t") for line in by_hand
            if not line.split("\t")[2].startswith("web/out/")]
    assert len(by_hand) == found["total"]
    assert len([one for one in kept if one[0] == "-" or int(one[0]) > 1
                or int(one[1]) > 1]) == found["count"]


def test_numstat_names_a_binary_file_with_no_line_counts(git_repo):
    base, tip = _branch(git_repo)
    stat = Git(git_repo.root).numstat(base, tip)
    assert stat["logo.png"] is None
    assert stat["src/a.py"] == (5, 0) and stat["old.py"] == (0, 3)
    assert set(stat) == Git(git_repo.root).changed_paths(base, tip)


# -- the verb ----------------------------------------------------------------------------

@pytest.fixture
def built(git_repo, tmp_path, capsys, monkeypatch):
    """`proj-a` rooted at the test's git repo, `a-fix` opened in the fix flow, and B1
    commissioned on `work`, which holds one commit of three lines. Returns the round's
    folder. The home folder holds the worktrees, as on Windows, where rounds' data sits
    under it, so the log records the worktree from `~`."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix", lead="planner")
    home = places.worktree_dir(own.load())
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    assert main(["commission", "--finished-line", "quiet", ROUND, "--repo", "proj-a", "--branch", "work",
                 "--builder", "coder", "--kind", "work"]) == 0
    tree = type(git_repo)(_worktree(tmp_path / "notes" / "rounds" / "a-fix"))
    tree.commit("src/a.py", "one\ntwo\nthree")
    tree.commit("note.txt", "a")
    capsys.readouterr()
    return tmp_path / "notes" / "rounds" / "a-fix"


def _worktree(round_dir) -> Path:
    """B1's worktree as the log records it, read as rounds reads it: a place under the
    home folder is recorded from `~`."""
    return Path(places.expand_home(next(one["worktree"] for one in log.read(
        log.round_log(round_dir)) if one["type"] == "build.commissioned")))


def _handed(round_dir):
    return [one for one in log.read(log.round_log(round_dir))
            if one["type"] == hand_in.HANDED_IN]


def _report(round_dir, *lines, name="b1-build.md"):
    path = round_dir / name
    path.write_text("\n".join(["# B1 build", "", "## Slice 1", "", "built it", "",
                               "## Hand-in", "", *lines, ""]), encoding="utf-8")
    return path


def test_a_hand_in_records_the_block_and_the_count_at_the_tip(built, git_repo, capsys):
    _report(built, "state: done", "owed: a run on the macOS test machine", "files: 9")

    assert main(["hand-in", ROUND, "B1", "b1-build.md"]) == 0

    [record] = _handed(built)
    assert record["tip"] == git_repo.rev("work")
    assert record["base"] == git_repo.rev("main")
    assert (record["state"], record["left"], record["owed"], record["block"]) == (
        "done", "", "a run on the macOS test machine", hand_in.REPORT)
    assert record["files"] == {"count": 1, "generated": 0, "one_line": 1, "binary": 0,
                               "total": 2}
    assert record["files_typed"] == "9"
    assert record["file"] == str((built / "b1-build.md").resolve())
    out = capsys.readouterr().out
    assert "proj-a/a-fix B1: handed in\n" in out
    assert ("hand-in: done; 1 file (2 changed, 1 one-line); left: none; owed: a run on "
            "the macOS test machine; a typed files line was not read as the count: 9"
            ) in out


def test_a_branch_git_cannot_find_is_recorded_with_no_count_and_the_reason(
        built, git_repo):
    git_repo.git("worktree", "remove", "--force", str(_worktree(built)))
    git_repo.git("branch", "-q", "-D", "work")
    _report(built, "state: done")

    assert main(["hand-in", ROUND, "B1", str(built / "b1-build.md")]) == 0

    [record] = _handed(built)
    assert record["files"] is None and record["tip"] is None
    assert "work" in record["uncounted"]


@pytest.mark.parametrize(("argv", "code", "said"), [
    (["hand-in", ROUND, "B2", "b1-build.md"], 3, "B2 of proj-a/a-fix has no open build"),
    (["hand-in", ROUND, "B1", "no-block.md"], 3, "holds no hand-in block"),
    (["hand-in", ROUND, "B1", "missing.md"], 3, "can't be read"),
    (["hand-in", ROUND, "X1", "b1-build.md"], 2, "is not a stage"),
    (["hand-in", ROUND, "B1", "b1-build.md", "--run", "2"], 2, "--run is given"),
    (["hand-in", ROUND, "B1", "b1-build.md", "--job", "j", "--run", "0"], 2, "no run"),
    (["hand-in", ROUND, "B1"], 2, "required"),
])
def test_what_a_hand_in_refuses_and_its_exit(built, capsys, argv, code, said):
    _report(built, "state: done")
    (built / "no-block.md").write_text("# B1 build\n\nAll done.\n", encoding="utf-8")

    assert main(argv) == code

    assert said in capsys.readouterr().err
    assert _handed(built) == []


def test_a_job_s_run_is_handed_in_once_and_its_next_run_again(built, capsys):
    hand_off = built.parent / "1.md"
    hand_off.write_text("state: left\nleft: slice 2\n", encoding="utf-8")
    argv = ["hand-in", ROUND, "B1", str(hand_off), "--job", "fd-b1-build"]

    assert main(argv) == 0
    capsys.readouterr()
    assert main(argv + ["--run", "1"]) == 0
    assert "already handed in, nothing written" in capsys.readouterr().out
    assert main(argv + ["--run", "2"]) == 0
    assert main(["hand-in", ROUND, "B1", str(hand_off)]) == 0

    assert [(one["job"], one["run"]) if "job" in one else None
            for one in _handed(built)] == [("fd-b1-build", 1), ("fd-b1-build", 2), None]
    assert {one["block"] for one in _handed(built)} == {hand_in.HAND_OFF}


# -- where it is shown -------------------------------------------------------------------

def _verify_group(name=ROUND):
    said = next_step.read(name)
    return next(one for one in said["groups"]
                if one["step"] == "verify-build" and one["stage"] == "B1")


def test_next_names_the_hand_in_command_until_one_is_on_record_at_the_tip(
        built, git_repo):
    group = _verify_group()
    assert group["hand_in"]["record"] is None
    assert group["then"][0].startswith(f"moxi rounds hand-in {ROUND} B1 b1-build.md: ")

    _report(built, "state: done", "left: the README part")
    assert main(["hand-in", ROUND, "B1", "b1-build.md"]) == 0
    group = _verify_group()
    assert group["hand_in"]["at_tip"] is True
    assert not any(line.startswith("moxi rounds hand-in") for line in group["then"])
    text = next_step.as_text(next_step.read(ROUND))
    assert ("hand-in: done; 1 file (2 changed, 1 one-line); left: the README part; "
            "owed: none\n") in text

    type(git_repo)(_worktree(built)).commit("src/b.py", "more")
    group = _verify_group()
    assert group["hand_in"]["at_tip"] is False
    assert group["then"][0].startswith(f"moxi rounds hand-in {ROUND} B1")
    assert "(not at the tip)" in next_step.as_text(next_step.read(ROUND))


def test_the_check_brief_shows_the_hand_in_asks_to_judge_what_was_left_and_drops_the_command(
        built):
    found = showing.show(ROUND, refresh=False)
    assert not any("moxi rounds hand-in" in line
                   for line in next_step.stage_lines(found, "B1", ["verify-build"]))
    _report(built, "state: left", "left: the README part")
    assert main(["hand-in", ROUND, "B1", "b1-build.md"]) == 0

    lines = next_step.stage_lines(showing.show(ROUND, refresh=False), "B1",
                                  ["verify-build"])

    assert any(line.startswith("hand-in: left; 1 file") for line in lines)
    assert ("the builder says it left: the README part; judge whether the build is "
            "whole") in lines


def test_show_gives_the_newest_hand_in_of_each_build(built):
    _report(built, "state: left")
    assert main(["hand-in", ROUND, "B1", "b1-build.md"]) == 0
    _report(built, "state: done")
    assert main(["hand-in", ROUND, "B1", "b1-build.md"]) == 0

    found = showing.show(ROUND)
    [row] = showing.data(found)["builds"]
    assert row["hand_in"]["state"] == "done"
    assert "    hand-in: done; 1 file (2 changed, 1 one-line); left: none; owed: none\n" in (
        showing.as_text(found))
    json.dumps(showing.data(found))


def test_the_declared_count_is_read_from_the_newest_frozen_design():
    from types import SimpleNamespace

    declared = {"stage": [{"id": "B1", "files": 10}, {"id": "B2"}]}
    view = SimpleNamespace(versions=[SimpleNamespace(declared={"stage": []}),
                                     SimpleNamespace(declared=declared)])
    assert hand_in.declared_files(view, "B1") == 10
    assert hand_in.declared_files(view, "B2") is None
    assert hand_in.declared_files(SimpleNamespace(versions=[]), "B1") is None
    assert hand_in.files_said({"count": 9, "generated": 3, "one_line": 2, "binary": 0,
                               "total": 14}, 10) == (
        "9 files (14 changed, 3 generated, 2 one-line, the design declares 10)")


# -- the briefs --------------------------------------------------------------------------

def test_every_stop_line_names_the_keys_once_and_build_and_fix_ask_for_the_section():
    for line in (briefing.STOP_LINE, briefing.BUILD_STOP_LINE, briefing.FIX_STOP_LINE,
                 briefing.FIX_GOES_STOP_LINE):
        assert line.endswith(briefing.HAND_OFF_LINE)
        assert line.count("hand-off file") == 1
    assert "`left: " in briefing.HAND_OFF_LINE and "`owed: " in briefing.HAND_OFF_LINE
    for role in ("build", "fix"):
        assert "## Hand-in" in briefing.ROLE_PARAGRAPHS[role]
    assert "## Hand-in" not in briefing.ROLE_PARAGRAPHS["check"]
