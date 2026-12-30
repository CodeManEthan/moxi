"""The launcher's registration with turns for session events (the `moxi.turns.listeners`
group), and the claim every listener runs first.

Standard library only at import, and imports nothing else of the launcher until a listener
is asked: turns' endpoint reads this module when it starts, and imports each function in
its own thread at its first ask.

The ready recorder observes `ready`, `gone` and `load` (its answer is ignored). The
ACP recorder (`listen_acp`) observes `ready` and `interaction` for a launch on the
`acp` target. The
Codex seat listener, the handoff pointer and the line for each child that starts only
when asked answer `start`, the event whose answers turns adds to start context; turns
asks them only when the launcher is on its `start.order`, and joins their answers in the
order below. The handoff prompt listener records new work on `prompt` to lift the
session's handoff prompt mark. The child rows (`listen_children`) fire a launch's
children at its prompts, with the `prompt` row's own bound (`wait_ms`), and end them at a
child's `turn`, a parent's `invocation` and a parent's `gone`; the reminder row
(`remind_after_tool`) adds a child's `parent_reminder` to the parent's tool calls, its
floor keeping turns from asking it on a launch with no such child. The status row
(`listen_status`) answers `after-tool` with one line for each child that sets `status`
and each of that child's own children, while the child's firing is open; its floor keeps
turns from asking it on the main loop of a launch with no such child. The hold
(`listen_handoff.hold`) answers `stop`: a build job's marked run that stops past its stop
mark with no state in its hand-off file is held once, with a line naming that file. The
row beside it (`listen_handoff.describe`) hears each `ready` and `load`, and looks at a
`turn` and a `gone` for a handoff the session wrote.

**A launch belongs to the one session process the launcher started for it.** Each launch
stamps `MOXI_LAUNCHER_REQUEST` into its session's environment, and every process the session
starts inherits it, so the stamp only says which launch a session may belong to. The first
turns endpoint whose event matches what the launcher set on its process claims the launch
(`store.claim`), and from then on only that endpoint's events are recorded or answered. An
endpoint that carries the stamp without claiming it is a session started from inside the
launched one, an agent's own `claude -p` say, and every listener ignores it: no ids, no
state, no instructions, no pointer, no pick. Listeners run in the session's endpoint
process, so the endpoint is named by its own pid and start time.

An endpoint serves its session for the endpoint's own life, and a session may outlive it:
Claude Code starts a new endpoint for the same session when its plugins reload, and the
new one raises `load` as soon as it learns its session id. **A held Claude launch moves
only to an endpoint whose parent process is the launch's own `claude`** (the row's `pid`
and `pid_started`), once the endpoint that held it has ended (`store.claim`). Every
endpoint Claude Code starts for a session is a direct child of that session's `claude`,
so the launch follows its session across a reload and any `/clear` after it. A session
started from inside the launched one runs in another `claude` process, its endpoint a
child of that one, so it never takes the launch, whatever session id it names: no
session id moves a Claude claim. Each endpoint names its parent by pid and start time,
read once (`endpoint_parent`). A Codex launch is claimed again by a session id it is
known by.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Mapping

LISTENERS = (
    (("ready", "gone", "load"), "moxi_launcher.listen_ready:observe"),
    (("start",), "moxi_launcher.listen_codex:answer"),
    (("start",), "moxi_launcher.listen_handoff:answer"),
    (("stop",), "moxi_launcher.listen_handoff:hold"),
    (("ready", "load", "turn", "gone"), "moxi_launcher.listen_handoff:describe"),
    (("start",), "moxi_launcher.listen_children:start"),
    (("prompt",), "moxi_launcher.handoff_prompt:on_prompt"),
    (("prompt",), "moxi_launcher.listen_children:prompt",
     {"wait_ms": "moxi_launcher.listen_children:wait_ms",
      "recent_turns": "moxi_launcher.listen_children:recent_turns_wanted"}),
    (("after-tool",), "moxi_launcher.listen_children:after_tool",
     {"reply_text": "moxi_launcher.listen_children:reply_text_wanted"}),
    (("after-tool",), "moxi_launcher.listen_children:remind_after_tool",
     {"floor": "moxi_launcher.listen_children:remind_floor"}),
    (("turn",), "moxi_launcher.listen_children:turn",
     {"reply_text": "moxi_launcher.listen_children:reply_text_wanted"}),
    (("invocation",), "moxi_launcher.listen_children:invocation"),
    (("after-tool",), "moxi_launcher.listen_status:after_tool",
     {"floor": "moxi_launcher.listen_status:floor"}),
    (("gone",), "moxi_launcher.listen_children:gone"),
    (("ready", "interaction"), "moxi_launcher.listen_acp:observe"),
    (("ready",), "moxi_launcher.writing_rules:on_ready"),
)

#: The launch's stamp: the request id of the launch that started the session.
REQUEST_ENV = "MOXI_LAUNCHER_REQUEST"
#: Set on a relaunch, whose handoff comes in its first turn.
RELAUNCH_ENV = "MOXI_LAUNCHER_RELAUNCH"
#: How long a listener waits for the launch log's write lock, in seconds. turns bounds
#: every listener of an event together (two seconds by default), and a listener holds the
#: lock for one short write.
STORE_TIMEOUT = 1.0

_me: tuple[int, str] | None = None
_parent: tuple[int, object] | None = None
_me_lock = threading.Lock()


def endpoint_id() -> str:
    """This endpoint process, as the claim names it: its pid and start time.

    Read once per process and kept, so a later event in the same process names it the
    same way even when the system's boot time read moves.
    """
    global _me
    pid = os.getpid()
    with _me_lock:
        if _me is None or _me[0] != pid:
            from moxi import proc

            ident = proc.identity(pid)
            _me = (pid, f"{pid}@{ident.started:.6f}" if ident else str(pid))
        return _me[1]


def endpoint_parent():
    """This endpoint process's parent, as a `moxi.proc.ProcId` (its pid and start time),
    or None when it can't be read.

    Read once per process and kept, like `endpoint_id`: an endpoint whose parent changes
    is ending anyway (turns' endpoint ends on a change of parent).
    """
    global _parent
    pid = os.getpid()
    with _me_lock:
        if _parent is None or _parent[0] != pid:
            from moxi import proc

            _parent = (pid, proc.identity(os.getppid()))
        return _parent[1]


def event_env(event) -> Mapping[str, str]:
    """The session's environment as the event carries it, else this process's."""
    env = getattr(event, "env", None)
    return env if env else dict(os.environ)


def open_store():
    """The launch log, opened for a listener; None when it was never made."""
    from moxi import store as core_store

    from . import store

    try:
        return store.connect(create=False, timeout=STORE_TIMEOUT)
    except core_store.StoreTooNew:
        raise
    except core_store.StoreError:
        return None


def claim(event, conn):
    """The launch row this event's endpoint holds, claiming it when it is free, or None.

    None when the session carries no launcher stamp, when the launch is unknown, and when
    the launch is another endpoint's: a nested session's, or the launched session's own
    while the endpoint that held it has not ended yet.
    """
    from . import store

    request_id = event_env(event).get(REQUEST_ENV)
    if not request_id or conn is None:
        return None
    return store.claim(conn, request_id, harness=event.harness,
                       session_id=getattr(event, "session_id", None),
                       endpoint=endpoint_id(), parent=endpoint_parent())


__all__ = ["LISTENERS", "REQUEST_ENV", "RELAUNCH_ENV", "STORE_TIMEOUT", "claim", "endpoint_id",
           "endpoint_parent", "event_env", "open_store"]
