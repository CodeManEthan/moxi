"""The repository's three check workflows: ci.yml, the check of every push but one to a
`ci/` branch other than `ci/main` or to a `claude/` branch; queue.yml, the check of a merge queue's candidate on a
`ci/queue-` branch; and check.yml, the scoped check of a branch's tip pushed to any other
`ci/` branch but `ci/main`; the table of ci.yml's and queue.yml's shared pick,
`tools/ci/pick.py`, which maps packages to jobs; and files.yml, which runs the test files
a request names on a `ci-full/files-` branch.

The tests read the files as text, a job by its two-space key under `jobs:`. A text
reader passes a file no YAML parser loads, so one row loads every workflow file with
PyYAML's safe loader, as strict as the parser GitHub refuses a workflow by. The tests
need the repository; an sdist has no `.github`.
"""

from __future__ import annotations

import importlib.util
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest
import yaml

from moxi_dev import check

REPO = Path(__file__).resolve().parents[3]
WORKFLOWS = REPO / ".github" / "workflows"
APT_SCRIPT = REPO / "tools" / "ci" / "apt-archive-source.sh"

pytestmark = pytest.mark.skipif(not (WORKFLOWS / "queue.yml").is_file(),
                                reason="not run from the repository (an sdist has no "
                                       ".github)")

#: A candidate's branch: main's head's first 12 hex digits, then the batch's number.
CANDIDATE = "ci/queue-0123456789ab-1"

#: The runner every macOS job runs on by default: GitHub's hosted macOS runner.
MAC_RUNNER = "macos-latest"

#: The repository variable that moves every macOS job off GitHub's hosted runner, and
#: the value that does it.
MAC_SWITCH = ("MOXI_MAC_RUNNER", "mac-1")

#: The labels of the repository's self-hosted macOS runners, where every macOS job runs
#: while the switch is on.
MAC_LABELS = ("self-hosted", "macOS", "ARM64", "moxi-mac-1")


def load_pick():
    """The shared pick program, `tools/ci/pick.py`, as a module."""
    program = REPO / "tools" / "ci" / "pick.py"
    spec = importlib.util.spec_from_file_location("moxi_ci_pick", program)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("moxi_ci_pick", module)
    spec.loader.exec_module(module)
    return module


PICK = load_pick() if (REPO / "tools" / "ci" / "pick.py").is_file() else None


def load_files():
    """The program of files.yml, `tools/ci/files.py`, as a module."""
    program = REPO / "tools" / "ci" / "files.py"
    spec = importlib.util.spec_from_file_location("moxi_ci_files", program)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("moxi_ci_files", module)
    spec.loader.exec_module(module)
    return module


FILES = load_files() if (REPO / "tools" / "ci" / "files.py").is_file() else None

#: Each per-package Windows and macOS job, the same in both workflows, with the pick's
#: output its matrix reads.
SYSTEM_JOBS = {"other": "other", "rounds-windows": "rounds_windows",
               "rounds-macos": "rounds_macos", "every-os": "every_os",
               "browser-other": "browser_other", "secrets-windows": "secrets"}

#: The job that counts the browser jobs of a run against the pick's rows, the same in
#: both workflows.
EVERY_PART = "browser-every-part"

#: Every job of ci.yml's whole run: its pick, its check job, and the picked and unpicked
#: rest.
CI_JOBS = {"pick", "linux", "web", "browser", EVERY_PART, *SYSTEM_JOBS}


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


def test_every_workflow_file_loads_with_a_strict_yaml_parser():
    files = sorted([*WORKFLOWS.glob("*.yml"), *WORKFLOWS.glob("*.yaml")])
    assert files
    refused = []
    for path in files:
        try:
            loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            refused.append(f"{path.name}: {exc}")
            continue
        if not isinstance(loaded, dict) or "jobs" not in loaded:
            refused.append(f"{path.name}: loads, but not as a workflow with jobs")
    assert not refused, "\n".join(refused)


def test_the_strict_parser_refuses_a_quoted_command_followed_by_its_arguments():
    # The form a step's text reader passes and GitHub refuses: a double-quoted scalar
    # with more text after it on the line.
    with pytest.raises(yaml.YAMLError):
        yaml.safe_load('steps:\n  - run: "$GITHUB_WORKSPACE/tools/ci/a.sh" retry\n')
    assert yaml.safe_load('steps:\n  - run: |\n      "$GITHUB_WORKSPACE/tools/ci/a.sh" retry\n') \
        == {"steps": [{"run": '"$GITHUB_WORKSPACE/tools/ci/a.sh" retry\n'}]}


def uv_setups(name: str) -> list[dict]:
    """Each step of the workflow `name` that puts uv in."""
    loaded = yaml.safe_load(text(name))
    return [step for job in loaded["jobs"].values() for step in job.get("steps", ())
            if str(step.get("uses", "")).startswith("astral-sh/setup-uv@")]


def test_every_job_puts_the_same_uv_in_and_none_without_its_checksum():
    # One pin of setup-uv, one exact uv version, and `require-checksums`, with which the
    # step fails where the pinned setup-uv carries no checksum for that uv. No step turns
    # off the mirror, which setup-uv asks for uv's version list before it asks GitHub.
    setups = [step for path in sorted(WORKFLOWS.glob("*.yml"))
              for step in uv_setups(path.name)]
    assert len(setups) == sum(len(re.findall(r"^ *- uses: astral-sh/setup-uv@",
                                             text(path.name), re.MULTILINE))
                              for path in WORKFLOWS.glob("*.yml")) > 0
    assert len({step["uses"] for step in setups}) == 1
    assert re.fullmatch(r"astral-sh/setup-uv@[0-9a-f]{40}", setups[0]["uses"])
    assert len({step["with"]["version"] for step in setups}) == 1
    assert re.fullmatch(r"\d+\.\d+\.\d+", setups[0]["with"]["version"])
    for step in setups:
        assert step["with"]["require-checksums"] == "true"
        assert not {"manifest-file", "checksum",
                    "download-from-astral-mirror"} & step["with"].keys()


def test_ci_runs_on_every_branch_but_a_ci_or_claude_one_and_on_ci_main():
    assert on_push("ci.yml") == (
        '  push:\n    branches: ["**", "!ci/**", "ci/main", "!claude/**"]\n')


def test_queue_runs_only_on_a_candidate_s_branch():
    assert on_push("queue.yml") == '  push:\n    branches: ["ci/queue-*"]\n'
    assert re.search(r"^name: queue$", text("queue.yml"), re.MULTILINE)


def test_no_job_of_queue_is_named_linux():
    found = jobs("queue.yml")
    assert set(found) == {"pick", "scoped-tree", "scoped", "web", "browser", EVERY_PART,
                          *SYSTEM_JOBS}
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
    outputs = ["whole", "base", "scoped", *PICK.OUTPUTS]
    for name in outputs:
        assert f"      {name}: ${{{{ steps.pick.outputs.{name} }}}}" in ci, name
    assert len(re.findall(r"^      \w+: \$\{\{ steps\.pick\.outputs\.", ci, re.MULTILINE)) \
        == len(outputs)
    jobs_of = {"browser": "browser", **SYSTEM_JOBS}
    assert set(PICK.OUTPUTS.values()) == set(jobs_of)
    assert all(jobs_of[job] == output for output, job in PICK.OUTPUTS.items())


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


def test_the_comms_smoke_gates_a_landing_on_linux_as_in_ci():
    """The queue's scoped job for comms runs the smoke step ci.yml's linux job runs, and
    nothing lets its failure pass."""
    def smoke(block: str) -> list[str]:
        [step] = [step for step in steps(block) if "name: the comms smoke" in step]
        return [line for line in step.strip().splitlines() if "if:" not in line]

    scoped = jobs("queue.yml")["scoped"]
    assert smoke(scoped) == smoke(jobs("ci.yml")["linux"])
    assert "        if: matrix.package == 'comms'\n" in scoped
    assert "continue-on-error" not in scoped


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
        "rounds-windows": len(PICK.ROUNDS_LEGS["windows-latest"]),
        "rounds-macos": len(PICK.ROUNDS_LEGS["macos-latest"]),
    }
    assert not any("--with-dependents" in line for lines in full.values() for line in lines)


def test_a_scoped_check_installs_the_npm_packages_first_under_its_own_if():
    """The scoped check fails a change to a page it can't compare, so on a scoped run
    the root's `node_modules` is there before it: `npm ci` after Node is set up and
    before the check, on exactly the check's terms."""
    linux = steps(jobs("ci.yml")["linux"])
    scoped = next(at for at, step in enumerate(linux)
                  if check_args(step) == ["--with-dependents", "--base", '"$BASE"'])
    installs = [at for at, step in enumerate(linux) if run_of(step) == "npm ci"]
    node = [at for at, step in enumerate(linux) if sets_node_up(step)]
    assert len(installs) == 1 and node and node[0] < installs[0] < scoped

    def condition(step: str) -> str:
        return re.search(r"^        if: (.*)$", step, re.MULTILINE).group(1)

    assert condition(linux[installs[0]]) == condition(linux[scoped])


def test_the_browser_jobs_run_the_pick_s_rows_and_skip_when_none():
    browser = jobs("ci.yml")["browser"]
    assert "    needs: pick\n" in browser
    assert "        include: ${{ fromJSON(needs.pick.outputs.browser) }}" in browser
    assert "needs.pick.outputs.browser != '[]'" in browser
    assert not matrix_lists(browser)
    # Named by the row alone: GitHub would otherwise append every value of the row.
    assert setting(browser, "name") == "${{ matrix.name }}"
    assert setting(browser, "timeout-minutes") == "30"
    for name in PICK.BROWSER:
        assert (REPO / "packages" / name / "pyproject.toml").is_file(), name


def test_the_browser_tests_run_the_row_s_part_and_list_their_slowest():
    for name in ("ci.yml", "queue.yml"):
        block = jobs(name)["browser"]
        [run] = [step for step in steps(block) if "pytest -m browser" in step]
        assert "        working-directory: packages/${{ matrix.package }}" in run
        assert "        env:\n          MOXI_TEST_PART: ${{ matrix.part }}\n" in run
        assert ("pytest -m browser --ui-browser ${{ matrix.engine }} -n auto --durations=20 "
                "--ui-traces ui-traces") in run
        [traces] = [step for step in steps(block) if "actions/upload-artifact@" in step]
        assert "          name: ${{ matrix.traces }}" in traces


def test_github_shows_each_browser_job_under_the_name_the_table_gives_it():
    rows = PICK.rows(PICK.workspace(REPO))["browser"]
    names = [PICK.job_name("browser", row) for row in rows]
    for name in ("ci.yml", "queue.yml"):
        found = jobs(name)
        assert [shown_name("browser", found["browser"], leg)
                for leg in legs(found["browser"])] == names, name
        assert shown_name(EVERY_PART, found[EVERY_PART], {}) == PICK.EVERY_PART
    assert PICK.picked_for(PICK.workspace(REPO))["browser (*)"] == [*names,
                                                                    PICK.EVERY_PART]
    # Each keeps the form the lander's pattern reads, browser (...).
    assert all(re.fullmatch(r"browser \(.+\)", one) for one in [*names, PICK.EVERY_PART])


def test_a_split_package_s_parts_run_from_1_to_n_and_a_whole_one_keeps_its_name():
    rows = PICK.rows(PICK.workspace(REPO))["browser"]
    by_job: dict[tuple[str, str], list[dict[str, object]]] = {}
    for row in rows:
        by_job.setdefault((str(row["package"]), str(row["engine"])), []).append(row)
    assert sorted(by_job) == sorted((package, engine) for package in PICK.BROWSER
                                    for engine in PICK.BROWSER_ENGINES)
    for (package, engine), parts in by_job.items():
        n = PICK.browser_parts(package, engine)
        assert len(parts) == n, (package, engine)
        if n == 1:
            assert parts == [{"package": package, "engine": engine,
                              "name": f"browser ({package}, {engine})", "part": "",
                              "traces": f"ui-traces-{package}-{engine}"}]
            continue
        assert [row["part"] for row in parts] == [f"{k}/{n}" for k in range(1, n + 1)]
        assert [row["name"] for row in parts] == [
            f"browser ({package}, {engine}, {k} of {n})" for k in range(1, n + 1)]


def test_no_two_trace_artifacts_of_a_whole_run_share_a_name():
    ci = jobs("ci.yml")
    names = [str(row["traces"]) for row in PICK.rows(PICK.workspace(REPO))["browser"]]
    [other] = [step for step in steps(ci["browser-other"])
               if "actions/upload-artifact@" in step]
    template = re.search(r"^          name: (.*)$", other, re.MULTILINE).group(1)
    names += [re.sub(r"\$\{\{ matrix\.(\w+) \}\}", lambda key: str(leg[key.group(1)]),
                     template) for leg in legs(ci["browser-other"])]
    assert len(names) == len(set(names)), names


def but_needs_and_if(block: str) -> str:
    """A job's block without its one `needs:` line and its one job-level `if:` line."""
    lines = block.split("\n")
    for prefix in ("    needs:", "    if:"):
        found = [at for at, line in enumerate(lines) if line.startswith(prefix)]
        assert len(found) == 1, (prefix, block)
        del lines[found[0]]
    return "\n".join(lines)


#: ci.yml's rounds-windows limit and the bound of its `third` and `rest` legs: they
#: outgrew the hour that queue.yml's twin keeps.
ROUNDS_WINDOWS_ROOM = {"limit": "120", "rest": "6000"}
#: How long a slow Windows runner took before rounds' tests started: about 6 minutes
#: in main's full run of 2026-12-29.
ROUNDS_WINDOWS_SETUP_S = 360
#: ci.yml and queue.yml's rounds-macos limit and the bound of its `rest` leg.
ROUNDS_MACOS_ROOM = {"limit": "105", "rest": "5400"}
#: ci.yml's linux job limit and the bound of each package's run in its two checks.
LINUX_ROOM = {"limit": "150", "bound": "2700"}


def but_comments(block: str) -> str:
    """A job's block without its comment lines."""
    return "\n".join(line for line in block.split("\n")
                     if not line.lstrip().startswith("#"))


def but_rest_s_room(block: str) -> str:
    """ci.yml's rounds-windows block as queue.yml's twin has it, its comments left out:
    the hour's limit and the hour's bound for `third` and `rest` put back."""
    out = but_comments(block)
    out = out.replace(f"    timeout-minutes: {ROUNDS_WINDOWS_ROOM['limit']}\n",
                      "    timeout-minutes: 60\n", 1)
    room = f'MOXI_TEST_SUITE_BOUND_S: "{ROUNDS_WINDOWS_ROOM["rest"]}"'
    assert out.count(room) == 2
    return out.replace(room, 'MOXI_TEST_SUITE_BOUND_S: "3240"')


def test_queue_s_shared_jobs_are_ci_s_line_for_line():
    ci, queue = jobs("ci.yml"), jobs("queue.yml")
    for key in ("pick", "web", "browser", EVERY_PART):
        assert queue[key] == ci[key], key
    # The six Windows and macOS jobs differ from their twins in two lines alone: the
    # needs line and the if line, which make them wait in a candidate's run for the
    # jobs that decide its landing.
    for key in SYSTEM_JOBS:
        assert queue[key] != ci[key], key
        mine, twin = queue[key], ci[key]
        if key == "rounds-windows":
            mine, twin = but_comments(mine), but_rest_s_room(twin)
        assert but_needs_and_if(mine) == but_needs_and_if(twin), key
    # web needs no pick and runs on all three systems.
    assert "needs:" not in ci["web"]
    assert "        os: [ubuntu-latest, macos-latest, windows-latest]" in ci["web"]


#: The jobs that decide a candidate's landing and that queue.yml's Windows and macOS
#: jobs wait for. web gates too, but is not waited for: it is one matrix over all three
#: systems, so a red Windows or macOS web leg would skip every leg.
GATING_NEEDS = ["pick", "scoped-tree", "scoped", "browser", EVERY_PART]


def waits_for_the_gating_jobs(output: str) -> str:
    """The if line of a queue.yml Windows or macOS job reading the pick's `output`: it
    runs once its needs have ended, a skipped one included, and none failed or was
    cancelled."""
    return ("    if: ${{ !cancelled() && !github.event.deleted && needs.pick.result == "
            "'success' && !contains(needs.*.result, 'failure') && "
            "!contains(needs.*.result, 'cancelled') && "
            f"needs.pick.outputs.{output} != '[]' }}}}")


def test_each_per_package_job_reads_the_pick_and_none_may_fail():
    for name in ("ci.yml", "queue.yml"):
        found = jobs(name)
        for key, output in {"browser": "browser", **SYSTEM_JOBS}.items():
            block = found[key]
            if name == "queue.yml" and key in SYSTEM_JOBS:
                # Until the Windows and macOS jobs gate, a candidate's run starts them
                # only after the jobs that decide its landing, so those take the
                # account's job slots first.
                assert needs_of(block) == GATING_NEEDS, (name, key)
                condition = waits_for_the_gating_jobs(output)
                assert f"\n{condition}\n" in f"{block}\n", (name, key)
                assert "always()" not in block, (name, key)
                assert [line for line in block.splitlines()
                        if "cancelled()" in line] == [condition], (name, key)
            else:
                assert needs_of(block) == ["pick"], (name, key)
                assert (f"    if: ${{{{ !github.event.deleted && needs.pick.outputs.{output} "
                        f"!= '[]' }}}}") in block, (name, key)
                assert "always()" not in block and "cancelled()" not in block
            if key == "secrets-windows":
                # One run or none: a matrix would add its value to the shown name.
                assert "    strategy:" not in block, (name, key)
            else:
                assert f"fromJSON(needs.pick.outputs.{output})" in block, (name, key)
        for key, block in found.items():
            assert "continue-on-error" not in block, (name, key)
            assert "github.ref" not in block, (name, key)


def starts(block: str, results: dict[str, str], rows: str) -> bool:
    """Whether GitHub starts a job whose `if` is one `&&` chain opened by !cancelled(),
    once its needs ended with `results`, in a run not cancelled whose pick gave `rows`.
    A term this doesn't know fails the test that asks."""
    condition = setting(block, "if")
    assert condition.startswith("${{ !cancelled() && ") and condition.endswith(" }}")
    met = []
    for term in condition[len("${{ "):-len(" }}")].split(" && "):
        refused = re.fullmatch(r"!contains\(needs\.\*\.result, '(\w+)'\)", term)
        if refused:
            met.append(refused.group(1) not in [results[need] for need in needs_of(block)])
        elif re.fullmatch(r"needs\.pick\.outputs\.\w+ != '\[\]'", term):
            met.append(rows != "[]")
        elif term == "needs.pick.result == 'success'":
            met.append(results["pick"] == "success")
        else:
            assert term in ("!cancelled()", "!github.event.deleted"), term
    return all(met)


@pytest.mark.parametrize("job", SYSTEM_JOBS)
def test_a_system_job_waits_for_the_browser_count_and_runs_when_it_was_skipped(job):
    """In a candidate's run the job starts after a green count of the browser jobs, and
    also when the pick gave no browser rows, so that both were skipped; a red or a
    cancelled count skips it, as a red browser job does."""
    block = jobs("queue.yml")[job]
    green = dict.fromkeys(needs_of(block), "success")
    assert EVERY_PART in green

    assert starts(block, green, '["a row"]')
    assert starts(block, {**green, "browser": "skipped", EVERY_PART: "skipped"},
                  '["a row"]')
    assert not starts(block, green, "[]")
    for need, ended in itertools.product(green, ("failure", "cancelled")):
        assert not starts(block, {**green, need: ended}, '["a row"]'), (need, ended)


def test_no_job_waits_for_web_and_ci_s_jobs_wait_for_no_gating_job():
    """web is waited for by no job of either workflow, and every system in ci.yml's run
    starts side by side: no ci.yml job needs scoped-tree, scoped or browser but the one
    that counts the browser jobs, and no ci.yml job needs that one."""
    for name in ("ci.yml", "queue.yml"):
        for key, block in jobs(name).items():
            assert "web" not in needs_of(block), (name, key)
    for key, block in jobs("ci.yml").items():
        if key == EVERY_PART:
            assert needs_of(block) == ["pick", "browser"]
            continue
        assert not {"scoped-tree", "scoped", "browser", EVERY_PART} & set(needs_of(block)), key


def test_every_part_counts_the_browser_jobs_after_they_end_with_its_own_token():
    for name in ("ci.yml", "queue.yml"):
        block = jobs(name)[EVERY_PART]
        assert needs_of(block) == ["pick", "browser"], name
        # Not cancelled, so after a failed browser job too, and only when the pick gave
        # browser rows.
        assert setting(block, "if") == (
            "${{ !cancelled() && !github.event.deleted && needs.pick.result == 'success' "
            "&& needs.pick.outputs.browser != '[]' }}")
        assert setting(block, "name") == PICK.EVERY_PART
        assert setting(block, "runs-on") == "ubuntu-latest"
        assert 0 < int(setting(block, "timeout-minutes")) <= 30
        # The one job that may read the run's actions; it reads the tree too.
        assert "\n    permissions:\n      actions: read\n      contents: read\n" in block
        assert "continue-on-error" not in block and "matrix" not in block
        [run] = [step for step in steps(block) if "every_part.py" in step]
        assert ("          ROWS: ${{ needs.pick.outputs.browser }}\n"
                "          GITHUB_TOKEN: ${{ github.token }}\n") in run
        assert run.endswith(
            "        run: uv run --no-project --python 3.12 python tools/ci/every_part.py")
    for name in ("ci.yml", "queue.yml"):
        others = [key for key, block in jobs(name).items()
                  if "permissions:" in block and key != EVERY_PART]
        assert others == [], name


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
        assert runs_on(ci[job], {})[0] == (system,)
    assert setting(ci["secrets-windows"], "runs-on") == "windows-latest"


def test_github_shows_each_system_job_under_the_name_the_table_gives_it():
    """The table's names are the ones GitHub lists, matrix values appended where a job's
    name reads none of them, in both workflows, for a whole run's every leg."""
    rows = PICK.rows(PICK.workspace(REPO))
    for name in ("ci.yml", "queue.yml"):
        found = jobs(name)
        for job, output in SYSTEM_JOBS.items():
            shown = [shown_name(job, found[job], leg) for leg in legs(found[job])]
            assert shown == [PICK.job_name(job, row) for row in rows[output]], (name, job)


def test_browser_other_is_named_by_package_system_and_engine_alone():
    block = jobs("ci.yml")["browser-other"]
    assert setting(block, "name") == ("browser-other (${{ matrix.package }}, ${{ matrix.os }}, "
                                      "${{ matrix.engine }})")


def test_browser_other_runs_ui_s_webkit_tests_on_two_workers_and_the_rest_one_per_core():
    block = jobs("ci.yml")["browser-other"]
    runs = {(leg["package"], leg["os"], leg["engine"]):
            (leg.get("workers"), leg.get("durations")) for leg in legs(block)}
    assert runs.pop(("ui", "macos-latest", "webkit")) == (
        2, "--durations=40 --durations-min=15")
    assert set(runs.values()) == {(None, None)}
    run = [step for step in steps(block) if "pytest -m browser" in step]
    assert len(run) == 1
    assert "-n ${{ matrix.workers || 'auto' }} ${{ matrix.durations }}" in run[0]


#: The step that points git's global config at a file in the job's temp folder. A
#: self-hosted runner keeps its user's own global config from job to job, so a job that
#: writes a global git setting runs this step first.
JOB_GIT_CONFIG = ("      - shell: bash\n"
                  '        run: echo "GIT_CONFIG_GLOBAL=$RUNNER_TEMP/gitconfig" >> "$GITHUB_ENV"')


def test_a_step_writes_global_git_settings_only_into_its_job_s_own_file():
    written = []
    for path in sorted(WORKFLOWS.glob("*.y*ml")):
        for key, block in jobs(path.name).items():
            if "\n    steps:\n" not in block:
                continue
            listed = steps(block)
            for position, step in enumerate(listed):
                if re.search(r"\bgit config --global\b", step):
                    written.append(f"{path.name} {key}")
                    assert JOB_GIT_CONFIG in listed[:position], \
                        f"{path.name}'s {key} job writes git's global config without " \
                        "pointing GIT_CONFIG_GLOBAL into its temp folder first"
    assert written


def test_the_browser_install_retries_only_an_apt_failure():
    browsers = {
        "check.yml": jobs("check.yml")["scoped"],
        "ci.yml": jobs("ci.yml")["browser"],
        "queue.yml": jobs("queue.yml")["browser"],
    }
    script = APT_SCRIPT.read_text(encoding="utf-8")
    assert 'MOXI_CI_APT_WINDOW_S:-720' in script
    assert 'MOXI_CI_APT_PAUSES_S:-30 60 120' in script
    assert 'Installation process exited with code: 100' in script
    assert "Unable to locate package" in script
    assert "Failed to fetch" in script and "Some index files failed" in script
    # A later try moves to another of Ubuntu's own archive hosts.
    assert "FALLBACK_HOSTS=(archive.ubuntu.com security.ubuntu.com)" in script
    for name, browser in browsers.items():
        # apt fails fast on a host that doesn't answer.
        assert ("""printf '%s\\n' 'Acquire::Retries "3";' 'Acquire::http::Timeout "20";' """
                """'Acquire::https::Timeout "20";' | sudo tee """
                "/etc/apt/apt.conf.d/80-moxi-ci") in browser
        source = browser.split("- name: the runner image and Ubuntu apt source")[1] \
            .split("- name:")[0]
        assert 'apt-archive-source.sh" ensure-source' in source
        install = browser.split("- name: install the browser")[1].split("- name:")[0]
        assert 'apt-archive-source.sh" retry -- uv run --locked' in install
        assert "playwright install --with-deps" in install
        # The fonts skip apt where DejaVu Sans and fc-match are there, else use the window.
        fonts = browser.split("- name: the fallback fonts")[1].split("- name:")[0]
        assert ('if command -v fc-match >/dev/null && command -v fc-list >/dev/null && '
                'fc-list : family | grep -q "DejaVu Sans"; then') in fonts
        assert ('apt-archive-source.sh" retry-packages fontconfig fonts-dejavu-core'
                in fonts), name


#: The jobs that run memory's ordinary tests on Linux, each workflow's own.
BUBBLEWRAP_JOBS = (("check.yml", "scoped"), ("ci.yml", "linux"), ("queue.yml", "scoped"))
#: The lines of the step that gives those jobs bubblewrap, in order.
BUBBLEWRAP_LINES = (
    '"$GITHUB_WORKSPACE/tools/ci/apt-archive-source.sh" retry-packages bubblewrap',
    "sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0",
    'echo MOXI_TEST_BUBBLEWRAP=1 >> "$GITHUB_ENV"',
)


@pytest.mark.parametrize(("name", "job"), BUBBLEWRAP_JOBS)
def test_each_linux_job_running_memory_s_tests_installs_bubblewrap_before_them(name, job):
    """memory's really sandboxed test fails, not skips, where MOXI_TEST_BUBBLEWRAP is set,
    so a job sets it only in the step that installs bubblewrap and lets it make a user
    namespace, and that step comes before every step that runs tests."""
    block = jobs(name)[job]
    assert "    runs-on: ubuntu-latest" in block
    found = steps(block)
    given = [at for at, step in enumerate(found) if "MOXI_TEST_BUBBLEWRAP" in step]
    assert len(given) == 1, given
    run = run_of(found[given[0]])
    places = [run.find(line) for line in BUBBLEWRAP_LINES]
    assert -1 not in places and places == sorted(places), run
    assert re.search(r"^        if:", found[given[0]], re.MULTILINE) is None
    tests = [at for at, step in enumerate(found) if runs_tests(step)]
    assert tests and given[0] < min(tests)


def test_memory_s_sandboxed_test_reads_the_variable_the_jobs_set():
    module = REPO / "packages" / "memory" / "tests" / "test_snapshot_sandbox_run.py"
    assert 'BUBBLEWRAP_ENV = "MOXI_TEST_BUBBLEWRAP"' in module.read_text(encoding="utf-8")


WHOLE_SOURCE = """\
Types: deb
URIs: mirror+file:/etc/apt/apt-mirrors.txt
Suites: resolute resolute-updates resolute-backports
Components: main universe restricted multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg

Types: deb
URIs: mirror+file:/etc/apt/apt-mirrors.txt
Suites: resolute-security
Components: main universe restricted multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
"""
DISABLED_SOURCE = WHOLE_SOURCE.replace("Types: deb", "Types: deb\nEnabled: no")

#: The rows that run the apt archive source script. Its only callers are the workflows'
#: Ubuntu jobs; on Windows a bare `bash` starts System32's WSL launcher ahead of PATH,
#: so the rows skip there and run on Linux and macOS wherever bash is found.
RUNS_APT_SCRIPT = pytest.mark.skipif(
    os.name == "nt" or shutil.which("bash") is None,
    reason="the apt archive source script runs only in the workflows' Ubuntu jobs, "
           "never on Windows, where a bare bash can start the WSL launcher; and it "
           "needs bash")


def apt_root(tmp_path, *, source="", mirrors="archive\n", keyring=True,
             release="VERSION_CODENAME=resolute\n", lists=None):
    root = tmp_path / "root"
    sources = root / "etc" / "apt" / "sources.list.d"
    sources.mkdir(parents=True)
    (root / "etc" / "os-release").write_text(release, encoding="utf-8")
    if source is not None:
        (sources / "ubuntu.sources").write_text(source, encoding="utf-8")
    for name, body in (lists or {}).items():
        (root / "etc" / "apt" / name).write_text(body, encoding="utf-8")
    if mirrors is not None:
        (root / "etc" / "apt" / "apt-mirrors.txt").write_text(mirrors,
                                                                 encoding="utf-8")
    if keyring:
        archive = root / "usr" / "share" / "keyrings" / "ubuntu-archive-keyring.gpg"
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"keyring")
    apt_get = tmp_path / "apt-get"
    apt_get.write_text("#!/usr/bin/env bash\nprintf '%s\\n' \"$*\" >> \"$APT_CALLS\"\n",
                       encoding="utf-8")
    apt_get.chmod(0o755)
    return root, apt_get, tmp_path / "apt-calls"


def run_source(root, apt_get, calls):
    env = {**os.environ, "APT_CALLS": str(calls), "ImageOS": "ubuntu26",
           "ImageVersion": "20261207.23.1"}
    return subprocess.run(["bash", str(APT_SCRIPT), "ensure-source", str(root),
                           str(apt_get)], capture_output=True, text=True, env=env)


@RUNS_APT_SCRIPT
def test_a_whole_ubuntu_source_is_left_alone(tmp_path):
    root, apt_get, calls = apt_root(tmp_path, source=WHOLE_SOURCE)
    done = run_source(root, apt_get, calls)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == ["runner image: ubuntu26 20261207.23.1",
                                        "Ubuntu apt source: whole for resolute"]
    assert (root / "etc/apt/sources.list.d/ubuntu.sources").read_text() == WHOLE_SOURCE
    assert not calls.exists()


@pytest.mark.parametrize("source", ["", DISABLED_SOURCE],
                         ids=["empty", "disabled"])
@RUNS_APT_SCRIPT
def test_an_empty_or_disabled_ubuntu_source_is_restored(tmp_path, source):
    root, apt_get, calls = apt_root(tmp_path, source=source)
    done = run_source(root, apt_get, calls)
    assert done.returncode == 0, done.stderr
    restored = (root / "etc/apt/sources.list.d/ubuntu.sources").read_text()
    assert restored == WHOLE_SOURCE
    assert done.stdout.splitlines()[:2] == ["runner image: ubuntu26 20261207.23.1",
                                            "Ubuntu apt source: restored for resolute"]
    assert calls.read_text() == "update\n"


def enabled_as(value: str) -> str:
    return WHOLE_SOURCE.replace("Types: deb", f"Types: deb\nEnabled: {value}")


@pytest.mark.parametrize("value", ["no", "No", "false", "FALSE", "off", "Without",
                                   "disable", "0"])
@RUNS_APT_SCRIPT
def test_every_value_apt_reads_as_disabled_turns_the_ubuntu_source_off(tmp_path, value):
    root, apt_get, calls = apt_root(tmp_path, source=enabled_as(value))
    done = run_source(root, apt_get, calls)
    assert done.returncode == 0, done.stderr
    assert "Ubuntu apt source: restored for resolute" in done.stdout.splitlines()
    assert (root / "etc/apt/sources.list.d/ubuntu.sources").read_text() == WHOLE_SOURCE
    assert calls.read_text() == "update\n"


# apt reads an empty or unknown Enabled as on; a field may run on to the next line.
@pytest.mark.parametrize("source", [
    enabled_as("yes"), enabled_as("True"), enabled_as(""), enabled_as("maybe"),
    WHOLE_SOURCE.replace("Suites: resolute resolute-updates",
                         "Suites: noble\n resolute\n resolute-updates"),
    WHOLE_SOURCE.replace("Types: deb\n", "# an operator's note\nTypes: deb\n", 1),
], ids=["yes", "true", "empty", "unknown", "continued-suites", "comment-line"])
@RUNS_APT_SCRIPT
def test_a_source_apt_reads_as_enabled_is_left_alone(tmp_path, source):
    root, apt_get, calls = apt_root(tmp_path, source=source)
    done = run_source(root, apt_get, calls)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[1:] == ["Ubuntu apt source: whole for resolute"]
    assert (root / "etc/apt/sources.list.d/ubuntu.sources").read_text() == source
    assert not calls.exists()


# A / inside a bracket ends the pattern for the BSD awk on macOS, which then reads no
# source at all; the patterns write it as \/ outside a bracket.
def test_no_awk_pattern_of_the_apt_script_puts_a_slash_inside_a_bracket():
    script = APT_SCRIPT.read_text(encoding="utf-8")
    programs = re.findall(r"awk -v codename=\"\$codename\" '(.*?)' \"\$source\"", script,
                          re.DOTALL)
    assert len(programs) == 2
    for program in programs:
        bare = re.sub(r'"[^"\n]*"', '""', program)
        assert re.findall(r"(?<!\\)\[[^\]\n]*(?<!\\)/.*", bare) == []


ARCHIVE_LINE = ("deb [arch=amd64 signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg]"
                " http://archive.ubuntu.com/ubuntu resolute main\n")


@pytest.mark.parametrize("name", ["sources.list", "sources.list.d/archive.list"])
@pytest.mark.parametrize("line", [
    ARCHIVE_LINE,
    "deb mirror+file:/etc/apt/apt-mirrors.txt resolute main universe\n",
    "  deb http://ports.ubuntu.com/ubuntu-ports/ resolute main # arm64\n",
    "deb [ arch=amd64 ] http://us-west-2.ec2.archive.ubuntu.com/ubuntu/ resolute main\n",
], ids=["options", "mirror", "ports-comment", "spaced-options"])
@RUNS_APT_SCRIPT
def test_a_one_line_ubuntu_entry_leaves_the_source_alone(tmp_path, name, line):
    root, apt_get, calls = apt_root(tmp_path, lists={name: line})
    done = run_source(root, apt_get, calls)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[1:] == ["Ubuntu apt source: whole for resolute"]
    assert (root / "etc/apt/sources.list.d/ubuntu.sources").read_text() == ""
    assert not calls.exists()


@pytest.mark.parametrize("name", ["sources.list", "sources.list.d/archive.list"])
@pytest.mark.parametrize("line", [
    "# " + ARCHIVE_LINE,
    ARCHIVE_LINE.replace("deb ", "deb-src ", 1),
    "deb http://archive.ubuntu.com/ubuntu noble main # resolute\n",
    "deb http://archive.ubuntu.com/ubuntu noble resolute\n",
    "deb [arch=amd64 resolute=1] http://archive.ubuntu.com/ubuntu noble main\n",
    "deb http://archive.ubuntu.com/ubuntu resolute-security main\n",
    "deb https://packages.microsoft.com/ubuntu/26.04/prod resolute main\n",
], ids=["commented", "deb-src", "codename-in-comment", "codename-as-component",
        "codename-in-options", "security-only", "other-archive"])
@RUNS_APT_SCRIPT
def test_a_one_line_entry_apt_does_not_read_as_the_archive_restores_it(tmp_path, name,
                                                                        line):
    root, apt_get, calls = apt_root(tmp_path, lists={name: line})
    done = run_source(root, apt_get, calls)
    assert done.returncode == 0, done.stderr
    assert "Ubuntu apt source: restored for resolute" in done.stdout.splitlines()
    assert (root / "etc/apt/sources.list.d/ubuntu.sources").read_text() == WHOLE_SOURCE
    assert (root / "etc/apt" / name).read_text() == line
    assert calls.read_text() == "update\n"


# The broken hosted runner: ubuntu.sources written empty at boot, the Microsoft list the
# only enabled source, and the mirror list and archive keyring both in place.
BROKEN_RUNNER_LISTS = {
    "sources.list": ("# Ubuntu sources have moved to the /etc/apt/sources.list.d/"
                     "ubuntu.sources file, which uses the deb822 format.\n"),
    "sources.list.d/microsoft-prod.list": (
        "deb [arch=amd64,arm64,armhf signed-by=/usr/share/keyrings/microsoft-prod.gpg]"
        " https://packages.microsoft.com/ubuntu/26.04/prod resolute main\n"),
}
BROKEN_RUNNER_MIRRORS = ("http://us-west-2.ec2.archive.ubuntu.com/ubuntu/\tpriority:1\n"
                         "https://archive.ubuntu.com/ubuntu/\tpriority:2\n"
                         "https://security.ubuntu.com/ubuntu/\tpriority:3\n")


@RUNS_APT_SCRIPT
def test_the_broken_runner_s_empty_source_beside_the_microsoft_list_is_restored(tmp_path):
    root, apt_get, calls = apt_root(tmp_path, source="", mirrors=BROKEN_RUNNER_MIRRORS,
                                    lists=BROKEN_RUNNER_LISTS)
    done = run_source(root, apt_get, calls)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == ["runner image: ubuntu26 20261207.23.1",
                                        "Ubuntu apt source: restored for resolute"]
    assert (root / "etc/apt/sources.list.d/ubuntu.sources").read_text() == WHOLE_SOURCE
    for name, body in BROKEN_RUNNER_LISTS.items():
        assert (root / "etc/apt" / name).read_text() == body
    assert calls.read_text() == "update\n"


@pytest.mark.parametrize("mirrors", [None, ""], ids=["missing", "empty"])
@RUNS_APT_SCRIPT
def test_a_missing_mirror_list_uses_the_ubuntu_archives(tmp_path, mirrors):
    root, apt_get, calls = apt_root(tmp_path, mirrors=mirrors)
    done = run_source(root, apt_get, calls)
    assert done.returncode == 0, done.stderr
    restored = (root / "etc/apt/sources.list.d/ubuntu.sources").read_text()
    assert "URIs: http://archive.ubuntu.com/ubuntu/" in restored
    assert "URIs: http://security.ubuntu.com/ubuntu/" in restored
    assert "mirror+file:" not in restored
    assert calls.read_text() == "update\n"


@RUNS_APT_SCRIPT
def test_a_missing_archive_keyring_stops_before_writing_a_source(tmp_path):
    root, apt_get, calls = apt_root(tmp_path, keyring=False)
    done = run_source(root, apt_get, calls)
    assert done.returncode == 1
    assert "Ubuntu archive keyring is missing" in done.stderr
    assert (root / "etc/apt/sources.list.d/ubuntu.sources").read_text() == ""
    assert not calls.exists()


@RUNS_APT_SCRIPT
def test_an_unknown_release_stops_before_writing_a_source(tmp_path):
    root, apt_get, calls = apt_root(tmp_path, release="NAME=Ubuntu\n")
    done = run_source(root, apt_get, calls)
    assert done.returncode == 1
    assert "Ubuntu release codename is missing" in done.stderr
    assert (root / "etc/apt/sources.list.d/ubuntu.sources").read_text() == ""
    assert not calls.exists()


def retry_command(tmp_path, body):
    command = tmp_path / "command"
    command.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
    command.chmod(0o755)
    attempts = tmp_path / "attempts"
    env = {**os.environ, "ATTEMPTS": str(attempts), "MOXI_CI_APT_PAUSES_S": "0",
           "MOXI_CI_APT_ROOT": str(tmp_path / "no-apt")}
    done = subprocess.run(["bash", str(APT_SCRIPT), "retry", "--", str(command)],
                          capture_output=True, text=True, env=env)
    return done, attempts


@RUNS_APT_SCRIPT
def test_a_package_apt_cannot_locate_is_not_retried(tmp_path):
    done, attempts = retry_command(
        tmp_path,
        "printf 'try\\n' >> \"$ATTEMPTS\"\n"
        "echo 'E: Unable to locate package fonts-unifont'\n"
        "echo 'Installation process exited with code: 100'\n"
        "exit 1\n")
    assert done.returncode == 1
    assert "apt could not locate packages: fonts-unifont; not retrying" in done.stderr
    assert attempts.read_text().splitlines() == ["try"]


@RUNS_APT_SCRIPT
def test_a_failed_index_fetch_is_retried_even_when_packages_are_not_found(tmp_path):
    done, attempts = retry_command(
        tmp_path,
        "if [[ ! -s \"$ATTEMPTS\" ]]; then\n"
        "  printf 'first\\n' >> \"$ATTEMPTS\"\n"
        "  echo 'Err:1 http://archive.ubuntu.com resolute InRelease'\n"
        "  echo 'W: Some index files failed to download.'\n"
        "  echo 'E: Unable to locate package fonts-unifont'\n"
        "  echo 'Installation process exited with code: 100'\n"
        "  exit 1\n"
        "fi\n"
        "printf 'second\\n' >> \"$ATTEMPTS\"\n")
    assert done.returncode == 0, done.stderr
    assert attempts.read_text().splitlines() == ["first", "second"]
    assert "apt fetch failed; try 2 in 0s" in done.stdout


#: The rows that end a try with apt-get or dpkg among its processes. The step that
#: follows reads the process names as Linux's ps gives them, and the script runs on
#: Ubuntu alone.
RUNS_APT_SCRIPT_ON_LINUX = pytest.mark.skipif(
    not sys.platform.startswith("linux") or shutil.which("bash") is None,
    reason="the step after a try that ended while apt-get or dpkg ran reads Linux's "
           "process names; the script runs only in the workflows' Ubuntu jobs")


def fake_tool(bin_dir, name, body):
    """A bash script named `name`. Its first line names bash itself, not env, so the
    process keeps the script's name, as ps shows a real dpkg or apt-get."""
    tool = bin_dir / name
    tool.write_text(f"#!{shutil.which('bash')}\n" + body, encoding="utf-8")
    tool.chmod(0o755)
    return tool


def retry_within(tmp_path, body, *, try_s, window_s=60, verb=("retry", "--"),
                 env=None, stdin=""):
    """Runs the script's retry over a command whose body is `body`, with a try limit of
    `try_s` seconds and no pause between tries, against a stand-in apt root with no
    mirror list unless `env` names one. It returns the run, the lines the command wrote
    to `$ATTEMPTS`, and the seconds the run took."""
    command = fake_tool(tmp_path, "command", body)
    attempts = tmp_path / "attempts"
    args = [*verb, str(command)] if verb[0] == "retry" else list(verb)
    run_env = {**os.environ, "ATTEMPTS": str(attempts), "MOXI_CI_APT_PAUSES_S": "0",
               "MOXI_CI_APT_TRY_S": str(try_s), "MOXI_CI_APT_WINDOW_S": str(window_s),
               "PY": sys.executable, "MOXI_CI_APT_ROOT": str(tmp_path / "no-apt"),
               **(env or {})}
    started = time.monotonic()
    done = subprocess.run(["bash", str(APT_SCRIPT), *args], capture_output=True,
                          text=True, env=run_env, input=stdin, timeout=60)
    took_s = time.monotonic() - started
    lines = attempts.read_text().splitlines() if attempts.exists() else []
    return done, lines, took_s


#: The line try 1 gives where the stand-in apt root has no mirror list.
NO_MIRROR_LIST = ("try 1 uses the hosts the apt sources name: "
                  "no mirror list at {}/etc/apt/apt-mirrors.txt")


def is_running(pid: int) -> bool:
    """Whether the process runs: neither gone nor a zombie left to its new parent."""
    shown = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True,
                           text=True, check=False).stdout.strip()
    return bool(shown) and not shown.startswith("Z")


def end_strays(pids_file):
    """Kills what a failed row left, so no process outlives the test."""
    if not pids_file.exists():
        return
    for line in pids_file.read_text().split():
        try:
            os.kill(int(line), 9)
        except (OSError, ValueError):
            pass


def test_each_try_s_limit_and_the_steps_limits_are_pinned():
    script = APT_SCRIPT.read_text(encoding="utf-8")
    # A try is cut at 5 minutes; two cut tries and the first pause, 5 + 0.5 + 5 = 10.5
    # minutes, fit into the 12-minute window, and a try that starts at the window's end
    # ends by 12 + 5 = 17 minutes, inside the step's 18.
    assert "MOXI_CI_APT_TRY_S:-300" in script
    assert "MOXI_CI_APT_WINDOW_S:-720" in script
    assert 300 + 30 + 300 <= 720 < 720 + 300 < 18 * 60
    for name in ("ci.yml", "queue.yml"):
        browser = steps(jobs(name)["browser"])
        install = [one for one in browser
                   if "- name: install the browser and the system libraries" in one]
        fonts = [one for one in browser if "- name: the fallback fonts" in one]
        assert len(install) == 1 and len(fonts) == 1, name
        for step in (*install, *fonts):
            assert "apt-archive-source.sh\" retry" in step, (name, step)
            assert re.search(r"^        timeout-minutes: 18$", step, re.MULTILINE), \
                (name, step)
        # The macOS and Windows installs run Playwright once, with no script, so the
        # step's own limit ends a hung one.
        other = [one for one in steps(jobs(name)["browser-other"])
                 if "- name: install the browser and the system libraries" in one]
        assert len(other) == 1, name
        assert "run: uv run --locked --all-packages --all-extras playwright install " \
               "--with-deps" in other[0]
        assert re.search(r"^        timeout-minutes: 10$", other[0], re.MULTILINE), name
        assert int(setting(jobs(name)["browser"], "timeout-minutes")) > 18
        assert int(setting(jobs(name)["browser-other"], "timeout-minutes")) > 10


@RUNS_APT_SCRIPT
def test_a_try_that_never_ends_is_ended_at_its_limit_and_the_next_try_decides(tmp_path):
    done, lines, took_s = retry_within(
        tmp_path,
        "if [[ ! -s \"$ATTEMPTS\" ]]; then\n"
        "  printf 'first\\n' >> \"$ATTEMPTS\"\n"
        "  sleep 60\n"
        "fi\n"
        "printf 'second\\n' >> \"$ATTEMPTS\"\n"
        "echo 'the second try'\n",
        try_s=1)
    assert done.returncode == 0, done.stdout + done.stderr
    assert lines == ["first", "second"]
    assert "try 1 reached its 1s limit: ended it and its" in done.stdout
    assert "try 1 hit the 1s limit; try 2 in 0s" in done.stdout
    assert done.stdout.endswith("the second try\n")
    assert took_s < 5


@RUNS_APT_SCRIPT
def test_an_ended_try_leaves_no_process_it_started_running(tmp_path):
    # The first try starts a child in a session of its own, one in a process group of
    # its own and one that ignores TERM, INT and HUP, then hangs. The job's user owns
    # them all here: a root process, which sudo starts on the runner, takes the same
    # path through sudo, and no row runs sudo.
    strays = tmp_path / "strays"
    seen = tmp_path / "seen"
    body = (
        "if [[ ! -s \"$ATTEMPTS\" ]]; then\n"
        "  printf 'first\\n' >> \"$ATTEMPTS\"\n"
        "  \"$PY\" -c 'import os, sys, time; os.setsid(); "
        "open(sys.argv[1], \"a\").write(f\"{os.getpid()}\\n\"); time.sleep(60)' "
        "\"$STRAYS\" &\n"
        "  \"$PY\" -c 'import os, sys, time; os.setpgid(0, 0); "
        "open(sys.argv[1], \"a\").write(f\"{os.getpid()}\\n\"); time.sleep(60)' "
        "\"$STRAYS\" &\n"
        "  ( trap '' TERM INT HUP; exec sleep 60 ) &\n"
        "  printf '%s\\n' \"$!\" >> \"$STRAYS\"\n"
        "  while [[ \"$(wc -l < \"$STRAYS\")\" -lt 3 ]]; do sleep 0.05; done\n"
        "  sleep 60\n"
        "fi\n"
        "printf 'second\\n' >> \"$ATTEMPTS\"\n"
        "for pid in $(cat \"$STRAYS\"); do\n"
        "  state=\"$(ps -o stat= -p \"$pid\" || true)\"\n"
        "  case \"$state\" in ''|Z*) echo gone ;; *) echo running ;; esac >> \"$SEEN\"\n"
        "done\n")
    try:
        done, lines, _ = retry_within(tmp_path, body, try_s=2,
                                      env={"STRAYS": str(strays), "SEEN": str(seen)})
        assert done.returncode == 0, done.stdout + done.stderr
        assert lines == ["first", "second"]
        pids = [int(one) for one in strays.read_text().split()]
        assert len(pids) == 3
        # Gone before the second try began, and still gone after the run.
        assert seen.read_text().splitlines() == ["gone"] * 3
        assert [pid for pid in pids if is_running(pid)] == []
    finally:
        end_strays(strays)


@RUNS_APT_SCRIPT
def test_a_command_that_hangs_every_time_fails_inside_its_window_at_the_limit(tmp_path):
    # Tries start as before, while the 3 s window has time left, so two or three
    # start; each is cut at 1 s, and the last cut one's line ends the run.
    done, lines, took_s = retry_within(
        tmp_path,
        "printf 'try\\n' >> \"$ATTEMPTS\"\n"
        "sleep 60\n",
        try_s=1, window_s=3)
    assert done.returncode == 124
    assert 2 <= len(lines) <= 3
    assert done.stdout.count("reached its 1s limit: ended it") == len(lines)
    assert done.stdout.rstrip().endswith(
        f"try {len(lines)} hit the 1s limit; the 12-minute window is spent")
    assert took_s < 3 + 1 + 1.5


@RUNS_APT_SCRIPT
def test_a_quick_apt_failure_is_tried_again_as_before_without_the_limit(tmp_path):
    done, lines, took_s = retry_within(
        tmp_path,
        "printf 'try\\n' >> \"$ATTEMPTS\"\n"
        "echo 'Err:1 http://archive.ubuntu.com resolute InRelease'\n"
        "exit 100\n",
        try_s=5, window_s=1)
    assert done.returncode == 100
    assert len(lines) >= 1
    assert "apt fetch failed on try" in done.stdout
    assert "limit" not in done.stdout
    assert took_s < 4


@RUNS_APT_SCRIPT
def test_a_quick_other_failure_ends_at_once_with_its_output_and_code(tmp_path):
    done, lines, took_s = retry_within(
        tmp_path,
        "printf 'try\\n' >> \"$ATTEMPTS\"\n"
        "echo 'to stdout'\n"
        "echo 'to stderr' >&2\n"
        "exit 3\n",
        try_s=5)
    assert done.returncode == 3
    assert lines == ["try"]
    assert done.stdout == (f"{NO_MIRROR_LIST.format(tmp_path / 'no-apt')}\n"
                           "to stdout\nto stderr\n")
    assert done.stderr == ""
    assert took_s < 2


@RUNS_APT_SCRIPT
def test_a_quick_success_runs_once_with_its_input_and_output(tmp_path):
    done, lines, took_s = retry_within(
        tmp_path,
        "printf 'try\\n' >> \"$ATTEMPTS\"\n"
        "read -r line\n"
        "echo \"read: $line\"\n"
        "echo 'to stderr' >&2\n",
        try_s=5, stdin="fed\n")
    assert done.returncode == 0, done.stderr
    assert lines == ["try"]
    assert done.stdout == (f"{NO_MIRROR_LIST.format(tmp_path / 'no-apt')}\n"
                           "read: fed\nto stderr\n")
    assert done.stderr == ""
    assert took_s < 2


def fake_root_tools(tmp_path):
    """A bin folder whose sudo runs its command as the caller, and whose dpkg hangs on
    an install but records `--configure -a`, so the rows reach neither root nor the
    machine's own dpkg."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_tool(bin_dir, "sudo", "[[ \"$1\" == -n ]] && shift\n"
                               "[[ \"$1\" == -- ]] && shift\n"
                               "exec \"$@\"\n")
    fake_tool(bin_dir, "dpkg", "if [[ \"$*\" == '--configure -a' ]]; then\n"
                               "  printf 'configure\\n' >> \"$ATTEMPTS\"\n"
                               "  exit 0\n"
                               "fi\n"
                               "sleep 60 &\n"
                               "wait\n")
    return bin_dir, {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}


@RUNS_APT_SCRIPT_ON_LINUX
def test_dpkg_finishes_its_work_after_a_try_that_ended_while_dpkg_ran(tmp_path):
    _, env = fake_root_tools(tmp_path)
    done, lines, took_s = retry_within(
        tmp_path,
        "if [[ ! -s \"$ATTEMPTS\" ]]; then\n"
        "  printf 'first\\n' >> \"$ATTEMPTS\"\n"
        "  sudo -- dpkg -i probe.deb\n"
        "fi\n"
        "printf 'second\\n' >> \"$ATTEMPTS\"\n",
        try_s=1, env=env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert lines == ["first", "configure", "second"]
    assert "dpkg --configure -a, after the try that reached its limit" in done.stdout
    assert took_s < 5


@RUNS_APT_SCRIPT_ON_LINUX
def test_dpkg_is_left_alone_when_no_try_follows_the_one_that_ended(tmp_path):
    _, env = fake_root_tools(tmp_path)
    done, lines, took_s = retry_within(
        tmp_path, "printf 'try\\n' >> \"$ATTEMPTS\"\nsudo -- dpkg -i probe.deb\n",
        try_s=1, window_s=1, env=env)
    assert done.returncode == 124
    assert lines == ["try"]
    assert "dpkg --configure -a" not in done.stdout
    assert took_s < 4


@RUNS_APT_SCRIPT_ON_LINUX
def test_the_time_dpkg_takes_counts_in_the_window(tmp_path):
    bin_dir, env = fake_root_tools(tmp_path)
    fake_tool(bin_dir, "dpkg", "[[ \"$*\" == '--configure -a' ]] "
                               "&& printf 'configure\\n' >> \"$ATTEMPTS\"\n"
                               "sleep 60 &\n"
                               "wait\n")
    done, lines, took_s = retry_within(
        tmp_path, "printf 'try\\n' >> \"$ATTEMPTS\"\nsudo -- dpkg -i probe.deb\n",
        try_s=3, window_s=5, env=env)
    # The try ends at 3 s and dpkg at 6 s, past the window: no second try.
    assert done.returncode == 124
    assert lines == ["try", "configure"]
    assert "the 12-minute window is spent" in done.stdout
    assert took_s < 5 + 3 + 1.5


@RUNS_APT_SCRIPT_ON_LINUX
def test_a_package_install_that_hangs_is_ended_at_its_limit_and_tried_again(tmp_path):
    bin_dir, env = fake_root_tools(tmp_path)
    fake_tool(bin_dir, "apt-get", "printf '%s\\n' \"$*\" >> \"$ATTEMPTS\"\n"
                                  "if [[ \"$(wc -l < \"$ATTEMPTS\")\" -eq 1 ]]; then\n"
                                  "  sleep 60\n"
                                  "fi\n")
    done, lines, took_s = retry_within(tmp_path, "", try_s=1, env=env,
                                       verb=("retry-packages", "fontconfig"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert lines == ["update", "configure", "update", "install -y fontconfig"]
    assert "try 1 hit the 1s limit; try 2 in 0s" in done.stdout
    assert took_s < 5


#: The runner image's mirror list: Azure's archive first, then two of Ubuntu's own.
RUNNER_MIRRORS = ("http://azure.archive.ubuntu.com/ubuntu/\tpriority:1\n"
                  "https://archive.ubuntu.com/ubuntu/\tpriority:2\n"
                  "https://security.ubuntu.com/ubuntu/\tpriority:3\n")
#: A command body that writes the mirror list's first host, as apt orders the list by
#: priority, to `$ATTEMPTS` at each try, and fails as an apt fetch fails on each try
#: before the `$PASS_AT`th.
FETCH_FROM_THE_HEAD = (
    "awk '!/^#/ { p = $2; sub(/priority:/, \"\", p); print p + 0, $1 }' \"$MIRRORS\" \\\n"
    "  | sort -n | head -n 1 | cut -d ' ' -f 2 >> \"$ATTEMPTS\"\n"
    "if [[ \"$(wc -l < \"$ATTEMPTS\")\" -lt \"$PASS_AT\" ]]; then\n"
    "  echo 'Err:1 http://azure.archive.ubuntu.com/ubuntu resolute InRelease'\n"
    "  exit 100\n"
    "fi\n")


def mirror_root(tmp_path, mirrors):
    """A stand-in apt root whose mirror list reads `mirrors`, and the env that points
    the script and the command at it."""
    apt_dir = tmp_path / "apt-root" / "etc" / "apt"
    apt_dir.mkdir(parents=True)
    listed = apt_dir / "apt-mirrors.txt"
    listed.write_text(mirrors, encoding="utf-8")
    return listed, {"MOXI_CI_APT_ROOT": str(tmp_path / "apt-root"),
                    "MIRRORS": str(listed)}


@RUNS_APT_SCRIPT
def test_a_try_after_one_that_reached_its_limit_fetches_from_another_host(tmp_path):
    listed, env = mirror_root(tmp_path, RUNNER_MIRRORS)
    done, lines, took_s = retry_within(
        tmp_path,
        "head -n 1 \"$MIRRORS\" | cut -f 1 >> \"$ATTEMPTS\"\n"
        "if [[ \"$(wc -l < \"$ATTEMPTS\")\" -eq 1 ]]; then sleep 60; fi\n",
        try_s=1, env=env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert lines == ["http://azure.archive.ubuntu.com/ubuntu/",
                     "https://archive.ubuntu.com/ubuntu/"]
    said = done.stdout.splitlines()
    assert said[0] == f"try 1 uses azure.archive.ubuntu.com, the first of {listed}"
    assert f"try 2 uses archive.ubuntu.com, now the first of {listed}" in said
    assert said.index("try 1 hit the 1s limit; try 2 in 0s, 0 of 12 minutes left") \
        < said.index(f"try 2 uses archive.ubuntu.com, now the first of {listed}")
    # The host try 1 used stays in the list, after the new first, for apt to fall back on.
    assert listed.read_text() == ("https://archive.ubuntu.com/ubuntu/\tpriority:1\n"
                                  "http://azure.archive.ubuntu.com/ubuntu/\tpriority:2\n"
                                  "https://security.ubuntu.com/ubuntu/\tpriority:3\n")
    assert took_s < 5


@RUNS_APT_SCRIPT
def test_each_try_after_a_failed_fetch_fetches_from_a_host_no_try_used_before(tmp_path):
    listed, env = mirror_root(tmp_path, RUNNER_MIRRORS)
    done, lines, _ = retry_within(tmp_path, FETCH_FROM_THE_HEAD, try_s=5,
                                  env={**env, "PASS_AT": "3"})
    assert done.returncode == 0, done.stdout + done.stderr
    assert lines == ["http://azure.archive.ubuntu.com/ubuntu/",
                     "https://archive.ubuntu.com/ubuntu/",
                     "https://security.ubuntu.com/ubuntu/"]
    assert [line for line in done.stdout.splitlines() if " uses " in line] == [
        f"try 1 uses azure.archive.ubuntu.com, the first of {listed}",
        f"try 2 uses archive.ubuntu.com, now the first of {listed}",
        f"try 3 uses security.ubuntu.com, now the first of {listed}",
    ]


@RUNS_APT_SCRIPT
def test_a_list_of_one_host_moves_to_ubuntu_s_own_hosts_in_their_order(tmp_path):
    # The list's priorities, not its lines' order, say which host it names first.
    listed, env = mirror_root(
        tmp_path,
        "# the image's mirror\n"
        "http://mirror.example.org/ubuntu/\tpriority:9\n"
        "http://azure.archive.ubuntu.com/ubuntu/\tpriority:1\n")
    done, lines, _ = retry_within(tmp_path, FETCH_FROM_THE_HEAD, try_s=5,
                                  env={**env, "PASS_AT": "4"})
    assert done.returncode == 0, done.stdout + done.stderr
    # A host that isn't Ubuntu's own is kept as a fallback but never moved to the head.
    assert lines == ["http://azure.archive.ubuntu.com/ubuntu/",
                     "http://archive.ubuntu.com/ubuntu/",
                     "http://security.ubuntu.com/ubuntu/",
                     "http://azure.archive.ubuntu.com/ubuntu/"]
    assert listed.read_text() == ("http://azure.archive.ubuntu.com/ubuntu/\tpriority:1\n"
                                  "http://mirror.example.org/ubuntu/\tpriority:2\n")


@RUNS_APT_SCRIPT
def test_without_a_mirror_list_each_try_says_it_uses_the_sources_hosts(tmp_path):
    done, lines, _ = retry_within(
        tmp_path,
        "printf 'try\\n' >> \"$ATTEMPTS\"\n"
        "if [[ \"$(wc -l < \"$ATTEMPTS\")\" -eq 1 ]]; then\n"
        "  echo 'Err:1 http://archive.ubuntu.com resolute InRelease'\n"
        "  exit 100\n"
        "fi\n",
        try_s=5)
    assert done.returncode == 0, done.stdout + done.stderr
    assert lines == ["try", "try"]
    said = done.stdout.splitlines()
    assert said[0] == NO_MIRROR_LIST.format(tmp_path / "no-apt")
    assert "try 2 uses the hosts the apt sources name: no mirror list to move" in said
    assert not (tmp_path / "no-apt").exists()


# --- check.yml, a branch tip's check ------------------------------------------------------

def test_the_build_check_runs_on_every_ci_branch_but_ci_main_and_a_candidate_s():
    assert on_push("check.yml") == (
        '  push:\n    branches: ["ci/**", "!ci/main", "!ci/queue-*"]\n')
    assert re.search(r"^name: build-check$", text("check.yml"), re.MULTILINE)
    # A newer push to the same branch cancels the run still going.
    assert ("concurrency:\n  group: build-check-${{ github.ref }}\n"
            "  cancel-in-progress: true\n") in text("check.yml")


def test_no_job_of_the_build_check_is_named_linux():
    found = jobs("check.yml")
    assert set(found) == {"pick", "scoped-tree", "scoped", "web"}
    for key, block in found.items():
        assert not key.startswith("linux")
        named = re.search(r"^    name: (.*)$", block, re.MULTILINE)
        assert named is None or "linux" not in named.group(1)
        assert "    if: ${{ !github.event.deleted" in block, key


def test_the_build_check_finds_its_base_among_main_s_commits_and_picks_the_touched():
    pick = jobs("check.yml")["pick"]
    # ci/main and every candidate are fetched; a candidate gives the main commit in its
    # name, never its tip.
    assert "git fetch --no-tags --quiet origin '+refs/heads/ci/*:refs/remotes/origin/ci/*'" in pick
    assert "'refs/remotes/origin/ci/main^{commit}'" in pick
    assert "'refs/remotes/origin/ci/queue-*'" in pick
    assert 'short="${ref#ci/queue-}"' in pick and "[0-9a-f]{12}" in pick
    assert 'git merge-base --is-ancestor "$other" "${found[$i]}"' in pick
    assert 'echo "base=$base" >> "$GITHUB_OUTPUT"' in pick
    assert '>> "$GITHUB_STEP_SUMMARY"' in pick
    # The touched packages alone, without their dependents; with no base, every member.
    assert ('picked="$(uv run --locked --package moxi-dev moxi-dev check --pick --base '
            '"$BASE" | jq -c .packages)"') in pick
    assert "--with-dependents" not in pick
    assert '["tool"]["uv"]["workspace"]["members"]' in pick
    assert 'echo "picked: $picked"' in pick
    assert 'echo "picked for scoped (*): $scoped"' in pick
    # The scoped matrix's order is the candidate's: the slowest suites first.
    assert re.search(r"^          SCOPED_FIRST: (.*)$", pick, re.MULTILINE).group(1).split() \
        == scoped_first()
    program = re.compile(r'scoped="\$\(jq -nc .*?\)"', re.DOTALL)
    assert program.search(pick).group(0) == SCOPED_ORDER


#: The jq program that puts the picked packages in the merge queue's scoped order, as
#: `tools/ci/pick.py`'s `scoped` does: SCOPED_FIRST's first, in its order, then the rest.
SCOPED_ORDER = """scoped="$(jq -nc --argjson picked "$picked" --arg first "$SCOPED_FIRST" \\
            '($first | split(" ")) as $f
             | [$f[] | select(. as $p | $picked | any(.[]; . == $p))]
               + [$picked[] | select(. as $p | $f | any(.[]; . == $p) | not)]')\""""


def test_the_build_check_s_web_job_is_ci_s_on_linux_alone():
    web = jobs("check.yml")["web"]
    assert steps(web) == steps(jobs("ci.yml")["web"])
    assert "        os: [ubuntu-latest]\n" in web


def test_the_build_check_s_scoped_jobs_check_one_package_each_six_at_once():
    found = jobs("check.yml")
    assert found["scoped-tree"].rstrip() == jobs("queue.yml")["scoped-tree"].rstrip()
    scoped = found["scoped"]
    assert "    needs: pick\n" in scoped
    assert ("    if: ${{ !github.event.deleted && needs.pick.outputs.scoped != '[]' }}"
            in scoped)
    assert "      fail-fast: false\n" in scoped
    assert "        package: ${{ fromJSON(needs.pick.outputs.scoped) }}" in scoped
    assert "      max-parallel: 6\n" in scoped
    assert "timeout-minutes: 60" in scoped
    assert ('uv run --locked moxi-dev check --with-dependents --base "$BASE" '
            '--package "$PACKAGE" 2>&1 | tee "$log"') in scoped
    assert 'uv run --locked moxi-dev check --full --package "$PACKAGE" 2>&1 | tee "$log"' \
        in scoped


def chromium_packages() -> list[str]:
    line = re.search(r"^          CHROMIUM: (.*)$", jobs("check.yml")["pick"],
                     re.MULTILINE).group(1)
    return line.split()


def test_the_build_check_gives_chromium_to_each_package_whose_check_drives_a_browser():
    assert chromium_packages() == [package.dir for package in check.load_workspace(REPO)
                                   if package.browser]
    scoped = jobs("check.yml")["scoped"]
    browser = [step for step in steps(scoped)
               if "if: contains(fromJSON(needs.pick.outputs.browser), matrix.package)"
               in step]
    # The steps ci.yml's browser jobs take before their tests, Chromium's alone.
    names = ["apt fails fast on a host that does not answer",
             "the runner image and Ubuntu apt source",
             "install the browser and the system libraries it needs",
             "the fallback fonts", "the theme's first font is not installed"]
    assert [re.search(r"- name: (.*)", step).group(1) for step in browser] == names
    ci = {re.search(r"- name: (.*)", step).group(1): step
          for step in steps(jobs("ci.yml")["browser"]) if "- name: " in step}
    for step in browser:
        name = re.search(r"- name: (.*)", step).group(1)
        own = step.replace(
            "\n        if: contains(fromJSON(needs.pick.outputs.browser), matrix.package)", "")
        # ci.yml's two apt retry steps carry a step limit; check.yml's job limit bounds
        # its own, and the script's limit on each try bounds them all alike.
        twin = ci[name].replace("\n        timeout-minutes: 18", "")
        assert own == twin.replace("${{ matrix.engine }}", "chromium"), name


def test_a_build_check_that_leaves_browser_tests_out_fails_its_job(capsys):
    scoped = jobs("check.yml")["scoped"]
    said = re.search(r'if grep -qF "(.*)" "\$log"; then\n\s*echo "::error::', scoped)
    assert said is not None
    workspace = check.load_workspace(REPO)
    plans, left_out = check.browser_plans(workspace, REPO / ".venv", {},
                                          lambda python, env: "no browser", "check")
    assert left_out and set(plans) == set(left_out)
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == len(left_out)
    assert all(said.group(1) in line for line in lines)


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
                runs = [{"id": 7, "head_sha": commit, "event": "push",
                         "head_branch": CANDIDATE}]
                body = {"total_count": len(runs), "workflow_runs": runs}
            elif "/actions/runs/7/jobs" in url:
                jobs = [{"name": name, "conclusion": "success", "status": "completed"}
                        for name in job_names]
                body = {"total_count": len(jobs), "jobs": jobs}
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


# --- named test files on one system ------------------------------------------------------

def test_files_runs_only_on_its_own_branches_and_may_only_read():
    assert on_push("files.yml") == '  push:\n    branches: ["ci-full/files-*"]\n'
    assert FILES.BRANCH_PREFIX == "ci-full/files-"
    loaded = yaml.safe_load(text("files.yml"))
    # YAML 1.1 reads the key `on` as true.
    assert loaded[True] == {"push": {"branches": ["ci-full/files-*"]}}
    assert loaded["permissions"] == {"contents": "read"}
    assert "secrets." not in text("files.yml") and "github.token" not in text("files.yml")
    assert not any("permissions" in job or "continue-on-error" in job
                   for job in loaded["jobs"].values())


def test_files_has_two_jobs_and_none_is_named_linux():
    found = jobs("files.yml")
    assert set(found) == {"rows", "files"}
    for key, block in found.items():
        assert "    if: ${{ !github.event.deleted }}" in block.splitlines()
        for leg in legs(block):
            assert "linux" not in shown_name(key, block, leg)


def test_files_uses_only_actions_the_check_workflows_use_at_the_same_pins():
    def used(name: str) -> set[str]:
        return {step["uses"] for job in yaml.safe_load(text(name))["jobs"].values()
                for step in job["steps"] if "uses" in step}

    found = used("files.yml")
    assert found and found <= used("ci.yml")
    assert all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", one) for one in found)
    for line in re.findall(r"^.*uses: .*$", text("files.yml"), re.MULTILINE):
        assert line in text("ci.yml").splitlines(), line


def test_files_sets_a_job_up_as_other_does():
    ours, others = steps(jobs("files.yml")["files"]), steps(jobs("ci.yml")["other"])
    sync = others.index("      - run: uv sync --locked")
    # uv, Node, tmux and the short temp folder, in other's order, between the checkout of
    # the tested commit and the program.
    assert ours[2:-2] == others[1:sync]
    assert ours[0] == others[0]
    assert any(map(sets_node_up, ours[2:-2]))
    slack = re.compile(r'^  MOXI_TEST_TIMED_SLACK: .*$', re.MULTILINE)
    assert slack.findall(text("files.yml")) == slack.findall(text("ci.yml")) != []


def test_files_runs_the_program_and_the_request_from_outside_the_tested_tree():
    job = yaml.safe_load(text("files.yml"))["jobs"]["files"]
    keep, run, upload = job["steps"][1], job["steps"][-2], job["steps"][-1]
    assert keep["run"].splitlines() == [
        f'cp {FILES.PROGRAM_PATH} {FILES.REQUEST_PATH} "$RUNNER_TEMP/"',
        "git rm -rfq .", 'git checkout --force --detach "HEAD^"']
    assert keep["shell"] == run["shell"] == "bash"
    assert run["env"] == {"JOB": "${{ matrix.name }}"}
    argv = shlex.split(run["run"])
    program = argv.index("$RUNNER_TEMP/files.py")
    given = FILES.parser().parse_args(argv[program + 1:])
    assert (given.verb, given.job) == ("run", "$JOB")
    assert given.request.as_posix() == "$RUNNER_TEMP/request.json"
    assert given.to.as_posix() == "$RUNNER_TEMP/kept"
    # What it keeps goes up whatever happened, under the name `result` fetches.
    assert upload["if"] == "always()"
    assert upload["with"]["path"] == "${{ runner.temp }}/kept"
    assert upload["with"]["name"] == FILES.kept_name("${{ matrix.name }}")


def test_no_shell_line_of_files_reads_an_expression():
    for job in yaml.safe_load(text("files.yml"))["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", "")


def test_files_reads_the_rows_the_program_gives():
    block = jobs("files.yml")["files"]
    assert FILES_INCLUDE in block.splitlines()
    assert "    timeout-minutes: ${{ matrix.limit }}" in block.splitlines()
    assert [(shown_name("files", block, leg), leg) for leg in legs(block)] == [
        (FILES.shown_name("windows"),
         {"name": "windows", "os": "windows-latest", "limit": 55}),
        (FILES.shown_name("macos"), {"name": "macos", "os": MAC_RUNNER, "limit": 55})]
    rows = yaml.safe_load(text("files.yml"))["jobs"]["rows"]
    assert rows["outputs"] == {"jobs": "${{ steps.rows.outputs.jobs }}"}
    assert rows["steps"][-1]["id"] == "rows"
    assert rows["steps"][-1]["run"].endswith(f"python {FILES.PROGRAM_PATH} rows")


def test_a_request_commit_takes_the_program_and_the_workflow_from_here():
    assert FILES.program_root() == REPO
    assert (REPO / FILES.WORKFLOW_PATH) == WORKFLOWS / "files.yml"
    assert (REPO / FILES.WORKFLOW_PATH).is_file() and (REPO / FILES.PROGRAM_PATH).is_file()


@pytest.mark.skipif(shutil.which("bash") is None or sys.platform == "win32",
                    reason="needs bash with this system's paths")
def test_the_tested_commit_is_checked_out_as_its_own_attributes_say(tmp_path):
    # The program is the same file in both commits, and only the tested one says it is
    # checked out with LF. Its own checkout has to win.
    root, kept_dir = tmp_path / "repo", tmp_path / "kept"
    (root / "tools/ci").mkdir(parents=True)
    kept_dir.mkdir()

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(root), "-c", "user.name=Test", "-c",
                        "user.email=test@example.com", *args], check=True,
                       capture_output=True)

    git("init", "-q")
    git("config", "core.autocrlf", "true")
    (root / ".gitattributes").write_text("*.py text eol=lf\n", encoding="utf-8")
    (root / "tools/ci/files.py").write_bytes(b"X = 1\n")
    git("add", ".")
    git("commit", "-qm", "the tested commit")
    git("rm", "-q", ".gitattributes")
    (root / "request.json").write_bytes(b"{}\n")
    git("add", ".")
    git("commit", "-qm", "the request")
    (root / "tools/ci/files.py").unlink()
    git("checkout", "--", ".")
    assert (root / "tools/ci/files.py").read_bytes() == b"X = 1\r\n"
    keep = yaml.safe_load(text("files.yml"))["jobs"]["files"]["steps"][1]["run"]
    subprocess.run(["bash", "-e", "-c", keep], cwd=root, check=True, capture_output=True,
                   env={**os.environ, "RUNNER_TEMP": str(kept_dir)})
    assert (root / "tools/ci/files.py").read_bytes() == b"X = 1\n"
    assert not (root / "request.json").exists() and (root / ".gitattributes").is_file()
    assert sorted(one.name for one in kept_dir.iterdir()) == ["files.py", "request.json"]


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
                row[key] = [scalar(one) for one in listed.group(1).split(",")]
            elif key == "bound":
                row[key] = int(scalar(str(value)))
            else:
                row[key] = scalar(str(value))
    return found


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


def test_the_table_bounds_group_1_everywhere_and_groups_2_and_3_on_their_systems():
    bounds = {(row["os"], row["group"]): row.get("bound")
              for row in PICK.rows(PICK.workspace(REPO))["other"]}
    held = {(system, "group-1"): 1800 for system in PICK.SYSTEMS}
    held["macos-latest", "group-2"] = 1350
    held["macos-latest", "group-3"] = 1350
    held["windows-latest", "group-2"] = 2700
    assert bounds == {(system, group): held.get((system, group))
                      for system in PICK.SYSTEMS for group in PICK.group_legs(system)}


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
        (system, group, list(names)) for system in PICK.SYSTEMS
        for group, names in PICK.group_legs(system).items()]
    for system in PICK.SYSTEMS:
        legs = PICK.group_legs(system)
        held = [name for names in legs.values() for name in names]
        assert sorted(held) == sorted(grouped) and all(legs.values())
        for names in legs.values():
            assert list(names) == [name for name in workspace if name in names]
    [group_step] = [step for step in steps(other) if check_args(step) is not None]
    assert check_args(group_step)[:2] == ["--full", "--package"]
    assert "${{ join(matrix.packages, ' --package ') }}" in group_step
    assert not ({"--leave-out", "--test-file", "--leave-out-test-file"}
                & set(check_args(group_step)))
    for system, job in PICK.ROUNDS_JOBS.items():
        assert f"    name: {job} (${{{{ matrix.leg }}}})" in ci[job]
        assert list(rounds_args(job)) == list(PICK.ROUNDS_LEGS[system])
        for args in rounds_args(job).values():
            assert args[:3] == ["--full", "--package", "rounds"]


def test_each_rounds_job_s_legs_partition_its_test_files_without_fixing_the_legs():
    all_files = {path.name for path in (REPO / "packages" / "rounds" / "tests").glob(
        "test_*.py")}
    assert all_files
    for system, job in PICK.ROUNDS_JOBS.items():
        by_leg = rounds_args(job)
        legs = list(PICK.ROUNDS_LEGS[system])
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
        assert needs_of(block) == needs_of(other) == ["pick"]
        assert runs_on(block, {})[0] == (system,)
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
    assert all(any(group in PICK.group_legs(system) for system in systems)
               for _system, group in bounds)
    for system in systems:
        for group in PICK.group_legs(system):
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


def test_rounds_windows_long_legs_have_room_past_the_hour_in_the_full_run_alone():
    # The full run's `rest` leg outgrew the hour, and then its two hours: on a slow
    # runner it was cut at 96 % of its tests, so `third` takes part of its files.
    ci, queue = jobs("ci.yml")["rounds-windows"], jobs("queue.yml")["rounds-windows"]
    assert setting(ci, "timeout-minutes") == ROUNDS_WINDOWS_ROOM["limit"]
    assert int(ROUNDS_WINDOWS_ROOM["limit"]) >= 110
    assert setting(queue, "timeout-minutes") == "60"
    # A long leg's own bound ends its run with time to spare after a slow setup, so the
    # check names what failed and the evidence step runs: with the bound at the limit
    # less 6 minutes, pytest's late start put it past the job's limit, which cut the job.
    assert int(ROUNDS_WINDOWS_ROOM["rest"]) + 2 * ROUNDS_WINDOWS_SETUP_S <= int(
        ROUNDS_WINDOWS_ROOM["limit"]) * 60
    for name, block in (("ci.yml", ci), ("queue.yml", queue)):
        bounds = {}
        for step in steps(block):
            leg = re.search(r"^        if: matrix\.leg == '(\w+)'$", step, re.MULTILINE)
            bound = re.search(rf'^          {check.SUITE_BOUND_ENV}: "(\d+)"$', step,
                              re.MULTILINE)
            if leg and bound:
                bounds[leg.group(1)] = bound.group(1)
        rest = ROUNDS_WINDOWS_ROOM["rest"] if name == "ci.yml" else "3240"
        assert bounds == {"first": "3240", "second": "3240", "third": rest, "rest": rest}, \
            name


def test_rounds_macos_rest_leg_has_room_for_a_slow_runner():
    # A slow runner cut the `rest` leg at 97 % of its tests at the job's 75 minutes, and
    # again at a bound of 4140 s. The bound ends the run before the job's limit, after
    # the setup, so the check names what failed and the evidence step runs.
    for name in ("ci.yml", "queue.yml"):
        block = jobs(name)["rounds-macos"]
        assert setting(block, "timeout-minutes") == ROUNDS_MACOS_ROOM["limit"], name
        bounds = {}
        for step in steps(block):
            leg = re.search(r"^        if: matrix\.leg == '(\w+)'$", step, re.MULTILINE)
            bound = re.search(rf'^          {check.SUITE_BOUND_ENV}: "(\d+)"$', step,
                              re.MULTILINE)
            if leg and bound:
                bounds[leg.group(1)] = bound.group(1)
        assert bounds == {"first": "3240", "second": "3240",
                          "rest": ROUNDS_MACOS_ROOM["rest"]}, name
    assert int(ROUNDS_MACOS_ROOM["rest"]) + 2 * OUTSIDE_TESTS_S <= int(
        ROUNDS_MACOS_ROOM["limit"]) * 60


def test_the_linux_job_has_room_for_a_whole_run():
    # On a slow GitHub runner a whole run's check took the linux job 115 minutes with
    # rounds' tests cut at 97 % by a bound of 1800 s; the job's limit holds that check
    # with rounds' run out to the longer bound.
    limit = setting(jobs("ci.yml")["linux"], "timeout-minutes")
    assert limit == LINUX_ROOM["limit"]
    assert 115 * 60 - 1800 + int(LINUX_ROOM["bound"]) <= int(limit) * 60


def test_the_jobs_that_check_rounds_on_linux_give_its_tests_longer_than_the_default():
    linux = [step for step in steps(jobs("ci.yml")["linux"])
             if check_args(step) is not None]
    assert len(linux) == 2
    for step in linux:
        assert f'          {check.SUITE_BOUND_ENV}: "{LINUX_ROOM["bound"]}"\n' in step

    # The merge queue's job gets more: rounds' tests took 29 of 30 minutes there, and a
    # run cut at the bound turns a whole batch red.
    for name, bound in (("check.yml", "1800"), ("queue.yml", "2700")):
        scoped = [step for step in steps(jobs(name)["scoped"])
                  if "moxi-dev check" in step and "--package" in step]
        assert scoped, name
        for step in scoped:
            assert (f"          {check.SUITE_BOUND_ENV}: "
                    f"${{{{ matrix.package == 'rounds' && '{bound}' || '' }}}}\n") in step, name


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
    # The gate reads the names GitHub lists: every leg of a whole run but pick and linux.
    shown = [shown_name(job, block, leg) for job, block in ci.items()
             for leg in whole_legs(block, {})]
    assert len(shown) == len(set(shown))
    assert set(shown) - {"pick", "linux"} == set(full_jobs)
    # Each package's Windows and macOS check is in one of the jobs the gate names.
    for system in PICK.SYSTEMS:
        assert f"{PICK.ROUNDS_JOBS[system]} (rest)" in full_jobs
        for group in PICK.group_legs(system):
            assert f"other ({system}, {group})" in full_jobs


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


# --- where each job's every leg runs ----------------------------------------------------

#: The runs-on expression that sends a leg to the listed labels while a repository
#: variable holds the named value (and, with a `matrix.os` test first, only a leg whose
#: `matrix.os` is that value), and every other leg to its fallback: its `matrix.os`, or
#: a quoted literal.
SWITCHED = re.compile(r"\$\{\{ (?:matrix\.os == '([^']+)' && )?vars\.([A-Za-z_]\w*) == "
                      r"'([^']+)' && fromJSON\('(\[[^']*\])'\) "
                      r"\|\| (matrix\.os|'[A-Za-z0-9._-]+') \}\}")

#: The runners each job's legs resolve to, with no repository variable set, where that
#: isn't Linux on GitHub's runners alone, in each workflow, whose shared jobs are
#: ci.yml's line for line; every leg of a job not named here runs on ubuntu-latest.
RUNNERS = {
    (name, job): runners
    for name in ("ci.yml", "queue.yml")
    for job, runners in {
        "browser-other": {("windows-latest",), (MAC_RUNNER,)},
        "every-os": {("windows-latest",), (MAC_RUNNER,)},
        "other": {("windows-latest",), (MAC_RUNNER,)},
        "rounds-macos": {(MAC_RUNNER,)},
        "rounds-windows": {("windows-latest",)},
        "secrets-windows": {("windows-latest",)},
        "web": {("ubuntu-latest",), ("windows-latest",), (MAC_RUNNER,)},
    }.items()
}
RUNNERS["files.yml", "files"] = {("windows-latest",), (MAC_RUNNER,)}


def workflow_names() -> list[str]:
    return sorted(path.name for path in WORKFLOWS.iterdir()
                  if path.suffix in (".yml", ".yaml"))


def scalar(value: str) -> str:
    """A YAML scalar's value: one pair of matching quotes taken off, as YAML reads it. A
    quoted value with its own quote or a backslash inside, or one a quote opens but
    doesn't close, fails, since YAML may read it otherwise."""
    value = value.strip()
    quote = value[:1]
    if quote in ("'", '"') and len(value) > 1 and value.endswith(quote):
        inner = value[1:-1]
        assert not any(one in inner for one in (quote, "\\")), (
            f"a quoted value this test can't read: {value!r}")
        return inner
    assert not value.endswith(("'", '"')) and quote not in ("'", '"'), (
        f"a quoted value this test can't read: {value!r}")
    return value


def matrix_lists(block: str) -> dict[str, list[str]]:
    """A matrix's own keys and the values each can take, `include` and its rows left out.
    A value is a plain list, or an expression: for `os` the union of the JSON lists it
    picks among, for any other key one value that stands for whatever it gives. A form
    this can't read fails, and so does an `exclude`, which no leg reader here applies."""
    found: dict[str, list[str]] = {}
    inside = False
    for line in block.splitlines():
        if line == "      matrix:":
            inside = True
            continue
        if not inside or not line.strip() or line.strip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent <= 6:
            break
        if indent > 8:
            continue
        key = re.fullmatch(r"        ([A-Za-z0-9_-]+):(.*)", line)
        if key is None:
            raise AssertionError(f"a matrix line this test can't read: {line!r}")
        name, value = key.group(1), key.group(2).strip()
        if name == "include":
            continue
        assert name != "exclude", "a matrix exclude this test does not apply"
        listed = re.fullmatch(r"\[([^]]*)\]", value)
        value = value if listed else scalar(value)
        if listed:
            found[name] = [scalar(one) for one in listed.group(1).split(",")]
        elif value.startswith("${{") and value.endswith("}}") and name != "os":
            found[name] = [value]
        elif value.startswith("${{") and value.endswith("}}"):
            picks = re.findall(r"fromJSON\(([^)]*)\)", value)
            assert picks and all(re.fullmatch(r"'\[[^']*\]'", one) for one in picks), (
                f"a matrix os this test can't read: {value!r}")
            found[name] = list(dict.fromkeys(
                one for pick in picks for one in json.loads(pick[1:-1])))
        else:
            raise AssertionError(f"a matrix line this test can't read: {line!r}")
    return found


#: A matrix `include` that is one of the pick's outputs.
PICKED_INCLUDE = re.compile(r"^        include: \$\{\{ fromJSON\(needs\.pick\.outputs\."
                            r"(\w+)\) \}\}$", re.MULTILINE)


#: The matrix `include` of files.yml, the rows its program gives.
FILES_INCLUDE = "        include: ${{ fromJSON(needs.rows.outputs.jobs) }}"


def files_rows() -> list[dict[str, object]]:
    """The rows files.yml's program gives a request of one job for each system."""
    return [row for system in FILES.SYSTEMS for row in FILES.rows(FILES.Request(
        name="words", commit="0" * 40, system=system, data={},
        jobs=(FILES.Job(name=system, limit_minutes=40, steps=()),)))]


def include_rows(block: str) -> list[dict[str, object]]:
    """A matrix's `include` rows: the pick's rows for its output as a whole run gives
    them, every package picked, when the pick gives them, files.yml's as its program
    gives them, else its plain rows."""
    if FILES_INCLUDE in block.splitlines():
        return files_rows()
    output = PICKED_INCLUDE.search(block)
    if output is None:
        return matrix_include(block)
    return [dict(row) for row in PICK.rows(PICK.workspace(REPO))[output.group(1)]]


def legs(block: str) -> list[dict[str, object]]:
    """A job's legs as GitHub makes them: one per combination of its matrix's values, each
    `include` row added to every combination whose own values it agrees with or, if it
    agrees with none, a leg of its own; an `include` the pick gives is read as a whole
    run gives it. A job with no matrix is one leg."""
    if not re.search(r"^      matrix:", block, re.MULTILINE):
        return [{}]
    assert re.search(r"^      matrix:$", block, re.MULTILINE), (
        "a matrix given whole as one expression, which this test can't expand")
    lists = matrix_lists(block)
    combined: list[dict[str, object]] = (
        [dict(zip(lists, one)) for one in itertools.product(*lists.values())]
        if lists else [])
    added: list[dict[str, object]] = []
    for row in include_rows(block):
        fits = [leg for leg in combined
                if all(leg[key] == value for key, value in row.items() if key in lists)]
        for leg in fits:
            leg.update(row)
        if not fits:
            added.append(dict(row))
    return combined + added


#: A matrix value that is a list the pick gives, by its output's name.
PICKED_VALUES = re.compile(r"\$\{\{ fromJSON\(needs\.pick\.outputs\.(\w+)\) \}\}")


def whole_legs(block: str, picked: dict[str, list[str]]) -> list[dict[str, object]]:
    """A job's legs as `legs` reads them, with each value that stands for a list the pick
    gives taken in turn from `picked`, that list by its output's name."""
    found = []
    for leg in legs(block):
        lists = {}
        for key, value in leg.items():
            output = PICKED_VALUES.fullmatch(value) if isinstance(value, str) else None
            lists[key] = picked[output.group(1)] if output else [value]
        found.extend(dict(zip(lists, one)) for one in itertools.product(*lists.values()))
    return found


def shown_name(key: str, block: str, leg: dict[str, object]) -> str:
    """The name GitHub lists a job's leg under: its `name:`, else its key, with each
    `${{ matrix.<key> }}` filled from the leg; when the job has a matrix and its name
    reads none of it, GitHub appends the leg's values, comma-separated in brackets."""
    named = re.search(r"^    name: (.*)$", block, re.MULTILINE)
    name = scalar(named.group(1)) if named else key
    shown = re.sub(r"\$\{\{ matrix\.(\w+) \}\}", lambda one: str(leg[one.group(1)]), name)
    assert "${{" not in shown, f"a job name this test can't read: {name!r}"
    if leg and "${{" not in name:
        values = list(leg.values())
        assert all(isinstance(one, (str, int)) for one in values), (
            f"matrix values this test can't append: {leg!r}")
        shown += f" ({', '.join(str(one) for one in values)})"
    return shown


@pytest.mark.parametrize(("block", "leg", "shown"), [
    # A fixed name and a matrix: GitHub appends the leg's values.
    ("    name: secrets-windows", {"package": "secrets"}, "secrets-windows (secrets)"),
    ("    name: x", {"os": "macos-latest", "bound": 1800}, "x (macos-latest, 1800)"),
    # No name: the key, with the values appended.
    ("    runs-on: x", {"os": "windows-latest"}, "job (windows-latest)"),
    # A name that reads the matrix: nothing appended, the leg's other values included.
    ("    name: other (${{ matrix.os }}, ${{ matrix.group }})",
     {"os": "macos-latest", "group": "group-1", "packages": ["moxi"], "bound": 1800},
     "other (macos-latest, group-1)"),
    # No matrix: the name as written.
    ("    name: secrets-windows", {}, "secrets-windows"),
    ("    runs-on: x", {}, "job"),
])
def test_shown_name_reads_a_job_s_name_as_github_lists_it(block, leg, shown):
    assert shown_name("job", block, leg) == shown


def holds(variables: dict[str, str] | None, name: str, value: str) -> bool:
    """Whether the repository variable `name` equals `value` as GitHub's `==` reads it:
    strings compared ignoring case, and an unset variable equal to no value given here."""
    found = (variables or {}).get(name)
    return found is not None and found.casefold() == value.casefold()


def runs_on(block: str, leg: dict[str, object],
            variables: dict[str, str] | None = None) -> tuple[tuple[str, ...], str | None]:
    """The labels a leg's runner is picked by, and the GitHub-hosted label the leg names
    itself (its `matrix.os`, or a lone literal), if it names one. `variables` are the
    repository's variables, none set by default, as on a fork. Each form the workflows
    use is read as GitHub reads it, a variable's value compared ignoring case as GitHub's
    `==` compares strings; any other form fails, so a new one is taught here first."""
    value = re.search(r"^    runs-on: (.*)$", block, re.MULTILINE)
    assert value is not None, "a job with no runs-on this test can read"
    value = value.group(1).strip()
    listed = re.fullmatch(r"\[([^]]*)\]", value)
    if listed:
        return tuple(scalar(one) for one in listed.group(1).split(",")), None
    value = scalar(value)
    switched = SWITCHED.fullmatch(value)
    if switched and switched.group(5) != "matrix.os":
        assert switched.group(1) is None, (
            f"a runs-on form this test can't resolve: {value!r}")
        literal = switched.group(5)[1:-1]
        if holds(variables, switched.group(2), switched.group(3)):
            return tuple(json.loads(switched.group(4))), None
        return (literal,), literal
    if value == "${{ matrix.os }}" or switched:
        system = leg.get("os")
        assert isinstance(system, str), ("a leg with no matrix.os", leg)
        if (switched and switched.group(1) in (None, system)
                and holds(variables, switched.group(2), switched.group(3))):
            return tuple(json.loads(switched.group(4))), system
        return (system,), system
    assert re.fullmatch(r"[A-Za-z0-9._-]+", value), (
        f"a runs-on form this test can't resolve: {value!r}")
    return (value,), value


def every_leg(variables: dict[str, str]) -> dict[tuple[str, str, str], tuple[str, ...]]:
    """Every leg of every workflow's every job, by workflow, job and leg, and the labels
    its runner is picked by with the repository's variables set to `variables`."""
    found = {}
    for name in workflow_names():
        for job, block in jobs(name).items():
            for leg in legs(block):
                found[(name, job, json.dumps(leg, sort_keys=True))] = (
                    runs_on(block, leg, variables)[0])
    return found


def is_mac(job: str, leg: str) -> bool:
    return json.loads(leg).get("os") == MAC_RUNNER or job == "rounds-macos"


def test_every_macos_leg_runs_hosted_by_default_and_no_job_names_self_hosted():
    runners: dict[tuple[str, str], set[tuple[str, ...]]] = {}
    mac_legs = 0
    for (name, job, leg), labels in every_leg({}).items():
        runners.setdefault((name, job), set()).add(labels)
        assert "self-hosted" not in labels, (name, job, leg, labels)
        if is_mac(job, leg):
            mac_legs += 1
            assert labels == (MAC_RUNNER,), (name, job, leg, labels)
    assert mac_legs
    for key, found in runners.items():
        assert found == RUNNERS.get(key, {("ubuntu-latest",)}), key


@pytest.mark.parametrize("value", [MAC_SWITCH[1], "MAC-1", "Mac-1", "", "yes", "mac-2"])
def test_the_switch_moves_every_macos_leg_to_mac_1_and_nothing_else(value):
    hosted = every_leg({})
    switched = every_leg({MAC_SWITCH[0]: value})
    assert switched.keys() == hosted.keys()
    for (name, job, leg), labels in switched.items():
        where = (name, job, leg, labels)
        if value.casefold() == MAC_SWITCH[1] and is_mac(job, leg):
            assert labels == MAC_LABELS, where
            assert not re.search(r"\bpull_request(_target)?\b", on_push(name)), name
        else:
            assert labels == hosted[(name, job, leg)], where


#: The switch form's two shapes, as the tests below write them.
ON_MATRIX = ("${{ matrix.os == 'macos-latest' && vars.SWITCH == 'on' && "
             "fromJSON('[\"self-hosted\",\"x\"]') || matrix.os }}")
ON_LITERAL = ("${{ vars.SWITCH == 'on' && fromJSON('[\"self-hosted\",\"x\"]') "
              "|| 'macos-latest' }}")


@pytest.mark.parametrize(("value", "leg", "variables", "labels", "named"), [
    ("ubuntu-latest", {}, {}, ("ubuntu-latest",), "ubuntu-latest"),
    ("[self-hosted, macOS]", {}, {}, ("self-hosted", "macOS"), None),
    ("${{ matrix.os }}", {"os": "macos-latest"}, {}, ("macos-latest",), "macos-latest"),
    (ON_MATRIX, {"os": "macos-latest"}, {}, ("macos-latest",), "macos-latest"),
    (ON_MATRIX, {"os": "macos-latest"}, {"SWITCH": "off"}, ("macos-latest",),
     "macos-latest"),
    (ON_MATRIX, {"os": "macos-latest"}, {"SWITCH": "on"}, ("self-hosted", "x"),
     "macos-latest"),
    (ON_MATRIX, {"os": "macos-latest"}, {"SWITCH": "ON"}, ("self-hosted", "x"),
     "macos-latest"),
    (ON_MATRIX, {"os": "windows-latest"}, {"SWITCH": "on"}, ("windows-latest",),
     "windows-latest"),
    ("${{ vars.SWITCH == 'on' && fromJSON('[\"self-hosted\",\"x\"]') "
     "|| matrix.os }}", {"os": "windows-latest"}, {"SWITCH": "on"},
     ("self-hosted", "x"), "windows-latest"),
    (ON_LITERAL, {}, {}, ("macos-latest",), "macos-latest"),
    (ON_LITERAL, {}, {"SWITCH": "on"}, ("self-hosted", "x"), None),
    (ON_LITERAL, {}, {"SWITCH": "On"}, ("self-hosted", "x"), None),
    (ON_LITERAL, {}, {"SWITCH": "one"}, ("macos-latest",), "macos-latest"),
    ('"macos-latest"', {}, {}, ("macos-latest",), "macos-latest"),
    ("[\"macos-latest\"]", {}, {}, ("macos-latest",), None),
    ("[\"self-hosted\", 'macOS']", {}, {}, ("self-hosted", "macOS"), None),
    ("'${{ matrix.os }}'", {"os": "macos-latest"}, {}, ("macos-latest",), "macos-latest"),
])
def test_runs_on_resolves_each_form_for_the_leg(value, leg, variables, labels, named):
    assert runs_on(f"    runs-on: {value}", leg, variables) == (labels, named)


@pytest.mark.parametrize("value", [
    "${{ matrix.runner }}",
    "${{ matrix.os == 'macos-latest' && 'mac' || matrix.os }}",
    "${{ matrix.os == 'macos-latest' && fromJSON('[\"self-hosted\",\"x\"]') "
    "|| matrix.os }}",
    "${{ matrix.os == 'macos-latest' && vars.SWITCH == 'on' && "
    "fromJSON('[\"self-hosted\",\"x\"]') || 'macos-latest' }}",
    "${{ fromJSON(needs.pick.outputs.runner) }}",
])
def test_runs_on_refuses_a_form_it_can_t_resolve(value):
    with pytest.raises(AssertionError, match="can't resolve"):
        runs_on(f"    runs-on: {value}", {"os": "macos-latest"})


def test_legs_expand_the_matrix_and_each_include_row():
    block = """    strategy:
      matrix:
        os: [windows-latest, macos-latest]
        group: [a, b]
        include:
          - group: a
            bound: 9
          - os: ubuntu-latest
            group: c
    runs-on: ${{ matrix.os }}"""
    assert legs(block) == [
        {"os": "windows-latest", "group": "a", "bound": 9},
        {"os": "windows-latest", "group": "b"},
        {"os": "macos-latest", "group": "a", "bound": 9},
        {"os": "macos-latest", "group": "b"},
        {"os": "ubuntu-latest", "group": "c"},
    ]


def test_legs_read_include_rows_alone_an_os_expression_and_no_matrix():
    only_rows = """      matrix:
        include:
          - os: macos-latest
            engine: webkit
          - os: windows-latest
            engine: chromium"""
    assert legs(only_rows) == [{"os": "macos-latest", "engine": "webkit"},
                               {"os": "windows-latest", "engine": "chromium"}]
    picked = """      matrix:
        os: ${{ a && fromJSON('["ubuntu-latest"]') || fromJSON('["ubuntu-latest", "macos-latest"]') }}"""
    assert legs(picked) == [{"os": "ubuntu-latest"}, {"os": "macos-latest"}]
    assert legs("    runs-on: ubuntu-latest") == [{}]


@pytest.mark.parametrize("matrix", [
    "      matrix:\n        os: [a]\n        exclude:\n          - os: a",
    "      matrix:\n        os: ${{ fromJSON(needs.pick.outputs.os) }}",
    "      matrix: ${{ fromJSON(needs.pick.outputs.matrix) }}",
    "      matrix:\n        os: macos-latest",
    "      matrix:\n        - os: macos-latest",
])
def test_legs_refuse_a_matrix_they_can_t_expand(matrix):
    with pytest.raises(AssertionError):
        legs(matrix)


def test_legs_read_quoted_matrix_and_include_values_as_yaml_does():
    block = """      matrix:
        os: ["windows-latest", 'macos-latest']
        include:
          - os: "macos-latest"
            engine: 'webkit'
          - os: "ubuntu-latest"
            packages: ["web", ui]"""
    assert legs(block) == [{"os": "windows-latest"},
                           {"os": "macos-latest", "engine": "webkit"},
                           {"os": "ubuntu-latest", "packages": ["web", "ui"]}]


@pytest.mark.parametrize("value", [
    '"a\\"b"',
    "'a'b'",
    '"a\\\\b"',
    '"macos-latest',
    "macos-latest'",
])
def test_a_quoted_value_yaml_may_read_otherwise_is_refused(value):
    with pytest.raises(AssertionError, match="quoted value"):
        scalar(value)
