"""rounds' provider for the connector, the public MCP host: the `questions` section of the
connector's own tool `startup`, what waits on the user's answer in rounds, for a new chat
in the Claude apps. It serves no tool. Offered through one entry point:

    [project.entry-points."moxi.connector.providers"]
    rounds = "moxi_rounds.connector:PROVIDER"

Only the host loads this module, and nothing else in rounds imports it. It uses nothing of
the host but its provider interface, reached through `moxi.modules.load("connector",
interface=2)` (`_interface`); no import statement in rounds names the host's package. When
only interface 1 is offered, the provider gives no section and its status row says so.
When neither loads, importing this module raises `ImportError` with the reason.

The section reads `moxi_rounds.api.operator_items()` and nothing else, so it runs no git
and no other process. It shows the open questions and the unruled major decisions, titled
`Questions and decisions for you`, in the shape the connector's interface gives the
`questions` kind: the counts; one line counting the open waiting items and the rulings not
yet shown, which says the waits may be agents' own work, when there are any; the
questions by round, most first; the decisions the same way; a line when logs couldn't be
read; then the newest items, filling what is left of `SECTION_MAX_LINES` lines. A round is named by its slug, with its project only when more
than one project has items; a question on a project's own list by its project.

Every line goes through secrets' `chat_redact`, with sessions' `cut_local` as its step
between passes, so each local path in a question's text is cut to its last segment and
each line is one line. A line that comes back unscanned is dropped and counted. The
section is `off`, with no lines, when secrets can't redact (`NO_SECRETS`) or sessions
can't cut local paths (`NO_CUT`); the `questions` status row says which, and why.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from moxi import modules

from . import listing, log
from .errors import UnfencedTest

#: The host's module name, the interface the section needs, and the one it falls back to.
MODULE = "connector"
INTERFACE = 2
FALLBACK = 1
#: The interfaces of secrets and sessions the section reads them at.
SECRETS_INTERFACE = 1
SESSIONS_INTERFACE = 7

#: The section's kind and its fixed title.
KIND = "questions"
TITLE = "Questions and decisions for you"
#: Why the section is off, as the reading says it.
NO_SECRETS = "secrets can't be checked"
NO_CUT = "local paths can't be cut"
#: The placeholder secrets gives a text it could not scan.
UNSCANNED = "[REDACTED:unscanned]"
#: A section's most lines, the longest line, and what ends a line cut to it.
SECTION_MAX_LINES = 6
LINE_MAX_CHARS = 200
CUT = "…"


class Off(Exception):
    """The section can't be read safely now: `why` is the reading's fixed line, `reason`
    the detail the status row adds."""

    def __init__(self, why: str, reason: str):
        super().__init__(f"{why}: {reason}")
        self.why = why
        self.reason = reason


def _interface() -> tuple[Any, int]:
    """The host's provider interface and its number: 2, else 1. Only the host loads this
    module, so the host is installed whenever this runs; one that offers neither raises
    `ImportError`."""
    found = modules.load(MODULE, interface=INTERFACE)
    if found.ok and found.api is not None:
        return found.api, INTERFACE
    older = modules.load(MODULE, interface=FALLBACK)
    if older.ok and older.api is not None:
        return older.api, FALLBACK
    raise ImportError(f"rounds' connector provider needs the connector module, interface "
                      f"{INTERFACE} or {FALLBACK}: {found.reason or found.state}")


def _load(name: str, interface: int, why: str) -> Any:
    found = modules.load(name, interface=interface)
    if not found.ok or found.api is None:
        raise Off(why, f"the {name} module is {found.state}"
                       + (f" ({found.reason})" if found.reason else ""))
    return found.api


def chat_redact() -> Callable[..., str]:
    """secrets' `chat_redact`, tried on an empty text plain and with a `between` step.
    Raises `Off` with `NO_SECRETS` when secrets is missing or its chat sets can't run."""
    secrets = _load("secrets", SECRETS_INTERFACE, NO_SECRETS)
    redact = getattr(secrets, "chat_redact", None)
    if not callable(redact):
        raise Off(NO_SECRETS, "the secrets module offers no chat_redact")
    try:
        if redact("") != "" or redact("", between=str) != "":
            raise Off(NO_SECRETS, "the chat sets came back unscanned on an empty text")
    except UnfencedTest:
        raise
    except Off:
        raise
    except Exception as exc:  # noqa: BLE001 - any failure means no redaction
        raise Off(NO_SECRETS, f"the chat sets can't run: {type(exc).__name__}") from exc
    return redact


def cut_local() -> Callable[..., str]:
    """sessions' `cut_local`. Raises `Off` with `NO_CUT` when sessions is missing or
    doesn't offer it."""
    sessions = _load("sessions", SESSIONS_INTERFACE, NO_CUT)
    cut = getattr(sessions, "cut_local", None)
    if not callable(cut):
        raise Off(NO_CUT, "the sessions module offers no cut_local")
    return cut


def _operator_items() -> Mapping[str, Any]:
    from . import api

    return api.operator_items()


def _counted(count: int, word: str) -> str:
    if count == 0:
        return f"no {word}s"
    return f"{count} {word}" + ("" if count == 1 else "s")


def _cut(line: str) -> str:
    if len(line) <= LINE_MAX_CHARS:
        return line
    return line[:LINE_MAX_CHARS - len(CUT)] + CUT


def _also(waits: int, not_shown: int, misfiled: int) -> str | None:
    """The line counting the open waiting items and the rulings not yet shown, or None
    when there are neither. It says how many waits are marked as agents' own work."""
    parts = []
    if waits == 1:
        if misfiled == 1:
            parts.append("1 wait, marked as an agent's own work")
        else:
            parts.append("1 wait, which may be an agent's own work")
    elif waits:
        if misfiled == waits:
            parts.append(f"{waits} waits, all marked as agents' own work")
        else:
            marked = f" ({misfiled} marked as such)" if misfiled else ""
            parts.append(f"{waits} waits, which may include agents' own work{marked}")
    if not_shown:
        rulings = "ruling" if not_shown == 1 else "rulings"
        parts.append(f"{not_shown} {rulings} not yet shown to you")
    if not parts:
        return None
    return f"Also {', and '.join(parts)}."


def _by_where(label: str, names: Sequence[str]) -> str:
    """`<label>: a 3, b 1.`: each name with its count, most first, then by name, as many
    as fit one line, the rest counted at the end."""
    ranked = sorted(Counter(names).items(), key=lambda pair: (-pair[1], pair[0]))
    parts = [f"{name} {count}" for name, count in ranked]
    for shown in range(len(parts), 0, -1):
        rest = len(parts) - shown
        line = f"{label}: {', '.join(parts[:shown])}"
        line += f" and {rest} more." if rest else "."
        if len(line) <= LINE_MAX_CHARS:
            return line
    return _cut(f"{label}: {parts[0]} and {len(parts) - 1} more.")


def section_lines(found: Mapping[str, Any], now: str,
                  redact: Callable[[str], str]) -> tuple[list[str], int]:
    """The section's lines from what `operator_items()` gave (`found`), ages as of
    `now`, each line put through `redact`; and how many lines came back unscanned and
    were dropped."""
    questions, decisions = list(found["open"]), list(found["decisions"])
    items = [*questions, *decisions]
    several = len({one["project"] for one in items}) > 1

    def where(one: Mapping[str, Any]) -> str:
        if one["round"] is None:
            return one["project"]
        return one["round"] if several else one["round"].partition("/")[2]

    if items:
        head = [f"{_counted(len(questions), 'question').capitalize()} and "
                f"{_counted(len(decisions), 'decision')} wait on you."]
    else:
        head = ["No questions or decisions wait on you in rounds."]
    also = _also(int(found["waits"]), int(found["not_shown"]),
                 int(found["waits"]) - len(found["jobs"]))
    if also:
        head.append(also)
    if questions:
        head.append(_by_where("Questions", [where(one) for one in questions]))
    if decisions:
        head.append(_by_where("Decisions", [where(one) for one in decisions]))
    unreadable = found["unreadable"]
    if unreadable:
        logs = "round log" if unreadable == 1 else "round logs"
        head.append(f"{unreadable} {logs} couldn't be read, so this list may be short.")

    lines: list[str] = []
    unscanned = 0

    def add(line: str) -> None:
        nonlocal unscanned
        said = redact(line)
        if said == UNSCANNED:
            unscanned += 1
        else:
            lines.append(_cut(said))

    for line in head:
        add(line)
    newest = sorted(items, key=lambda one: one.get("at") or "", reverse=True)
    for one in newest:
        if len(lines) >= SECTION_MAX_LINES:
            break
        age = listing.age(one.get("at"), now)
        age = "age not known" if age == "not known" else f"{age} ago"
        add(f"{where(one)} {one['id']}, {age}: {one.get('text') or ''}".rstrip())
    return lines[:SECTION_MAX_LINES], unscanned


class Questions:
    """The provider's state for one connector process. `items`, `secrets`, `sessions`
    and `now` give `operator_items()`, `chat_redact`, `cut_local` and the time ages are
    read at (a test hands in its own)."""

    def __init__(self, api: Any, interface: int = INTERFACE, *,
                 items: Callable[[], Mapping[str, Any]] = _operator_items,
                 secrets: Callable[[], Callable[..., str]] = chat_redact,
                 sessions: Callable[[], Callable[..., str]] = cut_local,
                 now: Callable[[], str] = log.stamp):
        self.api = api
        self.interface = interface
        self.items = items
        self.secrets = secrets
        self.sessions = sessions
        self.now = now
        self.env: dict[str, str] | None = None

    async def start(self, env: Mapping[str, str]) -> None:
        self.env = dict(env)

    async def stop(self) -> None:
        return None

    def redaction(self) -> Callable[[str], str]:
        """One read's redaction: `chat_redact` with `cut_local`, over the home folder the
        connector's environment names, as its step between passes, each run of
        whitespace made one space first. Raises `Off` when either can't run."""
        redact = self.secrets()
        cut = self.sessions()
        env = self.env

        def between(text: str) -> str:
            return cut(" ".join(text.split()), env)

        return lambda text: redact(text, between=between)

    def read(self):
        """The section's `Reading`: `off` with no lines when redaction or the path cut
        can't run, else the lines and the counts `questions`, `decisions`, `waits`,
        `misfiled`, `not_shown` and `unreadable`."""
        reading = self.api.Reading
        try:
            redact = self.redaction()
        except Off as exc:
            return reading(state="off", why=exc.why)
        found = self.items()
        try:
            lines, unscanned = section_lines(found, self.now(), redact)
        except Off as exc:
            return reading(state="off", why=exc.why)
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 - a redaction that fails mid-read shows nothing
            return reading(state="off", why=NO_SECRETS)
        counts = {"questions": len(found["open"]), "decisions": len(found["decisions"]),
                  "waits": int(found["waits"]), "not_shown": int(found["not_shown"]),
                  "misfiled": int(found["waits"]) - len(found["jobs"]),
                  "unreadable": int(found["unreadable"])}
        return reading(lines=lines, counts=counts, unscanned=unscanned)

    def status(self) -> list[tuple[str, str, str]]:
        """The `questions` row: `warn` when the connector offers no interface 2 or the
        section is off, with why; else `ok`."""
        if self.interface < INTERFACE:
            return [("questions", "warn",
                     f"the connector offers interface {self.interface} only, so rounds "
                     "gives startup no section; it needs moxi-connector 0.1.1 or later")]
        try:
            self.redaction()
        except Off as exc:
            return [("questions", "warn", f"the section is off: {exc.why} ({exc.reason})")]
        return [("questions", "ok", "startup's questions section reads the open questions "
                                    "and decisions, with no git read")]

    def provider(self):
        api = self.api
        if self.interface < INTERFACE:
            return api.Provider(start=self.start, stop=self.stop, status=self.status)
        return api.Provider(start=self.start, stop=self.stop, status=self.status,
                            section=api.Section(KIND, TITLE, self.read))


def build(api: Any = None, interface: int | None = None, **kw: Any):
    """A provider over the interface `api` (the host's, by default), at `interface`:
    `(Questions, Provider)`."""
    if api is None:
        api, found = _interface()
        interface = found if interface is None else interface
    questions = Questions(api, INTERFACE if interface is None else interface, **kw)
    return questions, questions.provider()


QUESTIONS, PROVIDER = build()

__all__ = ["CUT", "FALLBACK", "INTERFACE", "KIND", "LINE_MAX_CHARS", "MODULE", "NO_CUT",
           "NO_SECRETS", "Off", "PROVIDER", "QUESTIONS", "Questions", "SECTION_MAX_LINES",
           "TITLE", "UNSCANNED", "build", "chat_redact", "cut_local", "section_lines"]
