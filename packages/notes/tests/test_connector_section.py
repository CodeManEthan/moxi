"""notes' section of `startup`, `last-wrap-up`, and the provider over interface 2 with its
fallback to 1: the newest wrap-up of the last 7 days that checks out, shown as when it was
filed, its counts and its path, with no title and no item; anything else in the chats
folder shown as nothing."""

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
from moxi_notes.connector import build, chats, lastwrapup  # noqa: E402

BODY = ("\n# Secret plans\n\nFiled from a Claude app chat. Asked for with: \"go\"\n\n"
        "## Open\n- the first open item\n- the second\n- a third\n\n"
        "## Follow-ups\n- ring the lead (user)\n\n"
        "## Notes\n## Open\n- not an item\n")


@pytest.fixture
def root(tmp_path):
    return make_root(tmp_path)


def _write(root: Path, filed: datetime, *, slug: str = "plans", body: str = BODY,
           stated: str | None = None, name: str | None = None) -> str:
    name = name or f"{filed:%Y-%m-%d-%H%M}Z-{slug}.md"
    head = (f"---\ndescription: Secret plans\nfiled_at: "
            f"{filed.strftime(chats.FILED_AT_FORMAT)}\ndigest: "
            f"{stated or chats.digest(body)}\n---\n")
    path = root / "chats" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(head + body, encoding="utf-8", newline="")
    return f"chats/{name}"


def _read(now: datetime | None = None):
    notes, _ = build(API)
    return lastwrapup.read(API.Reading, notes.check_redaction, now=now)


def _ago(**kw) -> datetime:
    return (datetime.now(UTC) - timedelta(**kw)).replace(microsecond=0)


# -- the provider and its interfaces -------------------------------------------------------

def test_over_interface_2_the_provider_declares_its_section():
    _, provider = build(API)
    assert provider.section.kind == "last-wrap-up"
    assert provider.section.title == "Last wrap-up"
    assert API.section_problem(provider.section) is None


def test_over_interface_1_it_gives_its_tools_and_no_section():
    older = SimpleNamespace(**{name: getattr(API, name) for name in
                               ("Result", "Tool", "StatusRow", "Limit", "Provider")})
    _, provider = build(older)
    assert provider.section is None
    assert [t.name for t in provider.tools] == ["list_notes", "read_note", "search_notes",
                                                "wrap_up"]


def test_a_host_offering_only_interface_1_is_loaded_at_1(monkeypatch):
    offered = SimpleNamespace(ok=True, api=API, state="present", reason="")
    refused = SimpleNamespace(ok=False, api=None, state="broken",
                              reason="offers interfaces {1}; the caller speaks 2")
    asked = []

    def load(name, interface=None):
        asked.append(interface)
        return offered if interface == 1 else refused

    monkeypatch.setattr(connector.modules, "load", load)
    assert connector._interface() is API
    assert asked == [2, 1]


def test_a_host_offering_neither_is_an_import_error(monkeypatch):
    refused = SimpleNamespace(ok=False, api=None, state="broken", reason="too old")
    monkeypatch.setattr(connector.modules, "load", lambda name, interface=None: refused)
    with pytest.raises(ImportError, match="too old"):
        connector._interface()


# -- the reading ---------------------------------------------------------------------------

def test_the_newest_wrap_up_shows_as_counts_and_its_path_only(root):
    _write(root, _ago(days=2), slug="older")
    filed = _ago(hours=3)
    rel = _write(root, filed)
    reading = _read()
    assert reading.state == "ok"
    assert reading.counts == {"open": 3, "follow_ups": 1}
    [line] = reading.lines
    assert line == (f"Filed {lastwrapup.when(filed)}, with 3 open items and 1 follow-up. "
                    f"read_note path: {rel}.")
    assert "Secret plans" not in line and "first open item" not in line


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
    assert _read().lines[0].endswith(f"read_note path: {newer}.")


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
        path = root / "chats" / f"{filed:%Y-%m-%d-%H%M}Z-fake.md"
        path.write_text(f"---\nfiled_at: {filed.strftime(chats.FILED_AT_FORMAT)}\n---\n"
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
    assert _read().lines[0].endswith(f"read_note path: {older}.")


def test_at_most_twenty_files_are_opened(root, monkeypatch):
    for n in range(25):
        _write(root, _ago(minutes=n + 1), slug=f"w{n}")
    opened = []
    real = chats.open_checked
    monkeypatch.setattr(chats, "open_checked",
                        lambda where, name: (opened.append(name), real(where, name))[1])
    assert _read() is not None
    assert len(opened) == lastwrapup.OPENED_MAX


def test_crlf_line_endings_still_check_out(root):
    filed = _ago(minutes=2)
    name = f"{filed:%Y-%m-%d-%H%M}Z-crlf.md"
    _write(root, filed, name=name)
    path = root / "chats" / name
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert _read().lines[0].endswith(f"read_note path: chats/{name}.")


def test_the_chats_dir_follows_the_prefix(root):
    from notes_kit import configure

    configure(prefix="home")
    filed = _ago(minutes=2)
    name = f"{filed:%Y-%m-%d-%H%M}Z-x.md"
    (root / "home" / "chats").mkdir(parents=True)
    path = root / "home" / "chats" / name
    path.write_text(f"---\nfiled_at: {filed.strftime(chats.FILED_AT_FORMAT)}\ndigest: "
                    f"{chats.digest(BODY)}\n---\n{BODY}", encoding="utf-8")
    assert _read().lines[0].endswith(f"read_note path: home/chats/{name}.")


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
    assert reading.state == "off" and reading.why == lastwrapup.WHY_ROOT


def test_a_wrap_up_filed_by_the_tool_is_the_one_shown(root):
    _, provider = build(API)
    tools = {t.name: t for t in provider.tools}
    result, _ = call(tools["wrap_up"], {"trigger": "asked", "request": "wrap up",
                                        "title": "Plans", "open": ["a", "b"],
                                        "done": ["c"]})
    assert not result.is_error, result
    reading = asyncio.run(asyncio.to_thread(provider.section.read))
    assert reading.counts == {"open": 2, "follow_ups": 0}
    assert reading.lines[0].endswith(f"read_note path: {result.structured['path']}.")
