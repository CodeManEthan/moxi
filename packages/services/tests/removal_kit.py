"""A made-up package with a removal listener, written into the `site` fixture. The
listener runs in a child process, so a test steers it with files: `Listener.plan(...)`
says what its import and its call do, and each call is recorded, with what it saw, in
its `calls` file."""

from __future__ import annotations

import json
import time
from pathlib import Path

GROUP = "moxi.services.removals"
#: The variable that names where the listeners' files are, for the child.
DIR_ENV = "REMOVAL_KIT_DIR"

LISTENER = '''
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(os.environ["REMOVAL_KIT_DIR"]) / "{name}"


def _plan():
    try:
        return json.loads((HERE / "plan.json").read_text())
    except OSError:
        return {{}}


_AT_IMPORT = _plan().get("import")
if _AT_IMPORT == "hang":
    (HERE / "importing").write_text(str(os.getpid()))
    time.sleep(3600)
elif _AT_IMPORT == "exit":
    raise SystemExit(2)
elif _AT_IMPORT == "raise":
    raise ImportError("a part of it is missing")


class Stop(Exception):
    def __init__(self, reason, fix=None):
        super().__init__(reason)
        self.reason = reason
        self.fix = fix


def _sleeper(*, escape):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3600)"],
                             start_new_session=escape)
    (HERE / "child").write_text(str(child.pid))


def on_remove(service_id):
    import moxi.files
    import moxi.paths
    from moxi_services import api, store

    plan = _plan()
    name = service_id.partition("/")[2]
    row = store.get(name)
    seen = {{"id": service_id, "pid": os.getpid(), "t": time.time(),
            "service": api.service(service_id) is not None,
            "marked": bool(row and row.removing),
            "core_lock_held": moxi.files.lock_held(moxi.paths.core_lock())}}
    # The core lock is free: a listener may take it, as another package's add would.
    with moxi.files.lock(moxi.paths.core_lock(), timeout_s=5.0):
        seen["took_the_core_lock"] = True
    with open(HERE / "calls", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(seen) + "\\n")
    do = plan.get("call")
    if do == "refuse":
        raise Stop(plan["reason"], plan.get("fix"))
    if do == "plain":
        raise RuntimeError(plan["reason"])
    if do == "exit":
        os._exit(5)
    if do in ("child", "escaping child"):
        _sleeper(escape=do == "escaping child")
        time.sleep(3600)
    if do == "hang":
        (HERE / "calling").write_text(str(os.getpid()))
        time.sleep(3600)
    if do == "wait":
        (HERE / "waiting").write_text(str(os.getpid()))
        while not (HERE / "go").exists():
            time.sleep(0.05)
        (HERE / "go").unlink()
        then = _plan().get("then")
        if then == "refuse":
            raise Stop("not now")
'''


class Listener:
    """The files of one made-up listener."""

    def __init__(self, kit_dir: Path, name: str):
        self.name = name
        self.kit_dir = kit_dir
        kit_dir.mkdir(parents=True, exist_ok=True)

    def plan(self, **plan) -> None:
        """What the next import and call do: `import` (`hang`, `exit`, `raise`) and
        `call` (`refuse` with `reason` and `fix`, `plain` with `reason`, `exit`,
        `child`, `escaping child`, `hang`, `wait`, with `then` after the go)."""
        (self.kit_dir / "plan.json").write_text(json.dumps(plan))

    @property
    def calls(self) -> list[dict]:
        try:
            text = (self.kit_dir / "calls").read_text()
        except OSError:
            return []
        return [json.loads(line) for line in text.splitlines() if line]

    @property
    def ids(self) -> list[str]:
        return [call["id"] for call in self.calls]

    def pid_of(self, what: str, wait_s: float = 30.0) -> int:
        """The pid the listener wrote into file `what` (`waiting`, `calling`,
        `importing`, `child`), waiting up to `wait_s` for it."""
        deadline = time.monotonic() + wait_s
        while True:
            try:
                return int((self.kit_dir / what).read_text())
            except (OSError, ValueError):
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
        raise AssertionError(f"the listener {self.name} wrote no {what}")

    def go(self) -> None:
        (self.kit_dir / "go").write_text("")


def listener(site, monkeypatch, name: str = "widgets", *,
             target: str | None = None) -> Listener:
    """Write package `moxi_<name>`, distribution `moxi-<name>`, whose entry `<name>` in
    the removals group names `target` (its own `listener` module by default), and
    return its files."""
    package = f"moxi_{name}"
    kit_dir = site.root / "kit"
    monkeypatch.setenv(DIR_ENV, str(kit_dir))
    site.write(f"{package}/__init__.py", "")
    site.write(f"{package}/listener.py", LISTENER.format(name=name))
    info = f"moxi_{name}-0.1.0.dist-info"
    site.write(f"{info}/METADATA", f"Metadata-Version: 2.1\nName: moxi-{name}\nVersion: 0.1.0\n")
    site.write(f"{info}/entry_points.txt",
               f"[{GROUP}]\n{name} = {target or package + '.listener'}\n")
    return Listener(kit_dir / name, name)


def gone(pid: int, wait_s: float = 15.0) -> bool:
    """Whether process `pid` has ended, waiting up to `wait_s` for it."""
    import psutil

    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        try:
            if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
                return True
        except psutil.NoSuchProcess:
            return True
        time.sleep(0.1)
    return False


def end(pid: int) -> None:
    """End a process a test left running, if it still runs."""
    import psutil

    try:
        psutil.Process(pid).kill()
    except psutil.Error:
        pass


