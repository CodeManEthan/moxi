"""`moxi fleet show` prints the whole tool list in text and JSON."""

from __future__ import annotations

import json

import pytest
from moxi import cli as moxi_cli
from moxi import modules

from moxi_fleet import api, belt, cli


@pytest.fixture(autouse=True)
def announced_line(monkeypatch):
    announced = modules.announced
    found = announced("fleet")
    fleet = modules.Found(name="fleet", state=found.state, summary=found.summary,
                          start_line="A line of fleet's own.")
    monkeypatch.setattr(modules, "announced",
                        lambda name: fleet if name == "fleet" else announced(name))


def test_show_prints_the_whole_inventory(capsys):
    assert cli.main(["show"]) == 0
    shown = capsys.readouterr().out
    assert shown == api.Parts(api.parts().role, belt.text()).text() + "\n"
    assert "- fleet: " in shown


def test_show_json_gives_the_same_parts(capsys):
    assert cli.main(["show", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    parts = api.Parts(api.parts().role, belt.text())
    assert shown == {"role": parts.role, "tools": parts.tools, "text": parts.text()}
    assert "- fleet: " in shown["tools"]


def test_moxi_fleet_runs_show(capsys):
    assert moxi_cli.main(["fleet", "show"]) == 0
    assert capsys.readouterr().out == api.Parts(api.parts().role, belt.text()).text() + "\n"
