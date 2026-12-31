"""Telling a finished round's line in a conversation: the notice IDs, the store of offers
and told receipts, and the pick of the bullets one reply leads with.

**The notice.** Each ready round's line is one notice, under the round's notice ID
(`finished.notice_id`): the same ID for a line recorded before IDs were given, kept
when the round moves, and another for a new round that reuses a slug. The ID is a
public receipt reference, bound to no session or conversation.

**The store** (`store_path`, `told.json` beside the index in rounds' data directory).
One record per notice ID: the round's name, each offer with its time and `route`
(`ROUTES`), the text last offered, and once it is told, when, by which `route` and on
what evidence (`EVIDENCE`): the line shown in a visible reply (`VISIBLE`), the
assistant's acknowledgement of its ID (`ACKNOWLEDGED`), or a second handoff without
either (`SECOND`). The second handoff is a stopping rule, not proof that anyone saw
the line, and it is kept apart from the other two. The terminal, the connector and
hosted sessions share the store of one machine; separate stores share no receipts.
Every write is one locked update of the file (`moxi.files.update`), so a handoff and
the told transition it makes are one write, before that caller picks another list.
Two clients that pick together may both offer a line once: the second write counts
the second handoff and tells it. An acknowledgement is idempotent.

**What counts as an offer.** Only output handed over whole: the terminal's
`moxi rounds finished --offer` once its text is written, and a connector tool answer
whose last byte went out (`after_answer(True)`). A preview, a hint, a JSON read, a
failed write and a bullet cut before the output count nothing.

**The pick** (`choose`). At most `MOST` bullets, oldest current work first, and at
most one historical line ("Also available"): when both kinds wait, one place is kept
for the historical line. A told line is never picked again, whatever later work the
round does. A bullet that is unsafe (`fits`: a control character, over `BULLET_MOST`
characters, or what the caller's own check refuses) stays pending and does not stop
the others; a round whose log can't be read is not in the list at all.

**The bullet** (`bullet_text`). The round's line, read fresh for each offer, and the
action of its switches: an unanswered choice asks its question with the lead's pick
and says how to answer; an approved switch still off says who turns it on and how; a
step only the operator does gives that step; a switch chosen off says it stays off. A
read that fails never makes a switch read on. Several switches get short names and
point to `moxi rounds list --waiting` for each step, as a `how` naming a local path
does for its command.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from . import finished
from .errors import UnfencedTest

#: The store's file in rounds' data directory, beside the index.
STORE_FILE = "told.json"
#: The most bullets one list holds, and the most characters in one bullet.
MOST = 3
BULLET_MOST = 600
#: The ways a line is handed over: the terminal's `--offer`, the connector's tool, and
#: a hosted session's (`turns`) visible reply.
CLI = "cli"
CONNECTOR = "connector"
TURNS = "turns"
ROUTES = (CLI, CONNECTOR, TURNS)
#: What a told receipt rests on.
VISIBLE = "visible"
ACKNOWLEDGED = "acknowledged"
SECOND = "second-handoff"
EVIDENCE = (ACKNOWLEDGED, SECOND, VISIBLE)
#: How many handoffs without a receipt tell a line.
HANDOFFS = 2
#: What a notice ID looks like.
ID = re.compile(r"fin-[0-9a-f]{10}")
#: The words before a historical line, and the command that answers a switch.
ALSO = "Also available"
LIST_WAITING = "moxi rounds list --waiting"
#: What the agent is told with every list: record an answer given now, then say the line.
ANSWER_FIRST = ("If the operator answers one of these switches in this prompt, record "
                "that answer first (the connector's answer tool, or moxi rounds rule "
                "ROUND N<n>=on|off --record PTR), and say its question again only if it "
                "is still open.")


class StoreError(Exception):
    """The store can't be read or written: nothing is offered or told."""


def store_path(env=None) -> Path:
    """The store's file: `told.json` in rounds' data directory."""
    from . import paths
    return paths.data_dir(env) / STORE_FILE


# -- the store ---------------------------------------------------------------------------

def _parsed(raw: bytes | None) -> dict:
    if raw is None or not raw.strip():
        return {"notices": {}}
    try:
        found = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise StoreError(f"the told store doesn't read as JSON: {exc}") from exc
    if not isinstance(found, dict) or not isinstance(found.get("notices"), dict):
        raise StoreError("the told store holds no notices table")
    return found


def read(path: Path | None = None) -> dict:
    """The store's notices, `{id: record}`; empty for a missing file. Raises
    `StoreError` for a file that can't be read."""
    path = store_path() if path is None else Path(path)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise StoreError(f"the told store can't be read: {exc}") from exc
    return dict(_parsed(raw)["notices"])


def told_of(notices: Mapping, notice: str | None) -> dict | None:
    """The told receipt of `notice` in `notices`, or None while it is not told."""
    if notice is None:
        return None
    record = notices.get(notice)
    told = record.get("told") if isinstance(record, dict) else None
    return told if isinstance(told, dict) else None


def _update(path: Path | None, change: Callable[[dict], object]) -> object:
    """`change` the notices under the store's lock, in one write; its answer."""
    from moxi import files

    path = store_path() if path is None else Path(path)
    answer: list[object] = []

    def apply(raw: bytes | None) -> bytes:
        found = _parsed(raw)
        answer.append(change(found["notices"]))
        return (json.dumps(found, sort_keys=True, indent=1) + "\n").encode("utf-8")

    try:
        files.update(path, apply)
    except StoreError:
        raise
    except OSError as exc:
        raise StoreError(f"the told store can't be written: {exc}") from exc
    return answer[0]


def _record(notices: dict, notice: str, name: str) -> dict:
    record = notices.get(notice)
    if not isinstance(record, dict):
        record = {"round": name, "offers": [], "told": None}
        notices[notice] = record
    record["round"] = name
    if not isinstance(record.get("offers"), list):
        record["offers"] = []
    return record


@dataclass(frozen=True)
class Bullet:
    """One line of a list: the round's `notice` ID and `name`, the `text` shown, the
    sentence or description it says (`line`), and whether it is historical (`also`)."""

    notice: str
    name: str
    text: str
    line: str
    also: bool = False

    def data(self) -> dict:
        return {"notice": self.notice, "round": self.name, "text": self.text,
                "also": self.also}


def offered(bullets: Sequence[Bullet], route: str, *, at: str | None = None,
            path: Path | None = None) -> dict[str, str | None]:
    """Record that `bullets` were handed over whole by `route`, in one locked write: an
    offer each, and the told receipt `SECOND` for a line that now has `HANDOFFS`
    handoffs and no receipt. A line told already gets no offer. Returns each notice's
    told evidence after the write (None while pending). Raises `StoreError`."""
    from . import log

    if route not in ROUTES:
        raise ValueError(f"no such route: {route}")
    stamp = log.stamp() if at is None else at

    def change(notices: dict) -> dict[str, str | None]:
        after: dict[str, str | None] = {}
        for one in bullets:
            record = _record(notices, one.notice, one.name)
            told = record.get("told")
            if isinstance(told, dict):
                after[one.notice] = told.get("by")
                continue
            record["offers"].append({"at": stamp, "route": route})
            record["said"] = one.line
            if len(record["offers"]) >= HANDOFFS:
                record["told"] = {"at": stamp, "by": SECOND, "route": route}
                after[one.notice] = SECOND
            else:
                after[one.notice] = None
        return after

    return _update(path, change)  # type: ignore[return-value]


def acknowledged(known: Mapping[str, str], route: str, *, at: str | None = None,
                 path: Path | None = None) -> dict[str, str]:
    """Record each notice of `known` (`{id: round name}`) told by the acknowledgement
    of its ID through `route`; idempotent: a told line keeps its first receipt.
    Returns each notice's told evidence. Raises `StoreError`."""
    return _told(known, ACKNOWLEDGED, route, at=at, path=path)


def _told(known: Mapping[str, str], evidence: str, route: str, *, at: str | None,
          path: Path | None) -> dict[str, str]:
    from . import log

    stamp = log.stamp() if at is None else at

    def change(notices: dict) -> dict[str, str]:
        after = {}
        for notice, name in known.items():
            record = _record(notices, notice, name)
            told = record.get("told")
            if not isinstance(told, dict):
                told = {"at": stamp, "by": evidence, "route": route}
                record["told"] = told
            after[notice] = str(told.get("by"))
        return after

    return _update(path, change)  # type: ignore[return-value]


def _plain(text: str) -> str:
    return " ".join(str(text).casefold().split())


def seen(reply_text: str | None, route: str = TURNS, *, at: str | None = None,
         path: Path | None = None) -> tuple[str, ...]:
    """Record told by `VISIBLE` each offered, pending line whose sentence or notice ID
    the visible reply `reply_text` shows, in one locked write; the others keep their
    offers and their bound. Returns the notices told now; writes nothing when the
    reply shows none of them."""
    from . import log

    if not reply_text or not reply_text.strip():
        return ()
    shown = _plain(reply_text)

    def matches(notice: str, record: object) -> bool:
        if not isinstance(record, dict) or isinstance(record.get("told"), dict):
            return False
        if not record.get("offers"):
            return False
        said = _plain(record.get("said") or "")
        return notice in reply_text or bool(said and said in shown)

    if not any(matches(notice, record) for notice, record in read(path).items()):
        return ()
    stamp = log.stamp() if at is None else at

    def change(notices: dict) -> tuple[str, ...]:
        now = []
        for notice, record in notices.items():
            if matches(notice, record):
                record["told"] = {"at": stamp, "by": VISIBLE, "route": route}
                now.append(notice)
        return tuple(sorted(now))

    return _update(path, change)  # type: ignore[return-value]


# -- the terminal ------------------------------------------------------------------------

#: The rounds setting that turns automatic offers off; on as shipped.
SETTING = "finished.offers"


def offers_on(settings) -> bool:
    """Whether automatic offers are on in `settings` (rounds' own, loaded)."""
    try:
        return bool(settings[SETTING])
    except (KeyError, TypeError):
        return True


def with_told(found: finished.Listed, notices: Mapping, *, told: bool | None
              ) -> finished.Listed:
    """`found` with each line's told receipt from `notices`, kept to the pending lines
    (`told` False), the told ones (True), or all (None)."""
    from dataclasses import replace

    kept = []
    for one in found.lines:
        receipt = told_of(notices, one.notice)
        if told is not None and (receipt is not None) != told:
            continue
        kept.append(replace(one, told=receipt))
    return replace(found, lines=tuple(kept))


def offer(project: str | None = None, *, write: Callable[[str], None], by: str,
          route: str = CLI, settings=None, check: Callable[[str], str | None] | None = None,
          core=None) -> tuple[list[Bullet], dict[str, str | None]]:
    """Pick the pending lines of every project, or of `project`, hand their text to
    `write` whole, and only then record the handoff by `route`. Returns the bullets and
    each one's told evidence after the write. Nothing is recorded when `write` raises;
    raises `StoreError` for a store that can't be read or written."""
    notices = read()
    found = finished.listed(project, settings=settings, by=by)
    bullets = choose(found.lines, notices, check=check, core=core)
    write(as_text(bullets))
    if not bullets:
        return [], {}
    return bullets, offered(bullets, route)


def acknowledge(ids: Sequence[str], *, by: str, route: str = CLI, settings=None
                ) -> dict[str, str]:
    """Record told by acknowledgement each notice of `ids`, each the ID of a line ready
    now. Raises `BadArgument` naming an ID that is no such line, before anything is
    written."""
    from .errors import BadArgument

    found = finished.listed(None, settings=settings, by=by)
    known = {one.notice: one.name for one in found.lines if one.notice is not None}
    for one in ids:
        if not ID.fullmatch(one):
            raise BadArgument(f"{one} is no notice ID (fin- and 10 hex digits)",
                              "moxi rounds finished --json")
        if one not in known:
            raise BadArgument(f"{one} is the notice of no line ready now",
                              "moxi rounds finished --json")
    return acknowledged({one: known[one] for one in ids}, route)


# -- the hints ---------------------------------------------------------------------------

#: The connector tool that offers the lines, and the command a hosted session runs.
TOOL = "finished_rounds"
OFFER = "moxi rounds finished --offer"


def waiting(settings=None) -> int:
    """How many lines wait to be told, from the index and the store alone: the round
    logs are not brought up to date, nothing is written, and a project whose first use
    is not on record counts none. 0 when offers are off. Raises what the reads raise."""
    from . import index, listing
    from . import settings as own

    settings = own.load() if settings is None else settings
    if not offers_on(settings):
        return 0
    notices = read()
    homes, _unplaced, settings = listing._homes(None, settings, refresh=False)
    count = 0
    for home in homes:
        if not home.rounds_dir.is_dir():
            continue
        own_log = index.read(home.project, home.rounds_dir)
        held = finished.historical_of(own_log)
        if held is None:
            continue
        found = index.rounds(home.project, home.rounds_dir)
        lines, _asks, _left, _quiet = finished.of_summaries(own_log, found,
                                                             historical=held)
        count += sum(1 for one in lines
                     if one.notice is not None and told_of(notices, one.notice) is None)
    return count


def _rounds(count: int) -> str:
    return f"{count} finished round{'' if count == 1 else 's'}"


def hint(how: str, settings=None) -> str | None:
    """One line saying that lines wait and how to get them (`how`, the tool's call or
    the command), or None when none waits or they can't be counted. A hint offers
    nothing and records nothing."""
    try:
        count = waiting(settings)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a hint that can't be counted is left out
        return None
    if not count:
        return None
    return (f"{_rounds(count)} ready to use wait to be told to the operator: {how}, "
            "and lead the reply with its lines.")


# -- the bullets -------------------------------------------------------------------------

def _short(body: Mapping, switch_id: str) -> str:
    return str(body.get("key") or body.get("what") or switch_id)


def _local(how: str | None) -> bool:
    """Whether `how` names a local path: a folder separator, a home `~`, or a drive."""
    if not how:
        return True
    return bool(re.search(r"(^|\s)(~|/|\.\.?/)|\\|[A-Za-z]:[\\/]", how))


def _said(name: str, switch_id: str, body: Mapping, core=None) -> tuple[str, str]:
    """An open switch's action for the bullet, in full and short."""
    from . import switches

    what = _short(body, switch_id)
    one = switches.from_body(switch_id, body)
    try:
        owes = switches.obligation(one, core, due=bool(body.get("due", True)))
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a failed read says only what the log holds
        owes = None
    if one.answer == switches.OFF or (owes is not None
                                      and owes.what == switches.MARK_OWED):
        return f"{switch_id} {what} stays off, as you chose", f"{switch_id} {what}: off"
    if owes is None:
        return (f"{switch_id} {what} is still off; {LIST_WAITING} gives its step",
                f"{switch_id} {what}: still off")
    if owes.what == switches.ANSWER_OWED:
        return (f"{switch_id} {what} is off and waits for your answer, on or off "
                f"({switches.pick_said(body)}): answer it with the answer tool or "
                f"moxi rounds rule {name} {switch_id}=on|off",
                f"{switch_id} {what}: your answer, on or off")
    how = owes.how
    shown = (f"{LIST_WAITING} gives the exact command" if _local(how)
             else f"how: {how}")
    if owes.by == switches.OPERATOR:
        return (f"{switch_id} {what} is still off; your step ({shown})",
                f"{switch_id} {what}: your step")
    return (f"{switch_id} {what} is approved and still off; the {owes.by} turns it on "
            f"({shown})", f"{switch_id} {what}: the {owes.by}'s step")


def bullet_text(line: finished.Line, *, core=None) -> str:
    """The bullet of `line`: the round, its line, and its switches' action."""
    text = f"{line.name}: {line.text}"
    if line.also:
        text = f"{ALSO}: {text}"
    full: list[str] = []
    short: list[str] = []
    for switch_id, body in line.open:
        said, brief = _said(line.name, switch_id, body, core)
        full.append(said)
        short.append(brief)
    for one in line.off:
        switch_id = str(one.get("id") or "")
        what = _short(one, switch_id)
        full.append(f"{switch_id} {what} stays off, as you chose")
        short.append(f"{switch_id} {what}: off")
    if len(full) == 1:
        return f"{text} ({full[0]})"
    if full:
        return f"{text} (switches: {'; '.join(short)}; {LIST_WAITING} gives each step)"
    return text


def fits(text: str) -> bool:
    """Whether a bullet is safe to hand over: one line of printable text, at most
    `BULLET_MOST` characters."""
    return (0 < len(text) <= BULLET_MOST and text.isprintable())


def choose(lines: Iterable[finished.Line], notices: Mapping, *, most: int = MOST,
           check: Callable[[str], str | None] | None = None, core=None
           ) -> list[Bullet]:
    """The bullets of one list from the ready `lines` (oldest first, as `listed` gives
    them) and the store's `notices`: the pending lines only, at most `most`, current
    work first, at most one historical line, kept a place when both kinds wait.
    `check` takes a bullet's text and returns the text to hand over, or None for one
    that can't be (redacted, unsafe); such a bullet stays pending and the next is
    taken."""
    current: list[Bullet] = []
    also: list[Bullet] = []
    for one in lines:
        if one.notice is None or told_of(notices, one.notice) is not None:
            continue
        try:
            text = bullet_text(one, core=core)
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 -- one bullet that can't be made stays pending
            continue
        if not fits(text):
            continue
        if check is not None:
            text = check(text)
            if text is None or not fits(text):
                continue
        made = Bullet(notice=one.notice, name=one.name, text=text, line=one.text,
                      also=one.also)
        (also if one.also else current).append(made)
    if most <= 0:
        return []
    if also:
        return [*current[:most - 1], also[0]]
    return current[:most]


def as_text(bullets: Sequence[Bullet]) -> str:
    """The list as the agent gets it, ending in a line break: a bullet per line with its
    notice ID, then what to do with an answer given now. Empty for no bullets."""
    if not bullets:
        return ""
    out = ["Finished and ready to use (lead the reply with these lines):"]
    out += [f"- {one.text} [{one.notice}]" for one in bullets]
    out.append(ANSWER_FIRST)
    return "\n".join(out) + "\n"


__all__ = [
    # keep-sorted start
    "ACKNOWLEDGED",
    "ALSO",
    "ANSWER_FIRST",
    "BULLET_MOST",
    "Bullet",
    "CLI",
    "CONNECTOR",
    "EVIDENCE",
    "HANDOFFS",
    "ID",
    "LIST_WAITING",
    "MOST",
    "OFFER",
    "ROUTES",
    "SECOND",
    "SETTING",
    "STORE_FILE",
    "StoreError",
    "TOOL",
    "TURNS",
    "VISIBLE",
    "acknowledge",
    "acknowledged",
    "as_text",
    "bullet_text",
    "choose",
    "fits",
    "hint",
    "offer",
    "offered",
    "offers_on",
    "read",
    "seen",
    "store_path",
    "told_of",
    "waiting",
    "with_told",
    # keep-sorted end
]
