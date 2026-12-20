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


def test_interface_14_exports_read_only_signin_state():
    from moxi import modules
    from moxi_usage import module, signin

    assert 14 in module.INTERFACES
    found = modules.load("usage", interface=14)
    assert found.ok, found.state
    assert found.api.signin_state is signin.state_of
    assert found.api.signin_states is signin.stored_all
    assert found.api.SigninResult is signin.Result
    assert {"SigninResult", "signin_state", "signin_states"} <= set(found.api.__all__)
