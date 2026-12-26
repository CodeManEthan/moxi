"""The engine table: binaries found by absolute path, never on PATH, and own stores."""

from __future__ import annotations

import pytest

from moxi_browsers import engines, settings


def _read(text):
    from moxi import config

    return settings._policy(config.check_text(settings.MODULE, settings.schema(), text),
                            None)


def test_the_table_has_chrome_and_chromium_rows():
    assert set(engines.ENGINES) == set(settings.ENGINES) == {"chrome", "chromium"}
    for engine in engines.ENGINES.values():
        assert engine.linux and engine.mac and engine.windows
        assert engine.linux_stores and engine.mac_stores and engine.windows_stores


def test_the_configs_path_is_used_with_tilde_the_accounts_home(account_places):
    binary = account_places.home / "bin" / "chrome"
    binary.parent.mkdir(parents=True)
    binary.write_text("", encoding="utf-8")
    found = engines.binary("chrome", _read('[engines.chrome]\npath = "~/bin/chrome"\n'),
                           account_places)
    assert found == binary


def test_a_configured_binary_that_is_no_file_refuses(account_places):
    with pytest.raises(engines.EngineError, match="engines.chrome.path"):
        engines.binary("chrome", _read('[engines.chrome]\npath = "~/none"\n'),
                       account_places)


def test_the_binary_is_never_looked_up_on_path(account_places, tmp_path, monkeypatch):
    shadow = tmp_path / "shadow"
    shadow.mkdir()
    for name in ("google-chrome", "chrome", "chromium"):
        (shadow / name).write_text("", encoding="utf-8")
    monkeypatch.setenv("PATH", str(shadow))
    monkeypatch.setattr(engines, "_place", lambda parts, places: tmp_path / "none" /
                        "/".join(parts[1:]))
    with pytest.raises(engines.EngineError, match="isn't installed"):
        engines.binary("chromium", _read(""), account_places)


def test_the_first_usual_place_that_is_a_file_is_taken(account_places):
    usual = engines.usual_binaries("chrome", account_places, system_name="mac")
    assert usual[0].parts[0] in ("/", "\\")
    assert usual[1].is_relative_to(account_places.home)


@pytest.mark.parametrize("system_name, part", [
    ("linux", ".config"), ("mac", "Library"), ("windows", "User Data")])
def test_own_stores_are_under_the_account(account_places, system_name, part):
    found = engines.own_stores(account_places, system_name=system_name)
    assert {engine for engine, _ in found} == {"chrome", "chromium"}
    assert all(path.is_relative_to(account_places.home) for _, path in found)
    assert any(part in path.parts for _, path in found)
