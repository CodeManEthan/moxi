"""Closing the connector's door: the steps `moxi connector disable` and the page's Shut off
both take.

    revoke_every_grant(by=...)   every sign-in and key revoked, with a `revoke` row
    switch_off(by=...)           the switch set false; the core applies the units

Nothing here writes to stdout, which a page server's threads share: the core prints the
units it applies, and a caller that wants those lines (the verb) catches them around its
own call. A failure is raised, not printed: each caller words it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

MODULE = "connector"

log = logging.getLogger("moxi.connector.shut")


@dataclass(frozen=True)
class Revoked:
    """What `revoke_every_grant` did: `count`, the live grants it revoked, and `row_error`,
    the exception that kept its `revoke` row out of the call log, else None."""

    count: int
    row_error: Exception | None = None


def _store():
    from . import grants, settings

    return grants.Store(days=int(settings.load()["refresh_days"]))


def revoke_every_grant(*, by: str) -> Revoked:
    """Revoke every grant in the grants file, each with `revoked_by` `by`, and write one
    `revoke` row when any was live. Writes nothing when there is no file. Raises
    `ValueError` when the file doesn't parse and `OSError` when it can't be written; the
    row is not needed for the revoke to stand, so its failure is returned, not raised."""
    from . import calllog

    count = _store().revoke_all(by=by)
    if not count:
        return Revoked(0)
    try:
        calllog.event(calllog.CallLog(), "revoke", all=True, by=by, count=count)
    except Exception as exc:  # noqa: BLE001 - the revoke stands without its row
        log.warning("the revoke couldn't be written to the call log (%s)", type(exc).__name__)
        return Revoked(count, exc)
    return Revoked(count)


def switch_off(*, by: str) -> list:
    """Set the connector's switch false through `moxi.config.set_value`, which writes the
    file and applies the daemon's units under the core lock, waiting for that lock with
    no limit. Returns the core's `moxi.units.Applied` list. Raises `ConfigError`."""
    from moxi import config

    return config.set_value(MODULE, "enabled", value=False, by=by)


__all__ = ["MODULE", "Revoked", "revoke_every_grant", "switch_off"]
