"""`next`: what it prints at each step of a round's design, that each command it prints
completes the step when run, that its data and its lines say the same, that it writes
nothing, and the empty blocks it prints."""

from __future__ import annotations

import json
import os
import shlex
import sys
import time
from pathlib import Path

import design_kit
import pytest
from conftest import operator_words
from moxi import times
from moxi_dev.testing import time_settings
from test_queue_read import Busy, Launcher, stand_in
from test_queue_read import job as queue_job
from test_show import leveled  # noqa: F401 -- fixtures
from test_switch_shown import finished as switch_stage_finished
from test_switch_shown import folded as switch_state
from test_switch_shown import install as install_switch
from test_switch_shown import shown as switch_shown

from moxi_rounds import (answer_block, asking, closing, commissioning, dropping, exists,
                         finished, freezing, heard, log, next_step, notices, opening, pointers,
                         report_block, ruling, showing, steps, verdicts)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, NoRound, Unreadable

ROUND = "proj-a/a-round"
ASKED = "Do agent-read times follow the settings?"
SAID = "Agent-read times follow the settings."
PTR = "comms:1234567"
#: An invented session moment, written in two parts so that no line spells a session's
#: pointer whole.
MOMENT = "0a1b2c3d@" + "2026-01-02T03:04Z"

#: How a printed command offers `--said`: given beside a pointer that is not a comms
#: message, and left out beside one.
SAID_UNLESS = "[--said SAID unless PTR is comms:<digits>]"

FLOWS = """\
    [flows.paper]
    steps = [ { step = "design", by = "lead", model = "second" },
              { step = "verify-design", by = "checker", model = "second" } ]

    [flows.read-first]
    steps = [
      { step = "design", by = "lead", reads = ["the notes of the last round", "the survey"] },
      { step = "verify-design", by = "checker", model = "second", reads = ["the rulings"] },
    ]
    """
ONE_HARNESS = """\
    [models]
    second = { claude = "model-two" }
    third = { claude = "model-three" }
    """
TWO_HARNESSES = """\
    [models]
    first = { claude = "model-one", codex = "model-a" }
    second = { claude = "model-two", codex = "model-b" }
    third = { claude = "model-three", codex = "model-c" }
    """
TRACED = """\
    [projects.proj-a]
    trace = true
    """


@pytest.fixture
def opened(tmp_path, add_project, write_config, capsys):
    """`opened(flow="full", config=...)`: open `a-round` of `proj-a` on that flow and
    return its folder."""
    add_project("proj-a", notes_root=tmp_path / "notes")

    def open_on(flow: str = "full", config: str = ""):
        write_config(FLOWS + config)
        opening.open_round(ROUND, description="a placeholder round", by="planner",
                           flow=flow)
        # Its finished line is on record, so no commission printed here asks for it.
        finished.write_line(ROUND, "quiet", by="planner")
        capsys.readouterr()
        return tmp_path / "notes" / "rounds" / "a-round"

    return open_on


@pytest.fixture(name="round_dir")
def round_dir_fixture(opened):
    return opened()


def question(id_, **more) -> str:
    lines = ["[[question]]", f'id = "{id_}"', f'text = "{ASKED}"']
    lines += [f"{key} = {value}" for key, value in more.items()]
    return "\n".join(lines)


def stage(id_, repo="proj-a") -> str:
    return "\n".join(["[[stage]]", f'id = "{id_}"', f'repo = "{repo}"',
                      f'branch = "branch-{id_.lower()}"', 'done_when = "tests"', "after = []", "",
                      "  [[stage.slice]]", '  id = "1a"', '  what = "a piece"',
                      "  minutes = 40"])


def row(id_) -> str:
    return "\n".join(["[[trace]]", f'id = "{id_}"', 'as = "carried"',
                      'where = "the index"'])


_drafts = iter(range(1, 1000))


def design(round_dir, *entries) -> None:
    text = (f"# A design\n\nDraft {next(_drafts)}.\n\n```toml rounds\n"
            + "\n\n".join(entries) + "\n```\n")
    (round_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(text)), encoding="utf-8")


#: A ruling search by words that no ruling of these tests matches, which a round
#: held to the ruling search declares.
SEARCH = '[[search]]\nwords = "zebrafinch"'


def fold(round_dir, *entries):
    design(round_dir, *entries, SEARCH)
    return freezing.freeze(ROUND, by="scout")


_reports = iter(range(1, 1000))


def report(round_dir, word="fold-first", *, version=1, pass_="full",
           model="a-model") -> Path:
    count = next(_reports)
    keys = ['kind = "design"', f'verdict = "{word}"', f'pass = "{pass_}"',
            'by = "critic"', f'model = "{model}"', f"design = {version}"]
    keys += ['exists = "searched"'] if pass_ == "full" else []
    path = round_dir / f"report-{count}.md"
    path.write_text(f"# A report\n\nPass {count}.\n\n```toml rounds\n"
                    + "\n".join(keys) + "\n```\n", encoding="utf-8")
    return path


def verdict(round_dir, word="fold-first", **how):
    return verdicts.record(ROUND, report(round_dir, word, **how), by="critic")


def rule(item=None, text=SAID, **more) -> str:
    if text is not None:
        more.setdefault("said", "the operator's words")
    return ruling.rule(ROUND, item=item, record=PTR, by="planner", text=text,
                       **more).id


def run(capsys, *argv) -> str:
    assert main(list(argv)) == 0
    return capsys.readouterr().out


def lines(capsys) -> list[str]:
    """What `next` prints for the round, in lines; its data says the same."""
    text = run(capsys, "next", ROUND)
    as_data = json.loads(run(capsys, "next", ROUND, "--json"))
    assert next_step.as_text(as_data) == text
    return text.splitlines()


def said(printed: list[str], label: str) -> list[str]:
    """What follows `label` on each line of `printed` that starts with it."""
    return [line[len(label):].strip() for line in printed if line.startswith(label)]


def commission_then(command: str) -> list[str]:
    """The `then` lines a commission prints when the round has no kind."""
    told = commissioning.printed_kind(states.State(), settings=own.load())
    lines = [f"{command} {told.words}"]
    if told.kinds:
        lines.append(told.kinds)
    return lines


def then_lines(commands: list[str]) -> list[str]:
    return [f"then:  {line}" for line in commands]


def do(capsys, command: str, **filled) -> str:
    """Run a command as `next` printed it, each placeholder in `filled` put in, with
    `--said SAID` where the pointer filled in is not a comms message."""
    by_message = pointers.shape(filled.get("PTR")) == pointers.COMMS
    command = command.replace(SAID_UNLESS, "" if by_message else "--said SAID")
    for word, value in filled.items():
        if " " in word:
            command = command.replace(word, shlex.quote(value))
    argv = [filled.get(word, word) for word in shlex.split(command)]
    assert argv[:2] == ["moxi", "rounds"]
    return run(capsys, *argv[2:])


def at(round_dir):
    found = steps.current(_folded(round_dir), name=ROUND)
    return None if found is None else (found.step, found.stage, found.state)


def _folded(round_dir):
    from moxi_rounds import state

    return state.fold(log.read(log.round_log(round_dir)))


def files_under(*roots) -> dict:
    """Every file under the roots, with its bytes and the time it was last written."""
    return {str(path): (path.read_bytes(), path.stat().st_mtime_ns)
            for root in roots for path in sorted(Path(root).rglob("*"))
            if path.is_file()}


# -- a round's design, step by step ------------------------------------------------------

def test_the_design_step_names_who_writes_it_the_file_and_the_command(round_dir, capsys):
    printed = lines(capsys)

    assert printed == [
        f"round {ROUND}   flow full   step design   by lead, tier second",
        f"claim: moxi rounds claim {ROUND} --step design --role lead, first",
        "switch: a setting the work adds that is off by default, or a step it needs "
        f"after landing: moxi rounds switch {ROUND} (--key MODULE:KEY | --what TEXT) "
        "--how TEXT --needs lead|operator [--stage B<n>]",
        "reads: nothing named",
        f"write: design.md in {round_dir}",
        "search: run moxi rounds search proj-a WORDS... [--tags LIST] with words and tags "
        "for the design's subject; declare each search in [[search]], at least one with "
        "words; give every hit a [[trace]] row or a place in passed",
        f"then:  moxi rounds fold {ROUND}",
        "waits: nothing"]


def test_the_design_step_names_the_search_with_the_round_s_project(round_dir, capsys):
    assert main(["next", ROUND, "--json"]) == 0
    group = json.loads(capsys.readouterr().out)["groups"][0]

    assert group["step"] == "design"
    assert group["search"] == "moxi rounds search proj-a WORDS... [--tags LIST]"


def test_each_command_printed_completes_its_step_through_a_round_s_design(
        round_dir, capsys):
    design(round_dir, question("Q1"), stage("B1"))
    do(capsys, said(lines(capsys), "then:")[0])
    assert at(round_dir) == ("verify-design", None, "ready")

    first = round_dir / "versions" / "design-v1.md"
    printed = lines(capsys)
    assert printed == [
        f"round {ROUND}   flow full   step verify-design   by checker, tier second",
        "pass:  full of v1: no full pass over the design is recorded",
        f"claim: moxi rounds claim {ROUND} --step verify-design --role checker, first",
        f"reads: {first}",
        f"write: a report in {round_dir} with the block from: moxi rounds next --schema "
        "design",
        f"then:  moxi rounds verdict {ROUND} <your report>",
        f"brief: {exists.FULL_LINE}",
        "waits: nothing",
        "",
        f"round {ROUND}   flow full   stage B1   step commission",
        *then_lines(commission_then(f"moxi rounds commission {ROUND} B1 --builder NAME")),
        "waits: the design is not verified: it stands at none",
        f"  fix: moxi rounds next {ROUND}",
        f"waits: Q1 holds B1: {ASKED}",
        f"  fix: moxi rounds rule {ROUND} Q1 --text TEXT [--said SAID unless PTR is comms:<digits>] --record PTR",
        "",
        # The docket is ready too, and is the round's own: the operator may rule while
        # the design is verified.
        f"round {ROUND}   flow full   step docket   by operator",
        "questions: Q1",
        f"export: moxi rounds list {ROUND} --questions --view docket",
        f"then:  moxi rounds rule {ROUND} Q1 --text TEXT [--said SAID unless PTR is comms:<digits>] --record PTR",
        "waits: nothing"]
    do(capsys, said(printed, "then:")[0],
       **{"<your report>": str(report(round_dir, "fold-first"))})

    printed = lines(capsys)
    assert printed[:4] == [
        f"round {ROUND}   flow full   step verify-design   by checker, tier third",
        "pass:  re-check: v1 was sent back and the design was not frozen since: a "
        "re-check reads what changed",
        f"do:    moxi rounds fold {ROUND}",
        ""]
    design(round_dir, question("Q1"), stage("B1"))
    do(capsys, said(printed, "do:")[0])

    second = round_dir / "versions" / "design-v2.md"
    printed = lines(capsys)
    assert printed[:8] == [
        f"round {ROUND}   flow full   step verify-design   by checker, tier third",
        "pass:  re-check of v2: the design changed since v1, the last version a pass "
        "read",
        f"claim: moxi rounds claim {ROUND} --step verify-design --role checker, first",
        f"reads: the diff from {first} to {second}, and the sections that depend on it",
        f"write: a report in {round_dir} with the block from: moxi rounds next --schema "
        "design",
        f"then:  moxi rounds verdict {ROUND} <your report>",
        f"brief: {exists.RECHECK_LINE}",
        "waits: nothing"]
    do(capsys, said(printed, "then:")[0], **{"<your report>": str(report(
        round_dir, "publishable", version=2, pass_="re-check"))})

    printed = lines(capsys)
    assert printed[:5] == [
        f"round {ROUND}   flow full   step docket   by operator",
        "questions: Q1",
        f"export: moxi rounds list {ROUND} --questions --view docket",
        f"then:  moxi rounds rule {ROUND} Q1 --text TEXT [--said SAID unless PTR is comms:<digits>] --record PTR",
        "waits: nothing"]
    assert ASKED in do(capsys, said(printed, "export:")[0])
    do(capsys, said(printed, "then:")[0], TEXT=SAID, SAID=SAID, PTR=MOMENT)

    printed = lines(capsys)
    head = [f"round {ROUND}   flow full   stage B1   step commission",
            *then_lines(commission_then(
                f"moxi rounds commission {ROUND} B1 --builder NAME")),
            "waits: nothing"]
    assert printed[:len(head)] == head


def test_a_design_that_builds_nothing_ends_at_no_step(opened, capsys):
    round_dir = opened("paper")
    design(round_dir)
    do(capsys, said(lines(capsys), "then:")[0])
    do(capsys, said(lines(capsys), "then:")[0],
       **{"<your report>": str(report(round_dir, "publishable"))})

    assert lines(capsys) == [f"round {ROUND}   flow paper   step none: the round is closed"]


def test_a_question_that_offers_options_is_answered_by_choosing_one(round_dir, capsys):
    fold(round_dir, question("Q1", options='{ a = "yes", b = "no" }'), question("Q2"))
    verdict(round_dir, "publishable")

    printed = lines(capsys)

    assert said(printed, "questions:") == ["Q1, Q2"]
    assert said(printed, "then:") == [
        f"moxi rounds rule {ROUND} Q1 --chose K --record PTR",
        f"moxi rounds rule {ROUND} Q2 --text TEXT [--said SAID unless PTR is comms:<digits>] --record PTR"]
    do(capsys, said(printed, "then:")[0], K="a", PTR=PTR)
    do(capsys, said(printed, "then:")[1], TEXT=SAID, SAID=SAID, PTR=MOMENT)
    assert at(round_dir) != ("docket", None, "ready")


def test_a_printed_answer_records_from_a_comms_message_or_with_said_beside_a_moment(
        round_dir, real_heard, capsys):
    fold(round_dir, question("Q1"), question("Q2"))
    verdict(round_dir, "publishable")
    real_heard.answers[1234567] = operator_words(1234567, (SAID,), ASKED)

    printed = said(lines(capsys), "then:")

    assert printed == [
        f"moxi rounds rule {ROUND} Q1 --text TEXT [--said SAID unless PTR is comms:<digits>] --record PTR",
        f"moxi rounds rule {ROUND} Q2 --text TEXT [--said SAID unless PTR is comms:<digits>] --record PTR"]
    do(capsys, printed[0], TEXT="Times follow the settings.", PTR=PTR)
    do(capsys, printed[1], TEXT="Times follow the settings.", SAID=SAID, PTR=MOMENT)
    ruled = {one.question: one for one in _folded(round_dir).rulings}
    assert (ruled["Q1"].record, ruled["Q1"].said, ruled["Q1"].said_from) == (
        PTR, f'Asked: "{ASKED}" Said: "{SAID}"', heard.MESSAGE)
    assert (ruled["Q2"].record, ruled["Q2"].said, ruled["Q2"].said_from) == (
        MOMENT, SAID, heard.TYPED)
    assert real_heard.read == [1234567]


def test_what_a_step_s_entry_says_to_read_is_printed(opened, capsys):
    round_dir = opened("read-first")

    assert said(lines(capsys), "reads:") == ["the notes of the last round; the survey"]

    fold(round_dir)
    assert said(lines(capsys), "reads:") == [
        f"{round_dir / 'versions' / 'design-v1.md'}; the rulings"]


def test_next_names_an_install_step_for_the_projects_director(opened):
    opened(config='[projects.proj-a]\ndirector = "fleet-director"')
    view = switch_state(install_switch(), switch_stage_finished("B1"))
    groups = next_step._groups(switch_shown(view), {}, {}, own.load())
    group = next(one for one in groups if one["step"] == "switch N1")

    assert group["by"] == "fleet-director"
    assert group["switch"]["how"] == "update this environment from /opt/app"
    assert group["then"] == ["moxi rounds installed"]


def test_after_two_verdicts_that_sent_the_design_back_no_pass_is_asked_for(
        round_dir, capsys):
    fold(round_dir)
    verdict(round_dir)
    fold(round_dir)
    verdict(round_dir, version=2, pass_="re-check")

    printed = lines(capsys)

    mark = (f"moxi rounds mark {ROUND} thread:NAME --close --record PTR, or "
            "--accept-risk in place of --close; PTR names where the lead wrote why")
    assert printed == [
        f"round {ROUND}   flow full   step verify-design   by checker",
        "pass:  none: the last 2 verdicts of the design each sent it back, so no "
        "further pass is asked for",
        "do:    state the rule that the findings of the two passes break, and write "
        "the section again from that rule",
        f"do:    moxi rounds fold {ROUND}",
        f"do:    {mark}"]

    fold(round_dir)
    printed = lines(capsys)
    assert said(printed, "do:") == [mark]
    do(capsys, said(printed, "do:")[0].split(", or ")[0], NAME="a-thread", PTR=PTR)
    assert at(round_dir)[0] != "verify-design"


def test_a_version_whose_trace_rows_fail_is_waited_for_with_the_pass_named(
        opened, capsys):
    round_dir = opened(config=TRACED)
    rule()
    fold(round_dir)

    printed = lines(capsys)

    assert printed[1] == "pass:  full of v1: no full pass over the design is recorded"
    assert ("waits: trace: v1 fails: no row for C1; a version whose rows pass is "
            "waited for") in printed
    assert f"  fix: give design.md the rows, then moxi rounds fold {ROUND}" in printed


def test_a_flow_with_no_questions_step_prints_the_hold_on_each_stage(opened, capsys):
    round_dir = opened("small")
    fold(round_dir, question("Q1", blocks='["B2"]'), stage("B1"),
         stage("B2", repo="proj-b"))

    printed = lines(capsys)

    head = f"round {ROUND}   flow small   stage"
    assert printed == [
        f"{head} B1   step commission",
        *then_lines(commission_then(f"moxi rounds commission {ROUND} B1 --builder NAME")),
        "waits: nothing",
        "",
        f"{head} B2   step commission",
        *then_lines(commission_then(f"moxi rounds commission {ROUND} B2 --builder NAME")),
        f"waits: Q1 holds B2: {ASKED}",
        f"  fix: moxi rounds rule {ROUND} Q1 --text TEXT [--said SAID unless PTR is comms:<digits>] --record PTR"]


def test_the_command_printed_for_a_hold_on_a_stage_lifts_it_when_run(opened, capsys):
    round_dir = opened("small")
    fold(round_dir, question("Q1", blocks='["B1"]', options='{ a = "yes", b = "no" }'),
         question("Q2", blocks='["B1"]'), stage("B1"))

    printed = [line.strip() for line in lines(capsys)]

    assert said(printed, "fix:") == [
        f"moxi rounds rule {ROUND} Q1 --chose K --record PTR",
        f"moxi rounds rule {ROUND} Q2 --text TEXT [--said SAID unless PTR is comms:<digits>] --record PTR"]
    shown = run(capsys, "show", ROUND).splitlines()
    assert said([line.strip() for line in shown], "fix:") == said(printed, "fix:")
    do(capsys, said(printed, "fix:")[0], K="a", PTR=PTR)
    do(capsys, said(printed, "fix:")[1], TEXT=SAID, SAID=SAID, PTR=MOMENT)
    assert said(lines(capsys), "waits:") in ([], ["nothing"])
    assert steps.held_by(_folded(round_dir), "B1") == ()


def test_a_round_that_ended_is_at_no_step(round_dir, capsys):
    dropping.drop(ROUND, by="operator", record=PTR, run_by="planner")
    capsys.readouterr()

    assert lines(capsys) == [
        f"round {ROUND}   flow full   step none: the round is dropped"]


def test_a_round_that_cant_be_read_is_printed_as_unreadable(round_dir, capsys):
    with log.round_log(round_dir).open("ab") as written_fh:
        written_fh.write(b"not an event\n")

    printed = lines(capsys)

    assert printed[:2] == [f"round {ROUND}   unreadable", f"folder: {round_dir}"]
    found = json.loads(run(capsys, "next", ROUND, "--json"))
    assert set(found) == {"round", "folder", "notice", "unreadable"}
    assert found["unreadable"]["line"] == 3


# -- what a step waits for ---------------------------------------------------------------

def group(capsys) -> dict:
    return json.loads(run(capsys, "next", ROUND, "--json"))["groups"][0]


def test_a_step_that_waits_for_what_is_done_in_place_of_a_pass_does_not_say_nothing(
        round_dir, capsys):
    fold(round_dir)
    verdict(round_dir)

    printed = lines(capsys)

    assert said(printed, "do:") == [f"moxi rounds fold {ROUND}"]
    assert said(printed, "waits:") == []
    found = group(capsys)
    assert found["state"] == "waiting"
    assert found["waits"] == [{"reason": found["why"],
                               "fix": "; ".join(found["instead"])}]


def test_a_step_that_waits_says_each_thing_the_lines_before_did_not(opened, capsys):
    round_dir = opened(config=TRACED)
    rule()
    fold(round_dir)
    verdict(round_dir)

    printed = lines(capsys)

    assert len(said(printed, "do:")) == 1
    assert len(said(printed, "waits:")) == 1 and "nothing" not in said(printed, "waits:")
    assert [one["reason"] for one in group(capsys)["waits"]] == [
        said(printed, "waits:")[0], group(capsys)["why"]]


def test_a_step_that_is_not_built_says_only_the_holds_on_its_stage(opened, capsys,
                                                                   monkeypatch):
    round_dir = opened("small")
    fold(round_dir, stage("B1"))
    monkeypatch.delitem(steps.ROWS, "commission")

    assert lines(capsys) == [
        f"round {ROUND}   flow small   stage B1   step commission   not built in this "
        "version"]
    assert (group(capsys)["built"], group(capsys)["waits"]) == (False, [])


@pytest.mark.parametrize("state", ["ready", "done", "not-due"])
def test_a_built_step_that_does_not_wait_says_it_waits_for_nothing(
        round_dir, capsys, monkeypatch, state):
    fold(round_dir, stage("B1"))
    verdict(round_dir, "publishable")
    monkeypatch.setitem(steps.ROWS, "commission", lambda _state, about: steps.Step(
        "commission", state, stage=about.stage))
    # Past a done step, the next is printed: one that is not built says no waits.
    monkeypatch.delitem(steps.ROWS, "build")

    assert said(lines(capsys), "waits:") == (["nothing"] if state != "done" else [])


def test_a_built_step_that_waits_never_says_it_waits_for_nothing(
        round_dir, capsys, monkeypatch):
    fold(round_dir, stage("B1"))
    verdict(round_dir, "publishable")
    monkeypatch.setitem(steps.ROWS, "commission", lambda _state, about: steps.Step(
        "commission", steps.WAITING, stage=about.stage))

    assert said(lines(capsys), "waits:") == []


def test_a_text_sent_back_and_frozen_again_unchanged_is_told_to_change_it_first(
        round_dir, capsys):
    fold(round_dir)
    verdict(round_dir)
    freezing.freeze(ROUND, by="scout")

    printed = lines(capsys)

    assert printed[1:] == [
        "pass:  re-check: v1 was sent back and the design's text was not changed "
        "since: a re-check reads what changed",
        "do:    change design.md to answer what the pass found",
        f"do:    moxi rounds fold {ROUND}"]
    design(round_dir)
    do(capsys, said(printed, "do:")[1])
    assert said(lines(capsys), "pass:")[0].startswith("re-check of v3: the design changed")


# -- the data ----------------------------------------------------------------------------

def test_the_data_holds_each_group_and_each_warning(opened, capsys):
    round_dir = opened(config=ONE_HARNESS)
    fold(round_dir, stage("B1"))
    verdict(round_dir)
    fold(round_dir, stage("B1"))

    found = json.loads(run(capsys, "next", ROUND, "--json"))

    first, second = (str(round_dir / "versions" / f"design-v{n}.md") for n in (1, 2))
    assert found == {
        "round": ROUND, "folder": str(round_dir), "notice": None, "status": "open",
        "flow": "full",
        "groups": [
            {"step": "verify-design", "stage": None, "state": "ready", "built": True,
             "by": "checker", "tier": "third", "model": "model-three",
             "reads": [f"the diff from {first} to {second}, and the sections that "
                       "depend on it"],
             "write": f"a report in {round_dir} with the block from: moxi rounds next "
                      "--schema design",
             "then": [f"moxi rounds verdict {ROUND} <your report>"],
             "claim": f"moxi rounds claim {ROUND} --step verify-design --role checker",
             "questions": [], "waits": [], "causes": [], "pass": "re-check",
             "why": "the design changed since v1, the last version a pass read",
             "version": 2, "since": 1, "instead": [], "files": [first, second],
             "brief": [exists.RECHECK_LINE]},
            {"step": "commission", "stage": "B1", "state": "waiting", "built": True,
             "by": None, "tier": None, "model": None, "reads": [], "write": None,
             "then": commission_then(f"moxi rounds commission {ROUND} B1 --builder NAME"),
             "questions": [],
             "causes": [{"kind": "internal", "slot": 0}],
             "waits": [{"reason": "the design is not verified: it stands at none",
                        "fix": f"moxi rounds next {ROUND}"}]}],
        "close": {"waits": list(closing.waits(showing.show(ROUND).state)),
                  "ends": [None] * len(closing.waits(showing.show(ROUND).state))},
            "warnings": [], "stalls": [], "later": [], "later_waiting": 0}


def test_text_names_each_open_stall(opened):
    opened()
    time_settings("Asia/Kolkata", "24-hour")
    data = next_step.read(ROUND)
    data["stalls"] = [{"scope": "B1", "step": "check",
                       "since": "2026-11-30T10:00:00Z",
                       "delivery": [{"to": "owner-a", "delivery": "error"}]}]

    assert "stalled: B1 step check since 2026-11-30 15:30; owner-a error\n" \
        in next_step.as_text(data)


# -- the model of a tier -----------------------------------------------------------------

def test_a_tier_the_setting_gives_one_model_is_printed_with_it(opened, capsys):
    opened(config=ONE_HARNESS)

    assert lines(capsys)[0].endswith("by lead, tier second (model-two)")


def test_a_tier_with_a_model_for_each_harness_is_printed_with_every_one(
        opened, capsys):
    opened(config=TWO_HARNESSES)

    assert lines(capsys)[0].endswith(
        "by lead, tier second (claude: model-two, codex: model-b)")
    found = json.loads(run(capsys, "next", ROUND, "--json"))
    assert found["groups"][0]["model"] == "claude: model-two, codex: model-b"


def test_a_tier_the_setting_does_not_name_is_printed_alone(opened, capsys):
    opened(config="""\
        [models]
        first = { claude = "model-one" }
        """)

    assert lines(capsys)[0].endswith("by lead, tier second")
    assert json.loads(run(capsys, "next", ROUND, "--json"))["groups"][0]["model"] is None


def test_the_tier_of_each_pass_is_printed_with_its_models(opened, capsys):
    round_dir = opened(config=TWO_HARNESSES)
    fold(round_dir, stage("B1"))
    assert lines(capsys)[0].endswith(
        "by checker, tier second (claude: model-two, codex: model-b)")
    verdict(round_dir)
    fold(round_dir, stage("B1"))

    # A re-check is held to the step's other tier, and its models are the ones named.
    assert lines(capsys)[0].endswith(
        "by checker, tier third (claude: model-three, codex: model-c)")


@pytest.mark.parametrize("models, tier, expected", [
    ({}, "second", None),
    ({"second": {"claude": "model-two"}}, "second", "model-two"),
    ({"second": {"claude": "model-two"}}, "third", None),
    ({"second": {"claude": "model-two"}}, None, None),
    ({"second": {"claude": "model-two", "codex": "model-two"}}, "second", "model-two"),
    ({"second": {"claude": "model-two", "codex": "model-b"}}, "second",
     "claude: model-two, codex: model-b"),
    # The harnesses are printed in the order the table writes them.
    ({"second": {"codex": "model-b", "claude": "model-two"}}, "second",
     "codex: model-b, claude: model-two"),
    ({"second": {"claude": "model-two", "codex": "model-b", "other": "model-two"}},
     "second", "claude: model-two, codex: model-b, other: model-two"),
    # A harness that names no model is left out.
    ({"second": {"claude": "model-two", "codex": ""}}, "second", "model-two"),
    ({"second": {"claude": "", "codex": 7}}, "second", None),
    ({"second": "model-two"}, "second", "model-two"),
    ({"second": {}}, "second", None),
    ("no table", "second", None),
])
def test_the_model_of_a_tier_is_what_the_table_names_for_it(models, tier, expected):
    assert next_step.model_of(models, tier) == expected


# -- the warnings ------------------------------------------------------------------------

def warned(capsys, what: str) -> list[dict]:
    found = json.loads(run(capsys, "next", ROUND, "--json"))
    return [one for one in found["warnings"] if one["what"] == what]


@pytest.fixture
def web_build(git_repo, tmp_path, write_config, capsys):
    """`web_build(config="")`: B1 of a round in `fix`, commissioned in proj-a, whose
    root is the test's git repo, under `config`. Gives the git repo of its worktree."""
    from moxi import cli
    from moxi_rounds import commissioning

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0

    def make(config: str = ""):
        write_config(config)
        opening.open_round(ROUND, description="a placeholder round", by="planner",
                           flow="fix")
        path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
        log.append(path, "stage.declared",
                   {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
                   by="planner")
        made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
        capsys.readouterr()
        return type(git_repo)(made.worktree)

    return make


def look_of(capsys) -> str | None:
    """The page look `next` asks of B1's verification, once its check passed, or None."""
    from moxi_rounds import checking

    checking.check(ROUND, "B1", by="coder")
    capsys.readouterr()
    found = json.loads(run(capsys, "next", ROUND, "--json"))
    [verify] = [one for one in found["groups"] if one["step"] == "verify-build"
                and one["stage"] == "B1"]
    return verify.get("look")


def test_a_build_that_changes_web_files_with_no_render_command_is_asked_for_a_look(
        web_build, capsys):
    work = web_build(CHECKED)
    work.commit("tool.py", "print('a tool')")
    assert look_of(capsys) is None

    tip = work.commit("page.html", "<p>a page</p>")

    look = look_of(capsys)
    assert look.startswith(
        "B1 changes page files (page.html), and proj-a has no way yet to take their "
        "pictures, so its reviewer looks: open each changed page in a browser at "
        f"{tip[:12]} and add a [[look]] for it to the report")
    found = json.loads(run(capsys, "next", ROUND, "--json"))
    assert not [one for one in found["warnings"] if "render.command" in one["text"]]
    [verify] = [one for one in found["groups"] if one["step"] == "verify-build"]
    assert look not in verify.get("owes", ())
    text = run(capsys, "next", ROUND)
    assert f"look:  {look}" in text
    assert "render.command" not in text


def test_the_check_brief_asks_for_the_look_beforehand(web_build, capsys):
    from moxi_rounds import showing

    web_build(CHECKED).commit("page.html", "<p>a page</p>")

    found = showing.show(ROUND, refresh=False)
    lines = next_step.stage_lines(found, "B1", ["verify-build"])
    assert any(line.startswith("look:  B1 changes page files (page.html)")
               for line in lines)


def test_a_build_that_changes_no_web_file_is_not_asked_for_a_look(web_build, capsys):
    web_build(CHECKED).commit("tool.py", "print('a tool')")

    assert look_of(capsys) is None


def test_a_build_commissioned_with_a_render_command_is_not_asked_for_a_look(
        web_build, capsys):
    from moxi_rounds import showing

    web_build(CHECKED + 'render = { command = ["./shoot", "{shots}"] }\n').commit(
        "page.html", "<p>a page</p>")

    found = showing.show(ROUND, refresh=False)
    lines = next_step.stage_lines(found, "B1", ["verify-build"])
    assert lines and not [line for line in lines if line.startswith("look:")]


def test_a_design_edited_since_it_was_frozen_is_warned_of(round_dir, capsys):
    fold(round_dir)
    assert warned(capsys, "design-changed") == []

    design(round_dir)

    assert said(lines(capsys), "warning:") == ["design.md changed since v1 was frozen"]
    assert warned(capsys, "design-changed")[0]["fix"] == f"moxi rounds fold {ROUND}"


def test_commission_waits_on_a_design_edited_since_it_was_frozen_as_the_verb_does(
        opened, capsys):
    round_dir = opened("small")
    fold(round_dir, stage("B1"))
    assert said(lines(capsys), "waits:") == ["nothing"]

    design(round_dir, stage("B1"))

    printed = [line.strip() for line in lines(capsys)]
    assert printed[0] == f"round {ROUND}   flow small   stage B1   step commission"
    assert said(printed, "waits:") == ["design.md changed since v1 was frozen"]
    assert said(printed, "fix:")[0] == f"moxi rounds fold {ROUND}"
    assert group(capsys)["state"] == "waiting"
    assert main(["commission", "--finished-line", "quiet", ROUND, "B1", "--builder", "coder", "--kind", "work"]) != 0
    assert "design.md changed since v1 was frozen" in capsys.readouterr().err


def test_a_design_never_frozen_is_not_warned_of(round_dir, capsys):
    design(round_dir)

    assert warned(capsys, "design-changed") == []


def test_a_newest_report_by_a_model_below_its_tier_is_warned_of(opened, capsys):
    round_dir = opened(config=TWO_HARNESSES)
    fold(round_dir)
    verdict(round_dir, model="model-c")

    assert [one["text"] for one in warned(capsys, "model-below-tier")] == [
        "the newest report of the design, of v1, says model-c wrote it, a model "
        "below the tier its pass is held to"]

    fold(round_dir)
    verdict(round_dir, "publishable", version=2, pass_="re-check", model="model-c")
    assert warned(capsys, "model-below-tier") == []


def test_a_row_gone_stale_is_warned_of_and_waits_for_nothing(round_dir, capsys):
    first = rule()
    fold(round_dir, row(first))
    second = rule(text="Times are shown in UTC.", said="the operator's words", supersedes=first)

    found = warned(capsys, "stale-row")

    assert [one["text"] for one in found] == [
        "the design's row cites a ruling that stands no longer: "
        f"{first}, replaced by {second}"]
    assert said(lines(capsys), "waits:") == ["nothing"]


def test_an_unreadable_project_log_names_what_cannot_be_checked(round_dir, capsys):
    ruling.rule("proj-a", text=SAID, said="the operator's words", record=PTR,
                by="planner")
    project_log = log.project_log(round_dir.parent)
    with project_log.open("ab") as fh:
        fh.write(b"not an event\n")

    [found] = warned(capsys, "project-log-unreadable")

    assert found["fix"] is None
    assert found["text"].startswith(
        "the project's log cannot be read, so its standing rulings and the round's "
        "trace cannot be checked: ")
    assert str(project_log) in found["text"]


def test_a_ruling_no_row_cites_is_warned_of_for_each_stage_it_holds(opened, capsys):
    round_dir = opened(config=TRACED)
    fold(round_dir, stage("B1"), stage("B2", repo="proj-b"))
    made = rule(stages="B2")

    assert warned(capsys, "holds-stage") == [{
        "what": "holds-stage",
        "text": f"{made} holds B2 until a version of the design has a row for it: "
                f"{SAID}",
        "fix": f"give design.md a row for {made}, then moxi rounds fold {ROUND}"}]


def test_a_stage_with_a_build_is_not_warned_of_for_a_ruling_no_row_cites(
        opened, capsys):
    round_dir = opened(config=TRACED)
    fold(round_dir, stage("B1"), stage("B2", repo="proj-b"))
    made = rule()
    assert [one["text"].split(" until ")[0] for one in warned(capsys, "holds-stage")] \
        == [f"{made} holds B1", f"{made} holds B2"]

    # A build is handed the rulings as they stand, so its stage is held no longer.
    log.append(log.round_log(round_dir), "build.commissioned",
               {"stage": "B1", "repo": "proj-a", "branch": "branch-b1"}, by="coder")

    assert [one["text"].split(" until ")[0] for one in warned(capsys, "holds-stage")] \
        == [f"{made} holds B2"]


# -- a later step ------------------------------------------------------------------------

def test_a_step_given_a_row_and_its_lines_is_printed_like_the_others(
        round_dir, capsys, monkeypatch):
    fold(round_dir, stage("B1"))
    verdict(round_dir, "publishable")
    monkeypatch.setitem(steps.ROWS, "commission", lambda _state, about: steps.Step(
        "commission", steps.READY, stage=about.stage))
    monkeypatch.setitem(next_step.LINES, "commission", lambda found, step: {
        "by": "lead", "then": [f"moxi rounds commission {found.name} {step.stage}"]})

    assert lines(capsys) == [
        f"round {ROUND}   flow full   stage B1   step commission   by lead",
        f"then:  moxi rounds commission {ROUND} B1",
        "waits: nothing"]


# -- the groups from steps read once ------------------------------------------------------

def test_the_step_a_round_is_at_is_taken_from_the_steps_read_once(
        opened, capsys, monkeypatch):
    round_dir = opened(config=ONE_HARNESS)
    fold(round_dir, stage("B1"), stage("B2"))
    before = next_step.read(ROUND)
    monkeypatch.setattr(steps, "current",
                        lambda *_a, **_k: pytest.fail("the steps were read again"))

    assert next_step.read(ROUND) == before
    assert before["groups"][0]["step"] == "verify-design"


def test_the_groups_from_the_steps_given_are_the_reading_s_groups(opened, capsys):
    round_dir = opened(config=ONE_HARNESS)
    fold(round_dir, stage("B1"), stage("B2"))
    verdict(round_dir)
    fold(round_dir, stage("B1"), stage("B2"))
    found = showing.show(ROUND, refresh=False)
    every = steps.of(found.state, name=ROUND, on_closed=found.on_closed,
                     register=found.register)
    models = {"second": {"claude": "model-two"}, "third": {"claude": "model-three"}}

    assert (next_step.groups(found, every, models)
            == next_step.read(ROUND)["groups"])


def test_groups_left_unfilled_read_no_step_s_lines_and_keep_the_rest(
        opened, capsys, monkeypatch):
    round_dir = opened(config=ONE_HARNESS)
    fold(round_dir, stage("B1"))
    verdict(round_dir)
    fold(round_dir, stage("B1"))
    found = showing.show(ROUND, refresh=False)
    every = steps.of(found.state, name=ROUND, on_closed=found.on_closed,
                     register=found.register)
    filled = next_step.groups(found, every, {})
    for name in list(next_step.LINES):
        monkeypatch.setitem(next_step.LINES, name,
                            lambda *_a: pytest.fail("a step's lines were read"))

    bare = next_step.groups(found, every, {}, fill=False)

    assert [(one["step"], one["stage"], one["state"]) for one in bare] == [
        (one["step"], one["stage"], one["state"]) for one in filled]
    assert all(one["then"] == [] and one["reads"] == [] and one["write"] is None
               for one in bare)
    assert [one["waits"] for one in bare] == [one["waits"] for one in filled]


# -- nothing is written ------------------------------------------------------------------

def test_no_file_changes_whatever_is_printed(opened, tmp_path, capsys):
    round_dir = opened(config=TRACED + ONE_HARNESS)
    first = rule()
    fold(round_dir, question("Q1"), stage("B1"), row(first))
    verdict(round_dir)
    rule(text="Times are shown in UTC.", said="the operator's words", supersedes=first)
    design(round_dir, stage("B1"))
    roots = (tmp_path, Path.home(), os.environ["MOXI_ROUNDS_HOME"],
             os.environ["MOXI_PROJECTS_HOME"])
    before = files_under(*roots)

    for argv in (["next", ROUND], ["next", ROUND, "--json"],
                 ["next", "--schema", "design"]):
        assert main(argv) == 0
        assert capsys.readouterr().out
    assert main(["next", "proj-a/no-such-round"]) != 0

    assert files_under(*roots) == before


# -- the empty blocks --------------------------------------------------------------------

@pytest.mark.parametrize("kind", report_block.KINDS)
def test_the_empty_block_of_each_kind_of_report_is_printed(kind, capsys):
    assert run(capsys, "next", "--schema", kind) == report_block.empty(kind)


def test_the_empty_block_of_a_prepared_answer_is_printed(capsys):
    assert run(capsys, "next", "--schema", "answer") == answer_block.empty()


def test_a_word_that_is_no_kind_of_block_is_bad_arguments(capsys):
    assert main(["next", "--schema", "sketch"]) == 2

    err = capsys.readouterr().err
    assert "'sketch' is no kind of block" in err
    assert "name one of design, build, step, majors, retro, answer" in err


# -- which round -------------------------------------------------------------------------

def test_with_no_round_outside_a_build_s_worktree_it_names_the_round_to_give(
        tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)

    assert main(["next"]) == 2

    err = capsys.readouterr().err
    assert "no round is named" in err
    assert "moxi rounds next <project>/<slug>" in err


def test_a_project_s_key_is_bad_arguments_and_names_the_listing(round_dir, capsys):
    assert main(["next", "proj-a"]) == 2

    assert "moxi rounds list proj-a" in capsys.readouterr().err


# -- commission ---------------------------------------------------------------------------

def test_a_light_flow_with_no_stage_names_the_commission_that_declares_one(opened,
                                                                          capsys):
    opened("fix")

    printed = lines(capsys)

    assert printed[0].startswith(f"round {ROUND}   flow fix   step commission")
    told = commissioning.printed_kind(states.State(), settings=own.load())
    command = (f"moxi rounds commission {ROUND} --repo KEY --branch NAME --builder NAME "
               f"{told.words} [--slice ID=TEXT --minutes N]...")
    expected = [command]
    if told.kinds:
        expected.append(told.kinds)
    assert said(printed, "then:") == expected
    assert "waits: nothing" in printed


def test_five_stages_that_are_builds_point_at_child_rounds_and_four_do_not(round_dir,
                                                                          capsys):
    fold(round_dir, *(stage(f"B{n}") for n in range(1, 5)))
    assert not [line for line in lines(capsys) if "child round" in line]

    fold(round_dir, *(stage(f"B{n}") for n in range(1, 6)))

    [warning] = said(lines(capsys), "warning:")
    assert warning == (f"{ROUND} plans 5 stages that are builds (B1, B2, B3, B4, B5); a "
                       "part of the work that stands on its own can be a child round, "
                       "run as a round of its own")
    data = json.loads(run(capsys, "next", ROUND, "--json"))
    assert [one["what"] for one in data["warnings"]] == [next_step.MANY_STAGES]


def _commission_lines(capsys) -> list[str]:
    return [line for line in said(lines(capsys), "then:")
            if line.startswith("moxi rounds commission")]


def test_a_round_whose_kind_s_guards_pass_is_named_on_the_commission_line(opened, capsys):
    round_dir = opened("small")
    rule(build_kind="work", text="Build the export.")
    fold(round_dir, stage("B1"))

    assert _commission_lines(capsys) == [
        f"moxi rounds commission {ROUND} B1 --builder NAME --kind work"]
    assert not any(line.startswith("the kinds are:") for line in said(lines(capsys), "then:"))


def test_a_round_kind_whose_target_is_not_red_is_not_named(opened, capsys):
    round_dir = opened("small")
    rule(build_kind="red-main", text="Build the export.")
    fold(round_dir, stage("B1"))

    printed = said(lines(capsys), "then:")
    assert _commission_lines(capsys) == [
        f"moxi rounds commission {ROUND} B1 --builder NAME --kind KIND"]
    assert any(line.startswith("the kinds are:") for line in printed)
    assert "--kind red-main" not in "\n".join(printed)


def test_a_kind_that_names_what_it_unblocks_is_printed_with_the_placeholder(opened, capsys):
    round_dir = opened("small")
    rule(build_kind="unblocks", text="Build the export.")
    fold(round_dir, stage("B1"))

    assert _commission_lines(capsys) == [
        f"moxi rounds commission {ROUND} B1 --builder NAME --kind unblocks --unblocks REF"]


def test_a_ruled_kind_taken_back_is_not_named(opened, capsys):
    round_dir = opened("small")
    opened_kind = rule(item="kind:ruled")
    rule(build_kind="ruled", text="Build the export.")
    rule(item=f"revoke:{opened_kind}")
    fold(round_dir, stage("B1"))

    printed = said(lines(capsys), "then:")
    assert _commission_lines(capsys) == [
        f"moxi rounds commission {ROUND} B1 --builder NAME --kind KIND"]
    assert any(line.startswith("the kinds are:") for line in printed)
    assert "--kind ruled" not in "\n".join(printed)


# -- the launcher's queue ----------------------------------------------------------------

#: A check for proj-a, so a build's check is a step of its own.
CHECKED = ("[projects.proj-a]\ncheck = { command = "
           + json.dumps(shlex.join([sys.executable, "-c", "pass"])) + " }\n")


def _stamp(offset_s: float) -> str:
    return log.stamp(time.time() + offset_s)


def _log_path(tmp_path):
    return log.round_log(tmp_path / "notes" / "rounds" / "a-round")


def _commission(tmp_path, stage_id="B1") -> dict:
    return next(event for event in log.read(_log_path(tmp_path))
                if event["type"] == "build.commissioned" and event["stage"] == stage_id)


def _verdict(tmp_path, work, said="fold-first", findings=()) -> None:
    """A verdict on B1's build at its tip, as its verifier records one."""
    log.append(_log_path(tmp_path), "verdict.recorded", {
        "kind": "build", "verdict": said, "pass": "full", "stage": "B1",
        "head": work.rev("work"), "merge_base": _commission(tmp_path)["base"],
        "model": "a-model", "by": "critic", "report": "a-report.md", "sha256": "a" * 64,
        "findings": list(findings)}, by="critic")


def _open_finding(tmp_path, work, **more) -> None:
    """A `fold-first` verdict at the tip with one open finding, which says nowhere it
    goes unless `more` gives its `goes`."""
    _verdict(tmp_path, work, findings=[
        {"id": "L" + "1", "severity": "major", "state": "open", "text": "a fault",
         **more}])


def _data(capsys) -> dict:
    return json.loads(run(capsys, "next", ROUND, "--json"))


def _of(found: dict, step: str, stage="B1") -> dict:
    return next(one for one in found["groups"]
                if (one["step"], one["stage"]) == (step, stage))


def _steps(found: dict) -> list:
    return [(one["step"], one["stage"]) for one in found["groups"]
            if not str(one["step"]).startswith("switch ")]


@pytest.mark.parametrize("state", ["running", "waiting", "held"])
def test_an_open_job_of_the_step_is_listed_and_is_no_wait_of_it(web_build, capsys,
                                                                 monkeypatch, state):
    web_build(CHECKED).commit("tool.py", "print('a tool')")
    stand_in(monkeypatch, Launcher([queue_job(state=state, name=ROUND, step="check")]))

    printed = lines(capsys)
    check = _of(_data(capsys), "check")

    assert check["jobs"] == [{"job": "job-1", "state": state, "step": "check",
                              "ended": None, "requeued": None}]
    assert (check["state"], check["waits"]) == ("ready", [])
    assert f"queue: job job-1 {state}" in printed
    assert "waits: nothing" in printed


def test_a_job_that_failed_since_the_commission_is_listed_with_its_time_and_older_ones_not(
        web_build, capsys, monkeypatch, tmp_path):
    web_build(CHECKED).commit("tool.py", "print('a tool')")
    later = _stamp(3600)
    stand_in(monkeypatch, Launcher([
        queue_job("old-1", "failed", name=ROUND, step="check",
                  ended_at="2001-01-01T00:00:00Z"),
        queue_job("new-1", "failed", name=ROUND, step="check", ended_at=later),
        queue_job("done-1", "done", name=ROUND, step="check", ended_at=later),
        queue_job("build-1", "running", name=ROUND, step="build"),
        queue_job("other-1", "running", name=ROUND, stage="B2", step="check"),
        queue_job("else-1", "running", name="proj-a/another", step="check"),
        queue_job("bare-1", "running", name=None, stage=None, step=None,
                  work_dir=_commission(tmp_path)["worktree"])]))

    printed = lines(capsys)

    assert _of(_data(capsys), "check")["jobs"] == [
        {"job": "new-1", "state": "failed", "step": "check", "ended": later,
         "requeued": None}]
    assert [line for line in printed if line.startswith("queue:")] == [
        f"queue: job new-1 failed at {times.moment(later)}"]


def test_an_open_fix_job_holds_back_the_re_check_until_it_ends(web_build, capsys,
                                                                monkeypatch, tmp_path):
    work = web_build(CHECKED)
    work.commit("tool.py", "print('a tool')")
    _open_finding(tmp_path, work)
    fixing = queue_job("fix-1", "running", name=ROUND, step="fix")
    launcher = stand_in(monkeypatch, Launcher([fixing]))

    # At the tip the verdict judged, the fix step's group has the job, and the re-check,
    # which waits for the fix, has no group.
    found = _data(capsys)
    assert _steps(found) == [("check", "B1"), ("fix", "B1")]
    assert [one["job"] for one in _of(found, "fix")["jobs"]] == ["fix-1"]
    assert "queue: job fix-1 running" in lines(capsys)

    # Once the fixer commits, the fix is done and the open job still holds the re-check.
    work.commit("tool.py", "print('a fixed tool')")
    found = _data(capsys)
    assert _steps(found) == [("check", "B1"), ("verify-build", "B1")]
    verify = _of(found, "verify-build")
    assert verify["state"] == "waiting"
    assert verify["waits"] == [{
        "reason": "job fix-1 fixes B1 (running): no re-check starts while a fixer "
                  "works",
        "fix": "moxi launcher queue show fix-1"}]
    assert {"kind": "internal", "slot": 0} in verify["causes"]
    assert not notices.operator_wait(verify, showing.show(ROUND).state)
    printed = lines(capsys)
    assert "queue: job fix-1 (fix) running" in printed
    assert "  fix: moxi launcher queue show fix-1" in printed

    launcher.jobs = [{**fixing, "state": "done", "ended_at": _stamp(3600)}]
    verify = _of(_data(capsys), "verify-build")
    assert (verify["state"], verify["waits"], verify["jobs"]) == ("ready", [], [])


def test_a_ready_re_check_has_its_group_while_the_check_waits_on_the_findings(
        web_build, capsys, monkeypatch, tmp_path):
    work = web_build(CHECKED)
    work.commit("tool.py", "print('a tool')")
    stand_in(monkeypatch)
    # With the check ready, the stage's group is the check's alone, as before.
    assert _steps(_data(capsys)) == [("check", "B1")]

    _open_finding(tmp_path, work)
    work.commit("tool.py", "print('a fixed tool')")

    found = _data(capsys)
    assert _steps(found) == [("check", "B1"), ("verify-build", "B1")]
    assert _of(found, "check")["state"] == "waiting"
    assert _of(found, "verify-build")["state"] == "ready"
    printed = lines(capsys)
    assert f"round {ROUND}   flow fix   stage B1   step verify-build   by checker, tier " \
           "third" in printed


@pytest.mark.parametrize("how, words", [
    ("absent", "the launcher is not installed"),
    ("old", "the launcher can't be read: it is older than interface 7"),
    ("busy", "the launcher can't be read: the launch log is busy")])
def test_a_queue_that_can_t_be_read_is_one_line_and_changes_nothing_else(
        web_build, capsys, monkeypatch, how, words):
    web_build(CHECKED).commit("tool.py", "print('a tool')")
    stand_in(monkeypatch)
    text, found = run(capsys, "next", ROUND), _data(capsys)

    if how == "absent":
        stand_in(monkeypatch, installed=False)
    elif how == "old":
        stand_in(monkeypatch, old="")
    else:
        stand_in(monkeypatch, Launcher(fails=Busy("the launch log is busy")))
    unread_text, unread = run(capsys, "next", ROUND), _data(capsys)

    line = f"queue: not read ({words})"
    assert unread_text.splitlines().count(line) == 1
    assert [one for one in unread_text.splitlines() if one != line] == text.splitlines()
    assert unread == {**found, "queue_unread": words,
                      "groups": [{key: value for key, value in one.items() if key != "jobs"}
                                 for one in found["groups"]]}
    assert next_step.as_text(unread) == unread_text


def test_one_read_of_the_queue_asks_from_the_oldest_open_build_s_commission(
        web_build, capsys, monkeypatch, tmp_path):
    import shutil

    from moxi import cli
    from moxi_rounds import commissioning

    launcher = stand_in(monkeypatch)
    web_build(CHECKED)
    for n, key in ((2, "proj-b"), (3, "proj-c")):
        root = tmp_path / f"repo-{n}"
        shutil.copytree(tmp_path / "repo", root, symlinks=True)
        assert cli.main(["projects", "add", key, "--root", str(root)]) == 0
        log.append(_log_path(tmp_path), "stage.declared",
                   {"id": f"B{n}", "repo": key, "branch": f"work-{n}", "after": []},
                   by="planner")
        commissioning.commission(ROUND, f"B{n}", builder="coder", by="planner",
                                 at=_stamp(60 * n))
    capsys.readouterr()

    found = _data(capsys)

    assert launcher.asked == [_commission(tmp_path, "B1")["at"]]
    assert _commission(tmp_path, "B1")["at"] < _commission(tmp_path, "B3")["at"]
    assert sum(1 for one in found["groups"] if "jobs" in one) >= 3


def test_a_round_with_no_open_build_asks_the_queue_nothing(round_dir, capsys, monkeypatch):
    launcher = stand_in(monkeypatch, installed=False)

    found = _data(capsys)

    assert "queue_unread" not in found and launcher.loads == []
    assert not any("jobs" in one for one in found["groups"])


def test_next_with_queue_jobs_writes_nothing(web_build, capsys, monkeypatch, tmp_path):
    work = web_build(CHECKED)
    work.commit("tool.py", "print('a tool')")
    _open_finding(tmp_path, work)
    work.commit("tool.py", "print('a fixed tool')")
    stand_in(monkeypatch, Launcher([
        queue_job("fix-1", "running", name=ROUND, step="fix"),
        queue_job("new-1", "failed", name=ROUND, step="verify-build",
                  ended_at=_stamp(3600))]))
    roots = (tmp_path, Path.home(), os.environ["MOXI_ROUNDS_HOME"],
             os.environ["MOXI_PROJECTS_HOME"])
    before = files_under(*roots)

    printed = lines(capsys)
    next_step.next_line(ROUND, "B1")

    assert "queue: job new-1 failed at " + times.moment(_of(_data(capsys), "verify-build")[
        "jobs"][1]["ended"]) in printed
    assert files_under(*roots) == before


# -- next_line ---------------------------------------------------------------------------

@pytest.mark.parametrize("state", ["running", "waiting"])
def test_a_step_an_open_job_carries_needs_nobody(web_build, capsys, monkeypatch, state):
    web_build(CHECKED).commit("tool.py", "print('a tool')")
    stand_in(monkeypatch, Launcher([queue_job("job-1", state, name=ROUND, step="check")]))

    assert next_step.next_line(ROUND, "B1") == {
        "line": f"next: B1 check ready: job job-1 {state}", "step": "check",
        "state": "ready", "needs": "none", "driver": False}


def _requeued(at, count=2, **more) -> dict:
    """A check job of B1 waiting re-queued, as a launcher at interface 17 gives it."""
    return queue_job("job-1", "waiting", name=ROUND, step="check", requeued=True,
                     requeues=count, requeue_at=at, reason="requeued lost", **more)


def _requeue_cases():
    ahead = _stamp(3600)
    return [
        (_requeued(ahead), f"waiting: re-queued (2), runs at {times.moment(ahead)}"),
        (_requeued(_stamp(-60)), "waiting: re-queued (2), due, waiting for room"),
        (_requeued(None, count=0), "waiting: re-queued"),
        (_requeued(None, count=1), "waiting: re-queued (1)"),
        # An older launcher's row: its plain state, nothing read from its reason.
        (queue_job("job-1", "waiting", name=ROUND, step="check", requeues=2,
                   reason="requeued-until 2026-03-02 10:05"), "waiting"),
    ]


@pytest.mark.parametrize("case", range(5),
                         ids=["ahead", "passed", "no-time", "released", "older"])
def test_a_re_queued_job_says_when_it_runs_again_in_next_and_its_line(
        web_build, capsys, monkeypatch, case):
    web_build(CHECKED).commit("tool.py", "print('a tool')")
    row, words = _requeue_cases()[case]
    stand_in(monkeypatch, Launcher([row]))

    printed = lines(capsys)
    check = _of(_data(capsys), "check")

    assert f"queue: job job-1 {words}" in printed
    assert check["jobs"][0]["requeued"] == (
        None if "requeued" not in row
        else {"count": row["requeues"], "at": row["requeue_at"]})
    assert (check["state"], check["waits"]) == ("ready", [])
    assert next_step.next_line(ROUND, "B1") == {
        "line": f"next: B1 check ready: job job-1 {words}", "step": "check",
        "state": "ready", "needs": "none", "driver": False}


def test_a_step_nothing_carries_needs_the_lead_and_says_a_job_that_failed(
        web_build, capsys, monkeypatch):
    web_build(CHECKED).commit("tool.py", "print('a tool')")
    later = _stamp(3600)
    stand_in(monkeypatch, Launcher([
        queue_job("job-1", "failed", name=ROUND, step="check", ended_at=later)]))

    assert next_step.next_line(ROUND, "B1") == {
        "line": f"next: B1 check ready: job job-1 failed at {times.moment(later)}",
        "step": "check", "state": "ready", "needs": "lead", "driver": False}


def test_an_unread_queue_needs_the_lead_and_is_said_at_the_end(web_build, capsys,
                                                               monkeypatch):
    web_build(CHECKED).commit("tool.py", "print('a tool')")
    stand_in(monkeypatch, Launcher(fails=Busy("the launch log is busy")))

    found = next_step.next_line(ROUND, "B1")

    assert found["needs"] == "lead"
    assert found["line"] == ("next: B1 check ready: queue not read (the launcher can't "
                             "be read: the launch log is busy)")


@pytest.mark.parametrize("config", [CHECKED, ""], ids=["checked", "no-check"])
@pytest.mark.parametrize("goes, state", [("fix", "ready"), ("design", "waiting")])
def test_a_fix_an_open_job_carries_needs_nobody(web_build, capsys, monkeypatch, tmp_path,
                                                config, goes, state):
    # With no check, the stage's first group is the re-check's, which lists the job too.
    work = web_build(config)
    work.commit("tool.py", "print('a tool')")
    _open_finding(tmp_path, work, goes=goes)
    launcher = stand_in(monkeypatch)

    found = next_step.next_line(ROUND, "B1")
    assert found["needs"] == "lead"
    if goes == "fix":
        assert found["line"] == "next: B1 fix ready"

    launcher.jobs = [queue_job("fix-1", "running", name=ROUND, step="fix")]
    assert next_step.next_line(ROUND, "B1") == {
        "line": f"next: B1 fix {state}: job fix-1 running", "step": "fix",
        "state": state, "needs": "none", "driver": False}


def test_a_re_check_held_back_by_a_fix_job_is_said_with_its_wait(
        web_build, capsys, monkeypatch, tmp_path):
    work = web_build(CHECKED)
    work.commit("tool.py", "print('a tool')")
    _open_finding(tmp_path, work)
    work.commit("tool.py", "print('a fixed tool')")
    stand_in(monkeypatch, Launcher([queue_job("fix-1", "running", name=ROUND,
                                              step="fix")]))

    found = next_step.next_line(ROUND, "B1")

    # The job is no job of the re-check's own step: someone still has to start it.
    assert (found["step"], found["state"], found["needs"]) == (
        "verify-build", "waiting", "lead")
    assert found["line"] == ("next: B1 verify-build waiting: job fix-1 fixes B1 "
                             "(running): no re-check starts while a fixer works")


def test_a_question_that_holds_the_stage_needs_the_operator(opened, capsys, monkeypatch):
    round_dir = opened("small")
    fold(round_dir, question("Q1", blocks='["B2"]'), stage("B1"),
         stage("B2", repo="proj-b"))
    stand_in(monkeypatch)

    held = next_step.next_line(ROUND, "B2")
    free = next_step.next_line(ROUND, "B1")

    assert held == {"line": f"next: B2 commission waiting: Q1 holds B2: {ASKED}",
                    "step": "commission", "state": "waiting", "needs": "operator",
                    "driver": False}
    assert (free["line"], free["needs"]) == ("next: B1 commission ready", "lead")


def test_a_reason_with_line_breaks_is_one_line(opened, capsys, monkeypatch):
    from moxi_rounds.errors import Unmet

    round_dir = opened("small")
    fold(round_dir, stage("B1"))
    monkeypatch.setitem(steps.ROWS, "commission", lambda _state, about: steps.Step(
        "commission", steps.WAITING, stage=about.stage,
        waits=(Unmet("first part\n  second   part\r\nthird", "do it"),)))
    stand_in(monkeypatch)

    assert next_step.next_line(ROUND, "B1")["line"] == (
        "next: B1 commission waiting: first part second part third")


def test_a_round_s_own_step_leaves_the_stage_out_and_ties_its_job(round_dir, capsys,
                                                                  monkeypatch):
    launcher = stand_in(monkeypatch)
    assert next_step.next_line(ROUND) == {
        "line": "next: design ready", "step": "design", "state": "ready",
        "needs": "lead", "driver": False}

    launcher.jobs = [queue_job("d-1", "held", name=ROUND, stage=None, step="design"),
                     queue_job("b-1", "running", name=ROUND, stage="B1", step="design")]
    assert next_step.next_line(ROUND) == {
        "line": "next: design ready: job d-1 held", "step": "design", "state": "ready",
        "needs": "none", "driver": False}


def test_a_finished_stage_needs_nobody_unless_a_switch_of_its_own_is_due(
        web_build, capsys, monkeypatch, tmp_path):
    web_build(CHECKED)
    stand_in(monkeypatch)
    log.append(_log_path(tmp_path), "finish.done", {"stage": "B1", "tip": "abc"},
               by="coder")
    assert next_step.next_line(ROUND, "B1") == {
        "line": "next: B1 finished", "step": None, "state": None, "needs": "none",
        "driver": False}

    log.append(_log_path(tmp_path), "ruling.recorded", {
        "id": "C" + "1", "record": PTR, "kind": "substance", "rules": "N1=on",
        "chose": "on", "stages": "none"}, by="planner")
    for n, needs in ((1, "lead"), (2, "operator")):
        log.append(_log_path(tmp_path), "switch.recorded", {
            "id": f"N{n}", "what": "a unit to start", "how": "start the unit",
            "needs": needs, "stage": "B1"}, by="lead")
        # The first switch due is said, N1, the lead's, while it is open.
        found = next_step.next_line(ROUND, "B1")
        assert (found["step"], found["state"], found["needs"]) == ("switch N1", "ready",
                                                                   "lead")
        assert found["line"].startswith("next: B1 finished: switch N1 is owed by the lead")
    log.append(_log_path(tmp_path), "switch.marked", {"id": "N1", "state": "done",
                                                      "turn": "on"}, by="lead")
    found = next_step.next_line(ROUND, "B1")
    assert (found["step"], found["needs"]) == ("switch N2", "operator")
    assert found["line"].startswith("next: B1 finished: switch N2 is owed by the operator")


def test_a_closed_round_and_a_stage_out_of_the_plan_need_the_lead(opened, capsys,
                                                                 monkeypatch):
    round_dir = opened("small")
    fold(round_dir, stage("B1"), stage("B2", repo="proj-b"))
    ruling.rule(ROUND, item="unstage:B2", record=PTR, by="planner")
    stand_in(monkeypatch)

    assert next_step.next_line(ROUND, "B2") == {
        "line": "next: B2 left the plan", "step": None, "state": None, "needs": "lead",
        "driver": False}
    assert next_step.next_line(ROUND, "B7")["line"] == "next: B7 is not in the plan"

    dropping.drop(ROUND, by="operator", record=PTR, run_by="planner")
    assert next_step.next_line(ROUND, "B1") == {
        "line": "next: the round is closed", "step": None, "state": None,
        "needs": "lead", "driver": False}


def test_next_line_refuses_what_check_due_refuses(round_dir, capsys):
    with pytest.raises(BadArgument):
        next_step.next_line("")
    with pytest.raises(BadArgument):
        next_step.next_line(ROUND, "C1")
    with pytest.raises(NoRound):
        next_step.next_line("proj-a/no-such-round")
    with log.round_log(round_dir).open("ab") as written_fh:
        written_fh.write(b"not an event\n")
    with pytest.raises(Unreadable):
        next_step.next_line(ROUND)


# -- a build's level and how a parked stage is released -----------------------------------

def groups_by_stage(found: dict) -> dict[str, list[dict]]:
    by_stage: dict[str, list[dict]] = {}
    for one in found["groups"]:
        if one["stage"] is not None:
            by_stage.setdefault(one["stage"], []).append(one)
    return by_stage


@pytest.fixture
def leveled_next(leveled, monkeypatch):
    from test_queue_read import stand_in

    stand_in(monkeypatch, installed=False)
    return leveled


def test_next_says_a_level_below_the_head_and_nothing_for_a_plain_build(
        leveled_next, capsys):
    from test_show import A, set_level

    round_dir = leveled_next(B2="work")
    set_level(round_dir, "B3", "critical", kind="red-main", rank=2)
    log.append(log.round_log(round_dir), "queue.urgent", {"stage": "B4", "by": "coder"},
               by="coder")
    set_level(round_dir, "B5", "priority", kind="ruled")
    found = next_step.read(A, run_trial=False)
    by_stage = groups_by_stage(found)
    assert all("level" not in one for one in by_stage["B1"] + by_stage["B2"])
    assert by_stage["B3"][0]["level"] == {"level": "critical", "kind": "red-main",
                                          "rank": 2, "old_urgent": False,
                                          "said": "critical (kind red-main, rank 2)"}
    text = next_step.as_text(found).splitlines()
    heads = {one: text.index(next_step._head(found, by_stage[one][0]))
             for one in ("B1", "B2", "B3", "B4", "B5")}
    assert text[heads["B3"] + 1] == "level: critical (kind red-main, rank 2)"
    assert text[heads["B4"] + 1] == "level: urgent (marked before levels)"
    assert text[heads["B5"] + 1] == "level: priority (kind ruled)"
    assert not text[heads["B1"] + 1].startswith("level:")
    assert not text[heads["B2"] + 1].startswith("level:")
    assert not any(line.startswith("release:") for line in text)


def test_next_says_how_a_stage_on_hold_is_released_and_each_release_works(
        leveled_next, capsys):
    from moxi_rounds import parked
    from test_show import A, set_level

    round_dir = leveled_next()
    set_level(round_dir, "B2", "priority", kind="ruled")
    assert main(["mark", A, "B2", "--rank", "1", "--reason", "it goes first",
                 "--as", "planner"]) == 0
    assert main(["mark", "proj-a", "--park", "--record", "comms:40", "--as",
                 "planner"]) == 0
    for one in ("B1", "B3", "B4", "B5", "B6"):
        assert main(["mark", A, one, "--release", "--record", "comms:41", "--as",
                     "planner"]) == 0
    set_level(round_dir, "B1", "parked", kind="backlog")
    capsys.readouterr()
    found = next_step.read(A, run_trial=False)
    by_stage = groups_by_stage(found)
    text = next_step.as_text(found).splitlines()
    one = text.index(next_step._head(found, by_stage["B1"][0]))
    assert text[one + 1:one + 3] == [
        "parked: level parked, kind backlog",
        f"release: moxi rounds mark {A} B1 --level LEVEL --reason TEXT"]
    assert "level" not in by_stage["B1"][0]
    two = text.index(next_step._head(found, by_stage["B2"][0]))
    assert text[two + 1:two + 4] == [
        "level: parked (kind ruled, rank 1)",
        "parked: project's mark, record comms:40",
        f"release: moxi rounds mark {A} B2 --release --record PTR"]
    assert by_stage["B2"][0]["release"] == f"moxi rounds mark {A} B2 --release --record PTR"
    assert "release" not in by_stage["B3"][0]

    def run_line(line: str, **filled: str) -> None:
        argv = line.split()[2:]
        argv = [filled.get(word, word) for word in argv]
        assert main([*argv, "--as", "planner"]) == 0

    run_line(by_stage["B2"][0]["release"], PTR="comms:42")
    run_line(by_stage["B1"][0]["release"], LEVEL="normal", TEXT="released")
    capsys.readouterr()
    state = states.fold(log.read(log.round_log(round_dir)))
    register = states.fold(log.read(log.project_log(round_dir.parent)))
    assert parked.of(state, register, "B1") is None
    assert parked.of(state, register, "B2") is None
    after = groups_by_stage(next_step.read(A, run_trial=False))
    assert "on_hold" not in after["B1"][0] and "release" not in after["B2"][0]
    assert after["B2"][0]["level"]["level"] == "priority"
    assert after["B2"][0]["level"]["rank"] == 1


def test_a_stage_parked_by_its_own_mark_says_the_mark_and_its_release(
        leveled_next, capsys):
    from test_show import A, set_level

    round_dir = leveled_next()
    # A park of a stage with an open build sets its level: the level holds it.
    assert main(["mark", A, "B1", "--park", "--record", "comms:43", "--as",
                 "planner"]) == 0
    # A stage's own mark beside a build at a level that runs, as a log may hold one.
    set_level(round_dir, "B2", "priority", kind="ruled")
    log.append(log.round_log(round_dir), "stage.parked",
               {"stage": "B2", "state": "parked", "record": "comms:44"}, by="planner")
    capsys.readouterr()
    found = next_step.read(A, run_trial=False)
    by_stage = groups_by_stage(found)
    text = next_step.as_text(found).splitlines()
    one = text.index(next_step._head(found, by_stage["B1"][0]))
    assert text[one + 1:one + 3] == [
        "parked: level parked, record comms:43",
        f"release: moxi rounds mark {A} B1 --level LEVEL --reason TEXT"]
    two = text.index(next_step._head(found, by_stage["B2"][0]))
    assert text[two + 1:two + 4] == [
        "level: priority (kind ruled)", "parked: own mark, record comms:44",
        f"release: moxi rounds mark {A} B2 --release --record PTR"]


def test_next_says_levels_of_other_names_and_a_level_no_longer_configured(
        leveled_next, capsys, write_config):
    from test_show import A, RENAMED, set_level

    write_config(RENAMED)
    round_dir = leveled_next()
    set_level(round_dir, "B1", "now", kind="red-main")
    set_level(round_dir, "B2", "usual", kind="work")
    set_level(round_dir, "B3", "hotfix")
    set_level(round_dir, "B4", "usual", rank=2)
    by_stage = groups_by_stage(next_step.read(A, run_trial=False))
    assert by_stage["B1"][0]["level"]["said"] == "now (kind red-main)"
    assert "level" not in by_stage["B2"][0]
    assert by_stage["B3"][0]["level"]["said"] == "hotfix"
    assert by_stage["B4"][0]["level"]["said"] == "usual (rank 2)"
