"""What exists already: a design's `[[exists]]` rows, `exists_at` and a question's
`rebuilds`, what the freezing refuses of them, the checker's search line in `next`, and
what a design report says of the search."""

from __future__ import annotations

import hashlib
import json

import design_kit
import pytest
from conftest import GitRepo

from moxi.config import ConfigError
from moxi_rounds import (design_block, exists, freezing, gitreads, log, opening,
                         report_block, repairs, settings, versions, verdicts)
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import BadBlock, Refused

ROUND = "proj-a/a-round"
PTR = "comms:1234567"
#: A finding's id, built so no id is written out whole.
L = {n: "L" + str(n) for n in range(1, 4)}
#: The line of the file the block's first line is on, as `design` writes it.
TOP = 6


@pytest.fixture(name="roots")
def roots_fixture(tmp_path, add_project):
    """The roots of proj-a, the round's home, and proj-b, by key."""
    return {"proj-a": add_project("proj-a", notes_root=tmp_path / "notes"),
            "proj-b": add_project("proj-b", notes_root=tmp_path / "notes-b")}


@pytest.fixture(name="round_dir")
def round_dir_fixture(tmp_path, roots, capsys):
    """The folder of `a-round` of `proj-a`, opened on a flow that verifies its design."""
    opening.open_round(ROUND, description="a round", by="planner", flow="full")
    capsys.readouterr()
    return tmp_path / "notes" / "rounds" / "a-round"


def repo(root) -> GitRepo:
    """The project folder `root` as a git repo of its own, with no line-end conversion."""
    made = GitRepo(root)
    made.git("init", "-q", "-b", "main")
    made.git("config", "core.autocrlf", "false")
    return made


def commit(made: GitRepo, files: dict[str, bytes]) -> str:
    """Write each file's bytes, commit them all, and give the commit."""
    for name, data in files.items():
        path = made.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    made.git("add", "-A")
    made.git("commit", "-q", "-m", "files")
    return made.rev()


def stage(id_, *, repo_key="proj-a", round_=None) -> str:
    lines = ["[[stage]]", f'id = "{id_}"']
    if round_ is not None:
        return "\n".join([*lines, f'round = "{round_}"'])
    return "\n".join([*lines, f'repo = "{repo_key}"', f'branch = "branch-{id_.lower()}"',
                      'done_when = "tests"'])


def row(id_, *stages, found=(), use=None, why=None, mechanism="an index") -> str:
    """One row of a block; its `use` is `reuse` where it found something, else `new`."""
    use = use or ("reuse" if found else "new")
    lines = ["[[exists]]", f'id = "{id_}"', f'mechanism = "{mechanism}"',
             f"found = {json.dumps(list(found), ensure_ascii=False)}", f'use = "{use}"']
    if why is not None:
        lines.append(f'why = "{why}"')
    lines.append(f"stages = {json.dumps(list(stages))}")
    return "\n".join(lines)


def design(round_dir, *entries, top: str = "") -> None:
    """Write `design.md` with a block of `entries`, `top` its first lines; the round's
    own done-when line is added where it plans two or more builds."""
    text = design_kit.with_round_line(
        "# A design\n\nWhat the round builds.\n\n```toml rounds\n" + top
        + "\n\n".join(entries) + "\n```\n")
    (round_dir / "design.md").write_bytes(text.encode("utf-8"))


def fold(**more):
    return freezing.freeze(ROUND, by="scout", **more)


def refused(round_dir) -> list:
    """The problems of a fold that is refused; it leaves the log and the versions as
    they were."""
    before = log.round_log(round_dir).read_bytes()
    kept = sorted((round_dir / "versions").glob("*"))
    with pytest.raises(BadBlock) as caught:
        fold()
    assert log.round_log(round_dir).read_bytes() == before
    assert sorted((round_dir / "versions").glob("*")) == kept
    return list(caught.value.problems)


def read_problems(round_dir) -> list:
    with pytest.raises(BadBlock) as caught:
        design_block.read(round_dir / "design.md")
    return list(caught.value.problems)


def folded(round_dir) -> states.State:
    return states.fold(log.read(log.round_log(round_dir)))


def frozen_event(round_dir) -> dict:
    return [one for one in log.read(log.round_log(round_dir))
            if one["type"] == "design.frozen"][-1]


def set_check(write_config, *, defaults=None, project=None) -> None:
    lines = []
    if defaults is not None:
        lines.append(f"[defaults]\nexists_check = {str(defaults).lower()}\n")
    if project is not None:
        lines.append(f"[projects.proj-a]\nexists_check = {str(project).lower()}\n")
    write_config("\n".join(lines))


# -- the block ---------------------------------------------------------------------------

def test_a_whole_block_reads_back_with_each_entry_s_line(round_dir):
    design(round_dir,
           '[[question]]\nid = "Q1"\ntext = "Which index?"\n'
           'options = { a = "use the one there", b = "Rebuild it" }\n'
           'rebuilds = { b = ["E1"] }',
           stage("B1"),
           row("E1", "B1", found=["src/index.py:4", "make lint"], use="reuse"),
           row("E2", "B1", use="new", why="nothing does it"),
           top='exists_at = "9234723c6"\n\n')

    block = design_block.read(round_dir / "design.md")

    assert (block.exists_at, block.exists_at_line) == ("9234723c6", TOP)
    assert block.questions[0].rebuilds == (("b", ("E1",)),)
    assert block.questions[0].line_of("rebuilds") == TOP + 6
    first, second = block.exists
    assert (first.id, first.mechanism, first.found, first.use, first.why, first.stages) == (
        "E1", "an index", ("src/index.py:4", "make lint"), "reuse", None, ("B1",))
    assert (first.line, first.line_of("found"), first.line_of("stages")) == (
        TOP + 14, TOP + 17, TOP + 19)
    assert (second.why, second.line) == ("nothing does it", TOP + 21)


def test_exists_at_as_a_table_reads_back_by_project_key(round_dir):
    design(round_dir, stage("B1"), stage("B2", repo_key="proj-b"),
           row("E1", "B1", "B2", found=["src/a.py:1"]),
           top='exists_at = { proj-a = "9234723c6", proj-b = "1a2b3c4d5" }\n\n')

    block = design_block.read(round_dir / "design.md")

    assert block.exists_at == (("proj-a", "9234723c6"), ("proj-b", "1a2b3c4d5"))


@pytest.mark.parametrize(("entry", "said"), [
    ('id = "X1"', '`id` is "X1", which is not E<n>'),
    ('mechanism = ""', "`mechanism` says nothing"),
    ('use = "keep"', '`use` is "keep", which is none of reuse | extend | new'),
    ("stages = []", "`stages` is an empty list, and it names at least one"),
    ('found = ["fold"]', '"fold", which is one word with no line'),
    ('found = ["/src/a.py:3"]', '"/src/a.py:3", which is absolute'),
    ('found = ["C:/src/a.py:3"]', '"C:/src/a.py:3", which is absolute'),
    ('found = ["src/../a.py:3"]', "which has an empty, . or .. part"),
    ('found = ["src\\\\a.py:3"]', "which has a backslash"),
    ('found = ["src/a.py:0"]', "which names line 0, and a line is counted from 1"),
    ('found = ["make lint", "make lint"]', '`found` names "make lint" twice'),
    ("found = [3]", "3, which is not one line of text"),
])
def test_a_row_of_the_wrong_shape_is_refused_with_its_line_and_fix(round_dir, entry,
                                                                   said):
    rows = {"id": 'id = "E1"', "mechanism": 'mechanism = "an index"', "found": "found = []",
            "use": 'use = "new"', "stages": 'stages = ["B1"]'}
    rows[entry.split(" = ")[0]] = entry
    design(round_dir, stage("B1"), "[[exists]]\n" + "\n".join(rows.values()))

    [problem] = read_problems(round_dir)

    key = entry.split(" = ")[0]
    assert said in problem.what
    assert problem.line == TOP + 7 + list(rows).index(key)
    assert problem.fix.startswith(f"give {key} = ")
    if key == "found":
        assert "<path from the repo's top>:<line>" in problem.fix
        assert "<a command of two or more words>" in problem.fix


@pytest.mark.parametrize("left_out", ["mechanism", "stages", "found", "use"])
def test_a_row_without_a_key_it_needs_is_refused(round_dir, left_out):
    rows = {"id": 'id = "E1"', "mechanism": 'mechanism = "an index"', "found": "found = []",
            "use": 'use = "new"', "stages": 'stages = ["B1"]'}
    del rows[left_out]
    design(round_dir, stage("B1"), "[[exists]]\n" + "\n".join(rows.values()))

    [problem] = read_problems(round_dir)

    assert problem.what == f"this `[[exists]]` has no `{left_out}`"


def test_two_rows_with_one_id_are_refused(round_dir):
    design(round_dir, stage("B1"), row("E1", "B1"), row("E1", "B1"))

    [problem] = read_problems(round_dir)

    assert problem.line == TOP + 14
    assert problem.what == ("the id E1 is used twice: an `[[exists]]` on line "
                            f"{TOP + 6} has it too")


@pytest.mark.parametrize(("value", "said"), [
    ('"main"', '`exists_at` is "main", which is not a commit\'s id of 7 to 64 hex digits'),
    ('"abc12"', "which is not a commit's id"),
    ('{ proj-a = "v1.2" }', '`exists_at` gives proj-a "v1.2", which is not a commit'),
    ("{}", "is an empty table"),
])
def test_exists_at_that_is_not_a_commit_is_refused(round_dir, value, said):
    design(round_dir, stage("B1"), row("E1", "B1"), top=f"exists_at = {value}\n\n")

    [problem] = read_problems(round_dir)

    assert said in problem.what and problem.line == TOP
    assert "branch or a tag moves" in problem.what or "empty" in problem.what


def test_exists_at_as_text_for_two_repos_is_refused_where_a_row_has_a_path(round_dir):
    design(round_dir, stage("B1"), stage("B2", repo_key="proj-b"),
           row("E1", "B1", "B2", found=["src/a.py:1"]), top='exists_at = "9234723c6"\n\n')

    [problem] = read_problems(round_dir)

    # Two builds: the round's own done-when line is the block's first.
    assert problem.line == TOP + 1
    assert "the build stages are in proj-a, proj-b" in problem.what
    assert problem.fix.startswith('give exists_at = { <project key> = "<commit>" }')
    # A block whose rows name only commands needs no commit at all.
    design(round_dir, stage("B1"), stage("B2", repo_key="proj-b"),
           row("E1", "B1", "B2", found=["make lint"]), top='exists_at = "9234723c6"\n\n')
    design_block.read(round_dir / "design.md")


def test_a_path_with_no_exists_at_is_refused_naming_the_key(round_dir):
    design(round_dir, stage("B1"), row("E1", "B1", found=["src/a.py:1"]))

    [problem] = read_problems(round_dir)

    assert "the block has no `exists_at`" in problem.what
    assert problem.fix.startswith('add exists_at = "<commit>"')


# -- what fold asks for ------------------------------------------------------------------

def test_one_refusal_names_every_build_stage_with_no_row_and_gives_the_row(round_dir):
    design(round_dir, stage("B1"), stage("B2"), stage("B3"), row("E1", "B1"))

    [problem] = refused(round_dir)

    assert problem.what.startswith("the build stages B2, B3 are named by no `[[exists]]` "
                                   "row: the project proj-a asks")
    assert problem.line == TOP + 8
    assert problem.fix.startswith('add [[exists]] with id = "E2", mechanism = ')
    assert problem.fix.endswith('stages = ["B2", "B3"]')


def test_stages_finished_left_or_in_place_of_a_build_need_no_row(round_dir):
    design(round_dir, stage("B1"), stage("B2"), stage("B3"), stage("B4"),
           stage("B5", round_="proj-a/a-child"), row("E1", "B1", "B2", "B3", "B4"))
    fold()
    path = log.round_log(round_dir)
    log.append(path, "finish.done", {"stage": "B1", "tip": "0" * 40}, by="lander")
    log.append(path, "ruling.recorded", {"id": "C90", "record": PTR, "kind": "process",
                                         "rules": "unstage:B2"}, by="planner")
    for stage_id in ("B3", "B4"):
        log.append(path, "build.commissioned",
                   {"stage": stage_id, "repo": "proj-a", "branch": f"branch-{stage_id}",
                    "base": "0" * 40, "target": "main", "builder": "coder",
                    "build": "0123456789abcdef"}, by="planner")
    log.append(path, "build.dropped", {"stage": "B4", "by": "operator", "record": PTR},
               by="planner")
    # B2 left the plan, so the block leaves it out.
    design(round_dir, stage("B1"), stage("B3"), stage("B4"),
           stage("B5", round_="proj-a/a-child"))

    [problem] = refused(round_dir)

    assert problem.what.startswith("the build stages B3, B4 are named by no")


def test_a_design_with_no_build_stage_needs_no_row(round_dir):
    design(round_dir, '[[question]]\nid = "Q1"\ntext = "Which?"',
           stage("B1", round_="proj-a/a-child"))

    assert fold().version == 1
    assert "exists" not in frozen_event(round_dir)["declared"]


@pytest.mark.parametrize(("defaults", "project", "asked"), [
    (None, None, True), (None, False, False), (False, None, False), (False, True, True)])
def test_the_rows_are_asked_for_by_the_home_project_s_setting(round_dir, write_config,
                                                              defaults, project, asked):
    set_check(write_config, defaults=defaults, project=project)
    design(round_dir, stage("B1"))

    if asked:
        [problem] = refused(round_dir)
        assert "B1 is named by no" in problem.what
    else:
        assert fold().version == 1


def test_a_round_frozen_without_rows_is_asked_for_them_at_its_next_fold(round_dir,
                                                                        write_config):
    set_check(write_config, project=False)
    design(round_dir, stage("B1"))
    fold()
    write_config("")

    [problem] = refused(round_dir)
    assert "B1 is named by no" in problem.what

    design(round_dir, stage("B1"), row("E1", "B1"))
    assert fold().version == 2


def test_rows_on_any_block_are_checked_with_the_setting_off(round_dir, write_config):
    set_check(write_config, defaults=False)
    design(round_dir, stage("B1"), row("E1", "B1", "B9", found=["src/a.py:1"], use="new"),
           top='exists_at = "9234723c6"\n\n')

    whats = [one.what for one in read_problems(round_dir)]

    assert any("new over what it found (src/a.py:1) and gives no why" in one
               for one in whats)
    assert any("names B9, which is no stage this block declares" in one for one in whats)


# -- why, found and rebuilds -------------------------------------------------------------

@pytest.mark.parametrize(("use", "found", "why", "taken"), [
    ("new", ["make lint"], None, False), ("new", ["make lint"], " ", False),
    ("new", ["make lint"], "it needs its own", True), ("new", [], None, True),
    ("extend", ["make lint"], None, True), ("reuse", [], None, True)])
def test_a_new_row_over_something_found_says_why(round_dir, use, found, why, taken):
    design(round_dir, stage("B1"), row("E1", "B1", found=found, use=use, why=why))

    if taken:
        assert fold().version == 1
        return
    [problem] = read_problems(round_dir)
    assert problem.what == ("the row E1 is new over what it found (make lint) and gives "
                            "no why")
    assert problem.fix.startswith('add why = "<why not what exists')


@pytest.fixture(name="tree")
def tree_fixture(roots):
    """proj-a's repo, with one commit of files of each kind a path may name."""
    made = repo(roots["proj-a"])
    made.commit_id = commit(made, {
        "src/two.py": b"one\ntwo\n", "src/open.py": b"one\ntwo",
        "src/empty.py": b"", "src/blob.bin": b"\xff\xfe\x00\x81",
        "src/my file.py": b"a\nb\n", "src/caf\u00e9.py": b"x\n",
        "src/gone.py": b"a\n"})
    return made


@pytest.mark.parametrize(("entry", "taken", "said"), [
    ("src/two.py:2", True, None),
    ("src/two.py:3", False, "proj-a at {at}: the file has 2 lines"),
    ("src/open.py:2", True, None),
    ("src/open.py:3", False, "the file has 2 lines"),
    ("src/empty.py:1", False, "the file has 0 lines"),
    ("src:1", False, "no file there"),
    ("src/blob.bin:1", False, "the file is not text"),
    ("src/my file.py:2", True, None),
    ("src/caf\u00e9.py:1", True, None),
    ("src/none.py:1", False, "no file there"),
    ("moxi rounds fold", True, None),
])
def test_a_path_is_read_in_the_tree_at_exists_at(round_dir, tree, entry, taken, said):
    at = tree.commit_id[:9]
    design(round_dir, stage("B1"), row("E1", "B1", found=[entry], use="reuse"),
           top=f'exists_at = "{at}"\n\n')

    if taken:
        assert fold().version == 1
        return
    [problem] = refused(round_dir)
    assert problem.what.startswith(f"the row E1 names {entry}, and no repo it is looked "
                                   "in has that file with that line")
    assert said.format(at=at) in problem.what
    assert problem.line == TOP + 11


def test_the_tree_is_read_and_never_the_work_tree(round_dir, tree):
    at = tree.commit_id[:9]
    (tree.root / "src" / "gone.py").unlink()
    (tree.root / "src" / "new.py").write_bytes(b"a\nb\nc\n")
    design(round_dir, stage("B1"), row("E1", "B1", found=["src/gone.py:1"], use="reuse"),
           top=f'exists_at = "{at}"\n\n')
    assert fold().version == 1

    design(round_dir, stage("B1"), row("E1", "B1", found=["src/new.py:1"], use="reuse"),
           top=f'exists_at = "{at}"\n\n')
    [problem] = refused(round_dir)
    assert "no file there" in problem.what


def test_each_file_is_read_once_in_one_fold(round_dir, tree, monkeypatch):
    read = []
    text_at = gitreads.Git.text_at
    monkeypatch.setattr(gitreads.Git, "text_at",
                        lambda git, commit, path: read.append(path) or text_at(
                            git, commit, path))
    design(round_dir, stage("B1"), row("E1", "B1", found=["src/two.py:1"], use="reuse"),
           row("E2", "B1", found=["src/two.py:2", "src/open.py:1"], use="reuse"),
           top=f'exists_at = "{tree.commit_id[:9]}"\n\n')

    fold()

    assert sorted(read) == ["src/open.py", "src/two.py"]


@pytest.mark.parametrize(("at", "said", "fix"), [
    ('"{missing}"', "git in {root} has no commit {missing}", "fetch {missing} into proj-a's"),
    ('{{ proj-c = "{commit}" }}', "proj-c names no project here", "take proj-c out of"),
])
def test_a_commit_or_a_project_that_can_t_be_read_refuses_the_fold(round_dir, tree, at,
                                                                   said, fix):
    values = {"missing": "abcdef1234567", "commit": tree.commit_id[:9],
              "root": tree.root}
    design(round_dir, stage("B1"), row("E1", "B1", found=["src/two.py:1"], use="reuse"),
           top=f"exists_at = {at.format(**values)}\n\n")

    [problem] = refused(round_dir)

    assert problem.line == TOP
    assert said.format(**values) in problem.what
    assert fix.format(**values) in problem.fix


def test_a_repo_whose_root_is_gone_refuses_the_fold(round_dir, roots):
    made = repo(roots["proj-b"])
    at = commit(made, {"a.py": b"a\n"})[:9]
    design(round_dir, stage("B1"), stage("B2", repo_key="proj-b"),
           row("E1", "B2", found=["a.py:1"], use="reuse"),
           top=f'exists_at = {{ proj-b = "{at}" }}\n\n')
    roots["proj-b"].rename(roots["proj-b"].with_name("moved"))

    problems = refused(round_dir)

    assert any(f"the folder of proj-b, {roots['proj-b']}, can't be read" in one.what
               for one in problems)


def test_a_path_found_only_in_another_repo_the_table_names_is_taken(round_dir, roots,
                                                                    tree):
    other = repo(roots["proj-b"])
    theirs = commit(other, {"lib/shared.py": b"a\nb\nc\n"})[:9]
    ours = tree.commit_id[:9]
    design(round_dir, stage("B1"), row("E1", "B1", found=["lib/shared.py:3"], use="reuse"),
           top=f'exists_at = {{ proj-a = "{ours}", proj-b = "{theirs}" }}\n\n')
    assert fold().version == 1

    design(round_dir, stage("B1"), row("E1", "B1", found=["lib/shared.py:4"], use="reuse"),
           top=f'exists_at = {{ proj-a = "{ours}", proj-b = "{theirs}" }}\n\n')
    [problem] = refused(round_dir)
    assert (f"proj-a at {ours}: no file there; proj-b at {theirs}: the file has 3 lines"
            in problem.what)


@pytest.mark.parametrize(("text", "taken"), [
    ("Rebuild the index", True), ("REBUILDS the index", True),
    ("build the index again", False)])
def test_an_option_that_rebuilds_says_so(round_dir, text, taken):
    design(round_dir,
           f'[[question]]\nid = "Q1"\ntext = "Which?"\noptions = {{ a = "keep it", '
           f'b = "{text}" }}\nrebuilds = {{ b = ["E1"] }}',
           stage("B1"), row("E1", "B1"))

    if taken:
        assert fold().version == 1
        return
    [problem] = read_problems(round_dir)
    assert problem.what == ("the option b of Q1 builds again what E1 found, and its "
                            "text does not say rebuild: 'build the index again'")
    assert problem.line == TOP + 4


@pytest.mark.parametrize(("rebuilds", "said"), [
    ('{ c = ["E1"] }', "`rebuilds` names the option c, which Q1 does not give in this "
                       "block (it gives a, b)"),
    ('{ b = ["E2"] }', "`rebuilds` gives b E2, which no `[[exists]]` row of this block has"),
    ("{ b = [] }", "`rebuilds` gives b a list that is an empty list"),
    ('{ b = ["E1", "E1"] }', "`rebuilds` gives b a list that names E1 twice"),
])
def test_rebuilds_names_an_option_the_question_gives_and_a_row_of_the_block(
        round_dir, rebuilds, said):
    design(round_dir,
           '[[question]]\nid = "Q1"\ntext = "Which?"\noptions = { a = "keep it", '
           f'b = "rebuild it" }}\nrebuilds = {rebuilds}',
           stage("B1"), row("E1", "B1"))

    [problem] = read_problems(round_dir)

    assert problem.what.startswith(said)


def test_rebuilds_reads_a_prepared_answer_s_options_where_the_question_has_none(round_dir):
    prepared = ('[question.prepared]\nrecommend = "a"\nby = "scout"\nmodel = "m"\n'
                'sure = "high"\nwhy = "plain"\nflips = "a reader"\nread = ["comms:12"]\n'
                '[[question.prepared.option]]\nkey = "a"\ntext = "keep it"\ncosts = "c"\n'
                'forecloses = "nothing"\n[[question.prepared.option]]\nkey = "b"\n'
                'text = "rebuild it"\ncosts = "c"\nforecloses = "nothing"')
    design(round_dir, '[[question]]\nid = "Q1"\ntext = "Which?"\n'
           'rebuilds = { b = ["E1"] }\n' + prepared, stage("B1"), row("E1", "B1"))

    assert fold().version == 1
    assert frozen_event(round_dir)["declared"]["question"][0]["rebuilds"] == {"b": ["E1"]}


def test_a_refusal_names_every_problem_at_once_beside_others(round_dir, tree):
    design(round_dir, stage("B1"), stage("B2"),
           '[[stage]]\nid = "B3"\nrepo = "proj-a"\nbranch = "branch-b3"',
           row("E1", "B1", found=["src/two.py:9"], use="reuse"),
           top=f'exists_at = "{tree.commit_id[:9]}"\n\n')

    whats = [one.what for one in refused(round_dir)]

    assert len(whats) == 3
    assert any("B3 is new to the round and has no `done_when`" in one for one in whats)
    assert any(one.startswith("the build stages B2, B3 are named by no") for one in whats)
    assert any("names src/two.py:9" in one for one in whats)


# -- the event ---------------------------------------------------------------------------

def test_the_event_holds_the_rows_exists_at_and_rebuilds_as_declared(round_dir, tree):
    at = tree.commit_id[:9]
    design(round_dir,
           '[[question]]\nid = "Q1"\ntext = "Which?"\noptions = { a = "keep", '
           'b = "rebuild" }\nrebuilds = { b = ["E1"] }',
           stage("B1"), row("E1", "B1", found=["src/two.py:1", "make lint"], use="extend",
                            why="it reads archived notes too"),
           top=f'exists_at = "{at}"\n\n')

    fold()

    declared = frozen_event(round_dir)["declared"]
    assert declared["exists_at"] == at
    assert declared["exists"] == [
        {"id": "E1", "mechanism": "an index", "found": ["src/two.py:1", "make lint"],
         "use": "extend", "why": "it reads archived notes too", "stages": ["B1"]}]
    assert declared["question"][0]["rebuilds"] == {"b": ["E1"]}
    assert versions.current(folded(round_dir)).declared["exists"] == declared["exists"]


def test_a_block_without_them_declares_none_of_the_keys(round_dir, write_config):
    set_check(write_config, project=False)
    design(round_dir, '[[question]]\nid = "Q1"\ntext = "Which?"', stage("B1"))

    fold()

    declared = frozen_event(round_dir)["declared"]
    assert not {"exists", "exists_at"} & set(declared)
    assert "rebuilds" not in declared["question"][0]


def test_an_old_log_reads_as_before(round_dir):
    path = log.round_log(round_dir)
    log.append(path, "design.frozen", {
        "version": 1, "digest": "0" * 64, "records_only": False,
        "declared": {"question": [], "stage": [{"id": "B1", "after": [], "repo": "proj-a",
                                                "branch": "branch-b1", "slices": []}],
                     "trace": [], "commitment": []},
        "added": {"stages": ["B1"]}, "pending": []}, by="scout")

    found = folded(round_dir)

    assert [one.id for one in found.stages] == ["B1"]
    assert not exists.has_rows(versions.current(found).declared)


def test_a_records_only_fold_that_adds_rows_keeps_the_design_s_standing(round_dir,
                                                                       write_config):
    set_check(write_config, project=False)
    design(round_dir, stage("B1"))
    fold()
    verdicts.record(ROUND, report(round_dir, searched=False), by="critic")
    assert str(versions.standing(folded(round_dir))) == "publishable@v1"
    write_config("")

    design(round_dir, stage("B1"), row("E1", "B1", found=["make lint"], use="reuse"))
    frozen = fold(records_only=True, record=PTR)

    assert frozen.version == 2 and frozen.event["records_only"] is True
    assert str(versions.standing(folded(round_dir))) == "publishable@v2"


# -- the checker's search ----------------------------------------------------------------

def next_data(capsys) -> tuple[list[str], dict]:
    assert main(["next", ROUND]) == 0
    text = capsys.readouterr().out
    assert main(["next", ROUND, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    return text.splitlines(), data


def test_a_full_pass_over_a_version_with_rows_is_told_to_search_first(round_dir,
                                                                      write_config,
                                                                      capsys):
    write_config('[projects.proj-a]\nverifier_brief = ["Review check: own."]\n')
    design(round_dir, stage("B1"), row("E1", "B1"))
    fold()
    capsys.readouterr()

    lines, data = next_data(capsys)

    group = data["groups"][0]
    assert (group["step"], group["pass"]) == ("verify-design", "full")
    assert group["brief"] == [exists.FULL_LINE, "Review check: own."]
    briefs = [line for line in lines if line.startswith("brief:")]
    assert briefs == [f"brief: {exists.FULL_LINE}", "brief: Review check: own."]
    assert 'missed = "<path:line or command>"' in exists.FULL_LINE
    assert 'the report then says `exists = "searched"`' in exists.FULL_LINE
    assert not any(exists.FULL_LINE in json.dumps(one) for one in data["groups"][1:])


def test_a_re_check_is_told_the_search_of_what_the_diff_added(round_dir, capsys):
    design(round_dir, stage("B1"), row("E1", "B1"))
    fold()
    verdicts.record(ROUND, report(round_dir, verdict="fold-first"), by="critic")
    design(round_dir, stage("B1"), row("E1", "B1", mechanism="an index and its reader"))
    fold()
    capsys.readouterr()

    lines, data = next_data(capsys)

    group = data["groups"][0]
    assert (group["pass"], group["brief"]) == ("re-check", [exists.RECHECK_LINE])
    assert f"brief: {exists.RECHECK_LINE}" in lines
    assert "the stages the diff added or changed" in exists.RECHECK_LINE


def test_no_search_line_without_rows_or_where_no_pass_is_asked(round_dir, write_config,
                                                               capsys):
    set_check(write_config, project=False)
    design(round_dir, stage("B1"))
    fold()
    capsys.readouterr()
    _lines, data = next_data(capsys)
    assert "brief" not in data["groups"][0]

    design(round_dir, stage("B1"), row("E1", "B1"))
    fold(records_only=True, record=PTR)
    verdicts.record(ROUND, report(round_dir, design=2), by="critic")
    capsys.readouterr()
    lines, data = next_data(capsys)
    assert not any(exists.FULL_LINE in line or exists.RECHECK_LINE in line
                   for line in lines)


# -- the report --------------------------------------------------------------------------

def report(round_dir, verdict="publishable", *, design=1, pass_="full", searched=True,
           findings=(), name=None) -> object:
    keys = ['kind = "design"', f'verdict = "{verdict}"', f'pass = "{pass_}"',
            'by = "critic"', 'model = "a-model"', f"design = {design}"]
    if searched is True:
        keys.append('exists = "searched"')
    elif searched:
        keys.append(f'exists = "{searched}"')
    count = len(list(round_dir.glob("report-*.md"))) + 1
    path = round_dir / (name or f"report-{count}.md")
    path.write_text("# A report\n\n```toml rounds\n" + "\n".join(keys)
                    + "".join(f"\n\n{one}" for one in findings) + "\n```\n",
                    encoding="utf-8")
    return path


def finding(id_, severity="major", state="open", missed=None) -> str:
    lines = ["[[finding]]", f'id = "{id_}"', f'severity = "{severity}"',
             f'state = "{state}"', 'text = "the queue marks it already"']
    if missed is not None:
        lines.append(f'missed = "{missed}"')
    return "\n".join(lines)


@pytest.fixture(name="with_rows")
def with_rows_fixture(round_dir):
    design(round_dir, stage("B1"), row("E1", "B1"))
    fold()
    return round_dir


def test_a_full_pass_over_rows_without_the_word_is_refused(with_rows):
    with pytest.raises(Refused) as caught:
        verdicts.record(ROUND, report(with_rows, searched=False), by="critic")

    [unmet] = caught.value.unmet
    assert unmet.reason == ("v1 of the design of proj-a/a-round declares [[exists]] rows, "
                            "and the report of a full pass over it does not say the code "
                            "was searched")
    assert unmet.fix.endswith('add exists = "searched" at the top of the report\'s block')
    assert not [one for one in log.read(log.round_log(with_rows))
                if one["type"] == "verdict.recorded"]


def test_a_full_pass_that_searched_is_recorded_with_the_word(with_rows):
    done = verdicts.record(ROUND, report(with_rows), by="critic")

    assert done.event["exists"] == "searched"


def test_the_word_is_not_asked_of_a_re_check_or_a_version_without_rows(with_rows,
                                                                       write_config):
    verdicts.record(ROUND, report(with_rows, verdict="fold-first"), by="critic")
    design(with_rows, stage("B1"), row("E1", "B1", mechanism="an index and its reader"))
    fold()
    done = verdicts.record(ROUND, report(with_rows, design=2, pass_="re-check",
                                         searched=False), by="critic")
    assert "exists" not in done.event
    set_check(write_config, project=False)
    design(with_rows, stage("B1"))
    fold()
    done = verdicts.record(ROUND, report(with_rows, design=3, searched=False),
                           by="critic")
    assert "exists" not in done.event


def test_another_word_is_refused(with_rows):
    with pytest.raises(BadBlock) as caught:
        verdicts.record(ROUND, report(with_rows, searched="looked"), by="critic")

    [problem] = caught.value.problems
    assert problem.what == '`exists` is "looked", which is none of searched'


def test_a_missed_feature_on_a_major_is_kept_in_the_event(with_rows):
    done = verdicts.record(ROUND, report(with_rows, "fold-first", findings=[
        finding(L[1], missed="src/queue.py:254"),
        finding(L[2], state="fixed", missed="make lint")]), by="critic")

    assert [one.get("missed") for one in done.event["findings"]] == [
        "src/queue.py:254", "make lint"]


@pytest.mark.parametrize("severity", ["blocker", "minor", "note"])
def test_a_missed_feature_that_is_not_major_is_refused(with_rows, severity):
    with pytest.raises(BadBlock) as caught:
        verdicts.record(ROUND, report(with_rows, "fold-first", findings=[
            finding(L[1], severity, missed="src/queue.py:254")]), by="critic")

    [problem] = caught.value.problems
    assert problem.what == (f"the finding {L[1]} names what the [[exists]] rows missed "
                            f"and is {severity}: an existing feature the block missed is "
                            "a major finding")
    assert problem.fix == 'give it severity = "major"'


def test_a_missed_feature_restated_as_fixed_stays_major(with_rows):
    with pytest.raises(BadBlock):
        verdicts.record(ROUND, report(with_rows, findings=[
            finding(L[1], "minor", "fixed", missed="make lint")]), by="critic")


def test_a_publishable_report_with_an_open_missed_feature_is_refused(with_rows):
    with pytest.raises(BadBlock) as caught:
        verdicts.record(ROUND, report(with_rows, findings=[
            finding(L[1], missed="make lint")]), by="critic")

    assert "an open major" in caught.value.problems[0].what


@pytest.mark.parametrize("top", [
    ['kind = "build"', 'switches = "none"'], ['kind = "step"', 'step = "a-step"'],
    ['kind = "step"', 'step = "render"']])
def test_missed_is_a_key_of_a_design_report_s_finding_only(tmp_path, top):
    lines = [*top, 'verdict = "fold-first"', 'pass = "full"', 'by = "critic"',
             'model = "a-model"', 'stage = "B1"', f'head = "{"0" * 40}"', "",
             finding(L[1], missed="make lint"), 'goes = "fix"']
    if "render" in top[-1]:
        lines.append('page = "rounds"')
    path = tmp_path / "report.md"
    path.write_text("```toml rounds\n" + "\n".join(lines) + "\n```\n", encoding="utf-8")

    with pytest.raises(BadBlock) as caught:
        report_block.read(path)

    [problem] = caught.value.problems
    assert problem.what == ("`missed` is not a key of this `[[finding]]`: `missed` is a "
                            "key of a finding of a design report only")


def test_exists_is_a_key_of_a_design_report_only(tmp_path):
    path = tmp_path / "report.md"
    path.write_text("```toml rounds\nkind = \"build\"\nswitches = \"none\"\n"
                    'verdict = "publishable"\npass = "full"\nby = "c"\nmodel = "m"\n'
                    f'stage = "B1"\nhead = "{"0" * 40}"\nexists = "searched"\n```\n',
                    encoding="utf-8")

    with pytest.raises(BadBlock) as caught:
        report_block.read(path)

    assert caught.value.problems[0].what == (
        "`exists` is not a key of the block: a build report has none; it is a key of a "
        "design report")


def test_a_reread_of_a_design_report_reads_as_its_verdict_recorded_it(with_rows):
    path = report(with_rows, "fold-first", findings=[finding(L[1], missed="make lint")])
    verdicts.record(ROUND, path, by="critic")

    done = repairs.reread(ROUND, path, by="planner")

    assert done.event is None and "nothing to add" in done.said


def test_a_reread_of_an_old_design_report_adds_nothing(round_dir):
    path = log.round_log(round_dir)
    log.append(path, "design.frozen", {
        "version": 1, "digest": "0" * 64, "records_only": False,
        "declared": {"question": [], "stage": [], "trace": [], "commitment": []},
        "added": {}, "pending": []}, by="scout")
    old = report(round_dir, "fold-first", searched=False, findings=[finding(L[1])])
    log.append(path, "verdict.recorded", {
        "kind": "design", "pass": "full", "verdict": "fold-first", "design": 1,
        "model": "a-model", "by": "critic", "report": old.name,
        "sha256": hashlib.sha256(old.read_bytes()).hexdigest(),
        "findings": [{"id": L[1], "severity": "major", "state": "open",
                      "text": "the queue marks it already"}]}, by="critic")

    done = repairs.reread(ROUND, old, by="planner")

    assert done.event is None and "nothing to add" in done.said


# -- the setting -------------------------------------------------------------------------

def test_the_setting_is_on_by_default_and_a_project_s_own_value_is_read(write_config):
    assert settings.round_setting(settings.load(), "proj-a", "exists_check") is True
    write_config("[projects.proj-a]\nexists_check = false\n")
    read = settings.load()
    assert settings.round_setting(read, "proj-a", "exists_check") is False
    assert settings.round_setting(read, "proj-b", "exists_check") is True


@pytest.mark.parametrize("text", ['[defaults]\nexists_check = "no"\n',
                                  "[projects.proj-a]\nexists_check = 0\n"])
def test_a_value_that_is_not_true_or_false_is_refused(write_config, text):
    write_config(text)
    with pytest.raises(ConfigError) as caught:
        settings.load()
    assert "exists_check" in str(caught.value)


# -- one round, end to end ---------------------------------------------------------------

def test_a_round_from_its_refused_fold_to_publishable(round_dir, tree, capsys):
    at = tree.commit_id[:9]
    design(round_dir, stage("B1"))
    assert main(["fold", ROUND, "--as", "scout"]) != 0
    said = capsys.readouterr().err
    assert "B1 is named by no `[[exists]]` row" in said

    design(round_dir, stage("B1"), row("E1", "B1", found=["src/two.py:2"], use="extend",
                                       why="it marks archived notes too"),
           top=f'exists_at = "{at}"\n\n')
    assert main(["fold", ROUND, "--as", "scout"]) == 0
    capsys.readouterr()
    assert main(["next", ROUND]) == 0
    assert f"brief: {exists.FULL_LINE}" in capsys.readouterr().out

    unsearched = report(round_dir, searched=False)
    assert main(["verdict", ROUND, str(unsearched), "--as", "critic"]) != 0
    assert "does not say the code was searched" in capsys.readouterr().err
    assert main(["verdict", ROUND, str(report(round_dir)), "--as", "critic"]) == 0
    assert str(versions.standing(folded(round_dir))) == "publishable@v1"
