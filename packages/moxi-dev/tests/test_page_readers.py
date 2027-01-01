"""The check's pick of other packages' browser test files that draw what a change makes a
page show: a module's declared words, and a page, component or form another package's
browser test opens."""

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
    "packages/slots/src/moxi_slots/settings.toml": '[server]\ndoc = "the old words"\n',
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
    "packages/ui/tests/page_helper.py":
        "def shown():\n    return {'moxi_slots': 'Slots server'}\n",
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
    commit_file(words_repo, ANNOUNCEMENT,
                text.replace("SUMMARY =", "SHORT_SUMMARY = 'a few words'\nSUMMARY ="))
    commit_file(words_repo, "packages/slots/src/moxi_slots/settings.toml",
                '[client]\ndoc = "the new words"\n')
    commit_file(words_repo, "packages/slots/src/moxi_slots/other.py", "WORDS = 'changed'\n")
    packages = check.load_workspace(words_repo)
    changed = check.changed_paths(words_repo, "main")
    assert page_readers.changed_declarations(words_repo, packages, changed, base="main") == [
        page_readers.Declared("slots", "DAEMONS", "purpose", ("Keeps the slots",)),
        page_readers.Declared("slots", "SETTINGS", None, ("the new words", "the old words")),
        page_readers.Declared("slots", "SHORT_SUMMARY", None, ("a few words",)),
    ]


@pytest.mark.parametrize("before, after", [
    ('"moxi-slots-server"', '"moxi-slots-serve"'),
    ('[server]', '[client]'),
])
def test_a_name_a_path_or_a_command_is_no_change_of_words(words_repo, before, after):
    for path in (ANNOUNCEMENT, "packages/slots/src/moxi_slots/settings.toml"):
        text = SOURCES[path]
        if before in text:
            commit_file(words_repo, path, text.replace(before, after))
    packages = check.load_workspace(words_repo)
    changed = check.changed_paths(words_repo, "main")
    assert page_readers.changed_declarations(words_repo, packages, changed, base="main") == []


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
    # ui draws DAEMONS, and the words can't be read: a browser file that names slots is
    # picked, one that holds the old words alone is not.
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


# A changed page, component or form: projects' add form, opened by launcher's Home tests.

PAGES = {
    "moxi": ("moxi", [], {}, {"dev": ["pytest"]}),
    "projects": ("moxi-projects", ["moxi>=0.1,<0.2"], {}, {}),
    "launcher": ("moxi-launcher", ["moxi>=0.1,<0.2"], {}, {}),
    "moxi-dev": ("moxi-dev", ["moxi", "pytest", "pytest-xdist"], {}, {}),
}

ADD = "packages/projects/web/src/add.ts"
VIEWS = "packages/projects/web/src/views.ts"
ADDED_TEST = "packages/launcher/tests/test_browser_home_added.py"

PAGE_SOURCES = {
    ADD: 'import { row } from "./views.js";\nconst TAG = "moxi-projects-add";\n'
         'customElements.define(TAG, class extends HTMLElement {});\n'
         'new CustomEvent("moxi-projects-added", {});\nnew CustomEvent("moxi-ui-shell", {});\n',
    VIEWS: 'export const row = "Add project";\n',
    "packages/projects/web/src/card.ts":
        'import "./add.js";\nconst TAG = "moxi-projects-card";\n',
    "packages/projects/src/moxi_projects/web/client.js":
        'const a = "moxi-projects-add", c = "moxi-projects-card";\n',
    "packages/projects/src/moxi_projects/__init__.py": "",
    "packages/projects/src/moxi_projects/page.py": 'ROUTES = ("/api/list",)\nOPEN = ()\n',
    "packages/launcher/tests/test_browser_unrelated.py":
        BROWSER + "def test_it():\n    assert 'moxi-projects-added-later moxi-ui-shell'\n",
    "packages/launcher/tests/test_browser_card.py":
        BROWSER + "def test_it():\n    assert 'moxi-projects-card'\n",
    "packages/launcher/tests/test_browser_route.py":
        BROWSER + "from home_helper import opened\n\n\ndef test_it():\n    opened()\n",
    "packages/launcher/tests/home_helper.py": "def opened():\n    return '/m/projects/api/list'\n",
    "packages/launcher/tests/test_plain_add.py": "def test_it():\n    assert 'moxi-projects-add'\n",
}

ADDED = BROWSER + "def test_it():\n    assert 'moxi-projects-added'\n"


@pytest.fixture
def pages_repo(tmp_path):
    """A workspace where launcher's browser tests open projects' page, committed on main,
    with `work` checked out."""
    root = tmp_path / "r"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "maintenance.auto", "false")
    git(root, "config", "gc.auto", "0")
    write_workspace(root, PAGES)
    for path, text in PAGE_SOURCES.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    git(root, "switch", "-q", "-c", "work")
    return root


def test_a_changed_component_picks_the_browser_files_that_name_what_it_defines(pages_repo):
    # views.ts defines no name: add.ts imports it, and add.ts's own names stand for it.
    commit_file(pages_repo, ADDED_TEST, ADDED)
    git(pages_repo, "branch", "-f", "main", "HEAD")
    commit_file(pages_repo, VIEWS, 'export const row = "New project";\n')
    assert _picked(pages_repo) == [
        ("launcher", "tests/test_browser_home_added.py",
         ("projects via page moxi-projects-added",)),
    ]


@pytest.mark.parametrize("text, why", [
    # A changed line that names no route stands for the whole route.
    ('ROUTES = ("/api/list",)\nOPEN = (1,)\n', "page /m/projects/"),
    ('ROUTES = ("/api/list",)\nOPEN = ("/api/open",)\n', None),
    # A route the change takes out counts as one it puts in.
    ('ROUTES = ("/api/lists",)\nOPEN = ()\n', "page /m/projects/api/list"),
])
def test_a_changed_page_server_picks_the_files_that_open_a_changed_route(pages_repo, text, why):
    commit_file(pages_repo, "packages/projects/src/moxi_projects/page.py", text)
    found = [(file, reads) for _, file, reads in _picked(pages_repo)]
    if why is None:
        assert found == []
    else:
        assert ("tests/test_browser_route.py", (f"projects via {why}",)) in found


def test_a_page_source_with_names_of_its_own_stands_for_itself(pages_repo):
    # card.ts imports add.ts; add.ts defines names of its own, so card's are not taken.
    commit_file(pages_repo, ADD, PAGE_SOURCES[ADD] + "// changed\n")
    assert [file for _, file, _ in _picked(pages_repo)] == []
    commit_file(pages_repo, "packages/projects/web/src/card.ts",
                PAGE_SOURCES["packages/projects/web/src/card.ts"] + "// changed\n")
    assert [file for _, file, _ in _picked(pages_repo)] == ["tests/test_browser_card.py"]


def test_a_built_bundle_is_not_read_for_names(pages_repo):
    commit_file(pages_repo, "packages/projects/src/moxi_projects/web/client.js",
                'const c = "moxi-projects-card";\n')
    assert _picked(pages_repo) == []


def test_a_reader_test_main_holds_alone_ends_the_check_red_by_name(pages_repo, capsys):
    (pages_repo / ".git" / "info" / "exclude").write_text(".moxi-dev/\n")
    commit_file(pages_repo, ADD, PAGE_SOURCES[ADD] + "// the form asks for a folder\n")
    git(pages_repo, "switch", "-q", "main")
    commit_file(pages_repo, ADDED_TEST, ADDED)
    git(pages_repo, "switch", "-q", "work")
    runs = Runs()
    result = run_check(pages_repo, runs, base="main", target="main", with_dependents=False,
                       probe=lambda python, env: None)
    assert result.code == 1
    assert result.behind == ["launcher/tests/test_browser_home_added.py"]
    assert ("moxi-dev check: main holds launcher/tests/test_browser_home_added.py, which "
            "reads projects via page moxi-projects-added, and this tree lacks it; merge "
            "main, then check again\n") in capsys.readouterr().out
    assert "| behind: launcher/tests/test_browser_home_added.py |" in result.line()
    # Named before the first suite, it ends the check there: no suite runs.
    assert runs.suites() == []
    assert result.suites == [] and result.reader_suites == []
    assert "| no suites run |" in result.line()


def test_a_reader_test_main_gains_while_the_suites_run_is_named_after_them(pages_repo):
    (pages_repo / ".git" / "info" / "exclude").write_text(".moxi-dev/\n")
    commit_file(pages_repo, ADD, PAGE_SOURCES[ADD] + "// the form asks for a folder\n")
    git(pages_repo, "switch", "-q", "main")
    before = git(pages_repo, "rev-parse", "HEAD").strip()
    commit_file(pages_repo, ADDED_TEST, ADDED)
    moved = git(pages_repo, "rev-parse", "HEAD").strip()
    git(pages_repo, "reset", "-q", "--hard", before)
    git(pages_repo, "switch", "-q", "work")

    def moves_main(cmd, cwd):
        # main gains the reader test while the first suite runs.
        if "pytest" in cmd:
            git(pages_repo, "branch", "-f", "main", moved)
        return False

    runs = Runs({moves_main: 0})
    result = run_check(pages_repo, runs, base="main", target="main", with_dependents=False,
                       probe=lambda python, env: None)
    assert runs.suites() != []
    assert result.code == 1
    assert result.behind == ["launcher/tests/test_browser_home_added.py"]
    # No test runs out of main's tree: no session runs the file this tree lacks.
    assert not [cmd for cmd, _, _ in runs.calls
                if str(Path("tests", "test_browser_home_added.py")) in cmd]


def test_an_older_form_here_is_named_and_one_changed_here_is_not(pages_repo):
    commit_file(pages_repo, ADDED_TEST, ADDED)
    git(pages_repo, "branch", "-f", "main", "HEAD")
    commit_file(pages_repo, ADD, PAGE_SOURCES[ADD] + "// changed\n")
    git(pages_repo, "switch", "-q", "main")
    commit_file(pages_repo, ADDED_TEST, ADDED + "# a step more\n")
    git(pages_repo, "switch", "-q", "work")
    packages = check.load_workspace(pages_repo)
    changed = check.changed_paths(pages_repo, "main")
    touched = check.pick(packages, changed, with_dependents=False)
    found, why = page_readers.behind(pages_repo, packages, touched, changed, base="main")
    assert why is None
    assert [(one.file, one.is_older) for one in found] == [
        ("tests/test_browser_home_added.py", True)]
    assert "holds an older form of it" in found[0].said("main")
    commit_file(pages_repo, ADDED_TEST, ADDED + "# changed here too\n")
    found, _ = page_readers.behind(pages_repo, packages, touched,
                                   check.changed_paths(pages_repo, "main"), base="main")
    assert found == ()


def test_a_tip_that_cant_be_read_is_said_and_fails_nothing(pages_repo):
    commit_file(pages_repo, ADD, PAGE_SOURCES[ADD] + "// changed\n")
    packages = check.load_workspace(pages_repo)
    changed = check.changed_paths(pages_repo, "main")
    found, why = page_readers.behind(pages_repo, packages, [], changed, base="main",
                                     target="gone")
    assert found == () and why == "gone names no commit here"


def test_pick_says_a_reader_test_main_holds_alone_on_stderr(pages_repo, monkeypatch, capsys):
    commit_file(pages_repo, ADD, PAGE_SOURCES[ADD] + "// changed\n")
    git(pages_repo, "switch", "-q", "main")
    commit_file(pages_repo, ADDED_TEST, ADDED)
    git(pages_repo, "switch", "-q", "work")
    monkeypatch.chdir(pages_repo)
    assert check.main(["--pick"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["readers"] == []
    assert captured.err.splitlines() == [
        "moxi-dev check: main holds launcher/tests/test_browser_home_added.py, which reads "
        "projects via page moxi-projects-added, and this tree lacks it; merge main, then "
        "check again"]
