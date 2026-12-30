"""The installed-code reading kept by one turns process."""

from __future__ import annotations

import os
import sys
import threading
import time
from importlib import metadata
from collections.abc import Mapping
from pathlib import Path

try:
    from moxi import code as core_code
except ImportError:  # A released core from before held-code readings.
    core_code = None

LOOK_EVERY_S = 1.0


def _plugin_file(harness: str, env: Mapping[str, str]) -> Path | None:
    """The placed plugin copy this harness normally loads: the fallback when no runner
    named the copy it loaded (the OpenCode host, or a runner from before the name)."""
    if harness == "claude":
        from . import claude_setup

        root = claude_setup.placed_root()
        runner = claude_setup.plugin_dir(claude_setup.RUNNER, root)
        placed = runner / "hooks" / "register.ts"
        return placed if placed.is_file() else (
            claude_setup.plugin_dir(claude_setup.RUNNER) / "hooks" / "register.ts")
    if harness == "opencode":
        from . import opencode_plugin

        return opencode_plugin.plugin_dir(env) / opencode_plugin.PLUGIN_FILE
    if harness == "pi":
        from . import pi_setup

        return pi_setup.extension_dir(env) / pi_setup.PLACED_FILE
    return None


class Held:
    """One process's core reading, looked at no more than once a second."""

    def __init__(self, harness: str, env: Mapping[str, str], *,
                 plugin_file: os.PathLike[str] | str | None = None):
        # The copy the runner says the harness loaded counts, else the placed copy.
        try:
            plugin = (Path(plugin_file) if plugin_file is not None
                      else _plugin_file(harness, env))
            readable = plugin is not None and plugin.is_file()
        except Exception:  # noqa: BLE001 -- a plugin path cannot stop the endpoint
            readable = False
        files = {"turns": plugin} if readable else None
        self.core = core_code.Held(files=files) if core_code is not None else None
        self._lock = threading.Lock()
        self._looked_at = 0.0
        self._answer: dict | None = None

    def look(self) -> dict:
        now = time.monotonic()
        with self._lock:
            if self._answer is None or now - self._looked_at >= LOOK_EVERY_S:
                self._answer = (core_code.look(self.core) if core_code is not None
                                and self.core is not None else {
                                    "state": "unknown", "packages": [], "since": None,
                                    "why": "this Moxi core has no held-code reader"})
                self._looked_at = now
            return dict(self._answer)

    def close(self) -> None:
        """Remove this process observer when its endpoint ends."""
        finder = getattr(self.core, "_finder", None)
        if finder is not None:
            try:
                sys.meta_path.remove(finder)
            except ValueError:
                pass


def newest_record_mtime() -> float | None:
    """The newest installed Moxi RECORD's modification time, or None when unreadable."""
    newest: float | None = None
    try:
        for dist in metadata.distributions():
            name = dist.metadata.get("Name")
            normalized = name.lower().replace("_", "-") if isinstance(name, str) else ""
            if normalized != "moxi" and not normalized.startswith("moxi-"):
                continue
            root = getattr(dist, "_path", None)
            if root is None:
                return None
            found = os.stat(Path(root) / "RECORD").st_mtime
            newest = found if newest is None else max(newest, found)
    except Exception:  # noqa: BLE001 -- the fallback never breaks doctor
        return None
    return newest


__all__ = ["Held"]
