"""The render verb, end to end: a round on the `fix` flow, a build in a real git repo,
and a stand-in render command that writes a set as the index contract asks, run
through `render_step.render`; and the index's checks, the sets it keeps, and the
removal of a build's sets."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest

from moxi_rounds import (checking, commissioning, dropping, finishing, log, opening, paths,
                         render_step, report_block, steps, verdicts)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.errors import Refused

ROUND = "proj-a/a-round"

#: The stand-in command: it writes one shot of each page asked for (or of `rounds`),
#: and an index, as the mode named last says.
STAND_IN = r'''
import json, pathlib, sys

(shots, round_, stage, tip, since, pages, widths, dark, at, mode) = sys.argv[1:11]
folder = pathlib.Path(shots)
if mode == "fail":
    print("the shot run broke")
    sys.exit(3)
if mode == "nothing":
    sys.exit(0)
asked = [page for page in pages.split(",") if page]
index = {"version": 1, "round": round_, "stage": stage, "head": tip, "since": since,
         "at": at, "widths": [int(one) for one in widths.split(",") if one],
         "dark_widths": [int(one) for one in dark.split(",") if one],
         "pages": [], "left_out": [], "missing": [], "made_by": "stand-in"}
if mode != "empty":
    for page in asked or ["rounds"]:
        stem = page.replace(":", "_").replace("/", "_")
        name = f"{stem}-390-shown.png"
        (folder / name).write_bytes(b"\x89PNG\r\n\x1a\n" + page.encode())
        index["pages"].append({
            "page": page, "stem": stem, "module": page.split(":")[0], "route": "",
            "data": "fixture", "why": "changed",
            "shots": [{"width": 390, "band": "shown", "theme": "light", "files": [name],
                       "cut": False},
                      {"width": 1280, "band": "hidden", "theme": "dark",
                       "same_as": name}],
            "clipped": [{"width": 390, "band": "shown", "theme": "light", "text": "x"}]})
first = index["pages"][0] if index["pages"] else None
shot = first["shots"][0] if first else None
if mode == "not-json":
    (folder / "index.json").write_text("{not json")
    sys.exit(0)
if mode == "version":
    index["version"] = 2
elif mode in ("round", "stage", "head", "since", "at"):
    index[mode] = "something else"
elif mode == "page-twice":
    index["pages"].append(dict(first, stem="other"))
elif mode == "stem-twice":
    index["pages"].append(dict(first, page="other"))
elif mode == "width":
    shot["width"] = 777
elif mode == "band":
    shot["band"] = "sideways"
elif mode == "data":
    first["data"] = "made-up"
elif mode == "absolute":
    shot["files"] = [str(folder / shot["files"][0])]
elif mode == "dot-dot":
    shot["files"] = ["../" + shot["files"][0]]
elif mode == "not-png":
    (folder / "page.jpg").write_bytes(b"x")
    shot["files"] = ["page.jpg"]
elif mode == "absent":
    shot["files"] = ["gone.png"]
elif mode == "both":
    shot["same_as"] = shot["files"][0]
elif mode == "unasked":
    index["pages"] = index["pages"][1:]
(folder / "index.json").write_text(json.dumps(index))
'''


@pytest.fixture
def repo(git_repo, tmp_path):
    """The project `proj-a`, whose root is the test's git repo, keeping its rounds under
    a notes folder of its own."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


@pytest.fixture
def stand_in(tmp_path) -> Path:
    path = tmp_path / "stand_in.py"
    path.write_text(STAND_IN)
    return path


@pytest.fixture
def command(monkeypatch, stand_in):
    """Set the project's render command to the stand-in, in the mode the test gives
    (`set` until it gives one)."""
    mode = {"now": "set"}

    def words(_settings, _repo):
        return [sys.executable, str(stand_in), "{shots}", "{round}", "{stage}", "{tip}",
                "{since}", "{pages}", "{widths}", "{dark_widths}", "{shot_at}",
                mode["now"]]

    monkeypatch.setattr(own, "has_render_command", lambda _settings, _repo: True)
    monkeypatch.setattr(render_step, "command_of", words)
    return mode


@pytest.fixture
def opened(repo, tmp_path, write_config, command):
    """The round, in the `fix` flow, in a repo that declares a check, its stage B1
    declared. Returns the round's log."""
    check = shlex.join([sys.executable, "-c", "print('the check passed')"])
    write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(check)} }}\n")
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    return path


@pytest.fixture
def work(opened, repo):
    """B1 commissioned, with one commit that changes a page. Gives the git repo of its
    worktree."""
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    work = type(repo)(made.worktree)
    work.commit("page.html", "<p>a page</p>")
    return work


def folded(path: Path) -> states.State:
    return states.fold(log.read_round(path))


def row(path: Path) -> steps.Step:
    state = folded(path)
    return steps.one(state, "render", "B1", name=ROUND,
                     seen=checking.seen_of(state, ROUND, settings=own.load()))


def ran(path: Path) -> list[dict]:
    return [event for event in log.read_round(path) if event["type"] == "render.ran"]


def judged(path: Path, head: str, *, before: bool = False, page: str = "rounds") -> None:
    """A render report at `head` that raises F1 on `page`, open."""
    finding = {"id": "F1", "severity": "major", "state": report_block.OPEN,
               "text": "the column is cut", "page": page}
    if before:
        finding["before"] = True
    log.append(path, "verdict.recorded",
               {"kind": report_block.STEP, "step": "render", "verdict": "fold-first",
                "pass": report_block.FULL, "stage": "B1", "head": head, "by": "judge",
                "findings": [finding]}, by="judge")


def shoot(**given) -> render_step.Rendered:
    return render_step.render(ROUND, "B1", by="coder", **given)


def test_a_command_that_writes_a_set_records_it_and_copies_its_index(opened, work):
    rendered = shoot()

    tip = work.rev()
    assert rendered.has_set and not rendered.empty
    assert (rendered.tip, rendered.head, rendered.pages) == (tip, tip, 1)
    assert rendered.folder == render_step.set_dir("proj-a", "a-round", "B1", tip)
    assert (rendered.folder / "rounds-390-shown.png").is_file()
    event = ran(opened)[-1]
    assert (event["shot_at"], event["tip"], event["exit_code"], event["pages"],
            event["missing"], event["problems"]) == ("tip", tip, 0, 1, [], [])
    assert rendered.copy == opened.parent / f"shots-B1-{tip[:12]}.json"
    copied = json.loads(rendered.copy.read_text())
    assert copied["made_by"] == "stand-in"
    assert Path(copied["folder"]).expanduser() == rendered.folder
    assert rendered.output.name == "render-1.log"
    assert "{" not in " ".join(rendered.argv)
    # The set waits for its judge: the step is still owed.
    assert row(opened).state == steps.READY


def test_the_placeholders_are_filled_for_the_build(opened, work):
    rendered = shoot()

    words = rendered.argv[2:]
    assert words[:4] == (str(rendered.folder), ROUND, "B1", work.rev())
    state = folded(opened)
    assert words[4] == state.history[[e["type"] for e in state.history].index(
        "build.commissioned")]["base"]
    assert words[5:9] == ("", "390,1280,1440,1920", "1280", "tip")


def test_a_command_that_exits_non_zero_takes_no_set(opened, work, command):
    command["now"] = "fail"

    rendered = shoot()

    assert not rendered.has_set
    assert (rendered.exit_code, rendered.pages, rendered.copy) == (3, None, None)
    assert "the shot run broke" in rendered.output.read_text()
    assert ran(opened)[-1]["exit_code"] == 3
    assert row(opened).state == steps.READY


def test_an_empty_index_is_the_render_verdict_at_its_tip(opened, work, command):
    command["now"] = "empty"

    rendered = shoot()

    assert rendered.has_set and rendered.empty and rendered.pages == 0
    assert render_step.is_empty_set(ran(opened)[-1])
    assert row(opened).state == steps.DONE
    work.commit("other.html", "<p>another page</p>")
    assert row(opened).state == steps.READY


@pytest.mark.parametrize(("mode", "said"), [
    ("nothing", "wrote no index.json"),
    ("not-json", "is not JSON"),
    ("version", "is version 2, not 1"),
    ("round", "its round is"),
    ("stage", "its stage is"),
    ("head", "its head is"),
    ("since", "its since is"),
    ("at", "its at is"),
    ("page-twice", "the page rounds is listed twice"),
    ("stem-twice", "the stem rounds is listed twice"),
    ("width", "the width 777, which is in neither widths nor dark_widths"),
    ("band", "the band 'sideways'"),
    ("data", "the data 'made-up'"),
    ("absolute", "which is not a relative path in the set's folder"),
    ("dot-dot", "which is not a relative path in the set's folder"),
    ("not-png", "which does not end .png"),
    ("absent", "gone.png, which is not in the set's folder"),
    ("both", "has both files and same_as"),
])
def test_an_index_that_fails_a_check_takes_no_set(opened, work, command, mode, said):
    command["now"] = mode

    rendered = shoot()

    assert not rendered.has_set and rendered.copy is None
    assert any(said in one for one in rendered.problems), rendered.problems
    assert ran(opened)[-1]["problems"] == list(rendered.problems)
    assert row(opened).state == steps.READY


def test_a_page_asked_for_that_the_index_leaves_out_takes_no_set(opened, work, command):
    judged(opened, work.rev(), page="answers")
    command["now"] = "unasked"

    rendered = shoot()

    assert ("the page answers was asked for and is in neither pages nor missing"
            in rendered.problems)


def test_a_run_with_a_render_finding_open_shoots_its_page(opened, work):
    judged(opened, work.rev(), page="rounds:proj-a/a-round")
    work.commit("fix.py", "a fix outside the page paths")

    rendered = shoot()

    assert rendered.has_set and not rendered.empty
    assert "rounds:proj-a/a-round" in rendered.argv[7].split(",")


def test_an_empty_set_with_a_render_finding_open_is_no_verdict(opened, work, command):
    judged(opened, work.rev(), page="answers")
    work.commit("fix.py", "a fix outside the page paths")
    command["now"] = "empty"

    rendered = shoot()

    # The finding's page is asked for, so an index that lists nothing fails the check.
    assert not rendered.has_set and not rendered.empty


def test_the_verb_refuses_a_build_that_owes_no_render_step(opened, repo):
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    type(repo)(made.worktree).commit("notes.txt", "no page here")

    with pytest.raises(Refused, match="B1 owes no render step at"):
        shoot()
    assert ran(opened) == []


def test_the_verb_refuses_with_no_command(opened, work, monkeypatch):
    monkeypatch.setattr(render_step, "command_of", lambda _settings, _repo: None)

    with pytest.raises(Refused, match=r"projects\.proj-a\.render\.command is not set"):
        shoot()
    assert ran(opened) == []


def test_the_verb_refuses_a_worktree_with_changes(opened, work):
    (work.root / "loose.txt").write_text("not committed")

    with pytest.raises(Refused, match="holds changes not committed"):
        shoot()


def test_a_run_at_base_shoots_the_before_pages_at_the_merge_base(opened, work, repo):
    base = repo.rev("main")
    judged(opened, work.rev(), before=True, page="answers")

    rendered = shoot(at_base=True)

    tip = work.rev()
    assert rendered.has_set and (rendered.tip, rendered.head) == (tip, base)
    assert rendered.folder == render_step.set_dir("proj-a", "a-round", "B1", tip) / "base"
    assert rendered.argv[4:6] == ("B1", base) and rendered.argv[7] == "answers"
    assert rendered.argv[10] == "base"
    assert rendered.copy == opened.parent / f"shots-B1-{tip[:12]}-base.json"
    event = ran(opened)[-1]
    assert event["shot_at"] == "base" and render_step.is_base_set(event, "answers")
    scratch = Path(checking.commission_of(folded(opened), _build(opened))["scratch"])
    assert not (scratch.expanduser() / render_step.BASE_WORKTREE).exists()
    assert "render-base" not in repo.git("worktree", "list")


def test_a_run_at_base_is_refused_with_no_before_finding(opened, work):
    judged(opened, work.rev(), page="answers")

    with pytest.raises(Refused, match="no open render finding of B1 is marked before"):
        shoot(at_base=True)


def test_a_build_keeps_its_two_newest_sets(opened, work):
    first = shoot().folder
    work.commit("two.html", "<p>two</p>")
    second = shoot().folder
    work.commit("three.html", "<p>three</p>")
    third = shoot()

    assert third.removed == (first,)
    assert not first.exists() and second.is_dir() and third.folder.is_dir()


def test_remove_sets_removes_the_builds_folder(opened, work):
    folder = shoot().folder

    removed, kept = render_step.remove_sets("proj-a", "a-round", "B1")

    assert removed == (folder.parent,) and kept == ()
    assert not folder.parent.exists()
    assert render_step.remove_sets("proj-a", "a-round", "B1") == ((), ())


def test_the_command_says_where_the_set_is(opened, work, capsys):
    from moxi_rounds.cli import main

    assert main(["render", ROUND, "B1", "--as", "coder"]) == 0

    tip = work.rev()
    said = capsys.readouterr().out
    folder = render_step.set_dir("proj-a", "a-round", "B1", tip)
    assert f"render {ROUND} B1 at {tip[:12]}: 1 page shot" in said
    assert f"set: {folder}\n" in said
    assert f"index: {folder / 'index.json'}\n" in said
    assert f"copy: {opened.parent / f'shots-B1-{tip[:12]}.json'}\n" in said


@pytest.mark.parametrize(("mode", "said"), [
    ("fail", "no set, the command failed: exit 3"),
    ("fail", "\n  the shot run broke\n"),
    ("version", "no set, the command wrote no index the judge can read"),
    ("version", "is version 2, not 1"),
])
def test_the_command_exits_non_zero_with_no_set(opened, work, command, capsys, mode, said):
    from moxi_rounds.cli import main

    command["now"] = mode

    assert main(["render", ROUND, "B1"]) == 1

    out = capsys.readouterr().out
    assert said in out and "set: " not in out


def passed(path: Path, head: str) -> None:
    """A render verdict at `head` with nothing found, the build's check passed and its
    verification publishable there: every gate of the finish holds."""
    log.append(path, "verdict.recorded",
               {"kind": report_block.STEP, "step": "render", "verdict": "publishable",
                "pass": report_block.FULL, "stage": "B1", "head": head, "by": "judge",
                "findings": []}, by="judge")
    checking.check(ROUND, "B1", by="coder")
    report = path.parent / "build-report.md"
    report.write_text("# report\n\n```toml rounds\n" + "\n".join([
        'kind = "build"', 'verdict = "publishable"', 'pass = "full"', 'by = "critic"',
        'model = "a-model"', 'stage = "B1"', f'head = "{head}"']) + "\n```\n",
        encoding="utf-8")
    verdicts.record(ROUND, report, by="critic")


def test_a_finish_removes_the_builds_shots_and_keeps_the_index_copies(opened, work, repo):
    rendered = shoot()
    passed(opened, work.rev())
    # The merge commit finish makes is the user's own, so the repo names who they are.
    repo.git("config", "user.name", "coder")
    repo.git("config", "user.email", "coder@example.test")

    done = finishing.finish(ROUND, "B1", by="coder")

    assert done.event is not None
    assert rendered.folder.parent in done.removed
    assert not render_step.build_dir("proj-a", "a-round", "B1").exists()
    assert rendered.copy.is_file()


@pytest.mark.parametrize("whole", [False, True], ids=["build", "round"])
def test_a_drop_removes_the_builds_shots_and_keeps_the_index_copies(opened, work, whole):
    rendered = shoot()

    if whole:
        dropped = dropping.drop(ROUND, by="operator", record="comms:7654321", run_by="lead")
    else:
        dropped = dropping.drop_build(ROUND, "B1", by="operator", record="comms:7654321",
                                      run_by="lead")

    assert rendered.folder.parent in dropped.removed
    assert not render_step.build_dir("proj-a", "a-round", "B1").exists()
    assert rendered.copy.is_file()


def test_the_store_is_in_rounds_data():
    assert render_step.store_dir() == paths.data_dir() / "shots"


def _build(path: Path):
    from moxi_rounds import builds

    return builds.current(folded(path), "B1")
