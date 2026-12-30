"""The module contract check over this package: imports, dependencies, extras, names."""

from pathlib import Path

from moxi_dev.contract import check

ROOT = Path(__file__).resolve().parents[1]


def test_the_package_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_every_interface_offered_is_the_provider_module():
    from moxi import modules

    import moxi_connector.provider as provider

    from moxi_connector import module

    for interface in sorted(module.INTERFACES):
        found = modules.load("connector", interface=interface)
        assert found.state == modules.PRESENT, found.reason
        assert found.api is provider
        for name in provider.__all__:
            assert hasattr(found.api, name), name
    assert modules.load("connector", interface=max(module.INTERFACES) + 1).state != modules.PRESENT


def test_interface_six_adds_the_identified_session_to_a_provider():
    from moxi import modules

    from moxi_connector import module

    assert 6 in module.INTERFACES
    api = modules.load("connector", interface=6).api
    assert api.Provider().on_identified_session is None
    assert api.Provider().on_chat_session is None


def test_interface_eleven_is_the_session_hand_off_by_grant():
    from moxi_connector import module

    assert 11 in module.INTERFACES
    assert module.INTERFACES == frozenset(range(1, 12))


def test_interface_ten_adds_the_words_a_session_taker_may_answer():
    from moxi import modules

    from moxi_connector import module, startup

    assert 10 in module.INTERFACES
    api = modules.load("connector", interface=10).api
    assert api.SESSION_WORDS == ("works", "refused-before", "no-command", "not-tested")
    assert set(startup.SESSION_LINES) == {*startup.SESSION_STATES[1:], *api.SESSION_WORDS}


def test_highest_interface_offers_restart_activity_on_the_context():
    from moxi import modules

    from moxi_connector import module

    api = modules.load("connector", interface=max(module.INTERFACES)).api
    ctx = api.Ctx(grant_id=None, grant_label=None, request_id="0123456789ab")
    ctx.tracks()
    ctx.did("sent msg 12", key="send")
    ctx.did("sent msg 13", key="send")

    assert ctx._tracked == [True]
    assert list(ctx._did.values()) == ["sent msg 13"]


def test_interface_nine_adds_one_fixed_reply_line_to_a_provider():
    from moxi import modules

    from moxi_connector import module

    assert 9 in module.INTERFACES
    api = modules.load("connector", interface=9).api
    provider = api.Provider(reply_key="wake", reply_line=lambda _identity: None)
    assert provider.reply_key == "wake"
    assert provider.reply_line(None) is None
