"""Dependents: other environments holding Moxi packages, compared with this install and
probed with their own readers."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import pytest

import moxi.dependents as dependents
from moxi import paths, strays

ALIGN_GW = ("Match the Moxi packages in the gw environment to this installation, "
            "then restart what runs from that environment")
EDIT_GW = "Find the gw registration in the Moxi settings, then correct or remove it"

SITE = (Path("Lib") / "site-packages" if sys.platform == "win32"
        else Path("lib") / f"python{sys.version_info.major}.{sys.version_info.minor}"
        / "site-packages")


def sha(data: bytes) -> str:
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(
        b"=").decode()


class Env:
    """A fake environment at `root`: a site directory and an interpreter file."""

    def __init__(self, root: Path):
        self.root = root
        self.site = root / SITE
        self.site.mkdir(parents=True, exist_ok=True)
        python = Path(dependents.python_of(str(root)))
        python.parent.mkdir(parents=True, exist_ok=True)
        python.write_text("")

    def dist(self, name: str, version: str, files: dict[str, bytes] | None = None, *,
             record: bool = True, module: bool = True, extra: tuple[str, ...] = (),
             editable_src: Path | None = None) -> Path:
        """`name`'s dist-info (`moxi` or `moxi-<m>`), its `files` written into the site
        directory and listed in `RECORD` with `extra` lines; editable when
        `editable_src` (the project folder) is given."""
        norm = name.replace("-", "_")
        info = self.site / f"{norm}-{version}.dist-info"
        info.mkdir(parents=True)
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\n"
                                       f"Version: {version}\n")
        if module and name != "moxi":
            module_name = name.removeprefix("moxi-")
            (info / "entry_points.txt").write_text(
                f"[moxi.modules]\n{module_name} = {norm}.module\n")
        files = dict(files or {})
        if editable_src is not None:
            pth = f"_{norm}.pth"
            files[pth] = (str(editable_src / "src") + "\n").encode()
            (info / "direct_url.json").write_text(json.dumps(
                {"url": editable_src.as_uri(), "dir_info": {"editable": True}}))
        lines = []
        for rel, data in files.items():
            path = self.site / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            lines.append(f"{rel},{sha(data)},{len(data)}")
        lines += [f"{info.name}/METADATA,{sha(b'x')},1", f"{info.name}/RECORD,,", *extra]
        if record:
            (info / "RECORD").write_text("\n".join(lines) + "\n")
        return info

    def here(self):
        """A lookup of this environment's distributions, for `here=`."""
        def lookup(name: str):
            norm = name.replace("-", "_")
            for info in self.site.glob(f"{norm}-*.dist-info"):
                return metadata.PathDistribution(info)
            return None
        return lookup


@pytest.fixture
def there(tmp_path):
    return Env(tmp_path / "there")


@pytest.fixture
def here(tmp_path):
    return Env(tmp_path / "here")


CODE = {"moxi_comms/__init__.py": b"", "moxi_comms/config.py": b"KEYS = ['archive']\n"}


def compared(there, here, name="moxi-comms"):
    info = next(there.site.glob(f"{name.replace('-', '_')}-*.dist-info"))
    return dependents.compare(name, str(info), here.here())


# -- the setting's rows ------------------------------------------------------------------------

def test_a_valid_row_is_read_with_its_env_expanded():
    found, lines = dependents.parse([{"name": "gateway", "env": "~/gw/.venv",
                                      "sync": "make sync"}])
    assert lines == []
    [dep] = found
    assert (dep.name, dep.env, dep.sync) == ("gateway", "~/gw/.venv", "make sync")
    assert Path(dep.root) == paths.home() / "gw" / ".venv"


@pytest.mark.parametrize("registration, fault, problem", [
    ({"env": "/x"}, "its name is missing", "A Python environment registration has no name"),
    ({"name": "Gateway", "env": "/x"}, "its name is not a lower-case word",
     "A Python environment registration has an invalid name"),
    ({"name": "gw", "env": "rel/.venv"}, "its env rel/.venv is not an absolute folder",
     "The gw registration needs an absolute path to its Python environment"),
    ({"name": "gw"}, "its env is missing",
     "The gw registration is missing its Python environment path"),
    ({"name": "gw", "env": 3}, "its env is not a folder's path",
     "The gw registration has an invalid Python environment path"),
    ({"name": "gw", "env": "/x", "sync": ["make"]}, "its sync is not a string",
     "The gw registration has an invalid command to sync its Moxi packages"),
    ("gw", "it is not a table", "A Python environment registration has the wrong format"),
])
def test_a_bad_registration_is_skipped_with_its_own_warning(registration, fault, problem,
                                                           monkeypatch):
    absolute = os.path.abspath("/x")
    if isinstance(registration, dict) and registration.get("env") == "/x":
        registration = {**registration, "env": absolute}
    found, lines = dependents.parse([registration])
    assert found == []
    [line] = lines
    assert line.startswith("dependents row 1") and fault in line
    monkeypatch.setattr(dependents, "_settings", lambda env: {"dependents": [registration]})
    [row] = dependents.rows()
    assert (row.state, row.detail, row.problem, row.fix_command) == (
        "warn", line, problem, "moxi config moxi")


def test_a_repeated_name_skips_the_later_row(monkeypatch):
    absolute = os.path.abspath("/x")
    registrations = [{"name": "gw", "env": absolute}, {"name": "gw", "env": absolute + "y"}]
    found, lines = dependents.parse(registrations)
    assert [dep.name for dep in found] == ["gw"]
    assert lines == ["dependents row 2 (gw) is skipped: its name gw is an earlier row's"]
    monkeypatch.setattr(dependents, "_settings", lambda env: {"dependents": registrations})
    row = dependents.rows()[0]
    assert (row.state, row.detail, row.problem, row.fix_command) == (
        "warn", lines[0], "More than one Python environment registration uses the name gw",
        "moxi config moxi")


def test_a_row_naming_this_install_is_skipped(monkeypatch):
    registrations = [{"name": "self", "env": sys.prefix}]
    found, lines = dependents.parse(registrations)
    assert found == []
    assert lines == [f"dependents row 1 (self) is skipped: its env {sys.prefix} is this "
                     "install"]
    monkeypatch.setattr(dependents, "_settings", lambda env: {"dependents": registrations})
    [row] = dependents.rows()
    assert (row.state, row.detail, row.problem, row.fix_command) == (
        "warn", lines[0], "The self registration points to this Moxi installation",
        "moxi config moxi")


def test_the_doctor_rows_skip_a_bad_row_with_a_warn(monkeypatch):
    monkeypatch.setattr(dependents, "_settings",
                        lambda env: {"dependents": [{"name": "gw", "env": "rel"}]})
    [row] = dependents.rows()
    assert (row.module, row.name, row.state) == ("moxi", "dependents", "warn")
    assert row.problem == "The gw registration needs an absolute path to its Python environment"
    assert row.fix_words == (
        "Find the invalid registration in the Moxi settings, then correct or remove it")
    assert row.fix_command == "moxi config moxi"


def test_no_rows_no_doctor_rows():
    assert dependents.rows() == []


def test_the_rows_come_from_the_core_config_file():
    path = paths.core().config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    target = os.path.abspath("/nowhere/venv")
    path.write_text(f'[[dependents]]\nname = "gw"\nenv = {json.dumps(target)}\n')
    assert dependents.roots() == [target]
    [row] = dependents.rows()
    assert (row.name, row.state) == ("dependent gw", "warn")
    assert row.detail == f"{target} is not a Python environment"
    assert row.problem == "The folder registered for gw is not a Python environment"
    assert row.fix_words == EDIT_GW
    assert row.fix_command == "moxi config moxi"


def test_an_unreadable_core_config_gives_no_roots_and_a_warn():
    path = paths.core().config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("bogus_key = 1\n")
    assert dependents.roots() == []
    [row] = dependents.rows()
    assert (row.name, row.state) == ("dependents", "warn")
    assert row.problem == "Moxi could not read its settings to check the registered Python environments"
    assert row.fix_words == "Check the Moxi settings and correct the reported error"
    assert row.fix_command == "moxi config moxi check"


# -- the code compared --------------------------------------------------------------------------

def test_the_same_version_and_record_is_the_same_code(there, here):
    there.dist("moxi-comms", "0.3.2", CODE)
    here.dist("moxi-comms", "0.3.2", CODE)
    found = compared(there, here)
    assert found.kind == "same" and found.matches
    assert found.words() == "comms 0.3.2"


def test_one_changed_hash_is_other_code(there, here):
    there.dist("moxi-comms", "0.3.2", CODE)
    here.dist("moxi-comms", "0.3.2", {**CODE, "moxi_comms/config.py": b"KEYS = []\n"})
    found = compared(there, here)
    assert found.kind == "code" and not found.matches
    assert found.words() == "comms 0.3.2, other code than here"


def test_two_empty_files_are_not_one_moved_file(there, here):
    there.dist("moxi-comms", "0.3.2", {"moxi_comms/a.py": b"", "moxi_comms/b.py": b""})
    here.dist("moxi-comms", "0.3.2", {"moxi_comms/a.py": b"", "moxi_comms/c.py": b""})
    assert compared(there, here).kind == "code"


def test_different_versions_differ(there, here):
    there.dist("moxi-comms", "0.3.0", CODE)
    here.dist("moxi-comms", "0.3.2", CODE)
    found = compared(there, here)
    assert found.kind == "version"
    assert found.words() == "comms 0.3.0 (here 0.3.2)"


def test_a_missing_record_compares_versions_only(there, here):
    there.dist("moxi-comms", "0.3.2", CODE, record=False)
    here.dist("moxi-comms", "0.3.2", {"moxi_comms/other.py": b"x"})
    found = compared(there, here)
    assert found.kind == "same-version" and found.matches
    assert "no RECORD" in found.words()


def test_a_distribution_not_installed_here_is_named(there, here):
    there.dist("moxi-voice", "0.1.0", {"moxi_voice/__init__.py": b""})
    found = compared(there, here, "moxi-voice")
    assert found.kind == "not-here" and not found.matches
    assert found.words() == "voice 0.1.0: not installed here"


def test_scripts_bytecode_and_dist_info_entries_are_left_out(there, here):
    there.dist("moxi-comms", "0.3.2", CODE, extra=(
        "../../../bin/moxi-comms,sha256=there,10",
        "moxi_comms/__pycache__/config.cpython-312.pyc,sha256=a,1",
        "moxi_comms/old.pyc,sha256=b,1",
        "moxi_comms-0.3.2.dist-info/INSTALLER,sha256=c,1"))
    here.dist("moxi-comms", "0.3.2", CODE, extra=("../../../bin/moxi-comms,sha256=here,10",))
    assert compared(there, here).kind == "same"


def editable_project(root: Path, files: dict[str, bytes]) -> Path:
    for rel, data in files.items():
        path = root / "src" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root


def test_an_editable_dependent_compares_its_source_tree(tmp_path, there, here):
    project = editable_project(tmp_path / "comms-src", CODE)
    there.dist("moxi-comms", "0.3.2", editable_src=project)
    here.dist("moxi-comms", "0.3.2", CODE)
    found = compared(there, here)
    assert found.kind == "same"
    assert found.words() == "comms 0.3.2, editable there"


def test_an_editable_copy_whose_code_moved_reads_as_other_code(tmp_path, there, here):
    project = editable_project(tmp_path / "comms-src", CODE)
    there.dist("moxi-comms", "0.3.2", editable_src=project)
    here.dist("moxi-comms", "0.3.2", CODE)
    # The editable copy's RECORD doesn't change when its code does.
    (project / "src" / "moxi_comms" / "config.py").write_bytes(b"KEYS = []\n")
    found = compared(there, here)
    assert found.kind == "code"
    assert found.words() == "comms 0.3.2, other code than here, editable there"


def test_an_editable_install_here_compares_its_source_tree(tmp_path, there, here):
    project = editable_project(tmp_path / "comms-src",
                               {**CODE, "moxi_comms/__pycache__/x.cpython-312.pyc": b"z"})
    there.dist("moxi-comms", "0.3.2", CODE)
    here.dist("moxi-comms", "0.3.2", editable_src=project)
    assert compared(there, here).kind == "same"
    (project / "src" / "moxi_comms" / "new.py").write_bytes(b"")
    assert compared(there, here).kind == "code"


def test_one_editable_tree_on_both_sides_is_the_same_code(tmp_path, there, here):
    project = editable_project(tmp_path / "comms-src", CODE)
    there.dist("moxi-comms", "0.3.2", editable_src=project)
    here.dist("moxi-comms", "0.3.2", editable_src=project)
    found = compared(there, here)
    assert found.kind == "same" and found.editable == "on both sides"


def test_an_editable_copy_whose_tree_is_gone_is_not_the_same(tmp_path, there, here):
    there.dist("moxi-comms", "0.3.2", editable_src=tmp_path / "gone")
    here.dist("moxi-comms", "0.3.2", CODE)
    found = compared(there, here)
    assert found.kind == "unread" and not found.matches


# -- the probe ------------------------------------------------------------------------------

PATH = os.path.abspath("/cfg/comms/config.toml")


def answer(code: int, err: str = ""):
    seen = []

    def runner(argv, timeout_s):
        seen.append((argv, timeout_s))
        return code, err

    runner.seen = seen
    return runner


def raises(exc):
    def runner(argv, timeout_s):
        raise exc
    return runner


def test_a_probe_runs_the_readers_check_in_process():
    runner = answer(0, f"ok: {PATH}\n")
    found = dependents.probe("/env/bin/python", "comms", PATH, runner)
    assert found.kind == "clean"
    [(argv, timeout_s)] = runner.seen
    assert argv == ["/env/bin/python", "-I", "-c", dependents.PROBE_CODE, "comms"]
    assert timeout_s == dependents.PROBE_TIMEOUT_S


def test_a_warning_line_is_a_key_left_out():
    found = dependents.probe("p", "comms", PATH, answer(
        0, f"warning: {PATH}: policy.old is retired and left out: gone\nok: {PATH}\n"))
    assert (found.kind, found.words) == ("left-out", "its comms leaves out policy.old")


def test_a_refusal_naming_the_config_file_is_refused():
    line = (f"moxi: {PATH}: key 'archive': is not a setting of this module; fix: remove "
            "it")
    found = dependents.probe("p", "comms", PATH, answer(1, line + "\n"))
    assert found.kind == "refused"
    assert found.words == f"its comms refuses: {line.removeprefix('moxi: ')}"


def test_a_long_refusal_is_cut():
    found = dependents.probe("p", "comms", PATH, answer(1, f"moxi: {PATH}: " + "x" * 500))
    assert found.kind == "refused"
    assert len(found.words.removeprefix("its comms refuses: ")) == dependents.REFUSAL_CHARS


def test_exit_1_with_a_traceback_could_not_run():
    found = dependents.probe("p", "comms", PATH, answer(
        1, "Traceback (most recent call last):\nImportError: no moxi\n"))
    assert found.kind == "could-not-run"
    assert found.words == "its check of comms could not run (exit 1: ImportError: no moxi)"


def test_exit_2_does_not_load_there():
    found = dependents.probe("p", "comms", PATH, answer(
        2, "moxi: comms announces 9, newer than this moxi\n"))
    assert (found.kind, found.words) == (
        "no-load", "its comms doesn't load there: moxi: comms announces 9, newer than this "
        "moxi")


def test_a_timeout_could_not_run():
    found = dependents.probe("p", "comms", PATH, raises(subprocess.TimeoutExpired("p", 10)))
    assert found.kind == "could-not-run" and "no answer in 10 s" in found.words


def test_a_missing_interpreter_could_not_run():
    found = dependents.probe("p", "comms", PATH, raises(
        FileNotFoundError(2, "No such file or directory")))
    assert found.words == "its check of comms could not run (No such file or directory)"


# -- one row ----------------------------------------------------------------------------------

def dep(env: Env, sync: str | None = None) -> dependents.Dependent:
    return dependents.Dependent("gw", "~/gw/.venv", str(env.root), sync)


def files_of(module: str) -> str:
    return os.path.abspath(f"/cfg/{module}/config.toml")


def row_of(there, here, runner=None, sync=None):
    return dependents.check(dep(there, sync), runner=runner or answer(0),
                            here=here.here(), config_file=files_of)


def test_a_level_dependent_is_ok_and_starts_no_probe(there, here):
    for env in (there, here):
        env.dist("moxi", "0.1.14", {"moxi/__init__.py": b""})
        env.dist("moxi-comms", "0.3.2", CODE)
    runner = answer(1)
    row = row_of(there, here, runner)
    assert runner.seen == []
    assert (row.module, row.name, row.state, row.fix) == ("moxi", "dependent gw", "ok", None)
    assert row.detail == "gw (~/gw/.venv): moxi 0.1.14, comms 0.3.2, the same code as here"


def test_only_what_differs_is_probed(there, here):
    for env in (there, here):
        env.dist("moxi", "0.1.14", {"moxi/__init__.py": b""})
        env.dist("moxi-turns", "0.2.11", {"moxi_turns/__init__.py": b""})
    there.dist("moxi-comms", "0.3.0", CODE)
    here.dist("moxi-comms", "0.3.2", CODE)
    runner = answer(0)
    row = row_of(there, here, runner, sync="gw-sync")
    assert [argv[-1] for argv, _ in runner.seen] == ["comms"]
    assert row.state == "warn"
    assert row.detail == ("gw (~/gw/.venv): moxi 0.1.14, comms 0.3.0 (here 0.3.2), "
                          "turns 0.2.11")
    assert row.problem == "The gw environment has different Moxi code from this installation"
    assert row.fix == "gw-sync, then restart what runs from it"
    assert (row.fix_words, row.fix_command) == (None, None)


def test_a_refusal_fails_the_row_and_names_the_key(there, here):
    there.dist("moxi", "0.1.11", {"moxi/__init__.py": b""})
    here.dist("moxi", "0.1.14", {"moxi/__init__.py": b""})
    there.dist("moxi-comms", "0.3.0", CODE)
    here.dist("moxi-comms", "0.3.2", CODE)
    refusal = f"moxi: {files_of('comms')}: key 'archive': is not a setting of this module"

    def runner(argv, timeout_s):
        return (1, refusal) if argv[-1] == "comms" else (0, "")

    row = row_of(there, here, runner)
    assert row.state == "fail"
    assert row.detail.endswith(f"; its comms refuses: {refusal.removeprefix('moxi: ')}")
    assert row.problem == "The gw environment rejects the shared Moxi settings"
    assert row.fix == row.fix_words == ALIGN_GW
    assert row.fix_command is None


def test_fail_beats_warn_and_warn_beats_ok(there, here):
    there.dist("moxi-comms", "0.3.0", CODE)
    there.dist("moxi-turns", "0.2.0", {"moxi_turns/__init__.py": b""})
    here.dist("moxi-comms", "0.3.2", CODE)
    here.dist("moxi-turns", "0.2.11", {"moxi_turns/__init__.py": b""})

    def runner(argv, timeout_s):
        module = argv[-1]
        if module == "comms":
            return 1, f"moxi: {files_of('comms')}: key 'x': is not a setting"
        return 2, "moxi: turns doesn't load"

    refused = row_of(there, here, runner)
    assert (refused.state, refused.problem, refused.fix_command) == (
        "fail", "The gw environment rejects the shared Moxi settings", None)
    missing = row_of(there, here, answer(2, "boom"))
    assert (missing.state, missing.problem, missing.fix_command) == (
        "warn", "The gw environment could not load one of its Moxi modules", None)


def test_a_key_left_out_warns_even_when_the_code_matches_elsewhere(there, here):
    there.dist("moxi-comms", "0.3.0", CODE)
    here.dist("moxi-comms", "0.3.2", CODE)
    row = row_of(there, here, answer(
        0, f"warning: {files_of('comms')}: old is retired and left out: gone"))
    assert row.state == "warn" and row.detail.endswith("; its comms leaves out old")
    assert row.problem == "The gw environment skips a shared Moxi setting"
    assert row.fix_command is None


def test_the_doctor_explains_when_a_dependent_check_could_not_run(there, here):
    there.dist("moxi-comms", "0.3.0", CODE)
    here.dist("moxi-comms", "0.3.2", CODE)
    row = row_of(there, here, answer(1, "no config result"))
    assert row.state == "warn"
    assert row.problem == "Moxi could not check whether the gw environment can read its settings"
    assert row.fix_command is None


def test_the_doctor_explains_when_a_dependents_code_could_not_be_compared(tmp_path, there, here):
    there.dist("moxi-comms", "0.3.2", editable_src=tmp_path / "gone")
    here.dist("moxi-comms", "0.3.2", CODE)
    row = row_of(there, here)
    assert row.state == "warn"
    assert row.problem == "Moxi could not compare the installed code in the gw environment"
    assert row.fix_command is None


def test_a_module_only_the_dependent_has_is_probed(there, here):
    there.dist("moxi-comms", "0.3.2", CODE)
    here.dist("moxi-comms", "0.3.2", CODE)
    there.dist("moxi-voice", "0.1.0", {"moxi_voice/__init__.py": b""})
    runner = answer(0)
    row = row_of(there, here, runner)
    assert [argv[-1] for argv, _ in runner.seen] == ["voice"]
    assert row.state == "ok"
    assert row.detail == "gw (~/gw/.venv): comms 0.3.2, voice 0.1.0: not installed here"
    refusal = f"moxi: {files_of('voice')}: key 'y': is not a setting"
    row = row_of(there, here, answer(1, refusal))
    assert (row.state, row.problem, row.fix_command) == (
        "fail", "The gw environment rejects the shared Moxi settings", None)


def test_a_distribution_declaring_no_module_is_not_probed(there, here):
    there.dist("moxi-dev", "0.2.0", {"moxi_dev/__init__.py": b""}, module=False)
    runner = answer(1)
    row = row_of(there, here, runner)
    assert runner.seen == []
    assert row.state == "ok" and "dev 0.2.0: not installed here" in row.detail


def test_a_path_that_is_no_venv_warns(tmp_path, here):
    gone = dependents.Dependent("gw", "~/gone", str(tmp_path / "gone"))
    row = dependents.check(gone, runner=answer(0), here=here.here())
    assert (row.state, row.detail) == ("warn", "~/gone is not a Python environment")
    assert row.problem == "The folder registered for gw is not a Python environment"
    assert row.fix_words == EDIT_GW
    assert row.fix_command == "moxi config moxi"


def test_a_venv_without_its_interpreter_warns(there, here):
    Path(dependents.python_of(str(there.root))).unlink()
    row = row_of(there, here)
    assert row.state == "warn" and row.detail == "~/gw/.venv is not a Python environment"
    assert row.problem == "The folder registered for gw is not a Python environment"
    assert row.fix_command == "moxi config moxi"


def test_a_registered_venv_without_moxi_packages_warns(there, here):
    row = row_of(there, here)
    assert row.state == "warn"
    assert row.problem == "The gw environment has no Moxi packages installed"
    assert row.fix_words == EDIT_GW
    assert row.fix_command == "moxi config moxi"


# -- a real child -----------------------------------------------------------------------------

STAND_IN = '''
import os, sys, time

def main(argv):
    module = argv[1]
    if module == "slow":
        time.sleep(60)
    if module == "comms":
        print("moxi: " + os.environ["DEPENDENTS_TEST_PATH"] + ": key 'archive': is not a "
              "setting of this module", file=sys.stderr)
        return 1
    print("argv=%r stdin=%r" % (argv, sys.stdin.read()), file=sys.stderr)
    return 0
'''


@pytest.fixture
def child_env(tmp_path):
    """A real environment made from this interpreter, holding a stand-in `moxi.cli`."""
    import venv

    root = tmp_path / "child"
    venv.EnvBuilder(with_pip=False, symlinks=sys.platform != "win32").create(root)
    site = Path(strays._site_dirs(str(root))[0])
    (site / "moxi").mkdir()
    (site / "moxi" / "__init__.py").write_text("")
    (site / "moxi" / "cli.py").write_text(STAND_IN)
    return root


def test_a_real_probe_runs_main_in_the_other_venv(child_env, monkeypatch):
    python = dependents.python_of(str(child_env))
    code, err = dependents.run_probe([python, "-I", "-c", dependents.PROBE_CODE, "turns"],
                                     10.0)
    assert code == 0
    assert "argv=['config', 'turns', 'check'] stdin=''" in err
    monkeypatch.setenv("DEPENDENTS_TEST_PATH", PATH)
    found = dependents.probe(python, "comms", PATH)
    assert found.kind == "refused" and "key 'archive'" in found.words


def test_a_real_probe_that_overruns_is_ended(child_env, monkeypatch):
    monkeypatch.setattr(dependents, "PROBE_TIMEOUT_S", 1.0)
    found = dependents.probe(dependents.python_of(str(child_env)), "slow", PATH)
    assert found.kind == "could-not-run" and "no answer in 1 s" in found.words


# -- live-shaped: this checkout's moxi in a uv venv -------------------------------------------

def tree(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*")} if root.exists() else set()


def test_an_installed_copy_that_refuses_the_config_fails_the_row(tmp_path, offline_uv_env,
                                                                  wheels):
    wheels.core(tmp_path / "index", version="0.0.1")
    venv = tmp_path / "venv"
    python = dependents.python_of(str(venv))
    for args in (["venv", str(venv)],
                 ["pip", "install", "--python", python, "--no-index", "--find-links",
                  str(tmp_path / "index"), "moxi"]):
        done = subprocess.run(["uv", *args], env=offline_uv_env, capture_output=True,
                              text=True, timeout=120)
        assert done.returncode == 0, done.stderr
    config_file = paths.core().config_file()
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config_file.write_text("not_a_core_key = 1\n")
    moxi_home = Path(os.environ["MOXI_HOME"])
    before = tree(moxi_home)
    row = dependents.check(dependents.Dependent("gw", str(venv), str(venv)))
    assert row.state == "fail", row.detail
    assert "moxi 0.0.1 (here " in row.detail
    assert f"its moxi refuses: {config_file}: key 'not_a_core_key'" in row.detail
    assert row.problem == "The gw environment rejects the shared Moxi settings"
    assert row.fix_command is None
    assert tree(moxi_home) == before


# -- the doctor -------------------------------------------------------------------------------

def core_rows(*rows: dict) -> None:
    """The core config registers `rows`."""
    path = paths.core().config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join("[[dependents]]\n" + "".join(
        f"{k} = {json.dumps(v)}\n" for k, v in row.items()) for row in rows))


def doctor_rows(module: str = "moxi") -> list:
    from moxi.doctor import _run

    return [r for r in _run.run([module]) if r.name.split()[0] in ("dependent", "dependents")]


def test_the_doctor_shows_no_dependent_row_when_none_is_registered():
    assert doctor_rows() == []


def test_the_doctor_shows_one_row_per_valid_row_on_module_moxi(tmp_path):
    core_rows({"name": "gw", "env": str(tmp_path / "gw")},
              {"name": "voice", "env": str(tmp_path / "voice"), "sync": "make sync"},
              {"name": "bad", "env": "relative"})
    found = doctor_rows()
    assert [(r.module, r.name) for r in found] == [
        ("moxi", "dependents"), ("moxi", "dependent gw"), ("moxi", "dependent voice")]
    assert "dependents row 3 (bad) is skipped" in found[0].detail
    assert [r.problem for r in found] == [
        "The bad registration needs an absolute path to its Python environment",
        "The folder registered for gw is not a Python environment",
        "The folder registered for voice is not a Python environment"]
    assert [r.fix_command for r in found] == ["moxi config moxi"] * 3
    assert doctor_rows("comms") == []


@pytest.fixture
def drifted(tmp_path):
    """A real environment made from this interpreter whose `moxi` is this checkout's
    (so its probe runs the real `moxi.cli.main`) under a dist-info of another version."""
    import venv

    import moxi

    root = tmp_path / "drifted"
    venv.EnvBuilder(with_pip=False, symlinks=sys.platform != "win32").create(root)
    site = Path(strays._site_dirs(str(root))[0])
    own_sites = [p for p in sys.path if p.endswith("site-packages")]
    (site / "_this_checkout.pth").write_text(
        "\n".join([str(Path(moxi.__file__).parent.parent), *own_sites]) + "\n")
    info = site / "moxi-0.0.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: moxi\nVersion: 0.0.0\n")
    (info / "RECORD").write_text(f"{info.name}/METADATA,,\n")
    return root


def read_or_none(path: Path) -> bytes | None:
    return path.read_bytes() if path.exists() else None


def test_a_doctor_run_with_a_drifted_dependent_writes_no_strays_or_terminal_record(
        drifted, monkeypatch):
    core_rows({"name": "gw", "env": str(drifted)})
    strays.find()   # the doctor's own strays row caches its answer; that write is not ours
    watched = [strays.record_path(), paths.terminal_record()]
    before = [read_or_none(p) for p in watched]
    probed = []
    real = dependents.run_probe

    def runner(argv, timeout_s):
        probed.append(argv[-1])
        return real(argv, timeout_s)

    monkeypatch.setattr(dependents, "run_probe", runner)
    [row] = doctor_rows()
    assert probed == ["moxi"]
    assert (row.name, row.state) == ("dependent gw", "warn"), row.detail
    assert "moxi 0.0.0 (here " in row.detail and "could not run" not in row.detail
    assert row.problem == "The gw environment has different Moxi code from this installation"
    assert row.fix_command is None
    assert [read_or_none(p) for p in watched] == before
