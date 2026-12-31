"""What the connector's browser tests put in its page server in place of the machine: a
control socket, the units the switch writes, the check's requests, Tailscale inside tunnel,
and which modules are installed, each answered from a JSON file the test writes (`WORLD`).

`browser_kit`'s `sitecustomize` calls `install` in the connector's page server and nowhere
else. The file is read again on every call, so a test changes what the server sees by
writing it, and the page server keeps nothing of a world but the fake Tailscale's config,
made when the server starts: a test that needs a fresh one ends the server
(`shell.kill("connector")`). No call here reaches a real connector, socket, unit, tunnel
or grants file; every file the page server writes is under the test shell's home.

The world's keys, each optional:

- `server`: `answers` (the default), `nobody` or `unknown`, what the control socket gives;
  `status`, the status an answering server gives; with `stops` (true by default) a server
  that answers reads `nobody` once the switch reads off, as one that stopped.
- `check`: the check's steps, `[name, passed, status]` each, in place of its requests.
- `units`: `ok` (the default) or `failed`, what the units the switch writes do.
- `tailscale`: `remove_fails`, the name of the tunnel error a remove raises (`ApplyError`,
  `ReadError`), and `half`, a remove that takes the port's config away before it raises.
- `installed`: the only modules the page server finds installed, as on a small install.
- `elsewhere`: ui's line for a page server whose environment differs from the terminal's.
"""

from __future__ import annotations

import copy
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

HOST = "box.tail1234.ts.net"
PORT = 443
TARGET = 8452
URL = f"https://{HOST}"

WORLD: Path | None = None


def world() -> dict[str, Any]:
    assert WORLD is not None
    return json.loads(WORLD.read_text(encoding="utf-8"))


def live() -> dict:
    """Tailscale's serve config that holds the connector's entry."""
    hp = f"{HOST}:{PORT}"
    return {"TCP": {str(PORT): {"HTTPS": True}},
            "Web": {hp: {"Handlers": {"/": {"Proxy": f"http://127.0.0.1:{TARGET}"}}}},
            "AllowFunnel": {hp: True}}


EMPTY = {"TCP": {}, "Web": {}, "AllowFunnel": {}}


class FakeTailscale:
    """Tailscale as tunnel reads and changes it: a serve config in memory."""

    name = "tailscale"

    def __init__(self, said: dict[str, Any]):
        self.serve = live()
        self.said = said

    def _error(self) -> BaseException | None:
        name = self.said.get("remove_fails")
        if not name:
            return None
        return getattr(importlib.import_module("moxi_tunnel.errors"), name)("the fake Tailscale refused")

    def serve_config(self, *, fresh: bool = False) -> dict:
        return copy.deepcopy(self.serve)

    def remove(self, entry) -> None:
        error = self._error()
        if error is not None:
            if self.said.get("half"):
                self.serve = copy.deepcopy(EMPTY)
            raise error
        self.serve = copy.deepcopy(EMPTY)

    def host(self, entry=None) -> str:
        return HOST

    def __getattr__(self, name):
        raise AssertionError(f"tunnel asked the fake Tailscale for {name}")


def status(**parts: Any) -> dict[str, Any]:
    """What an answering server gives as its status."""
    base = {"pid": 4242, "url": URL, "providers": [
        {"module": "comms", "state": "started", "why": None, "tools": ["agents", "send"]}],
        "clashes": {}, "withheld": [], "tools": [
            {"name": "agents", "provider": "comms", "title": "List your agents"},
            {"name": "send", "provider": "comms", "title": "Send a message"}],
        "rows": [["comms", "ok", "fine"]], "gates": ["terminal"]}
    return {**base, **parts}


def install(path: str) -> None:
    """Put the fakes in place in this page server, over the world in `path`."""
    global WORLD
    WORLD = Path(path)

    import moxi.config
    from moxi import ipc, modules
    from moxi_connector import checks, probe
    from moxi_connector import uipagehandlers as reads

    real_load = modules.load

    def load(name: str, *args: Any, **kw: Any) -> Any:
        kept = world().get("installed")
        if kept is not None and name not in kept:
            return real_load("moxi-test-absent-module", *args, **kw)
        return real_load(name, *args, **kw)

    modules.load = load

    def ask(method: str, params: object = None, *, wait: float | None = None) -> object:
        said = world()
        server = said.get("server", "answers")
        if server == "answers" and said.get("stops", True) and not bool(reads.read_settings()["enabled"]):
            server = "nobody"
        if server == "nobody":
            raise ipc.NotServing("nobody listens")
        if server == "unknown" or method != "status":
            raise ipc.IpcError("no answer in time")
        return said.get("status") or status()

    checks.ask = ask

    def run(origin: Any, **kw: Any) -> list[Any]:
        steps = world().get("check") or [["register", True, None], ["reach", True, 200], ["unsigned", True, 401]]
        return [probe.Step(name, passed=passed, text=name, status=got) for name, passed, got in steps]

    probe.run = run

    def apply_units(module: str, key: str, **kw: Any) -> list[Any]:
        return [SimpleNamespace(ok=world().get("units", "ok") == "ok")]

    moxi.config.apply_units = apply_units

    reads.elsewhere = lambda: world().get("elsewhere")

    found = real_load("tunnel", interface=1)
    if found.ok:
        provider = importlib.import_module("moxi_tunnel.provider")
        fake = FakeTailscale(world().get("tailscale") or {})
        real_get = provider.get
        provider.get = lambda name, **kw: fake if name == "tailscale" else real_get(name, **kw)
