"""loadout's doctor checks: `rows()`, which the announcement's `DOCTOR` names.

The core's own rows already show every loadout placement that isn't ok. These add:

- config, manifest: loadout's settings and its manifest read, every unknown key named
  (`fail`); a folder with no manifest yet is `ok`, unless loadout holds what it placed
  from it (`fail`, naming the folder and what to do: `moxi_loadout.ledger.missing_manifest`).
- harness <name>: each harness's items and entries that need the user, `modified`,
  `blocked`, `would-commit` and the rest, a harness file loadout can't read and a `partly`
  one they can mend among them (`warn`). A `partly` one they can't mend is named in an
  `ok` row.
- sections: project sections refused this run, and loadout's ignore files edited since
  it wrote them (`warn`).
- generated: generated agent files no agent uses any more (`warn`): an install deletes
  one as it was generated, and leaves one edited by hand for the user to delete.
- global: the global mode, and its state per harness with the files it reads; the
  global file's notes (a mistyped part) and warns (Codex's `AGENTS.override.md`, harness
  files that are one file, an OpenCode `instructions` entry naming the global text,
  OpenCode reading Claude's file while loadout's block isn't in its `AGENTS.md`).
- hooks: each hook's program resolves (`warn` when one doesn't).
- projects: a section named by key while projects is absent (`warn`); else the link,
  `off`, needing projects, without projects.
- git hook: the link to repo. `off` when the loadout folder is in no git work tree,
  when the folder is in git and repo is absent ("with repo, a commit reinstalls"; this
  one alone needs repo) or when `reinstall_on_commit` is off; `warn` when a piece is
  unregistered or disabled while the setting is on; else `ok`. A failed reinstall is a
  record of its own, which the core's rows show.
- push: `moxi loadout push`'s state, read without reaching the remote. `off` without
  repo or secrets (naming the install line) or with the folder in no git work tree;
  `warn` when the last push was refused or failed (its line, a refusal's hits counted
  by commit and kind, its fix what clears them: a staged file fixed, the commits
  rewritten, or an allowlist line), when the remote's branch has commits this clone
  lacks (its fix the pull that takes them, then the push) or git can't read the branch;
  else `ok`, saying never pushed, how many commits ahead of the remote, or that the
  remote has every commit.
- codex: Codex's agents switch, its desktop import, and hooks waiting for trust (`ok`
  with the detail).
- module <name>: an adopted module skill whose module is gone (`off`, needing the module
  when it is not installed; one that is installed but won't load needs none).

The doctor gives the whole check ten seconds, so the would-commit check's git calls get
two seconds each and four in all here, not install's thirty; a target the check had no
time for is named in a `warn` row. The core placer's tracked check gets two seconds of git
in all; an occupant it had no time for reads `blocked`, its reason saying git did not
answer. repo's reading of the work tree for the git hook row gets three seconds; past
them the row is `warn`, saying git did not answer. The push row's three git calls get
0.9 seconds in all, each what the ones before it left, so a slow first start of git
has most of it.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import sys
from collections.abc import Iterator

from moxi.doctor import Row

MODULE = "loadout"
#: Seconds one git call of the would-commit check may take on the doctor's path.
GIT_SECONDS = 2.0
#: Seconds all of them together may take there.
GIT_BUDGET = 4.0
#: Seconds the core placer's tracked check may give git in all there.
PLACE_GIT_SECONDS = 2.0
#: Seconds repo's reading of the work tree may take for the git hook row. With the two
#: budgets above, the doctor's rows stay inside the ten seconds the core gives them.
STATUS_SECONDS = 3.0
#: Seconds the push row's three git calls may take in all, none of which reaches the
#: remote, so the rows still fit the ten seconds.
PUSH_GIT_SECONDS = 0.9
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
#: What makes a hook's command more than one program with its arguments: a check of its
#: first word could then be wrong, so the doctor leaves such a command unchecked.
_SHELL_OPERATORS = re.compile(r"&&|\|\||[;|&<>`\n]|\$\(")
#: Shell builtins a command may start with, which no PATH lookup finds.
_BUILTINS = frozenset({":", ".", "alias", "break", "builtin", "cd", "command", "continue",
                       "eval", "exec", "exit", "export", "readonly", "return", "set",
                       "shift", "source", "trap", "type", "ulimit", "umask", "unset",
                       "wait", "true", "false", "echo", "printf", "test", "["})


def rows() -> Iterator[Row]:
    """Every check's row."""
    from moxi.config import ConfigError

    from moxi_loadout import install, ledger, settings
    from moxi_loadout import manifest as manifest_mod

    try:
        machine = settings.read()
    except ConfigError as exc:
        yield Row(MODULE, "config", "fail", f"loadout's config can't be read: {exc}",
                  "moxi config loadout")
        return
    try:
        found = manifest_mod.load(machine.source)
    except manifest_mod.ManifestError as exc:
        yield Row(MODULE, "manifest", "fail", "; ".join(exc.lines),
                  f"edit {_manifest_file(machine.source)}")
        return
    yield _manifest(found, machine.source)
    try:
        ledger.read()
    except ledger.LedgerError as exc:
        yield Row(MODULE, "ledger", "fail", str(exc))
        return
    from moxi_loadout import ignores

    try:
        outcome = install.status(git=ignores.Git(timeout=GIT_SECONDS, budget=GIT_BUDGET),
                                 git_seconds=PLACE_GIT_SECONDS)
    except Exception as exc:  # noqa: BLE001 - the other rows still say what they can
        yield Row(MODULE, "status", "fail", f"status failed: {exc}", "moxi loadout status")
        outcome = None
    if outcome is not None:
        yield from _harnesses(outcome)
        yield from _sections(outcome)
        yield _global(found, outcome)
        yield from _skipped(outcome)
        yield from _orphans(outcome)
    yield _hooks(found, machine.source)
    yield _projects(found, outcome)
    yield _git_hook(machine)
    yield _push()
    yield from _codex(found)
    yield from _modules(found)


def _manifest_file(source) -> str:
    from moxi_loadout import stores

    return str(stores.manifest_path(source))


def _manifest(found, source) -> Row:
    from moxi_loadout import ledger

    gone = [] if found.exists else ledger.missing_manifest(found.path)
    if gone:
        return Row(MODULE, "manifest", "fail", gone[0],
                   "; ".join(line.strip() for line in gone[1:]))
    if not found.exists:
        return Row(MODULE, "manifest", "ok", f"no loadout.toml in {source} yet; moxi "
                   "loadout add starts one")
    count = sum(len(s.names(kind)) for s in found.sections()
                for kind in ("skill", "agent", "hook", "permissions", "mcp"))
    return Row(MODULE, "manifest", "ok", f"{found.path} reads: {count} item"
               f"{'s' * (count != 1)} listed")


def _harnesses(outcome) -> Iterator[Row]:
    by: dict[str, list] = {}
    for r in outcome.rows:
        if r.harness != "*" and r.kind != "global":
            by.setdefault(r.harness, []).append(r)
    for harness in sorted(by):
        bad = [r for r in by[harness] if r.needs_you]
        if not bad:
            partly = [r for r in by[harness] if r.state == "partly"]
            yield Row(MODULE, f"harness {harness}", "ok", "every item is ok or off"
                      if not partly else f"nothing to mend; {_listing(partly)}")
            continue
        yield Row(MODULE, f"harness {harness}", "warn", _listing(bad),
                  _fix(bad))


def _sections(outcome) -> Iterator[Row]:
    bad = [r for r in outcome.rows if r.harness == "*" and r.kind != "global"
           and r.needs_you]
    if bad:
        yield Row(MODULE, "sections", "warn", _listing(bad), "moxi loadout status")


def _listing(bad) -> str:
    counts: dict[str, int] = {}
    for r in bad:
        counts[r.state] = counts.get(r.state, 0) + 1
    head = ", ".join(f"{n} {s}" for s, n in counts.items())
    first = bad[0]
    more = f" ({len(bad) - 1} more: moxi loadout status)" if len(bad) > 1 else ""
    return f"{head}: {first.kind} {first.name}" + (f", {first.reason}" if first.reason
                                                    else "") + more


def _fix(bad) -> str:
    if all(r.state in ("missing", "stale") for r in bad):
        return "moxi loadout install"
    if all(r.state == "partly" for r in bad):
        return ("mend it as its reason says" if len(bad) == 1 else
                "mend each as its reason in moxi loadout status says")
    return "moxi loadout status"


def _global(found, outcome) -> Row:
    mode = found.global_mode
    if found.mode is None:
        return Row(MODULE, "global", "ok", "off: the manifest sets no [global] mode",
                   "moxi loadout global mode MODE")
    from moxi_loadout import globalfile
    from moxi_loadout import harness as hz

    states: dict[str, str] = {}
    needs: dict[str, bool] = {}
    for r in outcome.rows:
        if r.kind == "global":
            if r.state != "ok" or r.harness not in states:
                states[r.harness] = r.state
                needs[r.harness] = r.needs_you

    def reads(h: str) -> str:
        if mode == "off" or found.global_file is None or h not in hz.HARNESSES:
            return ""
        return " (" + ", ".join(p.name for p in globalfile.reads(found.global_file, h)) + ")"

    detail = f"mode {mode}" + (": " + ", ".join(f"{h} {s}{reads(h)}" for h, s in sorted(
        states.items())) if states else "")
    said = list(dict.fromkeys(list(outcome.global_lines) + [
        ("warn", r.reason) for r in outcome.rows
        if r.kind == "global" and r.state == "blocked" and r.reason]))
    warns = [line for level, line in said if level == "warn"]
    detail = "; ".join([detail] + [line for _, line in said])
    if warns or any(needs.values()):
        return Row(MODULE, "global", "warn", detail, "moxi loadout global show --diff")
    return Row(MODULE, "global", "ok", detail)


def _skipped(outcome) -> Iterator[Row]:
    from moxi_loadout.install import SKIPPED

    for note in outcome.notes:
        if note.startswith(SKIPPED):
            yield Row(MODULE, "would-commit", "warn", note + "; the doctor gives git "
                      f"{GIT_BUDGET:.0f} s", "moxi loadout status")


def _orphans(outcome) -> Iterator[Row]:
    if not outcome.orphans:
        return
    edited = [p for p, state in outcome.orphans if state == "modified"]
    n = len(outcome.orphans)
    detail = (f"{n} generated agent file{'s' * (n != 1)} no agent uses any more: "
              + ", ".join(p + (" (edited by hand)" if p in edited else "")
                          for p, _ in outcome.orphans))
    fix = ("copy each edit into its source if you want it, then delete it" if edited
           else "moxi loadout install")
    yield Row(MODULE, "generated", "warn", detail, fix)


def _hooks(found, source) -> Row:
    from moxi_loadout.manifest import expand_command

    names = found.user.names("hook") if found.exists else []
    if not names:
        return Row(MODULE, "hooks", "off", "no hooks listed")
    bad = []
    for name in names:
        command = found.item("hook", name).get("command")
        if not isinstance(command, str):
            continue
        why = _unresolved(expand_command(command, source))
        if why:
            bad.append(f"hook {name}: {why}")
    if bad:
        return Row(MODULE, "hooks", "warn", "; ".join(bad),
                   "install the program, or fix the hook's command in loadout.toml")
    return Row(MODULE, "hooks", "ok", f"{len(names)} hook program"
               f"{'s' * (len(names) != 1)} found")


def _unresolved(command: str) -> str | None:
    """Why `command`'s program, or a script it names by path, can't be found, or None.
    Only what can be told for certain warns: a command with shell operators, a builtin,
    and a word holding a variable are left unchecked, since the shell resolves them."""
    if _SHELL_OPERATORS.search(command):
        return None
    try:
        words = shlex.split(command, posix=sys.platform != "win32")
    except ValueError as exc:
        return f"its command can't be read ({exc})"
    while words and _ASSIGNMENT.match(words[0]):
        words = words[1:]
    if not words:
        return "its command is empty"
    program = words[0]
    if "$" in program or program in _BUILTINS:
        return None
    if os.sep in program or "/" in program:
        if not os.path.exists(os.path.expanduser(program)):
            return f"{program} is not there"
    elif shutil.which(program) is None:
        return f"{program} is not on PATH"
    for word in words[1:]:
        if "$" in word:
            continue
        if (os.path.isabs(word) or word.startswith("~")) and not os.path.exists(
                os.path.expanduser(word)):
            return f"{word} is not there"
    return None


def _projects(found, outcome) -> Row:
    from moxi_loadout import projects_link

    keys = [s.name for s in found.sections() if s.where == "key"] if found.exists else []
    link, why = projects_link.api()
    if link is None and why == projects_link.ABSENT:
        if keys:
            return Row(MODULE, "projects", "warn", "projects is not installed, so the "
                       f"sections named by key are refused: {', '.join(keys)}",
                       "moxi install projects, or name each section by path")
        return Row(MODULE, "projects", "off", "projects is not installed: project "
                   "sections are named by path", "moxi install projects", needs="projects")
    if link is None:
        return Row(MODULE, "projects", "warn", why, "moxi doctor")
    refused = [r for r in (outcome.rows if outcome is not None else [])
               if r.kind == "section"]
    if refused:
        return Row(MODULE, "projects", "warn", "; ".join(r.reason for r in refused),
                   "moxi projects list")
    return Row(MODULE, "projects", "ok", f"{len(keys)} section{'s' * (len(keys) != 1)} "
               "named by key resolved" if keys else "no section is named by key")


def _git_hook(machine) -> Row:
    from moxi_loadout import repo_link

    try:
        return repo_link.state(machine.source, enabled=machine.reinstall_on_commit,
                               seconds=STATUS_SECONDS)
    except Exception as exc:  # noqa: BLE001 - one row's failure is that row's
        return Row(MODULE, "git hook", "warn", f"the link to repo can't be read: {exc}",
                   "moxi doctor")


def _push() -> Row:
    from moxi_loadout import push

    try:
        state = push.push_state(timeout_s=PUSH_GIT_SECONDS)
    except Exception as exc:  # noqa: BLE001 - one row's failure is that row's
        return Row(MODULE, "push", "warn", f"the push's state can't be read: {exc}",
                   "moxi doctor")
    return push_row(state)


def push_row(state) -> Row:
    """The doctor's row for a `PushState`."""
    if not state.enabled:
        return Row(MODULE, "push", "off", f"{state.why}: with them, moxi loadout push "
                   "commits and pushes the folder after a secrets scan" if state.missing
                   else state.why, state.fix,
                   needs=state.missing[0] if state.missing else None)
    last = state.last
    if state.problem or state.behind or (
            last is not None and last.status in ("refused", "failed")):
        if state.behind:
            fix = state.fix
        else:
            fix = (last.next_step() if last is not None else None) or "moxi loadout push"
        return Row(MODULE, "push", "warn", state.line(), fix)
    fix = "moxi loadout push" if not state.pushed_before or state.ahead else None
    return Row(MODULE, "push", "ok", state.line(), fix)


def _codex(found) -> Iterator[Row]:
    import tomllib

    from moxi import place

    from moxi_loadout import harness as hz

    table, _ = place.harnesses()
    if "codex" not in table:
        return
    path = hz.codex_home() / "config.toml"
    said = []
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        config = {}
    except (OSError, ValueError) as exc:
        yield Row(MODULE, "codex", "warn", f"{path} can't be read ({exc})")
        return
    agents = config.get("agents") if isinstance(config.get("agents"), dict) else {}
    if agents.get("enabled") is False:
        said.append(f"codex agents are off in {path} (agents.enabled = false), so codex "
                    "doesn't read the agent files loadout places")
    key = "external-agent-import-sync-enabled"
    desktop = config.get("desktop") if isinstance(config.get("desktop"), dict) else {}
    if True in (config.get(key), desktop.get(key)):
        said.append("codex's desktop import is on, so codex may also import agents from "
                    "elsewhere")
    hooks = [n for n in (found.user.names("hook") if found.exists else [])
             if "codex" in (found.harnesses("hook", n) or table)
             and not found.user.is_disabled("hook", n, "codex")]
    if hooks:
        said.append(f"codex runs a new hook only once you trust it in codex, and "
                    f"loadout can't tell which you have trusted: {', '.join(hooks)}")
    yield Row(MODULE, "codex", "ok", "; ".join(said) if said else "nothing to note")


def _modules(found) -> Iterator[Row]:
    from moxi import modules
    from moxi.names import is_module_name

    from moxi_loadout import ledger
    from moxi_loadout.manifest import is_module_skill

    skills: dict[str, set[str]] = {}
    names = found.user.names("skill") if found.exists else []
    for name in names:
        if is_module_skill(name):
            skills.setdefault(name.partition("/")[0], set()).add(name)
    try:
        records = ledger.read()["placed"].values()
    except ledger.LedgerError:
        records = []
    for r in records:
        if r.get("module"):
            skills.setdefault(r["module"], set()).add(str(r.get("item")))
    for module in sorted(skills):
        loaded = modules.load(module)
        if loaded.ok:
            continue
        # Only a module that is absent is an offer; one that is there but broken isn't.
        absent = is_module_name(module) and (
            not modules.available(module) or loaded.state == modules.ABSENT)
        yield Row(MODULE, f"module {module}", "off", f"{module} is not installed, so its "
                  f"skill{'s' * (len(skills[module]) != 1)} "
                  f"{', '.join(sorted(skills[module]))} read off",
                  f"moxi install {module}", needs=module if absent else None)


__all__ = ["MODULE", "GIT_SECONDS", "GIT_BUDGET", "STATUS_SECONDS", "rows"]
