"""The CI pick, `tools/ci/pick.py`: its table's set picks, and the program run on a
scratch repository with a stand-in `uv` that prints a set pick.

The program is the repository's, not the package's; an sdist has no `tools/`.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from moxi_dev import check
from moxi_dev.testing import console_script

REPO = Path(__file__).resolve().parents[3]
PROGRAM = REPO / "tools" / "ci" / "pick.py"

pytestmark = pytest.mark.skipif(not PROGRAM.is_file(),
                                reason="not run from the repository (an sdist has no tools/)")


def load():
    spec = importlib.util.spec_from_file_location("moxi_ci_pick", PROGRAM)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("moxi_ci_pick", module)
    spec.loader.exec_module(module)
    return module


PICK = load() if PROGRAM.is_file() else None


def jobs(picked: list[str]) -> dict[str, list[str]]:
    return {pattern: names for pattern, names in PICK.picked_for(picked).items() if names}


def test_secrets_alone_runs_group_3_on_both_systems_and_its_windows_job():
    assert jobs(["secrets"]) == {
        "scoped (*)": ["secrets"],
        "other (*)": ["other (windows-latest, group-3)", "other (macos-latest, group-3)"],
        "secrets-windows": ["secrets-windows"],
    }
    assert [row["packages"] for row in PICK.rows(["secrets"])["other"]] == [["secrets"]] * 2


def test_cache_alone_runs_its_group_every_os_part_and_browser_rows():
    assert jobs(["cache"]) == {
        "browser (*)": ["browser (cache, firefox)", "browser (cache, chromium)",
                        "browser (every part)"],
        "scoped (*)": ["cache"],
        "other (*)": ["other (windows-latest, group-1)", "other (macos-latest, group-1)"],
        "every-os (*)": ["every-os (windows-latest, cache)", "every-os (macos-latest, cache)"],
        "browser-other (*)": ["browser-other (cache, windows-latest, chromium)",
                              "browser-other (cache, macos-latest, chromium)",
                              "browser-other (cache, macos-latest, webkit)"],
    }
    assert [row["packages"] for row in PICK.rows(["cache"])["other"]] == [["cache"]] * 2


def test_only_ui_s_webkit_browser_row_sets_its_workers_and_durations():
    rows = PICK.rows(["ui", "cache"])["browser_other"]
    assert [row for row in rows if set(row) != {"package", "os", "engine"}] == [
        {"package": "ui", "os": "macos-latest", "engine": "webkit", "workers": 2,
         "durations": "--durations=40 --durations-min=15"}]
    assert "browser-other (ui, macos-latest, webkit)" in jobs(["ui"])["browser-other (*)"]


def test_rounds_alone_runs_its_seven_legs_four_on_windows():
    assert jobs(["rounds"]) == {
        "browser (*)": ["browser (rounds, firefox)", "browser (rounds, chromium)",
                        "browser (every part)"],
        "scoped (*)": ["rounds"],
        "rounds-windows (*)": ["rounds-windows (first)", "rounds-windows (second)",
                              "rounds-windows (third)", "rounds-windows (rest)"],
        "rounds-macos (*)": ["rounds-macos (first)", "rounds-macos (second)",
                            "rounds-macos (rest)"],
    }


def test_a_split_package_s_parts_are_named_and_numbered_from_1_to_n_per_engine():
    assert PICK.picked_for(["launcher"])["browser (*)"] == [
        *(f"browser (launcher, {engine}, {k} of 4)" for engine in ("firefox", "chromium")
          for k in range(1, 5)),
        "browser (every part)",
    ]
    assert [(row["engine"], row["part"], row["traces"])
            for row in PICK.rows(["launcher"])["browser"]] == [
        ("firefox", "1/4", "ui-traces-launcher-firefox-1-of-4"),
        ("firefox", "2/4", "ui-traces-launcher-firefox-2-of-4"),
        ("firefox", "3/4", "ui-traces-launcher-firefox-3-of-4"),
        ("firefox", "4/4", "ui-traces-launcher-firefox-4-of-4"),
        ("chromium", "1/4", "ui-traces-launcher-chromium-1-of-4"),
        ("chromium", "2/4", "ui-traces-launcher-chromium-2-of-4"),
        ("chromium", "3/4", "ui-traces-launcher-chromium-3-of-4"),
        ("chromium", "4/4", "ui-traces-launcher-chromium-4-of-4")]


def test_launcher_s_four_parts_change_only_its_own_jobs_and_drop_no_test(monkeypatch):
    every = list(PICK.BROWSER)
    four = PICK.picked_for(every)["browser (*)"]
    monkeypatch.setitem(PICK.BROWSER_PARTS, ("launcher", None), 3)
    three = PICK.picked_for(every)["browser (*)"]
    ours = re.compile(r"browser \(launcher, .+\)")
    assert [name for name in four if not ours.fullmatch(name)] == \
        [name for name in three if not ours.fullmatch(name)]
    assert sorted(name for name in four if ours.fullmatch(name)) == sorted(
        f"browser (launcher, {engine}, {k} of 4)" for engine in PICK.BROWSER_ENGINES
        for k in range(1, 5))
    assert len(four) == len(three) + 2
    monkeypatch.undo()
    # Each engine's parts are 1/4 to 4/4, once each, and MOXI_TEST_PART's n parts of one
    # collection hold each of its tests once, so no launcher browser test falls out.
    for engine in PICK.BROWSER_ENGINES:
        parts = [row["part"] for row in PICK.rows(["launcher"])["browser"]
                 if row["engine"] == engine]
        assert parts == ["1/4", "2/4", "3/4", "4/4"]


def test_a_package_in_one_part_keeps_its_job_name_and_traces_name_and_sets_no_part():
    assert PICK.rows(["ui"])["browser"][0] == {
        "package": "ui", "engine": "chromium", "name": "browser (ui, chromium)",
        "part": "", "traces": "ui-traces-ui-chromium"}
    assert PICK.rows(["cache"])["browser"] == [
        {"package": "cache", "engine": engine, "name": f"browser (cache, {engine})",
         "part": "", "traces": f"ui-traces-cache-{engine}"}
        for engine in ("firefox", "chromium")]


def test_the_parts_table_names_browser_packages_and_engines_with_two_parts_or_more():
    for (package, engine), parts in PICK.BROWSER_PARTS.items():
        assert package in PICK.BROWSER and engine in (None, *PICK.BROWSER_ENGINES)
        assert isinstance(parts, int) and parts >= 2, (package, engine)
    # Launcher shares a count across both engines. Sessions and UI split Firefox only.
    assert PICK.browser_parts("launcher", "chromium") == 4
    assert PICK.browser_parts("launcher", "firefox") == 4
    assert PICK.browser_parts("sessions", "chromium") == 1
    assert PICK.browser_parts("sessions", "firefox") == 2
    assert PICK.browser_parts("ui", "chromium") == 1
    assert PICK.browser_parts("ui", "firefox") == 2


def in_table_order(picked: list[str]) -> list[tuple[str, str, str]]:
    """The browser rows' package, engine and part for `picked` in the table's own order:
    `BROWSER`'s, each package's engines in `BROWSER_ENGINES`' order, its parts from 1."""
    return [(package, engine, f"{k}/{n}" if n > 1 else "")
            for package in PICK.BROWSER if package in picked
            for engine in PICK.BROWSER_ENGINES
            for n in [PICK.browser_parts(package, engine)] for k in range(1, n + 1)]


def browser_jobs(picked: list[str]) -> list[tuple[str, str, str]]:
    return [(str(row["package"]), str(row["engine"]), str(row["part"]))
            for row in PICK.rows(picked)["browser"]]


def test_the_browser_rows_come_longest_first_with_each_package_and_engine_s_parts_together():
    every = list(PICK.BROWSER)
    found = browser_jobs(every)
    # The same rows as the table's own order, every one once: only the order differs.
    assert sorted(found) == sorted(in_table_order(every))
    assert len(set(found)) == len(found)
    runs = [(package, engine) for package, engine, _part in found]
    together = [job for at, job in enumerate(runs) if at == 0 or runs[at - 1] != job]
    assert together == list(PICK.BROWSER_FIRST) + [
        (package, engine) for package in PICK.BROWSER for engine in PICK.BROWSER_ENGINES
        if (package, engine) not in PICK.BROWSER_FIRST]
    for package, engine in together:
        n = PICK.browser_parts(package, engine)
        assert [part for one, two, part in found if (one, two) == (package, engine)] == \
            ([f"{k}/{n}" for k in range(1, n + 1)] if n > 1 else [""])
    # The longest measured first: launcher's parts, then ui's single Chromium job.
    assert found[:9] == [*(("launcher", engine, f"{k}/4") for engine in ("firefox", "chromium")
                           for k in range(1, 5)),
                         ("ui", "chromium", "")]
    assert found[-2:] == [("connector", "firefox", ""), ("connector", "chromium", "")]


def test_the_longest_first_list_names_browser_packages_and_engines_once_each():
    named = list(PICK.BROWSER_FIRST)
    assert len(set(named)) == len(named)
    for package, engine in named:
        assert package in PICK.BROWSER and engine in PICK.BROWSER_ENGINES, (package, engine)


def test_an_empty_longest_first_list_gives_the_table_s_own_order(monkeypatch):
    monkeypatch.setattr(PICK, "BROWSER_FIRST", ())
    every = list(PICK.BROWSER)
    assert browser_jobs(every) == in_table_order(every)
    assert PICK.picked_for(["cache", "launcher"])["browser (*)"] == [
        "browser (cache, chromium)", "browser (cache, firefox)",
        *(f"browser (launcher, {engine}, {k} of {n})" for engine in PICK.BROWSER_ENGINES
          for n in [PICK.browser_parts("launcher", engine)] for k in range(1, n + 1)),
        "browser (every part)"]


def test_a_package_and_engine_the_list_does_not_name_comes_after_in_the_table_s_order(
        monkeypatch):
    monkeypatch.setattr(PICK, "BROWSER_FIRST", (("turns", "firefox"), ("ui", "firefox")))
    picked = ["ui", "cache", "turns"]
    found = browser_jobs(picked)
    assert found[:3] == [("turns", "firefox", ""), ("ui", "firefox", "1/2"),
                         ("ui", "firefox", "2/2")]
    assert found[3:] == [job for job in in_table_order(picked) if job not in found[:3]]
    # A package the pick didn't reach has no row, though the list names it.
    assert browser_jobs(["cache"]) == [("cache", "chromium", ""), ("cache", "firefox", "")]


def test_nothing_picked_runs_no_job_and_names_every_pattern():
    assert PICK.picked_for([]) == {pattern: [] for pattern in PICK.PATTERNS}
    assert all(found == [] for found in PICK.rows([]).values())


def test_a_group_leg_holds_only_its_picked_packages_in_the_group_s_order():
    [windows, macos] = PICK.rows(["ui", "turns"])["other"]
    assert (windows["os"], windows["group"]) == ("windows-latest", "group-4")
    assert windows["packages"] == ["turns", "ui"]
    assert (macos["os"], macos["group"]) == ("macos-latest", "group-2")
    assert macos["packages"] == ["turns", "ui"]


def test_windows_splits_group_2_and_group_3_and_macos_runs_them_whole():
    windows, macos = PICK.group_legs("windows-latest"), PICK.group_legs("macos-latest")
    assert macos == PICK.GROUPS
    assert list(windows) == ["group-1", "group-2", "group-3", "group-4", "group-5"]
    assert windows["group-1"] == PICK.GROUPS["group-1"]
    assert windows["group-2"] == ("launcher", "repo", "slots")
    assert windows["group-4"] == ("turns", "services", "ui", "notes")
    assert windows["group-3"] == ("usage", "moxi-dev", "secrets", "projects", "loadout",
                                  "tunnel")
    assert windows["group-5"] == ("publishing", "memory", "directories", "fleet", "cloud",
                                  "machines", "remote", "browsers", "tracker")
    for source in ("group-2", "group-3"):
        split = [group for group, (named, _moved) in PICK.SPLITS["windows-latest"].items()
                 if named == source]
        assert sorted(name for group in (source, *split) for name in windows[group]) == \
            sorted(PICK.GROUPS[source])
    assert [row["group"] for row in PICK.rows(["launcher", "turns", "cloud"])["other"]] == [
        "group-2", "group-4", "group-5", "group-2", "group-3"]


def test_the_scoped_list_puts_the_slow_suites_first():
    first = list(PICK.SCOPED_FIRST)
    assert PICK.scoped(sorted([*first, "cache", "ui"])) == [*first, "cache", "ui"]
    assert PICK.scoped(["ui", first[-1], "cache"]) == [first[-1], "ui", "cache"]


# --- the program, on a scratch repository -----------------------------------------------

def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", *args],
        cwd=root, check=True, capture_output=True, text=True).stdout.strip()


STAND_IN = """\
import json, os, sys
from pathlib import Path
with open(Path(__file__).parent / "calls.jsonl", "a", encoding="utf-8") as out:
    out.write(json.dumps(sys.argv[1:]) + "\\n")
print(os.environ["STAND_IN_PICK"])
sys.exit(int(os.environ.get("STAND_IN_STATUS", "0")))
"""


@pytest.fixture
def scratch(tmp_path):
    """A repository with the workspace's member list, two commits on main (`base`, then
    the tip), and a stand-in `uv` first on PATH."""
    root = tmp_path / "r"
    (root / ".github" / "workflows").mkdir(parents=True)
    members = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    members = members[members.index("[tool.uv.workspace]"):]
    members = members[:members.index("]\n", members.index("members = [")) + 2]
    (root / "pyproject.toml").write_text(members, encoding="utf-8")
    for name in ("ci.yml", "queue.yml"):
        (root / ".github" / "workflows" / name).write_text("jobs:\n", encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    (root / "change.txt").write_text("x\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "tip")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    console_script(bin_dir, "uv", STAND_IN)
    return root, bin_dir


def run(scratch, ref: str, pick=("remote",), status: int = 0):
    """The program's exit status, log, outputs and the stand-in's calls, for a push of
    `ref` whose `moxi-dev check --pick` prints `pick`."""
    root, bin_dir = scratch
    output = root.parent / f"out-{len(list(root.parent.glob('out-*')))}.txt"
    output.write_text("", encoding="utf-8")
    calls = bin_dir / "calls.jsonl"
    calls.unlink(missing_ok=True)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
           "GITHUB_REF_NAME": ref, "GITHUB_OUTPUT": str(output),
           "STAND_IN_PICK": json.dumps({"packages": list(pick)}),
           "STAND_IN_STATUS": str(status)}
    done = subprocess.run([sys.executable, str(PROGRAM)], cwd=root, env=env,
                          capture_output=True, text=True, timeout=120, check=False)
    outputs = dict(line.split("=", 1) for line in
                   output.read_text(encoding="utf-8").splitlines())
    called = ([json.loads(line) for line in calls.read_text(encoding="utf-8").splitlines()]
              if calls.exists() else [])
    return done.returncode, done.stdout + done.stderr, outputs, called


def names_every_pattern(log: str) -> None:
    lines = log.splitlines()
    assert any(line.startswith("picked: [") for line in lines), log
    for pattern in PICK.PATTERNS:
        assert any(line.startswith(f"picked for {pattern}: [") for line in lines), \
            (pattern, log)


@pytest.mark.parametrize("ref", ["main", "ci/foo", "ci-full/foo", "ci-full/main-tip"])
def test_main_ci_and_plain_ci_full_are_whole_without_the_check_s_pick(scratch, ref):
    status, log, outputs, called = run(scratch, ref)
    assert status == 0, log
    assert called == []
    assert outputs["whole"] == "true" and outputs["base"] == ""
    every = PICK.workspace(scratch[0])
    assert json.loads(outputs["scoped"]) == PICK.scoped(every)
    assert [row["group"] for row in json.loads(outputs["other"])] == \
        [group for system in PICK.SYSTEMS for group in PICK.group_legs(system)]
    names_every_pattern(log)
    assert f"picked: {json.dumps(every)}" in log
    rows = PICK.rows(every)["browser"]
    assert json.loads(outputs["browser"]) == rows
    names = [row["name"] for row in rows]
    assert f"picked for browser (*): {json.dumps([*names, PICK.EVERY_PART])}" in log


@pytest.mark.parametrize("form", ["ci-full/{b12}-foo", "ci/queue-{b12}-3"])
def test_a_base_in_the_history_is_scoped_by_the_check_s_pick(scratch, form):
    root, _bin = scratch
    base = git(root, "rev-parse", "HEAD~1")
    status, log, outputs, called = run(scratch, form.format(b12=base[:12]))
    assert status == 0, log
    assert called == [["run", "--locked", "--package", "moxi-dev", "moxi-dev", "check",
                       "--pick", "--with-dependents", "--base", base]]
    assert outputs["whole"] == "false" and outputs["base"] == base
    assert json.loads(outputs["other"]) == [
        {"os": "windows-latest", "group": "group-5", "packages": ["remote"]},
        {"os": "macos-latest", "group": "group-3", "packages": ["remote"], "bound": 1350}]
    for empty in ("browser", "rounds_windows", "rounds_macos", "every_os",
                  "browser_other", "secrets"):
        assert outputs[empty] == "[]", empty
    names_every_pattern(log)
    assert 'picked for browser (*): []' in log
    assert 'picked: ["remote"]' in log


def test_a_base_outside_the_history_is_whole_on_ci_full_and_fails_a_candidate(scratch):
    status, log, outputs, called = run(scratch, "ci-full/0123456789ab-foo")
    assert status == 0 and outputs["whole"] == "true" and called == [], log
    status, log, outputs, called = run(scratch, "ci/queue-0123456789ab-3")
    assert status != 0 and outputs == {} and called == []
    assert "no commit 0123456789ab is in the candidate's history" in log


def test_a_candidate_without_a_base_in_its_name_fails(scratch):
    status, log, outputs, _called = run(scratch, "ci/queue-main-3")
    assert status != 0 and outputs == {}
    assert "names no base" in log


@pytest.mark.parametrize("name", ["ci.yml", "queue.yml"])
def test_a_tip_that_changes_a_workflow_is_whole(scratch, name):
    root, _bin = scratch
    base = git(root, "rev-parse", "HEAD")
    (root / ".github" / "workflows" / name).write_text("jobs: {}\n", encoding="utf-8")
    git(root, "commit", "-q", "-am", "workflow")
    status, log, outputs, called = run(scratch, f"ci-full/{base[:12]}-foo")
    assert status == 0, log
    assert called == [] and outputs["whole"] == "true" and outputs["base"] == base
    names_every_pattern(log)


def test_a_pick_of_every_package_is_whole(scratch):
    root, _bin = scratch
    base = git(root, "rev-parse", "HEAD~1")
    status, log, outputs, called = run(scratch, f"ci-full/{base[:12]}-foo",
                                       pick=PICK.workspace(root))
    assert status == 0 and len(called) == 1, log
    assert outputs["whole"] == "true" and outputs["base"] == base


def test_a_failed_check_pick_fails_the_program(scratch):
    root, _bin = scratch
    base = git(root, "rev-parse", "HEAD~1")
    status, log, outputs, called = run(scratch, f"ci/queue-{base[:12]}-3", status=2)
    assert status != 0 and len(called) == 1
    assert outputs == {}
    assert "moxi-dev check --pick exited 2" in log


def test_another_branch_is_scoped_from_origin_main(scratch):
    root, _bin = scratch
    status, log, outputs, called = run(scratch, "work")
    assert status != 0 and called == [] and "origin/main" in log
    base = git(root, "rev-parse", "HEAD~1")
    git(root, "update-ref", "refs/remotes/origin/main", base)
    status, log, outputs, called = run(scratch, "work")
    assert status == 0, log
    assert called[0][-2:] == ["--base", base] and outputs["base"] == base
    names_every_pattern(log)


def scoped_checks(outputs: dict[str, str], package: str) -> list[list[str]]:
    """The `moxi-dev check` arguments queue.yml's scoped job runs for `package`, given
    the pick's `outputs`: each step's `if` on a pick output read as GitHub would."""
    block = (REPO / ".github" / "workflows" / "queue.yml").read_text(encoding="utf-8")
    block = block[block.index("\n  scoped:\n"):]
    block = block[:re.search(r"\n  [\w-]+:\n", block[1:]).start() + 1]
    found = []
    for step in re.split(r"^      - ", block, flags=re.MULTILINE)[1:]:
        command = re.search(r"^(?:        )?run: uv run --locked moxi-dev check (.*)$", step,
                            re.MULTILINE)
        if command is None:
            continue
        condition = re.search(r"^        if: (.*)$", step, re.MULTILINE)
        if condition is not None:
            read = re.fullmatch(r"needs\.pick\.outputs\.(\w+) (==|!=) '([^']*)'",
                                condition.group(1))
            assert read is not None, condition.group(1)
            name, sign, value = read.groups()
            if (outputs[name] == value) != (sign == "=="):
                continue
        line = command.group(1).replace("${{ matrix.package }}", package)
        found.append([outputs["base"] if word == "$BASE" else word
                      for word in shlex.split(line)])
    return found


def test_a_candidate_that_changes_only_a_workflow_runs_every_package_whole(scratch):
    # A workflow is read by moxi-dev alone, so the check's own pick from the base holds
    # only moxi-dev. A scoped job that kept that pick (--with-dependents --base) would
    # refuse every other package; each must check its package without it.
    root, _bin = scratch
    base = git(root, "rev-parse", "HEAD")
    (root / ".github" / "workflows" / "ci.yml").write_text("jobs: {}\n", encoding="utf-8")
    git(root, "commit", "-q", "-am", "workflow")
    status, log, outputs, called = run(scratch, f"ci/queue-{base[:12]}-3",
                                       pick=("moxi-dev",))
    assert status == 0, log
    assert outputs["whole"] == "true" and called == []
    every = PICK.workspace(root)
    scoped = json.loads(outputs["scoped"])
    assert sorted(scoped) == sorted(every) and len(scoped) == len(every)
    for package in scoped:
        runs = scoped_checks(outputs, package)
        assert len(runs) == 1, (package, runs)
        args = check._parser().parse_args(runs[0])
        # Without --with-dependents a --package names the package itself, and no pick
        # from a base can refuse it.
        assert args.full and not args.with_dependents and args.base is None, runs[0]
        assert args.package == [package], runs[0]


def test_a_scoped_candidate_s_jobs_keep_the_pick_from_its_base(scratch):
    root, _bin = scratch
    base = git(root, "rev-parse", "HEAD~1")
    status, log, outputs, _called = run(scratch, f"ci/queue-{base[:12]}-3")
    assert status == 0 and outputs["whole"] == "false", log
    assert json.loads(outputs["scoped"]) == ["remote"]
    assert scoped_checks(outputs, "remote") == [
        ["--with-dependents", "--base", base, "--package", "remote"]]
