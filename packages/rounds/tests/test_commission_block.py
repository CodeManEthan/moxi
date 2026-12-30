"""The commission block: what it holds, the rulings it gives as they stand, what the
lead is told beside it, and what `next` says changed for a build since its block."""

from __future__ import annotations

import design_kit
import pytest
from test_system_check import fake  # noqa: F401 -- a fixture

from moxi_rounds import (asking, commission_block, freezing, log, next_step, opening,
                         ruling, settings, state, tracing)
from moxi_rounds.cli import main
from moxi_rounds.errors import NoLog

ROUND = "proj-a/a-round"
SAID = "Times are shown in the reader's zone."
PTR = "comms:1234567"


@pytest.fixture
def repo(git_repo, tmp_path):
    """The project `proj-a`, whose root is the test's git repo with `main` checked
    out, keeping its rounds under a notes folder of its own."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


@pytest.fixture
def round_dir(repo, tmp_path, capsys):
    """`a-round` opened in the full flow; returns its folder."""
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="full")
    capsys.readouterr()
    return tmp_path / "notes" / "rounds" / "a-round"


def rule(item=None, target=ROUND, text=SAID, **more):
    if item is not None and item[0] not in "QP":
        text = None
    if text is not None:
        more.setdefault("said", "the operator's words")
    return ruling.rule(target, item=item, record=PTR, by="planner", text=text,
                       **more).id


def row(id_, stages=None) -> str:
    lines = ["[[trace]]", f'id = "{id_}"', 'as = "carried"', 'where = "the index"']
    if stages is not None:
        lines.append("stages = [" + ", ".join(f'"{one}"' for one in stages) + "]")
    return "\n".join(lines)


STAGE = "\n".join(['[[stage]]', 'id = "B1"', 'repo = "proj-a"', 'branch = "work"',
                   'done_when = "tests"', "after = []", "", "  [[stage.slice]]", '  id = "1a"',
                   '  what = "the log and its fold"', "  minutes = 40", "",
                   '[[stage]]', 'id = "B2"', 'repo = "proj-a"', 'branch = "other"',
                   'done_when = "tests"', 'after = ["B1"]', 'why = "it lands on its own"'])


def fold(round_dir, *rows):
    text = ("# A design\n\n```toml rounds\n" + "\n\n".join([STAGE, *rows])
            + "\n```\n")
    (round_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(text)), encoding="utf-8")
    freezing.freeze(ROUND, by="scout")


def commission(capsys) -> str:
    assert main(["commission", "--finished-line", "quiet", ROUND, "B1", "--builder", "coder", "--kind", "work"]) == 0
    return capsys.readouterr().out


def ready(round_dir, *rows):
    """Freeze the design with `rows` and skip its verification, so B1 may be
    commissioned."""
    fold(round_dir, *rows)
    rule("skip:verify-design")


def folded(round_dir):
    return state.fold(log.read(log.round_log(round_dir)))


def register(round_dir):
    try:
        return state.fold(log.read(log.project_log(round_dir.parent)))
    except NoLog:
        return state.State()


# -- what the block holds ----------------------------------------------------------------

def test_the_block_says_the_build_its_dirs_commands_and_who_finishes_after_what(
        round_dir, repo, capsys):
    ready(round_dir)

    said = commission(capsys).splitlines()

    base = repo.rev("main")[:7]
    assert said[:3] == [f"round {ROUND}   stage B1   flow full",
                        f"repo proj-a   branch work   base {base}   target main",
                        "level: normal, kind work, rank 0"]
    assert said[5] == ("         (logs and probes only: rounds removes it when the build "
                       "ends; never remove it yourself)")
    assert said[6:14] == [
        "you run three commands, from the worktree: moxi rounds claim (first), moxi rounds "
        "next, moxi rounds finish",
        "a question for the operator: tell your lead",
        "a setting you add that is off by default, or a step the work needs after landing "
        "before it runs as built, is a switch: record it when you add it, moxi rounds "
        f"switch {ROUND} (--key MODULE:KEY | --what TEXT) --how TEXT --needs "
        "lead|operator --stage B1",
        "finish: merge into main, by builder, after its verification is recorded "
        "publishable by the checker.",
        "        You do not record a verdict or mark a finding.",
        "done when: tests",
        "reads: nothing named",
        "rulings this build follows: none"]
    assert "slices: 1a the log and its fold (40 min)" in said
    assert any(line.startswith("skipped by the operator: verify-design (C") for line in said)


#: The done-when line of a stage that names systems.
ON_THE_SYSTEMS = "the fix runs on each system it names"


def with_systems(round_dir, systems='["windows"]'):
    """Freeze a design whose B1 names `systems`, and skip its verification."""
    text = ("# A design\n\n```toml rounds\n"
            + STAGE.replace('after = []', f'after = []\nsystems = {systems}', 1)
            .replace('done_when = "tests"', f'done_when = "{ON_THE_SYSTEMS}"', 1)
            + "\n```\n")
    (round_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(text)), encoding="utf-8")
    freezing.freeze(ROUND, by="scout")
    rule("skip:verify-design")


CI = """\
    [projects.proj-a]
    check = {{ command = "true", timeout_s = 60 }}
    ci = {{ workflows = [".github/workflows/ci.yml"], local = "none", remote = "origin", ref = "ci/{{branch}}"{more} }}
    """


SYSTEMS = (', full_ref = "full/{branch}", systems_reference = "main", '
           'systems = { windows = ["test (windows-latest)"] }')


def test_a_stage_with_target_systems_gets_their_line_after_who_finishes(
        round_dir, machines_record, write_config, fake, capsys):  # noqa: F811 -- a fixture
    write_config(CI.format(more=SYSTEMS))
    machines_record.add("win-box", os="windows", roles=["test"], shell="powershell")
    with_systems(round_dir)

    said = commission(capsys).splitlines()

    at = said.index("        You do not record a verdict or mark a finding.")
    assert said[at + 1] == ("target systems: windows: prove the fix on win-box with moxi "
                            "remote run; before finish your lead pushes your checked tip "
                            "to full/<B12>-work, <B12> its merge-base's first 12 hex "
                            "digits; moxi rounds check prints the commands")
    assert said[at + 2:at + 4] == [f"done when: {ON_THE_SYSTEMS}", "reads: nothing named"]


def test_the_target_systems_line_has_no_push_where_the_repo_names_no_full_ref(
        round_dir, machines_record, write_config, fake, capsys):  # noqa: F811 -- a fixture
    write_config(CI.format(more=SYSTEMS))
    machines_record.add("win-box", os="windows", roles=["test"], shell="powershell")
    with_systems(round_dir)
    commission(capsys)
    write_config(CI.format(more=""))
    [stage] = [one for one in state.fold(log.read(log.round_log(round_dir))).stages
               if one.id == "B1"]

    assert commission_block._systems_line(stage, settings.load(), "proj-a", "work") == [
        "target systems: windows: prove the fix on win-box with moxi remote run"]


def test_a_stage_with_no_target_system_gets_no_line(round_dir, capsys):
    ready(round_dir)

    said = commission(capsys).splitlines()

    assert not any(line.startswith("target systems:") for line in said)


def test_a_repo_with_generated_files_gives_the_builder_merge_target_and_when(
        round_dir, write_config, capsys):
    write_config("""\
        [projects.proj-a]
        check = { command = "true", timeout_s = 60 }
        generated_files = { paths = ["out/*"], commands = ["make out"] }
        """)
    ready(round_dir)

    said = commission(capsys).splitlines()

    at = said.index("you run 5 commands, from the worktree: moxi rounds claim (first), "
                    "moxi rounds next, moxi rounds check, moxi rounds merge-target, "
                    "moxi rounds finish")
    assert said[at + 1] == ("moxi rounds merge-target: to bring main into the branch; it "
                            "rebuilds the generated files a merge leaves conflicted")


GATED = """\
    [projects.proj-a]
    check = {{ command = "true", precheck = "gate --base {{base}}", precheck_run = "part {{part}}", settings = "settings"{more} }}
    """


def test_a_repo_whose_gate_applies_tells_the_builder_to_run_the_pre_check_first(
        round_dir, write_config, capsys):
    write_config(GATED.format(more=""))
    ready(round_dir)

    said = commission(capsys).splitlines()

    at = said.index("you run 5 commands, from the worktree: moxi rounds claim (first), "
                    "moxi rounds next, moxi rounds precheck, moxi rounds check, "
                    "moxi rounds finish")
    assert said[at + 1] == (f"before moxi rounds check, run moxi rounds precheck {ROUND} B1 "
                            "until it says nothing is owed")


@pytest.mark.parametrize("since, told", [("base", True), ("later", False)])
def test_a_gate_from_the_base_applies_and_one_from_a_later_commit_does_not(
        round_dir, repo, write_config, capsys, since, told):
    commits = {"base": repo.rev("main")}
    repo.switch("later", new_from="main")
    commits["later"] = repo.commit("later.txt", "a commit the base does not hold")
    repo.switch("main")
    write_config(GATED.format(more=f', precheck_from = "{commits[since]}"'))
    ready(round_dir)

    said = commission(capsys)

    assert ("moxi rounds precheck" in said) is told
    assert ("you run 5 commands" if told else "you run four commands") in said


def test_a_repo_with_no_gate_tells_nothing_of_the_pre_check(round_dir, write_config,
                                                            capsys):
    write_config("""\
        [projects.proj-a]
        check = { command = "true" }
        """)
    ready(round_dir)

    assert "precheck" not in commission(capsys)


def test_a_declared_check_and_the_repos_brief_lines_reach_the_block(
        round_dir, write_config, capsys):
    write_config("""\
        [projects.proj-a]
        check = { command = "true", timeout_s = 60 }
        brief = ["Keep test data made up.", "Run tests bounded."]
        """)
    ready(round_dir)

    said = commission(capsys).splitlines()

    assert ("you run four commands, from the worktree: moxi rounds claim (first), "
            "moxi rounds next, "
            "moxi rounds check, moxi rounds finish") in said
    assert any(line.startswith("finish: merge into main, by builder, after its "
                               "verification is recorded publishable by the checker and "
                               "the check passes at the tip.") for line in said)
    blank = said.index("")
    assert said[blank - 2:blank] == ["Keep test data made up.", "Run tests bounded."]


@pytest.mark.parametrize("command_set, told", [(True, True), (False, False)])
def test_the_finish_line_waits_for_the_render_step_where_the_build_may_owe_it(
        round_dir, write_config, capsys, monkeypatch, command_set, told):
    from moxi_rounds import settings as own

    monkeypatch.setattr(own, "has_render_command", lambda _settings, _repo: command_set)
    write_config("""\
        [projects.proj-a]
        check = { command = "true" }
        """)
    ready(round_dir)

    said = commission(capsys)

    assert ("finish: merge into main, by builder, after its verification is recorded "
            "publishable by the checker and the render step is done at the tip and the "
            "check passes at the tip." in said) is told


def test_the_default_brief_lines_come_first_and_the_repos_own_after_them(
        round_dir, write_config, capsys):
    write_config("""\
        [defaults]
        brief = ["Leave nothing running when you report.", "Run tests in place."]

        [projects.proj-a]
        brief = ["Keep test data made up."]
        """)
    ready(round_dir)

    said = commission(capsys).splitlines()

    blank = said.index("")
    assert said[blank - 3:blank] == ["Leave nothing running when you report.",
                                     "Run tests in place.", "Keep test data made up."]


def test_a_repo_with_no_brief_of_its_own_gets_the_default_lines_alone(
        round_dir, write_config, capsys):
    write_config("""\
        [defaults]
        brief = ["Leave nothing running when you report."]

        [projects.proj-a]
        trace = false
        """)
    ready(round_dir)

    said = commission(capsys).splitlines()

    blank = said.index("")
    assert said[blank - 2].startswith("skipped by the operator: ")
    assert said[blank - 1] == "Leave nothing running when you report."


# -- the rulings it gives ----------------------------------------------------------------

def test_the_block_gives_the_live_text_of_a_replaced_ruling_and_leaves_out_a_revoked_one(
        round_dir, capsys):
    first = rule()
    other = rule(text="Rows are sorted by name.", said="the operator's words")
    ready(round_dir, row(first), row(other))
    later = rule(text="Times are shown in UTC.", said="the operator's words", supersedes=first)
    rule(f"revoke:{other}")

    said = commission(capsys)

    assert f"  {later} replaces {first}  Times are shown in UTC. ({PTR})\n" in said
    assert SAID not in said and "Rows are sorted by name." not in said


def test_with_the_trace_check_on_the_block_gives_the_replacement_a_fold_cites(
        round_dir, write_config, capsys):
    write_config("""\
        [projects.proj-a]
        trace = true
        """)
    first = rule()
    later = rule(text="Times are shown in UTC.", said="the operator's words", supersedes=first)
    ready(round_dir, row(first), row(later))

    said = commission(capsys)

    assert f"  {later} replaces {first}  Times are shown in UTC. ({PTR})\n" in said
    assert SAID not in said


def test_a_row_for_another_stage_gives_its_ruling_to_that_stage_only(round_dir, capsys):
    first = rule()
    ready(round_dir, row(first, stages=["B2"]))

    assert "rulings this build follows: none\n" in commission(capsys)


def test_a_standing_ruling_in_the_repos_scope_that_no_row_cites_is_named_to_the_lead(
        round_dir, capsys):
    scoped = rule(target="proj-a", text="Logs are kept a year.", said="the operator's words", standing=True,
                  scope="proj-a")
    rule(target="proj-a", text="Pages load in a second.", said="the operator's words", standing=True,
         scope="proj-b")
    ready(round_dir)

    said = commission(capsys)

    assert f"not cited, check: {scoped} Logs are kept a year.\n" in said
    assert "Pages load in a second." not in said


# -- what changed since the block --------------------------------------------------------

def test_next_tells_a_build_each_correction_recorded_since_its_block(round_dir, capsys):
    first, other = rule(), rule(text="Rows are sorted by name.", said="the operator's words")
    ready(round_dir, row(first), row(other))
    commission(capsys)
    later = rule(text="Times are shown in UTC.", said="the operator's words", supersedes=first)
    taken = rule(f"revoke:{other}")
    elsewhere = rule(text="Only B2 pages scroll.", said="the operator's words", stages="B2")

    found = next_step.read(ROUND)
    said = next_step.as_text(found)

    assert (f"changed since your block: {later} replaces {first}: "
            "Times are shown in UTC.\n") in said
    assert (f"changed since your block: {taken} takes back {other}: "
            "Rows are sorted by name.\n") in said
    assert f"changed since your block: {elsewhere}" not in said
    [group] = [one for one in found["groups"] if one["stage"] == "B1"]
    assert [one["id"] for one in group["changed"]] == [later, taken]


def test_a_ruling_no_row_cites_is_told_once_a_version_cites_it(round_dir, capsys):
    # The block gives what the rows cite, so `next` tells only what the block would
    # give now: a new ruling reaches the build once a fold's row cites it.
    first = rule()
    ready(round_dir, row(first))
    commission(capsys)
    new = rule(text="Lists show twenty rows.", said="the operator's words")

    assert commission_block.changed(folded(round_dir), register(round_dir), "B1") == ()

    fold(round_dir, row(first), row(new))

    changed = commission_block.changed(folded(round_dir), register(round_dir), "B1")
    assert [one.ruling.id for one in changed] == [new]
    assert [one.ruling.id for one in tracing.given(
        folded(round_dir), register(round_dir), "B1")] == [first, new]


# -- a ruling of another round -----------------------------------------------------------

OTHER = "proj-a/other"
EARLIER = "2026-01-02T03:04:05Z"


@pytest.fixture
def other(round_dir, capsys):
    """`other`, a second round of the project, with a ruling of its own, C1, recorded
    a second before any block: a ruling of another log in the block's own second is
    told in case it came after."""
    opening.open_round(OTHER, description="another round", by="planner", flow="full",
                       at=EARLIER)
    capsys.readouterr()
    return rule(target=OTHER, text="Alerts wait out quiet hours.", at=EARLIER)


def test_the_block_gives_another_rounds_ruling_under_its_full_id(
        round_dir, other, capsys):
    ready(round_dir, row(f"{OTHER}:{other}"))

    said = commission(capsys)

    assert (f"rulings this build follows:\n  {OTHER}:{other}  Alerts wait out quiet "
            f"hours. ({PTR})\n      said: the operator's words\n") in said


def test_next_tells_a_build_when_another_rounds_cited_ruling_is_corrected(
        round_dir, other, capsys):
    unrelated = rule(target=OTHER, text="Rows are sorted by name.", at=EARLIER)
    ready(round_dir, row(f"{OTHER}:{other}"), row(f"{OTHER}:{unrelated}", stages=["B2"]))
    commission(capsys)
    later = rule(target=OTHER, text="Alerts wait an hour.", supersedes=other)
    taken = ruling.rule(OTHER, item=f"revoke:{unrelated}", record=PTR, by="planner").id

    found = next_step.read(ROUND)
    said = next_step.as_text(found)

    assert (f"changed since your block: {OTHER}:{later} replaces {OTHER}:{other}: "
            "Alerts wait an hour.\n") in said
    # The ruling taken back is cited for B2 alone, whose build is not open.
    assert f"takes back {OTHER}:{unrelated}" not in said
    [group] = [one for one in found["groups"] if one["stage"] == "B1"]
    assert [one["id"] for one in group["changed"]] == [f"{OTHER}:{later}"]
    assert taken not in [one["id"] for one in group["changed"]]


def test_a_cited_ruling_of_another_round_taken_back_is_told_and_no_longer_given(
        round_dir, other, capsys):
    ready(round_dir, row(f"{OTHER}:{other}"))
    commission(capsys)
    taken = ruling.rule(OTHER, item=f"revoke:{other}", record=PTR, by="planner").id

    said = next_step.as_text(next_step.read(ROUND))

    assert (f"changed since your block: {OTHER}:{taken} takes back {OTHER}:{other}: "
            "Alerts wait out quiet hours.\n") in said
    reader = tracing.rounds_of("proj-a", round_dir.parent)
    assert tracing.given(folded(round_dir), register(round_dir), "B1",
                         others=reader) == ()


# -- a round with no design --------------------------------------------------------------

@pytest.fixture
def fix_round(repo, tmp_path, capsys):
    """`a-fix` opened in the fix flow, which has no design step; returns its folder."""
    opening.open_round("proj-a/a-fix", description="a placeholder round", by="planner",
                       flow="fix")
    capsys.readouterr()
    return tmp_path / "notes" / "rounds" / "a-fix"


def commission_fix(capsys) -> str:
    assert main(["commission", "--finished-line", "quiet", "proj-a/a-fix", "--repo", "proj-a", "--branch", "work",
                 "--builder", "coder", "--kind", "work", "--slice", "1a=the log",
                 "--minutes", "30"]) == 0
    return capsys.readouterr().out


def test_with_no_design_the_block_and_next_give_the_rounds_rulings_for_the_stage(
        fix_round, capsys):
    first = rule(target="proj-a/a-fix")
    rule(target="proj-a", text="Logs are kept a year.", said="the operator's words", standing=True, scope="proj-a")

    said = commission_fix(capsys)

    assert (f"rulings this build follows:\n  {first}  {SAID} ({PTR})\n"
            "      said: the operator's words\n") in said
    assert "  S1  Logs are kept a year." not in said
    assert "not cited, check: S1 Logs are kept a year.\n" in said

    second = rule(target="proj-a/a-fix", text="Logs are JSON lines.", said="the operator's words")
    rule(target="proj-a", text="Logs are kept a month.", said="the operator's words", standing=True,
         supersedes="S1")
    taken = rule(f"revoke:{first}", target="proj-a/a-fix")

    found = next_step.read("proj-a/a-fix")
    [group] = [one for one in found["groups"] if one["stage"] == "B1"]
    assert [one["id"] for one in group["changed"]] == [second, taken]
    assert [(one["said"], one["answers"]) for one in group["changed"]] == [
        ("the operator's words", None), (None, None)]
    said = next_step.as_text(found)
    assert (f"changed since your block: {second}: Logs are JSON lines.\n"
            "      said: the operator's words\n") in said
    assert f"changed since your block: {taken} takes back {first}: {SAID}\n" in said
    assert "Logs are kept a month." not in said
    assert [one.ruling.id for one in tracing.given(
        state.fold(log.read(log.round_log(fix_round))), register(fix_round),
        "B1")] == [second]


def test_words_typed_by_the_recorder_are_marked_in_the_block_and_in_what_changed(
        fix_round, capsys):
    words = "Oui, « là » — d’accord"
    first = ruling.rule("proj-a/a-fix", text=SAID, said=words,
                        record="https://example.test/said", by="planner").id

    said = commission_fix(capsys)

    assert (f"rulings this build follows:\n  {first}  {SAID} (https://example.test/said)\n"
            f"      said (typed): {words}\n") in said

    second = ruling.rule("proj-a/a-fix", text="Logs are JSON lines.", said=words,
                         record="https://example.test/later", by="planner").id
    copied = rule(target="proj-a/a-fix", text="Logs are kept a year.")

    found = next_step.read("proj-a/a-fix")
    [group] = [one for one in found["groups"] if one["stage"] == "B1"]
    assert [(one["id"], one["said_from"]) for one in group["changed"]] == [
        (second, "typed"), (copied, "message")]
    said = next_step.as_text(found)
    assert (f"changed since your block: {second}: Logs are JSON lines.\n"
            f"      said (typed): {words}\n") in said
    assert (f"changed since your block: {copied}: Logs are kept a year.\n"
            "      said: the operator's words\n") in said


def test_a_ruling_in_the_block_is_given_with_the_question_and_the_option_it_chose(
        fix_round, capsys):
    asking.ask("proj-a/a-fix", "Which zone are times shown in?", origin=PTR, by="scout",
               options=["a=the reader's", "b=the server's"])
    picked = rule("Q1", target="proj-a/a-fix", text=None, chose="a")

    said = commission_fix(capsys)

    assert (f"rulings this build follows:\n  {picked}  the reader's ({PTR})\n"
            "      answers Q1: Which zone are times shown in?\n"
            "      chose a: the reader's\n") in said


def test_nothing_recorded_before_the_block_is_told_as_changed(round_dir, capsys):
    first = rule()
    ready(round_dir, row(first))
    commission(capsys)

    found = next_step.read(ROUND)

    [group] = [one for one in found["groups"] if one["stage"] == "B1"]
    assert group["changed"] == []
    assert "changed since your block" not in next_step.as_text(found)


def test_a_correction_of_a_standing_ruling_the_block_gave_is_told(round_dir, capsys):
    # Recorded a second before the block, as a register ruling of the block's own
    # second is told in case it came after.
    standing = rule(target="proj-a", text="Logs are kept a year.", said="the operator's words", standing=True,
                    at="2026-01-02T03:04:05Z")
    ready(round_dir, row(standing))
    commission(capsys)
    later = rule(target="proj-a", text="Logs are kept a month.", said="the operator's words", standing=True,
                 supersedes=standing)

    changed = commission_block.changed(folded(round_dir), register(round_dir), "B1")

    assert [(one.ruling.id, one.replaces) for one in changed] == [(later, standing)]


def test_a_stage_with_no_open_build_has_nothing_changed(round_dir):
    first = rule()
    ready(round_dir, row(first))
    rule(text="Times are shown in UTC.", said="the operator's words", supersedes=first)

    assert commission_block.changed(folded(round_dir), register(round_dir), "B1") == ()
    assert tracing.given(folded(round_dir), register(round_dir), "B1")[0].replaces == first


def test_the_level_line_is_there_only_for_a_kind_and_a_never_level_says_its_release():
    lines = commission_block._level_lines
    assert lines(None, name="p/r", stage="B2") == []
    assert lines({"kind": "work", "level": "normal", "rank": 3,
                  "as_set": {"runs": "batched"}}, name="p/r", stage="B2") == [
        "level: normal, kind work, rank 3"]
    assert lines({"kind": "backlog", "level": "parked", "rank": 0,
                  "as_set": {"runs": "never"}}, name="p/r", stage="B2") == [
        "level: parked, kind backlog, rank 0",
        "parked: nothing launches and the lander takes nothing of it until a lead "
        "releases it: moxi rounds mark p/r B2 --kind KIND --reason TEXT"]
