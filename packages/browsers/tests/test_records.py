"""browsers' records: an open's record, the approval and the audit line, each read back
from what it writes, and each damaged form refused."""

from __future__ import annotations

import json

import pytest
from moxi.proc import ProcId

from moxi_browsers import records
from moxi_browsers.records import (
    Approval,
    AuditLine,
    Display,
    OpenRecord,
    Owner,
    RecordError,
)

AT = records.stamp(1_800_000_000.25)
AGENT = Owner(kind="agent", session="s-1", harness="claude", comms="writer",
              session_proc=ProcId(40, 1.5))


def live_record(**changes):
    values = dict(profile="work", generation="g-1", phase="live", command=ProcId(10, 2.0),
                  owner=AGENT, opened_at=AT, supervisor=ProcId(11, 3.0),
                  browser=ProcId(12, 4.0),
                  display=Display(provider="xvfb", proc=ProcId(13, 5.0),
                                  resources={"display": ":99"}),
                  endpoint="http://127.0.0.1:9222", live_at=AT)
    values.update(changes)
    return OpenRecord(**values)


def test_a_stamp_is_utc_and_reads_back():
    assert AT == "2027-01-15T08:00:00.250Z"
    assert records.stamp_seconds(AT) == 1_800_000_000.25
    for bad in ("2027-01-15T08:00:00", "yesterday", 5):
        with pytest.raises(RecordError):
            records.stamp_seconds(bad)


def test_an_open_record_reads_back_through_json():
    record = live_record()
    assert OpenRecord.from_dict(json.loads(json.dumps(record.to_dict()))) == record
    opening = OpenRecord(profile="work", generation="g-2", phase="opening",
                         command=ProcId(10, 2.0), owner=Owner(kind="person"), opened_at=AT)
    assert OpenRecord.from_dict(opening.to_dict()) == opening
    assert opening.to_dict()["supervisor"] is None


@pytest.mark.parametrize("change", [
    {"phase": "half-open"},
    {"generation": ""},
    {"live_at": ""},
    {"opened_at": "not a stamp"},
    {"owner": Owner(kind="person"), "endpoint": "http://127.0.0.1:9222"},
])
def test_an_open_record_out_of_shape_refuses(change):
    with pytest.raises(RecordError):
        live_record(**change)


@pytest.mark.parametrize("owner", [
    dict(kind="robot"),
    dict(kind="agent", session="s-1"),
    dict(kind="person", session="s-1"),
])
def test_an_owner_out_of_shape_refuses(owner):
    with pytest.raises(RecordError):
        Owner(**owner)


@pytest.mark.parametrize("damage", [
    lambda d: d.pop("owner"),
    lambda d: d.update(extra=1),
    lambda d: d.update(v=2),
    lambda d: d.update(v=True),
    lambda d: d.update(command=None),
    lambda d: d.update(browser={"pid": -1, "started": 1.0}),
    lambda d: d.update(browser={"pid": 5, "started": "then"}),
    lambda d: d.update(browser={"pid": True, "started": 1.0}),
    lambda d: d["display"].update(resources=["display"]),
    lambda d: d.update(endpoint=None),
])
def test_a_damaged_open_record_refuses(damage):
    stored = live_record().to_dict()
    damage(stored)
    with pytest.raises(RecordError):
        OpenRecord.from_dict(stored)


def test_an_approval_at_the_terminal():
    approval = Approval.at_terminal("moxi browsers clear work", "desk", 1_800_000_000.25)
    assert approval.pointer == f"terminal:desk@{AT}"
    assert Approval.from_dict(approval.to_dict()) == approval


def test_an_approval_of_a_request():
    approval = Approval(kind="request", pointer="comms:123", request="r-1",
                        words="yes, go ahead", answered_by="claude-app", answered_at=AT)
    assert Approval.from_dict(approval.to_dict()) == approval


@pytest.mark.parametrize("approval", [
    dict(kind="voice", pointer="x"),
    dict(kind="terminal", pointer="", command="moxi browsers clear work"),
    dict(kind="terminal", pointer=f"terminal:desk@{AT}"),
    dict(kind="terminal", pointer="comms:1", command="c"),
    dict(kind="terminal", pointer="terminal:desk@soon", command="c"),
    dict(kind="terminal", pointer=f"terminal:desk@{AT}", command="c", words="yes"),
    dict(kind="request", pointer="comms:1", request="r-1", words="yes"),
    dict(kind="request", pointer="comms:1", request="r-1", words="yes", answered_by="a",
         answered_at=AT, command="c"),
])
def test_an_approval_out_of_shape_refuses(approval):
    with pytest.raises(RecordError):
        Approval(**approval)


def test_an_audit_line_reads_back_from_its_line():
    line = AuditLine(at=AT, by=records.PERSON, act="clear", result="done", machine="desk",
                     profile="work",
                     approval=Approval.at_terminal("moxi browsers clear work", "desk",
                                                   1_800_000_000.25),
                     detail={"holds": ["h-1", "h-2"], "generation": "g-1", "count": 2,
                             "signed_in_by_hand": False})
    text = line.to_line()
    assert "\n" not in text
    assert AuditLine.from_line(text) == line
    assert json.loads(text)["detail"]["holds"] == ["h-1", "h-2"]


def test_an_agent_line_with_no_approval():
    line = AuditLine(at=AT, by="writer", act="open", result="refused", machine="desk",
                     session="s-1", harness="claude", profile="work",
                     url="https://example.com/")
    assert AuditLine.from_line(line.to_line()) == line


@pytest.mark.parametrize("change", [
    {"act": "delete"},
    {"result": "maybe"},
    {"by": ""},
    {"at": "today"},
    {"by": records.PERSON},
    {"detail": {"nested": {"a": 1}}},
    {"detail": {"ratio": 0.5}},
])
def test_an_audit_line_out_of_shape_refuses(change):
    values = dict(at=AT, by="writer", act="open", result="done", machine="desk")
    values.update(change)
    with pytest.raises(RecordError):
        AuditLine(**values)


def test_the_person_and_an_agent_keep_their_own_approvals():
    terminal = Approval.at_terminal("moxi browsers retire work", "desk", 1_800_000_000.25)
    request = Approval(kind="request", pointer="comms:1", request="r-1", words="yes",
                       answered_by="claude-app", answered_at=AT)
    base = dict(at=AT, act="retire", result="done", machine="desk", profile="work")
    AuditLine(**base, by="writer", approval=request)
    for by, approval in (("writer", terminal), (records.PERSON, request),
                         (records.UNKNOWN, request)):
        with pytest.raises(RecordError):
            AuditLine(**base, by=by, approval=approval)


@pytest.mark.parametrize("text", ["not json", "[]", json.dumps({"v": 1})])
def test_a_damaged_audit_line_refuses(text):
    with pytest.raises(RecordError):
        AuditLine.from_line(text)
