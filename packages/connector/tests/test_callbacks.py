"""The callback lists: how a requested URI matches an entry, which list names a sign-in's
app, what the page and the grant say about it, the scopes a refresh may name, and the one
list whose grants keep a single refresh token (Gemini's), against every other grant that
rotates and is revoked on reuse."""

from __future__ import annotations

import asyncio

import pytest
from conftest import ORIGIN
from kit import HTTPX, request
from signin_kit import CALLBACK, CALLBACKS, pending_of

from moxi_connector import grants
from moxi_connector.callbacks import APPS, Callbacks, matches, own_identity
from moxi_connector.origin import Origin

OTHER = Origin("other.example.net", 8443)
GEMINI = "https://oauth-redirect.googleusercontent.com/r/my-project"
CHATGPT = "https://chatgpt.com/connector_platform_oauth_redirect"
GROK = "https://www.cursor.com/bot/mcp/oauth/callback"
#: The lists as they ship.
SHIPPED = {
    "claude": CALLBACKS,
    "chatgpt": (CHATGPT,),
    "gemini": ("https://oauth-redirect.googleusercontent.com/r/*",
               "https://oauth-redirect.googleusercontent.com/a/*"),
    "grok": ("https://www.cursor.com/agents/mcp/oauth/callback", GROK),
    "other": (),
}


def run(coro):
    return asyncio.run(coro)


def refresh_rows(d):
    return [r for r in d.rows if r["kind"].startswith("refresh")]


# -- matching ---------------------------------------------------------------------------------

PREFIX = "https://oauth-redirect.googleusercontent.com/r/*"


@pytest.mark.parametrize("uri", [
    "https://oauth-redirect.googleusercontent.com/r/my-project",
    "https://oauth-redirect.googleusercontent.com/r/a/b.c~d_e-f",
])
def test_a_prefix_entry_admits_the_paths_below_it(uri):
    assert matches(PREFIX, uri)


@pytest.mark.parametrize("uri", [
    "https://oauth-redirect.googleusercontent.com/rx/my-project",      # a sibling path
    "https://oauth-redirect.googleusercontent.com/r",
    "https://oauth-redirect.googleusercontent.com/r/",
    "https://oauth-redirect.googleusercontent.com/r/a/",
    "https://oauth-redirect.googleusercontent.com/r/..",
    "https://oauth-redirect.googleusercontent.com/r/a/../../x",
    "https://oauth-redirect.googleusercontent.com/r/./a",
    "https://oauth-redirect.googleusercontent.com/r/a?x=1",
    "https://oauth-redirect.googleusercontent.com/r/a#f",
    "https://oauth-redirect.googleusercontent.com/r/a%2Fb",
    "https://oauth-redirect.googleusercontent.com:8443/r/a",            # another port
    "http://oauth-redirect.googleusercontent.com/r/a",
    "https://oauth-redirect.googleusercontent.com.evil.example/r/a",
    "https://evil.example/r/a",
])
def test_a_prefix_entry_refuses_a_sibling_a_dot_segment_a_query_and_another_place(uri):
    assert not matches(PREFIX, uri)


def test_an_exact_entry_matches_only_its_own_text():
    assert matches(CALLBACK, CALLBACK)
    assert not matches(CALLBACK, CALLBACK + "/")
    assert not matches(CALLBACK, CALLBACK + "?x=1")
    assert not matches(CALLBACK, CALLBACK.upper())


def test_the_first_list_in_order_names_the_app_and_other_is_redirect_uris():
    both = Callbacks({"claude": (CALLBACK,), "other": (CALLBACK, GEMINI)})
    assert APPS == ("claude", "chatgpt", "gemini", "grok", "other")
    assert both.app_for(CALLBACK) == "claude"
    assert both.app_for(GEMINI) == "other"
    assert both.app_for("https://evil.example/cb") is None
    shipped = Callbacks(SHIPPED)
    assert [shipped.app_for(u) for u in (CALLBACK, CHATGPT, GEMINI, GROK)] == [
        "claude", "chatgpt", "gemini", "grok"]
    assert [own_identity(a) for a in APPS] == [
        None, "chatgpt-app", "gemini-app", "grok-app", "other-app"]
    assert own_identity(None) is None


def test_an_entry_the_settings_would_refuse_admits_nothing():
    lists = Callbacks({"other": ("http://localhost:3000/cb", "cursor://x/cb",
                                 "https://127.0.0.1/cb", "https://a.example/*/cb")})
    assert lists.lists["other"] == ()
    assert not lists.allows("http://localhost:3000/cb")


# -- the page and the grant name the app --------------------------------------------------------

@pytest.mark.parametrize(("uri", "app", "shown"), [
    (CALLBACK, "claude", "Claude"),
    (CHATGPT, "chatgpt", "ChatGPT"),
    (GEMINI, "gemini", "Gemini"),
    (GROK, "grok", "Grok Bot"),
])
def test_the_page_names_the_list_that_admitted_the_callback_and_the_grant_records_it(
        door, uri, app, shown):
    async def main():
        d = await door(callbacks=SHIPPED)
        client = await d.client(redirect_uris=[uri], name="Anything At All")
        verifier, params = d.params(client, redirect_uri=uri)
        page = await d.authorize(params)
        assert page.status == 200
        assert f"a callback of {shown}.".encode() in page.body
        done = await d.finish(pending_of(page.body), d.mint("desk"))
        assert done.status == 303 and done.header("location").startswith(uri + "?")
        from signin_kit import query_of
        got = await d.token(client, query_of(done.header("location"))["code"], verifier,
                            redirect_uri=uri)
        assert got.status == 200, got.body
        grant = d.oauth.store.view()["grants"][d.grant_id()]
        assert grant["app"] == app and grant["kind"] == "sign-in"
        assert grant["identity"] == own_identity(app)
        [row] = [r for r in d.rows if r["kind"] == "token"]
        assert row["app"] == app and row["identity"] == own_identity(app)
        [redeemed] = [r for r in d.rows if r["kind"] == "code-redeemed"]
        assert redeemed["app"] == app
        await d.close()
    run(main())


def test_a_code_that_names_an_identity_overrides_the_apps_own(door):
    async def main():
        d = await door(callbacks=SHIPPED)
        client = await d.client(redirect_uris=[GROK])
        await d.sign_in(client, redirect_uri=GROK, identity="grok-bot")
        grant = d.oauth.store.view()["grants"][d.grant_id()]
        assert (grant["app"], grant["identity"]) == ("grok", "grok-bot")
        await d.close()
    run(main())


# -- scopes -------------------------------------------------------------------------------------

@pytest.mark.parametrize("scope", ["mcp", "offline_access", "mcp offline_access"])
def test_a_refresh_naming_either_scope_or_both_passes(door, scope):
    async def main():
        d = await door()
        asm = await request(d.front, "GET", "/.well-known/oauth-authorization-server",
                            user_agent=HTTPX)
        assert asm.json()["scopes_supported"] == ["mcp", "offline_access"]
        client, tokens = await d.sign_in()
        form = {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
                "client_id": client["client_id"], "client_secret": client["client_secret"],
                "scope": scope}
        got = await request(d.front, "POST", "/token", form=form, user_agent=HTTPX,
                            **d.at())
        assert got.status == 200, got.body
        assert got.json()["scope"] == "mcp"
        await d.close()
    run(main())


# -- Gemini's grants keep one refresh token -------------------------------------------------------

async def gemini(d, **kw):
    client = await d.client(redirect_uris=[GEMINI])
    client, tokens = await d.sign_in(client, redirect_uri=GEMINI, **kw)
    return client, tokens, d.grant_id()


def test_a_gemini_grant_refreshes_past_the_grace_with_its_one_refresh_token(door, clock):
    async def main():
        d = await door(callbacks=SHIPPED)
        client, first, gid = await gemini(d)
        grant = d.oauth.store.view()["grants"][gid]
        assert grant["app"] == "gemini" and grant["identity"] == "gemini-app"
        held = grant["tokens"]
        tokens = first
        for _ in range(3):
            clock.advance(3601)
            assert (await d.mcp(tokens["access_token"])).status == 401
            got = await d.refresh(client, first["refresh_token"])
            assert got.status == 200, got.body
            new = got.json()
            assert new["refresh_token"] == first["refresh_token"]
            assert new["access_token"] != tokens["access_token"]
            assert (await d.mcp(new["access_token"])).status == 200
            tokens = new
        grant = d.oauth.store.view()["grants"][gid]
        assert grant["tokens"]["refresh"] == held["refresh"]
        assert grant["tokens"]["retired"] == []
        assert grant["tokens"]["previous"] is None and grant["tokens"]["rotated"] is None
        assert grant["refreshed"] == clock()
        assert not grant["revoked"]
        assert [(r["kind"], r["rotated"]) for r in refresh_rows(d)] == [("refresh", False)] * 3
        assert first["refresh_token"] not in d.oauth.store.path.read_text()
        await d.close()
    run(main())


def test_only_the_newest_access_token_of_a_gemini_grant_works(door, clock):
    async def main():
        d = await door(callbacks=SHIPPED)
        client, first, _ = await gemini(d)
        one = (await d.refresh(client, first["refresh_token"])).json()
        two = (await d.refresh(client, first["refresh_token"])).json()
        assert (await d.mcp(one["access_token"])).status == 401
        assert (await d.mcp(two["access_token"])).status == 200
        await d.close()
    run(main())


def test_a_token_that_isnt_a_gemini_grants_current_one_is_unknown_and_revokes_nothing(
        door, clock):
    async def main():
        d = await door(callbacks=SHIPPED)
        client, first, gid = await gemini(d)
        clock.advance(601)
        got = await d.refresh(client, "not-" + first["refresh_token"])
        assert got.status == 400 and got.json()["error"] == "invalid_grant"
        assert not d.oauth.store.view()["grants"][gid]["revoked"]
        assert (await d.refresh(client, first["refresh_token"])).status == 200
        assert not [r for r in d.rows if r["kind"] == "refresh-reuse"]
        await d.close()
    run(main())


def test_a_gemini_grant_lapses_refresh_days_after_its_last_refresh(door, clock):
    async def main():
        d = await door(callbacks=SHIPPED)
        client, first, _ = await gemini(d)
        clock.advance(29 * grants.DAY)
        assert (await d.refresh(client, first["refresh_token"])).status == 200
        clock.advance(30 * grants.DAY + 1)
        assert (await d.refresh(client, first["refresh_token"])).status == 400
        assert d.oauth.store.view()["grants"] == {}
        await d.close()
    run(main())


@pytest.mark.parametrize("how", ["revoke", "revoke-all", "endpoint"])
def test_a_revoke_ends_a_gemini_grant(door, clock, how):
    async def main():
        d = await door(callbacks=SHIPPED)
        client, first, gid = await gemini(d)
        if how == "revoke":
            assert d.oauth.store.revoke(gid, by="cli")
        elif how == "revoke-all":
            d.oauth.store.revoke_all(by="cli")
        else:
            form = {"token": first["refresh_token"], "client_id": client["client_id"],
                    "client_secret": client["client_secret"]}
            got = await request(d.front, "POST", "/revoke", form=form, user_agent=HTTPX,
                                **d.at())
            assert got.status == 200
        got = await d.refresh(client, first["refresh_token"])
        assert got.status == 400 and got.json()["error"] == "invalid_grant"
        assert (await d.mcp(first["access_token"])).status == 401
        await d.close()
    run(main())


def test_an_address_change_stales_a_gemini_grant_until_it_comes_back(door, clock):
    async def main():
        d = await door(callbacks=SHIPPED)
        client, first, _ = await gemini(d)
        await d.swap(OTHER)
        assert (await d.refresh(client, first["refresh_token"], origin=OTHER)).status == 400
        assert (await d.mcp(first["access_token"], origin=OTHER)).status == 401
        await d.swap(ORIGIN)
        assert (await d.refresh(client, first["refresh_token"])).status == 200
        await d.close()
    run(main())


async def rotates_and_reuse_revokes(d, clock, client, first, gid):
    new = (await d.refresh(client, first["refresh_token"])).json()
    assert new["refresh_token"] != first["refresh_token"]
    clock.advance(601)
    got = await d.refresh(client, first["refresh_token"])
    assert got.status == 400 and got.json()["error"] == "invalid_grant"
    assert d.oauth.store.view()["grants"][gid]["revoked_by"] == "refresh-reuse"
    assert [(r["kind"], r.get("rotated")) for r in refresh_rows(d)] == [
        ("refresh", True), ("refresh-reuse", None)]


@pytest.mark.parametrize("uri", [CALLBACK, CHATGPT, GROK])
def test_a_grant_through_any_other_list_rotates_and_is_revoked_on_reuse(door, clock, uri):
    async def main():
        d = await door(callbacks=SHIPPED)
        client = await d.client(redirect_uris=[uri])
        client, first = await d.sign_in(client, redirect_uri=uri)
        await rotates_and_reuse_revokes(d, clock, client, first, d.grant_id())
        await d.close()
    run(main())


def test_an_other_grant_on_googles_callback_rotates(door, clock):
    async def main():
        d = await door(callbacks={"claude": CALLBACKS,
                                  "other": ("https://oauth-redirect.googleusercontent.com/r/*",)})
        client, first, gid = await gemini(d)
        grant = d.oauth.store.view()["grants"][gid]
        assert (grant["app"], grant["identity"]) == ("other", "other-app")
        await rotates_and_reuse_revokes(d, clock, client, first, gid)
        await d.close()
    run(main())


@pytest.mark.parametrize("app", [None, "unreadable", 7])
def test_a_grant_with_no_app_or_an_unreadable_one_rotates(door, clock, app):
    async def main():
        d = await door(callbacks=SHIPPED)
        client, first = await d.sign_in()
        gid = d.grant_id()

        def set_app(data):
            if app is None:
                data["grants"][gid].pop("app")
            else:
                data["grants"][gid]["app"] = app

        d.oauth.store.change(set_app)
        await rotates_and_reuse_revokes(d, clock, client, first, gid)
        await d.close()
    run(main())


def test_an_edit_to_the_lists_after_the_grant_changes_how_neither_refreshes(door, clock):
    async def main():
        d = await door(callbacks=SHIPPED)
        g_client, g_first, g_id = await gemini(d)
        c_client = await d.client(redirect_uris=[CHATGPT])
        c_client, c_first = await d.sign_in(c_client, redirect_uri=CHATGPT)
        c_id = next(gid for gid in d.oauth.store.view()["grants"] if gid != g_id)
        # Gemini's callback moves to redirect_uris, ChatGPT's into the Gemini list.
        d.oauth.callbacks = Callbacks({"claude": CALLBACKS, "gemini": (CHATGPT,),
                                       "other": ("https://oauth-redirect.googleusercontent.com/r/*",)})
        got = await d.refresh(g_client, g_first["refresh_token"])
        assert got.json()["refresh_token"] == g_first["refresh_token"]
        got = await d.refresh(c_client, c_first["refresh_token"])
        assert got.json()["refresh_token"] != c_first["refresh_token"]
        view = d.oauth.store.view()["grants"]
        assert (view[g_id]["app"], view[c_id]["app"]) == ("gemini", "chatgpt")
        await d.close()
    run(main())
