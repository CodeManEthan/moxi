"""`moxi publishing clean-history`: a private repo whose history stays publishable."""

from __future__ import annotations

from conftest import commit, git, last_message, token, write_config
from moxi.terminal import pasted_line

from moxi_publishing import clean, cli, doctor, flag

RULES = "repo/commit-rules"


def local_config(repo) -> list[str]:
    return sorted(git(repo, "config", "--local", "--list").stdout.splitlines())


def rules_of(repo) -> dict | None:
    return flag.piece_settings(str(repo), RULES)


def test_enable_then_disable_leaves_the_git_config_as_it_was(repo, names, capsys):
    before = local_config(repo)
    assert cli.main(["clean-history", "enable", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "keeps a clean history" in out
    assert f"{RULES} refuses Round, Reconciles" in out
    assert flag.is_clean(str(repo)) and not flag.is_public(str(repo))
    assert set(flag.registered(str(repo))) == {flag.MESSAGE, flag.CONTENT}
    assert rules_of(repo)["refused-trailer"] == ["Round", "Reconciles"]
    assert cli.main(["clean-history", "disable", str(repo)]) == 0
    assert "no longer keeps a clean history" in capsys.readouterr().out
    assert local_config(repo) == before
    assert rules_of(repo) is None


def test_a_commit_rules_piece_the_user_had_is_added_to_and_given_back(repo, names):
    from moxi_repo import api

    api.add(repo, RULES, sets=["refused-trailer=Fixes", "refused-trailer=round",
                               "rule=One subject line."])
    before = local_config(repo)
    clean.enable(repo)
    # round is already refused, ignoring case: only Reconciles is added, nothing replaced.
    assert rules_of(repo)["refused-trailer"] == ["Fixes", "round", "Reconciles"]
    assert rules_of(repo)["rule"] == ["One subject line."]
    lines = clean.disable(repo)
    assert not any(line.startswith("kept") for line in lines)
    assert local_config(repo) == before


def test_disable_keeps_commit_rules_it_registered_once_something_else_is_set(repo, names):
    from moxi_repo import api

    clean.enable(repo)
    api.add(repo, RULES, sets=["rule=Write the subject in the present tense."])
    lines = clean.disable(repo)
    assert f"kept {RULES}: rule is set there beyond what clean history wrote" in lines
    assert rules_of(repo) == {"rule": ["Write the subject in the present tense."]}
    assert git(repo, "config", "--get-regexp", r"^moxi-publishing\.",
               check=False).stdout == ""


def test_enable_twice_adds_nothing_more(repo, names):
    clean.enable(repo)
    lines = clean.enable(repo)
    assert not any("refuses" in line for line in lines)
    assert rules_of(repo)["refused-trailer"] == ["Round", "Reconciles"]
    assert flag.config_get_all(str(repo), clean.CLEAN_TRAILERS) == ["Round", "Reconciles"]


def test_a_private_clean_repo_drops_claude_session_and_refuses_private_text(repo, names):
    clean.enable(repo)
    done = commit(repo, "Subject\n\nBody.\n\nClaude-Session: https://example.test/s/1\n")
    assert done.returncode == 0, done.stderr
    assert "Claude-Session" not in last_message(repo)
    assert "keeps a clean history and drops it" in done.stderr
    done = commit(repo, "Ask bobsecret about it\n")
    assert done.returncode != 0
    assert "these lines of the message can't be published" in done.stderr
    git(repo, "reset", "-q", "--hard")
    done = commit(repo, "Add a note", text="ask bobsecret\n")
    assert done.returncode != 0
    assert "what this commit adds can't be published" in done.stderr
    git(repo, "reset", "-q", "--hard")
    done = commit(repo, "Add a token", text=f"key = {token()}\n")
    assert done.returncode != 0


def test_a_clean_repo_refuses_the_round_trailer(repo, names):
    clean.enable(repo)
    done = commit(repo, "Subject\n\nRound: one\n")
    assert done.returncode != 0
    assert "Round" in done.stderr


def test_refused_trailers_comes_from_publishings_config(repo, names):
    write_config("publishing", '[defaults]\nrefused_trailers = ["Ticket"]\n')
    clean.enable(repo)
    assert rules_of(repo)["refused-trailer"] == ["Ticket"]


def test_with_no_refused_trailers_commit_rules_is_left_out(repo, names):
    write_config("publishing", '[defaults]\nrefused_trailers = []\n')
    clean.enable(repo)
    assert rules_of(repo) is None
    clean.disable(repo)
    assert git(repo, "config", "--get-regexp", r"^moxi-publishing\.",
               check=False).stdout == ""


def test_disable_refuses_in_a_public_repo(repo, names, capsys):
    flag.enable(repo)
    assert cli.main(["clean-history", "disable", str(repo)]) == 3
    err = capsys.readouterr().err
    assert "a public repo keeps clean history; run moxi publishing disable" in err
    assert set(flag.registered(str(repo))) == set(flag.PIECES)


def test_the_doctor_reads_a_clean_repo_as_ok(repo, names):
    clean.enable(repo)
    found = [(row.state, row.detail, row.fix) for row in doctor.rows()
             if row.name == f"repo {repo}"]
    assert found == [("ok", "keeps a clean history; the message and content pieces are "
                            "enabled", None)]


def test_the_doctor_names_a_missing_piece_of_a_clean_repo(repo, names):
    from moxi_repo import api

    clean.enable(repo)
    api.remove(repo, flag.CONTENT)
    [(state, detail, fix)] = [(row.state, row.detail, row.fix) for row in doctor.rows()
                              if row.name == f"repo {repo}"]
    assert state == "fail" and f"missing: {flag.CONTENT}" in detail
    [row] = [row for row in doctor.rows() if row.name == f"repo {repo}"]
    words = "Turn clean history on again, which registers the missing pieces"
    command = pasted_line(["moxi", "publishing", "clean-history", "enable", str(repo)])
    assert row.problem == ("The repo keeps a clean history, but a git hook piece it needs is "
                           "missing")
    assert (row.fix_words, row.fix_command) == (words, command)
    assert fix == f"{words}. Run: {command}"


def test_the_doctor_names_a_switched_off_piece_of_a_clean_repo(repo, names):
    from moxi_repo import api

    clean.enable(repo)
    api.disable(repo, flag.CONTENT)
    [row] = [row for row in doctor.rows() if row.name == f"repo {repo}"]
    assert row.state == "fail" and f"disabled: {flag.CONTENT}" in row.detail
    assert row.problem == ("The repo keeps a clean history, but a git hook piece it needs is "
                           "switched off")
    assert (row.fix_words, row.fix_command) == (
        "Turn that piece back on",
        pasted_line(["moxi", "repo", "git-hooks", "enable", str(repo), flag.CONTENT]))


def test_the_doctor_fixes_a_later_hook_of_a_clean_repo_without_marking_it_public(repo,
                                                                              names):
    from moxi_repo import api
    from test_doctor import LATER, LATER_WORDS, later_hook

    later_hook(repo)
    clean.enable(repo)
    [row] = [row for row in doctor.rows() if row.name == f"repo {repo}"]
    assert row.state == "fail" and row.problem == LATER
    words = ["moxi", "repo", "git-hooks", "add", str(repo), "publishing/message",
             "--set", "drop-trailer=Claude-Session", "--set", "pass-trailer=Commit-Check"]
    assert (row.fix_words, row.fix_command) == (LATER_WORDS, pasted_line(words))
    api.add(repo, "publishing/message", sets=[words[7], words[9]])
    assert [r.state for r in doctor.rows() if r.name == f"repo {repo}"] == ["ok"]
    assert not flag.is_public(str(repo))


def test_the_doctor_names_the_interpreter_of_a_clean_repo(repo, names):
    clean.enable(repo)
    git(repo, "config", "--unset", "moxi-publishing.interpreter")
    [row] = [row for row in doctor.rows() if row.name == f"repo {repo}"]
    assert row.state == "fail"
    assert row.problem == ("Publishing has no record of the Python its pieces run with, so "
                           "it cannot check them")
    assert (row.fix_words, row.fix_command) == (
        "Turn clean history on again, which records it",
        pasted_line(["moxi", "publishing", "clean-history", "enable", str(repo)]))


def test_enable_public_turns_clean_history_on(repo, names):
    lines = flag.enable(repo)
    assert "it keeps a clean history (moxi-publishing.clean)" in lines[0]
    assert flag.config_get(str(repo), flag.CLEAN) == "true"
    assert rules_of(repo)["refused-trailer"] == ["Round", "Reconciles"]
    assert commit(repo, "Subject\n\nRound: one\n").returncode != 0


def test_disable_public_turns_off_the_clean_history_enable_turned_on(repo, names):
    before = local_config(repo)
    flag.enable(repo)
    lines = flag.disable(repo)
    assert lines[-1].endswith("no longer keeps a clean history")
    assert flag.registered(str(repo)) == {} and rules_of(repo) is None
    assert local_config(repo) == before


def test_disable_public_keeps_a_clean_history_kept_before(repo, names):
    clean.enable(repo)
    flag.enable(repo)
    lines = flag.disable(repo)
    assert "still keeps the clean history it kept before it was public" in lines[-1]
    assert flag.is_clean(str(repo)) and not flag.is_public(str(repo))
    assert set(flag.registered(str(repo))) == {flag.MESSAGE, flag.CONTENT}
    assert commit(repo, "Subject\n\nClaude-Session: x\n").returncode == 0
    assert "Claude-Session" not in last_message(repo)
    clean.disable(repo)
    assert rules_of(repo) is None


def test_disable_public_in_a_repo_enabled_before_clean_history_turns_it_all_off(repo,
                                                                                  names):
    from conftest import public_repo

    public_repo(repo, *flag.PIECES)
    flag.disable(repo)
    assert flag.registered(str(repo)) == {}
    assert not flag.is_clean(str(repo))
