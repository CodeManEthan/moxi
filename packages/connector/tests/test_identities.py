"""A grant's identity and keys: the mint's refusals, where an identity grant and a key keep
their token hashes, which providers serve them, a key from its mint to its lapse, its
staleness and its revoke, and what the connector hands the providers that act as the
caller."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import re
import threading
from types import SimpleNamespace

import pytest
from conftest import ORIGIN
from kit import Fake, call, echo_tool, provider, rpc
from moxi import ipc

from moxi_connector import codes, grants, startup
from moxi_connector.callbacks import Callbacks
from moxi_connector.oauth import OAuth
from moxi_connector.origin import Origin
from moxi_connector.provider import Gate, Provider, Reading, Section
from moxi_connector.providers import Registry
from signin_kit import CALLBACKS

OTHER = Origin("other.example.net", 8443)
PEER = SimpleNamespace(pid=4242)
TOKEN_FIELDS = ("access", "access_expires", "refresh", "retired", "previous", "rotated",
                "replacement_used")


def run(coro):
    return asyncio.run(coro)


def let_through() -> Gate:
    return Gate(peer=lambda peer: None, shell=lambda env: None)


def caller(*, refuse=None, seen=None, fail=False, **kw) -> Provider:
    def on_identities(ids):
        if fail:
            raise RuntimeError("no")
        if seen is not None:
            seen.append(ids)

    return Provider(identity="caller", gate=let_through(), on_identities=on_identities,
                    check_identity=lambda name: refuse, **kw)


def minting(providers, *, resource=ORIGIN.resource):
    from moxi_connector.calllog import MemoryLog

    reg = Registry.of(providers)
    run(reg.start({}))
    oauth = OAuth(grants.Store(), MemoryLog(), callbacks={"claude": CALLBACKS})
    changes = []
    oauth.on_change = lambda: changes.append(1)
    mint = codes.mint_method(oauth, reg)
    key = codes.mint_key_method(oauth, reg, lambda: resource)
    return oauth, (lambda p: run(mint(PEER, p))), (lambda p: run(key(PEER, p))), changes


# -- the mint ------------------------------------------------------------------------------------

def test_a_code_naming_an_identity_is_refused_when_no_module_acts_as_one(config_file):
    oauth, mint, _, _ = minting({"gate": Provider(gate=let_through())})
    with pytest.raises(ipc.RpcError) as e:
        mint({"label": "x", "identity": "grok-bot"})
    assert e.value.code == codes.REFUSED and e.value.message == codes.NO_IDENTITY_TAKER
    assert oauth.codes.count() == 0
    [row] = [r for r in oauth.calllog.rows if r["kind"] == "code-refused"]
    assert row["check"] == "identity"
    assert mint({"label": "x"})["identity"] is None


@pytest.mark.parametrize("name", ["Grok", "1bot", "-x", "a" * 65, "grok_bot", "grök"])
def test_a_name_that_isnt_an_identity_is_refused(config_file, name):
    _, mint, key, _ = minting({"comms": caller()})
    for verb in (mint, key):
        with pytest.raises(ipc.RpcError) as e:
            verb({"identity": name})
        assert e.value.code == codes.BAD_PARAMS and e.value.message == codes.BAD_IDENTITY


def test_a_caller_providers_check_refuses_in_its_own_words(config_file):
    oauth, mint, key, _ = minting({"comms": caller(refuse="grok-bot is an agent's name")})
    for verb in (mint, key):
        with pytest.raises(ipc.RpcError) as e:
            verb({"identity": "grok-bot"})
        assert e.value.message == "grok-bot is an agent's name"
        assert e.value.data == {"check": "identity", "module": "comms"}
    assert oauth.codes.count() == 0 and oauth.store.view()["grants"] == {}


def test_a_code_naming_an_identity_carries_it_to_its_grant(config_file):
    oauth, mint, _, _ = minting({"comms": caller()})
    got = mint({"label": "bot", "identity": "grok-bot"})
    assert got["identity"] == "grok-bot"
    assert oauth.codes.take(got["code"]).identity == "grok-bot"
    [row] = [r for r in oauth.calllog.rows if r["kind"] == "code-minted"]
    assert row["identity"] == "grok-bot"


def test_a_key_needs_an_identity_and_an_address(config_file):
    _, _, key, _ = minting({"comms": caller()})
    with pytest.raises(ipc.RpcError) as e:
        key({"label": "muse"})
    assert e.value.message == codes.KEY_NEEDS_IDENTITY
    _, _, key, _ = minting({"comms": caller()}, resource=None)
    with pytest.raises(ipc.RpcError) as e:
        key({"identity": "muse"})
    assert e.value.message == codes.NO_ADDRESS


def test_a_minted_key_rests_as_its_hash_and_is_shown_once(config_file):
    oauth, _, key, changes = minting({"comms": caller()})
    got = key({"label": "muse", "identity": "muse"})
    assert re.fullmatch(r"moxi_ck_[A-Za-z0-9_-]{43}", got["key"])
    grant = oauth.store.view()["grants"][got["grant"]]
    assert grant["kind"] == "key" and grant["client"] == grants.KEY_CLIENT
    assert grant["app"] is None and grant["identity"] == "muse"
    assert grant["resource"] == ORIGIN.resource
    assert grant["tokens"] == {"access": grants.digest(got["key"])}
    assert got["key"] not in oauth.store.path.read_text()
    [row] = [r for r in oauth.calllog.rows if r["kind"] == "key-minted"]
    assert (row["grant"], row["label"], row["identity"]) == (got["grant"], "muse", "muse")
    assert got["key"] not in json.dumps(oauth.calllog.rows)
    assert changes == [1]


# -- where the token hashes rest -------------------------------------------------------------------

def test_an_identity_grant_and_a_key_keep_no_token_hash_at_the_top_level(door):
    async def main():
        d = await door()
        await d.sign_in(identity="grok-bot")
        await d.sign_in(label="claude")
        d.oauth.store.add_key(label="k", identity="muse", resource=d.origin.resource,
                              access_hash=grants.digest("moxi_ck_x"))
        by_label = {g["label"]: g for g in d.oauth.store.view()["grants"].values()}
        for label in ("phone", "k"):
            assert not set(TOKEN_FIELDS) & set(by_label[label]), label
            assert by_label[label]["tokens"]["access"]
            assert "refreshed" in by_label[label]
        assert set(TOKEN_FIELDS) <= set(by_label["claude"])
        assert "tokens" not in by_label["claude"] and by_label["claude"]["identity"] is None
        await d.close()
    run(main())


# -- which providers serve a grant ---------------------------------------------------------------

def mixed(fake: Fake) -> dict:
    old = provider(fake, echo_tool(fake, "old_echo"))
    new = dataclasses.replace(provider(fake, echo_tool(fake, "new_echo")), identity="none")
    return {"old": old, "new": new}


async def grant_of(d, case):
    """An access token for each kind of grant."""
    if case == "key-none":
        key = "moxi_ck_" + "n" * 43
        d.oauth.store.change(lambda data: data["grants"].update(k0000000={
            "client": "key", "label": None, "resource": d.origin.resource, "kind": "key",
            "app": None, "identity": None, "made": d.clock(), "used": None,
            "refreshed": d.clock(), "tokens": {"access": grants.digest(key)},
            "revoked": None, "revoked_by": None}))
        return key
    if case == "key":
        key = "moxi_ck_" + "k" * 43
        d.oauth.store.add_key(label=None, identity="muse", resource=d.origin.resource,
                              access_hash=grants.digest(key))
        return key
    _, tokens = await d.sign_in(identity="grok-bot" if case == "named" else None)
    return tokens["access_token"]


@pytest.mark.parametrize("case", ["key-none", "key", "named"])
def test_an_undeclared_provider_is_left_out_and_refused_for_a_key_or_a_named_grant(
        door, fake, case):
    async def main():
        d = await door(providers=mixed(fake))
        access = await grant_of(d, case)
        got = await d.mcp(access, rpc("tools/list", rid=2))
        assert [t["name"] for t in got.json()["result"]["tools"]] == [
            "facilitate", "new_echo"]
        got = (await d.mcp(access, call("old_echo"))).json()["result"]
        assert got["isError"] is True
        text = got["content"][0]["text"]
        if case != "key-none":
            name = "grok-bot" if case == "named" else "muse"
            assert text == (f"This sign-in acts as {name}, and the module serving old_echo "
                            "was built before sign-ins had identities; upgrade it.")
        else:
            assert text == ("This key can be served only by modules built for keys, and the "
                            "module serving old_echo was built before them; upgrade it.")
        assert [c[0] for c in fake.calls] == []
        assert got["structuredContent"]["refusal"] == "identity-unsupported"
        assert d.rows[-1]["tool"] == "old_echo"
        assert d.rows[-1]["refusal"] == "identity-unsupported"
        assert (await d.mcp(access, call("new_echo"))).json()["result"].get("isError") is not True
        await d.close()
    run(main())


def test_an_undeclared_provider_serves_a_sign_in_that_names_none(door, fake):
    async def main():
        d = await door(providers=mixed(fake))
        access = await grant_of(d, "plain")
        got = await d.mcp(access, rpc("tools/list", rid=2))
        assert sorted(t["name"] for t in got.json()["result"]["tools"]) == [
            "facilitate", "new_echo", "old_echo"]
        assert (await d.mcp(access, call("old_echo"))).json()["result"].get("isError") is not True
        assert [c[2].grant_identity for c in fake.calls] == [None]
        await d.close()
    run(main())


class Ctx:
    def __init__(self, identity=None, *, bound=False):
        self.fields = {}
        self.grant_identity = identity
        self._bound = bound

    def log(self, **fields):
        self.fields.update(fields)


@pytest.mark.parametrize(("identity", "bound", "shown"), [
    (None, False, ["old", "new", "as"]),
    ("grok-bot", True, ["new", "as"]),
    (None, True, ["new", "as"]),
])
def test_sections_and_session_hand_offs_follow_the_provider_rule(identity, bound, shown):
    took, took_as, read_as = [], [], []
    old = Provider(section=Section("work", "Old", lambda: Reading(["old"])),
                   on_chat_session=took.append)
    new = Provider(identity="none", section=Section("notes", "New", lambda: Reading(["new"])))
    mail = caller(section=Section("mail", "Mail", lambda: Reading(["plain"]),
                                  read_as=lambda who: read_as.append(who) or Reading(["as"])),
                  on_chat_session_as=lambda s, who: took_as.append((s, who)))
    reg = Registry.of({"a": old, "b": new, "c": mail})
    run(reg.start({}))
    reg.startup.wait_s = reg.startup.session_wait_s = 2
    session = "session_" + "a1B2" * 6
    result = run(reg.startup.call({"identifier": "alpha", "session": session},
                                  Ctx(identity, bound=bound)))
    for line in ("old", "new", "as", "plain"):
        assert (f"\n{line}\n" in result.text + "\n") == (line in shown), line
    assert read_as == [identity]
    assert took_as == [(session, identity)]
    assert took == ([] if bound else [session])


def _ask(provider, identity, *, bound):
    """One `startup` call against `provider`, and what it logged."""
    reg = Registry.of({"comms": provider})
    run(reg.start({}))
    reg.startup.wait_s = reg.startup.session_wait_s = 2
    session = "session_" + "a1B2" * 6
    ctx = Ctx(identity, bound=bound)
    result = run(reg.startup.call({"identifier": "alpha", "session": session}, ctx))
    return session, ctx, result


def test_a_named_grant_reaches_on_chat_session_as_and_not_the_identifier():
    identified, took_as, plain = [], [], []
    mail = caller(
        on_chat_session_as=lambda session, who: took_as.append((session, who)) or "works",
        on_identified_session=lambda identifier, session: identified.append(
            (identifier, session)) or True,
        on_chat_session=plain.append)
    session, ctx, _result = _ask(mail, "grok-app", bound=True)
    assert took_as == [(session, "grok-app")]
    assert identified == [] and plain == []
    assert ctx.fields["session"] == "recorded" and ctx.fields["session_word"] == "works"
    assert ctx.fields["session_failed"] == 0


def test_a_grant_that_names_none_keeps_the_identifier_when_both_takers_are_declared():
    identified, took_as, plain = [], [], []
    mail = caller(
        on_chat_session_as=lambda session, who: took_as.append((session, who)) or "works",
        on_identified_session=lambda identifier, session: identified.append(
            (identifier, session)) or True,
        on_chat_session=plain.append)
    session, ctx, _result = _ask(mail, None, bound=False)
    assert identified == [("alpha", session)]
    assert took_as == [] and plain == []
    assert ctx.fields["session"] == "recorded" and "session_word" not in ctx.fields


def test_a_grant_that_names_none_without_on_identified_session_uses_on_chat_session_as():
    took_as, plain = [], []
    mail = caller(on_chat_session_as=lambda session, who: took_as.append((session, who)),
                  on_chat_session=plain.append)
    session, ctx, _result = _ask(mail, None, bound=False)
    assert took_as == [(session, None)] and plain == []
    assert ctx.fields["session"] == "recorded"


@pytest.mark.parametrize(("identity", "bound"), [(None, False), ("grok-app", True)])
@pytest.mark.parametrize("has_identified", [True, False])
def test_a_provider_without_on_chat_session_as_is_handed_the_id_as_before(
        identity, bound, has_identified):
    identified, plain = [], []

    def take_identified(name, session):
        identified.append((name, session))
        return True

    provider = Provider(identity="none", on_chat_session=plain.append,
                        on_identified_session=take_identified if has_identified else None)
    session, ctx, _result = _ask(provider, identity, bound=bound)
    if has_identified:
        assert identified == [("alpha", session)] and plain == []
    else:
        assert identified == [] and plain == [session]
    assert ctx.fields["session"] == "recorded" and ctx.fields["session_failed"] == 0


def test_a_provider_that_declares_no_identity_is_handed_the_id_as_before():
    identified, took_as, plain = [], [], []
    old = Provider(
        on_identified_session=lambda identifier, session: identified.append(
            (identifier, session)) or True,
        on_chat_session=plain.append,
        on_chat_session_as=lambda session, who: took_as.append((session, who)))
    session, ctx, _result = _ask(old, None, bound=False)
    assert identified == [("alpha", session)]
    assert took_as == [] and plain == []
    assert ctx.fields["session"] == "recorded"


@pytest.mark.parametrize(("identity", "bound", "who"), [
    ("grok-app", True, "grok-app"),
    (None, False, None),
])
def test_on_chat_session_as_answering_false_is_not_taken_and_not_failed(
        identity, bound, who, caplog):
    seen = []

    def take(session, handed):
        seen.append((session, handed))
        return False

    mail = caller(on_chat_session_as=take,
                  section=Section("mail", "Mail", lambda: Reading(["m"])))
    with caplog.at_level("DEBUG", logger="moxi.connector.startup"):
        session, ctx, result = _ask(mail, identity, bound=bound)
    assert seen == [(session, who)]
    assert ctx.fields["session"] == "not-taken" and ctx.fields["session_failed"] == 0
    assert caplog.records == []
    assert startup.SESSION_NOT_TAKEN in result.text
    assert "Mail\nm" in result.text


def test_a_broken_on_identified_session_blocks_only_a_grant_that_names_none():
    took_as = []

    def take(session, who):
        took_as.append((session, who))

    mail = caller(on_chat_session_as=take, on_identified_session="not a function")
    reg = Registry.of({"comms": mail})
    run(reg.start({}))
    rows = {row.name: row for row in reg.status_rows()}
    assert rows["comms session"].level == "warn"
    assert "names no identity is handed no session id" in rows["comms session"].text
    reg.startup.wait_s = reg.startup.session_wait_s = 2
    session = "session_" + "a1B2" * 6
    named, plain = Ctx("grok-app", bound=True), Ctx(None, bound=False)
    run(reg.startup.call({"identifier": "alpha", "session": session}, named))
    run(reg.startup.call({"identifier": "alpha", "session": session}, plain))
    assert took_as == [(session, "grok-app")]
    assert named.fields["session"] == "recorded"
    assert plain.fields["session"] == "not-taken" and plain.fields["session_failed"] == 0


def test_a_broken_on_chat_session_leaves_the_id_to_on_chat_session_as():
    took_as = []

    def take(session, who):
        took_as.append((session, who))

    mail = caller(on_chat_session_as=take, on_chat_session="not a function")
    reg = Registry.of({"comms": mail})
    run(reg.start({}))
    rows = {row.name: row for row in reg.status_rows()}
    assert rows["comms session"].level == "warn"
    assert rows["comms session"].text == (
        "its on_chat_session can't be called, so the id is handed through "
        "on_chat_session_as")
    reg.startup.wait_s = reg.startup.session_wait_s = 2
    session = "session_" + "a1B2" * 6
    named, plain = Ctx("grok-app", bound=True), Ctx(None, bound=False)
    run(reg.startup.call({"identifier": "alpha", "session": session}, named))
    run(reg.startup.call({"identifier": "alpha", "session": session}, plain))
    assert took_as == [(session, "grok-app"), (session, None)]
    assert named.fields["session"] == "recorded" and plain.fields["session"] == "recorded"


@pytest.mark.parametrize("answer", [True, 1, {"word": "works"}])
@pytest.mark.parametrize(("identity", "bound"), [("grok-app", True), (None, False)])
def test_on_chat_session_as_answering_neither_false_nor_text_counts_as_taken(
        identity, bound, answer, caplog):
    mail = caller(on_chat_session_as=lambda session, who: answer)
    reg = Registry.of({"comms": mail})
    run(reg.start({}))
    [(module, take)] = reg.takers(bound=bound, identity=identity)
    assert module == "comms" and take("alpha", "session_" + "a1B2" * 6) is None
    with caplog.at_level("DEBUG", logger="moxi.connector.startup"):
        _session, ctx, _result = _ask(mail, identity, bound=bound)
    assert ctx.fields["session"] == "recorded" and ctx.fields["session_failed"] == 0
    assert "session_word" not in ctx.fields
    assert caplog.records == []


# -- a key from its mint to its revoke -----------------------------------------------------------

def test_a_key_works_until_it_lapses_and_each_use_moves_its_lapse_on(door, clock):
    async def main():
        d = await door()
        key = await grant_of(d, "key")
        for _ in range(3):
            clock.advance(29 * grants.DAY)
            assert (await d.mcp(key)).status == 200
        clock.advance(30 * grants.DAY + 1)
        assert (await d.mcp(key)).status == 401
        await d.close()
    run(main())


def test_a_key_is_stale_while_the_address_differs_and_a_revoke_ends_it(door):
    async def main():
        d = await door()
        key = await grant_of(d, "key")
        await d.swap(OTHER)
        assert (await d.mcp(key, origin=OTHER)).status == 401
        await d.swap(ORIGIN)
        assert (await d.mcp(key)).status == 200
        [row] = grants.listing(d.oauth.store.view(), resource=d.origin.resource,
                               now=d.clock(), days=30)
        assert (row["kind"], row["app"], row["identity"]) == ("key", None, "muse")
        d.oauth.store.revoke_all(by="cli")
        assert (await d.mcp(key)).status == 401
        await d.close()
    run(main())


def test_a_key_is_no_refresh_token(door):
    async def main():
        d = await door()
        key = await grant_of(d, "key")
        client, _ = await d.sign_in()
        got = await d.refresh(client, key)
        assert got.status == 400 and got.json()["error"] == "invalid_grant"
        await d.close()
    run(main())


# -- what the caller providers are handed ----------------------------------------------------------

def test_the_identities_reach_each_caller_and_a_failure_is_counted_on_its_row():
    seen = []
    reg = Registry.of({"comms": caller(seen=seen), "bad": caller(fail=True),
                       "plain": Provider()})
    run(reg.start({}))
    ids = frozenset({None, "grok-bot"})
    for thread in reg.push_identities(ids):
        thread.join(5)
    assert seen == [ids]
    rows = {r.name: r for r in reg.status_rows()}
    assert rows["bad identities"].level == "warn"
    assert "failed 1 time, last: RuntimeError" in rows["bad identities"].text
    assert rows["plain identity kind"].level == "warn"
    for thread in reg.push_identities(frozenset({None})):
        thread.join(5)
    assert "plain identity kind" not in {r.name for r in reg.status_rows()}


def test_a_refused_declaration_is_read_as_unset_and_always_named():
    reg = Registry.of({"odd": Provider(identity="everyone"),
                       "half": Provider(identity="caller")})
    run(reg.start({}))
    rows = {r.name: r for r in reg.status_rows()}
    assert "isn't one of caller, none" in rows["odd identity kind"].text
    assert "declares no on_identities" in rows["half identity kind"].text
    assert reg.callers() == []


def test_the_grants_identities_count_every_live_grant_stale_or_not(door, clock):
    async def main():
        d = await door()
        pushed = []
        d.oauth.on_change = lambda: pushed.append(d.oauth.identities())
        await d.sign_in(identity="grok-bot")
        await d.sign_in()
        await d.swap(OTHER)
        assert d.oauth.identities() == frozenset({None, "grok-bot"})
        assert pushed[-1] == frozenset({None, "grok-bot"})
        clock.advance(31 * grants.DAY)
        assert d.oauth.identities() == frozenset()
        await d.close()
    run(main())


def test_a_change_handed_on_never_fails_the_sign_in(door):
    async def main():
        d = await door()
        d.oauth.on_change = lambda: 1 / 0
        await d.sign_in()
        await d.close()
    run(main())


def test_one_push_runs_each_callers_hook_in_a_thread_of_its_own():
    started, release = threading.Event(), threading.Event()

    def slow(ids):
        started.set()
        release.wait(5)

    reg = Registry.of({"slow": Provider(identity="caller", on_identities=slow,
                                        check_identity=lambda n: None)})
    run(reg.start({}))
    [thread] = reg.push_identities(frozenset())
    assert started.wait(5) and thread.is_alive()
    release.set()
    thread.join(5)


def test_the_callbacks_object_is_what_the_door_reads():
    assert isinstance(OAuth(grants.Store(), None, callbacks={"claude": CALLBACKS}).callbacks,
                      Callbacks)
