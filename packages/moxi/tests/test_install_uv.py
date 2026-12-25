"""`moxi install` end to end: the real installer in a uv tool environment, offline.

The core wheel is this checkout's; the modules are fake wheels kept outside the
find-links directory, so only `--from` reaches them, as before PyPI holds the modules.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest


#: The folder of an environment's scripts on this system.
SCRIPTS = "Scripts" if sys.platform == "win32" else "bin"


def exe(name: str) -> str:
    """A console script's file name on this system (`.exe` on Windows)."""
    return name + ".exe" if sys.platform == "win32" else name


@pytest.fixture
def tool(tmp_path, offline_uv_env, wheels):
    index = tmp_path / "index"      # what the tool's find-links reaches
    direct = tmp_path / "direct"    # reached only by --from
    log = tmp_path / "setup.log"
    wheels.core(index)
    wheels.build(index, "websockets", "15.0", {"websockets/__init__.py": ""})

    def setup(name: str) -> dict[str, str]:
        return {f"moxi_{name}/setup.py":
                f"def run():\n    with open({str(log)!r}, 'a') as fh:\n"
                f"        fh.write({name + chr(10)!r})\n    print('set up {name}')\n"}

    wheels.module(direct, "turns", requires=("moxi>=0.1,<0.2",),
                  extras={"codex": ["websockets>=13"]},
                  optional={"codex": "Reaches Codex sessions."},
                  setup="moxi_turns.setup:run", files=setup("turns"))
    wheels.module(direct, "cache", requires=("moxi>=0.1,<0.2",),
                  scripts={"moxi": "moxi.cli:main"},
                  setup="moxi_cache.setup:run", files=setup("cache"))
    comms_cli = ("def main(argv=None, prog=None):\n"
                 "    print(prog, *argv)\n    return 0\n")
    wheels.module(direct, "comms", requires=("moxi>=0.1,<0.2", "moxi-turns>=0.1,<0.2"),
                  extras={"cache": ["moxi-cache>=0.1,<0.2"],
                          "codex": ["moxi-turns[codex]>=0.1,<0.2"]},
                  optional={"cache": "Holds a cold send.", "codex": "Delivers to Codex."},
                  scripts={"moxi": "moxi.cli:main", "moxi-comms-daemon": "moxi.cli:main"},
                  setup="moxi_comms.setup:run", cli="moxi_comms.cli:main",
                  files={**setup("comms"), "moxi_comms/cli.py": comms_cli})

    done = subprocess.run(["uv", "tool", "install", "moxi", "--no-index",
                           "--find-links", str(index)],
                          env=offline_uv_env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr

    # The installed core reads a cached catalogue newer than its own, here one with every
    # module released, so listed names install as they will once released.
    from conftest import released_catalogue_text

    import moxi.catalogue as catalogue

    cached = catalogue.cached_path(offline_uv_env)
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(released_catalogue_text(), encoding="utf-8")

    class Tool:
        bin = Path(offline_uv_env["UV_TOOL_BIN_DIR"])
        prefix = Path(offline_uv_env["UV_TOOL_DIR"]) / "moxi"

        def frm(self, name: str) -> str:
            wheel = next(direct.glob(f"moxi_{name}-*.whl"))
            return f"moxi-{name} @ {wheel.as_uri()}"

        def moxi(self, *args: str, code: int = 0, stdout_only: bool = False) -> str:
            # The tool's own options must carry the re-runs: the environment sets none.
            env = {k: v for k, v in offline_uv_env.items()
                   if k not in ("UV_TOOL_DIR", "UV_TOOL_BIN_DIR")}
            done = subprocess.run([str(self.bin / "moxi"), *args], env=env,
                                  capture_output=True, text=True, timeout=300,
                                  stdin=subprocess.DEVNULL)
            assert done.returncode == code, done.stdout + done.stderr
            return done.stdout if stdout_only else done.stdout + done.stderr

        def receipt(self) -> dict:
            return tomllib.loads((self.prefix / "uv-receipt.toml").read_text())["tool"]

        def modules(self) -> dict[str, dict]:
            # stdout alone: a moxi beside uv on PATH is told on stderr as holding strays.
            info = json.loads(self.moxi("modules", "--json", stdout_only=True))
            return {m["name"]: m for m in info["modules"]}

        def setups(self) -> list[str]:
            return log.read_text().split() if log.exists() else []

    return Tool()


def test_install_in_a_uv_tool_env(tool):
    # The core alone: nothing installed yet.
    assert tool.modules() == {}

    # comms from git-like URLs, with its whole closure the environment lacks.
    out = tool.moxi("install", "comms", "--none",
                    "--from", tool.frm("comms"), "--from", tool.frm("turns"))
    assert sorted(tool.modules()) == ["comms", "turns"]
    receipt = tool.receipt()
    assert [r["name"] for r in receipt["requirements"]] == ["moxi", "moxi-comms",
                                                            "moxi-turns"]
    assert "path" in receipt["requirements"][1]
    assert receipt["options"]["find-links"]          # passed back, not dropped
    assert tool.setups() == ["turns", "comms"]       # required before requiring
    assert "comms [cache] not installed: Holds a cold send." in out
    assert "add it later with: moxi install comms --with cache" in out
    assert "turns offers codex too: moxi install turns" in out

    # cache beside comms goes in as comms' extra, so comms' range applies.
    tool.moxi("install", "cache", "--from", tool.frm("cache"))
    found = tool.modules()
    assert sorted(found) == ["cache", "comms", "turns"]
    comms = next(r for r in tool.receipt()["requirements"] if r["name"] == "moxi-comms")
    assert comms["extras"] == ["cache"] and "path" in comms
    assert tool.setups()[-1] == "cache"
    assert [o["installed"] for o in found["comms"]["optional"]] == [True, False]

    # An extra later: comms is present, so its setup runs again; the re-run keeps cache.
    out = tool.moxi("install", "comms", "--with", "codex")
    assert "comms is already installed" in out
    comms = next(r for r in tool.receipt()["requirements"] if r["name"] == "moxi-comms")
    assert comms["extras"] == ["cache", "codex"]
    found = tool.modules()
    assert sorted(found) == ["cache", "comms", "turns"]
    assert [o["installed"] for o in found["comms"]["optional"]] == [True, True]
    assert found["turns"]["optional"][0]["installed"] is True
    assert "now on: comms[codex]: Delivers to Codex." in out
    assert tool.setups()[-1] == "comms"

    # Dispatch, in the installed environment.
    assert tool.moxi("comms", "send", "x").strip() == "moxi comms send x"
    assert "the shortcut" not in tool.moxi("modules")


def test_uninstall_in_a_uv_tool_env_keeps_what_the_module_pulled_in(
        tool, tmp_path, uv_env, wheels):
    # A home of its own, so no harness folder of this account's is read or written.
    uv_env["HOME"] = str(tmp_path / "home")
    # relay needs turns, which the find-links index holds, so uv pulls turns in as a
    # dependency and the receipt names only relay. Neither ships a command of its own.
    # (The fixture's comms ships a `moxi` script, and uv takes that file away with comms,
    # the core's command with it.)
    wheels.module(tmp_path / "index", "turns", requires=("moxi>=0.1,<0.2",))
    relay = wheels.module(tmp_path / "relay", "relay",
                          requires=("moxi>=0.1,<0.2", "moxi-turns>=0.1,<0.2"))
    tool.moxi("install", "relay", "--none", "--from", f"moxi-relay @ {relay.as_uri()}")
    assert sorted(tool.modules()) == ["relay", "turns"]
    assert [r["name"] for r in tool.receipt()["requirements"]] == ["moxi", "moxi-relay"]

    out = tool.moxi("uninstall", "relay")
    assert "uninstalled relay (moxi-relay 0.1.0)" in out
    assert ("turns was installed for relay, and nothing else requires it now; uninstall "
            "it with: moxi uninstall turns") in out
    assert sorted(tool.modules()) == ["turns"]
    # The re-run wrote turns into the receipt, or uv would have taken it away.
    assert [r["name"] for r in tool.receipt()["requirements"]] == ["moxi", "moxi-turns"]
    assert tool.receipt()["options"]["find-links"]
    # turns' own uninstall line works, and leaves the core alone.
    tool.moxi("uninstall", "turns")
    assert tool.modules() == {}
    assert [r["name"] for r in tool.receipt()["requirements"]] == ["moxi"]


def test_install_names_the_closure_when_a_member_is_left_out(tool):
    out = tool.moxi("install", "comms", "--none", "--from", tool.frm("comms"), code=1)
    assert "the install failed" in out
    assert "one --from for each Moxi distribution the module needs" in out
    assert tool.modules() == {}


def test_install_in_a_plain_env(tool, tmp_path, offline_uv_env):
    venv = tmp_path / "venv"
    index = tmp_path / "index"
    for args in (["venv", str(venv)],
                 ["pip", "install", "--python", str(venv / SCRIPTS / exe("python")),
                  "--no-index", "--find-links", str(index), "moxi"]):
        done = subprocess.run(["uv", *args], env=offline_uv_env, capture_output=True, text=True,
                              timeout=120)
        assert done.returncode == 0, done.stderr
    # Each relative form of --from, typed in the wheels' folder.
    direct = tmp_path / "direct"
    comms = next(direct.glob("moxi_comms-*.whl"))
    turns = next(direct.glob("moxi_turns-*.whl"))
    done = subprocess.run([str(venv / SCRIPTS / "moxi"), "install", "comms", "--none",
                           "--from", f"moxi-comms @ ./{comms.name}",
                           "--from", f"moxi-turns @ file:{turns.name}"],
                          env=offline_uv_env, capture_output=True, text=True, timeout=300,
                          stdin=subprocess.DEVNULL, cwd=direct)
    assert done.returncode == 0, done.stdout + done.stderr
    assert comms.as_uri() in done.stdout and turns.as_uri() in done.stdout
    # uv by its found path, which on Windows ends `uv.exe` in any case and is quoted.
    assert re.search(r"\buv(\.exe)?'? pip install --python", done.stdout, re.IGNORECASE)
    assert "installed comms" in done.stdout and "installed turns" in done.stdout


# -- which uv sources the uv call follows ---------------------------------------------------

#: A PEP 517 backend each fake checkout's package carries in its own folder, so uv builds
#: it offline: a wheel of `src/`, with the `[project]` table's name, version,
#: dependencies and entry points. An editable build (a workspace member as uv takes it
#: from its workspace) is the same wheel.
BACKEND = '''\
import base64, hashlib, os, tomllib, zipfile


def get_requires_for_build_wheel(config_settings=None):
    return []


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    with open("pyproject.toml", "rb") as fh:
        project = tomllib.load(fh)["project"]
    name, version = project["name"], project["version"]
    norm = name.replace("-", "_")
    info = f"{norm}-{version}.dist-info"
    files = {}
    for root, _, found in os.walk("src"):
        for each in found:
            path = os.path.join(root, each)
            with open(path, "rb") as fh:
                files[os.path.relpath(path, "src").replace(os.sep, "/")] = fh.read()
    meta = ["Metadata-Version: 2.1", f"Name: {name}", f"Version: {version}"]
    meta += [f"Requires-Dist: {r}" for r in project.get("dependencies", [])]
    files[f"{info}/METADATA"] = ("\\n".join(meta) + "\\n").encode()
    files[f"{info}/WHEEL"] = (b"Wheel-Version: 1.0\\nGenerator: moxi-tests\\n"
                              b"Root-Is-Purelib: true\\nTag: py3-none-any\\n")
    groups = project.get("entry-points", {})
    if groups:
        files[f"{info}/entry_points.txt"] = "".join(
            f"[{g}]\\n" + "".join(f"{k} = {v}\\n" for k, v in items.items())
            for g, items in groups.items()).encode()
    wheel = f"{norm}-{version}-py3-none-any.whl"
    record = []
    with zipfile.ZipFile(os.path.join(wheel_directory, wheel), "w") as whl:
        for rel, data in files.items():
            whl.writestr(rel, data)
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
            record.append(f"{rel},sha256={digest.decode()},{len(data)}")
        record.append(f"{info}/RECORD,,")
        whl.writestr(f"{info}/RECORD", "\\n".join(record) + "\\n")
    return wheel


build_editable = build_wheel
'''


def toml_list(items) -> str:
    return "[" + ", ".join(json.dumps(i) for i in items) + "]"


def package(pkg_dir: Path, name: str, *, version: str = "0.1.0", requires=(),
            module: str | None = None, sources: dict[str, str] | None = None,
            dev=()) -> Path:
    """A source package uv can build offline. `module` makes it a Moxi module of that
    name; `sources` is its own `[tool.uv.sources]`, name to inline table."""
    from conftest import announcement

    pkg = name.replace("-", "_")
    lines = ["[project]", f'name = "{name}"', f'version = "{version}"',
             f"dependencies = {toml_list(requires)}"]
    if module:
        lines += ['[project.entry-points."moxi.modules"]', f'{module} = "{pkg}.module"']
        (pkg_dir / "src" / pkg).mkdir(parents=True)
        (pkg_dir / "src" / pkg / "module.py").write_text(announcement())
    else:
        (pkg_dir / "src" / pkg).mkdir(parents=True)
    (pkg_dir / "src" / pkg / "__init__.py").write_text("")
    if dev:
        lines += ["[dependency-groups]", f"dev = {toml_list(dev)}"]
    if sources:
        lines += ["[tool.uv.sources]", *(f"{k} = {v}" for k, v in sources.items())]
    lines += ["[build-system]", "requires = []", 'build-backend = "fake_backend"',
              'backend-path = ["."]']
    (pkg_dir / "pyproject.toml").write_text("\n".join(lines) + "\n")
    (pkg_dir / "fake_backend.py").write_text(BACKEND)
    return pkg_dir


def workspace(root: Path, members: dict[str, dict], *, sources: list[str]) -> Path:
    """A uv workspace checkout: a virtual root whose sources name `sources` as workspace
    members, and one package per member under `packages/<folder>`."""
    lines = ["[tool.uv.workspace]",
             f"members = {toml_list('packages/' + f for f in members)}",
             "[tool.uv.sources]", *(f"{name} = {{ workspace = true }}" for name in sources)]
    root.mkdir(parents=True)
    (root / "pyproject.toml").write_text("\n".join(lines) + "\n")
    for member, spec in members.items():
        package(root / "packages" / member, **spec)
    return root


def commit(repo: Path) -> None:
    """`repo` as a git repository with one commit of everything in it."""
    import shutil

    if shutil.which("git") is None:
        pytest.skip("git is not on PATH")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                  "-c", "commit.gpgsign=false", "commit", "-qm", "checkout"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True,
                       timeout=60)


#: The fake Moxi workspace's distributions, as its catalogue lists them.
MOXI_WORKSPACE = ["moxi", "moxi-alpha", "moxi-dev"]


@pytest.fixture
def checkouts(tmp_path):
    """The checkouts a `--from` reaches: a Moxi workspace (moxi, moxi-dev and the module
    alpha, whose dev group names moxi-dev), a standalone module whose own sources take
    moxi from that workspace, a third-party module with a path source of its own, and a
    third-party workspace whose module needs a sibling that is no Moxi distribution."""
    root = tmp_path / "checkouts"
    moxi_ws = workspace(root / "moxi", {
        "moxi": dict(name="moxi", version="0.1.9"),
        "moxi-dev": dict(name="moxi-dev"),
        "alpha": dict(name="moxi-alpha", module="alpha", requires=["moxi>=0.1,<0.2"],
                      dev=["moxi-dev"]),
    }, sources=MOXI_WORKSPACE)
    commit(moxi_ws)
    beta = package(root / "beta", "moxi-beta", module="beta", requires=["moxi>=0.1,<0.2"],
                   sources={"moxi": f'{{ path = "{(moxi_ws / "packages" / "moxi").as_posix()}" }}'})
    package(root / "zzlib", "zzlib-not-on-any-index")
    acme = package(root / "acme", "moxi-acme", module="acme",
                   requires=["moxi>=0.1,<0.2", "zzlib-not-on-any-index"],
                   sources={"zzlib-not-on-any-index": '{ path = "../zzlib" }'})
    acme_ws = workspace(root / "acmews", {
        "gamma": dict(name="moxi-gamma", module="gamma",
                      requires=["moxi>=0.1,<0.2", "acme-helper"]),
        "helper": dict(name="acme-helper"),
    }, sources=["acme-helper"])
    commit(acme_ws)
    # Two reaches whose moxi comes from a source the module's folder doesn't hold: a
    # sibling member's own sources, and a local path dependency's.
    moxi_path = f'{{ path = "{(moxi_ws / "packages" / "moxi").as_posix()}" }}'
    sib_ws = workspace(root / "sibws", {
        "epsilon": dict(name="moxi-epsilon", module="epsilon",
                        requires=["moxi>=0.1,<0.2", "sib-helper"]),
        "helper": dict(name="sib-helper", requires=["moxi>=0.1,<0.2"],
                       sources={"moxi": moxi_path}),
    }, sources=["sib-helper"])
    package(root / "zztwo", "zztwo-not-on-any-index", requires=["moxi>=0.1,<0.2"],
            sources={"moxi": moxi_path})
    zeta = package(root / "zeta", "moxi-zeta", module="zeta",
                   requires=["moxi>=0.1,<0.2", "zztwo-not-on-any-index"],
                   sources={"zztwo-not-on-any-index": '{ path = "../zztwo" }'})

    class Checkouts:
        def alpha_dir(self) -> str:
            return f"moxi-alpha @ {(moxi_ws / 'packages' / 'alpha').as_uri()}"

        def alpha_git(self) -> str:
            return f"moxi-alpha @ git+{moxi_ws.as_uri()}#subdirectory=packages/alpha"

        def beta(self) -> str:
            return f"moxi-beta @ {beta.as_uri()}"

        def acme(self) -> str:
            return f"moxi-acme @ {acme.as_uri()}"

        def gamma_dir(self) -> str:
            return f"moxi-gamma @ {(acme_ws / 'packages' / 'gamma').as_uri()}"

        def gamma_git(self) -> str:
            return f"moxi-gamma @ git+{acme_ws.as_uri()}#subdirectory=packages/gamma"

        def epsilon(self) -> str:
            return f"moxi-epsilon @ {(sib_ws / 'packages' / 'epsilon').as_uri()}"

        def zeta(self) -> str:
            return f"moxi-zeta @ {zeta.as_uri()}"

    return Checkouts()


@pytest.fixture(params=["tool", "plain"])
def moxi_env(request, tmp_path, offline_uv_env, wheels):
    """A released moxi 0.1.0 (the core wheel, from find-links, so not editable), in a uv
    tool environment or a plain venv, reading a catalogue that lists alpha."""
    index = tmp_path / "index"
    wheels.core(index)
    env = {k: v for k, v in offline_uv_env.items()
           if k not in ("UV_TOOL_DIR", "UV_TOOL_BIN_DIR")}
    if request.param == "tool":
        steps = [["tool", "install", "moxi", "--no-index", "--find-links", str(index)]]
        moxi_exe = Path(offline_uv_env["UV_TOOL_BIN_DIR"]) / "moxi"
        python = (Path(offline_uv_env["UV_TOOL_DIR"]) / "moxi" / SCRIPTS / exe("python"))
    else:
        venv = tmp_path / "venv"
        python = venv / SCRIPTS / exe("python")
        steps = [["venv", str(venv)],
                 ["pip", "install", "--python", str(python), "--no-index", "--find-links",
                  str(index), "moxi"]]
        moxi_exe = venv / SCRIPTS / "moxi"
    for args in steps:
        done = subprocess.run(["uv", *args], env=offline_uv_env, capture_output=True,
                              text=True, timeout=120)
        assert done.returncode == 0, done.stderr

    import moxi.catalogue as catalogue

    cached = catalogue.cached_path(offline_uv_env)
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text('version = 1000000\n\n[[module]]\nname = "alpha"\n'
                      'distribution = "moxi-alpha"\nsummary = "A module."\n',
                      encoding="utf-8")

    class MoxiEnv:
        kind = request.param
        prefix = Path(offline_uv_env["UV_TOOL_DIR"]) / "moxi"

        def moxi(self, *args: str, code: int = 0) -> str:
            # The tool's own options must carry the re-runs: the environment sets none.
            done = subprocess.run([str(moxi_exe), *args], env=env, capture_output=True,
                                  text=True, timeout=300, stdin=subprocess.DEVNULL)
            assert done.returncode == code, done.stdout + done.stderr
            return done.stdout + done.stderr

        def core(self) -> tuple[str, str | None]:
            """The installed moxi's version and its `direct_url.json`, None when it came
            from an index: a swap for a checkout's moxi changes both."""
            script = ("import importlib.metadata as m; d = m.distribution('moxi'); "
                      "print(d.version); print(d.read_text('direct_url.json'))")
            done = subprocess.run([str(python), "-c", script], env=env,
                                  capture_output=True, text=True, timeout=60)
            assert done.returncode == 0, done.stderr
            version, url = done.stdout.split("\n", 1)
            return version, None if url.strip() == "None" else url.strip()

        def installed(self) -> list[str]:
            script = ("import importlib.metadata as m; print('\\n'.join(sorted("
                      "d.metadata['Name'] for d in m.distributions())))")
            done = subprocess.run([str(python), "-c", script], env=env,
                                  capture_output=True, text=True, timeout=60)
            return done.stdout.split()

        def receipt(self) -> dict:
            return tomllib.loads((self.prefix / "uv-receipt.toml").read_text())["tool"]

    return MoxiEnv()


RELEASED = ("0.1.0", None)


@pytest.mark.parametrize("how", ["path", "git"])
def test_a_from_of_a_moxi_checkout_keeps_the_installed_moxi(moxi_env, checkouts, how):
    spec = checkouts.alpha_dir() if how == "path" else checkouts.alpha_git()
    out = moxi_env.moxi("install", "alpha", "--from", spec)
    assert "installed alpha (moxi-alpha 0.1.0)" in out
    assert moxi_env.core() == RELEASED
    assert "moxi-dev" not in moxi_env.installed()
    if moxi_env.kind == "tool":
        held = moxi_env.receipt()["options"]["no-sources-package"]
        assert set(MOXI_WORKSPACE) <= set(held) and len(held) == len(set(held))


def test_a_standalone_checkout_sourcing_moxi_keeps_the_installed_moxi(moxi_env, checkouts):
    moxi_env.moxi("install", "beta", "--from", checkouts.beta())
    assert moxi_env.core() == RELEASED
    assert "moxi-beta" in moxi_env.installed()


def test_a_third_party_module_keeps_its_own_path_source(moxi_env, checkouts):
    moxi_env.moxi("install", "acme", "--from", checkouts.acme())
    assert {"moxi-acme", "zzlib-not-on-any-index"} <= set(moxi_env.installed())
    assert moxi_env.core() == RELEASED
    if moxi_env.kind == "tool":
        assert "no-sources-package" not in moxi_env.receipt().get("options", {})


def test_a_third_party_workspace_by_path_installs_as_before(moxi_env, checkouts):
    moxi_env.moxi("install", "gamma", "--from", checkouts.gamma_dir())
    assert {"moxi-gamma", "acme-helper"} <= set(moxi_env.installed())
    assert moxi_env.core() == RELEASED


def test_a_third_party_workspace_by_git_url_is_refused_and_swaps_nothing(moxi_env,
                                                                         checkouts):
    # The URL can't be read ahead, so Moxi's workspace list is ignored, uv drops the
    # workspace's membership and refuses its sibling: the residual the hint names.
    out = moxi_env.moxi("install", "gamma", "--from", checkouts.gamma_git(), code=1)
    assert "not a workspace member" in out
    assert "clone the repository and give the module's folder to --from" in out
    assert moxi_env.core() == RELEASED
    assert "moxi-gamma" not in moxi_env.installed()


@pytest.mark.parametrize("first", ["alpha", "alpha-git", "gamma"])
def test_a_tool_env_with_the_list_names_why_a_third_party_workspace_is_refused(
        moxi_env, checkouts, first):
    # uv drops every workspace's membership once a source is skipped, so a tool env whose
    # receipt holds the list can't take gamma's sibling from its workspace, whichever
    # comes first. Nothing is swapped, and the line names the cause and the way out, not
    # the URL hint, even when the receipt holds a URL.
    if moxi_env.kind != "tool":
        pytest.skip("a plain environment's call holds only what it installs")
    from moxi._sources import URL_HINT, WORKSPACE_HINT

    specs = {"alpha": checkouts.alpha_dir(), "alpha-git": checkouts.alpha_git(),
             "gamma": checkouts.gamma_dir()}
    second = "alpha" if first == "gamma" else "gamma"
    moxi_env.moxi("install", first.split("-")[0], "--from", specs[first])
    out = moxi_env.moxi("install", second, "--from", specs[second], code=1)
    assert "not a workspace member" in out
    assert WORKSPACE_HINT in " ".join(out.split())
    assert URL_HINT not in " ".join(out.split())
    assert moxi_env.core() == RELEASED
    assert f"moxi-{second}" not in moxi_env.installed()


@pytest.mark.parametrize("module", ["epsilon", "zeta"])
def test_moxi_sourced_by_a_sibling_or_a_path_dependency_is_not_swapped(moxi_env, checkouts,
                                                                       module):
    # The module's own folder names no Moxi distribution, but a workspace sibling
    # (epsilon) or a local path dependency (zeta) takes moxi from a path. Every source
    # name of the reach is ignored, so uv fails on the helper rather than swap moxi.
    spec = checkouts.epsilon() if module == "epsilon" else checkouts.zeta()
    moxi_env.moxi("install", module, "--from", spec, code=1)
    assert moxi_env.core() == RELEASED
    assert f"moxi-{module}" not in moxi_env.installed()


def test_uninstall_re_runs_a_receipt_written_without_the_flags(moxi_env, checkouts, tmp_path,
                                                              wheels):
    if moxi_env.kind != "tool":
        pytest.skip("a plain environment's uninstall resolves nothing")
    delta = wheels.module(tmp_path / "delta", "delta", requires=("moxi>=0.1,<0.2",))
    moxi_env.moxi("install", "alpha", "--from", checkouts.alpha_dir())
    moxi_env.moxi("install", "delta", "--from", f"moxi-delta @ {delta.as_uri()}")
    # The receipt as an install before the flags left it: alpha's folder, no list.
    path = moxi_env.prefix / "uv-receipt.toml"
    text, count = re.subn(r"(?ms)^no-sources-package = \[.*?\]\n", "", path.read_text())
    assert count == 1
    path.write_text(text)
    assert "no-sources-package" not in moxi_env.receipt().get("options", {})

    moxi_env.moxi("uninstall", "delta")
    assert "moxi-delta" not in moxi_env.installed()
    assert "moxi-alpha" in moxi_env.installed()
    assert moxi_env.core() == RELEASED


def test_a_partial_set_is_refused_by_uv(tmp_path, offline_uv_env, checkouts, wheels):
    # Why the set holds every source name of the workspace: with any name ignored, uv
    # reads alpha outside its workspace and refuses moxi-dev, still sourced from it.
    index = tmp_path / "index"
    wheels.core(index)
    venv = tmp_path / "venv"
    python = venv / SCRIPTS / exe("python")
    for args in (["venv", str(venv)],
                 ["pip", "install", "--python", str(python), "--no-index", "--find-links",
                  str(index), "moxi"]):
        done = subprocess.run(["uv", *args], env=offline_uv_env, capture_output=True,
                              text=True, timeout=120)
        assert done.returncode == 0, done.stderr
    base = ["uv", "pip", "install", "--python", str(python)]
    done = subprocess.run([*base, "--no-sources-package", "moxi",
                           "--no-sources-package", "moxi-alpha", checkouts.alpha_dir()],
                          env=offline_uv_env, capture_output=True, text=True, timeout=120)
    assert done.returncode != 0
    assert "not a workspace member" in done.stderr
    done = subprocess.run([*base, *[a for n in MOXI_WORKSPACE
                                    for a in ("--no-sources-package", n)],
                           checkouts.alpha_dir()],
                          env=offline_uv_env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr


# -- the set, by argv -------------------------------------------------------------------------

def flags(names) -> list[str]:
    return [a for name in names for a in ("--no-sources-package", name)]


@pytest.fixture
def argv_env(monkeypatch):
    """uv on PATH at a made-up path, and moxi-comms installed beside moxi."""
    import shutil

    import moxi._sources as sources

    real_which = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: "/u/uv" if name == "uv"
                        else real_which(name, *a, **k))
    monkeypatch.setattr(sources, "installed", lambda: {"moxi", "moxi-comms"})
    return sources


def test_the_plain_argv_ignores_sources_per_requirement(argv_env, checkouts, tmp_path):
    import moxi.install as install
    from moxi.install import Req, parse_from

    def argv(*reqs):
        return install._plain_command(list(reqs))

    head = ["/u/uv", "pip", "install", "--python", sys.executable]
    # A folder of a workspace whose sources name moxi: every source name there.
    alpha = parse_from(checkouts.alpha_dir())
    assert argv(alpha) == [*head, *flags(["moxi", "moxi-alpha", "moxi-comms", "moxi-dev"]),
                           alpha.text()]
    # The same folder as its workspace root's URL with a subdirectory.
    root = Path(install._sources.file_path(alpha.url)).parents[1]
    sub = Req("moxi-alpha", url=f"{root.as_uri()}#subdirectory=packages/alpha")
    assert argv(sub)[5:-1] == flags(["moxi", "moxi-alpha", "moxi-comms", "moxi-dev"])
    # A standalone folder whose own sources take moxi from the workspace's folder: that
    # folder's workspace is read too.
    assert argv(parse_from(checkouts.beta()))[5:-1] == flags(
        ["moxi", "moxi-alpha", "moxi-comms", "moxi-dev"])
    # A third-party folder whose sibling member, or local path dependency, takes moxi
    # from a source of its own: every source name of that reach, the workspace that moxi
    # comes from included.
    reach = ["moxi", "moxi-alpha", "moxi-comms", "moxi-dev"]
    assert argv(parse_from(checkouts.epsilon()))[5:-1] == flags(sorted([*reach,
                                                                       "sib-helper"]))
    assert argv(parse_from(checkouts.zeta()))[5:-1] == flags(sorted([
        *reach, "zztwo-not-on-any-index"]))
    # A git URL: Moxi's own workspace list, from the catalogue.
    git = parse_from(checkouts.alpha_git())
    listed = argv_env.workspace_distributions()
    assert "moxi-dev" in listed and "moxi-turns" in listed
    assert argv(git)[5:-1] == flags(sorted({*listed, "moxi-comms"}))
    # A plain name, a released version, a wheel, a third-party module's own path source,
    # a third-party workspace whose sources name no Moxi distribution: no flag.
    wheel = tmp_path / "moxi_x-0.1.0-py3-none-any.whl"
    wheel.write_bytes(b"")
    for req in (Req("moxi-comms"), Req("moxi-comms", specifier=">=0.1"),
                Req("moxi-x", url=wheel.as_uri()), parse_from(checkouts.acme()),
                parse_from(checkouts.gamma_dir())):
        assert argv(req) == [*head, req.text()]
    # Mixed: the union, each name once.
    assert argv(alpha, git, Req("moxi-comms"))[5:-3] == flags(sorted({
        *listed, "moxi-alpha", "moxi-comms"}))


def test_the_reach_follows_path_sources_once_each(tmp_path):
    from moxi._sources import project_sources

    def project(where: Path, sources: dict[str, str], extra: str = "") -> Path:
        where.mkdir(parents=True)
        lines = [extra, "[tool.uv.sources]", *(f"{k} = {v}" for k, v in sources.items())]
        (where / "pyproject.toml").write_text("\n".join(lines) + "\n")
        return where

    # Two folders whose path sources point at each other: each is read once.
    one = project(tmp_path / "one", {"two": '{ path = "../two" }'})
    project(tmp_path / "two", {"one": '{ path = "../one" }',
                               "moxi": '[{ path = "../core", marker = "sys_platform != \'x\'" }]'})
    assert project_sources(one) == {"one", "two", "moxi"}
    # A folder a workspace excludes is no member: its root's sources and its would-be
    # siblings' aren't read.
    root = project(tmp_path / "ws", {"ws-lib": "{ workspace = true }"},
                   '[tool.uv.workspace]\nmembers = ["pkgs/*"]\nexclude = ["pkgs/out"]')
    project(root / "pkgs" / "lib", {"moxi": '{ path = "../../../core" }'})
    out = project(root / "pkgs" / "out", {"three": '{ git = "https://example.invalid/x" }'})
    assert project_sources(out) == {"three"}
    assert project_sources(root / "pkgs" / "lib") == {"ws-lib", "moxi"}


def test_a_third_party_workspace_checkout_is_told_apart(checkouts):
    from moxi._sources import has_plain_workspace
    from moxi.install import parse_from

    assert has_plain_workspace([parse_from(checkouts.gamma_dir())])
    for spec in (checkouts.alpha_dir(), checkouts.acme(), checkouts.epsilon(),
                 checkouts.gamma_git()):
        assert not has_plain_workspace([parse_from(spec)])


def test_pips_argv_is_unchanged(argv_env, checkouts, monkeypatch):
    import shutil

    import moxi.install as install

    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None)
    alpha = install.parse_from(checkouts.alpha_git())
    assert install._plain_command([alpha]) == [sys.executable, "-P", "-m", "pip", "install",
                                               alpha.text()]


@pytest.mark.parametrize("held", [None, ["moxi-dev", "zz-other", "moxi-dev"]])
def test_the_tool_argv_gives_each_name_once(argv_env, checkouts, tmp_path, held):
    import moxi.install as install

    receipt = {"tool": {"requirements": [{"name": "moxi"}],
                        "options": {"find-links": ["file:///w"]}}}
    if held is not None:
        receipt["tool"]["options"]["no-sources-package"] = held
    alpha = install.parse_from(checkouts.alpha_dir())
    argv, _, _ = install.tool_command(receipt, tmp_path / "moxi", [alpha], "uv", tmp_path)
    tail = argv[argv.index("file:///w") + 1:]
    if held is None:
        assert tail == flags(["moxi", "moxi-alpha", "moxi-comms", "moxi-dev"])
    else:
        assert tail == flags(["moxi-dev", "zz-other", "moxi", "moxi-alpha", "moxi-comms"])
    # A plain name adds none, and the receipt's own list is written back as it is.
    argv, _, _ = install.tool_command(receipt, tmp_path / "moxi",
                                      [install.Req("moxi-comms")], "uv", tmp_path)
    assert argv[argv.index("file:///w") + 1:] == flags(held or [])


def test_a_uv_without_the_flag_is_named(argv_env, monkeypatch):
    import moxi.install as install
    from moxi.install import InstallError

    monkeypatch.setattr(argv_env, "uv_version", lambda uv: (0, 9, 25))
    with pytest.raises(InstallError, match=r"from 0\.9\.26 on; /u/uv is 0\.9\.25"):
        install._check_uv(["/u/uv", "pip", "install", "--no-sources-package", "moxi", "x"])
    install._check_uv(["/u/uv", "pip", "install", "x"])  # no flag: no question asked
    monkeypatch.setattr(argv_env, "uv_version", lambda uv: (0, 9, 26))
    install._check_uv(["/u/uv", "pip", "install", "--no-sources-package", "moxi", "x"])


def test_uv_version_reads_uv(tmp_path):
    import shutil

    import moxi._sources as sources

    assert sources.uv_version(str(tmp_path / "no-uv")) is None
    if shutil.which("uv") is None:
        pytest.skip("uv is not on PATH")
    assert len(sources.uv_version(shutil.which("uv"))) == 3


def test_a_file_url_is_read_as_a_path_on_each_system():
    from moxi._sources import file_path

    assert file_path("git+file:///r/x") is None
    assert file_path("https://h/x") is None
    if sys.platform == "win32":
        assert file_path("file:///C:/r/x%20y#subdirectory=p/m") == Path(r"C:\r\x y\p\m")
    else:
        assert file_path("file:///r/x%20y#subdirectory=p/m") == Path("/r/x y/p/m")
        assert file_path("file://localhost/r/x") == Path("/r/x")


def test_the_workspace_list_is_the_root_pyprojects_workspace_sources():
    import moxi._sources as sources
    import moxi.catalogue as catalogue

    root = Path(__file__).resolve().parents[3] / "pyproject.toml"
    if not root.is_file():
        pytest.skip("the workspace root isn't here (an installed copy is being tested)")
    table = tomllib.loads(root.read_text(encoding="utf-8"))["tool"]["uv"]["sources"]
    members = sorted(name for name, source in table.items()
                     if isinstance(source, dict) and source.get("workspace") is True)
    assert sources.workspace_distributions(catalogue.shipped()) == members
