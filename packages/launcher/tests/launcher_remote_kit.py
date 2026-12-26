"""What the tests of a launch on another machine share: a machines record whose machines
reach the stand-in ssh (`launcher_fake_ssh.py`), each with a root of its own, and a stand-in
harness whose sign-in a test sets."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from moxi import paths

FAKE_SSH = Path(__file__).with_name("launcher_fake_ssh.py")

#: A stand-in harness: `<name> login status` / `<name> auth status` answer as
#: `FAKE_SIGNIN` says (`in`, the default, exit 0; `out`, "Not logged in", exit 1; `hang`);
#: any other call records its argv and folder in `FAKE_HARNESS_RUNS` and exits 0.
HARNESS = """import json, os, sys, time
args = sys.argv[1:]
if args[:2] in (["login", "status"], ["auth", "status"]):
    state = os.environ.get("FAKE_SIGNIN", "in")
    if state == "hang":
        time.sleep(60)
    if state == "out":
        print("Not logged in")
        sys.exit(1)
    print("Logged in")
    sys.exit(0)
out = os.environ.get("FAKE_HARNESS_RUNS")
if out:
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "%d.json" % os.getpid()), "w") as fh:
        json.dump({"argv": sys.argv, "cwd": os.getcwd(), "path": os.environ.get("PATH")}, fh)
print("the fake harness ran", flush=True)
"""

#: npm's cmd-shim as npm writes it today, for the script `{script}` under its folder.
NPM_SHIM = (
    '@ECHO off\r\nGOTO start\r\n:find_dp0\r\nSET dp0=%~dp0\r\nEXIT /b\r\n:start\r\n'
    'SETLOCAL\r\nCALL :find_dp0\r\n\r\nIF EXIST "%dp0%\\node.exe" (\r\n'
    '  SET "_prog=%dp0%\\node.exe"\r\n) ELSE (\r\n  SET "_prog=node"\r\n'
    '  SET PATHEXT=%PATHEXT:;.JS;=;%\r\n)\r\n\r\n'
    'endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  '
    '"%dp0%\\{script}" %*\r\n')
#: The script an npm shim's node runs in a stand-in harness: it starts the Python script
#: `{argv}` with its own arguments and ends as that ends.
NPM_SCRIPT = """const {{ spawnSync }} = require("node:child_process");
const [command, script] = {argv};
const ran = spawnSync(command, [script, ...process.argv.slice(2)], {{ stdio: "inherit" }});
process.exit(ran.status ?? 1);
"""


def write_harness(bin_dir: Path, name: str, *, npm: bool = False) -> Path:
    """A stand-in harness `name` in `bin_dir`: a script with its `#!` line, or on Windows a
    `.cmd` that runs it. With `npm` that `.cmd` is npm's shim, which needs node on `PATH`:
    the launcher hands a first turn to no other batch file."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / f"{name}-fake.py"
    script.write_text(HARNESS, encoding="utf-8")
    if sys.platform == "win32":
        path = bin_dir / f"{name}.cmd"
        text = f'@"{sys.executable}" "{script}" %*\r\n'
        if npm:
            started = script.with_suffix(".js")
            started.write_text(
                NPM_SCRIPT.format(argv=json.dumps([sys.executable, str(script)])),
                encoding="utf-8")
            text = NPM_SHIM.format(script=started.name)
        path.write_text(text, encoding="utf-8", newline="")
        return path
    path = bin_dir / name
    path.write_text(f"#!{sys.executable}\n" + HARNESS, encoding="utf-8")
    path.chmod(0o755)
    return path


class Machines:
    """The machines record and the stand-in ssh: `add(name, **entry)` records a machine
    and how its host answers; `calls()` the sessions asked for."""

    def __init__(self, tmp_path: Path):
        self.root = tmp_path
        self.setup = tmp_path / "fake-ssh.json"
        self.log = tmp_path / "fake-ssh.log"
        self.hosts: dict[str, dict] = {}
        self.tables: list[str] = []

    def there(self, name: str) -> Path:
        return self.root / "there" / name

    def add(self, name: str, *, os_name: str = "linux", reach: str = "ssh",
            timeout_s: float = 5, **entry) -> Path:
        if reach == "none":
            self.tables.append(f'[machines.{name}]\nreach = "none"\nos = "{os_name}"\n')
        else:
            words = [sys.executable, str(FAKE_SSH), str(self.setup)]
            self.tables.append(f'[machines.{name}]\nos = "{os_name}"\nhost = "{name}.host"\n'
                               f"ssh = {json.dumps(words)}\nconnect_timeout_s = {timeout_s}\n")
            self.hosts[f"{name}.host"] = {"there": str(self.there(name)), **entry}
        self.save()
        return self.there(name)

    def save(self) -> None:
        self.setup.write_text(json.dumps({"log": str(self.log), "hosts": self.hosts}),
                              encoding="utf-8")
        record = paths.Layout("machines").config_file()
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text("".join(self.tables), encoding="utf-8")

    def calls(self) -> list[dict]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]


def far_db(there: Path) -> Path:
    """The far machine's launch log."""
    return there / "moxi" / "state" / "launcher" / "launcher.db"


__all__ = ["HARNESS", "NPM_SHIM", "Machines", "far_db", "write_harness"]
