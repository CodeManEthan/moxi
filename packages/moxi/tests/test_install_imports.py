"""`moxi install` and `moxi uninstall` import no more of moxi once their uv call has run.

The uv call may replace the running moxi (a released upgrade a module needs), and a module
the parent first imports after it would then come from a package folder that has changed
or gone. Each case runs a fresh interpreter through `moxi.cli.main`, as a person runs the
command, with fakes only where the process meets the world: uv found on PATH, the uv
call (`install.run`) and the `uv --version` it is checked with, the fresh processes that
read the environment (`install.snapshot`) and the list of choices
(`install.choice_list`), the settle child's start
(`_settle._start`, so `run_settle` and `child_argv` really run), the editable mark this
suite's own moxi carries, and the environment's prefix (the test's own) with, for the uv
tool environment, its receipt. The fake uv call records which moxi modules are loaded,
and when the command returns no other is. Each kind of environment is run with and
without an extra (a second uv call), and so is `moxi uninstall --purge`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from conftest import announcement, metadata

DRIVER = textwrap.dedent("""\
    import json
    import os
    import shutil
    import sys
    import tomllib
    from pathlib import Path

    cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    sys.path.insert(0, cfg["site"])

    from moxi import _settle, _sources, install

    def loaded():
        return {name for name in sys.modules if name == "moxi" or name.startswith("moxi.")}

    before = []
    calls = []

    def run(argv, env=None, cwd=None):
        if not before:
            before.append(loaded())
        calls.append(argv)
        return 0

    item = {"name": "probe", "distribution": "moxi-probe", "version": "0.1.0",
            "state": "present", "reason": None, "requires": [],
            "optional": [{"extra": "more", "installed": False, "sentence": "More of it.",
                          "add": "moxi install probe --with more"}]}

    def snapshot(python):
        if not calls:
            return {"modules": []}
        more = dict(item["optional"][0], installed=len(calls) > 1)
        return {"modules": [dict(item, optional=[more])]}

    class Child:
        def wait(self):
            return cfg["settle_code"]

        def send_signal(self, signum):
            pass

    real_which = shutil.which
    real_env = install.install_env

    def install_env():
        # The checks run; the prefix is the test's own, so nothing of this suite's
        # environment is moved aside on Windows.
        found = real_env()
        prefix = Path(cfg["prefix"])
        if cfg["kind"] != "tool":
            return install.InstallEnv(install.PLAIN, prefix, found.python)
        receipt = tomllib.loads((prefix / "uv-receipt.toml").read_text(encoding="utf-8"))
        return install.InstallEnv(install.TOOL, prefix, found.python, receipt)

    shutil.which = lambda name, *a, **k: cfg["uv"] if name == "uv" else real_which(name, *a, **k)
    _sources.uv_version = lambda uv: (0, 13, 7)
    install._direct_url = lambda name: None
    install.install_env = install_env
    install.run = run
    install.snapshot = snapshot
    install.choice_list = lambda python, request: {"lines": [], "text": "the list"}
    _settle._start = lambda argv, env, fd: Child()

    from moxi import cli

    if cfg["terminal"]:
        from moxi import paths
        from moxi.terminal import _record

        terminal_record = paths.terminal_record()
        terminal_record.parent.mkdir(parents=True, exist_ok=True)
        terminal_record.write_text(_record.text(_record.of(os.environ), _record.version()),
                                   encoding="ascii")

    sys.argv = ["moxi", *cfg["argv"]]
    code = cli.main()
    late = sorted(loaded() - before[0]) if before else None
    Path(cfg["out"]).write_text(json.dumps({"code": code, "calls": len(calls), "late": late,
                                            "tty": sys.stdin.isatty()}),
                                encoding="utf-8")
""")

#: A git URL: the install can't read it ahead, so the uv call carries the source flags.
SOURCE = "moxi-probe @ git+https://example.invalid/probe.git"

STORES = "{'db': {'root': 'data', 'path': 'probe.db', 'kind': 'sqlite', 'rebuildable': True}}"


def _site(root: Path) -> None:
    """The probe module, installed: its package, announcement and metadata."""
    package = root / "moxi_probe"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "module.py").write_text(announcement(STORES=STORES), encoding="utf-8")
    info = root / "moxi_probe-0.1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(metadata("moxi-probe", "0.1.0"), encoding="utf-8")
    (info / "entry_points.txt").write_text("[moxi.modules]\nprobe = moxi_probe.module\n",
                                           encoding="utf-8")


def _receipt(prefix: Path) -> None:
    (prefix / "uv-receipt.toml").write_text(textwrap.dedent(f"""\
        [tool]
        requirements = [
            {{ name = "moxi" }},
            {{ name = "moxi-probe", url = "{SOURCE.split(" @ ")[1]}" }},
        ]
        entrypoints = [
            {{ name = "moxi", install-path = "/b/moxi", from = "moxi" }},
        ]

        [tool.options]
        find-links = ["file:///w"]
        """), encoding="utf-8")


def _drive(tmp_path: Path, kind: str, argv: list[str], *, installed: bool,
           terminal: bool = False, settle_code: int = 0) -> dict:
    site = tmp_path / "site"
    site.mkdir()
    if installed:
        _site(site)
    prefix = tmp_path / "env"
    prefix.mkdir()
    if kind == "tool":
        _receipt(prefix)
    driver = tmp_path / "driver.py"
    driver.write_text(DRIVER, encoding="utf-8")
    out = tmp_path / "out.json"
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"site": str(site), "kind": kind, "prefix": str(prefix),
                               "uv": str(tmp_path / "uv"), "argv": argv, "out": str(out),
                               "terminal": terminal, "settle_code": settle_code}),
                   encoding="utf-8")
    # PATH holds this interpreter's folder alone, so the stray check that opens a command
    # finds no other moxi on this machine.
    env = {**os.environ, "PATH": os.path.dirname(sys.executable)}
    stdin = subprocess.DEVNULL
    terminal_fds = ()
    if terminal and os.name != "nt":
        terminal_fds = os.openpty()
        os.write(terminal_fds[0], b"n\n")
        stdin = terminal_fds[1]
    try:
        done = subprocess.run([sys.executable, str(driver), str(cfg)], cwd=tmp_path, env=env,
                              stdin=stdin, capture_output=True, text=True, timeout=120)
    finally:
        for fd in terminal_fds:
            os.close(fd)
    assert out.exists(), done.stdout + done.stderr
    return {**json.loads(out.read_text(encoding="utf-8")), "output": done.stdout + done.stderr}


@pytest.mark.parametrize("kind", ["plain", "tool"])
@pytest.mark.parametrize("extra", [False, True], ids=["no-extra", "extra"])
def test_install_imports_no_moxi_module_after_its_uv_call(tmp_path, kind, extra):
    argv = ["install", "probe", "--from", SOURCE] + (["--with", "more"] if extra else [])
    found = _drive(tmp_path, kind, argv, installed=False)
    assert found["code"] == 0, found["output"]
    assert found["calls"] == (2 if extra else 1), found["output"]
    assert found["late"] == [], f"imported after the uv call: {found['late']}"


def test_install_with_settings_imports_no_moxi_module_after_its_uv_call(tmp_path):
    """One value for the module it sets up, and one for a module it doesn't, which the
    report names."""
    argv = ["install", "probe", "--from", SOURCE, "--set", "a=1", "--set", "other:b=2"]
    found = _drive(tmp_path, "tool", argv, installed=False)
    assert found["code"] == 1, found["output"]
    assert "Run: moxi install other --from " in found["output"]
    assert "--set b=2\n" in found["output"]
    assert found["calls"] == 1, found["output"]
    assert found["late"] == [], f"imported after the uv call: {found['late']}"


def test_a_stopped_install_with_settings_imports_no_moxi_module_after_its_uv_call(tmp_path):
    """The settle step fails, so the line that goes on is built after the uv call."""
    argv = ["install", "probe", "--from", SOURCE, "--set", "a=1"]
    found = _drive(tmp_path, "tool", argv, installed=False, settle_code=1)
    assert found["code"] == 1, found["output"]
    assert "run: moxi install probe --set a=1\n" in found["output"]
    assert found["late"] == [], f"imported after the uv call: {found['late']}"


def test_install_imports_no_moxi_module_after_its_uv_call_from_terminal(tmp_path):
    found = _drive(tmp_path, "plain", ["install", "probe", "--from", SOURCE],
                   installed=False, terminal=True)
    assert found["code"] == 0, found["output"]
    assert found["calls"] == 1, found["output"]
    assert found["tty"] is True
    assert found["late"] == [], f"imported after the uv call: {found['late']}"


@pytest.mark.parametrize("kind", ["plain", "tool"])
def test_uninstall_imports_no_moxi_module_after_its_uv_call(tmp_path, kind):
    found = _drive(tmp_path, kind, ["uninstall", "probe", "--purge", "--yes"],
                   installed=True)
    assert found["code"] == 0, found["output"]
    assert found["calls"] == 1, found["output"]
    assert found["late"] == [], f"imported after the uv call: {found['late']}"
