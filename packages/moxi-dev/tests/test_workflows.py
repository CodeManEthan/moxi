"""The repository's two check workflows: ci.yml, the full check, and queue.yml, the
scoped check of a merge queue's candidate on a `ci/queue-` branch.

The files are read as text, a job by its two-space key under `jobs:`, so no YAML
library is needed. The tests need the repository; an sdist has no `.github`.
"""

from __future__ import annotations

import itertools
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
    assert {name: len(lines) for name, lines in full.items()} == {
        "linux": 1,
        "other": 1,
        "rounds-windows": len(matrix_values(jobs("ci.yml")["rounds-windows"], "leg")),
        "rounds-macos": len(matrix_values(jobs("ci.yml")["rounds-macos"], "leg")),
    }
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


def matrix_include(block: str) -> list[dict[str, object]]:
    """A matrix's plain `include` rows, independent of the keys' order. Blank and
    comment lines are passed over; the rows end at the next line indented no further
    than `include:`; any other line there that isn't a plain `key: value` fails, so no
    row goes unread."""
    found: list[dict[str, object]] = []
    inside = False
    for line in block.splitlines():
        if line == "        include:":
            inside = True
            continue
        if not inside or not line.strip() or line.strip().startswith("#"):
            continue
        if len(line) - len(line.lstrip(" ")) <= 8:
            break
        first = re.fullmatch(r"          - ([a-z]+): (.+)", line)
        more = re.fullmatch(r"            ([a-z]+): (.+)", line)
        if first:
            found.append({first.group(1): first.group(2)})
        elif more and found:
            found[-1][more.group(1)] = more.group(2)
        else:
            raise AssertionError(f"an include line this test can't read: {line!r}")
    for row in found:
        for key, value in list(row.items()):
            listed = re.fullmatch(r"\[([^]]*)\]", str(value))
            if listed:
                row[key] = [one.strip() for one in listed.group(1).split(",")]
            elif key == "bound":
                row[key] = int(str(value).strip("\"'"))
    return found


def group_rows(block: str | None = None) -> dict[str, dict[str, object]]:
    """The other matrix's include rows by group, with their package lists and bounds."""
    block = jobs("ci.yml")["other"] if block is None else block
    found: dict[str, dict[str, object]] = {}
    for row in matrix_include(block):
        if "packages" not in row:
            continue
        group = str(row.get("group") or "")
        assert group and group not in found, row
        found[group] = row
    assert list(found) == matrix_values(block, "group")
    assert all("packages" in row for row in found.values())
    return found


def group_packages() -> dict[str, list[str]]:
    """The other matrix's packages by group, in matrix order."""
    return {group: row["packages"] for group, row in group_rows().items()}


def group_bounds(block: str | None = None) -> dict[tuple[str | None, str], int]:
    """The bounds set for a group or one system/group pair; others use the default."""
    block = jobs("ci.yml")["other"] if block is None else block
    found: dict[tuple[str | None, str], int] = {}
    for row in matrix_include(block):
        if "bound" not in row:
            continue
        key = (None if "os" not in row else str(row["os"]), str(row.get("group") or ""))
        assert key[1] and key not in found, row
        found[key] = int(row["bound"])
    return found


def test_include_rows_read_an_os_first_bound_without_losing_the_group_packages():
    block = """      matrix:
        os: [windows-latest, macos-latest]
        group: [group-1, group-2]
        include:
          - group: group-1
            packages: [moxi, cache]
          - group: group-2
            packages: [turns]
          - os: windows-latest
            group: group-2
            bound: 1800
    """
    assert group_packages()  # the repository's rows remain readable too
    assert group_rows(block)["group-2"]["packages"] == ["turns"]
    assert group_bounds(block) == {("windows-latest", "group-2"): 1800}


INCLUDE_HEAD = """      matrix:
        os: [windows-latest, macos-latest]
        group: [group-1, group-2]
        include:
          - group: group-1
            packages: [moxi, cache]
          - group: group-2
            packages: [turns]
"""


def test_include_rows_read_a_bound_after_a_comment_line():
    block = INCLUDE_HEAD + """          # raised for Windows
          - os: windows-latest
            group: group-2
            bound: 3500
    steps:
"""
    assert group_bounds(block) == {("windows-latest", "group-2"): 3500}


@pytest.mark.parametrize("row", [
    "          - {os: windows-latest, group: group-2, bound: 3500}",
    "          - os: windows-latest\n              group: group-2",
], ids=["flow-mapping", "deeper-key"])
def test_include_rows_refuse_a_line_they_can_t_read(row):
    with pytest.raises(AssertionError, match="an include line this test can't read"):
        matrix_include(INCLUDE_HEAD + row + "\n")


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
    assert matrix_values(other, "os") == ["windows-latest", "macos-latest"]
    assert "    name: other (${{ matrix.os }}, ${{ matrix.group }})" in other
    groups = group_packages()
    grouped = [name for names in groups.values() for name in names]
    workspace = [package.dir for package in check.load_workspace(REPO)]
    assert set(grouped) | {"rounds"} == set(workspace)
    assert len(grouped) == len(set(grouped)) and "rounds" not in grouped
    for names in groups.values():
        assert names == [name for name in workspace if name in names]
    [group_step] = [step for step in steps(other) if check_args(step) is not None]
    assert check_args(group_step)[:2] == ["--full", "--package"]
    assert "${{ join(matrix.packages, ' --package ') }}" in group_step
    assert not ({"--leave-out", "--test-file", "--leave-out-test-file"}
                & set(check_args(group_step)))
    for job in ("rounds-windows", "rounds-macos"):
        assert f"    name: {job} (${{{{ matrix.leg }}}})" in ci[job]
        assert list(rounds_args(job)) == matrix_values(ci[job], "leg")
        for args in rounds_args(job).values():
            assert args[:3] == ["--full", "--package", "rounds"]


def test_each_rounds_job_s_legs_partition_its_test_files_without_fixing_the_legs():
    all_files = {path.name for path in (REPO / "packages" / "rounds" / "tests").glob(
        "test_*.py")}
    assert all_files
    for job in ("rounds-windows", "rounds-macos"):
        by_leg = rounds_args(job)
        legs = matrix_values(jobs("ci.yml")[job], "leg")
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


def test_other_runs_every_os_group_pair_without_an_exclude():
    other = jobs("ci.yml")["other"]
    assert not re.search(r"^        exclude:", other, re.MULTILINE)


def test_rounds_jobs_run_on_other_s_terms_and_system_setup():
    ci = jobs("ci.yml")
    other = ci["other"]
    for job, system in (("rounds-windows", "windows-latest"),
                        ("rounds-macos", "macos-latest")):
        block = ci[job]
        for key in ("if", "continue-on-error", "timeout-minutes"):
            assert setting(block, key) == setting(other, key)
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
    systems = matrix_values(other, "os")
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


def test_the_release_gate_names_exactly_the_group_and_rounds_legs():
    ci = jobs("ci.yml")
    split_names = {
        *(f"other ({system}, {group})"
          for system in matrix_values(ci["other"], "os")
          for group in matrix_values(ci["other"], "group")),
        *(f"{job} ({leg})"
          for job in ("rounds-windows", "rounds-macos")
          for leg in matrix_values(ci[job], "leg")),
    }
    settings = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    full_jobs = set(settings["tool"]["moxi-publishing"]["full-jobs"])
    listed_split = {name for name in full_jobs
                    if name.startswith(("other (", "rounds-windows (", "rounds-macos ("))}
    assert listed_split == split_names
    assert "other (windows-latest)" not in full_jobs
    assert "other (macos-latest)" not in full_jobs


# --- Node before every package's tests ---------------------------------------------------

def run_of(step: str) -> str:
    """What a step runs: its `run` value, every line of a block included; empty for a step
    with no `run`."""
    lines = step.split("\n")
    for at, line in enumerate(lines):
        key = re.fullmatch(r"      - run:(.*)|        run:(.*)", line)
        if key is None:
            continue
        found = [(key.group(1) if key.group(1) is not None else key.group(2)).strip()]
        found += [more.strip() for more in itertools.takewhile(
            lambda more: more.startswith("          "), lines[at + 1:])]
        return "\n".join(found)
    return ""


def runs_tests(step: str) -> bool:
    """Whether a step runs a package's Python tests: its `run` calls `moxi-dev check` or
    `pytest`."""
    run = run_of(step)
    return bool(re.search(r"(?<![\w.-])moxi-dev check(?![\w-])", run)
                or re.search(r"(?<![\w.-])pytest(?![\w.-])", run))


def sets_node_up(step: str) -> bool:
    """Whether a step sets Node up from `.nvmrc` on every system: `actions/setup-node`
    with `node-version-file: .nvmrc` and no `if`."""
    return (re.match(r"      - uses: actions/setup-node@", step) is not None
            and re.search(r"^          node-version-file: \.nvmrc$", step, re.MULTILINE)
            is not None
            and re.search(r"^        if:", step, re.MULTILINE) is None)


def node_reach(blocks: dict[str, str]) -> tuple[list[str], list[str]]:
    """The jobs with a step that runs a package's tests, and of those the jobs where such
    a step comes before any step that sets Node up from `.nvmrc`."""
    reached: list[str] = []
    missing: list[str] = []
    for job, block in blocks.items():
        has_node = False
        for step in steps(block):
            if sets_node_up(step):
                has_node = True
            elif runs_tests(step):
                if job not in reached:
                    reached.append(job)
                if not has_node and job not in missing:
                    missing.append(job)
    return reached, missing


SAMPLE_NODE = """\
      - uses: actions/setup-node@949feb2413d6458794dcd2491c4babbbce0c15c1  # v7.1.0
        with:
          node-version-file: .nvmrc"""


@pytest.mark.parametrize(("step_lines", "reached", "missing"), [
    pytest.param([SAMPLE_NODE, "      - run: uv run pytest -n auto"], ["job"], [],
                 id="node-first"),
    pytest.param(["      - run: uv run pytest", SAMPLE_NODE], ["job"], ["job"],
                 id="node-after"),
    pytest.param(["      - name: a block\n        run: |\n          set -e\n"
                  "          uv run --locked moxi-dev check --full"], ["job"], ["job"],
                 id="block-run"),
    pytest.param([SAMPLE_NODE.replace("        with:", "        if: runner.os == 'macOS'\n"
                                                    "        with:"),
                  "      - run: uv run pytest"], ["job"], ["job"], id="node-under-an-if"),
    pytest.param([SAMPLE_NODE.replace(".nvmrc", "22"), "      - run: uv run pytest"],
                 ["job"], ["job"], id="node-not-from-nvmrc"),
    pytest.param(["      - name: the pytest cache\n        run: uv sync --locked"], [], [],
                 id="pytest-only-in-a-name"),
])
def test_the_node_reach_reads_each_form_of_step(step_lines, reached, missing):
    block = "    runs-on: ubuntu-latest\n    steps:\n" + "\n".join(step_lines)
    assert node_reach({"job": block}) == (reached, missing)


def test_every_ci_job_that_runs_a_package_s_tests_sets_node_up_from_nvmrc_first():
    reached, missing = node_reach(jobs("ci.yml"))
    assert missing == [], f"no Node from .nvmrc before their tests: {missing}"
    assert "linux" in reached
