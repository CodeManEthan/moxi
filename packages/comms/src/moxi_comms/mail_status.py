"""`moxi comms status`: one session's mail, as its adapter and the daemon know it.

Which session: with no `--session`, the caller's own, the claim socket
`MOXI_COMMS_CLAIM_SOCKET` names (as `moxi comms whoami` finds it); with `--session ID`, the
session whose claim file records ID as its launch session, or as the harness session its
adapter runs. With none found it refuses, exit `REFUSED`.

What it shows, after the name the session holds and its state (the claim socket's
`state`): the mail queued for the name (the daemon's `agents` read, `waiting`), the replies
the session owes and the last refusal its adapter was given (the claim socket's `mail`).
A part that is gone reads unknown, and the verb still exits `OK` once it has shown the
session: the adapter's two lines when its socket doesn't answer, the queue when the daemon
isn't running. Only an adapter that has no `mail` method reads as older than this comms;
one whose `mail` answer fails says so. In `--json`, `mail_known` says whether `owed` and
`last_refusal` came from the adapter, and `adapter_note` why not when they didn't.

After the session come a line for each app name (`ConnectorConfig.name_set`, past the
configured names) that the connector has bound for a chat app's sign-in, with how much
mail waits unread for it, as the daemon's `agents` read says; `--json` has them in
`app_identities`. There is none while the daemon doesn't answer, or no app is signed in.
"""

from __future__ import annotations

import json
import time

from moxi import exit as moxi_exit

from . import claimfile, claimhold, kinds
from .client import DaemonError, DaemonOffline, VersionMismatch
from .paths import OutsideRuntime
from .roster_view import waited

#: The refusal when no adapter is known for the session asked about.
NO_ADAPTER = "no comms adapter is known for this session"
#: What the adapter's lines read when its claim socket doesn't answer.
ADAPTER_GONE = "unknown: the adapter is gone"
#: What the queue line reads when the daemon doesn't answer.
DAEMON_DOWN = "unknown: the comms daemon is not running"
#: What the adapter's lines read when it answers `state` but has no `mail` method: it
#: was started by a comms older than the op.
NO_MAIL_OP = ("unknown: this session's adapter is older than this comms; relaunch the "
              "session")
#: What the adapter's lines read when its `mail` answer is a failure; `{}` is its error.
MAIL_FAILED = "unknown: the adapter could not read its mail ({})"

#: Each adapter kind's harness name in the core harness table.
HARNESSES = {
    "antigravity": "antigravity",
    "claude-shim": "claude",
    "codex": "codex",
    "copilot": "copilot",
    "grok": "grok",
    "muse": "muse",
    "opencode": "opencode",
    "pi": "pi",
}

#: Why a debt owes, by the branch it owes through (`owed.owing_branch`).
WHY_WORDS = {"operator": "the operator's message", "director": "a director's ask",
             "peer": "a peer's ask"}


def run(ctx, *, session: str | None = None, as_json: bool = False) -> int:
    """Show one session's mail: the caller's own, or `session`'s. Exit `OK` once a
    session is shown, `REFUSED` when none is found."""
    try:
        found = _find(ctx.env, session)
    except OutsideRuntime as exc:
        ctx.say(f"{exc} Nothing was asked.")
        return moxi_exit.REFUSED
    if found is None:
        ctx.say(NO_ADAPTER)
        return moxi_exit.REFUSED
    path, record = found
    report = _read(ctx, path, record)
    if report is None:
        ctx.say(NO_ADAPTER)
        return moxi_exit.REFUSED
    if as_json:
        ctx.say(json.dumps({key: report[key] for key in
                            ("name", "state", "kind", "queued", "owed", "last_refusal",
                             "mail_known", "adapter_note", "adapter_gone",
                             "daemon_running", "app_identities")}))
    else:
        for line in (*render(report, now=ctx.clock()),
                     *app_lines(report["app_identities"])):
            ctx.say(line)
    return moxi_exit.OK


def _find(env, session: str | None):
    """(claim socket path, its claim file's record or None) for the session asked
    about, or None when no adapter is known for it. Raises `OutsideRuntime` for a
    `MOXI_COMMS_CLAIM_SOCKET` that is no claim socket of this comms."""
    if session is None:
        path = claimhold.socket_from_env(env)
        if path is None:
            return None
        at = claimhold.record_at(path, env)
        return path, (at[1] if at else None)
    if not session:
        # An empty id is the claim file's "runs no session" mark, never a session.
        return None
    matches = [record for _key, record in claimfile.all_records(env)
               if session in (record.get("launch_session"), record.get("running_session"))
               and record.get("socket")]
    if not matches:
        return None
    live = [record for record in matches if claimfile.is_live(record)]
    record = (live or matches)[0]
    return record["socket"], record


def _read(ctx, path, record) -> dict | None:
    """What `run` shows, as data; None when neither the adapter nor its claim file
    says what the session holds."""
    report = {"name": None, "state": None, "kind": None, "queued": None, "owed": None,
              "last_refusal": None, "mail_known": False, "adapter_gone": False,
              "daemon_running": False, "adapter_note": None, "queued_note": None,
              "app_identities": []}
    try:
        state = claimhold.call(path, "state", timeout=_timeout(ctx))
    except claimhold.AdapterMismatch as exc:
        state, report["adapter_note"] = None, "unknown: " + str(exc).replace(
            " Nothing was sent.", "")
    except claimhold.ClaimUnreachable:
        state = None
        report["adapter_gone"] = True
        report["adapter_note"] = ADAPTER_GONE
    if state is not None and state.get("ok"):
        report.update(name=state.get("claim_name"), state=state.get("state"),
                      kind=state.get("kind"))
    elif record is not None:
        claim = record.get("claim") or {}
        report.update(name=claim.get("qualified"), state=record.get("state"),
                      kind=record.get("kind"))
    else:
        return None
    if report["adapter_note"] is None:
        try:
            mail = claimhold.call(path, "mail", timeout=_timeout(ctx))
        except claimhold.MethodUnknown:
            report["adapter_note"] = NO_MAIL_OP
        except claimhold.AdapterMismatch as exc:
            report["adapter_note"] = "unknown: " + str(exc).replace(" Nothing was sent.", "")
        except claimhold.ClaimUnreachable:
            # It answered `state` and went away before `mail`.
            report["adapter_gone"] = True
            report["adapter_note"] = ADAPTER_GONE
        else:
            if mail.get("ok"):
                report["mail_known"] = True
                report["owed"] = mail.get("owed")
                report["last_refusal"] = mail.get("last_refusal")
            else:
                report["adapter_note"] = MAIL_FAILED.format(mail.get("error") or "no reason")
    _read_queue(ctx, report)
    return report


def _read_queue(ctx, report) -> None:
    """The mail waiting for the session's name, from the daemon's `agents` read."""
    try:
        client = ctx.daemon()
    except VersionMismatch as exc:
        report["queued_note"] = f"unknown: {exc}"
        return
    except DaemonOffline:
        report["queued_note"] = DAEMON_DOWN
        return
    try:
        info = client.call("agents")
    except (DaemonOffline, DaemonError) as exc:
        report["queued_note"] = f"unknown: the comms daemon did not answer ({exc})"
        return
    finally:
        client.close()
    report["daemon_running"] = True
    report["app_identities"] = app_identities(info, _app_only(ctx))
    row = (info.get("waiting") or {}).get(report["name"]) if report["name"] else None
    report["queued"] = ({"count": int(row.get("count") or 0), "oldest": row.get("oldest")}
                        if row else {"count": 0, "oldest": None})


def _app_only(ctx) -> frozenset:
    """The app names comms acts for beside its configured ones; none when comms' config
    can't be read."""
    from . import config

    try:
        connector = config.load(env=ctx.env).connector
    except config.ConfigError:
        return frozenset()
    return frozenset(connector.name_set) - frozenset(connector.names)


def app_identities(info, app_names) -> list[dict]:
    """Each of `app_names` the connector has bound for a chat app's sign-in, by name,
    with its `unread` mail: the rows queued for the name or handed to its binding and not
    yet read."""
    waiting = info.get("waiting") or {}
    rows = []
    for b in info.get("bindings") or ():
        name = b.get("qualified")
        if b.get("adapter") != kinds.CONNECTOR_KIND or name not in app_names:
            continue
        queued = int((waiting.get(name) or {}).get("count") or 0)
        rows.append({"name": name, "unread": max(queued, int(b.get("handed") or 0))})
    return sorted(rows, key=lambda row: row["name"])


def app_lines(rows: list[dict]) -> list[str]:
    """A line for each row of `app_identities`."""
    return [f"app identity {row['name']}: bound through the connector, {row['unread']} "
            "unread" for row in rows]


def _timeout(ctx) -> float:
    return 5.0 if ctx.deadline is None else ctx.deadline


def render(report: dict, *, now: float) -> list[str]:
    """The text form: the name and state, then one line each for queued, owed and the
    last refusal, each owed reply on a line of its own under its count."""
    name = report["name"]
    head = (f"{name} ({report['state']})" if name
            else f"this session holds no comms name ({report['state']})")
    lines = [head]
    queued = report["queued"]
    if report["queued_note"] is not None:
        lines.append(f"queued: {report['queued_note']}")
    elif not name:
        lines.append("queued: none (no name to queue for)")
    elif not queued or not queued["count"]:
        lines.append("queued: none")
    else:
        count = queued["count"]
        words = "1 message" if count == 1 else f"{count} messages"
        oldest = queued.get("oldest")
        lines.append(f"queued: {words}, the oldest from {when(oldest, now)}"
                     if oldest is not None else f"queued: {words}")
    if report["adapter_note"] is not None:
        lines.append(f"owed replies: {report['adapter_note']}")
        lines.append(f"last refusal: {report['adapter_note']}")
        return lines
    owed = report["owed"]
    if owed is None:
        from moxi.harnesses import display_name

        kind = report["kind"]
        name = HARNESSES.get(kind, kind)
        lines.append(f"owed replies: not tracked for {display_name(name)}")
    elif not owed:
        lines.append("owed replies: none")
    else:
        lines.append(f"owed replies: {len(owed)}")
        for row in owed:
            delivered = row.get("delivered_at")
            at = f", delivered {when(delivered, now)}" if delivered is not None else ""
            lines.append(f"  msg {row['message_id']} from {row.get('author')}{at}: "
                         f"{WHY_WORDS.get(row.get('why'), row.get('why'))}")
    refusal = report["last_refusal"]
    if refusal:
        lines.append(f"last refusal: {refusal.get('words')} "
                     f"({when(refusal.get('at'), now)})")
    else:
        lines.append("last refusal: none")
    return lines


def when(at, now: float) -> str:
    """`2026-11-26 10:42, 5m ago`: a shown moment and how long ago it was."""
    try:
        at = float(at)
    except (TypeError, ValueError):
        return "an unknown time"
    from moxi import times

    return f"{times.moment(at)}, {waited(now - at)} ago"


__all__ = ["ADAPTER_GONE", "DAEMON_DOWN", "HARNESSES", "MAIL_FAILED", "NO_ADAPTER",
           "NO_MAIL_OP", "WHY_WORDS", "render", "run", "when"]
