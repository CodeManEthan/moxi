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


_WIN = "uv run --locked python -m pytest tests/test_start.py"


@pytest.mark.parametrize(("lines", "owed"), [
    (["owed:", f"- Static check: `{_WIN}`", "- Windows: the same file"],
     (f"Static check: `{_WIN}`", "Windows: the same file")),
    (["owed:", "", "* the Windows run", "* the macOS run"],
     ("the Windows run", "the macOS run")),
    (["owed: the Windows run", "owed: the macOS run", "owed: the render set"],
     ("the Windows run", "the macOS run", "the render set")),
    (["- **owed:** the Windows run of `tests/test_start.py`"],
     ("the Windows run of `tests/test_start.py`",)),
    (["**Owed**: the Windows run"], ("the Windows run",)),
    (["1. owed: the Windows run", "2. Owed: the macOS run"],
     ("the Windows run", "the macOS run")),
    (["Owed: the Windows run of the start lines, the macOS run of",
      "the same file, and the render set at the tip once the",
      "check has passed"],
     ("the Windows run of the start lines, the macOS run of the same file, and the "
      "render set at the tip once the check has passed",)),
    (["owed:", "- the Windows run of", "  `tests/test_start.py`", "- the macOS run"],
     ("the Windows run of `tests/test_start.py`", "the macOS run")),
    (["owed: the far runs:", "- Windows: `uv run pytest -k 'a: b'`", "- macOS"],
     ("the far runs:", "Windows: `uv run pytest -k 'a: b'`", "macOS")),
    (["owed: none of the Windows runs were made"],
     ("none of the Windows runs were made",)),
    (["owed: none", "owed: the macOS run"], ("the macOS run",)),
])
def test_every_shape_of_owed_keeps_each_item(lines, owed):
    text = "\n".join(["# B1 build", "", "## Hand-in", "", "state: done", "left: none",
                      *lines, "", "All slices are in.", "owed: not a key line any more",
                      ""])
    block = hand_in.parse(text)
    assert block.owed_lines == owed
    assert block.owed == "; ".join(owed)
    assert (block.state, block.left, block.where) == ("done", "", hand_in.REPORT)


@pytest.mark.parametrize("lines", [
    ["owed: none"], ["Owed: None"], ["- **owed:** none."], ["owed:", "## Notes"], [],
    ["owed:", "", "The build is whole."], ["owed: none", "The build is whole."]])
def test_none_or_nothing_owes_nothing_and_takes_no_prose(lines):
    block = hand_in.parse("\n".join(["state: done", *lines, "", "- a list of prose", ""]))
    assert (block.owed, block.owed_lines) == ("", ())


def test_left_and_files_read_in_the_same_shapes_and_the_state_line_as_before():
    block = hand_in.parse("state: left\n- **Left:** slice 2, the README part and\n"
                          "the CHANGELOG\nleft: slice 3\nFiles: 9\n")
    assert block.left == "slice 2, the README part and the CHANGELOG; slice 3"
    assert block.files_typed == "9"
    assert hand_in.parse("- state: done\nowed: the Windows run\n") is None


_INSIDE = ("the run `moxi remote run far -- uv run pytest` on the far box (far-2)",
           "step 2) the switch, then 21. the docs", "9 + 2 generated - 1 one-line",
           "the run * that one, ce24ee7d77)")


@pytest.mark.parametrize("key", ["owed", "left", "files"])
@pytest.mark.parametrize("value", _INSIDE)
@pytest.mark.parametrize("front", ["", "- ", "* ", "1. ", "2) ", "- **", "**"])
def test_a_value_is_kept_as_typed_whatever_mark_shaped_run_it_holds(key, value, front):
    said = (f"{front}{key}:** {value}" if front.endswith("**")
            else f"{front}{key}: {value}")
    block = hand_in.parse(f"state: done\n{said}\n\nAll done.\n")
    got = {"owed": block.owed, "left": block.left, "files": block.files_typed}[key]
    assert got == value
    if key == "owed":
        assert block.owed_lines == (value,)


def test_a_value_ending_in_a_mark_shaped_run_and_a_list_item_holding_one_are_kept():
    block = hand_in.parse("state: done\nowed: the Windows run (far-2)\n"
                          "owed: the run (far-2) and the macOS run\nowed:\n"
                          "- a run -- with 2) and + inside\nleft: the docs (part 2)\n")
    assert block.owed_lines == ("the Windows run (far-2)",
                                "the run (far-2) and the macOS run",
                                "a run -- with 2) and + inside")
    assert block.left == "the docs (part 2)"


@pytest.mark.parametrize(("lines", "owed"), [
    (["owed: the scoped check", "proof: the suite, 152 passed"], ("the scoped check",)),
    (["- owed: the scoped check", "proof: 152 passed", "owed: the Windows run"],
     ("the scoped check", "the Windows run")),
    (["owed: the scoped check", "proof: 152 passed", "and the lint passed"],
     ("the scoped check",)),
    (["owed:", "- the scoped check", "note: it waits on the lead"], ("the scoped check",)),
    (["owed: the scoped check, whose", "  proof: line is read there"],
     ("the scoped check, whose proof: line is read there",)),
    (["owed:", "- the scoped check", "  note: on the far box"],
     ("the scoped check note: on the far box",)),
    (["owed: the run at", "https://example.invalid/runs"],
     ("the run at https://example.invalid/runs",)),
    (["owed:", "All slices are in."], ()),
    (["owed:", "The runs are made. The docs are kept."], ()),
    (["owed:", "Windows run on the far box: `uv run pytest`."],
     ("Windows run on the far box: `uv run pytest`.",)),
    (["owed:", "the Windows run of the start lines"],
     ("the Windows run of the start lines",)),
    (["owed:", "  The Windows run is owed."], ("The Windows run is owed.",)),
])
def test_another_key_or_prose_under_an_empty_owed_is_not_owed_text(lines, owed):
    block = hand_in.parse("\n".join(["state: done", *lines, ""]))
    assert block.owed_lines == owed


@pytest.mark.parametrize(("lines", "left", "owed"), [
    (["left:", "All slices are in.", "owed: the Windows run"], "", "the Windows run"),
    (["left:", "the README part"], "", ""),
    (["left:", "- the README part"], "the README part", ""),
    (["left:", "  the README part"], "the README part", ""),
    (["left: the README part", "proof: none of it"], "the README part", ""),
    (["left:", "", "- the README part", "owed: the Windows run"], "the README part",
     "the Windows run"),
])
def test_prose_or_another_key_under_left_makes_up_no_leftover(lines, left, owed):
    block = hand_in.parse("\n".join(["state: left", *lines, ""]))
    assert (block.left, block.owed) == (left, owed)


def test_a_report_with_no_hand_in_section_reads_as_before():
    text = "# B1 build\n\nOwed: the Windows run.\n\n- owed: the macOS run\n"
    assert hand_in.parse(text) is None
    assert hand_in.parse("state: done\n\nAll done.\n") == hand_in.Block(state="done")


def test_owed_lines_reads_a_record_of_each_shape():
    assert hand_in.owed_lines({"owed": "a; b", "owed_lines": ["a", "b"]}) == ["a", "b"]
    assert hand_in.owed_lines({"owed": "a run; the switch"}) == ["a run; the switch"]
    assert hand_in.owed_lines({"owed": "none"}) == []
    assert hand_in.owed_lines({"owed": ""}) == hand_in.owed_lines({}) == []
    record = {"state": "done", "files": None, "owed": "a; b", "owed_lines": ["a", "b"]}
    assert hand_in.line(record).endswith("left: none; owed: 2, each below")
    assert hand_in.line({"state": "done", "files": None, "owed": "a run"}).endswith(
        "owed: a run")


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


def test_a_hand_in_of_a_listed_owed_records_each_item_and_show_and_next_name_each(
        built, capsys):
    _report(built, "state: done", "", "- **owed:** the Windows run of",
            "  `tests/test_start.py`", "Owed: the macOS run")

    assert main(["hand-in", ROUND, "B1", "b1-build.md"]) == 0

    [record] = _handed(built)
    items = ["the Windows run of `tests/test_start.py`", "the macOS run"]
    assert record["owed_lines"] == items
    assert record["owed"] == "; ".join(items)
    out = capsys.readouterr().out
    assert "left: none; owed: 2, each below\n" in out
    assert "".join(f"  owed: {one}\n" for one in items) in out
    shown = showing.as_text(showing.show(ROUND))
    assert "left: none; owed: 2, each below\n" + "".join(
        f"      owed: {one}\n" for one in items) in shown
    text = next_step.as_text(next_step.read(ROUND))
    assert "left: none; owed: 2, each below\n" + "".join(
        f"  owed: {one}\n" for one in items) in text


def test_a_record_written_before_owed_lines_still_shows(built):
    _report(built, "state: done", "owed: a run")
    assert main(["hand-in", ROUND, "B1", "b1-build.md"]) == 0
    path = log.round_log(built)
    events = [json.loads(one) for one in path.read_text(encoding="utf-8").splitlines()]
    for one in events:
        one.pop("owed_lines", None)
    path.write_text("".join(json.dumps(one) + "\n" for one in events), encoding="utf-8")

    found = showing.show(ROUND, refresh=False)
    assert "owed_lines" not in showing.data(found)["builds"][0]["hand_in"]
    assert "left: none; owed: a run\n" in showing.as_text(found)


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
    assert "list them under an empty `owed:`" in briefing.HAND_OFF_LINE
    for role in ("build", "fix"):
        assert "## Hand-in" in briefing.ROLE_PARAGRAPHS[role]
    assert "## Hand-in" not in briefing.ROLE_PARAGRAPHS["check"]
