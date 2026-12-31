"""Contract checks for doctor rows, catalogue dependencies and announcement text."""

import pytest
from test_contract_rules import Repo, announcement, pyproject

from moxi import catalogue
from moxi_dev import contract


@pytest.fixture
def repo(tmp_path):
    """alpha, a module that keeps the contract, with no doctor rows yet."""
    r = Repo(tmp_path / "alpha")
    r.write("pyproject.toml", pyproject())
    r.src("__init__.py")
    r.src("module.py", announcement())
    return r


def rows(repo: Repo, body: str, *, head: str = "from moxi.doctor import Row\n") -> list[str]:
    """Check 10's findings once `src/moxi_alpha/checks.py` holds `body`."""
    repo.src("checks.py", head + body)
    return repo.findings("10")


WHERE = "src/moxi_alpha/checks.py"
NO_PROBLEM = ("a failing or warning doctor row passes no problem=; give it the one plain "
              "sentence that says what is wrong")


# --- which calls are read -----------------------------------------------------------------

def test_a_failing_row_without_a_problem_is_refused(repo):
    assert rows(repo, 'Row("alpha", "x", "fail", "broke")\n') == [f"{WHERE}:2: {NO_PROBLEM}"]


@pytest.mark.parametrize("state", ['"warn"', "state", "'fail' if bad else 'ok'",
                                   "WARN"])
def test_a_row_that_can_warn_or_fail_is_read(repo, state):
    body = f'WARN = "warn"\ndef f(state, bad):\n    return Row("alpha", "x", {state}, "d")\n'
    assert rows(repo, body) == [f"{WHERE}:4: {NO_PROBLEM}"]


@pytest.mark.parametrize("args", ['"alpha", "x", "ok", "d"', '"alpha", "x", "off", "d"',
                                  "\"alpha\", \"x\", 'ok' if good else 'off', \"d\"",
                                  '"alpha", "x", OK, "d"', '"alpha", "x", detail="d", state="ok"'])
def test_a_row_written_as_ok_or_off_needs_no_problem(repo, args):
    body = f'OK = "ok"\ndef f(good):\n    return Row({args})\n'
    assert rows(repo, body) == []


@pytest.mark.parametrize(("head", "call"), [
    ("from moxi.doctor import Row as R\n", "R"),
    ("from moxi import doctor\n", "doctor.Row"),
    ("from moxi import doctor as moxi_doctor\n", "moxi_doctor.Row"),
    ("import moxi.doctor\n", "moxi.doctor.Row"),
    ("import moxi.doctor as d\n", "d.Row"),
    ("", "doctor.Row"),
])
def test_each_way_of_naming_the_core_s_row_is_read(repo, head, call):
    # The last case imports inside the function, as a module that loads the core late does.
    inner = "    from moxi import doctor\n" if not head else ""
    body = f'def f():\n{inner}    return {call}("alpha", "x", "warn", "d")\n'
    found = rows(repo, body, head=head or "\n")
    assert found == [f"{WHERE}:{4 if inner else 3}: {NO_PROBLEM}"]


def test_a_record_is_read_whatever_it_says(repo):
    body = 'def f():\n    doctor.record("alpha", "it broke", key="k")\n'
    assert rows(repo, body, head="from moxi import doctor\n") == [
        f"{WHERE}:3: a doctor record passes no problem=; give it the one plain sentence "
        "that says what is wrong"]


def test_a_row_of_the_package_s_own_is_not_the_core_s(repo):
    # `.doctor` in a module's package is that package's doctor, not the core's.
    repo.src("doctor.py", "def Row(*a, **k): pass\ndef record(*a, **k): pass\n")
    body = 'Row("alpha", "x", "fail", "d")\nrecord("alpha", "t", key="k")\n'
    assert rows(repo, body, head="from .doctor import Row, record\n") == []


def test_the_core_s_own_rows_are_read_where_it_defines_them(tmp_path):
    core = Repo(tmp_path / "moxi", "moxi")
    core.pkg = "moxi"
    core.write("pyproject.toml", pyproject("moxi", entry_points={}))
    core.src("__init__.py")
    core.src("doctor/__init__.py", 'class Row: pass\ndef record(*a, **k): pass\n'
                                   'def f():\n    return Row("moxi", "x", "fail", "d")\n')
    core.src("doctor/_run.py", 'from . import Row\nRow("moxi", "y", "warn", "d")\n')
    assert core.findings("10") == [
        f"src/moxi/doctor/__init__.py:4: {NO_PROBLEM}",
        f"src/moxi/doctor/_run.py:2: {NO_PROBLEM}"]


def test_a_problem_given_through_a_mapping_or_as_none_is_not_seen(repo):
    body = ('def f(extra):\n    Row("alpha", "x", "fail", "d", **extra)\n'
            '    Row("alpha", "x", "fail", "d", problem=None)\n')
    assert rows(repo, body) == []


def test_tests_are_not_read(repo):
    repo.write("tests/test_rows.py", 'from moxi.doctor import Row\n'
                                     'Row("alpha", "x", "fail", "d")\n')
    assert repo.findings("10") == []


# --- the words' form ----------------------------------------------------------------------

def call(**words: str) -> str:
    given = "".join(f", {k}={v}" for k, v in words.items())
    return f'def f(name, fix, cmd):\n    return Row("alpha", "x", "fail", "d"{given})\n'


def test_a_row_in_parts_passes(repo):
    body = call(problem='"The notes snapshot could not push"',
                fix_words='"Push it again"', fix_command='["moxi", "notes", "push"]')
    assert rows(repo, body) == []


@pytest.mark.parametrize(("problem", "why"), [
    ('"the snapshot could not push"', "starts with no capital"),
    ('"The snapshot could not push."', "ends with a full stop"),
    ('"The snapshot failed; push again"', "holds a semicolon"),
    ('"Run `moxi notes push`"', "holds a backtick"),
    (repr("A" * 101), "has 101 characters of fixed text, past 100"),
    ('f"{name} could not push."', "ends with a full stop"),
    ('"the " + name + " broke"', "starts with no capital"),
    ('"the {} broke".format(name)', "starts with no capital"),
])
def test_a_problem_written_out_keeps_the_sentence_s_form(repo, problem, why):
    assert rows(repo, call(problem=problem)) == [
        f"{WHERE}:3: a failing or warning doctor row's problem {why}"]


@pytest.mark.parametrize("problem", ['f"{name} could not push"', "name",
                                     'f"The {name} store, " + name', repr("A" * 100)])
def test_a_problem_filled_in_at_run_time_is_read_only_where_it_is_fixed(repo, problem):
    assert rows(repo, call(problem=problem)) == []


def test_a_fix_written_out_beside_a_problem_is_refused(repo):
    for fix in ('"Run moxi notes push"', 'f"Run moxi notes push {name}"'):
        assert rows(repo, call(problem='"It broke"', fix=fix)) == [
            f"{WHERE}:3: a failing or warning doctor row writes its fix out beside its "
            "problem; a fix the package writes itself goes in parts, fix_words= and "
            "fix_command="]
    positional = 'def f():\n    Row("alpha", "x", "fail", "d", "Do it", problem="It broke")\n'
    assert len(rows(repo, positional)) == 1


def test_a_ready_made_fix_beside_a_problem_passes(repo):
    # Another object's text, or the package's own constant handed on by its name.
    body = ('_FIX = "Run moxi notes push"\ndef f(exc):\n'
            '    Row("alpha", "x", "fail", "d", problem="It broke", fix=exc.fix)\n'
            '    Row("alpha", "x", "fail", "d", problem="It broke", fix=_FIX)\n')
    assert rows(repo, body) == []


@pytest.mark.parametrize(("word", "why"), [
    ('"<name>"', "which the person must fill in"),
    ('"--name=<name>"', "which the person must fill in"),
    ('"..."', "which the person must fill in"),
    ('"NAME"', "a word in capitals the person must fill in"),
    ('"OWNER/REPO"', "a word in capitals the person must fill in"),
    ('"--repo=OWNER/REPO"', "a word in capitals the person must fill in"),
    ('"$HOME/x"', "whose $ quoting hands on as text"),
    ('"~/notes"', "whose leading ~ quoting hands on as text; write the whole path"),
])
def test_a_command_holds_nothing_to_fill_in(repo, word, why):
    body = call(problem='"It broke"', fix_command=f'["moxi", {word}]')
    assert rows(repo, body) == [
        f"{WHERE}:3: a failing or warning doctor row's fix_command holds {word[1:-1]!r}, "
        f"{why}"]


@pytest.mark.parametrize("word", ['"HEAD"', '"-C"', '"x"', '"A"', "name", 'f"{name}.toml"'])
def test_a_command_s_real_words_pass(repo, word):
    body = call(problem='"It broke"', fix_command=f'["git", "reset", {word}]')
    assert rows(repo, body) == []


def test_a_command_given_as_a_string_is_refused(repo):
    body = call(problem='"It broke"', fix_command='"moxi notes push"')
    assert rows(repo, body) == [
        f"{WHERE}:3: a failing or warning doctor row's fix_command is a string; give it "
        "as a list of words"]


def test_a_command_is_read_on_a_row_that_has_no_problem_yet(repo):
    body = call(fix_command='["moxi", "<name>"]')
    assert len(rows(repo, body)) == 2


def test_a_helper_handing_on_its_parameter_gives_it_no_default(repo):
    body = ('def bad(problem=None, *, said="x"):\n'
            '    return Row("alpha", "x", "fail", "d", problem=problem)\n'
            'def bad_too(*, said=None):\n'
            '    return Row("alpha", "x", "fail", "d", problem=said)\n'
            'def good(problem, *, said):\n'
            '    Row("alpha", "x", "fail", "d", problem=problem)\n'
            '    return Row("alpha", "x", "fail", "d", problem=said)\n')
    assert rows(repo, body) == [
        f"{WHERE}:3: a failing or warning doctor row hands on the parameter problem as its "
        "problem, and problem has a default; drop it, so each caller says one",
        f"{WHERE}:5: a failing or warning doctor row hands on the parameter said as its "
        "problem, and said has a default; drop it, so each caller says one"]


# --- the list of files still waiting ------------------------------------------------------

def test_a_listed_file_is_not_read_even_half_done(repo):
    repo.write(contract.ROWS_PENDING, f"# waiting\n\n{WHERE}\n")
    body = ('Row("alpha", "x", "fail", "d")\n'
            'Row("alpha", "y", "fail", "d", problem="it broke.")\n')
    assert rows(repo, body) == []


def test_a_file_off_the_list_is_read_and_a_new_file_from_the_start(repo):
    repo.write(contract.ROWS_PENDING, f"{WHERE}\n")
    rows(repo, 'Row("alpha", "x", "fail", "d")\n')
    repo.src("new.py", 'from moxi.doctor import Row\nRow("alpha", "x", "fail", "d")\n')
    assert repo.findings("10") == [f"src/moxi_alpha/new.py:2: {NO_PROBLEM}"]


def test_a_listed_file_that_would_pass_is_refused(repo):
    repo.write(contract.ROWS_PENDING, f"# waiting\n{WHERE}\n")
    assert rows(repo, 'Row("alpha", "x", "fail", "d", problem="It broke")\n') == [
        f"{contract.ROWS_PENDING}:2: lists {WHERE}, whose doctor rows all carry their "
        "words now; take its line off the list"]


def test_a_listed_file_that_is_gone_or_named_twice_is_refused(repo):
    repo.write(contract.ROWS_PENDING, f"{WHERE}\nsrc/moxi_alpha/gone.py\n{WHERE}\n"
                                      "tests/test_x.py\n")
    repo.write("tests/test_x.py", "")
    rows(repo, 'Row("alpha", "x", "fail", "d")\n')
    assert repo.findings("10") == [
        f"{contract.ROWS_PENDING}:2: lists src/moxi_alpha/gone.py, which src/ doesn't "
        "hold; take its line off the list",
        f"{contract.ROWS_PENDING}:3: lists {WHERE} again (first on line 1); remove this "
        "line",
        f"{contract.ROWS_PENDING}:4: lists tests/test_x.py, which src/ doesn't hold; take "
        "its line off the list"]


def test_the_list_is_read_from_the_index_in_a_staged_run(repo):
    rows(repo, 'Row("alpha", "x", "fail", "d")\n')
    repo.git("init", "-q")
    repo.git("add", "-A")
    repo.write(contract.ROWS_PENDING, f"{WHERE}\n")
    assert repo.findings("10", staged=True) == [f"{WHERE}:2: {NO_PROBLEM}"]
    repo.git("add", "-A")
    assert repo.findings("10", staged=True) == []


# --- check 11: requires against the dependencies ------------------------------------------

CATALOGUE = """version = 1

[[module]]
name = "alpha"
distribution = "moxi-alpha"
summary = "s"
{requires}
"""


@pytest.fixture
def listed(monkeypatch):
    """Make the shipped catalogue list alpha with the `requires` line given."""
    def given(requires: str, distribution: str = "moxi-alpha") -> None:
        text = CATALOGUE.format(requires=requires).replace("moxi-alpha", distribution)
        monkeypatch.setattr(catalogue, "shipped", lambda: catalogue.parse(text))
    return given


def test_a_row_that_requires_what_the_dependencies_name_passes(repo, listed):
    listed('requires = ["beta", "gamma"]')
    repo.write("pyproject.toml", pyproject(deps=(
        "moxi>=0.1", "moxi-gamma>=1", "Moxi_Beta>=0.1", "moxi-dev>=0.1", "rich")))
    assert repo.findings("11") == []


def test_a_row_that_differs_from_the_dependencies_is_refused(repo, listed):
    listed('requires = ["gamma"]')
    repo.write("pyproject.toml", pyproject(deps=("moxi>=0.1", "moxi-beta>=0.1"),
                                           extras={"gamma": ["moxi-gamma>=1"]}))
    repo.src("module.py", announcement(OPTIONAL="{'gamma': 'Gamma.'}"))
    assert repo.findings("11") == [
        'pyproject.toml:0: the core\'s catalogue lists alpha with requires = ["gamma"], '
        'and these dependencies name ["beta"]; write requires = ["beta"] on its line in '
        "moxi's catalogue.toml and raise the catalogue's version"]


def test_a_row_without_requires_is_refused(repo, listed):
    listed("")
    assert repo.findings("11") == [
        "pyproject.toml:0: the core's catalogue lists alpha without requires; write "
        "requires = [] on its line in moxi's catalogue.toml, from these dependencies, and "
        "raise the catalogue's version"]


def test_a_module_the_catalogue_does_not_list_as_its_own_is_not_read(repo, listed):
    listed('requires = ["beta"]', distribution="moxi-other")
    assert repo.findings("11") == []
    listed('requires = ["beta"]')
    other = Repo(repo.root.parent / "omega", "omega")
    other.write("pyproject.toml", pyproject("moxi-omega"))
    other.src("__init__.py")
    other.src("module.py", announcement())
    assert other.findings("11") == []


#: A guide that keeps the contract, as an announcement's source spells it.
GUIDE = repr("Send a row: moxi alpha send ROW\nEverything else: moxi help alpha\n")


# --- the short line -----------------------------------------------------------------------

@pytest.mark.parametrize(("short", "found"), [
    ("'git hooks and one shared committer'", []),
    (repr("x" * 48), []),
    (repr("x" * 49), ["src/moxi_alpha/module.py:0: the announcement has a SHORT_SUMMARY of "
                      "49 characters; it is a few words, at most 48"]),
    ("'git hooks.'", ["src/moxi_alpha/module.py:0: the announcement ends its SHORT_SUMMARY "
                      "with a full stop; it is a few words that read on from the module's "
                      "name, with none"]),
])
def test_the_short_line_is_a_few_words_with_no_full_stop(repo, short, found):
    repo.src("module.py", announcement(SHORT_SUMMARY=short))
    assert repo.findings("7") == found


@pytest.mark.parametrize(("line", "message"), [
    ("First line\nSecond line", "has START_LINE = 'First line\\nSecond line'; "
     "it must be one non-empty line"),
    ("First line\n", "has START_LINE = 'First line\\n'; it must be one non-empty line"),
    ("é" * 300, None),
    ("é" * 301, "has a START_LINE of 301 characters, past 300"),
    (None, None),
])
def test_a_start_line_is_optional_and_fits_on_one_line(repo, line, message):
    if line is not None:
        repo.src("module.py", announcement(START_LINE=repr(line), GUIDE=GUIDE))
    assert repo.findings("7") == (
        [] if message is None else [f"src/moxi_alpha/module.py:0: the announcement {message}"])


@pytest.mark.parametrize(("entry", "rows", "has_start"), [
    ("", '[(("start",), "moxi_alpha.listener:answer")]', False),
    ('beta = "moxi_alpha.listeners"', '[(("start",), "moxi_alpha.listener:answer")]', False),
    ('alpha = "moxi_alpha.missing"', '[(("start",), "moxi_alpha.listener:answer")]', False),
    ('alpha = "moxi_alpha.listeners"', '[(("ready",), "moxi_alpha.listener:start")]', False),
    ('alpha = "moxi_alpha.listeners"', '[("restart", "moxi_alpha.listener:answer")]', False),
    ('alpha = "moxi_alpha.listeners"', '[("start", "moxi_alpha.listener")]', False),
    ('alpha = "moxi_alpha.listeners"', '[(("ready", "start"), "moxi_alpha.listener:answer",'
     ' {"listed_only": True})]', True),
    ('alpha = "moxi_alpha.listeners"', '(("start", "moxi_alpha.listener:answer"),)', True),
])
def test_the_row_start_line_requires_a_registered_start_row(repo, entry, rows, has_start):
    repo.src("module.py", announcement(START_LINE="'row'", GUIDE=GUIDE))
    repo.src("listeners.py", f"raise RuntimeError('read this without importing')\n"
             f"LISTENERS = {rows}\n")
    if entry:
        repo.write("pyproject.toml", pyproject(tool=f'[project.entry-points."moxi.turns.listeners"]'
                                                    f"\n{entry}\n"))
    assert repo.findings("7") == ([] if has_start else [
        "src/moxi_alpha/module.py:0: the announcement sets START_LINE to 'row' but the "
        "package has no start row in its moxi.turns.listeners entry"])


# --- the guide ----------------------------------------------------------------------------

@pytest.mark.parametrize(("guide", "message"), [
    ("".join(f"step {n}\n" for n in range(1, 13)), None),
    ("".join(f"step {n}\n" for n in range(1, 14)), "has a GUIDE of 13 lines, past 12"),
    ("é" * 1200, None),
    ("é" * 1201, "has a GUIDE of 1201 characters, past 1200"),
    (("x" * 99 + "\n") * 12, None),
    ("", "has GUIDE = ''; it must be text with something in it"),
    (" \n ", "has GUIDE = ' \\n '; it must be text with something in it"),
])
def test_a_guide_is_at_most_twelve_lines_and_1200_characters(repo, guide, message):
    repo.src("module.py", announcement(GUIDE=repr(guide)))
    assert repo.findings("7") == (
        [] if message is None else [f"src/moxi_alpha/module.py:0: the announcement {message}"])


def test_a_guide_past_both_limits_has_both_findings(repo):
    repo.src("module.py", announcement(GUIDE=repr(("x" * 200 + "\n") * 13)))
    assert repo.findings("7") == [
        "src/moxi_alpha/module.py:0: the announcement has a GUIDE of 13 lines, past 12",
        "src/moxi_alpha/module.py:0: the announcement has a GUIDE of 2613 characters, past "
        "1200"]


def test_a_guide_that_isn_t_text_fails(repo):
    repo.src("module.py", announcement(GUIDE="['Send a row.']"))
    assert repo.findings("7") == [
        "src/moxi_alpha/module.py:0: the announcement has GUIDE = ['Send a row.']; it must "
        "be text with something in it"]


NO_GUIDE = ("src/moxi_alpha/module.py:0: the announcement has a START_LINE but no GUIDE; a "
            "package with a start line writes the guide moxi guide prints for it")


@pytest.mark.parametrize("line", ["'When you send rows to a relay.'", "'row'"])
def test_a_start_line_with_no_guide_fails(repo, line):
    repo.src("module.py", announcement(START_LINE=line))
    repo.src("listeners.py", 'LISTENERS = [(("start",), "moxi_alpha.listener:answer")]\n')
    repo.write("pyproject.toml", pyproject(tool='[project.entry-points."moxi.turns.listeners"]'
                                                '\nalpha = "moxi_alpha.listeners"\n'))
    assert repo.findings("7") == [NO_GUIDE]
    repo.src("module.py", announcement(START_LINE=line, GUIDE=GUIDE))
    assert repo.findings("7") == []


def test_a_guide_with_no_start_line_passes(repo):
    repo.src("module.py", announcement(GUIDE=GUIDE))
    assert repo.findings("7") == []
