"""The drift rule: whether the target's move under a build since its verdict owes one more
re-check, read on built histories, and its line in `show` and the round note."""

from __future__ import annotations

import pytest

from moxi_rounds import bookkeeping, builds, drift, log, opening, showing, state, verdicts
from moxi_rounds.gitreads import Git

ROUND = "proj-a/a-round"


@pytest.fixture
def built(git_repo, tmp_path, capsys):
    """`proj-a` rooted at the test's git repo, its round in the `fix` flow, and B1 on the
    branch `work` commissioned to `coder` with `work.txt` and a change to `README` made
    on it. Returns `(round folder, the repo, the worktree's repo)`."""
    from moxi import cli
    from moxi_rounds import commissioning

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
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
    tree.commit("work.txt", "the work")
    tree.commit("README", "a placeholder repo, built on")
    capsys.readouterr()
    return round_dir, git_repo, tree


def verify(round_dir, head, *, name="build-report.md"):
    """Record a publishable report of B1 read at `head`, written as `name`."""
    path = round_dir / name
    path.write_text(f"# {name}\n\n```toml rounds\n" + "\n".join([
        'kind = "build"', 'switches = "none"', 'verdict = "publishable"', 'pass = "full"', 'by = "critic"',
        'model = "a-model"', 'stage = "B1"', f'head = "{head}"']) + "\n```\n",
        encoding="utf-8")
    return verdicts.record(ROUND, path, by="critic")


def drift_now(round_dir, repo) -> drift.Drift:
    """B1's drift at its tip as git reads it now."""
    from moxi_rounds import open_builds

    round_state = state.fold(log.read(log.round_log(round_dir)))
    [build] = builds.builds(round_state)
    now = open_builds.of_round(ROUND, ["proj-a"])["B1"]
    read = drift.of_build(round_state, build, now.status, Git(repo.root),
                          settings=_settings())
    assert read is not None
    return read


def _settings():
    from moxi_rounds import settings

    return settings.load()


def test_a_target_that_has_not_moved_reads_nothing_more(built):
    round_dir, repo, tree = built
    verify(round_dir, tree.rev())

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.moved) == (drift.NOT_MOVED, False, 0)
    assert "target has not moved under B1" in showing.as_text(showing.show(ROUND))


def test_a_target_that_moved_apart_from_the_build_owes_no_recheck(built):
    round_dir, repo, tree = built
    verify(round_dir, tree.rev())
    repo.commit("other.txt")
    repo.commit("more.txt")

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.moved, read.meeting) == (drift.APART, False, 2, ())
    assert "target moved 2 commits under B1; 0 paths meet\n" in showing.as_text(
        showing.show(ROUND))


def test_a_target_that_changed_a_path_of_the_build_owes_a_recheck(built):
    round_dir, repo, tree = built
    verdict_base = repo.rev("main")
    verify(round_dir, tree.rev())
    repo.commit("README", "a placeholder repo, changed on main")
    moved_to = repo.rev("main")

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.meeting) == (drift.OWED, True, ("README",))
    assert read.ranges == {"target": f"{verdict_base}..{moved_to}",
                           "build": f"{verdict_base}..{tree.rev()}"}
    assert ("target moved 1 commit under B1; 1 path meets: re-check owed"
            in showing.as_text(showing.show(ROUND)))


def test_a_fix_made_after_the_verdict_is_among_the_build_s_paths(built):
    round_dir, repo, tree = built
    verify(round_dir, tree.rev())
    tree.commit("fix.txt", "a fix after the verdict")
    repo.commit("fix.txt", "the same name changed on main")

    read = drift_now(round_dir, repo)

    assert read.owed and read.meeting == ("fix.txt",)


def test_a_file_the_target_renamed_meets_the_build_under_its_old_name(built):
    round_dir, repo, tree = built
    verify(round_dir, tree.rev())
    repo.git("mv", "README", "README.md")
    repo.git("commit", "-q", "-m", "rename the readme")

    read = drift_now(round_dir, repo)

    assert read.owed and read.meeting == ("README",)


@pytest.mark.parametrize("path", ["uv.lock", "packages/a-package/package-lock.json"])
def test_a_lockfile_the_target_changed_owes_a_recheck_where_no_path_meets(built, path):
    round_dir, repo, tree = built
    verify(round_dir, tree.rev())
    repo.commit(path, "a lock")

    read = drift_now(round_dir, repo)

    assert (read.owed, read.meeting, read.shared) == (True, (), (path,))
    assert ("target moved 1 commit under B1; 0 paths meet, 1 shared path changed: "
            "re-check owed" in showing.as_text(showing.show(ROUND)))


def test_a_repo_s_own_shared_paths_add_to_the_lockfiles(built, write_config):
    round_dir, repo, tree = built
    write_config("""
        [projects.proj-a]
        shared_paths = ["schema/*.sql"]
    """)
    verify(round_dir, tree.rev())
    repo.commit("schema/tables.sql", "a table")
    repo.commit("deeper/schema/tables.sql", "not under the glob")

    read = drift_now(round_dir, repo)

    assert read.shared == ("schema/tables.sql",)
    assert drift.shared_globs(_settings(), "proj-a")[-1] == "schema/*.sql"


def test_the_target_merged_into_the_branch_apart_from_the_build_counts_as_verified(built):
    round_dir, repo, tree = built
    read_at = tree.rev()
    verify(round_dir, read_at)
    repo.commit("other.txt")
    merge = tree.merge("main")

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.merged_in) == (drift.MERGED_IN, False, True)
    assert set(read.covered) == {merge, repo.rev("main")}
    assert "1 commit under B1; 0 paths meet, merged into the branch\n" in (
        showing.as_text(showing.show(ROUND)))


def test_a_commit_after_the_verdict_beside_a_merge_of_the_target_owes_a_recheck(built):
    round_dir, repo, tree = built
    verify(round_dir, tree.rev())
    repo.commit("other.txt")
    tree.merge("main")
    fix = tree.commit("fix.txt", "a fix after the verdict")

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.covered) == (drift.OWED, True, ())
    assert f"is no merge of the target ({fix[:12]})" in read.why
    assert (f"target moved 1 commit under B1; 0 paths meet, merged into the branch: "
            f"re-check owed: {read.why}\n") in showing.as_text(showing.show(ROUND))


def test_a_merge_of_the_target_that_changes_a_shared_path_owes_a_recheck(built):
    round_dir, repo, tree = built
    verify(round_dir, tree.rev())
    repo.commit("uv.lock", "a lock")
    tree.merge("main")

    read = drift_now(round_dir, repo)

    assert read.owed and read.merged_in and read.shared == ("uv.lock",)
    assert "the merge changes 1 path of the build or shared (uv.lock)" in read.why


def test_the_target_moved_again_after_its_merge_into_the_branch_is_still_read(built):
    round_dir, repo, tree = built
    verify(round_dir, tree.rev())
    repo.commit("other.txt")
    tree.merge("main")
    repo.commit("README", "a placeholder repo, changed on main")

    read = drift_now(round_dir, repo)

    assert read.owed and read.meeting == ("README",)


def test_a_recheck_at_a_tip_that_holds_the_target_reads_as_not_moved(built):
    round_dir, repo, tree = built
    verify(round_dir, tree.rev())
    repo.commit("README", "a placeholder repo, changed on main")
    tree.git("merge", "-q", "--no-ff", "--no-edit", "-X", "theirs", "main")
    verify(round_dir, tree.rev(), name="recheck.md")

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed) == (drift.NOT_MOVED, False)


def test_a_verdict_with_no_single_merge_base_owes_the_recheck(git_repo):
    head = git_repo.rev()

    read = drift.read(Git(git_repo.root), head=head, merge_base=None, tip=head,
                      target_before=head, globs=drift.LOCKFILES)

    assert read.owed and "no single merge-base" in read.why
    assert drift.line("B1", read.data()).endswith(": re-check owed")


def test_a_verdict_head_git_does_not_hold_owes_the_recheck(git_repo):
    first = git_repo.rev()
    moved = git_repo.commit("other.txt")

    read = drift.read(Git(git_repo.root), head="e" * 40, merge_base=first, tip=moved,
                      target_before=moved, globs=())

    assert read.owed and f"does not hold {'e' * 12}" in read.why


@pytest.mark.parametrize("path, glob, shared", [
    ("uv.lock", "uv.lock", True),
    ("packages/a-package/uv.lock", "uv.lock", True),
    ("uv.lock.bak", "uv.lock", False),
    ("schema/tables.sql", "schema/*.sql", True),
    ("deeper/schema/tables.sql", "schema/*.sql", False),
    ("locks/a.lock", "*.lock", True),
])
def test_a_glob_without_a_slash_matches_a_path_s_last_part(path, glob, shared):
    assert drift.is_shared(path, [glob]) is shared


def test_show_s_data_and_the_round_note_carry_the_drift(built):
    round_dir, repo, tree = built
    verify(round_dir, tree.rev())
    repo.commit("README", "a placeholder repo, changed on main")
    # Any write to the round writes its note again with what git reads then.
    verify(round_dir, tree.rev(), name="second.md")

    [row] = showing.data(showing.show(ROUND))["builds"]
    note = (round_dir / "round-note.md").read_text(encoding="utf-8")

    assert row["drift"]["owed"] is True
    assert row["drift"]["meeting"] == ["README"]
    assert "target moved 1 commit under B1; 1 path meets: re-check owed" in note


def test_a_build_with_no_verdict_shows_no_drift(built):
    _round_dir, repo, _tree = built
    repo.commit("README", "a placeholder repo, changed on main")

    [row] = showing.data(showing.show(ROUND))["builds"]

    assert row["drift"] is None
    assert "under B1" not in showing.as_text(showing.show(ROUND))



def test_next_names_the_drift_pass_and_both_ranges_once_the_target_is_merged_in(built):
    from moxi_rounds import next_step

    round_dir, repo, tree = built
    verify(round_dir, tree.rev())
    repo.commit("README", "a placeholder repo, changed on main")
    tree.git("merge", "-q", "--no-ff", "--no-commit", "-X", "ours", "main")
    (tree.root / "README").write_text("both\n", encoding="utf-8")
    tree.git("add", "README")
    tree.git("commit", "-q", "--no-edit")
    read = drift_now(round_dir, repo)

    said = next_step.read(ROUND)
    [group] = said["groups"]
    text = next_step.as_text(said)

    assert (group["step"], group["pass"], group["ranges"]) == (
        "verify-build", "drift", read.ranges)
    assert f"pass:  drift: {read.why}" in text
    assert (f"reads: the target's change {read.ranges['target']}; the build's diff "
            f"{read.ranges['build']}") in text


def test_next_names_no_drift_pass_while_the_target_has_not_moved(built):
    from moxi_rounds import next_step

    round_dir, _repo, tree = built
    verify(round_dir, tree.rev())
    tree.commit("fix.txt", "a fix after the verdict")

    [group] = next_step.read(ROUND)["groups"]

    assert group["step"] == "verify-build" and "pass" not in group


# -- the project's bookkeeping files --------------------------------------------------------

LEDGER = "docs/ledger.tsv"


def ignoring(write_config, *globs, shared=(), version_only=()):
    """Give `proj-a` the bookkeeping globs `globs` and version-only paths
    `version_only`, and the shared_paths `shared`."""
    write_config("[projects.proj-a]\n"
                 f"shared_paths = [{', '.join(repr(one) for one in shared)}]\n"
                 "[projects.proj-a.bookkeeping]\n"
                 f"paths = [{', '.join(repr(one) for one in globs)}]\n"
                 f"version_only = [{', '.join(repr(one) for one in version_only)}]\n")


def merge_main(tree, **written):
    """Merge `main` into the branch checked out with one merge commit, each path of
    `written` holding its text there (a clash or an edit the merge itself makes); gives
    the merge."""
    tree.git("merge", "-q", "--no-ff", "--no-commit", "-X", "ours", "main")
    for path, text in written.items():
        target = tree.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        tree.git("add", "--", path)
    tree.git("commit", "-q", "--no-edit")
    return tree.rev()


def test_an_ignored_path_both_sides_changed_owes_no_recheck(built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER)
    tree.commit(LEDGER, "a build row")
    verify(round_dir, tree.rev())
    repo.commit(LEDGER, "a row on main")

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.meeting, read.ignored) == (
        drift.APART, False, (), (LEDGER,))
    assert bookkeeping.table(_settings(), "proj-a")["paths"] == [LEDGER]
    assert read.bookkeeping_meeting == (LEDGER,)
    assert read.data()["ignored"] == read.data()["bookkeeping_meeting"] == [LEDGER]
    assert showing.data(showing.show(ROUND))["builds"][0]["drift"]["ignored"] == [LEDGER]
    assert "target moved 1 commit under B1; 0 paths meet, 1 ignored path changed\n" in (
        showing.as_text(showing.show(ROUND)))


def test_a_generated_path_both_sides_changed_owes_no_recheck_and_sources_still_count(
        built, write_config):
    round_dir, repo, tree = built
    write_config("[projects.proj-a]\nbookkeeping = { paths = [\"docs/ledger.tsv\"] }\n"
                 'generated_files = { paths = ["web/out/*"], commands = ["make web"] }\n')
    tree.commit("web/src/a.ts", "the build's source")
    tree.commit("web/out/stamp.txt", "the build's stamp")
    verify(round_dir, tree.rev())
    repo.commit("web/src/b.ts", "main's source")
    repo.commit("web/out/stamp.txt", "main's stamp")

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.meeting, read.ignored) == (
        drift.APART, False, (), ("web/out/stamp.txt",))
    assert drift.generated_globs(_settings(), "proj-a") == ("web/out/*",)
    assert read.bookkeeping_meeting == ()
    repo.commit("web/src/a.ts", "main's change to the build's source")
    assert drift_now(round_dir, repo).meeting == ("web/src/a.ts",)


def test_an_ignored_path_beside_one_that_meets_still_owes_the_recheck(built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER)
    tree.commit(LEDGER, "a build row")
    verify(round_dir, tree.rev())
    repo.commit(LEDGER, "a row on main")
    repo.commit("README", "a placeholder repo, changed on main")

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.meeting, read.ignored) == (
        drift.OWED, True, ("README",), (LEDGER,))
    assert ("target moved 2 commits under B1; 1 path meets, 1 ignored path changed: "
            "re-check owed\n") in showing.as_text(showing.show(ROUND))


def test_an_ignore_glob_without_a_slash_matches_a_last_part_and_one_with_a_whole_path(
        built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, "*.rows", LEDGER)
    for path in ("a/b/x.rows", "deeper/docs/ledger.tsv"):
        tree.commit(path, "a build row")
    verify(round_dir, tree.rev())
    for path in ("a/b/x.rows", "deeper/docs/ledger.tsv"):
        repo.commit(path, "a row on main")

    read = drift_now(round_dir, repo)

    assert read.owed
    assert (read.meeting, read.ignored) == (("deeper/docs/ledger.tsv",), ("a/b/x.rows",))


@pytest.mark.parametrize("globs, owed", [((LEDGER,), True), ((LEDGER, "uv.lock"), False)])
def test_a_lockfile_counts_unless_the_bookkeeping_globs_name_it(built, write_config, globs,
                                                           owed):
    round_dir, repo, tree = built
    ignoring(write_config, *globs)
    verify(round_dir, tree.rev())
    repo.commit("uv.lock", "a lock")

    read = drift_now(round_dir, repo)

    assert read.owed is owed
    assert (read.shared, read.ignored) == ((("uv.lock",), ()) if owed else ((), ("uv.lock",)))


def test_a_lockfile_both_sides_changed_off_the_bookkeeping_globs_owes_the_recheck(
        built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER)
    tree.commit("uv.lock", "the build's lock")
    verify(round_dir, tree.rev())
    repo.commit("uv.lock", "main's lock")

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.meeting, read.shared, read.ignored) == (
        drift.OWED, True, ("uv.lock",), ("uv.lock",), ())


def test_a_path_both_shared_and_ignored_is_ignored(built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, "schema/*.sql", shared=["schema/*.sql"])
    verify(round_dir, tree.rev())
    repo.commit("schema/tables.sql", "a table")

    read = drift_now(round_dir, repo)

    assert (read.owed, read.shared, read.ignored) == (False, (), ("schema/tables.sql",))


def test_a_merge_of_the_target_that_changes_only_an_ignored_build_path_counts_as_verified(
        built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER)
    tree.commit(LEDGER, "a build row")
    verify(round_dir, tree.rev())
    repo.commit(LEDGER, "a row on main")
    merge = merge_main(tree, **{LEDGER: "a build row\na row on main\n"})

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.merged_in, read.ignored) == (
        drift.MERGED_IN, False, True, (LEDGER,))
    assert set(read.covered) == {merge, repo.rev("main")}
    assert ("target moved 1 commit under B1; 0 paths meet, 1 ignored path changed, "
            "merged into the branch\n") in showing.as_text(showing.show(ROUND))


def test_a_merge_of_the_target_that_changes_an_ignored_and_a_build_path_owes_the_recheck(
        built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER)
    tree.commit(LEDGER, "a build row")
    verify(round_dir, tree.rev())
    repo.commit(LEDGER, "a row on main")
    repo.commit("README", "a placeholder repo, changed on main")
    merge_main(tree, **{LEDGER: "a build row\na row on main\n", "README": "both\n"})

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.covered) == (drift.OWED, True, ())
    assert (read.meeting, read.ignored) == (("README",), (LEDGER,))
    assert "the merge changes 1 path of the build or shared (README)" in read.why


def test_a_merge_that_adds_to_an_ignored_path_the_target_never_changed_counts(
        built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER)
    tree.commit(LEDGER, "a build row")
    verify(round_dir, tree.rev())
    repo.commit("other.txt")
    merge = merge_main(tree, **{LEDGER: "a build row\na row the merge adds\n"})

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.meeting, read.ignored) == (
        drift.MERGED_IN, False, (), (LEDGER,))
    assert set(read.covered) == {merge, repo.rev("main")}


def test_a_merge_that_also_edits_a_build_path_the_target_never_changed_owes_the_recheck(
        built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER)
    tree.commit(LEDGER, "a build row")
    verify(round_dir, tree.rev())
    repo.commit(LEDGER, "a row on main")
    merge_main(tree, **{LEDGER: "a build row\na row on main\n",
                        "work.txt": "the work, edited in the merge\n"})

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.meeting, read.covered) == (drift.OWED, True, (), ())
    assert read.why.endswith("the merge changes 1 path of the build or shared (work.txt)")
    assert LEDGER not in read.why


def test_the_line_names_shared_then_ignored_then_the_merge(built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER)
    tree.commit(LEDGER, "a build row")
    verify(round_dir, tree.rev())
    repo.commit(LEDGER, "a row on main")
    repo.commit("uv.lock", "a lock")
    merge_main(tree, **{LEDGER: "a build row\na row on main\n"})

    read = drift_now(round_dir, repo)

    assert (read.shared, read.ignored, read.merged_in) == (("uv.lock",), (LEDGER,), True)
    assert drift.line("B1", read.data()) == (
        "target moved 2 commits under B1; 0 paths meet, 1 shared path changed, "
        "1 ignored path changed, merged into the branch: re-check owed")


def test_with_no_ignored_path_the_line_and_data_read_as_before(built):
    round_dir, repo, tree = built
    verify(round_dir, tree.rev())
    repo.commit("other.txt")

    read = drift_now(round_dir, repo)

    assert read.ignored == () and read.data()["ignored"] == []
    assert drift.line("B1", read.data()) == "target moved 1 commit under B1; 0 paths meet"


# -- version-only paths, read on each side ---------------------------------------------------

LOCK = """\
version = 1

[[package]]
name = "alpha"
version = "0.1.0"

[[package]]
name = "beta"
version = "0.2.0"
dependencies = [
    { name = "alpha" },
]"""
BUMPED = LOCK.replace('"0.1.0"', '"0.1.1"')
ADDED = LOCK.replace('{ name = "alpha" },', '{ name = "alpha" },\n    { name = "gamma" },')


def locked(round_dir, repo, tree):
    """Commit `LOCK` on main, merge main into the branch and verify its tip, so the
    lockfile is at the verdict's `B0` and on both sides of it."""
    repo.commit("uv.lock", LOCK)
    tree.git("merge", "-q", "--no-edit", "main")
    verify(round_dir, tree.rev())


@pytest.mark.parametrize("text, owed", [(BUMPED, False), (ADDED, True)])
def test_a_version_only_lockfile_on_the_target_leaves_the_shared_count(
        built, write_config, text, owed):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER, version_only=["uv.lock"])
    locked(round_dir, repo, tree)
    repo.commit("uv.lock", text)

    read = drift_now(round_dir, repo)

    assert (read.owed, read.shared, read.ignored) == (
        (True, ("uv.lock",), ()) if owed else (False, (), ("uv.lock",)))
    assert read.bookkeeping_meeting == ()


def test_a_lockfile_version_only_on_the_build_side_leaves_the_meeting_not_the_shared_count(
        built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER, version_only=["uv.lock"])
    locked(round_dir, repo, tree)
    tree.commit("uv.lock", BUMPED)
    verify(round_dir, tree.rev(), name="second-report.md")
    repo.commit("uv.lock", ADDED)

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.meeting, read.shared) == (
        drift.OWED, True, (), ("uv.lock",))
    assert read.bookkeeping_meeting == ("uv.lock",)


def test_a_lockfile_version_only_on_both_sides_is_a_bookkeeping_meeting(
        built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER, version_only=["uv.lock"])
    locked(round_dir, repo, tree)
    tree.commit("uv.lock", BUMPED)
    verify(round_dir, tree.rev(), name="second-report.md")
    repo.commit("uv.lock", LOCK.replace('"0.2.0"', '"0.2.1"'))

    read = drift_now(round_dir, repo)

    assert (read.rule, read.owed, read.meeting, read.shared) == (drift.APART, False, (), ())
    assert read.ignored == read.bookkeeping_meeting == ("uv.lock",)
    assert read.trial is None


@pytest.mark.parametrize("text, owed", [(BUMPED, False), (ADDED, True)])
def test_a_merge_of_the_target_bringing_a_version_only_lockfile_counts_as_verified(
        built, write_config, text, owed):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER, version_only=["uv.lock"])
    locked(round_dir, repo, tree)
    repo.commit("uv.lock", text)
    merge_main(tree)

    read = drift_now(round_dir, repo)

    assert (read.merged_in, read.owed) == (True, owed)
    assert (read.rule == drift.MERGED_IN) is not owed
    if not owed:
        assert read.ignored == ("uv.lock",)


def test_a_version_only_path_left_out_of_the_table_counts(built, write_config):
    round_dir, repo, tree = built
    ignoring(write_config, LEDGER)
    locked(round_dir, repo, tree)
    repo.commit("uv.lock", BUMPED)

    read = drift_now(round_dir, repo)

    assert (read.owed, read.shared, read.ignored) == (True, ("uv.lock",), ())


# -- the legacy drift_ignore ---------------------------------------------------------------

def test_a_legacy_drift_ignore_is_read_as_more_bookkeeping_globs(built, write_config):
    round_dir, repo, tree = built
    write_config("[projects.proj-a]\ndrift_ignore = [\"docs/ledger.tsv\"]\n"
                 "bookkeeping = { paths = [\"*.rows\"] }\n")
    tree.commit(LEDGER, "a build row")
    tree.commit("x.rows", "a build row")
    verify(round_dir, tree.rev())
    repo.commit(LEDGER, "a row on main")
    repo.commit("x.rows", "a row on main")

    read = drift_now(round_dir, repo)

    assert bookkeeping.table(_settings(), "proj-a")["paths"] == ["*.rows", LEDGER]
    assert (read.owed, read.meeting) == (False, ())
    assert read.ignored == read.bookkeeping_meeting == (LEDGER, "x.rows")
