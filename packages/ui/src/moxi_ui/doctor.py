"""The ui module's rows in `moxi doctor`: the shell, and each page server it started.

Every page server is the shell's child, so the shell reports them. The rows rest on
`health.probe()`, which tries `page.lock` before it reads `page.json`, and never connects
to a port only a socket holds, so a doctor run never starts the shell:

- `shell`: the probe's row (`health.shell_row`). A running shell is also compared with
  the `port` setting: one listening elsewhere is a warn, since the setting applies only
  when the shell next starts or the unit is rewritten. On Windows, when the port is held
  by another program, the logon task's state is its own `logon task` row, so a task that
  keeps failing its bind shows beside the held port.
- `page:<module>`: with the shell answering, from its `/servers` data, each sampled now;
  otherwise from `servers.json`, which the shell rewrites at each child exit. The last
  three starts failed is a fail, with the log's path; a crash in the last hour or a
  sample over the page's budget is a warn; a running server within its budget is ok; one
  not running is off, with its counts. One or two failed starts in a row are no warn of
  their own: the next start tries again, and a third makes the fail.

- `gateway`, `gateway login`, `gateway audit`: the gateway's, from `moxi_ui.gateway.doctor`,
  read from files, settings and the tunnel's record.

The UI module declares no `BUDGETS`: the core would count every page server as the
shell's, so the shell's own budget is compared here, on its own pid only.
"""

from __future__ import annotations

import time
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Any

from moxi import times
from moxi.doctor import Row
from moxi.paths import Layout

from . import cli, config, health
from .starter import SERVERS_FILE, read_servers

__all__ = ["CRASH_WINDOW", "FAILED_IN_ROW", "page_row", "page_rows", "rows", "shell_rows"]

MODULE = "ui"
#: A crash this many seconds old or newer is a warn.
CRASH_WINDOW = 3600.0
#: This many failed starts in a row is a fail.
FAILED_IN_ROW = 3

_wall = time.time


def _setting_port() -> int | None:
    try:
        return config.port()
    except Exception:  # noqa: BLE001 - the core's settings row reports a bad file
        return None


def shell_rows(found: health.Probe) -> list[Row]:
    """The `shell` row for what `probe()` found, and on Windows the logon task's row when
    another program holds the port."""
    row = health.shell_row(found)
    rows = [row]
    if found.state == "running" and found.servers:
        listening = found.servers["shell"].get("port")
        setting = _setting_port()
        if setting is not None and isinstance(listening, int) and listening != setting:
            warn = (f"the shell listens on {listening} and the port setting says {setting}, "
                    "which applies when the shell next starts, or after `moxi install ui` "
                    "under a socket unit")
            detail = f"{row.detail}; {warn}" if row.detail else warn
            fix_words = ("Stop the shell with moxi ui stop, run moxi install ui if it uses "
                         "a socket service, then reopen Moxi with moxi ui open")
            if row.fix_words:
                fix_words = f"{row.fix_words}. {fix_words}"
            rows[0] = Row(MODULE, "shell", "fail" if row.state == "fail" else "warn", detail,
                          problem="The browser shell is listening on a different port than configured",
                          fix_words=fix_words)
    if health._platform() == "win32" and found.state in ("held", "error"):
        task = health.shell_row(health.Probe("down", task=found.task))
        if found.info is not None and found.task is None:
            task = task._replace(
                problem="Moxi could not verify the browser shell and did not check its Windows logon task",
                fix_words="Check the browser shell's logon task in Windows Task Scheduler",
                fix_command=None,
            )
        rows.append(task._replace(name="logon task"))
    return rows


def _at(text: Any) -> float | None:
    if not isinstance(text, str):
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC).timestamp()
    except ValueError:
        return None


def _counts(data: Mapping[str, Any]) -> str:
    parts = [f"{data.get('starts', 0)} starts", f"{data.get('crashes', 0)} crashes"]
    if data.get("last_exit") is not None:
        parts.append(f"last exit {data['last_exit']} at {times.moment(data.get('last_exit_at'))}")
    return ", ".join(parts)


def page_row(data: Mapping[str, Any], *, now: float | None = None,
             log: str | None = None) -> Row:
    """One page server's row, from its `/servers` row or its `servers.json` record (with
    `module` added). `log` is the log path when the data has none."""
    now = _wall() if now is None else now
    module = str(data.get("module"))
    name = f"page:{module}"
    log = data.get("log") if isinstance(data.get("log"), str) else log
    fix_words = f"Read the page server's log at {log}" if log else None
    reason = data.get("reason") if isinstance(data.get("reason"), str) else None
    in_row = data.get("failed_in_row") if isinstance(data.get("failed_in_row"), int) else 0
    if in_row >= FAILED_IN_ROW:
        detail = f"the last {in_row} starts failed" + (f": {reason}" if reason else "")
        if log:
            detail += f"; its log is {log}"
        return Row(MODULE, name, "fail", detail,
                   problem="The page server has failed to start several times in a row",
                   fix_words=fix_words)
    warns = []
    crashed = _at(data.get("last_crash_at"))
    crashed_recently = crashed is not None and now - crashed <= CRASH_WINDOW
    if crashed_recently:
        warns.append(f"crashed at {times.moment(data['last_crash_at'])}"
                     + (f" ({reason})" if reason and not in_row else ""))
    sample = data.get("sample") if isinstance(data.get("sample"), Mapping) else None
    over = health.over_budget(sample, data.get("budget"))
    warns += over
    state = data.get("state")
    running = state in ("running", "starting", "draining") and data.get("pid") is not None
    if running:
        detail = f"{state}: pid {data['pid']}"
        if isinstance(data.get("uptime_s"), (int, float)):
            detail += f", up {health._uptime(data['uptime_s'])}"
        if sample:
            detail += f", {health._sample_text(sample)}"
        opened = data.get("open")
        if isinstance(opened, Mapping):
            detail += (f", {opened.get('requests', 0)} open requests, "
                       f"{opened.get('streams', 0)} streams")
    else:
        detail = f"not running (idle); {_counts(data)}"
    if warns:
        if crashed_recently:
            problem = ("The page server crashed recently and now exceeds its resource limits"
                       if over else "The page server crashed recently")
        else:
            problem = "The page server is using more resources than its limit"
        return Row(MODULE, name, "warn", f"{detail}; " + "; ".join(warns),
                   problem=problem, fix_words=fix_words)
    return Row(MODULE, name, "ok" if running else "off", detail)


def page_rows(found: health.Probe, *, now: float | None = None) -> list[Row]:
    """A row per page server the shell started or recorded: from the `/servers` data when
    the shell answered, else from `servers.json`."""
    if found.state == "running" and found.servers:
        listed = [row for row in found.servers.get("servers") or ()
                  if isinstance(row, Mapping) and isinstance(row.get("module"), str)]
        return [page_row(row, now=now) for row in sorted(listed, key=lambda r: r["module"])]
    records = read_servers(Layout(MODULE).state_dir() / SERVERS_FILE)
    log = str(cli.log_path())
    return [page_row({"module": module, "state": "idle", **record}, now=now, log=log)
            for module, record in sorted(records.items())]


def rows() -> Iterator[Row]:
    """The `DOCTOR` target: the `shell` row (and the logon task's, where it applies),
    one `page:<module>` row per page server, then the gateway's three rows."""
    found = health.probe(wait=health.WAIT)
    yield from shell_rows(found)
    yield from page_rows(found)
    from .gateway import doctor as gateway

    yield from gateway.rows()
