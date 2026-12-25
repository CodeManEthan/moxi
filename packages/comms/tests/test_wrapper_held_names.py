"""Every launch wrapper starts nothing under a name a live session holds.

Each wrapper runs in a child process to its end, its harness (or turns' host for it) a
stand-in script that writes a line when it starts. A name a live session holds ends the
launch before the harness starts, with exit 3 and the same words on every wrapper, and the
holder keeps the name; a free name binds and starts the harness.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from importlib import metadata
from pathlib import Path

import pytest
from conftest import LAUNCHES, PROC_WAIT_S, wait_until

from moxi import exit as moxi_exit

#: Each launch wrapper's console script, the module and function it runs, and the words
#: that launch a session as `name` behind the stand-in `harness`.
WRAPPERS = {
    "moxi-comms-acp": ("moxi_comms.adapters.acp_wrapper", "main",
                       lambda name, harness: ["--harness", "muse", "--name", name,
                                              "--global"]),
    "moxi-comms-claude": ("moxi_comms.adapters.session", "main",
                          lambda name, harness: ["--name", name, "--global",
                                                 "--claude", harness]),
    "moxi-comms-codex": ("moxi_comms.adapters.codex", "main",
                         lambda name, harness: ["--name", name, "--global",
                                                "--no-window"]),
    "moxi-comms-opencode": ("moxi_comms.adapters.opencode_wrapper", "main",
                            lambda name, harness: ["--name", name, "--global",
                                                   "--no-window"]),
    "moxi-comms-pi": ("moxi_comms.adapters.pi_wrapper", "main",
                      lambda name, harness: ["--name", name, "--global", "--pi",
                                             harness]),
    "moxi-comms-terminal": ("moxi_comms.adapters.acp_wrapper", "terminal_main",
                            lambda name, harness: ["--harness", "grok", "--name", name,
                                                   "--global", "--", "grok"]),
}

#: comms' console scripts that launch no session.
NOT_LAUNCHES = {"moxi-comms-daemon", "moxi-comms-provision", "moxi-comms-shim"}

#: The child: every host script found as the stand-in, turns' hosts available, then the
#: wrapper's own entry point. On Linux the child is the subreaper of what it starts, so
#: the adapter it forks comes back to it: once the entry point returns, it waits up to
#: `REAP_S` for each of them to end and prints `left <count>` (`left -` elsewhere).
CHILD = textwrap.dedent("""
    import importlib, os, pathlib, sys, time
    import moxi.paths, moxi_turns

    harness, module, function, reap_s, *words = sys.argv[1:]
    moxi.paths.script = lambda name: pathlib.Path(harness)
    moxi_turns.codex_host_available = lambda: True
    moxi_turns.codex_host_refusal = lambda env=None: None
    moxi_turns.opencode_host_available = lambda: True
    subreaper = False
    if sys.platform.startswith("linux"):
        import ctypes
        subreaper = ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0) == 0
    code = getattr(importlib.import_module(module), function)(words)
    left = "-"
    if subreaper:
        deadline = time.monotonic() + float(reap_s)
        left = 0
        while True:
            try:
                pid, _ = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                break
            if pid == 0:
                if time.monotonic() > deadline:
                    left = 1
                    break
                time.sleep(0.05)
    print(f"left {left}", flush=True)
    raise SystemExit(code)
""")
#: How long the child waits for what it started to end, in seconds.
REAP_S = 20.0


@pytest.fixture
def harness(tmp_path):
    """A stand-in harness: it writes a line when it starts, then ends once `release`
    is there."""
    out = tmp_path / "harness.out"
    release = tmp_path / "release"
    script = tmp_path / "harness"
    script.write_text(textwrap.dedent(f"""\
        #!/bin/sh
        echo "started $$" >> {out}
        while [ ! -e {release} ]; do sleep 0.05; done
        """))
    script.chmod(0o755)
    return {"script": script, "out": out, "release": release}


def run(script: Path, wrapper: str, name: str, *, timeout_s: float = 60.0):
    module, function, words = WRAPPERS[wrapper]
    return subprocess.run(
        [sys.executable, "-c", CHILD, str(script), module, function, str(REAP_S),
         *words(name, str(script))],
        env=dict(os.environ), capture_output=True, text=True, timeout=timeout_s)


def test_the_table_names_every_launch_wrapper_comms_installs():
    scripts = {ep.name: ep.value for ep in metadata.entry_points(group="console_scripts")
               if ep.name.startswith("moxi-comms-")}
    launches = set(scripts) - NOT_LAUNCHES
    assert launches == set(WRAPPERS)
    for name, (module, function, _) in WRAPPERS.items():
        assert scripts[name] == f"{module}:{function}"


@LAUNCHES
@pytest.mark.parametrize("wrapper", sorted(WRAPPERS))
def test_a_name_a_live_session_holds_starts_no_harness(rig, harness, wrapper):
    harness["release"].touch()          # a harness that did start would end at once
    rig.shim(name="heldname", global_=True)
    with rig.daemon._lock:
        holder = rig.daemon.bindings.get("heldname")
    assert holder is not None
    proc = run(harness["script"], wrapper, "heldname")
    assert proc.returncode == moxi_exit.REFUSED, proc.stderr
    assert "heldname was not launched: heldname is already bound" in proc.stderr
    assert not harness["out"].exists(), "the harness never started"
    assert proc.stdout.splitlines()[-1] in ("left 0", "left -"), \
        "the wrapper's adapter ended with the launch"
    with rig.daemon._lock:
        assert rig.daemon.bindings.get("heldname") is holder, "the holder keeps its name"


@LAUNCHES
@pytest.mark.parametrize("wrapper", ["moxi-comms-pi"])
def test_a_free_name_binds_and_starts_the_harness(rig, harness, wrapper):
    harness["release"].touch()
    proc = run(harness["script"], wrapper, "freename")
    assert proc.returncode == 0, proc.stderr
    assert harness["out"].read_text().startswith("started "), proc.stderr
    assert wait_until(lambda: "freename" not in rig.daemon.bindings, PROC_WAIT_S), \
        "the adapter lets the name go with the harness"
