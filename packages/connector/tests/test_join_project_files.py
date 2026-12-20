"""The host against projects' file tools, as the workspace installs them: `list_files`,
`read_file` and `search_files`, loaded from `moxi.connector.providers` as the daemon loads
them, and called through the door with the real sign-in, the MCP way. A served project
holds a planted `.env` and a made-up key in a served file; a second project isn't in
`chat.read`. Neither the `.env`, the key nor the other project comes back through any
tool, and the call log holds none of them. Outside a workspace with projects and
secrets' chat redaction installed beside the host, the module skips.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
from importlib import metadata

import jsonschema
import moxi.config
import pytest
from conftest import ORIGIN
from kit import call, request, rpc
from signin_kit import CALLBACKS, Clock, Door

from moxi import modules
from moxi_connector import grants
from moxi_connector.app import Front, Host, build_app
from moxi_connector.calllog import MemoryLog
from moxi_connector.oauth import OAuth
from moxi_connector.provider import refused_field
from moxi_connector.providers import Registry

NAMES = ["list_files", "read_file", "search_files"]

_secrets = modules.load("secrets")
if (not modules.load("projects").ok or not _secrets.ok
        or not callable(getattr(_secrets.api, "chat_redact", None))):
    pytest.skip("projects and secrets' chat redaction aren't installed beside the host; "
                "the joins run in the workspace", allow_module_level=True)

#: Every value a tool answers here, with the facilitate reminder added, is checked against
#: the schema the door lists for it.
pytestmark = pytest.mark.usefixtures("reminded_values")

#: A made-up token of a credentials rule's shape: the canary.
CANARY = "ghp_" + "Zq7Lm2Xc9Vb4Nn1Pk8Rt3Ws6Yd5Hf0Jg2UaX"
DOTENV = "API_PASSWORD=hunter2-plain-words"


@pytest.fixture
def world(tmp_path):
    """A served project `alpha` with a planted `.env` and the canary in a served file, and
    a project `hidden` not in `chat.read`."""
    projects_store = importlib.import_module("moxi_projects.store")
    alpha = (tmp_path / "work" / "alpha").resolve()
    hidden = (tmp_path / "work" / "hidden").resolve()
    (alpha / "src").mkdir(parents=True)
    hidden.mkdir(parents=True)
    (alpha / "src" / "deploy.py").write_text(f"# deploy kiwi\nTOKEN = '{CANARY}'\n",
                                             encoding="utf-8")
    (alpha / ".env").write_text(DOTENV + "\n", encoding="utf-8")
    (hidden / "plan.md").write_text("kiwi hidden plan\n", encoding="utf-8")
    for key, root in (("alpha", alpha), ("hidden", hidden)):
        projects_store.write(lambda conn, k=key, r=root: projects_store.insert(
            conn, key=k, root=str(r)))
    moxi.config.set_value("projects", "chat.read", ["alpha"], by="test")
    return alpha, hidden


def _registry() -> Registry:
    found = {e.name: e for e in metadata.entry_points(group="moxi.connector.providers")
             if e.name == "projects"}
    registry = Registry.of({name: e.load() for name, e in found.items()})
    asyncio.run(registry.start(dict(os.environ)))
    return registry


def _calls(registry, asks):
    async def main():
        host = Host(registry, calllog=MemoryLog())
        clock = Clock()
        oauth = OAuth(grants.Store(), host.calllog, callbacks={"claude": CALLBACKS}, clock=clock)
        host.signin, host.redirect_uris = oauth, CALLBACKS
        app = build_app(ORIGIN, host)
        await app.start()
        d = Door(Front(app, host), oauth, clock)
        try:
            _, tokens = await d.page_sign_in()
            access = [("authorization", f"Bearer {tokens['access_token']}")]
            listed = (await request(d.front, "POST", "/mcp", rpc("tools/list", rid=2),
                                    headers=access)).json()["result"]["tools"]
            schemas = {tool["name"]: tool.get("outputSchema") for tool in listed}
            got = []
            for n, (name, args) in enumerate(asks, start=3):
                answer = await request(d.front, "POST", "/mcp", call(name, args, rid=n),
                                       headers=access)
                assert answer.status == 200, answer.body
                result = answer.json()["result"]
                if not result.get("isError") and schemas.get(name) is not None:
                    jsonschema.validate(result["structuredContent"], schemas[name])
                got.append((name, result))
            return listed, got, list(d.host.calllog.rows)
        finally:
            await d.close()

    try:
        return asyncio.run(main())
    finally:
        asyncio.run(registry.stop())


ASKS = [
    ("list_files", {}),
    ("list_files", {"project": "alpha"}),
    ("read_file", {"project": "alpha", "path": "src/deploy.py"}),
    ("read_file", {"project": "alpha", "path": ".env"}),
    ("read_file", {"project": "hidden", "path": "plan.md"}),
    ("search_files", {"words": "kiwi"}),
    ("search_files", {"words": "hidden plan", "project": "hidden"}),
]


def _shown(result) -> str:
    texts = [part.get("text", "") for part in result.get("content", [])]
    return "\n".join(texts) + "\n" + json.dumps(result.get("structuredContent"),
                                                ensure_ascii=False)


def test_the_file_tools_answer_through_the_door_and_keep_out_what_they_must(world):
    alpha, hidden = world
    listed, got, rows = _calls(_registry(), ASKS)
    by_name = {t["name"]: t for t in listed}
    assert set(NAMES) <= set(by_name)
    for name in NAMES:
        assert by_name[name]["annotations"]["readOnlyHint"] is True
    answers = [result for _, result in got]
    everything = "\n".join(_shown(r) for r in answers) + json.dumps(rows, default=str)
    assert CANARY not in everything and CANARY[:20] not in everything
    assert "hunter2" not in everything and "hidden plan" not in everything
    assert str(alpha) not in everything and str(hidden) not in everything
    top, listing, read, dotenv, other, search, other_search = answers
    assert [e["name"] for e in top["structuredContent"]["entries"]] == ["alpha"]
    assert listing["structuredContent"]["hidden"] == 1
    assert "[REDACTED:" in read["structuredContent"]["text"]
    assert dotenv["structuredContent"]["refusal"] == "blocked"
    assert other["structuredContent"]["refusal"] == "unknown-project"
    assert [h["path"] for h in search["structuredContent"]["hits"]] == ["src/deploy.py"]
    assert other_search["structuredContent"]["refusal"] == "unknown-project"
    tool_rows = [r for r in rows if r.get("tool") in NAMES]
    assert len(tool_rows) == len(ASKS)
    assert all(refused_field(r) is None for r in tool_rows)
    assert not any(r.get("file") == ".env" for r in tool_rows)
