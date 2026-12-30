"""`moxi rounds switch` and `moxi rounds mark N<n> --done`: recording a switch, saying it
again, and marking its step done, as the command line prints them and what each
refuses; and the operator's answer, `rule N<n>=on|off`, through the command line."""

from __future__ import annotations

import pytest

from moxi_rounds import log, opening, state, switches
from moxi_rounds.cli import main
from moxi_rounds.switches import Reading

ROUND = "proj-a/a-round"
KEY = "rounds:notices.timer"
HOW = "moxi config set rounds notices.timer true"
PTR = "https://example.test/turned-on"


def reads(*, value, default=False, install=None) -> Reading:
    return Reading(declared=True, value=value, default=default, source="file",
                   install=install)


@pytest.fixture
def core(monkeypatch):
    """The core every verb reads, a fake: set `.reading` and `.timers` to change what
    it reads."""

    class Fake:
        reading: Reading = Reading(declared=False, problem="not declared here")
        timers: list[str] = []

    fake = Fake()
    monkeypatch.setattr(switches, "CORE", switches.Core(
        read=lambda module, name: fake.reading,
        timers=lambda module, name: list(fake.timers)))
    return fake


@pytest.fixture
def round_dir(add_project, tmp_path, capsys, core):
    """`proj-a`'s round in the `fix` flow with the stages B1 and B2 in its plan."""
    add_project("proj-a", tmp_path / "notes")
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    made = tmp_path / "notes" / "rounds" / "a-round"
    for stage in ("B1", "B2"):
        log.append(log.round_log(made), "stage.declared",
                   {"id": stage, "repo": "proj-a", "branch": f"work-{stage}",
                    "after": []}, by="planner")
    capsys.readouterr()
    return made


def logged(round_dir) -> list[dict]:
    return log.read(log.round_log(round_dir))


def switch(*argv) -> int:
    return main(["switch", ROUND, *argv, "--as", "builder"])


def record(*more) -> int:
    return switch("--key", KEY, "--how", HOW, "--needs", "lead", "--pick", "on", *more)


def mark(*argv) -> int:
    return main(["mark", ROUND, *argv, "--as", "lead"])


def finish(round_dir, stage) -> None:
    log.append(log.round_log(round_dir), "finish.done", {"stage": stage, "tip": "abc"},
               by="builder")


# -- switch ------------------------------------------------------------------------------

def test_switch_records_one_and_prints_its_id_and_the_operators_answer_line(
        round_dir, capsys):
    assert record("--stage", "B1") == 0

    out = capsys.readouterr().out
    assert out.splitlines()[0] == "recorded: N1"
    assert f"N1 of {ROUND}: {KEY}   needs: lead   stage: B1   open" in out
    assert f"how: {HOW}" in out
    assert f"moxi rounds rule {ROUND} N1=on|off --record PTR" in out
    assert "due now" not in out
    last = logged(round_dir)[-1]
    assert (last["type"], last["id"], last["key"], last["stage"], last["actor"]) == (
        "switch.recorded", "N1", KEY, "B1", "builder")


def test_switch_with_what_records_a_keyless_one(round_dir, capsys):
    assert switch("--what", "fill ci.retest in the projects row", "--how",
                  "moxi config edit rounds", "--needs", "operator") == 0

    out = capsys.readouterr().out
    assert "N1 of proj-a/a-round: fill ci.retest in the projects row   needs: operator" \
        in out
    assert "key" not in logged(round_dir)[-1]


def test_a_switch_recorded_after_its_stage_finished_is_due_at_once(round_dir, capsys):
    finish(round_dir, "B1")

    assert record("--stage", "B1") == 0

    assert (f"due now, a step that turns it on: moxi rounds mark {ROUND} N1 --done "
            "[--record PTR]") in capsys.readouterr().out


def test_switch_with_an_id_says_it_again(round_dir, capsys):
    record()
    capsys.readouterr()

    assert switch("N1", "--stage", "B2", "--needs", "operator") == 0

    out = capsys.readouterr().out
    assert out.splitlines()[0] == "said again: N1"
    assert "needs: operator   stage: B2   open" in out
    last = logged(round_dir)[-1]
    assert (last["type"], last["id"], last["stage"], last["needs"]) == (
        "switch.changed", "N1", "B2", "operator")


def test_switch_refuses_a_key_given_again_with_an_id(round_dir, capsys):
    record()
    before = logged(round_dir)

    assert switch("N1", "--key", KEY) == 2

    assert "given when it is recorded" in capsys.readouterr().err
    assert logged(round_dir) == before


@pytest.mark.parametrize("left_out", ["--how", "--needs"])
def test_switch_refuses_a_new_one_without_how_or_needs(round_dir, capsys, left_out):
    given = {"--key": KEY, "--how": HOW, "--needs": "lead"}
    del given[left_out]

    assert switch(*[part for pair in given.items() for part in pair]) == 2

    assert "--how TEXT --needs lead|operator" in capsys.readouterr().err
    assert not [one for one in logged(round_dir) if one["type"] == "switch.recorded"]


def test_switch_refuses_a_second_open_one_for_a_key_and_names_the_first(
        round_dir, capsys):
    record()
    capsys.readouterr()

    assert record() == 3

    err = capsys.readouterr().err
    assert "N1 is an open switch" in err
    assert f"moxi rounds switch {ROUND} N1 --how TEXT" in err


def test_switch_refuses_lead_for_a_key_the_core_keeps_for_the_operator(
        round_dir, capsys, core):
    core.timers = ["moxi-rounds-notices.timer"]

    assert record() == 3

    err = capsys.readouterr().err
    assert "only the operator turns on" in err
    assert "--needs operator" in err


def test_switch_help_names_the_forms(capsys):
    assert main(["switch", "--help"]) == 0

    out = capsys.readouterr().out
    for form in ("--key MODULE:KEY", "--what TEXT", "--how TEXT", "--needs lead|operator",
                 "--stage B<n>", "N<n>=on"):
        assert form in out


# -- mark N<n> --done --------------------------------------------------------------------

def test_mark_done_reads_the_key_on_this_machine(round_dir, capsys, core):
    record("--stage", "B1")
    capsys.readouterr()
    core.reading = reads(value=True)

    assert mark("N1", "--done") == 0

    out = capsys.readouterr().out
    assert f"{ROUND} N1: done   turned on   read {KEY} = True on " in out
    last = logged(round_dir)[-1]
    assert (last["type"], last["id"], last["turn"], last["read"], last["value"]) == (
        "switch.marked", "N1", "on", True, True)


def test_mark_done_at_the_default_needs_a_pointer(round_dir, capsys, core):
    record()
    capsys.readouterr()
    core.reading = reads(value=False)
    before = logged(round_dir)

    assert mark("N1", "--done") == 3
    assert "reads its default here" in capsys.readouterr().err
    assert logged(round_dir) == before

    assert mark("N1", "--done", "--record", PTR) == 0
    assert f"turned on   record: {PTR}" in capsys.readouterr().out
    assert logged(round_dir)[-1]["read"] is False


def test_mark_done_of_a_closed_switch_writes_nothing(round_dir, capsys, core):
    record()
    core.reading = reads(value=True)
    mark("N1", "--done")
    capsys.readouterr()
    before = logged(round_dir)

    assert mark("N1", "--done") == 0

    assert "N1: done   (closed already: nothing was written)" in capsys.readouterr().out
    assert logged(round_dir) == before


def test_mark_done_finds_an_install_answer_of_off_after_an_on_ruling(
        round_dir, capsys, core):
    record()
    assert main(["rule", ROUND, "N1=on", "--record", "comms:1234567",
                 "--as", "planner"]) == 0
    capsys.readouterr()
    core.reading = reads(value=False, install={"question": True, "answered": True})

    assert mark("N1", "--done") == 0

    out = capsys.readouterr().out
    assert f"N1: off   the core reads {KEY} answered off on " in out
    assert logged(round_dir)[-1]["type"] == "switch.answered"


def test_mark_done_refuses_a_switch_the_round_does_not_hold(round_dir, capsys):
    assert mark("N4", "--done", "--record", PTR) == 3

    assert f"{ROUND} holds no switch N4" in capsys.readouterr().err


def test_mark_done_of_a_waiting_item_is_not_taken_for_a_switch(round_dir, capsys):
    assert mark("B1.W1", "--done", "--record", PTR) == 3

    assert "switch" not in capsys.readouterr().err


# -- the operator's answer ---------------------------------------------------------------

def test_rule_answers_a_switch_and_the_switch_reads_it(round_dir, capsys, core):
    core.reading = reads(value=False)
    record()
    capsys.readouterr()

    assert main(["rule", ROUND, "N1=off", "--record", "comms:1234567",
                 "--as", "planner"]) == 0

    assert capsys.readouterr().out.startswith("Recorded as C1: N1=off")
    found = switches.find(state.fold(logged(round_dir)), "N1")
    assert (found.answer, found.state) == ("off", "off")


def test_rule_help_names_the_switch_form(capsys):
    assert main(["rule", "--help"]) == 0

    assert "N<n>=on or N<n>=off" in capsys.readouterr().out
