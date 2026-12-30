"""The five-minute limit-notice pass and `STATE/usage/notices.json`.

Each pass reads the limits store without a pull. A mark uses room's window-key parser
and mark-over test. A reset uses limits' period and opened rules. An `unscheduled-reset`
row fires once for each reset ahead of schedule that the readings store recorded for its
window and account (every account of the harness without one), observed after the row's
first check and no longer ago than the record keeps a firing (`KEEP_DAYS`); before any
row is decided, an account with such a reset observed since its last sign-in read is read
again at once, so a reading filed under the wrong account (`readings.unattribute_span`)
tells nobody. The firing is written under a lock before delivery, so a process that stops
after the write never sends that firing again.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from moxi import files, times
from moxi.paths import Layout

from . import limits, settings
from .settings import UNSCHEDULED_RESET, Notice

MODULE = "usage"
FILE = "notices.json"
LOCK = "notices.lock"
VERSION = 1
KEEP_DAYS = 8
LOCK_WAIT_S = 10.0
DAY_S = 86_400.0
#: The comms interface whose teller has the queue owner route (`to_queue_owner`).
OWNER_INTERFACE = 5
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class NoticeRecordError(ValueError):
    """The notices record is present but cannot be read."""


@dataclass(frozen=True, slots=True)
class Candidate:
    """A firing found in the readings store."""

    reset_at: float
    used_percent: float | None = None


def path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/usage/notices.json`."""
    return Layout(MODULE).state_dir(env) / FILE


def lock_path(env: Mapping[str, str] | None = None) -> Path:
    """The lock beside the notices record."""
    return Layout(MODULE).state_dir(env) / LOCK


def read_record(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The notices record as it is, or an empty record when it is absent."""
    target = path(env)
    try:
        raw = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return _empty()
    except OSError as exc:
        raise NoticeRecordError(f"the notice record cannot be read: {exc}") from exc
    try:
        value = json.loads(raw)
    except ValueError as exc:
        raise NoticeRecordError(f"the notice record is not JSON: {exc}") from exc
    if (not isinstance(value, dict) or value.get("v") != VERSION
            or not isinstance(value.get("checks"), list)
            or not isinstance(value.get("firings"), list)):
        raise NoticeRecordError("the notice record has a shape this usage cannot read")
    return value


def _empty() -> dict[str, Any]:
    return {"v": VERSION, "checks": [], "firings": []}


def run(*, dry_run: bool = False, now: float | None = None,
        env: Mapping[str, str] | None = None, say=print) -> int:
    """Run one notice pass. A dry run writes nothing and prints teller's preview."""
    now = time.time() if now is None else float(now)
    current = settings.current(env)
    if not dry_run:
        from . import signin

        signin.refresh_all(now=now, force=False, env=env)
        _read_signins_after_resets(now=now, env=env)
    rows = settings.notices(current)
    default_age = int(current["limits.max_age_s"])
    found_comms = _comms()
    told_by_key: dict[tuple[str, ...], Any] = {}
    if found_comms is not None and not dry_run:
        for told in found_comms.retry_told(MODULE):
            told_by_key[tuple(told.key)] = told
        _sync_told(tuple(told_by_key.values()), env=env)
        for told in found_comms.told_records(MODULE):
            told_by_key[tuple(told.key)] = told
        _sync_told(tuple(told_by_key.values()), env=env)
    if not dry_run:
        _persist_pruning(now=now, env=env)
    for row in rows:
        comms = _comms_for(row, found_comms)
        if row.kind == UNSCHEDULED_RESET:
            firings = _record_resets(row, _early_resets(row, now=now, env=env), now=now,
                                     env=env, dry_run=dry_run, comms_absent=comms is None)
        else:
            candidate = _candidate(row, now=now, env=env,
                                   max_age_s=(default_age if row.max_age_s is None
                                              else row.max_age_s))
            firing = _record(row, candidate, now=now, env=env, dry_run=dry_run,
                             comms_absent=comms is None)
            firings = [] if firing is None else [firing]
        if comms is not None and not dry_run and row.copy_to:
            _send_owed_copies(comms, row, env=env, told_by_key=told_by_key)
        for firing in firings:
            _deliver(comms, row, firing, env=env, dry_run=dry_run, say=say,
                     told_by_key=told_by_key)
    return 0


def _deliver(comms, row: Notice, firing: dict[str, Any], *, env: Mapping[str, str] | None,
             dry_run: bool, say, told_by_key: dict[tuple[str, ...], Any]) -> None:
    """Tell one recorded firing, and its copy once the first tries are done."""
    if comms is None:
        if dry_run:
            say(f"would record {row.harness} {row.window} {row.kind}, but comms is "
                f"not available: {firing['text']}")
        return
    told = _tell(comms, row, firing, dry_run=dry_run)
    if dry_run:
        for line in told.lines():
            say(line)
        if row.copy_to and _copy_ready(told, dry_run=True):
            copy = _tell_copy(comms, row, firing, told, dry_run=True)
            for line in copy.lines():
                say(line)
        return
    _sync_told((told,), env=env)
    told_by_key[tuple(told.key)] = told
    if row.copy_to and _first_tries_finished(told):
        copy = _tell_copy(comms, row, firing, told, dry_run=False)
        _sync_told((copy,), env=env)


def _read_signins_after_resets(*, now: float, env: Mapping[str, str] | None) -> None:
    """Read at once the sign-in of each account that reads one and has an unscheduled
    reset observed since its last read. One account's failed read stops nothing."""
    from moxi import harnesses as core_harnesses

    from . import accounts, readings, signin

    since = readings.cutoff(now, readings.history_days(env))
    newest: dict[str, float] = {}
    for reset in readings.stored_unscheduled_resets(since=since, env=env):
        newest[reset.usage_account_id] = max(newest.get(reset.usage_account_id, since),
                                             reset.observed_at)
    for account_id, seen in sorted(newest.items()):
        try:
            account = accounts.by_id(account_id, env=env)
        except ValueError:
            continue
        facts = core_harnesses.built_in().get(account.harness)
        if facts is None or facts.signin_status is None:
            continue
        last = signin.latest(account_id, env=env)
        if last is not None and last.observed_at >= seen:
            continue
        try:
            signin.refresh(account, now=now, force=True, env=env)
        except Exception:  # noqa: BLE001 -- a failed read leaves the notices to run
            continue


def _comms():
    """comms' teller API, interface 5 (with the queue owner route) when comms offers it,
    else interface 4, or None when it is absent, older or incomplete."""
    from moxi import modules

    for interface in (OWNER_INTERFACE, 4):
        found = modules.load("comms", interface=interface)
        api = found.api if found.ok else None
        if api is not None and all(callable(getattr(api, name, None))
                                   for name in ("tell", "retry_told", "told_records")):
            return api
    return None


def _comms_for(row: Notice, comms):
    """The teller a row's firing goes through: None, as for a home without comms, when
    the row tells the queue owner and this comms has no queue owner route."""
    if comms is None or not row.tell_queue_owner:
        return comms
    return comms if callable(getattr(comms, "queue_owner", None)) else None


def tell_route(row: Notice) -> dict:
    """The addresses for a notice itself, without its copy."""
    owner = {"to_queue_owner": True} if row.tell_queue_owner else {}
    return dict(to=row.to, to_live_agents=row.tell_live_agents,
                to_directors=row.tell_directors, **owner)


def _tell(comms, row: Notice, firing: dict[str, Any], *, dry_run: bool):
    return comms.tell(MODULE, MODULE, key=tuple(firing["key"]), text=firing["text"],
                      split=True, expires=row.expires,
                      interrupt=row.interrupt, keep_days=KEEP_DAYS, dry_run=dry_run,
                      **tell_route(row))


def _tell_copy(comms, row: Notice, firing: dict[str, Any], told, *, dry_run: bool):
    return comms.tell(MODULE, MODULE, key=tuple(firing["key"]) + ("copy",),
                      to=row.copy_to,
                      text=firing["copy_text"].format(told=_told_words(told)),
                      split=True, expires=row.expires, interrupt=False,
                      keep_days=KEEP_DAYS, dry_run=dry_run)


def _first_tries_finished(told) -> bool:
    if not told.sends:
        return getattr(told, "state", None) == "nobody"
    return all(send.tries and send.tries[0].outcome is not None for send in told.sends)


def _copy_ready(told, *, dry_run: bool) -> bool:
    if dry_run:
        return getattr(told, "state", None) == "would-send"
    return _first_tries_finished(told)


def _send_owed_copies(comms, row: Notice, *, env: Mapping[str, str] | None,
                      told_by_key: Mapping[tuple[str, ...], Any]) -> None:
    if not path(env).exists():
        return
    record = read_record(env)
    for firing in record["firings"]:
        if (firing.get("harness"), firing.get("window"), firing.get("kind"),
                firing.get("percent"), firing.get("usage_account")) != (
                    row.harness, row.window, row.kind, row.percent, row.usage_account):
            continue
        if "copy_delivery" in firing:
            continue
        told = told_by_key.get(tuple(firing.get("key") or ()))
        if told is None or not _first_tries_finished(told):
            continue
        copy = _tell_copy(comms, row, firing, told, dry_run=False)
        _sync_told((copy,), env=env)


def _told_words(told) -> str:
    return ", ".join(told.reached) if told.reached else "no one"


def _candidate(row: Notice, *, now: float, env: Mapping[str, str] | None,
               max_age_s: int) -> Candidate | None:
    parsed = limits._window_limit(row.window)
    if parsed is None:
        return None
    minutes, limit_id = parsed
    if limit_id is None:
        limit_id = limits.MAIN_LIMIT.get(row.harness)
    if limit_id is None:
        return None
    if row.kind == "mark":
        found = limits.window(row.harness, limit_id, minutes, now=now, env=env)
        if found is None:
            return None
        mark = limits.LimitMark(row.window, percent=row.percent)
        judged = limits._window_room(mark, kind="mark", row=found.row, now=now,
                                     max_age=float(max_age_s), blocked=False,
                                     turns_down=False)
        if judged.state != limits.FRESH or not judged.over:
            return None
        return Candidate(float(judged.resets_at), float(judged.used_percent))
    return _reset_candidate(row, minutes=minutes, limit_id=limit_id, now=now, env=env)


def _reset_candidate(row: Notice, *, minutes: int, limit_id: str, now: float,
                     env: Mapping[str, str] | None) -> Candidate | None:
    loaded = limits._window_readings(row.harness, limit_id, minutes, now=now, env=env)
    if loaded is None:
        return None
    found, _current, _account = loaded
    passed = [reading for reading in found
              if _finite(reading.resets_at) and float(reading.resets_at) <= now]
    if not passed:
        return None
    winner = max(passed, key=lambda reading: (float(reading.resets_at),
                                               reading.observed_at))
    held = limits.period(found, winner)
    if not any(_finite(reading.used_percent) and float(reading.used_percent) > 0
               for reading in held):
        return None
    if limits.opened(found, winner) is None:
        return None
    return Candidate(float(winner.resets_at))


def _early_resets(row: Notice, *, now: float, env: Mapping[str, str] | None) -> list[Any]:
    """The recorded unscheduled resets of an `unscheduled-reset` row's window and
    account, the oldest first: those under the history cap observed no longer ago than
    `KEEP_DAYS`. A firing is never older than its reset, so a reset whose firing the
    record dropped is always too old to be here, and is told once."""
    from . import readings

    parsed = limits._window_limit(row.window)
    if parsed is None:
        return []
    minutes, limit_id = parsed
    limit_id = limit_id if limit_id is not None else limits.MAIN_LIMIT.get(row.harness)
    since = readings.cutoff(now, min(readings.history_days(env), KEEP_DAYS))
    return [reset for reset in readings.stored_unscheduled_resets(since=since, env=env)
            if (reset.harness, reset.limit_id, reset.window_minutes) == (
                row.harness, limit_id, minutes)
            and row.usage_account in (None, reset.usage_account_id)]


def _record_resets(row: Notice, resets: list[Any], *, now: float,
                   env: Mapping[str, str] | None, dry_run: bool,
                   comms_absent: bool) -> list[dict[str, Any]]:
    """`_record` for an `unscheduled-reset` row: each new firing, recorded first."""
    names = _account_names(resets, env)
    if dry_run:
        return _decide_resets(read_record(env), row, resets, names, now=now, write=False,
                              comms_absent=comms_absent)[0]
    with files.lock(lock_path(env), timeout_s=LOCK_WAIT_S):
        record = read_record(env)
        firings, changed = _decide_resets(record, row, resets, names, now=now, write=True,
                                          comms_absent=comms_absent)
        if changed:
            files.atomic_write(path(env), json.dumps(record, indent=2, sort_keys=True) + "\n")
        return firings


def _decide_resets(record: dict[str, Any], row: Notice, resets: list[Any],
                   names: Mapping[str, str], *, now: float, write: bool,
                   comms_absent: bool) -> tuple[list[dict[str, Any]], bool]:
    """`_decide` for an `unscheduled-reset` row: one firing for each reset observed after
    the row's first check and not fired before; mutate `record` only when `write`."""
    changed = _prune(record, now=now, write=write)
    identity = _identity(row)
    check = next((item for item in record["checks"]
                  if item.get("identity") == identity), None)
    first = None if check is None else check.get("first_checked_at")
    if write:
        if check is None:
            record["checks"].append({"identity": identity, "checked_at": now,
                                     "first_checked_at": now})
        else:
            check["checked_at"] = now
        changed = True
    if not _finite(first):
        return [], changed
    out: list[dict[str, Any]] = []
    known = {tuple(item.get("key") or ()) for item in record["firings"]}
    for reset in resets:
        if reset.observed_at <= first:
            continue
        key = (row.harness, row.window, row.kind, reset.usage_account_id,
               limits.iso(reset.observed_at))
        if key in known:
            continue
        known.add(key)
        firing = _reset_firing(row, reset, key,
                               names.get(reset.usage_account_id, reset.usage_account_id),
                               now=now)
        if comms_absent and write:
            firing["delivery"] = {"state": "comms-absent", "why": "", "reached": [],
                                  "sends": []}
        if write:
            record["firings"].append(firing)
        out.append(firing)
    return out, changed


def _reset_firing(row: Notice, reset: Any, key: tuple[str, ...], account: str, *,
                  now: float) -> dict[str, Any]:
    fields = {"harness": row.harness, "account": account,
              "window": _window_words(row.window),
              "percent": _whole(reset.before_percent),
              "seen": _reset_words(reset.observed_at, now=now),
              "reset": _reset_words(reset.scheduled_reset_at, now=now), "told": ""}
    return {
        "key": list(key),
        "harness": row.harness,
        "window": row.window,
        "kind": row.kind,
        "percent": None,
        "usage_account": row.usage_account,
        "account": reset.usage_account_id,
        "seen_at": limits.iso(reset.observed_at),
        "reset_at": limits.iso(reset.scheduled_reset_at),
        "fired_at": limits.iso(now),
        "fired_epoch": now,
        "text": row.text.format_map(fields),
        "copy_text": row.copy_text.format_map({**fields, "told": "{told}"}),
    }


def _account_names(resets: list[Any], env: Mapping[str, str] | None) -> dict[str, str]:
    from . import accounts

    out: dict[str, str] = {}
    for account_id in {reset.usage_account_id for reset in resets}:
        try:
            out[account_id] = accounts.by_id(account_id, env=env).name or account_id
        except ValueError:
            out[account_id] = account_id
    return out


def _finite(value: Any) -> bool:
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value))


def _record(row: Notice, candidate: Candidate | None, *, now: float,
            env: Mapping[str, str] | None, dry_run: bool,
            comms_absent: bool) -> dict[str, Any] | None:
    """Record a new firing before returning it. A dry run only decides."""
    if dry_run:
        record = read_record(env)
        return _decide(record, row, candidate, now=now, write=False,
                       comms_absent=comms_absent)[0]
    target = path(env)
    with files.lock(lock_path(env), timeout_s=LOCK_WAIT_S):
        record = read_record(env)
        firing, changed = _decide(record, row, candidate, now=now, write=True,
                                  comms_absent=comms_absent)
        if changed:
            files.atomic_write(target, json.dumps(record, indent=2, sort_keys=True) + "\n")
        return firing


def _decide(record: dict[str, Any], row: Notice, candidate: Candidate | None, *,
            now: float, write: bool,
            comms_absent: bool) -> tuple[dict[str, Any] | None, bool]:
    """Decide one row against `record`; mutate it only when `write`."""
    pruned = _prune(record, now=now, write=write)
    identity = _identity(row)
    check = next((item for item in record["checks"]
                  if item.get("identity") == identity), None)
    previous = None if check is None else check.get("checked_at")
    changed = pruned
    if row.kind == "reset" and write:
        if check is None:
            record["checks"].append({"identity": identity, "checked_at": now})
        else:
            check["checked_at"] = now
        changed = True
    if candidate is None:
        return None, changed
    if row.kind == "reset" and (not _finite(previous) or candidate.reset_at <= previous):
        return None, changed
    key = list(_firing_key(row, candidate.reset_at))
    if any(item.get("key") == key for item in record["firings"]):
        return None, changed
    firing = _firing(row, candidate, now=now)
    if comms_absent and write:
        firing["delivery"] = {"state": "comms-absent", "why": "", "reached": [], "sends": []}
    if write:
        record["firings"].append(firing)
        changed = True
    return firing, changed


def _identity(row: Notice) -> list[Any]:
    base = [row.harness, row.window, row.kind, row.percent]
    return base + [row.usage_account] if row.kind == UNSCHEDULED_RESET else base


def _percent_segment(value: float | None) -> str:
    number = float(value)
    if number == int(number):
        return str(int(number))
    return repr(number)


def _firing_key(row: Notice, reset_at: float) -> tuple[str, ...]:
    percent = _percent_segment(row.percent) if row.kind == "mark" else "reset"
    return row.harness, row.window, row.kind, percent, limits.iso(reset_at)


def _firing(row: Notice, candidate: Candidate, *, now: float) -> dict[str, Any]:
    fields = _fields(row, candidate, now=now)
    copy_fields = {**fields, "told": "{told}"}
    return {
        "key": list(_firing_key(row, candidate.reset_at)),
        "harness": row.harness,
        "window": row.window,
        "kind": row.kind,
        "percent": row.percent,
        "reset_at": limits.iso(candidate.reset_at),
        "fired_at": limits.iso(now),
        "fired_epoch": now,
        "text": row.text.format_map(fields),
        "copy_text": row.copy_text.format_map(copy_fields),
    }


def _sync_told(told_records, *, env: Mapping[str, str] | None) -> None:
    """Copy teller's outcome words into matching usage firings."""
    records = tuple(told_records)
    if not records or not path(env).exists():
        return
    with files.lock(lock_path(env), timeout_s=LOCK_WAIT_S):
        record = read_record(env)
        changed = False
        for told in records:
            key = list(told.key)
            is_copy = bool(key and key[-1] == "copy")
            firing_key = key[:-1] if is_copy else key
            firing = next((item for item in record["firings"]
                           if item.get("key") == firing_key), None)
            if firing is None:
                continue
            field = "copy_delivery" if is_copy else "delivery"
            firing[field] = _delivery(told)
            changed = True
        if changed:
            files.atomic_write(path(env), json.dumps(record, indent=2, sort_keys=True) + "\n")


def _delivery(told) -> dict[str, Any]:
    return {
        "state": told.state,
        "why": str(getattr(told, "why", "") or ""),
        "reached": list(told.reached),
        "sends": [{
            "to": list(send.to),
            "state": send.state,
            "outcomes": [attempt.outcome for attempt in send.tries],
            "code": send.code,
            "why": send.why,
        } for send in told.sends],
    }


def _fields(row: Notice, candidate: Candidate, *, now: float) -> dict[str, str]:
    return {
        "harness": row.harness,
        "window": _window_words(row.window),
        "percent": "" if candidate.used_percent is None else _whole(candidate.used_percent),
        "reset": _reset_words(candidate.reset_at, now=now),
        "told": "",
    }


def _whole(value: float | None) -> str:
    return "" if value is None else f"{float(value):.0f}"


def _window_words(window: str) -> str:
    label, _, scope = window.partition(" ")
    if label == "5h":
        words = "5-hour"
    elif label == "7d":
        words = "weekly"
    elif label.endswith("m") and label[:-1].isdigit():
        words = f"{int(label[:-1])}-minute"
    else:
        words = label
    return f"{words} {scope}" if scope else words


def _reset_words(reset_at: float, *, now: float) -> str:
    """A reset in the core's shown zone and clock, led by its weekday."""
    zone = times.zone()
    moment = (datetime.datetime.fromtimestamp(reset_at).astimezone()
              if zone is None else datetime.datetime.fromtimestamp(reset_at, zone))
    return f"{WEEKDAYS[moment.weekday()]} {times.day(reset_at)} {times.clock(reset_at)}"


def _prune(record: dict[str, Any], *, now: float, write: bool) -> bool:
    cutoff = now - KEEP_DAYS * DAY_S
    checks = [item for item in record["checks"] if _finite(item.get("checked_at"))
              and item["checked_at"] >= cutoff]
    firings = [item for item in record["firings"] if _finite(item.get("fired_epoch"))
               and item["fired_epoch"] >= cutoff]
    changed = len(checks) != len(record["checks"]) or len(firings) != len(record["firings"])
    if write:
        record["checks"][:] = checks
        record["firings"][:] = firings
        return changed
    return False


def _persist_pruning(*, now: float, env: Mapping[str, str] | None) -> None:
    if not path(env).exists():
        return
    with files.lock(lock_path(env), timeout_s=LOCK_WAIT_S):
        record = read_record(env)
        if _prune(record, now=now, write=True):
            files.atomic_write(path(env),
                               json.dumps(record, indent=2, sort_keys=True) + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    """`moxi-usage-notice`: one pass of the limit notices."""
    parser = argparse.ArgumentParser(
        prog="moxi-usage-notice",
        description="Check usage's configured limit notices once.")
    parser.add_argument("--dry-run", action="store_true",
                        help="print what would be told; send and record nothing")
    args = parser.parse_args(argv)
    return run(dry_run=args.dry_run)


__all__ = ["Candidate", "NoticeRecordError", "path", "lock_path", "read_record",
           "run", "main", "KEEP_DAYS"]
