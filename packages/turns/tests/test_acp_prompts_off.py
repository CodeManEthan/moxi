"""What the launcher's prompts-off grant reads of turns: each profile's `prompts_off_proved`
and `no_ask_modes`, and `acp_call_guards`, the call-step guards an ACP host would load."""

from __future__ import annotations

import moxi_turns
from moxi_turns import config, doctor, guards
from moxi_turns.acp import profiles
from moxi_turns.guards import Found, Guard, Loaded, On


def test_no_shipped_profile_is_proved_for_prompts_off():
    for name in profiles.names():
        assert profiles.get(name).prompts_off_proved is False, name


def test_the_no_ask_modes_are_the_profiles_own_loosest_modes():
    asked = {name: profiles.get(name).no_ask_modes for name in profiles.names()}
    assert asked["codex"] == ("agent-full-access",)
    assert asked["copilot"] == ("autopilot", "allow-all")
    assert asked["muse"] == ("allow-all",)
    assert asked["grok"] == ("bypassPermissions", "auto") and asked["opencode"] == ()
    for name, modes in asked.items():
        assert set(modes) <= set(profiles.get(name).modes), name


def test_groks_modes_where_nothing_asks_are_named_and_say_why_they_are_not_proved():
    grok = profiles.get("grok")
    assert grok.no_ask_modes == ("bypassPermissions", "auto")
    assert grok.prompts_off_proved is False
    assert "attached without a tool call" in grok.prompts_off_gap
    assert [name for name in profiles.names()
            if profiles.get(name).prompts_off_gap is not None] == ["grok"]


def test_the_doctor_says_every_harness_keeps_its_prompts():
    row = doctor._guard_coverage_row()  # noqa: SLF001
    assert "codex: guards, keeps its prompts" in row.detail
    assert "opencode: interaction-guards, keeps its prompts" in row.detail


def test_the_api_offers_the_call_guards():
    assert moxi_turns.acp_call_guards is profiles.acp_call_guards


def _table(monkeypatch, *found: Guard):
    on = tuple(On(Found(f"t.{g.name}", g, "py", path="/g.py"), ("list",)) for g in found)
    monkeypatch.setattr(config, "load", lambda _env=None: {guards.ON_KEY: [],
                                                            guards.MAX_WAIT_KEY: 3000})
    monkeypatch.setattr(guards, "load", lambda _on, **_kw: Loaded(on=on))


def test_a_guard_naming_the_harnesss_tools_judges_at_its_hook(monkeypatch):
    _table(monkeypatch, Guard(name="writes", calls={"muse": ("write_file",)}, deny="no"),
           Guard(name="other", calls={"claude": ("Write",)}, deny="no"))
    got = profiles.acp_call_guards("muse", env={})
    assert got.judging == ("t.writes",) and got.asks_only == ()


def test_a_guard_by_kind_alone_on_a_hook_with_no_kind_judges_only_asks(monkeypatch):
    _table(monkeypatch, Guard(name="edits", calls={"acp": ("edit",)}, deny="no"))
    got = profiles.acp_call_guards("muse", env={})
    assert got.judging == () and got.asks_only == ("t.edits",)


def test_a_guard_by_kind_judges_where_the_hook_has_tools_of_that_kind(monkeypatch):
    _table(monkeypatch, Guard(name="edits", calls={"acp": ("edit",)}, deny="no"),
           Guard(name="fetches", calls={"acp": ("fetch",)}, deny="no"))
    got = profiles.acp_call_guards("codex", env={})
    assert got.judging == ("t.edits",) and got.asks_only == ("t.fetches",)


def test_an_ask_step_guard_is_left_out(monkeypatch):
    _table(monkeypatch, Guard(name="asks", calls={"muse": ("write_file",)}, deny="no",
                              step="ask"))
    assert profiles.acp_call_guards("muse", env={}) == profiles.CallGuards()


def test_a_harness_with_no_profile_has_no_call_guards():
    assert profiles.acp_call_guards("no-such-harness", env={}) == profiles.CallGuards()
