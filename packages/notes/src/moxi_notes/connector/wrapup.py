"""`wrap_up`: a Claude app files a short summary of a chat into the user's notes, when the
user asks.

The summary is lists of short items (what was decided, what was done, what is still open,
the follow-ups), never a transcript. It becomes one note in the `chats` folder under
notes' base folder (`chats`), named for the time the call began and its title. Unlike the
read tools, this tool writes, so its hints say it isn't read-only and a Claude app asks
before calling it unless the user set it to always allow.

* **Bounds.** `request` (the user's words asking for it) and `title` are required; four
  lists of at most 12 items of at most 300 characters, at least one item in all;
  `projects` up to 5 keys; `notes` up to 1,000 characters; the whole input at most 8,000
  characters (`bad-input`, `empty`).
* **Redacted before it is written.** Every string goes through `moxi_secrets.chat_redact`
  (`redaction-off` when a chat set can't run, `unscanned` when a field couldn't be
  scanned). Each one-line field has its line breaks turned to spaces first, so no field
  can add a header key, a heading or a list item; header values are quoted where YAML
  would read them otherwise.
* **No name is taken twice.** The note is written whole to a hidden temporary file, then
  put in place with `os.link`, which fails on a taken name on every OS, and the next
  suffix is tried; where the file system makes no links, it is renamed to a name found
  free (`_put`). One lock holds the same-call check, the cap, the name choice and the
  write.
* **Once per call.** A wrap-up of the last 15 minutes with the same digest is answered
  with its path, and nothing is written. Six wrap-ups in the last hour refuse `too-many`.
  Both count only files that check out (`chats.check`), so a file merely named like a
  wrap-up neither blocks a filing nor stands in for one.
* **A deadline.** The file is put in place only before 15 seconds from the call's start
  (`WRAP_UP_WRITE_S`), 5 seconds before the provider's `Limit` ends the call; past it,
  nothing is written and the answer is `too-late`.
"""

from __future__ import annotations

import os
import re
import secrets as _random
import threading
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from .. import frontmatter as _fm
from .. import settings as _settings
from . import chats, pathrules
from .pathrules import RedactionOff, Refused

NAME = "wrap_up"
#: The four lists, in the note's order, with each one's heading.
LISTS = (("decided", "Decided"), ("done", "Done"), ("open", "Open"),
         ("follow_ups", "Follow-ups"))
#: The input's bounds.
REQUEST_CHARS = 300
TITLE_CHARS = 120
LIST_ITEMS = 12
ITEM_CHARS = 300
WHO_CHARS = 64
PROJECTS_MAX = 5
PROJECT_CHARS = 64
NOTES_CHARS = 1_000
INPUT_CHARS = 8_000
#: A slug's longest length, and the slug when the title leaves none.
SLUG_CHARS = 48
SLUG_EMPTY = "chat"
#: Seconds from the call's start after which nothing is put in place.
WRAP_UP_WRITE_S = 15.0
#: Wrap-ups the last hour may hold before a call is refused `too-many`.
WRAP_UPS_PER_HOUR = 6
#: Minutes within which a call with the same digest answers the earlier file.
SAME_CALL_MINUTES = 15
#: The most files the same-call check and the cap open, newest first by name.
RECENT_OPENED_MAX = 40
#: The header's `filed_by` when the call came through no named sign-in.
FILED_BY_DEFAULT = "connector"

DESCRIPTION = (
    "File a summary of this chat into the user's notes. Call this only when the user asks "
    "you to wrap up or to file a summary, never on your own. Give short items, not a "
    "transcript: what was decided, what was done, what is still open, and the "
    "follow-ups. Put the user's own words asking for it in request.")
TITLE = "File a wrap-up"
ANNOTATIONS = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False,
               "openWorldHint": False}

TEXTS = {
    "empty": ("Nothing to file: give at least one item in decided, done, open or "
              "follow_ups."),
    "redaction-off": ("Secrets can't be checked right now, so nothing was filed. moxi "
                      "doctor connector says why."),
    "unscanned": ("Secrets couldn't check part of the summary in time, so nothing was "
                  "filed. Try again in a moment."),
    "no-root": ("The notes folder isn't there, so nothing was filed. moxi doctor "
                "connector says why."),
    "too-many": (f"{WRAP_UPS_PER_HOUR} wrap-ups were filed in the last hour, so this one "
                 f"wasn't. Try again later."),
    "too-late": ("Filing the wrap-up took too long, so nothing was filed. Calling again "
                 "files it once."),
    "write-failed": "The wrap-up couldn't be written: {why}. Nothing was filed.",
}
#: What a call ended by the provider's `Limit` answers, refused `timeout`.
TIMEOUT = ("Filing the wrap-up took too long. It was most likely not filed; calling again "
           "files it once.")

_LINE_BREAKS = re.compile(r"\r\n|[\r\n\u2028\u2029\x85\x0b\x0c]")
_NOT_SLUG = re.compile(r"[^a-z0-9]+")


def _string(maximum: int, *, minimum: int = 1, description: str | None = None) -> dict:
    out: dict = {"type": "string", "minLength": minimum, "maxLength": maximum}
    if description:
        out["description"] = description
    return out


def _items(description: str) -> dict:
    return {"type": "array", "maxItems": LIST_ITEMS, "items": _string(ITEM_CHARS),
            "default": [], "description": description}


def input_schema() -> dict:
    """The tool's input schema."""
    return {"type": "object", "properties": {
        "request": _string(REQUEST_CHARS, description="the user's own words asking for "
                                                      "the wrap-up"),
        "title": _string(TITLE_CHARS, description="what the chat was about, in a line"),
        "decided": _items("what the user decided"),
        "done": _items("what was done in the chat: things sent, made, started, changed"),
        "open": _items("what is still open: questions not answered, things not settled"),
        "follow_ups": {"type": "array", "maxItems": LIST_ITEMS, "default": [],
                       "description": "what someone should do next",
                       "items": {"type": "object", "properties": {
                           "what": _string(ITEM_CHARS),
                           "who": _string(WHO_CHARS, minimum=0,
                                          description="an agent's name, user, or empty"),
                       }, "required": ["what"], "additionalProperties": False}},
        "projects": {"type": "array", "maxItems": PROJECTS_MAX, "default": [],
                     "items": _string(PROJECT_CHARS),
                     "description": "the keys of the projects the chat was about"},
        "notes": _string(NOTES_CHARS, minimum=0, description="anything else worth "
                                                             "keeping"),
    }, "required": ["request", "title"], "additionalProperties": False}


OUTPUT = {"type": "object", "properties": {
    "path": {"type": "string"},
    "counts": {"type": "object", "properties": {key: {"type": "integer"}
                                                for key, _ in LISTS},
               "required": [key for key, _ in LISTS]},
    "redactions": {"type": "integer"},
    "already_filed": {"type": "boolean"},
}, "required": ["path", "counts", "redactions", "already_filed"]}


class BadInput(Exception):
    """An input out of its bounds: `text` names the field and the bound."""

    def __init__(self, text: str):
        super().__init__(text)
        self.text = text


# -- the input -----------------------------------------------------------------------------

def _text(args: Mapping[str, Any], key: str, maximum: int, *, minimum: int) -> str:
    value = args.get(key, "")
    if not isinstance(value, str) or not minimum <= len(value) <= maximum \
            or (minimum and not value.strip()):
        raise BadInput(f"{key} is text of {minimum} to {maximum} characters.")
    return value


def _list(args: Mapping[str, Any], key: str, *, maximum: int) -> list:
    value = args.get(key, [])
    if value is None:
        value = []
    if not isinstance(value, list) or len(value) > maximum:
        raise BadInput(f"{key} is a list of at most {maximum} items.")
    return value


def _strings(value: list, key: str, item_chars: int) -> list[str]:
    for item in value:
        if not isinstance(item, str) or not 1 <= len(item) <= item_chars \
                or not item.strip():
            raise BadInput(f"each item of {key} is text of 1 to {item_chars} characters.")
    return list(value)


def read_input(args: Mapping[str, Any]) -> dict:
    """The call's input, checked against its bounds: `BadInput` when it breaks one."""
    known = {"request", "title", "notes", "projects", "follow_ups"} | {k for k, _ in LISTS}
    extra = sorted(set(args) - known)
    if extra:
        raise BadInput(f"{extra[0]} isn't an input of wrap_up.")
    got: dict = {
        "request": _text(args, "request", REQUEST_CHARS, minimum=1),
        "title": _text(args, "title", TITLE_CHARS, minimum=1),
        "notes": _text(args, "notes", NOTES_CHARS, minimum=0),
    }
    for key in ("decided", "done", "open"):
        got[key] = _strings(_list(args, key, maximum=LIST_ITEMS),
                            key, ITEM_CHARS)
    follow_ups = []
    for item in _list(args, "follow_ups", maximum=LIST_ITEMS):
        if not isinstance(item, Mapping) or set(item) - {"what", "who"}:
            raise BadInput("each item of follow_ups is an object of what and who.")
        what = _text(item, "what", ITEM_CHARS, minimum=1) if "what" in item else None
        if what is None:
            raise BadInput(f"each item of follow_ups has what, text of 1 to {ITEM_CHARS} "
                           f"characters.")
        who = item.get("who") or ""
        if not isinstance(who, str) or len(who) > WHO_CHARS:
            raise BadInput(f"who in follow_ups is text of at most {WHO_CHARS} characters.")
        follow_ups.append({"what": what, "who": who})
    got["follow_ups"] = follow_ups
    got["projects"] = _strings(_list(args, "projects", maximum=PROJECTS_MAX), "projects",
                               PROJECT_CHARS)
    total = (len(got["request"]) + len(got["title"]) + len(got["notes"])
             + sum(len(x) for key in ("decided", "done", "open", "projects")
                   for x in got[key])
             + sum(len(f["what"]) + len(f["who"]) for f in follow_ups))
    if total > INPUT_CHARS:
        raise BadInput(f"The whole input is at most {INPUT_CHARS:,} characters; this one "
                       f"has {total:,}.")
    return got


def one_line(text: str) -> str:
    """`text` with every line break turned to a space."""
    return _LINE_BREAKS.sub(" ", text)


class _Redactor:
    """Puts each string through the chat redaction and counts the spans it replaced."""

    def __init__(self):
        self.spans = 0

    def __call__(self, text: str, *, single: bool = True) -> str:
        from .tools import redactions

        given = one_line(text) if single else text
        out = pathrules.chat_redact(given)
        if out == pathrules.UNSCANNED:
            raise _Unscanned
        self.spans += redactions(given, out)
        return out


class _Unscanned(Exception):
    pass


def redact_input(got: dict) -> tuple[dict, int]:
    """Every string of `got` redacted, one-line fields with their line breaks made
    spaces first: `(redacted, spans)`. Raises `RedactionOff`, or `_Unscanned`."""
    red = _Redactor()
    out = {"request": red(got["request"]), "title": red(got["title"]).strip(),
           "notes": red(got["notes"], single=False).strip() if got["notes"] else ""}
    for key in ("decided", "done", "open", "projects"):
        out[key] = [red(item).strip() for item in got[key]]
    out["follow_ups"] = [{"what": red(f["what"]).strip(),
                          "who": red(f["who"]).strip() if f["who"] else ""}
                         for f in got["follow_ups"]]
    if not out["title"]:
        raise BadInput("title is left with no text once secrets are taken out.")
    return out, red.spans


# -- the note ------------------------------------------------------------------------------

def slug(title: str) -> str:
    """The file name's slug from `title`: lower-case letters, digits and `-`, at most 48
    characters, `chat` when nothing is left."""
    out = _NOT_SLUG.sub("-", title.lower()).strip("-")[:SLUG_CHARS].strip("-")
    return out or SLUG_EMPTY


def body(red: dict, unknown: list[str]) -> str:
    """The note's body, everything after the header: the title, the request, the
    unknown-project line, each list that has items, then the notes."""
    lines = ["", f"# {red['title']}", "",
             f'Filed from a Claude app chat. Asked for with: "{red["request"]}"']
    if unknown:
        lines.append(f"Not a project Moxi knows yet: {', '.join(unknown)}.")
    for key, heading in LISTS:
        items = red[key]
        if not items:
            continue
        lines += ["", f"## {heading}"]
        for item in items:
            if key == "follow_ups":
                lines.append(f"- {item['what']}" + (f" ({item['who']})" if item["who"]
                                                    else ""))
            else:
                lines.append(f"- {item}")
    if red["notes"]:
        lines += ["", "## Notes", red["notes"]]
    return "\n".join(lines) + "\n"


def header(red: dict, *, type_name: str, filed: datetime, by: str, digest: str) -> str:
    """The note's header: the notes default keys, then `projects`, `filed_at`,
    `filed_by` and `digest`. Every value is one line, quoted where YAML would read it
    otherwise."""
    lines = [_fm.FENCE]
    if type_name:
        lines.append(f"type: {_fm.render(one_line(type_name))}")
    projects = red["projects"]
    lines += [f"project: {_fm.render(projects[0] if projects else '')}",
              f"projects: {_fm.render(projects)}",
              f"description: {_fm.render(red['title'])}",
              "tags: [wrap-up]",
              f"updated: {filed:%Y-%m-%d}",
              f"filed_at: {filed.strftime(chats.FILED_AT_FORMAT)}",
              f"filed_by: {_fm.render(one_line(by))}",
              f"digest: {digest}",
              _fm.FENCE]
    return "\n".join(lines) + "\n"


def unknown_projects(keys: list[str]) -> list[str]:
    """The keys of `keys` projects doesn't know, in their order; none when projects isn't
    installed or can't be read, so no key is checked."""
    if not keys:
        return []
    from moxi import modules

    if not modules.available("projects"):
        return []
    found = modules.load("projects", interface=1)
    if not found.ok or found.api is None:
        return []
    try:
        known = {p.key for p in found.api.list_projects()}
    except Exception:  # noqa: BLE001 - projects unreadable: no key is checked
        return []
    return [key for key in keys if key not in known]


# -- the write -----------------------------------------------------------------------------

class _TooLate(Exception):
    pass


def _put(where: chats.Place, stem: str, text: str, deadline: float) -> str:
    """Put `text` in place under the first free name `<stem>.md`, `<stem>-2.md` and on,
    never over a taken one: the file's name. Raises `_TooLate` past `deadline` (on
    `time.monotonic`'s clock) and `OSError` when the folder can't be written.

    The note is written whole to a hidden temporary name (`moxi.files.atomic_write`),
    then linked to its name with `os.link`, which refuses a taken name on every OS. Where
    the file system makes no links, the temporary file is renamed to a name found free:
    Windows' rename refuses a taken name itself; elsewhere only a process writing that
    very name between the check and the rename could lose its file, and the provider's
    lock keeps the connector's own calls apart."""
    from moxi import files

    tmp = os.path.join(where.path, f".wrap-up-{_random.token_hex(8)}.tmp")
    files.atomic_write(tmp, text)
    links = True
    try:
        n = 1
        while True:
            name = f"{stem}.md" if n == 1 else f"{stem}-{n}.md"
            target = os.path.join(where.path, name)
            n += 1
            if time.monotonic() >= deadline:
                raise _TooLate
            if links:
                try:
                    os.link(tmp, target)
                    return name
                except FileExistsError:
                    continue
                except OSError:
                    links = False       # this file system makes no links
            if os.path.lexists(target):
                continue
            try:
                os.rename(tmp, target)
                return name
            except FileExistsError:
                continue
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


class WrapUps:
    """`wrap_up`'s work for one connector process. `result` builds a result (the
    connector's `Result`); `check_redaction()` answers None when every chat set runs."""

    def __init__(self, *, result: Callable, check_redaction: Callable[[], str | None]):
        self.result = result
        self.check_redaction = check_redaction
        self.lock = threading.Lock()

    def refused(self, code: str, text: str | None = None):
        return self.result.refused(code, text if text is not None else TEXTS[code])

    def wrap_up(self, args: Mapping[str, Any], fields: dict, started: float, *,
                by: str | None = None) -> Any:
        """File the summary `args` describes. `started` is the call's start on
        `time.monotonic`'s clock; `by` the sign-in's label."""
        filed = (datetime.now(UTC) - timedelta(seconds=time.monotonic() - started)
                 ).replace(microsecond=0)
        deadline = started + WRAP_UP_WRITE_S
        try:
            got = read_input(args)
        except BadInput as exc:
            return self.refused("bad-input", exc.text)
        if not any(got[key] for key, _ in LISTS):
            return self.refused("empty")
        if self.check_redaction() is not None:
            return self.refused("redaction-off")
        try:
            red, spans = redact_input(got)
            root_dir = pathrules.notes_root()
            where = chats.place(root_dir)
        except BadInput as exc:
            return self.refused("bad-input", exc.text)
        except _Unscanned:
            return self.refused("unscanned")
        except RedactionOff:
            self.check_redaction()
            return self.refused("redaction-off")
        except Refused as exc:
            if exc.code == "no-root":
                return self.refused("no-root")
            return self.refused("write-failed", TEXTS["write-failed"].format(
                why="the chats folder is outside the notes folder or kept out of the chat"))
        fields["redactions"] = spans
        unknown = unknown_projects(red["projects"])
        text_body = body(red, unknown)
        digest = chats.digest(text_body)
        try:
            type_name = _settings.read().settings["wrap_up.type"]
        except Exception as exc:  # noqa: BLE001 - a config that can't be read
            return self.refused("write-failed", TEXTS["write-failed"].format(
                why=f"notes' config can't be read ({type(exc).__name__})"))
        text = header(red, type_name=type_name, filed=filed,
                      by=by or FILED_BY_DEFAULT, digest=digest) + text_body
        counts = {key: len(red[key]) for key, _ in LISTS}
        fields["items"] = sum(counts.values())
        if not self.lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
            return self.refused("too-late")
        try:
            return self._file(where, red, text, digest, filed, deadline, counts, spans,
                              fields)
        except RedactionOff:
            self.check_redaction()
            return self.refused("redaction-off")
        finally:
            self.lock.release()

    def _file(self, where: chats.Place, red: dict, text: str, digest: str,
              filed: datetime, deadline: float, counts: dict, spans: int, fields: dict):
        """Under the lock: the same-call check, the cap, the name and the write."""
        try:
            os.makedirs(where.path, exist_ok=True)
        except OSError as exc:
            reason = exc.strerror or type(exc).__name__
            return self.refused("write-failed", TEXTS["write-failed"].format(
                why=f"the chats folder can't be made ({reason})"))
        now = datetime.now(UTC)
        filed_lately = chats.recent(where, now, back=timedelta(hours=1),
                                    at_most=RECENT_OPENED_MAX)
        same_since = now - timedelta(minutes=SAME_CALL_MINUTES)
        same = next((w for w in filed_lately
                     if w.filed >= same_since and w.fields.get("digest") == digest), None)
        if same is not None:
            fields.update(note=same.rel, already_filed=True)
            return self._answer(same.rel, counts, spans, already_filed=True)
        if len(filed_lately) >= WRAP_UPS_PER_HOUR:
            return self.refused("too-many")
        stem = f"{filed:%Y-%m-%d-%H%M}Z-{slug(red['title'])}"
        if pathrules.blocked(tuple(p for p in where.rel.split("/") if p)
                             + (f"{stem}.md",)):
            stem = f"{filed:%Y-%m-%d-%H%M}Z-{SLUG_EMPTY}"
        try:
            name = _put(where, stem, text, deadline)
        except _TooLate:
            return self.refused("too-late")
        except OSError as exc:
            return self.refused("write-failed", TEXTS["write-failed"].format(
                why=exc.strerror or type(exc).__name__))
        rel = f"{where.rel}/{name}" if where.rel else name
        fields.update(note=rel, already_filed=False)
        return self._answer(rel, counts, spans, already_filed=False)

    def _answer(self, rel: str, counts: dict, spans: int, *, already_filed: bool):
        said = ", ".join(f"{counts[key]} {heading.lower()}" if key != "follow_ups"
                         else f"{counts[key]} follow-up{'' if counts[key] == 1 else 's'}"
                         for key, heading in LISTS)
        if already_filed:
            text = (f"Already filed to your notes as {rel} in the last "
                    f"{SAME_CALL_MINUTES} minutes, so nothing new was written: {said}.")
        else:
            text = f"Filed to your notes as {rel}: {said}."
        return self.result(text, {"path": rel, "counts": counts, "redactions": spans,
                                  "already_filed": already_filed})


__all__ = ["ANNOTATIONS", "DESCRIPTION", "LISTS", "NAME", "OUTPUT", "SAME_CALL_MINUTES",
           "TEXTS", "TIMEOUT", "TITLE", "WRAP_UPS_PER_HOUR", "WRAP_UP_WRITE_S", "WrapUps",
           "body", "header", "input_schema", "one_line", "read_input", "redact_input",
           "slug", "unknown_projects"]
