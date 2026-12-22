"""The account and store facts usage gives an optional launcher client."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from moxi.paths import Layout

from . import accounts, harnesses, settings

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


def observed_account(harness: str, *, env: Mapping[str, str] | None = None,
                     launch_env: Mapping[str, str] | None = None) -> AccountHome | None:
    """The account a launch is observed under: the one its sessions root belongs to.

    The root is the one sessions gives ``harness`` under ``launch_env``, the environment
    the harness is started with (None: ``env``), and it is resolved among the accounts
    read under ``env`` (`accounts.resolve`); the account marked default is never
    evidence. When ``launch_env`` gives the root ``env`` gives, the launch moves nothing,
    so a root set in sessions' config holds, as it does without a ``launch_env``. The
    answer has no home variable and no value: it says which account the
    launch's own home is, and never changes it. None when the root belongs to no
    account or to several, when ``launch_env`` stamps another account
    (`ACCOUNT_ENV`), and for a harness usage reads no sessions of. A stamp in ``env``
    is not read. Raises what reading the config or working out the root raises.
    """
    if harness not in harnesses.SESSIONS:
        return None
    from moxi_sessions import api as sessions

    root_env = env if launch_env is None else launch_env
    found = sessions.root(harness, root_env)
    if launch_env is not None and env is None and found == sessions.root(harness, os.environ):
        found = sessions.root(harness)
    root = accounts.normalize(found, root_env)
    account = accounts.resolve(harness, root, env=env)
    if account is None:
        return None
    stamp = launch_env.get(ACCOUNT_ENV) if launch_env is not None else None
    if stamp and stamp != account.id:
        return None
    return AccountHome(account.id, harness, None, None, account.source_root)


def state_home(*, env: Mapping[str, str] | None = None) -> str:
    """The canonical usage state directory this process resolves."""
    return str(Layout("usage").state_dir(env))


__all__ = ["ACCOUNT_ENV", "STATE_HOME_ENV", "AccountHome", "account_home", "observed_account",
           "state_home"]
