"""Sample machine memory, record shortages, and tell the people who can act."""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from moxi import files, times
from moxi.config import ConfigError

from . import memory_read, memory_rules, memory_words, settings, tick_stamp, watch

FILE = "memory-warning.json"
INTERVAL_S = 5
HOLDERS_TIMEOUT_S = 5
CPU_LIMIT_S = 0.5
SLOW_PASSES = 5
HELD = frozenset({"held-cold", "held-flag", "unbound", "waiting"})


@dataclass(frozen=True)
class Notice:
    key: tuple[str, ...]
    text: str
    to: str
    kind: str


@dataclass(frozen=True)
class Record:
    rules: memory_rules.Rules = memory_rules.Rules()
    previous: memory_words.PreviousHolders | None = None
    lines: tuple[str, ...] = ()
    last: str = ""
    pending: tuple[Notice, ...] = ()
    passes_until_scan: int = 0
    slow: bool = False


def record_path() -> Path:
    return tick_stamp.state_dir() / FILE


def read_record(path: Path) -> Record:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Record()
    shortage = data["rules"]["shortage"]
    if shortage is not None:
        signs = shortage["first"]
        signs["growing"] = tuple(signs["growing"])
        shortage["first"] = memory_rules.Signs(**signs)
        shortage = memory_rules.Shortage(**shortage)
    history = tuple(memory_rules.Reading(**row) for row in data["rules"]["history"])
    previous = data["previous"]
    pending = tuple(Notice(tuple(row["key"]), row["text"], row["to"], row["kind"])
                    for row in data["pending"])
    return Record(memory_rules.Rules(history, shortage),
                  memory_words.PreviousHolders(**previous) if previous is not None else None,
                  tuple(data["lines"]), data["last"], pending,
                  data["passes_until_scan"], slow=data["slow"])


def _save(path: Path, record: Record) -> None:
    files.atomic_write(path, json.dumps(asdict(record), separators=(",", ":")) + "\n")


@dataclass(frozen=True)
class Clock:
    now: Callable[[], float] = time.time
    monotonic: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    cpu: Callable[[], float] = time.process_time


class HolderReader:
    """Give a snapshot a deadline even if an OS or endpoint read gets stuck."""

    def __init__(self, read: Callable[..., memory_read.Holders | None] = memory_read.read_holders,
                 *, timeout_s: float = HOLDERS_TIMEOUT_S):
        self.read = read
        self.timeout_s = timeout_s
        self.future: Future[memory_read.Holders | None] | None = None

    def __call__(self, memory: memory_read.MachineMemory) -> memory_read.Holders | None:
        if self.future is not None and not self.future.done():
            return None
        deadline = time.monotonic() + self.timeout_s
        future: Future[memory_read.Holders | None] = Future()
        self.future = future

        def work() -> None:
            try:
                future.set_result(self.read(memory, before=lambda: time.monotonic() < deadline))
            except Exception as exc:  # noqa: BLE001 -- an unreadable process list is optional
                future.set_exception(exc)

        threading.Thread(target=work, name="launcher-memory-holders", daemon=True).start()
        try:
            holders = future.result(timeout=max(0, deadline - time.monotonic()))
            return holders if time.monotonic() < deadline else None
        except TimeoutError:
            return None
        except Exception as exc:  # noqa: BLE001 -- send the figures even when the list fails
            print(f"launcher memory: process list unreadable ({type(exc).__name__})", file=sys.stderr)
            return None


def _send(comms: watch.Comms, notice: Notice, to: str) -> bool:
    key = (*notice.key, "to", to)
    try:
        told = comms.api.tell(
            watch.MODULE, watch.SENDER, key, to, notice.text,
            expires="30m", interrupt=notice.kind != "over",
        )
        if told.already_told and told.state == "trying":
            told = next(iter(comms.api.retry_told(watch.MODULE, prefix=key)), told)
    except Exception as exc:  # noqa: BLE001 -- try the next name when comms can't tell this one
        print(f"launcher memory: comms tell failed ({type(exc).__name__})", file=sys.stderr)
        return False
    return any(send.state == "sent" and send.deliveries
               and any(word and word not in HELD for word in send.deliveries.values())
               for send in told.sends)


def _send_operator(comms: watch.Comms, notice: Notice) -> bool:
    if comms.level < watch.OPERATOR_INTERFACE:
        return False
    key = (*notice.key, "operator")
    try:
        answer = comms.api.tell_operator(
            watch.MODULE, watch.SENDER, key, notice.text, "", ring=False,
        )
        told = answer.told
        if told is not None and told.already_told and told.state == "trying":
            told = next(iter(comms.api.retry_told(watch.MODULE, prefix=key)), told)
    except Exception as exc:  # noqa: BLE001 -- leave an undelivered warning pending
        print(f"launcher memory: operator tell failed ({type(exc).__name__})", file=sys.stderr)
        return False
    return told is not None and told.state == "sent"


def _receivers(comms: watch.Comms, names: Sequence[str]) -> Sequence[str]:
    if names or comms.level < watch.OWNER_INTERFACE:
        return names
    try:
        owner = comms.api.queue_owner()
    except Exception:  # noqa: BLE001 -- an unreadable owner leaves the operator route
        return ()
    return (owner,) if owner else ()


def _same_name(first: str, second: str) -> bool:
    return first.casefold().removesuffix("@global") == second.casefold().removesuffix("@global")


def tell(comms: watch.Comms, notice: Notice, names: Sequence[str]) -> bool:
    """Tell the affected session and one separate receiver, or the operator."""
    own_reached = not notice.to or _send(comms, notice, notice.to)
    for name in _receivers(comms, names):
        if not _same_name(name, notice.to) and _send(comms, notice, name):
            return own_reached
    return _send_operator(comms, notice) and own_reached


def _reading_lines(at: float, memory: memory_read.MachineMemory,
                   holders: tuple[str, ...]) -> tuple[str, ...]:
    lines = [f"At {times.clock(at, show_seconds=True)}, {memory_words.available(memory)} available."]
    if memory.swap_used_mib or memory.swap_free_mib:
        lines.append(f"Swap: {memory_words.size(memory.swap_used_mib)} used, "
                     f"{memory_words.size(memory.swap_free_mib)} free.")
    if memory.pressure:
        lines.append(f"System pressure: {memory.pressure}.")
    return (*lines, *holders)


def _sample(record: Record, memory: memory_read.MachineMemory,
            holders: memory_read.Holders | None, row: memory_rules.Reading,
            previous: memory_words.PreviousHolders | None, low_percent: float) -> Record:
    rules, events = memory_rules.evaluate([row], state=record.rules, low_percent=low_percent)
    pending = record.pending
    last = record.last
    for event in events:
        last, to = memory_words.message(event, memory, holders, previous, rules.history)
        key = ("memory-warning", float(event.began_at).hex(), event.kind)
        if event.kind == "over":
            pending = ()
        pending += (Notice(key, last, to, event.kind),)
    words, _ = memory_words.holder_words(holders, row.at, previous)
    return replace(record, rules=rules, last=last, pending=pending,
                   lines=_reading_lines(row.at, memory, words))


def _run_pass(path: Path, names: Sequence[str], low_percent: float, clock: Clock,
              read_memory: Callable[[], memory_read.MachineMemory],
              read_holders: Callable[[memory_read.MachineMemory], memory_read.Holders | None],
              read_comms: Callable[[], watch.Comms | None]) -> None:
    record = read_record(path)
    previous = record.previous
    started, began_cpu_s = clock.monotonic(), clock.cpu()
    sample_due = started
    ends_pass = False
    starts_pass = True
    watch_minute = False
    while not ends_pass:
        at = clock.now()
        memory = read_memory()
        under_pressure = memory.critical or memory.available_mib < memory.total_mib / 4
        watch_minute = watch_minute or under_pressure
        scan = watch_minute or record.passes_until_scan == 0
        holders = read_holders(memory) if scan else None
        sample_due += INTERVAL_S
        ends_pass = not watch_minute or sample_due >= started + memory_rules.MINUTE_S
        ends_pass = ends_pass or clock.monotonic() >= started + memory_rules.MINUTE_S
        row = memory_rules.Reading(
            at=at, total_mib=memory.total_mib, available_mib=memory.available_mib,
            critical=memory.critical, sessions=holders.sessions() if holders is not None else None,
            starts_pass=starts_pass, ends_pass=ends_pass,
        )
        last_pending = record.pending
        record = _sample(record, memory, holders, row, previous, low_percent)
        if holders is not None and (starts_pass or record.previous == previous):
            record = replace(record, previous=memory_words.PreviousHolders(
                at, {group.key: group.held_mib for group in holders.groups},
            ))
        if ends_pass:
            slow = record.slow or clock.cpu() - began_cpu_s > CPU_LIMIT_S and not watch_minute
            remaining = (SLOW_PASSES - 1 if slow else 0) if scan else record.passes_until_scan - 1
            record = replace(record, slow=slow, passes_until_scan=remaining)
        _save(path, record)
        if record.pending and (starts_pass or record.pending != last_pending):
            comms = read_comms()
            pending = tuple(notice for notice in record.pending
                            if (comms is None or not tell(comms, notice, names))
                            and notice.kind != "over")
            if pending != record.pending:
                record = replace(record, pending=pending)
                _save(path, record)
        if not ends_pass:
            # Take at most one reading per slot, even if a previous one ran late.
            now = clock.monotonic()
            while sample_due + INTERVAL_S <= now and sample_due < (
                started + memory_rules.MINUTE_S - INTERVAL_S
            ):
                sample_due += INTERVAL_S
            clock.sleep(max(0, sample_due - now))
        starts_pass = False


def run(*, current=None, clock: Clock = Clock(), read_memory=memory_read.read_memory,
        read_holders=None, read_comms=watch.comms_of) -> None:
    """Run the timer's pass, or return before taking a lock if switched off."""
    current = settings.unchecked().values if current is None else current
    if not current.get("memory_warning.enabled", False):
        return
    path = record_path()
    if read_holders is None:
        read_holders = HolderReader()
    names = tuple(dict.fromkeys(name.strip() for name in current.get("memory_warning.to", ())
                                if name.strip()))
    low_percent = current.get("memory_warning.low_percent", memory_rules.DEFAULT_LOW_PERCENT)
    try:
        with files.lock(path.with_suffix(".lock"), timeout_s=0):
            _run_pass(path, names, low_percent, clock, read_memory, read_holders, read_comms)
    except files.LockTimeout:
        return


def main() -> int:
    """The scheduler entry point."""
    try:
        run()
    except (OSError, ConfigError, ValueError, TypeError, KeyError) as exc:
        print(f"launcher memory: {exc}", file=sys.stderr)
        return 1
    return 0
