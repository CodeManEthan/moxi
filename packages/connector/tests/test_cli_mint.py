"""`moxi connector code --identity` and `moxi connector key`: what each prints, and how each
refusal exits, with the process's answers stood in."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from moxi import ipc
from moxi_connector import checks, cli, codes

KEY = codes.KEY_PREFIX + "k" * 43


@pytest.fixture
def asked(monkeypatch, config_file):
    """The switch on, one gate that lets this shell through, and the process stood in:
    `asked.answer(method, params)` answers (or raises); `asked.calls` lists the asks."""
    config_file("enabled = true\n")
    monkeypatch.setattr(cli, "_local_gates",
                        lambda: [("p0", SimpleNamespace(shell=lambda env: None))])
    state = SimpleNamespace(calls=[], answer=None)

    def ask(method, params):
        state.calls.append((method, params))
        return state.answer(method, params)

    monkeypatch.setattr(checks, "ask", ask)
    return state


def minted(method, params):
    if method == "mint_key":
        return {"key": KEY, "grant": "0a1b2c3d", "label": params.get("label"),
                "identity": params["identity"]}
    return {"code": "ABCD-EFGH", "expires": 0, "label": params.get("label"),
            "identity": params.get("identity")}


def refusing(code, message, data=None):
    def answer(method, params):
        raise ipc.RpcError(code, message, data)

    return answer


def test_a_code_naming_an_identity_says_what_the_sign_in_acts_as(asked, capsys):
    asked.answer = minted
    assert cli.main(["code", "--identity", "grok-bot"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "ABCD-EFGH"
    assert lines[2] == codes.USE_IT
    assert lines[3] == "This sign-in will act as grok-bot."
    assert asked.calls == [("mint_code", {"label": None, "identity": "grok-bot"})]


def test_a_code_naming_none_says_the_app_or_the_default_identity(asked, capsys):
    asked.answer = minted
    assert cli.main(["code", "--label", "phone"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[3] == cli.ACTS_AS_APP
    assert "chatgpt-app" in cli.ACTS_AS_APP and "default identity" in cli.ACTS_AS_APP
    assert asked.calls == [("mint_code", {"label": "phone"})]


@pytest.mark.parametrize("verb", ["code", "key"])
@pytest.mark.parametrize("name", ["Grok", "9bot", "a_b", "a" * 65, "grok bot"])
def test_a_name_that_isnt_an_identity_is_usage_and_asks_nothing(asked, capsys, verb, name):
    asked.answer = minted
    assert cli.main([verb, "--identity", name]) == 2
    assert codes.BAD_IDENTITY in capsys.readouterr().err
    assert asked.calls == []


@pytest.mark.parametrize("verb", ["code", "key"])
def test_an_identity_no_module_takes_is_refused_in_the_processs_words(asked, capsys, verb):
    asked.answer = refusing(codes.REFUSED, codes.NO_IDENTITY_TAKER, {"check": "identity"})
    assert cli.main([verb, "--identity", "grok-bot"]) == cli.NOPERM
    assert codes.NO_IDENTITY_TAKER in capsys.readouterr().err


def test_a_key_prints_once_with_its_two_lines(asked, capsys):
    asked.answer = minted
    assert cli.main(["key", "--label", "muse", "--identity", "muse"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        KEY, cli.KEY_GIVE, "This key will act as muse."]
    assert asked.calls == [("mint_key", {"label": "muse", "identity": "muse"})]


def test_a_key_without_an_identity_is_usage_and_asks_nothing(asked, capsys):
    asked.answer = minted
    assert cli.main(["key", "--label", "muse"]) == 2
    assert codes.KEY_NEEDS_IDENTITY in capsys.readouterr().err
    assert asked.calls == []


def test_a_key_with_no_address_is_refused_with_the_fix(asked, capsys):
    asked.answer = refusing(codes.REFUSED, codes.NO_ADDRESS, {"check": "address"})
    assert cli.main(["key", "--identity", "muse"]) == 3
    err = capsys.readouterr().err
    assert codes.NO_ADDRESS in err and "fix: moxi tunnel add connector/mcp" in err


def test_a_key_goes_through_the_shell_check_first(asked, monkeypatch, capsys):
    asked.answer = minted
    monkeypatch.setattr(cli, "_local_gates", lambda: [
        ("p0", SimpleNamespace(shell=lambda env: "Not from inside an agent session."))])
    assert cli.main(["key", "--identity", "muse"]) == cli.NOPERM
    assert "Not from inside an agent session." in capsys.readouterr().err
    assert asked.calls == []


def test_a_key_with_no_gate_or_with_the_switch_off_is_refused(asked, monkeypatch, config_file,
                                                              capsys):
    asked.answer = minted
    monkeypatch.setattr(cli, "_local_gates", list)
    assert cli.main(["key", "--identity", "muse"]) == cli.NOPERM
    assert codes.NO_GATE_TEXT in capsys.readouterr().err
    monkeypatch.setattr(cli, "_local_gates",
                        lambda: [("p0", SimpleNamespace(shell=lambda env: None))])
    config_file("enabled = false\n")
    assert cli.main(["key", "--identity", "muse"]) == 75
    assert "can't mint a key" in capsys.readouterr().err
    assert asked.calls == []


def test_a_key_the_process_cant_answer_is_tempfail(asked, capsys):
    def down(method, params):
        raise ipc.IpcError("no socket")

    asked.answer = down
    assert cli.main(["key", "--identity", "muse"]) == 75
    assert "so no key is minted" in capsys.readouterr().err


@pytest.mark.parametrize(("raised", "kind"), [
    (ipc.NotServing("nobody listens"), "cold"), (ipc.Timeout("no answer"), "late"),
    (ipc.NotRpc(b"HTTP/1.1 400", "not JSON-RPC"), "odd"),
    (ipc.IpcError("no socket"), "broken")])
@pytest.mark.parametrize("verb", [["code"], ["key", "--identity", "muse"]])
def test_a_mint_the_process_cant_answer_gives_the_doctors_fix(asked, capsys, raised, kind,
                                                              verb):
    def down(method, params):
        raise raised

    asked.answer = down
    assert cli.main(verb) == 75
    err = capsys.readouterr().err.splitlines()
    assert err[-1] == f"  fix: {checks.silence_row('process', '-', kind).fix}"


def test_the_help_names_the_app_not_claude():
    import io
    from contextlib import redirect_stdout

    for argv in (["--help"], ["code", "--help"], ["key", "--help"], ["grants", "--help"],
                 ["revoke", "--help"]):
        out = io.StringIO()
        with redirect_stdout(out):
            assert cli.main(argv) == 0
        text = out.getvalue()
        assert "the Claude apps" not in text and "page Claude" not in text
        assert "so Claude needs" not in text


def test_a_label_refusal_exits_3_in_the_processs_words(asked, capsys):
    asked.answer = refusing(codes.REFUSED, "Did you mean phone? Labels are compared exactly.",
                            {"check": "label"})
    assert cli.main(["code", "--label", "Phone"]) == 3
    assert "Did you mean phone?" in capsys.readouterr().err
    assert cli.main(["key", "--identity", "muse"]) == 3


def test_the_mint_prints_what_the_label_brings(asked, capsys):
    from moxi_connector import facilitate

    asked.answer = minted
    assert cli.main(["code"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == facilitate.NO_LABEL.format(
        what="sign-in")
    facilitate.Switches().turn("0a1b2c3d", on=True,
                               entry=facilitate.Entry("phone", "sign-in", "claude", None))
    assert cli.main(["code", "--label", "phone"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == facilitate.ON_FOR_SIGN_IN.format(
        label="phone", app="claude")
