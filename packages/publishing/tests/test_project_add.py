"""publishing's questions at `moxi projects add`: put only for a root in a git repo, the
`project_add.*` settings as presets, and the acts on each answer; and `mark_public`, the
act projects calls for a repo it made public."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from conftest import git, write_config

from moxi_repo.api import quote_arg

from moxi_publishing import approval, cli, flag
from moxi_publishing import projects_link as link


def fields(root, mint=None) -> dict:
    return {"key": "proj-a", "root": str(root), "kind": "project", "lead": None,
            "notes_root": None, "mint": mint}


def by_key(put) -> dict:
    return {q["key"]: q for q in put}


def project(root) -> SimpleNamespace:
    return SimpleNamespace(key="proj-a", root=str(root))


def test_no_question_for_a_root_in_no_git_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert link.questions(fields(plain)) is None
    assert link.questions(fields(tmp_path / "not-yet", mint="dir")) is None


def test_a_no_for_push_approval_outside_a_git_repo_returns_none(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert link.answer(project(plain), "push_approval", "no") is None


def test_a_root_in_a_repo_or_one_create_makes_a_repo_gets_both_questions(repo, tmp_path):
    put = by_key(link.questions(fields(repo / "src")))
    assert list(put) == ["clean_history", "push_approval", "approval_branches"]
    assert put["clean_history"]["text"] == ("Keep this repo's history publishable (clean "
                                            "commit messages, no private text)?")
    assert put["clean_history"]["suggested"] == "yes"
    assert put["clean_history"]["later"] == (
        f"moxi publishing clean-history enable {repo / 'src'}")
    assert put["push_approval"]["text"] == ("Ask for approval before agents push to some "
                                            "branches?")
    assert put["push_approval"]["suggested"] == "no"
    assert put["approval_branches"]["after"] == ["push_approval", "yes"]
    assert put["approval_branches"].get("suggested") is None
    assert all(q["preset"] is None for q in put.values())
    assert link.questions(fields(tmp_path / "new", mint="git")) is not None


def test_a_root_with_a_space_is_quoted_in_the_command(repo, tmp_path):
    spaced = tmp_path / "my proj"
    spaced.mkdir()
    (spaced / ".git").mkdir()
    put = by_key(link.questions(fields(spaced)))
    assert put["clean_history"]["later"] == (
        f"moxi publishing clean-history enable {quote_arg(str(spaced))}")
    assert quote_arg(str(spaced)) != str(spaced)


@pytest.mark.parametrize("text, presets", [
    ('[project_add]\nclean_history = "yes"\npush_approval = "no"\n',
     {"clean_history": "yes", "push_approval": "no", "approval_branches": None}),
    ('[project_add]\nclean_history = "no"\npush_approval = "yes"\n'
     'approval_branches = ["main", "release/*"]\n',
     {"clean_history": "no", "push_approval": "yes", "approval_branches": "main release/*"}),
    ('[project_add]\npush_approval = "yes"\n',
     {"clean_history": None, "push_approval": "yes", "approval_branches": None}),
    ('[project_add]\npush_approval = "ask"\napproval_branches = ["main"]\n',
     {"clean_history": None, "push_approval": None, "approval_branches": None}),
])
def test_the_settings_answer_for_the_machine(repo, text, presets):
    write_config("publishing", text)
    put = by_key(link.questions(fields(repo)))
    assert {key: q["preset"] for key, q in put.items()} == presets


def test_a_config_that_cant_be_read_asks_both(repo):
    write_config("publishing", '[project_add]\nclean_history = "always"\n')
    put = by_key(link.questions(fields(repo)))
    assert put["clean_history"]["preset"] is None and put["push_approval"]["preset"] is None


def test_yes_to_clean_history_turns_it_on_and_no_leaves_it_off(repo, names):
    assert link.answer(project(repo), "clean_history", "no") == "clean history left off"
    assert not flag.is_clean(str(repo))
    said = link.answer(project(repo), "clean_history", "yes")
    assert said == f"{repo} keeps a clean history ({flag.CLEAN})"
    assert flag.is_clean(str(repo))
    assert link.answer(project(repo), "clean_history", "yes") == (
        f"{repo} already keeps a clean history")


def test_the_branches_named_turn_push_approval_on_and_none_leaves_it_off(repo):
    assert link.answer(project(repo), "push_approval", "yes") is None
    assert link.answer(project(repo), "approval_branches", "  ") == (
        "push approval left off: no branch was named")
    assert flag.piece_settings(str(repo), approval.PIECE_ID) is None
    said = link.answer(project(repo), "approval_branches", "main, release/*")
    assert said.startswith("an agent's push of main release/*")
    assert flag.piece_settings(str(repo), approval.PIECE_ID)[approval.BRANCH] == [
        "main", "release/*"]


def test_a_branch_approval_refuses_raises_with_its_text(repo):
    with pytest.raises(flag.Failure, match="--branch: "):
        link.answer(project(repo), "approval_branches", "refs/heads/main")
    assert flag.piece_settings(str(repo), approval.PIECE_ID) is None


def test_the_questions_fit_projects_contract(repo):
    contributions = pytest.importorskip("moxi_projects.contributions")
    put = contributions._read_questions("publishing", link.questions(fields(repo)))
    assert [q.key for q in put] == ["clean_history", "push_approval", "approval_branches"]


def mine(asked: list[str]) -> list[str]:
    """The lines of `asked` that are publishing's: another installed module may ask too."""
    return [one for one in asked if one.startswith("publishing asks: ")]


def test_a_project_add_names_the_commands_without_answers_and_applies_a_yes_setting(
        repo, names, tmp_path):
    acts = pytest.importorskip("moxi_projects.acts")
    added = acts.add("proj-a", root=str(repo))
    assert mine(added.asked) == [
        "publishing asks: Keep this repo's history publishable (clean commit messages, no "
        f"private text)? (suggested: yes); to set it later: moxi publishing clean-history "
        f"enable {repo}",
        "publishing asks: Ask for approval before agents push to some branches? "
        f"(suggested: no); to set it later: moxi publishing approval enable {repo} "
        "--branch PATTERN"]
    assert not flag.is_clean(str(repo))
    write_config("publishing", '[project_add]\nclean_history = "yes"\n'
                               'push_approval = "yes"\napproval_branches = ["main"]\n')
    other = tmp_path / "proj-b"
    import shutil

    shutil.copytree(repo, other, symlinks=True)
    added = acts.add("proj-b", root=str(other))
    assert mine(added.asked) == [] and added.warnings == []
    assert flag.is_clean(str(other))
    assert flag.piece_settings(str(other), approval.PIECE_ID)[approval.BRANCH] == ["main"]


# -- a repo left out of project add ------------------------------------------------------

def test_a_left_out_repo_answered_yes_turns_nothing_on_and_says_why(repo, names, capsys):
    assert cli.main(["project-add", "disable", str(repo)]) == 0
    assert "is left out of project add" in capsys.readouterr().out
    assert flag.is_left_out(str(repo))
    said = link.answer(project(repo), "clean_history", "yes")
    assert said == (f"clean history left off: {repo} is left out of project add "
                    f"({flag.LEFT_OUT}); to turn it on there, moxi publishing "
                    f"clean-history enable {quote_arg(str(repo))}")
    assert not flag.is_clean(str(repo))
    said = link.answer(project(repo), "push_approval", "yes")
    assert said.startswith("push approval left off: ") and "approval enable" in said
    assert link.answer(project(repo), "approval_branches", "main") is None
    assert flag.piece_settings(str(repo), approval.PIECE_ID) is None
    # The verbs themselves still act there.
    assert link.answer(project(repo), "push_approval", "no") is None


def test_an_unmarked_repo_answered_yes_turns_both_on(repo, names, capsys):
    assert cli.main(["project-add", "disable", str(repo)]) == 0
    assert cli.main(["project-add", "enable", str(repo)]) == 0
    assert capsys.readouterr().out.strip().endswith("is no longer left out of project add")
    assert not flag.is_left_out(str(repo))
    assert cli.main(["project-add", "enable", str(repo)]) == 0
    assert "nothing changed" in capsys.readouterr().out
    link.answer(project(repo), "clean_history", "yes")
    link.answer(project(repo), "approval_branches", "main")
    assert flag.is_clean(str(repo))
    assert flag.piece_settings(str(repo), approval.PIECE_ID)[approval.BRANCH] == ["main"]


def test_yes_presets_skip_a_left_out_repo_and_act_in_an_unmarked_one(repo, names,
                                                                      tmp_path):
    acts = pytest.importorskip("moxi_projects.acts")
    import shutil

    write_config("publishing", '[project_add]\nclean_history = "yes"\n'
                               'push_approval = "yes"\napproval_branches = ["*"]\n')
    other = tmp_path / "proj-b"
    shutil.copytree(repo, other, symlinks=True)
    link.leave_out(str(repo))
    added = acts.add("proj-a", root=str(repo))
    assert mine(added.asked) == [] and added.warnings == []
    assert not flag.is_clean(str(repo))
    assert flag.piece_settings(str(repo), approval.PIECE_ID) is None
    said = [note for note in added.notes if note.startswith("publishing: ")]
    assert [note.split(" left off: ")[0] for note in said] == [
        "publishing: clean history", "publishing: push approval"]
    assert all(f"is left out of project add ({flag.LEFT_OUT})" in n for n in said)
    added = acts.add("proj-b", root=str(other))
    assert mine(added.asked) == [] and added.warnings == []
    assert flag.is_clean(str(other))
    assert flag.piece_settings(str(other), approval.PIECE_ID)[approval.BRANCH] == ["*"]


# -- the public mark for a repo projects made public ---------------------------------------

def test_mark_public_marks_an_unmarked_repo_as_the_command_does(repo, names, tmp_path):
    import shutil

    other = tmp_path / "proj-b"
    shutil.copytree(repo, other, symlinks=True)
    said = link.mark_public(project(repo), "example/proj-a")
    assert said[0] == (f"marked {repo} public ({flag.FLAG}); it keeps a clean history "
                       f"({flag.CLEAN})")
    assert flag.is_public(str(repo)) and flag.is_clean(str(repo))
    assert set(flag.registered(str(repo))) >= set(flag.PIECES)
    assert flag.config_get(str(repo), flag.GITHUB) == "example/proj-a"
    assert not any(line.startswith(("note:", "warning:")) for line in said)
    # The command's own lines, for a repo that differs only in its path.
    printed = flag.enable(str(other), github="example/proj-a")
    assert [line.replace(str(other), str(repo)) for line in printed] == said


def test_mark_public_gives_back_every_line_the_command_prints(repo):
    said = link.mark_public(project(repo), None)
    assert flag.is_public(str(repo))
    assert said[-2] == ("note: no GitHub repo is known; name it with: moxi publishing "
                        f"enable {repo} --github OWNER/REPO")
    assert said[-1].startswith("warning: secrets' private names list is empty")


def test_mark_public_on_a_repo_marked_already_keeps_what_it_has(repo, names):
    flag.enable(str(repo), github="example/proj-a", sets=["drop-trailer=Claude-Session"])
    before = flag.registered(str(repo))
    said = link.mark_public(project(repo), "example/proj-a")
    assert said[0].startswith(f"marked {repo} public")
    assert flag.is_public(str(repo))
    assert flag.registered(str(repo)) == before
    assert flag.config_get(str(repo), flag.GITHUB) == "example/proj-a"


def test_mark_public_leaves_a_left_out_repo_alone_and_says_why(repo, names):
    link.leave_out(str(repo))
    before = git(repo, "config", "--local", "--list").stdout
    said = link.mark_public(project(repo), "example/proj-a")
    assert said == [f"the public mark left off: {repo} is left out of project add "
                    f"({flag.LEFT_OUT}); to turn it on there, moxi publishing enable "
                    f"{quote_arg(str(repo))} --github example/proj-a"]
    assert not flag.is_public(str(repo)) and not flag.is_clean(str(repo))
    assert flag.registered(str(repo)) == {}
    assert git(repo, "config", "--local", "--list").stdout == before
    assert link.mark_public(project(repo), None)[0].endswith(
        f"moxi publishing enable {quote_arg(str(repo))}")
    # The command itself still acts there.
    assert flag.enable(str(repo), github="example/proj-a")[0].startswith("marked ")


def test_mark_public_on_a_path_that_is_no_repo_raises_and_writes_nothing(gitenv, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(flag.Failure, match="no git work tree at "):
        link.mark_public(project(plain), "example/plain")
    assert list(plain.iterdir()) == []
    with pytest.raises(flag.Failure, match="no git work tree at "):
        link.mark_public(project(tmp_path / "missing"), "example/missing")
    assert not (tmp_path / "missing").exists()


def test_mark_public_refuses_a_github_name_that_is_no_owner_and_repo(repo, names):
    with pytest.raises(flag.Failure, match="write it OWNER/REPO; nothing was written"):
        link.mark_public(project(repo), "proj-a")
    assert not flag.is_public(str(repo)) and flag.registered(str(repo)) == {}


def test_a_projects_that_reads_interface_3_loads_the_link_with_mark_public():
    contributions = pytest.importorskip("moxi_projects.contributions")
    loaded = contributions.load()
    assert not [why for module, why in loaded.unloadable if module == "publishing"]
    mine = [c for c in loaded.loaded if c.module == "publishing"]
    assert len(mine) == 1 and mine[0].interface == link.INTERFACE == 3
    assert callable(link.mark_public)
    # What projects reads of the link is all there whether or not it knows the function,
    # so a projects that knows no such function passes over it.
    assert mine[0].questions is link.questions and mine[0].answer is link.answer
