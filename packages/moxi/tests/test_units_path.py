"""The units PATH take rule, the terminal record's cases, environment.d, plan and search_path."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import textwrap
import types
from pathlib import Path

import pytest

import moxi.modules
from moxi import files, paths, terminal, units
from moxi.units import _backend, _path, _systemd
from moxi.units._systemd import SystemdBackend, environment_line, unquote_env_line
from moxi.units._fence import Fence
from moxi_dev.testing import console_script

from fake_backend import FakeBackend, FakeSupervisor


@pytest.fixture
def dirs(monkeypatch):
    """The directories and virtual-environment scripts directories the take rule sees."""
    existing: set[str] = set()
    venv_scripts: set[str] = set()
    monkeypatch.setattr(_path, "_is_dir", existing.__contains__)
    monkeypatch.setattr(_path, "_is_venv_scripts", venv_scripts.__contains__)
    return existing, venv_scripts


def test_take_keeps_absolute_existing_folders_in_order(dirs):  # noqa: MX3 -- pinned test name
    existing, _ = dirs
    existing.update(("/a", "/b", "/c"))
    taken = _path.take("/b:/a:/c")
    assert taken.value == "/b:/a:/c" and taken.left_out == ()


def test_take_leaves_out_relative_entries(dirs):
    existing, _ = dirs
    existing.add("/a")
    taken = _path.take(":.:~/bin:bin:/a")
    assert taken.value == "/a"
    assert taken.left_out == (("", "relative"), (".", "relative"),
                              ("~/bin", "relative"), ("bin", "relative"))


def test_take_leaves_out_a_missing_folder(dirs):  # noqa: MX3 -- pinned test name
    taken = _path.take("/gone")
    assert taken.value is None and taken.left_out == (("/gone", "missing"),)


def test_take_keeps_the_first_of_a_repeat_and_lists_no_repeat(dirs):
    existing, _ = dirs
    existing.update(("/a", "/b"))
    taken = _path.take("/a:/b:/a:/gone:/gone")
    assert taken.value == "/a:/b" and taken.left_out == (("/gone", "missing"),)


def test_take_leaves_out_a_venvs_scripts_folder(dirs):  # noqa: MX3 -- pinned test name
    existing, venv_scripts = dirs
    existing.add("/p/.venv/bin")
    venv_scripts.add("/p/.venv/bin")
    taken = _path.take("/p/.venv/bin")
    assert taken.left_out == (("/p/.venv/bin", "a venv's"),)


@pytest.mark.parametrize("character", ["\x01", "\t", "\n", "\x7f", "\ufffe", "\uffff", "\udcff"])
def test_take_leaves_out_each_unwritable_character(dirs, character):
    existing, _ = dirs
    existing.add("/a")
    entry = f"/a{character}b"
    existing.add(entry)
    taken = _path.take(f"{entry}:/a")
    assert taken.value == "/a" and taken.left_out == ((entry, "unwritable"),)


def test_take_bounds_the_value_in_bytes(dirs):
    existing, _ = dirs
    exact = "/a" + "é" * 32_767
    over = "/aa" + "é" * 32_767
    fewer_characters = "/" + "é" * 32_768
    existing.update((exact, over, fewer_characters))
    assert len(exact.encode()) == 65_536 and _path.take(exact).value == exact
    refused = _path.take(over)
    assert refused.value is None and "65537 bytes" in refused.problem
    assert len(fewer_characters) < 65_536
    assert _path.take(fewer_characters).value is None


def test_take_with_nothing_taken_says_so(dirs):
    taken = _path.take("relative:/gone")
    assert taken.value is None
    assert taken.problem == "no folder on the terminal record's PATH can be taken"
    assert taken.case == "path"


def test_recorded_path_reads_each_case(dirs, monkeypatch):
    existing, _ = dirs
    existing.add("/a")
    path = paths.terminal_record()

    assert units.recorded_path() == units.TakenPath(
        None, (), "there is no terminal record", "record")
    files.atomic_write(path, b"garbage")
    assert units.recorded_path().problem == "there is no terminal record"
    terminal.write({})
    assert units.recorded_path().problem == "the terminal record holds no PATH"
    terminal.write({"PATH": ""})
    assert units.recorded_path().problem == "the terminal record's PATH is empty"
    terminal.write({"PATH": "/a"})
    assert units.recorded_path() == units.TakenPath("/a")

    files.atomic_write(path, '{"format": 99, "moxi": "9.9", "env": {}}')
    newer = units.recorded_path()
    assert newer.problem == f"the terminal record at {path} was written by a newer moxi (9.9)"
    assert newer.case == "record"

    error = PermissionError(13, "denied")
    monkeypatch.setattr(terminal, "read", lambda: terminal.Unreadable(path, error))
    unreadable = units.recorded_path()
    assert unreadable.problem == f"the terminal record at {path} can't be read ({error})"
    assert unreadable.case == "unreadable"

    def no_anchor():
        raise paths.NoAnchor("cause words", "step")

    monkeypatch.setattr(terminal, "read", no_anchor)
    assert units.recorded_path() == units.TakenPath(
        None, (), "there is no terminal record: cause words", "record")


@pytest.mark.skipif(os.name == "nt", reason="POSIX paths and virtual environments")
def test_take_on_real_folders(tmp_path):  # noqa: MX3 -- pinned test name
    real = tmp_path / "real"
    real.mkdir()
    scripts = tmp_path / "venv" / "bin"
    scripts.mkdir(parents=True)
    (tmp_path / "venv" / "pyvenv.cfg").write_text("")
    missing = tmp_path / "missing"
    taken = _path.take(":".join(map(str, (real, missing, scripts))))
    assert taken.value == str(real)
    assert taken.left_out == ((str(missing), "missing"), (str(scripts), "a venv's"))


def test_real_venv_scripts_parent_uses_the_normalized_spelling(tmp_path):
    scripts = tmp_path / "venv" / ("Scripts" if os.name == "nt" else "bin")
    scripts.mkdir(parents=True)
    (tmp_path / "venv" / "pyvenv.cfg").write_text("")
    spellings = (str(scripts), str(scripts) + os.sep,
                 os.path.join(str(scripts), "."))
    assert all(_path._is_venv_scripts(spelling) for spelling in spellings)


@pytest.mark.skipif(os.name == "nt", reason="the recorded PATH uses POSIX spelling")
def test_take_leaves_out_equivalent_real_venv_spellings(tmp_path):
    scripts = tmp_path / "venv" / "bin"
    scripts.mkdir(parents=True)
    (tmp_path / "venv" / "pyvenv.cfg").write_text("")
    for spelling in (str(scripts) + "/", str(scripts) + "/."):
        taken = _path.take(spelling)
        assert taken.left_out == ((spelling, "a venv's"),)


def systemd(tmp_path) -> SystemdBackend:
    return SystemdBackend(root=tmp_path / "unit", env_d_dir=tmp_path / "environment.d")


_ENV_D_CASES = {
    "apostrophe": ("FOO=don't\nPATH=/wanted\n",
                   {"FOO": "don't", "PATH": "/wanted"}),
    "interior-double": ('FOO=a"b\nPATH=/wanted\n',
                        {"FOO": 'a"b', "PATH": "/wanted"}),
    "end-double": ('PATH=/wanted"\n', {"PATH": '/wanted"'}),
    "eof-open-double": ('PATH="/wanted', {"PATH": "/wanted"}),
    "escaped-space": ("PATH=\\ \n", {"PATH": " "}),
    "quoted-multiline": ('FOO="hi\nPATH=/fake\nend"\n',
                         {"FOO": "hi\nPATH=/fake\nend"}),
    "continued-foo": ("FOO=hi\\\nPATH=/fake\n", {"FOO": "hiPATH=/fake"}),
    "empty-quoted": ('PATH=""\n', {}),
    "empty-plain": ("PATH=\n", {}),
    "empty-override": ('PATH=/one\nPATH=""\n', {"PATH": "/one"}),
    "empty-prefix": ('PATH=""/wanted\n', {"PATH": "/wanted"}),
    "open-single": ("PATH='\n", {"PATH": "\n"}),
    "quotes": ('A="/a b"\nB=\'/b c\'\nPATH="$A:$B"\n',
               {"A": "/a b", "B": "/b c", "PATH": "/a b:/b c"}),
    "escapes": ('A=a\\ b\\#c\\;d\\e\nB="a\\q\\$ROOT\\`\\"\\\\"\nPATH=$A:$B\n',
                {"A": "a b#c;de", "B": 'a\\q/inherited`"\\',
                 "PATH": 'a b#c;de:a\\q/inherited`"\\'}),
    "continuation": ('A=/a\\\n/b\nPATH="$A\\\n:/c"\n',
                     {"A": "/a/b", "PATH": "/a/b:/c"}),
    "leading-continuation": ("PATH=\\\n/wanted\n", {"PATH": "/wanted"}),
    "empty-continuation": ("PATH=\\\n\n", {}),
    "continued-spaces": ("PATH=\\\n  /wanted\n", {"PATH": "  /wanted"}),
    "comments": ("# comment\n ; comment\nA=/a # literal\nB=/b; literal\nPATH=$A:$B\n",
                 {"A": "/a # literal", "B": "/b; literal",
                  "PATH": "/a # literal:/b; literal"}),
    "comment-backslash": ("# comment\\\nPATH=/wanted\n", {"PATH": "/wanted"}),
    "defaults": (
        "A=$ROOT\nB=${ROOT}\nC=${MISSING:-/fallback}\nD=${ROOT:+/present}\n"
        "E=${EMPTY:-/empty}\nF=${EMPTY:+/nonempty}\nPATH=$A:$B:$C:$D:$E:$F\n",
        {"A": "/inherited", "B": "/inherited", "C": "/fallback",
         "D": "/present", "E": "", "F": "/nonempty",
         "PATH": "/inherited:/inherited:/fallback:/present::/nonempty"}),
    "nested-defaults": (
        "PATH=${MISSING:-${ROOT}/bin}:${ROOT:+${MISSING:-/other}}\n",
        {"PATH": "/inherited/bin:/other"}),
    "quoted-concat": ('A="/a"/b\nB=\'/b\'/c\nPATH=$A:$B\n',
                      {"A": "/a/b", "B": "/b/c", "PATH": "/a/b:/b/c"}),
    "eof-plain": ("PATH=/wanted", {"PATH": "/wanted"}),
    "eof-escape": ("PATH=/wanted\\", {"PATH": "/wanted"}),
    "crlf-continuation": ("PATH=/a\\\r\n/b\r\n", {"PATH": "/a"}),
    "lexical-order": (
        {"90-end.conf": "PATH=$PATH:/end\n",
         "2-middle.conf": "PATH=$PATH:/middle\n",
         "10-start.conf": "PATH=/start:$PATH\n"},
        {"PATH": "/start:/base:/middle:/end"}),
    "path-two-files": (
        {"20-last.conf": "PATH=$PATH:/two",
         "10-first.conf": "PATH=/one:$PATH\n"},
        {"PATH": "/one:/base:/two"}),
    "expanded-empty": ("PATH=$MISSING\n", {"PATH": ""}),
    "bad-name": ("A-B=bad\n1A=bad\nPATH=/wanted\n", {"PATH": "/wanted"}),
    "leading-foo-continuation": (
        "FOO=\\\ntext\nPATH=/wanted\n", {"FOO": "text", "PATH": "/wanted"}),
    "continuation-after-existing-path": (
        "PATH=/wanted\nFOO=\\\ntext\n", {"PATH": "/wanted", "FOO": "text"}),
    "quoted-path-prefix": ('PATH="/opt"/bin\n', {"PATH": "/opt/bin"}),
    "single-quoted-path-prefix": ("PATH='/opt'/bin\n", {"PATH": "/opt/bin"}),
    "quoted-prefix-expansion": (
        'ROOT="/opt"/tree\nPATH=$ROOT/bin\n',
        {"ROOT": "/opt/tree", "PATH": "/opt/tree/bin"}),
    "quoted-prefix-escape": ('PATH="/opt"\\/bin\n', {"PATH": "/opt/bin"}),
    "multiple-quotes": ('PATH="/opt" \'/tree\' /bin\n', {"PATH": "/opt/tree/bin"}),
    "space-trimming": ("  ROOT  =  /opt  \t\n  PATH = $ROOT/bin  \t\n",
                       {"ROOT": "/opt", "PATH": "/opt/bin"}),
    "quoted-tabs": ('PATH="/opt\t/bin"\n', {"PATH": "/opt\t/bin"}),
    "eof-single-quote": ("PATH='/wanted", {"PATH": "/wanted"}),
    "eof-double-escape": ('PATH="/wanted\\', {"PATH": "/wanted"}),
    "dollar-forms": (
        "A=$$ROOT\nB=$ROOT/suffix\nC=${ROOT}\nD=$MISSING\nE=$\n"
        "PATH=$A:$B:$C:$D:$E\n",
        {"A": "$ROOT", "B": "/inherited/suffix", "C": "/inherited",
         "D": "", "E": "$", "PATH": "$ROOT:/inherited/suffix:/inherited::$"}),
    "nul-at-start": ("\0PATH=/wanted\n", {}),
    "nul-in-middle": ("PATH=/wanted\0\n", {}),
    "nul-at-end": ("PATH=/wanted\n\0", {}),
    "nul-file-after-valid": (
        {"10-good.conf": "PATH=/good\n", "20-nul.conf": "PATH=/bad\0\n"},
        {"PATH": "/good"}),
}


_ENV_D_PARAMS = [
    pytest.param(
        files if isinstance(files, dict) else {"50-case.conf": files}, expected,
        id=case,
    )
    for case, (files, expected) in _ENV_D_CASES.items()
]


@pytest.mark.parametrize(("files", "expected"), _ENV_D_PARAMS)
def test_env_d_parser_matches_pinned_generator_outputs(tmp_path, files, expected):  # noqa: MX3 -- the name states what the table proves
    """The literals came from the installed systemd user environment generator.

    The capture rooted HOME and every XDG path in scratch, then masked lower-priority
    configuration with same-name links to /dev/null in the scratch environment.d.
    """
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    paths_by_name = {name: env_d_dir / name for name in files}
    for name, text in files.items():
        paths_by_name[name].write_bytes(text.encode("utf-8"))

    parsed = _systemd._parse_env_d(
        {paths_by_name[name]: text for name, text in files.items()},
        {"PATH": "/base", "ROOT": "/inherited", "EMPTY": ""})
    assert parsed == expected
    source = systemd(tmp_path).path_source()
    assert (source is not None) == ("PATH" in expected)


def _installed_env_generator() -> Path | None:
    return next((path for path in (
        Path("/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator"),
        Path("/lib/systemd/user-environment-generators/30-systemd-environment-d-generator"),
    ) if path.is_file()), None)


def _decode_generator_output(output: str) -> dict[str, str]:
    escapes = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r",
               "t": "\t", "v": "\v"}

    def unescape(found: re.Match[str]) -> str:
        token = found.group()[1:]
        if token.startswith("x"):
            return chr(int(token[1:], 16))
        if token.isdigit():
            return chr(int(token, 8))
        return escapes.get(token, token)

    values: dict[str, str] = {}
    for line in output.splitlines():
        name, value = line.split("=", 1)
        if value.startswith('"') and value.endswith('"'):
            value = re.sub(r"\\(?:x[0-9a-fA-F]{2}|[0-7]{3}|.)", unescape, value[1:-1])
        values[name] = value
    return values


def _generator_probe(tmp_path: Path) -> tuple[Path, dict[str, str], Path]:
    generator = _installed_env_generator()
    if generator is None:
        pytest.skip("the systemd user environment generator is not installed")

    probe_root = tmp_path / "generator"
    probe_env = {"PATH": "/base", "ROOT": "/inherited", "EMPTY": "",
                 "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring"}
    for name in ("HOME", "USERPROFILE", "MOXI_HOME", "MOXI_ANCHOR_HOME",
                 "XDG_CONFIG_HOME", "XDG_CONFIG_DIRS", "XDG_DATA_HOME",
                 "XDG_DATA_DIRS", "XDG_STATE_HOME", "XDG_CACHE_HOME",
                 "XDG_RUNTIME_DIR"):
        path = probe_root / name
        path.mkdir(parents=True)
        probe_env[name] = str(path)
    env_d_dir = Path(probe_env["XDG_CONFIG_HOME"]) / "environment.d"
    env_d_dir.mkdir()
    for system_dir in (Path("/etc/environment.d"), Path("/run/environment.d"),
                       Path("/usr/local/lib/environment.d"), Path("/usr/lib/environment.d")):
        if not system_dir.is_dir():
            continue
        for path in system_dir.glob("*.conf"):
            mask = env_d_dir / path.name
            if not mask.exists():
                mask.symlink_to("/dev/null")
    return generator, probe_env, env_d_dir


def _compare_with_generator(generator: Path, probe_env: dict[str, str],
                            files: dict[Path, str]) -> None:
    for path, text in files.items():
        path.write_text(text)
    generated = subprocess.run([generator], env=probe_env, check=True, text=True,
                               capture_output=True)
    generated_values = _decode_generator_output(generated.stdout)
    assert _systemd._parse_env_d(files, probe_env) == generated_values
    for path in files:
        path.unlink()


def test_env_d_table_matches_the_installed_generator(tmp_path):  # noqa: MX3 -- the name states the comparison
    generator, probe_env, env_d_dir = _generator_probe(tmp_path)
    for number, (case, (given, expected)) in enumerate(_ENV_D_CASES.items()):
        by_name = given if isinstance(given, dict) else {"50-case.conf": given}
        files = {
            env_d_dir / f"zz-moxi-{number:02d}-{name}": text
            for name, text in by_name.items()
        }
        for path, text in files.items():
            path.write_text(text)
        generated = subprocess.run([generator], env=probe_env, check=True, text=True,
                                   capture_output=True)
        generated_values = _decode_generator_output(generated.stdout)
        assert generated_values == expected, case
        assert _systemd._parse_env_d(files, probe_env) == generated_values, case
        for path in files:
            path.unlink()


def test_env_d_generated_values_match_the_installed_generator(tmp_path):  # noqa: MX3 -- the name states the property
    generator, probe_env, env_d_dir = _generator_probe(tmp_path)
    prefixes = ("", '""', '"alpha"', "'beta'", "\\\n", "\\\n  ")
    values = ("plain", "/tail", "\\ value", "$ROOT", "${MISSING:-fallback}",
              '"quoted"', "'quoted'")
    combinations = (
        (prefix, value) for prefix in prefixes for value in values
    )
    records = [
        f"VALUE_{number}={prefix}{value}\n"
        for number, (prefix, value) in enumerate(combinations)
    ]
    files = {env_d_dir / "zz-moxi-generated.conf": "".join(records)}
    _compare_with_generator(generator, probe_env, files)


def test_env_d_with_no_folder_gives_none(tmp_path):  # noqa: MX3 -- pinned test name
    assert systemd(tmp_path).path_source() is None


def test_env_d_that_is_a_file_gives_none(tmp_path):
    (tmp_path / "environment.d").write_text("")
    assert systemd(tmp_path).path_source() is None


def test_env_d_with_no_path_line_gives_none(tmp_path):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "50-a.conf").write_text("FOO=1\n")
    assert systemd(tmp_path).path_source() is None


@pytest.mark.parametrize("line", ["PATH=/a", "  PATH = /a", "PATH=$PATH:/a", "\tPATH=/a\r"])
def test_env_d_path_lines_that_count(tmp_path, line):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    path = env_d_dir / "50-a.conf"
    path.write_text(line)
    assert systemd(tmp_path).path_source() == units.PathSource(
        "your environment.d (50-a.conf)", None, path)


@pytest.mark.parametrize("line", [
    "#PATH=/a", ";PATH=/a", "MYPATH=/a", "export PATH=/a", "PATHS=/a", "PATH=", "PATH=  ",
])
def test_env_d_lines_that_do_not_count(tmp_path, line):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "50-a.conf").write_text(line)
    assert systemd(tmp_path).path_source() is None


@pytest.mark.parametrize("text", [
    'PATH=""\n',
    "FOO=hello\\\nPATH=/not-a-path\n",
    'FOO="hello\nPATH=/not-a-path\nend"\n',
])
def test_env_d_reads_logical_assignments_like_the_generator(tmp_path, text):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "50-a.conf").write_bytes(text.encode("utf-8"))
    assert systemd(tmp_path).path_source() is None


def test_env_d_reads_conf_files_directly_in_the_folder_only(tmp_path):  # noqa: MX3 -- pinned test name
    env_d_dir = tmp_path / "environment.d"
    (env_d_dir / "sub").mkdir(parents=True)
    (env_d_dir / "50-a.txt").write_text("PATH=/a")
    (env_d_dir / "sub" / "50-a.conf").write_text("PATH=/a")
    (env_d_dir / ".50-a.conf").write_text("PATH=/a")
    assert systemd(tmp_path).path_source() is None


def test_env_d_skips_a_directory_named_conf(tmp_path):  # noqa: MX3 -- pinned test name
    (tmp_path / "environment.d" / "50-a.conf").mkdir(parents=True)
    assert systemd(tmp_path).path_source() is None


def test_env_d_first_file_in_name_order_names_itself(tmp_path):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "20-b.conf").write_text("PATH=/b")
    first = env_d_dir / "10-a.conf"
    first.write_text("PATH=/a")
    assert systemd(tmp_path).path_source().file == first


@pytest.mark.skipif(os.name == "nt", reason="symbolic links are POSIX fixtures")
def test_env_d_skips_a_broken_link(tmp_path):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "50-a.conf").symlink_to(env_d_dir / "missing")
    assert systemd(tmp_path).path_source() is None


@pytest.mark.skipif(os.name == "nt", reason="/dev/null is a POSIX character device")
def test_env_d_link_to_dev_null_sets_nothing(tmp_path):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "50-a.conf").symlink_to("/dev/null")
    assert systemd(tmp_path).path_source() is None


def test_env_d_that_is_not_utf8_is_unreadable_and_never_raises(tmp_path):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    path = env_d_dir / "50-a.conf"
    path.write_bytes(b"PATH=/a\xff\n")
    source = systemd(tmp_path).path_source()
    assert source.source == "the user manager" and source.file == path
    assert source.problem.endswith("could not be read: it is not UTF-8")


def test_env_d_read_error_is_the_problem_case(tmp_path, monkeypatch):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    path = env_d_dir / "50-a.conf"
    path.write_text("PATH=/a")
    real_read = _systemd._read_conf
    monkeypatch.setattr(_systemd, "_read_conf",
                        lambda path: (_ for _ in ()).throw(OSError(5, "Input/output error")))
    source = systemd(tmp_path).path_source()
    assert source.file == path and str(path) in source.problem
    assert "Input/output error" in source.problem
    monkeypatch.setattr(_systemd, "_read_conf", real_read)
    monkeypatch.setattr(_systemd, "_list_conf",
                        lambda env_d_dir: (_ for _ in ()).throw(
                            PermissionError(13, "Permission denied")))
    source = systemd(tmp_path).path_source()
    assert source.file == env_d_dir and str(env_d_dir) in source.problem


def test_env_d_a_file_that_sets_path_wins_over_one_that_cannot_be_read(
        tmp_path, monkeypatch):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    bad = env_d_dir / "10-bad.conf"
    bad.write_text("FOO=1")
    good = env_d_dir / "20-good.conf"
    good.write_text("PATH=/a")
    real = _systemd._read_conf

    def read(path: Path) -> bytes:
        if path == bad:
            raise OSError(5, "Input/output error")
        return real(path)

    monkeypatch.setattr(_systemd, "_read_conf", read)
    assert systemd(tmp_path).path_source() == units.PathSource(
        "your environment.d (20-good.conf)", None, good)


def test_user_env_d_dir_follows_xdg_config_home_and_ignores_a_relative_one(tmp_path):
    absolute = tmp_path / "x"
    home = tmp_path / "h"
    assert _systemd.user_env_d_dir({"XDG_CONFIG_HOME": str(absolute), "HOME": str(home)}) \
        == absolute / "environment.d"
    assert _systemd.user_env_d_dir({"XDG_CONFIG_HOME": "relative/cfg", "HOME": str(home)}) \
        == home / ".config" / "environment.d"
    assert _systemd.user_env_d_dir({"HOME": str(home)}) \
        == home / ".config" / "environment.d"


@pytest.mark.parametrize("value", [
    "/a b/bin", "/a$b", "/50%/bin", "/a\\b", '/a"b', r"/a\nb", r"/a\tb",
    r"/a\x41b", r"/a\\nb",
    ":".join(("/a b/bin", "/a$b", "/50%/bin", "/a\\b", '/a"b', r"/a\nb",
              r"/a\tb", r"/a\x41b", r"/a\\nb")),
])
def test_unquote_env_line_round_trips(value):
    assert unquote_env_line(environment_line("PATH", value)) == ("PATH", value)


@pytest.mark.parametrize("line", [
    r'Environment="PATH=a\q"', 'Environment="PATH=50%x"', 'Environment="PATH=a\\"',
    "Environment=PATH=a", 'Environment="NOEQUALS"',
])
def test_unquote_env_line_refuses_what_it_cannot_decode(line):
    with pytest.raises(ValueError):
        unquote_env_line(line)


def test_systemd_split_path_takes_the_line_out(tmp_path):
    backend = systemd(tmp_path)
    plain = backend.render(_backend.Spec(
        module="demo", name="run", kind="daemon", command=("/bin/run",), doc="run",
        entry={}))[0].files[0][1]
    with_path = plain.replace("Type=simple\n", "Type=simple\n" + environment_line("PATH", "/a") + "\n")
    assert backend.split_path(with_path) == ("/a", plain)
    assert backend.split_path(plain) == (None, plain)


@pytest.fixture
def path_plan(site, tmp_path, monkeypatch):
    scripts = tmp_path / "bin"
    scripts.mkdir()
    monkeypatch.setattr(paths, "_scripts", lambda: scripts)
    for name in ("moxi", "moxi-demo-run", "moxi-demo-new", "moxi-demo-tick"):
        console_script(scripts, name)
    root = tmp_path / "units"
    root.mkdir()
    supervisor = FakeSupervisor(root)
    backend = FakeBackend(root, runner=supervisor)
    monkeypatch.setattr(units._plan, "answers", lambda address, port, timeout=0.5: False)

    settings = textwrap.dedent("""
        [port]
        type = "int"
        default = 8470
        doc = "The port."
        read = "start"

        [tick.enabled]
        type = "bool"
        default = false
        doc = "Run the tick."
        read = "use"
        """)

    def module(*, include_new: bool = False):
        site.write("moxi_demo/settings.toml", settings)
        daemons = {
            "run": {"command": "moxi-demo-run", "doc": "run", "socket": {
                "setting": "port", "addresses": ["127.0.0.1"]}},
        }
        if include_new:
            daemons["new"] = {"command": "moxi-demo-new", "doc": "new"}
        timers = {"tick": {"command": "moxi-demo-tick", "doc": "tick", "every": "1m",
                           "switch": "tick.enabled"}}
        site.module("demo", SETTINGS="'settings.toml'", DAEMONS=repr(daemons),
                    TIMERS=repr(timers))
        for name in [key for key in sys.modules if key.split(".")[0] == "moxi_demo"]:
            del sys.modules[name]
        moxi.modules.reset()

    def plan():
        return {(change.name, change.kind): change for change in units.plan("demo")}

    def apply(changes):
        return units.apply(changes, say=lambda line: None)

    with _backend.use(backend):
        yield types.SimpleNamespace(root=root, backend=backend, module=module, plan=plan,
                                    apply=apply)


def _record_path(value: str, dirs) -> None:
    existing, _ = dirs
    existing.update(value.split(":"))
    terminal.write({"PATH": value})


def test_plan_writes_the_taken_path_beside_moxi_home(path_plan, dirs):
    value = "/opt/a b/bin:/opt/50%/bin"
    _record_path(value, dirs)
    path_plan.module()
    changes = path_plan.plan()
    daemon = changes[("run", "daemon")].text
    timer_change = changes[("tick", "timer")]
    assert timer_change.texts, timer_change
    timer = timer_change.texts[0]
    assert daemon.index("env = MOXI_HOME=") < daemon.index(f"env = PATH={value}")
    assert timer.index("env = MOXI_HOME=") < timer.index(f"env = PATH={value}")
    assert "env = PATH=" not in changes[("run", "socket")].text
    assert "env = PATH=" not in changes[("tick", "timer")].texts[1]


def test_a_unit_written_under_a_record_keeps_until_the_record_changes(path_plan, dirs):
    first = "/opt/a b/bin:/opt/50%/bin"
    second = first + ":/opt/new"
    path_plan.module()
    _record_path(first, dirs)
    path_plan.apply(path_plan.plan().values())
    assert path_plan.plan()[("run", "daemon")].action == "keep"
    _record_path(second, dirs)
    assert path_plan.plan()[("run", "daemon")].action == "change"
    paths.terminal_record().unlink()
    change = path_plan.plan()[("run", "daemon")]
    assert change.action == "change" and "env = PATH=" not in change.text

    for path in path_plan.backend.files("demo", "run", "daemon"):
        path.unlink(missing_ok=True)
    path_plan.apply(path_plan.plan().values())
    _record_path(first, dirs)
    assert path_plan.plan()[("run", "daemon")].action == "change"


def test_plan_writes_no_path_where_the_backend_names_a_source(path_plan, dirs):
    path_plan.backend._path_source = units.PathSource("your environment.d (50-a.conf)")
    path_plan.module()
    first = "/opt/a b/bin:/opt/50%/bin"
    _record_path(first, dirs)
    path_plan.apply(path_plan.plan().values())
    assert "env = PATH=" not in path_plan.plan()[("run", "daemon")].text
    _record_path(first + ":/opt/new", dirs)
    assert path_plan.plan()[("run", "daemon")].action == "keep"


def test_an_unreadable_source_keeps_each_written_line_and_writes_none_new(path_plan, dirs):
    first = "/opt/a b/bin:/opt/50%/bin"
    _record_path(first, dirs)
    path_plan.module()
    path_plan.apply(path_plan.plan().values())
    path_plan.backend._path_source = units.PathSource(
        "the user manager", "x could not be read: Input/output error")
    _record_path(first + ":/opt/new", dirs)
    path_plan.module(include_new=True)
    changes = path_plan.plan()
    assert changes[("run", "daemon")].action == "keep"
    assert f"env = PATH={first}" in changes[("run", "daemon")].text
    assert changes[("new", "daemon")].action == "add"
    assert "env = PATH=" not in changes[("new", "daemon")].text


def test_launchd_has_no_path_source_and_task_scheduler_names_the_registry():
    from moxi.units._launchd import LaunchdBackend
    from moxi.units._schtasks import SchtasksBackend

    assert LaunchdBackend().path_source() is None
    assert SchtasksBackend().path_source() == units.PathSource(
        "the registry: your system then user PATH, read at each start")


def _write_systemd_service(backend: SystemdBackend, value: str | None) -> Path:
    env = () if value is None else (("PATH", value),)
    group = backend.render(_backend.Spec(
        module="demo", name="run", kind="daemon", command=("/bin/run",), doc="run",
        entry={}, env=env))[0]
    path, text = group.files[0]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _runner(stdout: str = "", *, code: int = 0, stderr: str = ""):
    def run(cmd, *, env, timeout):
        return subprocess.CompletedProcess(cmd, code, stdout, stderr)
    return run


def test_systemd_search_path_reads_the_service_line_first(tmp_path):
    backend = systemd(tmp_path)
    _write_systemd_service(backend, "/a:/b")

    def never(cmd, *, env, timeout):
        pytest.fail("the manager was called")

    found = backend.search_path("demo", "run", "daemon", Fence("systemd", never))
    assert found.value == "/a:/b"
    assert found.source == "the unit file, from your terminal record"


def test_systemd_search_path_round_trips_an_awkward_path(tmp_path):
    backend = systemd(tmp_path)
    value = ":".join(("/a b/bin", "/a$b", "/50%/bin", "/a\\b", '/a"b', r"/a\nb",
                      r"/a\tb", r"/a\x41b", r"/a\\nb"))
    _write_systemd_service(backend, value)
    assert backend.search_path("demo", "run", "daemon",
                               Fence("systemd", _runner())).value == value


@pytest.mark.parametrize("output, value, problem", [
    ("PATH=/usr/bin:/bin\n", "/usr/bin:/bin", None),
    (r"PATH=$'/a\tb:/c'" + "\n", "/a\tb:/c", None),
    ("FOO=1\n", None, "the user manager has no PATH"),
])
def test_systemd_search_path_falls_back_to_the_user_manager(
        tmp_path, output, value, problem):
    backend = systemd(tmp_path)
    _write_systemd_service(backend, None)
    found = backend.search_path("demo", "run", "daemon",
                                Fence("systemd", _runner(output)))
    assert found.value == value and found.problem == problem
    assert found.source == "the user manager"
    failed = backend.search_path("demo", "run", "daemon", Fence(
        "systemd", _runner(code=1, stderr="down")))
    assert failed.value is None and "failed: down" in failed.problem


def test_systemd_search_path_of_a_unit_not_written_is_not_installed(tmp_path):
    found = systemd(tmp_path).search_path(
        "demo", "run", "daemon", Fence("systemd", _runner()))
    assert found.problem == units.NOT_INSTALLED


def test_systemd_search_path_fix_follows_who_sets_path(tmp_path, dirs, monkeypatch):
    backend = systemd(tmp_path)
    _write_systemd_service(backend, None)
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    source = env_d_dir / "50-path.conf"
    source.write_text("PATH=/a\n")
    found = backend.search_path("demo", "run", "daemon", Fence(
        "systemd", _runner("PATH=/a\n")))
    assert str(source) in found.fix and "daemon-reload" in found.fix
    real_read = _systemd._read_conf
    monkeypatch.setattr(_systemd, "_read_conf",
                        lambda path: (_ for _ in ()).throw(OSError(5, "Input/output error")))
    found = backend.search_path("demo", "run", "daemon", Fence(
        "systemd", _runner("PATH=/a\n")))
    assert found.fix == f"make {source} readable"
    monkeypatch.setattr(_systemd, "_read_conf", real_read)
    source.unlink()
    _record_path("/a", dirs)
    assert backend.search_path("demo", "run", "daemon", Fence(
        "systemd", _runner("PATH=/a\n"))).fix == "moxi install demo --units-only"
    paths.terminal_record().unlink()
    assert backend.search_path("demo", "run", "daemon", Fence(
        "systemd", _runner("PATH=/a\n"))).fix == (
            "type moxi modules in your own terminal, then moxi install demo --units-only")


def test_systemd_search_path_stale_written_override_fixes_with_install(tmp_path):
    backend = systemd(tmp_path)
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "50-path.conf").write_text("PATH=/new\n")
    _write_systemd_service(backend, "/old")

    def never(*args, **kwargs):
        raise AssertionError("a written PATH must not ask the supervisor")

    found = backend.search_path("demo", "run", "daemon", Fence("systemd", never))
    assert found.value == "/old"
    assert found.fix == "moxi install demo --units-only"


def test_launchd_search_path(tmp_path, monkeypatch, dirs):
    from moxi.units._launchd import DEFAULT_PATH, LaunchdBackend

    monkeypatch.setattr(LaunchdBackend, "log_file", staticmethod(
        lambda module, name: tmp_path / "log"))
    backend = LaunchdBackend(agents=tmp_path / "agents", uid=501)
    spec = _backend.Spec(module="demo", name="run", kind="daemon", command=("/bin/run",),
                         doc="run", entry={}, env=(("PATH", "/a:/b"),))
    path, text = backend.render(spec)[0].files[0]
    path.parent.mkdir()
    path.write_text(text)
    assert backend.search_path("demo", "run", "daemon", Fence(
        "launchd", _runner())).value == "/a:/b"
    path.write_text(backend.render(_backend.Spec(
        module="demo", name="run", kind="daemon", command=("/bin/run",), doc="run",
        entry={}))[0].files[0][1])
    found = backend.search_path("demo", "run", "daemon", Fence("launchd", _runner()))
    assert found.value == DEFAULT_PATH and found.source == "launchd's default"
    assert found.fix == ("type moxi modules in your own terminal, then moxi install demo "
                         "--units-only")
    _record_path("/a", dirs)
    assert backend.search_path("demo", "run", "daemon", Fence(
        "launchd", _runner())).fix == "moxi install demo --units-only"
    path.unlink()
    assert backend.search_path("demo", "run", "daemon", Fence(
        "launchd", _runner())).problem == units.NOT_INSTALLED


def test_task_scheduler_search_path_reads_both_registry_values(tmp_path, monkeypatch):
    from moxi.units._schtasks import SchtasksBackend

    class Registry:
        HKEY_LOCAL_MACHINE = "machine"
        HKEY_CURRENT_USER = "user"
        REG_EXPAND_SZ = 2

        def __init__(self, values):
            self.values = values
            self.opened = []

        def OpenKey(self, root, name):  # noqa: N802 -- winreg protocol
            self.opened.append((root, name))
            if root not in self.values:
                raise FileNotFoundError
            return root

        def QueryValueEx(self, key, name):  # noqa: N802 -- winreg protocol
            return self.values[key]

        def ExpandEnvironmentStrings(self, value):  # noqa: N802 -- winreg protocol
            return value.replace("%SystemRoot%", "C:\\Windows")

    monkeypatch.setattr(SchtasksBackend, "xml_path", staticmethod(
        lambda module, name: tmp_path / f"{module}-{name}.xml"))
    path = tmp_path / "demo-run.xml"
    path.write_text("task")
    registry = Registry({"machine": (r"C:\Windows\System32", 1),
                         "user": (r"%SystemRoot%\x", 2)})
    backend = SchtasksBackend(registry=registry)
    found = backend.search_path("demo", "run", "daemon", Fence("schtasks", _runner()))
    assert found.value == r"C:\Windows\System32;C:\Windows\x"
    registry.values.pop("machine")
    assert backend.registry_path() == r"C:\Windows\x"
    registry.values.clear()
    assert backend.registry_path() is None
    path.unlink()
    registry.opened.clear()
    assert backend.search_path("demo", "run", "daemon", Fence(
        "schtasks", _runner())).problem == units.NOT_INSTALLED
    assert registry.opened == []


def test_search_path_with_no_backend_says_so(monkeypatch):
    monkeypatch.setattr(_backend, "implementation", lambda: None)
    assert units.search_path("demo", "run") == units.SearchPath(
        None, "", units.NO_SUPERVISOR)
