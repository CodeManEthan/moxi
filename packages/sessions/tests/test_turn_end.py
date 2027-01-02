"""Whether an Antigravity session's last turn has ended, from its transcript."""

from __future__ import annotations

import json
import os

import pytest

from moxi_sessions.turnend import turn_end

needs_permissions = pytest.mark.skipif(
    os.name != "posix" or os.geteuid() == 0,
    reason="Windows has no POSIX modes to take a read away with, and permission bits do "
           "not hold for root")

OPENING = "Brief from launcher, launched by a test: do the work"
SINCE = 1_700_000_000.0
AT = "2023-11-14T22:13:20Z"
LATER = "2023-11-14T22:14:20Z"


def _write(tmp_path, session, records, *, mtime=SINCE + 10):
    path = (tmp_path / "brain" / session / ".system_generated" / "logs"
            / "transcript.jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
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


def test_a_whole_conversations_turn_ends_by_its_own_lines(tmp_path):
    calling = {"type": "PLANNER_RESPONSE", "source": "MODEL", "status": "DONE",
               "created_at": AT, "step_index": 1, "model": "model-a", "input_tokens": 3,
               "thinking": "look first", "content": "I'll look.",
               "tool_calls": [{"name": "run_command", "args": {"command": "ls"}}]}
    lines = [
        _user(f"<USER_REQUEST>\n{OPENING}\n</USER_REQUEST>\n"
              "<ADDITIONAL_METADATA>\nnoon\n</ADDITIONAL_METADATA>"),
        calling,
        {"type": "GENERIC", "source": "MODEL", "status": "RUNNING", "created_at": AT,
         "step_index": 2, "content": "still going"},
        _final(at=AT, step_index=3, content="Waiting."),
        {"type": "SYSTEM_MESSAGE", "source": "SYSTEM", "status": "DONE",
         "created_at": LATER, "step_index": 4, "content": "it ended"},
        _final(step_index=5, content="Done."),
    ]
    whys = []
    for count in range(1, len(lines) + 1):
        _write(tmp_path, "s1", lines[:count])
        found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
        assert found.session == "s1" and found.last[0] == count
        whys.append((found.ended, found.why))
    unfinished = (False, "its last record is not a final answer")
    waiting = (False, "1 background command still to come back")
    assert whys == [unfinished, unfinished, waiting, waiting, unfinished,
                    (True, "turn ended")]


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


def _running_command(task):
    return {"type": "GENERIC", "source": "MODEL", "status": "RUNNING",
            "created_at": AT,
            "content": f"Created At: {AT}\n"
                       f"Tool is running as a background task with task id: {task}"}


def _command_end(task):
    return {**_system(LATER), "content": (
        f'[Message] sender={task} content=Task id "{task}" finished.')}


def test_a_timer_message_leaves_the_command_running(tmp_path):
    timer = {**_system(LATER), "content": 'Scheduled timer of 60s (task "task-2") has expired.'}
    _write(tmp_path, "s1", [_user(), _running_command("task-1"), timer,
                            _final(content="Waiting for the command.")])

    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False
    assert found.why == "1 background command still to come back"


def test_the_commands_own_end_after_a_timer_allows_a_final_answer(tmp_path):
    timer = {**_system(AT), "content": 'Scheduled timer of 60s (task "task-2") has expired.'}
    end = {**_system(LATER), "content": (
        "The following is a <SYSTEM_MESSAGE> from the system.\n"
        "<SYSTEM_MESSAGE>\n"
        '[Message] timestamp=2023-11-14T22:14:20Z sender=task-1 priority=normal '
        'content=Task id "task-1" finished.\n'
        "</SYSTEM_MESSAGE>")}
    _write(tmp_path, "s1", [_user(), _running_command("task-1"), timer,
                            _final(at=AT), end, _final()])

    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is True


def test_an_end_for_one_command_cannot_clear_another(tmp_path):
    end = _command_end("task-2")
    lines = [_user(), _running_command("task-1"), _running_command("task-2"), end]
    for notices in ([], [end], [end, _command_end("task-3")]):
        _write(tmp_path, "s1", [*lines, *notices, _final()])
        found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
        assert found.ended is False
        assert found.why == "1 background command still to come back"

    _write(tmp_path, "s1", [*lines, end, _command_end("task-1"), _final()])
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


def _system(at=AT):
    return {"type": "SYSTEM_MESSAGE", "source": "SYSTEM", "status": "DONE",
            "created_at": at}


def _generic(at=AT):
    return {"type": "GENERIC", "source": "SYSTEM", "status": "DONE",
            "created_at": at}


def _link(tmp_path, parent, *names):
    subagents_dir = tmp_path / "brain" / parent / ".system_generated" / "subagents"
    subagents_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        (subagents_dir / name).write_text("", encoding="utf-8")
    return subagents_dir


def test_subagents_whose_last_record_is_not_a_final_answer_hold_the_turn(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    _link(tmp_path, "s1", "child-1.json", "child-2.json")
    for child in ("child-1", "child-2"):
        _write(tmp_path, child, [_system(), _generic()])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False
    assert found.why == "2 subagents still to come back"
    for child in ("child-1", "child-2"):
        _write(tmp_path, child, [_system(), _final(at=AT)])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is True
    assert found.links == frozenset({("s1", "child-1"), ("s1", "child-2")})


def test_a_child_that_ends_after_the_parents_last_record_holds_the_turn(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    _link(tmp_path, "s1", "child-1.json")
    _write(tmp_path, "child-1", [_system(), _final(at="2023-11-14T22:15:20Z")])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and "still to come back" in found.why


def test_a_child_whose_record_cant_be_read_holds_the_turn(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    _link(tmp_path, "s1", "ghost-1.json")
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and found.why == "a subagent's record can't be read"


def test_a_child_whose_record_doesnt_parse_holds_the_turn(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    _link(tmp_path, "s1", "child-1.json")
    _write(tmp_path, "child-1", [_system(), _final(at=AT)])
    path = _write(tmp_path, "child-1", [_system(), _final(at=AT)])
    path.write_text(path.read_text(encoding="utf-8") + "not json\n", encoding="utf-8")
    os.utime(path, (SINCE + 10, SINCE + 10))
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and found.why == "a subagent's record can't be read"


def test_a_last_record_with_no_time_on_either_side_holds_the_turn(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    _link(tmp_path, "s1", "child-1.json")
    _write(tmp_path, "child-1", [_system(),
                                 {"type": "PLANNER_RESPONSE", "source": "MODEL",
                                  "status": "DONE"}])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and found.why == "a subagent's last record has no time"
    _write(tmp_path, "s2", [_user(), {"type": "PLANNER_RESPONSE", "source": "MODEL",
                                     "status": "DONE"}])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and "more than one record matches" in found.why


def test_a_parent_with_no_time_on_its_last_record_holds_the_turn(tmp_path):
    _write(tmp_path, "s1", [_user(), {"type": "PLANNER_RESPONSE", "source": "MODEL",
                                     "status": "DONE"}])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and found.why == "its last record has no time"


def test_a_link_that_names_the_parent_or_loops_holds_the_turn(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    _link(tmp_path, "s1", "s1.json")
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and "already read" in found.why
    _link(tmp_path, "s1", "child-1.json")
    (tmp_path / "brain" / "s1" / ".system_generated" / "subagents"
     / "s1.json").unlink()
    _write(tmp_path, "child-1", [_system(), _final(at=AT)])
    _link(tmp_path, "child-1", "child-1.json")
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and "already read" in found.why


def test_a_tracking_entry_that_isnt_a_link_holds_and_another_name_is_ignored(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    subagents_dir = _link(tmp_path, "s1", ".DS_Store", "notes.json-old", "x.json5",
                          "x.jsonl", "x.json~")
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is True
    (subagents_dir / "child-1.json.tmp").write_text("", encoding="utf-8")
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and "can't be read as a link" in found.why
    assert "child-1.json.tmp" in found.why


@needs_permissions
@pytest.mark.parametrize("mode", [0o444, 0])
def test_an_unlistable_tracking_place_holds_the_turn(tmp_path, mode):
    _write(tmp_path, "s1", [_user(), _final()])
    subagents_dir = _link(tmp_path, "s1", "child-1.json")
    _write(tmp_path, "child-1", [_system(), _final(at=AT)])
    subagents_dir.chmod(mode)
    try:
        found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    finally:
        subagents_dir.chmod(0o755)
    assert found.ended is False and "subagents folder cannot be listed" in found.why

    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is True


def test_a_turn_with_no_tracking_place_is_ended(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is True and found.why == "turn ended"


def test_the_turn_end_lists_every_tracking_link_with_no_cap(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    names = [f"child-{n:02}.json" for n in range(65)]
    _link(tmp_path, "s1", *names)
    for n in range(65):
        _write(tmp_path, f"child-{n:02}", [_system(), _generic()])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and found.why == "65 subagents still to come back"


def test_a_subagents_own_subagent_holds_the_turn(tmp_path):
    _write(tmp_path, "s1", [_user(), _final()])
    _link(tmp_path, "s1", "child-1.json")
    _write(tmp_path, "child-1", [_system(), _final(at=AT)])
    _link(tmp_path, "child-1", "grand-1.json")
    _write(tmp_path, "grand-1", [_system(), _generic()])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and "still to come back" in found.why


def test_the_probe_shaped_parent_with_six_children(tmp_path):
    records = [_user()] + [_generic() for _ in range(43)] + [_final()]
    records += [_generic() for _ in range(8)] + [_final()]
    assert len(records) == 54
    _write(tmp_path, "s1", records)
    children = [f"child-{n}" for n in range(6)]
    _link(tmp_path, "s1", *[f"{child}.json" for child in children])
    for child in children:
        _write(tmp_path, child, [_system(), _generic()])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is False and found.why == "6 subagents still to come back"
    for child in children:
        _write(tmp_path, child, [_system(), _final(at=AT)])
    found = turn_end("antigravity", opening=OPENING, since=SINCE, root=tmp_path)
    assert found.ended is True
