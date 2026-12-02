"""turns' shown times follow the time settings: `moxi turns reports`' rows and the doctor's
`codex limits` row, each checked by exact text in a zone and clock away from the
process's own. The page's times are the browser tests' (`test_browser_page.py`) and the
models' Node tests'."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_turns import cli as turns_cli
from moxi_turns import client, doctor
from moxi_turns import report as rp

#: 2026-11-08 19:12:30 UTC: the next day, 00:42:30, in Asia/Kolkata.
AT_S = 1794165150.25
#: Each clock's text of `AT_S` in Asia/Kolkata, to the second.
KOLKATA = {"12-hour": "2026-11-09 12:42:30 AM", "24-hour": "2026-11-09 00:42:30"}


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_reports_show_each_rows_time_in_the_setting(monkeypatch, capsys, clock):
    time_settings("Asia/Kolkata", clock)
    rp.record({"at": AT_S, "parent": "p-times", "child": "sub", "session": "c",
               "invocation": "i1", "outcome": "passed", "tries": 1, "reason": None})
    monkeypatch.setattr(turns_cli, "_own_session", lambda: None)
    assert turns_cli.main(["reports", "p-times"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == [f"{KOLKATA[clock]}  sub  passed  tries 1  i1"]
    assert_no_raw_times(out, clock)


class _Host:
    """A live Codex host as the doctor's row reads it: its record's last reading."""

    harness = "codex"
    capabilities = ("usage",)
    pid = 4321

    def codex_limits(self, *, cached):
        assert cached
        return {"received_at": AT_S, "kind": "push"}

    def close(self):
        pass


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_the_codex_limits_row_shows_the_last_reading_in_the_setting(monkeypatch, clock):
    time_settings("Asia/Kolkata", clock)
    monkeypatch.setattr(client, "sessions", lambda: [_Host(), SimpleNamespace(
        harness="claude", capabilities=(), close=lambda: None)])
    row = doctor._codex_limits_row()
    assert row.detail == f"last reading {KOLKATA[clock]} (push), Codex host pid 4321"
    assert_no_raw_times(row.detail, clock)
