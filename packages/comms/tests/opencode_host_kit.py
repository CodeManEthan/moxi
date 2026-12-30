"""A hosted OpenCode adapter over a fake turns session, for tests that used the old
OpenCode adapter as a vehicle for behaviour every hosted adapter shares.

The session is `fake_turns.FakeSession` with OpenCode's harness name and the
capabilities turns' OpenCode host offers (no `steer`: a prompt posted during a turn
is taken at that turn's next step). It carries the host's report (`cache_source`,
`agent_model`) as turns' session answer gives it, so no `opencode` binary runs.
"""

from __future__ import annotations

import itertools

from fake_turns import FakeSession, fake_find

from moxi_comms.adapters import opencode_roster
from moxi_comms.adapters.opencode_hosted import OpenCodeHostedAdapter
from moxi_comms.adapters.opencode_roster import OpenCodeAgent

#: The capabilities turns' OpenCode host offers, with the stop handler.
OPENCODE = frozenset({"agents", "compact", "deliver", "keep",
                      "only-if-idle", "stop-handler"})

DEFAULT_MODEL = {"agent": "build", "model": "opencode/minimax-m3.1-flash-free"}


class OpenCodeSession(FakeSession):
    """A fake turns session of the OpenCode harness, with the host's report.

    Assigning to `cache_source` or `agent_model` stages the host's next answer;
    the values the adapter reads change only when `refresh()` is called, as a
    real turns session's last `session` answer does. `cache_store` is the store the
    host names, in the answer (`info`) only when given, as an OpenCode 2 host's is."""

    harness = "opencode"

    def __init__(self, session_id="ses-1", *, turn_open=False, capabilities=OPENCODE,
                 cache_source="opencode.db", agent_model=DEFAULT_MODEL, cache_store=None):
        super().__init__(session_id, turn_open=turn_open, capabilities=capabilities)
        #: The host's report, as its last `session` answer carries it, and the
        #: report its next answer will carry.
        self._reported: dict = {}
        self._staged: dict = {}
        if cache_source:
            self._reported["cache_source"] = cache_source
            self._staged["cache_source"] = cache_source
        if agent_model is not None:
            self._reported["agent_model"] = dict(agent_model)
            self._staged["agent_model"] = dict(agent_model)
        if cache_store is not None:
            self._reported["cache_store"] = cache_store
            self._staged["cache_store"] = cache_store
        #: How many times the session was asked for its answer again.
        self.refresh_calls = 0

    @property
    def info(self):
        """The host's report as the last `session` answer carries it."""
        return dict(self._reported)

    @property
    def cache_source(self):
        return self._reported.get("cache_source")

    @cache_source.setter
    def cache_source(self, value):
        if value:
            self._staged["cache_source"] = value
        else:
            self._staged.pop("cache_source", None)

    @property
    def agent_model(self):
        value = self._reported.get("agent_model")
        return dict(value) if isinstance(value, dict) else None

    @agent_model.setter
    def agent_model(self, value):
        if value is not None:
            self._staged["agent_model"] = dict(value)
        else:
            self._staged.pop("agent_model", None)

    def refresh(self):
        """The `session` answer again: the staged report becomes the last answer."""
        self.refresh_calls += 1
        self._reported = {
            key: (dict(value) if isinstance(value, dict) else value)
            for key, value in self._staged.items()}
        return dict(self._reported)

    def clear(self, session_id="ses-2"):
        """A window's `/new`: a new session, reported as a clear ready."""
        self.session_id = session_id
        self.ready("clear")


def hosted_adapter(rig, tmp_path, *, qualified="coder@proj-a", session=None,
                   session_id="ses-1", db_path="opencode.db",
                   agent_model=DEFAULT_MODEL, fail_reads=False, **kw):
    """An `OpenCodeHostedAdapter` over a fake session, and that session.

    Extra keyword arguments go to the adapter (for example `autoreconnect`,
    `backoff`, `clock`); `clock` defaults to the rig's clock.
    """
    if session is None:
        session = OpenCodeSession(
            session_id, cache_source=None if fail_reads else db_path,
            agent_model=None if fail_reads else agent_model)
    name, _, scope = qualified.partition("@")
    agent = OpenCodeAgent(
        qualified=qualified, name=name, scope=scope or "proj-a", cwd=str(tmp_path),
        session_file=opencode_roster.session_path(qualified),
        models=["opencode/minimax-m3.1-flash-free"], directors=[])
    kw.setdefault("clock", rig.clock)
    adapter = OpenCodeHostedAdapter(agent, find=fake_find(session), **kw)
    adapter.fake = session
    return adapter, session


def fast_backoff():
    return itertools.repeat(0.05)
