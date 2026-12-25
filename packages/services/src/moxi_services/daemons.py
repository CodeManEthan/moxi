"""A Moxi module's own daemons: what changed in one since the operator approved it.

A module's daemons carry the operator's messages and the page, so a changed one is never
held back. Instead, each pass of the approval watch (`run`) reads every module daemon row
whose approval stands against the core's record of what it wrote (`moxi.units.written`):

- **its program** (`moxi.units.program`, read past Moxi's own gate): when it is no longer
  the recorded one and the operator didn't approve it as it stood, Moxi's is put back
  (`moxi.units.put_back`), the whole of each file it changes copied first into a folder
  of its own in services' state. The process that runs is never stopped; what was put
  back is what starts next. On systemd only a drop-in's `ExecStart` lines go; on launchd
  and Task Scheduler the whole plist or task is written again as recorded, and the
  message says that any other edit in it went too;
- **any other change** (`drift`): an environment line, or on launchd another key of the
  plist. It stays and the daemon still starts. The row reads changed since approved, the
  operator is told once of that version, and approving it covers it;
- **a change `moxi install` wrote**: every unit of the switch is the one its declaration
  asks for and nothing else changed, so the approval goes on covering the new version,
  and the operator is told.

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
_LAUNCHD_SKIP = ("ProgramArguments", "EnvironmentVariables")


# --- what changed -------------------------------------------------------------------------

@dataclass(frozen=True)
class Drift:
    """How module daemon `ident`'s unit differs from what Moxi last wrote of it. `program`
    is what it starts now, when that isn't `recorded`; `env` each environment name set
    otherwise, with its value now (None: unset); `keys` the other plist keys changed."""

    ident: str
    ref: str
    backend: str | None
    recorded: tuple[str, ...]
    program: tuple[str, ...] | None = None
    env: tuple[tuple[str, str | None], ...] = ()
    keys: tuple[str, ...] = ()

    def body(self) -> dict:
        """What the row's digest holds of it."""
        return {"program": None if self.program is None else list(self.program),
                "env": [list(pair) for pair in self.env], "keys": list(self.keys)}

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
        if self.keys:
            out.append(f"  its plist now also changes: {', '.join(self.keys)}")
        return out

    def env_names(self) -> list[str]:
        """The changed names that can change what the daemon runs."""
        return [name for name, _value in self.env if name in RUNS_NAMES]


def _ref(module: str, name: str) -> str | None:
    refs = units.ids(module, name, "daemon")
    return refs[-1] if refs else None


def _assignments(values: Sequence[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for value in values:
        try:
            words = shlex.split(value)
        except ValueError:
            words = value.split()
        for word in words:
            key, eq, rest = word.partition("=")
            if eq and key:
                out[key] = rest
    return out


def _env_changes(now: dict[str, str], then: dict[str, str]) -> tuple:
    return tuple((name, now.get(name)) for name in sorted(set(now) | set(then))
                 if now.get(name) != then.get(name))


def _systemd_other(found, record) -> tuple[tuple, tuple]:
    now = _assignments([value for _source, name, value in found.fields
                        if name == "Environment"])
    text = next((t for p, t in record.files if p.suffix == ".service"), record.text)
    then = _assignments(re.findall(r"(?m)^Environment=(.*)$", text))
    return _env_changes(now, then), ()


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
                             separators=(",", ":"), default=str)
             for key, value in then.items()}
    keys = tuple(sorted(key for key in set(now) | set(shown)
                        if key not in _LAUNCHD_SKIP and now.get(key) != shown.get(key)))
    try:
        env_now = json.loads(now.get("EnvironmentVariables", "{}"))
    except ValueError:
        env_now = {}
    env_then = then.get("EnvironmentVariables") or {}
    if not isinstance(env_now, dict) or not isinstance(env_then, dict):
        return (), keys
    return _env_changes({k: str(v) for k, v in env_now.items()},
                        {k: str(v) for k, v in env_then.items()}), keys


def drift(module: str, name: str) -> Drift | None:
    """How module daemon `module/name` differs now from what Moxi last wrote of it, or
    None when nothing does. A unit with no write record, no supervisor and a program read
    that fails are None too: nothing is known to differ."""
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
        keys: tuple = ()
        backend = units.backend()
        if backend in ("systemd", "launchd"):
            # A definition that can't be read shows no other change; the program read
            # stands on its own.
            defined = units.definition(ref)
            if getattr(defined, "ok", False):
                other = (_systemd_other(defined, record) if backend == "systemd"
                         else _launchd_other(defined, record))
                env, keys = other if other is not None else ((), ())
    except Exception:  # noqa: BLE001 - a read that fails is no change
        return None
    changed = None if program == tuple(record.program) else program
    if changed is None and not env and not keys:
        return None
    return Drift(rows.row_id(module, name), ref, backend, tuple(record.program), changed,
                 env, keys)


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

def _how(backend: str | None) -> str:
    if backend == "systemd":
        return ("Only the lines of a drop-in that set the program went; every other line "
                "of it stays.")
    what = "plist" if backend == "launchd" else "task"
    return (f"The whole {what} was written again as Moxi recorded it, so any other edit "
            f"you made in it went too; the copy is the whole old {what}.")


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


def put_text(puts: Sequence[Put]) -> tuple[str, str]:
    """One message for every put-back of a pass."""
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
        if put.restored:
            part.append(_how(put.backend))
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


def changed_text(ident: str, *, given: str | None, found: Drift, block: Sequence[str],
                 code: str | None) -> tuple[str, str]:
    """A daemon the operator approved changed in some other way than its program."""
    arg = ident
    lines = [f"{ident}, a daemon you approved on {told._moment(given)}, changed. The change "
             "stays and the daemon still starts, but it is not approved:",
             told._indented([line.strip() for line in found.lines()])]
    names = found.env_names()
    if names:
        lines.append(f"{', '.join(names)} can change what the daemon runs.")
    lines += ["It runs now:", told._indented(block),
              f"You can approve it as it is {told.approve_way(arg)}, or undo the change "
              "by hand.", told.code_line(code, arg)]
    return f"{ident} changed and is not approved", told._finish(*lines)


# --- a pass -------------------------------------------------------------------------------

def _daemon_rows() -> list[ModuleRow]:
    return [r for r in rows.module_rows()[0]
            if r.kind == "daemon" and r.module != MODULE and approvals.applies(r)]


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


def _record_puts(puts: Sequence[Put], keys: Sequence[str], left: Sequence[str]) -> None:
    """One message owed for `puts`, with each key recorded as told by it, in one
    transaction."""
    if not puts:
        return
    subject, text = put_text(puts)

    def change(conn):
        ident = told.owe(conn, subject, text, sorted({p.ident for p in puts}))
        for key in [*keys, *left]:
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
    _record_puts([put], [_key(keep)], [] if put.done else [left_key])
    lines.append(f"{row.id}: its program was put back" if put.done
                 else f"{row.id}: its program is not all back")


def run(lines: list[str]) -> None:
    """The module daemons' part of a pass (the module doc). Never raises for a read that
    fails; a store or a core lock that can't be had leaves it to the next pass."""
    from . import acts

    if units.backend() is None:
        return
    try:
        found_rows = _daemon_rows()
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
    install's change kept, or another change told."""
    ledger = store.read_ledger()
    standing = ledger.standing(row.id)
    if standing is None:
        return
    digest = approvals.read_digest(row)
    if digest.value is None or digest.value == standing.digest:
        return
    found = drift(row.module, row.name)
    if found is not None and found.program is not None:
        _put_back(row, standing, found, lines)
        return
    if found is None:
        store.write(lambda conn: store.forget_told(conn, f"{LEFT_HEAD}{row.id}:"))
    if found is None and not drifts(row) and _install_wrote(row, standing):
        before = approvals.approved_lines(ledger, standing)
        subject, text = kept_text([(row.id, standing.given, before, list(digest.block))])

        def keep(conn):
            for ident in approvals.covered(row):
                store.keep_approval(conn, ident, digest=digest.value,
                                    block="\n".join(digest.block),
                                    units=approvals.unit_digests(row))
            told.owe(conn, subject, text, [row.id])
        store.write(keep)
        lines.append(f"{row.id}: an install's change keeps its approval")
        return
    if found is not None:
        _tell_changed(row, standing, found, digest)


def _install_wrote(row: ModuleRow, standing) -> bool:
    """Whether every unit of row `row`'s switch is the one its declaration asks for, as
    the core last wrote it, and some unit's declaration differs from what `standing`
    covered: a change `moxi install` wrote."""
    recorded = standing.unit_digests()
    if recorded is None:
        return False
    now: dict[str, str] = {}
    for ident, _kind, entry in approvals._module_units(row):
        record = approvals._written(*rows.parse_id(ident))
        digest = units.digest(entry)
        if record is None or record.digest != digest:
            return False
        now[ident] = digest
    return bool(now) and now != recorded and row.id in now


def _tell_changed(row: ModuleRow, standing, found: Drift, digest) -> None:
    """Tell once of a version of row `row` that changed in another way than its
    program."""
    key = f"{CHANGED_HEAD}{row.id}:{digest.value}"
    if key in store.read_told():
        return

    def change(conn):
        if key in store.told_of(conn):
            return
        request = approvals._ask(conn, row, digest, asked_by=approvals.BY_CHANGE,
                                 asker=store.ASKER_SERVICES)
        subject, text = changed_text(row.id, given=standing.given, found=found,
                                     block=list(digest.block), code=request.code)
        ident = told.owe(conn, subject, text, [row.id])
        store.set_told(conn, key, ident)
    store.write(change)


__all__ = [
    # keep-sorted start
    "CHANGED_HEAD",
    "COPIES",
    "Drift",
    "LEFT_HEAD",
    "PUT_BACK_HEAD",
    "Put",
    "RUNS_NAMES",
    "changed_text",
    "copies_dir",
    "drift",
    "drifts",
    "kept_text",
    "put_text",
    "run",
    # keep-sorted end
]
