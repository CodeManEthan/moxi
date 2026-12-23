"""What `moxi comms acp` composes, as one record a test compares: the dry run's output,
the host's command line, its environment, the printed plan, the Windows adapter's spec
and the two processes the Windows path spawns. Paths of the test's own and the comms
command are put in words (`<TMP>`, `<RUNTIME>`, `<HOME>`, `<COMMS>`, `<PYTHON>`), so the
record is the same on every machine. `fixtures/acp_compose.json` holds the record the
test compares with."""

from __future__ import annotations

import json
import os
import signal
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

from moxi_comms import cli
from moxi_comms.adapters import acp_wrapper
from moxi_comms.context import own_comms

FIXTURE = Path(__file__).parent / "fixtures" / "acp_compose.json"

#: Each launch the record holds, by its `moxi comms acp` words after `--cwd`.
LAUNCHES = {
    "plain": ["--harness", "muse", "--name", "worker"],
    "full": ["--harness", "opencode", "--name", "worker", "--scope", "proj-a",
             "--director", "lead@proj-a", "--resume", "ses-9",
             "--instructions-file", "{seat}", "--mode", "build", "--keep-stricter",
             "--needs-guards", "--agent-arg=--flag", "--agent-arg", "x"],
    "claude": ["--harness", "claude", "--name", "worker", "--instructions-file", "{seat}"],
}


class _Pipe:
    def __init__(self):
        self.written = b""

    def fileno(self) -> int:
        return -1

    def write(self, data: bytes) -> None:
        self.written += data

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass


def _windows_path(item, monkeypatch, norm) -> dict:
    """The Windows wrapper's two spawns, with every system call it makes played."""
    from moxi import proc as moxi_proc

    spawned: list = []

    def spawn(argv, **kwargs):
        spawned.append({"argv": [norm(a) for a in argv], "lifeline": kwargs.get("lifeline"),
                        "env": sorted(kwargs.get("env") or ())})
        return SimpleNamespace(pid=5000 + len(spawned), stdout=_Pipe(), stdin=_Pipe(),
                               lifeline=_Pipe(), wait=lambda: 0)

    monkeypatch.setattr(signal, "SIGBREAK", signal.SIGTERM, raising=False)
    monkeypatch.setattr(signal, "signal", lambda *_a: None)
    monkeypatch.setattr(moxi_proc, "spawn", spawn)
    monkeypatch.setattr(moxi_proc, "identity",
                        lambda pid: SimpleNamespace(pid=4242, started=17.5))
    monkeypatch.setattr(acp_wrapper, "await_word", lambda *_a, **_k: ("B", ""))
    env = item.env({"PATH": "/usr/bin", "HOME": "/home/you"})
    argv = item.host_argv("moxi-turns-acp-host")
    code = acp_wrapper._spawn_and_wait(item, item.agent, "moxi-turns-acp-host", argv, env,
                                       ready_wait_s=0.1)
    return {"code": code, "spawned": spawned}


def compose(tmp_path, capsys, monkeypatch) -> dict:
    """The record, for every launch in `LAUNCHES`."""
    monkeypatch.setattr(uuid, "uuid4",
                        lambda: uuid.UUID("0123456789abcdef0123456789abcdef"))
    seat = tmp_path / "seat.md"
    seat.write_text("Seat instructions here.\n", encoding="utf-8")
    words = {"{seat}": str(seat)}
    swaps = [(sys.executable, "<PYTHON>"),
             (os.environ["MOXI_COMMS_RUNTIME_DIR"], "<RUNTIME>"),
             (os.environ["MOXI_COMMS_HOME"], "<HOME>"), (str(tmp_path), "<TMP>")]
    comms = own_comms()
    if comms:
        swaps.insert(1, (str(Path(comms.split()[0]).parent), "<COMMS>"))

    def norm(text):
        for value, word in swaps:
            text = text.replace(value, word)
        return text

    out: dict = {}
    for name, launch in LAUNCHES.items():
        launch = [words.get(word, word) for word in launch]
        launch = [*launch[:4], "--cwd", str(tmp_path), *launch[4:]]
        code = cli.main(["acp", *launch, "--dry-run"], prog="moxi comms")
        said = capsys.readouterr()
        args = acp_wrapper.build_parser().parse_args(launch)
        item = acp_wrapper.plan(args, check_profile=lambda _h, _m: None)
        item.key = "0123456789ab"
        env = item.env({"PATH": "/usr/bin", "MOXI_COMMS_NAME": "old", "HOME": "/home/you"})
        lines: list = []
        acp_wrapper.print_plan(item, item.host_argv("moxi-turns-acp-host"),
                               say=lines.append)
        spec = acp_wrapper.adapter_spec(item.agent, item, 4242, 17.5)
        with monkeypatch.context() as played:
            windows = _windows_path(item, played, norm)
        out[name] = {"code": code, "stdout": norm(said.out), "stderr": norm(said.err),
                     "argv": [norm(a) for a in item.host_argv("moxi-turns-acp-host")],
                     "env": {k: norm(v) for k, v in sorted(env.items())},
                     "plan": [norm(line) for line in lines],
                     "spec": json.loads(norm(json.dumps(spec))),
                     "writes_layer_one": item.writes_layer_one, "kind": item.KIND,
                     "dir": norm(str(item.dir)), "log": norm(str(item.log_path())),
                     "claim": norm(str(item.claim_socket)), "windows": windows}
    out["ADAPTER_CODE"] = acp_wrapper.ADAPTER_CODE
    out["HOST"] = acp_wrapper.HOST
    out["PROG"] = acp_wrapper.PROG
    out["READY_WAIT_S"] = acp_wrapper.READY_WAIT_S
    return out
