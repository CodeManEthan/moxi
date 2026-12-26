"""The names held for the connector: `[connector] identity` and `identities`, which only a
binding of adapter kind `connector` binds while the connector module is installed. Against
the rig's real daemon where a bind is meant; the module's state is a stand-in for
`moxi.modules.announced`'s answer, so only the tests that run comms' own connector link
need the connector module."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_comms import api, config, kinds, name_holders, reserved, secrets, wire
from moxi_comms.client import DaemonClient, DaemonError
from moxi_comms.daemon import Daemon
from moxi_comms.paths import daemon_socket
from moxi_comms.scoping import qualify

from conftest import wait_until, write_config

ME = "claude-app"
CALL = "claude-call"
LISTED = f'[connector]\nidentities = ["{CALL}"]\n'
#: An app name, held although no app is signed in under it.
APP = "gemini-app"
WORDS = (f"{{q}} is held for the connector ([connector] in comms' config, or a chat "
         "app's name): only the connector binds it. Pick another name.")


def announced_as(monkeypatch, state):
    """Stand in for `moxi.modules.announced`'s answer for the connector module."""
    real = modules.announced

    def answer(name):
        if name == name_holders.CONNECTOR_MODULE:
            return SimpleNamespace(name=name, state=state)
        return real(name)

    monkeypatch.setattr(modules, "announced", answer)


@pytest.fixture
def installed(monkeypatch):
    """The connector module installed, as `announced` answers it."""
    announced_as(monkeypatch, modules.PRESENT)


@pytest.fixture
def holder(rig, installed):
    """The rig with the connector module installed and `claude-call` listed beside the
    default name."""
    write_config(None, LISTED)
    return rig


def bind(**kw):
    """One bind on its own connection, closed after: the daemon's answer."""
    c = DaemonClient(daemon_socket()).connect()
    try:
        return c.bind(**kw)
    finally:
        c.close()


def refused(**kw) -> DaemonError:
    with pytest.raises(DaemonError) as caught:
        bind(**kw)
    return caught.value


def assert_held_refusal(exc: DaemonError, q: str) -> None:
    assert exc.code == wire.NAME_RESERVED
    assert str(exc) == WORDS.format(q=q)


def connector_link(name):
    """comms' connector link for `name`, not started; it imports the connector module's
    host, so a test of it skips where that module is not installed."""
    found = modules.load("connector", interface=1)
    if not found.ok:
        pytest.skip(f"the connector module is not installed: {found.reason}")
    from moxi_comms.connector.link import Link

    return Link(name, backoff=fast, held_retry=0.1)


def fast():
    return iter(lambda: 0.05, None)


# --------------------------------------------------------------------------- the module


def test_the_held_names_are_every_name_comms_acts_for_as_global_names():
    settings = config.CommsConfig()
    settings.connector = config.ConnectorConfig(identity=ME, identities=(CALL,))
    assert name_holders.held_names(settings, installed=True) == {ME, CALL, *config.APP_NAMES}
    assert name_holders.held_names(settings, installed=False) == frozenset()


def test_an_app_name_left_out_of_the_set_is_not_held():
    settings = config.CommsConfig()
    settings.connector = config.ConnectorConfig(identity=ME, app_names=("grok-app",))
    assert name_holders.held_names(settings, installed=True) == {ME, "grok-app"}


@pytest.mark.parametrize("scope", [None, "", "global"])
def test_a_name_in_the_global_scope_is_held_however_its_scope_is_written(scope):
    held = frozenset({ME})
    q = qualify(ME, scope or "global")
    assert q == ME and name_holders.is_held(q, held)


def test_the_same_name_in_another_scope_is_another_name():
    assert not name_holders.is_held(qualify(ME, "proj-a"), frozenset({ME}))


def test_the_refusal_is_one_line_naming_the_name():
    assert name_holders.bind_refusal("builder") == WORDS.format(q="builder")
    assert "\n" not in name_holders.bind_refusal("builder")


@pytest.mark.parametrize(("state", "held"), [
    (modules.PRESENT, True), (modules.BROKEN, True), (modules.ABSENT, False),
])
def test_installed_is_any_state_of_the_module_but_absent(monkeypatch, state, held):
    announced_as(monkeypatch, state)
    assert name_holders.connector_installed() is held


# --------------------------------------------------------------------------- binds


@pytest.mark.parametrize("name", [ME, CALL, APP])
def test_an_ordinary_kind_is_refused_and_the_mail_waits_for_the_connector(holder, name):
    link = connector_link(name)
    assert_held_refusal(refused(name=name, global_=True, adapter="claude-shim"), name)
    assert name not in holder.daemon.bindings
    mid = str(holder.post_as("planner@proj-a", [name], "for the connector").id)
    link.start()
    try:
        assert wait_until(lambda: link.bound)
        assert holder.daemon.bindings[name].adapter == kinds.CONNECTOR_KIND
        assert wait_until(lambda: mid in link.buffer)
    finally:
        link.stop()


@pytest.mark.parametrize("name", [ME, CALL, APP])
def test_after_a_daemon_restart_the_name_is_still_held_and_the_connector_binds(holder,
                                                                              name):
    link = connector_link(name)
    link.start()
    try:
        assert wait_until(lambda: link.bound)
        holder.daemon.stop()
        holder.daemon = Daemon(holder.record, clock=holder.clock,
                               start_trim_thread=False).start()
        assert_held_refusal(refused(name=name, global_=True, adapter="claude-shim"), name)
        assert wait_until(lambda: link.bound and name in holder.daemon.bindings)
        assert holder.daemon.bindings[name].adapter == kinds.CONNECTOR_KIND
        assert_held_refusal(refused(name=name, global_=True, adapter="claude-shim"), name)
    finally:
        link.stop()


@pytest.mark.parametrize("scope", ["", "global"])
@pytest.mark.parametrize("name", [ME, CALL, APP])
def test_the_name_asked_for_in_the_global_scope_is_held(holder, name, scope):
    assert_held_refusal(refused(name=name, scope=scope, adapter="claude-shim"), name)


@pytest.mark.parametrize("name", [ME, CALL, APP])
def test_the_name_asked_for_with_no_scope_is_held(holder, name):
    assert_held_refusal(refused(name=name, adapter="claude-shim"), name)


@pytest.mark.parametrize("name", [ME, CALL, APP])
def test_the_same_name_in_another_scope_binds(holder, name):
    answer = bind(name=name, scope="proj-a", adapter="claude-shim")
    assert answer["identity"]["qualified"] == f"{name}@proj-a"


@pytest.mark.parametrize("name", [ME, CALL, APP])
def test_without_the_connector_module_an_ordinary_kind_binds_the_name(rig, monkeypatch,
                                                                     name):
    announced_as(monkeypatch, modules.ABSENT)
    write_config(None, LISTED)
    assert bind(name=name, global_=True, adapter="claude-shim")["identity"][
        "qualified"] == name


@pytest.mark.parametrize("name", [ME, CALL, APP])
def test_with_the_connector_module_installed_and_broken_the_name_is_held(rig, monkeypatch,
                                                                        name):
    announced_as(monkeypatch, modules.BROKEN)
    write_config(None, LISTED)
    assert_held_refusal(refused(name=name, global_=True, adapter="claude-shim"), name)


@pytest.mark.parametrize("name", [ME, CALL, APP])
def test_every_kind_but_the_connector_is_refused_a_held_name(holder, name):
    others = [kind for kind in holder.daemon.kinds.names() if kind != kinds.CONNECTOR_KIND]
    assert others
    for kind in others:
        exc = refused(name=name, global_=True, adapter=kind)
        assert_held_refusal(exc, name)
    c = DaemonClient(daemon_socket()).connect()
    try:
        c.bind(name=name, global_=True, adapter=kinds.CONNECTOR_KIND)
        assert holder.daemon.bindings[name].adapter == kinds.CONNECTOR_KIND
    finally:
        c.close()


def test_every_kind_binds_a_free_name(holder):
    for n, kind in enumerate(holder.daemon.kinds.names()):
        free = f"free-{n}"
        assert bind(name=free, global_=True, adapter=kind)["identity"]["qualified"] == free


def test_the_connector_kind_is_never_refused_by_the_check_whatever_name_it_asks(holder):
    for name in ("builder", ME, CALL):
        c = DaemonClient(daemon_socket()).connect()
        try:
            assert c.bind(name=name, global_=True,
                          adapter=kinds.CONNECTOR_KIND)["identity"]["qualified"] == name
        finally:
            c.close()


def test_an_auto_named_bind_is_never_held(holder):
    write_config(None, '[connector]\nidentities = ["agent-1"]\n')
    assert bind(adapter="claude-shim")["identity"]["qualified"].startswith("agent-")


def test_a_config_changed_while_the_daemon_runs_counts_at_the_next_bind(holder):
    assert bind(name="planner", global_=True)["identity"]["qualified"] == "planner"
    write_config(None, '[connector]\nidentities = ["planner"]\n')
    assert_held_refusal(refused(name="planner", global_=True), "planner")
    assert bind(name=CALL, global_=True)["identity"]["qualified"] == CALL
    write_config(None, LISTED)
    assert bind(name="planner", global_=True)["identity"]["qualified"] == "planner"


def test_a_live_binding_of_a_name_that_becomes_held_stays(holder):
    c = DaemonClient(daemon_socket()).connect()
    try:
        c.bind(name="builder", global_=True, adapter="claude-shim")
        write_config(None, '[connector]\nidentities = ["builder"]\n')
        assert_held_refusal(refused(name="builder", global_=True), "builder")
        assert holder.daemon.bindings["builder"].adapter == "claude-shim"
        assert c.call("max_id") is not None
        assert "builder" in holder.daemon.bindings
    finally:
        c.close()


def test_an_unreadable_config_holds_nothing_and_logs_one_line(holder, caplog):
    write_config(None, "[connector\nthis is not toml\n")
    with caplog.at_level(logging.WARNING, logger="comms.daemon"):
        assert bind(name=ME, global_=True, adapter="claude-shim")["identity"][
            "qualified"] == ME
    lines = [r for r in caplog.records
             if "no name is held for the connector" in r.getMessage()]
    assert len(lines) == 1
    assert "\n" not in lines[0].getMessage()


def test_a_reserved_row_in_the_config_keeps_the_reserved_rows_words(holder):
    reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config())
    write_config(None, '[connector]\nidentities = ["console"]\n')
    exc = refused(name="console", global_=True, adapter="claude-shim")
    assert exc.code == wire.NAME_RESERVED
    assert "no session binds it" in str(exc) and "held for the connector" not in str(exc)
    state = api.identity_state("console")
    assert (state.state, state.module) == ("reserved", "launcher")


# --------------------------------------------------------------------------- identity_state


@pytest.mark.parametrize("name", [ME, CALL, APP])
def test_identity_state_answers_reserved_for_the_connector_while_unbound(holder, name):
    got = api.identity_state(name)
    assert (got.qualified, got.state, got.module, got.registered) == (
        name, "reserved", "connector", False)


def test_identity_state_answers_reserved_for_a_standing_held_name(holder):
    got = api.identity_state("herald")
    assert got.state == "standing"
    write_config(None, '[connector]\nidentities = ["herald"]\n')
    got = api.identity_state("herald")
    assert (got.state, got.module, got.registered) == ("reserved", "connector", False)


def test_identity_state_answers_held_while_the_connector_has_the_name(holder):
    c = DaemonClient(daemon_socket()).connect()
    try:
        c.bind(name=ME, global_=True, adapter=kinds.CONNECTOR_KIND)
        got = api.identity_state(ME)
        assert (got.state, got.holder.adapter) == ("held", kinds.CONNECTOR_KIND)
    finally:
        c.close()


def test_identity_state_is_todays_answer_without_the_connector_module(rig, monkeypatch):
    announced_as(monkeypatch, modules.ABSENT)
    write_config(None, LISTED)
    assert api.identity_state(ME).state == "free"
    assert api.identity_state("herald").state == "standing"


def test_identity_state_is_todays_answer_with_an_unreadable_config(holder):
    write_config(None, "[connector\nthis is not toml\n")
    assert api.identity_state(ME).state == "free"
    assert api.identity_state("herald").state == "standing"
