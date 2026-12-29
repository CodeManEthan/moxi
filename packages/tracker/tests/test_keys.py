"""Only the person, or a switched-on agent after a yes, changes the door's keys."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from moxi import modules, terminal
from moxi_tracker import cli, keys, store

_KEY = "test-door-key-value"


def stored_keys():
    with store.reading() as conn:
        return {key.name: key.gives for key in keys.read_keys(conn)}


def keys_for_door():
    with store.reading() as conn:
        return keys.read_hashes(conn)


def test_the_person_adds_lists_and_removes_keys(monkeypatch, capsys):
    monkeypatch.setattr(terminal, "person", lambda: True)
    assert cli.main(["key", "list"]) == 0
    assert capsys.readouterr().out == "No keys\n"
    assert not store.store_path().exists()

    assert cli.main(["key", "add", "phone", "--gives", "driving,place"]) == 0
    out = capsys.readouterr().out
    key = next(line for line in out.splitlines() if line.startswith("Key: ")).removeprefix("Key: ")
    assert len(key) >= 43
    assert stored_keys() == {"phone": ("place", "driving")}
    with store.reading() as conn:
        assert keys.read_hashes(conn) == {keys.digest(key): "phone"}
        assert key not in json.dumps(conn.execute("SELECT * FROM door_keys").fetchall())

    assert cli.main(["key", "add", "tablet", "--gives", "asleep", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["gives"] == ["asleep"]
    assert keys.digest(data["key"]) in keys_for_door()
    assert cli.main(["key", "list", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [(row["name"], row["gives"], row["last_report"]) for row in listed] == [
        ("phone", ["place", "driving"], None), ("tablet", ["asleep"], None)]
    assert all("key" not in row for row in listed)
    assert cli.main(["key", "list"]) == 0
    assert key not in capsys.readouterr().out

    assert cli.main(["key", "remove", "tablet"]) == 0
    assert capsys.readouterr().out == "Removed 1 key\n"
    assert cli.main(["key", "remove", "tablet"]) == 0
    assert capsys.readouterr().out == "Removed 0 keys\n"
    assert stored_keys() == {"phone": ("place", "driving")}


@pytest.mark.parametrize("argv, words", [
    (["key", "add", "phone"], "already exists"),
    (["key", "add", "watch"], "place comes from the key 'phone'"),
    (["key", "add", "watch", "--gives", "place,speed"], "--gives takes"),
    (["key", "add", "watch", "--gives", ""], "--gives takes"),
    (["key", "add", "by hand", "--gives", "asleep"], "give the key a name"),
])
def test_a_key_that_cannot_be_added_changes_nothing(monkeypatch, capsys, argv, words):
    monkeypatch.setattr(terminal, "person", lambda: True)
    assert cli.main(["key", "add", "phone", "--gives", "place"]) == 0
    capsys.readouterr()
    assert cli.main(argv) == 2
    out, err = capsys.readouterr()
    assert out == "" and words in err
    assert stored_keys() == {"phone": ("place",)}


def test_a_hand_opened_agent_lists_keys_and_changes_none(monkeypatch, capsys):
    monkeypatch.setattr(terminal, "person", lambda: True)
    assert cli.main(["key", "add", "phone"]) == 0
    monkeypatch.setattr(terminal, "person", lambda **kwargs: False)
    capsys.readouterr()
    assert cli.main(["key", "list"]) == 0
    assert "phone" in capsys.readouterr().out
    for argv in (["key", "add", "watch", "--gives", "asleep", "--take"], ["key", "claim", "phone"],
                 ["key", "remove", "phone"]):
        assert cli.main(argv) == 3
        out, err = capsys.readouterr()
        assert out == ""
        line, = err.splitlines()
        assert "run at your own terminal" in line
    assert stored_keys() == {"phone": ("place", "driving", "asleep")}


def test_a_run_that_is_not_switched_on_is_refused_every_key_command(monkeypatch, capsys):
    monkeypatch.setenv("MOXI_TRACKER_ACCESS", "off")
    for argv in (["key", "list"], ["key", "add", "phone"], ["key", "claim", "phone"],
                 ["key", "remove", "phone"]):
        assert cli.main(argv) == 3
        out, err = capsys.readouterr()
        assert out == "" and len(err.splitlines()) == 1
    assert not store.store_path().exists()


class Approvals:
    digest = None
    allowed = False
    used = False

    def ask_approval(self, module, question, digest, command):
        assert module == "tracker" and command[:3] == ("moxi", "tracker", "key")
        self.question = question
        self.digest = digest
        return SimpleNamespace(outcome="asked", id="request-a")

    def use_approval(self, module, request, digest):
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


@pytest.mark.parametrize("json_flags", [[], ["--json"]])
def test_a_switched_on_agent_adds_a_key_after_a_yes_for_that_exact_change(
    monkeypatch, capsys, caplog, json_flags,
):
    monkeypatch.setenv("MOXI_TRACKER_ACCESS", "on")
    monkeypatch.setattr(terminal, "person", lambda: True)
    mint = Mock(return_value=_KEY)
    monkeypatch.setattr(keys.secrets, "token_urlsafe", mint)
    api = Approvals()
    monkeypatch.setattr(modules, "load", lambda *args, **kwargs: SimpleNamespace(ok=True, api=api))
    command = ["key", "add", "desk phone", "--gives", "place", *json_flags]
    assert cli.main(command) == 75
    out, err = capsys.readouterr()
    assert out == "" and "request-a" in err and _KEY not in err
    assert api.question.startswith("Add the Tracker door key 'desk phone' for place?")
    assert _KEY not in api.question
    assert stored_keys() == {}
    approved = [*command, "--request", "request-a"]
    assert cli.main(approved) == 75
    assert _KEY not in capsys.readouterr().err
    api.allowed = True
    assert cli.main(["key", "add", "desk phone", "--request", "request-a"]) == 3
    assert _KEY not in capsys.readouterr().err
    assert stored_keys() == {} and not api.used
    assert cli.main(approved) == 0
    out, err = capsys.readouterr()
    assert _KEY not in out and err == ""
    if json_flags:
        data = json.loads(out)
        assert "key" not in data
        out = data["message"]
    assert "your own terminal" in out
    assert "moxi tracker key claim 'desk phone'" in out
    assert cli.main(["key", "add", "watch", "--gives", "asleep", "--request", "request-a"]) == 3
    assert _KEY not in capsys.readouterr().err
    assert stored_keys() == {"desk phone": ("place",)}
    assert keys_for_door() == {}
    assert cli.main(["key", "claim", "desk phone"]) == 3
    out, err = capsys.readouterr()
    assert out == "" and "your own terminal" in err and _KEY not in err
    mint.assert_not_called()

    monkeypatch.delenv("MOXI_TRACKER_ACCESS")
    assert cli.main(["key", "claim", "desk phone"]) == 0
    out, err = capsys.readouterr()
    assert f"Key: {_KEY}" in out and err == ""
    assert keys_for_door() == {keys.digest(_KEY): "desk phone"}
    assert cli.main(["key", "claim", "desk phone"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "already shown" in err and _KEY not in err
    mint.assert_called_once_with(32)
    assert _KEY not in caplog.text


def test_a_yes_for_a_key_does_not_cover_keys_added_since(monkeypatch, capsys):
    monkeypatch.setenv("MOXI_TRACKER_ACCESS", "on")
    api = Approvals()
    monkeypatch.setattr(modules, "load", lambda *args, **kwargs: SimpleNamespace(ok=True, api=api))
    command = ["key", "add", "phone", "--gives", "place", "--take"]
    assert cli.main(command) == 75
    with store.changing() as conn:
        keys.KeyAdd("tablet", ("place",)).apply(conn)
    api.allowed = True
    assert cli.main([*command, "--request", "request-a"]) == 3
    assert not api.used
    assert stored_keys() == {"tablet": ("place",)}


def test_a_switched_on_agent_without_launcher_gets_the_persons_command(monkeypatch, capsys):
    monkeypatch.setenv("MOXI_TRACKER_ACCESS", "on")
    monkeypatch.setattr(modules, "load", lambda *args, **kwargs: modules.Found(
        name="launcher", state=modules.ABSENT))
    assert cli.main(["key", "add", "phone", "--gives", "asleep"]) == 3
    out, err = capsys.readouterr()
    assert out == ""
    line, = err.splitlines()
    assert "moxi tracker key add phone --gives asleep" in line
    assert stored_keys() == {}
