"""The release step: the catalogue, the ranges between members, and the metadata PyPI
shows. Each test builds a small workspace in tmp, one that passes, and breaks one thing."""

from __future__ import annotations

from pathlib import Path

import pytest

from moxi_dev import release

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
        f"# Changelog\n\n## {version} (2026-01-01)\n\n- The first release.\n")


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
        "\"Moxi_Beta\" and a one-line summary, and raise the catalogue's version"]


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
        "packages/alpha: CHANGELOG.md: missing; add one whose first entry is headed "
        "## 0.2.0 (<date>)"]


def test_a_changelog_behind_the_version_fails(ws):
    edit(ws / "packages/alpha/pyproject.toml", 'version = "0.2.0"', 'version = "0.2.1"')
    assert problems(ws) == [
        "packages/alpha: CHANGELOG.md: its first version heading is 0.2.0, but "
        "project.version is 0.2.1; add an entry headed ## 0.2.1 (<date>) above the rest, "
        "or set the version the changelog names"]


def test_a_changelog_with_no_version_heading_fails(ws):
    (ws / "packages/alpha/CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n")
    [said] = problems(ws)
    assert said.startswith("packages/alpha: CHANGELOG.md: has no version heading")


@pytest.mark.parametrize("heading", ["## [0.2.0] - 2026-01-01", "## v0.2.0", "### 0.2.0"])
def test_the_first_version_heading_is_read_past_others(ws, heading):
    (ws / "packages/alpha/CHANGELOG.md").write_text(
        f"# Changelog\n\n## Unreleased\n\n```\n## 9.9.9\n```\n\n{heading}\n\n## 0.1.0\n")
    assert problems(ws) == []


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


def test_the_heading_reader_and_the_scheme_are_publishings():
    from moxi_publishing import tags

    assert release.tags is tags
    assert release._first_version_heading("## Unreleased\n\n## 1.2 (2026-01-01)\n") == "1.2"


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
