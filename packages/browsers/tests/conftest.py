"""browsers' test fixtures. Each test gives browsers its config file and environment in
code, under the test fence: nothing reads the account's own places."""

from __future__ import annotations

import pytest


@pytest.fixture
def config_file(tmp_path):
    """The path of a browsers config file in the test's own folder, not yet written."""
    return tmp_path / "config" / "browsers" / "config.toml"


@pytest.fixture
def places_env(tmp_path):
    """An environment whose home and folder variables point into the test's own folder."""
    home = tmp_path / "home"
    return {"HOME": str(home), "USERPROFILE": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_STATE_HOME": str(home / ".local" / "state"),
            "XDG_DATA_HOME": str(home / ".local" / "share")}


@pytest.fixture
def write_config(config_file):
    """Writes the text it is given to `config_file` and returns the path."""
    def write(text: str):
        config_file.parent.mkdir(parents=True, exist_ok=True)
        config_file.write_text(text, encoding="utf-8")
        return config_file
    return write


@pytest.fixture
def store_root(tmp_path):
    """An absolute folder, made up for the test, that profiles' stores sit under."""
    root = tmp_path / "stores"
    root.mkdir()
    return root
