"""The pick of a CI run: whether the run checks every package or only those a change
reaches, and which jobs on Linux, Windows and macOS run for them.

Both check workflows, ci.yml and queue.yml, run this program in their `pick` job, and
every per-package job of every system reads what it writes; none picks on its own. It
uses only the standard library and runs from the repository's root, with the pushed
branch's name in `GITHUB_REF_NAME` and the step's output file in `GITHUB_OUTPUT`.

The branch's name decides first:

- `main`, and a `ci/` branch other than a candidate's, check every package (whole).
- A merge queue's candidate, `ci/queue-<B12>-<n>`, is checked from `<B12>`, the first 12
  hex digits of its base. A base that isn't in the pushed history fails the pick.
- `ci-full/<B12>-<name>`, with `<B12>` in the pushed history, is checked from `<B12>`;
  any other `ci-full/` branch is whole, so the plain `ci-full/<branch>` runs every job.
- Any other branch is checked from `origin/main`.

A run checked from a base is whole still when ci.yml or queue.yml differs between the
base and the tip, since those files define the jobs, or when the check's own pick with
the dependents (`moxi-dev check --pick --with-dependents --base <base>`) picks every
package. That pick is the one the merge queue's jobs and rounds' CI reading use: this
program calls it and never copies its rules.

The log names the pick: `picked: <JSON list>`, then a `picked for <pattern>: <JSON
list>` line for each per-package job's name pattern (`PATTERNS`), `[]` included, so a
reader of the run tells a job the change didn't reach from one that never started. The
`scoped` jobs get the packages; every other pattern the names of the jobs it schedules,
the Linux browser jobs' each part of a split package (`BROWSER_PARTS`) and
`EVERY_PART`. The output file gets `whole`, `base`, `scoped` and each job's matrix rows
as a JSON list (`OUTPUTS`).

`TABLE`'s constants map packages to jobs. A whole pick through them gives every job of
a whole run but `pick`, `linux` and `web`, which the release gate's `full-jobs` lists.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path

# --- the table ---------------------------------------------------------------------------

#: The systems the Windows and macOS legs run on, in the jobs' order.
SYSTEMS = ("windows-latest", "macos-latest")

#: The package groups of the `other` job, one leg per system and group (`group_legs`), each
#: group's packages in the workspace's order. Every workspace package but rounds is in
#: exactly one group; rounds runs in legs of its own (`ROUNDS`).
GROUPS = {
    "group-1": ("moxi", "sessions", "cache", "comms", "connector", "statusline"),
    "group-2": ("turns", "launcher", "repo", "slots", "services", "ui", "notes"),
    "group-3": ("usage", "moxi-dev", "secrets", "projects", "loadout", "tunnel",
                "publishing", "memory", "directories", "fleet", "cloud", "machines",
                "remote", "browsers", "tracker"),
}

#: The groups a system splits: each new group, after the table's own, takes the packages
#: named here out of the group it names, on that system alone. On a slow Windows runner
#: group-2 took 68 minutes and group-3 was cut at the job's 75 inside cloud; by that
#: run's package times each of the four legs is about 45 minutes or less with its setup.
#: macOS runs each group whole: its legs fit, and its runners are the scarcer, so a leg
#: more waits there longer than it saves.
SPLITS: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = {
    "windows-latest": {
        "group-4": ("group-2", ("turns", "services", "ui", "notes")),
        "group-5": ("group-3", ("publishing", "memory", "directories", "fleet", "cloud",
                                "machines", "remote", "browsers", "tracker")),
    },
}

#: A group leg's suite bound in seconds, where it isn't the check's default: keyed
#: `(None, group)` for the group on every system, or `(system, group)` for one leg.
GROUP_BOUNDS: dict[tuple[str | None, str], int] = {
    (None, "group-1"): 1800,
    # On GitHub's macOS runners the launcher's suite took 827 s and cloud's 877 s, too
    # near the default; at this bound each group still ends inside its job's 75 minutes.
    ("macos-latest", "group-2"): 1350,
    ("macos-latest", "group-3"): 1350,
    # The launcher's suite needs about 2,000 s, judging by a run cut at 92%.
    ("windows-latest", "group-2"): 2700,
    # On GitHub's Windows runners the turns suite took 856 s and was then cut at the
    # default 900 s; at this bound the group still ends inside its job's 75 minutes.
    ("windows-latest", "group-4"): 1350,
}

#: The package that runs in its own jobs, one per system, each in the legs named here
#: for its system. Windows runs a leg more: on its slow runners `rest` outgrew its job's
#: two hours, while macOS's fits, on the scarcer runners.
ROUNDS = "rounds"
ROUNDS_JOBS = {"windows-latest": "rounds-windows", "macos-latest": "rounds-macos"}
ROUNDS_LEGS = {"windows-latest": ("first", "second", "third", "rest"),
               "macos-latest": ("first", "second", "rest")}

#: The packages `every-os` runs alone, with only the package and what it needs
#: installed, on each of `SYSTEMS`.
EVERY_OS = ("moxi", "cache", "comms")

#: The packages the Linux `browser` jobs run, in Chromium and Firefox.
BROWSER = ("ui", "cache", "comms", "launcher", "usage", "loadout", "projects", "sessions",
           "turns", "services", "connector", "rounds", "repo", "statusline")
BROWSER_ENGINES = ("chromium", "firefox")

#: How many parts a package's Linux browser tests run in, side by side, each part a job
#: of its own: keyed `(package, None)` for both engines, or `(package, engine)` for one.
#: A part keeps every nth of the tests `-m browser` selects (moxi-dev's
#: `MOXI_TEST_PART`). A package not named here runs in one job, named
#: `browser (<package>, <engine>)`; a part's job is `browser (<package>, <engine>, k of
#: n)`. launcher's parts of three ran up to 27 of the 30 minutes a job may take on the
#: hosted runners, so it runs in four.
BROWSER_PARTS: dict[tuple[str, str | None], int] = {
    ("launcher", None): 4,
    ("sessions", "firefox"): 2,
    ("ui", "firefox"): 2,
}

#: The job that counts the browser jobs a run holds against the rows the pick gave
#: (`tools/ci/every_part.py`). Its name matches `browser (*)`, so whatever reads that
#: pattern reads it with the parts.
EVERY_PART = "browser (every part)"

#: The `browser-other` jobs: (package, system, engine).
BROWSER_OTHER = (
    ("ui", "windows-latest", "chromium"),
    ("ui", "macos-latest", "chromium"),
    ("ui", "macos-latest", "webkit"),
    ("cache", "windows-latest", "chromium"),
    ("cache", "macos-latest", "chromium"),
    ("cache", "macos-latest", "webkit"),
)

#: A `browser-other` row's own pytest settings, where it doesn't run one worker per core
#: with no durations list: ui's WebKit tests run on two workers and list their slowest
#: rows, as three WebKit workers on a hosted 3-core runner leave no core for the shells
#: and page servers each row starts. The job's name reads none of them.
BROWSER_OTHER_RUNS: dict[tuple[str, str, str], dict[str, object]] = {
    ("ui", "macos-latest", "webkit"): {"workers": 2,
                                       "durations": "--durations=40 --durations-min=15"},
}

#: The package `secrets-windows` runs.
SECRETS = "secrets"

#: The packages whose suites take longest, slowest first: the merge queue's `scoped`
#: matrix lists them first.
SCOPED_FIRST = ("rounds", "comms", "repo", "turns", "launcher")

#: The Linux browser jobs whose tests take longest, longest first, by package and engine:
#: the `browser` matrix lists their rows first, in this order, each package and engine's
#: parts together and from 1 to n, then the rest in `BROWSER`'s order. The lengths were
#: measured on the hosted runners, a job's middle length over its green runs; a split
#: package's parts are each about as long as the others, so its parts stay together, at
#: the place of the longest. Empty, the rows are in `BROWSER`'s order. GitHub does not
#: promise to start a matrix's jobs in its order, so the list orders the queue and does
#: not fix which job a runner takes first. A job's name doesn't read the order.
BROWSER_FIRST: tuple[tuple[str, str], ...] = (
    ("launcher", "firefox"),
    ("launcher", "chromium"),
    ("ui", "chromium"),
    ("usage", "firefox"),
    ("sessions", "chromium"),
    ("services", "firefox"),
    ("comms", "firefox"),
    ("usage", "chromium"),
    ("rounds", "firefox"),
    ("sessions", "firefox"),
    ("ui", "firefox"),
    ("comms", "chromium"),
    ("services", "chromium"),
    ("rounds", "chromium"),
    ("repo", "firefox"),
    ("repo", "chromium"),
    ("loadout", "firefox"),
    ("projects", "firefox"),
    ("cache", "firefox"),
    ("loadout", "chromium"),
    ("projects", "chromium"),
    ("cache", "chromium"),
    ("turns", "firefox"),
    ("turns", "chromium"),
    ("statusline", "firefox"),
    ("statusline", "chromium"),
    ("connector", "firefox"),
    ("connector", "chromium"),
)

#: The files that define the jobs: a change to either since the base makes the run whole.
WORKFLOWS = (".github/workflows/ci.yml", ".github/workflows/queue.yml")

# --- what the pick prints and writes -----------------------------------------------------

#: Each per-package job's name pattern, in the order the log names them.
PATTERNS = ("browser (*)", "scoped (*)", "other (*)", "rounds-windows (*)",
            "rounds-macos (*)", "every-os (*)", "browser-other (*)", "secrets-windows")

#: The outputs that hold a job's matrix rows, each with the job that reads it. secrets'
#: is one row or none, and its job reads it only to run or be skipped: a matrix there
#: would add the row's value to the name GitHub shows.
OUTPUTS = {"browser": "browser", "other": "other", "rounds_windows": "rounds-windows",
           "rounds_macos": "rounds-macos", "every_os": "every-os",
           "browser_other": "browser-other", "secrets": "secrets-windows"}

_CANDIDATE = re.compile(r"ci/queue-([0-9a-f]{12})-.+")
_FULL_FROM = re.compile(r"ci-full/([0-9a-f]{12})-.+")


class PickFailed(Exception):
    """The pick can't be made; the job fails."""


def workspace(root: Path) -> list[str]:
    """The workspace's packages, each by its folder under `packages/`, in the order the
    root `pyproject.toml`'s `members` names them."""
    try:
        data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        members = data["tool"]["uv"]["workspace"]["members"]
    except (OSError, KeyError, TypeError, tomllib.TOMLDecodeError) as exc:
        raise PickFailed(f"{root} is not a uv workspace root ({exc})") from exc
    return [Path(member).name for member in members]


def rows(picked: Sequence[str]) -> dict[str, list[dict[str, object]]]:
    """Each output's matrix rows for the packages `picked`: a row for each job the
    picked packages reach, in the job's order, and none for a job they don't."""
    chosen = set(picked)
    other = []
    for system in SYSTEMS:
        for group, members in group_legs(system).items():
            packages = [name for name in members if name in chosen]
            if not packages:
                continue
            row: dict[str, object] = {"os": system, "group": group, "packages": packages}
            bound = GROUP_BOUNDS.get((system, group), GROUP_BOUNDS.get((None, group)))
            if bound is not None:
                row["bound"] = bound
            other.append(row)
    found: dict[str, list[dict[str, object]]] = {"browser": browser_rows(picked),
                                                  "other": other}
    for system, job in ROUNDS_JOBS.items():
        found[_output_of(job)] = ([{"leg": leg} for leg in ROUNDS_LEGS[system]]
                                  if ROUNDS in chosen else [])
    found["every_os"] = [{"os": system, "part": part} for system in SYSTEMS
                         for part in EVERY_OS if part in chosen]
    found["browser_other"] = [{"package": package, "os": system, "engine": engine,
                               **BROWSER_OTHER_RUNS.get((package, system, engine), {})}
                              for package, system, engine in BROWSER_OTHER
                              if package in chosen]
    found["secrets"] = [{"package": SECRETS}] if SECRETS in chosen else []
    return found


def group_legs(system: str) -> dict[str, tuple[str, ...]]:
    """The `other` job's groups on `system`, each with its packages, in the job's order:
    the table's groups less what `SPLITS` takes out of them there, then its own."""
    split = SPLITS.get(system, {})
    found = {}
    for group, members in GROUPS.items():
        taken = {name for source, moved in split.values() if source == group
                 for name in moved}
        found[group] = tuple(name for name in members if name not in taken)
    found.update((group, moved) for group, (_source, moved) in split.items())
    return found


def browser_parts(package: str, engine: str) -> int:
    """How many parts `package`'s browser tests run in on `engine` (`BROWSER_PARTS`)."""
    return BROWSER_PARTS.get((package, engine), BROWSER_PARTS.get((package, None), 1))


def browser_rows(picked: Sequence[str]) -> list[dict[str, object]]:
    """The Linux `browser` job's rows for the packages `picked`: one per picked package,
    engine and part, the longest first (`BROWSER_FIRST`), then the rest in `BROWSER`'s
    order, each package and engine's parts from 1 to n. Each holds the job's name, the
    part as `MOXI_TEST_PART` takes it (empty for a package in one part) and the name of
    its traces' artifact, which differs per part."""
    first = {job: at for at, job in enumerate(BROWSER_FIRST)}
    found: list[dict[str, object]] = []
    for package in browser(picked):
        for engine in BROWSER_ENGINES:
            parts = browser_parts(package, engine)
            for part in range(1, parts + 1):
                split = parts > 1
                found.append({
                    "package": package, "engine": engine,
                    "name": (f"browser ({package}, {engine}, {part} of {parts})" if split
                             else f"browser ({package}, {engine})"),
                    "part": f"{part}/{parts}" if split else "",
                    "traces": (f"ui-traces-{package}-{engine}-{part}-of-{parts}" if split
                               else f"ui-traces-{package}-{engine}"),
                })
    # A stable sort: the rows of one package and engine, and the rows of those
    # BROWSER_FIRST doesn't name, keep the order they were made in.
    return sorted(found, key=lambda row: first.get((str(row["package"]),
                                                    str(row["engine"])), len(first)))


def _output_of(job: str) -> str:
    return next(output for output, one in OUTPUTS.items() if one == job)


def job_name(job: str, row: Mapping[str, object]) -> str:
    """The name GitHub gives job `job`'s run of the matrix row `row`."""
    if job == "browser":
        return str(row["name"])
    if job == "other":
        return f"other ({row['os']}, {row['group']})"
    if job in ROUNDS_JOBS.values():
        return f"{job} ({row['leg']})"
    if job == "every-os":
        return f"every-os ({row['os']}, {row['part']})"
    if job == "browser-other":
        return f"browser-other ({row['package']}, {row['os']}, {row['engine']})"
    if job == "secrets-windows":
        return "secrets-windows"
    raise ValueError(f"no job {job!r} in the table")


def browser(picked: Sequence[str]) -> list[str]:
    """The picked packages the Linux browser jobs run, in `BROWSER`'s order."""
    return [name for name in BROWSER if name in picked]


def scoped(picked: Sequence[str]) -> list[str]:
    """The picked packages in the merge queue's `scoped` order: `SCOPED_FIRST`'s first,
    in its order, then the rest in the order picked."""
    return ([name for name in SCOPED_FIRST if name in picked]
            + [name for name in picked if name not in SCOPED_FIRST])


def picked_for(picked: Sequence[str]) -> dict[str, list[str]]:
    """What the pick hands each pattern of `PATTERNS`: the packages for the `scoped`
    jobs, the scheduled jobs' names for the others, `EVERY_PART` among the browser
    jobs' when there are any."""
    found = {"scoped (*)": scoped(picked)}
    by_output = rows(picked)
    for output, job in OUTPUTS.items():
        pattern = job if job == "secrets-windows" else f"{job} (*)"
        found[pattern] = [job_name(job, row) for row in by_output[output]]
    if found["browser (*)"]:
        found["browser (*)"].append(EVERY_PART)
    return {pattern: found[pattern] for pattern in PATTERNS}


def whole_jobs(packages: Sequence[str]) -> list[str]:
    """Every job name a whole pick of `packages` schedules: the Linux browser jobs and
    `EVERY_PART`, then each Windows and macOS job; `pick`, `linux` and `web` aren't
    picked."""
    names: list[str] = []
    for pattern, listed in picked_for(packages).items():
        if pattern != "scoped (*)":
            names += listed
    return names


def placed() -> list[str]:
    """Every package the table places in a Windows and macOS check: the groups' and
    rounds."""
    return [name for members in GROUPS.values() for name in members] + [ROUNDS]


# --- the decision ------------------------------------------------------------------------

def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                          check=False)


def in_history(root: Path, short: str) -> str | None:
    """The full hash of commit `short` when it is the tip or one of its ancestors, else
    None."""
    found = _git(root, "rev-parse", "--verify", "--quiet", f"{short}^{{commit}}")
    if found.returncode != 0:
        return None
    full = found.stdout.strip()
    if _git(root, "merge-base", "--is-ancestor", full, "HEAD").returncode != 0:
        return None
    return full


def base_of(root: Path, ref: str) -> str | None:
    """The base a push of branch `ref` is checked from, as a full hash, or None when the
    push checks every package. Raises `PickFailed` where a base is needed and can't be
    found."""
    if ref == "main":
        return None
    if ref.startswith("ci/queue-"):
        named = _CANDIDATE.fullmatch(ref)
        if named is None:
            raise PickFailed(f"the branch {ref} names no base: "
                             f"ci/queue-<12 hex digits>-<n>")
        base = in_history(root, named.group(1))
        if base is None:
            raise PickFailed(f"no commit {named.group(1)} is in the candidate's history")
        return base
    if ref.startswith("ci/"):
        return None
    if ref.startswith("ci-full/"):
        named = _FULL_FROM.fullmatch(ref)
        return None if named is None else in_history(root, named.group(1))
    found = _git(root, "rev-parse", "--verify", "--quiet", "origin/main^{commit}")
    if found.returncode != 0:
        raise PickFailed("origin/main can't be resolved: the checkout needs its history "
                         "(fetch-depth: 0)")
    return found.stdout.strip()


def workflows_changed(root: Path, base: str) -> bool:
    """True when ci.yml or queue.yml differs between `base` and the tip."""
    found = _git(root, "diff", "--quiet", base, "HEAD", "--", *WORKFLOWS)
    if found.returncode not in (0, 1):
        raise PickFailed(f"git diff {base} HEAD failed: {found.stderr.strip()}")
    return found.returncode == 1


def check_pick(root: Path, base: str) -> list[str]:
    """The packages `moxi-dev check --pick --with-dependents --base <base>` picks."""
    uv = shutil.which("uv")
    if uv is None:
        raise PickFailed("uv is not on PATH")
    argv = [uv, "run", "--locked", "--package", "moxi-dev", "moxi-dev", "check", "--pick",
            "--with-dependents", "--base", base]
    done = subprocess.run(argv, cwd=root, capture_output=True, text=True, check=False)
    sys.stderr.write(done.stderr)
    if done.returncode != 0:
        raise PickFailed(f"moxi-dev check --pick exited {done.returncode}")
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    try:
        packages = json.loads(lines[-1])["packages"]
    except (IndexError, ValueError, KeyError, TypeError) as exc:
        raise PickFailed(f"moxi-dev check --pick printed no packages: "
                         f"{done.stdout!r}") from exc
    if not (isinstance(packages, list) and all(isinstance(one, str) for one in packages)):
        raise PickFailed(f"moxi-dev check --pick printed no package list: {packages!r}")
    return packages


def decide(root: Path, ref: str) -> tuple[bool, str | None, list[str]]:
    """Whether a push of branch `ref` is whole, its base (None where it names none), and
    the packages it picks, in the workspace's order."""
    every = workspace(root)
    base = base_of(root, ref)
    if base is None or workflows_changed(root, base):
        return True, base, every
    picked = check_pick(root, base)
    unknown = [name for name in picked if name not in every]
    if unknown:
        raise PickFailed(f"the pick names packages outside the workspace: {unknown}")
    picked = [name for name in every if name in picked]
    return picked == every, base, picked


def main() -> int:
    root = Path.cwd()
    ref = os.environ.get("GITHUB_REF_NAME", "")
    output = os.environ.get("GITHUB_OUTPUT")
    if not ref or not output:
        print("pick: GITHUB_REF_NAME and GITHUB_OUTPUT must be set", file=sys.stderr)
        return 1
    try:
        whole, base, picked = decide(root, ref)
        unplaced = [name for name in picked if name not in placed()]
        if unplaced:
            raise PickFailed(f"no Windows and macOS job runs {unplaced}: add them to "
                             f"tools/ci/pick.py's groups")
    except PickFailed as exc:
        print(f"pick: {exc}", file=sys.stderr, flush=True)
        return 1
    how = "every package" if whole else f"the change since {base}"
    print(f"{ref}: checks {how}", flush=True)
    print(f"picked: {json.dumps(picked)}", flush=True)
    for pattern, listed in picked_for(picked).items():
        print(f"picked for {pattern}: {json.dumps(listed)}", flush=True)
    written = {"whole": "true" if whole else "false", "base": base or "",
               "scoped": json.dumps(scoped(picked))}
    written.update((name, json.dumps(found)) for name, found in rows(picked).items())
    with open(output, "a", encoding="utf-8") as out:
        for name, value in written.items():
            out.write(f"{name}={value}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
