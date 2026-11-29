"""comms' provider for the connector, the public MCP host: comms' four tools in the Claude
apps, the identity they send and receive as, comms' `mail` section of the host's
`startup` tool, and the mint gate for the host's sign-in codes. Offered through one entry
point:

    [project.entry-points."moxi.connector.providers"]
    comms = "moxi_comms.connector:PROVIDER"

Only the host loads this package, and nothing else in comms imports it. It uses nothing
of the host but its provider interface, `moxi_connector.provider`, what a provider builds
on. The host comes with the `connector` extra, an optional module, so this package reaches
it only through `moxi.modules.load("connector", interface=2)` (`_interface`), and no
import statement in comms names the host's package. A host that offers only interface 1
is loaded at 1, and the provider serves its tools without a section. When neither load
works, importing this package raises `ImportError` with the reason.

* `start(env)` reads `[connector]` from comms' config, provisions the identity as a
  standing name when it is missing, and binds it as the adapter kind `connector` (`link`).
* `stop()` closes the binding; the daemon puts the mail it held back to waiting.
* `status()` says whether the identity is bound, and names the holder when it isn't, and
  why the `mail` section is off when secrets can't redact it.
* `read_mail()` is the `mail` section's read (`mail`), given under interface 2.
* `gate` is comms' mint gate (`gate`).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from moxi import modules

from .. import config as config_mod
from . import gate as gate_mod
from . import mail as mail_mod
from . import tools as tools_mod
from .link import Link

log = logging.getLogger("comms.connector")

#: The host's module name, the interface this provider is written against, and the older
#: one it falls back to, which has no sections.
MODULE = "connector"
INTERFACE = 2
OLDER_INTERFACE = 1

#: Each tool's structured-value render, for the connector contract's provider tests.
RENDERS = tools_mod.RENDERS


def _interface():
    """The host's provider interface, `moxi.modules.load("connector", interface=2).api`,
    else interface 1's when the host offers only that. Only the host loads this package,
    so the host is installed whenever this runs; a host that is missing, broken or offers
    neither raises `ImportError`."""
    found = modules.load(MODULE, interface=INTERFACE)
    if found.ok and found.api is not None:
        return found.api
    older = modules.load(MODULE, interface=OLDER_INTERFACE)
    if older.ok and older.api is not None:
        return older.api
    raise ImportError(f"comms' connector provider needs the connector module, "
                      f"interface {INTERFACE} or {OLDER_INTERFACE}: "
                      f"{found.reason or found.state}")


def has_sections(api) -> bool:
    """True when `api` is interface 2 or later, which carries `Section` and `Reading`."""
    return getattr(api, "Section", None) is not None


class Comms:
    """The provider's state for one connector process: the config read at start, the
    link and the tools. `make_link` builds the link (a test hands in its own roots)."""

    def __init__(self, api, *, make_link=None, record=None):
        self.api = api
        self.make_link = make_link or Link
        self.record = record
        self.link: Link | None = None
        self.tools: tools_mod.Tools | None = None
        self.config: config_mod.ConnectorConfig | None = None

    async def start(self, env: Mapping[str, str]) -> None:
        import asyncio

        cfg = config_mod.load(dict(env))
        self.config = cfg.connector
        link = self.make_link(cfg.connector.identity, operator=cfg.provision.operator)
        self.link = link
        self.tools = tools_mod.Tools(
            link, result=self.api.Result, on_refused=self.api.Result.refused,
            wait_default_s=cfg.connector.wait_default_s, wait_max=cfg.connector.wait_max_s,
            record=self.record, env=dict(env))
        await asyncio.to_thread(link.start)

    async def stop(self) -> None:
        import asyncio

        if self.link is not None:
            await asyncio.to_thread(self.link.stop)

    def status(self):
        rows = ([("identity", "warn", "not started")] if self.link is None
                else list(self.link.status()))
        if has_sections(self.api):
            _redact, why = mail_mod.redaction()
            if why is not None:
                rows.append(("mail section", "warn",
                             f"off, startup shows no mail: secrets can't be checked ({why})"))
        return [self.api.StatusRow(*row) for row in rows]

    def read_mail(self):
        """The `mail` section's read: a `Reading` of the link's pending mail."""
        return mail_mod.read(self.link, self.api.Reading)

    def tool(self, name: str):
        async def call(args, ctx):
            if self.tools is None:
                return self.api.Result.refused("offline", tools_mod.OFFLINE_TEXT)
            return await getattr(self.tools, name)(args, ctx)
        call.__name__ = name
        return call

    def provider(self):
        api = self.api
        schemas = tools_mod.inputs()
        extra = ({"section": api.Section(mail_mod.KIND, mail_mod.TITLE, self.read_mail)}
                 if has_sections(api) else {})
        return api.Provider(
            tools=tuple(api.Tool(name, tools_mod.DESCRIPTIONS[name], schemas[name],
                                 self.tool(name), output_schema=tools_mod.OUTPUTS[name],
                                 annotations=tools_mod.ANNOTATIONS[name],
                                 title=tools_mod.TITLES[name])
                        for name in tools_mod.NAMES),
            start=self.start, stop=self.stop, status=self.status,
            gate=api.Gate(peer=gate_mod.peer, shell=gate_mod.shell), **extra)


def build(api=None, **kw):
    """A provider over the interface `api` (the host's, by default): `(Comms, Provider)`."""
    comms = Comms(api or _interface(), **kw)
    return comms, comms.provider()


COMMS, PROVIDER = build()

__all__ = ["COMMS", "Comms", "INTERFACE", "MODULE", "OLDER_INTERFACE", "PROVIDER",
           "RENDERS", "build", "has_sections"]
