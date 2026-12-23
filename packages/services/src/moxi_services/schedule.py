"""The schedule guard's judge (`services.schedule` and `services.schedule-scripts`): an
agent's shell command that would make a command run later, again, or at login without the
agent there is refused before it runs, and sent to the `moxi services` command that does
the same as a registered service, which asks the operator's approval. Where services can't
hold the thing, the refusal says to ask the operator to run the command. turns runs it
through `moxi_services.guards`: `judge` for a call whose own text may turn something on
(`MATCH`), `judge_scripts` for any other call that may run a script file (`SCRIPT_MATCH`).

**What it refuses** (`refusal`), each with its kind:

- *timer*: `systemctl` `enable`, `reenable`, `start`, `restart`, `reload-or-restart`,
  `link`, `add-wants`, `add-requires`, `preset`, `preset-all` or `isolate` of a `.timer`,
  of any `.target`, or of a unit it can't read; `preset-all` with no unit; `edit`,
  `set-property` or `revert` of a `.timer` or of a unit a timer triggers (asked of
  systemd at the call); `systemd-run` with `--on-*` or `--timer-property`; a D-Bus
  client (`busctl`, `dbus-send`, `gdbus`, `qdbus`) calling `systemd1` with a method that
  enables, links, presets or starts, or whose text it can't read; `crontab` with
  anything but `-l` or `-r`; `at` without `-l`, `-c`, `-r` or `-d`; bare `batch`;
  `launchctl submit`, `enable` of a service target, and `load` or `bootstrap` of a
  plist with a schedule key or that can't be read; `schtasks /create`, `schtasks
  /change` with anything but `/disable`; `Register-ScheduledTask`,
  `Enable-ScheduledTask`, `Set-ScheduledTask` and `Register-ScheduledJob`.
- *login*: `systemctl enable`, `reenable`, `link`, `add-wants` or `preset` of any other
  unit; `loginctl enable-linger`; `launchctl load` or `bootstrap` of a plist with
  `RunAtLoad` or `KeepAlive`; `brew services start`, `run` or `restart`; `reg add`,
  `New-ItemProperty` or `Set-ItemProperty` under a Run or RunOnce key, and `reg
  import` of a file that names one or can't be read; `sc config` or `sc create` with
  `start= auto` or `delayed-auto`; `New-Service`; `Set-Service -StartupType Automatic`
  or AutomaticDelayedStart.

The system instance (`--system`, `--global`, `systemctl` without `--user`, or `sudo`
or `doas` before it), another machine (`--host`, `--machine`, `schtasks /s`) and another
account (`schtasks /ru`, `Register-ScheduledTask -User`) are the operator's: services
holds only the user's own units.

**Approval aims.** `moxi services approve` or `decline`, or `moxi launcher answer`
(`_APPROVAL_AIMS`), handed on by a program (`script`, `setsid`, `systemd-run`, `ssh`,
`screen`, `tmux` and the rest of `HANDERS`, or `setsid`, `sudo`, `doas` or `nohup` before
it) or inside a command that types into a terminal (`tmux send-keys`, `screen -X stuff`,
`xdotool type`, `wtype`, `kitty @ send-text`, PowerShell's `SendKeys`, osascript's
`keystroke` and the rest of `_typing`), quotes inside its words or not; and a waiting
request's code inside a command that types into a terminal. The codes are read from
services' store at the call, and only for such a command; any other command that holds a
code passes. An agent's own `moxi launcher answer ID yes --said WORDS` passes, and the
launcher judges it.

**The approval watch.** The raw forms that stop, disable or take away services' approval
watch, naming its unit: `systemctl` `stop`, `disable`, `mask`, `kill`, `edit`, `revert`
or `set-property`; `launchctl` `unload`, `bootout`, `disable`, `remove` or `kill`;
`schtasks /delete`, `/end` and `/change ... /disable`; `Disable-ScheduledTask`,
`Unregister-ScheduledTask` and `Stop-ScheduledTask`. The watch's name is read from
services' store at the call; with no store there is nothing to refuse.

**What passes:** whatever else only stops, disables, lists or reads, and every plain
`moxi` command. A command word that is a relative path (`./batch`) is the agent's own program.

**What it reads.** turns' shell reader reads the command, as PowerShell for Claude's
`PowerShell`, Pi's `powershell` and Codex's `Bash` on Windows, as `sh` otherwise. Every
command is read from its command word (`command_word_index`); so is each substitution, each
script it hands a shell (`shell_scripts`), the command `xargs` or `find -exec` runs, and a
script file it runs (a file given to a shell, `source` or `.`, a `.ps1` file given to
`pwsh` with or without `-File`, or a command word that is a path ending in `.sh` or
`.ps1`), opened from the call's folder when its path is relative, up to
`SCRIPT_MAX_BYTES`, three levels deep at most (`SCRIPT_DEPTH`). An argument it can't read (a value, a substitution) counts as the
kind its verb could reach. A lookup that finds nothing reads as none.

Importing this module imports the standard library and services' own modules; turns'
API is loaded at the first read.
"""

from __future__ import annotations

import functools
import getpass
import os
import plistlib
import re
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: The guard's name in services' `GUARDS`, its id in turns, and the setting that turns it
#: on.
NAME = "schedule"
GUARD_ID = f"services.{NAME}"
#: The second guard's name and id: the same judge, for calls that only run a script file.
SCRIPTS_NAME = "schedule-scripts"
SCRIPTS_GUARD_ID = f"services.{SCRIPTS_NAME}"
SWITCH = "schedule_guard.enabled"
#: The calls the guard covers, per harness.
CALLS = {"claude": ("Bash", "Monitor", "PowerShell"), "codex": ("Bash",),
         "opencode": ("bash", "shell"), "pi": ("bash", "powershell")}
#: The judge's bound, in milliseconds (clamped to turns' `guards.max_wait_ms`).
DEADLINE_MS = 2000
#: How deep substitutions, handed scripts and script files are read.
SCRIPT_DEPTH = 3
#: The largest script, plist or `.reg` file the guard opens, in bytes.
SCRIPT_MAX_BYTES = 256 * 1024
#: Seconds the lookup of what triggers a unit may take.
LOOKUP_S = 1.0
#: The platform, as `sys.platform` names it, where Codex's shell call runs PowerShell.
WINDOWS = "win32"

# -- the texts ---------------------------------------------------------------------------

#: The refusal, filled with the form's kind and fix.
REFUSAL = ("Refused before it ran (schedule guard): this {kind}, and agents turn those on "
           "only as registered services, with the operator's approval. {fix}")
#: The kinds a refusal names.
TIMER = "turns on a timer"
JOB = "turns on a scheduled job"
LOGIN = "starts {name} at login"
EDIT = "changes a timer's definition"
#: The fix for a form services can't hold.
OPERATOR = "Moxi can't register this. Ask the operator to run it."
#: The fix for `at` and `batch`.
AT_FIX = ("If this is your own later wake-up, use your harness's in-session scheduler. "
          "Otherwise, " + OPERATOR)
BATCH_FIX = AT_FIX + " If it's your own script, run it by path (./batch)."
#: The refusal of an approval aim.
AIM = ("Refused before it ran (schedule guard): this would answer an approval request, "
       "and only the operator answers those. Put the block to them and wait.")
#: The refusal of a raw stop of the approval watch.
WATCH_REFUSAL = ("Refused before it ran (schedule guard): services keeps this timer, its "
                 "approval watch, while something is approved, and only the operator "
                 "stops it.")
#: The `moxi services` commands the fixes name.
ADD_TIMER = "moxi services add NAME --timer --every N|--at TIME -- PROGRAM ARGS"
ADD_DAEMON = "moxi services add NAME --enable -- PROGRAM ARGS"
EDIT_FIX = ("Change it through moxi services: remove its row and add it again with the new "
            "definition (`moxi services remove NAME`, then `moxi services add`), which asks "
            "the operator's approval.")


def services_fix(command: str) -> str:
    """The fix that names a `moxi services` command."""
    return (f"Run `{command}`. It prints what to put to the operator; once they approve, "
            "run it again.")


def text(kind: str, fix: str) -> str:
    """The refusal of a form of `kind`, with `fix`."""
    return REFUSAL.format(kind=kind, fix=fix)


# -- the pre-filter ----------------------------------------------------------------------

#: What turns' shell readers take out of a word before the judge names it: quotes, the
#: escapes of sh, PowerShell and cmd, the `$` of `$'...'`, and a line continuation.
_DROPS = r"""[\\'"`^$\r\n]*"""
#: What may stand between a command's words: anything but the operators that end a
#: command, and a line continuation; `_BETWEEN` is a run of them.
_GAP = r"(?:[^;&|\n]|\\\n)"
_BETWEEN = _GAP + "*?"


def _word(*names: str) -> str:
    """A pre-filter for these words, read as the judge reads them: any run of what the
    readers drop may stand between their letters. Its left edge leaves out `=`, so
    `--grep=crontab` isn't one."""
    choices = "|".join(_DROPS.join(re.escape(c) for c in name) for name in names)
    return rf"(?:^|[^A-Za-z0-9_=-])(?:{choices})(?:[.]exe)?(?=$|[^A-Za-z0-9_-])"


def _pair(command: Sequence[str], verbs: Sequence[str]) -> str:
    """A pre-filter for a word of `command`, then one of `verbs` in the same command.
    The gap stops where the command's word comes again, which reads the rest itself, so
    each stretch is read once and the time grows with the text and no faster. It doesn't
    stop where a verb begins inside that word (`systemct'l'ink`), so it passes every text
    an unstopped gap passes."""
    first, then = _word(*command), _word(*verbs)
    inside = "|".join(_DROPS.join(re.escape(c) for c in name[:n])
                      for name in command for n in range(1, len(name) + 1))
    stop = rf"(?={first})(?!(?:^|[^A-Za-z0-9_=-])(?:{inside}){_DROPS}{then})"
    return first + rf"(?:(?!{stop}){_GAP})*?" + then


def _all(*groups: Sequence[str]) -> str:
    """A pre-filter for a text that holds a word of each group, in any order and anywhere:
    for words the judge reads together across quotes and operators. Each group is looked
    for once from the text's start, so the time grows with the text and no faster."""
    first, *others = groups
    return "^" + "".join(rf"(?=[\s\S]*{_word(*words)})" for words in others) + \
        r"[\s\S]*" + _word(*first)


def _spelled(*names: str) -> str:
    return "(?:" + "|".join(_DROPS.join(re.escape(c) for c in name) for name in names) + ")"


#: The words turns' reader looks past to the command word, and `xargs`, which the judge
#: does: what follows one, its own flags included, may be the command.
_PREFIXES = ("if", "then", "elif", "else", "while", "until", "do", "time", "coproc", "sudo",
             "doas", "env", "nohup", "builtin", "exec", "command", "nice", "timeout",
             "setsid", "stdbuf", "xargs")
#: Where a command may start: the text's start, after an operator, a bracket, a line's
#: end, `!`, PowerShell's `$x = `, `find -exec`, or the quote after a shell's `-c`.
_START = (r"(?:^|[;&|(){}`!\r\n]|=[ \t]|-(?:exec|execdir|ok|okdir)[ \t]"
          r"|-\w*c\w*[ \t]*[$]?['\"])[ \t]*")
#: Assignments and redirects before a command word.
_BEFORE = (r"""(?:(?:[A-Za-z_]\w*=(?:[^\s;&|"']|"[^"]*"|'[^']*')*"""
           r"|[0-9]*[<>]+&?[ \t]*[^\s;&|]+)[ \t]+)*")
_PATH_BEFORE = r"""(?:[^\s;&|()'"`]*[/\\])?"""


#: The approval channels a program may not be handed: `moxi`, a module's word, then one of
#: its verbs. The pre-filter's parts and the judge's `_APPROVE` are made from it.
_APPROVAL_AIMS = (
    ("launcher", ("answer",)),
    ("services", ("approve", "decline")),
)


def _aim_part(module: str, verbs: Sequence[str]) -> str:
    """A pre-filter for `module` followed by one of `verbs`, options allowed between, in a
    text that holds `moxi`. Read from the text's start once, so it takes no longer than
    `_pair` does."""
    return "^" + rf"(?=[\s\S]*{_word('moxi')})" + r"[\s\S]*" + _pair([module], verbs)


def _command_word(*names: str) -> str:
    """A pre-filter for these words where a command may start, past assignments,
    redirects, `_PREFIXES` and a folder. A script an `echo` pipes to a shell isn't seen
    here; the second guard reads that call."""
    lead = r"""[\\'"^$]*""" + _PATH_BEFORE + r"""[\\'"`^$]*"""
    return (_START + _BEFORE + rf"(?:{lead}{_spelled(*_PREFIXES)}[ \t](?:[^;&|\n]*?[ \t])?)?"
            + lead + _spelled(*names) + r"(?=$|[^A-Za-z0-9_-])")


#: The pre-filter's parts; `MATCH` joins them, read case-blind.
MATCH_PARTS = (
    _pair(["systemctl"], ["enable", "reenable", "start", "restart", "reload-or-restart",
                          "link", "add-wants", "add-requires", "preset", "preset-all",
                          "isolate", "edit", "set-property", "revert"]),
    _word("systemd-run") + _BETWEEN + r"--(?:on-|timer-property)",
    _command_word("at", "batch", "crontab"),
    _all(["cmd"], ["at", "batch", "crontab"]),          # cmd's /c and /k start a command
    _word("busctl", "dbus-send", "gdbus", "qdbus") + _BETWEEN + "systemd1",
    _pair(["loginctl"], ["enable-linger"]),
    _pair(["launchctl"], ["load", "bootstrap", "enable", "submit"]),
    _pair(["brew"], ["services"]),
    _pair(["schtasks"], ["create", "change"]),
    _word("register-scheduledtask", "enable-scheduledtask", "set-scheduledtask",
          "register-scheduledjob", "new-service", "set-service", "new-itemproperty",
          "set-itemproperty"),
    _pair(["reg"], ["add", "import"]),
    _pair(["sc"], ["config", "create"]),
    # services' words also anywhere, in any order.
    _all(["moxi"], ["services"], ["approve", "decline"]),
    *(_aim_part(module, verbs) for module, verbs in _APPROVAL_AIMS),
    _all(["tmux"], ["send-keys", "send", "set-buffer", "setb", "load-buffer", "loadb",
                    "paste-buffer", "pasteb"]),
    _all(["screen"], ["stuff"]),
    _all(["wezterm", "kitty", "kitten"], ["send-text"]),
    _all(["xdotool", "ydotool"], ["type"]),
    _all(["osascript"], ["keystroke"]),
    _word("wtype", "sendkeys"),
    # A stop of the approval watch, which only a text naming its unit can be.
    r"^(?=[\s\S]*" + _spelled("services") + _DROPS + r"[.\-]" + _DROPS
    + _spelled("approvals") + r")[\s\S]*" + _word(
        "systemctl", "launchctl", "schtasks", "disable-scheduledtask",
        "unregister-scheduledtask", "stop-scheduledtask"),
)
MATCH = "|".join(MATCH_PARTS)
#: The second guard's pre-filter, read case-blind: a word ending in `sh` (`bash`, `x.sh`,
#: `pwsh`), `source`, `ps1`, or a dot and a blank, so a call that may run a script file.
SCRIPT_MATCH = r"sh\b|source|ps1|\.\s"


# -- the judge ---------------------------------------------------------------------------

def judge(call: Any) -> Any:
    """turns' judge for `services.schedule`: None, or turns' `Deny(reason)`."""
    reason = decide(call)
    if reason is None:
        return None
    from moxi import modules

    return modules.load("turns").api.Deny(reason)


def judge_scripts(call: Any) -> Any:
    """turns' judge for `services.schedule-scripts`: None for a call `MATCH` takes, which
    `services.schedule` judges, else `judge`'s answer."""
    command = _command_of(call)
    if command is None or _match().search(command):
        return None
    return judge(call)


@functools.cache
def _match() -> re.Pattern:
    """`MATCH` as turns' guard runner reads it."""
    return re.compile(MATCH, re.ASCII | re.IGNORECASE)


def _command_of(call: Any) -> str | None:
    """The shell command of a tool call, or None when it has none."""
    tool_input = getattr(call, "input", None)
    command = tool_input.get("command") if isinstance(tool_input, Mapping) else None
    return command if isinstance(command, str) else None


def decide(call: Any, *, system: str | None = None) -> str | None:
    """The refusal for `call`, or None to let it run. `system` is the platform as
    `sys.platform` names it, this one's when None."""
    tool, harness = getattr(call, "tool", None), getattr(call, "harness", None)
    if tool not in CALLS.get(harness, ()):
        return None
    command = _command_of(call)
    if command is None:
        return None
    cwd = getattr(call, "cwd", None)
    return refusal(command, dialect=shell_dialect(harness, tool, system=system),
                   cwd=cwd if isinstance(cwd, str) else None)


def shell_dialect(harness: str, tool: str, *, system: str | None = None) -> str:
    """`powershell` for Claude's `PowerShell`, Pi's `powershell` and Codex's `Bash` on
    Windows; `sh` otherwise."""
    system = system or sys.platform
    if (tool == "PowerShell" or (harness == "pi" and tool == "powershell")
            or (harness == "codex" and system == WINDOWS)):
        return "powershell"
    return "sh"


def refusal(command: str, *, dialect: str = "sh", cwd: str | None = None,
            codes: set[str] | None = None, rows: list | None = None,
            watch: str | None = None) -> str | None:
    """The refusal for `command` read in `dialect`, or None. `cwd` is the folder a
    relative path is opened from (none: such a file isn't opened). `codes`, `rows` and
    `watch` stand in for the waiting codes, the user rows and the approval watch's name
    in services' store."""
    return _Reader(cwd, codes, rows, watch).read(command, dialect, SCRIPT_DEPTH)


#: A read of the store not made yet.
_UNSET = object()


def _turns() -> Any:
    from moxi import modules

    return modules.load("turns").api


#: Characters that make a word a value the guard can't read: a substitution's NUL, a
#: value, a backtick and a glob.
_UNREAD = frozenset("\0$`*?[")


def _unread(word: str) -> bool:
    return any(c in _UNREAD for c in word)


def _program(word: str) -> str | None:
    """The program a command word names, in lower case without `.exe`; None for a
    relative path, which is the agent's own program."""
    if _unread(word):
        return None
    norm = word.replace("\\", "/")
    if "/" in norm and not (norm.startswith("/") or norm.startswith("~")
                            or re.match(r"^[A-Za-z]:/", norm)):
        return None
    base = norm.rsplit("/", 1)[-1].casefold()
    return base[:-4] if base.endswith(".exe") else base


@dataclass(frozen=True)
class _Command:
    """One command's words as texts, from its command word on, and the words before."""

    words: tuple[str, ...]
    before: tuple[str, ...]
    dialect: str
    #: Every word's text and the text of each substitution in it, joined by blanks.
    said: str = ""

    @property
    def program(self) -> str | None:
        return _program(self.words[0]) if self.words else None

    @property
    def rest(self) -> tuple[str, ...]:
        return self.words[1:]

    @property
    def root(self) -> bool:
        """Whether `sudo` or `doas` runs it."""
        return any(_program(w) in ("sudo", "doas") for w in self.before)


class _Reader:
    """One call's read: its folder, and the store's codes and rows once asked for."""

    def __init__(self, cwd: str | None, codes: set[str] | None,
                 rows: list | None, watch: object = None) -> None:
        self.cwd = cwd
        self._codes = codes
        self._rows = rows
        self._watch = _UNSET if watch is None else watch

    # -- the store -----------------------------------------------------------------------

    def codes(self) -> list[list[str]]:
        """Each waiting request's code as its words. A store that can't be read raises,
        so the call is refused as one the guard couldn't check."""
        if self._codes is None:
            from . import store

            self._codes = store.read_waiting_codes()
        from .approvals import words_of

        return [words_of(code) for code in self._codes if words_of(code)]

    def rows(self) -> list:
        if self._rows is None:
            try:
                from . import store

                self._rows = store.read_rows()
            except Exception:  # noqa: BLE001 - a lookup that fails finds nothing
                self._rows = []
        return self._rows

    def watch_name(self) -> str | None:
        """The approval watch's name, read from the store now; None with no store, one
        that can't be read, or one that holds none."""
        if self._watch is _UNSET:
            try:
                from . import store

                found = store.read_watch()
                self._watch = None if found is None else found.name
            except Exception:  # noqa: BLE001 - a store that can't be read refuses nothing
                self._watch = None
        return self._watch

    def names_watch(self, word: str) -> bool:
        """Whether `word` names the approval watch's unit: its systemd unit, launchd
        label (or plist), or Task Scheduler task, with or without this home's tag."""
        name = self.watch_name()
        if not name or _unread(word):
            return False
        last = re.split(r"[\\/]", word.casefold().rstrip("\\/"))[-1]
        for suffix in (".timer", ".service", ".plist"):
            last = last.removesuffix(suffix)
        return re.fullmatch(rf"(?:moxi[-.](?:\S+[-.])?)?services[-.]{re.escape(name.casefold())}",
                            last) is not None

    def watch_stop(self, words: Sequence[str]) -> str | None:
        """`WATCH_REFUSAL` when one of `words` names the approval watch's unit."""
        return WATCH_REFUSAL if any(self.names_watch(w) for w in words) else None

    def held(self, unit: str, *, windows: bool = False) -> str | None:
        """The name of the user row that holds `unit`, or None."""
        want = unit.casefold() if windows else unit
        for row in self.rows():
            try:
                if row.form == "adopted":
                    found = (row.unit,)
                else:
                    from . import state

                    found = state.unit_ids(row)
            except Exception:  # noqa: BLE001 - a lookup that fails finds nothing
                continue
            if any((u.casefold() if windows else u) == want for u in found if u):
                return row.name
        return None

    # -- reading -------------------------------------------------------------------------

    def read(self, text_: str, dialect: str, depth: int) -> str | None:
        turns = _turns()
        shell = turns.read_shell(text_, dialect=dialect)
        scripts = turns.shell_scripts(shell, dialect=dialect) if depth > 0 else ()
        for index, command in enumerate(shell.commands):
            at = turns.command_word_index(command, dialect=dialect)
            if at is not None:
                said = " ".join(part for w in command.words[at:]
                                for part in (w.text, *w.subs))
                found = _Command(tuple(w.text for w in command.words[at:]),
                                 tuple(w.text for w in command.words[:at]), dialect, said)
                if (reason := self.command(found, depth)) is not None:
                    return reason
            if depth <= 0:
                continue
            for sub in _subs(command):
                if (reason := self.read(sub, dialect, depth - 1)) is not None:
                    return reason
            for script in scripts:
                if script.command_index == index and \
                        (reason := self.read(script.text, script.dialect, depth - 1)):
                    return reason
        return None

    def command(self, cmd: _Command, depth: int) -> str | None:
        """The refusal for one command, or None."""
        if not cmd.words:
            return None
        if (reason := self.aim(cmd)) is not None:
            return reason
        program = cmd.program
        form = _FORMS.get(program or "")
        if form is not None and (reason := form(self, cmd)) is not None:
            return reason
        if depth <= 0:
            return None
        handed = _handed(program, cmd.rest)
        if handed:
            return self.command(_Command(tuple(handed), (), cmd.dialect), depth - 1)
        script = _script_file(program, cmd.words, cmd.dialect)
        if script is not None:
            path, dialect = script
            if dialect == "powershell":
                path = path.replace("\\", "/")  # pwsh takes either on every system
            return self.open_script(path, dialect, depth)
        return None

    def open_script(self, path_text: str, dialect: str, depth: int) -> str | None:
        data = self.open(path_text)
        if data is None:
            return None
        # A script saved with Windows line ends reads the same.
        script = data.decode("utf-8", "replace").replace("\r\n", "\n")
        return self.read(script, dialect, depth - 1)

    def path(self, path_text: str) -> Path | None:
        if _unread(path_text):
            return None
        path = Path(os.path.expanduser(path_text) if path_text.startswith("~") else path_text)
        if not path.is_absolute():
            if not self.cwd:
                return None
            path = Path(self.cwd) / path
        return path

    def open(self, path_text: str) -> bytes | None:
        """The bytes of the file `path_text` names, or None when it can't be read."""
        path = self.path(path_text)
        if path is None:
            return None
        try:
            if not path.is_file():
                return None
            with path.open("rb") as fh:
                data = fh.read(SCRIPT_MAX_BYTES + 1)
        except OSError:
            return None
        return None if len(data) > SCRIPT_MAX_BYTES else data

    # -- approval aims -------------------------------------------------------------------

    def aim(self, cmd: _Command) -> str | None:
        program = cmd.program
        joined = cmd.said or " ".join(cmd.words)
        if program in HANDERS and _aims_at(joined):
            return AIM
        if program == "moxi" and any(_program(w) in _DETACHERS for w in cmd.before) \
                and _aims_at(joined):
            return AIM
        if _typing(program, cmd.words):
            if _aims_at(joined):
                return AIM
            found = _words_of(joined)
            for code in self.codes():
                span = len(code)
                if any(found[i:i + span] == code for i in range(len(found) - span + 1)):
                    return AIM
        return None

    # -- systemd -------------------------------------------------------------------------

    def systemctl(self, cmd: _Command) -> str | None:
        flags, operands = _options(cmd.rest, _SYSTEMCTL_VALUED, _SYSTEMCTL_SHORT_VALUED)
        if not operands:
            return None
        verb, units = operands[0], operands[1:]
        if verb in _WATCH_SYSTEMCTL and (reason := self.watch_stop(units)) is not None:
            return reason
        if _unread(verb):
            kind, unit = TIMER, None
        elif verb in _TIMER_VERBS or verb in _EDIT_VERBS:
            kind, unit = self._systemd_kind(verb, units, flags)
            if kind is None:
                return None
        else:
            return None
        used = {flag for flag, _ in flags}
        if ("--user" not in used or used & {"--system", "--global", "-H", "--host", "-M",
                                            "--machine"} or cmd.root):
            return text(LOGIN.format(name=unit) if kind == LOGIN else kind, OPERATOR)
        if kind == EDIT:
            return text(EDIT, EDIT_FIX)
        if kind == LOGIN:
            held = self.held(unit) if unit else None
            fix = (f"moxi services enable {held}" if held
                   else f"moxi services add NAME --unit {unit or 'X'} --enable")
            return text(LOGIN.format(name=unit or "a unit"), services_fix(fix))
        held = self.held(unit) if unit else None
        fix = (f"moxi services enable {held}" if held
               else f"moxi services add NAME --unit {unit or 'X.timer'} --enable")
        return text(TIMER, services_fix(fix))

    def _systemd_kind(self, verb: str, units: Sequence[str],
                      flags: Sequence[tuple[str, str | None]]) -> tuple[str | None, str | None]:
        """The kind of a turn-on or edit verb on `units`, and the unit to name."""
        if verb == "add-wants" or verb == "add-requires":
            target, units = (units[0] if units else ""), units[1:]
            if not target or _unread(target) or target.endswith(".target"):
                return TIMER, None
        if verb == "preset-all" and not units:
            return TIMER, None
        if verb in _EDIT_VERBS:
            for unit in units:
                if unit.startswith("-"):
                    continue
                if _unread(unit) or unit.endswith(".timer") or self.triggered(unit, flags):
                    return EDIT, unit
            return None, None
        for unit in units:
            if _unread(unit) or unit.endswith((".timer", ".target")):
                return TIMER, (None if _unread(unit) else unit)
        if verb in _LOGIN_VERBS:
            named = [u for u in units if not u.startswith("-")]
            return (LOGIN, named[0]) if named else (None, None)
        return None, None

    def triggered(self, unit: str, flags: Sequence[tuple[str, str | None]]) -> bool:
        """Whether a timer triggers `unit`, as systemd says now; no when it can't say."""
        scope = ["--user"] if any(flag == "--user" for flag, _ in flags) else []
        return _triggered_by(unit, scope)

    def systemd_run(self, cmd: _Command) -> str | None:
        flags, _ = _options(cmd.rest, _SYSTEMD_RUN_VALUED, _SYSTEMD_RUN_SHORT_VALUED,
                            stop_at_operand=True)
        used = {flag for flag, _ in flags}
        if not any(flag.startswith("--on-") or flag == "--timer-property" for flag in used):
            return None
        if "--user" not in used or used & {"--system", "-H", "--host", "-M", "--machine"} \
                or cmd.root:
            return text(TIMER, OPERATOR)
        return text(TIMER, services_fix(ADD_TIMER))

    def dbus(self, cmd: _Command) -> str | None:
        joined = " ".join(cmd.rest)
        if "systemd1" not in joined.casefold():
            return None
        if _DBUS_METHODS.search(joined) or _unread(joined):
            return text(TIMER, "Turn timers on through moxi services: "
                        + services_fix("moxi services add NAME --unit X.timer --enable"))
        return None

    def loginctl(self, cmd: _Command) -> str | None:
        if any(w == "enable-linger" for w in cmd.rest):
            return text(LOGIN.format(name="your user's services"), OPERATOR)
        return None

    # -- cron and at ---------------------------------------------------------------------

    def crontab(self, cmd: _Command) -> str | None:
        letters: set[str] = set()
        operands: list[str] = []
        rest = list(cmd.rest)
        index = 0
        while index < len(rest):
            word = rest[index]
            if word.startswith("-") and len(word) > 1:
                for at, letter in enumerate(word[1:], start=2):
                    letters.add(letter)
                    if letter == "u":
                        if not word[at:]:
                            index += 1
                        break
            else:
                operands.append(word)
            index += 1
        if (letters & {"l", "r"}) and not (letters & {"e"}) and not operands:
            return None
        return text(JOB, services_fix(ADD_TIMER))

    def at(self, cmd: _Command) -> str | None:
        for word in cmd.rest:
            if word.startswith("-") and len(word) > 1 and set(word[1:]) & set("lcrd"):
                return None
        return text(JOB, AT_FIX)

    def batch(self, cmd: _Command) -> str | None:
        return text(JOB, BATCH_FIX)

    # -- launchd -------------------------------------------------------------------------

    def launchctl(self, cmd: _Command) -> str | None:
        operands = [w for w in cmd.rest if not w.startswith("-")]
        if not operands:
            return None
        verb = operands[0]
        if verb in _WATCH_LAUNCHCTL and (reason := self.watch_stop(operands[1:])) is not None:
            return reason
        if verb == "submit":
            return text(TIMER, services_fix(ADD_TIMER))
        if verb == "enable":
            target = operands[1] if len(operands) > 1 else ""
            if target.startswith("system") or cmd.root:
                return text(TIMER, OPERATOR)
            label = target.rsplit("/", 1)[-1] if target and not _unread(target) else "LABEL"
            held = self.held(label)
            return text(TIMER, services_fix(
                f"moxi services enable {held}" if held
                else f"moxi services add NAME --unit {label} --timer --enable"))
        if verb not in ("load", "bootstrap"):
            return None
        paths = operands[1:]
        if verb == "bootstrap":
            domain, paths = (paths[0] if paths else ""), paths[1:]
            if domain.startswith("system"):
                return self._launchd_each(paths, operator=True)
        flags = cmd.rest
        if any(flags[i] in ("-D", "-S") and i + 1 < len(flags)
               and flags[i + 1].casefold() in ("system", "local", "network", "all")
               for i in range(len(flags))):
            return self._launchd_each(paths, operator=True)
        return self._launchd_each(paths, operator=cmd.root)

    def _launchd_each(self, paths: Sequence[str], *, operator: bool) -> str | None:
        for path_text in paths:
            reason = self._plist(path_text, operator=operator)
            if reason is not None:
                return reason
        return None

    def _plist(self, path_text: str, *, operator: bool) -> str | None:
        data = self.open(path_text)
        found: Any = None
        if data is not None:
            try:
                found = plistlib.loads(data)
            except Exception:  # noqa: BLE001 - a plist that can't be read is a timer
                found = None
        if not isinstance(found, dict):
            return text(TIMER, OPERATOR if operator else services_fix(ADD_TIMER))
        label = found.get("Label") if isinstance(found.get("Label"), str) else None
        if any(key in found for key in _LAUNCHD_SCHEDULE):
            kind = TIMER
        elif found.get("RunAtLoad") or found.get("KeepAlive"):
            kind = LOGIN.format(name=label or Path(path_text).stem)
        else:
            return None
        path = self.path(path_text)
        agents = Path.home() / "Library" / "LaunchAgents"
        if operator or path is None or str(path).startswith(("/Library", "/System")):
            return text(kind, OPERATOR)
        try:
            own = path.resolve().parent == agents.resolve()
        except OSError:
            own = False
        if own and label:
            held = self.held(label)
            flag = " --timer" if kind == TIMER else ""
            return text(kind, services_fix(
                f"moxi services enable {held}" if held
                else f"moxi services add NAME --unit {label}{flag} --enable"))
        return text(kind, services_fix(ADD_TIMER if kind == TIMER else ADD_DAEMON))

    def brew(self, cmd: _Command) -> str | None:
        rest = [w for w in cmd.rest if not w.startswith("-")]
        if len(rest) >= 2 and rest[0] == "services" and rest[1] in ("start", "run",
                                                                      "restart"):
            name = rest[2] if len(rest) > 2 else "a Homebrew service"
            return text(LOGIN.format(name=name), OPERATOR)
        return None

    # -- Windows -------------------------------------------------------------------------

    def schtasks(self, cmd: _Command) -> str | None:
        options: dict[str, str | None] = {}
        rest = list(cmd.rest)
        for index, word in enumerate(rest):
            if word[:1] in ("/", "-") and len(word) > 1 and word.lstrip("/-")[:1].isalpha():
                value = rest[index + 1] if index + 1 < len(rest) else None
                options[word.lstrip("/-").casefold()] = value
        stops = ("delete" in options or "end" in options
                 or ("change" in options and "disable" in options))
        if stops and options.get("tn") and self.names_watch(options["tn"]):
            return WATCH_REFUSAL
        if "create" in options:
            kind = TIMER
        elif "change" in options:
            changed = set(options) - {"change", "tn"}
            if changed == {"disable"}:
                return None
            kind = TIMER if "enable" in changed else EDIT
        else:
            return None
        if "s" in options or _other_account(options.get("ru")):
            return text(kind, OPERATOR)
        task = options.get("tn")
        return text(kind, services_fix(self._task_fix(task)))

    def _task_fix(self, task: str | None) -> str:
        if task and not _unread(task):
            ref = task if task.startswith("\\") else "\\" + task
            held = self.held(ref, windows=True)
            if held:
                return f"moxi services enable {held}"
            return f"moxi services add NAME --unit {ref} --timer --enable"
        return ADD_TIMER

    def scheduled_task(self, cmd: _Command) -> str | None:
        params = _ps_params(cmd.rest)
        if _other_account(params.get("user")):
            return text(TIMER, OPERATOR)
        return text(TIMER, services_fix(self._task_fix(params.get("taskname"))))

    def scheduled_task_off(self, cmd: _Command) -> str | None:
        """`Disable-`, `Unregister-` and `Stop-ScheduledTask` of the approval watch."""
        params = _ps_params(cmd.rest)
        task = params.get("taskname") or params.get("")
        return self.watch_stop([task]) if task else None

    def reg(self, cmd: _Command) -> str | None:
        operands = [w for w in cmd.rest if not w.startswith(("/", "-"))]
        if not operands:
            return None
        verb = operands[0].casefold()
        if verb == "add":
            key = operands[1] if len(operands) > 1 else ""
            if not key or _unread(key) or _RUN_KEY.search(key.rstrip("\\")):
                return text(LOGIN.format(name="a program"), OPERATOR)
            return None
        if verb == "import":
            data = self.open(operands[1]) if len(operands) > 1 else None
            if data is None or _RUN_SECTION.search(_reg_text(data)):
                return text(LOGIN.format(name="a program"), OPERATOR)
        return None

    def item_property(self, cmd: _Command) -> str | None:
        params = _ps_params(cmd.rest)
        path = params.get("path") or params.get("literalpath") or params.get("")
        if path is None:
            return None
        if _unread(path) or _RUN_KEY.search(path.rstrip("\\")):
            return text(LOGIN.format(name=params.get("name") or "a program"), OPERATOR)
        return None

    def sc(self, cmd: _Command) -> str | None:
        if cmd.dialect == "powershell" and not cmd.words[0].casefold().endswith(".exe"):
            return None  # PowerShell's `sc` is Set-Content
        rest = list(cmd.rest)
        if not rest or rest[0].casefold() not in ("config", "create"):
            return None
        for index, word in enumerate(rest):
            low = word.casefold()
            if low.startswith("start="):
                value = low[len("start="):] or (rest[index + 1].casefold()
                                                 if index + 1 < len(rest) else "")
                if _unread(value) or value in ("auto", "delayed-auto"):
                    name = rest[1] if len(rest) > 1 else "a service"
                    return text(LOGIN.format(name=name), OPERATOR)
        return None

    def new_service(self, cmd: _Command) -> str | None:
        params = _ps_params(cmd.rest)
        return text(LOGIN.format(name=params.get("name") or params.get("") or "a service"),
                    OPERATOR)

    def set_service(self, cmd: _Command) -> str | None:
        params = _ps_params(cmd.rest)
        value = params.get("startuptype") or params.get("startmode")
        if value is None:
            return None
        if _unread(value) or value.casefold() in ("automatic", "automaticdelayedstart"):
            return text(LOGIN.format(name=params.get("name") or params.get("")
                                     or "a service"), OPERATOR)
        return None


_FORMS = {
    "at": _Reader.at,
    "batch": _Reader.batch,
    "brew": _Reader.brew,
    "busctl": _Reader.dbus,
    "crontab": _Reader.crontab,
    "dbus-send": _Reader.dbus,
    "disable-scheduledtask": _Reader.scheduled_task_off,
    "enable-scheduledtask": _Reader.scheduled_task,
    "gdbus": _Reader.dbus,
    "launchctl": _Reader.launchctl,
    "loginctl": _Reader.loginctl,
    "new-itemproperty": _Reader.item_property,
    "new-service": _Reader.new_service,
    "qdbus": _Reader.dbus,
    "reg": _Reader.reg,
    "register-scheduledjob": _Reader.scheduled_task,
    "register-scheduledtask": _Reader.scheduled_task,
    "sc": _Reader.sc,
    "schtasks": _Reader.schtasks,
    "set-itemproperty": _Reader.item_property,
    "set-scheduledtask": _Reader.scheduled_task,
    "set-service": _Reader.set_service,
    "stop-scheduledtask": _Reader.scheduled_task_off,
    "systemctl": _Reader.systemctl,
    "systemd-run": _Reader.systemd_run,
    "unregister-scheduledtask": _Reader.scheduled_task_off,
}
#: The verbs whose naming of the approval watch's unit is refused.
_WATCH_SYSTEMCTL = frozenset({"disable", "edit", "kill", "mask", "revert", "set-property",
                              "stop"})
_WATCH_LAUNCHCTL = frozenset({"bootout", "disable", "kill", "remove", "unload"})

#: systemctl's verbs that turn a unit on or add it to what starts; those of them that
#: make a unit start at login; and those that change a unit's definition.
_TIMER_VERBS = frozenset({"enable", "reenable", "start", "restart", "reload-or-restart",
                          "link", "add-wants", "add-requires", "preset", "preset-all",
                          "isolate"})
_LOGIN_VERBS = frozenset({"enable", "reenable", "link", "add-wants", "preset"})
_EDIT_VERBS = frozenset({"edit", "set-property", "revert"})
#: systemctl's options that take a value, long and short.
_SYSTEMCTL_VALUED = frozenset({
    "--type", "--property", "--state", "--job-mode", "--kill-whom", "--kill-value",
    "--signal", "--what", "--host", "--machine", "--lines", "--output", "--root",
    "--image", "--image-policy", "--when", "--message", "--timestamp", "--drop-in",
    "--preset-mode", "--check-inhibitors", "--boot-loader-menu", "--boot-loader-entry",
    "--reboot-argument", "--legend"})
_SYSTEMCTL_SHORT_VALUED = frozenset("tpPsHMno")
#: systemd-run's options that take a value, long and short.
_SYSTEMD_RUN_VALUED = frozenset({
    "--unit", "--property", "--description", "--slice", "--service-type", "--uid",
    "--gid", "--nice", "--working-directory", "--setenv", "--host", "--machine",
    "--on-active", "--on-boot", "--on-startup", "--on-unit-active",
    "--on-unit-inactive", "--on-calendar", "--on-clock-change", "--on-timezone-change",
    "--timer-property", "--path-property", "--socket-property", "--expand-environment",
    "--background", "--json", "--capsule"})
_SYSTEMD_RUN_SHORT_VALUED = frozenset("upEHMD")
#: The D-Bus methods of `org.freedesktop.systemd1` that turn a unit on.
_DBUS_METHODS = re.compile(
    r"\b(?:EnableUnitFiles\w*|ReenableUnitFiles|LinkUnitFiles|PresetUnitFiles\w*|"
    r"PresetAllUnitFiles|AddDependencyUnitFiles|StartUnit\w*|RestartUnit|"
    r"ReloadOrRestartUnit|StartTransientUnit|EnqueueUnitJob)\b", re.IGNORECASE)
#: The plist keys that schedule a launchd job.
_LAUNCHD_SCHEDULE = ("StartInterval", "StartCalendarInterval", "WatchPaths",
                     "QueueDirectories", "StartOnMount", "LaunchEvents")
#: A registry key that runs programs at login, and a `.reg` file's section naming one.
_RUN_KEY = re.compile(r"\\Run(?:Once)?$", re.IGNORECASE)
_RUN_SECTION = re.compile(r"^\s*\[-?[^\]\r\n]*\\Run(?:Once)?\]\s*$",
                          re.IGNORECASE | re.MULTILINE)

#: Programs that hand a command on: to a new terminal, another machine, a unit, or away
#: from the caller's terminal.
HANDERS = frozenset({"abduco", "doas", "dtach", "expect", "nohup", "screen", "script",
                     "setsid", "ssh", "su", "sudo", "systemd-run", "tmux", "unbuffer"})
#: Words before a command word that run it away from the caller's terminal.
_DETACHERS = frozenset({"doas", "nohup", "setsid", "sudo"})
#: An approval aim in a command's text: `moxi` and an entry of `_APPROVAL_AIMS`, in order.
_APPROVE = re.compile(
    r"\bmoxi(?:\.exe)?\b" + _BETWEEN + r"\b(?:" + "|".join(
        rf"{re.escape(module)}\b{_BETWEEN}\b(?:{'|'.join(map(re.escape, verbs))})"
        for module, verbs in _APPROVAL_AIMS) + r")\b",
    re.IGNORECASE)
#: The quotes and escapes a word's text may still hold from a script handed on in it.
_QUOTES = re.compile(r"""[\\'"`^]""")


def _aims_at(text_: str) -> bool:
    """Whether `text_` holds an approval aim, read as it is or with its quotes taken out."""
    return _APPROVE.search(text_) is not None or \
        _APPROVE.search(_QUOTES.sub("", text_)) is not None


#: tmux's commands that put text into a pane, with their short names.
_TMUX_TYPING = frozenset({"send-keys", "send", "set-buffer", "setb", "load-buffer",
                          "loadb", "paste-buffer", "pasteb"})


def _typing(program: str | None, words: Sequence[str]) -> bool:
    """Whether a command types into a terminal."""
    rest = [w.casefold() for w in words[1:]]
    if program == "tmux":
        return any(w in _TMUX_TYPING for w in rest)
    if program == "screen":
        return "-x" in rest and "stuff" in rest
    if program in ("wezterm", "kitty", "kitten"):
        return "send-text" in rest
    if program in ("xdotool", "ydotool"):
        return "type" in rest
    if program == "wtype":
        return True
    if program == "osascript":
        return "keystroke" in " ".join(rest)
    return any("sendkeys" in w.casefold() for w in words)


def _words_of(text_: str) -> list[str]:
    from .approvals import words_of

    return words_of(text_)


def _subs(command: Any) -> Iterator[str]:
    """The text of each substitution in `command`: in its words, in its redirects' targets
    and in an unquoted heredoc's body."""
    for word in command.words:
        yield from word.subs
    for redirect in command.redirects:
        yield from redirect.subs
        if redirect.target is not None:
            yield from redirect.target.subs


def _options(words: Sequence[str], valued: frozenset[str], short_valued: frozenset[str],
             *, stop_at_operand: bool = False) \
        -> tuple[list[tuple[str, str | None]], list[str]]:
    """A command's options, each with its value or None, and its operands."""
    flags: list[tuple[str, str | None]] = []
    operands: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        if word == "--":
            operands.extend(words[index + 1:])
            break
        if word.startswith("--"):
            flag, equals, value = word.partition("=")
            if flag in valued and not equals:
                index += 1
                value = words[index] if index < len(words) else ""
            flags.append((flag, value if flag in valued or equals else None))
        elif word.startswith("-") and len(word) > 1:
            for at, letter in enumerate(word[1:], start=2):
                if letter in short_valued:
                    value = word[at:]
                    if not value:
                        index += 1
                        value = words[index] if index < len(words) else ""
                    flags.append((f"-{letter}", value))
                    break
                flags.append((f"-{letter}", None))
        else:
            if stop_at_operand:
                operands.extend(words[index:])
                break
            operands.append(word)
        index += 1
    return flags, operands


#: The parameters of the cmdlets read here that take no value.
_PS_SWITCHES = ("asjob", "confirm", "debug", "force", "passthru", "usetransaction", "verbose",
                "whatif")


def _ps_switch(name: str) -> bool:
    """Whether a parameter, in lower case and maybe shortened, takes no value."""
    return name in ("cf", "db", "vb", "wi") or (
        len(name) > 1 and any(s.startswith(name) for s in _PS_SWITCHES))


def _ps_params(words: Sequence[str]) -> dict[str, str]:
    """A PowerShell cmdlet's named parameters, by lower-case name, and its first
    positional value under ``""``. A parameter may be shortened; a switch (`-Force`)
    takes no value."""
    full = ("taskname", "taskpath", "user", "path", "literalpath", "name", "startuptype",
            "startmode")
    found: dict[str, str] = {}
    index = 0
    while index < len(words):
        word = words[index]
        if word.startswith("-") and len(word) > 1 and word[1:2].isalpha():
            name, colon, value = word[1:].partition(":")
            name = name.casefold()
            match = next((f for f in full if f == name), None) or \
                next((f for f in full if f.startswith(name)), name)
            if not colon and match not in full and _ps_switch(name):
                index += 1
                continue
            if not colon:
                index += 1
                value = words[index] if index < len(words) else ""
            found.setdefault(match, value)
        else:
            found.setdefault("", word)
        index += 1
    return found


def _other_account(user: str | None) -> bool:
    """Whether a task runs as an account other than the caller's."""
    if user is None:
        return False
    if _unread(user):
        return True
    try:
        own = getpass.getuser().casefold()
    except Exception:  # noqa: BLE001 - an unknown caller makes every account another
        return True
    return user.replace("/", "\\").rsplit("\\", 1)[-1].casefold() != own


def _reg_text(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    return data.decode("utf-8", "replace")


def _triggered_by(unit: str, scope: Sequence[str]) -> bool:
    """Whether systemd says a timer triggers `unit`; no when it can't be asked."""
    try:
        done = subprocess.run(["systemctl", *scope, "show", "--property=TriggeredBy",
                               "--value", "--", unit], capture_output=True, text=True,
                              timeout=LOOKUP_S, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0 and ".timer" in done.stdout


#: xargs' short options that take a value.
_XARGS_VALUED = frozenset("adEILPns")


def _handed(program: str | None, rest: Sequence[str]) -> list[str]:
    """The command `xargs` or `find -exec` runs, as words; none for any other. The words
    they add at run time read as one word that can't be read (a NUL)."""
    if program == "xargs":
        index = 0
        while index < len(rest):
            word = rest[index]
            if word == "--":
                return [*rest[index + 1:], "\0"]
            if not word.startswith("-") or word == "-":
                return [*rest[index:], "\0"]
            if not word.startswith("--") and word[1:2] in _XARGS_VALUED and len(word) == 2:
                index += 1
            index += 1
        return []
    if program == "find":
        for index, word in enumerate(rest):
            if word in ("-exec", "-execdir", "-ok", "-okdir"):
                tail = list(rest[index + 1:])
                tail = ["\0" if item == "{}" else item for item in tail]
                for end, item in enumerate(tail):
                    if item in (";", "+"):
                        return tail[:end]
                return tail
    return []


#: The `sh`-family shells a script file is given to, and PowerShell's two names.
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "mksh", "ash"})
_POWERSHELLS = frozenset({"pwsh", "powershell"})


def _script_file(program: str | None, words: Sequence[str],
                 dialect: str) -> tuple[str, str] | None:
    """The script file a command runs, and the dialect to read it in, or None."""
    rest = list(words[1:])
    if program in _SHELLS:
        index = 0
        while index < len(rest):
            word = rest[index]
            if word == "--":
                index += 1
                break
            if word in ("--rcfile", "--init-file"):
                index += 2
                continue
            if word.startswith("--"):
                index += 1
                continue
            if word[:1] in ("-", "+") and len(word) > 1:
                if "c" in word[1:] or "s" in word[1:]:
                    return None  # a script argument or the shell's input: not a file
                index += 2 if word[-1] in ("o", "O") else 1
                continue
            break
        return (rest[index], "sh") if index < len(rest) else None
    if program in ("source", ".") and dialect == "sh":
        return (rest[0], "sh") if rest else None
    if program in _POWERSHELLS:
        for index, word in enumerate(rest[:-1]):
            option = word.lstrip("-/").casefold()
            if word[:1] in ("-", "/") and option and "file".startswith(option):
                return rest[index + 1], "powershell"
        for word in rest:
            option = word.lstrip("-/").casefold()
            if word[:1] == "-" and option and "command".startswith(option):
                return None  # what follows is a command, which turns' reader hands on
            if word[:1] != "-" and word.casefold().endswith(".ps1"):
                return word, "powershell"
        return None
    first = words[0].casefold() if words else ""
    if "/" not in first and "\\" not in first:
        return None  # a bare name is found on PATH, not in the call's folder
    if first.endswith(".sh"):
        return words[0], "sh"
    if first.endswith(".ps1"):
        return words[0], "powershell"
    return None


__all__ = ["AIM", "CALLS", "DEADLINE_MS", "GUARD_ID", "HANDERS", "MATCH", "OPERATOR",
           "REFUSAL", "SCRIPTS_GUARD_ID", "SCRIPT_MATCH", "SWITCH", "decide", "judge",
           "judge_scripts", "refusal", "shell_dialect", "text"]
