"""A cloud copy's folder: the checkout of its repository on this machine, found by git in
real repositories made in the test's own folder (each `origin` only written, never
fetched), with the fake `claude` of `cloud_kit`; the stored lines' `cwd` and
`entrypoint`, when a look runs and what it writes, and the copy among the recent sessions
and its project's. projects is stood in for at the core's loader."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from cloud_kit import (KEY, KEY_B, WAIT_S, WINDOWS, cloud_line, cloud_session,
                       stored_lines)
from moxi import files, github
from moxi import git as core_git
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_sessions import catalog as catalog_module, cloud, cloudmerge, cloudpull, lists
from moxi_sessions.formats import STORED_GROUP
from moxi_sessions.testing import ClaudeTranscript

try:
    from moxi_sessions import cloudcheckout
except ImportError:      # a sessions without it: every test here fails at its own line
    cloudcheckout = None

REPO = "acme/api"
HTTPS = "https://github.com/acme/api.git"
DAY_S = 24 * 60 * 60
#: The newest line of `cloud_session()`, and a moment a little after it.
NEWEST = cloud.stamp_seconds("2026-12-01T10:04:30.000Z")
SOON = NEWEST + 120


# --- the test's repositories and sessions ------------------------------------------------

def git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, check=True,
                          env=core_git.without_repo())
    return done.stdout


def repo_at(path: Path, origin: str | None = HTTPS) -> Path:
    """A git repository at `path` whose `origin` is `origin`, written and never fetched."""
    path.mkdir(parents=True, exist_ok=True)
    git("init", "-q", "--template=", str(path))
    if origin:
        git("-C", str(path), "config", "remote.origin.url", origin)
    return path


def linked_worktree(main: Path, at: Path) -> Path:
    git("-C", str(main), "-c", "user.name=made-up", "-c", "user.email=made-up@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "made-up")
    git("-C", str(main), "worktree", "add", "-q", "--detach", str(at))
    return at


def top_of(work_dir: Path) -> str:
    """The main work tree as git spells it, with this system's separators."""
    return os.path.normpath(git("-C", str(work_dir), "rev-parse", "--show-toplevel").strip())


class Place:
    """One test's machine: local Claude Code sessions in a root of the test's own, projects
    stood in for, the hearers of `moxi.sessions.stored` recorded, and the listings of the
    local sessions' folders counted."""

    def __init__(self, tmp_path: Path, monkeypatch, fake):
        self.fake = fake
        self.root = tmp_path / "local-claude"
        (self.root / "projects").mkdir(parents=True)
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(self.root))
        self.told: list[tuple[str, tuple[str, ...]]] = []
        self.listings = 0
        self.projects: list[str] | None = None
        self.projects_raise = False
        self._serial = 0
        real_extensions = cloudpull.modules.extensions
        real_load = cloudpull.modules.load
        real_list = getattr(cloudcheckout, "local_work_dirs", list)

        def extensions(group):
            if group != STORED_GROUP:
                return real_extensions(group)
            return [SimpleNamespace(name="hearer", load=lambda: self._hear)]

        def load(name, **kwargs):
            if name != "projects":
                return real_load(name, **kwargs)
            if self.projects is None:
                return SimpleNamespace(ok=False, api=None, state="absent", reason="")
            assert kwargs.get("interface") == 2
            return SimpleNamespace(ok=True, api=SimpleNamespace(list_projects=self._list),
                                   state="present", reason="")

        def counted():
            self.listings += 1
            return real_list()

        monkeypatch.setattr(cloudpull.modules, "extensions", extensions)
        monkeypatch.setattr(cloudpull.modules, "load", load)
        if cloudcheckout is not None:
            monkeypatch.setattr(cloudcheckout, "local_work_dirs", counted)

    def _hear(self, harness, ids):
        self.told.append((harness, ids))

    def _list(self):
        if self.projects_raise:
            raise RuntimeError("made-up: the projects store can't be read")
        return [SimpleNamespace(key=f"p{n}", root=root) for n, root in enumerate(self.projects)]

    def session(self, work_dir: Path | str, at: float) -> None:
        """A local Claude Code session that ran in `work_dir`, last changed at `at`. Its
        project folder has a short name: Claude Code's own holds the whole of `work_dir`,
        which under a test's folder passes the 260 characters of a Windows path."""
        self._serial += 1
        t = ClaudeTranscript(self.root / "projects", project=f"p{self._serial}",
                             session_id=f"0190d000-0000-7000-8000-{self._serial:012x}",
                             cwd=str(work_dir))
        t.user("made-up prompt", origin="human")
        t.assistant("made-up answer")
        path = t.write()
        os.utime(path, (at, at))

    def pull(self, key: str = KEY, *, repo: str | None = REPO, now: float | None = None,
             **scenario) -> cloudpull.Pulled:
        """A hand pull of `key` whose session asks a checkout of `repo`."""
        if repo is not None:
            scenario.setdefault("wants", repo)
        self.fake.scenario(**scenario)
        clock = time.time if now is None else (lambda: now)
        return cloudpull.cloud_pull(key, now=clock)[0]


@pytest.fixture
def place(tmp_path, monkeypatch, fake, enabled) -> Place:
    return Place(tmp_path, monkeypatch, fake)


def entry(key: str = KEY) -> dict:
    return cloud.entry_for(key)


def cwds(key: str = KEY) -> set:
    return {line.get("cwd") for line in stored_lines(key)}


def stored_copy(key: str, *, repo: str | None, lines: list[dict] | None = None,
                work_dir: str | None = None, **keys) -> Path:
    """A stored copy and its entry written as a pull would leave them, settled, so no run
    pulls it: `lines` as given (each with the pull's `entrypoint` and no `cwd` by
    default), and `keys` set on the entry, `work_dir` as its `folder`."""
    lines = cloud_session() if lines is None else lines
    if work_dir is not None:
        keys["folder"] = work_dir
    sid = cloud.store_id(key)
    cloud.cloud_add(key, source="hand")

    def apply(doc):
        row = doc["sessions"][cloud.HARNESS][key]
        row.update({"state": cloud.SETTLED, "lines_stored": len(lines), "repo": repo,
                    "last_pull_at": cloud.now_stamp(SOON),
                    "newest_line_at": cloudmerge.newest_time(lines), **keys})

    cloud.change(apply)
    path = cloud.store_path(sid)
    cloud.store_dir(make=True)
    cloudmerge.write(path, [], [{**line, "sessionId": sid} for line in lines])
    return path


def due(now: float) -> list[cloudpull.Pulled]:
    return cloudpull.run_due(wait_s=WAIT_S, settle_days=7, keep_days=0, now=lambda: now)


# --- where it is found -------------------------------------------------------------------

def test_a_first_pull_places_the_copy_in_a_projects_root_over_every_other_checkout(
        place, tmp_path):
    root = repo_at(tmp_path / "work" / "service")
    named = repo_at(tmp_path / "clones" / "api")
    place.session(named, time.time())
    place.projects = [str(tmp_path / "no-such-root"), str(root)]

    pulled = place.pull()

    assert pulled.ok and entry()["repo"] == REPO
    assert entry()["folder"] == str(root)
    assert cloud.stamp_seconds(entry()["folder_looked_at"]) is not None
    lines = stored_lines()
    assert lines and {line["cwd"] for line in lines} == {str(root)}
    assert all(list(line)[-1] == "cwd" and "entrypoint" not in line for line in lines)
    assert place.listings == 0


@pytest.mark.parametrize("where", ["folder", "subfolder", "worktree"])
def test_a_local_sessions_dir_stands_for_its_main_work_tree(place, tmp_path, where):
    main = repo_at(tmp_path / "work" / "api")
    asked = {"folder": main, "subfolder": main / "src" / "deep",
             "worktree": tmp_path / "trees" / "api-fix"}[where]
    if where == "subfolder":
        asked.mkdir(parents=True)
    elif where == "worktree":
        linked_worktree(main, asked)
    place.session(asked, time.time())

    assert place.pull().ok

    expected = str(main) if where == "folder" else top_of(main)
    assert entry()["folder"] == expected and cwds() == {expected}


class FakeSsh:
    """An `ssh` on `PATH` whose `ssh -G HOST` names `hosts[HOST]` as the hostname, as the
    core's own test makes it; every other program runs."""

    def __init__(self, monkeypatch, hosts: dict[str, str]):
        self.hosts = hosts
        self.calls: list[list[str]] = []
        from moxi import proc

        real_which, real_run = shutil.which, proc.run

        def which(name, *args, **kwargs):
            return "/made-up/ssh" if name == "ssh" else real_which(name, *args, **kwargs)

        def run(argv, *args, **kwargs):
            if argv[:1] != ["ssh"]:
                return real_run(argv, *args, **kwargs)
            self.calls.append(list(argv))
            text = f"user git\nhostname {self.hosts.get(argv[-1], argv[-1])}\nport 22\n"
            return subprocess.CompletedProcess(argv, 0, text.encode(), b"")

        monkeypatch.setattr(github.shutil, "which", which)
        monkeypatch.setattr(proc, "run", run)


@pytest.mark.parametrize("origin", ["https://github.com/ACME/Api.git", "git@github.com:acme/api",
                                    "ssh://git@ssh.github.com:443/Acme/API.git",
                                    "work-gh:acme/api.git"])
def test_an_origin_in_every_form_and_case_names_the_repository(place, tmp_path, monkeypatch,
                                                              origin):
    ssh = FakeSsh(monkeypatch, {"work-gh": "github.com"})
    checkout = repo_at(tmp_path / "work" / "api", origin)
    again = repo_at(tmp_path / "work" / "api-two", origin)
    place.session(checkout, time.time())
    place.session(again, time.time() - 60)

    assert place.pull().ok

    assert entry()["folder"] == str(checkout)
    # Each URL is read once in a run, here for two folders.
    assert ssh.calls == ([["ssh", "-G", "work-gh"]] if origin.startswith("work-gh") else [])


def test_another_owners_repository_another_host_and_the_pull_dir_are_no_checkout(
        place, tmp_path):
    place.session(repo_at(tmp_path / "a" / "api", "https://github.com/other/api.git"),
                  time.time())
    place.session(repo_at(tmp_path / "b" / "api", "https://gitlab.com/acme/api.git"),
                  time.time() - 60)
    place.projects = [str(cloud.pull_dir())]

    assert place.pull().ok

    # The pull folder is a repository whose origin names the session's repository.
    assert git("-C", str(cloud.pull_dir()), "config",
               "remote.origin.url").strip() == "https://github.com/acme/api"
    assert entry()["folder"] == "" and cwds() == {None}
    assert "folder_looked_at" in entry()


def test_a_repository_on_another_host_is_not_looked_for(place, tmp_path):
    place.session(repo_at(tmp_path / "work" / "api", "https://gitlab.example.invalid/acme/api"),
                  time.time())

    assert place.pull(repo="gitlab.example.invalid/acme/api").ok

    assert entry()["repo"] == "gitlab.example.invalid/acme/api"
    assert entry()["folder"] == "" and "folder_looked_at" not in entry()
    assert place.listings == 0 and cwds() == {None}
    assert all("entrypoint" not in line for line in stored_lines())


# --- which one ---------------------------------------------------------------------------

def test_a_dir_with_the_repositorys_name_wins_over_a_newer_clone(place, tmp_path):
    now = time.time()
    named = repo_at(tmp_path / "old" / "Api")
    place.session(named, now - 3600)
    place.session(repo_at(tmp_path / "new" / "service"), now)

    assert place.pull().ok

    assert entry()["folder"] == str(named)


@pytest.mark.parametrize("projects", ["absent", "raises", "none-holds-it"])
def test_else_the_newest_sessions_checkout_wins_whatever_projects_does(place, tmp_path,
                                                                      projects):
    now = time.time()
    newest = repo_at(tmp_path / "one" / "service")
    place.session(repo_at(tmp_path / "two" / "worker"), now - 3600)
    place.session(newest, now)
    place.session(tmp_path / "not-a-repo", now + 60)
    if projects != "absent":
        place.projects = [str(tmp_path / "elsewhere")]
        place.projects_raise = projects == "raises"

    assert place.pull().ok

    assert entry()["folder"] == str(newest)
    assert place.listings == 1


# --- the spelling ------------------------------------------------------------------------

def test_the_dir_asked_is_kept_as_given_and_another_takes_gits_answer(fake, tmp_path):
    main = repo_at(tmp_path / "work" / "api")
    (main / "sub").mkdir()
    finder = cloudcheckout.Finder(git=shutil.which("git"), env=os.environ)
    deadline = time.monotonic() + 30
    given = str(main) + os.sep
    assert finder.ask(given, REPO, deadline).work_dir == str(main)
    assert finder.ask(str(main / "sub"), REPO, deadline).work_dir == top_of(main)
    assert cloudcheckout.spelled(os.sep) == os.sep


@pytest.mark.skipif(not WINDOWS, reason="Windows' own spellings")
def test_windows_spellings_are_kept_and_gits_slashes_turn_to_backslashes(fake, tmp_path):
    main = repo_at(tmp_path / "Work" / "Api")
    (main / "Sub").mkdir()
    finder = cloudcheckout.Finder(git=shutil.which("git"), env=os.environ)
    deadline = time.monotonic() + 30
    lower = str(main).lower()
    assert "/" in git("-C", lower, "rev-parse", "--show-toplevel")
    assert finder.ask(lower, REPO, deadline).work_dir == lower
    found = finder.ask(str(main / "Sub").lower(), REPO, deadline).work_dir
    assert "/" not in found and os.path.normcase(found) == os.path.normcase(str(main))


# --- the bounds --------------------------------------------------------------------------

HANG_GIT = r'''
import os, subprocess, sys, time
from pathlib import Path
args = sys.argv[1:]
folder = args[1] if args[:1] == ["-C"] else ""
if "hang" in Path(folder).name:
    with open(Path(__file__).with_name("hung.txt"), "a", encoding="utf-8") as fh:
        fh.write(folder + "\n")
    time.sleep(60)
sys.exit(subprocess.call([REAL_GIT, *args]))
'''


def hanging_git(bin_dir: Path) -> Path:
    """A `git` in `bin_dir` that hangs in a folder whose name holds `hang` and runs the
    machine's own elsewhere; its hangs are listed in `hung.txt` beside it."""
    real = shutil.which("git")
    script = bin_dir / "hang_git.py"
    script.write_text(f"REAL_GIT = {real!r}\n" + HANG_GIT, encoding="utf-8")
    if WINDOWS:
        shim = bin_dir / "git.cmd"
        shim.write_text(f'@"{sys.executable}" "%~dp0hang_git.py" %*\r\n', encoding="utf-8")
        (bin_dir / "git").unlink(missing_ok=True)
    else:
        shim = bin_dir / "git"
        shim.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} "
                        f"{shlex.quote(str(script))} \"$@\"\n", encoding="utf-8")
        shim.chmod(0o755)
    return shim


def hung(bin_dir: Path) -> list[str]:
    path = bin_dir / "hung.txt"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def test_a_git_that_hangs_costs_its_bound_and_the_look_goes_on(place, tmp_path, monkeypatch):
    monkeypatch.setattr(cloudcheckout, "GIT_WAIT_S", 1.0)
    hanging_git(place.fake.bin_dir)
    place.projects = [str(repo_at(tmp_path / "hang-root"))]
    checkout = repo_at(tmp_path / "work" / "service")
    place.session(checkout, time.time())

    began = time.monotonic()
    assert place.pull().ok
    took = time.monotonic() - began

    assert hung(place.fake.bin_dir) == [str(tmp_path / "hang-root")]
    assert entry()["folder"] == str(checkout)
    assert took >= 1.0


#: The time the look's clock gives a git that hangs.
HANG_S = 2.0


def test_when_the_look_is_used_up_the_later_dirs_are_not_asked(place, tmp_path,
                                                                 monkeypatch):
    monkeypatch.setattr(cloudcheckout, "GIT_WAIT_S", 2.0)
    monkeypatch.setattr(cloudcheckout, "LOOK_WAIT_S", 3.0)
    git_path = hanging_git(tmp_path)
    kept = tmp_path / "kept-not-a-repo"
    kept.mkdir()
    stored_copy(KEY, repo=REPO, work_dir=str(kept),
                folder_looked_at=cloud.now_stamp(time.time() - 2 * DAY_S))
    root = tmp_path / "root-not-a-repo"
    root.mkdir()
    place.projects = [str(root)]
    now = time.time()
    first, second = repo_at(tmp_path / "hang-1"), repo_at(tmp_path / "hang-2")
    late = repo_at(tmp_path / "late" / "service")
    for at, work_dir in ((now, first), (now - 60, second), (now - 120, late)):
        place.session(work_dir, at)

    def clock() -> float:
        # The look's time: 2 s for each folder asked whose git hangs, and none for the
        # calls that answer, however long they take on this machine.
        return HANG_S * sum("hang" in Path(work_dir).name for work_dir, _ in finder.asked)

    finder = cloudcheckout.Finder(git=str(git_path), env=cloudpull.pull_env(), clock=clock)
    caught = {}

    def look():
        caught["changed"] = cloudpull.place_copies(None, now=time.time(), finder=finder)

    runner = threading.Thread(target=look)
    runner.start()
    try:
        wait_for(lambda: hung(tmp_path), PROC_WAIT_S, what="the first hang")
        # The look holds no lock while git runs.
        with files.lock(cloud.pull_lock_path(), timeout_s=0.5):
            pass
    finally:
        runner.join(PROC_WAIT_S)
    assert not runner.is_alive()

    work_dirs = [work_dir for work_dir, _ in finder.asked]
    assert work_dirs == [str(kept), str(root), str(first), str(second)]
    assert str(late) not in work_dirs
    assert entry()["folder"] == str(kept)        # found none: it keeps the one it has
    assert caught["changed"] == [cloud.store_id(KEY)]


# --- how often ---------------------------------------------------------------------------

def test_one_listing_for_two_sessions_and_two_runs_in_a_day_another_after_it(place,
                                                                            tmp_path):
    stored_copy(KEY, repo=REPO)
    stored_copy(KEY_B, repo="ACME/api")
    now = time.time()

    due(now)
    assert place.listings == 1
    assert entry(KEY)["folder"] == entry(KEY_B)["folder"] == ""
    stamp = entry(KEY)["folder_looked_at"]
    checkout = repo_at(tmp_path / "work" / "api")
    place.session(checkout, time.time())

    due(now + DAY_S - 60)
    assert place.listings == 1 and entry(KEY)["folder_looked_at"] == stamp
    assert entry(KEY)["folder"] == ""

    due(now + DAY_S + 60)
    assert place.listings == 2 and entry(KEY)["folder_looked_at"] != stamp
    assert entry(KEY)["folder"] == entry(KEY_B)["folder"] == str(checkout)

    # A confirmed folder is the answer: the next day asks it alone.
    due(now + 3 * DAY_S)
    assert place.listings == 2 and entry(KEY)["folder"] == str(checkout)


def test_a_new_session_of_a_placed_repository_gets_its_dir_without_a_listing(
        place, tmp_path):
    checkout = repo_at(tmp_path / "work" / "service")
    stamp = cloud.now_stamp(time.time() - 3600)
    stored_copy(KEY, repo=REPO, work_dir=str(checkout), folder_looked_at=stamp)
    stored_copy(KEY_B, repo=REPO)

    due(time.time())

    assert place.listings == 0
    assert entry(KEY_B)["folder"] == str(checkout) and cwds(KEY_B) == {str(checkout)}
    assert entry(KEY_B)["folder_looked_at"] == stamp


# --- the lines ---------------------------------------------------------------------------

def test_every_stored_line_has_the_dir_after_a_pull_an_append_and_a_merge(place,
                                                                            tmp_path):
    checkout = repo_at(tmp_path / "work" / "api")
    place.session(checkout, time.time())
    assert place.pull(cloud=cloud_session("c", 2, summary=False)).ok
    path = cloud.store_path(cloud.store_id(KEY))
    first = path.read_bytes()

    appended = place.pull(cloud=cloud_session("c", 4, summary=False))
    assert appended.written == "append" and path.read_bytes().startswith(first)

    between = cloud_session("c", 4, summary=False)
    between.insert(2, cloud_line("m-001", "c-001", minute=1))
    merged = place.pull(cloud=between)
    assert merged.written == "rewrite"
    lines = stored_lines()
    assert [line["uuid"] for line in lines] == ["c-000", "c-001", "m-001", "c-002",
                                                 "c-003"]
    assert {line.get("cwd") for line in lines} == {str(checkout)}
    assert all("entrypoint" not in line and list(line)[-1] == "cwd" for line in lines)


def test_neither_key_decides_which_version_of_a_line_is_kept(place, tmp_path):
    checkout = repo_at(tmp_path / ("a-long-folder-name-" * 4) / "api")
    place.session(checkout, time.time())
    first = cloud_session("c", 2, summary=False)
    first[0]["note"] = "abc"
    first[1]["note"] = "abcdefgh"
    assert place.pull(cloud=first).ok
    assert cwds() == {str(checkout)}

    later = cloud_session("c", 2, summary=False)
    later[0]["note"] = "abcdefgh"       # longer by less than the stored `cwd`
    later[1]["note"] = "abc"            # shorter by less than the pull's `entrypoint`
    assert place.pull(cloud=later).ok

    notes = [line["note"] for line in stored_lines()]
    assert notes == ["abcdefgh", "abcdefgh"]


def test_a_pull_that_brings_nothing_new_writes_nothing(place, tmp_path):
    place.session(repo_at(tmp_path / "work" / "api"), time.time())
    assert place.pull().ok
    path = cloud.store_path(cloud.store_id(KEY))
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    place.told.clear()

    again = place.pull()

    assert again.ok and again.written == "same"
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert place.told == []


@pytest.mark.parametrize("repo", [REPO, None])
def test_a_copy_from_before_is_written_again_once(place, tmp_path, repo):
    checkout = repo_at(tmp_path / "work" / "api")
    place.session(checkout, time.time())
    path = stored_copy(KEY, repo=repo)
    assert any(line.get("entrypoint") == "sdk-cli" for line in stored_lines())
    assert "folder" not in entry()
    now = time.time()

    due(now)

    expected = str(checkout) if repo else ""
    assert entry()["folder"] == expected
    assert cwds() == {expected or None}
    assert all("entrypoint" not in line for line in stored_lines())
    assert place.told == [("claude", (cloud.store_id(KEY),))]
    before = (path.read_bytes(), path.stat().st_mtime_ns)

    due(now + 60)

    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert len(place.told) == 1


def test_a_dir_found_late_rewrites_a_settled_copy_and_starts_no_claude(place, tmp_path):
    stored_copy(KEY, repo=REPO, work_dir="",
                folder_looked_at=cloud.now_stamp(time.time() - 2 * DAY_S))
    checkout = repo_at(tmp_path / "work" / "api")
    place.session(checkout, time.time())

    assert due(time.time()) == []

    assert entry()["state"] == cloud.SETTLED and entry()["folder"] == str(checkout)
    assert cwds() == {str(checkout)}
    assert place.fake.calls("start") == []
    assert place.told == [("claude", (cloud.store_id(KEY),))]


def test_a_pull_and_its_look_tell_the_hearers_once(place, tmp_path):
    place.session(repo_at(tmp_path / "work" / "api"), time.time())

    pulled = place.pull()

    assert pulled.written == "rewrite"
    assert place.told == [("claude", (cloud.store_id(KEY),))]


# --- a kept folder, a removed session, a failed write ------------------------------------

def test_a_gone_dir_stays_until_another_checkout_is_found(place, tmp_path):
    kept = repo_at(tmp_path / "kept" / "api")
    stored_copy(KEY, repo=REPO, work_dir=str(kept),
                folder_looked_at=cloud.now_stamp(time.time() - 2 * DAY_S))
    cloudpull.place_copies(None, now=time.time())
    assert cwds() == {str(kept)}
    git("-C", str(kept), "config", "remote.origin.url", "https://github.com/other/api")
    now = time.time() + 2 * DAY_S

    due(now)
    assert entry()["folder"] == str(kept) and cwds() == {str(kept)}

    other = repo_at(tmp_path / "other" / "service")
    place.session(other, time.time())
    due(now + 2 * DAY_S)
    assert entry()["folder"] == str(other) and cwds() == {str(other)}


def test_a_kept_dir_git_gives_no_answer_for_stays_and_ends_the_look(place, tmp_path,
                                                                     monkeypatch):
    monkeypatch.setattr(cloudcheckout, "GIT_WAIT_S", 1.0)
    hanging_git(place.fake.bin_dir)
    kept = repo_at(tmp_path / "hang-kept")
    old = cloud.now_stamp(time.time() - 2 * DAY_S)
    stored_copy(KEY, repo=REPO, work_dir=str(kept), folder_looked_at=old)
    place.session(repo_at(tmp_path / "work" / "api"), time.time())

    due(time.time())

    assert entry()["folder"] == str(kept) and entry()["folder_looked_at"] != old
    assert place.listings == 0


def test_a_session_removed_during_the_look_is_not_written_again(place, tmp_path,
                                                              monkeypatch):
    stored_copy(KEY, repo=REPO)
    place.session(repo_at(tmp_path / "work" / "api"), time.time())
    real = cloudcheckout.Finder.find

    def find(self, *args, **kwargs):
        cloudpull.remove(KEY)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(cloudcheckout.Finder, "find", find)

    due(time.time())

    assert cloud.entry_for(KEY) is None
    assert not cloud.store_path(cloud.store_id(KEY)).exists()
    assert place.told == []


def test_a_copy_that_cant_be_written_keeps_its_entry_and_the_next_run_does_it(
        place, tmp_path, monkeypatch, logged):
    path = stored_copy(KEY, repo=REPO)
    checkout = repo_at(tmp_path / "work" / "api")
    place.session(checkout, time.time())
    before = path.read_bytes()

    real = files.replace

    def refuse(src, dst):
        if Path(dst) == path:
            raise PermissionError(13, "made-up: a reader holds the file", str(dst))
        return real(src, dst)

    with monkeypatch.context() as patched:
        patched.setattr(files, "replace", refuse)
        due(time.time())

    assert path.read_bytes() == before and "folder" not in entry()
    assert place.told == []
    said = [line for line in logged if KEY in line]
    assert said and not any(str(checkout) in line for line in logged)

    due(time.time())
    assert entry()["folder"] == str(checkout) and cwds() == {str(checkout)}


def test_a_look_that_fails_never_fails_the_pull(place, tmp_path, monkeypatch, logged):
    def broken(self, *args, **kwargs):
        raise RuntimeError(f"made-up: {tmp_path}")

    monkeypatch.setattr(cloudcheckout.Finder, "find", broken)

    pulled = place.pull()

    assert pulled.ok and "folder" not in entry()
    assert any(KEY in line for line in logged)
    assert not any(str(tmp_path) in line for line in logged)


# --- the copy among the sessions ---------------------------------------------------------

def test_a_placed_copy_lists_as_a_recent_session_of_its_project(place, tmp_path):
    checkout = repo_at(tmp_path / "work" / "api")
    place.session(checkout, time.time() - 30 * DAY_S)
    lines = cloud_session()
    lines[2]["origin"] = {"kind": "human"}
    assert place.pull(cloud=lines).ok
    sid = cloud.store_id(KEY)
    catalog_module.reset()

    listed = lists.sessions_list(recent_s=3600, now=SOON)

    recent = next(group for group in listed["groups"] if group["key"] == "recent")
    row = next(row for row in recent["rows"] if row["session"] == sid)
    assert row["is_cloud"] and row["by_program"] is not True
    assert row["folder"] == str(checkout)
    assert row["prompt"]["text"] == "cloud text c 2"
    opened = lists.session_opened(harness="claude", session=sid, recent_s=3600, now=SOON)
    assert opened["resume"] is None

    folded = lists.fold_projects(None, for_paths=lambda paths: {
        path: "api" if path == str(checkout) else None for path in paths},
        recent_s=3600, now=SOON)
    project = next(p for p in folded["projects"] if p["key"] == "api")
    assert any(sid in claim for claim in project["week"])
    assert any(sid in claim for claim in project["recent"])
