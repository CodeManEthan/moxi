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


@pytest.fixture
def make_store():
    """The function `lay_out_store`."""
    return lay_out_store


def lay_out_store(store_dir, profiles=None, *, info=None, local_state=True):
    """Lays out a made-up browser store at `store_dir`: each user folder `profiles` names,
    with a `Preferences` listing the gaia ids it maps to, and a `Local State` whose
    `profile.info_cache` names `info` (the folders themselves by default). No real
    store's files are copied; returns the folder."""
    import json
    from pathlib import Path

    store_dir = Path(store_dir)
    store_dir.mkdir(parents=True, exist_ok=True)
    profiles = {"Default": []} if profiles is None else profiles
    for name, gaias in profiles.items():
        (store_dir / name).mkdir(parents=True, exist_ok=True)
        accounts = [{"gaia": gaia, "email": f"{gaia}@example.test"} for gaia in gaias]
        (store_dir / name / "Preferences").write_text(json.dumps({"account_info": accounts}),
                                                   encoding="utf-8")
    if local_state:
        names = list(profiles) if info is None else info
        (store_dir / "Local State").write_text(json.dumps({"profile": {"info_cache": {
            name: {} for name in names}}}), encoding="utf-8")
    return store_dir


@pytest.fixture
def account_places(tmp_path):
    """browsers' places for a made-up account whose home is under the test's folder."""
    from moxi_browsers import places

    home = tmp_path / "account"
    for name in ("Roaming", "Local"):
        (home / "AppData" / name).mkdir(parents=True)
    return places.of_account(places.Account(home=str(home),
                                            roaming=str(home / "AppData" / "Roaming"),
                                            local=str(home / "AppData" / "Local")))
