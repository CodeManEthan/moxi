"""Resolve the account one launcher request runs under.

The core owns the account list. This module owns only the launch order and keeps the
resolved environment in the launch row, so a replay does not consult the caller's
current profile variable or a later version of the list.
"""

from __future__ import annotations

import dataclasses
import os
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from moxi import accounts as core_accounts
from moxi import harnesses

from . import catalog, presets, usage_client

ACCOUNT = "account"
ACCOUNT_ENV = "account_env"
ACCOUNT_SOURCE = "account_source"
INHERITED_PROFILE_DIR = "inherited_profile_dir"
UNLISTED = "unlisted"


@dataclass(frozen=True)
class Choice:
    """One resolved launch account and the environment change that selects it."""

    id: str  # noqa: A003 -- the account setting's own key
    harness: str
    env: Mapping[str, str | None]
    source: str
    home: str | None = None
    selected: usage_client.Selected | None = None


class UnknownAccount(catalog.Refused):
    """An account id names no account available to this harness."""

    code = "account"

    def __init__(self, account_id: str, harness: str, ids: list[str], *, legacy=False):
        listed = ", ".join(ids) if ids else "none"
        if legacy:
            problem = (f"account {account_id!r} is not in the core {harness} accounts "
                       "list and usage cannot resolve it")
            hint = ("configure the core accounts list, install moxi-usage with that "
                    "account, or leave account out")
        else:
            problem = f"no listed {harness} account is named {account_id!r}"
            hint = f"use one of: {listed}"
        super().__init__(ACCOUNT, problem, hint)


def configured(harness: str, env: Mapping[str, str] | None = None) -> list[Any]:
    """The configured core accounts of ``harness`` (never its implicit account)."""
    return [account for account in core_accounts.configured(env)
            if account.harness == harness]


def _source(name: str | None, *, row: str = ACCOUNT) -> str:
    if name == presets.TYPED:
        return "the command"
    if name == presets.PRESET:
        return f"the preset's {row}"
    if name == presets.DEFAULTS:
        return f"[defaults].{row}"
    if name == presets.LEFT_OUT:
        return f"the left-out {row}"
    return row


def _from_id(account_id: str, harness: str, env: Mapping[str, str] | None, *,
             source: str, usage_api: Any = ..., selected=None) -> Choice:
    rows = configured(harness, env)
    if rows:
        account = next((row for row in rows if row.id == account_id), None)
        if account is None:
            raise UnknownAccount(account_id, harness, [row.id for row in rows])
        return Choice(account.id, harness, MappingProxyType(core_accounts.env_for(account)),
                      source, str(account.home_dir) if account.home_dir is not None else None)

    # Before this harness has core rows, ids retain the usage-backed meaning they had.
    try:
        old = selected or usage_client.select(harness, account_id, api=usage_api, env=env)
    except (LookupError, ValueError) as exc:
        raise UnknownAccount(account_id, harness, [], legacy=True) from exc
    if old is None:
        raise UnknownAccount(account_id, harness, [], legacy=True)
    change = {} if old.variable is None else {old.variable: old.value}
    return Choice(old.id, harness, MappingProxyType(change), source, old.value, old)


def _from_profile(harness: str, profile: str, env: Mapping[str, str] | None, *,
                  source: str) -> Choice:
    account = core_accounts.account_for_path(harness, profile, env)
    if account is not None:
        return Choice(account.id, harness, MappingProxyType(core_accounts.env_for(account)),
                      source, str(account.home_dir) if account.home_dir is not None else None)
    facts = harnesses.built_in().get(harness) or harnesses.known(env).get(harness)
    change = ({facts.own_dir_env: profile}
              if facts is not None and facts.own_dir_env else {})
    return Choice(UNLISTED, harness, MappingProxyType(change), source, profile)


def choose(resolved, env: Mapping[str, str] | None = None, *,
           rotation_account: str | None = None, usage_api: Any = ...,
           selected: usage_client.Selected | None = None) -> Choice:
    """Choose a typed account, preset pin, rotation pin, or the core default."""
    values, sources, harness = resolved.values, resolved.sources, resolved.harness
    account_id = str(values.get(ACCOUNT) or "")
    account_source = sources.get(ACCOUNT)
    if account_id and account_source == presets.TYPED:
        return _from_id(account_id, harness, env, source="the command",
                        usage_api=usage_api, selected=selected)

    profile = str(values.get("profile_dir") or "")
    if account_id:
        return _from_id(account_id, harness, env,
                        source=_source(account_source), usage_api=usage_api,
                        selected=selected if rotation_account == account_id else None)
    if profile:
        return _from_profile(harness, profile, env,
                             source=_source(sources.get("profile_dir"), row="profile_dir"))
    if rotation_account:
        return _from_id(rotation_account, harness, env,
                        source="the rotation entry's usage_account", usage_api=usage_api,
                        selected=selected)

    account = core_accounts.default(harness, env)
    if account is None:
        return Choice(UNLISTED, harness, MappingProxyType({}), "the harness default")
    return Choice(account.id, harness, MappingProxyType(core_accounts.env_for(account)),
                  "the accounts list's default",
                  str(account.home_dir) if account.home_dir is not None else None)


def apply(resolved, env: Mapping[str, str] | None = None, *,
          choice: Choice | None = None,
          caller_env: Mapping[str, str] | None = None, **kwargs):
    """Return ``resolved`` with its account and replay-safe environment recorded."""
    choice = choice or choose(resolved, env, **kwargs)
    values = dict(resolved.values)
    values[ACCOUNT] = choice.id
    values[ACCOUNT_ENV] = dict(choice.env)
    values[ACCOUNT_SOURCE] = choice.source

    facts = harnesses.built_in().get(choice.harness) \
        or harnesses.known(env).get(choice.harness)
    variable = facts.own_dir_env if facts is not None else None
    inherited_env = caller_env if caller_env is not None else env
    inherited_env = os.environ if inherited_env is None else inherited_env
    inherited = inherited_env.get(variable) if variable else None
    inherited_account = (core_accounts.account_for_path(
        choice.harness, inherited, inherited_env)
                         if inherited else None)
    inherited_id = inherited_account.id if inherited_account is not None else UNLISTED
    if inherited and inherited_id != choice.id:
        values[INHERITED_PROFILE_DIR] = inherited
    else:
        values.pop(INHERITED_PROFILE_DIR, None)

    sources = {**resolved.sources, ACCOUNT: resolved.sources.get(ACCOUNT, presets.FILLED)}
    return dataclasses.replace(resolved, values=MappingProxyType(values),
                               sources=MappingProxyType(sources))


def conflict(values: Mapping[str, object], harness: str,
             env: Mapping[str, str] | None = None) -> tuple[str, str] | None:
    """A configured-list conflict between a profile pin and an account id, if any."""
    account_id = str(values.get(ACCOUNT) or "")
    profile = str(values.get("profile_dir") or "")
    if not account_id and not profile:
        return None
    rows = configured(harness, env)
    if not rows:
        return None
    ids = [row.id for row in rows]
    if account_id and account_id not in ids:
        return (f"account {account_id!r} names no listed {harness} account",
                f"use one of {', '.join(ids)}")
    if not (account_id and profile):
        return None
    found = core_accounts.account_for_path(harness, profile, env)
    profile_id = found.id if found is not None else UNLISTED
    if profile_id == account_id:
        return None
    return (f"profile_dir names account {profile_id}, but account names {account_id}",
            "make profile_dir and account name the same account, or keep one of them")


def pin_id(values: Mapping[str, object], harness: str,
           env: Mapping[str, str] | None = None) -> str | None:
    """The account a preset pin names, without applying a default."""
    account_id = str(values.get(ACCOUNT) or "")
    if account_id:
        return account_id
    profile = str(values.get("profile_dir") or "")
    if not profile:
        return None
    found = core_accounts.account_for_path(harness, profile, env)
    return found.id if found is not None else UNLISTED


def raw_conflict(values: Mapping[str, object], harness: str,
                 env: Mapping[str, str] | None = None) -> tuple[str, str] | None:
    """A profile/account disagreement, including before the list is configured."""
    account_id = str(values.get(ACCOUNT) or "")
    profile = str(values.get("profile_dir") or "")
    if not (account_id and profile):
        return None
    found = core_accounts.account_for_path(harness, profile, env)
    profile_id = found.id if found is not None else UNLISTED
    if profile_id == account_id:
        return None
    return (f"profile_dir names account {profile_id}, but account names {account_id}",
            "make profile_dir and account name the same account, or keep one of them")


__all__ = ["ACCOUNT", "ACCOUNT_ENV", "ACCOUNT_SOURCE", "Choice",
           "INHERITED_PROFILE_DIR", "UNLISTED", "UnknownAccount", "apply", "choose",
           "configured", "conflict", "pin_id", "raw_conflict"]
