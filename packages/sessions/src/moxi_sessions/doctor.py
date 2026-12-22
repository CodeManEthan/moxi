"""sessions' doctor checks, `rows()`, which the announcement's `DOCTOR` names: one row per
harness root, then `cowork`, Claude Desktop's local Cowork roots, then `archives`,
whether each archive folder answers, then `retention`, each harness's transcript
retention as set, `shell tails`, the bounded kept output, `uploads`, the upload store,
then `guard`, then `cut list`.

* `ok`: the root is readable. For Codex the imports file beside the sessions root is
  readable too, or absent (an absent one means the user never imported). For OpenCode the
  database opens read only and holds every column sessions reads.
* `warn`, with the reason: the root, or the Codex imports file, exists but cannot be read
  or parsed; a root a config key names is missing; the config file cannot be read.
  For Codex also, after any of those: the newest rollout was written by a Codex version
  later than those sessions' mapping was checked against (`codex.CHECKED_VERSIONS`) and
  holds line kinds or line-1 keys the mapping doesn't know. The detail names the version
  and those names (at most five of each, never a line's content), and that cache reads
  such sessions as unknown; the fix is to update Moxi. A version on the list, an older
  one, or a later one whose lines are all known gives no such warning. The look is
  bounded: the five newest rollouts by name, those of the newest one's version among them,
  the first 256 KiB of each, so a kind that first turns up late in a long rollout is not
  seen.
* `off`: the harness's root is absent and no config key names it, so the harness is not
  used here.

The `cowork` row names each Claude Desktop Cowork root when `cowork.enabled` is true:

* `off`: `cowork.enabled` is false.
* `ok`: each existing Cowork root is readable and its sessions (from transcripts and from
  audit logs) were counted with no unreadable parts.
* `warn`: `cowork.enabled` is on and no Desktop folder is found (naming the folders looked
  in and `cowork.desktop_dirs`), a Cowork root cannot be listed, an audit log names no
  session in its head (or another part is unreadable), or the config file cannot be read.

The `archives` row names each archive folder sessions' config gives (`claude.archives`,
`codex.archives`), tested together within one `archives.answer_wait_s`:

* `off`: none is configured.
* `ok`: each answers.
* `warn`: one or more doesn't, each named with why; or the config file cannot be read.

The `retention` row (`retention.retention()`) is `ok` with each harness's setting in its
detail, and `warn` when a harness's settings file can't be read, Codex's compression
switch is on, or a setting holds a value that isn't one. It never changes a setting.

The `shell tails` row is `off` before an ended Claude Code shell tail has been kept, and
otherwise reports the bytes in the current and older generations of `shell-tails.jsonl`.

The `uploads` row is the upload store's (`moxi_sessions.uploads`):

* `off`: nothing was ever uploaded and every format loads.
* `ok`: the stored sessions per harness, and the last upload's time and counts.
* `warn`: a format's entry point won't load (named), a stored file can't be opened, the
  record disagrees with the store (the next upload writes it again from the store), or a
  page's upload run is stale (`moxi_sessions.uploadruns`: the sessions page's next upload
  removes it).

The `guard` row is the transcript-read guard's (`moxi_sessions.readguard`):

* `off`: neither `guard.transcript_read` nor turns' `guards.run` turns it on.
* `ok`: it is on, turns is installed to enforce it and turns offers the shell interface;
  the detail names what turned it on and the roots it keeps agents out of.
* `warn`: it is on and turns is absent, so nothing enforces it; turns is installed but
  offers no shell interface, so shell commands aren't judged until turns is updated; or
  turns' guard loader reports a problem with it; or the switch or the roots can't be read.
  The guard lets every call through on a fault, so a fault shows here, not as a refusal.

The `cut list` row is the cut list sessions' config names (`cut_list`,
`moxi_sessions.cutlist`):

* `off`: `cut_list` names none.
* `ok`: every entry checks out, its file (or its archive copy) still holding the bytes
  it was cut at.
* `warn`: one or more entries no longer check out, counted as changed or gone, or are
  read from an archive folder that doesn't answer; or the file can't be read or isn't a
  cut list; or the config file can't be read.

Entries are checked as reads through the list check them (`source.check_cut`): every
archive folder they need is tested for an answer first, and nothing in one that doesn't
answer is opened.

No check changes anything.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from pathlib import Path

from moxi.config import ConfigError
from moxi.doctor import Row
from moxi.paths import Layout

from .shape import ANTIGRAVITY, CLAUDE, CODEX, GROK, HARNESSES, MUSE, OPENCODE, PI

from .source import ROOT_KEYS, root_origin

MODULE = "sessions"

#: Each row's name and what it calls the root.
NAMES = {CLAUDE: ("claude", "Claude Code projects root"),
         CODEX: ("codex", "Codex sessions root"),
         OPENCODE: ("opencode", "OpenCode database"),
         MUSE: ("muse", "Muse Code sessions root"),
         GROK: ("grok", "Grok Build sessions root"),
         ANTIGRAVITY: ("antigravity", "Antigravity sessions root"),
         PI: ("pi", "Pi sessions root")}


def _why(exc: OSError) -> str:
    return exc.strerror or str(exc)


def _absent(harness: str, path: Path, *, configured: bool) -> Row | None:
    """The row for a root that does not exist, or None when it exists."""
    name, what = NAMES[harness]
    try:
        os.stat(path)
        return None
    except FileNotFoundError:
        pass
    except OSError as exc:
        return Row(MODULE, name, "warn", f"the {what} {path} cannot be read: {_why(exc)}")
    if configured:
        return Row(MODULE, name, "warn",
                   f"{ROOT_KEYS[harness]} names {path}, which does not exist")
    return Row(MODULE, name, "off", f"no {what} at {path}, and no config key names one")


def _dir_row(harness: str, path: Path, detail: str) -> Row:
    name, what = NAMES[harness]
    if not path.is_dir():
        return Row(MODULE, name, "warn", f"the {what} {path} is not a directory")
    try:
        with os.scandir(path):
            pass
    except OSError as exc:
        return Row(MODULE, name, "warn", f"the {what} {path} cannot be listed: {_why(exc)}")
    return Row(MODULE, name, "ok", f"{path} is readable (from {detail})")


def _codex(path: Path, detail: str) -> Row:
    from . import codex

    row = _dir_row(CODEX, path, detail)
    if row.state != "ok":
        return row
    imports = codex.read_imports(codex.imports_path(path))
    newer = codex._newer_unknowns(path)
    if imports.reason is not None and imports.reason != codex.IMPORTS_NOT_FOUND:
        row = Row(MODULE, "codex", "warn", f"{imports.reason} ({imports.path})")
    else:
        said = ("its imports file is absent: nothing was imported" if imports.ids is None
                else f"its imports file lists {len(imports.ids)} threads")
        row = row._replace(detail=f"{row.detail}; {said}")
    if newer is None:
        return row
    return Row(MODULE, "codex", "warn", f"{row.detail}; {_newer_notice(newer)}",
               "update Moxi to its newest release, which may know what this Codex "
               "version writes")


#: A name from a rollout is shown as it is only when it is short plain text.
_PLAIN_NAME = re.compile(r"^[A-Za-z0-9_/.-]{1,64}$")
_UNUSUAL = "one with an unusual name"
_NAMES_SHOWN = 5


def _plain(name: str) -> str:
    return name if _PLAIN_NAME.match(name) else _UNUSUAL


def _listed(names: tuple[str, ...]) -> str:
    shown = [_plain(name) for name in names[:_NAMES_SHOWN]]
    if len(names) > _NAMES_SHOWN:
        shown.append(f"and {len(names) - _NAMES_SHOWN} more")
    return ", ".join(shown)


def _newer_notice(newer) -> str:
    """The words for what a Codex version off the checked list writes that sessions
    doesn't know: names only, never a line's content."""
    version = newer.version
    writer = (f"Codex {version}" if _PLAIN_NAME.match(version)
              else "a Codex version with an unusual name")
    parts = []
    if newer.kinds:
        parts.append(f"line kinds {_listed(newer.kinds)}")
    if newer.keys:
        parts.append(f"line-1 keys {_listed(newer.keys)}")
    return (f"the newest rollout was written by {writer}, which sessions was not checked "
            f"against, and holds what sessions doesn't know ({'; '.join(parts)}): cache "
            "reads such sessions as unknown, so keep-warm and recycle on expiry don't act "
            "on them")


def _opencode(path: Path, detail: str) -> Row:
    from .errors import Unreadable
    from .opencode import TABLES, Snapshot

    try:
        with Snapshot(path) as snap:
            snap.require(*TABLES)
    except Unreadable as exc:
        return Row(MODULE, "opencode", "warn", exc.reason)
    return Row(MODULE, "opencode", "ok",
               f"{path} opens read only and holds every column sessions reads "
               f"(from {detail})")


def check(harness: str) -> Row:
    """The row for one harness's root."""
    try:
        name, what = NAMES[harness]
    except KeyError:
        raise ValueError(f"{harness!r} is not a harness sessions reads") from None
    try:
        origin = root_origin(harness)
    except ConfigError as exc:
        return Row(MODULE, name, "warn",
                   f"the {what} cannot be named: the config file cannot be read ({exc})",
                   "moxi config sessions")
    row = _absent(harness, origin.path, configured=origin.configured)
    if row is not None:
        return row
    if harness == CLAUDE:
        return _dir_row(CLAUDE, origin.path, origin.detail)
    if harness == CODEX:
        return _codex(origin.path, origin.detail)
    if harness == OPENCODE:
        return _opencode(origin.path, origin.detail)
    return _dir_row(harness, origin.path, origin.detail)


def cowork_row(env=None) -> Row:
    """Claude Desktop's Cowork roots: `off` while `cowork.enabled` is false, `ok` with
    each Desktop folder found and its transcript/audit counts, `warn` when none is found,
    a root can't be listed, an audit log names no session, or the config can't be read."""
    from . import cowork
    from .settings import current

    try:
        settings = current()
        enabled = bool(settings["cowork.enabled"])
        if not enabled:
            return Row(MODULE, "cowork", "off",
                       "Claude Desktop Cowork pickup is off; turn it on with: "
                       "moxi config set sessions cowork.enabled true")
        candidates = cowork.cowork_candidate_dirs(env)
        found = cowork.cowork_dirs(env)
    except ConfigError as exc:
        return Row(MODULE, "cowork", "warn",
                   f"the Cowork roots cannot be named: the config file cannot be read ({exc})",
                   "moxi config sessions")
    if not found:
        looked = ", ".join(str(p) for p in candidates) if candidates else "none"
        return Row(MODULE, "cowork", "warn",
                   f"cowork.enabled is on, but no Desktop Cowork folder was found "
                   f"(looked in: {looked}); set cowork.desktop_dirs if Desktop lives elsewhere",
                   "moxi config set sessions cowork.desktop_dirs '[\"/path/to/Claude\"]'")
    summaries = [cowork.summarize_root(root_dir) for root_dir in found]
    detail = "; ".join(summary.describe() for summary in summaries)
    if any(not summary.ok or summary.unreadable > 0 for summary in summaries):
        return Row(MODULE, "cowork", "warn", detail)
    return Row(MODULE, "cowork", "ok", detail)


#: The fix the `archives` row's warning names.
ARCHIVES_FIX = "make it answer, or take it off claude.archives/codex.archives"


def archives_row() -> Row:
    """The archive folders: `off` with none configured, `ok` when each answers, `warn`
    naming each that doesn't."""
    from .archives import ARCHIVE_KEYS, archive_answers, archive_dirs

    try:
        named = [(harness, archive_dir) for harness, key in ARCHIVE_KEYS.items() if key is not None
                 for archive_dir in archive_dirs(harness)]
        said = archive_answers([archive_dir for _, archive_dir in named]) if named else {}
    except ConfigError as exc:
        return Row(MODULE, "archives", "warn",
                   f"the archive folders cannot be named: the config file cannot be read "
                   f"({exc})", "moxi config sessions")
    if not named:
        return Row(MODULE, "archives", "off",
                   "no archive folder is configured (claude.archives, codex.archives)")
    bad = [f"{harness} {archive_dir} doesn't answer: {said[archive_dir].reason}"
           for harness, archive_dir in named if not said[archive_dir].ok]
    if bad:
        return Row(MODULE, "archives", "warn", "; ".join(bad), ARCHIVES_FIX)
    return Row(MODULE, "archives", "ok", "each archive folder answers: " + ", ".join(
        f"{harness} {archive_dir}" for harness, archive_dir in named))


def retention_row() -> Row:
    """Each harness's transcript retention as set, in one row."""
    from .retention import retention

    said = retention()
    detail = "; ".join(item.brief for item in said)
    if any(item.warn for item in said):
        return Row(MODULE, "retention", "warn", detail)
    return Row(MODULE, "retention", "ok", detail)


#: The fix the `guard` row's warning names when turns is absent.
GUARD_FIX = "moxi install sessions --with turns"


def guard_row(env=None) -> Row:
    """The transcript-read guard: `off`, `ok` when on and turns enforces it, `warn` when
    on and nothing does, when turns offers no shell interface, while the configured cut
    list can't be loaded, or on a fault."""
    import moxi.modules

    from .readguard import (GUARD_ID, SHELL_INTERFACE, SWITCH, _cut_fault, archive_roots,
                            guard_cowork_roots, transcript_roots)
    from .settings import current

    try:
        switched = bool(current()[SWITCH])
    except ConfigError as exc:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard's switch {SWITCH} cannot be read: {exc}",
                   "moxi config sessions")
    turns = moxi.modules.available("turns")
    found, problem = _in_turns(GUARD_ID, env) if turns else (None, None)
    by = [f"sessions' {SWITCH}"] if switched else []
    if found is not None and "list" in found.by:
        by.append("turns' guards.run")
    if not by:
        return Row(MODULE, "guard", "off",
                   "the transcript-read guard is off; turn it on with: moxi config set "
                   f"sessions {SWITCH} true")
    on = " and ".join(by)
    if not turns:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard is on ({on}) but turns is not installed, "
                   "so nothing enforces it", GUARD_FIX)
    if problem is not None:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard is on ({on}) but turns' guard loader "
                   f"reports: {problem}")
    if SHELL_INTERFACE not in moxi.modules.load("turns").interfaces:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard is on ({on}) but turns offers no shell "
                   "interface, so shell commands aren't judged until turns is updated",
                   "moxi install turns")
    try:
        roots = sorted({r for _, r in transcript_roots(env)})
        roots += [croot for _, croot in guard_cowork_roots(env) if croot not in roots]
        roots += [archive_dir for _, archive_dir in archive_roots() if archive_dir not in roots]
        fault = _cut_fault()
    except ConfigError as exc:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard is on ({on}) but its roots cannot be named: "
                   f"{exc}; it lets every call through", "moxi config sessions")
    if fault is not None:
        return Row(MODULE, "guard", "warn",
                   f"the transcript-read guard is on ({on}) but sessions' cut list "
                   f"{fault[0]} (cut_list) can't be loaded ({fault[1]}), so it refuses every "
                   "call that names a path until it can", "moxi config sessions")
    return Row(MODULE, "guard", "ok",
               f"the transcript-read guard is on ({on}); turns refuses agents' reads under "
               + ", ".join(roots))


def _in_turns(guard_id: str, env) -> tuple[object | None, str | None]:
    """The guard as turns' guard loader reports it: `(On or None, problem or None)`.

    turns' public names offer no read of which guards are on, so this imports turns' guard
    loader, `moxi_turns.guards`, and reads `load(env=)`. A loader that can't be read is the
    problem."""
    import importlib

    try:
        loaded = importlib.import_module("moxi_turns.guards").load(env=env)
    except Exception as exc:  # noqa: BLE001 - a loader that can't be read is the problem
        return None, f"{type(exc).__name__}: {exc}"
    problems = [p.reason for p in loaded.problems
                if p.id in (guard_id, guard_id.partition(".")[0])]
    return loaded.get(guard_id), ("; ".join(problems) if problems else None)


def rows() -> Iterator[Row]:
    """One row per harness root, in the order Claude Code, Codex, OpenCode, then
    `cowork`, `archives`, `retention`, `shell tails`, `uploads`, `guard` and `cut list`."""
    for harness in HARNESSES:
        yield check(harness)
    yield cowork_row()
    yield archives_row()
    yield retention_row()
    yield shell_tails_row()
    yield uploads_row()
    yield guard_row()
    yield cut_list_row()


def cut_list_row() -> Row:
    """The configured cut list: `off` with none named, `ok` when every entry checks
    out, `warn` counting the entries that don't, or when it can't be read."""
    from .cutlist import CHANGED, GONE, BadCutList, load
    from .settings import cut_list
    from .source import OFFLINE, check_cut

    try:
        path = cut_list()
    except ConfigError as exc:
        return Row(MODULE, "cut list", "warn",
                   f"the cut list cannot be named: the config file cannot be read ({exc})",
                   "moxi config sessions")
    if path is None:
        return Row(MODULE, "cut list", "off", "no cut list is configured (cut_list)")
    try:
        listed = load(path)
    except OSError as exc:
        return Row(MODULE, "cut list", "warn",
                   f"cut_list names {path}, which cannot be read: {_why(exc)}")
    except BadCutList as exc:
        return Row(MODULE, "cut list", "warn",
                   f"cut_list names {path}, which is not a cut list: {exc}")
    try:
        said = list(check_cut(listed.entries).values())
    except ConfigError as exc:
        return Row(MODULE, "cut list", "warn",
                   f"the cut list's entries cannot be checked: the config file cannot be "
                   f"read ({exc})", "moxi config sessions")
    changed = sum(1 for check in said if check.kind == CHANGED)
    gone = sum(1 for check in said if check.kind == GONE)
    offline = [check.reason for check in said if check.kind == OFFLINE]
    total = len(said)
    faults = []
    if changed or gone:
        faults.append(f"{changed + gone:,} of the {total:,} files in {path} no longer check "
                      f"out ({changed:,} changed, {gone:,} gone since the cut)")
    if offline:
        faults.append(f"{len(offline):,} of the {total:,} files in {path} can't be checked "
                      f"or read: {offline[0]}")
    if faults:
        return Row(MODULE, "cut list", "warn", "; ".join(faults))
    return Row(MODULE, "cut list", "ok", f"each of the {total:,} files in {path} checks out")


def shell_tails_row() -> Row:
    """The size of the bounded kept-tail log and its older generation."""
    from .shells import STORE_NAME

    path = Layout(MODULE).state_dir() / STORE_NAME
    sizes = []
    for item in (path, path.with_name(path.name + ".1")):
        try:
            sizes.append(os.stat(item).st_size)
        except FileNotFoundError:
            sizes.append(0)
        except OSError as exc:
            return Row(MODULE, "shell tails", "warn",
                       f"{item} cannot be read: {_why(exc)}")
    total = sum(sizes)
    if not total:
        return Row(MODULE, "shell tails", "off", "no ended shell tail has been kept")
    generations = " and its older generation" if sizes[1] else ""
    return Row(MODULE, "shell tails", "ok",
               f"{total:,} bytes in {STORE_NAME}{generations}")


def uploads_row() -> Row:
    """The upload store: what it holds per harness and the last upload, or what is
    wrong with it."""
    from . import uploadruns, uploads
    from .formats import installed

    try:
        broken = installed().broken
        held = uploads.store_sessions()
        record = uploads.read_record()
        unreadable = uploads.unreadable_files()
        disagree = uploads.disagreements()
        stale = uploadruns.stale_runs()
    except OSError as exc:
        return Row(MODULE, "uploads", "warn", f"the upload store can't be read: {_why(exc)}")
    problems = [f"format {name} {why}" for name, why in broken]
    if unreadable:
        problems.append(f"{len(unreadable)} stored file(s) can't be opened: "
                        + ", ".join(unreadable[:3]))
    if disagree:
        problems.append("the record disagrees with the store (the next upload writes it "
                        "again): " + "; ".join(disagree[:3]))
    if stale:
        problems.append(f"{len(stale)} upload run(s) from the sessions page are stale (the "
                        "page's next upload removes them): " + ", ".join(stale[:3]))
    if problems:
        return Row(MODULE, "uploads", "warn", "; ".join(problems))
    if not held and not record["uploads"]:
        return Row(MODULE, "uploads", "off", "nothing has been uploaded")
    per: dict[str, int] = {}
    for harness, _session in held:
        per[harness] = per.get(harness, 0) + 1
    parts = [", ".join(f"{count} {harness}" for harness, count in sorted(per.items()))
             or "no stored session"]
    last = next((e for e in reversed(record["uploads"]) if e.get("counts") is not None),
                None)
    if last is not None:
        from moxi import times

        counts = last.get("counts") or {}
        parts.append(f"last upload {times.moment(last.get('at') or 0)}: "
                     + ", ".join(f"{key} {value}" for key, value in counts.items()))
    return Row(MODULE, "uploads", "ok", "; ".join(parts))


__all__ = ["rows", "check", "cowork_row", "archives_row", "retention_row",
           "shell_tails_row", "uploads_row", "guard_row", "cut_list_row", "GUARD_FIX",
           "ARCHIVES_FIX", "MODULE"]
