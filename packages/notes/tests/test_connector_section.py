"""notes' keyed `last-handoff` section over connector interface 4: the newest handoff
of the last 7 days for one exact identifier that checks out and whose path
line shows whole and as it is, shown as its time and title, its path alone, and up to four
items; anything else in the chat-handoffs folder shown as nothing, and the next older one shown
instead."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from connector_kit import API, HOST, call, make_root

if not HOST.ok:
    pytest.skip(f"the connector module is not installed: {HOST.reason}",
                allow_module_level=True)

from moxi_notes import connector  # noqa: E402 - after the skip above
from moxi_notes.connector import build, chathandoffs, lasthandoff  # noqa: E402

BODY = ("\n# Secret plans\n\nFiled from a Claude app chat. Asked for with: \"go\"\n\n"
        "## Open\n- the first open item\n- the second\n- a third\n\n"
        "## Follow-ups\n- ring the lead (user)\n\n"
        "## Notes\n## Open\n- not an item\n")


@pytest.fixture
def root(tmp_path):
    return make_root(tmp_path)


def _write(root: Path, filed: datetime, *, slug: str = "plans", body: str = BODY,
           stated: str | None = None, name: str | None = None, base: str = "") -> str:
    name = name or f"{filed:%Y-%m-%d-%H%M}Z-{slug}.md"
    head = (f"---\nidentifier: alpha\ndescription: Secret plans\nfiled_at: "
            f"{filed.strftime(chathandoffs.FILED_AT_FORMAT)}\ndigest: "
            f"{stated or chathandoffs.digest(body)}\n---\n")
    chat_handoffs_rel = (f"{base}/chat-handoffs/by-identifier/id-alpha" if base else
                         "chat-handoffs/by-identifier/id-alpha")
    path = root / chat_handoffs_rel / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(head + body, encoding="utf-8", newline="")
    return f"{chat_handoffs_rel}/{name}"


def _read(now: datetime | None = None):
    notes, _ = build(API)
    return lasthandoff.read(API.Reading, notes.check_redaction, "alpha", api=API, now=now)


def _ago(**kw) -> datetime:
    return (datetime.now(UTC) - timedelta(**kw)).replace(microsecond=0)


# -- the provider and its interfaces -------------------------------------------------------

def test_over_interface_4_the_provider_declares_its_section():
    _, provider = build(API)
    assert provider.section.kind == "last-handoff"
    assert provider.section.title == "Last handoff"
    assert API.section_problem(provider.section) is None


def test_a_host_offering_interface_5_is_loaded_at_5(monkeypatch):
    offered = SimpleNamespace(ok=True, api=API, state="present", reason="")
    refused = SimpleNamespace(ok=False, api=None, state="broken",
                              reason="offers interfaces {1}; the caller speaks 5")
    asked = []

    def load(name, interface=None):
        asked.append(interface)
        return offered if interface == 5 else refused

    monkeypatch.setattr(connector.modules, "load", load)
    assert connector._interface() is API
    assert asked == [5]


def test_a_host_offering_neither_is_an_import_error(monkeypatch):
    refused = SimpleNamespace(ok=False, api=None, state="broken", reason="too old")
    monkeypatch.setattr(connector.modules, "load", lambda name, interface=None: refused)
    with pytest.raises(ImportError, match="too old"):
        connector._interface()


# -- the reading ---------------------------------------------------------------------------

def test_the_newest_handoff_shows_its_time_title_path_and_items(root):
    _write(root, _ago(days=2), slug="older")
    filed = _ago(hours=3)
    rel = _write(root, filed)
    reading = _read()
    assert reading.state == "ok"
    assert reading.counts == {"open": 3, "follow_ups": 1}
    assert reading.lines == (
        f"Filed {lasthandoff.when(filed)}: Secret plans.",
        f"read_note path: {rel}.",
        "Open: the first open item",
        "Open: the second",
        "Open: a third",
        "Follow-up: ring the lead (user)",
    )
    assert reading.unscanned == 0


@pytest.mark.parametrize("arrangement, expected", [
    ("set", "2026-11-09 12:42 AM"), ("default", None)])
def test_when_shows_the_filed_moment_in_the_time_settings(arrangement, expected):
    from zoneinfo import ZoneInfo

    from moxi import times
    from moxi_dev.testing import time_settings

    if arrangement == "set":
        time_settings("Asia/Kolkata", "12-hour")
    filed = datetime(2026, 11, 8, 19, 12, 30, tzinfo=UTC)
    if expected is None:
        shown = filed.astimezone(ZoneInfo(times.read().zone_name))
        expected = (f"{shown:%Y-%m-%d %H:%M}" if times.read().clock == "24-hour" else
                    f"{shown:%Y-%m-%d} {shown.hour % 12 or 12}:{shown.minute:02d} "
                    f"{'AM' if shown.hour < 12 else 'PM'}")
    assert lasthandoff.when(filed) == expected
    assert "UTC" not in lasthandoff.when(filed)


def test_items_past_four_are_counted_on_the_first_line(root):
    body = ("\n# Plans\n\n## Open\n" + "".join(f"- open {n}\n" for n in range(7))
            + "\n## Follow-ups\n" + "".join(f"- do {n} (user)\n" for n in range(2)))
    filed = _ago(minutes=5)
    _write(root, filed, body=body)
    reading = _read()
    assert reading.lines[0] == (f"Filed {lasthandoff.when(filed)}: Plans. Also 3 more open "
                                f"and 2 more follow-ups.")
    assert reading.lines[2:] == ("Open: open 0", "Open: open 1", "Open: open 2",
                                 "Open: open 3")
    assert reading.counts == {"open": 7, "follow_ups": 2}


def test_follow_ups_fill_what_open_items_leave(root):
    body = ("\n# Plans\n\n## Open\n- one\n\n## Follow-ups\n"
            + "".join(f"- do {n}\n" for n in range(4)))
    _write(root, _ago(minutes=5), body=body)
    reading = _read()
    assert reading.lines[0].endswith(": Plans. Also 1 more follow-up.")
    assert reading.lines[2:] == ("Open: one", "Follow-up: do 0", "Follow-up: do 1",
                                 "Follow-up: do 2")


def test_a_long_item_is_cut_to_200_and_still_shown(root):
    item = "w" * 300
    _write(root, _ago(minutes=5), body=f"\n# Plans\n\n## Open\n- {item}\n")
    [_, _, shown] = _read().lines
    assert len(shown) == 200 and shown.startswith("Open: www") and shown.endswith("…")


def test_lines_one_and_two_are_never_cut_at_the_longest_title_counts_and_prefix(root):
    from notes_kit import configure

    prefix = "p" * 40 + "/" + "p" * 39 + "/" + "p" * 29
    configure(prefix=prefix)
    _, provider = build(API)
    tools = {t.name: t for t in provider.tools}
    items = [f"item {n}" for n in range(30)]
    result, _ = call(tools["handoff"], {
        "identifier": "alpha", "title": "T" * 120, "open": items,
        "follow_ups": [{"what": i} for i in items]})
    assert not result.is_error, result
    lines = _read().lines
    assert lines[0].endswith(f": {'T' * 120}. Also 26 more open and 30 more follow-ups.")
    assert lines[1] == f"read_note path: {result.structured['path']}."
    assert max(len(lines[0]), len(lines[1])) <= 200
    assert len(result.structured["path"]) <= chathandoffs.HANDOFF_PATH_CHARS


def test_a_title_past_120_characters_is_cut_by_the_section(root):
    title = "x" * 150
    _write(root, _ago(minutes=5), body=f"\n# {title}\n\n## Open\n- a\n")
    first = _read().lines[0]
    assert f": {'x' * 119}…." in first and "x" * 120 not in first


def test_the_path_it_shows_is_one_read_note_takes(root):
    rel = _write(root, _ago(minutes=5))
    _, provider = build(API)
    tools = {t.name: t for t in provider.tools}
    result, _ = call(tools["read_note"], {"path": rel})
    assert not result.is_error, result


def test_the_newest_is_found_by_filed_at_within_one_minute(root):
    base = _ago(minutes=30).replace(second=0)
    _write(root, base + timedelta(seconds=10), slug="zzz")
    newer = _write(root, base + timedelta(seconds=50), slug="aaa")
    assert _read().lines[1].endswith(f"read_note path: {newer}.")


def test_nothing_in_seven_days_gives_no_section(root):
    _write(root, _ago(days=8))
    assert _read() is None


def test_no_chats_dir_gives_no_section(root):
    assert _read() is None


@pytest.mark.parametrize("kind", ["no digest", "bad digest", "edited body", "bad name",
                                  "in a subfolder"])
def test_a_file_that_doesnt_check_out_shows_nothing_and_the_older_one_shows(root, kind):
    older = _write(root, _ago(days=1), slug="real")
    filed = _ago(minutes=10)
    if kind == "no digest":
        path = (root / "chat-handoffs" / "by-identifier" / "id-alpha"
                / f"{filed:%Y-%m-%d-%H%M}Z-fake.md")
        path.write_text(f"---\nfiled_at: {filed.strftime(chathandoffs.FILED_AT_FORMAT)}\n---\n"
                        + BODY, encoding="utf-8")
    elif kind == "bad digest":
        _write(root, filed, slug="fake", stated="0" * 16)
    elif kind == "edited body":
        rel = _write(root, filed, slug="fake")
        path = root / rel
        path.write_text(path.read_text(encoding="utf-8").replace("a third", "a 3rd"),
                        encoding="utf-8")
    elif kind == "bad name":
        _write(root, filed, name="notes-on-plans.md")
    else:
        _write(root, filed, name=f"sub/{filed:%Y-%m-%d-%H%M}Z-fake.md")
    assert _read().lines[1].endswith(f"read_note path: {older}.")


def test_at_most_twenty_files_are_opened(root, monkeypatch):
    for n in range(25):
        _write(root, _ago(minutes=n + 1), slug=f"w{n}")
    opened = []
    real = chathandoffs.open_checked
    monkeypatch.setattr(chathandoffs, "open_checked",
                        lambda where, name: (opened.append(name), real(where, name))[1])
    assert _read() is not None
    assert len(opened) == lasthandoff.OPENED_MAX


@pytest.mark.parametrize("kind", ["too long", "redaction changes it"])
def test_a_hand_written_handoff_whose_path_line_fails_is_skipped(root, kind,
                                                                   monkeypatch):
    from notes_kit import configure

    older = _write(root, _ago(days=1), slug="real")
    filed = _ago(minutes=10)
    if kind == "too long":
        slug = "s" * 60                                       # past 180 with the prefix
        configure(prefix="q" * 100)
        older = _write(root, _ago(days=1), slug="real", base="q" * 100)
        rel = _write(root, filed, slug=slug, base="q" * 100)
        assert len(rel) > 180
    else:
        import moxi_secrets

        rel = _write(root, filed, slug="hidden")
        real = moxi_secrets.chat_redact
        monkeypatch.setattr(moxi_secrets, "chat_redact",
                            lambda text: text.replace("hidden", "[REDACTED:x]")
                            if text.startswith("read_note path: ") else real(text))
    assert chathandoffs.check(rel, (root / rel).read_text(encoding="utf-8")) is not None
    assert _read().lines[1] == f"read_note path: {older}."


def test_a_line_that_comes_back_unscanned_is_dropped_and_counted(root, monkeypatch):
    import moxi_secrets

    _write(root, _ago(minutes=5))
    real = moxi_secrets.chat_redact
    monkeypatch.setattr(moxi_secrets, "chat_redact",
                        lambda text: "[REDACTED:unscanned]"
                        if text.startswith("Open: the second") else real(text))
    reading = _read()
    assert "Open: the second" not in reading.lines and len(reading.lines) == 5
    assert reading.unscanned == 1


def test_crlf_line_endings_still_check_out(root):
    filed = _ago(minutes=2)
    name = f"{filed:%Y-%m-%d-%H%M}Z-crlf.md"
    _write(root, filed, name=name)
    path = root / "chat-handoffs" / "by-identifier" / "id-alpha" / name
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert _read().lines[1].endswith(
        f"read_note path: chat-handoffs/by-identifier/id-alpha/{name}.")


def test_the_chats_dir_follows_the_prefix(root):
    from notes_kit import configure

    configure(prefix="home")
    filed = _ago(minutes=2)
    name = f"{filed:%Y-%m-%d-%H%M}Z-x.md"
    handoffs_dir = root / "home" / "chat-handoffs" / "by-identifier" / "id-alpha"
    handoffs_dir.mkdir(parents=True)
    path = handoffs_dir / name
    path.write_text(f"---\nidentifier: alpha\nfiled_at: "
                    f"{filed.strftime(chathandoffs.FILED_AT_FORMAT)}\ndigest: "
                    f"{chathandoffs.digest(BODY)}\n---\n{BODY}", encoding="utf-8")
    assert _read().lines[1].endswith(
        f"read_note path: home/chat-handoffs/by-identifier/id-alpha/{name}.")


def test_redaction_off_gives_an_off_section(root, monkeypatch):
    import moxi_secrets

    _write(root, _ago(minutes=2))

    def broken(text):
        raise moxi_secrets.SetUnavailable("personal-data needs python-stdnum")

    monkeypatch.setattr(moxi_secrets, "chat_redact", broken)
    reading = _read()
    assert (reading.state, reading.why, reading.lines) == ("off",
                                                           "secrets can't be checked", ())


def test_a_missing_root_gives_an_off_section(root):
    root.rmdir()
    reading = _read()
    assert reading.state == "off" and reading.why == lasthandoff.WHY_ROOT


def test_a_handoff_filed_by_the_tool_is_the_one_shown(root):
    _, provider = build(API)
    tools = {t.name: t for t in provider.tools}
    result, _ = call(tools["handoff"], {"identifier": "alpha", "request": "hand off",
                                        "title": "Plans", "open": ["a", "b"],
                                        "done": ["c"]})
    assert not result.is_error, result
    reading = asyncio.run(asyncio.to_thread(provider.section.read, "alpha"))
    assert reading.counts == {"open": 2, "follow_ups": 0}
    assert reading.lines[0].endswith(": Plans.")
    assert reading.lines[1:] == (f"read_note path: {result.structured['path']}.",
                                 "Open: a", "Open: b")
