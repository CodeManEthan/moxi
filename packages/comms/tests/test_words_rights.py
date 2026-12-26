"""`words_rights.from_connector`: whether a message an adapter holds carries the operator's
exact words from one of the connector's names. The payloads are the daemon's own, of
messages in the record."""

from __future__ import annotations

import logging
import sqlite3

import pytest
from conftest import write_config
from test_api_operator_words import APP, BODY, LINE, RELAY, held, relays, stand, store

from moxi_comms import words_rights


@pytest.fixture
def backend():
    return "local"


def counts(rig, name: str, body: str = BODY) -> bool:
    msg = rig.post_as(name, ["planner@proj-a"], body)
    return words_rights.from_connector(rig.daemon._payload_of(msg.id))


def test_the_connectors_standing_name_counts(rig):
    stand(APP)
    held(rig, APP)
    assert counts(rig, APP) is True


def test_a_second_connector_name_counts(rig):
    write_config(None, f'[connector]\nidentity = "{APP}"\nidentities = ["{RELAY}"]\n')
    stand(RELAY)
    held(rig, RELAY)
    assert counts(rig, RELAY) is True


def test_the_connectors_name_that_was_not_standing_when_it_sent_does_not_count(rig):
    held(rig, APP)
    msg = rig.post_as(APP, ["planner@proj-a"], BODY)
    stand(APP)
    assert words_rights.from_connector(rig.daemon._payload_of(msg.id)) is False


def test_a_message_comms_cannot_verify_does_not_count(rig):
    stand(APP)
    held(rig, APP)
    msg = rig.post_as(APP, ["planner@proj-a"], BODY)
    store("UPDATE messages SET author_kind = 'webhook', author_display = ? WHERE id = ?",
          APP, int(msg.id))
    payload = rig.daemon._payload_of(msg.id)
    assert (payload["author"]["name"], payload["author"]["attribution"]) == (
        APP, "labeled")
    assert words_rights.from_connector(payload) is False


@pytest.mark.parametrize("body", [
    "The operator said yes.", f"{LINE}\nand that was all",
    'A note.\n::words {"said": "Yes."}'], ids=["none", "not-last", "broken"])
def test_a_message_whose_words_line_does_not_read_does_not_count(rig, body):
    stand(APP)
    held(rig, APP)
    assert counts(rig, APP, body) is False


def test_a_name_that_only_relays_words_does_not_count(rig):
    """`[words] from` lets a name carry the operator's words for `api.operator_words`;
    it isn't the operator's app."""
    relays(RELAY)
    stand(RELAY)
    held(rig, RELAY)
    assert counts(rig, RELAY) is False


def test_a_config_that_cannot_be_read_counts_for_nothing_and_is_logged(rig, caplog):
    stand(APP)
    held(rig, APP)
    msg = rig.post_as(APP, ["planner@proj-a"], BODY)
    payload = rig.daemon._payload_of(msg.id)
    write_config(None, '[words]\nfrom = ["bad name"]\n')
    with caplog.at_level(logging.WARNING, logger="comms.words"):
        assert words_rights.from_connector(payload) is False
    assert msg.id in caplog.text and "words.from" in caplog.text


def test_a_history_that_cannot_be_read_counts_for_nothing_and_is_logged(
        rig, monkeypatch, caplog):
    stand(APP)
    held(rig, APP)
    msg = rig.post_as(APP, ["planner@proj-a"], BODY)
    payload = rig.daemon._payload_of(msg.id)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(words_rights.attribution_mod, "tier_at", broken)
    with caplog.at_level(logging.WARNING, logger="comms.words"):
        assert words_rights.from_connector(payload) is False
    assert msg.id in caplog.text and "disk I/O error" in caplog.text
