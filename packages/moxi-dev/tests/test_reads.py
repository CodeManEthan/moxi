"""The read step: a named read of a member outside the reader's set fails the check."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from moxi_dev import check, reads
from test_check import REPO, Runs, commit_file, repo, run_check  # repo: the fixture

# Each named-read mark, as a test file of the reader writes it; {pkg} is the read
# member's import package, {mod} its module name and {dir} its folder. The read is on
# the file's last line.
MARKS = {
    "import_module": 'import importlib\n\nimportlib.import_module("{pkg}.api")\n',
    "files": 'from importlib.resources import files\n\nfiles("{pkg}")\n',
    "importorskip": 'import pytest\n\npytest.importorskip("{pkg}")\n',
    "__import__": '__import__("{pkg}")\n',
    "find_spec": 'from importlib.util import find_spec\n\nfind_spec("{pkg}")\n',
    "patch": 'from unittest import mock\n\nmock.patch("{pkg}.api.thing")\n',
    "setattr": 'def test_it(monkeypatch):\n    monkeypatch.setattr("{pkg}.api:thing", 1)\n',
    "delattr": 'def test_it(monkeypatch):\n    monkeypatch.delattr("{pkg}.api.thing")\n',
    "pytest_plugins": 'pytest_plugins = ("{pkg}.kit",)\n',
    "modules.load": 'from moxi import modules\n\nmodules.load("{mod}")\n',
    "modules.announced": 'import moxi.modules as found\n\nfound.announced("{mod}")\n',
    "modules.available": 'from moxi.modules import available\n\navailable("{mod}")\n',
    "import line": 'SCRIPT = "import sys\\nfrom {pkg} import api\\n"\n',
    "path from __file__": ('from pathlib import Path\n\n'
                           'KIT = Path(__file__).parents[2] / "{dir}" / "tests" / "kit.py"\n'),
    "join from __file__": ('import os\n\n'
                           'os.path.join(os.path.dirname(__file__), "..", "..", "{dir}")\n'),
    "packages chain": ('from pathlib import Path\n\nROOT = Path.cwd()\n'
                       'KIT = ROOT / "packages" / "{dir}" / "tests" / "conftest.py"\n'),
    "touches": 'import pytest\n\npytestmark = pytest.mark.touches("packages/{dir}/src/**")\n',
}
# The mark each case prints.
SHOWN = {"path from __file__": "path", "join from __file__": "path",
         "packages chain": "path"}
# Each form an argument may take, for an import and for a module load; the read is on
# the last line.
FORMS = {
    "constant": 'import importlib\n\nimportlib.import_module("{pkg}")\n',
    "module-level name": 'import importlib\n\nNAME = "{pkg}"\nimportlib.import_module(NAME)\n',
    "module-level tuple": ('import importlib\n\nNAMES = ("moxi", "{pkg}")\n'
                           "for name in NAMES:\n    importlib.import_module(name)\n"),
    "loop over a literal": ('import importlib\n\nfor name in ["{pkg}"]:\n'
                            "    importlib.import_module(name)\n"),
    "comprehension": ('import importlib\n\nNAMES = ("{pkg}",)\n'
                      "found = [importlib.import_module(one) for one in NAMES]\n"),
    "f-string head": ('import importlib\n\npart = "api"\n'
                      'importlib.import_module(f"{pkg}.{{part}}")\n'),
    "load over a tuple": ('from moxi import modules\n\nMODULES = ("{mod}",)\n'
                          "found = [modules.announced(name) for name in MODULES]\n"),
}
# The reader that doesn't declare `turns`, and one whose set holds `sessions` (cache
# depends on it).
OUTSIDE = {"pkg": "moxi_turns", "mod": "turns", "dir": "turns"}
INSIDE = {"pkg": "moxi_sessions", "mod": "sessions", "dir": "sessions"}


def write(root: Path, rel: str, text: str) -> None:
    """Write a file the step reads untracked, as git lists it."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def with_imports(root: Path) -> Path:
    for name in ("sessions", "turns"):
        write(root, f"packages/{name}/src/moxi_{name}/__init__.py", "")
    return root


def read_back(root: Path, reader: str, text: str) -> reads.Found:
    write(with_imports(root), f"packages/{reader}/tests/test_reads_it.py", text)
    return reads.scan(root)


def last_line(text: str) -> int:
    return len(text.splitlines())


@pytest.mark.parametrize("case", list(MARKS))
def test_each_mark_outside_the_set_is_found_with_its_file_and_line(repo, case):
    text = MARKS[case].format(**OUTSIDE)
    found = read_back(repo, "sessions", text)
    assert [(one.package, one.member, one.dist, one.path, one.line, one.mark)
            for one in found.reads] == [
        ("sessions", "turns", "moxi-turns", "tests/test_reads_it.py", last_line(text),
         SHOWN.get(case, case))]
    assert found.unread == ()


@pytest.mark.parametrize("case", list(MARKS))
def test_each_mark_inside_the_set_passes(repo, case):
    found = read_back(repo, "cache", MARKS[case].format(**INSIDE))
    assert found.reads == () and found.unread == ()


@pytest.mark.parametrize("form", list(FORMS))
def test_each_argument_form_is_read(repo, form):
    text = FORMS[form].format(**OUTSIDE)
    found = read_back(repo, "sessions", text)
    assert [(one.member, one.line) for one in found.reads] == [("turns", last_line(text))]
    (repo / "packages/sessions/tests/test_reads_it.py").unlink()
    assert read_back(repo, "cache", FORMS[form].format(**INSIDE)).reads == ()


def test_a_conftest_pulled_by_a_path_from_another_member_is_a_read(repo):
    text = ('import importlib.util\nfrom pathlib import Path\n\n'
            'spec = importlib.util.spec_from_file_location(\n'
            '    "kit", Path(__file__).resolve().parents[2] / "turns" / "tests" / "conftest.py")\n')
    assert [one.line for one in read_back(repo, "sessions", text).reads] == [5]


def test_the_line_names_the_file_the_line_and_the_declaration(repo):
    found = read_back(repo, "sessions", MARKS["modules.load"].format(**OUTSIDE))
    assert [str(one) for one in found.reads] == [
        "reads: sessions reaches turns (tests/test_reads_it.py:3, modules.load) and doesn't "
        'declare it; add "moxi-turns" to sessions\' [dependency-groups] dev, or remove the '
        "read"]
    (repo / "packages/sessions/tests/test_reads_it.py").unlink()
    found = read_back(repo, "cache", MARKS["modules.load"].format(**OUTSIDE))
    assert "add \"moxi-turns\" to cache's [dependency-groups] dev" in str(found.reads[0])


@pytest.mark.parametrize("text", [
    "import moxi_turns\nfrom moxi_turns import api\n",
    '"""Run `import moxi_turns` in a child."""\n',
    'def test_it():\n    """from moxi_turns import api"""\n',
    'from unittest import mock\n\nmock.patch("moxi_turnstile.x")\n',
    'from pathlib import Path\n\nHERE = Path(__file__).parent / "fixtures" / "turns"\n',
    'from moxi import modules\n\nmodules.load("sessions")\nthing.load("turns")\n',
    'import importlib\n\nimportlib.import_module("moxi_sessions")\n',
])
def test_a_plain_import_a_docstring_and_a_name_of_no_member_are_not_reads(repo, text):
    found = read_back(repo, "sessions", text)
    assert found.reads == () and found.unread == ()


def test_a_member_outside_packages_names_its_file_from_its_own_folder(tmp_path):
    root = tmp_path / "w"
    write(root, "pyproject.toml",
          '[tool.uv.workspace]\nmembers = ["libs/alpha", "libs/beta"]\n')
    for name in ("alpha", "beta"):
        write(root, f"libs/{name}/pyproject.toml", f'[project]\nname = "{name}"\n')
        write(root, f"libs/{name}/src/{name}/__init__.py", "")
    write(root, "libs/alpha/tests/test_one.py",
          'import importlib\n\nimportlib.import_module("beta")\n')
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    assert [(one.package, one.member, one.path) for one in reads.scan(root).reads] == [
        ("alpha", "beta", "tests/test_one.py")]


@pytest.mark.parametrize("text", [
    'from pathlib import Path\n\nHERE = Path(__file__).parent / "turns"\n',
    'import os\n\nHERE = os.path.join(os.path.dirname(__file__), "turns")\n',
    'from pathlib import Path\n\nHERE = Path(__file__).with_suffix("").parent / "turns"\n',
])
def test_a_path_from_file_to_the_readers_own_folder_named_as_a_member_is_not_a_read(
        repo, text):
    write(with_imports(repo), "packages/sessions/src/moxi_sessions/turns/__init__.py", "")
    write(repo, "packages/sessions/src/moxi_sessions/load.py", text)
    assert reads.scan(repo).reads == ()


def test_a_path_from_file_is_followed_to_the_folder_it_reaches(repo):
    write(with_imports(repo), "packages/sessions/src/moxi_sessions/load.py",
          'from pathlib import Path\n\n'
          'Path(__file__).parents[3] / "turns"\n'
          'Path(__file__).resolve().parent.parent / ".." / ".." / "turns" / "src"\n'
          'Path(__file__).parents[1] / "turns"\n')
    assert [(one.member, one.line) for one in reads.scan(repo).reads] == [
        ("turns", 3), ("turns", 4)]


def test_a_path_the_step_doesnt_follow_counts_its_first_named_folder(repo):
    write(with_imports(repo), "packages/sessions/src/moxi_sessions/load.py",
          'from pathlib import Path\n\n'
          'Path(__file__).with_suffix("").parents[3] / "turns"\n')
    assert [(one.member, one.line) for one in reads.scan(repo).reads] == [("turns", 3)]


def test_a_name_the_step_cant_read_is_unread_and_fails_nothing(repo):
    text = ("import importlib\nfrom moxi import modules\n\n"
            "def load(name, target):\n"
            "    importlib.import_module(name)\n"
            "    modules.load(name)\n"
            "    importlib.import_module(f'moxi_{name}.api')\n"
            "    mock.patch(target)\n")
    found = read_back(repo, "sessions", text)
    assert found.reads == ()
    assert [(one.package, one.line, one.mark) for one in found.unread] == [
        ("sessions", 5, "import_module"), ("sessions", 6, "modules.load"),
        ("sessions", 7, "import_module")]
    assert reads.unread_lines(found.unread) == [
        "reads: unread in sessions, which fails nothing: "
        "tests/test_reads_it.py:5 import_module, tests/test_reads_it.py:6 modules.load, "
        "tests/test_reads_it.py:7 import_module"]


def test_a_read_from_src_counts_and_a_member_reading_itself_does_not(repo):
    write(with_imports(repo), "packages/sessions/src/moxi_sessions/load.py",
                'import importlib\n\nimportlib.import_module("moxi_turns")\n'
                'importlib.import_module("moxi_sessions.api")\n')
    assert [(one.path, one.line) for one in reads.scan(repo).reads] == [
        ("src/moxi_sessions/load.py", 3)]


def test_an_ignored_file_is_not_read(repo):
    commit_file(with_imports(repo), ".gitignore", "build/\n")
    write(repo, "packages/sessions/build/x.py", MARKS["modules.load"].format(**OUTSIDE))
    assert reads.scan(repo).reads == ()


def test_the_step_is_static_so_the_pre_check_owes_it():
    assert check.STATIC_STEPS[-1] == "reads"


def test_the_check_fails_on_an_undeclared_read_and_prints_its_line(repo, capsys):
    read_back(repo, "sessions", MARKS["modules.load"].format(**OUTSIDE))
    runs = Runs()
    result = run_check(repo, runs, static=True)
    assert result.code == 1 and result.reads == "fail" and runs.calls == []
    assert "| times pass | reads fail | stamps not run |" in result.line()
    assert ("moxi-dev check: reads: sessions reaches turns (tests/test_reads_it.py:3, "
            "modules.load)") in capsys.readouterr().out


def test_the_check_passes_and_prints_the_unread_names(repo, capsys):
    read_back(repo, "sessions", "import importlib\n\ndef f(name):\n"
                                "    importlib.import_module(name)\n")
    result = run_check(repo, Runs(), static=True)
    assert result.code == 0 and result.reads == "pass"
    assert ("moxi-dev check: reads: unread in sessions, which fails nothing: "
            "tests/test_reads_it.py:4 import_module\n") in capsys.readouterr().out


@pytest.mark.slow
def test_the_workspace_has_no_undeclared_read():
    assert [str(one) for one in reads.scan(REPO).reads] == []
