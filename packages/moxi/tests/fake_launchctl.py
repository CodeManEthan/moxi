"""A fake `launchctl` (and `sysctl -n kern.bootsessionuuid`) whose state is a JSON file, so
the core's own process and the detached restart's process see one supervisor.

`SharedLaunchctl(state)` is a runner for the launchd fence in this process; run as a
script, `python -P fake_launchctl.py <state> <launchctl args...>`, it answers one call for
another process: the detached restart is given that argv as its `--launchctl`. Nothing
here reaches a real supervisor.

The state, created by `SharedLaunchctl.reset`:

    loaded     {label: {"pid", "args"}}: the jobs loaded, each with the
               `ProgramArguments` of the plist it was loaded from
    boot, asid the login: `sysctl` prints `boot`, `print gui/<uid>` names `asid` in its
               security context; None makes that read fail
    calls      every call, as its argv after the program; `print gui/<uid>/<label>`
               names the label's own state, `running` with a pid, else `not running`
    fail       {verb: stderr}: that verb fails with exit 5
    ghost      `bootout` answers done but leaves the job loaded, and the next `print`
               alone does not list it, so a `bootstrap` right after it is told "already
               loaded" (exit 5)
    kill       a pid that `bootout` ends first, as a `bootout` of the job a caller lives in
               ends that caller
    hold       a file `bootstrap` waits for (up to `HOLD_S`) before it answers; it sets
               `holding` while it waits
"""

from __future__ import annotations

import json
import os
import plistlib
import signal
import subprocess
import sys
import time
from pathlib import Path

#: How long a held `bootstrap` waits for its file.
HOLD_S = 20.0


class SharedLaunchctl:
    """A fence runner over the state file `state`."""

    def __init__(self, state: Path):
        self.state = Path(state)

    def reset(self, **fields) -> None:
        data = {"loaded": {}, "boot": "6F1A2B3C-0000-4000-8000-000000000001",
                "asid": "100008", "calls": [], "fail": {}, "ghost": False, "kill": None,
                "hold": None, "hidden": None}
        data.update(fields)
        self.state.write_text(json.dumps(data))

    def read(self) -> dict:
        from moxi import files

        # On Windows a read while another process replaces the file is refused a moment.
        return json.loads(files.windows_retry(self.state.read_text))

    def change(self, **fields) -> None:
        _edit(self.state, lambda data: data.update(fields))

    def argv(self) -> list[str]:
        """The `--launchctl` argv another process calls this fake by."""
        return [sys.executable, "-P", str(Path(__file__).resolve()), str(self.state)]

    def __call__(self, cmd, *, env=None, timeout=None):
        code, out, err = answer(self.state, list(cmd))
        return subprocess.CompletedProcess(cmd, code, out, err)


def _edit(state: Path, fn) -> dict:
    from moxi import files

    box: dict = {}

    def edit(old: bytes | None) -> bytes:
        data = json.loads(old or b"{}")
        fn(data)
        box.update(data)
        return json.dumps(data).encode("utf-8")

    files.update(state, edit)
    return box


def answer(state: Path, cmd: list[str]) -> tuple[int, str, str]:
    """One call: `(exit code, stdout, stderr)`."""
    if cmd[0] == "sysctl":
        data = _edit(state, lambda d: d["calls"].append(cmd))
        boot = data.get("boot")
        return (0, boot + "\n", "") if boot else (1, "", "sysctl: unknown oid")
    verb, args = cmd[1], cmd[2:]
    out: dict = {}

    def step(data: dict) -> None:
        data["calls"].append(cmd)
        if verb in data["fail"]:
            out["r"] = (5, "", data["fail"][verb])
        elif verb == "print" and args[0].count("/") == 2:
            label = args[0].rsplit("/", 1)[1]
            job = data["loaded"].get(label)
            if job is None or label == data.get("hidden"):
                out["r"] = (113, "", f'Could not find service "{label}" in domain')
            else:
                state = "running" if job.get("pid") else "not running"
                out["r"] = (0, f"{args[0]} = {{\n\tstate = {state}\n}}\n", "")
        elif verb == "print":
            hidden = data.get("hidden")
            data["hidden"] = None
            lines = [f"{args[0]} = {{", "\tservices = {"]
            for label, job in data["loaded"].items():
                if label != hidden:
                    lines.append(f"\t\t{job.get('pid') or '-'}\t0\t{label}")
            lines.append("\t}")
            if data.get("asid"):
                lines += ["\tsecurity context = {", f"\t\tasid = {data['asid']}", "\t}"]
            lines.append("}")
            out["r"] = (0, "\n".join(lines) + "\n", "")
        elif verb == "bootout":
            label = args[0].rsplit("/", 1)[1]
            if data.get("kill"):
                pid, data["kill"] = data["kill"], None
                try:
                    os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
                except OSError:
                    pass
            if label not in data["loaded"]:
                out["r"] = (3, "", "Boot-out failed: 3: No such process")
            elif data.get("ghost"):
                data["hidden"] = label
                out["r"] = (0, "", "")
            else:
                del data["loaded"][label]
                out["r"] = (0, "", "")
        elif verb == "bootstrap":
            body = plistlib.loads(Path(args[1]).read_bytes())
            label = body["Label"]
            if label in data["loaded"]:
                out["r"] = (5, "", "Bootstrap failed: 5: Input/output error")
            else:
                data["loaded"][label] = {"pid": 4242, "args": body.get("ProgramArguments")}
                out["r"] = (0, "", "")
        elif verb in ("kickstart", "kill", "enable", "disable"):
            out["r"] = (0, "", "")
        else:
            out["r"] = (64, "", f"fake launchctl: no verb {verb}")

    if verb == "bootstrap":
        from moxi import files

        hold = json.loads(files.windows_retry(state.read_text)).get("hold")
        if hold:
            _edit(state, lambda d: d.update(holding=True))
            deadline = time.monotonic() + HOLD_S
            while not Path(hold).exists() and time.monotonic() < deadline:
                time.sleep(0.05)
    _edit(state, step)
    return out["r"]


if __name__ == "__main__":
    code, stdout, stderr = answer(Path(sys.argv[1]), ["launchctl", *sys.argv[2:]])
    sys.stdout.write(stdout)
    sys.stderr.write(stderr)
    sys.exit(code)
