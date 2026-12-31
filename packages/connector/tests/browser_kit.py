"""What the connector's browser tests share: a test shell whose connector page server sees
a fake machine (`fake_door`), the state seeded into the shell's home, and reads of what the
page server answers.

The shell's site holds a `sitecustomize` that, in the connector's page server and nowhere
else, puts `fake_door`'s control socket, units, check, Tailscale and installed modules in
place, each read from the world file a test writes (`World`). The grants file, the
connector's settings, tunnel's record and the call log are the real ones, under the
shell's home, written by a script run with the shell's environment, as a terminal under
that home would (`python`). No test reaches the machine's own connector, tunnel, units or
grants file.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
import time
import weakref
from pathlib import Path
from typing import Any

import pytest

#: Every browser test module's marks. The bound is kept by a thread that, past it, prints
#: every thread's stack and ends the test's process.
MARKS = [pytest.mark.browser, pytest.mark.timeout(240, method="thread"),
         pytest.mark.skipif(not sys.platform.startswith("linux"),
                            reason="the connector's page is checked in a browser on Linux; the "
                                   "Windows and macOS runs are owed")]

TESTS = Path(__file__).resolve().parent

#: The page as the connector announces it. Until the announcement lands, the shell's
#: `sitecustomize` gives it to the connector's announcement in every process of the shell.
PAGE = "moxi_connector.uipage:PAGE"
COMPONENTS = {
    "page": {"script": "page.js", "title": "Connector", "contract": 1, "place": "page",
             "group": "setup", "order": 40,
             "doc": "Whether the door chat apps reach Moxi through is open and working, today's "
                    "calls, who is signed in, who was turned away and what it offers; Shut off, "
                    "Revoke and Check again"},
}

SITECUSTOMIZE = textwrap.dedent('''\
    # Put the tests' fake machine in the connector's page server, and nowhere else.
    import sys

    import moxi_connector.module as _announced

    if getattr(_announced, "PAGE", None) is None:
        _announced.PAGE = {page!r}
        _announced.COMPONENTS = {components!r}

    _argv = list(getattr(sys, "orig_argv", ()))
    if "moxi_ui.loopback.serve" in _argv and _argv[_argv.index("moxi_ui.loopback.serve") + 1:][:1] == ["connector"]:
        sys.path.insert(0, {tests!r})
        import fake_door

        fake_door.install({world!r})
''')


class World:
    """The world file the fakes read, under a site `fake_site` made."""

    def __init__(self, path: Path):
        self.path = path
        self.write()

    def write(self, **said: Any) -> None:
        self.path.write_text(json.dumps(said), encoding="utf-8")


def fake_site(base: Path) -> tuple[Path, World]:
    """A site directory for the shell's `PYTHONPATH` whose `sitecustomize` gives the
    connector's page server the fake machine, and the world it reads."""
    site = base / "site"
    site.mkdir(parents=True)
    world = World(base / "world.json")
    (site / "sitecustomize.py").write_text(
        SITECUSTOMIZE.format(tests=str(TESTS), world=str(world.path), page=PAGE, components=COMPONENTS), encoding="utf-8")
    return site, world


def python(shell, code: str, *args: str) -> str:
    """Runs `code` with the shell's environment and returns what it printed."""
    done = subprocess.run([sys.executable, "-c", code, *args], env=shell.env,
                          cwd=shell.env["HOME"], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise AssertionError(f"the seed script failed ({done.returncode}):\n{done.stdout}{done.stderr}")
    return done.stdout


_SEED = textwrap.dedent('''\
    import json, sys, time
    from pathlib import Path

    from moxi import modules
    from moxi.paths import Layout
    from moxi_connector import calllog, grants

    said = json.loads(sys.argv[1])
    now = time.time()

    config = Layout("connector").config_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(said["config"], encoding="utf-8")

    path = grants.grants_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if said["grants"] is None:
        path.write_text("{ not json", encoding="utf-8")
    else:
        rows = {}
        for gid, row in said["grants"].items():
            rows[gid] = {"client": grants.KEY_CLIENT if row.get("kind") == "key" else "c0ffee00-0000-4000-8000-000000000001",
                         "label": None, "resource": "https://box.tail1234.ts.net/mcp", "kind": "sign-in",
                         "app": None, "identity": None, "made": now - 3600, "used": None,
                         "refreshed": now - 3600, "revoked": None, "revoked_by": None, **row}
            for key in ("made", "used", "revoked"):
                if isinstance(rows[gid][key], (int, float)) and rows[gid][key] < 10 ** 6:
                    rows[gid][key] = now - rows[gid][key]
        clients = {"c0ffee00-0000-4000-8000-000000000001": {
            "registered": now - 7200, "held": True, "secret": "d" * 64,
            "metadata": {"client_name": "Claude", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]}}}
        path.write_bytes(grants.dump({"version": 1, "clients": clients, "grants": rows}))

    log_dir = calllog.calls_dir()
    if log_dir.exists():
        for old in log_dir.glob("*.jsonl"):
            old.unlink()
    log_dir.mkdir(parents=True, exist_ok=True)
    for row in said["log"]:
        t = now - row.pop("ago")
        with (log_dir / f"{calllog.day(t)}.jsonl").open("ab") as fh:
            fh.write((json.dumps({**row, "at": calllog.stamp(t)}) + "\\n").encode())

    if modules.load("tunnel", interface=1).ok:
        import importlib
        record = importlib.import_module("moxi_tunnel.record")
        locks = importlib.import_module("moxi_tunnel.locks")
        with locks.held():
            entry = None
            if said["tunnel"]:
                entry = record.Entry(reach="public", provider="tailscale", host="box.tail1234.ts.net", port=443,
                                     target=8452, state="on")
            record.commit({"connector/mcp": entry})
''')


def seed(shell, *, config: str = "enabled = true\n", grants: dict | None = None, log: list | None = None,
         tunnel: bool = True, unreadable: bool = False) -> None:
    """Writes the connector's settings, its grants file (`unreadable` writes one that
    doesn't parse), the call log (each row's `ago` seconds before now) and, with tunnel
    installed, tunnel's record, holding the connector's Tailscale entry when `tunnel`."""
    python(shell, _SEED, json.dumps({"config": config,
                                     "grants": None if unreadable else (grants or {}),
                                     "log": log or [], "tunnel": tunnel}))


_GRANTS = textwrap.dedent('''\
    import json
    from moxi_connector import grants

    print(json.dumps(grants.Store().view()["grants"]))
''')


def stored_grants(shell) -> dict:
    """The grants file's grants, as the shell's home holds them."""
    return json.loads(python(shell, _GRANTS))


_SWITCH = textwrap.dedent('''\
    from moxi_connector import uipagehandlers
    print(bool(uipagehandlers.read_settings()["enabled"]))
''')


def switch(shell) -> bool:
    """Whether the connector's switch reads on in the shell's home."""
    return python(shell, _SWITCH).strip() == "True"


_TUNNEL = textwrap.dedent('''\
    import importlib
    record = importlib.import_module("moxi_tunnel.record")
    print(record.read().entries.get("connector/mcp") is not None)
''')


def tunnel_entry(shell) -> bool:
    """Whether tunnel's record holds the connector's entry in the shell's home."""
    return python(shell, _TUNNEL).strip() == "True"


#: One signed-in session per shell for the reads a test makes without a browser.
_SESSIONS: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()


def session(shell) -> Any:
    found = _SESSIONS.get(shell)
    if found is None or found.get("/m/ui/api/modules")[0] != 200:
        found = _SESSIONS[shell] = shell.session()
    return found


def get(shell, path: str) -> Any:
    """GET `path` on the connector's page, through the shell, signed in with no browser."""
    status, data = session(shell).request("GET", f"/m/connector/{path}")
    assert status == 200, (path, status, data)
    return data


def fresh(shell) -> None:
    """Ends the connector's page server, so the next request starts one over the world
    written now."""
    def running() -> bool:
        return bool((shell.server("connector") or {}).get("pid"))

    if running():
        shell.kill("connector")
    deadline = time.monotonic() + 30
    while running():
        assert time.monotonic() < deadline
        time.sleep(0.05)  # polling the shell's list, not waiting in a page
