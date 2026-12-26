"""The lead_fleet row: off by default, refused without fleet, stamping fleet's variable
on a launch, kept by a relaunch and a resume, and dropped by a fork."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import catalog
from moxi_launcher.catalog import NeedsModule
from moxi_launcher.compose import Context, claude, codex, common

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
LEAD = {"MOXI_FLEET_LEAD": "1"}


def everything(module: str) -> bool:
    return True


def ctx(**fields) -> Context:
    base = {"request_id": "r2", "session_id": SID, "actor": "ann", "runs_dir": "/state/runs",
            "moxi": "moxi"}
    return Context(**{**base, **fields})


def test_the_row_is_a_bool_off_by_default_needing_turns_and_fleet_and_dropped_by_a_fork():
    row = catalog.launcher()["lead_fleet"]
    assert row.default is False and row.required == ("turns", "fleet")
    assert row.fork == "drop"


def test_the_flag_sets_the_row_and_is_refused_without_fleet():
    parsed = catalog.parse(["--lead-fleet"], "claude", available=everything)
    assert parsed.values["lead_fleet"] is True
    with pytest.raises(NeedsModule, match="fleet"):
        catalog.parse(["--lead-fleet"], "claude",
                      available=lambda module: module != "fleet")
    assert "lead_fleet" not in catalog.offered("claude", lambda module: module != "fleet")


def test_on_it_stamps_fleets_variable_and_off_it_stamps_nothing():
    assert common.option_stamps({"lead_fleet": True}) == {**LEAD, "MOXI_USAGE_CLI": "off"}
    assert common.option_stamps({"lead_fleet": False}) == {"MOXI_USAGE_CLI": "off"}
    assert common.option_stamps({}) == {"MOXI_USAGE_CLI": "off"}


def test_a_replayed_row_for_a_fleet_removed_since_stamps_nothing(monkeypatch):
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None) if name == "fleet" else real(name, **kw)))
    assert common.option_stamps({"lead_fleet": True}) == {"MOXI_USAGE_CLI": "off"}


@pytest.mark.parametrize("fields", [{}, {"resume": True}, {"relaunched": True}],
                         ids=["launch", "resume", "relaunch"])
def test_a_launch_a_resume_and_a_relaunch_of_the_row_each_stamp_it(fields):
    got = claude.compose({"harness": "claude", "cwd": "/work", "lead_fleet": True},
                         ctx(**fields))
    assert got.env["MOXI_FLEET_LEAD"] == "1"
    # The recorded values keep the row, so the next replay stamps it again.
    assert got.values["lead_fleet"] is True


def test_a_codex_launch_stamps_it_too():
    got = codex.compose({"harness": "codex", "cwd": "/work", "lead_fleet": True}, ctx())
    assert got.env["MOXI_FLEET_LEAD"] == "1"


def test_a_fork_drops_it():
    got = catalog.forked("claude", {"harness": "claude", "cwd": "/work", "lead_fleet": True})
    assert got["lead_fleet"] is False
    assert "MOXI_FLEET_LEAD" not in common.option_stamps(got)
