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
from moxi_tunnel import tailscale as ts
from moxi_tunnel.errors import ReadError

GATEWAY = f"https://{HOST}:8461/"
#: The real `asking.launcher`, which the autouse `launcher` fixture stands in for in every
#: other test.
LOAD_LAUNCHER = asking.launcher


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


class Crash(BaseException):
    pass


def _replace_left_applying(tailscale, yes, monkeypatch) -> None:
    """A `--replace` of port 8461 stopped after its `applying` commit: the foreign config is
    still live and its copy pending, which `repair` finishes."""
    tailscale.foreign(8461, "http://127.0.0.1:3000")

    def hit(name):
        if name == "replace-applying":
            raise Crash

    monkeypatch.setattr(acts, "_step", hit)
    with pytest.raises(Crash):
        acts.add("alpha/gateway", replace_=True, ask=yes)
    monkeypatch.setattr(acts, "_step", lambda name: None)


def _fail_fresh_reads(monkeypatch, armed: dict) -> None:
    """Once `armed["pass"]` is a number, that many more fresh reads of the serve config
    answer and every one after them fails."""
    real = ts.Tailscale.serve_config

    def serve_config(self, *, fresh=False):
        if fresh and armed["pass"] is not None:
            if armed["pass"] == 0:
                raise ReadError("tailscale serve status timed out")
            armed["pass"] -= 1
        return real(self, fresh=fresh)

    monkeypatch.setattr(ts.Tailscale, "serve_config", serve_config)


def test_a_repair_that_failed_after_finishing_a_replace_keeps_the_yes_used(
        alpha, tailscale, capsys, yes, door, monkeypatch):
    _replace_left_applying(tailscale, yes, monkeypatch)
    rid = ask(capsys, door, "repair")
    door.answer(rid, "allowed")
    armed = {"pass": None}
    _fail_fresh_reads(monkeypatch, armed)
    real_remove_copy = ts.Tailscale.remove_copy

    def remove_copy(self, copy):
        real_remove_copy(self, copy)
        armed["pass"] = 1  # the settle's own read after it answers, repair's next fails

    monkeypatch.setattr(ts.Tailscale, "remove_copy", remove_copy)
    before = len(tailscale.changes())
    code, _, err = run(capsys, "repair", "--request", rid)
    assert code == 1 and "timed out" in err
    assert len(tailscale.changes()) > before and ts.parts(tailscale.serve, 8461) == {}
    assert door.named("free") == [] and door.requests[rid]["state"] == "used"


def test_a_repair_that_failed_before_any_change_gives_the_yes_back(
        alpha, tailscale, capsys, yes, door, monkeypatch):
    acts.add("alpha/gateway", ask=yes)
    tailscale.set_serve({})
    rid = ask(capsys, door, "repair")
    door.answer(rid, "allowed")
    armed = {"pass": None}
    _fail_fresh_reads(monkeypatch, armed)
    real_do_repair = acts._do_repair

    def do_repair(plan, act):
        armed["pass"] = 0  # its first read under the locks fails
        return real_do_repair(plan, act)

    monkeypatch.setattr(acts, "_do_repair", do_repair)
    before, made = record.read().entries, len(tailscale.changes())
    code, _, err = run(capsys, "repair", "--request", rid)
    assert code == 1 and "timed out" in err
    assert len(tailscale.changes()) == made and record.read().entries == before
    assert [c[2] for c in door.named("free")] == [rid]
    assert door.requests[rid]["state"] == "allowed"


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


# -- loading the launcher -----------------------------------------------------------------

def _stand_in_launcher(site, *, interfaces: set[int], calls=asking.CALLS) -> None:
    """A stand-in `launcher` module on the site, offering `interfaces` and an API module
    with `calls`, each a function that does nothing."""
    site.module("launcher", settings=None)
    site.write("moxi_launcher/module.py",
               "SUMMARY = 'A launcher made for a test.'\n"
               f"INTERFACES = frozenset({sorted(interfaces)!r})\n"
               "API = 'moxi_launcher.api'\n")
    site.write("moxi_launcher/api.py",
               "".join(f"def {name}(*args, **kwargs):\n    return None\n\n"
                       for name in calls))


def test_the_launcher_at_its_interface_with_every_call_is_asked(site):
    _stand_in_launcher(site, interfaces={11, 12})
    api, why = LOAD_LAUNCHER()
    assert why is None and api.__name__ == "moxi_launcher.api"
    assert all(callable(getattr(api, name)) for name in asking.CALLS)


def test_an_older_launcher_is_none_to_ask(site):
    _stand_in_launcher(site, interfaces={10, 11})
    assert LOAD_LAUNCHER() == (None, "no launcher at interface 12 is installed to ask the "
                                     "person through")


def test_a_launcher_that_lacks_a_call_is_none_to_ask(site):
    _stand_in_launcher(site, interfaces={12},
                       calls=[c for c in asking.CALLS if c != "use_approval"])
    assert LOAD_LAUNCHER() == (None, "no launcher at interface 12 is installed to ask the "
                                     "person through")


def test_a_launcher_whose_load_raises_is_none_to_ask(monkeypatch):
    import moxi.modules

    def load(name, *, interface=None):
        raise RuntimeError("its record\ncan't be read")

    monkeypatch.setattr(moxi.modules, "load", load)
    assert LOAD_LAUNCHER() == (None, "the launcher can't be loaded (its record can't be "
                                     "read)")


def test_an_unfenced_write_in_the_launchers_load_passes_through(monkeypatch):
    import moxi.modules
    from moxi.paths import UnfencedTest

    def load(name, *, interface=None):
        raise UnfencedTest("a write to a real place")

    monkeypatch.setattr(moxi.modules, "load", load)
    with pytest.raises(UnfencedTest):
        LOAD_LAUNCHER()
