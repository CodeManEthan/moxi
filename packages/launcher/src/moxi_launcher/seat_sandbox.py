"""The launch checks of a sandboxed memory snapshot seat on Claude Code.

A seat whose launch sets `memory_snapshot_sandboxed` runs its shell calls in Claude Code's
own command sandbox. Once memory has made the seat's run (`make_snapshot_run(...,
sandboxed=True)`) and before the seat starts, `check` makes the seat folder's own
`.claude`, writes the sandbox block into the launch's settings run file, and runs three
checks, each of which refuses the launch (`SandboxRefused`) when it fails:

1. The version: the binary the seat starts with prints `X.Y.Z` to `--version`, at least
   the harness table's minimum; it is noted in the run's sandbox record.
2. The settings loaded: every settings source Claude Code loads for the seat reads, and
   none widens what the sandbox lets the seat reach; the probe turn's `-p` report of
   settings that did not load or were skipped is empty.
3. The probe turn: one headless turn with the seat's binary, settings, model, added
   folders, environment and working folder runs `moxi memory snapshot probe` once. Its
   line in the run's `state/sandbox-signs.jsonl`, read from outside the sandbox, must be
   this probe's, show the canary refused, and the run's `state/` written and read back,
   while the canary is there and holds its token. A line that says the probe couldn't
   tell the seat's clone refuses, quoting its sentence.

A fork child or a nested launch of a sandboxed seat has its own run and runs all three
again. The launch reads the probe's line, never the model's reply.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from . import listeners
from . import signin as signin_mod
from .compose import claude_sandbox, common

HARNESS = "claude"
#: What the probe turn is told to run, and the one Bash call it may make.
PROBE_COMMAND = "moxi memory snapshot probe"
PROBE_PROMPT = (f"Run this shell command once with your Bash tool, exactly as written, "
                f"then stop: {PROBE_COMMAND}")
#: How long the probe turn may take, its line written, in seconds.
PROBE_WAIT_S = 120.0
#: How long `--version` may take, in seconds.
VERSION_WAIT_S = 30.0
#: The variable that turns Claude Code's updates off, manual `claude update` included.
UPDATES_ENV = "DISABLE_UPDATES"  # memory_seat.UPDATES_ENV stamps it into the seat
#: Words that head the `-p` report of settings that didn't load or were skipped.
REPORT_WORDS = ("did not load", "were skipped")
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")
SIGNS = Path("state") / "sandbox-signs.jsonl"
MODEL_FLAG = "--model"
ADD_DIR_FLAG = "--add-dir"

_run: Callable[..., subprocess.CompletedProcess] = subprocess.run


def seat_env(env: Mapping[str, str]) -> dict[str, str]:
    """The environment a sandboxed seat starts in: `env` with Claude Code's updates off,
    so the version the launch read is the one the seat runs."""
    return {**env, UPDATES_ENV: "1"}


def check(api: Any, run_dir: str, *, seat_dir: str, settings: Any,
          argv: Sequence[str], env: Mapping[str, str]) -> str:
    """Run a sandboxed seat's launch checks for its run `run_dir`, the seat working in
    `seat_dir`, with the launch's settings run file `settings` (a `SettingsFile`), its
    harness `argv` and its child's environment `env`. Returns the version read; raises
    `common.SandboxRefused` naming what failed."""
    if settings is None:
        raise _refused("the launch passes Claude Code no settings run file, so the "
                       "sandbox block has nowhere to go")
    own_dir = claude_sandbox.settings_dir_of(seat_dir)
    os.makedirs(own_dir, mode=0o700, exist_ok=True)
    try:
        rules = api.sandbox_rules(run_dir)
    except api.SnapshotRefused as exc:
        raise _refused(f"memory's sandbox rules for the run don't read: {exc.what}") from None
    try:
        given = json.loads(settings.text)
    except ValueError as exc:
        raise _refused(f"the launch's settings run file is not JSON ({exc})") from None
    home = env.get("HOME") or os.path.expanduser("~")
    harness_home = _harness_home(env)
    sources = claude_sandbox.read_sources(seat_dir=seat_dir,
                                          settings_dirs=rules.settings_dirs,
                                          home_dir=harness_home, given=given)
    problems = claude_sandbox.refusals(sources, rules, home=home, seat_dir=seat_dir,
                                       add_dirs=values_of(argv, ADD_DIR_FLAG))
    if problems:
        raise _refused("a setting would widen what the seat's sandbox reaches: "
                       + "; ".join(problems))
    ours = claude_sandbox.sandbox_settings(rules, settings_dirs=[own_dir])
    text = json.dumps(claude_sandbox.merged(given, ours), indent=2, sort_keys=True) + "\n"
    common.write_settings(common.SettingsFile(settings.path, text))

    binary = _binary(env)
    version = read_version(binary, env)
    api.record_sandbox_launch(run_dir, harness=HARNESS, version=version)
    probe(binary, run_dir, canary=rules.canary, seat_dir=seat_dir,
          settings_path=settings.path, argv=argv, env=env)
    return version


def _harness_home(env: Mapping[str, str]) -> str | None:
    from moxi import harnesses

    try:
        return str(harnesses.own_dir(HARNESS, env))
    except LookupError:
        return None


def _binary(env: Mapping[str, str]) -> str:
    from . import targets

    found = targets.locate(signin_mod.program(HARNESS), env).path
    if found is None:
        raise _refused(f"{signin_mod.program(HARNESS)} is not on the launch's PATH, so its "
                       "version can't be read")
    return found


def read_version(binary: str, env: Mapping[str, str]) -> str:
    """The `X.Y.Z` `binary --version` prints, checked against the minimum."""
    minimum = common.sandbox_of(HARNESS).minimum
    try:
        done = _run([binary, "--version"], env=dict(env), capture_output=True, text=True,
                    timeout=VERSION_WAIT_S, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise _refused(f"{binary} --version did not answer ({exc})") from None
    found = VERSION.search(done.stdout or "")
    if found is None:
        said = (done.stdout or done.stderr or "").strip()[:200]
        raise _refused(f"{binary} --version printed no version Claude Code's sandbox "
                       f"checks can read ({said!r})")
    if _tuple(found.group(0)) < _tuple(minimum):
        raise _refused(f"Claude Code {found.group(0)} is older than {minimum}, the first "
                       "that stops when a sandbox setting fails to load",
                       fix=f"update Claude Code to {minimum} or later, or launch with "
                           "memory_snapshot_sandboxed off")
    return found.group(0)


def _tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def probe_argv(binary: str, *, settings_path: str, argv: Sequence[str]) -> list[str]:
    """The probe turn's command: the seat's binary, settings, model and added folders, in
    print mode, with only the probe's Bash call allowed and no MCP server."""
    out = [binary, "-p", PROBE_PROMPT, "--settings", settings_path,
           "--allowedTools", f"Bash({PROBE_COMMAND})", "--strict-mcp-config"]
    model = values_of(argv, MODEL_FLAG)
    if model:
        out += [MODEL_FLAG, model[-1]]
    for added in values_of(argv, ADD_DIR_FLAG):
        out += [ADD_DIR_FLAG, added]
    return out


def probe_env(env: Mapping[str, str]) -> dict[str, str]:
    """The probe turn's environment: the seat's, without the launcher's request stamp, so
    the probe's session never claims the launch's row."""
    out = seat_env(env)
    out.pop(listeners.REQUEST_ENV, None)
    return out


def probe(binary: str, run_dir: str, *, canary: str, seat_dir: str, settings_path: str,
          argv: Sequence[str], env: Mapping[str, str]) -> dict[str, Any]:
    """Run the probe turn and judge its line; returns the line."""
    started = time.time()
    command = probe_argv(binary, settings_path=settings_path, argv=argv)
    try:
        done = _run(command, env=probe_env(env), cwd=seat_dir, capture_output=True,
                    text=True, timeout=PROBE_WAIT_S, stdin=subprocess.DEVNULL, check=False)
        stderr, said = done.stderr or "", (done.stdout or "") + (done.stderr or "")
    except subprocess.TimeoutExpired as exc:
        stderr = _text(exc.stderr)
        said = _text(exc.stdout) + stderr
    except OSError as exc:
        raise _refused(f"the probe turn could not start ({exc})") from None
    report = report_lines(stderr)
    if report:
        raise _refused("Claude Code's settings report names settings that did not load: "
                       + " | ".join(report))
    line = probe_line(run_dir, since=started)
    if line is None:
        tail = " ".join(said.split())[-300:]
        raise _refused(f"the probe turn wrote no line to the run's {SIGNS} within "
                       f"{PROBE_WAIT_S:g} s" + (f" (Claude Code said: {tail})" if tail else ""))
    failed = judged(line, canary)
    if failed:
        raise _refused("the probe found the sandbox open: " + "; ".join(failed))
    return line


def _text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value or ""


def report_lines(stderr: str) -> list[str]:
    """The lines of a `-p` run's stderr under a heading of settings that did not load or
    were skipped, the headings among them."""
    out: list[str] = []
    within = False
    for raw in stderr.splitlines():
        line = raw.rstrip()
        if any(word in line.lower() for word in REPORT_WORDS):
            within = True
            out.append(line.strip())
        elif within and line.strip():
            if not raw[:1].isspace() and not line.lstrip().startswith(("-", "*", "•")):
                within = False
                continue
            out.append(line.strip())
        elif within:
            within = False
    return out


def probe_line(run_dir: str, *, since: float) -> dict[str, Any] | None:
    """The last `launch` line in the run's signs file that is this run's and no older than
    `since`, read from outside the sandbox."""
    run = Path(run_dir)
    try:
        text = (run / SIGNS).read_text(encoding="utf-8")
    except OSError:
        return None
    found = None
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if (isinstance(line, dict) and line.get("kind") == "launch"
                and line.get("launch") == run.name
                and isinstance(line.get("at"), (int, float)) and line["at"] >= since):
            found = line
    return found


def judged(line: Mapping[str, Any], canary: str) -> list[str]:
    """Each part of a probe's `line` that failed, as a phrase. A refused canary counts
    only when the canary is there and holds its token, seen from outside. A line in which
    the probe says it couldn't tell the seat's clone (`refused`) fails on that alone,
    quoting its sentence."""
    refused = line.get("refused")
    if refused:
        return [f"the probe refused: {refused}"]
    out = []
    if line.get("canary") != "refused":
        out.append("the canary was read")
    elif not _holds_token(canary):
        out.append(f"the canary {canary} is missing or empty, so its refusal proves nothing")
    if not line.get("run_written"):
        out.append("the run's state/ could not be written")
    elif not line.get("run_read"):
        out.append("the run's state/ could not be read back")
    return out


def _holds_token(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            return bool(fh.read(4096).strip())
    except OSError:
        return False


def values_of(argv: Sequence[str], flag: str) -> list[str]:
    """The values `argv` gives `flag`: `flag=value`, and every token after a bare `flag`
    up to the next one that starts with `-`."""
    out: list[str] = []
    taking = False
    for token in argv:
        if token.startswith(flag + "="):
            out.append(token[len(flag) + 1:])
            taking = False
        elif token == flag:
            taking = True
        elif taking and not token.startswith("-"):
            out.append(token)
            taking = flag == ADD_DIR_FLAG
        else:
            taking = False
    return out


def _refused(problem: str, *, fix: str = "launch with memory_snapshot_sandboxed off, or "
                                         "fix what it names") -> common.SandboxRefused:
    return common.SandboxRefused("memory_snapshot_sandboxed", problem, fix)
