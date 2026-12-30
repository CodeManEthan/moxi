"""The profile-open guard: turns' guard that keeps agents' tool calls off registered
browser profiles, the person's signed-in stores and browsers' own config and state.

turns calls `judge(call)` before a covered tool call when the guard
`browsers.profile-open` is on: by browsers' switch `guard.profile_open`, which ships off,
or by naming the guard on turns' `guards.run`. It answers None (let the call run) or
turns' `Deny(reason)`. `decide(call)` gives the reason, or None.

**What it protects.** From the account's folders (`places.of_account()`), whatever the
call's environment says: browsers' config file, state folder and data folder (`state`),
and each registered profile's store, retired ones included (`stores`). A copy also may
not reach a personal store: a registered one, the person's own store of each engine
(`engines.own_stores`) or a signed-in store no profile registers (`signed_in_stores`).
A registered browser's debugging endpoint is known from its open record and from its
store's `DevToolsActivePort`, with the session that holds it. On Windows a read of
either that is refused while the file is being written is tried again, all of one call's
reads together for no longer than `ENDPOINT_READS_S`; past it each is tried once, and a
file still unread names no endpoint.

**The rules.** Each simple command a shell call runs, its substitutions and the scripts
it hands a shell (turns' `shell_paths`, read in each of the call's dialects) is judged by
its command word before any option value is read:

- `moxi browsers ...` passes: the verb's own gate decides a person act. One run behind a
  loader variable (`LOADER_VARIABLES`, `DYLD_*`) or a namespace wrapper (`WRAPPERS`) is
  refused. `moxi config set|unset|edit browsers ...` is refused.
- A write redirect whose file is protected is refused, whatever the command.
- A read-only command (`READ_ONLY`, `sed` without `-i`, `find` that deletes and runs
  nothing, `git`'s reading subcommands) passes for protected paths.
- Any other command that names a protected path, or a glob that can match one, is
  refused: an unknown program or script, `sed -i`, `Set-Content`, `rm`, a move or copy.
- A folder above a protected path is refused only for a recognized removal or overwrite
  that reaches it: a recursive `rm` or `Remove-Item`, `rd /s`, `del /s`; `rsync --delete`
  or `robocopy /MIR` or `/PURGE` into it; a move of it; a copy or move whose destination,
  joined to each source's name, reaches a protected path. A source that gives no name
  (`src/` to rsync, `src/.`, `.`, a glob, any source of `robocopy` and `xcopy`) and a
  copy or move `xargs` runs reach the whole destination. `find ROOT ... -delete` (or
  `-exec` of a command that isn't read-only, or `find ... | xargs rm`) is refused when
  its name filters can match a protected path at or under ROOT, each one tested: any
  `!`, `-not`, `-o`, `-or`, `-prune`, `-path`, `-ipath`, `-wholename`, `-iwholename`,
  `-regex` or `-iregex` can, and so can no `-name` or `-iname` before the first removing
  (for `xargs`, printing) action, since `find` reads from left to right. The names inside
  the protected folders are walked, up to `WALK_ENTRIES` and `WALK_S` in one call; a walk
  cut short is refused. An `xargs` removal is judged by the nearest `find` before it in
  its pipeline, whatever stands between, and with no `find` takes the paths of the
  pipeline's commands before it as its operands. Unknown programs given only a folder
  above pass.
- In a call too long for the path reader to resolve whole (`truncated`), a removal,
  move, copy or write redirect with a word the judge can't place itself (a variable, a
  substitution, a relative word after a `cd`) is refused, as is an `xargs` removal, copy
  or move; a relative word with no `cd` before it is placed in the call's folder.
- Inline code (`python -c`, `node -e`, `perl -e`, `ruby -e`) whose text names a protected
  path is refused. So is an Antigravity `run_workflow` whose script, given in the call or
  read from the file it names (up to `CONFIG_MAX_BYTES`), or one of whose arguments,
  names one; a script file it can't read, or one larger, is refused.
- An engine launch (`ENGINE_NAMES`, an engine's usual binary or its configured path,
  `open -a`, `Start-Process`, `cmd start`) naming a registered store, or giving a known
  endpoint's port, is refused, as is one with no `--user-data-dir` whose engine's own store
  is registered, unless it only asks `--version`, `--product-version` or `--help`.
  `moxi config` and engine launches are read from every command of the call, whatever
  paths it names.
- A driver launch or attach (`playwright-cli`, `playwright`, `npx playwright`) whose words,
  or the JSON `--config` file it selects, name a registered store, or that names a known
  endpoint another session or the person holds, is refused. A holder's attach to its own
  endpoint passes, and its `goto` or `open` of a URL is checked as below.
- A copy or archive command (`COPIERS`, `tar c`, `zip`, `7z a`, `Compress-Archive`)
  whose source is in a personal store or holds one, or whose destination reaches one,
  is refused.
- A navigation (`playwright-cli goto|open URL` on a browser the caller holds, an MCP
  `browser_navigate`, or `browser_tabs` with `action = "new"`, called by its own name or
  through Grok's `use_tool`, for a server `decide` is told belongs to a profile) to a URL
  on the deny or challenge list, or outside the profile's sites, is refused.

A write tool (`touched_files`, and Grok's `write` and `search_replace` by their
`file_path`) whose file is protected is refused. Grok's shell tools are read in `sh`, and
on Windows in PowerShell too.

Antigravity's shell calls are `run_command` and the text `manage_task`'s `send_input`
types into a shell already running, read in `sh` and, on Windows, PowerShell too
(`EITHER_SHELL`). Its MCP calls all go through `call_mcp_tool`, whose server and tool stand
in its input (`MCP_CALLS`); its `Arguments`, an object or a JSON string holding one, is
judged as the object, and a navigation on a server a profile is associated with whose
`Arguments` is neither is refused. The agents a `run_workflow` script starts with `agent()`
are main agents of agy's own, and agy runs Moxi's hook for their calls as for a subagent's,
so they are judged here like any other.

**A program run by name.** `judge_program(name, args, env=, cwd=)` judges one engine or
driver run whose words are already split, as the PATH shims (`shim`) see it: the engine
launch and driver rules above, with no shell between and no turns needed, plus what only
the run shows: a driver's store, endpoint and config variables (`DRIVER_*_VARIABLES`) and
its config files in the working and home folders, and an engine's default store where
the run's own environment places it.

**What it misses.** A value set by an earlier shell call; substitution output; `eval`,
`iex` and aliases; scripts on disk and native programs; a link made and used in one
command; unknown programs given a folder above; archives unpacked above state (`tar xf
b.tar -C ~`); an entirely unresolved word in a call read whole; names `xargs` reads from
a file (`xargs -a FILE`, `xargs rm < FILE`); MCP navigation for a server no association
names; text typed into a program a Codex shell let open; code a loader variable or a
namespace wrapper loads before the verb's checks run; text typed into a running
Antigravity shell in pieces, each judged alone, so a line split across two `send_input`
calls passes; what a `run_workflow` script does that its text doesn't name, a library
workflow it imports, and its file changed after the check; calls that bypass turns; and any
call the judge can't check, which turns lets through (`on_error = "allow"`).

**What raises.** `decide` raises when it can't check: the account has no home, the config
can't be read, turns can't be reached. `judge` logs each kind once and raises on.

turns is reached through `moxi.modules.load`, since browsers installs it only as an
extra.
"""

from __future__ import annotations

import _thread
import fnmatch
import json
import ntpath
import os
import posixpath
import re
import shlex
import sys
import time
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from . import engines, lock, stores, urls
from .places import Places, of_account

GUARD_NAME = "profile-open"
GUARD_ID = f"browsers.{GUARD_NAME}"
SWITCH = "guard.profile_open"
LOGGER = "moxi.browsers"
#: The turns interfaces this reads: `shell_paths`, and `find` with `Session.guards`.
SHELL_INTERFACE = 9
SESSION_GUARDS_INTERFACE = 13
#: The harnesses the guard covers, in the order rows name them.
COVERED = ("antigravity", "claude", "codex", "grok", "muse", "opencode", "pi")
#: The harnesses of `COVERED` whose calls the guard judges but from whose sessions `ready`
#: still refuses an agent's open, since it can't tell those sessions run only the tools
#: it judges.
JUDGED_ONLY = ("grok", "muse")
#: The tools it covers, per harness: patterns in turns' form.
CALLS = {
    "antigravity": ("call_mcp_tool", "edit_file", "manage_task", "run_command", "run_workflow",
                    "write_file"),
    "claude": ("Bash", "Edit", "MultiEdit", "NotebookEdit", "Write",
               "mcp__*__browser_navigate", "mcp__*__browser_tabs"),
    "codex": ("Bash", "apply_patch", "*browser_navigate", "*browser_tabs"),
    "grok": ("monitor", "run_terminal_command", "search_replace", "use_tool", "write",
             "*browser_navigate", "*browser_tabs"),
    "muse": ("bash", "bash_input", "edit_file", "mcp__*__browser_navigate",
             "mcp__*__browser_tabs", "monitor", "powershell", "powershell_input",
             "write_file"),
    "opencode": ("bash", "edit", "write", "*browser_navigate", "*browser_tabs"),
    "pi": ("bash", "edit", "powershell", "write",
           "mcp__*__browser_navigate", "mcp__*__browser_tabs"),
}
#: The tools of `CALLS` that run a shell command, per harness. OpenCode's shell tool is
#: `bash` on 1.x and `shell` on 2.x.
SHELLS = {"antigravity": ("manage_task", "run_command"), "claude": ("Bash",),
          "codex": ("Bash",), "grok": ("monitor", "run_terminal_command"),
          "muse": ("bash", "bash_input", "monitor", "powershell", "powershell_input"),
          "opencode": ("bash", "shell"), "pi": ("bash", "powershell")}
#: The dialect each shell tool's text is read in on every system, for the harnesses whose
#: tool names say which shell runs them; turns' `call_dialects` reads the others. Muse's
#: `bash_input` and `powershell_input` type text into a running shell, which turns hands
#: on as `command`.
DIALECTS = {"muse": {"bash": "sh", "bash_input": "sh", "monitor": "sh",
                     "powershell": "powershell", "powershell_input": "powershell"}}
#: The shell tools whose name doesn't say which shell runs them on Windows, read there in
#: PowerShell's dialect as well as `sh`'s.
EITHER_SHELL = frozenset({
    ("antigravity", "manage_task"),
    ("antigravity", "run_command"),
    ("grok", "monitor"),
    ("grok", "run_terminal_command"),
})
#: Grok's tools that write a file, named by their `file_path`: `search_replace` with an
#: empty `old_string` makes one.
GROK_WRITES = ("search_replace", "write")
#: Grok's tool that runs an MCP server's tool: its `tool_name` is `<server>__<tool>`, its
#: `tool_input` that tool's input. Grok's hook names such a call by its `tool_name` and
#: gives `use_tool`'s own input.
GROK_MCP = "use_tool"
#: How long `ready` waits for `grok --version`, in seconds.
GROK_VERSION_WAIT_S = 10.0
#: What `ready` tells the person to run when turns' Grok hook is missing or out of date.
GROK_FIX = "the person runs `moxi install turns`"
#: The harnesses whose MCP calls go through one tool that names the server and the tool in
#: its input, with the fields that hold each and the tool's own input.
MCP_CALLS = {("antigravity", "call_mcp_tool"): ("ServerName", "ToolName", "Arguments")}
#: The tools that run a script, with the fields that hold its text, the path of its file
#: and its arguments.
SCRIPTS = {("antigravity", "run_workflow"): ("Script", "ScriptPath", "Args")}
#: The harnesses whose `ready` asks turns which guards the session runs.
SESSION_GUARDS = {"antigravity": "Antigravity", "claude": "Claude"}
#: The ends of an MCP tool's name that navigate a browser.
NAVIGATE_TOOLS = ("browser_navigate", "browser_tabs")
#: How many entries of the protected folders a removing `find`'s name filters are tested
#: against in one call, and for how many seconds; a walk cut by either is refused.
WALK_ENTRIES = 200_000
WALK_S = 1.0
#: How long, in seconds, one call's reads of the open records and `DevToolsActivePort`
#: files together try again a read Windows refuses while the file is being written.
ENDPOINT_READS_S = 0.2
#: How many scripts deep the loader-variable search reads.
SCRIPT_DEPTH = 3
#: The largest driver config file read, in bytes.
CONFIG_MAX_BYTES = 256 * 1024

#: The variables that load code into a process before it runs its own (`DYLD_*` too).
LOADER_VARIABLES = frozenset({"LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONHOME", "PYTHONPATH",
                              "PYTHONSTARTUP", "PYTHONUSERBASE"})
#: Programs that run a command in a namespace of their own.
WRAPPERS = frozenset({"bwrap", "firejail", "nsenter", "unshare"})
#: Commands known only to read the paths they name.
READ_ONLY = frozenset({
    "basename", "bat", "cat", "cd", "chdir", "cmp", "cut", "diff", "dir", "dirname", "du",
    "echo", "egrep", "eza", "fd", "fgrep", "file", "findstr", "gc", "gci", "get-childitem",
    "get-content", "get-item", "gi", "grep", "head", "hexdump", "jq", "less", "ls",
    "md5sum", "more", "nl", "od", "popd", "printf", "push-location", "pushd", "pwd",
    "readlink", "realpath", "resolve-path", "rg", "select-string", "set-location",
    "sha1sum", "sha256sum", "sha512sum", "shasum", "sl", "sls", "stat", "strings", "tac",
    "tail", "test", "test-path", "tree", "type", "wc", "where", "which", "write-host",
    "write-output", "xxd",
})
#: `git`'s subcommands that change no file they name.
GIT_READS = frozenset({"add", "blame", "commit", "describe", "diff", "grep", "log",
                       "ls-files", "rev-parse", "shortlog", "show", "status"})
#: Engines' program names, `.exe` dropped and in lower case.
ENGINE_NAMES = frozenset({"chrome", "chromium", "chromium-browser", "google chrome",
                          "google-chrome", "google-chrome-stable"})
#: Drivers' program names.
DRIVERS = frozenset({"playwright", "playwright-cli"})
#: Programs that run a package's program by name.
RUNNERS = frozenset({"bunx", "npx", "pnpm", "pnpx", "yarn"})
#: Commands that copy files, by family.
COPIERS = frozenset({"copy", "copy-item", "cp", "cpi", "ditto", "robocopy", "rsync", "scp",
                     "xcopy"})
MOVERS = frozenset({"mi", "move", "move-item", "mv"})
#: Commands that remove what they name, and PowerShell's and cmd's that remove a tree
#: only when told to.
REMOVERS = frozenset({"rm", "rmdir", "shred", "unlink"})
#: Commands that write the files they name, beside `sed -i`, and the switches of each
#: writer that take a value as the next word.
WRITERS = frozenset({"tee", "truncate"})
WRITER_VALUED = {"sed": frozenset({"--expression", "--file", "--line-length", "-e", "-f",
                                   "-l"}),
                 "truncate": frozenset({"--reference", "--size", "-r", "-s"})}
PS_REMOVERS = frozenset({"del", "erase", "rd", "remove-item", "ri", "rm", "rmdir"})
CMD_REMOVERS = frozenset({"del", "erase", "rd", "rmdir"})
#: Inline-code programs and the switches that take their code.
INLINE = {"node": ("-e", "--eval", "-p", "--print"), "perl": ("-e", "-E"),
          "python": ("-c",), "py": ("-c",), "ruby": ("-e",),
          "deno": ("eval",), "bun": ("-e", "--eval")}
#: Words in an inline program that make it a browser connection.
CONNECT_FORMS = ("connect_over_cdp", "connectOverCDP", "connect(", "launch_persistent_context",
                 "launchPersistentContext")
#: `find` words that make a name filter able to match anything.
FIND_CAN_MATCH = frozenset({"!", "-iregex", "-ipath", "-iwholename", "-not", "-o", "-or",
                            "-path", "-prune", "-regex", "-wholename"})
FIND_RUNS = frozenset({"-exec", "-execdir", "-ok", "-okdir"})
FIND_WRITES = frozenset({"-fls", "-fprint", "-fprint0", "-fprintf"})
#: `find` actions that print the names they reach, for an `xargs` after it.
FIND_PRINTS = frozenset({"-ls", "-print", "-print0", "-printf"})
#: Engine switches that print and leave, opening no store.
ENGINE_INFO = frozenset({"--help", "--product-version", "--version"})
#: Commands that change the folder the commands after them run in.
CD_COMMANDS = frozenset({"cd", "chdir", "push-location", "pushd", "set-location", "sl"})
#: `xargs`'s switches that take a value.
XARGS_VALUED = frozenset({"--arg-file", "--delimiter", "--max-args", "--max-procs", "-E", "-I",
                          "-L", "-P", "-a", "-d", "-n", "-s"})
#: `moxi config` verbs that change a module's config.
CONFIG_CHANGES = frozenset({"edit", "reset", "set", "unset"})

_ENDPOINT = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)[:](\d{2,5})")
_PORT_SWITCH = re.compile(r"--remote-debugging-port[= ](\d{2,5})")
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://\S+")
_BARE_HOST = re.compile(r"(?:[a-z0-9-]+\.)+[a-z]{2,}(?:[/?#]\S*)?", re.IGNORECASE)
_WINDOWS = sys.platform == "win32"
_FOLD = _WINDOWS or sys.platform == "darwin"

PREFIX = "Refused before it ran (browsers profile-open guard): "
STATE = (PREFIX + "{what} {path}, which is browsers' {kind} ({root}). Agents change "
         "browsers' config and state only through `moxi browsers`, whose own checks "
         "decide; a person act names the command for the person.")
STORE = (PREFIX + "{what} {path}, profile {profile}'s registered browser store ({root}). "
         "An agent uses a profile only through `moxi browsers open {profile}`.")
COPY = (PREFIX + "{what} {path}, and the signed-in browser store {root} is never copied: "
        "the person signs in to each profile by hand inside it.")
ENDPOINT = (PREFIX + "{what} profile {profile}'s browser at port {port}, which {holder} "
            "holds. Attach only to a browser your own session opened with `moxi browsers "
            "open`.")
LAUNCH = (PREFIX + "{what} profile {profile}'s registered store {root}. An agent opens a "
          "profile only with `moxi browsers open {profile}`.")
URL = (PREFIX + "{what} {url}, {why}. Agents keep to a profile's sites and never open "
       "sign-in, mail, recovery or security pages; a challenge goes to the person.")
LOADED = (PREFIX + "`moxi browsers` here runs behind {how}, which can load code before the "
          "verb's own checks. Run `moxi browsers` plainly.")
CONFIG = (PREFIX + "`moxi config {verb} browsers` changes browsers' config, which the "
          "person changes; an agent asks the person and runs it only once they approve.")
UNPLACED = (PREFIX + "this call is too long to check whole, and its `{name}` {what} "
            "{word}, which the guard can't place without reading all of it. Run it in "
            "parts.")
UNREAD_ARGUMENTS = (PREFIX + "the `{key}` of this {what} isn't a JSON object, so the URL it "
                    "opens can't be checked against profile {profile}'s sites. Give "
                    "`{key}` as an object.")
SCRIPT = (PREFIX + "this {name} runs the script {path}, which the guard can't read to "
          "check ({why}). Give the script in the call's own `Script`, or keep it under "
          "{limit} bytes.")
TOO_LARGE = (PREFIX + "this {name} can remove under {root}, {kind}, which is too large "
             "to check against its name filters. Search a folder that leaves it out.")

_said: set[str] = set()
_lock = _thread.allocate_lock()


class _Refused(Exception):
    """Carries a refusal out of the walk."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# --- the judge ---------------------------------------------------------------------------

def reset() -> None:
    """Forget the logged kinds (tests)."""
    with _lock:
        _said.clear()


def judge(call):
    """turns' judge for `browsers.profile-open`: None, or turns' `Deny(reason)`. Raises what
    `decide` raises, each kind logged once."""
    try:
        reason = decide(call)
    except Exception:
        _fail("judge", "the profile-open guard could not check a call")
        raise
    if reason is None:
        return None
    try:
        return _turns().Deny(reason)
    except Exception:
        _fail("turns", "the profile-open guard could not reach turns for its refusal")
        raise


def decide(call, *, places: Places | None = None, policy=None,
           associations: Mapping[str, str] | None = None) -> str | None:
    """The refusal for `call`, or None to let it run. `places` are the account's
    (`of_account()` when None) and `policy` its config (`settings.read_at(places)` when
    None). `associations` maps an MCP server's name to the profile whose browser it
    drives; with none, an MCP navigation passes. Raises when it can't check."""
    harness = getattr(call, "harness", None)
    tool = getattr(call, "tool", None)
    if harness not in CALLS or not isinstance(tool, str) or not _covered(harness, tool):
        return None
    tool_input = getattr(call, "input", None)
    if not isinstance(tool_input, Mapping):
        return None
    if places is None:
        places = of_account()
    if policy is None:
        from . import settings

        policy = settings.read_at(places)
    guarded = Guarded(places, policy)
    cwd = _absolute(getattr(call, "cwd", None))
    home = str(places.home)
    session = getattr(call, "session_id", None)
    if (harness, tool) in MCP_CALLS:
        server_key, tool_key, input_key = MCP_CALLS[harness, tool]
        server, inner, given = (tool_input.get(server_key), tool_input.get(tool_key),
                                tool_input.get(input_key))
        if not (isinstance(server, str) and isinstance(inner, str)
                and inner.endswith(NAVIGATE_TOOLS)):
            return None
        if isinstance(given, str):
            try:
                given = json.loads(given)
            except ValueError:
                pass
        if not isinstance(given, Mapping):
            profile_name = (associations or {}).get(server)
            if profile_name is None:
                return None
            return UNREAD_ARGUMENTS.format(what=f"{server}'s {inner}", key=input_key,
                                           profile=profile_name)
        return _navigation(f"{server}'s {inner}", given, guarded, associations or {},
                           server=server, inner=inner)
    if (harness, tool) in SCRIPTS:
        return _script(tool, tool_input, SCRIPTS[harness, tool], guarded, session, home, cwd)
    if harness == "grok" and (tool == GROK_MCP or tool.endswith(NAVIGATE_TOOLS)) \
            and "tool_name" in tool_input:
        inner, inner_input = tool_input.get("tool_name"), tool_input.get("tool_input")
        if isinstance(inner, str) and inner.endswith(NAVIGATE_TOOLS) \
                and isinstance(inner_input, Mapping):
            return _navigation(inner, inner_input, guarded, associations or {})
        return None
    if tool.endswith(NAVIGATE_TOOLS):
        return _navigation(tool, tool_input, guarded, associations or {})
    if harness == "grok" and tool == GROK_MCP:
        return None
    if tool in SHELLS.get(harness, ()):
        command = _command_of(harness, tool, tool_input)
        if command is None:
            return None
        if isinstance(command, (list, tuple)):
            dialects = ("sh",)
        elif (own := DIALECTS.get(harness, {}).get(tool)) is not None:
            dialects = (own,)
        elif (harness, tool) in EITHER_SHELL and sys.platform == "win32":
            dialects = ("sh", "powershell")
        else:
            dialects = _turns_shell().call_dialects(call, sys.platform)
        if harness == "muse":
            cwd = _joined(tool_input.get("workdir"), cwd, home) or cwd
        for dialect in dialects:
            reason = _shell(command, dialect, cwd, home, guarded, session)
            if reason is not None:
                return reason
        return None
    if harness == "grok":
        written = [tool_input.get("file_path")] if tool in GROK_WRITES else []
    else:
        written = [touched.path for touched in _turns_guards().touched_files(call)]
    for one_path in written:
        path = _joined(one_path, cwd, home)
        if path is None:
            continue
        hit = guarded.inside(path)
        if hit is not None:
            return _protected_reason(f"this {tool} writes", path, hit)
    return None


def _command_of(harness: str, tool: str, tool_input: Mapping) -> object:
    """The shell text a call runs: its `command`, or for Antigravity the field turns adds it
    from, `run_command`'s `CommandLine` or the `Input` `manage_task` types into a running
    shell; None for a `manage_task` that types nothing."""
    command = tool_input.get("command")
    if command is not None or harness != "antigravity":
        return command
    if tool == "run_command":
        return tool_input.get("CommandLine")
    if tool_input.get("Action") == "send_input" and isinstance(tool_input.get("Input"), str):
        return tool_input["Input"]
    return None


def _covered(harness: str, tool: str) -> bool:
    for pattern in CALLS[harness]:
        if fnmatch.fnmatchcase(tool, pattern):
            return True
    return harness == "opencode" and tool == "shell"


# --- a program a PATH shim runs -----------------------------------------------------------

#: The variables playwright-cli reads from its environment that pick a store, an endpoint
#: and a config file.
DRIVER_STORE_VARIABLES = ("PLAYWRIGHT_MCP_USER_DATA_DIR",)
DRIVER_ENDPOINT_VARIABLES = ("PLAYWRIGHT_MCP_CDP_ENDPOINT",)
DRIVER_CONFIG_VARIABLES = ("PLAYWRIGHT_MCP_CONFIG",)
#: The config file playwright-cli reads from the working folder when no `--config` names
#: one, and from the home folder always.
DRIVER_CONFIG_FILE = (".playwright", "cli.config.json")
#: The engine switch that names a store; without it an engine opens its default store.
STORE_SWITCH = "--user-data-dir"


@dataclass(frozen=True)
class _ArgWord:
    """One word of a program's argv, read as turns' `ShellWord` is: quoted by nothing."""

    text: str
    position: int
    subs: tuple = ()
    is_sub: bool = False
    quote: str | None = None


@dataclass(frozen=True)
class _ArgPath:
    """A path one argv word names, as turns' `ShellPath` gives one: whole, no pattern."""

    path: str
    word: _ArgWord
    bare: bool = False
    pattern: str | None = None
    complete: bool = True
    redirect: str | None = None


@dataclass(frozen=True)
class _ArgCommand:
    words: tuple[_ArgWord, ...]
    redirects: tuple = ()


def judge_program(name: str, args, *, env: Mapping[str, str], cwd: str,
                  session: str | None = None, places: Places | None = None,
                  policy=None) -> str | None:
    """The refusal for running the program `name` with the words `args` (already split,
    no shell between), the environment `env` and the working folder `cwd`, or None to let
    it run. An engine's launch is judged by G1 (`_launch`) and a driver's by G2 (`_driver`),
    as a shell call's are; any other program passes. Beside the words: a driver's store,
    endpoint and config variables (`DRIVER_*_VARIABLES`) and its config files in `cwd`
    and the home folder; an engine's default store as `env` places it, when no
    `--user-data-dir` is given. `session` is the caller's agent session id, whose own
    endpoint a driver may attach to. Raises when it can't check, as `decide` does."""
    if places is None:
        places = of_account()
    if policy is None:
        from . import settings

        policy = settings.read_at(places)
    guarded = Guarded(places, policy)
    cwd = os.path.abspath(cwd)
    home = str(places.home)
    one = _argv_command(name, [str(arg) for arg in args], cwd, home)
    try:
        engine = _engine(one, guarded)
        if engine is not None:
            words = one.words[engine[1]:]
            if not any(w == STORE_SWITCH or w.startswith(STORE_SWITCH + "=")
                       or w in ENGINE_INFO for w in words):
                one.paths += [_ArgPath(path, _ArgWord("", -1))
                              for path in _default_stores(engine[0], env)]
            _launch(one, engine, guarded)
        elif one.name in DRIVERS:
            env_home = env.get("USERPROFILE" if _WINDOWS else "HOME") or home
            for variable in DRIVER_STORE_VARIABLES:
                path = _joined(env.get(variable, ""), cwd, env_home)
                if path is not None:
                    one.paths.append(_ArgPath(path, _ArgWord(variable, -1)))
            configs = [path for path in (
                *(_joined(env.get(v, ""), cwd, env_home) for v in DRIVER_CONFIG_VARIABLES),
                os.path.join(cwd, *DRIVER_CONFIG_FILE),
                os.path.join(env_home, *DRIVER_CONFIG_FILE)) if path]
            _driver(one, guarded, session, configs=configs,
                    attach=[env.get(v, "") for v in DRIVER_ENDPOINT_VARIABLES])
    except _Refused as exc:
        return exc.reason
    return None


def _argv_command(name: str, args: list[str], cwd: str, home: str) -> _Command:
    """`name` and `args` as the judge reads a simple command: each word that looks like a
    path, each `--name=value`'s value and each word after an option, joined to `cwd`."""
    words = [name, *args]
    argv_words = tuple(_ArgWord(text, k) for k, text in enumerate(words))
    one = _Command(_ArgCommand(argv_words), "powershell" if _WINDOWS else "sh", _WINDOWS, 0,
                   _base(name), words)
    for k, text in enumerate(args, 1):
        if text.startswith("-"):
            value = text.partition("=")[2]
        else:
            after_option = k > 1 and args[k - 2].startswith("-") and "=" not in args[k - 2]
            value = text if _looks_like_path(text) or "\\" in text or after_option else ""
        if not value or "://" in value:
            continue
        path = _joined(value, cwd, home)
        if path is not None:
            found = _ArgPath(path, argv_words[k], bare=not _looks_like_path(value))
            one.paths.append(found)
            one.by_position.setdefault(k, []).append(found)
    return one


def _default_stores(engine: str, env: Mapping[str, str]) -> list[str]:
    """Where `engine` keeps its default store when `env` is its environment: on Linux
    under `CHROME_CONFIG_HOME`, else `XDG_CONFIG_HOME`, else the home's `.config`; on
    macOS and Windows under the home and Local AppData `env` names."""
    found = engines.ENGINES[engine]
    system = engines.system()
    if system == "windows":
        base = env.get("LOCALAPPDATA", "")
        return [os.path.join(base, *parts) for parts in found.windows_stores] if base else []
    home = env.get("HOME", "")
    if system == "mac":
        return [os.path.join(home, *parts) for parts in found.mac_stores] if home else []
    config = env.get("CHROME_CONFIG_HOME") or env.get("XDG_CONFIG_HOME") or (
        os.path.join(home, ".config") if home else "")
    return [os.path.join(config, parts[-1]) for parts in found.linux_stores[:1]] if config \
        else []


# --- what is protected --------------------------------------------------------------------

@dataclass(frozen=True)
class Endpoint:
    """A registered browser's debugging port, its profile and the session that holds it
    ("" for the person's open, or a port no open record names)."""

    port: int
    profile: str
    session: str


@dataclass(frozen=True)
class Root:
    """One protected path: what it is (`config file`, `state folder`, `data folder`,
    `store`, `personal store`), the profile it belongs to, and its compared forms."""

    path: str
    kind: str
    profile: str = ""
    forms: tuple[str, ...] = field(default=(), compare=False)


class Guarded:
    """The paths and endpoints one call is judged against, each found when first asked."""

    def __init__(self, places: Places, policy):
        self.places = places
        self.policy = policy
        #: The entries a `find` filter test has walked in this call, and when it stops.
        self.walked = 0
        self.walk_ends: float | None = None

    @cached_property
    def roots(self) -> tuple[Root, ...]:
        """browsers' own folders and the registered stores: nothing but a read reaches
        them."""
        out = [_root(self.places.config_file, "config file"),
               _root(self.places.state_dir, "state folder"),
               _root(self.places.data_dir, "data folder")]
        for profile in self.policy.profiles:
            out.append(_root(Path(profile.store_dir), "store", profile.name))
        return tuple(out)

    @cached_property
    def stores(self) -> tuple[Root, ...]:
        return tuple(root for root in self.roots if root.kind == "store")

    @cached_property
    def personal(self) -> tuple[Root, ...]:
        """The stores no copy may reach: registered, the person's own, and signed-in
        stores no profile registers."""
        out = list(self.stores)
        out += [_root(path, "personal store") for _, path in engines.own_stores(self.places)]
        out += [_root(path, "personal store")
                for path, _ in signed_in_stores(self.places, self.policy)]
        return tuple(out)

    @cached_property
    def endpoints(self) -> tuple[Endpoint, ...]:
        found: dict[int, Endpoint] = {}
        until = time.monotonic() + ENDPOINT_READS_S
        for profile in self.policy.profiles:
            try:
                record = lock.read_open(self.places, profile.name, until)
            except Exception:  # noqa: BLE001 - an unread record names no holder
                record = None
            if record is not None and record.endpoint:
                port = _port(record.endpoint)
                if port is not None:
                    session = record.owner.session if record.owner.kind == "agent" else ""
                    found[port] = Endpoint(port, profile.name, session)
            active = Path(profile.store_dir) / "DevToolsActivePort"
            try:
                first = lock.read_text(active, until).splitlines()[:1]
            except (OSError, UnicodeError):
                first = []
            if first and first[0].strip().isdigit():
                port = int(first[0].strip())
                found.setdefault(port, Endpoint(port, profile.name, ""))
        return tuple(found.values())

    def inside(self, path: str) -> Root | None:
        """The root of `roots` that `path` is at or under."""
        return _inside(path, self.roots)

    def profile(self, name: str):
        for profile in self.policy.profiles:
            if profile.name == name:
                return profile
        return None


def _root(path: Path, kind: str, profile: str = "") -> Root:
    text = os.path.normpath(os.fspath(path))
    forms = {_key(text)}
    try:
        forms.add(_key(os.path.realpath(text)))
    except (OSError, ValueError):
        pass
    return Root(text, kind, profile, tuple(sorted(forms)))


def _inside(path: str, roots: Iterable[Root]) -> Root | None:
    keys = _forms(path)
    for root in roots:
        if any(_within(key, form) for key in keys for form in root.forms):
            return root
    return None


def _above(path: str, roots: Iterable[Root]) -> Root | None:
    keys = _forms(path)
    for root in roots:
        if any(_within(form, key) and form != key for key in keys for form in root.forms):
            return root
    return None


def signed_in_stores(places: Places, policy) -> list[tuple[Path, tuple]]:
    """The browser stores beside the engines' own (a folder holding a `Local State` in the
    folder above an own store, and that folder itself) and in `doctor.scan_dirs` that
    hold a sign-in and are neither registered nor the person's own: `(store, accounts)`
    pairs in path order."""
    own = {_key(os.fspath(path)) for _, path in engines.own_stores(places)}
    registered = {_key(one.store_dir) for one in policy.profiles}
    tops = {path.parent for _, path in engines.own_stores(places)}
    scan = [places.home / one[2:] if one.startswith("~") else Path(one)
            for one in policy.scan_dirs]
    candidates = set()
    for candidate_dir in [*tops, *scan]:
        if (candidate_dir / stores.LOCAL_STATE).is_file():
            candidates.add(candidate_dir)
        try:
            children = [one for one in candidate_dir.iterdir() if one.is_dir()]
        except OSError:
            continue
        candidates.update(one for one in children if (one / stores.LOCAL_STATE).is_file())
    found = []
    for store in sorted(candidates):
        if _key(os.fspath(store)) in own or _key(os.fspath(store)) in registered:
            continue
        accounts, _ = stores.signed_in(store)
        if accounts:
            found.append((store, accounts))
    return found


# --- a shell call ------------------------------------------------------------------------

@dataclass
class _Command:
    """One simple command as the judge reads it."""

    command: object
    dialect: str
    windows: bool
    index: int | None
    name: str
    words: list[str]
    paths: list = field(default_factory=list)
    redirects: list = field(default_factory=list)
    by_position: dict[int, list] = field(default_factory=dict)

    @property
    def args(self) -> list[str]:
        return self.words[(self.index or 0) + 1:] if self.index is not None else self.words

    def word_paths(self, position: int) -> list:
        return self.by_position.get(position, [])

    def arg_words(self) -> list:
        """The command's argument `ShellWord`s, past its command word."""
        start = (self.index + 1) if self.index is not None else 0
        return list(self.command.words[start:])


def _shell(command: object, dialect: str, cwd: str | None, home: str, guarded: Guarded,
           session: str | None) -> str | None:
    shell_paths = _turns(SHELL_INTERFACE).shell_paths
    read = shell_paths(command, dialect=dialect, cwd=cwd, home=home, windows=_WINDOWS)
    seen = _read_all(command, dialect)
    loader = any(_sets_loader(one.command) for one in seen)
    try:
        for one in seen:
            _judge_whole(one, guarded, truncated=read.truncated, cwd=cwd, home=home)
        commands = _commands(read, seen)
        for position, one in enumerate(commands):
            _judge_command(one, commands[:position], guarded, session, home, loader=loader)
    except _Refused as exc:
        return exc.reason
    return None


@dataclass(frozen=True)
class _Seen:
    """One command of the call as `read_shell` reads it, whatever paths it names, and
    whether a command that changes folder runs before it in the call."""

    command: _Command
    after_cd: bool


def _simple(command, dialect: str, *, windows: bool) -> _Command:
    """`command` (a `ShellCommand`) as the judge reads it, with no paths yet."""
    words = [w.text for w in command.words]
    index = _turns_shell().command_word_index(command, dialect=dialect)
    name = _base(words[index]) if index is not None and index < len(words) else ""
    if index is None and dialect == "cmd" and words and words[0].lower() == "start":
        name = "start"
    return _Command(command, dialect, windows, index, name, words)


def _read_all(command: object, dialect: str) -> list[_Seen]:
    """Every command of the call and of the scripts it hands a shell (`SCRIPT_DEPTH`
    deep), in the order they run, a script's after the command that hands it over. No
    limit of the path reader's reaches this."""
    if isinstance(command, (list, tuple)):
        command, dialect = shlex.join(str(word) for word in command), "sh"
    shell = _turns_shell()
    out: list[_Seen] = []

    def read(text: object, at: str, depth: int) -> None:
        shell_text = shell.read_shell(text, dialect=at)
        scripts: dict[int, list] = {}
        if depth < SCRIPT_DEPTH:
            for script in shell.shell_scripts(shell_text, dialect=at):
                scripts.setdefault(script.command_index, []).append(script)
        for k, one in enumerate(shell_text.commands):
            simple = _simple(one, at, windows=_WINDOWS)
            out.append(_Seen(simple, any(s.command.name in CD_COMMANDS for s in out)))
            for script in scripts.get(k, ()):
                read(script.text, script.dialect, depth + 1)

    read(command, dialect, 0)
    return out


def _commands(read, seen: list[_Seen]) -> list[_Command]:
    """The commands `read` names paths for, each with its paths (globbed words by their
    pattern alone, bare words only for operands), in the order `seen` runs them."""
    out: dict[int, _Command] = {}
    patterned: set[tuple[int, int]] = set()
    runs: dict[object, int] = {}
    for at, one in enumerate(seen):
        runs.setdefault(one.command.command, at)
    for path in read.resolved:
        if path.pattern is not None:
            patterned.add((id(path.command), path.word.position))
    for path in (*read.written, *read.resolved):
        key = id(path.command)
        one = out.get(key)
        if one is None:
            one = out[key] = _simple(path.command, path.dialect, windows=path.windows)
        if path.pattern is None and not path.complete \
                and (key, path.word.position) in patterned:
            continue
        if path.redirect is not None:
            if ">" in path.redirect:
                one.redirects.append(path)
            continue
        one.paths.append(path)
        one.by_position.setdefault(path.word.position, []).append(path)
    return sorted(out.values(), key=lambda one: runs.get(one.command, len(seen)))


def _judge_whole(seen: _Seen, guarded: Guarded, *, truncated: bool, cwd: str | None,
                 home: str) -> None:
    """The rules that read a command whatever paths the path reader gave it: `moxi
    config`, an engine launch, and, in a call the reader cut short, a removal, move, copy
    or write redirect."""
    one = seen.command
    if one.name == "moxi":
        _moxi_config(one)
    engine = _engine(one, guarded)
    if engine is not None:
        _launch(one, engine, guarded)
    if truncated:
        _placed(seen, guarded, cwd, home)


def _judge_command(one: _Command, earlier: list[_Command], guarded: Guarded,
                   session: str | None, home: str, *, loader: bool) -> None:
    name = one.name
    for path in one.redirects:
        _refuse_inside(path, guarded.roots, f"the shell command `{name or '?'}` writes")
    if name == "moxi":
        _moxi(one, loader=loader)
        return
    if name in WRAPPERS and _runs_browsers(one.words):
        raise _Refused(LOADED.format(how=f"`{name}`, a namespace wrapper"))
    what = f"the shell command `{name}` names" if name else "the shell command names"
    if _inline(one, guarded, session, home):
        return
    if _read_only(one):
        return
    engine = _engine(one, guarded)
    if engine is not None:
        _launch(one, engine, guarded)
    if name in DRIVERS or _runner_driver(one):
        _driver(one, guarded, session)
    _copy_archive(one, guarded)
    for path in one.paths:
        if path.bare and not _operand(one, path):
            continue
        _refuse_inside(path, guarded.roots, what)
    _ancestors(one, earlier, guarded)


def _sets_loader(one: _Command) -> bool:
    """Whether `one` sets a loader variable: `VAR=...` before a command or after `export`,
    `env` or cmd's `set`, or PowerShell's `$env:VAR = ...`."""
    words = one.words
    return any(_loader_assignment(word, words[k + 1:k + 2]) for k, word in enumerate(words))


# --- a call the path reader cut short -------------------------------------------------------

def _placed(seen: _Seen, guarded: Guarded, cwd: str | None, home: str) -> None:
    """In a call the path reader cut short, whose bare words and settled values it
    dropped: refuses a recognized removal, move, copy or write redirect with a word the
    judge can't place itself (a variable, a substitution, or a relative word after a
    folder change), and judges a relative word with no folder change before it in the
    call's own folder. Absolute words are in the reader's `written`, judged as always."""
    one = seen.command
    for redirect in one.command.redirects:
        if ">" in redirect.operator and redirect.target is not None:
            _place(one, redirect.target, guarded, cwd, home, "writes",
                   after_cd=seen.after_cd, recursive=False)
    name = one.name
    if name == "xargs":
        inner = _xargs_inner(one.args)
        if inner in REMOVERS | COPIERS | MOVERS:
            raise _Refused(UNPLACED.format(name=f"xargs {inner}", what="takes",
                                           word="the names its input gives"))
        return
    if name == "find":
        if not _find_removes(one.args):
            return
        words, recursive = _find_top_words(one), True
    elif name in REMOVERS | PS_REMOVERS | CMD_REMOVERS | MOVERS | COPIERS:
        words = [w for w in one.arg_words() if not _is_option(w.text, one)]
        recursive = name in MOVERS or _recursive_rm(one) or (
            one.dialect == "powershell" and _ps_recurse(one.args)) or (
            one.dialect == "cmd" and any(a.lower() == "/s" for a in one.args))
    elif name in WRITERS or (name == "sed" and not _read_only(one)):
        for word in _written_files(one):
            _place(one, word, guarded, cwd, home, "writes", after_cd=seen.after_cd,
                   recursive=False)
        return
    else:
        return
    for word in words:
        _place(one, word, guarded, cwd, home, "names", after_cd=seen.after_cd,
               recursive=recursive)


def _written_files(one: _Command) -> list:
    """The words naming the files `tee`, `truncate` or an in-place `sed` writes: each
    operand but an option's value, and for `sed` its script when no `-e` or `-f` gives
    one. An empty word (BSD `sed -i ''`) names none."""
    valued = WRITER_VALUED.get(one.name, frozenset())
    out, skip, script = [], False, one.name == "sed"
    if script and any(a in ("-e", "-f") or a.startswith(("--expression", "--file"))
                      for a in one.args):
        script = False
    for word in one.arg_words():
        text = word.text
        if skip:
            skip = False
        elif text in valued:
            skip = True
        elif _is_option(text, one) or not text:
            continue
        elif script:
            script = False
        else:
            out.append(word)
    return out


def _place(one: _Command, word, guarded: Guarded, cwd: str | None, home: str, what: str,
           *, after_cd: bool, recursive: bool) -> None:
    text = word.text
    rooted = _rooted(text, one.dialect)
    if _unknown(word, one.dialect) or (after_cd and not rooted):
        shown = text.replace("\0", "$(...)")
        raise _Refused(UNPLACED.format(name=one.name or "?", what=what, word=f"`{shown}`"))
    if rooted:
        return
    wild = re.search(r"[*?\[]", text)
    if wild:
        head = text[:wild.start()]
        cut = max(head.rfind("/"), head.rfind("\\"))
        text = head[:cut + 1] if cut >= 0 else "."
    path = _joined(text, cwd, home)
    if path is None:
        return
    hit = _inside(path, guarded.roots)
    if hit is None and (recursive or wild):
        hit = _above(path, guarded.roots)
    if hit is not None:
        raise _Refused(_protected_reason(f"this {one.name} {what}", path, hit))


def _rooted(text: str, dialect: str) -> bool:
    if text == "~" or text.startswith(("~/", "~\\", "$HOME", "${HOME}")):
        return True
    if dialect != "sh" or _WINDOWS:
        return ntpath.isabs(text) or posixpath.isabs(text)
    return posixpath.isabs(text)


def _unknown(word, dialect: str) -> bool:
    """Whether `word`'s text holds a substitution or a variable other than a leading
    home folder, so that only running it says where it points."""
    text = word.text
    if word.subs or word.is_sub or "\0" in text:
        return True
    for prefix in ("${HOME}", "$HOME"):
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    if dialect == "cmd":
        return "%" in text or "!" in text
    if dialect == "sh" and word.quote == "single":
        return False
    return "$" in text


def _loader_assignment(word: str, after: list[str]) -> bool:
    if word[:5].lower() == "$env:":
        variable, eq, _ = word[5:].partition("=")
        if not eq and after[:1] != ["="]:
            return False
        variable = variable.upper() if _WINDOWS else variable
    else:
        variable, eq, _ = word.partition("=")
        if not eq:
            return False
    return variable in LOADER_VARIABLES or variable.startswith("DYLD_")


def _runs_browsers(words: list[str]) -> bool:
    for k, word in enumerate(words[:-1]):
        if _base(word) == "moxi" and words[k + 1] == "browsers":
            return True
    return False


def _moxi_config(one: _Command) -> None:
    args = [a for a in one.args if not a.startswith("-")]
    if args[:1] == ["config"] and len(args) >= 3 and args[1] in CONFIG_CHANGES \
            and args[2] == "browsers":
        raise _Refused(CONFIG.format(verb=args[1]))


def _moxi(one: _Command, *, loader: bool) -> None:
    args = [a for a in one.args if not a.startswith("-")]
    if args[:1] != ["browsers"]:
        return
    before = one.words[:one.index or 0]
    loaded = [w.partition("=")[0] for w in before if _loader_assignment(w, [])]
    if loaded or loader:
        how = f"the loader variable {loaded[0]}" if loaded else "a loader variable this call sets"
        raise _Refused(LOADED.format(how=how))
    wrapped = [_base(w) for w in before if _base(w) in WRAPPERS]
    if wrapped:
        raise _Refused(LOADED.format(how=f"`{wrapped[0]}`, a namespace wrapper"))


def _read_only(one: _Command) -> bool:
    name, args = one.name, one.args
    if name in READ_ONLY:
        return True
    if name == "sed":
        return not any(a.startswith("-i") or a.startswith("--in-place") for a in args)
    if name == "find":
        return not any(a == "-delete" or a in FIND_RUNS or a in FIND_WRITES for a in args)
    if name == "git":
        sub = next((a for a in args if not a.startswith("-")), "")
        return sub in GIT_READS
    return False


def _operand(one: _Command, path) -> bool:
    """Whether a bare word (`path`) is an operand of a command that removes, moves or
    copies, so that the folder it runs in places it."""
    del path
    return one.name in REMOVERS | PS_REMOVERS | COPIERS | MOVERS | {"xargs", "find"}


# --- inline code, engines and drivers ------------------------------------------------------

def _inline(one: _Command, guarded: Guarded, session: str | None, home: str) -> bool:
    """Refuses inline code naming a protected path, or attaching to a held endpoint;
    True when `one` runs inline code and passes."""
    name = one.name
    switches = INLINE["python"] if re.fullmatch(r"python[0-9.]*", name) else INLINE.get(name)
    if not switches:
        return False
    words = one.args
    code = [words[k + 1] for k, w in enumerate(words[:-1]) if w in switches]
    code += [w[len(s):] for w in words for s in switches if s.startswith("--")
             and w.startswith(s + "=")]
    if not code:
        return False
    for text in code:
        _code(text, f"the inline code of `{name}`", guarded, session, home)
    return True


def _code(text: str, what: str, guarded: Guarded, session: str | None, home: str) -> None:
    """Refuses code text that names a protected path or attaches to a held endpoint."""
    for root in guarded.roots:
        for form in _texts(root.path, home):
            if form and _text_names(text, form):
                raise _Refused(_protected_reason(f"{what} names", root.path, root))
    if any(form in text for form in CONNECT_FORMS):
        for found in _ENDPOINT.finditer(text):
            _endpoint(int(found.group(1)), guarded, session, f"{what} attaches to")


def _script(tool: str, tool_input: Mapping, fields: tuple[str, str, str], guarded: Guarded,
            session: str | None, home: str, cwd: str | None) -> str | None:
    """A script tool's call judged as inline code: its text, the file it names, read up to
    `CONFIG_MAX_BYTES`, and each string of its arguments. A file it can't read refuses."""
    text_key, path_key, args_key = fields
    texts = [text] if isinstance(text := tool_input.get(text_key), str) else []
    named = tool_input.get(path_key)
    if isinstance(named, str) and named:
        path = _joined(named, cwd, home) or named
        try:
            with open(path, "rb") as fh:
                data = fh.read(CONFIG_MAX_BYTES + 1)
        except OSError as exc:
            return SCRIPT.format(name=tool, path=path, why=exc.strerror or type(exc).__name__,
                                 limit=CONFIG_MAX_BYTES)
        if len(data) > CONFIG_MAX_BYTES:
            return SCRIPT.format(name=tool, path=path, why="it is too large",
                                 limit=CONFIG_MAX_BYTES)
        texts.append(data.decode("utf-8", errors="replace"))
    texts += _strings(tool_input.get(args_key))
    try:
        for text in texts:
            _code(text, f"the script of `{tool}`", guarded, session, home)
    except _Refused as exc:
        return exc.reason
    return None


def _texts(path: str, home: str) -> set[str]:
    """The forms code text may name `path` in: as it is, with `/` for `\\`, with each `\\`
    doubled as a string literal escapes it, and from `~` or `$HOME`."""
    out = {path, path.replace("\\", "/"), path.replace("\\", "\\\\")}
    for prefix in (home, home.replace("\\", "/")):
        if prefix and _key(path).startswith(_key(prefix) + _key(os.sep)):
            rest = path[len(prefix):].lstrip("\\/")
            out.add("~/" + rest.replace("\\", "/"))
            out.add("$HOME/" + rest.replace("\\", "/"))
    return out


def _text_names(text: str, form: str) -> bool:
    if _FOLD:
        return form.casefold() in text.casefold()
    return form in text


def _engine(one: _Command, guarded: Guarded) -> tuple[str, int] | None:
    """`(engine, index of its first argument)` when `one` launches an engine."""
    words, name = one.words, one.name
    if one.index is not None and _is_engine(words[one.index], guarded):
        return _engine_of(words[one.index], guarded), one.index + 1
    if name == "open" and "-a" in one.args:
        k = words.index("-a")
        if k + 1 < len(words) and _is_engine(words[k + 1], guarded):
            return _engine_of(words[k + 1], guarded), k + 2
    if name in ("start-process", "saps", "start") and one.dialect != "cmd":
        for k, word in enumerate(words[(one.index or 0) + 1:], (one.index or 0) + 1):
            if not word.startswith("-") and _is_engine(word, guarded):
                return _engine_of(word, guarded), k + 1
    if name == "start" and one.dialect == "cmd":
        for k, word in enumerate(words[1:], 1):
            if word and not word.startswith("/") and _is_engine(word, guarded):
                return _engine_of(word, guarded), k + 1
    return None


def _is_engine(word: str, guarded: Guarded) -> bool:
    return _engine_of(word, guarded) != ""


def _engine_of(word: str, guarded: Guarded) -> str:
    base = _base(word)
    for engine in engines.ENGINES.values():
        names = {Path(p).name.lower().removesuffix(".exe")
                 for p in engines.usual_binaries(engine.name, guarded.places)}
        if base in names or base == engine.title.lower():
            return engine.name
        named = guarded.policy.engine_path(engine.name)
        if named and _key(word) == _key(os.path.expanduser(named)):
            return engine.name
    return "chrome" if base in ENGINE_NAMES and "chromium" not in base else (
        "chromium" if base in ENGINE_NAMES else "")


def _launch(one: _Command, engine: tuple[str, int], guarded: Guarded) -> None:
    name, start = engine
    what = f"this launch of {engines.ENGINES[name].title} uses"
    for path in one.paths:
        hit = _inside_path(path, guarded.stores)
        if hit is not None:
            raise _Refused(LAUNCH.format(what=what, profile=hit.profile, root=hit.path))
    text = " ".join(one.words[start:])
    for found in _PORT_SWITCH.finditer(text):
        _endpoint(int(found.group(1)), guarded, None, f"this launch of {name} serves")
    if "--user-data-dir" not in text and not any(w in ENGINE_INFO for w in one.words[start:]):
        for engine_name, own in engines.own_stores(guarded.places):
            if engine_name != name:
                continue
            hit = _inside(os.fspath(own), guarded.stores)
            if hit is not None:
                raise _Refused(LAUNCH.format(what=f"this launch of {name} uses its default "
                                             "store, which is", profile=hit.profile,
                                             root=hit.path))


def _runner_driver(one: _Command) -> bool:
    if one.name not in RUNNERS:
        return False
    rest = [a for a in one.args if not a.startswith("-")]
    if one.name in ("pnpm", "yarn") and rest[:1] in (["exec"], ["dlx"]):
        rest = rest[1:]
    return bool(rest) and "playwright" in rest[0]


def _driver(one: _Command, guarded: Guarded, session: str | None, *,
            configs: Iterable[str] = (), attach: Iterable[str] = ()) -> None:
    """Refuses a driver launch or attach on a registered store or a held endpoint, by its
    words and the config files it selects, and `configs` and `attach` (endpoint texts)
    beside them; then checks a holder's `goto`."""
    what = f"the driver command `{one.name}` uses"
    for path in one.paths:
        hit = _inside_path(path, guarded.stores)
        if hit is not None:
            raise _Refused(LAUNCH.format(what=what, profile=hit.profile, root=hit.path))
    held = None
    text = " ".join([*one.words, *attach])
    for found in _ENDPOINT.finditer(text):
        held = _endpoint(int(found.group(1)), guarded, session,
                         f"the driver command `{one.name}` attaches to") or held
    for config in (*_configs(one), *configs):
        held = _driver_config(config, one, guarded, session) or held
    if held is not None:
        _goto(one, held, guarded)


def _configs(one: _Command) -> Iterator[str]:
    words = one.arg_words()
    for k, word in enumerate(words):
        text = word.text
        value = None
        if text == "--config" and k + 1 < len(words):
            value = words[k + 1]
        elif text.startswith("--config="):
            value = word
        if value is None:
            continue
        for path in one.word_paths(value.position):
            if path.pattern is None and path.complete:
                yield path.path
                break


def _driver_config(config: str, one: _Command, guarded: Guarded, session: str | None):
    """Refuses a driver config file that names a registered store or a held endpoint;
    the profile of an endpoint the caller holds, else None."""
    try:
        with open(config, "rb") as fh:
            raw = fh.read(CONFIG_MAX_BYTES + 1)
    except OSError:
        return None
    if len(raw) > CONFIG_MAX_BYTES:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        return None
    config_dir = os.path.dirname(config)
    held = None
    for value in _strings(data):
        for found in _ENDPOINT.finditer(value):
            held = _endpoint(int(found.group(1)), guarded, session,
                             f"the driver config {config} attaches to") or held
        if _looks_like_path(value):
            path = _joined(value, config_dir, str(guarded.places.home))
            hit = _inside(path, guarded.stores) if path else None
            if hit is not None:
                raise _Refused(LAUNCH.format(what=f"the driver config {config} names",
                                             profile=hit.profile, root=hit.path))
    return held


def _strings(data, depth: int = 0) -> Iterator[str]:
    if depth > 16:
        return
    if isinstance(data, str):
        yield data
    elif isinstance(data, Mapping):
        for value in data.values():
            yield from _strings(value, depth + 1)
    elif isinstance(data, list):
        for value in data:
            yield from _strings(value, depth + 1)


def _looks_like_path(value: str) -> bool:
    return value.startswith(("/", "~", "./", "../", ".\\", "..\\")) or bool(
        re.match(r"[A-Za-z]:[\\/]", value)) or ("/" in value and "://" not in value)


def _endpoint(port: int, guarded: Guarded, session: str | None, what: str):
    """Refuses a known endpoint another session or the person holds; its `Endpoint` when
    `session` holds it, else None."""
    for endpoint in guarded.endpoints:
        if endpoint.port != port:
            continue
        if session and endpoint.session == session:
            return endpoint
        holder = f"session {endpoint.session}" if endpoint.session else "the person"
        raise _Refused(ENDPOINT.format(what=what, profile=endpoint.profile, port=port,
                                       holder=holder))
    return None


def _goto(one: _Command, held: Endpoint, guarded: Guarded) -> None:
    args, skip = [], False
    for arg in one.args:
        if skip:
            skip = False
        elif arg.startswith("-"):
            skip = "=" not in arg
        else:
            args.append(arg)
    if not args or args[0] not in ("goto", "open", "navigate", "tab-new"):
        return
    profile = guarded.profile(held.profile)
    for word in args[1:]:
        url = word if _URL.fullmatch(word) else (
            f"https://{word}" if _BARE_HOST.fullmatch(word) else None)
        if url is not None:
            reason = _url_refusal(url, profile, guarded.policy,
                                  f"this `{one.name} {args[0]}` opens")
            if reason is not None:
                raise _Refused(reason)


# --- copies, archives and removals ---------------------------------------------------------

def _copy_archive(one: _Command, guarded: Guarded) -> None:
    name = one.name
    if name in COPIERS or (name == "copy" and one.dialect == "cmd"):
        sources, dest, _ = _copy_operands(one)
        for source in sources:
            for path in source:
                _refuse_personal(path, guarded, f"this {name} copies", above=True)
        if dest is not None:
            for reach in _reaches(one, sources, dest):
                hit = _inside(reach, guarded.personal) or _above(reach, guarded.personal)
                if hit is not None:
                    raise _Refused(COPY.format(what=f"this {name} writes", path=reach,
                                               root=hit.path))
        return
    archive = _archive_sources(one)
    for path in archive:
        _refuse_personal(path, guarded, f"this {name} archives", above=True)


def _refuse_personal(path, guarded: Guarded, what: str, *, above: bool) -> None:
    hit = _inside_path(path, guarded.personal)
    if hit is None and above:
        hit = _above_path(path, guarded.personal)
    if hit is not None:
        raise _Refused(COPY.format(what=what, path=path.path, root=hit.path))


def _archive_sources(one: _Command) -> list:
    name, args, words = one.name, one.args, one.arg_words()
    skip: set[int] = set()
    if name == "tar":
        mode = args[0] if args else ""
        creates = any(a in ("-c", "--create") for a in args) or (
            not mode.startswith("-") and "c" in mode) or (
            mode.startswith("-") and not mode.startswith("--") and "c" in mode)
        if not creates:
            return []
        for k, word in enumerate(words):
            text = word.text
            if text in ("-f", "--file") and k + 1 < len(words):
                skip.add(words[k + 1].position)
            elif text.startswith("--file=") or (k == 0 and not text.startswith("--")
                                                 and "f" in text):
                if text.startswith("--file="):
                    skip.add(word.position)
                elif k + 1 < len(words):
                    skip.add(words[k + 1].position)
            elif text in ("-C", "--directory"):
                pass
    elif name == "zip":
        operands = [w for w in words if not w.text.startswith("-")]
        if operands:
            skip.add(operands[0].position)
    elif name in ("7z", "7za", "7zz"):
        operands = [w for w in words if not w.text.startswith("-")]
        if not operands or operands[0].text != "a":
            return []
        skip.update(w.position for w in operands[:2])
    elif name == "compress-archive":
        for k, word in enumerate(words):
            if word.text.lower().startswith("-destinationpath") and k + 1 < len(words):
                skip.add(words[k + 1].position)
    else:
        return []
    return [path for path in one.paths if path.word.position not in skip
            and not (path.bare and path.word.text.startswith("-"))]


def _copy_operands(one: _Command):
    """`(sources, dest, flags)`: each source word's paths, the destination word's paths,
    and the option words."""
    name, words = one.name, one.arg_words()
    flags = [w.text for w in words if _is_option(w.text, one)]
    target = None
    operands = []
    k = 0
    while k < len(words):
        text = words[k].text
        low = text.lower()
        if name in ("cp", "mv") and text in ("-t", "--target-directory") and k + 1 < len(words):
            target = words[k + 1]
            k += 2
            continue
        if name in ("cp", "mv") and text.startswith("--target-directory="):
            target = words[k]
            k += 1
            continue
        if name in ("copy-item", "cpi", "move-item", "mi") and low in ("-destination",
                                                                        "-dest"):
            if k + 1 < len(words):
                target = words[k + 1]
            k += 2
            continue
        if name in ("copy-item", "cpi", "move-item", "mi") and low in ("-path",
                                                                        "-literalpath"):
            if k + 1 < len(words):
                operands.append(words[k + 1])
            k += 2
            continue
        if name == "rsync" and text in ("-e", "--rsh", "--exclude", "--include", "-f",
                                        "--filter", "--files-from", "--exclude-from",
                                        "--include-from", "--link-dest", "--compare-dest",
                                        "--copy-dest", "--backup-dir", "--partial-dir",
                                        "-T", "--temp-dir", "--chmod", "--chown"):
            k += 2
            continue
        if not _is_option(text, one):
            operands.append(words[k])
        k += 1
    if name == "robocopy":
        operands = operands[:2]
    if target is None and len(operands) >= 2:
        target, operands = operands[-1], operands[:-1]
    elif target is None:
        return [one.word_paths(w.position) for w in operands], None, flags
    sources = [one.word_paths(w.position) for w in operands if not _remote(w.text)]
    if _remote(target.text):
        return sources, None, flags
    return sources, (target, one.word_paths(target.position)), flags


def _is_option(text: str, one: _Command) -> bool:
    if one.dialect == "cmd" or one.name in ("robocopy", "xcopy"):
        return text.startswith("/") and len(text) <= 12 and "\\" not in text \
            and text.count("/") == 1
    return text.startswith("-") and text != "-"


def _remote(text: str) -> bool:
    head, colon, _ = text.partition(":")
    return bool(colon) and "/" not in head and "\\" not in head and len(head) > 1


def _reaches(one: _Command, sources: list, dest) -> Iterator[str]:
    """Each path the copy or move writes: the destination joined to each source's name
    when it is a folder, the whole destination for a source that gives no name."""
    word, paths = dest
    dest_dirs = [p.path for p in paths if p.pattern is None and p.complete]
    if not dest_dirs:
        dest_dirs = [p.path for p in paths]
    is_dir = word.text.endswith(("/", "\\")) or one.name in ("robocopy", "xcopy") \
        or any(w in ("-t", "--target-directory") or w.startswith("--target-directory=")
               for w in one.words) or any(os.path.isdir(f) for f in dest_dirs)
    for dest_dir in dest_dirs:
        if not is_dir:
            yield dest_dir
            continue
        for source in sources:
            if not source:
                continue
            first = source[0]
            if _nameless(one, first):
                yield dest_dir
                continue
            for path in source:
                yield _join(dest_dir, _leaf(path.path), windows=path.windows)


def _nameless(one: _Command, path) -> bool:
    text = path.word.text
    if one.name in ("robocopy", "xcopy") or path.pattern is not None:
        return True
    if text in (".", "..", "./", ".\\") or text.endswith(("/.", "\\.")):
        return True
    return one.name == "rsync" and text.endswith(("/", "\\"))


def _ancestors(one: _Command, earlier: list[_Command], guarded: Guarded) -> None:
    name, args = one.name, one.args
    roots = guarded.roots
    if name in REMOVERS and _recursive_rm(one) or (
            one.dialect == "powershell" and name in PS_REMOVERS and _ps_recurse(args)) or (
            one.dialect == "cmd" and name in CMD_REMOVERS
            and any(a.lower() == "/s" for a in args)):
        for path in one.paths:
            if path.bare and path.word.text.startswith(("-", "/")):
                continue
            _refuse_above(path, roots, f"this {name} removes")
        return
    if name in MOVERS:
        sources, dest, _ = _copy_operands(one)
        for source in sources:
            for path in source:
                _refuse_above(path, roots, f"this {name} moves")
        if dest is not None:
            _refuse_reach(one, sources, dest, roots, f"this {name} writes")
        return
    if name in COPIERS:
        sources, dest, flags = _copy_operands(one)
        if dest is None:
            return
        deleting = (name == "rsync" and any(f.startswith("--delete") for f in flags)) or (
            name == "robocopy" and any(f.lower() in ("/mir", "/purge") for f in flags))
        if deleting:
            for path in dest[1]:
                _refuse_above(path, roots, f"this {name} deletes in")
        _refuse_reach(one, sources, dest, roots, f"this {name} writes")
        return
    if name == "find":
        _find(one, guarded)
        return
    if name == "xargs":
        _xargs(one, earlier, guarded)


def _refuse_reach(one: _Command, sources, dest, roots, what: str) -> None:
    for reach in _reaches(one, sources, dest):
        hit = _inside(reach, roots) or _above(reach, roots)
        if hit is not None:
            raise _Refused(_protected_reason(what, reach, hit))


def _recursive_rm(one: _Command) -> bool:
    if one.name != "rm":
        return False
    for arg in one.args:
        if arg == "--":
            break
        if arg == "--recursive":
            return True
        if arg.startswith("-") and not arg.startswith("--") and ("r" in arg or "R" in arg):
            return True
    return False


def _ps_recurse(args: list[str]) -> bool:
    return any(a.lower().startswith("-r") and "-recurse".startswith(a.lower()[:3])
               for a in args if len(a) >= 2)


def _find(one: _Command, guarded: Guarded, *, producer: bool = False) -> None:
    """Refuses a removing `find`, or one whose names an `xargs` removal takes (`producer`),
    when its expression can match a protected path at or under one of its roots: every
    protected path below a root is tested."""
    if not producer and not _find_removes(one.args):
        return
    roots = guarded.roots
    tops, expression = _find_split(one)
    filters = _find_filters(expression, producer=producer)
    for path in tops:
        _refuse_inside(path, roots, f"this {one.name} removes under")
        for root in roots:
            if _above_path(path, (root,)) is None:
                continue
            if filters is None or _filters_can_match(filters, path.path, root, guarded,
                                                     one.name):
                raise _Refused(_protected_reason(f"this {one.name} can remove", root.path,
                                                 root))


def _find_removes(args: list[str]) -> bool:
    if "-delete" in args:
        return True
    for k, arg in enumerate(args):
        if arg in FIND_RUNS and k + 1 < len(args):
            if _base(args[k + 1]) not in READ_ONLY:
                return True
    return False


def _find_split(one: _Command):
    """`find`'s roots (each with its paths) and its expression words."""
    words = one.arg_words()
    k = 0
    while k < len(words) and words[k].text in ("-H", "-L", "-P"):
        k += 1
    tops = []
    while k < len(words) and not words[k].text.startswith(("-", "(", "!", ")")):
        tops.extend(one.word_paths(words[k].position))
        k += 1
    return tops, [w.text for w in words[k:]]


def _find_top_words(one: _Command) -> list:
    """`find`'s root words."""
    words = one.arg_words()
    k = 0
    while k < len(words) and words[k].text in ("-H", "-L", "-P"):
        k += 1
    out = []
    while k < len(words) and not words[k].text.startswith(("-", "(", "!", ")")):
        out.append(words[k])
        k += 1
    return out


def _find_filters(expression: list[str], *, producer: bool):
    """The `-name` and `-iname` filters that stand before `find`'s first removing action
    (`-delete`, or `-exec`, `-execdir`, `-ok` or `-okdir` of a command that isn't
    read-only), or for an `xargs` `producer` its first printing one, as `(pattern,
    folds)` pairs. `find` reads its expression from left to right, so an action before
    a filter runs on every entry. None when any name can match: a word of
    `FIND_CAN_MATCH` anywhere, or no filter before that action."""
    if any(word in FIND_CAN_MATCH for word in expression):
        return None
    filters = []
    k = 0
    while k < len(expression):
        word = expression[k]
        if word in ("-name", "-iname") and k + 1 < len(expression):
            filters.append((expression[k + 1], word == "-iname"))
            k += 2
            continue
        if word == "-delete" or (producer and word in FIND_PRINTS):
            break
        if word in FIND_RUNS:
            if k + 1 < len(expression) and _base(expression[k + 1]) not in READ_ONLY:
                break
            k = next((j for j in range(k + 1, len(expression))
                      if expression[j] in (";", "+")), len(expression)) + 1
            continue
        k += 1
    return filters or None


def _filters_can_match(filters, top: str, root: Root, guarded: Guarded, name: str) -> bool:
    """Whether a name from `top` down to `root`, or one inside `root`, meets every filter.
    The walk inside is bounded for the whole call (`WALK_ENTRIES`, `WALK_S`); one cut
    short is refused."""
    for part in _names_between(top, root.path):
        if _all_match(part, filters):
            return True
    if not os.path.isdir(root.path):
        return False
    if guarded.walk_ends is None:
        guarded.walk_ends = time.monotonic() + WALK_S
    for _walked_dir, sub_dirs, files in os.walk(root.path):
        if time.monotonic() >= guarded.walk_ends:
            _too_large(root, name)
        for entry in (*sub_dirs, *files):
            guarded.walked += 1
            if guarded.walked > WALK_ENTRIES:
                _too_large(root, name)
            if _all_match(entry, filters):
                return True
    return False


def _too_large(root: Root, name: str) -> None:
    kind = (f"profile {root.profile}'s registered browser store" if root.kind == "store"
            else f"browsers' {root.kind}")
    raise _Refused(TOO_LARGE.format(name=name, root=root.path, kind=kind))


def _names_between(top: str, path: str) -> list[str]:
    top_key, path_key = _key(top), _key(os.path.normpath(path))
    rest = os.path.normpath(path)[len(top_key):] if path_key.startswith(top_key) else path
    return [part for part in re.split(r"[\\/]+", rest) if part]


def _all_match(name: str, filters) -> bool:
    for pattern, fold in filters:
        if fold or _WINDOWS:
            if not fnmatch.fnmatchcase(name.casefold(), pattern.casefold()):
                return False
        elif not fnmatch.fnmatchcase(name, pattern):
            return False
    return True


def _xargs_inner(args: list[str]) -> str:
    """The base name of the command `xargs` runs, or ""."""
    k = 0
    while k < len(args) and args[k].startswith("-"):
        k += 2 if args[k] in XARGS_VALUED else 1
    return _base(args[k]) if k < len(args) else ""


def _xargs_rest(args: list[str]) -> list[str]:
    k = 0
    while k < len(args) and args[k].startswith("-"):
        k += 2 if args[k] in XARGS_VALUED else 1
    return args[k + 1:]


def _xargs(one: _Command, earlier: list[_Command], guarded: Guarded) -> None:
    """Judges `xargs`: a copy or move by its destination, a removal by the nearest `find`
    before it in its pipeline, through whatever stands between (which only narrows the
    names), or by the paths of every command of the pipeline before it when there is no
    `find`. Names it reads from a file (`-a`, `<`) are a named miss."""
    inner, rest = _xargs_inner(one.args), _xargs_rest(one.args)
    roots = guarded.roots
    if inner in COPIERS | MOVERS:
        dest = next((rest[j + 1] for j, a in enumerate(rest[:-1])
                     if a in ("-t", "--target-directory")), rest[-1] if rest else None)
        for path in one.paths:
            if path.word.text == dest:
                hit = _inside_path(path, roots) or _above_path(path, roots)
                if hit is not None:
                    raise _Refused(_protected_reason(f"this xargs {inner} writes",
                                                     path.path, hit))
        return
    if inner not in REMOVERS:
        return
    feeding = []
    for before in reversed(earlier):
        if before.command.ended_by != "|":
            break
        if before.name == "find":
            _find(before, guarded, producer=True)
            return
        feeding.append(before)
    recursive = any(a == "--recursive" or (a.startswith("-") and not a.startswith("--")
                                           and ("r" in a or "R" in a)) for a in rest)
    for before in feeding:
        for path in before.paths:
            if path.bare:
                continue
            _refuse_inside(path, roots, f"this xargs {inner} removes")
            if recursive:
                _refuse_above(path, roots, f"this xargs {inner} removes")


# --- reaching a protected path -------------------------------------------------------------

def _inside_path(path, roots) -> Root | None:
    """The root `path` (a `ShellPath`) is at or under, by its text or its glob."""
    if path.pattern is not None:
        for root in roots:
            for form in (root.path, *root.forms):
                met = path.near(form, fold=_FOLD)
                if met is not None and _within(_key(met), _key(form)):
                    return root
        return None
    return _inside(path.path, roots)


def _above_path(path, roots) -> Root | None:
    """The root a folder `path` names, or a glob can match, is above."""
    if path.pattern is not None:
        for root in roots:
            met = path.near(root.path, fold=_FOLD)
            if met is not None and not _within(_key(met), _key(root.path)):
                return root
        return None
    return _above(path.path, roots)


def _refuse_inside(path, roots, what: str) -> None:
    hit = _inside_path(path, roots)
    if hit is not None:
        raise _Refused(_protected_reason(what, path.pattern or path.path, hit))


def _refuse_above(path, roots, what: str) -> None:
    hit = _inside_path(path, roots) or _above_path(path, roots)
    if hit is not None:
        raise _Refused(_protected_reason(what, path.pattern or path.path, hit))


def _protected_reason(what: str, path: str, root: Root) -> str:
    if root.kind == "store":
        return STORE.format(what=what, path=path, profile=root.profile, root=root.path)
    if root.kind == "personal store":
        return COPY.format(what=what, path=path, root=root.path)
    return STATE.format(what=what, path=path, kind=root.kind, root=root.path)


# --- navigation ----------------------------------------------------------------------------

def _navigation(tool: str, tool_input: Mapping, guarded: Guarded,
                associations: Mapping[str, str], *, server: str | None = None,
                inner: str | None = None) -> str | None:
    """`tool` names the call in a refusal; `server` and `inner` are the MCP server and its
    tool where the harness gives them apart, else both are read from `tool`."""
    url = tool_input.get("url")
    if not isinstance(url, str) or not url:
        return None
    if (inner or tool).endswith("browser_tabs") and tool_input.get("action") != "new":
        return None
    if server is None:
        server = _server(tool)
    profile_name = associations.get(server)
    if profile_name is None:
        return None
    return _url_refusal(url, guarded.profile(profile_name), guarded.policy,
                        f"this {tool} opens")


def _server(tool: str) -> str:
    if tool.startswith("mcp__"):
        return tool.split("__")[1] if tool.count("__") >= 2 else ""
    for end in NAVIGATE_TOOLS:
        if tool.endswith(end):
            return tool[:-len(end)].rstrip("_")
    return ""


def _url_refusal(url: str, profile, policy, what: str) -> str | None:
    found = urls.deny_match(url, policy.deny_urls)
    if found is not None:
        return URL.format(what=what, url=url, why=f"which the deny list names ({found})")
    found = urls.challenge_match(url, policy.challenge_urls)
    if found is not None:
        return URL.format(what=what, url=url,
                          why=f"a challenge page the challenge list names ({found})")
    if profile is not None and not any(urls.parse(site).matches(url)
                                       for site in profile.sites):
        return URL.format(what=what, url=url,
                          why=f"outside profile {profile.name}'s sites "
                              f"({', '.join(profile.sites)})")
    return None


# --- admission -----------------------------------------------------------------------------

def ready(places: Places, session) -> str:
    """"" when the guard covers an agent's open in `session` (`caller.AgentSession`), else
    what is missing, in words. Raises when it can't tell."""
    from . import settings

    harness = getattr(session, "harness", "")
    if harness not in COVERED:
        return (f"browsers has no guard for {harness or 'this harness'} sessions yet, so an "
                "agent there can't open a profile; an agent may open one only from "
                + ", ".join(h for h in COVERED if h not in JUDGED_ONLY) + " sessions")
    policy = settings.read_at(places)
    found, problem = guard_state()
    if problem is not None:
        return f"turns can't load the profile-open guard: {problem}"
    if found is None:
        on = " (the switch is on, but turns doesn't run it)" if policy.guard_profile_open \
            else ""
        return ("the profile-open guard is off" + on + "; the person turns it on with "
                "`moxi config set browsers guard.profile_open true`")
    if harness == "codex":
        plain = _import("moxi_turns.guards.plain_shell")
        if not plain.stamped(os.environ):
            return ("this Codex session wasn't started by Moxi's launcher, so text typed "
                    "into its running shell reaches no guard; open a profile from a "
                    "session the launcher starts")
    if harness == "grok":
        return _grok_route()
    if harness == "muse":
        return _muse_ready()
    if harness in SESSION_GUARDS:
        title = SESSION_GUARDS[harness]
        turns = _turns(SESSION_GUARDS_INTERFACE)
        session_obj = turns.find(pid=os.getpid())
        if session_obj is None:
            return f"turns finds no {title} session above this process"
        try:
            running = session_obj.guards
        finally:
            try:
                session_obj.close()
            except Exception:  # noqa: BLE001, S110 - the answer is read already
                pass
        if running is None and harness == "antigravity":
            return ("turns can't say which guards this Antigravity session runs: Moxi's "
                    "hook hasn't been heard from this session, or agy isn't the version "
                    "turns read its tools from; start a new session from Moxi's launcher")
        if running is None:
            return (f"turns can't say which guards this {title} session runs; start a new "
                    "session or clear this one")
        if GUARD_ID not in running:
            return (f"this {title} session started before the profile-open guard was on; "
                    "start a new session or clear this one")
    return ""


def _grok_route() -> str:
    """What keeps an agent in this Grok session from opening a profile, in words; never "".
    Read in order: turns' Grok hook is in the hooks folder this process's environment
    names and its matcher names the guard's tools, Grok lists it (`grok inspect`) under no
    managed-only policy, and the Grok found is the version turns tested; an answer that
    can't be read refuses. With all four in place it still refuses, because nothing says
    which toolset and which route the session runs: Grok's model list, which its server
    sends, can give the model another set of tools whose names and fields the guard
    doesn't read, and a Grok build may run its tools through a daemon of its own."""
    turns = _turns()
    points = turns.grok_points(os.environ)
    if not points.get("pre"):
        return (f"{points.get('reason') or 'turns places no Grok hook'}, so this Grok "
                f"session's calls reach no guard; {GROK_FIX}")
    if GUARD_ID in str(points.get("reason") or "").split(", "):
        return (f"turns' Grok hook doesn't name the profile-open guard's tools, so Grok "
                f"runs them unjudged; {GROK_FIX}")
    grok_user = _import("moxi_turns.grok_user")
    row = grok_user.row(os.environ)
    if row.state != "ok":
        return f"Grok isn't shown to run turns' hook: {row.detail}"
    profile = turns.acp_profile("grok")
    program = grok_user.find_program(os.environ)
    if profile is None or program is None:
        return "turns knows no Grok to check this session's version against"
    version = _grok_version(program, profile)
    if version != profile.tested:
        said = f"Grok {version}" if version else "Grok's version can't be read"
        return (f"{said}, and turns' Grok route is tested on {profile.tested} only, so an "
                "agent on it can't open a profile")
    return ("nothing can read which toolset and which route this Grok session runs, so "
            "browsers can't tell that its calls are the ones the guard judges: Grok's model "
            "list can give it other tools, and a Grok build may run them through its own "
            "daemon; an agent in Grok can't open a profile until both can be read")


def _grok_version(program: str, profile) -> str | None:
    """The version `grok --version` prints, or None when it can't be read."""
    import subprocess

    try:
        done = subprocess.run([program, *profile.version_cmd[1:]], capture_output=True,
                              text=True, timeout=GROK_VERSION_WAIT_S, check=False,
                              env={**os.environ, **profile.spawn_env},
                              stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"\b(\d+\.\d+\.\d+)\b", done.stdout or done.stderr or "")
    return found.group(1) if done.returncode == 0 and found else None


def _muse_ready() -> str:
    """"" when this Muse session's calls are known to reach the guard, else what is
    missing. Its calls reach a guard only through turns' hooks, which Moxi's ACP host
    places for the guards on when it starts the session; a Muse in a terminal window, or
    one Moxi didn't start, has none at its tool calls."""
    turns = _turns(SESSION_GUARDS_INTERFACE)
    session_obj = turns.find(pid=os.getpid())
    if session_obj is None:
        return "turns finds no Muse session above this process"
    try:
        hooked = "guards" in session_obj.capabilities
        running = session_obj.guards
    finally:
        try:
            session_obj.close()
        except Exception:  # noqa: BLE001, S110 - the answer is read already
            pass
    if not hooked:
        return ("this Muse session has no turns hooks at its tool calls, so they reach no "
                "guard; open a profile from a Muse session Moxi's launcher starts over ACP")
    if running is None:
        return ("turns can't say which guards this Muse session runs: Moxi's hook hasn't "
                "been heard from this session, so browsers can't tell that its calls reach "
                "the profile-open guard; start a new session from Moxi's launcher")
    if GUARD_ID not in running:
        return ("this Muse session started before the profile-open guard was on; start a "
                "new session")
    return ("turns doesn't say which Muse version this session runs, so browsers can't tell "
            "it is one whose tool names turns has tested")


def guard_state(env: Mapping[str, str] | None = None):
    """`(On or None, problem or None)`: the guard as turns' loader reads it."""
    loaded = _import("moxi_turns.guards").load(env=env)
    problems = [p.reason for p in loaded.problems if p.id in (GUARD_ID, "browsers")]
    return loaded.get(GUARD_ID), ("; ".join(problems) if problems else None)


# --- paths ---------------------------------------------------------------------------------

def _key(path: str) -> str:
    text = ntpath.normpath(path) if _WINDOWS else posixpath.normpath(path)
    return text.casefold() if _FOLD else text


def _forms(path: str) -> set[str]:
    out = {_key(path)}
    try:
        out.add(_key(os.path.realpath(path)))
    except (OSError, ValueError):
        pass
    return out


def _within(path_key: str, top_key: str) -> bool:
    if path_key == top_key:
        return True
    sep = "\\" if _WINDOWS else "/"
    return path_key.startswith(top_key.rstrip(sep) + sep)


def _absolute(value: object) -> str | None:
    if isinstance(value, str) and value and os.path.isabs(value):
        return os.path.normpath(value)
    return None


def _joined(value: str, base: str | None, home: str) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    if value == "~" or value.startswith(("~/", "~\\")):
        value = home + value[1:]
    if os.path.isabs(value):
        return os.path.normpath(value)
    if base is None:
        return None
    return os.path.normpath(os.path.join(base, value))


def _join(parent_dir: str, name: str, *, windows: bool) -> str:
    return (ntpath if windows else posixpath).join(parent_dir, name)


def _leaf(path: str) -> str:
    return re.split(r"[\\/]", path.rstrip("\\/"))[-1]


def _base(word: str) -> str:
    base = re.split(r"[\\/]", word)[-1].lower()
    return base.removesuffix(".exe")


def _port(endpoint: str) -> int | None:
    found = re.search(r":(\d{2,5})(?:/|$)", endpoint)
    return int(found.group(1)) if found else None


# --- turns ---------------------------------------------------------------------------------

def _turns(interface: int | None = None):
    """turns' API. Raises LookupError when turns can't be loaded, or doesn't offer
    `interface`."""
    from moxi import modules

    found = modules.load("turns", interface=interface)
    if not found.ok or found.api is None:
        raise LookupError(f"turns is {found.state}: {found.reason}")
    return found.api


def _import(name: str):
    import importlib

    _turns()
    return importlib.import_module(name)


def _turns_shell():
    return _import("moxi_turns.guards.shell")


def _turns_guards():
    return _import("moxi_turns.guards")


def _fail(kind: str, message: str) -> None:
    import logging

    log = logging.getLogger(LOGGER)
    with _lock:
        first = kind not in _said
        _said.add(kind)
    if first:
        log.warning(message, exc_info=True)


__all__ = [
    "CALLS",
    "COVERED",
    "DIALECTS",
    "GUARD_ID",
    "GUARD_NAME",
    "LOADER_VARIABLES",
    "SWITCH",
    "WRAPPERS",
    "decide",
    "guard_state",
    "judge",
    "judge_program",
    "ready",
    "reset",
    "signed_in_stores",
]
