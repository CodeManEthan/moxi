"""The guards hook turns places in Grok's hooks folder, so every Grok run on the machine is
judged: one typed by hand, a headless `grok -p`, one over ACP and a subagent's calls.

Where. Grok reads each JSON file in `hooks` under its own folder (`grok_dir`: the
`GROK_HOME` variable when it is set, else `.grok` in the home folder). turns writes two
files there and nothing else of Grok's: `HOOK_FILE`, which Grok reads, and beside it the
script the hook runs, `SCRIPT_FILE` (`CMD_FILE` on Windows). Grok reads the hook files
when a session starts and at `r` in its `/hooks`, and the script anew at each call.

What. One `PreToolUse` group with one handler. On POSIX its `command` is `/bin/sh` and its
`args` start a short `-c` text that runs the script with `/bin/sh` when the script can be
read, and otherwise says so on one line and exits 1, so a missing script lets the call run
whichever shell `sh` is (`/bin/sh <missing file>` exits 2 under dash, which Grok reads as a
refusal). On Windows `command` is the `.cmd` file and `args` is empty. Its timeout is
`TIMEOUT_S`, above the ping's own wall (`guards_ping.WAIT_S`). It has no `failClosed`,
which would refuse every call whatever the guards say. Its matcher names the Grok tools of
every guard available when it is written, on or off (`patterns`), but question mode's, an
ask-step guard's and those of the guards only a session stamp turns on (`tool-list`,
`run-limit`). A guard that names every tool (`*`: usage's worker ceiling, or one of the
person's own) is named only while it is on, and then makes it every tool, so a guard that
is off doesn't start the script at every call on the machine. A guard of the other kinds
turned on or off counts at the next call. A guard added later, and a `*` guard turned on
after the hook was written, is named from the next `moxi install turns`; until then
`points` and the doctor's row name it as one the hook leaves out (`unnamed`).

The script. It holds the ping's path and the record's path (`guards.seen.record_path`),
and first looks for the hook file beside it: with that file gone it exits 0 and says
nothing, so deleting it, as a refusal tells the person to, works at the next call in a
session that is already open, whether or not the ping answers. Then it runs
`<ping> --guards-only --harness grok` on the call. When the ping ends with 0, its
answer stands. When the ping is missing or ends badly: with `HOST_ENV` set, it exits 0
and says nothing; when the record says the
removal or no-nested-agents guard is on, it prints one line and exits 2, a refusal; else
it prints one line saying Moxi's guards can't run and the call goes on, and exits 1, which
Grok reads as a hook that failed and runs the call. Grok shows only the first line, cut at
about 250 characters, so each line, and each refusal the ping makes because turns is
broken (`way_out`), names the one file to delete (the hook file) first: a path of up to
120 characters stands whole within the first `NAMED_WITHIN_CHARS`.

The Windows script is ASCII only, whatever the console's code page: each path in it is
written as it is when it is ASCII, else through `%USERPROFILE%`, `%LOCALAPPDATA%` or
`%APPDATA%` where it sits under one of them, else relative to the script's own folder
(`%~dp0`), else by its short (8.3) name (`cmd_path`). A path none of these gives in ASCII
is refused, naming it.

The mark. turns' ACP host sets `HOST_ENV` in Grok's environment, so on Moxi's own screen
only a guard's own refusal stops a call: the script lets the call run when the ping can't,
and the ping passes every call no judge refused (`guards_ping`). A `grok` typed in that
session's shell inherits the mark.

Placing (`place`) writes the script first, then the hook file, each only when it differs,
in an existing Grok folder (it may make `hooks` there, never the Grok folder). Removal
(`remove`) takes the hook file first, then the script, then the record, so neither a
half-done placing nor a half-done removal refuses a call. Setup places it where Grok is
installed (`installed`) or a file of turns' is there already, then runs the script as Grok
would (`run_check`). `grok_points` reads, without starting a process, whether the hook is
in place for an environment. The doctor's rows (`row`, `run_row`) ask Grok
(`grok inspect --json`) whether it lists the hook, and run the script.
"""

from __future__ import annotations

import json
import ntpath
import os
import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

from moxi import harnesses as harness_table

#: Grok's own variable naming its folder.
GROK_HOME_ENV = harness_table.built_in()["grok"].own_dir_env
#: The variable turns' ACP host sets in Grok's environment: on Moxi's own screen only a
#: guard's own refusal stops a call.
HOST_ENV = "MOXI_TURNS_GROK_HOST"
#: The folder under Grok's own that Grok reads hook files from.
HOOKS_DIR = "hooks"
#: The hook file Grok reads, and the script it runs on POSIX and on Windows.
HOOK_FILE = "moxi-turns.json"
SCRIPT_FILE = "moxi-turns.sh"
CMD_FILE = "moxi-turns.cmd"
#: The hook's event, as the file names it and as `grok inspect` lists it.
EVENT = "PreToolUse"
INSPECT_EVENT = "pre_tool_use"
#: Grok's timeout for the hook, in seconds: above the ping's own wall.
TIMEOUT_S = 20
#: The shell the POSIX hook runs.
SHELL = "/bin/sh"
#: The name `$0` takes in the POSIX hook's `-c` text.
SHELL_NAME = "moxi-turns"
#: Where the path of the file to delete ends at the latest in each line that names it, in
#: characters, for a path of up to 120: Grok cuts a hook's line at about 250.
NAMED_WITHIN_CHARS = 200
#: The ping's console script, and the words that make it Grok's guards-only ping.
PING_SCRIPT = "moxi-turns-ping"
PING_WORDS = ("--guards-only", "--harness", "grok")
#: How long the doctor's `grok inspect --json` may take, in seconds.
INSPECT_TIMEOUT_S = 10.0
#: The made-up tool the run check sends, which no guard of turns' covers.
CHECK_TOOL = "moxi_turns_check"
#: The Windows variables a non-ASCII path may be written through, in the order tried.
CMD_VARIABLES = ("USERPROFILE", "LOCALAPPDATA", "APPDATA")
#: The policy setting `grok inspect` reports when only managed hooks may run.
MANAGED_ONLY = "nonManagedHooks"
#: The doctor rows' names.
ROW = "Grok hook"
RUN_ROW = "Grok hook runs"
#: The command that places the hook again, as the words of a row's fix.
_INSTALL = ["moxi", "install", "turns"]
_CHECK = ["moxi", "doctor", "turns"]
#: How each doctor row that speaks of Grok's hook says Grok isn't here (`installed`).
NOT_INSTALLED = "Grok is not installed here"
#: The line setup says when it skips Grok's step.
SKIPPED = ("no Grok guards hook placed: Grok is not installed (no grok on PATH or in the bin "
           "folder under Grok's own). Run moxi install turns again once it is.")
#: What setup says Grok does once the hook is there.
TRUST_LINE = "When you run grok by hand, it asks once in each new folder whether you trust it"
#: What the doctor's row can't see.
UNSEEN = "a hook switched off in Grok's /hooks isn't seen here"


class GrokHookError(RuntimeError):
    """turns' Grok hook can't be written or read; the message says why."""


# -- where ---------------------------------------------------------------------------------


def grok_dir(env: Mapping[str, str] | None = None) -> Path:
    """Grok's own folder for `env` (`os.environ` when None): `GROK_HOME` when it is set,
    else `.grok` in the home folder. Raises `LookupError` when nothing places the home."""
    found = harness_table.own_dir("grok", os.environ if env is None else env)
    assert found is not None
    return found


def hooks_dir(env: Mapping[str, str] | None = None) -> Path:
    return grok_dir(env) / HOOKS_DIR


def hook_path(env: Mapping[str, str] | None = None) -> Path:
    """The hook file, the one file to delete to take turns' hook away."""
    return hooks_dir(env) / HOOK_FILE


def _windows(*, windows: bool | None) -> bool:
    return os.name == "nt" if windows is None else windows


def script_name(*, windows: bool | None = None) -> str:
    return CMD_FILE if _windows(windows=windows) else SCRIPT_FILE


def script_path(env: Mapping[str, str] | None = None, *, windows: bool | None = None
                ) -> Path:
    return hooks_dir(env) / script_name(windows=windows)


def ping_path() -> Path:
    """This environment's ping. Raises `FileNotFoundError` when it holds none."""
    from moxi import paths

    return paths.script(PING_SCRIPT)


def find_program(env: Mapping[str, str] | None = None) -> str | None:
    """The `grok` program: on `env`'s PATH, else in the `bin` folder under Grok's own
    folder; None when neither has it."""
    effective = os.environ if env is None else env
    found = shutil.which("grok", path=effective.get("PATH"))
    if found is not None:
        return found
    try:
        bin_dir = grok_dir(effective) / "bin"
    except LookupError:
        return None
    return shutil.which("grok", path=str(bin_dir)) if bin_dir.is_dir() else None


def installed(env: Mapping[str, str] | None = None) -> bool:
    """Whether Grok is installed here (`find_program`)."""
    return find_program(env) is not None


#: Every file turns places in Grok's hooks folder, in the order removal takes them.
FILES = (HOOK_FILE, SCRIPT_FILE, CMD_FILE)


def placed_any(env: Mapping[str, str] | None = None) -> bool:
    """Whether any file of turns' is in Grok's hooks folder."""
    try:
        hook_dir = hooks_dir(env)
    except LookupError:
        return False
    return any((hook_dir / name).exists() for name in FILES)


def is_placed(env: Mapping[str, str] | None = None) -> bool:
    """Whether the hook file and this system's script are both in Grok's hooks folder."""
    try:
        return hook_path(env).is_file() and script_path(env).is_file()
    except LookupError:
        return False


# -- what ----------------------------------------------------------------------------------


def _named(gid: str, guard, by: Iterable[str] = ()) -> tuple[str, ...]:
    """The Grok patterns the hook names for one guard: none for question mode, an ask-step
    guard, or a guard only a session stamp turns on (it has a `sessions` function and no
    switch, and the list doesn't name it)."""
    from .guards.run import QUESTION_MODE_ID

    if gid == QUESTION_MODE_ID or getattr(guard, "step", "call") != "call":
        return ()
    if getattr(guard, "sessions", None) and not getattr(guard, "switch", None) \
            and "list" not in tuple(by):
        return ()
    return tuple(p for p in guard.patterns("grok") if isinstance(p, str) and p)


def left_out(on) -> str | None:
    """Why the hook doesn't run guard `on` (a `guards.On`), which names Grok's tools; None
    when it runs it or the guard names none."""
    if not on.guard.patterns("grok") or _named(on.id, on.guard, on.by):
        return None
    return "turns' Grok hook leaves it out, so in Grok it runs only over ACP"


def patterns(env: Mapping[str, str] | None = None) -> list[str]:
    """The Grok patterns the hook's matcher names, sorted, as `_named` takes them: every
    available guard's, on or off, but that a guard naming every tool (`*`) is named only
    while it is on, so a guard that is off never makes the hook run at every call."""
    from . import guards

    loaded = guards.load(env=os.environ if env is None else env)
    on_ids = {on.id for on in loaded.on}
    found: set[str] = set()
    for g in guards.GUARDS:
        named = _named(f"turns.{g.name}", g)
        if "*" not in named or f"turns.{g.name}" in on_ids:
            found.update(named)
    for on in loaded.on:
        found.update(_named(on.id, on.guard, on.by))
    for off in loaded.off:
        named = _named(off.id, off.guard)
        if "*" not in named:
            found.update(named)
    return sorted(found)


def _plain(name: str) -> bool:
    return bool(name) and all(c.isascii() and (c.isalnum() or c in "_-") for c in name)


def _glob(pattern: str) -> str:
    import re

    return ".*".join(re.escape(part) for part in pattern.split("*"))


def matcher(names: Iterable[str]) -> str | None:
    """The matcher selecting the tools `names` name, by Grok's rule: `*` when any is `*`;
    `A|B` when each is a plain name (letters, digits, `_` and `-`); else one anchored
    regular expression, each `*` written `.*`. None for no name."""
    listed = sorted({n for n in names if isinstance(n, str) and n})
    if not listed:
        return None
    if "*" in listed:
        return "*"
    if all(_plain(n) for n in listed):
        return "|".join(listed)
    return "^(?:" + "|".join(_glob(n) for n in listed) + ")$"


def _list_form(match: str) -> bool:
    return all(c.isascii() and (c.isalnum() or c in "_- ,|") for c in match)


def selects(match: str | None, tool: str) -> bool:
    """Whether a matcher selects `tool`, by Grok's rule: `*`, empty or none is every tool;
    one of only letters, digits, `_`, `-`, spaces, `,` and `|` is a list of exact names;
    anything else is a regular expression found anywhere in the name."""
    import re

    if match is None or match.strip() in ("", "*"):
        return True
    if _list_form(match):
        return tool in {part.strip() for part in re.split(r"[|,]", match)}
    try:
        return re.search(match, tool) is not None
    except re.error:
        return False


def names(match: str | None, pattern: str) -> bool:
    """Whether a matcher names a guard's `pattern`: a plain name it selects, or a pattern
    with `*` that it selects whole (every tool, or the alternative `matcher` writes)."""
    if "*" not in pattern:
        return selects(match, pattern)
    if match is None or match.strip() in ("", "*"):
        return True
    if not (match.startswith("^(?:") and match.endswith(")$")):
        return False
    return _glob(pattern) in match[4:-2].split("|")


def hook_command(script: Path, *, windows: bool | None = None) -> tuple[str, list[str]]:
    """The hook's `command` and `args` for `script`."""
    if _windows(windows=windows):
        return str(script), []
    unchecked = UNCHECKED.format(file="${1%/*}/" + HOOK_FILE, ping="$1")
    guard = (f'[ -r "$1" ] || {{ printf \'%s\\n\' "{_sh_text(unchecked)}" >&2; exit 1; }}; '
             f'exec {SHELL} "$1"')
    return SHELL, ["-c", guard, SHELL_NAME, str(script)]


def wanted_hook(env: Mapping[str, str] | None = None, *, windows: bool | None = None,
                names_now: Iterable[str] | None = None) -> dict:
    """The hook file's JSON as it should be written now."""
    script = script_path(env, windows=windows)
    command, args = hook_command(script, windows=windows)
    handler = {"type": "command", "command": command, "args": args, "timeout": TIMEOUT_S}
    group: dict = {"hooks": [handler]}
    match = matcher(patterns(env) if names_now is None else names_now)
    if match is not None:
        group = {"matcher": match, **group}
    return {"hooks": {EVENT: [group]}}


#: The two lines the script prints, `{file}` and `{ping}` given as the shell or cmd has
#: them, and the ping's refusal of a call turns is too broken to judge, `{why}` its
#: reason. Each names the file first (`NAMED_WITHIN_CHARS`).
REFUSAL = ("Moxi's guards can't run; call refused. To go on, the person here deletes {file} "
           "or runs moxi install turns to check again. The guards were on when last checked "
           "and may be off now. Can't run: {ping}")
UNCHECKED = ("Moxi's guards can't run; this call goes on unchecked. To end this line, "
             "delete {file} or run moxi install turns. Can't run: {ping}")
BROKEN = ("Moxi's guards can't fully run; call refused. To go on, the person here deletes "
          "{file} or runs moxi install turns to check again. Why: {why}")


def posix_script(ping: str, seen: str) -> str:
    """The POSIX script's text for ping path `ping` and record path `seen`."""
    refusal = REFUSAL.format(file="$file", ping="$ping")
    unchecked = UNCHECKED.format(file="$file", ping="$ping")
    return "\n".join([
        "#!/bin/sh",
        "# turns' guards hook for Grok, written by moxi install turns. It asks turns'",
        "# ping about the call; when the ping can't answer, it refuses only while the",
        "# record says the removal or no-nested-agents guard was on. Delete",
        f"# {HOOK_FILE} beside it to take the hook away.",
        f"ping={shlex.quote(ping)}",
        f"seen={shlex.quote(seen)}",
        f'file="${{0%/*}}/{HOOK_FILE}"',
        '[ -e "$file" ] || exit 0',
        f'"$ping" {" ".join(PING_WORDS)} 2>/dev/null && exit 0',
        f'[ -n "${HOST_ENV}" ] && exit 0',
        "if grep -Eq '\"(removal|no_nested_agents)\": *true' \"$seen\" 2>/dev/null; then",
        f'  printf \'%s\\n\' "{_sh_text(refusal)}" >&2',
        "  exit 2",
        "fi",
        f'printf \'%s\\n\' "{_sh_text(unchecked)}" >&2',
        "exit 1",
        "",
    ])


def way_out(why: str, env: Mapping[str, str] | None = None) -> str:
    """The refusal of a call turns is too broken to judge (`BROKEN`): the hook file to
    delete, then `why`. `why` alone when Grok's folder can't be found."""
    try:
        return BROKEN.format(file=hook_path(env), why=why)
    except LookupError:
        return why


def _sh_text(text: str) -> str:
    """`text` inside a double-quoted shell word, its `$name` words left to expand."""
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`")


def _cmd_echo(text: str) -> str:
    """`text` as an `echo` line's words: cmd's special characters outside the quoted
    paths escaped."""
    out = []
    quoted = False
    for ch in text:
        if ch == '"':
            quoted = not quoted
            out.append(ch)
        elif not quoted and ch in "&|<>^":
            out.append("^" + ch)
        else:
            out.append(ch)
    return "".join(out)


def cmd_script(ping: str, seen: str) -> bytes:
    """The Windows script's bytes: ASCII, CRLF line ends, `ping` and `seen` already in
    `cmd_path`'s form."""
    refusal = _cmd_echo(REFUSAL.format(file='"%file%"', ping='"%ping%"'))
    unchecked = _cmd_echo(UNCHECKED.format(file='"%file%"', ping='"%ping%"'))
    lines = [
        "@echo off",
        "rem turns' guards hook for Grok, written by moxi install turns. It asks turns'",
        "rem ping about the call; when the ping can't answer, it refuses only while the",
        "rem record says the removal or no-nested-agents guard was on. Delete",
        f"rem {HOOK_FILE} beside it to take the hook away.",
        "setlocal",
        f'set "ping={ping}"',
        f'set "seen={seen}"',
        f'set "file=%~dp0{HOOK_FILE}"',
        'if not exist "%file%" exit /b 0',
        f'"%ping%" {" ".join(PING_WORDS)} 2>nul && exit /b 0',
        f"if defined {HOST_ENV} exit /b 0",
        '(findstr /c:"\\"removal\\": true" <"%seen%" >nul) 2>nul && goto refuse',
        '(findstr /c:"\\"no_nested_agents\\": true" <"%seen%" >nul) 2>nul && goto refuse',
        f"echo {unchecked} 1>&2",
        "exit /b 1",
        ":refuse",
        f"echo {refusal} 1>&2",
        "exit /b 2",
        "",
    ]
    text = "\r\n".join(lines)
    return text.encode("ascii")


def _short_name(path: str) -> str | None:
    """`path`'s short (8.3) name on Windows; None elsewhere or when it has none."""
    if os.name != "nt":
        return None
    import ctypes

    size = ctypes.windll.kernel32.GetShortPathNameW(path, None, 0)
    if not size:
        return None
    buf = ctypes.create_unicode_buffer(size)
    if not ctypes.windll.kernel32.GetShortPathNameW(path, buf, size):
        return None
    return buf.value


def _cmd_literal(text: str) -> str:
    return text.replace("%", "%%")


def cmd_path(path: str, script_dir: str, env: Mapping[str, str], *,
             short_name: Callable[[str], str | None] = _short_name) -> str:
    """`path` written for the Windows script in ASCII: as it is when it is ASCII (each
    `%` doubled), else through `%USERPROFILE%`, `%LOCALAPPDATA%` or `%APPDATA%` where it
    sits under one of them and the rest is ASCII, else relative to `%~dp0` (the script's
    folder, `script_dir`), else by its short name (`short_name`) when that is ASCII.
    Raises `GrokHookError` naming the path when none of these gives ASCII."""
    path = ntpath.normpath(path)
    if path.isascii():
        return _cmd_literal(path)
    folded = ntpath.normcase(path)
    for name in CMD_VARIABLES:
        base = env.get(name)
        if not base:
            continue
        base = ntpath.normpath(base)
        prefix = ntpath.normcase(base).rstrip("\\") + "\\"
        if folded.startswith(prefix):
            rest = path[len(prefix):]
            if rest.isascii():
                return f"%{name}%\\{_cmd_literal(rest)}"
    try:
        relative = ntpath.relpath(path, ntpath.normpath(script_dir))
    except ValueError:
        relative = None
    if relative is not None and relative.isascii():
        return "%~dp0" + _cmd_literal(relative)
    short = short_name(path)
    if short and short.isascii():
        return _cmd_literal(short)
    raise GrokHookError(f"{path} has no ASCII form a Windows script can name it by (not "
                        f"under {', '.join(CMD_VARIABLES)} with an ASCII rest, not "
                        "relative to the hooks folder in ASCII, and no ASCII short name), "
                        "so turns can't write Grok's hook script")


def script_bytes(env: Mapping[str, str] | None = None, *, ping: str | None = None,
                 windows: bool | None = None,
                 short_name: Callable[[str], str | None] = _short_name) -> bytes:
    """The script's bytes as they should be written now. Raises `FileNotFoundError` when
    this environment holds no ping, and `GrokHookError` for a Windows path with no ASCII
    form."""
    from .guards import seen

    effective = os.environ if env is None else env
    ping_text = str(ping_path()) if ping is None else ping
    seen_text = str(seen.record_path(effective))
    if _windows(windows=windows):
        hook_dir = str(hooks_dir(effective))
        return cmd_script(cmd_path(ping_text, hook_dir, effective, short_name=short_name),
                          cmd_path(seen_text, hook_dir, effective, short_name=short_name))
    return posix_script(ping_text, seen_text).encode("utf-8")


# -- placing -------------------------------------------------------------------------------


def place(env: Mapping[str, str] | None = None, *, ping: str | None = None,
          windows: bool | None = None,
          short_name: Callable[[str], str | None] = _short_name) -> str:
    """Write the script, then the hook file, in Grok's hooks folder, each only when it
    differs. Returns one line saying what it did. Makes no Grok folder: raises
    `GrokHookError` when Grok's folder isn't there, or a Windows path has no ASCII form;
    `FileNotFoundError` when this environment holds no ping; `OSError` when a file can't be
    written."""
    from . import plugin_place

    effective = dict(os.environ if env is None else env)
    base = grok_dir(effective)
    if not base.is_dir():
        raise GrokHookError(f"Grok's folder {base} isn't there; run grok once, then moxi "
                            "install turns")
    code = script_bytes(effective, ping=ping, windows=windows, short_name=short_name)
    hook = wanted_hook(effective, windows=windows)
    hook_dir = hooks_dir(effective)
    wrote = plugin_place.write_pair(hook_dir, script_name(windows=windows), code,
                                    HOOK_FILE, hook)
    if wrote:
        return f"placed turns' Grok guards hook in {hook_dir}; {TRUST_LINE}"
    return f"turns' Grok guards hook is in place in {hook_dir}; {TRUST_LINE}"


def remove(env: Mapping[str, str] | None = None) -> list[str]:
    """Take the hook file, then the scripts, then the record away, leaving every other file
    in Grok's hooks folder. Returns a line per thing removed. Raises `OSError`."""
    from . import plugin_place
    from .guards import seen

    lines = []
    try:
        hook_dir = hooks_dir(env)
    except LookupError:
        hook_dir = None
    if hook_dir is not None and plugin_place.remove_pair(hook_dir, FILES):
        lines.append(f"removed turns' Grok guards hook from {hook_dir}")
    try:
        record = seen.record_path(env)
        record.unlink()
    except FileNotFoundError:
        pass
    except LookupError:
        return lines
    else:
        lines.append(f"removed the record of the last guard table, {record}")
    return lines


# -- reading -------------------------------------------------------------------------------


def _read_hook(path: Path) -> dict | None:
    from . import plugin_place

    data = plugin_place.read_json(path)
    return data if isinstance(data, dict) else None


def _group(data: Mapping | None) -> Mapping | None:
    hooks = (data or {}).get("hooks")
    groups = hooks.get(EVENT) if isinstance(hooks, Mapping) else None
    if not isinstance(groups, list) or not groups or not isinstance(groups[0], Mapping):
        return None
    return groups[0]


def placed_matcher(env: Mapping[str, str] | None = None) -> str | None:
    """The matcher of the hook file as placed; None when it names none or doesn't read."""
    try:
        group = _group(_read_hook(hook_path(env)))
    except LookupError:
        return None
    value = group.get("matcher") if group is not None else None
    return value if isinstance(value, str) else None


def placed_ping(env: Mapping[str, str] | None = None, *, windows: bool | None = None
                ) -> str | None:
    """The ping path the placed script runs, read from its `ping=` line; None when the
    script is missing or names none."""
    effective = os.environ if env is None else env
    try:
        path = script_path(effective, windows=windows)
        text = path.read_bytes().decode("utf-8", "replace")
    except (OSError, LookupError):
        return None
    for line in text.splitlines():
        line = line.strip()
        if _windows(windows=windows) and line.startswith('set "ping=') and line.endswith('"'):
            return _cmd_expand(line[len('set "ping='):-1], str(path.parent), effective)
        if not _windows(windows=windows) and line.startswith("ping="):
            try:
                words = shlex.split(line[len("ping="):])
            except ValueError:
                return None
            return words[0] if len(words) == 1 else None
    return None


def _cmd_expand(text: str, script_dir: str, env: Mapping[str, str]) -> str:
    """A `cmd_path` value read back: its variables and `%~dp0` put in, `%%` made `%`."""
    out = text.replace("%~dp0", script_dir.rstrip("\\/") + "\\")
    for name in CMD_VARIABLES:
        out = out.replace(f"%{name}%", env.get(name, f"%{name}%"))
    return ntpath.normpath(out.replace("%%", "%"))


def _guards_on(env: Mapping[str, str] | None) -> list[tuple[str, tuple[str, ...]]]:
    """Each guard on now that the hook should name, with its Grok patterns."""
    from . import guards

    loaded = guards.load(env=os.environ if env is None else env)
    return [(on.id, named) for on in loaded.on
            if (named := _named(on.id, on.guard, on.by))]


def unnamed(match: str | None, env: Mapping[str, str] | None = None
            ) -> list[tuple[str, list[str]]]:
    """The guards on now whose Grok patterns `match` doesn't name, with those patterns."""
    out = []
    for gid, wanted_names in _guards_on(env):
        missed = [p for p in wanted_names if not names(match, p)]
        if missed:
            out.append((gid, missed))
    return out


def points(env: Mapping[str, str] | None = None) -> dict:
    """Where turns acts at a Grok call for `env` (`os.environ` when None), read from the
    files: `{"pre": bool, "after": False, "reason": str}`. `pre` is true when the hook
    file and the script are in the hooks folder `env` names and the program the script
    runs exists; `reason` is then empty, or lists the ids of the guards on whose Grok
    tools the matcher lacks, `", "` between them. With `pre` false it says why. It starts
    no process."""
    def off(reason: str) -> dict:
        return {"pre": False, "after": False, "reason": reason}

    try:
        hook, script = hook_path(env), script_path(env)
    except LookupError as exc:
        return off(f"Grok's folder can't be found: {exc}")
    if not hook.is_file():
        return off(f"turns' Grok hook is not in {hook.parent}")
    if not script.is_file():
        return off(f"turns' Grok hook script is not in {script.parent}")
    program = placed_ping(env)
    if program is None or not Path(program).is_file():
        return off(f"the ping {script} runs isn't there ({program or 'none named'})")
    try:
        missed = unnamed(placed_matcher(env), env)
    except Exception:  # noqa: BLE001 - guards that don't read leave no gap to name
        missed = []
    return {"pre": True, "after": False, "reason": ", ".join(gid for gid, _ in missed)}


#: `points` by turns' public name (`turns.grok_points`).
grok_points = points


# -- running -------------------------------------------------------------------------------


def check_payload(cwd: str) -> str:
    """The run check's call, in Grok's payload form: a made-up tool no guard covers."""
    data = {"session_id": "moxi-turns-check", "cwd": cwd, "tool_name": CHECK_TOOL,
            "tool_input": {}, "tool_use_id": "moxi-turns-check", "transcript_path": "",
            "permission_mode": "default"}
    data.update({"sessionId": data["session_id"], "toolName": CHECK_TOOL,
                 "toolInput": {}, "toolUseId": data["tool_use_id"],
                 "transcriptPath": "", "permissionMode": "default"})
    return json.dumps(data)


def run_hook(env: Mapping[str, str] | None = None, *, stdin: str,
             timeout_s: float = TIMEOUT_S) -> subprocess.CompletedProcess:
    """Run the placed hook as Grok runs it: its `command` and `args` from the hook file,
    `stdin` on its input. Raises `GrokHookError` when the hook file doesn't read, and
    what `subprocess.run` raises."""
    path = hook_path(env)
    group = _group(_read_hook(path))
    handler = (group.get("hooks") or [None])[0] if group is not None else None
    if not isinstance(handler, Mapping) or not isinstance(handler.get("command"), str):
        raise GrokHookError(f"{path} doesn't hold turns' hook")
    args = handler.get("args") or []
    argv = [handler["command"], *[str(a) for a in args]]
    from .doctor import _READS, _probe_process

    if _READS.get() is not None:
        return _probe_process(argv, timeout_s=timeout_s, stdin_data=stdin,
                              env=dict(os.environ if env is None else env))
    return subprocess.run(argv, input=stdin, capture_output=True, text=True,
                          timeout=timeout_s, env=dict(os.environ if env is None else env),
                          check=False, encoding="utf-8", errors="replace")


def run_check(env: Mapping[str, str] | None = None) -> tuple[bool, str]:
    """Run the hook as Grok would, without `HOST_ENV`, on a call to a made-up tool, in an
    empty folder: it passes when the hook ends with 0. The ping writes the record from the
    start. Never raises."""
    outcome, detail = _run_check(env)
    return outcome == "ok", detail


def _run_check(env: Mapping[str, str] | None) -> tuple[str, str]:
    """The hook run's outcome and its detail."""
    run_env = dict(os.environ if env is None else env)
    run_env.pop(HOST_ENV, None)
    try:
        hook_dir = hooks_dir(run_env)
    except LookupError as exc:
        return "no-dir", f"Grok's folder can't be found: {exc}"
    try:
        with tempfile.TemporaryDirectory(prefix="moxi-turns-grok-",
                                         ignore_cleanup_errors=True) as empty:
            ran = run_hook(run_env, stdin=check_payload(empty))
    except subprocess.TimeoutExpired:
        return "timeout", f"turns' Grok hook in {hook_dir} did not end within {TIMEOUT_S} s"
    except GrokHookError as exc:
        return "no-hook", f"turns' Grok hook in {hook_dir} can't be run: {exc}"
    except OSError as exc:
        return "no-start", f"turns' Grok hook in {hook_dir} can't be run: {exc}"
    if ran.returncode == 0:
        return "ok", f"turns' Grok hook in {hook_dir} runs the ping"
    first = next((line.strip() for line in ran.stderr.splitlines() if line.strip()), "")
    if "call refused" in first:
        outcome = "refused"
    elif "goes on unchecked" in first:
        outcome = "unchecked"
    else:
        outcome = "error"
    said = first or "nothing on standard error"
    return outcome, f"turns' Grok hook in {hook_dir} ended with {ran.returncode}: {said}"


# -- the doctor ----------------------------------------------------------------------------


def inspect(program: str, *, env: Mapping[str, str] | None = None,
            timeout_s: float = INSPECT_TIMEOUT_S) -> dict:
    """`grok inspect --json`'s object, run in an empty folder made for it within
    `timeout_s`. Raises `GrokHookError` with the reason when Grok can't be asked."""
    from .doctor import _READS, _probe_process

    argv = [program, "inspect", "--json"]
    effective = dict(os.environ if env is None else env)
    with tempfile.TemporaryDirectory(prefix="moxi-turns-inspect-",
                                     ignore_cleanup_errors=True) as empty:
        try:
            if _READS.get() is not None:
                ran = _probe_process(argv, cwd=empty, timeout_s=timeout_s, env=effective)
            else:
                ran = subprocess.run(argv, cwd=empty, capture_output=True, text=True,
                                     timeout=timeout_s, env=effective, stdin=subprocess.DEVNULL,
                                     check=False, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired as exc:
            raise GrokHookError(f"grok inspect did not answer within {timeout_s:g} s") \
                from exc
        except OSError as exc:
            raise GrokHookError(f"grok inspect can't run: {exc}") from exc
    if ran.returncode != 0:
        first = next((line.strip() for line in ran.stderr.splitlines() if line.strip()),
                     "")
        raise GrokHookError(f"grok inspect exited {ran.returncode}"
                            + (f": {first}" if first else ""))
    text = ran.stdout
    start = text.find("{")
    try:
        data = json.loads(text[start:]) if start >= 0 else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise GrokHookError("grok inspect printed no JSON object")
    return data


def _same_dir(left: str, right: Path) -> bool:
    try:
        return os.path.normcase(os.path.realpath(left)) == \
            os.path.normcase(os.path.realpath(str(right)))
    except (OSError, ValueError):
        return False


def managed_only(data: Mapping) -> str | None:
    """The policy file that lets Grok run managed hooks only, from `inspect`'s
    `permissions.enforced`; None when no such policy holds."""
    permissions = data.get("permissions")
    enforced = permissions.get("enforced") if isinstance(permissions, Mapping) else None
    for item in enforced if isinstance(enforced, list) else ():
        if isinstance(item, Mapping) and item.get("setting") == MANAGED_ONLY \
                and item.get("enabled") is False:
            return str(item.get("source") or "a policy file")
    return None


def listed(data: Mapping, hook_dir: Path, match: str | None) -> bool:
    """Whether `inspect`'s `hooks` lists turns' hook: its event, the hooks folder as its
    source and its matcher."""
    for hook in data.get("hooks") or [] if isinstance(data.get("hooks"), list) else []:
        if not isinstance(hook, Mapping) or hook.get("event") != INSPECT_EVENT:
            continue
        source = hook.get("source")
        path = source.get("path") if isinstance(source, Mapping) else None
        if isinstance(path, str) and _same_dir(path, hook_dir) and hook.get("matcher") == match:
            return True
    return False


def _current(env: Mapping[str, str] | None) -> tuple[str | None, bool]:
    """The reason the files did not pass, and whether what to write is unknown."""
    from . import plugin_place

    try:
        hook, script = hook_path(env), script_path(env)
        code = script_bytes(env)
        wanted = wanted_hook(env)
    except (FileNotFoundError, GrokHookError, LookupError) as exc:
        return str(exc), True
    if plugin_place.read_bytes(script) != code:
        return f"{script} differs from the script this turns writes", False
    if _read_hook(hook) != wanted:
        return f"{hook} differs from the hook this turns writes", False
    return None, False


def row(env: Mapping[str, str] | None = None, *, timeout_s: float = INSPECT_TIMEOUT_S):
    """The doctor's row for turns' Grok hook.

    `off` where Grok isn't installed. `fail` when the hook file or the script is missing,
    when a guard on isn't named by the matcher (with its tools), when Grok, asked by
    `grok inspect --json` in an empty folder, doesn't list the hook, and when a policy lets
    Grok run managed hooks only, which no install fixes. `warn` when the files are out of
    date otherwise, or Grok can't be asked. `ok` when Grok lists the hook and the files are
    current. It can't see a hook switched off in Grok's `/hooks`, and says so."""
    from moxi.doctor import Row

    from .config import MODULE

    effective = dict(os.environ if env is None else env)
    program = find_program(effective)
    if program is None:
        if placed_any(effective):
            return Row(MODULE, ROW, "off", f"{NOT_INSTALLED}; turns' hook from before is "
                       f"still in {hooks_dir(effective)}, unchecked until Grok is installed")
        return Row(MODULE, ROW, "off", f"{NOT_INSTALLED}, so turns places no hook for it; "
                   "moxi install turns places it once Grok is installed")
    try:
        hook_dir, hook, script = hooks_dir(effective), hook_path(effective), \
            script_path(effective)
    except LookupError as exc:
        return Row(MODULE, ROW, "fail", f"Grok's folder can't be found: {exc}",
                   problem="Grok's folder cannot be found, so the hook cannot be checked")
    for path in (hook, script):
        if not path.is_file():
            return Row(MODULE, ROW, "fail", f"turns' Grok hook is missing {path}: Grok runs "
                       "every call unguarded",
                       problem="Turns' Grok hook or its script is missing, so Grok runs every call "
                       "unguarded",
                       fix_words="Install turns again so it places the Grok hook; "
                       "if Grok has never run here, run grok once first",
                       fix_command=_INSTALL)
    match = placed_matcher(effective)
    try:
        missed = unnamed(match, effective)
    except Exception as exc:  # noqa: BLE001 - a doctor reports, it does not raise
        missed = []
        note = f"; the guards on could not be read: {exc}"
    else:
        note = ""
    if missed:
        said = "; ".join(f"{gid} ({', '.join(tools)})" for gid, tools in missed)
        return Row(MODULE, ROW, "fail", f"the matcher in {hook} doesn't name the Grok tools "
                   f"of guards that are on: {said}",
                   problem="Turns' Grok hook leaves out tools that guards cover, "
                   "so calls to them run unguarded",
                   fix_words="Install turns again so its Grok hook covers every guarded tool",
                   fix_command=_INSTALL)
    difference, unknown = _current(effective)
    try:
        data = inspect(program, env=effective, timeout_s=timeout_s)
    except GrokHookError as exc:
        why = f"could not ask Grok ({exc}); the files are in {hook_dir}"
        if difference:
            why += f", but out of date: {difference}"
        if unknown:
            problem = ("Grok could not be asked, and turns could not tell whether its "
                       "hook files are up to date")
            words, command = "Fix what the details name, then install turns again", None
        elif difference is not None:
            problem = _ask_problem(stale=True, guards_unread=bool(note))
            words, command = "Install turns again so it rewrites the Grok hook", _INSTALL
        else:
            problem = _ask_problem(stale=False, guards_unread=bool(note))
            words, command = "Try the turns checks again", _CHECK
        return Row(MODULE, ROW, "warn", f"{why}{note}; {UNSEEN}",
                   problem=problem, fix_words=words, fix_command=command)
    policy = managed_only(data)
    if policy is not None:
        return Row(MODULE, ROW, "fail", f"{policy} lets Grok run managed hooks only, so Grok "
                   "runs no hook of turns' and no install fixes it; ask whoever manages "
                   "that policy",
                   problem="A policy lets Grok run managed hooks only, so turns' hook "
                   "never runs",
                   fix_words="Ask whoever manages that policy to allow hooks other than "
                   "managed ones")
    if not listed(data, hook_dir, match):
        return Row(MODULE, ROW, "fail", f"Grok doesn't list turns' hook in {hook_dir} for "
                   f"{INSPECT_EVENT} with matcher {match!r}: Grok runs every call "
                   "unguarded",
                   problem="Grok does not list turns' hook, so every call runs unguarded",
                   fix_words="Install turns again so it places the Grok hook",
                   fix_command=_INSTALL)
    if difference:
        words, command = "Install turns again so it rewrites the Grok hook", _INSTALL
        if unknown:
            problem = "Turns could not tell whether its Grok hook files are up to date"
            words, command = "Fix what the details name, then install turns again", None
        elif note:
            problem = ("Turns' Grok hook files are out of date and the guards on could "
                       "not be read")
        else:
            problem = "Turns' Grok hook files are out of date"
        return Row(MODULE, ROW, "warn", f"Grok lists turns' hook, but it is out of date: "
                   f"{difference}{note}; {UNSEEN}",
                   problem=problem, fix_words=words, fix_command=command)
    return Row(MODULE, ROW, "ok", f"Grok lists turns' hook in {hook_dir} for {match}{note}; "
               f"{UNSEEN}")


def _ask_problem(*, stale: bool, guards_unread: bool) -> str:
    """The sentence when Grok could not be asked, with whatever else the files showed."""
    if stale and guards_unread:
        return ("Grok could not be asked, the hook files are out of date and the "
                "guards on could not be read")
    if stale:
        return "Grok could not be asked and the hook files are out of date"
    if guards_unread:
        return ("Grok could not be asked and the guards that are on could not be "
                "read")
    return "Grok could not be asked whether it lists turns' hook"


_RUN_PROBLEMS = {
    "error": "Turns' Grok hook ended with an error, so Grok may refuse calls or run them unchecked",
    "no-dir": "Grok's folder cannot be found, so the hook cannot be run",
    "no-hook": "Turns found no hook it can run in its Grok hook file",
    "no-start": "Turns' Grok hook could not be started, so calls can go on unchecked",
    "refused": "Turns' Grok hook refuses calls, because its guards cannot run",
    "timeout": "Turns' Grok hook did not finish in time, so calls can go on unchecked",
    "unchecked": "Turns' Grok hook could not run its guards, so calls go on unchecked",
}


def run_row(env: Mapping[str, str] | None = None):
    """The doctor's row that runs the hook as setup does (`run_check`): a hook that ends
    badly lets Grok run the call or refuses it, a fault `grok inspect` can't see."""
    from moxi.doctor import Row

    from .config import MODULE

    effective = dict(os.environ if env is None else env)
    if not installed(effective):
        return Row(MODULE, RUN_ROW, "off", f"{NOT_INSTALLED}, so no hook of turns' runs here")
    if not is_placed(effective):
        return Row(MODULE, RUN_ROW, "off", f'no hook of turns\' to run; the "{ROW}" row says '
                   "why")
    outcome, said = _run_check(effective)
    if outcome == "ok":
        return Row(MODULE, RUN_ROW, "ok", said)
    if outcome == "timeout":
        return Row(MODULE, RUN_ROW, "fail", said,
                   problem=_RUN_PROBLEMS[outcome],
                   fix_words="Try the turns checks again",
                   fix_command=_CHECK)
    return Row(MODULE, RUN_ROW, "fail", said,
               problem=_RUN_PROBLEMS[outcome],
               fix_words="Install turns again so it rewrites the Grok hook",
               fix_command=_INSTALL)


def rows():
    """The doctor's rows for Grok: the hook (`row`), then its run (`run_row`)."""
    return [row(), run_row()]


__all__ = ["BROKEN", "CHECK_TOOL", "CMD_FILE", "EVENT", "FILES", "GROK_HOME_ENV",
           "GrokHookError", "HOOK_FILE", "HOOKS_DIR", "HOST_ENV", "INSPECT_EVENT",
           "NAMED_WITHIN_CHARS", "NOT_INSTALLED", "REFUSAL", "ROW", "RUN_ROW",
           "SCRIPT_FILE", "SKIPPED", "TIMEOUT_S", "UNCHECKED", "check_payload",
           "cmd_path", "cmd_script", "find_program", "grok_dir", "grok_points",
           "hook_command", "hook_path", "hooks_dir", "inspect", "installed",
           "is_placed", "left_out", "listed", "managed_only", "matcher", "names",
           "patterns", "place", "placed_any", "placed_matcher", "placed_ping", "points",
           "posix_script", "remove", "row", "rows", "run_check", "run_hook", "run_row",
           "script_bytes", "script_name", "script_path", "selects", "unnamed",
           "wanted_hook", "way_out"]
