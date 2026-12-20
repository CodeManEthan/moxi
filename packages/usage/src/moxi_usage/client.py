"""The account and store facts usage gives an optional launcher client."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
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

    An explicit id must belong to ``harness``. Without an id, the account is the core
    accounts list's default (`moxi.accounts`) once that list has a row of ``harness``;
    before, an entry without an id stays compatible while the harness has at most one
    configured usage account, and two require an explicit id even when one is the
    default. The variable and its value are the core's rule (`moxi.accounts.env_for`).
    """
    from moxi import accounts as core

    current = settings.current(env)
    listed = any(account.harness == harness for account in core.configured(env))
    if usage_account is None:
        configured = [account for account in accounts.configured(current, env=env)
                      if account.harness == harness]
        if not listed and len(configured) > 1:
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
    if listed:
        launch_account = core.by_id(account.id, env)
        assert launch_account is not None
    else:
        home_dir = (None if account.home == core.DEFAULT_HOME
                    else Path(accounts.home_path_value(account.home, env)))
        launch_account = core.Account(account.id, harness, account.name,
                                      account.home, home_dir)
    selector = core.env_for(launch_account)
    if not selector:
        if account.home != core.DEFAULT_HOME:
            raise ValueError(
                f"{harness} has no own-directory variable, so launcher cannot select "
                f"usage account {account.id!r}")
        return AccountHome(account.id, harness, None, None, account.source_root)
    ((variable, value),) = selector.items()
    if value is not None:
        value = accounts.normalize(value, env)
    return AccountHome(account.id, harness, variable, value, account.source_root)


def state_home(*, env: Mapping[str, str] | None = None) -> str:
    """The canonical usage state directory this process resolves."""
    return str(Layout("usage").state_dir(env))


__all__ = ["ACCOUNT_ENV", "STATE_HOME_ENV", "AccountHome", "account_home", "state_home"]
