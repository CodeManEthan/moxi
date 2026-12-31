"""What a module gives the connector to serve its tools, its section of `startup` and its
part in that tool's session hand-off, and what the connector gives each call: the
connector's interfaces 1 to 11, the one part of it a provider reaches.

A provider that has the connector only through an extra reaches this module through
`moxi.modules.load("connector", interface=N).api`, the way any module reaches an optional
one, and never imports it at its own import time. Interface 2 is interface 1 plus
`Section`, `Reading`, `Provider.section` and `SECTION_KINDS`. Interface 3 is interface 2
plus `Provider.on_chat_session`, `Provider.note` and `NOTE_MAX_CHARS`. A provider that
gives a section loads interface 2 or later; when only interface 1 is offered, it builds
its `Provider` without `section` and serves its tools as before. A provider that takes the
chat's session id or gives a note loads interface 3, and without it builds its `Provider`
without them. A provider built against interface 1 or 2 works unchanged.
Interface 4 adds keyed sections and the identifier contract shared by connector calls
and providers:
`IDENTIFIER_PATTERN`, `IDENTIFIER_MAX_CHARS`, `check_identifier` and
`identifier_component`. Interface 5 adds `filekit` (`moxi_connector.filekit`), the one
copy of the path rules, the safe read, the walk and the word search a provider that lets
the chat read files uses. The provider passes it secrets' `chat_redact` and
`is_secret_path` unchanged, so it imports nothing of secrets or of any provider.
Interface 6 lets a section of any kind be keyed, and adds
`Provider.on_identified_session`, which takes the call's identifier with the chat's
session id. A provider that keys a section other than `last-handoff`, or declares
`on_identified_session`, loads interface 6, and without it builds its `Provider` as an
interface 3 or 4 provider does.
Interface 7 adds `Ctx.tracks()` and `Ctx.did(text, key=None)`. A provider may use them to
record what a call has already done, so a connector restart can answer a cut call with
the effects that must not be repeated. Providers built for older interfaces work
unchanged; an untracked writing tool is reported as possibly partly done.
Interface 8 adds a grant's identity: `Ctx.grant_identity`, `Provider.identity`,
`Provider.on_identities`, `Provider.check_identity`, `Provider.on_chat_session_as`,
`Section.read_as`, `IDENTITY_PATTERN` and `IDENTITY_KINDS`. A provider sets them only
when interface 8 is offered, as it sets `section` only under interface 2.
Interface 9 adds `Provider.reply_key` and `Provider.reply_line`. A provider declares one
fixed structured-value key and a plain function of the grant's identity that returns one
line of text or None. The connector asks every started provider after a tool answers,
bounds the calls together, and adds each line to the answer under its declared key. The
line is one line of at most `REPLY_LINE_MAX_CHARS` characters with something visible in
it (`reply_line_problem`), and the key is none of `RESERVED_KEYS`. Answers given at the
same time under one identity may share one call of the function.
Interface 10 adds `SESSION_WORDS`: a function that takes the chat's session id may answer
one of these words, what its module knows of the id. Takers built for older interfaces
answer none and work unchanged; a provider answers one only where the interface it loaded
has `SESSION_WORDS`.
Interface 11 hands a chat's session id by the calling grant to a provider that declares
`identity`. A grant that names an identity goes to `on_chat_session_as(session, identity)`
when the provider declares one, and otherwise to `on_identified_session` or else
`on_chat_session`. A grant that names none goes to
`on_identified_session(identifier, session)` when the provider declares one, and otherwise
to `on_chat_session_as(session, None)` or else `on_chat_session`. A provider that does not
declare `identity`, and one that declares it but not `on_chat_session_as`, is handed the
id as before: `on_identified_session`, or else `on_chat_session`. The hand-off does not
fail for want of the missing function. `on_chat_session_as` may answer False, as
`on_identified_session` may: the call counts that as not taken, not as failed, and logs
nothing.

**Identities (interface 8).** A grant (a sign-in or a key) may name an identity, a name
of `IDENTITY_PATTERN`; the connector gives it no other meaning. A call gets it as
`Ctx.grant_identity`, None when its grant names none. `Provider.identity` says what the
provider does with it:

- `"caller"`: it acts as the calling grant's identity (its default identity for a grant
  that names none), and declares `on_identities` and `check_identity`;
- `"none"`: it acts as no identity: its tools, section and session hand-off are the same
  whatever the grant;
- unset (every provider built for interfaces 1 to 7): it acts as its default identity
  whatever the grant, so the connector serves it only to a sign-in that names no
  identity. To every key and every grant that names one, its tools are left out of the
  tool list, a call to one answers the refusal `identity-unsupported`, and its section
  and session hand-off are skipped.

`on_identities` is a plain function of one `frozenset[str | None]`, the identity of every
live grant (stale or not), None standing for grants that name none. The connector calls
it in a thread once after the provider starts, after each grant the process makes or
revokes, and at each origin poll, whether or not the set changed. An exception is logged
and counted on the provider's status row, and never fails a request. `check_identity` is
a plain function of one `str` returning a refusal text or None; the mint of a code or a
key that names an identity calls it. `Section.read_as`, when declared, is called in place
of `read` with the calling grant's identity (an unkeyed section's `read_as(identity)`, a
keyed one's `read_as(identifier, identity)`); one read at a time runs per section,
identifier and identity. `on_chat_session_as(session, identity)` takes the chat's session
id with the grant's identity, under the same thread, wait and logging rules. Interface 11
says which grant reaches it.

A module offers a provider as an entry of the group `moxi.connector.providers`, named by
the module and pointing at a `Provider` in its package:

    [project.entry-points."moxi.connector.providers"]
    comms = "moxi_comms.connector:PROVIDER"

The connector refuses an entry whose name is not the declaring distribution's module.

The seam runs both ways. The connector imports nothing of any provider; it loads the entry
and nothing else. A provider imports nothing of the connector but this module. No code,
token, grant, grants file or origin crosses to a provider: per call it gets a `Ctx`, and
nothing more. This module and `filekit` are standard library only at import, so importing
them costs a provider nothing of the connector's HTTP or MCP code.

A provider gives:

- `tools`: each a `Tool` with a name, a description, an input schema, an optional output
  schema, MCP annotations passed to the app unchanged, and `call(args, ctx)`, an async
  function that returns a `Result`. A tool with an output schema carries everything a
  model needs in its structured value and renders its text from that value alone. The
  provider keeps those render functions in a `RENDERS` mapping from tool name to
  function. A refusal is a `Result` with `is_error`; its structured value carries its
  code as `refusal` and its sentence as `message`, never an exception. The connector
  widens the schema it lists to admit that refusal shape, while the provider declares
  only the success shape. `moxi_connector.testing.check_answer` checks this contract;
- `start(env)` and `stop()`, async, each run once by the connector's process. A provider
  whose start raises serves no tools and shows a `fail` status row; the others serve;
- `status()`: rows of `(name, level, text)`, `level` one of `ok`, `warn` and `fail`, shown
  by `moxi connector status` and the doctor; the control socket calls it in a thread of its
  own, one call at a time for each provider, within `providers.STATUS_WAIT_S`;
- `gate`, optional: the sign-in code's mint gate, a `Gate` whose `peer(peer)` runs on the
  control socket's peer before every mint and `shell(env)` in the verb, each answering a
  refusal text or None;
- `section`, optional (interface 2): a `Section`, the provider's part of the connector's
  own tool `startup`, the short picture of the user's work a new chat reads first;
- `on_chat_session`, optional (interface 3): a plain function of one `str` returning
  None, which takes the calling chat's own session id when `startup` is given one;
- `on_identified_session`, optional (interface 6): a plain function of two `str`, the
  call's checked identifier and the chat's session id, returning a bool. Where the
  hand-off selects it, `startup` calls it and does not call `on_chat_session`. `False`
  says the provider didn't take the id for that identifier: the call counts it as not
  taken, not as failed, and logs nothing;
- `note`, optional (interface 3): one line of fixed text `startup` shows above its
  sections.

`startup` requires `identifier` and takes an optional `session`, the calling chat's own
Claude Code session id. The
connector checks its form, and hands an id that passes, never one that fails, to the
session taker that interface 11 selects for every started provider that declares one, each in
a thread of its own started with the call's section reads. It waits for each at most 1 second and never past
the sections' deadline; a function that raises or runs longer is logged and counted, never
shown to the chat, and never fails `startup`; when no other took the id, `startup` says it
can't tell whether the id was saved. The function runs off the event loop, so it
calls nothing of the event loop, and it is called once per `startup` call that gives an
id, the same id again included.

Under interface 10 each of those functions, `on_chat_session_as` included, may answer one
of `SESSION_WORDS` for an id it took, and `startup` shows that word's line:

- `works`: the last message sent to this id was accepted, so mail can wake the chat;
- `refused-before`: a message to this id was refused, as archived or not found. The id is
  kept all the same;
- `no-command`: the id is kept, but the `claude` command that would wake the chat couldn't
  be found or started when last tried;
- `not-tested`: the id is kept, and nothing is known of it yet.

The provider says only what it already knows, and sends nothing to find out. None, or
anything that isn't text, says the id was taken and adds no line; so does text that isn't
one of the words, which is logged without the text. A provider that won't message the chat
at all answers None.

A `note` is the module's own words with no data in them, like a section's title: one line
of at most `NOTE_MAX_CHARS` characters. It needs no redaction. A note out of bounds is
refused when the provider loads: its status row says so, and it gives no note. `startup`
shows the notes on the lines after its source line, before the first section, one per
providing module in module-name order, at most three. Notes are not sections: they have
no kind, no read and no state, take no part in the section order, are never dropped for
length, and the structured value doesn't carry them.

A section is declared up front. Its `kind` (`[a-z][a-z0-9-]*`, at most 32 characters) and
`title` (one line of fixed text, at most 60 characters, the module's own words, holding
no data) are known when the provider loads, so the connector places, names and labels the
section before any read returns, and whether or not one succeeds. A kind or title out of
bounds is refused when the provider loads: its status row says so, and it gives no
section. An unkeyed `read` is a plain function of no arguments; a `keyed=True` read takes
the already validated identifier. Interface 4 keys only the `last-handoff` kind; from
interface 6 a section of any kind may be keyed. Both return a `Reading`, or None for
nothing to show. The connector runs reads in threads, joins only an identical
module/kind/identifier key, and bounds all live reads in aggregate.

A `Reading` holds only what the data says: `lines`, `counts` (short names to whole
numbers), `state` (`ok`, or `off` with `why`, one line of fixed text of at most 120
characters saying why without any data) and `unscanned`. Every string in it is final
text, already redacted: the provider puts each line through `moxi_secrets.chat_redact`
before it returns. A provider whose redaction can't run returns `state="off"`,
`why="secrets can't be checked"` and no lines. A line that comes back unscanned is
dropped and counted in `unscanned`. The connector's scrub runs after, as for every
answer. The connector shows neither `counts` nor `why`. A line is one line of at most
200 characters, and a reading at most 6 lines: the connector cuts a longer line to 200
characters and drops lines past the sixth.

`SECTION_KINDS` is the order `startup` reads kinds in. The keyed `last-handoff` is framed
in its own Handoff block; ordinary kinds, keyed or not, follow in Start-up context, with what waits on
the user most urgent first. A kind not in the tuple comes after
them, and two providers of one kind both show, in module-name order.
A kind more than one module may give keeps one shape, written here, so a module that
later gives the kind finds the contract in the module it loads anyway:

- `questions`: what waits on the user's answer. Title `Questions and decisions for you`.
  `counts` `questions`, `decisions` and `unreadable` (how many records of them couldn't
  be read, so the list may be short), and `waits`, `misfiled`, where the section counts
  waits: how many of them are marked as agents' own work. Lines: the counts (`28
  questions and 7 decisions wait on you.`, or `No
  questions or decisions wait on you in <module>.`); then, where shown, one line of other
  waiting items; the questions by where they belong, most first (`Questions: acp 18,
  cloud 4.`); the decisions the same way; a line when records couldn't be read; then
  the newest items, each `<where> <id>, <age>: <text>`, newest first, filling what is
  left of the 6 lines.

The connector scrubs every answer after the provider gives it: from the text part and
from every string of the structured value, at any depth, it removes the C0 control
characters but newline and tab, DEL, the C1 range and every Unicode format character
(category `Cf`: bidi controls, zero-width characters, the soft hyphen, the byte order
mark, tag characters). A provider that redacts hands the connector text its last
redaction saw in final form, so the scrub leaves it unchanged: no text may reach the chat
that redaction didn't see as it goes out. For a provider that redacts, that means
redacting the raw text, then removing those characters, then redacting again. Removing
them first and redacting once is not enough: the redactor sees through some invisible
characters, and removing one can glue a word onto a key and break the boundary its
pattern needs.

A provider may bound its own calls with a `Limit`, one per provider, shared by its tools;
nothing makes a provider use one, and comms doesn't. At most two calls of the provider run
at once. A third waits up to 5 seconds for a place, then answers the refusal `busy`. Each
call's work runs in a thread of its own, and a call still running 20 seconds after it
began answers the refusal `timeout`. A thread that outlives its call finishes, its answer
is dropped, and it holds its place until it ends; a caller that hangs up ends the call the
same way. The work is a plain function of no arguments that returns a `Result`:

    LIMIT = Limit()

    async def read_note(args, ctx):
        result = await LIMIT.run(functools.partial(_read_note, args))
        ctx.log(refusal=result.refusal, ...)
        return result

The work runs off the event loop, so it calls nothing of `ctx`; the coroutine logs what
the work returned. An exception the work raises comes out of `run`, as a tool's own would.

Two providers that declare one tool name both lose it: no provider's tool shadows
another's. A tool whose `call` raises answers "The tool failed; the connector's log has
the request id." and the exception stays in the connector's log, never sent.

`after_answer` callbacks follow one rule: `written` is True only for a call whose tool
answered a `Result` without `is_error` and whose answer's last byte went to the server.
A call whose tool raised, answered something not a `Result`, or answered a `Result` with
`is_error` runs its callbacks with False as soon as it ends, whatever becomes of the
error answer; so does a call whose caller hung up first, or whose answer failed to go out.
"""

from __future__ import annotations

import asyncio
import collections
import re
import threading
import unicodedata
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from . import filekit

#: The extension group providers are declared in.
GROUP = "moxi.connector.providers"
#: The levels a status row may carry.
LEVELS = ("ok", "warn", "fail")
#: What a tool that raised answers.
TOOL_FAILED = "The tool failed; the connector's log has the request id."
#: A `Limit`'s calls at once, seconds a call waits for a place, and seconds a call may run.
LIMIT_AT_ONCE = 2
LIMIT_WAIT_S = 5.0
LIMIT_CALL_S = 20.0
#: What a call answers, refused `busy`, when no place frees in time.
BUSY = "Another read is running; try again in a moment."
#: What a call answers, refused `timeout`, when it runs past its time.
TIMEOUT = "The read took longer than 20 seconds and nothing came back; try a smaller one."

#: The order `startup` shows section kinds in: the last handoff first, since a new
#: session picks up from it, then what waits on the user, the most urgent first.
SECTION_KINDS = ("last-handoff", "questions", "mail", "work", "usage")
#: A section kind's form and longest length, a title's and an off reading's why's.
KIND_PATTERN = r"[a-z][a-z0-9-]*"
KIND_MAX_CHARS = 32
TITLE_MAX_CHARS = 60
WHY_MAX_CHARS = 120
#: A provider's note's longest length (interface 3).
NOTE_MAX_CHARS = 160
#: Interface 9: a reply line's fixed key and longest text.
REPLY_KEY_PATTERN = r"[a-z][a-z0-9_]{0,31}"
REPLY_LINE_MAX_CHARS = 400
#: The structured value's keys the connector writes itself, so no provider declares one.
RESERVED_KEYS = frozenset({"facilitate", "message", "refusal"})
#: Letters and symbols that show as blank space.
_BLANK = frozenset("\u115f\u1160\u2800\u3164\uffa0")
#: Keyless effects one call keeps before one final omission line.
_DID_MAX_LINES = 16
#: The final effect line after a call records more than `_DID_MAX_LINES` keyless effects.
_DID_OVERFLOW = "Further completed work was omitted."
#: Interface 10: what a session taker may answer of an id it took. Where two providers
#: answer one, `startup` shows the first in this order.
SESSION_WORDS = ("works", "refused-before", "no-command", "not-tested")
#: Interface 4's exact identifier form and longest length.
IDENTIFIER_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?"
#: Interface 8: the form of a grant's identity.
IDENTITY_PATTERN = r"[a-z][a-z0-9-]{0,63}"
#: Interface 8: what a provider may declare as its `identity`.
IDENTITY_KINDS = ("caller", "none")
IDENTIFIER_MAX_CHARS = 64
#: A reading's states.
READING_STATES = ("ok", "off")

#: Field names no log row may hold, at any depth, from the connector or a provider: what
#: would put a secret or a message body in the call log.
FORBIDDEN = frozenset({
    "query", "query_string", "header", "headers", "cookie", "cookies", "key", "token",
    "code", "pairing_code", "challenge", "body", "request_body", "response_body",
    "session_id", "secret", "credential", "authorization", "text",
})

#: The fields of a request's log row the connector itself writes. A tool's `ctx.log` may
#: not name one.
HOST_FIELDS = frozenset({
    "at", "kind", "request", "method", "route", "rpc", "tool", "provider", "status", "ms",
    "grant", "client", "user_agent", "forwarded_for_untrusted", "dropped", "facilitate",
    "reminded", "refused_grant", "refused_why",
})


@dataclass(frozen=True)
class Result:
    """What a tool answers: one text part, written to be read aloud, a structured value
    under the tool's output schema, and, for a refusal, `is_error` with its code as
    `refusal` and its sentence as `message` in that value.
    """

    text: str
    structured: Mapping[str, Any] | None = None
    is_error: bool = False
    refusal: str | None = None

    @classmethod
    def refused(cls, refusal: str, text: str, **fields: Any) -> Result:
        """A refusal with its code and sentence in the structured value."""
        return cls(text, {"refusal": refusal, **fields, "message": text}, is_error=True,
                   refusal=refusal)


@dataclass(frozen=True)
class Tool:
    """One tool: its MCP description and the function that answers it.

    `annotations` takes MCP's hint names (`readOnlyHint`, `destructiveHint`,
    `idempotentHint`, `openWorldHint`, `title`), passed to the app unchanged."""

    name: str
    description: str
    input_schema: Mapping[str, Any]
    call: Callable[[Mapping[str, Any], Ctx], Awaitable[Result]]
    output_schema: Mapping[str, Any] | None = None
    annotations: Mapping[str, Any] | None = None
    title: str | None = None


@dataclass(frozen=True)
class Gate:
    """The sign-in code's mint gate. Each check answers a refusal text, or None to let the
    mint through. `peer` gets the control socket's `moxi.ipc.Peer`; `shell` the verb's
    environment."""

    peer: Callable[[Any], str | None]
    shell: Callable[[Mapping[str, str]], str | None]


class StatusRow(NamedTuple):
    """One status row of a provider: a short name, a level of `LEVELS` and a line."""

    name: str
    level: str
    text: str


@dataclass(frozen=True)
class Reading:
    """What a section's read returns: its lines, its counts, its state (`ok`, or `off`
    with `why`) and how many lines it dropped because redaction couldn't scan them. Every
    string is final text, already redacted. A value out of these bounds raises
    `ValueError` (`TypeError` for a wrong type), so a read that builds one counts as
    failed."""

    lines: Sequence[str] = ()
    counts: Mapping[str, int] = field(default_factory=dict)
    state: str = "ok"
    why: str | None = None
    unscanned: int = 0

    def __post_init__(self) -> None:
        if isinstance(self.lines, str) or not all(isinstance(x, str) for x in self.lines):
            raise TypeError("a reading's lines are a sequence of strings")
        object.__setattr__(self, "lines", tuple(self.lines))
        if not all(isinstance(k, str) and type(v) is int for k, v in self.counts.items()):
            raise TypeError("a reading's counts map short names to whole numbers")
        object.__setattr__(self, "counts", dict(self.counts))
        if self.state not in READING_STATES:
            raise ValueError(f"a reading's state is one of {', '.join(READING_STATES)}")
        if self.why is not None and (not isinstance(self.why, str) or "\n" in self.why
                                     or len(self.why) > WHY_MAX_CHARS):
            raise ValueError(f"a reading's why is one line of at most {WHY_MAX_CHARS} "
                             "characters")
        if type(self.unscanned) is not int or self.unscanned < 0:
            raise ValueError("a reading's unscanned is a whole number, 0 or more")


@dataclass(frozen=True)
class Section:
    """A provider's part of `startup`, declared when the provider is built: its `kind`,
    its fixed `title`, and `read`, a plain function returning a `Reading` or None. A
    `keyed` section takes the already validated startup identifier; an unkeyed section
    takes no arguments. Interface 4 keys only `last-handoff`; interface 6 any kind.
    `read_as` (interface 8), when declared, is called in place of `read` with the calling
    grant's identity as its last argument. The connector checks the declaration when the
    provider loads."""

    kind: str
    title: str
    read: Callable[..., Reading | None]
    keyed: bool = False
    read_as: Callable[..., Reading | None] | None = None


async def _nothing(*_args: Any) -> None:
    return None


def _no_rows() -> Sequence[StatusRow]:
    return ()


@dataclass(frozen=True)
class Provider:
    """What a module's entry in `moxi.connector.providers` points at."""

    tools: Sequence[Tool] = ()
    start: Callable[[Mapping[str, str]], Awaitable[None]] = _nothing
    stop: Callable[[], Awaitable[None]] = _nothing
    status: Callable[[], Sequence[StatusRow | tuple[str, str, str]]] = _no_rows
    gate: Gate | None = None
    #: Interface 2: the provider's section of `startup`, or None.
    section: Section | None = None
    #: Interface 3: what takes the calling chat's session id from `startup`, or None.
    #: From interface 10 it may answer one of `SESSION_WORDS`, as may the two below.
    on_chat_session: Callable[[str], str | None] | None = None
    #: Interface 3: one line of fixed text `startup` shows above its sections, or None.
    note: str | None = None
    #: Interface 6: what takes the call's identifier and the chat's session id from
    #: `startup` in place of `on_chat_session`, answering False when it didn't take it.
    on_identified_session: Callable[[str, str], bool | str] | None = None
    #: Interface 8: "caller", "none", or None (unset).
    identity: str | None = None
    #: Interface 8: takes the identity of every live grant, for a "caller" provider.
    on_identities: Callable[[frozenset[str | None]], None] | None = None
    #: Interface 8: a refusal text for an identity the provider won't act as, or None.
    check_identity: Callable[[str], str | None] | None = None
    #: Interface 8: takes the calling chat's session id with the grant's identity.
    #: Interface 11: False means the provider did not take the id.
    on_chat_session_as: Callable[[str, str | None], bool | str | None] | None = None
    #: Interface 9: the fixed structured-value key for `reply_line`.
    reply_key: str | None = None
    #: Interface 9: one line for an answer, from the grant's identity, or None.
    reply_line: Callable[[str | None], str | None] | None = None


def check_identifier(value: object) -> str | None:
    """`value` unchanged when it is an interface-4 identifier, else None.

    Identifiers are exact lowercase ASCII selectors. They are never normalized.
    """
    if (not isinstance(value, str) or len(value) > IDENTIFIER_MAX_CHARS
            or re.fullmatch(IDENTIFIER_PATTERN, value, flags=re.ASCII) is None):
        return None
    return value


def identifier_component(identifier: object) -> str | None:
    """The portable filename stem for `identifier`, or None when it is invalid."""
    checked = check_identifier(identifier)
    return None if checked is None else f"id-{checked}"


def check_identity_name(value: object) -> str | None:
    """`value` unchanged when it is an interface-8 identity name, else None."""
    if (not isinstance(value, str)
            or re.fullmatch(IDENTITY_PATTERN, value, flags=re.ASCII) is None):
        return None
    return value


def identity_problem(provider: object) -> str | None:
    """Why the connector reads a provider's interface-8 declaration as unset, or None
    when it takes it: an `identity` other than `IDENTITY_KINDS`, or a "caller" provider
    without a callable `on_identities` and `check_identity`. A provider with `identity`
    unset has no problem."""
    identity = getattr(provider, "identity", None)
    if identity is None:
        return None
    if identity not in IDENTITY_KINDS:
        return f"its identity isn't one of {', '.join(IDENTITY_KINDS)}"
    if identity == "caller" and not (callable(getattr(provider, "on_identities", None))
                                     and callable(getattr(provider, "check_identity",
                                                          None))):
        return "it acts as the caller but declares no on_identities or check_identity"
    return None


def declares_identity(provider: object) -> bool:
    """Whether a provider declares what it does with a grant's identity, so the connector
    serves it to keys and to grants that name an identity."""
    return (getattr(provider, "identity", None) in IDENTITY_KINDS
            and identity_problem(provider) is None)


def section_problem(section: object) -> str | None:
    """Why the connector refuses a declared section, or None when it takes it: a kind
    out of `KIND_PATTERN` or longer than `KIND_MAX_CHARS`, a title that isn't one line of
    at most `TITLE_MAX_CHARS` characters, a read that can't be called, or a keyed flag
    that isn't a bool. A section of any kind may be keyed."""
    if not isinstance(section, Section):
        return "it is not a moxi_connector.provider.Section"
    kind = section.kind
    if (not isinstance(kind, str) or len(kind) > KIND_MAX_CHARS
            or re.fullmatch(KIND_PATTERN, kind) is None):
        return (f"its kind isn't a short name ({KIND_PATTERN}, at most {KIND_MAX_CHARS} "
                "characters)")
    title = section.title
    if (not isinstance(title, str) or not title.strip() or len(title) > TITLE_MAX_CHARS
            or any(not ch.isprintable() for ch in title)):
        return f"its title isn't one line of at most {TITLE_MAX_CHARS} characters"
    if not callable(section.read):
        return "its read can't be called"
    read_as = getattr(section, "read_as", None)
    if read_as is not None and not callable(read_as):
        return "its read_as can't be called"
    if type(section.keyed) is not bool:
        return "its keyed flag isn't true or false"
    return None


def note_problem(note: object) -> str | None:
    """Why the connector refuses a declared note, or None when it takes it: anything but
    one line of printable text of at most `NOTE_MAX_CHARS` characters."""
    if (not isinstance(note, str) or not note.strip() or len(note) > NOTE_MAX_CHARS
            or any(not ch.isprintable() for ch in note)):
        return f"its note isn't one line of at most {NOTE_MAX_CHARS} characters"
    return None


def reply_problem(provider: object) -> str | None:
    """Why the connector refuses an interface-9 reply-line declaration, or None."""
    key = getattr(provider, "reply_key", None)
    line = getattr(provider, "reply_line", None)
    if key is None and line is None:
        return None
    if (not isinstance(key, str)
            or re.fullmatch(REPLY_KEY_PATTERN, key, flags=re.ASCII) is None):
        return f"its reply key isn't a short name ({REPLY_KEY_PATTERN})"
    if key in RESERVED_KEYS:
        return "its reply key is reserved by the connector"
    if not callable(line):
        return "its reply line can't be called"
    return None


def reply_line_problem(line: object) -> str | None:
    """Why the connector adds nothing for what a `reply_line` returned, or None: it isn't
    text, it holds a line break of any kind, it is longer than `REPLY_LINE_MAX_CHARS`, or
    nothing in it is visible once it is scrubbed."""
    from .scrub import scrub_text

    if not isinstance(line, str):
        return "it didn't return text or nothing"
    if len(line) > REPLY_LINE_MAX_CHARS:
        return f"its line is over {REPLY_LINE_MAX_CHARS} characters"
    if line and line.splitlines() != [line]:
        return "it returned more than one line"
    if not any(unicodedata.category(ch)[0] in "LNPS" and ch not in _BLANK
               for ch in scrub_text(line)):
        return "its line shows nothing"
    return None


def refused_field(fields: Mapping[str, Any], forbidden: frozenset[str] = FORBIDDEN
                  ) -> str | None:
    """The first field name of `forbidden` that `fields` holds as a key at any depth of
    nested mappings and lists, or None."""
    stack: list[Any] = [fields]
    while stack:
        value = stack.pop()
        if isinstance(value, Mapping):
            for key, inner in value.items():
                if isinstance(key, str) and key.lower() in forbidden:
                    return key
                stack.append(inner)
        elif isinstance(value, (list, tuple)):
            stack.extend(value)
    return None


@dataclass(eq=False)
class Ctx:
    """What the connector gives one tool call. A provider reads it and never builds one.

    - `grant_id` and `grant_label`: the sign-in or key the call came through;
    - `grant_identity` (interface 8): the identity that grant acts as, or None;
    - `request_id`: the call's id, which its log row carries;
    - `after_answer(fn)`: `fn(written)` runs once the answer's fate is known, `written`
      True when the answer's last byte went to the server without an error, False when
      writing it failed, no answer was written, the caller hung up first, or the call
      raised or answered an error (the module's text above has the whole rule). A caller
      that hangs up also cancels the call: the tool sees `CancelledError` at its next
      await. `fn` may be a coroutine function;
    - `tracks()`: declares that the call records its effects with `did`;
    - `did(text, key=None)`: records one scrubbed line of work already done. A later line
      with the same key replaces it; a line without a key is added. The host keeps at
      most `NOTE_MAX_CHARS` characters of each line and at most 16 keyless lines,
      followed by one omission line when there were more;
    - `log(**fields)`: adds fields to the call's log row. A field name the log refuses
      (`FORBIDDEN`, at any depth), or one the connector writes itself (`HOST_FIELDS`),
      raises `ValueError` naming it, and nothing is added.
    """

    grant_id: str | None
    grant_label: str | None
    request_id: str
    _after: list[Callable[[bool], Any]] = field(default_factory=list, repr=False)
    _fields: dict[str, Any] = field(default_factory=dict, repr=False)
    _tracked: list[bool] = field(default_factory=lambda: [False], repr=False)
    _did: dict[object, str] = field(default_factory=dict, repr=False)
    _did_keyless: list[int] = field(default_factory=lambda: [0], repr=False)
    grant_identity: str | None = None
    #: Whether the grant is a key or names an identity (the connector's own).
    _bound: bool = field(default=False, repr=False)

    def after_answer(self, fn: Callable[[bool], Any]) -> None:
        if not callable(fn):
            raise TypeError("after_answer takes a function of one argument, written")
        self._after.append(fn)

    def tracks(self) -> None:
        """Declare that this call records each effect that a restart must report."""
        self._tracked[0] = True

    def did(self, text: str, key: object | None = None) -> None:
        """Record one bounded line of work this call has already done."""
        from .scrub import scrub_text

        if not isinstance(text, str):
            raise TypeError("did takes text")
        line = " ".join(scrub_text(text).split())[:NOTE_MAX_CHARS]
        if not line:
            raise ValueError("did takes a nonempty line")
        if key is not None:
            self._did[key] = line
            return
        if self._did_keyless[0] < _DID_MAX_LINES:
            self._did[object()] = line
            self._did_keyless[0] += 1
        elif self._did_keyless[0] == _DID_MAX_LINES:
            self._did[object()] = _DID_OVERFLOW
            self._did_keyless[0] += 1

    def log(self, **fields: Any) -> None:
        bad = refused_field(fields)
        if bad is not None:
            raise ValueError(f"the call log refuses the field {bad!r}")
        owned = sorted(HOST_FIELDS.intersection(fields))
        if owned:
            raise ValueError(f"the call log's field {owned[0]!r} is the connector's own")
        self._fields.update(fields)


class Limit:
    """How many calls of one provider run at once, how long a call waits for a place, and
    how long it may run: `at_once` calls, a wait of `wait_s` seconds, `call_s` seconds from
    the call's start. One provider makes one and every tool of it calls `run`.

    It belongs to no event loop: a provider's `Limit` is made at import and serves every
    loop the process runs."""

    def __init__(self, *, at_once: int = LIMIT_AT_ONCE, wait_s: float = LIMIT_WAIT_S,
                 call_s: float = LIMIT_CALL_S):
        if at_once < 1:
            raise ValueError("a Limit lets at least one call run")
        self.at_once = at_once
        self.wait_s = wait_s
        self.call_s = call_s
        self._lock = threading.Lock()
        self._held = 0
        self._waiting: collections.deque[tuple[asyncio.AbstractEventLoop, asyncio.Future]] \
            = collections.deque()

    @property
    def held(self) -> int:
        """The places held now, by calls running and by threads that outlived theirs."""
        with self._lock:
            return self._held

    async def run(self, work: Callable[[], Result]) -> Result:
        """`work()` in a thread of its own once a place is free, its `Result` answered; the
        refusal `busy` when no place frees within `wait_s`, `timeout` when `call_s` pass
        from this call's start first."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.call_s
        if not await self._take(loop, min(self.wait_s, self.call_s)):
            return Result.refused("busy", BUSY)
        answered: asyncio.Future = loop.create_future()

        def body() -> None:
            try:
                outcome: tuple[bool, Any] = (True, work())
            except BaseException as exc:  # noqa: BLE001 - handed to the call, which raises it
                outcome = (False, exc)
            finally:
                self._release()
            try:
                loop.call_soon_threadsafe(_settle, answered, outcome)
            except RuntimeError:
                pass                    # the loop has closed; nobody waits for the answer

        try:
            threading.Thread(target=body, name="moxi-connector-limit", daemon=True).start()
        except BaseException:
            self._release()
            raise
        try:
            async with asyncio.timeout_at(deadline):
                ok, value = await asyncio.shield(answered)
        except TimeoutError:
            return Result.refused("timeout", TIMEOUT)
        if not ok:
            raise value
        return value

    async def _take(self, loop: asyncio.AbstractEventLoop, wait_s: float) -> bool:
        """Take a place, waiting up to `wait_s` seconds for one. True once taken."""
        with self._lock:
            if self._held < self.at_once and not self._waiting:
                self._held += 1
                return True
            given: asyncio.Future = loop.create_future()
            self._waiting.append((loop, given))
        try:
            async with asyncio.timeout(wait_s):
                return await given
        except TimeoutError:
            return self._abandon(loop, given)    # True: the place came as the wait ended
        except asyncio.CancelledError:
            if self._abandon(loop, given):
                self._release()
            raise

    def _abandon(self, loop: asyncio.AbstractEventLoop, given: asyncio.Future) -> bool:
        """Stop waiting. True when a release had already handed this waiter its place."""
        with self._lock:
            try:
                self._waiting.remove((loop, given))
            except ValueError:
                pass                    # a release chose this waiter
            else:
                return False
        # The release's hand-over has run (the place is ours) or will run on this loop and
        # find the wait cancelled, and pass the place on.
        return given.done() and not given.cancelled()

    def _release(self) -> None:
        """Give a place back: to the longest waiter, else to the pool. Any thread."""
        with self._lock:
            while self._waiting:
                loop, given = self._waiting.popleft()
                try:
                    loop.call_soon_threadsafe(self._give, given)
                except RuntimeError:
                    continue            # that waiter's loop has closed
                return
            self._held -= 1

    def _give(self, given: asyncio.Future) -> None:
        """On the waiter's loop: hand it the place, or pass it on when it stopped waiting."""
        if given.done():
            self._release()
        else:
            given.set_result(True)


def _settle(answered: asyncio.Future, outcome: tuple[bool, Any]) -> None:
    if not answered.done():
        answered.set_result(outcome)


__all__ = ["BUSY", "Ctx", "FORBIDDEN", "GROUP", "Gate", "HOST_FIELDS",
           "IDENTIFIER_MAX_CHARS", "IDENTIFIER_PATTERN", "IDENTITY_KINDS",
           "IDENTITY_PATTERN", "KIND_MAX_CHARS",
           "KIND_PATTERN", "LEVELS", "LIMIT_AT_ONCE", "LIMIT_CALL_S", "LIMIT_WAIT_S",
           "Limit", "NOTE_MAX_CHARS", "Provider", "READING_STATES", "REPLY_KEY_PATTERN",
           "REPLY_LINE_MAX_CHARS", "RESERVED_KEYS", "Reading", "Result",
           "SECTION_KINDS", "SESSION_WORDS", "Section", "StatusRow", "TIMEOUT",
           "TITLE_MAX_CHARS", "TOOL_FAILED", "Tool", "WHY_MAX_CHARS", "check_identifier",
           "check_identity_name", "declares_identity", "filekit", "identifier_component",
           "identity_problem", "note_problem", "refused_field", "reply_line_problem",
           "reply_problem",
           "section_problem"]
