"""The `chat-handoffs` folder and what makes a file in it a handoff: the pieces `handoff`
files with and the `last-handoff` section reads with.

The active folders are `chat-handoffs/by-identifier/id-<identifier>` under notes' base
folder (`moxi_notes.settings.CHAT_HANDOFFS`); old files directly in `chat-handoffs` are
legacy. The resolver reserves the whole tree, so no session's computed notes folder lands
there. A handoff's name is
`<YYYY-MM-DD>-<HHMM>Z-<slug>.md`, the time in UTC, or `<YYYY-MM-DD>-<HHMM>Z.md` with no
slug, with `-2`, `-3` and on for a name already taken (`NAME`).

A name is only where a read starts: anything can write a file of that name. A file
**checks out** as a handoff (`check`) when its header carries `filed_at` (UTC ISO
8601) and `digest`, and the digest computed again from its body matches. The digest
(`digest`) is the sha256 of everything after the header's closing `---` line, as UTF-8,
each line ending read as `\\n`, cut to its first 16 hex characters. The body holds no
time and nothing of why the handoff was filed, so one state gives one digest, and an
edit to the body changes it.

A handoff's **path line** (`path_line`), `read_note path: <path>.`, is what the section
shows to lead a new chat to the file. A file is shown only when that line can be shown
whole and as it is: the path relative to the notes root is at most `HANDOFF_PATH_CHARS`
characters and the chat redaction leaves the line unchanged. `handoff` names every handoff
so that it passes the same check.

Every file opened here is judged by the read tools' path rules (`pathrules`): the notes
root only, no dot part, no secret path, a plain file of one link, read through the
descriptor that was judged.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from .. import frontmatter as _fm
from .. import settings as _settings
from . import pathrules
from .pathrules import Refused

#: A handoff's file name: the date, the hour and minute in UTC, and the slug, if any.
NAME = re.compile(r"^(\d{4})-(\d{2})-(\d{2})-(\d{2})(\d{2})Z(?:-[a-z0-9-]{1,60})?\.md$")
#: The largest file opened as a handoff; `handoff`'s bounds keep one near 15 KB.
HANDOFF_CAP_BYTES = 64 << 10
#: The longest path, relative to the notes root, the section shows.
HANDOFF_PATH_CHARS = 180
#: The line that shows a handoff's path.
PATH_LINE = "read_note path: {path}."
#: How a header's `filed_at` is written.
FILED_AT_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
#: The digest's length in hex characters.
DIGEST_CHARS = 16


def name_time(name: str) -> datetime | None:
    """The UTC minute a handoff's file name begins with, or None when `name` doesn't have
    the form."""
    found = NAME.match(name)
    if found is None:
        return None
    try:
        return datetime(*map(int, found.groups()), tzinfo=UTC)
    except ValueError:
        return None


def filed_at(value: object) -> datetime | None:
    """A header's `filed_at` as a UTC time, or None when it isn't one."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, FILED_AT_FORMAT).replace(tzinfo=UTC)
    except ValueError:
        return None


def digest(body: str) -> str:
    """The digest of a handoff's body: sha256 over UTF-8 with line endings read as `\\n`,
    its first 16 hex characters."""
    text = body.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:DIGEST_CHARS]


def path_line(rel: str) -> str | None:
    """The path line for the handoff at `rel` (relative to the notes root, `/` between
    parts), or None when it can't be shown whole and as it is: `rel` is longer than
    `HANDOFF_PATH_CHARS`, or the chat redaction would change the line. Raises
    `RedactionOff`."""
    if len(rel) > HANDOFF_PATH_CHARS:
        return None
    text = PATH_LINE.format(path=rel)
    return text if pathrules.chat_redact(text) == text else None


@dataclass(frozen=True)
class Handoff:
    """A file that checks out: `rel`, its path relative to the notes root; `filed`, its
    header's `filed_at`; `fields`, its header; `body`, the text after the header;
    `changed_ns`, when the file last changed, which orders handoffs filed in the same
    second."""

    rel: str
    filed: datetime
    fields: dict
    body: str
    changed_ns: int = 0


def check(rel: str, text: str, *, identifier: str | None = None) -> Handoff | None:
    """`text`, the file at `rel`, as a handoff, or None when it doesn't check out.
    When `identifier` is given, its header must name that exact identifier."""
    header = _fm.parse(text)
    if not header.present or not header.ok:
        return None
    filed = filed_at(header.get("filed_at"))
    stated = header.get("digest")
    if (filed is None or not isinstance(stated, str)
            or (identifier is not None and header.get("identifier") != identifier)):
        return None
    body = "".join(text.splitlines(keepends=True)[header.end:])
    if digest(body) != stated:
        return None
    return Handoff(rel, filed, dict(header.fields), body)


@dataclass(frozen=True)
class Place:
    """The chat-handoffs folder: `root_dir`, the resolved notes root; `rel`, the folder
    relative to it with `/` between parts; `path`, where it resolves, spelled from
    `root_dir`."""

    root_dir: str
    rel: str
    path: str
    identifier: str | None = None


class Misplaced(Refused):
    """`place`'s refusal (`outside-root` or `blocked`), with the two spellings its check
    compared (`compared`): the folder as read, and the root or the spelling below it.
    The handoff's call log carries them; the chat never sees them."""

    def __init__(self, code: str, compared: tuple[str, str]):
        super().__init__(code)
        self.compared = compared


def _below(rules, path: str) -> tuple[str, ...]:
    """`path`'s spelling below the root `rules` names, every link followed, decided by
    identity as the read tools decide it (`filekit` rule 3): the root is the folder, or a
    folder above it, with the root's device and inode; `Misplaced` (`outside-root`) when
    none is. A `\\\\?\\` prefix, case or a short name in how `os.path.realpath` spells a
    folder that exists, one not yet made, or one another call is making never moves it
    outside."""
    resolved = os.path.realpath(path)
    found = next((below for r, below in rules.holders(resolved) if r is rules.root), None)
    if found is None:
        raise Misplaced("outside-root", (resolved, rules.root.path))
    return found


def place(root_dir: str, identifier: str | None = None, *, api=None) -> Place:
    """The legacy folder, or `identifier`'s active folder, under `root_dir`, whether or not it
    exists. `Refused` (`write-failed`'s cases: `outside-root` or `blocked`, as `Misplaced`)
    when it resolves outside the root or a part of it is one the read tools keep out of the
    chat. Raises `RedactionOff`."""
    rules = pathrules.rules(root_dir)
    parts = _below(rules, _settings.read().chat_handoffs)
    if pathrules.blocked(parts):
        raise Misplaced("blocked", ("/".join(parts), rules.root.path))
    rel = "/".join(parts)
    handoffs_dir = os.path.join(root_dir, *parts)
    if identifier is None:
        return Place(root_dir, rel, handoffs_dir)
    if api is None or api.check_identifier(identifier) is None:
        raise ValueError("identifier is invalid")
    component = api.identifier_component(identifier)
    if component is None:
        raise ValueError("identifier is invalid")
    keyed = _below(rules, os.path.join(handoffs_dir, "by-identifier", component))
    keyed_rel = "/".join(part for part in (rel, "by-identifier", component) if part)
    return Place(root_dir, keyed_rel, os.path.join(root_dir, *keyed), identifier)


def candidates(chat_handoffs_path: str, *, since: datetime, until: datetime) -> list[str]:
    """The names in the chat-handoffs folder that have a handoff's form and whose time is
    from `since` to `until`, newest first by name. A folder that can't be listed has
    none."""
    try:
        with os.scandir(chat_handoffs_path) as found:
            names = [item.name for item in found]
    except OSError:
        return []
    kept = []
    for name in names:
        at = name_time(name)
        if at is not None and since <= at <= until:
            kept.append(name)
    return sorted(kept, reverse=True)


def open_checked(where: Place, name: str) -> Handoff | None:
    """The handoff `name` in the chat-handoffs folder, judged and read by the read tools'
    path rules, or None when a rule refuses it or it doesn't check out. Raises
    `RedactionOff`."""
    rel = f"{where.rel}/{name}" if where.rel else name
    try:
        judged = pathrules.judge_file(where.root_dir, rel, cap_bytes=HANDOFF_CAP_BYTES)
        data = pathrules.read_judged(judged.resolved, judged.st,
                                     cap_bytes=HANDOFF_CAP_BYTES)
    except Refused:
        return None
    got = check(judged.rel, pathrules.decode(data), identifier=where.identifier)
    return None if got is None else replace(got, changed_ns=judged.st.st_mtime_ns)


def recent(where: Place, now: datetime, *, back: timedelta, at_most: int
           ) -> list[Handoff]:
    """The handoffs filed from `back` before `now` to a minute after it: of the names of
    that form and time, at most `at_most` opened, newest first by name, and those that
    check out with a `filed_at` in the window kept. Raises `RedactionOff`."""
    since, until = now - back, now + timedelta(minutes=1)
    out = []
    names = candidates(where.path, since=since - timedelta(minutes=1), until=until)
    for name in names[:at_most]:
        got = open_checked(where, name)
        if got is not None and since <= got.filed <= until:
            out.append(got)
    return out


def newest(found: list[Handoff]) -> Handoff | None:
    """The newest of `found` by `filed_at`, then by when the file last changed, or None
    when `found` is empty."""
    return max(found, key=lambda w: (w.filed, w.changed_ns, w.rel), default=None)


def heading_lists(body: str) -> dict[str, list[str]]:
    """The `- ` items of each `## ` list of a handoff's body, by heading, without their
    `- `, up to the `Notes` heading, which is always last and is free text. A heading seen
    twice keeps its first list."""
    lists: dict[str, list[str]] = {}
    current = None
    for line in body.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith("## "):
            heading = line[3:].strip()
            if heading == "Notes":
                break
            current = None if heading in lists else lists.setdefault(heading, [])
        elif current is not None and line.startswith("- "):
            current.append(line[2:])
    return lists


def heading_items(body: str) -> dict[str, int]:
    """How many `- ` items each `## ` list of a handoff's body holds, by heading
    (`heading_lists`)."""
    return {heading: len(items) for heading, items in heading_lists(body).items()}


def title(body: str) -> str:
    """The text of a handoff body's first `# ` heading, or empty when it has none."""
    for line in body.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith("# "):
            return line[2:].strip()
    return ""


__all__ = ["DIGEST_CHARS", "FILED_AT_FORMAT", "HANDOFF_CAP_BYTES", "HANDOFF_PATH_CHARS",
           "Handoff", "Misplaced", "NAME", "PATH_LINE", "Place", "candidates", "check",
           "digest", "filed_at", "heading_items", "heading_lists", "name_time", "newest",
           "open_checked", "path_line", "place", "recent", "title"]
