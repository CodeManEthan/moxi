"""The trigger gate around its judge: the facts it reads, the starts it finds in a shell
command, and the records it keeps. `moxi_cloud.triggers` judges; this reads and writes.

**The facts** (`facts(env)`) come from cloud's settings at each judged call: the two
switches, the data repos (the module key `loadout_repo`, and each `repos` row's
`loadout_repo`, `memory_repo` and `sessions_repo`), the loadout repos the setup half accepts (the module
key's first), and the environments it accepts: `environment` and each row's, those that
are `env_` ids, and none (the check off) while `environment` is not one. The stage reader
is rounds' `stage_build`, through `moxi.modules.load("rounds", interface=5)`; without
rounds there is none, and the judge refuses every build.

**The records**, under cloud's state folder, in `triggers/`:

- `admitted.jsonl`, one line per admitted build: `at`, `via` (`trigger`, `shell` or
  `start`), `session`, `trigger` (the trigger's name or id, where it has one),
  `brief_hash`, `round`, `stage`, `flow`, `state`, `repo`, `github`, `lead` and `repos`;
- `refusals.jsonl`, one line per refusal: `at`, `via`, `session`, `trigger` and
  `reasons`;
- `round_on.json`, `{"since": <time>}`, written once, at the first judged call or start
  that finds the round half on: when the gate first held builds to rounds.

A record that can't be written is logged and the verdict stands.

**A shell command's starts** (`shell_starts`): the command is read with turns'
`read_shell` in the dialect the guard gives (`sh`, or `powershell` for a PowerShell
call), and each shell script a command hands a shell (`bash -c`, `powershell -Command`,
up to `SCRIPT_DEPTH` deep) is read in that shell's dialect. A command whose command
word's last part is `claude` (`.exe`, `.cmd` or `.ps1` dropped, any case) with a
`--cloud` word starts a cloud session. Its task is where claude's CLI takes the cloud
session's description: `--cloud`'s own argument, the value of `--cloud=<task>` or the
word right after `--cloud` when that word is no option. When `--cloud` has no argument
of its own, the task is the one word after the command word that is no option; with none
there is no task, and with more than one the start is refused, asking for the task right
after `--cloud`, since an option's value can't be told from the task there. A task word
that holds a substitution, a `$` the shell expands or bash's `$'...'` can't be read, and
neither can text with an unclosed quote; either is refused, asking for the task as
literal text. Only the task word counts: a variable or substitution elsewhere in the
command (a redirect's target, an environment prefix, another option's value) leaves the
task readable. The session's repo is the repo of the folder the call runs in.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from moxi import github

from . import triggers
from .settings import MODULE

log = logging.getLogger(__name__)

#: The folder under cloud's state folder that holds the gate's records, and its files.
DIR = "triggers"
ADMITTED = "admitted.jsonl"
REFUSALS = "refusals.jsonl"
ROUND_ON = "round_on.json"
#: How deep the shell reader follows a script a command hands a shell.
SCRIPT_DEPTH = 4
#: The command word a cloud start runs, and its flag.
CLAUDE = "claude"
CLOUD_FLAG = "--cloud"
#: The endings a command word naming claude may carry on Windows.
_SUFFIXES = (".cmd", ".exe", ".ps1")
#: The marks of turns' shell reader that make a task word's text differ from what the
#: shell passes: a `$` it expands, and bash's `$'...'`, whose escapes it keeps as written.
_VALUE_MARKS = frozenset({"ansi-c", "dollar"})
#: The marks of turns' shell reader that can only stand after a word has ended.
_WORD_ENDS = frozenset({"heredoc", "operator", "redirect"})
#: The rounds interface that offers `stage_build`.
ROUNDS_INTERFACE = 5
#: Where a judged call came from, as the records name it.
VIA_TRIGGER = "trigger"
VIA_SHELL = "shell"
VIA_START = "start"


# -- the facts -----------------------------------------------------------------------

def facts(env: Mapping[str, str] | None = None) -> triggers.Facts:
    """The judge's facts now (see the module's docs). Raises `moxi.config.ConfigError`
    when cloud's settings or its repos table don't read."""
    from . import repos, settings

    cloud = settings.read(env)
    rows = [row for row in repos.rows(env) if row.problem is None]
    loadouts, data = _repo_sets(cloud, rows)
    environments: tuple[str, ...] = ()
    if cloud.environment.startswith(triggers.ENV_ID_PREFIX):
        environments = tuple(dict.fromkeys(
            [cloud.environment] + [row.environment for row in rows
                                   if row.environment.startswith(triggers.ENV_ID_PREFIX)]))
    read_stage, why = (None, "")
    if cloud.triggers_round:
        read_stage, why = stage_reader()
    return triggers.Facts(round_on=cloud.triggers_round, setup_on=cloud.triggers_setup,
                          data_repos=data,
                          loadout_repos=tuple(dict.fromkeys(loadouts)),
                          environments=environments, read_stage=read_stage,
                          rounds_why=why or "rounds is not installed")


def data_repos(env: Mapping[str, str] | None = None) -> frozenset[str]:
    """The data repos now, each `owner/name`, as the facts hold them. Raises
    `moxi.config.ConfigError` when cloud's settings or its repos table don't read."""
    from . import repos, settings

    rows = [row for row in repos.rows(env) if row.problem is None]
    return _repo_sets(settings.read(env), rows)[1]


def _repo_sets(cloud, rows) -> tuple[list[str], frozenset[str]]:
    """The loadout repos, the module key's first, and the data repos, from cloud's
    settings and its readable repos rows."""
    loadouts = [cloud.loadout_repo] if cloud.loadout_repo else []
    loadouts += [row.loadout_repo for row in rows if row.loadout_repo]
    return loadouts, frozenset(set(loadouts) | {repo for row in rows
                                                for repo in (row.memory_repo,
                                                             row.sessions_repo) if repo})


def stage_reader() -> tuple[triggers.StageReader | None, str]:
    """rounds' `stage_build`, or None and why it can't be had."""
    from moxi import modules

    if not modules.available("rounds"):
        return None, "rounds is not installed"
    found = modules.load("rounds", interface=ROUNDS_INTERFACE)
    if not found.ok or found.api is None:
        return None, f"rounds can't be loaded at interface {ROUNDS_INTERFACE}: {found.reason}"
    return found.api.stage_build, ""


# -- judging -------------------------------------------------------------------------

def judge_trigger(action: object, body: object, *, session: str | None = None,
                  env: Mapping[str, str] | None = None) -> str | None:
    """Judge a `RemoteTrigger` call and record what was decided: the refusal's text, or
    None to let it run."""
    found = facts(env)
    if found.round_on:
        mark_round_on(env)
    verdict = triggers.judge_call(action, body, found)
    name = body.get("name") if isinstance(body, Mapping) else None
    return record(verdict, via=VIA_TRIGGER, session=session,
                  trigger=name if isinstance(name, str) else None, env=env)


def judge_shell(command: str, cwd: str | None, *, dialect: str = "sh",
                session: str | None = None,
                env: Mapping[str, str] | None = None) -> str | None:
    """Judge each cloud start a shell command, read in `dialect`, makes, and record
    what was decided: the first refusal's text, or None to let it run."""
    starts = shell_starts(command, dialect=dialect)
    if not starts:
        return None
    found = facts(env)
    if not found.round_on:
        return None
    mark_round_on(env)
    repos = cwd_repos(cwd)
    for start in starts:
        if start.unreadable:
            verdict = triggers.Verdict(triggers.REFUSED, (start.unreadable,))
        else:
            verdict = triggers.judge_start(start.task, repos, found)
        said = record(verdict, via=VIA_SHELL, session=session, trigger=None, env=env)
        if said is not None:
            return said
    return None


def judge_start(task: str, repos: tuple[str, ...], *,
                env: Mapping[str, str] | None = None) -> str | None:
    """Judge `moxi cloud start`'s own task with the repos it attaches, and record what
    was decided: the refusal's text, or None. Passes with the round half off."""
    found = facts(env)
    if not found.round_on:
        return None
    mark_round_on(env)
    return record(triggers.judge_start(task, repos, found), via=VIA_START,
                  session=None, trigger=None, env=env)


# -- the shell -----------------------------------------------------------------------

@dataclass(frozen=True)
class Start:
    """A cloud start a shell command makes: its task (None for none), or why the task
    can't be read."""

    task: str | None
    unreadable: str | None = None


def _unreadable_task() -> str:
    return ("this command starts a cloud session with claude --cloud, and the guard can't "
            "read its task from the text (a variable, a substitution or an unclosed "
            "quote); give the task as literal text in quotes.")


def _unplaced_task() -> str:
    return ("this command starts a cloud session with claude --cloud and gives --cloud no "
            "task of its own, and the guard can't tell its task from an option's value "
            "among the other words; give the task right after --cloud: "
            "claude --cloud '<task>' [options].")


def shell_starts(command: str, *, dialect: str = "sh", depth: int = 0) -> list[Start]:
    """Each cloud start `command` makes (see the module's docs). Needs turns."""
    shell = turns_api()
    text = shell.read_shell(command, dialect=dialect)
    out: list[Start] = []
    for one in text.commands:
        k = shell.command_word_index(one, dialect=dialect)
        if k is None or not _is_claude(one.words[k].text):
            continue
        rest = one.words[k + 1:]
        flag = next((j for j, w in enumerate(rest)
                     if w.text == CLOUD_FLAG or w.text.startswith(CLOUD_FLAG + "=")), None)
        if flag is None:
            continue
        out.append(_start(rest, flag, text, len(command)))
    if any(mark.kind == "unclosed" for mark in text.marks) and CLAUDE in command.lower():
        out.append(Start(None, _unreadable_task()))
    if depth < SCRIPT_DEPTH:
        for script in shell.shell_scripts(text, dialect=dialect):
            out += shell_starts(script.text, dialect=script.dialect, depth=depth + 1)
    return out


def _start(rest: list, flag: int, text, size: int) -> Start:
    """The start a claude command makes, from its words after the command word
    (`rest`), the index of its `--cloud` word there, and the whole text as read (`text`,
    `size` characters); see the module's docs."""
    word = rest[flag]
    if word.text.startswith(CLOUD_FLAG + "="):
        return _task(word, word.text[len(CLOUD_FLAG) + 1:], text, size)
    if flag + 1 < len(rest) and not rest[flag + 1].text.startswith("-"):
        return _task(rest[flag + 1], rest[flag + 1].text, text, size)
    loose = [w for w in rest if not w.text.startswith("-")]
    if not loose:
        return Start(None)
    if len(loose) > 1:
        return Start(None, _unplaced_task())
    return _task(loose[0], loose[0].text, text, size)


def _task(word, task: str, text, size: int) -> Start:
    """The start whose task is `task`, from `word`, or one refused as unreadable when
    the word holds a substitution or a `$` the shell expands: one the reader marks in
    the word's stretch of the text, from its start to whatever comes next (a word, a
    redirect's target, or a redirect, heredoc or operator the reader marks). A `$`
    elsewhere in the command, in a redirect's target say, leaves the task readable."""
    after = [w.position for one in text.commands for w in one.words]
    after += [r.target.position for one in text.commands for r in one.redirects
              if r.target is not None]
    after += [mark.position for mark in text.marks if mark.kind in _WORD_ENDS]
    end = min((at for at in after if at > word.position), default=size)
    if word.subs or word.is_sub or any(
            mark.kind in _VALUE_MARKS and word.position <= mark.position < end
            for mark in text.marks):
        return Start(None, _unreadable_task())
    return Start(task)


def turns_api():
    """turns' API, which reads shell text; raises ImportError without turns."""
    from moxi import modules

    found = modules.load("turns")
    if not found.ok or found.api is None:
        raise ImportError(f"reading a shell command needs turns, which is {found.state}")
    return found.api


def _is_claude(word: str) -> bool:
    name = word.replace("\\", "/").rsplit("/", 1)[-1].lower()
    for suffix in _SUFFIXES:
        name = name.removesuffix(suffix)
    return name == CLAUDE


def cwd_repos(cwd: str | None) -> tuple[str, ...]:
    """The repo of the git work tree `cwd` is in, as its `origin` names it (`owner/name`,
    else the URL), or none."""
    from . import git

    if not cwd or not os.path.isdir(cwd):
        return ()
    top = git.top(cwd)
    url = git.origin(top) if top else None
    if not url:
        return ()
    return (github.repo_of_remote(url) or url,)


# -- the records ---------------------------------------------------------------------

def state_dir(env: Mapping[str, str] | None = None) -> Path:
    """The folder that holds the gate's records."""
    from moxi.paths import Layout

    return Layout(MODULE).state_dir(env) / DIR


def _stamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())  # noqa: MX7 -- a stored machine stamp


def _append(name: str, line: dict, env: Mapping[str, str] | None) -> None:
    from moxi import files

    try:
        records_dir = state_dir(env)
        files.private_dir(records_dir)
        files.append_record(records_dir / name, line)
    except (OSError, ValueError) as exc:
        log.warning("cloud.triggers could not write %s: %s", name, exc)


def record(verdict: triggers.Verdict, *, via: str, session: str | None,
           trigger: str | None, env: Mapping[str, str] | None = None) -> str | None:
    """Write an admission or a refusal for `verdict`, and give the refusal's text, or
    None to let the call run."""
    if verdict.refused:
        _append(REFUSALS, {"at": _stamp(), "via": via, "session": session,
                           "trigger": trigger, "reasons": list(verdict.reasons)}, env)
        return verdict.text()
    one = verdict.admission
    if one is not None:
        _append(ADMITTED, {"at": _stamp(), "via": via, "session": session,
                           "trigger": trigger, "brief_hash": one.brief_hash,
                           "round": one.round, "stage": one.stage, "flow": one.flow,
                           "state": one.state, "repo": one.repo, "github": one.github,
                           "lead": one.lead, "repos": list(one.repos)}, env)
    return None


def mark_round_on(env: Mapping[str, str] | None = None) -> None:
    """Write `round_on.json` with the time now, unless it is there already."""
    from moxi import files

    path = state_dir(env) / ROUND_ON
    if path.exists():
        return
    try:
        files.private_dir(path.parent)
        files.atomic_write(path, json.dumps({"since": _stamp()}) + "\n")
    except OSError as exc:
        log.warning("cloud.triggers could not write %s: %s", ROUND_ON, exc)


def round_on_since(env: Mapping[str, str] | None = None) -> str | None:
    """When the gate first found the round half on, or None."""
    try:
        found = json.loads((state_dir(env) / ROUND_ON).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    since = found.get("since") if isinstance(found, dict) else None
    return since if isinstance(since, str) else None


__all__ = ["ADMITTED", "CLAUDE", "CLOUD_FLAG", "DIR", "REFUSALS", "ROUND_ON",
           "ROUNDS_INTERFACE", "SCRIPT_DEPTH", "Start", "VIA_SHELL", "VIA_START",
           "VIA_TRIGGER", "cwd_repos", "data_repos", "facts", "judge_shell", "judge_start",
           "judge_trigger", "mark_round_on", "record", "round_on_since", "shell_starts",
           "stage_reader", "state_dir", "turns_api"]
