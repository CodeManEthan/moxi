"""Release tags and the tag gate: the scheme read against members, CHANGELOG headings, the
workspace at a commit, and each of the gate's seven checks both ways, with GitHub and the
package index faked."""

from __future__ import annotations

import hashlib
import json

import pytest
from conftest import fake_web, git, member_toml, release_files, write

from moxi_publishing import tags


def head(repo, rev="HEAD"):
    return git(repo, "rev-parse", rev).stdout.strip()


def where(main_ref="refs/remotes/origin/main", github="operator/proj-a"):
    return tags.Where(main_ref, "main", github)


def run_gate(repo, fake, name, *, rev="HEAD", annotated=True, **kwargs):
    """Make tag `name` at `rev` and run the gate on it."""
    git(repo, "tag", *(["-a", "-m", name] if annotated else []), name, rev)
    return tags.gate(tags.repo_git(str(repo)), name, where=kwargs.pop("where", where()),
                     tag_object=head(repo, f"refs/tags/{name}"), web=fake_web(fake),
                     **kwargs)


def failed(verdict, number, text):
    bad = {c.number: c.said for c in verdict.checks if not c.passed}
    assert number in bad, verdict.lines()
    assert text in bad[number], bad[number]
    assert not verdict.passed


# -- the scheme -----------------------------------------------------------------------------

@pytest.mark.parametrize("name, want", [
    ("proj-a-v0.1.0", ("proj-a", "0.1.0")),
    ("proj-a-extra-v0.2.0", ("proj-a-extra", "0.2.0")),
    ("proj-a-v1.0rc1", ("proj-a", "1.0rc1")),
    ("proj-a-v01.0", None),
    ("proj-a-v1.0-rc1", None),
    ("proj-a-vnext", None),
    ("proj-b-v1.0", None),
    ("v0.1.1", None),
])
def test_a_tag_is_read_against_the_members_by_longest_prefix(name, want):
    assert tags.parse_tag(name, {"proj-a", "proj-a-extra"}) == want


def test_the_tag_name_is_the_distribution_and_the_version():
    assert tags.tag_name("proj-a", "0.1.0") == "proj-a-v0.1.0"


# -- CHANGELOG headings ---------------------------------------------------------------------

def test_the_first_version_heading_and_its_date():
    text = ("# Changelog\n\n## Unreleased\n\n```\n## 9.9.9 (2026-01-01)\n```\n\n"
            "## 0.1.0 (2026-01-05)\n\n- First.\n")
    heading = tags.first_version_heading(text)
    assert (heading.version, heading.date, heading.number) == ("0.1.0", "2026-01-05", 9)
    assert tags.first_version_heading("## 0.1.0 (unreleased)\n").date is None
    assert tags.first_version_heading("## 0.1.0\n").date is None
    assert tags.first_version_heading("## Unreleased\n- x\n") is None


def test_a_section_runs_to_the_next_heading_of_its_level():
    text = ("## 0.2.0 (2026-01-06)\n\n- New.\n\n### Fixed\n\n- A fix.\n\n"
            "## 0.1.0 (2026-01-05)\n\n- First.\n")
    assert tags.changelog_section(text, "0.2.0") == "- New.\n\n### Fixed\n\n- A fix."
    assert tags.changelog_section(text, "0.1") == "- First."
    assert tags.changelog_section(text, "0.3.0") is None


# -- the CHANGELOG reader -------------------------------------------------------------------

def versions(headings):
    return [h.version for h in headings]


def test_the_changelog_reader_reads_a_swept_changelog():
    text = ("# Changelog\n\n## Unreleased\n\n- Newer.\n\n### Fixed\n\n- A fix.\n\n"
            "## 0.1.4 (2026-11-08)\n\n- Released.\n")
    read = tags.read_changelog(text)
    assert read.unreleased == (3,)
    assert read.section == "- Newer.\n\n### Fixed\n\n- A fix."
    assert read.undated == ()
    assert (read.newest.version, read.newest.date) == ("0.1.4", "2026-11-08")
    assert read.dated("0.1.4") is read.newest


def test_the_changelog_reader_reads_an_unswept_changelog():
    text = ("# Changelog\n\n## 0.1.6 (unreleased)\n\n- Six.\n\n## 0.1.5 (unreleased)\n\n"
            "- Five.\n\n## 0.1.4 (2026-11-08)\n\n- Released.\n")
    read = tags.read_changelog(text)
    assert read.unreleased == () and read.section is None
    assert versions(read.undated) == ["0.1.6", "0.1.5"]
    assert read.newest.version == "0.1.4"
    assert read.dated("0.1.6") is None


def test_the_changelog_reader_reads_a_changelog_with_no_unreleased_heading():
    text = "# Changelog\n\n## [Unreleased]\n\n- Spelled another way.\n\n```\n## Unreleased\n```\n"
    read = tags.read_changelog(text)
    assert read.unreleased == () and read.section is None
    assert read.undated == () and read.newest is None


def test_the_changelog_reader_names_each_of_two_unreleased_headings():
    text = ("## Unreleased\n\n- One side.\n\n## Unreleased\n\n- The other side.\n\n"
            "## 0.2.0 (2026-01-06)\n\n- Two.\n")
    read = tags.read_changelog(text)
    assert read.unreleased == (1, 5)
    assert read.section == "- One side."


def test_the_changelog_reader_finds_an_unreleased_heading_below_a_version_heading():
    text = ("## 0.2.1 (unreleased)\n\n- Old style.\n\n## Unreleased \n\n- New style.\n\n"
            "## 0.2.0 (2026-01-06)\n\n- Two.\n")
    read = tags.read_changelog(text)
    assert read.unreleased == (5,)
    assert read.section == "- New style."
    assert [h.number for h in read.undated] == [1]
    assert read.undated[0].number < read.unreleased[0] < read.newest.number


def test_the_changelog_reader_with_no_dated_heading_takes_every_version_heading():
    text = "## Unreleased\n\n## 0.1.1\n\n- One.\n\n## 0.1.0 (unreleased)\n\n- Zero.\n"
    read = tags.read_changelog(text)
    assert read.section == ""
    assert versions(read.undated) == ["0.1.1", "0.1.0"]
    assert read.newest is None


def test_the_changelog_reader_leaves_history_below_the_newest_dated_heading():
    text = ("## Unreleased\n\n- New.\n\n## 0.2.5 (2026-02-01)\n\n- Five.\n\n"
            "## 0.2.0 to 0.2.4 (2026-01-01)\n\n- Several.\n\n## 0.1.7\n\n- Old undated.\n\n"
            "## 0.1.6 (2025-12-01)\n\n- Six.\n")
    read = tags.read_changelog(text)
    assert read.undated == ()
    assert read.newest.version == "0.2.5"
    assert versions(read.headings) == ["0.2.5", "0.2.0", "0.1.7", "0.1.6"]
    assert read.dated("0.1.6").number == 17
    assert read.dated("0.1.7") is None


# -- the floor reader -----------------------------------------------------------------------

@pytest.mark.parametrize("text, floor, other", [
    ("proj-a>=0.1.4", "0.1.4", False),
    ("proj-a>0.1.4", "0.1.4", True),
    ("proj-a==0.1.4", "0.1.4", True),
    ("proj-a==0.2.*", "0.2", True),
    ("proj-a~=0.1.4", "0.1.4", True),
    ("proj-a>=0.1.2,>0.1.4,<0.2", "0.1.4", True),
    ("proj-a>=0.1.10,>=0.1.9,<0.2", "0.1.10", False),
    ("proj-a<0.2", None, False),
    ("proj-a", None, False),
    ("proj-a[extra]>=0.1.4,<0.2; python_version >= '3.12'", "0.1.4", False),
    ("proj-a!=0.1.5", None, True),
    ("proj-a<=0.2", None, True),
])
def test_the_floor_reader_takes_the_highest_floor_clause(text, floor, other):
    assert tags.requirement_floor(text) == tags.Floor(floor, has_other_clause=other)


def test_the_floor_reader_takes_a_parsed_requirement_and_refuses_bad_text():
    from packaging.requirements import Requirement

    assert tags.requirement_floor(Requirement("proj-a>=1.0")).version == "1.0"
    with pytest.raises(tags.ReleaseError, match="can't be read"):
        tags.requirement_floor("proj-a>=>1")


@pytest.mark.parametrize("before, after, raised", [
    ("proj-a>=0.1.4", "proj-a>=0.1.5", True),
    ("proj-a>=0.1.4", "proj-a>=0.1.10", True),
    ("proj-a", "proj-a>=0.1", True),
    ("proj-a<0.2", "proj-a>=0.1,<0.2", True),
    ("proj-a>=0.1.5", "proj-a>=0.1.4", False),
    ("proj-a>=0.1.4", "proj-a>=0.1.4,<0.3", False),
    ("proj-a>=0.1.4", "proj-a", False),
    ("proj-a", "proj-a", False),
])
def test_a_floor_raises_another_only_when_higher_and_none_is_lowest(before, after, raised):
    assert tags.requirement_floor(after).raises(tags.requirement_floor(before)) is raised


# -- the workspace at a commit --------------------------------------------------------------

def test_the_workspace_is_read_at_the_commit_not_the_work_tree(repo):
    release_files(repo, not_ready=["proj-a"])
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "The workspace")
    write(repo, "packages/a/pyproject.toml", member_toml("proj-a", "9.9.9"))
    ws = tags.workspace(tags.repo_git(str(repo)), head(repo))
    assert sorted(ws.members) == ["proj-a", "proj-a-extra"]
    assert ws.members["proj-a"].version == "0.1.0"
    assert ws.members["proj-a-extra"].file("CHANGELOG.md") == "packages/a-extra/CHANGELOG.md"
    assert ws.not_ready() == {"proj-a"}
    assert ws.setting("check-job") == "linux"


def test_a_root_package_is_its_own_member_and_globs_are_read(repo):
    write(repo, "pyproject.toml", member_toml("Proj_A", "1.0"))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "One package")
    ws = tags.workspace(tags.repo_git(str(repo)), head(repo))
    assert list(ws.members) == ["proj-a"] and ws.members["proj-a"].path == "."
    assert ws.members["proj-a"].file("CHANGELOG.md") == "CHANGELOG.md"
    write(repo, "pyproject.toml", '[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    write(repo, "packages/one/pyproject.toml", member_toml("one", "1.0"))
    write(repo, "packages/docs/README.md", "not a package\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Globbed")
    assert list(tags.workspace(tags.repo_git(str(repo)), head(repo)).members) == ["one"]


def test_a_bad_not_ready_list_is_an_error(repo):
    write(repo, "pyproject.toml", '[project]\nname = "x"\n[tool.moxi-publishing]\n'
                                  'not-ready = "x"\n')
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Bad")
    ws = tags.workspace(tags.repo_git(str(repo)), head(repo))
    with pytest.raises(tags.ReleaseError, match="not-ready"):
        ws.not_ready()


@pytest.mark.parametrize("line, want", [
    (None, frozenset()),
    ("excusable-systems = []\n", frozenset()),
    ('excusable-systems = ["windows"]\n', frozenset({"windows"})),
    ('excusable-systems = ["macos", "windows", "linux"]\n',
     frozenset({"linux", "macos", "windows"})),
])
def test_the_excusable_systems_are_none_unless_set(repo, line, want):
    release_files(repo)
    if line:
        with (repo / "pyproject.toml").open("a") as fh:
            fh.write(line)
    assert tags.work_tree_workspace(str(repo)).excusable_systems() == want


@pytest.mark.parametrize("value", ['"windows"', '["Windows"]', '["ubuntu-latest"]',
                                   '["windows", 1]', '[""]'])
def test_excusable_systems_outside_linux_macos_and_windows_is_an_error(repo, value):
    release_files(repo)
    with (repo / "pyproject.toml").open("a") as fh:
        fh.write(f"excusable-systems = {value}\n")
    with pytest.raises(tags.ReleaseError,
                       match="excusable-systems is not a list of systems from linux, macos, "
                             "windows"):
        tags.work_tree_workspace(str(repo)).excusable_systems()


# -- the release reader ---------------------------------------------------------------------

@pytest.fixture
def tagged_repo(repo):
    """`repo` with `proj-a` and `proj-a-extra` committed, `proj-a` tagged at 0.1.0."""
    release_files(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "The workspace")
    git(repo, "tag", "-a", "-m", "proj-a 0.1.0", "proj-a-v0.1.0")
    return repo


def test_the_release_reader_gives_the_commit_of_the_tag_at_the_version(tagged_repo):
    tagged = head(tagged_repo)
    git(tagged_repo, "commit", "-q", "--allow-empty", "-m", "Later")
    run = tags.repo_git(str(tagged_repo))
    assert tags.release_commit(run, "proj-a", "0.1.0") == tagged != head(tagged_repo)
    assert tags.release_commit(run, "Proj_A", "0.1.0.0") is None
    assert tags.release_commit(run, "proj-a", "0.1") is None


def test_the_release_reader_finds_no_release_at_another_version(tagged_repo):
    assert tags.release_commit(tags.repo_git(str(tagged_repo)), "proj-a", "0.1.1") is None


def test_the_release_reader_does_not_take_a_member_whose_name_prefixes_anothers(tagged_repo):
    git(tagged_repo, "tag", "-a", "-m", "extra", "proj-a-extra-v0.2.0")
    run = tags.repo_git(str(tagged_repo))
    assert tags.release_commit(run, "proj-a-extra", "0.2.0") == head(tagged_repo)
    assert tags.release_commit(run, "proj-a", "extra-v0.2.0") is None
    assert tags.release_commit(run, "proj-a", "0.2.0") is None
    assert tags.release_commit(run, "proj-a-extra", "0.1.0") is None


def test_the_release_reader_finds_nothing_without_a_tag_or_with_a_lightweight_one(repo):
    release_files(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Dated, never tagged")
    run = tags.repo_git(str(repo))
    assert tags.release_commit(run, "proj-a", "0.1.0") is None
    git(repo, "tag", "proj-a-v0.1.0")
    assert tags.release_commit(run, "proj-a", "0.1.0") is None


# -- the gate -------------------------------------------------------------------------------

def test_a_release_tag_on_green_main_passes_every_check(released_repo, fake):
    verdict = run_gate(released_repo, fake, "proj-a-extra-v0.2.0")
    assert verdict.passed, verdict.lines()
    assert [c.number for c in verdict.checks] == [1, 2, 3, 4, 5, 6, 7]
    assert (verdict.dist, verdict.version) == ("proj-a-extra", "0.2.0")
    assert any("extra more" in note for note in verdict.notes)


def test_check_1_wants_an_annotated_tag_of_the_members_version(released_repo, fake):
    failed(run_gate(released_repo, fake, "proj-a-v0.1.0", annotated=False), 1,
           "lightweight")
    failed(run_gate(released_repo, fake, "proj-a-v0.1.1"), 1, "is 0.1.0, not 0.1.1")
    failed(run_gate(released_repo, fake, "proj-b-v0.1.0"), 1, "names no member")
    tree = head(released_repo, "HEAD^{tree}")
    git(released_repo, "tag", "-a", "-m", "tree", "proj-a-v0.1.2", tree)
    verdict = tags.gate(tags.repo_git(str(released_repo)), "proj-a-v0.1.2", where=where(),
                        tag_object=head(released_repo, "refs/tags/proj-a-v0.1.2"),
                        web=fake_web(fake))
    failed(verdict, 1, "peels to a tree")


def test_check_1_without_the_tag_reads_the_name_it_will_make(released_repo, fake):
    verdict = tags.gate(tags.repo_git(str(released_repo)), "proj-a-v0.1.0", where=where(),
                        commit=head(released_repo), web=fake_web(fake))
    assert verdict.passed, verdict.lines()


@pytest.mark.parametrize("heading", ["## 0.1.0 (unreleased)", "## 0.1.0", "## 0.0.9 (2026-01-01)"])
def test_check_2_wants_the_version_dated_as_the_first_heading(repo, remote, fake, heading):
    release_files(repo, a_heading=heading)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Undated")
    git(repo, "push", "-q", "origin", "main")
    fake.green(head(repo))
    verdict = run_gate(repo, fake, "proj-a-v0.1.0")
    failed(verdict, 2, "first version heading")
    failed(verdict, 2, "(moxi publishing bump writes it)")


def test_check_2_says_to_date_by_hand_a_changelog_bump_can_not_date(repo, remote, fake):
    release_files(repo, a_heading="## 0.1.0 (unreleased)")
    path = repo / "packages" / "a" / "CHANGELOG.md"
    path.write_text(path.read_text(encoding="utf-8").replace("## Unreleased\n\n", ""),
                    encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Undated")
    git(repo, "push", "-q", "origin", "main")
    fake.green(head(repo))
    failed(run_gate(repo, fake, "proj-a-v0.1.0"), 2,
           "must be ## 0.1.0 (YYYY-MM-DD), dated (date it by hand: "
           "packages/a/CHANGELOG.md has no ## Unreleased heading")


def test_check_2_refuses_the_version_headed_twice(repo, remote, fake):
    # A merge kept both sides' heading for the version, each over its own lines.
    release_files(repo)
    path = repo / "packages" / "a" / "CHANGELOG.md"
    path.write_text(path.read_text(encoding="utf-8").replace(
        "## 0.0.9", "## 0.1.0 (2026-01-05)\n\n- Theirs.\n\n## 0.0.9"), encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Twice")
    git(repo, "push", "-q", "origin", "main")
    fake.green(head(repo))
    failed(run_gate(repo, fake, "proj-a-v0.1.0"), 2,
           "packages/a/CHANGELOG.md heads 0.1.0 on lines 5, 13; join them into one "
           "section, or the release notes carry only the first")


def test_check_3_wants_main_and_its_check_green(released_repo, fake):
    repo = released_repo
    fake.runs.clear()
    failed(run_gate(repo, fake, "proj-a-v0.1.0"), 3, "no successful run")
    git(repo, "tag", "-d", "proj-a-v0.1.0")
    fake.green(head(repo), conclusion="failure")
    failed(run_gate(repo, fake, "proj-a-v0.1.0"), 3, "no successful run")
    git(repo, "tag", "-d", "proj-a-v0.1.0")
    fake.runs.clear()
    fake.green(head(repo), job="linux (3.12)")
    assert run_gate(repo, fake, "proj-a-v0.1.0").passed
    git(repo, "tag", "-d", "proj-a-v0.1.0")
    failed(run_gate(repo, fake, "proj-a-v0.1.0", where=where(github=None)), 3,
           "no GitHub repo")
    git(repo, "tag", "-d", "proj-a-v0.1.0")
    failed(run_gate(repo, fake, "proj-a-v0.1.0", where=where("refs/remotes/origin/gone")),
           3, "fetch first")


@pytest.mark.parametrize("event, branch", [("pull_request", "main"), ("push", "topic"),
                                           ("workflow_dispatch", "main")])
def test_check_3_wants_the_run_from_a_push_to_main(released_repo, fake, event, branch):
    repo = released_repo
    fake.runs.clear()
    fake.green(head(repo), event=event, branch=branch)
    failed(run_gate(repo, fake, "proj-a-v0.1.0"), 3, "no successful run from a push to main")
    asked = [q for path, q in zip(fake.asked, fake.queries) if path.endswith("/runs")]
    assert asked and all("event=push" in q and "branch=main" in q for q in asked)


def test_check_3_refuses_a_branch_commit_a_merge_brought_into_main(released_repo, fake):
    repo = released_repo
    git(repo, "switch", "-q", "-c", "topic")
    write(repo, "packages/a/notes.md", "a branch line\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "On the branch")
    side = head(repo)
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge topic", "topic")
    git(repo, "push", "-q", "origin", "main")
    fake.green(side)
    fake.green(head(repo))
    failed(run_gate(repo, fake, "proj-a-v0.1.0", rev=side), 3, "first-parent line")
    git(repo, "tag", "-d", "proj-a-v0.1.0")
    assert run_gate(repo, fake, "proj-a-v0.1.0").passed


def test_check_3_wants_the_named_job_and_says_which_key_is_missing(repo, remote, fake):
    release_files(repo)
    text = (repo / "pyproject.toml").read_text().replace('check-job = "linux"\n', "")
    write(repo, "pyproject.toml", text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "No job")
    git(repo, "push", "-q", "origin", "main")
    fake.green(head(repo))
    failed(run_gate(repo, fake, "proj-a-v0.1.0"), 3, "has no check-job")


def full_notes(verdict):
    return [n for n in verdict.notes if n.startswith("ci.yml's ")]


def test_check_3_notes_each_full_job_that_passed(released_repo, fake):
    verdict = run_gate(released_repo, fake, "proj-a-v0.1.0")
    assert verdict.passed, verdict.lines()
    sha = head(released_repo)[:12]
    assert full_notes(verdict) == [f"ci.yml's other (windows-latest) at {sha}: success",
                                   f"ci.yml's secrets-windows at {sha}: success"]


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "skipped", "timed_out",
                                        "neutral"])
def test_check_3_refuses_a_full_job_that_did_not_pass(released_repo, fake, conclusion):
    fake.runs.clear()
    fake.full_jobs = ["secrets-windows"]
    fake.green(head(released_repo))
    fake.green(head(released_repo), "other (windows-latest)", conclusion)
    verdict = run_gate(released_repo, fake, "proj-a-v0.1.0")
    failed(verdict, 3, f"linux passed on a push to main at {head(released_repo)[:12]}, but "
                       f"other (windows-latest) concluded {conclusion}")
    assert "wait for it" not in verdict.checks[2].said
    assert f"other (windows-latest) at {head(released_repo)[:12]}: {conclusion}" in \
        "\n".join(full_notes(verdict))


def test_check_3_waits_for_a_full_job_still_running(released_repo, fake):
    fake.runs.clear()
    fake.full_jobs = ["secrets-windows"]
    fake.green(head(released_repo))
    fake.green(head(released_repo), "other (windows-latest)", None)
    verdict = run_gate(released_repo, fake, "proj-a-v0.1.0")
    failed(verdict, 3, "but other (windows-latest) is in_progress; wait for it")
    assert any(n.endswith("other (windows-latest) at "
                          f"{head(released_repo)[:12]}: in_progress")
               for n in full_notes(verdict))


def main_runs(fake, commit, *jobs_of_each):
    """Set the runs from a push to main at `commit`, one per list of (job, conclusion)."""
    fake.runs[commit] = [{"event": "push", "branch": "main", "jobs": list(jobs)}
                         for jobs in jobs_of_each]


@pytest.mark.parametrize("name, missing", [
    ("secrets-windows (extra)", "secrets-windows"),
    ("other (windows-latest, x)", "other (windows-latest)"),
    ("other", "other (windows-latest)"),
])
def test_check_3_matches_a_full_job_by_its_exact_name(released_repo, fake, name, missing):
    full = {"other (windows-latest)", "secrets-windows"}
    main_runs(fake, head(released_repo), [("linux", "success"), (name, "success")] + [
        (other, "success") for other in sorted(full - {missing})])
    verdict = run_gate(released_repo, fake, "proj-a-v0.1.0")
    failed(verdict, 3, f"no job is named {missing!r}")
    assert any(n.endswith(f"{missing} at {head(released_repo)[:12]}: no such job")
               for n in full_notes(verdict))


@pytest.mark.parametrize("first, second", [("success", "failure"), ("failure", "success")])
def test_check_3_wants_every_job_that_shares_a_full_jobs_name_to_pass(released_repo, fake,
                                                                      first, second):
    main_runs(fake, head(released_repo), [
        ("linux", "success"), ("other (windows-latest)", "success"),
        ("secrets-windows", first), ("secrets-windows", second)])
    verdict = run_gate(released_repo, fake, "proj-a-v0.1.0")
    failed(verdict, 3, "secrets-windows concluded failure")
    sha = head(released_repo)[:12]
    assert [n for n in full_notes(verdict) if "secrets-windows" in n] == [
        f"ci.yml's secrets-windows at {sha}: {first}",
        f"ci.yml's secrets-windows at {sha}: {second}"]


@pytest.mark.parametrize("before, after", [("failure", "success"), ("success", "failure")])
def test_check_3_reads_each_jobs_latest_attempt(released_repo, fake, before, after):
    full = [("linux", "success"), ("other (windows-latest)", "success")]
    main_runs(fake, head(released_repo), full + [("secrets-windows", after)])
    fake.runs[head(released_repo)][0]["earlier"] = [full + [("secrets-windows", before)]]
    verdict = run_gate(released_repo, fake, "proj-a-v0.1.0")
    sha = head(released_repo)[:12]
    assert [n for n in full_notes(verdict) if "secrets-windows" in n] == [
        f"ci.yml's secrets-windows at {sha}: {after}"]
    if after == "success":
        assert verdict.passed, verdict.lines()
    else:
        failed(verdict, 3, "secrets-windows concluded failure")


def test_check_3_reads_the_full_jobs_of_mains_own_run(released_repo, fake):
    fake.runs.clear()
    fake.full_jobs = []
    fake.green(head(released_repo))
    for name in ("other (windows-latest)", "secrets-windows"):
        fake.green(head(released_repo), name, branch="ci-full/main")
    failed(run_gate(released_repo, fake, "proj-a-v0.1.0"), 3,
           "no job is named 'other (windows-latest)'; no job is named 'secrets-windows'")


def test_check_3_counts_the_run_whose_full_jobs_passed(released_repo, fake):
    passed = [("linux", "success"), ("other (windows-latest)", "success"),
              ("secrets-windows", "success")]
    red = [passed[0], ("other (windows-latest)", "failure"), passed[2]]
    main_runs(fake, head(released_repo), red, passed)
    verdict = run_gate(released_repo, fake, "proj-a-v0.1.0")
    assert verdict.passed, verdict.lines()
    assert all(n.endswith(": success") for n in full_notes(verdict))
    git(released_repo, "tag", "-d", "proj-a-v0.1.0")
    main_runs(fake, head(released_repo), red)
    failed(run_gate(released_repo, fake, "proj-a-v0.1.0"), 3,
           "other (windows-latest) concluded failure")


@pytest.mark.parametrize(("other_jobs", "pages"), [(80, 2), (97, 2), (117, 3)])
def test_check_3_reads_every_page_of_a_runs_jobs(released_repo, fake, other_jobs, pages):
    jobs = [(f"other-{n}", "success") for n in range(other_jobs)] + [
        ("linux", "success"),
        ("other (windows-latest)", "success"),
        ("secrets-windows", "success"),
    ]
    main_runs(fake, head(released_repo), jobs)
    verdict = run_gate(released_repo, fake, "proj-a-v0.1.0")
    assert verdict.passed, verdict.lines()
    assert sum(query.startswith("per_page=50&page=") for query in fake.queries) == pages


def test_check_3_reads_a_run_on_the_second_page(released_repo, fake):
    passed = [("linux", "success"), ("other (windows-latest)", "success"),
              ("secrets-windows", "success")]
    wrong = [("linux", "failure")]
    main_runs(fake, head(released_repo), *(wrong for _ in range(50)), passed)
    verdict = run_gate(released_repo, fake, "proj-a-v0.1.0")
    assert verdict.passed, verdict.lines()
    assert any(query.endswith("per_page=50&page=2") for query in fake.queries)


def test_github_paging_refuses_a_list_beyond_its_fixed_page_cap():
    class TooMany(tags.Web):
        def __init__(self):
            super().__init__(github_api="http://github.example.test")
            self.asked = []

        def fetch(self, url, headers):
            self.asked.append(url)
            answer = {"total_count": 1_000_000, "jobs": [{}] * tags.GITHUB_PAGE_ITEMS}
            return 200, json.dumps(answer).encode()

    web = TooMany()
    with pytest.raises(tags.ReleaseError, match="page 1 reports more than 1,000 items"):
        web.github_pages("/repos/operator/proj-a/actions/runs/7/jobs", "jobs",
                         "the jobs of run 7")
    assert len(web.asked) == 1


@pytest.mark.parametrize("status", [404, 500])
def test_check_3_refuses_a_failed_later_jobs_page(released_repo, fake, status):
    jobs = [(f"other-{n}", "success") for n in range(50)] + [
        ("linux", "success"),
        ("other (windows-latest)", "success"),
        ("secrets-windows", "success"),
    ]
    main_runs(fake, head(released_repo), jobs)
    prefix = f"/repos/operator/proj-a/actions/runs/{head(released_repo)}-0/jobs"
    fake.page_errors[(prefix, 2)] = status
    failed(run_gate(released_repo, fake, "proj-a-v0.1.0"), 3,
           f"the jobs of run {head(released_repo)}-0 page 2 can't be read: HTTP {status}")


@pytest.mark.parametrize("line, says", [
    (None, "has no full-jobs, so nothing says which jobs beside linux"),
    ("full-jobs = []\n", "has no full-jobs, so nothing says which jobs beside linux"),
    ('full-jobs = "secrets-windows"\n', "full-jobs is not a list of job names"),
    ('full-jobs = ["secrets-windows", ""]\n', "full-jobs is not a list of job names"),
])
def test_check_3_refuses_a_missing_or_bad_full_jobs(repo, remote, fake, line, says):
    release_files(repo)
    text = (repo / "pyproject.toml").read_text()
    kept = [x for x in text.splitlines(keepends=True) if not x.startswith("full-jobs")]
    write(repo, "pyproject.toml", "".join(kept) + (line or ""))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Full jobs")
    git(repo, "push", "-q", "origin", "main")
    fake.green(head(repo))
    failed(run_gate(repo, fake, "proj-a-v0.1.0"), 3, says)


def excusable_repo(repo, fake, value):
    """`repo`'s release workspace with `excusable-systems = value`, pushed, its run green."""
    release_files(repo)
    with (repo / "pyproject.toml").open("a") as fh:
        fh.write(f"excusable-systems = {value}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Excusable systems")
    git(repo, "push", "-q", "origin", "main")
    fake.green(head(repo))
    fake.publish("proj-a", "0.0.9")


def test_check_3_refuses_a_bad_excusable_systems(repo, remote, fake):
    excusable_repo(repo, fake, '["mac"]')
    failed(run_gate(repo, fake, "proj-a-v0.1.0"), 3, "excusable-systems is not a list")


def test_check_3_passes_a_green_run_with_excusable_systems_set(repo, remote, fake):
    excusable_repo(repo, fake, '["macos", "windows"]')
    verdict = run_gate(repo, fake, "proj-a-v0.1.0")
    assert verdict.passed, verdict.lines()


# -- check 3's excused jobs -------------------------------------------------------------------

@pytest.mark.parametrize("labels, systems", [
    (["ubuntu-latest"], {"linux"}),
    (["ubuntu-latest", "ubuntu-24.04"], {"linux"}),
    (["windows-2022"], {"windows"}),
    (["macos-14"], {"macos"}),
    (["macos-latest-xlarge", "macos-15"], {"macos"}),
    (["self-hosted", "Linux", "X64"], {"linux"}),
    (["self-hosted", "WINDOWS", "X64"], {"windows"}),
    (["self-hosted", "macOS", "ARM64"], {"macos"}),
    (["self-hosted", "linux", "ubuntu-22.04"], {"linux"}),
    (["self-hosted", "gpu"], set()),
    (["ubuntu-latest", "windows-latest"], {"linux", "windows"}),
    ([], set()),
    (None, set()),
    ("ubuntu-latest", set()),
])
def test_the_runner_labels_name_the_jobs_system(labels, systems):
    job = {"name": "web"} if labels is None else {"name": "web", "labels": labels}
    assert tags.runner_systems(job) == systems


def test_the_excuses_are_the_excused_lines_that_end_the_message():
    message = ("proj-a 0.1.0\n\n- First.\nExcused: web (inside the section)\n- Last.\n\n"
               "Excused: other (windows-latest) (test_launch is flaky (see #12))\n"
               "Excused: secrets-windows (a timeout)\n"
               "Excused: nothing-like-it (no such job)\n"
               "Excused: secrets-windows (said twice)\n\n")
    names = ["web", "other", "other (windows-latest)", "secrets-windows"]
    assert tags.read_excuses(message, names) == (
        {"other (windows-latest)": "test_launch is flaky (see #12)",
         "secrets-windows": "a timeout"},
        ["Excused: nothing-like-it (no such job)"])
    assert tags.read_excuses("proj-a 0.1.0\n\nExcused: web ()\n", names) == (
        {}, ["Excused: web ()"])
    assert tags.excused_line("web", "a flake") == "Excused: web (a flake)"


def excused_gate(repo, fake, *excuses, name="proj-a-v0.1.0", section="- First.\n"):
    """Make tag `name` at HEAD, its message ending with an `Excused` line per (job, reason)
    in `excuses`, and run the gate on it."""
    message = f"{name}\n\n{section}\n" + "".join(
        tags.excused_line(job, reason) + "\n" for job, reason in excuses)
    git(repo, "tag", "-a", "--cleanup=verbatim", "-m", message, name)
    return tags.gate(tags.repo_git(str(repo)), name, where=where(),
                     tag_object=head(repo, f"refs/tags/{name}"), web=fake_web(fake))


def red_run(repo, fake, job="other (windows-latest)", conclusion="failure"):
    """The run at HEAD with `check-job` and every `full-jobs` job but `job` green."""
    fake.runs.clear()
    fake.full_jobs = [n for n in fake.full_jobs if n != job]
    fake.green(head(repo))
    fake.green(head(repo), job, conclusion)


def test_check_3_takes_an_excused_job_on_an_excusable_system(repo, remote, fake):
    excusable_repo(repo, fake, '["macos", "windows"]')
    red_run(repo, fake)
    verdict = excused_gate(repo, fake, ("other (windows-latest)", "test_launch is flaky"))
    assert verdict.passed, verdict.lines()
    assert verdict.excused == {"other (windows-latest)": "test_launch is flaky"}
    assert "2 jobs full-jobs names passed, or 1 of them were excused," in \
        verdict.checks[2].said


def test_check_3_takes_an_excused_job_on_a_self_hosted_runner(repo, remote, fake):
    excusable_repo(repo, fake, '["windows"]')
    red_run(repo, fake, "secrets-windows", "timed_out")
    fake.labels["secrets-windows"] = ["self-hosted", "Windows", "X64"]
    verdict = excused_gate(repo, fake, ("secrets-windows", "a timeout"))
    assert verdict.passed, verdict.lines()


def test_check_3_refuses_an_excuse_with_the_setting_left_out(repo, remote, fake):
    release_files(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "No setting")
    git(repo, "push", "-q", "origin", "main")
    red_run(repo, fake)
    failed(excused_gate(repo, fake, ("other (windows-latest)", "flaky")), 3,
           "other (windows-latest) concluded failure, and its excuse is refused: it ran on "
           "windows, and excusable-systems names none")


def test_check_3_reads_the_system_from_the_labels_not_the_name(repo, remote, fake):
    excusable_repo(repo, fake, '["macos", "windows"]')
    red_run(repo, fake, "secrets-windows")
    fake.labels["secrets-windows"] = ["ubuntu-latest", "ubuntu-24.04"]
    failed(excused_gate(repo, fake, ("secrets-windows", "flaky")), 3,
           "its excuse is refused: it ran on linux, and excusable-systems names macos, "
           "windows")


@pytest.mark.parametrize("labels, says", [
    (["self-hosted", "gpu"], "its runner labels (self-hosted, gpu) name no system"),
    ([], "its runner labels (none) name no system"),
    (["self-hosted", "Linux", "windows-latest"],
     "its runner labels (self-hosted, Linux, windows-latest) name more than one system "
     "(linux, windows)"),
])
def test_check_3_refuses_an_excuse_whose_labels_name_no_one_system(repo, remote, fake,
                                                                  labels, says):
    excusable_repo(repo, fake, '["linux", "macos", "windows"]')
    red_run(repo, fake)
    fake.labels["other (windows-latest)"] = labels
    failed(excused_gate(repo, fake, ("other (windows-latest)", "flaky")), 3, says)


def test_check_3_never_excuses_a_job_missing_from_the_run(repo, remote, fake):
    excusable_repo(repo, fake, '["windows"]')
    fake.runs.clear()
    fake.full_jobs = ["secrets-windows"]
    fake.green(head(repo))
    failed(excused_gate(repo, fake, ("other (windows-latest)", "unrun")), 3,
           "no job is named 'other (windows-latest)'; a job missing from the run can't be "
           "excused, only a rerun runs it")


def test_check_3_never_excuses_a_job_still_running(repo, remote, fake):
    excusable_repo(repo, fake, '["windows"]')
    red_run(repo, fake, conclusion=None)
    failed(excused_gate(repo, fake, ("other (windows-latest)", "slow")), 3,
           "other (windows-latest) is in_progress; wait for it")


def test_check_3_never_excuses_check_job(repo, remote, fake):
    release_files(repo)
    text = (repo / "pyproject.toml").read_text()
    text = "".join(x for x in text.splitlines(keepends=True) if not x.startswith("full-jobs"))
    write(repo, "pyproject.toml", text + 'full-jobs = ["linux (windows)"]\n'
                                         'excusable-systems = ["linux", "windows"]\n')
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "A check-job leg in full-jobs")
    git(repo, "push", "-q", "origin", "main")
    fake.full_jobs = []
    red_run(repo, fake, "linux (windows)")
    failed(excused_gate(repo, fake, ("linux (windows)", "flaky")), 3,
           "linux (windows) concluded failure, and its excuse is refused: check-job is never "
           "excusable")


def test_check_3_refuses_a_failed_job_the_tag_does_not_excuse(repo, remote, fake):
    excusable_repo(repo, fake, '["windows"]')
    red_run(repo, fake)
    verdict = excused_gate(repo, fake, ("secrets-windows", "it passed anyway"),
                           section="Excused: other (windows-latest) (not at the end)\n- x.\n")
    failed(verdict, 3, "other (windows-latest) concluded failure")
    assert verdict.excused == {}


def test_check_3_notes_an_excused_line_that_names_no_full_job(repo, remote, fake):
    excusable_repo(repo, fake, '["windows"]')
    verdict = excused_gate(repo, fake, ("windows-only", "no such job"))
    assert verdict.passed, verdict.lines()
    assert "'Excused: windows-only (no such job)' names no full-jobs job, so it excuses " \
        "nothing" in verdict.notes


def test_the_excuses_are_read_from_a_signed_tags_message_without_its_signature(repo):
    write(repo, "a.txt", "a\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "A")
    obj = git(repo, "mktag", stdin_data=(
        f"object {head(repo)}\ntype commit\ntag t\ntagger T <t@example.test> 0 +0000\n\n"
        "t\n\nExcused: web (flaky)\n-----BEGIN PGP SIGNATURE-----\n\nabc\n"
        "-----END PGP SIGNATURE-----\n")).stdout.strip()
    message = tags.tag_object_message(tags.repo_git(str(repo)), obj)
    assert message == "t\n\nExcused: web (flaky)\n"
    assert tags.read_excuses(message, ["web"]) == ({"web": "flaky"}, [])
    assert tags.tag_object_message(tags.repo_git(str(repo)), head(repo)) == ""


@pytest.mark.parametrize(("message", "kept"), [
    (b"t\n", b"t\n"),
    (b"-----BEGIN SSH SIGNATURE-----\nabc\n", b""),
    (b"t\n-----BEGIN PGP MESSAGE-----\nabc\n", b"t\n"),
    (b"t\nsee -----BEGIN PGP SIGNATURE-----\n", b"t\nsee -----BEGIN PGP SIGNATURE-----\n"),
    (b"t\n-----BEGIN PGP SIGNATURE----- in a note\nExcused: web (flaky)\n"
     b"-----BEGIN SIGNED MESSAGE-----\nabc\n",
     b"t\n-----BEGIN PGP SIGNATURE----- in a note\nExcused: web (flaky)\n"),
])
def test_a_signature_is_cut_at_the_last_line_starting_one_as_git_cuts_it(message, kept):
    assert tags.without_signature(message) == kept


def test_a_signed_tags_excuses_are_read_past_a_line_in_its_text_starting_a_signature(repo):
    write(repo, "a.txt", "a\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "A")
    text = ("t\n\n- Quote:\n-----BEGIN PGP SIGNATURE-----\n\nExcused: web (flaky)\n")
    obj = git(repo, "mktag", stdin_data=(
        f"object {head(repo)}\ntype commit\ntag t\ntagger T <t@example.test> 0 +0000\n\n"
        f"{text}-----BEGIN PGP SIGNATURE-----\n\nabc\n-----END PGP SIGNATURE-----\n"
    )).stdout.strip()
    message = tags.tag_object_message(tags.repo_git(str(repo)), obj)
    assert message == text
    assert tags.read_excuses(message, ["web"]) == ({"web": "flaky"}, [])


def test_check_4_refuses_a_package_on_the_not_ready_list(repo, remote, fake):
    release_files(repo, not_ready=["proj-a"])
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Not ready")
    git(repo, "push", "-q", "origin", "main")
    fake.green(head(repo))
    failed(run_gate(repo, fake, "proj-a-v0.1.0"), 4, "not-ready")


def ready_lists(repo, fake, not_ready, ready):
    """Commit the release workspace with both lists, push it and make its check green."""
    release_files(repo, not_ready=not_ready)
    with (repo / "pyproject.toml").open("a") as fh:
        fh.write(f"ready = {ready!r}\n".replace("'", '"'))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Lists")
    git(repo, "push", "-q", "origin", "main")
    fake.green(head(repo))
    fake.publish("proj-a", "0.0.9")


@pytest.mark.parametrize("not_ready, ready, says", [
    ([], ["proj-a-extra"], "on neither [tool.moxi-publishing] not-ready nor ready"),
    (["proj-a"], ["proj-a", "proj-a-extra"], "on both [tool.moxi-publishing] not-ready "
                                             "and ready"),
])
def test_check_4_counts_a_member_missing_from_the_ready_list_as_not_ready(
        repo, remote, fake, not_ready, ready, says):
    ready_lists(repo, fake, not_ready, ready)
    verdict = run_gate(repo, fake, "proj-a-v0.1.0")
    failed(verdict, 4, says)
    failed(verdict, 4, "put it on not-ready until it is confirmed")


def test_check_4_passes_a_member_on_the_ready_list_only(repo, remote, fake):
    ready_lists(repo, fake, ["proj-a-extra"], ["proj-a"])
    verdict = run_gate(repo, fake, "proj-a-v0.1.0")
    assert verdict.passed, verdict.lines()


def check_4(verdict):
    return next(c for c in verdict.checks if c.number == 4)


@pytest.mark.parametrize("not_ready, ready, passed", [
    (["proj-a"], None, False),
    ([], None, True),
    ([], ["proj-a-extra"], False),
    (["proj-a"], ["proj-a", "proj-a-extra"], False),
    (["proj-a-extra"], ["proj-a"], True),
])
def test_the_ready_reader_says_what_check_4_says(repo, remote, fake, not_ready, ready,
                                                  passed):
    if ready is None:
        release_files(repo, not_ready=not_ready)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "Not ready")
    else:
        ready_lists(repo, fake, not_ready, ready)
    check = check_4(run_gate(repo, fake, "proj-a-v0.1.0"))
    why = tags.why_not_ready(tags.workspace(tags.repo_git(str(repo)), head(repo)), "proj-a")
    assert check.passed is passed
    assert why == (None if passed else check.said)


def test_the_ready_reader_names_the_work_tree_and_reads_any_spelling(repo):
    release_files(repo, not_ready=["proj-a"])
    ws = tags.work_tree_workspace(str(repo))
    assert tags.why_not_ready(ws, "Proj_A") == (
        "proj-a is on [tool.moxi-publishing] not-ready in the work tree; it leaves the list "
        "once confirmed")
    assert tags.why_not_ready(ws, "proj-a-extra") is None


def test_unlisted_names_members_on_neither_or_both_and_nothing_without_ready(repo):
    release_files(repo, not_ready=["proj-a"])
    ws = tags.work_tree_workspace(str(repo))
    assert ws.unlisted() == {}
    with (repo / "pyproject.toml").open("a") as fh:
        fh.write('ready = ["proj-a"]\n')
    assert tags.work_tree_workspace(str(repo)).unlisted() == {
        "proj-a": "on both [tool.moxi-publishing] not-ready and ready",
        "proj-a-extra": "on neither [tool.moxi-publishing] not-ready nor ready"}


def test_check_5_wants_a_published_sibling_the_requirement_admits(released_repo, fake):
    fake.index.clear()
    failed(run_gate(released_repo, fake, "proj-a-extra-v0.2.0"), 5, "proj-a>=0.0.9")
    git(released_repo, "tag", "-d", "proj-a-extra-v0.2.0")
    fake.publish("proj-a", "0.0.9", yanked=True)
    failed(run_gate(released_repo, fake, "proj-a-extra-v0.2.0"), 5, "release those first")


def test_check_6_wants_the_version_new_or_held_as_this_builds_files(released_repo, fake,
                                                                     tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "proj_a-0.1.0.tar.gz").write_bytes(b"sdist bytes")
    (dist / "proj_a-0.1.0-py3-none-any.whl").write_bytes(b"wheel bytes")
    fake.publish("proj-a", "0.1.0", sha256=hashlib.sha256(b"sdist bytes").hexdigest())
    failed(run_gate(released_repo, fake, "proj-a-v0.1.0"), 6, "used up")
    git(released_repo, "tag", "-d", "proj-a-v0.1.0")
    verdict = run_gate(released_repo, fake, "proj-a-v0.1.0", artifact=str(dist))
    assert verdict.passed, verdict.lines()
    assert "publishing skips those" in verdict.checks[5].said
    git(released_repo, "tag", "-d", "proj-a-v0.1.0")
    assert run_gate(released_repo, fake, "proj-a-v0.1.0", files_checked_later=True).passed
    git(released_repo, "tag", "-d", "proj-a-v0.1.0")
    fake.publish("proj-a", "0.1.0", sha256="1" * 64, filename="other.whl")
    failed(run_gate(released_repo, fake, "proj-a-v0.1.0", artifact=str(dist)), 6,
           "other.whl")


def test_a_read_that_fails_refuses_its_check_and_names_it(released_repo, fake):
    fake.broken.add("/pypi/proj-a-extra/0.2.0")
    failed(run_gate(released_repo, fake, "proj-a-extra-v0.2.0"), 6,
           "the index's page of proj-a-extra 0.2.0 can't be read: HTTP 500")


@pytest.fixture
def core_repo(repo, remote, fake):
    """A workspace whose one member is the core, holding a catalogue."""
    write(repo, "pyproject.toml", '[tool.uv.workspace]\nmembers = ["packages/moxi", '
          '"packages/proj-b"]\n[tool.moxi-publishing]\ncheck-workflow = "ci.yml"\n'
          'check-job = "linux"\nfull-jobs = ["secrets-windows"]\n')
    write(repo, "packages/moxi/pyproject.toml", member_toml("moxi", "0.2.0"))
    write(repo, "packages/moxi/CHANGELOG.md", "## 0.2.0 (2026-01-07)\n\n- Core.\n")
    write(repo, "packages/proj-b/pyproject.toml", member_toml("moxi-proj-b", "0.1.0"))
    write(repo, "packages/moxi/src/moxi/catalogue.toml",
          'version = 1\n[[module]]\nname = "proj-b"\ndistribution = "moxi-proj-b"\n'
          'summary = "B."\n')
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Core")
    git(repo, "push", "-q", "origin", "main")
    fake.green(head(repo))
    return repo


def test_check_7_holds_the_cores_catalogue_to_released_versions(core_repo, fake):
    failed(run_gate(core_repo, fake, "moxi-v0.2.0"), 7, "moxi-proj-b")
    git(core_repo, "tag", "-d", "moxi-v0.2.0")
    fake.publish("moxi-proj-b", "0.1.0")
    failed(run_gate(core_repo, fake, "moxi-v0.2.0"), 7, "no released version")
    git(core_repo, "tag", "-d", "moxi-v0.2.0")
    fake.tags.append("moxi-proj-b-v0.1.0")
    assert run_gate(core_repo, fake, "moxi-v0.2.0").passed


def test_check_7_lets_an_entry_marked_unreleased_pass(core_repo, fake):
    path = core_repo / "packages/moxi/src/moxi/catalogue.toml"
    write(core_repo, "packages/moxi/src/moxi/catalogue.toml",
          path.read_text() + "unreleased = true\n")
    git(core_repo, "commit", "-q", "-am", "Unreleased")
    git(core_repo, "push", "-q", "origin", "main")
    fake.green(head(core_repo))
    assert run_gate(core_repo, fake, "moxi-v0.2.0").passed


def test_the_token_goes_only_to_githubs_own_api():
    seen = {}

    class Web(tags.Web):
        def fetch(self, url, headers):
            seen[url] = headers
            return 200, b"{}"

    Web(token="secret-value").github("/repos/o/r", "it")
    Web(github_api="http://github.example.test", token="secret-value").github("/repos/o/r", "it")
    assert seen["https://api.github.com/repos/o/r"]["Authorization"] == "Bearer secret-value"
    assert "Authorization" not in seen["http://github.example.test/repos/o/r"]
