"""`moxi-dev shots`: which pages a change names, how each package's render tests run, and
the index it writes. A small workspace in git stands in for a checkout, and a stand-in
for pytest writes what `ui_render` writes: a page's record and its PNG."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from moxi_dev import check, gitcalls, shots

#: Each package: its module's band place, and the pages its render tests shoot (None for
#: a package with no render test).
PACKAGES = {
    "ui": (("setup", 0), None),
    "cache": (("daily", 50), ["cache"]),
    "rounds": (("daily", 45), ["rounds", "rounds:alpha/ranking"]),
    "repo": (("setup", 20), ["repo"]),
    "usage": (("daily", 30), ["usage"]),
    "projects": (("daily", 60), None),
}


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def commit(root: Path, *rels: str) -> str:
    for rel in rels:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{rel}\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "change")
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "r"
    members = [*PACKAGES, "moxi-dev"]
    (root / "packages").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        "[tool.uv.workspace]\nmembers = ["
        + ", ".join(f'"packages/{name}"' for name in members) + "]\n")
    for name, ((group, order), pages) in PACKAGES.items():
        package_dir = root / "packages" / name
        source_dir = package_dir / "src" / f"moxi_{name}"
        source_dir.mkdir(parents=True)
        (package_dir / "pyproject.toml").write_text(
            f'[project]\nname = "moxi-{name}"\n\n'
            f'[project.entry-points."moxi.modules"]\n{name} = "moxi_{name}.module"\n')
        (source_dir / "module.py").write_text(
            f'COMPONENTS = [{{"name": "page", "group": "{group}", "order": {order}}}]\n')
        (package_dir / "tests").mkdir()
        mark = "@pytest.mark.render\n" if pages else ""
        (package_dir / "tests" / "test_page.py").write_text(f"{mark}def test_page(): pass\n")
    (root / "packages" / "moxi-dev").mkdir()
    (root / "packages" / "moxi-dev" / "pyproject.toml").write_text(
        '[project]\nname = "moxi-dev"\n')
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "maintenance.auto", "false")
    git(root, "config", "gc.auto", "0")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    return root


def stem(page: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", page)


class Pytest:
    """A stand-in for each run's pytest: what `ui_render` writes for each page the
    package's render tests shoot, or the empty-shell test the pages asked for."""

    def __init__(self, *, codes=None, pages=None):
        self.calls = []
        self.codes = codes or {}
        self.pages = pages or {}

    def __call__(self, cmd, cwd, env):
        args = dict(arg.split("=", 1) for arg in cmd if arg.startswith("--ui-shot"))
        asked = [page for page in args.get("--ui-shot-pages", "").split(",") if page]
        empty = str(shots.EMPTY_PAGE_TEST) in cmd
        tests = [arg for arg in cmd if "::" in arg]
        self.calls.append({"package": Path(cwd).name, "pages": asked, "empty": empty,
                           "widths": args["--ui-shot-widths"],
                           "dark": args["--ui-shot-dark-widths"], "tests": tests})
        code = self.codes.get(Path(cwd).name, 0)
        if code == 2:
            return 2, "ERROR collecting\nboom"
        pages = asked if empty or tests else self.pages.get(
            Path(cwd).name, PACKAGES[Path(cwd).name][1] or [])
        shots_dir = Path(args["--ui-shots"])
        shots_dir.mkdir(parents=True, exist_ok=True)
        for page in pages:
            if asked and page not in asked:
                continue
            module, _, route = page.partition(":")
            files = [f"{stem(page)}-390-shown.png"]
            (shots_dir / files[0]).write_bytes(b"\x89PNG " + page.encode())
            (shots_dir / f"{stem(page)}.json").write_text(json.dumps({
                "page": page, "stem": stem(page), "module": module, "route": route,
                "data": "fixture", "test": (tests or ["tests/test_page.py::test_page"])[0],
                "shots": [{"width": 390, "band": "shown",
                                              "theme": "light", "files": files,
                                              "cut": False}],
                "clipped": []}))
        return code, "1 passed"


class SkipsTests(Pytest):
    """A stand-in whose run of a test named by its node id skips it, shooting nothing."""

    def __call__(self, cmd, cwd, env):
        if any("::" in arg for arg in cmd):
            self.calls.append({"package": Path(cwd).name})
            return 0, "1 skipped"
        return super().__call__(cmd, cwd, env)


def take(repo, since, pytest_run, *, out_dir=None, **request):
    out_dir = repo.parent / "set" if out_dir is None else out_dir
    request = shots.Request(since=since, head=git(repo, "rev-parse", "HEAD"), **request)
    taken = shots.take(repo, out_dir, request, python=Path("python"), env={},
                       run=pytest_run, say=lambda line: None)
    return taken, out_dir


def test_only_a_modules_web_code_and_page_files_are_its_page_code():
    assert shots.is_page_path("packages/rounds/web/src/page.ts")
    assert shots.is_page_path("packages/rounds/src/moxi_rounds/web/page.js")
    assert shots.is_page_path("packages/rounds/src/moxi_rounds/page.py")
    assert shots.is_page_path("packages/rounds/src/moxi_rounds/pagehandlers.py")
    assert not shots.is_page_path("packages/rounds/src/moxi_rounds/cli.py")
    assert not shots.is_page_path("packages/rounds/src/moxi_rounds/web")
    assert not shots.is_page_path("packages/rounds/tests/test_page.py")
    assert not shots.is_page_path("README.md")


def test_a_changed_test_file_is_page_code_only_while_it_holds_a_render_mark(repo):
    tests_dir = repo / "packages" / "rounds" / "tests"
    (tests_dir / "helper.py").write_text("@pytest.mark.render\ndef shoot(): pass\n")
    (tests_dir / "test_plain.py").write_text("def test_plain(): pass\n")
    (tests_dir / "notes.txt").write_text("@pytest.mark.render\n")
    assert shots.is_render_test_path(repo, "packages/rounds/tests/test_page.py")
    assert shots.is_render_test_path(repo, "packages/rounds/tests/helper.py")
    assert not shots.is_render_test_path(repo, "packages/rounds/tests/test_plain.py")
    assert not shots.is_render_test_path(repo, "packages/rounds/tests/notes.txt")
    assert not shots.is_render_test_path(repo, "packages/rounds/tests/test_gone.py")
    assert not shots.is_render_test_path(repo, "packages/rounds/src/moxi_rounds/x.py")
    assert not shots.is_render_test_path(repo, "README.md")


def test_a_changed_render_test_shoots_its_packages_pages_as_a_changed_page_does(repo):
    base = git(repo, "rev-parse", "HEAD")
    rel = "packages/rounds/tests/test_page.py"
    (repo / rel).write_text("@pytest.mark.render\ndef test_page(): assert True\n")
    (repo / "packages/cache/tests/test_page.py").unlink()
    commit(repo, "packages/repo/tests/test_cli.py")
    run = Pytest()
    taken, _ = take(repo, base, run)
    assert [call["package"] for call in run.calls] == ["rounds"]
    assert run.calls[0]["pages"] == []
    assert {page: one["why"] for page, one in taken.pages.items()} == {
        "rounds": "changed", "rounds:alpha/ranking": "changed"}


def test_a_changed_render_test_of_ui_shoots_ui_and_takes_no_sample(repo):
    base = git(repo, "rev-parse", "HEAD")
    rel = "packages/ui/tests/test_browser_rail.py"
    (repo / rel).write_text("@pytest.mark.render\ndef test_rail(): pass\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "rail")
    run = Pytest(pages={"ui": ["ui"]})
    taken, _ = take(repo, base, run)
    assert [call["package"] for call in run.calls] == ["ui"]
    assert {page: one["why"] for page, one in taken.pages.items()} == {"ui": "changed"}


def test_a_modules_place_in_the_band_is_read_from_its_announcement(repo):
    modules = {module.name: module for module in
               shots.modules_of(check.load_workspace(repo))}
    assert (modules["rounds"].group, modules["rounds"].order) == ("daily", 45)
    assert modules["rounds"].has_render_test and not modules["projects"].has_render_test
    order = [module.name for module in sorted(modules.values(), key=shots.Module.band_key)]
    assert order == ["usage", "rounds", "cache", "projects", "ui", "repo"]


def test_a_changed_page_shoots_every_page_of_its_packages_render_tests(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "packages/rounds/web/src/board.ts", "packages/cache/src/moxi_cache/cli.py")
    run = Pytest()
    taken, out_dir = take(repo, base, run, widths=(390, 1280), dark_widths=())
    assert [call["package"] for call in run.calls] == ["rounds"]
    assert run.calls[0]["pages"] == [] and run.calls[0]["widths"] == "390,1280"
    assert run.calls[0]["dark"] == ""
    assert {page: one["why"] for page, one in taken.pages.items()} == {
        "rounds": "changed", "rounds:alpha/ranking": "changed"}
    assert sorted(path.name for path in out_dir.iterdir()) == [
        "rounds-390-shown.png", "rounds_alpha_ranking-390-shown.png"]


def test_a_change_to_no_page_shoots_nothing(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "packages/rounds/src/moxi_rounds/cli.py")
    run = Pytest()
    taken, _ = take(repo, base, run)
    assert run.calls == [] and taken.pages == {} and taken.failed is None


def test_a_changed_module_with_no_render_test_is_shot_on_an_empty_shell(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "packages/projects/src/moxi_projects/page.py")
    run = Pytest()
    taken, _ = take(repo, base, run)
    assert [(call["package"], call["empty"]) for call in run.calls] == [
        ("projects", False), ("moxi-dev", True)]
    assert run.calls[1]["pages"] == ["projects"]
    assert taken.pages["projects"]["data"] == "empty"
    assert taken.pages["projects"]["why"] == "changed"


def test_a_shared_kit_change_samples_other_modules_in_band_order_up_to_the_cap(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "packages/ui/web/src/kit.ts", "packages/cache/web/src/page.ts")
    run = Pytest()
    taken, _ = take(repo, base, run, max_pages=2)
    # cache changed, so it is shot whole and left out of the sample; usage then rounds
    # fill it, and rounds' second page and repo go over the cap.
    assert [call["package"] for call in run.calls] == ["cache", "usage", "rounds"]
    assert {page: one["why"] for page, one in taken.pages.items()} == {
        "cache": "changed", "usage": "shared", "rounds": "shared"}
    assert taken.left_out == [{"page": "rounds:alpha/ranking", "why": "over the sample cap"},
                              {"page": "repo", "why": "over the sample cap"}]
    assert not (repo.parent / "set" / "rounds_alpha_ranking-390-shown.png").exists()


def build_and_target(repo):
    """A build branched at the start that changes rounds' page, and a target that changes
    cache's page and the shared kit since: the build's base."""
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "build")
    commit(repo, "packages/rounds/web/src/board.ts")
    git(repo, "checkout", "-q", "main")
    commit(repo, "packages/cache/web/src/page.ts", "packages/ui/web/src/kit.ts")
    git(repo, "checkout", "-q", "build")
    return base


def test_a_merge_of_the_target_brings_in_none_of_the_targets_own_changes(repo):
    base = build_and_target(repo)
    git(repo, "merge", "-q", "--no-edit", "main")
    assert shots.changed_since(repo, base) == ["packages/rounds/web/src/board.ts"]
    run = Pytest()
    taken, _ = take(repo, base, run)
    assert [call["package"] for call in run.calls] == ["rounds"]
    assert {page: one["why"] for page, one in taken.pages.items()} == {
        "rounds": "changed", "rounds:alpha/ranking": "changed"}


def test_a_merge_that_resolves_a_conflict_in_a_page_file_shoots_it(repo):
    base = build_and_target(repo)
    page = repo / "packages/cache/web/src/page.ts"
    page.parent.mkdir(parents=True)
    page.write_text("the build's own\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "cache")
    assert subprocess.run(["git", "merge", "-q", "main"], cwd=repo,
                          capture_output=True).returncode != 0
    page.write_text("both, resolved\n")
    git(repo, "commit", "-q", "-am", "merge main")
    assert shots.changed_since(repo, base) == ["packages/cache/web/src/page.ts",
                                               "packages/rounds/web/src/board.ts"]
    run = Pytest()
    taken, _ = take(repo, base, run)
    assert sorted(call["package"] for call in run.calls) == ["cache", "rounds"]
    assert set(taken.pages) == {"rounds", "rounds:alpha/ranking", "cache"}


def test_a_since_that_is_no_ancestor_of_head_reads_every_path_between_them(repo):
    build_and_target(repo)
    main = git(repo, "rev-parse", "main")
    assert shots.changed_since(repo, main) == ["packages/cache/web/src/page.ts",
                                               "packages/rounds/web/src/board.ts",
                                               "packages/ui/web/src/kit.ts"]


def test_named_pages_are_shot_by_their_packages_tests_or_listed_missing(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "packages/cache/src/moxi_cache/cli.py")
    run = Pytest()
    taken, _ = take(repo, base, run, pages=(
        "rounds:alpha/ranking", "rounds:gone", "nosuch", "projects"))
    assert [(call["package"], call["pages"]) for call in run.calls] == [
        ("rounds", ["rounds:alpha/ranking", "rounds:gone"]), ("projects", ["projects"])]
    assert {page: one["why"] for page, one in taken.pages.items()} == {
        "rounds:alpha/ranking": "named"}
    assert taken.missing == [
        {"page": "nosuch", "why": "no such module"},
        {"page": "rounds:gone", "why": "no render test of its module shoots it"},
        {"page": "projects", "why": "no render test of its module shoots it"}]


def test_a_run_that_fails_before_any_shot_takes_no_set(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "packages/rounds/web/src/board.ts")
    taken, out_dir = take(repo, base, Pytest(codes={"rounds": 2}))
    assert taken.failed.startswith("rounds's render tests failed before any shot (exit 2)")
    assert "boom" in taken.failed
    assert [path for path in taken.work_dirs if path.exists()] == []


def test_a_run_that_fails_after_its_shots_keeps_them(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "packages/rounds/web/src/board.ts")
    taken, _ = take(repo, base, Pytest(codes={"rounds": 1}))
    assert taken.failed is None and len(taken.pages) == 2
    assert taken.runs == [{"package": "rounds", "exit_code": 1, "pages": 2}]


def test_the_verb_writes_the_index_the_render_verb_reads(repo, monkeypatch, capsys):
    base = git(repo, "rev-parse", "HEAD")
    head = commit(repo, "packages/rounds/src/moxi_rounds/page.py")
    monkeypatch.setattr(check, "sync_suite_env", lambda root, env, run: (repo / "venv", {}))
    monkeypatch.setattr(shots, "_run", Pytest())
    out_dir = repo.parent / "set"
    assert shots.main(["--root", str(repo), "--since", base, "--out", str(out_dir),
                       "--round", "moxi/judge", "--stage", "B2", "--at", "base",
                       "--widths", "390", "--dark-widths", "", "--pages", "nosuch"]) == 0
    index = json.loads((out_dir / "index.json").read_text())
    assert {key: index[key] for key in ("version", "round", "stage", "head", "since", "at",
                                        "widths", "dark_widths")} == {
        "version": 1, "round": "moxi/judge", "stage": "B2", "head": head, "since": base,
        "at": "base", "widths": [390], "dark_widths": []}
    assert [page["page"] for page in index["pages"]] == ["rounds", "rounds:alpha/ranking"]
    assert index["missing"] == [{"page": "nosuch", "why": "no such module"}]
    assert sorted(path.name for path in out_dir.iterdir()) == [
        "index.json", "rounds-390-shown.png", "rounds_alpha_ranking-390-shown.png"]
    assert str(out_dir / "index.json") in capsys.readouterr().out


def test_the_verb_writes_no_index_when_it_takes_no_set(repo, monkeypatch, capsys):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "packages/rounds/web/src/board.ts")
    monkeypatch.setattr(check, "sync_suite_env", lambda root, env, run: (repo / "venv", {}))
    monkeypatch.setattr(shots, "_run", Pytest(codes={"rounds": 2}))
    out_dir = repo.parent / "set"
    assert shots.main(["--root", str(repo), "--since", base, "--out", str(out_dir)]) == 1
    assert not (out_dir / "index.json").exists()
    assert "boom" in capsys.readouterr().err


def test_a_since_git_cannot_read_stops_the_verb(repo, monkeypatch, capsys):
    monkeypatch.setattr(check, "sync_suite_env", lambda root, env, run: (repo / "venv", {}))
    assert shots.main(["--root", str(repo), "--since", "nosuch", "--out",
                       str(repo.parent / "set")]) == 2
    assert "git diff nosuch HEAD" in capsys.readouterr().err


def test_a_git_that_gives_no_answer_or_is_not_there_is_said(repo, monkeypatch, tmp_path):
    with monkeypatch.context() as patch:
        patch.setattr(gitcalls, "TIMEOUT_S", 0)
        with pytest.raises(shots.ShotsError,
                           match="^git diff main HEAD: git gave no answer in 0 seconds$"):
            shots.changed_since(repo, "main")
        with pytest.raises(shots.ShotsError, match="^git rev-parse HEAD in .*: git gave no"):
            shots.head_of(repo)
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    for read in (shots.head_of, lambda root: shots.changed_since(root, "main")):
        with pytest.raises(shots.ShotsError, match=r"^could not run git \(.*'git'\)$"):
            read(repo)


def test_a_shared_kit_sample_drops_pages_of_undeclared_modules(repo):
    (repo / "packages" / "ui" / "tests" / "test_page.py").write_text(
        "@pytest.mark.render\ndef test_page(): pass\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "ui render test")
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "packages/ui/web/src/kit.ts")
    run = Pytest(codes={"ui": 1}, pages={
        "ui": ["fixture"],
        "rounds": ["rounds", "fixture:kit", "rounds:alpha/ranking"],
    })
    taken, out_dir = take(repo, base, run, max_pages=5)
    assert taken.failed is None
    assert {page: one["why"] for page, one in taken.pages.items()} == {
        "usage": "shared", "rounds": "shared", "rounds:alpha/ranking": "shared",
        "cache": "shared", "repo": "shared"}
    assert taken.left_out == []
    assert not any(path.name.startswith("fixture") for path in out_dir.iterdir())
    assert {"package": "ui", "exit_code": 1, "pages": 0} in taken.runs
    assert {"package": "rounds", "exit_code": 0, "pages": 2} in taken.runs

    # Over-cap pages of an undeclared module do not enter left_out either.
    over_run = Pytest(pages={"rounds": ["rounds", "rounds:alpha/ranking", "zzz_fixture"]})
    over, _ = take(repo, base, over_run, max_pages=2)
    assert over.failed is None
    assert list(over.pages) == ["usage", "rounds"]
    assert all(one["page"] != "zzz_fixture" for one in over.left_out)


def test_a_changed_module_whose_tests_shoot_only_undeclared_pages_falls_back_to_empty(repo):
    (repo / "packages" / "ui" / "tests" / "test_page.py").write_text(
        "@pytest.mark.render\ndef test_page(): pass\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "ui render test")
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "packages/ui/src/moxi_ui/page.py")
    run = Pytest(codes={"ui": 1}, pages={"ui": ["fixture"]})
    taken, out_dir = take(repo, base, run)
    assert taken.failed is None
    assert list(taken.pages) == ["ui"]
    assert taken.pages["ui"]["data"] == "empty" and taken.pages["ui"]["why"] == "changed"
    assert sorted(path.name for path in out_dir.iterdir()) == ["ui-390-shown.png"]
    assert taken.runs == [{"package": "ui", "exit_code": 1, "pages": 0},
                          {"package": "empty", "exit_code": 0, "pages": 1}]


def test_a_test_is_held_where_its_file_has_each_name_its_node_id_gives(repo):
    package_dir = repo / "packages" / "usage"
    (package_dir / "tests" / "test_desk.py").write_text(
        "class TestDesk:\n    async def test_tiles(self): pass\n\ndef test_plain(): pass\n")
    assert shots.holds_test(package_dir, "tests/test_desk.py::test_plain")
    assert shots.holds_test(package_dir, "tests/test_desk.py::TestDesk::test_tiles")
    assert shots.holds_test(package_dir, "tests/test_desk.py::test_plain[chromium-390]")
    assert not shots.holds_test(package_dir, "tests/test_desk.py::test_gone")
    assert not shots.holds_test(package_dir, "tests/test_desk.py::TestGone::test_tiles")
    assert not shots.holds_test(package_dir, "tests/test_gone.py::test_plain")
    assert not shots.holds_test(package_dir, "tests/test_desk.py")
    assert not shots.holds_test(package_dir, "../usage/tests/test_desk.py::test_plain")


def test_a_base_run_shoots_a_named_page_with_the_test_the_tips_set_shot_it_with(repo):
    (repo / "packages" / "usage" / "tests" / "test_desk.py").write_text(
        "@pytest.mark.render\ndef test_desk_with_rounds(): pass\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "desk")
    base = git(repo, "rev-parse", "HEAD")
    set_dir = repo.parent / "set"
    set_dir.mkdir()
    pages = [{"page": "rounds", "module": "rounds", "data": "fixture",
              "test": "tests/test_desk.py::test_desk_with_rounds"},
             {"page": "rounds:alpha/ranking", "module": "rounds", "data": "fixture",
              "test": "tests/test_desk.py::test_desk_with_ranking"},
             {"page": "cache", "module": "cache", "data": "empty",
              "test": "tests/test_desk.py::test_desk_with_rounds"}]
    tip_index = {"version": 1, "at": "tip", "pages": pages,
                 "runs": [{"package": "empty", "exit_code": 0, "pages": 1},
                          {"package": "rounds", "exit_code": 0, "pages": 0},
                          {"package": "usage", "exit_code": 0, "pages": 2}]}
    (set_dir / "index.json").write_text(json.dumps(tip_index))
    run = Pytest()
    taken, _ = take(repo, base, run, out_dir=set_dir / "base", shot_at="base",
                    pages=("rounds", "rounds:alpha/ranking", "cache"))
    # rounds was shot at the tip by usage's desk test, which the base holds; the
    # ranking's test is not at the base and cache's tip shot was an empty shell, so
    # those two are shot by their own packages' render tests.
    assert [(call["package"], call["pages"], call["tests"]) for call in run.calls] == [
        ("usage", ["rounds"], ["tests/test_desk.py::test_desk_with_rounds"]),
        ("rounds", ["rounds:alpha/ranking"], []), ("cache", ["cache"], [])]
    assert {page: (one["why"], one["test"]) for page, one in taken.pages.items()} == {
        "rounds": ("named", "tests/test_desk.py::test_desk_with_rounds"),
        "rounds:alpha/ranking": ("named", "tests/test_page.py::test_page"),
        "cache": ("named", "tests/test_page.py::test_page")}
    assert (set_dir / "base" / "rounds-390-shown.png").read_bytes() == b"\x89PNG rounds"

    # A tip test that shot nothing at the base leaves its page to its package's tests.
    (set_dir / "base" / "rounds-390-shown.png").unlink()
    silent = SkipsTests()
    again, _ = take(repo, base, silent, out_dir=set_dir / "base", shot_at="base",
                    pages=("rounds",))
    assert [call["package"] for call in silent.calls] == ["usage", "rounds"]
    assert again.pages["rounds"]["test"] == "tests/test_page.py::test_page"


def test_a_tip_run_and_a_base_run_with_no_tip_index_follow_no_tip_test(repo):
    base = git(repo, "rev-parse", "HEAD")
    set_dir = repo.parent / "set"
    (set_dir / "base").mkdir(parents=True)
    tip_index = {"version": 1, "at": "tip", "runs": [{"package": "usage"}],
                 "pages": [{"page": "rounds", "test": "tests/test_page.py::test_page"}]}
    (set_dir / "base" / "index.json").write_text(json.dumps(tip_index))
    for out_dir, shot_at in ((set_dir / "base" / "x", "tip"), (set_dir / "base", "base")):
        run = Pytest()
        take(repo, base, run, out_dir=out_dir, shot_at=shot_at, pages=("rounds",))
        assert [(call["package"], call["tests"]) for call in run.calls] == [("rounds", [])]
