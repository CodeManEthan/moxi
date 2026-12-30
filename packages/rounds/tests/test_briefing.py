"""`brief`: the briefs of an open build's workers, one for a build (every slice), one for a
fix (every open finding, or one brief per group when split) and one for a merge or a
check, each sized; the build's stage base brief; what each holds, what is refused, and
that no brief is written over."""

from __future__ import annotations

import pytest

from moxi_rounds import briefing, log, next_step, opening, report_block, ruling, sizing
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, BadBlock, Refused
from moxi_rounds.gitreads import GitError

ROUND = "proj-a/a-fix"
PTR = "comms:1234567"
HEAD = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture
def built(git_repo, tmp_path, capsys):
    """`proj-a` rooted at the test's git repo, `a-fix` opened in the fix flow with
    `planner` its lead, and B1 declared and commissioned on `work`, no slices of its
    own. Returns the round's folder."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix", lead="planner")
    assert main(["commission", "--finished-line", "quiet", ROUND, "--repo", "proj-a", "--branch", "work",
                 "--builder", "coder", "--kind", "work"]) == 0
    capsys.readouterr()
    return tmp_path / "notes" / "rounds" / "a-fix"


def base_of(round_dir) -> str:
    return next(one["base"] for one in log.read(log.round_log(round_dir))
                if one["type"] == "build.commissioned")


def slices_file(tmp_path, *lines, name="slices.txt"):
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def report(round_dir, *findings, stage="B1", name="check-b1.md", switches=True):
    """A build report of `stage` in the round folder with the findings
    `(id, severity, state)`; with `switches` false, one written before a build report
    said its switches."""
    lines = ["# A check", "", "```toml rounds", 'kind = "build"',
             *(['switches = "none"'] if switches else []), 'verdict = "fold-first"',
             'pass = "full"', 'by = "critic"', 'model = "opus"', f'stage = "{stage}"',
             f'head = "{HEAD}"']
    for id_, severity, state in findings:
        lines += ["", "[[finding]]", f'id = "{id_}"', f'severity = "{severity}"',
                  f'state = "{state}"', f'text = "the text of {id_}"',
                  *(['goes = "fix"'] if state == "open" else [])]
    path = round_dir / name
    path.write_text("\n".join([*lines, "```", ""]), encoding="utf-8")
    return path


def write(role, **more):
    return briefing.write(ROUND, "B1", role=role, by="planner", **more)


def sized(round_dir):
    return [one for one in log.read(log.round_log(round_dir))
            if one["type"] == sizing.SIZED]


def fixed_line(round_dir, role):
    return (f"Brief for round {ROUND}, stage B1, role {role}; lead planner; "
            f"round folder {round_dir}.")


# -- a build -----------------------------------------------------------------------------

def test_a_build_is_one_brief_holding_every_slice_in_order_sized_once(built, tmp_path):
    done = write("build", slices=slices_file(tmp_path, "the log", "the verbs",
                                             "the docs"))

    assert [path.name for path in done.briefs] == ["brief-b1-build-1.md"]
    assert done.base.name == "base-b1-1.md"
    text = done.briefs[0].read_text(encoding="utf-8")
    assert text.startswith('```toml rounds\nstage = "B1"\n```\n\n'
                           + fixed_line(built, "build") + "\n")
    assert f"round {ROUND}   stage B1   flow fix" in text
    base = base_of(built)
    assert ("## Slices\n\n1. the log\n2. the verbs\n3. the docs\n\n"
            "Slices already committed on this branch since the build's base commit "
            f"{base} are done: read `git log --stat {base}..HEAD` and their sections in "
            "b1-build.md before you start.\n") in text
    assert "Your slice" not in text and "your slice" not in text
    assert "Build the slices below, in order, from the design's entry for this stage." in text
    assert ("After the last slice, close the report with any decision the design left "
            "open, its weight, and whether it forecloses anything. End the report with a "
            "`## Hand-in` section, whether the build is done or not, written as the "
            "hand-off the stop below describes.\n") in text
    assert (f"{briefing.BUILD_STOP_LINE}\n\n{briefing.FOREGROUND_LINE} "
            f"{briefing.COMMIT_LINE}") in text
    assert briefing.STOP_LINE not in text and briefing.FIX_STOP_LINE not in text
    assert [(one["stage"], one["slice"], one["verify"], one["brief"]) for one in
            sized(built)] == [("B1", None, None, "brief-b1-build-1.md")]


def test_a_build_brief_takes_the_number_after_earlier_one_slice_briefs(built, tmp_path):
    for name in ("brief-b1-build-1-s1.md", "brief-b1-build-1-s2.md"):
        (built / name).write_text("An earlier brief.\n", encoding="utf-8")

    done = write("build", slices=slices_file(tmp_path, "the log"))

    assert (done.base.name, done.briefs[0].name) == ("base-b1-2.md",
                                                     "brief-b1-build-2.md")


def test_a_build_without_slices_or_with_an_empty_file_is_refused(built, tmp_path):
    with pytest.raises(BadArgument, match="a build's brief lists its slices"):
        write("build")
    with pytest.raises(Refused, match="holds no line, and a build's brief lists its slices"):
        write("build", slices=slices_file(tmp_path, "", "  "))
    assert not list(built.glob("brief-*")) and not list(built.glob("base-*"))


def test_the_stage_base_holds_the_block_the_round_files_and_the_repo_asks_only(
        built, tmp_path):
    (built / "extract-b1.md").write_text("The design's entry for B1.\n", encoding="utf-8")

    done = write("build", slices=slices_file(tmp_path, "the log", "the verbs"),
                 base_reads=["extract-b1.md", "README"])

    assert done.base.name == "base-b1-1.md"
    text = done.base.read_text(encoding="utf-8")
    base = base_of(built)
    assert f"round {ROUND}   stage B1   flow fix" in text
    assert "The design's entry for B1." in text
    assert f"`git show {base}:README`" in text
    for absent in ("Brief for round", "```toml rounds", "Your slice", "1. the log",
                   briefing.BUILD_STOP_LINE, "Your role"):
        assert absent not in text
    assert all(one["brief"] != done.base.name for one in sized(built))


def test_a_base_read_that_is_neither_a_round_file_nor_at_the_base_is_refused(
        built, tmp_path):
    with pytest.raises(Refused, match="no path at the base commit"):
        write("build", slices=slices_file(tmp_path, "the log"),
              base_reads=["not/there.py"])
    with pytest.raises(BadArgument):
        write("fix", report=report(built, ("L1", "major", "open")),
              base_reads=["README"])


def test_a_base_read_git_gives_no_answer_for_is_not_called_missing(
        built, tmp_path, monkeypatch):
    monkeypatch.setattr(briefing, "BASE_READ_TIMEOUT_S", 0)
    with pytest.raises(GitError, match="gave no answer"):
        write("build", slices=slices_file(tmp_path, "the log"), base_reads=["README"])


@pytest.mark.parametrize("climb", ["../outside.md", "sub/../../outside.md"])
def test_a_relative_base_read_that_climbs_above_the_round_files_is_refused(
        built, tmp_path, climb):
    (built.parent / "outside.md").write_text("Not a round file.\n", encoding="utf-8")
    (built / "sub").mkdir()

    with pytest.raises(Refused, match="climbs out of the round folder"):
        write("build", slices=slices_file(tmp_path, "the log"), base_reads=[climb])
    assert not list(built.glob("brief-*")) and not list(built.glob("base-*"))


def test_a_relative_base_read_that_stays_among_the_round_files_is_read(built, tmp_path):
    (built / "sub").mkdir()
    (built / "extract-b1.md").write_text("The design's entry for B1.\n", encoding="utf-8")

    done = write("build", slices=slices_file(tmp_path, "the log"),
                 base_reads=["sub/../extract-b1.md"])

    assert "The design's entry for B1." in done.base.read_text(encoding="utf-8")


def test_a_second_call_takes_the_next_number_and_overwrites_nothing(built, tmp_path):
    first = write("build", slices=slices_file(tmp_path, "the log"))
    again = write("build", slices=slices_file(tmp_path, "the log"))

    assert first.briefs[0].name == "brief-b1-build-1.md"
    assert (again.base.name, again.briefs[0].name) == ("base-b1-2.md",
                                                       "brief-b1-build-2.md")
    # The same bytes were sized for the same piece already: nothing more is recorded.
    assert again.sized[0].found is True and len(sized(built)) == 1
    assert first.briefs[0].exists() and first.base.exists()


# -- a fix -------------------------------------------------------------------------------

def test_a_fix_writes_a_brief_per_group_naming_its_findings(built, tmp_path):
    checked = report(built, ("L1", "major", "open"), ("L2", "minor", "fixed"),
                     ("L3", "minor", "open"), ("L4", "note", "open"))

    done = write("fix", report=checked,
                 slices=slices_file(tmp_path, "L3 L1: the latch's two reads", "L4: a word"))

    assert [path.name for path in done.briefs] == ["brief-b1-fix-1-s1.md",
                                                   "brief-b1-fix-1-s2.md"]
    first, second = (path.read_text(encoding="utf-8") for path in done.briefs)
    assert "1. L3 L1: the latch's two reads\n2. L4: a word\n" in first
    assert "- L3 (minor): the text of L3\n- L1 (major): the text of L1\n" in first
    assert "L4 (note)" not in first and "- L4 (note): the text of L4" in second
    assert "Your slice: 2 of 2." in second and "base commit" in second
    assert done.base is None and len(sized(built)) == 2
    assert fixed_line(built, "fix") in first


def test_a_fix_without_slices_is_one_brief_of_every_open_finding_in_order(built, capsys):
    checked = report(built, ("L2", "minor", "open"), ("L4", "major", "fixed"),
                     ("L1", "major", "open"), ("L3", "note", "no-action"))

    done = write("fix", report=checked)

    assert [path.name for path in done.briefs] == ["brief-b1-fix-1.md"]
    assert done.base is None
    text = done.briefs[0].read_text(encoding="utf-8")
    assert (f"## Findings\n\nThe open findings, from {checked}:\n\n"
            "1. L2 (minor): the text of L2\n"
            "2. L1 (major): the text of L1\n") in text
    assert "the text of L3" not in text and "the text of L4" not in text
    assert "Your slice" not in text and "## Slices" not in text
    assert "base commit" not in text
    assert "Fix the findings below, in order, each with a test that fails without the" in text
    assert "the findings of your slice" not in text
    assert briefing.FIX_STOP_LINE in text and briefing.STOP_LINE not in text
    assert (f"{briefing.FIX_STOP_LINE}\n\n{briefing.FOREGROUND_LINE} "
            f"{briefing.COMMIT_LINE}") in text
    assert [(one["stage"], one["brief"]) for one in sized(built)] == [
        ("B1", "brief-b1-fix-1.md")]
    assert main(["brief", ROUND, "B1", "--role", "fix", "--report", str(checked)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed == [str(built / "brief-b1-fix-2.md")]


def test_a_fix_brief_and_a_split_share_one_numbering(built, tmp_path):
    checked = report(built, ("L1", "major", "open"), ("L2", "minor", "open"))
    groups = slices_file(tmp_path, "L1: the first", "L2: the second")

    one = write("fix", report=checked)
    split = write("fix", report=checked, slices=groups)

    assert one.briefs[0].name == "brief-b1-fix-1.md"
    assert [path.name for path in split.briefs] == ["brief-b1-fix-2-s1.md",
                                                    "brief-b1-fix-2-s2.md"]
    split_text = split.briefs[0].read_text(encoding="utf-8")
    assert briefing.STOP_LINE in split_text and briefing.FIX_STOP_LINE not in split_text
    assert "Your slice: 1 of 2." in split_text
    assert "the findings of your slice" in split_text


def test_a_split_fix_then_one_brief_takes_the_next_number(built, tmp_path):
    checked = report(built, ("L1", "major", "open"), ("L2", "minor", "open"))

    split = write("fix", report=checked,
                  slices=slices_file(tmp_path, "L1: the first", "L2: the second"))
    one = write("fix", report=checked)

    assert split.briefs[0].name == "brief-b1-fix-1-s1.md"
    assert one.briefs[0].name == "brief-b1-fix-2.md"


def _flat(text: str) -> str:
    """Help text with its wraps collapsed, so a phrase split over lines still matches."""
    return " ".join(text.split())


def test_help_for_brief_and_rounds_gives_the_one_brief_build_and_fix(capsys):
    from moxi_rounds import cli as rounds_cli

    assert main(["brief", "--help"]) == 0
    brief_help = _flat(capsys.readouterr().out)
    assert "every open finding" in brief_help
    assert "one slice per open finding" not in brief_help
    assert "one for a build, holding every slice in order" in brief_help
    assert "one per slice" not in brief_help
    assert main(["--help"]) == 0
    rounds_help = _flat(capsys.readouterr().out)
    assert "every open finding" in rounds_help
    assert "one for a build, holding every slice in order" in rounds_help
    assert "one per slice" not in rounds_help
    assert "one per open finding" not in rounds_help
    assert "one per open finding" not in rounds_cli.__doc__
    assert "every open finding" in rounds_cli.__doc__
    assert "one for a build, holding every slice" in _flat(rounds_cli.__doc__)
    assert "one per slice" not in _flat(rounds_cli.__doc__)


def test_a_fix_reads_a_report_written_before_switches_were_asked_for(built):
    checked = report(built, ("L1", "major", "open"), switches=False)
    with pytest.raises(BadBlock, match="switches"):
        report_block.read(checked)

    done = write("fix", report=checked)

    assert len(done.briefs) == 1
    assert "1. L1 (major): the text of L1\n" in done.briefs[0].read_text(
        encoding="utf-8")


@pytest.mark.parametrize("lines, says", [
    (("L1 L9: one",), "L9, which is not an open finding"),
    (("L1: one", "L1 L2: two"), "L1 is in line 1 and line 2"),
    (("L1: one",), "L2 of"),
    (("just words",), "names no finding"),
])
def test_a_fix_slices_file_that_misplaces_a_finding_is_refused(built, tmp_path, lines,
                                                               says):
    checked = report(built, ("L1", "major", "open"), ("L2", "minor", "open"))

    with pytest.raises(Refused, match=says):
        write("fix", report=checked, slices=slices_file(tmp_path, *lines))
    assert not list(built.glob("brief-*"))


def test_a_fix_needs_a_report_of_the_stage_with_an_open_finding(built):
    with pytest.raises(BadArgument):
        write("fix")
    with pytest.raises(Refused, match="no open finding"):
        write("fix", report=report(built, ("L1", "major", "fixed")))
    with pytest.raises(Refused, match="a report of B1"):
        write("fix", report=report(built, ("L1", "major", "open"), stage="B2"))


# -- a merge and a check -----------------------------------------------------------------

def test_a_merge_is_one_brief_of_one_slice_with_the_stop_line(built):
    done = write("merge")

    [path] = done.briefs
    text = path.read_text(encoding="utf-8")
    assert path.name == "brief-b1-merge-1.md"
    assert "1. the merge\n\nYour slice: 1 of 1." in text
    assert briefing.STOP_LINE in text and "base commit" not in text
    assert "moxi rounds merge-target" in text


def test_a_check_is_one_brief_of_the_verification_with_no_stop_line(built):
    earlier = report(built, ("L1", "major", "open"))

    done = write("check", report=earlier, out="check-brief.md")

    [path] = done.briefs
    assert path == built / "check-brief.md"
    text = path.read_text(encoding="utf-8")
    assert text.startswith('```toml rounds\nstage = "B1"\nverify = "build"\n```\n')
    assert f"round {ROUND}   flow fix   stage B1   step verify-build" in text
    assert "moxi rounds next --schema build" in text
    assert "- L1 (major): the text of L1 [open]" in text
    assert briefing.STOP_LINE not in text and "Your slice" not in text
    assert [(one["verify"], one["brief"]) for one in sized(built)] == [
        ("build", "check-brief.md")]


def test_every_role_keeps_to_the_foreground_and_all_but_check_commit_first(
        built, tmp_path):
    texts = {
        "build": write("build", slices=slices_file(tmp_path, "the log")).briefs[0],
        "fix": write("fix", report=report(built, ("L1", "major", "open"))).briefs[0],
        "merge": write("merge").briefs[0],
        "check": write("check", out="check-brief.md").briefs[0],
    }
    texts = {role: path.read_text(encoding="utf-8") for role, path in texts.items()}

    for role, text in texts.items():
        assert briefing.FOREGROUND_LINE in text, role
        assert (briefing.COMMIT_LINE in text) is (role != "check"), role
    assert "## The foreground\n\n" + briefing.FOREGROUND_LINE in texts["check"]
    for role, stop in (("build", briefing.BUILD_STOP_LINE), ("fix", briefing.FIX_STOP_LINE),
                       ("merge", briefing.STOP_LINE)):
        assert f"{stop}\n\n{briefing.FOREGROUND_LINE} {briefing.COMMIT_LINE}" in texts[role]
    for word in ("Claude", "Codex", "Bash", "Monitor", "run_in_background"):
        assert word not in briefing.FOREGROUND_LINE + briefing.COMMIT_LINE


def test_out_is_refused_for_a_build_and_a_fix_outside_the_round_and_over_a_file(
        built, tmp_path):
    with pytest.raises(BadArgument, match="--out is given for a build"):
        write("build", slices=slices_file(tmp_path, "the log"), out="x.md")
    with pytest.raises(BadArgument, match="--out is given for a fix"):
        write("fix", report=report(built, ("L1", "major", "open")), out="x.md")
    with pytest.raises(BadArgument, match="outside the round folder"):
        write("merge", out=tmp_path / "elsewhere.md")
    (built / "taken.md").write_text("mine\n", encoding="utf-8")
    with pytest.raises(Refused, match="never written over"):
        write("check", out="taken.md")
    assert (built / "taken.md").read_text(encoding="utf-8") == "mine\n"


@pytest.mark.parametrize("role, more", [("merge", {"slices": "x"}),
                                        ("check", {"slices": "x"}),
                                        ("build", {"report": "x", "slices": "y"}),
                                        ("merge", {"report": "x"})])
def test_an_option_the_role_takes_no_part_in_is_refused(built, role, more):
    with pytest.raises(BadArgument):
        write(role, **more)


# -- what every brief carries ------------------------------------------------------------

def test_the_repos_role_lines_and_the_lead_note_close_the_brief(built, write_config):
    write_config('''\
        [defaults.role_brief]
        merge = ["Every merge line."]
        check = ["A checker's line."]

        [projects.proj-a]
        role_brief = { merge = ["proj-a's merge line."] }
        ''')

    text = write("merge", note="Mind the generated files.").briefs[0].read_text(
        encoding="utf-8")

    assert text.endswith("## The repo's lines for merge\n\nEvery merge line.\n\n"
                         "proj-a's merge line.\n\n## Lead note\n\n"
                         "Mind the generated files.\n")
    assert "A checker's line." not in text


def test_a_ruling_recorded_since_the_commission_is_given_after_the_block(built):
    later = ruling.rule(ROUND, record=PTR, by="planner", text="Logs are JSON lines.",
                        said="the operator's words").id

    text = write("merge").briefs[0].read_text(encoding="utf-8")

    assert "## Changed since your commission" in text
    assert f"changed since your block: {later}: Logs are JSON lines." in text
    assert text.index("## Your commission") < text.index(later)


def test_a_stage_with_no_open_build_is_refused(built, tmp_path):
    with pytest.raises(Refused, match="no open build"):
        briefing.write(ROUND, "B2", role="build", by="planner",
                       slices=slices_file(tmp_path, "the log"))


def test_a_stage_that_declared_slices_takes_a_check_brief_only(git_repo, tmp_path,
                                                                capsys):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    assert main(["commission", "--finished-line", "quiet", ROUND, "--repo", "proj-a", "--branch", "work",
                 "--builder", "coder", "--kind", "work", "--slice", "1a=the log",
                 "--minutes", "30"]) == 0

    with pytest.raises(Refused, match="declared its slices"):
        write("build", slices=slices_file(tmp_path, "the log"))
    assert "lead none" in write("check").briefs[0].read_text(encoding="utf-8")


# -- the command and next ----------------------------------------------------------------

def test_the_command_prints_the_base_then_the_one_brief(built, tmp_path, capsys):
    assert main(["brief", ROUND, "B1", "--role", "build", "--slices",
                 str(slices_file(tmp_path, "the log", "the verbs"))]) == 0

    assert capsys.readouterr().out.splitlines() == [
        f"base: {built / 'base-b1-1.md'}", str(built / "brief-b1-build-1.md")]


def test_the_command_refuses_with_exit_3_and_writes_nothing(built, capsys):
    assert main(["brief", ROUND, "B2", "--role", "merge"]) == 3
    assert "no open build" in capsys.readouterr().err


def test_next_names_the_brief_commands_at_the_build_and_its_verification(built):
    found = next_step.read(ROUND)
    said = next_step.as_text(found)

    assert (f"briefs: moxi rounds brief {ROUND} B1 --role build --slices FILE\n"
            f"briefs: moxi rounds brief {ROUND} B1 --role merge\n") in said
    groups = {one["step"]: one for one in found["groups"]}
    assert groups["build"]["briefs"][0].endswith("--role build --slices FILE")
