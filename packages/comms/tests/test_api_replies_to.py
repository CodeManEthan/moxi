"""`api.replies_to`: the replies one name sent to another in answer to one message, read
through the daemon's `replies_to` query, against a live rig on the local backend."""

from __future__ import annotations

import pytest
from conftest import wait_until

from moxi_comms import api

ASKER, ANSWERER, OTHER = "claude-app", "planner@proj-a", "main@proj-b"


@pytest.fixture
def backend():
    return "local"


def post(rig, to, text, *, author=ANSWERER, reply_to=None) -> str:
    return str(rig.post_as(author, to, text, reply_to=reply_to).id)


def test_the_read_returns_the_authors_replies_to_the_identity_oldest_first(rig):
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    sent = post(rig, [ANSWERER], "may I?", author=ASKER)
    post(rig, ["operator"], "for the human", reply_to=sent)
    post(rig, [ASKER], "not the one asked", author=OTHER, reply_to=sent)
    post(rig, [ASKER], "no re:")
    first = post(rig, [ASKER], "yes", reply_to=sent)
    second = post(rig, ["operator", ASKER], "and yes again", reply_to=sent)
    assert wait_until(lambda: second in rig.daemon.sent_by_id)

    got = api.replies_to(ASKER, sent, ANSWERER)
    assert isinstance(got, tuple)
    assert [m["message_id"] for m in got] == [first, second]
    assert [m["text"] for m in got] == ["yes", "and yes again"]
    assert got[0]["reply_to"] == sent
    assert got[0]["author"]["name"] == ANSWERER
    assert got[0]["author"]["attribution"] == "verified"
    assert got[0]["timestamp"]
    # An id passed as an int reads the same; another name, or the reply's own id, has none.
    assert [m["message_id"] for m in api.replies_to(ASKER, int(sent), ANSWERER)] == [
        first, second]
    assert api.replies_to("lead@proj-a", sent, ANSWERER) == ()
    assert api.replies_to(ASKER, second, ANSWERER) == ()


def test_a_malformed_ask_raises_the_daemons_refusal(rig):
    for identity, reply_to, author in ((ASKER, "x", ANSWERER), ("", "1", ANSWERER),
                                       (ASKER, "1", "")):
        with pytest.raises(api.DaemonError, match="replies_to"):
            api.replies_to(identity, reply_to, author)


class _OlderDaemon:
    """A connection to a daemon whose hello lists no `connector` capability."""

    capabilities = frozenset({"mcp"})
    closed = False

    def call(self, *_a, **_kw):
        raise AssertionError("an older daemon is not asked")

    def close(self):
        self.closed = True


def test_a_daemon_without_the_read_raises_with_the_restart(monkeypatch):
    older = _OlderDaemon()
    monkeypatch.setattr(api, "_daemon", lambda _deadline: older)
    monkeypatch.setattr(api._checks, "restart", lambda: "restart-the-daemon")
    with pytest.raises(api.DaemonError) as raised:
        api.replies_to(ASKER, "1", ANSWERER)
    assert "doesn't offer the replies read" in str(raised.value)
    assert "restart-the-daemon" in str(raised.value)
    assert older.closed
