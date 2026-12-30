"""`rule ROUND ... --build-kind KIND`: a round's ruling gives the kind its work goes in at.
The newest one that stands is the round's kind; the kind's guards that read no stage run
first; a kind whose level asks puts the level question for the round, and words that
ask for haste in the ruling (`said`, the ask included, or its sentence), beside a kind at
the plain level or lower, put the hurry question; and the operator's answers set the level the round's work goes in at.
Every quote and name is invented."""

from __future__ import annotations

import shlex

import pytest
from conftest import operator_words
from test_page_acts import kit  # noqa: F401 -- a fixture

from moxi_rounds import kind_guards, level_asks, levels, log, opening, ruling
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

ROUND = "proj-a/a-round"
PTR = "https://example.com/said/1"
SAID = 'Asked: "Should the export go in?" Said: "Yes, do it."'


@pytest.fixture
def round_log(tmp_path, add_project, capsys):
    """The round `a-round` of `proj-a`, opened, with B1 declared and not commissioned."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []}, by="planner")
    capsys.readouterr()
    return path


def rule(kind: str | None = "work", **given) -> ruling.Ruled:
    if "item" not in given or "text" in given:
        given.setdefault("text", "Build the export.")
        given.setdefault("said", SAID)
    given.setdefault("record", PTR)
    return ruling.rule(ROUND, by=given.pop("by", "lead"), build_kind=kind, **given)


def asked(path) -> list[dict]:
    return [one for one in log.read_round(path) if one["type"] == "question.asked"]


def rulings(path) -> list[dict]:
    return [one for one in log.read_round(path) if one["type"] == "ruling.recorded"]


def now(path) -> level_asks.RoundKind | None:
    read = own.load()
    return level_asks.round_kind(states.fold(log.read_round(path)),
                                 configured=levels.configured(read),
                                 kinds=kind_guards.configured(read))


# -- the field, and the newest that stands ---------------------------------------------------

def test_the_kind_goes_in_build_kind_and_the_events_kind_stays_substance(round_log):
    done = rule("work")
    event = rulings(round_log)[-1]
    assert event["build_kind"] == "work" and event["kind"] == ruling.SUBSTANCE
    assert states.fold(log.read_round(round_log)).rulings[-1].build_kind == "work"
    assert done.round_kind == level_asks.RoundKind("work", done.id, "normal")
    assert asked(round_log) == []


def test_a_ruling_without_a_kind_records_no_field_and_reads_none(round_log):
    rule(None)
    assert "build_kind" not in rulings(round_log)[-1]
    assert now(round_log) is None


def test_the_newest_that_stands_is_the_rounds_kind_and_a_correction_falls_back(round_log):
    first = rule("work")
    second = rule("low")
    assert now(round_log).kind == "low"
    replaced = rule(None, supersedes=second.id)
    assert replaced.kind_bears and replaced.round_kind.ruling == first.id
    taken = ruling.rule(ROUND, item=f"revoke:{first.id}", record=PTR, by="lead")
    assert taken.kind_bears and taken.round_kind is None


def test_a_correction_prints_what_the_rounds_kind_is_now(round_log, capsys):
    first = rule("work")
    assert main(["rule", ROUND, f"revoke:{first.id}", "--record", PTR, "--as",
                 "lead"]) == 0
    assert f"{ROUND} has no kind for its work now" in capsys.readouterr().out


def test_an_answer_to_a_question_may_give_the_kind(round_log):
    from moxi_rounds import asking

    question = asking.ask(ROUND, "Should the export go in?", origin="comms:11",
                          by="scout", options=("a=Yes.", "b=No.")).id
    done = rule("low", item=question, chose="a", text=None, said=None)
    assert done.round_kind.kind == "low" and rulings(round_log)[-1]["chose"] == "a"


# -- the refusals ------------------------------------------------------------------------

@pytest.mark.parametrize("given", [
    {"item": "skip:retro", "text": None, "said": None},
    {"item": "kind:ruled", "text": None, "said": None},
    {"standing": True},
    {"kind": "  "},
])
def test_a_kind_where_no_kind_can_go_is_refused_with_nothing_written(round_log, given):
    before = round_log.read_bytes()
    with pytest.raises(BadArgument):
        rule(given.pop("kind", "work"), **given)
    assert round_log.read_bytes() == before


def test_a_kind_on_a_project_is_refused(round_log):
    with pytest.raises(BadArgument, match="the project's"):
        ruling.rule("proj-a", text="Build it.", said=SAID, record=PTR, by="lead",
                    build_kind="work")


def test_an_unknown_kind_and_a_ruled_kind_without_its_ruling_are_refused(round_log):
    before = round_log.read_bytes()
    with pytest.raises(Refused) as caught:
        rule("wip")
    assert caught.value.unmet[0].reason.startswith("no kind wip; the kinds are:")
    with pytest.raises(Refused) as caught:
        rule("ruled")
    assert caught.value.unmet[0].fix == f"moxi rounds rule {ROUND} kind:ruled --record PTR"
    assert round_log.read_bytes() == before
    ruling.rule(ROUND, item="kind:ruled", record=PTR, by="lead")
    done = rule("ruled", text="Build it asap.")
    assert done.round_kind.level == "priority" and asked(round_log) == []


def test_an_ended_round_refuses_a_kind_also_with_supersedes(round_log):
    first = rule(None)
    log.append(round_log, "round.dropped", {"by": "lead", "record": PTR}, by="lead")
    for given in ({}, {"supersedes": first.id}):
        with pytest.raises(Refused):
            rule("work", **given)


def test_an_answer_to_a_level_or_hurry_question_takes_no_kind(round_log):
    rule("red-main")
    rule("work", text="Do it asap.")
    for question in ("Q1", "Q2"):
        with pytest.raises(Refused) as caught:
            rule("low", item=question, chose="a", text=None, said=None)
        assert "its answer sets the level itself" in caught.value.unmet[0].reason


# -- a level that asks -------------------------------------------------------------------

@pytest.mark.parametrize("unanswered", ["below", "target-red", "reason", "wait"])
def test_a_kind_at_a_level_that_asks_is_recorded_and_puts_one_question(
        round_log, write_config, unanswered):
    write_config(f'[levels.critical]\norder = 1\nruns = "alone"\nasks = true\n'
                 f'unanswered = "{unanswered}"\n'
                 '[levels.priority]\norder = 2\nruns = "batched"\n'
                 '[levels.normal]\norder = 3\nruns = "batched"\nplain = true\n'
                 '[levels.low]\norder = 4\nruns = "batched"\n'
                 '[levels.parked]\norder = 5\nruns = "never"\n')
    done = rule("lander")
    assert done.kind_put == ("Q1",) and rulings(round_log)[-1]["build_kind"] == "lander"
    question = asked(round_log)[0]
    assert question["about"] == "level:critical" and question["from"] == PTR
    assert question["tags"] == ["urgency", "level-ask", "kind:permission"]
    assert question["text"].startswith(f"Should {ROUND} run critical work (kind lander)?")
    assert done.round_kind == level_asks.RoundKind("lander", done.id, "critical",
                                                   asked="Q1")
    again = rule("red-main")
    assert again.kind_put == () and again.kind_named == ("Q1",)
    assert len(asked(round_log)) == 1


def test_a_yes_holds_for_the_round_and_a_later_kind_asks_nothing(round_log):
    rule("lander")
    answer = ruling.rule(ROUND, item="Q1", chose="a", record=PTR, by="operator")
    assert answer.kind_bears and answer.round_kind.agreed == answer.id
    again = rule("lander")
    assert again.kind_put == () and again.round_kind.agreed == answer.id


def test_a_no_gives_the_level_option_b_names_until_a_new_kind_asks_again(round_log):
    rule("lander")
    answer = ruling.rule(ROUND, item="Q1", chose="b", record=PTR, by="operator")
    assert (answer.round_kind.level, answer.round_kind.agreed) == ("priority", answer.id)
    assert answer.round_kind.asked is None and len(asked(round_log)) == 1
    again = rule("lander")
    assert again.kind_put == ("Q2",) and again.round_kind.level == "critical"


def test_a_yes_given_before_the_kind_counts(round_log):
    read = own.load()
    entry = level_asks.question_entry(
        states.fold(log.read_round(round_log)), name=ROUND, stage="B1",
        level=levels.configured(read)[0], configured=levels.configured(read),
        kind=None, origin=PTR, by="lead", at=None)
    assert entry.fields["text"].startswith(f"Should {ROUND} run critical work (B1 now)?")
    log.append(round_log, entry.type, dict(entry.fields), by="lead")
    yes = ruling.rule(ROUND, item="Q1", chose="a", record=PTR, by="operator")
    done = rule("lander")
    assert done.kind_put == () and done.round_kind.agreed == yes.id


# -- the hurry question --------------------------------------------------------------------

def test_hurry_words_in_the_text_put_the_decision_with_its_costs_and_recommendation(
        round_log):
    done = rule("work", text="Ship the export ASAP.")
    assert done.kind_put == ("Q1",)
    question = asked(round_log)[0]
    assert question["tags"] == ["urgency", "hurry-ask", "kind:decision"]
    assert question["about"] == "hurry:a=normal,b=priority,c=critical"
    assert not question["about"].startswith(level_asks.ABOUT)
    assert question["text"].startswith(
        f'The ruling that starts this work says "asap"; kind work gives normal. Should '
        f"{ROUND}'s work go first? (recommended: b, priority: its words ask for haste")
    assert question["options"] == {
        "a": "Keep it normal: the back of the line",
        "b": "Run it priority: first in the builder queue, the check line and the "
             "lander, batched as usual",
        "c": "Run it critical: through CI alone; every other batch's CI waits for it; "
             f"choosing it is a yes to critical for {ROUND}"}


def test_hurry_words_are_read_in_said_typed_and_copied_from_the_message(
        round_log, real_heard):
    rule("work", said='Asked: "Should it go in?" Said: "Yes, right away."')
    assert asked(round_log)[0]["text"].startswith(
        'The ruling that starts this work says "right away"')
    ruling.rule(ROUND, item="Q1", chose="a", record=PTR, by="operator")
    real_heard.answers[77] = operator_words(77, ("Do it immediately.",))
    done = rule("work", record="comms:77", said=None)
    assert rulings(round_log)[-1]["said_from"] == "message"
    assert done.kind_put == ("Q2",) and "immediately" in asked(round_log)[-1]["text"]


def test_a_hurry_word_in_the_ask_alone_puts_the_question_and_claims_no_one_said_it(
        round_log):
    done = rule("work", text="Build the export.",
                said='Asked: "Should the export go in asap?" Said: "Sure."')
    assert done.kind_put == ("Q1",)
    assert asked(round_log)[0]["text"] == (
        f'The ruling that starts this work says "asap"; kind work gives normal. Should '
        f"{ROUND}'s work go first? (recommended: b, priority: its words ask for haste, "
        "and priority puts the work ahead without holding anyone's CI.)")


def test_no_question_says_whose_words_hold_the_hurry_word(round_log, write_config):
    rule("lander")
    rule("work", text="Do it asap.")
    ruling.rule(ROUND, item="Q2", chose="a", record=PTR, by="operator")
    write_config('[levels.critical]\norder = 1\nruns = "alone"\nasks = true\n'
                 '[levels.normal]\norder = 2\nruns = "batched"\nplain = true\n'
                 '[levels.parked]\norder = 3\nruns = "never"\n'
                 '[kinds.work]\nlevel = "normal"\n')
    rule("work", text="Hurry with it.")
    texts = [one["text"] for one in asked(round_log)]
    assert len(texts) == 3 and "no recommendation" in texts[-1]
    for text in texts:
        assert "operator's words" not in text and "your words" not in text


@pytest.mark.parametrize("text", ["The urgently-needed export.", "Rush it.",
                                  "Do it ASAP!"])
def test_hurry_words_match_whole_words_case_folded(round_log, text):
    assert rule("work", text=text).kind_put == ("Q1",)


@pytest.mark.parametrize("text", ["The rushmore export.", "An hurried look."])
def test_a_word_that_only_holds_a_hurry_word_puts_none(round_log, text):
    assert rule("work", text=text).kind_put == ()


def test_a_later_ruling_with_no_kind_that_says_urgent_puts_none(round_log):
    rule("work")
    done = rule(None, text="This is urgent.")
    assert done.kind_put == () and asked(round_log) == []


def test_no_question_above_plain_or_with_the_list_empty(round_log, write_config):
    rule("unblocks", text="Do it asap.")
    assert asked(round_log) == []
    write_config("[defaults]\nhurry_words = []\n")
    rule("work", text="Do it asap.")
    assert asked(round_log) == []


def test_no_question_with_no_level_above_the_kinds(round_log, write_config):
    write_config('[levels.normal]\norder = 1\nruns = "batched"\nplain = true\n'
                 '[levels.parked]\norder = 2\nruns = "never"\n'
                 '[kinds.work]\nlevel = "normal"\n')
    assert rule("work", text="Do it asap.").kind_put == ()


def test_a_parked_kind_is_offered_three_levels_and_recommended_the_highest_batched(
        round_log):
    rule("backlog", text="Do it asap.")
    question = asked(round_log)[0]
    assert question["about"] == "hurry:a=parked,b=low,c=normal,d=priority"
    assert "(recommended: d, priority" in question["text"]


def test_one_open_hurry_question_for_the_round(round_log):
    rule("work", text="Do it asap.")
    again = rule("low", text="Hurry with it.")
    assert again.kind_named == ("Q1",) and len(asked(round_log)) == 1


def test_a_hurry_answer_sets_the_level_and_one_naming_a_level_that_asks_is_a_yes(
        round_log):
    rule("work", text="Do it asap.")
    picked = ruling.rule(ROUND, item="Q1", chose="b", record=PTR, by="operator")
    assert (picked.round_kind.level, picked.round_kind.agreed) == ("priority", picked.id)
    rule("work", text="Hurry, please.")
    yes = ruling.rule(ROUND, item="Q2", chose="c", record=PTR, by="operator")
    assert yes.round_kind.level == "critical" and yes.round_kind.agreed == yes.id
    state = states.fold(log.read_round(round_log))
    assert level_asks.agreed(state, "critical") == yes.id
    assert rule("lander").kind_put == ()


def test_a_chosen_level_no_longer_configured_sets_nothing_and_says_so(
        round_log, write_config, capsys):
    rule("work", text="Do it asap.")
    write_config('[levels.critical]\norder = 1\nruns = "alone"\nasks = true\n'
                 '[levels.normal]\norder = 3\nruns = "batched"\nplain = true\n'
                 '[levels.parked]\norder = 5\nruns = "never"\n'
                 '[kinds.work]\nlevel = "normal"\n')
    assert main(["rule", ROUND, "Q1", "--chose", "b", "--record", PTR, "--as",
                 "operator"]) == 0
    out = capsys.readouterr().out
    assert "Q1's option b gives the level priority, which is no longer configured" in out
    assert f"{ROUND}'s work: kind work (given by C1), level normal" in out


def test_the_verb_prints_the_kind_and_the_question(round_log, capsys):
    assert main(["rule", ROUND, "--text", "Do it asap.", "--said", SAID, "--build-kind",
                 "work", "--record", PTR, "--as", "lead"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert f"{ROUND}'s work: kind work (given by C1), level normal" in out
    assert "asked the operator as Q1" in out


# -- a plain ruling by the command line, in a round that owes a kind ------------------------

#: The shipped kinds, as a refusal lists them.
KINDS = ("red-main (critical): a fix to a red target, lander (critical): a fix to the "
         "lander or the merge queue, ruled (priority): work in a round the operator ruled "
         "a priority round, unblocks (priority): work that unblocks urgent work, work "
         "(normal): anything else, low (low): work that can wait behind every normal "
         "build, backlog (parked): backlog and design-only work; it never builds until "
         "released")
#: The command a refusal for want of a kind gives.
AGAIN = (f"moxi rounds rule {ROUND} --text TEXT [--said SAID unless PTR is comms:<digits>] "
         "--build-kind KIND --record PTR")
#: The line of a ruling in a round of the kind work.
NORMAL = "goes in at: normal (kind work, the round's kind); say another level to change it"


def plain(*more: str, by: str = "lead") -> int:
    """`moxi rounds rule ROUND --text ... --said ... --record PTR`, with `more`."""
    return main(["rule", ROUND, "--text", "Build the export.", "--said", SAID, "--record",
                 PTR, *more, "--as", by])


def owes(path) -> bool:
    return level_asks.owes_kind(states.fold(log.read_round(path)))


def refusal(capsys) -> list[str]:
    """The lines of a refusal, with nothing printed to stdout."""
    out, err = capsys.readouterr()
    assert out == ""
    return err.splitlines()


def test_a_plain_ruling_with_no_kind_is_refused_and_its_command_is_taken(round_log, capsys):
    before = round_log.read_bytes()
    assert owes(round_log)

    assert plain() == 3

    assert round_log.read_bytes() == before
    assert refusal(capsys) == [
        "moxi rounds rule: refused, with nothing written:",
        f"  - {ROUND} has stages not yet commissioned and no kind for its work; the "
        f"kinds are: {KINDS}",
        f"    run: {AGAIN}"]
    # Filled in as a lead fills it in: SAID given, since PTR is no comms message.
    words = shlex.split(AGAIN.replace(" [--said SAID unless PTR is comms:<digits>]",
                                      " --said SAID"))
    filled = {"TEXT": "Build the export.", "SAID": SAID, "KIND": "work", "PTR": PTR}
    assert words[:2] == ["moxi", "rounds"]
    assert main([*(filled.get(one, one) for one in words[2:]), "--as", "lead"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == NORMAL
    assert not owes(round_log)
    assert plain() == 0
    assert rulings(round_log)[-1].get("build_kind") is None


def test_every_command_of_the_refusal_names_the_kind(round_log, capsys):
    assert main(["rule", ROUND, "--text", "Build it.", "--said", SAID, "--as", "lead"]) == 3
    commands = [line.strip() for line in refusal(capsys) if "run: moxi" in line]
    assert len(commands) == 2
    assert all(" --build-kind KIND --record PTR" in one for one in commands)
    assert plain("--stages", "B1,B9") == 3
    lines = refusal(capsys)
    assert any("B9 is not a stage of" in line for line in lines)
    commands = [line.strip() for line in lines if "run: moxi" in line]
    assert commands == [f"run: {AGAIN} [--stages LIST]", f"run: {AGAIN}"]
    # A kind given is the one its commands name; with a kind on record, none.
    assert plain("--stages", "B9", "--build-kind", "work") == 3
    assert (f"run: moxi rounds rule {ROUND} --text TEXT [--said SAID unless PTR is "
            "comms:<digits>] --build-kind work --record PTR [--stages LIST]") in \
        capsys.readouterr().err
    rule("work")
    assert plain("--stages", "B9") == 3
    assert (f"    run: moxi rounds rule {ROUND} --text TEXT [--said SAID unless PTR is "
            "comms:<digits>] --record PTR [--stages LIST]") in refusal(capsys)


def test_a_python_call_and_an_answer_are_never_refused_for_want_of_a_kind(round_log, capsys):
    from moxi_rounds import asking

    assert owes(round_log)
    first = rule(None)
    assert first.goes_in_at is None
    for options in ((), ("a=Yes.", "b=No."), ()):
        asking.ask(ROUND, "Should the export go in?", origin="comms:11", by="scout",
                   options=options)
    assert main(["rule", ROUND, "Q1", "--text", "Yes.", "--said", SAID, "--record", PTR,
                 "--as", "lead"]) == 0
    assert main(["rule", ROUND, "Q2", "--chose", "a", "--record", PTR, "--as", "lead"]) == 0
    assert main(["rule", ROUND, "Q3", "--answered-by", first.id, "--as", "lead"]) == 0
    out = capsys.readouterr().out
    assert "goes in at" not in out
    assert owes(round_log)


@pytest.mark.parametrize("argv", [
    ["skip:verify-build:B1", "--record", PTR],
    ["park:Q1", "--record", PTR],
    ["kind:ruled", "--record", PTR],
    ["--text", "Build it.", "--said", SAID, "--standing", "--record", PTR],
    ["--text", "Build it again.", "--said", SAID, "--supersedes", "C1", "--record", PTR],
    ["revoke:C1", "--record", PTR],
])
def test_no_ruling_but_a_plain_one_is_refused_for_want_of_a_kind(round_log, capsys, argv):
    from moxi_rounds import asking

    asking.ask(ROUND, "Should the export go in?", origin="comms:11", by="scout")
    rule(None)
    capsys.readouterr()
    assert main(["rule", ROUND, *argv, "--as", "lead"]) == 0
    assert "goes in at" not in capsys.readouterr().out
    assert owes(round_log)


def test_a_decision_is_ruled_with_no_kind_in_a_round_whose_other_stage_is_built(
        kit, capsys):
    from test_page_acts import ROUND as BUILT

    from moxi_rounds import folders

    held = states.fold(log.read_round(log.round_log(
        folders.home("atlas").round_dir("billing-export"))))
    assert level_asks.owes_kind(held)
    capsys.readouterr()
    assert main(["rule", BUILT, "B1.M1=accept", "--record", PTR, "--as", "lead"]) == 0
    assert "goes in at" not in capsys.readouterr().out


def stage_round(path, how: str) -> None:
    """B1 of the round as `how` leaves it."""
    built = {"stage": "B1", "repo": "proj-a", "branch": "work", "base": "a" * 40,
             "target": "main", "builder": "coder"}
    if how in ("open", "finished", "dropped"):
        log.append(path, "build.commissioned", built, by="lead")
    if how == "finished":
        log.append(path, "finish.done", {"stage": "B1", "tip": "b" * 40}, by="lead")
    if how == "dropped":
        log.append(path, "build.dropped", {"stage": "B1", "by": "lead", "record": PTR,
                                           "tips": []}, by="lead")
    if how == "left":
        ruling.rule(ROUND, item="unstage:B1", record=PTR, by="lead")
    if how == "parked":
        from moxi_rounds import marking
        marking.set_hold(ROUND, "B1", held=True, reason="later", by="lead")


@pytest.mark.parametrize("how, refused", [
    ("open", False), ("finished", False), ("left", False), ("dropped", True),
    ("parked", True)])
def test_which_rounds_owe_a_kind(round_log, capsys, how, refused):
    stage_round(round_log, how)
    capsys.readouterr()
    assert owes(round_log) is refused
    assert plain() == (3 if refused else 0)
    assert "goes in at" not in capsys.readouterr().out
    assert plain("--build-kind", "work") == 0
    printed = capsys.readouterr().out.splitlines()
    assert (printed[-1] == NORMAL) is refused


def test_a_round_with_no_stage_or_a_child_rounds_stage_owes_none(tmp_path, add_project,
                                                                 capsys):
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    assert not owes(path)
    assert plain() == 0
    log.append(path, "stage.declared", {"id": "B1", "round": "proj-a/child", "after": []},
               by="planner")
    capsys.readouterr()
    assert not owes(path)
    assert plain() == 0
    assert plain("--build-kind", "work") == 0
    assert "goes in at" not in capsys.readouterr().out


def test_an_ended_round_refuses_with_todays_words_alone_and_takes_a_correction(
        round_log, capsys):
    first = rule(None)
    log.append(round_log, "round.dropped", {"by": "lead", "record": PTR}, by="lead")
    capsys.readouterr()
    assert not owes(round_log)
    assert plain() == 3
    lines = refusal(capsys)
    assert len([line for line in lines if line.startswith("  - ")]) == 1
    assert "was dropped and stays as it ended" in lines[1] and "KIND" not in "\n".join(lines)
    assert plain("--supersedes", first.id) == 0


def test_a_kind_taken_back_is_owed_again(round_log, capsys):
    given = rule("work")
    assert plain() == 0
    ruling.rule(ROUND, item=f"revoke:{given.id}", record=PTR, by="lead")
    capsys.readouterr()
    assert plain() == 3
    assert f"    run: {AGAIN}" in refusal(capsys)


def test_a_kind_no_longer_configured_still_stands_and_the_line_says_so(
        round_log, write_config, capsys):
    rule("work")
    write_config('[kinds.chore]\nlevel = "normal"\n')
    capsys.readouterr()
    assert plain() == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "goes in at: no level (kind work, the round's kind, or its level is no longer "
        "configured); give a kind with --build-kind KIND")


# -- the line ------------------------------------------------------------------------------

def test_the_line_ends_the_block_of_a_plain_ruling_a_correction_and_an_answer(
        round_log, capsys):
    from moxi_rounds import asking

    assert plain("--build-kind", "work") == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[-2:] == [f"{ROUND}'s work: kind work (given by C1), level normal",
                            NORMAL]
    assert plain() == 0
    assert capsys.readouterr().out.splitlines()[-1] == NORMAL
    assert plain("--supersedes", "C2") == 0
    assert capsys.readouterr().out.splitlines()[-1] == NORMAL
    asking.ask(ROUND, "Should the export go in?", origin="comms:11", by="scout",
               options=("a=Yes.", "b=No."))
    capsys.readouterr()
    assert main(["rule", ROUND, "Q1", "--chose", "a", "--record", PTR, "--as",
                 "lead"]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[-1] == NORMAL and printed.count(NORMAL) == 1
    done = rule(None)
    assert done.goes_in_at == NORMAL


def test_no_line_for_a_skip_a_decision_or_a_switch(round_log, capsys):
    from moxi_rounds import switches

    rule("work")
    log.append(round_log, switches.RECORDED,
               {"id": "N1", "what": "a row", "how": "fill it in", "needs": "lead"},
               by="lead")
    capsys.readouterr()
    for item in ("skip:verify-build:B1", "N1=on", "kind:ruled"):
        assert main(["rule", ROUND, item, "--record", PTR, "--as", "lead"]) == 0
        assert "goes in at" not in capsys.readouterr().out
    assert rule(None, standing=True).goes_in_at is None


def test_a_decision_prints_no_line(kit, capsys):
    from test_page_acts import ROUND as BUILT

    ruling.rule(BUILT, text="Build the export.", said=SAID, record=PTR, by="lead",
                build_kind="work")
    capsys.readouterr()
    assert main(["rule", BUILT, "--text", "Build it.", "--said", SAID, "--record", PTR,
                 "--as", "lead"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == NORMAL
    assert main(["rule", BUILT, "B1.M1=accept", "--record", PTR, "--as", "lead"]) == 0
    assert "goes in at" not in capsys.readouterr().out


#: The shipped levels with `unanswered` filled in.
ASKING = ('[levels.critical]\norder = 1\nruns = "alone"\nasks = true\n'
          'unanswered = "{unanswered}"\n'
          '[levels.priority]\norder = 2\nruns = "batched"\n'
          '[levels.normal]\norder = 3\nruns = "batched"\nplain = true\n'
          '[levels.low]\norder = 4\nruns = "batched"\n'
          '[levels.parked]\norder = 5\nruns = "never"\n')
WHOSE = "(kind {kind}, the round's kind); say another level to change it"


@pytest.mark.parametrize("unanswered, kind, line", [
    ("below", "red-main", "priority, and critical once Q1 is answered yes"),
    ("target-red", "red-main",
     "priority, and critical once Q1 is answered yes or while its target reads red"),
    ("target-red", "lander", "priority, and critical once Q1 is answered yes"),
    ("reason", "lander",
     "priority, and critical once Q1 is answered yes or when its commission gives a "
     "reason"),
    ("wait", "lander", "critical, once Q1 is answered yes"),
])
def test_the_line_of_a_level_that_asks_says_both_levels(round_log, write_config,
                                                        unanswered, kind, line):
    write_config(ASKING.format(unanswered=unanswered))
    done = rule(kind)
    assert done.goes_in_at == f"goes in at: {line} {WHOSE.format(kind=kind)}"


@pytest.mark.parametrize("act", ["withdraw:Q1", "park:Q1"])
def test_with_no_question_open_the_line_waits_for_a_yes(round_log, act):
    rule("red-main")
    ruling.rule(ROUND, item=act, record=PTR, by="lead")
    assert rule(None).goes_in_at == (
        "goes in at: priority, and critical once it has a yes "
        f"{WHOSE.format(kind='red-main')}")


def test_a_yes_and_a_no_give_the_line_the_level_answered(round_log):
    rule("red-main")
    no = ruling.rule(ROUND, item="Q1", chose="b", record=PTR, by="operator")
    assert no.goes_in_at == f"goes in at: priority {WHOSE.format(kind='red-main')}"
    again = rule("red-main")
    assert again.goes_in_at.startswith("goes in at: priority, and critical once Q2 is "
                                       "answered yes")
    yes = ruling.rule(ROUND, item="Q2", chose="a", record=PTR, by="operator")
    assert yes.goes_in_at == f"goes in at: critical {WHOSE.format(kind='red-main')}"


def test_an_open_hurry_question_keeps_the_kinds_level_until_it_is_answered(round_log):
    done = rule("work", text="Ship the export ASAP.")
    assert done.kind_put == ("Q1",) and done.goes_in_at == NORMAL
    assert rule(None).goes_in_at == NORMAL
    picked = ruling.rule(ROUND, item="Q1", chose="b", record=PTR, by="operator")
    assert picked.goes_in_at == f"goes in at: priority {WHOSE.format(kind='work')}"


#: Levels and kinds of other names, the order and the declarations alone deciding.
OTHER_NAMES = ('[levels.urgent]\norder = 1\nruns = "alone"\nasks = true\n'
               'unanswered = "below"\n'
               '[levels.soon]\norder = 2\nruns = "batched"\n'
               '[levels.usual]\norder = 3\nruns = "batched"\nplain = true\n'
               '[levels.shelved]\norder = 4\nruns = "never"\n'
               '[kinds.hotfix]\nlevel = "urgent"\ndoc = "a fix that cannot wait"\n'
               '[kinds.chore]\nlevel = "usual"\n')


def test_the_refusal_and_the_line_with_other_names(round_log, write_config, capsys):
    write_config(OTHER_NAMES)
    assert plain() == 3
    assert refusal(capsys)[1] == (
        f"  - {ROUND} has stages not yet commissioned and no kind for its work; the kinds "
        "are: hotfix (urgent): a fix that cannot wait, chore (usual)")
    assert plain("--build-kind", "hotfix") == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "goes in at: soon, and urgent once Q1 is answered yes (kind hotfix, the round's "
        "kind); say another level to change it")
    assert plain("--build-kind", "chore") == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "goes in at: usual (kind chore, the round's kind); say another level to change it")
