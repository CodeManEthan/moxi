"""Tracker's doctor rows: the store's privacy, the door and each key's last report."""

import http.client
import sqlite3
import sys
import time
from pathlib import Path

from moxi import times
from moxi.config import ConfigError
from moxi.doctor import Row
from moxi.store import StoreError

from . import keys, settings, store
from .door import SERVER_NAME
from .listen import ADDRESS
from .store import privacy_issue, store_path

_CONNECT_S = 1.0


def rows() -> list[Row]:
    path = store_path()
    if problem := privacy_issue(path):
        return [Row("tracker", "store privacy", "fail", f"{problem}: not private",
                    problem="Tracker cannot verify owner-only access to its store",
                    fix_words="Limit access to your account, then run moxi doctor tracker again",
                    fix_command=_fix_command(problem, is_dir=problem == path.parent))]
    detail = "private" if path.is_file() else "not created yet"
    return [Row("tracker", "store privacy", "ok", f"{path}: {detail}"), *_door_rows()]


def _door_rows() -> list[Row]:
    try:
        config = settings.current()
        with store.reading() as conn:
            stored = keys.read_keys(conn)
    except (ConfigError, OSError, sqlite3.Error, StoreError) as exc:
        return [Row("tracker", "door", "warn", f"could not be read: {exc}",
                    problem="Tracker cannot read the door's settings or keys")]
    port = config["door.port"]
    if not config["door.enabled"]:
        return [Row("tracker", "door", "ok", "off")]
    out = []
    if _answers(port):
        out.append(Row("tracker", "door", "ok", f"on, listening on port {port}"))
    else:
        out.append(Row("tracker", "door", "fail", f"on, but the door did not answer on port {port}",
                       problem="Reports from your phone are not taken in",
                       fix_words="Write and start the door's unit, then run moxi doctor "
                                 "tracker again",
                       fix_command=["moxi", "install", "tracker", "--units-only"]))
    if not stored:
        out.append(Row("tracker", "door keys", "warn", "no key",
                       problem="The door is on with no key, so it admits no report",
                       fix_words="Add a key for your phone with moxi tracker key add"))
    now = time.time()
    for key in stored:
        last = ("no report yet" if key.last_report is None else
                f"last report {times.duration(max(0, now - key.last_report))} ago")
        out.append(Row("tracker", f"door key {key.name}", "ok", last))
    return out


def _answers(port: int) -> bool:
    # A socket held by the supervisor can connect before the daemon can answer.
    conn = http.client.HTTPConnection(ADDRESS, port, timeout=_CONNECT_S)
    try:
        # TRACE is unsupported and does not spend the keyless budget.
        conn.request("TRACE", "/")
        with conn.getresponse() as response:
            return (response.status in (429, 501)
                    and (response.getheader("Server") or "").strip() == SERVER_NAME)
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def _fix_command(path: Path, *, is_dir: bool) -> list[str]:
    if sys.platform != "win32":
        return ["chmod", "700" if is_dir else "600", str(path)]
    literal = "".join(c * 2 if c in "'\u2018\u2019\u201a\u201b" else c for c in str(path))
    inherit = "OICI" if is_dir else ""
    script = (
        f"$path = '{literal}'; "
        "$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value; "
        "$item = Get-Item -LiteralPath $path -ErrorAction Stop; "
        "$access = [System.Security.AccessControl.AccessControlSections]::Access; "
        "$acl = $item.GetAccessControl($access); "
        f"$acl.SetSecurityDescriptorSddlForm(('D:P(A;{inherit};FA;;;' + $sid + ')'), $access); "
        "$item.SetAccessControl($acl)"
    )
    return ["powershell.exe", "-NoProfile", "-Command", script]
