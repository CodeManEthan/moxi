"""The rounds the page's tests read, seeded through rounds' own write path, and what the
browser tests share: seeding under a test shell's home, a short wait, and the time check
a page's text passes once the whole record pointers it draws are taken out.

In the project `kestrel`:

- `billing-export` on the `staged` flow (a step of the user's own): stages B1 to B6, so
  its other stages fold; a question with options and a huge one, a ruling,
  B1 commissioned with its check failed, CI red, a verdict sent back with an open finding,
  a major decision that forecloses and a job for the operator; B2 commissioned and dropped.
- `ledger`, fresh: no stage in its plan.
- `archive`, closed.
- `broken`, whose log can't be read.
- a question for the project itself.

In the project `osprey`, whose root is a git repo and which declares a check:

- `nest` on the built-in `small` flow, which builds one stage in a repo: B1, commissioned
  and `building` in git (its branch holds a commit of its own), its check failed at the
  branch's tip.

A test shell keeps its files under a home of its own, and its page servers read rounds
from there; `under(shell)` points this process at that home while a test seeds it, so
nothing is written outside it.
"""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import textwrap
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import design_kit
from moxi_dev.testing import assert_no_raw_times

from moxi_rounds import (
    asking, freezing, heard, log, opening, paths, pointers, ruling, verdicts,
)

BUSY = "kestrel/billing-export"
FRESH = "kestrel/ledger"
SHUT = "kestrel/archive"
BROKEN = "kestrel/broken"
SMALL = "osprey/nest"
PTR = "comms:1234567"
BASE, TIP = "0" * 40, "1" * 40

FLOWS = """\
[flows.staged]
steps = [ { step = "design", by = "lead" },
          { step = "verify-design", by = "checker" },
          { step = "build", by = "builder" },
          { step = "staging", does = "command", before = "finish", by = "builder", argv = ["true"] },
          { step = "verify-build", by = "checker" },
          { step = "finish", by = "builder" },
          { step = "retro", by = "worker" } ]
"""

#: Rounds' config: the flows above, and the check `osprey` declares.
CONFIG = FLOWS + """
[projects.osprey]
check = { command = "false" }
"""


def append(round_dir: Path, event_type: str, **fields: Any) -> None:
    log.append(log.round_log(round_dir), event_type, fields, by="lead")


def design(round_dir: Path, name: str, entries: str) -> None:
    (round_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
        f"# A design\n\nQ1 is asked here: which name does the export keep?\n\n"
        f"```toml rounds\n{entries}\n```\n")), encoding="utf-8")
    freezing.freeze(name, by="lead")
    report = round_dir / "report-1.md"
    report.write_text('# Report\n\n```toml rounds\nverdict = "publishable"\npass = "full"\n'
                      'by = "checker"\nmodel = "m"\nkind = "design"\ndesign = 1\n'
                      'exists = "searched"\n```\n',
                      encoding="utf-8")
    verdicts.record(name, report, by="checker")


def stage(id_: str, repo: str = "kestrel") -> str:
    return (f'[[stage]]\nid = "{id_}"\nrepo = "{repo}"\nbranch = "branch-{id_.lower()}"\n'
            'done_when = "tests"\nafter = []\n')


def add_project(key: str, notes_root: Path) -> Path:
    """Add the project `key` to the projects list, its root a new folder under the home,
    its notes under `notes_root`; returns its root."""
    from moxi import cli

    root = Path.home() / "roots" / key
    root.mkdir(parents=True, exist_ok=True)
    notes_root.mkdir(parents=True, exist_ok=True)
    assert cli.main(["projects", "add", key, "--root", str(root)]) == 0
    assert cli.main(["projects", "set", key, "--notes-root", str(notes_root)]) == 0
    return root


def git(root: Path, *args: str) -> str:
    """Run git in `root` with no config of the user's, and give what it printed."""
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(root.parent),
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_AUTHOR_NAME": "coder", "GIT_AUTHOR_EMAIL": "coder@example.test",
           "GIT_COMMITTER_NAME": "coder", "GIT_COMMITTER_EMAIL": "coder@example.test"}
    done = subprocess.run(["git", "-C", str(root), *args], env=env, capture_output=True,
                          text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr}"
    return done.stdout.strip()


def commit(root: Path, name: str) -> str:
    """Write the file `name` in `root`, commit it, and give the commit."""
    (root / name).write_text(name + "\n", encoding="utf-8")
    git(root, "add", "--", name)
    git(root, "commit", "-q", "-m", f"add {name}")
    return git(root, "rev-parse", "HEAD")


def write_config(text: str) -> Path:
    """Write `text`, dedented, as rounds' config file."""
    config_file = paths.LAYOUT.config_file()
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config_file.write_text(textwrap.dedent(text), encoding="utf-8")
    return config_file


def rule_from_message(target: str, said: str, **settings):
    """Record a ruling whose words `said` rounds copies from its comms message (`PTR`),
    with comms answered here: a module's shell is seeded before a test's own stand-in for
    comms is there."""
    words = SimpleNamespace(
        found=True, senders=("relay-app",), author="relay-app", tier="standing",
        attribution="verified", timestamp="2026-01-02T03:04:05Z", said=(said,), asked=None,
        why=None)
    comms = SimpleNamespace(operator_words=lambda message_id: words,
                            DaemonOffline=ConnectionError, DaemonError=RuntimeError)
    with mock.patch.object(heard, "comms_api", lambda: (comms, "")):
        return ruling.rule(target, record=PTR, **settings)


def seed(notes_root: Path) -> Path:
    """Write the rounds above under `notes_root`, the project's config and its rounds'
    config included; returns the rounds folder."""
    add_project("kestrel", notes_root)
    write_config(CONFIG)
    rounds_dir = notes_root / "rounds"
    opening.open_round(BUSY, description="billing export", by="planner", flow="staged")
    for name in (FRESH, SHUT, BROKEN):
        opening.open_round(name, description="a placeholder round", by="planner")
    busy = rounds_dir / "billing-export"
    design(busy, BUSY, "\n".join(stage(f"B{n}") for n in range(1, 7)))
    asking.ask(BUSY, "Which name does the export keep?", by="scout",
               origin="file:design.md#which-name",
               options=("old=the old name", "new=the new name"))
    asking.ask(BUSY, "Why? " * 900, by="scout", origin=PTR)
    asking.ask("kestrel", "Which repo keeps the ledgers?", by="scout", origin=PTR)
    rule_from_message(BUSY, "the operator's words", text="Exports keep a header row.",
                      by="lead", at="2026-01-02T00:00:00Z")
    for one in ("B1", "B2"):
        append(busy, "build.commissioned", stage=one, repo="kestrel",
               branch=f"branch-{one.lower()}", base=BASE, target="main",
               builder="builder-1", build="0123456789abcdef", worktree="/w/" + one)
    append(busy, "build.dropped", stage="B2")
    append(busy, "check.ran", stage="B1", step="check", commit=TIP, argv=["false"],
           exit_code=1, duration_s=2.5, output="/scratch/check-1.log")
    append(busy, "ci.read", stage="B1", commit=TIP, reading="red", workflows=[
        {"path": ".github/workflows/ci.yml", "reading": "red", "url": "https://ci/1",
         "jobs": [{"name": "linux", "reading": "red", "url": "https://ci/1/1"},
                  {"name": "macos", "reading": "green", "url": "https://ci/1/2"}]}])
    append(busy, "verdict.recorded", kind="build", verdict="fold-first", stage="B1",
           head=TIP, by="checker", model="m", report="report-2.md",
           findings=[{"id": "F1", "severity": "major", "state": "open",
                     "text": "The header is lost."}],
           decisions=[{"id": "M1", "text": "Exports drop the old format.",
                       "weight": "major", "forecloses": True}],
           waits=[{"id": "W1", "text": "Say whether the old format may go."}])
    append(rounds_dir / "archive", "round.closed")
    with log.round_log(rounds_dir / "broken").open("ab") as fh:
        fh.write(b"not an event\n")
    seed_small(notes_root.parent / "osprey-notes")
    return rounds_dir


def seed_small(notes_root: Path) -> str:
    """Write `osprey`'s round under `notes_root`, its root a git repo; returns the tip
    of B1's branch, where its check failed."""
    root = add_project("osprey", notes_root)
    git(root, "init", "-q", "-b", "main")
    base = commit(root, "README")
    git(root, "switch", "-q", "-c", "branch-b1")
    tip = commit(root, "work")
    git(root, "switch", "-q", "main")
    opening.open_round(SMALL, description="a nest on the small flow", by="planner",
                       flow="small")
    nest = notes_root / "rounds" / "nest"
    (nest / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
        "# A design\n\n```toml rounds\n"
        + stage("B1", "osprey") + "```\n")),
        encoding="utf-8")
    freezing.freeze(SMALL, by="lead")
    append(nest, "build.commissioned", stage="B1", repo="osprey", branch="branch-b1",
           base=base, target="main", builder="builder-2", build="fedcba9876543210",
           worktree="/w/nest-B1")
    append(nest, "check.ran", stage="B1", step="check", commit=tip, argv=["false"],
           exit_code=1, duration_s=1.5, output="/scratch/check-2.log")
    return tip


def seed_ruled_round(rounds_dir: Path) -> str:
    """Make `kestrel/tally`, on the flow rounds opens with, whose B1 finished with two
    major decisions declared: B1.M1, put to the operator, and B1.M2, rejected, so the
    fix it owes waits on the lead. Returns the round's name."""
    name = "kestrel/tally"
    opening.open_round(name, description="a tally", by="planner")
    tally = rounds_dir / "tally"
    design(tally, name, stage("B1"))
    append(tally, "build.commissioned", stage="B1", repo="kestrel", branch="branch-b1",
           base=BASE, target="main", builder="builder-1", build="00112233445566ff",
           worktree="/w/tally-B1")
    append(tally, "verdict.recorded", kind="build", verdict="publishable", stage="B1",
           head=TIP, by="checker", model="m", report="report-3.md",
           decisions=[{"id": "M1", "text": "Tallies round down.", "weight": "major",
                       "forecloses": False},
                      {"id": "M2", "text": "Tallies keep cents.", "weight": "major",
                       "forecloses": False}])
    append(tally, "finish.done", stage="B1", tip=TIP)
    rule_from_message(name, "the operator's words", item="B1.M2=reject", by="lead")
    return name


def seed_older_ended_round(rounds_dir: Path) -> str:
    """Make an ended round with a ruling older than the ten-build recent strip."""
    name = "kestrel/older"
    opening.open_round(name, description="an older ended round", by="planner")
    rule_from_message(name, "the operator's older words",
                      text="Older rulings stay correctable.", by="lead")
    append(rounds_dir / "older", "round.closed")
    old_log = log.round_log(rounds_dir / "older")
    os.utime(old_log, (946684800, 946684800))

    for number in range(10):
        slug = f"newer-{number}"
        newer = f"kestrel/{slug}"
        opening.open_round(newer, description="a newer ended round", by="planner")
        append(rounds_dir / slug, "build.commissioned", stage="B1", repo="kestrel",
               branch=f"newer-{number}-b1", base=BASE, target="main", builder="builder-1",
               build=f"{number:016x}", worktree=f"/w/newer-{number}")
        append(rounds_dir / slug, "finish.done", stage="B1", tip=TIP)
        append(rounds_dir / slug, "round.closed")
    return name


#: A Moxi locator variable the test kit sets for this process; the shell sets its own.
_LOCATOR = re.compile(r"MOXI_(?:HOME|[A-Z0-9_]+_(?:HOME|RUNTIME_DIR))")


@contextlib.contextmanager
def under(shell: Any) -> Iterator[None]:
    """Point this process at `shell`'s home while the block runs: its `HOME`, XDG homes
    and Moxi home, and no locator variable of the test kit's own. Restores them after."""
    kept = dict(os.environ)
    try:
        for key in [key for key in os.environ if _LOCATOR.fullmatch(key)
                    and key != "MOXI_ANCHOR_HOME"]:
            del os.environ[key]
        for key, value in shell.env.items():
            if key in ("HOME", "USERPROFILE") or key.startswith("XDG_") or _LOCATOR.fullmatch(key):
                os.environ[key] = value
        yield
    finally:
        os.environ.clear()
        os.environ.update(kept)


def shell_home(shell: Any) -> Path:
    return Path(shell.env["HOME"])


def wait_for(check: Callable[[], Any], timeout: float, *, what: str,
             interval: float = 0.05) -> Any:
    """Call `check` until it gives a true value, and return that; fail after `timeout`
    seconds saying `what` did not happen."""
    deadline = time.monotonic() + timeout
    while True:
        value = check()
        if value:
            return value
        if time.monotonic() >= deadline:
            raise AssertionError(f"{what} did not happen in {timeout:g}s")
        time.sleep(interval)


#: A record pointer that carries a UTC time, as a page draws one whole: a page act's,
#: `page:<page>/<act>@<time>`, or a moment in a session, `<hex>@<time>` (`pointers.py`).
#: It is a token of its own, with no letter, digit or pointer character against it.
_TIMED_POINTER = re.compile(
    r"(?<![\w:/@-])(?:page:[a-z][a-z0-9-]*/[A-Za-z0-9_-]{8,64}|[0-9A-Fa-f]{8,})"
    r"@[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2})?Z(?![\w@-])")


def without_pointers(text: str) -> str:
    """`text` with each whole record pointer that carries a time taken out: one that
    `pointers.shape` takes as a page act's or a session moment's. Nothing else changes."""
    def taken(found: re.Match) -> str:
        whole = found.group(0)
        return "" if pointers.shape(whole) in (pointers.PAGE, pointers.SESSION) else whole

    return _TIMED_POINTER.sub(taken, text)


def check_times(arrangement: Any, target: Any) -> None:
    """The time check (`assert_no_raw_times`, which refuses what ui's `ui_times.check`
    refuses) on the text of `target`, a page or a locator, under `arrangement`, a
    `ui_times` arrangement, once the whole record pointers it draws are taken out
    (`without_pointers`): a pointer keeps its UTC stamp whole, and any other raw time
    still fails. moxi-ui is reached only through its fixtures, so its check isn't
    imported."""
    assert_no_raw_times(without_pointers(arrangement.text(target)), arrangement.clock)
