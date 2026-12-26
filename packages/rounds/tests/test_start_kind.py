"""The self-start's kind: the start kind a lead sets ahead (`mark ROUND B<n> --start-kind
KIND`), else the round's kind, else `start_kind`; a kind that can't be given is passed over
for the next, and the commission, its level line, the block and the line told to the
lead agree on the kind and where it came from. The self-start is never refused and never
waits for the sake of a kind."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_queue_join import FULL, SCOPED
from test_self_start import (  # noqa: F401 -- fixtures
    LEAD, ON, OPERATOR, PTR, ROUND, FakeComms, Killed, body_file, comms, events, finished,
    folded, kill_once, planned, places_expand, repo, start)

from moxi_rounds import (briefing, commissioning, levels, log, marking, notice_timer,
                         opening, parked, queue_file, ruling, settings, showing,
                         start_kinds, starting, step_workers)
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

#: The operator's words a ruling with a sentence needs.
SAID = 'Asked: "Should the export go in?" Said: "Yes, do it."'
OTHER = "proj-a/b-round"
#: The project lands through its queue, so a kind can need its target red.
QUEUE = (f"[projects.proj-a]\nland = \"queue\"\ncheck = {{ command = {json.dumps(FULL)}, "
         f"scoped = {json.dumps(SCOPED)} }}\n")
#: A levels table whose level that asks leaves `unanswered` to the test.
ASKING = """
[levels.critical]
order = 1
runs = "alone"
lands_while_paused = true
asks = true
unanswered = "{unanswered}"
[levels.priority]
order = 2
runs = "batched"
[levels.normal]
order = 3
runs = "batched"
plain = true
[levels.low]
order = 4
runs = "batched"
[levels.parked]
order = 5
runs = "never"
[kinds.hot]
level = "critical"
[kinds.hot-red]
level = "critical"
needs_target_red = true
[kinds.work]
level = "normal"
"""
#: Levels and kinds of other names than the shipped ones.
NAMED = """
[levels.blaze]
order = 1
runs = "alone"
asks = true
[levels.soon]
order = 2
runs = "batched"
[levels.usual]
order = 3
runs = "batched"
plain = true
[levels.shelf]
order = 4
runs = "never"
[kinds.chore]
level = "usual"
[kinds.quick]
level = "soon"
[kinds.someday]
level = "shelf"
"""


#: Who runs the mark a line hands the lead, when the lead is the build's builder.
AS_NAME = f"(as NAME: the operator or a lead other than {LEAD}, its builder)"


def change(stage: str = "B2", *, builder_is_lead: bool = True) -> str:
    if not builder_is_lead:
        return f"change it with moxi rounds mark {ROUND} {stage} --kind KIND --reason TEXT"
    return (f"change it {AS_NAME} with moxi rounds mark {ROUND} {stage} --kind KIND "
            "--reason TEXT --as NAME")


def give_one(stage: str = "B2") -> str:
    return (f"give it one {AS_NAME} with moxi rounds mark {ROUND} {stage} --kind KIND "
            "--reason TEXT --as NAME")


def give_round_kind(kind: str) -> None:
    ruling.rule(ROUND, text="Build the export.", said=SAID, record=PTR, by=LEAD,
                build_kind=kind)


def appended_line(own_dir: Path, made: dict) -> dict | None:
    """The `build.level` line the commission's append wrote right after it."""
    return next((one for one in log.read(log.round_log(own_dir))
                 if one["n"] == made["n"] + 1 and one["type"] == levels.LEVEL), None)


def agreed_start(own_dir: Path, comms, *, kind: str, level: str, rank: int,
                 came_from: str, words: str):
    """Start B2 and hold the event, its level line, the block, the block read again and
    the line told to one story; returns the start and the commission's event."""
    [done] = start(comms)
    [made] = events(own_dir, "build.commissioned")
    assert (made["kind"], made["level"], made["rank"], made["kind_from"]) == (
        kind, level, rank, came_from)
    line = appended_line(own_dir, made)
    assert (line["kind"], line["level"], line["rank"], line["build"]) == (
        kind, level, rank, made["build"])
    block = done.block.read_text(encoding="utf-8").splitlines()
    at = block.index(f"level: {level}, kind {kind}, rank {rank}")
    assert block[at + 1] == words
    assert briefing.block_lines(ROUND, "B2") == block
    [told] = comms.told.values()
    assert told.text == done.line
    assert told.text.endswith(f"; it goes in at {level}, {words}")
    return done, made


# -- the order ------------------------------------------------------------------------------

def test_a_start_kind_wins_over_the_rounds_kind_and_records_its_reason(
        planned, comms, write_config, capsys):
    own_dir = planned()
    give_round_kind("low")
    assert main(["mark", ROUND, "B2", "--start-kind", "work", "--reason", "plain work",
                 "--as", LEAD]) == 0
    assert capsys.readouterr().out.splitlines()[0] == (
        f"{ROUND} B2   self-start: builder the round lead, not queued, kind work (normal)")
    finished(own_dir)

    done, made = agreed_start(
        own_dir, comms, kind="work", level="normal", rank=0, came_from="stage",
        words=f"kind work: the start kind set ahead; {change()}")
    assert made["reason"] == "plain work" and "passed_over" not in made
    assert done.outcome == starting.READY


def test_the_rounds_kind_wins_over_the_setting(planned, comms):
    own_dir = planned()
    give_round_kind("low")
    finished(own_dir)

    agreed_start(own_dir, comms, kind="low", level="low", rank=0, came_from="round",
                 words=f"kind low: the round's kind; {change()}")


def test_a_projects_own_start_kind_wins_over_the_default(planned, comms, write_config):
    own_dir = planned()
    write_config(ON + 'start_kind = "work"\n[projects.proj-a]\nstart_kind = "low"\n')
    finished(own_dir)

    _done, made = agreed_start(own_dir, comms, kind="low", level="low", rank=0,
                               came_from="config",
                               words=f"kind low: the configured start kind; {change()}")
    assert "reason" not in made


def test_the_shipped_start_kind_is_work_at_its_own_rank(planned, comms, write_config):
    own_dir = planned()
    write_config(ON + '[kinds.work]\nlevel = "normal"\nrank = 7\n')
    finished(own_dir)

    agreed_start(own_dir, comms, kind="work", level="normal", rank=7, came_from="config",
                 words=f"kind work: the configured start kind; {change()}")


def test_a_kind_set_after_the_pass_read_is_the_one_the_commission_uses(
        planned, comms, monkeypatch):
    own_dir = planned()
    finished(own_dir)
    real = commissioning.commission

    def late(*args, **kwargs):
        # The pass read the round already; a lead sets the kind before the lock.
        starting.set_start(ROUND, "B2", kind="low", reason="it can wait", by=LEAD)
        return real(*args, **kwargs)

    monkeypatch.setattr(commissioning, "commission", late)
    [_done] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert (made["kind"], made["kind_from"], made["reason"]) == ("low", "stage",
                                                                "it can wait")


# -- passed over ----------------------------------------------------------------------------

def test_a_start_kind_whose_target_went_green_is_passed_over(planned, comms, write_config,
                                                              capsys):
    own_dir = planned()
    write_config(ON + QUEUE)
    queue_file.append("proj-a", {"event": queue_file.RED, "head": "a" * 40})
    assert main(["mark", ROUND, "B2", "--start-kind", "red-main", "--reason", "red main",
                 "--record", PTR, "--as", LEAD]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith("not queued, kind red-main (priority)")
    assert out[1].startswith("asked the operator as Q1; until the operator answers")
    queue_file.append("proj-a", {"event": queue_file.GREEN, "head": "b" * 40})
    finished(own_dir)

    [done] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    [over] = made["passed_over"]
    assert (over["kind"], over["from"]) == ("red-main", "stage")
    assert over["why"].startswith("kind red-main needs proj-a's target red")
    assert (made["kind"], made["kind_from"], made["level"]) == ("work", "config", "normal")
    words = (f"kind work: the configured start kind (passed over: kind red-main, the start "
             f"kind set ahead: {over['why']}); {change()}")
    assert words in done.block.read_text(encoding="utf-8").splitlines()
    assert done.line.endswith(f"; it goes in at normal, {words}")


def test_a_rounds_kind_whose_ruling_was_taken_back_is_passed_over(planned, comms):
    own_dir = planned()
    ruling.rule(ROUND, item="kind:ruled", record=PTR, by=OPERATOR)
    give_round_kind("ruled")
    [opened] = [one for one in folded(own_dir).rulings if one.rules == "kind:ruled"]
    ruling.rule(ROUND, item=f"revoke:{opened.id}", record=PTR, by=OPERATOR)
    finished(own_dir)

    [done] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    [over] = made["passed_over"]
    assert (over["kind"], over["from"]) == ("ruled", "round")
    assert over["why"].startswith("kind ruled needs the operator's ruling")
    assert (made["kind"], made["kind_from"]) == ("work", "config")
    assert "(passed over: kind ruled, the round's kind: kind ruled needs" in done.line


def test_a_rounds_kind_that_must_name_what_it_unblocks_is_passed_over(planned, comms):
    own_dir = planned()
    give_round_kind("unblocks")
    finished(own_dir)

    [done] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert made["passed_over"] == [{"kind": "unblocks", "from": "round",
                                    "why": "kind unblocks names what it unblocks"}]
    assert made["kind"] == "work"
    assert ("(passed over: kind unblocks, the round's kind: kind unblocks names what it "
            "unblocks)") in done.line


def test_a_kind_gone_from_config_is_passed_over_and_shown_by_name(
        planned, comms, write_config, capsys):
    own_dir = planned()
    write_config(ON + '[kinds.fast]\nlevel = "priority"\n[kinds.work]\nlevel = "normal"\n')
    starting.set_start(ROUND, "B2", kind="fast", reason="soon", by=LEAD)
    write_config(ON)
    assert main(["mark", ROUND, "B2", "--start-builder", "coder-9", "--as", LEAD]) == 0
    assert capsys.readouterr().out == (
        f"{ROUND} B2   self-start: builder coder-9, not queued, kind fast\n")
    finished(own_dir)

    [done] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert made["passed_over"] == [{"kind": "fast", "from": "stage",
                                    "why": start_kinds.NOT_CONFIGURED}]
    assert (made["kind"], made["builder"]) == ("work", "coder-9")
    assert ("kind work: the configured start kind (passed over: kind fast, the start kind "
            f"set ahead: it is not configured); {change(builder_is_lead=False)}") in done.line


def test_a_guard_that_cant_read_another_round_passes_the_kind_over(
        planned, comms, write_config, tmp_path):
    own_dir = planned()
    write_config(ON + '[kinds.helps]\nlevel = "priority"\nnames_unblocked = true\n'
                 '[kinds.work]\nlevel = "normal"\n')
    opening.open_round(OTHER, description="another round", by="planner", flow="fix")
    other_log = log.round_log(tmp_path / "notes" / "rounds" / "b-round")
    log.append(other_log, "stage.declared", {"id": "B1", "repo": "proj-a",
                                             "branch": "elsewhere", "after": []},
               by="planner")
    starting.set_start(ROUND, "B2", kind="helps", unblocks=f"{OTHER}:B1", reason="helps",
                       by=LEAD)
    with other_log.open("a", encoding="utf-8") as fh:
        fh.write("{not json\n")
    finished(own_dir)

    [done] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    [over] = made["passed_over"]
    assert (over["kind"], over["from"]) == ("helps", "stage")
    assert over["why"].startswith(f"{OTHER} can't be read")
    assert made["kind"] == "work" and "unblocks" not in made
    assert done.outcome == starting.READY


def test_with_none_left_the_build_has_no_kind_and_no_level_line(
        planned, comms, write_config):
    own_dir = planned()
    write_config(ON + '[kinds.chore]\nlevel = "normal"\n')
    assert settings.check(settings.load())["defaults.start_kind"] == "work"
    give_round_kind("chore")
    write_config(ON + '[kinds.other]\nlevel = "normal"\n')
    finished(own_dir)

    [done] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert "kind" not in made and "kind_from" not in made
    assert made["passed_over"] == [
        {"kind": "chore", "from": "round", "why": "it is not configured"},
        {"kind": "work", "from": "config", "why": "it is not configured"}]
    assert events(own_dir, levels.LEVEL) == []
    words = ("no kind (passed over: kind chore, the round's kind: it is not configured; "
             f"kind work, the configured start kind: it is not configured); {give_one()}")
    block = done.block.read_text(encoding="utf-8").splitlines()
    assert block[2] == words and not any(one.startswith("level:") for one in block)
    assert briefing.block_lines(ROUND, "B2") == block
    assert done.line.endswith(f"; it goes in at normal, the plain level, with {words}")


def test_a_kinds_table_without_work_loads_passes_the_check_and_gives_no_kind(
        planned, comms, write_config):
    own_dir = planned()
    path = write_config(ON + '[kinds.chore]\nlevel = "normal"\n')
    assert settings.check_text(path.read_text(encoding="utf-8")) is None
    assert main_config_check() == 0
    finished(own_dir)

    [done] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert "kind" not in made
    assert made["passed_over"] == [{"kind": "work", "from": "config",
                                    "why": "it is not configured"}]
    assert done.outcome == starting.READY


def test_with_no_kinds_table_nothing_is_chosen_and_nothing_said():
    chosen = start_kinds.choose(folded_empty(), "B1", name=ROUND, project="proj-a",
                                settings={"defaults.start_kind": "work"})
    assert chosen == start_kinds.Chosen()
    assert start_kinds.words(ROUND, "B1", kind=None, came_from=None) is None


def folded_empty():
    from moxi_rounds import state as states

    return states.State()


def main_config_check() -> int:
    from moxi import cli

    return cli.main(["config", "rounds", "check"])


# -- a level that asks ----------------------------------------------------------------------

@pytest.mark.parametrize("unanswered, level", [("below", "priority"), ("wait", "priority"),
                                               ("reason", "critical")])
def test_a_start_kind_whose_level_asks_is_commissioned_with_one_question(
        planned, comms, write_config, unanswered, level):
    own_dir = planned()
    write_config(ON + ASKING.format(unanswered=unanswered))
    done = starting.set_start(ROUND, "B2", kind="hot", reason="it is on fire",
                              record=PTR, by=LEAD)
    assert (done.question, done.asked, done.kind.kind) == ("Q1", True, "hot")
    again = starting.set_start(ROUND, "B2", kind="hot", reason="it is on fire",
                               record=PTR, by=LEAD)
    assert (again.question, again.asked) == ("Q1", False)
    finished(own_dir)

    [started] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    line = appended_line(own_dir, made)
    assert (made["kind"], made["level"], line["level"], line["asked"]) == (
        "hot", level, level, "Q1")
    assert len(events(own_dir, "question.asked")) == 1
    assert started.outcome == starting.READY
    assert started.line.endswith(
        f"; it goes in at {level} while Q1 is open, kind hot: the start kind set ahead; "
        f"{change()}")
    ruling.rule(ROUND, item="Q1", chose="a", record="comms:2", by=OPERATOR)
    assert levels.recorded(folded(own_dir), "B2")["level"] == "critical"


def test_under_target_red_a_red_target_gives_the_level_at_once(
        planned, comms, write_config):
    own_dir = planned()
    write_config(ON + ASKING.format(unanswered="target-red") + QUEUE)
    queue_file.append("proj-a", {"event": queue_file.RED, "head": "a" * 40})
    starting.set_start(ROUND, "B2", kind="hot-red", reason="red", record=PTR, by=LEAD)
    finished(own_dir)

    start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert (made["kind"], made["level"]) == ("hot-red", "critical")
    assert appended_line(own_dir, made)["asked"] == "Q1"
    assert len(events(own_dir, "question.asked")) == 1


@pytest.mark.parametrize("unanswered", ["below", "target-red", "wait"])
def test_under_a_value_with_no_ready_answer_the_build_goes_below_with_the_question(
        planned, comms, write_config, unanswered):
    own_dir = planned()
    write_config(ON + ASKING.format(unanswered=unanswered))
    give_round_kind("hot")
    finished(own_dir)

    start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert (made["kind"], made["kind_from"], made["level"]) == ("hot", "round", "priority")
    [question] = events(own_dir, "question.asked")
    assert appended_line(own_dir, made)["asked"] == question["id"]


def test_under_reason_the_rounds_kind_with_no_reason_goes_below(
        planned, comms, write_config):
    own_dir = planned()
    write_config(ON + ASKING.format(unanswered="reason"))
    give_round_kind("hot")
    finished(own_dir)

    start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert (made["kind"], made["level"], "reason" in made) == ("hot", "priority", False)
    assert len(events(own_dir, "question.asked")) == 1


def test_a_yes_given_before_asks_nothing_and_a_standing_no_gives_the_lower_level(
        planned, comms, write_config):
    own_dir = planned()
    write_config(ON + ASKING.format(unanswered="wait"))
    starting.set_start(ROUND, "B2", kind="hot", reason="fire", record=PTR, by=LEAD)
    ruling.rule(ROUND, item="Q1", chose="b", record="comms:2", by=OPERATOR)
    held = starting.set_start(ROUND, "B2", kind="hot", reason="fire", record=PTR, by=LEAD)
    assert (held.question, held.level) == (None, "priority")
    assert held.agreed is not None and "said no" in held.why
    finished(own_dir)
    start(comms)
    [made] = events(own_dir, "build.commissioned")
    assert (made["level"], len(events(own_dir, "question.asked"))) == ("priority", 1)


def test_a_yes_on_record_asks_nothing_at_the_mark_or_the_start(
        planned, comms, write_config, capsys):
    own_dir = planned()
    write_config(ON + ASKING.format(unanswered="wait"))
    starting.set_start(ROUND, "B2", kind="hot", reason="fire", record=PTR, by=LEAD)
    ruling.rule(ROUND, item="Q1", chose="a", record="comms:2", by=OPERATOR)
    assert main(["mark", ROUND, "B2", "--start-kind", "hot", "--reason", "fire", "--as",
                 LEAD]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith("kind hot (critical)") and out[1].startswith("agreed: ")
    finished(own_dir)

    start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert made["level"] == "critical"
    assert len(events(own_dir, "question.asked")) == 1


def test_under_wait_a_commission_by_hand_is_refused_and_the_self_start_goes_below(
        planned, comms, write_config):
    own_dir = planned()
    write_config(ON + ASKING.format(unanswered="wait"))
    finished(own_dir)
    with pytest.raises(Refused, match="waits for the operator's answer"):
        commissioning.commission(ROUND, "B2", builder="coder", by=LEAD, kind="hot",
                                 reason="fire")
    assert len(events(own_dir, "question.asked")) == 1
    assert events(own_dir, "build.commissioned") == []
    starting.set_start(ROUND, "B2", kind="hot", reason="fire", by=LEAD)

    start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert (made["kind"], made["level"]) == ("hot", "priority")
    assert appended_line(own_dir, made)["asked"] == "Q1"
    assert len(events(own_dir, "question.asked")) == 1


# -- the told line's command ----------------------------------------------------------------

def run_told(line: str, *, reader: str, name: str, kind: str = "low") -> int:
    """Run the mark a line ends with as `reader`, the one it is told to: `KIND` is
    `kind`, `TEXT` a reason and `NAME`, where the line has its reader give one, `name`;
    a command with no `--as` runs as its reader."""
    command = line.rpartition(" with moxi rounds ")[2]
    words = [{"KIND": kind, "TEXT": "it can wait", "NAME": name}.get(one, one)
             for one in command.split()]
    return main(words if "--as" in words else [*words, "--as", reader])


@pytest.mark.parametrize("name", [OPERATOR, "lead-2"])
def test_the_command_told_to_the_lead_runs_as_the_reader_it_names(planned, comms, name):
    own_dir = planned()
    finished(own_dir)
    [done] = start(comms)

    assert run_told(done.line, reader=LEAD, name=name) == 0
    assert done.line.endswith(change())

    assert levels.recorded(folded(own_dir), "B2")["level"] == "low"


def test_with_a_builder_given_ahead_the_lead_runs_the_told_command_as_itself(
        planned, comms):
    own_dir = planned()
    starting.set_start(ROUND, "B2", builder="coder", by=LEAD)
    finished(own_dir)
    [done] = start(comms)

    assert done.line.endswith(change(builder_is_lead=False))
    assert run_told(done.line, reader=LEAD, name="unused") == 0

    assert levels.recorded(folded(own_dir), "B2")["level"] == "low"


def test_the_block_of_a_parked_start_names_who_releases_it(planned, comms):
    own_dir = planned()
    starting.set_start(ROUND, "B2", kind="backlog", by=LEAD)
    finished(own_dir)
    [done] = start(comms)
    block = done.block.read_text(encoding="utf-8").splitlines()
    [parked] = [one for one in block if one.startswith("parked: ")]

    assert run_told(done.line, reader=LEAD, name="lead-2", kind="work") == 0
    assert run_told(parked, reader=LEAD, name=OPERATOR, kind="low") == 0
    assert parked.endswith(f"until a lead releases it {AS_NAME} with moxi rounds mark "
                           f"{ROUND} B2 --kind KIND --reason TEXT --as NAME")
    assert f"kind backlog: the start kind set ahead; {change()}" in block

    assert levels.recorded(folded(own_dir), "B2")["level"] == "low"


# -- a kind whose level never runs ----------------------------------------------------------

def test_a_kind_that_parks_is_told_once_and_queued_only_after_its_release(
        planned, comms, tmp_path, capsys):
    own_dir = planned()
    starting.set_start(ROUND, "B2", kind="backlog", queued=True, brief=body_file(tmp_path),
                       by=LEAD)
    finished(own_dir)

    [done] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert (done.outcome, made["level"]) == (starting.PARKED, "parked")
    assert not events(own_dir, step_workers.EVENT)
    key = (starting.STARTED, ROUND, "B2", made["build"], starting.PARKED_KEY)
    assert list(comms.told) == [key]
    assert comms.told[key].text == (
        f"{ROUND} B2 is commissioned and parked: its commission block is in {done.block}, "
        "and nothing builds it until a lead releases it; kind backlog: the start kind set "
        f"ahead; {change()}")
    assert not (done.block.parent / starting.DONE_FILE).exists()
    [again] = starting.start_ready(by="timer", comms=comms)
    # Passed over is not parked by its kind: neither leaves the file behind.
    assert again.outcome == starting.PASSED_OVER != done.outcome
    assert not (done.block.parent / starting.DONE_FILE).exists()
    assert list(comms.told) == [key] and len(comms.calls) == 2

    marking.set_level(ROUND, "B2", kind="work", reason="go", by=OPERATOR)
    [released] = starting.start_ready(by="timer", comms=comms)

    assert released.outcome == starting.QUEUED
    assert events(own_dir, step_workers.EVENT)[0]["queued"] is True
    told = comms.told[(starting.STARTED, ROUND, "B2", made["build"])]
    assert told.text == (f"{ROUND} B2 is commissioned and queued: brief {released.brief}; "
                         "it stands at normal now, kind work")
    assert (done.block.parent / starting.DONE_FILE).exists()
    assert starting.start_ready(by="timer", comms=comms) == []


def test_a_parked_start_cut_off_before_its_tell_is_told_by_the_next_pass(
        planned, comms, monkeypatch):
    own_dir = planned()
    starting.set_start(ROUND, "B2", kind="backlog", by=LEAD)
    finished(own_dir)
    kill_once(monkeypatch, starting, "_tell")
    with pytest.raises(Killed):
        start(comms)
    assert comms.told == {}

    [done] = starting.start_ready(by="timer", comms=comms)

    [made] = events(own_dir, "build.commissioned")
    assert done.outcome == starting.PASSED_OVER
    [key] = comms.told
    assert key == (starting.STARTED, ROUND, "B2", made["build"], starting.PARKED_KEY)
    assert "is commissioned and parked" in comms.told[key].text
    assert not events(own_dir, step_workers.EVENT)


# -- a start cut off ------------------------------------------------------------------------

def test_a_start_cut_off_is_told_with_the_same_words_or_the_level_it_stands_at(
        planned, comms, monkeypatch):
    own_dir = planned()
    give_round_kind("low")
    finished(own_dir)
    kill_once(monkeypatch, starting, "_write")
    with pytest.raises(Killed):
        start(comms)

    [done] = starting.start_ready(by="timer", comms=comms)

    assert done.line.endswith(f"; it goes in at low, kind low: the round's kind; {change()}")


def test_a_start_cut_off_after_a_level_mark_says_the_level_it_stands_at(
        planned, comms, monkeypatch):
    own_dir = planned()
    finished(own_dir)
    kill_once(monkeypatch, starting, "_write")
    with pytest.raises(Killed):
        start(comms)
    marking.set_level(ROUND, "B2", level="low", reason="later", by=OPERATOR)

    [done] = starting.start_ready(by="timer", comms=comms)

    assert done.line.endswith("ready to start: its commission block is in "
                              f"{done.block}; start its builder, or queue it with mark "
                              "--step build --queued --brief; it stands at low now, "
                              "kind work")


# -- the mark -------------------------------------------------------------------------------

def test_the_start_kind_goes_with_the_other_start_marks_and_each_keeps_the_rest(
        planned, tmp_path, capsys):
    own_dir = planned()
    starting.set_start(ROUND, "B2", builder="coder-0", by=LEAD)
    # A start mark with no kind writes the event it wrote before kinds.
    [event] = events(own_dir, starting.EVENT)
    assert set(event) - {"actor", "at", "n", "type", "v"} == {
        "stage", "builder", "brief", "brief_sha256", "harness"}
    starting.set_start(ROUND, "B2", clear=True, by=LEAD)
    capsys.readouterr()
    assert main(["mark", ROUND, "B2", "--start-kind", "low", "--as", LEAD]) == 0
    assert capsys.readouterr().out == (
        f"{ROUND} B2   self-start: builder the round lead, not queued, kind low (low)\n")
    assert starting.given(folded(own_dir), "B2") is None
    assert main(["mark", ROUND, "B2", "--start-builder", "coder-9", "--start-queued",
                 "--brief", str(body_file(tmp_path)), "--as", LEAD]) == 0
    assert capsys.readouterr().out.startswith(
        f"{ROUND} B2   self-start: builder coder-9, queued, body ")
    kept = start_kinds.ahead(folded(own_dir), "B2")
    assert kept == start_kinds.Ahead("low")
    assert starting.given(folded(own_dir), "B2").builder == "coder-9"

    starting.set_start(ROUND, "B2", kind="work", reason="plain", record=PTR, by=LEAD)
    assert start_kinds.ahead(folded(own_dir), "B2") == start_kinds.Ahead(
        "work", reason="plain", record=PTR)
    assert starting.given(folded(own_dir), "B2").builder == "coder-9"
    starting.set_start(ROUND, "B2", kind="low", by=LEAD)
    assert start_kinds.ahead(folded(own_dir), "B2") == start_kinds.Ahead("low")

    starting.set_start(ROUND, "B2", clear=True, by=LEAD)
    assert start_kinds.ahead(folded(own_dir), "B2") is None
    assert starting.given(folded(own_dir), "B2") is None
    assert "kind" not in events(own_dir, starting.EVENT)[-1]


@pytest.mark.parametrize("given", [{"clear": True, "kind": "work"},
                                   {"builder": "coder-9", "reason": "why"},
                                   {"builder": "coder-9", "unblocks": "B1"},
                                   {"builder": "coder-9", "record": PTR},
                                   {"kind": " "}])
def test_a_start_kind_mark_that_cant_be_one_is_refused(planned, given):
    own_dir = planned()
    with pytest.raises(BadArgument):
        starting.set_start(ROUND, "B2", by=LEAD, **given)
    assert events(own_dir, starting.EVENT) == []


@pytest.mark.parametrize("given, said", [
    ({"kind": "nonesuch"}, "no kind nonesuch; the kinds are:"),
    ({"kind": "red-main", "reason": "red"}, "lands each build by its own finish"),
    ({"kind": "ruled"}, "kind ruled needs the operator's ruling"),
    ({"kind": "unblocks"}, "kind unblocks names what it unblocks"),
    ({"kind": "low", "record": "nowhere"}, "nowhere"),
])
def test_a_start_kind_its_guards_refuse_writes_nothing(planned, given, said):
    own_dir = planned()
    before = len(log.read(log.round_log(own_dir)))
    with pytest.raises(Refused) as caught:
        starting.set_start(ROUND, "B2", by=LEAD, **given)
    assert any(said in one.reason for one in caught.value.unmet), caught.value.unmet
    assert len(log.read(log.round_log(own_dir))) == before


def test_a_start_kind_at_another_level_than_the_rounds_needs_a_reason(planned):
    own_dir = planned()
    give_round_kind("work")
    before = len(log.read(log.round_log(own_dir)))
    with pytest.raises(Refused) as caught:
        starting.set_start(ROUND, "B2", kind="low", by=LEAD)
    [unmet] = caught.value.unmet
    assert unmet.fix == f"moxi rounds mark {ROUND} B2 --start-kind low --reason TEXT"
    assert len(log.read(log.round_log(own_dir))) == before
    starting.set_start(ROUND, "B2", kind="low", reason="it can wait", by=LEAD)


def test_a_question_due_at_the_mark_needs_a_pointer(planned, write_config):
    own_dir = planned()
    write_config(ON + ASKING.format(unanswered="below"))
    before = len(log.read(log.round_log(own_dir)))
    with pytest.raises(Refused) as caught:
        starting.set_start(ROUND, "B2", kind="hot", reason="fire", by=LEAD)
    [unmet] = caught.value.unmet
    assert unmet.fix == (f"moxi rounds mark {ROUND} B2 --start-kind hot --reason fire "
                         "--record PTR")
    assert len(log.read(log.round_log(own_dir))) == before
    done = starting.set_start(ROUND, "B2", kind="hot", reason="fire", record=PTR, by=LEAD)
    assert done.event["type"] == starting.EVENT and done.asked
    [question] = events(own_dir, "question.asked")
    assert question["from"] == PTR


def test_a_stage_with_only_a_start_kind_stays_on_the_ready_list(planned):
    own_dir = planned()
    starting.set_start(ROUND, "B2", kind="low", by=LEAD)
    finished(own_dir)
    shown = showing.show(ROUND, refresh=False)
    assert starting.given(shown.state, "B2") is None
    ready = notice_timer._ready_in(shown, shown.state, [], settings=settings.load(),
                                   stamp="2026-01-01T00:00:00Z")
    assert [one.scope for one in ready] == ["B2"]


@pytest.mark.parametrize("other", [["--kind", "work"], ["--level", "low"], ["--rank", "2"],
                                   ["--step", "build"], ["--tags", "x"],
                                   ["--done-when", "yes"], ["--park"], ["--release"]])
def test_every_start_mark_beside_another_mark_is_refused(planned, capsys, other):
    own_dir = planned()
    before = len(log.read(log.round_log(own_dir)))
    for start_flags in (["--start-kind", "low"], ["--start-builder", "coder-9"],
                        ["--start-clear"]):
        assert main(["mark", ROUND, "B2", *start_flags, *other, "--reason", "r", "--as",
                     LEAD]) != 0, start_flags
        assert "a mark of their own" in capsys.readouterr().err, start_flags
    assert len(log.read(log.round_log(own_dir))) == before


# -- the setting ----------------------------------------------------------------------------

def test_a_start_kind_naming_no_kind_is_refused_by_the_check(write_config, capsys):
    from moxi import cli

    write_config('[defaults]\nstart_kind = "nonesuch"\n')
    assert cli.main(["config", "rounds", "check"]) != 0
    err = capsys.readouterr().err
    assert "defaults.start_kind" in err and "red-main" in err
    write_config('[projects.proj-a]\nstart_kind = "nonesuch"\n')
    assert cli.main(["config", "rounds", "check"]) != 0
    assert "projects.proj-a.start_kind" in capsys.readouterr().err
    write_config('[defaults]\nstart_kind = "low"\n[projects.proj-a]\nstart_kind = "work"\n')
    assert cli.main(["config", "rounds", "check"]) == 0
    read = settings.load()
    assert settings.round_setting(read, "proj-a", "start_kind") == "work"
    assert settings.round_setting(read, "proj-b", "start_kind") == "low"


# -- other names ----------------------------------------------------------------------------

def test_levels_and_kinds_of_other_names_choose_mark_and_park_alike(
        planned, comms, write_config, capsys):
    own_dir = planned()
    write_config(ON + 'start_kind = "chore"\n' + NAMED)
    give_round_kind("quick")
    assert main(["mark", ROUND, "B2", "--start-kind", "someday", "--reason", "one day",
                 "--as", LEAD]) == 0
    assert capsys.readouterr().out.endswith("kind someday (shelf)\n")
    finished(own_dir)

    [done] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert (made["kind"], made["level"], made["kind_from"]) == ("someday", "shelf", "stage")
    assert done.outcome == starting.PARKED
    marking.set_level(ROUND, "B2", kind="chore", reason="now", by=OPERATOR)
    [released] = starting.start_ready(by="timer", comms=comms)
    assert released.line.endswith("; it stands at usual now, kind chore")
