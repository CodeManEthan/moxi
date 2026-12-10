"""The module contract check over this package: imports, dependencies, extras, names."""

from pathlib import Path

from moxi_dev.contract import check

ROOT = Path(__file__).resolve().parents[1]


def test_the_package_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_interfaces_one_through_six_are_the_provider_module():
    from moxi import modules

    import moxi_connector.provider as provider

    for interface in (1, 2, 3, 4, 5, 6):
        found = modules.load("connector", interface=interface)
        assert found.state == modules.PRESENT, found.reason
        assert found.api is provider
        for name in provider.__all__:
            assert hasattr(found.api, name), name
    assert modules.load("connector", interface=7).state != modules.PRESENT


def test_interface_six_adds_the_identified_session_to_a_provider():
    from moxi import modules

    from moxi_connector import module

    assert module.INTERFACES == {1, 2, 3, 4, 5, 6}
    api = modules.load("connector", interface=6).api
    assert api.Provider().on_identified_session is None
    assert api.Provider().on_chat_session is None
