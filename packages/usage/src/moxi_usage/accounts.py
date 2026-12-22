"""Checked usage accounts, source-root attribution, and effective plan values.

The accounts are the core accounts list's (`moxi.accounts`); a `[[usage_account]]` row
adds an account's plan, and names whole accounts only for a harness the core list has
no row of (`configured`). An account is identified by its configured id. Its source
root is the only evidence used to attribute indexed files and limits readings: process
environment, store path and the default account never stand in for a root match. When
no rows are configured for a harness, an implicit account preserves the old one-root
behaviour.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from moxi.config import ConfigError, Settings

from . import harnesses

KEY = "usage_account"
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_FIELDS = frozenset({"id", "name", "harness", "home", "default", "plan"})
#: The fields of a row that the core accounts list decides once it lists the harness.
_CORE_FIELDS = frozenset({"default", "harness", "home", "name"})
_PLAN_FIELDS = frozenset({"tier", "windows", "provider_plan_id", "source",
                          "observed_at"})
_WINDOW_FIELDS = frozenset({"id", "name", "minutes", "allowance", "period",
                            "reset_anchor", "unit"})
#: The provider counters a plan window's `allowance` may be counted in, by harness and
#: unit, each with its period. No harness documents one, so every allowance is refused.
DOCUMENTED_COUNTERS: Mapping[tuple[str, str], str] = {}


@dataclass(frozen=True, slots=True)
class PlanWindow:
    """One provider plan window."""

    id: str
    name: str
    minutes: int
    allowance: float | None = None
    unit: str | None = None
    period: str | None = None
    reset_anchor: float | None = None

    def effective(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "name": self.name,
                               "minutes": self.minutes}
        if self.allowance is not None:
            out["allowance"] = self.allowance
            out["unit"] = self.unit
            if self.period is not None:
                out["period"] = self.period
            if self.reset_anchor is not None:
                out["reset_anchor"] = self.reset_anchor
        return out


@dataclass(frozen=True, slots=True)
class Plan:
    """A configured or detected plan and its effective-facts fingerprint."""

    tier: str | None
    windows: tuple[PlanWindow, ...]
    provider_plan_id: str | None = None
    source: str = "configured"
    observed_at: float | None = None

    @property
    def complete(self) -> bool:
        return self.tier is not None and bool(self.windows)

    @property
    def fingerprint(self) -> str:
        facts = {"tier": self.tier, "provider_plan_id": self.provider_plan_id,
                 "windows": sorted((window.effective() for window in self.windows),
                                   key=lambda item: (item["id"], item["minutes"],
                                                     item["name"]))}
        encoded = json.dumps(facts, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(encoded).hexdigest()

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "tier": self.tier,
            "windows": [window.effective() for window in self.windows],
            "provider_plan_id": self.provider_plan_id,
            "source": self.source,
            "observed_at": self.observed_at,
            "fingerprint": self.fingerprint,
            "complete": self.complete,
        }
        return out


@dataclass(frozen=True, slots=True)
class UsageAccount:
    """One checked account and the normalized root its reader owns."""

    id: str
    name: str
    harness: str
    home: str
    source_root: str
    default: bool
    plan: Plan | None = None
    configured: bool = True
    number: int = 0


class AmbiguousAccount(ValueError):
    """An accountless call has several accounts and no configured default."""


def configured(settings: Settings, *, env: Mapping[str, str] | None = None,
               file: Any = None) -> list[UsageAccount]:
    """The checked configured accounts: first every account the core accounts list
    (`moxi.accounts`) configures, in its order, each with the plan of its usage row if
    it has one; then the usage rows of harnesses the core list has no row for, in config
    order, read in full.

    Once the core list has a row of a harness, a usage row of that harness (`harness`
    when given, else claude, decides which) adds only its `plan`: its `name`, `home` and
    `default` are ignored (`ignored` names them), and a row whose `id` is no account the
    core list gives that harness is refused.  This does not add implicit accounts; use
    :func:`all_accounts` for the accounts in force.  ``file`` is used only in
    configuration errors.  Raises `ConfigError` for the core list too.
    """
    from moxi import accounts as core

    rows = settings[KEY]
    where = file if file is not None else settings.file
    listed = core.configured(env)
    listed_ids = {account.id for account in listed}
    listed_harnesses = {account.harness for account in listed}
    plans: dict[str, tuple[Plan | None, int]] = {}
    out: list[UsageAccount] = []
    ids: set[str] = set()
    defaults: set[str] = set()
    roots: dict[str, list[tuple[str, str]]] = {}
    for number, row in enumerate(rows, start=1):
        if _row_harness(row) in listed_harnesses:
            ident, plan = _plan_row(row, number, where)
            if ident in ids:
                raise _refuse(where, number, f"repeats the id {ident!r}",
                              "give every usage account a stable, unique id")
            ids.add(ident)
            harness_name = _row_harness(row)
            if not any(account.id == ident and account.harness == harness_name
                       for account in listed):
                raise _refuse(
                    where, number,
                    f"has id {ident!r}, which the core accounts list gives no "
                    f"{harness_name} account",
                    "give the id of an account in `moxi config moxi`'s accounts, or "
                    "remove the row")
            plans[ident] = (plan, number)
            continue
        account = _account(row, number, where, env)
        if account.id in ids or account.id in listed_ids:
            raise _refuse(where, number, f"repeats the id {account.id!r}",
                          "give every usage account a stable, unique id")
        ids.add(account.id)
        if account.default:
            if account.harness in defaults:
                raise _refuse(where, number,
                              f"sets a second default for {account.harness}",
                              "set default on at most one account per harness")
            defaults.add(account.harness)
        for other_id, other_root in roots.setdefault(account.harness, []):
            if _overlaps(account.source_root, other_root):
                raise _refuse(
                    where, number,
                    f"has source root {account.source_root!r}, which overlaps account "
                    f"{other_id!r} at {other_root!r}",
                    "give accounts of one harness separate, non-overlapping homes")
        roots[account.harness].append((account.id, account.source_root))
        out.append(account)
    counts: dict[str, int] = {}
    for account in out:
        counts[account.harness] = counts.get(account.harness, 0) + 1
    own = [replace(account, default=True)
           if counts[account.harness] == 1 and not account.default else account
           for account in out]
    return [_from_core(account, *plans.get(account.id, (None, 0)), env)
            for account in listed] + own


def ignored(settings: Settings, *, env: Mapping[str, str] | None = None,
            ) -> list[tuple[int, str, tuple[str, ...]]]:
    """The usage rows whose `harness`, `home`, `default` or `name` is ignored because the
    core accounts list has a row of their harness: (row number, id, the keys), in config
    order.  Raises `ConfigError` when the core list can't be read."""
    from moxi import accounts as core

    listed_harnesses = {account.harness for account in core.configured(env)}
    out = []
    for number, row in enumerate(settings[KEY], start=1):
        if not isinstance(row, dict) or _row_harness(row) not in listed_harnesses:
            continue
        keys = tuple(sorted(set(row) & _CORE_FIELDS))
        if keys:
            out.append((number, str(row.get("id")), keys))
    return out


def all_accounts(settings: Settings | None = None, *,
                 env: Mapping[str, str] | None = None) -> list[UsageAccount]:
    """Every account in force, adding one implicit account for an unconfigured harness."""
    if settings is None:
        from .settings import current

        settings = current(env)
    explicit = configured(settings, env=env)
    by_harness = {account.harness for account in explicit}
    out = list(explicit)
    for name in harnesses.SESSIONS:
        if name not in by_harness:
            out.append(_implicit(name, env))
    return out


def for_harness(name: str, settings: Settings | None = None, *,
                env: Mapping[str, str] | None = None) -> list[UsageAccount]:
    """The accounts in force for ``name``."""
    return [account for account in all_accounts(settings, env=env)
            if account.harness == name]


def by_id(ident: str, settings: Settings | None = None, *,
          env: Mapping[str, str] | None = None) -> UsageAccount:
    """The account named ``ident``; raises ``ValueError`` when there is none."""
    for account in all_accounts(settings, env=env):
        if account.id == ident:
            return account
    raise ValueError(f"unknown usage account {ident!r}")


def compatibility(name: str, settings: Settings | None = None, *,
                  env: Mapping[str, str] | None = None) -> UsageAccount:
    """The account selected by an accountless compatibility call for ``name``."""
    found = for_harness(name, settings, env=env)
    if len(found) == 1:
        return found[0]
    defaults = [account for account in found if account.default]
    if len(defaults) == 1:
        return defaults[0]
    choices = ", ".join(account.id for account in found)
    raise AmbiguousAccount(
        f"{name} has several usage accounts ({choices}) and no default; give "
        "usage_account")


def resolve(name: str, source_root: str | Path | None,
            settings: Settings | None = None, *,
            env: Mapping[str, str] | None = None) -> UsageAccount | None:
    """The account a source root belongs to; never use the default as evidence.

    Once the core accounts list has a row of ``name``, that is the account whose home
    holds the root (`moxi.accounts.account_for_path`); before, the one account whose
    normalized source root is exactly it."""
    if source_root is None:
        return None
    found = for_harness(name, settings, env=env)
    from moxi import accounts as core

    if any(account.harness == name for account in core.configured(env)):
        owner = core.account_for_path(name, source_root, env)
        return next((account for account in found
                     if owner is not None and account.id == owner.id), None)
    root = normalize(source_root, env)
    matches = [account for account in found if account.source_root == root]
    return matches[0] if len(matches) == 1 else None


def effective_plan(configured_plan: Plan | None, detected: Plan | None,
                   signin_plan: Plan | None = None, *,
                   open_windows: tuple[PlanWindow, ...] = (),
                   ) -> tuple[Plan | None, bool]:
    """Return the effective plan and whether authoritative window facts mismatch config.

    A confirmed sign-in supplies the tier and provider plan id. Configuration supplies
    windows when it has them, otherwise a limits reading (or the open epoch's windows)
    does. A configured tier that differs from the sign-in's is shown by callers and
    never sets ``mismatch``; differing configured and detected windows still do.
    Without a sign-in, the pre-sign-in rule remains: configured facts win and readings
    fill missing facts.
    """
    if signin_plan is not None:
        configured_windows = () if configured_plan is None else configured_plan.windows
        detected_windows = () if detected is None else detected.windows
        windows = configured_windows or detected_windows or open_windows
        configured_facts = {_window_fact(_window) for _window in configured_windows}
        detected_facts = {_window_fact(_window) for _window in detected_windows}
        mismatch = bool(configured_facts and detected_facts
                        and configured_facts != detected_facts)
        return Plan(
            tier=signin_plan.tier,
            windows=windows,
            provider_plan_id=signin_plan.provider_plan_id,
            source="signin",
            observed_at=signin_plan.observed_at,
        ), mismatch
    if configured_plan is None:
        return detected, False
    if detected is None:
        return configured_plan, False
    configured_windows = {_window_fact(_window) for _window in configured_plan.windows}
    detected_windows = {_window_fact(_window) for _window in detected.windows}
    mismatch = bool(configured_windows and detected_windows
                    and configured_windows != detected_windows)
    if (configured_plan.provider_plan_id is not None
            and detected.provider_plan_id is not None
            and configured_plan.provider_plan_id != detected.provider_plan_id):
        mismatch = True
    if (configured_plan.tier is not None and configured_plan.windows
            and (configured_plan.provider_plan_id is not None
                 or detected.provider_plan_id is None)):
        return configured_plan, mismatch
    merged = Plan(
        tier=configured_plan.tier if configured_plan.tier is not None else detected.tier,
        windows=(configured_plan.windows if configured_plan.windows else detected.windows),
        provider_plan_id=(configured_plan.provider_plan_id
                          if configured_plan.provider_plan_id is not None
                          else detected.provider_plan_id),
        source="configured",
        observed_at=detected.observed_at,
    )
    return merged, mismatch


def detected_plan(readings: Iterable[Any], *, observed_at: float | None = None) -> Plan | None:
    """Detect the plan facts an explicit live limits response actually supplies."""
    rows = list(readings)
    if not rows:
        return None
    harness_names = {getattr(row, "harness", None) for row in rows}
    if len(harness_names) != 1:
        return None
    name = next(iter(harness_names))
    windows = tuple(sorted({
        PlanWindow(str(getattr(row, "limit_id")),
                   _detected_name(int(getattr(row, "window_minutes"))),
                   int(getattr(row, "window_minutes")))
        for row in rows if getattr(row, "window_minutes", None) is not None
    }, key=lambda item: (item.minutes, item.id, item.name)))
    if not windows:
        return None
    provider = None
    if name == "codex":
        values = {getattr(row, "plan_type", None) for row in rows
                  if getattr(row, "plan_type", None)}
        provider = next(iter(values)) if len(values) == 1 else None
    return Plan(tier=provider if name == "codex" else None, windows=windows,
                provider_plan_id=provider,
                source="detected", observed_at=observed_at)


def _window_fact(window: PlanWindow) -> tuple[Any, ...]:
    return (window.id, window.name, window.minutes, window.allowance, window.unit,
            window.period, window.reset_anchor)


def _detected_name(minutes: int) -> str:
    if minutes == 300:
        return "5h"
    if minutes == 10_080:
        return "7d"
    return f"{minutes}m"


def normalize(value: str | Path, env: Mapping[str, str] | None = None) -> str:
    """Expand ``~`` against ``env`` and return a lexical absolute normalized path."""
    text = os.fspath(value)
    path_env = os.environ if env is None else env
    home = path_env.get("HOME") or path_env.get("USERPROFILE") or str(Path.home())
    if text == "~" or text.startswith("~/") or text.startswith("~\\"):
        text = home + text[1:]
    return os.path.normcase(os.path.abspath(os.path.normpath(text)))


def _account(row: Any, number: int, where: Any,
             env: Mapping[str, str] | None) -> UsageAccount:
    if not isinstance(row, dict):
        raise _refuse(where, number, "is not a table",
                      "write each row as a [[usage_account]] table")
    unknown = sorted(set(row) - _FIELDS)
    if unknown:
        raise _refuse(where, number, f"has unknown keys: {', '.join(unknown)}",
                      f"use only {', '.join(sorted(_FIELDS))}")
    ident = _text(row.get("id"), "id", number, where)
    if not _ID.fullmatch(ident):
        raise _refuse(where, number, f"has id {ident!r}",
                      "use letters, digits, _ or -, starting with a letter or digit")
    name = _text(row.get("name"), "name", number, where)
    harness_name = _text(row.get("harness"), "harness", number, where)
    if harness_name not in harnesses.SESSIONS:
        raise _refuse(where, number, f"has harness {harness_name!r}",
                      f"use one of {', '.join(harnesses.SESSIONS)}")
    home = _text(row.get("home"), "home", number, where)
    default = row.get("default", False)
    if not isinstance(default, bool):
        raise _refuse(where, number, f"has default {default!r}",
                      "set default to true or false")
    plan = (None if "plan" not in row
            else _plan(row["plan"], number, where, harness_name, ident))
    root = _source_root(harness_name, home, env)
    return UsageAccount(id=ident, name=name, harness=harness_name, home=home,
                        source_root=root, default=default, plan=plan, configured=True,
                        number=number)


def _plan(value: Any, number: int, where: Any, harness_name: str, ident: str) -> Plan:
    if not isinstance(value, dict):
        raise _refuse(where, number, "has plan that is not a table",
                      "set plan to a table with tier and windows")
    unknown = sorted(set(value) - _PLAN_FIELDS)
    if unknown:
        raise _refuse(where, number, f"has plan with unknown keys: {', '.join(unknown)}",
                      f"use only {', '.join(sorted(_PLAN_FIELDS))}")
    tier = value.get("tier")
    if tier is not None and (not isinstance(tier, str) or not tier.strip()):
        raise _refuse(where, number, f"has plan tier {tier!r}",
                      "give tier as non-empty text")
    provider = value.get("provider_plan_id")
    if provider is not None and (not isinstance(provider, str) or not provider.strip()):
        raise _refuse(where, number, f"has provider_plan_id {provider!r}",
                      "give provider_plan_id as non-empty text")
    source = value.get("source", "configured")
    if source != "configured":
        raise _refuse(where, number, f"has plan source {source!r}",
                      "configured rows use source = \"configured\"")
    observed = value.get("observed_at")
    if observed is not None and _number(observed) is None:
        raise _refuse(where, number, f"has observed_at {observed!r}",
                      "set observed_at to a finite epoch number")
    raw_windows = value.get("windows", [])
    if not isinstance(raw_windows, list):
        raise _refuse(where, number, "has plan windows that is not a list",
                      "set windows to a list of window tables")
    windows = tuple(_window(item, number, pos, where, harness_name, ident)
                    for pos, item in enumerate(raw_windows, start=1))
    identities = [(item.id, item.minutes) for item in windows]
    if len(set(identities)) != len(identities):
        raise _refuse(where, number, "has repeated plan window identity",
                      "give each source id and duration once")
    return Plan(tier.strip() if isinstance(tier, str) else None, windows,
                provider.strip() if isinstance(provider, str) else None,
                source, _number(observed))


def _window(value: Any, number: int, position: int, where: Any, harness_name: str,
            account_id: str) -> PlanWindow:
    if not isinstance(value, dict):
        raise _refuse(where, number, f"has plan window {position} that is not a table",
                      "write every plan window as a table")
    unknown = sorted(set(value) - _WINDOW_FIELDS)
    if unknown:
        raise _refuse(where, number,
                      f"has plan window {position} with unknown keys: {', '.join(unknown)}",
                      f"use only {', '.join(sorted(_WINDOW_FIELDS))}")
    ident = _plan_text(value.get("id"), "id", number, position, where)
    name = _plan_text(value.get("name"), "name", number, position, where)
    minutes = value.get("minutes")
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 1:
        raise _refuse(where, number, f"has plan window {position} minutes {minutes!r}",
                      "set minutes to a positive whole number")
    allowance = value.get("allowance")
    unit = value.get("unit")
    period = value.get("period")
    reset_anchor = value.get("reset_anchor")
    if (allowance is None) != (unit is None):
        raise _refuse(where, number,
                      f"has plan window {position} with only allowance or unit",
                      "give allowance and unit together, or neither")
    amount = _number(allowance)
    if allowance is not None and (amount is None or amount < 0):
        raise _refuse(where, number,
                      f"has plan window {position} allowance {allowance!r}",
                      "set allowance to a finite nonnegative number")
    if unit is not None and (not isinstance(unit, str) or not unit.strip()):
        raise _refuse(where, number, f"has plan window {position} unit {unit!r}",
                      "give unit as non-empty text")
    if unit is not None and (harness_name, unit.strip()) not in DOCUMENTED_COUNTERS:
        raise _refuse(where, number,
                      f"(id {account_id!r}) has plan window {position} ({name!r}) with an "
                      f"allowance in {unit.strip()!r}, which no documented {harness_name} "
                      "provider counter counts",
                      f"remove allowance and unit from plan window {position} of usage "
                      f"account {account_id!r}, with its period and reset_anchor")
    if period is not None and (not isinstance(period, str) or not period.strip()):
        raise _refuse(where, number, f"has plan window {position} period {period!r}",
                      "give period as non-empty text")
    if unit is not None and (period is None or period.strip()
                             != DOCUMENTED_COUNTERS[(harness_name, unit.strip())]):
        raise _refuse(where, number,
                      f"has plan window {position} provider unit without its period",
                      "give the documented provider counter period, "
                      f"{DOCUMENTED_COUNTERS[(harness_name, unit.strip())]!r}")
    anchor = _number(reset_anchor)
    if reset_anchor is not None and anchor is None:
        raise _refuse(where, number,
                      f"has plan window {position} reset_anchor {reset_anchor!r}",
                      "set reset_anchor to a finite epoch number")
    if allowance is None and (period is not None or reset_anchor is not None):
        raise _refuse(where, number,
                      f"has plan window {position} with a period but no allowance",
                      "give allowance and unit with period, or remove period and reset_anchor")
    return PlanWindow(ident, name, minutes, amount,
                      unit.strip() if isinstance(unit, str) else None,
                      period.strip() if isinstance(period, str) else None, anchor)


def _source_root(name: str, home: str,
                 env: Mapping[str, str] | None) -> str:
    """The transcript root sessions gives harness ``name`` run with ``home``: its home
    variable removed for "default", else set to the folder.  When the harness has no
    home variable, or its sessions root doesn't follow it, a folder home is taken as the
    root itself."""
    from moxi import harnesses as harness_table
    from moxi_sessions import api as sessions

    root_env = dict(os.environ if env is None else env)
    if sys.platform == "win32" and not root_env.get("USERPROFILE") and root_env.get("HOME"):
        root_env["USERPROFILE"] = root_env["HOME"]
    facts = harness_table.built_in().get(name)
    variable = facts.own_dir_env if facts is not None else ""
    if variable:
        root_env.pop(variable, None)
    bare = normalize(sessions.root(name, root_env), root_env)
    if home == "default":
        return bare
    home_dir = home_path_value(home, root_env)
    if not variable:
        return home_dir
    default_home = harness_table.own_dir(name, root_env)
    root_env[variable] = home_dir
    found = normalize(sessions.root(name, root_env), root_env)
    follows_home = found != bare or (
        default_home is not None
        and normalize(home_dir, root_env) == normalize(default_home, root_env)
    )
    return found if follows_home else home_dir


def _from_core(account: Any, plan: Plan | None, number: int,
               env: Mapping[str, str] | None) -> UsageAccount:
    """A core accounts-list account as usage counts it: its transcript root is the one
    sessions gives under the account's environment (`moxi.accounts.env_for`)."""
    from moxi import accounts as core
    from moxi_sessions import api as sessions

    root_env = dict(os.environ if env is None else env)
    if sys.platform == "win32" and not root_env.get("USERPROFILE") and root_env.get("HOME"):
        root_env["USERPROFILE"] = root_env["HOME"]
    for variable, value in core.env_for(account).items():
        if value is None:
            root_env.pop(variable, None)
        else:
            root_env[variable] = value
    root = normalize(sessions.root(account.harness, root_env), root_env)
    return UsageAccount(id=account.id, name=account.name, harness=account.harness,
                        home=account.home, source_root=root, default=account.default,
                        plan=plan, configured=True, number=number)


def _row_harness(row: Any) -> Any:
    """The harness a usage row is of: its `harness`, else claude."""
    if not isinstance(row, dict):
        return None
    found = row.get("harness", harnesses.CLAUDE)
    return found if isinstance(found, str) else None


def _plan_row(row: Any, number: int, where: Any) -> tuple[str, Plan | None]:
    """The `id` and `plan` of a row whose other keys the core list decides."""
    unknown = sorted(set(row) - _FIELDS)
    if unknown:
        raise _refuse(where, number, f"has unknown keys: {', '.join(unknown)}",
                      f"use only {', '.join(sorted(_FIELDS))}")
    ident = _text(row.get("id"), "id", number, where)
    plan = (None if "plan" not in row
            else _plan(row["plan"], number, where, str(_row_harness(row)), ident))
    return ident, plan


def home_path_value(home: str, env: Mapping[str, str] | None = None) -> str:
    """A configured non-default account home, expanded and normalized."""
    root_env = dict(os.environ if env is None else env)
    home_base = root_env.get("HOME") or root_env.get("USERPROFILE") or str(Path.home())
    expanded = home
    if expanded == "~" or expanded.startswith("~/") or expanded.startswith("~\\"):
        expanded = home_base + expanded[1:]
    elif not os.path.isabs(expanded):
        expanded = os.path.join(home_base, expanded)
    return normalize(expanded, root_env)


def _implicit(name: str, env: Mapping[str, str] | None) -> UsageAccount:
    from moxi.harnesses import display_name
    from moxi_sessions import api as sessions

    root = normalize(sessions.root(name, env), env)
    return UsageAccount(id=name, name=display_name(name), harness=name, home="default",
                        source_root=root, default=True, plan=None, configured=False,
                        number=0)


def _overlaps(one: str, two: str) -> bool:
    try:
        common = os.path.commonpath((one, two))
    except ValueError:
        return False
    return common == one or common == two


def _text(value: Any, name: str, number: int, where: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _refuse(where, number, f"has no {name}", f"give {name} as non-empty text")
    return value.strip()


def _plan_text(value: Any, name: str, number: int, position: int, where: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _refuse(where, number, f"has plan window {position} with no {name}",
                      f"give every plan window a non-empty {name}")
    return value.strip()


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _refuse(where: Any, number: int, problem: str, fix: str) -> ConfigError:
    return ConfigError(where, KEY, f"row {number} {problem}", fix)


__all__ = ["AmbiguousAccount", "Plan", "PlanWindow", "UsageAccount", "all_accounts",
           "by_id", "compatibility", "configured", "detected_plan", "effective_plan",
           "for_harness", "home_path_value", "ignored", "normalize", "resolve"]
