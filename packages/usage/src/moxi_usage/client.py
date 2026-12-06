"""The account and store facts usage gives an optional launcher client."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

from moxi.paths import Layout

from . import accounts, settings

ACCOUNT_ENV = "MOXI_USAGE_ACCOUNT"
STATE_HOME_ENV = "MOXI_USAGE_STATE_HOME"


@dataclass(frozen=True, slots=True)
class AccountHome:
    """One launch account and the harness-home override that selects it."""

    usage_account_id: str
    harness: str
    variable: str | None
    value: str | None
    source_root: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def account_home(harness: str, usage_account: str | None = None, *,
                 env: Mapping[str, str] | None = None) -> AccountHome:
    """Select one account for a launcher entry and return its non-secret home selector.

    An explicit id must belong to ``harness``. An entry without an id remains compatible
    while the harness has at most one configured account; two configured accounts require
    an explicit id even when one is the default.
    """
    current = settings.current(env)
    configured = [account for account in accounts.configured(current, env=env)
                  if account.harness == harness]
    if usage_account is None:
        if len(configured) > 1:
            choices = ", ".join(account.id for account in configured)
            raise accounts.AmbiguousAccount(
                f"{harness} has several configured usage accounts ({choices}); set "
                "usage_account on its rotation entry")
        account = accounts.compatibility(harness, current, env=env)
    else:
        account = accounts.by_id(usage_account, current, env=env)
        if account.harness != harness:
            raise ValueError(
                f"usage account {usage_account!r} belongs to {account.harness}, not "
                f"{harness}")

    from moxi import harnesses as harness_table

    facts = harness_table.known(env).get(harness)
    variable = facts.own_dir_env if facts is not None and facts.own_dir_env else None
    value = None
    if account.home != "default":
        if variable is None:
            raise ValueError(
                f"{harness} has no own-directory variable, so launcher cannot select "
                f"usage account {account.id!r}")
        value = accounts.home_path_value(account.home, env)
    return AccountHome(account.id, harness, variable, value, account.source_root)


def state_home(*, env: Mapping[str, str] | None = None) -> str:
    """The canonical usage state directory this process resolves."""
    return str(Layout("usage").state_dir(env))


__all__ = ["ACCOUNT_ENV", "STATE_HOME_ENV", "AccountHome", "account_home", "state_home"]
