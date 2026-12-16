"""Whether an Antigravity session's last turn has ended, from its transcript."""

from __future__ import annotations

import json
import os

from moxi_sessions.turnend import turn_end

OPENING = "Brief from launcher, launched by a test: do the work"
SINCE = 1_700_000_000.0
AT = "2023-11-14T22:13:20Z"
LATER = "2023-11-14T22:14:20Z"


def _write(tmp_path, session, records, *, mtime=SINCE + 10):
    path = (tmp_path / "brain" / session / ".system_generated" / "logs"
            / "transcript.jsonl")
    path.parent.mkdir(parents=True)
    path.write_text("".join(json.dumps(record) + "\n" for record in records),
                    encoding="utf-8")
    os.utime(path, (mtime, mtime))
    return path


def _user(content=OPENING, *, at=AT):
    return {"type": "USER_INPUT", "source": "USER_EXPLICIT", "status": "DONE",
            "created_at": at, "content": content}


def _final(at=LATER, **more):
    return {"type": "PLANNER_RESPONSE", "source": "MODEL", "status": "DONE",
            "created_at": at, **more}


def test_a_final_answer_last_is_ended(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.session == "s1" and found.ended is True
    assert found.last == (2, 1_700_000_060.0)


def test_a_running_background_command_holds_the_end_until_its_system_message(tmp_path):
    _write(tmp_path, "s1", [
        _user(),
        {"type": "GENERIC", "source": "SYSTEM", "status": "RUNNING",
         "created_at": AT},
        _final(),
    ])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and "background" in found.why


def test_a_system_message_then_a_final_answer_is_ended(tmp_path):
    _write(tmp_path, "s1", [
        _user(),
        {"type": "GENERIC", "source": "SYSTEM", "status": "RUNNING",
         "created_at": AT},
        _final(),
        {"type": "SYSTEM_MESSAGE", "source": "SYSTEM", "status": "DONE",
         "created_at": LATER},
        _final(),
    ])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is True


def test_the_last_record_with_tool_calls_or_a_generic_is_not_ended(tmp_path):
    _write(tmp_path / "tool", "s1", [_user(), _final(tool_calls=[{"name": "run"}])])
    assert turn_end("antigravity", opening=OPENING, since=SINCE,
                    root=tmp_path / "tool").ended is False
    _write(tmp_path / "generic", "s1", [
        _user(),
        {"type": "GENERIC", "source": "SYSTEM", "status": "DONE",
         "created_at": LATER},
    ])
    found = turn_end("antigravity", opening=OPENING, since=SINCE,
                     root=tmp_path / "generic")
    assert found.session == "s1" and found.ended is False
    assert "not a final answer" in found.why


def test_two_matches_are_named_and_none_is_read_as_ended(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    _write(tmp_path, "s2", [_user(), _final()])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and found.session is None
    assert "more than one record matches" in found.why
    assert "s1" in found.why and "s2" in found.why


def test_a_fractional_since_is_taken_down_to_the_whole_second(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    found = turn_end("antigravity", opening=OPENING, since=SINCE + 0.7,
                     root=tmp_path)
    assert found.session == "s1" and found.ended is True


def test_a_transcript_changed_before_since_is_skipped(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()], mtime=SINCE - 10)
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and found.session is None
    assert found.why == "no record yet"


def test_a_first_input_before_since_or_without_the_opening_is_no_match(tmp_path):
    _write(tmp_path, "s1", [_user(at="2023-11-14T22:13:19Z"), _final()])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and found.why == "no record yet"
    _write(tmp_path, "s2", [_user(content="another opening"), _final()])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and found.why == "no record yet"


def test_content_cut_short_past_the_opening_still_matches(tmp_path):
    _write(tmp_path, "s1", [_user(content=OPENING + " and more" * 200), _final()])
    found = turn_end("antigravity", opening=OPENING[:1000], since=SINCE,
                     root=tmp_path)
    assert found.ended is True


def test_a_line_that_does_not_parse_is_not_ended(tmp_path):
    path = _write(tmp_path, "s1", [_user(), _final()])
    path.write_text(path.read_text(encoding="utf-8") + "not json\n",
                    encoding="utf-8")
    os.utime(path, (SINCE + 10, SINCE + 10))
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and "doesn't parse" in found.why


def test_another_harness_is_none(tmp_path):
    assert turn_end("claude", opening=OPENING, since=SINCE, root=tmp_path) is None
    assert turn_end("grok", opening=OPENING, since=SINCE, root=tmp_path) is None


def test_no_start_time_reads_nothing(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    found = turn_end("antigravity", opening=OPENING, since=None, root=tmp_path)
    assert found.ended is False and found.session is None
