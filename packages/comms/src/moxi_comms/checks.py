"""comms' own doctor checks (the announcement's `DOCTOR`) and the daemon's health (its
`HEALTH`).

The rows of comms' tools read the running daemon's own answer (`mcp_endpoint`) and
comms.db's `mcp_tokens`; they never try the port themselves, and import nothing of the
MCP libraries.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Mapping

MODULE = "comms"
#: comms' daemon, as its announcement declares it among its `DAEMONS`.
DAEMON = "daemon"
#: Seconds the daemon gets to answer a check.
ASK_WAIT = 2.0
#: The window the `mcp tokens` row counts revocations over, in seconds.
REVOKED_WINDOW = 24 * 3600
#: How to restart comms' daemon when the services module is installed.
RESTART = "moxi services restart comms/daemon"
#: How to restart it without services where the core names no unit for it here (no
#: supervisor): the unit by what it is, since unit names are the core's to build.
SUPERVISOR_RESTART = ("restart the unit `moxi install comms` wrote for comms/daemon with "
                      "its supervisor (systemctl --user restart on systemd)")
#: The words of a live session that has lost its tool token.
RELAUNCH = "Relaunch that session to give it comms' tools"
#: The words of a session whose adapter is gone.
STOPPED_FIX = ("Give that session a prompt, which starts a new adapter for it; if its "
               "line says none could bind, relaunch the session")
#: The words of a row that a restart of comms' delivery daemon cures.
RESTART_WORDS = "Restart Comms' delivery daemon"
#: The words when comms' socket unit holds the port and this daemon runs outside it.
SUPERVISED = "Stop this daemon and start it through its service"

#: `ask()` gives the daemon's `mcp_endpoint` answer, or None when no daemon answers.
Ask = Callable[[], Mapping | None]


def doctor_rows(env=None) -> list:
    """The queue owner, the Claude account a ring runs as when one is named, the move of
    comms 0.2's files and what it left, the reserved names (which also revokes a granted
    sender whose claim has ended), comms' tools, each session whose adapter is gone, each
    binding of a seat's name with no launch of that seat (`seat_mark_rows`), then
    one `told: <module>` row per module the teller has a record for
    (`teller.doctor_rows`), then a row for each message sent into a terminal that hasn't
    shown it whose notice reached nobody (`unseen.doctor_rows`)."""
    from . import reserved, teller, unseen
    from .store import upgrade_0_2

    return (queue_owner_rows(env) + ring_account_rows(env) + upgrade_0_2.doctor_rows(env)
            + reserved.doctor_rows(env) + mcp_rows(env=env) + adapter_rows(env=env)
            + seat_mark_rows(env=env) + teller.doctor_rows(env) + unseen.doctor_rows(env))


def ring_account_rows(env=None) -> list:
    """`[connector] account`: no row when it is empty (the ring runs as the default Claude
    account), `ok` when the core lists it as a Claude account, and `fail` when it names
    none or the list can't be read, since no ring runs then (`ring.ring_env`)."""
    from moxi.doctor import Row

    from . import config, ring

    try:
        account = config.load(env).connector.account
    except config.ConfigError:
        return []                          # the queue owner's row names the config's fault
    if not account:
        return []
    _child, why = ring.ring_env(account, env)
    if why is None:
        return [Row(MODULE, "ring account", "ok", f"{account}, a listed Claude account")]
    if "; the core's accounts list can't be read (" in why:
        problem = "Comms could not read Moxi's Claude accounts, so no ring runs"
        words = "Use the error in the details to fix Moxi's accounts settings"
    else:
        problem = "The Claude account named for rings is not one the core lists, so no ring runs"
        words = ("Use moxi config set comms connector.account with a Claude account's "
                 "id from moxi config moxi, or set it empty for the default")
    return [Row(MODULE, "ring account", "fail", f"{why}, so no ring runs",
                problem=problem, fix_words=words)]


def queue_owner_rows(env=None) -> list:
    """The configured queue notice owner: off when empty, warn when not standing."""
    from moxi.doctor import Row

    from . import config, directory

    try:
        owner = config.load(env).policy.queue_owner
    except config.ConfigError as exc:
        problem = ("Comms' queue owner setting is invalid" if exc.key == "policy.queue_owner"
                   else "Comms could not load its configuration")
        words = (f"For {exc.key}, {exc.fix}" if exc.key
                 else exc.fix[:1].upper() + exc.fix[1:])
        return [Row(MODULE, "queue owner", "fail", f"the setting is invalid: {exc}",
                    exc.fix, problem=problem, fix_words=words)]
    if not owner:
        return [Row(MODULE, "queue owner", "off",
                    "policy.queue_owner is empty, so queue notices have no owner copy",
                    "moxi config set comms policy.queue_owner NAME")]
    held = directory.provisioned([owner], env=env)
    if held is None:
        return [Row(MODULE, "queue owner", "warn",
                    f"{owner}; comms.db cannot be read, so its standing is unknown",
                    problem="Comms could not read its store, so the queue owner's "
                            "standing is unknown",
                    fix_words="Run the comms doctor checks again",
                    fix_command=["moxi", "doctor", "comms"])]
    if owner not in held:
        return [Row(MODULE, "queue owner", "warn",
                    f"{owner} is not a standing identity, so anyone could take the name",
                    problem="The queue owner is not a standing identity, so anyone "
                            "could take the name",
                    fix_words=f"Make {owner} a standing identity",
                    fix_command=["moxi-comms-provision", "--standing", owner])]
    return [Row(MODULE, "queue owner", "ok", f"{owner}, a standing identity")]


def adapter_rows(*, env=None, proc=None) -> list:
    """An `adapter: <identity>` fail row for each session whose comms adapter is gone
    while the session runs (`claimfile.gone_records`): its mail has stopped until a new
    adapter binds it, one the daemon starts at once (`adapters.respawn.Respawner`) or the
    session's next start or prompt starts (`listener.respawn_gone_adapter`), or, when
    none can bind, until it is relaunched."""
    from moxi.doctor import Row

    from . import claimfile

    rows = []
    for key, record in claimfile.gone_records(env, proc):
        who = (record.get("claim") or {}).get("qualified") or key
        session = record.get("launch_session") or key
        rows.append(Row(MODULE, f"adapter: {who}", "fail",
                        f"mail has stopped: the comms adapter of session {session} is "
                        "gone while the session runs, so no message reaches it and its "
                        "sends are refused until a new adapter binds it",
                        problem="A running session's Comms adapter is gone, so its "
                                "mail has stopped",
                        fix_words=STOPPED_FIX))
    return rows


def seat_mark_rows(*, env=None, ask: Ask | None = None) -> list:
    """A `seat name: <identity>` warn row for each binding of a seat's name whose launch
    could not be confirmed (the `agents` answer's `seat_mark`), with its reason.
    No row when the daemon doesn't answer; `ask` stands in for its `agents` answer."""
    from moxi.doctor import Row

    from . import name_holders

    answer = ask() if ask is not None else ask_daemon("agents", env)
    rows = []
    for b in (answer or {}).get("bindings") or ():
        mark = name_holders.mark_of(b.get("seat_mark")) if isinstance(b, Mapping) else None
        if mark is None or not b.get("qualified"):
            continue
        if mark.reason == name_holders.LOG_UNREAD:
            problem = "Comms could not read the launch log to verify a seat's binding"
            words = "Run the launcher doctor checks to investigate the unreadable launch log"
            command = ["moxi", "doctor", "launcher"]
        else:
            problem = "A seat's name is bound with no launch of that seat behind it"
            words = f"Once that session has ended, run moxi launcher run --seat {mark.seat}"
            command = None
        rows.append(Row(MODULE, f"seat name: {b['qualified']}", "warn",
                        f"bound, {mark.text}",
                        problem=problem, fix_words=words, fix_command=command))
    return rows


def restart() -> str:
    """The fix of a row that a restart of the daemon cures: services' restart when services
    is installed, else the supervisor's own."""
    from moxi import modules

    present = modules.load("services").state == modules.PRESENT
    return RESTART if present else supervisor_restart()


def restart_parts() -> tuple[str, list[str] | None]:
    """A daemon restart as a doctor row's fix in parts: services' verb or the
    supervisor's own command as `fix_command`, and words alone when the remedy is
    prose or two commands that only help together (a scheduled task's end and run)."""
    from moxi import modules, units

    if modules.load("services").state == modules.PRESENT:
        return RESTART_WORDS, ["moxi", "services", "restart", "comms/daemon"]
    found = units.ids(MODULE, DAEMON)
    backend = units.backend()
    if not found:
        return SUPERVISOR_RESTART[0].upper() + SUPERVISOR_RESTART[1:], None
    if backend == "systemd":
        return RESTART_WORDS, ["systemctl", "--user", "restart", found[-1]]
    if backend == "launchd":
        return RESTART_WORDS, ["launchctl", "kickstart", "-k",
                               f"gui/{os.getuid()}/{found[0]}"]
    if backend == "schtasks":
        return (f"{RESTART_WORDS} with schtasks /End /TN \"{found[0]}\", then "
                f"schtasks /Run /TN \"{found[0]}\"", None)
    return SUPERVISOR_RESTART[0].upper() + SUPERVISOR_RESTART[1:], None


def supervisor_restart() -> str:
    """The supervisor's own restart of the daemon's unit, by the id the core gives that unit
    in this home (`moxi.units.ids`); `SUPERVISOR_RESTART` where it gives none."""
    from moxi import units

    found = units.ids(MODULE, DAEMON)
    backend = units.backend()
    if not found:
        return SUPERVISOR_RESTART
    if backend == "systemd":
        return f"systemctl --user restart {found[-1]}"
    if backend == "launchd":
        return f"launchctl kickstart -k gui/{os.getuid()}/{found[0]}"
    if backend == "schtasks":
        return f'schtasks /End /TN "{found[0]}", then schtasks /Run /TN "{found[0]}"'
    return SUPERVISOR_RESTART


def health():
    """The daemon's `HEALTH` row: it answers on its socket, and whether it serves
    comms' tools (the `mcp endpoint` row says how)."""
    from moxi.doctor import Row

    from .paths import daemon_socket

    where = daemon_socket()
    answer = ask_endpoint()
    if answer is None:
        words, command = restart_parts()
        return Row(MODULE, "daemon", "fail",
                   f"the daemon doesn't answer on {where} within {ASK_WAIT:g} s",
                   problem="Comms' delivery daemon does not answer on its socket",
                   fix_words=words, fix_command=command)
    tools = (f"comms' tools served at {answer.get('url')}" if answer.get("served")
             else f"comms' tools not served ({answer.get('why')})")
    return Row(MODULE, "daemon", "ok", f"answers on {where}; {tools}")


def mcp_rows(*, env=None, ask: Ask | None = None, configured=None,
             now: Callable[[], float] = time.time) -> list:
    """The rows of comms' tools: `mcp endpoint` and `mcp port` from the running daemon,
    when one answers, `mcp tokens` from comms.db, then an `mcp tokens: <identity>` row
    for each live session the daemon names whose token was revoked.

    `configured` is `[mcp]` as the config file reads now (`config.load().mcp`), given by
    a test; `ask` the daemon's answer."""
    rows = []
    answer = ask() if ask is not None else ask_endpoint(env)
    if configured is None:
        configured = _configured(env)
    if answer is not None:
        rows.append(endpoint_row(answer, configured))
        port = port_row(answer, configured)
        if port is not None:
            rows.append(port)
    tokens = tokens_row(env=env, now=now)
    if tokens is not None:
        rows.append(tokens)
    if answer is not None:
        rows.extend(revoked_rows(answer))
    return rows


def revoked_rows(answer: Mapping) -> list:
    """An `mcp tokens: <identity>` warn row for each live session the daemon names
    whose tool token was revoked: it runs on without comms' tools until relaunched."""
    from moxi.doctor import Row

    out = []
    for entry in answer.get("revoked") or ():
        if not isinstance(entry, Mapping) or not entry.get("identity"):
            continue
        out.append(Row(MODULE, f"mcp tokens: {entry['identity']}", "warn",
                       f"a live session whose tool token was revoked "
                       f"({entry.get('why') or 'no reason recorded'}): it has no comms' "
                       "tools",
                       problem="A live session's tool token was revoked, so it runs "
                               "without Comms' tools",
                       fix_words=RELAUNCH))
    return out


def endpoint_row(answer: Mapping, configured=None):
    """The `mcp endpoint` row from the daemon's `mcp_endpoint` answer."""
    from moxi.doctor import Row

    name = "mcp endpoint"
    detail = answer.get("detail") or ""
    if answer.get("served"):
        url = answer.get("url")
        if answer.get("held"):
            return Row(MODULE, name, "ok", f"served at {url}; the supervisor holds the port")
        if sys.platform == "win32":
            return Row(MODULE, name, "ok",
                       f"served at {url}; on Windows no supervisor holds the port while "
                       "the daemon is down, so another local user could take it then: on "
                       "a machine others log on to, set [mcp] enabled = false or keep the "
                       "daemon running")
        return Row(MODULE, name, "warn",
                   f"served at {url} on a port the daemon bound itself, not one the "
                   "supervisor holds: another local user could take the port while the "
                   "daemon is down",
                   problem="Comms' tools serve on a port no supervisor holds, so "
                           "another local user could take it",
                   fix_words="Install Comms' socket unit. If the daemon still runs "
                             "outside its service, stop it and start it through the service",
                   fix_command=["moxi", "install", "comms"])
    why = answer.get("why")
    if why == "disabled":
        if configured is not None and not getattr(configured, "enabled", True):
            return Row(MODULE, name, "off", "[mcp] enabled = false")
        return Row(MODULE, name, "off", "the daemon serves no tools")
    if why == "port-taken":
        return Row(MODULE, name, "fail",
                   f"{detail or 'another process listens on the port'}; every live tool "
                   "token was revoked, so sessions lose comms' tools until relaunched",
                   problem="Another process listens on the port for Comms' tools, "
                           "so sessions lost their tools",
                   fix_words=port_taken_fix(answer.get("unit")))
    if why == "supervised":
        return Row(MODULE, name, "fail",
                   (detail or "comms' socket unit holds the port")
                   + "; no token was revoked",
                   problem="Comms' socket unit holds the port while this daemon "
                           "runs outside it",
                   fix_words=SUPERVISED)
    if why == "bind-failed":
        words, command = restart_parts()
        return Row(MODULE, name, "fail",
                   f"{detail or 'the port could not be bound'}; no token was revoked",
                   problem="The port for Comms' tools could not be bound",
                   fix_words=words, fix_command=command)
    first = detail.splitlines()[0] if detail else "the endpoint didn't start"
    words, command = restart_parts()
    return Row(MODULE, name, "fail", first,
               problem="Comms' tools endpoint did not start",
               fix_words=words, fix_command=command)


def port_taken_fix(unit: str | None) -> str:
    """The `port-taken` row's words, by the state comms' socket unit read after the
    failed bind. `moxi config set` leaves an installed socket unit on its old port, so
    a new port needs `moxi install comms` beside it; with no unit written, it needs
    none. The steps go in the words whole: the port is the person's to choose, and a
    restart or a relaunch alone repairs nothing."""
    if unit in ("inactive", "failed"):
        move = ("Free the port, or moxi config set comms mcp.port N and moxi install "
                "comms, which moves the socket unit to that port")
    elif unit in ("missing", "off"):
        move = "Free the port or moxi config set comms mcp.port N"
    else:
        move = ("Free the port, or moxi config set comms mcp.port N (and moxi install "
                "comms, if comms' socket unit is installed)")
    return f"{move}; then restart Comms' delivery daemon ({restart()}), then relaunch the sessions"


def port_row(answer: Mapping, configured):
    """The `mcp port` row when the daemon serves on another port than `[mcp] port`
    says now, else None."""
    from moxi.doctor import Row

    if not answer.get("served") or configured is None:
        return None
    served = _port_of(answer.get("url"))
    want = getattr(configured, "port", None)
    if served is None or want is None or served == want:
        return None
    if answer.get("held"):
        return Row(MODULE, "mcp port", "warn",
                   f"the socket unit holds port {served}, [mcp] port is {want}: the daemon "
                   f"serves on {served}, and launches get that address",
                   problem="Comms serves on the port its socket unit holds, not "
                           "the configured port",
                   fix_words="Install Comms again to move the socket unit to the "
                             "configured port",
                   fix_command=["moxi", "install", "comms"])
    words, command = restart_parts()
    return Row(MODULE, "mcp port", "warn",
               f"the daemon serves on port {served}, [mcp] port is now {want}: it reads "
               "the port at its start",
               problem="Comms' daemon serves on its old port, not the configured one",
               fix_words=words, fix_command=command)


def tokens_row(*, env=None, now: Callable[[], float] = time.time):
    """The `mcp tokens` row: how many sessions hold a live tool token, and the
    revocations of the last 24 hours by reason. None when comms.db can't be read."""
    import sqlite3

    from moxi.doctor import Row

    from .bindings import TIMESTAMP_FMT
    from .store import StoreRefused
    from .store.open import open_read

    since = time.strftime(  # noqa: MX7 -- a stored UTC stamp
        TIMESTAMP_FMT, time.gmtime(now() - REVOKED_WINDOW))
    try:
        conn = open_read(env=env)
    except (StoreRefused, sqlite3.Error):
        return None
    try:
        live = conn.execute(
            "SELECT COUNT(DISTINCT claim_key) FROM mcp_tokens WHERE revoked_at IS NULL"
        ).fetchone()[0]
        revoked = conn.execute(
            "SELECT revoked_why, COUNT(*) FROM mcp_tokens WHERE revoked_at >= ? "
            "GROUP BY revoked_why ORDER BY revoked_why", (since,)).fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    sessions = f"{live} session{'' if live == 1 else 's'} hold{'s' if live == 1 else ''}"
    text = f"{sessions} a live tool token"
    if revoked:
        text += "; revoked in the last 24 hours: " + ", ".join(
            f"{n} {why}" for why, n in revoked)
    return Row(MODULE, "mcp tokens", "ok", text)


def ask_endpoint(env=None) -> Mapping | None:
    """The running daemon's `mcp_endpoint` answer, or None when none answers."""
    return ask_daemon("mcp_endpoint", env)


def ask_daemon(verb: str, env=None) -> Mapping | None:
    """The running daemon's answer to `verb`, asked with no arguments, or None when none
    answers."""
    from .client import DaemonClient
    from .paths import daemon_socket

    try:
        client = DaemonClient(daemon_socket(env), timeout=ASK_WAIT).connect()
    except Exception:                                            # noqa: BLE001
        return None
    try:
        return client.call(verb, {})
    except Exception:                                            # noqa: BLE001
        return None
    finally:
        client.close()


def _configured(env):
    from . import config

    try:
        return config.load(env).mcp
    except Exception:                                            # noqa: BLE001
        return None


def _port_of(url) -> int | None:
    from urllib.parse import urlsplit

    try:
        return urlsplit(url).port if isinstance(url, str) else None
    except ValueError:
        return None


__all__ = ["ASK_WAIT", "MODULE", "RELAUNCH", "RESTART_WORDS", "REVOKED_WINDOW",
           "STOPPED_FIX", "SUPERVISED",
           "adapter_rows", "doctor_rows", "endpoint_row", "health", "mcp_rows", "port_row",
           "port_taken_fix", "queue_owner_rows", "restart_parts", "revoked_rows",
           "ring_account_rows", "tokens_row"]
