"""The check's pick of other packages' browser test files that draw what a change makes a
page show: a module's declared words."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from moxi_dev import check, page_readers
from test_check import Runs, commit_file, git, run_check, write_workspace

# slots declares a daemon that services and ui draw; neither depends on slots.
LAYOUT = {
    "moxi": ("moxi", [], {}, {"dev": ["pytest"]}),
    "slots": ("moxi-slots", ["moxi>=0.1,<0.2"], {}, {}),
    "services": ("moxi-services", ["moxi>=0.1,<0.2"], {}, {}),
    "ui": ("moxi-ui", ["moxi>=0.1,<0.2"], {}, {}),
    "moxi-dev": ("moxi-dev", ["moxi", "pytest", "pytest-xdist"], {}, {}),
}

ANNOUNCEMENT = "packages/slots/src/moxi_slots/module.py"

ANNOUNCED = '''ANNOUNCES = 4
SUMMARY = "Numbered terminals."
SETTINGS = "settings.toml"
DAEMONS = {"server": {"command": "moxi-slots-server", "args": [],
                      "title": "Slots server", "doc": "the multiplexer server"}}
'''

BROWSER = "import pytest\n\npytestmark = pytest.mark.browser\n\n\n"

SOURCES = {
    ANNOUNCEMENT: ANNOUNCED,
    "packages/slots/src/moxi_slots/settings.toml": "[server]\n",
    "packages/slots/src/moxi_slots/other.py": "WORDS = 'not declared'\n",
    # ui's page draws each daemon's title; it names no `doc` and no `SUMMARY`.
    "packages/ui/src/moxi_ui/__init__.py": "",
    "packages/ui/src/moxi_ui/page.py":
        "from moxi import units\n\n\ndef names(daemons):\n"
        "    return [one['title'] for one in daemons]\n",
    "packages/ui/tests/test_browser_names.py":
        BROWSER + "def test_it():\n    assert 'Slots server'\n",
    "packages/ui/tests/test_browser_kit_user.py":
        BROWSER + "from page_helper import shown\n\n\ndef test_it():\n    shown()\n",
    "packages/ui/tests/page_helper.py": "def shown():\n    return 'moxi_slots'\n",
    "packages/ui/tests/test_browser_other.py": BROWSER + "def test_it():\n    pass\n",
    "packages/ui/tests/test_plain_names.py": "def test_it():\n    assert 'Slots server'\n",
}


@pytest.fixture
def words_repo(tmp_path):
    """A workspace where slots' announcement declares words ui's page draws, committed on
    main, with `work` checked out."""
    root = tmp_path / "r"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "maintenance.auto", "false")
    git(root, "config", "gc.auto", "0")
    write_workspace(root, LAYOUT)
    for path, text in SOURCES.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    git(root, "switch", "-q", "-c", "work")
    return root


def _picked(root: Path) -> list[tuple[str, str, tuple[str, ...]]]:
    packages = check.load_workspace(root)
    changed = check.changed_paths(root, "main")
    touched = check.pick(packages, changed, with_dependents=False)
    return [(one.package, one.file, tuple(f"{r.package} via {r.via}" for r in one.reads))
            for one in page_readers.pick(root, packages, touched, changed, base="main")]


def test_a_changed_title_picks_the_browser_files_that_show_it(words_repo):
    commit_file(words_repo, ANNOUNCEMENT, ANNOUNCED.replace('"Slots server"', '"Slots"'))
    why = ("slots via words DAEMONS title",)
    assert _picked(words_repo) == [("ui", "tests/test_browser_kit_user.py", why),
                                   ("ui", "tests/test_browser_names.py", why)]


@pytest.mark.parametrize("before, after", [
    ("ANNOUNCES = 4", "ANNOUNCES = 5"),
    ('"the multiplexer server"', '"the server that holds the slots"'),
    ('SUMMARY = "Numbered terminals."', 'SUMMARY = "Terminals."'),
])
def test_words_no_page_draws_and_numbers_pick_nothing(words_repo, before, after):
    commit_file(words_repo, ANNOUNCEMENT, ANNOUNCED.replace(before, after))
    assert _picked(words_repo) == []


def test_the_declarations_name_the_key_or_none_and_the_texts(words_repo):
    text = ANNOUNCED.replace('"args": [],', '"args": [], "purpose": "Keeps the slots",')
    commit_file(words_repo, ANNOUNCEMENT, text.replace("SUMMARY =", "SHORT_SUMMARY = 'a'\nSUMMARY ="))
    commit_file(words_repo, "packages/slots/src/moxi_slots/settings.toml", "[client]\n")
    commit_file(words_repo, "packages/slots/src/moxi_slots/other.py", "WORDS = 'changed'\n")
    packages = check.load_workspace(words_repo)
    changed = check.changed_paths(words_repo, "main")
    assert page_readers.changed_declarations(words_repo, packages, changed, base="main") == [
        page_readers.Declared("slots", "DAEMONS", "purpose", ("Keeps the slots",)),
        page_readers.Declared("slots", "SETTINGS", None),
        page_readers.Declared("slots", "SHORT_SUMMARY", None),
    ]


def test_a_value_the_announcement_imports_is_a_declaration_of_no_key(words_repo):
    commit_file(words_repo, ANNOUNCEMENT,
                "from .words import TITLE\nDAEMONS = {'server': {'title': TITLE}}\n")
    commit_file(words_repo, "packages/slots/src/moxi_slots/words.py", "TITLE = 'x'\n")
    git(words_repo, "branch", "-f", "main", "HEAD")
    commit_file(words_repo, "packages/slots/src/moxi_slots/words.py", "TITLE = 'Slots'\n")
    packages = check.load_workspace(words_repo)
    changed = check.changed_paths(words_repo, "main")
    assert page_readers.changed_declarations(words_repo, packages, changed, base="main") == [
        page_readers.Declared("slots", "DAEMONS", None)]
    # ui draws DAEMONS: a browser file that names slots is picked; the words it can't
    # read leave out one that names neither slots nor a text.
    assert [file for _, file, _ in _picked(words_repo)] == ["tests/test_browser_kit_user.py"]


def test_a_touched_reader_is_not_picked_again(words_repo):
    commit_file(words_repo, ANNOUNCEMENT, ANNOUNCED.replace('"Slots server"', '"Slots"'))
    commit_file(words_repo, "packages/ui/x.py")
    assert _picked(words_repo) == []


def test_pick_shows_each_file_and_why_on_a_line_of_its_own(words_repo, monkeypatch, capsys):
    commit_file(words_repo, ANNOUNCEMENT, ANNOUNCED.replace('"Slots server"', '"Slots"'))
    monkeypatch.chdir(words_repo)
    assert check.main(["--pick"]) == 0
    captured = capsys.readouterr()
    shown = json.loads(captured.out)
    # services draws every module's declarations and is picked whole (`DECLARATION_READERS`).
    assert shown["packages"] == ["slots", "services"]
    assert [one["file"] for one in shown["readers"]] == ["tests/test_browser_kit_user.py",
                                                         "tests/test_browser_names.py"]
    assert captured.err.splitlines() == [
        "moxi-dev check: pick: ui/tests/test_browser_kit_user.py reads slots via words "
        "DAEMONS title",
        "moxi-dev check: pick: ui/tests/test_browser_names.py reads slots via words "
        "DAEMONS title",
    ]


def test_the_check_runs_the_drawing_files_with_their_browser_tests(words_repo, capsys):
    (words_repo / ".git" / "info" / "exclude").write_text(".moxi-dev/\n")
    commit_file(words_repo, ANNOUNCEMENT, ANNOUNCED.replace('"Slots server"', '"Slots"'))
    runs = Runs()
    result = run_check(words_repo, runs, base="main", target="main", with_dependents=False,
                       probe=lambda python, env: None)
    assert result.code == 0
    assert [name for name, _, _ in result.reader_suites] == ["ui"]
    ui = [(cmd, env) for cmd, cwd, env in runs.calls if "pytest" in cmd and cwd.name == "ui"]
    assert len(ui) == 1
    cmd, env = ui[0]
    assert cmd[-4:] == ["-m", check.WITH_BROWSER, str(Path("tests", "test_browser_kit_user.py")),
                        str(Path("tests", "test_browser_names.py"))]
    assert "reader ui/tests/test_browser_names.py reads slots via words DAEMONS title" in (
        capsys.readouterr().out)


def test_without_chromium_the_drawing_files_leave_their_browser_tests_out(words_repo, capsys):
    (words_repo / ".git" / "info" / "exclude").write_text(".moxi-dev/\n")
    commit_file(words_repo, ANNOUNCEMENT, ANNOUNCED.replace('"Slots server"', '"Slots"'))
    runs = Runs()
    run_check(words_repo, runs, base="main", target="main", with_dependents=False,
              probe=lambda python, env: "no Chromium")
    cmd = next(cmd for cmd, cwd, _ in runs.calls if "pytest" in cmd and cwd.name == "ui")
    assert cmd[-4:-2] == ["-m", "not browser and " + check.WITH_BROWSER]
    assert "ui's browser tests are left out" in capsys.readouterr().err
