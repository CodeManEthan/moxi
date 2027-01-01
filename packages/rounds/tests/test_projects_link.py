"""rounds' link with projects: the remove refusal (a project stays while any build of any
round, open, finished or dropped, has it as its repo), the question an add puts (is the
project tracked with rounds) and the key a remove lets go of."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from moxi_rounds import log, opening, projects_link
from moxi_rounds import settings as own

ROUND = "proj-a/a-round"
BASE = "0" * 40


@pytest.fixture
def round_log(tmp_path, add_project, capsys):
    """`proj-a` with a rounds folder, `proj-b` beside it, and a round of `proj-a` that
    declared a stage in `proj-b`. Returns the round's log."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    add_project("proj-b")
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared", {"id": "B1", "repo": "proj-b", "branch": "work",
                                        "after": []}, by="planner")
    capsys.readouterr()
    return path


def commission(path, stage="B1"):
    log.append(path, "build.commissioned", {
        "stage": stage, "repo": "proj-b", "branch": "work", "base": BASE,
        "target": "main", "builder": "coder"}, by="planner")


def remove(key, capsys) -> tuple[int, str]:
    from moxi import cli

    code = cli.main(["projects", "remove", key])
    said = capsys.readouterr()
    return code, said.out + said.err


def test_a_project_no_build_names_is_removed(round_log, capsys):
    assert projects_link.refuse_remove(SimpleNamespace(key="proj-b")) is None
    assert remove("proj-b", capsys)[0] == 0


@pytest.mark.parametrize("ending", [None, "build.dropped", "finish.done"])
def test_a_project_a_build_names_is_not_removed_open_or_ended(round_log, capsys, ending):
    # Core's project unregister refused while any round build row, open or closed,
    # named the project as its repo, with the count and the rounds.
    commission(round_log)
    if ending is not None:
        log.append(round_log, ending, {"stage": "B1"}, by="planner")

    code, said = remove("proj-b", capsys)

    assert code != 0
    assert "project proj-b is the repo of 1 build of proj-a/a-round" in said
    assert remove("proj-b", capsys)[0] == code


def test_the_refusal_counts_every_build_of_every_round(round_log, capsys):
    commission(round_log)
    log.append(round_log, "build.dropped", {"stage": "B1"}, by="planner")
    commission(round_log)

    found = projects_link.refuse_remove(SimpleNamespace(key="PROJ-B"))

    assert found.startswith("project PROJ-B is the repo of 2 builds of proj-a/a-round,")


def test_a_round_log_that_cannot_be_read_refuses_and_is_named(round_log, capsys):
    with round_log.open("a", encoding="utf-8") as fh:
        fh.write("not an event\n")

    found = projects_link.refuse_remove(SimpleNamespace(key="proj-b"))

    assert found.startswith("the round log of proj-a/a-round can't be read")


# -- the question at an add, and the key a remove lets go of ------------------------------

QUESTION = (("rounds", "track"),)
ASKED = ("rounds asks: Keep track of this project's work with rounds? (suggested: yes); "
         "to set it later: moxi config set rounds tracked_projects --add proj-c")


def _list_fault(problem, fix):
    """A `ConfigError` on `tracked_projects`, as a read or a write that can't be made."""
    from moxi import config

    def refused(*_args, **_kwargs):
        raise config.ConfigError("config.toml", own.TRACKED, problem, fix)

    return refused


def _rounds_lines(written) -> list[str]:
    """Every note and warning projects shows for rounds, in the order a person reads."""
    return [line for line in (*written.notes, *written.warnings)
            if line.startswith("rounds")]


def _why(problem, fix) -> str:
    return f"config.toml: key '{own.TRACKED}': {problem}; fix: {fix}"


def _no_seen(key, problem, fix) -> str:
    """The whole line a person sees when a no could not be written."""
    return (f"rounds: rounds' {own.TRACKED} may still hold {key} ({_why(problem, fix)}); "
            f"to take it off: moxi config set rounds {own.TRACKED} --remove {key}")


def _yes_seen(key, problem, fix) -> str:
    """The whole line a person sees when a yes could not be written."""
    return (f"rounds's answer to 'track' failed (ConfigError: {_why(problem, fix)}), "
            f"so the project is added without it; to set it: "
            f"moxi config set rounds {own.TRACKED} --add {key}")


def tracked() -> list:
    return own.load()[own.TRACKED]


def add(key="proj-c", **answers):
    """Add the project `key`, a new folder, through projects' acts with `answers` by
    question key; gives what the add wrote."""
    from pathlib import Path

    acts = pytest.importorskip("moxi_projects.acts")
    root = Path.home() / "roots" / key
    root.mkdir(parents=True, exist_ok=True)
    return acts.add(key, root=str(root),
                    answers={("rounds", name): value for name, value in answers.items()})


@pytest.fixture
def listing(write_config, capsys):
    write_config("")
    capsys.readouterr()


def test_the_link_is_at_interface_3_with_one_question_yes_suggested():
    contributions = pytest.importorskip("moxi_projects.contributions")
    assert projects_link.INTERFACE == 3
    [question] = contributions._read_questions(
        "rounds", projects_link.questions({"key": "proj-c", "root": "/r", "kind": "project",
                                           "lead": None, "notes_root": None, "mint": None}))
    assert (question.key, question.text) == (
        "track", "Keep track of this project's work with rounds?")
    assert question.choices == ("yes", "no") and question.suggested == "yes"
    assert question.later == "moxi config set rounds tracked_projects --add proj-c"
    assert not getattr(projects_link, "ASKS_ON_SET", False)


def test_projects_loads_the_link_with_its_question_and_on_removed():
    contributions = pytest.importorskip("moxi_projects.contributions")
    [mine] = [one for one in contributions.load().loaded if one.module == "rounds"]
    assert mine.interface == 3
    assert mine.refuse_remove is projects_link.refuse_remove
    assert mine.on_removed is projects_link.on_removed
    assert mine.questions is projects_link.questions


def test_yes_puts_the_key_in_the_list(listing):
    added = add(track="yes")

    assert tracked() == ["proj-c"]
    assert {"module": "rounds", "key": "track", "value": "yes"} in added.answered
    assert not [one for one in added.asked if one.startswith("rounds asks")]


def test_no_leaves_the_project_off_the_list(listing):
    add(track="no")

    assert tracked() == []


def test_no_after_yes_takes_the_key_out_in_any_case(write_config, capsys):
    write_config('tracked_projects = ["PROJ-C", "proj-d"]\n')
    added = add(track="yes")
    assert tracked() == ["PROJ-C", "proj-d"]

    said = projects_link.answer(added.project, "track", "no")

    assert said == "proj-c is no longer tracked with rounds"
    assert tracked() == ["proj-d"]
    assert projects_link.answer(added.project, "track", "no") is None


def test_an_add_with_nobody_to_ask_turns_nothing_on_and_names_the_command(listing):
    added = add()

    assert ASKED in added.asked
    assert tracked() == []


def test_a_terminal_add_with_nobody_to_ask_prints_the_line(listing, capsys):
    from pathlib import Path

    from moxi import cli

    root = Path.home() / "roots" / "proj-c"
    root.mkdir(parents=True)
    assert cli.main(["projects", "add", "proj-c", "--root", str(root)]) == 0

    assert f"not asked: {ASKED}" in capsys.readouterr().err
    assert tracked() == []


def test_a_removed_project_s_key_goes_and_its_own_table_stays(write_config, capsys):
    write_config('tracked_projects = ["proj-d", "Proj-C"]\n'
                 '[projects.proj-c]\nflow = "fix"\n')
    add(track="yes")

    code, said = remove("proj-c", capsys)

    assert code == 0
    assert tracked() == ["proj-d"]
    assert own.project_table(own.load(), "proj-c") == {"flow": "fix"}
    assert "tracked_projects" not in said
    # A new project of that name starts untracked.
    added = add()
    assert tracked() == ["proj-d"] and ASKED in added.asked


def test_a_list_that_cannot_be_cleared_names_the_command_and_the_remove_stands(
        listing, capsys, monkeypatch):
    from moxi import config

    add(track="yes")

    def refused(*_args, **_kwargs):
        raise config.ConfigError("config.toml", "tracked_projects", "is locked", "wait")

    monkeypatch.setattr(config, "remove_item", refused)

    code, said = remove("proj-c", capsys)

    assert code == 0
    assert "moxi config set rounds tracked_projects --remove proj-c" in said
    from moxi_projects import api

    with pytest.raises(api.NotFound):
        api.get("proj-c")


def test_a_no_whose_list_cannot_be_read_names_remove_and_a_yes_names_add(
        listing, monkeypatch):
    # The file is empty and the read fails, so whether the key stands in the list is
    # not known. A no names the command that takes it off; a yes still names --add.
    monkeypatch.setattr(own, "load", _list_fault("can't be read", "repair the file"))

    denied = add(track="no")
    added = add(key="proj-d", track="yes")

    no_line = _no_seen("proj-c", "can't be read", "repair the file")
    yes_line = _yes_seen("proj-d", "can't be read", "repair the file")
    assert _rounds_lines(denied) == [no_line]
    assert "--remove" in no_line and "--add" not in no_line
    assert _rounds_lines(added) == [yes_line]
    assert "--add" in yes_line and "--remove" not in yes_line


def test_a_no_whose_list_cannot_be_written_names_remove_and_a_yes_names_add(
        write_config, capsys, monkeypatch):
    from moxi import config

    write_config('tracked_projects = ["proj-c"]\n')
    capsys.readouterr()
    fault = _list_fault("is locked", "wait")
    monkeypatch.setattr(config, "remove_item", fault)
    monkeypatch.setattr(config, "add_item", fault)

    denied = add(track="no")
    added = add(key="proj-d", track="yes")

    no_line = _no_seen("proj-c", "is locked", "wait")
    yes_line = _yes_seen("proj-d", "is locked", "wait")
    assert _rounds_lines(denied) == [no_line]
    assert "--remove" in no_line and "--add" not in no_line
    assert tracked() == ["proj-c"]
    assert _rounds_lines(added) == [yes_line]
    assert "--add" in yes_line and "--remove" not in yes_line
    assert tracked() == ["proj-c"]


def test_the_refusal_is_unchanged_beside_the_question(round_log, capsys):
    commission(round_log)
    write = projects_link.on_removed(SimpleNamespace(key="proj-b"))

    assert write is None
    assert remove("proj-b", capsys)[0] != 0
