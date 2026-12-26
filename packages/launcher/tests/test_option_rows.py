"""The launch option rows for acts on a launched session (keep-warm, recycle on expiry,
recycle at limit, the limit mark) and the catalog properties they need: several modules,
a condition on the system and harness, a value's own needs, and a row offered only with
another, each refused with its own words on every path that resolves a launch."""

from __future__ import annotations

import sys

import pytest

from moxi_launcher import catalog, presets
from moxi_launcher.catalog import CatalogError, NeedsModule


def everything(module: str) -> bool:
    return True


def without(*absent):
    return lambda module: module not in absent


@pytest.fixture
def readable(monkeypatch):
    monkeypatch.setattr(catalog, "slots_here", lambda: True)


def test_the_rows_their_values_and_needs():
    rows = catalog.launcher()
    assert rows["keep_warm"].values == ("off", "on") and rows["keep_warm"].default == "off"
    assert rows["recycle_on_expiry"].values == ("off", "clear", "compact")
    assert rows["recycle_at_limit"].values == ("off", "relaunch")
    assert list(rows["recycle_at_limit"].retired_values) == ["compact"]
    assert rows["limit_at"].retired and not rows["limit_at"].settable
    assert rows["keep_warm"].required == ("turns", "cache")
    assert rows["recycle_at_limit"].required == ("turns", "usage")
    assert rows["keep_warm"].key.needs == "turns"


def test_a_row_needing_two_modules_names_the_one_missing(readable):
    row = catalog.launcher()["keep_warm"]
    assert row.offered(everything, "claude")
    assert row.unoffered(without("cache"), "claude")[0] == "keep_warm needs cache"


def test_the_cache_rows_are_offered_for_claude_only(readable, monkeypatch):
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude",))
    assert "keep_warm" in catalog.offered("claude", everything)
    assert "keep_warm" not in catalog.offered("codex", everything)
    assert "recycle_on_expiry" not in catalog.offered("codex", everything)
    # compact at the limit needs no cache timer: offered for Codex too.
    assert "recycle_at_limit" in catalog.offered("codex", everything)
    why = catalog.launcher()["keep_warm"].unoffered(everything, "codex")[0]
    assert "cache times only claude sessions" in why


def test_the_cache_rows_are_offered_for_codex_once_cache_times_it(readable, monkeypatch):
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude", "opencode", "codex"))
    assert {"keep_warm", "recycle_on_expiry"} <= set(catalog.offered("codex", everything))


@pytest.mark.parametrize("windows", [False, True])
def test_the_cache_rows_are_offered_on_every_system(monkeypatch, windows):
    """cache's timer reads no session's environment for the launcher's asks, so the
    `cache-timer` condition holds for a Claude launch on native Windows as elsewhere."""
    if windows:
        catalog.cache_timed()  # cache is loaded before the system's name changes
        monkeypatch.setattr(sys, "platform", "win32")
    for name in ("keep_warm", "recycle_on_expiry"):
        assert catalog.launcher()[name].unoffered(everything, "claude") is None
    assert catalog.parse(["--recycle-on-expiry", "clear"], "claude",
                         available=everything)


def test_relaunch_at_limit_needs_slots_and_a_slot_launch(readable):
    values = {"recycle_at_limit": "relaunch", "target": "terminal"}
    with pytest.raises(NeedsModule, match="relaunch at limit needs slots and a slot launch"):
        catalog.refuse_values("claude", values, available=everything)
    catalog.refuse_values("claude", {**values, "target": "slot"}, available=everything)
    with pytest.raises(NeedsModule):
        catalog.refuse_values("claude", {**values, "target": "slot"},
                              available=without("slots"))


def test_relaunch_at_limit_is_refused_where_slots_cant_run(monkeypatch):
    monkeypatch.setattr(catalog, "slots_here", lambda: False)
    values = {"recycle_at_limit": "relaunch", "target": "slot"}
    with pytest.raises(NeedsModule, match="relaunch at limit"):
        catalog.refuse_values("claude", values, available=everything)
    catalog.refuse_values("claude", {**values, "recycle_at_limit": "off"},
                          available=everything)


def test_resolve_refuses_a_typed_value_that_breaks_a_rule(tmp_path, readable):
    request = presets.Request(typed={"recycle_at_limit": "relaunch"}, cwd=str(tmp_path))
    with pytest.raises(NeedsModule, match="relaunch at limit"):
        presets.resolve(request, available=everything)


def test_presets_check_refuses_a_preset_with_the_rules_words(tmp_path, readable):
    """Codex is a harness cache times, so its preset is taken; Pi isn't one."""
    path = tmp_path / "presets.toml"
    path.write_text('[seat.a]\nrecycle_at_limit = "relaunch"\n\n[seat.b]\n'
                    'harness = "pi"\nkeep_warm = "on"\n\n[seat.c]\n'
                    'harness = "codex"\ntarget = "headless"\nkeep_warm = "on"\n',
                    encoding="utf-8")
    found = {(p.where, p.key): p for p in presets.check(path, available=everything)}
    assert found["seat.a", "recycle_at_limit"].problem.startswith("relaunch at limit")
    refused = found["seat.b", "keep_warm"]
    assert "needs cache to time pi sessions, and cache times only claude" in refused.problem
    assert refused.code == "needs-module"
    assert ("seat.c", "keep_warm") not in found


@pytest.mark.parametrize("spec", [
    'condition = "nope"\n',
    'requires = ["turns", "turns"]\n',
    'offered_with = "nothing"\n',
    '[x.when.zz]\nrefused = "r"\nhint = "h"\n',
    '[x.when.a]\nrequires = "slots"\n',
    '[x.when.b]\nrefused = "r"\nhint = "h"\napplies_with = "y"\n',
])
def test_the_catalog_refuses_malformed_new_fields(spec):
    text = ('[x]\ntype = "enum"\ndefault = "a"\nvalues = ["a", "b"]\ndoc = "d"\n' + spec)
    with pytest.raises(CatalogError):
        catalog.parse_text(text, harness=catalog.LAUNCHER)


# -- the stamps and the grant -------------------------------------------------------------

from moxi_launcher.compose import common  # noqa: E402


@pytest.mark.parametrize(("values", "granted"), [
    ({}, ("exit",)),
    ({"recycle_on_expiry": "clear"}, ("exit", "clear")),
    ({"recycle_on_expiry": "compact"}, ("exit", "compact")),
    ({"recycle_at_limit": "relaunch"}, ("exit",)),
    ({"recycle_at_limit": "relaunch", "recycle_on_expiry": "clear"}, ("exit", "clear")),
    ({"recycle_at_limit": "relaunch", "recycle_on_expiry": "compact"},
     ("exit", "compact")),
    ({"recycle_at_limit": "off", "recycle_on_expiry": "off"}, ("exit",)),
])
def test_the_grant_follows_recycle_on_expiry_alone(values, granted):
    assert common.commands(values) == granted


def test_the_option_stamps():
    assert common.option_stamps({"keep_warm": "off", "recycle_on_expiry": "off",
                                 "recycle_at_limit": "off"}) == {"MOXI_USAGE_CLI": "off"}
    # A row recorded with the retired compact stamps no crossing.
    assert common.option_stamps({"keep_warm": "on", "recycle_on_expiry": "compact",
                                 "recycle_at_limit": "compact", "warn_at": "1.5x"}) == {
        "MOXI_LAUNCHER_KEEP_WARM": "on", "MOXI_LAUNCHER_RECYCLE_ON_EXPIRY": "compact",
        "MOXI_USAGE_CLI": "off"}
    # A relaunch launch crosses at warn_at, and only where it can recycle itself
    # (test_compose_env): a terminal launch is not stamped.
    assert common.option_stamps({"harness": "claude", "target": "terminal", "cwd": "/w",
                                 "recycle_at_limit": "relaunch", "warn_at": "2x"}) == {
        "MOXI_USAGE_CLI": "off"}


def test_the_grant_reaches_the_stamp_and_the_additions_alike(monkeypatch):
    """turns renders its own grant into its additions, which land over the stamp, so the
    additions must be asked with the same commands."""
    from moxi_launcher import compose

    asked = {}

    class Turns:
        TurnsError = RuntimeError

        @staticmethod
        def launch_additions(harness, *, cwd, env, session_id, commands):
            asked["commands"] = commands
            return type("A", (), {"argv": (), "env": {"MOXI_TURNS_COMMANDS":
                                                      ",".join(commands)}, "notes": ()})

    monkeypatch.setattr(compose.first, "turns_api", lambda quiet=False: Turns)
    got = compose.launch_additions(cwd="/w", env={}, session_id="s",
                                   granted=common.commands({"recycle_on_expiry": "clear"}))
    assert asked["commands"] == ("exit", "clear")
    env = common.stamps("r1", turns=True, additions=got, granted=("exit", "clear"))
    assert env["MOXI_TURNS_COMMANDS"] == "exit,clear"


def test_a_keep_warm_launch_has_its_identity_line():
    block = common.identity_block(cwd="/w", keep_warm=True)
    assert block.splitlines()[-1] == "keep warm:     " + common.KEEP_WARM_LINE
    assert "agents you direct at work keep you warm" in common.KEEP_WARM_LINE
    assert "keep warm" not in common.identity_block(cwd="/w")


@pytest.mark.parametrize("name, flag, value", [
    ("subconscious", "--subconscious", "automatic"),
    ("subconscious_route", "--subconscious-route", "subagent")])
def test_the_subconscious_rows_are_retired_with_a_user_preset_remedy(name, flag, value):
    row = catalog.launcher()[name]
    assert row.retired and "child preset of your own" in row.retired and not row.settable
    assert "child.subconscious" not in row.retired
    with pytest.raises(catalog.Retired) as caught:
        catalog.parse([flag, value], "claude", available=everything)
    assert caught.value.code == "retired" and caught.value.hint == row.retired
    assert catalog.drop_retired("claude", {name: value, "model": "opus"}) == (
        {"model": "opus"}, [])


def test_the_box_draws_a_tools_chip_for_exactly_the_harnesses_a_tool_limit_composes(monkeypatch):
    """The page's list of harnesses with a tools chip, and the rows a limit composes on each,
    equal what `tool_limit` composes on every catalog harness."""
    import re
    from pathlib import Path

    from moxi_launcher import tool_limit

    turns = pytest.importorskip("moxi_turns")
    monkeypatch.setattr(tool_limit, "_turns", lambda: turns)
    composable = {}
    for harness in catalog.HARNESSES:
        try:
            tool_limit.composed(harness, {"tool_limit": "read-only"})
        except tool_limit.ToolListRefused:
            continue
        composable[harness] = tuple(tool_limit.COMPOSED[harness])
    source = (Path(__file__).parents[1] / "web" / "src" / "perm-words-model.ts").read_text(encoding="utf-8")
    block = re.search(r"LIMIT_COMPOSES[^=]*=\s*\{(.*?)\};", source, re.S)
    assert block is not None
    page = {name: tuple(re.findall(r'"([a-z_]+)"', rows))
            for name, rows in re.findall(r"(\w+):\s*\[(.*?)\]", block.group(1))}
    assert page == composable
    assert set(page) == {"claude", "pi"}
