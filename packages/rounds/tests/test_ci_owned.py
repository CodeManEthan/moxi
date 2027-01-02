"""The branch a build owns on its project's repo: which commits may go out, the name
written down before the branch is made, the push under one pinned address, a new tip, a
crash before and after the push, and every doubt that ends in no push. The repo is a
bare one in a folder, reached in place of the address the yes names; gh is the
stand-in; nothing leaves the computer."""

from __future__ import annotations

import re
import subprocess
from dataclasses import replace
from pathlib import Path

import gh_kit
import pytest
from gh_kit import LOGIN, SLUG, Gh

from moxi import git as core_git

from moxi_rounds import builds, ci_owned, ci_yes, commissioning, log, opening, write
from moxi_rounds import state as states

PROJECT = "proj-a"
ENTRY = ci_yes.parse(f"{PROJECT}={SLUG}:private@{LOGIN}")
OTHER_ENTRY = ci_yes.parse(f"{PROJECT}={SLUG}:private@grace-example")
PATHS = gh_kit.paths_for()
TOKEN = "ghp_named_account_stand_in"


def _git_version() -> tuple[int, ...]:
    said = subprocess.run(["git", "version"], capture_output=True, text=True,
                          check=True).stdout
    found = re.search(r"(\d+)\.(\d+)\.(\d+)", said)
    return tuple(int(one) for one in found.groups()) if found else (0,)


#: The pushes need a git that empties origin's push addresses for one command.
needs_git = pytest.mark.skipif(_git_version() < (2, 46, 0),
                               reason=f"git older than {ci_owned.OLDEST_GIT}")


@pytest.fixture
def gh(tmp_path, monkeypatch) -> Gh:
    gh = Gh(tmp_path / "gh-bin").install(monkeypatch)
    gh.answer(PATHS["repo"], gh_kit.repo_body())
    gh.answer("user", {"login": LOGIN})
    gh.token(LOGIN, TOKEN)
    return gh


@pytest.fixture
def repo(git_repo, tmp_path):
    from moxi import cli

    assert cli.main(["projects", "add", PROJECT, "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", PROJECT, "--notes-root",
                     str(tmp_path / "notes")]) == 0
    git_repo.git("config", "user.name", "coder")
    git_repo.git("config", "user.email", "coder@example.test")
    git_repo.git("remote", "add", "origin", f"https://github.com/{SLUG}.git")
    return git_repo


@pytest.fixture
def bare(repo, tmp_path, monkeypatch) -> Path:
    """The repo on GitHub: a bare one in a folder, holding main as it is here, and the
    one address every push and read goes to."""
    found = tmp_path / "remote.git"
    repo.git("init", "-q", "--bare", "-b", "main", str(found))
    repo.git("push", "-q", str(found), "main:refs/heads/main")
    monkeypatch.setattr(ci_owned, "address", lambda _entry: found.as_posix())
    return found


#: Each stage in a round of its own, with its branch.
STAGES = {"B1": ("a-round", "one"), "B2": ("b-round", "two"), "B3": ("c-round", "three")}


@pytest.fixture
def where(repo, tmp_path) -> Where:
    for stage, (slug, branch) in STAGES.items():
        opening.open_round(f"{PROJECT}/{slug}", description="a placeholder round",
                           by="planner", flow="fix")
        log.append(Where(tmp_path)[stage].round_log, "stage.declared",
                   {"id": stage, "repo": PROJECT, "branch": branch, "after": []},
                   by="planner")
    return Where(tmp_path)


class Where(dict):
    """The round of each stage, as `write.Where`, by the stage's id."""

    def __init__(self, tmp_path: Path):
        super().__init__({stage: write.Where(PROJECT, tmp_path / "notes" / "rounds", slug)
                          for stage, (slug, _branch) in STAGES.items()})


def commissioned(repo, stage: str, *files: str):
    made = commissioning.commission(f"{PROJECT}/{STAGES[stage][0]}", stage,
                                    builder="coder", by="planner")
    tree = type(repo)(made.worktree)
    for name in files or (f"{stage}.txt",):
        tree.commit(name, f"the work of {stage}")
    return tree


def remote_heads(repo, bare: Path) -> dict[str, str]:
    listed = repo.git("--git-dir", str(bare), "for-each-ref", "--format=%(refname) %(objectname)")
    return dict(line.split() for line in listed.splitlines())


def owned_heads(repo, bare: Path) -> dict[str, str]:
    return {ref: commit for ref, commit in remote_heads(repo, bare).items()
            if ref.startswith("refs/heads/moxi/")}


def push(where: Where, stage: str, entry: ci_yes.Entry = ENTRY) -> ci_owned.Outcome:
    return ci_owned.push(where[stage], stage, entry, settings=None, by="coder")


def acts(where: Where, stage: str) -> list[tuple[str, str | None]]:
    state = states.fold(log.read_round(where[stage].round_log))
    build = builds.current(state, stage)
    return [(one["act"], one.get("commit")) for one in ci_owned.records(state, build)]


def land(repo, where: Where, stage: str, tree, *, extra: str | None = None) -> str:
    """Merge the build's branch into main here as a finish does, and record it."""
    tip = tree.rev()
    before = repo.rev("main")
    repo.git("merge", "-q", "--no-ff", "--no-edit", "--no-commit", tip)
    if extra is not None:
        (repo.root / extra).write_text("a change of the merge's own\n", encoding="utf-8")
        repo.git("add", extra)
    repo.git("commit", "-q", "-m", f"Merge {stage}")
    landing = repo.rev("main")
    for kind, fields in (("finish.action", {"stage": stage, "tip": tip, "id": "merge",
                                            "kind": "merge", "state": "ok",
                                            "landing": landing, "target_before": before}),
                         ("finish.done", {"stage": stage, "tip": tip})):
        log.append(where[stage].round_log, kind, fields, by="coder")
    return landing


def record(where: Where, stage: str, act: str, name: str, commit: str,
           entry: ci_yes.Entry = ENTRY) -> None:
    log.append(where[stage].round_log, ci_owned.BRANCH,
               {"stage": stage, "act": act, "name": name, "commit": commit,
                "entry": entry.text()}, by="coder")


# -- a build's own commits reach a new recorded branch -----------------------------------


@needs_git
def test_a_build_s_own_commits_reach_a_new_branch_named_before_it_is_made(repo, bare, where,
                                                                         gh):
    tree = commissioned(repo, "B1")

    done = push(where, "B1")

    assert done.ok, done.words
    assert re.fullmatch(r"moxi/one-[a-z0-9]{6}", done.name)
    assert owned_heads(repo, bare) == {f"refs/heads/{done.name}": tree.rev()}
    assert acts(where, "B1") == [(act, tree.rev()) for act in ("named", "began", "pushed")]
    state = states.fold(log.read_round(where["B1"].round_log))
    first = ci_owned.records(state, builds.current(state, "B1"))[0]
    assert (first["name"], first["entry"], first.get("was")) == (done.name, ENTRY.text(),
                                                                 None)


@needs_git
def test_a_new_tip_moves_the_branch_from_the_commit_on_record(repo, bare, where, gh):
    tree = commissioned(repo, "B1")
    first = push(where, "B1")
    tree.commit("more.txt", "more work")

    again = push(where, "B1")

    assert again.ok and again.name == first.name
    assert owned_heads(repo, bare) == {f"refs/heads/{first.name}": tree.rev()}
    state = states.fold(log.read_round(where["B1"].round_log))
    named = ci_owned.records(state, builds.current(state, "B1"))[3]
    assert (named["act"], named["was"]) == ("named", first.commit)


@needs_git
def test_a_push_at_the_tip_already_pushes_nothing_again(repo, bare, where, gh):
    commissioned(repo, "B1")
    push(where, "B1")
    done = push(where, "B1")
    assert done.ok and "at the tip already" in done.words
    assert [act for act, _ in acts(where, "B1")] == ["named", "began", "pushed"]


@needs_git
def test_no_tags_and_no_submodules_go_whatever_git_s_settings_say(repo, bare, where, gh):
    tree = commissioned(repo, "B1")
    tree.git("tag", "-a", "v1", "-m", "a tag")
    for key, value in (("push.followTags", "true"), ("push.recurseSubmodules", "on-demand"),
                       ("submodule.recurse", "true")):
        repo.git("config", key, value)

    assert push(where, "B1").ok
    assert not [ref for ref in remote_heads(repo, bare) if ref.startswith("refs/tags/")]


@needs_git
def test_a_push_address_of_the_person_s_own_is_not_pushed_to(repo, bare, where, gh,
                                                            tmp_path):
    own = tmp_path / "own.git"
    repo.git("init", "-q", "--bare", str(own))
    repo.git("config", "core.sshCommand", "false")
    repo.git("remote", "set-url", "--push", "origin", f"git@github.com:{SLUG}.git")
    config = (repo.root / ".git" / "config").read_text(encoding="utf-8")
    commissioned(repo, "B1")

    done = push(where, "B1")

    assert done.ok, done.words
    assert (repo.root / ".git" / "config").read_text(encoding="utf-8") == config


@needs_git
def test_two_builds_landed_one_after_the_other_with_main_not_pushed(repo, bare, where, gh):
    one = commissioned(repo, "B1")
    assert push(where, "B1").ok
    land(repo, where, "B1", one)
    two = commissioned(repo, "B2")
    assert push(where, "B2").ok
    land(repo, where, "B2", two)
    three = commissioned(repo, "B3")

    done = push(where, "B3")

    assert done.ok, done.words
    assert owned_heads(repo, bare)[f"refs/heads/{done.name}"] == three.rev()
    assert remote_heads(repo, bare)["refs/heads/main"] != repo.rev("main")


# -- a foreign commit stops the push -----------------------------------------------------


def _stopped(where, stage: str, stop: str, repo, bare) -> ci_owned.Outcome:
    before = remote_heads(repo, bare)
    done = push(where, stage)
    assert not done.ok and done.stop == stop, done.words
    assert remote_heads(repo, bare) == before
    return done


@needs_git
def test_a_commit_made_on_main_by_hand_stops_the_push(repo, bare, where, gh):
    repo.commit("by-hand.txt", "a commit of the person's own")
    repo.commit("by-hand-2.txt", "another")
    commissioned(repo, "B1")
    done = _stopped(where, "B1", ci_owned.FOREIGN, repo, bare)
    assert done.words == ("main has 2 commits that GitHub doesn't have and that no build "
                          "sent there. Push main first. Nothing was pushed.")
    assert acts(where, "B1") == []


@needs_git
def test_a_landing_whose_push_was_never_made_stops_the_next(repo, bare, where, gh):
    one = commissioned(repo, "B1")
    record(where, "B1", ci_owned.NAMED, "moxi/one-aaaaaa", one.rev())
    land(repo, where, "B1", one)
    commissioned(repo, "B2")
    assert "main has 2 commits" in _stopped(where, "B2", ci_owned.FOREIGN, repo, bare).words


@needs_git
def test_a_landing_from_before_the_entry_stops_the_next(repo, bare, where, gh):
    one = commissioned(repo, "B1")
    land(repo, where, "B1", one)
    commissioned(repo, "B2")
    _stopped(where, "B2", ci_owned.FOREIGN, repo, bare)


@needs_git
def test_a_landing_under_another_entry_stops_the_next(repo, bare, where, gh):
    one = commissioned(repo, "B1")
    record(where, "B1", ci_owned.PUSHED, "moxi/one-aaaaaa", one.rev(), entry=OTHER_ENTRY)
    land(repo, where, "B1", one)
    commissioned(repo, "B2")
    _stopped(where, "B2", ci_owned.FOREIGN, repo, bare)


@needs_git
def test_a_recorded_merge_whose_files_differ_from_the_tip_stops_the_next(repo, bare, where,
                                                                        gh):
    one = commissioned(repo, "B1")
    assert push(where, "B1").ok
    land(repo, where, "B1", one, extra="slipped-in.txt")
    commissioned(repo, "B2")
    assert "main has 1 commit " in _stopped(where, "B2", ci_owned.FOREIGN, repo, bare).words


@needs_git
def test_another_open_build_s_commit_stops_the_push(repo, bare, where, gh):
    three = commissioned(repo, "B3")
    two = commissioned(repo, "B2")
    two.git("merge", "-q", "--no-edit", three.rev())
    done = _stopped(where, "B2", ci_owned.FOREIGN, repo, bare)
    assert done.words.startswith("two holds 1 commit that GitHub doesn't have")


@needs_git
def test_the_target_ahead_on_github_stops_the_push(repo, bare, where, gh, tmp_path):
    other = type(repo)(tmp_path / "elsewhere")
    repo.git("clone", "-q", str(bare), str(other.root))
    other.commit("theirs.txt", "somebody else's push")
    other.git("push", "-q", "origin", "main")
    commissioned(repo, "B1")
    done = _stopped(where, "B1", ci_owned.AHEAD, repo, bare)
    assert done.words == ("main on GitHub is ahead. Pull it, merge it into the build and "
                          "check again. Nothing was pushed.")


# -- the yes, the address, the name ------------------------------------------------------


def test_a_changed_yes_stops_the_push_and_records_nothing(repo, bare, where, gh):
    commissioned(repo, "B1")
    gh.answer("user", {"login": "grace-example"})
    done = _stopped(where, "B1", ci_owned.YES_ENDED, repo, bare)
    assert done.words.startswith("The yes for proj-a has ended: gh acts as grace-example")
    assert acts(where, "B1") == []


def test_a_yes_that_can_t_be_read_stops_the_push_apart_from_an_ended_one(repo, bare, where,
                                                                        gh):
    commissioned(repo, "B1")
    gh.fail("user", "error connecting to api.github.com")
    done = _stopped(where, "B1", ci_owned.YES_UNREAD, repo, bare)
    assert "tried again" in done.words
    assert acts(where, "B1") == []


@needs_git
def test_an_address_rewritten_by_instead_of_stops_the_push(repo, bare, where, gh, tmp_path):
    repo.git("config", f"url.{tmp_path / 'mirror'}/.insteadOf", bare.as_posix())
    commissioned(repo, "B1")
    done = _stopped(where, "B1", ci_owned.ADDRESS, repo, bare)
    assert "insteadof" in done.words.lower() and "take it out" in done.words


def test_a_git_that_does_not_empty_the_push_addresses_is_told_which_does(repo, bare, where,
                                                                        gh, monkeypatch):
    repo.git("remote", "set-url", "--push", "origin", f"https://github.com/{SLUG}")
    monkeypatch.setattr(ci_owned, "_pinned",
                        lambda url: ("-c", f"remote.origin.pushurl={url}"))
    commissioned(repo, "B1")
    done = _stopped(where, "B1", ci_owned.ADDRESS, repo, bare)
    assert f"Git {ci_owned.OLDEST_GIT} or later does: update git" in done.words


@needs_git
def test_a_name_already_taken_is_never_pushed_over(repo, bare, where, gh, monkeypatch):
    tree = commissioned(repo, "B1")
    repo.git("push", "-q", str(bare), "main:refs/heads/moxi/one-aaaaaa")
    monkeypatch.setattr(ci_owned.secrets, "choice", lambda _letters: "a")
    done = _stopped(where, "B1", ci_owned.TAKEN, repo, bare)
    assert "every name Moxi tried for one is taken" in done.words
    assert remote_heads(repo, bare)["refs/heads/moxi/one-aaaaaa"] != tree.rev()


@needs_git
def test_a_branch_moved_by_somebody_else_is_left_alone(repo, bare, where, gh):
    tree = commissioned(repo, "B1")
    name = push(where, "B1").name
    repo.git("push", "-q", "-f", str(bare), f"main:refs/heads/{name}")
    tree.commit("more.txt", "more work")
    done = _stopped(where, "B1", ci_owned.TAKEN, repo, bare)
    assert "which Moxi didn't put there, so it is left alone" in done.words


@needs_git
def test_a_hook_that_refuses_the_push_is_quoted_and_no_push_is_recorded(repo, bare, where,
                                                                       gh):
    hook = repo.root / ".git" / "hooks" / "pre-push"
    hook.write_text("#!/bin/sh\necho 'repo: refused by a guard' >&2\nexit 1\n",
                    encoding="utf-8")
    hook.chmod(0o755)
    tree = commissioned(repo, "B1")
    done = _stopped(where, "B1", ci_owned.REFUSED, repo, bare)
    assert done.words.endswith("repo: refused by a guard")
    assert acts(where, "B1") == [(act, tree.rev()) for act in ("named", "began", "not pushed")]


# -- a crash before and after the push ---------------------------------------------------


@needs_git
def test_after_a_crash_before_the_push_the_recorded_name_is_made(repo, bare, where, gh):
    tree = commissioned(repo, "B1")
    record(where, "B1", ci_owned.NAMED, "moxi/one-bbbbbb", tree.rev())

    done = push(where, "B1")

    assert done.ok and done.name == "moxi/one-bbbbbb"
    assert owned_heads(repo, bare) == {"refs/heads/moxi/one-bbbbbb": tree.rev()}


@needs_git
@pytest.mark.parametrize("reply", ["timeout", "remote failure"])
def test_an_unanswered_push_is_recovered_at_the_commit_it_began_with(
        repo, bare, where, gh, monkeypatch, reply):
    tree = commissioned(repo, "B1")
    run = ci_owned._git
    sent = []

    def lose_answer(root, *args, **kwargs):
        answer = run(root, *args, **kwargs)
        if "push" in args:
            assert answer.ok and not sent
            sent.append(args[-1])
            if reply == "remote failure":
                line = (f"To {bare.as_posix()}\r\n!\t{args[-1]}\t[remote failure] "
                        "(remote failed to report status)\r\nDone\r\n")
                return replace(answer, state=core_git.FAILED, code=1, out=line.encode())
            return replace(answer, state=core_git.TIMED_OUT, code=None, out=b"", err=b"")
        return answer

    monkeypatch.setattr(ci_owned, "_git", lose_answer)
    unanswered = push(where, "B1")
    assert unanswered.act == ci_owned.BEGAN
    assert owned_heads(repo, bare) == {f"refs/heads/{unanswered.name}": tree.rev()}

    done = push(where, "B1")

    assert done.ok and done.act == ci_owned.PUSHED and done.name == unanswered.name
    assert acts(where, "B1") == [(act, tree.rev()) for act in ("named", "began", "pushed")]


@needs_git
def test_after_a_crash_a_branch_at_a_commit_the_record_does_not_name_is_not_moxi_s(
        repo, bare, where, gh):
    tree = commissioned(repo, "B2")
    record(where, "B2", ci_owned.NAMED, "moxi/two-bbbbbb", tree.rev())
    repo.git("push", "-q", str(bare), "main:refs/heads/moxi/two-bbbbbb")
    _stopped(where, "B2", ci_owned.TAKEN, repo, bare)


# -- the removal, from the record alone ---------------------------------------------------


def ended(where: Where, stage: str) -> None:
    log.append(where[stage].round_log, "build.dropped", {"stage": stage, "by": "planner"},
               by="planner")


def remove(where: Where, stage: str) -> ci_owned.Outcome | None:
    return ci_owned.remove(where[stage], stage, by="coder")


def refuse_hook(repo, words: str = "repo: refused by a guard") -> Path:
    hook = repo.root / ".git" / "hooks" / "pre-push"
    hook.write_text(f"#!/bin/sh\necho '{words}' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    return hook


@needs_git
def test_only_the_recorded_branch_at_its_recorded_commit_is_removed(repo, bare, where, gh):
    tree = commissioned(repo, "B1")
    name = push(where, "B1").name
    repo.git("push", "-q", str(bare), "main:refs/heads/moxi/one-zzzzzz")
    ended(where, "B1")

    done = remove(where, "B1")

    assert done.ok and done.act == ci_owned.REMOVED, done.words
    assert owned_heads(repo, bare) == {"refs/heads/moxi/one-zzzzzz": repo.rev("main")}
    assert acts(where, "B1")[-1] == ("removed", tree.rev())
    assert remove(where, "B1") is None


@needs_git
def test_a_branch_moved_since_is_left_alone_and_named(repo, bare, where, gh):
    commissioned(repo, "B1")
    name = push(where, "B1").name
    repo.git("push", "-q", "-f", str(bare), f"main:refs/heads/{name}")
    ended(where, "B1")

    done = remove(where, "B1")

    assert done.act == ci_owned.LEFT_ALONE and "which Moxi didn't put there" in done.words
    assert owned_heads(repo, bare) == {f"refs/heads/{name}": repo.rev("main")}
    assert acts(where, "B1")[-1] == ("left alone", repo.rev("main"))


@needs_git
def test_a_branch_gone_already_is_absent(repo, bare, where, gh):
    commissioned(repo, "B1")
    name = push(where, "B1").name
    repo.git("push", "-q", str(bare), f":refs/heads/{name}")
    ended(where, "B1")
    assert remove(where, "B1").act == ci_owned.ABSENT
    assert acts(where, "B1")[-1] == ("absent", None)


@needs_git
def test_a_branch_under_a_yes_that_has_ended_is_left_alone(repo, bare, where, gh):
    commissioned(repo, "B1")
    name = push(where, "B1").name
    ended(where, "B1")
    gh.answer(PATHS["repo"], gh_kit.repo_body(visibility="public"))

    done = remove(where, "B1")

    assert done.act == ci_owned.LEFT_ALONE
    assert "no longer the one on record" in done.words
    assert f"refs/heads/{name}" in owned_heads(repo, bare)


@needs_git
def test_a_yes_that_can_t_be_read_leaves_the_removal_owed(repo, bare, where, gh):
    commissioned(repo, "B1")
    name = push(where, "B1").name
    ended(where, "B1")
    gh.fail("user", "error connecting to api.github.com")

    done = remove(where, "B1")

    assert done.act == ci_owned.LEFT and ci_owned.REMOVE_LATER in done.words
    assert f"refs/heads/{name}" in owned_heads(repo, bare)


@needs_git
def test_a_hook_that_refuses_the_delete_leaves_it_owed_for_the_armed_sweep(
        repo, bare, where, gh, write_config):
    from moxi_rounds import ci_refs, settings

    commissioned(repo, "B1")
    name = push(where, "B1").name
    ended(where, "B1")
    hook = refuse_hook(repo)

    done = remove(where, "B1")

    assert done.act == ci_owned.LEFT and done.words.startswith(
        f"{name} couldn't be removed, and its removal is owed: repo: refused by a guard")
    assert f"refs/heads/{name}" in owned_heads(repo, bare)
    remote = f"github.com/{SLUG}"
    off = ci_refs.account(settings.load(), removing=True)
    assert [(one.remote, one.ref, one.fate) for one in off.refs] == [
        (remote, name, ci_refs.WOULD_GO)]
    write_config("[sweep]\narmed = true\n")
    assert ci_refs.account(settings.load(), removing=True).refs[0].fate == ci_refs.WOULD_GO
    write_config("[sweep]\narmed = true\nrefs_armed = true\n")
    still = ci_refs.account(settings.load(), removing=True)
    assert [(one.ref, one.fate) for one in still.refs] == [(name, ci_refs.LEFT)]
    assert f"refs/heads/{name}" in owned_heads(repo, bare)

    hook.unlink()
    swept = ci_refs.account(settings.load(), removing=True)

    assert [(one.ref, one.fate) for one in swept.refs] == [(name, ci_refs.REMOVED)]
    assert owned_heads(repo, bare) == {}
    again = ci_refs.account(settings.load(), removing=True)
    assert [(one.ref, one.fate) for one in again.refs] == [(name, ci_refs.ABSENT)]


@needs_git
def test_the_sweep_never_touches_an_open_build_s_branch_or_a_prefix(repo, bare, where, gh,
                                                                   write_config):
    from moxi_rounds import ci_refs, settings

    commissioned(repo, "B1")
    name = push(where, "B1").name
    repo.git("push", "-q", str(bare), "main:refs/heads/moxi/left-by-someone")
    write_config("[sweep]\narmed = true\nrefs_armed = true\n")
    before = remote_heads(repo, bare)

    assert ci_refs.account(settings.load(), removing=True).refs == ()
    assert remote_heads(repo, bare) == before
    assert f"refs/heads/{name}" in before


@needs_git
def test_a_removal_recorded_done_is_owed_no_more(repo, bare, where, gh, write_config):
    from moxi_rounds import ci_refs, settings

    commissioned(repo, "B1")
    push(where, "B1")
    ended(where, "B1")
    assert remove(where, "B1").ok
    write_config("[sweep]\narmed = true\nrefs_armed = true\n")
    assert ci_owned.owed(settings.load()) == ([], [])
    assert ci_refs.account(settings.load(), removing=True).refs == ()


@needs_git
def test_an_unpublished_personal_side_branch_blocks_the_push(repo, bare, where, gh):
    repo.git("switch", "-c", "personal")
    side = repo.commit("personal.txt", "personal work")
    repo.git("switch", "main")
    tree = commissioned(repo, "B1")
    tree.git("merge", "-q", "--no-edit", "personal")

    done = _stopped(where, "B1", ci_owned.FOREIGN, repo, bare)

    assert side[:12] in done.words
    assert "personal" in done.words and "Push main first" not in done.words


@needs_git
def test_a_branch_fast_forwarded_to_personal_main_blocks_the_push(repo, bare, where, gh):
    tree = commissioned(repo, "B1")
    repo.git("merge", "--ff-only", tree.rev())
    repo.commit("personal.txt", "unpublished work on main")
    tree.git("merge", "--ff-only", "main")

    assert "Push main first" in _stopped(where, "B1", ci_owned.FOREIGN, repo, bare).words


@needs_git
def test_a_recorded_peer_commit_blocks_the_push_after_its_branch_moves(repo, bare, where,
                                                                          gh):
    tree = commissioned(repo, "B1")
    peer = commissioned(repo, "B2")
    tip = peer.rev()
    log.append(where["B2"].round_log, "check.ran",
               {"stage": "B2", "commit": tip, "merge_base": repo.rev("main")}, by="coder")
    tree.git("reset", "--hard", tip)
    peer.git("reset", "--hard", "main")
    peer.commit("unrelated.txt", "a new peer tip")

    assert tip[:12] in _stopped(where, "B1", ci_owned.FOREIGN, repo, bare).words


@needs_git
@pytest.mark.parametrize(("stage", "branch"), [("B1", "main"), ("B2", "two")])
def test_an_unreadable_target_or_peer_head_blocks_the_push(repo, bare, where, gh, stage,
                                                              branch):
    commissioned(repo, "B1")
    if stage == "B2":
        commissioned(repo, "B2")
    repo.git("update-ref", "-d", f"refs/heads/{branch}")

    assert branch in _stopped(where, "B1", ci_owned.UNREAD, repo, bare).words


@needs_git
def test_a_rewrite_after_the_reservation_stops_the_push(repo, bare, where, gh, tmp_path,
                                                           monkeypatch):
    commissioned(repo, "B1")
    other = tmp_path / "wrong.git"
    repo.git("init", "-q", "--bare", str(other))
    record = ci_owned._record

    def rewrite(*args, **kwargs):
        record(*args, **kwargs)
        if args[2]["act"] == ci_owned.NAMED:
            repo.git("config", f"url.{other.as_posix()}.insteadOf", bare.as_posix())

    monkeypatch.setattr(ci_owned, "_record", rewrite)
    done = _stopped(where, "B1", ci_owned.ADDRESS, repo, bare)

    assert other.name in done.words
    assert remote_heads(repo, other) == {}


@needs_git
def test_a_visibility_change_during_the_removal_listing_stops_the_delete(
        repo, bare, where, gh, monkeypatch):
    commissioned(repo, "B1")
    made = push(where, "B1")
    ended(where, "B1")
    refs = ci_owned._remote_refs

    def change(*args, **kwargs):
        answer = refs(*args, **kwargs)
        gh.answer(PATHS["repo"], gh_kit.repo_body(visibility="public"))
        return answer

    monkeypatch.setattr(ci_owned, "_remote_refs", change)

    assert remove(where, "B1").act == ci_owned.LEFT_ALONE
    assert owned_heads(repo, bare) == {f"refs/heads/{made.name}": made.commit}


@needs_git
def test_a_same_commit_second_writer_keeps_its_branch(repo, bare, where, gh, monkeypatch):
    tree = commissioned(repo, "B1")
    run = ci_owned._git
    taken = []

    def create(root, *args, **kwargs):
        if "push" in args and not taken:
            ref = args[-1].split(":")[-1]
            repo.git("push", "-q", str(bare), f"{tree.rev()}:{ref}")
            taken.append(ref)
        return run(root, *args, **kwargs)

    monkeypatch.setattr(ci_owned, "_git", create)
    made = push(where, "B1")

    assert made.ok and f"refs/heads/{made.name}" != taken[0]
    ended(where, "B1")
    assert remove(where, "B1").act == ci_owned.REMOVED
    assert owned_heads(repo, bare) == {taken[0]: tree.rev()}


@needs_git
@pytest.mark.parametrize("permissions", [None, {"push": "false"}])
def test_an_unanswered_permission_keeps_the_delete_owed(
        repo, bare, where, gh, write_config, permissions):
    from moxi_rounds import ci_refs, settings

    commissioned(repo, "B1")
    made = push(where, "B1")
    ended(where, "B1")
    repo_body = gh_kit.repo_body()
    if permissions is None:
        del repo_body["permissions"]
    else:
        repo_body["permissions"] = permissions
    gh.answer(PATHS["repo"], repo_body)
    write_config("[sweep]\narmed = true\nrefs_armed = true\n")

    assert remove(where, "B1").act == ci_owned.LEFT
    still = ci_refs.account(settings.load(), removing=True)
    assert [(one.ref, one.fate) for one in still.refs] == [(made.name, ci_refs.LEFT)]
    assert owned_heads(repo, bare) == {f"refs/heads/{made.name}": made.commit}

    gh.answer(PATHS["repo"], gh_kit.repo_body())
    retried = ci_refs.account(settings.load(), removing=True)
    assert [(one.ref, one.fate) for one in retried.refs] == [(made.name, ci_refs.REMOVED)]


@needs_git
def test_two_first_pushes_can_only_make_one_branch(repo, bare, where, gh, monkeypatch):
    tree = commissioned(repo, "B1")
    record = ci_owned._record
    other = []

    def overlap(*args, **kwargs):
        if args[2]["act"] == ci_owned.NAMED and not other:
            monkeypatch.setattr(ci_owned, "_record", record)
            other.append(push(where, "B1"))
        record(*args, **kwargs)

    monkeypatch.setattr(ci_owned, "_record", overlap)
    made = push(where, "B1")

    assert made.ok, made.words
    assert owned_heads(repo, bare) == {f"refs/heads/{made.name}": tree.rev()}
    assert sum(act == ci_owned.NAMED for act, _ in acts(where, "B1")) == 1


@needs_git
def test_the_yes_must_cover_the_builds_project(repo, bare, where, gh):
    commissioned(repo, "B1")
    wrong = replace(ENTRY, key="other-project")

    done = push(where, "B1", wrong)

    assert not done.ok and done.stop == ci_owned.YES_ENDED
    assert PROJECT in done.words and wrong.key in done.words
    assert gh.calls() == [] and owned_heads(repo, bare) == {}


@needs_git
def test_git_reports_a_rewrite_after_the_last_address_check(
        repo, bare, where, gh, tmp_path, monkeypatch):
    commissioned(repo, "B1")
    other = tmp_path / "wrong.git"
    repo.git("init", "-q", "--bare", str(other))
    run = ci_owned._git

    def rewrite(root, *args, **kwargs):
        if "push" in args:
            repo.git("config", f"url.{other.as_posix()}.insteadOf", bare.as_posix())
        return run(root, *args, **kwargs)

    monkeypatch.setattr(ci_owned, "_git", rewrite)
    done = _stopped(where, "B1", ci_owned.ADDRESS, repo, bare)

    assert "Git reported a push" in done.words and other.name in done.words
    assert owned_heads(repo, other)
    assert [act for act, _ in acts(where, "B1")] == ["named", "began", "not pushed"]


@needs_git
@pytest.mark.parametrize("actual_login", [None, "grace-example"])
def test_a_missing_or_wrong_named_sign_in_stops_a_write(
        repo, bare, where, gh, actual_login):
    commissioned(repo, "B1")
    if actual_login is None:
        gh = Gh(gh.bin_dir)
        gh.answer(PATHS["repo"], gh_kit.repo_body())
        gh.answer("user", {"login": LOGIN})
    else:
        gh.token(LOGIN, TOKEN, actual_login=actual_login)

    done = _stopped(where, "B1", ci_owned.YES_UNREAD, repo, bare)

    assert LOGIN in done.words and "sign-in" in done.words and TOKEN not in done.words
    assert ["auth", "token", "--hostname", "github.com", "--user", LOGIN] in gh.calls()
    assert acts(where, "B1") == []


@needs_git
def test_git_gets_the_named_credential_without_putting_it_in_arguments_or_records(
        repo, bare, where, gh, monkeypatch):
    commissioned(repo, "B1")
    run = ci_owned._git
    calls = []

    def inspect(root, *args, token):
        if "push" in args:
            calls.append(args)
            assert token == TOKEN
            assert all(token not in arg for arg in args)
            config = args[:args.index("push")]
            proof = core_git.run(root, *config, "credential", "fill",
                                 stdin_data="protocol=https\nhost=github.com\n\n",
                                 extra_env={"GH_TOKEN": token}, timeout_s=5)
            assert proof.ok and f"password={TOKEN}" in proof.text
        return run(root, *args, token=token)

    monkeypatch.setattr(ci_owned, "_git", inspect)

    config = (repo.root / ".git" / "config").read_bytes()
    made = push(where, "B1")
    assert made.ok, made.words
    ended(where, "B1")
    assert remove(where, "B1").act == ci_owned.REMOVED
    assert len(calls) == 2
    assert TOKEN not in where["B1"].round_log.read_text(encoding="utf-8")
    assert (repo.root / ".git" / "config").read_bytes() == config


@needs_git
def test_a_refused_first_push_does_not_own_a_matching_branch(repo, bare, where, gh):
    from moxi_rounds import settings

    tree = commissioned(repo, "B1")
    hook = refuse_hook(repo)
    refused = push(where, "B1")
    assert refused.act == ci_owned.NOT_PUSHED
    hook.unlink()
    ref = f"refs/heads/{refused.name}"
    repo.git("push", "-q", str(bare), f"{tree.rev()}:{ref}")
    ended(where, "B1")

    assert ci_owned.owed(settings.load()) == ([], [])
    assert remove(where, "B1") is None
    assert owned_heads(repo, bare) == {ref: tree.rev()}


@needs_git
def test_renewed_approval_keeps_both_branch_names_owed_until_cleanup(
        repo, bare, where, gh):
    from moxi_rounds import settings

    commissioned(repo, "B1")
    earlier = push(where, "B1")
    gh.answer("user", {"login": OTHER_ENTRY.login})
    gh.token(OTHER_ENTRY.login, "ghp_renewed_account_stand_in")
    newer = push(where, "B1", OTHER_ENTRY)
    assert earlier.ok and newer.ok and earlier.name != newer.name

    ended(where, "B1")
    owed, unread = ci_owned.owed(settings.load())
    assert not unread
    assert [one.owned.name for one in owed] == [earlier.name, newer.name]
    done = remove(where, "B1")
    assert earlier.name in done.words and newer.name in done.words
    assert owned_heads(repo, bare) == {f"refs/heads/{earlier.name}": earlier.commit}
    assert [act for act, _ in acts(where, "B1")][-2:] == ["left alone", "removed"]


@needs_git
def test_a_late_removal_record_stays_with_its_original_commission(
        repo, bare, where, gh, monkeypatch):
    tree = commissioned(repo, "B1")
    assert push(where, "B1").ok
    ended(where, "B1")
    removal = ci_owned._removal

    def recommission(*args):
        done = removal(*args)
        repo.git("worktree", "remove", str(tree.root))
        commissioning.commission(f"{PROJECT}/{STAGES['B1'][0]}", "B1",
                                  builder="coder", by="planner", existing=True)
        return done

    monkeypatch.setattr(ci_owned, "_removal", recommission)
    assert remove(where, "B1").act == ci_owned.REMOVED

    state = states.fold(log.read_round(where["B1"].round_log))
    older, newer = builds.builds(state)
    old_records = ci_owned.records(state, older)
    assert old_records[-1]["act"] == ci_owned.REMOVED
    assert old_records[-1]["build"] == older.n
    assert ci_owned.records(state, newer) == []

    tree.commit("replacement.txt", "work of the new commission")
    made = push(where, "B1")
    assert made.ok and made.name != old_records[-1]["name"]
    assert owned_heads(repo, bare) == {f"refs/heads/{made.name}": tree.rev()}
