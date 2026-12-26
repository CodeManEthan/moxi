"""`api.operator_words`: whose words line counts as the operator's words, by who sent the
message and what its name was bound as at that moment."""

from __future__ import annotations

import sqlite3

import pytest
from conftest import wait_until, write_config

from moxi import config as moxi_config
from moxi_comms import api, directory, name_holders, words, words_rights
from moxi_comms.paths import comms_db

APP, RELAY, OTHER = "claude-app", "relay", "herald"
SAID = ('Yes, "B" first.', "ship it 🚀", "да, 好的")
ASKED = "Which lands first – “A” or “B”?"
LINE = words.compose(words.Words(SAID, ASKED))
BODY = f"The operator answered.\n\n{LINE}"


@pytest.fixture
def backend():
    return "local"


def store(sql: str, *params) -> list:
    conn = directory.connect(comms_db())
    try:
        with conn:
            return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def stand(name: str) -> None:
    store("INSERT INTO identities(name, scope, status, created_at, kind) "
          "VALUES (?, 'global', 'active', '2026-01-01T00:00:00+00:00', 'agent')", name)


def unstand(name: str) -> None:
    store("DELETE FROM identities WHERE name = ?", name)


def relays(*names) -> None:
    listed = ", ".join(f'"{name}"' for name in names)
    write_config(None, f"[words]\nfrom = [{listed}]\n")


def held(rig, name: str):
    """A session holding the global `name`, bound as the daemon binds it without the
    connector module, so a name the connector acts for binds too."""
    with pytest.MonkeyPatch.context() as absent:
        absent.setattr(name_holders, "connector_installed", lambda: False)
        return rig.shim(name=name, global_=True)


def let_go(rig, shim, name: str) -> None:
    """End `name`'s session and wait until the history holds no open binding of it."""
    shim.stop()
    assert wait_until(lambda: name not in rig.daemon.bindings and not store(
        "SELECT 1 FROM bindings WHERE qualified = ? AND released_at IS NULL", name))


def read(rig, name: str, body: str = BODY):
    return api.operator_words(rig.post_as(name, ["planner@proj-a"], body).id)


def refused(got, *parts) -> None:
    assert got.found and (got.said, got.asked) == (None, None), got
    for part in parts:
        assert part in got.why, got.why


# --------------------------------------------------------------------------- who counts

def test_the_connectors_standing_name_counts(rig):
    stand(APP)
    held(rig, APP)
    got = read(rig, APP)
    assert (got.found, got.said, got.asked, got.why) == (True, SAID, ASKED, None)
    assert (got.author, got.tier, got.attribution) == (APP, "standing", "verified")
    assert got.timestamp and got.senders == (APP,)


def test_a_configured_standing_name_counts_and_the_question_is_optional(rig):
    relays(RELAY)
    stand(RELAY)
    held(rig, RELAY)
    got = read(rig, RELAY, '::words {"said": ["Yes."]}')
    assert (got.said, got.asked, got.why) == (("Yes.",), None, None)


def test_a_body_with_windows_line_ends_counts(rig):
    stand(APP)
    held(rig, APP)
    assert read(rig, APP, f"A note.\r\n{LINE}\r\n").said == SAID


def test_a_second_connector_name_counts(rig):
    write_config(None, f'[connector]\nidentity = "{APP}"\nidentities = ["{RELAY}"]\n')
    stand(RELAY)
    held(rig, RELAY)
    got = read(rig, RELAY)
    assert (got.found, got.said, got.asked, got.why) == (True, SAID, ASKED, None)
    assert (got.author, got.tier, got.attribution) == (RELAY, "standing", "verified")
    assert got.senders == (APP, RELAY)


def test_the_senders_are_the_connectors_names_then_the_settings(rig):
    write_config(None, f'[connector]\nidentity = "phone"\nidentities = ["call", "{RELAY}"]\n'
                       f'[words]\nfrom = ["{RELAY}", "phone", "desk@acme", "{RELAY}"]\n')
    held(rig, OTHER)
    got = read(rig, OTHER)
    assert got.senders == ("phone", "call", RELAY, "desk@acme")
    refused(got, "herald sent it", "phone or call or relay or desk@acme")


def test_another_standing_name_does_not_count(rig):
    held(rig, OTHER)
    got = read(rig, OTHER)
    assert got.tier == "standing"
    refused(got, f"{OTHER} sent it", APP)


def test_a_message_comms_cannot_verify_does_not_count(rig):
    stand(APP)
    held(rig, APP)
    msg = rig.post_as(APP, ["planner@proj-a"], BODY)
    store("UPDATE messages SET author_kind = 'webhook', author_display = ? WHERE id = ?",
          APP, int(msg.id))
    got = api.operator_words(msg.id)
    assert got.attribution == "labeled"
    refused(got, f"can't verify that {APP} sent it")


# --------------------------------------------------------------------------- when it was sent

def test_a_configured_name_that_is_not_standing_does_not_count(rig):
    relays(RELAY)
    held(rig, RELAY)
    got = read(rig, RELAY)
    assert got.tier == "chosen"
    refused(got, "not bound as a standing identity", f"--standing {RELAY}")


def test_standing_counts_from_the_binding_the_message_was_sent_under(rig):
    """Making the name standing changes neither an older message nor the binding its
    session already holds; the next session's messages count, and go on counting once
    the name is no longer standing."""
    relays(RELAY)
    first = held(rig, RELAY)
    old = rig.post_as(RELAY, ["planner@proj-a"], BODY)
    rig.clock.advance(10)
    stand(RELAY)
    same_session = rig.post_as(RELAY, ["planner@proj-a"], BODY)
    assert api.attributed(old.id)["author"]["tier"] == "standing", \
        "attributed reads the name as it is now"
    let_go(rig, first, RELAY)
    rig.clock.advance(10)
    held(rig, RELAY)
    new = rig.post_as(RELAY, ["planner@proj-a"], BODY)
    for msg in (old, same_session):
        refused(api.operator_words(msg.id), "it was chosen")
    assert api.operator_words(new.id).said == SAID
    unstand(RELAY)
    assert api.operator_words(new.id).said == SAID


@pytest.mark.parametrize("before, after, counts", [
    (True, True, True), (True, False, False), (False, True, False)])
def test_two_bindings_in_one_second_count_only_when_both_are_standing(
        rig, before, after, counts):
    """The history's stamps are whole seconds, so a release and a new binding in one
    second both cover a message of that second."""
    relays(RELAY)
    if before:
        stand(RELAY)
    let_go(rig, held(rig, RELAY), RELAY)
    if before != after:
        (stand if after else unstand)(RELAY)
    held(rig, RELAY)
    got = read(rig, RELAY)
    assert len(store("SELECT 1 FROM bindings WHERE qualified = ? AND bound_at = ?",
                     RELAY, got.timestamp)) == 2
    if counts:
        assert (got.said, got.tier) == (SAID, "standing")
    else:
        assert got.tier == "chosen"
        refused(got, "not bound as a standing identity")
    rig.clock.advance(5)
    assert (read(rig, RELAY).said == SAID) is after


def test_a_binding_the_history_never_recorded_does_not_count(rig, monkeypatch):
    """A history write that failed leaves no row, and the name's standing row now says
    nothing of then: the reason and the cure are their own."""
    stand(APP)
    monkeypatch.setattr(rig.daemon.binding_history, "bind", lambda **kw: None)
    held(rig, APP)
    got = read(rig, APP)
    assert (got.tier, got.attribution) == ("unknown", "verified")
    refused(got, "no record of the session", "send it again", "restart comms' daemon")
    assert "--standing" not in got.why


# --------------------------------------------------------------------------- the operator

def test_the_operators_message_counts_only_with_a_words_line(rig):
    sent = rig.post_as_operator(["planner@proj-a"], BODY)
    got = api.operator_words(sent.id)
    assert (got.said, got.asked, got.tier) == (SAID, ASKED, "operator")
    plain = rig.post_as_operator(["planner@proj-a"], "Yes.\n\nQuestion: is that right?")
    refused(api.operator_words(plain.id), "doesn't end in a ::words line")


# --------------------------------------------------------------------------- no words, no message

@pytest.mark.parametrize("body, why", [
    ("The operator said yes.", "doesn't end in a ::words line"),
    (f"{LINE}\nand that was all", "doesn't end in a ::words line"),
    ('A note.\n::words {"said": "Yes."}', "isn't a valid one")])
def test_a_relay_with_no_words_line_says_so(rig, body, why):
    stand(APP)
    held(rig, APP)
    refused(read(rig, APP, body), why)


def test_a_message_the_record_does_not_hold_is_not_found(rig):
    got = api.operator_words("4611686018427399999")
    assert (got.found, got.said, got.author) == (False, None, None)
    assert "4611686018427399999" in got.why and got.senders == (APP,)


def test_with_the_daemon_down_it_is_offline(rig):
    rig.daemon.stop()
    with pytest.raises(api.DaemonOffline):
        api.operator_words("4611686018427387905")


def test_a_history_that_cannot_be_read_is_an_error_and_not_an_answer(rig, monkeypatch):
    stand(APP)
    held(rig, APP)
    msg = rig.post_as(APP, ["planner@proj-a"], BODY)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(words_rights.attribution_mod, "tier_at", broken)
    with pytest.raises(api.DaemonError, match="history can't be read.*disk I/O error"):
        api.operator_words(msg.id)


def test_a_config_that_cannot_be_read_is_an_error(rig):
    write_config(None, '[words]\nfrom = ["bad name"]\n')
    with pytest.raises(moxi_config.ConfigError, match="words.from"):
        api.operator_words("4611686018427387905")
