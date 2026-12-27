"""The release step: the catalogue, the ranges between members, and the metadata PyPI
shows. Each test builds a small workspace in tmp, one that passes, and breaks one thing."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from moxi_dev import release
from moxi_publishing.release import bump

CLASSIFIERS = ('classifiers = [\n'
               '    "Operating System :: POSIX :: Linux",\n'
               '    "Operating System :: MacOS",\n'
               '    "Operating System :: Microsoft :: Windows",\n'
               '    "Programming Language :: Python :: 3",\n'
               ']\n')
#: The [project] keys the release step asks of every member, for tests that build one.
METADATA = ('readme = "README.md"\n'
            'license = "MIT"\n'
            'requires-python = ">=3.12"\n'
            'keywords = ["moxi"]\n'
            f'{CLASSIFIERS}'
            'urls = { Repository = "https://github.com/example/moxi" }\n')


def release_files(package: Path, version: str = "0.1.0") -> None:
    """The README and CHANGELOG a member needs to pass the release step."""
    package.mkdir(parents=True, exist_ok=True)
    (package / "README.md").write_text(f"# {package.name}\n\nWhat it is.\n")
    (package / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## Unreleased\n\n## {version} (2026-01-01)\n\n"
        "- The first release.\n")


def catalogue(*lines: tuple[str, str]) -> str:
    return "version = 1\n" + "".join(
        f'\n[[module]]\nname = "{name}"\ndistribution = "{dist}"\nsummary = "s"\n'
        for name, dist in lines)


def member(root: Path, member_dir: str, name: str, version: str = "0.1.0", *,
           extra: str = "", module: str | None = None) -> Path:
    """A member that passes the release step; `extra` goes in its [project] table."""
    package = root / "packages" / member_dir
    release_files(package, version)
    text = f'[project]\nname = "{name}"\nversion = "{version}"\n{METADATA}{extra}'
    if module:
        text += f'\n[project.entry-points."moxi.modules"]\n{module} = "x.module"\n'
    (package / "pyproject.toml").write_text(text)
    return package


@pytest.fixture
def ws(tmp_path):
    """The core with a catalogue listing alpha; alpha, a module; beta, which needs alpha
    in its dependencies and in an extra."""
    root = tmp_path / "ws"
    root.mkdir()
    (root / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/moxi", "packages/alpha", '
        '"packages/beta"]\n')
    core = member(root, "moxi", "moxi", "0.1.7")
    (core / "src" / "moxi").mkdir(parents=True)
    (core / "src" / "moxi" / "catalogue.toml").write_text(catalogue(("alpha", "moxi-alpha")))
    member(root, "alpha", "moxi-alpha", "0.2.0", module="alpha")
    member(root, "beta", "Moxi_Beta", extra=(
        'dependencies = ["moxi>=0.1.6,<0.2", "moxi-alpha>=0.2,<0.3", "pytest>=99"]\n'
        'optional-dependencies = { more = ["moxi-alpha[x]>=0.2"] }\n'))
    return root


def problems(root: Path) -> list[str]:
    return [str(problem) for problem in release.scan(root)]


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text, (old, text)
    path.write_text(text.replace(old, new))


def test_a_ready_workspace_with_all_three_operating_systems_passes(ws):
    assert problems(ws) == []


# --- 1. the catalogue ---------------------------------------------------------------------

def test_a_module_the_catalogue_does_not_list_fails(ws):
    with (ws / "packages/beta/pyproject.toml").open("a") as fh:
        fh.write('\n[project.entry-points."moxi.modules"]\nbeta = "x"\n')
    assert problems(ws) == [
        'packages/beta: project.entry-points."moxi.modules": declares the module beta, '
        "which the catalogue doesn't list; add a [[module]] line to "
        'packages/moxi/src/moxi/catalogue.toml with name = "beta", distribution = '
        '"Moxi_Beta", a one-line summary and requires = ["alpha"], and raise the '
        "catalogue's version"]


def test_the_line_a_missing_module_needs_requires_what_its_dependencies_name(ws):
    edit(ws / "packages/beta/pyproject.toml", '"moxi-alpha>=0.2,<0.3", ',
         '"Moxi_Gamma>=1", "moxi-alpha>=0.2,<0.3", "moxi-dev>=0.1", ')
    with (ws / "packages/beta/pyproject.toml").open("a") as fh:
        fh.write('\n[project.entry-points."moxi.modules"]\nbeta = "x"\n')
    found = [p for p in problems(ws) if "catalogue doesn't list" in p]
    # Sorted and normalized; the core, moxi-dev and an extra's module left out.
    assert len(found) == 1 and 'requires = ["alpha", "gamma"], and raise' in found[0]


def test_a_catalogue_line_no_member_declares_fails(ws):
    (ws / "packages/moxi/src/moxi/catalogue.toml").write_text(
        catalogue(("alpha", "moxi-alpha"), ("gone", "moxi-gone")))
    assert problems(ws) == [
        "packages/moxi: src/moxi/catalogue.toml: lists gone, which no workspace member "
        "declares as a moxi.modules entry point; remove the line and raise the "
        "catalogue's version, or add the module's package to the workspace"]


def test_a_catalogue_line_with_another_distribution_fails(ws):
    (ws / "packages/moxi/src/moxi/catalogue.toml").write_text(
        catalogue(("alpha", "moxi-other")))
    [said] = problems(ws)
    assert said.startswith("packages/moxi: src/moxi/catalogue.toml: lists alpha with "
                           "distribution moxi-other, but packages/alpha declares it")
    assert 'write distribution = "moxi-alpha"' in said


def test_distribution_names_compare_in_their_normal_form(ws):
    (ws / "packages/moxi/src/moxi/catalogue.toml").write_text(
        catalogue(("alpha", "Moxi_Alpha")))
    assert problems(ws) == []


def test_an_unreadable_catalogue_fails(ws):
    (ws / "packages/moxi/src/moxi/catalogue.toml").write_text("version = \n")
    [said] = problems(ws)
    assert said.startswith("packages/moxi: src/moxi/catalogue.toml: can't be read")


def test_a_module_with_no_core_in_the_workspace_fails(ws):
    edit(ws / "pyproject.toml", '"packages/moxi", ', "")
    [said] = problems(ws)
    assert said.startswith('packages/alpha: project.entry-points."moxi.modules": declares '
                           "the module alpha, but the workspace has no core (moxi)")


def test_no_core_and_no_module_needs_no_catalogue(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/low"]\n')
    member(tmp_path, "low", "low")
    assert problems(tmp_path) == []


# --- 2. requirements between members --------------------------------------------------------

def test_a_dependency_the_member_s_version_does_not_satisfy_fails(ws):
    edit(ws / "packages/alpha/pyproject.toml", 'version = "0.2.0"', 'version = "0.3.0"')
    edit(ws / "packages/alpha/CHANGELOG.md", "## 0.2.0", "## 0.3.0")
    assert problems(ws) == [
        "packages/beta: project.dependencies: requires moxi-alpha>=0.2,<0.3, which "
        "moxi-alpha 0.3.0 in this tree doesn't satisfy; widen the range to admit 0.3.0"]


def test_an_extra_the_member_s_version_does_not_satisfy_fails(ws):
    edit(ws / "packages/beta/pyproject.toml", '"moxi-alpha[x]>=0.2"', '"moxi_alpha[x]>=0.4"')
    assert problems(ws) == [
        "packages/beta: project.optional-dependencies.more: requires moxi_alpha[x]>=0.4, "
        "which moxi-alpha 0.2.0 in this tree doesn't satisfy; widen the range to admit "
        "0.2.0"]


def test_the_core_floor_is_checked_like_any_member(ws):
    edit(ws / "packages/beta/pyproject.toml", "moxi>=0.1.6,<0.2", "moxi>=0.1.8,<0.2")
    [said] = problems(ws)
    assert said.startswith("packages/beta: project.dependencies: requires moxi>=0.1.8,<0.2, "
                           "which moxi 0.1.7 in this tree")


def test_a_requirement_that_can_not_be_read_fails(ws):
    edit(ws / "packages/beta/pyproject.toml", '"pytest>=99"', '"pytest >>= 1"')
    [said] = problems(ws)
    assert said.startswith("packages/beta: project.dependencies: 'pytest >>= 1' can't be "
                           "read")


def test_a_missing_version_fails_and_its_requirements_are_not_judged(ws):
    edit(ws / "packages/alpha/pyproject.toml", 'version = "0.2.0"\n', "")
    assert problems(ws) == [
        "packages/alpha: project.version: missing; give the project a static version, "
        "as every package here has"]


# --- 3. the metadata PyPI shows ---------------------------------------------------------------

@pytest.mark.parametrize("key, says", [
    ('readme = "README.md"\n', 'project.readme: missing; add readme = "README.md"'),
    (CLASSIFIERS, "project.classifiers: missing; add the base set"),
    ('urls = { Repository = "https://github.com/example/moxi" }\n',
     "project.urls: missing; add [project.urls] with Homepage, Repository and Issues"),
    ('license = "MIT"\n', 'project.license: missing; add license = "MIT"'),
    ('requires-python = ">=3.12"\n',
     'project.requires-python: missing; add requires-python = ">=3.12"'),
    ('keywords = ["moxi"]\n', "project.keywords: missing; add keywords"),
], ids=["readme", "classifiers", "urls", "license", "requires-python", "keywords"])
def test_a_missing_field_fails(ws, key, says):
    edit(ws / "packages/alpha/pyproject.toml", key, "")
    [said] = problems(ws)
    assert said.startswith(f"packages/alpha: {says}")


def test_linux_only_operating_system_classifiers_fail(ws):
    edit(ws / "packages/alpha/pyproject.toml",
         '    "Operating System :: MacOS",\n'
         '    "Operating System :: Microsoft :: Windows",\n', "")
    assert problems(ws) == [
        "packages/alpha: project.classifiers: does not name every operating system the "
        "full CI run covers (missing Operating System :: MacOS and Operating System :: "
        "Microsoft :: Windows); add Operating System :: POSIX :: Linux, Operating System "
        ":: MacOS and Operating System :: Microsoft :: Windows"]


def test_linux_only_operating_system_classifiers_with_exception_pass(ws):
    edit(ws / "packages/alpha/pyproject.toml",
         '    "Operating System :: MacOS",\n'
         '    "Operating System :: Microsoft :: Windows",\n', "")
    with (ws / "packages/alpha/pyproject.toml").open("a") as fh:
        fh.write("\n[tool.moxi-dev.operating-system-classifier-exception]\n"
                 'reason = "Linux is the only supported system."\n'
                 'pointer = "issue-123"\n')
    assert problems(ws) == []


@pytest.mark.parametrize("missing", ["reason", "pointer"])
def test_an_operating_system_classifier_exception_needs_reason_and_pointer(ws, missing):
    edit(ws / "packages/alpha/pyproject.toml",
         '    "Operating System :: MacOS",\n'
         '    "Operating System :: Microsoft :: Windows",\n', "")
    reason = '' if missing == "reason" else 'reason = "Linux only."\n'
    pointer = '' if missing == "pointer" else 'pointer = "issue-123"\n'
    with (ws / "packages/alpha/pyproject.toml").open("a") as fh:
        fh.write("\n[tool.moxi-dev.operating-system-classifier-exception]\n"
                 f"{reason}{pointer}")
    assert problems(ws) == [
        f"packages/alpha: tool.moxi-dev.operating-system-classifier-exception.{missing}: "
        "missing or not a one-line string; " + (
            "write a one-line reason for moxi-alpha's operating-system classifier exception"
            if missing == "reason" else
            "write the URL, round or issue name for work that ends moxi-alpha's "
            "operating-system classifier exception")]


def test_an_sdist_listing_its_changelog_passes(ws):
    with (ws / "packages/alpha/pyproject.toml").open("a") as fh:
        fh.write('\n[tool.hatch.build.targets.sdist]\n'
                 'only-include = ["CHANGELOG.md", "README.md", "src/x"]\n')
    assert problems(ws) == []


def test_an_sdist_leaving_out_its_changelog_fails(ws):
    with (ws / "packages/alpha/pyproject.toml").open("a") as fh:
        fh.write('\n[tool.hatch.build.targets.sdist]\n'
                 'only-include = ["README.md", "src/x"]\n')
    assert problems(ws) == [
        "packages/alpha: tool.hatch.build.targets.sdist.only-include: leaves out "
        "CHANGELOG.md; add CHANGELOG.md, so the source distribution carries it"]


def test_a_missing_changelog_fails(ws):
    (ws / "packages/alpha/CHANGELOG.md").unlink()
    assert problems(ws) == [
        "packages/alpha: CHANGELOG.md: missing; add one that opens with ## Unreleased "
        "and a line on what the package does"]


@pytest.mark.parametrize("text", [
    "## 0.2.0 (2026-01-01)\n\n- The first release.\n",
    "## 0.2.0 (unreleased)\n\n- next\n\n## 0.1.9 (2026-01-01)\n",
    "## [Unreleased]\n\n- next\n\n## 0.2.0 (2026-01-01)\n",
    "```\n## Unreleased\n```\n\n## 0.2.0 (2026-01-01)\n",
    "- What it is.\n",
], ids=["dated", "undated-heading", "another-spelling", "in-a-fence", "no-heading"])
def test_a_changelog_with_no_unreleased_heading_fails(ws, text):
    (ws / "packages/alpha/CHANGELOG.md").write_text("# Changelog\n\n" + text)
    assert problems(ws) == [
        "packages/alpha: CHANGELOG.md: has no ## Unreleased heading; add ## Unreleased "
        "above the first version heading, move under it the lines of every version heading "
        "above the newest dated one, and remove those headings; the release names the "
        "version"]


def test_a_relative_readme_link_fails_and_names_the_absolute_one(ws):
    (ws / "packages/alpha/README.md").write_text(
        "# alpha\n\nMIT. See [LICENSE](LICENSE).\n")
    assert problems(ws) == [
        "packages/alpha: README.md:3: links to LICENSE by a relative path, which leads "
        "nowhere on PyPI; link to "
        "https://github.com/example/moxi/blob/moxi-alpha-v0.2.0/packages/alpha/LICENSE "
        "instead"]


def test_a_link_into_the_repo_names_this_versions_release_tag(ws):
    base = "https://github.com/example/moxi"
    (ws / "packages/alpha/README.md").write_text(
        f"# alpha\n\n[ok]({base}/blob/moxi-alpha-v0.2.0/packages/alpha/LICENSE), "
        f"[tree]({base}/tree/main/packages), [other](https://example.com/blob/main/x)\n"
        f"[old]({base}/blob/main/packages/alpha/LICENSE)\n"
        f"[label]: {base}/blob/moxi-alpha-v0.1.9/CONTRIBUTING.md\n")
    assert problems(ws) == [
        f"packages/alpha: README.md:4: links to {base}/blob/main/packages/alpha/LICENSE, at "
        f"main rather than this version's release tag; link to "
        f"{base}/blob/moxi-alpha-v0.2.0/packages/alpha/LICENSE instead",
        f"packages/alpha: README.md:5: links to {base}/blob/moxi-alpha-v0.1.9/"
        f"CONTRIBUTING.md, at moxi-alpha-v0.1.9 rather than this version's release tag; "
        f"link to {base}/blob/moxi-alpha-v0.2.0/CONTRIBUTING.md instead"]


def test_the_changelog_reader_and_the_scheme_are_publishings():
    from moxi_publishing import tags

    assert release.tags is tags


def test_a_missing_readme_file_fails(ws):
    (ws / "packages/alpha/README.md").unlink()
    [said] = problems(ws)
    assert said.startswith("packages/alpha: project.readme: names README.md, which can't "
                           "be read")


README = """\
# Links

An [absolute](https://example.com/a) one, [mail](mailto:a@example.com), a
[heading](#links) of this page, and `[code](not/a/link)` in a code span.

```md
[in a fence](docs/x.md)
```

![image](docs/shot.png) and [doc](../docs/guide.md#part) and <a href="LICENSE">l</a>.

[label]: CHANGELOG.md
"""


def test_relative_links_are_found_in_every_form_but_code():
    assert release.relative_links(README) == [
        (10, "docs/shot.png"), (10, "../docs/guide.md#part"), (10, "LICENSE"),
        (12, "CHANGELOG.md")]


def test_each_problem_names_member_field_and_fix(ws):
    (ws / "packages/alpha/CHANGELOG.md").unlink()
    [problem] = release.scan(ws)
    assert (problem.member, problem.field, problem.said) == (
        "packages/alpha", "CHANGELOG.md", "missing")
    assert problem.fix.startswith("add one")


def test_the_cores_spelling_of_its_release_tags_is_publishings():
    from moxi import catalogue
    from moxi_publishing import tags

    assert catalogue.TAG_PREFIX == tags.tag_name(tags.CORE, "")


# -- the not-ready and ready lists ----------------------------------------------------------

def lists(root: Path, not_ready: list[str], ready: list[str] | None) -> None:
    text = (root / "pyproject.toml").read_text()
    text += f"\n[tool.moxi-publishing]\nnot-ready = {not_ready!r}\n".replace("'", '"')
    if ready is not None:
        text += f"ready = {ready!r}\n".replace("'", '"')
    (root / "pyproject.toml").write_text(text)


def test_every_member_on_one_list_passes(ws):
    lists(ws, ["moxi", "moxi-alpha"], ["moxi-beta"])
    assert problems(ws) == []


def test_a_member_on_neither_list_fails_once_a_ready_list_is_kept(ws):
    lists(ws, ["moxi", "moxi-alpha"], [])
    assert problems(ws) == [
        "pyproject.toml: [tool.moxi-publishing]: moxi-beta is on neither "
        "[tool.moxi-publishing] not-ready nor ready; put moxi-beta on not-ready, or on "
        "ready once it is confirmed"]


def test_a_member_on_both_lists_fails(ws):
    lists(ws, ["moxi", "moxi-alpha", "Moxi_Beta"], ["moxi-beta"])
    assert [p.split(": ", 2)[2] for p in problems(ws)] == [
        "moxi-beta is on both [tool.moxi-publishing] not-ready and ready; put moxi-beta "
        "on not-ready, or on ready once it is confirmed"]


def test_without_a_ready_list_only_not_ready_counts(ws):
    lists(ws, ["moxi"], None)
    assert problems(ws) == []


def test_a_list_that_is_no_list_of_names_fails(ws):
    lists(ws, ["moxi"], None)
    with (ws / "pyproject.toml").open("a") as fh:
        fh.write("ready = \"moxi-alpha\"\n")
    (found,) = problems(ws)
    assert "[tool.moxi-publishing]: can't be read" in found
    assert "ready is not a list of names" in found


def test_the_repo_s_own_lists_name_every_member_once():
    root = Path(__file__).resolve().parents[3]
    assert release.readiness_problems(root) == []


# -- the CHANGELOG's one Unreleased section ---------------------------------------------------

def changelog(root: Path, text: str, member_dir: str = "alpha") -> None:
    (root / "packages" / member_dir / "CHANGELOG.md").write_text("# Changelog\n\n" + text)


def test_one_unreleased_above_a_dated_heading_passes_and_history_is_not_read(ws):
    changelog(ws, "## Unreleased\n\n- next\n\n## 0.2.0 (2026-01-01)\n\n- first\n\n"
                  "## 0.1.0\n\n## 0.0.1 to 0.0.9 (2025)\n")
    assert problems(ws) == []


def test_an_empty_unreleased_with_no_version_heading_passes(ws):
    changelog(ws, "## Unreleased\n\n- What it is.\n")
    assert problems(ws) == []


def test_two_unreleased_headings_fail_with_the_join_fix(ws):
    changelog(ws, "## Unreleased\n\n- a\n\n## Unreleased\n\n- b\n\n## 0.2.0 (2026-01-01)\n")
    assert problems(ws) == [
        "packages/alpha: CHANGELOG.md: has 2 ## Unreleased headings (lines 3, 7); join "
        "them: move the lines under each later ## Unreleased up under the first, and "
        "remove the later headings"]


def test_unreleased_below_a_version_heading_fails_with_the_move_fix(ws):
    changelog(ws, "## 0.2.1 (unreleased)\n\n- b\n\n## Unreleased\n\n- a\n\n"
                  "## 0.2.0 (2026-01-01)\n")
    assert problems(ws) == [
        "packages/alpha: CHANGELOG.md: its ## Unreleased (line 7) is below the version "
        "heading ## 0.2.1 (unreleased); move ## Unreleased, with its lines, above every "
        "version heading; then move the lines of each undated version heading above the "
        "newest dated one under it, and remove those headings"]


def test_a_version_heading_between_unreleased_and_the_newest_dated_fails(ws):
    changelog(ws, "## Unreleased\n\n- a\n\n## 0.2.1 (unreleased)\n\n- b\n\n"
                  "## 0.2.0 (2026-01-01)\n")
    assert problems(ws) == [
        "packages/alpha: CHANGELOG.md:7: ## 0.2.1 (unreleased) is a version heading "
        "between ## Unreleased and the newest dated heading; move its lines under "
        "## Unreleased and remove the heading; the release names the version"]


def test_a_version_heading_under_unreleased_with_no_dated_one_fails(ws):
    changelog(ws, "## Unreleased\n\n- a\n\n## 0.2.0\n\n- b\n")
    assert problems(ws) == [
        "packages/alpha: CHANGELOG.md:7: ## 0.2.0 is a version heading between "
        "## Unreleased and any dated heading; move its lines under ## Unreleased and "
        "remove the heading; the release names the version"]


def test_a_dated_version_passes(ws):
    changelog(ws, "## Unreleased\n\n## 0.2.0 (2026-01-01)\n")
    assert problems(ws) == []


def test_an_undated_version_above_the_newest_dated_passes(ws):
    changelog(ws, "## Unreleased\n\n- a\n\n## 0.1.4 (2026-01-01)\n")
    assert problems(ws) == []


def test_a_version_below_the_newest_dated_fails(ws):
    changelog(ws, "## Unreleased\n\n## 0.2.1 (2026-02-01)\n\n## 0.2.0 (2026-01-01)\n")
    assert problems(ws) == [
        "packages/alpha: project.version: 0.2.0 is below the newest dated heading, 0.2.1; "
        "set it back to the version main has, and leave it to the release"]


def test_the_repo_s_own_changelogs_pass():
    root = Path(__file__).resolve().parents[3]
    assert [str(p) for p in problems(root) if "CHANGELOG" in p or "project.version" in p] \
        == []


# -- no version or floor raised outside a release ----------------------------------------------

def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", *args],
        cwd=root, check=True, capture_output=True, text=True).stdout


def commit(root: Path) -> str:
    """Commit the work tree as it stands; its commit."""
    if not (root / ".git").exists():
        git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "fork")
    return git(root, "rev-parse", "HEAD").strip()


@pytest.fixture
def fork(ws):
    """`ws` committed as the fork point; the fork's commit."""
    return commit(ws)


def raised(root: Path, fork: str) -> list[str]:
    return [str(problem) for problem in release.raise_problems(root, fork)]


def release_alpha(root: Path, version: str = "0.2.1") -> None:
    """What `moxi publishing bump` writes for alpha: the version, dated."""
    edit(root / "packages/alpha/pyproject.toml", 'version = "0.2.0"', f'version = "{version}"')
    edit(root / "packages/alpha/CHANGELOG.md", "## 0.2.0 (2026-01-01)",
         f"## {version} (2026-02-01)\n\n- next\n\n## 0.2.0 (2026-01-01)")


def test_an_unchanged_tree_raises_nothing(ws, fork):
    assert raised(ws, fork) == []


@pytest.mark.parametrize("version", ["0.2.1", "0.1.9"])
def test_a_version_moved_up_or_down_fails(ws, fork, version):
    edit(ws / "packages/alpha/pyproject.toml", 'version = "0.2.0"', f'version = "{version}"')
    assert raised(ws, fork) == [
        f"packages/alpha: project.version: 0.2.0 at the fork, {version} here; a build "
        "leaves the version alone and the release sets it (moxi publishing bump); set it "
        "back to 0.2.0"]


def test_the_same_version_spelled_another_way_is_no_change(ws, fork):
    edit(ws / "packages/alpha/pyproject.toml", 'version = "0.2.0"', 'version = "0.2.0.0"')
    assert raised(ws, fork) == []


@pytest.mark.parametrize("now, floor", [
    ("moxi>=0.1.7,<0.2", "0.1.7"), ("moxi>0.1.7,<0.2", "0.1.7"),
    ("moxi==0.1.7", "0.1.7"), ("moxi~=0.1.7", "0.1.7")])
def test_a_floor_raised_through_each_clause_fails(ws, fork, now, floor):
    edit(ws / "packages/beta/pyproject.toml", "moxi>=0.1.6,<0.2", now)
    assert raised(ws, fork) == [
        f"packages/beta: project.dependencies: moxi>=0.1.6,<0.2 at the fork, {now} here, "
        f"which raises its floor from 0.1.6 to {floor}; a build leaves floors on other "
        "packages alone and the release sets it (moxi publishing bump); set the floor back "
        "to 0.1.6"]


def test_a_floor_raised_in_an_extra_fails(ws, fork):
    edit(ws / "packages/beta/pyproject.toml", '"moxi-alpha[x]>=0.2"', '"moxi-alpha[x]>=0.2.1"')
    [said] = raised(ws, fork)
    assert said.startswith("packages/beta: project.optional-dependencies.more: "
                           "moxi-alpha[x]>=0.2 at the fork, moxi-alpha[x]>=0.2.1 here, "
                           "which raises its floor from 0.2 to 0.2.1;")


def test_a_requirement_that_gains_a_floor_fails(ws):
    edit(ws / "packages/beta/pyproject.toml", '"moxi-alpha[x]>=0.2"', '"moxi-alpha[x]"')
    fork = commit(ws)
    edit(ws / "packages/beta/pyproject.toml", '"moxi-alpha[x]"', '"moxi-alpha[x]>=0.2"')
    [said] = raised(ws, fork)
    assert said.endswith("which raises its floor from none to 0.2; a build leaves floors "
                         "on other packages alone and the release sets it (moxi publishing "
                         "bump); remove the floor")


@pytest.mark.parametrize("old, new", [
    ("moxi>=0.1.6,<0.2", "moxi>=0.1.5,<0.2"),                # a lowered floor
    ("moxi>=0.1.6,<0.2", "moxi>=0.1.6,<0.3"),                # a changed ceiling
    ('"pytest>=99"', '"pytest>=100", "moxi-alpha>=0.2"'),    # a non-member; a new one
    ("optional-dependencies = { more", "optional-dependencies = { new = "
     '["moxi>=0.1.7"], more'),                               # a new extra
])
def test_what_is_no_raise_passes(ws, fork, old, new):
    edit(ws / "packages/beta/pyproject.toml", old, new)
    assert raised(ws, fork) == []


def test_a_member_new_since_the_fork_is_skipped(ws, fork):
    edit(ws / "pyproject.toml", '"packages/beta"', '"packages/beta", "packages/gamma"')
    member(ws, "gamma", "moxi-gamma", "0.3.0", extra='dependencies = ["moxi>=0.1.7"]\n')
    assert raised(ws, fork) == []


def test_a_release_commit_is_exempt(ws, fork):
    release_alpha(ws)
    edit(ws / "packages/alpha/pyproject.toml", "[project]", "[project]\n"
         'dependencies = ["moxi>=0.1.7"]')
    assert raised(ws, fork) == []


def test_a_release_exempts_only_the_member_it_dates(ws, fork):
    release_alpha(ws)
    edit(ws / "packages/beta/pyproject.toml", "moxi-alpha>=0.2,<0.3", "moxi-alpha>=0.2.1,<0.3")
    [said] = raised(ws, fork)
    assert said.startswith("packages/beta: project.dependencies: moxi-alpha>=0.2,<0.3 at "
                           "the fork, moxi-alpha>=0.2.1,<0.3 here")


def test_no_exemption_when_the_fork_already_dated_that_version(ws):
    edit(ws / "packages/alpha/CHANGELOG.md", "- The first release.\n",
         "- The first release.\n\n## 0.1.9 (2025-12-01)\n\n- Before.\n")
    fork = commit(ws)
    edit(ws / "packages/alpha/pyproject.toml", 'version = "0.2.0"', 'version = "0.1.9"')
    [said] = raised(ws, fork)
    assert said.startswith("packages/alpha: project.version: 0.2.0 at the fork, 0.1.9 here")


def test_the_step_compares_with_the_fork_only_when_given_one(ws, fork):
    edit(ws / "packages/beta/pyproject.toml", "moxi>=0.1.6,<0.2", "moxi>=0.1.7,<0.2")
    assert problems(ws) == []
    found, _ = release.audit(ws, fork=fork)
    assert [p.field for p in found] == ["project.dependencies"]


def test_a_fork_that_can_not_be_read_fails(ws, fork):
    [said] = raised(ws, "0" * 40)
    assert said.startswith("pyproject.toml: tool.uv.workspace.members: the workspace at "
                           "the fork point 000000000000 can't be read")


@pytest.fixture
def released(ws):
    """The fork, and on it the commit `moxi publishing bump` makes for alpha and beta:
    both versions raised, and beta's floors on the core and alpha, in its dependencies
    and its extra. gamma needs the core too, and the run leaves gamma and the core out."""
    edit(ws / "pyproject.toml", '"packages/beta"', '"packages/beta", "packages/gamma"')
    member(ws, "gamma", "moxi-gamma", extra='dependencies = ["moxi>=0.1.6,<0.2"]\n')
    for name in ("alpha", "beta"):
        edit(ws / f"packages/{name}/CHANGELOG.md", "## Unreleased\n",
             "## Unreleased\n\n- next\n")
    fork = commit(ws)
    git(ws, "tag", "-a", "-m", "moxi 0.1.7", "moxi-v0.1.7")
    done = bump(str(ws), ["moxi-alpha", "moxi-beta"], today="2026-02-01", lock=False)
    assert done.code == 0, done.lines
    commit(ws)
    return fork


def test_the_commit_bump_makes_passes_with_the_versions_and_floors_it_raises(ws, released):
    beta = (ws / "packages/beta/pyproject.toml").read_text()
    assert 'version = "0.1.1"' in beta
    assert '"moxi>=0.1.7,<0.2", "moxi-alpha>=0.2.1,<0.3"' in beta
    assert 'more = ["moxi-alpha[x]>=0.2.1"]' in beta
    found, _ = release.audit(ws, fork=released)
    assert [str(problem) for problem in found] == []


def test_a_floor_raised_by_hand_beside_a_release_fails(ws, released):
    edit(ws / "packages/gamma/pyproject.toml", "moxi>=0.1.6,<0.2", "moxi>=0.1.7,<0.2")
    commit(ws)
    found, _ = release.audit(ws, fork=released)
    assert [str(problem) for problem in found] == [
        "packages/gamma: project.dependencies: moxi>=0.1.6,<0.2 at the fork, "
        "moxi>=0.1.7,<0.2 here, which raises its floor from 0.1.6 to 0.1.7; a build leaves "
        "floors on other packages alone and the release sets it (moxi publishing bump); set "
        "the floor back to 0.1.6"]


# -- a CHANGELOG line that lands under a version the target released ----------------------------

@pytest.fixture
def landing(ws):
    """`ws` with the repo's merge rule for CHANGELOGs and a line under alpha's
    `## Unreleased`, committed on main as the fork point; the fork's commit. The work
    tree is left on the branch `build`, at the fork."""
    (ws / ".gitattributes").write_text("packages/*/CHANGELOG.md merge=union\n")
    edit(ws / "packages/alpha/CHANGELOG.md", "## Unreleased\n", "## Unreleased\n\n- landed\n")
    fork = commit(ws)
    git(ws, "checkout", "-q", "-b", "build")
    return fork


def on_main(root: Path, change) -> str:
    """`change(root)` committed on main, the target, past the fork; its commit. The work
    tree is back on `build` after it."""
    git(root, "checkout", "-q", "main")
    change(root)
    target = commit(root)
    git(root, "checkout", "-q", "build")
    return target


def release_alpha_with_bump(root: Path) -> None:
    done = bump(str(root), ["moxi-alpha"], today="2026-02-01", lock=False)
    assert done.code == 0, done.lines


def add_line(root: Path, line: str) -> None:
    """A build's line at the top of alpha's `## Unreleased`."""
    edit(root / "packages/alpha/CHANGELOG.md", "## Unreleased\n\n", f"## Unreleased\n\n{line}\n")


def placed(root: Path, fork: str, target: str | None) -> list[str]:
    found, _ = release.audit(root, fork=fork, target=target)
    return [str(problem) for problem in found]


def test_a_line_that_lands_under_a_version_the_target_released_fails(ws, landing):
    target = on_main(ws, release_alpha_with_bump)
    add_line(ws, "- built")
    commit(ws)
    assert placed(ws, landing, target) == [
        "packages/alpha: CHANGELOG.md: the line '- built' lands under ## 0.2.1 (2026-02-01) "
        f"once merged with the target {target[:12]}, which released that version; the line "
        "belongs under ## Unreleased of the target: merge the target in and move the line up "
        "under its ## Unreleased"]


def test_an_uncommitted_line_that_would_land_under_a_release_fails(ws, landing):
    target = on_main(ws, release_alpha_with_bump)
    add_line(ws, "- built")
    commit(ws)
    add_line(ws, "- not yet committed")
    found = placed(ws, landing, target)
    assert [said.split(" lands under ")[0] for said in found] == [
        "packages/alpha: CHANGELOG.md: the line '- not yet committed'",
        "packages/alpha: CHANGELOG.md: the line '- built'"]
    assert all("lands under ## 0.2.1 (2026-02-01)" in said for said in found)


def test_a_line_beside_another_builds_with_no_release_meanwhile_passes(ws, landing):
    target = on_main(ws, lambda root: add_line(root, "- theirs"))
    add_line(ws, "- built")
    commit(ws)
    assert placed(ws, landing, target) == []


def test_a_release_commit_dates_its_own_heading_and_passes(ws, landing):
    release_alpha_with_bump(ws)
    commit(ws)
    assert placed(ws, landing, landing) == []


def test_with_no_target_the_step_reads_the_tree_as_it_stands(ws, landing):
    on_main(ws, release_alpha_with_bump)
    add_line(ws, "- built")
    commit(ws)
    assert placed(ws, landing, None) == []
    assert placed(ws, landing, "0" * 40) == []
    assert problems(ws) == []


def test_a_line_only_removed_under_a_released_version_passes(ws, landing):
    target = on_main(ws, release_alpha_with_bump)
    edit(ws / "packages/alpha/CHANGELOG.md", "- The first release.\n", "")
    assert placed(ws, landing, target) == []


RELEASED = "## 0.2.0 (2026-01-01)\n\n"


@pytest.mark.parametrize(("old", "new"), [
    ("- The first release.", "- The first one."),
    ("- The first release.", "- The first release,\n  now told in two lines."),
    ("- The first release.\n", "- The first release.\n  With a word on Windows.\n"),
    ("- The first release.", "- The first one.\n- An entry beside the corrected one."),
], ids=["changed", "wrapped", "gone on with", "doubtful"])
def test_a_line_corrected_under_a_released_version_passes(ws, landing, old, new):
    target = on_main(ws, release_alpha_with_bump)
    edit(ws / "packages/alpha/CHANGELOG.md", old, new)
    assert placed(ws, landing, target) == []
    assert placed(ws, landing, landing) == []


def test_a_line_moved_between_released_versions_passes(ws, landing):
    log = ws / "packages/alpha/CHANGELOG.md"
    older = "\n## 0.1.9 (2025-12-01)\n\n- Older.\n"
    target = on_main(ws, lambda root: edit(log, "- The first release.\n",
                                           f"- The first release.\n{older}"))
    git(ws, "merge", "-q", "--ff-only", "main")
    edit(log, "- The first release.\n", "- Another line.\n")
    edit(log, "- Older.\n", "- Older.\n\n- The first release.\n")
    assert placed(ws, target, target) == []


def test_a_correction_both_sides_made_passes(ws, landing):
    def correct(root, words):
        edit(root / "packages/alpha/CHANGELOG.md", "- The first release.", words)

    target = on_main(ws, lambda root: correct(root, "- Their words."))
    correct(ws, "- Our words.")
    assert placed(ws, landing, target) == []


@pytest.mark.parametrize("line", ["- added", "A paragraph added."])
def test_an_entry_added_under_a_released_version_fails(ws, landing, line):
    edit(ws / "packages/alpha/CHANGELOG.md", RELEASED, f"{RELEASED}{line}\n\n")
    [said] = placed(ws, landing, landing)
    assert said.startswith(f"packages/alpha: CHANGELOG.md: the line {line!r} lands under "
                           "## 0.2.0 (2026-01-01)")
