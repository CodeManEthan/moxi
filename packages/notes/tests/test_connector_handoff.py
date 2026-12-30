"""notes' `handoff` tool through the provider: its schema and hints, its bounds and every
refusal, the optional `request` and no field saying why, where the handoff lands and its name, the path the
start can show, the put in place that never overwrites, the digest and the same-as-newest
rule, the one hourly cap, the redaction of every field, the header's one-line values,
`handoff.type`, and the unknown-project line."""

from __future__ import annotations

import asyncio
import os
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from connector_kit import API, HOST, call, call_async, make_root, token
from moxi_dev.testing import assert_no_raw_times, time_settings
from notes_kit import add_project, configure, no_projects, repo

if not HOST.ok:
    pytest.skip(f"the connector module is not installed: {HOST.reason}",
                allow_module_level=True)

from moxi_notes import frontmatter  # noqa: E402 - after the skip above
from moxi_notes.connector import build, chathandoffs, handoff  # noqa: E402

BASIC = {"identifier": "alpha", "request": "hand this off please", "title": "Startup design",
         "decided": ["ship it", "keep it small"], "done": ["wrote the plan"],
         "open": ["who checks it"], "follow_ups": [{"what": "check it", "who": "user"},
                                                   {"what": "tell the lead"}]}


@pytest.fixture
def root(tmp_path):
    return make_root(tmp_path)


@pytest.fixture
def tool():
    _, provider = build(API)
    return {t.name: t for t in provider.tools}["handoff"]


def _file(tool, args=None):
    return call(tool, dict(BASIC if args is None else args))


def _chat_handoffs(root: Path) -> Path:
    return root / "chat-handoffs" / "by-identifier" / "id-alpha"


def _notes(root: Path) -> list[str]:
    chat_handoffs_dir = _chat_handoffs(root)
    return sorted(p.name for p in chat_handoffs_dir.iterdir() if not p.name.startswith(".")) \
        if chat_handoffs_dir.exists() else []


def _write_handoff(root: Path, name: str, *, filed: datetime, body: str = "\n# x\n",
                   stated: str | None = None) -> Path:
    """A file in the chat-handoffs folder in handoff's form, its digest right unless `stated`."""
    head = (f"---\nidentifier: alpha\n"
            f"filed_at: {filed.strftime(chathandoffs.FILED_AT_FORMAT)}\n"
            f"digest: {stated or chathandoffs.digest(body)}\n---\n")
    path = _chat_handoffs(root) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(head + body, encoding="utf-8", newline="")
    return path


def _stamp(at: datetime) -> str:
    return f"{at:%Y-%m-%d-%H%M}Z"


def _fill_hour(root: Path, count: int, *, title: str | None = None,
               oldest_s: int = 50 * 60) -> list[datetime]:
    """`count` handoffs that check out, filed in the last hour from `oldest_s` seconds
    ago, each its own state; one title for all when `title` is given, else one each."""
    now = datetime.now(UTC).replace(microsecond=0)
    filed = []
    for n in range(count):
        at = now - timedelta(seconds=oldest_s - n * (oldest_s // max(count, 1)))
        heading = title if title is not None else f"title {n}"
        _write_handoff(root, f"{_stamp(at)}-n{n}.md", filed=at,
                       body=f"\n# {heading}\n\n## Done\n- step {n}\n")
        filed.append(at)
    return filed


# -- the tool ------------------------------------------------------------------------------

def test_the_tool_its_hints_schema_and_description(tool):
    assert tool.annotations == {"readOnlyHint": False, "destructiveHint": False,
                                "idempotentHint": False, "openWorldHint": False}
    assert tool.input_schema["required"] == ["identifier", "title"]
    assert set(tool.input_schema["properties"]) == {
        "identifier", "request", "title", "decided", "done", "open", "follow_ups",
        "projects", "notes"}
    assert tool.input_schema["properties"]["request"]["minLength"] == 0
    assert tool.input_schema["additionalProperties"] is False
    assert tool.description == handoff.DESCRIPTION == (
        "File a handoff of this conversation into the user's notes, for a later session to "
        "pick up from. Call it only when the user asks for one, in this conversation or in "
        "their own instructions to you; never on your own. Each call restates everything "
        "so far, not only what changed: all that was decided and done, what is still "
        "open, and the follow-ups, so the newest handoff alone is complete. If this "
        "session continues a conversation an earlier session began, start from its last "
        "handoff (startup shows it; read_note reads it whole). Give short items, not a "
        "transcript; as the conversation grows, merge older items to stay within the "
        "bounds. Put the user's own words asking for it in request, their first 300 "
        "characters if longer. If a call is refused as too many, nothing is lost: the "
        "next one, after the time the refusal gives, restates everything.")
    assert tool.title == "File a handoff" and tool.output_schema["type"] == "object"


def test_a_handoff_is_filed_as_one_note_and_answered_with_its_path(root, tool):
    result, logged = _file(tool)
    assert not result.is_error, result
    [name] = _notes(root)
    assert chathandoffs.NAME.match(name) and name.endswith("Z-startup-design.md")
    got = result.structured
    assert got["path"] == f"chat-handoffs/by-identifier/id-alpha/{name}" and got["already_filed"] is False
    assert got["counts"] == {"decided": 2, "done": 1, "open": 1, "follow_ups": 2}
    assert result.text == (f"Filed to your notes as chat-handoffs/by-identifier/id-alpha/{name}: 2 decided, 1 done, "
                           f"1 open, 2 follow-ups.")
    assert logged == {"redactions": 0, "items": 6,
                      "note": f"chat-handoffs/by-identifier/id-alpha/{name}", "already_filed": False, "refusal": None}
    text = (_chat_handoffs(root) / name).read_text(encoding="utf-8")
    header = frontmatter.parse(text)
    assert header.ok and header.fields["description"] == "Startup design"
    assert header.fields["tags"] == ["handoff"] and header.fields["filed_by"] == "phone"
    assert "type" not in header.fields                  # handoff.type is empty
    assert header.fields["project"] == "" and header.fields["projects"] == []
    assert "trigger" not in header.fields
    assert header.fields["request"] == "hand this off please"
    assert header.fields["identifier"] == "alpha"
    assert chathandoffs.check(f"chat-handoffs/by-identifier/id-alpha/{name}", text) is not None
    assert "\nHandoff filed from a Claude app chat.\n" in text
    assert text.count("hand this off please") == 1      # the header only, not the body
    assert "\n## Decided\n- ship it\n- keep it small\n" in text
    assert "\n## Follow-ups\n- check it (user)\n- tell the lead\n" in text
    assert "## Notes" not in text                        # an empty part is left out


def test_equal_handoffs_for_two_identifiers_file_independently(root, tool):
    alpha, _ = _file(tool)
    beta, _ = _file(tool, {**BASIC, "identifier": "beta"})
    assert alpha.structured["already_filed"] is False
    assert beta.structured["already_filed"] is False
    assert "/id-alpha/" in alpha.structured["path"]
    assert "/id-beta/" in beta.structured["path"]


def test_the_chat_handoffs_dir_is_under_the_base(root, tool):
    configure(prefix="home")
    result, _ = _file(tool)
    assert result.structured["path"].startswith("home/chat-handoffs/by-identifier/id-alpha/")
    assert len(list((root / "home" / "chat-handoffs" / "by-identifier"
                     / "id-alpha").glob("*.md"))) == 1


def test_handoff_type_names_the_header_type_when_set(root, tool):
    configure(handoff__type="chat-summary")
    result, _ = _file(tool)
    text = (root / result.structured["path"]).read_text(encoding="utf-8")
    assert frontmatter.parse(text).fields["type"] == "chat-summary"


# -- bounds and refusals -------------------------------------------------------------------

@pytest.mark.parametrize("change, field", [
    ({"request": None}, "request"),
    ({"request": "x" * 301}, "request"),
    ({"trigger": "asked"}, "trigger"),
    ({"title": "x" * 121}, "title"),
    ({"title": "   "}, "title"),
    ({"decided": ["x"] * 31}, "decided"),
    ({"follow_ups": [{"what": "x"}] * 31}, "follow_ups"),
    ({"done": ["x" * 301]}, "done"),
    ({"open": [""]}, "open"),
    ({"follow_ups": [{"what": "x", "who": "y" * 65}]}, "who"),
    ({"follow_ups": [{"who": "user"}]}, "follow_ups"),
    ({"projects": ["a"] * 6}, "projects"),
    ({"notes": "x" * 1001}, "notes"),
    ({"surprise": 1}, "surprise"),
])
def test_bad_input_names_the_field_and_writes_nothing(root, tool, change, field):
    result, logged = _file(tool, {**BASIC, **change})
    assert result.refusal == "bad-input" and field in result.text
    assert logged == {"refusal": "bad-input"}
    assert _notes(root) == []


@pytest.mark.parametrize("request_args", [{}, {"request": ""}])
def test_a_call_with_no_request_files_with_none_in_the_header(root, tool, request_args):
    args = {k: v for k, v in BASIC.items() if k != "request"}
    result, logged = _file(tool, {**args, **request_args})
    assert not result.is_error, result
    assert "trigger" not in logged
    header = frontmatter.parse((root / result.structured["path"]).read_text(
        encoding="utf-8"))
    assert "request" not in header.fields and "trigger" not in header.fields


def test_a_request_of_300_characters_is_kept_whole(root, tool):
    words = ("please file this " * 20)[:300]
    result, _ = _file(tool, {**BASIC, "request": words})
    assert not result.is_error, result
    header = frontmatter.parse((root / result.structured["path"]).read_text(
        encoding="utf-8"))
    assert header.fields["request"] == words.strip()


def test_lists_of_30_items_are_taken(root, tool):
    items = [f"item {n}" for n in range(30)]
    result, _ = _file(tool, {**BASIC, "decided": items, "done": items, "open": items,
                             "follow_ups": [{"what": i} for i in items]})
    assert not result.is_error, result
    assert result.structured["counts"] == {"decided": 30, "done": 30, "open": 30,
                                           "follow_ups": 30}


def test_the_whole_input_is_bounded(root, tool):
    big = ["x" * 300] * 30
    result, _ = _file(tool, {**BASIC, "decided": big, "done": big, "open": big})
    assert result.refusal == "bad-input" and "12,000" in result.text
    assert _notes(root) == []
    just = ["x" * 300] * 39 + ["x" * (12_000 - 39 * 300 - len(BASIC["identifier"])
                                      - len(BASIC["request"]) - len(BASIC["title"]))]
    fits, _ = _file(tool, {**BASIC, "decided": just[:30], "done": just[30:],
                           "open": [], "follow_ups": []})
    assert not fits.is_error, fits


def test_four_empty_lists_are_refused_empty(root, tool):
    result, _ = _file(tool, {"identifier": "alpha", "title": "x",
                             "notes": "only notes"})
    assert result.refusal == "empty"
    assert _notes(root) == []


def test_redaction_off_files_nothing(root, tool, monkeypatch):
    import moxi_secrets

    def broken(text):
        raise moxi_secrets.SetUnavailable("personal-data needs python-stdnum")

    monkeypatch.setattr(moxi_secrets, "chat_redact", broken)
    result, _ = _file(tool)
    assert result.refusal == "redaction-off"
    assert _notes(root) == []


def test_a_field_that_comes_back_unscanned_files_nothing(root, tool, monkeypatch):
    import moxi_secrets

    real = moxi_secrets.chat_redact
    monkeypatch.setattr(moxi_secrets, "chat_redact",
                        lambda text: "[REDACTED:unscanned]" if "keep it small" in text
                        else real(text))
    result, _ = _file(tool)
    assert result.refusal == "unscanned"
    assert _notes(root) == []


def test_a_missing_root_is_refused_no_root(root, tool):
    root.rmdir()
    result, _ = _file(tool)
    assert result.refusal == "no-root"


def test_a_chats_dir_that_cant_be_made_is_write_failed(root, tool):
    _chat_handoffs(root).parent.mkdir(parents=True)
    _chat_handoffs(root).write_text("a file, not a folder", encoding="utf-8")
    result, _ = _file(tool)
    assert result.refusal == "write-failed"
    assert str(root) not in result.text


def test_a_chats_dir_leading_out_of_the_root_is_write_failed(root, tool, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _chat_handoffs(root).parent.mkdir(parents=True)
    _chat_handoffs(root).symlink_to(elsewhere, target_is_directory=True)
    result, logged = _file(tool)
    assert result.refusal == "write-failed"
    assert list(elsewhere.iterdir()) == []
    assert logged["place_refused"] == "outside-root"
    assert logged["place_compared"] == [os.path.realpath(elsewhere), os.path.realpath(root)]
    assert str(elsewhere) not in result.text


def _other_spelling(path: str, root: Path) -> str:
    """Another spelling of the folder `path` under `root` that fails a plain prefix test
    against the root: on Windows the `\\\\?\\` long form `os.path.realpath` can give for a
    folder another call is making, elsewhere a doubled separator before the root's last
    part."""
    if os.name == "nt":
        return "\\\\?\\" + path
    head = os.path.dirname(os.path.realpath(root))
    return head + os.sep + os.sep + path[len(head) + 1:]


@pytest.mark.parametrize("made", [False, True], ids=["not made", "made"])
def test_an_identifiers_path_read_back_in_another_spelling_is_still_under_the_root(
        root, tool, monkeypatch, made):
    keyed = _chat_handoffs(root)
    if made:
        keyed.mkdir(parents=True)
    real = os.path.realpath

    def spelled(path, **kwargs):
        got = real(path, **kwargs)
        if kwargs.get("strict") or os.path.basename(got) != keyed.name:
            return got
        return _other_spelling(got, root)

    monkeypatch.setattr(chathandoffs.os.path, "realpath", spelled)
    result, logged = _file(tool)
    assert not result.is_error, (_refusal(result, root), logged)
    assert result.structured["path"].startswith("chat-handoffs/by-identifier/id-alpha/")
    assert len(_notes(root)) == 1


def test_past_its_write_deadline_it_writes_nothing(root, tool, monkeypatch):
    monkeypatch.setattr(handoff, "HANDOFF_WRITE_S", 0.0)
    result, _ = _file(tool)
    assert result.refusal == "too-late"
    assert _notes(root) == [] and not any(_chat_handoffs(root).iterdir())


def test_filing_waits_again_when_a_timed_acquire_returns_early(root, monkeypatch):
    """Filing asks again for the time left when its first timed acquire gives up with half the
    budget left. The clock is the test's own, so no sleep's precision decides it."""
    now_s = [100.0]
    timeouts = []

    class EarlyGate:
        def acquire(self, *, timeout):
            timeouts.append(timeout)
            now_s[0] += timeout / 2 if len(timeouts) == 1 else timeout
            return False

    notes, _ = build(API)
    monkeypatch.setattr(handoff, "HANDOFF_WRITE_S", 0.2)
    monkeypatch.setattr(handoff, "time", SimpleNamespace(monotonic=lambda: now_s[0]))
    monkeypatch.setattr(notes.handoffs, "lock", EarlyGate())
    result = notes.handoffs.handoff(BASIC, {}, 100.0)
    assert result.refusal == "too-late"
    assert timeouts == pytest.approx([0.2, 0.1])
    assert now_s[0] == pytest.approx(100.2)
    assert _notes(root) == []


def test_a_call_the_limit_ends_answers_its_own_timeout_text(root, monkeypatch):
    notes, provider = build(API)
    gate, done = threading.Event(), threading.Event()
    real = notes.handoffs.handoff

    def delayed(*args, **kwargs):
        try:
            gate.wait(5)
            return real(*args, **kwargs)
        finally:
            done.set()

    monkeypatch.setattr(notes.handoffs, "handoff", delayed)
    notes.limit = API.Limit(call_s=0.05)
    [tool] = [t for t in provider.tools if t.name == "handoff"]
    result, logged = call(tool, BASIC)
    gate.set()
    assert done.wait(5)
    assert result.refusal == "timeout" and result.text == handoff.TIMEOUT
    assert logged == {"refusal": "timeout"}


# -- names and the write -------------------------------------------------------------------

def test_the_slug(root):
    assert handoff.slug("Startup design: the plan!") == "startup-design-the-plan"
    assert handoff.slug("é ü ***") == "chat"
    assert len(handoff.slug("word " * 40)) <= 48
    assert not handoff.slug("word " * 40).endswith("-")


def test_a_taken_name_gets_the_next_suffix_and_is_never_overwritten(root, tool):
    now = datetime.now(UTC)
    taken = []
    for at in (now, now + timedelta(minutes=1)):    # the call's minute, whichever it is
        path = _chat_handoffs(root) / f"{_stamp(at)}-startup-design.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("someone else's\n", encoding="utf-8")
        taken.append(path)
    result, _ = _file(tool)
    assert result.structured["path"].endswith("-startup-design-2.md")
    assert all(p.read_text(encoding="utf-8") == "someone else's\n" for p in taken)


def test_without_links_it_takes_a_free_name_and_overwrites_none(root, tool, monkeypatch):
    def no_links(src, dst):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(handoff.os, "link", no_links)
    now = datetime.now(UTC)
    taken = []
    for at in (now, now + timedelta(minutes=1)):
        path = _chat_handoffs(root) / f"{_stamp(at)}-startup-design.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("someone else's\n", encoding="utf-8")
        taken.append(path)
    first, _ = _file(tool)
    assert first.structured["path"].endswith("-startup-design-2.md")
    assert all(p.read_text(encoding="utf-8") == "someone else's\n" for p in taken)
    second, _ = _file(tool, {**BASIC, "done": ["something else"]})
    assert not first.is_error and not second.is_error
    assert second.structured["path"] != first.structured["path"]
    assert len(_notes(root)) == 4
    assert not [p for p in _chat_handoffs(root).iterdir() if p.name.startswith(".")]


def test_no_temporary_file_is_left_behind(root, tool):
    _file(tool)
    assert [p.name for p in _chat_handoffs(root).iterdir()] == _notes(root)


def _refusal(result, root: Path) -> str:
    """A refused call's code and text, and every name in the chat-handoffs folder."""
    found = sorted(p.name for p in _chat_handoffs(root).iterdir()) \
        if _chat_handoffs(root).exists() else []
    return f"refused {result.refusal}: {result.text} (the folder holds {found})"


def test_two_calls_at_once_with_one_title_file_two_notes(root):
    _, provider = build(API)
    [tool] = [t for t in provider.tools if t.name == "handoff"]

    async def both():
        return await asyncio.gather(call_async(tool, dict(BASIC)),
                                    call_async(tool, {**BASIC, "done": ["other"]}))

    (first, _), (second, _) = asyncio.run(both())
    assert not first.is_error, _refusal(first, root)
    assert not second.is_error, _refusal(second, root)
    assert first.structured["path"] != second.structured["path"]
    assert len(_notes(root)) == 2


def test_two_calls_at_once_with_one_input_file_one_note(root):
    _, provider = build(API)
    [tool] = [t for t in provider.tools if t.name == "handoff"]

    async def both():
        return await asyncio.gather(call_async(tool, dict(BASIC)),
                                    call_async(tool, dict(BASIC)))

    (first, _), (second, _) = asyncio.run(both())
    assert not first.is_error, _refusal(first, root)
    assert not second.is_error, _refusal(second, root)
    assert first.structured["path"] == second.structured["path"], _notes(root)
    assert sorted([first.structured["already_filed"],
                   second.structured["already_filed"]]) == [False, True]
    assert len(_notes(root)) == 1


# -- the digest, the same call and the cap -------------------------------------------------

def test_the_digest_reads_crlf_line_endings_as_newlines(root, tool):
    result, _ = _file(tool)
    path = root / result.structured["path"]
    text = path.read_text(encoding="utf-8")
    crlf = text.replace("\n", "\r\n")
    assert chathandoffs.check("x", crlf) is not None
    assert chathandoffs.check("x", text.replace("ship it", "ship it now")) is None


def test_the_same_state_again_answers_the_newest_and_writes_nothing(root, tool):
    first, _ = _file(tool)
    second, logged = _file(tool)
    assert second.structured["path"] == first.structured["path"]
    assert second.structured["already_filed"] is True
    assert logged["already_filed"] is True and "Already filed" in second.text
    assert len(_notes(root)) == 1


def test_a_second_ask_with_the_same_state_and_other_words_is_already_filed(root, tool):
    first, _ = _file(tool)
    second, _ = _file(tool, {**BASIC, "request": "file it now"})
    assert second.structured["already_filed"] is True
    assert second.structured["path"] == first.structured["path"]
    assert len(_notes(root)) == 1
    text = (root / first.structured["path"]).read_text(encoding="utf-8")
    assert frontmatter.parse(text).fields["request"] == BASIC["request"]


def test_a_state_that_returns_after_another_files_a_new_handoff(root, tool):
    first, _ = _file(tool)
    other, _ = _file(tool, {**BASIC, "done": ["something else"]})
    again, _ = _file(tool)
    assert not other.structured["already_filed"]
    assert again.structured["already_filed"] is False
    assert again.structured["path"] != first.structured["path"]
    assert len(_notes(root)) == 3


def test_a_newest_older_than_an_hour_isnt_compared(root, tool):
    first, _ = _file(tool)
    path = root / first.structured["path"]
    old = datetime.now(UTC) - timedelta(minutes=70)
    text = path.read_text(encoding="utf-8")
    stated = frontmatter.parse(text).fields["filed_at"]
    path.write_text(text.replace(f"filed_at: {stated}",
                                 f"filed_at: {old.strftime(chathandoffs.FILED_AT_FORMAT)}"),
                    encoding="utf-8")
    second, _ = _file(tool)
    assert second.structured["already_filed"] is False
    assert len(_notes(root)) == 2


def _near(at: datetime, now: datetime, clock: str) -> str:
    """`at` as `near` shows it from `now` in `now`'s zone, for a time today or tomorrow,
    built here rather than by `moxi.times`."""
    at = at.astimezone(now.tzinfo)
    hour = f"{at:%H}" if clock == "24-hour" else str(at.hour % 12 or 12)
    text = f"{hour}:{at:%M}" + ("" if clock == "24-hour" else
                                (" AM" if at.hour < 12 else " PM"))
    return text if at.date() == now.date() else f"{at:%a %b} {at.day} {text}"


@pytest.mark.parametrize("with_request", [True, False])
@pytest.mark.parametrize("one_title, clock", [(True, "12-hour"), (False, "24-hour")])
def test_the_91st_handoff_of_an_hour_is_refused_whatever_it_says(root, tool, with_request,
                                                                   one_title, clock):
    time_settings("Asia/Kolkata", clock)
    zone = ZoneInfo("Asia/Kolkata")
    filed = _fill_hour(root, handoff.HANDOFFS_PER_HOUR,
                       title="Startup design" if one_title else None)
    args = dict(BASIC) if with_request else {
        k: v for k, v in BASIC.items() if k != "request"}
    before = datetime.now(zone)
    result, logged = _file(tool, {**args, "title": "a new title"})
    after = datetime.now(zone)
    assert result.refusal == "too-many"
    assert logged["refusal"] == "too-many" and "trigger" not in logged
    frees = min(filed) + timedelta(hours=1)
    if frees.second:
        frees = frees.replace(second=0) + timedelta(minutes=1)
    # The day may turn in Kolkata during the call: either side's text is right then.
    shown = {_near(frees, before, clock), _near(frees, after, clock)}
    assert result.text in {handoff.TEXTS["too-many"].format(at=at) for at in shown}
    at = result.text.split("can be filed at ")[1].split(". Nothing")[0]
    assert result.text == (
        "Not filed: 90 handoffs were filed in the last hour, the most handoff files in an "
        "hour, so a chat may be calling it in a loop; the call log lists each. The next "
        f"can be filed at {at}. Nothing is lost by waiting: the next handoff "
        "restates everything.")
    assert_no_raw_times(result.text, clock)
    assert len(_notes(root)) == handoff.HANDOFFS_PER_HOUR


def test_the_cap_frees_when_the_hours_oldest_leaves(root):
    now = datetime(2026, 11, 26, 22, 0, tzinfo=UTC)
    filed = [now - timedelta(minutes=59, seconds=30)] + [now] * 89
    assert handoff.frees_at(filed) == datetime(2026, 11, 26, 22, 1, tzinfo=UTC)
    extra = [now - timedelta(minutes=50)] * 2 + [now] * 89
    assert handoff.frees_at(extra) == datetime(2026, 11, 26, 22, 10, tzinfo=UTC)


def test_a_handoff_older_than_an_hour_isnt_counted(root, tool):
    _fill_hour(root, handoff.HANDOFFS_PER_HOUR - 1)
    old = datetime.now(UTC) - timedelta(minutes=65)
    _write_handoff(root, f"{_stamp(old)}-old.md", filed=old)
    result, _ = _file(tool)
    assert not result.is_error, result


def test_an_already_filed_or_refused_call_isnt_counted(root, tool):
    _fill_hour(root, handoff.HANDOFFS_PER_HOUR - 2)
    first, _ = _file(tool)
    again, _ = _file(tool)
    assert again.structured["already_filed"] is True
    last, _ = _file(tool, {**BASIC, "done": ["the ninetieth"]})
    assert not last.is_error and last.structured["already_filed"] is False
    refused, _ = _file(tool, {**BASIC, "done": ["one more"]})
    assert refused.refusal == "too-many"
    still, _ = _file(tool, {**BASIC, "done": ["the ninetieth"]})
    assert still.structured["already_filed"] is True     # the newest, not counted
    assert len(_notes(root)) == handoff.HANDOFFS_PER_HOUR


def test_files_only_named_like_handoffs_dont_count_toward_the_cap(root, tool):
    now = datetime.now(UTC)
    for n in range(handoff.HANDOFFS_PER_HOUR):
        _write_handoff(root, f"{_stamp(now)}-fake-{n}.md", filed=now, stated="0" * 16)
    result, _ = _file(tool)
    assert not result.is_error, result


# -- the path the start can show -----------------------------------------------------------

def test_a_long_title_is_cut_at_a_dash_so_the_path_fits(root, tool):
    prefix = "/".join(["p" * 29] * 3)                    # 89 characters
    configure(prefix=prefix)
    title = "alpha bravo charlie delta echo foxtrot golf hotel india juliet"
    result, _ = _file(tool, {**BASIC, "title": title})
    assert not result.is_error, result
    rel = result.structured["path"]
    assert len(rel) + handoff.SUFFIX_CHARS <= chathandoffs.HANDOFF_PATH_CHARS
    name = rel.split("/")[-1]
    assert name.startswith(_stamp(chathandoffs.name_time(name)) + "-alpha-bravo")
    assert not name.removesuffix(".md").endswith("-")
    assert chathandoffs.path_line(rel) == f"read_note path: {rel}."


def test_with_no_room_left_the_slug_is_left_out(root, tool):
    configure(prefix="p" * 40 + "/" + "p" * 39 + "/" + "p" * 38)
    result, _ = _file(tool)
    assert not result.is_error, result
    name = result.structured["path"].split("/")[-1]
    assert chathandoffs.NAME.match(name) and name == f"{_stamp(chathandoffs.name_time(name))}.md"
    assert len(result.structured["path"]) <= chathandoffs.HANDOFF_PATH_CHARS


def test_the_slug_is_left_out_when_the_redaction_would_change_the_line(root, tool,
                                                                      monkeypatch):
    import moxi_secrets

    real = moxi_secrets.chat_redact
    monkeypatch.setattr(moxi_secrets, "chat_redact",
                        lambda text: text.replace("startup-design", "[REDACTED:x]")
                        if text.startswith("read_note path: ") else real(text))
    result, _ = _file(tool)
    assert not result.is_error, result
    name = result.structured["path"].split("/")[-1]
    assert name == f"{_stamp(chathandoffs.name_time(name))}.md"


def test_a_prefix_that_leaves_no_name_room_is_refused_long_path(root, tool):
    prefix = "p" * 50 + "/" + "p" * 49 + "/" + "p" * 43   # 144 characters
    configure(prefix=prefix)
    result, logged = _file(tool)
    assert result.refusal == "long-path" and "prefix" in result.text
    assert logged["refusal"] == "long-path"
    assert not (root / prefix / "chat-handoffs").exists()


def test_a_path_line_the_redaction_changes_even_with_no_slug_is_long_path(root, tool,
                                                                         monkeypatch):
    import moxi_secrets

    real = moxi_secrets.chat_redact
    monkeypatch.setattr(moxi_secrets, "chat_redact",
                        lambda text: "read_note path: [REDACTED:x]."
                        if text.startswith("read_note path: ") else real(text))
    result, _ = _file(tool)
    assert result.refusal == "long-path"
    assert _notes(root) == []


def test_every_handoff_it_files_passes_the_path_line_check(root, tool):
    for title in ("Startup design", "x" * 120, "é ü ***", "a-b-c " * 20):
        result, _ = _file(tool, {**BASIC, "title": title, "done": [title]})
        assert not result.is_error, result
        assert chathandoffs.path_line(result.structured["path"]) is not None


# -- what is written -----------------------------------------------------------------------

def test_every_field_is_redacted_before_it_is_written(root, tool):
    secret = token(7)
    args = {"identifier": "alpha", "request": f"file it {secret}",
            "title": f"about {secret}",
            "decided": [f"use {secret}"], "done": [f"done {secret}"],
            "open": [f"open {secret}"],
            "follow_ups": [{"what": f"rotate {secret}", "who": f"bot {secret}"}],
            "projects": [f"p{secret}"], "notes": f"note {secret}"}
    result, logged = _file(tool, args)
    assert not result.is_error, result
    text = (root / result.structured["path"]).read_text(encoding="utf-8")
    assert secret not in text and secret not in result.structured["path"]
    assert text.count("[REDACTED:") >= 9
    assert logged["redactions"] >= 9 and result.structured["redactions"] >= 9


def test_header_values_stay_one_line_and_parse(root, tool):
    args = {**BASIC, "title": "a title\nevil: yes] [x", "request": "please\r\n---",
            "projects": ["key: one]", "two,three"],
            "follow_ups": [{"what": "x\n## Open\n- injected", "who": "a\nb"}]}
    result, _ = _file(tool, args)
    assert not result.is_error, result
    text = (root / result.structured["path"]).read_text(encoding="utf-8")
    header = frontmatter.parse(text)
    assert header.ok, header.reason
    assert "evil" not in header.fields
    assert header.fields["description"] == "a title evil: yes] [x"
    assert header.fields["projects"] == ["key: one]", "two,three"]
    assert header.fields["project"] == "key: one]"
    found = chathandoffs.check("x", text)
    assert len(chathandoffs.heading_lists(found.body)["Open"]) == 1


def test_an_unknown_project_key_is_named_with_projects_installed(root, tool, tmp_path):
    add_project("alpha", repo(tmp_path / "alpha"))
    result, _ = _file(tool, {**BASIC, "projects": ["alpha", "beta"]})
    text = (root / result.structured["path"]).read_text(encoding="utf-8")
    assert "\nNot a project Moxi knows yet: beta.\n" in text
    assert frontmatter.parse(text).fields["projects"] == ["alpha", "beta"]


def test_without_projects_no_key_is_checked(root, tool, monkeypatch):
    no_projects(monkeypatch)
    result, _ = _file(tool, {**BASIC, "projects": ["beta"]})
    text = (root / result.structured["path"]).read_text(encoding="utf-8")
    assert "Not a project" not in text


def test_the_read_tools_still_only_read(root):
    _, provider = build(API)
    for t in provider.tools:
        if t.name != "handoff":
            assert t.annotations["readOnlyHint"] is True, t.name
    tools = {t.name: t for t in provider.tools}
    (root / "a.md").write_text("alpha\n", encoding="utf-8")
    before = sorted(os.listdir(root))
    for name, args in (("list_notes", {}), ("read_note", {"path": "a.md"}),
                       ("search_notes", {"words": "alpha"})):
        result, _ = call(tools[name], args)
        assert not result.is_error, (name, result)
    assert sorted(os.listdir(root)) == before


def test_a_handoff_takes_about_fifteen_kilobytes_at_most(root, tool):
    items = ["x" * 300] * 9
    result, _ = _file(tool, {**BASIC, "title": "t" * 120, "request": "r" * 300,
                             "decided": items, "done": items, "open": items,
                             "follow_ups": [{"what": "y" * 300, "who": "z" * 64}] * 7,
                             "projects": ["k" * 64] * 5, "notes": "n" * 300})
    assert not result.is_error, result
    assert (root / result.structured["path"]).stat().st_size < 15_000


def test_filed_at_is_the_calls_start_in_utc(root, tool):
    before = datetime.now(UTC).replace(microsecond=0)
    result, _ = _file(tool)
    after = datetime.now(UTC)
    text = (root / result.structured["path"]).read_text(encoding="utf-8")
    filed = chathandoffs.filed_at(frontmatter.parse(text).fields["filed_at"])
    assert before - timedelta(seconds=1) <= filed <= after
    assert result.structured["path"].split("/")[-1].startswith(_stamp(filed))
