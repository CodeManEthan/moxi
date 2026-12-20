"""A build report's switches: the field and its rows, what the verdict refuses of them
against the record and the scan of the build's settings, and the steps `next` gives
the lead."""

from __future__ import annotations

from pathlib import Path

import pytest

from moxi_rounds import (commissioning, log, next_step, opening, report_block, showing,
                         state, switch_scan, switches, verdicts)
from moxi_rounds.errors import BadBlock, Refused
from moxi_rounds.gitreads import Git
from moxi_rounds.switches import Core, Reading

HEAD = "0123456789abcdef0123456789abcdef01234567"
AT = "2026-12-08T10:00:00Z"
ROUND = "proj-a/a-round"
TOP = f"""kind = "build"
verdict = "publishable"
pass = "full"
by = "critic"
model = "a-model"
stage = "B1"
head = "{HEAD}"
"""


def row(switch_id="N1", key="rounds:notices.timer", what="", how="turn it on",
        needs="lead") -> str:
    return (f'[[switch]]\nid = "{switch_id}"\nkey = "{key}"\nwhat = "{what}"\n'
            f'how = "{how}"\nneeds = "{needs}"\n')


def write(tmp_path, top: str, *rows: str):
    path = tmp_path / "report.md"
    path.write_text("# A report\n\n```toml rounds\n" + top + "\n" + "\n".join(rows)
                    + "```\n", encoding="utf-8")
    return path


def problems(path, **read) -> list[str]:
    with pytest.raises(BadBlock) as caught:
        report_block.read(path, **read)
    return [one.what for one in caught.value.problems]


# -- the field -----------------------------------------------------------------------------

def test_a_build_report_lists_its_switches_with_each_row_read(tmp_path):
    path = write(tmp_path, TOP + 'switches = "listed"\n',
                 row(), row("N2", key="", what="ci.retest in the projects row"))
    read = report_block.read(path)
    assert read.switches == "listed"
    assert [(one.id, one.key, one.what, one.needs) for one in read.switch_rows] == [
        ("N1", "rounds:notices.timer", None, "lead"),
        ("N2", None, "ci.retest in the projects row", "lead")]
    assert verdicts.lists(read)["switches"][1] == {
        "id": "N2", "key": "", "what": "ci.retest in the projects row",
        "how": "turn it on", "needs": "lead"}


def test_a_build_report_that_says_none_lists_no_switch_and_no_list_is_kept(tmp_path):
    read = report_block.read(write(tmp_path, TOP + 'switches = "none"\n'))
    assert (read.switches, read.switch_rows) == ("none", ())
    assert "switches" not in verdicts.lists(read)


@pytest.mark.parametrize(("said", "rows", "wrong"), [
    ("", (), '`switches` is "", which is none of listed | none'),
    ("none", (row(),), 'switches = "none" and the report lists 1 [[switch]] row'),
    ("listed", (), 'switches = "listed" and the report lists no [[switch]] row'),
    ("listed", (row(key=""),), "the switch N1 is keyless and its `what` is empty"),
    ("listed", (row(needs="none"),), "the switch N1 says needs = none and its `what` "
                                     "is empty"),
    ("listed", (row(), row()), "the id N1 is used twice: a `[[switch]]` on line 13 has "
                               "it too"),
])
def test_a_blank_or_wrong_switch_field_is_refused(tmp_path, said, rows, wrong):
    path = write(tmp_path, TOP + f'switches = "{said}"\n', *rows)
    assert wrong in problems(path)


def test_a_build_report_with_no_switches_is_refused_and_read_for_a_reread(tmp_path):
    path = write(tmp_path, TOP)
    assert problems(path) == ["the block has no `switches`"]
    read = report_block.read(path, reread=True)
    assert (read.switches, read.switch_rows) == (None, ())


def test_a_step_report_takes_no_switches(tmp_path):
    top = TOP.replace('kind = "build"', 'kind = "step"\nstep = "render"')
    path = write(tmp_path, top + 'switches = "none"\n')
    assert any(one.startswith("`switches` is not a key of the block") for one in
               problems(path))


# -- the verdict against the record --------------------------------------------------------

def folded(*more: dict) -> state.State:
    made = [{"type": "round.opened", "description": "a round", "flow": "full",
             "steps": [{"step": "build"}]},
            *({"type": "stage.declared", "id": stage, "repo": "proj-a", "branch": stage,
               "after": []} for stage in ("B1", "B2")),
            *more]
    return state.fold([{"v": 1, "n": n, "at": AT, "actor": "lead", **one}
                       for n, one in enumerate(made, start=1)])


def recorded(switch_id="N1", **fields) -> dict:
    return {"type": switches.RECORDED, "id": switch_id, "how": "turn it on",
            "needs": "lead", **fields}


def unmet(tmp_path, view, *rows, fenced=None) -> list[str]:
    block = report_block.read(write(tmp_path, TOP + 'switches = "listed"\n', *rows))
    return [one.reason for one in verdicts._switches_unmet(view, block,
                                                           fenced=fenced or {})]


def test_a_switch_of_the_stage_the_report_does_not_restate_is_refused(tmp_path):
    view = folded(recorded(key="rounds:notices.timer", stage="B1"))
    said = unmet(tmp_path, view, row("N2", key="rounds:other.key"))
    assert said == ["the switch N1 (rounds:notices.timer) is on record for B1 and the "
                    "report does not restate it: a report lists every switch of its "
                    "stage"]
    assert unmet(tmp_path, view, row()) == []


def test_a_row_of_another_stage_s_switch_or_another_key_is_refused(tmp_path):
    view = folded(recorded(key="rounds:a.key", stage="B2"),
                  recorded("N2", key="rounds:b.key"))
    said = unmet(tmp_path, view, row("N1", key="rounds:a.key"),
                 row("N2", key="rounds:c.key"))
    assert said == [
        "the switch row N1 names the switch N1 of B2, and the report reads B1",
        "the switch row N2 names rounds:c.key, and the switch N2 on record is "
        "rounds:b.key"]
    # A switch with no stage is the report's to attach.
    assert unmet(tmp_path, view, row("N2", key="rounds:b.key")) == []


def test_a_new_row_with_the_key_of_another_stage_s_open_switch_is_refused(tmp_path):
    view = folded(recorded(key="rounds:a.key", stage="B2"),
                  recorded("N2", key="rounds:b.key"),
                  recorded("N3", key="rounds:c.key", stage="B2"),
                  {"type": switches.MARKED, "id": "N3", "turn": switches.ON})
    said = unmet(tmp_path, view, row("N7", key="rounds:a.key", needs="none",
                                         what="not a switch"))
    assert said == ["the switch row N7 names rounds:a.key, which the open switch N1 of "
                    "B2 names: a key has one open switch, and a report restates only "
                    "its own stage's"]
    # A switch with no stage is the report's to take up, and a closed one's key is free.
    assert unmet(tmp_path, view, row("N7", key="rounds:b.key"),
                 row("N8", key="rounds:c.key")) == []


def test_a_row_that_gives_the_lead_a_key_the_core_keeps_for_the_operator_is_refused(
        tmp_path):
    fenced = {"rounds:notices.timer": ["notices"]}
    said = unmet(tmp_path, folded(), row(), fenced=fenced)
    assert said == ['the switch row N1 says needs = "lead" for rounds:notices.timer, '
                    "which switches the timer notices: only the operator turns it on"]
    assert unmet(tmp_path, folded(), row(needs="operator"), fenced=fenced) == []


def test_the_core_is_asked_only_for_rows_the_lead_owes(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(switches, "CORE", Core(
        read=lambda module, key: Reading(declared=False),
        timers=lambda module, key: asked.append((module, key)) or ["notices"]))
    block = report_block.read(write(tmp_path, TOP + 'switches = "listed"\n', row(),
                                    row("N2", key="rounds:x.y", needs="operator"),
                                    row("N3", key="", what="a unit")))
    assert verdicts._fenced(block) == {"rounds:notices.timer": ["notices"]}
    assert asked == [("rounds", "notices.timer")]


# -- the scan ------------------------------------------------------------------------------

PYPROJECT = """[project]
name = "moxi-thing"

[project.entry-points."moxi.modules"]
thing = "moxi_thing.module"
"""
SETTINGS = "pkg/src/moxi_thing/settings.toml"


def key(name: str, kind: str, default: str, *more: str) -> str:
    return "\n".join([f"[{name}]", f'type = "{kind}"', f"default = {default}",
                      f'doc = "the {name} key"', 'read = "use"', *more, ""])


@pytest.fixture
def module_repo(git_repo):
    git_repo.commit("pkg/pyproject.toml", PYPROJECT)
    base = git_repo.commit(SETTINGS, key("kept", "bool", "true")
                           + key("turned", "int", "5"))
    return git_repo, base


@pytest.fixture
def verdict_build(git_repo, tmp_path, capsys):
    """A commissioned build whose target moved after its branch was cut."""
    from moxi import cli

    git_repo.commit("pkg/pyproject.toml", PYPROJECT)
    base = git_repo.commit(SETTINGS, key("kept", "bool", "true"))
    assert cli.main(["projects", "add", "proj-a", "--root",
                     str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    round_dir = tmp_path / "notes" / "rounds" / "a-round"
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    tree = type(git_repo)(made.worktree)
    target = git_repo.commit("target.txt", "the target moved")
    head = tree.commit(SETTINGS, key("kept", "bool", "true")
                       + key("added", "bool", "false"))
    capsys.readouterr()
    return round_dir, git_repo, tree, base, target, head


def test_the_scan_finds_a_new_key_off_by_default_and_one_turned_off(module_repo):
    repo, base = module_repo
    head = repo.commit(SETTINGS, key("kept", "bool", "true") + key("turned", "int", "0")
                       + key("added", "bool", "false") + key("on", "bool", "true")
                       + key("mode", "enum", '"none"', 'values = ["none", "all"]'))
    found = switch_scan.scan(Git(repo.root), head, base)
    assert [(one.key, one.file, one.default, one.new) for one in found.off] == [
        ("thing:turned", SETTINGS, 0, False), ("thing:added", SETTINGS, False, True),
        ("thing:mode", SETTINGS, "none", True)]
    assert found.unreadable == ()


def test_the_scan_reads_no_settings_file_outside_a_module_s_package(module_repo):
    repo, base = module_repo
    head = repo.commit("elsewhere/settings.toml", key("added", "bool", "false"))
    assert switch_scan.scan(Git(repo.root), head, base) == switch_scan.Scanned()


@pytest.mark.parametrize(("target", "package_files", "package_dir", "found"), [
    ("moxi_thing", ["moxi_thing/__init__.py"], "moxi_thing", ["thing:added"]),
    ("acme.moxi_thing", ["acme/__init__.py", "acme/moxi_thing/__init__.py"],
     "acme/moxi_thing", ["thing:added"]),
    ("moxi_thing.module", ["moxi_thing/module.py"], "moxi_thing", ["thing:added"]),
    ("moxi_thing.module", ["moxi_thing/module/__init__.py"], "moxi_thing", []),
])
def test_the_scan_finds_a_module_s_package_by_the_core_s_rule(
        git_repo, target, package_files, package_dir, found):
    git_repo.commit("pkg/pyproject.toml", PYPROJECT.replace("moxi_thing.module", target))
    for name in package_files:
        git_repo.commit(f"pkg/src/{name}", "")
    settings = f"pkg/src/{package_dir}/settings.toml"
    base = git_repo.commit(settings, key("kept", "bool", "true"))
    head = git_repo.commit(settings, key("kept", "bool", "true")
                           + key("added", "bool", "false"))
    assert [one.key for one in switch_scan.scan(Git(git_repo.root), head, base).off] == found


def test_a_settings_file_the_reader_refuses_is_named_with_its_words(module_repo):
    repo, base = module_repo
    head = repo.commit(SETTINGS, "[broken\n")
    found = switch_scan.scan(Git(repo.root), head, base)
    [one] = found.unreadable
    assert (one.file, one.commit) == (SETTINGS, head)
    assert "is not valid TOML" in one.said


def test_the_verdict_refuses_a_key_the_scan_finds_and_no_row_names(tmp_path):
    scanned = switch_scan.Scanned(off=(
        switch_scan.Off(key="thing:added", file=SETTINGS, default=False, new=True),
        switch_scan.Off(key="thing:named", file=SETTINGS, default=0, new=False)))
    block = report_block.read(write(tmp_path, TOP + 'switches = "listed"\n',
                                    row(key="thing:named", needs="none",
                                        what="0 means no limit")))
    assert [one.reason for one in verdicts._scan_unmet(scanned, block)] == [
        f"the build adds thing:added off by default (False, in {SETTINGS}), and no "
        "[[switch]] row names it"]


def test_the_scan_takes_a_key_another_stage_s_open_switch_names_as_named(tmp_path):
    view = folded(recorded(key="thing:added", stage="B2"),
                  recorded("N2", key="thing:mine", stage="B1"))
    scanned = switch_scan.Scanned(off=tuple(
        switch_scan.Off(key=key, file=SETTINGS, default=False, new=True)
        for key in ("thing:added", "thing:mine")))
    block = report_block.read(write(tmp_path, TOP + 'switches = "none"\n'))
    said = verdicts._scan_unmet(scanned, block,
                                others=verdicts._others_open(view, "B1"))
    assert [one.reason for one in said] == [
        f"the build adds thing:mine off by default (False, in {SETTINGS}), and no "
        "[[switch]] row names it"]


def test_record_runs_the_scan_against_the_build_s_merge_base(
        verdict_build, tmp_path, monkeypatch):
    round_dir, repo, tree, base, target, head = verdict_build
    scanned = []
    real_scan = switch_scan.scan

    def scan(git, read, compared):
        scanned.append((git.root, read, compared))
        return real_scan(git, read, compared)

    monkeypatch.setattr(switch_scan, "scan", scan)
    top = TOP.replace(HEAD, head) + 'switches = "none"\n'
    path = write(round_dir, top)

    with pytest.raises(Refused) as caught:
        verdicts.record(ROUND, path, by="critic")

    assert base != target
    assert scanned == [(repo.root, tree.rev(), base)]
    assert (f"the build adds thing:added off by default (False, in {SETTINGS}), and "
            "no [[switch]] row names it") in str(caught.value)


def test_record_does_not_scan_a_step_report(verdict_build, monkeypatch):
    round_dir, _repo, tree, _base, _target, head = verdict_build
    log.append(log.round_log(round_dir), "render.ran",
               {"stage": "B1", "shot_at": "base", "argv": ["render"], "tip": head,
                "exit_code": 0, "folder": "shots", "pages": 1, "missing": [],
                "problems": []}, by="coder")

    def scan(*_args):
        raise AssertionError("a step report must not scan the build's settings")

    monkeypatch.setattr(switch_scan, "scan", scan)
    top = TOP.replace('kind = "build"', 'kind = "step"\nstep = "render"')
    path = write(round_dir, top.replace(HEAD, tree.rev()))

    done = verdicts.record(ROUND, path, by="critic")

    assert (done.verdict.kind, done.verdict.step) == ("step", "render")


# -- next ----------------------------------------------------------------------------------

def test_next_gives_the_lead_each_due_step_it_owes_and_no_other():
    view = folded(recorded(key="rounds:a.key", stage="B1"),
                  recorded("N2", key="rounds:b.key", stage="B1"),
                  recorded("N3", what="a unit", stage="B1", needs="operator"),
                  recorded("N4", key="rounds:d.key", stage="B2"),
                  {"type": "ruling.recorded", "id": "C1", "record": "comms:1",
                   "kind": "substance", "rules": "N1=on", "chose": "on",
                   "stages": "none"},
                  {"type": "ruling.recorded", "id": "C2", "record": "comms:2",
                   "kind": "substance", "rules": "N4=on", "chose": "on",
                   "stages": "none"},
                  {"type": "finish.done", "stage": "B1", "tip": "abc"})
    core = Core(read=lambda module, key: Reading(declared=False),
                timers=lambda module, key: [])
    # N2 has no answer, so it is the operator's; N3 needs the operator; N4 is not due.
    owed = next_step.lead_steps(view, core=core)
    assert [one.id for one in owed] == ["N1"]
    group = next_step.switch_group("proj-a/a-round", owed[0])
    assert (group["step"], group["stage"], group["by"], group["then"]) == (
        "switch N1", "B1", "lead",
        ["moxi rounds mark proj-a/a-round N1 --done [--record PTR]"])
    said = {"round": "proj-a/a-round", "flow": "full"}
    assert next_step._group_lines(said, group)[1:3] == [
        "switch: N1 rounds:a.key, a step that turns it on", "how:   turn it on"]
    fenced = Core(read=core.read, timers=lambda module, key: ["a-timer"])
    assert next_step.lead_steps(view, core=fenced) == ()


def test_next_does_not_read_a_key_the_operator_owes():
    view = folded(recorded(key="rounds:a.key", stage="B1", needs="operator"),
                  {"type": "finish.done", "stage": "B1", "tip": "abc"})

    def read(_module, _key):
        raise AssertionError("the operator's step has no owner fact to read")

    core = Core(read=read, timers=lambda module, key: [])

    assert next_step.switch_steps(view, core=core) == ()
    assert next_step.lead_steps(view, core=core) == ()


def test_next_and_the_notice_pass_read_no_key_the_operator_owes(monkeypatch):
    view = folded(recorded(key="rounds:a.key", stage="B1", needs="operator"),
                  recorded("N2", key="rounds:b.key", stage="B1"),
                  {"type": "finish.done", "stage": "B1", "tip": "abc"})
    read = []

    def counted(module, key):
        read.append(key)
        return Reading(declared=False)

    def fenced(module, key):
        return ["a-timer"] if key == "b.key" else []

    monkeypatch.setattr(switches, "CORE", Core(read=counted, timers=fenced))
    found = showing.Shown(name="proj-a/a-round", project="proj-a", slug="a-round",
                          round_dir=Path("a-round"), state=view)

    assert [group for group in next_step._groups(found, {}, {})
            if group["step"].startswith("switch ")] == []
    assert read == []
