"""The workflow files read at a commit: which run for a pushed branch or a pull request into
the target, with their filters and jobs, "not known" wherever the files can't say, and
what decides whether a job runs, compared between the tip's files and the target's."""

from __future__ import annotations

import pytest

from moxi_rounds import ci_look
from moxi_rounds import ci_workflows as wf

FLOW = ".github/workflows/test.yml"
BRANCH = "moxi/fix-thing-a1b2c3"


def flow(text: str, path: str = FLOW) -> wf.Workflow:
    return wf.parse(path, text)


def push(text: str, branch: str = BRANCH, changed=None) -> str:
    return wf.for_push(flow(text), branch, changed).word


def pull(text: str, target: str = "main", changed=None) -> str:
    return wf.for_pull_request(flow(text), target, changed).word


JOBS = "jobs:\n  test:\n    runs-on: ubuntu-latest\n    steps: [{run: pytest}]\n"


# -- triggers: `on` as a word, a list or a table ------------------------------------------


@pytest.mark.parametrize("on", ["on: push\n", "on: [push, pull_request]\n",
                                "on:\n  push:\n  pull_request:\n",
                                "on:\n  push: {}\n", "on:\n  push: null\n", "on:\n  push: ~\n",
                                "'on': push\n"])
def test_a_push_with_no_filter_runs_for_every_pushed_branch(on):
    found = wf.for_push(flow(on + JOBS), BRANCH)
    assert (found.word, found.why) == (wf.RUNS, "it runs for every pushed branch")


def test_on_read_as_true_by_a_yaml_1_1_reader_is_read_as_on():
    found = flow("on: push\n" + JOBS)
    assert found.problem is None
    assert set(found.events) == {"push"}
    assert flow("true: push\n" + JOBS).problem == "names no `on`"


def test_a_pull_request_only_workflow_runs_for_no_push_and_for_a_pull_request():
    text = "on:\n  pull_request:\n    branches: [main]\n" + JOBS
    assert push(text) == wf.NOT_RUN
    assert pull(text) == wf.RUNS
    assert pull(text, target="release") == wf.NOT_RUN


def test_the_starter_file_runs_on_a_push_to_main_and_no_build_branch():
    text = ("on:\n  push:\n    branches: [ \"main\" ]\n  pull_request:\n"
            "    branches: [ \"main\" ]\n" + JOBS)
    assert push(text) == wf.NOT_RUN
    assert push(text, branch="main") == wf.RUNS
    assert pull(text) == wf.RUNS


@pytest.mark.parametrize(("branches", "word"), [
    ("[main, 'moxi/**']", wf.RUNS),
    ("['moxi/*']", wf.RUNS),
    ("['*']", wf.NOT_RUN),
    ("['**']", wf.RUNS),
    ("['moxi/**', '!moxi/fix-*']", wf.NOT_RUN),
    ("['**', '!main']", wf.RUNS),
    ("['moxi/fix-thing-a1b2c[0-9]']", wf.RUNS),
    ("['moxi/fix-thing-a1b2c[a-b]']", wf.NOT_RUN),
    ("['moxi/fixx?-thing-*']", wf.RUNS),
    ("['moxi/fix+-thing-*']", wf.RUNS),
])
def test_a_branch_filter_reads_as_github_s_patterns_do(branches, word):
    assert push(f"on:\n  push:\n    branches: {branches}\n" + JOBS) == word


def test_star_does_not_match_against_a_slash_and_two_stars_do():
    text = "on:\n  push:\n    branches: ['*']\n" + JOBS
    assert push(text, branch="topic") == wf.RUNS
    assert push(text, branch="moxi/topic") == wf.NOT_RUN


@pytest.mark.parametrize(("ignored", "word"), [
    ("[main]", wf.RUNS), ("['moxi/**']", wf.NOT_RUN), ("['*']", wf.RUNS)])
def test_branches_ignore_leaves_out_what_it_matches(ignored, word):
    assert push(f"on:\n  push:\n    branches-ignore: {ignored}\n" + JOBS) == word


def test_tags_only_runs_for_no_branch_and_tags_beside_branches_leave_branches_alone():
    assert push("on:\n  push:\n    tags: ['v*']\n" + JOBS) == wf.NOT_RUN
    assert push("on:\n  push:\n    tags: ['v*']\n    branches: ['**']\n" + JOBS) == wf.RUNS


@pytest.mark.parametrize("filters", [
    "branches: ['!main']",
    "branches-ignore: ['!main']",
    "branches: [main]\n    branches-ignore: [dev]",
    "branches: ['moxi/[a-']",
    "branches: ['?x']",
    "branches: []",
    "branches: {a: b}",
    "branch: [main]",
    "paths: [src/**]\n    paths-ignore: [docs/**]",
])
def test_a_filter_that_can_t_be_read_for_sure_is_not_known(filters):
    assert push(f"on:\n  push:\n    {filters}\n" + JOBS, changed=["src/a.py"]) == wf.NOT_KNOWN


def test_a_path_filter_takes_the_build_s_files_in_or_leaves_them_out():
    text = "on:\n  push:\n    paths: ['src/**', '!src/docs/**']\n" + JOBS
    assert push(text) == wf.BY_PATHS
    assert push(text, changed=["src/a/b.py"]) == wf.RUNS
    assert push(text, changed=["README.md", "src/docs/x.md"]) == wf.NOT_RUN
    assert push(text, changed=[]) == wf.NOT_RUN


def test_paths_ignore_runs_unless_every_changed_file_is_left_out():
    text = "on:\n  push:\n    paths-ignore: ['docs/**', '*.md']\n" + JOBS
    assert push(text, changed=["docs/a.md", "README.md"]) == wf.NOT_RUN
    assert push(text, changed=["docs/a.md", "src/a.py"]) == wf.RUNS
    assert push(text, changed=["sub/README.md"]) == wf.RUNS


def test_more_changed_files_than_github_reads_is_not_known():
    text = "on:\n  push:\n    paths: ['src/**']\n" + JOBS
    assert push(text, changed=[f"f{n}" for n in range(301)]) == wf.NOT_KNOWN


def test_a_pull_request_reads_its_target_name_types_and_paths():
    assert pull("on:\n  pull_request:\n    types: [labeled]\n" + JOBS) == wf.NOT_RUN
    assert pull("on:\n  pull_request:\n    types: [opened, labeled]\n" + JOBS) == wf.RUNS
    assert pull("on:\n  pull_request_target:\n    branches-ignore: [main]\n" + JOBS) == \
        wf.NOT_RUN
    assert pull("on:\n  pull_request:\n    paths: [src/**]\n" + JOBS,
                changed=["docs/x"]) == wf.NOT_RUN
    assert pull("on:\n  pull_request:\n    tags: [v1]\n" + JOBS) == wf.NOT_KNOWN


def test_workflow_call_alone_never_runs_by_itself():
    found = wf.for_push(flow("on: workflow_call\n" + JOBS), BRANCH)
    assert (found.word, found.why) == (wf.NOT_RUN,
                                       "it runs only when another workflow calls it")
    assert pull("on: workflow_call\n" + JOBS) == wf.NOT_RUN


def test_a_workflow_started_by_another_s_end_is_not_known():
    text = "on:\n  workflow_run:\n    workflows: [test]\n    types: [completed]\n" + JOBS
    found = wf.for_push(flow(text), BRANCH)
    assert found.word == wf.NOT_KNOWN
    assert found.why == "test.yml starts when another workflow ends"
    assert pull(text) == wf.NOT_KNOWN
    assert push("on: [push, workflow_run]\n" + JOBS) == wf.NOT_KNOWN


def test_an_anchor_is_read_as_yaml_reads_it():
    text = ("on:\n  push:\n    branches: &ours ['moxi/**']\n  pull_request:\n"
            "    branches: *ours\n" + JOBS)
    assert push(text) == wf.RUNS
    assert pull(text) == wf.NOT_RUN
    assert pull(text, target="moxi/x") == wf.RUNS


@pytest.mark.parametrize(("text", "problem"), [
    ("on: [push\n", "is not YAML that can be read"),
    ("- push\n", "is not a table"),
    ("name: x\n" + JOBS, "names no `on`"),
    ("on: push\n", "names no jobs"),
    ("on: push\njobs: {}\n", "names no jobs"),
    ("on: {}\n" + JOBS, "has an `on` that names no event"),
])
def test_a_file_that_can_t_be_read_is_not_known_for_every_question(text, problem):
    found = flow(text)
    assert found.problem.startswith(problem)
    assert push(text) == wf.NOT_KNOWN
    assert pull(text) == wf.NOT_KNOWN


# -- the files at a commit ------------------------------------------------------------------


def test_the_files_are_read_at_a_commit_from_their_own_place_alone(git_repo):
    git_repo.commit(FLOW, "on: push\n" + JOBS)
    git_repo.commit(".github/workflows/docs.yaml", "on: pull_request\n" + JOBS)
    git_repo.commit(".github/workflows/bad.yml", "on: [push\n")
    git_repo.commit(".github/workflows/sub/inner.yml", "on: push\n" + JOBS)
    git_repo.commit(".github/workflows/notes.txt", "not a workflow")
    tip = git_repo.commit("other.yml", "on: push\n" + JOBS)

    files = wf.read_at(git_repo.root, tip)

    assert files.problem is None
    assert [one.path for one in files.workflows] == [
        ".github/workflows/bad.yml", ".github/workflows/docs.yaml", FLOW]
    assert files.by_path(".github/workflows/bad.yml").problem.startswith("is not YAML")
    assert files.by_path(FLOW).jobs[0].key == "test"


def test_a_file_that_is_not_utf8_comes_back_unread(git_repo):
    path = git_repo.root / FLOW
    path.parent.mkdir(parents=True)
    path.write_bytes(b"on: push\nname: \xff\xfe\n" + JOBS.encode())
    git_repo.git("add", "--", FLOW)
    git_repo.git("commit", "-q", "-m", "a file")

    files = wf.read_at(git_repo.root, git_repo.rev())

    assert files.workflows[0].problem == "is not UTF-8 text"
    assert wf.for_push(files.workflows[0], BRANCH).word == wf.NOT_KNOWN


def test_a_commit_with_no_workflow_files_has_none_and_a_missing_commit_says_so(git_repo):
    assert wf.read_at(git_repo.root, git_repo.rev()).workflows == ()
    missing = wf.read_at(git_repo.root, "0" * 40)
    assert missing.problem.startswith("git could not list .github/workflows")


def test_a_file_at_the_target_and_not_at_the_tip_is_found_missing(git_repo):
    target = git_repo.commit(FLOW, "on: push\n" + JOBS)
    git_repo.git("rm", "-q", "--", FLOW)
    git_repo.git("commit", "-q", "-m", "take it out")
    tip = git_repo.rev()

    assert wf.read_at(git_repo.root, target).by_path(FLOW) is not None
    assert wf.read_at(git_repo.root, tip).by_path(FLOW) is None


# -- what decides whether a job runs ----------------------------------------------------------

DEPLOY = """\
on: push
env:
  STAGE: one
jobs:
  build:
    runs-on: ubuntu-latest
    outputs:
      ready: ${{ steps.r.outputs.ready }}
    steps: [{id: r, run: echo}]
  test:
    needs: build
    runs-on: ubuntu-latest
    steps: [{run: pytest}]
  deploy:
    needs: [build, test]
    if: github.ref == 'refs/heads/main' && needs.build.outputs.ready == 'yes'
    runs-on: ubuntu-latest
    steps: [{run: ./deploy}]
"""


def test_a_job_s_own_old_if_reads_the_same_and_is_alike():
    assert wf.alike(flow(DEPLOY), flow(DEPLOY), "deploy")
    assert [one.key for one in wf.skippable(flow(DEPLOY))] == ["deploy"]


@pytest.mark.parametrize(("old", "new"), [
    ("if: github.ref == 'refs/heads/main' &&", "if: github.ref != 'refs/heads/main' &&"),
    ("needs: [build, test]", "needs: [build]"),
    ("  STAGE: one", "  STAGE: two"),
    ("on: push", "on: [push, pull_request]"),
    ("ready: ${{ steps.r.outputs.ready }}", "ready: yes"),
    ("steps: [{id: r, run: echo}]", "steps: [{id: r, run: echo yes}]"),
])
def test_a_change_to_anything_that_decides_the_job_makes_it_unlike(old, new):
    assert old in DEPLOY
    assert not wf.alike(flow(DEPLOY.replace(old, new)), flow(DEPLOY), "deploy")


def test_a_change_to_a_job_the_if_does_not_read_leaves_it_alike():
    changed = DEPLOY.replace("steps: [{run: pytest}]", "steps: [{run: pytest -x}]")
    assert wf.alike(flow(changed), flow(DEPLOY), "deploy")


def test_needs_whole_reads_every_job_it_needs_all_the_way_down():
    text = DEPLOY.replace("&& needs.build.outputs.ready == 'yes'",
                          "&& !contains(needs.*.result, 'failure')")
    changed = text.replace("steps: [{run: pytest}]", "steps: [{run: pytest -x}]")
    assert wf.reads_of(flow(text).job("deploy")) == ("build", "test")
    assert not wf.alike(flow(changed), flow(text), "deploy")
    by_json = DEPLOY.replace("needs.build.outputs.ready == 'yes'", "toJSON(needs) != ''")
    assert wf.reads_of(flow(by_json).job("deploy")) == ("build", "test")


def test_a_job_read_through_one_it_needs_is_compared_too():
    text = DEPLOY.replace("needs: build\n", "needs: build\n    if: needs.build.result == 'x'\n")
    text = text.replace("needs.build.outputs.ready == 'yes'", "needs.test.result == 'success'")
    changed = text.replace("steps: [{id: r, run: echo}]", "steps: [{id: r, run: echo 2}]")
    assert not wf.alike(flow(changed), flow(text), "deploy")


def test_a_job_the_build_added_or_one_it_can_t_tie_is_never_alike():
    target = flow(DEPLOY)
    added = flow(DEPLOY + "  extra:\n    if: false\n    runs-on: x\n    steps: []\n")
    assert not wf.alike(added, target, "extra")
    assert not wf.alike(flow(DEPLOY), None, "deploy")
    unread = DEPLOY.replace("needs.build.outputs", "needs.other.outputs")
    assert wf.decides(flow(unread), "deploy") is None
    assert not wf.alike(flow(unread), flow(unread), "deploy")
    assert wf.decides(flow("on: [push\n"), "deploy") is None


def test_needs_in_brackets_is_read_by_its_name():
    text = DEPLOY.replace("needs.build.outputs.ready", "needs['build'].outputs.ready")
    assert wf.reads_of(flow(text).job("deploy")) == ("build",)


def test_filters_alike_compares_on_whole():
    text = "on:\n  push:\n    paths: [src/**]\n" + JOBS
    assert wf.filters_alike(flow(text), flow(text))
    assert not wf.filters_alike(flow(text.replace("src/**", "lib/**")), flow(text))
    assert not wf.filters_alike(flow(text), None)


@pytest.mark.parametrize(("condition", "speaks"), [
    ("github.event_name == 'pull_request'", True),
    ("github.event.pull_request.draft == false", True),
    ("github['event']['number'] != 0", True),
    ("github.event['number'] != 0", True),
    ("github['event'].number != 0", True),
    ("github.head_ref != ''", True),
    ("startsWith(github.base_ref, 'rel')", True),
    ("github.event_name == 'workflow_dispatch'", True),
    ("github.event_name == 'push'", False),
    ("github.ref == 'refs/heads/main'", False),
])
def test_a_job_meant_for_the_pull_request_is_told_by_its_if(condition, speaks):
    text = f"on: [push, pull_request]\njobs:\n  one:\n    if: {condition}\n    runs-on: x\n"
    assert wf.speaks_of_pull_request(flow(text).job("one")) is speaks


@pytest.mark.parametrize(("condition", "meant_for_pull_request"), [
    ("needs.gate.outputs.is_pr == 'true'", True),
    ("needs['gate']['outputs']['is_pr'] == 'true'", True),
    ("env.IS_PR == 'true'", True),
    ("env['IS_PR'] == 'true'", True),
    ("needs.gate.outputs.ready == 'true'", False),
    ("needs.gate.result == 'success'", False),
    ("env.READY == 'true'", False),
    ("vars.READY == 'true'", False),
    ("contains('env.IS_PR', vars.READY)", False),
])
def test_the_look_follows_only_the_condition_s_references(condition, meant_for_pull_request):
    text = """\
on: [push, pull_request]
env:
  IS_PR: ${{ github.event_name == 'pull_request' }}
  READY: 'true'
jobs:
  gate:
    runs-on: x
    outputs:
      is_pr: ${{ github.event_name == 'pull_request' }}
      ready: 'true'
    steps:
      - run: echo ${{ github.event_name }}
  preview:
    needs: gate
    if: "CONDITION"
    runs-on: x
    steps:
      - run: echo ${{ github.event_name }}
"""
    parsed = flow(text.replace("CONDITION", condition))
    excused, meant = ci_look._excused(parsed, "main", pull_only=False)
    assert [job.key for job in excused] == ([] if meant_for_pull_request else ["preview"])
    assert [job.key for job in meant] == (["preview"] if meant_for_pull_request else [])


@pytest.mark.parametrize(("condition", "meant_for_pull_request"), [
    ("env.EV == 'push'", False),
    ("env['EV'] == 'push'", False),
    ("'push' == env.EV", False),
    ("env.EV_BRACKET == 'push'", False),
    ("env.EV == 'push' && github.ref == 'refs/heads/main'", False),
    ("${{ env.EV == 'push' }}", False),
    ("needs.gate.outputs.ev == 'push'", False),
    ("needs['gate']['outputs']['ev'] == 'push'", False),
    ("'push' == needs.gate.outputs.ev", False),
    ("needs.gate.outputs.ev_bracket == 'push'", False),
    ("needs.gate.outputs.ev == 'push' && github.ref == 'refs/heads/main'", False),
    ("env.EV == 'pull_request'", True),
    ("env['EV'] == 'pull_request'", True),
    ("needs.gate.outputs.ev == 'pull_request'", True),
    ("needs['gate']['outputs']['ev'] == 'pull_request'", True),
    ("env.EV != 'push'", True),
    ("needs.gate.outputs.ev != 'push'", True),
    ("env.EV != 'pull_request'", True),
    ("needs.gate.outputs.ev != 'pull_request'", True),
    ("env.EV == 'push' || github.ref == 'refs/heads/main'", True),
    ("!(env.EV == 'push')", True),
    ("env.EV == 'workflow_dispatch'", True),
    ("needs.gate.outputs.ev == 'push' || github.ref == 'refs/heads/main'", True),
    ("env.EV == 'push' && env.IS_PR == 'true'", True),
    ("env.PREFIXED == 'push'", True),
    ("env.IS_PR == 'true'", True),
    ("env.IS_PUSH == 'true'", False),
    ("needs.gate.outputs.is_pr == 'true'", True),
    ("needs.gate.outputs.is_push == 'true'", False),
])
def test_an_event_name_passthrough_reads_with_the_job_s_comparison(
        condition, meant_for_pull_request):
    text = """\
on: [push, pull_request]
env:
  EV: ${{ github.event_name }}
  EV_BRACKET: ${{ github['event_name'] }}
  IS_PR: ${{ github.event_name == 'pull_request' }}
  IS_PUSH: ${{ github.event_name == 'push' }}
  PREFIXED: prefix-${{ github.event_name }}
jobs:
  gate:
    runs-on: x
    outputs:
      ev: ${{ github.event_name }}
      ev_bracket: ${{ github['event_name'] }}
      is_pr: ${{ github.event_name == 'pull_request' }}
      is_push: ${{ github.event_name == 'push' }}
    steps:
      - run: echo ${{ github.event_name }}
  preview:
    needs: gate
    if: "CONDITION"
    runs-on: x
    steps:
      - run: echo ok
"""
    parsed = flow(text.replace("CONDITION", condition))
    assert wf.speaks_of_pull_request(parsed.job("preview"), flow=parsed) is meant_for_pull_request
    excused, meant = ci_look._excused(parsed, "main", pull_only=False)
    assert [job.key for job in excused] == ([] if meant_for_pull_request else ["preview"])
    assert [job.key for job in meant] == (["preview"] if meant_for_pull_request else [])


# -- a filter that can't be read is not known, with the changed files given or not --------


@pytest.mark.parametrize("key", ["paths", "paths-ignore"])
@pytest.mark.parametrize("patterns", ["['src/[']", "['a??']", "['src/**', 'lib/\\']",
                                      "['docs/**', '+x']"])
def test_a_path_filter_that_can_t_be_read_is_not_known_without_the_files(key, patterns):
    text = f"on:\n  push:\n    {key}: {patterns}\n" + JOBS
    assert push(text) == wf.NOT_KNOWN
    assert push(text, changed=["src/main.py"]) == wf.NOT_KNOWN
    assert pull(text.replace("push:", "pull_request:")) == wf.NOT_KNOWN


@pytest.mark.parametrize(("key", "patterns", "why"), [
    ("paths", "['!docs/**']", "its filter has `!` patterns alone"),
    ("paths-ignore", "['docs/**', '!docs/keep.md']", "its `-ignore` filter has a `!` pattern"),
])
def test_a_path_filter_of_bangs_alone_or_a_bang_in_ignore_is_not_known_without_files(
        key, patterns, why):
    found = wf.for_push(flow(f"on:\n  push:\n    {key}: {patterns}\n" + JOBS), BRANCH)
    assert (found.word, found.why) == (wf.NOT_KNOWN, f"test.yml: {why}")


def test_a_branch_ignore_pattern_after_one_that_matches_is_still_read():
    text = "on:\n  push:\n    branches-ignore: ['moxi/**', 'x[']\n" + JOBS
    assert push(text) == wf.NOT_KNOWN


# -- GitHub's own table of filter patterns ----------------------------------------------------


@pytest.mark.parametrize(("patterns", "taken", "left"), [
    (["*"], ["README.md", "server.rb"], ["docs/README.md"]),
    (["*.jsx?"], ["page.js", "page.jsx"], ["page.jsxx"]),
    (["**"], ["all/the/files.md", "top.md"], []),
    (["*.js"], ["app.js", "index.js"], ["js/index.js"]),
    (["**.js"], ["index.js", "js/index.js", "src/js/app.js"], ["index.jsx"]),
    (["docs/*"], ["docs/README.md", "docs/file.txt"], ["docs/mona/octocat.txt"]),
    (["docs/**"], ["docs/README.md", "docs/mona/octocat.txt"], ["README.md"]),
    (["docs/**/*.md"], ["docs/README.md", "docs/mona/hello-world.md",
                        "docs/a/markdown/file.md"], ["docs/a/file.txt"]),
    (["**/docs/**"], ["docs/hello.md", "dir/docs/my-file.txt", "space/docs/plan/space.doc"],
     ["mydocs/a.md"]),
    (["**/README.md"], ["README.md", "js/README.md"], ["README.mdx"]),
    (["**/*src/**"], ["a/src/app.js", "my-src/code/js/app.js"], ["src.js"]),
    (["**/*-post.md"], ["my-post.md", "path/their-post.md"], ["post.md"]),
    (["**/migrate-*.sql"], ["migrate-10909.sql", "db/migrate-v1.0.sql",
                            "db/sept/migrate-v1.sql"], ["migrate.sql"]),
    (["*.md", "!README.md"], ["hello.md"], ["README.md", "docs/hello.md"]),
    (["*.md", "!README.md", "README*"], ["hello.md", "README.md", "README.doc"], []),
    (["src/**/*.py"], ["src/main.py", "src/a/b/main.py"], ["main.py"]),
    (["a**/b"], ["a/b", "ax/b"], ["ab"]),
])
def test_paths_read_as_github_s_table_of_patterns(patterns, taken, left):
    for name in taken:
        assert wf.takes_in(patterns, name), name
    for name in left:
        assert not wf.takes_in(patterns, name), name
    text = f"on:\n  push:\n    paths: {patterns!r}\n" + JOBS
    for name in taken:
        assert push(text, changed=[name]) == wf.RUNS
    for name in left:
        assert push(text, changed=[name]) == wf.NOT_RUN


@pytest.mark.parametrize(("patterns", "taken", "left"), [
    (["feature/*"], ["feature/my-branch", "feature/your-branch"], ["feature/a/b"]),
    (["feature/**"], ["feature/beta-a/my-branch", "feature/your-branch",
                      "feature/mona/the/octocat"], ["features/x"]),
    (["main", "releases/mona-the-octocat"], ["main", "releases/mona-the-octocat"],
     ["releases"]),
    (["*"], ["main", "releases"], ["releases/1"]),
    (["**"], ["main", "releases/1"], []),
    (["*feature"], ["mona-feature", "feature", "ver-10-feature"], ["feature/x"]),
    (["v2*"], ["v2", "v2.0", "v2.9"], ["v3"]),
    (["v[12].[0-9]+.[0-9]+"], ["v1.10.1", "v2.0.0"], ["v3.0.0", "v1.x.1"]),
    (["**/fix"], ["fix", "moxi/fix"], ["prefix"]),
])
def test_branches_read_as_github_s_table_of_patterns(patterns, taken, left):
    for key, runs in (("branches", wf.RUNS), ("branches-ignore", wf.NOT_RUN)):
        text = f"on:\n  push:\n    {key}: {patterns!r}\n" + JOBS
        other = wf.NOT_RUN if runs == wf.RUNS else wf.RUNS
        for name in taken:
            assert push(text, branch=name) == runs, (key, name)
        for name in left:
            assert push(text, branch=name) == other, (key, name)


def test_paths_ignore_with_two_stars_and_a_slash_takes_in_names_at_the_top_too():
    text = "on:\n  push:\n    paths-ignore: ['**/README.md']\n" + JOBS
    assert push(text, changed=["README.md"]) == wf.NOT_RUN
    assert push(text, changed=["README.md", "src/main.py"]) == wf.RUNS


# -- needs read in any case -----------------------------------------------------------------


@pytest.mark.parametrize("read", ["Needs.build.outputs.ready", "NEEDS.build.outputs.ready",
                                  "needs.Build.outputs.ready", "NEEDS['BUILD'].outputs.ready"])
def test_needs_and_the_job_it_names_are_read_in_any_case(read):
    text = DEPLOY.replace("needs.build.outputs.ready", read)
    assert wf.reads_of(flow(text).job("deploy")) == ("build",)
    changed = text.replace("ready: ${{ steps.r.outputs.ready }}", "ready: yes")
    assert not wf.alike(flow(changed), flow(text), "deploy")


def test_needs_whole_in_another_case_reads_every_job_it_needs():
    text = DEPLOY.replace("needs.build.outputs.ready == 'yes'", "toJSON(NEEDS) != ''")
    assert wf.reads_of(flow(text).job("deploy")) == ("build", "test")


# -- a reusable workflow is never alike --------------------------------------------------------


CALLER = """\
on: push
jobs:
  call:
    if: github.ref == 'refs/heads/main'
    uses: ./.github/workflows/called.yml
    with: {run: true}
"""
CALLED_FLOW = """\
on:
  workflow_call:
    inputs:
      run: {type: boolean}
jobs:
  inner:
    if: inputs.run
    runs-on: x
    steps: [{run: pytest}]
"""


def test_a_job_that_calls_a_workflow_is_never_alike_whatever_its_with_says():
    assert wf.decides(flow(CALLER), "call") is None
    assert not wf.alike(flow(CALLER), flow(CALLER), "call")
    flipped = CALLER.replace("{run: true}", "{run: false}")
    assert not wf.alike(flow(flipped), flow(CALLER), "call")


@pytest.mark.parametrize("on", ["on:\n  workflow_call:\n", "on: [push, workflow_call]\n"])
def test_the_jobs_of_a_workflow_a_call_starts_are_never_alike(on):
    text = CALLED_FLOW.replace(CALLED_FLOW.split("jobs:")[0], on)
    assert wf.decides(flow(text), "inner") is None
    assert not wf.alike(flow(text), flow(text), "inner")
    assert wf.decides(flow(CALLED_FLOW), "inner") is None


# -- any read of the event is meant for the pull request, but a push alone ---------------------


@pytest.mark.parametrize(("condition", "speaks"), [
    ("github.event_name != 'push'", True),
    ("\"!(github.event_name == 'push')\"", True),
    ("contains(fromJSON('[\"pull_request\", \"merge_group\"]'), github.event_name)", True),
    ("contains('merge_group workflow_dispatch', github.event_name)", True),
    ("fromJSON(github.event_name == 'push')", True),
    ("github['event_name'] != 'push'", True),
    ("GitHub.Event_Name != 'PUSH'", True),
    ("\"github.event_name == 'push' || github.ref == 'refs/heads/main'\"", True),
    ("\"github.event_name == 'push' && github.event_name != 'x'\"", True),
    ("startsWith(github.ref, 'refs/pull/')", True),
    ("github.event.number > 0", True),
    ("toJSON(github) != ''", True),
    ("contains(toJSON(github.event), 'draft')", True),
    ("github[format('event_{0}', 'name')] != 'push'", True),
    ("GITHUB.HEAD_REF != ''", True),
    ("github.event_name == 'push'", False),
    ("\"'push' == github.event_name\"", False),
    ("\"${{ github.event_name == 'push' && github.ref == 'refs/heads/main' }}\"", False),
    ("\"github['event_name'] == 'PUSH' && needs.x.result == 'success'\"", False),
    ("github.ref == 'refs/heads/main'", False),
])
def test_any_read_of_the_event_but_a_push_alone_is_meant_for_the_pull_request(condition,
                                                                               speaks):
    text = f"on: [push, pull_request]\njobs:\n  one:\n    if: {condition}\n    runs-on: x\n"
    job = flow(text).job("one")
    assert job.condition is not None
    assert wf.speaks_of_pull_request(job) is speaks


# -- the jobs skipped with a skipped one ------------------------------------------------------


def test_the_jobs_that_need_a_skippable_one_are_skipped_with_it_all_the_way_down():
    text = DEPLOY + ("  smoke:\n    needs: deploy\n    runs-on: x\n    steps: []\n"
                     "  report:\n    needs: [smoke]\n    runs-on: x\n    steps: []\n"
                     "  alone:\n    needs: test\n    runs-on: x\n    steps: []\n")
    found = flow(text)
    assert [one.key for one in wf.skippable(found)] == ["deploy"]
    assert [one.key for one in wf.skipped_with(found)] == ["smoke", "report"]


def test_a_skippable_job_is_one_that_may_be_excused_and_a_call_is_not():
    assert wf.skippable(flow(CALLER)) == ()
    unread = DEPLOY.replace("needs.build.outputs", "needs.other.outputs")
    assert wf.skippable(flow(unread)) == ()
    assert [one.key for one in wf.skippable(flow(DEPLOY))] == ["deploy"]


# -- what a build writes on GitHub excuses no job ---------------------------------------------

#: A field each kind of the build's own words lies in, each in plain and in another case.
WRITTEN = [
    ("github.event.head_commit.message", "github.event.head_commit.message"),
    ("GitHub.Event.Head_Commit.Message", "github.event.head_commit.message"),
    ("github['event']['head_commit']['message']", "github.event.head_commit.message"),
    ("GITHUB['EVENT'].HEAD_COMMIT[\"MESSAGE\"]", "github.event.head_commit.message"),
    ("github.event.commits[0].message", "github.event.commits[...]"),
    ("github.event.pull_request.labels.*.name", "github.event.pull_request.labels.*.name"),
    ("GITHUB.EVENT.PULL_REQUEST.LABELS.*.NAME", "github.event.pull_request.labels.*.name"),
    ("github.event.label.name", "github.event.label.name"),
    ("github.event.pull_request.title", "github.event.pull_request.title"),
    ("github.event.pull_request.body", "github.event.pull_request.body"),
    ("github.event.pull_request.draft", "github.event.pull_request.draft"),
    ("github.event.head_commit.author.name", "github.event.head_commit.author.name"),
    ("github.event.pull_request.head.label", "github.event.pull_request.head.label"),
    ("github.event.forced", "github.event.forced"),
    ("GitHub.Event.Forced", "github.event.forced"),
    ("github.event.comment.body", "github.event.comment.body"),
]
#: Reads Moxi can't tell apart from a field a build writes.
UNTOLD = [
    ("toJSON(github)", "github"),
    ("toJSON(GitHub)", "github"),
    ("toJSON(github.event)", "github.event"),
    ("toJSON(github['event'])", "github.event"),
    ("github.event[format('{0}', 'ref')]", "github.event[...]"),
    ("github[format('{0}', 'event')]", "github[...]"),
    ("github.event['head commit']", "github.event[...]"),
    ("github.event.*", "github.event.*"),
]
#: A field of each allowed kind, and reads of `github` outside `event`.
ALLOWED = [
    "github.event.repository.fork",
    "GitHub.Event.Repository.Full_Name",
    "github.event.pull_request.head.repo.fork",
    "github.event.pull_request.base.repo.full_name",
    "github.event.ref",
    "github.event.base_ref",
    "github.event.before",
    "github.event.after",
    "github.event.head_commit.id",
    "github['event']['head_commit']['id']",
    "github.event.number",
    "github.event.pull_request.number",
    "github.event.pull_request.head.ref",
    "github.event.pull_request.head.sha",
    "github.event.pull_request.base.ref",
    "github.event.pull_request.base.sha",
    "github.event.sender.login",
    "github.event.pusher.name",
    "github.event.pull_request.user.login",
    "github.event.action",
    "github.event.created",
    "github.event.deleted",
    "github.event.inputs.stage",
    "github.event.schedule",
    "github.event.pull_request.merged",
    "github.event_name",
    "github.ref",
    "github.actor",
    "GitHub['Event_Name']",
]

ON_ITS_OWN = """\
on: push
jobs:
  test:
    runs-on: x
    steps: [{run: pytest}]
  deploy:
    if: READ == 'yes'
    runs-on: x
    steps: [{run: ./deploy}]
"""


def _read(text: str) -> str:
    return ON_ITS_OWN.replace("READ", text)


@pytest.mark.parametrize(("read", "field"), WRITTEN + UNTOLD)
def test_a_job_whose_condition_reads_what_a_build_writes_is_held(read, field):
    text = flow(_read(read))
    held = wf.held_by(text, "deploy")
    assert held is not None
    assert (held.field, held.where) == (field, "its condition")
    assert not wf.alike(text, text, "deploy")
    assert wf.skippable(text) == ()


@pytest.mark.parametrize("read", ALLOWED)
def test_a_job_whose_condition_reads_only_allowed_fields_is_excused(read):
    text = flow(_read(read))
    assert wf.held_by(text, "deploy") is None
    assert wf.alike(text, text, "deploy")
    assert [one.key for one in wf.skippable(text)] == ["deploy"]


@pytest.mark.parametrize(("read", "field"), [
    ("github.event.head_commit.message", "github.event.head_commit.message"),
    ("GITHUB.EVENT.PULL_REQUEST.LABELS.*.NAME", "github.event.pull_request.labels.*.name"),
    ("toJSON(github.event)", "github.event"),
])
def test_a_job_fed_by_one_that_reads_what_a_build_writes_is_held(read, field):
    fed = DEPLOY.replace("steps: [{id: r, run: echo}]",
                         f"steps: [{{id: r, run: 'echo ${{{{ {read} }}}}'}}]")
    text = flow(fed)
    held = wf.held_by(text, "deploy")
    assert (held.field, held.where) == (field, "build, a job its condition reads,")
    assert not wf.alike(text, text, "deploy")
    assert wf.skippable(text) == ()


def test_a_job_the_fed_one_needs_is_read_too_and_its_if_whole():
    fed = DEPLOY.replace("needs: build\n",
                         "needs: build\n    if: github.event.head_commit.message != ''\n")
    fed = fed.replace("needs.build.outputs.ready == 'yes'", "needs.test.result == 'success'")
    held = wf.held_by(flow(fed), "deploy")
    assert (held.field, held.where) == ("github.event.head_commit.message",
                                        "test, a job its condition reads,")
    step_if = DEPLOY.replace("steps: [{id: r, run: echo}]",
                             "steps: [{id: r, if: GitHub.Event.Forced, run: echo}]")
    assert wf.held_by(flow(step_if), "deploy").field == "github.event.forced"


@pytest.mark.parametrize(("read", "field"), [
    ("github.event.head_commit.message", "github.event.head_commit.message"),
    ("GitHub.Event.Pull_Request.Title", "github.event.pull_request.title"),
    ("toJSON(github)", "github"),
])
def test_a_top_level_env_that_reads_what_a_build_writes_holds_the_job(read, field):
    text = flow(DEPLOY.replace("  STAGE: one", f"  STAGE: ${{{{ {read} }}}}"))
    held = wf.held_by(text, "deploy")
    assert (held.field, held.where) == (field, "the file's top-level env")
    assert not wf.alike(text, text, "deploy")


def test_what_a_job_its_condition_doesn_t_read_writes_holds_nothing():
    other = DEPLOY.replace("steps: [{run: pytest}]",
                           "steps: [{run: 'echo ${{ github.event.head_commit.message }}'}]")
    assert wf.held_by(flow(other), "deploy") is None
    assert wf.alike(flow(other), flow(other), "deploy")


def test_text_in_quotes_and_a_name_after_a_dot_are_no_read_of_github():
    assert wf.event_fields("'github.event.head_commit.message' == steps.github.outputs.x") \
        == ()
    assert wf.event_fields("'it''s github.event.x' && github.ref") == (("ref",),)
    assert wf.held_by(flow(_read("steps.github.outputs.x")), "deploy") is None


def test_held_says_the_field_in_words():
    held = wf.held_by(flow(_read("github.event.head_commit.message")), "deploy")
    assert held.words == "the commit message (github.event.head_commit.message)"
    held = wf.held_by(flow(_read("toJSON(github.event)")), "deploy")
    assert held.words == "github.event, which Moxi can't tell apart from what a build writes"
    held = wf.held_by(flow(_read("github.event.pull_request.head.label")), "deploy")
    assert held.words == "github.event.pull_request.head.label"


def test_forced_is_not_among_the_allowed_fields():
    assert ("forced",) not in wf.ALLOWED_EVENT_FIELDS
    assert all(isinstance(one, tuple) and one for one in wf.ALLOWED_EVENT_FIELDS)


# -- a job its condition reads that calls a workflow decides nothing here ---------------------


GATED = """\
on: push
jobs:
  gate:
    uses: ./.github/workflows/gate.yml
  mid:
    needs: gate
    runs-on: x
    outputs:
      ok: ${{ steps.r.outputs.ok }}
    steps: [{id: r, run: echo}]
  deploy:
    needs: [gate, mid]
    if: READ
    runs-on: x
    steps: [{run: ./deploy}]
"""


@pytest.mark.parametrize("read", [
    "needs.gate.outputs.ok == 'yes'",
    "needs.gate.result == 'success'",
    "Needs['gate'].Outputs.ok == 'yes'",
    "toJSON(needs) != ''",
    "needs.mid.outputs.ok == 'yes'",
    "needs.mid.result == 'success'",
])
def test_a_job_whose_condition_reads_a_call_directly_or_through_a_job_is_never_alike(read):
    text = flow(GATED.replace("READ", read))
    assert wf.decides(text, "deploy") is None
    assert not wf.alike(text, text, "deploy")
    assert wf.held_by(text, "deploy") is None
    assert wf.skippable(text) == ()
    assert wf.skipped_with(text) == ()


@pytest.mark.parametrize("read", ["needs.gate.outputs.ok == 'yes'",
                                  "needs.mid.result == 'success'"])
def test_a_call_that_passes_what_a_build_writes_leaves_the_job_waited_for(read):
    gate = ("    uses: ./.github/workflows/gate.yml\n"
            "    with: {message: '${{ github.event.head_commit.message }}'}\n")
    text = flow(GATED.replace("READ", read).replace(
        "    uses: ./.github/workflows/gate.yml\n", gate))
    assert wf.decides(text, "deploy") is None
    assert not wf.alike(text, text, "deploy")
    assert wf.skippable(text) == ()


def test_a_job_whose_condition_reads_no_call_stays_alike_beside_one():
    text = flow(GATED.replace("needs: [gate, mid]", "needs: [mid]").replace(
        "READ", "github.ref == 'refs/heads/main'"))
    assert wf.alike(text, text, "deploy")
    assert [one.key for one in wf.skippable(text)] == ["deploy"]


# -- only a job with no if: of its own is skipped with a skipped one ---------------------------


TANGLED = DEPLOY + """\
  audit:
    needs: deploy
    if: contains(github.event.head_commit.message, 'go')
    runs-on: x
    steps: []
  after_audit:
    needs: audit
    runs-on: x
    steps: []
  call_job:
    needs: deploy
    if: always()
    uses: ./.github/workflows/called.yml
  after_call:
    needs: call_job
    runs-on: x
    steps: []
  own_if:
    needs: deploy
    if: github.ref == 'refs/heads/main'
    runs-on: x
    steps: []
  after_own_if:
    needs: own_if
    runs-on: x
    steps: []
  smoke:
    needs: deploy
    runs-on: x
    steps: []
  report:
    needs: smoke
    runs-on: x
    steps: []
"""


def test_a_job_with_an_if_of_its_own_is_neither_skipped_with_nor_walked_through():
    found = flow(TANGLED)
    assert [one.key for one in wf.skippable(found)] == ["deploy", "own_if"]
    assert [one.key for one in wf.skipped_with(found)] == ["after_own_if", "smoke", "report"]
    assert wf.held_by(found, "audit") is not None
    assert [one.key for one in wf.skipped_with(found, [found.job("deploy")])] == [
        "smoke", "report"]
    assert wf.skipped_with(found, []) == ()


# -- github.* and github[*] read the whole of github ----------------------------------------


@pytest.mark.parametrize("read", ["contains(github.*, 'go')", "contains(github[*], 'go')",
                                  "contains(GitHub . *, 'go')", "toJSON(github.*.message)"])
def test_a_star_on_github_itself_holds_the_job(read):
    text = flow(_read(read))
    held = wf.held_by(text, "deploy")
    assert held is not None
    assert held.field.startswith("github.*")
    assert held.words.endswith("which Moxi can't tell apart from what a build writes")
    assert not wf.alike(text, text, "deploy")
    assert wf.skippable(text) == ()


@pytest.mark.parametrize("condition", ["contains(github.*, 'pull')",
                                       "contains(github[*], 'pull')",
                                       "contains(github.event.*, 'x')",
                                       "contains(github['event'][*], 'x')"])
def test_a_star_on_github_or_its_event_reads_the_event(condition):
    text = f"on: [push, pull_request]\njobs:\n  one:\n    if: {condition}\n    runs-on: x\n"
    assert wf.speaks_of_pull_request(flow(text).job("one")) is True


# -- a }} in single quotes doesn't end the expression ------------------------------------------


@pytest.mark.parametrize("before", ["'}}'", "'it''s }} here'", "'{0}}}'", "''"])
def test_a_close_in_quotes_does_not_end_the_expression(before):
    read = f"format({before}, github.event.head_commit.message)"
    text = flow(DEPLOY.replace("  STAGE: one", f"  STAGE: \"${{{{ {read} }}}}\""))
    held = wf.held_by(text, "deploy")
    assert (held.field, held.where) == ("github.event.head_commit.message",
                                        "the file's top-level env")
    fed = flow(DEPLOY.replace("steps: [{id: r, run: echo}]",
                              f"steps: [{{id: r, run: \"echo ${{{{ {read} }}}}\"}}]"))
    held = wf.held_by(fed, "deploy")
    assert (held.field, held.where) == ("github.event.head_commit.message",
                                        "build, a job its condition reads,")
    assert not wf.alike(fed, fed, "deploy")


def test_the_expressions_of_a_value_are_cut_by_one_reader():
    text = "a ${{ x }} b ${{ format('}}', y) }} c ${{ 'it''s' }} ${{ z"
    assert [text[start:end] for start, end in wf.expressions_in(text)] == [
        "${{ x }}", "${{ format('}}', y) }}", "${{ 'it''s' }}", "${{ z"]
    one = "${{ github.event_name == 'push' && contains('}}', github.ref) }}"
    assert wf.expressions_in(one) == [(0, len(one))]
    on = "on: [push, pull_request]\njobs:\n  one:\n    if: \"COND\"\n    runs-on: x\n"
    assert not wf.speaks_of_pull_request(flow(on.replace("COND", one)).job("one"))
    two = "${{ github.event_name == 'push' }} && ${{ github.event_name != 'push' }}"
    assert wf.speaks_of_pull_request(flow(on.replace("COND", two)).job("one"))


# -- a pattern Python can't compile is not known -----------------------------------------------


@pytest.mark.parametrize("text", ["[z-a]", "src/[9-0]*"])
def test_a_pattern_python_can_t_compile_is_not_known(text):
    with pytest.raises(wf.Unknown) as caught:
        wf.pattern(text)
    assert caught.value.why.startswith(f"the pattern {text!r} can't be read")
    on = f"on:\n  push:\n    branches: ['{text}']\n" + JOBS
    assert push(on) == wf.NOT_KNOWN
    assert push(on.replace("branches", "paths")) == wf.NOT_KNOWN


# -- the ordinary conditions stay excused --------------------------------------------------


@pytest.mark.parametrize("read", [
    "github.ref == 'refs/heads/main'",
    "github.event.repository.full_name == 'a/b'",
    "github.event.repository.default_branch == 'main'",
    "github.event.sender.login == 'me'",
    "github.event.pusher.name == 'me'",
    "github.event.deleted == false",
    "github.event.pull_request.head.sha != ''",
    "vars.DEPLOY == 'yes'",
])
def test_an_ordinary_condition_stays_excused(read):
    text = flow(ON_ITS_OWN.replace("READ == 'yes'", read))
    assert wf.held_by(text, "deploy") is None
    assert wf.alike(text, text, "deploy")
    assert [one.key for one in wf.skippable(text)] == ["deploy"]
