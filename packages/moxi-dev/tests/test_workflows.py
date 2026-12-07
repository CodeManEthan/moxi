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
    full = [line for line in text("ci.yml").splitlines() if "moxi-dev check --full" in line]
    assert len(full) == 2
    assert not any("--with-dependents" in line for line in full)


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
