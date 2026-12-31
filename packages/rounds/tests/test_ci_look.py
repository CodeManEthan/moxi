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


@pytest.mark.parametrize(("paths", "why"), [
    ("['!docs/**']", "its filter has `!` patterns alone"),
    ("['src/[']", "the pattern 'src/[' has a [ that isn't closed"),
    ("['a??']", "the pattern 'a??' has a ? with nothing before it"),
])
def test_a_path_filter_that_can_t_be_read_leaves_the_tests_unknown(project, gh, capsys,
                                                                   paths, why):
    flows(project, gh, docs=f"on:\n  push:\n    paths: {paths}\n" + JOBS)
    lines = looked(capsys)
    assert lines[1] == f"Its CI: .github/workflows/docs.yml, which Moxi can't read: {why}."
    assert lines[-2] == f"Moxi can't tell which tests {KEY} requires: docs.yml: {why}."
    assert lines[-1] == CANT
    assert not any("not waited for" in one for one in lines)


def test_a_job_for_any_event_but_a_push_is_said_to_be_held(project, gh, capsys):
    both = ("on: [push, pull_request]\njobs:\n  test:\n    runs-on: x\n    steps: []\n"
            "  preview:\n    if: github.event_name != 'push'\n    runs-on: x\n"
            "    steps: []\n")
    flows(project, gh, test=both)
    lines = looked(capsys)
    assert ("preview, in test.yml, is meant for a pull request, and Moxi opens none, so a "
            "build whose run skips it would be held for ever.") in lines
    assert not any(one.startswith("Not waited for") for one in lines)


def test_a_job_that_needs_a_skippable_one_is_named_all_the_way_down(project, gh, capsys):
    deploy = EVERY + ("  deploy:\n    if: github.ref == 'refs/heads/main'\n"
                      "    runs-on: x\n    steps: []\n"
                      "  smoke:\n    needs: deploy\n    runs-on: x\n    steps: []\n"
                      "  report:\n    needs: smoke\n    runs-on: x\n    steps: []\n")
    flows(project, gh, test=deploy)
    lines = looked(capsys)
    assert lines[3:] == [
        "Not waited for when its own condition skips it: deploy, in test.yml.",
        "Not waited for when a job it needs is skipped by its condition: smoke, in test.yml; "
        "report, in test.yml.",
        ci_look.NOT_COMPARED,
    ]


def test_a_workflow_switched_off_is_named_where_github_names_the_checks(project, gh, capsys):
    flows(project, gh, test=EVERY)
    gh.answer(PATHS["protection"], gh_kit.protection_body(("test", None)))
    gh.answer(PATHS["rules"], [])
    gh.answer(PATHS["workflows"], gh_kit.workflows_page(
        (1, ".github/workflows/test.yml", "disabled_manually")))
    assert looked(capsys)[-1] == (
        "test.yml is switched off on GitHub, so a check GitHub requires that comes from it "
        "would never come, and a build would be held for ever. Switch it on there, or take "
        "the file out.")


def test_a_job_that_calls_a_workflow_is_waited_for_whatever_its_condition(project, gh,
                                                                          capsys):
    caller = EVERY + ("  call:\n    if: github.ref == 'refs/heads/main'\n"
                      "    uses: ./.github/workflows/called.yml\n")
    flows(project, gh, test=caller)
    lines = looked(capsys)
    assert lines[2].startswith("A build would wait for: test.yml, every job.")
    assert lines[3:] == ["call, in test.yml, is waited for even when its condition skips "
                         "it, since what decides it isn't all in this file, so a build "
                         "whose run skips it would be held for ever."]


@pytest.mark.parametrize(("condition", "words"), [
    ("contains(github.event.head_commit.message, '[deploy]')",
     "its condition reads the commit message (github.event.head_commit.message)"),
    ("Contains(GitHub.Event.Pull_Request.Labels.*.Name, 'deploy')",
     "its condition reads the pull request's labels "
     "(github.event.pull_request.labels.*.name)"),
    ("github.event.forced", "its condition reads whether the push was forced, which a "
     "build's rebase sets (github.event.forced)"),
    ("toJSON(github) != ''", "its condition reads github, which Moxi can't tell apart from "
     "what a build writes"),
])
def test_a_job_held_by_what_a_build_writes_is_named_with_its_field(project, gh, capsys,
                                                                   condition, words):
    deploy = EVERY + (f"  deploy:\n    if: {condition}\n    runs-on: x\n    steps: []\n"
                      "  docs:\n    if: github.event.repository.fork == false\n"
                      "    runs-on: x\n    steps: []\n")
    flows(project, gh, test=deploy)
    lines = looked(capsys)
    assert lines[2].startswith("A build would wait for: test.yml. GitHub requires no check")
    assert lines[3:] == [
        "Not waited for when its own condition skips it: docs, in test.yml.",
        f"A build is held whenever deploy, in test.yml, is skipped, since {words}.",
        ci_look.NOT_COMPARED,
    ]


def test_a_job_held_through_a_job_it_reads_or_the_top_level_env_is_named(project, gh,
                                                                         capsys):
    fed = ("on: push\njobs:\n  test:\n    runs-on: x\n    outputs:\n"
           "      go: ${{ steps.s.outputs.go }}\n"
           "    steps: [{id: s, run: 'echo ${{ github.event.head_commit.message }}'}]\n"
           "  deploy:\n    needs: test\n    if: needs.test.outputs.go == 'yes'\n"
           "    runs-on: x\n    steps: []\n")
    by_env = ("on: push\nenv:\n  WORDS: ${{ github.event.pull_request.title }}\n" + JOBS
              + "  deploy:\n    if: github.ref == 'refs/heads/main'\n    runs-on: x\n"
                "    steps: []\n")
    flows(project, gh, fed=fed, env=by_env)
    lines = looked(capsys)
    assert ("A build is held whenever deploy, in fed.yml, is skipped, since test, a job its "
            "condition reads, reads the commit message "
            "(github.event.head_commit.message).") in lines
    assert ("A build is held whenever deploy, in env.yml, is skipped, since the file's "
            "top-level env reads the pull request's title "
            "(github.event.pull_request.title).") in lines
    assert not any(one.startswith("Not waited for") for one in lines)


def test_what_is_not_compared_names_a_step_s_own_look_up_and_vars():
    assert "what a step of such a job looks up by itself" in ci_look.NOT_COMPARED
    assert "vars value" in ci_look.NOT_COMPARED


TANGLE = ("on: [push, pull_request]\njobs:\n  test:\n    runs-on: x\n    steps: []\n"
          "  deploy:\n    if: github.ref == 'refs/heads/main'\n    runs-on: x\n    steps: []\n"
          "  smoke:\n    needs: deploy\n    runs-on: x\n    steps: []\n"
          "  audit:\n    needs: deploy\n"
          "    if: contains(github.event.head_commit.message, 'go')\n"
          "    runs-on: x\n    steps: []\n"
          "  after_audit:\n    needs: audit\n    runs-on: x\n    steps: []\n"
          "  call_job:\n    needs: deploy\n    if: always()\n"
          "    uses: ./.github/workflows/called.yml\n"
          "  after_call:\n    needs: call_job\n    runs-on: x\n    steps: []\n"
          "  preview:\n    if: github.event_name != 'push'\n    runs-on: x\n    steps: []\n"
          "  after_preview:\n    needs: preview\n    runs-on: x\n    steps: []\n"
          "  gate:\n    uses: ./.github/workflows/gate.yml\n"
          "  gated:\n    needs: gate\n    if: needs.gate.outputs.ok == 'yes'\n"
          "    runs-on: x\n    steps: []\n"
          "  after_gated:\n    needs: gated\n    runs-on: x\n    steps: []\n")


def _named_in(lines: list[str], start: str) -> set[str]:
    found = set()
    for line in lines:
        if line.startswith(start):
            found |= {one.split(", in ")[0] for one in
                      line.removeprefix(start).removesuffix(".").split("; ")}
    return found


def test_no_job_stands_in_two_lines_of_the_look_that_contradict(project, gh, capsys):
    flows(project, gh, test=TANGLE)
    lines = looked(capsys)
    excused = (_named_in(lines, "Not waited for when its own condition skips it: ")
               | _named_in(lines, "Not waited for when a job it needs is skipped by its "
                                  "condition: "))
    held = {line.split(", in ")[0].removeprefix("A build is held whenever ")
            for line in lines if ", in test.yml, is" in line or "is held whenever" in line}
    assert excused == {"deploy", "smoke"}, lines
    assert held == {"audit", "call_job", "preview", "gated"}
    assert not excused & held
    assert not any("after_" in one for one in lines), lines


def test_a_job_that_needs_one_meant_for_a_pull_request_is_waited_for(project, gh, capsys):
    meant = ("on: [push, pull_request]\njobs:\n  test:\n    runs-on: x\n    steps: []\n"
             "  preview:\n    if: github.event_name != 'push'\n    runs-on: x\n"
             "    steps: []\n"
             "  after_preview:\n    needs: preview\n    runs-on: x\n    steps: []\n")
    flows(project, gh, test=meant)
    lines = looked(capsys)
    assert lines[2].startswith("A build would wait for: test.yml, every job.")
    assert not any(one.startswith("Not waited for") for one in lines)
    assert not any("after_preview" in one for one in lines)
