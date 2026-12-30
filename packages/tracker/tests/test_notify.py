"""An agent asks to be told once of a change; the person lists and removes asks."""

import json

import pytest

from moxi import modules, terminal
from moxi_tracker import cli, notify, store


def _ask(capsys, *argv):
    code = cli.main(["notify", *argv])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.mark.parametrize("kind, fact", [
    ("leaves:work", "place"),
    ("arrives:home", "place"),
    ("driving", "driving"),
    ("awake", "asleep"),
])
def test_an_agent_asks_and_is_answered_with_the_value_as_it_stands(
        comms, agent, monkeypatch, capsys, kind, fact):
    monkeypatch.setattr(cli.time, "time", lambda: 1000)
    assert cli.main(["add", "--at", "900", "--place", "home", "--driving", "no",
                     "--asleep", "no"]) == 0
    capsys.readouterr()
    code, out, _ = _ask(capsys, "add", kind, "--within-hours", "2", "--json")
    assert code == 0
    data = json.loads(out)
    assert data["agent"] == "sample-agent"
    assert (data["made"], data["until"]) == (1000, 1000 + 2 * 3600)
    assert data["now"]["since"] == 900
    assert data["now"]["value"] == {"place": "home", "driving": False, "asleep": False}[fact]
    assert data["waits"].startswith("waits for the next")
    assert comms.tells == []


def test_leaves_while_at_the_place_waits_for_this_leaving(comms, agent, monkeypatch, capsys):
    monkeypatch.setattr(cli.time, "time", lambda: 1000)
    assert cli.main(["add", "--at", "900", "--place", "work"]) == 0
    capsys.readouterr()
    code, out, _ = _ask(capsys, "add", "leaves:work")
    assert code == 0
    first, now, waits = out.splitlines()
    assert first.startswith("Ask 1: sample-agent is told once when the person leaves work, until ")
    assert now.startswith("place     work (not in your places), since ")
    assert waits == "It waits for the person to leave work."
    code, out, _ = _ask(capsys, "add", "leaves:home")
    assert out.splitlines()[-1] == "It waits for the next arrival at and leaving of home."


def test_an_ask_with_no_report_yet_reads_unknown(comms, agent, capsys):
    code, out, _ = _ask(capsys, "add", "driving")
    assert code == 0
    assert out.splitlines()[1] == "driving   unknown"


@pytest.mark.parametrize("argv, words", [
    (["add", "leaves"], "give the place: leaves:NAME"),
    (["add", "leaves:"], "nonempty place name"),
    (["add", "asleep"], "ask for leaves:NAME"),
    (["add", "driving:car"], "ask for leaves:NAME"),
    (["add", "driving", "--within-hours", "73"], "from 0 to 72"),
    (["add", "driving", "--within-hours", "0"], "more than 0 and at most 72"),
    (["add", "driving", "--within-hours", "nan"], "finite number"),
])
def test_a_bad_ask_adds_nothing(comms, agent, capsys, argv, words):
    code, _, err = _ask(capsys, *argv)
    assert code == 2
    assert words in err
    assert not store.store_path().exists()


def test_the_longest_ask_is_72_hours(comms, agent, monkeypatch, capsys):
    monkeypatch.setattr(cli.time, "time", lambda: 1000)
    code, out, _ = _ask(capsys, "add", "awake", "--within-hours", "72", "--json")
    assert code == 0
    assert json.loads(out)["until"] == 1000 + 72 * 3600


def test_with_notifications_off_an_ask_adds_nothing_and_says_how(comms, agent, settle, capsys):
    settle("notify.enabled", "false")
    code, _, err = _ask(capsys, "add", "driving")
    assert code == 3
    assert "notifications are off" in err
    assert notify.ENABLE_COMMAND in err
    with store.reading() as conn:
        assert notify.read(conn) == []


def test_notifications_ship_off():
    from moxi_tracker import settings
    assert settings.current()["notify.enabled"] is False


def test_an_agent_with_no_comms_name_cannot_ask(comms, agent, monkeypatch, capsys):
    monkeypatch.delenv("MOXI_COMMS_NAME")
    code, _, err = _ask(capsys, "add", "driving")
    assert code == 2
    assert "no comms name" in err


@pytest.mark.parametrize("person", [False, True])
def test_the_person_lists_and_removes_asks_but_does_not_add(comms, agent, monkeypatch,
                                                            capsys, person):
    assert _ask(capsys, "add", "arrives:home")[0] == 0
    assert _ask(capsys, "add", "driving")[0] == 0
    monkeypatch.delenv("MOXI_TRACKER_ACCESS")
    monkeypatch.setattr(terminal, "person", lambda **kwargs: person)
    code, _, err = _ask(capsys, "add", "awake")
    assert code == 3
    assert "only an agent switched on for the tracker asks to be told" in err
    code, out, _ = _ask(capsys, "list")
    assert code == 0
    first, second = out.splitlines()
    assert first.startswith("1  sample-agent: when the person arrives at home, until ")
    assert second.startswith("2  sample-agent: when the person starts driving, until ")
    assert _ask(capsys, "remove", "1") == (0, "Removed ask 1\n", "")
    code, _, err = _ask(capsys, "remove", "1")
    assert (code, err) == (2, "moxi tracker notify: no waiting ask 1\n")
    code, out, _ = _ask(capsys, "list", "--json")
    assert [row["id"] for row in json.loads(out)] == [2]
    assert _ask(capsys, "list", "--ended")[1] == "No asks ended in the last 30 days\n"


def test_a_run_that_is_not_switched_on_is_refused_every_notify_command(comms, monkeypatch,
                                                                       capsys):
    monkeypatch.setenv("MOXI_TRACKER_ACCESS", "off")
    for argv in (["add", "driving"], ["list"], ["remove", "1"]):
        code, out, err = _ask(capsys, *argv)
        assert (code, out) == (3, "")
        assert "refused: this run is not switched on" in err


@pytest.mark.parametrize("found, words", [
    (dict(state=modules.ABSENT, ok=False, api=None, reason=""), "comms isn't installed"),
    (dict(state=modules.PRESENT, ok=False, api=None, reason="no interface 4"),
     "Update it with moxi install comms"),
])
def test_without_comms_the_command_says_so_and_does_nothing_else(agent, monkeypatch, capsys,
                                                                  found, words):
    monkeypatch.setattr(notify.modules, "load", lambda name, **kwargs: type("F", (), found))
    for argv in (["add", "driving"], ["list"], ["list", "--ended"], ["remove", "1"]):
        code, out, err = _ask(capsys, *argv)
        assert (code, out) == (1, "")
        assert err.startswith("moxi tracker notify: ") and words in err
    assert not store.store_path().exists()
