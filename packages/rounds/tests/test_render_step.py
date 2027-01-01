"""The render verb, end to end: a round on the `fix` flow, a build in a real git repo,
and a stand-in render command that writes a set as the index contract asks, run
through `render_step.render`; and the index's checks, the sets it keeps, and the
removal of a build's sets."""

from __future__ import annotations

import json
import re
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

#: The stand-in command: it writes one shot of each page asked for (or of `rounds`) at
#: each width, and an index, as the mode named last says, with `+word` after it for
#: more: `clipped` gives a page a clipped read, `narrow` shoots 390 px alone. Its
#: pictures hold the commit shot, so the halves differ, but in the mode `same`; in the
#: mode `dist` they hold what `dist/page`, an ignored file the command builds only where
#: it is absent, holds: the checkout's page.html when it was built.
STAND_IN = r'''
import json, pathlib, sys

(shots, round_, stage, tip, since, pages, widths, dark, at, mode_file) = sys.argv[1:11]
mode, *extra = pathlib.Path(mode_file).read_text(encoding="utf-8").strip().split("+")
folder = pathlib.Path(shots)
if mode == "dist":
    built = pathlib.Path("dist") / "page"
    if not built.exists():
        built.parent.mkdir(exist_ok=True)
        page_file = pathlib.Path("page.html")
        built.write_bytes(page_file.read_bytes() if page_file.exists() else b"no page")
    made = built.read_bytes()
if "narrow" in extra:
    widths, dark = "390", ""
if mode == "fail" or (mode == "fail-base" and at == "base"):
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
        (folder / name).write_bytes(b"\x89PNG\r\n\x1a\n" + page.encode()
                                    + (b"" if mode == "same" else made if mode == "dist"
                                       else tip.encode()))
        index["pages"].append({
            "page": page, "stem": stem, "module": page.split(":")[0], "route": "",
            "data": "fixture", "why": "changed",
            "shots": [{"width": 390, "band": "shown", "theme": "light", "files": [name],
                       "cut": False},
                      *({"width": int(one), "band": "shown", "theme": "light",
                         "same_as": name} for one in widths.split(",") if one != "390"),
                      *({"width": int(one), "band": "hidden", "theme": "dark",
                         "same_as": name} for one in dark.split(",") if one)],
            "clipped": [{"width": 390, "band": "shown", "theme": "light", "text": "x"}]
                       if "clipped" in extra else []})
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


def judged(path: Path, head: str, *, before: bool = False, page: str = "rounds",
           id_: str = "F1") -> None:
    """A render report at `head` that raises `id_` on `page`, open."""
    finding = {"id": id_, "severity": "major", "state": report_block.OPEN,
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
    assert words[:4] == (places.contract_home(str(rendered.shots_dir)) + ".new", ROUND, "B1",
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


def kept_worktree(path: Path) -> Path:
    """The build's kept worktree, in its scratch folder."""
    scratch = Path(checking.commission_of(folded(path), _build(path))["scratch"])
    return scratch.expanduser() / render_step.WORKTREE


def listed_worktrees(repo) -> list[Path]:
    """The worktrees git lists for `repo`, as paths: git prints forward slashes on
    every system, so its text is never compared with a path's own."""
    return [Path(line.removeprefix("worktree "))
            for line in repo.git("worktree", "list", "--porcelain").splitlines()
            if line.startswith("worktree ")]


def test_both_halves_are_shot_in_the_kept_worktree_and_compared(opened, work, repo,
                                                                command):
    command["now"] = "same"
    base, tip = repo.rev("main"), work.rev()
    (work.root / "loose.txt").write_text("not committed")
    (work.root / "page.html").write_text("<p>changed, not committed</p>")

    rendered = shoot()

    assert rendered.has_set and (rendered.tip, rendered.merge_base) == (tip, base)
    tip_dir = render_step.set_dir("proj-a", "a-round", "B1", tip)
    assert rendered.shots_dir == tip_dir
    halves = [json.loads((one / render_step.HALF_FILE).read_text())
              for one in (tip_dir, tip_dir / "base")]
    assert halves == [{"shot_at": "tip", "tip": tip, "merge_base": base},
                      {"shot_at": "base", "tip": tip, "merge_base": base}]
    base_index = json.loads((tip_dir / "base" / "index.json").read_text())
    assert (base_index["head"], base_index["at"], base_index["since"]) == (base, "base", base)
    compared = json.loads((tip_dir / render_step.COMPARE_FILE).read_text())
    assert (compared["tip"], compared["merge_base"]) == (tip, base)
    assert compared["counts"] == {"same": 5, "differs": 0, "new": 0, "gone": 0,
                                  "unseen": 0}
    assert compared["pictures"][0] == {
        "id": "rounds|fixture|390|shown|light", "page": "rounds", "data": "fixture", "width": 390, "band": "shown",
        "theme": "light", "compare": "same", "files": ["rounds-390-shown.png"],
        "base_files": ["base/rounds-390-shown.png"]}
    assert rendered.compare == compared["counts"]
    assert rendered.compare_copy == opened.parent / f"shots-B1-{tip[:12]}-compare.json"
    assert json.loads(rendered.compare_copy.read_text())["counts"] == compared["counts"]
    assert (opened.parent / f"shots-B1-{tip[:12]}-base.json").is_file()
    event = ran(opened)[-1]
    assert (event["shot_at"], event["merge_base"], event["compare"]) == (
        "tip", base, compared["counts"])
    assert (event["base_half"]["head"], event["base_half"]["exit_code"],
            event["base_half"]["pages"]) == (base, 0, 1)
    assert len(ran(opened)) == 1
    # The build's own worktree is left as it was, and nothing of it is shot.
    assert (work.root / "loose.txt").read_text() == "not committed"
    assert work.git("rev-parse", "--abbrev-ref", "HEAD").strip() == "work"
    kept = kept_worktree(opened)
    assert kept.is_dir() and not (kept / "loose.txt").exists()
    assert kept in listed_worktrees(repo)


#: The render test the build adds, which alone draws the page `answers`.
TIP_TEST = "pkg/tests/test_answers_page.py"


def tip_index_naming(shots_dir: Path, test: str) -> None:
    """Name `test` and its package in the stand-in's tip index."""
    index_path = shots_dir / render_step.INDEX_FILE
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index["runs"] = [{"package": "pkg"}]
    for record in index["pages"]:
        record["test"] = test
    index_path.write_text(json.dumps(index), encoding="utf-8")


def seen_at_base(monkeypatch, test: str) -> list:
    """Add the test to the tip index and read the base's test and page before shooting."""
    seen = []
    held = checking.run_held

    def run_held(taken, argv, *, cwd, **rest):
        if argv[-2] == render_step.AT_BASE:
            seen.append(tuple((Path(cwd) / one).read_text(encoding="utf-8")
                              if (Path(cwd) / one).exists() else None
                              for one in (TIP_TEST, "page.html")))
        result = held(taken, argv, cwd=cwd, **rest)
        if argv[-2] == render_step.AT_TIP:
            tip_index_naming(Path(argv[2]), test)
        return result

    monkeypatch.setattr(checking, "run_held", run_held)
    return seen


def test_the_base_half_shoots_a_page_with_the_tip_s_test(opened, work, monkeypatch):
    work.commit(TIP_TEST, "def test_shows_answers():\n    pass")
    judged(opened, work.rev(), before=True, page="answers")
    seen = seen_at_base(monkeypatch, "tests/test_answers_page.py::test_shows_answers[light]")
    said = []

    rendered = shoot(say=said.append)

    assert rendered.has_set
    assert seen == [("def test_shows_answers():\n    pass\n", None)]
    base = rendered.merge_base
    assert rendered.base_half["head"] == base
    compared = json.loads((rendered.shots_dir / render_step.COMPARE_FILE).read_text())
    assert compared["merge_base"] == base
    assert compared["pictures"][0]["base_files"] == ["base/answers-390-shown.png"]
    assert said == [f"the base {base[:12]} takes the tip's {TIP_TEST}, which it "
                    "lacks, to shoot its pages"]


def test_the_base_half_keeps_the_base_s_own_test(opened, repo, monkeypatch):
    repo.commit(TIP_TEST, "def test_shows_answers():\n    assert 'base'")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    work = type(repo)(made.worktree)
    work.commit(TIP_TEST, "def test_shows_answers():\n    assert 'tip'")
    judged(opened, work.rev(), before=True, page="answers")
    seen = seen_at_base(monkeypatch, "tests/test_answers_page.py::test_shows_answers")
    said = []

    shoot(say=said.append)

    assert seen == [("def test_shows_answers():\n    assert 'base'\n", None)]
    assert said == []


def test_the_base_half_lays_the_whole_tip_file_if_the_base_lacks_the_test(
        opened, repo, monkeypatch):
    repo.commit(TIP_TEST, "def test_other():\n    assert 'base'")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    work = type(repo)(made.worktree)
    tip_file = "def test_other():\n    assert 'tip'\n\n\ndef test_shows_answers():\n    pass"
    work.commit(TIP_TEST, tip_file)
    judged(opened, work.rev(), before=True, page="answers")
    seen = seen_at_base(monkeypatch, "tests/test_answers_page.py::test_shows_answers")
    said = []

    rendered = shoot(say=said.append)

    # The base's other test in the file is the tip's version afterwards.
    assert rendered.has_set
    assert seen == [(tip_file + "\n", None)]
    assert said == [f"the base {rendered.merge_base[:12]} takes the tip's {TIP_TEST}, "
                    "which it lacks, to shoot its pages"]


def refused_line(rendered: render_step.Rendered) -> str:
    return (f"the base {rendered.merge_base[:12]} does not take the tip's {TIP_TEST}: "
            "its place there is a link or leads out of the base's tree, so its pages are "
            "shot without it")


def test_the_base_half_lays_nothing_through_a_linked_tests_dir(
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
    seen = seen_at_base(monkeypatch, "tests/test_answers_page.py::test_shows_answers")
    said = []

    rendered = shoot(say=said.append)

    assert list(outside.iterdir()) == []
    assert rendered.has_set and seen == [(None, None)]
    assert said == [refused_line(rendered)]


def test_the_base_half_lays_nothing_over_a_linked_test_file(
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
    seen = seen_at_base(monkeypatch, "tests/test_answers_page.py::test_shows_answers")
    said = []

    rendered = shoot(say=said.append)

    assert outside.read_text(encoding="utf-8") == "kept"
    assert rendered.has_set and seen == [("kept", None)]
    assert said == [refused_line(rendered)]


def test_a_command_whose_pictures_differ_reads_differs(opened, work, command):
    command["now"] = "by-head"

    rendered = shoot()

    assert rendered.compare == {"same": 0, "differs": 5, "new": 0, "gone": 0, "unseen": 0}


def test_the_kept_worktree_is_moved_to_the_next_tip_or_made_again(opened, work, repo):
    shoot()
    kept = kept_worktree(opened)
    (kept / "left.txt").write_text("left by the last run")
    work.commit("page.html", "<p>the page again</p>")

    rendered = shoot()

    assert rendered.has_set and rendered.compare is not None
    assert not (kept / "left.txt").exists()
    shutil.rmtree(kept)
    work.commit("page.html", "<p>and again</p>")

    again = shoot()

    assert again.has_set and again.compare is not None and kept.is_dir()
    assert listed_worktrees(repo).count(kept) == 1


def test_a_failed_base_half_leaves_the_tip_set_standing(opened, work, command):
    command["now"] = "fail-base"

    rendered = shoot()

    assert rendered.has_set and rendered.pages == 1
    assert rendered.compare is None and rendered.compare_copy is None
    assert rendered.base_half["exit_code"] == 3 and rendered.base_half["pages"] is None
    assert not (rendered.shots_dir / render_step.COMPARE_FILE).exists()
    event = ran(opened)[-1]
    assert event["compare"] is None and event["base_half"]["exit_code"] == 3
    assert "the shot run broke" in Path(
        places.expand_home(event["base_half"]["output"])).read_text()


def test_a_failed_tip_half_shoots_no_base(opened, work, command):
    command["now"] = "fail"

    rendered = shoot()

    assert not rendered.has_set and rendered.base_half is None
    assert ran(opened)[-1]["base_half"] is None


def test_a_set_is_recorded_while_its_tip_is_on_the_branch_line(opened, work, monkeypatch):
    tip = work.rev()
    real = checking.run_held
    calls = []

    def run_held(*args, **kwargs):
        if not calls:
            work.commit("more.html", "<p>committed meanwhile</p>")
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(checking, "run_held", run_held)

    rendered = shoot()

    assert rendered.has_set and rendered.tip == tip
    assert ran(opened)[-1]["tip"] == tip


def test_a_rewritten_branch_records_nothing_and_says_so(opened, work, monkeypatch):
    real = checking.run_held
    calls = []

    def run_held(*args, **kwargs):
        if not calls:
            work.git("commit", "--amend", "--quiet", "-m", "rewritten")
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(checking, "run_held", run_held)

    with pytest.raises(Refused, match="was rewritten while the render command ran"):
        shoot()
    assert ran(opened) == []


def test_a_half_counts_only_with_the_runs_two_commits(tmp_path):
    render_step.write_half(tmp_path, shot_at="base", tip="a" * 40, merge_base="b" * 40)

    assert render_step.half_problem(tmp_path, shot_at="base", tip="a" * 40,
                                    merge_base="b" * 40) is None
    assert "not at base with cccccccccccc" in render_step.half_problem(
        tmp_path, shot_at="base", tip="c" * 40, merge_base="b" * 40)
    assert "not at base with aaaaaaaaaaaa and dddddddddddd" in render_step.half_problem(
        tmp_path, shot_at="base", tip="a" * 40, merge_base="d" * 40)
    assert render_step.half_problem(tmp_path / "none", shot_at="base", tip="a" * 40,
                                    merge_base="b" * 40) is not None


def index_of(*shots: dict, page: str = "rounds") -> dict:
    return {"pages": [{"page": page, "data": "fixture", "shots": list(shots)}]}


def test_the_compare_reads_bytes_alone_and_names_new_and_gone(tmp_path):
    tip_dir, base_dir = tmp_path / "set", tmp_path / "set" / "base"
    base_dir.mkdir(parents=True)
    for where, name, data in ((tip_dir, "a.png", b"one"), (base_dir, "a.png", b"one"),
                              (tip_dir, "b.png", b"two"), (base_dir, "b.png", b"2"),
                              (tip_dir, "c.png", b"new"), (base_dir, "d.png", b"old")):
        (where / name).write_bytes(data)
    shot = {"band": "shown", "theme": "light"}
    tips = index_of({**shot, "width": 390, "files": ["a.png"]},
                    {**shot, "width": 1280, "files": ["b.png"]},
                    {**shot, "width": 1440, "same_as": "a.png"},
                    {**shot, "width": 1920, "files": ["c.png"]})
    bases = index_of({**shot, "width": 390, "files": ["a.png"]},
                     {**shot, "width": 1280, "files": ["b.png"]},
                     {**shot, "width": 1440, "files": ["a.png"]},
                     {**shot, "width": 390, "theme": "dark", "files": ["d.png"]})

    compared = render_step.compare(tip_dir, tips, base_dir, bases, name=ROUND,
                                   stage="B1", tip="a" * 40, merge_base="b" * 40)

    said = [(one["width"], one["theme"], one["compare"]) for one in compared["pictures"]]
    assert said == [(390, "light", "same"), (1280, "light", "differs"),
                    (1440, "light", "same"), (1920, "light", "new"),
                    (390, "dark", "gone")]
    assert compared["counts"] == {"same": 2, "differs": 1, "new": 1, "gone": 1,
                                  "unseen": 0}
    assert compared["pictures"][-1]["base_files"] == ["base/d.png"]
    assert "files" not in compared["pictures"][-1]


def hold_lock(holder) -> None:
    """The machine's check lock, held by another process until the test ends."""
    path = checking.lock_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    holder(path)


def test_a_run_refused_for_a_busy_lock_leaves_the_last_set(opened, work, holder):
    shots_dir = shoot().shots_dir
    before = sorted(one.name for one in shots_dir.iterdir())
    work.commit("page.html", "<p>the page again</p>")
    hold_lock(holder)

    with pytest.raises(Refused, match="run it again once those are done"):
        shoot(wait=False)

    assert len(ran(opened)) == 1
    assert sorted(one.name for one in shots_dir.iterdir()) == before
    assert (shots_dir / "index.json").is_file()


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


def test_a_run_that_declares_its_memory_starts_beside_a_check(
        opened, work, command, write_config, holder, monkeypatch, held_runs):
    # Set after the build was commissioned: the run reads the settings as they stand.
    write_config(config(command, needs="memory_mib = 100\nworkers = 1\n",
                        lock="at_once = 2\nworkers_max = 9\n"))
    hold_place(holder, 1, memory_mib=7168, workers=8)
    monkeypatch.setattr(check_line, "available_mib", lambda: 7268)

    assert shoot(wait=False).has_set

    # Both halves run under the one place the run took.
    (taken, record), (also, _record) = held_runs
    assert also is taken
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
    (taken, record), (also, _record) = held_runs
    assert also is taken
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

    (taken, record), _base = held_runs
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

    assert group["reads"][0] == (
        f"the set in {shots_dir}: only the pictures below, of the 5 that "
        f"{shots_dir}/compare.json reads differs, new or gone or that show the page of an "
        f"open render finding; each base picture is in {shots_dir}/base")
    mark = ran(opened)[-1]["mark"]
    assert re.fullmatch(r"[0-9a-f]{16}", mark)
    assert (f'the set in {shots_dir} has the mark {mark}: the report names it with '
            f'set = "{mark}"') in group["reads"]
    assert group["then"] == [f"the judge reads the set in {shots_dir} and writes "
                             f'render-B1.md naming set = "{mark}", then: moxi rounds '
                             f"verdict {ROUND} {opened.parent}/render-B1.md"]


def test_next_gives_the_projects_render_brief(opened, work, command, write_config):
    write_config(config(command) + 'brief = ["the tables hold long names"]\n')

    assert render_group()["brief"] == ["the tables hold long names"]


def reported(path: Path, head: str, *listed: dict) -> None:
    """A render report at `head` that lists `listed`, each an open major on `rounds`
    unless it says otherwise."""
    entries = [{"severity": "major", "state": report_block.OPEN, "text": "the column is cut",
                "page": "rounds", **one} for one in listed]
    log.append(path, "verdict.recorded",
               {"kind": report_block.STEP, "step": "render", "verdict": "fold-first",
                "pass": report_block.FULL, "stage": "B1", "head": head, "by": "judge",
                "findings": entries}, by="judge")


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


# -- which set serves the tip -----------------------------------------------------------

def test_an_equal_set_is_read_with_no_judge(opened, work, command):
    command["now"] = "same"

    rendered = shoot()

    assert rendered.compare == {"same": 5, "differs": 0, "new": 0, "gone": 0, "unseen": 0}
    event = ran(opened)[-1]
    assert render_step.is_equal_set(event) and render_step.is_read_set(event)
    assert not render_step.is_empty_set(event)
    assert render_step.last_verdict(folded(opened), _build(opened)) == (
        event["n"], work.rev())
    assert row(opened).state == steps.DONE


def test_an_equal_set_with_a_finding_open_goes_to_the_judge_with_its_page(
        opened, work, command):
    judged(opened, work.rev(), page="rounds")
    work.commit("page.html", "<p>a fix of the page</p>")
    command["now"] = "same"
    shots_dir = shoot().shots_dir

    group = render_group()

    assert group["then"][0].startswith(f"the judge reads the set in {shots_dir}")
    assert any(line.startswith("rounds (fixture, 390 px, band shown, light; id "
                               "rounds|fixture|390|shown|light): same: "
                               "rounds-390-shown.png; base: base/rounds-390-shown.png")
               for line in group["reads"])


def test_the_judge_reads_only_what_differs_each_beside_its_base(opened, work, command):
    command["now"] = "by-head"
    shots_dir = shoot().shots_dir

    reads = render_group()["reads"]

    assert reads[0].startswith(f"the set in {shots_dir}: only the pictures below")
    assert reads[1] == ("rounds (fixture, 390 px, band shown, light; id "
                        "rounds|fixture|390|shown|light): differs: "
                        "rounds-390-shown.png; base: base/rounds-390-shown.png")
    assert reads[5] == ("rounds (fixture, 1280 px, band hidden, dark; id "
                        "rounds|fixture|1280|hidden|dark): differs: "
                        "rounds-390-shown.png; base: base/rounds-390-shown.png")


def test_a_set_with_no_compare_is_read_whole(opened, work, command):
    shots_dir = shoot().shots_dir
    (shots_dir / render_step.COMPARE_FILE).unlink()

    assert render_group()["reads"][0] == (f"the set in {shots_dir}: {shots_dir}/index.json "
                                          "and the images it names")


def test_a_later_tip_that_owes_no_pictures_keeps_its_set_unjudged(opened, work):
    shot = work.rev()
    shots_dir = shoot().shots_dir
    work.commit("fix.py", "a fix outside the page paths")

    group = render_group()

    mark = ran(opened)[-1]["mark"]
    assert group["then"] == [f"the judge reads the set in {shots_dir} and writes "
                             f'render-B1.md naming set = "{mark}" with head {shot}, the '
                             "commit it was shot at, then: moxi rounds verdict "
                             f"{ROUND} {opened.parent}/render-B1.md"]
    with pytest.raises(Refused, match=f"the set of B1 at {shot[:12]} serves its tip"):
        shoot()
    assert len(ran(opened)) == 1


def test_a_later_tip_keeps_a_judged_set_and_the_verdict_at_its_head(opened, work):
    shot = work.rev()
    shoot()
    work.commit("fix.py", "a fix outside the page paths")
    log.append(opened, "verdict.recorded",
               {"kind": report_block.STEP, "step": "render", "verdict": "publishable",
                "pass": report_block.FULL, "stage": "B1", "head": shot, "by": "judge",
                "findings": []}, by="judge")

    assert row(opened).state == steps.DONE


def test_a_later_tip_that_changes_a_page_owes_a_new_set(opened, work):
    first = shoot()
    work.commit("page.html", "<p>the page again</p>")

    again = shoot()

    assert again.has_set and again.tip != first.tip and again.compare is not None


def test_the_verb_shoots_nothing_while_a_set_serves_the_tip(opened, work):
    shoot()

    with pytest.raises(Refused, match="so nothing is shot"):
        shoot()
    assert len(ran(opened)) == 1


def test_a_failed_base_half_is_named_with_the_command_that_tries_it_again(
        opened, work, command):
    command["now"] = "fail-base"
    shots_dir = shoot().shots_dir
    line = ran(opened)[-1]["n"]

    group = render_group()

    assert group["then"][0].startswith(f"the base half of the run at line {line} took no "
                                       "set at")
    assert group["then"][0].endswith(f"is judged with every fault as the build's own; to "
                                     f"try the base again: moxi rounds render {ROUND} B1")
    assert group["reads"][0] == (f"the set in {shots_dir}: {shots_dir}/index.json and the "
                                 "images it names")
    command["now"] = "by-head"

    again = shoot()

    assert again.compare is not None


# -- old faults and the older forms -------------------------------------------------------

def test_at_base_is_refused_with_the_plain_command(opened, work, capsys):
    from moxi_rounds import cli

    code = cli.main(["render", ROUND, "B1", "--at", "base"])

    err = capsys.readouterr().err
    assert code != 0 and "--at base is refused" in err
    assert f"moxi rounds render {ROUND} B1" in err
    assert ran(opened) == []


def old_base_run(path: Path, tip: str, *, page: str = "rounds") -> None:
    """A run at the base alone, as an older rounds recorded it."""
    log.append(path, "render.ran",
               {"stage": "B1", "shot_at": "base", "argv": ["render"], "tip": tip,
                "exit_code": 0, "folder": "shots", "pages": 1, "missing": [],
                "problems": []}, by="coder")


def test_an_older_reports_before_finding_takes_both_halves_at_the_same_tip(
        opened, work, command):
    shots_dir = shoot().shots_dir
    (shots_dir / render_step.COMPARE_FILE).unlink()
    # The set as an older rounds recorded it, with no compare.
    log.append(opened, "render.ran",
               {"stage": "B1", "shot_at": "tip", "argv": ["render"], "tip": work.rev(),
                "exit_code": 0, "folder": str(shots_dir), "pages": 1, "missing": [],
                "problems": []}, by="coder")
    judged(opened, work.rev(), before=True)

    [then] = render_group()["then"]

    assert then.startswith(RUN) and "B1.F1, marked before by an older report" in then
    again = shoot()
    assert again.tip == work.rev() and again.compare is not None
    assert render_group()["then"][0].startswith(
        f"the judge reads the set in {again.shots_dir}")


def unmarked_re_check(path: Path, head: str) -> Path:
    """The judge's re-check at `head` that sets L1 no-action with no before mark and
    a wait that names it, written in the round's folder."""
    report = path.parent / "render-B1.md"
    report.write_text(
        "# A re-check\n\nL1 was on the page at the base.\n\n```toml rounds\n"
        'kind = "step"\nstep = "render"\nverdict = "publishable"\npass = "re-check"\n'
        f'by = "critic"\nmodel = "a-model"\nstage = "B1"\nhead = "{head}"\n\n'
        '[[finding]]\nid = "L1"\nseverity = "major"\nstate = "no-action"\n'
        'text = "the column is cut"\npage = "rounds"\n\n'
        '[[wait]]\nid = "W1"\ntext = "rounds: the column is cut, as at the base (L1)"\n'
        "```\n", encoding="utf-8")
    return report


def test_the_refusal_of_an_unshot_older_fault_names_a_run_that_lets_it_through(
        opened, work, command):
    shots_dir = shoot().shots_dir
    (shots_dir / render_step.COMPARE_FILE).unlink()
    # The set as an older rounds recorded it, with no compare and no base half.
    log.append(opened, "render.ran",
               {"stage": "B1", "shot_at": "tip", "argv": ["render"], "tip": work.rev(),
                "exit_code": 0, "folder": str(shots_dir), "pages": 1, "missing": [],
                "problems": []}, by="coder")
    judged(opened, work.rev(), before=True, id_="L1")

    with pytest.raises(Refused) as refused:
        verdicts.record(ROUND, unmarked_re_check(opened, work.rev()), by="critic")
    [unmet] = refused.value.unmet
    told = f"moxi rounds render {ROUND} B1"
    assert "no set of its page shot at the build's base" in unmet.reason
    assert told in unmet.fix and "--at" not in unmet.fix

    again = shoot()
    assert again.compare is not None and ran(opened)[-1]["base_half"]["pages"] == 1
    done = verdicts.record(ROUND, unmarked_re_check(opened, work.rev()), by="critic")

    assert [(one.key, one.state) for one in done.findings] == [("B1.L1", "no-action")]


def test_a_base_run_already_on_record_still_answers_its_finding(opened, work):
    shoot()
    judged(opened, work.rev(), before=True)
    old_base_run(opened, work.rev())
    base = ran(opened)[-1]

    group = render_group()

    assert group["then"][0].startswith(f"the judge reads the set in {base['folder']}")
    reported(opened, work.rev(), {"id": "F1"})
    assert render_group()["then"][0].startswith("commit a fix of B1.F1 first:")


def test_a_finding_marked_before_with_its_picture_asks_for_no_more_runs(opened, work):
    shoot()
    reported(opened, work.rev(), {"id": "F1", "before": True,
                                  "picture": "rounds-390-shown.png",
                                  "base": "base/rounds-390-shown.png",
                                  "state": report_block.NO_ACTION})

    assert row(opened).state == steps.DONE


def test_an_older_rounds_reads_a_new_equal_set_as_one_for_its_judge(opened, work, command):
    import render_v1

    command["now"] = "same"
    shoot()
    # The line as it stands in the log, read by the log's reader and fold, which take
    # every field, and then by the older rounds' own rules, unchanged.
    event = ran(opened)[-1]
    runs = [one for one in states.fold(log.read_round(opened)).history
            if one.get("type") == "render.ran"]

    assert render_step.is_equal_set(event)
    assert set(render_v1.REQUIRED) <= set(event) and set(render_v1.FIELDS) <= set(event)
    assert render_v1.made_set(event) and not render_v1.is_empty_set(event)
    assert render_v1.waits_for_judge(runs, None)


def test_a_set_an_older_rounds_recorded_is_judged_whole(opened, work):
    import render_v1

    rendered = shoot()
    event = ran(opened)[-1]
    old = {key: event[key] for key in render_v1.FIELDS}
    (rendered.shots_dir / render_step.COMPARE_FILE).unlink()
    log.append(opened, "render.ran", old, by="coder")

    assert render_step.serving(_owed(opened, work))["n"] == ran(opened)[-1]["n"]
    group = render_group()
    assert group["reads"][0] == (f"the set in {rendered.shots_dir}: {rendered.shots_dir}"
                                 "/index.json and the images it names")
    assert group["then"][0].startswith(f"the judge reads the set in {rendered.shots_dir}")


def test_a_base_that_cant_be_checked_out_is_a_failed_base_half(opened, work, monkeypatch):
    from moxi_rounds.gitreads import GitError

    def refuse(*_args, **_kwargs):
        raise GitError(["git", "checkout"], "failed: no such commit")

    monkeypatch.setattr(render_step, "prepare_base", refuse)

    rendered = shoot()

    assert rendered.has_set and rendered.compare is None
    assert rendered.base_half["exit_code"] is None
    assert "was not shot" in Path(
        places.expand_home(rendered.base_half["output"])).read_text()


# -- each half holds nothing but its commit ---------------------------------------------

def test_an_ignored_build_output_is_never_shot_at_another_commit(opened, work, repo,
                                                                 command):
    (repo.root / ".git" / "info" / "exclude").write_text("dist/\n")
    command["now"] = "dist"

    rendered = shoot()

    assert rendered.compare["differs"] == 5 and rendered.compare["same"] == 0
    tip_dir = rendered.shots_dir
    assert b"<p>a page</p>" in (tip_dir / "rounds-390-shown.png").read_bytes()
    assert (tip_dir / "base" / "rounds-390-shown.png").read_bytes().endswith(b"no page")
    work.commit("page.html", "<p>the page changed</p>")

    again = shoot()

    assert b"<p>the page changed</p>" in (again.shots_dir / "rounds-390-shown.png"
                                          ).read_bytes()


def test_a_nested_repository_in_the_kept_worktree_goes_before_a_half(opened, work, repo):
    shoot()
    nested = kept_worktree(opened) / "nested"
    repo.git("init", "--quiet", str(nested))
    (nested / "left.txt").write_text("left by a run")
    work.commit("page.html", "<p>the page again</p>")

    assert shoot().has_set
    assert not nested.exists()


@pytest.mark.parametrize("at", ["tip", "base"])
def test_a_path_left_after_the_clean_fails_its_half_by_name(opened, work, monkeypatch, at):
    real = render_step._left_over
    calls = []

    def left_over(place):
        calls.append(place)
        if (at == "tip") == (len(calls) == 1):
            return ["held-open.dat"]
        return real(place)

    monkeypatch.setattr(render_step, "_left_over", left_over)

    if at == "tip":
        with pytest.raises(RoundsError, match="still holds held-open.dat after git clean"):
            shoot()
        assert ran(opened) == []
        return
    rendered = shoot()

    assert rendered.has_set and rendered.compare is None
    assert rendered.base_half["exit_code"] is None
    assert "still holds held-open.dat" in rendered.base_half["problems"][0]


# -- the kept worktree is proven the build's before it is moved or removed ---------------

@pytest.mark.parametrize("kind", ["folder", "other checkout", "link"])
def test_a_kept_worktree_that_fails_the_proof_is_never_moved_or_removed(
        opened, work, repo, tmp_path, kind):
    shoot()
    kept = kept_worktree(opened)
    render_step._drop_worktree(repo.root, kept)
    other = tmp_path / "other"
    if kind == "folder":
        kept.mkdir()
        (kept / ".git").write_text("gitdir: /elsewhere\n")
        mine = kept / "mine.txt"
    elif kind == "other checkout":
        repo.git("worktree", "add", "--quiet", "--detach", str(kept), "main")
        repo.git("-C", str(kept), "checkout", "--quiet", "-b", "theirs")
        mine = kept / "mine.txt"
    else:
        other.mkdir()
        kept.symlink_to(other, target_is_directory=True)
        mine = other / "mine.txt"
    mine.write_text("someone's work")
    work.commit("page.html", "<p>the page again</p>")

    with pytest.raises(RoundsError, match="so it is kept as it is and nothing is shot"):
        shoot()

    assert mine.read_text() == "someone's work"
    assert ran(opened)[-1]["tip"] != work.rev()
    scratch = kept.parent
    why = render_step.remove_worktree(repo.root, scratch)
    assert why is not None and mine.read_text() == "someone's work"


def test_a_drop_keeps_the_scratch_dir_whose_worktree_fails_the_proof(opened, work, repo):
    shoot()
    kept = kept_worktree(opened)
    render_step._drop_worktree(repo.root, kept)
    kept.mkdir()
    (kept / "mine.txt").write_text("someone's work")

    dropped = dropping.drop_build(ROUND, "B1", by="operator", record="comms:7654321",
                                  run_by="lead")

    assert (kept / "mine.txt").read_text() == "someone's work"
    assert any(str(kept) in one.why for one in dropped.kept)


# -- coverage and the index's own findings keep the judge --------------------------------

@pytest.mark.parametrize("mode", ["same+clipped", "same+narrow"])
def test_a_set_with_something_unseen_is_never_equal(opened, work, command, mode):
    command["now"] = mode

    rendered = shoot()

    assert rendered.compare[render_step.UNSEEN] > 0
    event = ran(opened)[-1]
    assert not render_step.is_equal_set(event)
    assert row(opened).state != steps.DONE
    assert render_group()["reads"][0].startswith(f"the set in {rendered.shots_dir}: "
                                                 f"{rendered.shots_dir}/index.json")


def test_the_compare_names_missing_pages_widths_and_clipped_reads(tmp_path):
    tip_dir, base_dir = tmp_path / "set", tmp_path / "set" / "base"
    base_dir.mkdir(parents=True)
    for where in (tip_dir, base_dir):
        (where / "a.png").write_bytes(b"one")
    shot = {"band": "shown", "theme": "light", "width": 390, "files": ["a.png"]}
    tips = index_of(shot)
    tips["missing"] = [{"page": "admin", "why": "no render test"}]
    tips["pages"].append({"page": "empty", "data": "fixture", "shots": []})
    tips["pages"][0]["clipped"] = [{"width": 390, "band": "shown", "theme": "light",
                                    "text": "x"}]
    bases = index_of(shot)

    compared = render_step.compare(tip_dir, tips, base_dir, bases, name=ROUND,
                                   stage="B1", tip="a" * 40, merge_base="b" * 40,
                                   widths=(390, 1280), dark_widths=(1280,))

    assert compared["counts"]["same"] == 1
    assert compared["unseen"] == [
        "the page admin was asked for and not shot at the tip: no render test",
        "the page rounds has no light shot at 1280 px at the tip",
        "the page rounds has no dark shot at 1280 px at the tip",
        "the page rounds has 1 clipped read at the tip",
        "the page empty has no shot at the tip",
        "the page rounds has no light shot at 1280 px at the base",
        "the page rounds has no dark shot at 1280 px at the base"]
    assert compared["counts"][render_step.UNSEEN] == 7


def test_an_aliased_shot_is_compared_by_every_tile_of_the_shot_it_names(tmp_path):
    tip_dir, base_dir = tmp_path / "set", tmp_path / "set" / "base"
    base_dir.mkdir(parents=True)
    for where, name, data in ((tip_dir, "a1.png", b"top"), (base_dir, "a1.png", b"top"),
                              (tip_dir, "a2.png", b"new low"), (base_dir, "a2.png", b"low")):
        (where / name).write_bytes(data)
    shot = {"band": "shown", "theme": "light"}
    tips = index_of({**shot, "width": 390, "files": ["a1.png", "a2.png"]},
                    {**shot, "width": 1280, "same_as": "a1.png"})
    bases = index_of({**shot, "width": 390, "files": ["a1.png", "a2.png"]},
                     {**shot, "width": 1280, "same_as": "a1.png"})

    compared = render_step.compare(tip_dir, tips, base_dir, bases, name=ROUND,
                                   stage="B1", tip="a" * 40, merge_base="b" * 40)

    assert [(one["width"], one["compare"], one["files"]) for one in compared["pictures"]] == [
        (390, "differs", ["a1.png", "a2.png"]), (1280, "differs", ["a1.png", "a2.png"])]


# -- a base half that can't start --------------------------------------------------------

def test_a_base_command_that_cant_start_is_a_failed_base_half(opened, work, monkeypatch):
    real = checking.run_held
    calls = []

    def run_held(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise RoundsError("the command ./shoot could not be started: no such file",
                              "fix it")
        return real(*args, **kwargs)

    monkeypatch.setattr(checking, "run_held", run_held)

    rendered = shoot()

    assert rendered.has_set and rendered.compare is None
    assert rendered.base_half["exit_code"] is None
    assert rendered.base_half["problems"] == [
        "the command ./shoot could not be started: no such file"]
    then = render_group()["then"]
    assert "could not be started: no such file" in then[0]
    assert "render.timeout_s" not in then[0]


# -- one build's runs, finish and drop ----------------------------------------------------

def test_a_render_refuses_while_another_of_the_build_holds_its_lock(opened, work,
                                                                    monkeypatch):
    from moxi import files

    def busy(path, **_kwargs):
        raise files.LockTimeout(Path(path), 4321)

    monkeypatch.setattr(files, "lock", busy)

    with pytest.raises(Refused, match="another render of B1 of proj-a/a-round runs"):
        shoot()
    assert ran(opened) == []
    assert render_step.remove_sets("proj-a", "a-round", "B1") == ((), ())


def test_finish_and_drop_keep_what_a_running_render_holds(opened, work, repo, monkeypatch):
    rendered = shoot()
    from moxi import files

    def busy(path, **_kwargs):
        raise files.LockTimeout(Path(path), 4321)

    monkeypatch.setattr(files, "lock", busy)

    removed, kept = render_step.remove_sets("proj-a", "a-round", "B1")
    assert removed == () and "a render of the build runs" in kept[0].why
    assert rendered.shots_dir.is_dir()
    scratch = kept_worktree(opened).parent
    lock = render_step.lock_path("proj-a", "a-round", "B1")
    assert "a render of the build runs" in render_step.remove_worktree(
        repo.root, scratch, lock=lock)
    assert kept_worktree(opened).is_dir()


def test_a_published_set_stays_until_its_replacement_is_complete(opened, work, command):
    command["now"] = "fail-base"
    first = shoot()
    assert render_step.failed_base(ran(opened)[-1]) is not None
    command["now"] = "fail"

    again = shoot()

    assert not again.has_set
    assert (first.shots_dir / "index.json").is_file()
    assert (first.shots_dir / "rounds-390-shown.png").is_file()
    assert not first.shots_dir.with_name(first.shots_dir.name + ".new").exists()


def dropped(path: Path) -> None:
    """The build's drop as another process records it, its folders left as they are."""
    log.append(path, "build.dropped", {"stage": "B1", "by": "lead",
                                       "record": "comms:1234567"}, by="lead")


def test_a_run_whose_build_ended_meanwhile_records_nothing(opened, work, monkeypatch):
    real = checking.run_held
    calls = []

    def run_held(*args, **kwargs):
        if not calls:
            dropped(opened)
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(checking, "run_held", run_held)

    with pytest.raises(Refused, match="ended while the render command ran"):
        shoot()
    assert ran(opened) == []


def test_the_gate_is_read_again_once_a_place_is_held(opened, work, monkeypatch):
    real = check_line.slot

    def slot(*args, **kwargs):
        dropped(opened)
        return real(*args, **kwargs)

    monkeypatch.setattr(check_line, "slot", slot)

    with pytest.raises(Refused, match="has no open build"):
        shoot()
    assert ran(opened) == []
    assert not render_step.set_dir("proj-a", "a-round", "B1", work.rev()).exists()


def test_a_compare_counts_only_with_the_events_two_commits_and_base_half(opened, work):
    rendered = shoot()
    event = ran(opened)[-1]
    assert render_step.compare_of(event) is not None

    assert render_step.compare_of({**event, "merge_base": "f" * 40}) is None
    assert render_step.compare_of({**event, "base_half": {
        **event["base_half"], "exit_code": 3}}) is None
    assert render_step.compare_of({**event, "tip": "e" * 40}) is None
    assert rendered.shots_dir.is_dir()


# -- the gate and the judge read the serving set alike -----------------------------------

def test_a_retry_that_publishes_a_differing_set_at_a_judged_tip_owes_its_judge(
        opened, work, command, monkeypatch):
    command["now"] = "fail-base"
    shoot()
    command["now"] = "by-head"
    real = checking.run_held
    calls = []

    def run_held(*args, **kwargs):
        if not calls:
            # The judge reads the first set whole while the retry runs.
            log.append(opened, "verdict.recorded",
                       {"kind": report_block.STEP, "step": "render",
                        "verdict": "publishable", "pass": report_block.FULL,
                        "stage": "B1", "head": work.rev(), "by": "judge",
                        "findings": []}, by="judge")
            assert row(opened).state == steps.DONE
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(checking, "run_held", run_held)

    again = shoot()

    assert again.compare["differs"] == 5
    assert row(opened).state != steps.DONE
    group = render_group()
    assert group["then"][0].startswith(f"the judge reads the set in {again.shots_dir}")


@pytest.mark.parametrize(("first", "waits"), [("fail-base+clipped", True),
                                               ("fail-base", False)])
def test_a_verdict_counts_for_the_set_its_judge_read(opened, work, command, first, waits):
    command["now"] = first
    shoot()
    read = ran(opened)[-1]["mark"]
    command["now"] = "by-head"
    # The judge reads the first set while the retry publishes another at the same tip.
    shoot()
    assert (ran(opened)[-1]["mark"] != read) == waits

    log.append(opened, "verdict.recorded",
               {"kind": report_block.STEP, "step": "render", "verdict": "publishable",
                "pass": report_block.FULL, "stage": "B1", "head": work.rev(),
                "by": "judge", "findings": [], "set": read}, by="judge")

    assert (row(opened).state != steps.DONE) == waits
    assert render_step.logged(folded(opened), _build(opened)).owed == waits


def test_a_set_s_mark_is_made_from_its_index_and_tiles(tmp_path):
    index = {"version": 1, "pages": [{"page": "rounds", "data": "fixture", "shots": [
        {"width": 390, "band": "shown", "theme": "light", "files": ["a.png"]}]}]}
    (tmp_path / "a.png").write_bytes(b"one")
    mark = render_step.set_mark(tmp_path, index)

    assert re.fullmatch(r"[0-9a-f]{16}", mark)
    assert render_step.set_mark(tmp_path, json.loads(json.dumps(index))) == mark
    (tmp_path / "a.png").write_bytes(b"two")
    assert render_step.set_mark(tmp_path, index) not in (mark, None)
    assert render_step.set_mark(tmp_path, {**index, "made_by": "another"}) != mark
    (tmp_path / "a.png").unlink()
    assert render_step.set_mark(tmp_path, index) is None


# -- a retained set serves after a rewrite ------------------------------------------------

def _owed(path: Path, work) -> render_step.Owed:
    from moxi_rounds.gitreads import Git

    return render_step.owed(folded(path), _build(path), Git(work.root), head=work.rev(),
                            settings=own.load())


def test_a_retained_set_serves_a_rewritten_tip_that_owes_no_pictures(opened, work):
    at_s = work.rev()
    shoot()
    work.commit("page.html", "<p>the page at U</p>")
    shoot()
    work.git("reset", "--quiet", "--hard", at_s)
    work.commit("fix.py", "a fix outside the page paths")

    serves = render_step.serving(_owed(opened, work))

    assert serves is not None and serves["tip"] == at_s


def test_a_rewrite_that_drops_every_set_leaves_none_serving(opened, work, repo):
    shoot()
    work.git("reset", "--quiet", "--hard", repo.rev("main"))
    work.commit("page.html", "<p>a page made again</p>")

    assert render_step.serving(_owed(opened, work)) is None


# -- the log's own reading ----------------------------------------------------------------

def test_a_newer_equal_set_ends_the_wait_for_an_older_ones_judge(opened, work, command):
    command["now"] = "by-head"
    shoot()
    assert render_step.logged(folded(opened), _build(opened)).owed
    work.commit("page.html", "<p>the page again</p>")
    command["now"] = "same"

    shoot()

    assert not render_step.logged(folded(opened), _build(opened)).owed


# -- what a record holds ------------------------------------------------------------------

def test_the_base_argv_is_recorded_with_home_paths_contracted(opened, work, fenced,
                                                              monkeypatch):
    home_shots_dir = fenced.profile_dir("shots")
    monkeypatch.setattr(render_step, "store_dir", lambda env=None: home_shots_dir)

    shoot()

    argv = ran(opened)[-1]["base_half"]["argv"]
    shots_word = argv[2]
    assert shots_word.startswith("~") and Path(shots_word).name == "base"
    assert ran(opened)[-1]["argv"][2].startswith("~")
