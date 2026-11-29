"""rounds' part of the connector's `startup` tool: `operator_items()` in the read API, the
seam the `questions` section reads, and the provider that declares the section, reached
through `moxi.modules.load` only, its lines and counts, its redaction and path cut, and
the section off when either can't run."""

from __future__ import annotations

import ast
import random
import string
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_rounds import api, asking, listing, log, opening

HOST = modules.load("connector", interface=2)
if not HOST.ok:
    pytest.skip(f"the connector module is not installed: {HOST.reason}",
                allow_module_level=True)
API = HOST.api

from moxi_rounds import connector  # noqa: E402 - after the skip above

PACKAGE = Path(__file__).resolve().parents[1]
A = "proj-a/a-round"
B = "proj-a/b-round"
C = "proj-b/c-round"
T1, T2, T3, T4 = (f"2026-01-02T03:04:0{second}Z" for second in range(1, 5))
NOW = "2026-01-05T03:04:01Z"
ITEM_KEYS = {"project", "round", "id", "text", "at", "kind", "blocks", "options",
             "lean", "asked_by", "from", "asked_at", "put", "since", "replied"}


def plain(text: str, *, between=None) -> str:
    """A redaction that changes nothing but runs `between`, as `chat_redact` does."""
    return text if between is None else between(text)


def item(round_, id_, text="Which way?", at=T1, project=None):
    return {"project": project or (round_ or "").partition("/")[0], "round": round_,
            "id": id_, "text": text, "at": at}


def found(open_=(), decisions=(), *, waits=0, misfiled=0, not_shown=0, unreadable=0):
    return {"open": list(open_), "decisions": list(decisions), "waits": waits,
            "jobs": [{} for _ in range(waits - misfiled)],
            "not_shown": not_shown, "unreadable": unreadable}


def token(seed: int = 1) -> str:
    """A made-up GitHub token, of the shape the chat redaction finds."""
    pick = random.Random(seed)
    return "ghp_" + "".join(pick.choice(string.ascii_letters + string.digits)
                            for _ in range(36))


def questions(items=None, **kw):
    """A provider state over `items` with the real redaction, ages read at `NOW`."""
    return connector.Questions(API, items=lambda: items or found(), now=lambda: NOW, **kw)


# -- the seam: operator_items() -----------------------------------------------------------

class _Waiting:
    def __init__(self, data):
        self._data = data

    def data(self):
        return self._data


def test_operator_items_reads_the_waiting_list_with_git_off(monkeypatch):
    asked = []
    question = {"holder": A, "id": "Q1", "text": "Which way?", "from": "comms:1",
                "blocks": "all", "state": "open", "by": "scout", "at": T1,
                "options": [{"key": "a", "text": "First"}],
                "prepared": {"current": True, "recommend": "a"},
                "put": ["comms:2"],
                "since": {"count": 1, "newest": [{"holder": A, "id": "C1"}]},
                "replied": {"record": "comms:8"}}
    listed = {
        "computed": NOW, "project": None,
        "open": [question, {**question, "holder": "proj-b", "id": "P1", "at": T2}],
        "answered": [{**question, "id": "Q3", "answered": {"record": "comms:9"}}],
        "parked": [{**question, "id": "Q2", "state": "parked"}],
        "waits": [{"round": A, "id": "B1.W1", "text": "Choose a name", "at": T2},
                  {"round": C, "id": "B1.W2", "text": "Approve access", "at": T3},
                  {"round": A, "id": "B1.M3", "text": "Fix the parser", "at": T4}],
        "misfiled": [{"round": C, "id": "B2.W1", "text": "Fix the docs", "at": T4}],
        "decisions": [{**question, "id": "B1.M1", "weight": "major", "at": T3},
                      {**question, "id": "B1.M2", "weight": "minor"}],
        "not_shown": [{"project": "proj-a", "rows": [{"id": "C1"}, {"id": "C2"}]},
                      {"project": "proj-b", "rows": [{"id": "S1"}]}],
        "builds": [{"round": A}],
        "unreadable": ["one log", "another"], "no_folder": []}

    def waiting(*args, **kwargs):
        asked.append((args, kwargs))
        return _Waiting(listed)

    monkeypatch.setattr(listing, "waiting", waiting)

    got = api.operator_items()

    assert asked == [((), {"refresh": False, "read_git": False})]
    assert set(got) == {"open", "decisions", "waits", "not_shown", "unreadable",
                        "jobs", "answered", "owed"}
    assert got["open"] == [
        {"project": "proj-a", "round": A, "id": "Q1", "text": "Which way?", "at": T1,
         "kind": "question", "blocks": "all",
         "options": [{"key": "a", "line": "First"}], "lean": "a",
         "asked_by": "scout", "from": "comms:1", "asked_at": T1,
         "put": ["comms:2"],
         "since": question["since"], "replied": {"record": "comms:8"}},
        {"project": "proj-b", "round": None, "id": "P1", "text": "Which way?", "at": T2,
         "kind": "question", "blocks": "all",
         "options": [{"key": "a", "line": "First"}], "lean": "a",
         "asked_by": "scout", "from": "comms:1", "asked_at": T2,
         "put": ["comms:2"],
         "since": question["since"], "replied": {"record": "comms:8"}}]
    assert got["decisions"] == [
        {"project": "proj-a", "round": A, "id": "B1.M1", "text": "Which way?", "at": T3}]
    assert got["jobs"] == [
        {"holder": A, "id": "B1.W1", "text": "Choose a name", "at": T2},
        {"holder": C, "id": "B1.W2", "text": "Approve access", "at": T3},
        {"holder": A, "id": "B1.M3", "text": "Fix the parser", "at": T4}]
    assert got["answered"] == [
        {"project": "proj-a", "round": A, "id": "Q3", "text": "Which way?", "at": T1}]
    assert (got["waits"], got["not_shown"], got["unreadable"], got["owed"]) == (4, 3, 2, 2)


@pytest.fixture
def rounds(tmp_path, add_project, capsys, monkeypatch):
    """Two projects, three rounds, open questions in two of them and one on a project's
    own list. Ages are read at `NOW`."""
    add_project("proj-a", notes_root=tmp_path / "notes-a")
    add_project("proj-b", notes_root=tmp_path / "notes-b")
    for name in (A, B, C):
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix", at=T1)
    for target, text, at in ((A, "Should search read archived notes?", T1),
                             (A, "Is the index rebuilt at start?", T2),
                             (C, "Does the page keep its filter?", T3),
                             ("proj-a", "Is a project list read first?", T4)):
        asking.ask(target, text, by="scout", origin="comms:11", at=at)
    capsys.readouterr()
    real = log.stamp
    monkeypatch.setattr(log, "stamp", lambda when_s=None: NOW if when_s is None
                        else real(when_s))
    return tmp_path


def everything(root: Path) -> dict:
    return {str(path): (path.read_bytes(), path.stat().st_mtime_ns)
            for root_dir in {root, Path.home()} for path in sorted(root_dir.rglob("*"))
            if path.is_file()}


def test_operator_items_from_the_rounds_runs_no_process_and_writes_nothing(
        rounds, monkeypatch):
    api.operator_items()           # the index brought up once, as any read may leave it
    before = everything(rounds)

    def refused(*args, **kwargs):
        raise AssertionError("operator_items ran a process")

    monkeypatch.setattr(subprocess.Popen, "__init__", refused)
    got = api.operator_items()

    assert everything(rounds) == before
    assert all(set(one) == ITEM_KEYS for one in got["open"])
    assert sorted((one["round"], one["id"]) for one in got["open"] if one["round"]) == [
        (A, "Q1"), (A, "Q2"), (C, "Q1")]
    assert [(one["project"], one["id"]) for one in got["open"]
            if one["round"] is None] == [("proj-a", "P1")]
    assert got["decisions"] == []
    assert got["jobs"] == [] and got["answered"] == [] and got["owed"] == 0
    assert (got["waits"], got["not_shown"], got["unreadable"]) == (0, 0, 0)


# -- the section's lines ----------------------------------------------------------------

def test_the_lines_count_then_name_the_rounds_then_show_the_newest():
    got = found([item(A, "Q1", "First?", T1), item(A, "Q2", "Second?", T3),
                 item(B, "Q1", "Third?", T2)],
                [item(B, "B1.M1", "Keep the flag?", T4)])

    lines, unscanned = connector.section_lines(got, NOW, plain)

    assert unscanned == 0
    assert lines == [
        "3 questions and 1 decision wait on you.",
        "Questions: a-round 2, b-round 1.",
        "Decisions: b-round 1.",
        "b-round B1.M1, 2 days ago: Keep the flag?",
        "a-round Q2, 2 days ago: Second?",
        "b-round Q1, 2 days ago: Third?"]


def test_the_startup_lines_ignore_the_open_questions_extra_fields():
    plain_item = item(A, "Q1", "Which way?", T1)
    enriched = {**plain_item, "kind": "question", "blocks": ["B2"],
                "options": [{"key": "a", "line": "First"}], "lean": "a",
                "asked_by": "scout", "from": "comms:1", "asked_at": T1,
                "put": ["comms:2"], "since": None, "replied": None}

    before, _ = connector.section_lines(found([plain_item]), NOW, plain)
    after, _ = connector.section_lines(found([enriched]), NOW, plain)

    assert after == before


def test_a_round_carries_its_project_only_when_two_projects_have_items():
    got = found([item(A, "Q1"), item(C, "Q1"), item(None, "P1", project="proj-a")])

    lines, _ = connector.section_lines(got, NOW, plain)

    assert lines[0] == "3 questions and no decisions wait on you."
    assert lines[1] == f"Questions: proj-a 1, {A} 1, {C} 1."
    assert lines[2].startswith(f"{A} Q1, ")


def test_with_nothing_waiting_one_line_says_so():
    lines, _ = connector.section_lines(found(), NOW, plain)
    assert lines == ["No questions or decisions wait on you in rounds."]


@pytest.mark.parametrize("count,said", [(1, "1 round log couldn't be read"),
                                        (2, "2 round logs couldn't be read")])
def test_logs_that_couldnt_be_read_get_a_line(count, said):
    lines, _ = connector.section_lines(found(unreadable=count), NOW, plain)
    assert lines == ["No questions or decisions wait on you in rounds.",
                     f"{said}, so this list may be short."]


@pytest.mark.parametrize("waits,misfiled,not_shown,said", [
    (26, 0, 3, "Also 26 waits, which may include agents' own work, and 3 rulings not yet "
                "shown to you."),
    (1, 0, 1, "Also 1 wait, which may be an agent's own work, and 1 ruling not yet shown "
              "to you."),
    (26, 20, 0, "Also 26 waits, which may include agents' own work (20 marked as such)."),
    (26, 26, 0, "Also 26 waits, all marked as agents' own work."),
    (1, 1, 0, "Also 1 wait, marked as an agent's own work."),
    (0, 0, 4, "Also 4 rulings not yet shown to you.")])
def test_waits_and_rulings_not_shown_get_one_line_after_the_counts(
        waits, misfiled, not_shown, said):
    got = found([item(A, "Q1", "First?", T1)], [item(B, "B1.M1", "Keep it?", T2)],
                waits=waits, misfiled=misfiled, not_shown=not_shown, unreadable=1)

    lines, _ = connector.section_lines(got, NOW, plain)

    assert lines == [
        "1 question and 1 decision wait on you.",
        said,
        "Questions: a-round 1.",
        "Decisions: b-round 1.",
        "1 round log couldn't be read, so this list may be short.",
        "b-round B1.M1, 2 days ago: Keep it?"]


def test_with_only_waits_the_line_follows_the_none_line():
    lines, _ = connector.section_lines(found(waits=3), NOW, plain)
    assert lines == ["No questions or decisions wait on you in rounds.",
                     "Also 3 waits, which may include agents' own work."]


def test_the_wait_count_line_stays_within_the_section_bound():
    lines, _ = connector.section_lines(
        found(waits=9999, misfiled=8888, not_shown=9999), NOW, plain)

    assert len(lines[1]) <= connector.LINE_MAX_CHARS


def test_the_lines_stop_at_six_and_each_at_200_characters():
    many = [item(f"proj-a/round-{n:02d}-{'x' * 20}", "Q1", "y" * 300, at=T1)
            for n in range(12)]

    lines, _ = connector.section_lines(found(many), NOW, plain)

    assert len(lines) == connector.SECTION_MAX_LINES
    assert all(len(line) <= connector.LINE_MAX_CHARS for line in lines)
    assert lines[1].startswith("Questions: round-00-") and lines[1].endswith(" more.")
    assert lines[2].endswith(connector.CUT)


def test_a_line_that_comes_back_unscanned_is_dropped_and_counted():
    def redact(text, *, between=None):
        return connector.UNSCANNED if "Second" in text else text

    got = found([item(A, "Q1", "First?", T1), item(A, "Q2", "Second?", T2)])

    lines, unscanned = connector.section_lines(got, NOW, redact)

    assert unscanned == 1
    assert not any("Second" in line for line in lines)
    assert lines[-1] == "a-round Q1, 3 days ago: First?"


# -- redaction and the path cut ----------------------------------------------------------

def test_a_local_path_in_a_question_is_cut_and_a_key_is_redacted():
    planted = token()
    got = found([item(A, "Q1", "Is /home/you/work/plans/search-plan.md\nstill right?",
                      T2),
                 item(A, "Q2", f"May the key {planted} go in the config?", T1)])
    state = questions(got)
    state.env = {"HOME": "/home/you"}

    reading = state.read()

    assert reading.state == "ok"
    text = "\n".join(reading.lines)
    assert "a-round Q1, 2 days ago: Is search-plan.md still right?" in reading.lines
    assert "/home/you" not in text and "plans/" not in text
    assert planted not in text and "[REDACTED:" in text
    assert reading.counts == {"questions": 2, "decisions": 0, "waits": 0,
                              "misfiled": 0, "not_shown": 0, "unreadable": 0}


def _missing(name):
    real = modules.load

    def load(asked, *, interface=None):
        if asked == name:
            return SimpleNamespace(ok=False, api=None, state="missing", reason="")
        return real(asked, interface=interface)

    return load


@pytest.mark.parametrize("name,why", [("sessions", connector.NO_CUT),
                                      ("secrets", connector.NO_SECRETS)])
def test_without_sessions_or_secrets_the_section_is_off(monkeypatch, name, why):
    monkeypatch.setattr(connector.modules, "load", _missing(name))
    state = questions(found([item(A, "Q1")]))

    reading = state.read()

    assert (reading.state, reading.why, tuple(reading.lines)) == ("off", why, ())
    [row] = state.status()
    assert row[:2] == ("questions", "warn") and why in row[2]


def test_a_reading_counts_the_waits_and_the_rulings_not_shown():
    state = questions(found([item(A, "Q1")], waits=5, misfiled=2, not_shown=2,
                            unreadable=1))
    state.env = {"HOME": "/home/you"}

    reading = state.read()

    assert reading.counts == {"questions": 1, "decisions": 0, "waits": 5,
                              "misfiled": 2, "not_shown": 2, "unreadable": 1}
    assert reading.lines[1] == ("Also 5 waits, which may include agents' own work "
                                "(2 marked as such), "
                                "and 2 rulings not yet shown to you.")


def test_a_redaction_that_breaks_mid_read_leaves_the_section_off():
    def broken(text, *, between=None):
        if text:
            raise RuntimeError("the set fell over")
        return text

    state = questions(found([item(A, "Q1")]), secrets=lambda: broken)

    reading = state.read()

    assert (reading.state, reading.why) == ("off", connector.NO_SECRETS)


def test_a_read_from_the_rounds_holds_their_items(rounds):
    reading = connector.Questions(API, now=lambda: NOW).read()

    assert reading.state == "ok"
    assert reading.counts == {"questions": 4, "decisions": 0, "waits": 0,
                              "misfiled": 0, "not_shown": 0, "unreadable": 0}
    assert reading.lines[0] == "4 questions and no decisions wait on you."
    assert reading.lines[1] == f"Questions: {A} 2, proj-a 1, {C} 1."
    assert reading.lines[2] == "proj-a P1, 2 days ago: Is a project list read first?"


# -- the provider ------------------------------------------------------------------------

def test_the_entry_is_named_for_rounds_and_declares_the_questions_section():
    from importlib.metadata import entry_points

    [entry] = [e for e in entry_points(group=API.GROUP) if e.name == "rounds"]
    assert entry.value == "moxi_rounds.connector:PROVIDER"
    assert entry.dist.name == "moxi-rounds"
    provider = entry.load()
    assert provider is connector.PROVIDER and isinstance(provider, API.Provider)
    assert [tool.name for tool in provider.tools] == ["open_questions"]
    section = provider.section
    assert (section.kind, section.title) == ("questions", "Questions and decisions for you")
    assert API.section_problem(section) is None
    assert section.kind in API.SECTION_KINDS


def test_the_connector_extra_alone_brings_the_host_secrets_and_sessions():
    import re
    from importlib import metadata

    def parsed(text):
        # One Requires-Dist line: a name, maybe [extras], specifiers, and then
        # "; extra == '<name>'" when an extra brings it. Any other marker fails the test,
        # so a line this reading can't judge is never skipped by mistake.
        spec, _, marker = text.partition(";")
        name, extras = re.match(r"\s*([A-Za-z0-9._-]+)\s*(?:\[([^\]]*)\])?", spec).groups()
        extras = {e.strip() for e in (extras or "").split(",") if e.strip()}
        if not marker.strip():
            return name, extras, None
        found = re.fullmatch(r"""\s*extra\s*==\s*(['"])([^'"]+)\1\s*""", marker)
        assert found, f"a marker this test does not read: {marker!r}"
        return name, extras, found.group(2)

    def brought(extra, seen=frozenset()):
        out = {}
        for text in metadata.requires("moxi-rounds") or []:
            name, extras, of = parsed(text)
            if of != extra:
                continue
            if name == "moxi-rounds":
                for inner in extras - seen:
                    out.update(brought(inner, seen | {extra}))
            else:
                out[name] = extras
        return out

    got = brought("connector")
    assert {"moxi-connector", "python-stdnum", "moxi-sessions"} <= set(got)
    assert "personal-data" in got.get("moxi-secrets", set())


def test_the_status_row_says_the_section_reads(monkeypatch):
    state, _provider = connector.build(API, now=lambda: NOW)
    [row] = state.status()
    assert row[:2] == ("questions", "ok")


def test_with_only_interface_1_the_provider_gives_no_section_and_says_why():
    state, provider = connector.build(API, interface=1)

    assert provider.section is None
    assert [tool.name for tool in provider.tools] == ["open_questions"]
    [row] = state.status()
    assert row[:2] == ("questions", "warn") and "0.1.1" in row[2]


def test_rounds_reaches_the_host_only_through_moxi_modules_load():
    for path in (PACKAGE / "src" / "moxi_rounds").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            assert not any(n.startswith("moxi_connector") for n in names), path
    assert connector._interface() == (API, 2)
