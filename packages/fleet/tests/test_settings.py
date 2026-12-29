"""fleet's one setting, launcher_owner: empty by default, read at each use, and held to
one line of at most 64 characters."""

from __future__ import annotations

import pytest
from moxi.config import ConfigError
from moxi.paths import Layout

from moxi_fleet import module, role, settings


def write_config(text):
    path = Layout("fleet").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_the_one_key_is_launcher_owner_and_it_is_empty_by_default():
    assert set(settings.schema().keys) == {"launcher_owner"}
    assert settings.owner() == ""


def test_the_owner_is_read_at_each_use():
    write_config('launcher_owner = "  relay-keeper "\n')
    assert settings.owner() == "relay-keeper"
    write_config('launcher_owner = "another"\n')
    assert settings.owner() == "another"


def test_the_check_takes_the_longest_owner_and_refuses_longer_or_two_lines():
    settings.check(f'launcher_owner = "{"o" * role.OWNER_MAX_CHARS}"\n')
    with pytest.raises(ConfigError, match="at most 64 characters"):
        settings.check(f'launcher_owner = "{"o" * (role.OWNER_MAX_CHARS + 1)}"\n')
    with pytest.raises(ConfigError, match="one line"):
        settings.check('launcher_owner = "a\\nb"\n')


def test_a_file_past_the_check_or_unreadable_reads_as_empty():
    write_config(f'launcher_owner = "{"o" * (role.OWNER_MAX_CHARS + 1)}"\n')
    assert settings.owner() == ""
    write_config("launcher_owner = 3\n")
    assert settings.owner() == ""


def test_the_announcement_names_the_check():
    assert module.CONFIG_CHECK == "moxi_fleet.settings:check"
    assert module.SETTINGS == "settings.toml"


def test_the_announcement_gives_its_short_line():
    assert module.SHORT_SUMMARY == "a lead session over your other agents"
