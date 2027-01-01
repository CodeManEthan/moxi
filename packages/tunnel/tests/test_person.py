"""Who may say yes: the person at their own terminal, and any other run, through the
command line and the API; and the first line of every act, a question."""

from __future__ import annotations

import io
import json
import sys

import pytest

from fake_tailscale import HOST
from moxi.terminal import pasted_line
from moxi_tunnel import acts, api, cli, confirm as warn, record
from moxi_tunnel.errors import Refused

GATEWAY = f"https://{HOST}:8461/"


def run(capsys, *argv) -> tuple[int, str, str]:
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


class Tty:
    """A terminal on stdin that answers `answer` once."""

    def __init__(self, answer: str):
        self.answer = answer
        self.read = 0

    def isatty(self):
        return True

    def readline(self):
        self.read += 1
        return self.answer


@pytest.fixture
def other(person):
    """A run that isn't the person's own."""
    person["answer"] = False
    return person


def the_command(*words: str) -> str:
    return "run at your own terminal: " + pasted_line(["moxi", "tunnel", *words])


# -- the person at their own terminal ---------------------------------------------------------

@pytest.mark.parametrize("answer, code", [("y\n", 0), ("n\n", 3)])
def test_the_person_is_asked_once_and_their_answer_holds(alpha, tailscale, capsys,
                                                        monkeypatch, answer, code):
    tty = Tty(answer)
    monkeypatch.setattr(sys, "stdin", tty)
    got, out, err = run(capsys, "add", "alpha/gateway")
    assert got == code and tty.read == 1 and out.count("[y/N]") == 1
    assert out.splitlines()[0] == warn.add_question("alpha/gateway", GATEWAY, "tailnet")
    assert warn.PAIR_LINE in out
    assert bool(tailscale.changes()) is (code == 0)
    if code:
        assert "not confirmed" in err and "--yes" not in err


def test_the_persons_yes_skips_the_question_on_every_verb(alpha, tailscale, capsys):
    code, out, _ = run(capsys, "add", "alpha/gateway", "--yes")
    assert code == 0 and "[y/N]" not in out
    tailscale.set_serve({})
    code, out, _ = run(capsys, "repair", "--yes")
    assert code == 0 and out.splitlines()[0] == warn.repair_question(1)
    code, out, _ = run(capsys, "remove", "alpha/gateway", "--yes")
    assert code == 0 and out.splitlines()[0] == warn.remove_question("alpha/gateway",
                                                                     GATEWAY)
    assert record.read().entries == {} and tailscale.serve["TCP"] == {}


def test_the_persons_no_to_a_remove_and_a_forget_leaves_the_address(alpha, tailscale, capsys,
                                                                   monkeypatch, yes):
    acts.add("alpha/gateway", ask=yes)
    before = tailscale.serve
    for argv in (["remove", "alpha/gateway"], ["remove", "alpha/gateway", "--forget"],
                 ["repair"]):
        monkeypatch.setattr(sys, "stdin", Tty("n\n"))
        if argv == ["repair"]:
            tailscale.set_serve({})
            before = tailscale.serve
        code, _, _ = run(capsys, *argv)
        assert code == 3 and tailscale.serve == before
        assert "alpha/gateway" in record.read().entries


# -- any other run ----------------------------------------------------------------------------

@pytest.mark.parametrize("argv", [
    ["add", "alpha/gateway"],
    ["add", "alpha/gateway", "--yes"],
    ["add", "alpha/gateway", "--port", "8470", "--yes", "--json"],
])
def test_another_runs_add_changes_nothing_and_names_the_persons_command(
        alpha, tailscale, capsys, monkeypatch, other, argv):
    monkeypatch.setattr(sys, "stdin", Tty("y\n"))
    code, out, err = run(capsys, *argv)
    assert code == 3 and tailscale.changes() == []
    assert not record.read().entries
    want = [w for w in argv if w not in ("--yes", "--json")]
    if "--json" in argv:
        assert json.loads(out)["fix"] == the_command(*want)
        assert err.splitlines()[0].startswith("Open alpha/gateway on your own devices?")
    else:
        assert the_command(*want) in err and "--yes" not in err and "[y/N]" not in out
        assert out.splitlines()[0] == warn.add_question("alpha/gateway", GATEWAY, "tailnet")


def test_another_runs_remove_forget_and_repair_change_nothing(alpha, tailscale, capsys, yes,
                                                              other):
    acts.add("alpha/gateway", ask=yes)
    entries = record.read().entries
    serve = tailscale.serve
    for argv in (["remove", "alpha/gateway", "--yes"],
                 ["remove", "alpha/gateway", "--forget", "--yes"]):
        code, out, err = run(capsys, *argv)
        assert code == 3 and the_command(*argv[:-1]) in err
        assert record.read().entries == entries and tailscale.serve == serve
    assert out.splitlines()[0] == warn.forget_question("alpha/gateway")
    tailscale.set_serve({})
    done = len(tailscale.changes())
    code, out, err = run(capsys, "repair", "--yes")
    assert code == 3 and the_command("repair") in err
    assert len(tailscale.changes()) == done
    assert acts.check()[0].check == "missing"


def test_an_add_already_on_needs_nobody(alpha, tailscale, capsys, yes, other):
    acts.add("alpha/gateway", ask=yes)
    code, out, _ = run(capsys, "add", "alpha/gateway", "--yes")
    assert code == 0 and "is already on" in out and other["asked"] == 0


def test_a_refusal_before_the_question_asks_nobody(alpha, tailscale, capsys, other):
    code, _, err = run(capsys, "remove", "alpha/gateway", "--yes")
    assert code == 3 and "has no address" in err and other["asked"] == 0


# -- the API ----------------------------------------------------------------------------------

def test_api_add_is_the_persons_alone(alpha, tailscale, yes, other):
    with pytest.raises(Refused) as caught:
        api.add("alpha", "gateway", port=8470, confirm=yes)
    assert caught.value.exit_code == 3 and caught.value.fix == the_command(
        "add", "alpha/gateway", "--port", "8470")
    assert yes.asked == [] and tailscale.changes() == []


def test_api_add_asks_the_person_as_before(alpha, tailscale, yes):
    got = api.add("alpha", "gateway", confirm=yes)
    assert got.url == GATEWAY and yes.asked[0][0].startswith("Open alpha/gateway")


def test_api_remove_forget_is_the_persons_alone_and_remove_is_anyones(alpha, tailscale, yes,
                                                                     person):
    acts.add("alpha/gateway", ask=yes)
    person["answer"] = False
    with pytest.raises(Refused) as caught:
        api.remove("alpha", "gateway", forget=True, confirm=yes)
    assert caught.value.fix == the_command("remove", "alpha/gateway", "--forget")
    assert "alpha/gateway" in record.read().entries and len(yes.asked) == 1
    api.remove("alpha", "gateway", confirm=yes)
    assert record.read().entries == {} and tailscale.serve["TCP"] == {}
    assert yes.asked[-1][0] == warn.remove_question("alpha/gateway", GATEWAY)


# -- the first lines --------------------------------------------------------------------------

def test_every_act_starts_with_a_question(alpha, tailscale, yes):
    acts.add("alpha/connector", ask=yes)
    assert yes.asked[-1][0] == warn.add_question("alpha/connector", f"https://{HOST}/",
                                                 "internet")
    assert yes.asked[-1][0].startswith("Open alpha/connector to the whole internet?")
    acts.remove("alpha/connector", ask=yes, forget=True)
    assert yes.asked[-1][0] == ("Leave the address of alpha/connector on and let Moxi "
                                "forget it? After a yes it stays open, and Moxi no longer "
                                "shows it or takes it off.")
    acts.add("alpha/gateway", ask=yes)
    assert yes.asked[-1][0] == (f"Open alpha/gateway on your own devices? A yes gives it "
                                f"the address {GATEWAY}.")
    tailscale.set_serve({})
    acts.repair(ask=yes)
    assert yes.asked[-1][0] == "Put 1 address right? A yes changes only what is listed here."
    acts.remove("alpha/gateway", ask=yes)
    assert yes.asked[-1][0] == (f"Take away the address of alpha/gateway? After a yes, "
                                f"{GATEWAY} stops working.")
    assert all(lines[0].split("?")[0] and "?" in lines[0] for lines in yes.asked)


def test_the_questions_words(alpha):
    assert warn.switch_question("ui/gateway", "tailscale", "cloudflare") == (
        "Move ui/gateway from Tailscale to Cloudflare? A yes ends its old address and gives "
        "it a new one.")
    assert warn.repair_question(2) == ("Put 2 addresses right? A yes changes only what is "
                                       "listed here.")
    assert warn.remove_question("a/b", None).startswith("Take away the address of a/b?")


def test_no_terminal_for_the_person_names_no_yes(alpha, tailscale, capsys, monkeypatch):
    # Not the null device: on Windows `NUL` is a character device, which reads as a
    # terminal.
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    code, _, err = run(capsys, "add", "alpha/gateway")
    assert code == 3 and "no terminal" in err and "--yes" not in err
    assert tailscale.changes() == []
