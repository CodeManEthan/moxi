"""The doctor's rows for flagged repos and stray pieces: each row both ways, in repo's
config mode and its shim mode."""

from __future__ import annotations

import contextlib
import os
import stat

import pytest
from conftest import git, write_config
from moxi.terminal import pasted_line

from moxi_publishing import doctor, flag, push, release

OTHER_HOOK = "#!/bin/sh\n# a commit-msg check of the repo's own\nexit 0\n"


@pytest.fixture(params=["config", "shim"])
def mode(request):
    write_config("repo", f'[git_hooks]\nmode = "{request.param}"\n')
    return request.param


def states(root):
    return [(row.state, row.detail) for row in doctor.rows()
            if row.name == f"repo {root}"]


def repo_rows(root):
    return [row for row in doctor.rows() if row.name == f"repo {root}"]


def assert_fix(row, problem, words, command=None):
    """`row`'s sentence, its whole words, and its command as the line for this system's
    shell, or none; and the whole `fix` the row writes from them."""
    assert row.problem == problem
    assert row.fix_words == words
    assert row.fix_command == (None if command is None else pasted_line(command))
    assert row.fix == (words if command is None else f"{words}. Run: {row.fix_command}")


def enabled(repo, *sets):
    """A repo set up whole: flagged, with its GitHub repo and both workflow files."""
    flag.enable(repo, github="operator/proj-a", sets=list(sets))
    release.workflows_write(str(repo))
    return repo


def later_hook(repo):
    hook = repo / ".git" / "hooks" / "commit-msg"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(OTHER_HOOK)
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR)


def test_a_flagged_repo_with_every_piece_is_ok(repo, names, mode):
    enabled(repo)
    assert states(repo) == [("ok", "marked public; the three pieces are enabled")]


def test_the_flag_with_a_piece_missing_or_disabled_fails(repo, names):
    from moxi_repo import api

    enabled(repo)
    api.disable(repo, "publishing/push")
    [row] = repo_rows(repo)
    assert row.state == "fail" and "disabled: publishing/push" in row.detail
    assert_fix(row, "The repo is marked public, but a git hook piece it needs is switched "
                    "off", "Turn that piece back on",
               ["moxi", "repo", "git-hooks", "enable", str(repo), "publishing/push"])
    api.disable(repo, "publishing/message")
    [row] = repo_rows(repo)
    assert_fix(row, "The repo is marked public, but some git hook pieces it needs are "
                    "switched off",
               "Turn the first piece back on, then each other one the detail names the same "
               "way", ["moxi", "repo", "git-hooks", "enable", str(repo), "publishing/message"])
    api.remove(repo, "publishing/content")
    [row] = repo_rows(repo)
    assert "missing: publishing/content" in row.detail
    assert_fix(row, "The repo is marked public, but some of its git hook pieces are missing "
                    "or switched off",
               "Enable publishing again, which registers the missing pieces, then turn each "
               "piece still switched off back on with "
               + pasted_line(["moxi", "repo", "git-hooks", "enable", str(repo), "PIECE"]),
               ["moxi", "publishing", "enable", str(repo)])
    # The enable registers the missing piece and leaves the switched-off ones off, as the
    # words say.
    flag.enable(repo)
    assert states(repo) == [("fail", "marked public, but not every guard runs (disabled: "
                                     "publishing/message, publishing/push)")]


@pytest.mark.parametrize("gone", [["publishing/content"],
                                  ["publishing/content", "publishing/push"]])
def test_the_flag_with_pieces_missing_names_the_enable_that_registers_them(repo, names,
                                                                          gone):
    from moxi_repo import api

    enabled(repo)
    for piece in gone:
        api.remove(repo, piece)
    [row] = repo_rows(repo)
    assert_fix(row, "The repo is marked public, but a git hook piece it needs is missing"
               if len(gone) == 1 else
               "The repo is marked public, but some git hook pieces it needs are missing",
               "Enable publishing again, which registers the missing pieces",
               ["moxi", "publishing", "enable", str(repo)])
    flag.enable(repo)
    assert [s for s, _ in states(repo)] == ["ok"]


def test_a_piece_without_the_flag_fails(repo, names):
    enabled(repo)
    git(repo, "config", "--unset", "moxi-publishing.public")
    git(repo, "config", "--unset", "moxi-publishing.clean")
    [row] = repo_rows(repo)
    assert row.state == "fail" and "marked neither clean nor public" in row.detail
    assert_fix(row, "The repo is marked neither clean nor public, so publishing's git hook "
                    "pieces here refuse every commit and push",
               "Mark the repo public, which the push piece needs, or remove publishing's "
               "pieces and the guards they keep with "
               + pasted_line(["moxi", "publishing", "disable", str(repo)]),
               ["moxi", "publishing", "enable", str(repo)])


@pytest.mark.parametrize("pieces, refused", [
    (("publishing/message", "publishing/content"), "commit"),
    (("publishing/push",), "push")])
def test_pieces_without_the_flag_name_what_they_refuse(repo, names, pieces, refused):
    from moxi_repo import api

    api.add(repo, *pieces)
    [row] = repo_rows(repo)
    assert row.state == "fail"
    problem = ("The repo is marked neither clean nor public, so publishing's git hook "
               f"pieces here refuse every {refused}")
    disable = pasted_line(["moxi", "publishing", "disable", str(repo)])
    if refused == "push":
        assert_fix(row, problem, "Mark the repo public, which the push piece needs, or "
                   f"remove publishing's pieces and the guards they keep with {disable}",
                   ["moxi", "publishing", "enable", str(repo)])
        return
    assert_fix(row, problem, "Keep a clean history here, which the pieces need, or mark the "
               "repo public with " + pasted_line(["moxi", "publishing", "enable", str(repo)])
               + f", or remove publishing's pieces and the guards they keep with {disable}",
               ["moxi", "publishing", "clean-history", "enable", str(repo)])

def test_the_push_piece_in_a_clean_repo_that_isnt_public_fails(repo, names):
    enabled(repo)
    git(repo, "config", "--unset", "moxi-publishing.public")
    [row] = repo_rows(repo)
    assert row.state == "fail"
    assert row.detail == ("publishing/push is registered, but the repo isn't marked public, "
                          "so it refuses every push")
    assert_fix(row, "The push piece is registered, but the repo is not marked public, so it "
                    "refuses every push",
               "Remove the push piece and the guard it keeps, which only a public repo uses, "
               "or mark the repo public with "
               + pasted_line(["moxi", "publishing", "enable", str(repo)]),
               ["moxi", "repo", "git-hooks", "remove", str(repo), "publishing/push"])


def test_a_repo_left_out_of_project_add_has_its_own_ok_row(repo, names):
    from moxi_publishing import projects_link

    enabled(repo)
    projects_link.leave_out(str(repo))
    rows = [(r.state, r.detail) for r in doctor.rows() if r.name == f"repo {repo} project add"]
    assert rows == [("ok", "left out of project add (moxi-publishing.left-out): a project "
                           "add turns neither clean history nor push approval on here")]
    assert states(repo) == [("ok", "marked public; the three pieces are enabled")]


def test_with_nothing_public_one_ok_row():
    rows = list(doctor.rows())
    assert [(r.name, r.state) for r in rows] == [("repos", "ok")]


def test_an_unreadable_repo_index_fails_once(monkeypatch):
    from moxi_repo import api

    def broken():
        raise api.Failure("the index is not JSON")

    monkeypatch.setattr(api, "indexed_repos", broken)
    [row] = doctor.rows()
    assert (row.name, row.state) == ("repos", "fail")
    assert row.detail == "repo's index can't be read: the index is not JSON"
    assert_fix(row, "Publishing cannot read repo's list of repos, so it checks none of them",
               "See why in repo's own rows of the doctor")


def test_a_repo_whose_git_config_cannot_be_read_fails(repo, names, monkeypatch):
    enabled(repo)

    def broken(root):
        raise flag.Failure(f"git config can't be read in {root}: bad config line 3")

    monkeypatch.setattr(flag, "is_public", broken)
    [row] = repo_rows(repo)
    assert row.state == "fail" and row.detail.endswith("bad config line 3")
    assert_fix(row, "Publishing cannot read this repo's git config, so it cannot tell which "
                    "guards run here",
               "Check that git runs here and can read the repo's config, as the detail says")


def test_hooks_run_by_another_interpreter_fail(repo, names, mode):
    enabled(repo)
    git(repo, "config", "moxi-publishing.interpreter", "/opt/other/bin/python")
    [row] = repo_rows(repo)
    assert row.state == "fail"
    assert row.detail.startswith("the commit-msg, pre-commit, pre-push hook commands do not "
                                 "run /opt/other/bin/python")
    refresh = pasted_line(["moxi", "repo", "git-hooks", "refresh", str(repo)])
    assert_fix(row, "Some git hook commands do not run the Python publishing recorded for "
                    "its pieces",
               "Enable publishing again to take the Python Moxi runs with now, or keep the "
               f"recorded one by running {refresh} from its environment",
               ["moxi", "publishing", "enable", str(repo)])


def test_an_unrecorded_interpreter_fails(repo, names):
    enabled(repo)
    git(repo, "config", "--unset", "moxi-publishing.interpreter")
    [row] = repo_rows(repo)
    assert row.state == "fail" and "moxi-publishing.interpreter is unset" in row.detail
    assert_fix(row, "Publishing has no record of the Python its pieces run with, so it "
                    "cannot check them", "Enable publishing again, which records it",
               ["moxi", "publishing", "enable", str(repo)])


def test_a_later_commit_msg_hook_fails_while_the_seed_drops_the_checked_trailer(
        repo, names, mode):
    later_hook(repo)
    enabled(repo)
    rows = states(repo)
    assert [s for s, _ in rows] == ["fail"]
    assert "a commit-msg hook runs after the pieces" in rows[0][1]
    assert "drop-trailer names Commit-Check" in rows[0][1]
    assert later_hook_row(repo).problem == LATER


def test_a_later_hook_passes_once_the_checked_trailer_is_not_dropped(repo, names, mode):
    later_hook(repo)
    enabled(repo, "drop-trailer=Claude-Session", "pass-trailer=Commit-Check")
    assert [s for s, _ in states(repo)] == ["ok"]


def test_a_drop_setting_with_no_value_reads_as_the_seed(repo, names):
    later_hook(repo)
    enabled(repo)
    git(repo, "config", "--replace-all", "moxi-repo.piece.publishing/message.drop-trailer", "")
    [(state, detail)] = states(repo)
    assert state == "fail" and "holds no value, which reads as the seed" in detail
    assert later_hook_row(repo).problem == LATER


@pytest.mark.parametrize("values, drops", [
    ([], True), ([""], True), (["Claude-Session"], False),
    (["Claude-Session", "commit-check"], True)])
def test_drops_checked_trailer(values, drops):
    assert doctor.drops_checked_trailer(values) is drops


def test_no_later_hook_lets_the_seed_stand(repo, names):
    enabled(repo)
    assert [s for s, _ in states(repo)] == ["ok"]


def test_an_unset_github_repo_warns(repo, names):
    flag.enable(repo)
    release.workflows_write(str(repo))
    assert [s for s, _ in states(repo)] == ["warn", "ok"]
    assert "moxi-publishing.github is unset" in states(repo)[0][1]
    assert_fix(repo_rows(repo)[0], "The repo's GitHub name is not set, so publishing cannot "
                                   "check its tags or its state on GitHub", GITHUB_WORDS(repo))


def GITHUB_WORDS(repo):  # noqa: N802 -- read as the constant it stands for
    return "Name the repo's GitHub repo with " + pasted_line(
        ["moxi", "publishing", "enable", str(repo), "--github", "OWNER/REPO"])


WRITE_WORDS = ("Write publishing's workflow files, which replaces any edit of yours in them, "
               "then commit them")


def test_a_workflow_file_unlike_its_template_warns(repo, names):
    enabled(repo)
    assert [s for s, _ in states(repo)] == ["ok"]
    (repo / ".github" / "workflows" / "release.yml").write_text("name: mine\n")
    assert states(repo) == [
        ("warn", ".github/workflows/release.yml differs from publishing's template"),
        ("ok", "marked public; the three pieces are enabled")]
    assert_fix(repo_rows(repo)[0], "A GitHub workflow file differs from the one publishing "
                                   "writes, so its checks may not run as meant",
               WRITE_WORDS, ["moxi", "publishing", "workflows", "write", str(repo)])


def test_a_workflow_file_that_cannot_be_read_warns(repo, names):
    enabled(repo)
    release_file = repo / ".github" / "workflows" / "release.yml"
    os.remove(release_file)
    release_file.mkdir()   # a directory, which opening as a file refuses
    row = repo_rows(repo)[0]
    assert row.state == "warn"
    assert row.detail.startswith(".github/workflows/release.yml can't be read: ")
    assert_fix(row, "A GitHub workflow file publishing writes cannot be read, so publishing "
                    "cannot check it",
               "Make the workflow file the detail names readable")


def test_a_missing_scan_workflow_warns_and_a_missing_release_one_does_not(repo, names):
    enabled(repo)
    os.remove(repo / ".github" / "workflows" / "release.yml")
    assert [s for s, _ in states(repo)] == ["ok"]
    os.remove(repo / ".github" / "workflows" / "publishing.yml")
    found = [r for r in doctor.rows() if r.name == f"repo {repo}"]
    assert [(r.state, r.detail) for r in found] == [
        ("warn", ".github/workflows/publishing.yml is missing, so GitHub scans no push for "
                 "what the pieces refuse"),
        ("ok", "marked public; the three pieces are enabled")]
    assert_fix(found[0], "The repo lacks the workflow that has GitHub scan each push for "
                         "what the pieces refuse",
               WRITE_WORDS, ["moxi", "publishing", "workflows", "write", str(repo)])


@contextlib.contextmanager
def unwritable(locked_dir):
    """`locked_dir` made unwritable to this account for the block: by mode bits on POSIX, by
    an access list entry that denies this user the right to add a file on Windows."""
    if os.name != "nt":
        locked_dir.chmod(0o500)
        try:
            yield
        finally:
            locked_dir.chmod(0o700)
        return
    import getpass
    import subprocess

    who = getpass.getuser()
    subprocess.run(["icacls", str(locked_dir), "/deny", f"{who}:(WD,AD)"], check=True,
                   capture_output=True)
    try:
        yield
    finally:
        subprocess.run(["icacls", str(locked_dir), "/remove:d", who], check=True,
                       capture_output=True)


def test_an_empty_names_list_warns_once(repo):
    enabled(repo)
    once = [r for r in doctor.rows() if not r.name.startswith("repo ")]
    assert [(r.name, r.state) for r in once] == [("private names", "warn")]
    assert once[0].detail.startswith("secrets' private names list is empty")
    assert_fix(once[0], "Secrets' private names list is empty, so no private name is refused",
               "Add your private names to the list with moxi config set secrets "
               "private_names.words --add NAME")


def test_an_unreadable_names_list_warns_once(repo):
    write_config("secrets", '[private_names]\nwords = "bobsecret"\n')
    enabled(repo)
    once = [r for r in doctor.rows() if not r.name.startswith("repo ")]
    assert [(r.name, r.state) for r in once] == [("private names", "warn")]
    assert once[0].detail.endswith("the pieces refuse every commit until it loads")
    assert_fix(once[0], "Secrets' private names list cannot be read, so the pieces refuse "
                        "every commit",
               "Check the secrets settings to see what is wrong, then correct it",
               ["moxi", "config", "secrets", "check"])


def test_an_unwritable_push_log_warns_once(repo, tmp_path, monkeypatch):
    enabled(repo)
    locked = tmp_path / "locked"
    locked.mkdir()
    with unwritable(locked):
        monkeypatch.setattr(push, "log_path", lambda: locked / "state" / "pushes.jsonl")
        once = [r for r in doctor.rows() if not r.name.startswith("repo ")]
    assert [(r.name, r.state) for r in once] == [("private names", "warn"),
                                                 ("push log", "warn")]
    assert_fix(once[1], "Publishing cannot write its push log, so the push piece refuses "
                        "every push", f"Make {locked} writable")


def test_a_committer_other_than_secrets_author_warns(repo, names):
    enabled(repo)
    git(repo, "config", "user.email", "operator@users.example.test")
    found = states(repo)
    assert [s for s, _ in found] == ["warn", "ok"]
    assert found[0][1].startswith("the repo's user.email (operator@users.example.test) "
                                  "isn't secrets' author.email (operator@example.test)")
    assert_fix(repo_rows(repo)[0], IDENTITY, "Commit here as secrets' author, or set secrets' "
               "author.email to the repo's instead",
               ["git", "-C", str(repo), "config", "user.email", "operator@example.test"])
    git(repo, "config", "user.email", "OPERATOR@example.test")
    assert [s for s, _ in states(repo)] == ["ok"]


def test_with_no_author_email_the_committer_name_is_compared(repo):
    write_config("secrets", '[private_names]\nwords = ["bobsecret"]\n'
                            '[author]\nname = "operator"\n')
    enabled(repo)
    assert [s for s, _ in states(repo)] == ["ok"]
    git(repo, "config", "user.name", "alice")
    found = states(repo)
    assert [s for s, _ in found] == ["warn", "ok"]
    assert "user.name (alice) isn't secrets' author.name (operator)" in found[0][1]
    assert_fix(repo_rows(repo)[0], IDENTITY, "Commit here as secrets' author, or set secrets' "
               "author.name to the repo's instead",
               ["git", "-C", str(repo), "config", "user.name", "operator"])


IDENTITY = ("The repo's author differs from secrets', so its pushes aren't checked for "
            "leftover trailer settings")


def test_with_no_author_every_committer_is_the_repos_own(repo):
    write_config("secrets", '[private_names]\nwords = ["bobsecret"]\n')
    enabled(repo)
    git(repo, "config", "user.email", "alice@example.test")
    assert [s for s, _ in states(repo)] == ["ok"]


def later_hook_row(repo):
    return next(row for row in doctor.rows()
                if row.name == f"repo {repo}" and "runs after the pieces" in row.detail)


LATER = ("A commit-msg hook of the repo's own runs after the pieces, which drop the "
         "Commit-Check line it may check")
LATER_WORDS = ("Stop dropping the Commit-Check line and let it pass, keeping the other "
               "trailers dropped")


def apply_fix(repo, row):
    """Run the row's `enable` as a person pasting it would, through `flag.enable`: the
    words of `later_hook_command` over the repo's settings, which the row's command is
    the line of."""
    settings = flag.registered(str(repo))[flag.MESSAGE]["settings"]
    words = doctor.later_hook_command(str(repo), settings.get("drop-trailer", []),
                                      settings.get("pass-trailer", []))
    assert words[:4] == ["moxi", "publishing", "enable", str(repo)]
    assert_fix(row, LATER, LATER_WORDS, words)
    sets = [words[i + 1] for i, word in enumerate(words) if word == "--set"]
    flag.enable(repo, sets=sets)
    return sets


@pytest.mark.parametrize("sets", [
    (),                                                   # the seed
    ("drop-trailer=Commit-Check",),                       # the checked trailer alone
    ("drop-trailer=Commit-Check", "drop-trailer=X-Note",
     "pass-trailer=Signed-off-by"),                       # another key, and a pass key
])
def test_the_later_hook_fix_clears_its_row_and_keeps_the_pass_keys(repo, names, sets):
    later_hook(repo)
    enabled(repo, *sets)
    applied = apply_fix(repo, later_hook_row(repo))
    assert [s for s, _ in states(repo)] == ["ok"]
    assert "pass-trailer=Commit-Check" in applied
    if "pass-trailer=Signed-off-by" in sets:
        assert "pass-trailer=Signed-off-by" in applied
        assert "drop-trailer=X-Note" in applied


def test_a_drop_list_left_empty_is_fixed_with_the_seeds_other_keys(repo, names):
    later_hook(repo)
    enabled(repo)
    git(repo, "config", "--replace-all", "moxi-repo.piece.publishing/message.drop-trailer", "")
    applied = apply_fix(repo, later_hook_row(repo))
    assert "drop-trailer=Claude-Session" in applied
    assert [s for s, _ in states(repo)] == ["ok"]


def test_with_no_other_key_anywhere_the_fix_says_to_name_one(repo, names):
    later_hook(repo)
    enabled(repo, "drop-trailer=Commit-Check")
    write_config("publishing", '[defaults]\ndrop_trailers = ["Commit-Check"]\n')
    row = later_hook_row(repo)
    assert_fix(row, LATER, "Name a trailer other than Commit-Check for the message piece to "
               "drop, since a list with none reads as the seed, and let Commit-Check pass: "
               + pasted_line(["moxi", "publishing", "enable", str(repo),
                              "--set", "pass-trailer=Commit-Check",
                              "--set", "drop-trailer=KEY"]))


# -- standing branches --------------------------------------------------------------------

def standing(repo, url="git@github.com:operator/proj-a.git"):
    """`enabled` with `standing-branch=ci/*` and `origin` at `url`, when one is given."""
    if url is not None:
        git(repo, "remote", "add", "origin", url)
    return enabled(repo, "standing-branch=ci/*", "standing-branch=ci-full/*")


@pytest.mark.parametrize("url", ["git@github.com:operator/proj-a.git",
                                 "https://github.com/operator/proj-a",
                                 "ssh://git@github.com:22/operator/proj-a.git"])
def test_standing_branches_to_a_reducing_origin_are_named_on_the_ok_row(repo, names, url):
    standing(repo, url)
    assert states(repo) == [("ok", "marked public; the three pieces are enabled; standing "
                                   "branches: ci/* ci-full/*")]


def test_a_bad_standing_pattern_fails_naming_the_fix(repo, names):
    standing(repo)
    git(repo, "config", "--add", "moxi-repo.piece.publishing/push.standing-branch", "ci*")
    [row] = [r for r in doctor.rows() if r.name == f"repo {repo}"]
    assert row.state == "fail"
    assert "'ci*' is not a fixed prefix" in row.detail
    assert "refuses every push" in row.detail
    assert_fix(row, "A standing branch pattern is not valid, so the push piece refuses every "
                    "push", standing_words(repo))


def standing_words(repo):
    enable = ["moxi", "publishing", "enable", str(repo)]
    return ("Set the patterns again, each a fixed prefix the detail allows, as "
            + pasted_line([*enable, "--set", "standing-branch=ci/*"])
            + " does for one, which replaces the list; or remove the setting, which stops "
            "pushes of main from waiting for CI, with "
            + pasted_line([*enable, "--set", "standing-branch="]))


def test_several_bad_standing_patterns_fail_in_the_plural(repo, names):
    standing(repo)
    for pattern in ("ci*", "x*y/*"):
        git(repo, "config", "--add", "moxi-repo.piece.publishing/push.standing-branch",
            pattern)
    [row] = [r for r in doctor.rows() if r.name == f"repo {repo}"]
    assert row.state == "fail"
    assert "'ci*' is not a fixed prefix" in row.detail
    assert_fix(row, "Some standing branch patterns are not valid, so the push piece refuses "
                    "every push", standing_words(repo))


def test_a_standing_pattern_without_the_github_repo_fails(repo, names):
    standing(repo)
    git(repo, "config", "--unset", "moxi-publishing.github")
    rows = [r for r in doctor.rows() if r.name == f"repo {repo}"]
    [failed] = [r for r in rows if r.state == "fail"]
    assert "moxi-publishing.github is unset, so no push of main waits for CI on a " \
           "standing branch" in failed.detail
    assert_fix(failed, "Standing branches are set, but not the repo's GitHub name, so no push "
                       "of main waits for CI", GITHUB_WORDS(repo))


@pytest.mark.parametrize("url", ["git@github.com/operator/proj-a.git",
                                 "http://github.com/operator/proj-a.git",
                                 "git@github.com:operator/proj-a.git/",
                                 "git@github.com:operator/other.git"])
def test_an_origin_that_does_not_reduce_warns_naming_its_url(repo, names, url):
    standing(repo, url)
    assert states(repo)[0] == (
        "warn", f"no push URL of origin ({url}) reduces to operator/proj-a "
                "(moxi-publishing.github) in one of the three forms git sends to GitHub, "
                "so a push of main there waits for no CI on ci/* ci-full/*")
    assert states(repo)[-1][0] == "ok"
    assert_fix(repo_rows(repo)[0], "Origin does not push to the repo's GitHub repo, so no "
                                   "push of main waits for CI on a standing branch",
               "Point origin's push URL at the GitHub repo publishing names",
               ["git", "-C", str(repo), "remote", "set-url", "--push", "origin",
                "git@github.com:operator/proj-a.git"])


def test_the_push_url_is_read_as_git_pushes_to_it(repo, names):
    standing(repo, "gh:operator/proj-a")
    assert states(repo)[0][0] == "warn"
    # insteadOf rewrites the URL git pushes to and hands the hook.
    git(repo, "config", "url.git@github.com:.insteadOf", "gh:")
    assert states(repo)[0][0] == "ok"
    # pushInsteadOf rewrites it for a push only, and before insteadOf.
    git(repo, "config", "url.git@example.test:.pushInsteadOf", "gh:")
    assert "no push URL of origin (git@example.test:operator/proj-a)" in states(repo)[0][1]
    git(repo, "config", "--unset", "url.git@example.test:.pushInsteadOf")
    # A pushurl is where the push goes, whatever url says.
    git(repo, "config", "remote.origin.pushurl", "git@example.test:operator/proj-a.git")
    assert "no push URL of origin (git@example.test:operator/proj-a.git)" in \
        states(repo)[0][1]


def test_one_reducing_push_url_of_several_is_enough(repo, names):
    standing(repo)
    git(repo, "config", "--add", "remote.origin.pushurl", "git@example.test:mirror.git")
    git(repo, "config", "--add", "remote.origin.pushurl", "git@github.com:operator/proj-a")
    assert states(repo) == [("ok", "marked public; the three pieces are enabled; standing "
                                   "branches: ci/* ci-full/*")]


def test_no_origin_warns(repo, names):
    standing(repo, None)
    assert states(repo)[0] == (
        "warn", "the repo has no remote origin with a URL, so no push of main there "
                "waits for CI on ci/* ci-full/*")
    assert_fix(repo_rows(repo)[0], "The repo has no origin remote, so no push of main waits "
                                   "for CI on a standing branch",
               "Add the GitHub repo publishing names as the origin remote",
               ["git", "-C", str(repo), "remote", "add", "origin",
                "git@github.com:operator/proj-a.git"])


def test_a_shown_push_url_drops_its_userinfo(repo, names):
    url = "https:/" + "/alice:" + "pw" + "@example.test/operator/proj-a.git"
    standing(repo, url)
    detail = states(repo)[0][1]
    assert "pw" not in detail and "(https://example.test/operator/proj-a.git)" in detail


def test_a_leftover_word_required_fails_and_names_both_commands(repo, names):
    enabled(repo)
    git(repo, "config", "moxi-repo.piece.publishing/push.word-required", "true")
    [row] = [r for r in doctor.rows() if r.name == f"repo {repo}" and r.state == "fail"]
    assert "still holds word-required = true, which is retired" in row.detail
    approval = pasted_line(["moxi", "publishing", "approval", "enable", str(repo),
                            "--branch", "PATTERN"])
    remove = pasted_line(["moxi", "publishing", "enable", str(repo), "--set",
                          "word-required="])
    assert_fix(row, "The push piece still holds a retired setting that makes it refuse every "
                    "push",
               "Ask for the word through push approval on each branch that needs it with "
               f"{approval}, then remove the retired setting with {remove}")


def test_a_leftover_word_required_that_is_false_warns(repo, names):
    enabled(repo)
    git(repo, "config", "moxi-repo.piece.publishing/push.word-required", "false")
    assert states(repo)[0] == ("warn", "the push piece still holds the retired "
                                       "word-required (false), which nothing reads")
    assert states(repo)[-1][0] == "ok"
    assert_fix(repo_rows(repo)[0], "The push piece still holds a retired setting that "
                                   "nothing reads", "Remove the retired setting",
               ["moxi", "publishing", "enable", str(repo), "--set", "word-required="])


# -- a path that needs quoting stays one word -----------------------------------------------

ODD_ROOTS = ["/home/you/my repo", "C:\\Users\\you\\my repo"]


@pytest.mark.parametrize("root", ODD_ROOTS)
def test_a_path_with_a_space_or_backslashes_stays_one_word_of_each_command(root):
    def words_of(line):
        import shlex

        return shlex.split(line)

    found = doctor._guards_fix(root, ["moxi", "publishing", "enable", root],
                               "Enable publishing again", [], ["publishing/push"])
    assert found["fix_command"] == ["moxi", "repo", "git-hooks", "enable", root,
                                    "publishing/push"]
    row = doctor._unflagged_row(root, f"repo {root}", {flag.MESSAGE: {}})
    assert words_of(pasted_line(["moxi", "publishing", "clean-history", "enable", root],
                                windows=False))[4] == root
    assert row.fix_command == pasted_line(["moxi", "publishing", "clean-history", "enable",
                                           root])
    assert pasted_line(["moxi", "publishing", "enable", root]) in row.fix_words
    command = doctor.later_hook_command(root, ["Commit-Check", "X-Note"], [])
    assert command == ["moxi", "publishing", "enable", root, "--set", "drop-trailer=X-Note",
                       "--set", "pass-trailer=Commit-Check"]
    assert words_of(pasted_line(command, windows=False)) == command
    assert pasted_line(["moxi", "publishing", "enable", root, "--github", "OWNER/REPO"]) in \
        doctor._github_words(root)


def test_a_full_scan_owed_has_its_own_ok_row(repo, names):
    from moxi_secrets import names_fingerprint

    enabled(repo)
    git(repo, "config", push.names_scanned_key("main"), names_fingerprint())
    assert [row for row in doctor.rows() if row.name == f"repo {repo} full scan"] == []
    write_config("secrets", '[private_names]\nwords = ["bobsecret", "laterword"]\n')
    rows = [row for row in doctor.rows() if row.name == f"repo {repo} full scan"]
    assert [(row.state, row.detail.split(":")[0]) for row in rows] == [
        ("ok", "full scan owed at the next push")]
    assert f"moxi publishing scan {repo}" in rows[0].detail


def test_the_announcement_gives_the_short_line_and_where_the_work_shows():
    from moxi import modules

    from moxi_publishing import module

    assert module.SHORT_SUMMARY == "keeps private text out of public repos"
    assert module.SHOWN_ON == {"repo": "its git hook pieces show"}
    found = modules.load("publishing")
    assert found.short_summary == module.SHORT_SUMMARY
    assert dict(found.shown_on) == module.SHOWN_ON
