"""Which names an app's sign-in may act as through the connector: the one rule
`refusal` answers, for the mint of a code or key and for the names comms' provider binds.

comms always takes the default identity, `[connector] identity`. It takes another name
only when all of these hold:

* it is a comms name (`NAME_RE`), and not `agent-N` or `auto`, which the daemon gives;
* it isn't the operator's name;
* no module or program holds it to send under: a reserved name that isn't freed, the form
  of a scoped sender's name, or a granted sender's;
* comms' directory has no identity and no binding under it, or comms itself made it for a
  sign-in: its address file exists (`chat_address.known`), which comms writes before it
  first provisions the name.

So no sign-in takes an agent's name or a send-only one.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from moxi.store import StoreError

from . import chat_address, directory
from .config import CommsConfig
from .paths import comms_db
from .scoping import AUTO_WORD, GLOBAL, NAME_RE, OPERATOR_NAME, is_auto_name

log = logging.getLogger("comms.app_names")

#: Why a name is refused while comms' directory can't be read.
UNREADABLE = "comms' directory can't be read now, so comms can't tell who holds it"


def refusal(name: str, cfg: CommsConfig, *, env=None, db_path=None) -> str | None:
    """Why no sign-in acts as `name`, in words that follow the name and end without a
    stop, or None when comms takes it. Reads only. `cfg` is comms' config; `db_path`
    defaults to comms' own store."""
    if name == cfg.connector.identity:
        return None
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        return "it isn't a comms name"
    if is_auto_name(name) or name == AUTO_WORD:
        return "comms' daemon gives that name itself"
    if name in (OPERATOR_NAME, cfg.provision.operator):
        return "it is the operator's name"
    path = Path(db_path or comms_db(env))
    try:
        if not path.exists():
            return None                    # no store yet, so nobody holds it
        conn = directory.connect(path, read_only=True)
    except (OSError, StoreError, sqlite3.Error) as exc:
        return _unreadable(name, exc)
    try:
        return _held(conn, name, env)
    except (OSError, sqlite3.Error) as exc:
        return _unreadable(name, exc)
    finally:
        conn.close()


def _unreadable(name: str, exc: Exception) -> str:
    log.warning("whether comms takes %s couldn't be read: %s", name, exc)
    return UNREADABLE


def _held(conn, name: str, env) -> str | None:
    """Who `conn`'s store says holds the global `name`, or None."""
    from . import grants, reserved, scoped

    row = reserved.lookup(conn, name)
    if row is not None:
        return reserved.bind_refusal(row)
    form = scoped.form_of(conn, name)
    if form is not None:
        return scoped.bind_refusal(form)
    grant = grants.lookup(conn, name)
    if grant is not None:
        return grants.bind_refusal(grant)
    if directory.retired(conn, name, GLOBAL):
        return "it is retired"
    # The rows are read before the address file: comms writes the file first, so a name
    # it is making now never reads as an agent's.
    taken = conn.execute(
        "SELECT 1 FROM identities WHERE name = ? AND scope = ? "
        "UNION ALL SELECT 1 FROM bindings WHERE name = ? AND scope = ? LIMIT 1",
        (name, GLOBAL, name, GLOBAL)).fetchone() is not None
    if taken and not chat_address.known(name, env):
        return "an agent has that name"
    return None


__all__ = ["UNREADABLE", "refusal"]
