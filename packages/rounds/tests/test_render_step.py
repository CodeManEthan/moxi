"""The render verb, end to end: a round on the `fix` flow, a build in a real git repo,
and a stand-in render command that writes a set as the index contract asks, run
through `render_step.render`; and the index's checks, the sets it keeps, and the
removal of a build's sets."""

from __future__ import annotations

import json
import shlex
import shutil
import sys
from pathlib import Path

import pytest
from moxi import config as core_config
from moxi import proc
from moxi_dev.testing import need_symlinks
from test_check_by_memory import hold_place

from moxi_rounds import (check_line, checking, commissioning, dropping, finishing, log, next_step,
                         opening, paths, places, render_step, report_block, showing,
                         steps, verdicts)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.errors import Refused, RoundsError

ROUND = "proj-a/a-round"

#: The stand-in command: it writes one shot of each page asked for (or of `rounds`),
#: and an index, as the mode named last says.
STAND_IN = r'''
import json, pathlib, sys

(shots, round_, stage, tip, since, pages, widths, dark, at, mode_file) = sys.argv[1:11]
mode = pathlib.Path(mode_file).read_text(encoding="utf-8").strip()
folder = pathlib.Path(shots)
if mode == "fail":
    print("the shot run broke")
    sys.exit(3)
if mode == "nothing":
    sys.exit(0)
if mode == "grow":
    import time
    held = b"x" * (512 << 20)
    time.sleep(60)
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
elif mode == "missing":
    index["missing"] = [{"page": one["page"], "why": "no render test"}
                        for one in index["pages"]]
    index["pages"] = []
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


class Mode(dict):
    """The stand-in's mode, kept in the file the command names: `mode["now"] = ...`
    sets it for the next run."""

    def __init__(self, path: Path, stand_in: Path):
        super().__init__()
        self.path, self.stand_in = path, stand_in
        self["now"] = "set"

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self.path.write_text(value, encoding="utf-8")


@pytest.fixture
def command(stand_in, tmp_path) -> Mode:
    """The stand-in's mode (`set` until the test gives one). `config(mode)` gives the
    project's render table that runs the stand-in."""
    return Mode(tmp_path / "stand_in_mode.txt", stand_in)


def config(mode: Mode, *, render: bool = True, needs: str = "", lock: str = "") -> str:
    """proj-a's config: its check, and with `render` its render command, the stand-in,
    and the lines `needs` in its render table; `lock` is the `[check_lock]` table's."""
    check = shlex.join([sys.executable, "-c", "print('the check passed')"])
    text = f"[projects.proj-a]\ncheck = {{ command = {json.dumps(check)} }}\n"
    if render:
        words = [sys.executable, str(mode.stand_in), "{shots}",
                 "{round}", "{stage}", "{tip}", "{since}", "{pages}", "{widths}",
                 "{dark_widths}", "{shot_at}", str(mode.path)]
        text += f"[projects.proj-a.render]\ncommand = {json.dumps(words)}\n{needs}"
    return text + (f"[check_lock]\n{lock}" if lock else "")


@pytest.fixture
def opened(repo, tmp_path, write_config, command):
    """The round, in the `fix` flow, in a repo that declares a check and a render
    command, its stage B1 declared. Returns the round's log."""
    write_config(config(command))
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
    assert rendered.shots_dir == render_step.set_dir("proj-a", "a-round", "B1", tip)
    assert (rendered.shots_dir / "rounds-390-shown.png").is_file()
    event = ran(opened)[-1]
    assert (event["shot_at"], event["tip"], event["exit_code"], event["pages"],
            event["missing"], event["problems"]) == ("tip", tip, 0, 1, [], [])
    assert rendered.copy == opened.parent / f"shots-B1-{tip[:12]}.json"
    copied = json.loads(rendered.copy.read_text())
    assert copied["made_by"] == "stand-in"
    assert Path(copied["folder"]).expanduser() == rendered.shots_dir
    assert rendered.output.name == "render-1.log"
    assert "{" not in " ".join(rendered.argv)
    # The set waits for its judge: the step is still owed.
    assert row(opened).state == steps.READY


def test_a_render_run_recreates_its_missing_scratch_dir(opened, work):
    state = folded(opened)
    build = _build(opened)
    commissioned = checking.commission_of(state, build)
    scratch = Path(places.expand_home(commissioned["scratch"]))
    shutil.rmtree(scratch)
    said = []

    rendered = shoot(say=said.append)

    marker = places.read_marker(scratch / places.SCRATCH_MARKER)
    assert marker is not None
    assert marker.names(round=ROUND, stage="B1", repo="proj-a", branch="work")
    assert rendered.has_set and rendered.output.parent == scratch
    assert said == [
        f"the scratch folder {scratch} of B1 was missing; made it again, empty. "
        "rounds removes it when the build ends; never remove it yourself"]


def test_the_placeholders_are_filled_for_the_build(opened, work, fenced, monkeypatch):
    home_shots_dir = fenced.profile_dir("shots")
    monkeypatch.setattr(render_step, "store_dir", lambda env=None: home_shots_dir)
    rendered = shoot()

    words = rendered.argv[2:]
    assert words[0].startswith("~")
    assert words[:4] == (places.contract_home(str(rendered.shots_dir)), ROUND, "B1",
                         work.rev())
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


def test_the_verb_refuses_with_no_command(opened, work, command, write_config):
    # Taken out of the config after the commission recorded it.
    write_config(config(command, render=False))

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
    assert rendered.shots_dir == render_step.set_dir("proj-a", "a-round", "B1", tip) / "base"
    assert rendered.argv[4:6] == ("B1", base) and rendered.argv[7] == "answers"
    assert rendered.argv[10] == "base"
    assert rendered.copy == opened.parent / f"shots-B1-{tip[:12]}-base.json"
    event = ran(opened)[-1]
    assert event["shot_at"] == "base" and render_step.is_base_set(event, "answers")
    scratch = Path(checking.commission_of(folded(opened), _build(opened))["scratch"])
    assert not (scratch.expanduser() / render_step.BASE_WORKTREE).exists()
    assert "render-base" not in repo.git("worktree", "list")


#: The render test the build adds, which alone draws the page `answers`.
TIP_TEST = "pkg/tests/test_answers_page.py"


def tip_index_naming(rendered: render_step.Rendered, test: str) -> None:
    """Rewrite the tip set's index so its page `answers` was shot by `test`, in a run of
    the package `pkg`."""
    index_path = rendered.shots_dir / render_step.INDEX_FILE
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index["runs"] = [{"package": "pkg"}]
    for record in index["pages"]:
        record["test"] = test
    index_path.write_text(json.dumps(index), encoding="utf-8")


def seen_at_base(monkeypatch) -> list:
    """What the base worktree holds of `TIP_TEST` and of the page when the command
    runs: None for a file it lacks."""
    seen = []
    held = checking.run_held

    def run_held(taken, argv, *, cwd, **rest):
        seen.append(tuple((Path(cwd) / one).read_text(encoding="utf-8")
                          if (Path(cwd) / one).exists() else None
                          for one in (TIP_TEST, "page.html")))
        return held(taken, argv, cwd=cwd, **rest)

    monkeypatch.setattr(checking, "run_held", run_held)
    return seen


def test_a_base_run_shoots_a_page_by_the_tip_s_test_the_base_lacks(
        opened, work, monkeypatch, capsys):
    work.commit(TIP_TEST, "def test_shows_answers():\n    pass")
    judged(opened, work.rev(), before=True, page="answers")
    tip_index_naming(shoot(), "tests/test_answers_page.py::test_shows_answers[light]")
    seen = seen_at_base(monkeypatch)
    said = []

    rendered = shoot(at_base=True, say=said.append)

    assert rendered.has_set
    assert seen == [("def test_shows_answers():\n    pass\n", None)]
    assert said == [f"the base {rendered.head[:12]} takes the tip's {TIP_TEST}, which it "
                    "lacks, to shoot its pages"]


def test_a_base_run_keeps_the_base_s_own_test_where_it_holds_the_one_named(
        opened, repo, monkeypatch, write_config):
    repo.commit(TIP_TEST, "def test_shows_answers():\n    assert 'base'")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    work = type(repo)(made.worktree)
    work.commit(TIP_TEST, "def test_shows_answers():\n    assert 'tip'")
    judged(opened, work.rev(), before=True, page="answers")
    tip_index_naming(shoot(), "tests/test_answers_page.py::test_shows_answers")
    seen = seen_at_base(monkeypatch)
    said = []

    shoot(at_base=True, say=said.append)

    assert seen == [("def test_shows_answers():\n    assert 'base'\n", None)]
    assert said == []


def test_a_base_run_lays_the_tip_s_whole_file_where_the_base_holds_it_without_the_test(
        opened, repo, monkeypatch):
    repo.commit(TIP_TEST, "def test_other():\n    assert 'base'")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    work = type(repo)(made.worktree)
    tip_file = "def test_other():\n    assert 'tip'\n\n\ndef test_shows_answers():\n    pass"
    work.commit(TIP_TEST, tip_file)
    judged(opened, work.rev(), before=True, page="answers")
    tip_index_naming(shoot(), "tests/test_answers_page.py::test_shows_answers")
    seen = seen_at_base(monkeypatch)
    said = []

    rendered = shoot(at_base=True, say=said.append)

    # The base's other test in the file is the tip's version afterwards.
    assert rendered.has_set
    assert seen == [(tip_file + "\n", None)]
    assert said == [f"the base {rendered.head[:12]} takes the tip's {TIP_TEST}, which it "
                    "lacks, to shoot its pages"]


def refused_line(rendered: render_step.Rendered) -> str:
    return (f"the base {rendered.head[:12]} does not take the tip's {TIP_TEST}: its place "
            "there is a link or leads out of the base's tree, so its pages are shot "
            "without it")


def test_a_base_run_lays_nothing_through_a_linked_tests_dir_of_the_base(
        opened, repo, monkeypatch, tmp_path):
    need_symlinks()
    repo.git("config", "core.symlinks", "true")
    outside = tmp_path / "outside"
    outside.mkdir()
    (repo.root / "pkg").mkdir()
    (repo.root / "pkg" / "tests").symlink_to(outside, target_is_directory=True)
    repo.git("add", "--", "pkg/tests")
    repo.git("commit", "-q", "-m", "a linked tests folder")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    work = type(repo)(made.worktree)
    work.git("rm", "-q", "--", "pkg/tests")
    work.commit(TIP_TEST, "def test_shows_answers():\n    pass")
    judged(opened, work.rev(), before=True, page="answers")
    tip_index_naming(shoot(), "tests/test_answers_page.py::test_shows_answers")
    seen = seen_at_base(monkeypatch)
    said = []

    rendered = shoot(at_base=True, say=said.append)

    assert list(outside.iterdir()) == []
    assert rendered.has_set and seen == [(None, None)]
    assert said == [refused_line(rendered)]


def test_a_base_run_lays_nothing_over_a_linked_file_of_the_base(
        opened, repo, monkeypatch, tmp_path):
    need_symlinks()
    repo.git("config", "core.symlinks", "true")
    outside = tmp_path / "outside.py"
    outside.write_text("kept", encoding="utf-8")
    (repo.root / "pkg" / "tests").mkdir(parents=True)
    (repo.root / TIP_TEST).symlink_to(outside)
    repo.git("add", "--", TIP_TEST)
    repo.git("commit", "-q", "-m", "a linked test file")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    work = type(repo)(made.worktree)
    work.git("rm", "-q", "--", TIP_TEST)
    work.commit(TIP_TEST, "def test_shows_answers():\n    pass")
    judged(opened, work.rev(), before=True, page="answers")
    tip_index_naming(shoot(), "tests/test_answers_page.py::test_shows_answers")
    seen = seen_at_base(monkeypatch)
    said = []

    rendered = shoot(at_base=True, say=said.append)

    assert outside.read_text(encoding="utf-8") == "kept"
    assert rendered.has_set and seen == [("kept", None)]
    assert said == [refused_line(rendered)]


def test_a_run_at_base_is_refused_with_no_before_finding(opened, work):
    judged(opened, work.rev(), page="answers")

    with pytest.raises(Refused, match="no open render finding of B1 is marked before"):
        shoot(at_base=True)


def hold_lock(holder) -> None:
    """The machine's check lock, held by another process until the test ends."""
    path = checking.lock_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    holder(path)


def test_a_run_refused_for_a_busy_lock_leaves_the_last_set(opened, work, holder):
    shots_dir = shoot().shots_dir
    before = sorted(one.name for one in shots_dir.iterdir())
    hold_lock(holder)

    with pytest.raises(Refused, match="run it again once those are done"):
        shoot(wait=False)

    assert len(ran(opened)) == 1
    assert sorted(one.name for one in shots_dir.iterdir()) == before
    assert (shots_dir / "index.json").is_file()


def test_a_base_run_refused_for_a_busy_lock_leaves_the_base_set(opened, work, repo,
                                                                holder):
    judged(opened, work.rev(), before=True, page="answers")
    base_dir = shoot(at_base=True).shots_dir
    before = sorted(one.name for one in base_dir.iterdir())
    hold_lock(holder)

    with pytest.raises(Refused, match="run it again once those are done"):
        shoot(at_base=True, wait=False)

    assert sorted(one.name for one in base_dir.iterdir()) == before
    assert "render-base" not in repo.git("worktree", "list")


# -- its place beside a running check ---------------------------------------------------

@pytest.fixture
def held_runs(monkeypatch) -> list:
    """The place each run of the command held, with its holder record as the command
    started: `(check_line.Taken, record)`."""
    found = []
    real = checking.run_held

    def run_held(taken, *args, **kwargs):
        found.append((taken, check_line.read_holder(taken.path)))
        return real(taken, *args, **kwargs)

    monkeypatch.setattr(checking, "run_held", run_held)
    return found


@pytest.mark.parametrize("at_base", [False, True], ids=["tip", "base"])
def test_a_run_that_declares_its_memory_starts_beside_a_check(
        opened, work, command, write_config, holder, monkeypatch, held_runs, at_base):
    if at_base:
        judged(opened, work.rev(), before=True, page="answers")
    # Set after the build was commissioned: the run reads the settings as they stand.
    write_config(config(command, needs="memory_mib = 100\nworkers = 1\n",
                        lock="at_once = 2\nworkers_max = 9\n"))
    hold_place(holder, 1, memory_mib=7168, workers=8)
    monkeypatch.setattr(check_line, "available_mib", lambda: 7268)

    assert shoot(at_base=at_base, wait=False).has_set

    [(taken, record)] = held_runs
    assert (taken.k, taken.decision.reason, taken.decision.need_mib) == (2, "beside", 7268)
    assert (record["step"], record["memory_mib"], record["workers"]) == ("render", 100, 1)


@pytest.mark.parametrize(("needs", "available_mib", "said"), [
    ("memory_mib = 100\nworkers = 1\n", 7267, "available"),
    ("memory_mib = 100\nworkers = 2\n", 7268, "test workers 8 of 9 in use, yours 2"),
    ("workers = 1\n", 7268, "this check declares no memory_mib, so it runs only alone"),
], ids=["memory", "workers", "undeclared"])
def test_a_run_the_line_holds_back_is_refused_with_its_reason(
        opened, work, command, write_config, holder, monkeypatch, held_runs, needs,
        available_mib, said):
    write_config(config(command, needs=needs, lock="at_once = 2\nworkers_max = 9\n"))
    hold_place(holder, 1, memory_mib=7168, workers=8)
    monkeypatch.setattr(check_line, "available_mib", lambda: available_mib)

    with pytest.raises(Refused, match=said):
        shoot(wait=False)

    assert held_runs == [] and ran(opened) == []


def test_a_run_that_declares_no_memory_waits_for_the_check_to_end(
        opened, work, command, write_config, holder, monkeypatch, held_runs):
    write_config(config(command, lock="at_once = 2\n"))
    check = hold_place(holder, 1, memory_mib=100)
    monkeypatch.setattr(check_line, "available_mib", lambda: 1 << 20)
    said = []

    def say(line):
        said.append(line)
        if not check.stdin.closed:
            check.stdin.close()

    assert shoot(say=say).has_set

    assert "this check declares no memory_mib, so it runs only alone" in said[0]
    [(taken, record)] = held_runs
    assert (taken.k, taken.decision.reason) == (1, "alone")
    assert "memory_mib" not in record and "workers" not in record


@pytest.mark.parametrize("own_peaks", [0, 5], ids=["declared", "its-own-peaks"])
def test_a_runs_need_by_package_is_never_the_checks_estimate(
        opened, work, command, write_config, holder, monkeypatch, held_runs, own_peaks):
    write_config(config(command, needs="memory_mib = 100\n",
                        lock="at_once = 2\nneed_mib = 50000\nby_package = true\n"
                             "reserve_growth = true\nreserve_mib = 10\ngrowth_mib = 20\n"))
    path, measure = checking.lock_file(), check_line.system_measure()
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(5):
        check_line.remember_peak(path, "proj-a", "check", 40000, measure=measure)
    for _ in range(own_peaks):
        check_line.remember_peak(path, "proj-a", "render", 300, measure=measure)
    figure = 300 if own_peaks else 100
    hold_place(holder, 1, expect_mib=1000, use_mib=400)
    monkeypatch.setattr(check_line, "available_mib", lambda: 600 + figure + 30)

    assert shoot(wait=False).has_set

    [(taken, record)] = held_runs
    assert (taken.k, taken.decision.need_mib) == (2, figure + 30)
    assert taken.decision.own_need.by_declared is (own_peaks == 0)
    assert record["expect_mib"] == figure


def test_the_declared_figures_fill_the_command(command, write_config):
    write_config('[projects.proj-a.render]\ncommand = ["shoot", "{memory_mib}", '
                 '"-n{workers}", "{shots}"]\nmemory_mib = 512\n')

    assert render_step.command_of(own.load(), "proj-a") == [
        "shoot", "512", "-n{workers}", "{shots}"]


# -- its memory cap ---------------------------------------------------------------------

def test_a_run_that_declares_its_memory_is_capped_as_a_check_is(
        opened, work, command, write_config):
    core_config.set_value("moxi", "memory_cap.checks", value=True, by="test")
    write_config(config(command, needs="memory_mib = 512\n"))

    rendered = shoot()

    assert rendered.has_set and rendered.cap == {"cap_mib": 512}


@pytest.mark.skipif(sys.platform == "win32", reason="the watch backend is POSIX's")
def test_a_run_its_cap_ends_says_so(opened, work, command, write_config, capsys):
    from moxi import cli

    core_config.set_value("moxi", "memory_cap.checks", value=True, by="test")
    write_config(config(command, needs="memory_mib = 128\n"))
    command["now"] = "grow"

    assert cli.main(["rounds", "render", ROUND, "B1", "--as", "coder"]) == 1

    assert ("no set, the command was ended for memory at its cap, 128 MiB "
            "(render.memory_mib)") in capsys.readouterr().out
    assert ran(opened)[-1]["pages"] is None


def test_a_run_that_declares_no_memory_runs_where_caps_are_required(opened, work, command,
                                                                    write_config):
    write_config(config(command))
    core_config.set_value("moxi", "memory_cap.required", value=True, by="test")

    rendered = shoot()

    assert rendered.has_set and rendered.cap == {}


def test_a_run_whose_cap_is_refused_asks_for_no_place(opened, work, command, write_config,
                                                      monkeypatch):
    def refuse(memory_mib, *, env=None):
        raise proc.CapError("no cap backend")

    write_config(config(command, needs="memory_mib = 512\n"))
    monkeypatch.setattr(checking, "check_cap", refuse)

    with pytest.raises(RoundsError, match="no cap backend"):
        shoot()

    assert ran(opened) == [] and check_line.tickets(checking.lock_file()) == []


def test_a_build_keeps_its_two_newest_sets(opened, work):
    first = shoot().shots_dir
    work.commit("two.html", "<p>two</p>")
    second = shoot().shots_dir
    work.commit("three.html", "<p>three</p>")
    third = shoot()

    assert third.removed == (first,)
    assert not first.exists() and second.is_dir() and third.shots_dir.is_dir()


def test_remove_sets_removes_the_builds_shots(opened, work):
    shots_dir = shoot().shots_dir

    removed, kept = render_step.remove_sets("proj-a", "a-round", "B1")

    assert removed == (shots_dir.parent,) and kept == ()
    assert not shots_dir.parent.exists()
    assert render_step.remove_sets("proj-a", "a-round", "B1") == ((), ())


def test_the_command_says_where_the_set_is(opened, work, capsys):
    from moxi_rounds.cli import main

    assert main(["render", ROUND, "B1", "--as", "coder"]) == 0

    tip = work.rev()
    said = capsys.readouterr().out
    shots_dir = render_step.set_dir("proj-a", "a-round", "B1", tip)
    assert f"render {ROUND} B1 at {tip[:12]}: 1 page shot" in said
    assert f"set: {shots_dir}\n" in said
    assert f"index: {shots_dir / 'index.json'}\n" in said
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


# -- what next says at the step ------------------------------------------------------

def render_group() -> dict:
    """The group `next` gives B1's render step."""
    read = own.load()
    found = showing.show(ROUND, settings=read, refresh=False)
    seen = checking.seen_of(found.state, ROUND, settings=read)
    every = steps.of(found.state, name=ROUND, on_closed=found.on_closed,
                     register=found.register, seen=seen)
    step = next(one for one in every if one.step == "render" and one.stage == "B1")
    return next_step.group(found, step, read["models"], seen)


RUN = f"moxi rounds render {ROUND} B1, or moxi rounds render in the build's worktree"


def test_next_names_the_verb_the_judges_report_and_its_criteria(opened, work):
    group = render_group()

    assert group["then"] == [RUN]
    assert (group["by"], group["claim"]) == ("judge", f"moxi rounds claim {ROUND} B1 "
                                                      "--role judge")
    assert group["write"].startswith(f"{opened.parent}/render-B1.md with the block from: "
                                     "moxi rounds next --schema step")
    assert group["criteria"] == list(next_step.RENDER_CRITERIA)
    assert "brief" not in group
    said = next_step._group_lines({"round": ROUND, "flow": "fix"}, group)
    assert f"criteria: {next_step.RENDER_CRITERIA[0]}" in said


def test_next_sends_a_set_that_waits_to_its_judge(opened, work):
    shots_dir = shoot().shots_dir

    group = render_group()

    assert group["reads"][0] == (f"the set in {shots_dir}: {shots_dir}/index.json and the "
                                 "images it names")
    assert group["then"] == [f"the judge reads the set in {shots_dir} and writes "
                             f"render-B1.md, then: moxi rounds verdict {ROUND} "
                             f"{opened.parent}/render-B1.md"]


def test_next_gives_the_projects_render_brief(opened, work, command, write_config):
    write_config(config(command) + 'brief = ["the tables hold long names"]\n')

    assert render_group()["brief"] == ["the tables hold long names"]


def test_next_names_the_base_run_for_a_finding_marked_before(opened, work):
    shoot()
    judged(opened, work.rev(), before=True)

    group = render_group()

    assert len(group["then"]) == 1
    assert group["then"][0].startswith(f"moxi rounds render {ROUND} B1 --at base: the "
                                       "pages of B1.")
    # A render verdict is on record, so the re-check's tier holds.
    assert group["tier"] == "third"


def test_next_sends_a_base_set_to_the_judge(opened, work):
    shoot()
    judged(opened, work.rev(), before=True)
    base = shoot(at_base=True).shots_dir

    group = render_group()

    assert group["then"][0].startswith(f"the judge reads the set in {base} and writes")
    assert any(one.startswith(f"the set at the build's merge base in {base}:")
               for one in group["reads"])


def reported(path: Path, head: str, *listed: dict) -> None:
    """A render report at `head` that lists `listed`, each an open major on `rounds`
    unless it says otherwise."""
    entries = [{"severity": "major", "state": report_block.OPEN, "text": "the column is cut",
                "page": "rounds", **one} for one in listed]
    log.append(path, "verdict.recorded",
               {"kind": report_block.STEP, "step": "render", "verdict": "fold-first",
                "pass": report_block.FULL, "stage": "B1", "head": head, "by": "judge",
                "findings": entries}, by="judge")


def test_next_names_a_fix_once_the_re_check_read_the_base_and_kept_it_open(opened, work):
    shoot()
    judged(opened, work.rev(), before=True)
    shoot(at_base=True)
    # The re-check read the base, did not see the defect there, and kept it open.
    reported(opened, work.rev(), {"id": "F1"})

    [then] = render_group()["then"]

    assert then.startswith("commit a fix of B1.F1 first:")
    assert render_step.asking_base(folded(opened), _build(opened)) == ()
    work.commit("page.html", "<p>a page, fixed</p>")
    assert render_group()["then"] == [RUN]


def test_a_finding_listed_again_before_any_base_run_still_asks_for_one(opened, work):
    shoot()
    judged(opened, work.rev(), before=True)
    work.commit("other.html", "<p>another page</p>")
    shoot()
    reported(opened, work.rev(), {"id": "F1", "before": True})

    then = render_group()["then"]

    assert then[0].startswith(f"moxi rounds render {ROUND} B1 --at base: the pages of "
                              "B1.F1,")
    assert render_step.asking_base(folded(opened), _build(opened)) == ("B1.F1",)


def test_a_before_finding_raised_after_the_base_run_asks_for_its_own(opened, work):
    shoot()
    judged(opened, work.rev(), before=True)
    shoot(at_base=True)
    # The re-check keeps F1 open as new and raises F2, which it thinks the page had.
    reported(opened, work.rev(), {"id": "F1"},
             {"id": "F2", "before": True, "page": "answers"})

    then = render_group()["then"]

    assert then[0].startswith(f"moxi rounds render {ROUND} B1 --at base: the pages of "
                              "B1.F2,")
    assert then[1].startswith("a fix of B1.F1 only (not of the findings that ask for "
                              "base pictures)")
    # A later report with no base run since F2 was raised leaves F2 asking.
    reported(opened, work.rev(), {"id": "F1"}, {"id": "F2", "page": "answers"})
    assert render_step.asking_base(folded(opened), _build(opened)) == ("B1.F2",)


@pytest.mark.parametrize(("mode", "why"), [("fail", "exit 3"),
                                           ("version", "its index failed a check")])
def test_a_failed_base_run_answers_nothing_and_waits_for_no_judge(opened, work, command,
                                                                  mode, why):
    shoot()
    judged(opened, work.rev(), before=True)
    command["now"] = mode
    assert not shoot(at_base=True).has_set
    failed = ran(opened)[-1]

    then = render_group()["then"]

    assert then[0].startswith(f"the run at the base at line {failed['n']} took no set "
                              f"({why}")
    assert ("fix projects.proj-a.render.command, or the operator's skip: moxi rounds "
            f"rule {ROUND} skip:render:B1 --record PTR; then run it again") in then[0]
    assert then[1].startswith(f"moxi rounds render {ROUND} B1 --at base: the pages of "
                              "B1.F1,")
    # A report after it changes nothing: the failed run answered no page.
    reported(opened, work.rev(), {"id": "F1", "before": True})
    assert render_step.asking_base(folded(opened), _build(opened)) == ("B1.F1",)


def test_a_base_run_that_names_the_page_missing_answers_it_at_once(opened, work, command):
    shoot()
    judged(opened, work.rev(), before=True)
    command["now"] = "missing"
    rendered = shoot(at_base=True)
    assert rendered.missing and rendered.pages == 0

    [then] = render_group()["then"]

    # No report read anything: the finding is new, and fixed as any.
    assert render_step.asking_base(folded(opened), _build(opened)) == ()
    assert then.startswith("commit a fix of B1.F1 first:")


def test_a_base_set_of_the_page_waits_for_the_judge_until_a_report_lists_it(opened, work):
    shoot()
    judged(opened, work.rev(), before=True)
    base = shoot(at_base=True).shots_dir

    assert render_group()["then"][0].startswith(f"the judge reads the set in {base}")
    assert render_step.asking_base(folded(opened), _build(opened)) == ("B1.F1",)


def test_a_base_set_taken_before_the_finding_was_marked_ends_no_ask(opened, work):
    shoot()
    # F2 is raised on the same page beside F1, and marked before only after the base set.
    reported(opened, work.rev(), {"id": "F1", "before": True}, {"id": "F2"})
    shoot(at_base=True)
    reported(opened, work.rev(), {"id": "F1"}, {"id": "F2", "before": True})

    then = render_group()["then"]

    assert render_step.asking_base(folded(opened), _build(opened)) == ("B1.F2",)
    assert then[0].startswith(f"moxi rounds render {ROUND} B1 --at base: the pages of "
                              "B1.F2,")
    assert then[1].startswith("a fix of B1.F1 only")


def test_next_asks_for_a_fix_first_when_the_last_verdict_read_the_tip(opened, work):
    shoot()
    judged(opened, work.rev())

    [then] = render_group()["then"]

    assert then.startswith("commit a fix of B1.")
    assert f"the last render verdict read {work.rev()[:12]}" in then and RUN in then


def test_next_names_the_verb_once_a_fix_is_committed(opened, work):
    shoot()
    judged(opened, work.rev())
    work.commit("page.html", "<p>a page, fixed</p>")

    assert render_group()["then"] == [RUN]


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
        'kind = "build"', 'switches = "none"', 'verdict = "publishable"',
        'pass = "full"', 'by = "critic"', 'model = "a-model"', 'stage = "B1"',
        f'head = "{head}"']) + "\n```\n",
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
    assert rendered.shots_dir.parent in done.removed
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

    assert rendered.shots_dir.parent in dropped.removed
    assert not render_step.build_dir("proj-a", "a-round", "B1").exists()
    assert rendered.copy.is_file()


def test_the_store_is_in_rounds_data():
    assert render_step.store_dir() == paths.data_dir() / "shots"


def _build(path: Path):
    from moxi_rounds import builds

    return builds.current(folded(path), "B1")
