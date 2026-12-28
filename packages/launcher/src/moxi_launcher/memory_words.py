"""Words for the memory warning and its last reading."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from moxi import times

from .memory_read import Holder, Holders, MachineMemory
from .memory_rules import GAP_S, GROWTH_S, Event, Reading

MAX_HOLDERS = 5


def size(mib: float) -> str:
    return f"{mib / 1024:.1f} GB"


def available(memory: MachineMemory) -> str:
    return f"{size(memory.available_mib)} of {size(memory.total_mib)}"


@dataclass(frozen=True)
class PreviousHolders:
    at: float
    amounts: dict[str, float]


def _growth(group: Holder, previous: PreviousHolders | None) -> float:
    if previous is None:
        return 0.0
    if group.key in previous.amounts:
        return group.held_mib - previous.amounts[group.key]
    if group.earliest > previous.at:
        return group.held_mib
    return 0.0


def _age(age_s: float) -> str:
    return times.duration(age_s)


def _holder_line(group: Holder, growth_mib: float, at: float,
                 previous: PreviousHolders | None) -> str:
    label = f"{group.name}'s session" if group.session else group.name
    line = f"- {label}: {size(group.held_mib)}"
    count = len(group.processes)
    if count > 1:
        line += f" in {count:,} processes"
    if growth_mib > 0 and previous is not None:
        line += f", up {size(growth_mib)} over {_age(at - previous.at)}"
    if group.session and count > 1:
        sizes = defaultdict(float)
        counts = Counter(process.name for process in group.processes if process.name)
        for process in group.processes:
            if process.name:
                sizes[process.name] += process.held_mib or 0
        if sizes:
            program = max(sizes, key=lambda name: (sizes[name], counts[name], name))
            if sizes[program] > group.held_mib / 2 and counts[program] > 1:
                line += f". Most of it is {counts[program]:,} copies of {program}"
                if group.launch_word == "codex exec":
                    line += ", started by `codex exec`"
    elif group.earliest and at > group.earliest:
        age = _age(at - group.earliest)
        line += f", all started in the last {age}" if count > 1 else f", running for {age}"
    return line + "."


def holder_words(holders: Holders | None, at: float, previous: PreviousHolders | None,
                 growing: Sequence[str] = ()) -> tuple[tuple[str, ...], Holder | None]:
    if holders is None:
        return ("The process list was unavailable.",), None
    if previous is not None and not 0 < at - previous.at <= GAP_S:
        previous = None
    growth = {group.key: _growth(group, previous) for group in holders.groups}
    groups = sorted(holders.groups, key=lambda group: (
        -max(0, growth[group.key]), -group.held_mib, group.key,
    ))
    growth_mib = sum(max(0, amount) for amount in growth.values())
    culprit = next((group for group in groups if group.session and (
        group.key in growing or growth_mib > 0 and growth[group.key] >= growth_mib / 2
    )), None)
    if culprit is not None:
        groups.remove(culprit)
        groups.insert(0, culprit)
    lines = [_holder_line(group, growth[group.key], at, previous) for group in groups[:MAX_HOLDERS]]
    if holders.unnamed_mib > 0:
        remainder = f"- {size(holders.unnamed_mib)} that Moxi can't name."
        if len(lines) == MAX_HOLDERS:
            lines[-1] = remainder
        else:
            lines.append(remainder)
    return tuple(lines), culprit


def message(event: Event, memory: MachineMemory, holders: Holders | None,
            previous: PreviousHolders | None, history: Sequence[Reading]) -> tuple[str, str]:
    """The message and the comms name of the session behind it, if known."""
    if event.kind == "over":
        return (f"Over: {available(memory)} are free again. It was short from "
                f"{times.clock(event.began_at)} to {times.clock(event.last_sign_at)}.", "")
    lines, culprit = holder_words(holders, event.at, previous, event.signs.growing)
    growing_only = event.signs.growing and not (event.signs.low or event.signs.falling)
    if growing_only and holders is not None:
        growing = next(group for group in holders.groups if group.key == event.signs.growing[0])
        amounts = [(row.sessions or {}).get(growing.key, 0) for row in history
                   if row.sessions is not None and 0 < event.at - row.at <= GROWTH_S]
        growth_mib = growing.held_mib - min(amounts, default=growing.held_mib)
        lead = (f"{growing.name}'s session keeps growing: {size(growing.held_mib)}, "
                f"up {size(growth_mib)} within ten minutes. {available(memory)} are left.")
    else:
        lead = f"This computer is running out of memory: {available(memory)} left."
        old = next((row for row in reversed(history) if event.at - GAP_S <= row.at < event.at
                    and row.starts_pass), None)
        if old is not None:
            lead = (lead.removesuffix(".") + f", {size(old.available_mib)} "
                    f"at {times.clock(old.at)}.")
    if event.kind == "worse":
        lead = "Worse: " + lead[0].lower() + lead[1:]
    if memory.swap_used_mib > 0 and memory.swap_free_mib == 0:
        lead += " Swap is full."
    if memory.pressure:
        lead += f" System pressure: {memory.pressure}."
    body = [lead, "", "What took it:", *lines, ""]
    if culprit is not None:
        if culprit.to:
            body.append(f"What you can do: ask {culprit.to} to stop that command. "
                        f"This warning also goes to {culprit.to}.")
        else:
            body.append(f"What you can do: check {culprit.name}'s session for the growing command.")
    else:
        if holders is not None:
            largest = max((group for group in holders.groups if group.session),
                          key=lambda group: group.held_mib, default=None)
            body.append("No agent session is behind it.")
            if largest is not None:
                body[-1] += f" The largest one is {largest.name}, with {size(largest.held_mib)}."
        body.append("What you can do: start no build, test run or browser until this is over, "
                    "and ask the agents you lead to do the same.")
    body.extend(["Moxi stops nothing by itself and tells you when it's over.",
                 "Look again: moxi launcher memory"])
    return "\n".join(body), culprit.to if culprit is not None else ""
