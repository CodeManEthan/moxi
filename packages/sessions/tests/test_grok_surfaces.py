"""Public command, connector, page, and window-block names for Grok."""

from __future__ import annotations

from moxi_sessions import module, pagehandlers
from moxi_sessions.cli import main
from moxi_sessions.connector import reading, tools
from moxi_sessions.shape import GROK


def test_cli_accepts_grok_as_a_harness(tmp_path, capsys):
    status = main(["find", "--harness", GROK, "missing", "--root", str(tmp_path)])
    assert status == 1
    assert "grok" in capsys.readouterr().out


def test_connector_tools_offer_grok():
    assert GROK in tools.LIST_INPUT["properties"]["harness"]["enum"]
    assert GROK in reading.READ_INPUT["properties"]["harness"]["enum"]


def test_page_cursor_and_window_block_name_grok():
    assert pagehandlers._before(GROK, "42") == 42
    values = module.COMPONENTS["window"]["attributes"]["harness"]["values"]
    assert GROK in values
