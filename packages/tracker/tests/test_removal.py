"""Only the person, or a switched-on agent with an exact yes, can remove data."""

import json
from types import SimpleNamespace

import pytest

from moxi import modules, terminal
from moxi_tracker import cli, reports, store


@pytest.fixture
def seeded():
    store.add_reports([reports.Report(10), reports.Report(20), reports.Report(30)],
                      sender="sample-agent", arrived=150, keep_days=0)
    store.add_reports([reports.Report(5)], sender="sample-agent", arrived=90, keep_days=0)
    store.add_reports([reports.Report(50)], sender="by hand", arrived=100, keep_days=0)
    with store.changing() as conn:
        store.add_place(conn, reports.Place("station"))


@pytest.mark.parametrize("argv, remaining", [
    (["2"], [4, 1, 3, 5]),
    (["--before", "20"], [2, 3, 5]),
    (["--sender", "sample-agent", "--since", "100"], [4, 5]),
    (["--all"], []),
])
def test_person_report_removal_selects_only_what_was_asked(seeded, monkeypatch, capsys, argv, remaining):
    monkeypatch.setattr(terminal, "person", lambda: True)
    assert cli.main(["report", "remove", *argv, "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"removed": 5 - len(remaining)}
    with store.reading() as conn:
        assert [row.report_id for row in store.read_reports(conn)] == remaining
    assert cli.main(["status", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert (data["reports"], data["places"]) == (len(remaining), 1)


def test_a_hand_opened_agent_can_read_and_add_but_never_remove(seeded, capsys):
    assert cli.main(["add", "--place", "station"]) == 0
    assert cli.main(["now"]) == 0
    assert "station" in capsys.readouterr().out
    for args in (["place", "remove", "station"], ["report", "remove", "--all"]):
        assert cli.main(args) == 3
        out, err = capsys.readouterr()
        assert out == ""
        line, = err.splitlines()
        assert "run at your own terminal" in line
    with store.reading() as conn:
        assert len(store.read_reports(conn)) == 6 and "station" in store.read_places(conn)


def test_a_switched_on_agent_without_launcher_gets_the_persons_command(
    seeded, monkeypatch, capsys,
):
    monkeypatch.setenv("MOXI_TRACKER_ACCESS", "on")
    monkeypatch.setattr(modules, "load", lambda *args, **kwargs: modules.Found(
        name="launcher", state=modules.ABSENT,
    ))
    assert cli.main(["place", "remove", "station", "--json"]) == 3
    out, err = capsys.readouterr()
    assert out == ""
    line, = err.splitlines()
    assert "moxi tracker place remove station" in line
    with store.reading() as conn:
        assert "station" in store.read_places(conn)


def test_a_person_can_remove_a_place_at_once(seeded, monkeypatch, capsys):
    monkeypatch.setattr(terminal, "person", lambda: True)
    assert cli.main(["place", "remove", "station", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"removed": 1}
    with store.reading() as conn:
        assert not store.read_places(conn)
        assert len(store.read_reports(conn)) == 5


class Approvals:
    digest = None
    allowed = False
    used = False

    def ask_approval(self, module, question, digest, command):
        assert module == "tracker"
        assert command[:2] == ("moxi", "tracker")
        assert "Remove " in question
        self.question = question
        self.digest = digest
        return SimpleNamespace(outcome="asked", id="request-a")

    def use_approval(self, module, request, digest):
        assert module == "tracker" and request == "request-a"
        if self.used:
            return SimpleNamespace(outcome="refused", stopped="used")
        if not self.allowed:
            return SimpleNamespace(outcome="refused", stopped="asked")
        if digest != self.digest:
            return SimpleNamespace(outcome="refused", stopped="other-digest")
        self.used = True
        return SimpleNamespace(outcome="used")

    def end_approval(self, *args):
        pytest.fail("approval must stay open")

    def free_approval(self, *args):
        pytest.fail("approval must stay used")


@pytest.mark.parametrize("command", [
    ["report", "remove", "--all"],
    ["place", "remove", "station"],
])
def test_switched_on_agent_uses_an_exact_yes_once(seeded, monkeypatch, capsys, command):
    monkeypatch.setenv("MOXI_TRACKER_ACCESS", "on")
    api = Approvals()
    monkeypatch.setattr(modules, "load", lambda *args, **kwargs: SimpleNamespace(ok=True, api=api))
    assert cli.main(command) == 75
    assert "request-a" in capsys.readouterr().err
    approved = [*command, "--request", "request-a"]
    assert cli.main(approved) == 75
    capsys.readouterr()
    api.allowed = True
    other = (["report", "remove", "--sender", "sample-agent"] if command[0] == "report"
             else ["report", "remove", "--all"])
    assert cli.main([*other, "--request", "request-a"]) == 3
    _, = capsys.readouterr().err.splitlines()
    assert not api.used
    assert cli.main(approved) == 0
    assert api.used
    assert cli.main(approved) == 3
    _, = capsys.readouterr().err.splitlines()


def test_a_new_matching_report_requires_a_new_approval(seeded, monkeypatch, capsys):
    monkeypatch.setenv("MOXI_TRACKER_ACCESS", "on")
    api = Approvals()
    monkeypatch.setattr(modules, "load", lambda *args, **kwargs: SimpleNamespace(ok=True, api=api))
    assert cli.main(["report", "remove", "--all"]) == 75
    capsys.readouterr()
    store.add_reports([reports.Report(50)], sender="by hand", arrived=100, keep_days=0)
    api.allowed = True
    assert cli.main(["report", "remove", "--all", "--request", "request-a"]) == 3
    _, = capsys.readouterr().err.splitlines()
    assert not api.used
    with store.reading() as conn:
        assert len(store.read_reports(conn)) == 6
