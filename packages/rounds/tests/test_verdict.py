"""`verdict`: recording a design report's verdict against the version it read, what a
publishable one takes out of the record, and the standing the verdicts give a design."""

from __future__ import annotations

import hashlib
import json

import design_kit
import pytest
from moxi import times as moxi_times

from moxi_rounds import (dropping, freezing, index, log, opening, questions, ruling,
                         stages, state, step_workers, verdicts, versions)
from moxi_rounds.cli import main
from moxi_rounds.errors import BadBlock, NoRound, Refused

ROUND = "proj-a/a-round"
ASKED = "Do agent-read times follow the settings?"
AT = "2026-01-02T03:04:05Z"


@pytest.fixture
def opened(tmp_path, add_project, capsys):
    """`opened(flow="full")`: open `a-round` of `proj-a` on that flow and return its
    folder."""
    add_project("proj-a", notes_root=tmp_path / "notes")

    def open_on(flow: str = "full"):
        opening.open_round(ROUND, description="a placeholder round", by="planner",
                           flow=flow)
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


def stage(id_, *, after="[]") -> str:
    return "\n".join(["[[stage]]", f'id = "{id_}"', 'repo = "proj-a"',
                      f'branch = "branch-{id_.lower()}"', 'done_when = "tests"',
                      f"after = {after}"])


#: A ruling search by words that no ruling of these tests matches, which a round
#: held to the ruling search declares.
SEARCH = '[[search]]\nwords = "zebrafinch"'


def fold(round_dir, *entries, prose="What the round builds."):
    """Write `design.md` with a block of `entries` and freeze it."""
    text = (f"# A design\n\n{prose}\n\n```toml rounds\n"
            + "\n\n".join([*entries, SEARCH]) + "\n```\n")
    (round_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(text)), encoding="utf-8")
    return freezing.freeze(ROUND, by="scout")


def finding(id_, severity="minor", state_="open", text="a line is unclear") -> str:
    return "\n".join(["[[finding]]", f'id = "{id_}"', f'severity = "{severity}"',
                      f'state = "{state_}"', f'text = "{text}"'])


def report(round_dir, verdict="publishable", *, design=1, pass_="full", name="report.md",
           findings=(), prose="What the pass found.", model="a-model", searched=True):
    """Write a design report in the round's folder and return its path: one of a full
    pass says the code was searched, unless `searched` is false."""
    keys = ['kind = "design"', f'verdict = "{verdict}"', f'pass = "{pass_}"',
            'by = "critic"', f'model = "{model}"', f"design = {design}"]
    keys += ['exists = "searched"'] if pass_ == "full" and searched else []
    text = (f"# A report\n\n{prose}\n\n```toml rounds\n" + "\n".join(keys)
            + "".join(f"\n\n{one}" for one in findings) + "\n```\n")
    path = round_dir / name
    path.write_text(text, encoding="utf-8")
    return path


def other(round_dir, kind) -> str:
    """A report of another kind, whole and well formed."""
    keys = {"step": ['verdict = "publishable"', 'pass = "full"', 'stage = "B1"',
                     f'head = "{"0" * 40}"', 'step = "a-step"'],
            "majors": ['stages = ["B1"]'], "retro": []}[kind]
    path = round_dir / f"{kind}-report.md"
    path.write_text("```toml rounds\n" + "\n".join(
        [f'kind = "{kind}"', 'by = "critic"', 'model = "a-model"', *keys]) + "\n```\n",
        encoding="utf-8")
    return path


def record(path, **more):
    return verdicts.record(ROUND, path, by="critic", **more)


def events(round_dir):
    return log.read(log.round_log(round_dir))


def folded(round_dir):
    return state.fold(events(round_dir))


def raw(round_dir) -> bytes:
    return log.round_log(round_dir).read_bytes()


def standing(round_dir) -> str:
    return str(versions.standing(folded(round_dir)))


def build(round_dir, stage_id, *more):
    """Record that a build of the stage was commissioned, and each event of `more`
    after it, as the verbs that make them will."""
    path = log.round_log(round_dir)
    log.append(path, "build.commissioned", {"stage": stage_id, "repo": "proj-a",
                                            "branch": f"branch-{stage_id.lower()}"},
               by="coder")
    for name in more:
        fields = {"stage": stage_id, "tip": "0" * 40} if name == "finish.done" else {
            "stage": stage_id}
        log.append(path, name, fields, by="coder")


def line_with(path, needle: str) -> int:
    lines = path.read_text(encoding="utf-8").splitlines()
    return next(n for n, line in enumerate(lines, 1) if needle in line)


# -- recording -------------------------------------------------------------------------

def test_a_verdict_is_one_event_that_holds_what_the_report_says(round_dir):
    fold(round_dir, question("Q1"))
    path = report(round_dir, "fold-first", findings=[
        finding("L1", "major", "open", "a gate reads prose"), finding("L2", "note")],
        searched=False)
    data, written = path.read_bytes(), path.stat().st_mtime_ns

    done = record(path, at=AT)

    [event] = [one for one in events(round_dir) if one["type"] == "verdict.recorded"]
    assert {key: event[key] for key in event if key not in ("v", "n")} == {
        "at": AT, "actor": "critic", "type": "verdict.recorded", "kind": "design",
        "pass": "full", "verdict": "fold-first", "design": 1, "model": "a-model",
        "by": "critic", "report": "report.md",
        "sha256": hashlib.sha256(data).hexdigest(),
        "findings": [
            {"id": "L1", "severity": "major", "state": "open",
             "text": "a gate reads prose"},
            {"id": "L2", "severity": "note", "state": "open",
             "text": "a line is unclear"}]}
    assert done.event == event and done.name == ROUND
    assert (done.verdict.verdict, done.verdict.design, done.verdict.n) == (
        "fold-first", 1, event["n"])
    assert str(done.standing) == "fold-first@v1"
    # The report is read and never written.
    assert (path.read_bytes(), path.stat().st_mtime_ns) == (data, written)
    assert sorted(one.name for one in round_dir.iterdir()) == [
        "design.md", "report.md", "round-note.md", "round.jsonl", "versions"]


def test_a_report_outside_the_rounds_dir_is_named_by_its_whole_path(
        round_dir, tmp_path):
    fold(round_dir, question("Q1"))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    path = report(elsewhere)

    assert record(path).verdict.report == str(path)


def test_a_verdict_is_recorded_for_the_version_it_read_after_a_later_one_was_frozen(
        round_dir):
    fold(round_dir, question("Q1"))
    path = report(round_dir, "fold-first", design=1)
    fold(round_dir, question("Q1"), prose="What the round builds, said better.")
    (round_dir / "design.md").write_text("edited since, with no block\n", encoding="utf-8")

    done = record(path)

    assert done.verdict.design == 1
    found = folded(round_dir)
    assert [one.design for one in versions.design_verdicts(found)] == [1]
    assert versions.design_verdicts(found, 2) == ()
    # The newer version has no verdict of its own.
    assert str(done.standing) == standing(round_dir) == "none"
    assert versions.standing(found).version == 2


def test_a_verb_stopped_right_after_its_append_has_applied_everything(round_dir):
    fold(round_dir, question("Q1"), question("Q2"))
    fold(round_dir, question("Q2"))
    before = len(events(round_dir))

    record(report(round_dir, design=2))

    # One event is the whole act: the log as it stands folds to the applied record.
    assert len(events(round_dir)) == before + 1
    assert questions.find(folded(round_dir), "Q1").state == questions.WITHDRAWN


# -- what is refused -------------------------------------------------------------------

def test_a_report_whose_block_cannot_be_read_is_refused_with_its_line(round_dir):
    fold(round_dir, question("Q1"))
    path = report(round_dir)
    path.write_text(path.read_text(encoding="utf-8").replace(
        'pass = "full"', 'pass = "thorough"'), encoding="utf-8")
    before = raw(round_dir)

    with pytest.raises(BadBlock) as refused:
        record(path)

    assert refused.value.file == path
    assert [one.line for one in refused.value.problems] == [line_with(path, "pass =")]
    assert raw(round_dir) == before


def test_a_file_that_is_no_report_is_refused(round_dir):
    fold(round_dir, question("Q1"))
    before = raw(round_dir)

    with pytest.raises(BadBlock) as refused:
        record(round_dir / "no-such-report.md")

    assert refused.value.file == round_dir / "no-such-report.md"
    assert raw(round_dir) == before


@pytest.mark.parametrize("frozen, named", [(0, 1), (1, 2), (2, 3)])
def test_a_report_of_a_version_never_frozen_is_refused(round_dir, frozen, named):
    for number in range(frozen):
        fold(round_dir, question("Q1"), prose=f"The design, written {number} times over.")
    path = report(round_dir, design=named)
    before = raw(round_dir)

    with pytest.raises(BadBlock) as refused:
        record(path)

    [problem] = refused.value.problems
    assert problem.line == line_with(path, "design =")
    assert f"read version {named} of the design of {ROUND}, which was never frozen" in (
        problem.what)
    assert ("no version of the design was frozen", "the one version frozen is 1",
            "the versions frozen are 1 to 2")[frozen] in problem.what
    assert raw(round_dir) == before


def test_a_publishable_report_with_an_open_major_is_refused_at_the_finding(round_dir):
    fold(round_dir, question("Q1"))
    path = report(round_dir, findings=[finding("L1", "major", "open")])
    before = raw(round_dir)

    with pytest.raises(BadBlock) as refused:
        record(path)

    assert [one.line for one in refused.value.problems] == [line_with(path, "[[finding]]")]
    assert raw(round_dir) == before


def test_a_report_recorded_already_is_refused_under_any_name(round_dir):
    fold(round_dir, question("Q1"))
    path = report(round_dir, "fold-first")
    record(path, at=AT)
    copy = round_dir / "copy.md"
    copy.write_bytes(path.read_bytes())
    before = raw(round_dir)

    for again in (path, copy):
        with pytest.raises(Refused) as refused:
            record(again)
        [unmet] = refused.value.unmet
        assert (f"a report with these bytes was recorded already, at "
                f"{moxi_times.moment(AT)} by critic "
                "as report.md") in unmet.reason
        assert unmet.fix == f"moxi rounds show {ROUND}"
    assert raw(round_dir) == before


def test_a_copied_report_with_new_content_is_a_new_report(round_dir):
    fold(round_dir, question("Q1"))
    record(report(round_dir, "fold-first", findings=[finding("L1", "major")]))
    record(report(round_dir, "publishable", pass_="re-check", name="copy.md",
                  findings=[finding("L1", "major", "fixed")]))
    # The same file, written again with other content, is new too.
    record(report(round_dir, "publishable", pass_="re-check", prose="Read once more."))

    found = versions.design_verdicts(folded(round_dir))
    assert [(one.report, one.verdict, one.pass_) for one in found] == [
        ("report.md", "fold-first", "full"), ("copy.md", "publishable", "re-check"),
        ("report.md", "publishable", "re-check")]
    assert len({one.sha256 for one in found}) == 3


def test_a_retrospective_is_recorded_with_who_wrote_it_and_the_report(round_dir):
    fold(round_dir, question("Q1"), stage("B1"))
    path = other(round_dir, "retro")

    record(path)

    event = events(round_dir)[-1]
    assert {key: event[key] for key in ("type", "kind", "by", "model", "report")} == {
        "type": "verdict.recorded", "kind": "retro", "by": "critic", "model": "a-model",
        "report": "retro-report.md"}
    assert "verdict" not in event and "pass" not in event
    assert folded(round_dir).verdicts[-1].kind == "retro"


def test_a_retrospective_is_refused_in_a_flow_with_no_retro_step(opened):
    round_dir = opened("fix")
    path = other(round_dir, "retro")
    before = raw(round_dir)

    with pytest.raises(Refused) as refused:
        record(path)

    [unmet] = refused.value.unmet
    assert "the flow fix of proj-a/a-round has no retro step" in unmet.reason
    assert unmet.fix == "moxi rounds mark proj-a/a-round --flow NAME"
    assert raw(round_dir) == before


def test_a_retrospective_recorded_already_is_refused(round_dir):
    path = other(round_dir, "retro")
    record(path)
    before = raw(round_dir)

    with pytest.raises(Refused) as refused:
        record(path)

    assert "recorded already" in refused.value.unmet[0].reason
    assert raw(round_dir) == before


def test_a_design_report_is_refused_where_the_flow_verifies_no_design(opened):
    round_dir = opened("small")
    fold(round_dir, question("Q1"))
    path = report(round_dir)
    before = raw(round_dir)

    with pytest.raises(Refused) as refused:
        record(path)

    [unmet] = refused.value.unmet
    assert "the flow small of proj-a/a-round has no verify-design step" in unmet.reason
    assert unmet.fix == f"moxi rounds mark {ROUND} --flow NAME"
    assert raw(round_dir) == before


def test_a_round_that_ended_takes_no_verdict(round_dir):
    fold(round_dir, question("Q1"))
    path = report(round_dir)
    dropping.drop(ROUND, by="operator", record="comms:1234567", run_by="planner")
    before = raw(round_dir)

    with pytest.raises(Refused, match="was dropped and stays as it ended"):
        record(path)

    assert raw(round_dir) == before


def test_a_round_never_opened_has_no_verdict(round_dir):
    with pytest.raises(NoRound):
        verdicts.record("proj-a/no-such-round", report(round_dir), by="critic")


# -- the standing ----------------------------------------------------------------------

def test_a_design_never_frozen_stands_at_none(round_dir):
    found = versions.standing(folded(round_dir))

    assert (str(found), found.word, found.version, found.verdict) == (
        "none", versions.NONE, None, None)


def test_the_standing_is_read_from_the_verdicts_of_the_current_version(round_dir):
    said = []
    fold(round_dir, question("Q1"))
    said.append(standing(round_dir))
    record(report(round_dir, "fold-first", name="one.md"))
    said.append(standing(round_dir))
    record(report(round_dir, "publishable", pass_="re-check", name="two.md"))
    said.append(standing(round_dir))
    record(report(round_dir, "fold-first", pass_="re-check", name="three.md"))
    said.append(standing(round_dir))
    # A design frozen again has no verdict yet, whatever the one before it had.
    fold(round_dir, question("Q1"), prose="What the round builds, said better.")
    said.append(standing(round_dir))
    # A verdict that read the earlier version is recorded and is not the standing.
    record(report(round_dir, "publishable", pass_="re-check", name="four.md", design=1,
                  prose="What a late pass of the first version found."))
    said.append(standing(round_dir))
    record(report(round_dir, "publishable", pass_="re-check", name="five.md", design=2))
    said.append(standing(round_dir))
    fold(round_dir, question("Q1"), prose="What the round builds, said a third way.")
    said.append(standing(round_dir))

    # The third report sent back a version that stood at publishable, which stays.
    assert said == ["none", "fold-first@v1", "publishable@v1", "publishable@v1", "none",
                    "none", "publishable@v2", "none"]
    found = versions.standing(folded(round_dir))
    assert (found.version, found.verdict) == (3, None)


def test_the_standing_names_the_verdict_that_gives_it(round_dir):
    fold(round_dir, question("Q1"))
    record(report(round_dir, "fold-first"))

    found = versions.standing(folded(round_dir))

    assert found.word == "fold-first" and found.version == 1
    assert found.verdict == folded(round_dir).verdicts[-1]


# -- what a publishable verdict takes out ----------------------------------------------

def taken_away(round_dir):
    """A round whose second version took away a question, a hold, a stage and a wait."""
    fold(round_dir, question("Q1"), question("Q2"), stage("B1"), stage("B2"),
         stage("B3", after='["B1", "B2"]'), stage("B4"))
    return fold(round_dir, question("Q2", blocks='["B2"]'), stage("B1"), stage("B2"),
                stage("B3", after='["B2"]'))


def test_a_publishable_verdict_applies_what_its_version_took_away(round_dir):
    frozen = taken_away(round_dir)
    assert {one.what for one in frozen.plan.pending} == {
        "question", "blocks", "stage", "after"}
    before = folded(round_dir)
    assert questions.find(before, "Q1").state == questions.OPEN
    assert questions.find(before, "Q2").blocks == "all"
    assert stages.find(before, "B3").after == ("B1", "B2")
    assert stages.state_of(before, "B4") == stages.PLANNED

    done = record(report(round_dir, design=2))

    assert done.event["applied"] == [
        {"what": "after", "id": "B3", "gone": ["B1"]},
        {"what": "stage", "id": "B4"},
        {"what": "blocks", "id": "Q2", "gone": ["B1", "B3", "B4"], "blocks": ["B2"]},
        {"what": "question", "id": "Q1"}]
    assert done.event["not_applied"] == []
    after = folded(round_dir)
    assert questions.find(after, "Q1").state == questions.WITHDRAWN
    assert questions.find(after, "Q2").blocks == ("B2",)
    assert questions.find(after, "Q2").state == questions.OPEN
    assert stages.find(after, "B3").after == ("B2",)
    assert stages.state_of(after, "B4") == stages.LEFT
    assert [one.id for one in stages.in_plan(after)] == ["B1", "B2", "B3"]
    assert versions.outstanding(after, 2) == ()
    # What the version took away is still on its record.
    assert len(versions.pending_removals(after, 2)) == 4
    # The events written: the one verdict.
    assert [one["type"] for one in events(round_dir)][-2:] == [
        "design.frozen", "verdict.recorded"]


def test_a_verdict_that_sends_the_design_back_applies_nothing(round_dir):
    taken_away(round_dir)
    before = folded(round_dir)

    done = record(report(round_dir, "fold-first", design=2,
                         findings=[finding("L1", "major")]))

    assert "applied" not in done.event and "not_applied" not in done.event
    after = folded(round_dir)
    assert after.questions == before.questions and after.stages == before.stages
    assert questions.left_stages(after) == frozenset()
    assert len(versions.outstanding(after, 2)) == 4


@pytest.mark.parametrize("built, why", [
    ((), "B4 has an open build, and a stage with one leaves only after that build "
         "is dropped"),
    (("finish.done",), "B4 is finished: its work is met, and a finished stage has "
                       "nothing to leave")])
def test_a_stage_with_a_build_is_not_taken_out_and_is_named(round_dir, built, why, capsys):
    taken_away(round_dir)
    build(round_dir, "B4", *built)

    assert main(["verdict", ROUND, str(report(round_dir, design=2)), "--as", "critic"]) == 0

    printed = capsys.readouterr().out
    event = events(round_dir)[-1]
    assert event["not_applied"] == [{"what": "stage", "id": "B4", "why": why}]
    assert f"not applied: the stage B4 is gone from the block: {why}" in printed
    assert {"what": "stage", "id": "B4"} not in event["applied"]
    assert len(event["applied"]) == 3
    assert stages.state_of(folded(round_dir), "B4") == stages.PLANNED


def test_a_finished_stage_is_named_by_each_verdict_and_is_not_outstanding(round_dir):
    taken_away(round_dir)
    build(round_dir, "B4", "finish.done")
    assert "B4" not in [one.id for one in versions.outstanding(folded(round_dir), 2)]
    record(report(round_dir, design=2))

    again = record(report(round_dir, design=2, pass_="re-check", name="again.md"))

    assert again.event["applied"] == []
    assert [(one["id"], one["why"].partition(":")[0])
            for one in again.event["not_applied"]] == [("B4", "B4 is finished")]


def test_a_finished_stage_a_ruling_took_out_is_not_named(round_dir):
    taken_away(round_dir)
    log.append(log.round_log(round_dir), "finish.done", {"stage": "B4", "tip": "0" * 40},
               by="coder")
    log.append(log.round_log(round_dir), "ruling.recorded",
               {"id": "C90", "record": "comms:1234567", "kind": "process",
                "rules": "unstage:B4"}, by="planner")

    assert record(report(round_dir, design=2)).event["not_applied"] == []


def test_a_stage_whose_build_was_dropped_is_taken_out(round_dir):
    taken_away(round_dir)
    build(round_dir, "B4", "build.dropped")

    record(report(round_dir, design=2))

    assert stages.state_of(folded(round_dir), "B4") == stages.LEFT


def test_only_what_still_stands_is_applied(round_dir):
    taken_away(round_dir)
    ruling.rule(ROUND, item="Q1", text="They follow the settings.", said="the operator's words",
                record="comms:1234567", by="planner")
    ruling.rule(ROUND, item="unstage:B4", record="comms:1234567", by="planner")
    ruling.rule(ROUND, item="unafter:B3=B1", record="comms:1234567", by="planner")
    ruling.rule(ROUND, item="narrow:Q2=none", record="comms:1234567", by="planner")

    done = record(report(round_dir, design=2))

    assert done.event["applied"] == [] and done.event["not_applied"] == []
    after = folded(round_dir)
    assert questions.find(after, "Q1").state == questions.RULED
    assert questions.find(after, "Q2").blocks == "none"


def test_a_hold_a_verdict_made_smaller_stays_so_when_an_earlier_ruling_is_taken_back(
        round_dir):
    fold(round_dir, question("Q1"), question("Q2"), stage("B1"), stage("B2"), stage("B3"))
    ruling.rule(ROUND, item="narrow:Q2=B2,B3", record="comms:1234567", by="planner")
    fold(round_dir, question("Q1"), question("Q2", blocks='["B2"]'), stage("B1"),
         stage("B2"), stage("B3"))
    record(report(round_dir, design=2))
    assert questions.find(folded(round_dir), "Q2").blocks == ("B2",)

    ruling.rule(ROUND, item="revoke:C1", record="comms:1234567", by="planner")

    found = questions.find(folded(round_dir), "Q2")
    assert (found.state, found.blocks) == (questions.OPEN, ("B2",))


def test_a_question_a_design_declared_reads_as_open_again_when_its_answer_is_taken_back(
        round_dir):
    fold(round_dir, question("Q1", blocks='["B1"]'), stage("B1"))
    ruling.rule(ROUND, item="Q1", text="They follow the settings.", said="the operator's words",
                record="comms:1234567", by="planner")
    assert questions.find(folded(round_dir), "Q1").state == questions.RULED

    ruling.rule(ROUND, item="revoke:C1", record="comms:1234567", by="planner")

    found = questions.find(folded(round_dir), "Q1")
    assert (found.state, found.blocks) == (questions.OPEN, ("B1",))


def test_a_verdict_for_an_earlier_version_applies_what_that_version_took_away(round_dir):
    taken_away(round_dir)
    path = report(round_dir, design=2)
    # The third version takes nothing more away, and still leaves the same out.
    fold(round_dir, question("Q2", blocks='["B2"]'), stage("B1"), stage("B2"),
         stage("B3", after='["B2"]'), prose="What the round builds, said better.")

    done = record(path)

    assert len(done.event["applied"]) == 4
    assert str(done.standing) == "none"
    assert versions.outstanding(folded(round_dir), 3) == ()


def test_a_verdict_for_an_earlier_version_leaves_what_the_design_declares_again(
        round_dir, capsys):
    whole = (question("Q1"), question("Q2"), stage("B1"), stage("B2"))
    fold(round_dir, *whole)
    fold(round_dir, design_kit.ROUND_LINE, question("Q1"), stage("B1"))
    fold(round_dir, *whole, prose="What the round builds, with both back.")

    assert main(["verdict", ROUND, str(report(round_dir, design=2)), "--as", "critic"]) == 0

    event = events(round_dir)[-1]
    assert event["applied"] == []
    assert event["not_applied"] == [
        {"what": "stage", "id": "B2",
         "why": "version 3 of the design plans B2 again, and a pass that read version "
                "2 does not take out what the design says now"},
        {"what": "question", "id": "Q2",
         "why": "version 3 of the design asks Q2 again, and a pass that read version "
                "2 does not take out what the design says now"}]
    assert "not applied: the question Q2 is gone from the block: version 3" in (
        capsys.readouterr().out)
    after = folded(round_dir)
    assert stages.state_of(after, "B2") == stages.PLANNED
    assert questions.find(after, "Q2").state == questions.OPEN
    # The design as it is can be frozen again, and a pass of it has nothing to undo.
    fold(round_dir, *whole, prose="What the round builds, said once more.")
    done = record(report(round_dir, design=4, pass_="re-check", name="again.md"))
    assert str(done.standing) == "publishable@v4"
    assert done.event["applied"] == [] and done.event["not_applied"] == []


def test_a_verdict_for_an_earlier_version_leaves_a_wait_the_design_has_again(round_dir):
    fold(round_dir, stage("B1"), stage("B2"), stage("B3", after='["B1", "B2"]'))
    fold(round_dir, stage("B1"), stage("B2"), stage("B3"))
    fold(round_dir, stage("B1"), stage("B2"), stage("B3", after='["B2"]'))

    done = record(report(round_dir, design=2))

    assert done.event["applied"] == [{"what": "after", "id": "B3", "gone": ["B1"]}]
    [left] = done.event["not_applied"]
    assert (left["what"], left["id"], left["gone"]) == ("after", "B3", ["B2"])
    assert "version 3 of the design has B3 wait for B2 again" in left["why"]
    assert stages.find(folded(round_dir), "B3").after == ("B2",)


@pytest.mark.parametrize("now, applied", [
    ('["B1"]', True),           # as narrow as the version the pass read
    ('"none"', True),           # narrower still
    ('["B1", "B3"]', False),    # another stage held: not as narrow
    ('["B1", "B2"]', False)])   # the stage taken off is held again
def test_a_verdict_for_an_earlier_version_narrows_a_hold_only_while_the_design_still_does(
        round_dir, now, applied):
    plan = (stage("B1"), stage("B2"), stage("B3"))
    fold(round_dir, question("Q1", blocks='["B1", "B2"]'), *plan)
    fold(round_dir, question("Q1", blocks='["B1"]'), *plan)
    fold(round_dir, question("Q1", blocks=now), *plan, prose="What the round builds now.")

    done = record(report(round_dir, design=2))

    if applied:
        assert done.event["applied"] == [
            {"what": "blocks", "id": "Q1", "gone": ["B2"], "blocks": ["B1"]}]
        assert done.event["not_applied"] == []
        assert questions.find(folded(round_dir), "Q1").blocks == ("B1",)
    else:
        assert done.event["applied"] == []
        [left] = done.event["not_applied"]
        assert (left["what"], left["id"]) == ("blocks", "Q1")
        assert "version 3 of the design has Q1 hold up more than version 2 did" in (
            left["why"])
        assert "B2" in questions.find(folded(round_dir), "Q1").blocks


def test_a_verdict_leaves_a_question_gone_from_the_current_block_as_narrow(round_dir):
    plan = (stage("B1"), stage("B2"))
    fold(round_dir, question("Q1", blocks='["B1", "B2"]'), *plan)
    fold(round_dir, question("Q1", blocks='["B1"]'), *plan)
    fold(round_dir, *plan)

    done = record(report(round_dir, design=2))

    assert done.event["applied"] == [
        {"what": "blocks", "id": "Q1", "gone": ["B2"], "blocks": ["B1"]}]
    assert questions.find(folded(round_dir), "Q1").state == questions.OPEN


def test_a_narrowing_takes_off_only_the_stages_its_version_took_off(round_dir, capsys):
    plan = (stage("B1"), stage("B2"), stage("B3"))
    fold(round_dir, question("Q1", blocks='["B1", "B2"]'), *plan)
    frozen = fold(round_dir, question("Q1", blocks='["B1"]'), *plan)
    assert frozen.plan.pending == (
        state.Pending("blocks", "Q1", gone=("B2",), blocks=("B1",)),)
    assert main(["mark", ROUND, "Q1", "--blocks", "B1,B2,B3"]) == 0

    done = record(report(round_dir, design=2))

    assert done.event["applied"] == [
        {"what": "blocks", "id": "Q1", "gone": ["B2"], "blocks": ["B1", "B3"]}]
    assert questions.find(folded(round_dir), "Q1").blocks == ("B1", "B3")
    assert versions.outstanding(folded(round_dir), 2) == ()


def test_a_narrowing_of_a_hold_on_every_stage_leaves_a_stage_the_round_gained_since(
        round_dir):
    fold(round_dir, question("Q1"), stage("B1"), stage("B2"))
    frozen = fold(round_dir, question("Q1", blocks='["B1"]'), stage("B1"), stage("B2"))
    assert frozen.plan.pending[0].gone == ("B2",)
    fold(round_dir, question("Q1", blocks='["B1"]'), stage("B1"), stage("B2"), stage("B3"))

    done = record(report(round_dir, design=2))

    assert done.event["applied"] == [
        {"what": "blocks", "id": "Q1", "gone": ["B2"], "blocks": ["B1", "B3"]}]
    # The version that carries the new stage takes it off when a pass reads it.
    again = record(report(round_dir, design=3, pass_="re-check", name="again.md"))
    assert again.event["applied"] == [
        {"what": "blocks", "id": "Q1", "gone": ["B3"], "blocks": ["B1"]}]


def test_a_narrowing_to_no_stage_leaves_the_hold_at_none(round_dir):
    fold(round_dir, question("Q1"), stage("B1"), stage("B2"))
    fold(round_dir, question("Q1", blocks='"none"'), stage("B1"), stage("B2"))

    done = record(report(round_dir, design=2))

    assert done.event["applied"] == [
        {"what": "blocks", "id": "Q1", "gone": ["B1", "B2"], "blocks": "none"}]
    assert questions.find(folded(round_dir), "Q1").blocks == "none"


def test_a_second_publishable_verdict_has_nothing_left_to_apply(round_dir):
    taken_away(round_dir)
    record(report(round_dir, design=2))

    done = record(report(round_dir, design=2, pass_="re-check", name="again.md"))

    assert done.event["applied"] == [] and done.event["not_applied"] == []


def test_a_stage_a_verdict_took_out_does_not_come_back(round_dir):
    taken_away(round_dir)
    record(report(round_dir, design=2))

    with pytest.raises(BadBlock, match="B4"):
        fold(round_dir, question("Q2", blocks='["B2"]'), stage("B1"), stage("B2"),
             stage("B3", after='["B2"]'), stage("B4"))


# -- where a verdict is shown ----------------------------------------------------------

def test_the_command_prints_what_was_recorded_and_the_standing(round_dir, capsys):
    taken_away(round_dir)
    path = report(round_dir, design=2)

    assert main(["verdict", ROUND, str(path), "--as", "critic"]) == 0

    out = capsys.readouterr().out.splitlines()
    assert out[0] == (f"recorded for {ROUND}: publishable for v2 of its design, full "
                      "pass by critic, model a-model")
    assert out[1] == "report: report.md"
    assert out[2] == f"sha256: {hashlib.sha256(path.read_bytes()).hexdigest()}"
    assert out[3:] == [
        "applied: B3 waits for B1 no longer",
        "applied: the stage B4 is gone from the block",
        "applied: Q2 holds up fewer stages: B2",
        "applied: the question Q1 is gone from the block",
        "standing: publishable@v2"]
    assert events(round_dir)[-1]["actor"] == "critic"


def test_a_refusal_exits_with_the_file_and_the_line(round_dir, capsys):
    fold(round_dir, question("Q1"))
    path = report(round_dir, design=4)

    assert main(["verdict", ROUND, str(path)]) == 3

    err = capsys.readouterr().err
    assert f"line {line_with(path, 'design =')}: the report read version 4" in err
    assert main(["verdict", ROUND]) == 2


def test_verdicts_and_the_standing_are_shown_and_in_the_note(round_dir, capsys):
    taken_away(round_dir)
    assert main(["show", ROUND]) == 0
    before = capsys.readouterr().out
    assert "standing: none" in before and "verdicts: none" in before
    assert "pending in v2: the stage B4 is gone from the block" in before
    record(report(round_dir, "fold-first", design=1, name="first.md",
                  findings=[finding("L1", "major", "open", "a gate reads prose")]),
           at=AT)
    build(round_dir, "B4")
    path = report(round_dir, design=2)
    record(path, at=AT)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()

    assert main(["show", ROUND]) == 0
    shown = capsys.readouterr().out
    assert main(["show", ROUND, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    note = (round_dir / "round-note.md").read_text(encoding="utf-8")

    assert "standing: publishable@v2\n" in shown
    assert "verdicts: 2\n" in shown
    assert "  fold-first for v1: full pass by critic, model a-model\n" in shown
    assert "    finding L1: major, open: a gate reads prose\n" in shown
    assert (f"    report: report.md   sha256: {digest}   recorded: "
            f"{moxi_times.moment(AT)} by critic\n"
            in shown)
    assert "    applied: the question Q1 is gone from the block\n" in shown
    assert ("    not applied: the stage B4 is gone from the block: B4 has an open "
            "build") in shown
    # What was applied waits no longer; the stage that stayed still does.
    assert [line for line in shown.splitlines() if line.startswith("pending in")] == [
        "pending in v2: the stage B4 is gone from the block"]
    assert "verdict.recorded  publishable for v2" in shown
    assert data["standing"] == "publishable@v2"
    assert [(one["version"], one["verdict"], one["pass"], one["by"], one["model"],
             one["report"], one["flags"]) for one in data["verdicts"]] == [
        (1, "fold-first", "full", "critic", "a-model", "first.md", []),
        (2, "publishable", "full", "critic", "a-model", "report.md",
         ["extra-full-pass"])]
    assert data["verdicts"][0]["findings"] == [
        {"id": "L1", "severity": "major", "state": "open", "text": "a gate reads prose"}]
    assert [one["id"] for one in data["verdicts"][1]["applied"]] == ["B3", "Q2", "Q1"]
    assert [one["id"] for one in data["verdicts"][1]["not_applied"]] == ["B4"]
    assert [one["id"] for one in data["versions"][-1]["outstanding"]] == ["B4"]
    assert "- standing: publishable@v2\n" in note
    assert "## Verdicts\n\n- fold-first for v1: full pass by critic, model a-model\n" in (
        note)
    assert "  - finding L1: major, open: a gate reads prose\n" in note
    assert "  - applied: the question Q1 is gone from the block\n" in note
    assert "- pending in v2: the stage B4 is gone from the block\n" in note


def test_a_flag_recorded_with_a_verdict_is_kept_and_shown(round_dir, capsys):
    fold(round_dir, question("Q1"))
    log.append(log.round_log(round_dir), "verdict.recorded",
               {"kind": "design", "pass": "full", "verdict": "publishable", "design": 1,
                "model": "a-model", "by": "critic", "report": "report.md",
                "sha256": "0" * 64, "findings": [], "flags": ["a-flag"]},
               by="critic")

    assert folded(round_dir).verdicts[-1].flags == ("a-flag",)
    assert main(["show", ROUND]) == 0
    assert "model a-model   flags: a-flag\n" in capsys.readouterr().out


def test_verdicts_and_the_standing_are_in_the_index_and_the_list(round_dir, capsys):
    taken_away(round_dir)
    record(report(round_dir, "fold-first", design=1, name="first.md",
                  findings=[finding("L1", "major")]), at=AT)
    record(report(round_dir, design=2), at=AT)

    found = index.read("proj-a", round_dir.parent, "a-round")

    assert [item.body["standing"] for item in found.of(index.VERSION)] == [
        "publishable@v2"]
    assert found.of(index.VERDICT) == (
        index.Item(index.VERDICT, "d1", {
            "version": 1, "verdict": "fold-first", "pass": "full", "by": "critic",
            "model": "a-model", "report": "first.md", "at": AT, "flags": []}),
        index.Item(index.VERDICT, "d2", {
            "version": 2, "verdict": "publishable", "pass": "full", "by": "critic",
            "model": "a-model", "report": "report.md", "at": AT,
            "flags": ["extra-full-pass"]}))
    assert found.of(index.PENDING) == ()
    assert main(["list"]) == 0
    assert (f"{ROUND}   open   flow full   step docket, ready   "
            "design: publishable@v2   ") in capsys.readouterr().out
    assert main(["list", "--json"]) == 0
    [listed] = json.loads(capsys.readouterr().out)["rounds"]
    assert listed["standing"] == "publishable@v2"


def test_a_round_with_no_frozen_design_is_listed_with_no_standing(round_dir, capsys):
    assert main(["list"]) == 0
    assert "design:" not in capsys.readouterr().out
    assert main(["list", "--json"]) == 0
    [listed] = json.loads(capsys.readouterr().out)["rounds"]
    assert listed["standing"] is None


# -- a model weaker than the pass's tier -------------------------------------------------

# The built-in flow holds a full pass over a design to `second` and a re-check to `third`.
TIERS = """\
    [models]
    first  = { claude = "model-one", codex = "model-a" }
    second = { claude = "model-two", codex = "model-b" }
    third  = { claude = "model-three", codex = "model-c" }
    fourth = { claude = "model-four", codex = "model-d" }
"""


def passed(round_dir, model, *, pass_="full", verdict="fold-first"):
    """Record a report of `model` over the first version, each under its own name."""
    name = f"report-{len(folded(round_dir).verdicts) + 1}.md"
    return record(report(round_dir, verdict, pass_=pass_, model=model, name=name,
                         prose=f"What the pass {name} found."))


def test_a_report_by_a_model_below_its_pass_s_tier_is_recorded_with_a_flag(
        round_dir, write_config):
    write_config(TIERS)
    fold(round_dir, question("Q1"))

    done = passed(round_dir, "model-three", verdict="publishable")

    assert done.event["flags"] == ["model-below-tier"]
    assert done.verdict.flags == ("model-below-tier",)
    assert str(done.standing) == "publishable@v1"
    assert standing(round_dir) == "publishable@v1"


@pytest.mark.parametrize("model", ["model-two", "model-one", "model-b", "model-unlisted"])
def test_a_report_by_a_model_at_its_pass_s_tier_or_in_no_tier_has_no_flag(
        round_dir, write_config, model):
    write_config(TIERS)
    fold(round_dir, question("Q1"))

    done = passed(round_dir, model)

    assert "flags" not in done.event and done.verdict.flags == ()


def test_a_model_is_placed_whichever_harness_lists_it(round_dir, write_config):
    write_config(TIERS)
    fold(round_dir, question("Q1"))

    assert passed(round_dir, "model-c").event["flags"] == ["model-below-tier"]


def test_a_recheck_is_held_to_the_step_s_tier_for_one(round_dir, write_config):
    write_config(TIERS)
    fold(round_dir, question("Q1"))
    passed(round_dir, "model-two")

    at_tier = passed(round_dir, "model-three", pass_="re-check")
    below = passed(round_dir, "model-four", pass_="re-check")

    assert "flags" not in at_tier.event
    assert below.event["flags"] == ["model-below-tier"]


@pytest.mark.parametrize("third", ['"model-three"', '{ claude = "model-three" }'])
def test_a_tier_written_as_one_model_flags_as_the_same_tier_per_harness_does(
        round_dir, write_config, capsys, third):
    write_config(f"""\
        [models]
        second = {{ claude = "model-two", codex = "model-b" }}
        third = {third}
    """)
    fold(round_dir, question("Q1"))

    done = passed(round_dir, "model-three")
    assert main(["next", ROUND]) == 0
    printed = capsys.readouterr().out

    assert done.event["flags"] == ["model-below-tier"]
    assert "tier third (model-three)" in printed


def test_no_table_of_tiers_flags_no_model(round_dir):
    fold(round_dir, question("Q1"))

    assert "flags" not in passed(round_dir, "model-three").event


def test_a_second_full_pass_by_a_weaker_model_carries_both_flags(round_dir, write_config):
    write_config(TIERS)
    fold(round_dir, question("Q1"))
    passed(round_dir, "model-two")

    again = passed(round_dir, "model-three")

    assert again.event["flags"] == ["extra-full-pass", "model-below-tier"]
    assert again.verdict.flags == ("extra-full-pass", "model-below-tier")


def test_the_flag_for_a_weaker_model_is_shown_and_in_the_note(
        round_dir, write_config, capsys):
    write_config(TIERS)
    fold(round_dir, question("Q1"))
    passed(round_dir, "model-three")

    assert main(["show", ROUND]) == 0
    shown = capsys.readouterr().out
    assert main(["show", ROUND, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    note = (round_dir / "round-note.md").read_text(encoding="utf-8")

    assert "model model-three   flags: model-below-tier\n" in shown
    assert data["verdicts"][0]["flags"] == ["model-below-tier"]
    assert "  - flags: model-below-tier\n" in note


# -- a report of a build -----------------------------------------------------------------

@pytest.fixture
def built(git_repo, tmp_path, capsys):
    """The project `proj-a` rooted at the test's git repo, its round in the `fix` flow,
    and B1 on the branch `work` commissioned to `coder` with one commit made on it.
    Returns `(round folder, the repo, the worktree's repo)`."""
    from moxi import cli
    from moxi_rounds import commissioning

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    round_dir = tmp_path / "notes" / "rounds" / "a-round"
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    tree = type(git_repo)(made.worktree)
    tree.commit("work.txt", "the work")
    capsys.readouterr()
    return round_dir, git_repo, tree


def of_build(round_dir, head, verdict="fold-first", *, findings=(), by="critic",
             name="build-report.md", pass_="full", model="a-model", more=(),
             prose="What the pass found in the build."):
    """Write a report of B1 read at `head` in the round's folder and return its path.
    Each open finding that says nowhere it goes goes to a fixer."""
    keys = ['kind = "build"', 'switches = "none"', f'verdict = "{verdict}"', f'pass = "{pass_}"',
            f'by = "{by}"', f'model = "{model}"', 'stage = "B1"', f'head = "{head}"']
    findings = [one + '\ngoes = "fix"' if 'state = "open"' in one and "goes" not in one
                else one for one in findings]
    text = (f"# A report\n\n{prose}\n\n```toml rounds\n" + "\n".join(keys)
            + "".join(f"\n\n{one}" for one in (*findings, *more)) + "\n```\n")
    path = round_dir / name
    path.write_text(text, encoding="utf-8")
    return path


def refusal(path) -> str:
    with pytest.raises(Refused) as refused:
        record(path)
    return str(refused.value)


def test_a_build_report_is_recorded_against_the_head_it_read(built):
    round_dir, repo, tree = built
    path = of_build(round_dir, tree.rev(), findings=[finding("L1", "major")])

    done = record(path)

    [event] = [one for one in events(round_dir) if one["type"] == "verdict.recorded"]
    assert {key: event[key] for key in ("kind", "verdict", "pass", "stage", "head",
                                        "merge_base", "by", "report")} == {
        "kind": "build", "verdict": "fold-first", "pass": "full", "stage": "B1",
        "head": tree.rev(), "merge_base": repo.rev("main"), "by": "critic",
        "report": "build-report.md"}
    assert event["findings"] == [{"id": "L1", "severity": "major", "state": "open",
                                  "text": "a line is unclear", "goes": "fix"}]
    assert [one.key for one in done.findings] == ["B1.L1"]
    assert "gate 2, findings: finding B1.L1: major, open: a line is unclear" in done.waits


def test_a_publishable_build_report_with_open_notes_is_refused_at_each_note(built):
    round_dir, _repo, tree = built
    path = of_build(round_dir, tree.rev(), "publishable", findings=[
        finding("L1", "note"),
        finding("L2", "note", text="an explanation is missing"),
    ])

    with pytest.raises(BadBlock) as refused:
        record(path)

    assert [one.what for one in refused.value.problems] == [
        "the publishable build report leaves the note L1 open",
        "the publishable build report leaves the note L2 open",
    ]
    assert {one.fix for one in refused.value.problems} == {
        "have the checker mark it no-action and give the reason in the report, mark it "
        "fixed, or raise its severity"
    }


def test_a_head_under_the_tip_is_recorded_after_the_branch_moved(built):
    round_dir, _repo, tree = built
    read = tree.rev()
    tree.commit("fix.txt", "a fix made while the pass was written")

    done = record(of_build(round_dir, read))

    assert done.verdict.head == read


def test_a_head_that_is_not_a_commit_of_the_build_is_refused(built):
    round_dir, repo, _tree = built
    repo.switch("elsewhere", new_from="main")
    stray = repo.commit("stray.txt")
    repo.switch("main")
    before = raw(round_dir)

    said = refusal(of_build(round_dir, stray))

    assert f"the report read {stray[:12]}, which is neither the tip of work" in said
    assert "which proj-a does not hold" in refusal(of_build(round_dir, "f" * 40,
                                                            name="other.md"))
    assert raw(round_dir) == before


def test_the_builder_s_own_report_is_refused(built):
    round_dir, _repo, tree = built

    said = refusal(of_build(round_dir, tree.rev(), by="coder"))

    assert "the report is by coder, who built B1" in said


def test_a_later_build_worker_mark_controls_who_may_verify_the_build(built):
    round_dir, _repo, tree = built
    step_workers.mark(ROUND, "build", stage="B1", worker="next-builder", by="planner")

    said = refusal(of_build(round_dir, tree.rev(), by="next-builder"))
    recorded = record(of_build(round_dir, tree.rev(), by="coder",
                               name="former-builder-report.md"))

    assert "the report is by next-builder, who built B1" in said
    assert recorded.verdict.by == "coder"


def test_a_report_of_a_stage_with_no_open_build_is_refused(built):
    round_dir, _repo, tree = built
    path = of_build(round_dir, tree.rev())
    text = path.read_text(encoding="utf-8").replace('stage = "B1"', 'stage = "B2"')
    path.write_text(text, encoding="utf-8")

    assert "B2 of proj-a/a-round was never commissioned" in refusal(path)


def test_a_build_report_lists_every_open_finding_and_sets_its_state(built):
    round_dir, _repo, tree = built
    record(of_build(round_dir, tree.rev(), findings=[finding("L1", "major"),
                                                  finding("L2", "minor")]))
    tree.commit("fix.txt", "the fix")

    left_out = of_build(round_dir, tree.rev(), "publishable", pass_="re-check",
                        findings=[finding("L1", "major", "fixed")], name="second.md")
    assert "the finding B1.L2 is open on B1's record and the report does not list it" in (
        refusal(left_out))

    done = record(of_build(round_dir, tree.rev(), "publishable", pass_="re-check",
                           findings=[finding("L1", "major", "fixed"),
                                     finding("L2", "minor", "no-action")],
                           name="third.md"))

    assert [(one.key, one.state, one.step) for one in done.findings] == [
        ("B1.L1", "fixed", "verify-build"), ("B1.L2", "no-action", "verify-build")]
    assert not [line for line in done.waits if line.startswith("gate 2,")]


def test_a_finding_closed_by_a_report_may_be_left_out_of_the_next(built):
    round_dir, _repo, tree = built
    record(of_build(round_dir, tree.rev(), findings=[finding("L1", "minor", "fixed")]))

    done = record(of_build(round_dir, tree.rev(), "publishable", pass_="re-check",
                           name="second.md"))

    assert [(one.key, one.state) for one in done.findings] == [("B1.L1", "fixed")]


def test_an_id_a_dropped_build_s_report_used_is_refused_for_a_new_finding(built):
    from moxi_rounds import commissioning

    round_dir, repo, tree = built
    record(of_build(round_dir, tree.rev(), findings=[finding("L1", "major")]))
    log.append(log.round_log(round_dir), "build.dropped", {"stage": "B1"}, by="planner")
    repo.git("worktree", "remove", "--force", str(tree.root))
    repo.git("branch", "-D", "work")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    again = type(repo)(made.worktree)
    again.commit("work.txt", "the work again")

    said = refusal(of_build(round_dir, again.rev(), findings=[finding("L1", "minor")],
                            name="second.md"))
    done = record(of_build(round_dir, again.rev(), findings=[finding("L2", "minor")],
                           name="third.md"))

    assert "the finding L1 is new to B1's build, and an earlier report of B1 used" in said
    # The dropped build's open finding is not the new build's to list.
    assert [one.key for one in done.findings] == ["B1.L2"]


def test_a_build_report_with_the_same_bytes_is_refused(built):
    round_dir, _repo, tree = built
    path = of_build(round_dir, tree.rev())
    record(path)

    assert "a report with these bytes was recorded already" in refusal(path)


def test_a_verdict_on_a_build_merged_by_hand_reads_the_target_before_the_merge(built):
    round_dir, repo, tree = built
    before = repo.rev("main")
    repo.merge("work")

    done = record(of_build(round_dir, tree.rev()))

    # Against the target's head the tip would read as on the target; against the
    # target as it was before the merge it is the build's work.
    assert done.verdict.merge_base == before


def test_a_build_report_below_its_step_s_tier_is_flagged(built, write_config):
    write_config(TIERS)
    round_dir, _repo, tree = built

    done = record(of_build(round_dir, tree.rev(), model="model-four"))

    assert done.verdict.flags == ("model-below-tier",)


def test_the_verb_prints_the_verdict_and_what_finish_waits_for(built, capsys):
    round_dir, _repo, tree = built
    path = of_build(round_dir, tree.rev(), findings=[finding("L1", "major")])

    assert main(["verdict", ROUND, str(path), "--as", "critic"]) == 0

    out = capsys.readouterr().out
    assert f"recorded for {ROUND}: fold-first for B1 at {tree.rev()[:12]}" in out
    assert "finding B1.L1: major, open: a line is unclear" in out
    assert "finish of B1 waits for:\n" in out
    assert "  gate 2, findings: finding B1.L1: major, open: a line is unclear\n" in out


def test_show_and_the_round_note_give_a_build_s_verdict_and_findings(built, capsys):
    from moxi_rounds import showing

    round_dir, _repo, tree = built
    record(of_build(round_dir, tree.rev(), findings=[finding("L1", "major")]))

    shown = showing.show(ROUND)
    [row] = showing.data(shown)["builds"]
    text = showing.as_text(shown)
    note = (round_dir / "round-note.md").read_text(encoding="utf-8")

    assert row["verdict"]["head"] == tree.rev()
    assert row["findings"] == [{"id": "B1.L1", "severity": "major", "state": "open",
                                "text": "a line is unclear", "step": "verify-build",
                                "raised": row["verdict"]["n"],
                                "set_by": row["verdict"]["n"], "goes": "fix"}]
    line = f"verdict fold-first at {tree.rev()[:7]}, full pass by critic, model a-model"
    assert line in text and line in note
    assert "finding B1.L1: major, open: a line is unclear" in text
    assert "finding B1.L1: major, open: a line is unclear" in note


# -- a render report ---------------------------------------------------------------------

def shown_on(page: str, id_: str, severity="major", state_="open", *, before=False,
             text="the run button is cut at 390 px") -> str:
    """A render finding of `page`."""
    return (finding(id_, severity, state_, text) + f'\npage = "{page}"'
            + ("\nbefore = true" if before else ""))


def of_render(round_dir, head, verdict="fold-first", *, findings=(), waits=(),
              by="judge", name="render-B1.md", pass_="full"):
    """Write the judge's render report of B1 read at `head` and return its path."""
    more = [f'[[wait]]\nid = "{id_}"\ntext = "{text}"' for id_, text in waits]
    path = of_build(round_dir, head, verdict, findings=findings, by=by, name=name,
                    pass_=pass_, more=more)
    text = path.read_text(encoding="utf-8").replace(
        'kind = "build"\nswitches = "none"', 'kind = "step"\nstep = "render"')
    path.write_text(text, encoding="utf-8")
    return path


def shot_at_base(round_dir, tip, *, exit_code=0, pages=1, missing=()):
    log.append(log.round_log(round_dir), "render.ran",
               {"stage": "B1", "shot_at": "base", "argv": ["render"], "tip": tip,
                "exit_code": exit_code, "folder": "shots", "pages": pages,
                "missing": list(missing), "problems": []}, by="coder")


def test_a_render_report_is_recorded_with_each_finding_s_page(built, tmp_path):
    round_dir, _repo, tree = built
    shot_both(round_dir, tree.rev(), tmp_path)

    done = record(of_render(round_dir, tree.rev(), findings=[
        shown_on("rounds:board", "L1"),
        shown_in("rounds", "L2", picture="rounds-390-light.png",
                 base="base/rounds-390-light.png", state_="open")]))

    [event] = [one for one in events(round_dir) if one["type"] == "verdict.recorded"]
    assert (event["kind"], event["step"], event["by"]) == ("step", "render", "judge")
    assert [{key: one.get(key) for key in ("id", "page", "before", "picture")}
            for one in event["findings"]] == [
        {"id": "L1", "page": "rounds:board", "before": None, "picture": None},
        {"id": "L2", "page": "rounds", "before": True,
         "picture": "rounds-390-light.png"}]
    assert [(one.key, one.step) for one in done.findings] == [
        ("B1.L1", "render"), ("B1.L2", "render")]


def shot_marked(round_dir, tip, mark):
    """A set at the tip `tip` whose run recorded the mark `mark`."""
    log.append(log.round_log(round_dir), "render.ran",
               {"stage": "B1", "shot_at": "tip", "argv": ["render"], "tip": tip,
                "exit_code": 0, "folder": "shots", "pages": 1, "missing": [],
                "problems": [], "mark": mark}, by="coder")


def naming_set(path, mark):
    """The render report `path`, naming the set of `mark` as the one its judge read."""
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('step = "render"', f'step = "render"\nset = "{mark}"'),
                    encoding="utf-8")
    return path


def test_a_render_report_keeps_the_mark_of_the_set_it_names(built):
    round_dir, _repo, tree = built
    shot_marked(round_dir, tree.rev(), "a" * 16)

    done = record(naming_set(of_render(round_dir, tree.rev(), "publishable"), "a" * 16))

    [event] = [one for one in events(round_dir) if one["type"] == "verdict.recorded"]
    assert event["set"] == done.verdict.set_mark == "a" * 16
    assert done.set_said == f"it counts for the set {'a' * 16}"


def test_a_render_verdict_on_an_older_set_says_a_newer_one_waits(built):
    round_dir, _repo, tree = built
    shot_marked(round_dir, tree.rev(), "a" * 16)
    shot_marked(round_dir, tree.rev(), "b" * 16)

    done = record(naming_set(of_render(round_dir, tree.rev(), "publishable"), "a" * 16))

    assert done.verdict.set_mark == "a" * 16
    assert done.set_said == (
        f"it counts for the set {'a' * 16} alone: a newer set, {'b' * 16}, at "
        f"{tree.rev()[:12]}, waits for a judge, so the step is not closed by it")


def test_a_render_report_that_names_no_set_counts_as_before_and_says_so(built):
    round_dir, _repo, tree = built
    shot_marked(round_dir, tree.rev(), "a" * 16)

    done = record(of_render(round_dir, tree.rev(), "publishable"))

    [event] = [one for one in events(round_dir) if one["type"] == "verdict.recorded"]
    assert "set" not in event and done.verdict.set_mark is None
    assert done.set_said.startswith("the report names no set")


def test_a_set_mark_that_matches_no_recorded_set_is_refused(built):
    round_dir, _repo, tree = built
    shot_marked(round_dir, tree.rev(), "a" * 16)
    before = raw(round_dir)

    said = refusal(naming_set(of_render(round_dir, tree.rev(), "publishable"), "c" * 16))

    assert (f"the report names the set {'c' * 16}, and no set of B1 on record has that "
            "mark") in said
    assert raw(round_dir) == before


def test_the_builder_s_own_render_report_is_refused(built):
    round_dir, _repo, tree = built

    said = refusal(of_render(round_dir, tree.rev(), "publishable", by="coder"))

    assert "the report is by coder, who built B1" in said


def test_a_report_of_the_build_lists_a_render_finding_as_the_render_report_left_it(
        built):
    round_dir, _repo, tree = built
    record(of_render(round_dir, tree.rev(), findings=[shown_on("rounds", "L1")]))
    before = raw(round_dir)

    said = refusal(of_build(round_dir, tree.rev(),
                            findings=[finding("L1", "major", "fixed")]))

    assert ("the finding B1.L1 was raised by a report of render and is open on record, "
            "and the report of the build lists it fixed") in said
    assert raw(round_dir) == before
    done = record(of_build(round_dir, tree.rev(), findings=[finding("L1", "major")],
                           name="second.md"))
    assert [(one.key, one.state, one.step) for one in done.findings] == [
        ("B1.L1", "open", "render")]


def old_form_before(round_dir, head):
    """A render report of the older form at `head`, recorded before a finding named its
    picture: it raised L1 on `rounds`, open and marked before."""
    log.append(log.round_log(round_dir), "verdict.recorded",
               {"kind": "step", "step": "render", "verdict": "fold-first",
                "pass": "full", "stage": "B1", "head": head, "by": "judge",
                "findings": [{"id": "L1", "severity": "major", "state": "open",
                              "text": "the run button is cut at 390 px",
                              "page": "rounds", "before": True}]}, by="judge")


def test_a_base_set_counts_only_when_it_shot_the_finding_s_page(built):
    round_dir, _repo, tree = built
    old_form_before(round_dir, tree.rev())
    wait = ("W1", "rounds: the run button is cut at 390 px, as at the base (B1.L1)")
    settled = [shown_on("rounds", "L1", state_="no-action")]
    unshot = "no set of its page shot at the build's base is recorded since it was raised"

    shot_at_base(round_dir, tree.rev(),
                 missing=[{"page": "rounds", "why": "no such module"}])
    assert unshot in refusal(of_render(
        round_dir, tree.rev(), "publishable", pass_="re-check", findings=settled,
        waits=[wait], name="missing.md"))

    shot_at_base(round_dir, tree.rev(), pages=0)
    assert unshot in refusal(of_render(
        round_dir, tree.rev(), "publishable", pass_="re-check", findings=settled,
        waits=[wait], name="no-pages.md"))

    shot_at_base(round_dir, tree.rev(),
                 missing=[{"page": "rounds:board", "why": "no such route"}])
    done = record(of_render(round_dir, tree.rev(), "publishable", pass_="re-check",
                            findings=settled, waits=[wait], name="re-check.md"))

    assert [(one.key, one.state) for one in done.findings] == [("B1.L1", "no-action")]


def test_a_finding_not_marked_before_is_set_no_action_as_in_any_report(built):
    round_dir, _repo, tree = built
    record(of_render(round_dir, tree.rev(), findings=[shown_on("rounds", "L1")]))

    done = record(of_render(round_dir, tree.rev(), "publishable", pass_="re-check",
                            findings=[shown_on("rounds", "L1", state_="no-action")],
                            name="re-check.md"))

    assert [(one.key, one.state) for one in done.findings] == [("B1.L1", "no-action")]


def shown_in(page: str, id_: str, *, picture: str, base: str | None = None,
             state_: str = "no-action", before: bool = True) -> str:
    """A render finding of `page` seen in `picture`, marked before with `base`."""
    return (shown_on(page, id_, state_=state_, before=before) + f'\npicture = "{picture}"'
            + ("" if base is None else f'\nbase = "{base}"'))


def shot_both(round_dir, tip, tmp_path, *, pictures=None):
    """A set at `tip` with both halves and a compare: `rounds` at 390 light reads
    differs, at 390 dark new."""
    shots_dir = tmp_path / "set"
    shots_dir.mkdir(exist_ok=True)
    pictures = pictures if pictures is not None else [
        {"page": "rounds", "data": "fixture", "width": 390, "band": "shown",
         "theme": "light", "compare": "differs", "files": ["rounds-390-light.png"],
         "base_files": ["base/rounds-390-light.png"]},
        {"page": "rounds", "data": "fixture", "width": 1280, "band": "shown",
         "theme": "light", "compare": "differs", "files": ["rounds-1280-light.png"],
         "base_files": ["base/rounds-1280-light.png"]},
        {"page": "rounds", "data": "fixture", "width": 390, "band": "shown",
         "theme": "dark", "compare": "new", "files": ["rounds-390-dark.png"]}]
    (shots_dir / "compare.json").write_text(json.dumps(
        {"version": 1, "tip": tip, "merge_base": "m" * 40, "pictures": pictures}))
    log.append(log.round_log(round_dir), "render.ran",
               {"stage": "B1", "shot_at": "tip", "argv": ["render"], "tip": tip,
                "exit_code": 0, "folder": str(shots_dir), "pages": 1, "missing": [],
                "problems": [], "merge_base": "m" * 40,
                "base_half": {"head": "m" * 40, "argv": ["render"], "exit_code": 0,
                              "folder": str(shots_dir / "base"), "pages": 1,
                              "missing": [], "problems": [], "output": "render-2.log"},
                "compare": {"same": 0, "differs": 2, "new": 1, "gone": 0}}, by="coder")


def test_an_old_fault_passes_in_the_first_report_with_its_base_picture_named(
        built, tmp_path):
    round_dir, _repo, tree = built
    shot_both(round_dir, tree.rev(), tmp_path)
    wait = ("W1", "rounds: the run button is cut at 390 px, as at the base (B1.L1)")

    done = record(of_render(round_dir, tree.rev(), "publishable", findings=[
        shown_in("rounds", "L1", picture="rounds-390-light.png",
                 base="base/rounds-390-light.png")], waits=[wait]))

    assert [(one.key, one.state) for one in done.findings] == [("B1.L1", "no-action")]
    assert [(one.key, one.text) for one in done.opened] == [("B1.W1", wait[1])]
    [event] = [one for one in events(round_dir) if one["type"] == "verdict.recorded"]
    assert {key: event["findings"][0].get(key) for key in ("picture", "base", "before")} == {
        "picture": "rounds-390-light.png", "base": "base/rounds-390-light.png",
        "before": True}


@pytest.mark.parametrize(("picture", "base", "said"), [
    (None, "base/rounds-390-light.png", "it names no picture"),
    ("rounds-1920-light.png", "base/rounds-390-light.png",
     "its picture rounds-1920-light.png is not in the set at"),
    ("rounds-390-light.png", "base/rounds-1280-light.png",
     "its base 'base/rounds-1280-light.png' is not the base picture of "
     "rounds-390-light.png (page rounds, data fixture, width 390, band shown, theme "
     "light), which is base/rounds-390-light.png"),
    ("rounds-390-light.png", None, "its base None is not the base picture"),
    ("rounds-390-dark.png", "base/rounds-390-light.png",
     "its picture rounds-390-dark.png (page rounds, data fixture, width 390, band "
     "shown, theme dark) reads new: the base has no picture of its key"),
])
def test_before_is_refused_unless_base_is_the_base_picture_of_its_own_key(
        built, tmp_path, picture, base, said):
    round_dir, _repo, tree = built
    shot_both(round_dir, tree.rev(), tmp_path)
    finding_ = shown_on("rounds", "L1", state_="no-action", before=True)
    if picture is not None:
        finding_ += f'\npicture = "{picture}"'
    if base is not None:
        finding_ += f'\nbase = "{base}"'
    before = raw(round_dir)

    refused = refusal(of_render(round_dir, tree.rev(), "publishable", findings=[finding_],
                                waits=[("W1", "rounds: as at the base (L1)")]))

    assert "the render finding B1.L1 is marked before = true, and " + said in refused
    assert raw(round_dir) == before


#: A set whose shown and hidden pictures at the tip share one file through `same_as`,
#: while the base has a picture of its own for each.
SHARED = [
    {"id": "rounds|fixture|390|shown|light", "page": "rounds", "data": "fixture",
     "width": 390, "band": "shown", "theme": "light", "compare": "same",
     "files": ["rounds-390.png"], "base_files": ["base/rounds-390-shown.png"]},
    {"id": "rounds|fixture|390|hidden|light", "page": "rounds", "data": "fixture",
     "width": 390, "band": "hidden", "theme": "light", "compare": "differs",
     "files": ["rounds-390.png"], "base_files": ["base/rounds-390-hidden.png"]}]


@pytest.mark.parametrize(("picture", "base", "said"), [
    ("rounds-390.png", "base/rounds-390-shown.png",
     "its picture rounds-390.png is a tile of 2 pictures of the set at"),
    ("rounds|fixture|390|hidden|light", "base/rounds-390-shown.png",
     "its base 'base/rounds-390-shown.png' is not the base picture of "
     "rounds|fixture|390|hidden|light"),
])
def test_a_shared_file_names_no_key_and_the_base_is_tied_to_the_pictures_id(
        built, tmp_path, picture, base, said):
    round_dir, _repo, tree = built
    shot_both(round_dir, tree.rev(), tmp_path, pictures=SHARED)

    refused = refusal(of_render(round_dir, tree.rev(), "publishable", findings=[
        shown_in("rounds", "L1", picture=picture, base=base)],
        waits=[("W1", "rounds: as at the base (L1)")]))

    assert said in refused


def test_an_old_fault_on_a_shared_file_passes_when_named_by_its_id(built, tmp_path):
    round_dir, _repo, tree = built
    shot_both(round_dir, tree.rev(), tmp_path, pictures=SHARED)

    done = record(of_render(round_dir, tree.rev(), "publishable", findings=[
        shown_in("rounds", "L1", picture="rounds|fixture|390|shown|light",
                 base="base/rounds-390-shown.png")],
        waits=[("W1", "rounds: as at the base (L1)")]))

    assert [(one.key, one.state) for one in done.findings] == [("B1.L1", "no-action")]


def test_a_page_with_no_base_picture_has_its_faults_as_the_builds_own(built, tmp_path):
    round_dir, _repo, tree = built
    log.append(log.round_log(round_dir), "render.ran",
               {"stage": "B1", "shot_at": "tip", "argv": ["render"], "tip": tree.rev(),
                "exit_code": 0, "folder": str(tmp_path), "pages": 1, "missing": [],
                "problems": []}, by="coder")

    said = refusal(of_render(round_dir, tree.rev(), "publishable", findings=[
        shown_in("rounds", "L1", picture="rounds-390-light.png",
                 base="base/rounds-390-light.png")],
        waits=[("W1", "rounds: as at the base (L1)")]))

    assert "has no compare.json, so its pages have no base picture" in said


def test_an_old_form_finding_marked_before_is_settled_by_a_base_run_on_record(built):
    round_dir, _repo, tree = built
    old_form_before(round_dir, tree.rev())
    dropped = [shown_on("rounds", "L1", state_="no-action")]
    wait = ("W1", "rounds: the run button is cut at 390 px, as at the base (B1.L1)")

    said = refusal(of_render(round_dir, tree.rev(), "publishable", pass_="re-check",
                             findings=dropped, waits=[wait], name="early.md"))
    assert ("was raised marked before = true and set \"no-action\", and no set of its "
            "page shot at the build's base is recorded since it was raised") in said
    assert f"moxi rounds render {ROUND} B1" in said and "--at base" not in said

    shot_at_base(round_dir, tree.rev())
    done = record(of_render(round_dir, tree.rev(), "publishable", pass_="re-check",
                            findings=dropped, waits=[wait], name="re-check.md"))

    assert [(one.key, one.state) for one in done.findings] == [("B1.L1", "no-action")]

#: The page the record as it stands raised its older fault on, by an invented name.
PRICES = "ledger:prices"


def raised_as_it_stood(round_dir, head):
    """The report that raised L1 on `PRICES`, open and marked before, of the older form
    that names no picture, as a judge's report recorded it."""
    log.append(log.round_log(round_dir), "verdict.recorded",
               {"kind": "step", "step": "render", "verdict": "fold-first",
                "pass": "full", "stage": "B1", "head": head, "by": "judge",
                "findings": [{"id": "L1", "severity": "blocker", "state": "open",
                              "text": "the selected Prices tab's dot is cut at 390 px",
                              "goes": "fix", "page": PRICES, "before": True}]},
               by="judge")


def both_halves(round_dir, tip, *, half=None):
    """A run of both halves at `tip`, as the verb records it: the set at the tip with
    `compare` counts, its base half `half` (by default one that took a set of `PRICES`
    and another page)."""
    half = half if half is not None else {
        "head": "m" * 40, "argv": ["render"], "exit_code": 0, "folder": "shots/base",
        "pages": 2, "missing": [], "problems": [], "output": "render-3.log"}
    log.append(log.round_log(round_dir), "render.ran",
               {"stage": "B1", "shot_at": "tip", "argv": ["render"], "tip": tip,
                "exit_code": 0, "folder": "shots", "pages": 2, "missing": [],
                "problems": [], "merge_base": "m" * 40, "base_half": half,
                "compare": {"same": 40, "differs": 2, "new": 0, "gone": 0,
                            "unseen": 0}}, by="coder")


def as_it_stood(round_dir, tree):
    """The record of a build whose older fault was raised before any base half was
    shot, then fixed at a later tip whose run shot both halves: a set at the first tip
    with no base half, the report that raised L1 there, the fix's commit, a report that
    left L1 open, the run of both halves at the new tip, and a report after it."""
    first = tree.rev()
    log.append(log.round_log(round_dir), "render.ran",
               {"stage": "B1", "shot_at": "tip", "argv": ["render"], "tip": first,
                "exit_code": 0, "folder": "shots-first", "pages": 2, "missing": [],
                "problems": []}, by="coder")
    raised_as_it_stood(round_dir, first)
    tree.commit("work.txt", "the work, mended")
    again = {"kind": "step", "step": "render", "verdict": "fold-first",
             "pass": "re-check", "stage": "B1", "head": tree.rev(), "by": "judge",
             "findings": [{"id": "L1", "severity": "blocker", "state": "open",
                           "text": "the selected Prices tab's dot is cut at 390 px",
                           "goes": "fix", "page": PRICES, "before": True}]}
    log.append(log.round_log(round_dir), "verdict.recorded", again, by="judge")
    both_halves(round_dir, tree.rev())
    log.append(log.round_log(round_dir), "verdict.recorded", again, by="judge")


#: L1 set no-action with no before mark, as the re-check that met the refusal listed it.
UNMARKED = [shown_on(PRICES, "L1", "blocker", "no-action",
                     text="the selected Prices tab's dot is cut at 390 px, and comes and "
                          "goes between loads")
            + '\npicture = "ledger:prices|fixture|390|shown|light"'
            + '\nbase = "base/ledger_prices-390-shown-t1.png"']
PRICES_WAIT = ("W1", "L1: the cut of the Prices tab's dot comes and goes from one load "
                     "to the next")
UNSHOT = "no set of its page shot at the build's base is recorded since it was raised"


def test_the_base_half_of_a_run_since_the_finding_was_raised_settles_it(built):
    round_dir, _repo, tree = built
    as_it_stood(round_dir, tree)

    unwaited = refusal(of_render(round_dir, tree.rev(), "publishable", pass_="re-check",
                                 findings=UNMARKED, name="no-wait.md"))
    assert UNSHOT not in unwaited
    assert "no [[wait]] of the report names L1" in unwaited

    done = record(of_render(round_dir, tree.rev(), "publishable", pass_="re-check",
                            findings=UNMARKED, waits=[PRICES_WAIT]))

    assert [(one.key, one.state) for one in done.findings] == [("B1.L1", "no-action")]
    assert [(one.key, one.text) for one in done.opened] == [("B1.W1", PRICES_WAIT[1])]


def test_a_base_half_recorded_before_the_finding_was_raised_shows_nothing(built):
    round_dir, _repo, tree = built
    both_halves(round_dir, tree.rev())
    raised_as_it_stood(round_dir, tree.rev())
    before = raw(round_dir)

    said = refusal(of_render(round_dir, tree.rev(), "publishable", pass_="re-check",
                             findings=UNMARKED, waits=[PRICES_WAIT]))

    assert UNSHOT in said
    assert raw(round_dir) == before


@pytest.mark.parametrize("took", [
    {"exit_code": 1},
    {"problems": ["index.json: no such file"]},
    {"pages": None},
    {"pages": 0},
    {"missing": [{"page": PRICES, "why": "no render test at the base"}]},
], ids=["exit", "problem", "no-index", "no-pages", "page-missing"])
def test_a_base_half_that_took_no_set_of_the_page_shows_nothing(built, took):
    round_dir, _repo, tree = built
    raised_as_it_stood(round_dir, tree.rev())
    both_halves(round_dir, tree.rev(), half={
        "head": "m" * 40, "argv": ["render"], "exit_code": 0, "folder": "shots/base",
        "pages": 2, "missing": [], "problems": [], "output": "render-3.log", **took})

    said = refusal(of_render(round_dir, tree.rev(), "publishable", pass_="re-check",
                             findings=UNMARKED, waits=[PRICES_WAIT]))

    assert UNSHOT in said


def test_a_pictured_finding_raised_before_is_let_through_by_the_way_it_is_told(
        built, tmp_path):
    round_dir, _repo, tree = built
    shot_both(round_dir, tree.rev(), tmp_path)
    record(of_render(round_dir, tree.rev(), findings=[
        shown_in("rounds", "L1", picture="rounds-390-light.png",
                 base="base/rounds-390-light.png", state_="open") + '\ngoes = "fix"']))
    wait = ("W1", "rounds: the run button is cut at 390 px, as at the base (B1.L1)")

    said = refusal(of_render(round_dir, tree.rev(), "publishable", pass_="re-check",
                             findings=[shown_on("rounds", "L1", state_="no-action")],
                             waits=[wait], name="unmarked.md"))
    assert UNSHOT in said
    assert ("list it again with before = true, its picture and the base file "
            "compare.json of the set at the report's head gives for it") in said
    assert "moxi rounds render" not in said

    done = record(of_render(round_dir, tree.rev(), "publishable", pass_="re-check",
                            findings=[shown_in("rounds", "L1",
                                               picture="rounds-390-light.png",
                                               base="base/rounds-390-light.png")],
                            waits=[wait], name="marked.md"))

    assert [(one.key, one.state) for one in done.findings] == [("B1.L1", "no-action")]


# -- the trace check ---------------------------------------------------------------------

@pytest.fixture
def traced(opened, write_config):
    """A round whose project asks for the trace check, with a ruling of the round, C1,
    that the design owes a row; the version frozen has none, so it fails the check."""
    write_config("""\
        [projects.proj-a]
        trace = true
        """)
    round_dir = opened()
    ruling.rule(ROUND, record="comms:1234567", by="planner",
                text="Agent-read times follow the settings.", said="the operator's words")
    fold(round_dir)
    return round_dir


def test_a_publishable_report_on_a_version_that_fails_its_trace_check_is_refused(
        traced):
    # Core's verdict refused a PUBLISHABLE design report while trace-check refused.
    before = raw(traced)

    with pytest.raises(Refused) as refused:
        record(report(traced))

    [unmet] = refused.value.unmet
    assert unmet.reason.startswith("trace: v1 fails: no row for C1: a publishable report")
    assert unmet.fix == f"give design.md the rows, then moxi rounds fold {ROUND}"
    assert raw(traced) == before


def test_a_fold_first_report_on_a_version_that_fails_its_trace_check_is_recorded(
        traced):
    # Core recorded a FOLD FIRST design report while trace-check refused.
    done = record(report(traced, "fold-first"))
    assert done.verdict.verdict == "fold-first"
    assert str(done.standing) == "fold-first@v1"


@pytest.mark.parametrize("word", ["publishable", "fold-first"])
def test_every_report_on_a_version_the_trace_check_did_not_run_on_is_refused(
        traced, word):
    # Core refused every design report when trace-check's run failed.
    path = log.round_log(traced)
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    frozen = json.loads(lines[-1])
    assert frozen["type"] == "design.frozen"
    del frozen["trace"]
    lines[-1] = json.dumps(frozen) + "\n"
    path.write_text("".join(lines), encoding="utf-8")

    with pytest.raises(Refused) as refused:
        record(report(traced, word))

    [unmet] = refused.value.unmet
    assert unmet.reason.startswith(
        "trace: v1 holds no result: the check did not run on it; no report of v1 is "
        "recorded")
    assert unmet.fix.endswith(f"moxi rounds fold {ROUND}")


# -- the launch a verdict was recorded in ------------------------------------------------

@pytest.mark.parametrize("kind", ["design", "retro"])
def test_a_verdict_recorded_inside_a_launch_carries_its_request_id(
        round_dir, monkeypatch, kind):
    fold(round_dir, question("Q1"), stage("B1"))
    path = report(round_dir) if kind == "design" else other(round_dir, "retro")
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "req-verdict-1")

    record(path)

    event = events(round_dir)[-1]
    assert (event["type"], event["kind"], event["launch"]) == (
        "verdict.recorded", kind, "req-verdict-1")


def test_a_verdict_recorded_outside_a_launch_carries_no_launch(round_dir, monkeypatch):
    from moxi import modules

    fold(round_dir, question("Q1"), stage("B1"))
    monkeypatch.delenv("MOXI_LAUNCHER_REQUEST", raising=False)
    record(report(round_dir))
    assert "launch" not in events(round_dir)[-1]

    # With the stamp set but no launcher to name it, there is no launch either.
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "req-absent")
    monkeypatch.setattr(modules, "available", lambda name: False)
    record(other(round_dir, "retro"))
    assert "launch" not in events(round_dir)[-1]
