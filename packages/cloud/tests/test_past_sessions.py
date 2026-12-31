"""moxi cloud past-sessions: the row's keys, the project's folders and limit, the
command's own clone on a made-up bare repo, and the clone's one rule under cut calls."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config, proc
from moxi.config import ConfigError

from moxi_cloud import cli, past_sessions, repos, session

NOW = 1_800_000_000.0
DAY_S = 86400
PROJECT = "acme/api"
SESSIONS_REPO = "acme/api-sessions"
ACME_DIR = "/home/you/acme"
OTHER_DIR = "/home/you/other"
WIN_DIR = "C:\\Users\\you\\acme"


def iso(at: float) -> str:
    from datetime import UTC, datetime

    return datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def sid(n: int) -> str:
    return f"{n:08x}-0000-4000-8000-{n:012x}"


#: The attributes of the made-up repo's own work tree: git keeps each file's bytes.
SAME_BYTES = "* -text -ident -filter -working-tree-encoding\n"


def git_cmd(cwd, *args, stdin=None) -> str:
    """Run the tests' own git, whose line ends stay as written whatever the machine's
    config says."""
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c",
         "init.defaultBranch=main", "-c", "core.longpaths=true", "-c",
         "core.autocrlf=false", "-C", os.fspath(cwd), *args],
        input=stdin, capture_output=True, check=False)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return done.stdout.decode("utf-8", "replace")


class Repo:
    """A made-up sessions repo: a work tree `src` and the bare repo `bare` it pushes to."""

    def __init__(self, base: Path, seed: int = 7):
        self.src = base / "src"
        self.bare = base / "remote.git"
        self.rand = random.Random(seed)
        self.rows: dict[str, dict] = {}
        self.src.mkdir()
        git_cmd(self.src, "init", "-q")
        (self.src / ".git" / "info").mkdir(exist_ok=True)
        (self.src / ".git" / "info" / "attributes").write_bytes(SAME_BYTES.encode("ascii"))
        git_cmd(base, "init", "-q", "--bare", os.fspath(self.bare))
        git_cmd(self.bare, "config", "uploadpack.allowFilter", "true")
        git_cmd(self.bare, "config", "uploadpack.allowAnySHA1InWant", "true")

    def put(self, rel: str, size: int | None = None) -> None:
        size = size if size is not None else self.rand.choice([200, 5000, 60000, 300000])
        self.write(rel, self.rand.randbytes(size))

    def write(self, rel: str, data: bytes) -> None:
        """Write `rel` in the work tree, by its long form, so a path over Windows' limit
        is written there too."""
        file = Path(past_sessions.long_form(self.src / rel))
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)

    def add(self, n: int, *, start_dir: str = ACME_DIR, changed: float = NOW - DAY_S,
            under: str = "-home-you-acme", beside: int = 3, name: str | None = None,
            left_out: tuple[str, ...] = ()) -> str:
        session_id = sid(n)
        rel = f"{under}/{session_id}.jsonl"
        self.put(rel)
        for k in range(beside):
            self.put(f"{under}/{session_id}/tool-results/r{k}.txt")
        self.put(f"{under}/{session_id}/subagents/agent-{k}.jsonl")
        row = {"session": session_id, "path": rel, "folder": start_dir,
               "started": iso(changed - 3600), "changed": iso(changed),
               "size_bytes": 1000 * (n + 1), "name": name}
        if left_out:
            row["left_out"] = list(left_out)
        self.rows[session_id] = row
        return session_id

    def commit(self) -> str:
        lines = sorted(self.rows.values(), key=lambda r: r["path"])
        (self.src / "sessions.jsonl").write_bytes(
            "".join(json.dumps(r) + "\n" for r in lines).encode("utf-8"))
        git_cmd(self.src, "add", "-A")
        git_cmd(self.src, "commit", "-q", "--allow-empty", "-m", "x")
        git_cmd(self.src, "push", "-q", "-f", os.fspath(self.bare), "HEAD:main")
        return git_cmd(self.bare, "rev-parse", "main").strip()

    def tree(self, commit: str = "main") -> dict[str, bytes]:
        """Each file of `commit` and the digest of its bytes, read by one git. The bytes
        are asked for by object id, since a name may hold a newline."""
        listing = git_cmd(self.bare, "ls-tree", "-r", "-z", commit)
        files = []
        for entry in filter(None, listing.split("\0")):
            # Each entry is "<mode> <type> <id>\t<path>".
            head, rel = entry.split("\t", 1)
            _, kind, object_id = head.split()
            assert kind == "blob", (rel, kind)
            files.append((rel, object_id))
        asked = "".join(f"{object_id}\n" for _, object_id in files).encode("ascii")
        data = subprocess.run(["git", "-C", os.fspath(self.bare), "cat-file", "--batch"],
                              input=asked, capture_output=True, check=True).stdout
        out, at = {}, 0
        for rel, object_id in files:
            # Each object comes as "<id> blob <size>\n", its bytes, and one "\n".
            head_end = data.index(b"\n", at)
            got_id, kind, size = data[at:head_end].split()
            assert (got_id, kind) == (object_id.encode("ascii"), b"blob"), (rel, got_id, kind)
            start = head_end + 1
            out[rel] = hashlib.sha1(data[start:start + int(size)]).hexdigest()
            at = start + int(size) + 1
        assert at == len(data)
        return out


def wanted(tree: dict[str, bytes], pulled) -> dict[str, bytes]:
    """The files the command's clone must hold: the list file and each pulled session's
    file and folder, less its left-out files."""
    out = {}
    for rel, digest in tree.items():
        keep = rel == past_sessions.LIST_FILE
        for item in pulled:
            beside_dir = item.path[:-len(".jsonl")] + "/"
            if (rel == item.path or rel.startswith(beside_dir)) and rel not in item.left_out:
                keep = True
        if keep:
            out[rel] = digest
    return out


def held(clone: Path) -> dict[str, bytes]:
    out = {}
    for top, dirs, names in os.walk(clone):
        if ".git" in dirs and Path(top) == clone:
            dirs.remove(".git")
        for name in names:
            file = Path(top, name)
            out[file.relative_to(clone).as_posix()] = hashlib.sha1(
                file.read_bytes()).hexdigest()
    return out


#: `clone_dir` as the command has it, before `made` moves the clone.
REAL_CLONE_DIR = past_sessions.clone_dir


@pytest.fixture
def made(tmp_path, monkeypatch):
    """A made-up sessions repo for the project's row, with the command's clone in a short
    folder of the temp directory: under the test's home, named after the test, a pulled
    file's path would pass Windows' 260 characters in tests that aren't about that."""
    repo = Repo(tmp_path)
    monkeypatch.setattr(past_sessions, "remote_url", lambda name: repo.bare.as_uri())
    monkeypatch.setenv(session.REMOTE_ENV, "true")
    session.record_project(PROJECT)
    set_row(f'{{ sessions_repo = "{SESSIONS_REPO}", sessions_folders = ["{ACME_DIR}"] }}')
    short_dir = Path(tempfile.mkdtemp(prefix="ps-"))
    monkeypatch.setattr(past_sessions, "clone_dir",
                        lambda name, env=None: short_dir / REAL_CLONE_DIR(name, env).name)
    yield repo
    past_sessions._remove(short_dir)


def set_row(value: str, name: str = PROJECT) -> None:
    config.change_table("cloud", f"repos.{name}", "set", value, by="test")


def clone() -> Path:
    return past_sessions.clone_dir(SESSIONS_REPO)


def test_the_made_up_repo_s_tree_digests_each_file_s_own_bytes(tmp_path):
    """A name with a space, a letter outside ASCII and, where the system allows one, a
    newline: each digest is that of the file's own bytes."""
    repo = Repo(tmp_path)
    names = ["space name.txt", "caf\u00e9.txt", "plain.txt"]
    if sys.platform != "win32":
        names.append("line\nname.txt")
    files = {name: f"bytes of {name!r}".encode() * (k + 1) for k, name in enumerate(names)}
    for name, data in files.items():
        repo.write(name, data)
    repo.commit()
    rows = repo.src.joinpath("sessions.jsonl").read_bytes()
    files["sessions.jsonl"] = rows
    assert repo.tree() == {name: hashlib.sha1(data).hexdigest() for name, data in files.items()}


# -- the row's keys --------------------------------------------------------------------

def test_the_three_keys_are_set_and_read():
    set_row('{ sessions_repo = "acme/api-sessions", sessions_folders = ["/home/you/acme", '
            '"C:\\\\Users\\\\you\\\\acme", "\\\\\\\\nas\\\\work"], sessions_most = 30 }')
    row = repos.find(PROJECT)
    assert row.problem is None
    assert row.sessions_repo == "acme/api-sessions"
    assert row.sessions_folders == ("/home/you/acme", "C:\\Users\\you\\acme", "\\\\nas\\work")
    assert repos.most(row) == 30
    assert repos.replaced_line(row) is None


def test_an_old_row_without_the_keys_works_as_before():
    set_row('{ memory_repo = "acme/api-memory" }')
    row = repos.find(PROJECT)
    assert row.problem is None and row.memory_repo == "acme/api-memory"
    assert row.sessions_repo == "" and row.sessions_folders == ()
    assert repos.most(row) == repos.DEFAULT_MOST == 1000


@pytest.mark.parametrize("value", [
    '{ sessions_repo = "nope" }',
    '{ sessions_folders = "/home/you/acme" }',
    '{ sessions_folders = ["home/you/acme"] }',
    '{ sessions_folders = ["~/acme"] }',
    '{ sessions_folders = [3] }',
    '{ sessions_most = 0 }',
    '{ sessions_most = "14" }',
    '{ sessions_most = true }',
    '{ sessions_most = 1.5 }',
])
def test_a_bad_value_of_the_keys_is_refused(value):
    with pytest.raises(ConfigError):
        set_row(value)
    assert repos.rows() == []


# -- the project's folders and the limit -----------------------------------------------

@pytest.mark.parametrize(("path_dir", "project_dirs", "found"), [
    ("/home/you/acme", ["/home/you/acme"], True),
    ("/home/you/acme/sub/deeper", ["/home/you/acme"], True),
    ("/home/you/acme/", ["/home/you/acme"], True),
    ("/home/you/acme-old", ["/home/you/acme"], False),
    ("/home/you/acmeold/x", ["/home/you/acme"], False),
    ("/home/you/Acme", ["/home/you/acme"], False),
    ("/home/you", ["/home/you/acme"], False),
    ("/home/you/acme/../other", ["/home/you/acme"], False),
    ("/x", ["/"], True),
    ("C:\\Users\\you\\acme", ["C:\\Users\\you\\acme"], True),
    ("c:\\users\\YOU\\Acme\\sub", ["C:\\Users\\you\\acme"], True),
    ("C:/Users/you/acme/sub", ["C:\\Users\\you\\acme"], True),
    ("C:\\Users\\you\\acme-old", ["C:\\Users\\you\\acme"], False),
    ("D:\\Users\\you\\acme", ["C:\\Users\\you\\acme"], False),
    ("\\\\nas\\work\\acme", ["\\\\nas\\work"], True),
    ("\\\\nas\\workshop", ["\\\\nas\\work"], False),
    ("/home/you/acme", ["C:\\home\\you\\acme"], False),
    ("C:\\home\\you\\acme", ["/home/you/acme"], False),
    ("home/you/acme", ["/home/you/acme"], False),
])
def test_a_path_is_inside_by_its_own_system_s_rules(path_dir, project_dirs, found):
    assert past_sessions.inside(path_dir, project_dirs) is found


def row(n, start_dir, changed_s):
    return past_sessions.Listed(sid(n), f"p/{sid(n)}.jsonl", start_dir, "", iso(changed_s),
                                changed_s, 1)


def test_the_limit_counts_the_project_s_newest_and_no_other_project_s():
    rows = [row(1, ACME_DIR, NOW - 400 * DAY_S), row(2, ACME_DIR, NOW - 14 * DAY_S + 1),
            row(3, OTHER_DIR, NOW - DAY_S), row(4, WIN_DIR, NOW - 2 * DAY_S),
            row(5, ACME_DIR + "/sub", NOW - 60), row(6, OTHER_DIR, NOW)]
    project_dirs = [ACME_DIR, WIN_DIR]
    found = past_sessions.project_sessions(rows, project_dirs, 3)
    assert [r.session for r in found] == [sid(5), sid(4), sid(2)]
    # However old, a session is listed while the limit has room for it.
    found = past_sessions.project_sessions(rows, project_dirs, 1000)
    assert [r.session for r in found] == [sid(5), sid(4), sid(2), sid(1)]
    assert [r.session for r in past_sessions.project_sessions(rows, project_dirs, 1)] == [
        sid(5)]


def test_a_row_the_list_can_t_use_is_passed_over():
    good = {"session": sid(1), "path": f"p/{sid(1)}.jsonl", "folder": ACME_DIR,
            "started": iso(NOW), "changed": iso(NOW), "size_bytes": 5, "name": None}
    lines = [json.dumps(good), "not json", json.dumps([1]),
             json.dumps({**good, "path": "../x.jsonl"}),
             json.dumps({**good, "path": "/abs.jsonl"}),
             json.dumps({**good, "changed": "2026-12-30T10:00:00"}),
             json.dumps({**good, "size_bytes": True}),
             json.dumps({**good, "session": ""})]
    assert [r.session for r in past_sessions.read_list("\n".join(lines))] == [sid(1)]


# -- the command -----------------------------------------------------------------------

def test_it_refuses_outside_a_cloud_session(capsys, monkeypatch):
    monkeypatch.delenv(session.REMOTE_ENV, raising=False)
    assert cli.main(["past-sessions"]) == 1
    assert "runs only inside a Claude Code cloud session" in capsys.readouterr().err


def test_it_refuses_without_a_sessions_repo_or_its_dirs(made, capsys):
    set_row('{ memory_repo = "acme/api-memory" }')
    assert cli.main(["past-sessions"]) == 1
    assert "sets no sessions_repo" in capsys.readouterr().err
    set_row(f'{{ sessions_repo = "{SESSIONS_REPO}" }}')
    assert cli.main(["past-sessions"]) == 1
    assert "sets no sessions_folders" in capsys.readouterr().err
    assert not clone().exists()


def test_the_list_holds_only_the_project_s_sessions_within_the_limit(made, monkeypatch,
                                                                     capsys):
    monkeypatch.setattr(time, "time", lambda: NOW)
    newest = made.add(1, changed=NOW - 3600, name="the newest")
    backup = made.add(2, changed=NOW - 2 * DAY_S, under="backup/-home-you-acme")
    inner = made.add(3, start_dir=ACME_DIR + "/packages/cloud", changed=NOW - 3 * DAY_S)
    old = made.add(4, changed=NOW - 400 * DAY_S)
    made.add(5, start_dir=OTHER_DIR, changed=NOW - 3600, under="-home-you-other")
    made.add(6, start_dir=ACME_DIR + "-old", changed=NOW - 3600, under="-home-you-acme-old")
    made.commit()
    assert cli.main(["past-sessions"]) == 0
    said = capsys.readouterr()
    lines = said.out.splitlines()
    assert [re.search(r"\b[0-9a-f]{8}-0000-4000-\S+", line)[0] for line in lines[:-1]] == [
        newest, backup, inner, old]
    assert "the newest" in lines[0]
    assert lines[-1] == (f"4 sessions of {PROJECT}, its newest of at most 1000; pull one "
                         "with moxi cloud past-sessions ID, or every one with --all")
    assert said.err == ""
    assert held(clone()) == wanted(made.tree(), [])
    assert cli.main(["past-sessions", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["project"] == PROJECT and data["repo"] == SESSIONS_REPO
    assert data["most"] == 1000
    assert [s["session"] for s in data["sessions"]] == [newest, backup, inner, old]
    first = data["sessions"][0]
    assert set(first) == {"session", "path", "folder", "started", "changed", "size_bytes",
                          "name", "left_out", "pulled"}
    assert first["name"] == "the newest" and first["pulled"] is False


def test_the_row_s_number_sets_the_limit(made, monkeypatch, capsys):
    monkeypatch.setattr(time, "time", lambda: NOW)
    made.add(1, changed=NOW - 3 * DAY_S)
    made.add(2, changed=NOW - DAY_S)
    made.add(3, changed=NOW - 2 * DAY_S)
    made.commit()
    set_row(f'{{ sessions_repo = "{SESSIONS_REPO}", sessions_folders = ["{ACME_DIR}"], '
            'sessions_most = 2 }')
    assert cli.main(["past-sessions", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["most"] == 2
    assert [s["session"] for s in data["sessions"]] == [sid(2), sid(3)]


def write_rows(text: str) -> None:
    """Write cloud's repos file by hand, as an older cloud may have left it."""
    file = repos.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("days", ["2", "0", '"14"'])
def test_a_row_that_still_holds_sessions_days_is_read_and_its_days_count_for_nothing(
        made, monkeypatch, capsys, days):
    monkeypatch.setattr(time, "time", lambda: NOW)
    made.add(1, changed=NOW - 30 * DAY_S)
    made.add(2, changed=NOW - DAY_S)
    made.commit()
    write_rows(f'["{PROJECT}"]\nsessions_repo = "{SESSIONS_REPO}"\n'
               f'sessions_folders = ["{ACME_DIR}"]\nsessions_days = {days}\n')
    row = repos.find(PROJECT)
    assert row.problem is None and repos.most(row) == 1000
    line = (f"the repos row for {PROJECT} holds sessions_days, which no longer counts: "
            "sessions_most took its place, the most sessions listed, newest first "
            "(1000 now)")
    assert repos.replaced_line(row) == line
    assert cli.main(["past-sessions"]) == 0
    said = capsys.readouterr()
    assert said.out.splitlines()[-1].startswith(f"2 sessions of {PROJECT}")
    assert said.err.splitlines() == [f"moxi cloud past-sessions: {line}"]
    assert cli.main(["past-sessions", sid(1), "--json"]) == 0
    said = capsys.readouterr()
    assert [s["session"] for s in json.loads(said.out)["pulled"]] == [sid(1)]
    assert said.err.splitlines() == [f"moxi cloud past-sessions: {line}"]


@pytest.mark.parametrize("days", ["14", "0", '"14"'])
def test_a_row_set_with_sessions_days_is_kept_and_its_days_count_for_nothing(days):
    set_row(f'{{ sessions_repo = "acme/api-sessions", sessions_days = {days} }}')
    [row] = repos.rows()
    assert row.problem is None and repos.most(row) == repos.DEFAULT_MOST
    assert "sessions_days" in row.raw and repos.replaced_line(row)


def test_a_refused_clone_says_to_attach_and_exits_3(made, monkeypatch, capsys):
    monkeypatch.setattr(past_sessions, "remote_url",
                        lambda name: (made.bare.parent / "missing.git").as_uri())
    assert cli.main(["past-sessions"]) == past_sessions.REFUSED_EXIT == 3
    out = capsys.readouterr().out.splitlines()
    assert out == [f"attach: {SESSIONS_REPO} (past sessions)",
                   f"{SESSIONS_REPO} is only to be attached, not cloned, whatever the attach "
                   "tool answers; run this same command again once it is attached"]
    assert not clone().exists()
    assert not Path(os.fspath(clone()) + ".new").exists()


def test_a_refresh_brings_the_newest_commit(made, capsys):
    made.add(1)
    made.commit()
    assert cli.main(["past-sessions"]) == 0
    made.add(2)
    made.put(made.rows[sid(1)]["path"])
    commit = made.commit()
    past_sessions.write_pulled(clone(), [past_sessions.Pulled(sid(1), made.rows[sid(1)]["path"])])
    assert cli.main(["past-sessions"]) == 0
    pulled = past_sessions.read_pulled(clone())
    assert held(clone()) == wanted(made.tree(commit), pulled)
    capsys.readouterr()


def test_a_left_clone_and_left_lock_files_are_cleared(made):
    made.add(1)
    made.commit()
    past_sessions.list_sessions()
    own = clone()
    new = Path(os.fspath(own) + ".new")
    (new / ".git").mkdir(parents=True)
    (new / "half").write_text("x")
    for name in ("index.lock", "HEAD.lock", "config.lock", "shallow.lock",
                 "refs/heads/main.lock", "objects/info/x.lock"):
        lock = own / ".git" / name
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text("")
    (own / "stray.txt").write_text("not the repo's")
    (own / ".git" / "kept-mark").write_text("the same clone")
    made.add(2)
    commit = made.commit()
    past_sessions.list_sessions()
    assert not new.exists()
    assert (own / ".git" / "kept-mark").exists()
    assert not [p for p in (own / ".git").rglob("*.lock")]
    assert held(own) == wanted(made.tree(commit), [])


def sharing_error(path):
    exc = PermissionError(errno.EACCES, "the file is in use", os.fspath(path))
    exc.winerror = 32
    return exc


@pytest.mark.parametrize("disappears", [False, True])
def test_clear_left_retries_a_lock_file_in_use(tmp_path, monkeypatch, disappears):
    own = tmp_path / "clone"
    lock = own / ".git" / "index.lock"
    lock.parent.mkdir(parents=True)
    lock.touch()
    unlink = Path.unlink
    attempts = 0

    def unlink_busy(path, *args, **kwargs):
        nonlocal attempts
        if path == Path(past_sessions.long_form(lock)):
            attempts += 1
            if attempts <= 2:
                if disappears and attempts == 2:
                    unlink(path)
                raise sharing_error(path)
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink_busy)
    past_sessions.clear_left(own)
    assert attempts == 3
    assert not lock.exists()


def test_clear_left_names_a_lock_file_that_stays_in_use(tmp_path, monkeypatch):
    own = tmp_path / "clone"
    lock = own / ".git" / "index.lock"
    lock.parent.mkdir(parents=True)
    lock.touch()
    unlink = Path.unlink

    def unlink_busy(path, *args, **kwargs):
        if path == Path(past_sessions.long_form(lock)):
            raise sharing_error(path)
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink_busy)
    monkeypatch.setattr(past_sessions, "GIT_STOP_WAIT_S", 0.02)
    with pytest.raises(past_sessions.Refused, match="run the command again") as refused:
        past_sessions.clear_left(own)
    assert os.fspath(lock) in str(refused.value)
    assert lock.exists()


def test_clear_left_uses_one_deadline_for_the_unfinished_clone_and_lock_files(
    tmp_path, monkeypatch,
):
    own = tmp_path / "clone"
    new = own.with_suffix(".new")
    new.mkdir()
    lock = own / ".git" / "index.lock"
    lock.parent.mkdir(parents=True)
    lock.touch()
    now = 0.0
    remove = past_sessions._remove
    unlink = Path.unlink

    def sleep(delay_s):
        nonlocal now
        now += delay_s

    def remove_busy(path):
        if path == new and now < 0.05:
            raise sharing_error(path)
        remove(path)

    def unlink_busy(path, *args, **kwargs):
        if path == Path(past_sessions.long_form(lock)):
            raise sharing_error(path)
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(past_sessions, "time", SimpleNamespace(monotonic=lambda: now, sleep=sleep))
    monkeypatch.setattr(past_sessions, "GIT_STOP_WAIT_S", 0.08)
    monkeypatch.setattr(past_sessions, "_remove", remove_busy)
    monkeypatch.setattr(Path, "unlink", unlink_busy)
    with pytest.raises(past_sessions.Refused, match="run the command again") as refused:
        past_sessions.clear_left(own)
    assert os.fspath(lock) in str(refused.value)
    assert not new.exists()
    assert now == pytest.approx(0.08)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows open files can block removal")
@pytest.mark.parametrize("released", [True, False])
def test_clear_left_waits_for_an_open_file_in_an_unfinished_clone(tmp_path, monkeypatch, released):
    own = tmp_path / "clone"
    new = own.with_suffix(".new")
    new.mkdir()
    held_file = new / "open-file"
    held_file.touch()

    with held_file.open("rb") as fh:
        if released:
            def release(delay_s):
                time.sleep(delay_s)
                fh.close()

            monkeypatch.setattr(past_sessions, "time", SimpleNamespace(
                monotonic=time.monotonic, sleep=release))
            past_sessions.clear_left(own)
            assert fh.closed
            assert not new.exists()
        else:
            monkeypatch.setattr(past_sessions, "GIT_STOP_WAIT_S", 0.02)
            with pytest.raises(past_sessions.Refused, match="run the command again") as refused:
                past_sessions.clear_left(own)
            assert os.fspath(held_file) in str(refused.value)
            assert held_file.exists()


@pytest.mark.parametrize("failed_step", ["clone", "fetch"])
def test_a_failed_git_step_clears_its_clone_before_retry(made, monkeypatch, failed_step):
    made.add(1)
    made.commit()
    own = clone()
    new = own.with_name(own.name + ".new")
    if failed_step == "fetch":
        past_sessions.list_sessions()
    retry_dir = new if failed_step == "clone" else own
    run_git = past_sessions.run_git
    remove = past_sessions._remove
    failed = False
    attempts = 0

    def fail_first_step(own, args, *, step, **kwargs):
        nonlocal failed
        if step == failed_step and not failed:
            failed = True
            if step == "clone":
                new.mkdir(parents=True)
            (retry_dir / "half").touch()
            raise past_sessions.GitFailed(step, "other", "git interrupted")
        return run_git(own, args, step=step, **kwargs)

    def remove_busy(path):
        nonlocal attempts
        if path == retry_dir:
            attempts += 1
            if attempts == 1:
                raise sharing_error(retry_dir / "half")
        remove(path)

    monkeypatch.setattr(past_sessions, "run_git", fail_first_step)
    monkeypatch.setattr(past_sessions, "_remove", remove_busy)
    assert past_sessions.list_sessions().sessions
    assert attempts == 2
    assert not new.exists()
    assert not (own / "half").exists()


def wait_for_git(child):
    child.wait(timeout=10)
    if sys.platform == "win32":
        deadline = time.monotonic() + 10
        while child.lifeline.running() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert child.lifeline.running() == 0


def stop_git(child):
    if sys.platform == "win32":
        if child.lifeline.running():
            child.lifeline.terminate()
    elif child.poll() is None:
        child.kill()
    wait_for_git(child)


@pytest.fixture
def start_git():
    with ExitStack() as children:
        def start(argv, **options):
            if sys.platform == "win32":
                child = proc.tie(argv, creationflags=subprocess.CREATE_NO_WINDOW, **options)
                children.callback(child.lifeline.close)
            else:
                child = subprocess.Popen(argv, start_new_session=True, **options)
            children.callback(stop_git, child)
            return child

        yield start


def test_a_living_git_of_an_earlier_run_is_ended_before_anything_is_cleared(made, start_git):
    made.add(1)
    made.commit()
    past_sessions.list_sessions()
    own = clone()
    gits_file = Path(os.fspath(own) + ".gits")
    left = start_git(["git", "-C", os.fspath(own), "cat-file", "--batch-check"],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    left.stdin.write(b"HEAD\n")
    left.stdin.flush()
    assert b" commit " in left.stdout.readline()
    named = proc.identity(left.pid)
    assert named is not None
    gits_file.write_text(json.dumps({"pid": named.pid, "started": named.started}))
    (own / ".git" / "index.lock").write_text("")
    past_sessions.list_sessions()
    wait_for_git(left)
    assert not proc.alive(named)
    assert not gits_file.exists()
    assert not (own / ".git" / "index.lock").exists()


def test_a_second_run_waits_for_the_lock_then_names_its_holder(made, monkeypatch):
    made.add(1)
    made.commit()
    past_sessions.list_sessions()
    lock_file = Path(os.fspath(clone()) + ".lock")
    holder = subprocess.Popen(
        [sys.executable, "-P", "-c",
         "import os, sys; from moxi import files\n"
         f"with files.lock({os.fspath(lock_file)!r}):\n"
         "    print('held', os.getpid(), flush=True); sys.stdin.readline()"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        # A venv's python on Windows is a launcher: the lock's holder is its child.
        said, holder_pid = holder.stdout.readline().split()
        assert said == "held"
        monkeypatch.setattr(past_sessions, "LOCK_WAIT_S", 0.3)
        with pytest.raises(past_sessions.Refused) as refused:
            past_sessions.list_sessions()
        assert refused.value.code == 75
        assert f"pid {holder_pid}" in str(refused.value)
    finally:
        holder.stdin.close()
        holder.wait(timeout=30)
    assert past_sessions.list_sessions().sessions


def test_a_clone_the_command_did_not_make_stays_as_it_was(made, tmp_path, monkeypatch,
                                                          capsys):
    made.add(1, changed=NOW - 3600)
    made.commit()
    theirs = tmp_path / "work" / "api-sessions"
    git_cmd(tmp_path, "clone", "-q", made.bare.as_uri(), os.fspath(theirs))
    git_cmd(theirs, "remote", "set-url", "origin",
            f"https://github.com/{SESSIONS_REPO}.git")
    (theirs / "mine.txt").write_text("the user's own")
    (theirs / ".git" / "index.lock").write_text("")

    def snapshot():
        out = {}
        for file in sorted(theirs.rglob("*")):
            if file.is_file():
                st = file.stat()
                out[file.relative_to(theirs).as_posix()] = (
                    hashlib.sha1(file.read_bytes()).hexdigest(), st.st_mtime_ns)
        return out

    before = snapshot()
    monkeypatch.chdir(theirs.parent)
    monkeypatch.setattr(time, "time", lambda: NOW)
    assert cli.main(["past-sessions"]) == 0
    assert cli.main(["past-sessions", "--json"]) == 0
    said = capsys.readouterr()
    assert snapshot() == before
    assert os.fspath(theirs) not in said.out + said.err
    assert "api-sessions\n" not in said.out


# -- the one rule under cut calls ------------------------------------------------------

#: The step of each cut whose git was still running when it was cut.
LIVE: list[str] = []


class Cut(BaseException):
    """The command was cut off here, as a session's command is."""


def cutting(monkeypatch, start_git, rand: random.Random, cut_at: int, *, kill: bool):
    """Cut the next call a few ms into its `cut_at`-th git. With `kill`, end and wait for
    the whole Windows Job Object or SIGKILL the leader on Linux and macOS. Otherwise
    leave the git running."""
    real = past_sessions.run_git
    calls = [0]
    started = []
    live = LIVE

    def run_git(own, args, *, step, timeout_s, stdin_data=None, cwd=None):
        calls[0] += 1
        if calls[0] != cut_at:
            return real(own, args, step=step, timeout_s=timeout_s, stdin_data=stdin_data,
                        cwd=cwd)
        argv = past_sessions.git_argv(own, args, step=step, cwd=cwd)
        child = start_git(argv, env=past_sessions._git_env(), stdin=subprocess.PIPE,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        named = proc.identity(child.pid)
        if named is not None:
            past_sessions._record_git(Path(os.fspath(own) + ".gits"), named)
        if stdin_data:
            try:
                child.stdin.write(stdin_data)
            except OSError:
                pass
        child.stdin.close()
        time.sleep(rand.choice([1, 2, 4, 7, 10, 15, 22, 30, 45]) / 1000)
        if child.poll() is None:
            live.append(step)
        if kill:
            stop_git(child)
        else:
            started.append(child)
        raise Cut

    monkeypatch.setattr(past_sessions, "run_git", run_git)
    return started


def test_after_any_cut_the_next_call_leaves_exactly_the_pulled_paths(made, monkeypatch, start_git):
    """60 calls, each cut in its clone, fetch, sparse step, checkout or clean by a git
    killed or left running, and a file cut short by hand at every third;
    after the next call every file has the newest commit's content and no other file is
    there. A kill ends the whole Windows Job Object or SIGKILLs the leader on Linux and
    macOS."""
    rand = random.Random(11)
    ids = [made.add(n, beside=rand.choice([2, 5, 9])) for n in range(10)]
    made.commit()
    pulled: list[past_sessions.Pulled] = []
    hits = 0
    LIVE.clear()
    for round_no in range(60):
        target = rand.choice(ids)
        rel = made.rows[target]["path"]
        made.put(rel)
        results_dir = made.src / rel[:-len(".jsonl")] / "tool-results"
        for name in rand.sample(sorted(os.listdir(results_dir)), 1):
            (results_dir / name).unlink()
        for k in range(rand.randrange(1, 4)):
            made.put(f"{rel[:-len('.jsonl')]}/tool-results/n{round_no}-{k}.txt")
        if round_no % 7 == 3:
            made.rows[target]["left_out"] = [
                f"{rel[:-len('.jsonl')]}/tool-results/{sorted(os.listdir(results_dir))[0]}"]
        commit = made.commit()
        chosen = sorted({p.session for p in pulled} | {rand.choice(ids)})[:6]
        pulled = [past_sessions.Pulled(s, made.rows[s]["path"],
                                       tuple(made.rows[s].get("left_out", ())))
                  for s in chosen]
        past_sessions.write_pulled(clone(), pulled)
        if round_no % 10 == 0 and clone().exists():
            past_sessions._remove(clone())
        steps = 6 if not clone().exists() else 5
        left = cutting(monkeypatch, start_git, rand, rand.randrange(1, steps + 1),
                       kill=rand.random() < 0.8)
        with pytest.raises(Cut):
            past_sessions.list_sessions()
        monkeypatch.setattr(past_sessions, "run_git", _REAL_RUN_GIT)
        files = [p for p in clone().rglob("*") if p.is_file() and ".git" not in p.parts
                 ] if clone().exists() else []
        if files and round_no % 3 == 0:
            victim = rand.choice(files)
            os.truncate(victim, victim.stat().st_size // 2)
        removed = []
        real_remove = past_sessions._remove
        monkeypatch.setattr(past_sessions, "_remove",
                            lambda path: removed.append(path) or real_remove(path))
        past_sessions.list_sessions()
        monkeypatch.setattr(past_sessions, "_remove", real_remove)
        assert clone() not in removed, f"round {round_no}: the clone was made again"
        for child in left:
            hits += 1
            assert child.poll() is not None
            wait_for_git(child)
        assert held(clone()) == wanted(made.tree(commit), pulled), f"round {round_no}"
    assert hits > 0
    assert {"fetch", "sparse-checkout", "checkout"} <= set(LIVE), LIVE


_REAL_RUN_GIT = past_sessions.run_git


# -- the pull --------------------------------------------------------------------------

def transcript(session_id: str, text: str) -> bytes:
    """A short Claude Code transcript: one user line and one assistant line."""
    stamp = iso(NOW - 3600)
    lines = [
        {"type": "user", "uuid": "u1", "timestamp": stamp, "isSidechain": False,
         "sessionId": session_id, "cwd": ACME_DIR,
         "message": {"role": "user", "content": text}},
        {"type": "assistant", "uuid": "a1", "parentUuid": "u1", "timestamp": stamp,
         "sessionId": session_id, "cwd": ACME_DIR, "requestId": "req_1",
         "message": {"model": "claude-test", "id": "msg_1", "type": "message",
                     "role": "assistant", "stop_reason": "end_turn",
                     "content": [{"type": "text", "text": "answered " + text}],
                     "usage": {"input_tokens": 2, "output_tokens": 3}}},
    ]
    return "".join(json.dumps(line) + "\n" for line in lines).encode("utf-8")


def pulled_ids() -> list[str]:
    return [p.session for p in past_sessions.read_pulled(clone())]


def test_a_pull_brings_one_session_whole_and_sessions_read_opens_it(made, monkeypatch,
                                                                   capsys):
    sessions_cli = pytest.importorskip("moxi_sessions.cli")
    monkeypatch.setattr(time, "time", lambda: NOW)
    wanted_id = made.add(1, changed=NOW - 3600)
    made.add(2, changed=NOW - 7200)
    made.write(made.rows[wanted_id]["path"], transcript(wanted_id, "where is the parser"))
    commit = made.commit()
    assert cli.main(["past-sessions", wanted_id[:8]]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("part 1 of 1: done (1 session, ")
    assert out[1:] == [f"moxi sessions read {wanted_id}"]
    assert pulled_ids() == [wanted_id]
    assert held(clone()) == wanted(made.tree(commit), past_sessions.read_pulled(clone()))
    assert sorted(held(clone())) == sorted(
        [past_sessions.LIST_FILE, made.rows[wanted_id]["path"],
         *(f"-home-you-acme/{wanted_id}/tool-results/r{k}.txt" for k in range(3)),
         f"-home-you-acme/{wanted_id}/subagents/agent-2.jsonl"])
    archives = config.load("sessions", _sessions_schema())["claude.archives"]
    assert list(archives) == [os.fspath(clone())]
    assert sessions_cli.main(["read", wanted_id]) == 0
    assert "where is the parser" in capsys.readouterr().out


def _sessions_schema():
    from moxi import modules

    found = modules.load("sessions")
    if not found.ok:
        pytest.skip(f"sessions is {found.state}")
    return config.schema_for(found)


def test_archives_keep_what_is_there_and_take_backup(made, monkeypatch, capsys):
    _sessions_schema()
    monkeypatch.setattr(time, "time", lambda: NOW)
    main_id = made.add(1)
    backup_id = made.add(2, under="backup/-home-you-acme")
    made.commit()
    config.set_value("sessions", "claude.archives", ["/old/archive"], by="test")
    assert cli.main(["past-sessions", main_id, backup_id, main_id]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-2:] == [f"moxi sessions read {main_id}", f"moxi sessions read {backup_id}"]
    archives = config.load("sessions", _sessions_schema())["claude.archives"]
    assert list(archives) == ["/old/archive", os.fspath(clone()),
                              os.fspath(clone() / "backup")]
    assert cli.main(["past-sessions", main_id]) == 0
    assert list(config.load("sessions", _sessions_schema())["claude.archives"]) == list(
        archives)


@pytest.mark.parametrize(("asked", "why"), [
    ("ffff", "ffff is no session in the repo's list"),
    ("0000000", "0000000 is the start of more than one session: "),
    (sid(3), f"{sid(3)} is not among the project's newest 2 sessions (its last line is "
             "from "),
    (sid(4), f"{sid(4)} is another project's: it was started outside this project's "
             "sessions_folders"),
    (sid(5)[:12], f"{sid(5)} is another project's"),
])
def test_an_id_is_refused_with_its_reason_and_nothing_is_pulled(made, monkeypatch,
                                                                 capsys, asked, why):
    monkeypatch.setattr(time, "time", lambda: NOW)
    made.add(1)
    made.add(2)
    made.add(3, changed=NOW - 15 * DAY_S)
    made.add(4, start_dir=OTHER_DIR, under="-home-you-other")
    made.add(5, start_dir=ACME_DIR + "-old", under="-home-you-acme-old")
    made.commit()
    set_row(f'{{ sessions_repo = "{SESSIONS_REPO}", sessions_folders = ["{ACME_DIR}"], '
            'sessions_most = 2 }')
    assert cli.main(["past-sessions", sid(1), asked]) == 1
    err = capsys.readouterr().err
    assert why in err
    assert pulled_ids() == []
    assert set(held(clone())) == {past_sessions.LIST_FILE}


def test_ids_and_all_together_are_refused(made, capsys):
    assert cli.main(["past-sessions", "--all", sid(1)]) == 1
    assert "not both" in capsys.readouterr().err


def _text_sessions(made) -> list[str]:
    """Two sessions whose files are text: one with LF line ends, one with CRLF."""
    ids = []
    for n, end in ((1, b"\n"), (2, b"\r\n")):
        session_id = made.add(n, changed=NOW - 3600 * n, beside=1)
        row = made.rows[session_id]
        made.write(row["path"], transcript(session_id, "text").replace(b"\n", end))
        beside = row["path"][:-len(".jsonl")]
        made.write(f"{beside}/tool-results/r0.txt", b"one" + end + b"two" + end)
        made.write(f"{beside}/subagents/agent-0.jsonl", b'{"a": 1}' + end)
        ids.append(session_id)
    return ids


def _autocrlf(monkeypatch, tmp_path) -> None:
    """Have every git the command meets read `core.autocrlf=true`, as Git for Windows'
    own config gives it."""
    config_file = tmp_path / "autocrlf.gitconfig"
    config_file.write_bytes(b"[core]\n\tautocrlf = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.fspath(config_file))


def test_pulled_text_holds_the_commit_s_bytes_with_autocrlf_on(made, monkeypatch, tmp_path,
                                                                capsys):
    monkeypatch.setattr(time, "time", lambda: NOW)
    ids = _text_sessions(made)
    commit = made.commit()
    _autocrlf(monkeypatch, tmp_path)
    assert cli.main(["past-sessions", *ids]) == 0
    assert sorted(pulled_ids()) == sorted(ids)
    assert held(clone()) == wanted(made.tree(commit), past_sessions.read_pulled(clone()))
    assert cli.main(["past-sessions"]) == 0
    assert held(clone()) == wanted(made.tree(commit), past_sessions.read_pulled(clone()))
    capsys.readouterr()


def test_pulled_text_holds_the_commit_s_bytes_under_the_repo_s_own_eol(made, monkeypatch,
                                                                       capsys):
    monkeypatch.setattr(time, "time", lambda: NOW)
    ids = _text_sessions(made)
    made.write(".gitattributes", b"*.jsonl text eol=crlf\n*.txt text eol=crlf\n")
    commit = made.commit()
    assert cli.main(["past-sessions", *ids]) == 0
    assert held(clone()) == wanted(made.tree(commit), past_sessions.read_pulled(clone()))
    capsys.readouterr()


#: A file time well before the index is written, so git trusts the index's sizes and times.
OLD_STAMP = 1_600_000_000


def test_an_older_clone_s_converted_files_get_the_commit_s_bytes_back(made, monkeypatch,
                                                                       tmp_path, capsys):
    """A clone checked out before its attributes were written, with line ends converted
    and git's index taking the converted files as clean."""
    monkeypatch.setattr(time, "time", lambda: NOW)
    ids = _text_sessions(made)
    commit = made.commit()
    _autocrlf(monkeypatch, tmp_path)
    with monkeypatch.context() as older:
        older.setattr(past_sessions, "hold_bytes", lambda own: None)
        assert cli.main(["past-sessions", *ids]) == 0
    own = clone()
    assert held(own) != wanted(made.tree(commit), past_sessions.read_pulled(own))
    for top, dirs, names in os.walk(own):
        if Path(top) == own:
            dirs.remove(".git")
        for name in names:
            os.utime(Path(top, name), (OLD_STAMP, OLD_STAMP))
    subprocess.run(past_sessions.git_argv(own, ["update-index", "-q", "--refresh"],
                                          step="refresh"),
                   env=past_sessions._git_env(), capture_output=True, check=False)
    assert cli.main(["past-sessions"]) == 0
    assert held(own) == wanted(made.tree(commit), past_sessions.read_pulled(own))
    capsys.readouterr()


def test_left_out_files_are_not_pulled_and_are_named(made, monkeypatch, capsys):
    monkeypatch.setattr(time, "time", lambda: NOW)
    held_back = "-home-you-acme/" + sid(1) + "/tool-results/r1.txt"
    made.add(1, left_out=(held_back,))
    commit = made.commit()
    assert cli.main(["past-sessions", sid(1)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert f"left out of {sid(1)}: {held_back} (the repo holds it back)" in out
    assert held_back not in held(clone())
    assert held(clone()) == wanted(made.tree(commit), past_sessions.read_pulled(clone()))
    # A later list that no longer holds it back brings it.
    del made.rows[sid(1)]["left_out"]
    commit = made.commit()
    assert cli.main(["past-sessions"]) == 0
    assert held_back in held(clone())
    assert held(clone()) == wanted(made.tree(commit), past_sessions.read_pulled(clone()))


def test_all_pulls_in_parts_and_a_second_all_goes_on(made, monkeypatch, capsys):
    monkeypatch.setattr(time, "time", lambda: NOW)
    ids = [made.add(n, changed=NOW - 60 * (n + 1)) for n in range(5)]
    # The sixth newest is past the row's limit, and --all leaves it.
    made.add(9, changed=NOW - 20 * DAY_S)
    commit = made.commit()
    set_row(f'{{ sessions_repo = "{SESSIONS_REPO}", sessions_folders = ["{ACME_DIR}"], '
            'sessions_most = 5 }')
    monkeypatch.setattr(past_sessions, "PART_BYTES", 3500)
    # Sizes 1000 to 5000, newest first: parts [1000, 2000], [3000], [4000], [5000].
    real_place = past_sessions.place
    placed = [0]

    def place_then_cut(own, at, pulled):
        real_place(own, at, pulled)
        placed[0] += 1
        if placed[0] == 3:
            raise Cut

    monkeypatch.setattr(past_sessions, "place", place_then_cut)
    with pytest.raises(Cut):
        cli.main(["past-sessions", "--all"])
    first = capsys.readouterr().out.splitlines()
    assert first == ["part 1 of 4: done (2 sessions, 3.0 KB)"]
    assert pulled_ids() == ids[:2]
    monkeypatch.setattr(past_sessions, "place", real_place)
    assert cli.main(["past-sessions", "--all"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:3] == ["part 1 of 3: done (1 session, 3.0 KB)",
                       "part 2 of 3: done (1 session, 4.0 KB)",
                       "part 3 of 3: done (1 session, 5.0 KB)"]
    assert out[3:] == [f"moxi sessions read {s}" for s in ids]
    assert pulled_ids() == ids
    assert held(clone()) == wanted(made.tree(commit), past_sessions.read_pulled(clone()))


def test_the_json_of_a_pull(made, monkeypatch, capsys):
    monkeypatch.setattr(time, "time", lambda: NOW)
    made.add(1, left_out=("-home-you-acme/" + sid(1) + "/tool-results/r0.txt",))
    made.commit()
    assert cli.main(["past-sessions", sid(1), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["pulled"] == [{"session": sid(1), "path": made.rows[sid(1)]["path"],
                               "read": f"moxi sessions read {sid(1)}",
                               "left_out": made.rows[sid(1)]["left_out"]}]
    assert len(data["parts"]) == 1 and data["most"] == 1000


def test_a_pull_fetches_only_the_asked_paths_in_one_pack(made, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: NOW)
    for n in range(6):
        made.add(n, beside=4)
    made.commit()
    past_sessions.list_sessions()
    pack_dir = clone() / ".git" / "objects" / "pack"

    def packs():
        return {p.name for p in pack_dir.glob("*.pack")}

    def blobs() -> set[str]:
        listing = git_cmd(clone(), "-c", "fetch.negotiationAlgorithm=noop", "cat-file",
                          "--batch-all-objects", "--batch-check=%(objecttype) %(objectname)")
        return {line.split()[1] for line in listing.splitlines() if line.startswith("blob")}

    before_packs, before_blobs = packs(), blobs()
    past_sessions.pull([sid(2), sid(4)])
    new_packs = packs() - before_packs
    assert len(new_packs) == 1
    asked = {rel for rel in made.tree()
             if any(rel == made.rows[s]["path"]
                    or rel.startswith(made.rows[s]["path"][:-len(".jsonl")] + "/")
                    for s in (sid(2), sid(4)))}
    want = {git_cmd(made.bare, "rev-parse", f"main:{rel}").strip() for rel in asked}
    assert blobs() - before_blobs == want


# -- paths over Windows' limit ---------------------------------------------------------

def test_every_git_gets_long_paths_on_windows_and_only_there(monkeypatch, tmp_path):
    argv = past_sessions.git_argv(tmp_path, ["status"], step="status")
    assert ("core.longpaths=true" in argv) == (os.name == "nt")
    monkeypatch.setattr(past_sessions, "_windows", lambda: True)
    argv = past_sessions.git_argv(tmp_path, ["fetch", "-q"], step="fetch")
    assert argv[1:] == ["-c", "core.longpaths=true", "-C", os.fspath(tmp_path), "fetch", "-q"]
    monkeypatch.setattr(past_sessions, "_windows", lambda: False)
    argv = past_sessions.git_argv(tmp_path, ["fetch", "-q"], step="fetch")
    assert argv[1:] == ["-C", os.fspath(tmp_path), "fetch", "-q"]


def test_a_long_form_is_windows_own(monkeypatch):
    if os.name != "nt":
        assert past_sessions.long_form("/a/b") == "/a/b"
    monkeypatch.setattr(past_sessions, "_windows", lambda: True)
    assert past_sessions.long_form("C:\\a\\b") == "\\\\?\\C:\\a\\b"
    assert past_sessions.long_form("C:/a/b") == "\\\\?\\C:\\a\\b"
    assert past_sessions.long_form("\\\\host\\share\\x") == "\\\\?\\UNC\\host\\share\\x"
    assert past_sessions.long_form("\\\\?\\C:\\a") == "\\\\?\\C:\\a"
    monkeypatch.setattr(past_sessions, "_windows", lambda: False)
    assert past_sessions.long_form("/a/b") == "/a/b"


def test_a_pulled_file_that_can_t_be_opened_is_named_with_its_reason(made, monkeypatch,
                                                                    capsys):
    monkeypatch.setattr(time, "time", lambda: NOW)
    asked = made.add(1, changed=NOW - 3600)
    made.commit()
    refused = os.fspath(clone() / f"-home-you-acme/{asked}/tool-results/r1.txt")
    real_open = open

    def fake_open(path, *args, **kwargs):
        if os.fspath(path) == refused:
            raise OSError(2, "No such file or directory", os.fspath(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(past_sessions, "open", fake_open, raising=False)
    assert cli.main(["past-sessions", asked]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[1:] == [f"moxi sessions read {asked}",
                       f"can't be opened here: {refused} (No such file or directory)"]
    assert cli.main(["past-sessions", asked, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["unopened"] == [{"path": refused, "reason": "No such file or directory"}]
    with monkeypatch.context() as windows:
        windows.setattr(past_sessions, "_windows", lambda: True)
        long_path = "C:\\" + "x" * 300
        why = past_sessions._why_unopened(long_path, OSError(2, "No such file or directory"))
        assert why == ("No such file or directory; its path has 303 characters, and "
                       "Windows opens one of 260 or more only with long paths switched on")
        assert past_sessions._why_unopened("C:\\x", OSError(2, "gone")) == "gone"


def test_a_pulled_file_over_260_characters_is_read_whole_or_named(made, monkeypatch,
                                                                 capsys):
    """The clone in its own place under the test's home, and a project folder with a long
    name: the session file's path passes 260 characters on every system. Where the
    machine opens such a path (Linux, macOS, Windows with long paths switched on) it is
    read whole; where it can't, the pull names it with its reason."""
    sessions_cli = pytest.importorskip("moxi_sessions.cli")
    _sessions_schema()
    monkeypatch.setattr(past_sessions, "clone_dir", REAL_CLONE_DIR)
    monkeypatch.setattr(time, "time", lambda: NOW)
    under = "-home-you-acme-" + "-".join(["a-project-folder-with-a-long-name"] * 6)
    asked = made.add(1, changed=NOW - 3600, under=under)
    made.write(made.rows[asked]["path"], transcript(asked, "the long way round"))
    made.commit()
    assert cli.main(["past-sessions", asked[:8]]) == 0
    out = capsys.readouterr().out.splitlines()
    session_file = os.fspath(clone().joinpath(under, f"{asked}.jsonl"))
    assert len(session_file) > 260
    beside = Path(past_sessions.long_form(clone().joinpath(under, asked)))
    assert sorted(p.relative_to(beside).as_posix() for p in beside.rglob("*")
                  if p.is_file()) == ["subagents/agent-2.jsonl",
                                      *(f"tool-results/r{k}.txt" for k in range(3))]
    try:
        with open(session_file, "rb") as fh:
            whole = fh.read()
    except OSError:
        whole = None
    if whole is not None:
        assert out[1:] == [f"moxi sessions read {asked}"]
        assert whole == transcript(asked, "the long way round")
        assert sessions_cli.main(["read", asked]) == 0
        assert "the long way round" in capsys.readouterr().out
    else:
        assert out[1] == f"moxi sessions read {asked}"
        assert any(line.startswith(f"can't be opened here: {session_file} (")
                   for line in out[2:])
