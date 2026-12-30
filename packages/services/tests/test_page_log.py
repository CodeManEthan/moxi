"""The desk log route reads the selected unit and redacts before cutting the tail."""

from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

from moxi import modules, units
from moxi_services import page, pagehandlers, pagelog, rows, store

from page_kit import send, served


def read(ident="services/web", count="5"):
    query = urlencode({"id": ident, "lines": count})
    return asyncio.run(send(served(), "GET", "/api/log", query=query))


@pytest.fixture
def log_route(monkeypatch, site):
    seen = []
    result = units.LogLines("services/web", "systemd", tuple(
        units.LogLine(f"line {n}", 1767225600 + n) for n in range(410)))

    def tail(module, name, *, count, kind):
        seen.append((module, name, count, kind))
        return units.LogLines(result.ref, result.backend, result.lines[-count:])

    monkeypatch.setattr(pagehandlers.units, "log_lines", tail)
    store.write(lambda conn: store.insert(conn, name="web", form="written", kind="daemon",
                                          by="test", argv=[sys.executable], platform=sys.platform))
    return seen


@pytest.mark.parametrize(("count", "newest"), [("5", 5), ("200", 200)])
def test_desk_reads_200_extra_and_with_secrets_absent_shows_the_tail(log_route, count, newest):
    status, value = read(count=count)
    assert status == 200
    assert value["problem"] is None
    assert [line["text"] for line in value["lines"]] == [f"line {n}" for n in range(410 - newest, 410)]
    assert value["lines"][-1]["at"] == "2026-01-01T00:06:49Z"
    assert log_route == [("services", "web", newest + 200, "daemon")]


def test_log_checks_the_query_and_row_before_reading(log_route):
    assert read(count="6")[0] == 400
    assert read(ident="services/gone")[0] == 422
    assert log_route == []
    route = next(route for route in page.PAGE.routes if route.path == "/api/log")
    assert route.gateway is False
    assert route.returns["lines"].items.items["text"].mark == "redact"
    assert route.returns["problem"].mark == "redact"


def test_log_uses_the_adopted_ref_and_the_core_kind_for_triggered_rows(log_route):
    ref = {"win32": r"\Jobs\Night Mail", "darwin": "com.example.mail"}.get(
        sys.platform, r"jobs\x2dmail@night.service")
    store.write(lambda conn: store.insert(conn, name="mail", form="adopted", kind="triggered",
                                          enabled=True, by="test", unit=ref, platform=sys.platform))
    assert read("services/mail")[0] == 200
    assert log_route == [(None, ref, 205, "daemon")]


def test_an_adopted_row_from_another_system_never_reads_a_local_unit(log_route):
    platform = "darwin" if sys.platform == "win32" else "win32"
    ref = "com.example.mail" if platform == "darwin" else r"\Jobs\Night Mail"
    store.write(lambda conn: store.insert(conn, name="mail", form="adopted", kind="daemon",
                                          by="test", unit=ref, platform=platform))
    assert read("services/mail") == (200, {"lines": [], "problem": "This unit is for another system."})
    assert log_route == []


def test_a_core_without_the_log_reader_leaves_the_log_empty(log_route, monkeypatch):
    monkeypatch.delattr(pagehandlers.units, "log_lines")
    assert read() == (200, {"lines": [], "problem": None})


def test_a_module_timers_log_uses_its_own_id_and_kind(log_route, monkeypatch):
    row = rows.ModuleRow(module="demo", name="pulse", kind="timer", switch=None, doc="", platforms=None)
    monkeypatch.setattr(rows, "module_rows", lambda *_: ([row], []))
    assert read("demo/pulse")[0] == 200
    assert log_route == [("demo", "pulse", 205, "timer")]


def test_a_slow_read_is_bounded_by_the_status_limit(log_route, monkeypatch):
    budgets = []

    def timed_out(_work, seconds):
        budgets.append(seconds)
        return False, None

    monkeypatch.setattr(pagehandlers.verdict, "within", timed_out)
    assert read() == (200, {"lines": [], "problem": None})
    assert budgets == [pagehandlers.STATUS_SECONDS]


def log_value(*texts, count=5, problem=None):
    found = units.LogLines("services/web", "systemd", tuple(
        units.LogLine(text, n, too_long=text is None) for n, text in enumerate(texts)), problem=problem)
    return pagelog.log_value(found, count, lambda at: None if at is None else str(at))


def test_empty_and_overlong_records_and_the_cores_problem(site):
    assert log_value(problem="a file is missing\nfrom disk") == {
        "lines": [], "problem": "a file is missing from disk"}
    assert log_value("", None, "w" * 520)["lines"] == [
        {"text": "", "at": "0"},
        {"text": "(a line too long to show)", "at": "1"},
        {"text": "w" * 500, "at": "2"},
    ]


@pytest.mark.parametrize("failure", ["import", "missing-redact", "sets", "text"])
def test_a_broken_secrets_leaves_only_the_command(monkeypatch, failure):
    def redact(text, sets):
        if failure == "sets" or "made-up sensitive value" in text:
            raise ValueError(text)
        return text

    api = SimpleNamespace(redact=redact) if failure != "missing-redact" else SimpleNamespace()
    found = SimpleNamespace(ok=failure != "import", state="broken", api=api)
    monkeypatch.setattr(modules, "load", lambda *_args, **_kwargs: found)
    assert log_value("made-up sensitive value", problem="a read was incomplete") == {
        "lines": [], "problem": None}


def test_redaction_sees_every_line_before_any_limit_and_drops_misaligned_times(monkeypatch):
    secret = "fake opening\n" + "secret-" + "x" * 510 + "\nfake closing"
    seen = []

    def redact(text, sets):
        seen.append(text)
        assert sets == ("credentials", "broad")
        return text.replace(secret, "[redacted]")

    found = SimpleNamespace(ok=True, api=SimpleNamespace(redact=redact))
    monkeypatch.setattr(modules, "load", lambda *_args, **_kwargs: found)
    ends = ("first", "second", "third", "w" * 510)
    value = log_value("old line", *secret.split("\n"), *ends)
    assert seen == ["\n".join(("old line", secret, *ends))]
    assert value["lines"] == [{"text": text[:500], "at": None} for text in ("[redacted]", *ends)]


def test_real_secrets_redacts_a_multiline_key_starting_above_the_preview_and_a_token_at_the_cut():
    found = modules.load("secrets", interface=1)
    if found.state == modules.ABSENT:
        pytest.skip("secrets is not installed")
    assert found.ok, found.reason
    begin = "-----BEGIN " + "PRIVATE KEY-----"
    end = "-----END " + "PRIVATE KEY-----"
    token = "ghp" + "_" + "Ab1Cd2Ef3Gh4Ij5Kl6Mn7Op8Qr9St0Uv1Wx2"
    secret = "x" * 560
    wide = "w" * 489 + " " + token
    value = log_value("first", begin, secret, end, "serving", wide, "ready")
    texts = [line["text"] for line in value["lines"]]
    assert len(texts) == 5
    assert texts[1] == "[REDACTED:private-key]"
    assert secret[:500] not in texts
    assert texts[3] == wide[:490] + "[REDACTED:"
    assert texts[4] == "ready"
    assert all(line["at"] is None for line in value["lines"])
