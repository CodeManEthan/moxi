"""The approval watch: services' own timer that exists while there is something to watch.

`services/approvals` (or the first free `approvals-2`, `approvals-3` and on, when a user's
row already has that name: the store holds the name chosen, and it stays) runs a pass
every 15 minutes. It has no switch: services' run-time declarations (`units.declared()`)
hold it while any approval, mark or message not yet heard is on record, or a timer's pause
record holds an entry (`moxi.units.pause_records`), and not otherwise. A pass never
removes its own unit; the next changing `moxi services` command or install does.

A pass (`run_pass`):

1. finishes every mark, tells of each pause that ran out and removes it
   (`acts.end_run_out`), and delivers what is owed;
2. reads every row, and records what that read shows of an on and an off made outside
   `moxi services` (`acts.settle_seen`);
3. reads each approved row against its supervisor (`approvals.settle` under the core
   lock): a change ends the approval, records the message and turns a timer off or holds
   a daemon's new version back; then a module daemon's program that changed is put
   back, and its other changes told (`daemons.run`);
4. records a yes typed at `moxi install` that is not on record yet, reads the answers to
   the watch's own asks and does what each yes was asked for (`asking.read_asks`), and
   lets the launcher's requests of ended requests go (`asking.let_go`);
5. tells of what runs without approval: a row that reads on, and each timer armed here
   that no row holds, once each;
6. finishes the marks and delivers again.

A changing command (`after_command`) finishes marks, tells of each pause that ran out
(`resume` only after its own work, as it reads its own first), lets the launcher's
requests of ended requests go and delivers before its own work and after it, records a yes
at `moxi install`, and keeps the watch's unit as the store needs it: written again when it is missing, enabled when it is off, each told when the store
says the watch had been written; removed once nothing is left to watch. Nothing it does
fails the command or changes its exit code.

`land` is the step `SETUP` takes after migrating the store (see `lifecycle`).
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from moxi import units

from . import approvals, asking, daemons, rows, store, told
from .errors import ServicesError
from .rows import MODULE, ModuleRow, UserRow

#: The console script a pass runs as.
SCRIPT = "moxi-services-approvals"
#: How often a pass runs.
EVERY = "15m"
#: The watch's row reads this.
DOC = "runs while something is approved"
#: The watch's name and what it is for, as a person reads them on a page.
_TITLE = "Approval watch"
_PURPOSE = ("Turns off an approved timer that was changed, holds back a changed daemon, "
            "and tells the operator.")
#: Why its stop, disable or removal is refused.
KEEPS = "services keeps this timer while something is approved"
#: How long a read made under `moxi install` may take, in seconds.
LAND_SECONDS = 10.0
#: Who acts in a pass.
BY_WATCH = "the approval watch"


# --- its name and its declaration --------------------------------------------------------

def first_free(taken: set[str]) -> str:
    """`approvals`, or the first of `approvals-2`, `approvals-3` and on that isn't in
    `taken`."""
    if store.WATCH_NAME not in taken:
        return store.WATCH_NAME
    n = 2
    while f"{store.WATCH_NAME}-{n}" in taken:
        n += 1
    return f"{store.WATCH_NAME}-{n}"


def reserved_name() -> str:
    """The watch's name: the store's, or the one it would take with no store yet."""
    found = store.read_watch()
    if found is not None:
        return found.name
    return first_free({row.name for row in store.read_rows()})


def needs(conn) -> bool:
    """Whether there is something to watch: an approval standing, a mark, a message not
    yet heard, an ask of the watch's own whose request is still open, or a pause record
    with an entry."""
    if not store.is_told_store(conn):
        return False
    if units.pause_records():
        return True
    ledger = store.ledger_of(conn)
    open_ids = {r.id for r in ledger.requests if r.ended is None}
    return (any(a.ended is None for a in ledger.approvals) or bool(ledger.marks)
            or any(m.state in told.UNHEARD
                   # An ask of the watch's own waits on its request.
                   or (m.ask_state in (store.ASK_ASKED, store.ASK_LATER)
                       and m.request in open_ids)
                   for m in store.messages_of(conn)))


def declared_name() -> str | None:
    """The watch's name while it is declared, else None. Raises as `store.read_rows`
    does."""
    found = store._read(None, lambda conn, _: (store.watch_of(conn), needs(conn)),
                        (None, False), strict=True)
    record, needed = found
    return record.name if record is not None and needed else None


def argv() -> list[str]:
    """What a pass runs: the console script, or this module where the environment holds
    no such script."""
    import moxi.paths

    try:
        return [str(moxi.paths.script(SCRIPT))]
    except (FileNotFoundError, OSError):
        return [sys.executable, "-P", "-m", "moxi_services.watch"]


def entry() -> dict[str, object]:
    """The watch's run-time declaration."""
    return {"argv": argv(), "every": EVERY, "doc": DOC, "title": _TITLE,
            "purpose": _PURPOSE}


def declared() -> dict[str, dict[str, object]]:
    """`{name: entry}` while the watch is declared, else empty."""
    name = declared_name()
    return {} if name is None else {name: entry()}


def is_watch(row) -> bool:
    """Whether `row` is the approval watch's row."""
    if not isinstance(row, ModuleRow) or row.module != MODULE:
        return False
    try:
        found = store.read_watch()
    except ServicesError:
        return False
    return found is not None and row.name == found.name


def watch_row(name: str) -> ModuleRow:
    """The watch's row, as services' own."""
    return ModuleRow(module=MODULE, name=name, kind="timer", switch=None, doc=DOC,
                     platforms=None, every=EVERY, at=None, days=None, title=_TITLE,
                     purpose=_PURPOSE)


# --- keeping its unit ---------------------------------------------------------------------

def _state(name: str):
    from . import state

    try:
        return state.read_one(watch_row(name))
    except Exception:  # noqa: BLE001 - a read that fails says nothing
        return None


def is_off(st) -> bool:
    """Whether the watch's written unit won't run at its next time: turned off, or stopped
    while still enabled, which its `enabled` alone doesn't show."""
    return st.enabled is False or st.state != "active"


def keep_unit(lines: list[str]) -> None:
    """Keep the watch's unit as the store needs it, under the core lock: written when
    it is missing and enabled when it is off while something is watched (each told when
    the store says the watch had been written), removed once nothing is."""
    from . import acts

    record = store.read_watch()
    if record is None or units.backend() is None:
        return
    name = declared_name()
    with acts._locked():
        st = _state(record.name)
        written_here = st is not None and st.state not in ("missing", "nobackend")
        if name is None:
            if written_here:
                applied = units.apply(units.plan(MODULE, only=[record.name]),
                                      say=lambda _line: None)
                lines.extend(line for a in applied for line in a.lines)
            return
        if st is not None and st.state == "unknown":
            return
        missing = not written_here
        off = written_here and is_off(st)
        if missing:
            applied = units.apply(units.plan(MODULE, only=[name]), say=lambda _line: None)
            if not all(a.ok for a in applied):
                lines.extend(line for a in applied for line in a.lines)
                return
        if off:
            acted = units.enable(MODULE, [name])
            if not all(a.ok for a in acted):
                lines.extend(line for a in acted for line in a.lines)
                return
        seen_before = record.seen is not None
        at = store.now()

        def change(conn):
            if (missing or off) and seen_before:
                subject, text = told.watch_back(rows.row_id(MODULE, name),
                                                since=record.checked or record.seen,
                                                missing=missing)
                told.owe(conn, subject, text, [rows.row_id(MODULE, name)])
            store.set_watch(conn, seen=at)
        store.write(change)


# --- a yes at `moxi install`, and what runs without approval ------------------------------

def _rows() -> list:
    found: list = []
    own = rows.own_units()
    try:
        found += [r for r in store.read_rows() if r.name not in own]
    except ServicesError:
        pass
    return found + rows.module_rows()[0]


def take_install_yes(lines: list[str]) -> int:
    """Record each yes typed at `moxi install` that every read counts already, with the
    way `install`, once for a row and digest. Returns how many were recorded."""
    from . import acts

    taken = 0
    ledger = store.read_ledger()
    for row in _rows():
        if not approvals.applies(row) or ledger.standing(row.id) is not None:
            continue
        if ledger.mark(row.id) is not None:
            continue
        digest = approvals.read_digest(row)
        if digest.value is None or (row.id, digest.value) in ledger.taken:
            continue
        if not approvals.install_yes(row, digest):
            continue
        with acts._locked():
            if store.read_ledger().standing(row.id) is not None:
                continue
            from . import state

            on = approvals.reads_on(row, state.read_one(row), flag=state.flag(row))
            approvals.record(row, digest.value, way="install", pointer=None,
                             by=approvals.BY_INSTALL, block=digest.block,
                             used_by=approvals.BY_INSTALL if on else None)
            taken += 1
            ledger = store.read_ledger()
    return taken


def unregistered(armed_refs, listed) -> list[str]:
    """The timers armed here that no row holds and that aren't Moxi's own, as the
    doctor reads them (Task Scheduler's paths without regard to case)."""
    windows = units.backend() == "schtasks"

    def fold(ref: str) -> str:
        return ref.casefold() if windows else ref
    held = {fold(r.unit) for r in listed if isinstance(r, UserRow) and r.unit}
    return sorted(ref for ref in armed_refs
                  if fold(ref) not in held and not rows.is_own_ref(ref))


def _found_texts(conn, unapproved_rows, unit_refs, digests) -> tuple[str, str] | None:
    """One message for everything found running without approval, or None. `digests`
    holds each row's digest, read before the transaction."""
    told_of = store.told_of(conn)
    new_rows = [r for r in unapproved_rows if r.id not in told_of]
    new_units = [ref for ref in unit_refs if f"unit:{ref}" not in told_of]
    if not new_rows and not new_units:
        return None
    asks = None
    if len(new_rows) == 1 and not new_units:
        row = new_rows[0]
        digest = digests.get(row.id) or approvals.Digest(None, problem="not read")
        request, ledger = None, store.ledger_of(conn)
        if digest.value is not None:
            asked = ledger.waiting(row.id)
            request = asked if asked is not None and asked.digest == digest.value else \
                approvals._ask(conn, row, digest, asked_by=approvals.BY_CHANGE,
                               asker=store.ASKER_SERVICES)
        texts = dict(block=list(digest.block) or [row.id],
                     ended=ledger.last_ended(row.id) is not None)
        subject, text = told.unapproved(row.id, approvals.arg(row), row.kind,
                                        code=None if request is None else request.code,
                                        **texts)
        if request is not None:
            _, words = told.unapproved(row.id, approvals.arg(row), row.kind, code=None,
                                       ask=True, **texts)
            asks = (store.ASK_APPROVE, request.id, words)
    else:
        subject, text = told.found(len(new_rows), len(new_units))
    ident = told.owe(conn, subject, text,
                     [r.id for r in new_rows] + [f"unit:{u}" for u in new_units], asks=asks)
    for r in new_rows:
        store.set_told(conn, r.id, ident)
    for ref in new_units:
        store.set_told(conn, f"unit:{ref}", ident)
    return subject, text


def running_unapproved(listed, views=None) -> list:
    """The rows that read on with no approval: never approved, no mark and no hold."""
    from . import verdict

    ledger = store.read_ledger()
    views = verdict.views(listed) if views is None else views
    out = []
    for view in views:
        row = view.row
        if not approvals.applies(row) or is_watch(row):
            continue
        found = approvals.state_of(row, ledger, flag=view.flag, st=view.st,
                                   digest=lambda r=row: approvals.read_digest(r))
        if found is not None and found.state == approvals.UNAPPROVED:
            out.append(row)
    return out


def tell_found(unapproved_rows, unit_refs) -> bool:
    """Record one message for what runs without approval that the operator wasn't told
    of; whether one was recorded. Makes the store only when there is something to
    record."""
    if not unapproved_rows and not unit_refs:
        return False
    try:
        told_of = store.read_told()
    except ServicesError:
        told_of = {}
    if all(r.id in told_of for r in unapproved_rows) and \
            all(f"unit:{ref}" in told_of for ref in unit_refs):
        return False
    new_rows = [r for r in unapproved_rows if r.id not in told_of]
    new_units = [ref for ref in unit_refs if f"unit:{ref}" not in told_of]
    digests = ({r.id: approvals.read_digest(r) for r in new_rows}
               if len(new_rows) == 1 and not new_units else {})
    return store.write(lambda conn: _found_texts(conn, unapproved_rows, unit_refs,
                                                 digests)) is not None


# --- a pass ------------------------------------------------------------------------------

def run_pass(*, comms=told.LOAD, say: Callable[[str], None] = print) -> int:
    """One pass of the watch (the module doc's order). Returns the exit code: 0, or 75
    when the store or the core lock can't be had (the next pass tries again)."""
    from . import acts, verdict

    lines: list[str] = []
    try:
        acts.finish_marks(lines)
        acts.end_run_out(lines)
        told.deliver(comms=comms)
        listed = _rows()
        views = verdict.views(listed)
        acts.settle_seen(views)
        ledger = store.read_ledger()
        for view in views:
            row = view.row
            if approvals.applies(row) and ledger.standing(row.id) is not None:
                with acts.between_acts(acts.LOCK_TIMEOUT):
                    acts._settle(acts.resolve(row.id), by=BY_WATCH, lines=lines)
        daemons.run(lines)
        take_install_yes(lines)
        asking.read_asks(lines)
        asking.let_go(lines)
        armed = units.armed_timers()
        refs = list(getattr(armed, "refs", ()) or ())
        if getattr(armed, "problem", None):
            lines.append(f"the look for timers no row holds stopped: {armed.problem}")
        views = verdict.views(listed)
        tell_found(running_unapproved(listed, views), unregistered(refs, listed))
        acts.finish_marks(lines)
        delivered = told.deliver(comms=comms)
        lines += delivered.said
        store.write(lambda conn: store.set_watch(conn, checked=store.now(),
                                                 seen=store.now()))
    except ServicesError as exc:
        for line in lines:
            say(line)
        say(f"services/approvals: {exc.reason}")
        return 75
    for line in lines:
        say(line)
    return 0


def after_command(*, before: bool, ends_run_out: bool = True) -> list[str]:
    """What a changing `moxi services` command does around its own work: marks finished,
    each pause that ran out told and removed (`acts.end_run_out`), the launcher's
    requests of ended requests let go (`asking.let_go`) and what is owed delivered, and
    after it also a yes at `moxi install` recorded and the watch's unit kept. Without
    `ends_run_out` the pauses are left to the command: `resume` reads its own first, to
    say that it ran out. Never raises; the lines say what was left."""
    from . import acts

    lines: list[str] = []
    try:
        if not store.is_told_store_at():
            if before:
                return lines
        acts.finish_marks(lines)
        if ends_run_out:
            acts.end_run_out(lines)
        if not before:
            take_install_yes(lines)
            keep_unit(lines)
            acts.finish_marks(lines)
        asking.let_go(lines)
        told.deliver()
    except Exception as exc:  # noqa: BLE001 - a delivery never fails a command
        lines.append(f"services: what is owed was left for the next run: {exc}")
    return lines


# --- landing ------------------------------------------------------------------------------

def _bounded(fn, seconds: float = LAND_SECONDS):
    from .verdict import within

    try:
        done, value = within(fn, seconds)
    except Exception as exc:  # noqa: BLE001 - a read that fails is reported
        return None, str(exc)
    return (value, None) if done else (None, f"it took longer than {seconds:g} s")


def land(say: Callable[[str], None] = print) -> None:
    """After `SETUP` migrated the store: everything that runs with no approval, and no
    record that the operator was told of it, is told of in one message, each recorded as
    told. Makes the store only for that. Never mails, rings, turns anything off or takes a
    lock the install waits for; every supervisor read is time-limited, and one that fails
    is one line, with the install going on."""
    from . import verdict

    try:
        existing = store.read_rows()
    except ServicesError as exc:
        say(f"services: what runs without approval wasn't looked for: {exc.reason}")
        return
    listed = [r for r in existing if r.name not in rows.own_units()]
    try:
        listed += rows.module_rows()[0]
    except Exception:  # noqa: BLE001 - modules that won't load add no rows
        pass
    armed, why = _bounded(units.armed_timers)
    if armed is not None and getattr(armed, "problem", None):
        why = armed.problem
    refs = list(getattr(armed, "refs", ()) or ()) if armed is not None else []
    views, read_why = _bounded(lambda: verdict.views(listed, status_seconds=LAND_SECONDS))
    if why or read_why:
        say("services: the supervisor couldn't be read, so what runs without approval "
            f"wasn't all looked for ({why or read_why}); the next pass or install looks "
            "again")
    found = [] if views is None else running_unapproved(listed, views)
    try:
        tell_found(found, unregistered(refs, listed))
    except ServicesError as exc:
        say(f"services: what runs without approval wasn't recorded: {exc.reason}")


def main(argv: list[str] | None = None) -> int:
    """`moxi-services-approvals`: one pass of the watch."""
    return run_pass()


if __name__ == "__main__":
    sys.exit(main())


__all__ = [
    # keep-sorted start
    "BY_WATCH",
    "DOC",
    "EVERY",
    "KEEPS",
    "LAND_SECONDS",
    "SCRIPT",
    "after_command",
    "argv",
    "declared",
    "declared_name",
    "entry",
    "first_free",
    "is_watch",
    "keep_unit",
    "land",
    "main",
    "needs",
    "reserved_name",
    "run_pass",
    "running_unapproved",
    "take_install_yes",
    "tell_found",
    "unregistered",
    "watch_row",
    # keep-sorted end
]
