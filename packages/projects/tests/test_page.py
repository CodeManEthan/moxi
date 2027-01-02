"""projects' page server in process, through loopback's strict app.

Loopback is reached as the page reaches it, through `moxi.modules.load`: projects'
distribution doesn't require it, so these tests don't import it either. The app runs
behind `guard` with an upstream profile, as the runner serves it, with strict projection,
so a handler that sends a key its route doesn't declare, or a value of another type, fails
here. A new app stands for the page server after a restart: its key table is empty.

Every test runs with the site fixture, so the only contributions are the ones a test
installs, and with the core's record of a terminal whose environment is this process's, so
a write isn't refused for want of one; a test of the comparison writes another.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import time
import types
from collections.abc import Mapping
from urllib.parse import urlencode

import pytest

import moxi.modules
from moxi import modules, paths
from moxi_dev.testing import (PROC_WAIT_S, console_script, need_symlinks, timed_slack,
                              toml_string, wait_for)
from moxi_projects import (acts, api, cli, page, pagecheck, pagehandlers, pagestat, rules,
                           settings, store)

TOKEN = "T" * 43
SERVER_ID = "0123456789abcdef0123456789abcdef"
PORT = 4321
KEY = "K" * 43
#: Jobs as the page mints them, one per press of its remove button.
JOB = "0123456789abcdef" * 2
OTHER_JOB = "fedcba9876543210" * 2

posix_only = pytest.mark.skipif(sys.platform == "win32",
                                reason="the fake git is a POSIX shell script")


def loopback():
    found = modules.load("ui", interface=3)
    assert found.ok, found.reason
    return found.api.loopback


LB = loopback()


@pytest.fixture(autouse=True)
def only_the_tests_contributions(site):
    """No installed module's contribution reaches these tests."""
    return site


@pytest.fixture(autouse=True)
def a_terminal_has_recorded(terminal_record):
    """The user's own terminal last ran with this process's environment, so the page
    server's places agree with it."""
    return terminal_record()


def served():
    inner = LB.app(page.PAGE, module="projects", server_id=SERVER_ID, strict=True)
    profile = LB.upstream(LB.build_table(page.PAGE)[0], token=TOKEN, port=PORT)
    return LB.guard(inner, lambda: profile)


async def _send(app, method: str, path: str, *, query: str = "", body: dict | None = None,
                key: str | None = None, marked: bool = False) -> tuple[int, dict | None]:
    headers = [(b"host", b"127.0.0.1:%d" % PORT), (b"x-moxi-token", TOKEN.encode())]
    if marked:
        # The shell's mark of a page opened from the operator's own terminal.
        headers.append((b"x-moxi-person", b"1"))
    raw = b""
    if method == "POST":
        headers.append((b"content-type", b"application/json"))
        raw = json.dumps(body or {}).encode()
        headers.append((b"content-length", str(len(raw)).encode()))
    if key is not None:
        headers.append((b"idempotency-key", key.encode()))
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1", "server": ("127.0.0.1", PORT),
        "client": ("127.0.0.1", 50000), "scheme": "http", "method": method,
        "root_path": "", "path": path, "raw_path": path.encode("ascii"),
        "query_string": query.encode(), "headers": headers, "state": {},
    }
    sent = {"status": 0, "body": b""}
    asked = [False]

    async def receive():
        if not asked[0]:
            asked[0] = True
            return {"type": "http.request", "body": raw, "more_body": False}
        await asyncio.sleep(3600)

    async def send(message):
        if message["type"] == "http.response.start":
            sent["status"] = message["status"]
        elif message["type"] == "http.response.body":
            sent["body"] += message.get("body", b"")

    await app(scope, receive, send)
    return sent["status"], json.loads(sent["body"]) if sent["body"] else None


def get(path: str, query: str = "", app=None, *,
        marked: bool = False) -> tuple[int, dict | None]:
    return asyncio.run(_send(app or served(), "GET", path, query=query, marked=marked))


def read(path: str, query: str = "", *, marked: bool = False) -> dict:
    status, body = get(path, query, marked=marked)
    assert status == 200, body
    return body


def post(path: str, body: dict | None = None, *, key: str | None = None,
         app=None, marked: bool = False) -> tuple[int, dict | None]:
    return asyncio.run(_send(app or served(), "POST", path, body=body, key=key,
                             marked=marked))


def done(path: str, body: dict) -> dict:
    status, answer = post(path, body)
    assert status == 200, answer
    return answer


def refused(answer: tuple[int, dict | None]) -> str:
    status, body = answer
    assert status == 422, body
    return body["refused"]


def holds(sentence: str) -> str:
    return f'''
INTERFACE = 1

def refuse_remove(project):
    return {sentence!r}
'''


def fake_git(bin_dir, body: str) -> str:
    """A `git` script holding `body`. Returns PATH with its directory first."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "git"
    script.write_text("#!/bin/sh\n" + body + "\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return os.pathsep.join([str(bin_dir), "/usr/bin", "/bin"])


def _set_user_version(path, version: int) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit()
    finally:
        conn.close()


def _refuse_loose(monkeypatch) -> None:
    """This process is loose code, and the test fence does not own the store."""
    import importlib

    claim = importlib.import_module("moxi._store_claim")
    monkeypatch.setattr(claim, "source", lambda: claim.Source("loose"))
    monkeypatch.setattr(claim, "_test_owns", lambda path: False)
    monkeypatch.setattr(claim, "_checkout_store_upgrade", False)


def _status_rows(path) -> list[str]:
    conn = sqlite3.connect(path)
    try:
        return [row[0] for row in conn.execute("SELECT key FROM remove_status")]
    finally:
        conn.close()


# -- the table ------------------------------------------------------------------------------

def test_the_gate_matrix_passes():
    assert LB.gate_matrix(page.PAGE)


def test_the_page_declares_its_reads_and_acts_none_the_gateways():
    routes = {r["path"]: r for r in LB.export(page.PAGE)["routes"]}
    assert {p for p, r in routes.items() if r["kind"] == "read"} == {
        "/api/projects", "/api/project", "/api/github", "/api/github-account",
        "/api/github-name", "/api/folder", "/api/browse", "/api/kinds",
        "/api/new-folder", "/api/questions", "/api/where", "/api/packages", "/api/remove-check",
        "/api/remove-status"}
    assert {p for p, r in routes.items() if r["kind"] == "act"} == {
        "/api/add", "/api/set", "/api/agents-add", "/api/agents-remove", "/api/github-create",
        "/api/projects-dir",
        "/api/packages-set", "/api/remove"}
    assert {p for p, r in routes.items() if r.get("confirmed")} == set()
    assert not any(r["gateway"] or r["stream"] for r in routes.values())


def _marks(shape: dict, at: str = "") -> dict[str, str]:
    """Each marked value of an exported shape, by its dotted place (`[]` a list's item,
    `.*` a table whose keys are data)."""
    found = {at: shape["mark"]} if shape.get("mark") else {}
    items = shape.get("items")
    if shape["type"] == "list":
        found.update(_marks(items, at + "[]"))
    elif shape["type"] == "table":
        if isinstance(items, dict) and isinstance(items.get("type"), str):
            found.update(_marks(items, at + ".*"))
        else:
            for key, sub in items.items():
                found.update(_marks(sub, f"{at}.{key}"))
    return found


def test_every_root_is_marked_path_and_every_sentence_redact():
    marks: dict[str, str] = {}
    for route in LB.export(page.PAGE)["routes"]:
        for key, shape in route["returns"].items():
            marks.update({f"{route['path']} {k}": v for k, v in _marks(shape, key).items()})
    roots = {f"{path} {at}.{field}"
             for path, at in (("/api/projects", "projects[]"), ("/api/project", "project"),
                              ("/api/add", "project"), ("/api/set", "project"),
                              ("/api/agents-add", "project"),
                              ("/api/agents-remove", "project"))
             for field in ("root", "notes_root", "dirs.*")}
    assert {k for k, v in marks.items() if v == "path"} == roots | {
        "/api/projects home", "/api/folder path", "/api/where store", "/api/where git",
        "/api/browse roots[].path", "/api/browse path", "/api/browse root",
        "/api/browse crumbs[].path", "/api/browse folders[].path",
        "/api/new-folder parent", "/api/new-folder home",
        "/api/projects-dir parent", "/api/projects-dir home"}
    assert {k for k, v in marks.items() if v == "redact"} == {
        "/api/kinds broken[].reason", "/api/add notes[]", "/api/add warnings[]",
        "/api/add asked[]", "/api/questions questions[].text",
        "/api/questions questions[].later", "/api/set asked[]", "/api/set notes[]",
        "/api/set warnings[]", "/api/where note",
        "/api/remove-check refusals[].sentence", "/api/remove-check refusals[].fix",
        "/api/remove-status reason", "/api/remove-status fix",
        "/api/remove-status sentences[]", "/api/remove reason", "/api/remove fix",
        "/api/remove sentences[]", "/api/remove warnings[]",
        "/api/remove-status warnings[]", "/api/packages note",
        "/api/browse note", "/api/browse problem",
        "/api/browse crumbs[].name", "/api/browse folders[].name",
        "/api/github-create line", "/api/github-create command",
        "/api/github-create enable", "/api/github-create lines[]"}


def test_the_announcement_offers_the_page_and_imports_none_of_it():
    from moxi_projects import module

    assert module.PAGE == "moxi_projects.page:PAGE"
    assert "ui" in module.OPTIONAL
    assert not hasattr(module, "BUDGETS")
    probe = ("import sys, moxi_projects.module, moxi_projects.cli, moxi_projects.api\n"
             "print(sorted(m for m in sys.modules if m.startswith(('moxi_ui', "
             "'moxi_projects.page'))))")
    done_ = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True,
                           timeout=60, check=True)
    assert done_.stdout.strip() == "[]"


def test_the_export_carries_the_measured_budget():
    exported = LB.export(page.PAGE)
    assert exported["budget"] == {"rss": "90M", "fds": 32} == page.BUDGET


def test_each_component_is_a_built_asset_of_the_page():
    from moxi_projects import module

    assets = set(LB.export(page.PAGE)["assets"])
    assert set(module.COMPONENTS) == {"page", "home-projects", "picker", "card", "add"}
    for name, decl in module.COMPONENTS.items():
        assert decl["script"] == f"{name}.js"
        assert decl["script"] in assets
        assert decl["contract"] == 1
        assert (decl["place"] == "page") == (name == "page")
    home_decl = module.COMPONENTS["home-projects"]
    assert (home_decl["home"], home_decl["home_as"], home_decl["place"], home_decl["order"]) == (
        True, "projects", "block", 20)
    assert module.COMPONENTS["card"]["attributes"]["key"]["required"] is True
    assert "{key}" in module.COMPONENTS["picker"]["doc"]
    assert "moxi-change" in module.COMPONENTS["picker"]["doc"]


# -- reads ----------------------------------------------------------------------------------

def test_projects_lists_every_project_by_key_as_the_read_api_does(golden_copy):
    body = read("/api/projects")
    assert body["projects"] == [{**p.as_dict(), "exists": False}
                                for p in api.list_projects()]
    assert [p["key"] for p in body["projects"]] == ["alpha", "Beta", "delta.web", "gamma"]
    alpha = body["projects"][0]
    assert alpha["agents"] == ["lead-a", "helper", "scout"]
    assert alpha["root"] == os.path.join(golden_copy, "alpha")


def test_projects_by_kind(golden_copy):
    assert [p["key"] for p in read("/api/projects", "kind=agent")["projects"]] == ["Beta"]
    assert read("/api/projects", "kind=nothing")["projects"] == []


def test_no_store_yet_lists_nothing_and_makes_no_file(store_path):
    assert read("/api/projects")["projects"] == []
    assert not store_path.exists()


# -- the list's home, notes and exists ---------------------------------------------------

@pytest.fixture
def own_pool(monkeypatch):
    """A stat pool of the test's own, so no thread or pending stat leaks between tests."""
    fresh = pagestat.Pool()
    monkeypatch.setattr(pagestat, "_POOL", fresh)
    return fresh


def _exists(body: dict) -> dict[str, bool | None]:
    return {p["key"]: p["exists"] for p in body["projects"]}


def _register(*rows) -> None:
    store.write(lambda conn: [store.insert(conn, key=k, root=str(r)) for k, r in rows])


def test_exists_says_whether_each_root_is_a_dir_now(tmp_path, own_pool):
    there = tmp_path / "there"
    there.mkdir()
    a_file = tmp_path / "a-file"
    a_file.write_text("")
    _register(("there", there), ("gone", tmp_path / "gone"), ("file", a_file),
              ("under-file", a_file / "sub"))
    assert _exists(read("/api/projects")) == {"there": True, "gone": False, "file": False,
                                              "under-file": False}


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="POSIX permissions, which root ignores")
def test_exists_is_null_when_the_stat_fails_another_way(tmp_path, own_pool):
    shut = tmp_path / "shut"
    (shut / "proj").mkdir(parents=True)
    _register(("proj", shut / "proj"))
    shut.chmod(0)
    try:
        assert _exists(read("/api/projects")) == {"proj": None}
    finally:
        shut.chmod(0o755)


def test_a_stat_that_hangs_reads_null_inside_the_bound_and_is_not_asked_again(
        tmp_path, monkeypatch):
    quick, slow = tmp_path / "quick", tmp_path / "slow"
    quick.mkdir()
    slow.mkdir()
    _register(("quick", quick), ("slow", slow))
    let_go = threading.Event()
    asked: list[str] = []

    def stat(path):
        asked.append(path)
        if path == str(slow):
            let_go.wait(30)
        return os.stat(path)

    monkeypatch.setattr(pagestat, "_POOL", pagestat.Pool(stat=stat))
    try:
        start = time.monotonic()
        assert _exists(read("/api/projects")) == {"quick": True, "slow": None}
        assert time.monotonic() - start < 2
        assert _exists(read("/api/projects")) == {"quick": True, "slow": None}
        assert asked.count(str(slow)) == 1
        assert asked.count(str(quick)) == 2
    finally:
        let_go.set()
    wait_for(lambda: pagestat._POOL._out[str(slow)].ended.is_set(), timeout=PROC_WAIT_S,
             what="the hung stat to end")
    assert _exists(read("/api/projects")) == {"quick": True, "slow": True}
    assert asked.count(str(slow)) == 1
    assert _exists(read("/api/projects")) == {"quick": True, "slow": True}
    assert asked.count(str(slow)) == 2


def test_a_late_answer_past_its_age_is_dropped_and_the_path_asked_anew(tmp_path):
    slow = tmp_path / "slow"
    slow.mkdir()
    let_go = threading.Event()
    asked: list[str] = []

    def stat(path):
        asked.append(path)
        if len(asked) == 1:
            let_go.wait(30)
            raise FileNotFoundError(path)
        return os.stat(path)

    pool = pagestat.Pool(stat=stat, kept_s=0.05)
    assert pool.look([str(slow)]) == {str(slow): None}
    let_go.set()
    wait_for(lambda: pool._out[str(slow)].ended.is_set(), timeout=PROC_WAIT_S,
             what="the late stat to end")
    time.sleep(0.1)
    # The late answer said missing; it is past its age, so the path is asked again.
    assert pool.look([str(slow)]) == {str(slow): pagestat.DIR}
    assert len(asked) == 2
    assert pagestat.KEPT_S == 10.0


def test_a_hung_mount_holds_at_most_four_threads(tmp_path):
    let_go = threading.Event()
    pool = pagestat.Pool(stat=lambda path: let_go.wait(30) and os.stat(path))
    before = threading.active_count()
    try:
        found = pool.look([str(tmp_path / f"r{n}") for n in range(9)], timeout_s=0.05)
        assert set(found.values()) == {None}
        assert pool._threads == pagestat.WORKERS == 4
        assert threading.active_count() - before == 4
    finally:
        let_go.set()


def test_home_is_where_moxi_paths_places_it(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "the-home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "the-home"))
    assert read("/api/projects")["home"] == str(paths.home())
    assert read("/api/projects")["home"] == str(tmp_path / "the-home")


@pytest.mark.skipif(sys.platform == "win32", reason="HOME and the user database")
def test_an_empty_home_reads_as_unset_and_nothing_placing_one_is_null(monkeypatch):
    monkeypatch.setenv("HOME", "")
    monkeypatch.setattr(paths, "_account_home", lambda: "/from/the/user/database")
    assert read("/api/projects")["home"] == "/from/the/user/database"
    monkeypatch.setattr(paths, "_account_home", lambda: None)
    assert read("/api/projects")["home"] is None


def test_notes_installed_says_whether_notes_is(site):
    assert read("/api/projects")["notes_installed"] is False
    site.module("notes")
    moxi.modules.reset()
    assert read("/api/projects")["notes_installed"] is True


# -- the folder read --------------------------------------------------------------------

def at_path(path) -> dict:
    from urllib.parse import quote

    return read("/api/folder", f"path={quote(str(path), safe='')}")


NOTHING = dict.fromkeys(("path", "exists", "has_git", "is_empty", "project", "how", "key",
                         "taken"))


def test_a_git_dir_a_plain_one_and_a_missing_one(tmp_path, own_pool, store_path):
    repo = tmp_path / "finch-scripts"
    (repo / ".git").mkdir(parents=True)
    plain = tmp_path / "plain"
    plain.mkdir()
    assert at_path(repo) == {"path": str(repo), "exists": True, "has_git": True,
                               "is_empty": False, "project": None, "how": None, "key": "finch-scripts",
                               "taken": False}
    assert at_path(plain)["exists"] is True and at_path(plain)["has_git"] is False
    gone = at_path(tmp_path / "not-yet")
    assert gone["exists"] is False and gone["has_git"] is None and gone["key"] == "not-yet"
    assert not store_path.exists()


def test_a_worktrees_git_file_counts_as_git(tmp_path, own_pool):
    tree = tmp_path / "wt"
    tree.mkdir()
    (tree / ".git").write_text("gitdir: /somewhere\n")
    assert at_path(tree)["has_git"] is True


def test_a_file_is_not_a_dir(tmp_path, own_pool):
    a_file = tmp_path / "a-file"
    a_file.write_text("")
    assert at_path(a_file)["exists"] is False and at_path(a_file)["has_git"] is None


def test_how_the_path_stands_to_the_project_it_is_in(tmp_path, own_pool):
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    _register(("Proj", root))
    at_root = at_path(str(root) + os.sep)
    assert (at_root["path"], at_root["project"], at_root["how"]) == (str(root), "Proj",
                                                                     "root")
    assert at_root["key"] == "proj" and at_root["taken"] is True
    inside = at_path(root / "src")
    assert (inside["project"], inside["how"], inside["taken"]) == ("Proj", "inside", False)
    sibling = tmp_path / "proj2"
    sibling.mkdir()
    assert at_path(sibling)["project"] is None


def test_a_symlinked_spelling_of_a_root_is_that_root(tmp_path, own_pool):
    need_symlinks()
    root = tmp_path / "real"
    root.mkdir()
    link = tmp_path / "link"
    link.symlink_to(root, target_is_directory=True)
    _register(("real", root))
    assert at_path(link)["how"] == "root"


def test_a_symlink_into_a_root_is_inside(tmp_path, own_pool):
    need_symlinks()
    root = tmp_path / "real"
    (root / "src").mkdir(parents=True)
    link = tmp_path / "into"
    link.symlink_to(root / "src", target_is_directory=True)
    _register(("real", root))
    assert pagehandlers._how(str(link), str(root)) == "inside"
    assert pagehandlers._how(str(link / "deeper"), str(root)) == "inside"


def test_root_and_inside_go_by_file_identity_on_a_disk_that_ignores_case(tmp_path, monkeypatch):
    root = tmp_path / "code" / "atlas-api"
    (root / "src").mkdir(parents=True)
    (tmp_path / "code" / "other").mkdir()
    real = os.stat
    base = str(tmp_path)

    def folded(path, *args, **kwargs):
        # A disk that ignores case, as macOS's does: every spelling names one file.
        text = os.fspath(path)
        if isinstance(text, str) and text.startswith(base):
            text = base + text[len(base):].lower()
        return real(text, *args, **kwargs)

    monkeypatch.setattr(os, "stat", folded)
    typed = os.path.join(base, "Code", "Atlas-API")
    assert pagehandlers._how(typed, str(root)) == "root"
    assert pagehandlers._how(os.path.join(typed, "SRC"), str(root)) == "inside"
    assert pagehandlers._how(os.path.join(typed, "src", "not-yet"), str(root)) == "inside"
    assert pagehandlers._how(os.path.join(base, "Code", "Other"), str(root)) == "worktree"


def test_a_linked_worktree_outside_any_root_is_a_worktree(tmp_path, own_pool):
    main = tmp_path / "repos" / "main"
    (main / ".git" / "worktrees" / "wt").mkdir(parents=True)
    gitdir = main / ".git" / "worktrees" / "wt"
    (gitdir / "commondir").write_text("../..\n")
    tree = tmp_path / "scratch" / "wt"
    tree.mkdir(parents=True)
    (tree / ".git").write_text(f"gitdir: {gitdir}\n")
    _register(("main", main))
    body = at_path(tree)
    assert (body["project"], body["how"], body["has_git"]) == ("main", "worktree", True)


def test_a_tilde_path_is_taken_as_the_home(tmp_path, own_pool, monkeypatch):
    home = tmp_path / "home"
    (home / "code" / "finch").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    assert at_path("~/code/finch")["path"] == str(home / "code" / "finch")
    assert at_path("~/code/finch")["exists"] is True
    assert at_path("~")["path"] == str(home)
    assert at_path("~/")["path"] == str(home)


@pytest.mark.parametrize("typed", ["code/finch", "", ".", "~someone/code", "~someone"])
def test_a_relative_path_or_another_users_home_says_nothing(typed, own_pool):
    assert at_path(typed) == NOTHING


@pytest.mark.skipif(sys.platform == "win32", reason="HOME and the user database")
def test_a_tilde_path_with_no_home_says_nothing(monkeypatch, own_pool, tmp_path):
    monkeypatch.setenv("HOME", "")
    monkeypatch.setattr(paths, "_account_home", lambda: None)
    assert at_path("~/code") == NOTHING
    assert at_path(tmp_path)["path"] == str(tmp_path)


def test_a_dir_that_is_missing_empty_or_has_files(tmp_path, own_pool):
    empty = tmp_path / "empty"
    empty.mkdir()
    full = tmp_path / "full"
    full.mkdir()
    (full / "keep.txt").write_text("mine")
    hidden = tmp_path / "hidden"
    (hidden / ".git").mkdir(parents=True)
    a_file = tmp_path / "a-file"
    a_file.write_text("")
    assert (at_path(empty)["exists"], at_path(empty)["is_empty"]) == (True, True)
    assert (at_path(full)["exists"], at_path(full)["is_empty"]) == (True, False)
    # A name that starts with a dot is something in it too.
    assert at_path(hidden)["is_empty"] is False
    missing = at_path(tmp_path / "not-yet")
    assert (missing["exists"], missing["is_empty"]) == (False, None)
    assert (at_path(a_file)["exists"], at_path(a_file)["is_empty"]) == (False, None)
    # The read made nothing.
    assert not os.path.lexists(tmp_path / "not-yet") and os.listdir(empty) == []


def test_a_dir_whose_listing_doesnt_answer_reads_null_inside_the_bound(
        tmp_path, own_pool, monkeypatch):
    slow = tmp_path / "slow"
    slow.mkdir()
    let_go = threading.Event()
    asked: list[str] = []

    def listing(path):
        asked.append(path)
        let_go.wait(30)
        return True

    monkeypatch.setattr(pagestat, "_EMPTY_POOL", pagestat.Pool(ask=listing))
    try:
        start = time.monotonic()
        body = at_path(slow)
        assert time.monotonic() - start < 2
        assert (body["exists"], body["has_git"], body["is_empty"]) == (True, False, None)
        assert body["key"] == "slow"
        # The listing still out is not asked again.
        assert at_path(slow)["is_empty"] is None and asked == [str(slow)]
    finally:
        let_go.set()


def test_a_dir_that_cant_be_listed_reads_null(tmp_path, own_pool, monkeypatch):
    shut = tmp_path / "shut"
    shut.mkdir()

    def refused_listing(path):
        raise PermissionError(13, "Permission denied", path)

    monkeypatch.setattr(pagestat.os, "scandir", refused_listing)
    body = at_path(shut)
    assert (body["exists"], body["is_empty"]) == (True, None)


def test_a_dir_whose_stat_doesnt_answer_is_never_listed(tmp_path, monkeypatch):
    slow = tmp_path / "slow"
    slow.mkdir()
    let_go = threading.Event()
    listed: list[str] = []

    def stat(path):
        if path == str(slow):
            let_go.wait(30)
        return os.stat(path)

    monkeypatch.setattr(pagestat, "_POOL", pagestat.Pool(stat=stat))
    monkeypatch.setattr(pagestat, "_EMPTY_POOL",
                        pagestat.Pool(ask=lambda path: listed.append(path)))
    try:
        body = at_path(slow)
        assert (body["exists"], body["is_empty"]) == (None, None) and listed == []
    finally:
        let_go.set()


def test_the_listing_gets_what_the_two_stats_left_of_the_one_bound(tmp_path, monkeypatch):
    there = tmp_path / "there"
    there.mkdir()
    now = [100.0]
    spent_s = [0.1]
    monkeypatch.setattr(pagestat, "time", types.SimpleNamespace(monotonic=lambda: now[0]))
    pool = pagestat.Pool()

    class Stats:
        def look(self, paths):
            seen = pool.look(paths, timeout_s=PROC_WAIT_S)
            now[0] += spent_s[0]
            return seen

    given: list[float] = []

    class Listing:
        def look(self, paths, *, timeout_s):
            given.append(timeout_s)
            return dict.fromkeys(paths, True)

    monkeypatch.setattr(pagestat, "_POOL", Stats())
    monkeypatch.setattr(pagestat, "_EMPTY_POOL", Listing())
    assert pagestat.look_dir(str(there)) == (pagestat.DIR, pagestat.MISSING, True)
    assert given == [pytest.approx(pagestat.BOUND_S - 0.1, abs=1e-9)]
    # Stats that used up the whole bound leave the listing zero seconds, never negative.
    spent_s[0] = pagestat.BOUND_S + 0.05
    assert pagestat.look_dir(str(there)) == (pagestat.DIR, pagestat.MISSING, True)
    assert given[-1] == 0.0


def test_a_last_segment_that_fails_the_key_rules_gives_no_key(tmp_path, own_pool):
    for name in ("has space", "con", "ends."):
        body = at_path(tmp_path / name)
        assert body["key"] is None and body["taken"] is None, name


def test_a_taken_key_is_found_ignoring_case(tmp_path, own_pool):
    _register(("Finch", tmp_path / "elsewhere"))
    body = at_path(tmp_path / "finch")
    assert (body["key"], body["taken"], body["project"]) == ("finch", True, None)


def test_a_store_that_cant_be_read_answers_the_rest(tmp_path, own_pool, store_path):
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_bytes(b"not a database at all" * 100)
    (tmp_path / "x").mkdir()
    body = at_path(tmp_path / "x")
    assert body == {"path": str(tmp_path / "x"), "exists": True, "has_git": False,
                    "is_empty": True, "project": None, "how": None, "key": "x", "taken": None}


def test_a_path_stat_that_hangs_reads_null_inside_the_bound_and_is_not_asked_again(
        tmp_path, monkeypatch):
    slow = tmp_path / "slow"
    slow.mkdir()
    let_go = threading.Event()
    asked: list[str] = []

    def stat(path):
        asked.append(path)
        if path == str(slow):
            let_go.wait(30)
        return os.stat(path)

    monkeypatch.setattr(pagestat, "_POOL", pagestat.Pool(stat=stat))
    try:
        start = time.monotonic()
        body = at_path(slow)
        assert time.monotonic() - start < 2
        assert body["exists"] is None and body["has_git"] is False and body["key"] == "slow"
        assert at_path(slow)["exists"] is None
        assert asked.count(str(slow)) == 1
    finally:
        let_go.set()


def _read_a_typed_tree_on_a_hung_mount(tmp_path, monkeypatch) -> float:
    """Read a typed path under a mount whose every stat hangs 30 s, and assert what the
    read gives and that only the pool's two stats reached the mount. Gives the read's
    seconds."""
    root = tmp_path / "mount" / "proj"
    (root / "src").mkdir(parents=True)
    _register(("proj", root))
    hung = str(tmp_path / "mount")
    let_go = threading.Event()
    touched: list[str] = []

    def hanging(real):
        def stat(path, *args, **kwargs):
            text = os.fsdecode(os.fspath(path)) if not isinstance(path, int) else ""
            if text == hung or text.startswith(hung + os.sep):
                touched.append(text)
                let_go.wait(30)
            return real(path, *args, **kwargs)
        return stat

    monkeypatch.setattr(pagestat, "_POOL", pagestat.Pool(stat=hanging(os.stat)))
    try:
        # Every stat under the mount hangs from here, the pool's and any other's.
        monkeypatch.setattr(os, "stat", hanging(os.stat))
        monkeypatch.setattr(os, "lstat", hanging(os.lstat))
        start = time.monotonic()
        body = at_path(root / "src")
        took = time.monotonic() - start
        assert (body["exists"], body["project"], body["how"]) == (None, None, None)
        assert (body["key"], body["taken"]) == ("src", False)
        # Only the pool's two stats reached the mount; nothing else waited on it.
        assert sorted(touched) == sorted([str(root / "src"), str(root / "src" / ".git")])
    finally:
        let_go.set()
    return took


def test_a_typed_tree_whose_every_stat_hangs_is_never_looked_up(tmp_path, monkeypatch):
    took = _read_a_typed_tree_on_a_hung_mount(tmp_path, monkeypatch)
    # Far under the 30 s a stat on the mount waits.
    assert took < 10, took


@pytest.mark.timed
def test_a_typed_tree_whose_every_stat_hangs_is_never_looked_up_in_time(tmp_path,
                                                                       monkeypatch,
                                                                       timed_reading):
    """As above, with the read within 2 s."""
    took = _read_a_typed_tree_on_a_hung_mount(tmp_path, monkeypatch)
    timed_reading(took, 2, "s")
    assert took < 2 * timed_slack(), took


def test_the_path_read_writes_nothing(golden_copy, store_path, tmp_path, own_pool):
    before = store_path.read_bytes(), store_path.stat().st_mtime_ns
    at_path(tmp_path / "new-one")
    at_path(os.path.join(golden_copy, "alpha"))
    assert (store_path.read_bytes(), store_path.stat().st_mtime_ns) == before
    assert not (tmp_path / "new-one").exists()


# -- the remove check -------------------------------------------------------------------

def check_of(key: str) -> dict:
    return read("/api/remove-check", f"key={key}")


@pytest.fixture
def unchanged(golden_copy, store_path):
    """The store's bytes and mtime, checked unchanged when the test ends."""
    before = store_path.read_bytes(), store_path.stat().st_mtime_ns
    yield golden_copy
    assert (store_path.read_bytes(), store_path.stat().st_mtime_ns) == before


def test_nothing_holding_the_project_checks_clean(unchanged):
    assert check_of("GAMMA") == {"key": "gamma", "refusals": []}


def test_associated_agents_are_projects_own_refusal(unchanged):
    body = check_of("alpha")
    assert body["refusals"] == [{"module": "projects", "fix": None,
                                 "sentence": "project 'alpha' still has associated agents: "
                                             "helper scout"}]


def test_each_contributions_sentence_is_a_row_with_no_fix(site, unchanged):
    site.contribution("svc", holds("services run for it; `moxi services stop` frees it"))
    site.contribution("links", holds("two watches name it; `moxi links clear` frees it"))
    rows = check_of("alpha")["refusals"]
    assert rows[0]["module"] == "projects"
    assert sorted((r["module"], r["sentence"], r["fix"]) for r in rows[1:]) == [
        ("links", "two watches name it; `moxi links clear` frees it", None),
        ("svc", "services run for it; `moxi services stop` frees it", None)]


def test_a_broken_contribution_is_a_row_with_its_reason_and_fix_and_the_rest_still_ask(
        site, unchanged):
    site.contribution("gone", "raise ImportError('gone')\n")
    site.contribution("raises", "INTERFACE = 1\n\ndef refuse_remove(project):\n"
                                "    raise RuntimeError('boom')\n")
    site.contribution("svc", holds("services run for it"))
    rows = {r["module"]: r for r in check_of("gamma")["refusals"]}
    assert set(rows) == {"gone", "raises", "svc"}
    assert "won't load" in rows["gone"]["sentence"]
    assert "moxi uninstall gone" in rows["gone"]["fix"]
    assert "RuntimeError: boom" in rows["raises"]["sentence"]
    assert "moxi uninstall raises" in rows["raises"]["fix"]
    assert rows["svc"] == {"module": "svc", "sentence": "services run for it", "fix": None}


def test_no_such_key_is_422_as_the_project_read_answers(unchanged):
    said = refused(get("/api/remove-check", "key=nosuch"))
    assert said == refused(get("/api/project", "key=nosuch"))


def test_the_check_on_no_store_is_422_and_makes_no_file(store_path):
    refused(get("/api/remove-check", "key=any"))
    assert not store_path.exists()


def test_project_matches_its_key_ignoring_case(golden_copy):
    assert read("/api/project", "key=ALPHA")["project"] == api.get("alpha").as_dict()
    said = refused(get("/api/project", "key=nosuch"))
    assert "no project is named 'nosuch'" in said and "fix: " in said


def test_kinds_names_what_loaded_and_what_did_not(site):
    site.contribution("notes", 'INTERFACE = 2\nKINDS = {"topic": ("a notes topic", '
                               'lambda fields: None, "dir")}\n')
    site.contribution("broken", "INTERFACE = 9\n")
    body = read("/api/kinds")
    found = {k["name"]: k for k in body["found"]}
    assert found["topic"] == {"name": "topic", "doc": "a notes topic", "module": "notes",
                              "mint": "dir"}
    assert found["project"]["module"] == "projects" and found["project"]["mint"] == "git"
    assert [b["module"] for b in body["broken"]] == ["broken"]
    assert "INTERFACE" in body["broken"][0]["reason"]


def test_where_names_the_store_file_and_the_git_found(tmp_path, monkeypatch):
    (tmp_path / "bin").mkdir()
    git = console_script(tmp_path / "bin", "git")
    monkeypatch.setenv("PATH", str(git.parent))
    body = read("/api/where")
    found = body.pop("git")
    assert body == {"store": store.path(), "note": None}
    assert os.path.normcase(found) == os.path.normcase(str(git))
    empty = tmp_path / "nothing-here"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert read("/api/where")["git"] is None


def test_a_read_writes_nothing(golden_copy, store_path):
    before = store_path.read_bytes()
    for path, query in (("/api/projects", ""), ("/api/project", "key=alpha"),
                        ("/api/kinds", ""), ("/api/where", ""),
                        ("/api/remove-status", f"job={KEY}")):
        get(path, query)
    assert store_path.read_bytes() == before


# -- the error map --------------------------------------------------------------------------

def test_a_newer_store_is_refused_with_the_upgrade(golden_copy, store_path):
    _set_user_version(store_path, api._VERSION + 1)
    for answer in (get("/api/projects"), post("/api/agents-add",
                                              {"key": "gamma", "name": "scout"})):
        said = refused(answer)
        assert "newer than" in said and "fix: upgrade it with `moxi install projects`" in said


def test_a_refused_migration_is_shown_once(golden_copy, store_path, monkeypatch):
    _set_user_version(store_path, api._VERSION - 1)
    _refuse_loose(monkeypatch)
    said = refused(post("/api/agents-add", {"key": "gamma", "name": "scout"}))
    assert said.count("Nothing was changed") == 1
    assert "MOXI_CHECKOUT_STORE_UPGRADE=1" in said
    assert "moxi install projects" not in said
    assert "; fix:" not in said


def test_an_unreadable_store_is_refused(store_path):
    store_path.parent.mkdir(parents=True)
    store_path.write_bytes(b"this is not a database, not at all, " * 200)
    assert refused(get("/api/projects"))


def test_a_store_locked_past_the_wait_is_409(golden_copy, store_path, monkeypatch):
    monkeypatch.setattr(store, "TIMEOUT", 0.05)
    holder_conn = sqlite3.connect(store_path, isolation_level=None)
    try:
        holder_conn.execute("BEGIN IMMEDIATE")
        status, body = post("/api/agents-add", {"key": "gamma", "name": "scout"})
    finally:
        holder_conn.execute("ROLLBACK")
        holder_conn.close()
    assert status == 409 and "try again" in body["conflict"]


@pytest.mark.parametrize("body, words", [
    ({"key": "web"}, "needs a root"),                                    # exit 2
    ({"key": "bad key", "root": "/x"}, "not a valid project key"),       # exit 3
    ({"key": "web", "root": "/x", "kind": "nosuch"}, "kind 'nosuch' is unknown"),
])
def test_a_refused_add_is_422_with_its_reason_and_fix(body, words, store_path):
    said = refused(post("/api/add", body))
    assert words in said and "; fix: " in said
    assert not store_path.exists()


def test_a_contribution_that_wont_load_is_skipped_and_the_add_answer_warns(site,
                                                                          tmp_path):
    site.contribution("broken", "raise ImportError('gone')\n")
    root = str(tmp_path / "web")
    body = done("/api/add", {"key": "web", "root": root})
    assert body["project"] == api.get("web").as_dict()
    assert body["notes"] == [acts.root_note(root)]
    [warning] = body["warnings"]
    assert warning.startswith("skipped broken, which won't load")
    assert "defaults and checks were not applied" in warning
    assert "moxi uninstall broken" in warning


def test_an_add_of_an_unknown_kind_past_a_contribution_that_wont_load_is_refused(
        site, tmp_path, store_path):
    site.contribution("broken", "raise ImportError('gone')\n")
    said = refused(post("/api/add", {"key": "web", "root": str(tmp_path / "web"),
                                     "kind": "topic"}))
    assert "won't load" in said and "moxi uninstall broken" in said
    assert not store_path.exists()


def test_an_add_that_skips_nothing_answers_no_warnings(tmp_path):
    assert done("/api/add", {"key": "web", "root": str(tmp_path / "web")})["warnings"] == []


@pytest.mark.parametrize("root", ["relative/web", "~someone/web", "~someone"])
def test_a_root_that_is_relative_or_another_users_home_is_refused(root, tmp_path,
                                                                  monkeypatch, store_path):
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    def never(*args, **kwargs):
        raise AssertionError("the page made a path absolute")

    monkeypatch.setattr(rules, "absolutize", never)
    said = refused(post("/api/add", {"key": "web", "root": root, "create": True}))
    assert "is not an absolute path" in said
    assert not store_path.exists() and list(cwd.iterdir()) == []


@pytest.mark.parametrize("root", ["elsewhere", "~someone/elsewhere"])
def test_a_set_to_a_relative_root_is_refused(root, golden_copy):
    said = refused(post("/api/set", {"key": "gamma", "root": root}))
    assert "is not an absolute path" in said
    assert api.get("gamma").root == os.path.join(golden_copy, "gamma")


# -- ~ on add and set -------------------------------------------------------------------

@pytest.fixture
def home_dir(tmp_path, monkeypatch, terminal_record) -> str:
    """HOME set to a folder of the test's own, in this process and in the terminal's
    record alike, so the comparison passes."""
    home = tmp_path / "the-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    terminal_record()
    return str(home)


def test_an_add_expands_a_tilde_root_by_the_home(home_dir, store_path):
    body = done("/api/add", {"key": "finch", "root": "~/code/finch"})
    assert body["project"]["root"] == os.path.join(home_dir, "code", "finch")
    assert api.get("finch").root == os.path.join(home_dir, "code", "finch")
    assert done("/api/add", {"key": "home-itself", "root": "~"})["project"]["root"] == \
        home_dir


@posix_only
def test_an_add_with_create_makes_the_expanded_root(home_dir, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", fake_git(tmp_path / "bin", "exit 0"))
    done("/api/add", {"key": "made", "root": "~/made", "create": True, "kind": "project"})
    assert os.path.isdir(os.path.join(home_dir, "made"))


def test_a_notes_root_is_expanded_too(home_dir, site):
    site.module("notes")
    moxi.modules.reset()
    body = done("/api/add", {"key": "noted", "root": "~/code/noted",
                             "notes_root": "~/notes/noted"})
    assert body["project"]["notes_root"] == os.path.join(home_dir, "notes", "noted")


def test_a_set_expands_a_tilde_root(home_dir, golden_copy):
    body = done("/api/set", {"key": "gamma", "root": "~/moved"})
    assert body["project"]["root"] == os.path.join(home_dir, "moved")


@pytest.mark.skipif(sys.platform == "win32", reason="HOME and the user database")
def test_a_tilde_root_with_no_home_is_refused(monkeypatch, terminal_record, store_path):
    monkeypatch.setenv("HOME", "")
    monkeypatch.setattr(paths, "_account_home", lambda: None)
    terminal_record()
    said = refused(post("/api/add", {"key": "finch", "root": "~/code/finch"}))
    assert "is not an absolute path" in said
    assert not store_path.exists()


def test_a_tilde_root_is_refused_by_the_comparison_before_any_expansion(
        home_dir, terminal_record, monkeypatch, store_path):
    words = store_moved(terminal_record)

    def never(*args, **kwargs):
        raise AssertionError("expanded before the comparison passed")

    monkeypatch.setattr(pagehandlers, "expand_tilde", never)
    for route, sent in (("/api/add", {"key": "finch", "root": "~/code/finch"}),
                        ("/api/set", {"key": "gamma", "root": "~/moved"})):
        assert refused(post(route, sent)).startswith(words)
    assert not store_path.exists()


def test_a_home_that_differs_from_the_terminals_refuses_a_tilde_root(
        home_dir, terminal_record, store_path):
    other = os.path.join(home_dir, "other")
    terminal_record(terminal(HOME=other, USERPROFILE=other))
    said = refused(post("/api/add", {"key": "finch", "root": "~/code/finch"}))
    assert "the home folder" in said
    assert not store_path.exists()


# -- the projects folder -----------------------------------------------------------------

def projects_config():
    return paths.Layout("projects").config_file()


def write_projects_config(text: str) -> None:
    file = projects_config()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def test_new_dir_gives_no_parent_until_one_is_set(home_dir):
    assert read("/api/new-folder") == {"parent": None, "home": home_dir,
                                       "separator": os.sep}
    assert not projects_config().exists()


def test_new_dir_gives_the_setting_with_its_tilde_expanded(home_dir):
    write_projects_config('projects_dir = "~/projects"\n')
    assert read("/api/new-folder")["parent"] == os.path.join(home_dir, "projects")
    write_projects_config(f"projects_dir = {toml_string(os.path.join(home_dir, 'a', ''))}\n")
    assert read("/api/new-folder")["parent"] == os.path.join(home_dir, "a")


@pytest.mark.parametrize("text", ['projects_dir = "relative/projects"\n', "projects_dir = 3\n",
                                  "not toml at all [\n"])
def test_new_dir_gives_no_parent_while_the_config_cant_be_read(home_dir, text):
    write_projects_config(text)
    assert read("/api/new-folder") == {"parent": None, "home": home_dir,
                                       "separator": os.sep}


def test_the_projects_dir_sent_is_saved_and_given_back(home_dir, tmp_path, store_path):
    from moxi import config

    wanted = str(tmp_path / "work" / "projects")
    body = done("/api/projects-dir", {"path": wanted})
    assert body == {"parent": wanted, "home": home_dir, "separator": os.sep}
    assert read("/api/new-folder") == body
    assert settings.projects_dir() == wanted
    assert [(r["key"], r["op"], r["by"]) for r in config.history("projects")] == [
        ("projects_dir", "set", "ui")]
    # The save looks at no folder and makes none, and adds no project.
    assert not os.path.lexists(tmp_path / "work") and not store_path.exists()


def test_a_tilde_in_the_projects_dir_sent_is_this_servers_home(home_dir):
    assert done("/api/projects-dir", {"path": "~/projects"})["parent"] == os.path.join(
        home_dir, "projects")
    assert settings.projects_dir() == os.path.join(home_dir, "projects")
    assert done("/api/projects-dir", {"path": "~"})["parent"] == home_dir


def test_the_projects_dir_sent_is_made_normal(home_dir, tmp_path):
    typed = os.path.join(str(tmp_path), "a", "..", "projects", "")
    assert done("/api/projects-dir", {"path": typed})["parent"] == str(tmp_path / "projects")


@pytest.mark.parametrize("typed", ["projects", os.path.join("code", "projects"), ".", "",
                                   "~someone/projects", "~someone"])
def test_a_relative_projects_dir_is_refused_and_nothing_is_written(home_dir, typed):
    said = refused(post("/api/projects-dir", {"path": typed}))
    assert said == (f"projects_dir cannot be the path {typed!r}; fix: give an absolute "
                    "path, or one starting with ~/")
    assert not projects_config().exists()
    assert read("/api/new-folder")["parent"] is None


@pytest.mark.skipif(sys.platform == "win32", reason="HOME and the user database")
def test_a_tilde_projects_dir_with_no_home_is_refused(monkeypatch, terminal_record):
    monkeypatch.setenv("HOME", "")
    monkeypatch.setattr(paths, "_account_home", lambda: None)
    terminal_record()
    assert "projects_dir cannot be the path '~/projects'" in refused(
        post("/api/projects-dir", {"path": "~/projects"}))


def test_what_the_config_refuses_is_said_in_its_words_and_the_file_stays(home_dir, tmp_path):
    write_projects_config("[chat]\nread = 3\n")
    said = refused(post("/api/projects-dir", {"path": str(tmp_path / "projects")}))
    assert f"{projects_config()}: key 'chat.read': " in said and "fix: " in said
    assert projects_config().read_text() == "[chat]\nread = 3\n"


@pytest.mark.parametrize("differs", ["store", "no-record", "home", "config"])
def test_the_projects_dir_is_refused_by_the_comparison_before_anything_else(
        home_dir, terminal_record, monkeypatch, tmp_path, differs):
    if differs == "config":
        terminal_record(terminal(MOXI_PROJECTS_CONFIG_HOME=ELSEWHERE))
        words = (f"projects' config folder here is {projects_config().parent}, but the "
                 f"last run in a terminal used {os.path.join(ELSEWHERE, 'projects')}")
    else:
        words = {"store": store_moved, "no-record": no_record,
                 "home": home_moved}[differs](terminal_record)

    def never(*args, **kwargs):
        raise AssertionError("reached before the comparison passed")

    monkeypatch.setattr(pagehandlers, "expand_tilde", never)
    monkeypatch.setattr(moxi.config, "set_value", never)
    for typed in ("~/projects", str(tmp_path / "projects"), "relative"):
        said = refused(post("/api/projects-dir", {"path": typed}))
        assert words in said, said
    assert not projects_config().exists()
    # The read goes on.
    assert read("/api/new-folder")["parent"] is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths")
@pytest.mark.parametrize("typed, saved", [
    ("D:\\projects", "D:\\projects"),
    ("d:/code/projects/", "d:\\code\\projects"),
    ("D:\\", "D:\\"),
    ("\\\\server\\share\\projects", "\\\\server\\share\\projects"),
    ("\\\\server\\share\\", "\\\\server\\share\\"),
    ("~\\projects", None),
    ("~/projects", None),
])
def test_a_windows_projects_dir_is_saved_as_windows_writes_it(home_dir, typed, saved):
    wanted = saved if saved is not None else os.path.join(home_dir, "projects")
    body = done("/api/projects-dir", {"path": typed})
    assert body == {"parent": wanted, "home": home_dir, "separator": "\\"}
    assert read("/api/new-folder")["parent"] == wanted
    assert settings.projects_dir() == wanted


@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths")
@pytest.mark.parametrize("typed", ["D:", "D:projects", "projects\\web", "~someone\\projects"])
def test_a_windows_path_that_is_not_whole_is_refused(home_dir, typed):
    assert f"projects_dir cannot be the path {typed!r}" in refused(
        post("/api/projects-dir", {"path": typed}))
    assert not projects_config().exists()


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
@pytest.mark.parametrize("named", [True, False], ids=["a-git-name", "no-git-name"])
def test_a_create_from_the_page_leaves_one_empty_commit_or_says_why_not(
        tmp_path, monkeypatch, named):
    config = tmp_path / "own.gitconfig"
    config.write_text("[user]\n\tname = Jane Doe\n\temail = jane@example.com\n"
                      if named else "")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
                 "GIT_COMMITTER_EMAIL", "EMAIL"):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "code" / "robotics"
    body = done("/api/add", {"key": "robotics", "root": str(root), "create": True})
    counted = subprocess.run(["git", "-C", str(root), "rev-list", "--count", "--all"],
                             capture_output=True, text=True, check=False, timeout=60)
    assert body["project"]["root"] == str(root)
    assert body["notes"] == [f"made {tmp_path / 'code'} and ran git init in {root}"]
    if named:
        assert body["warnings"] == [] and counted.stdout.strip() == "1"
    else:
        assert counted.stdout.strip() == "0"
        assert body["warnings"] == [
            f"No first commit was made in {root}, because Git doesn't know your name and "
            "email. Set them with `git config --global user.name` and `git config --global "
            f"user.email`, then run `git -C {acts._quote(str(root))} commit --allow-empty "
            '-m "First commit"`.']


# -- add ------------------------------------------------------------------------------------

def test_add_writes_the_row_and_notes_a_root_that_isnt_there_yet(tmp_path):
    root = str(tmp_path / "web")
    body = done("/api/add", {"key": "web", "root": root, "lead": "lead-a"})
    assert body["project"] == api.get("web").as_dict()
    assert body["project"]["lead"] == "lead-a"
    assert body["notes"] == [acts.root_note(root)]
    assert not os.path.exists(root)


def test_add_of_a_taken_key_is_refused(golden_copy, tmp_path):
    said = refused(post("/api/add", {"key": "GAMMA", "root": str(tmp_path / "x")}))
    assert "gamma" in said


@posix_only
def test_add_with_create_makes_the_root_and_runs_git_init(tmp_path, monkeypatch):
    log = tmp_path / "git.log"
    monkeypatch.setenv("PATH", fake_git(tmp_path / "bin", f'echo "$@" >> "{log}"\n'
                                                          'mkdir -p "$2/.git"\nexit 0'))
    root = tmp_path / "a" / "web"
    body = done("/api/add", {"key": "web", "root": str(root), "create": True})
    assert (root / ".git").is_dir()
    assert log.read_text().splitlines()[0] == f"init {root}"
    assert body["project"]["root"] == str(root)
    assert body["notes"] == [f"made {tmp_path / 'a'} and ran git init in {root}"]
    assert body["warnings"] == []


def test_the_page_gives_git_init_20_seconds_and_the_verb_keeps_30(tmp_path, monkeypatch):
    assert pagehandlers.GIT_TIMEOUT == 20
    assert inspect.signature(acts.add).parameters["git_timeout"].default == 30
    seen = {}
    real = acts.add

    def spy(*args, **named):
        seen.update(named)
        return real(*args, **named)

    monkeypatch.setattr(acts, "add", spy)
    done("/api/add", {"key": "web", "root": str(tmp_path / "web")})
    assert seen["git_timeout"] == 20 and seen["create"] is False


@posix_only
def test_a_hanging_git_answers_inside_the_bound_with_what_is_left(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", fake_git(tmp_path / "bin", "sleep 30"))
    monkeypatch.setattr(pagehandlers, "GIT_TIMEOUT", 0.3)
    root = tmp_path / "slow"
    started = time.monotonic()
    said = refused(post("/api/add", {"key": "slow", "root": str(root), "create": True}))
    # Well under the 30 s a hung git would run: the bound fired, and the answer came.
    assert time.monotonic() - started < 15
    assert "ran past 0.3 s" in said and f"{root} is left as made" in said
    assert f"git init {root}" in said and f"moxi projects add slow --root {root}" in said
    with pytest.raises(api.NotFound):
        api.get("slow")


def test_create_with_no_git_names_the_lasting_fix(tmp_path, monkeypatch, store_path):
    empty = tmp_path / "nothing-here"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    root = tmp_path / "web"
    said = refused(post("/api/add", {"key": "web", "root": str(root), "create": True}))
    assert "git is not on PATH" in said and "install git" in said
    assert "set PATH in the service manager's environment" in said
    assert "`moxi ui stop`" in said
    assert f"`moxi projects add web --root {root} --create` in a terminal" in said
    assert not root.exists() and not store_path.exists()


@posix_only
def test_the_lasting_fix_for_no_git_carries_the_lead_and_notes_root(site, tmp_path,
                                                                    monkeypatch, store_path):
    site.module("notes")
    empty = tmp_path / "nothing-here"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    root = tmp_path / "web site"
    notes = tmp_path / "web notes"
    said = refused(post("/api/add", {"key": "web", "root": str(root), "kind": "agent",
                                     "lead": "o'neil", "notes_root": str(notes),
                                     "create": True}))
    command = (f"moxi projects add web --root '{root}' --kind agent "
               f"--lead 'o'\"'\"'neil' --notes-root '{notes}' --create")
    assert f"`{command}` in a terminal" in said
    assert not root.exists() and not store_path.exists()


def test_create_for_a_refuse_kind_is_refused_before_anything_is_made(site, tmp_path):
    site.contribution("remote", 'INTERFACE = 2\nKINDS = {"remote": ("made elsewhere", '
                                'lambda fields: None, "refuse")}\n')
    root = tmp_path / "web"
    said = refused(post("/api/add", {"key": "web", "root": str(root), "kind": "remote",
                                     "create": True}))
    assert "can't be made with --create" in said and not root.exists()


# -- set and the agents ---------------------------------------------------------------------

def test_set_changes_the_named_fields_and_notes_a_new_root(golden_copy, tmp_path):
    root = str(tmp_path / "moved")
    body = done("/api/set", {"key": "gamma", "root": root, "kind": "agent"})
    assert body["project"] == api.get("gamma").as_dict()
    assert (body["project"]["root"], body["project"]["kind"]) == (root, "agent")
    assert body["notes"] == [acts.root_note(root)]


def test_set_sets_and_clears_the_lead(golden_copy):
    assert done("/api/set", {"key": "Beta", "lead": "lead-b"})["project"]["lead"] == "lead-b"
    body = done("/api/set", {"key": "beta", "no_lead": True})
    assert body["project"]["lead"] is None and body["notes"] == []


def test_set_refuses_a_lead_named_and_cleared_and_nothing_named(golden_copy):
    assert "not both" in refused(post("/api/set", {"key": "gamma", "lead": "x",
                                                   "no_lead": True}))
    assert "nothing to change" in refused(post("/api/set", {"key": "gamma"}))
    assert "nothing to change" in refused(post("/api/set", {"key": "gamma",
                                                            "no_lead": False}))


def test_set_of_a_notes_root_without_notes_is_refused(golden_copy, tmp_path):
    said = refused(post("/api/set", {"key": "gamma", "notes_root": str(tmp_path)}))
    assert "moxi install notes" in said


def test_agents_add_and_remove(golden_copy):
    body = done("/api/agents-add", {"key": "gamma", "name": "scout"})
    assert body["project"]["associated"] == ["scout"]
    body = done("/api/agents-remove", {"key": "gamma", "name": "scout"})
    assert body["project"] == api.get("gamma").as_dict()
    assert body["project"]["associated"] == []
    assert refused(post("/api/agents-remove", {"key": "gamma", "name": "scout"}))


# -- remove ---------------------------------------------------------------------------------

def status_of(job: str = JOB, app=None) -> dict:
    status, body = get("/api/remove-status", f"job={job}", app=app)
    assert status == 200, body
    return body


def removing(key: str, job: str = JOB, app=None) -> dict:
    """A remove of `key` pressed under `job`, answered 200; its outcome."""
    status, body = post("/api/remove", {"key": key, "job": job}, app=app)
    assert status == 200, body
    assert body == status_of(job)
    return body


def test_a_remove_answers_its_outcome_at_once(golden_copy):
    body = removing("GAMMA")
    with pytest.raises(api.NotFound):
        api.get("gamma")
    assert body == {"job": JOB, "project": "gamma", "created": body["created"],
                    "state": "removed", "key": "gamma", "reason": None, "fix": None,
                    "sentences": [], "exit_code": None, "warnings": []}


def test_a_project_with_agents_is_refused_and_the_refusal_kept(golden_copy):
    body = removing("alpha")
    assert body["state"] == "refused" and body["exit_code"] == 3
    assert "helper scout" in body["sentences"][0] and "agents remove alpha" in body["fix"]
    assert api.get("alpha")


def test_every_contribution_sentence_comes_in_the_answer(site, golden_copy):
    site.contribution("svc", holds("services run for it; `moxi services stop` frees it"))
    site.contribution("links", holds("two watches name it; `moxi links clear` frees it"))
    assert sorted(removing("gamma")["sentences"]) == [
        "links: two watches name it; `moxi links clear` frees it",
        "svc: services run for it; `moxi services stop` frees it"]
    assert api.get("gamma")


def test_a_contribution_that_wont_load_is_a_kept_refusal(site, golden_copy):
    site.contribution("broken", "raise ImportError('gone')\n")
    body = removing("gamma")
    assert body["state"] == "refused" and body["exit_code"] == 1
    assert "won't load" in body["sentences"][0] and "moxi uninstall broken" in body["fix"]
    assert api.get("gamma")


def test_an_unknown_key_in_a_store_that_exists_is_a_kept_refusal(golden_copy):
    body = removing("nosuch")
    assert body["state"] == "refused" and "no project is named 'nosuch'" in body["reason"]


def test_no_store_file_is_answered_at_once_and_makes_no_file(store_path):
    said = refused(post("/api/remove", {"key": "nosuch", "job": JOB}))
    assert "no project is named 'nosuch'" in said
    assert not store_path.exists() and not store_path.parent.exists()
    assert "no remove request" in refused(get("/api/remove-status", f"job={JOB}"))


def test_a_newer_store_is_answered_at_once_and_left_as_it_was(golden_copy, store_path):
    _set_user_version(store_path, api._VERSION + 1)
    before = store_path.read_bytes()
    assert "newer than" in refused(post("/api/remove", {"key": "gamma", "job": JOB}))
    assert store_path.read_bytes() == before


def test_an_unreadable_store_is_answered_at_once_and_left_as_it_was(store_path):
    store_path.parent.mkdir(parents=True)
    store_path.write_bytes(b"this is not a database, not at all, " * 200)
    before = store_path.read_bytes()
    assert refused(post("/api/remove", {"key": "gamma", "job": JOB}))
    assert store_path.read_bytes() == before


def test_a_store_locked_past_the_wait_is_409_and_keeps_nothing(golden_copy, store_path,
                                                               monkeypatch):
    monkeypatch.setattr(store, "TIMEOUT", 0.05)
    holder_conn = sqlite3.connect(store_path, isolation_level=None)
    try:
        holder_conn.execute("BEGIN IMMEDIATE")
        removed = post("/api/remove", {"key": "gamma", "job": JOB})
        # A refusal about the project whose own write is locked out is the lock's answer.
        held = post("/api/remove", {"key": "alpha", "job": OTHER_JOB})
    finally:
        holder_conn.execute("ROLLBACK")
        holder_conn.close()
    assert removed[0] == 409 and held[0] == 409
    assert api.get("gamma") and _status_rows(store_path) == []


def test_two_presses_sent_at_once_under_one_job_both_answer_the_first_outcome(
        golden_copy, store_path, monkeypatch):
    both_in = threading.Barrier(2, timeout=30)
    real = acts.remove

    def together(key, **named):
        both_in.wait()
        return real(key, **named)

    monkeypatch.setattr(acts, "remove", together)

    async def at_once():
        app = served()
        return await asyncio.gather(*(
            _send(app, "POST", "/api/remove", body={"key": "gamma", "job": JOB})
            for _ in range(2)))

    first, second = asyncio.run(at_once())
    assert first[0] == second[0] == 200, (first, second)
    assert first[1] == second[1] and first[1]["state"] == "removed"
    assert _status_rows(store_path) == [JOB]
    with pytest.raises(api.NotFound):
        api.get("gamma")


def test_a_job_sent_with_another_project_is_422(golden_copy):
    app = served()
    removing("gamma", app=app)
    assert refused(post("/api/remove", {"key": "Beta", "job": JOB}, app=app)) == \
        pagehandlers.KEY_REUSED
    assert refused(post("/api/remove", {"key": "Beta", "job": JOB})) == \
        pagehandlers.KEY_REUSED
    assert api.get("Beta")


def test_a_repeat_of_a_job_answers_the_kept_row_and_acts_no_more(golden_copy, tmp_path):
    first = removing("gamma")
    # gamma is back: a second run of the act would remove it again.
    acts.add("gamma", root=str(tmp_path / "gamma"))
    assert removing("GAMMA") == first
    assert api.get("gamma")
    # A refused one, too.
    refusal = removing("alpha", OTHER_JOB)
    acts.remove_agent("alpha", "helper")
    acts.remove_agent("alpha", "scout")
    assert removing("alpha", OTHER_JOB) == refusal
    assert api.get("alpha")


def test_a_repeat_past_a_day_is_a_new_act(golden_copy, monkeypatch):
    old = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                        time.gmtime(time.time() - store.STATUS_KEPT - 60))
    with monkeypatch.context() as patched:
        patched.setattr(store, "now", lambda: old)
        post("/api/remove", {"key": "gamma", "job": JOB})
    # The day's row is ignored, so the act runs again and finds no gamma.
    body = removing("gamma")
    assert body["state"] == "refused" and "no project is named 'gamma'" in body["reason"]


def test_a_remove_without_its_job_is_refused_before_the_handler(golden_copy):
    status, _ = post("/api/remove", {"key": "gamma"})
    assert status == 400
    assert api.get("gamma")


@pytest.mark.parametrize("job", ["K" * 43, JOB.upper(), JOB[:-1], JOB + "0", ""])
def test_a_job_that_is_not_32_hex_characters_is_refused(job, golden_copy, store_path):
    said = refused(post("/api/remove", {"key": "gamma", "job": job}))
    assert "32 hexadecimal characters" in said
    assert api.get("gamma") and _status_rows(store_path) == []


def test_the_remove_is_an_ordinary_act_with_no_confirm_or_status_link():
    routes = {r["path"]: r for r in LB.export(page.PAGE)["routes"]}
    assert not routes["/api/remove"].get("confirmed")
    assert not routes["/api/remove"].get("status")


@pytest.mark.parametrize("outcome", [{"key": "gamma"}, {"state": "removed"}, {}])
def test_a_kept_outcome_without_its_state_or_key_is_unreadable(outcome, golden_copy,
                                                               store_path):
    removing("gamma")
    conn = sqlite3.connect(store_path)
    try:
        conn.execute("UPDATE remove_status SET outcome = ? WHERE key = ?",
                     (json.dumps(outcome), JOB))
        conn.commit()
    finally:
        conn.close()
    for answer in (get("/api/remove-status", f"job={JOB}"),
                   post("/api/remove", {"key": "gamma", "job": JOB})):
        said = refused(answer)
        assert f"the projects store {store_path} can't be read" in said
        assert "fix: move the file aside" in said


def test_a_status_read_of_a_version_1_store_answers_no_such_request(v1_copy, store_path):
    before = store_path.read_bytes()
    assert "no remove request" in refused(get("/api/remove-status", f"job={JOB}"))
    assert store_path.read_bytes() == before


def test_the_store_the_page_acts_on_is_the_verbs(golden_copy):
    assert read("/api/where")["store"] == api._store_path()
    assert shutil.which("git") == read("/api/where")["git"]


# -- the packages a project's agents are told about -----------------------------------------

LEFT_OUT_KEY = "packages.left_out_by_project"


def left_out() -> dict[str, tuple[str, ...]]:
    from moxi_projects import settings

    return settings.read_packages_left_out()


def write_left_out_by_hand(text: str) -> None:
    path = paths.Layout("projects").config_dir() / "config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def config_history() -> list[dict]:
    from moxi import config

    return [row for row in config.history("projects") if row["key"] == LEFT_OUT_KEY]


def a_package(site, name: str, *, summary: str, short: str | None = None) -> None:
    """A fake Moxi module `name` whose announcement says `summary` and, when given,
    `short`."""
    package = f"moxi_{name}"
    site.write(f"{package}/__init__.py", "")
    site.write(f"{package}/module.py", f"SUMMARY = {summary!r}\n"
               + (f"SHORT_SUMMARY = {short!r}\n" if short is not None else ""))
    site.distribution(f"moxi-{name}", {"moxi.modules": {name: f"{package}.module"}})


def a_start_plan(monkeypatch, entries=(), skipped=(), *, broken: bool = False):
    """turns as installed, its start plan naming `entries`, `(name, kind)` each, and
    `skipped`, `(name, why)` each; `broken` makes the plan raise."""
    from types import SimpleNamespace

    asked: list[str] = []

    def start_plan(harness, env=None, **kwargs):
        asked.append(harness)
        if broken:
            raise RuntimeError("the start list can't be read")
        return SimpleNamespace(
            entries=tuple(SimpleNamespace(name=name, kind=kind) for name, kind in entries),
            skipped=tuple(skipped))

    turns = SimpleNamespace(state=modules.PRESENT, ok=True, reason=None,
                            api=SimpleNamespace(start_plan=start_plan))
    load, available = modules.load, modules.available
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        turns if name == "turns" else load(name, **kw)))
    monkeypatch.setattr(modules, "available", lambda name: (
        True if name == "turns" else available(name)))
    return asked


def test_without_turns_there_is_no_list(monkeypatch):
    available = modules.available
    monkeypatch.setattr(modules, "available", lambda name: (
        False if name == "turns" else available(name)))
    assert read("/api/packages") == {"packages": [], "changeable": False,
                                     "note": pagehandlers.NO_MARK, "left_out": []}


def test_a_turns_that_wont_load_gives_no_list(monkeypatch):
    from types import SimpleNamespace

    load, available = modules.load, modules.available
    monkeypatch.setattr(modules, "available", lambda name: (
        True if name == "turns" else available(name)))
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, state="broken", api=None, reason="it won't import")
        if name == "turns" else load(name, **kw)))
    assert read("/api/packages")["packages"] == []


def test_the_list_is_the_packages_turns_says_have_a_text_at_a_start(site, monkeypatch):
    a_package(site, "recall", summary="Search past sessions: an index of every transcript.")
    a_package(site, "boxes", summary="A record of your machines.", short="your machines")
    a_package(site, "jots", summary="Notes kept beside each project.")
    a_package(site, "launcher", summary="Starts agents.")
    asked = a_start_plan(monkeypatch, entries=[
        ("jots", "listener"), ("/home/you/start.md", "file"), ("launcher", "listener"),
        ("!/home/you/bin/say", "run"), ("recall", "listener")],
        skipped=[("boxes", pagehandlers.OFF_ORDER), ("comms", "not installed"),
                 ("secrets", "registers no start row"),
                 ("jots", "listed twice; the first counts")])
    body = read("/api/packages")
    assert asked == [pagehandlers.PLAN_HARNESS]
    assert body["packages"] == [
        {"name": "boxes", "short_summary": "your machines",
         "summary": "A record of your machines.", "ticked": True},
        {"name": "jots", "short_summary": "", "summary": "Notes kept beside each project.",
         "ticked": True},
        {"name": "recall", "short_summary": "",
         "summary": "Search past sessions: an index of every transcript.", "ticked": True}]


def test_a_plan_that_cant_be_read_lists_nothing(monkeypatch):
    a_start_plan(monkeypatch, broken=True)
    assert read("/api/packages")["packages"] == []


def test_a_package_a_projects_list_leaves_out_is_not_ticked_in_any_case_of_the_key(
        site, monkeypatch):
    a_package(site, "recall", summary="Search past sessions.")
    a_package(site, "boxes", summary="A record of your machines.")
    a_start_plan(monkeypatch, entries=[("recall", "listener"), ("boxes", "listener")])
    write_left_out_by_hand('[packages.left_out_by_project]\nRobotics = ["boxes", "audio"]\n')

    def ticked(query: str) -> dict[str, bool]:
        return {row["name"]: row["ticked"] for row in read("/api/packages", query)["packages"]}

    for key in ("robotics", "ROBOTICS", "Robotics"):
        assert ticked(f"key={key}") == {"boxes": False, "recall": True}
    assert ticked("key=other") == {"boxes": True, "recall": True}
    assert ticked("") == {"boxes": True, "recall": True}


def test_the_list_gives_back_every_name_the_projects_entry_holds_shown_or_not(site, monkeypatch):
    a_package(site, "boxes", summary="A record of your machines.")
    a_start_plan(monkeypatch, entries=[("boxes", "listener")])
    write_left_out_by_hand('[packages.left_out_by_project]\nRobotics = ["audio", "boxes", "launcher"]\n')
    body = read("/api/packages", "key=robotics")
    assert [row["name"] for row in body["packages"]] == ["boxes"]
    assert body["left_out"] == ["audio", "boxes", "launcher"]
    assert read("/api/packages", "key=other")["left_out"] == []
    assert read("/api/packages")["left_out"] == []


def test_the_list_says_whether_this_page_may_change_it():
    assert read("/api/packages", marked=True) == {"packages": [], "changeable": True,
                                                  "note": None, "left_out": []}
    unmarked = read("/api/packages")
    assert unmarked["changeable"] is False
    assert "isn't the operator's own terminal" in unmarked["note"]
    assert "moxi ui open" in unmarked["note"]


def test_a_list_whose_config_cant_be_read_is_a_422_naming_the_fix():
    write_left_out_by_hand('[packages.left_out_by_project]\nrobotics = "machines"\n')
    said = refused(get("/api/packages", "key=robotics"))
    assert "can't be read" in said and "fix:" in said
    assert read("/api/packages")["packages"] == []


def test_a_page_with_the_mark_changes_a_projects_list(golden_copy):
    body = {"key": "GAMMA", "left_out": ["machines", "memory", "machines"]}
    status, answer = post("/api/packages-set", body, marked=True)
    assert (status, answer) == (200, {"key": "gamma", "left_out": ["machines", "memory"]})
    assert left_out() == {"gamma": ("machines", "memory")}
    assert api.packages_left_out("Gamma") == ("machines", "memory")
    assert [row["by"] for row in config_history()] == [pagehandlers.PAGE_BY]
    status, answer = post("/api/packages-set", {"key": "gamma", "left_out": []}, marked=True)
    assert (status, answer) == (200, {"key": "gamma", "left_out": []})
    assert left_out() == {}


def test_a_change_keeps_every_other_projects_list(golden_copy):
    write_left_out_by_hand('[packages.left_out_by_project]\nBeta = ["notes"]\n')
    done_marked = post("/api/packages-set", {"key": "gamma", "left_out": ["machines"]},
                       marked=True)
    assert done_marked[0] == 200, done_marked
    assert left_out() == {"Beta": ("notes",), "gamma": ("machines",)}


def test_a_page_without_the_mark_is_refused_and_nothing_is_written(golden_copy):
    said = refused(post("/api/packages-set", {"key": "gamma", "left_out": ["machines"]}))
    assert said == pagehandlers.NO_MARK
    assert left_out() == {} and config_history() == []


def test_a_mark_that_is_not_exactly_the_shells_is_no_mark(golden_copy):
    async def forged():
        app = served()
        headers = [(b"host", b"127.0.0.1:%d" % PORT), (b"x-moxi-token", TOKEN.encode()),
                   (b"content-type", b"application/json"),
                   (b"x-moxi-person", b"1"), (b"x-moxi-person", b"1")]
        raw = json.dumps({"key": "gamma", "left_out": ["machines"]}).encode()
        headers.append((b"content-length", str(len(raw)).encode()))
        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
                 "http_version": "1.1", "server": ("127.0.0.1", PORT),
                 "client": ("127.0.0.1", 50000), "scheme": "http", "method": "POST",
                 "root_path": "", "path": "/api/packages-set",
                 "raw_path": b"/api/packages-set", "query_string": b"", "headers": headers,
                 "state": {}}
        sent = {"status": 0, "body": b""}
        told = [False]

        async def receive():
            if not told[0]:
                told[0] = True
                return {"type": "http.request", "body": raw, "more_body": False}
            await asyncio.sleep(3600)

        async def send(message):
            if message["type"] == "http.response.start":
                sent["status"] = message["status"]
            elif message["type"] == "http.response.body":
                sent["body"] += message.get("body", b"")

        await app(scope, receive, send)
        return sent["status"], json.loads(sent["body"])

    assert refused(asyncio.run(forged())) == pagehandlers.NO_MARK
    assert left_out() == {}


def test_a_ui_too_old_for_the_mark_counts_as_no_mark(golden_copy, monkeypatch):
    """The page itself runs on ui's interface 3; the mark is asked of interface 4, and a
    ui that doesn't offer it reads as no mark, for the write and for the list."""
    from types import SimpleNamespace

    load, asked = modules.load, []

    def older_ui(name, **kwargs):
        if name == "ui" and kwargs.get("interface") == pagehandlers.UI_MARK_INTERFACE:
            asked.append(kwargs["interface"])
            return SimpleNamespace(ok=False, state="broken", api=None,
                                   reason="ui offers interfaces 1, 2, 3")
        return load(name, **kwargs)

    monkeypatch.setattr(modules, "load", older_ui)
    said = refused(post("/api/packages-set", {"key": "gamma", "left_out": ["machines"]},
                        marked=True))
    assert said == pagehandlers.NO_MARK and asked == [4]
    assert left_out() == {}
    assert read("/api/packages", marked=True)["changeable"] is False
    # Every other route of the page goes on with interface 3.
    assert done("/api/set", {"key": "gamma", "lead": "lead-b"})["project"]["lead"] == "lead-b"


def test_a_mark_that_cant_be_read_counts_as_no_mark(golden_copy, monkeypatch):
    found = modules.load("ui", interface=pagehandlers.UI_MARK_INTERFACE)
    assert found.ok, found.reason

    def broken():
        raise RuntimeError("no request here")

    monkeypatch.setattr(found.api, "person", broken)
    said = refused(post("/api/packages-set", {"key": "gamma", "left_out": ["machines"]},
                        marked=True))
    assert said == pagehandlers.NO_MARK and left_out() == {}


def test_a_mark_that_is_not_true_counts_as_no_mark(golden_copy, monkeypatch):
    found = modules.load("ui", interface=pagehandlers.UI_MARK_INTERFACE)
    monkeypatch.setattr(found.api, "person", lambda: "yes")
    assert refused(post("/api/packages-set", {"key": "gamma", "left_out": []},
                        marked=True)) == pagehandlers.NO_MARK


def test_the_comparison_comes_before_the_mark(golden_copy, terminal_record):
    store_moved(terminal_record)
    body = {"key": "gamma", "left_out": ["machines"]}
    assert refused(post("/api/packages-set", body)) == pagecheck.line()
    assert refused(post("/api/packages-set", body, marked=True)) == pagecheck.line()
    assert left_out() == {}


def test_a_list_for_no_such_project_or_no_such_name_is_refused(golden_copy):
    said = refused(post("/api/packages-set", {"key": "nowhere", "left_out": ["machines"]},
                        marked=True))
    assert "no project is named 'nowhere'" in said
    said = refused(post("/api/packages-set", {"key": "gamma", "left_out": ["Not One"]},
                        marked=True))
    assert "which no package is named" in said and "fix:" in said
    assert left_out() == {}
    status, _ = post("/api/packages-set", {"key": "gamma"}, marked=True)
    assert status == 400


def test_a_config_file_that_keeps_changing_is_a_409(golden_copy, monkeypatch):
    from moxi import config

    def always_changed(module, changes, *, by, base=None):
        raise config.ConfigChanged("config.toml", None, "has changed since it was read",
                                   "read it again")

    monkeypatch.setattr(config, "set_many", always_changed)
    status, body = post("/api/packages-set", {"key": "gamma", "left_out": ["machines"]},
                        marked=True)
    assert status == 409, body


ON_REMOVED = '''
INTERFACE = 3
TOLD = []

def on_removed(project):
    TOLD.append((project.key, project.root))
    return {answer}
'''


def test_a_remove_clears_the_projects_list_and_tells_the_links(site, golden_copy):
    target = site.contribution("rounds", ON_REMOVED.format(answer="None"))
    write_left_out_by_hand('[packages.left_out_by_project]\nGamma = ["machines"]\nBeta = ["notes"]\n')
    body = removing("GAMMA")
    assert body["state"] == "removed" and body["warnings"] == []
    assert left_out() == {"Beta": ("notes",)}
    assert [row["by"] for row in config_history()] == [acts.REMOVE_BY]
    told = sys.modules[target].TOLD
    assert told == [("gamma", os.path.join(golden_copy, "gamma"))]
    # A new project of that name starts with every package told about.
    done("/api/add", {"key": "gamma", "root": os.path.join(golden_copy, "gamma")})
    assert api.packages_left_out("gamma") == ()


def test_a_remove_stands_when_the_list_cant_be_cleared_and_says_how(site, golden_copy):
    target = site.contribution("rounds", ON_REMOVED.format(answer="None"))
    write_left_out_by_hand('[packages.left_out_by_project]\ngamma = "machines"\n')
    status, body = post("/api/remove", {"key": "gamma", "job": JOB})
    assert status == 200 and body["state"] == "removed", body
    with pytest.raises(api.NotFound):
        api.get("gamma")
    warning, = body["warnings"]
    assert "its entry in projects' setting packages.left_out_by_project could not be cleared" in warning
    assert "fix: run `moxi config projects check" in warning
    # The links are told all the same, and the kept outcome carries no warning.
    assert sys.modules[target].TOLD == [("gamma", os.path.join(golden_copy, "gamma"))]
    assert status_of()["warnings"] == []
    assert post("/api/remove", {"key": "gamma", "job": JOB})[1]["warnings"] == []


def test_a_remove_stands_when_a_link_cant_let_go_and_says_so(site, golden_copy):
    site.contribution("rounds", ON_REMOVED.format(
        answer="'gamma stays on tracked_projects; run `moxi config set rounds "
               "tracked_projects --remove gamma`'"))
    site.contribution("svc", '''
INTERFACE = 3
def on_removed(project):
    raise RuntimeError("the list is locked")
''')
    write_left_out_by_hand('[packages.left_out_by_project]\ngamma = ["machines"]\n')
    status, body = post("/api/remove", {"key": "gamma", "job": JOB})
    assert status == 200 and body["state"] == "removed", body
    with pytest.raises(api.NotFound):
        api.get("gamma")
    assert left_out() == {}
    first, second = body["warnings"]
    assert first == ("gamma stays on tracked_projects; run `moxi config set rounds "
                     "tracked_projects --remove gamma`")
    assert second.startswith("svc could not be told that project 'gamma' was removed "
                             "(RuntimeError: the list is locked)")
    assert "moxi uninstall svc" in second


def test_a_refused_remove_clears_nothing_and_tells_no_link(site, golden_copy):
    target = site.contribution("rounds", ON_REMOVED.format(answer="None"))
    write_left_out_by_hand('[packages.left_out_by_project]\nalpha = ["machines"]\n')
    status, body = post("/api/remove", {"key": "alpha", "job": JOB})
    assert status == 200 and body["state"] == "refused" and body["warnings"] == []
    assert left_out() == {"alpha": ("machines",)}
    assert target not in sys.modules or sys.modules[target].TOLD == []


# --- the terminal comparison ----------------------------------------------------------------

#: Every write route, with a body it would otherwise act on in the golden store, and
#: whether it consults the contributions. The add with create names a root that doesn't
#: exist yet, so nothing being made is seen.
WRITES = (
    ("/api/add", lambda base: {"key": "new", "root": os.path.join(base, "new")}, True),
    ("/api/add", lambda base: {"key": "minted", "root": os.path.join(base, "minted"),
                               "create": True}, True),
    ("/api/set", lambda base: {"key": "gamma", "lead": "lead-b"}, True),
    ("/api/agents-add", lambda base: {"key": "gamma", "name": "helper"}, False),
    ("/api/agents-remove", lambda base: {"key": "alpha", "name": "helper"}, False),
    ("/api/remove", lambda base: {"key": "gamma"}, True),
)
WRITE_IDS = ["add", "add-create", "set", "agents-add", "agents-remove", "remove"]
#: A folder no test makes, under the file system's root.
ELSEWHERE = os.path.join(os.path.abspath(os.sep), "elsewhere")
#: The step ui's line names to restart the page on a changed environment.
UI_STEP = ("log out and back in" if sys.platform in ("darwin", "win32")
           else "moxi ui stop")


def terminal(**changes: str | None) -> dict[str, str]:
    """This process's environment with `changes` (None takes a name out): what a terminal
    that differs in those names would have recorded."""
    env = dict(os.environ)
    for name, value in changes.items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    return env


def store_moved(terminal_record) -> str:
    """A terminal whose projects store is elsewhere. Returns the line's first words."""
    terminal_record(terminal(MOXI_PROJECTS_DATA_HOME=ELSEWHERE))
    return (f"the projects store here is {store.path()}, but the last run in a terminal "
            f"used {os.path.join(ELSEWHERE, 'projects', 'projects.db')}")


def no_record(terminal_record) -> str:
    os.unlink(paths.terminal_record())
    return "Moxi has no record of the environment your terminal uses"


def home_moved(terminal_record) -> str:
    """A terminal whose home folder is elsewhere, the projects store pinned in both."""
    assert os.environ.get("MOXI_PROJECTS_HOME")
    terminal_record(terminal(HOME=ELSEWHERE, USERPROFILE=ELSEWHERE))
    return f"the home folder here is {paths.home()}, but the last run in a terminal used"


def submit(route: str, body: dict) -> tuple[int, dict | None]:
    return post(route, {**body, "job": JOB} if route == "/api/remove" else body)


@pytest.mark.parametrize("differs", [store_moved, no_record, home_moved],
                         ids=["store", "no-record", "home"])
@pytest.mark.parametrize("route, body, consults", WRITES, ids=WRITE_IDS)
def test_every_write_route_refuses_with_the_line_and_writes_nothing(
        golden_copy, store_path, terminal_record, route, body, consults, differs):
    words = differs(terminal_record)
    before = store_path.read_bytes()
    sent = body(golden_copy)
    said = refused(submit(route, sent))
    assert said.startswith(words), said
    assert said == pagecheck.line()
    assert store_path.read_bytes() == before
    if "root" in sent:
        assert not os.path.lexists(sent["root"])
    # A remove refused this way keeps no row, and its repeat is answered the same.
    assert acts.remove_status(JOB) is None
    assert refused(submit(route, sent)) == said


@pytest.fixture
def services_moved(site, monkeypatch, terminal_record) -> str:
    """A contribution from `services`, whose folders a terminal with another `MOXI_HOME`
    placed elsewhere, while the projects store is pinned in both. Returns the line's
    first words."""
    site.contribution("services", "INTERFACE = 2\nKINDS = {'svc': ('a service', "
                                  "lambda fields: None, 'dir')}\n")
    monkeypatch.delenv("MOXI_SERVICES_HOME", raising=False)
    monkeypatch.setenv("MOXI_HOME", os.path.join(str(paths.home()), "page-moxi"))
    assert os.environ.get("MOXI_PROJECTS_HOME")
    terminal_record(terminal(MOXI_HOME=ELSEWHERE))
    here = os.path.join(str(paths.home()), "page-moxi", "data", "services")
    return (f"services' data folder here is {here}, but the last run in a terminal used "
            f"{os.path.join(ELSEWHERE, 'data', 'services')}")


@pytest.mark.parametrize("route, body, consults", WRITES, ids=WRITE_IDS)
def test_a_contributions_dir_that_differs_refuses_the_routes_that_consult_it(
        golden_copy, store_path, services_moved, route, body, consults):
    sent = body(golden_copy)
    if not consults:
        status, answer = submit(route, sent)
        assert status == 200, answer
        return
    before = store_path.read_bytes()
    said = refused(submit(route, sent))
    assert services_moved in said, said
    assert "Set MOXI_HOME to " + ELSEWHERE in said
    assert store_path.read_bytes() == before


def test_the_line_names_the_variable_and_the_restart(golden_copy, terminal_record):
    store_moved(terminal_record)
    said = refused(post("/api/set", {"key": "gamma", "lead": "lead-b"}))
    assert f"Set MOXI_PROJECTS_DATA_HOME to {ELSEWHERE}" in said
    assert UI_STEP in said


def test_the_comparison_comes_before_a_removes_kept_row(golden_copy, terminal_record):
    removing("gamma")
    store_moved(terminal_record)
    # A repeat of the remove's job is refused now ...
    assert refused(post("/api/remove", {"key": "gamma", "job": JOB})) == pagecheck.line()
    # ... though the status read still gives the kept outcome.
    assert status_of()["state"] == "removed"


def test_a_write_goes_ahead_once_the_record_agrees_again(golden_copy, terminal_record):
    store_moved(terminal_record)
    refused(post("/api/set", {"key": "gamma", "lead": "lead-b"}))
    terminal_record()
    assert done("/api/set", {"key": "gamma", "lead": "lead-b"})["project"]["lead"] == "lead-b"


@pytest.mark.parametrize("differs", [store_moved, no_record], ids=["store", "no-record"])
def test_reads_go_on_and_where_carries_the_line_as_a_note(golden_copy, terminal_record,
                                                          differs):
    assert read("/api/where")["note"] is None
    words = differs(terminal_record)
    note = read("/api/where")["note"]
    assert note is not None and note.startswith(words)
    assert note == pagecheck.line()
    assert [p["key"] for p in read("/api/projects")["projects"]] == [
        "alpha", "Beta", "delta.web", "gamma"]
    assert read("/api/project", "key=gamma")["project"]["key"] == "gamma"


def test_where_notes_a_contributions_dir_that_differs(golden_copy, services_moved):
    assert services_moved in read("/api/where")["note"]


def test_the_page_server_never_records(golden_copy, terminal_record):
    record = paths.terminal_record()
    no_record(terminal_record)
    for path, query in (("/api/projects", ""), ("/api/where", ""), ("/api/kinds", "")):
        get(path, query)
    refused(post("/api/set", {"key": "gamma", "lead": "lead-b"}))
    assert not os.path.exists(record)


def test_the_verbs_record_nothing_themselves(tmp_path, capsys):
    record = paths.terminal_record()
    os.unlink(record)
    where = tmp_path / "termrow"
    assert cli.main(["add", "termrow", "--root", str(where)]) == 0
    assert cli.main(["set", "termrow", "--lead", "lead-a"]) == 0
    assert cli.main(["remove", "termrow"]) == 0
    assert not os.path.exists(record)
    found = modules.load("projects", interface=1)
    assert found.setup == "moxi_projects.store:setup"
    assert set(found.stores) == {"projects"} and not found.internal_env


def ui_found(**changes):
    """What loading ui gives, with `changes`."""
    found = modules.load("ui")
    assert found.ok, found.reason
    return found._replace(**changes)


@pytest.mark.parametrize("found, fix", [
    (lambda: ui_found(state=moxi.modules.BROKEN, interfaces=frozenset({1}),
                      reason="moxi-ui 0.1.0 offers interfaces {1}; the caller speaks 2"),
     "update moxi-ui to a release that offers interface 2"),
    (lambda: ui_found(state=moxi.modules.ABSENT, reason="moxi-ui is not installed"),
     "install it with moxi install ui"),
    (lambda: ui_found(state=moxi.modules.BROKEN,
                      reason="importing its API module moxi_ui.api failed: ImportError"),
     "repair or reinstall moxi-ui"),
], ids=["older", "absent", "broken"])
def test_without_ui_at_interface_2_every_write_refuses_with_the_reason(
        golden_copy, store_path, monkeypatch, found, fix):
    gives = found()
    real = moxi.modules.load
    monkeypatch.setattr(moxi.modules, "load",
                        lambda name, **kw: gives if name == "ui" else real(name, **kw))
    before = store_path.read_bytes()
    for route, body, _ in WRITES:
        said = refused(submit(route, body(golden_copy)))
        assert gives.reason in said and fix in said and "moxi ui stop" in said, said
    assert store_path.read_bytes() == before
    assert read("/api/where")["note"] == pagecheck.unchecked(gives)


def test_a_place_read_outside_the_core_set_refuses(golden_copy, store_path, monkeypatch):
    places = pagecheck.places

    def reads_too_much(env, modules=()):
        env.get("EDITOR")
        return places(env, modules)

    monkeypatch.setattr(pagecheck, "places", reads_too_much)
    before = store_path.read_bytes()
    said = refused(post("/api/set", {"key": "gamma", "lead": "lead-b"}))
    assert "EDITOR" in said and "refuses to write" in said
    assert store_path.read_bytes() == before


class Noting(Mapping):
    """A mapping that notes each name read and refuses to be listed, as ui's check hands
    a place resolver."""

    def __init__(self, data: dict[str, str]):
        self.data, self.read = data, []

    def __getitem__(self, name):
        self.read.append(name)
        return self.data[name]

    def __iter__(self):
        raise TypeError("a place resolver listed the environment")

    def __len__(self):
        raise TypeError("a place resolver measured the environment")


def test_the_places_follow_the_mapping_alone(tmp_path, monkeypatch):
    from moxi.terminal import in_set

    given = {"HOME": str(tmp_path / "h"), "USERPROFILE": str(tmp_path / "h"),
             "MOXI_HOME": str(tmp_path / "m"),
             "XDG_DATA_HOME": str(tmp_path / "xd"), "XDG_STATE_HOME": str(tmp_path / "xs"),
             "XDG_CONFIG_HOME": str(tmp_path / "xc")}
    poison = str(tmp_path / "poison")
    for name in ("HOME", "MOXI_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CONFIG_HOME",
                 "MOXI_PROJECTS_HOME", "MOXI_PROJECTS_DATA_HOME", "MOXI_NOTES_HOME",
                 "MOXI_NOTES_CONFIG_HOME", "USERPROFILE"):
        monkeypatch.setenv(name, poison)
    env = Noting(given)
    found = pagecheck.places(env, ["notes"])
    assert found == {
        "the projects store": str(tmp_path / "m" / "data" / "projects" / "projects.db"),
        "the home folder": str(tmp_path / "h"),
        "notes' data folder": str(tmp_path / "m" / "data" / "notes"),
        "notes' state folder": str(tmp_path / "m" / "state" / "notes"),
        "notes' config folder": str(tmp_path / "m" / "config" / "notes"),
    }
    assert not any(poison in path for path in found.values())
    assert all(in_set(name) for name in env.read)
    assert pagecheck.places(Noting(given), ["svc"])["svc's data folder"]


def test_the_page_states_its_group_and_order_among_the_pages():
    from moxi_projects import module

    page_decl = module.COMPONENTS["page"]
    assert (page_decl["group"], page_decl["order"]) == ("daily", 60)


# --- the questions an add or set puts -----------------------------------------------------

ASKS = """
INTERFACE = 3
KINDS = {"plain": ("a plain folder", lambda fields: None, "dir")}
SEEN = []
ANSWERS = []

def questions(fields):
    SEEN.append(dict(fields))
    return [
        {"key": "clean", "text": "Keep it clean?", "choices": ["yes", "no"],
         "suggested": "yes", "later": "fake clean enable " + fields["root"]},
        {"key": "push", "text": "Guard pushes?", "choices": ["yes", "no"],
         "suggested": "no", "preset": "yes", "later": "fake push enable"},
        {"key": "branches", "text": "Which branches?", "after": ["push", "yes"],
         "later": "fake push enable --branch NAME"},
    ]

def answer(project, key, value):
    ANSWERS.append((project.key, key, value))
    return None
"""


SET_ASKS = """
from moxi_projects import api

INTERFACE = 3
ASKS_ON_SET = True
SEEN = []

def questions(fields):
    SEEN.append(fields)
    if "changed" in fields and "lead" not in fields["changed"]:
        return []
    return [
        {"key": "setup", "text": "Set up the lead?", "suggested": "yes",
         "choices": ["yes", "no"], "later": "fake lead set"},
    ]

def answer(project, key, value):
    if api.get(project.key).lead != project.lead:
        raise RuntimeError("the lead was not committed")
    if value == "no":
        raise RuntimeError("setup failed")
    return f"set up {project.lead}"
"""


def test_questions_lists_what_an_add_at_the_path_would_put(site, tmp_path):
    site.contribution("fake", ASKS)
    body = read("/api/questions", f"path={tmp_path}")
    assert [q["key"] for q in body["questions"]] == ["clean", "push", "branches"]
    assert body["questions"][0] == {
        "module": "fake", "key": "clean", "text": "Keep it clean?", "choices": ["yes", "no"],
        "suggested": "yes", "preset": None, "after": None,
        "later": f"fake clean enable {tmp_path}"}
    assert body["questions"][2]["after"] == ["push", "yes"]
    link = sys.modules["fake_fake.projects_link"]
    assert link.SEEN[-1] == {"key": "", "root": str(tmp_path), "kind": "project",
                             "lead": None, "notes_root": None, "mint": None}
    read("/api/questions", f"path={tmp_path}&kind=plain&create=true")
    assert link.SEEN[-1]["kind"] == "plain" and link.SEEN[-1]["mint"] == "dir"


def test_questions_for_a_path_the_server_cant_take_are_none(site):
    site.contribution("fake", ASKS)
    assert read("/api/questions", "path=relative/web") == {"questions": []}


def test_question_reads_pass_the_typed_key_and_lead_and_only_opted_in_links_on_set(site, tmp_path):
    normal = site.contribution("fake", ASKS)
    opted = site.contribution("settings", SET_ASKS)
    query = {"path": str(tmp_path), "key": "web", "lead": "draft-"}
    preview = read("/api/questions", urlencode(query))
    assert {q["module"] for q in preview["questions"]} == {"settings", "fake"}
    assert sys.modules[normal].SEEN == [{
        "key": "web", "root": str(tmp_path), "kind": "project", "lead": "draft-",
        "notes_root": None, "mint": None,
    }]

    preview = read("/api/questions", urlencode({**query, "changed": "lead,root"}))
    assert [q["module"] for q in preview["questions"]] == ["settings"]
    assert len(sys.modules[normal].SEEN) == 1
    assert sys.modules[opted].SEEN[-1] == {
        **sys.modules[normal].SEEN[0], "changed": ["lead", "root"],
    }
    assert read("/api/questions", urlencode({**query, "changed": ""})) == {"questions": []}
    assert sys.modules[opted].SEEN[-1]["changed"] == []


def test_set_answers_only_opted_in_questions_and_keeps_the_row_on_failure(site, tmp_path):
    normal = site.contribution("fake", ASKS)
    opted = site.contribution("settings", SET_ASKS)
    store.write(lambda conn: store.insert(conn, key="web", root=str(tmp_path)))

    first = done("/api/set", {"key": "web", "lead": "first"})
    assert first["asked"] == [
        "settings asks: Set up the lead? (suggested: yes); to set it later: fake lead set",
    ]
    assert first["notes"] == first["warnings"] == []

    body = done("/api/set", {"key": "web", "lead": "second", "root": str(tmp_path),
                             "answers": ["settings.setup=yes", "fake.clean=yes"]})
    assert body["project"]["lead"] == "second"
    assert body["notes"] == ["settings: set up second"]
    assert body["asked"] == body["warnings"] == []
    assert sys.modules[opted].SEEN[-1]["changed"] == ["lead"]
    assert sys.modules[normal].SEEN == sys.modules[normal].ANSWERS == []

    unchanged = done("/api/set", {"key": "web", "lead": "second", "answers": ["settings.setup=no"]})
    assert sys.modules[opted].SEEN[-1]["changed"] == []
    assert unchanged["asked"] == unchanged["notes"] == unchanged["warnings"] == []

    failed = done("/api/set", {"key": "web", "lead": "third", "answers": ["settings.setup=no"]})
    assert failed["warnings"] == [
        "settings's answer to 'setup' failed (RuntimeError: setup failed), "
        "so the project is updated without it; to set it: fake lead set",
    ]
    assert failed["project"]["lead"] == api.get("web").lead == "third"


def test_an_answer_out_of_shape_is_refused_before_the_set(site, tmp_path):
    site.contribution("settings", SET_ASKS)
    store.write(lambda conn: store.insert(conn, key="web", root=str(tmp_path), lead="first"))
    said = refused(post("/api/set", {"key": "web", "lead": "second", "answers": ["setup=yes"]}))
    assert "is not module.key=value" in said
    assert api.get("web").lead == "first"


def test_publishing_questions_are_previewed_and_answered_at_add_only(site, tmp_path, monkeypatch):
    publishing = pytest.importorskip("moxi_publishing.projects_link")
    monkeypatch.setattr(publishing, "_settings", lambda: ("ask", "ask", []))
    site.distribution("moxi-publishing", {"moxi.projects": {
        "publishing": "moxi_publishing.projects_link",
    }})
    (tmp_path / ".git").mkdir()
    query = {"path": str(tmp_path), "key": "web", "lead": "first"}

    preview = read("/api/questions", urlencode(query))["questions"]
    assert [(q["module"], q["key"], q["suggested"], q["after"]) for q in preview] == [
        ("publishing", "clean_history", "yes", None),
        ("publishing", "push_approval", "no", None),
        ("publishing", "approval_branches", None, ["push_approval", "yes"]),
    ]
    answers = ["publishing.clean_history=no", "publishing.push_approval=no"]
    added = done("/api/add", {"key": "web", "root": str(tmp_path), "lead": "first",
                              "answers": answers})
    assert added["notes"] == ["publishing: clean history left off"]
    assert added["asked"] == added["warnings"] == []

    query.update(lead="next", changed="lead")
    assert read("/api/questions", urlencode(query)) == {"questions": []}
    written = done("/api/set", {"key": "web", "lead": "next", "answers": answers})
    assert written["notes"] == written["asked"] == written["warnings"] == []


def test_the_add_acts_on_the_answers_sent_and_names_those_not_sent(site, tmp_path):
    site.contribution("fake", ASKS)
    body = done("/api/add", {"key": "web", "root": str(tmp_path),
                             "answers": ["fake.branches=main"]})
    link = sys.modules["fake_fake.projects_link"]
    assert link.ANSWERS == [("web", "push", "yes"), ("web", "branches", "main")]
    assert body["asked"] == [f"fake asks: Keep it clean? (suggested: yes); to set it "
                             f"later: fake clean enable {tmp_path}"]
    done("/api/add", {"key": "app", "root": str(tmp_path / "app"),
                      "answers": ["fake.clean=no", "fake.branches="]})
    assert link.ANSWERS[-3:] == [("app", "clean", "no"), ("app", "push", "yes"),
                                 ("app", "branches", "")]


def test_an_answer_out_of_shape_is_refused_before_the_add(site, tmp_path, store_path):
    site.contribution("fake", ASKS)
    said = refused(post("/api/add", {"key": "web", "root": str(tmp_path),
                                     "answers": ["clean=yes"]}))
    assert "is not module.key=value" in said
    assert not store_path.exists()


# -- the GitHub repo ----------------------------------------------------------------------

def test_the_route_answers_the_repo_and_422_for_no_such_key(tmp_path, monkeypatch):
    monkeypatch.setattr(pagestat, "_GITHUB_POOL",
                        pagestat.Pool(ask=lambda path: "acme/widget" if path.endswith("web")
                                      else None))
    root = tmp_path / "web"
    other = tmp_path / "other"
    store.write(lambda conn: [store.insert(conn, key="web", root=str(root)),
                              store.insert(conn, key="other", root=str(other))])
    assert read("/api/github", "key=WEB") == {"github": "acme/widget"}
    assert read("/api/github", "key=other") == {"github": None}
    status, _body = get("/api/github", "key=nosuch")
    assert status == 422
    assert all("github" not in p for p in read("/api/projects")["projects"])
    assert "github" not in read("/api/project", "key=web")["project"]


def test_the_list_read_asks_no_git_while_the_github_ask_hangs(tmp_path, monkeypatch):
    let_go = threading.Event()
    pool = pagestat.Pool(ask=lambda path: let_go.wait(30) and None)
    monkeypatch.setattr(pagestat, "_GITHUB_POOL", pool)
    monkeypatch.setattr(pagestat, "GITHUB_BOUND_S", 0.2)
    rows = [(f"p{n:02}", tmp_path / f"p{n:02}") for n in range(70)]
    store.write(lambda conn: [store.insert(conn, key=k, root=str(r)) for k, r in rows])
    try:
        assert read("/api/github", "key=p00") == {"github": None}
        start = time.monotonic()
        assert len(read("/api/projects")["projects"]) == 70
        assert time.monotonic() - start < 5
        assert list(pool._out) == [str(tmp_path / "p00")]
    finally:
        let_go.set()
