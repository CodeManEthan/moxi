"""Shown repo times follow the core's time settings."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_repo import api, checks, cli, committer, pagehandlers, projects

AT = 1_794_146_589.0  # 2026-11-08T14:03:09Z; 19:33 in Asia/Kolkata
CLOCKS = [("12-hour", "7:33 PM"), ("24-hour", "19:33")]


@pytest.mark.parametrize(("clock", "shown"), CLOCKS)
def test_specs_says_refused_since_as_a_moment(monkeypatch, capsys, clock, shown):
    time_settings("Asia/Kolkata", clock)
    repos = [{"root": "/r/notes", "specs": [{
        "name": "demo/snap", "saved": True, "last": {"status": "refused"}, "problem": None,
        "spec": None, "refused_since": AT, "refused_passes": 3, "push": {}, "left": {},
        "records": []}]}]
    monkeypatch.setattr(api, "specs", lambda root=None: repos)
    monkeypatch.setattr(projects, "api", lambda: None)
    assert cli.main(["specs"]) == 0
    out = capsys.readouterr().out
    assert f"    refused since 2026-11-08 {shown}, 3 passes\n" in out
    assert_no_raw_times(out, clock)


@pytest.mark.parametrize(("clock", "shown"), CLOCKS)
def test_the_doctor_says_a_moment_and_never(clock, shown):
    time_settings("Asia/Kolkata", clock)
    assert checks._shown(AT) == f"2026-11-08 {shown}"
    assert checks._shown(None) == "never"
    assert_no_raw_times(checks._shown(AT), clock)


def _pass(status: str) -> SimpleNamespace:
    line = "repo: demo/snap refused: pre-commit refused by demo/gate"
    return SimpleNamespace(name="demo/snap", status=status, dropped=[], unjudged=[], hook_lines=[], owed=None,
                           lock_at=None,
                           where=SimpleNamespace(git_dir=Path("/r/.git")),
                           result=lambda: SimpleNamespace(line=lambda: line))


@pytest.mark.parametrize(("clock", "shown"), CLOCKS)
def test_a_commit_record_says_when_near_the_pass(monkeypatch, clock, shown):
    time_settings("Asia/Kolkata", clock)
    monkeypatch.setattr(committer, "_now", lambda: AT + 600)
    refused = committer._commit_text(_pass("refused"), {"refused_since": AT}, stale=False)
    assert refused == f"repo: demo/snap refused: pre-commit refused by demo/gate (refused since {shown})"
    # Three days back is another day in Kolkata: the record names its date.
    held = committer._commit_text(_pass("index-busy"), {"index_busy_since": AT - 3 * 86400,
                                                        "index_busy_passes": 5}, stale=True)
    assert held.endswith(f"held for 5 passes in a row, since Nov 5 {shown}")
    unknown = committer._commit_text(_pass("refused"), {}, stale=False)
    assert unknown.endswith("(refused since unknown)")
    for text in (refused, held):
        assert_no_raw_times(text, clock)


def test_the_page_day_is_cut_in_the_shown_zone(monkeypatch):
    time_settings("Asia/Kolkata", "12-hour")
    # 2026-11-08T20:00Z is 2026-11-09 in Kolkata.
    monkeypatch.setattr(pagehandlers.time, "time", lambda: AT + 6 * 3600)
    assert pagehandlers._today() == "2026-11-09"
