"""The functions behind directories' turns listeners: the start line.

turns imports this module in a listener thread of the session's endpoint, at a function's
first ask.

`start(event)` answers a `start` with one line per enabled kind whose `start_line` is not
empty and whose lookup gives the session a folder, in kind order, joined by newlines; None
when no kind answers. The line is the kind's `start_line` with `{dir}` replaced by the
folder as literal text. A lookup warning follows it in square brackets, and a kind with a
cap whose last measured size (the pass's record, `state`) is past it ends with
`[over its size cap]`; nothing is walked. The lookup is one `lookup.kind_dirs` call, so
projects is read once whatever the number of kinds. A kinds file that can't be read gives
one line saying so instead.

The session's folder is `event.cwd` when the event carries one that names an existing
folder by an absolute path, else `PWD` from the session's environment under the same test,
else this process's working directory.

`preview(request)` answers turns' start count (the group `moxi.turns.start_previews`):
the text `start` would give for a session in `request.cwd`, as one `StartPart` of route
`start-list`, or None where no kind answers. The folder is `request.cwd` as given, there
yet or not; a relative one gives None, and the preview never falls back to `PWD` or to
this process's folder. A start tests each archive folder in a child process, which can
wake a disk, and records that one held entries (`guard.judge`, `state.note_seen`); the
preview tests none and records nothing, and takes every archive as answering
(`answering`). So where an archive is offline, the start's line is a little longer than
the preview's: it says so in the archive's place. The preview reads the kinds file, the
settings, projects and each kind's state as the start does, and writes nothing.
"""

from __future__ import annotations

import os

#: What a kind over its cap ends its line with.
OVER_CAP = "[over its size cap]"
#: The line when the kinds file can't be read.
UNREADABLE = ("Directory kinds: none named here, the kinds file can't be read ({problem}); "
              "moxi doctor directories says more")
#: The preview's note, and what the agent misses without the text.
NOTE = "where files of each kind go"
IF_OFF = "it won't be told where files of each kind go"


def _session_dir(value) -> str | None:
    """An absolute session folder, or None.

    A path related to an archive is returned without asking whether the folder exists:
    that question would touch the archive. `kind_dirs` tests it, or blocks."""
    from moxi.archives import absolute, archive_related

    if not isinstance(value, str) or not value or "\0" in value:
        return None
    text = os.path.expanduser(value)
    if not absolute(text):
        return None
    text = os.path.normpath(text)
    from . import kinds

    related = False
    for kind in kinds.read():
        for archive in kind.archives:
            if archive_related(text, os.fspath(archive)):
                related = True
                break
        if related:
            break
    if related:
        return text
    if not os.path.isdir(text):
        return None
    return text


def session_path(event) -> str:
    """The session's folder: `event.cwd`, then `PWD` from its environment, then this
    process's working directory."""
    env = getattr(event, "env", None) or {}
    return (_session_dir(getattr(event, "cwd", None)) or _session_dir(env.get("PWD"))
            or os.getcwd())


def answering(pairs, *, wait_s: float) -> dict:
    """Every archive of `pairs` (`(kind name, archive)`) as answering with entries, in the
    form `guard.judge` gives: what the preview takes in place of a test. Tests nothing
    and records nothing."""
    from moxi.archives import ArchiveAnswer

    return {os.fspath(path): ArchiveAnswer(os.fspath(path), ok=True)
            for _name, path in pairs}


def lines(path: str, *, judge=None) -> list[str]:
    """The start lines for a session in `path`. Raises `moxi.config.ConfigError` when the
    kinds file can't be read.

    When a kind has archives, every unheld archive of an enabled kind is tested once,
    within the start wait, before the lookup. The line names the root folder, then each
    archive's place, and an offline archive is marked. No place folder is stated.
    `judge` answers the archives in place of `guard.judge`, here and in the lookup
    (`lookup.kind_dirs`), when given (`answering`)."""
    from . import guard, kinds, lookup, state

    judge = guard.judge if judge is None else judge
    by_name = {kind.name: kind for kind in kinds.read()}
    pairs = [(kind.name, os.fspath(archive)) for kind in by_name.values()
             if kind.enabled and not kind.is_held for archive in kind.archives]
    answers = {}
    wait = None
    if pairs:
        wait = guard.start_wait_s()
        answers = judge(pairs, wait_s=wait)
    out = []
    for name, found in lookup.kind_dirs(path, wait_s=wait, judge=judge).items():
        kind = by_name[name]
        if kind.is_held or found.rule in ("held", "blocked"):
            continue
        if found.dir is None or not kind.start_line:
            continue
        line = kind.start_line.replace(kinds.DIR_FIELD, str(found.dir))
        if kind.archives:
            bits = []
            for archive in kind.archives:
                shown = guard.join_place(archive, found.place)
                answer = answers.get(os.fspath(archive))
                if answer is None or not answer.ok:
                    why = answer.reason if answer is not None else "not tested"
                    bits.append(f"{shown} (offline: {why})")
                else:
                    bits.append(shown)
            line += " [archives: " + "; ".join(bits)
            line += f"; moxi directories find {kind.name} ITEM]"
        if found.warning:
            line += f" [{found.warning}]"
        if kind.cap_mib > 0 and state.over_cap(
                kind.cap_mib, state.measured_bytes(state.read(name))):
            line += f" {OVER_CAP}"
        out.append(line)
    return out


def _text(session_dir, *, judge=None) -> str | None:
    """The start text for a session in the folder `session_dir()` gives: its lines joined by
    newlines, the one line `UNREADABLE` when the kinds file can't be read, or None for no
    line. `judge` is as for `lines`."""
    from moxi.config import ConfigError

    try:
        found = lines(session_dir(), judge=judge)
    except ConfigError as exc:
        return UNREADABLE.format(problem=exc.problem)
    return "\n".join(found) or None


def start(event) -> str | None:
    """The start lines for `event`'s session, or None."""
    return _text(lambda: session_path(event))


def preview(request) -> list | None:
    """turns' start preview: the text `start` gives for a session in `request.cwd`, every
    archive taken as answering (`answering`), as one `StartPart`; None for no text or a
    relative folder. Changes nothing."""
    from moxi.archives import absolute
    from moxi_turns import StartPart

    cwd = request.cwd
    if not isinstance(cwd, str) or not cwd or "\0" in cwd:
        return None
    if not absolute(os.path.expanduser(cwd)):
        return None
    found = _text(lambda: cwd, judge=answering)
    if found is None:
        return None
    return [StartPart(kind="text", text=found, note=NOTE, if_off=IF_OFF)]


__all__ = ["OVER_CAP", "UNREADABLE", "session_path", "lines", "start", "IF_OFF", "NOTE",
           "answering", "preview"]
