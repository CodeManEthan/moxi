"""A build report's row that changes a switch's `how`: the verdict names the switch
with the old and the new text and the command that puts the old one back, and `show`
keeps the earlier text and the report in sight under an open switch until `how` is
stated again with `moxi rounds switch`."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from moxi_rounds import commissioning, fix_step, log, opening, showing, state, switches
from moxi_rounds.cli import main

NAME = "proj-a/a-round"
AT = "2026-12-08T10:00:00Z"
KEY = "rounds:x.limit"
OLD = "moxi config set rounds x.limit 5, once the units are in and the operator agreed"
NEW = "moxi config set rounds x.limit 5"


def events(*more: dict) -> list[dict]:
    """A round in a flow with a build step, its stages B1 and B2, then `more`, each
    numbered in turn."""
    made = [{"type": "round.opened", "description": "a round", "flow": "full",
             "steps": [{"step": "build"}]},
            {"type": "stage.declared", "id": "B1", "repo": "proj-a", "branch": "b1",
             "after": []},
            {"type": "stage.declared", "id": "B2", "repo": "proj-a", "branch": "b2",
             "after": []},
            *more]
    return [{"v": 1, "n": n, "at": AT, "actor": "lead", **one}
            for n, one in enumerate(made, start=1)]


def folded(*more: dict) -> state.State:
    return state.fold(events(*more))


def recorded(switch_id="N1", how=OLD, **fields) -> dict:
    return {"type": switches.RECORDED, "id": switch_id, "how": how, "needs": "lead",
            **fields}


def changed(switch_id="N1", **fields) -> dict:
    return {"type": switches.CHANGED, "id": switch_id, **fields}


def verdict(*rows, stage="B1", report="report.md") -> dict:
    return {"type": "verdict.recorded", "kind": "build", "stage": stage,
            "verdict": "publishable", "by": "critic", "report": report,
            "switches": list(rows)}


def row(switch_id="N1", key=KEY, **fields) -> dict:
    return {"id": switch_id, "key": key, "what": "", "needs": "lead", **fields}


def shown(view: state.State) -> showing.Shown:
    return showing.Shown(name=NAME, project="proj-a", slug="a-round",
                         round_dir=Path("a-round"), state=view)


def listed(view: state.State) -> dict[str, dict]:
    return {one["id"]: one for one in showing._switches(shown(view))}


def lines_of(view: state.State) -> list[str]:
    return showing._switch_lines(showing._switches(shown(view)))


def line_n(view: state.State, report: str) -> int:
    return next(event["n"] for event in view.history
                if event.get("type") == "verdict.recorded"
                and event.get("report") == report)


# -- what a verdict's rows changed -------------------------------------------------------

def test_a_row_by_its_id_that_changes_how_is_a_change_with_the_old_and_new_text():
    view = folded(recorded(key=KEY, stage="B1"), verdict(row(how=NEW)))

    [found] = switches.hows_changed(view, line_n(view, "report.md"))

    assert (found.id, found.before, found.now, found.report) == ("N1", OLD, NEW,
                                                                 "report.md")
    assert switches.find(view, "N1").how == NEW


def test_a_row_by_the_key_of_an_open_switch_that_changes_how_is_a_change_of_it():
    view = folded(recorded(key=KEY), verdict(row("N4", how=NEW)))

    [found] = switches.hows_changed(view, line_n(view, "report.md"))

    assert (found.id, found.before, found.now) == ("N1", OLD, NEW)
    assert [one.id for one in switches.of_round(view)] == ["N1"]


@pytest.mark.parametrize("how", [
    OLD, None, "", "  " + OLD.replace(" ", "  ") + "\t"],
    ids=["the-same-text", "no-how", "an-empty-how", "white-space-alone"])
def test_a_row_with_the_same_words_or_no_how_is_no_change(how):
    given = {} if how is None else {"how": how}
    for kept in (recorded(key=KEY, stage="B1"), recorded(key=KEY)):
        switch_id = "N1" if kept.get("stage") else "N4"
        view = folded(kept, verdict(row(switch_id, **given)))

        assert switches.hows_changed(view, line_n(view, "report.md")) == ()
        assert switches.find(view, "N1").replaced is None
        assert listed(view)["N1"]["how_replaced"] is None


def test_a_new_switch_a_row_records_is_no_change():
    view = folded(verdict(row(how=NEW)))

    assert switches.hows_changed(view, line_n(view, "report.md")) == ()
    assert switches.find(view, "N1").replaced is None


def test_a_change_is_given_only_for_the_verdict_that_made_it():
    view = folded(recorded(key=KEY, stage="B1"), verdict(row(how=NEW)),
                  verdict(row(how=NEW), report="second.md"))

    assert switches.hows_changed(view, line_n(view, "second.md")) == ()
    assert len(switches.hows_changed(view, line_n(view, "report.md"))) == 1


# -- the command that puts the old text back ---------------------------------------------

AWKWARD = "it's \"set\" once\n$HOME/units are in; `echo no` \\ done"


@pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX shell here")
def test_the_command_run_through_a_posix_shell_gives_back_the_exact_text():
    command = switches.how_line(NAME, "N1", AWKWARD, shell="linux")

    ran = subprocess.run(["sh", "-c", "moxi() { printf '%s\\0' \"$@\"; }; " + command],
                         capture_output=True, timeout=30, check=True)

    words = ran.stdout.decode("utf-8").split("\0")[:-1]
    assert words == ["rounds", "switch", NAME, "N1", "--how", AWKWARD]


def powershell_words(line: str) -> list[str]:
    """The words of a PowerShell command line made only of bare words and
    single-quoted strings, as PowerShell reads them: a single-quoted string is
    verbatim, with `''` for one apostrophe."""
    words, at = [], 0
    while at < len(line):
        if line[at] == " ":
            at += 1
            continue
        if line[at] != "'":
            end = line.find(" ", at)
            end = len(line) if end < 0 else end
            words.append(line[at:end])
            at = end
            continue
        word, at = [], at + 1
        while True:
            if line[at] == "'" and line[at + 1:at + 2] == "'":
                word.append("'")
                at += 2
            elif line[at] == "'":
                at += 1
                break
            else:
                word.append(line[at])
                at += 1
        words.append("".join(word))
    return words


def test_the_windows_command_quotes_the_text_as_powershell_reads_it_verbatim():
    command = switches.how_line(NAME, "N1", AWKWARD, shell="win32")

    assert command.startswith(f"moxi rounds switch {NAME} N1 --how '")
    assert powershell_words(command) == ["moxi", "rounds", "switch", NAME, "N1",
                                         "--how", AWKWARD]


# -- what show keeps in sight -------------------------------------------------------------

def test_one_report_leaves_the_earlier_text_and_the_report_under_the_switch():
    view = folded(recorded(key=KEY, stage="B1"), verdict(row(how=NEW)))

    one = listed(view)["N1"]

    assert one["how"] == NEW
    assert one["how_replaced"] == {"before": OLD, "now": NEW, "report": "report.md",
                                   "n": line_n(view, "report.md")}
    assert f"    how before: {OLD}   replaced by: report.md" in lines_of(view)


def test_two_reports_keep_the_text_the_verb_gave_and_name_the_last_report():
    view = folded(recorded(key=KEY, stage="B1"), verdict(row(how=NEW)),
                  verdict(row(how="turn it on by hand"), report="second.md"))

    one = listed(view)["N1"]

    assert one["how"] == "turn it on by hand"
    assert (one["how_replaced"]["before"], one["how_replaced"]["report"]) == (
        OLD, "second.md")
    [said] = [line for line in lines_of(view) if "how before:" in line]
    assert said == f"    how before: {OLD}   replaced by: second.md"


def test_with_no_verb_the_first_text_on_record_is_the_earlier_one():
    view = folded(verdict(row(how=OLD)), verdict(row(how=NEW), report="second.md"),
                  verdict(row(how="a third"), report="third.md"))

    replaced = listed(view)["N1"]["how_replaced"]

    assert (replaced["before"], replaced["now"], replaced["report"]) == (
        OLD, "a third", "third.md")


def test_a_report_that_gives_the_earlier_words_back_leaves_no_line():
    view = folded(recorded(key=KEY, stage="B1"), verdict(row(how=NEW)),
                  verdict(row(how=" " + OLD), report="second.md"))

    assert listed(view)["N1"]["how_replaced"] is None
    assert not [line for line in lines_of(view) if "how before:" in line]


def test_a_restatement_with_the_verb_ends_the_line_and_is_the_earlier_text_after():
    restated = changed(how="the operator's own words")
    view = folded(recorded(key=KEY, stage="B1"), verdict(row(how=NEW)), restated)

    assert listed(view)["N1"]["how_replaced"] is None
    assert not [line for line in lines_of(view) if "how before:" in line]

    later = folded(recorded(key=KEY, stage="B1"), verdict(row(how=NEW)), restated,
                   verdict(row(how="again"), report="second.md"))
    assert listed(later)["N1"]["how_replaced"]["before"] == "the operator's own words"


def test_a_change_of_stage_or_needs_alone_keeps_the_line():
    view = folded(recorded(key=KEY), verdict(row("N1", how=NEW), stage="B1"),
                  changed(needs="operator"))

    assert listed(view)["N1"]["how_replaced"]["before"] == OLD


def test_a_closed_switch_shows_no_line():
    view = folded(recorded(key=KEY, stage="B1"), verdict(row(how=NEW)),
                  {"type": switches.MARKED, "id": "N1", "state": "done", "turn": "on"})

    assert listed(view)["N1"]["state"] == switches.DONE
    assert listed(view)["N1"]["how_replaced"] is None
    assert not [line for line in lines_of(view) if "how before:" in line]


def test_show_json_carries_the_same_facts():
    view = folded(recorded(key=KEY, stage="B1"), verdict(row(how=NEW)))

    data = json.loads(showing.as_json(showing.Shown(
        name=NAME, project="proj-a", slug="a-round", round_dir=Path("a-round"),
        state=view)))

    [one] = data["switches"]
    assert one["how_replaced"] == {"before": OLD, "now": NEW, "report": "report.md",
                                   "n": line_n(view, "report.md")}


#: The fields `show --json` gives each switch besides `how_replaced`.
FIELDS = {"id", "key", "what", "how", "needs", "stage", "by", "at", "report", "install",
          "answer", "answered_by", "turned", "state", "step", "pick", "mark", "due",
          "once_done", "answer_with", "owed_by", "owes", "answered", "step_how"}


def test_a_log_whose_how_no_report_changed_reads_as_before():
    view = folded(recorded(key=KEY, stage="B1"), verdict(row(how=OLD)))

    [one] = showing._switches(shown(view))

    assert set(one) == FIELDS | {"how_replaced"}
    assert one["how_replaced"] is None
    assert lines_of(view) == [
        "switches: 1", f"  switch N1, open: {KEY}",
        *(f"    {line}" for line in showing.switch_facts(one, format_times=True))]


def test_a_log_whose_how_a_report_changed_reads_as_before_but_for_the_line():
    view = folded(recorded(key=KEY, stage="B1"), verdict(row(how=NEW)))

    [one] = showing._switches(shown(view))
    facts = [f"    {line}" for line in showing.switch_facts(one, format_times=True)]

    assert lines_of(view) == ["switches: 1", f"  switch N1, open: {KEY}", *facts,
                              f"    how before: {OLD}   replaced by: report.md"]
    assert f"    how: {NEW}" in facts


# -- through the command line -------------------------------------------------------------

PYPROJECT = """[project]
name = "moxi-thing"

[project.entry-points."moxi.modules"]
thing = "moxi_thing.module"
"""
SETTINGS = "pkg/src/moxi_thing/settings.toml"
THING = "thing:added"


def setting(name: str) -> str:
    return "\n".join([f"[{name}]", 'type = "bool"', "default = false",
                      f'doc = "the {name} key"', 'read = "use"', ""])


@pytest.fixture
def build(git_repo, tmp_path, capsys):
    """A commissioned build of B1 whose head adds `thing:added`, off by default, and
    the round's folder and that head."""
    from moxi import cli

    git_repo.commit("pkg/pyproject.toml", PYPROJECT)
    git_repo.commit(SETTINGS, setting("kept"))
    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(NAME, description="a placeholder round", by="planner",
                       flow="fix")
    round_dir = tmp_path / "notes" / "rounds" / "a-round"
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(NAME, "B1", builder="coder", by="planner")
    head = type(git_repo)(made.worktree).commit(SETTINGS, setting("kept")
                                                + setting("added"))
    capsys.readouterr()
    return round_dir, head


def report(round_dir: Path, head: str, switch_id: str, how: str,
           file="report.md") -> Path:
    path = round_dir / file
    path.write_text(
        "# A report\n\n```toml rounds\n"
        f'kind = "build"\nverdict = "publishable"\npass = "full"\nby = "critic"\n'
        f'model = "a-model"\nstage = "B1"\nhead = "{head}"\nswitches = "listed"\n\n'
        f'[[switch]]\nid = "{switch_id}"\nkey = "{THING}"\nwhat = ""\n'
        f"how = {json.dumps(how)}\nneeds = \"operator\"\n```\n", encoding="utf-8")
    return path


def on_record(round_dir: Path, **fields) -> None:
    log.append(log.round_log(round_dir), switches.RECORDED,
               {"id": "N1", "key": THING, "how": OLD, "needs": "operator", **fields},
               by="lead")


def verdicts_of(round_dir: Path) -> list[dict]:
    return [event for event in log.read(log.round_log(round_dir))
            if event.get("type") == "verdict.recorded"]


def said_back(round_dir: Path, head: str, switch_id: str, how: str, capsys) -> str:
    assert main(["verdict", NAME, str(report(round_dir, head, switch_id, how)),
                 "--as", "critic"]) == 0
    assert len(verdicts_of(round_dir)) == 1
    return capsys.readouterr().out


@pytest.mark.parametrize(("stage", "switch_id"), [("B1", "N1"), (None, "N2")],
                         ids=["by-its-id", "by-the-key-of-an-open-switch"])
def test_the_verdict_names_a_switch_whose_how_a_row_changed(build, capsys, stage,
                                                            switch_id):
    round_dir, head = build
    on_record(round_dir, **({} if stage is None else {"stage": stage}))

    out = said_back(round_dir, head, switch_id, NEW, capsys)

    put_back = f"moxi rounds switch {NAME} N1 --how {fix_step.quoted(OLD)}"
    assert ("switch N1: this report changed its how\n"
            f"  was: {OLD}\n"
            f"  now: {NEW}\n"
            f"  to put the old one back: {put_back}\n") in out
    assert put_back == switches.how_line(NAME, "N1", OLD)
    one = switches.find(state.fold(log.read(log.round_log(round_dir))), "N1")
    assert (one.how, one.stage) == (NEW, "B1")


@pytest.mark.parametrize("how", [OLD, "  " + OLD.replace(" ", "   ") + " "],
                         ids=["the-same-text", "white-space-alone"])
def test_the_verdict_says_nothing_of_a_how_said_again_in_the_same_words(build, capsys,
                                                                        how):
    round_dir, head = build
    on_record(round_dir, stage="B1")

    out = said_back(round_dir, head, "N1", how, capsys)

    assert "changed its how" not in out
    assert "to put the old one back" not in out


def test_show_through_the_write_path_names_the_report_until_the_verb_restates_it(
        build, capsys, monkeypatch):
    round_dir, head = build
    on_record(round_dir, stage="B1")
    said_back(round_dir, head, "N1", NEW, capsys)
    monkeypatch.setattr(switches, "CORE", switches.Core(
        read=lambda module, name: switches.Reading(declared=False),
        timers=lambda module, name: []))

    assert main(["show", NAME]) == 0
    out = capsys.readouterr().out
    assert f"    how before: {OLD}   replaced by: report.md\n" in out

    assert main(["switch", NAME, "N1", "--how", OLD, "--as", "lead"]) == 0
    assert main(["show", NAME]) == 0
    assert "how before:" not in capsys.readouterr().out
