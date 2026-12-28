"""The whole export pass, steps 6 and 7: the commit, the push, the prepare step, the
lines and the state a pass keeps."""

from __future__ import annotations

import pytest

from moxi_notes import export, export_state, settings

from export_kit import commit_notes, origin_and_clone, row, set_row, world
from gate_kit import private_names, sh, token, write
from notes_kit import git_env, no_projects


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)
    no_projects(monkeypatch)


def pushed(origin) -> set[str]:
    return set(sh(origin, "ls-tree", "-r", "--name-only", "HEAD").stdout.splitlines())


def last_commit_paths(origin) -> set[str]:
    out = sh(origin, "show", "--name-only", "--format=", "HEAD").stdout
    return {line for line in out.splitlines() if line}


def test_a_first_export_commits_and_pushes_the_dir_and_the_marker(tmp_path):
    _, origin, _ = world(tmp_path, {"work/api/plan.md": "plan\n",
                                    "work/web/other.md": "web\n"})
    ran = export.run(row("api"))
    assert ran.state == "done", ran.reason
    assert ran.line == "exported api: 1 files, 0 left out, pushed"
    assert pushed(origin) == {"notes/plan.md", export.MARKER}
    assert export_state.read("api")["made"] is not None
    assert ran.commit and ran.pushed


def test_a_second_export_with_nothing_new_is_clean(tmp_path):
    world(tmp_path)
    export.run(row("api"))
    ran = export.run(row("api"))
    assert ran.state == "clean", ran.reason
    assert ran.line == "exported api: 1 files, 0 left out, clean"


def test_one_changed_note_commits_that_note_and_the_marker(tmp_path):
    root, origin, _ = world(tmp_path, {"work/api/a.md": "a\n", "work/api/b.md": "b\n"})
    export.run(row("api"))
    write(root, "work/api/a.md", "a2\n")
    commit_notes(root)
    ran = export.run(row("api"))
    assert ran.state == "done"
    assert last_commit_paths(origin) == {"notes/a.md", export.MARKER}


def test_no_push_commits_and_a_later_pass_pushes(tmp_path):
    _, origin, _ = world(tmp_path)
    ran = export.run(row("api"), push=False)
    assert ran.state == "done"
    assert ran.line.endswith("committed, not pushed")
    assert sh(origin, "rev-parse", "-q", "--verify", "HEAD", check=False).returncode != 0
    assert export_state.read("api")["made"] is None
    ran = export.run(row("api"))
    assert (ran.state, ran.line.endswith("pushed")) == ("done", True)
    assert pushed(origin) == {"notes/plan.md", export.MARKER}


def commits(repo_dir) -> list[int]:
    """How many paths each commit of `repo_dir`'s `HEAD` holds, oldest first."""
    out = []
    for sha in sh(repo_dir, "rev-list", "--reverse", "HEAD").stdout.split():
        names = sh(repo_dir, "show", "--name-only", "--format=", sha).stdout
        out.append(len([line for line in names.splitlines() if line]))
    return out


def test_more_paths_than_one_commit_takes_are_committed_whole_before_the_push(
        tmp_path, monkeypatch):
    from moxi_repo import committer

    monkeypatch.setattr(committer, "ADD_PASS_PATHS", 3)
    notes = {f"work/api/n{i}.md": f"note {i}\n" for i in range(7)}
    _, origin, clone = world(tmp_path, notes)
    ran = export.run(row("api"))
    assert ran.state == "done", ran.reason
    assert ran.line == "exported api: 7 files, 0 left out, pushed"
    whole = {f"notes/n{i}.md" for i in range(7)} | {export.MARKER}
    assert pushed(origin) == whole
    assert commits(origin) == [3, 3, 2]
    assert sh(clone, "status", "--porcelain").stdout == ""
    assert ran.commit == sh(origin, "rev-parse", "HEAD").stdout.strip()


def test_no_push_commits_more_paths_than_one_commit_takes_whole(tmp_path, monkeypatch):
    from moxi_repo import committer

    monkeypatch.setattr(committer, "ADD_PASS_PATHS", 3)
    _, origin, clone = world(tmp_path, {f"work/api/n{i}.md": f"note {i}\n"
                                        for i in range(7)})
    ran = export.run(row("api"), push=False)
    assert (ran.state, ran.line.endswith("committed, not pushed")) == ("done", True)
    assert commits(clone) == [3, 3, 2]
    assert sh(clone, "status", "--porcelain").stdout == ""
    assert sh(origin, "rev-parse", "-q", "--verify", "HEAD", check=False).returncode != 0


def test_paths_still_left_after_the_most_commits_are_never_pushed(tmp_path, monkeypatch):
    from moxi_repo import committer

    monkeypatch.setattr(committer, "ADD_PASS_PATHS", 3)
    monkeypatch.setattr(export, "COMMIT_PASSES", 2)
    _, origin, _ = world(tmp_path, {f"work/api/n{i}.md": f"note {i}\n" for i in range(7)})
    ran = export.run(row("api"))
    assert ran.state == "failed"
    assert ran.reason == ("paths were still left to commit after 2 commits, so nothing "
                          "was pushed; run moxi notes export api again")
    assert sh(origin, "rev-parse", "-q", "--verify", "HEAD", check=False).returncode != 0
    ran = export.run(row("api"))
    assert ran.state == "done", ran.reason
    assert len(pushed(origin)) == 8


def test_a_plant_is_left_out_with_a_line_and_never_pushed(tmp_path):
    _, origin, _ = world(tmp_path, {"work/api/plan.md": "plan\n",
                                    "work/api/keys.md": "key = " + token() + "\n"})
    ran = export.run(row("api"))
    assert ran.line == "exported api: 1 files, 1 left out, pushed"
    assert "left out: keys.md (credentials/github-pat)" in ran.lines
    assert pushed(origin) == {"notes/plan.md", export.MARKER}
    assert token() not in " ".join([ran.line, *ran.lines])


def test_a_new_private_name_takes_a_file_out_and_names_the_history(tmp_path):
    _, origin, _ = world(tmp_path, {"work/api/a.md": "a\n",
                                    "work/api/b.md": "met Quillon\n"})
    export.run(row("api"))
    private_names("quillon")
    ran = export.run(row("api"))
    assert ran.history == 1
    assert f"history: 1 files taken out now stay in {origin}'s history" in ran.lines
    assert pushed(origin) == {"notes/a.md", export.MARKER}
    assert export_state.read("api")["history"] == {"remote": str(origin), "files": 1}


def test_a_nested_row_with_a_problem_is_never_pushed_by_its_parent(tmp_path):
    _, origin, _ = world(tmp_path, {"work/api/plan.md": "plan\n",
                                    "work/api/sub/inner.md": "inner\n"})
    _, inner_clone = origin_and_clone(tmp_path, "inner")
    set_row("inner", folder="work/api/sub", clone=str(inner_clone))
    (inner_clone / ".git").rename(inner_clone / "moved")
    ran = export.run(row("api"))
    assert ran.state == "done", ran.reason
    assert pushed(origin) == {"notes/plan.md", export.MARKER}


def test_a_nested_row_added_after_a_push_names_the_history(tmp_path):
    _, origin, _ = world(tmp_path, {"work/api/plan.md": "plan\n",
                                    "work/api/sub/inner.md": "inner\n"})
    export.run(row("api"))
    _, inner_clone = origin_and_clone(tmp_path, "inner")
    set_row("inner", folder="work/api/sub", clone=str(inner_clone))
    ran = export.run(row("api"))
    assert pushed(origin) == {"notes/plan.md", export.MARKER}
    assert ran.history == 1
    assert f"history: 1 files taken out now stay in {origin}'s history" in ran.lines
    assert export_state.read("api")["history"] == {"remote": str(origin), "files": 1}


def test_a_narrowed_dir_names_the_history_of_what_it_no_longer_carries(tmp_path):
    _, origin, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                        "work/api/sub/inner.md": "inner\n"})
    export.run(row("api"))
    set_row("api", folder="work/api/sub", clone=str(clone))
    ran = export.run(row("api"))
    assert pushed(origin) == {"notes/inner.md", export.MARKER}
    assert ran.history == 1
    assert export_state.read("api")["history"]["files"] == 1


def test_a_narrowed_dir_counts_an_old_note_whose_name_the_new_dir_reuses(tmp_path):
    _, origin, clone = world(tmp_path, {"work/api/a.md": "parent a\n",
                                        "work/api/sub/a.md": "sub a\n"})
    export.run(row("api"))
    set_row("api", folder="work/api/sub", clone=str(clone))
    ran = export.run(row("api"))
    assert pushed(origin) == {"notes/a.md", export.MARKER}
    assert sh(origin, "show", "HEAD:notes/a.md").stdout == "sub a\n"
    assert ran.history == 1
    assert export_state.read("api")["history"]["files"] == 1


def test_a_widened_dir_takes_nothing_out(tmp_path):
    _, origin, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                        "work/api/sub/inner.md": "inner\n"})
    set_row("api", folder="work/api/sub", clone=str(clone))
    export.run(row("api"))
    set_row("api", folder="work/api", clone=str(clone))
    ran = export.run(row("api"))
    assert pushed(origin) == {"notes/plan.md", "notes/sub/inner.md", export.MARKER}
    assert (ran.state, ran.history) == ("done", 0)


def test_an_error_inside_the_pass_is_not_called_a_busy_row(tmp_path, monkeypatch):
    world(tmp_path)

    def broken(*args, **kw):
        raise RuntimeError("the writer broke")

    monkeypatch.setattr(export, "write", broken)
    ran = export.run(row("api"))
    assert (ran.state, ran.reason) == ("failed", "the writer broke")
    assert "another export" not in ran.line


def test_a_github_remote_gives_repo_once_an_export_is_pushed(tmp_path):
    _, _, clone = world(tmp_path)
    set_row("api", folder="work/api", clone=str(clone), listed=False)
    ran = export.run(row("api"), push=False)
    assert ran.repo is None
    export.run(row("api"))
    sh(clone, "remote", "set-url", "origin", "https://github.com/someone/api-notes.git")
    ran = export.run(row("api"))
    assert (ran.state, ran.repo, ran.url) == ("clean", "someone/api-notes", None)


def test_a_refused_row_gives_its_reason(tmp_path):
    _, _, clone = world(tmp_path)
    set_row("api", folder="work/none", clone=str(clone))
    ran = export.run(row("api"))
    assert ran.state == "refused"
    assert ran.line.startswith("export api: refused: the folder work/none")
    assert export.exit_code([ran]) == 3


def test_a_row_another_pass_holds_fails(tmp_path):
    from moxi import files

    world(tmp_path)
    lock = export_state.lock_file("api")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with files.lock(lock, timeout_s=0):
        ran = export.run(row("api"))
    assert ran.state == "failed" and "another export of api is running" in ran.reason
    assert export.exit_code([ran]) == 1


def test_the_prepare_step_judges_a_hand_edit_in_the_clone(tmp_path):
    from moxi_repo.api import commit

    _, origin, clone = world(tmp_path)
    export.run(row("api"))
    write(clone, "notes/plan.md", "key = " + token() + "\n")
    write(clone, "notes/new.md", "fine\n")
    write(clone, "stray.md", "not an export's\n")
    spec = export.export_spec(row("api"), settings.read().settings)
    result = commit(spec)
    left = dict(result.left)
    assert left["notes/plan.md"] == "dropped: credentials/github-pat line 1"
    assert left["stray.md"] == "dropped: notes/not-exported"
    assert result.files == ("notes/new.md",)
    assert "plan" in sh(origin, "show", "HEAD:notes/plan.md").stdout


def test_a_file_over_the_rows_limit_has_its_line_and_a_lowered_limit_names_the_history(
        tmp_path):
    mib = 1024 * 1024
    _, origin, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                        "work/api/over.md": "x" * (mib + 1)})
    ran = export.run(row("api"))
    assert ran.line == "exported api: 2 files, 0 left out, pushed"
    set_row("api", folder="work/api", clone=str(clone), max_file_mib=1)
    ran = export.run(row("api"))
    assert ran.line == "exported api: 1 files, 1 left out, pushed"
    assert "left out: over.md (notes/over-limit)" in ran.lines
    assert any(line.startswith("history: 1 files taken out") for line in ran.lines)
    assert pushed(origin) == {"notes/plan.md", export.MARKER}


def test_the_prepare_step_drops_a_hand_made_file_over_the_rows_limit(tmp_path):
    from moxi_repo.api import commit

    _, origin, clone = world(tmp_path)
    set_row("api", folder="work/api", clone=str(clone), max_file_mib=1)
    export.run(row("api"))
    write(clone, "notes/big.md", "x" * (1024 * 1024 + 1))
    write(clone, "notes/small.md", "fine\n")
    result = commit(export.export_spec(row("api"), settings.read().settings))
    assert dict(result.left) == {"notes/big.md": "dropped: notes/over-limit"}
    assert pushed(origin) == {"notes/plan.md", "notes/small.md", export.MARKER}


def test_the_prepare_step_reads_no_blob_the_cache_holds(tmp_path):
    from types import SimpleNamespace

    _, _, clone = world(tmp_path)
    export.run(row("api"))
    blob = export_state.read("api")["clean"]["work/api/plan.md"]

    class Ctx:
        spec = export.SPEC_PREFIX + "api"
        root = clone
        changes = (SimpleNamespace(path="notes/plan.md", blob=blob),)

        def git(self, *args, **kw):
            raise AssertionError(f"git {args} ran")

    got = export.prepare(Ctx())
    assert (got.drop, got.refuse) == ((), None)


def test_a_spec_for_no_row_is_refused(tmp_path):
    world(tmp_path)

    class Ctx:
        spec = export.SPEC_PREFIX + "gone"
        changes = ()

    assert "no export row is named gone" in export.prepare(Ctx()).refuse


def test_exit_codes():
    def r(state):
        return export.Ran(name="x", state=state)

    assert export.exit_code([r("done"), r("clean"), r("last-pushed")]) == 0
    assert export.exit_code([r("done"), r("refused")]) == 3
    assert export.exit_code([r("refused"), r("failed")]) == 1
