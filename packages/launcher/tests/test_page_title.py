"""A title the user gives a launch's session on its row: `POST /api/title`, the title on
`/api/running` and `/api/launches` and on the running topic, and `names.title`'s rule."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest
from moxi_dev.testing import PROC_WAIT_S
from test_page import _send, get, post, served
from test_page_running import fresh_handlers, launched  # noqa: F401 -- the fixture is used by name
from test_page_state import Stream, quick

from moxi_launcher import names, page, store

#: The web's own copy of the longest title, which the field holds.
WEB_MODEL = Path(__file__).parents[1] / "web" / "src" / "running-model.ts"


@pytest.fixture
def conn():
    conn = store.connect()
    yield conn
    conn.close()


def running(request_id: str) -> dict:
    status, data, _ = get("/api/running")
    assert status == 200
    return {entry["request_id"]: entry for entry in data["sessions"]}[request_id]


def logged(request_id: str) -> dict:
    status, data, _ = get("/api/launches", f"request={request_id}")
    assert status == 200
    [row] = data["launches"]
    return row


def test_a_title_is_trimmed_kept_and_shown_on_running_and_launches(conn):
    launched(conn, "r1", identity="planner")
    name = running("r1")["name"]
    assert running("r1")["title"] is None and logged("r1")["title"] is None
    status, said = post("/api/title", {"request": "r1", "title": "  Fix the login page "})
    assert status == 200
    assert said == {"refused": None, "title": "Fix the login page"}
    assert running("r1")["title"] == "Fix the login page"
    assert logged("r1")["title"] == "Fix the login page"
    assert running("r1")["name"] == name == logged("r1")["name"]
    assert store.get(conn, "r1").identity == "planner"


def test_an_empty_title_clears_it(conn):
    launched(conn, "r1")
    post("/api/title", {"request": "r1", "title": "Fix the login page"})
    status, said = post("/api/title", {"request": "r1", "title": "   "})
    assert status == 200 and said == {"refused": None, "title": None}
    assert running("r1")["title"] is None and store.get(conn, "r1").title is None


def test_a_title_can_include_emoji_sequences(conn):
    launched(conn, "r1")
    title = "🇨🇦 👨‍👩‍👧‍👦 ✈️"
    status, said = post("/api/title", {"request": "r1", "title": title})
    assert status == 200 and said == {"refused": None, "title": title}
    assert store.get(conn, "r1").title == title


def test_a_title_keeps_the_tags_in_englands_flag(conn):
    launched(conn, "r1")
    flag = "🏴\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f"
    status, said = post("/api/title", {"request": "r1", "title": flag})
    assert status == 200 and said == {"refused": None, "title": flag}
    assert store.get(conn, "r1").title == flag


@pytest.mark.parametrize("title", ["\u200d", " \u200b\u200d \ufe0f\U000e0067 ", "\u3164"])
def test_a_title_made_only_of_invisible_characters_clears_it(conn, title):
    launched(conn, "r1")
    post("/api/title", {"request": "r1", "title": "kept"})
    status, said = post("/api/title", {"request": "r1", "title": title})
    assert status == 200 and said == {"refused": None, "title": None}
    assert store.get(conn, "r1").title is None


@pytest.mark.parametrize("codepoint", [*range(0x202A, 0x202F), *range(0x2066, 0x206A)])
def test_a_title_with_directional_formatting_leaves_the_previous_title(conn, codepoint):
    launched(conn, "r1")
    post("/api/title", {"request": "r1", "title": "kept"})
    mark = chr(codepoint)
    for title in (mark, f"a{mark}b"):
        status, said = post("/api/title", {"request": "r1", "title": title})
        assert status == 200 and said["title"] is None
        assert said["refused"]["code"] == "bad-title"
        assert said["refused"]["problem"] == "Remove directional formatting characters from the title."
        assert store.get(conn, "r1").title == "kept"


@pytest.mark.parametrize("title", [
    "two\nlines", "a\rb", "tab\there", "bell\x07", "line\u2028separator", "a\u2029b",
])
def test_a_title_with_controls_or_line_separators_leaves_the_previous_title(conn, title):
    launched(conn, "r1")
    post("/api/title", {"request": "r1", "title": "kept"})
    status, said = post("/api/title", {"request": "r1", "title": title})
    assert status == 200 and said["title"] is None
    assert said["refused"]["code"] == "bad-title"
    assert said["refused"]["problem"] == "Use one line of text without control characters."
    assert store.get(conn, "r1").title == "kept"


def test_a_title_past_the_limit_is_refused_by_the_server(conn):
    launched(conn, "r1")
    status, _ = post("/api/title", {"request": "r1",
                                    "title": "x" * (names.TITLE_MAX_CHARS + 1)})
    assert status == 400
    assert store.get(conn, "r1").title is None
    assert post("/api/title", {"request": "r1", "title": "x" * names.TITLE_MAX_CHARS}
                )[1]["title"] == "x" * names.TITLE_MAX_CHARS


def test_a_title_for_a_launch_not_in_the_log_is_refused_in_words(conn):
    launched(conn, "r1")
    status, said = post("/api/title", {"request": "nope", "title": "a title"})
    assert status == 200 and said["title"] is None
    assert said["refused"]["code"] == "unknown-launch"
    assert said["refused"]["problem"] and said["refused"]["hint"]


def test_with_no_launch_log_a_title_is_refused():
    status, said = post("/api/title", {"request": "r1", "title": "a title"})
    assert status == 200 and said["refused"]["code"] == "unknown-launch"


def test_the_title_goes_out_on_the_running_topic_with_no_reload(conn, monkeypatch):
    quick(monkeypatch, regather=60.0)
    launched(conn, "r1")

    async def go():
        app = served()
        stream = Stream(app, b"topics=running")
        try:
            name, data = await stream.next(PROC_WAIT_S)
            assert name == "running" and data["sessions"][0]["title"] is None
            status, raw = await _send(app, "POST", "/api/title", b"",
                                      json.dumps({"request": "r1", "title": "New"}).encode())
            assert status == 200 and json.loads(raw)["title"] == "New"
            data = await stream.until(
                "running", lambda d: d["sessions"][0]["title"] == "New", PROC_WAIT_S)
            assert data["count"] == 1
        finally:
            await stream.close()

    asyncio.run(go())


def test_the_title_is_declared_a_plain_nullable_text_where_it_is_sent():
    for shape in (page.RUNNING["sessions"].items.items, page.LAUNCH.items,
                  page.TITLED):
        assert shape["title"].type == "string" and shape["title"].nullable
        assert shape["title"].mark is None


def test_the_page_field_holds_the_servers_limit():
    found = re.search(r"export const TITLE_MAX_CHARS = (\d+);", WEB_MODEL.read_text("utf-8"))
    assert found and int(found.group(1)) == names.TITLE_MAX_CHARS


@pytest.mark.parametrize(("text", "kept"), [
    ("  Fix it  ", "Fix it"), ("", None), (" \t ", None), ("Ünïcode ok", "Ünïcode ok"),
])
def test_a_title_is_trimmed_and_an_empty_one_is_none(text, kept):
    assert names.title(text) == kept


@pytest.mark.parametrize("text", ["a\nb", "a\u2028b", "a\x00b",
                                  "x" * (names.TITLE_MAX_CHARS + 1)])
def test_an_invalid_title_raises_a_value_error(text):
    with pytest.raises(ValueError, match="Use one line|A title is at most"):
        names.title(text)


def test_a_title_with_an_unpaired_surrogate_is_refused(conn):
    launched(conn, "r1")
    post("/api/title", {"request": "r1", "title": "kept"})
    status, said = post("/api/title", {"request": "r1", "title": "a\ud800b"})
    assert status == 200 and said["title"] is None
    assert said["refused"]["code"] == "bad-title"
    assert said["refused"]["problem"] == "A title must use valid Unicode text."
    assert store.get(conn, "r1").title == "kept"
