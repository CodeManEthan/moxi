"""Facilitate mode: a switch the user turns on and off by asking an assistant app, and the
reminder every Moxi tool reply carries while it is on.

The switch is kept per grant and per label, in one file of its own:

    STATE/connector/facilitate/facilitate.json     the directory 0700, the file 0600

    {"on": ["<grant id>", ...],
     "labels": [{"label": "phone", "kind": "sign-in", "app": "claude", "identity": null}]}

`on` holds the id of each grant whose switch was turned on in it, sorted, no repeats.
`labels` holds the labels that are on, each with its kind, app and identity (an `Entry`),
sorted, no repeats. Every write carries `labels`, empty or not.

**The same sign-in.** A grant is the same as another when it has the same label, kind,
identity and, for a sign-in, app (`entry_for`). A grant with no label, and a sign-in with
no `app` on record, is the same as no other: it has no entry. A grant is on when its id is
in `on` or its entry is in `labels`, so a new sign-in with the label, app, identity and kind
of one that was on starts on.

A grant not on either list, a missing file and empty lists are all off. A file that
doesn't parse, or has a bad entry in either list, reads as all off: it is logged once per
change of the file, and the next switch call replaces it.

`Switches.turn` changes one grant's switch: under the file's lock it reads the file again,
brings it over first when it has no `labels` key (below), and then on adds the grant's id
and its entry; off removes both, and the id of every live grant with the same entry. Ids
that name no live grant are dropped. A label's entry goes only when it is turned off. The
whole file is written atomically (`moxi.files.update`). `Switches.view` keeps the parsed
file and reads it again when its mtime, size or inode changes, as the grants store's
reader does (`moxi_connector.grants.Store.view`); its own process's write resets that
stamp.

**The bring-over.** A file with no `labels` key is from before labels were kept, or was
written since by a connector that keeps none. `Switches.bring_over` (at the process's
start, and first in a switch call) gives each id in `on` whose grant the grants file still
keeps, live or revoked, its entry, when that grant is the last made of the kept grants with
that entry. The ids stay in `on`, so a connector that reads only `on` still reads them.

The connector serves the switch as its own tool, `facilitate` (`Facilitate.tool`), the way
it serves `startup`: no provider owns it. The connector can't check that the user asked
for the call; the tool's description is all that holds the app to the user's word. While
`tools.withheld` names `facilitate`, the switch reads as off for every grant: no reply
carries the reminder and the status row says off, and the file is kept as it is, so the
switch comes back as it was when the tool is served again.

The reminder's words are the setting `facilitate.reminder`, one text for every sign-in, read
at each reply (`Reminder.text`): its value scrubbed as every answer is
(`moxi_connector.scrub.scrub_text`), or the shipped `REMINDER` when that is empty or only
white space. A scrubbed value of more than `REMINDER_MAX_CHARS` characters is refused by the
config check (`moxi_connector.settings.check`); one written by hand gives the shipped text,
logged once per value. A setting that can't be read leaves the last text read.

**At the mint.** `label_refusal` is the check the process runs on a code or key's label
after the mint gate has passed (`moxi_connector.codes`): a label left out while a switch
could be lost, or one that differs only in case from a label that is on. `mint_lines` are
the lines `moxi connector code` and `key` print about what the label brings.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from . import grants
from .callbacks import own_identity
from .codes import clean_label
from .provider import Result, Tool
from .scrub import scrub_text

log = logging.getLogger("moxi.connector.facilitate")

MODULE = "connector"
#: The tool's name, and the provider name its call log rows carry.
TOOL_NAME = "facilitate"
OWNER = "connector"
#: The switch's directory under the module's state directory, and the file in it.
FACILITATE_DIR = "facilitate"
FACILITATE_FILE = "facilitate.json"

#: What every reply of a call under a grant whose switch is on carries, while the setting
#: `facilitate.reminder` gives no words of its own.
REMINDER = ("Facilitate mode is on: you are only passing words between the user and the "
            "agents. Give the user each agent's words as they are, and give the agents the "
            "user's words as they are. Don't add your own opinions unless the user asks "
            "for them.")
#: The setting whose words take the place of `REMINDER`, for every sign-in.
REMINDER_KEY = "facilitate.reminder"
#: The most characters the setting may hold, counted after the scrub. The text rides twice
#: on a reply, after the text and in the structured value.
REMINDER_MAX_CHARS = 800
DESCRIPTION = ("Turn facilitate mode on or off. Call this only when the user tells you to "
               "turn facilitate mode on or off. While it is on, you only carry words "
               "between the user and the agents, and every Moxi tool reply carries a "
               "reminder of how.")
ANNOTATIONS = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True,
               "openWorldHint": False}
INPUT_SCHEMA = {"type": "object", "properties": {"on": {"type": "boolean"}},
                "required": ["on"], "additionalProperties": False}
TURNED_ON = "Facilitate mode is on."
TURNED_OFF = "Facilitate mode is off."
#: The refusal a switch call answers when the file can't be written, and its sentence.
UNSAVED = "facilitate-unsaved"
UNSAVED_TEXT = "Facilitate mode couldn't be saved, so it is unchanged."
#: The status row's text while the process withholds the tool.
WITHHELD_OFF = "off (tools.withheld withholds it; its file is kept as it is)"


def facilitate_path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/connector/facilitate/facilitate.json`."""
    from moxi.paths import Layout

    return Layout(MODULE).state_dir(env) / FACILITATE_DIR / FACILITATE_FILE


class Entry(NamedTuple):
    """What makes two grants the same: a label, a kind, an app (None for a key) and an
    identity (or None)."""

    label: str
    kind: str
    app: str | None
    identity: str | None

    def as_json(self) -> dict[str, Any]:
        return {"label": self.label, "kind": self.kind, "app": self.app,
                "identity": self.identity}

    def shown(self) -> str:
        """`phone (claude)` for a sign-in, `phone (key)` for a key: printable only."""
        return f"{_printable(self.label)} ({_printable(self.app or grants.KEY)})"


def _order(entry: Entry) -> tuple[str, str, str, str]:
    return (entry.label, entry.kind, entry.app or "", entry.identity or "")


def entry_for(label: Any, kind: Any, app: Any, identity: Any) -> Entry | None:
    """The entry of a grant with these parts, or None for a grant that is the same as no
    other: no label (after `codes.clean_label`), or a sign-in with no app on record. A
    key's app isn't compared."""
    label = clean_label(label)
    if label is None:
        return None
    kind = grants.KEY if kind == grants.KEY else grants.SIGN_IN
    if kind == grants.KEY:
        app = None
    elif not isinstance(app, str) or not app:
        return None
    identity = identity if isinstance(identity, str) and identity else None
    return Entry(label, kind, app, identity)


def entry_of(record: Mapping[str, Any]) -> Entry | None:
    """The entry of a grant as the grants file keeps it, or as `grants.listing` shows it."""
    return entry_for(record.get("label"), grants.kind_of(record), record.get("app"),
                     grants.identity_of(record))


def _entry_from_json(item: Any) -> Entry | None:
    if not isinstance(item, dict) or set(item) != {"label", "kind", "app", "identity"}:
        return None
    if not isinstance(item["label"], str) or clean_label(item["label"]) != item["label"]:
        return None
    if item["kind"] not in (grants.SIGN_IN, grants.KEY):
        return None
    for name in ("app", "identity"):
        if item[name] is not None and (not isinstance(item[name], str) or not item[name]):
            return None
    if (item["kind"] == grants.KEY) != (item["app"] is None):
        return None
    return Entry(item["label"], item["kind"], item["app"], item["identity"])


@dataclass(frozen=True)
class Stored:
    """The file's two lists, and whether it has no `labels` key yet."""

    on: frozenset[str] = frozenset()
    labels: frozenset[Entry] = frozenset()
    needs_bring_over: bool = False


def parse(raw: bytes | None) -> Stored:
    """The file's bytes as the grant ids and the entries that are on; None (no file) is
    none. Raises `ValueError` for a file that isn't the switch file."""
    if raw is None:
        return Stored()
    data = json.loads(raw)
    found = data.get("on") if isinstance(data, dict) else None
    if not isinstance(found, list) or not all(isinstance(g, str) and g for g in found):
        raise ValueError("the facilitate file doesn't hold a list of grant ids")
    if "labels" not in data:
        return Stored(frozenset(found), needs_bring_over=True)
    listed = data["labels"]
    entries = [_entry_from_json(item) for item in listed] if isinstance(listed, list) \
        else [None]
    if any(entry is None for entry in entries):
        raise ValueError("the facilitate file's labels aren't a list of entries")
    return Stored(frozenset(found), frozenset(e for e in entries if e is not None))


def dump(on: Collection[str], labels: Collection[Entry] = ()) -> bytes:
    """The file's bytes: both lists sorted, `labels` always written."""
    return (json.dumps({"on": sorted(set(on)),
                        "labels": [e.as_json() for e in sorted(set(labels), key=_order)]},
                       indent=1) + "\n").encode("utf-8")


def brought_over(on: Collection[str], kept: Mapping[str, Mapping[str, Any]]
                 ) -> frozenset[Entry]:
    """The entries a file with no `labels` key gets: the entry of each id in `on` whose
    grant `kept` (every grant the grants file keeps, by id) holds, when that grant is the
    last made of the kept grants with that entry."""
    newest: dict[Entry, tuple[float, str]] = {}
    for gid, record in kept.items():
        entry = entry_of(record)
        if entry is None:
            continue
        made = record.get("made")
        mark = (float(made) if isinstance(made, (int, float)) else 0.0, gid)
        if entry not in newest or mark > newest[entry]:
            newest[entry] = mark
    return frozenset(entry for entry, (_, gid) in newest.items() if gid in on)


@dataclass(frozen=True)
class View:
    """The file as last read: the grant ids and the entries that are on, whether it read,
    and whether it has no `labels` key yet."""

    on: frozenset[str]
    labels: frozenset[Entry] = frozenset()
    readable: bool = True
    needs_bring_over: bool = False


class Switches:
    """The switch file, for the process and the command line alike."""

    def __init__(self, path: str | os.PathLike | None = None):
        self._path = Path(path) if path is not None else None
        self._lock = threading.Lock()
        self._view = View(frozenset())
        self._stamp: tuple[int, int, int] | None = None

    @property
    def path(self) -> Path:
        return self._path if self._path is not None else facilitate_path()

    def view(self) -> View:
        """The file as it is now, read again when its stamp changed since the last read.
        A file that doesn't read reads as all off, logged once per change of the file."""
        path = self.path
        try:
            st = os.stat(path)
            stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
        except FileNotFoundError:
            stamp = (0, 0, 0)
        except OSError as exc:
            log.error("the facilitate file can't be read, so facilitate mode is off: %s",
                      exc)
            return View(frozenset(), readable=False)
        with self._lock:
            if stamp == self._stamp:
                return self._view
            try:
                stored = parse(path.read_bytes()) if stamp != (0, 0, 0) else Stored()
                found = View(stored.on, stored.labels,
                             needs_bring_over=stored.needs_bring_over)
            except FileNotFoundError:
                found = View(frozenset())
            except (OSError, ValueError) as exc:
                log.error("the facilitate file can't be read, so facilitate mode is off "
                          "for every sign-in: %s", exc)
                found = View(frozenset(), readable=False)
            self._view, self._stamp = found, stamp
            return found

    def is_on(self, grant_id: str | None, *, entry: Entry | None = None) -> bool:
        """Whether the switch of grant `grant_id`, whose entry is `entry`, is on: its id or
        its entry is listed. One stat while the file is as last read."""
        view = self.view()
        return ((grant_id is not None and grant_id in view.on)
                or (entry is not None and entry in view.labels))

    def turn(self, grant_id: str, *, on: bool, entry: Entry | None = None,
             live: Mapping[str, Mapping[str, Any]] | None = None,
             kept: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Set grant `grant_id`'s switch, and its entry's, under the file's lock. `live` is
        the live grants by id: off also removes the id of each with the same entry, and
        every other id it doesn't name is dropped; None drops none. A file with no `labels`
        key is brought over first from `kept` (every grant the grants file keeps; `live`
        when None). A file that doesn't read is replaced. Raises `OSError` when the file
        can't be written."""
        from moxi import files

        def apply(raw: bytes | None) -> bytes:
            try:
                stored = parse(raw)
            except ValueError:
                stored = Stored()
            ids, labels = set(stored.on), set(stored.labels)
            source = kept if kept is not None else live
            if stored.needs_bring_over and source is not None:
                labels |= brought_over(stored.on, source)
            ids.discard(grant_id)
            if entry is not None:
                labels.discard(entry)
            if live is not None:
                if not on and entry is not None:
                    ids -= {gid for gid, record in live.items() if entry_of(record) == entry}
                ids &= set(live)
            if on:
                ids.add(grant_id)
                if entry is not None:
                    labels.add(entry)
            return dump(ids, labels)

        path = self.path
        files.private_dir(path.parent)
        files.update(path, apply)
        with self._lock:
            self._stamp = None

    def bring_over(self, kept: Mapping[str, Mapping[str, Any]]) -> bool:
        """Bring a file with no `labels` key over, under its lock, from `kept` (every grant
        the grants file keeps, by id): True when it wrote. A missing file, one that doesn't
        read and one that has the key are left as they are. Raises `OSError` when the file
        can't be written."""
        from moxi import files

        view = self.view()
        if not view.readable or not view.needs_bring_over:
            return False

        def apply(raw: bytes | None) -> bytes:
            try:
                stored = parse(raw)
            except ValueError:
                stored = None
            if raw is None or stored is None or not stored.needs_bring_over:
                return raw if raw is not None else dump(())
            return dump(stored.on, brought_over(stored.on, kept))

        path = self.path
        files.private_dir(path.parent)
        files.update(path, apply)
        with self._lock:
            self._stamp = None
        return True


def own_reminder(value: object) -> str | None:
    """The setting `facilitate.reminder`'s value `value` as the scrubbed words a reply
    carries, or None when it gives none of its own: empty, only white space, or not a
    string."""
    if not isinstance(value, str):
        return None
    text = scrub_text(value)
    return text if text.strip() else None


def reminder_problem(value: object) -> str | None:
    """Why the setting's value `value` can't be used, or None when it can."""
    text = own_reminder(value)
    if text is None or len(text) <= REMINDER_MAX_CHARS:
        return None
    return (f"holds {len(text):,} characters after the scrub, more than "
            f"{REMINDER_MAX_CHARS:,}")


def reminder_text(value: object) -> str:
    """The words a reply carries for the setting's value `value`: its own scrubbed words,
    else `REMINDER`, which is also what a value too long gives."""
    text = own_reminder(value)
    if text is None or len(text) > REMINDER_MAX_CHARS:
        return REMINDER
    return text


def _read_nothing() -> object:
    return ""


class Reminder:
    """The reminder's words for the running process. `read` gives the setting's value now
    (the process's live config reader); the default reads no setting, so the words are
    `REMINDER`."""

    def __init__(self, read: Callable[[], object] = _read_nothing):
        self._read = read
        self._last: object = ""
        self._unread = False
        self._logged: object = None

    def text(self) -> str:
        """The words for the next reply, read now. Never raises: a read that fails leaves
        the last value read. A value too long gives `REMINDER`, logged once per value."""
        try:
            value = self._read()
        except Exception as exc:  # noqa: BLE001 - a reply never fails for its reminder
            if not self._unread:
                log.error("facilitate.reminder can't be read, so the last words read stay: "
                          "%s", exc)
                self._unread = True
            value = self._last
        else:
            self._unread = False
            self._last = value
        problem = reminder_problem(value)
        if problem is None:
            self._logged = None
        elif value != self._logged:
            self._logged = value
            log.warning("facilitate.reminder %s, so replies carry the shipped reminder",
                        problem)
        return reminder_text(value)


def _printable(text: Any) -> str:
    return "".join(ch for ch in str(text) if ch.isprintable())


#: How the levels of the status row's parts rank; the row takes the worst.
_RANK = {"ok": 0, "off": 1, "warn": 2, "fail": 3}


def joined(parts: Iterable[tuple[str, str]]) -> tuple[str, str]:
    """The status row from its parts, each a level and a text: the worst level, and the
    texts in order joined by "; "."""
    parts = list(parts)
    level = max((lvl for lvl, _ in parts), key=lambda lvl: _RANK.get(lvl, 0), default="ok")
    return level, "; ".join(text for _, text in parts)


def switch_part(view: View, grant_rows: Iterable[Mapping[str, Any]], *,
                withheld: bool = False) -> tuple[str, str]:
    """The status row's first part, the switch: `off` or `on for <n> sign-in(s): <label>,
    ...` naming the live grants that are on by id or by entry (a grant with no label by its
    id), then `kept on for the label <entry>, which no live sign-in has` for each entry no
    live grant has, all `ok`; a `warn` while the file doesn't read; off while the process
    withholds the tool (`withheld`), whatever the file holds."""
    if withheld:
        return "ok", WITHHELD_OFF
    if not view.readable:
        return "warn", ("the facilitate file doesn't read, so facilitate mode is off for "
                        "every sign-in until the next switch call replaces it")
    live = [row for row in grant_rows if row.get("state") == "live"]
    on = [row for row in live
          if row.get("id") in view.on or entry_of(row) in view.labels]
    if on:
        names = ", ".join(_printable(row.get("label") or row["id"]) for row in on)
        text = f"on for {len(on)} sign-in{'' if len(on) == 1 else 's'}: {names}"
    else:
        text = "off"
    held = {entry_of(row) for row in live}
    for entry in sorted(view.labels - held, key=_order):
        text += (f"; kept on for the label {entry.shown()}, which no live "
                 f"{'key' if entry.kind == grants.KEY else 'sign-in'} has")
    return "ok", text


def _reminder_part(value: object) -> tuple[str, str] | None:
    text = own_reminder(value)
    if text is None:
        return None
    problem = reminder_problem(value)
    if problem is not None:
        return "warn", (f"facilitate.reminder {problem}, so replies carry the shipped "
                        "reminder")
    count = len(text)
    return "ok", f"the reminder is your own ({count} character{'' if count == 1 else 's'})"


def status_row(view: View, grant_rows: Iterable[Mapping[str, Any]], *,
               withheld: bool = False, reminder: object = "") -> tuple[str, str]:
    """The `facilitate` row of `moxi connector status`, as its level and text: its parts in
    order, at the worst of their levels (`joined`). `grant_rows` are the grants file's rows
    (`moxi_connector.grants.listing`).

    1. The switch (`switch_part`).
    2. The reminder, while the setting's value `reminder` gives words of its own: `the
       reminder is your own (<n> characters)`, or a `warn` when it is too long and replies
       carry the shipped text. With no words of its own there is no second part.
    """
    parts = [switch_part(view, grant_rows, withheld=withheld)]
    reminder_part = _reminder_part(reminder)
    if reminder_part is not None:
        parts.append(reminder_part)
    return joined(parts)


# -- the label at the mint ---------------------------------------------------------------------

#: The refusal's words for a missing label while labels of that kind are on.
NAME_IT = ("Name this {what} with --label: {names} already {has} {its} own settings. Use "
           "{that} if {again}, or a new label if it isn't.")
#: The refusal's words for each live sign-in that is on by its id alone.
ON_BY_ID = ("Facilitate mode is on for sign-in {gid} ({label}, made {made}, last used "
            "{used}), and a new sign-in can't take that up. If this one replaces it, turn "
            "facilitate mode on once more after signing in; from then on the label keeps "
            "it. If this is another app, any new label will do. Once {gid} is no longer "
            "used, moxi connector revoke {gid} ends this requirement.")
NAME_IT_FIRST = "Name this sign-in with --label."
#: The refusal's words for a label that differs only in case from one that is on.
CASE_ONLY = ("Did you mean {near}? Labels are compared exactly. For a separate {what}, "
             "choose a label that differs in more than case.")
#: What the verb adds for a code or key without a label.
NO_LABEL = ("This {what} has no label, so facilitate mode starts off and a later {what} "
            "can't take it up. --label gives it one.")


def _when(at: Any) -> str:
    from moxi import times

    return times.moment(at) if isinstance(at, (int, float)) and at else "never"


def _live(records: Mapping[str, Mapping[str, Any]], now: float, days: int
          ) -> list[tuple[str, Mapping[str, Any]]]:
    """The live grants of `records`, newest first."""
    found = [(gid, rec) for gid, rec in records.items() if grants.is_live(rec, now, days)]
    found.sort(key=lambda pair: pair[1].get("made") or 0, reverse=True)
    return found


def label_refusal(view: View, records: Mapping[str, Mapping[str, Any]], *,
                  label: str | None, kind: str, now: float, days: int) -> str | None:
    """Why a mint of `kind` with `label` is refused, or None. `records` is every grant the
    grants file keeps, by id. A code with no label is refused while a sign-in's entry is on
    or a live sign-in is on by its id alone (no entry of its own on); a key with no label
    only while a key's entry is on. A label that differs only in case from a label of that
    kind that is on is refused, unless it is itself on."""
    what = "key" if kind == grants.KEY else "sign-in"
    label = clean_label(label)
    on_labels = sorted({e.label for e in view.labels if e.kind == kind})
    if label is not None:
        if label in on_labels:
            return None
        near = [name for name in on_labels if name.casefold() == label.casefold()]
        return CASE_ONLY.format(near=_printable(near[0]), what=what) if near else None
    lines = []
    if on_labels:
        many = len(on_labels) > 1
        lines.append(NAME_IT.format(
            what=what, names=" and ".join(_printable(n) for n in on_labels),
            has="have" if many else "has", its="their" if many else "its",
            that="one of those labels" if many else "that label",
            again=("this is the same app signing in again" if kind != grants.KEY
                   else "this key replaces one of them" if many
                   else "this key replaces that one")))
    if kind != grants.KEY:
        for gid, rec in _live(records, now, days):
            if (grants.kind_of(rec) == grants.SIGN_IN and gid in view.on
                    and entry_of(rec) not in view.labels):
                if not lines:
                    lines.append(NAME_IT_FIRST)
                shown = clean_label(rec.get("label"))
                lines.append(ON_BY_ID.format(
                    gid=gid, label=_printable(shown) if shown else "no label",
                    made=_when(rec.get("made")), used=_when(rec.get("used"))))
    return "\n".join(lines) if lines else None


#: The lines the verb prints about what the label brings.
ON_FOR_SIGN_IN = ("Facilitate mode is on for the label {label} ({app}). A sign-in of that "
                  "app with this label starts with it on.")
ON_FOR_KEY = "Facilitate mode is on for the label {label}. This key starts with it on."
ON_ELSEWHERE = ("Facilitate mode is on for the label {label} under another identity, so "
                "this {what} starts off.")
ON_NO_APP = ("Facilitate mode was on for the label {label}, but the app wasn't recorded, so "
             "this sign-in starts off: turn it on once more.")
SHARED_SIGN_IN = ("A live sign-in already has the label {label} ({app}, made {made}, last "
                  "used {used}). A new one through the same app shares its switch. If this "
                  "is another account or another entry, use another label.")
SHARED_KEY = ("A live key already has the label {label} (made {made}, last used {used}). A "
              "new key with it shares its switch. If this is another app, use another "
              "label.")


def mint_lines(view: View, records: Mapping[str, Mapping[str, Any]], *, label: str | None,
               kind: str, identity: str | None, now: float, days: int) -> list[str]:
    """What `moxi connector code` (or `key`, `kind` "key") prints after the code about its
    label: whether the new sign-in starts on, judged by label, kind and identity (a code
    that names no `identity` stands for each app's own, `callbacks.own_identity`), and
    each live grant of that kind and identity, its app on record, that has the label."""
    what = "key" if kind == grants.KEY else "sign-in"
    label = clean_label(label)
    if label is None:
        return [NO_LABEL.format(what=what)]

    def stands(found_identity: str | None, app: str | None) -> bool:
        if identity is not None:
            return found_identity == identity
        return kind != grants.KEY and found_identity == own_identity(app)

    shown = _printable(label)
    lines = []
    same = sorted((e for e in view.labels if e.label == label and e.kind == kind), key=_order)
    mine = [e for e in same if stands(e.identity, e.app)]
    live = _live(records, now, days)
    if mine:
        lines.extend(ON_FOR_KEY.format(label=shown) if kind == grants.KEY
                     else ON_FOR_SIGN_IN.format(label=shown, app=_printable(e.app))
                     for e in mine)
    elif same:
        lines.append(ON_ELSEWHERE.format(label=shown, what=what))
    elif kind != grants.KEY and any(
            grants.kind_of(rec) == grants.SIGN_IN and gid in view.on
            and clean_label(rec.get("label")) == label and entry_of(rec) is None
            for gid, rec in live):
        lines.append(ON_NO_APP.format(label=shown))
    for _gid, rec in live:
        entry = entry_of(rec)
        if entry is None or entry.label != label or entry.kind != kind:
            continue
        if not stands(entry.identity, entry.app):
            continue
        made, used = _when(rec.get("made")), _when(rec.get("used"))
        lines.append(SHARED_KEY.format(label=shown, made=made, used=used)
                     if kind == grants.KEY else
                     SHARED_SIGN_IN.format(label=shown, app=_printable(entry.app),
                                           made=made, used=used))
    return lines


def _no_grants() -> Mapping[str, Mapping[str, Any]] | None:
    return None


class Facilitate:
    """The connector's own tool over the switch file. `live` gives the live grants by id,
    and `kept` every grant the grants file keeps, by id; each gives None when the process
    keeps no grants store (no id is dropped then, and nothing is brought over)."""

    def __init__(self, switches: Switches | None = None, *,
                 live: Callable[[], Mapping[str, Mapping[str, Any]] | None] = _no_grants,
                 kept: Callable[[], Mapping[str, Mapping[str, Any]] | None] = _no_grants):
        self.switches = switches if switches is not None else Switches()
        self.live = live
        self.kept = kept

    @property
    def tool(self) -> Tool:
        return Tool(TOOL_NAME, DESCRIPTION, INPUT_SCHEMA, self.call, annotations=ANNOTATIONS)

    def bring_over(self) -> None:
        """Bring the switch file over once, from the grants file: what the process does at
        its start, before it serves. A failure is logged, and the next start tries again;
        the ids in the file still read as on."""
        try:
            kept = self.kept()
            if kept is not None and self.switches.bring_over(kept):
                log.info("the facilitate file now keeps the labels that are on")
        except (OSError, ValueError) as exc:
            log.error("the facilitate file couldn't be brought over to keep labels; the "
                      "next start tries again: %s", exc)

    def _turn(self, grant_id: str, *, on: bool) -> None:
        live = self.live()
        record = live.get(grant_id) if live is not None else None
        self.switches.turn(grant_id, on=on,
                           entry=entry_of(record) if record is not None else None,
                           live=live, kept=self.kept())

    async def call(self, args: Mapping[str, Any], ctx) -> Result:
        on = bool(args["on"])
        grant_id = ctx.grant_id
        if grant_id is None:
            return Result.refused(UNSAVED, UNSAVED_TEXT)
        try:
            await asyncio.get_running_loop().run_in_executor(
                None, lambda: self._turn(grant_id, on=on))
        except (OSError, ValueError) as exc:
            log.error("facilitate mode couldn't be saved: %s", exc)
            return Result.refused(UNSAVED, UNSAVED_TEXT)
        return Result(TURNED_ON if on else TURNED_OFF)


__all__ = ["ANNOTATIONS", "CASE_ONLY", "DESCRIPTION", "Entry", "FACILITATE_DIR",
           "FACILITATE_FILE", "Facilitate", "INPUT_SCHEMA", "NO_LABEL", "OWNER", "REMINDER",
           "REMINDER_KEY", "REMINDER_MAX_CHARS", "Reminder", "Stored", "Switches",
           "TOOL_NAME", "TURNED_OFF", "TURNED_ON", "UNSAVED", "UNSAVED_TEXT", "View",
           "brought_over", "entry_for", "entry_of", "facilitate_path", "joined",
           "label_refusal", "mint_lines", "own_reminder", "parse", "reminder_problem",
           "reminder_text", "status_row", "switch_part"]
