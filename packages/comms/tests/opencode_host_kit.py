"""A hosted OpenCode adapter over a fake turns session, for tests that used the old
OpenCode adapter as a vehicle for behaviour every hosted adapter shares.

The session is `fake_turns.FakeSession` with OpenCode's harness name and the
capabilities turns' OpenCode host offers (no `steer`: a prompt posted during a turn
is taken at that turn's next step). OpenCode's own reads (`db path`, `debug config`)
are stubbed, so no `opencode` binary runs.
"""

from __future__ import annotations

import itertools
import json

from fake_turns import FakeSession, fake_find

from moxi_comms.adapters import opencode_roster
from moxi_comms.adapters.opencode_hosted import OpenCodeHostedAdapter
from moxi_comms.adapters.opencode_roster import OpenCodeAgent

#: The capabilities turns' OpenCode host offers, with the stop handler.
OPENCODE = frozenset({"agents", "compact", "deliver", "keep",
                      "only-if-idle", "stop-handler"})

DEFAULT_MODEL = {"agent": "build", "model": "opencode/minimax-m3.1-flash-free"}


class OpenCodeSession(FakeSession):
    """A fake turns session of the OpenCode harness."""

    harness = "opencode"

    def __init__(self, session_id="ses-1", *, turn_open=False, capabilities=OPENCODE):
        super().__init__(session_id, turn_open=turn_open, capabilities=capabilities)

    def clear(self, session_id="ses-2"):
        """A window's `/new`: a new session, reported as a clear ready."""
        self.session_id = session_id
        self.ready("clear")


def run_opencode(db_path="opencode.db", agent_model=DEFAULT_MODEL, *, fail=False):
    """A `run_opencode(args)` stub: (exit code, stdout) for OpenCode's own reads."""

    def run(args):
        if fail:
            return -1, ""
        if args[:2] == ["db", "path"]:
            return 0, f"{db_path}\n"
        if args[:2] == ["debug", "config"]:
            config = {} if agent_model is None else {
                "agent": {agent_model["agent"]: {"model": agent_model["model"]}}}
            return 0, json.dumps(config)
        return -1, ""

    return run


def hosted_adapter(rig, tmp_path, *, qualified="coder@proj-a", session=None,
                   session_id="ses-1", db_path="opencode.db",
                   agent_model=DEFAULT_MODEL, fail_reads=False, **kw):
    """An `OpenCodeHostedAdapter` over a fake session, and that session.

    Extra keyword arguments go to the adapter (for example `autoreconnect`,
    `backoff`, `clock`); `clock` defaults to the rig's clock.
    """
    session = session if session is not None else OpenCodeSession(session_id)
    name, _, scope = qualified.partition("@")
    agent = OpenCodeAgent(
        qualified=qualified, name=name, scope=scope or "proj-a", cwd=str(tmp_path),
        session_file=opencode_roster.session_path(qualified),
        models=["opencode/minimax-m3.1-flash-free"], directors=[])
    kw.setdefault("clock", rig.clock)
    adapter = OpenCodeHostedAdapter(
        agent, find=fake_find(session),
        run_opencode=run_opencode(db_path, agent_model, fail=fail_reads), **kw)
    adapter.fake = session
    return adapter, session


def fast_backoff():
    return itertools.repeat(0.05)
