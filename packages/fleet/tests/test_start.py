"""The fleet lead's start row: nothing for an ordinary session, and for a lead its role,
its paths and its tool list, in that order, the same on every harness."""

from __future__ import annotations

import os

import moxi_turns as turns
import pytest
from moxi.paths import Layout

from moxi_fleet import api, belt, listeners, role, start


def event(env, harness="claude"):
    """A start event whose session environment is this test's, with `env` over it: the
    session's environment is where its config is found from."""
    return turns.SessionEvent("start", harness, "s1", env={**os.environ, **env})


def test_the_row_is_registered_for_start():
    assert listeners.LISTENERS == ((("start",), "moxi_fleet.start:answer",
                                    {"listed_only": True}),)


@pytest.mark.parametrize("env", [{}, {api.LEAD_ENV: ""}, {api.LEAD_ENV: "0"},
                                 {"MOXI_FLEET_OTHER": "1"}])
def test_an_ordinary_session_gets_nothing(env):
    assert start.answer(event(env)) is None


def test_a_session_whose_event_carries_no_env_gets_nothing():
    assert start.answer(turns.SessionEvent("start", "claude", "s1")) is None
    assert start.answer(turns.SessionEvent("start", "claude", "s1", env={})) is None


def test_the_row_is_silent_when_the_instructions_carry_the_text():
    env = {api.LEAD_ENV: api.LEAD_IN_INSTRUCTIONS}
    assert start.answer(event(env)) is None


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_a_lead_gets_its_role_its_paths_and_its_tools_in_that_order(harness):
    got = start.answer(event({api.LEAD_ENV: "1"}, harness)).text
    role_at = got.index("You are the fleet lead")
    paths_at = got.index(role.PATHS_HEADING)
    tools_at = got.index(belt.HEADER)
    assert role_at == 0 and role_at < paths_at < tools_at
    for name in ("New work", "Round", "Launch", "Decisions", "Status"):
        assert f"- **{name}.** " in got[paths_at:tools_at]
    assert "- fleet: " in got[tools_at:]
    assert got == api.text()


def test_the_lead_text_is_the_same_on_every_harness():
    env = {api.LEAD_ENV: "1"}
    assert len({start.answer(event(env, h)).text for h in ("claude", "codex", "opencode")}) == 1


def test_the_text_names_the_launchers_owner_from_the_setting():
    lead = {api.LEAD_ENV: "1"}
    owner = "the launcher's owner, "
    if not role.tagged() <= {tool.name for tool in belt.read().present}:
        pytest.skip("the owner line needs the launcher")
    assert owner + "the operator." in start.answer(event(lead)).text
    path = Layout("fleet").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('launcher_owner = "relay-keeper"\n')
    assert owner + "relay-keeper." in start.answer(event(lead)).text
    # A value edited in by hand past the check reads as empty.
    path.write_text(f'launcher_owner = "{"o" * (role.OWNER_MAX_CHARS + 1)}"\n')
    assert owner + "the operator." in start.answer(event(lead)).text
    path.write_text("launcher_owner = [\n")
    assert owner + "the operator." in start.answer(event(lead)).text


# -- the preview, for turns' start count --------------------------------------------------


def request(env, **settings):
    return turns.PreviewRequest("claude", "/work", None, settings, {**os.environ, **env})


def previewed(found):
    [part] = found
    assert (part.kind, part.later_text, part.route, part.kept, part.most_chars) == (
        "text", "", "start-list", False, None)
    assert part.note == "its role, its task paths and what is installed"
    assert part.if_off == "it won't be told its role"
    return part.text


def test_the_preview_is_registered_for_the_start_count():
    from moxi import modules

    [entry] = [one for one in modules.extensions("moxi.turns.start_previews")
               if one.name == "fleet"]
    assert entry.target == "moxi_fleet.start:preview"


def test_a_leads_preview_is_its_start_text_with_and_without_an_owner():
    lead = {api.LEAD_ENV: "1"}
    assert previewed(start.preview(request(lead))) == start.answer(event(lead)).text
    path = Layout("fleet").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('launcher_owner = "relay-keeper"\n')
    assert previewed(start.preview(request(lead))) == start.answer(event(lead)).text


def test_the_launchs_setting_makes_a_lead_and_decides_over_env():
    lead = {api.LEAD_ENV: "1"}
    bare = {k: v for k, v in os.environ.items() if k != api.LEAD_ENV}
    by_setting = turns.PreviewRequest("codex", "/work", None, {"lead_fleet": True}, bare)

    assert previewed(start.preview(by_setting)) == start.answer(event(lead)).text
    assert start.preview(request(lead, lead_fleet=False)) is None
    assert start.preview(request(lead, lead_fleet="yes")) is None
    assert start.preview(turns.PreviewRequest("claude", "/work", None, {}, bare)) is None


def test_the_preview_checks_the_instructions_stamp_before_the_setting():
    env = {api.LEAD_ENV: api.LEAD_IN_INSTRUCTIONS}
    assert start.preview(request(env)) is None
    assert start.preview(request(env, lead_fleet=True)) is None


def test_an_empty_env_is_no_lead_and_the_text_reads_this_processs_env():
    assert start.preview(turns.PreviewRequest("claude", "/work")) is None
    by_setting = turns.PreviewRequest("claude", "/work", None, {"lead_fleet": True})
    assert previewed(start.preview(by_setting)) == api.text()


@pytest.mark.parametrize("found", ["absent", "older"])
def test_with_no_turns_or_an_older_one_the_preview_gives_none(monkeypatch, found):
    from types import SimpleNamespace

    from moxi import modules

    real = modules.load
    stand = SimpleNamespace(ok=False, api=None,
                            reason="not installed" if found == "absent" else "it offers 2")
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: stand
                        if name == "turns" else real(name, interface=interface))

    assert start.preview(request({api.LEAD_ENV: "1"})) is None


def test_turns_counts_the_leads_text(monkeypatch):
    from moxi import modules

    real = modules.extensions

    def fleet_only(group, *, module=None):
        found = real(group, module=module)
        if group in ("moxi.turns.start_previews", "moxi.turns.listeners"):
            return [one for one in found if one.module == "fleet"]
        return found

    monkeypatch.setattr(modules, "extensions", fleet_only)
    req = request({api.LEAD_ENV: "1"})
    text = previewed(start.preview(req))

    got = turns.start_parts(req)
    [row] = [row for row in turns.start_cost(got).rows if row.name == "fleet"]
    [off] = [row for row in turns.start_cost(got, off=("fleet",)).rows
             if row.name == "fleet"]

    assert (row.kind, row.chars, row.is_known) == ("text", len(text), True)
    assert row.note == "its role, its task paths and what is installed"
    assert row.if_off == "it won't be told its role"
    assert (off.chars, off.is_off) == (0, True)


def test_the_start_row_loads_no_more_than_the_api():
    import subprocess
    import sys

    code = ("import sys; import moxi_fleet.api; before = set(sys.modules); "
            "import moxi_fleet.start; print(' '.join(sorted(set(sys.modules) - before)))")
    loaded = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                            text=True, check=True).stdout.split()

    assert loaded == ["moxi_fleet.start"]
