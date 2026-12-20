"""`handoff`: a Claude app files a handoff of a chat into the user's notes when the user
asks for one.

A handoff is cumulative: lists of short items restating everything decided, done and
still open in the conversation so far, and the follow-ups, never a transcript, so the
newest one alone is complete. It becomes one note in the `chat-handoffs` folder under
notes' base folder, named for the time the call began and its title. The description tells
the app to call it only when the user asks, in the conversation or in the user's own
instructions to the app; the tool can't tell who asked, and nothing Moxi ships tells a
chat to call it unasked. Unlike the read tools, this tool writes, so its hints say it
isn't read-only and a Claude app asks before calling it unless the user set it to always
allow.

* **Bounds.** `identifier` and `title` are required; `request`, the user's words asking
  for the handoff or their first 300 characters, is optional; four lists of at most 30
  characters, at least one item in all; `projects` up to 5 keys; `notes` up to 1,000
  characters; the whole input at most 12,000 characters (`bad-input`, `empty`).
* **Redacted before it is written.** Every string goes through `moxi_secrets.chat_redact`
  (`redaction-off` when a chat set can't run, `unscanned` when a field couldn't be
  scanned). Each one-line field has its line breaks turned to spaces first, so no field
  can add a header key, a heading or a list item; header values are quoted where YAML
  would read them otherwise. `request` goes in the header, outside the digest, so the
  digest covers the conversation's state only.
* **A path the start can show.** The name's slug is cut, or left out, so the path passes
  `chathandoffs.path_line`: at most 180 characters and a path line the redaction leaves as
  it is. When even the name with no slug fails, the call is refused `long-path`.
* **No name is taken twice.** The note is written whole to a hidden temporary file, then
  put in place with `os.link`, which fails on a taken name on every OS, and the next
  suffix is tried; where the file system makes no links, it is renamed to a name found
  free (`_put`). One lock holds the same-as-newest check, the cap, the name choice and
  the write.
* **Same as the newest.** A call whose digest equals that of the newest handoff filed
  in the last hour answers that file's path with `already_filed`, writes nothing and
  isn't counted, so a retried call, or a second ask with nothing new, files once.
* **One cap, a backstop.** When the chat-handoffs folder holds `HANDOFFS_PER_HOUR`
  handoffs filed in the last hour, whatever their title, a call is refused `too-many`,
  with the time the bound frees. Asked use comes nowhere near it; it holds a chat that
  calls the tool in a loop. Nothing a call says of itself changes that. Both this and the
  same-as-newest check count only files that check out (`chathandoffs.check`), so a file
  merely named like a handoff neither blocks a filing nor stands in for one.
* **A deadline.** The file is put in place only before 15 seconds from the call's start
  (`HANDOFF_WRITE_S`), 5 seconds before the provider's `Limit` ends the call; past it,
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

from moxi import times

from .. import frontmatter as _fm
from .. import settings as _settings
from . import chathandoffs, pathrules
from .pathrules import RedactionOff, Refused

NAME = "handoff"
#: The four lists, in the note's order, with each one's heading.
LISTS = (("decided", "Decided"), ("done", "Done"), ("open", "Open"),
         ("follow_ups", "Follow-ups"))
#: The input's bounds.
REQUEST_CHARS = 300
TITLE_CHARS = 120
LIST_ITEMS = 30
ITEM_CHARS = 300
WHO_CHARS = 64
PROJECTS_MAX = 5
PROJECT_CHARS = 64
NOTES_CHARS = 1_000
INPUT_CHARS = 12_000
#: A slug's longest length, and the slug when the title leaves none.
SLUG_CHARS = 48
SLUG_EMPTY = "chat"
#: The longest suffix a taken name gets (`-90`), which the cap keeps to 3 characters.
SUFFIX_CHARS = 3
#: Seconds from the call's start after which nothing is put in place.
HANDOFF_WRITE_S = 15.0
#: Handoffs the last hour may hold before a call is refused `too-many`.
HANDOFFS_PER_HOUR = 90
#: The most files the same-as-newest check and the cap open, newest first by name.
RECENT_OPENED_MAX = 2 * HANDOFFS_PER_HOUR
#: The header's `filed_by` when the call came through no named sign-in.
FILED_BY_DEFAULT = "connector"

DESCRIPTION = (
    "File a handoff of this conversation into the user's notes, for a later session to "
    "pick up from. Call it only when the user asks for one, in this conversation or in "
    "their own instructions to you; never on your own. Each call restates everything so "
    "far, not only what changed: all that was decided and done, what is still open, and "
    "the follow-ups, so the newest handoff alone is complete. If this session continues a "
    "conversation an earlier session began, start from its last handoff (startup shows "
    "it; read_note reads it whole). Give short items, not a transcript; as the "
    "conversation grows, merge older items to stay within the bounds. Put the user's own "
    "words asking for it in request, their first 300 characters if longer. If a call is "
    "refused as too many, nothing is lost: the next one, after the time the refusal "
    "gives, restates everything.")
TITLE = "File a handoff"
ANNOTATIONS = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False,
               "openWorldHint": False}

TEXTS = {
    "empty": ("Nothing to file: give at least one item in decided, done, open or "
              "follow_ups."),
    "redaction-off": ("Secrets can't be checked right now, so nothing was filed. moxi "
                      "doctor connector says why."),
    "unscanned": ("Secrets couldn't check part of the handoff in time, so nothing was "
                  "filed. Try again in a moment."),
    "no-root": ("The notes folder isn't there, so nothing was filed. moxi doctor "
                "connector says why."),
    "too-many": (f"Not filed: {HANDOFFS_PER_HOUR} handoffs were filed in the last "
                 f"hour, the most handoff files in an hour, so a chat may be calling it "
                 f"in a loop; the call log lists each. The next can be filed at {{at}}. "
                 f"Nothing is lost by waiting: the next handoff restates "
                 f"everything."),
    "long-path": ("Not filed: under the notes folder's prefix setting, a handoff's path "
                  "would be too long for the start of a chat to show it whole, or would "
                  "be changed by the redaction. Set a shorter, plain prefix in notes' "
                  "settings."),
    "too-late": ("Filing the handoff took too long, so nothing was filed. Calling again "
                 "files it once."),
    "write-failed": "The handoff couldn't be written: {why}. Nothing was filed.",
}
#: What a call ended by the provider's `Limit` answers, refused `timeout`.
TIMEOUT = ("Filing the handoff took too long. It was most likely not filed; calling "
           "again files it once.")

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


def input_schema(api) -> dict:
    """The tool's input schema."""
    return {"type": "object", "properties": {
        "identifier": {"type": "string", "minLength": 1,
                       "maxLength": api.IDENTIFIER_MAX_CHARS,
                       "pattern": api.IDENTIFIER_PATTERN},
        "request": _string(REQUEST_CHARS, minimum=0,
                           description="the user's own words asking for the handoff, "
                                       "their first 300 characters if longer; empty when "
                                       "you have none"),
        "title": _string(TITLE_CHARS, description="what the conversation is about, in a "
                                                  "line"),
        "decided": _items("everything the user decided so far"),
        "done": _items("what was done so far: things sent, made, started, changed"),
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
                     "description": "the keys of the projects the conversation is "
                                    "about"},
        "notes": _string(NOTES_CHARS, minimum=0, description="anything else worth "
                                                             "keeping"),
    }, "required": ["identifier", "title"], "additionalProperties": False}


OUTPUT = {"type": "object", "properties": {
    "path": {"type": "string"},
    "counts": {"type": "object", "properties": {key: {"type": "integer"}
                                                for key, _ in LISTS},
               "required": [key for key, _ in LISTS]},
    "redactions": {"type": "integer"},
    "already_filed": {"type": "boolean"},
}, "required": ["path", "counts", "redactions", "already_filed"]}


def render_handoff(value: Mapping[str, Any]) -> str:
    """`handoff` text rendered only from its structured value."""
    counts = value["counts"]
    said = ", ".join(f"{counts[key]} {heading.lower()}" if key != "follow_ups"
                     else f"{counts[key]} follow-up{'' if counts[key] == 1 else 's'}"
                     for key, heading in LISTS)
    if value["already_filed"]:
        return (f"Already filed to your notes as {value['path']}, the newest handoff, "
                f"which holds this same state, so nothing new was written: {said}.")
    return f"Filed to your notes as {value['path']}: {said}."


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


def read_input(args: Mapping[str, Any], *, api) -> dict:
    """The call's input, checked against its bounds: `BadInput` when it breaks one."""
    known = {"identifier", "request", "title", "notes", "projects", "follow_ups"} \
        | {k for k, _ in LISTS}
    extra = sorted(set(args) - known)
    if extra:
        raise BadInput(f"{extra[0]} isn't an input of handoff.")
    identifier = args.get("identifier")
    if api.check_identifier(identifier) is None:
        raise BadInput("identifier must be 1 to 64 lowercase letters, digits or single "
                       "hyphens, beginning and ending with a letter or digit.")
    request = _text(args, "request", REQUEST_CHARS, minimum=0)
    got: dict = {
        "identifier": identifier,
        "request": request,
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
    total = (len(got["identifier"]) + len(request) + len(got["title"]) + len(got["notes"])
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
    out = {"identifier": got["identifier"],
           "request": red(got["request"]).strip() if got["request"] else "",
           "title": red(got["title"]).strip(),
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

def slug(title: str, *, room: int = SLUG_CHARS) -> str:
    """The file name's slug from `title`: lower-case letters, digits and `-`, at most
    `room` characters (and never more than 48), cut at a `-` where it can be; `chat` when
    the title leaves nothing, and empty when `room` can't hold any of it."""
    room = min(room, SLUG_CHARS)
    out = _NOT_SLUG.sub("-", title.lower()).strip("-") or SLUG_EMPTY
    if len(out) > room:
        cut = out[:room]
        if out[room] != "-" and "-" in cut:
            cut = cut[:cut.rindex("-")]
        out = cut.strip("-")
    return out


def _shows(where: chathandoffs.Place, name: str) -> bool:
    """Whether the handoff named `name` in the chat-handoffs folder passes rule 2 and shows
    whole and as it is at a chat's start (`chathandoffs.path_line`). Raises
    `RedactionOff`."""
    parts = tuple(p for p in where.rel.split("/") if p) + (name,)
    return (not pathrules.blocked(parts)
            and chathandoffs.path_line("/".join(parts)) is not None)


def stem(where: chathandoffs.Place, filed: datetime, title: str) -> str | None:
    """The name a handoff filed at `filed` with `title` takes, before `.md` and any
    suffix: the time in UTC and the title's slug, cut to leave room for a suffix of
    `SUFFIX_CHARS` characters within `chathandoffs.HANDOFF_PATH_CHARS`, or left out when
    no room is left or the redaction would change the path line with it in. None when
    even the name with no slug fails, so nothing can be filed. Raises `RedactionOff`."""
    at = f"{filed:%Y-%m-%d-%H%M}Z"  # noqa: MX7 -- a handoff file name
    base = len(where.rel) + 1 if where.rel else 0
    fixed = base + len(at) + SUFFIX_CHARS + len(".md")
    room = chathandoffs.HANDOFF_PATH_CHARS - fixed - 1             # the slug's `-`
    if room > 0:
        part = slug(title, room=room)
        if part and _shows(where, f"{at}-{part}.md"):  # noqa: MX7 -- a handoff file name
            return f"{at}-{part}"  # noqa: MX7 -- a handoff file name
    if fixed <= chathandoffs.HANDOFF_PATH_CHARS and _shows(where, f"{at}.md"):  # noqa: MX7 -- a handoff file name
        return at
    return None


def body(red: dict, unknown: list[str]) -> str:
    """The note's body, everything after the header: the title, the unknown-project
    line, each list that has items, then the notes. It holds nothing of why or when the
    handoff was filed, so one state gives one digest."""
    lines = ["", f"# {red['title']}", "", "Handoff filed from a Claude app chat."]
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
    `identifier`, `filed_by`, `request` when given, and `digest`. Every value is
    one line, quoted where YAML would read it otherwise."""
    lines = [_fm.FENCE]
    if type_name:
        lines.append(f"type: {_fm.render(one_line(type_name))}")
    projects = red["projects"]
    lines += [f"identifier: {_fm.render(red['identifier'])}",
              f"project: {_fm.render(projects[0] if projects else '')}",
              f"projects: {_fm.render(projects)}",
              f"description: {_fm.render(red['title'])}",
              "tags: [handoff]",
              f"updated: {filed:%Y-%m-%d}",  # noqa: MX7 -- a date written to a file
              f"filed_at: {filed.strftime(chathandoffs.FILED_AT_FORMAT)}",
              f"filed_by: {_fm.render(one_line(by))}"]
    if red["request"]:
        lines.append(f"request: {_fm.render(red['request'])}")
    lines += [f"digest: {digest}",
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


class _NoName(Exception):
    pass


def _put(where: chathandoffs.Place, stem: str, text: str, deadline: float) -> str:
    """Put `text` in place under the first free name `<stem>.md`, `<stem>-2.md` and on
    whose path the start can show (`_shows`), never over a taken one: the file's name.
    Raises `_TooLate` past `deadline` (on `time.monotonic`'s clock), `_NoName` once a
    name's path passes `chathandoffs.HANDOFF_PATH_CHARS`, and `OSError` when the folder
    can't be written.

    The note is written whole to a hidden temporary name (`moxi.files.atomic_write`),
    then linked to its name with `os.link`, which refuses a taken name on every OS. Where
    the file system makes no links, the temporary file is renamed to a name found free:
    Windows' rename refuses a taken name itself; elsewhere only a process writing that
    very name between the check and the rename could lose its file, and the provider's
    lock keeps the connector's own calls apart."""
    from moxi import files

    tmp = os.path.join(where.path, f".handoff-{_random.token_hex(8)}.tmp")
    files.atomic_write(tmp, text)
    base = len(where.rel) + 1 if where.rel else 0
    links = True
    try:
        n = 1
        while True:
            name = f"{stem}.md" if n == 1 else f"{stem}-{n}.md"
            target = os.path.join(where.path, name)
            n += 1
            if time.monotonic() >= deadline:
                raise _TooLate
            if base + len(name) > chathandoffs.HANDOFF_PATH_CHARS:
                raise _NoName
            if n > 2 and not _shows(where, name):
                continue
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


def frees_at(filed: list[datetime]) -> datetime:
    """When the hour that holds the handoffs filed at `filed` (at least
    `HANDOFFS_PER_HOUR` of them) next has room for one more, rounded up to the minute."""
    ordered = sorted(filed)
    at = ordered[len(ordered) - HANDOFFS_PER_HOUR] + timedelta(hours=1)
    if at.second or at.microsecond:
        at = at.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return at


class Handoffs:
    """`handoff`'s work for one connector process. `result` builds a result (the
    connector's `Result`); `check_redaction()` answers None when every chat set runs."""

    def __init__(self, *, api, result: Callable,
                 check_redaction: Callable[[], str | None]):
        self.api = api
        self.result = result
        self.check_redaction = check_redaction
        self.lock = threading.Lock()

    def refused(self, code: str, text: str | None = None):
        return self.result.refused(code, text if text is not None else TEXTS[code])

    def handoff(self, args: Mapping[str, Any], fields: dict, started: float, *,
                by: str | None = None) -> Any:
        """File the handoff `args` describes. `started` is the call's start on
        `time.monotonic`'s clock; `by` the sign-in's label."""
        filed = (datetime.now(UTC) - timedelta(seconds=time.monotonic() - started)
                 ).replace(microsecond=0)
        deadline = started + HANDOFF_WRITE_S
        try:
            got = read_input(args, api=self.api)
        except BadInput as exc:
            return self.refused("bad-input", exc.text)
        if not any(got[key] for key, _ in LISTS):
            return self.refused("empty")
        if self.check_redaction() is not None:
            return self.refused("redaction-off")
        try:
            red, spans = redact_input(got)
            root_dir = pathrules.notes_root()
            where = chathandoffs.place(root_dir, got["identifier"], api=self.api)
            name_stem = stem(where, filed, red["title"])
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
            if isinstance(exc, chathandoffs.Misplaced):
                fields.update(place_refused=exc.code, place_compared=list(exc.compared))
            return self.refused("write-failed", TEXTS["write-failed"].format(
                why="the chat-handoffs folder is outside the notes folder or kept out of "
                    "the chat"))
        fields["redactions"] = spans
        if name_stem is None:
            return self.refused("long-path")
        unknown = unknown_projects(red["projects"])
        text_body = body(red, unknown)
        digest = chathandoffs.digest(text_body)
        try:
            type_name = _settings.read().settings["handoff.type"]
        except Exception as exc:  # noqa: BLE001 - a config that can't be read
            return self.refused("write-failed", TEXTS["write-failed"].format(
                why=f"notes' config can't be read ({type(exc).__name__})"))
        text = header(red, type_name=type_name, filed=filed,
                      by=by or FILED_BY_DEFAULT, digest=digest) + text_body
        counts = {key: len(red[key]) for key, _ in LISTS}
        fields["items"] = sum(counts.values())
        # a timed acquire can return a little before its timeout on Windows
        while not self.lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
            if time.monotonic() >= deadline:
                return self.refused("too-late")
        try:
            return self._file(where, name_stem, text, digest, deadline, counts, spans,
                              fields)
        except RedactionOff:
            self.check_redaction()
            return self.refused("redaction-off")
        finally:
            self.lock.release()

    def _file(self, where: chathandoffs.Place, name_stem: str, text: str, digest: str,
              deadline: float, counts: dict, spans: int, fields: dict):
        """Under the lock: the same-as-newest check, the cap, the name and the write."""
        try:
            os.makedirs(where.path, exist_ok=True)
        except OSError as exc:
            reason = exc.strerror or type(exc).__name__
            return self.refused("write-failed", TEXTS["write-failed"].format(
                why=f"the chat-handoffs folder can't be made ({reason})"))
        now = datetime.now(UTC)
        filed_lately = chathandoffs.recent(where, now, back=timedelta(hours=1),
                                    at_most=RECENT_OPENED_MAX)
        newest = chathandoffs.newest(filed_lately)
        if newest is not None and newest.fields.get("digest") == digest:
            fields.update(note=newest.rel, already_filed=True)
            return self._answer(newest.rel, counts, spans, already_filed=True)
        if len(filed_lately) >= HANDOFFS_PER_HOUR:
            at = frees_at([w.filed for w in filed_lately])
            return self.refused("too-many", TEXTS["too-many"].format(at=times.near(at.timestamp())))
        try:
            name = _put(where, name_stem, text, deadline)
        except _TooLate:
            return self.refused("too-late")
        except _NoName:
            return self.refused("write-failed", TEXTS["write-failed"].format(
                why="every name the start could show is taken"))
        except OSError as exc:
            return self.refused("write-failed", TEXTS["write-failed"].format(
                why=exc.strerror or type(exc).__name__))
        rel = f"{where.rel}/{name}" if where.rel else name
        fields.update(note=rel, already_filed=False)
        return self._answer(rel, counts, spans, already_filed=False)

    def _answer(self, rel: str, counts: dict, spans: int, *, already_filed: bool):
        value = {"path": rel, "counts": counts, "redactions": spans,
                 "already_filed": already_filed}
        return self.result(render_handoff(value), value)


__all__ = ["ANNOTATIONS", "DESCRIPTION", "HANDOFFS_PER_HOUR", "HANDOFF_WRITE_S",
           "Handoffs", "LISTS", "NAME", "OUTPUT", "TEXTS", "TIMEOUT", "TITLE", "body",
           "frees_at", "header", "input_schema", "one_line", "read_input", "redact_input",
           "render_handoff", "slug", "stem", "unknown_projects"]
