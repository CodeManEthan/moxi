"""`moxi fleet show`: the lead's text with the whole tool list, and with --json the same
parts. With no package that announces a line installed, that is the start row's text."""

from __future__ import annotations

import json

from moxi import cli as moxi_cli

from moxi_fleet import api, belt, cli


def test_show_prints_the_start_rows_text(capsys):
    assert cli.main(["show"]) == 0
    shown = capsys.readouterr().out
    assert shown == api.text() + "\n"
    assert shown.endswith(belt.text() + "\n")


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
