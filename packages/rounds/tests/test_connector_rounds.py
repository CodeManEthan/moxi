"""rounds' read-only `list_rounds` and `show_round` connector tools."""

from __future__ import annotations

import subprocess

import pytest
from moxi import modules

from moxi_rounds import (asking, checking, connector, listing, log, opening, paths,
                         ruling, showing)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.cli import main
from connector_kit import call

API = modules.load("connector", interface=2).api
A = "proj-a/a-round"
B = "proj-a/b-round"
C = "proj-b/c-round"
T1, T2, T3 = (f"2026-01-02T03:04:0{second}Z" for second in range(1, 4))
NOW = "2026-01-05T03:04:01Z"
BASE = "0" * 40
TIP = "1" * 40


def plain(text: str, *, between=None) -> str:
    return text if between is None else between(text)


def cut(text: str, env=None) -> str:
    return text.replace("/home/someone/", "")


def provider(**more):
    more.setdefault("secrets", lambda: plain)
    more.setdefault("sessions", lambda: cut)
    _state, built = connector.build(API, now=lambda: NOW, notes=lambda: None, **more)
    return built


def listed(args=None, **more):
    return call(provider(**more), connector.LIST_TOOL, args)


def shown(args, **more):
    return call(provider(**more), connector.SHOW_TOOL, args)


@pytest.fixture
def rounds(tmp_path, add_project, write_config, capsys, monkeypatch):
    """`proj-a` with `a-round` and `b-round`, `proj-b` with `c-round`. Returns the rounds
    folder of each project."""
    add_project("proj-a", notes_root=tmp_path / "notes-a")
    add_project("proj-b", notes_root=tmp_path / "notes-b")
    write_config("")
    for name in (A, B, C):
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix", at=T1)
    capsys.readouterr()
    real = log.stamp
    monkeypatch.setattr(log, "stamp", lambda when_s=None: NOW if when_s is None
                        else real(when_s))
    return {"proj-a": tmp_path / "notes-a" / "rounds",
            "proj-b": tmp_path / "notes-b" / "rounds"}


def no_process(monkeypatch):
    def refused(*args, **kwargs):
        raise AssertionError("a process was started")

    monkeypatch.setattr(subprocess.Popen, "__init__", refused)


def built(round_dir, stage="B1", *, finished=False, decisions=(), wait_ids=(),
          worktree=None):
    path = log.round_log(round_dir)
    log.append(path, "stage.declared",
               {"id": stage, "repo": "proj-a", "branch": f"work-{stage.lower()}",
                "after": []}, by="planner")
    log.append(path, "build.commissioned",
               {"stage": stage, "repo": "proj-a", "branch": f"work-{stage.lower()}",
                "base": BASE, "target": "main", "builder": "coder",
                "worktree": worktree, "build": "0123456789abcdef"}, by="planner")
    if decisions or wait_ids:
        log.append(path, "verdict.recorded",
                   {"kind": "build", "verdict": "publishable", "pass": "full",
                    "stage": stage, "head": TIP, "by": "critic",
                    "decisions": [{"id": key, "text": "a choice", "weight": weight,
                                   "forecloses": False} for key, weight in decisions],
                    "waits": [{"id": key, "text": f"wait {key}"} for key in wait_ids]},
                   by="critic")
    if finished:
        log.append(path, "finish.done", {"stage": stage, "tip": TIP}, by="coder")


# -- the tools ---------------------------------------------------------------------------

def test_both_tools_are_read_only_with_their_descriptions_and_renders():
    tools = {tool.name: tool for tool in connector.PROVIDER.tools}
    for name, description in ((connector.LIST_TOOL, connector.LIST_DESCRIPTION),
                              (connector.SHOW_TOOL, connector.SHOW_DESCRIPTION)):
        tool = tools[name]
        assert tool.description == description
        assert tool.annotations == {"readOnlyHint": True, "destructiveHint": False,
                                    "idempotentHint": True, "openWorldHint": False}
        assert "say the summary line and offer more" in description
    assert tools["list_rounds"].title == "List rounds"
    assert tools["show_round"].title == "Show a round"
    assert {connector.LIST_TOOL, connector.SHOW_TOOL} <= set(connector.RENDERS)


def test_the_module_exports_the_names_of_both_tools():
    exported = set(connector.__all__)
    assert {"LIST_DESCRIPTION", "LIST_REDACTION_OFF", "LIST_TOOL", "PARTS",
            "SHOW_DESCRIPTION", "SHOW_INPUT", "SHOW_REDACTION_OFF", "SHOW_TOOL", "matches",
            "render_list_rounds", "render_show_round"} <= exported
    assert all(hasattr(connector, name) for name in exported)


@pytest.mark.parametrize(("match", "found"), [
    ("rounds tool", True), ("round tools", True), ("tools rounds", True),
    ("moxi", True), ("CONNECTOR_rounds", True), ("to", False), ("ools", False),
    ("rounds tool other", False)])
def test_match_finds_a_round_by_the_starts_of_words_in_its_name(match, found):
    assert connector.matches(match, "moxi/connector-rounds-tools") is found


# -- list_rounds -------------------------------------------------------------------------

def test_open_rounds_come_by_name_with_a_summary_and_counts(rounds):
    asking.ask(B, "Which base?", by="scout", origin="comms:11", at=T2)

    result, fields = listed()

    value = result.structured
    assert [row["name"] for row in value["rows"]] == [A, B, C]
    assert value["counts"] == {"rounds": 3, "with_questions": 1, "unreadable": 0}
    assert value["summary"] == ("3 rounds are open across 2 projects; 1 holds open "
                                f"questions for you: {B} 1.")
    lines = result.text.splitlines()
    assert lines[1] == value["summary"]
    assert lines[3].startswith(f"{B}: commission, ") and lines[3].endswith(
        "; 1 open question")
    assert all("folder" not in row for row in value["rows"])
    assert fields == {"refusal": None, "rounds": 3, "more": 0}


def test_project_and_match_keep_the_list_to_their_rounds(rounds):
    result, _fields = listed({"project": "proj-a", "match": "Round"})
    none, _fields = listed({"project": "proj-a", "match": "b round zzz"})

    assert [row["name"] for row in result.structured["rows"]] == [A, B]
    assert result.structured["summary"].startswith(
        '2 rounds are open in proj-a matching "Round"')
    assert none.structured["summary"] == (
        'No open round in proj-a matches "b round zzz".')


def test_closed_rounds_come_newest_ended_first(rounds, monkeypatch):
    for name, at in ((A, T2), (B, T3)):
        monkeypatch.setattr(log, "stamp", lambda when_s=None, at=at: at)
        assert main(["drop", name, "--by", "operator", "--record", "comms:9"]) == 0

    result, _fields = listed({"status": "closed"})

    rows = result.structured["rows"]
    assert [row["name"] for row in rows][:2] == [B, A]
    assert rows[0]["ended"]["how"] == "dropped" and rows[0]["step"] is None
    assert result.text.splitlines()[2].startswith(f"{B}: dropped ")


def test_an_unknown_project_is_refused(rounds):
    result, _fields = listed({"project": "nowhere"})

    assert result.refusal == "no-project"
    assert result.text == ("Moxi has no rounds for a project called nowhere; "
                           "list_rounds with no project lists every one.")


def test_an_unreadable_round_is_a_row_listed_last(rounds):
    with log.round_log(rounds["proj-a"] / "a-round").open("ab") as fh:
        fh.write(b"not an event\n")

    result, _fields = listed()

    rows = result.structured["rows"]
    assert rows[-1]["name"] == A and rows[-1]["unreadable"]
    assert result.structured["counts"]["unreadable"] == 1


def test_pages_walk_every_row_once_even_when_the_cap_drops_rows(rounds, monkeypatch):
    for slug in ("d-round", "e-round", "f-round"):
        opening.open_round(f"proj-a/{slug}", description="x", by="planner", flow="fix")
    monkeypatch.setattr(connector, "TOOL_TEXT_MAX_CHARS", 700)
    seen, skip = [], 0
    while skip is not None:
        result, _fields = listed({"limit": 4, "skip": skip})
        value = result.structured
        assert value["rows"] and len(result.text) <= 700
        seen += [row["name"] for row in value["rows"]]
        if value["more"]:
            assert result.text.splitlines()[-1] == (
                f"{value['more']} more: ask again with skip {value['next_skip']}.")
        skip = value["next_skip"]
    assert len(seen) == len(set(seen)) == 6


# -- what git decides --------------------------------------------------------------------

def test_a_step_git_decides_names_only_the_stage_and_starts_no_process(
        rounds, monkeypatch):
    built(rounds["proj-a"] / "a-round")
    built(rounds["proj-a"] / "b-round", wait_ids=["W1"])
    log.append(log.round_log(rounds["proj-a"] / "b-round"), "check.ran", {
        "stage": "B1", "step": "check", "commit": TIP, "merge_base": BASE,
        "argv": ["true"], "exit_code": 0, "duration_s": 1.0,
        "output": "check-1.log",
    }, by="coder")
    no_process(monkeypatch)

    result, _fields = listed({"project": "proj-a"})

    for row in result.structured["rows"]:
        assert row["step"] == {"step": None, "stage": "B1", "state": None,
                               "read": False, "said": "B1 under way, step not read"}
    assert "build of" not in result.text and "check of" not in result.text


@pytest.mark.parametrize("setting", ["majors", "off"])
def test_a_step_the_settings_decide_is_read_as_the_cli_lists_it(
        rounds, write_config, monkeypatch, setting):
    write_config(f'[defaults]\nratify = "{setting}"\n')
    built(rounds["proj-a"] / "a-round", finished=True, decisions=[("M1", "major")])
    cli_step = next(one for one in listing.rounds("proj-a").rounds if one.name == A).step
    no_process(monkeypatch)

    result, _fields = listed({"project": "proj-a"})

    row = next(one for one in result.structured["rows"] if one["name"] == A)
    if cli_step is None:
        assert row["step"] is None
        return
    assert row["step"]["read"] is True
    assert {key: row["step"][key] for key in ("step", "stage", "state")} == dict(cli_step)


def test_seen_of_without_git_reads_only_the_settings(rounds, monkeypatch):
    built(rounds["proj-a"] / "a-round", finished=False)
    state = states.fold(log.read_round(log.round_log(rounds["proj-a"] / "a-round")))
    settings = own.load()
    default_seen = checking.seen_of(state, A, settings=settings)
    default_listing = listing.rounds("proj-a", refresh=False).data()
    assert "B1" in default_seen
    assert default_seen == checking.seen_of(state, A, settings=settings, read_git=True)
    assert default_listing == listing.rounds("proj-a", refresh=False,
                                             read_git=True).data()
    default_row = next(one for one in default_listing["rounds"] if one["name"] == A)
    assert (default_row["step"] or {}).get("read") is not False
    no_process(monkeypatch)

    assert set(checking.seen_of(state, A, settings=settings, read_git=False)) <= {None}
    without_git = listing.rounds("proj-a", refresh=False, read_git=False).data()
    assert all("read" not in (one["step"] or {}) or one["step"]["read"] is False
               for one in without_git["rounds"])


# -- show_round --------------------------------------------------------------------------

def big(round_dir, name=A):
    """A round that reaches every bound the summary has."""
    path = log.round_log(round_dir)
    long = "a very long branch name " * 4
    for number in range(1, 9):
        log.append(path, "stage.declared",
                   {"id": f"B{number}", "repo": "proj-a" * 6, "branch": long,
                    "after": [f"B{other}" for other in range(1, number)]}, by="planner")
    log.append(path, "stage.declared", {"id": "B9", "round": "proj-a/child-round",
                                        "after": []}, by="planner")
    log.append(path, "verdict.recorded",
               {"kind": "build", "verdict": "fold-first", "pass": "full", "stage": "B1",
                "head": TIP, "by": "critic",
                "decisions": [{"id": f"M{key}", "text": "x " * 200, "weight": "minor",
                               "forecloses": False} for key in range(1, 41)],
                "waits": [{"id": f"W{key}", "text": "y " * 200}
                          for key in range(1, 21)]}, by="critic")
    for number in range(1, 7):
        asking.ask(name, f"Question {number}? " + "z " * 200, by="scout",
                   origin=f"comms:{number}", blocks="B1,B2,B3,B4", options=["a=yes", "b=no"])
    for number in range(1, 61):
        ruling.rule(name, text=f"Ruling {number}: " + "w " * 150, said="yes",
                    record=f"comms:{100 + number}", by="planner")


def test_the_summary_of_a_big_round_stays_under_the_cap_and_counts_every_part(rounds):
    big(rounds["proj-a"] / "a-round")

    result, fields = shown({"round": A})

    value = result.structured
    assert len(result.text) <= connector.TOOL_TEXT_MAX_CHARS and value["cut"] is False
    assert value["parts"] == {"stages": 9, "rulings": 60, "questions": 6, "waits": 20,
                              "decisions": 40}
    assert value["stages_more"] == 3 and value["newest_rulings_more"] == 57
    assert value["open_questions_more"] == 1
    assert "  and 57 more" in result.text and "  and 1 more" in result.text
    assert value["newest_rulings"][0]["text"].startswith("Ruling 60:")
    assert len(value["summary"]) <= 300 and result.text.splitlines()[1] == value["summary"]
    assert result.text.splitlines()[-1] == (
        "More: ask with part stages (9), rulings (60), questions (6), waits (20), "
        "decisions (40).")
    assert fields["round"] == A and fields["part"] == "summary"


def test_the_summary_carries_the_changed_outside_notice(rounds):
    round_log = log.round_log(rounds["proj-a"] / "a-round")
    before = round_log.read_bytes()
    assert b"a placeholder round" in before
    round_log.write_bytes(before.replace(b"a placeholder round",
                                         b"another placeholder"))

    result, _fields = shown({"round": A})

    notice = result.structured["notice"]
    assert notice.startswith("log changed outside this machine since ")
    assert result.structured["description"] == "another placeholder"
    assert notice in result.text.splitlines()


def test_the_last_resort_leaves_the_head_counts_and_parts(rounds, monkeypatch):
    opening.open_round("proj-a/d-round", description="d " * 140, by="planner",
                       flow="fix")
    big(rounds["proj-a"] / "d-round", "proj-a/d-round")
    monkeypatch.setattr(connector, "TOOL_TEXT_MAX_CHARS", 900)

    result, _fields = shown({"round": "proj-a/d-round"})

    value = result.structured
    assert value["cut"] is True and value["description"] is None
    assert value["stages"] == value["newest_rulings"] == value["open_questions"] == []
    assert len(result.text) <= 900 and result.text.splitlines()[-1].startswith("More:")


@pytest.mark.parametrize(("part", "total"), [
    ("stages", 9), ("rulings", 60), ("questions", 6), ("waits", 20), ("decisions", 40)])
def test_each_part_pages_through_every_row_once(rounds, monkeypatch, part, total):
    big(rounds["proj-a"] / "a-round")
    monkeypatch.setattr(connector, "TOOL_TEXT_MAX_CHARS", 3000)
    seen, skip = [], 0
    while skip is not None:
        result, _fields = shown({"round": A, "part": part, "skip": skip, "limit": 20})
        value = result.structured
        shown_rows = len(value["rows"])
        assert shown_rows and len(result.text) <= 3000
        assert value["summary"].endswith(f"{skip + 1} to {skip + shown_rows} of {total}.")
        seen += [row["id"] for row in value["rows"]]
        skip = value["next_skip"]
    assert len(seen) == len(set(seen)) == total


def test_a_question_row_carries_what_open_questions_carries(rounds):
    asking.ask(A, "Which base?", by="scout", origin="file:design.md#why",
               see=["comms:41"], options=["a=yes", "b=no"])
    q, _fields = call(provider(), connector.TOOL, {"round": A})
    result, _fields = shown({"round": A, "part": "questions"})

    [row] = result.structured["rows"]
    [item] = q.structured["items"]
    for key in ("from", "lean", "options", "see", "from_note", "text"):
        assert row[key] == item[key]


def test_a_revoked_ruling_says_so_and_a_child_stage_gives_its_round(rounds):
    ruling.rule(A, text="Keep it.", said="yes", record="comms:5", by="planner")
    ruling.rule(A, item="revoke:C1", record="comms:6", by="planner")
    log.append(log.round_log(rounds["proj-a"] / "a-round"), "stage.declared",
               {"id": "B1", "round": "proj-a/child-round", "after": []}, by="planner")

    rulings, _fields = shown({"round": A, "part": "rulings"})
    stages, _fields = shown({"round": A, "part": "stages"})

    standing = {row["id"]: row["standing"] for row in rulings.structured["rows"]}
    assert standing["C1"].startswith("revoked by ")
    [stage] = stages.structured["rows"]
    assert stage["round"] == "proj-a/child-round" and stage["repo"] is None


def test_a_slug_alone_with_spaces_and_capitals_finds_its_round(rounds):
    result, _fields = shown({"round": "  B Round "})
    assert result.structured["name"] == B


@pytest.mark.parametrize(("asked", "refusal"), [
    ("nothing-here", "no-round"), ("proj-a/no-round", "no-round"),
    ("proj-a/Bad_Name!", "bad-name")])
def test_a_name_that_finds_no_round_is_refused(rounds, asked, refusal):
    result, _fields = shown({"round": asked})
    assert result.refusal == refusal


def test_a_slug_in_two_projects_is_refused_with_both_names(rounds):
    opening.open_round("proj-b/a-round", description="x", by="planner", flow="fix")

    result, _fields = shown({"round": "a-round"})

    assert result.refusal == "which-round"
    assert result.text == ("a-round is a round in more than one project: proj-a/a-round, "
                           "proj-b/a-round. Ask again with one of them.")


def test_an_unreadable_round_answers_its_reason_only(rounds):
    with log.round_log(rounds["proj-a"] / "a-round").open("ab") as fh:
        fh.write(b"not an event\n")

    result, _fields = shown({"round": A})

    assert result.structured["unreadable"] and "status" not in result.structured
    assert len(result.text.splitlines()) == 2


# -- what the chat never gets ------------------------------------------------------------

def test_no_path_or_login_is_sent_and_record_text_is_redacted(rounds, tmp_path):
    worktree = tmp_path / "secret-worktree"
    built(rounds["proj-a"] / "a-round", worktree=str(worktree))
    token = "ghp_0123456789abcdefghijklmnopqrstuvwxyz"
    ruling.rule(A, text=f"See /home/someone/x.md with {token}.", said="ok",
                record="comms:7", by="hidden-login")

    real = {"secrets": connector.chat_redact, "sessions": connector.cut_local}
    every = [listed(**real)[0]]
    every += [shown({connector.SHOW_INPUT["required"][0]: A, "part": part}, **real)[0]
              for part in ("summary", *connector.PARTS)]

    for result in every:
        said = result.text + repr(result.structured)
        assert str(worktree) not in said and "hidden-login" not in said
        assert token not in said and "/home/someone" not in said
        assert str(rounds["proj-a"]) not in said
    assert "See x.md with [REDACTED:" in every[1].text


def test_when_redaction_cant_run_each_tool_refuses_with_its_own_sentence(rounds):
    def broken():
        raise connector.Off(connector.NO_SECRETS, "off")

    listed_result, _fields = listed(secrets=broken)
    shown_result, _fields = shown({"round": A}, secrets=broken)

    assert listed_result.refusal == shown_result.refusal == "redaction-off"
    assert listed_result.text == connector.LIST_REDACTION_OFF
    assert shown_result.text == connector.SHOW_REDACTION_OFF


@pytest.mark.parametrize(("name", "target", "attr", "args", "message"), [
    (connector.LIST_TOOL, listing, "rounds", {},
     "Moxi couldn't list rounds. Nothing was shown."),
    (connector.SHOW_TOOL, showing, "data",
     {connector.SHOW_INPUT["required"][0]: A},
     "Moxi couldn't show the round. Nothing was shown."),
])
def test_an_unexpected_read_failure_is_not_called_redaction_off(
        rounds, monkeypatch, name, target, attr, args, message):
    def broken(*_args, **_kwargs):
        raise OSError("the read failed")

    monkeypatch.setattr(target, attr, broken)

    result, _fields = call(provider(), name, args)

    assert result.refusal == "tool-error"
    assert result.text == message


def _set_unavailable():
    return modules.load("secrets", interface=connector.SECRETS_INTERFACE).api.SetUnavailable


@pytest.mark.parametrize(("name", "args", "off"), [
    (connector.LIST_TOOL, {}, connector.LIST_REDACTION_OFF),
    (connector.SHOW_TOOL, {connector.SHOW_INPUT["required"][0]: A},
     connector.SHOW_REDACTION_OFF),
])
@pytest.mark.parametrize(("part", "error"), [
    ("secrets", lambda: RuntimeError("the set crashed on /home/someone/x")),
    ("secrets", lambda: _set_unavailable()("the set can't run on /home/someone/x")),
    ("sessions", lambda: RuntimeError("the cut crashed on /home/someone/x")),
], ids=["redact-crashes", "set-unavailable", "cut-crashes"])
def test_a_redaction_that_fails_mid_read_is_refused_as_redaction_off(
        rounds, name, args, off, part, error):
    def failing(text, *_args, **_kwargs):
        if text:
            raise error()
        return text

    result, _fields = call(provider(**{part: lambda: failing}), name, args)

    assert result.refusal == "redaction-off"
    assert result.text == off
    assert "/home/someone" not in result.text + repr(result.structured)


def test_a_call_writes_nothing(rounds):
    built(rounds["proj-a"] / "a-round")
    before = {str(path): path.read_bytes() for root in rounds.values()
              for path in sorted(root.rglob("*")) if path.is_file()}
    index_before = paths.index_file().read_bytes()

    listed()
    for part in ("summary", *connector.PARTS):
        shown({"round": A, "part": part})

    after = {str(path): path.read_bytes() for root in rounds.values()
             for path in sorted(root.rglob("*")) if path.is_file()}
    assert after == before
    assert paths.index_file().read_bytes() == index_before


def test_show_reads_git_through_showing_for_its_one_round(rounds, monkeypatch):
    asked = []
    real = showing.data
    monkeypatch.setattr(connector.showing, "data",
                        lambda found: asked.append(found.name) or real(found))

    shown({"round": A})

    assert asked == [A]
