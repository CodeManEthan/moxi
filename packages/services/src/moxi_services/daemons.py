"""A Moxi module's own daemons: what changed in one since the operator approved it.

A module's daemons carry the operator's messages and the page, so a changed one is never
held back. Instead, each pass of the approval watch (`run`) reads every module daemon row
whose approval stands against the core's record of what it wrote (`moxi.units.written`):

- **its program** (`moxi.units.program`, read past Moxi's own gate): when it is no longer
  the recorded one and the operator didn't approve it as it stood, Moxi's is put back
  (`moxi.units.put_back`), the whole of each file it changes copied first into a folder
  of its own in services' state. The process that runs is never stopped; what was put
  back is what starts next. The message says what went by the files put back: from a
  systemd drop-in only its `ExecStart` lines; a unit file, a socket, a plist or a task
  written again whole, with any other edit in it;
- **any other change** (`drift`), read from the core's definition of the unit
  (`moxi.units.definition`): on systemd its environment, wherever it is set
  (`Environment`, `EnvironmentFiles`, `PassEnvironment`, `UnsetEnvironment`), its working
  directory and its other commands; on launchd any other key of the plist. It stays and
  the daemon still starts. The row reads changed since approved, the operator is told
  once of that version, and approving it covers it. A put-back that leaves such a change
  tells of both in its one message. A change the operator approved as it stood that goes
  again is told the same way, unless `moxi install` wrote the unit since;
- **a change `moxi install` wrote**: every unit of the switch is the one its declaration
  asks for, nothing else changed and every unit was among those the approval covered, so
  the approval goes on covering the new version, and the operator is told. A unit an
  upgrade takes away leaves the approval going on;
- **a unit an upgrade adds under the switch** (a renamed one counts as new): an approval
  covers the units its block showed, so it stays as it was given. Every approved row of
  the switch, a timer's included, reads changed since approved; a timer stays on. The
  operator is told once of that version, in one message naming those rows, that
  `moxi install` added it, that they all run, and that approving covers them all; then
  what the same upgrade changed in an approved one, and any change of the operator's own
  in it, which stays. A unit an upgrade takes away loses its own approval in the write
  that moves the others' on, so it can't widen them again when a later upgrade brings it
  back. An approval given before approvals kept their units is never moved on: it is
  told once as a version not approved.

The reads and the acts are done under the core lock, with the unit read again there, so
two passes, or a pass and an install, put back and tell once. A pass cut off between a
put-back and its message tells of it at the next pass, from the folder of its copies. A
read that fails, a unit with no write record and a machine with no supervisor put back
nothing and tell nobody. What a pass tells is one message of each kind, whatever number
of daemons it covers; the delivery joins them with the rest.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shlex
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import units
from moxi.paths import Layout

from . import approvals, rows, store, told
from .errors import ServicesError
from .rows import MODULE, ModuleRow

#: The folder in services' state that holds the copies, one folder for each put-back.
COPIES = "put-back"
#: The heads of the keys of what the operator was told of: a put-back, by its folder; a
#: put-back that didn't finish, by what was found; a changed version, by its digest.
PUT_BACK_HEAD = "put-back:"
LEFT_HEAD = "put-back-left:"
CHANGED_HEAD = "daemon-changed:"
#: Environment names that can change what a daemon runs.
RUNS_NAMES = frozenset({"DYLD_INSERT_LIBRARIES", "DYLD_LIBRARY_PATH", "LD_LIBRARY_PATH",
                        "LD_PRELOAD", "NODE_OPTIONS", "PATH", "PERL5LIB", "PYTHONHOME",
                        "PYTHONPATH", "PYTHONSTARTUP", "RUBYLIB"})
#: The settings of a unit, beside its environment, that can change what it runs.
RUNS_SETTINGS = frozenset({
    # keep-sorted start
    "EnvironmentFiles",
    "ExecCondition",
    "ExecStartPost",
    "ExecStartPre",
    "ExecStop",
    "ExecStopPost",
    "Program",
    "WorkingDirectory",
    # keep-sorted end
})
#: The settings that name environment variables: one of `RUNS_NAMES` among them can
#: change what runs.
_NAMING = ("PassEnvironment", "UnsetEnvironment")
_LAUNCHD_SKIP = ("ProgramArguments", "EnvironmentVariables")
#: What the systemd definition holds that isn't compared as another change: the program,
#: which `program` reads, and whether the manager is behind its files.
_SYSTEMD_SKIP = ("ExecStart", "NeedDaemonReload")


# --- what changed -------------------------------------------------------------------------

@dataclass(frozen=True)
class Drift:
    """How module daemon `ident`'s unit differs from what Moxi last wrote of it. `program`
    is what it starts now, when that isn't `recorded`; `env` each environment name set
    otherwise, with its value now (None: unset); `settings` each other setting or plist
    key that changed, with its value now (None: no longer set)."""

    ident: str
    ref: str
    backend: str | None
    recorded: tuple[str, ...]
    program: tuple[str, ...] | None = None
    env: tuple[tuple[str, str | None], ...] = ()
    settings: tuple[tuple[str, str | None], ...] = ()

    @property
    def other(self) -> bool:
        """Whether it changed in another way than its program."""
        return bool(self.env or self.settings)

    def body(self) -> dict:
        """What the row's digest holds of it."""
        return {"program": None if self.program is None else list(self.program),
                "env": [list(pair) for pair in self.env],
                "settings": [list(pair) for pair in self.settings]}

    def lines(self) -> list[str]:
        """The block's lines of it."""
        out = []
        if self.program is not None:
            out.append(f"  starts now: {approvals.escape(shlex.join(self.program))} (not "
                       "the module's own program)")
        for name, value in self.env:
            shown = (f"{approvals.escape(name)} unset" if value is None
                     else approvals.escape(f"{name}={value}"))
            out.append(f"  its environment now: {shown}")
        what = "plist" if self.backend == "launchd" else "unit"
        for name, value in self.settings:
            shown = (f"no longer sets {approvals.escape(name)}" if value is None
                     else f"now sets {approvals.escape(f'{name}={value}')}")
            out.append(f"  its {what} {shown}")
        return out

    def runs_names(self) -> list[str]:
        """The changed names that can change what the daemon runs."""
        out = [name for name, _value in self.env if name in RUNS_NAMES]
        for name, value in self.settings:
            if name in RUNS_SETTINGS:
                out.append(name)
            elif name in _NAMING and value is not None:
                out += [word for word in value.split() if word in RUNS_NAMES]
        return list(dict.fromkeys(out))


def _ref(module: str, name: str) -> str | None:
    refs = units.ids(module, name, "daemon")
    return refs[-1] if refs else None


def _assignments(values: Sequence[str], *, specifiers: bool = False) -> dict[str, str]:
    """The `NAME=value` words of systemd environment values, unquoted as a shell would.
    With `specifiers`, from a unit file's own lines: there `%%` is one `%`, which is how
    the core writes every `%` and how `systemctl show` prints it."""
    out: dict[str, str] = {}
    for value in values:
        try:
            words = shlex.split(value)
        except ValueError:
            words = value.split()
        for word in words:
            if specifiers:
                word = word.replace("%%", "%")
            key, eq, rest = word.partition("=")
            if eq and key:
                out[key] = rest
    return out


def _env_changes(now: dict[str, str], then: dict[str, str]) -> tuple:
    return tuple((name, now.get(name)) for name in sorted(set(now) | set(then))
                 if now.get(name) != then.get(name))


def _manager_home() -> str:
    """The home folder of this account as the user's service manager has it: the
    working directory of a unit that sets none."""
    try:
        import pwd

        return pwd.getpwuid(os.getuid()).pw_dir
    except (ImportError, KeyError, AttributeError):
        return str(Path.home())


def _systemd_other(found, record) -> tuple[tuple, tuple]:
    """The environment and the other settings of the loaded service `found` (the core's
    definition) that differ from the service file Moxi wrote (`record`). Moxi writes no
    environment file, passed or unset name, and no command but `ExecStart`, so any of those
    loaded is a change; a working directory is the recorded one, or with none recorded
    the manager's own default, the account's home (`!` before it: it may be missing)."""
    shown: dict[str, list[str]] = {}
    for _source, name, value in found.fields:
        if name not in _SYSTEMD_SKIP and value.strip():
            shown.setdefault(name, []).append(value)
    text = next((t for p, t in record.files if p.suffix == ".service"), record.text)

    def written(name: str) -> list[str]:
        return re.findall(rf"(?m)^{name}=(.*)$", text)

    env = _env_changes(_assignments(shown.pop("Environment", [])),
                       _assignments(written("Environment"), specifiers=True))
    settings = []
    for name in sorted(shown):
        then: list[str] = []
        if name == "WorkingDirectory":
            then = ([v.replace("%%", "%") for v in written(name)]
                    or [f"!{_manager_home()}"])
        if shown[name] != then:
            settings.append((name, " ".join(shown[name])))
    return env, tuple(settings)


def _plain(value) -> str:
    """A plist value JSON has no form for, as the core's definition gives it: data as hex,
    a date or a UID as its text."""
    return value.hex() if isinstance(value, bytes) else str(value)


def _launchd_other(found, record) -> tuple[tuple, tuple] | None:
    import plistlib

    text = next((t for p, t in record.files if p.suffix == ".plist"), None)
    if text is None:
        return None
    try:
        then = plistlib.loads(text.encode("utf-8"))
    except (ValueError, TypeError):
        return None
    if not isinstance(then, dict):
        return None
    now = {name: value for _source, name, value in found.fields}
    shown = {key: json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":"), default=_plain)
             for key, value in then.items()}
    settings = tuple((key, now.get(key)) for key in sorted(set(now) | set(shown))
                     if key not in _LAUNCHD_SKIP and now.get(key) != shown.get(key))
    try:
        env_now = json.loads(now.get("EnvironmentVariables", "{}"))
    except ValueError:
        env_now = {}
    env_then = then.get("EnvironmentVariables") or {}
    if not isinstance(env_now, dict) or not isinstance(env_then, dict):
        return (), settings
    return _env_changes({k: str(v) for k, v in env_now.items()},
                        {k: str(v) for k, v in env_then.items()}), settings


def drift(module: str, name: str) -> Drift | None:
    """How module daemon `module/name` differs now from what Moxi last wrote of it, or
    None when nothing does. A unit with no write record, no supervisor and a program read
    that fails are None too: nothing is known to differ. On Task Scheduler only the
    program is read: the task Windows gives back holds more than Moxi wrote, so its other
    settings can't be told from Moxi's own."""
    try:
        if units.backend() is None:
            return None
        record = units.written(module, name)
        if record is None or record.kind != "daemon":
            return None
        ref = _ref(module, name)
        if ref is None:
            return None
        found = units.program(ref)
        if not getattr(found, "ok", False):
            return None
        program = tuple(found.argv)
        env: tuple = ()
        settings: tuple = ()
        backend = units.backend()
        if backend in ("systemd", "launchd"):
            # A definition that can't be read shows no other change; the program read
            # stands on its own.
            defined = units.definition(ref)
            if getattr(defined, "ok", False):
                other = (_systemd_other(defined, record) if backend == "systemd"
                         else _launchd_other(defined, record))
                env, settings = other if other is not None else ((), ())
    except Exception:  # noqa: BLE001 - a read that fails is no change
        return None
    changed = None if program == tuple(record.program) else program
    if changed is None and not env and not settings:
        return None
    return Drift(rows.row_id(module, name), ref, backend, tuple(record.program), changed,
                 env, settings)


def drifts(row: ModuleRow) -> list[Drift]:
    """The drift of each daemon row `row`'s switch turns on here, by id."""
    out = []
    for ident, kind, _entry in approvals._module_units(row):
        if kind != "daemon":
            continue
        found = drift(*rows.parse_id(ident))
        if found is not None:
            out.append(found)
    return out


# --- the copies ---------------------------------------------------------------------------

def copies_dir() -> Path:
    """Where the copies of put-backs are kept: a folder for each, under the daemon's
    module and name."""
    return Layout(MODULE).state_dir() / COPIES


def _new_keep(module: str, name: str) -> Path:
    base = copies_dir() / module / name
    while True:
        keep = base / f"{int(time.time())}-{secrets.token_hex(4)}"
        if not keep.exists():
            return keep


def _key(keep: Path) -> str:
    return PUT_BACK_HEAD + keep.relative_to(copies_dir()).as_posix()


def _left_key(ident: str, record, program: Sequence[str]) -> str:
    body = json.dumps([record.digest, record.at, list(program)])
    return f"{LEFT_HEAD}{ident}:{hashlib.sha256(body.encode()).hexdigest()[:24]}"


# --- the texts ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Put:
    """One put-back as a message tells it."""

    ident: str
    given: str | None
    found: tuple[str, ...]
    recorded: tuple[str, ...]
    backend: str | None
    copies: tuple[Path, ...] = ()
    restored: tuple[Path, ...] = ()
    left: tuple[Path, ...] = ()
    problem: str | None = None
    cut_off: bool = False

    @property
    def done(self) -> bool:
        return self.problem is None and not self.left


def _how(put: Put) -> list[str]:
    """What went by what was put back: on systemd a unit file or a socket is written again
    whole and a drop-in loses its program lines alone; a plist or a task is whole."""
    if not put.restored:
        return []
    if put.backend != "systemd":
        what = "plist" if put.backend == "launchd" else "task"
        return [f"The whole {what} was written again as Moxi recorded it, so any other "
                f"edit you made in it went too; the copy is the whole old {what}."]
    whole = [p for p in put.restored if p.suffix in (".service", ".socket")]
    dropins = [p for p in put.restored if p not in whole]
    out = []
    if whole:
        out += ["These were written again whole as Moxi recorded them, so any other edit "
                "you made in them went too; the copy of each is the whole old file:",
                told._indented([str(p) for p in whole])]
    if dropins:
        out += ["From these drop-ins only the lines that set the program went; every "
                "other line in them stays, and one with no setting left was removed:",
                told._indented([str(p) for p in dropins])]
    return out


def put_text(puts: Sequence[Put], also: dict[str, list[str]] | None = None
             ) -> tuple[str, str]:
    """One message for every put-back of a pass; `also`, by id, the lines of another
    change a put-back left."""
    parts = []
    for put in puts:
        head = (f"{put.ident}, a daemon you approved on {told._moment(put.given)}, started "
                "a program that isn't the one Moxi wrote:")
        part = [head, told._indented([approvals.escape(shlex.join(put.found))])]
        if put.cut_off:
            part.append("Moxi began to put its own back, and the message about it was cut "
                        "off. As it reads now:")
        if put.done:
            part.append("Moxi put its own program back:")
        else:
            part.append("Moxi tried to put its own program back, and it is not all back:")
        part.append(told._indented([approvals.escape(shlex.join(put.recorded))]))
        if put.copies:
            part.append("The whole of each file it changed is kept first, at:")
            part.append(told._indented([str(p) for p in put.copies]))
        part += _how(put)
        if put.left:
            part.append("These files still set another program and were left as they "
                        "are, so the other program still starts:")
            part.append(told._indented([str(p) for p in put.left]))
        if put.problem:
            part.append(f"What went wrong: {approvals.escape(put.problem)}")
        part.append("The process that runs now was not stopped. What was put back is what "
                    "starts next.")
        if not put.done:
            part.append(f"`{told.SHOW_WITH} {put.ident}` shows it. Moxi "
                        "doesn't try again until it changes.")
        part += (also or {}).get(put.ident, [])
        parts.append("\n".join(part))
    subject = (f"Moxi put back the program of {puts[0].ident}" if len(puts) == 1
               else f"Moxi put back the programs of {len(puts)} daemons")
    if any(not p.done for p in puts):
        subject = (f"{puts[0].ident}'s program is not all back" if len(puts) == 1
                   else f"the programs of {len(puts)} daemons are not all back")
    return subject, told._finish("\n\n".join(parts))


def kept_text(items: Sequence[tuple[str, str | None, Sequence[str], Sequence[str]]]
              ) -> tuple[str, str]:
    """One message for every daemon an install changed whose approval goes on: `(id,
    given, before, after)`."""
    parts = []
    for ident, given, before, after in items:
        parts.append("\n".join([
            f"moxi install changed {ident}, a daemon you approved on {told._moment(given)}. "
            "It starts its module's own declared program, so your approval goes on.",
            "Before:", told._indented(before) if before else "  (not on record)",
            "Now:", told._indented(after)]))
    subject = (f"moxi install changed {items[0][0]}" if len(items) == 1
               else f"moxi install changed {len(items)} daemons")
    return subject, told._finish("\n\n".join(parts))


def _other_lines(found: Drift) -> list[str]:
    """A change other than the program, by its lines, with any name that can change what
    runs."""
    lines = [told._indented([line.strip() for line in found.lines()
                             if not line.lstrip().startswith("starts now:")])]
    names = found.runs_names()
    if names:
        lines.append(f"{', '.join(names)} can change what the daemon runs.")
    return lines


def _approve_lines(ident: str, block: Sequence[str], code: str | None, *,
                   undo: str = "undo the change by hand") -> list[str]:
    return ["It runs now:", told._indented(block),
            f"You can approve it as it is {told.approve_way(ident)}, or {undo}.",
            told.code_line(code, ident)]


def _also_lines(found: Drift, block: Sequence[str], code: str | None) -> list[str]:
    """The part of a put-back's message for another change it left."""
    return ["It changed in another way too, which stays; the daemon still starts with it, "
            "but it is not approved:", *_other_lines(found),
            *_approve_lines(found.ident, block, code)]


def changed_text(ident: str, *, given: str | None, found: Drift | None,
                 block: Sequence[str], code: str | None,
                 unknown: bool = False) -> tuple[str, str]:
    """A daemon the operator approved changed in some other way than its program; with
    no `found`, the change the operator approved in it as it stood went again, or, with
    `unknown`, its approval names no units, so what changed can't be told."""
    moment = told._moment(given)
    if unknown:
        lines = [f"{ident}, a daemon you approved on {moment}, changed. That approval was "
                 "given before Moxi kept what each approval covers, so Moxi can't tell "
                 "what changed and doesn't carry it on. The daemon still starts, but this "
                 "version is not approved.",
                 "It runs now:", told._indented(block),
                 f"You can approve it as it is {told.approve_way(ident)}.",
                 told.code_line(code, ident)]
    elif found is None:
        lines = [f"{ident}, a daemon you approved on {moment} with a change of its own, "
                 "changed: that change is gone, and it reads as Moxi wrote it. The daemon "
                 "still starts, but this version is not approved.",
                 *_approve_lines(ident, block, code, undo="make the change again by hand")]
    else:
        lines = [f"{ident}, a daemon you approved on {moment}, changed. The change stays "
                 "and the daemon still starts, but it is not approved:",
                 *_other_lines(found), *_approve_lines(ident, block, code)]
    return f"{ident} changed and is not approved", told._finish(*lines)


def _all_of(idents: Sequence[str]) -> str:
    return (idents[0] if len(idents) == 1 else
            f"{', '.join(idents[:-1])} and {idents[-1]}")


def added_text(ident: str, *, given: str | None, switch: str | None,
               added: Sequence[str], held: Sequence[str], timers: Sequence[str] = (),
               changed: Sequence[str] = (), before: Sequence[str] = (),
               own: Sequence[Drift] = (), block: Sequence[str],
               code: str | None) -> tuple[str, str]:
    """`moxi install` added the units `added` under switch `switch`, whose approved rows
    are `held` (`timers` among them): the approval covered what the switch turned on then,
    so this version is not approved. After that, `changed`, approved units the same
    upgrade changed (with the block approved, `before`), and `own`, the operator's own
    changes in them, which stay."""
    names = _all_of(added)
    lines = [f"moxi install added {names} under the switch {switch}, which you approved "
             f"on {told._moment(given)} for {_all_of(held)}. {_all_of([*held, *added])} "
             "run now. Your approval covered only what that switch turned on then, so it "
             f"does not go on to this version, and {_all_of(held)} "
             f"{'reads' if len(held) == 1 else 'read'} changed since approved."]
    if timers:
        lines.append(f"{_all_of(timers)} {'stays' if len(timers) == 1 else 'stay'} on, "
                     "on its own schedule.")
    if changed:
        lines += [f"The same upgrade changed {_all_of(changed)} too. Before:",
                  told._indented(before) if before else "  (not on record)"]
    for found in own:
        lines += [f"{found.ident} carries a change of your own, which stays:",
                  *_other_lines(found)]
    lines += ["It runs now:", told._indented(block),
              f"You can approve it as it is {told.approve_way(ident)}; that approval covers "
              f"{_all_of([*held, *added])}.",
              told.code_line(code, ident)]
    return f"moxi install added {names} under {ident}'s switch", told._finish(*lines)


# --- a pass -------------------------------------------------------------------------------

def _watched_rows() -> list[ModuleRow]:
    """Every module row but services' own that applies here: a daemon, or a timer behind
    a switch a daemon may be added under."""
    return [r for r in rows.module_rows()[0]
            if r.module != MODULE and approvals.applies(r)]


def _recover(lines: list[str]) -> list[tuple[Put, str]]:
    """The put-backs whose message a cut-off pass didn't record. The caller holds the
    core lock."""
    base = copies_dir()
    if not base.is_dir():
        return []
    told_of = store.read_told()
    out = []
    for keep in sorted(p for p in base.glob("*/*/*") if p.is_dir()):
        if _key(keep) in told_of:
            continue
        module, name = keep.parent.parent.name, keep.parent.name
        ident = rows.row_id(module, name)
        record = approvals._written(module, name)
        ref = _ref(module, name) if units.backend() else None
        found = units.program(ref) if ref else None
        now = tuple(found.argv) if getattr(found, "ok", False) else ()
        recorded = tuple(record.program) if record is not None else ()
        standing = store.read_ledger().standing(ident)
        out.append((Put(ident, standing.given if standing else None, now, recorded,
                        units.backend(), tuple(sorted(keep.iterdir())), (),
                        problem=None if now == recorded else
                        "it starts another program than Moxi's still", cut_off=True),
                    _key(keep)))
        lines.append(f"{ident}: told of a put-back a cut-off pass left untold")
    return out


def _record_puts(puts: Sequence[Put], keys: Sequence[str], left: Sequence[str],
                 other: tuple | None = None) -> None:
    """One message owed for `puts`, with each key recorded as told by it, in one
    transaction; `other`, `(row, drift, digest)`, another change a put-back left, told in
    the same message and asked for as a changed version is."""
    if not puts:
        return

    def change(conn):
        also: dict[str, list[str]] = {}
        told_keys = [*keys, *left]
        if other is not None:
            row, again, digest = other
            key = f"{CHANGED_HEAD}{row.id}:{digest.value}"
            if key not in store.told_of(conn):
                request = approvals._ask(conn, row, digest, asked_by=approvals.BY_CHANGE,
                                         asker=store.ASKER_SERVICES)
                also[row.id] = _also_lines(again, list(digest.block), request.code)
                told_keys.append(key)
        subject, text = put_text(puts, also)
        ident = told.owe(conn, subject, text, sorted({p.ident for p in puts}))
        for key in told_keys:
            store.set_told(conn, key, ident)
    store.write(change)


def _put_back(row: ModuleRow, standing, found: Drift, lines: list[str]) -> None:
    """Put back row `row`'s program and record the message, unless this very change was
    tried before and didn't finish. The caller holds the core lock."""
    module, name = row.module, row.name
    record = approvals._written(module, name)
    if record is None:
        return
    left_key = _left_key(row.id, record, found.program or ())
    if left_key in store.read_told():
        return
    keep = _new_keep(module, name)
    result = units.put_back(module, name, keep=keep)
    again = drift(module, name)
    back = again is None or again.program is None
    put = Put(row.id, standing.given, tuple(found.program or ()), tuple(record.program),
              getattr(result, "backend", None) or found.backend, tuple(result.copies),
              tuple(result.restored), tuple(result.left),
              result.problem or (None if back or result.left
                                 else "it starts another program than Moxi's still"))
    # The folder is the record that a put-back began, for a pass cut off before its
    # message: it is made even when no copy was.
    keep.mkdir(parents=True, exist_ok=True)
    other = None
    if again is not None and again.program is None and again.other:
        digest = approvals.read_digest(row)
        if digest.value is not None and digest.value != standing.digest:
            other = (row, again, digest)
    _record_puts([put], [_key(keep)], [] if put.done else [left_key], other)
    lines.append(f"{row.id}: its program was put back" if put.done
                 else f"{row.id}: its program is not all back")


def run(lines: list[str]) -> None:
    """The module daemons' part of a pass (the module doc). Never raises for a read that
    fails; a store or a core lock that can't be had leaves it to the next pass."""
    from . import acts

    if units.backend() is None:
        return
    try:
        found_rows = _watched_rows()
    except Exception:  # noqa: BLE001 - modules that won't load add no rows
        return
    try:
        ledger = store.read_ledger()
        with acts.between_acts(acts.LOCK_TIMEOUT):
            for put, key in _recover(lines):
                _record_puts([put], [key], [])
        for row in found_rows:
            standing = ledger.standing(row.id)
            if standing is None or approvals.read_digest(row).value == standing.digest:
                continue
            with acts.between_acts(acts.LOCK_TIMEOUT):
                _one(row, lines)
    except ServicesError as exc:
        lines.append(f"module daemons were left for the next pass: {exc.reason}")


def _one(row: ModuleRow, lines: list[str]) -> None:
    """Row `row` read again and acted on, under the core lock: its program put back, an
    install's change kept, a unit added under its switch told, or another change told. A
    timer row is acted on only for a unit added under its switch."""
    ledger = store.read_ledger()
    standing = ledger.standing(row.id)
    if standing is None:
        return
    digest = approvals.read_digest(row)
    if digest.value is None or digest.value == standing.digest:
        return
    if row.kind != "daemon":
        if not drifts(row) and _how_changed(row, standing) == ADDED:
            _tell_added(row, ledger, standing, digest)
        return
    found = drift(row.module, row.name)
    if found is not None and found.program is not None:
        _put_back(row, standing, found, lines)
        return
    if found is None:
        store.write(lambda conn: store.forget_told(conn, f"{LEFT_HEAD}{row.id}:"))
        if drifts(row):
            # Another daemon of the switch differs: its own row tells of it.
            return
    if standing.unit_digests() is None:
        # Given before each approval kept its units: what it covered can't be told, so
        # it is never moved on.
        _tell_changed(row, digest, lambda code: changed_text(
            row.id, given=standing.given, found=found, block=list(digest.block),
            code=code, unknown=found is None))
        return
    how = _how_changed(row, standing)
    if how == ADDED:
        _tell_added(row, ledger, standing, digest)
        return
    if found is None and how is None:
        return
    if found is None and how == INSTALL:
        _keep(row, ledger, standing, digest)
        lines.append(f"{row.id}: an install's change keeps its approval")
        return
    _tell_changed(row, digest, lambda code: changed_text(
        row.id, given=standing.given, found=found, block=list(digest.block), code=code))


def _keep(row: ModuleRow, ledger, standing, digest) -> None:
    """Move the approval of every row behind row `row`'s switch on to `digest`, in one
    write with its message; a unit the switch no longer turns on loses its own approval
    there, so it can't carry the others' approval to a later version that brings it
    back."""
    before = approvals.approved_lines(ledger, standing)
    subject, text = kept_text([(row.id, standing.given, before, list(digest.block))])
    now = approvals.unit_digests(row)
    gone = sorted(set(standing.unit_digests() or {}) - set(now or {}))

    def keep(conn):
        for ident in approvals.covered(row):
            store.keep_approval(conn, ident, digest=digest.value,
                                block="\n".join(digest.block), units=now)
        for ident in gone:
            store.end_approval(conn, ident, approvals.ENDED_REMOVED)
        told.owe(conn, subject, text, [row.id])
    store.write(keep)


#: How a daemon that no longer differs from what Moxi wrote came to differ from its
#: approval: `moxi install` added a unit to its switch, `moxi install` wrote it, or a
#: change approved as it stood went again.
ADDED = "added"
INSTALL = "install"
WENT = "went"


def _added(row: ModuleRow, standing) -> list[str]:
    """The ids of the units row `row`'s switch turns on now that `standing` didn't
    cover, sorted; none when `standing` names no units."""
    recorded = standing.unit_digests()
    if recorded is None:
        return []
    return sorted(set(approvals.unit_digests(row) or {}) - set(recorded))


def _how_changed(row: ModuleRow, standing) -> str | None:
    """With every unit of row `row`'s switch the one its declaration asks for, as the core
    last wrote it: `ADDED` when one of them is a unit `standing` didn't cover; `INSTALL`
    when a declaration differs from what `standing` covered or a unit was written after
    it was given, which is `moxi install`'s change; else `WENT`, since then only a change
    `standing` covered as it stood can differ. None when a unit isn't so written (an
    install that held it back: nothing that runs changed) or when `standing` names no
    units."""
    recorded = standing.unit_digests()
    if recorded is None:
        return None
    now: dict[str, str] = {}
    latest = ""
    for ident, _kind, entry in approvals._module_units(row):
        record = approvals._written(*rows.parse_id(ident))
        digest = units.digest(entry)
        if record is None or record.digest != digest:
            return None
        now[ident] = digest
        latest = max(latest, record.at or "")
    if not now or row.id not in now:
        return None
    if set(now) - set(recorded):
        return ADDED
    if now != recorded or (standing.given is not None and latest > standing.given):
        return INSTALL
    return WENT


def _tell_added(row: ModuleRow, ledger, standing, digest) -> None:
    """Tell once, in one message, of the units `moxi install` added under row `row`'s
    switch, naming every approved row of the switch, each of which reads changed: the
    approval stays as it was given."""
    added = _added(row, standing)
    same = [r for r in rows.module_rows([row.module])[0] if r.switch == row.switch]
    held = [r for r in same if r.id not in added and ledger.standing(r.id) is not None]
    recorded = standing.unit_digests() or {}
    now = approvals.unit_digests(row) or {}
    changed = [r.id for r in held if r.id in recorded and recorded[r.id] != now.get(r.id)]
    held_ids = {r.id for r in held}
    own = [d for d in drifts(row) if d.ident in held_ids]
    before = approvals.approved_lines(ledger, standing) if changed else []
    _tell_changed(row, digest, lambda code: added_text(
        row.id, given=standing.given, switch=row.switch, added=added,
        held=[r.id for r in held], timers=[r.id for r in held if r.kind == "timer"],
        changed=changed, before=before, own=own, block=list(digest.block), code=code),
        also=[r.id for r in held])


def _tell_changed(row: ModuleRow, digest, text, *, also: Sequence[str] = ()) -> None:
    """Tell once of row `row`'s changed version `digest`, with a request for it whose
    code `text(code)` puts in the message it makes, `(subject, text)`; the rows `also`
    are recorded as told of their version by it too."""
    key = f"{CHANGED_HEAD}{row.id}:{digest.value}"
    if key in store.read_told():
        return

    def change(conn):
        if key in store.told_of(conn):
            return
        request = approvals._ask(conn, row, digest, asked_by=approvals.BY_CHANGE,
                                 asker=store.ASKER_SERVICES)
        subject, body = text(request.code)
        ident = told.owe(conn, subject, body, sorted({row.id, *also}))
        for other in sorted({row.id, *also}):
            store.set_told(conn, f"{CHANGED_HEAD}{other}:{digest.value}", ident)
    store.write(change)


__all__ = [
    # keep-sorted start
    "ADDED",
    "CHANGED_HEAD",
    "COPIES",
    "Drift",
    "INSTALL",
    "LEFT_HEAD",
    "PUT_BACK_HEAD",
    "Put",
    "RUNS_NAMES",
    "RUNS_SETTINGS",
    "WENT",
    "added_text",
    "changed_text",
    "copies_dir",
    "drift",
    "drifts",
    "kept_text",
    "put_text",
    "run",
    # keep-sorted end
]
