"""What a request's row says of a call that was refused: the answer's code on a tool
call's row, and the grant and the cause on the row of a token that was refused though
its grant is in the file."""

from __future__ import annotations

import asyncio
import json

import pytest
from kit import HTTPX, bearer, call, echo_tool, provider, request

from moxi_connector import calllog, cli, grants
from moxi_connector.oauth import REFUSED_WHYS, _refused_why
from moxi_connector.origin import Origin
from moxi_connector.provider import HOST_FIELDS, Ctx, Result, Tool

OTHER = Origin("other.example.net", 8443)
RESOURCE = "https://door.example.net/mcp"


def run(coro):
    return asyncio.run(coro)


# -- a refused call's code ------------------------------------------------------------------

def _tools(fake) -> dict:
    async def refuses(args, ctx):
        return Result.refused("not-yours", "That one isn't yours.")

    async def errs(args, ctx):
        return Result("It went wrong.", is_error=True)

    async def boom(args, ctx):
        raise KeyError("a detail")

    async def wrong_type(args, ctx):
        return "not a Result"

    async def logs_another(args, ctx):
        ctx.log(refusal="the-tools-own", rows=2)
        return Result.refused("busy", "Busy.")

    async def logs_and_succeeds(args, ctx):
        ctx.log(refusal=args.get("logged"), rows=2)
        return Result("fine")

    strict = {"type": "object", "properties": {"logged": {"type": "string"}},
              "additionalProperties": False}
    return {"demo": provider(
        fake, echo_tool(fake),
        Tool("refuses", "x", {}, refuses), Tool("errs", "x", {}, errs),
        Tool("boom", "x", {}, boom), Tool("wrong_type", "x", {}, wrong_type),
        Tool("logs_another", "x", {}, logs_another),
        Tool("logs_and_succeeds", "x", strict, logs_and_succeeds))}


@pytest.mark.parametrize(("tool", "arguments", "code"), [
    ("refuses", {}, "not-yours"),
    ("errs", {}, "tool-error"),
    ("boom", {}, "tool-error"),
    ("wrong_type", {}, "tool-error"),
    ("logs_another", {}, "busy"),
    ("nobody_serves_this", {}, "unknown-tool"),
    ("logs_and_succeeds", {"logged": 5}, "invalid-arguments"),
])
def test_a_refused_tool_calls_row_holds_the_answers_own_code(front, fake, tool, arguments,
                                                             code):
    async def main():
        f = await front(providers=_tools(fake))
        got = await request(f, "POST", "/mcp", call(tool, arguments), headers=bearer())
        result = got.json()["result"]
        assert result["isError"] and result["structuredContent"]["refusal"] == code
        [row] = [r for r in f.host.calllog.rows if r["kind"] == "request"]
        assert (row["tool"], row["refusal"], row["status"]) == (tool, code, 200)
        await f.close()
    run(main())


@pytest.mark.parametrize("arguments", [{}, {"logged": "left-over"}])
def test_an_answer_that_is_no_refusal_leaves_no_code_on_its_row(front, fake, arguments):
    async def main():
        f = await front(providers=_tools(fake))
        got = await request(f, "POST", "/mcp", call("logs_and_succeeds", arguments),
                            headers=bearer())
        assert got.json()["result"]["isError"] is False
        row = f.host.calllog.rows[-1]
        assert "refusal" not in row and row["rows"] == 2
        got = await request(f, "POST", "/mcp", call("echo", {"say": "hi"}),
                            headers=bearer())
        assert "refusal" not in f.host.calllog.rows[-1]
        await f.close()
    run(main())


def test_a_tool_may_still_log_its_own_refusal_field():
    assert "refusal" not in HOST_FIELDS
    ctx = Ctx(grant_id=None, grant_label=None, request_id="0123456789ab")
    ctx.log(refusal="busy")
    for name in ("refused_grant", "refused_why"):
        with pytest.raises(ValueError, match="the connector's own"):
            ctx.log(**{name: "x"})


# -- a refused token of a grant the file holds ----------------------------------------------

def _grant(**over) -> dict:
    return {"client": "c", "resource": RESOURCE, "refreshed": 1000.0, "revoked": None,
            "access": "h", "access_expires": 1000.0 + grants.ACCESS_LIFE, **over}


def test_the_first_cause_that_holds_names_the_refusal():
    assert REFUSED_WHYS == ("revoked", "ended", "stale", "expired")
    days, late, far = 30, 1000.0 + grants.ACCESS_LIFE, 1000.0 + 30 * grants.DAY
    assert _refused_why(_grant(), 1001.0, days, RESOURCE) is None
    assert _refused_why(_grant(), late - 1, days, RESOURCE) is None
    assert _refused_why(_grant(), late, days, RESOURCE) == "expired"
    assert _refused_why(_grant(access_expires=None), 1001.0, days, RESOURCE) == "expired"
    assert _refused_why(_grant(resource="https://old.example.net/mcp"), 1001.0, days,
                        RESOURCE) == "stale"
    assert _refused_why(_grant(resource="https://old.example.net/mcp"), late, days,
                        RESOURCE) == "stale"
    assert _refused_why(_grant(), far, days, RESOURCE) == "ended"
    assert _refused_why(_grant(resource="https://old.example.net/mcp"), far, days,
                        RESOURCE) == "ended"
    every = _grant(revoked=1500.0, resource="https://old.example.net/mcp")
    assert _refused_why(every, far, days, RESOURCE) == "revoked"
    assert _refused_why(_grant(revoked=1500.0), 1600.0, days, RESOURCE) == "revoked"


def test_a_key_has_no_expiry_of_its_own_but_ends_stales_and_is_revoked():
    key = {"client": grants.KEY_CLIENT, "kind": grants.KEY, "resource": RESOURCE,
           "refreshed": 1000.0, "revoked": None, "tokens": {"access": "h"}}
    days = 30
    assert _refused_why(key, 1000.0 + 20 * grants.DAY, days, RESOURCE) is None
    assert _refused_why(key, 1000.0 + 30 * grants.DAY, days, RESOURCE) == "ended"
    assert _refused_why(key, 1001.0, days, OTHER.resource) == "stale"
    assert _refused_why({**key, "revoked": 1500.0}, 1600.0, days, RESOURCE) == "revoked"


def _last_mcp(d) -> tuple[dict, str | None]:
    return [(row, collapse) for row, _, collapse in d.host.calllog.written
            if row["kind"] == "request" and row["route"] == "mcp"][-1]


def test_a_call_with_an_expired_token_names_its_grant_and_expired(door, clock):
    async def main():
        d = await door()
        _, tokens = await d.sign_in()
        gid = d.grant_id()
        assert (await d.mcp(tokens["access_token"])).status == 200
        row, collapse = _last_mcp(d)
        assert row["grant"] == gid and collapse is None
        assert "refused_grant" not in row and "refused_why" not in row
        clock.advance(grants.ACCESS_LIFE + 1)
        assert (await d.mcp(tokens["access_token"])).status == 401
        row, collapse = _last_mcp(d)
        assert (row["refused_grant"], row["refused_why"]) == (gid, "expired")
        assert row["grant"] is None and row["client"] is None and row["status"] == 401
        assert collapse == "mcp-401-expired"
        await d.close()
    run(main())


@pytest.mark.parametrize("late", [False, True])
def test_a_call_under_a_revoked_sign_in_says_revoked_whatever_its_token(door, clock, late):
    async def main():
        d = await door()
        _, tokens = await d.sign_in()
        gid = d.grant_id()
        assert d.oauth.store.revoke(gid, by="cli")
        if late:
            clock.advance(31 * grants.DAY)
        assert (await d.mcp(tokens["access_token"])).status == 401
        row, collapse = _last_mcp(d)
        assert (row["refused_grant"], row["refused_why"]) == (gid, "revoked")
        assert row["grant"] is None and collapse == "mcp-401-revoked"
        await d.close()
    run(main())


def test_a_call_under_a_sign_in_past_its_life_says_ended(door, clock):
    async def main():
        d = await door()
        _, tokens = await d.sign_in()
        gid = d.grant_id()
        clock.advance(30 * grants.DAY + 1)
        assert (await d.mcp(tokens["access_token"])).status == 401
        row, collapse = _last_mcp(d)
        assert (row["refused_grant"], row["refused_why"]) == (gid, "ended")
        assert row["grant"] is None and collapse == "mcp-401-ended"
        await d.close()
    run(main())


def test_a_call_under_a_stale_sign_in_says_stale(door):
    async def main():
        d = await door()
        _, tokens = await d.sign_in()
        gid = d.grant_id()
        await d.swap(OTHER)
        assert (await d.mcp(tokens["access_token"])).status == 401
        row, collapse = _last_mcp(d)
        assert (row["refused_grant"], row["refused_why"]) == (gid, "stale")
        assert row["grant"] is None and collapse == "mcp-401-stale"
        await d.close()
    run(main())


def test_a_refused_key_is_marked_as_a_sign_in_is(door, clock):
    async def main():
        d = await door()
        key = "moxi_ck_" + "k" * 43
        d.oauth.store.add_key(label="k", identity="muse", resource=d.origin.resource,
                              access_hash=grants.digest(key))
        [gid] = d.oauth.store.view()["grants"]
        clock.advance(grants.ACCESS_LIFE + 1)       # a key has no hour-long token
        assert (await d.mcp(key)).status == 200
        clock.advance(31 * grants.DAY)
        assert (await d.mcp(key)).status == 401
        row, collapse = _last_mcp(d)
        assert (row["refused_grant"], row["refused_why"]) == (gid, "ended")
        assert collapse == "mcp-401-ended"
        await d.close()
    run(main())


def test_a_token_no_grant_holds_leaves_a_strangers_row(door, clock):
    """No token, a token nobody made, one a refresh has replaced and one whose sign-in the
    file has dropped all read as a call without a sign-in."""
    async def main():
        d = await door()
        client, tokens = await d.sign_in()
        new = (await d.refresh(client, tokens["refresh_token"])).json()
        dropped_client, dropped = await d.sign_in(label="tablet")
        clock.advance(30 * grants.DAY + 1)
        # The refresh of a sign-in past its life drops it from the file.
        assert (await d.refresh(dropped_client, dropped["refresh_token"])).status == 400
        assert all(g["label"] != "tablet" for g in d.oauth.store.view()["grants"].values())
        for access in (None, "nothing", tokens["access_token"], dropped["access_token"]):
            assert (await d.mcp(access)).status == 401
            row, collapse = _last_mcp(d)
            assert "refused_grant" not in row and "refused_why" not in row, access
            assert row["grant"] is None and collapse == "mcp-401"
        assert new["access_token"] != tokens["access_token"]
        await d.close()
    run(main())


def test_only_the_guard_of_mcp_marks_a_refused_token(door, clock):
    """`/revoke` looks a token up the same way; its row carries no mark."""
    async def main():
        d = await door()
        client, tokens = await d.sign_in()
        clock.advance(grants.ACCESS_LIFE + 1)
        form = {"token": tokens["access_token"], "client_id": client["client_id"],
                "client_secret": client["client_secret"]}
        got = await request(d.front, "POST", "/revoke", form=form, user_agent=HTTPX)
        assert got.status == 200
        [row] = [r for r in d.rows if r["kind"] == "request" and r["route"] == "revoke"]
        assert "refused_grant" not in row and "refused_why" not in row
        await d.close()
    run(main())


def test_one_request_never_inherits_anothers_mark(door, clock):
    async def main():
        d = await door()
        _, old = await d.sign_in()
        clock.advance(grants.ACCESS_LIFE + 1)
        _, new = await d.sign_in(label="tablet")
        got = await asyncio.gather(d.mcp(old["access_token"]), d.mcp(new["access_token"]),
                                   d.mcp("nothing"), d.mcp(old["access_token"]))
        assert [g.status for g in got] == [401, 200, 401, 401]
        rows = [row for row, _, _ in d.host.calllog.written
                if row["kind"] == "request" and row["route"] == "mcp"]
        marked = [r for r in rows if "refused_why" in r]
        assert len(marked) == 2 and all(r["grant"] is None for r in marked)
        assert all("refused_grant" not in r for r in rows if r["status"] == 200)
        await d.close()
    run(main())


def test_a_flood_of_each_kind_is_summed_under_its_own_class(door, clock, tmp_path):
    """The door's classes, written through the day-file writer: the first rows of each
    class in a minute are whole and the rest one summary a class."""
    async def main():
        d = await door()
        _, tokens = await d.sign_in()
        clock.advance(grants.ACCESS_LIFE + 1)
        for _ in range(40):
            assert (await d.mcp(tokens["access_token"])).status == 401
            assert (await d.mcp("nothing")).status == 401
        await d.close()
        return [(row, durable, collapse) for row, durable, collapse in d.host.calllog.written
                if row["kind"] == "request" and row["route"] == "mcp"]
    written = run(main())
    at = [1_800_000_000.0]
    log = calllog.CallLog(tmp_path, clock=lambda: at[0])
    for row, durable, collapse in written:
        log.write(row, durable=durable, collapse=collapse)
    at[0] += 60
    log.flush()
    log.close()
    [path] = tmp_path.glob("*.jsonl")
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    whole = [r for r in rows if r["kind"] == "request"]
    assert len([r for r in whole if r.get("refused_why") == "expired"]) == (
        calllog.COLLAPSE_AFTER)
    assert len([r for r in whole if "refused_why" not in r]) == calllog.COLLAPSE_AFTER
    summaries = {r["class"]: r["count"] for r in rows if r["kind"] == "summary"}
    assert summaries == {"mcp-401-expired": 40 - calllog.COLLAPSE_AFTER,
                         "mcp-401": 40 - calllog.COLLAPSE_AFTER}


# -- both, as `moxi connector log` shows them -----------------------------------------------

def test_the_log_shows_a_refused_calls_code_and_an_expired_tokens_cause(door, clock, fake,
                                                                        capsys):
    async def main():
        d = await door(providers=_tools(fake))
        _, tokens = await d.sign_in()
        gid = d.grant_id()
        got = await d.mcp(tokens["access_token"], call("refuses"))
        assert got.json()["result"]["isError"]
        clock.advance(grants.ACCESS_LIFE + 1)
        assert (await d.mcp(tokens["access_token"], call("refuses"))).status == 401
        await d.close()
        return gid, [(row, durable, collapse)
                     for row, durable, collapse in d.host.calllog.written
                     if row["kind"] == "request" and row["route"] == "mcp"]
    gid, written = run(main())
    log = calllog.CallLog()
    for row, durable, collapse in written:
        log.write(row, durable=durable, collapse=collapse)
    log.close()
    assert cli.main(["log"]) == 0
    first, second = capsys.readouterr().out.splitlines()
    assert " request " in first and " refusal=not-yours " in first
    assert f" grant={gid} " in first and "refused_why" not in first
    assert f" refused_grant={gid} refused_why=expired " in second
    assert " grant=" not in second and " refusal=" not in second
    assert cli.main(["log", "--json"]) == 0
    one, two = (json.loads(line) for line in capsys.readouterr().out.splitlines())
    assert (one["refusal"], one["grant"], one["tool"]) == ("not-yours", gid, "refuses")
    assert (two["refused_grant"], two["refused_why"], two["grant"]) == (gid, "expired", None)
