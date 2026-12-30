"""The module contract check over this package.

It runs with the package's suite, so `moxi-dev check` and CI hold every change to it.
"""

from pathlib import Path

from moxi_dev.contract import check

ROOT = Path(__file__).resolve().parents[1]


def test_the_repo_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_the_allowlist_exports_are_sorted():
    from moxi_usage import allowlist

    assert allowlist.__all__ == sorted(allowlist.__all__)


def test_interface_11_exports_the_stops_hand_in_names():
    from moxi import modules
    from moxi_usage import module, stop

    assert 11 in module.INTERFACES
    found = modules.load("usage", interface=11)
    assert found.ok, found.state
    assert found.api.STOP_ROOT_ENV == stop.STOP_ROOT_ENV == "MOXI_USAGE_STOP_ROOT"
    assert found.api.hand_in is stop.hand_in and found.api.stop_state is stop.stop_state
    assert {"HandIn", "HandInStep", "STOP_ROOT_ENV", "StopState", "hand_in",
            "stop_state"} <= set(found.api.__all__)
    assert "MOXI_USAGE_STOP_ROOT" in module.INTERNAL_ENV
    assert "MOXI_USAGE_STOP_ROOT" in module.SESSION_ENV


def test_interface_13_exports_the_commit_switchs_stamp():
    from moxi import modules
    from moxi_usage import module, stop

    assert 13 in module.INTERFACES
    found = modules.load("usage", interface=13)
    assert found.ok, found.state
    assert found.api.STOP_AT_COMMIT_ENV == stop.STOP_AT_COMMIT_ENV == \
        "MOXI_USAGE_STOP_AT_COMMIT"
    assert "STOP_AT_COMMIT_ENV" in found.api.__all__
    assert "MOXI_USAGE_STOP_AT_COMMIT" in module.INTERNAL_ENV
    assert "MOXI_USAGE_STOP_AT_COMMIT" in module.SESSION_ENV


def test_interface_15_exports_read_only_signin_state():
    from moxi import modules
    from moxi_usage import module, signin

    assert 15 in module.INTERFACES
    found = modules.load("usage", interface=15)
    assert found.ok, found.state
    assert found.api.signin_state is signin.state_of
    assert found.api.signin_states is signin.stored_all
    assert found.api.SigninResult is signin.Result
    assert {"SigninResult", "signin_state", "signin_states"} <= set(found.api.__all__)


def test_interface_16_exports_the_usage_cli_stamp_and_its_levels():
    from moxi import modules
    from moxi_usage import access, module

    assert 16 in module.INTERFACES
    found = modules.load("usage", interface=16)
    assert found.ok, found.state
    assert found.api.CLI_ENV == access.CLI_ENV == "MOXI_USAGE_CLI"
    assert (found.api.CLI_OFF, found.api.CLI_OWN, found.api.CLI_ALL) == ("off", "own", "all")
    assert {"CLI_ALL", "CLI_ENV", "CLI_OFF", "CLI_OWN"} <= set(found.api.__all__)
    assert "MOXI_USAGE_CLI" in module.INTERNAL_ENV
    assert "MOXI_USAGE_CLI" in module.SESSION_ENV


def test_interface_17_exports_the_observed_account():
    from moxi import modules
    from moxi_usage import client, module

    assert 17 in module.INTERFACES
    found = modules.load("usage", interface=17)
    assert found.ok, found.state
    assert found.api.observed_account is client.observed_account
    assert "observed_account" in found.api.__all__


def test_interface_18_exports_the_models_a_session_was_told_of():
    from moxi import modules
    from moxi_usage import estimates, module

    assert 18 in module.INTERFACES
    found = modules.load("usage", interface=18)
    assert found.ok, found.state
    assert found.api.session_estimates is estimates.session_estimates
    assert found.api.SessionEstimate is estimates.SessionEstimate
    assert {"SessionEstimate", "session_estimates"} <= set(found.api.__all__)


def test_interface_20_exports_the_test_of_a_warning_mark():
    from moxi import modules
    from moxi_usage import module, thresholds

    assert 20 in module.INTERFACES
    found = modules.load("usage", interface=20)
    assert found.ok, found.state
    assert found.api.is_mark is thresholds.is_mark
    assert "is_mark" in set(found.api.__all__)
    assert found.api.is_mark("30%") and not found.api.is_mark("95%")
    assert found.api.MARKS == ("1x", "1.5x", "2x")


def test_interface_22_exports_the_price_fetch_for_unknown_models():
    from moxi import modules
    from moxi_usage import module, prices

    assert 22 in module.INTERFACES
    found = modules.load("usage", interface=22)
    assert found.ok, found.state
    assert found.api.fetch_unknown_prices is prices.fetch_unknown_prices
    assert found.api.PriceFetch is prices.PriceFetch
    assert {"PriceFetch", "fetch_unknown_prices"} <= set(found.api.__all__)
    assert found.api.fetch_unknown_prices(["claude-nobody-9"]).state == prices.OFF


def test_the_price_fetches_and_their_lock_are_declared_stores():
    from moxi_usage import module, prices

    assert module.STORES["price_fetches"]["path"] == prices.FETCHES_FILE
    assert module.STORES["price_fetches_lock"]["path"] == prices.FETCHES_LOCK
    assert prices.fetches_path().name == prices.FETCHES_FILE
