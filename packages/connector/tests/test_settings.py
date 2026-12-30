"""The connector's settings schema with its page fields, as `moxi config connector show
--json` prints it."""

from __future__ import annotations

import json

import pytest
from moxi import cli
from moxi.config import Schema


def show_json(capsys) -> dict:
    capsys.readouterr()
    assert cli.main(["config", "connector", "show", "--json"]) == 0
    return {key["name"]: key for key in json.loads(capsys.readouterr().out)}


def test_the_schema_passes_the_cores_check_with_its_page_fields():
    Schema.from_resource("moxi_connector", "settings.toml")


def test_show_json_gives_every_key_a_label(capsys):
    keys = show_json(capsys)
    assert {name: key["label"] for name, key in keys.items()} == {
        "enabled": "The public door", "port": "Port", "public_url": "Public address",
        "callbacks.chatgpt": "ChatGPT's callbacks", "callbacks.claude": "Claude's callbacks",
        "callbacks.gemini": "Gemini's callbacks", "callbacks.grok": "Grok Bot's callbacks",
        "redirect_uris": "Other apps' callbacks", "refresh_days": "A sign-in lasts for",
        "tools.withheld": "Tools withheld from chat apps",
        "facilitate.reminder": "Facilitate reminder",
        "startup.instructions.enabled": "Layered startup instructions",
        "startup.instructions.directory": "Instructions directory"}
    assert keys["public_url"]["line"] == (
        "The public origin, https://name:port with no path, when no tunnel gives one.")
    assert {name: key["unit"] for name, key in keys.items() if key["unit"]} == {
        "refresh_days": "days"}
    for key in keys.values():
        assert key["common"] is False and key["group"] is None and key["hurts"] is None
        assert key["choices"] is None and key["elsewhere"] is None


def test_the_reminder_setting_is_read_at_use_and_empty_by_default(capsys):
    key = show_json(capsys)["facilitate.reminder"]
    assert key["default"] == "" and key["read"] == "use" and key["type"] == "string"
    assert "800 characters" in key["line"]


def test_the_check_takes_800_characters_after_the_scrub_and_refuses_801():
    from moxi.config import ConfigError

    from moxi_connector import settings

    settings.check(f'[facilitate]\nreminder = "{"w" * 800}"\n')
    settings.check(f'[facilitate]\nreminder = "{"w" * 800}\\u200b\\u00ad"\n')
    settings.check('[facilitate]\nreminder = ""\n')
    with pytest.raises(ConfigError) as caught:
        settings.check(f'[facilitate]\nreminder = "{"w" * 801}"\n')
    assert caught.value.key == "facilitate.reminder"
    assert "801 characters" in caught.value.problem


def test_a_config_change_writes_800_characters_and_not_801():
    from moxi import config
    from moxi.config import ConfigError
    from moxi.paths import Layout

    path = Layout("connector").config_file()
    config.set_value("connector", "facilitate.reminder", "w" * 800, by="test")
    written = path.read_text()
    assert "w" * 800 in written
    with pytest.raises(ConfigError) as caught:
        config.set_value("connector", "facilitate.reminder", "w" * 801, by="test")
    assert "801 characters" in str(caught.value)
    assert path.read_text() == written
