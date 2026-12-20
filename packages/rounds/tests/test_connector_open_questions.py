"""rounds' read-only `open_questions` connector tool."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from moxi import modules
from moxi import times as moxi_times
from moxi_dev.testing import time_settings

from moxi_rounds import api, asking, asks, connector, opening
from connector_kit import call

API = modules.load("connector", interface=2).api
A = "proj-a/a-round"
B = "proj-a/b-round"
C = "proj-b/c-round"
T1 = "2026-01-02T03:04:01Z"
T2 = "2026-01-02T04:04:01Z"
T3 = "2026-01-02T05:04:01Z"
NOW = "2026-01-02T12:04:01Z"


def plain(text: str, *, between=None) -> str:
    return text if between is None else between(text)


def cut(text: str, env=None) -> str:
    return text


def question(holder=A, key="Q1", *, text="Which base should we use?", at=T1,
             blocks="none", options=(), lean=None, origin="comms:11", put=(),
             since=(), replied=None, by="scout", see=()):
    prepared = None if lean is None else {"current": True, "recommend": lean}
    return {"project": holder.partition("/")[0], "round": holder if "/" in holder else None,
            "id": key, "text": text, "at": at, "blocks": blocks,
            "options": [{"key": option_key, "text": line}
                        for option_key, line in options],
            "prepared": prepared, "by": by, "from": origin, "put": list(put),
            "since": {"count": len(since), "newest": [
                {"holder": ruling_holder, "id": ruling_id}
                for ruling_holder, ruling_id in since]},
            "replied": None if replied is None else {"record": replied},
            "see": list(see)}


def decision(holder=A, key="B1.M1", *, text="Keep the switch?", at=T1):
    return {"project": holder.partition("/")[0], "round": holder, "id": key,
            "text": text, "at": at}


def job(holder=A, key="B1.W1", *, text="Approve access", at=T1):
    return {"holder": holder, "id": key, "text": text, "at": at}


def found(open_=(), decisions=(), jobs=(), *, unreadable=0):
    return {"open": list(open_), "decisions": list(decisions), "jobs": list(jobs),
            "answered": [], "owed": 0, "waits": len(jobs),
            "unreadable": unreadable}


def built(items, *, now=NOW, redact=plain, **more):
    more.setdefault("notes", lambda: None)
    return connector.build(API, items=lambda: items, now=lambda: now,
                           secrets=lambda: redact, sessions=lambda: cut, **more)


def answer(items, args=None, **kw):
    """One schema- and render-checked `open_questions` answer."""
    _state, provider = built(items, **kw)
    return call(provider, connector.TOOL, args)[0]


def test_the_tool_is_read_only_bounded_and_has_the_exact_description():
    state, provider = built(found())
    tool = next(one for one in provider.tools if one.name == "open_questions")

    assert tool.name == "open_questions" and tool.description == connector.DESCRIPTION
    assert "If this connector also offers answer" in tool.description
    assert "read-back" not in tool.description
    assert tool.annotations == {"readOnlyHint": True, "destructiveHint": False,
                                "idempotentHint": True, "openWorldHint": False}
    assert tool.output_schema is connector.TOOL_OUTPUT
    assert isinstance(state.limit, API.Limit)
    assert tool.input_schema["properties"]["limit"] == {
        "type": "integer", "minimum": 1, "maximum": 30, "default": 8,
        "description": "How many items to return."}


def test_renders_cover_exactly_the_tools_with_output_schemas():
    expected = {tool.name for tool in connector.PROVIDER.tools
                if tool.output_schema is not None}
    assert set(connector.RENDERS) == expected


def test_with_nothing_the_counts_and_text_say_so():
    result = answer(found())

    assert result.structured["counts"] == {"questions": 0, "decisions": 0, "jobs": 0,
                                           "switches": 0}
    assert result.structured["items"] == [] and result.structured["more"] == 0
    assert result.text.splitlines()[1] == "Nothing waits on you."


def test_each_kind_carries_its_fields_and_the_shown_zone_offset():
    time_settings("Asia/Kolkata", "24-hour")
    q = question(options=(("a", "First"), ("b", "Second")), lean="b",
                 blocks=["B2", "B4"], since=((A, "C2"),), replied="comms:19")
    result = answer(found([q], [decision()], [job()]))

    question_item, decision_item, job_item = result.structured["items"]
    assert [one["kind"] for one in result.structured["items"]] == [
        "question", "decision", "job"]
    assert question_item["holder"] == A and question_item["blocks"] == ["B2", "B4"]
    assert question_item["options"] == [{"key": "a", "line": "First"},
                                         {"key": "b", "line": "Second"}]
    assert question_item["lean"] == "b" and question_item["asked_by"] == "scout"
    assert question_item["from"] == "comms:11"
    assert question_item["asked_at"].endswith("+05:30")
    assert question_item["asked_at_shown"] == moxi_times.moment(T1)
    assert decision_item["holder"] == A and decision_item["blocks"] is None
    assert job_item["holder"] == A and job_item["asked_by"] is None
    assert result.structured["counts"] == {"questions": 1, "decisions": 1, "jobs": 1,
                                           "switches": 0}


def test_questions_that_hold_more_stages_come_first_then_each_kind_oldest_first():
    rows = [question(key="Q4", blocks="none", at=T1),
            question(key="Q3", blocks=["B2", "B3", "B4"], at=T2),
            question(key="Q2", blocks=["B2"], at=T1),
            question(key="Q1", blocks=["B2", "B3", "B4"], at=T1)]
    result = answer(found(rows, [decision(key="B1.M2", at=T2),
                                 decision(key="B1.M1", at=T1)],
                          [job(key="B1.W2", at=T2), job(key="B1.W1", at=T1)]),
                    {"limit": 20})

    assert [one["id"] for one in result.structured["items"]] == [
        "Q1", "Q3", "Q2", "Q4", "B1.M1", "B1.M2", "B1.W1", "B1.W2"]


def test_limit_cuts_the_items_and_counts_everything_in_more():
    rows = [question(key=f"Q{n}", at=f"2026-01-02T03:{n:02d}:01Z")
            for n in range(1, 7)]
    result = answer(found(rows), {"limit": 2})

    assert [one["id"] for one in result.structured["items"]] == ["Q1", "Q2"]
    assert result.structured["more"] == 4
    assert result.text.endswith("And 4 more. Ask for one round or project to see them.")


def test_question_option_and_whole_text_caps_end_with_an_ellipsis():
    large = [question(key=f"Q{n}", text="q" * 350,
                      options=(("a", "o" * 200), ("b", "p" * 200),
                               ("c", "r" * 200), ("d", "s" * 200)))
             for n in range(1, 20)]
    result = answer(found(large), {"limit": 19})
    first = result.structured["items"][0]

    assert len(first["text"]) == 300 and first["text"].endswith("…")
    assert all(len(option["line"]) == 160 and option["line"].endswith("…")
               for option in first["options"])
    assert len(result.text) <= 6000 and result.structured["more"] > 0
    assert result.text.endswith("Ask for one round or project to see them.")


def test_since_and_an_unpaired_reply_are_shown():
    q = question(since=(("proj-a/earlier", "C3"), ("proj-a", "S2")),
                 replied="comms:20")
    q["since"]["count"] = 4
    result = answer(found([q]))

    assert result.structured["items"][0]["since"] == ["earlier C3", "proj-a S2"]
    assert result.structured["items"][0]["since_more"] == 2
    assert "you replied (comms:20); not yet paired" in result.text
    assert "ruled since it was asked: earlier C3, proj-a S2 (and 2 more)" in result.text


@pytest.mark.parametrize(("args", "ids"), [
    ({"project": "proj-b"}, ["Q3", "B1.M2", "B1.W2"]),
    ({"round": B}, ["Q2", "B1.M1", "B1.W1"]),
    ({"message": "22"}, ["Q1", "Q2"]),
])
def test_project_round_and_message_filters(args, ids):
    questions = [question(A, "Q1", origin="comms:22"),
                 question(B, "Q2", put=("comms:22",)), question(C, "Q3")]
    decisions = [decision(B, "B1.M1"), decision(C, "B1.M2")]
    jobs = [job(B, "B1.W1"), job(C, "B1.W2")]

    result = answer(found(questions, decisions, jobs), args)

    assert [one["id"] for one in result.structured["items"]] == ids


def test_message_filter_finds_a_question_put_by_asks(
        tmp_path, add_project, capsys, monkeypatch):
    add_project("proj-a", notes_root=tmp_path / "notes-a")
    opening.open_round(A, description="a placeholder round", by="planner",
                       flow="fix", at=T1)
    asking.ask(A, "Which base should we use?", by="scout", origin="comms:11",
               blocks="none", at=T1)
    plan = asks.prepare({"sender": "scout", "ask": [], "asks": [f"{A}:Q1"],
                         "on": A, "folder": None})["plan"]
    assert asks.record(plan, "22")["failed"] is None
    capsys.readouterr()
    monkeypatch.setattr(connector.log, "stamp", lambda when_s=None: NOW)

    result = answer(api.operator_items(), {"message": "22"})

    assert [one["id"] for one in result.structured["items"]] == ["Q1"]
    [item] = result.structured["items"]
    assert item["from"] == "comms:11" and item["asked_by"] == "scout"


def test_an_unreadable_log_is_counted_and_said():
    result = answer(found([question()], unreadable=2))

    assert result.structured["unreadable"] == 2
    assert "2 round logs couldn't be read, so this may be short." in result.text


def test_a_redaction_failure_refuses_and_returns_no_items():
    def broken(text, *, between=None):
        raise RuntimeError("the sets are off")

    result = answer(found([question()]), redact=broken)

    assert result.refusal == "redaction-off" and result.is_error
    assert set(result.structured) == {"refusal", "message"}


def test_the_tool_reads_the_operator_items_once_and_runs_no_process(monkeypatch):
    asked = []

    def items():
        asked.append(True)
        return found([question()])

    def refused(*args, **kwargs):
        raise AssertionError("open_questions ran a process")

    monkeypatch.setattr(subprocess.Popen, "__init__", refused)
    _state, provider = connector.build(API, items=items, now=lambda: NOW,
                                       secrets=lambda: plain, sessions=lambda: cut)
    result, _fields = call(provider, connector.TOOL, {})

    assert not result.is_error and asked == [True]


# -- references --------------------------------------------------------------------------

def test_an_item_carries_its_references_and_the_text_shows_them_after_the_options():
    q = question(options=(("a", "First"), ("b", "Second")),
                 see=("file:design.md#rule", "comms:41"))
    result = answer(found([q], [decision()], [job()]))

    question_item, decision_item, job_item = result.structured["items"]
    assert question_item["see"] == [{"pointer": "file:design.md#rule", "note": None},
                                    {"pointer": "comms:41", "note": None}]
    assert question_item["from_note"] is None
    assert decision_item["see"] == job_item["see"] == []
    assert decision_item["from_note"] is job_item["from_note"] is None
    lines = result.text.splitlines()
    at = lines.index("  a) First   b) Second")
    assert lines[at + 1] == "  see: file:design.md#rule comms:41"
    assert "  see:" not in "\n".join(lines[at + 2:])
    assert set(connector._ITEM["required"]) >= {"see", "from_note"}


def test_the_description_says_how_references_are_opened():
    assert "An item's see lists references for the question" in connector.DESCRIPTION
    assert "with read_note at that note" in connector.DESCRIPTION
    assert "<session id>@<UTC time>, with read_session" in connector.DESCRIPTION


@pytest.fixture
def notes_tree(tmp_path):
    """A notes root holding a project's rounds folder with the round `a-round`, and a
    folder outside the root."""
    root = tmp_path / "notes"
    round_dir = root / "proj-a" / "rounds" / "a-round"
    (round_dir / "versions").mkdir(parents=True)
    (tmp_path / "elsewhere" / "a-round").mkdir(parents=True)
    return root, round_dir, tmp_path / "elsewhere" / "a-round"


def noted(item, *, root, round_dir, redact=plain):
    asked = []

    def rounds(holder):
        asked.append(holder)
        return round_dir

    result = answer(found([item]), notes=lambda: str(root), rounds=rounds, redact=redact)
    return result.structured["items"][0], asked


def test_a_file_reference_of_a_round_question_notes_its_path_under_the_root(notes_tree):
    root, round_dir, _elsewhere = notes_tree
    q = question(origin="file:design.md#why",
                 see=("file:versions/design-v1.md#rule", "comms:41",
                      "0a1b2c3d@2026-01-02T03:04Z", "https://example.org/a"))

    item, asked = noted(q, root=root, round_dir=round_dir)

    assert item["from_note"] == "proj-a/rounds/a-round/design.md"
    assert [one["note"] for one in item["see"]] == [
        "proj-a/rounds/a-round/versions/design-v1.md", None, None, None]
    assert asked == [A]


def test_a_round_dir_outside_the_root_gives_no_note(notes_tree):
    root, _round_dir, elsewhere = notes_tree
    q = question(origin="file:design.md#why", see=("file:design.md#rule",))

    item, _asked = noted(q, root=root, round_dir=elsewhere)

    assert item["from_note"] is None and item["see"][0]["note"] is None


def test_a_link_out_of_the_root_gives_no_note(notes_tree):
    root, round_dir, elsewhere = notes_tree
    (elsewhere / "secret.md").write_text("x")
    try:
        (round_dir / "linked.md").symlink_to(elsewhere / "secret.md")
    except OSError:
        pytest.skip("this system makes no symlink here")
    q = question(see=("file:linked.md#x",))

    item, _asked = noted(q, root=root, round_dir=round_dir)

    assert item["see"][0]["note"] is None


def test_without_notes_no_reference_has_a_note(notes_tree):
    _root, round_dir, _elsewhere = notes_tree
    q = question(origin="file:design.md#why", see=("file:design.md#rule",))

    result = answer(found([q]), notes=lambda: None, rounds=lambda holder: round_dir)

    [item] = result.structured["items"]
    assert item["from_note"] is None and item["see"][0]["note"] is None


def test_a_path_the_redaction_would_change_gives_no_note(notes_tree):
    root, round_dir, _elsewhere = notes_tree
    q = question(see=("file:design.md#rule", "file:secret-design.md#x"))

    def redact(text, *, between=None):
        text = text if between is None else between(text)
        return text.replace("secret", "[REDACTED]")

    item, _asked = noted(q, root=root, round_dir=round_dir, redact=redact)

    assert [one["note"] for one in item["see"]] == [
        "proj-a/rounds/a-round/design.md", None]
    assert item["see"][1]["pointer"] == "file:[REDACTED]-design.md#x"


def test_a_projects_question_has_no_note(notes_tree):
    root, round_dir, _elsewhere = notes_tree
    q = question(holder="proj-a", origin="file:design.md#why",
                 see=("file:design.md#rule",))

    item, asked = noted(q, root=root, round_dir=round_dir)

    assert item["from_note"] is None and item["see"][0]["note"] is None
    assert asked == []


def test_the_root_is_read_once_per_call(notes_tree):
    root, round_dir, _elsewhere = notes_tree
    reads = []

    def notes():
        reads.append(True)
        return str(root)

    items = [question(key=f"Q{n}", see=("file:design.md#rule",)) for n in (1, 2, 3)]
    answer(found(items), notes=notes, rounds=lambda holder: round_dir)

    assert reads == [True]


def test_note_of_writes_slashes_and_refuses_the_root_itself(tmp_path):
    root = tmp_path / "notes"
    (root / "r").mkdir(parents=True)

    assert connector.note_of("file:a/b.md#x", root / "r", str(root)) == "r/a/b.md"
    assert connector.note_of("comms:1", root / "r", str(root)) is None
    assert connector.note_of("file:a.md#x", None, str(root)) is None
    assert connector.note_of("file:a.md#x", root / "r", None) is None


def test_a_reference_does_not_match_the_message_filter():
    q = question(origin="comms:11", see=("comms:77",))

    result = answer(found([q]), {"message": "77"})

    assert result.structured["items"] == []


def test_the_real_notes_root_and_round_lookup_give_each_note(
        add_project, capsys, monkeypatch):
    root = Path.home() / "notes"
    add_project("proj-a", notes_root=root)
    opening.open_round(A, description="a placeholder round", by="planner",
                       flow="fix", at=T1)
    asking.ask(A, "Which base should we use?", by="scout", origin="file:design.md#why",
               blocks="none", see=["file:versions/design-v1.md#rule", "comms:41"], at=T1)
    capsys.readouterr()
    monkeypatch.setattr(connector.log, "stamp", lambda when_s=None: NOW)

    _state, provider = connector.build(API, items=api.operator_items, now=lambda: NOW,
                                       secrets=lambda: plain, sessions=lambda: cut)
    result, _fields = call(provider, connector.TOOL, {})

    assert connector.notes_root() == os.path.realpath(root)
    [item] = result.structured["items"]
    assert item["from_note"] == "rounds/a-round/design.md"
    assert [one["note"] for one in item["see"]] == [
        "rounds/a-round/versions/design-v1.md", None]


def test_the_provider_acts_as_no_identity_only_where_the_host_reads_it(monkeypatch):
    """Its tools and section are the same whatever the grant, so it says `identity="none"`
    to a host offering interface 8, and says nothing to an older one."""
    import importlib
    from types import SimpleNamespace

    from moxi import modules as moxi_modules

    provider_module = importlib.import_module("moxi_rounds.connector")

    def provider():
        got = provider_module.build()
        return got[1] if isinstance(got, tuple) else got

    assert provider().identity == "none"
    real = moxi_modules.load
    monkeypatch.setattr(moxi_modules, "load", lambda name, interface=None: (
        SimpleNamespace(ok=False) if interface == 8 else real(name, interface=interface)))
    assert provider().identity is None
