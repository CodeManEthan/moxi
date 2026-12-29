"""cloud's doctor checks: `rows()`, which the announcement's `DOCTOR` names.

- settings and repos: the module keys read and pass cloud's check (each module name,
  extra, `owner/name`, `env` name and `cli_wait_s`), and every `repos` row parses
  (`fail`). The core's own `settings` row reads the config file alone; this one adds
  the `repos` table.
- loadout folder: loadout's `source` is in a git work tree with a remote for
  `loadout_repo` (`warn` when it isn't, or when either is unset).
- loadout push: loadout's own push state, read through loadout's interface 1 without
  reaching the remote, with the last push's result, a refused one with each hit's path,
  line and rule. `warn` when the push is off, naming the install line that turns it on:
  the loadout folder then reaches GitHub only by your own push, which no secrets scan
  checks; `warn` too when the last push was refused or failed.
- notes: an `ok` row saying a session gets no notes until notes has a per-project
  export; nothing you set turns it on.
- memory export: with memory installed, each `repos` row with a `memory_repo` has an
  export folder in memory's `export.dirs` with a remote for that repo (`warn` for each
  that hasn't); `off`, needing memory, without it.
- terminal start: `claude` is on `PATH` and `claude auth status` exits 0 within
  `AUTH_TIMEOUT_S`, and `moxi.proc` can open a private terminal here. `ok` when all
  hold; `warn` that `start --cli` can't run, while the link still works, when `claude`
  is missing or not signed in; `warn` that `start --cli` runs only from your own
  terminal when only the private terminal is missing.
- install_from: empty, or a git URL uv installs from (`fail`).
- session guards: `off` with `session_guards.enabled` off; else `ok` with how many guards
  the script would carry, and that a change of a guard, or turning this off, needs a new
  print and paste of the script; `warn` when `install_from` ends in a commit id, since
  sessions then stay on that Moxi whatever is fixed later; `fail` with the reasons where
  the script would be refused, for your guards or for anything else
  (`moxi_cloud.script.make`, which writes nothing and starts no session).
- trigger gate: `off` with both `triggers_guard` switches off; `fail` when either is on
  and turns is not installed (no guard runs), and when `triggers_guard.round` is on and
  rounds is not installed or doesn't load at the interface the gate reads (every cloud
  build is refused).
- trigger setup checks: `off` with `triggers_guard.setup` off; `warn` for each of its
  checks that is off: the loadout check while `loadout_repo` is empty, the environment
  check while `environment` is empty or a name rather than an `env_` id.
- trigger ledger: `off`, needing turns, without turns; `warn` when cloud's after-tool row
  is not registered with turns (no `moxi.turns.listeners` entry named cloud), or its
  newest ledger line is unread; otherwise `ok`, with how many triggers the
  ledger holds and when a list page last fed it. While none has, it names the one-page
  limit.
- trigger ledger drops: `warn` when the ledger holds a line for a `RemoteTrigger` result
  turns dropped for passing the 4 MiB a message carries, with how many and the last one's
  time; otherwise `ok`.
- notes watcher, in a cloud session alone: `ok` while the watcher runs, its last pass
  ended under a minute ago without an error, and nothing keeps a note from being saved.
  `warn` with a line for each thing that does, as the watcher's state has it: a note or a
  clone that has waited more than two minutes, a refused push, a file the scan held, a
  link or nested repository, a note with conflict markers, a clone whose default branch or
  log can't be read, a work tree of the watcher's that can't be made, git's lock left in a
  clone, a clone gone or another user's with notes not pushed, or a clone with a push gate
  or credential allowance problem. These have a line and don't warn: a second copy of a
  note, a note whose older text or missing file didn't change what is saved, a new note
  git ignores, and a clone whose export the session's catalogue doesn't list.

Nothing here writes a file or reaches a remote.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess

from moxi.doctor import Row

MODULE = "cloud"
#: Seconds `claude auth status` may take.
AUTH_TIMEOUT_S = 4.0
#: Seconds loadout's push state may take for its git calls.
PUSH_STATE_TIMEOUT_S = 1.5
_CONFIG = "moxi config cloud"


def settings_row() -> Row:
    """The module keys and the `repos` rows."""
    from moxi.config import ConfigError

    from . import repos, settings

    try:
        cloud = settings.read()
        rows = repos.rows()
    except ConfigError as exc:
        return Row(MODULE, "settings and repos", "fail", str(exc), _CONFIG)
    bad = [f"{row.name} {row.problem}" for row in rows if row.problem]
    if bad:
        return Row(MODULE, "settings and repos", "fail", "repos rows refused: " + "; ".join(bad),
                   "moxi config set cloud repos.<owner>/<name> '{ ... }', or moxi config "
                   "unset cloud repos.<owner>/<name>")
    return Row(MODULE, "settings and repos", "ok",
               f"a session installs {', '.join(cloud.session_modules())}; "
               f"{len(rows)} repos row{'s' if len(rows) != 1 else ''}; start --cli waits "
               f"up to {cloud.cli_wait_s} s")


def loadout_dir_row() -> Row:
    """loadout's folder: a git work tree with a remote for `loadout_repo`."""
    from moxi.config import ConfigError

    from moxi import github

    from . import git, settings
    from .script import loadout_source

    name = "loadout folder"
    try:
        repo = settings.read().loadout_repo
    except ConfigError as exc:
        return Row(MODULE, name, "warn", f"not checked: cloud's settings don't read: {exc}",
                   _CONFIG)
    if not repo:
        return Row(MODULE, name, "warn", "loadout_repo is not set, so a session gets no "
                   "skills or global instructions",
                   "moxi config set cloud loadout_repo <owner>/<name>")
    try:
        source = loadout_source()
    except (ConfigError, LookupError) as exc:
        return Row(MODULE, name, "warn", f"loadout's settings can't be read: {exc}",
                   "moxi doctor loadout")
    if not source:
        return Row(MODULE, name, "warn", "loadout's source is not set",
                   "moxi config set loadout source <folder>")
    told = git.ask_top(source) if os.path.isdir(source) else git.Told(None)
    if told.unread:
        return Row(MODULE, name, "warn", f"not checked: git gives no work tree for "
                   f"{source}: {told.unread}", "moxi doctor cloud")
    top = told.value
    if top is None:
        return Row(MODULE, name, "warn", f"{source} is in no git work tree, so a session "
                   f"can't get it from {repo}", f"make it a clone of {repo}")
    remotes = git.ask_remotes(top)
    if remotes.unread:
        return Row(MODULE, name, "warn", f"not checked: git can't list the remotes of "
                   f"{top}: {remotes.unread}", "moxi doctor cloud")
    for remote, url in remotes.value or ():
        if (github.repo_of_remote(url, resolve_alias=True) or "").lower() == repo.lower():
            return Row(MODULE, name, "ok", f"{top}, remote {remote} is {repo}")
    return Row(MODULE, name, "warn", f"{top} has no remote for {repo}",
               f"git -C {top} remote add origin https://github.com/{repo}.git")


def loadout_push_row() -> Row:
    """loadout's push state, through loadout's interface 1."""
    from moxi import modules

    name = "loadout push"
    found = modules.load("loadout", interface=1)
    if not found.ok or found.api is None:
        return Row(MODULE, name, "warn", f"loadout can't be loaded: {found.reason}",
                   "moxi doctor loadout")
    try:
        state = found.api.push_state(timeout_s=PUSH_STATE_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001 -- loadout's own failure, named in the row
        return Row(MODULE, name, "warn", f"loadout's push state can't be read: {exc}",
                   "moxi doctor loadout")
    if not state.enabled:
        return Row(MODULE, name, "warn", (
            f"off: {state.why}; the loadout folder reaches GitHub only by your own push, "
            "which no secrets scan checks"),
            state.fix or "moxi install loadout --with repo,secrets")
    detail = state.line()
    last = state.last
    if last is not None and last.status in ("refused", "failed"):
        return Row(MODULE, name, "warn", f"{detail}; {last.line()}",
                   last.next_step() or last.fix or "moxi loadout push")
    return Row(MODULE, name, "ok", detail)


def _made(value) -> str:
    from moxi import times
    return times.moment(value) if value else "never"


def notes_row() -> Row:
    """The notes a session gets, per export row at interface 2."""
    from moxi import modules

    from . import noteslink, settings

    name = "notes"
    api, state, reason = noteslink.notes_available()
    if api is None:
        return Row(MODULE, name, "off", "off: install notes for a project's notes in its "
                   "sessions" if state == "absent" else
                   "off: update notes for a project's notes in its sessions",
                   "moxi install notes")
    try:
        exports = list(api.exports())
    except Exception as exc:  # noqa: BLE001
        return Row(MODULE, name, "warn", f"notes' exports can't be read: {exc}",
                   "moxi doctor notes")
    parts = []
    warn = False
    for e in exports:
        where = e.repo or noteslink.host_of(e.url) or "no repo"
        parts.append(f"{e.name}: {where}, exported {_made(e.made)}")
        if e.problem:
            parts.append(f"{e.name}: {e.problem}")
            warn = True
        elif e.url and not e.repo:
            parts.append(f"{e.name}: the environment needs a network secret for "
                         f"{noteslink.host_of(e.url)}")
    try:
        cloud = settings.read()
    except Exception:  # noqa: BLE001
        cloud = None
    if cloud is not None and "notes" in cloud.modules:
        parts.append("modules lists notes: its notes repo in the VM is lost with the VM")
        warn = True
    if cloud is not None and any(cloud.env.get(v) for v in ("GH_TOKEN", "GITHUB_TOKEN")):
        parts.append("env sets a GitHub token, which widens what a session can reach")
        warn = True
    if not parts:
        parts.append("no export rows; a session gets no notes")
    return Row(MODULE, name, "warn" if warn else "ok", "; ".join(parts))


def notes_watcher_row() -> Row:
    """In a session, whether the notes watcher runs (by its lock) and what its state says."""
    from . import watch

    lines = watch.report()
    return Row(MODULE, "notes watcher", "warn" if any(line.warns for line in lines) else "ok",
               "; ".join(line.text for line in lines))


def _export_dirs() -> list[str]:
    """memory's export folders (`export.dirs`), each with `~` expanded."""
    from moxi import config, modules

    found = modules.load("memory")
    if not found.ok:
        raise LookupError(f"memory is {found.state}: {found.reason}")
    dirs = config.load("memory", config.schema_for(found))["export.dirs"]
    return [os.path.expanduser(os.fspath(out_dir)) for out_dir in dict(dirs).values()]


def memory_export_row() -> Row:
    """Each `memory_repo`'s export folder, with memory installed."""
    from moxi import modules
    from moxi.config import ConfigError

    from moxi import github

    from . import git, repos

    name = "memory export"
    if not modules.available("memory"):
        return Row(MODULE, name, "off", "memory is not installed, so a session gets no "
                   "past sessions", "moxi install memory", needs="memory")
    if os.name == "nt":
        return Row(MODULE, name, "off", "moxi cloud start leaves the memory export out on "
                   "Windows, so this row is off")
    try:
        wanted = [row.memory_repo for row in repos.rows() if row.memory_repo]
    except ConfigError as exc:
        return Row(MODULE, name, "warn", f"not checked: the repos rows don't read: {exc}",
                   _CONFIG)
    if not wanted:
        return Row(MODULE, name, "ok", "no repos row sets a memory_repo")
    try:
        out_dirs = _export_dirs()
    except (ConfigError, LookupError) as exc:
        return Row(MODULE, name, "warn", f"memory's settings can't be read: {exc}",
                   "moxi doctor memory")
    held: dict[str, str] = {}
    unread = ""
    for out_dir in out_dirs:
        told = git.ask_top(out_dir) if os.path.isdir(out_dir) else git.Told(None)
        if told.value is not None:
            told = git.ask_remotes(told.value)
        if told.unread:
            unread = unread or f"{out_dir}: {told.unread}"
        for _, url in told.value or ():
            repo = github.repo_of_remote(url, resolve_alias=True)
            if repo:
                held.setdefault(repo.lower(), out_dir)
    missing = [repo for repo in wanted if repo.lower() not in held]
    if missing and unread:
        return Row(MODULE, name, "warn", f"not checked: git can't list the remotes of "
                   f"{unread}", "moxi doctor cloud")
    if missing:
        return Row(MODULE, name, "warn", (
            f"no export folder in memory's export.dirs has a remote for "
            f"{', '.join(missing)}, so memory's export for that project goes nowhere a "
            "session gets it"),
            "clone each repo, then name the clone as the project's folder in memory's "
            "export.dirs (moxi config memory)")
    return Row(MODULE, name, "ok", "; ".join(f"{repo} in {held[repo.lower()]}"
                                             for repo in wanted))


def terminal_start_row() -> Row:
    """What `start --cli` needs here: `claude`, signed in, and a private terminal."""
    from moxi import proc

    name = "terminal start"
    claude = shutil.which("claude")
    if claude is None:
        return Row(MODULE, name, "warn", "claude is not on PATH, so start --cli can't run "
                   "here; the link still works", "install Claude Code")
    try:
        done = proc.run([claude, "auth", "status"], timeout_s=AUTH_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        why = f"claude auth status did not answer in {AUTH_TIMEOUT_S:g} s"
    except OSError as exc:
        why = f"claude auth status could not run: {exc}"
    else:
        why = None if done.returncode == 0 else (
            f"claude auth status exited {done.returncode}: Claude Code is not signed in")
    if why is not None:
        return Row(MODULE, name, "warn", f"{why}, so start --cli can't run here; the link "
                   "still works", "run claude and sign in")
    no_terminal = proc.terminal_here()
    if no_terminal is not None:
        return Row(MODULE, name, "warn", f"{no_terminal}, so start --cli runs only from "
                   "your own terminal here")
    return Row(MODULE, name, "ok", "claude is signed in and a private terminal opens here: "
               "start --cli attaches each data repo with a person's approval, and a "
               "project's folder must be trusted in Claude Code first")


def install_from_row() -> Row:
    """`install_from`, when set, is a git URL."""
    from moxi import config
    from moxi.config import ConfigError

    from . import settings

    name = "install_from"
    try:
        value = config.load(MODULE, settings.schema())["install_from"]
    except ConfigError as exc:
        return Row(MODULE, name, "fail", str(exc), _CONFIG)
    if not value:
        return Row(MODULE, name, "ok", "empty: a session installs Moxi from the package "
                   "index, which holds only released modules")
    why = settings.git_url_problem(value)
    if why is not None:
        return Row(MODULE, name, "fail", f"{value!r} {why}",
                   "moxi config set cloud install_from "
                   "git+https://github.com/<owner>/<repo>@<ref>")
    return Row(MODULE, name, "ok", f"a session installs Moxi from {value}")


#: A ref of `install_from` that is a commit id.
_COMMIT = re.compile(r"[0-9a-f]{7,40}")


def session_guards_row() -> Row:
    """Whether the script carries your guards into cloud sessions, and what it would
    carry. Never raises."""
    from . import script

    name = "session guards"
    fix_off = "moxi config set cloud session_guards.enabled false"
    cloud, why = _gate_settings()
    if cloud is None:
        return Row(MODULE, name, "warn", why, _CONFIG)
    if not cloud.session_guards:
        return Row(MODULE, name, "off", "session_guards.enabled is off, so cloud sessions "
                   "ask as usual and your guards don't decide there",
                   "moxi config set cloud session_guards.enabled true")
    try:
        made = script.make()
    except Exception as exc:  # noqa: BLE001 - the doctor never raises
        return Row(MODULE, name, "warn", f"not checked: making the script failed "
                   f"({type(exc).__name__}: {exc})")
    if made.text is None:
        return Row(MODULE, name, "fail", "the script would be refused: "
                   + " ".join((made.refused or "refused").split()),
                   fix_off if made.refused_for_guards else
                   "fix that, then print and paste moxi cloud script again")
    count = script.guard_count(made.carried)
    detail = (f"the script carries {count} {'guard' if count == 1 else 'guards'} into cloud "
              "sessions; a change of a guard, its settings or its file, or turning this "
              "off, needs a new print and paste of moxi cloud script")
    ref = cloud.install_from.partition("#")[0].rpartition("@")[2]
    if cloud.install_from and _COMMIT.fullmatch(ref):
        return Row(MODULE, name, "warn", f"{detail}; install_from ends in the commit "
                   f"{ref}, so sessions stay on that Moxi whatever is fixed later",
                   "leave install_from empty for released versions, or name a branch")
    return Row(MODULE, name, "ok", detail)


def _gate_settings():
    """cloud's settings, or None and why they don't read."""
    from moxi.config import ConfigError

    from . import settings

    try:
        return settings.read(), ""
    except ConfigError as exc:
        return None, f"not checked: cloud's settings don't read: {exc}"


def trigger_gate_row() -> Row:
    """The trigger gate's switches and the modules each needs."""
    from moxi import modules

    from . import gate

    name = "trigger gate"
    cloud, why = _gate_settings()
    if cloud is None:
        return Row(MODULE, name, "warn", why, _CONFIG)
    if not (cloud.triggers_round or cloud.triggers_setup):
        return Row(MODULE, name, "off", "triggers_guard.round and triggers_guard.setup are "
                   "off, so no cloud task is judged",
                   "moxi config set cloud triggers_guard.round true")
    halves = [half for half, on in (("round", cloud.triggers_round),
                                    ("setup", cloud.triggers_setup)) if on]
    problems, fixes = [], []
    if not modules.available("turns"):
        problems.append("turns is not installed, so the guard doesn't run")
        fixes.append("moxi install turns")
    if cloud.triggers_round:
        reader, why = gate.stage_reader()
        if reader is None:
            problems.append(f"{why}, so every cloud build is refused")
            fixes.append("moxi install rounds, or moxi config set cloud "
                         "triggers_guard.round false")
    on = " and ".join(f"triggers_guard.{half}" for half in halves)
    if problems:
        return Row(MODULE, name, "fail", f"{on} on; " + "; ".join(problems),
                   "; ".join(fixes))
    return Row(MODULE, name, "ok", f"{on} on" + (
        "; a cloud build starts only from a commissioned stage of a round"
        if cloud.triggers_round else ""))


def trigger_setup_row() -> Row:
    """The setup half's checks, each off while the setting it needs is unset."""
    from . import triggers

    name = "trigger setup checks"
    cloud, why = _gate_settings()
    if cloud is None:
        return Row(MODULE, name, "warn", why, _CONFIG)
    if not cloud.triggers_setup:
        return Row(MODULE, name, "off", "triggers_guard.setup is off, so a trigger's "
                   "environment and sources aren't checked",
                   "moxi config set cloud triggers_guard.setup true")
    problems, fixes = [], []
    if not cloud.loadout_repo:
        problems.append("the loadout check is off: loadout_repo is not set")
        fixes.append("moxi config set cloud loadout_repo <owner>/<name>")
    env_why = ("environment is not set" if not cloud.environment
               else None if cloud.environment.startswith(triggers.ENV_ID_PREFIX)
               else f"environment is {cloud.environment!r}, not an "
                    f"{triggers.ENV_ID_PREFIX} id")
    if env_why is not None:
        problems.append(f"the environment check is off: {env_why}")
        fixes.append(f"moxi config set cloud environment {triggers.ENV_ID_PREFIX}<id>")
    if problems:
        return Row(MODULE, name, "warn", "; ".join(problems), "; ".join(fixes))
    return Row(MODULE, name, "ok", f"a trigger's sources must hold {cloud.loadout_repo}, "
               f"and its environment is one cloud's settings name as an "
               f"{triggers.ENV_ID_PREFIX} id")


#: turns' listener group, where cloud's after-tool row is registered.
LISTENER_GROUP = "moxi.turns.listeners"


def trigger_ledger_row() -> Row:
    """The trigger ledger's after-tool row: registered with turns, and what fed it."""
    from moxi import modules, times

    from . import ledger

    name = "trigger ledger"
    if not modules.available("turns"):
        return Row(MODULE, name, "off", "turns is not installed, so no RemoteTrigger "
                   "result reaches the trigger ledger", needs="turns")
    if not any(entry.name == MODULE for entry in modules.extensions(LISTENER_GROUP)):
        return Row(MODULE, name, "warn", "cloud's after-tool row is not registered with "
                   f"turns (no {LISTENER_GROUP} entry named {MODULE}), so no "
                   "RemoteTrigger result reaches the trigger ledger",
                   "moxi install cloud, to install it again")
    found = ledger.read()
    held = len(found.triggers)
    fed = (f"a RemoteTrigger list page last fed it {times.near(found.last_list)}"
           if found.last_list else "no RemoteTrigger list page has fed it yet: list "
           "returns only the newest page, and a page feeds the ledger only when its "
           "oldest trigger was on an earlier newest-first page, or it is the whole list")
    if found.latest_unread is not None:
        return Row(MODULE, name, "warn", "the trigger ledger's newest RemoteTrigger line "
                   f"is unread: {found.latest_unread}; the ledger holds {held} "
                   f"trigger{'s' if held != 1 else ''}, and {fed}",
                   "run RemoteTrigger list again; if its input and result still do not "
                   "reach the row, moxi install turns")
    return Row(MODULE, name, "ok", "cloud's after-tool row reads each RemoteTrigger "
               f"result; the ledger holds {held} trigger{'s' if held != 1 else ''}, and "
               f"{fed}")


def trigger_drops_row() -> Row:
    """The `RemoteTrigger` results turns dropped before they reached the ledger."""
    from moxi import times

    from . import ledger

    name = "trigger ledger drops"
    found = ledger.read()
    if not found.dropped:
        return Row(MODULE, name, "ok", "no RemoteTrigger result was dropped before it "
                   "reached the ledger")
    results = "1 RemoteTrigger result" if found.dropped == 1 \
        else f"{found.dropped} RemoteTrigger results"
    last = times.near(found.last_dropped) if found.last_dropped else "at an unknown time"
    return Row(MODULE, name, "warn", f"{results} passed the 4 MiB turns carries in a "
               f"message and reached the ledger without their triggers, the last {last}",
               "remove the triggers you no longer need, so a list page fits in 4 MiB")


def rows() -> list[Row]:
    """Every row, in the order the module's docs give them."""
    out = [settings_row(), loadout_dir_row(), loadout_push_row(), notes_row(),
           memory_export_row(), terminal_start_row(), install_from_row(),
           session_guards_row(), trigger_gate_row(), trigger_setup_row(), trigger_ledger_row(),
           trigger_drops_row()]
    if os.environ.get("CLAUDE_CODE_REMOTE") == "true":
        out.append(notes_watcher_row())
    return out


__all__ = ["AUTH_TIMEOUT_S", "LISTENER_GROUP", "MODULE", "PUSH_STATE_TIMEOUT_S",
           "install_from_row", "loadout_dir_row", "loadout_push_row",
           "memory_export_row", "notes_row", "notes_watcher_row", "rows",
           "session_guards_row", "settings_row", "terminal_start_row", "trigger_drops_row",
           "trigger_gate_row", "trigger_ledger_row", "trigger_setup_row"]
