"""macOS has no separate display in this version: an agent's open there is refused, in
words that say why, and nothing stands in for one. These run on every system; the last
two read the system's own provider on macOS."""

from __future__ import annotations

import sys

import pytest

from moxi_browsers import display, display_mac, doctor, places
from moxi_browsers.records import Display

MAC = pytest.mark.skipif(sys.platform != "darwin", reason="reads macOS's own provider")


@pytest.fixture
def account_places(tmp_path):
    home = tmp_path / "account"
    for name in ("Roaming", "Local"):
        (home / "AppData" / name).mkdir(parents=True)
    return places.of_account(places.Account(home=str(home),
                                            roaming=str(home / "AppData" / "Roaming"),
                                            local=str(home / "AppData" / "Local")))


def test_macos_says_no_provider_is_available():
    found = display.status(system="darwin")
    assert not found.available
    assert found.detail == ("agent open refused: no separate headed display provider is "
                            "available on macOS")
    assert found.fix == display_mac.FIX


def test_an_open_on_macos_is_refused_and_leaves_nothing(account_places):
    with pytest.raises(display.Unavailable) as caught:
        display_mac.start(account_places, "g1")
    assert caught.value.reason == display_mac.REASON
    assert display.abandoned(account_places, []) == []
    assert display_mac.probe(Display(provider="macos")) == display_mac.REASON


def test_the_doctors_display_row_says_why_when_there_is_no_provider(account_places,
                                                                   monkeypatch):
    monkeypatch.setattr(display, "system_module", lambda system=None: display_mac)
    row = doctor.check_display(account_places, None)
    assert (row.state, row.detail, row.fix) == ("warn", display_mac.REASON, display_mac.FIX)
    assert (row.problem, row.fix_words, row.fix_command) == (
        "This process can't provide a separate display, so an agent opening a profile "
        "from here is refused", None, None)


def test_the_doctors_open_row_on_macos_names_the_missing_display(account_places,
                                                                monkeypatch):
    monkeypatch.setattr(display, "system_module", lambda system=None: display_mac)
    row = doctor.check_open(account_places, type("Policy", (), {"guard_profile_open": False}))
    assert row.state == "off" and row.detail.endswith(display_mac.REASON)
    assert "in this version yet" not in row.detail


@MAC
def test_this_macs_own_provider_refuses(account_places):
    assert not display.status(account_places).available
    with pytest.raises(display.Unavailable, match="no separate headed display provider"):
        display.start(account_places, "g1")
    assert not (account_places.state_dir / display.DISPLAYS_DIR).exists()


@MAC
def test_this_macs_doctor_row_warns(account_places):
    row = doctor.check_display(account_places, None)
    assert (row.state, row.detail, row.fix) == ("warn", display_mac.REASON, display_mac.FIX)
    assert (row.problem, row.fix_words, row.fix_command) == (
        "This process can't provide a separate display, so an agent opening a profile "
        "from here is refused", None, None)
