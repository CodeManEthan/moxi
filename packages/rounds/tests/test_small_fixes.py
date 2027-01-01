"""Small fixes: the project's list, the groups cut from it and made, the refusal of a
separate build for one, the ways past it for what the person asked to have now and for something broken now, and
the pass that
makes the due groups by itself."""

from __future__ import annotations

import json
import shutil
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import GitRepo
from moxi import files as moxi_files
from moxi_rounds import (commissioning, log, notice_timer, opening, ruling, small_fixes,
                         starting, telling, write)
from moxi_rounds import state as states
from moxi_rounds.cli import main

PROJ = "proj-a"
OTHER = "proj-b"
LEAD = "lead-a"
DAY = 86400
#: The fixed moment the list is read at, and moments before it.
T0 = "2026-05-01T09:00:00Z"
NOW = "2026-05-04T09:00:00Z"
TEXT = "The placeholder widget counts one too many.\nIt should stop at the last row."
GROUPED = '[projects.proj-a]\nsmall_fixes = "grouped"\n'
CHECKLIST = ('checklist = [\n  { id = "public-surface", text = "Adds a public command.", '
             'skills = ["layout-review"] },\n]\n')
ADD = f"moxi rounds fix add {PROJ} NAME --package P --file PATH --text TEXT"


def stamp(seconds: int) -> str:
    return log.stamp(1_777_626_000 + seconds)  # 2026-05-01T09:00:00Z


class Clock:
    """The time every event is written at and the list is read at, set by the test."""

    def __init__(self, monkeypatch):
        self.at = T0
        real = log.stamp
        monkeypatch.setattr(log, "stamp",
                            lambda when_s=None: self.at if when_s is None else real(when_s))


class FakeComms:
    """comms' teller: a key already told sends nothing; each send and each prefix asked
    to be tried again is recorded."""

    def __init__(self, *, raises: bool = False):
        self.told: dict[tuple, SimpleNamespace] = {}
        self.calls: list[tuple] = []
        self.retried: list[tuple] = []
        self.raises = raises
        self.lock = threading.Lock()

    def tell(self, module, name, key, to, text, **more):
        if self.raises:
            raise OSError("the placeholder line is down")
        key = tuple(key)
        with self.lock:
            if key not in self.told:
                self.calls.append(key)
                self.told[key] = SimpleNamespace(to=list(to), text=text)

    def retry_told(self, module, *, prefix=None, **more):
        self.retried.append((module, prefix))
        return ()


class Killed(BaseException):
    """The process ended there."""


def kill_once(monkeypatch, module, attr):
    real = getattr(module, attr)
    calls = []

    def once(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise Killed
        return real(*args, **kwargs)

    monkeypatch.setattr(module, attr, once)


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


@pytest.fixture
def project(git_repo, tmp_path, clock, write_config):
    """`proj-a`, its root the test's git repo, its lead `lead-a`; its rounds folder."""
    from moxi import cli

    assert cli.main(["projects", "add", PROJ, "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", PROJ, "--notes-root", str(tmp_path / "notes")]) == 0
    assert cli.main(["projects", "set", PROJ, "--lead", LEAD]) == 0
    write_config("")
    return SimpleNamespace(repo=git_repo, rounds=tmp_path / "notes" / "rounds",
                           clock=clock, tmp=tmp_path)


def other_project(tmp_path, git_repo, key=OTHER, lead="lead-b"):
    """A second project with a git repo of its own, copied from the first's."""
    from moxi import cli

    root = tmp_path / f"repo-{key}"
    shutil.copytree(git_repo.root, root, symlinks=True)
    assert cli.main(["projects", "add", key, "--root", str(root)]) == 0
    assert cli.main(["projects", "set", key, "--notes-root",
                     str(tmp_path / f"notes-{key}")]) == 0
    if lead is not None:
        assert cli.main(["projects", "set", key, "--lead", lead]) == 0
    return GitRepo(root), tmp_path / f"notes-{key}" / "rounds"


def add(name, *packages, files=("src/a.py",), text=TEXT, more=(), code=0, project=PROJ):
    argv = ["fix", "add", project, name]
    for one in packages or ("pkg-a",):
        argv += ["--package", one]
    for one in files:
        argv += ["--file", one]
    assert main([*argv, "--text", text, *more, "--as", "scout"]) == code


def project_events(rounds):
    path = log.project_log(rounds)
    return log.read(path) if path.exists() else []


def of_type(rounds, kind):
    return [one for one in project_events(rounds) if one["type"] == kind]


def no_builds(project, settings):
    return [], []


def planned(**more):
    return small_fixes.plan(PROJ, now=more.pop("now", NOW), builds=no_builds, **more)


def listing():
    return {one.name: one for one in small_fixes.read(PROJ)[1].fixes}


def adds(project, *specs, step_s=60):
    """Add each `(name, packages, files)` a minute after the one before."""
    for position, (name, packages, files) in enumerate(specs):
        project.clock.at = stamp(position * step_s)
        add(name, *packages, files=files)
    project.clock.at = NOW


def opened_group(project, capsys):
    """Make the due groups by hand, and give what was said."""
    capsys.readouterr()
    assert main(["fix", "group", PROJ, "--open", "--as", "scout"]) == 0
    return capsys.readouterr().out


def round_log(rounds, slug):
    return log.round_log(rounds / slug)


def round_events(rounds, slug, kind=None):
    found = log.read(round_log(rounds, slug))
    return found if kind is None else [one for one in found if one["type"] == kind]


def three(project):
    adds(project, ("fix-a", ("pkg-a",), ("src/a.py",)), ("fix-b", ("pkg-a",), ("src/b.py",)),
         ("fix-c", ("pkg-a",), ("src/c.py", "src/a.py")))


# -- add, list and off -------------------------------------------------------------------

def test_add_writes_one_event_and_the_list_shows_the_waiting_by_package_oldest_first(
        project, capsys):
    adds(project, ("fix-b", ("pkg-b",), ("src/b.py",)),
         ("fix-a", ("pkg-a",), ("src/a.py", "docs/a.md")),
         ("fix-c", ("pkg-a",), ("src/c.py",)))
    [first, *_] = of_type(project.rounds, small_fixes.ADDED)
    assert {key: first[key] for key in ("type", "name", "packages", "files", "text",
                                        "actor", "at")} == {
        "type": "fix.added", "name": "fix-b", "packages": ["pkg-b"],
        "files": ["src/b.py"], "text": TEXT, "actor": "scout", "at": T0}
    assert "see" not in first and "after" not in first
    capsys.readouterr()

    assert main(["fix", "list", PROJ]) == 0
    assert capsys.readouterr().out == (
        "pkg-a:\n"
        "  fix-a   pkg-a   waiting   2 days   src/a.py, docs/a.md\n"
        "  fix-c   pkg-a   waiting   2 days   src/c.py\n"
        "pkg-b:\n"
        "  fix-b   pkg-b   waiting   3 days   src/b.py\n"
        "fixed: 0   taken off: 0\n")
    assert main(["fix", "list", PROJ, "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert (found["project"], found["computed"]) == (PROJ, NOW)
    assert [one["name"] for one in found["fixes"]] == ["fix-b", "fix-a", "fix-c"]
    assert found["fixes"][1] == {
        "name": "fix-a", "packages": ["pkg-a"], "files": ["src/a.py", "docs/a.md"],
        "text": TEXT, "see": None, "after": None, "state": "waiting", "round": None,
        "reason": None, "added_at": stamp(60), "added_by": "scout",
        "age_s": 3 * DAY - 60, "held": None}


def test_off_takes_a_waiting_fix_off_with_its_reason_and_the_count_says_so(project,
                                                                           capsys):
    adds(project, ("fix-a", ("pkg-a",), ("src/a.py",)))
    assert main(["fix", "off", PROJ, "fix-a", "--reason", "not a fault after all",
                 "--as", "scout"]) == 0
    assert "\ntaken off: fix-a   pkg-a   taken off   3 days   src/a.py\n" in \
        capsys.readouterr().out
    [event] = of_type(project.rounds, small_fixes.TAKEN_OFF)
    assert (event["name"], event["reason"]) == ("fix-a", "not a fault after all")
    assert main(["fix", "list", PROJ]) == 0
    assert capsys.readouterr().out == (f"no small fix of {PROJ} waits or is in a group\n"
                                       "fixed: 0   taken off: 1\n")


@pytest.mark.parametrize("state", ["waiting", "grouped", "fixed", "off"])
def test_a_name_used_once_is_refused_again_and_the_refusal_shows_the_entry(
        project, capsys, state):
    three(project)
    if state != "waiting":
        opened_group(project, capsys)
    if state == "fixed":
        log.append(round_log(project.rounds, "fixes-pkg-a-1"), "finish.done",
                   {"stage": "B1", "tip": "0" * 40}, by="coder")
    if state == "off":
        assert main(["fix", "back", PROJ, "fix-a", "--reason", "left out",
                     "--as", "scout"]) == 0
        assert main(["fix", "off", PROJ, "fix-a", "--reason", "gone", "--as", "scout"]) == 0
    before = project_events(project.rounds)
    capsys.readouterr()

    add("fix-a", files=("src/other.py",), code=3)

    said = capsys.readouterr().err
    words = small_fixes.STATE_WORDS[state]
    assert f"fix-a is on the list of {PROJ} already" in said
    assert f"fix-a   pkg-a   {words}" in said and "src/a.py" in said
    assert project_events(project.rounds) == before


@pytest.mark.parametrize(("given", "kept"), [
    ("src\\pkg\\mod.py", "src/pkg/mod.py"),
    ("./src/mod.py", "src/mod.py"),
    ("Src/Mod.PY", "Src/Mod.PY"),
])
def test_a_file_is_kept_relative_to_the_root_with_slashes(project, given, kept):
    add("fix-a", files=(given,))
    assert of_type(project.rounds, small_fixes.ADDED)[0]["files"] == [kept]


@pytest.mark.parametrize("argv", [
    ["fix-a", "--package", "pkg-a", "--file", "../outside.py", "--text", TEXT],
    ["fix-a", "--package", "pkg-a", "--file", "/abs/a.py", "--text", TEXT],
    ["fix-a", "--package", "pkg-a", "--file", "C:/a.py", "--text", TEXT],
    ["fix-a", "--package", "pkg-a", "--file", "", "--text", TEXT],
    ["fix-a", "--package", "pkg-a", "--file", "src//a.py", "--text", TEXT],
    ["Fix-A", "--package", "pkg-a", "--file", "a.py", "--text", TEXT],
    ["fix-a", "--package", "pkg-a", "--package", "pkg-a", "--file", "a.py", "--text", TEXT],
    ["fix-a", "--package", "p1", "--package", "p2", "--package", "p3", "--file", "a.py",
     "--text", TEXT],
    ["fix-a", "--package", "pkg-a", "--file", "a.py", "--text", "  "],
    ["fix-a", "--package", "pkg-a", "--file", "a.py", "--text", TEXT, "--after",
     "proj-a/a-round"],
    ["fix-a", "--file", "a.py", "--text", TEXT],
])
def test_a_shape_that_cannot_be_used_is_refused_as_usage_with_nothing_written(
        project, argv):
    assert main(["fix", "add", PROJ, *argv, "--as", "scout"]) == 2
    assert project_events(project.rounds) == []


def test_fix_alone_prints_its_usage_and_exits_2(capsys):
    assert main(["fix"]) == 2
    said = capsys.readouterr().err
    assert said.startswith("usage: moxi rounds fix") and "add, list, group, back or off" in said


def test_see_and_after_are_kept_and_a_see_of_no_known_shape_is_refused(project, capsys):
    add("fix-a", more=("--see", "comms:42", "--after", "proj-a/a-round:B1"))
    event = of_type(project.rounds, small_fixes.ADDED)[0]
    assert (event["see"], event["after"]) == ("comms:42", "proj-a/a-round:B1")
    add("fix-b", more=("--see", "not a pointer"), code=3)
    assert "is not a pointer" in capsys.readouterr().err
    assert len(project_events(project.rounds)) == 1


def test_off_for_a_fix_in_a_group_is_refused_and_names_fix_back(project, capsys):
    three(project)
    opened_group(project, capsys)
    before = project_events(project.rounds)

    assert main(["fix", "off", PROJ, "fix-a", "--reason", "gone", "--as", "scout"]) == 3

    said = capsys.readouterr().err
    assert "fix-a is in the group proj-a/fixes-pkg-a-1" in said
    assert f"moxi rounds fix back {PROJ} fix-a --reason TEXT" in said
    assert project_events(project.rounds) == before


# -- how groups are cut ------------------------------------------------------------------

def test_groups_are_cut_by_package(project):
    adds(project, *((f"a-{n}", ("pkg-a",), (f"a{n}.py",)) for n in range(3)),
         *((f"b-{n}", ("pkg-b",), (f"b{n}.py",)) for n in range(3)))

    groups = planned().groups

    assert [(one.packages, one.names, one.due) for one in groups] == [
        (("pkg-a",), ("a-0", "a-1", "a-2"), True),
        (("pkg-b",), ("b-0", "b-1", "b-2"), True)]


def test_a_fix_that_spans_two_packages_brings_them_into_one_group(project):
    adds(project, ("one", ("pkg-a",), ("a.py",)), ("two", ("pkg-b", "pkg-a"), ("b.py",)),
         ("three", ("pkg-b",), ("c.py",)), ("four", ("pkg-c",), ("d.py",)))

    groups = planned().groups

    assert [(one.packages, one.names) for one in groups] == [
        (("pkg-a", "pkg-b"), ("one", "two", "three")), (("pkg-c",), ("four",))]
    assert [one.due for one in groups] == [True, False]


def test_the_files_cap_counts_a_shared_file_once_and_passes_over_one_too_many(project):
    files = [f"f{n}.py" for n in range(20)]
    adds(project, ("big", ("pkg-a",), files[:7]),
         ("shares", ("pkg-a",), (*files[5:7], *files[7:12])),
         ("too-many", ("pkg-a",), files[12:17]),
         ("small", ("pkg-a",), files[17:20]))

    found = planned()

    [group] = found.groups
    assert group.names == ("big", "shares", "small")
    assert len(group.files) == 15
    assert found.held["too-many"].startswith("the group of pkg-a cut here is full")


def test_a_fix_with_more_files_than_a_group_holds_stays_waiting_named_with_why(project):
    adds(project, ("huge", ("pkg-a",), [f"f{n}.py" for n in range(16)]))
    found = planned()
    assert found.groups == ()
    assert found.held["huge"] == "names 16 files, more than the 15 a group holds"


def test_the_fixes_cap_takes_ten_and_leaves_the_rest_waiting(project):
    adds(project, *((f"fix-{n:02}", ("pkg-a",), (f"f{n}.py",)) for n in range(12)))

    found = planned()

    [group] = found.groups
    assert group.names == tuple(f"fix-{n:02}" for n in range(10))
    assert found.held["fix-10"].startswith("the group of pkg-a cut here is full")


def test_fewer_than_three_wait_until_the_oldest_has_waited_seven_days(project):
    adds(project, ("one", ("pkg-a",), ("a.py",)), ("two", ("pkg-a",), ("b.py",)))
    seven = stamp(7 * DAY)
    just_before = stamp(7 * DAY - 1)

    assert [one.due for one in planned(now=just_before).groups] == [False]
    assert "2 of the 3 fixes" in planned(now=just_before).groups[0].why
    [group] = planned(now=seven).groups
    assert group.due and group.names == ("one", "two")
    assert "waited 7 days" in group.why


@pytest.mark.parametrize(("table", "names", "due"), [
    ("small_fixes_files = 2", ("one", "two"), False),
    ("small_fixes_most = 2\nsmall_fixes_least = 2", ("one", "two"), True),
    ("small_fixes_least = 4\nsmall_fixes_most = 10", ("one", "two", "three"), False),
    ("small_fixes_days = 0", ("one", "two", "three"), True),
    ('small_fixes = "grouped"', ("one", "two", "three"), True),
])
def test_each_setting_is_read_from_the_projects_table(project, write_config, table, names,
                                                      due):
    adds(project, ("one", ("pkg-a",), ("a.py",)), ("two", ("pkg-a",), ("b.py",)),
         ("three", ("pkg-a",), ("c.py",)))
    write_config(f"[projects.proj-a]\n{table}\n")
    if "least = 4" in table:
        assert [one.due for one in planned().groups] == [False]
    first = planned(now=stamp(60)).groups[0]
    assert first.names == names
    assert first.due == due
    if 'small_fixes = "grouped"' in table:
        assert small_fixes.is_grouped(small_fixes.own.load(), PROJ)


def test_a_least_above_the_most_is_refused_by_the_config_check(project, write_config):
    from moxi.config import ConfigError

    from moxi_rounds import settings

    for text in ("[defaults]\nsmall_fixes_least = 11\n",
                 "[projects.proj-a]\nsmall_fixes_most = 2\n",
                 "[defaults]\nsmall_fixes_most = 4\n[projects.proj-a]\nsmall_fixes_least = 5\n",
                 "[defaults]\nsmall_fixes_files = 0\n"):
        write_config(text)
        with pytest.raises(ConfigError):
            settings.load()
    write_config("[defaults]\nsmall_fixes_least = 1\nsmall_fixes_most = 1\n"
                 "small_fixes_days = 0\n")
    settings.load()


# -- what holds a fix --------------------------------------------------------------------

def test_a_fix_after_a_build_waits_until_it_finishes(project):
    opening.open_round("proj-a/a-round", description="a placeholder round", by="lead",
                       flow="fix")
    log.append(round_log(project.rounds, "a-round"), "stage.declared",
               {"id": "B1", "repo": PROJ, "branch": "a-branch"}, by="lead")
    add("fix-a", more=("--after", "proj-a/a-round:B1"))
    assert planned().held["fix-a"] == "waits for proj-a/a-round:B1 to finish"

    log.append(round_log(project.rounds, "a-round"), "finish.done",
               {"stage": "B1", "tip": "0" * 40}, by="coder")

    assert "fix-a" not in planned().held
    assert planned().groups[0].names == ("fix-a",)


def test_a_fix_after_a_build_that_can_never_finish_is_held_for_good(project):
    opening.open_round("proj-a/a-round", description="a placeholder round", by="lead",
                       flow="fix")
    add("fix-a", more=("--after", "proj-a/a-round:B1"))
    log.append(round_log(project.rounds, "a-round"), "round.dropped",
               {"by": "operator", "record": "comms:9"}, by="lead")

    held = planned().held["fix-a"]

    assert "can never finish" in held
    assert f"moxi rounds fix off {PROJ} fix-a --reason TEXT" in held


def build_in_repo(project, slug="a-round", branch="work"):
    """A round of proj-a with an open build of proj-a on `branch`; its worktree."""
    name = f"{PROJ}/{slug}"
    opening.open_round(name, description="a placeholder round", by="lead", flow="fix")
    made = commissioning.commission(name, builder="coder", by="lead", repo=PROJ,
                                    branch=branch)
    return GitRepo(made.worktree)


def test_a_fix_whose_file_an_open_build_changes_waits_and_names_the_build(project):
    worktree = build_in_repo(project)
    worktree.commit("src/a.py", "changed")
    add("fix-a", files=("src/a.py",))
    add("fix-b", files=("src/b.py",))
    add("fix-c", files=("SRC/A.py",))

    found = small_fixes.plan(PROJ, now=NOW)

    assert found.held == {
        "fix-a": "src/a.py is changed by the open build proj-a/a-round B1 (branch work)"}
    assert found.groups[0].names == ("fix-b", "fix-c")


def test_an_open_build_with_no_commit_holds_nothing(project):
    build_in_repo(project)
    add("fix-a", files=("README",))
    assert small_fixes.plan(PROJ, now=NOW).held == {}


def test_an_open_build_that_cannot_be_read_is_named_on_a_line_of_its_own(project,
                                                                         capsys):
    build_in_repo(project)
    add("fix-a")
    (project.repo.root / ".git").rename(project.repo.root / "moved-git")
    capsys.readouterr()

    assert main(["fix", "list", PROJ]) == 0

    said = capsys.readouterr().out
    assert "note: the open build proj-a/a-round B1 could not be read" in said
    assert "held:" not in said


# -- fix group ---------------------------------------------------------------------------

def test_fix_group_without_open_prints_the_groups_and_writes_nothing(project, capsys):
    three(project)
    adds(project, ("late", ("pkg-b",), ("b.py",)))
    before = log.project_log(project.rounds).read_bytes()
    entries = sorted(path.name for path in project.rounds.iterdir())
    heads = project.repo.git("for-each-ref", "refs/heads")
    worktrees = project.repo.git("worktree", "list")
    capsys.readouterr()

    assert main(["fix", "group", PROJ]) == 0

    said = capsys.readouterr().out
    assert said.startswith("group of pkg-a: 3 fixes, 3 files, due: 3 fixes, at least 3\n"
                           "  would open proj-a/fixes-pkg-a-1 on the branch "
                           "fixes-pkg-a-1\n")
    assert "group of pkg-b: 1 fix, 1 file, not due" in said
    assert log.project_log(project.rounds).read_bytes() == before
    assert sorted(path.name for path in project.rounds.iterdir()) == entries
    assert not any(path.is_dir() for path in project.rounds.iterdir())
    assert project.repo.git("for-each-ref", "refs/heads") == heads
    assert project.repo.git("worktree", "list") == worktrees


def test_open_makes_the_round_its_note_and_its_commission_once(project, capsys):
    three(project)

    said = opened_group(project, capsys)

    name = "proj-a/fixes-pkg-a-1"
    [claim] = of_type(project.rounds, small_fixes.CLAIMED)
    assert {key: claim[key] for key in ("round", "packages", "branch", "names")} == {
        "round": name, "packages": ["pkg-a"], "branch": "fixes-pkg-a-1",
        "names": ["fix-a", "fix-b", "fix-c"]}
    [opened] = round_events(project.rounds, "fixes-pkg-a-1", "round.opened")
    assert opened["flow"] == "fix" and opened["fix_group"] == ["fix-a", "fix-b", "fix-c"]
    assert "lead" not in opened and "small_fixes" not in opened
    assert opened["description"] == (
        "3 small fixes of pkg-a, grouped: each fix's text is in small-fixes.md in this "
        "round's folder")
    note = (project.rounds / "fixes-pkg-a-1" / "small-fixes.md").read_text(encoding="utf-8")
    assert note.count(TEXT) == 3 and "## fix-c" in note
    assert "- files: src/c.py, src/a.py" in note
    assert f"moxi rounds fix back {PROJ} NAME --reason TEXT" in note
    [made] = round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")
    assert (made["stage"], made["repo"], made["branch"], made["builder"]) == (
        "B1", PROJ, "fixes-pkg-a-1", LEAD)
    [told] = round_events(project.rounds, "fixes-pkg-a-1", "finished.line")
    assert (told["line"], told["source"]) == ("quiet", "commission")
    worktree = Path(small_fixes_expand(made["worktree"]))
    assert worktree.is_dir()
    assert f"grouped fix-a, fix-b, fix-c of pkg-a into {name}" in said
    assert {one.state for one in listing().values()} == {"grouped"}

    again = opened_group(project, capsys)

    assert again == f"no group of {PROJ} is due\n"
    assert len(of_type(project.rounds, small_fixes.CLAIMED)) == 1
    assert len(round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")) == 1


def small_fixes_expand(recorded):
    from moxi_rounds import places

    return places.expand_home(recorded)


def test_open_in_a_project_with_a_checklist_marks_none_and_the_note_says_so(
        project, capsys, write_config):
    write_config('[projects.proj-a]\nchecklist = [\n  { id = "public-surface", text = '
                 '"Adds a public command.", skills = ["layout-review"] },\n]\n')
    three(project)

    opened_group(project, capsys)

    [opened] = round_events(project.rounds, "fixes-pkg-a-1", "round.opened")
    assert opened["marked"] == [] and opened["flow"] == "fix"
    note = (project.rounds / "fixes-pkg-a-1" / "small-fixes.md").read_text(encoding="utf-8")
    assert "opened with no item marked" in note and "fix back" in note
    assert round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")


def test_a_fix_flow_with_a_design_step_is_refused_before_the_claim(project, capsys,
                                                                   write_config):
    write_config('[flows.fix]\nsteps = [ { step = "design", by = "lead" }, '
                 '{ step = "build", by = "builder" }, { step = "finish", by = "builder" } ]'
                 '\n')
    three(project)
    capsys.readouterr()

    assert main(["fix", "group", PROJ, "--open", "--as", "scout"]) == 3

    assert "the flow fix has a design step" in capsys.readouterr().err
    assert of_type(project.rounds, small_fixes.CLAIMED) == []


# -- what becomes of a group's fixes -----------------------------------------------------

def test_a_landed_group_makes_its_fixes_fixed_but_not_one_sent_back(project, capsys):
    three(project)
    opened_group(project, capsys)
    assert main(["fix", "back", PROJ, "fix-b", "--reason", "left out", "--as", "lead-a"]) == 0
    [back] = of_type(project.rounds, small_fixes.BACK)
    assert (back["name"], back["round"], back["reason"]) == (
        "fix-b", "proj-a/fixes-pkg-a-1", "left out")

    log.append(round_log(project.rounds, "fixes-pkg-a-1"), "finish.done",
               {"stage": "B1", "tip": "0" * 40}, by="coder")

    found = listing()
    assert [found[one].state for one in ("fix-a", "fix-b", "fix-c")] == [
        "fixed", "waiting", "fixed"]
    assert found["fix-b"].added_at == stamp(60)
    assert main(["fix", "back", PROJ, "fix-a", "--reason", "late", "--as", "lead-a"]) == 3
    assert "fix-a is fixed" in capsys.readouterr().err
    assert len(of_type(project.rounds, small_fixes.BACK)) == 1


def test_a_dropped_round_sends_every_fix_back_with_its_first_date_to_be_grouped_again(
        project, capsys):
    three(project)
    opened_group(project, capsys)
    assert main(["drop", "proj-a/fixes-pkg-a-1", "--by", "lead", "--record",
                 "comms:5", "--as", "lead-a"]) == 0

    found = listing()
    assert {one.state for one in found.values()} == {"waiting"}
    assert found["fix-a"].added_at == T0
    assert "ended without landing" in found["fix-a"].reason

    said = opened_group(project, capsys)

    assert "into proj-a/fixes-pkg-a-2" in said
    assert {one.round_name for one in listing().values()} == {"proj-a/fixes-pkg-a-2"}


FIRST = "proj-a/fixes-pkg-a-1"


def end_build(project, how):
    """End the build of the group `FIRST` as `how` says, its round left open."""
    if how == "finished":
        log.append(round_log(project.rounds, "fixes-pkg-a-1"), "finish.done",
                   {"stage": "B1", "tip": "0" * 40}, by="coder")
    elif how == "merged by the lander":
        log.append(round_log(project.rounds, "fixes-pkg-a-1"), "queue.landed",
                   {"stage": "B1", "tip": "0" * 40, "batch": "b-1"}, by="lander")
    else:
        assert main(["drop", FIRST, "B1", "--by", "lead", "--record", "comms:4",
                     "--as", "lead-a"]) == 0
    assert states.fold(round_events(project.rounds, "fixes-pkg-a-1")).status == states.OPEN


@pytest.mark.parametrize("how", ["finished", "merged by the lander", "dropped"])
def test_a_groups_build_holds_its_packages_other_fixes_only_while_it_is_open(
        project, capsys, how):
    three(project)
    opened_group(project, capsys)
    adds(project, *((f"more-{n}", ("pkg-a",), (f"m{n}.py",)) for n in range(3)))
    assert planned().held["more-0"] == f"waits for the open group {FIRST} of pkg-a"

    end_build(project, how)

    assert planned().held == {}
    assert "into proj-a/fixes-pkg-a-2" in opened_group(project, capsys)
    assert {listing()[f"more-{n}"].round_name for n in range(3)} == {"proj-a/fixes-pkg-a-2"}


def test_a_dropped_builds_fixes_wait_again_and_the_list_says_so_beside_each(
        project, capsys):
    three(project)
    opened_group(project, capsys)

    end_build(project, "dropped")

    found = listing()
    assert {one.state for one in found.values()} == {"waiting"}
    assert found["fix-a"].added_at == T0
    capsys.readouterr()
    assert main(["fix", "list", PROJ]) == 0
    said = capsys.readouterr().out.splitlines()
    assert [said[position + 1] for position, line in enumerate(said)
            if line.startswith("  fix-")] == [
        f"    back: its group {FIRST}'s build was dropped"] * 3


SECOND = "proj-a/fixes-pkg-a-2"


def commissioned_again(project, capsys):
    """Drop the build of the group `FIRST` (fix-a, fix-b, fix-c), let a second group
    take fix-a alone, then commission `FIRST`'s stage again; give what it said."""
    three(project)
    opened_group(project, capsys)
    end_build(project, "dropped")
    # A second group takes fix-a alone: an open build holds the other two back.
    held_back = [("proj-a/other", "B1", "other", frozenset({"src/b.py", "src/c.py"}))]
    made = small_fixes.make(PROJ, by="scout", now=stamp(8 * DAY),
                            builds=lambda key, settings: (held_back, []))
    assert [one.claim.names for one in made.made] == [("fix-a",)]
    kept = Path(small_fixes_expand(round_events(
        project.rounds, "fixes-pkg-a-1", "build.commissioned")[0]["worktree"]))
    if kept.exists():
        project.repo.git("worktree", "remove", "--force", str(kept))
    existing = ["--existing"] if project.repo.git("branch", "--list", "fixes-pkg-a-1") \
        else []
    capsys.readouterr()
    assert main(["commission", FIRST, "B1", "--builder", "coder", "--kind", "work",
                 *existing, "--as", "lead"]) == 0
    return capsys.readouterr().out.splitlines()


def where(*names):
    """Each fix's state and group as the list reads now."""
    found = listing()
    return [(found[one].state, found[one].round_name) for one in names]


def test_a_dropped_stage_commissioned_again_holds_only_its_fixes_no_group_took(
        project, capsys):
    said = commissioned_again(project, capsys)

    assert [line for line in said if line.startswith("small fix left out")] == [
        f"small fix left out: fix-a, in a group {SECOND}"]
    assert where("fix-a", "fix-b", "fix-c") == [
        ("grouped", SECOND), ("grouped", FIRST), ("grouped", FIRST)]
    assert {one.round_name for one in small_fixes.read(PROJ)[1].open_claims()} == {
        FIRST, SECOND}


@pytest.mark.parametrize("how", ["finished", "merged by the lander"])
def test_a_stage_commissioned_again_that_lands_fixes_only_what_it_held(
        project, capsys, how):
    commissioned_again(project, capsys)

    log.append(round_log(project.rounds, "fixes-pkg-a-1"), *(
        ("finish.done", {"stage": "B1", "tip": "0" * 40}) if how == "finished" else
        ("queue.landed", {"stage": "B1", "tip": "0" * 40, "batch": "b-1"})), by="coder")

    assert where("fix-a", "fix-b", "fix-c") == [
        ("grouped", SECOND), ("fixed", FIRST), ("fixed", FIRST)]
    assert {one.round_name for one in small_fixes.read(PROJ)[1].open_claims()} == {SECOND}

    log.append(round_log(project.rounds, "fixes-pkg-a-2"), "finish.done",
               {"stage": "B1", "tip": "0" * 40}, by="coder")

    assert where("fix-a", "fix-b", "fix-c") == [
        ("fixed", SECOND), ("fixed", FIRST), ("fixed", FIRST)]


@pytest.mark.parametrize("how", ["dropped", "sent back"])
def test_a_fix_the_second_group_lets_go_waits_when_the_first_lands_after(
        project, capsys, how):
    commissioned_again(project, capsys)
    if how == "dropped":
        assert main(["drop", SECOND, "B1", "--by", "lead", "--record", "comms:6",
                     "--as", "lead-a"]) == 0
    else:
        assert main(["fix", "back", PROJ, "fix-a", "--reason", "too big",
                     "--as", "lead-a"]) == 0

    end_build(project, "finished")

    assert where("fix-a", "fix-b", "fix-c") == [
        ("waiting", None), ("fixed", FIRST), ("fixed", FIRST)]
    assert listing()["fix-a"].added_at == T0


def test_a_stage_commissioned_again_and_dropped_again_sends_back_only_what_it_held(
        project, capsys):
    commissioned_again(project, capsys)

    assert main(["drop", FIRST, "B1", "--by", "lead", "--record", "comms:7",
                 "--as", "lead-a"]) == 0

    assert where("fix-a", "fix-b", "fix-c") == [
        ("grouped", SECOND), ("waiting", None), ("waiting", None)]
    assert [listing()[one].dropped_from for one in ("fix-a", "fix-b", "fix-c")] == [
        None, FIRST, FIRST]


class _WouldWait(BaseException):
    """A write that another write's lock would hold back, raised before it writes."""


def holding_back(monkeypatch):
    """While `on`, a write that needs a lock this process holds raises `_WouldWait`, as
    a write in another process would wait there for it to end."""
    real = write._lock
    state = {"on": False}

    @contextmanager
    def lock(path, wait_s):
        if state["on"] and moxi_files.lock_held(path):
            raise _WouldWait(path)
        with real(path, wait_s):
            yield

    monkeypatch.setattr(write, "_lock", lock)
    return state


def dropped_group(project, capsys):
    """Drop the build of the group `FIRST` (fix-a, fix-b, fix-c), its worktree removed;
    give the command that commissions its stage again."""
    three(project)
    opened_group(project, capsys)
    end_build(project, "dropped")
    kept = Path(small_fixes_expand(round_events(
        project.rounds, "fixes-pkg-a-1", "build.commissioned")[0]["worktree"]))
    if kept.exists():
        project.repo.git("worktree", "remove", "--force", str(kept))
    existing = ["--existing"] if project.repo.git("branch", "--list", "fixes-pkg-a-1") \
        else []
    capsys.readouterr()
    return ["commission", FIRST, "B1", "--builder", "coder", "--kind", "work", *existing,
            "--as", "lead"]


def claim_all():
    """A second group's claim of every waiting fix, nothing held back."""
    return small_fixes.make(PROJ, by="scout", now=stamp(8 * DAY),
                            builds=lambda key, settings: ([], []))


def test_a_claim_between_a_groups_commission_read_and_its_line_takes_none_of_its_fixes(
        project, capsys, monkeypatch):
    again = dropped_group(project, capsys)
    held = holding_back(monkeypatch)
    real_bring = commissioning.private_files.bring
    waited = []

    def bring(*args, **kwargs):
        # The commission has read the list and not written its line yet.
        held["on"] = True
        try:
            claim_all()
        except _WouldWait:
            waited.append("claim")
        finally:
            held["on"] = False
        return real_bring(*args, **kwargs)

    monkeypatch.setattr(commissioning.private_files, "bring", bring)

    assert main(again) == 0
    assert waited == ["claim"]
    monkeypatch.setattr(commissioning.private_files, "bring", real_bring)
    claim_all()

    assert where("fix-a", "fix-b", "fix-c") == [("grouped", FIRST)] * 3
    assert {one.round_name for one in small_fixes.read(PROJ)[1].open_claims()} == {FIRST}


def test_a_groups_commission_between_a_claims_read_and_its_line_is_refused_with_no_fix(
        project, capsys, monkeypatch):
    again = dropped_group(project, capsys)
    held = holding_back(monkeypatch)
    real_listing = small_fixes._listing_of
    waited = []

    def listing_of(view, home):
        # The claim reads the list under the project's lock: the commission comes now.
        if not waited and not held["on"]:
            held["on"] = True
            try:
                main(again)
            except _WouldWait:
                waited.append("commission")
            finally:
                held["on"] = False
        return real_listing(view, home)

    monkeypatch.setattr(small_fixes, "_listing_of", listing_of)
    claim_all()
    monkeypatch.setattr(small_fixes, "_listing_of", real_listing)

    assert waited == ["commission"]
    assert where("fix-a", "fix-b", "fix-c") == [("grouped", SECOND)] * 3
    capsys.readouterr()
    assert main(again) == 3
    assert "nothing to build" in capsys.readouterr().err
    assert len(round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")) == 1


@pytest.mark.parametrize("how", ["finished", "merged by the lander"])
def test_a_group_never_dropped_fixes_every_fix_it_holds_when_it_lands(
        project, capsys, how):
    three(project)
    opened_group(project, capsys)
    assert where("fix-a", "fix-b", "fix-c") == [("grouped", FIRST)] * 3

    end_build(project, how)

    assert where("fix-a", "fix-b", "fix-c") == [("fixed", FIRST)] * 3


# -- a run cut off part-way --------------------------------------------------------------

@pytest.mark.parametrize(("module", "attr"), [
    ("opening", "open_round"), ("small_fixes", "note"),
    ("commissioning", "commission")])
def test_a_run_cut_off_is_finished_by_the_next_with_one_round_and_one_build(
        project, capsys, monkeypatch, module, attr):
    import moxi_rounds

    three(project)
    kill_once(monkeypatch, getattr(moxi_rounds, module), attr)
    with pytest.raises(Killed):
        main(["fix", "group", PROJ, "--open", "--as", "scout"])
    assert len(of_type(project.rounds, small_fixes.CLAIMED)) == 1

    said = opened_group(project, capsys)

    assert "finishing the group proj-a/fixes-pkg-a-1" in said
    assert len(of_type(project.rounds, small_fixes.CLAIMED)) == 1
    assert sorted(path.name for path in project.rounds.iterdir()
                  if path.is_dir()) == ["fixes-pkg-a-1"]
    assert len(round_events(project.rounds, "fixes-pkg-a-1", "round.opened")) == 1
    assert len(round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")) == 1
    assert (project.rounds / "fixes-pkg-a-1" / "small-fixes.md").exists()


@pytest.mark.parametrize(("module", "attr"), [
    ("opening", "open_round"), ("small_fixes", "note"),
    ("commissioning", "commission")])
def test_a_cut_off_group_whose_fixes_were_all_sent_back_is_not_built(
        project, capsys, monkeypatch, module, attr):
    import moxi_rounds

    three(project)
    kill_once(monkeypatch, getattr(moxi_rounds, module), attr)
    with pytest.raises(Killed):
        main(["fix", "group", PROJ, "--open", "--as", "scout"])
    for one in ("fix-a", "fix-b", "fix-c"):
        assert main(["fix", "back", PROJ, one, "--reason", "not now", "--as", "lead"]) == 0
        assert main(["fix", "off", PROJ, one, "--reason", "not now", "--as", "lead"]) == 0

    said = opened_group(project, capsys)

    assert "no group of proj-a is due" in said and "finishing" not in said
    assert project.repo.git("branch", "--list", "fixes-*") == ""
    is_open = (project.rounds / "fixes-pkg-a-1").exists()
    assert is_open == (attr != "open_round")
    assert ("moxi rounds drop proj-a/fixes-pkg-a-1 --by WHO --record PTR" in said) == is_open
    if is_open:
        # Nor by hand.
        assert main(["commission", "--finished-line", "quiet", "proj-a/fixes-pkg-a-1", "--repo", PROJ, "--branch",
                     "by-hand", "--builder", "coder", "--kind", "work", "--as", "lead"]) == 3
        refused = capsys.readouterr().err
        assert "every small fix of this group was sent back" in refused
        assert "moxi rounds drop proj-a/fixes-pkg-a-1 --by lead --record PTR" in refused
        assert round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned") == []

    # Its package is free: the next fixes get a group under a name of its own.
    adds(project, *((f"more-{n}", ("pkg-a",), (f"m{n}.py",)) for n in range(3)))
    assert "into proj-a/fixes-pkg-a-2" in opened_group(project, capsys)


def test_a_cut_off_group_is_finished_with_the_fixes_still_in_it(project, capsys,
                                                                monkeypatch):
    three(project)
    kill_once(monkeypatch, opening, "open_round")
    with pytest.raises(Killed):
        main(["fix", "group", PROJ, "--open", "--as", "scout"])
    assert main(["fix", "back", PROJ, "fix-b", "--reason", "not now", "--as", "lead"]) == 0

    opened_group(project, capsys)

    [opened] = round_events(project.rounds, "fixes-pkg-a-1", "round.opened")
    assert opened["fix_group"] == ["fix-a", "fix-c"]
    note = (project.rounds / "fixes-pkg-a-1" / "small-fixes.md").read_text(encoding="utf-8")
    assert "## fix-a" in note and "## fix-c" in note and "## fix-b" not in note


def test_a_branch_in_the_way_refuses_the_commission_and_a_later_run_finishes_it(
        project, capsys, monkeypatch):
    three(project)
    real = commissioning.commission
    calls = []

    def in_the_way(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            project.repo.git("branch", "fixes-pkg-a-1")
        return real(*args, **kwargs)

    monkeypatch.setattr(commissioning, "commission", in_the_way)
    capsys.readouterr()
    assert main(["fix", "group", PROJ, "--open", "--as", "scout"]) == 3
    said = capsys.readouterr().out
    assert "the commission of proj-a/fixes-pkg-a-1 was refused" in said
    assert "the group stands" in said
    assert round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned") == []

    project.repo.git("branch", "-D", "fixes-pkg-a-1")
    opened_group(project, capsys)

    assert len(round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")) == 1
    assert len(of_type(project.rounds, small_fixes.CLAIMED)) == 1


def test_a_target_that_cannot_be_read_refuses_and_is_finished_later(project, capsys):
    three(project)
    project.repo.git("switch", "-q", "--detach", "main")
    capsys.readouterr()

    assert main(["fix", "group", PROJ, "--open", "--as", "scout"]) == 3
    assert "the commission of proj-a/fixes-pkg-a-1 was refused" in capsys.readouterr().out

    project.repo.git("switch", "-q", "main")
    opened_group(project, capsys)
    assert len(round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")) == 1


# -- the refusal -------------------------------------------------------------------------

def test_with_grouped_an_opening_in_a_fix_only_flow_is_refused_with_the_add_command(
        project, capsys, write_config):
    write_config(GROUPED)

    assert main(["open", "proj-a/a-round", "--description", "a placeholder round",
                 "--flow", "fix", "--as", "lead"]) == 3

    said = capsys.readouterr().err
    assert ADD in said and "--broken use|data|landings --proof PTR" in said
    assert "for what the person asked to have now, open a round with --flow fix " \
           "--asked PTR;" in said
    assert not (project.rounds / "a-round").exists()
    assert main(["open", "proj-a/b-round", "--description", "a placeholder round",
                 "--flow", "small", "--as", "lead"]) == 0
    [event] = round_events(project.rounds, "b-round")
    assert event["small_fixes"] == [PROJ]


def test_with_grouped_a_flow_of_your_own_with_no_design_is_refused_and_one_with_is_not(
        project, write_config):
    finish = '{ step = "finish", by = "builder" }'
    write_config(GROUPED + '\n[flows.quick]\nsteps = [ { step = "build", by = "builder" }, '
                 f'{finish} ]\n[flows.drawn]\nsteps = [ {{ step = "design", by = "lead" }}, '
                 f'{{ step = "build", by = "builder" }}, {finish} ]\n')
    assert main(["open", "proj-a/a-round", "--description", "a", "--flow", "quick",
                 "--as", "lead"]) == 3
    assert main(["open", "proj-a/b-round", "--description", "a", "--flow", "drawn",
                 "--as", "lead"]) == 0


def test_with_grouped_a_round_its_checklist_marks_step_up_is_not_refused(project,
                                                                          write_config):
    write_config(GROUPED + 'checklist = [\n  { id = "public-surface", text = "Adds a '
                 'public command.", skills = ["layout-review"] },\n]\n')
    assert main(["open", "proj-a/a-round", "--description", "a", "--flow", "fix",
                 "--checklist", "public-surface", "--as", "lead"]) == 0
    assert main(["open", "proj-a/b-round", "--description", "a", "--flow", "fix",
                 "--checklist", "none", "--as", "lead"]) == 3


def test_with_grouped_a_round_moved_to_a_fix_only_flow_is_refused_at_its_commission(
        project, capsys, write_config):
    write_config(GROUPED)
    name = "proj-a/a-round"
    opening.open_round(name, description="a placeholder round", by="lead", flow="small")
    ruling.rule(name, item="flow:fix", record="comms:3", by="lead")
    before = round_log(project.rounds, "a-round").read_bytes()
    capsys.readouterr()

    assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ, "--branch", "work", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 3

    assert ADD in capsys.readouterr().err
    assert round_log(project.rounds, "a-round").read_bytes() == before
    assert project.repo.git("branch", "--list", "work") == ""


def test_with_grouped_a_groups_second_stage_is_refused_and_its_one_stage_taken_again(
        project, capsys, write_config):
    write_config(GROUPED)
    three(project)
    opened_group(project, capsys)
    name = "proj-a/fixes-pkg-a-1"
    assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ, "--branch", "more", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 3
    assert "a group's round builds its one stage" in capsys.readouterr().err
    assert main(["drop", name, "B1", "--by", "lead", "--record", "comms:4",
                 "--as", "lead"]) == 0
    kept = Path(small_fixes_expand(round_events(
        project.rounds, "fixes-pkg-a-1", "build.commissioned")[0]["worktree"]))
    if kept.exists():
        project.repo.git("worktree", "remove", "--force", str(kept))
    existing = ["--existing"] if project.repo.git("branch", "--list", "fixes-pkg-a-1") \
        else []

    assert main(["commission", "--finished-line", "quiet", name, "B1", "--builder", "coder", "--kind", "work", *existing,
                 "--as", "lead"]) == 0


def test_with_any_or_no_setting_open_and_commission_write_what_they_write_without_it(
        project, capsys, write_config):
    lines, kinds = [], []
    for slug, setting in (("a-round", None), ("b-round", "any")):
        if setting is not None:
            write_config(f'[projects.proj-a]\nsmall_fixes = "{setting}"\n')
        name = f"{PROJ}/{slug}"
        assert main(["open", name, "--description", "a placeholder round", "--flow",
                     "fix", "--as", "lead"]) == 0
        assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ, "--branch", f"work-{slug}",
                     "--builder", "coder", "--kind", "work", "--as", "lead"]) == 0
        lines.append(round_log(project.rounds, slug).read_bytes().splitlines()[0])
        kinds.append([sorted(one) for one in round_events(project.rounds, slug)])
    [opened, _declared, made, level, told] = round_events(project.rounds, "a-round")
    assert set(opened) == {"v", "n", "at", "actor", "type", "description", "flow",
                           "steps", "ruling_search"}
    assert made["type"] == "build.commissioned"
    assert level["type"] == "build.level"
    assert (told["type"], told["line"], told["source"]) == ("finished.line", "quiet",
                                                            "commission")
    assert lines[0] == lines[1]
    assert kinds[0] == kinds[1]


def test_rounds_opened_before_the_setting_and_by_an_older_moxi_are_commissioned(
        project, write_config):
    opening.open_round("proj-a/a-round", description="a", by="lead", flow="fix")
    older = project.rounds / "b-round"
    older.mkdir(parents=True)
    log.append(log.round_log(older), "round.opened",
               {"description": "a", "flow": "fix", "steps": [
                   {"step": "build", "by": "builder"},
                   {"step": "finish", "by": "builder"}]}, by="lead")
    write_config(GROUPED)

    assert main(["commission", "--finished-line", "quiet", "proj-a/a-round", "--repo", PROJ, "--branch", "one",
                 "--builder", "coder", "--kind", "work", "--as", "lead"]) == 0
    assert main(["commission", "--finished-line", "quiet", "proj-a/b-round", "--repo", PROJ, "--branch", "two",
                 "--builder", "coder", "--kind", "work", "--as", "lead"]) == 0


def test_a_round_of_another_project_is_refused_a_build_in_a_grouped_one(
        project, capsys, write_config):
    _repo_b, rounds_b = other_project(project.tmp, project.repo)
    write_config(GROUPED)
    name = "proj-b/a-round"
    assert main(["open", name, "--description", "a", "--flow", "fix", "--as", "lead"]) == 0
    before = round_log(rounds_b, "a-round").read_bytes()
    capsys.readouterr()

    # The repo is a project's key in any case.
    for repo in (PROJ, PROJ.upper()):
        assert main(["commission", "--finished-line", "quiet", name, "--repo", repo, "--branch", "work", "--builder",
                     "coder", "--kind", "work", "--as", "lead"]) == 3
        said = capsys.readouterr().err
        assert ADD in said and "--broken use|data|landings --proof PTR" in said
        assert "--flow fix --asked PTR" in said

    assert round_log(rounds_b, "a-round").read_bytes() == before
    assert project.repo.git("branch", "--list", "work") == ""
    # Its own project keeps no list, so a build there is not refused.
    assert main(["commission", "--finished-line", "quiet", name, "--repo", OTHER, "--branch", "work", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 0


def test_a_round_of_a_grouped_project_builds_in_one_that_is_not(project, capsys,
                                                                write_config):
    other_project(project.tmp, project.repo)
    write_config(GROUPED)
    name = "proj-a/a-round"
    opening.open_round(name, description="a", by="lead", flow="small")
    ruling.rule(name, item="flow:fix", record="comms:3", by="lead")

    assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ, "--branch", "work", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 3
    assert ADD in capsys.readouterr().err
    assert main(["commission", "--finished-line", "quiet", name, "--repo", OTHER, "--branch", "work", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 0


def test_another_projects_round_opened_before_the_setting_builds_in_it(project,
                                                                       write_config):
    _repo_b, rounds_b = other_project(project.tmp, project.repo)
    name = "proj-b/a-round"
    opening.open_round(name, description="a", by="lead", flow="fix")
    assert "small_fixes" not in round_events(rounds_b, "a-round")[0]
    write_config(GROUPED)

    assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ, "--branch", "work", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 0


def test_another_projects_group_is_no_way_into_a_grouped_project(project, capsys,
                                                                 write_config,
                                                                 monkeypatch):
    other_project(project.tmp, project.repo)
    write_config(GROUPED)
    for n in range(3):
        add(f"b-{n}", "pkg-a", files=(f"b{n}.py",), project=OTHER)
    kill_once(monkeypatch, commissioning, "commission")
    with pytest.raises(Killed):
        main(["fix", "group", OTHER, "--open", "--as", "scout"])
    capsys.readouterr()

    assert main(["commission", "--finished-line", "quiet", "proj-b/fixes-pkg-a-1", "--repo", PROJ, "--branch", "work",
                 "--builder", "coder", "--kind", "work", "--as", "lead"]) == 3
    assert "in its own project" in capsys.readouterr().err


@pytest.mark.parametrize("home", [PROJ, OTHER])
@pytest.mark.parametrize("reason", ["use", "data", "landings"])
def test_a_fix_to_something_broken_is_built_from_any_projects_round(
        project, write_config, reason, home):
    other_project(project.tmp, project.repo)
    write_config('[defaults]\nflow = "small"\n' + GROUPED + CHECKLIST
                 + "[projects.proj-b]\n" + CHECKLIST)
    name = f"{home}/a-round"

    assert main(["open", name, "--description", "a", "--flow", "fix", "--broken", reason,
                 "--proof", "comms:77", "--checklist", "none", "--as", "lead"]) == 0
    assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ, "--branch", "work", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 0


@pytest.mark.parametrize("home", [PROJ, OTHER])
def test_what_the_person_asked_for_now_is_built_from_any_projects_round(
        project, write_config, home):
    other_project(project.tmp, project.repo)
    write_config('[defaults]\nflow = "small"\n' + GROUPED + CHECKLIST
                 + "[projects.proj-b]\n" + CHECKLIST)
    name = f"{home}/a-round"

    assert main(["open", name, "--description", "a", "--flow", "fix", "--asked",
                 "comms:91", "--checklist", "none", "--as", "lead"]) == 0
    assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ, "--branch", "work", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 0


# -- taking the rule off -----------------------------------------------------------------

@pytest.fixture
def agent(monkeypatch):
    """The core's agent test: names the harness it is told, none until then; the person
    test passes while it names none. The core finds no launcher to ask the operator
    through, so an agent's change the fence names is refused, not asked."""
    from types import SimpleNamespace

    from moxi import modules, terminal

    found = {"harness": None}
    load = modules.load

    def no_launcher(name, **kwargs):
        if name == "launcher":
            return SimpleNamespace(state="absent", api=None,
                                   reason="the launcher is not installed")
        return load(name, **kwargs)

    monkeypatch.setattr(terminal, "agent", lambda *a, **k: found["harness"])
    monkeypatch.setattr(terminal, "person", lambda *a, **k: found["harness"] is None)
    monkeypatch.setattr(modules, "load", no_launcher)
    return found


@pytest.mark.parametrize(("text", "argv", "whose"), [
    (GROUPED, ["set", "rounds", "projects", '{proj-a = {small_fixes = "any"}}'], PROJ),
    (GROUPED, ["set", "rounds", "projects", '{proj-a = {idle_days = 3}}'], PROJ),
    (GROUPED, ["unset", "rounds", "projects"], PROJ),
    ('[defaults]\nsmall_fixes = "grouped"\n',
     ["set", "rounds", "defaults.small_fixes", "any"], "every project with no setting"),
    ('[defaults]\nsmall_fixes = "grouped"\n',
     ["unset", "rounds", "defaults.small_fixes"], "every project with no setting"),
    (GROUPED, ["set", "rounds", "projects",
               '{proj-a = {small_fixes = "grouped", small_fixes_least = 1}}'], PROJ),
    (GROUPED, ["set", "rounds", "defaults.small_fixes_least", "1"], PROJ),
    (GROUPED, ["set", "rounds", "defaults.small_fixes_days", "0"], PROJ),
    ('[defaults]\nsmall_fixes = "grouped"\n',
     ["set", "rounds", "defaults.small_fixes_days", "0"], "every project with no setting"),
    ('[defaults]\nsmall_fixes_least = 1\n',
     ["set", "rounds", "defaults.small_fixes", "grouped"], "every project with no setting"),
], ids=["any", "left out", "table unset", "default any", "default unset", "groups of one",
        "groups of one by default", "no wait by default", "no wait, all by default",
        "turned on with groups of one"])
def test_an_agent_cannot_take_the_rule_off_and_the_person_can(
        project, capsys, write_config, agent, text, argv, whose):
    from moxi import cli
    from moxi_rounds import paths

    write_config(text)
    file = paths.LAYOUT.config_file()
    before = file.read_bytes()
    agent["harness"] = "claude"
    capsys.readouterr()

    assert cli.main(["config", *argv]) == 3

    said = capsys.readouterr().err
    assert whose in said and "is for the operator, and nothing can ask them" in said
    assert "(the launcher is not installed)" in said
    assert file.read_bytes() == before
    agent["harness"] = None
    assert cli.main(["config", *argv]) == 0
    assert file.read_bytes() != before


def test_an_agent_turns_the_rule_on_and_changes_what_leaves_it(project, write_config,
                                                               agent):
    from moxi import cli

    write_config("")
    agent["harness"] = "claude"
    for argv in (["set", "rounds", "projects", '{proj-a = {small_fixes = "grouped"}}'],
                 ["set", "rounds", "projects",
                  '{proj-a = {small_fixes = "grouped", idle_days = 3}}'],
                 ["set", "rounds", "defaults.small_fixes", "grouped"],
                 # The default holds the rule, so the project's table may go.
                 ["unset", "rounds", "projects"],
                 ["set", "rounds", "defaults.idle_days", "4"],
                 # Fixes still wait for each other.
                 ["set", "rounds", "defaults.small_fixes_least", "2"],
                 ["set", "rounds", "defaults.small_fixes_days", "1"]):
        assert cli.main(["config", *argv]) == 0, argv


def test_the_setting_turned_off_again_refuses_nothing(project, write_config):
    write_config(GROUPED)
    name = "proj-a/a-round"
    opening.open_round(name, description="a", by="lead", flow="small")
    ruling.rule(name, item="flow:fix", record="comms:3", by="lead")
    write_config("")

    assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ, "--branch", "work", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 0
    assert main(["open", "proj-a/b-round", "--description", "a", "--flow", "fix",
                 "--as", "lead"]) == 0


# -- the way past it ---------------------------------------------------------------------

@pytest.mark.parametrize("reason", ["use", "data", "landings"])
def test_broken_with_a_proof_opens_records_shows_lists_and_commissions(
        project, capsys, write_config, monkeypatch, reason):
    write_config(GROUPED)
    comms = FakeComms()
    monkeypatch.setattr(telling, "comms_api", lambda: comms)
    name = "proj-a/a-round"

    assert main(["open", name, "--description", "a placeholder round", "--flow", "fix",
                 "--broken", reason, "--proof", "comms:77", "--as", "lead"]) == 0

    said = capsys.readouterr().out
    assert f"broken: {reason}, proof comms:77\nthe project's lead was told\n" in said
    [event] = round_events(project.rounds, "a-round")
    assert (event["broken"], event["proof"], event["small_fixes"]) == (
        reason, "comms:77", [PROJ])
    assert main(["show", name]) == 0
    assert f"broken: {reason}, proof comms:77\n" in capsys.readouterr().out
    assert main(["show", name, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["broken"] == {"broken": reason,
                                                              "proof": "comms:77"}
    assert main(["list", PROJ]) == 0
    assert f"broken: {reason}, proof comms:77" in capsys.readouterr().out
    assert main(["list", PROJ, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rounds"][0]["broken"] == {
        "broken": reason, "proof": "comms:77"}
    assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ, "--branch", "work", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 0
    [key] = comms.told
    assert key == ("broken", name) and comms.told[key].to == [LEAD]
    assert f"broken {reason}, proof comms:77" in comms.told[key].text
    assert len(comms.calls) == 1


@pytest.mark.parametrize(("more", "code", "words"), [
    (["--broken", "data"], 2, "--broken and --proof go together"),
    (["--proof", "comms:77"], 2, "--broken and --proof go together"),
    (["--broken", "later", "--proof", "comms:77"], 2, "is none of use, data, landings"),
    (["--broken", "data", "--proof", "a hunch"], 3, "is not a pointer"),
    (["--broken", "data", "--proof", "comms:77", "--flow", "full"], 3,
     "the flow full takes no such mark: it has a design step and no level above it in "
     "the tiers (track, fix, small, full); what is missing is --flow fix"),
])
def test_broken_without_a_proof_or_with_a_wrong_one_is_refused(project, capsys,
                                                               write_config, more, code,
                                                               words):
    write_config(GROUPED)
    argv = ["open", "proj-a/a-round", "--description", "a", *more]
    if "--flow" not in more:
        argv += ["--flow", "fix"]
    assert main([*argv, "--as", "lead"]) == code
    assert words in capsys.readouterr().err
    assert not (project.rounds / "a-round").exists()


@pytest.mark.parametrize(("more", "missing"), [
    ([], "--flow fix"), (["--flow", "full"], "--flow fix"),
    (["--flow", "fix", "--checklist", "public-surface"], "--checklist none"),
    (["--flow", "fix"], None),
], ids=["no flow", "a flow with no mark", "marks that step up", "no marks said"])
def test_a_broken_opening_that_lacks_an_option_is_given_the_whole_command(
        project, capsys, write_config, more, missing):
    write_config('[defaults]\nflow = "full"\n' + GROUPED + CHECKLIST)
    name = "proj-a/a-round"
    opens = ["open", name, "--description", "TEXT"]

    assert main([*opens, "--broken", "use", "--proof", "comms:77", *more,
                 "--as", "lead"]) == 3

    said = capsys.readouterr().err
    whole = f"moxi rounds open {name} --description TEXT --flow fix --broken use --proof PTR " \
            "--checklist none"
    assert whole in said
    assert "without --broken" not in said and "leave" not in said
    if missing is not None:
        assert f"what is missing is {missing}" in said
    assert not (project.rounds / "a-round").exists()
    # The command it gives opens the round.
    argv = whole.replace("PTR", "comms:77").split()[2:]
    assert main([*argv, "--as", "lead"]) == 0


def test_the_missing_flow_is_one_the_config_has_without_a_design(project, capsys,
                                                                 write_config):
    finish = '{ step = "finish", by = "builder" }'
    write_config('[flows.fix]\nsteps = [ { step = "design", by = "lead" }, '
                 f'{{ step = "build", by = "builder" }}, {finish} ]\n[flows.quick]\n'
                 f'steps = [ {{ step = "build", by = "builder" }}, {finish} ]\n')
    assert main(["open", "proj-a/a-round", "--description", "a", "--flow", "full",
                 "--broken", "use", "--proof", "comms:77", "--as", "lead"]) == 3
    assert "what is missing is --flow quick" in capsys.readouterr().err


def test_the_help_says_broken_never_speaks_for_what_may_break_later(capsys):
    assert main(["open", "--help"]) == 0
    assert "never speaks for something that may break later" in " ".join(
        capsys.readouterr().out.split())


@pytest.mark.parametrize("how", ["no comms", "no lead", "raises"])
def test_a_broken_opening_nobody_is_told_of_stands_and_says_so(project, capsys,
                                                              monkeypatch, how):
    from moxi import cli

    comms = FakeComms(raises=how == "raises")
    monkeypatch.setattr(telling, "comms_api", lambda: None if how == "no comms" else comms)
    if how == "no lead":
        assert cli.main(["projects", "set", PROJ, "--no-lead"]) == 0
    capsys.readouterr()

    assert main(["open", "proj-a/a-round", "--description", "a", "--flow", "fix",
                 "--broken", "use", "--proof", "comms:8", "--as", "lead"]) == 0

    said = capsys.readouterr().out
    why = {"no comms": "comms is not installed", "no lead": "the project has no lead",
           "raises": "the send failed: the placeholder line is down"}[how]
    assert f"nobody was told: {why}\n" in said
    assert round_events(project.rounds, "a-round")[0]["broken"] == "use"


def test_asked_opens_records_shows_lists_commissions_and_tells_the_lead(
        project, capsys, write_config, monkeypatch):
    write_config(GROUPED)
    comms = FakeComms()
    monkeypatch.setattr(telling, "comms_api", lambda: comms)
    name = "proj-a/a-round"

    assert main(["open", name, "--description", "a placeholder round", "--flow", "fix",
                 "--asked", "comms:91", "--as", "lead"]) == 0

    said = capsys.readouterr().out
    assert "asked for now, record comms:91\nthe project's lead was told\n" in said
    [event] = round_events(project.rounds, "a-round")
    assert (event["asked"], event["small_fixes"]) == ("comms:91", [PROJ])
    assert "broken" not in event and "proof" not in event
    assert main(["show", name]) == 0
    assert "asked for now, record comms:91\n" in capsys.readouterr().out
    assert main(["show", name, "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert (shown["asked"], shown["broken"]) == ("comms:91", None)
    assert main(["list", PROJ]) == 0
    assert "asked for now, record comms:91" in capsys.readouterr().out
    assert main(["list", PROJ, "--json"]) == 0
    [row] = json.loads(capsys.readouterr().out)["rounds"]
    assert (row["asked"], row["broken"]) == ("comms:91", None)
    assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ, "--branch", "work", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 0
    [key] = comms.told
    assert key == ("broken", name) and comms.told[key].to == [LEAD]
    assert "asked for now, record comms:91" in comms.told[key].text
    assert f"moxi rounds show {name}" in comms.told[key].text


@pytest.mark.parametrize(("more", "code", "words"), [
    (["--asked", "comms:91", "--broken", "use", "--proof", "comms:77"], 2,
     "--broken and --asked don't go together"),
    (["--asked", "a hunch"], 3, "'a hunch' is not a pointer to where the operator said it"),
    (["--asked", "comms:91", "--flow", "small"], 3,
     "--asked is for a round whose flow has no design step, and the flow small has one; "
     "what is missing is --flow fix"),
], ids=["with broken", "no known shape", "a flow with a design"])
def test_asked_with_broken_a_design_step_or_a_wrong_pointer_is_refused(
        project, capsys, write_config, more, code, words):
    write_config(GROUPED)
    argv = ["open", "proj-a/a-round", "--description", "a", *more]
    if "--flow" not in more:
        argv += ["--flow", "fix"]
    assert main([*argv, "--as", "lead"]) == code
    said = capsys.readouterr().err
    assert words in said
    if code == 3:
        assert "moxi rounds open proj-a/a-round --description TEXT --flow fix --asked PTR" \
            in said
    assert not (project.rounds / "a-round").exists()


def test_on_a_flow_with_a_design_step_asked_is_refused_and_broken_taken(
        project, capsys, write_config):
    write_config(GROUPED)
    assert main(["open", "proj-a/a-round", "--description", "a", "--flow", "small",
                 "--asked", "comms:91", "--as", "lead"]) == 3
    assert "--asked is for a round whose flow has no design step, and the flow small " \
           "has one; what is missing is --flow fix" in capsys.readouterr().err
    assert main(["open", "proj-a/a-round", "--description", "a", "--flow", "small",
                 "--broken", "use", "--proof", "comms:77", "--as", "lead"]) == 0


def test_an_asked_opening_that_lacks_checklist_none_is_given_the_whole_command(
        project, capsys, write_config):
    write_config('[defaults]\nflow = "small"\n' + GROUPED + CHECKLIST)
    name = "proj-a/a-round"

    assert main(["open", name, "--description", "TEXT", "--asked", "comms:91",
                 "--as", "lead"]) == 3

    whole = f"moxi rounds open {name} --description TEXT --flow fix --asked PTR " \
            "--checklist none"
    assert whole in capsys.readouterr().err
    argv = whole.replace("PTR", "comms:91").split()[2:]
    assert main([*argv, "--as", "lead"]) == 0


def test_the_help_says_asked_is_for_what_the_person_asked_to_have_now(capsys):
    assert main(["open", "--help"]) == 0
    said = " ".join(capsys.readouterr().out.split())
    assert "It is for what the person asked to have now: an agent's own find goes on " \
           "the list, however small" in said


def test_an_older_log_without_asked_reads_as_before(project, capsys, write_config):
    write_config(GROUPED)
    older = project.rounds / "a-round"
    older.mkdir(parents=True)
    log.append(log.round_log(older), "round.opened",
               {"description": "a", "flow": "fix", "steps": [
                   {"step": "build", "by": "builder"},
                   {"step": "finish", "by": "builder"}], "small_fixes": [PROJ],
                "broken": "use", "proof": "comms:77"}, by="lead")
    name = "proj-a/a-round"

    assert main(["show", name, "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert (shown["asked"], shown["broken"]) == (None, {"broken": "use",
                                                        "proof": "comms:77"})
    assert main(["show", name]) == 0
    assert "asked for now" not in capsys.readouterr().out
    assert main(["list", PROJ, "--json"]) == 0
    [row] = json.loads(capsys.readouterr().out)["rounds"]
    assert (row["asked"], row["broken"]) == (None, {"broken": "use", "proof": "comms:77"})
    assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ, "--branch", "work", "--builder",
                 "coder", "--kind", "work", "--as", "lead"]) == 0


def test_an_index_row_made_before_asked_is_made_again(project, capsys, write_config,
                                                      monkeypatch):
    from moxi_rounds import index

    write_config(GROUPED)
    name = "proj-a/a-round"
    with monkeypatch.context() as older:
        # An older moxi made the round's row: it knew no `asked`.
        older.setattr(index, "DERIVED", index.DERIVED - 1)
        older.setattr(small_fixes, "asked_of", lambda state: None)
        assert main(["open", name, "--description", "a", "--flow", "fix", "--asked",
                     "comms:91", "--as", "lead"]) == 0
    capsys.readouterr()

    assert main(["list", PROJ, "--json"]) == 0
    [row] = json.loads(capsys.readouterr().out)["rounds"]
    assert (row["asked"], row["broken"]) == ("comms:91", None)


# -- the mark on every flow with a level above it ----------------------------------------

#: Tiers with a flow above `full`, so that `full` has a level above it.
ABOVE_FULL = ('tiers = ["track", "fix", "small", "full", "most"]\n[flows.most]\nsteps = [\n'
              + "".join(f'  {{ step = "{one}", by = "helper" }},\n' for one in (
                  "design", "verify-design", "build", "verify-build", "finish", "retro"))
              + "]\n")


@pytest.mark.parametrize("config", ["[projects.proj-a]\n", GROUPED],
                         ids=["any", "grouped"])
def test_broken_on_small_is_taken_shown_listed_and_tells_nobody(
        project, capsys, write_config, monkeypatch, config):
    write_config(config + CHECKLIST)
    comms = FakeComms()
    monkeypatch.setattr(telling, "comms_api", lambda: comms)
    name = "proj-a/a-round"

    assert main(["open", name, "--description", "a", "--flow", "small", "--broken",
                 "data", "--proof", "comms:77", "--as", "lead"]) == 0

    said = capsys.readouterr().out
    assert said.endswith("broken: data, proof comms:77\n")
    assert "told" not in said
    assert comms.calls == []
    assert main(["show", name, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["broken"] == {"broken": "data",
                                                              "proof": "comms:77"}
    assert main(["list", PROJ]) == 0
    assert "broken: data, proof comms:77" in capsys.readouterr().out


def test_broken_on_the_last_flow_of_the_tiers_is_refused_and_names_one_that_takes_it(
        project, capsys, write_config):
    write_config('tiers = ["track", "fix", "small"]\n')

    assert main(["open", "proj-a/a-round", "--description", "TEXT", "--flow", "small",
                 "--broken", "use", "--proof", "comms:77", "--as", "lead"]) == 3

    said = capsys.readouterr().err
    assert "the flow small takes no such mark: it has a design step and no level above " \
           "it in the tiers (track, fix, small); what is missing is --flow fix" in said
    whole = "moxi rounds open proj-a/a-round --description TEXT --flow fix --broken use " \
            "--proof PTR"
    assert whole in said
    assert main([*whole.replace("PTR", "comms:77").split()[2:], "--as", "lead"]) == 0


def test_broken_on_a_flow_the_tiers_do_not_list_is_refused(project, capsys,
                                                         write_config):
    write_config('[flows.own]\nsteps = [ { step = "design", by = "lead" }, '
                 '{ step = "build", by = "builder" }, { step = "finish", by = "builder" } ]\n')
    assert main(["open", "proj-a/a-round", "--description", "a", "--flow", "own",
                 "--broken", "use", "--proof", "comms:77", "--as", "lead"]) == 3
    assert "the flow own takes no such mark" in capsys.readouterr().err


def test_broken_on_full_is_taken_where_the_tiers_have_a_flow_above_it(
        project, capsys, write_config):
    write_config(ABOVE_FULL)
    assert main(["open", "proj-a/a-round", "--description", "a", "--flow", "full",
                 "--broken", "use", "--proof", "comms:77", "--as", "lead"]) == 0
    assert main(["open", "proj-a/b-round", "--description", "a", "--flow", "most",
                 "--broken", "use", "--proof", "comms:77", "--as", "lead"]) == 3
    assert "the flow most takes no such mark" in capsys.readouterr().err


def test_broken_with_marks_that_step_up_to_a_flow_with_a_level_above_is_taken(
        project, capsys, write_config, monkeypatch):
    write_config(ABOVE_FULL + "[projects.proj-a]\n" + CHECKLIST)
    comms = FakeComms()
    monkeypatch.setattr(telling, "comms_api", lambda: comms)

    assert main(["open", "proj-a/a-round", "--description", "a", "--flow", "fix",
                 "--checklist", "public-surface", "--broken", "use", "--proof",
                 "comms:77", "--as", "lead"]) == 0

    said = capsys.readouterr().out
    assert "stepped up to full" in said and said.endswith("broken: use, proof comms:77\n")
    assert comms.calls == []


def test_broken_with_marks_that_step_up_to_full_is_refused(project, capsys,
                                                         write_config):
    write_config("[projects.proj-a]\n" + CHECKLIST)

    assert main(["open", "proj-a/a-round", "--description", "TEXT", "--flow", "fix",
                 "--checklist", "public-surface", "--broken", "use", "--proof",
                 "comms:77", "--as", "lead"]) == 3

    said = capsys.readouterr().err
    assert "the items --checklist marks step this one up to the flow full, which takes " \
           "no such mark: it has a design step and no level above it" in said
    whole = "moxi rounds open proj-a/a-round --description TEXT --flow fix --broken use " \
            "--proof PTR --checklist none"
    assert whole in said
    assert not (project.rounds / "a-round").exists()
    assert main([*whole.replace("PTR", "comms:77").split()[2:], "--as", "lead"]) == 0


def test_a_refusal_on_a_flow_with_a_design_step_names_it_and_leaves_checklist_out(
        project, capsys, write_config):
    write_config("[projects.proj-a]\n" + CHECKLIST)

    assert main(["open", "proj-a/a-round", "--description", "TEXT", "--flow", "small",
                 "--broken", "use", "--proof", "a hunch", "--as", "lead"]) == 3

    said = capsys.readouterr().err
    whole = "moxi rounds open proj-a/a-round --description TEXT --flow small --broken " \
            "use --proof PTR"
    assert whole in said and "--checklist" not in said
    assert main([*whole.replace("PTR", "comms:77").split()[2:], "--as", "lead"]) == 0


def test_the_help_of_broken_no_longer_holds_it_to_grouped_projects(capsys):
    assert main(["open", "--help"]) == 0
    said = " ".join(capsys.readouterr().out.split())
    assert "for a round whose flow, once open, has a level above it in the tiers or no " \
           "design step" in said
    assert "for a flow with no design step (--flow fix) where the project keeps small " \
           "fixes on its list" not in said.split("--asked PTR")[0]


# -- marking an open round --------------------------------------------------------------

FIX_STEPS = [{"step": "build", "by": "builder"}, {"step": "finish", "by": "builder"}]


def opened_by_hand(project, slug, **fields):
    """A round of `proj-a` in the flow `fix`, its opening written straight to its log
    with `fields` beside the usual ones."""
    round_dir = project.rounds / slug
    round_dir.mkdir(parents=True)
    log.append(log.round_log(round_dir), "round.opened",
               {"description": "a", "flow": "fix", "steps": FIX_STEPS, **fields},
               by="lead")
    return f"{PROJ}/{slug}"


@pytest.mark.parametrize("flow", ["track", "fix", "small"])
def test_mark_broken_is_recorded_shown_and_listed_and_tells_nobody(
        project, capsys, monkeypatch, flow):
    comms = FakeComms()
    monkeypatch.setattr(telling, "comms_api", lambda: comms)
    name = "proj-a/a-round"
    assert main(["open", name, "--description", "a", "--flow", flow, "--as", "lead"]) == 0
    capsys.readouterr()

    assert main(["mark", name, "--broken", "landings", "--proof", "comms:77",
                 "--as", "lead"]) == 0

    assert capsys.readouterr().out == f"{name}   broken: landings, proof comms:77\n"
    [event] = round_events(project.rounds, "a-round", "round.broken")
    assert (event["broken"], event["proof"], event["actor"]) == ("landings", "comms:77",
                                                                 "lead")
    assert comms.calls == []
    assert main(["show", name]) == 0
    assert "broken: landings, proof comms:77\n" in capsys.readouterr().out
    assert main(["show", name, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["broken"] == {"broken": "landings",
                                                              "proof": "comms:77"}
    assert main(["list", PROJ]) == 0
    assert "broken: landings, proof comms:77" in capsys.readouterr().out
    assert main(["list", PROJ, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rounds"][0]["broken"] == {
        "broken": "landings", "proof": "comms:77"}


@pytest.mark.parametrize(("more", "code", "words"), [
    (["--broken", "use"], 2, "--broken and --proof go together"),
    (["--proof", "comms:77"], 2, "--proof goes with --broken"),
    (["--broken", "later", "--proof", "comms:77"], 2, "is none of use, data, landings"),
    (["--broken", "use", "--proof", "a hunch"], 3, "is not a pointer to what shows it "
                                                   "broken"),
], ids=["no proof", "no reason", "no such reason", "no pointer"])
def test_mark_broken_without_its_proof_or_with_a_wrong_one_is_refused(
        project, capsys, more, code, words):
    name = "proj-a/a-round"
    assert main(["open", name, "--description", "a", "--flow", "fix", "--as", "lead"]) == 0
    capsys.readouterr()

    assert main(["mark", name, *more, "--as", "lead"]) == code

    said = capsys.readouterr().err
    assert words in said
    assert round_events(project.rounds, "a-round", "round.broken") == []
    if code == 3:
        whole = f"moxi rounds mark {name} --broken use --proof PTR"
        assert whole in said
        assert main([*whole.replace("PTR", "comms:77").split()[2:], "--as", "lead"]) == 0


def test_mark_broken_on_a_flow_that_takes_no_mark_is_refused(project, capsys):
    name = "proj-a/a-round"
    assert main(["open", name, "--description", "a", "--flow", "full", "--as", "lead"]) == 0
    capsys.readouterr()

    assert main(["mark", name, "--broken", "use", "--proof", "comms:77",
                 "--as", "lead"]) == 3

    said = capsys.readouterr().err
    assert f"{name} follows the flow full, which takes no mark of a fix for something " \
           "broken: it has a design step and no level above it in the tiers (track, fix, " \
           "small, full)" in said
    assert f"moxi rounds show {name}" in said
    assert round_events(project.rounds, "a-round", "round.broken") == []


def test_mark_broken_reads_the_flow_the_round_follows_now(project, capsys):
    name = "proj-a/a-round"
    assert main(["open", name, "--description", "a", "--flow", "small", "--as", "lead"]) == 0
    assert main(["mark", name, "--flow", "full", "--as", "lead"]) == 0
    capsys.readouterr()

    assert main(["mark", name, "--broken", "use", "--proof", "comms:77",
                 "--as", "lead"]) == 3
    assert "follows the flow full, which takes no mark" in capsys.readouterr().err


def test_mark_broken_is_taken_on_full_where_the_tiers_have_a_flow_above_it(
        project, capsys, write_config):
    write_config(ABOVE_FULL)
    name = "proj-a/a-round"
    assert main(["open", name, "--description", "a", "--flow", "full", "--as", "lead"]) == 0
    assert main(["mark", name, "--broken", "use", "--proof", "comms:77",
                 "--as", "lead"]) == 0


@pytest.mark.parametrize(("fields", "words"), [
    ({"fix_group": ["fix-a"]}, "is a small-fix group's round"),
    ({"asked": "comms:91"}, "was opened with --asked"),
    ({"broken": "data", "proof": "comms:5"}, "was marked at its opening (broken: data, "
                                             "proof comms:5), and a round is marked once"),
], ids=["a group", "asked", "marked at the opening"])
def test_mark_broken_on_a_group_an_asked_or_a_marked_round_is_refused(
        project, capsys, fields, words):
    name = opened_by_hand(project, "a-round", **fields)

    assert main(["mark", name, "--broken", "use", "--proof", "comms:77",
                 "--as", "lead"]) == 3

    assert words in capsys.readouterr().err
    assert round_events(project.rounds, "a-round", "round.broken") == []


def test_mark_broken_twice_is_refused_and_the_first_mark_stands(project, capsys):
    name = "proj-a/a-round"
    assert main(["open", name, "--description", "a", "--flow", "fix", "--as", "lead"]) == 0
    assert main(["mark", name, "--broken", "use", "--proof", "comms:77",
                 "--as", "lead"]) == 0
    capsys.readouterr()

    assert main(["mark", name, "--broken", "data", "--proof", "comms:78",
                 "--as", "lead"]) == 3

    assert "was marked already (broken: use, proof comms:77), and a round is marked " \
           "once" in capsys.readouterr().err
    assert len(round_events(project.rounds, "a-round", "round.broken")) == 1


def test_mark_broken_on_a_closed_round_is_refused(project, capsys):
    name = opened_by_hand(project, "a-round")
    log.append(log.round_log(project.rounds / "a-round"), "round.closed", {}, by="lead")

    assert main(["mark", name, "--broken", "use", "--proof", "comms:77",
                 "--as", "lead"]) == 3

    assert "takes a mark of a fix for something broken no longer" in \
        capsys.readouterr().err
    assert round_events(project.rounds, "a-round", "round.broken") == []


def test_mark_broken_on_a_round_that_is_not_there_is_refused(project, capsys):
    assert main(["mark", "proj-a/no-round", "--broken", "use", "--proof", "comms:77",
                 "--as", "lead"]) == 3
    assert not (project.rounds / "no-round").exists()


def test_a_later_mark_lets_no_build_past_the_list(project, capsys, write_config):
    write_config(GROUPED)
    plain = opened_by_hand(project, "a-round", small_fixes=[PROJ])
    marked = opened_by_hand(project, "b-round", small_fixes=[PROJ])
    assert main(["mark", marked, "--broken", "use", "--proof", "comms:77",
                 "--as", "lead"]) == 0
    capsys.readouterr()

    refusals = []
    for name in (plain, marked):
        assert main(["commission", "--finished-line", "quiet", name, "--repo", PROJ,
                     "--branch", "work", "--builder", "coder", "--kind", "work",
                     "--as", "lead"]) == 3
        refusals.append(capsys.readouterr().err.replace(name, "NAME"))

    assert refusals[0] == refusals[1]
    assert "keeps small fixes on its list" in refusals[0]


def commissioned(name):
    return main(["commission", "--finished-line", "quiet", name, "--repo", PROJ,
                 "--branch", "work", "--builder", "coder", "--kind", "work",
                 "--as", "lead"])


def test_broken_on_small_ruled_to_fix_lets_no_build_past_the_list(
        project, capsys, write_config, monkeypatch):
    write_config(GROUPED)
    monkeypatch.setattr(telling, "comms_api", FakeComms)
    plain = "proj-a/a-round"
    marked = "proj-a/b-round"
    opening.open_round(plain, description="a", by="lead", flow="small")
    assert main(["open", marked, "--description", "a", "--flow", "small", "--broken",
                 "use", "--proof", "comms:77", "--as", "lead"]) == 0
    for name in (plain, marked):
        ruling.rule(name, item="flow:fix", record="comms:3", by="lead")
    capsys.readouterr()

    refusals = []
    for name in (plain, marked):
        assert commissioned(name) == 3
        refusals.append(capsys.readouterr().err.replace(name, "NAME"))

    assert refusals[0] == refusals[1]
    assert ADD in refusals[0]


def test_broken_whose_marks_stepped_it_up_ruled_back_to_fix_lets_no_build_past_the_list(
        project, capsys, write_config, monkeypatch):
    write_config(ABOVE_FULL + GROUPED + CHECKLIST)
    comms = FakeComms()
    monkeypatch.setattr(telling, "comms_api", lambda: comms)
    name = "proj-a/a-round"
    assert main(["open", name, "--description", "a", "--flow", "fix", "--checklist",
                 "public-surface", "--broken", "use", "--proof", "comms:77",
                 "--as", "lead"]) == 0
    assert comms.calls == []
    ruling.rule(name, item="flow:fix", record="comms:3", by="lead")
    capsys.readouterr()

    assert commissioned(name) == 3

    assert ADD in capsys.readouterr().err
    assert project.repo.git("branch", "--list", "work") == ""


def test_broken_on_fix_that_told_the_lead_is_let_past_the_list(
        project, capsys, write_config, monkeypatch):
    write_config(GROUPED)
    comms = FakeComms()
    monkeypatch.setattr(telling, "comms_api", lambda: comms)
    name = "proj-a/a-round"
    assert main(["open", name, "--description", "a", "--flow", "fix", "--broken", "use",
                 "--proof", "comms:77", "--as", "lead"]) == 0
    assert len(comms.calls) == 1
    capsys.readouterr()

    assert commissioned(name) == 0


def test_broken_on_an_opening_from_before_the_mark_on_a_design_flow_is_let_past(
        project, capsys, write_config):
    write_config(GROUPED)
    name = opened_by_hand(project, "a-round", small_fixes=[PROJ], broken="use",
                          proof="comms:77")

    assert commissioned(name) == 0


def test_the_help_of_mark_names_broken(capsys):
    assert main(["mark", "--help"]) == 0
    said = " ".join(capsys.readouterr().out.split())
    assert "mark the open round as a fix for something broken now" in said
    assert "it tells nobody and opens no way past the small fixes' list" in said


# -- by itself ---------------------------------------------------------------------------

def scan(comms, *, at=NOW):
    return notice_timer.scan(comms=comms, clock=lambda: small_fixes._seconds(at))


def test_the_pass_makes_a_due_group_once_and_tells_the_lead_once(project, write_config):
    write_config(GROUPED)
    three(project)
    comms = FakeComms()

    scan(comms)
    scan(comms)

    assert len(of_type(project.rounds, small_fixes.CLAIMED)) == 1
    assert len(round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")) == 1
    assert comms.calls == [("small-fixes", "proj-a/fixes-pkg-a-1")]
    told = comms.told[comms.calls[0]]
    assert told.to == [LEAD] and "fix-a, fix-b, fix-c" in told.text


def test_the_pass_waits_for_an_open_group_of_the_package_and_makes_one_after_it_landed(
        project, write_config):
    write_config(GROUPED)
    three(project)
    comms = FakeComms()
    scan(comms)
    adds(project, *((f"more-{n}", ("pkg-a",), (f"m{n}.py",)) for n in range(3)))

    scan(comms)
    assert len(of_type(project.rounds, small_fixes.CLAIMED)) == 1
    assert planned().held["more-0"] == "waits for the open group proj-a/fixes-pkg-a-1 of pkg-a"

    log.append(round_log(project.rounds, "fixes-pkg-a-1"), "finish.done",
               {"stage": "B1", "tip": "0" * 40}, by="coder")
    scan(comms)
    assert [one["round"] for one in of_type(project.rounds, small_fixes.CLAIMED)] == [
        "proj-a/fixes-pkg-a-1", "proj-a/fixes-pkg-a-2"]


@pytest.mark.parametrize("why", ["any", "on hold", "no lead", "unreadable"])
def test_the_pass_makes_no_group_where_it_should_not_and_the_others_still(
        project, write_config, why):
    from moxi import cli

    repo_b, rounds_b = other_project(project.tmp, project.repo)
    write_config(GROUPED + '[projects.proj-b]\nsmall_fixes = "grouped"\n'
                 if why != "any" else '[projects.proj-b]\nsmall_fixes = "grouped"\n')
    three(project)
    for n in range(3):
        add(f"b-{n}", "pkg-a", files=(f"b{n}.py",), project=OTHER)
    if why == "on hold":
        assert main(["mark", PROJ, "--park", "--record", "comms:6", "--as", "lead"]) == 0
    if why == "no lead":
        assert cli.main(["projects", "set", PROJ, "--no-lead"]) == 0
    if why == "unreadable":
        with log.project_log(project.rounds).open("ab") as fh:
            fh.write(b"not a line of a log\n")
    comms = FakeComms()

    scan(comms)

    assert not (project.rounds / "fixes-pkg-a-1").exists()
    assert [one["round"] for one in of_type(rounds_b, small_fixes.CLAIMED)] == [
        "proj-b/fixes-pkg-a-1"]
    assert comms.calls == [("small-fixes", "proj-b/fixes-pkg-a-1")]


def test_a_package_of_another_project_is_untouched(project, write_config):
    repo_b, rounds_b = other_project(project.tmp, project.repo)
    write_config(GROUPED)
    three(project)
    for n in range(3):
        add(f"b-{n}", "pkg-a", files=(f"b{n}.py",), project=OTHER)

    scan(FakeComms())

    assert len(of_type(project.rounds, small_fixes.CLAIMED)) == 1
    assert of_type(rounds_b, small_fixes.CLAIMED) == []
    assert {one.state for one in small_fixes.read(OTHER)[1].fixes} == {"waiting"}


def test_a_failure_in_the_pass_stops_neither_the_self_start_nor_the_stalls(
        project, write_config, monkeypatch):
    write_config(GROUPED)
    ran = []
    monkeypatch.setattr(small_fixes, "pass_due",
                        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("placeholder")))
    monkeypatch.setattr(starting, "start_ready", lambda **kwargs: ran.append("start"))
    real = notice_timer._tell_free
    monkeypatch.setattr(notice_timer, "_tell_free",
                        lambda *args, **kwargs: ran.append("stalls") or real(*args, **kwargs))

    scan(FakeComms())

    assert ran == ["start", "stalls"]


def test_the_pass_works_with_tell_stalls_false(project, write_config):
    write_config(GROUPED + "[notices]\ntell_stalls = false\n")
    three(project)
    comms = FakeComms()

    scan(comms)

    assert len(of_type(project.rounds, small_fixes.CLAIMED)) == 1
    assert comms.calls == [("small-fixes", "proj-a/fixes-pkg-a-1")]


def test_a_refusal_in_the_pass_is_told_once_and_the_group_finished_later(
        project, write_config):
    write_config(GROUPED)
    three(project)
    project.repo.git("switch", "-q", "--detach", "main")
    comms = FakeComms()

    scan(comms)
    scan(comms)

    [key] = comms.told
    assert key[:3] == ("small-fixes", "proj-a/fixes-pkg-a-1", "refused")
    assert "the commission was refused" in comms.told[key].text
    project.repo.git("switch", "-q", "main")
    scan(comms)
    assert comms.calls[-1] == ("small-fixes", "proj-a/fixes-pkg-a-1")
    assert len(round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")) == 1


def test_a_message_that_failed_is_tried_again_at_the_next_pass(project, write_config):
    write_config(GROUPED)
    three(project)
    comms = FakeComms(raises=True)

    scan(comms)
    assert len(round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")) == 1
    assert comms.told == {}
    comms.raises = False
    scan(comms)
    scan(comms)

    assert comms.calls == [("small-fixes", "proj-a/fixes-pkg-a-1")]
    told = comms.told[comms.calls[0]]
    assert told.to == [LEAD] and "fix-a, fix-b, fix-c" in told.text
    # What comms took and could not send, it is asked to try again.
    assert {("rounds", ("small-fixes",)), ("rounds", ("broken",))} <= set(comms.retried)


def test_a_pass_that_ended_before_its_message_leaves_it_to_the_next(project, write_config,
                                                                    monkeypatch):
    write_config(GROUPED)
    three(project)
    comms = FakeComms()
    kill_once(monkeypatch, small_fixes, "tell")
    with pytest.raises(Killed):
        scan(comms)
    assert len(round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")) == 1

    scan(comms)

    assert comms.calls == [("small-fixes", "proj-a/fixes-pkg-a-1")]


def test_a_group_made_by_hand_is_told_by_no_pass(project, capsys, write_config):
    write_config(GROUPED)
    three(project)
    opened_group(project, capsys)
    comms = FakeComms()

    scan(comms)

    assert comms.calls == []


# -- with the pass off -------------------------------------------------------------------

DUE = ("proj-a: 1 group of small fixes is due (fix-a, fix-b, fix-c of pkg-a), and with "
       "notices.timer off nothing makes it by itself; make it with: moxi rounds fix group "
       "proj-a --open")


def due_rows():
    from moxi_rounds import doctor

    return list(doctor._small_fixes())


def test_with_the_timer_off_the_list_and_the_doctor_name_a_due_group(project, capsys,
                                                                     write_config):
    write_config(GROUPED)
    three(project)
    before = log.project_log(project.rounds).read_bytes()
    capsys.readouterr()

    assert main(["list"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == DUE
    assert main(["list", PROJ]) == 0
    assert capsys.readouterr().out == f"no round of {PROJ} is open\n{DUE}\n"
    [row] = due_rows()
    assert (row.name, row.state) == ("small fixes proj-a", "warn")
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Small fixes are due for grouping and the notice timer is off",
        "Open the groups of small fixes that are due for this project",
        "moxi rounds fix group proj-a --open")
    assert log.project_log(project.rounds).read_bytes() == before

    # The command makes it, and nothing is said after that.
    opened_group(project, capsys)
    assert main(["list", PROJ]) == 0
    assert "is due" not in capsys.readouterr().out
    assert due_rows() == []


@pytest.mark.parametrize("why", ["timer on", "any", "on hold", "not due", "json", "closed",
                                 "another project"])
def test_no_due_group_is_named_where_one_would_be_made_or_none_is_due(
        project, capsys, write_config, why):
    other_project(project.tmp, project.repo)
    write_config({"timer on": GROUPED + "[notices]\ntimer = true\n", "any": ""}.get(
        why, GROUPED))
    if why == "not due":
        adds(project, ("fix-a", ("pkg-a",), ("src/a.py",)))
    else:
        three(project)
    if why == "on hold":
        assert main(["mark", PROJ, "--park", "--record", "comms:6", "--as", "lead"]) == 0
    capsys.readouterr()

    argv = {"json": ["list", "--json"], "closed": ["list", "--closed"],
            "another project": ["list", OTHER]}.get(why, ["list"])
    assert main(argv) == 0

    assert "small fixes" not in capsys.readouterr().out
    if why in ("timer on", "any", "on hold", "not due"):
        assert due_rows() == []


@pytest.mark.parametrize("lock", ["held", "bypassed"])
def test_two_passes_at_once_make_one_group_one_round_one_build_and_one_tell(
        project, write_config, monkeypatch, lock):
    write_config(GROUPED)
    three(project)
    comms = FakeComms()
    meet = threading.Barrier(2, timeout=60)
    if lock == "bypassed":
        # Both reach the claim: only the claim's gate keeps the second out.
        from contextlib import contextmanager

        @contextmanager
        def open_door(project, *, wait_s, env=None):
            yield True

        monkeypatch.setattr(small_fixes, "_making", open_door)
        real = small_fixes._claim

        def claim(*args, **kwargs):
            meet.wait()
            return real(*args, **kwargs)

        monkeypatch.setattr(small_fixes, "_claim", claim)
    failed = []

    def one_pass():
        try:
            if lock == "held":
                meet.wait()
            small_fixes.pass_due(comms=comms, now=NOW)
        except BaseException as exc:  # noqa: BLE001 -- the test reports it
            failed.append(exc)

    threads = [threading.Thread(target=one_pass) for _ in range(2)]
    for one in threads:
        one.start()
    for one in threads:
        one.join(120)

    assert failed == []
    assert len(of_type(project.rounds, small_fixes.CLAIMED)) == 1
    assert [path.name for path in project.rounds.iterdir() if path.is_dir()] == [
        "fixes-pkg-a-1"]
    assert len(round_events(project.rounds, "fixes-pkg-a-1", "build.commissioned")) == 1
    assert comms.calls == [("small-fixes", "proj-a/fixes-pkg-a-1")]


# -- older logs --------------------------------------------------------------------------

def test_logs_with_no_new_event_or_field_fold_and_list_as_before(project, capsys):
    opening.open_round("proj-a/a-round", description="a", by="lead", flow="fix")
    log.append(log.project_log(project.rounds), "hold.marked",
               {"state": "held", "record": "comms:1"}, by="lead")

    assert small_fixes.read(PROJ)[1].fixes == ()
    assert small_fixes.broken_of(states.fold(round_events(project.rounds, "a-round"))) \
        is None
    capsys.readouterr()
    assert main(["list", PROJ, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rounds"][0]["broken"] is None
    assert main(["fix", "list", PROJ]) == 0
    assert capsys.readouterr().out == (f"no small fix of {PROJ} waits or is in a group\n"
                                       "fixed: 0   taken off: 0\n")
