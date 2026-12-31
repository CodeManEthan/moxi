"""Whether an agent can send from its shell: `answer(harness, ...)`.

A launch gives an agent comms' six message tools only where it needs them. An agent
needs none when its shell can send any text with `moxi comms send` or `reply`, and can
make a words file in the folder comms names for one and send that with `--message-file`,
with nobody approving either. `answer` says, for one launch, whether that holds: yes
(`sends` True), no (False) or can't tell (None), with the reason in a few words. Only yes
leaves the tools off; no and can't tell turn them on (`Answer.needs_tools`).

The folder is `message_dir.unstamped_dir`'s for the launch's environment: the launcher's
scratch folder, else comms' own. Where nothing places one, the words file goes in the
working folder and the folder decides nothing. Every wrapper asks, also where the tools
aren't served: a launch that ends with no tools and no yes is stamped to write its words
files in its working folder (`session.stamp_message_file_dir`).

The launch's own flags and settings come first, as in the harness. The harness's saved
settings are read by the launcher (`moxi_launcher.api.saved_asking`, its interface 18,
loaded with `moxi.modules.load`), for the launch's working folder and with the
environment the harness gets. That reading judges nothing; this module does.

For every harness the tools are on when the reading isn't there (no launcher, an older
one, or one that fails), when it has anything in `unread`, and when the launch stamps a
tool limit (turns' `MOXI_TURNS_TOOLS`), whatever its list holds. No `moxi` script of
this install at all is can't tell; a `moxi` the agent's shell doesn't find turns nothing
on by itself, since the start text then names the full path.

* **Codex.** Off with `danger-full-access`, or `workspace-write` with its network opened,
  but on Windows, where Codex's sandbox keeps the agent's shell from comms' named pipe
  (`CODEX_WINDOWS_SANDBOX`). On with `read-only`, `workspace-write` with the network off,
  and a permission profile.
  comms' wrapper always passes a sandbox and its network, so saved values of these never
  count. In `workspace-write` the folder must be one of the launch's `writable_roots` or
  lie under one. On with an `ask` or `deny` rule of the tool `shell` whose pattern can be the
  start of the comms command (under the name the start text gives, or the base name of
  its path, or of a shell that calls it), under full access too and whatever `allow`
  stands beside it; a rule that plainly names another command doesn't count. On when the
  administrator's `requirements.toml` is there. The launch, user, system and possible
  project configs count when they switch the shell tool off (`features.shell_tool`) or
  hold a `shell_environment_policy` that can filter or replace the shell's comms
  environment. Unreadable layers and unread project rules also give tools.
* **Claude Code.** The mode is the last the launch passes (`--permission-mode`, or
  `--dangerously-skip-permissions` as `bypassPermissions`), else `permissions.defaultMode`
  of its `--settings`, else the first saved `mode`, else `default`. A project's own
  `bypassPermissions` is can't tell, since Claude Code passes over it there. Off only in
  `acceptEdits` and `bypassPermissions`, and on with any other mode, one this doesn't
  know, or a value that is no text; with a sandbox switched on in a saved file or the
  launch's settings; with an `ask` or `deny` rule, saved or the launch's
  (`--disallowedTools`, `--disallowed-tools`, `--settings`), that covers the shell tool
  (`Bash`, `PowerShell`) or `Write` or `Edit`, by name or by a wildcard (a shell rule that
  plainly names another command doesn't); with a `--tools` list that leaves out the shell
  or `Write`; with an agent named for the session (`--agent`, or `agent` in its settings),
  whose own tool list isn't read; with `--bare`, `--restricted` or `--setting-sources`,
  which change the tools or which saved files count; in `bypassPermissions` where a
  settings file holds `permissions.disableBypassPermissionsMode`; with any
  managed settings file that is there; with `--settings` that can't be read; on Windows
  unless the mode is `bypassPermissions`; and in `acceptEdits` when the command the start
  text names needs quotes. The last question is the folder's: `acceptEdits` writes there
  unasked only where it is one of the launch's own `--add-dir` folders or lies under one,
  and so does `bypassPermissions` where a saved file or the launch's `--settings` switch
  `permissions.blockWritesOutsideWorkingDirectories` on. `Answer.lacks_only_dir` says
  that nothing else is missing.
* **OpenCode.** On unless its `external_directory` rules allow the folder, which OpenCode
  asks about by itself (`_opencode_writes_in`), and nothing else asks or denies. On with
  an `ask` or `deny` rule for
  `*`, `bash`, `edit` or `write`, saved or in the launch's options, of no agent or of the
  agent the launch runs. That agent is the one the launch names, else the first `agent`
  value of the reading, else `build`; one that no rule names, but `build`, is can't
  tell, and so are one a Markdown file beside the settings describes, `build` too, whose
  rules aren't in the reading, OpenCode's own `plan`, which denies edits by itself, and a
  value that is no text. `OPENCODE_PERMISSION`, `OPENCODE_CONFIG_CONTENT` or
  `OPENCODE_DISABLE_PROJECT_CONFIG` in the environment is can't tell.
* **Pi** asks before no command or write. Tools stay on if its launch flags or saved
  `defaultTools` can remove a tool, its saved `shellPath` or `shellCommandPrefix` changes
  how commands run, or the default shell can't be found. The reading doesn't know Pi,
  and that alone isn't can't tell.
* **A launch on the ACP host**, any harness: on (`on_acp_host`). Its modes can change in
  the session, and its host may put each call to a person.

`answer` sends nothing, starts nothing, writes nothing and never raises: whatever goes
wrong in it is can't tell.
"""

from __future__ import annotations

import fnmatch
import json
import ntpath
import os
import posixpath
import re
import shlex
import shutil
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from moxi import paths

from .. import message_dir

#: The launcher's interface that offers `saved_asking`.
LAUNCHER_INTERFACE = 18

#: Claude Code's modes in which a shell command or a write in its folders can run without
#: asking (`acceptEdits` with comms' allow rules for the command).
CLAUDE_SENDING_MODES = ("acceptEdits", "bypassPermissions")
ACCEPT_EDITS = "acceptEdits"
BYPASS = "bypassPermissions"
#: Claude Code's shell tools, and its file tools a words file needs.
CLAUDE_SHELL_TOOLS = ("Bash", "PowerShell")
CLAUDE_FILE_TOOLS = ("Edit", "Write")
#: Claude Code's setting under `permissions` that keeps its file tools, in every mode, to
#: the working folder and the added ones.
CLAUDE_BLOCKS_OUTSIDE = "blockWritesOutsideWorkingDirectories"
#: Claude Code's flags that change its tools, or which saved settings count, in a way the
#: reading doesn't show.
CLAUDE_UNREAD_FLAGS = ("--agent", "--bare", "--restricted", "--setting-sources")
#: The comms verbs comms' allow rules name, in Claude Code's `acceptEdits`.
ALLOWED_VERBS = ("send", "reply", "agents", "whoami", "history", "remove", "help")

#: OpenCode's tools whose rules decide a send from the shell, `*` for every tool.
OPENCODE_TOOLS = ("*", "bash", "edit", "write")
#: OpenCode's permission for a file outside the project.
OPENCODE_OUTSIDE = "external_directory"
#: OpenCode's own agent, the one a session runs when nothing names another.
OPENCODE_BUILD = "build"
#: OpenCode's own agent that denies edits by itself.
OPENCODE_PLAN = "plan"
#: The folders beside an OpenCode settings file that hold agents as Markdown files.
OPENCODE_AGENT_DIRS = ("agent", "agents", "mode", "modes")

#: Pi's flags that pick the tools a session has.
PI_TOOL_FLAGS = ("--exclude-tools", "--no-builtin-tools", "--no-tools", "--tools",
                 "-nbt", "-nt", "-t", "-xt")
#: The variables that hold OpenCode settings the reading doesn't see.
OPENCODE_UNSEEN_ENV = ("OPENCODE_PERMISSION", "OPENCODE_CONFIG_CONTENT",
                       "OPENCODE_DISABLE_PROJECT_CONFIG")

#: The shells a Codex command rule can name for a command run through one.
SHELLS = frozenset({"bash", "cmd", "dash", "fish", "ksh", "nu", "powershell", "pwsh",
                    "sh", "zsh"})
#: Codex's sandbox modes.
FULL_ACCESS, WORKSPACE_WRITE, READ_ONLY = "danger-full-access", "workspace-write", "read-only"
#: Why a Codex shell in `workspace-write` on Windows can't send: the token Codex's sandbox
#: runs it with may read comms' named pipe but not write to it.
CODEX_WINDOWS_SANDBOX = "Codex's Windows sandbox can't reach comms' pipe"
#: Shell settings that can redirect the claim, the executable or its startup.
CODEX_SEND_ENV_KEYS = frozenset({
    "APPDATA",
    "BASH_ENV",
    "COMSPEC",
    "ENV",
    "HOME",
    "LOCALAPPDATA",
    "PATH",
    "PATHEXT",
    "SHELL",
    "SHELLOPTS",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "TMPDIR",
    "USERPROFILE",
    "VIRTUAL_ENV",
    "ZDOTDIR",
    paths.ANCHOR_HOME_ENV,
    paths.DEVICE_ENV,
    paths.HOME_ENV,
})
CODEX_SEND_ENV_PREFIXES = ("DYLD_", "LD_", "MOXI_COMMS_", "PYTHON", "XDG_")


@dataclass(frozen=True)
class Answer:
    """Whether the agent's shell can send: `sends` True (yes), False (no) or None (can't
    tell), and `why`, a few words. `mode` is Claude Code's permission mode as the launch
    runs it, where the answer read one. `lacks_only_dir`: a Claude Code launch whose
    shell sends, but that can't write a words file in the folder for them unasked."""

    sends: bool | None
    why: str
    mode: str | None = None
    lacks_only_dir: bool = False

    @property
    def needs_tools(self) -> bool:
        """Whether the agent gets comms' tools: everywhere but where its shell sends."""
        return self.sends is not True


def _yes(why: str, mode: str | None = None) -> Answer:
    return Answer(sends=True, why=why, mode=mode)


def _no(why: str, mode: str | None = None) -> Answer:
    return Answer(sends=False, why=why, mode=mode)


def _unsure(why: str, mode: str | None = None) -> Answer:
    return Answer(sends=None, why=why, mode=mode)


#: The answer for a launch on turns' ACP host.
ON_ACP_HOST = Answer(sends=None, why="a session on the ACP host can change its mode, and "
                                     "its host may ask a person at each call")


def on_acp_host() -> Answer:
    """The answer for every launch on turns' ACP host: on."""
    return ON_ACP_HOST


def answer(harness: str, *, cwd, env: Mapping[str, str], command: str | None,
           flags=(), options: Mapping | None = None, platform: str | None = None,
           read=None, files_dir=None) -> Answer:
    """Whether an agent of `harness` launched in `cwd` with the environment `env` can send
    from its shell (see the module's text). `command` is the comms command its start text
    names (None: this install has no `moxi` script). `flags` are a Claude Code or Pi
    launch's own words; `options` a Codex launch's thread parameters, as the wrapper will pass
    them, or an OpenCode launch's options (its agent as `default_agent`). `platform`
    stands in for `sys.platform`, `read` for the launcher's `saved_asking`, `files_dir`
    for the folder words files go in: a preview names the scratch folder its launch will
    have, which isn't there yet. Never raises."""
    try:
        return _answer(harness, cwd=cwd, env=dict(env or {}), command=command,
                       flags=list(flags or ()), options=dict(options or {}),
                       platform=platform or sys.platform, read=read, files_dir=files_dir)
    except Exception as exc:                                     # noqa: BLE001
        return _unsure(f"the check of its settings failed ({type(exc).__name__})")


def _answer(harness, *, cwd, env, command, flags, options, platform, read,
            files_dir) -> Answer:
    tools_env = _turns_tools_env()
    if (env.get(tools_env) or "").strip():
        return _unsure(f"its launch limits its tools ({tools_env})")
    if command is None:
        return _unsure("this install has no `moxi` script for its shell to run")
    reading, why = _reading(harness, cwd, env, read)
    if reading is None:
        return _unsure(why)
    if harness != "pi" and not getattr(reading, "known", False):
        return _unsure(f"the launcher doesn't know {harness}'s saved settings")
    unread = tuple(getattr(reading, "unread", ()) or ())
    if unread:
        return _unsure(f"a settings file can't be read ({_unread_text(unread[0])})")
    if files_dir is None:
        place = _FilesDir(message_dir.unstamped_dir(env, cwd=cwd))
    else:
        same_as_cwd = message_dir.same_dir(files_dir, cwd or os.curdir)
        place = _FilesDir(None if same_as_cwd else Path(files_dir), will_be=True)
    if harness == "claude":
        return _claude(reading, cwd=cwd, env=env, command=command, flags=flags,
                       platform=platform, place=place)
    if harness == "codex":
        scratch = message_dir.launcher_scratch(env, must_exist=not place.will_be)
        return _codex(reading, cwd=cwd, command=command, options=options,
                      platform=platform, place=place, scratch=scratch)
    if harness == "opencode":
        return _opencode(reading, env=env, options=options, platform=platform,
                         place=place)
    if harness == "pi":
        return _pi(cwd=cwd, env=env, flags=flags, platform=platform)
    return _unsure(f"comms can't tell how {harness} asks")


def _turns_tools_env() -> str:
    """turns' tool limit stamp (`moxi_turns.TOOLS_ENV`), read where it is asked."""
    from moxi_turns import TOOLS_ENV

    return TOOLS_ENV


def _reading(harness, cwd, env, read):
    """(the launcher's reading, None) or (None, why it isn't there)."""
    if read is None:
        from moxi import modules

        found = modules.load("launcher", interface=LAUNCHER_INTERFACE)
        api = found.api if found.ok else None
        read = getattr(api, "saved_asking", None) if api is not None else None
        if not callable(read):
            if found.state == modules.ABSENT:
                return None, "Moxi's launcher, an optional module, isn't installed"
            return None, ("the launcher can't read its saved settings "
                          f"({found.reason or 'no saved_asking'})")
    try:
        return read(harness, None if cwd is None else str(cwd), env), ""
    except Exception as exc:                                     # noqa: BLE001
        return None, f"reading its saved settings failed ({type(exc).__name__})"


def _unread_text(entry) -> str:
    return f"{getattr(entry, 'file', '?')}: {getattr(entry, 'reason', '?')}"


def _saved_tables(reading, parse):
    """Each settings file the reading found but the administrator's, as the table it holds
    (`parse` reads its text), for what the reading doesn't give. What can't be read raises,
    which is can't tell."""
    for file in reading.files:
        if file.is_there and file.source != "managed" and not file.rules_only:
            found = parse(Path(file.file).read_text(encoding="utf-8-sig"))
            if isinstance(found, Mapping):
                yield str(file.file), found


def _table(value) -> Mapping:
    return value if isinstance(value, Mapping) else {}


# ------------------------------------------------------------------- the folder's place

@dataclass(frozen=True)
class _FilesDir:
    """The folder the launch's words files go in: its `path`, None for the working
    folder, and whether it is one the launch `will_be` given, so it needn't be there."""

    path: Path | None
    will_be: bool = False

    def lies_in(self, roots, cwd) -> bool:
        """Whether the folder is one of `roots` (relative ones from `cwd`) or lies under
        one; True for the working folder. A root that isn't there counts for nothing: a
        harness passes over it."""
        if self.path is None:
            return True
        return any(isinstance(root, str) and root and self._under(root, cwd)
                   for root in roots)

    def _under(self, root: str, cwd) -> bool:
        root = root if cwd is None else os.path.join(str(cwd), root)
        if not os.path.isabs(root):
            return False
        wanted = os.path.realpath(root)
        here = Path(os.path.realpath(self.path))
        if not os.path.isdir(wanted):
            return self.will_be and os.path.normcase(here) == os.path.normcase(wanted)
        for at in (here, *here.parents):
            if os.path.normcase(at) == os.path.normcase(wanted):
                return True
            try:
                if os.path.samefile(at, wanted):    # by the disk's own rule for case
                    return True
            except OSError:
                continue
        return False

    @property
    def why_not(self) -> str:
        return f"it can't write a message file in {self.path} unasked"


# ---------------------------------------------------------------------------- the command

def command_names(command: str | None) -> set[str]:
    """The names a shell rule can give the comms command `command`: its program as the
    start text writes it, and that program's base name with and without `.exe`."""
    if not command:
        return {"moxi"}
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    if words and words[0] == "&" and len(words) > 1:
        words = words[1:]
    names = {"moxi"}
    if words:
        program = words[0].strip("'\"")
        names.add(program)
        names.add(_base(program))
    return {n for n in names if n}


def _base(word: str) -> str:
    """`word`'s base name on either system's separators, `.exe` taken off."""
    name = ntpath.basename(posixpath.basename(word))
    return name[:-4] if name.lower().endswith(".exe") else name


def needs_quotes(command: str | None) -> bool:
    """Whether the comms command the start text names carries quotes."""
    return bool(command) and any(c in command for c in "'\"&")


# ---------------------------------------------------------------------------- Claude Code

def _claude(reading, *, cwd, env, command, flags, platform, place) -> Answer:
    launch = _claude_flags(flags)
    if launch["unread"]:
        return _unsure(f"its {launch['unread']} changes its tools or which settings count")
    if (env.get("CLAUDE_CODE_SIMPLE") or "").strip():
        return _unsure("CLAUDE_CODE_SIMPLE changes its tools")
    settings: Mapping = {}
    if launch["settings"] is not None:
        settings = _claude_settings(launch["settings"], cwd)
        if settings is None:
            return _unsure("its --settings can't be read")
    mode = launch["mode"]
    if mode is None:
        permissions = settings.get("permissions")
        if isinstance(permissions, Mapping) and "defaultMode" in permissions:
            mode = permissions["defaultMode"]
    if mode is None:
        saved = next((v for v in reading.values if v.kind == "mode"), None)
        mode = "default" if saved is None else saved.value
        if mode == BYPASS and saved.source in ("local", "project"):
            return _unsure(f"Claude Code passes over the mode {BYPASS} in a project's own "
                           "settings")
    shown = mode if isinstance(mode, str) else None
    for file in reading.files:
        if file.source == "managed" and file.is_there:
            return _unsure("a managed settings file is there, which can forbid a mode or "
                           "a launch's rules", shown)
    if not isinstance(mode, str):
        return _unsure("its permission mode is no text", None)
    if mode not in CLAUDE_SENDING_MODES:
        return _no(f"Claude Code's mode {mode} asks before a shell command", mode)
    sandbox = settings.get("sandbox")
    launch_sandbox = (sandbox.get("enabled") if isinstance(sandbox, Mapping) else None)
    for value in [launch_sandbox, *(v.value for v in reading.values
                                   if v.kind == "sandbox")]:
        if value is not None and value is not False:
            return _no("a sandbox is switched on in its settings", mode)
    blocks_outside = False
    for where, table in [("its --settings", settings), *_saved_tables(reading, json.loads)]:
        blocked = _table(table.get("permissions")).get(CLAUDE_BLOCKS_OUTSIDE)
        blocks_outside = blocks_outside or (blocked is not None and blocked is not False)
        if table.get("agent"):
            return _unsure(f"{where} names an agent, whose own tools aren't read", mode)
        if mode == BYPASS and _table(table.get("permissions")).get(
                "disableBypassPermissionsMode"):
            return _unsure(f"{where} switches the mode {BYPASS} off", mode)
    names = command_names(command)
    rules = [(r.action, r.tool, r.pattern) for r in reading.rules]
    rules += [("deny", *_claude_rule(rule)) for rule in launch["disallowed"]]
    permissions = settings.get("permissions")
    if isinstance(permissions, Mapping):
        for action in ("ask", "deny"):
            listed = permissions.get(action)
            if listed is None:
                continue
            if not isinstance(listed, list):
                return _unsure(f"its --settings hold no list at permissions.{action}", mode)
            for rule in listed:
                if not isinstance(rule, str):
                    return _unsure("its --settings hold a rule that is no text", mode)
                rules.append((action, *_claude_rule(rule)))
    for action, tool, pattern in rules:
        if action in ("ask", "deny") and _claude_covers(tool, pattern, names):
            shown_rule = tool if pattern is None else f"{tool}({pattern})"
            return _no(f"a rule {action}s {shown_rule}", mode)
    if launch["tools"] is not None:
        listed = set(launch["tools"])
        if "default" not in listed and (not listed & set(CLAUDE_SHELL_TOOLS)
                                        or "Write" not in listed):
            return _no("its --tools leave out the shell or Write", mode)
    if platform == "win32" and mode != BYPASS:
        return _unsure("on Windows an allow rule for Claude Code's PowerShell tool is "
                       "not shown to fit", mode)
    if mode == ACCEPT_EDITS and needs_quotes(command):
        return _unsure("the comms command its start text names needs quotes, which an "
                       "allow rule isn't shown to fit", mode)
    if (mode == ACCEPT_EDITS or blocks_outside) \
            and not place.lies_in(launch["add_dirs"], cwd):
        return Answer(sends=False, why=place.why_not, mode=mode, lacks_only_dir=True)
    return _yes(f"Claude Code's mode {mode} runs it", mode)


def _claude_flags(flags) -> dict:
    """The words of a Claude Code launch that bear on asking: its last mode, its
    `--settings`, its `--disallowedTools` rules, its `--tools` list (None: none), its
    `--add-dir` folders and the first of `CLAUDE_UNREAD_FLAGS` among them (None: none)."""
    words = list(flags)
    if "--" in words:
        words = words[:words.index("--")]
    found = {"mode": None, "settings": None, "disallowed": [], "tools": None,
             "add_dirs": [], "unread": None}

    def values(at: int, inline: str | None) -> list[str]:
        if inline is not None:
            return [inline]
        out = []
        for word in words[at + 1:]:
            if word.startswith("-"):
                break
            out.append(word)
        return out

    for at, word in enumerate(words):
        name, _, inline = word.partition("=")
        inline = inline if "=" in word else None
        if name in CLAUDE_UNREAD_FLAGS:
            found["unread"] = found["unread"] or name
        elif name == "--dangerously-skip-permissions":
            found["mode"] = BYPASS
        elif name == "--permission-mode":
            given = values(at, inline)
            found["mode"] = given[0] if given else found["mode"]
        elif name == "--settings":
            given = values(at, inline)
            found["settings"] = given[0] if given else ""
        elif name in ("--disallowedTools", "--disallowed-tools"):
            for value in values(at, inline):
                found["disallowed"] += split_rules(value)
        elif name == "--add-dir":
            found["add_dirs"] += values(at, inline)
        elif name == "--tools":
            listed = []
            for value in values(at, inline):
                listed += split_rules(value)
            found["tools"] = [*(found["tools"] or []), *listed]
    return found


def split_rules(text: str) -> list[str]:
    """Claude Code rules written in one word, parted by commas or spaces outside
    parentheses."""
    out, current, depth = [], "", 0
    for c in text:
        if c == "(":
            depth += 1
        elif c == ")":
            depth = max(0, depth - 1)
        if depth == 0 and (c == "," or c.isspace()):
            if current:
                out.append(current)
            current = ""
            continue
        current += c
    if current:
        out.append(current)
    return out


def _claude_rule(rule: str) -> tuple[str, str | None]:
    shaped = re.fullmatch(r"([^()]+)\((.*)\)", rule, re.DOTALL)
    if shaped is not None:
        return shaped.group(1), shaped.group(2)
    return rule, None


def _claude_settings(value: str, cwd):
    """The table `--settings` gives (JSON text or a file), or None when it can't be
    read."""
    text = value.strip()
    if not text.startswith("{"):
        path = text if os.path.isabs(text) or cwd is None else os.path.join(str(cwd), text)
        try:
            with open(path, encoding="utf-8-sig") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError, ValueError):
            return None
    try:
        found = json.loads(text)
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def _claude_covers(tool, pattern, names) -> bool:
    """Whether a Claude Code rule on `tool` with `pattern` can hold a send or the words
    file: any rule on `Write` or `Edit`, one on the shell tool but where its pattern
    plainly names another command, and one whose tool is a wildcard for any of these."""
    if any(c in tool for c in "*?["):
        return any(fnmatch.fnmatchcase(name, tool)
                   for name in (*CLAUDE_FILE_TOOLS, *CLAUDE_SHELL_TOOLS))
    if tool in CLAUDE_FILE_TOOLS:
        return True
    if tool not in CLAUDE_SHELL_TOOLS:
        return False
    return not _plainly_other(pattern, names)


def _plainly_other(pattern, names) -> bool:
    """Whether a shell rule's `pattern` plainly names a command other than comms'."""
    if not isinstance(pattern, str) or not pattern.strip():
        return False
    first = re.split(r"[\s:]", pattern.strip(), maxsplit=1)[0]
    if not first or any(c in first for c in "*?[{=&$'\"\\`"):
        return False
    return first not in names and _base(first) not in {_base(n) for n in names}


def allow_rules(command: str) -> list[str]:
    """Claude Code's allow rules for the comms verbs a shell sends with, naming `command`
    as the start text does: one `--allowedTools=Bash(<command> <verb>:*)` word each."""
    return [f"--allowedTools=Bash({command} {verb}:*)" for verb in ALLOWED_VERBS]


# ---------------------------------------------------------------------------- Codex

def _codex(reading, *, cwd, command, options, platform, place, scratch) -> Answer:
    requirements = next((f for f in reading.files
                         if f.source == "managed" and Path(f.file).name == "requirements.toml"),
                        None)
    if requirements is None:
        return _unsure("the reading doesn't locate Codex's system config")
    if requirements.is_there:
        return _unsure("the administrator's requirements.toml is there, which can "
                       "forbid a sandbox or an approval setting")
    names = command_names(command)
    for rule in reading.rules:
        if (rule.tool == "shell" and rule.action in ("ask", "deny")
                and _codex_rule_counts(rule.pattern, names)):
            return _no(f"a command rule {'forbids' if rule.action == 'deny' else 'asks before'} "
                       f"{rule.pattern}")
    if cwd is None:
        return _unsure("the working folder for its project config isn't known")
    project_dirs = _codex_project_dirs(cwd)
    for where, table in _codex_tables(reading, project_dirs, Path(requirements.file).parent,
                                      options):
        for part in (table, *_table(table.get("profiles")).values()):
            why = _codex_shell_gap(_table(part), platform, scratch, will_be=place.will_be)
            if why:
                return _unsure(f"{where} {why}")
    known = {Path(f.file).resolve() for f in reading.files if f.rules_only}
    for project_dir in project_dirs:
        rules_dir = project_dir / "rules"
        try:
            for path in rules_dir.iterdir():
                if path.suffix == ".rules" and path.resolve() not in known:
                    return _unsure(f"its project command rule {path} isn't in the reading")
        except (FileNotFoundError, NotADirectoryError):
            continue
    if options.get("permissions"):
        return _unsure(f"its permission profile {options['permissions']} isn't read")
    sandbox = options.get("sandbox")
    if sandbox == FULL_ACCESS:
        return _yes("its sandbox is danger-full-access")
    if sandbox == WORKSPACE_WRITE:
        settings = (options.get("config") or {}).get("sandbox_workspace_write")
        settings = settings if isinstance(settings, dict) else {}
        if settings.get("network_access") is True:
            if codex_shell_kept_from_pipe(options, platform):
                return _no(CODEX_WINDOWS_SANDBOX)
            roots = settings.get("writable_roots")
            if not place.lies_in(roots if isinstance(roots, list) else (), cwd):
                return _no(place.why_not)
            return _yes("its workspace-write sandbox has the network on")
        return _no("its sandbox has the network off")
    if sandbox == READ_ONLY:
        return _no("its sandbox is read-only")
    return _unsure(f"its sandbox {sandbox} isn't one comms reads")


def codex_shell_kept_from_pipe(options: Mapping, platform: str | None = None) -> bool:
    """Whether Codex's sandbox keeps the agent's shell from comms' named pipe under the
    thread parameters `options` on `platform` (None: `sys.platform`): `workspace-write`
    on Windows. A permission profile, whose sandbox the wrapper doesn't read, says
    nothing."""
    return ((platform or sys.platform) == "win32" and not options.get("permissions")
            and options.get("sandbox") == WORKSPACE_WRITE)


def _codex_project_dirs(cwd):
    """Possible project config folders up to Codex's default Git project root."""
    here = Path(cwd).absolute()
    places: dict[Path, None] = {}
    for start in dict.fromkeys((here, here.resolve())):
        parents = (start, *start.parents)
        root = next((i for i, parent in enumerate(parents)
                     if (parent / ".git").is_file() or (parent / ".git/HEAD").is_file()), 0)
        places.update(dict.fromkeys(parent / ".codex" for parent in parents[:root + 1]))
    return tuple(places)


def _codex_tables(reading, project_dirs, system_dir, options):
    """Launch and saved tables plus the system and project layers Codex may enable.

    The launch's trust override and Codex's project discovery can enable project files
    outside the launcher's saved-trust reading. A possible restriction counts there too.
    """
    yield "its launch config", _table(options.get("config"))
    yield from _saved_tables(reading, tomllib.loads)
    places = [system_dir / "config.toml", system_dir / "managed_config.toml"]
    places.extend(path / "config.toml" for path in project_dirs)
    already_read = {Path(f.file) for f in reading.files}
    for path in places:
        if path in already_read:
            continue
        try:
            yield str(path), tomllib.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, NotADirectoryError):
            continue


def _codex_shell_gap(table: Mapping, platform: str, scratch, *, will_be: bool) -> str | None:
    """What in a Codex config `table` can leave the agent without a shell, or its shell
    without comms' variables; None for nothing."""
    if table.get("project_root_markers", [".git"]) != [".git"]:
        return "changes how Codex finds its project config"
    features = table.get("features", {})
    if not isinstance(features, Mapping) or features.get("shell_tool", True) is not True:
        return "switches the shell tool off or has unreadable shell tool settings"
    policy = table.get("shell_environment_policy", {})
    if isinstance(policy, Mapping) and all(
            _codex_keeps_env(key, value) for key, value in policy.items()):
        changed = policy.get("set", {})
        for name, value in changed.items():
            key = name.upper() if platform == "win32" else name
            if key == message_dir.LAUNCHER_SCRATCH_ENV:
                stamped = message_dir.launcher_scratch({key: value}, must_exist=not will_be)
                if scratch is None or stamped is None or not message_dir.same_dir(scratch, stamped):
                    return f"can replace {name} in its shell environment"
            if key in CODEX_SEND_ENV_KEYS or key.startswith(CODEX_SEND_ENV_PREFIXES):
                return f"can replace {name} in its shell environment"
        return None
    return "holds a shell_environment_policy that can keep comms' variables from its shell"


def _codex_keeps_env(key, value) -> bool:
    if key == "set":
        return isinstance(value, Mapping) and all(
            isinstance(name, str) and isinstance(word, str) for name, word in value.items())
    if key == "inherit":
        return value == "all"
    if key == "ignore_default_excludes":
        return isinstance(value, bool)
    return key in ("exclude", "include_only") and value == []


def _codex_rule_counts(pattern, names) -> bool:
    """Whether a Codex command rule's `pattern` (a JSON list of the words a command
    starts with, a list standing for any one of its words) can be the start of the comms
    command, named by one of `names` or run through a shell."""
    try:
        words = json.loads(pattern) if isinstance(pattern, str) else pattern
    except ValueError:
        return True
    if not isinstance(words, list) or not words:
        return True
    first = _alternatives(words[0])
    if first is None:
        return True
    bases = {_base(n) for n in names}
    if any(_base(w).lower() in SHELLS for w in first):
        return True
    if not any(w in names or _base(w) in bases for w in first):
        return False
    if len(words) > 1:
        second = _alternatives(words[1])
        if second is not None and "comms" not in second:
            return False
    return True


def _alternatives(word) -> list[str] | None:
    if isinstance(word, str):
        return [word]
    if isinstance(word, list) and all(isinstance(w, str) for w in word):
        return list(word)
    return None


# ---------------------------------------------------------------------------- OpenCode

@dataclass(frozen=True)
class _OpenCodeRule:
    """One of OpenCode's permission rules: its `action`, `tool` and `pattern` (None: any),
    its `agent` (None: every one), and the table it stands in (`source`), whose rules
    keep the order they are written in."""

    action: str
    tool: str
    pattern: str | None
    agent: str | None
    source: tuple


def _opencode(reading, *, env, options, platform, place) -> Answer:
    for name in OPENCODE_UNSEEN_ENV:
        if env.get(name):
            return _unsure(f"{name} holds settings the reading doesn't")
    launch_rules = list(_opencode_option_rules(options))
    if "default_agent" in options:
        agent = options["default_agent"]
    else:
        agent = next((v.value for v in reading.values if v.kind == "agent"),
                     OPENCODE_BUILD)
    if not isinstance(agent, str):
        return _unsure("the agent it runs is no text")
    if agent == OPENCODE_PLAN:
        return _unsure(f"OpenCode's own agent {OPENCODE_PLAN} denies edits by itself")
    for file in reading.files:
        for agents_dir in OPENCODE_AGENT_DIRS:
            described = Path(file.file).parent / agents_dir / f"{agent}.md"
            if described.is_file():
                return _unsure(f"its agent {agent} is described in {described}, which isn't "
                               "read")
    rules = [_OpenCodeRule(r.action, r.tool, r.pattern, r.agent,
                           _opencode_source(r.file, r.key)) for r in reading.rules]
    rules += launch_rules
    if agent != OPENCODE_BUILD and agent not in {r.agent for r in rules if r.agent}:
        return _unsure(f"its agent {agent} isn't in the reading (it may be described in "
                       "a Markdown file)")
    for rule in rules:
        if (rule.action in ("ask", "deny") and rule.agent in (None, agent)
                and any(fnmatch.fnmatchcase(name, rule.tool) for name in OPENCODE_TOOLS)):
            return _no(f"a rule {rule.action}s {rule.tool}"
                       + (f" for the agent {rule.agent}" if rule.agent else ""))
    if place.path is not None:
        writes = _opencode_writes_in(place.path, rules, agent, env=env, platform=platform)
        if writes is None:
            return _unsure(f"the order of its {OPENCODE_OUTSIDE} rules for {place.path} "
                           "can't be told")
        if not writes:
            return _no(place.why_not)
    return _yes("nothing in its settings asks or denies")


def _opencode_writes_in(files_dir: Path, rules, agent: str, *, env, platform) -> bool | None:
    """Whether OpenCode's agent `agent` writes a file directly in `files_dir`, outside its
    project, without asking; None where that can't be told.

    For such a file OpenCode asks its permission `external_directory` about the text
    `<folder>/*`. The last rule whose tool and pattern both fit decides, the agent's own
    rules after the ones for every agent, and with none that fits it asks. Rules of one
    table keep the order they are written in, as OpenCode 1.19.5 has it. Another version
    may put tools named by a wildcard first, so both orders must agree. Tables from several
    files are merged key by key, and a later file can replace a rule or a whole table: they
    count only where every rule on the permission fits and allows."""
    asked = {f"{path}/*".replace("\\", "/")
             for path in (str(files_dir), os.path.realpath(files_dir))}

    def verdict(who, text) -> str | None:
        """`allow`, `ask`, `deny`, "" for no rule that fits, None for can't tell."""
        about = [r for r in rules if r.agent == who
                 and _opencode_fits(OPENCODE_OUTSIDE, r.tool, platform)]
        fitting = [r for r in about
                   if _opencode_fits(text, _opencode_home(r.pattern or "*", env, platform),
                                     platform)]
        if not fitting:
            return ""
        if len({r.source for r in about}) > 1:
            return "allow" if (len(fitting) == len(about)
                               and all(r.action == "allow" for r in fitting)) else None
        named_last = sorted(fitting, key=lambda r: "*" not in r.tool)
        return fitting[-1].action if fitting[-1].action == named_last[-1].action else None

    found = set()
    for text in asked:
        own = verdict(agent, text)
        found.add(verdict(None, text) if own == "" else own)
    if None in found or len(found) > 1:
        return None
    return found == {"allow"}


def _opencode_fits(text: str, pattern: str, platform: str) -> bool:
    """OpenCode's own wildcard match: `*` for any text, a separator included, `?` for one
    character, either separator for the other, and on Windows no difference of case."""
    shaped = re.escape(pattern.replace("\\", "/")).replace(r"\*", ".*").replace(r"\?", ".")
    if shaped.endswith(r"\ .*"):
        shaped = shaped[:-len(r"\ .*")] + r"(?:\ .*)?"
    return re.fullmatch(shaped, text.replace("\\", "/"), re.DOTALL | (
        re.IGNORECASE if platform == "win32" else 0)) is not None


def _opencode_home(pattern: str, env, platform: str) -> str:
    """`pattern` with a leading `~` or `$HOME` as the home folder, as OpenCode reads it."""
    for name in ("~", "$HOME"):
        if pattern == name or pattern.startswith((f"{name}/", f"{name}\\")):
            return env["USERPROFILE" if platform == "win32" else "HOME"] + pattern[len(name):]
    return pattern


def _opencode_source(file, key: str) -> tuple:
    """The one table a rule of the reading at `key` stands in, whose order is kept: its
    file, and the key as far as `permission` or `tools`."""
    words = str(key).split(".")
    at = 0 if words[0] in ("permission", "tools") else 2
    return (str(file), *words[:at + 1])


def _opencode_option_rules(options):
    """The rules a launch's own OpenCode options hold."""
    yield from _opencode_permission(options.get("permission"), None, ("", "permission"))
    yield from _opencode_tools(options.get("tools"), None, ("", "tools"))
    for table in ("agent", "mode"):
        agents = options.get(table)
        if not isinstance(agents, Mapping):
            continue
        for name, profile in agents.items():
            if isinstance(profile, Mapping):
                yield from _opencode_permission(profile.get("permission"), str(name),
                                                ("", table, name, "permission"))
                yield from _opencode_tools(profile.get("tools"), str(name),
                                           ("", table, name, "tools"))


def _opencode_permission(found, agent, source):
    if isinstance(found, str):
        yield _OpenCodeRule(found, "*", None, agent, source)
    elif isinstance(found, Mapping):
        for tool, entry in found.items():
            if isinstance(entry, str):
                yield _OpenCodeRule(entry, str(tool), None, agent, source)
            elif isinstance(entry, Mapping):
                for pattern, word in entry.items():
                    yield _OpenCodeRule(word if isinstance(word, str) else "ask", str(tool),
                                        str(pattern), agent, source)
            else:
                yield _OpenCodeRule("ask", str(tool), None, agent, source)
    elif found is not None:
        yield _OpenCodeRule("ask", "*", None, agent, source)


def _opencode_tools(found, agent, source):
    if isinstance(found, Mapping):
        for tool, on in found.items():
            if on is False:
                yield _OpenCodeRule("deny", str(tool), None, agent, source)


# ---------------------------------------------------------------------------- Pi

def _pi(*, cwd, env, flags, platform) -> Answer:
    words = list(flags)
    if "--" in words:
        words = words[:words.index("--")]
    for word in words:
        if word.partition("=")[0] in PI_TOOL_FLAGS:
            return _unsure(f"its {word.partition('=')[0]} picks its tools")
    places = [paths.pi_agent_dir(env) / "settings.json"]
    if cwd is not None:
        places.append(Path(cwd) / ".pi" / "settings.json")
    for place in places:
        try:
            text = place.read_text(encoding="utf-8-sig")
        except (FileNotFoundError, NotADirectoryError):
            continue
        settings = json.loads(text)
        if not isinstance(settings, Mapping):
            return _unsure(f"{place} doesn't contain a settings object")
        for key in ("shellPath", "shellCommandPrefix"):
            if key in settings and settings[key] != "":
                return _unsure(f"{place} changes Pi's shell ({key})")
        listed = settings.get("defaultTools")
        if listed is not None and not (isinstance(listed, list) and listed and all(
                isinstance(name, str) and name.startswith("+") for name in listed)):
            return _unsure(f"{place} picks its tools (defaultTools)")
    if not _pi_default_shell(env, platform):
        return _unsure("Pi's default shell can't be confirmed from its launch environment")
    return _yes("Pi asks before no command or write")


def _pi_default_shell(env, platform: str) -> bool:
    """Check Pi's usual shell locations without starting a process."""
    if platform == "win32":
        # A generic bash.exe can be a WSL launcher, which won't inherit the claim.
        return any((Path(value) / "Git/bin/bash.exe").is_file()
                   for key, value in env.items()
                   if key.casefold() in ("programfiles", "programfiles(x86)") and value)
    bash = Path("/bin/bash")
    if bash.exists():
        return bash.is_file() and os.access(bash, os.X_OK)
    path = env.get("PATH", os.defpath)
    return bool(shutil.which("bash", path=path) or shutil.which("sh", path=path))


__all__ = ["ALLOWED_VERBS", "Answer", "CODEX_WINDOWS_SANDBOX", "LAUNCHER_INTERFACE",
           "ON_ACP_HOST", "allow_rules", "answer", "codex_shell_kept_from_pipe",
           "command_names", "needs_quotes", "on_acp_host", "split_rules"]
