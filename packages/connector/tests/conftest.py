"""Fixtures: a host over fake providers, an app built from an origin, the door's config."""

from __future__ import annotations

import textwrap

import pytest
from kit import HOST, Admit, Fake, echo_tool, provider
from signin_kit import CALLBACKS, Clock, Door

from moxi_connector import grants
from moxi_connector.app import Front, Host, build_app
from moxi_connector.oauth import OAuth
from moxi_connector.calllog import MemoryLog
from moxi_connector.origin import Origin
from moxi_connector.providers import Registry

ORIGIN = Origin(HOST)


@pytest.fixture
def fake() -> Fake:
    return Fake()


@pytest.fixture
def make_host(fake):
    """`await make_host(**providers)`: a started host over `providers` (default: one fake
    provider `demo` with the tool `echo`), with the stand-in sign-in and a memory log."""

    async def make(providers=None, signin=None):
        providers = providers if providers is not None else {
            "demo": provider(fake, echo_tool(fake))}
        registry = Registry.of(providers)
        await registry.start({"HOME": "/nowhere"})
        return Host(registry, signin=signin or Admit(), calllog=MemoryLog(),
                    redirect_uris=("https://claude.ai/api/mcp/auth_callback",))

    return make


@pytest.fixture
def front(make_host):
    """`await front(origin=ORIGIN, **host)`: a `Front` serving the app built from
    `origin`, already started. A test closes it on its own loop (`await f.close()`)."""

    async def make(origin=ORIGIN, **kw):
        host = await make_host(**kw)
        app = build_app(origin, host)
        await app.start()
        return Front(app, host)

    return make


@pytest.fixture
def config_file():
    """`config_file(text)`: write the connector's config file."""
    from moxi.paths import Layout

    def write(text: str):
        path = Layout("connector").config_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))
        return path

    return write


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def door(make_host, clock):
    """`await door(origin=ORIGIN, callbacks=None, providers=None)`: the door with the real
    sign-in over the grants file in the test's own state directory, on a clock the test
    moves; `callbacks` the lists (default: Claude's two), `providers` as `make_host`'s."""

    async def make(origin=ORIGIN, *, callbacks=None, providers=None, **kw):
        host = await make_host(providers=providers)
        oauth = OAuth(grants.Store(), host.calllog,
                      callbacks=callbacks or {"claude": CALLBACKS}, clock=clock, **kw)
        host.signin = oauth
        host.redirect_uris = oauth.callbacks.entries
        app = build_app(origin, host)
        await app.start()
        return Door(Front(app, host), oauth, clock)

    return make


@pytest.fixture
def reminded_values(monkeypatch):
    """Every structured value a tool of a declared output schema answers through the door,
    with the facilitate reminder added as `facilitate`, is checked against the schema
    the door lists for that tool. Gives the names of the tools whose values were checked;
    a value that doesn't validate fails the test at its end."""
    import jsonschema

    from moxi_connector import app as app_mod
    from moxi_connector import facilitate

    checked: list[str] = []
    failures: list[str] = []
    real = app_mod.Tools.call_tool

    async def call_tool(self, ctx, params):
        got = await real(self, ctx, params)
        entry = self.table.get(params.name)
        if (entry is not None and entry[1].output_schema is not None
                and got.structured_content is not None):
            listed = app_mod._listed_schema(entry[1].output_schema)
            value = {**got.structured_content, facilitate.TOOL_NAME: facilitate.REMINDER}
            try:
                jsonschema.validate(value, listed)
            except jsonschema.ValidationError as exc:
                failures.append(f"{params.name}: {exc.message}")
            checked.append(params.name)
        return got

    monkeypatch.setattr(app_mod.Tools, "call_tool", call_tool)
    yield checked
    assert not failures, failures
