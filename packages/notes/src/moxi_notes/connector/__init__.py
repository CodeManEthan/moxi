"""notes' provider for the connector, the public MCP host: notes' tools and its section of
`startup` in the Claude apps. Offered through one entry point:

    [project.entry-points."moxi.connector.providers"]
    notes = "moxi_notes.connector:PROVIDER"

Only the host loads this package, and nothing else in notes imports it. It uses nothing of
the host but its provider interface, `moxi_connector.provider`. The host comes with the
`connector` extra, so this package reaches it only through `moxi.modules.load("connector",
interface=5)` (`host`), and no import statement in notes names the host's package. When
that interface does not load, importing this package raises `ImportError` with the reason.

The tools reach only the notes root, notes' own `root` setting, under the path rules of
`pathrules`, the host's file kit over that root, and every text they return or file goes
through `moxi_secrets.chat_redact` first.

* `list_notes`, `read_note` and `search_notes` (`tools`, `search`) only read;
  `handoff` (module `handoff`) files a handoff of a chat into the `chat-handoffs`
  folder. All four run under one `Limit` of the host's.
* The keyed `last-handoff` section (`lasthandoff`), titled `Last handoff`, over interface
  4: the newest handoff of the last 7 days for exactly the identifier requested, its
  time, title, path and up to four open items and follow-ups.
* `start(env)` checks the root and the chat redaction, and never raises: a tool refuses
  per call, and the status rows say why.
* `status()` gives two rows: `root`, the notes root or why it can't be read, and
  `redaction`, whether every chat set runs and on which engine.
"""

from __future__ import annotations

import functools
import time
from collections.abc import Mapping

from moxi import modules

from . import handoff, lasthandoff, pathrules
from . import tools as tools_mod
from .host import INTERFACE, MODULE
#: The host's interface that reads what a provider does with a grant's identity: this
#: provider acts as no identity, so its tools answer the same whatever the grant.
IDENTITY_INTERFACE = 8

#: Each schema-bearing tool's text render.
RENDERS = {"list_notes": tools_mod.render_list_notes,
           "read_note": tools_mod.render_read_note,
           "search_notes": tools_mod.render_search_notes,
           handoff.NAME: handoff.render_handoff}


def _no_identity() -> dict[str, str]:
    """`identity="none"` while the host offers `IDENTITY_INTERFACE`; nothing for an older
    host, whose `Provider` has no such field."""
    return {"identity": "none"} if modules.load(MODULE, interface=IDENTITY_INTERFACE).ok else {}


def _interface():
    """The host's provider interface 5. A host that is missing, broken or too old raises
    `ImportError`."""
    found = modules.load(MODULE, interface=INTERFACE)
    if not found.ok or found.api is None:
        raise ImportError(f"notes' connector provider needs the connector module, "
                          f"interface {INTERFACE}: {found.reason or found.state}")
    return found.api


def redaction_problem() -> str | None:
    """Why the chat redaction can't run, or None when every chat set runs: secrets must
    load and redact an empty text to an empty text."""
    try:
        out = pathrules.chat_redact("")
    except pathrules.RedactionOff as exc:
        return str(exc)
    if out != "":
        return "secrets couldn't scan an empty text"
    return None


def _engine() -> str:
    """The engine secrets runs on: `RE2`, or `fallback`."""
    try:
        import moxi_secrets

        # Through the API module's attribute: secrets publishes no engine name.
        return "fallback" if moxi_secrets.engine.re2_module() is None else "RE2"
    except Exception:  # noqa: BLE001 - shown, never raised
        return "unknown"


class Notes:
    """The provider's state for one connector process: the last verdict on the chat
    redaction, which every call refreshes."""

    def __init__(self, api):
        self.api = api
        self.redaction: str | None = None
        self.started = False
        #: At most two calls at once, a third refused `busy` after 5 s, each ended at 20 s.
        self.limit = api.Limit()
        self.tools = tools_mod.Tools(result=api.Result,
                                     check_redaction=self.check_redaction)
        self.handoffs = handoff.Handoffs(api=api, result=api.Result,
                                         check_redaction=self.check_redaction)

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
        from .migration import legacy_count

        row = self.api.StatusRow
        problem = pathrules.root_problem()
        rows = [row("root", "fail", f"{problem}; every tool refuses") if problem
                else row("root", "ok", str(_root_shown()))]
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
        count = legacy_count()
        rows.append(row("legacy-handoffs", "warn" if count else "ok",
                        f"{count} legacy flat handoff(s); migrate them explicitly before "
                        "startup can use them" if count else "no legacy flat handoffs"))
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

    def handoff(self):
        """The coroutine the host calls for `handoff`: the filing under the limit, with
        the sign-in's label for the header, then its call-log fields. A call the limit
        ends answers `handoff.TIMEOUT`."""
        async def call(args, ctx):
            started, fields = time.monotonic(), {}
            work = functools.partial(self.handoffs.handoff, dict(args), fields, started,
                                     by=ctx.grant_label)
            result = await self.limit.run(work)
            if result.refusal in ("busy", "timeout"):
                ctx.log(refusal=result.refusal)     # the work may still be filling fields
                if result.refusal == "timeout":
                    result = self.api.Result.refused("timeout", handoff.TIMEOUT)
            else:
                ctx.log(**fields, refusal=result.refusal)
            return result

        call.__name__ = handoff.NAME
        return call

    def read_section(self, identifier: str):
        """The `last-handoff` section's reading (`lasthandoff.read`)."""
        return lasthandoff.read(self.api.Reading, self.check_redaction, identifier,
                                api=self.api)

    def provider(self):
        api = self.api
        schemas = tools_mod.inputs()
        tools = tuple(api.Tool(name, tools_mod.DESCRIPTIONS[name], schemas[name],
                               self.tool(name), output_schema=tools_mod.OUTPUTS[name],
                               annotations=tools_mod.ANNOTATIONS[name],
                               title=tools_mod.TITLES[name])
                      for name in tools_mod.NAMES)
        tools += (api.Tool(handoff.NAME, handoff.DESCRIPTION, handoff.input_schema(api),
                           self.handoff(), output_schema=handoff.OUTPUT,
                           annotations=handoff.ANNOTATIONS, title=handoff.TITLE),)
        kw = {}
        if hasattr(api, "Section"):
            kw["section"] = api.Section(lasthandoff.KIND, lasthandoff.TITLE,
                                        self.read_section, keyed=True)
        return api.Provider(tools=tools, start=self.start, stop=self.stop,
                            status=self.status, **kw, **_no_identity())


def _root_shown() -> str:
    from .. import api

    return str(api.root())


def build(api=None):
    """A provider over the interface `api` (the host's, by default): `(Notes, Provider)`."""
    notes = Notes(api or _interface())
    return notes, notes.provider()


NOTES, PROVIDER = build()

__all__ = ["INTERFACE", "MODULE", "NOTES", "Notes", "PROVIDER",
           "RENDERS", "build", "redaction_problem"]
