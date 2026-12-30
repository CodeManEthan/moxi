"""directories' doctor rows: `rows()`, which the announcement's `DOCTOR` names.

- `kinds`: the kinds file reads. `fail` with its problem when it doesn't, and `fail`
  naming each value a set would have refused that the file holds anyway (a root that is
  or holds the home folder, roots that nest, a root nesting with notes' root, a path
  setting a set refuses alone, such as a relative root, and each reason a kind is held),
  and each kind holding a backup command beside `backed_up_elsewhere = true`, whose
  command is not run. Its words say to unset one of the two settings only for that last.
- `<kind>`: `off`, and nothing more, for a kind turned off.
- `<kind>: root`: the root, and whether it exists; `ok` either way, since the first file
  saved makes it.
- `<kind>: backup`: `ok` naming the setting for a kind backed up elsewhere, with no walk.
  `warn` for no command, for a program not found on this PATH, for a state file that
  can't be read (passes then run nothing), and for a root that is the root last backed
  up but lacks the marker that backup left (an unmounted disk's empty folder, which a
  pass refuses; its words are `backup.marker_words`, which say what `--new-root` does
  before they name it). Otherwise a walk of the root (`backup.walk`) is compared with the last
  taken state: `ok` only when the fingerprint, the root and the command all match it;
  `warn` naming what isn't taken (changes, a new root, a new command, or no backup that
  worked; for a new root and no backup that worked, passes run nothing until one
  `moxi directories backup KIND` by hand), and a root taken without a marker that is
  gone. A root that doesn't exist and was never taken is `ok`: nothing saved yet. A
  failed run also shows as the core's `fail` record row, `backup.<kind>`.
- `<kind>: outside root`: for a kind with a command, a cap or `backed_up_elsewhere`, the
  project folders of the kind outside its root, and for a kind running a command an old
  root still holding files, each with what it misses (`coverage.misses`); `warn` when
  projects can't be read, since a folder could then go unnamed; `ok` when there are none.
- `<kind>: size`: only when `cap_mib` is above 0; `warn` past the cap with the three
  largest folders, `ok` under it. Its size is from the same walk the backup row makes,
  and a kind whose backup row walks nothing (no command, backed up elsewhere, a program
  not found) is walked here instead, so each root is walked at most once. A folder name
  that is not valid Unicode is shown with its surrogates escaped (`\\udcff`), so the
  row prints on any stream.
- `<kind>: names`: only after a walk of the root found names that are not valid Unicode
  (`backup.Walk.odd_names`); `warn` with how many, since a backup program can skip or
  refuse such a name. The walk itself takes them in.
- `<kind>: export`: `warn` when `export` is on, since nothing exports a kind yet.
- `backup timer`: when a kind runs a command, `ok` with `backup.timer` on, `off` with it
  off, saying when passes run then; `fail` with the config's own fix when directories'
  config can't be read.

Each `warn` and `fail` row opens with a sentence of its own state, and gives its remedy
in words, with a command only where it runs as it stands and leaves nothing worse: for
the backup row, a run by hand (`moxi directories backup KIND`) for a state file that
can't be read, no backup that worked, a new root (each of which shows what it will back
up and asks first), a changed command and changes since; no command where something is
to fill in (the backup command, a project's key, a cap), and none for a root that is
gone or lacks its marker, where `--new-root` stands in the words after what it does
(`backup.marker_words`, `backup.root_gone_words`). A kinds file or config that can't be
read keeps its `ConfigError`'s fix. A project's name and a folder's path stay in the
detail.

Doctor tries no lock: a doctor holding a wait lock even for a moment could make a turn's
trigger move on with no pass to follow it.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

from moxi import times

from moxi.doctor import Row

from . import backup, coverage, kinds, state

MODULE = "directories"
#: How many of the largest folders a size row past the cap names.
LARGEST = 3


def rows() -> Iterator[Row]:
    """Every row (see the module docstring)."""
    from moxi.config import ConfigError

    try:
        found = kinds.read()
    except ConfigError as exc:
        yield Row(MODULE, "kinds", "fail", f"the kinds file can't be read: {exc.problem}",
                  exc.fix, problem="The directory kinds file cannot be used, so no kind is "
                  "read from it")
        return
    yield _kinds_row(found)
    for kind in found:
        if kind.is_held:
            many = len(kind.hold) != 1
            yield Row(MODULE, f"{kind.name}: held", "fail", "; ".join(kind.hold),
                      problem=("This directory kind is not used, because the detail names "
                               + ("settings that cannot stand as they are" if many else
                                  "a setting that cannot stand as it is")),
                      fix_words=(f"Change {'each of those settings' if many else 'that setting'}"
                                 " with moxi config set directories, or in the kinds file "
                                 f"at {kinds.path()}"))
            continue
        if not kind.enabled:
            yield Row(MODULE, kind.name, "off", f"directory kind {kind.name} is turned off",
                      f"moxi config set directories kinds.{kind.name}.enabled true")
            continue
        yield from _kind_rows(kind)
    timer = _timer_row(found)
    if timer is not None:
        yield timer


def _kinds_row(found) -> Row:
    problems = kinds.clashes(found)
    if problems:
        many = len(problems) != 1
        both = sum(1 for kind in found if kind.both)
        if both == len(problems):
            change = ("Unset one of the two settings"
                      + (" of each kind the detail names" if many else ""))
        elif both:
            change = ("Change each setting the detail names, and for a kind that holds "
                      "both, unset one of the two")
        else:
            change = f"Change {'each setting' if many else 'the setting'} the detail names"
        return Row(MODULE, "kinds", "fail", "; ".join(problems),
                   problem=("The directory kinds file holds "
                            f"{'values' if many else 'a value'} that moxi config set "
                            "directories would have refused"),
                   fix_words=(f"{change}, with moxi config set directories or in the "
                              f"kinds file at {kinds.path()}"))
    names = ", ".join(kind.name for kind in found)
    return Row(MODULE, "kinds", "ok", f"{len(found)} directory "
               f"{'kind' if len(found) == 1 else 'kinds'}: {names}")


def _kind_rows(kind) -> Iterator[Row]:
    walked: list = []

    def walk_once():
        if not walked:
            walked.append(backup.walk(kind.root))
        return walked[0]

    yield _root_row(kind)
    yield _backup_row(kind, walk_once)
    outside = _outside_row(kind)
    if outside is not None:
        yield outside
    if kind.archives:
        yield _archives_row(kind)
    if kind.cap_mib > 0:
        yield _size_row(kind, walk_once())
    if walked and walked[0] is not None and walked[0].odd_names:
        yield _names_row(kind, walked[0].odd_names)
    if kind.export:
        yield Row(MODULE, f"{kind.name}: export", "warn",
                  f"kinds.{kind.name}.export is on, but {kinds.NOTHING_EXPORTS}",
                  problem="Export is on for this directory kind, but nothing exports a "
                  "kind yet",
                  fix_words="Turn export off for this kind",
                  fix_command=["moxi", "config", "set", "directories",
                               f"kinds.{kind.name}.export", "false"])


def _when(at) -> str:
    if not isinstance(at, (int, float)) or isinstance(at, bool):
        return "an unknown time"
    return times.moment(at)


def _root_row(kind) -> Row:
    if os.path.isdir(kind.root):
        return Row(MODULE, f"{kind.name}: root", "ok", f"{kind.root}")
    return Row(MODULE, f"{kind.name}: root", "ok", f"{kind.root}, not made yet: the first "
               "file saved there makes it")


def _program_found(kind) -> bool:
    import moxi.paths

    program = kind.backup[0]
    return moxi.paths.which(program) is not None


def _by_hand(kind) -> list[str]:
    """The run by hand of kind `kind`'s backup, as a row's command."""
    return ["moxi", "directories", "backup", kind.name]


#: The words for a run by hand that first says what it will back up and asks.
ASKS_FIRST = "Back it up by hand, which first shows what it will back up and asks"


def _backup_row(kind, walk_once) -> Row:
    name = f"{kind.name}: backup"
    if kind.backed_up_elsewhere:
        return Row(MODULE, name, "ok", "backed up outside Moxi, by "
                   f"kinds.{kind.name}.backed_up_elsewhere")
    if not kind.backup:
        return Row(MODULE, name, "warn", f"not set: {kind.name} is not backed up",
                   problem="No backup command is set, so this directory kind is not "
                   "backed up",
                   fix_words=("Set a command with moxi config set directories "
                              f"kinds.{kind.name}.backup "
                              "'[\"PROGRAM\", \"ARG\", \"{root}\"]', or, when you back "
                              "the root up some other way, with moxi config set directories "
                              f"kinds.{kind.name}.backed_up_elsewhere true"))
    if not _program_found(kind):
        return Row(MODULE, name, "warn", f"the backup program {kind.backup[0]} is not "
                   "found on this PATH (a timer's PATH can differ from your shell's)",
                   problem="The backup program is not found here, so a backup of this "
                   "kind cannot run",
                   fix_words=("Install the program, or give its absolute path as the "
                              f"first word of kinds.{kind.name}.backup"))
    try:
        held = state.read(kind.name, strict=True)
    except state.Unreadable as exc:
        return Row(MODULE, name, "warn", f"the state file {exc.path} can't be read "
                   f"({exc.why}), so the last backup is not known and passes run nothing",
                   problem="The record of the last backup cannot be read, so passes run "
                   "nothing",
                   fix_words=(f"{ASKS_FIRST}, then writes a fresh record before it runs "
                              "the command"),
                   fix_command=_by_hand(kind))
    taken = held.get("taken") if isinstance(held.get("taken"), dict) else None
    if backup.marker_gone(held, kind):
        if not os.path.isdir(kind.root):
            return Row(MODULE, name, "warn", f"the root {kind.root} is missing, though "
                       f"the backup at {_when(taken.get('at'))} took it (a disk not "
                       "mounted?), so passes run nothing",
                       problem="The root folder that was backed up is missing, perhaps "
                       "on a disk not mounted, so passes run nothing",
                       fix_words=backup.root_gone_words(kind))
        return Row(MODULE, name, "warn", backup.marker_refusal(kind),
                   problem=backup.MARKER_PROBLEM,
                   fix_words=backup.marker_words(kind))
    found = walk_once()
    if found is None and taken is None:
        return Row(MODULE, name, "ok", f"nothing saved yet: {kind.root} doesn't exist")
    if taken is None:
        return Row(MODULE, name, "warn", f"{kind.name} is not backed up yet: no backup "
                   "has worked on this machine, so passes run nothing until one by hand",
                   problem="No backup of this directory kind has worked here yet, so "
                   "passes run nothing until one by hand",
                   fix_words=ASKS_FIRST, fix_command=_by_hand(kind))
    at = _when(taken.get("at"))
    if taken.get("root") != str(kind.root):
        return Row(MODULE, name, "warn", f"the root is now {kind.root}; the backup at {at} "  # noqa: MX7 -- at is times.moment
                   f"took {taken.get('root')}, so the new root is not backed up yet, and "
                   "passes run nothing until one by hand",
                   problem="The root changed after the last backup, so passes run nothing "
                   "until one by hand",
                   fix_words=ASKS_FIRST, fix_command=_by_hand(kind))
    if taken.get("command") != list(kind.backup):
        return Row(MODULE, name, "warn", f"the backup command changed after the backup at "
                   f"{at}, and the new command has not run yet",  # noqa: MX7 -- at is times.moment
                   problem="The backup command changed after the last backup, and the new "
                   "command has not run yet",
                   fix_words="Run the new command now", fix_command=_by_hand(kind))
    if found is None:
        return Row(MODULE, name, "warn", f"changes since the backup at {at} are not backed "  # noqa: MX7 -- at is times.moment
                   "up yet",
                   problem="The root folder that was backed up is missing, so passes have "
                   "nothing to back up",
                   fix_words=("Mount the disk that holds the root, or, if its files are "
                              "in another folder now, make that folder the root with moxi "
                              f"config set directories kinds.{kind.name}.root FOLDER"))
    if found.fingerprint != taken.get("fingerprint"):
        return Row(MODULE, name, "warn", f"changes since the backup at {at} are not backed "  # noqa: MX7 -- at is times.moment
                   "up yet",
                   problem="Changes since the last backup are not backed up yet",
                   fix_words="Back them up now", fix_command=_by_hand(kind))
    return Row(MODULE, name, "ok", f"backed up at {at}, and nothing has changed since")  # noqa: MX7 -- at is times.moment


def _outside_row(kind) -> Row | None:
    if not (kind.runs_command or kind.cap_mib > 0 or kind.backed_up_elsewhere):
        return None
    name = f"{kind.name}: outside root"
    outside, warning = coverage.outside_root(kind)
    old = coverage.old_root(kind) if kind.runs_command else None
    found = [f"project {o.project}'s folder {o.path}" for o in outside]
    if old is not None:
        found.append(f"the old root {old}, which still holds files")
    if found:
        text = f"{'; '.join(found)}: {coverage.misses(kind)}"
        if warning:
            text += f" [{warning}]"
        fixes = []
        if len(outside) == 1:
            fixes.append(f"Move the project folder's files under {kind.root}, then run moxi "
                         f"projects set KEY --no-dir {kind.name} with that project's key")
        elif outside:
            fixes.append(f"Move each project folder's files under {kind.root}, then run moxi "
                         f"projects set KEY --no-dir {kind.name} with each project's key")
        if old is not None:
            fixes.append(f"{'also move' if fixes else 'Move'} the old root's files into "
                         f"{kind.root}")
        if warning:
            fixes.append("also see why projects could not be read with moxi doctor projects")
        return Row(MODULE, name, "warn", text, problem=_outside_problem(outside, old, kind),
                   fix_words="; ".join(fixes))
    if warning:
        return Row(MODULE, name, "warn", f"{warning}, so a project folder of {kind.name} "
                   "outside its root would go unnamed here",
                   problem="Projects could not be read, so a project folder outside this "
                   "kind's root would go unnamed",
                   fix_words="See why projects could not be read",
                   fix_command=["moxi", "doctor", "projects"])
    return Row(MODULE, name, "ok", f"every folder of {kind.name} is under {kind.root}")


def _outside_problem(outside, old, kind) -> str:
    """The sentence for files of kind `kind` outside its root: in the project folders of
    `outside`, in the old root `old` (or None), or in both, with what they miss."""
    if outside and old is not None:
        what, they = "Project folders and an old root hold files outside this kind's root", \
            "they"
    elif len(outside) == 1:
        what, they = "A project folder of this kind is outside its root", "it"
    elif outside:
        what, they = "Project folders of this kind are outside its root", "they"
    else:
        what, they = "The old root of this kind still holds files", "they"
    if kind.backed_up_elsewhere:
        miss = f"a backup of the root made outside Moxi misses {'it' if they == 'it' else 'them'}"
    elif kind.runs_command and kind.cap_mib > 0:
        miss = f"{they} miss its backup and cap" if they == "they" else \
            "it misses its backup and cap"
    elif kind.runs_command:
        miss = f"{they} {'is' if they == 'it' else 'are'} not backed up"
    else:
        miss = f"{they} {'is' if they == 'it' else 'are'} not counted in its cap"
    return f"{what}, so {miss}"


def _names_row(kind, odd_names: int) -> Row:
    many = odd_names != 1
    return Row(MODULE, f"{kind.name}: names", "warn",
               f"{odd_names} {'names' if many else 'name'} under {kind.root} "
               f"{'are' if many else 'is'} not valid Unicode, which a backup program can "
               "skip or refuse",
               problem=(f"{'Some file names' if many else 'A file name'} under this kind's "
                        f"root {'are' if many else 'is'} not valid Unicode, which a backup "
                        "program can skip or refuse"),
               fix_words=f"Rename {'them' if many else 'it'} in your file manager")


def _mib(size_bytes: int) -> str:
    return f"{size_bytes / state.MIB:.1f} MiB"


def largest(found, count: int = LARGEST) -> list[tuple[tuple[str, ...], int]]:
    """The `count` largest folders of walk `found`, by their bytes, largest first.

    A folder counts when it holds a file directly and no folder above it does: the
    folders a session's lookup names, where agents save, and not the folders that only
    lead to them (`code` above `code/alpha`), nor a project folder's own subfolders.
    """
    tallies = found.dir_bytes
    direct = dict(tallies)
    for parts, size in tallies.items():
        if len(parts) > 1 and parts[:-1] in direct:
            direct[parts[:-1]] -= size
    holding = {parts for parts, size in direct.items() if size > 0}
    tops = [parts for parts in holding
            if not any(parts[:depth] in holding for depth in range(1, len(parts)))]
    tops.sort(key=lambda parts: (-tallies[parts], parts))
    return [(parts, tallies[parts]) for parts in tops[:count]]


def _shown(path: str) -> str:
    """`path` with each surrogate escaped, as from a name that is not valid Unicode, so a
    strict output stream can print it."""
    return path.encode("utf-8", "backslashreplace").decode("utf-8")


def _counted(kind, text: str) -> str:
    if kind.archives:
        return text + "; archives are not counted"
    return text


def _archives_row(kind) -> Row:
    """The kind's archives: not backed up, and offline when a folder did not answer."""
    from . import guard

    name = f"{kind.name}: archives"
    answers = guard.judge([(kind.name, os.fspath(archive)) for archive in kind.archives],
                          wait_s=guard.answer_wait_s())
    _outside, named, skipped, warning = coverage.survey(kind)
    bits = ["not backed up by Moxi"]
    offline = []
    for archive in kind.archives:
        answer = answers[os.fspath(archive)]
        if answer.ok:
            bits.append(f"{archive} answered")
        else:
            offline.append(f"{archive} is offline ({answer.reason})")
    bits.extend(offline)
    bits.extend(named)
    bits.extend(skipped)
    taken = state.read(kind.name).get("taken")
    if isinstance(taken, dict) and isinstance(taken.get("root"), str):
        if guard.overlaps(taken["root"], [os.fspath(archive) for archive in kind.archives]):
            bits.append(f"the old root {taken['root']} overlaps an archive and was not "
                        "read")
    if warning:
        bits.append(warning)
    detail = "; ".join(bits)
    if offline:
        many = len(offline) != 1
        return Row(MODULE, name, "warn", detail,
                   problem=(f"{'Some archive folders' if many else 'An archive folder'} of "
                            f"this kind did not answer, so {'they were' if many else 'it was'}"
                            " not read"),
                   fix_words=(f"Mount {'each folder' if many else 'the folder'}, or remove "
                              f"{'it' if not many else 'each one you no longer use'} from "
                              f"kinds.{kind.name}.archives"))
    return Row(MODULE, name, "ok", detail)


def _size_row(kind, found) -> Row:
    name = f"{kind.name}: size"
    cap = f"{kind.cap_mib} MiB"
    if found is None:
        return Row(MODULE, name, "ok", _counted(kind, f"nothing saved yet; the cap is {cap}"))
    if not state.over_cap(kind.cap_mib, found.size_bytes):
        return Row(MODULE, name, "ok",
                   _counted(kind, f"{_mib(found.size_bytes)} of its cap of {cap}"))
    named = ", ".join(f"{_shown(os.path.join(kind.root, *parts))} ({_mib(size)})"
                      for parts, size in largest(found))
    text = f"{_mib(found.size_bytes)}, past its cap of {cap}"
    if named:
        text += f"; the largest folders: {named}"
    return Row(MODULE, name, "warn", _counted(kind, text),
               problem="This directory kind holds more than its size cap",
               fix_words=(f"Move or remove files under {kind.root}, or raise the cap with "
                          f"moxi config set directories kinds.{kind.name}.cap_mib MIB"))


def _timer_row(found) -> Row | None:
    from moxi.config import ConfigError

    from . import settings

    if not any(kind.enabled and kind.runs_command for kind in found):
        return None
    try:
        held = settings.read()
    except ConfigError as exc:
        return Row(MODULE, "backup timer", "fail", f"directories' config can't be read: "
                   f"{exc.problem}", exc.fix,
                   problem="The directories settings cannot be read, so the backup timer's "
                   "switch is not known")
    if held["backup.timer"]:
        return Row(MODULE, "backup timer", "ok", "a pass also runs every 15 minutes, "
                   "outside agent sessions")
    if held["backup.session_end"]:
        when = "passes run after session turns only, so files added outside a session "
        when += "wait for the next session's turn"
    else:
        when = ("backup.session_end is off too, so only moxi directories backup runs a "
                "backup")
    return Row(MODULE, "backup timer", "off", f"backup.timer is off: {when}",
               "moxi config set directories backup.timer true")


__all__ = ["MODULE", "LARGEST", "rows", "largest"]
