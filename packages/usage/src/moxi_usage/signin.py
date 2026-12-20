"""Account sign-in reads, their two-result history, and confirmed plan tier.

A harness declares its status command and JSON fields in the core harness table. This
module runs that command through `moxi.proc.run` in one usage account's environment,
reads UTF-8 JSON from stdout only, and keeps the account's two newest results in the
limits store. A signed-in tier is confirmed immediately only when the account has no
plan yet; changing from an existing configured, detected, or confirmed tier requires
two agreeing reads at least an hour apart. A stored ``signed-out`` result counts as
signed out for at most two hours (`SIGNED_OUT_MAX_AGE_S`), after which it counts as
``unknown``.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from moxi import harnesses as core_harnesses
from moxi import proc
from moxi.config import ConfigError
from moxi.store import StoreTooNew

from . import accounts, client, readings

SIGNED_IN = "signed-in"
SIGNED_OUT = "signed-out"
UNKNOWN = "unknown"
STATES = (SIGNED_IN, SIGNED_OUT, UNKNOWN)
TIMEOUT_S = 15.0
READ_EVERY_S = 3600.0
CONFIRM_AFTER_S = 3600.0
SIGNED_OUT_MAX_AGE_S = 2 * READ_EVERY_S


@dataclass(frozen=True, slots=True)
class Result:
    """One status command result and the tier state kept for its account."""

    usage_account_id: str
    harness: str
    state: str
    observed_at: float
    tier: str | None = None
    provider_plan_id: str | None = None
    reason: str | None = None
    exit_code: int | None = None
    confirmed_tier: str | None = None
    confirmed_provider_plan_id: str | None = None
    pending_tier: str | None = None
    pending_provider_plan_id: str | None = None
    pending_at: float | None = None
    last_tier_change: float | None = None

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready fields, with no path, environment value, or command output."""
        return {name: getattr(self, name) for name in self.__slots__}


def refresh_all(*, now: float | None = None, force: bool = False, persist: bool = True,
                env: Mapping[str, str] | None = None) -> list[Result]:
    """Read every account whose shipped harness row declares a sign-in command.

    Without ``force``, an account read less than an hour ago is returned as it stands.
    An on-demand caller uses ``force=True``. One account's failure becomes its
    ``unknown`` result and never stops the others.
    """
    when = time.time() if now is None else float(now)
    out: list[Result] = []
    for account in accounts.all_accounts(env=env):
        if _declaration(account.harness) is None:
            continue
        try:
            out.append(refresh(account, now=when, force=force, persist=persist, env=env))
        except (ConfigError, StoreTooNew):
            raise
        except Exception as exc:  # noqa: BLE001 -- one account's failure never stops the rest
            out.append(Result(account.id, account.harness, UNKNOWN, when,
                              reason=f"sign-in read failed: {exc}"))
    return out


def refresh(account: Any, *, now: float | None = None, force: bool = False,
            persist: bool = True,
            env: Mapping[str, str] | None = None) -> Result:
    """Read and store one account's sign-in, or return its recent stored result."""
    when = time.time() if now is None else float(now)
    held = None if force and not persist else latest(account.id, env=env)
    if not force and held is not None and when - held.observed_at < READ_EVERY_S:
        return held
    declaration = _declaration(account.harness)
    if declaration is None:
        result = Result(account.id, account.harness, UNKNOWN, when,
                        reason=f"{account.harness} declares no sign-in status command")
    else:
        result = _run(account, declaration, now=when, env=env)
    return _store(result, env=env) if persist else result


def latest(usage_account_id: str, *, env: Mapping[str, str] | None = None,
           ) -> Result | None:
    """The last stored result for an account, without creating or migrating a store."""
    from moxi.store import StoreError, StoreTooNew, connect

    target = readings.path(env)
    if not target.exists():
        return None
    try:
        conn = connect(target, create=False)
    except (StoreError, StoreTooNew):
        return None
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version != len(readings.STEPS):
            return None
        row = conn.execute(
            "SELECT usage_account_id, harness, state, observed_at, tier, "
            "provider_plan_id, reason, exit_code, confirmed_tier, "
            "confirmed_provider_plan_id, pending_tier, pending_provider_plan_id, "
            "pending_at, last_tier_change FROM account_signins "
            "WHERE usage_account_id = ?", (usage_account_id,)).fetchone()
    finally:
        conn.close()
    return None if row is None else Result(*row)


def effective(result: Result | None, *, now: float | None = None) -> Result | None:
    """``result`` with an aged-out ``signed-out`` read counted as ``unknown``.

    A stored ``signed-out`` result holds room only while it is at most
    ``SIGNED_OUT_MAX_AGE_S`` (two hours) old; an older one counts as ``unknown``.
    """
    if result is None:
        return None
    when = time.time() if now is None else float(now)
    if result.state == SIGNED_OUT and when - result.observed_at > SIGNED_OUT_MAX_AGE_S:
        return replace(result, state=UNKNOWN,
                       reason="stored signed-out read is over two hours old")
    return result


def state_of(usage_account_id: str, *, now: float | None = None,
             env: Mapping[str, str] | None = None) -> Result | None:
    """The effective stored sign-in result for one account, without running a read."""
    return effective(latest(usage_account_id, env=env), now=now)


def stored_all(*, harness: str | None = None, now: float | None = None,
               env: Mapping[str, str] | None = None) -> dict[str, Result]:
    """Every stored sign-in result at ``now``, keyed by account id, without creating or
    migrating a store or running a read."""
    from moxi.store import StoreError, connect

    target = readings.path(env)
    if not target.exists():
        return {}
    try:
        conn = connect(target, create=False)
    except (StoreError, StoreTooNew):
        return {}
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version != len(readings.STEPS):
            return {}
        query = (
            "SELECT usage_account_id, harness, state, observed_at, tier, "
            "provider_plan_id, reason, exit_code, confirmed_tier, "
            "confirmed_provider_plan_id, pending_tier, pending_provider_plan_id, "
            "pending_at, last_tier_change FROM account_signins"
        )
        args: tuple[Any, ...] = ()
        if harness is not None:
            query += " WHERE harness = ?"
            args = (harness,)
        rows = conn.execute(query, args).fetchall()
    finally:
        conn.close()
    when = time.time() if now is None else float(now)
    out: dict[str, Result] = {}
    for row in rows:
        item = effective(Result(*row), now=when)
        if item is not None:
            out[item.usage_account_id] = item
    return out


def history(usage_account_id: str, *, env: Mapping[str, str] | None = None,
            ) -> tuple[Result, ...]:
    """The account's two newest raw results, newest first."""
    conn = readings.open_store(env)
    try:
        rows = conn.execute(
            "SELECT usage_account_id, harness, state, observed_at, tier, "
            "provider_plan_id, reason, exit_code FROM signin_reads "
            "WHERE usage_account_id = ? ORDER BY observed_at DESC LIMIT 2",
            (usage_account_id,)).fetchall()
        return tuple(Result(*row) for row in rows)
    finally:
        conn.close()


def confirmed_plan(conn: Any, usage_account_id: str) -> accounts.Plan | None:
    """The confirmed sign-in tier in ``conn``, as a plan with no window facts."""
    row = conn.execute(
        "SELECT confirmed_tier, confirmed_provider_plan_id FROM account_signins "
        "WHERE usage_account_id = ?", (usage_account_id,)).fetchone()
    if row is None or row[0] is None:
        return None
    return accounts.Plan(str(row[0]), (), None if row[1] is None else str(row[1]),
                         source="signin")


def words(result: Result | None, *, name: str | None = None) -> str:
    """One account's stored state in words for CLI, doctor, and the usage page."""
    label = name or (result.usage_account_id if result is not None else "account")
    if result is None:
        return f"{label}: sign-in unknown (not read yet)"
    if result.state == SIGNED_OUT:
        return f"{label}: signed out"
    if result.state == UNKNOWN:
        return f"{label}: sign-in unknown ({result.reason or 'status could not be read'})"
    tier = f", tier {result.tier}" if result.tier else ""
    plan_id = (f", provider plan {result.provider_plan_id}"
               if result.provider_plan_id else "")
    pending = (f"; tier change to {result.pending_tier} awaits a second read"
               if result.pending_tier else "")
    return f"{label}: signed in{tier}{plan_id}{pending}"


def _declaration(harness: str) -> core_harnesses.SigninStatus | None:
    facts = core_harnesses.built_in().get(harness)
    return None if facts is None else facts.signin_status


def _account_env(account: Any, env: Mapping[str, str] | None) -> dict[str, str]:
    effective = dict(os.environ if env is None else env)
    selected = client.account_home(account.harness, account.id, env=env)
    if selected.variable:
        if selected.value is None:
            effective.pop(selected.variable, None)
        else:
            effective[selected.variable] = selected.value
    return effective


def _run(account: Any, declaration: core_harnesses.SigninStatus, *, now: float,
         env: Mapping[str, str] | None) -> Result:
    try:
        effective_env = _account_env(account, env)
    except (OSError, ValueError) as exc:
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason=f"account environment could not be prepared: {exc}")
    program = core_harnesses.binary(account.harness, effective_env)
    if program is None:
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason=f"{account.harness} binary was not found")
    try:
        completed = proc.run(
            [program, *declaration.args], timeout_s=TIMEOUT_S, env=effective_env)
    except subprocess.TimeoutExpired:
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason=f"sign-in status timed out after {TIMEOUT_S:g} s")
    except OSError as exc:
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason=f"sign-in status could not run: {exc}")
    raw = completed.stdout
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return Result(account.id, account.harness, UNKNOWN, now,
                          reason="sign-in status printed undecodable output",
                          exit_code=completed.returncode)
    else:
        text = raw or ""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        data = None
    if not isinstance(data, dict):
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason="sign-in status printed no JSON object",
                      exit_code=completed.returncode)
    signed_in = data.get(declaration.signed_in)
    if not isinstance(signed_in, bool):
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason=f"sign-in status printed no boolean {declaration.signed_in}",
                      exit_code=completed.returncode)
    if not signed_in:
        return Result(account.id, account.harness, SIGNED_OUT, now,
                      exit_code=completed.returncode)
    return Result(
        account.id, account.harness, SIGNED_IN, now,
        tier=_text(data.get(declaration.tier)),
        provider_plan_id=_text(data.get(declaration.plan_id)),
        exit_code=completed.returncode)


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _store(result: Result, *, env: Mapping[str, str] | None) -> Result:
    from moxi.store import transaction

    conn = readings.open_store(env)
    try:
        with transaction(conn):
            conn.execute(
                "INSERT OR REPLACE INTO signin_reads "
                "(usage_account_id, harness, observed_at, state, tier, provider_plan_id, "
                "reason, exit_code) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (result.usage_account_id, result.harness, result.observed_at,
                 result.state, result.tier, result.provider_plan_id, result.reason,
                 result.exit_code))
            conn.execute(
                "DELETE FROM signin_reads WHERE usage_account_id = ? AND harness = ? "
                "AND observed_at NOT IN (SELECT observed_at FROM signin_reads "
                "WHERE usage_account_id = ? AND harness = ? "
                "ORDER BY observed_at DESC LIMIT 2)",
                (result.usage_account_id, result.harness,
                 result.usage_account_id, result.harness))
            try:
                account = accounts.by_id(result.usage_account_id, env=env)
            except ValueError:
                account = None
            active_epoch = conn.execute(
                "SELECT id, tier FROM account_plan_epochs "
                "WHERE usage_account_id = ? AND ended_at IS NULL",
                (result.usage_account_id,)).fetchone()
            configured_plan = None if account is None else getattr(account, "plan", None)
            has_existing_plan = active_epoch is not None or configured_plan is not None
            existing_tier = (active_epoch[1] if active_epoch is not None
                             else (None if configured_plan is None
                                   else configured_plan.tier))
            previous = conn.execute(
                "SELECT confirmed_tier, confirmed_provider_plan_id, pending_tier, "
                "pending_provider_plan_id, pending_at, last_tier_change "
                "FROM account_signins WHERE usage_account_id = ?",
                (result.usage_account_id,)).fetchone()
            confirmed, confirmed_id, pending, pending_id, pending_at, changed_at = (
                previous if previous is not None else (None,) * 6)
            if result.state == SIGNED_IN and result.tier is not None:
                if confirmed is None:
                    if not has_existing_plan:
                        confirmed = result.tier
                        confirmed_id = result.provider_plan_id
                        changed_at = result.observed_at
                        pending = pending_id = pending_at = None
                    elif existing_tier == result.tier:
                        confirmed = result.tier
                        confirmed_id = result.provider_plan_id
                        pending = pending_id = pending_at = None
                    elif (result.tier == pending and pending_at is not None
                          and result.observed_at - pending_at >= CONFIRM_AFTER_S):
                        confirmed = result.tier
                        confirmed_id = result.provider_plan_id
                        changed_at = result.observed_at
                        pending = pending_id = pending_at = None
                    elif result.tier == pending:
                        pending_id = result.provider_plan_id
                    else:
                        pending = result.tier
                        pending_id = result.provider_plan_id
                        pending_at = result.observed_at
                elif result.tier == confirmed:
                    confirmed_id = result.provider_plan_id
                    pending = pending_id = pending_at = None
                elif (result.tier == pending and pending_at is not None
                      and result.observed_at - pending_at >= CONFIRM_AFTER_S):
                    confirmed = result.tier
                    confirmed_id = result.provider_plan_id
                    changed_at = result.observed_at
                    pending = pending_id = pending_at = None
                elif result.tier == pending:
                    pending_id = result.provider_plan_id
                else:
                    pending = result.tier
                    pending_id = result.provider_plan_id
                    pending_at = result.observed_at
            conn.execute(
                "INSERT INTO account_signins "
                "(usage_account_id, harness, state, observed_at, tier, provider_plan_id, "
                "reason, exit_code, confirmed_tier, confirmed_provider_plan_id, "
                "pending_tier, pending_provider_plan_id, pending_at, last_tier_change) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(usage_account_id) DO UPDATE SET harness = excluded.harness, "
                "state = excluded.state, observed_at = excluded.observed_at, "
                "tier = excluded.tier, provider_plan_id = excluded.provider_plan_id, "
                "reason = excluded.reason, exit_code = excluded.exit_code, "
                "confirmed_tier = excluded.confirmed_tier, "
                "confirmed_provider_plan_id = excluded.confirmed_provider_plan_id, "
                "pending_tier = excluded.pending_tier, "
                "pending_provider_plan_id = excluded.pending_provider_plan_id, "
                "pending_at = excluded.pending_at, "
                "last_tier_change = excluded.last_tier_change",
                (result.usage_account_id, result.harness, result.state,
                 result.observed_at, result.tier, result.provider_plan_id,
                 result.reason, result.exit_code, confirmed, confirmed_id,
                 pending, pending_id, pending_at, changed_at))
            if account is not None:
                readings.sync_plan_epoch(conn, account, observed_at=result.observed_at)
        held = latest(result.usage_account_id, env=env)
        assert held is not None
        return held
    finally:
        conn.close()


__all__ = [
    # keep-sorted start
    "CONFIRM_AFTER_S",
    "READ_EVERY_S",
    "Result",
    "SIGNED_IN",
    "SIGNED_OUT",
    "SIGNED_OUT_MAX_AGE_S",
    "STATES",
    "TIMEOUT_S",
    "UNKNOWN",
    "confirmed_plan",
    "effective",
    "history",
    "latest",
    "refresh",
    "refresh_all",
    "state_of",
    "stored_all",
    "words",
    # keep-sorted end
]
