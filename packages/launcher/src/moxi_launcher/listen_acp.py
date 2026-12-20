"""The ACP launch-log recorder: what turns' ACP host tells the launcher of a launch.

turns calls it at `ready` and at `interaction`, in the session's endpoint process.
For a launch this endpoint holds (`listeners.claim`) whose target is `acp`:

- at the first `ready` of a connection, one `acp.initialize` event: the detail the
  host's initialize gave, bounded and redacted by `initialize_detail` (the selected
  protocol version, the agent info, the capability names only, the auth method ids,
  the sign-in kind, and the launch row's posture read back);
- at a closed interaction, one `acp.interaction` event: its kind, the chosen
  option's kind, who answered and how it closed, by `interaction_detail`. Never the
  tool input, the question's text, a title, a schema or a credential.
"""

from __future__ import annotations

import json

from . import listeners, store

#: The launch-log event of one ACP connection's initialize.
INITIALIZE = "acp.initialize"
#: The launch-log event of one answered ACP interaction.
INTERACTION = "acp.interaction"


def initialize_detail(raw: object, *, posture: object) -> dict:
    """The bounded, redacted detail of one `acp.initialize` event, from the host's
    initialize detail `raw` and the launch row's `posture`.

    Only the fields the launch log keeps are taken, each as a plain value: capability
    entries are names, auth entries are ids, and the agent info keeps its name,
    title and version. The capability names are trimmed from the end until the
    encoded detail fits `store.DETAIL_CAP`, so no name is cut in half and nothing
    else the agent sent (a credential among it) is ever recorded."""
    given = raw if isinstance(raw, dict) else {}
    info = given.get("agentInfo")
    detail: dict = {
        "protocolVersion": given.get("protocolVersion"),
        "agentInfo": ({key: info[key] for key in ("name", "title", "version")
                       if isinstance(info, dict) and isinstance(info.get(key), str)}
                      if isinstance(info, dict) else {}),
        "capabilities": _names(given.get("capabilities")),
        "authMethods": _names(given.get("authMethods")),
        "signIn": given.get("signIn") if isinstance(given.get("signIn"), str) else None,
        "posture": posture if isinstance(posture, str) else None,
    }
    while len(json.dumps(detail).encode()) > store.DETAIL_CAP and detail["capabilities"]:
        detail["capabilities"].pop()
    return detail


def interaction_detail(record: object) -> dict:
    """The bounded, redacted detail of one `acp.interaction` event: the interaction's
    kind, the chosen option's kind, who answered (`by`) and how it closed (`how`).
    The record's title, detail, options, schema and tool input are never taken."""
    given = record if isinstance(record, dict) else {}
    return {
        "kind": given.get("kind") if isinstance(given.get("kind"), str) else None,
        "optionKind": (given.get("chosen_kind")
                       if isinstance(given.get("chosen_kind"), str) else None),
        "by": given.get("by") if isinstance(given.get("by"), str) else None,
        "how": given.get("how") if isinstance(given.get("how"), str) else None,
    }


def _names(value: object) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return sorted({str(item) for item in value if isinstance(item, str) and item})


def observe(event) -> None:
    """Record an ACP launch's initialize or answered interaction. Answers nothing."""
    conn = listeners.open_store()
    if conn is None:
        return
    try:
        row = listeners.claim(event, conn)
        if row is None or row.target != "acp":
            return
        if event.event == "ready":
            raw = getattr(event, "acp_initialize", None)
            if raw is None:
                return
            if any(seen.kind == INITIALIZE for seen in store.events(conn, row.request_id)):
                return
            store.add_event(conn, INITIALIZE,
                            initialize_detail(raw, posture=row.posture),
                            request_id=row.request_id,
                            session_id=getattr(event, "session_id", None) or row.session_id)
        elif event.event == "interaction":
            record = getattr(event, "interaction", None)
            if not isinstance(record, dict) or record.get("closed_at") is None:
                return
            store.add_event(conn, INTERACTION, interaction_detail(record),
                            request_id=row.request_id,
                            session_id=getattr(event, "session_id", None) or row.session_id)
    finally:
        conn.close()
    return None


__all__ = ["INITIALIZE", "INTERACTION", "initialize_detail", "interaction_detail", "observe"]
