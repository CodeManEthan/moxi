"""Where a checker sends each open finding (`goes`), and the `fix` step that hands the
findings tagged `fix` to a fixer: the tag in a report's block and in the record, the
step's state, the wait it puts on `verify-build`, its group in `next`, its brief, its
launch, and a step of the user's own that is also called `fix`."""

from __future__ import annotations

import json
import shlex
from pathlib import Path

import pytest
from test_queue_read import Launcher, stand_in
from test_queue_read import job as queue_job

from moxi_rounds import (board, briefing, builds, checking, findings, fix_step, flows,
                         log, next_step, notices, opening, render_step, report_block,
                         showing, skips, step_launch, step_workers, steps, verdicts)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, BadBlock, Refused

HEAD = "a" * 40
LATER_HEAD = "c" * 40
AT = "2026-01-02T03:04:05Z"
#: The id of a report's n-th finding.
L = {n: f"L{n}" for n in range(1, 10)}


# -- the tag in a report's block ---------------------------------------------------------

def block(tmp_path, kind, *listed, verdict="fold-first", name="report.md") -> Path:
    """A report of `kind` (`build`, `step`, `render` or `design`) listing the findings
    `listed`, each a dict of its keys, written as TOML."""
    top = {"build": ['kind = "build"', 'switches = "none"'],
           "step": ['kind = "step"', 'step = "a-step"'],
           "render": ['kind = "step"', 'step = "render"'],
           "design": ['kind = "design"']}[kind]
    top += [f'verdict = "{verdict}"', 'pass = "full"', 'by = "critic"',
            'model = "a-model"']
    top += (["design = 1", 'exists = "searched"'] if kind == "design"
            else ['stage = "B1"', f'head = "{HEAD}"'])
    lines = ["# A report", "", "```toml rounds", *top]
    for one in listed:
        keys = {"text": "a finding", **one}
        if kind == "render":
            keys.setdefault("page", "notes")
        lines += ["", "[[finding]]", *(f"{key} = {json.dumps(value)}"
                                       for key, value in keys.items())]
    path = tmp_path / name
    path.write_text("\n".join([*lines, "```", ""]), encoding="utf-8")
    return path


def open_one(id_=L[1], severity="major", **more) -> dict:
    return {"id": id_, "severity": severity, "state": "open", **more}


def refusal(path, **how) -> str:
    with pytest.raises(BadBlock) as error:
        report_block.read(path, **how)
    return str(error.value)


KINDS = ("build", "step", "render")


@pytest.mark.parametrize("kind", KINDS)
def test_an_open_finding_of_a_build_or_step_report_must_say_where_it_goes(tmp_path, kind):
    path = block(tmp_path, kind, open_one())

    said = refusal(path)

    assert f"the open finding {L[1]} says nowhere it goes" in said
    assert "add goes = one of fix, design, question, later" in said
    lines = path.read_text(encoding="utf-8").splitlines()
    assert f"line {lines.index('[[finding]]') + 1}" in said


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("word", report_block.GOES)
def test_each_of_the_four_words_is_read(tmp_path, kind, word):
    severity = "minor" if word == "later" else "major"
    path = block(tmp_path, kind, open_one(severity=severity, goes=word),
                 open_one(L[2], "blocker", goes="fix"))

    first, _second = report_block.read(path).findings

    assert first.goes == word


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("word", ["elsewhere", "lead"])
def test_another_word_and_the_lead_s_own_are_refused(tmp_path, kind, word):
    said = refusal(block(tmp_path, kind, open_one(goes=word)))

    assert f'`goes` is "{word}", which is none of fix | design | question | later' in said


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("severity", ["blocker", "major"])
def test_later_is_refused_on_a_blocker_and_a_major(tmp_path, kind, severity):
    said = refusal(block(tmp_path, kind, open_one(severity=severity, goes="later"),
                         open_one(L[2], "blocker", goes="fix")))

    assert (f"the open {severity} {L[1]} goes later: an open {severity} keeps the build "
            "from publishable, so one left for later would hold it for ever") in said


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("severity", ["minor", "note"])
def test_later_is_taken_on_a_minor_and_a_note(tmp_path, kind, severity):
    path = block(tmp_path, kind, open_one(severity=severity, goes="later"),
                 open_one(L[2], "blocker", goes="fix"))

    assert [one.goes for one in report_block.read(path).findings] == ["later", "fix"]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("state_", ["fixed", "no-action"])
def test_goes_is_refused_on_a_finding_that_is_not_open(tmp_path, kind, state_):
    said = refusal(block(tmp_path, kind, {"id": L[1], "severity": "minor",
                                          "state": state_, "goes": "fix"},
                         open_one(L[2], "blocker", goes="fix")))

    assert (f"the finding {L[1]} is {state_} and gives `goes`, which only an open finding "
            "has") in said


def test_goes_is_refused_in_a_design_report(tmp_path):
    said = refusal(block(tmp_path, "design", open_one(goes="fix")))

    assert ("is not a key of this `[[finding]]`: `goes` is a key of a finding of a "
            "build or step report only") in said


@pytest.mark.parametrize("kind", KINDS)
def test_a_reread_of_a_report_without_it_reads_the_lead_s(tmp_path, kind):
    path = block(tmp_path, kind, open_one(),
                 {"id": L[2], "severity": "minor", "state": "fixed"})

    found = report_block.read(path, reread=True).findings

    assert [one.goes for one in found] == ["lead", None]


def test_the_empty_blocks_of_a_build_and_a_step_report_show_it_and_a_design_s_does_not():
    for kind in ("build", "step"):
        [said] = [line for line in report_block.empty(kind).splitlines()
                  if line.startswith("goes = ")]
        assert said.split("# ", 1)[1] == (
            "optional: fix | design | question | later; on an open finding only: who "
            "takes it next; later never on a blocker or a major")
    assert "goes" not in report_block.empty("design")


# -- the tag in the record ---------------------------------------------------------------

def event(n: int, type_: str, **fields) -> dict:
    return {"v": 1, "n": n, "at": AT, "actor": "planner", "type": type_, **fields}


def opened_event(flow: str = "fix", steps_=None) -> dict:
    return event(1, "round.opened", description="a placeholder round", flow=flow,
                 steps=flows.BUILT_IN[flow] if steps_ is None else steps_)


def commissioned(n: int, stage: str = "B1") -> dict:
    return event(n, "build.commissioned", stage=stage, repo="proj-a", branch="work",
                 base="b" * 40, target="main", builder="coder")


def found(id_, severity="major", state_="open", goes=None) -> dict:
    one = {"id": id_, "severity": severity, "state": state_, "text": f"the text of {id_}"}
    if goes is not None:
        one["goes"] = goes
    return one


def verdict(n: int, *listed, word="fold-first", head=HEAD, kind="build", **more) -> dict:
    return event(n, "verdict.recorded", kind=kind, verdict=word, stage="B1", head=head,
                 merge_base=None, by="critic", model="a-model", report="report.md",
                 findings=list(listed), **more)


def folded(*events, flow="fix", steps_=None) -> states.State:
    return states.fold([opened_event(flow, steps_), *events])


def test_the_verdict_s_event_keeps_where_each_open_finding_goes(tmp_path):
    path = block(tmp_path, "build", open_one(goes="fix"),
                 open_one(L[2], "minor", goes="later"),
                 {"id": L[3], "severity": "minor", "state": "fixed"})

    said = verdicts.lists(report_block.read(path))["findings"]

    assert [one.get("goes") for one in said] == ["fix", "later", None]


def test_the_newest_report_that_lists_a_finding_decides_where_it_goes():
    state = folded(commissioned(2),
                   verdict(3, found(L[1], goes="design"), found(L[2], "minor", goes="fix")),
                   verdict(4, found(L[1], goes="fix"),
                           found(L[2], "minor", "fixed")))

    held = findings.of_stage(state, "B1")

    assert [(one.id, one.state, one.goes) for one in held] == [
        (L[1], "open", "fix"), (L[2], "fixed", None)]
    assert held[0].data()["goes"] == "fix"


def test_a_log_written_before_reads_an_open_finding_as_the_lead_s():
    state = folded(commissioned(2), verdict(3, found(L[1]), found(L[2], "minor", "fixed")))

    assert [one.goes for one in findings.of_stage(state, "B1")] == ["lead", None]


def test_a_lead_s_mark_of_a_finding_fixed_takes_its_goes_away():
    state = folded(commissioned(2), verdict(3, found(L[1], "minor", goes="later")),
                   event(4, "finding.marked", id=f"B1.{L[1]}", state="fixed",
                         commits=["d" * 40]))

    [one] = findings.of_stage(state, "B1")
    assert (one.state, one.goes) == ("fixed", None)


# -- the step's state --------------------------------------------------------------------

def seen(head=HEAD, **more) -> dict:
    """What a caller read of B1 at the tip `head`: building, clean, no commit since the
    newest verdict, the render step not owed."""
    read = {"state": "building", "tip": head, "head": head, "clean": True, "since": (),
            "render": render_step.Owed(owed=False, why="nothing owes it"), **more}
    return {"B1": steps.Seen(**read)}


def fix_of(state, **how) -> steps.Step | None:
    return steps.one(state, "fix", "B1", name="proj-a/a-round",
                     seen=how.pop("seen", seen()), **how)


def verify_of(state, **how) -> steps.Step:
    return steps.one(state, "verify-build", "B1", name="proj-a/a-round",
                     seen=how.pop("seen", seen()), **how)


def test_with_no_build_the_step_is_not_due():
    assert fix_of(folded()) is None or fix_of(folded()).state == steps.NOT_DUE
    state = folded(event(2, "stage.declared", id="B1", repo="proj-a", branch="work",
                         after=[]))
    assert fix_of(state).state == steps.NOT_DUE


def test_with_a_build_and_no_build_verdict_the_step_is_not_due():
    state = folded(commissioned(2),
                   verdict(3, found(L[1], goes="fix"), kind="step", step="a-step"))

    assert fix_of(state).state == steps.NOT_DUE


@pytest.mark.parametrize("listed", [
    [found(L[1], goes="fix"), found(L[2], "minor", goes="fix")],
    [found(L[1], goes="fix"), found(L[2], "minor", goes="later")],
])
def test_a_report_sent_back_with_code_fixes_makes_it_ready_at_the_tip(listed):
    state = folded(commissioned(2), verdict(3, *listed))

    step = fix_of(state)

    assert (step.state, step.waits) == (steps.READY, ())
    assert step.entry == {"step": "fix", "by": "builder", "model": "second"}


@pytest.mark.parametrize("other, said", [
    (found(L[2], goes="design"), f"{L[2]} (design)"),
    (found(L[2], goes="question"), f"{L[2]} (question)"),
    (found(L[2]), f"{L[2]} (lead)"),
])
def test_a_finding_the_lead_settles_makes_it_wait_on_the_lead(other, said):
    state = folded(commissioned(2), verdict(3, found(L[1], goes="fix"), other,
                                            found(L[3], "minor", goes="later")))

    step = fix_of(state)

    assert step.state == steps.WAITING
    [wait] = step.waits
    assert wait.kind == steps.FIX_UNSETTLED
    assert (f"the report that read aaaaaaa sent B1 back with findings the lead "
            f"settles before the fix: {said}; the fixer's one brief waits until the "
            "whole report is settled") == wait.reason
    assert wait.fix == "moxi rounds next proj-a/a-round"


def test_findings_left_for_later_only_make_it_wait_on_the_lead():
    state = folded(commissioned(2), verdict(3, found(L[1], "minor", goes="later"),
                                            found(L[2], "note", goes="later")))

    [wait] = fix_of(state).waits

    assert wait.kind == steps.FIX_LATER_ONLY
    assert (f"findings left for later only ({L[1]}, {L[2]}): the lead's to settle"
            in wait.reason)


def test_a_report_sent_back_with_nothing_open_makes_it_wait_on_the_lead():
    state = folded(commissioned(2), verdict(3, found(L[1], "minor", "fixed")))

    step = fix_of(state)

    assert step.state == steps.WAITING
    assert [one.kind for one in step.waits] == [steps.FIX_NOTHING_OPEN]


def test_once_the_tip_moves_it_is_done_and_a_second_report_there_owes_it_again():
    sent_back = verdict(3, found(L[1], goes="fix"))
    state = folded(commissioned(2), sent_back)

    assert fix_of(state, seen=seen(LATER_HEAD)).state == steps.DONE

    again = folded(commissioned(2), sent_back,
                   verdict(4, found(L[1], goes="design"), head=LATER_HEAD))
    assert fix_of(again, seen=seen(LATER_HEAD)).state == steps.WAITING
    assert fix_of(again).state == steps.DONE


@pytest.mark.parametrize("tip", [HEAD, LATER_HEAD])
def test_a_publishable_verdict_makes_it_done_at_whatever_tip(tip):
    state = folded(commissioned(2), verdict(3, found(L[1], goes="fix")),
                   verdict(4, found(L[1], "major", "fixed"), word="publishable"))

    assert fix_of(state, seen=seen(tip)).state == steps.DONE


def test_a_finished_build_s_fix_is_done():
    state = folded(commissioned(2), verdict(3, found(L[1], goes="fix")),
                   event(4, "finish.done", stage="B1", tip=HEAD))

    assert fix_of(state).state == steps.DONE


def test_a_stage_dropped_and_commissioned_again_reads_its_new_build_only():
    state = folded(commissioned(2), verdict(3, found(L[1], goes="fix")),
                   event(4, "build.dropped", stage="B1"), commissioned(5))

    assert fix_of(state).state == steps.NOT_DUE


def skip(n: int, step: str) -> dict:
    """The operator's skip of `step` for B1, as `rule` records it."""
    return event(n, "ruling.recorded", id=f"R{n}", rules=skips.item(step, "B1"),
                 record="comms:1")


def test_where_verify_build_is_skipped_the_fix_is_done():
    state = folded(commissioned(2), verdict(3, found(L[1], goes="fix")),
                   skip(4, "verify-build"))

    assert verify_of(state).state == steps.SKIPPED
    assert fix_of(state).state == steps.DONE


def test_a_skipped_fix_leaves_verify_build_waiting_for_nothing_on_its_account():
    state = folded(commissioned(2), verdict(3, found(L[1], goes="design")))
    assert [one.kind for one in verify_of(state).waits] == [steps.OWES_FIX]

    skipped = states.fold([*state.history, skip(4, "fix")])

    assert fix_of(skipped).state == steps.SKIPPED
    assert (verify_of(skipped).state, verify_of(skipped).waits) == (steps.READY, ())
    assert skips.parse(skips.item("fix", "B1")) == ("fix", "B1")
    with pytest.raises(BadArgument, match="fix is skipped for one stage"):
        skips.parse("skip:fix")


def test_a_flow_without_verify_build_has_no_fix_step():
    own_flow = [{"step": "build", "by": "builder"}, {"step": "finish", "by": "builder"}]
    state = folded(commissioned(2), verdict(3, found(L[1], goes="fix")),
                   steps_=own_flow)

    assert fix_of(state) is None
    assert "fix" not in dict(steps.order(own_flow))


def test_with_git_not_read_it_waits_on_that_read():
    state = folded(commissioned(2), verdict(3, found(L[1], goes="fix")))

    step = fix_of(state, seen=None)

    assert (step.state, step.unread) == (steps.WAITING, True)
    assert "whether B1 owes a fix at its tip is read from git" in step.waits[0].reason


def test_a_build_that_can_t_be_read_waits_on_its_problem():
    from moxi_rounds.errors import Unmet

    problem = Unmet("the repo can't be read", "moxi rounds doctor")
    state = folded(commissioned(2), verdict(3, found(L[1], goes="fix")))

    step = fix_of(state, seen={"B1": steps.Seen(problem=problem)})

    assert (step.state, step.waits) == (steps.WAITING, (problem,))


# -- the re-check waits ------------------------------------------------------------------

@pytest.mark.parametrize("listed", [[found(L[1], goes="fix")], [found(L[1])],
                                    [found(L[1], "minor", goes="later")]])
def test_verify_build_waits_while_the_fix_is_owed_and_is_ready_once_the_tip_moves(listed):
    state = folded(commissioned(2), verdict(3, *listed))

    step = verify_of(state)

    assert step.state == steps.WAITING
    [wait] = step.waits
    assert wait.kind == steps.OWES_FIX
    assert ("the report that read aaaaaaa sent B1 back, and its fix is owed before a "
            "re-check: no re-check is asked for at the tip it judged") == wait.reason
    moved = verify_of(state, seen=seen(LATER_HEAD, since=("d" * 40,)))
    assert (moved.state, moved.waits) == (steps.READY, ())


@pytest.mark.parametrize("flow", sorted(
    name for name, entries in flows.BUILT_IN.items() if flows.has(entries, "fix")))
def test_after_a_publishable_verdict_finish_is_the_stage_s_step_in_each_built_in_flow(
        flow):
    state = folded(event(2, "stage.declared", id="B1", repo="proj-a", branch="work",
                         after=[]),
                   commissioned(3), verdict(4, found(L[1], goes="fix")),
                   verdict(5, found(L[1], "major", "fixed"), word="publishable"),
                   flow=flow)

    first = next(one for one in steps.of(state, seen=seen())
                 if one.stage == "B1" and not one.settled)

    assert first.step == "finish"
    assert [one.step for one in steps.of(state, seen=seen()) if one.stage == "B1"][-2:] \
        == ["fix", "finish"]


def test_once_the_build_is_finished_the_close_waits_on_no_fix():
    state = folded(event(2, "stage.declared", id="B1", repo="proj-a", branch="work",
                         after=[]),
                   commissioned(3), verdict(4, found(L[1], goes="fix")),
                   event(5, "finish.done", stage="B1", tip=HEAD))

    assert [one.step for one in steps.of(state, seen=seen())
            if one.stage == "B1" and not one.settled] == []


# -- next, the brief and the launch, on a real build ------------------------------------

ROUND = "proj-a/a-fix"


@pytest.fixture
def building(git_repo, tmp_path, write_config, capsys):
    """`building(flow="fix")`: `proj-a` rooted at the test's git repo with its notes in
    a folder whose name has a space, `a-fix` opened in that flow with `planner` its
    lead, and B1 commissioned on `work` to `coder` with one commit. Returns `(round
    folder, the worktree's repo)`."""
    from moxi import cli

    from moxi_rounds import commissioning

    def build_on(flow: str = "fix"):
        write_config(FLOWS)
        assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
        assert cli.main(["projects", "set", "proj-a", "--notes-root",
                         str(tmp_path / "my notes")]) == 0
        opening.open_round(ROUND, description="a placeholder round", by="planner",
                           flow=flow, lead="planner")
        round_dir = tmp_path / "my notes" / "rounds" / "a-fix"
        log.append(log.round_log(round_dir), "stage.declared",
                   {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
                   by="planner")
        made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
        tree = type(git_repo)(made.worktree)
        tree.commit("work.txt", "the work")
        capsys.readouterr()
        return round_dir, tree

    return build_on


@pytest.fixture
def built(building):
    return building()


#: A flow that lists `fix` to name its own fixer and tier, and one with a step of the
#: user's own called `fix`.
FLOWS = """
    [flows.named]
    steps = [
      { step = "build", by = "builder", model = "second" },
      { step = "verify-build", by = "checker", model = "third" },
      { step = "fix", by = "fixer", model = "third" },
      { step = "finish", by = "builder" },
    ]

    [flows.mine]
    steps = [
      { step = "build", by = "builder" },
      { step = "verify-build", by = "checker" },
      { step = "fix", does = "report", before = "finish", by = "reviewer" },
      { step = "finish", by = "builder" },
    ]
"""


def build_report(round_dir, head, *listed, name="check-b1.md", word="fold-first"):
    """A build report of B1 read at `head` listing `listed`, each `(id, severity,
    state, goes)`, `goes` None for none."""
    lines = ["# A check", "", "```toml rounds", 'kind = "build"', 'switches = "none"',
             f'verdict = "{word}"', 'pass = "full"', 'by = "critic"', 'model = "opus"',
             'stage = "B1"', f'head = "{head}"']
    for id_, severity, state_, goes in listed:
        lines += ["", "[[finding]]", f'id = "{id_}"', f'severity = "{severity}"',
                  f'state = "{state_}"', f'text = "the text of {id_}"']
        if goes is not None:
            lines.append(f'goes = "{goes}"')
    path = round_dir / name
    path.write_text("\n".join([*lines, "```", ""]), encoding="utf-8")
    return path


SENT_BACK = ((L[1], "major", "open", "fix"), (L[2], "minor", "open", "fix"),
             (L[3], "minor", "open", "later"))


def read_next() -> dict:
    return next_step.read(ROUND, settings=own.load(), run_trial=False)


def group_of(said: dict, step: str) -> dict | None:
    return next((one for one in said["groups"]
                 if (one["step"], one["stage"]) == (step, "B1")), None)


def words(line: str) -> list[str]:
    """A printed command split as its shell does: POSIX words, or PowerShell's single
    quotes, which keep a backslash as it is, as POSIX single quotes do."""
    return shlex.split(line, posix=True)


def test_a_stage_sent_back_shows_fix_ready_with_the_brief_command(built, capsys):
    round_dir, tree = built
    verdicts.record(ROUND, build_report(round_dir, tree.rev(), *SENT_BACK), by="critic")

    said = read_next()

    fixing = group_of(said, "fix")
    report = str(round_dir / "check-b1.md")
    assert (fixing["state"], fixing["by"], fixing["tier"], fixing["waits"]) == (
        steps.READY, "builder", "second", [])
    assert fixing["then"] == [fix_step.brief_line(ROUND, "B1", report)]
    assert words(fixing["then"][0])[2:] == ["brief", ROUND, "B1", "--role", "fix",
                                            "--report", report, "--goes", "fix"]
    verify = group_of(said, "verify-build") or steps.one(
        states.fold(log.read(log.round_log(round_dir))), "verify-build", "B1",
        name=ROUND, seen=checking.seen_of(states.fold(log.read(log.round_log(
            round_dir))), ROUND, settings=own.load())).data()
    assert [one["reason"] for one in verify["waits"]][0].startswith(
        f"the report that read {tree.rev()[:7]} sent B1 back, and its fix is owed")
    text = next_step.as_text(said)
    assert f"then:  {fixing['then'][0]}" in text
    data = json.loads(next_step.as_json(said))
    assert group_of(data, "fix")["then"] == fixing["then"]
    capsys.readouterr()

    # The command, run as printed, writes the brief: the fix findings alone, in order.
    assert main(words(fixing["then"][0])[2:]) == 0
    [path] = [Path(line) for line in capsys.readouterr().out.splitlines()]
    text = path.read_text(encoding="utf-8")
    findings_part = text.split("## Findings\n\n", 1)[1].split("\n## ", 1)[0]
    assert findings_part == (
        f"The open findings the checker sent to a fixer, from {report}:\n\n"
        f"1. {L[1]} (major): the text of {L[1]}\n2. {L[2]} (minor): the text of {L[2]}\n\n"
        f"left for later by the checker: {L[3]}; do not fix them\n")
    assert briefing.FIX_GOES_STOP_LINE in text and briefing.FIX_STOP_LINE not in text


def test_a_question_found_sends_the_fix_and_the_re_check_to_the_lead_until_a_new_report(
        built):
    round_dir, tree = built
    head = tree.rev()
    verdicts.record(ROUND, build_report(round_dir, head, *SENT_BACK), by="critic")
    asked = ((L[1], "major", "open", "fix"), (L[2], "minor", "open", "question"),
             (L[3], "minor", "open", "later"))
    verdicts.record(ROUND, build_report(round_dir, head, *asked, name="again.md"),
                    by="critic")

    said = read_next()

    fixing = group_of(said, "fix")
    assert fixing["state"] == steps.WAITING
    assert [one["reason"] for one in fixing["waits"]] == [
        f"the report that read {head[:7]} sent B1 back with findings the lead settles "
        f"before the fix: {L[2]} (question); the fixer's one brief waits until the whole "
        "report is settled"]
    state = states.fold(log.read(log.round_log(round_dir)))
    read = checking.seen_of(state, ROUND, settings=own.load())
    verify = steps.one(state, "verify-build", "B1", name=ROUND, seen=read)
    assert (verify.state, [one.kind for one in verify.waits]) == (
        steps.WAITING, [steps.OWES_FIX])
    # A check brief can still be written, and a checker's new report at the same head,
    # the question settled as no fix, is recorded and decides.
    assert briefing.write(ROUND, "B1", role="check", by="planner").briefs
    settled = ((L[1], "major", "open", "fix"), (L[2], "minor", "no-action", None),
               (L[3], "minor", "open", "later"))
    verdicts.record(ROUND, build_report(round_dir, head, *settled, name="third.md"),
                    by="critic")
    assert group_of(read_next(), "fix")["state"] == steps.READY

    # A commit moves the tip: the fix is done, and the re-check is asked for.
    tree.commit("fix.txt", "the fix")
    said = read_next()
    assert group_of(said, "fix") is None
    state = states.fold(log.read(log.round_log(round_dir)))
    read = checking.seen_of(state, ROUND, settings=own.load())
    assert steps.one(state, "fix", "B1", name=ROUND, seen=read).state == steps.DONE
    assert steps.one(state, "verify-build", "B1", name=ROUND,
                     seen=read).state == steps.READY


def test_a_stage_that_declared_its_slices_prints_the_mark_that_sizes_a_brief(
        git_repo, tmp_path, capsys):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    assert main(["commission", "--finished-line", "quiet", ROUND, "--repo", "proj-a", "--branch", "work",
                 "--builder", "coder", "--kind", "work", "--slice", "1a=the log",
                 "--minutes", "30"]) == 0
    round_dir = tmp_path / "notes" / "rounds" / "a-fix"
    state = states.fold(log.read(log.round_log(round_dir)))
    worktree = builds.current(state, "B1")
    place = checking.commission_of(state, worktree)["worktree"]
    tree = type(git_repo)(Path(place).expanduser())
    tree.commit("work.txt", "the work")
    verdicts.record(ROUND, build_report(round_dir, tree.rev(), *SENT_BACK), by="critic")

    fixing = group_of(read_next(), "fix")

    assert fixing["then"] == [f"write the fix's brief of each slice and size it: "
                              f"moxi rounds mark {ROUND} B1 --brief FILE"]
    with pytest.raises(Refused, match="declared its slices"):
        briefing.write(ROUND, "B1", role="fix", by="planner",
                       report=round_dir / "check-b1.md", goes="fix")


def test_a_queued_fix_is_given_by_queue_work_while_ready_and_launches_in_the_worktree(
        built, capsys):
    round_dir, tree = built
    verdicts.record(ROUND, build_report(round_dir, tree.rev(), *SENT_BACK), by="critic")
    brief = round_dir / "fix-brief.md"
    brief.write_text('# A brief\n\n```toml rounds\nstage = "B1"\n```\n', encoding="utf-8")

    assert main(["mark", ROUND, "B1", "--step", "fix", "--queued", "--brief",
                 str(brief)]) == 0
    capsys.readouterr()

    [row] = [one for one in step_launch.queue_work() if one["step"] == "fix"]
    assert (row["stage"], row["role"], row["brief"]) == ("B1", "builder", str(brief))
    launch = step_launch.step_launch(ROUND, "fix", "B1")
    state = states.fold(log.read(log.round_log(round_dir)))
    worktree = checking.commission_of(state, builds.current(state, "B1"))["worktree"]
    assert (launch["cwd"], launch["work"], launch["role"], launch["tier"],
            launch["branch"]) == (str(Path(worktree).expanduser()), "build", "builder",
                                  "second", "work")

    assert main(["mark", ROUND, "B1", "--step", "fix", "--worker", "fixer-1"]) == 0
    assert [one for one in step_launch.queue_work() if one["step"] == "fix"] == []
    assert [(one.step, one.worker) for one in step_workers.of_round(
        states.fold(log.read(log.round_log(round_dir))))] == [("fix", "fixer-1")]

    assert main(["mark", ROUND, "B1", "--step", "fix", "--queued", "--brief",
                 str(brief)]) == 0
    tree.commit("fix.txt", "the fix")
    assert [one for one in step_launch.queue_work() if one["step"] == "fix"] == []


def test_queue_work_gives_the_fix_then_nothing_while_its_job_works_then_the_re_check(
        built, capsys, monkeypatch):
    round_dir, tree = built
    verdicts.record(ROUND, build_report(round_dir, tree.rev(), *SENT_BACK), by="critic")
    for step, more in (("fix", ""), ("verify-build", 'verify = "build"\n')):
        brief = round_dir / f"{step}-brief.md"
        brief.write_text(f'# A brief\n\n```toml rounds\nstage = "B1"\n{more}```\n',
                         encoding="utf-8")
        assert main(["mark", ROUND, "B1", "--step", step, "--queued", "--brief",
                     str(brief)]) == 0
    capsys.readouterr()
    launcher = stand_in(monkeypatch)

    def given() -> list[str]:
        return [one["step"] for one in step_launch.queue_work()]

    assert given() == ["fix"]
    launcher.jobs = [queue_job("fix-1", "waiting", name=ROUND, step="fix")]
    assert given() == ["fix"]
    tree.commit("fix.txt", "the fix")
    assert given() == []
    launcher.jobs = [queue_job("fix-1", "done", name=ROUND, step="fix",
                               ended_at=log.stamp())]
    assert given() == ["verify-build"]


def test_a_flow_that_lists_fix_gives_its_own_fixer_and_tier(building):
    round_dir, tree = building("named")
    verdicts.record(ROUND, build_report(round_dir, tree.rev(), *SENT_BACK), by="critic")

    fixing = group_of(read_next(), "fix")
    launch = step_launch.step_launch(ROUND, "fix", "B1")

    assert (fixing["by"], fixing["tier"]) == ("fixer", "third")
    assert (launch["role"], launch["tier"], launch["work"]) == ("fixer", "third", "build")


def test_show_lists_the_findings_left_for_later_of_their_build(built):
    round_dir, tree = built
    found = showing.show(ROUND, settings=own.load(), refresh=False)
    assert "left for later" not in showing.as_text(found)
    verdicts.record(ROUND, build_report(round_dir, tree.rev(), *SENT_BACK), by="critic")

    found = showing.show(ROUND, settings=own.load(), refresh=False)
    text = showing.as_text(found)

    assert (f"    left for later:\n      finding B1.{L[3]}: minor, open: the text of "
            f"{L[3]}\n") in text
    [build] = json.loads(showing.as_json(found))["builds"]
    assert [(one["id"], one["goes"]) for one in build["later"]] == [(f"B1.{L[3]}", "later")]
    assert [one["goes"] for one in build["findings"]] == ["fix", "fix", "later"]


# -- the brief ---------------------------------------------------------------------------

def brief_text(round_dir, report, **more) -> list[str]:
    done = briefing.write(ROUND, "B1", role="fix", by="planner", report=report, **more)
    return [path.read_text(encoding="utf-8") for path in done.briefs]


def test_the_brief_with_goes_lists_only_the_fix_findings_and_names_the_others(built):
    round_dir, tree = built
    report = build_report(round_dir, tree.rev(), (L[1], "major", "open", "design"),
                          (L[2], "minor", "open", "fix"), (L[3], "note", "open", "later"),
                          (L[4], "major", "open", "fix"), (L[5], "minor", "open", None),
                          (L[6], "minor", "fixed", None))

    [text] = brief_text(round_dir, report, goes="fix")

    assert (f"The open findings the checker sent to a fixer, from {report}:\n\n"
            f"1. {L[2]} (minor): the text of {L[2]}\n"
            f"2. {L[4]} (major): the text of {L[4]}\n\n"
            f"left for later by the checker: {L[3]}; do not fix them\n\n"
            f"not yours: {L[1]} (design), {L[5]} (lead); the lead settles them\n") in text


def test_without_goes_the_brief_is_what_it_was(built):
    round_dir, tree = built
    report = build_report(round_dir, tree.rev(), (L[1], "major", "open", "design"),
                          (L[2], "minor", "open", "fix"), (L[3], "note", "open", "later"))

    [text] = brief_text(round_dir, report)

    assert (f"## Findings\n\nThe open findings, from {report}:\n\n"
            f"1. {L[1]} (major): the text of {L[1]}\n"
            f"2. {L[2]} (minor): the text of {L[2]}\n"
            f"3. {L[3]} (note): the text of {L[3]}\n\n## The stop\n\n"
            f"{briefing.FIX_STOP_LINE}\n") in text
    assert "left for later" not in text and "not yours" not in text


def test_the_split_brief_with_goes_splits_the_fix_findings_alone(built, tmp_path):
    round_dir, tree = built
    report = build_report(round_dir, tree.rev(), (L[1], "major", "open", "fix"),
                          (L[2], "minor", "open", "question"),
                          (L[3], "minor", "open", "fix"))
    slices = tmp_path / "slices.txt"
    slices.write_text(f"{L[1]}: the index\nL3: the docs\n", encoding="utf-8")

    first, second = brief_text(round_dir, report, slices=slices, goes="fix")

    assert f"- {L[1]} (major): the text of {L[1]}\n\nnot yours: {L[2]} (question)" in first
    assert f"- {L[3]} (minor): the text of {L[3]}" in second

    slices.write_text(f"{L[1]} {L[2]}: the index\nL3: the docs\n", encoding="utf-8")
    with pytest.raises(Refused) as error:
        brief_text(round_dir, report, slices=slices, goes="fix")
    assert (f"line 1 of {slices} names {L[2]}, which goes question, not fix"
            in str(error.value))


def test_the_brief_with_goes_refuses_a_report_with_no_fix_finding(built):
    round_dir, tree = built
    untagged = build_report(round_dir, tree.rev(), (L[1], "major", "open", None),
                            name="old.md")
    with pytest.raises(Refused) as error:
        brief_text(round_dir, untagged, goes="fix")
    assert ('lists no open finding with goes = "fix"' in str(error.value)
            and "leave --goes off" in str(error.value))

    tagged = build_report(round_dir, tree.rev(), (L[1], "major", "open", "design"))
    with pytest.raises(Refused) as error:
        brief_text(round_dir, tagged, goes="fix")
    assert "leave --goes off" not in str(error.value)
    assert f"moxi rounds next {ROUND}" in str(error.value)


@pytest.mark.parametrize("role, goes, said", [
    ("check", "fix", "--goes is given for a check, and only a fix takes it"),
    ("fix", "later", "--goes is 'later', and it takes the one word fix"),
])
def test_goes_is_refused_for_another_role_and_another_word(built, role, goes, said):
    round_dir, tree = built
    report = build_report(round_dir, tree.rev(), *SENT_BACK)

    with pytest.raises(BadArgument, match=said):
        briefing.write(ROUND, "B1", role=role, by="planner", report=report, goes=goes)


# -- a step of the user's own called fix -------------------------------------------------

def test_a_step_of_the_user_s_own_called_fix_stays_the_user_s(building):
    round_dir, tree = building("mine")
    state = states.fold(log.read(log.round_log(round_dir)))
    recorded = state.steps

    assert [name for name, _entry in steps.order(recorded)] == [
        "commission", "build", "check", "render", "verify-build", "fix", "finish",
        "ratify"]
    assert not fix_step.in_flow(recorded)
    entry = flows.entry_of(recorded, "fix")
    assert flows.is_user_step(entry)
    assert steps.row_of("fix", entry) is not steps.ROWS["fix"]
    assert "fix" in [one["id"] for one in board.columns([recorded])]
    assert "fix" not in [one["id"] for one in board.columns([flows.BUILT_IN["full"]])]

    verdicts.record(ROUND, build_report(round_dir, tree.rev(), *SENT_BACK), by="critic")
    state = states.fold(log.read(log.round_log(round_dir)))
    read = checking.seen_of(state, ROUND, settings=own.load())
    own_step = steps.one(state, "fix", "B1", name=ROUND, seen=read)
    assert own_step.owes == ("no report of the step fix of B1 is recorded",)
    verify = steps.one(state, "verify-build", "B1", name=ROUND, seen=read)
    assert steps.OWES_FIX not in [one.kind for one in verify.waits]
    group = next_step.group(showing.show(ROUND, settings=own.load(), refresh=False),
                            own_step, own.load()["models"], read)
    assert group["by"] == "reviewer"
    assert group["write"].endswith("its step 'fix'")
    found = showing.show(ROUND, settings=own.load(), refresh=False)
    assert step_launch.work_of("fix", found, group, None) == "fix"
    assert "reported" in notices._seen_inputs("fix", read["B1"], state)


def test_a_job_of_the_user_s_own_step_called_fix_holds_no_re_check_back(building,
                                                                        monkeypatch):
    round_dir, tree = building("mine")
    verdicts.record(ROUND, build_report(round_dir, tree.rev(), *SENT_BACK), by="critic")
    tree.commit("fix.txt", "the fix")
    stand_in(monkeypatch, Launcher([queue_job("own-1", "running", name=ROUND,
                                              step="fix")]))

    verify = group_of(read_next(), "verify-build")

    assert (verify["state"], verify["waits"], verify["jobs"]) == (steps.READY, [], [])


def test_a_step_of_the_user_s_own_called_fix_passes_the_config_check(write_config):
    write_config(FLOWS)

    flows.check(own.load())

    read = flows.read(own.load())
    assert flows.is_user_step(read["mine"][2]) and not flows.is_user_step(read["named"][2])


def test_a_flow_that_lists_fix_without_verify_build_is_refused(write_config):
    from moxi.config import ConfigError

    write_config("""
        [flows.odd]
        steps = [ { step = "build" }, { step = "fix" }, { step = "finish" } ]
    """)

    with pytest.raises(ConfigError, match="has `fix` and no `verify-build`"):
        flows.check(own.load())
