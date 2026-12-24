import subprocess
import weakref
from pathlib import Path

import pytest

from moxi import git as moxi_git
from moxi_dev import gitcalls, rename


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, text=True).stdout


def repo(tmp_path, files):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "test@example.invalid")
    git(root, "config", "user.name", "Test")
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    return root


def table(tmp_path, *rows):
    path = tmp_path / "renames.tsv"
    path.write_text("# rows\n" + "".join("\t".join(row) + "\n" for row in rows))
    return path


def row(path, scope, kind, old, new, package="p"):
    return package, path, scope, kind, old, new


def test_name_resolves_aliases_imports_reexports_and_special_strings(tmp_path):
    root = repo(tmp_path, {
        "packages/p/src/p/impl.py": '''
def old(value):
    """Call `old()`."""
    return value
''',
        "packages/p/src/p/api.py": '''
from .impl import old
__all__ = ["old"]
def __getattr__(name):
    if name == "old":
        return old
''',
        "packages/q/src/q/use.py": '''
import p.impl as impl
from p.impl import old as direct
from p.api import old
a = impl.old(1)
b = direct(2)
c = old(3)
''',
    })
    path = "packages/p/src/p/impl.py"
    renames = table(tmp_path, row(path, "-", "name", "old", "fresh"))
    assert rename.run(root, renames) == 0
    assert "def fresh" in (root / path).read_text()
    assert "`fresh()`" in (root / path).read_text()
    assert 'from .impl import fresh' in (root / "packages/p/src/p/api.py").read_text()
    assert '__all__ = ["fresh"]' in (root / "packages/p/src/p/api.py").read_text()
    use = (root / "packages/q/src/q/use.py").read_text()
    assert "impl.fresh(1)" in use and "direct(2)" in use and "fresh(3)" in use
    before = {p: (root / p).read_text() for p in (path, "packages/p/src/p/api.py",
                                                  "packages/q/src/q/use.py")}
    assert rename.run(root, renames) == 0
    assert before == {p: (root / p).read_text() for p in before}


def test_rows_report_to_apply_applied_and_not_here_before_editing(tmp_path, capsys):
    root = repo(tmp_path, {"packages/p/src/p/x.py": "old = 1\ndone = 2\n"})
    renames = table(
        tmp_path,
        row("packages/p/src/p/x.py", "-", "name", "old", "new"),
        row("packages/p/src/p/x.py", "-", "name", "before", "done"),
        row("packages/p/src/p/x.py", "-", "name", "gone", "absent"),
    )
    assert rename.run(root, renames, dry_run=True) == 0
    assert "1 to apply, 1 applied, 1 not here" in capsys.readouterr().out
    assert (root / "packages/p/src/p/x.py").read_text() == "old = 1\ndone = 2\n"


def test_name_row_renames_an_exception_alias_and_its_reads(tmp_path):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: '''
def read():
    try:
        return open("missing")
    except OSError as error:
        return str(error)
'''})
    renames = table(tmp_path, row(path, "read", "name", "error", "exc"))

    assert rename.run(root, renames) == 0
    text = (root / path).read_text()
    assert "except OSError as exc:" in text
    assert "return str(exc)" in text


def test_use_changes_one_exact_line_and_keep_covers_an_unrelated_old_name(tmp_path):
    source = "def fresh():\n    pass\nold()\noutside.old()\n"
    root = repo(tmp_path, {"packages/p/src/p/x.py": source})
    renames = table(
        tmp_path,
        row("packages/p/src/p/x.py", "-", "name", "old", "fresh"),
        row("packages/p/src/p/x.py", "old()", "use", "old", "fresh"),
        row("packages/p/src/p/x.py", "outside.old()", "keep", "old", "fresh"),
    )
    assert rename.run(root, renames) == 0
    text = (root / "packages/p/src/p/x.py").read_text()
    assert "fresh()\noutside.old()" in text
    assert rename.run(root, renames) == 0


def test_each_leftover_kind_is_reported(tmp_path, capsys):
    root = repo(tmp_path, {
        "packages/p/src/p/x.py": '''
def fresh(timeout):
    pass
thing.fresh(timeout=1)
old()
thing.old
lookup = "old"
''',
        "packages/q/src/q/note.py": "import p.x\n# `old`\n",
    })
    renames = table(tmp_path,
                    row("packages/p/src/p/x.py", "-", "name", "old", "fresh"),
                    row("packages/p/src/p/x.py", "fresh", "name", "timeout", "timeout_s"))
    assert rename.run(root, renames, dry_run=True) == 1
    out = capsys.readouterr().out
    for phrase in ("unresolved call still passes keyword", "unresolved call still uses",
                   "unresolved attribute", "string lookup", "comment still cites"):
        assert phrase in out


def test_a_keyword_is_a_leftover_only_on_a_call_by_its_function_name(tmp_path, capsys):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: '''
def fn(wait):
    return wait
class Base:
    def __init__(self, wait):
        self.wait_s = wait
class Child(Base):
    def __init__(self):
        super().__init__(wait=1)
other.fn(wait=2)
parser.add(wait=3)
'''})
    renames = table(tmp_path, row(path, "fn", "name", "wait", "wait_s"),
                    row(path, "Base.__init__", "name", "wait", "wait_s"))
    assert rename.run(root, renames, dry_run=True) == 1
    out = capsys.readouterr().out
    assert f"{path}:9: unresolved call still passes keyword 'wait'" in out
    assert f"{path}:10: unresolved call still passes keyword 'wait'" in out
    assert f"{path}:11:" not in out


def test_a_builtin_call_is_a_leftover_only_where_the_name_can_be_the_row_s(tmp_path,
                                                                           capsys):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {
        path: "def put(value):\n    return value\nset()\n",
        "packages/p/src/p/y.py": "items = set()\n",
        "packages/p/src/p/z.py": "def go(load):\n    set = load()\n    return set(1)\n",
    })
    renames = table(tmp_path, row(path, "-", "name", "set", "put"))
    assert rename.run(root, renames, dry_run=True) == 1
    out = capsys.readouterr().out
    assert f"{path}:3: unresolved call still uses 'set'" in out
    assert "packages/p/src/p/z.py:3: unresolved call still uses 'set'" in out
    assert "y.py" not in out


def test_a_row_whose_scope_is_gone_reports_no_leftover(tmp_path, capsys):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: "def fresh(folder_dir):\n    return folder_dir\n"
                                 "name = 'folder'\n"})
    renames = table(tmp_path, row(path, "stale", "name", "folder", "folder_dir"))
    assert rename.run(root, renames, dry_run=True) == 0
    assert "0 leftovers" in capsys.readouterr().out


def test_a_row_reports_leftovers_only_where_a_use_could_reach_it(tmp_path, capsys):
    path, fake = "packages/p/src/p/impl.py", "packages/p/tests/test_fake.py"
    root = repo(tmp_path, {
        path: "def fresh():\n    return 1\n",
        "packages/p/src/p/__init__.py": "",
        "packages/p/src/p/api/__init__.py": "from p.impl import fresh\n",
        fake: "def send(message, *, fail=False):\n    return message\nlink.send(1, 2)\n",
        "packages/q/src/q/dotted.py": "import p.impl\nvalue = p.impl.old\n",
        "packages/r/src/r/via.py": "import p.api\np.api.old()\n",
        "packages/s/src/s/far.py": "link.old()\nlink.send(1, 2)\n# `old`\n",
    })
    renames = table(tmp_path, row(path, "-", "name", "old", "fresh"),
                    row(fake, "send", "kwonly", "fail", "fail"))
    assert rename.run(root, renames, dry_run=True) == 1
    out = capsys.readouterr().out
    assert f"{fake}:3: unresolved send call still passes parameter 'fail' by position" in out
    assert "packages/q/src/q/dotted.py:2: unresolved attribute still uses 'old'" in out
    assert "packages/r/src/r/via.py:2: unresolved call still uses 'old'" in out
    assert "packages/s/" not in out


def test_kwonly_constructor_rewrites_resolved_calls_and_flags_unresolved_ones(tmp_path,
                                                                              capsys):
    root = repo(tmp_path, {
        "packages/p/src/p/model.py": '''
class Cls:
    def __init__(self, value, dim):
        self.value = value
        self.dim = dim
good = Cls(1, 2)
''',
        "packages/q/src/q/use.py": "from p.model import Cls\nother = Cls(3, 4)\n",
        "packages/q/src/q/unknown.py": "import p.model\ndef f(Cls):\n    return Cls(5, 6)\n",
    })
    renames = table(tmp_path,
                    row("packages/p/src/p/model.py", "Cls.__init__", "kwonly", "dim", "dim"))
    assert rename.run(root, renames, dry_run=True) == 1
    assert "unresolved Cls call" in capsys.readouterr().out
    keep = row("packages/q/src/q/unknown.py", "return Cls(5, 6)", "keep", "dim", "dim")
    renames = table(tmp_path,
                    row("packages/p/src/p/model.py", "Cls.__init__", "kwonly", "dim", "dim"),
                    keep)
    assert rename.run(root, renames) == 0
    assert "*, dim" in (root / "packages/p/src/p/model.py").read_text()
    assert "Cls(1, dim=2)" in (root / "packages/p/src/p/model.py").read_text()
    assert "Cls(3, dim=4)" in (root / "packages/q/src/q/use.py").read_text()


def test_a_local_bound_from_a_resolved_class_reaches_its_method(tmp_path):
    root = repo(tmp_path, {
        "packages/p/src/p/client.py": '''
class Client:
    def call(self, timeout):
        return timeout
def use():
    client = Client()
    return client.call(timeout=1)
''',
    })
    renames = table(tmp_path,
                    row("packages/p/src/p/client.py", "Client.call", "name",
                        "timeout", "timeout_s"))
    assert rename.run(root, renames) == 0
    text = (root / "packages/p/src/p/client.py").read_text()
    assert "def call(self, timeout_s)" in text
    assert "client.call(timeout_s=1)" in text


def test_external_resolved_keywords_are_neither_changed_nor_leftovers(tmp_path):
    root = repo(tmp_path, {
        "packages/p/src/p/x.py": "import subprocess\ndef fresh(timeout): pass\nsubprocess.run([], timeout=1)\n",
    })
    renames = table(tmp_path,
                    row("packages/p/src/p/x.py", "fresh", "name", "timeout", "timeout_s"))
    assert rename.run(root, renames) == 0
    assert "subprocess.run([], timeout=1)" in (root / "packages/p/src/p/x.py").read_text()


def test_main_comparison_reports_a_move_and_a_row_at_the_new_place_clears_it(tmp_path,
                                                                             capsys):
    path = "packages/p/src/p/old.py"
    root = repo(tmp_path, {path: "def new(value):\n    return value\n"})
    main_ref = git(root, "rev-parse", "HEAD").strip()
    (root / path).unlink()
    moved = root / "packages/p/src/p/moved.py"
    moved.write_text("def old(value):\n    return value\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "move")
    original = row(path, "-", "name", "old", "new")
    renames = table(tmp_path, original)
    assert rename.run(root, renames, dry_run=True, main_ref=main_ref) == 1
    out = capsys.readouterr().out
    # The row's file is gone: the row is dead, and the comparison finds where it went.
    assert "moved here" in out and f"dead: renames.tsv row 2: {path} name" in out
    clearing = row("packages/p/src/p/moved.py", "-", "name", "old", "new")
    renames = table(tmp_path, original, clearing)
    assert rename.run(root, renames, dry_run=True, main_ref=main_ref) == 0


def test_each_reading_of_the_tree_is_let_go_before_the_next_is_built(tmp_path, monkeypatch):
    path = "packages/p/src/p/impl.py"
    root = repo(tmp_path, {path: "def old(value):\n    return value\n",
                           "packages/q/src/q/use.py": "from p.impl import old\nold(1)\n"})
    main_ref = git(root, "rev-parse", "HEAD").strip()
    rows = rename.read_table(table(tmp_path, row(path, "-", "name", "old", "fresh")))
    made: list[weakref.ref] = []
    alive_when_built: list[int] = []
    build = rename.Project.__init__

    def counted(self, *args, **kwargs):
        alive_when_built.append(sum(ref() is not None for ref in made))
        made.append(weakref.ref(self))
        build(self, *args, **kwargs)

    monkeypatch.setattr(rename.Project, "__init__", counted)
    reading = rename.read(root, rows, main_ref=main_ref)
    assert reading.states == ["to apply"] and "def fresh" in reading.texts[path]
    # The first reading, the one after the row applies, main's and the one leftovers
    # are read from.
    assert len(made) == 4
    assert alive_when_built == [0, 0, 0, 0]


def test_main_comparison_says_when_it_did_not_run(tmp_path, capsys):
    root = repo(tmp_path, {"packages/p/src/p/x.py": "pass\n"})
    renames = table(tmp_path)
    assert rename.run(root, renames, dry_run=True) == 0
    assert "comparison with main did not run" in capsys.readouterr().out
    git(root, "checkout", "--orphan", "other")
    git(root, "commit", "-q", "-m", "apart")
    other = git(root, "rev-parse", "main").strip()
    assert rename.run(root, renames, dry_run=True, main_ref=other) == 0
    assert "not an ancestor" in capsys.readouterr().out


def test_main_is_read_as_the_work_tree_is_whatever_its_line_ends_and_bytes(tmp_path):
    root = repo(tmp_path, {"packages/p/src/p/x.py": "pass\n"})
    git(root, "config", "core.autocrlf", "false")
    source = root / "packages/p/src/p"
    (source / "crlf.py").write_bytes('NAME = "é"\r\n\r\ndef one():\r\n    pass\r\n'.encode())
    (source / "latin.py").write_bytes(b'NAME = "\xe9"\n')
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "more")
    here = rename.Project(root)
    main = rename._ref_project(root, "HEAD", ())
    assert set(main.sources) == {"packages/p/src/p/x.py", "packages/p/src/p/crlf.py"}
    assert {path: source.text for path, source in main.sources.items()} == {
        path: source.text for path, source in here.sources.items()}


def test_main_is_read_with_its_names_outside_ascii_and_without_its_submodules(tmp_path):
    root = repo(tmp_path, {"packages/p/src/p/x.py": "pass\n",
                           "packages/p/src/p/caf\u00e9.py": "pass\n"})
    here = rename.Project(root)
    assert len(here.sources) == 2
    head = git(root, "rev-parse", "HEAD").strip()
    git(root, "update-index", "--add", "--cacheinfo",
        f"160000,{head[::-1]},packages/p/src/p/sub.py")
    git(root, "commit", "-q", "-m", "a submodule whose commit is not here")
    assert set(rename._ref_project(root, "HEAD", ()).sources) == set(here.sources)


def test_a_file_of_main_git_cannot_give_is_an_error(tmp_path, capsys):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: "def new():\n    pass\n"})
    blob = git(root, "rev-parse", f"HEAD:{path}").strip()
    (root / path).write_text("def old():\n    pass\n", encoding="utf-8")
    git(root, "commit", "-q", "-a", "-m", "back to old")
    renames = table(tmp_path, row(path, "-", "name", "old", "new"))
    arguments = ["--table", str(renames), "--dry-run", "--main", "HEAD~1", str(root)]
    assert rename.main(arguments) == 0
    capsys.readouterr()
    held = root / ".git/objects" / blob[:2] / blob[2:]
    held.chmod(0o600)  # git keeps it read-only, and Windows removes no such file
    held.unlink()
    assert rename.main(arguments) == 2
    said = capsys.readouterr()
    assert path in said.err and "compared" not in said.out


def test_a_main_ref_git_cannot_read_is_an_error_and_not_a_missing_ancestor(tmp_path, capsys):
    root = repo(tmp_path, {"packages/p/src/p/x.py": "pass\n"})
    renames = table(tmp_path)
    assert rename.main(["--table", str(renames), "--dry-run", "--main", "no-such-ref",
                        str(root)]) == 2
    said = capsys.readouterr()
    assert "no-such-ref" in said.err and "ancestor" not in said.out + said.err


def test_the_command_tells_no_checkout_from_a_git_without_an_answer(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    renames = table(tmp_path)

    def said(root) -> str:
        assert rename.main(["--table", str(renames), "--dry-run", str(root)]) == 2
        return capsys.readouterr().err

    plain = tmp_path / "plain"
    plain.mkdir()
    assert said(plain) == f"moxi-dev rename: {plain} is not in a git checkout\n"
    assert "not in a git checkout" not in said(tmp_path / "gone")
    root = repo(tmp_path, {"packages/p/src/p/x.py": "pass\n"})
    monkeypatch.setattr(gitcalls, "TIMEOUT_S", 0)
    assert said(root) == "moxi-dev rename: git gave no answer in 0 seconds\n"


@pytest.mark.parametrize("command", ["merge-base", "show"])
def test_a_comparison_git_gave_no_answer_for_is_an_error(tmp_path, monkeypatch, command):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: "def old():\n    pass\n"})
    rows = rename.read_table(table(tmp_path, row(path, "-", "name", "old", "new")))
    ask = gitcalls.ask

    def silent(root, *args, **options):
        if args[0] == command:
            return moxi_git.Answer(("git", *args), moxi_git.TIMED_OUT, None, b"", b"", 600.0)
        return ask(root, *args, **options)

    monkeypatch.setattr(gitcalls, "ask", silent)
    with pytest.raises(rename.RenameError, match="git gave no answer in 600 seconds"):
        rename.applied_on_main(root, rows, "main")


def test_removed_scope_keep_form_is_already_applied(tmp_path):
    root = repo(tmp_path, {"packages/p/src/p/x.py": "pass\n"})
    renames = table(tmp_path,
                    row("-", "removed:p.x:gone", "keep", "old", "new"))
    project = rename.Project(root)
    assert rename.state(project, rename.read_table(renames)[0]) == "applied"


def test_a_field_row_renames_constructor_keywords_and_self_reads(tmp_path):
    root = repo(tmp_path, {
        "packages/p/src/p/model.py": '''
from dataclasses import dataclass
@dataclass
class Clock:
    age_seconds: float = 0.0
    def older(self):
        return self.age_seconds + 1
''',
        "packages/p/src/p/use.py": "from p.model import Clock\nmade = Clock(age_seconds=3)\n",
    })
    renames = table(tmp_path,
                    row("packages/p/src/p/model.py", "Clock", "name", "age_seconds", "age_s"))
    assert rename.run(root, renames) == 0
    model = (root / "packages/p/src/p/model.py").read_text()
    assert "    age_s: float" in model and "self.age_s + 1" in model
    assert "Clock(age_s=3)" in (root / "packages/p/src/p/use.py").read_text()


def test_kwonly_names_every_later_positional_argument_and_drops_the_old_star(tmp_path):
    root = repo(tmp_path, {
        "packages/p/src/p/git.py": '''
def changes(root, staged=True, rng=None, *, paths=()):
    return root
''',
        "packages/p/src/p/use.py": "from p.git import changes\nchanges('.', False, 'a..b')\n",
    })
    renames = table(tmp_path,
                    row("packages/p/src/p/git.py", "changes", "kwonly", "staged", "staged"))
    assert rename.run(root, renames) == 0
    text = (root / "packages/p/src/p/git.py").read_text()
    assert "def changes(root, *, staged=True, rng=None, paths=()):" in text
    assert "changes('.', staged=False, rng='a..b')" in (
        root / "packages/p/src/p/use.py").read_text()


def test_all_strings_change_only_inside_all(tmp_path):
    root = repo(tmp_path, {"packages/p/src/p/paths.py": '''
HOME = "P_HOME"
LOCATORS = ("HOME", "DATA_HOME")
__all__ = ["HOME", "LOCATORS"]
'''})
    renames = table(tmp_path, row("packages/p/src/p/paths.py", "-", "name", "HOME", "HOME_ENV"),
                    row("packages/p/src/p/paths.py", 'LOCATORS = ("HOME", "DATA_HOME")',
                        "keep", "HOME", "HOME"))
    assert rename.run(root, renames) == 0
    text = (root / "packages/p/src/p/paths.py").read_text()
    assert 'LOCATORS = ("HOME", "DATA_HOME")' in text and '__all__ = ["HOME_ENV",' in text


def test_a_parameter_cite_changes_only_inside_its_function(tmp_path, capsys):
    root = repo(tmp_path, {"packages/p/src/p/x.py": '''
"""`run` waits `timeout` seconds."""
def run(timeout=1):
    """Give up after `timeout` seconds."""
def other(timeout=2):
    """Its own `timeout`."""
'''})
    renames = table(tmp_path, row("packages/p/src/p/x.py", "run", "name", "timeout", "timeout_s"))
    assert rename.run(root, renames) == 1
    text = (root / "packages/p/src/p/x.py").read_text()
    assert "after `timeout_s` seconds" in text and "Its own `timeout`" in text
    assert "waits `timeout` seconds" in text
    assert "x.py:2: comment still cites 'timeout'" in capsys.readouterr().out


def test_a_keep_row_stops_a_cite_rewrite_on_its_line(tmp_path):
    root = repo(tmp_path, {"packages/p/src/p/paths.py": '''
"""The home is `HOME`, or `HOME`'s value."""
HOME = "P_HOME"
x = HOME
'''})
    renames = table(tmp_path, row("packages/p/src/p/paths.py", "-", "name", "HOME", "HOME_ENV"),
                    row("packages/p/src/p/paths.py", '"""The home is `HOME`, or `HOME`\'s value."""',
                        "keep", "HOME", "HOME"))
    assert rename.run(root, renames) == 0
    text = (root / "packages/p/src/p/paths.py").read_text()
    assert "The home is `HOME`" in text and "x = HOME_ENV" in text


def test_an_instance_attribute_chain_is_unresolved_and_a_parameter_is_never_one(tmp_path,
                                                                                capsys):
    root = repo(tmp_path, {"packages/p/src/p/x.py": '''
class Holder:
    def __init__(self):
        self.inner = object()
    def read(self):
        return self.inner.marker
marker = 1
def fn(wait=1):
    return wait
thing.wait
thing.wait()
'''})
    renames = table(tmp_path, row("packages/p/src/p/x.py", "-", "name", "marker", "mark"),
                    row("packages/p/src/p/x.py", "fn", "name", "wait", "wait_s"))
    assert rename.run(root, renames, dry_run=True) == 1
    out = capsys.readouterr().out
    assert "x.py:6: unresolved attribute still uses 'marker'" in out
    assert "'wait'" not in out


def test_a_run_that_would_not_parse_writes_nothing(tmp_path):
    source = "def fn(wait=1):\n    return wait\n"
    root = repo(tmp_path, {"packages/p/src/p/x.py": source})
    renames = table(tmp_path, row("packages/p/src/p/x.py", "fn", "name", "wait", "class"))
    try:
        rename.run(root, renames)
    except rename.RenameError as exc:
        assert "would not parse" in str(exc)
    else:
        raise AssertionError("the run did not refuse")
    assert (root / "packages/p/src/p/x.py").read_text() == source


def test_a_lazy_reexport_table_resolves_and_tests_are_read(tmp_path):
    root = repo(tmp_path, {
        "packages/p/src/p/__init__.py": '''
_LAZY = {"connect": "_client", **dict.fromkeys(("Client",), "_client")}
def __getattr__(name):
    import importlib
    return getattr(importlib.import_module(f"{__name__}.{_LAZY[name]}"), name)
''',
        "packages/p/src/p/_client.py": "def connect(address, timeout=1):\n    return address\n",
        "packages/q/src/q/use.py": "import p\np.connect('a', timeout=2)\n",
        "packages/q/tests/test_use.py": "from p import connect\nconnect('b', timeout=3)\n",
    })
    renames = table(tmp_path, row("packages/p/src/p/_client.py", "connect", "name", "timeout",
                                  "timeout_s"))
    assert rename.run(root, renames) == 0
    assert "p.connect('a', timeout_s=2)" in (root / "packages/q/src/q/use.py").read_text()
    assert "connect('b', timeout_s=3)" in (root / "packages/q/tests/test_use.py").read_text()


def test_use_rows_on_one_line_apply_together_and_keep_covers_a_later_keyword_line(tmp_path,
                                                                                  capsys):
    root = repo(tmp_path, {
        "packages/p/src/p/x.py": "def fn(wait=1, timeout=1):\n    return wait\n",
        "packages/q/src/q/use.py": '''
import p.x
fn = load()
fn(wait=1, timeout=2) or other.wait
other.fn(1,
         timeout=3)
''',
    })
    line = "fn(wait=1, timeout=2) or other.wait"
    uses = (row("packages/p/src/p/x.py", "fn", "name", "wait", "wait_s"),
            row("packages/p/src/p/x.py", "fn", "name", "timeout", "timeout_s"),
            row("packages/q/src/q/use.py", line, "use", "wait=", "wait_s="),
            row("packages/q/src/q/use.py", line, "use", "timeout=", "timeout_s="))
    renames = table(tmp_path, *uses,
                    row("packages/q/src/q/use.py", "timeout=3)", "keep", "timeout", "timeout"))
    assert rename.run(root, renames) == 0
    text = (root / "packages/q/src/q/use.py").read_text()
    assert "fn(wait_s=1, timeout_s=2) or other.wait" in text and "timeout=3)" in text
    assert rename.run(root, renames, dry_run=True) == 0
    assert "0 to apply, 5 applied, 0 not here" in capsys.readouterr().out
    assert rename.run(root, table(tmp_path, *uses), dry_run=True) == 1
    assert ("packages/q/src/q/use.py:6: unresolved call still passes keyword 'timeout'"
            in capsys.readouterr().out)


def test_a_keep_row_on_a_line_a_use_row_changes_stays_applied(tmp_path, capsys):
    root = repo(tmp_path, {
        "packages/p/src/p/x.py": "def fn(type=1):\n    return type\n",
        "packages/q/src/q/use.py": 'parse.add("--wait", type=float)\n',
    })
    line = 'parse.add("--wait", type=float)'
    renames = table(tmp_path,
                    row("packages/p/src/p/x.py", "fn", "name", "type", "kind"),
                    row("packages/q/src/q/use.py", line, "keep", "type", "type"),
                    row("packages/q/src/q/use.py", line, "use", '"--wait"', '"--wait-s"'))
    assert rename.run(root, renames) == 0
    assert (root / "packages/q/src/q/use.py").read_text() == \
        'parse.add("--wait-s", type=float)\n'
    capsys.readouterr()
    assert rename.run(root, renames, dry_run=True) == 0
    assert "0 to apply, 3 applied, 0 not here" in capsys.readouterr().out



REFUSED = {
    "new-name-already-local": ('''
def launch(req, environ=None):
    env = build(req)
    return send(env, environ)
''', ("launch", "environ", "env"), "'env' is already bound or read in launch"),
    "nested-lambda-and-def": ('''
def run(timeout=1):
    pick = lambda timeout: timeout * 2
    return pick(3) + timeout
''', ("run", "timeout", "timeout_s"), "a scope inside run has its own 'timeout'"),
    "module-name-and-function-local": ('''
HOME = "P_HOME"
def read(env):
    HOME = env.get("X")
    return HOME
''', ("-", "HOME", "HOME_ENV"), "'HOME' is also a local of a function there"),
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_a_row_that_would_change_what_a_token_means_is_refused(tmp_path, capsys, case):
    text, (scope, old, new), why = REFUSED[case]
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: text})
    assert rename.run(root, table(tmp_path, row(path, scope, "name", old, new))) == 2
    out = capsys.readouterr().out
    assert f"row 2 ({path} {scope} {old} -> {new}): {path}:" in out and why in out
    assert (root / path).read_text() == text


def test_a_local_renamed_out_of_a_parameters_way_applies_with_it(tmp_path):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: '''
def launch(req, environ=None):
    """Sends `env`, built from `req`."""
    env = build(req)
    return send(env, environ)
'''})
    renames = table(tmp_path, row(path, "launch", "name", "environ", "env"),
                    row(path, "launch", "name", "env", "launch_env"))
    assert rename.run(root, renames) == 0
    text = (root / path).read_text()
    assert "def launch(req, env=None):" in text and "launch_env = build(req)" in text
    assert "send(launch_env, env)" in text and "`launch_env`" in text
    assert rename.run(root, renames, dry_run=True) == 0


def test_submodule_in_function_and_package_relative_imports_resolve(tmp_path):
    root = repo(tmp_path, {
        "packages/p/src/p/__init__.py": "from .impl import old\n",
        "packages/p/src/p/impl.py": "def old(value):\n    return value\n",
        "packages/q/src/q/use.py": '''
from p import impl
a = impl.old(1)
def late():
    from p.impl import old
    return old(2)
''',
    })
    renames = table(tmp_path, row("packages/p/src/p/impl.py", "-", "name", "old", "fresh"))
    assert rename.run(root, renames) == 0
    assert (root / "packages/p/src/p/__init__.py").read_text() == "from .impl import fresh\n"
    use = (root / "packages/q/src/q/use.py").read_text()
    assert "a = impl.fresh(1)" in use
    assert "from p.impl import fresh\n    return fresh(2)" in use


def test_a_parameter_row_leaves_self_attributes_and_reads_its_state_from_the_signature(
        tmp_path, capsys):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: '''
class Waiter:
    def __init__(self, timeout):
        self.timeout = timeout
    def left(self):
        return self.timeout
'''})
    renames = table(tmp_path, row(path, "Waiter.__init__", "name", "timeout", "timeout_s"))
    assert rename.run(root, renames) == 0
    text = (root / path).read_text()
    assert "def __init__(self, timeout_s):" in text
    assert "self.timeout = timeout_s" in text and "return self.timeout\n" in text
    capsys.readouterr()
    # The attribute still stores the old name; the row is applied all the same.
    assert rename.run(root, renames, dry_run=True) == 0
    assert "0 to apply, 1 applied, 0 not here" in capsys.readouterr().out


def test_a_parameter_cite_is_listed_only_in_its_own_file(tmp_path, capsys):
    root = repo(tmp_path, {
        "packages/p/src/p/x.py": '''
"""`run` waits `timeout` seconds."""
def run(timeout=1):
    """Give up after `timeout` seconds."""
''',
        "packages/q/src/q/y.py": '''
# `timeout` here is wait's own.
def wait(timeout=2):
    return timeout
''',
    })
    renames = table(tmp_path, row("packages/p/src/p/x.py", "run", "name", "timeout", "timeout_s"))
    assert rename.run(root, renames) == 1
    out = capsys.readouterr().out
    assert "x.py:2: comment still cites 'timeout'" in out
    assert "y.py" not in out and "1 leftovers" in out
    assert "`timeout` here is wait's own" in (root / "packages/q/src/q/y.py").read_text()


def test_a_use_row_changes_every_match_on_its_line_and_stops_at_a_word_end(tmp_path,
                                                                            capsys):
    path = "packages/q/src/q/use.py"
    line = "both = clock.wait + clock.wait * clock.wait_more + wait"
    root = repo(tmp_path, {path: f"{line}\n"})
    renames = table(tmp_path, row(path, line, "use", "clock.wait", "clock.wait_s"))
    assert rename.run(root, renames) == 0
    assert (root / path).read_text() == \
        "both = clock.wait_s + clock.wait_s * clock.wait_more + wait\n"
    capsys.readouterr()
    assert rename.run(root, renames, dry_run=True) == 0
    assert "0 to apply, 1 applied, 0 not here" in capsys.readouterr().out


def test_a_kwonly_call_with_a_star_at_or_before_its_position_is_a_leftover(tmp_path, capsys):
    root = repo(tmp_path, {
        "packages/p/src/p/git.py": "def changes(root, staged=True, rng=None):\n    return root\n",
        "packages/p/src/p/use.py": '''
from p.git import changes
rest = [False]
changes('.', *rest)
changes(*rest)
changes('.', False)
''',
    })
    renames = table(tmp_path,
                    row("packages/p/src/p/git.py", "changes", "kwonly", "staged", "staged"))
    assert rename.run(root, renames) == 1
    out = capsys.readouterr().out
    message = "changes call passes a starred argument that may reach keyword-only 'staged'"
    assert f"use.py:4: {message}" in out and f"use.py:5: {message}" in out
    assert "2 leftovers" in out
    use = (root / "packages/p/src/p/use.py").read_text()
    assert "changes('.', *rest)\nchanges(*rest)\n" in use
    assert "changes('.', staged=False)" in use


def test_a_row_that_applies_only_after_another_has_applies_in_a_later_pass(tmp_path, capsys):
    path = "packages/p/tests/test_page.py"
    root = repo(tmp_path, {path: '''
import pytest
@pytest.fixture
def folder(tmp_path):
    return tmp_path
@pytest.fixture
def page(folder):
    return folder
def outer(items):
    try:
        return items[0]
    except IndexError as e:
        def inner(e):
            return e
        return inner(e)
'''})
    renames = table(tmp_path,
                    row(path, "-", "name", "folder", "work_dir_fixture"),
                    row(path, "outer", "name", "e", "exc"),
                    row(path, "outer.inner", "name", "e", "err"),
                    row(path, "page", "name", "folder", "work_dir"))
    assert rename.run(root, renames) == 0
    text = (root / path).read_text()
    assert "def work_dir_fixture(tmp_path):" in text
    assert "def page(work_dir):\n    return work_dir\n" in text
    assert "except IndexError as exc:" in text and "return inner(exc)" in text
    assert "def inner(err):\n            return err\n" in text
    capsys.readouterr()
    assert rename.run(root, renames, dry_run=True) == 0
    assert "0 to apply, 4 applied, 0 not here" in capsys.readouterr().out


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_a_chain_in_one_scope_applies_in_either_table_order_and_reads_applied(
        tmp_path, capsys, order):
    path = "packages/p/tests/test_stop.py"
    root = repo(tmp_path, {path: '''
def test_stops():
    stopped = run()
    record = []
    record.append(stopped)
    assert record == [stopped]
'''})
    chain = [row(path, "test_stops", "name", "stopped", "acted"),
             row(path, "test_stops", "name", "record", "stopped")]
    renames = table(tmp_path, *(chain[index] for index in order))
    assert rename.run(root, renames) == 0
    assert (root / path).read_text() == '''
def test_stops():
    acted = run()
    stopped = []
    stopped.append(acted)
    assert stopped == [acted]
'''
    capsys.readouterr()
    assert rename.run(root, renames) == 0
    assert "0 to apply, 2 applied, 0 not here" in capsys.readouterr().out
    assert "acted = run()\n    stopped = []" in (root / path).read_text()


def test_a_nested_scope_that_binds_the_new_name_itself_is_no_collision(tmp_path):
    path = "packages/p/src/p/doc.py"
    texts = {
        "before": '''
def types(text):
    def bad(at, why):
        return f"{at}: {why}"
    for at, char in enumerate(text):
        if char == "!":
            return bad(at, "bang")
''',
        # The nested function's row has applied already, the outer one's not yet.
        "half": '''
def types(text):
    def bad(position, why):
        return f"{position}: {why}"
    for at, char in enumerate(text):
        if char == "!":
            return bad(at, "bang")
''',
    }
    for name, text in texts.items():
        (tmp_path / name).mkdir()
        root = repo(tmp_path / name, {path: text})
        renames = table(tmp_path / name,
                        row(path, "types", "name", "at", "position"),
                        row(path, "types.bad", "name", "at", "position"))
        assert rename.run(root, renames) == 0, name
        out = (root / path).read_text()
        assert "for position, char in enumerate(text):" in out
        assert 'return bad(position, "bang")' in out
        assert 'def bad(position, why):\n        return f"{position}: {why}"' in out


def test_a_nested_scope_that_reads_the_outer_name_still_refuses(tmp_path, capsys):
    path = "packages/p/src/p/doc.py"
    root = repo(tmp_path, {path: '''
def types(text):
    at = 0
    def bad(position):
        return at + position
    return bad(1)
'''})
    renames = table(tmp_path, row(path, "types", "name", "at", "position"))
    assert rename.run(root, renames) == 2
    assert "'position' is already bound or read in types" in capsys.readouterr().out


def test_kwonly_rows_on_one_signature_write_one_star_and_name_every_later_argument(
        tmp_path):
    root = repo(tmp_path, {
        "packages/p/src/p/m.py": '''
class Choice:
    def __init__(self, slot, respawn=False, held=False, why="", chain=False):
        self.slot = slot
def f(a, b=False, c=False, *, d=None):
    return a
def resolve(d, cwd, logical, base=None):
    return d
''',
        "packages/p/src/p/use.py": '''
from p.m import Choice, f, resolve
Choice("x", True, False, "because", True)
f(1, True, False)
resolve("a", ".", True, "b")
''',
    })
    m = "packages/p/src/p/m.py"
    renames = table(tmp_path,
                    row(m, "Choice.__init__", "kwonly", "chain", "chain"),
                    row(m, "Choice.__init__", "kwonly", "held", "held"),
                    row(m, "Choice.__init__", "kwonly", "respawn", "respawn"),
                    row(m, "f", "kwonly", "b", "b"),
                    row(m, "f", "kwonly", "c", "c"),
                    row(m, "resolve", "kwonly", "logical", "logical"),
                    row(m, "resolve", "name", "base", "start"))
    assert rename.run(root, renames) == 0
    text = (root / m).read_text()
    assert 'def __init__(self, slot, *, respawn=False, held=False, why="", chain=False):' \
        in text
    assert "def f(a, *, b=False, c=False, d=None):" in text
    assert "def resolve(d, cwd, *, logical, start=None):" in text
    use = (root / "packages/p/src/p/use.py").read_text()
    assert 'Choice("x", respawn=True, held=False, why="because", chain=True)' in use
    assert "f(1, b=True, c=False)" in use
    assert 'resolve("a", ".", logical=True, start="b")' in use
    before = {path: (root / path).read_text() for path in (m, "packages/p/src/p/use.py")}
    assert rename.run(root, renames) == 0
    assert before == {path: (root / path).read_text() for path in before}


def test_edits_land_on_their_token_after_non_ascii_text_and_odd_line_breaks(tmp_path):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: (
        'SPACES = "  　"\n'
        'PAGE = "a\x0cb"\n'
        "def show(e):\n"
        '    print(f"→ {e.code}", e)\n'
        "    return e\n")})
    renames = table(tmp_path, row(path, "show", "name", "e", "exc"))
    assert rename.run(root, renames) == 0
    assert (root / path).read_text(encoding="utf-8") == (
        'SPACES = "  　"\n'
        'PAGE = "a\x0cb"\n'
        "def show(exc):\n"
        '    print(f"→ {exc.code}", exc)\n'
        "    return exc\n")


def test_a_class_row_leaves_a_methods_own_bare_names_alone(tmp_path):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: '''
class Clock:
    age_seconds: float = 0.0
    def with_age(self, age_seconds):
        return Clock(age_seconds=age_seconds)
    def any(self):
        return any(self.age_seconds for _ in ())
'''})
    renames = table(tmp_path, row(path, "Clock", "name", "age_seconds", "age_s"),
                    row(path, "Clock", "name", "any", "has_age"),
                    row(path, "return any(self.age_s for _ in ())", "keep", "any", "any"))
    assert rename.run(root, renames) == 0
    assert (root / path).read_text() == '''
class Clock:
    age_s: float = 0.0
    def with_age(self, age_seconds):
        return Clock(age_s=age_seconds)
    def has_age(self):
        return any(self.age_s for _ in ())
'''


# Code that uses `stray` and a keyword `b` where a name used everywhere is listed: an
# unresolved attribute and call keyword, a string lookup and a comment cite.
SPREAD = '''
def use(holder):
    """Reads `stray`."""
    holder.call(1, b=2)
    return holder.stray, getattr(holder, "stray")
'''
GONE = "packages/p/tests/test_gone.py"


@pytest.mark.parametrize("dead_row", [
    row(GONE, "test_one", "name", "stray", "page_dir"),
    row(GONE, "call", "kwonly", "b", "b"),
    row(GONE, "x = holder.stray", "use", "stray", "page_dir"),
    row(GONE, "x = holder.stray", "keep", "stray", "stray"),
], ids=["name", "kwonly", "use", "keep"])
def test_a_row_whose_file_is_gone_is_dead_and_its_old_name_no_leftover(tmp_path, capsys,
                                                                       dead_row):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: SPREAD})
    renames = table(tmp_path, dead_row)
    assert rename.run(root, renames) == 0
    out = capsys.readouterr().out
    assert "0 to apply, 0 applied, 0 not here, 1 dead" in out
    _package, gone, _scope, kind, old, new = dead_row
    assert f"dead: renames.tsv row 2: {gone} {kind} {old} -> {new}" in out
    assert "0 leftovers" in out
    assert (root / path).read_text() == SPREAD


def test_rows_whose_file_is_there_keep_their_meaning(tmp_path, capsys):
    path = "packages/p/src/p/x.py"
    root = repo(tmp_path, {path: "stray = 1\ndef call(a, b):\n    return a\n" + SPREAD})
    renames = table(tmp_path,
                    row(path, "-", "name", "stray", "page_dir"),
                    row(path, "call", "kwonly", "b", "b"),
                    row(path, "gone", "name", "f", "fh"),
                    row(path, "x = 1", "use", "x", "y"),
                    row("-", "removed:p.x:gone", "keep", "old", "new"))
    assert rename.run(root, renames, dry_run=True) == 1
    out = capsys.readouterr().out
    assert "2 to apply, 1 applied, 2 not here, 0 dead" in out
    assert "dead:" not in out
    # A module-level name is still looked for where the row reaches (here, its own
    # package), and a keyword-only parameter's keyword at every unresolved call by its
    # function's name.
    assert f"{path}:8: unresolved attribute still uses 'stray'" in out
    assert f"{path}:8: string lookup still names 'stray'" in out
    assert f"{path}:7: unresolved call still passes keyword 'b'" in out


def test_a_dead_row_says_why_the_script_reads_no_file_there(tmp_path, capsys):
    broken, notes = "packages/p/src/p/broken.py", "packages/p/notes.txt"
    root = repo(tmp_path, {broken: "def broken(:\n", notes: "stray\n"})
    renames = table(tmp_path,
                    row(GONE, "-", "name", "stray", "page_dir"),
                    row(broken, "-", "name", "stray", "page_dir"),
                    row(notes, "stray", "keep", "stray", "stray"))
    assert rename.run(root, renames, dry_run=True) == 0
    out = capsys.readouterr().out
    assert "0 to apply, 0 applied, 0 not here, 3 dead" in out
    assert f"row 2: {GONE} name stray -> page_dir: the file is not in the tree" in out
    assert f"row 3: {broken} name stray -> page_dir: the file does not read or parse" in out
    assert (f"row 4: {notes} keep stray -> stray: the script reads only Python files "
            "under packages/") in out


MERGED = {"packages/p/src/p/x.py": "def call(flag, size):\n    return flag\n"
                                   "old = 1\nshown = call(True, 2)\nseen = dict(False)\n"
                                   "print(old)\n"}


def merged_rows():
    path = "packages/p/src/p/x.py"
    return [row(path, "-", "name", "old", "fresh"),
            row(path, "seen = dict(False)", "use", "False", "flag=False"),
            row(path, "call", "kwonly", "size", "size"),
            row(path, "print(fresh)", "keep", "print", "print")]


def test_a_row_both_sides_of_a_merge_added_is_read_once(tmp_path, capsys):
    # A union merge of the table keeps both copies of a row two branches added; a `use`
    # row whose new text holds its old text would rename its line twice if read twice.
    root = repo(tmp_path, MERGED)
    rows = merged_rows()
    renames = table(tmp_path, *rows, *rows)
    assert [one.line for one in rename.read_table(renames)] == [2, 3, 4, 5]
    assert rename.run(root, renames) == 0
    assert (root / "packages/p/src/p/x.py").read_text() == (
        "def call(flag, *, size):\n    return flag\nfresh = 1\n"
        "shown = call(True, size=2)\nseen = dict(flag=False)\nprint(fresh)\n")
    capsys.readouterr()
    assert rename.run(root, renames, dry_run=True) == 0
    assert "0 to apply, 4 applied, 0 not here, 0 dead" in capsys.readouterr().out


def test_the_rows_read_the_same_in_any_order(tmp_path):
    # A union merge leaves each side's rows where git puts them, not where they were
    # appended.
    texts = []
    for name, rows in (("appended", merged_rows()), ("merged", merged_rows()[::-1])):
        place = tmp_path / name
        place.mkdir()
        root = repo(place, MERGED)
        assert rename.run(root, table(place, *rows)) == 0
        texts.append((root / "packages/p/src/p/x.py").read_text())
    assert texts[0] == texts[1]
