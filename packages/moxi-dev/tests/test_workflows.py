"""The repository's two check workflows: ci.yml, the full check, and queue.yml, the
scoped check of a merge queue's candidate on a `ci/queue-` branch.

The files are read as text, a job by its two-space key under `jobs:`, so no YAML
library is needed. The tests need the repository; an sdist has no `.github`.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from moxi_dev import check

REPO = Path(__file__).resolve().parents[3]
WORKFLOWS = REPO / ".github" / "workflows"

pytestmark = pytest.mark.skipif(not (WORKFLOWS / "queue.yml").is_file(),
                                reason="not run from the repository (an sdist has no "
                                       ".github)")

#: A candidate's branch: main's head's first 12 hex digits, then the batch's number.
CANDIDATE = "ci/queue-0123456789ab-1"


def text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def jobs(name: str) -> dict[str, str]:
    """Each job of the workflow `name` by its key, with the lines of its block."""
    found: dict[str, list[str]] = {}
    current = None
    inside = False
    for line in text(name).splitlines():
        if line == "jobs:":
            inside = True
            continue
        if not inside:
            continue
        key = re.fullmatch(r"  ([A-Za-z0-9_-]+):", line)
        if key:
            current = key.group(1)
            found[current] = []
        elif current is not None:
            found[current].append(line)
    return {key: "\n".join(lines) for key, lines in found.items()}


def on_push(name: str) -> str:
    """The workflow's `on:` block."""
    return re.search(r"^on:\n((?:  .*\n)+)", text(name), re.MULTILINE).group(1)


def browser_packages_of_ci() -> list[str]:
    """The packages ci.yml's browser jobs run, in its order."""
    line = re.search(r"^        package: \[([^\]]*)\]$", jobs("ci.yml")["browser"],
                     re.MULTILINE).group(1)
    return [one.strip() for one in line.split(",")]


def browser_packages_of_queue() -> list[str]:
    line = re.search(r"^          BROWSER: (.*)$", jobs("queue.yml")["pick"],
                     re.MULTILINE).group(1)
    return line.split()


def test_ci_runs_on_every_branch_but_a_candidate_s():
    assert on_push("ci.yml") == '  push:\n    branches-ignore: ["ci/queue-*"]\n'


def test_queue_runs_only_on_a_candidate_s_branch():
    assert on_push("queue.yml") == '  push:\n    branches: ["ci/queue-*"]\n'
    assert re.search(r"^name: queue$", text("queue.yml"), re.MULTILINE)


def test_no_job_of_queue_is_named_linux():
    found = jobs("queue.yml")
    assert set(found) == {"pick", "scoped-tree", "scoped", "web", "browser"}
    for key, block in found.items():
        assert not key.startswith("linux")
        named = re.search(r"^    name: (.*)$", block, re.MULTILINE)
        assert named is None or "linux" not in named.group(1)


def test_the_pick_job_reads_the_base_from_the_branch_and_prints_the_pick():
    pick = jobs("queue.yml")["pick"]
    assert '"${GITHUB_REF_NAME#ci/queue-}"' in pick and "[0-9a-f]{12}" in pick
    assert "moxi-dev check --pick --with-dependents --base \"$BASE\"" in pick
    assert 'echo "picked: $picked"' in pick
    # What the pick hands the browser jobs, under their name pattern, so a reader of the
    # run tells a browser job the pick left out from one that never started.
    assert 'echo "picked for browser (*): $browser"' in pick
    # And what it hands the scoped jobs, the slowest suites first.
    assert "scoped: ${{ steps.pick.outputs.scoped }}" in pick
    assert re.search(r"^          SCOPED_FIRST: rounds comms repo turns launcher$", pick,
                     re.MULTILINE)
    assert 'echo "picked for scoped (*): $scoped"' in pick
    assert 'echo "scoped=$scoped" >> "$GITHUB_OUTPUT"' in pick


def scoped_first() -> list[str]:
    return re.search(r"^          SCOPED_FIRST: (.*)$", jobs("queue.yml")["pick"],
                     re.MULTILINE).group(1).split()


def test_the_scoped_matrix_runs_one_job_per_picked_package_and_skips_when_none():
    scoped = jobs("queue.yml")["scoped"]
    assert "    needs: pick\n" in scoped
    assert ("    if: ${{ !github.event.deleted && needs.pick.outputs.scoped != '[]' }}"
            in scoped)
    assert "      fail-fast: false\n" in scoped
    assert "        package: ${{ fromJSON(needs.pick.outputs.scoped) }}" in scoped
    assert "BASE: ${{ needs.pick.outputs.base }}" in scoped
    assert ('run: uv run --locked moxi-dev check --with-dependents --base "$BASE" '
            "--package ${{ matrix.package }}") in scoped
    assert "timeout-minutes: 60" in scoped
    # The slowest suites first, each a package of the workspace.
    first = scoped_first()
    assert first and len(set(first)) == len(first)
    for name in first:
        assert (REPO / "packages" / name / "pyproject.toml").is_file(), name


def test_no_scoped_job_waits_for_another_and_a_failed_pick_skips_them():
    found = jobs("queue.yml")
    scoped = [key for key in found if key.startswith("scoped")]
    assert sorted(scoped) == ["scoped", "scoped-tree"]
    for key in scoped:
        needs = re.findall(r"^    needs: (.*)$", found[key], re.MULTILINE)
        assert all("scoped" not in line for line in needs), (key, needs)
        # Without always() or !cancelled() the job runs only when its needs passed.
        assert "always()" not in found[key] and "cancelled()" not in found[key], key


def test_the_pick_lists_every_picked_slow_suite_first_in_the_scoped_matrix():
    if shutil.which("jq") is None:
        pytest.skip("jq is not installed")
    program = re.search(r'scoped="\$\(jq -nc --argjson picked "\$picked" '
                        r'--arg first "\$SCOPED_FIRST" \\\n\s*\'(.*?)\'\)"',
                        jobs("queue.yml")["pick"], re.DOTALL).group(1)
    first = scoped_first()
    # The workspace's order, with every slow suite picked and two others among them.
    picked = sorted(first + ["cache", "ui"])

    def order(names: list[str]) -> list[str]:
        out = subprocess.run(["jq", "-nc", "--argjson", "picked", json.dumps(names),
                              "--arg", "first", " ".join(first), program],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    assert order(picked) == first + ["cache", "ui"]
    assert order(["ui", first[-1], "cache"]) == [first[-1], "ui", "cache"]
    assert order([]) == []

def test_the_scoped_tree_job_runs_the_lock_and_static_steps_without_the_pick():
    tree = jobs("queue.yml")["scoped-tree"]
    assert "needs:" not in tree
    assert "    if: ${{ !github.event.deleted }}" in tree
    assert "      - run: uv lock --check\n" in tree
    assert "run: uv run --locked moxi-dev check --static" in tree
    assert "timeout-minutes: 30" in tree


def test_a_pushed_branch_checks_with_the_dependents_and_the_full_check_takes_no_flag():
    linux = jobs("ci.yml")["linux"]
    assert "run: uv run --locked moxi-dev check --with-dependents --base origin/main" in linux
    full = {name: [line for line in block.splitlines() if "moxi-dev check --full" in line]
            for name, block in jobs("ci.yml").items()}
    full = {name: lines for name, lines in full.items() if lines}
    # Windows splits the full check over two jobs: rounds alone, in two halves, and the
    # rest.
    assert {name: len(lines) for name, lines in full.items()} == {
        "linux": 1, "other": 2, "rounds-windows": 2}
    assert not any("--with-dependents" in line for lines in full.values() for line in lines)


def test_the_browser_jobs_run_the_picked_packages_ci_runs_and_skip_when_none():
    assert browser_packages_of_queue() == browser_packages_of_ci()
    browser = jobs("queue.yml")["browser"]
    assert "package: ${{ fromJSON(needs.pick.outputs.browser) }}" in browser
    assert "needs.pick.outputs.browser != '[]'" in browser
    assert "engine: [chromium, firefox]" in browser


def test_the_browser_and_web_steps_are_ci_s():
    ci, queue = jobs("ci.yml"), jobs("queue.yml")

    def steps(block: str) -> list[str]:
        lines = block.split("\n")
        start = lines.index("    steps:")
        return [line for line in lines[start:]
                if line.strip() and not line.strip().startswith("#")]

    assert steps(queue["browser"]) == steps(ci["browser"])
    assert steps(queue["web"]) == steps(ci["web"])
    # ci.yml's web job runs on Linux alone on a ci/ branch; so does the candidate's.
    assert "os: [ubuntu-latest]" in queue["web"]


def test_the_browser_install_retries_only_an_apt_failure():
    for name in ("ci.yml", "queue.yml"):
        browser = jobs(name)["browser"]
        # apt fails fast on a host that doesn't answer.
        assert ("""printf '%s\\n' 'Acquire::Retries "3";' 'Acquire::http::Timeout "20";' """
                """'Acquire::https::Timeout "20";' | sudo tee """
                "/etc/apt/apt.conf.d/80-moxi-ci") in browser
        install = browser.split("- name: install the browser")[1].split("- name:")[0]
        assert 'grep -q "Installation process exited with code: 100" "$log"' in install
        assert 'exit "$status"' in install
        # Tried again until 12 minutes from the first try, 30, 60, then 120 s apart.
        assert 'left_s="$((started + 720 - $(date +%s)))"' in install
        assert ('case "$attempt" in 1) pause_s=30 ;; 2) pause_s=60 ;; *) pause_s=120 ;; '
                "esac") in install
        assert "of 12 minutes left" in install
        # The fonts skip apt where DejaVu Sans and fc-match are there, else use the window.
        fonts = browser.split("- name: the fallback fonts")[1].split("- name:")[0]
        assert ('if command -v fc-match >/dev/null && command -v fc-list >/dev/null && '
                'fc-list : family | grep -q "DejaVu Sans"; then') in fonts
        step = "until sudo apt-get update && sudo apt-get install -y fontconfig"  # noqa: MX6 -- the Ubuntu runner's step
        assert f"{step} fonts-dejavu-core; do" in fonts
        assert 'left_s="$((started + 720 - $(date +%s)))"' in fonts


def _main_ci(monkeypatch, job_names: list[str]) -> list[str]:
    """publishing's gate on moving main, asked of a commit whose one run is a push to
    CANDIDATE with the jobs `job_names`, each concluded success. The fake answers every
    workflow's runs with that run, so the gate's reading of the jobs alone decides."""
    from moxi_publishing import push, tags

    table = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    own = table["tool"][tags.TABLE]
    commit = "c" * 40

    class Fake(tags.Web):
        def fetch(self, url, headers):
            if "/actions/workflows/" in url:
                body = {"workflow_runs": [{"id": 7, "head_sha": commit, "event": "push",
                                           "head_branch": CANDIDATE}]}
            elif "/actions/runs/7/jobs" in url:
                body = {"jobs": [{"name": name, "conclusion": "success",
                                  "status": "completed"} for name in job_names]}
            else:
                return 404, b""
            return 200, json.dumps(body).encode()

    def release_table(git, at):
        return {tags.CHECK_WORKFLOW: own[tags.CHECK_WORKFLOW],
                tags.CHECK_JOB: own[tags.CHECK_JOB]}

    monkeypatch.setattr(tags, "release_table", release_table)
    return push.main_ci(None, commit, main="main", patterns=["ci/*"], github="owner/repo",
                        web=Fake(github_api="http://github.example.test"))


def test_a_candidate_s_run_does_not_let_main_move(monkeypatch):
    names = ["pick", "scoped-tree", "web (ubuntu-latest)",
             *(f"scoped ({package})" for package in scoped_first()),
             *(f"browser ({package}, {engine})" for package in browser_packages_of_queue()
               for engine in ("chromium", "firefox"))]
    [why] = _main_ci(monkeypatch, names)
    assert "has linux concluded success" in why
    # The same run with ci.yml's linux job lets it move: the gate reads the job alone.
    assert _main_ci(monkeypatch, [*names, "linux"]) == []


# --- the Windows check, split over two jobs, rounds' in two legs --------------------------

def steps(block: str) -> list[str]:
    """A job's steps, each its lines as written, comments between them left out."""
    body = block.split("\n    steps:\n", 1)[1]
    found: list[list[str]] = []
    for line in body.splitlines():
        if line.startswith("      - "):
            found.append([line])
        elif found and line.startswith("        "):
            found[-1].append(line)
    return ["\n".join(one) for one in found]


def check_args(step: str) -> list[str] | None:
    """The arguments a step gives `moxi-dev check`, or None when it runs no check."""
    run = re.search(r"run: uv run --locked moxi-dev check(.*)$", step, re.MULTILINE)
    return None if run is None else run.group(1).split()


def runner_os(step: str) -> str | None:
    named = re.search(r"if: runner\.os == '(\w+)'", step)
    return None if named is None else named.group(1)


def setting(block: str, key: str) -> str:
    return re.search(rf"^    {key}: (.*)$", block, re.MULTILINE).group(1)


def values(args: list[str], option: str) -> list[str]:
    return [args[at + 1] for at, one in enumerate(args) if one == option]


def rounds_halves() -> dict[str, list[str]]:
    """Each rounds-windows leg's check arguments, by the leg's `half`."""
    found = {}
    for step in steps(jobs("ci.yml")["rounds-windows"]):
        if check_args(step) is not None:
            half = re.search(r"^        if: matrix\.half == '(\w+)'$", step, re.MULTILINE)
            assert half is not None, step
            found[half.group(1)] = check_args(step)
    return found


def test_each_package_s_windows_check_runs_in_exactly_one_of_two_jobs():
    ci = jobs("ci.yml")
    other = {runner_os(step): check_args(step) for step in steps(ci["other"])
             if check_args(step) is not None}
    assert other == {"Windows": ["--full", "--leave-out", "rounds"], "macOS": ["--full"]}
    halves = rounds_halves()
    assert sorted(halves) == ["first", "rest"]
    for args in halves.values():
        assert args[:3] == ["--full", "--package", "rounds"]
    selected = values(halves["first"], "--package")
    assert selected == values(other["Windows"], "--leave-out")
    workspace = check.load_workspace(REPO)
    assert [package.dir for package in check.chosen_packages(workspace, selected)] \
        == selected, "each name is a workspace package's folder"


def test_rounds_two_legs_run_every_test_file_of_its_suite_once_between_them():
    """`first` names its files and `rest` leaves out exactly those, so every file runs in
    one leg, a file added later in `rest`."""
    halves = rounds_halves()
    first = values(halves["first"], "--test-file")
    assert first and halves["first"] == ["--full", "--package", "rounds",
                                         *(one for name in first
                                           for one in ("--test-file", name))]
    assert halves["rest"] == ["--full", "--package", "rounds",
                              *(one for name in first
                                for one in ("--leave-out-test-file", name))]
    [rounds] = check.chosen_packages(check.load_workspace(REPO), ["rounds"])
    assert check.test_file_args(rounds, first) == [
        str(Path("tests", name)) for name in first], "each is a rounds test file"
    assert len(set(first)) == len(first)


def test_rounds_windows_legs_are_its_halves_alone():
    """GitHub names a leg by its matrix values, and the release gate reads names exactly."""
    matrix = re.search(r"^      matrix:\n((?:        .*\n)+)",
                       jobs("ci.yml")["rounds-windows"] + "\n", re.MULTILINE).group(1)
    assert matrix == "        half: [first, rest]\n"
    assert "fail-fast: false" in jobs("ci.yml")["rounds-windows"]


def test_rounds_windows_runs_on_other_s_terms():
    ci = jobs("ci.yml")
    other, rounds = ci["other"], ci["rounds-windows"]
    for key in ("if", "continue-on-error", "timeout-minutes"):
        assert setting(rounds, key) == setting(other, key)
    assert setting(rounds, "runs-on") == "windows-latest"
    windows_before_check = [step for step in steps(other)
                            if runner_os(step) != "macOS" and check_args(step) is None]
    rounds_steps = steps(rounds)
    check_at = next(at for at, step in enumerate(rounds_steps)
                    if check_args(step) is not None)
    assert rounds_steps[:check_at] == windows_before_check
    assert all(check_args(step) is not None
               for step in rounds_steps[check_at:check_at + 2])


#: What a Windows check job spends outside its tests: checkout, uv, the sync and the
#: check's own steps before them (about 290 s on the runner), and the steps after.
WINDOWS_OUTSIDE_TESTS_S = 360


def test_rounds_windows_gives_rounds_the_room_its_limit_leaves():
    """Each half of rounds runs past the check's default bound on the runner. Its bound is
    the job's limit less what the job spends outside the tests: the bound never ends a run
    the limit allows, and the run ends at the bound, with its stacks written, before the
    limit ends the job."""
    job = jobs("ci.yml")["rounds-windows"]
    check_steps = [step for step in steps(job) if check_args(step) is not None]
    assert len(check_steps) == 2
    limit_s = int(setting(job, "timeout-minutes")) * 60
    for check_step in check_steps:
        bound = re.search(rf'^          {check.SUITE_BOUND_ENV}: "(\d+)"$', check_step,
                          re.MULTILINE)
        assert bound is not None, check_step
        assert (check.SUITE_BOUND_S < int(bound.group(1))
                == limit_s - WINDOWS_OUTSIDE_TESTS_S)


def test_rounds_windows_keeps_a_cut_run_s_partial_report_and_stacks():
    job_steps = steps(jobs("ci.yml")["rounds-windows"])
    [upload] = [step for step in job_steps if "actions/upload-artifact@" in step]
    assert "if: failure()" in upload
    assert ("uses: actions/upload-artifact@"
            "cf430e030ddbb5b0abf93d22962f4752f3646cd9  # v7.0.2") in upload
    assert ".moxi-dev/run/rounds.stacks/**" in upload
    assert ".moxi-dev/run/rounds.durations.partial.jsonl" in upload
    assert ".moxi-dev/run/rounds.durations.partial.*.jsonl" in upload
    # Each leg keeps its own: two artifacts of one run can't share a name.
    assert "name: rounds-windows-evidence-${{ matrix.half }}" in upload
    assert "if-no-files-found: ignore" in upload


def test_other_s_matrix_is_its_os_alone():
    """GitHub names a leg by its matrix values, and the release gate reads names exactly."""
    matrix = re.search(r"^      matrix:\n((?:        .*\n)+)", jobs("ci.yml")["other"] + "\n",
                       re.MULTILINE).group(1)
    assert matrix == "        os: [windows-latest, macos-latest]\n"


def test_the_release_gate_reads_both_windows_check_jobs():
    settings = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    full_jobs = settings["tool"]["moxi-publishing"]["full-jobs"]
    assert "other (windows-latest)" in full_jobs
    assert {"rounds-windows (first)", "rounds-windows (rest)"} <= set(full_jobs)
    assert "rounds-windows" not in full_jobs
