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
    assert listeners.LISTENERS == ((("start",), "moxi_fleet.start:answer"),)


@pytest.mark.parametrize("env", [{}, {api.LEAD_ENV: ""}, {api.LEAD_ENV: "0"},
                                 {"MOXI_FLEET_OTHER": "1"}])
def test_an_ordinary_session_gets_nothing(env):
    assert start.answer(event(env)) is None


def test_a_session_whose_event_carries_no_env_gets_nothing():
    assert start.answer(turns.SessionEvent("start", "claude", "s1")) is None
    assert start.answer(turns.SessionEvent("start", "claude", "s1", env={})) is None


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_a_lead_gets_its_role_its_paths_and_its_tools_in_that_order(harness):
    got = start.answer(event({api.LEAD_ENV: "1"}, harness))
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
    assert len({start.answer(event(env, h)) for h in ("claude", "codex", "opencode")}) == 1


def test_the_text_names_the_launchers_owner_from_the_setting():
    lead = {api.LEAD_ENV: "1"}
    owner = "the launcher's owner, "
    if not role.tagged() <= {tool.name for tool in belt.read().present}:
        pytest.skip("the owner line needs the launcher")
    assert owner + "the operator." in start.answer(event(lead))
    path = Layout("fleet").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('launcher_owner = "relay-keeper"\n')
    assert owner + "relay-keeper." in start.answer(event(lead))
    # A value edited in by hand past the check reads as empty.
    path.write_text(f'launcher_owner = "{"o" * (role.OWNER_MAX_CHARS + 1)}"\n')
    assert owner + "the operator." in start.answer(event(lead))
    path.write_text("launcher_owner = [\n")
    assert owner + "the operator." in start.answer(event(lead))
