"""A new project's GitHub repo: `github_new` and the page's three routes, with a stand-in
`gh` that never reaches GitHub.

The stand-in is a Python script named `gh` (`gh.cmd` beside it on Windows) in a folder of
the test's own. What it does is read from `plan.json` beside it: the account it is signed
in as, where its token is kept, the repos the account has, and what `repo create` does. It
writes each call, its words and the environment parts these tests read, to `calls.jsonl`.
Every test writes the core's record of a terminal whose PATH holds no `gh` but a
stand-in's, so a `gh` installed on the machine is never found.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from moxi_dev.testing import timed_slack
from moxi_projects import contributions, github_new, store

from test_page import post, read

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git on PATH")

TOKEN = "ghp_" + "madeUpToken0123456789" + "abcdefABCDEF"
ACCOUNT = "someone"

STAND_IN = r'''
import json, os, subprocess, sys, time
here = os.path.dirname(os.path.abspath(__file__))
plan_path = os.path.join(here, "plan.json")
with open(plan_path, encoding="utf-8") as fh:
    plan = json.load(fh)
words = sys.argv[1:]
with open(os.path.join(here, "calls.jsonl"), "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"words": words, "env": {
        k: os.environ.get(k) for k in ("GH_HOST", "GH_PROMPT_DISABLED",
                                         "DBUS_SESSION_BUS_ADDRESS", "PATH")}}) + "\n")
def signed_in():
    if plan.get("login") is None:
        return False
    if plan.get("token") == "keyring":
        return os.environ.get("DBUS_SESSION_BUS_ADDRESS") != plan["no_bus"]
    return True
def out(text, code=0):
    sys.stdout.write(text + "\n") if code == 0 else sys.stderr.write(text + "\n")
    raise SystemExit(code)
kind = words[0] if words else ""
time.sleep(plan.get("sleep_s", {}).get(kind if kind != "api" else words[1].split("/")[0], 0))
if not signed_in():
    out("To get started with GitHub CLI, please run:  gh auth login", 4)
if words[:2] == ["api", "user"]:
    out(plan["login"])
if kind == "api" and words[1].startswith("repos/"):
    name = words[1][len("repos/"):]
    if name in plan.get("repos", []):
        out(name)
    out("gh: Not Found (HTTP 404)", 1)
if words[:2] == ["repo", "create"]:
    repo, source = words[2], words[words.index("--source") + 1]
    how = plan.get("create", "ok")
    if how == "refuse":
        out("GraphQL: Name already exists on this account " + plan.get("say", ""), 1)
    plan.setdefault("repos", []).append(repo)
    with open(plan_path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    if how == "not_connected":
        out("error: unable to add remote origin", 1)
    subprocess.run(["git", "-C", source, "remote", "add", "origin",
                    "https://github.com/" + repo + ".git"], check=True)
    if how == "late":
        time.sleep(60)
    out("https://github.com/" + repo)
out("unknown command", 1)
'''


class StandIn:
    """A stand-in `gh` in `bin_dir`, run by this Python."""

    def __init__(self, bin_dir: Path):
        self.bin_dir = bin_dir
        bin_dir.mkdir(parents=True, exist_ok=True)
        script = bin_dir / "gh_stand_in.py"
        script.write_text(STAND_IN, encoding="utf-8")
        if sys.platform == "win32":
            (bin_dir / "gh.cmd").write_text(f'@"{sys.executable}" "{script}" %*\r\n')
        else:
            gh = bin_dir / "gh"
            gh.write_text(f"#!{sys.executable}\n" + STAND_IN, encoding="utf-8")
            gh.chmod(0o755)
        self.plan(login=ACCOUNT, token="disk", repos=[])

    def plan(self, **changes) -> None:
        path = self.bin_dir / "plan.json"
        now = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        now.update(changes, no_bus=github_new.NO_BUS)
        path.write_text(json.dumps(now), encoding="utf-8")

    def calls(self) -> list[dict]:
        path = self.bin_dir / "calls.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def repos(self) -> list[str]:
        return json.loads((self.bin_dir / "plan.json").read_text(encoding="utf-8"))["repos"]


def _git_dir() -> str:
    found = shutil.which("git")
    return os.path.dirname(found) if found else ""


@pytest.fixture
def empty_dir(tmp_path) -> Path:
    found = tmp_path / "no-gh"
    found.mkdir()
    return found


@pytest.fixture(autouse=True)
def only_the_tests_contributions(site):
    return site


@pytest.fixture(autouse=True)
def keyring_unknown(monkeypatch):
    """The core can't say how the keyring is: no test probes the desktop's."""
    from moxi import terminal

    monkeypatch.setattr(terminal, "desktop_keyring_locked", lambda **_: None)


@pytest.fixture
def gh(tmp_path, monkeypatch, terminal_record, empty_dir) -> StandIn:
    """The stand-in, first on this process's PATH, beside git's folder; the recorded
    terminal's PATH holds an empty folder only."""
    found = StandIn(tmp_path / "bin")
    monkeypatch.setenv("PATH", os.pathsep.join(
        [str(found.bin_dir), *([_git_dir()] if _git_dir() else [])]))
    env = dict(os.environ)
    terminal_record({**env, "PATH": str(empty_dir)})
    return found


def _locked(monkeypatch, *, state: bool | None) -> None:
    from moxi import terminal

    monkeypatch.setattr(terminal, "desktop_keyring_locked", lambda **_: state)


def _project(tmp_path, key: str = "robotics", *, origin: str | None = None,
             git: bool = True) -> str:
    root = tmp_path / "projects" / key
    root.mkdir(parents=True)
    if git:
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        if origin:
            subprocess.run(["git", "-C", str(root), "remote", "add", "origin", origin],
                           check=True)
    store.write(lambda conn: store.insert(conn, key=key, root=str(root)))
    return str(root)


def _origin(root: str) -> str | None:
    done = subprocess.run(["git", "-C", root, "remote", "get-url", "origin"],
                          capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


def _create(**body) -> dict:
    status, answer = post("/api/github-create", {"key": "robotics", **body})
    assert status == 200, answer
    return answer


MARKS = '''
INTERFACE = 3
import json, os
def mark_public(project, github):
    with open(os.path.join(project.root, "..", "marked.json"), "w") as fh:
        json.dump([project.key, github], fh)
    return [f"the public mark is on for {github}"]
'''


def _offer_mark(site, source: str = MARKS) -> None:
    site.contribution("publishing", source)


def _marked(root: str):
    path = Path(root).parent / "marked.json"
    return json.loads(path.read_text()) if path.exists() else None


# -- finding gh, and how it is started ---------------------------------------------------

def test_the_account_is_read_with_gh_api_user(gh):
    assert read("/api/github-account") == {"account": ACCOUNT, "public_check": False}
    [call] = gh.calls()
    assert call["words"] == ["api", "user", "--jq", ".login"]


def test_not_signed_in_is_null(gh):
    gh.plan(login=None)
    assert read("/api/github-account")["account"] is None


def test_no_gh_anywhere_is_null_and_runs_nothing(monkeypatch, terminal_record, empty_dir):
    monkeypatch.setenv("PATH", str(empty_dir))
    terminal_record({**os.environ, "PATH": str(empty_dir)})
    assert github_new.find_gh() is None
    assert read("/api/github-account")["account"] is None
    assert read("/api/github-name", "name=robotics")["state"] == "unknown"


def test_a_gh_only_on_the_recorded_terminals_path_is_found_and_run_with_it(
        tmp_path, monkeypatch, terminal_record, empty_dir):
    found = StandIn(tmp_path / "terminal-bin")
    monkeypatch.setenv("PATH", str(empty_dir))
    terminal_record({**os.environ, "PATH": str(found.bin_dir)})
    assert read("/api/github-account")["account"] == ACCOUNT
    assert [c["env"]["PATH"] for c in found.calls()] == [str(found.bin_dir)]


def test_every_call_is_pointed_at_github_com_with_no_prompt(gh, monkeypatch):
    monkeypatch.setenv("GH_HOST", "git.example.invalid")
    read("/api/github-account")
    read("/api/github-name", "name=robotics")
    assert gh.calls()
    for call in gh.calls():
        assert call["env"]["GH_HOST"] == "github.com"
        assert call["env"]["GH_PROMPT_DISABLED"] == "1"


@pytest.mark.timed
def test_a_slow_gh_reads_null_inside_the_bound(gh, monkeypatch):
    monkeypatch.setattr(github_new, "READ_S", 1.0)
    gh.plan(sleep_s={"user": 30})
    began = time.monotonic()
    assert read("/api/github-account")["account"] is None
    assert time.monotonic() - began < 3.0 * timed_slack()


@pytest.mark.parametrize("token", ["keyring", "disk", "env"])
def test_a_locked_keyring_keeps_gh_off_it(gh, monkeypatch, token):
    _locked(monkeypatch, state=True)
    gh.plan(token=token)
    want = None if token == "keyring" else ACCOUNT
    assert read("/api/github-account")["account"] == want
    assert read("/api/github-name", "name=robotics")["state"] == (
        "unknown" if token == "keyring" else "no")
    assert {c["env"]["DBUS_SESSION_BUS_ADDRESS"] for c in gh.calls()} == {github_new.NO_BUS}


@needs_git
@pytest.mark.parametrize("token", ["keyring", "disk"])
def test_a_locked_keyring_holds_for_the_create_too(gh, monkeypatch, tmp_path, token):
    _locked(monkeypatch, state=True)
    gh.plan(token=token)
    root = _project(tmp_path)
    answer = _create(visibility="private")
    assert answer["state"] == ("no_account" if token == "keyring" else "made")
    assert {c["env"]["DBUS_SESSION_BUS_ADDRESS"] for c in gh.calls()} == {github_new.NO_BUS}
    assert (_origin(root) is None) == (token == "keyring")


@pytest.mark.parametrize("state", [False, None])
def test_an_unlocked_or_unknown_keyring_leaves_the_bus_alone(gh, monkeypatch, state):
    _locked(monkeypatch, state=state)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus")
    gh.plan(token="keyring")
    assert read("/api/github-account")["account"] == ACCOUNT
    assert gh.calls()[0]["env"]["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/run/user/1000/bus"


# -- the name ------------------------------------------------------------------------------

def test_the_name_is_yes_no_or_unknown(gh):
    gh.plan(repos=[f"{ACCOUNT}/robotics"])
    assert read("/api/github-name", "name=robotics") == {"name": "robotics", "state": "yes"}
    assert read("/api/github-name", "name=other")["state"] == "no"
    gh.plan(login=None)
    assert read("/api/github-name", "name=robotics")["state"] == "unknown"


# -- the act -------------------------------------------------------------------------------

@needs_git
def test_private_makes_the_repo_and_connects_the_root_and_never_pushes(gh, tmp_path):
    root = _project(tmp_path)
    answer = _create(visibility="private")
    assert answer == {"state": "made", "repo": f"{ACCOUNT}/robotics",
                      "url": f"https://github.com/{ACCOUNT}/robotics", "line": "",
                      "command": None, "marked": None, "enable": None, "lines": []}
    assert _origin(root) == f"https://github.com/{ACCOUNT}/robotics.git"
    created = [c["words"] for c in gh.calls() if c["words"][:2] == ["repo", "create"]]
    assert created == [["repo", "create", f"{ACCOUNT}/robotics", "--private", "--source",
                        root, "--remote", "origin"]]
    assert not any("--push" in c["words"] for c in gh.calls())


@needs_git
def test_a_root_with_spaces_goes_as_one_word(gh, tmp_path):
    root = tmp_path / "with space" / "robotics"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    store.write(lambda conn: store.insert(conn, key="robotics", root=str(root)))
    assert _create(visibility="private")["state"] == "made"
    assert _origin(str(root)).endswith("/robotics.git")


@needs_git
def test_github_refusing_keeps_the_project_and_names_the_command(gh, tmp_path):
    gh.plan(create="refuse", say=TOKEN)
    root = _project(tmp_path)
    answer = _create(visibility="private")
    assert answer["state"] == "refused"
    assert "Name already exists" in answer["line"]
    assert answer["command"].startswith("gh repo create someone/robotics --private")
    assert TOKEN not in json.dumps(answer)
    assert _origin(root) is None
    assert read("/api/project", "key=robotics")["project"]["key"] == "robotics"
    # The name was read once more, to tell a refusal from a repo made but not connected.
    assert [c["words"][1] for c in gh.calls() if c["words"][0] == "api"][-1] == (
        "repos/someone/robotics")


@needs_git
def test_made_but_not_connected_gives_the_remote_add_line(gh, tmp_path):
    gh.plan(create="not_connected")
    root = _project(tmp_path)
    answer = _create(visibility="private")
    assert answer["state"] == "not_connected"
    assert answer["command"] == (f"git -C {root} remote add origin "
                                 "https://github.com/someone/robotics.git")


@needs_git
def test_a_root_with_an_origin_makes_nothing(gh, tmp_path):
    _project(tmp_path, origin="git@github.com:owner/name.git")
    answer = _create(visibility="private")
    assert (answer["state"], answer["repo"]) == ("connected_already", "owner/name")
    assert gh.calls() == []


@needs_git
def test_a_root_that_is_not_the_top_of_its_own_repo_makes_nothing(gh, tmp_path):
    _project(tmp_path, git=False)
    assert _create(visibility="private")["state"] == "no_repo"
    assert gh.calls() == []


@needs_git
@pytest.mark.timed
def test_a_create_that_hangs_ends_inside_the_whole_acts_limit(gh, tmp_path, monkeypatch):
    monkeypatch.setattr(github_new, "CREATE_S", 4.0)
    monkeypatch.setattr(github_new, "REREAD_S", 1.5)
    gh.plan(sleep_s={"repo": 60})
    _project(tmp_path)
    began = time.monotonic()
    answer = _create(visibility="private")
    assert time.monotonic() - began < 6.0 * timed_slack()
    assert answer["state"] == "timeout"
    assert answer["url"] == "https://github.com/someone/robotics"


def test_the_act_without_a_project_is_refused(gh):
    status, answer = post("/api/github-create", {"key": "nobody", "visibility": "private"})
    assert status == 422, answer
    assert gh.calls() == []


# -- the check for a public repo -----------------------------------------------------------

@needs_git
def test_public_with_the_check_marks_the_repo_after_it_is_made_and_connected(
        gh, tmp_path, site):
    _offer_mark(site)
    assert read("/api/github-account")["public_check"] is True
    root = _project(tmp_path)
    answer = _create(visibility="public", public_check=True)
    assert (answer["state"], answer["marked"], answer["enable"]) == ("made", True, None)
    assert answer["lines"] == ["the public mark is on for someone/robotics"]
    assert _marked(root) == ["robotics", "someone/robotics"]
    assert any("--public" in c["words"] for c in gh.calls())


@needs_git
@pytest.mark.parametrize("body", [{"visibility": "public", "public_check": False},
                                  {"visibility": "public"},
                                  {"visibility": "private", "public_check": True}])
def test_unticked_or_private_marks_nothing(gh, tmp_path, site, body):
    _offer_mark(site)
    root = _project(tmp_path)
    answer = _create(**body)
    assert (answer["state"], answer["marked"], answer["enable"]) == ("made", None, None)
    assert _marked(root) is None


@needs_git
def test_with_no_package_offering_it_public_asks_for_nothing(gh, tmp_path):
    assert read("/api/github-account")["public_check"] is False
    _project(tmp_path)
    answer = _create(visibility="public", public_check=True)
    assert (answer["state"], answer["marked"], answer["enable"]) == ("made", None, None)


@needs_git
def test_a_mark_that_fails_leaves_the_repo_and_names_the_command(gh, tmp_path, site):
    _offer_mark(site, "INTERFACE = 3\ndef mark_public(project, github):\n"
                      "    raise OSError('no git here')\n")
    root = _project(tmp_path)
    answer = _create(visibility="public", public_check=True)
    assert (answer["state"], answer["marked"]) == ("made", False)
    assert answer["enable"] == f"moxi publishing enable {root} --github someone/robotics"
    assert _origin(root) is not None


@needs_git
def test_a_repo_left_out_keeps_its_line_and_stays_unmarked(gh, tmp_path, site):
    _offer_mark(site, "INTERFACE = 3\ndef mark_public(project, github):\n"
                      "    return ['the public mark left off: it is left out']\n")
    _project(tmp_path)
    answer = _create(visibility="public", public_check=True)
    assert answer["lines"] == ["the public mark left off: it is left out"]


@needs_git
@pytest.mark.parametrize("how", ["not_connected", "late"])
def test_a_ticked_check_on_a_repo_not_connected_or_not_answered_says_it_is_off(
        gh, tmp_path, site, monkeypatch, how):
    monkeypatch.setattr(github_new, "CREATE_S", 10.0)
    _offer_mark(site)
    gh.plan(create=how)
    root = _project(tmp_path)
    answer = _create(visibility="public", public_check=True)
    assert answer["state"] == ("not_connected" if how == "not_connected" else "made")
    assert answer["marked"] is False
    assert answer["enable"].startswith("moxi publishing enable")
    assert _marked(root) is None


@needs_git
def test_a_ticked_check_on_a_repo_gh_stopped_on_and_not_read_again_says_it_is_off(
        gh, tmp_path, site, monkeypatch):
    monkeypatch.setattr(github_new, "CREATE_S", 4.0)
    monkeypatch.setattr(github_new, "REREAD_S", 1.0)
    _offer_mark(site)
    # `gh repo create` hangs and so does the second read of the name: neither answers.
    gh.plan(sleep_s={"repo": 60, "repos": 60})
    root = _project(tmp_path)
    answer = _create(visibility="public", public_check=True)
    assert (answer["state"], answer["marked"]) == ("timeout", False)
    assert answer["enable"] == f"moxi publishing enable {root} --github someone/robotics"
    assert [c["words"][1] for c in gh.calls() if c["words"][0] == "api"][-1] == (
        "repos/someone/robotics")
    assert _marked(root) is None


@needs_git
def test_one_read_of_origin_with_a_slow_git_stays_inside_its_budget(tmp_path, monkeypatch):
    import moxi.git

    root = tmp_path / "no-origin"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    given = []
    real = moxi.git.run

    def slow_git(at, *words, timeout_s, **options):
        # Each call spends most of a 1 s budget before git starts.
        given.append(timeout_s)
        time.sleep(min(0.6, timeout_s))
        return real(at, *words, timeout_s=max(timeout_s - 0.6, 0.01), **options)

    monkeypatch.setattr(moxi.git, "run", slow_git)
    assert github_new._origin(str(root), 1.0) in ("", None)
    assert len(given) in (1, 2)
    # The second call gets what the first left, not the whole budget again.
    assert sum(given[1:]) <= 1.0 - 0.6


@needs_git
def test_too_little_time_left_starts_no_mark(gh, tmp_path, site, monkeypatch):
    monkeypatch.setattr(github_new, "CREATE_S", 6.0)
    monkeypatch.setattr(github_new, "REREAD_S", 0.5)
    _offer_mark(site)
    root = _project(tmp_path)
    looked = []
    origin = github_new._origin

    def slow_origin(at, timeout_s):
        looked.append(at)
        if len(looked) == 2:
            # The look after `gh repo create` answered eats the time the mark needs.
            time.sleep(6.0 - 0.5 - github_new.MARK_S + 1.0)
        return origin(at, timeout_s)

    monkeypatch.setattr(github_new, "_origin", slow_origin)
    answer = _create(visibility="public", public_check=True)
    assert (answer["state"], answer["marked"]) == ("made", False)
    assert answer["enable"].startswith("moxi publishing enable")
    assert _marked(root) is None


# -- the contract ----------------------------------------------------------------------

def test_mark_public_is_read_from_interface_3_on(site):
    site.contribution("three", "INTERFACE = 3\ndef mark_public(project, github):\n"
                               "    return ['x']\n")
    site.contribution("two", "INTERFACE = 2\ndef mark_public(project, github):\n"
                             "    return ['y']\n", package="fake_two")
    found = contributions.load()
    assert {c.module: c.mark_public is not None for c in found.loaded} == {
        "three": True, "two": False}
    assert found.offers_mark_public


def test_a_mark_public_that_is_not_callable_wont_load(site):
    site.contribution("bad", "INTERFACE = 3\nmark_public = 5\n")
    found = contributions.load()
    assert found.loaded == ()
    (module, reason), = found.unloadable
    assert module == "bad" and "its mark_public is not callable" in reason


@pytest.mark.parametrize("said", ["[]", "'one line'", "[1]", "None"])
def test_a_mark_public_that_answers_out_of_shape_raises(site, said):
    site.contribution("odd", f"INTERFACE = 3\ndef mark_public(project, github):\n"
                             f"    return {said}\n")
    with pytest.raises(ValueError, match="not a list of lines"):
        contributions.load().mark_public(object(), "a/b")


def test_the_line_gh_failed_on_is_its_last():
    assert github_new.last_line("warning: slow\n\nerror: it failed \n\n") == (
        "error: it failed")
    assert github_new.last_line("\n \n") == ""


def test_no_token_leaves_in_a_line():
    assert TOKEN not in github_new.last_line(f"HTTP 401 bad credentials {TOKEN}\n")
    assert "[token]" in github_new.scrub(f"github_pat_{'a' * 30}")
