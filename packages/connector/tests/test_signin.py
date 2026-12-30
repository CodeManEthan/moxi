"""The sign-in, driven by a fake Claude client: registration, the sign-in page (or its entry,
where a test is about something else), `/token`, the bearer guard, rotation and reuse, revocation, the origin swap and the
limits on callers without a token."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import ORIGIN
from kit import HTTPX, initialize, modern, request, rpc
from signin_kit import CALLBACK, CALLBACKS, pending_of, pkce, query_of

from moxi_connector import grants
from moxi_connector.callbacks import Callbacks
from moxi_connector.oauth import (AUTH_METHODS, BAD_REDIRECT, DROPPED_CHARS, NO_CALLBACK,
                                  TOO_LARGE, PageError, RedirectError, TooMany,
                                  UNKNOWN_CLIENT)
from moxi_connector.origin import ASM_PATH, PRM_PATH, Origin
from moxi_connector.signin import GRANT

OTHER = Origin("other.example.net", 8443)


def run(coro):
    return asyncio.run(coro)


# -- the whole sign-in ----------------------------------------------------------------------

def test_the_full_sign_in_from_registration_to_tools_list(door):
    async def main():
        d = await door()
        o = d.origin
        got = await d.mcp(None)
        assert got.status == 401
        assert f'resource_metadata="{o.resource_metadata_url}"' in got.header("www-authenticate")
        prm = await request(d.front, "GET", PRM_PATH, user_agent=HTTPX)
        assert prm.status == 200 and prm.json() == {
            "resource": o.resource, "authorization_servers": [o.issuer],
            "bearer_methods_supported": ["header"]}
        asm = await request(d.front, "GET", ASM_PATH, user_agent=HTTPX)
        assert asm.status == 200 and asm.json()["authorization_endpoint"] == o.url + "/authorize"
        client = await d.client()
        assert client["client_id"] and client["client_secret"]
        # The page, as the browser Claude opened, and a code from the terminal.
        verifier, params = d.params(client)
        shown = await d.authorize(params)
        assert shown.status == 200 and b'name="code"' in shown.body
        done = await d.finish(pending_of(shown.body), d.mint("phone"))
        assert done.status == 303
        location = done.header("location")
        assert location.startswith(CALLBACK + "?")
        query = query_of(location)
        assert query["iss"] == o.issuer and query["state"] == params["state"]
        started = time.perf_counter()
        got = await d.token(client, query["code"], verifier)
        took = time.perf_counter() - started
        assert got.status == 200, got.body
        assert took < 1.0
        assert got.header("cache-control") == "no-store"
        tokens = got.json()
        assert tokens["token_type"] == "Bearer" and tokens["expires_in"] == 3600
        assert tokens["scope"] == "mcp" and tokens["refresh_token"]
        access = tokens["access_token"]
        # Both ways in, then the lists, all as Claude-User.
        got = await d.mcp(access, initialize())
        assert got.status == 200 and "tools" in got.json()["result"]["capabilities"]
        body, headers = modern("server/discover")
        got = await d.mcp(access, body, headers=headers)
        assert got.status == 200 and "tools" in got.json()["result"]["capabilities"]
        got = await d.mcp(access, rpc("tools/list", rid=2))
        assert [t["name"] for t in got.json()["result"]["tools"]] == ["facilitate", "echo"]
        for method, key in (("prompts/list", "prompts"), ("resources/list", "resources")):
            got = await d.mcp(access, rpc(method, rid=4))
            assert got.json()["result"][key] == []
        # The grant reaches the call's row: id, client, and the label the page gave it.
        gid = d.grant_id()
        mcp_rows = [r for r in d.rows if r.get("kind") == "request" and r["route"] == "mcp"
                    and r["status"] == 200]
        assert mcp_rows and all(r["grant"] == gid and r["client"] == client["client_id"]
                                for r in mcp_rows)
        kinds = [r["kind"] for r in d.rows]
        assert "register" in kinds and "token" in kinds
        await d.close()
    run(main())


def test_the_guard_hands_the_grant_to_the_mcp_app(door):
    async def main():
        d = await door()
        _, tokens = await d.sign_in(label="desk")
        seen = []
        guard = d.oauth.current.mount().guard

        async def app(scope, receive, send):
            seen.append(scope[GRANT])
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        from kit import scope as make_scope
        s = make_scope(headers=[("authorization", f"Bearer {tokens['access_token']}")])

        async def receive():
            return {"type": "http.request", "body": b""}

        sent = []

        async def send(m):
            sent.append(m)

        await guard(app)(s, receive, send)
        assert seen[0].id == d.grant_id() and seen[0].label == "desk"
        assert seen[0].client_id
        await d.close()
    run(main())


def test_the_grants_file_keeps_no_token_code_or_secret_in_clear(door):
    async def main():
        d = await door()
        client = await d.client()
        verifier, query = d.page(client)
        tokens = (await d.token(client, query["code"], verifier)).json()
        again = (await d.refresh(client, tokens["refresh_token"])).json()
        text = d.oauth.store.path.read_text()
        for secret in (client["client_secret"], query["code"], verifier,
                       tokens["access_token"], tokens["refresh_token"],
                       again["access_token"], again["refresh_token"]):
            assert secret not in text
        assert grants.digest(again["refresh_token"]) in text
        if os.name == "posix":  # Windows keeps no mode bits
            assert d.oauth.store.path.stat().st_mode & 0o777 == 0o600
        await d.close()
    run(main())


def test_a_client_with_basic_auth_or_none_signs_in_and_a_wrong_secret_is_401(door):
    async def main():
        d = await door()
        client = await d.client(method="client_secret_basic")
        verifier, query = d.page(client)
        creds = base64.b64encode(
            f"{client['client_id']}:{client['client_secret']}".encode()).decode()
        form = {"grant_type": "authorization_code", "code": query["code"],
                "redirect_uri": CALLBACK, "client_id": client["client_id"],
                "code_verifier": verifier}
        got = await request(d.front, "POST", "/token", form=form, user_agent=HTTPX,
                            headers=[("authorization", f"Basic {creds}")])
        assert got.status == 200, got.body
        public = await d.client(method="none")
        assert "client_secret" not in public
        await d.sign_in(public)
        wrong = {**(await d.client()), "client_secret": "not-it"}
        verifier, query = d.page(wrong)
        got = await d.token(wrong, query["code"], verifier)
        assert got.status == 401 and got.json()["error"] == "invalid_client"
        await d.close()
    run(main())


def test_a_code_is_single_use_bound_to_its_client_and_verifier_and_lives_60_s(door, clock):
    async def main():
        d = await door()
        client = await d.client()
        verifier, query = d.page(client)
        bad = await d.token(client, query["code"], pkce()[0])
        assert bad.status == 400 and bad.json()["error"] == "invalid_grant"
        other = await d.client()
        got = await d.token(other, query["code"], verifier)
        assert got.json()["error"] == "invalid_grant"
        assert (await d.token(client, query["code"], verifier)).status == 200
        assert (await d.token(client, query["code"], verifier)).json()["error"] == \
            "invalid_grant"
        verifier, query = d.page(client)
        clock.advance(61)
        assert (await d.token(client, query["code"], verifier)).json()["error"] == \
            "invalid_grant"
        await d.close()
    run(main())


# -- routes ---------------------------------------------------------------------------------

def test_each_route_is_served_by_its_one_handler_and_the_metadata_comes_from_o(door):
    async def main():
        marks = []

        def page(under):
            async def app(scope, receive, send):
                marks.append((under.origin, scope["method"]))
                await send({"type": "http.response.start", "status": 200, "headers": []})
                await send({"type": "http.response.body", "body": b"page"})
            return app

        d = await door(page=page)
        o = d.origin
        assert sorted(d.oauth.current.mount().routes) == sorted(
            [PRM_PATH, ASM_PATH, "/register", "/authorize", "/token", "/revoke"])
        asm = (await request(d.front, "GET", ASM_PATH)).json()
        assert asm == {
            "issuer": o.issuer, "authorization_endpoint": o.url + "/authorize",
            "token_endpoint": o.url + "/token", "registration_endpoint": o.url + "/register",
            "revocation_endpoint": o.url + "/revoke", "scopes_supported": ["mcp", "offline_access"],
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": AUTH_METHODS,
            "revocation_endpoint_auth_methods_supported": AUTH_METHODS,
            "authorization_response_iss_parameter_supported": True}
        for method in ("GET", "POST"):
            got = await request(d.front, method, "/authorize")
            assert got.body == b"page"
        assert marks == [(o, "GET"), (o, "POST")]
        for path, allowed in ((PRM_PATH, "GET"), (ASM_PATH, "GET"), ("/register", "POST"),
                              ("/token", "POST"), ("/revoke", "POST"),
                              ("/authorize", "GET, POST")):
            wrong = "DELETE"
            got = await request(d.front, wrong, path)
            assert (got.status, got.header("allow")) == (405, allowed), path
        assert (await request(d.front, "GET", "/mcp")).status == 405
        for path in ("/", "/oauth/authorize", "/.well-known/openid-configuration",
                     "/token/", "/.well-known/oauth-protected-resource"):
            got = await request(d.front, "GET", path)
            assert (got.status, got.body) == (404, b""), path
        await d.close()
    run(main())


def test_the_sign_in_page_is_what_authorize_serves_by_default(door):
    async def main():
        d = await door()
        got = await request(d.front, "GET", "/authorize")
        assert got.status == 400 and got.header("content-type").startswith("text/html")
        assert UNKNOWN_CLIENT.encode() in got.body
        await d.close()
    run(main())


# -- the origin -----------------------------------------------------------------------------

def test_an_origin_change_swaps_the_sign_ins_values_drops_codes_and_stales_grants(door):
    async def main():
        d = await door()
        client, tokens = await d.sign_in()
        access = tokens["access_token"]
        gid = d.grant_id()
        old = d.oauth.current
        verifier, query = d.page(client)               # a code made under the old origin
        waiting = old.open(old.check({                  # and a pending request
            "client_id": client["client_id"], "redirect_uri": CALLBACK,
            "response_type": "code", "code_challenge": pkce()[1],
            "code_challenge_method": "S256", "state": "s"}))
        await d.swap(OTHER)
        new = d.oauth.current
        assert new is not old and new.origin == OTHER
        # Both documents, the challenge and the resource check are the new origin's.
        prm = (await request(d.front, "GET", PRM_PATH, **d.at())).json()
        assert prm["resource"] == OTHER.resource and prm["authorization_servers"] == [OTHER.url]
        asm = (await request(d.front, "GET", ASM_PATH, **d.at())).json()
        assert asm["issuer"] == OTHER.url and asm["token_endpoint"] == OTHER.url + "/token"
        got = await d.mcp(None)
        assert f'resource_metadata="{OTHER.resource_metadata_url}"' in \
            got.header("www-authenticate")
        # The old grant is stale: 401 here, a warn in the doctor's view, a row in the log.
        assert (await d.mcp(access)).status == 401
        await asyncio.sleep(0)
        for task in list(d.oauth._tasks):
            await task
        assert [r for r in d.rows if r["kind"] == "grant-stale"][0]["grant"] == gid
        view = grants.listing(d.oauth.store.view(), resource=OTHER.resource, now=time.time(),
                              days=30)
        assert view[0]["stale"]
        # The page's POST is checked against the new origin: a form the old origin's page
        # sent is refused, and the new one's finishes.
        shown = await d.authorize(d.params(client)[1])
        assert shown.status == 200
        pid = pending_of(shown.body)
        stale_form = await d.finish(pid, d.mint(), headers=d.browser_headers(ORIGIN))
        assert stale_form.status == 403
        done = await d.finish(pid, d.mint())
        assert done.status == 303 and done.header("location").startswith(CALLBACK + "?")
        assert query_of(done.header("location"))["iss"] == OTHER.issuer
        # The old origin's pending request and code are gone.
        assert old.pending == {} and old.codes == {}
        with pytest.raises(KeyError):
            old.issue(waiting)
        got = await d.token(client, query["code"], verifier)
        assert got.json()["error"] == "invalid_grant"
        # A refresh of the stale grant is refused too, and the grant is kept.
        assert (await d.refresh(client, tokens["refresh_token"])).status == 400
        # Back to the first origin, the grant answers again.
        await d.swap(ORIGIN)
        assert (await d.mcp(access)).status == 200
        await d.close()
    run(main())


def test_a_token_made_under_one_origin_is_refused_by_the_resource_check_of_another(door):
    async def main():
        d = await door()
        _, tokens = await d.sign_in()
        await d.swap(OTHER)
        provider = d.oauth.current.provider
        # The verifier refuses the stale grant, and the SDK's resource check would too.
        assert await provider.load_access_token(tokens["access_token"]) is None
        from mcp.server.auth.middleware.bearer_auth import BearerAuthBackend
        backend = BearerAuthBackend(provider, resource_server_url=OTHER.resource)
        assert not backend._issued_for_this_resource(ORIGIN.resource)
        assert backend._issued_for_this_resource(OTHER.resource)
        await d.close()
    run(main())


# -- registration ---------------------------------------------------------------------------

def test_registration_with_no_allowed_callback_is_refused_and_logged(door):
    async def main():
        d = await door()
        got = await d.register(redirect_uris=["https://evil.example.com/cb?x=1#f",
                                              "http://localhost:8080/cb"])
        assert got.status == 400 and got.json()["error"] == "invalid_redirect_uri"
        assert got.json()["error_description"] == NO_CALLBACK
        assert d.oauth.store.view()["clients"] == {}
        row = [r for r in d.rows if r["kind"] == "register"][-1]
        assert row["kept"] == 0 and row["client"] is None
        assert row["dropped"] == ["https://evil.example.com/cb", "http://localhost:8080/cb"]
        assert (await d.register(redirect_uris=list(CALLBACKS))).status == 201
        await d.close()
    run(main())


def test_registration_keeps_the_allowed_subset_in_order_and_logs_the_rest(door):
    async def main():
        d = await door()
        sent = ["cursor://anysphere.cursor-mcp/oauth/callback", CALLBACKS[1],
                "http://127.0.0.1:3000/cb", CALLBACK,
                "https://evil.example.com/" + "p" * 300 + "?secret=1"]
        got = await d.register(redirect_uris=sent)
        assert got.status == 201
        assert got.json()["redirect_uris"] == [CALLBACKS[1], CALLBACK]
        cid = got.json()["client_id"]
        stored = d.oauth.store.view()["clients"][cid]["metadata"]["redirect_uris"]
        assert stored == [CALLBACKS[1], CALLBACK]
        row = [r for r in d.rows if r["kind"] == "register"][-1]
        assert row["kept"] == 2 and row["client"] == cid
        assert row["dropped"][:2] == ["cursor://anysphere.cursor-mcp/oauth/callback",
                                      "http://127.0.0.1:3000/cb"]
        assert len(row["dropped"][2]) <= DROPPED_CHARS and "secret" not in row["dropped"][2]
        many = await d.register(redirect_uris=[CALLBACK] + [f"https://x{n}.example.com/cb"
                                                            for n in range(12)])
        assert many.status == 201
        assert len([r for r in d.rows if r["kind"] == "register"][-1]["dropped"]) == 8
        await d.close()
    run(main())


# What each shipped app registers, as far as the code and its tests say: its callbacks
# from the shipped lists, and the fields an MCP client sends besides.
_EXTRAS = {"client_uri": "https://app.example.com", "logo_uri": "https://app.example.com/l.png",
           "software_id": "app-example", "software_version": "1.2.3",
           "contacts": ["ops@example.com"], "application_type": "web"}
_APP_SHAPES = {
    "claude": ({"claude": CALLBACKS}, list(CALLBACKS), "client_secret_post"),
    "chatgpt": ({"chatgpt": ["https://chatgpt.com/connector_platform_oauth_redirect"]},
                ["https://chatgpt.com/connector_platform_oauth_redirect"], "none"),
    "gemini": ({"gemini": ["https://oauth-redirect.googleusercontent.com/r/*",
                           "https://oauth-redirect.googleusercontent.com/a/*"]},
               ["https://oauth-redirect.googleusercontent.com/r/made-up-project-123456"],
               "client_secret_basic"),
    "grok": ({"grok": ["https://www.cursor.com/agents/mcp/oauth/callback",
                       "https://www.cursor.com/bot/mcp/oauth/callback"]},
             ["https://www.cursor.com/agents/mcp/oauth/callback",
              "https://www.cursor.com/bot/mcp/oauth/callback"], "none"),
}


@pytest.mark.parametrize("app", sorted(_APP_SHAPES))
def test_each_shipped_apps_registration_is_kept_with_only_the_fields_read_again(door, app):
    lists, uris, method = _APP_SHAPES[app]

    async def main():
        d = await door(callbacks=lists)
        body = {"redirect_uris": uris, "client_name": "Made-up " + app,
                "token_endpoint_auth_method": method,
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"], "scope": "mcp offline_access",
                "jwks": {"keys": [{"kty": "EC", "x": "made-up"}]}, **_EXTRAS}
        got = await request(d.front, "POST", "/register", body, user_agent=HTTPX, **d.at())
        assert got.status == 201, got.body
        answer = got.json()
        assert answer["redirect_uris"] == uris and answer["client_name"] == "Made-up " + app
        stored = d.oauth.store.view()["clients"][answer["client_id"]]["metadata"]
        assert set(stored) <= set(grants.KEPT_FIELDS)
        assert stored["redirect_uris"] == uris
        assert stored["token_endpoint_auth_method"] == method
        assert stored["grant_types"] == ["authorization_code", "refresh_token"]
        assert stored["response_types"] == ["code"] and stored["scope"] == "mcp offline_access"
        assert not set(_EXTRAS) & set(stored) and "jwks" not in stored
        await d.close()
    run(main())


def _long_uri(chars: int) -> str:
    base = "https://claude.ai/api/mcp/auth_callback/"
    return base + "p" * (chars - len(base))


@pytest.mark.parametrize("field,over,error", [
    ("client_name", {"client_name": "n" * (grants.TEXT_MAX_CHARS + 1)},
     "invalid_client_metadata"),
    ("scope", {"scope": "s" * (grants.TEXT_MAX_CHARS + 1)}, "invalid_client_metadata"),
    ("grant_types", {"grant_types": ["authorization_code", "refresh_token"]
                     + [f"urn:made-up:{n}" for n in range(grants.TYPES_MAX)]},
     "invalid_client_metadata"),
    ("redirect_uris", {"redirect_uris": [CALLBACK] * (grants.CALLBACKS_MAX + 1)},
     "invalid_redirect_uri"),
    ("redirect_uris", {"redirect_uris": [_long_uri(grants.TEXT_MAX_CHARS + 1)]},
     "invalid_redirect_uri"),
    ("record", {"client_name": "n" * 2000, "scope": "s" * 2000,
                "redirect_uris": [_long_uri(2000), _long_uri(2001), _long_uri(2002)]},
     "invalid_client_metadata"),
])
def test_a_registration_past_a_cap_is_refused_and_nothing_is_kept(door, field, over, error):
    async def main():
        d = await door(callbacks={"claude": ["https://claude.ai/api/mcp/auth_callback",
                                             "https://claude.ai/api/mcp/auth_callback/*"]})
        body = {"redirect_uris": [CALLBACK], "client_name": "Claude",
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"], **over}
        got = await request(d.front, "POST", "/register", body, user_agent=HTTPX, **d.at())
        assert got.status == 400, got.body
        assert got.json() == {"error": error, "error_description": TOO_LARGE.format(field=field)}
        assert d.oauth.store.view()["clients"] == {}
        await d.close()
    run(main())


def test_a_registration_at_every_cap_is_kept(door):
    async def main():
        d = await door(callbacks={"claude": ["https://claude.ai/api/mcp/auth_callback/*"]})
        uris = [_long_uri(600 + n) for n in range(grants.CALLBACKS_MAX)]
        body = {"redirect_uris": uris, "client_name": "n" * grants.TEXT_MAX_CHARS,
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code"] * grants.TYPES_MAX,
                "response_types": ["code"]}
        assert len(json.dumps(body, separators=(",", ":"))) < grants.RECORD_MAX_BYTES
        got = await request(d.front, "POST", "/register", body, user_agent=HTTPX, **d.at())
        assert got.status == 201, got.body
        stored = d.oauth.store.view()["clients"][got.json()["client_id"]]["metadata"]
        assert stored["redirect_uris"] == uris
        await d.close()
    run(main())


def test_an_old_file_keeps_its_signed_in_app_and_trims_or_drops_the_rest(door):
    """A file an earlier connector wrote, indented and holding everything apps sent: the
    app that held a grant keeps its whole record and stays signed in; of those that never
    did, one is trimmed to the kept fields and one past the caps is dropped, at the next
    write."""
    async def main():
        d = await door()
        client, pair = await d.sign_in()
        store = d.oauth.store
        data = json.loads(store.path.read_bytes())
        held_id = client["client_id"]
        nested: dict = {}
        for _ in range(100):
            nested = {"k": nested}
        data["clients"][held_id]["metadata"].update(
            {"jwks": nested, "logo_uri": "https://app.example.com/l.png",
             "client_name": "c" * (grants.TEXT_MAX_CHARS * 2)})
        held_before = json.loads(json.dumps(data["clients"][held_id]))
        now = d.clock()
        small = {"client_name": "Small", "redirect_uris": [CALLBACK],
                 "token_endpoint_auth_method": "none", "grant_types": ["authorization_code"],
                 "response_types": ["code"], "client_id_issued_at": int(now),
                 "application_type": "native", "jwks": nested}
        large = {**small, "client_name": "L" * (grants.TEXT_MAX_CHARS + 1)}
        for cid, metadata in (("old-small", small), ("old-large", large)):
            data["clients"][cid] = {"registered": now, "held": False, "secret": None,
                                    "metadata": metadata}
        store.path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
        assert (await d.mcp(pair["access_token"])).status == 200
        await d.client()  # the next write
        after = json.loads(store.path.read_bytes())
        assert after["clients"][held_id] == held_before
        assert after["clients"]["old-small"]["metadata"] == grants.kept(small)
        assert "old-large" not in after["clients"]
        assert (await d.mcp(pair["access_token"])).status == 200
        refreshed = await d.refresh(client, pair["refresh_token"])
        assert refreshed.status == 200, refreshed.body
        assert (await d.mcp(refreshed.json()["access_token"])).status == 200
        await d.close()
    run(main())


def test_the_65th_unfinished_client_is_refused_and_one_is_dropped_after_24_h(door, clock):
    async def main():
        d = await door()
        first = None
        for n in range(64):
            if n and n % 10 == 0:
                clock.advance(60)
            got = await d.register()
            assert got.status == 201, (n, got.body)
            first = first or got.json()["client_id"]
        clock.advance(60)
        got = await d.register()
        assert got.status == 400 and got.json() == {
            "error": "invalid_client_metadata",
            "error_description": "too many clients; try again later"}
        # A day after the first registered, it is dropped, and room is made.
        clock.advance(grants.UNFINISHED_KEEP)
        assert (await d.register()).status == 201
        assert d.oauth.store.client(first) is None
        await d.close()
    run(main())


def test_a_client_that_held_a_grant_is_kept_after_it_expires_or_is_revoked(door, clock):
    async def main():
        d = await door()
        client, _ = await d.sign_in()
        cid = client["client_id"]
        gid = d.grant_id()
        clock.advance(grants.UNFINISHED_KEEP + 60)
        assert (await d.register()).status == 201        # its drop runs here
        assert d.oauth.store.client(cid)["held"]
        assert d.oauth.store.revoke(gid, by="cli")
        clock.advance(31 * grants.DAY)
        d.oauth.store.tidy()
        assert d.oauth.store.grant(gid) is None and d.oauth.store.client(cid) is not None
        # The same client signs in again with a fresh proof.
        await d.sign_in(client)
        await d.close()
    run(main())


def test_held_clients_do_not_count_against_the_64(door, clock):
    async def main():
        d = await door()
        for n in range(3):
            await d.sign_in()
            clock.advance(60)
        store = d.oauth.store
        assert sum(1 for c in store.view()["clients"].values() if c["held"]) == 3
        for n in range(64):
            if n and n % 10 == 0:
                clock.advance(60)
            assert (await d.register()).status == 201
        await d.close()
    run(main())


# -- tokens ---------------------------------------------------------------------------------

def test_an_access_token_expires_after_an_hour_and_a_refresh_rotates_the_pair(door, clock):
    async def main():
        d = await door()
        client, tokens = await d.sign_in()
        clock.advance(3601)
        assert (await d.mcp(tokens["access_token"])).status == 401
        got = await d.refresh(client, tokens["refresh_token"])
        assert got.status == 200 and got.header("cache-control") == "no-store"
        new = got.json()
        assert new["access_token"] != tokens["access_token"]
        assert new["refresh_token"] != tokens["refresh_token"]
        assert (await d.mcp(new["access_token"])).status == 200
        assert [r["grace"] for r in d.rows if r["kind"] == "refresh"] == [False]
        await d.close()
    run(main())


def test_a_retired_refresh_token_in_its_grace_answers_a_new_pair_once(door, clock):
    async def main():
        d = await door()
        client, first = await d.sign_in()
        lost = (await d.refresh(client, first["refresh_token"])).json()   # answer lost
        clock.advance(120)
        got = await d.refresh(client, first["refresh_token"])
        assert got.status == 200, got.body
        third = got.json()
        assert (await d.mcp(third["access_token"])).status == 200
        # The unused replacement was retired with it: presenting it now is reuse.
        assert (await d.refresh(client, lost["refresh_token"])).status == 400
        assert (await d.mcp(third["access_token"])).status == 401
        assert [r["kind"] for r in d.rows if r["kind"].startswith("refresh")] == [
            "refresh", "refresh", "refresh-reuse"]
        await d.close()
    run(main())


def test_a_stop_between_a_rotation_and_the_new_pairs_first_use_keeps_the_grace(door, clock):
    """The refresh answer is lost, the process stops and starts again, and Claude retries
    the old refresh token: still its grace, not reuse."""
    async def main():
        d = await door()
        client, first = await d.sign_in()
        assert (await d.mcp(first["access_token"])).status == 200      # the first pair used
        assert (await d.refresh(client, first["refresh_token"])).status == 200  # answer lost
        await d.oauth.stopping(switch_on=True)
        await d.close()
        gid = d.grant_id()
        grant = d.oauth.store.view()["grants"][gid]
        assert grant["replacement_used"] is False and grant["used"] is not None
        again = await door()
        clock.advance(60)
        got = await again.refresh(client, first["refresh_token"])
        assert got.status == 200, got.body
        assert (await again.mcp(got.json()["access_token"])).status == 200
        assert not again.oauth.store.view()["grants"][gid]["revoked"]
        assert [r["kind"] for r in again.rows if r["kind"].startswith("refresh")] == [
            "refresh"]
        await again.close()
    run(main())


def test_a_grace_is_given_once(door, clock):
    async def main():
        d = await door()
        client, first = await d.sign_in()
        await d.refresh(client, first["refresh_token"])
        assert (await d.refresh(client, first["refresh_token"])).status == 200
        got = await d.refresh(client, first["refresh_token"])
        assert got.status == 400 and got.json()["error"] == "invalid_grant"
        kept = d.oauth.store.view()["grants"]
        assert [g["revoked_by"] for g in kept.values()] == ["refresh-reuse"]
        await d.close()
    run(main())


def test_the_retired_token_replayed_2_minutes_after_the_new_one_was_used_revokes(door, clock):
    async def main():
        d = await door()
        client, first = await d.sign_in()
        new = (await d.refresh(client, first["refresh_token"])).json()
        assert (await d.mcp(new["access_token"])).status == 200          # the new pair used
        clock.advance(120)
        got = await d.refresh(client, first["refresh_token"])
        assert got.status == 400 and got.json()["error"] == "invalid_grant"
        assert (await d.mcp(new["access_token"])).status == 401
        assert (await d.refresh(client, new["refresh_token"])).status == 400
        reuse = [r for r in d.rows if r["kind"] == "refresh-reuse"]
        assert len(reuse) == 1 and reuse[0]["grant"]
        await d.close()
    run(main())


def test_reuse_of_a_token_retired_more_than_10_minutes_ago_revokes(door, clock):
    async def main():
        d = await door()
        client, first = await d.sign_in()
        new = (await d.refresh(client, first["refresh_token"])).json()
        clock.advance(601)
        assert (await d.refresh(client, first["refresh_token"])).status == 400
        assert (await d.mcp(new["access_token"])).status == 401
        await d.close()
    run(main())


def test_reuse_is_found_among_stored_hashes_after_a_restart(door, clock):
    async def main():
        d = await door()
        client, first = await d.sign_in()
        tokens = first
        for _ in range(3):
            clock.advance(3600)
            tokens = (await d.refresh(client, tokens["refresh_token"])).json()
        await d.close()
        again = await door()                     # a new process over the same file
        got = await again.refresh(client, first["refresh_token"])
        assert got.status == 400
        assert (await again.mcp(tokens["access_token"])).status == 401
        await again.close()
    run(main())


def test_a_grant_lives_refresh_days_from_its_last_refresh(door, clock):
    async def main():
        d = await door()
        client, tokens = await d.sign_in()
        clock.advance(29 * grants.DAY)
        tokens = (await d.refresh(client, tokens["refresh_token"])).json()
        clock.advance(29 * grants.DAY)
        tokens = (await d.refresh(client, tokens["refresh_token"])).json()
        assert "access_token" in tokens
        clock.advance(30 * grants.DAY + 1)
        assert (await d.refresh(client, tokens["refresh_token"])).status == 400
        assert d.oauth.store.view()["grants"] == {}
        assert [r["kind"] for r in d.rows if r["kind"] == "grant-dropped"] == ["grant-dropped"]
        await d.sign_in(client)
        await d.close()
    run(main())


def test_revoke_at_the_endpoint_revokes_the_whole_grant(door):
    async def main():
        d = await door()
        client, tokens = await d.sign_in()
        form = {"token": tokens["access_token"], "client_id": client["client_id"],
                "client_secret": client["client_secret"]}
        got = await request(d.front, "POST", "/revoke", form=form, user_agent=HTTPX)
        assert got.status == 200
        assert (await d.mcp(tokens["access_token"])).status == 401
        assert (await d.refresh(client, tokens["refresh_token"])).status == 400
        assert [r["by"] for r in d.rows if r["kind"] == "revoke"] == ["client"]
        await d.sign_in(client)
        await d.close()
    run(main())


def test_last_use_is_written_at_most_once_a_minute_and_at_the_stop(door, clock):
    async def main():
        d = await door()
        _, tokens = await d.sign_in()
        gid = d.grant_id()
        writes = []
        real = d.oauth.store.note_used

        def counted(g, at=None, **kw):
            writes.append(at)
            real(g, at, **kw)

        d.oauth.store.note_used = counted
        for _ in range(5):
            assert (await d.mcp(tokens["access_token"])).status == 200
            clock.advance(5)
        assert len(writes) == 1
        clock.advance(60)
        await d.mcp(tokens["access_token"])
        assert len(writes) == 2
        clock.advance(10)
        await d.mcp(tokens["access_token"])
        await d.oauth.stopping(switch_on=True)
        assert len(writes) == 3 and d.oauth.store.grant(gid)["used"] == clock()
        await d.close()
    run(main())


# -- the limits on callers without a token --------------------------------------------------

@pytest.mark.parametrize("cap,method,path", [(10, "POST", "/register"),
                                             (20, "GET", "/authorize"),
                                             (20, "POST", "/authorize"),
                                             (60, "POST", "/token")])
def test_past_its_cap_in_a_minute_a_route_answers_429(door, clock, cap, method, path):
    async def main():
        d = await door()
        for _ in range(cap):
            got = await request(d.front, method, path, raw=b"{}")
            assert got.status != 429
        got = await request(d.front, method, path, raw=b"{}")
        assert got.status == 429 and got.header("retry-after") == "60"
        clock.advance(60)
        assert (await request(d.front, method, path, raw=b"{}")).status != 429
        await d.close()
    run(main())


def test_a_401_on_mcp_is_never_capped(door):
    async def main():
        d = await door()
        for _ in range(100):
            assert (await d.mcp("nothing")).status == 401
        await d.close()
    run(main())


def test_every_request_row_without_a_grant_is_collapsed_by_route_and_status(door, clock):
    """The capped routes' successes and 400s too, not only their refusals; a call with a
    valid grant and the sign-in's events are never collapsed."""
    async def main():
        d = await door()
        await request(d.front, "GET", PRM_PATH, user_agent=HTTPX)
        await request(d.front, "GET", ASM_PATH, user_agent=HTTPX)
        client = await d.client()
        verifier, params = d.params(client)
        assert (await d.authorize(params)).status == 200
        assert (await request(d.front, "GET", "/authorize")).status == 400
        assert (await d.token(client, "a-code-nobody-made", verifier)).status == 400
        assert (await d.mcp("nothing")).status == 401
        for _ in range(20):
            await d.authorize(params)
        clock.advance(601)                      # the page loads' pending requests expire
        _, tokens = await d.sign_in(client)
        assert (await d.mcp(tokens["access_token"])).status == 200
        requests = [(row["route"], row["status"], collapse)
                    for row, _, collapse in d.host.calllog.written
                    if row["kind"] == "request"]
        assert requests[:6] == [
            ("prm", 200, "prm-200"), ("asm", 200, "asm-200"),
            ("register", 201, "register-201"), ("authorize", 200, "authorize-200"),
            ("authorize", 400, "authorize-400"), ("token", 400, "token-400")]
        assert ("mcp", 401, "mcp-401") in requests
        assert ("authorize", 429, "authorize-429") in requests
        assert ("token", 200, "token-200") in requests
        assert requests[-1] == ("mcp", 200, None)
        events = {row["kind"]: collapse for row, _, collapse in d.host.calllog.written
                  if row["kind"] != "request"}
        assert events == {"register": "register", "token": None}
        await d.close()
    run(main())


# -- the page's entry -----------------------------------------------------------------------

def test_the_page_entry_checks_a_request_before_keeping_it(door):
    async def main():
        d = await door()
        client = await d.client()
        under = d.oauth.current
        good = {"client_id": client["client_id"], "redirect_uri": CALLBACK,
                "response_type": "code", "code_challenge": pkce()[1],
                "code_challenge_method": "S256", "state": "s1"}
        assert under.check(good).resource == ORIGIN.resource
        assert under.check({**good, "resource": ORIGIN.resource}).resource == ORIGIN.resource
        with pytest.raises(PageError) as e:
            under.check({**good, "client_id": "nobody"})
        assert e.value.status == 400 and e.value.text == UNKNOWN_CLIENT
        with pytest.raises(PageError):
            under.check({**good, "redirect_uri": "https://claude.com/api/mcp/auth_callback"})
        for bad, error in ((("response_type", "token"), "unsupported_response_type"),
                           (("code_challenge_method", "plain"), "invalid_request"),
                           (("code_challenge", ""), "invalid_request"),
                           (("state", ""), "invalid_request"),
                           (("resource", OTHER.resource), "invalid_target")):
            with pytest.raises(RedirectError) as e:
                under.check({**good, bad[0]: bad[1]})
            assert e.value.error == error
            query = parse_qs(urlsplit(e.value.url).query)
            assert query["error"] == [error] and query["iss"] == [ORIGIN.issuer]
        await d.close()
    run(main())


def test_pending_requests_are_bounded_and_dropped_after_their_misses(door, clock):
    async def main():
        d = await door()
        client = await d.client()
        under = d.oauth.current
        req = under.check({"client_id": client["client_id"], "redirect_uri": CALLBACK,
                           "response_type": "code", "code_challenge": pkce()[1],
                           "code_challenge_method": "S256", "state": "s"})
        ids = [under.open(req) for _ in range(8)]
        with pytest.raises(TooMany):
            under.open(req)
        assert all(under.waiting(i) for i in ids)
        for left in range(4, -1, -1):
            assert under.miss(ids[0]) == left
        assert under.waiting(ids[0]) is None
        under.open(req)
        clock.advance(601)
        assert under.waiting(ids[1]) is None
        await d.close()
    run(main())


def test_the_page_refuses_a_callback_no_longer_allowed_that_the_client_registered(door):
    """`redirect_uris` shrank after the client registered both callbacks: the page checks
    the allowlist again, and the dropped callback gets a plain 400 and no redirect."""
    async def main():
        d = await door()
        client = await d.client(redirect_uris=list(CALLBACKS))
        d.oauth.callbacks = Callbacks({"claude": (CALLBACK,)})
        dropped = CALLBACKS[1]
        got = await d.authorize(d.params(client, redirect_uri=dropped)[1])
        assert got.status == 400 and BAD_REDIRECT.encode() in got.body
        assert got.header("location") is None
        with pytest.raises(PageError):
            d.oauth.current.check(d.params(client, redirect_uri=dropped)[1])
        assert (await d.authorize(d.params(client)[1])).status == 200
        await d.close()
    run(main())


def test_an_oauth_code_is_bound_to_the_client_it_was_made_for(door):
    """The code's own lookup refuses another client, not only the SDK's check after it;
    and another client's try doesn't spend the code."""
    async def main():
        d = await door()
        owner = await d.client()
        other = await d.client()
        verifier, query = d.page(owner)
        provider = d.oauth.current.provider
        assert await provider.load_authorization_code(
            await provider.get_client(other["client_id"]), query["code"]) is None
        assert await provider.load_authorization_code(
            await provider.get_client(owner["client_id"]), query["code"]) is not None
        got = await d.token(other, query["code"], verifier)
        assert got.status == 400 and got.json()["error"] == "invalid_grant"
        assert (await d.token(owner, query["code"], verifier)).status == 200
        await d.close()
    run(main())


def test_no_secret_reaches_the_call_log(door):
    async def main():
        d = await door()
        client, tokens = await d.sign_in()
        await d.refresh(client, tokens["refresh_token"])
        text = json.dumps(d.rows)
        for secret in (client["client_secret"], tokens["access_token"],
                       tokens["refresh_token"]):
            assert secret not in text
        await d.close()
    run(main())
