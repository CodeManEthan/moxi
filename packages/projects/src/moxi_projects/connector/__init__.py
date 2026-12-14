"""projects' provider for the connector, the public MCP host: three read-only tools over
the projects the chat may read. Offered through one entry point:

    [project.entry-points."moxi.connector.providers"]
    projects = "moxi_projects.connector:PROVIDER"

Only the host loads this package, and nothing else in projects imports it. It uses nothing
of the host but its provider interface, reached only through
`moxi.modules.load("connector", interface=5)` (`host`), whose `filekit` holds the path
rules, the safe read, the walk and the search. When that interface does not load,
importing this package raises `ImportError` with the reason.

* `list_files`, `read_file` and `search_files` (`tools`) read only the roots of the
  projects `chat.read` names in projects' config, judged by the kit against every root that
  blocks (`served`), and every text they return goes through secrets' `chat_redact`
  first, secrets reached at each call through `moxi.modules.load("secrets", interface=1)`
  (`secrets_api`): a secrets module that doesn't load keeps every read closed. All three
  run under one `Limit` of the host's.
* `start(env)` checks the chat redaction, and never raises: a tool refuses per call, and
  the status rows say why.
* `status()` gives two rows: `projects`, the served keys or why a key isn't served and
  what a block doesn't reach, and `redaction`, whether every chat set runs and on which
  engine.
"""

from __future__ import annotations

import functools
import time
from collections.abc import Mapping

from moxi import modules

from .. import settings
from . import served
from . import tools as tools_mod
from .host import API, INTERFACE, KIT, MODULE

#: Each tool's text render.
RENDERS = {"list_files": tools_mod.render_list_files,
           "read_file": tools_mod.render_read_file,
           "search_files": tools_mod.render_search_files}

#: What the `projects` row says when no project is open.
NONE_OPEN = "none open; moxi config set projects chat.read --add KEY opens one"


#: The host's interface that reads what a provider does with a grant's identity: this
#: provider acts as no identity, so its tools answer the same whatever the grant.
IDENTITY_INTERFACE = 8
#: The secrets interface the provider asks for.
SECRETS_INTERFACE = 1


class SecretsMissing(Exception):
    """The secrets module doesn't load; the message says why."""


def secrets_api():
    """secrets' API, `moxi.modules.load("secrets", interface=1)`. Raises `SecretsMissing`
    when it doesn't load."""
    found = modules.load("secrets", interface=SECRETS_INTERFACE)
    if not found.ok or found.api is None:
        raise SecretsMissing(f"the secrets module is {found.state}"
                             + (f" ({found.reason})" if found.reason else ""))
    return found.api


def chat_redact(text: str) -> str:
    """secrets' `chat_redact(text)`, looked up at each call."""
    return secrets_api().chat_redact(text)


def is_secret_path(rel: str) -> bool:
    """secrets' `is_secret_path(rel)`, looked up at each call."""
    return secrets_api().is_secret_path(rel)


#: secrets' two calls, as the kit takes them.
SECRETS = KIT.Secrets(chat_redact=chat_redact, is_secret_path=is_secret_path)


def redaction_problem() -> str | None:
    """Why the chat redaction can't run, or None when every chat set runs: secrets must
    load and redact an empty text to an empty text."""
    try:
        out = SECRETS.redact("")
    except KIT.RedactionOff as exc:
        return str(exc)
    if out != "":
        return "secrets couldn't scan an empty text"
    return None


def _engine() -> str:
    """The engine secrets runs on: `RE2`, or `fallback`."""
    try:
        return "fallback" if secrets_api().engine.re2_module() is None else "RE2"
    except Exception:  # noqa: BLE001 - shown, never raised
        return "unknown"


def projects_row(row):
    """The `projects` status row: the served keys and their roots, or why the config
    fails, a key isn't served or a block reaches nothing."""
    try:
        chat = settings.read()
    except Exception as exc:  # noqa: BLE001 - shown, never raised
        return row("projects", "fail", f"projects' config fails its check ({exc}); every "
                                       "tool refuses bad-config")
    try:
        view = served.look(chat, SECRETS)
    except KIT.RedactionOff:
        return row("projects", "fail", "the chat's projects can't be judged while secrets "
                                       "can't run; every tool refuses")
    shown = (", ".join(f"{r.label} ({r.path})" for r in view.roots())
             if view.served else NONE_OPEN)
    fails = [p.text for p in view.problems if p.level == served.FAIL]
    warns = [p.text for p in view.problems if p.level == served.WARN]
    if fails:
        return row("projects", "fail", "; ".join([*fails, *warns, f"serving {shown}"]))
    if warns:
        return row("projects", "warn", "; ".join([*warns, f"serving {shown}"]))
    return row("projects", "ok", shown if not view.served else f"serving {shown}")


class Files:
    """The provider's state for one connector process: the last verdict on the chat
    redaction, which every call refreshes."""

    def __init__(self, api):
        self.api = api
        self.redaction: str | None = None
        self.started = False
        #: At most two calls at once, a third refused `busy` after 5 s, each ended at 20 s.
        self.limit = api.Limit()
        self.tools = tools_mod.Tools(result=api.Result,
                                     check_redaction=self.check_redaction,
                                     secrets=SECRETS)

    def check_redaction(self) -> str | None:
        """Run the chat redaction's check now and keep its verdict for `status`."""
        self.redaction = redaction_problem()
        return self.redaction

    async def start(self, env: Mapping[str, str]) -> None:
        import asyncio

        try:
            await asyncio.to_thread(self.check_redaction)
        except Exception as exc:  # noqa: BLE001 - a start never raises; the row says why
            self.redaction = f"{type(exc).__name__}: {exc}"
        self.started = True

    async def stop(self) -> None:
        return None

    def status(self):
        row = self.api.StatusRow
        rows = [projects_row(row)]
        if not self.started:
            rows.append(row("redaction", "warn", "not checked yet: the provider hasn't "
                                                 "started"))
        elif self.redaction is not None:
            rows.append(row("redaction", "fail",
                            f"a chat set can't run ({self.redaction}); every tool refuses"))
        elif _engine() == "fallback":
            rows.append(row("redaction", "warn",
                            "the chat sets load, on the fallback engine: a long text may "
                            "come back unscanned and is then refused"))
        else:
            rows.append(row("redaction", "ok", f"the chat sets load, on {_engine()}"))
        return rows

    def tool(self, name: str):
        """The coroutine the host calls for the tool `name`: its work under the limit,
        then its call-log fields."""
        work = getattr(self.tools, name)

        async def call(args, ctx):
            started, fields = time.monotonic(), {}
            result = await self.limit.run(functools.partial(work, dict(args), fields,
                                                            started))
            if result.refusal in ("busy", "timeout"):
                ctx.log(refusal=result.refusal)     # the work may still be filling fields
            else:
                ctx.log(**fields, refusal=result.refusal)
            return result

        call.__name__ = name
        return call

    def provider(self):
        api = self.api
        schemas = tools_mod.inputs()
        tools = tuple(api.Tool(name, tools_mod.DESCRIPTIONS[name], schemas[name],
                               self.tool(name), output_schema=tools_mod.OUTPUTS[name],
                               annotations=tools_mod.ANNOTATIONS[name],
                               title=tools_mod.TITLES[name])
                      for name in tools_mod.NAMES)
        return api.Provider(tools=tools, start=self.start, stop=self.stop,
                            status=self.status, **_no_identity())


def _no_identity() -> dict[str, str]:
    """`identity="none"` while the host offers `IDENTITY_INTERFACE`; nothing for an older
    host, whose `Provider` has no such field."""
    return {"identity": "none"} if modules.load(MODULE, interface=IDENTITY_INTERFACE).ok else {}


def build(api=None):
    """A provider over the interface `api` (the host's, by default): `(Files, Provider)`."""
    files = Files(api or API)
    return files, files.provider()


FILES, PROVIDER = build()

__all__ = ["FILES", "Files", "INTERFACE", "MODULE", "PROVIDER", "RENDERS", "SECRETS",
           "build", "projects_row", "redaction_problem"]
