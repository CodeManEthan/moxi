"""`moxi rounds ci KEY`, the look: where the repo is and as whom gh is signed in, the CI and
what each workflow runs for, what a build would wait for by the three cases, why a build
would be held for ever, each host and each reason the required tests can't be known; and
that it writes nothing. gh is the stand-in, and no test talks to GitHub."""

from __future__ import annotations

import gh_kit
import pytest
from conftest import GitRepo
from gh_kit import FREE_403, LOGIN, SLUG, Gh

from moxi_rounds import ci_look
from moxi_rounds.cli import main

KEY = "gadget"
URL = f"https://github.com/{SLUG}.git"
PATHS = gh_kit.paths_for()
JOBS = "jobs:\n  test:\n    runs-on: ubuntu-latest\n    steps: [{run: pytest}]\n"
EVERY = "on: push\n" + JOBS
STARTER = ("on:\n  push:\n    branches: [ \"main\" ]\n  pull_request:\n"
           "    branches: [ \"main\" ]\n" + JOBS)
FIRST = f"{KEY} is at github.com/{SLUG}, a private repo. gh is signed in there as {LOGIN}."
CANT = ("Either mark your tests as required for main on GitHub (it offers that for public "
        "repos and paid accounts), or name them in a ci table.")


@pytest.fixture
def gh(tmp_path, monkeypatch) -> Gh:
    return Gh(tmp_path / "gh-bin").install(monkeypatch)


@pytest.fixture
def project(add_project, gh) -> GitRepo:
    """The project `gadget`, its root a repo on `main` whose origin is on github.com, and
    GitHub's answers for a free account's private repo with every workflow on."""
    repo = GitRepo(add_project(KEY))
    repo.git("init", "-q", "-b", "main")
    repo.commit("README", "a project")
    repo.git("remote", "add", "origin", URL)
    gh_kit.free_private(gh)
    gh.answer("user", {"login": LOGIN})
    gh.answer(PATHS["workflows"], gh_kit.workflows_page())
    return repo


def flows(repo: GitRepo, gh: Gh, **files: str) -> None:
    states = []
    for number, (name, text) in enumerate(sorted(files.items()), start=1):
        repo.commit(f".github/workflows/{name}.yml", text)
        states.append((number, f".github/workflows/{name}.yml", "active"))
    gh.answer(PATHS["workflows"], gh_kit.workflows_page(*states))


def looked(capsys) -> list[str]:
    assert main(["ci", KEY]) == 0
    return capsys.readouterr().out.splitlines()


def test_the_look_of_one_workflow_for_every_pushed_branch(project, gh, capsys):
    flows(project, gh, test=EVERY)
    assert looked(capsys) == [
        FIRST,
        "Its CI: .github/workflows/test.yml, which runs for every pushed branch.",
        "A build would wait for: test.yml, every job. GitHub requires no check for main, "
        "so Moxi goes by the workflow files.",
    ]


def test_the_look_writes_nothing_and_only_reads_github(project, gh, capsys):
    flows(project, gh, test=EVERY)
    refs = project.git("for-each-ref")
    config = (project.root / ".git" / "config").read_text(encoding="utf-8")
    status = project.git("status", "--porcelain", "--ignored")

    looked(capsys)

    assert project.git("for-each-ref") == refs
    assert (project.root / ".git" / "config").read_text(encoding="utf-8") == config
    assert project.git("status", "--porcelain", "--ignored") == status
    for call in gh.calls():
        assert call[0] == "api"
        assert not {"-X", "--method", "-f", "-F", "--field", "--raw-field",
                    "--input"} & set(call)


def test_a_starter_workflow_runs_only_for_pull_requests_and_the_line_to_add_is_given(
        project, gh, capsys):
    flows(project, gh, ci=STARTER)
    lines = looked(capsys)
    assert lines[1] == ("Its CI: .github/workflows/ci.yml, which runs for pull requests into "
                        "main and not for a build's branch.")
    assert lines[3] == ("ci.yml runs only for pull requests into main, and Moxi opens none, "
                        "so nothing would run it for a build, which would be held for ever. "
                        "To run it for builds, add moxi/** under on: push: branches: in "
                        "ci.yml.")


def test_no_workflow_for_a_build_is_held_for_ever(project, gh, capsys):
    flows(project, gh, nightly="on:\n  schedule:\n    - cron: '0 3 * * *'\n" + JOBS)
    lines = looked(capsys)
    assert lines[1] == ("Its CI: .github/workflows/nightly.yml, which runs for neither a "
                        "build's branch nor a pull request into main.")
    assert lines[2].startswith("A build would wait for: nothing, since no workflow runs for "
                               "a build's branch, so a build would be held for ever.")


def test_a_job_its_own_condition_skips_is_named_with_what_is_not_compared(project, gh,
                                                                        capsys):
    deploy = EVERY + ("  deploy:\n    needs: test\n    if: github.ref == 'refs/heads/main'\n"
                      "    runs-on: ubuntu-latest\n    steps: [{run: ./deploy}]\n")
    flows(project, gh, test=deploy)
    lines = looked(capsys)
    assert lines[2].startswith("A build would wait for: test.yml. GitHub requires no check")
    assert lines[3:] == ["Not waited for when its own condition skips it: deploy, in test.yml.",
                         ci_look.NOT_COMPARED]


def test_a_job_meant_for_the_pull_request_is_said_to_be_held(project, gh, capsys):
    both = ("on: [push, pull_request]\njobs:\n  test:\n    runs-on: x\n    steps: []\n"
            "  preview:\n    if: github.event_name == 'pull_request'\n    runs-on: x\n"
            "    steps: []\n")
    flows(project, gh, test=both)
    assert ("preview, in test.yml, is meant for a pull request, and Moxi opens none, so a "
            "build whose run skips it would be held for ever.") in looked(capsys)


def test_a_path_filtered_workflow_is_said(project, gh, capsys):
    flows(project, gh, docs="on:\n  push:\n    paths: ['docs/**']\n" + JOBS)
    lines = looked(capsys)
    assert lines[1] == ("Its CI: .github/workflows/docs.yml, which runs for a pushed branch "
                        "that changes a file its path filter takes in.")
    assert ("docs.yml is not waited for where a build changes no file its path filter "
            "takes in.") in lines


def test_a_workflow_switched_off_on_github_is_named_with_the_two_ways_on(project, gh,
                                                                       capsys):
    flows(project, gh, test=EVERY)
    gh.answer(PATHS["workflows"], gh_kit.workflows_page(
        (1, ".github/workflows/test.yml", "disabled_manually")))
    assert looked(capsys)[-1] == ("test.yml is switched off on GitHub, so a build would be "
                                  "held for ever. Switch it on there, or take the file out.")


def test_several_workflows_are_listed_each_on_a_line(project, gh, capsys):
    flows(project, gh, test=EVERY, lint="on:\n  push:\n    branches: ['moxi/**']\n" + JOBS)
    lines = looked(capsys)
    assert lines[1:4] == [
        "Its CI:",
        "  .github/workflows/lint.yml, which runs for a pushed branch its filter takes in, "
        "a build's among them.",
        "  .github/workflows/test.yml, which runs for every pushed branch.",
    ]
    assert lines[4].startswith("A build would wait for: lint.yml, every job, test.yml, "
                               "every job.")


# -- case 1, GitHub names them ------------------------------------------------------------


def test_the_checks_github_requires_are_what_a_build_waits_for(project, gh, capsys):
    flows(project, gh, test=EVERY)
    gh.answer(PATHS["protection"], gh_kit.protection_body(("test", 15368)))
    gh.answer(PATHS["rules"], [gh_kit.checks_rule(("lint", None))])
    assert looked(capsys)[2] == ("A build would wait for: test, lint, the checks GitHub "
                                 "requires for main.")


def test_a_required_check_from_a_pull_request_only_workflow_is_held(project, gh, capsys):
    flows(project, gh, ci=STARTER)
    gh.answer(PATHS["protection"], gh_kit.protection_body(("test", None)))
    gh.answer(PATHS["rules"], [])
    assert looked(capsys)[3].startswith("test comes from ci.yml, which runs only for pull "
                                        "requests into main, and Moxi opens none")


# -- case 3, they can't be known ---------------------------------------------------------------


@pytest.mark.parametrize(("text", "why"), [
    ("on:\n  workflow_run:\n    workflows: [test]\n" + JOBS,
     "integration.yml starts when another workflow ends"),
    ("on: [push\n", "integration.yml is not YAML that can be read"),
    ("on:\n  push:\n    branches: ['!main']\n" + JOBS,
     "integration.yml: its filter has `!` patterns alone"),
])
def test_a_workflow_that_can_t_be_read_for_sure_leaves_the_tests_unknown(project, gh,
                                                                         capsys, text, why):
    flows(project, gh, integration=text)
    lines = looked(capsys)
    assert lines[-2].startswith(f"Moxi can't tell which tests {KEY} requires: {why}")
    assert lines[-1] == CANT


def test_a_refused_read_of_the_rules_leaves_the_tests_unknown(project, gh, capsys):
    flows(project, gh, test=EVERY)
    gh.refuse(PATHS["protection"], 403, "Must have admin rights to Repository.")
    gh.answer(PATHS["rules"], [])
    lines = looked(capsys)
    assert lines[-2] == (f"Moxi can't tell which tests {KEY} requires: GitHub refused the "
                         "read of the protection of main: Must have admin rights to "
                         "Repository (HTTP 403).")
    assert lines[-1] == CANT


def test_a_free_refusal_with_a_protected_branch_leaves_the_tests_unknown(project, gh,
                                                                       capsys):
    flows(project, gh, test=EVERY)
    gh.answer(PATHS["branch"], gh_kit.plain_branch(protected=True))
    assert looked(capsys)[-1] == CANT


def test_an_outside_ci_github_does_not_require_leaves_the_tests_unknown(project, gh, capsys):
    project.commit(".circleci/config.yml", "version: 2.1")
    lines = looked(capsys)
    assert lines[1] == ("Its CI: .circleci/config.yml, a CI GitHub runs outside its "
                        "workflows.")
    assert lines[-2] == (f"Moxi can't tell which tests {KEY} requires: .circleci/config.yml "
                         "is a CI GitHub doesn't require, and no file says what it runs.")


def test_the_target_is_the_project_s_into(project, gh, capsys, write_config):
    write_config(f'[projects.{KEY}]\ninto = "trunk"\n')
    project.git("branch", "trunk")
    named = gh_kit.paths_for("trunk")
    gh.refuse(named["protection"], 404, "Branch not protected")
    gh.answer(named["rules"], [])
    lines = looked(capsys)
    assert lines[-1].endswith("GitHub requires no check for trunk, so Moxi goes by the "
                              "workflow files.")


# -- each host and each reason it can't look ------------------------------------------------


@pytest.mark.parametrize(("url", "line"), [
    ("git@gitlab.com:ada-example/gadget.git",
     f"{KEY} is on gitlab.com, and Moxi reads only GitHub's CI so far."),
    ("https://codeberg.org/ada-example/gadget.git",
     f"{KEY} is on codeberg.org, and Moxi reads only GitHub's CI so far."),
    ("https://git.example.test/ada-example/gadget.git",
     f"{KEY} is on git.example.test, and Moxi reads only GitHub's CI so far."),
])
def test_another_host_is_said_and_gh_is_never_started(project, gh, capsys, url, line):
    project.git("remote", "set-url", "origin", url)
    assert looked(capsys) == [line]
    assert gh.calls() == []


def test_a_bare_repo_on_this_computer_as_origin_is_no_repo_on_github(project, gh, capsys,
                                                                tmp_path):
    bare = tmp_path / "remote.git"
    GitRepo(tmp_path).git("init", "-q", "--bare", str(bare))
    project.git("remote", "set-url", "origin", str(bare))
    assert looked(capsys) == [f"{KEY}'s origin is a folder on this computer, not a repo on "
                              "GitHub, so it has no CI there that Moxi can read."]


def test_no_origin_is_said(project, gh, capsys):
    project.git("remote", "remove", "origin")
    assert looked(capsys) == [f"{KEY} has no remote named origin, so Moxi can't tell where "
                              "its CI is."]


@pytest.mark.parametrize(("url", "place"), [
    (URL, ci_look.Place("github.com", SLUG)),
    (f"git@github.com:{SLUG}.git", ci_look.Place("github.com", SLUG)),
    (f"ssh://git@ssh.github.com:443/{SLUG}.git", ci_look.Place("github.com", SLUG)),
    (f"https://GitHub.com/{SLUG}", ci_look.Place("github.com", SLUG)),
    ("https://github.com/ada-example", ci_look.Place("github.com", None)),
    ("/srv/git/gadget.git", None),
    ("C:/work/gadget.git", None),
    ("file:///srv/git/gadget.git", None),
])
def test_origin_s_address_gives_its_host_and_repo(url, place):
    assert ci_look.place_of(url) == place


def test_gh_not_signed_in_is_said_with_the_sign_in(project, gh, capsys):
    gh.refuse("user", 401, "Bad credentials")
    assert looked(capsys) == ["gh isn't signed in to github.com. Sign in with: gh auth login"]


def test_gh_with_no_account_signed_in_is_said_with_the_sign_in(project, gh, capsys,
                                                                monkeypatch):
    from moxi_rounds import ci, ci_github

    def unsigned(argv, *, cwd, timeout_s):
        raise ci.ReadFailed(argv, "exited 4: Alternatively, populate the GH_TOKEN "
                                  "environment variable with a GitHub API token.")

    monkeypatch.setattr(ci, "_output", unsigned)
    assert ci_github.api_argv("user")[0] == "gh"
    assert looked(capsys) == ["gh isn't signed in to github.com. Sign in with: gh auth login"]


def test_a_locked_keyring_is_said_with_the_unlock(project, gh, capsys, monkeypatch):
    from moxi_rounds import ci, gh_auth

    def locked(argv, *, cwd, timeout_s):
        raise ci.KeyringLocked(argv, gh_auth.LOCKED)

    monkeypatch.setattr(ci, "_output", locked)
    assert looked(capsys) == [f"gh can't read GitHub: {gh_auth.LOCKED}. {gh_auth.UNLOCK}"]


def test_gh_missing_is_said(project, gh, capsys, monkeypatch):
    from moxi_rounds import ci_github

    monkeypatch.setattr(ci_github, "api_argv",
                        lambda path, *, paginate=False: ("moxi-no-such-gh", "api", path))
    assert looked(capsys) == ["gh, GitHub's command line, isn't installed, and Moxi reads "
                              "GitHub through it."]


def test_a_repo_gh_can_t_find_is_said(project, gh, capsys):
    gh.refuse(PATHS["repo"], 404, "Not Found")
    assert looked(capsys) == [f"{KEY}'s origin names github.com/{SLUG}, which gh can't find "
                              "there: it isn't there, or the account gh is signed in as "
                              "can't see it."]


def test_a_public_repo_is_said_to_be_one(project, gh, capsys):
    gh.answer(PATHS["repo"], gh_kit.repo_body(visibility="public"))
    gh.refuse(PATHS["protection"], 404, "Branch not protected")
    gh.answer(PATHS["rules"], [])
    assert looked(capsys)[0] == (f"{KEY} is at github.com/{SLUG}, a public repo. gh is "
                                 f"signed in there as {LOGIN}.")


def test_an_unknown_project_is_refused(fenced, capsys):
    assert main(["ci", "nothing-here"]) != 0
    assert "nothing-here" in capsys.readouterr().err


def test_the_free_refusal_alone_on_one_read_leaves_the_tests_unknown(project, gh, capsys):
    flows(project, gh, test=EVERY)
    gh.answer(PATHS["rules"], [])
    lines = looked(capsys)
    assert lines[-2].startswith(f"Moxi can't tell which tests {KEY} requires: GitHub "
                                "refused only one of the two reads")
    assert FREE_403
