"""The usage_cli row: off by default, a level each launch resolves as any row does, stamped
under usage's name on every composer's launch (a plain harness's too) where the installed
usage offers it, scrubbed from a launch made inside a session, and copied by a fork."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import catalog, compose, presets
from moxi_launcher.catalog import CatalogError, Refused
from moxi_launcher.compose import Context, acp, claude, codex, common, opencode, pi
from moxi_launcher.presets import Request

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
CLI_ENV = "MOXI_USAGE_CLI"


def nothing(_module: str) -> bool:
    return False


def stand_in(monkeypatch, *, cli: bool = True) -> None:
    """usage as `modules.load` gives it: at interface 16 a stand-in exporting `CLI_ENV`
    (or, with `cli` False, a usage that lacks interface 16); any other load as it is."""
    real = modules.load

    def load(name, **kw):
        if name == "usage" and kw.get("interface") == catalog.CLI_USAGE_INTERFACE:
            if cli:
                return SimpleNamespace(ok=True, api=SimpleNamespace(CLI_ENV=CLI_ENV))
            return SimpleNamespace(ok=False, api=None)
        return real(name, **kw)

    monkeypatch.setattr(modules, "load", load)


@pytest.fixture
def usage16(monkeypatch):
    stand_in(monkeypatch)


def write(text: str) -> Path:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


def resolve(text: str = "", **request):
    found = presets.read(write(text))
    request.setdefault("cwd", "/work")
    return presets.resolve(Request(**request), presets=found, available=nothing)


def ctx(**fields) -> Context:
    base = {"request_id": "r1", "session_id": SID, "actor": "ann",
            "runs_dir": "/state/runs", "moxi": "moxi"}
    return Context(**{**base, **fields})


# -- the row -------------------------------------------------------------------------------


def test_the_row_is_an_enum_off_by_default_needing_nothing_and_copied_by_a_fork():
    row = catalog.launcher()[catalog.USAGE_CLI]
    assert row.values == ("off", "own", "all") and row.default == "off"
    assert row.required == () and row.fork == "copy"
    assert (row.group, row.sub, row.label) == ("access", "Usage commands", "Usage commands")
    assert resolve().values[catalog.USAGE_CLI] == "off"


def test_a_value_outside_the_three_is_refused_with_the_values_named():
    with pytest.raises((CatalogError, Refused)) as caught:
        catalog.parse(["--usage-cli", "some"], "claude", available=nothing)
    assert all(level in str(caught.value) for level in ("off", "own", "all"))
    problems = presets.check(write('[seat.a]\nusage_cli = "some"\n'), available=nothing)
    found = [p for p in problems if p.key == catalog.USAGE_CLI]
    assert found and found[0].code == "bad-value"
    assert found[0].hint == "set it to one of 'off', 'own', 'all'"
    # At launch, a preset's value is refused as presets check refuses it.
    with pytest.raises((CatalogError, Refused)) as launched:
        resolve('[seat.a]\nusage_cli = "some"\n', seat="a")
    assert all(level in f"{launched.value} {getattr(launched.value, 'hint', '')}"
               for level in ("off", "own", "all"))


def test_defaults_set_it_a_preset_over_defaults_and_a_typed_value_over_the_preset():
    text = '[defaults]\nusage_cli = "own"\n\n[seat.a]\nharness = "claude"\n'
    assert resolve(text).values[catalog.USAGE_CLI] == "own"
    assert resolve(text, seat="a").values[catalog.USAGE_CLI] == "own"
    text += 'usage_cli = "all"\n'
    assert resolve(text, seat="a").values[catalog.USAGE_CLI] == "all"
    typed = resolve(text, seat="a", typed={catalog.USAGE_CLI: "off"})
    assert typed.values[catalog.USAGE_CLI] == "off"
    parsed = catalog.parse(["--usage-cli", "own"], "claude", available=nothing)
    assert parsed.values[catalog.USAGE_CLI] == "own"


# -- the stamp -----------------------------------------------------------------------------


@pytest.mark.parametrize("level", ["off", "own", "all"])
def test_the_option_stamps_carry_the_level_off_included(usage16, level):
    assert common.option_stamps({catalog.USAGE_CLI: level}) == {CLI_ENV: level}


def test_a_launch_holding_no_value_is_stamped_off(usage16):
    assert common.option_stamps({}) == {CLI_ENV: "off"}


def test_a_usage_without_interface_16_gets_no_stamp(monkeypatch):
    stand_in(monkeypatch, cli=False)
    assert CLI_ENV not in common.option_stamps({catalog.USAGE_CLI: "all"})
    got = claude.compose({"harness": "claude", "cwd": "/work", catalog.USAGE_CLI: "own"},
                         ctx())
    assert CLI_ENV not in got.env


@pytest.mark.parametrize("level", ["off", "own"])
def test_a_claude_launch_is_stamped(usage16, level):
    got = claude.compose({"harness": "claude", "cwd": "/work", catalog.USAGE_CLI: level},
                         ctx())
    assert got.env[CLI_ENV] == level
    # The recorded values keep the row, so a replay stamps it again.
    assert got.values[catalog.USAGE_CLI] == level


def test_a_claude_resume_and_relaunch_are_stamped_again(usage16):
    for fields in ({"resume": True}, {"relaunched": True}):
        got = claude.compose({"harness": "claude", "cwd": "/work",
                              catalog.USAGE_CLI: "own"}, ctx(**fields))
        assert got.env[CLI_ENV] == "own"


@pytest.mark.parametrize("level", ["off", "all"])
def test_a_codex_launch_is_stamped(usage16, level):
    got = codex.compose({"harness": "codex", "cwd": "/work", catalog.USAGE_CLI: level},
                        ctx(session_id=None))
    assert got.env[CLI_ENV] == level


@pytest.mark.parametrize("level", ["off", "own"])
def test_an_opencode_launch_is_stamped(usage16, tmp_path, level):
    got = opencode.compose({"harness": "opencode", "cwd": str(tmp_path),
                            "target": "terminal", catalog.USAGE_CLI: level},
                           ctx(session_id=None, skills_dir="/state/skills"))
    assert got.env[CLI_ENV] == level


@pytest.mark.parametrize("level", ["off", "all"])
def test_a_pi_launch_is_stamped(usage16, level):
    got = pi.compose({"harness": "pi", "cwd": "/work", catalog.USAGE_CLI: level},
                     ctx(modules=frozenset({"turns"})))
    assert got.env[CLI_ENV] == level


@pytest.mark.parametrize("level", ["off", "own"])
def test_an_acp_host_launch_is_stamped(usage16, level):
    values = {"harness": "claude", "cwd": "/work", "target": "acp",
              catalog.USAGE_CLI: level}
    got = acp.compose(values, ctx(session_id=None, acp_host="/env/bin/moxi-turns-acp-host"))
    assert got.mode == "acp" and got.env[CLI_ENV] == level


@pytest.mark.parametrize("level", ["off", "all"])
def test_a_plain_harness_launch_is_stamped(usage16, tmp_path, level):
    resolved = resolve(typed={"harness": "grok", "target": "terminal",
                              catalog.USAGE_CLI: level}, cwd=str(tmp_path))
    got = compose.compose(resolved.values, ctx(session_id=None, mode=resolved.mode,
                                               chosen=frozenset(resolved.chosen)))
    assert got.mode != "acp" and got.env[CLI_ENV] == level


def test_a_plain_grok_launch_takes_all_and_is_stamped(usage16, tmp_path):
    text = '[seat.g]\nharness = "grok"\nusage_cli = "all"\n'
    resolved = resolve(text, seat="g", typed={"target": "terminal"}, cwd=str(tmp_path))
    assert catalog.USAGE_CLI in catalog.offered("grok", nothing)
    assert resolved.values[catalog.USAGE_CLI] == "all"
    got = compose.compose(resolved.values, ctx(session_id=None, mode=resolved.mode,
                                               chosen=frozenset(resolved.chosen)))
    assert got.harness == "grok" and got.env[CLI_ENV] == "all"


# -- the scrub -----------------------------------------------------------------------------


CALLER = {"PATH": "/usr/bin", CLI_ENV: "all", "MOXI_LAUNCHER_REQUEST": "parent"}


def test_the_name_is_a_session_stamp_of_the_launcher():
    assert CLI_ENV in modules.load("launcher").session_env


def test_a_launch_inside_a_session_takes_its_own_level_not_its_parents(usage16):
    got = claude.compose({"harness": "claude", "cwd": "/work", catalog.USAGE_CLI: "off"},
                         ctx())
    env = common.child_env(CALLER, got, modules.session_env(), is_windows=False)
    assert env[CLI_ENV] == "off" and env["MOXI_LAUNCHER_REQUEST"] == "r1"


def test_a_launch_inside_a_session_without_usage_installed_takes_no_level(monkeypatch):
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None, state="absent", session_env={})
        if name == "usage" else real(name, **kw)))
    got = claude.compose({"harness": "claude", "cwd": "/work", catalog.USAGE_CLI: "own"},
                         ctx())
    assert CLI_ENV not in got.env
    assert CLI_ENV not in common.scrub(CALLER, modules.session_env(), is_windows=False)
    env = common.child_env(CALLER, got, modules.session_env(), is_windows=False)
    assert CLI_ENV not in env


# -- the fork ------------------------------------------------------------------------------


@pytest.mark.parametrize("level", ["off", "own", "all"])
def test_a_fork_copies_its_parents_level(usage16, level):
    got = catalog.forked("claude", {"harness": "claude", "cwd": "/work",
                                    catalog.USAGE_CLI: level})
    assert got[catalog.USAGE_CLI] == level
    assert common.option_stamps(got)[CLI_ENV] == level


# -- with the real usage -------------------------------------------------------------------


def real_usage():
    """usage's API at the interface the stamp asks for, with no stand-in; the test is
    skipped where that usage is not installed."""
    found = modules.load("usage", interface=catalog.CLI_USAGE_INTERFACE)
    if not found.ok or found.api is None:
        pytest.skip("usage with interface 16 is not installed here")
    return found.api


def test_the_real_usage_offers_the_interface_asked_for_with_the_stamps_name():
    usage = real_usage()
    assert catalog.CLI_USAGE_INTERFACE == 16
    assert usage.CLI_ENV == CLI_ENV


def test_the_real_usage_stamps_a_launch_holding_no_value_off():
    usage = real_usage()
    assert common.option_stamps({})[usage.CLI_ENV] == usage.CLI_OFF == "off"


@pytest.mark.parametrize("level", ["off", "own", "all"])
def test_the_real_usage_stamps_each_level(level):
    usage = real_usage()
    assert common.option_stamps({catalog.USAGE_CLI: level})[usage.CLI_ENV] == level


def test_the_rows_values_are_the_real_usages_words():
    usage = real_usage()
    row = catalog.launcher()[catalog.USAGE_CLI]
    assert row.values == (usage.CLI_OFF, usage.CLI_OWN, usage.CLI_ALL)
    assert row.default == usage.CLI_OFF


def test_the_real_usages_stamp_is_a_session_stamp_of_the_launcher():
    from moxi_launcher import module

    usage = real_usage()
    assert usage.CLI_ENV in module.SESSION_ENV
