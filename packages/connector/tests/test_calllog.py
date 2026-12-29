"""The call log on disk: no secret ever written, collapse through the core's option, no
roll, and the 30-day deletion."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import stat

import pytest
from kit import TOKEN, bearer, call, request

from moxi_connector import calllog
from moxi_connector.calllog import CallLog
from moxi_connector.provider import FORBIDDEN, Provider, Result, Tool

DAY = 86400.0
#: 2026-11-04T10:44:00Z
T0 = dt.datetime(2026, 11, 4, 10, 44, tzinfo=dt.UTC).timestamp()


class Clock:
    def __init__(self, t: float = T0):
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def logdir(tmp_path):
    """A directory of the test's own: the fence keeps its home in the test's tmp_path."""
    out = tmp_path / "calls"
    out.mkdir()
    return out


def rows_of(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def every_byte(log_dir) -> bytes:
    return b"".join(p.read_bytes() for p in sorted(log_dir.iterdir()))


def test_the_day_file_is_private_and_holds_one_object_per_line(logdir):
    clock = Clock()
    log = CallLog(logdir / "day", clock=clock)
    calllog.event(log, "register", client="c1")
    log.write({"at": calllog.now(), "kind": "request", "status": 200}, durable=False,
              collapse=None)
    path = logdir / "day" / "2026-11-04.jsonl"
    assert [r["kind"] for r in rows_of(path)] == ["register", "request"]
    if os.name == "posix":  # Windows keeps no mode bits
        assert stat.S_IMODE(os.stat(logdir / "day").st_mode) == 0o700
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_the_writer_passes_the_refusal_and_durability_to_the_core(logdir, monkeypatch):
    from moxi import files

    seen = []
    real = files.append_record
    monkeypatch.setattr(files, "append_record",
                        lambda path, row, **kw: seen.append(kw) or real(path, row, **kw))
    log = CallLog(logdir, clock=Clock())
    log.write({"at": "x", "kind": "token"}, durable=True, collapse=None)
    log.write({"at": "x", "kind": "request"}, durable=False, collapse="401")
    assert seen[0]["max_bytes"] is None and seen[0]["refuse"] == FORBIDDEN
    assert seen[0]["durable"] is True and seen[0]["collapse"] is None
    assert seen[1]["durable"] is False and seen[1]["collapse"] == (log.window, "401")


@pytest.mark.parametrize("row", [
    {"kind": "request", "token": "t0ken-value"},
    {"kind": "request", "authorization": "Bearer t0ken-value"},
    {"kind": "request", "nested": {"code": "t0ken-value"}},
    {"kind": "request", "list": [{"text": "t0ken-value"}]},
    {"kind": "request", "query_string": "code=t0ken-value"},
])
def test_a_refused_field_at_any_depth_writes_nothing(logdir, row):
    log = CallLog(logdir, clock=Clock())
    with pytest.raises(ValueError):
        log.write({"at": "x", **row}, durable=True, collapse=None)
    with pytest.raises(ValueError):
        log.write({"at": "x", **row}, durable=False, collapse="401")
    assert b"t0ken-value" not in every_byte(logdir)


@pytest.mark.parametrize("row", [
    {"kind": "request", "Authorization": "Bearer t0ken-value"},
    {"kind": "request", "nested": {"TOKEN": "t0ken-value"}},
    {"kind": "request", "list": [{"Text": "t0ken-value"}]},
])
def test_a_refused_field_in_another_case_writes_nothing_in_either_writer(logdir, row):
    log = CallLog(logdir, clock=Clock())
    for durable, collapse in ((True, None), (False, "mcp-401")):
        with pytest.raises(ValueError):
            log.write({"at": "x", **row}, durable=durable, collapse=collapse)
        with pytest.raises(ValueError):
            calllog.MemoryLog().write({"at": "x", **row}, durable=durable,
                                      collapse=collapse)
    assert b"t0ken-value" not in every_byte(logdir)


def test_no_token_or_code_the_door_saw_reaches_a_day_file(front, fake, logdir):
    """Requests carrying a token, a code in the query, an Authorization header and a body
    with a code; a provider that tries to log a code and a message body. Then every day
    file is searched for each secret."""
    secrets_used = [TOKEN, "bad-token-1234", "one-time-code-5678", "message body 9012"]

    async def leaky(args, ctx):
        with pytest.raises(ValueError):
            ctx.log(code="one-time-code-5678")
        with pytest.raises(ValueError):
            ctx.log(details={"text": "message body 9012"})
        ctx.log(sent=["m1"])
        return Result("sent")

    tool = Tool("leaky", "Logs too much.", {"type": "object"}, leaky)

    async def main():
        f = await front(providers={"demo": Provider(tools=(tool,))})
        f.host.calllog = CallLog(logdir, clock=Clock())
        await request(f, "POST", "/mcp", call("leaky"), headers=bearer())
        await request(f, "POST", "/mcp", call("leaky"), headers=bearer("bad-token-1234"))
        await request(f, "GET", "/authorize", headers=[("x-forwarded-for", "203.0.113.9")])
        await request(f, "POST", "/token",
                      raw=b"grant_type=authorization_code&code=one-time-code-5678")
        await request(f, "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                          "params": {"name": "leaky", "arguments": {
                                              "text": "message body 9012"}}},
                      headers=bearer())
        f.host.calllog.close()
        await f.close()
    asyncio.run(main())
    data = every_byte(logdir)
    assert data, "the door wrote no row"
    for secret in secrets_used:
        assert secret.encode() not in data, secret
    rows = [json.loads(line) for line in data.splitlines()]
    requests = [row for row in rows if row["kind"] == "request"]
    assert {"sent": ["m1"]}.items() <= requests[0].items()
    assert requests[0]["grant"] and requests[1]["status"] == 401
    assert requests[2]["forwarded_for_untrusted"] == "203.0.113.9"
    for row in rows:
        assert not FORBIDDEN.intersection(row)


def test_the_call_shape_row_holds_names_only_once_and_no_header_or_meta_value(front):
    marker = "value-" + "must-not-land"

    async def main():
        f = await front()
        body = call("echo", {"say": "hi"})
        body["params"]["_meta"] = {"shape-field": marker}
        for _ in range(2):
            await request(f, "POST", "/mcp", body,
                          headers=[*bearer(), ("x-shape-field", marker)])
        await f.close()
        return f.host.calllog.rows

    rows = asyncio.run(main())
    [shape] = [row for row in rows if "header_names" in row]
    assert "x-shape-field" in shape["header_names"]
    assert "shape-field" in shape["meta_names"]
    assert marker not in json.dumps(rows)


def test_session_and_token_shaped_names_are_counted_and_never_written(front):
    session_name = "session_" + "q" * 16
    token_name = "z" * 24

    async def main():
        f = await front()
        body = call("echo", {"say": "hi"})
        body["params"]["_meta"] = {session_name: "meta marker"}
        await request(f, "POST", "/mcp", body,
                      headers=[*bearer(), (token_name, "header marker")])
        await f.close()
        return f.host.calllog.rows

    rows = asyncio.run(main())
    [shape] = [row for row in rows if "header_names" in row]
    assert shape["names_hidden"] == 2
    written = json.dumps(rows)
    assert session_name not in written and token_name not in written
    assert "meta marker" not in written and "header marker" not in written


Q16, HEX = "q" * 16, "0123456789abcdef"


@pytest.mark.parametrize(("name", "opaque"), [
    *((name, True) for name in (
        f"session_{Q16}", f"chat/session_{Q16}", f"session:cse_{Q16}", f"x.session_{Q16}",
        "session_" + "q" * 15, "eyJhbGciOi.eyJzdWIiOi.c2lnbmF0dXJl", f"id:{HEX}",
        "tok=" + "Z9" * 16, HEX * 2, "01234567-0123-0123-0123-0123456789ab", "q" * 23,
        "id-20250618123456", "x-a8f3kq92", "chat-deadbeefcafe", "key.QwErTyUiOpAsDf",
        "x" * 78 + "-" + HEX)),
    *((name, False) for name in (
        "x-claude-code-session-id", "anthropic-conversation-id",
        "x-anthropic-conversation-id", "strict-transport-security",
        "upgrade-insecure-requests", "openai-conversation-id", "anthropic/conversation-id",
        "mcp-protocol-version", "mcp-session-id", "session_id", "session_identifier",
        "x-cloud-trace-context-value", "sec-websocket-extensions", "x-b3-traceid",
        "progressToken", "io.modelcontextprotocol/clientCapabilities",
        "access-control-allow-credentials", "x-base64url-protocol2")),
])
def test_a_name_is_hidden_for_an_id_or_token_in_it_and_written_when_made_of_words(
        name, opaque):
    from moxi_connector.app import _call_names

    body = json.dumps({"params": {"_meta": {name: "value"}}}).encode()
    assert _call_names(body, []) == ((), () if opaque else (name,), int(opaque))


def test_calls_without_a_grant_use_up_no_name_set(front):
    from moxi_connector.app import CALL_NAME_SETS_MAX

    async def main():
        f = await front()
        for number in range(CALL_NAME_SETS_MAX + 5):
            got = await request(f, "POST", "/mcp", call("echo", {"say": "hi"}),
                                headers=[(f"x-scan-{number}", "value")])
            assert got.status == 401
        await request(f, "POST", "/mcp", call("echo", {"say": "hi"}),
                      headers=[*bearer(), ("x-real-field", "value")])
        await f.close()
        return f.host.calllog.rows

    rows = asyncio.run(main())
    [named] = [row for row in rows if "header_names" in row]
    assert named["grant"] and "x-real-field" in named["header_names"]


def test_call_shape_rows_keep_sixty_four_names_and_twenty_shapes(front):
    from moxi_connector.app import CALL_NAMES_MAX, CALL_NAME_SETS_MAX

    async def main():
        f = await front()
        for number in range(CALL_NAME_SETS_MAX + 5):
            body = call("echo", {"say": "hi"})
            body["params"]["_meta"] = {
                **{f"field-{index:02d}": "x" for index in range(CALL_NAMES_MAX + 10)},
                f"a-shape-{number:02d}": "x",
            }
            await request(f, "POST", "/mcp", body, headers=bearer())
        await f.close()
        return [row for row in f.host.calllog.rows if "header_names" in row]

    rows = asyncio.run(main())
    assert len(rows) == CALL_NAME_SETS_MAX
    assert all(len(row["header_names"]) + len(row["meta_names"]) == CALL_NAMES_MAX
               for row in rows)
    assert all(row["names_hidden"] >= 10 for row in rows)


def test_rows_a_caller_without_a_token_causes_collapse_through_the_core(logdir):
    clock = Clock()
    log = CallLog(logdir, clock=clock)
    for _ in range(15):
        log.write({"at": calllog.now(), "kind": "request", "status": 401}, durable=False,
                  collapse="401")
    for _ in range(3):
        log.write({"at": calllog.now(), "kind": "request", "status": 404}, durable=False,
                  collapse="404")
    calllog.event(log, "token", grant="0a1b2c3d")
    clock.t += 60
    log.flush()
    rows = rows_of(logdir / "2026-11-04.jsonl")
    assert [r["status"] for r in rows if r["kind"] == "request"] == [401] * 10 + [404] * 3
    [summary] = [r for r in rows if r["kind"] == "summary"]
    assert (summary["class"], summary["count"], summary["per"]) == ("401", 5, "minute")
    assert summary["since"] == "2026-11-04T10:44:00.000Z"
    # An event is never collapsed, whatever else is busy.
    assert [r for r in rows if r["kind"] == "token"]


def test_close_writes_the_pending_summary(logdir):
    log = CallLog(logdir, clock=Clock())
    for _ in range(12):
        log.write({"at": "x", "kind": "request"}, durable=False, collapse="421")
    log.close()
    [summary] = [r for r in rows_of(logdir / "2026-11-04.jsonl") if r["kind"] == "summary"]
    assert summary["count"] == 2


def test_no_file_rolls_past_a_megabyte(logdir):
    log = CallLog(logdir, clock=Clock())
    pad = "x" * 1000
    for n in range(1200):
        log.write({"at": "x", "kind": "request", "n": n, "pad": pad}, durable=False,
                  collapse=None)
    assert sorted(p.name for p in logdir.iterdir()) == ["2026-11-04.jsonl"]
    path = logdir / "2026-11-04.jsonl"
    assert path.stat().st_size > 1_100_000
    assert [r["n"] for r in rows_of(path)] == list(range(1200))


def _days(log_dir, first: int, last: int) -> list[str]:
    names = []
    for back in range(first, last + 1):
        name = (dt.date(2026, 11, 4) - dt.timedelta(days=back)).isoformat() + ".jsonl"
        (log_dir / name).write_text("{}\n")
        names.append(name)
    return names


def test_files_older_than_thirty_days_are_deleted_and_nothing_else(logdir):
    names = _days(logdir, 0, 40)
    (logdir / "notes.txt").write_text("kept")
    (logdir / "2026-13-99.jsonl").write_text("kept")
    gone = CallLog(logdir, clock=Clock()).prune()
    assert sorted(gone) == sorted(names[30:])
    left = sorted(p.name for p in logdir.iterdir())
    assert left == sorted([*names[:30], "notes.txt", "2026-13-99.jsonl"])


def test_the_deletion_runs_again_at_utc_midnight(logdir):
    clock = Clock(dt.datetime(2026, 11, 4, 23, 59, 50, tzinfo=dt.UTC).timestamp())
    names = _days(logdir, 0, 29)
    log = CallLog(logdir, clock=clock)
    log.prune()
    log.flush()
    assert len(list(logdir.iterdir())) == 30
    clock.t += 20                       # 2026-11-05T00:00:10Z
    log.flush()
    assert not (logdir / names[-1]).exists()
    assert (logdir / names[-2]).exists()


def test_a_minute_open_at_midnight_is_summed_in_its_own_days_file(logdir):
    clock = Clock(dt.datetime(2026, 11, 4, 23, 59, 30, tzinfo=dt.UTC).timestamp())
    log = CallLog(logdir, clock=clock)
    for _ in range(11):
        log.write({"at": "x", "kind": "request"}, durable=False, collapse="404")
    clock.t += 40
    log.flush()
    assert [r["kind"] for r in rows_of(logdir / "2026-11-04.jsonl")][-1] == "summary"
    assert not (logdir / "2026-11-05.jsonl").exists()


def test_read_rows_reads_days_oldest_first_and_skips_bad_lines(logdir):
    (logdir / "2026-11-03.jsonl").write_text('{"kind": "a"}\nnot json\n[1]\n')
    (logdir / "2026-11-04.jsonl").write_text('{"kind": "b"}\n{"kind": "check"}\n')
    rows = list(calllog.read_rows(days=2, now=T0, log_dir=logdir))
    assert [r["kind"] for r in rows] == ["a", "b", "check"]
    assert [r["kind"] for r in calllog.read_rows(now=T0, log_dir=logdir)] == ["b", "check"]
    assert calllog.last({"a"}, now=T0, log_dir=logdir) == {"kind": "a"}
    assert calllog.last({"zzz"}, now=T0, log_dir=logdir) is None


def test_a_flood_of_metadata_fetches_without_a_token_stays_bounded(logdir):
    """Hundreds of tokenless `GET`s on both metadata documents, and junk `/revoke` posts,
    in one minute, through the real sign-in and the real writer: each route and status
    writes its first 10 rows, and the rest of the minute is one summary each."""
    from kit import Fake, echo_tool, provider
    from signin_kit import CALLBACKS

    from moxi_connector import grants
    from moxi_connector.app import Front, Host, build_app
    from moxi_connector.oauth import OAuth
    from moxi_connector.origin import ASM_PATH, PRM_PATH, Origin
    from moxi_connector.providers import Registry

    clock = Clock()

    async def main():
        fake = Fake()
        registry = Registry.of({"demo": provider(fake, echo_tool(fake))})
        await registry.start({})
        log = CallLog(logdir, clock=clock)
        host = Host(registry, calllog=log, redirect_uris=CALLBACKS)
        host.signin = OAuth(grants.Store(), log, callbacks={"claude": CALLBACKS}, clock=clock)
        app = build_app(Origin("door.example.net"), host)
        await app.start()
        f = Front(app, host)
        for _ in range(300):
            for path in (PRM_PATH, ASM_PATH):
                assert (await request(f, "GET", path, user_agent="python-httpx/0.28.1")
                        ).status == 200
            await request(f, "POST", "/revoke", form={"token": "x", "client_id": "nobody"})
        await f.close()
        clock.t += 60
        log.flush()
    asyncio.run(main())
    rows = rows_of(logdir / "2026-11-04.jsonl")
    requests = [r for r in rows if r["kind"] == "request"]
    assert [r["route"] for r in requests].count("prm") == 10
    assert [r["route"] for r in requests].count("asm") == 10
    assert len(requests) <= 30
    summaries = {r["class"]: r["count"] for r in rows if r["kind"] == "summary"}
    assert summaries["prm-200"] == 290 and summaries["asm-200"] == 290
    assert sum(summaries.values()) + len(requests) == 900


# -- the fields a read tool adds -------------------------------------------------------------

#: The fields each read tool adds to its call's row: counts, switches and, for read_note, the
#: note's path, never words searched for, text read or a session id. The host's own
#: `dropped` marks a caller that hung up, so no tool may log a field of that name. A tool
#: may log `refusal`; the row keeps the name only for an answer that is a refusal, with
#: the answer's code.
READ_TOOL_FIELDS = {
    "search_memory": {"words": 2, "hits": 5, "hits_dropped": 1, "unscanned": 0,
                      "redactions": 3, "cut": False, "refusal": None},
    "list_sessions": {"rows": 12, "refusal": None},
    "read_session": {"harness": "claude", "turns": 4, "rows": 40, "cut": True,
                     "redactions": 1, "refusal": None},
    "list_notes": {"entries": 30, "hidden": 2, "refusal": None},
    "read_note": {"note": "designs/a.md", "from_line": 1, "lines": 400, "redactions": 0,
                  "refusal": None},
    "search_notes": {"words": 3, "hits": 4, "files_read": 90, "confirmed": 4,
                     "unscanned": 0, "cut": False, "refusal": None},
}


@pytest.mark.parametrize("tool", sorted(READ_TOOL_FIELDS))
def test_a_read_tools_fields_pass_the_log_and_land_on_its_row(front, tool):
    fields = READ_TOOL_FIELDS[tool]

    async def logs(args, ctx):
        ctx.log(**fields)
        return Result("fine")

    async def main():
        f = await front(providers={"demo": Provider(tools=[Tool(tool, "x", {}, logs)])})
        got = await request(f, "POST", "/mcp", call(tool), headers=bearer())
        assert got.json()["result"]["isError"] is False
        row = f.host.calllog.rows[-1]
        kept = {key: value for key, value in fields.items() if key != "refusal"}
        assert {key: row[key] for key in kept} == kept
        assert "refusal" not in row
        assert row["tool"] == tool and row["provider"] == "demo"
        await f.close()

    asyncio.run(main())
