"""No install, extra or uninstall takes a module that stays to an older version, or to the
empty 0.0.0 that holds its name on the index: `moxi._floors` alone, and `moxi install` and
`moxi uninstall` with the real uv, offline, on an index of small wheels.

The index holds what PyPI does after a release that names one still to come: each name's
placeholder, comms 0.3.5 whose extras cache and memory ask for versions that aren't there,
and comms 0.3.4, which has no extra memory.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from moxi import _floors, install
from moxi.install import Req

#: The folder of an environment's scripts on this system.
SCRIPTS = "Scripts" if sys.platform == "win32" else "bin"
COMMS_CLI = "def main(argv=None, prog=None):\n    print(prog, *argv)\n    return 0\n"


# -- the lines -----------------------------------------------------------------------------

def held(reqs, have, pins=()) -> dict[str, str]:
    from moxi._vendor.packaging.requirements import Requirement

    found = [Requirement(line) for line in _floors.floors(reqs, have, pins)]
    return {req.name: set(str(req.specifier).split(",")) for req in found}


def test_each_module_here_is_held_and_no_other_may_be_the_placeholder():
    found = held([Req("moxi"), Req("moxi-far")],
                 {"moxi": "0.1.17", "moxi-turns": "0.2.14", "other-module": "2.0"})
    assert found["moxi"] == {">=0.1.17", "!=0.0.0"}
    assert found["moxi-turns"] == {">=0.2.14", "!=0.0.0"}
    assert found["other-module"] == {">=2.0", "!=0.0.0"}
    # What is asked for, and what the catalogue lists, an extra may bring in.
    assert found["moxi-far"] == found["moxi-cache"] == {"!=0.0.0"}


@pytest.mark.parametrize("req", [Req("moxi-comms", url="file:///w/old.whl"),
                                 Req("moxi-comms", editable="/src/comms")])
def test_a_named_source_is_held_to_nothing(req):
    assert "moxi-comms" not in held([req], {"moxi-comms": "0.3.5"})
    assert "moxi-comms" not in held([req], {})


def test_a_dev_version_holds_itself_and_a_local_one_its_public_part():
    found = held([], {"moxi-comms": "0.4.0.dev3", "moxi-turns": "0.2.14+here"})
    assert ">=0.4.0.dev3" in found["moxi-comms"]
    assert ">=0.2.14" in found["moxi-turns"]


def test_the_persons_pin_goes_before_a_floor_it_shuts_out():
    have = {"moxi-comms": "0.3.5"}
    pin = Req("moxi-comms", specifier="==0.3.4")
    assert "moxi-comms" not in held([pin], have)
    assert "moxi-comms" not in held([Req("moxi-comms")], have, [pin])
    assert ">=0.3.5" in held([Req("moxi-comms", specifier="<0.4")], have)["moxi-comms"]


def test_a_placeholder_already_here_is_held_to_nothing():
    assert "moxi-comms" not in held([Req("moxi-comms")], {"moxi-comms": "0.0.0"})


@pytest.mark.parametrize("specifier, ours", [
    ("!=0.0.0,>=0.3.5", True), (">=0.3.5, !=0.0.0", True), ("!=0.0.0", True),
    (">=0.3.5", False), ("==0.3.4", False), ("!=0.0.0,>=0.3,<0.4", False),
    ("!=0.0.0,==0.3.4", False)])
def test_a_floor_is_known_by_its_form(specifier, ours):
    assert _floors.is_floor({"name": "moxi-comms", "specifier": specifier}) is ours


RECEIPT = '''\
[tool]
requirements = [
    { name = "moxi" },
    { name = "moxi-comms", extras = ["codex"] },
]
constraints = [%s]
python = "/somewhere/python"
entrypoints = [
    { name = "moxi", install-path = "/b/moxi", from = "moxi" },
]
'''
FLOOR = '{ name = "moxi-comms", specifier = "!=0.0.0,>=0.3.5" }'
OWN = '{ name = "websockets", specifier = "<14" }'


@pytest.fixture
def here(monkeypatch):
    """What is installed, as `moxi._floors.versions` reads it."""
    found = {"moxi": "0.1.17", "moxi-comms": "0.3.6"}
    monkeypatch.setattr(_floors, "versions", lambda: dict(found))
    return found


def test_the_receipt_holds_one_floor_for_each_module_here(tmp_path, here):
    path = tmp_path / "uv-receipt.toml"
    brought = '{ name = "moxi", specifier = "!=0.0.0" }'
    absent = '{ name = "moxi-cache", specifier = "!=0.0.0" }'
    path.write_text(RECEIPT % f"{FLOOR}, {OWN}, {FLOOR}, {brought}, {absent}",
                    encoding="utf-8")
    _floors.settle_receipt(path, python=(None,))
    want = tomllib.loads(RECEIPT % OWN)["tool"]
    want["constraints"] += [{"name": "moxi-comms", "specifier": "!=0.0.0,>=0.3.6"},
                            {"name": "moxi", "specifier": "!=0.0.0,>=0.1.17"}]
    del want["python"]
    assert tomllib.loads(path.read_text())["tool"] == want
    here.clear()
    path.write_text(RECEIPT % FLOOR, encoding="utf-8")
    _floors.settle_receipt(path)
    assert "constraints" not in tomllib.loads(path.read_text())["tool"]


def test_a_receipt_with_nothing_to_change_is_not_written(tmp_path, here):
    path = tmp_path / "uv-receipt.toml"
    for text in (RECEIPT % OWN, "not toml ="):
        path.write_text(text, encoding="utf-8")
        _floors.settle_receipt(path)
        assert path.read_text() == text
    _floors.settle_receipt(tmp_path / "none.toml")


def test_a_call_replaces_the_floors_the_receipt_holds(tmp_path):
    receipt = tomllib.loads(RECEIPT % f"{FLOOR}, {OWN}")
    argv, _, _ = install.tool_command(receipt, tmp_path, [], "uv", tmp_path,
                                      have={"moxi-comms": "0.3.6"})
    path = argv[argv.index("--constraints") + 1]
    lines = Path(path).read_text().splitlines()
    assert lines[0] == "websockets<14"
    assert [line for line in lines if line.startswith("moxi-comms>")] == [
        "moxi-comms>=0.3.6,!=0.0.0"]


def test_the_persons_constraints_variable_still_counts(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_CONSTRAINT", "/w/a.txt /w/b.txt")
    receipt = {"tool": {"requirements": [{"name": "moxi"}]}}
    argv, _, _ = install.tool_command(receipt, tmp_path, [], "uv", tmp_path, have={})
    given = [argv[i + 1] for i, word in enumerate(argv) if word == "--constraints"]
    assert given == ["/w/a.txt", "/w/b.txt", str(tmp_path / "constraints.txt")]


def test_pip_and_uv_pip_take_the_constraints(monkeypatch):
    reqs = [Req("moxi-comms", ["cache"])]
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert install._plain_command(reqs, constraints=Path("c.txt")) == [
        sys.executable, "-P", "-m", "pip", "install", "--constraint", "c.txt",
        "moxi-comms[cache]"]
    monkeypatch.setattr("shutil.which", lambda name: "/fake/uv")
    assert install._plain_command(reqs, constraints=Path("c.txt")) == [
        "/fake/uv", "pip", "install", "--python", sys.executable, "--constraints", "c.txt",
        "moxi-comms[cache]"]


# -- a failed call asked again ---------------------------------------------------------------

def test_the_dry_run_asks_what_the_call_asked():
    argv = ["uv", "tool", "install", "moxi", "--with", "moxi-comms[cache]",
            "--with-editable", "/src/x", "--constraints", "c.txt", "--python", "3.13",
            "--find-links", "file:///w"]
    assert install._dry_run(argv, "/env/python") == [
        "uv", "pip", "install", "--dry-run", "--python", "/env/python", "moxi",
        "moxi-comms[cache]", "--editable", "/src/x", "--constraints", "c.txt",
        "--find-links", "file:///w"]
    assert install._dry_run([sys.executable, "-P", "-m", "pip", "install", "x"], "p") is None


@pytest.mark.parametrize("solved, again, none_fits", [(True, True, False),
                                                      (False, False, True),
                                                      (None, False, False)])
def test_a_call_that_missed_its_env_is_run_again_with_its_python(
        tmp_path, monkeypatch, solved, again, none_fits):
    prefix = tmp_path / "moxi"
    prefix.mkdir()
    (prefix / "uv-receipt.toml").write_text(RECEIPT % FLOOR, encoding="utf-8")
    runs = []

    def run(argv, env=None, cwd=None):
        runs.append(argv)
        return 0 if len(runs) > 1 else 1
    monkeypatch.setattr(install, "run", run)
    monkeypatch.setattr(install, "_solvable", lambda argv, python, cwd=None: solved)
    env = install.InstallEnv(install.TOOL, prefix, "/env/python", {"tool": {}})
    code = install.run_resolving(["uv", "tool", "install", "moxi", "--no-index"], env)
    assert code == (0 if again else 1, none_fits)
    assert len(runs) == (2 if again else 1)
    if again:
        assert runs[1][:4] == ["uv", "tool", "install", "--python"]
        assert runs[1][5:] == ["moxi", "--no-index"]
        assert "python" not in tomllib.loads(
            (prefix / "uv-receipt.toml").read_text())["tool"]


# -- the real uv -----------------------------------------------------------------------------

def fill(index: Path, wheels, *, newer: bool = False) -> None:
    """The index before the release that brings cache 0.1.9, or, with `newer`, that
    release's wheels."""
    def comms(version, **extras):
        wheels.module(index, "comms", version=version,
                      requires=("moxi>=0.1", "moxi-turns>=0.2"),
                      extras=extras, optional={name: f"The {name} part." for name in extras},
                      cli="moxi_comms.cli:main", files={"moxi_comms/cli.py": COMMS_CLI})

    if newer:
        comms("0.3.6", cache=["moxi-cache>=0.1.9"], codex=["websockets>=13"])
        wheels.module(index, "cache", version="0.1.9", requires=("moxi>=0.1",))
        return
    for name in ("turns", "comms", "cache", "memory", "usage"):
        wheels.build(index, f"moxi-{name}", "0.0.0", {f"moxi_{name}/__init__.py": ""})
    wheels.build(index, "websockets", "15.0", {"websockets/__init__.py": ""})
    wheels.module(index, "turns", version="0.2.13", requires=("moxi>=0.1",))
    wheels.module(index, "turns", version="0.2.14", requires=("moxi>=0.1",))
    wheels.module(index, "cache", version="0.1.8", requires=("moxi>=0.1",))
    wheels.module(index, "notes", version="0.1.0", requires=("moxi>=0.1",))
    comms("0.3.4", cache=["moxi-cache>=0.1.9"], codex=["websockets>=13"])
    comms("0.3.5", cache=["moxi-cache>=0.1.9"], codex=["websockets>=13"],
          memory=["moxi-memory>=0.2"])


class Env:
    """An environment with the core, comms 0.3.5 and turns 0.2.14, made by the real uv."""

    def __init__(self, tmp_path, env, wheels):
        self.index = tmp_path / "index"
        self.wheels = wheels
        self.vars = env
        wheels.core(self.index, "0.1.17")
        fill(self.index, wheels)

    def uv(self, *args: str) -> str:
        done = subprocess.run(["uv", *args], env=self.vars, capture_output=True, text=True,
                              timeout=120)
        assert done.returncode == 0, done.stderr
        return done.stdout + done.stderr

    def moxi(self, *args: str, code: int = 0) -> tuple[str, str]:
        done = subprocess.run([str(self.command), *args], env=self.vars, text=True,
                              capture_output=True, timeout=300, stdin=subprocess.DEVNULL)
        assert done.returncode == code, done.stdout + done.stderr
        assert "Traceback" not in done.stdout + done.stderr
        return done.stdout, done.stderr

    def modules(self) -> dict[str, str]:
        found = json.loads(self.moxi("modules", "--json")[0])["modules"]
        return {item["name"]: item["version"] for item in found}

    def remove(self, pattern: str) -> None:
        """Take a wheel off the index, and out of uv's reach."""
        import shutil

        for wheel in self.index.glob(pattern):
            wheel.unlink()
        shutil.rmtree(self.vars["UV_CACHE_DIR"], ignore_errors=True)


class Tool(Env):
    def __init__(self, tmp_path, env, wheels):
        super().__init__(tmp_path, env, wheels)
        self.command = Path(env["UV_TOOL_BIN_DIR"]) / "moxi"
        self.receipt_path = Path(env["UV_TOOL_DIR"]) / "moxi" / "uv-receipt.toml"
        self.make("--with", "moxi-comms")

    def make(self, *words: str) -> None:
        self.uv("tool", "install", "moxi", *words, "--no-index",
                "--find-links", str(self.index))

    def receipt(self) -> dict:
        return tomllib.loads(self.receipt_path.read_text(encoding="utf-8"))["tool"]

    def floors(self) -> dict[str, str]:
        """The receipt's constraints, each name once."""
        held = self.receipt().get("constraints", [])
        found = {entry["name"]: entry["specifier"] for entry in held}
        assert len(found) == len(held)
        return found

    def state(self) -> tuple:
        return self.modules(), self.receipt_path.read_bytes()


@pytest.fixture
def tool(tmp_path, offline_uv_env, wheels):
    return Tool(tmp_path, offline_uv_env, wheels)


CANT = ("moxi install: comms' {} can't be installed beside comms 0.3.5 yet: no "
        "released version fits. Nothing was changed.\n")


@pytest.mark.parametrize("argv, extras", [
    (("comms", "--with", "cache"), "extra cache"),
    (("comms", "--with", "memory"), "extra memory"),
    # codex fits, so it isn't named, and it doesn't go in alone.
    (("comms", "--all"), "extras cache and memory"),
    (("cache",), "extra cache"),
    (("memory",), "extra memory")],
    ids=["with cache", "with memory", "all", "install cache", "install memory"])
def test_an_extra_that_cant_be_had_changes_nothing(tool, argv, extras):
    before = tool.state()
    assert before[0] == {"comms": "0.3.5", "turns": "0.2.14"}
    _, err = tool.moxi("install", *argv, code=1)
    assert "No solution found" in err           # uv's own lines, then the one sentence
    assert err.endswith("\n" + CANT.format(extras))
    assert err.count("moxi install:") == 1
    assert tool.state() == before
    assert tool.moxi("comms", "send", "x")[0].strip() == "moxi comms send x"


def test_a_first_install_keeps_the_module_whose_extra_cant_be_had(tool):
    tool.make()
    assert tool.modules() == {}
    out, err = tool.moxi("install", "comms", "--with", "cache", code=1)
    assert ("comms' extra cache can't be installed beside comms 0.3.5 yet: no released "
            "version fits. comms 0.3.5 stays installed.\n") in err
    assert "Installed comms 0.3.5, with turns 0.2.14." in out
    assert tool.modules() == {"comms": "0.3.5", "turns": "0.2.14"}


def test_a_module_with_only_a_placeholder_is_not_brought_in(tool):
    before = tool.state()
    _, err = tool.moxi("install", "usage", code=1)
    assert err.endswith("usage can't be installed beside moxi 0.1.17, comms 0.3.5 and turns "
                        "0.2.14 yet: no released version fits. Nothing was changed.\n")
    assert tool.state() == before


HELD = {"moxi": "!=0.0.0,>=0.1.17", "moxi-comms": "!=0.0.0,>=0.3.5",
        "moxi-turns": "!=0.0.0,>=0.2.14"}


def test_what_fits_goes_in_and_the_receipt_holds_each_module_once(tool):
    tool.moxi("install", "comms", "--with", "codex")
    assert tool.floors() == HELD
    tool.moxi("install", "notes")
    assert tool.floors() == {**HELD, "moxi-notes": "!=0.0.0,>=0.1.0"}
    assert [(r["name"], r.get("extras"), r.get("specifier"))
            for r in tool.receipt()["requirements"]] == [
        ("moxi", None, None), ("moxi-comms", ["codex"], None), ("moxi-notes", None, None)]
    assert tool.modules() == {"comms": "0.3.5", "notes": "0.1.0", "turns": "0.2.14"}


def test_uv_tool_upgrade_raises_the_modules_and_keeps_their_floors(tool, wheels):
    tool.moxi("install", "comms", "--with", "codex")
    fill(tool.index, wheels, newer=True)
    wheels.module(tool.index, "turns", version="0.2.15", requires=("moxi>=0.1",))
    tool.uv("tool", "upgrade", "moxi")
    assert tool.modules() == {"comms": "0.3.6", "turns": "0.2.15"}
    assert tool.floors() == HELD
    # The next install holds what the upgrade brought, and the extra goes in.
    tool.moxi("install", "comms", "--with", "cache")
    assert tool.modules() == {"cache": "0.1.9", "comms": "0.3.6", "turns": "0.2.15"}
    assert tool.floors() == {
        "moxi": "!=0.0.0,>=0.1.17", "moxi-comms": "!=0.0.0,>=0.3.6",
        "moxi-turns": "!=0.0.0,>=0.2.15", "moxi-cache": "!=0.0.0,>=0.1.9"}


def test_uv_tool_upgrade_takes_no_core_an_installed_module_doesnt_take(tool, wheels):
    wheels.module(tool.index, "notes", version="0.2.0", requires=("moxi>=0.1,<0.2",))
    wheels.build(tool.index, "moxi-notes", "0.0.0", {"moxi_notes/__init__.py": ""})
    tool.moxi("install", "notes")
    wheels.core(tool.index, "0.2.0")
    tool.uv("tool", "upgrade", "moxi")
    assert tool.modules()["notes"] == "0.2.0"
    assert "0.1.17" in tool.uv("tool", "list")
    # A release that takes the new core frees both.
    wheels.module(tool.index, "notes", version="0.3.0", requires=("moxi>=0.2",))
    tool.uv("tool", "upgrade", "moxi")
    assert tool.modules()["notes"] == "0.3.0"
    assert "0.2.0" in tool.uv("tool", "list")


def test_uv_tool_upgrade_goes_on_beside_a_version_the_index_lost(tool, wheels):
    tool.moxi("install", "notes")
    tool.remove("moxi_comms-0.3.5-*")
    wheels.module(tool.index, "notes", version="0.2.0", requires=("moxi>=0.1",))
    tool.uv("tool", "upgrade", "moxi")
    assert tool.modules() == {"comms": "0.3.5", "notes": "0.2.0", "turns": "0.2.14"}


def test_an_extra_takes_its_module_up_to_the_release_that_has_it(tool, wheels):
    wheels.module(tool.index, "usage", version="0.2.0", requires=("moxi-comms>=0.3.6",))
    fill(tool.index, wheels, newer=True)
    tool.moxi("install", "usage")
    assert tool.modules()["comms"] == "0.3.6"


def test_an_uninstall_needs_no_installed_version_on_the_index(tool):
    tool.moxi("install", "notes")
    tool.remove("moxi_comms-0.3.5-*")
    tool.remove("moxi_turns-0.2.14-*")
    tool.remove("moxi-0.1.17-*")
    tool.moxi("uninstall", "notes")
    assert tool.modules() == {"comms": "0.3.5", "turns": "0.2.14"}
    assert tool.floors() == HELD
    # turns came in with comms, stays without it, and stays where it is.
    tool.moxi("uninstall", "comms")
    assert tool.modules() == {"turns": "0.2.14"}


def test_a_source_the_person_names_may_be_older(tool, tmp_path):
    old = next(tool.index.glob("moxi_comms-0.3.4-*"))
    tool.moxi("install", "comms", "--with", "codex", "--from", f"moxi-comms @ {old.as_uri()}")
    assert tool.modules() == {"comms": "0.3.4", "turns": "0.2.14"}
    # The receipt names that file from then on, and a later install leaves it so.
    tool.moxi("install", "notes")
    assert tool.modules()["comms"] == "0.3.4"
    assert "path" in tool.receipt()["requirements"][1]


def test_the_persons_pins_and_constraints_stay_as_they_are(tool, tmp_path):
    own = tmp_path / "own.txt"
    own.write_text("websockets<16\n", encoding="utf-8")
    tool.make("--with", "moxi-comms==0.3.4", "--constraints", str(own))
    tool.moxi("install", "comms", "--with", "codex")
    assert tool.modules()["comms"] == "0.3.4"
    receipt = tool.receipt()
    assert receipt["requirements"][1]["specifier"] == "==0.3.4"
    assert receipt["constraints"][0] == {"name": "websockets", "specifier": "<16"}
    assert tool.floors() == {**HELD, "websockets": "<16",
                             "moxi-comms": "!=0.0.0,>=0.3.4"}


def test_a_dev_version_stays(tool, wheels):
    wheels.module(tool.index, "comms", version="0.4.0.dev1", requires=("moxi-turns>=0.2",),
                  extras={"cache": ["moxi-cache>=0.1.9"], "codex": ["websockets>=13"]},
                  optional={"cache": "The cache part.", "codex": "The codex part."})
    tool.make("--with", "moxi-comms==0.4.0.dev1")
    tool.make("--with", "moxi-comms")
    assert tool.modules()["comms"] == "0.4.0.dev1"
    tool.moxi("install", "comms", "--with", "codex")
    tool.moxi("install", "comms", "--with", "cache", code=1)
    assert tool.modules() == {"comms": "0.4.0.dev1", "turns": "0.2.14"}


def test_a_plain_env_is_held_too(tmp_path, offline_uv_env, wheels):
    offline_uv_env.update(UV_NO_INDEX="1", UV_FIND_LINKS=str(tmp_path / "index"))
    plain = Env(tmp_path, offline_uv_env, wheels)
    venv = tmp_path / "venv"
    plain.command = venv / SCRIPTS / "moxi"
    plain.uv("venv", str(venv))
    python = venv / SCRIPTS / ("python.exe" if sys.platform == "win32" else "python")
    plain.uv("pip", "install", "--python", str(python), "moxi", "moxi-comms")
    for argv, extras in ((("cache",), "extra cache"), (("memory",), "extra memory"),
                         (("comms", "--all"), "extras cache and memory")):
        _, err = plain.moxi("install", *argv, code=1)
        assert err.endswith("\n" + CANT.format(extras))
        assert plain.modules() == {"comms": "0.3.5", "turns": "0.2.14"}
    plain.moxi("install", "comms", "--with", "codex")
    plain.moxi("uninstall", "comms")
    assert plain.modules() == {"turns": "0.2.14"}
