"""Build the fixed far-shell command and its stdin script payload."""

from __future__ import annotations

import base64
from importlib.resources import files
from typing import Any

POSIX_BOOTSTRAP = "sh -c 'IFS= read -r n;s=$(dd bs=1 count=$n 2>/dev/null);eval \"$s\"'"
_POWERSHELL_BOOTSTRAP = r"""
$script:RemoteInput = [Console]::OpenStandardInput()
$digits = New-Object System.Collections.Generic.List[byte]
while (($b = $script:RemoteInput.ReadByte()) -ge 0 -and $b -ne 10) {
  if ($b -ne 13) { $digits.Add([byte]$b) }
}
$count = [int][Text.Encoding]::ASCII.GetString($digits.ToArray())
$body = New-Object byte[] $count
$offset = 0
while ($offset -lt $count) {
  $read = $script:RemoteInput.Read($body, $offset, $count - $offset)
  if ($read -eq 0) { exit 125 }
  $offset += $read
}
& ([ScriptBlock]::Create([Text.Encoding]::UTF8.GetString($body)))
exit $LASTEXITCODE
""".strip()
POWERSHELL_BOOTSTRAP = (
    "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand "
    + base64.b64encode(_POWERSHELL_BOOTSTRAP.encode("utf-16-le")).decode("ascii")
)


def command(os_name: str) -> str:
    """The fixed bootstrap command for a machine system."""
    return POWERSHELL_BOOTSTRAP if os_name == "windows" else POSIX_BOOTSTRAP


def _b64(value: str | bytes) -> str:
    data = value if isinstance(value, bytes) else value.encode("utf-8")
    return base64.b64encode(data).decode("ascii")


def _template(os_name: str) -> str:
    name = "work.ps1" if os_name == "windows" else "work.sh"
    return files(__package__).joinpath("far", name).read_text(encoding="utf-8")


def _posix_call(action: str, values: dict[str, Any]) -> str:
    lines = []
    for key, value in values.items():
        if isinstance(value, bool):
            value = "1" if value else "0"
        elif isinstance(value, (int, float)):
            value = str(value)
        lines.append(f"remote_{key}=$(remote_decode {_b64(value)!r})")
    if action == "prepare":
        names = ("work_dir", "job", "from_name", "age_hours", "tar_bytes")
    elif action == "run":
        names = ("work_dir", "run_dir", "cwd", "timeout_s", "system_temp", "mode",
                 "line", "env_count", "arg_count")
        for index in range(int(values["env_count"])):
            names += (f"env_{index}",)
        for index in range(int(values["arg_count"])):
            names += (f"arg_{index}",)
    elif action == "remove":
        names = ("work_dir", "run_dir")
    elif action == "sweep":
        names = ("work_dir", "age_hours", "dry_run")
    else:
        raise ValueError(f"unknown far action {action!r}")
    args = " ".join(f'"$remote_{name}"' for name in names)
    lines.append(f"remote_{action} {args}")
    return "\n".join(lines) + "\n"


def _powershell_call(action: str, values: dict[str, Any]) -> str:
    lines = []
    for key, value in values.items():
        if isinstance(value, bool):
            value = "1" if value else "0"
        elif isinstance(value, (int, float)):
            value = str(value)
        lines.append(f"$remote_{key} = Remote-Decode '{_b64(value)}'")
    if action == "prepare":
        names = ("work_dir", "job", "from_name", "age_hours", "tar_bytes")
    elif action == "run":
        names = ("work_dir", "run_dir", "cwd", "timeout_s", "system_temp", "mode",
                 "line", "env_count", "arg_count")
        for index in range(int(values["env_count"])):
            names += (f"env_{index}",)
        for index in range(int(values["arg_count"])):
            names += (f"arg_{index}",)
    elif action == "remove":
        names = ("work_dir", "run_dir")
    elif action == "sweep":
        names = ("work_dir", "age_hours", "dry_run")
    else:
        raise ValueError(f"unknown far action {action!r}")
    args = " ".join(f"$remote_{name}" for name in names)
    lines.append(f"Remote-{action.title()} {args}")
    return "\n".join(lines) + "\n"


def script(os_name: str, action: str, **values: Any) -> bytes:
    """The far script for one action, with every value carried as base64 data."""
    call = (_powershell_call(action, values) if os_name == "windows"
            else _posix_call(action, values))
    return (_template(os_name) + "\n" + call).encode("utf-8")


def packet(script_bytes: bytes, tail: bytes = b"") -> bytes:
    """A bootstrap packet: byte count, script bytes, then action input."""
    return str(len(script_bytes)).encode("ascii") + b"\n" + script_bytes + tail


__all__ = ["POSIX_BOOTSTRAP", "POWERSHELL_BOOTSTRAP", "command", "packet", "script"]
