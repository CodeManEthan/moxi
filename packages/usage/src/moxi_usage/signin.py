"""Account sign-in reads, their two-result history, and confirmed plan tier.

A harness declares its status command and JSON fields in the core harness table. This
module runs that command through `moxi.proc.run` in one usage account's environment,
reads UTF-8 JSON from stdout only, and keeps the account's two newest results in the
limits store. A signed-in tier is confirmed immediately only when the account has no
plan yet; changing from an existing configured, detected, or confirmed tier requires
two agreeing reads at least an hour apart. A stored ``signed-out`` result counts as
signed out for at most two hours (`SIGNED_OUT_MAX_AGE_S`), after which it counts as
``unknown``.

Who is signed in. Where the harness row names the field of the answer that holds the
signed-in account (`who`), a signed-in read that names someone gives a SHA-256 digest of
that name, stripped of outer white space and case folded, in UTF-8. The name itself is
never kept, shown or put in a reason, and the digest is kept in the store alone, never
in a `Result`. The first such read sets the account's digest (`who_digest`) and each
read that matches it moves `matched_at`. A read with another digest opens a span in
`signin_spans` from the last read that matched; it lasts until the next read that
matches. A second change while a span is open keeps the one span. Opening a span takes
the account off the readings stored inside it (`readings.unattribute_span`), and every
later write of a reading, and the index's pass for a file's first request, does the
same, so nothing inside a span counts for the account and nothing moves to another. A
read with another digest gives and stores no tier and no provider plan id, leaves the
confirmed and pending tier alone and touches no plan epoch, even one no later than the
stored read. A read that names nobody (signed out, failed, or with no such field), or
one no later than the stored read, opens and ends no span and sets no digest. Spans are
never pruned.

A `Result` says the open span's start as ``changed_since``, whatever the state of its
newest read, and ``same_as``, the first other account in force of the same harness that
holds the same digest. A read that stores nothing (``persist=False``) works both out in
memory from the store as it is, and writes nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any, NamedTuple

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
#: The command that signs a folder in, by harness (`fix`).
_SIGN_IN_COMMANDS = {"claude": "claude auth login"}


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
    changed_since: float | None = None
    same_as: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready fields, with no path, environment value, or command output."""
        return {name: getattr(self, name) for name in self.__slots__}


def refresh_all(*, now: float | None = None, force: bool = False, persist: bool = True,
                env: Mapping[str, str] | None = None) -> list[Result]:
    """Read every account whose shipped harness row declares a sign-in command.

    Without ``force``, an account read less than an hour ago is returned as it stands.
    An on-demand caller uses ``force=True``. One account's failure becomes its
    ``unknown`` result and never stops the others. ``same_as`` is worked out once every
    account is read.
    """
    when = time.time() if now is None else float(now)
    out: list[Result] = []
    digests: dict[str, str | None] = {}
    for account in accounts.all_accounts(env=env):
        if _declaration(account.harness) is None:
            continue
        try:
            result, digests[account.id] = _refresh(account, now=when, force=force,
                                                   persist=persist, env=env)
        except (ConfigError, StoreTooNew):
            raise
        except Exception as exc:  # noqa: BLE001 -- one account's failure never stops the rest
            held = _held_quietly(account.id, env)
            digests[account.id] = None if held is None else held.who_digest
            result = Result(account.id, account.harness, UNKNOWN, when,
                            reason=f"sign-in read failed: {exc}",
                            changed_since=None if held is None
                            else held.result.changed_since)
        out.append(result)
    return _with_same_as(out, digests, env=env)


def refresh(account: Any, *, now: float | None = None, force: bool = False,
            persist: bool = True,
            env: Mapping[str, str] | None = None) -> Result:
    """Read and store one account's sign-in, or return its recent stored result."""
    result, digest = _refresh(account, now=now, force=force, persist=persist, env=env)
    return _with_same_as([result], {account.id: digest}, env=env)[0]


def latest(usage_account_id: str, *, env: Mapping[str, str] | None = None,
           ) -> Result | None:
    """The last stored result for an account, without creating or migrating a store."""
    held = _held(usage_account_id, env)
    if held is None:
        return None
    return _with_same_as([held.result], {}, env=env, quiet=True)[0]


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
    held = _stored_rows(env, harness=harness)
    when = time.time() if now is None else float(now)
    found = _with_same_as([item.result for item in held], {}, env=env, quiet=True)
    out: dict[str, Result] = {}
    for row in found:
        item = effective(row, now=when)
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


def words(result: Result | None, *, name: str | None = None, with_fix: bool = True,
          env: Mapping[str, str] | None = None) -> str:
    """One account's stored state in words for CLI, doctor, and the usage page: its
    state, then, for a folder signed in to another account since a time or to the same
    account as another, that, what follows from it and, unless ``with_fix`` is False,
    the ways out (`fix`)."""
    label = name or (result.usage_account_id if result is not None else "account")
    if result is None:
        return f"{label}: sign-in unknown (not read yet)"
    if result.state == SIGNED_OUT:
        return f"{label}: signed out" + _changed_words(result, with_fix=with_fix, env=env)
    if result.state == UNKNOWN:
        return (f"{label}: sign-in unknown "
                f"({result.reason or 'status could not be read'})"
                + _changed_words(result, with_fix=with_fix, env=env))
    tier = f", tier {result.tier}" if result.tier else ""
    plan_id = (f", provider plan {result.provider_plan_id}"
               if result.provider_plan_id else "")
    pending = (f"; tier change to {result.pending_tier} awaits a second read"
               if result.pending_tier else "")
    return (f"{label}: signed in{tier}{plan_id}{pending}"
            + _changed_words(result, with_fix=with_fix, env=env))


def _changed_words(result: Result, *, with_fix: bool,
                   env: Mapping[str, str] | None) -> str:
    from moxi import times

    account = _account_in_force(result.usage_account_id, env)
    parts = []
    if result.changed_since is not None:
        said = ("its folder has been signed in to another account since "
                f"{times.moment(result.changed_since)}. ")
        if account is not None and not account.configured:
            said += ("The limits shown for it, which a queue goes by, are the other "
                     "sign-in's, and no rate or plan counts its readings")
        else:
            said += ("Its readings count for no account until a read shows its own sign-in "
                     "again, and a queue that keeps to its limits starts nothing on it once "
                     "its own last reading is too old, until that window resets")
        parts.append(said)
    if result.same_as is not None:
        parts.append(f"it is signed in to the same account as {result.same_as}, so both "
                     "show one sign-in's limits")
    if not parts:
        return ""
    ways = fix(result, env=env) if with_fix else ""
    return "; " + "; ".join(parts) + "." + (f" {ways}" if ways else "")


def fix(result: Result, *, env: Mapping[str, str] | None = None) -> str:
    """The ways out for an account whose folder is signed in to another account, or to
    the same account as another, each with what to type; "" for any other account, and
    while the accounts can't be read."""
    if result.changed_since is None and result.same_as is None:
        return ""
    account = _account_in_force(result.usage_account_id, env)
    if account is None:
        return ""
    sign_in = _sign_in_words(account, env)
    parts = []
    if result.changed_since is not None:
        parts.append(f"If that was a mistake, sign the folder back in: {sign_in}. If it is "
                     "meant to stay, give the folder an account of its own: "
                     f"{_own_account_words(account, env)}")
    if result.same_as is not None:
        table, file_command = _row_place(account, env)
        parts.append("If this folder is signed in to the wrong account, sign it in to its "
                     f"own: {sign_in}. If both are meant to be that account, take one of "
                     f"the two {table} rows out by hand, in the file `{file_command}` "
                     "names.")
    return " ".join(parts)


def _account_in_force(usage_account_id: str,
                      env: Mapping[str, str] | None) -> accounts.UsageAccount | None:
    """The account of that id, or None when there is none or the config can't be read."""
    try:
        return accounts.by_id(usage_account_id, env=env)
    except (ConfigError, ValueError):
        return None


def _sign_in_words(account: accounts.UsageAccount, env: Mapping[str, str] | None) -> str:
    """How to sign the account's folder in, and how to have it read again."""
    variable, value = _home_variable(account, env)
    command = _SIGN_IN_COMMANDS.get(account.harness)
    run = (f"run `{command}`" if command is not None
           else f"use {core_harnesses.display_name(account.harness, env)}'s own sign-in")
    if variable:
        run += f" with {variable} " + ("not set" if value is None else f"set to {value}")
    return f"{run}, then run `moxi usage accounts`"


def _row_place(account: accounts.UsageAccount,
               env: Mapping[str, str] | None) -> tuple[str, str]:
    """The table a listed account's row is in, and the command that names its file."""
    from moxi import accounts as core

    if any(row.id == account.id for row in core.configured(env)):
        return "[[accounts]]", "moxi config moxi path"
    return f"[[{accounts.KEY}]]", "moxi config usage path"


def _own_account_words(account: accounts.UsageAccount,
                       env: Mapping[str, str] | None) -> str:
    """How to give the account's folder an account with a new id: a command while its
    harness has no row, else the row to edit."""
    in_force = accounts.all_accounts(env=env)
    if not account.configured:
        used = {row.id for row in in_force} | set(core_harnesses.known(env))
        used |= _stored_ids(env)
        number = 2
        while f"{account.harness}-{number}" in used:
            number += 1
        home = _implicit_home(account, env)
        # TOML's single quotes inside double quotes: one line that sh, PowerShell and
        # cmd.exe all hand over as one argument. Three hold a folder with one in its name.
        quote = "'''" if "'" in home else "'"
        row = (f"{{id = '{account.harness}-{number}', harness = '{account.harness}', "
               f"name = '{account.name} {number}', home = {quote}{home}{quote}}}")
        return (f'run `moxi config set moxi accounts --add "{row}"`. The id and the name '
                f"may be others, but the id not {account.id} again.")
    table, file_command = _row_place(account, env)
    ids = " or ".join(row.id for row in in_force if row.configured)
    before = sorted(_stored_ids(env) - {row.id for row in in_force}
                    - set(core_harnesses.known(env)))
    listed_before = f" ({', '.join(before)})" if before else ""
    said = (f"edit the file `{file_command}` names by hand, and in the {table} row whose "
            f"id is {account.id} change the id to a new one: not {ids}, nor one used "
            f"before{listed_before}, nor a harness's name.")
    if table != f"[[{accounts.KEY}]]" and account.number:
        said += (f" Change it too in its [[{accounts.KEY}]] row, in the file "
                 "`moxi config usage path` names.")
    return said + f" A queue entry whose usage_account is {account.id} needs the new id too."


def _stored_ids(env: Mapping[str, str] | None) -> set[str]:
    """The id of every account whose sign-in was ever read, one no list has now included."""
    return {held.result.usage_account_id for held in _stored_rows(env, quiet=True)}


def _implicit_home(account: accounts.UsageAccount, env: Mapping[str, str] | None) -> str:
    """The `home` a new row needs to name the folder of an account no row gives:
    "default", or the folder this environment's own variable names."""
    from moxi import accounts as core

    found = core.by_id(account.id, env)
    if found is None or found.home == core.DEFAULT_HOME or found.home_dir is None:
        return core.DEFAULT_HOME
    return str(found.home_dir)


def _home_variable(account: Any, env: Mapping[str, str] | None,
                   ) -> tuple[str | None, str | None]:
    """The variable that moves the account's harness home, and its value for this
    account's folder (None: not set). An account no row gives has the folder this
    environment's own variable names, as its transcripts and readings do."""
    selected = client.account_home(account.harness, account.id, env=env)
    if selected.variable and not account.configured:
        given = (os.environ if env is None else env).get(selected.variable)
        return selected.variable, given or None
    return selected.variable, selected.value


def _declaration(harness: str) -> core_harnesses.SigninStatus | None:
    facts = core_harnesses.built_in().get(harness)
    return None if facts is None else facts.signin_status


def _account_env(account: Any, env: Mapping[str, str] | None) -> dict[str, str]:
    effective = dict(os.environ if env is None else env)
    variable, value = _home_variable(account, env)
    if variable:
        if value is None:
            effective.pop(variable, None)
        else:
            effective[variable] = value
    return effective


def _run(account: Any, declaration: core_harnesses.SigninStatus, *, now: float,
         env: Mapping[str, str] | None) -> Result:
    """One read's result alone: `_read` without its digest."""
    return _read(account, declaration, now=now, env=env)[0]


def _read(account: Any, declaration: core_harnesses.SigninStatus, *, now: float,
          env: Mapping[str, str] | None) -> tuple[Result, str | None]:
    """One read: its result, and beside it the digest of whom a signed-in answer names
    (`_who_digest`), else None. No reason holds any of the answer's text."""
    try:
        effective_env = _account_env(account, env)
    except (OSError, ValueError) as exc:
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason=f"account environment could not be prepared: {exc}"), None
    program = core_harnesses.binary(account.harness, effective_env)
    if program is None:
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason=f"{account.harness} binary was not found"), None
    try:
        completed = proc.run(
            [program, *declaration.args], timeout_s=TIMEOUT_S, env=effective_env)
    except subprocess.TimeoutExpired:
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason=f"sign-in status timed out after {TIMEOUT_S:g} s"), None
    except OSError as exc:
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason=f"sign-in status could not run: {exc}"), None
    raw = completed.stdout
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return Result(account.id, account.harness, UNKNOWN, now,
                          reason="sign-in status printed undecodable output",
                          exit_code=completed.returncode), None
    else:
        text = raw or ""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        data = None
    if not isinstance(data, dict):
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason="sign-in status printed no JSON object",
                      exit_code=completed.returncode), None
    signed_in = data.get(declaration.signed_in)
    if not isinstance(signed_in, bool):
        return Result(account.id, account.harness, UNKNOWN, now,
                      reason=f"sign-in status printed no boolean {declaration.signed_in}",
                      exit_code=completed.returncode), None
    if not signed_in:
        return Result(account.id, account.harness, SIGNED_OUT, now,
                      exit_code=completed.returncode), None
    digest = (None if declaration.who is None
              else _who_digest(data.get(declaration.who)))
    return Result(
        account.id, account.harness, SIGNED_IN, now,
        tier=_text(data.get(declaration.tier)),
        provider_plan_id=_text(data.get(declaration.plan_id)),
        exit_code=completed.returncode), digest


def _who_digest(value: Any) -> str | None:
    """The SHA-256 of a name, as hex, stripped of outer white space and case folded, in
    UTF-8; None for no name: a value that is not a string, an empty one, or one that
    can't be encoded (a lone surrogate)."""
    if not isinstance(value, str):
        return None
    folded = value.strip().casefold()
    if not folded:
        return None
    try:
        data = folded.encode("utf-8")
    except UnicodeEncodeError:
        return None                   # its text would hold the name's characters
    return hashlib.sha256(data).hexdigest()


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _store(result: Result, digest: str | None, *,
           env: Mapping[str, str] | None) -> tuple[Result, str | None]:
    """Keep one read, with ``digest`` (whom it names) set, matched, or opening or ending a
    span (the module doc); return the account's stored result and digest after it."""
    from moxi.store import transaction

    conn = readings.open_store(env)
    try:
        with transaction(conn):
            held = conn.execute(
                "SELECT observed_at, who_digest, matched_at FROM account_signins "
                "WHERE usage_account_id = ?", (result.usage_account_id,)).fetchone()
            newer = held is None or result.observed_at > held[0]
            who_digest, matched_at = (None, None) if held is None else (held[1], held[2])
            named = result.state == SIGNED_IN and digest is not None
            changed = named and who_digest is not None and digest != who_digest
            if changed:
                result = replace(result, tier=None, provider_plan_id=None)
            if named and newer:
                if who_digest is None:
                    who_digest, matched_at = digest, result.observed_at
                elif not changed:
                    matched_at = result.observed_at
                    conn.execute(
                        "UPDATE signin_spans SET ended_at = ? WHERE usage_account_id = ? "
                        "AND ended_at IS NULL",
                        (result.observed_at, result.usage_account_id))
                else:
                    _open_span(conn, result, started_at=matched_at)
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
                "pending_tier, pending_provider_plan_id, pending_at, last_tier_change, "
                "who_digest, matched_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(usage_account_id) DO UPDATE SET harness = excluded.harness, "
                "state = excluded.state, observed_at = excluded.observed_at, "
                "tier = excluded.tier, provider_plan_id = excluded.provider_plan_id, "
                "reason = excluded.reason, exit_code = excluded.exit_code, "
                "confirmed_tier = excluded.confirmed_tier, "
                "confirmed_provider_plan_id = excluded.confirmed_provider_plan_id, "
                "pending_tier = excluded.pending_tier, "
                "pending_provider_plan_id = excluded.pending_provider_plan_id, "
                "pending_at = excluded.pending_at, "
                "last_tier_change = excluded.last_tier_change, "
                "who_digest = excluded.who_digest, matched_at = excluded.matched_at",
                (result.usage_account_id, result.harness, result.state,
                 result.observed_at, result.tier, result.provider_plan_id,
                 result.reason, result.exit_code, confirmed, confirmed_id,
                 pending, pending_id, pending_at, changed_at, who_digest, matched_at))
            if account is not None and not changed:
                readings.sync_plan_epoch(conn, account, observed_at=result.observed_at)
        stored = _held(result.usage_account_id, env)
        assert stored is not None
        return stored.result, stored.who_digest
    finally:
        conn.close()


def _open_span(conn: Any, result: Result, *, started_at: float) -> None:
    """Open the account's span at ``started_at``, the last read that matched, and take the
    account off the readings stored inside it; with a span open already, nothing."""
    if conn.execute("SELECT 1 FROM signin_spans WHERE usage_account_id = ? "
                    "AND ended_at IS NULL", (result.usage_account_id,)).fetchone():
        return
    conn.execute(
        "INSERT INTO signin_spans (usage_account_id, harness, started_at) VALUES (?, ?, ?)",
        (result.usage_account_id, result.harness, started_at))
    readings.unattribute_span(conn, result.usage_account_id, started_at=started_at)


def _preview(result: Result, digest: str | None,
             held: _Held | None) -> tuple[Result, str | None]:
    """What `_store` would make of a read, worked out in memory: the result as it would
    be shown and the account's digest after it. Writes nothing. A read that matches shows
    no change even while a stored span is open."""
    who_digest = None if held is None else held.who_digest
    open_start = None if held is None else held.result.changed_since
    newer = held is None or result.observed_at > held.result.observed_at
    named = result.state == SIGNED_IN and digest is not None
    if named and who_digest is not None and digest != who_digest:
        result = replace(result, tier=None, provider_plan_id=None)
        if newer and open_start is None:
            open_start = held.matched_at                  # the span it would open
        return replace(result, changed_since=open_start), who_digest
    if not (named and newer):
        return replace(result, changed_since=open_start), who_digest
    if who_digest is None:
        return result, digest
    return result, who_digest                             # a match shows no change


class _Held(NamedTuple):
    """One account's stored result (its open span's start as ``changed_since``) and,
    beside it, its digest and when a read last matched it."""

    result: Result
    who_digest: str | None
    matched_at: float | None


def _refresh(account: Any, *, now: float | None, force: bool, persist: bool,
             env: Mapping[str, str] | None) -> tuple[Result, str | None]:
    """`refresh` without ``same_as``, and the account's digest after it."""
    when = time.time() if now is None else float(now)
    held = None if force and not persist else _held(account.id, env)
    if not force and held is not None and when - held.result.observed_at < READ_EVERY_S:
        return held.result, held.who_digest
    declaration = _declaration(account.harness)
    if declaration is None:
        result: Result = Result(account.id, account.harness, UNKNOWN, when,
                                reason=f"{account.harness} declares no sign-in status "
                                "command")
        digest = None
    else:
        result, digest = _read(account, declaration, now=when, env=env)
    if persist:
        return _store(result, digest, env=env)
    return _preview(result, digest,
                    held if held is not None else _held_quietly(account.id, env))


_STORED = (
    "SELECT s.usage_account_id, s.harness, s.state, s.observed_at, s.tier, "
    "s.provider_plan_id, s.reason, s.exit_code, s.confirmed_tier, "
    "s.confirmed_provider_plan_id, s.pending_tier, s.pending_provider_plan_id, "
    "s.pending_at, s.last_tier_change, (SELECT p.started_at FROM signin_spans p "
    "WHERE p.usage_account_id = s.usage_account_id AND p.ended_at IS NULL), "
    "s.who_digest, s.matched_at FROM account_signins s")


def _stored_rows(env: Mapping[str, str] | None, *, harness: str | None = None,
                 usage_account_id: str | None = None, quiet: bool = False,
                 ) -> list[_Held]:
    """The stored results, without creating or migrating a store: none for no store, one
    that can't be opened, or one at another step than this code's. With ``quiet``, none
    for one that SQLite can't read either."""
    import sqlite3

    from moxi.store import StoreError, connect

    target = readings.path(env)
    if not target.exists():
        return []
    try:
        conn = connect(target, create=False)
    except (StoreError, StoreTooNew):
        return []
    except sqlite3.Error:
        if quiet:
            return []
        raise
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if not readings.SPANS_STEP <= version <= len(readings.STEPS):
            return []
        query, args = _STORED, ()
        if usage_account_id is not None:
            query, args = query + " WHERE s.usage_account_id = ?", (usage_account_id,)
        elif harness is not None:
            query, args = query + " WHERE s.harness = ?", (harness,)
        rows = conn.execute(query, args).fetchall()
    except sqlite3.Error:
        if quiet:
            return []
        raise
    finally:
        conn.close()
    return [_Held(Result(*row[:14], changed_since=row[14]), row[15], row[16])
            for row in rows]


def _held(usage_account_id: str, env: Mapping[str, str] | None) -> _Held | None:
    found = _stored_rows(env, usage_account_id=usage_account_id)
    return found[0] if found else None


def _held_quietly(usage_account_id: str, env: Mapping[str, str] | None) -> _Held | None:
    """`_held`, or None when the store can't be read: for a read that stores nothing, or
    one that failed already."""
    try:
        return _held(usage_account_id, env)
    except Exception:  # noqa: BLE001 -- the stored state is only an addition here
        return None


def _with_same_as(results: Iterable[Result], digests: Mapping[str, str | None], *,
                  env: Mapping[str, str] | None, quiet: bool = False) -> list[Result]:
    """``results``, each with ``same_as`` set: the first other account in force
    (`accounts.all_accounts`) of its harness whose digest is its own. ``digests`` are the
    accounts' digests after a read; the rest come from the store as it is. An account not
    in force is named by none and names none. With ``quiet``, a config that can't be read
    names none."""
    results = list(results)
    if not results:
        return results
    try:
        in_force = accounts.all_accounts(env=env)
    except ConfigError:
        if not quiet:
            raise
        return results
    held = {item.result.usage_account_id: item.who_digest
            for item in _stored_rows(env, quiet=True)}
    held.update(digests)
    ids = {account.id for account in in_force}
    out = []
    for result in results:
        mine = held.get(result.usage_account_id)
        other = None
        if mine is not None and result.usage_account_id in ids:
            other = next((account.id for account in in_force
                          if account.id != result.usage_account_id
                          and account.harness == result.harness
                          and held.get(account.id) == mine), None)
        out.append(replace(result, same_as=other))
    return out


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
    "fix",
    "history",
    "latest",
    "refresh",
    "refresh_all",
    "state_of",
    "stored_all",
    "words",
    # keep-sorted end
]
