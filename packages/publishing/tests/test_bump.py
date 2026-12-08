"""`moxi publishing bump`: the version a release takes from the CHANGELOG, the CHANGELOG
with and without `## Unreleased`, README links, `uv lock` called, the refusals (a version
below the newest dated one, a member the gate's check 4 refuses, an empty section, a
dependent's requirement, a cycle), the order to tag the run in, the members a release
takes along, and the floors it sets."""

from __future__ import annotations

import os

import pytest
from conftest import git, member_toml, release_files, write
from moxi_dev.testing import console_script

from moxi_publishing import cli, release

BASE = "https://github.com/operator/proj-a"


@pytest.fixture
def uv(tmp_path, monkeypatch):
    """A `uv` on PATH that records how it was called."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "uv-calls"
    console_script(bin_dir, "uv", (
        "import os, sys\n"
        f"with open({str(calls)!r}, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(' '.join([os.getcwd(), *sys.argv[1:]]) + '\\n')\n"))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return calls


@pytest.fixture
def ws(repo):
    release_files(repo)
    write(repo, "packages/a/CHANGELOG.md",
          "# Changelog\n\n## Unreleased\n\n- New work.\n\n## 0.1.0 (2026-01-05)\n\n- First.\n")
    write(repo, "packages/a/pyproject.toml", member_toml("proj-a", "0.1.0")
          + f'readme = "README.md"\n[project.urls]\nRepository = "{BASE}"\n')
    write(repo, "packages/a/README.md",
          f"# proj-a\n\n[licence]({BASE}/blob/proj-a-v0.1.0/packages/a/LICENSE) and "
          f"[docs]({BASE}/tree/proj-a-v0.1.0/docs), [main]({BASE}/blob/main/x)\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "The workspace")
    git(repo, "tag", "-a", "-m", "proj-a 0.1.0", "proj-a-v0.1.0")
    return repo


def unchanged(repo, uv) -> None:
    """The refusal left the work tree as committed and ran no `uv lock`."""
    assert git(repo, "status", "--porcelain").stdout == ""
    assert not uv.exists()


def version(repo, member: str = "a") -> str:
    import tomllib

    text = (repo / f"packages/{member}/pyproject.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)["project"]["version"]


def commit(repo, message: str = "Set up") -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


def test_bump_sets_version_changelog_links_and_locks(ws, uv):
    result = release.bump(str(ws), ["proj-a"], today="2026-02-03")
    assert result.code == 0, result.lines
    assert result.lines == ["proj-a: 0.1.0 -> 0.1.1", "uv.lock updated",
                            "the edits are left unstaged for one commit",
                            "once this commit is on main, tag the run in this order:",
                            "  tag proj-a-v0.1.1 and push it"]
    assert 'version = "0.1.1"' in (ws / "packages/a/pyproject.toml").read_text()
    assert (ws / "packages/a/CHANGELOG.md").read_text() == (
        "# Changelog\n\n## Unreleased\n\n## 0.1.1 (2026-02-03)\n\n- New work.\n\n"
        "## 0.1.0 (2026-01-05)\n\n- First.\n")
    readme = (ws / "packages/a/README.md").read_text()
    assert f"{BASE}/blob/proj-a-v0.1.1/packages/a/LICENSE" in readme
    assert f"{BASE}/tree/proj-a-v0.1.1/docs" in readme and f"{BASE}/blob/main/x" in readme
    assert uv.read_text() == f"{ws} lock\n"
    assert git(ws, "diff", "--cached", "--name-only").stdout == ""


@pytest.mark.parametrize("part, want", [("patch", "0.1.1"), ("minor", "0.2.0"),
                                        ("major", "1.0.0")])
def test_a_dated_version_is_raised_by_the_part_named(ws, uv, part, want):
    assert release.bump(str(ws), ["proj-a"], part=part, today="2026-02-03").code == 0
    assert f'version = "{want}"' in (ws / "packages/a/pyproject.toml").read_text()
    assert f"## {want} (2026-02-03)" in (ws / "packages/a/CHANGELOG.md").read_text()


def test_bump_refuses_a_changelog_without_unreleased_and_changes_nothing(ws, uv):
    result = release.bump(str(ws), ["proj-a", "proj-a-extra"], today="2026-02-03")
    assert result.code == 3
    assert "packages/a-extra/CHANGELOG.md has no ## Unreleased heading" in result.lines[0]
    unchanged(ws, uv)


def test_bump_refuses_two_unreleased_sections_a_merge_left_and_changes_nothing(ws, uv):
    # Both sides of a merge opened `## Unreleased`, and the merge kept both headings.
    write(ws, "packages/a/CHANGELOG.md",
          "# Changes\n\n## Unreleased\n\n- Ours.\n\n## Unreleased\n\n- Theirs.\n\n"
          "## 0.1.0 (2026-01-05)\n\n- First.\n")
    git(ws, "commit", "-q", "-am", "A merge's two sections")
    result = release.bump(str(ws), ["proj-a"], today="2026-02-03")
    assert result.code == 3
    assert result.lines == [
        "packages/a/CHANGELOG.md has ## Unreleased on lines 3, 7; join them into one "
        "section, or the lines under the others stay out of the release",
        "nothing was changed"]
    unchanged(ws, uv)


def test_bump_refuses_a_dependents_requirement_the_new_version_misses(ws, uv):
    write(ws, "packages/a-extra/pyproject.toml",
          member_toml("proj-a-extra", "0.2.0", ["proj-a>=0.0.9,<0.2"]))
    commit(ws)
    result = release.bump(str(ws), ["proj-a"], part="minor", today="2026-02-03")
    assert result.code == 3
    assert result.lines[0] == ("packages/a-extra/pyproject.toml: 'proj-a>=0.0.9,<0.2' "
                               "would not admit proj-a 0.2.0; change it in the same commit")
    unchanged(ws, uv)


def test_bump_through_the_cli(ws, uv, capsys):
    assert cli.main(["bump", "proj-a", "--path", str(ws)]) == 0
    assert "proj-a: 0.1.0 -> 0.1.1" in capsys.readouterr().out
    assert cli.main(["bump", "proj-c", "--path", str(ws)]) == 2


def test_next_version_starts_lower_parts_again():
    assert release.next_version("1.2.3", "patch") == "1.2.4"
    assert release.next_version("1.2", "patch") == "1.2.1"
    assert release.next_version("1.2.3", "minor") == "1.3.0"
    assert release.next_version("1.2.3rc1", "major") == "2.0.0"


# -- the new version: dated, undated, none dated, below --------------------------------------

def set_version(repo, new: str, member: str = "a") -> None:
    path = repo / f"packages/{member}/pyproject.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace(f'version = "{version(repo, member)}"',
                                 f'version = "{new}"'), encoding="utf-8")


@pytest.mark.parametrize("part, want", [("patch", "0.1.5"), ("minor", "0.2.0"),
                                        ("major", "1.0.0")])
def test_an_undated_version_is_released_as_it_stands_unless_the_raise_is_higher(
        ws, uv, part, want):
    # 0.1.5 is above the newest dated heading, 0.1.0: a version set before this rule.
    set_version(ws, "0.1.5")
    commit(ws)
    result = release.bump(str(ws), ["proj-a"], part=part, today="2026-02-03")
    assert result.code == 0, result.lines
    assert result.lines[0] == f"proj-a: 0.1.5 -> {want}"
    assert version(ws) == want
    assert f"## Unreleased\n\n## {want} (2026-02-03)\n\n- New work." in (
        ws / "packages/a/CHANGELOG.md").read_text()


def test_an_undated_version_the_raise_equals_is_released_as_it_stands(ws, uv):
    set_version(ws, "0.1.1")
    commit(ws)
    result = release.bump(str(ws), ["proj-a"], today="2026-02-03")
    assert result.lines[0] == "proj-a: 0.1.1 -> 0.1.1"
    assert "## 0.1.1 (2026-02-03)" in (ws / "packages/a/CHANGELOG.md").read_text()


def test_the_undated_release_moves_readme_links_from_the_last_release_tag(ws, uv):
    set_version(ws, "0.1.5")
    commit(ws)
    assert release.bump(str(ws), ["proj-a"], today="2026-02-03").code == 0
    readme = (ws / "packages/a/README.md").read_text()
    assert f"{BASE}/blob/proj-a-v0.1.5/packages/a/LICENSE" in readme
    assert f"{BASE}/tree/proj-a-v0.1.5/docs" in readme


@pytest.mark.parametrize("part", ["patch", "minor"])
def test_with_no_dated_heading_the_version_is_released_as_it_stands(ws, uv, part):
    write(ws, "packages/a/CHANGELOG.md", "# Changelog\n\n## Unreleased\n\n- First.\n")
    commit(ws)
    result = release.bump(str(ws), ["proj-a"], part=part, today="2026-02-03")
    assert result.code == 0, result.lines
    assert result.lines[0] == "proj-a: 0.1.0 -> 0.1.0"
    assert version(ws) == "0.1.0"
    assert (ws / "packages/a/CHANGELOG.md").read_text() == (
        "# Changelog\n\n## Unreleased\n\n## 0.1.0 (2026-02-03)\n\n- First.\n")


def test_a_version_below_the_newest_dated_heading_is_refused(ws, uv):
    set_version(ws, "0.0.8")
    commit(ws)
    result = release.bump(str(ws), ["proj-a"], today="2026-02-03")
    assert result.code == 3
    assert result.lines == [
        "packages/a: project.version 0.0.8 is below the newest dated heading, 0.1.0; set "
        "it back to the version main has, and leave it to the release",
        "nothing was changed"]
    unchanged(ws, uv)


def test_a_dated_version_with_no_tag_here_releases_the_next_with_a_line(ws, uv):
    git(ws, "tag", "-d", "proj-a-v0.1.0")
    result = release.bump(str(ws), ["proj-a"], today="2026-02-03")
    assert result.code == 0, result.lines
    assert result.lines[:2] == [
        "proj-a: 0.1.0 -> 0.1.1",
        "proj-a: 0.1.0 is dated but has no release tag here, so this run releases 0.1.1 "
        "and 0.1.0 stays untagged; if 0.1.0's release commit is waiting for its tag, "
        "discard these edits and tag it first (moxi publishing tag proj-a)"]
    assert version(ws) == "0.1.1"


def test_a_lightweight_tag_is_no_release_tag(ws, uv):
    git(ws, "tag", "-d", "proj-a-v0.1.0")
    git(ws, "tag", "proj-a-v0.1.0")
    lines = release.bump(str(ws), ["proj-a"], today="2026-02-03").lines
    assert any("0.1.0 is dated but has no release tag here" in line for line in lines)


def test_a_version_already_dated_further_down_is_refused(ws, uv):
    # A file out of order: 0.1.1 is dated below the newest dated heading.
    write(ws, "packages/a/CHANGELOG.md",
          "## Unreleased\n\n- New.\n\n## 0.1.0 (2026-01-05)\n\n- First.\n\n"
          "## 0.1.1 (2025-12-01)\n\n- Odd.\n")
    commit(ws)
    result = release.bump(str(ws), ["proj-a"], today="2026-02-03")
    assert result.lines == ["packages/a/CHANGELOG.md already dates 0.1.1; a dated version "
                            "is never dated again", "nothing was changed"]
    unchanged(ws, uv)


def test_an_empty_unreleased_section_is_refused(ws, uv):
    write(ws, "packages/a/CHANGELOG.md",
          "# Changelog\n\n## Unreleased\n\n## 0.1.0 (2026-01-05)\n\n- First.\n")
    commit(ws)
    result = release.bump(str(ws), ["proj-a"], today="2026-02-03")
    assert result.code == 3
    assert result.lines == ["packages/a/CHANGELOG.md's ## Unreleased section is empty; "
                            "write what this release changes", "nothing was changed"]
    unchanged(ws, uv)


def test_crlf_line_endings_are_kept(ws, uv):
    path = ws / "packages/a/CHANGELOG.md"
    pyproject = ws / "packages/a/pyproject.toml"
    for each in (path, pyproject):
        each.write_bytes(each.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    git(ws, "add", "-A")
    # Where text files are written with CRLF already, the fixture committed them so.
    git(ws, "commit", "-q", "--allow-empty", "-m", "CRLF line endings")
    assert release.bump(str(ws), ["proj-a"], today="2026-02-03").code == 0
    assert b'version = "0.1.1"\r\n' in pyproject.read_bytes()
    assert path.read_bytes().startswith(
        b"# Changelog\r\n\r\n## Unreleased\r\n\r\n## 0.1.1 (2026-02-03)\r\n\r\n- New")


# -- the ready reader: what the gate's check 4 would refuse ------------------------------------

def set_lists(repo, **lists) -> None:
    """The root's release table with the lists given (`not_ready`, `ready`)."""
    path = repo / "pyproject.toml"
    text = path.read_text(encoding="utf-8").replace('not-ready = []\n', "")
    table = "".join(f"{key.replace('_', '-')} = {names!r}\n".replace("'", '"')
                    for key, names in lists.items())
    path.write_text(text.replace("[tool.moxi-publishing]\n",
                                 "[tool.moxi-publishing]\n" + table), encoding="utf-8")
    commit(repo, "The lists")


@pytest.mark.parametrize("lists, why", [
    ({"not_ready": ["proj-a"]},
     "proj-a is on [tool.moxi-publishing] not-ready in the work tree; it leaves the list "
     "once confirmed"),
    ({"not_ready": [], "ready": ["proj-a-extra"]},
     "proj-a is on neither [tool.moxi-publishing] not-ready nor ready in the work tree, so "
     "it counts as not ready; put it on not-ready until it is confirmed"),
    ({"not_ready": ["proj-a"], "ready": ["proj-a", "proj-a-extra"]},
     "proj-a is on both [tool.moxi-publishing] not-ready and ready in the work tree, so it "
     "counts as not ready; put it on not-ready until it is confirmed"),
])
def test_a_member_the_gate_would_not_tag_is_refused_with_check_4s_text(ws, uv, lists, why):
    from moxi_publishing import tags

    set_lists(ws, **lists)
    assert tags.why_not_ready(tags.work_tree_workspace(str(ws)), "proj-a") == why
    result = release.bump(str(ws), ["proj-a"], today="2026-02-03")
    assert result.code == 3
    assert result.lines == [f"{why}; the tag gate's check 4 would refuse its tag",
                            "nothing was changed"]
    unchanged(ws, uv)


@pytest.mark.parametrize("lists", [{"not_ready": ["proj-a-extra"]},
                                   {"not_ready": [], "ready": ["proj-a", "proj-a-extra"]}])
def test_a_ready_member_is_released(ws, uv, lists):
    set_lists(ws, **lists)
    assert release.bump(str(ws), ["proj-a"], today="2026-02-03").code == 0


# -- the order to tag the run in ---------------------------------------------------------------

@pytest.fixture
def run_ws(repo):
    """A root release table and no members yet; `members` adds them."""
    write(repo, "pyproject.toml", "[tool.uv.workspace]\nmembers = [\"packages/*\"]\n\n"
          "[tool.moxi-publishing]\nnot-ready = []\n")
    return repo


def members(repo, deps: dict[str, list[str]], extras: dict | None = None) -> None:
    """Members named by `deps`, each at an undated 0.2.0 above a dated 0.1.0 with a line
    to release, requiring the members `deps` gives in `dependencies`, and those
    `extras` gives in an extra `more`."""
    for name, needs in deps.items():
        more = (extras or {}).get(name)
        write(repo, f"packages/{name}/pyproject.toml",
              member_toml(name, "0.2.0", [f"{n}>=0.1" for n in needs],
                          {"more": [f"{n}>=0.1" for n in more]} if more else None))
        write(repo, f"packages/{name}/CHANGELOG.md",
              "## Unreleased\n\n- Work.\n\n## 0.1.0 (2026-01-05)\n\n- First.\n")
    commit(repo)


def released(repo, name: str, version: str = "0.2.0", path: str | None = None) -> None:
    """Date `name`'s CHANGELOG at `version` with nothing left under `## Unreleased`,
    commit, and make its annotated release tag, as a release leaves a member."""
    member_dir = path or f"packages/{name}"
    write(repo, f"{member_dir}/CHANGELOG.md".removeprefix("./"),
          f"## Unreleased\n\n## {version} (2026-01-20)\n\n- Work.\n\n"
          "## 0.1.0 (2026-01-05)\n\n- First.\n")
    commit(repo, f"Release {name} {version}")
    git(repo, "tag", "-a", "-m", f"{name} {version}", f"{name}-v{version}")


def order(result) -> list[str]:
    at = result.lines.index("once this commit is on main, tag the run in this order:")
    return result.lines[at + 1:]


def test_a_chain_is_tagged_each_after_what_it_depends_on(run_ws, uv):
    members(run_ws, {"core": [], "mid": ["core"], "top": ["mid"]})
    result = release.bump(str(run_ws), ["top", "mid", "core"], today="2026-02-03")
    assert result.code == 0, result.lines
    assert order(result) == [
        "  tag core-v0.2.0 and push it",
        "  when core 0.2.0 is on the index, tag mid-v0.2.0 and push it",
        "  when mid 0.2.0 is on the index, tag top-v0.2.0 and push it"]


def test_a_diamond_waits_for_both_sides(run_ws, uv):
    members(run_ws, {"base": [], "left": ["base"], "right": ["base"],
                     "top": ["left", "right"]})
    result = release.bump(str(run_ws), ["top", "right", "left", "base"], today="2026-02-03")
    assert order(result) == [
        "  tag base-v0.2.0 and push it",
        "  when base 0.2.0 is on the index, tag right-v0.2.0 and push it",
        "  when base 0.2.0 is on the index, tag left-v0.2.0 and push it",
        "  when left 0.2.0 and right 0.2.0 are on the index, tag top-v0.2.0 and push it"]


def test_members_that_need_none_of_the_run_are_tagged_in_the_order_named(run_ws, uv):
    members(run_ws, {"one": [], "two": [], "three": ["one"]})
    result = release.bump(str(run_ws), ["two", "three", "one"], today="2026-02-03")
    assert order(result) == [
        "  tag two-v0.2.0 and push it",
        "  tag one-v0.2.0 and push it",
        "  when one 0.2.0 is on the index, tag three-v0.2.0 and push it"]


def test_an_extras_cycle_does_not_order_the_run(run_ws, uv):
    # comms and launcher require each other through extras; only dependencies order.
    members(run_ws, {"comms": ["core"], "launcher": ["core"], "core": []},
            extras={"comms": ["launcher"], "launcher": ["comms"]})
    result = release.bump(str(run_ws), ["comms", "launcher", "core"], today="2026-02-03")
    assert result.code == 0, result.lines
    assert order(result) == [
        "  tag core-v0.2.0 and push it",
        "  when core 0.2.0 is on the index, tag comms-v0.2.0 and push it",
        "  when core 0.2.0 is on the index, tag launcher-v0.2.0 and push it"]


def test_a_member_outside_the_run_does_not_hold_its_order(run_ws, uv):
    members(run_ws, {"core": [], "top": ["core"]})
    released(run_ws, "core")
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    assert order(result) == ["  tag top-v0.2.0 and push it"]


def test_a_cycle_in_dependencies_is_refused_naming_it(run_ws, uv):
    members(run_ws, {"aa": ["bb"], "bb": ["cc"], "cc": ["aa"], "dd": []})
    result = release.bump(str(run_ws), ["dd", "aa", "bb", "cc"], today="2026-02-03")
    assert result.code == 3
    assert result.lines == [
        "aa -> bb -> cc -> aa: a cycle in dependencies; the tag gate's check 5 holds each "
        "tag until the members it requires are on the index, so no order can tag them",
        "nothing was changed"]
    unchanged(run_ws, uv)


# -- what a release takes along: members with unreleased changes ------------------------------

def member(repo, name: str, deps=(), extras=None, *, version: str = "0.2.0",
           layout: str = "src") -> None:
    """One member at `version`, undated above a dated 0.1.0 with a line to release,
    requiring `deps` and `extras` as written, with a source file in a `src` or flat
    layout and a test."""
    member_dir = f"packages/{name}"
    write(repo, f"{member_dir}/pyproject.toml", member_toml(name, version, deps, extras))
    write(repo, f"{member_dir}/CHANGELOG.md",
          "## Unreleased\n\n- Work.\n\n## 0.1.0 (2026-01-05)\n\n- First.\n")
    source = f"src/{name}/__init__.py" if layout == "src" else f"{name}.py"
    write(repo, f"{member_dir}/{source}", "VALUE = 1\n")
    write(repo, f"{member_dir}/tests/test_{name}.py", "def test_it():\n    pass\n")
    commit(repo, f"The member {name}")


def requirements(repo, name: str) -> tuple[list[str], dict]:
    import tomllib

    text = (repo / f"packages/{name}/pyproject.toml").read_text(encoding="utf-8")
    project = tomllib.loads(text)["project"]
    return project["dependencies"], project.get("optional-dependencies", {})


def needs_core(result, why: str) -> None:
    assert result.code == 3
    assert result.lines[:2] == [
        f"top requires core, which has unreleased changes: {why}",
        "release them in one run: moxi publishing bump top core"]


def test_a_sibling_with_an_undated_version_joins_the_run(run_ws, uv):
    member(run_ws, "core")
    member(run_ws, "top", ["core>=0.1,<0.3"])
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    needs_core(result, "its version 0.2.0 is not released yet")
    assert result.lines[2:] == ["nothing was changed"]
    unchanged(run_ws, uv)


def test_a_sibling_dated_with_no_tag_joins_the_run_with_a_line(run_ws, uv):
    member(run_ws, "core")
    member(run_ws, "top", ["core>=0.1,<0.3"])
    released(run_ws, "core")
    git(run_ws, "tag", "-d", "core-v0.2.0")
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    needs_core(result, "its version 0.2.0 is dated but has no release tag here")
    assert result.lines[2:] == [
        "if core 0.2.0 was released, fetch its tag (git fetch --tags); if its release "
        "commit waits for its tag, tag it first", "nothing was changed"]
    unchanged(run_ws, uv)


def test_a_sibling_with_a_line_under_unreleased_joins_the_run(run_ws, uv):
    member(run_ws, "core")
    member(run_ws, "top", ["core>=0.1,<0.3"])
    released(run_ws, "core")
    path = run_ws / "packages/core/CHANGELOG.md"
    path.write_text(path.read_text().replace("## Unreleased\n", "## Unreleased\n\n- New.\n"))
    commit(run_ws)
    needs_core(release.bump(str(run_ws), ["top"], today="2026-02-03"),
               "its ## Unreleased section has lines")
    unchanged(run_ws, uv)


@pytest.mark.parametrize("layout, source", [("src", "src/core/__init__.py"),
                                            ("flat", "core.py")])
def test_a_sibling_whose_source_changed_since_its_tag_joins_the_run(run_ws, uv, layout,
                                                                    source):
    member(run_ws, "core", layout=layout)
    member(run_ws, "top", ["core>=0.1,<0.3"])
    released(run_ws, "core")
    write(run_ws, f"packages/core/{source}", "VALUE = 2\n")
    commit(run_ws)
    needs_core(release.bump(str(run_ws), ["top"], today="2026-02-03"),
               f"packages/core/{source} changed since core-v0.2.0")
    unchanged(run_ws, uv)


def test_a_new_file_not_yet_committed_counts_as_a_change(run_ws, uv):
    member(run_ws, "core")
    member(run_ws, "top", ["core>=0.1,<0.3"])
    released(run_ws, "core")
    write(run_ws, "packages/core/src/core/more.py", "MORE = 1\n")
    write(run_ws, "packages/core/src/core/most.py", "MOST = 1\n")
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    assert result.lines[0] == ("top requires core, which has unreleased changes: "
                               "packages/core/src/core/more.py and 1 more changed since "
                               "core-v0.2.0")


def test_a_change_only_under_the_siblings_tests_counts_as_none(run_ws, uv):
    member(run_ws, "core")
    member(run_ws, "top", ["core>=0.1,<0.3"])
    released(run_ws, "core")
    write(run_ws, "packages/core/tests/test_core.py", "def test_more():\n    pass\n")
    commit(run_ws)
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    assert result.code == 0, result.lines
    assert result.lines[0] == "top: 0.2.0 -> 0.2.0"
    assert requirements(run_ws, "top")[0] == ["core>=0.2.0,<0.3"]
    assert version(run_ws, "core") == "0.2.0"


def root_workspace(repo) -> None:
    """A root that is the member `core`, holding the member `top` that requires it."""
    write(repo, "pyproject.toml", member_toml("core", "0.2.0") + "\n[tool.uv.workspace]\n"
          'members = [".", "packages/*"]\n\n[tool.moxi-publishing]\nnot-ready = []\n')
    write(repo, "src/core/__init__.py", "VALUE = 1\n")
    write(repo, "tests/test_core.py", "def test_it():\n    pass\n")
    commit(repo)
    member(repo, "top", ["core>=0.1,<0.3"])
    released(repo, "core", path=".")


@pytest.mark.parametrize("changed, joins", [("src/core/__init__.py", True),
                                            ("README.md", True),
                                            ("tests/test_core.py", False),
                                            ("packages/top/src/top/__init__.py", False)])
def test_a_root_members_paths_are_the_repo_less_its_tests_and_other_members(
        run_ws, uv, changed, joins):
    root_workspace(run_ws)
    write(run_ws, changed, "VALUE = 2\n")
    commit(run_ws)
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    if joins:
        needs_core(result, f"{changed} changed since core-v0.2.0")
    else:
        assert result.code == 0, result.lines
        assert requirements(run_ws, "top")[0] == ["core>=0.2.0,<0.3"]


def test_a_root_members_paths_leave_out_the_workspace_lock(run_ws, uv):
    root_workspace(run_ws)
    write(run_ws, "uv.lock", "version = 1\n")
    commit(run_ws, "Lock")
    git(run_ws, "tag", "-d", "core-v0.2.0")
    git(run_ws, "tag", "-a", "-m", "core 0.2.0", "core-v0.2.0", "HEAD~1")
    write(run_ws, "uv.lock", "version = 1\n# top released\n")
    commit(run_ws, "Lock again")
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    assert result.code == 0, result.lines
    assert requirements(run_ws, "top")[0] == ["core>=0.2.0,<0.3"]


@pytest.mark.parametrize("part, flag", [("patch", ""), ("minor", " --part minor")])
def test_a_closure_two_deep_is_refused_with_the_whole_run_in_its_command(run_ws, uv, part,
                                                                        flag):
    member(run_ws, "core")
    member(run_ws, "mid", ["core>=0.1,<0.3"])
    member(run_ws, "top", ["mid>=0.1,<0.3"])
    result = release.bump(str(run_ws), ["top"], part=part, today="2026-02-03")
    assert result.code == 3
    assert result.lines == [
        "top requires mid, which has unreleased changes: its version 0.2.0 is not released "
        "yet",
        "mid requires core, which has unreleased changes: its version 0.2.0 is not released "
        "yet",
        f"release them in one run: moxi publishing bump top mid core{flag}",
        "nothing was changed"]
    unchanged(run_ws, uv)


def test_the_run_the_refusal_names_is_released(run_ws, uv):
    member(run_ws, "core")
    member(run_ws, "mid", ["core>=0.1,<0.3"])
    member(run_ws, "top", ["mid>=0.1,<0.3"])
    result = release.bump(str(run_ws), ["top", "mid", "core"], today="2026-02-03")
    assert result.code == 0, result.lines
    assert requirements(run_ws, "mid")[0] == ["core>=0.2.0,<0.3"]
    assert requirements(run_ws, "top")[0] == ["mid>=0.2.0,<0.3"]


def test_a_not_ready_sibling_in_the_closure_is_refused(run_ws, uv):
    member(run_ws, "core")
    member(run_ws, "top", ["core>=0.1,<0.3"])
    set_lists(run_ws, not_ready=["core"])
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    assert result.code == 3
    assert result.lines[2:] == [
        "core is on [tool.moxi-publishing] not-ready in the work tree; it leaves the list "
        "once confirmed; the tag gate's check 4 would refuse its tag, and top requires it",
        "nothing was changed"]
    unchanged(run_ws, uv)


@pytest.mark.parametrize("written, stays", [("side>=0.1", "side's floor stays >=0.1"),
                                             ("side<1", "side keeps no floor")])
def test_an_extra_never_adds_to_the_run(run_ws, uv, written, stays):
    member(run_ws, "side")
    member(run_ws, "top", [], {"more": [written]})
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    assert result.code == 0, result.lines
    assert [line for line in result.lines if "side" in line] == [
        f"top extra more: {stays}; its version in the tree, 0.2.0, is neither released nor "
        "in this run (add side to the run to raise it)"]
    assert requirements(run_ws, "top")[1] == {"more": [written]}
    assert version(run_ws, "side") == "0.2.0"
    assert "## Unreleased\n\n- Work." in (run_ws / "packages/side/CHANGELOG.md").read_text()


def test_an_extras_sibling_that_is_not_ready_refuses_nothing(run_ws, uv):
    member(run_ws, "side")
    member(run_ws, "top", [], {"more": ["side>=0.1"]})
    set_lists(run_ws, not_ready=["side"])
    assert release.bump(str(run_ws), ["top"], today="2026-02-03").code == 0


# -- the floors a release sets --------------------------------------------------------------

def test_floors_in_dependencies_rise_to_the_tree_with_ceilings_kept(run_ws, uv):
    member(run_ws, "core")
    member(run_ws, "base")
    member(run_ws, "top", ["core>=0.1,<0.3", "base[fast]<0.3", "base", "outside>=1"])
    released(run_ws, "base", "0.2.0")
    result = release.bump(str(run_ws), ["top", "core"], part="minor", today="2026-02-03")
    assert result.code == 0, result.lines
    assert result.lines[:5] == [
        "top: 0.2.0 -> 0.2.0", "core: 0.2.0 -> 0.2.0",
        "top dependencies: core>=0.1,<0.3 -> core>=0.2.0,<0.3",
        "top dependencies: base[fast]<0.3 -> base[fast]>=0.2.0,<0.3",
        "top dependencies: base -> base>=0.2.0"]
    assert requirements(run_ws, "top")[0] == [
        "core>=0.2.0,<0.3", "base[fast]>=0.2.0,<0.3", "base>=0.2.0", "outside>=1"]


def test_a_floor_already_at_the_tree_version_is_left_as_written(run_ws, uv):
    member(run_ws, "core")
    member(run_ws, "top", ["core>=0.2,<0.3"])
    released(run_ws, "core")
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    assert result.code == 0, result.lines
    assert not any("dependencies" in line for line in result.lines)
    assert requirements(run_ws, "top")[0] == ["core>=0.2,<0.3"]


def test_a_floor_rises_to_the_new_version_of_a_sibling_in_the_run(run_ws, uv):
    member(run_ws, "core", version="0.1.0")
    member(run_ws, "top", ["core>=0.1.0,<0.3"])
    result = release.bump(str(run_ws), ["top", "core"], part="minor", today="2026-02-03")
    assert result.code == 0, result.lines
    assert version(run_ws, "core") == "0.2.0"
    assert requirements(run_ws, "top")[0] == ["core>=0.2.0,<0.3"]


def test_extra_floors_rise_when_the_sibling_is_in_the_run_or_released(run_ws, uv):
    member(run_ws, "ran")
    member(run_ws, "tagged")
    member(run_ws, "pending")
    member(run_ws, "top", [], {"more": ["ran>=0.1", "tagged>=0.1,<1", "pending>=0.1"]})
    released(run_ws, "tagged")
    # A line under its Unreleased: released at its version, yet changed since.
    path = run_ws / "packages/tagged/CHANGELOG.md"
    path.write_text(path.read_text().replace("## Unreleased\n", "## Unreleased\n\n- New.\n"))
    commit(run_ws)
    result = release.bump(str(run_ws), ["top", "ran"], today="2026-02-03")
    assert result.code == 0, result.lines
    assert requirements(run_ws, "top")[1] == {
        "more": ["ran>=0.2.0", "tagged>=0.2.0,<1", "pending>=0.1"]}
    assert result.lines[2:5] == [
        "top extra more: ran>=0.1 -> ran>=0.2.0",
        "top extra more: tagged>=0.1,<1 -> tagged>=0.2.0,<1",
        "top extra more: pending's floor stays >=0.1; its version in the tree, 0.2.0, is "
        "neither released nor in this run (add pending to the run to raise it)"]
    assert version(run_ws, "tagged") == "0.2.0"


def test_a_requirement_on_the_member_itself_is_left_as_written(run_ws, uv):
    member(run_ws, "top", [], {"more": ["outside>=1"], "all": ["top[more]"]})
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    assert result.code == 0, result.lines
    assert requirements(run_ws, "top")[1] == {"more": ["outside>=1"], "all": ["top[more]"]}


@pytest.mark.parametrize("written, how", [("core>0.1,<0.3", ">"), ("core==0.1.5", "=="),
                                          ("core~=0.1", "~=")])
def test_a_floor_written_with_another_clause_is_refused(run_ws, uv, written, how):
    member(run_ws, "core")
    member(run_ws, "top", [written])
    released(run_ws, "core")
    result = release.bump(str(run_ws), ["top"], today="2026-02-03")
    assert result.code == 3
    assert result.lines == [
        f"packages/top/pyproject.toml: {written!r} (dependencies) is written with {how}; "
        "bump sets the floor of a requirement written with >= and < only: write it so, or "
        "set its floor to 0.2.0 by hand", "nothing was changed"]
    unchanged(run_ws, uv)


def test_a_ceiling_the_new_floor_breaks_is_refused(run_ws, uv):
    member(run_ws, "core", version="0.1.0")
    member(run_ws, "top", ["core>=0.1,<0.2"])
    result = release.bump(str(run_ws), ["top", "core"], part="minor", today="2026-02-03")
    assert result.code == 3
    assert result.lines == [
        "packages/top/pyproject.toml: 'core>=0.1,<0.2' would not admit core 0.2.0; change "
        "it in the same commit", "nothing was changed"]
    unchanged(run_ws, uv)


@pytest.mark.parametrize("written", ["\"core>=0.1,<0.3; sys_platform == 'win32'\"",
                                     "'core>=0.1,<0.3 ;sys_platform==\"win32\"'"])
def test_a_floor_keeps_its_marker_as_written(run_ws, uv, written):
    member(run_ws, "core")
    write(run_ws, "packages/top/pyproject.toml",
          f'[project]\nname = "top"\nversion = "0.2.0"\ndependencies = [{written}]\n')
    write(run_ws, "packages/top/CHANGELOG.md", "## Unreleased\n\n- Work.\n")
    commit(run_ws)
    released(run_ws, "core")
    assert release.bump(str(run_ws), ["top"], today="2026-02-03").code == 0, written
    floored = written.replace("0.1,", "0.2.0,", 1)
    assert (run_ws / "packages/top/pyproject.toml").read_text() == (
        f'[project]\nname = "top"\nversion = "0.2.0"\ndependencies = [{floored}]\n')


@pytest.mark.parametrize(
    "written, floored",
    [
        (r'"core>=0.1,<0.3; sys_platform == \"win32\""',
         r'"core>=0.2.0,<0.3; sys_platform == \"win32\""'),
        (r'"core>=0.1,<0.3; sys_platform == \u0027win32\u0027"',
         '"core>=0.2.0,<0.3; sys_platform == \'win32\'"'),
    ],
)
def test_a_floor_rewrites_an_escaped_basic_string(run_ws, uv, written, floored):
    member(run_ws, "core")
    write(run_ws, "packages/top/pyproject.toml",
          f'[project]\nname = "top"\nversion = "0.2.0"\ndependencies = [{written}]\n')
    write(run_ws, "packages/top/CHANGELOG.md", "## Unreleased\n\n- Work.\n")
    commit(run_ws)
    released(run_ws, "core")

    result = release.bump(str(run_ws), ["top"], today="2026-02-03")

    assert result.code == 0, result.lines
    assert (run_ws / "packages/top/pyproject.toml").read_text() == (
        f'[project]\nname = "top"\nversion = "0.2.0"\ndependencies = [{floored}]\n')


def test_floors_keep_the_pyprojects_other_lines(run_ws, uv):
    member(run_ws, "core")
    write(run_ws, "packages/top/pyproject.toml",
          '[project]\nname = "top"\nversion = "0.2.0"\ndependencies = [\n'
          '    "core>=0.1,<0.3",  # the core\n]\n\n[dependency-groups]\n'
          'dev = ["core>=0.1,<0.3"]\n')
    write(run_ws, "packages/top/CHANGELOG.md", "## Unreleased\n\n- Work.\n")
    commit(run_ws)
    released(run_ws, "core")
    assert release.bump(str(run_ws), ["top"], today="2026-02-03").code == 0
    assert (run_ws / "packages/top/pyproject.toml").read_text() == (
        '[project]\nname = "top"\nversion = "0.2.0"\ndependencies = [\n'
        '    "core>=0.2.0,<0.3",  # the core\n]\n\n[dependency-groups]\n'
        'dev = ["core>=0.1,<0.3"]\n')
