"""Whether a Codex lets its agents open a shell with a terminal, asked of that Codex.

Codex's `features.unified_exec_tty` says whether an agent may open such a shell and type
into it. `terminal_shells` runs `codex features list` and reads that feature's row. It
never goes by the version: a Codex without the feature lists no such row.

The answer holds for what it was asked with: the program, the environment (`CODEX_HOME`
among it), the folder (a trusted project's own config counts there) and the `-c` flags. So
the caller gives all four. It starts no thread, reaches no model and writes nothing, and
it needs neither turns' Codex host nor the `codex` extra.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from moxi import proc as moxi_proc

#: The feature's table and name in a Codex config, and the dotted key of the two.
TABLE = "features"
FEATURE = "unified_exec_tty"
KEY = f"{TABLE}.{FEATURE}"
#: The flags that turn the feature off for one start of Codex.
OFF_FLAGS = ("-c", f"{KEY}=false")
ON_FLAGS = ("-c", f"{KEY}=true")
#: How long Codex may take to answer, in seconds.
ASK_S = 10.0
#: The most characters of Codex's own error kept as a reason.
REASON_CHARS = 300

#: The four states: the feature is listed and off, listed and on, not listed, or the list
#: couldn't be read.
OFF = "off"
ON = "on"
ABSENT = "absent"
UNKNOWN = "unknown"


@dataclass(frozen=True)
class Answer:
    """What a Codex said: `state` is `OFF`, `ON`, `ABSENT` or `UNKNOWN`, and `reason` is
    why for `UNKNOWN`, Codex's own words where it gave any; None for the rest."""

    state: str
    reason: str | None = None


def terminal_shells(program: str, *, env: Mapping[str, str] | None, cwd,
                    program_args: Sequence[str] = (), flags: Sequence[str] = (),
                    timeout_s: float = ASK_S) -> Answer:
    """Ask the Codex `program` whether its agents can open a terminal shell, with `env`
    (None: this process's), in the folder `cwd`, with `program_args` before `features
    list` and `flags` (`-c KEY=VALUE` words) after it, as the run in question has them.
    Never raises: a Codex that doesn't start, fails, hangs
    past `timeout_s` or prints no feature list answers `UNKNOWN`, never `ABSENT`."""
    from .codex_appserver import native_program

    try:
        ran = moxi_proc.run([native_program(program), *program_args,
                             "features", "list", *flags],
                            timeout_s=timeout_s, env=env, cwd=cwd, end_tree=True)
    except subprocess.TimeoutExpired:
        return Answer(UNKNOWN, f"codex features list gave no answer within {timeout_s:g} s")
    except Exception as exc:  # noqa: BLE001 - any failure is a Codex that wasn't asked
        return Answer(UNKNOWN, f"{os.path.basename(program)} did not start: "
                               f"{str(exc).strip() or type(exc).__name__}")
    if ran.returncode != 0:
        said = " ".join(ran.stderr.decode("utf-8", "replace").split())[:REASON_CHARS]
        return Answer(UNKNOWN, said or f"codex features list exited {ran.returncode}")
    return _read(ran.stdout.decode("utf-8", "replace"))


def _read(listed: str) -> Answer:
    """The answer in a feature list: one feature a line, its name first and whether it is
    on last."""
    rows = {words[0]: words[-1] for words in map(str.split, listed.splitlines())
            if len(words) >= 2 and words[-1] in ("true", "false")}
    if not rows:
        return Answer(UNKNOWN, "codex features list printed no feature list")
    value = rows.get(FEATURE)
    if value is None:
        if any(line.split()[:1] == [FEATURE] for line in listed.splitlines()):
            return Answer(UNKNOWN, f"codex features list gives {FEATURE} no true or false")
        return Answer(ABSENT)
    return Answer(OFF if value == "false" else ON)


def turned_on(config) -> bool:
    """Whether the config overrides `config` set the feature to true, as a `features`
    table or as the one dotted key."""
    if not isinstance(config, Mapping):
        return False
    table = config.get(TABLE)
    return config.get(KEY) is True or (isinstance(table, Mapping)
                                       and table.get(FEATURE) is True)


def why_unjudged(answer: Answer) -> tuple[str, str] | None:
    """Why terminal shells aren't known to be off, given `answer`, and what to do about it,
    each a clause with no full stop; None when the answer is `OFF`."""
    if answer.state == OFF:
        return None
    if answer.state == ABSENT:
        return "this Codex can't turn terminal shells off", "update Codex"
    if answer.state == ON:
        return (f"something stronger than turns' setting keeps {KEY} on",
                f"take {KEY} out of the config that sets it")
    return (f"Codex couldn't be asked whether terminal shells are off ({answer.reason})",
            "fix what Codex says")


__all__ = ["ABSENT", "ASK_S", "Answer", "FEATURE", "KEY", "OFF", "OFF_FLAGS", "ON", "ON_FLAGS", "TABLE",
           "UNKNOWN", "terminal_shells", "turned_on", "why_unjudged"]
