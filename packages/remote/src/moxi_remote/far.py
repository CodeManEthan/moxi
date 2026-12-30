"""Build the fixed far-shell command and its stdin script payload."""

from __future__ import annotations

import base64
import re
import secrets
from collections.abc import Iterable
from importlib.resources import files
from typing import Any

POSIX_BOOTSTRAP = "sh -c 'IFS= read -r n;s=$(dd bs=1 count=$n 2>/dev/null);eval \"$s\"'"
_POWERSHELL_BOOTSTRAP = (
    "$RemoteInput=[Console]::OpenStandardInput();$n=0;"
    "while(($b=$RemoteInput.ReadByte()) -gt 13){$n=$n*10+$b-48};"
    "$s=[byte[]]::new($n);$o=0;"
    "while($o -lt $n){$r=$RemoteInput.Read($s,$o,$n-$o);if($r -lt 1){exit 125};$o+=$r};"
    "&([ScriptBlock]::Create([Text.Encoding]::UTF8.GetString($s)));exit $LASTEXITCODE"
)
POWERSHELL_BOOTSTRAP = (
    "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand "
    + base64.b64encode(_POWERSHELL_BOOTSTRAP.encode("utf-16-le")).decode("ascii")
)
# The run session's far script ends its stderr with `EXIT_MARK <nonce> <code>`, so the
# command's exit code reaches the near side whatever the far login shell does with it.
EXIT_MARK = "moxi-remote-exit"
# Prepare's far script writes this line to stderr while its tar receives or extracts; the
# near side counts it as progress and leaves it out of what prepare said.
PROGRESS_MARK = "moxi-remote-progress"
# Prepare's far script fails with this line, then `free=<bytes> needed=<bytes>`, when the
# work directory's disk has less free than the shipped tree and the floor need.
LOW_SPACE = "too little free space:"
SILENCE_S = 60
_ARGS = {
    "prepare": ("work_dir", "job", "run_name", "from_name", "age_hours", "tar_bytes", "silence_s",
                "min_free_bytes"),
    "run": ("work_dir", "run_dir", "cwd", "timeout_s", "silence_s", "system_temp", "mode",
            "line", "env_count", "arg_count"),
    "remove": ("work_dir", "run_dir"),
    "sweep": ("work_dir", "age_hours", "dry_run", "uv_cache"),
}
_POSIX_FUNCTION = re.compile(r"^([a-z_]+)\(\) \{$")
_POWERSHELL_FUNCTION = re.compile(r"^function ([A-Za-z-]+)\b")


def command(os_name: str) -> str:
    """The fixed bootstrap command for a machine system."""
    return POWERSHELL_BOOTSTRAP if os_name == "windows" else POSIX_BOOTSTRAP


def _b64(value: str | bytes) -> str:
    data = value if isinstance(value, bytes) else value.encode("utf-8")
    return base64.b64encode(data).decode("ascii")


def _template(os_name: str) -> str:
    name = "work.ps1" if os_name == "windows" else "work.sh"
    return files(__package__).joinpath("far", name).read_text(encoding="utf-8")


def _split(text: str, os_name: str) -> tuple[list[str], list[tuple[str, str]]]:
    """The template's lines outside functions, and each function's name and text."""
    start = _POWERSHELL_FUNCTION if os_name == "windows" else _POSIX_FUNCTION
    prelude: list[str] = []
    functions: list[tuple[str, str]] = []
    current: tuple[str, list[str]] | None = None
    in_here = False
    for line in text.splitlines():
        if current is None:
            found = start.match(line)
            if found:
                current = (found.group(1), [line])
            else:
                prelude.append(line)
            continue
        current[1].append(line)
        # A PowerShell here-string's own lines never close the function.
        if in_here:
            in_here = not line.startswith(("'@", '"@'))
        elif os_name == "windows" and line.rstrip().endswith(("@'", '@"')):
            in_here = True
        elif line == "}":
            functions.append((current[0], "\n".join(current[1])))
            current = None
    if current is not None:
        raise ValueError(f"far function {current[0]} has no closing brace")
    return prelude, functions


def _used(os_name: str, call: str) -> str:
    """The template's prelude and the functions the call reaches, in template order."""
    prelude, functions = _split(_template(os_name), os_name)
    bodies = dict(functions)
    wanted: set[str] = set()
    pending = [call]
    while pending:
        text = pending.pop()
        for name, body in functions:
            if name not in wanted and re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text):
                wanted.add(name)
                pending.append(bodies[name])
    kept = [body for name, body in functions if name in wanted]
    return "\n".join(prelude).rstrip() + "\n\n" + "\n\n".join(kept) + "\n"


def _text(value: Any) -> str | bytes:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    return value


def _names(action: str, values: dict[str, Any]) -> tuple[str, ...]:
    if action not in _ARGS:
        raise ValueError(f"unknown far action {action!r}")
    names = _ARGS[action]
    if action == "run":
        names += tuple(f"env_{index}" for index in range(int(values["env_count"])))
        names += tuple(f"arg_{index}" for index in range(int(values["arg_count"])))
    if action == "prepare" and "names" in values:
        names += ("names",)
    return names


def _posix_call(action: str, values: dict[str, Any]) -> str:
    lines = []
    for key, value in values.items():
        # The trailing x keeps the value's own trailing newlines from $( ).
        lines.append(f"remote_{key}=$(remote_decode {_b64(_text(value))!r}; printf x)")
        lines.append(f"remote_{key}=${{remote_{key}%x}}")
    args = " ".join(f'"$remote_{name}"' for name in _names(action, values))
    lines.append(f"remote_{action} {args}")
    if action == "run":
        lines.append("remote_code=$?")
        lines.append(f"printf '{EXIT_MARK} %s %s\\n' \"$remote_nonce\" \"$remote_code\" >&2")
        lines.append('exit "$remote_code"')
    return "\n".join(lines) + "\n"


def _powershell_call(action: str, values: dict[str, Any]) -> str:
    lines = ["$global:RemoteFailed = $false"]
    for key, value in values.items():
        lines.append(f"$remote_{key} = Remote-Decode '{_b64(_text(value))}'")
    args = " ".join(f"$remote_{name}" for name in _names(action, values))
    lines += [
        "$global:LASTEXITCODE = 0",
        f"try {{ Remote-{action.title()} {args} }}",
        "catch {",
        "  if (-not $global:RemoteFailed) {",
        "    [Console]::Error.WriteLine('moxi remote run: ' + $_.Exception.Message)",
        "  }",
        "  $global:LASTEXITCODE = 125",
        "}",
    ]
    if action == "run":
        lines.append(f"[Console]::Error.WriteLine('{EXIT_MARK} ' + $remote_nonce + ' ' + "
                     "$global:LASTEXITCODE)")
    return "\n".join(lines) + "\n"


def script(os_name: str, action: str, **values: Any) -> bytes:
    """The far script for one action, with every value carried as base64 data.

    It holds only the template's functions the action reaches. `silence_s` defaults to
    `SILENCE_S`; a run's `nonce` names its exit line. Prepare's `min_free_bytes`, the
    free space its tree must leave, defaults to 0, which reads no free space; a sweep's
    `uv_cache`, whether it clears what runs leave in uv's cache, defaults to False.
    """
    if action in ("prepare", "run"):
        values.setdefault("silence_s", SILENCE_S)
    if action == "prepare":
        values.setdefault("min_free_bytes", 0)
    if action == "sweep":
        values.setdefault("uv_cache", False)
    if action == "run":
        values.setdefault("nonce", "")
    call = (_powershell_call(action, values) if os_name == "windows"
            else _posix_call(action, values))
    return (_used(os_name, call) + "\n" + call).encode("utf-8")


def tree_names(os_name: str, arcnames: Iterable[str]) -> tuple[dict[str, str], str]:
    """Each tree name as the far tar receives it, and the far renames that restore it.

    A Windows host's own tar skips or garbles a name outside its ANSI code page. For
    Windows, each path part that is not ASCII travels under an ASCII stand-in, and
    prepare's `names` value carries the renames that give the parts their real names
    after the tar is out: stand-in path and real part, parents first, all joined by NUL.
    Other systems receive every name as it is, and no renames.
    """
    arcnames = list(arcnames)
    if os_name != "windows":
        return {name: name for name in arcnames}, ""
    token = secrets.token_hex(4)
    while any(token in name for name in arcnames):
        token = secrets.token_hex(4)
    stand_ins: dict[tuple[str, ...], str] = {}
    renames: list[str] = []
    sent: dict[str, str] = {}
    for name in arcnames:
        parts = name.split("/")
        out: list[str] = []
        for index, part in enumerate(parts):
            if part.isascii():
                out.append(part)
                continue
            key = tuple(parts[:index + 1])
            if key not in stand_ins:
                stand_ins[key] = f"moxi-name-{token}-{len(stand_ins)}"
                renames += ["/".join([*out, stand_ins[key]]), part]
            out.append(stand_ins[key])
        sent[name] = "/".join(out)
    return sent, "\0".join(renames)


def packet(script_bytes: bytes, tail: bytes = b"") -> bytes:
    """A bootstrap packet: byte count, script bytes, then action input."""
    return str(len(script_bytes)).encode("ascii") + b"\n" + script_bytes + tail


__all__ = ["EXIT_MARK", "LOW_SPACE", "POSIX_BOOTSTRAP", "POWERSHELL_BOOTSTRAP", "PROGRESS_MARK",
           "SILENCE_S", "command", "packet", "script", "tree_names"]
