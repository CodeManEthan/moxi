"""Muse's settings file and the server values it can read."""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Mapping
from pathlib import Path

from moxi_loadout import harness as hz

KIND = "muse-mcp"
SCHEMA = {"schema_version": 1}
SERVERS_KEY = "mcpServers"

_VARIABLE = r"\$\{([A-Za-z_][A-Za-z_0-9]*)(?:(:-)[^}]*)?\}"
_EXPANSION = re.compile(_VARIABLE)
_DOLLAR = re.compile(r"\$\$|" + _VARIABLE + r"|\$")


def _invalid_constant(value: str):
    raise ValueError(f"{value} is outside JSON")


class Settings(hz.Doc):
    def __init__(self, path: Path):
        super().__init__(path, "json")
        self.had_servers = SERVERS_KEY in self.data

    def _json(self) -> dict:
        if self.raw is None:
            return {}
        from moxi.harnessfile import NOT_JSON, NOT_OBJECT

        try:
            data = json.loads(self.raw.decode("utf-8"), parse_constant=_invalid_constant,
                              parse_float=_float)
        except ValueError as exc:
            raise hz.Refused(f"{self.path} needs plain JSON ({exc})",
                             cause=NOT_JSON) from None
        if not isinstance(data, dict):
            raise hz.Refused(f"{self.path} needs a JSON object", cause=NOT_OBJECT)
        return data


def _float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("number is out of range")
    return value


def has_schema(data: dict) -> bool:
    version = data.get("schema_version")
    return type(version) is int and version == SCHEMA["schema_version"]


def only_schema(data: dict) -> bool:
    return has_schema(data) and data.keys() == SCHEMA.keys()


def settings_problem(doc: Settings) -> str:
    if doc.raw is not None and not has_schema(doc.data):
        return 'set the top-level "schema_version" to 1 for Muse'
    if "mcp_servers" in doc.data:
        return 'rename "mcp_servers" to "mcpServers" and keep a single server object for Muse'
    return ""


def entry(native: dict, command, args, env, url, headers) -> tuple[dict, str]:
    """Return Muse's server and its expansion note, or raise with the field to fix."""
    if (native.get("type") == "sse" or native.get("transport") == "sse"
            or url is not None and url.lower().startswith("sse:")):
        raise ValueError("Muse does not support SSE servers. Use a streamable HTTP URL.")
    if extras := native.keys() - {"mode"}:
        raise ValueError(f"Muse server settings only take mode. Remove {', '.join(sorted(extras))}.")
    if native.get("mode", "optional") != "optional":
        raise ValueError('set Muse mode to "optional". Muse drops "required" when it saves settings.')
    if command is not None and any(_EXPANSION.search(value) for value in (command, *args)):
        raise ValueError("Muse passes command and args as written. Use an explicit value there.")
    uses_empty_default = False

    def value(text: str) -> str:
        nonlocal uses_empty_default
        chunks = []
        start = 0
        for match in _EXPANSION.finditer(text):
            chunks.append(text[start:match.start()].replace("$", "$$"))
            chunks.append(match[0] if match[2] else f"${{{match[1]}:-}}")
            uses_empty_default |= match[2] is None
            start = match.end()
        chunks.append(text[start:].replace("$", "$$"))
        return "".join(chunks)

    server = {"mode": "optional"}
    if url is not None:
        server["url"] = value(url)
        if headers:
            server["headers"] = {key: value(text) for key, text in headers.items()}
    else:
        server["command"] = command
        if args:
            server["args"] = args
        if env:
            server["env"] = {key: value(text) for key, text in env.items()}
    note = "Muse starts the server with an empty substitution for any unset variable." \
        if uses_empty_default else ""
    return server, note


def _variables_work(value: str, env: Mapping[str, str]) -> bool:
    for match in _DOLLAR.finditer(value):
        if match[1] is not None:
            if match[2] is None and match[1] not in env:
                return False
        elif match[0] == "$" and value.startswith("{", match.end()):
            return False
    return True


def server_problem(server) -> str:
    """A value in a personal server known to stop Muse from loading all servers."""
    if not isinstance(server, dict):
        return "its value needs to be an object"
    if server.get("mode", "optional") not in ("optional", "required"):
        return 'its mode needs to be "optional" or "required"'
    env = server.get("env", {})
    if not isinstance(env, dict) or any(not isinstance(value, str) for value in env.values()):
        return "its env needs string values"
    if server.get("enabled") is False:
        return ""
    headers = server.get("headers", {})
    values = [*env.values(), server.get("url")]
    if isinstance(headers, dict):
        values.extend(headers.values())
    if any(isinstance(value, str) and not _variables_work(value, os.environ) for value in values):
        return "fix a malformed variable or give an unset variable a value or default"
    return ""
