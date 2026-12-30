"""The usual usage of an open build in `moxi rounds show`: its words, printed to a reader
with no launch stamp and to no launched agent, in no JSON, and nothing without usage."""

from __future__ import annotations

import dataclasses

import pytest
from test_build_usage_close import FakeUsage
from test_commission import opened, repo  # noqa: F401 -- fixtures

from moxi_rounds import build_usage, commissioning
from moxi_rounds.cli import main

ROUND = "proj-a/a-round"
T0 = "2026-11-04T10:00:00Z"


@dataclasses.dataclass(frozen=True)
class Range:
    low: float | None
    high: float | None

    @property
    def is_known(self):
        return self.low is not None


@dataclasses.dataclass(frozen=True)
class Ranges:
    whole: Range
    accounts: tuple = ("main", "backup", "codex")


class Guess:
    def __init__(self, whole):
        self.whole = whole


class Record:
    def __init__(self, guess):
        self.guess = guess


@dataclasses.dataclass(frozen=True)
class Figure:
    account_name: str
    low: float | None = None
    high: float | None = None
    reason: str | None = None


class WordsUsage(FakeUsage):
    CLI_ENV = "MOXI_USAGE_CLI"

    def range_figures(self, ranges, rates):
        assert ranges.whole == Range(1.0, 5.0)
        return (Figure("acct-a", 0.04, 0.3), Figure("acct-b", 0.1, 0.5),
                Figure("acct-c", reason="rate not steady yet"))


def test_the_words_give_each_accounts_points_if_it_all_ran_there():
    usage = WordsUsage()

    said = build_usage.usual_words(Record(Guess(Range(1.0, 5.0))), Ranges(Range(None, None)),
                                   {}, usage=usage)

    assert said == ("usually under 0.1 to 0.3 of the 100 points of acct-a's week, if it all "
                    "ran there; usually 0.1 to 0.5 of the 100 points of acct-b's week, if "
                    "it all ran there; acct-c: rate not steady yet; cloud checks not counted")


def test_a_range_on_too_few_builds_is_not_known_yet_and_no_guess_says_so():
    usage = WordsUsage()

    assert build_usage.usual_words(Record(Guess(Range(None, None))), None, {},
                                   usage=usage) == "usual usage not known yet"
    assert build_usage.usual_words(Record(None), None, {}, usage=usage) == (
        "no guess was saved")
    assert build_usage.usual_words(None, None, {}, usage=usage) == "no guess was saved"


@pytest.mark.parametrize(("env", "shown"), [
    ({}, True), ({"MOXI_USAGE_CLI": "all"}, False), ({"MOXI_USAGE_CLI": "off"}, False),
    ({"MOXI_USAGE_CLI": ""}, False)])
def test_only_a_reader_with_no_launch_stamp_is_a_person(env, shown):
    assert build_usage.is_person(env, usage=WordsUsage()) is shown


def test_a_reader_with_the_launchers_request_id_is_no_person(monkeypatch):
    from moxi_rounds import acts

    monkeypatch.setattr(acts, "launch_id", lambda env=None, **_given: "run-1")

    assert not build_usage.is_person({}, usage=WordsUsage())


def test_the_lines_name_each_open_build_and_none_for_a_launched_agent():
    usage = build_usage.usage_api()
    history = [{"type": "build.commissioned", "n": 1, "at": T0, "actor": "a-lead",
                "stage": "B1", "repo": "proj-a"}]
    build_usage.after_write(ROUND, history, history)

    assert build_usage.show_lines(ROUND, history, env={}) == [
        "usual usage B1: usual usage not known yet"]
    assert build_usage.show_lines(ROUND, history, env={usage.CLI_ENV: "all"}) == []


def test_show_prints_the_line_to_a_person_and_not_in_its_json(repo, opened, capsys,  # noqa: F811
                                                                monkeypatch):
    for name in ("MOXI_USAGE_CLI", "MOXI_LAUNCHER_REQUEST"):
        monkeypatch.delenv(name, raising=False)
    opened()
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    capsys.readouterr()

    assert main(["show", ROUND]) == 0
    assert "usual usage B1: usual usage not known yet" in capsys.readouterr().out
    assert main(["show", ROUND, "--json"]) == 0
    assert "usual usage" not in capsys.readouterr().out


def test_show_prints_no_line_to_a_launched_agent(repo, opened, capsys,  # noqa: F811
                                                  monkeypatch):
    opened()
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    monkeypatch.setenv("MOXI_USAGE_CLI", "all")
    capsys.readouterr()

    assert main(["show", ROUND]) == 0
    assert "usual usage" not in capsys.readouterr().out


def test_without_usage_show_prints_nothing_and_fails_nothing(repo, opened, capsys,  # noqa: F811
                                                              monkeypatch):
    opened()
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    monkeypatch.setattr(build_usage.modules, "available", lambda name: name != "usage")
    capsys.readouterr()

    assert main(["show", ROUND]) == 0
    assert "usual usage" not in capsys.readouterr().out
