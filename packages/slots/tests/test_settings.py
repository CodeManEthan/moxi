"""slots' settings schema with its page fields, as `moxi config slots show --json`
prints it."""

from __future__ import annotations

import json

from moxi import cli
from moxi.config import Schema


def show_json(capsys) -> dict:
    capsys.readouterr()
    assert cli.main(["config", "slots", "show", "--json"]) == 0
    return {key["name"]: key for key in json.loads(capsys.readouterr().out)}


def test_the_schema_passes_the_cores_check_with_its_page_fields():
    Schema.from_resource("moxi_slots", "settings.toml")


def test_show_json_gives_every_key_a_label_and_a_line(capsys):
    keys = show_json(capsys)
    assert {name: key["label"] for name, key in keys.items()} == {
        "tmux": "tmux", "tmux_conf": "tmux config file", "max_slots": "Most slots",
        "wezterm": "WezTerm", "wezterm_mux_server": "WezTerm mux server",
        "windows_shell": "Windows home shell",
        "memory.pane_max_mib": "A pane's cap", "memory.pane_swap_mib": "A pane's swap cap"}
    assert all(key["line"] for key in keys.values())
    for name, key in keys.items():
        memory = name.startswith("memory.")
        assert key["common"] is False and key["hurts"] is None
        assert key["group"] == ("Memory caps" if memory else None)
        assert key["unit"] == ("MiB" if memory else None) and key["elsewhere"] is None


def test_the_pane_figures_ship_at_0(capsys):
    keys = show_json(capsys)
    assert keys["memory.pane_max_mib"]["value"] == 0
    assert keys["memory.pane_swap_mib"]["value"] == 0
