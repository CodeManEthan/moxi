"""`moxi-dev settle-changelogs`: keep a build's CHANGELOG lines under `## Unreleased` in a
merge over a release.

A build writes its lines under `## Unreleased`. When the target has released since the
build left it, that section's lines stand under a dated heading there, and git's merge puts
the build's new lines beside them: under a version that never held the change.

`moxi-dev settle-changelogs --target REV --tip REV` runs in a checkout where the merge of
the two is made and not committed yet; a merge queue runs it there when the project's
settings name it. `--target` is the commit the build merges with, `--tip` the build's own,
and which of the two is checked out makes no difference. For each workspace member's
CHANGELOG that dates a version at the target which it doesn't at the merge-base of the two
(`settled`):

1. What the build did to its CHANGELOG is read entry by entry, by place and never by how
   alike two texts are (`changes`), from the diff the release step reads
   (`release._hunks`). Where entries were taken out and others put in, the last ones put in
   reword the last ones taken out, in order; any more put in are added and any more taken
   out are gone. With nothing taken out there, an entry is added, also when an older one
   has the same text. An entry under one `##` heading is never read as one under another.
   An entry is a line at the margin that starts a list item, or that follows a blank line
   or a heading, with every line up to the next one.
2. In the target's file each reworded entry is reworded and each one gone is taken out,
   under whichever heading they stand there. One the build moved stays where the target has
   it, unless the build moved it up from under a version: then it is taken out there and
   added. Of one text the build takes out and puts in again, as many are moved as the target
   still holds, and any more put in under `## Unreleased` are added. A rewording of an entry
   the target has reworded or dropped is told as an added one. What else the build changes
   in the file, a line it adds under a version among it, is merged into that by git's own
   union merge. With nothing else changed, every other byte is the target's, so a line the
   release dropped doesn't come back.
3. The added entries go to the top of `## Unreleased` there, in the build's order, each under
   its own `###` heading where it had one.

A file is written only when that differs from what the merge left. A CHANGELOG no release
touched is left as git merged it, and so is one that can't be read, has no
`## Unreleased` at one of the three commits, or is still in conflict; `moxi-dev check`'s
release step refuses a line that then lands under a released version. Exit 0 when every
file was read or left; 2 when a revision names no commit, the two share no history, or the
workspace can't be read.
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from moxi_publishing import tags
from moxi_publishing.content import ScanError, read_blobs

from .release import _BULLET, _DRIVERS, CHANGELOG, _hunks, _lf, _merge


class SettleError(Exception):
    """The merge's sides can't be read."""


@dataclass(frozen=True)
class Entry:
    group: str      # the `###` heading the entry stands under, or "" above every one
    text: str       # its lines, with no blank line at either end
    lines: range    # which lines of the file it takes, from 0
    heading: bool = False   # a `##` or `###` heading, `text` the line itself
    section: str = ""       # the `##` heading it stands under, or "" above every one


def _entries(text: str) -> list[Entry]:
    """The headings and entries of a CHANGELOG, in order."""
    found: list[Entry] = []
    lines = text.splitlines()
    section, group, before, fence, first = "", "", "", False, None

    def close(end: int) -> None:
        if first is not None:
            while not lines[end - 1].strip():
                end -= 1
            found.append(Entry(group, "\n".join(lines[first:end]), range(first, end),
                               section=section))

    for number, line in enumerate(lines):
        if not fence and line.startswith(("## ", "### ")):
            close(number)
            first, group = None, line.rstrip() if line.startswith("### ") else ""
            section = section if group else line.rstrip()
            found.append(Entry(group, line.rstrip(), range(number, number + 1),
                               heading=True, section=section))
        elif not fence and line.strip() and not line[0].isspace() and (
                _BULLET.match(line) or not before.strip() or before.startswith("#")
                or first is None):
            close(number)
            first = number
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        before = line
    close(len(lines))
    return found


def _split(text: str) -> tuple[list[str], list[str], list[str]] | None:
    """The lines of `text` up to and with its `## Unreleased`, that section's body, and
    the rest; None when it doesn't have exactly one such heading, above every version
    heading."""
    log = tags.read_changelog(text)
    if len(log.unreleased) != 1 or any(one.number < log.unreleased[0]
                                       for one in log.headings):
        return None
    lines = text.splitlines()
    start = end = log.unreleased[0]
    while end < len(lines) and not lines[end].strip():
        end += 1
    end += len((log.section or "").splitlines())
    while end < len(lines) and not lines[end].strip():
        end += 1
    return lines[:start], lines[start:end], lines[end:]


def _one_a_line(entries: list[Entry]) -> str:
    """`entries` as a text with one line for each, so a diff of two such texts compares
    whole entries, each only with those of its own section."""
    return "".join(json.dumps([one.section, one.text]) + "\n" for one in entries)


def changes(git, before: list[Entry], after: list[Entry]
            ) -> tuple[list[Entry], list[Entry], list[tuple[Entry, Entry]]]:
    """What turns the CHANGELOG entries `before` into `after`, by place: those taken out,
    those put in, and each one reworded with the entry in its place."""
    gone, added, reworded = [], [], []
    for out, put in _hunks(git, _one_a_line(before), _one_a_line(after)):
        old = [before[number - 1] for number in out if not before[number - 1].heading]
        new = [after[number - 1] for number in put if not after[number - 1].heading]
        pairs = min(len(old), len(new))
        gone += old[:len(old) - pairs]
        added += new[:len(new) - pairs]
        reworded += zip(old[len(old) - pairs:], new[len(new) - pairs:], strict=True)
    return gone, added, reworded


def _unreleased(text: str) -> range:
    """The lines of `text` its `## Unreleased` holds."""
    head, body, _rest = _split(text)
    return range(len(head), len(head) + len(body))


def _put(text: str, puts: list[tuple[range, list[str]]]) -> str:
    """`text` with the lines each range of `puts` names replaced by the lines beside it."""
    lines = text.splitlines()
    for place, new in sorted(puts, key=lambda one: one[0].start, reverse=True):
        lines[place.start:place.stop] = new
    return "\n".join(lines) + "\n"


def _without(text: str, entries: list[Entry]) -> list[tuple[range, list[str]]]:
    """What takes `entries` out of `text` (`_put`), with each `###` heading that only they
    stand under."""
    puts = [(one.lines, []) for one in entries]
    every = _entries(text)
    for number, one in enumerate(every):
        under = list(itertools.takewhile(lambda other: not other.heading, every[number + 1:]))
        if one.heading and one.group and under and all(other in entries for other in under):
            puts.append((one.lines, []))
    return puts


def _with(text: str, added: list[Entry]) -> str | None:
    """The CHANGELOG `text` with `added` at the top of its `## Unreleased`, those of a
    `###` heading at the top of that heading's entries; no other line changes."""
    parts = _split(text)
    if parts is None:
        return None
    head, body, rest = parts
    for group in reversed(dict.fromkeys(one.group for one in added)):
        texts = [one.text for one in added if one.group == group]
        new: list[str] = []
        for before, one in zip([None, *texts], texts, strict=False):
            # Two list items stand on consecutive lines, as the CHANGELOGs write them.
            apart = before is not None and not (_BULLET.match(before) and _BULLET.match(one))
            new += ["", *one.split("\n")] if apart else one.split("\n")
        at = next((number + 1 for number, line in enumerate(body)
                   if group and line.rstrip() == group), None)
        if group and at is None:
            while body and not body[-1].strip():
                body = body[:-1]
            body = [*body, "", group]
            at = len(body)
        at = at or 0
        after = at
        while after < len(body) and not body[after].strip():
            after += 1
        follows = after < len(body)
        gap = [""] if not follows or not _BULLET.match(body[after]) else []
        body = [*body[:at], "", *new, *gap, *body[after:]]
    if not rest:
        while body and not body[-1].strip():
            body = body[:-1]
    return "\n".join([*head, *body, *rest]) + "\n"


def settled(git, fork: str, target: str, tip: str) -> str | None:
    """The CHANGELOG a merge of the build's `tip` and the target's `target` leaves, `fork`
    being the merge-base's text, by the module docstring's steps; None when git's own
    merge stands: no version was dated on the target since the fork, the build adds and
    rewords no entry, or a text has no `## Unreleased` heading to read."""
    before = tags.read_changelog(fork)
    if all(one.date is None or before.dated(one.version) is not None
           for one in tags.read_changelog(target).headings):
        return None
    if any(_split(one) is None for one in (fork, target, tip)):
        return None
    gone, added, reworded = changes(git, _entries(fork), _entries(tip))
    found: dict[str, list[Entry]] = {}
    for one in _entries(target):
        found.setdefault(one.text, []).append(one)
    # The one place the target has an old entry at, given to one change of the build's.
    there = {text: places[0] for text, places in found.items() if len(places) == 1}
    moved = ({one.text for one in (*gone, *(old for old, _new in reworded))}
             & {one.text for one in (*added, *(new for _old, new in reworded))})
    # A rewording the target has no one place for is told as a new entry, so that none
    # stands under a version beside the target's own wording.
    kept, lifted = [], []
    for old, new in reworded:
        if not {old.text, new.text} & moved and old.text in there:
            kept.append((old, new, there.pop(old.text)))
            continue
        gone.append(old)
        (added if new.text in moved else lifted).append(new)
    # Moved up out of a version, an entry goes; moved anywhere else, it stays the target's.
    old_place, new_place = _unreleased(fork), _unreleased(tip)
    raised = (moved & {one.text for one in added if one.lines.start in new_place}
              & {one.text for one in gone if one.lines.start not in old_place})
    stays = moved - raised
    # The target's copies stand for as many as the build moved; any more it put in are new.
    more = []
    for text in stays:
        puts = [one for one in added if one.text == text]
        held = min(sum(one.text == text for one in gone), len(found.get(text, ())))
        above = [one for one in puts if one.lines.start in new_place]
        more += above[:max(0, len(puts) - held)]
    # One put in under a version is the build's own mistake, and git's to merge.
    added = [one for one in added if one.text in stays or one.lines.start in new_place]
    if not (gone or added or lifted or kept):
        return None
    # The same changes made in all three texts leave git only what else the build did.
    fork_left = _put(fork, [*_without(fork, gone),
                            *((old.lines, new.text.split("\n")) for old, new, _at in kept)])
    tip_left = _put(tip, _without(tip, [*added, *lifted]))
    out = [there.pop(one.text) for one in gone
           if one.text not in stays and one.text in there]
    merged = _put(target, [*_without(target, out),
                           *((at.lines, new.text.split("\n"))
                             for _old, new, at in kept)]) if out or kept else target
    if _filled(tip_left) != _filled(fork_left):
        merged = _merge(git, _DRIVERS["union"], merged, fork_left, tip_left)
    lifted += [one for one in added if one.text not in stays or one in more]
    if merged is None or not lifted:
        return merged
    return _with(merged, sorted(lifted, key=lambda one: one.lines.start))


def _filled(text: str) -> list[str]:
    """The lines of `text` that aren't blank."""
    return [line for line in text.splitlines() if line.strip()]


def settle(root: Path, target: str, tip: str) -> list[str]:
    """Settle every member's CHANGELOG in the checkout at `root`, where the merge of the
    commits `target` and `tip` is made and not committed: the paths written."""
    git = tags.repo_git(str(root))
    for rev in (target, tip):
        if git("cat-file", "-e", f"{rev}^{{commit}}").returncode != 0:
            raise SettleError(f"{rev} names no commit here")
    base = git("merge-base", target, tip)
    fork = base.stdout.decode("utf-8", "replace").strip()
    if base.returncode != 0 or not fork:
        raise SettleError(f"{target} and {tip} share no history here")
    try:
        members = tags.work_tree_workspace(str(root)).members.values()
        paths = sorted({member.file(CHANGELOG) for member in members})
        blobs = read_blobs(git, [f"{rev}:{path}" for path in paths
                                 for rev in (fork, target, tip)])
    except (tags.ReleaseError, ScanError) as exc:
        raise SettleError(f"the workspace can't be read: {exc}") from None
    conflicted = set(git("diff", "--name-only", "-z", "--diff-filter=U")
                     .stdout.decode("utf-8", "surrogateescape").split("\0"))
    written = []
    for path in paths:
        sides = [blobs[f"{rev}:{path}"] for rev in (fork, target, tip)]
        if None in sides or path in conflicted:
            continue
        file = root / path
        try:
            data = file.read_bytes()
            now = _lf(data)
            text = settled(git, *(_lf(one) for one in sides))
        except (OSError, UnicodeDecodeError):
            continue
        if text is None or text == now:
            continue
        out = text.encode("utf-8")
        if b"\r\n" in data:
            out = out.replace(b"\n", b"\r\n")
        _replace(file, out)
        written.append(path)
    return written


def _replace(file: Path, data: bytes) -> None:
    """Write `data` to `file` in one step, keeping its mode."""
    from moxi import files

    files.atomic_write(file, data, mode=file.stat().st_mode & 0o777)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="moxi-dev settle-changelogs",
        description="In a merge made and not committed yet, put the lines a build adds to "
                    "each package's CHANGELOG back under ## Unreleased where the target "
                    "has released since the build left it.")
    parser.add_argument("--target", metavar="REV", required=True,
                        help="the commit of the branch the build lands on")
    parser.add_argument("--tip", metavar="REV", required=True, help="the build's commit")
    args = parser.parse_args(argv)
    from .check import GitError, checkout_top

    try:
        written = settle(checkout_top(Path.cwd()), args.target, args.tip)
    except (GitError, SettleError) as exc:
        print(f"moxi-dev settle-changelogs: {exc}", file=sys.stderr)
        return 2
    for path in written:
        print(f"moxi-dev settle-changelogs: {path}: the build's lines stand under "
              "## Unreleased")
    return 0


if __name__ == "__main__":
    sys.exit(main())
