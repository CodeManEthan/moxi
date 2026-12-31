"""A run that isn't the person's asks them through the launcher's shared approval, and acts
with `--request ID` once they said yes to that exact act: each state the launcher gives."""

from __future__ import annotations

import contextlib
import json

import pytest

from fake_launcher import FakeLauncher
from fake_tailscale import HOST
from moxi.terminal import pasted_line
from moxi_tunnel import acts, asking, cli, confirm as warn, locks, record

GATEWAY = f"https://{HOST}:8461/"


def run(capsys, *argv) -> tuple[int, str, str]:
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


@pytest.fixture
def door(person, launcher):
    """A run that isn't the person's, with a launcher to ask through."""
    person["answer"] = False
    launcher["api"] = FakeLauncher()
    return launcher["api"]


def the_command(*words: str) -> str:
    return pasted_line(["moxi", "tunnel", *words])


def ask(capsys, door, *argv) -> str:
    """Run `argv` with `--yes` as another run, which only makes a request, and give its id."""
    code, out, err = run(capsys, *argv, "--yes")
    assert code == 75, err
    rid = list(door.requests)[-1]
    assert f"request {rid} asks the person" in err
    assert the_command(*argv, "--request", rid) in err
    return rid


# -- asking -------------------------------------------------------------------------------

@pytest.mark.parametrize("argv, first", [
    (["add", "alpha/gateway"], warn.add_question("alpha/gateway", GATEWAY, "tailnet")),
    (["remove", "alpha/connector"], warn.remove_question("alpha/connector",
                                                         f"https://{HOST}/")),
    (["remove", "alpha/connector", "--forget"], warn.forget_question("alpha/connector")),
    (["repair"], warn.repair_question(1)),
])
def test_each_verb_asks_with_the_exact_lines_a_question_first(alpha, tailscale, capsys, yes,
                                                             door, argv, first):
    acts.add("alpha/connector", ask=yes)
    if argv == ["repair"]:
        tailscale.set_serve({})
    serve, entries = tailscale.serve, record.read().entries
    changes = len(tailscale.changes())
    rid = ask(capsys, door, *argv)
    row = door.requests[rid]
    lines = row["words"].split("\n")
    assert lines[0] == first and lines[0].endswith((".", "here."))
    assert row["command"] == tuple(["moxi", "tunnel", *argv])
    assert row["digest"] == asking.digest(row["command"], row["words"])
    assert tailscale.serve == serve and record.read().entries == entries
    assert len(tailscale.changes()) == changes


def test_the_words_are_the_lines_the_person_sees(alpha, tailscale, capsys, door, person):
    rid = ask(capsys, door, "add", "alpha/gateway")
    words = door.requests[rid]["words"]
    person["answer"] = True
    code, out, _ = run(capsys, "add", "alpha/gateway", "--yes")
    assert code == 0 and out.startswith(words + "\n")


def test_the_waiting_json_answer_carries_the_request(alpha, tailscale, capsys, door):
    code, out, err = run(capsys, "add", "alpha/gateway", "--yes", "--json")
    got = json.loads(out)
    assert code == 75 and got["request"] == "r1" and set(got) == {"error", "fix", "request"}
    assert "--request r1" in got["fix"] and err.startswith("Open alpha/gateway")


def test_asking_again_gives_the_same_request_back(alpha, tailscale, capsys, door):
    assert ask(capsys, door, "add", "alpha/gateway") == "r1"
    assert ask(capsys, door, "add", "alpha/gateway") == "r1"
    assert list(door.requests) == ["r1"]


def test_another_target_or_option_is_another_request(alpha, tailscale, capsys, door):
    first = ask(capsys, door, "add", "alpha/gateway")
    second = ask(capsys, door, "add", "alpha/gateway", "--port", "8470")
    assert first != second
    assert door.requests[first]["digest"] != door.requests[second]["digest"]


# -- when no request can be made ----------------------------------------------------------

def _no_request(capsys, argv=("add", "alpha/gateway")) -> str:
    code, _, err = run(capsys, *argv, "--yes")
    assert code == 3 and "run at your own terminal: " + the_command(*argv) in err
    return err


def test_no_launcher_names_the_persons_command(alpha, tailscale, capsys, person, launcher):
    person["answer"] = False
    err = _no_request(capsys)
    assert "no launcher at interface 12" in err and tailscale.changes() == []


def test_words_longer_than_the_launcher_takes_ask_nothing(alpha, tailscale, capsys, door):
    door.limit = 20
    err = _no_request(capsys)
    assert "the launcher takes 20" in err
    assert door.named("ask") == [] and tailscale.changes() == []


def test_nobody_reached_ends_the_request(alpha, tailscale, capsys, door):
    door.door = "untold"
    err = _no_request(capsys)
    assert "comms is not installed" in err
    assert [c[2] for c in door.named("end")] == ["r1"] and door.requests["r1"]["state"] == "ended"
    assert tailscale.changes() == []


def test_no_door_with_no_row_ends_nothing(alpha, tailscale, capsys, door):
    door.door = "none"
    assert "no door is set up" in _no_request(capsys)
    assert door.named("end") == []


def test_a_request_another_call_is_sending_is_left_alone(alpha, tailscale, capsys, door):
    door.door = "sending"
    code, out, err = run(capsys, "add", "alpha/gateway", "--yes", "--json")
    assert code == 75 and "request" not in json.loads(out)
    assert door.named("end") == [] and tailscale.changes() == []


def test_a_launcher_that_fails_names_the_persons_command(alpha, tailscale, capsys, door):
    door.door = RuntimeError("the store is locked")
    assert "the store is locked" in _no_request(capsys)


# -- after the yes ------------------------------------------------------------------------

def test_a_yes_acts_once(alpha, tailscale, capsys, door):
    rid = ask(capsys, door, "add", "alpha/gateway")
    door.answer(rid, "allowed")
    code, out, _ = run(capsys, "add", "alpha/gateway", "--request", rid)
    assert code == 0 and GATEWAY in out
    assert record.read().entries["alpha/gateway"].state == "on"
    assert door.requests[rid]["state"] == "used" and len(door.named("use")) == 1
    code, out, _ = run(capsys, "add", "alpha/gateway", "--request", rid)
    assert code == 0 and "is already on" in out and len(door.named("use")) == 1


@pytest.mark.parametrize("argv", [["remove", "alpha/gateway"],
                                  ["remove", "alpha/gateway", "--forget"]])
def test_a_yes_to_a_remove_and_a_forget(alpha, tailscale, capsys, yes, door, argv):
    acts.add("alpha/gateway", ask=yes)
    rid = ask(capsys, door, *argv)
    door.answer(rid, "allowed")
    assert run(capsys, *argv, "--request", rid)[0] == 0
    assert record.read().entries == {}
    assert bool(tailscale.serve["TCP"]) is ("--forget" in argv)


def test_a_yes_to_a_repair(alpha, tailscale, capsys, yes, door):
    acts.add("alpha/gateway", ask=yes)
    tailscale.set_serve({})
    rid = ask(capsys, door, "repair")
    door.answer(rid, "allowed")
    assert run(capsys, "repair", "--request", rid)[0] == 0
    assert acts.check()[0].check == "ok"


@pytest.mark.parametrize("state, code, said", [
    ("asked", 75, "has no answer yet"),
    ("untold", 75, "has no answer yet"),
    ("refused", 3, "the person said no"),
    ("expired", 3, "not answered in time"),
    ("ended", 3, "it was ended"),
    ("used", 3, "used already"),
])
def test_each_state_the_launcher_gives(alpha, tailscale, capsys, door, state, code, said):
    rid = ask(capsys, door, "add", "alpha/gateway")
    door.answer(rid, state)
    got, out, err = run(capsys, "add", "alpha/gateway", "--request", rid, "--json")
    answer = json.loads(out)
    assert got == code and said in answer["error"]
    assert ("request" in answer) is (code == 75)
    assert tailscale.changes() == [] and door.named("use") == []


def test_an_unknown_request_is_refused(alpha, tailscale, capsys, door):
    code, _, err = run(capsys, "add", "alpha/gateway", "--request", "r9")
    assert code == 3 and "no request of tunnel's" in err and tailscale.changes() == []


def test_a_yes_for_another_target_is_refused(alpha, tailscale, capsys, door):
    rid = ask(capsys, door, "add", "alpha/gateway")
    door.answer(rid, "allowed")
    code, _, err = run(capsys, "add", "alpha/connector", "--request", rid)
    assert code == 3 and "has changed since the person said yes" in err
    assert tailscale.changes() == [] and door.requests[rid]["state"] == "allowed"


def test_a_plan_changed_before_the_locks_is_refused(alpha, tailscale, capsys, door,
                                                   config_file):
    rid = ask(capsys, door, "add", "alpha/gateway")
    door.answer(rid, "allowed")
    config_file("alpha", "port = 8500\n")
    code, _, err = run(capsys, "add", "alpha/gateway", "--request", rid)
    assert code == 3 and "has changed since" in err and "ask again" in err
    assert tailscale.changes() == [] and door.named("use") == []


def test_a_plan_changed_under_the_locks_is_refused(alpha, tailscale, capsys, door,
                                                  config_file, monkeypatch):
    rid = ask(capsys, door, "add", "alpha/gateway")
    door.answer(rid, "allowed")
    held = locks.held

    @contextlib.contextmanager
    def changing(**kw):
        config_file("alpha", "port = 8500\n")
        with held(**kw):
            yield

    monkeypatch.setattr(acts.locks, "held", changing)
    code, _, err = run(capsys, "add", "alpha/gateway", "--request", rid)
    assert code == 3 and "has changed since" in err
    assert tailscale.changes() == [] and door.named("use") == []
    assert door.requests[rid]["state"] == "allowed"


def test_an_act_refused_before_it_changed_anything_gives_the_yes_back(
        alpha, tailscale, capsys, door, monkeypatch):
    rid = ask(capsys, door, "add", "alpha/gateway")
    door.answer(rid, "allowed")
    real = acts._do_add

    def refusing(plan, act):
        raise acts.Refused("the port was taken meanwhile")

    monkeypatch.setattr(acts, "_do_add", refusing)
    code, _, err = run(capsys, "add", "alpha/gateway", "--request", rid)
    assert code == 3 and "taken meanwhile" in err
    assert [c[2] for c in door.named("free")] == [rid] and door.requests[rid]["state"] == "allowed"
    monkeypatch.setattr(acts, "_do_add", real)
    assert run(capsys, "add", "alpha/gateway", "--request", rid)[0] == 0
    assert door.requests[rid]["state"] == "used"


def test_an_act_that_failed_after_a_change_keeps_the_yes_used(alpha, tailscale, capsys, door):
    rid = ask(capsys, door, "add", "alpha/gateway")
    door.answer(rid, "allowed")
    tailscale.fail("apply", "error: tailscaled says no\n")
    code, _, err = run(capsys, "add", "alpha/gateway", "--request", rid)
    assert code == 1 and "tailscaled says no" in err
    assert door.named("free") == [] and door.requests[rid]["state"] == "used"


def test_the_person_with_a_request_uses_it_too(alpha, tailscale, capsys, door, person):
    rid = ask(capsys, door, "add", "alpha/gateway")
    door.answer(rid, "allowed")
    person["answer"] = True
    assert run(capsys, "add", "alpha/gateway", "--request", rid)[0] == 0
    assert door.requests[rid]["state"] == "used"


def test_a_request_with_no_launcher_to_read_it(alpha, tailscale, capsys, person, launcher):
    person["answer"] = False
    code, _, err = run(capsys, "add", "alpha/gateway", "--request", "r1")
    assert code == 3 and "can't be read" in err and the_command("add", "alpha/gateway") in err
