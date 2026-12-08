"""The repository's two check workflows: ci.yml, the check of every push but a merge
queue candidate's, and queue.yml, the check of a candidate on a `ci/queue-` branch; and
the table of their shared pick, `tools/ci/pick.py`, which maps packages to jobs.

The files are read as text, a job by its two-space key under `jobs:`, so no YAML
library is needed. The tests need the repository; an sdist has no `.github`.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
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


def load_pick():
    """The shared pick program, `tools/ci/pick.py`, as a module."""
    program = REPO / "tools" / "ci" / "pick.py"
    spec = importlib.util.spec_from_file_location("moxi_ci_pick", program)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("moxi_ci_pick", module)
    spec.loader.exec_module(module)
    return module


PICK = load_pick() if (REPO / "tools" / "ci" / "pick.py").is_file() else None

#: Each per-package Windows and macOS job, the same in both workflows, with the pick's
#: output its matrix reads.
SYSTEM_JOBS = {"other": "other", "rounds-windows": "rounds_windows",
               "rounds-macos": "rounds_macos", "every-os": "every_os",
               "browser-other": "browser_other", "secrets-windows": "secrets"}

#: Every job of ci.yml's whole run: its pick, its check job, and the picked and unpicked
#: rest.
CI_JOBS = {"pick", "linux", "web", "browser", *SYSTEM_JOBS}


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


def test_ci_runs_on_every_branch_but_a_candidate_s():
    assert on_push("ci.yml") == '  push:\n    branches-ignore: ["ci/queue-*"]\n'


def test_queue_runs_only_on_a_candidate_s_branch():
    assert on_push("queue.yml") == '  push:\n    branches: ["ci/queue-*"]\n'
    assert re.search(r"^name: queue$", text("queue.yml"), re.MULTILINE)


def test_no_job_of_queue_is_named_linux():
    found = jobs("queue.yml")
    assert set(found) == {"pick", "scoped-tree", "scoped", "web", "browser", *SYSTEM_JOBS}
    for key, block in found.items():
        assert not key.startswith("linux")
        named = re.search(r"^    name: (.*)$", block, re.MULTILINE)
        assert named is None or "linux" not in named.group(1)


def test_both_workflows_run_the_same_pick_program():
    ci, queue = jobs("ci.yml")["pick"], jobs("queue.yml")["pick"]
    assert ci == queue
    assert "    if: ${{ !github.event.deleted }}" in ci
    assert "needs:" not in ci
    assert "    runs-on: ubuntu-latest" in ci and "    timeout-minutes: 15" in ci
    assert "          fetch-depth: 0" in ci
    assert "run: uv run --no-project --python 3.12 python tools/ci/pick.py" in ci
    outputs = ["whole", "base", "scoped", "browser", *PICK.OUTPUTS]
    for name in outputs:
        assert f"      {name}: ${{{{ steps.pick.outputs.{name} }}}}" in ci, name
    assert len(re.findall(r"^      \w+: \$\{\{ steps\.pick\.outputs\.", ci, re.MULTILINE)) \
        == len(outputs)
    assert set(PICK.OUTPUTS.values()) == set(SYSTEM_JOBS)
    assert all(SYSTEM_JOBS[job] == output for output, job in PICK.OUTPUTS.items())


def scoped_first() -> list[str]:
    return list(PICK.SCOPED_FIRST)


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
    assert ("        if: needs.pick.outputs.whole == 'true'\n"
            "        run: uv run --locked moxi-dev check --full "
            "--package ${{ matrix.package }}") in scoped
    assert "timeout-minutes: 60" in scoped
    # The slowest suites first, each a package of the workspace.
    first = scoped_first()
    assert first and len(set(first)) == len(first)
    for name in first:
        assert (REPO / "packages" / name / "pyproject.toml").is_file(), name


def test_a_check_from_a_base_runs_only_when_the_pick_is_not_whole():
    # A whole pick need not be the check's own pick from the base (a changed workflow
    # makes it whole), so a job that checks from the base has a whole step beside it.
    for name in ("ci.yml", "queue.yml"):
        for key, block in jobs(name).items():
            steps = re.split(r"^      - ", block, flags=re.MULTILINE)[1:]
            based = [step for step in steps
                     if re.search(r"moxi-dev check .*--base", step)]
            if not based:
                continue
            for step in based:
                assert "        if: needs.pick.outputs.whole != 'true'\n" in step, \
                    (name, key)
            whole = [step for step in steps
                     if "        if: needs.pick.outputs.whole == 'true'\n" in step]
            assert len(whole) == 1, (name, key)
            assert "moxi-dev check --full" in whole[0] and "--base" not in whole[0], \
                (name, key)


def needs_of(job: str) -> list[str]:
    """The jobs a job's `needs:` names, written as one name, a flow list or a block list."""
    found = re.search(r"^    needs:(.*)$", job, re.MULTILINE)
    if found is None:
        return []
    inline = found.group(1).strip()
    if inline.startswith("["):
        # A flow list may run over several lines: read up to its closing bracket.
        inline = job[found.start(1):].split("[", 1)[1].split("]", 1)[0]
    if inline:
        return [name.strip() for name in inline.split(",") if name.strip()]
    block = re.match(r"(?:\n      - .*)*", job[found.end():]).group(0)
    return re.findall(r"^      - (\S+)", block, re.MULTILINE)


def test_needs_of_reads_each_form_of_needs():
    assert needs_of("    runs-on: ubuntu-latest") == []
    assert needs_of("    needs: pick\n    runs-on: ubuntu-latest") == ["pick"]
    assert needs_of("    needs: [pick, scoped-first]\n") == ["pick", "scoped-first"]
    assert needs_of("    needs:\n      - pick\n      - scoped-first\n    if: x") \
        == ["pick", "scoped-first"]
    # A job's last line has no newline after it.
    assert needs_of("    runs-on: x\n    needs: scoped") == ["scoped"]
    assert needs_of("    runs-on: x\n    needs: [pick, scoped]") == ["pick", "scoped"]
    assert needs_of("    runs-on: x\n    needs:\n      - pick\n      - scoped") == ["pick", "scoped"]
    assert needs_of("    needs: [\n      pick,\n      scoped]\n    if: x") == ["pick", "scoped"]


def test_no_scoped_job_waits_for_another_and_a_failed_pick_skips_them():
    found = jobs("queue.yml")
    scoped = [key for key in found if key.startswith("scoped")]
    assert sorted(scoped) == ["scoped", "scoped-tree"]
    for key in scoped:
        # Every scoped job starts once the pick ends (or at once): none needs another.
        assert set(needs_of(found[key])) <= {"pick"}, (key, needs_of(found[key]))
        # Without always() or !cancelled() the job runs only when its needs passed.
        assert "always()" not in found[key] and "cancelled()" not in found[key], key


def test_the_scoped_tree_job_runs_the_lock_and_static_steps_without_the_pick():
    tree = jobs("queue.yml")["scoped-tree"]
    assert "needs:" not in tree
    assert "    if: ${{ !github.event.deleted }}" in tree
    assert "      - run: uv lock --check\n" in tree
    assert "run: uv run --locked moxi-dev check --static" in tree
    assert "timeout-minutes: 30" in tree


def test_a_pushed_branch_checks_with_the_dependents_and_the_full_check_takes_no_flag():
    linux = jobs("ci.yml")["linux"]
    assert "    needs: pick\n" in linux
    assert ('run: uv run --locked moxi-dev check --with-dependents --base "$BASE"'
            in linux)
    assert "BASE: ${{ needs.pick.outputs.base }}" in linux
    assert "if: needs.pick.outputs.whole != 'true'" in linux
    assert "if: needs.pick.outputs.whole == 'true'" in linux
    full = {name: [line for line in block.splitlines() if "moxi-dev check --full" in line]
            for name, block in jobs("ci.yml").items()}
    full = {name: lines for name, lines in full.items() if lines}
    assert {name: len(lines) for name, lines in full.items()} == {
        "linux": 1,
        "other": 1,
        "rounds-windows": len(PICK.ROUNDS_LEGS),
        "rounds-macos": len(PICK.ROUNDS_LEGS),
    }
    assert not any("--with-dependents" in line for lines in full.values() for line in lines)


def test_the_browser_jobs_run_the_picked_packages_and_skip_when_none():
    browser = jobs("ci.yml")["browser"]
    assert "    needs: pick\n" in browser
    assert "package: ${{ fromJSON(needs.pick.outputs.browser) }}" in browser
    assert "needs.pick.outputs.browser != '[]'" in browser
    assert matrix_values(browser, "engine") == list(PICK.BROWSER_ENGINES)
    for name in PICK.BROWSER:
        assert (REPO / "packages" / name / "pyproject.toml").is_file(), name


def test_queue_s_shared_jobs_are_ci_s_line_for_line():
    ci, queue = jobs("ci.yml"), jobs("queue.yml")
    for key in ("pick", "web", "browser", *SYSTEM_JOBS):
        assert queue[key] == ci[key], key
    # web needs no pick and runs on all three systems.
    assert "needs:" not in ci["web"]
    assert "        os: [ubuntu-latest, macos-latest, windows-latest]" in ci["web"]


def test_each_per_package_job_reads_the_pick_and_none_may_fail():
    for name in ("ci.yml", "queue.yml"):
        found = jobs(name)
        for key, output in {"browser": "browser", **SYSTEM_JOBS}.items():
            block = found[key]
            assert needs_of(block) == ["pick"], (name, key)
            assert (f"    if: ${{{{ !github.event.deleted && needs.pick.outputs.{output} "
                    f"!= '[]' }}}}") in block, (name, key)
            assert f"fromJSON(needs.pick.outputs.{output})" in block, (name, key)
            assert "always()" not in block and "cancelled()" not in block
        for key, block in found.items():
            assert "continue-on-error" not in block, (name, key)
            assert "github.ref" not in block, (name, key)


def test_each_system_job_is_named_as_the_table_names_its_runs():
    ci = jobs("ci.yml")
    named = {"other": "other (${{ matrix.os }}, ${{ matrix.group }})",
             "rounds-windows": "rounds-windows (${{ matrix.leg }})",
             "rounds-macos": "rounds-macos (${{ matrix.leg }})",
             "every-os": "every-os (${{ matrix.os }}, ${{ matrix.part }})",
             "browser-other": "browser-other (${{ matrix.package }}, ${{ matrix.os }}, "
                              "${{ matrix.engine }})",
             "secrets-windows": "secrets-windows"}
    rows = PICK.rows(PICK.workspace(REPO))
    for job, name in named.items():
        assert setting(ci[job], "name") == name, job
        for row in rows[SYSTEM_JOBS[job]]:
            expected = re.sub(r"\$\{\{ matrix\.(\w+) \}\}",
                              lambda key: str(row[key.group(1)]), name)
            assert PICK.job_name(job, row) == expected
    for system, job in PICK.ROUNDS_JOBS.items():
        assert setting(ci[job], "runs-on") == system
    assert setting(ci["secrets-windows"], "runs-on") == "windows-latest"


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
    every = PICK.workspace(REPO)
    names = ["pick", "scoped-tree",
             *(f"web ({system})" for system in matrix_values(jobs("queue.yml")["web"], "os")),
             *(f"scoped ({package})" for package in PICK.scoped(every)),
             *PICK.whole_jobs(every)]
    [why] = _main_ci(monkeypatch, names)
    assert "has linux concluded success" in why
    # The same run with ci.yml's linux job lets it move: the gate reads the job alone.
    assert _main_ci(monkeypatch, [*names, "linux"]) == []


# --- the Windows and macOS package groups and rounds legs ---------------------------------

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


def matrix_values(block: str, key: str) -> list[str]:
    """The plain values in matrix list `key`, in order."""
    line = re.search(rf"^        {re.escape(key)}: \[([^\]]*)\]$", block, re.MULTILINE)
    assert line is not None, (key, block)
    return [one.strip() for one in line.group(1).split(",")]


def group_rows() -> dict[str, dict[str, object]]:
    """The table's package groups, each with its packages, in the table's order."""
    return {group: {"group": group, "packages": list(packages)}
            for group, packages in PICK.GROUPS.items()}


def group_packages() -> dict[str, list[str]]:
    """The table's packages by group, in its order."""
    return {group: row["packages"] for group, row in group_rows().items()}


def group_bounds() -> dict[tuple[str | None, str], int]:
    """The bounds the table sets for a group or one system/group pair; others use the
    default."""
    return dict(PICK.GROUP_BOUNDS)


def test_a_bound_in_the_table_reaches_its_leg_s_row(monkeypatch):
    monkeypatch.setattr(PICK, "GROUP_BOUNDS", {("windows-latest", "group-2"): 1800,
                                               (None, "group-1"): 1500})
    bounds = {(row["os"], row["group"]): row.get("bound")
              for row in PICK.rows(PICK.workspace(REPO))["other"]}
    assert bounds[("windows-latest", "group-2")] == 1800
    assert bounds[("macos-latest", "group-2")] is None
    assert bounds[("windows-latest", "group-1")] == bounds[("macos-latest", "group-1")] == 1500
    assert "MOXI_TEST_SUITE_BOUND_S: ${{ matrix.bound || '' }}" in jobs("ci.yml")["other"]


def test_the_table_bounds_group_1_on_both_systems_and_no_other_leg():
    bounds = {(row["os"], row["group"]): row.get("bound")
              for row in PICK.rows(PICK.workspace(REPO))["other"]}
    assert bounds == {(system, group): 1800 if group == "group-1" else None
                      for system in PICK.SYSTEMS for group in PICK.GROUPS}


def rounds_args(job: str) -> dict[str, list[str]]:
    """Each of a rounds job's matrix legs' check arguments."""
    found = {}
    for step in steps(jobs("ci.yml")[job]):
        if check_args(step) is not None:
            leg = re.search(r"^        if: matrix\.leg == '([^']+)'$", step, re.MULTILINE)
            assert leg is not None, step
            found[leg.group(1)] = check_args(step)
    return found


def test_each_package_runs_in_exactly_one_group_or_rounds_job_per_system():
    ci = jobs("ci.yml")
    other = ci["other"]
    assert PICK.SYSTEMS == ("windows-latest", "macos-latest")
    assert set(PICK.ROUNDS_JOBS) == set(PICK.SYSTEMS)
    assert "    name: other (${{ matrix.os }}, ${{ matrix.group }})" in other
    groups = group_packages()
    grouped = [name for names in groups.values() for name in names]
    workspace = [package.dir for package in check.load_workspace(REPO)]
    assert PICK.workspace(REPO) == workspace
    assert set(grouped) | {PICK.ROUNDS} == set(workspace)
    assert len(grouped) == len(set(grouped)) and PICK.ROUNDS not in grouped
    assert sorted(PICK.placed()) == sorted(workspace)
    # Every group leg of a whole pick, on each system, runs the group's packages.
    assert [(row["os"], row["group"], row["packages"])
            for row in PICK.rows(workspace)["other"]] == [
        (system, group, names) for system in PICK.SYSTEMS for group, names in groups.items()]
    for names in groups.values():
        assert names == [name for name in workspace if name in names]
    [group_step] = [step for step in steps(other) if check_args(step) is not None]
    assert check_args(group_step)[:2] == ["--full", "--package"]
    assert "${{ join(matrix.packages, ' --package ') }}" in group_step
    assert not ({"--leave-out", "--test-file", "--leave-out-test-file"}
                & set(check_args(group_step)))
    for job in ("rounds-windows", "rounds-macos"):
        assert f"    name: {job} (${{{{ matrix.leg }}}})" in ci[job]
        assert list(rounds_args(job)) == list(PICK.ROUNDS_LEGS)
        for args in rounds_args(job).values():
            assert args[:3] == ["--full", "--package", "rounds"]


def test_each_rounds_job_s_legs_partition_its_test_files_without_fixing_the_legs():
    all_files = {path.name for path in (REPO / "packages" / "rounds" / "tests").glob(
        "test_*.py")}
    assert all_files
    for job in ("rounds-windows", "rounds-macos"):
        by_leg = rounds_args(job)
        legs = list(PICK.ROUNDS_LEGS)
        assert list(by_leg) == legs and "rest" in legs
        named: set[str] = set()
        for leg in legs:
            args = by_leg[leg]
            if leg == "rest":
                continue
            files = values(args, "--test-file")
            assert files and not (named & set(files))
            assert args == ["--full", "--package", "rounds",
                            *(one for name in files for one in ("--test-file", name))]
            named.update(files)
        rest = by_leg["rest"]
        left_out = values(rest, "--leave-out-test-file")
        assert set(left_out) == named
        assert rest == ["--full", "--package", "rounds",
                        *(one for name in left_out
                          for one in ("--leave-out-test-file", name))]
        assert named < all_files


def test_other_runs_only_the_pick_s_rows_without_an_exclude():
    other = jobs("ci.yml")["other"]
    assert not re.search(r"^        exclude:", other, re.MULTILINE)
    assert "        include: ${{ fromJSON(needs.pick.outputs.other) }}" in other


def test_rounds_jobs_run_on_other_s_terms_and_system_setup():
    ci = jobs("ci.yml")
    other = ci["other"]
    for system, job in PICK.ROUNDS_JOBS.items():
        block = ci[job]
        assert setting(block, "timeout-minutes") == setting(other, "timeout-minutes")
        assert needs_of(block) == needs_of(other) == ["pick"]
        assert setting(block, "runs-on") == system
        before_check = steps(block)[:next(
            at for at, step in enumerate(steps(block)) if check_args(step) is not None)]
        assert any("actions/checkout@" in step for step in before_check)
        assert any("astral-sh/setup-uv@" in step for step in before_check)
        assert any("uv sync --locked" in step for step in before_check)
        if system == "macos-latest":
            tmux = "brew install tmux"  # noqa: MX6 -- the macOS runner's command
            assert any(tmux in step for step in before_check)
            assert any('echo "TMPDIR=/tmp"' in step for step in before_check)


#: What a check job spends outside its tests: checkout, uv, the sync and the check's own
#: steps before them (about 290 s on the runner), and the steps after.
OUTSIDE_TESTS_S = 360


def test_every_group_and_rounds_leg_bound_fits_inside_its_job_limit():
    ci = jobs("ci.yml")
    other = ci["other"]
    other_max = int(setting(other, "timeout-minutes")) * 60 - OUTSIDE_TESTS_S
    bounds = group_bounds()
    systems = list(PICK.SYSTEMS)
    groups = group_packages()
    assert all(system is None or system in systems for system, _group in bounds)
    assert all(group in groups for _system, group in bounds)
    for system in systems:
        for group in groups:
            bound = bounds.get((system, group), bounds.get((None, group),
                                                           check.SUITE_BOUND_S))
            assert bound <= other_max
    for job in ("rounds-windows", "rounds-macos"):
        limit = int(setting(ci[job], "timeout-minutes")) * 60 - OUTSIDE_TESTS_S
        for step in steps(ci[job]):
            if check_args(step) is None:
                continue
            bound = re.search(rf'^          {check.SUITE_BOUND_ENV}: "?(\d+)"?$', step,
                              re.MULTILINE)
            assert bound is not None and int(bound.group(1)) <= limit


def test_every_group_and_rounds_job_uploads_a_cut_run_s_evidence():
    for job in ("other", "rounds-windows", "rounds-macos"):
        uploads = [step for step in steps(jobs("ci.yml")[job])
                   if "actions/upload-artifact@" in step]
        assert len(uploads) == 1
        [upload] = uploads
        assert "if: failure()" in upload
        assert ("uses: actions/upload-artifact@"
                "cf430e030ddbb5b0abf93d22962f4752f3646cd9  # v7.0.2") in upload
        assert ".stacks/**" in upload
        assert ".durations.partial.jsonl" in upload
        assert ".durations.partial.*.jsonl" in upload
        assert "if-no-files-found: ignore" in upload


def test_the_release_gate_names_every_job_of_a_whole_run_but_pick_and_linux():
    ci = jobs("ci.yml")
    # A job ci.yml gains is one this test, and the table, must place.
    assert set(ci) == CI_JOBS
    workspace = [package.dir for package in check.load_workspace(REPO)]
    whole = [*PICK.whole_jobs(workspace),
             *(f"web ({system})" for system in matrix_values(ci["web"], "os"))]
    assert len(whole) == len(set(whole))
    settings = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    publishing = settings["tool"]["moxi-publishing"]
    full_jobs = publishing["full-jobs"]
    assert len(full_jobs) == len(set(full_jobs))
    assert set(full_jobs) == set(whole)
    assert publishing["check-job"] == "linux" and publishing["check-workflow"] == "ci.yml"
    assert not {"pick", "linux"} & set(full_jobs)
    # Each package's Windows and macOS check is in one of the jobs the gate names.
    for system in PICK.SYSTEMS:
        assert f"{PICK.ROUNDS_JOBS[system]} (rest)" in full_jobs
        for group in PICK.GROUPS:
            assert f"other ({system}, {group})" in full_jobs
