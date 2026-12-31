"""A fake package with a removal listener, written into the `site` fixture: each call is
recorded, and `hook`, when set, runs inside it."""

from __future__ import annotations

import importlib

GROUP = "moxi.services.removals"

LISTENER = '''
calls = []
hook = None


class Stop(Exception):
    def __init__(self, reason, fix=None):
        super().__init__(reason)
        self.reason = reason
        self.fix = fix


def on_remove(service_id):
    calls.append(service_id)
    if hook is not None:
        hook(service_id)
'''


class Crash(BaseException):  # noqa: N818 -- a stand-in for the process dying, never caught
    """The process stopping where it is raised: nothing in services catches it."""


def listener(site, name: str = "lis", *, target: str | None = None, body: str = LISTENER):
    """Write package `moxi_<name>`, distribution `moxi-<name>`, whose entry `<name>` in
    the removals group names `target` (its own `listener` module by default), and return
    that module when it is the target, else None."""
    package = f"moxi_{name}"
    site.write(f"{package}/__init__.py", "")
    site.write(f"{package}/listener.py", body)
    info = f"moxi_{name}-0.1.0.dist-info"
    site.write(f"{info}/METADATA", f"Metadata-Version: 2.1\nName: moxi-{name}\nVersion: 0.1.0\n")
    site.write(f"{info}/entry_points.txt",
               f"[{GROUP}]\n{name} = {target or package + '.listener'}\n")
    if target is not None:
        return None
    return importlib.import_module(f"{package}.listener")
