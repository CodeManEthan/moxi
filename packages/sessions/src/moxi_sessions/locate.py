"""Which harness holds a session, and which source of it to read: what
`moxi sessions read` and the chat's `read_session` both open.

`locate(harness, session)` asks as the read does. With `harness` named, every non-archive
root of that harness (`roots()`), then its archive folders. The non-archive roots start
with the reading process's root and then every configured account in the core `accounts` list.
Without it, every harness's non-archive roots in turn with `find`, which looks at names
and, for OpenCode, one row,
never a whole transcript; only when none holds the session are the archive folders of
every harness tested together, once, and asked. It decides nothing: the caller words what
it found.

While sessions' config names a cut list, the roots asked are its folders alone (`find`
through the list), and what it finds is the session's entry with its byte as `size`: a
read of `source` stops there.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import claude
from .archives import archive_answers, archive_dirs
from .find import Found, Hit, find
from .shape import HARNESSES
from .source import CUT, Source, configured_cut


@dataclass(frozen=True)
class Located:
    """What `locate` found.

    * `harness` and `source`: the one harness that holds the session and the source to
      read, or None for both when no harness does or more than one does.
    * `held`: every harness that holds it, in `HARNESSES`' order.
    * `offline`: `(folder, why)` for each archive folder asked that didn't answer. With
      `source` set, a harness not asked through it may hold the session too.
    * `probed`: each root asked and its outcome, in words.
    * `held_in`: the kind (`live`, `cowork`, `cloud`, `uploaded`, `archive`, `cut`) of
      the root that holds `source`, or None when `source` is None.
    * `size`: the byte a read of `source` stops at, a cut-list entry's byte; None when
      it is read to the file's size. A `Located` is itself a listing entry, so a read
      handed it keeps that bound.
    * `refused`: `(root, why)` for each cut-list folder that holds the session but whose
      entry no longer checks out, so it was not read.
    """

    harness: str | None
    source: Source | None
    held: tuple[str, ...]
    offline: tuple[tuple[str, str], ...]
    probed: str
    held_in: str | None = None
    size: int | None = None
    refused: tuple[tuple[str, str], ...] = ()


def _probed(found: Found) -> str:
    return "; ".join(f"{probe.root}: {probe.outcome}" for probe in found.probes)


def pick(found: Found) -> Source:
    """The source to read of what `find` found: the first that isn't compressed, else the
    first, whose read then says why it can't be read."""
    return pick_hit(found).source


def pick_hit(found: Found) -> Hit:
    """The hit `pick` reads, with its `size`."""
    hits = found.hits
    return next((h for h in hits if not h.compressed), hits[0])


def _refused(asked) -> tuple[tuple[str, str], ...]:
    return tuple((probe.root, probe.outcome.partition(": ")[2])
                 for found in asked for probe in found.probes
                 if probe.held_in == CUT and probe.outcome.startswith(claude.UNREADABLE))


def _offline(asked, asked_dirs) -> tuple[tuple[str, str], ...]:
    return tuple((probe.root, probe.outcome.partition(": ")[2] or probe.outcome)
                 for found in asked for probe in found.probes
                 if probe.root in asked_dirs and probe.outcome.startswith(claude.UNREADABLE))


def locate(harness: str | None, session: str) -> Located:
    """Where `session` is, as `moxi sessions read` finds it. Raises
    `moxi.config.ConfigError` when sessions' config, or the cut list it names, can't be
    read."""
    if configured_cut() is not None:
        asked = [find(each, session) for each in ((harness,) if harness else HARNESSES)]
        held = [found for found in asked if found.found]
        names = tuple(found.harness for found in held)
        probed = "; ".join(f"{found.harness}: {_probed(found)}" for found in asked)
        if len(held) == 1:
            hit = pick_hit(held[0])
            return Located(held[0].harness, hit.source, names, (), probed,
                           held_in=held[0].held_in, size=hit.size, refused=_refused(asked))
        return Located(None, None, names, (), probed, refused=_refused(asked))
    if harness is not None:
        found = find(harness, session, include_archives=True)
        offline = _offline([found], set(archive_dirs(harness)))
        if found.found:
            return Located(harness, pick(found), (harness,), offline, _probed(found),
                           held_in=found.held_in)
        return Located(None, None, (), offline, _probed(found))
    asked = [find(each, session) for each in HARNESSES]
    held = [found for found in asked if found.found]
    asked_dirs: list[str] = []
    if not held:
        asked_dirs = [archive_dir for each in HARNESSES for archive_dir in archive_dirs(each)]
        if asked_dirs:
            archive_answers(asked_dirs)
            asked = [find(each, session, include_archives=True) for each in HARNESSES]
            held = [found for found in asked if found.found]
    names = tuple(found.harness for found in held)
    probed = "; ".join(f"{found.harness}: {_probed(found)}" for found in asked)
    if len(held) == 1:
        offline = _offline([found for found in asked if not found.found], set(asked_dirs))
        return Located(held[0].harness, pick(held[0]), names, offline, probed,
                       held_in=held[0].held_in)
    return Located(None, None, names, _offline(asked, set(asked_dirs)), probed)


__all__ = [
    "Located",
    "locate",
    "pick",
    "pick_hit",
]
