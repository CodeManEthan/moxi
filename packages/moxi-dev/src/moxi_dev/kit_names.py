"""The test kit's names that moxi-dev's own commands use, in a module that imports no pytest.

The kit (`moxi_dev.testing`) is a pytest plugin and imports pytest. A command that
imported it would be a process with pytest loaded, which the core's units fence counts as
a test and refuses the real supervisor. So the variables the kit reads, which `moxi-dev
check`, `moxi-dev timed` and the pre-check set for the runs they start, the clear's
rule for which `MOXI_` names it keeps, where a run's durations journals lie, and how
`touches` globs match changed paths live here. The kit re-exports these names as
`moxi_dev.testing.<name>`. No module of moxi-dev but the kit imports pytest or the kit.

The sections each comment names ("Selection", "Timed tests", "The gauge", "Stacks", "The
idle gate") are those of the kit's module doc.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from moxi.files import LOCK_FD_ENV
from moxi.paths import HOME_ENV, REAL_PLACES_ENV
from moxi.proc import LIFELINE_ENV, RUN_TAG_ENV
from moxi.terminal import STARTED_BY_ENV

#: `all`: every tier but `live` runs (Selection).
TIERS_ENV = "MOXI_TEST_TIERS"
#: A file of the repository paths that changed, NUL-separated (Selection).
CHANGED_ENV = "MOXI_TEST_CHANGED"
#: `L<n>[,L<n>...]`: only the tests that carry one of these findings run.
FINDING_ENV = "MOXI_TEST_FINDING"
#: Where `durations.json` goes.
DURATIONS_ENV = "MOXI_TEST_DURATIONS"
#: `hold` or `only`: what a run does with the `timed` tests (Selection).
TIMED_ENV = "MOXI_TEST_TIMED"
#: A factor of at least 1 for every upper bound of a `timed` test (Timed tests).
TIMED_SLACK_ENV = "MOXI_TEST_TIMED_SLACK"
#: The name of the Job Object `moxi-dev timed` starts a pytest session inside on Windows,
#: whose CPU time the `systimes` gauge counts as the session's own (The gauge).
TIMED_JOB_ENV = "MOXI_TEST_TIMED_JOB"
#: The descriptor, open on the run lock, that a scheduled tick hands the `moxi-dev timed`
#: run it starts, which the run locks again in place of opening its own (`moxi_dev.timed`).
TIMED_LOCK_FD_ENV = "MOXI_TEST_TIMED_LOCK_FD"
#: On Windows, the token a scheduled tick writes on the run lock it holds for the whole
#: tick, which the run it starts finds there in place of locking (`moxi_dev.timed`).
TIMED_LOCK_TOKEN_ENV = "MOXI_TEST_TIMED_LOCK_TOKEN"
#: Tiers this run never puts back, comma-separated (Selection).
LEAVE_OUT_ENV = "MOXI_TEST_LEAVE_OUT"
#: `k/n`: keep every `n`th test the rest of the selection leaves, from the `k`th on, in
#: collected order (Selection).
PART_ENV = "MOXI_TEST_PART"
#: `k/n`: keep the tests whose stable node-id hash has residue `k - 1` modulo `n`.
SHARD_ENV = "MOXI_TEST_SHARD"
#: Every kit variable that chooses which collected tests a run keeps. Commands that
#: start suites clear these before setting their own selection.
SELECTION_ENV = (
    CHANGED_ENV,
    FINDING_ENV,
    LEAVE_OUT_ENV,
    PART_ENV,
    SHARD_ENV,
    TIERS_ENV,
    TIMED_ENV,
)
#: The directory each process of a run writes its stacks to (Stacks).
STACKS_ENV = "MOXI_TEST_STACKS"
#: When, in seconds since the epoch, the processes write them (Stacks).
STACKS_AT_ENV = "MOXI_TEST_STACKS_AT"
#: The pid of the process whose end ends the run (Stacks).
PARENT_PID_ENV = "MOXI_TEST_PARENT_PID"
#: `<line>@<deadline>`: how much other work, in CPUs, may run while a `timed` test
#: measures, and the run's last moment to wait for that, in Unix seconds (The idle gate).
IDLE_ENV = "MOXI_TEST_IDLE"

#: The shape of a finding's name, as `finding(...)` and `MOXI_TEST_FINDING` take it.
FINDING_NAME = re.compile(r"L[0-9]+")

#: The kit's own prefix, kept by the clear: its settings and seams, which `moxi-dev
#: check` and `moxi-dev timed` set for each run they start.
TEST_PREFIX_ENV = "MOXI_TEST_"
#: The Moxi names the clear keeps by name: the start mark, which the check sets in CI
#: too, the one home for every module's roots, and what the core sets for a child it
#: starts: the tag that names a run so its every process can be ended, the lifeline's
#: descriptor and the core lock's descriptor.
KEPT_MOXI_ENV = (STARTED_BY_ENV, HOME_ENV, RUN_TAG_ENV, LIFELINE_ENV, LOCK_FD_ENV,
                 REAL_PLACES_ENV)
#: The locators the clear keeps besides `MOXI_HOME`: a module's root, `MOXI_<NAME>_HOME`
#: (`MOXI_ANCHOR_HOME` among them), or its runtime directory.
KEPT_LOCATOR = re.compile(r"MOXI_[A-Z0-9_]+_(?:HOME|RUNTIME_DIR)")
#: The module-level name under which a pytest plugin declares, as a tuple, the variables
#: it reads that the command starting the run sets for it; the clear keeps them.
RUN_INPUT_ATTR = "RUN_INPUT_ENV"


def is_kept_moxi_name(name: str, *, fold: bool = False) -> bool:
    """Whether the run-level clear keeps the `MOXI_` name `name` whatever the run's
    plugins declare: a `MOXI_TEST_` name, `KEPT_MOXI_ENV` or a locator. With `fold` the
    name matches without case."""
    name = name.upper() if fold else name
    return (name.startswith(TEST_PREFIX_ENV) or name in KEPT_MOXI_ENV
            or KEPT_LOCATOR.fullmatch(name) is not None)


def durations_journal(path: Path, run: str | None = None) -> Path:
    """The incremental report beside a run's completed durations file; with `run`,
    that run's own report, otherwise the shared name a completed run leaves absent."""
    if run is None:
        return path.with_name(f"{path.stem}.partial.jsonl")
    return path.with_name(f"{path.stem}.partial.{run}.jsonl")


def durations_journals(path: Path) -> list[Path]:
    """Every incremental report beside a durations file, the shared name included."""
    found = sorted(path.parent.glob(f"{path.stem}.partial.*.jsonl"))
    shared = durations_journal(path)
    if shared.is_file() and shared not in found:
        found.append(shared)
    return found


@lru_cache(maxsize=256)
def _glob_regex(glob: str) -> re.Pattern[str]:
    out, i, n = [], 0, len(glob)
    while i < n:
        if glob.startswith("**/", i):
            out.append("(?:[^/]*/)*")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        elif glob[i] == "[" and (end := glob.find("]", i + 2)) != -1:
            body = glob[i + 1:end]
            if body.startswith("!"):
                body = "^" + body[1:]
            out.append("[" + body.replace("\\", "\\\\") + "]")
            i = end + 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("".join(out))


def touches_match(glob: str, path: str) -> bool:
    """Whether a repository path matches a `touches` glob, both relative to the
    repository's root with `/` between parts. `*` and `?` stay within one part, `[...]`
    is a set of characters, and `**` is any number of parts (`a/**` is everything
    under `a`). A glob that matches a directory the path is under matches the path."""
    glob = glob.strip().strip("/")
    if not glob:
        return False
    regex = _glob_regex(glob)
    parts = path.strip("/").split("/")
    return any(regex.fullmatch("/".join(parts[:end])) for end in range(len(parts), 0, -1))


__all__ = ["CHANGED_ENV", "DURATIONS_ENV", "FINDING_ENV", "FINDING_NAME", "IDLE_ENV",
           "KEPT_LOCATOR", "KEPT_MOXI_ENV", "LEAVE_OUT_ENV", "PARENT_PID_ENV",
           "PART_ENV", "RUN_INPUT_ATTR", "SELECTION_ENV", "SHARD_ENV", "STACKS_AT_ENV", "STACKS_ENV",
           "TEST_PREFIX_ENV", "TIERS_ENV", "TIMED_ENV", "TIMED_JOB_ENV",
           "TIMED_LOCK_FD_ENV", "TIMED_LOCK_TOKEN_ENV", "TIMED_SLACK_ENV",
           "durations_journal", "durations_journals", "is_kept_moxi_name",
           "touches_match"]
