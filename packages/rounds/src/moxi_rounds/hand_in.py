"""The hand-in: what a build or fix pass says it did when it ends, and the count of the
files the build changed, recorded as one `build.handed_in` event.

**The block** is a hand-off file, or the last `## Hand-in` section of a build report.
Blank lines and a fence (```) are skipped. Its first line is `state: ...`, kept as
written (`done`, `left`, `blocked: <why>`). Then come key lines, each optional, in any
order and as often as needed: `left:` (work the brief asks for that was not done) and
`owed:` (work that is not the job's but must happen for the build to count). A key may
stand under a list mark, in bold or with a capital (`- **Owed:** ...`); only what
stands around the key is taken off, and the value is kept as typed. Each key line is
one item; the lines straight under it, with no blank line between, are its wrapped
text, and list items there are items of their own. A line that reads as a key of its
own (`proof: ...`) is no wrapped text unless it stands indented under its item, and
neither is a line of prose straight under an empty `owed:` (a sentence with no
backtick) or any unindented line straight under an empty `left:`: such a line ends the
item, and a key line after it is still read. Under a key with no value, its list may
follow a blank line. A value of `none` alone is nothing, and takes no wrapped
text: `none of the runs were made` is an item. A `files:` line is not the count: it is
kept as typed, in `files_typed`, and named. The key lines end at the first line that is
none of these; what follows is prose.

**The count** is read from git, never typed: every path the build's tip differs in
from its merge-base with the target (`Git.numstat`), less the paths the repo's
`generated_files.paths` globs match, less one-line edits (at most one line added and
one removed). A binary file is counted. `total` is the plain changed-path count. When
git can't be read, the count is None and `uncounted` says why. Nothing stops on it.

`parse(text)` gives the `Block`, or None when the text holds no `state:` line.
`owed_lines(record)` gives each item a record owes, a record written before items were
kept giving its one `owed` string.
`count(git, base, tip, globs)` gives the count. `hand_in(target, stage, file, ...)`
records one. `of_build(state, build)` gives a build's records, `newest(state, stage)`
the newest of the stage's current build, and `line(record)` the line `next` and `show`
print for it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from . import builds, drift, folders, levels, write
from . import settings as own
from .errors import BadArgument, NoLog, NoRound, Refused, RoundsError, Unmet
from .gitreads import Git, GitError

#: The event a hand-in appends.
HANDED_IN = "build.handed_in"

#: Where the block was read: a hand-off file, the report's `## Hand-in` section, or
#: nowhere (a pass that left none, recorded from its end alone).
HAND_OFF, REPORT, NONE = "hand-off", "report", "none"

#: The heading of a report's hand-in section.
HEADING = "## Hand-in"

#: The keys a block may hold after its state line.
KEYS = ("left", "owed", "files")

#: The words that read as nothing said.
_EMPTY = ("none", "")

_STAGE = re.compile(r"B[1-9][0-9]*")
_KEY = re.compile(r"([a-z]+):\s*(.*)\Z")
#: A list mark at a line's start: `-`, `*`, `+`, or a number and `.` or `)`.
_MARK = re.compile(r"(?:[-*+]|[0-9]+[.)])\s+")
#: A line that reads as a key of its own: a lower-case word, a colon, then a space or
#: nothing (`proof: 152 passed`).
_OTHER_KEY = re.compile(r"[a-z]+:(?:\s|\Z)")
#: A line of prose: a capital first, a sentence's end last, and no backtick.
_PROSE = re.compile(r"[A-Z][^`]*[.!?]\Z")
#: A key line after the state line: the key, bare or in bold (`**owed:**`,
#: `**owed**:`, `__owed:__`), any case, then its value.
_ITEM_KEY = re.compile(
    r"(?:(?P<b>\*\*|__)(?P<k1>[a-z]+)(?::(?P=b)|(?P=b):)|(?P<k2>[a-z]+):)\s*(?P<v>.*)\Z",
    re.IGNORECASE)


@dataclass(frozen=True)
class Block:
    """A hand-in block: its `state` as written, what it `left` and what is `owed` (each
    the text after its key, joined by `; ` for several lines, empty for `none`), the
    `files:` line as typed (`files_typed`, None for none), `where` it was read
    (`HAND_OFF` or `REPORT`), and each item owed on its own (`owed_lines`)."""

    state: str
    left: str = ""
    owed: str = ""
    files_typed: str | None = None
    where: str = HAND_OFF
    owed_lines: tuple[str, ...] = ()


@dataclass(frozen=True)
class HandedIn:
    """What `hand_in` did: the `record` (the event's fields, its envelope too once
    written) and whether it was `written` now, or was the one already on record for
    the job's run. `failed` pairs each after-append callback that raised with what it
    raised."""

    name: str
    record: dict
    written: bool
    failed: tuple = field(default=())


def _section(text: str) -> tuple[list[str], str]:
    """The lines of the last `## Hand-in` section, up to the next heading of its level
    or above, and `REPORT`; with no such section, every line and `HAND_OFF`."""
    lines = text.splitlines()
    starts = [n for n, one in enumerate(lines)
              if one.strip().lower() == HEADING.lower()]
    if not starts:
        return lines, HAND_OFF
    body = []
    for one in lines[starts[-1] + 1:]:
        stripped = one.lstrip()
        if stripped.startswith("#") and not stripped.startswith("###"):
            break
        body.append(one)
    return body, REPORT


def _key_line(line: str) -> tuple[str, str] | None:
    """The key of `KEYS` and the value a stripped `line` holds, its list mark and bold
    taken off and the key lower-cased; None for a line that is no key line."""
    marked = _MARK.match(line)
    found = _ITEM_KEY.match(line[marked.end():] if marked else line)
    if found is None:
        return None
    key = (found.group("k1") or found.group("k2")).lower()
    return (key, found.group("v").strip()) if key in KEYS else None


def _is_none(value: str) -> bool:
    return value.rstrip(".").strip().lower() in _EMPTY


def _items(lines: list[str]) -> dict[str, list[str]]:
    """Each key's items from the lines after the state line, as the module docstring
    reads them: `none` dropped from `left` and `owed`, `files` kept as typed."""
    kept: dict[str, list[str]] = {key: [] for key in KEYS}
    key = None          # the key the line before belongs to
    open_ = False       # whether a line straight under it continues it
    awaits = False      # an empty key whose list may follow a blank line
    indent = 0          # how far the line of the open item stands in
    for raw in lines:
        one = raw.strip()
        if not one or one.startswith("```"):
            open_ = False
            continue
        found = _key_line(one)
        if found is not None:
            key, value = found
            kept[key].append(value)
            open_ = not (key != "files" and value and _is_none(value))
            awaits = not value
            indent = len(raw) - len(raw.lstrip())
            continue
        marked = _MARK.match(one)
        if key is not None and marked and (open_ or awaits):
            item = one[marked.end():].strip()
            items = kept[key]
            if items and not items[-1]:
                items[-1] = item
            else:
                items.append(item)
            open_ = True
            indent = len(raw) - len(raw.lstrip())
            continue
        if open_ and len(raw) - len(raw.lstrip()) <= indent and (
                _OTHER_KEY.match(one) or not kept[key][-1] and (
                    key == "left" or key == "owed" and _PROSE.match(one))):
            open_ = awaits = False      # not its text; a key line after it still reads
            continue
        if key is not None and open_ and not one.startswith("#"):
            items = kept[key]
            items[-1] = f"{items[-1]} {one}".strip()
            awaits = False
            continue
        break
    return kept


def parse(text: str) -> Block | None:
    """The block `text` holds (see the module docstring), or None when its first line
    that is not blank or a fence is not a `state:` line with a value."""
    lines, where = _section(text)
    said = [n for n, one in enumerate(lines)
            if one.strip() and not one.strip().startswith("```")]
    first = _KEY.match(lines[said[0]].strip()) if said else None
    if first is None or first.group(1) != "state" or not first.group(2).strip():
        return None
    kept = _items(lines[said[0] + 1:])

    def items(key):
        return tuple(one for one in kept[key] if not _is_none(one))

    typed = kept["files"]
    owed = items("owed")
    return Block(state=first.group(2).strip(), left="; ".join(items("left")),
                 owed="; ".join(owed),
                 files_typed="; ".join(typed) if typed else None, where=where,
                 owed_lines=owed)


def owed_lines(record: Mapping) -> list[str]:
    """Each item a hand-in record owes: its `owed_lines`, or for a record written
    before they were kept, its `owed` as one item; none for nothing owed."""
    lines = record.get("owed_lines")
    if isinstance(lines, (list, tuple)):
        return [str(one) for one in lines if str(one).strip()]
    owed = str(record.get("owed") or "").strip()
    return [] if _is_none(owed) else [owed]


def count(git: Git, base: str, tip: str, globs: Iterable[str]) -> dict:
    """The files the build changed from `base` to `tip`: `count`, the paths left once
    the generated ones (`globs`) and the one-line edits are out; `generated` and
    `one_line`, how many of each were left out; `binary`, how many counted paths are
    binary files; and `total`, every changed path. Raises `GitError`."""
    globs = tuple(globs)
    stat = git.numstat(base, tip)
    generated = [path for path in stat if drift.is_shared(path, globs)]
    rest = {path: lines for path, lines in stat.items() if path not in set(generated)}
    one_line = [path for path, lines in rest.items()
                if lines is not None and lines[0] <= 1 and lines[1] <= 1]
    binary = sum(1 for lines in rest.values() if lines is None)
    return {"count": len(rest) - len(one_line), "generated": len(generated),
            "one_line": len(one_line), "binary": binary, "total": len(stat)}


def _counted(build: builds.Build, settings) -> dict:
    """The count of `build` at its branch's tip, with the `base` and `tip` read, or a
    None count and the reason it could not be read (`uncounted`)."""
    try:
        repo, root = folders.root(build.repo)
        git = Git(root)
        tip = git.branch(build.branch)
        if tip is None:
            return {"files": None, "base": None, "tip": None,
                    "uncounted": f"the branch {build.branch} is not in {root}"}
        target = git.branch(build.target)
        if target is None:
            return {"files": None, "base": None, "tip": tip,
                    "uncounted": f"the target {build.target} is not in {root}"}
        bases = git.merge_bases(tip, target)
        if not bases:
            return {"files": None, "base": None, "tip": tip,
                    "uncounted": f"{build.branch} and {build.target} have no merge-base"}
        base = bases[0]
        files = count(git, base, tip, drift.generated_globs(settings, repo))
    except (GitError, RoundsError, OSError) as exc:
        reason = getattr(exc, "reason", None) or str(exc) or type(exc).__name__
        return {"files": None, "base": None, "tip": None, "uncounted": reason}
    return {"files": files, "base": base, "tip": tip}


def of_build(state, build: builds.Build) -> list[dict]:
    """Every hand-in of `build`, oldest first: those of its stage after its commission
    and before the stage's next one."""
    later = [one.n for one in builds.builds(state)
             if one.stage == build.stage and one.n > build.n]
    end = min(later) if later else None
    return [event for event in state.history
            if event.get("type") == HANDED_IN and event.get("stage") == build.stage
            and event["n"] > build.n and (end is None or event["n"] < end)]


def after_build(state, stage: str) -> list[dict]:
    """Every hand-in of the stage's current build, oldest first."""
    build = builds.current(state, stage)
    return [] if build is None else of_build(state, build)


def newest(state, stage: str) -> dict | None:
    """The newest hand-in of the stage's current build, or None."""
    found = after_build(state, stage)
    return found[-1] if found else None


def _repeat(state, stage: str, job: str | None, run: int) -> dict | None:
    if job is None:
        return None
    for event in reversed(after_build(state, stage)):
        if event.get("job") == job and event.get("run", 1) == run:
            return event
    return None


def files_said(files: Mapping | None, declared: int | None = None) -> str:
    """The count in words: `9 files (14 changed, 3 generated, 2 one-line)`, with the
    design's count after it when `declared` is given."""
    if files is None:
        return "not counted"
    parts = [f"{files['total']} changed"]
    if files.get("generated"):
        parts.append(f"{files['generated']} generated")
    if files.get("one_line"):
        parts.append(f"{files['one_line']} one-line")
    if files.get("binary"):
        parts.append(f"{files['binary']} binary, counted")
    if declared is not None:
        parts.append(f"the design declares {declared}")
    noun = "file" if files["count"] == 1 else "files"
    return f"{files['count']} {noun} ({', '.join(parts)})"


def line(record: Mapping, declared: int | None = None) -> str:
    """The line `next` and `show` print for a hand-in record, after `hand-in: `. It
    names the one item owed, or how many when there are several: `owed_lines` gives
    each, for the lines under it."""
    count_ = (files_said(record.get("files"), declared) if record.get("files") is not None
              else f"not counted: {record.get('uncounted') or 'git was not read'}")
    owed = owed_lines(record)
    owes = (owed[0] if len(owed) == 1 else f"{len(owed)}, each below" if owed
            else "none")
    said = [str(record.get("state")), count_,
            f"left: {record.get('left') or 'none'}", f"owed: {owes}"]
    if record.get("files_typed") is not None:
        said.append(f"a typed files line was not read as the count: "
                    f"{record['files_typed']}")
    if record.get("block") == NONE:
        said.append("no block was left")
    return "; ".join(said)


def declared_files(state, stage: str) -> int | None:
    """The files the newest frozen design declares for `stage`, or None."""
    if not state.versions:
        return None
    for one in state.versions[-1].declared.get("stage") or ():
        if one.get("id") == stage:
            files = one.get("files")
            return files if isinstance(files, int) else None
    return None


def hand_in(target: str, stage: str, file: str | Path | None, *, by: str,
            job: str | None = None, run: int | None = None, settings=None,
            wait_s: float = write.WAIT_S, at: str | None = None,
            state: str | None = None) -> HandedIn:
    """Record the hand-in FILE holds for the open build of `stage` of the round
    `target`, with the count at the build's tip. A relative `file` not found from here
    is read in the round folder. With `state` and no `file`, the hand-in of a pass that
    wrote no block: that state, nothing left or owed, and `block` `NONE`. With `job`, a
    second hand-in for the same job and `run` (1 when left out) writes nothing and gives
    the first.

    Raises `BadArgument` for a name, stage or run that can't be used, `NoRound` for a
    round that can't be found, and `Refused` (exit 3) for a stage with no open build
    and a FILE that can't be read or holds no `state:` line."""
    if not isinstance(target, str) or "/" not in target:
        raise BadArgument(f"{target!r} is not a round",
                          "name the round of the build, as <project>/<slug>")
    if not isinstance(stage, str) or not _STAGE.fullmatch(stage):
        raise BadArgument(f"{stage!r} is not a stage", "name the stage as B<n>")
    if run is not None and job is None:
        raise BadArgument("--run is given with no --job", "name the job: --job ID")
    if run is not None and run < 1:
        raise BadArgument(f"--run {run} is no run", "runs are counted from 1")
    run_n = 1 if run is None else run
    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    path = Path(file) if file is not None else None
    if path is None:
        if not state:
            raise BadArgument("no hand-off file and no state", "name the hand-off file")
        block: Block | None = Block(state=state, where=NONE)
    else:
        if not path.is_absolute() and not path.exists():
            in_round = Path(home.rounds_dir) / slug / path
            if in_round.exists():
                path = in_round
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise Refused([Unmet(f"{path} can't be read: {exc.strerror or exc}",
                                 "name the hand-off file or the build report")]) from None
        block = parse(text)
    if block is None:
        raise Refused([Unmet(
            f"{path} holds no hand-in block: its first line (or the first line of its "
            f"last {HEADING} section) is not `state: ...`",
            f"start the hand-off with `state: done`, `state: left` or "
            f"`state: blocked: <why>`, or end the report with a {HEADING} section "
            "that does")])
    show = f"moxi rounds show {name}"

    def has_open_build(view):
        if levels.open_build(view.state, stage) is not None:
            return None
        return Unmet(f"{stage} of {name} has no open build, and a hand-in is of one",
                     show)

    def act(view):
        repeat = _repeat(view.state, stage, job, run_n)
        if repeat is not None:
            return repeat
        return _counted(levels.open_build(view.state, stage), settings)

    def event(view, result):
        if result.get("type") == HANDED_IN:
            return None
        fields = {"stage": stage, "state": block.state, "left": block.left,
                  "owed": block.owed, "owed_lines": list(block.owed_lines),
                  "files": result["files"],
                  "files_typed": block.files_typed, "block": block.where,
                  "base": result["base"], "tip": result["tip"],
                  "file": str(path.resolve()) if path is not None else None}
        if job is not None:
            fields.update(job=job, run=run_n)
        if result.get("uncounted") is not None:
            fields["uncounted"] = result["uncounted"]
        return write.Entry(HANDED_IN, fields)

    try:
        written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                               gates=[has_open_build], act=act, event=event,
                               wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    if written.events:
        return HandedIn(name, dict(written.events[0]), written=True,
                        failed=written.failed)
    return HandedIn(name, dict(written.result), written=False, failed=written.failed)


__all__ = ["Block", "HANDED_IN", "HAND_OFF", "HEADING", "HandedIn", "KEYS", "NONE",
           "REPORT", "after_build", "count", "declared_files", "files_said", "hand_in",
           "line", "newest", "of_build", "owed_lines", "parse"]
