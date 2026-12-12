"""The launcher's provider for the connector, Moxi's public MCP host: the `work` section of
the connector's own tool `startup`, which tells a new chat in the Claude apps which agent
sessions run now, in which projects. It serves no tools. Offered through one entry point:

    [project.entry-points."moxi.connector.providers"]
    launcher = "moxi_launcher.connector:PROVIDER"

Only the host loads this module, and nothing else in the launcher imports it. It reaches
the host through `moxi.modules.load("connector", interface=2)` (`_interface`); no import
statement names the host's package. A host that offers only interface 1 gets a provider
with no section, whose `section` status row says so. When neither loads, importing this
module raises `ImportError` with the reason.

The section reads `api.running()`, the live launches only, and gives:

1. how many sessions run now, in how many projects (`8 sessions run now in 2 projects.`);
2. one line per project with sessions, most sessions first, up to `GROUPS` of them, each
   naming up to `NAMES` sessions by comms identity, else by launch name (`webshop:
   planner, builder, reviewer, tester and 2 more.`). Launches with no
   project key are listed under `no project`;
3. when more projects run, one line saying how many more.

With nothing running it gives one line saying so. Its counts are `sessions` and
`projects` (projects with a key; `no project` isn't one).

Each line is built whole and then put through secrets' `chat_redact`, reached through
`moxi.modules.load("secrets", interface=1)`, so the redaction sees the line exactly as it
goes out. A project line longer than `LINE_MAX_CHARS` once redacted names fewer sessions,
down to one. A line that comes back unscanned is dropped and counted. When secrets is
missing or a chat set can't run, the section is `off` with no lines, and the `redaction`
status row says why.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from typing import Any

from moxi import modules

#: The host's module name, the interface the section needs and the one it falls back to.
MODULE = "connector"
INTERFACE = 2
FALLBACK_INTERFACE = 1
#: The host's interface that reads what a provider does with a grant's identity: this
#: provider acts as no identity, so its tools answer the same whatever the grant.
IDENTITY_INTERFACE = 8
#: The secrets interface the redaction asks for.
SECRETS_INTERFACE = 1

#: The section's kind and its fixed title.
KIND = "work"
TITLE = "Agent sessions running"
#: Why the section is off when secrets can't redact.
OFF_WHY = "secrets can't be checked"
#: How many projects get a line, and how many sessions a project's line names.
GROUPS = 4
NAMES = 4
#: The longest line the connector shows uncut.
LINE_MAX_CHARS = 200
#: The label of the launches with no project key.
NO_PROJECT = "no project"
#: What `chat_redact` returns for a text it couldn't scan.
UNSCANNED = "[REDACTED:unscanned]"


class Off(Exception):
    """Secrets can't redact for a chat now; `reason` says why."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _load_secrets() -> Any:
    found = modules.load("secrets", interface=SECRETS_INTERFACE)
    if not found.ok or found.api is None:
        raise Off(f"the secrets module is {found.state}"
                  + (f" ({found.reason})" if found.reason else ""))
    return found.api


def redactor(load: Callable[[], Any] = _load_secrets) -> Callable[[str], str]:
    """Secrets' `chat_redact`, once it has redacted an empty text. Raises `Off` when
    secrets or a chat set can't run."""
    secrets = load()
    chat_redact = getattr(secrets, "chat_redact", None)
    if not callable(chat_redact):
        raise Off("the secrets module offers no chat_redact")
    try:
        empty = chat_redact("")
    except Exception as exc:  # noqa: BLE001 - any failure means no redaction
        raise Off(f"the chat sets can't run: {exc}") from exc
    if empty != "":
        raise Off("the chat sets came back unscanned on an empty text")
    return chat_redact


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _listed(names: Sequence[str], more: int) -> str:
    """`a, b and c`, or `a, b, c and 2 more`."""
    if more:
        return ", ".join(names) + f" and {more} more"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _count_line(sessions: int, keyed: int, unkeyed: int, projects: int) -> str:
    runs = _plural(sessions, "session runs", "sessions run")
    if not unkeyed:
        return f"{runs} now in {_plural(projects, 'project', 'projects')}."
    if not keyed:
        return f"{runs} now, in no project."
    return (f"{runs} now: {keyed} in {_plural(projects, 'project', 'projects')} and "
            f"{unkeyed} in no project.")


def _more_line(projects: int, *, no_project: bool) -> str:
    more = f"And {_plural(projects, 'more project', 'more projects')}"
    if projects and no_project:
        return f"{more}, and sessions in no project."
    if projects:
        return f"{more}."
    return "And sessions in no project."


def groups(runs: Iterable[Any]) -> list[tuple[str | None, list[str]]]:
    """The running launches by project key, each with its sessions' names in the order
    given: most sessions first, then projects with a key before `no project`, then by
    key."""
    found: dict[str | None, list[str]] = {}
    for run in runs:
        name = _one_line(run.identity or run.name or run.request_id)
        found.setdefault(run.project_key or None, []).append(name)
    return sorted(found.items(), key=lambda kv: (-len(kv[1]), kv[0] is None, kv[0] or ""))


class Launcher:
    """The provider's state for one connector process. `running` gives the live launches
    and `load_secrets` secrets' API (a test hands in its own)."""

    def __init__(self, api, *, interface: int = INTERFACE,
                 running: Callable[[], Sequence[Any]] | None = None,
                 load_secrets: Callable[[], Any] = _load_secrets):
        self.api = api
        self.interface = interface
        self._running = running
        self._load_secrets = load_secrets

    def running(self) -> Sequence[Any]:
        if self._running is not None:
            return self._running()
        from . import api as launcher_api

        return launcher_api.running(live_only=True)

    def read(self):
        """The section's `Reading`: off when secrets can't redact; raises when the launch
        log can't be read, so the section shows it couldn't be."""
        reading = self.api.Reading
        try:
            redact = redactor(self._load_secrets)
        except Off:
            return reading(state="off", why=OFF_WHY)
        found = groups(self.running())
        sessions = sum(len(names) for _, names in found)
        projects = sum(1 for key, _ in found if key is not None)
        unkeyed = sum(len(names) for key, names in found if key is None)
        counts = {"sessions": sessions, "projects": projects}

        lines: list[str] = []
        unscanned = 0
        try:
            planned: list[str | tuple[str, list[str]]] = []
            if not sessions:
                planned.append("No agent sessions run now.")
            else:
                planned.append(_count_line(sessions, sessions - unkeyed, unkeyed, projects))
                planned.extend((key or NO_PROJECT, names) for key, names in found[:GROUPS])
                hidden = found[GROUPS:]
                if hidden:
                    planned.append(_more_line(sum(1 for key, _ in hidden if key is not None),
                                              no_project=None in [key for key, _ in hidden]))
            for plan in planned:
                line = (redact(plan) if isinstance(plan, str)
                        else self._group_line(plan[0], plan[1], redact))
                if line == UNSCANNED:
                    unscanned += 1
                else:
                    lines.append(line)
        except Exception:  # noqa: BLE001 - a chat set that fails mid-read turns it off
            return reading(state="off", why=OFF_WHY)
        return reading(lines=lines, counts=counts, unscanned=unscanned)

    @staticmethod
    def _group_line(label: str, names: list[str], redact: Callable[[str], str]) -> str:
        """`<label>: <names>.`, redacted whole, naming fewer sessions until it fits."""
        out = UNSCANNED
        for shown in range(min(len(names), NAMES), 0, -1):
            out = redact(f"{label}: {_listed(names[:shown], len(names) - shown)}.")
            if out == UNSCANNED or len(out) <= LINE_MAX_CHARS:
                return out
        return out

    def status(self):
        rows = []
        if self.interface < INTERFACE:
            rows.append(self.api.StatusRow(
                "section", "warn", f"the connector offers no interface {INTERFACE}, so "
                                   "startup gets no work section"))
            return rows
        try:
            redactor(self._load_secrets)
        except Off as exc:
            rows.append(self.api.StatusRow("redaction", "fail",
                                           f"{exc.reason}; the work section is off"))
        else:
            rows.append(self.api.StatusRow("redaction", "ok", "the chat sets load"))
        return rows

    def provider(self):
        api = self.api
        if self.interface < INTERFACE:
            return api.Provider(status=self.status, **_no_identity())
        return api.Provider(status=self.status,
                            section=api.Section(KIND, TITLE, self.read), **_no_identity())


def _no_identity() -> dict[str, str]:
    """`identity="none"` while the host offers `IDENTITY_INTERFACE`; nothing for an older
    host, whose `Provider` has no such field."""
    return {"identity": "none"} if modules.load(MODULE, interface=IDENTITY_INTERFACE).ok else {}


def _interface() -> tuple[Any, int]:
    """The host's provider interface and its number: 2, else 1. Only the host loads this
    module, so the host is installed whenever this runs; one that is missing, broken or
    lacks both raises `ImportError`."""
    found = modules.load(MODULE, interface=INTERFACE)
    if found.ok and found.api is not None:
        return found.api, INTERFACE
    fallback = modules.load(MODULE, interface=FALLBACK_INTERFACE)
    if fallback.ok and fallback.api is not None:
        return fallback.api, FALLBACK_INTERFACE
    raise ImportError(f"the launcher's connector provider needs the connector module, "
                      f"interface {INTERFACE}: {found.reason or found.state}")


def build(api=None, *, interface: int = INTERFACE, **kw):
    """A provider over the interface `api` (the host's, by default): `(Launcher,
    Provider)`."""
    if api is None:
        api, interface = _interface()
    launcher = Launcher(api, interface=interface, **kw)
    return launcher, launcher.provider()


LAUNCHER, PROVIDER = build()

__all__ = ["INTERFACE", "KIND", "LAUNCHER", "MODULE", "PROVIDER", "TITLE", "Launcher",
           "Off", "build", "groups", "redactor"]
