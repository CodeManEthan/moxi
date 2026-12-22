"""Helpers the tests of projects' connector provider share: projects and their roots under
tmp, the chat keys of projects' config, made-up secrets built at run time, and a call
context that records what a tool logs."""

from __future__ import annotations

import asyncio
import random
import string
import sys
from pathlib import Path

import moxi.config
import pytest
from moxi import modules
from moxi_dev.testing import change_time_settings, move_wall_clock

from moxi_projects import store

HOST = modules.load("connector", interface=5)
API = HOST.api if HOST.ok else None
check_answer = pytest.importorskip("moxi_connector.testing").check_answer


def skip_without_host() -> None:
    """Skip the calling module when the connector's interface 5 or secrets' chat redaction
    isn't installed."""
    if not HOST.ok:
        pytest.skip(f"the connector module is not installed: {HOST.reason}",
                    allow_module_level=True)
    secrets = modules.load("secrets")
    if not secrets.ok or not callable(getattr(secrets.api, "chat_redact", None)):
        pytest.skip("secrets' chat redaction isn't installed", allow_module_level=True)


def add(key: str, root: Path | str) -> Path:
    """Add the project `key` at `root` (made when it is a `Path` that doesn't exist)."""
    if isinstance(root, Path):
        root.mkdir(parents=True, exist_ok=True)
    store.write(lambda conn: store.insert(conn, key=key, root=str(root)))
    return Path(root)


def chat(*, read=None, blocked=None, unblock=None) -> None:
    """Set the chat keys of projects' config; a key not given is left as it is."""
    for key, value in (("chat.read", read), ("chat.blocked", blocked),
                       ("chat.unblock", unblock)):
        if value is not None:
            moxi.config.set_value("projects", key, value, by="test")


def raw_chat(text: str) -> None:
    """Write projects' config file as `text`, past the setter's check."""
    from moxi import paths

    path = paths.Layout("projects").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def project(tmp_path: Path, key: str = "alpha", *, served: bool = True) -> Path:
    """A project `key` at `tmp_path/work/<key>`, every link in its path resolved; served
    when `served`."""
    root = (tmp_path / "work" / key).resolve()
    add(key, root)
    if served:
        chat(read=[key])
    return root


def token(seed: int = 1) -> str:
    """A made-up GitHub token, of the shape the chat redaction finds."""
    pick = random.Random(seed)
    return "ghp_" + "".join(pick.choice(string.ascii_letters + string.digits)
                            for _ in range(36))


def write(root: Path, rel: str, text: str | bytes) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


class Ctx:
    """What the connector gives one call, with `log` checked as the host checks it."""

    def __init__(self):
        self.fields: dict = {}
        self.grant_id, self.grant_label, self.request_id = "g1", "phone", "r1"

    def after_answer(self, fn):
        pass

    def log(self, **fields):
        bad = API.refused_field(fields)
        assert bad is None, bad
        assert not API.HOST_FIELDS.intersection(fields), fields
        self.fields.update(fields)


def move_connector_clock():
    """Move the wall clock in every loaded module of projects' connector."""
    from moxi_projects import connector

    prefix = connector.__name__
    loaded = tuple(module for name, module in sorted(sys.modules.items())
                   if module is not None and (name == prefix or name.startswith(prefix + ".")))
    return move_wall_clock(loaded)


def check(tool, result) -> None:
    """Check `result` against `tool` and projects' declared render."""
    from moxi_projects import connector

    check_answer(result, output_schema=tool.output_schema,
                 render=connector.RENDERS.get(tool.name),
                 settings=change_time_settings, clock=move_connector_clock)


def tools() -> dict:
    """The provider's tools by name, the provider started."""
    from moxi_projects.connector import build

    _, provider = build(API)
    asyncio.run(provider.start({}))
    return {t.name: t for t in provider.tools}


def call(tool, args: dict | None = None):
    """`(result, logged fields)` of one checked call of `tool`, with `args`."""

    async def main():
        ctx = Ctx()
        result = await tool.call(dict(args or {}), ctx)
        check(tool, result)
        return result, ctx.fields

    return asyncio.run(main())


def refusal(tool, args: dict) -> str | None:
    """The refusal code of one call, or None when it answered."""
    result, _ = call(tool, args)
    return result.refusal
