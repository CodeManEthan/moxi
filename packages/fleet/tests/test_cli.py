"""`moxi fleet show`: the start row's text, and with --json the same parts."""

from __future__ import annotations

import json

from moxi import cli as moxi_cli

from moxi_fleet import api, cli


def test_show_prints_the_start_rows_text(capsys):
    assert cli.main(["show"]) == 0
    assert capsys.readouterr().out == api.text() + "\n"


def test_show_json_gives_the_same_parts(capsys):
    assert cli.main(["show", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    parts = api.parts()
    assert shown == {"role": parts.role, "tools": parts.tools, "text": parts.text()}
    assert shown["text"] == api.text()
    assert shown["text"] == f"{shown['role']}\n\n{shown['tools']}"


def test_moxi_fleet_runs_show(capsys):
    assert moxi_cli.main(["fleet", "show"]) == 0
    assert capsys.readouterr().out == api.text() + "\n"
