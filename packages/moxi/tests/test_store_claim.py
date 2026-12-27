"""Which loaded code may move a Moxi store's numbered schema forward."""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

import moxi
import moxi.files
from moxi import _store_claim, store


@pytest.fixture(autouse=True)
def isolated_claim(monkeypatch):
    _store_claim.reset()
    monkeypatch.setattr(_store_claim, "_checkout_store_upgrade", False)
    monkeypatch.setattr(_store_claim, "_test_owns", lambda path: False)
    yield
    _store_claim.reset()


def source(kind: str, root: Path | None = None) -> _store_claim.Source:
    return _store_claim.Source(kind, None if root is None else str(root.resolve()))


def owner(conn) -> tuple[str, str] | None:
    found = _store_claim.owner(conn)
    return None if found is None else (found.kind, found.root)


def seeded(path: Path, version: int, claimed: _store_claim.Source | None = None):
    conn = store.connect(path)
    conn.execute(f"PRAGMA user_version = {version}")
    if claimed is not None:
        _store_claim._set_owner(conn, claimed)
    return conn


@pytest.mark.parametrize(
    ("place", "claimed", "test_owned", "answer", "allowed", "next_owner"),
    [
        ("checkout", "same", False, False, True, "checkout"),
        ("checkout", "installed", True, False, True, "installed"),
        ("checkout", "installed", False, False, False, "installed"),
        ("checkout", "other", False, False, False, "checkout"),
        ("checkout", None, False, False, False, None),
        ("checkout", "installed", False, True, True, "checkout"),
        ("loose", "installed", False, True, True, None),
        ("loose", None, False, False, False, None),
        ("installed", "other", False, False, True, "installed"),
    ],
)
def test_the_gate_table(tmp_path, monkeypatch, place, claimed, test_owned, answer,
                        allowed, next_owner):
    checkout = tmp_path / "checkout"
    other = tmp_path / "other"
    checkout.mkdir()
    other.mkdir()
    places = {
        "checkout": source("checkout", checkout),
        "loose": source("loose"),
        "installed": source("installed", tmp_path / "venv"),
    }
    owners = {
        "same": source("checkout", checkout),
        "other": source("checkout", other),
        "installed": source("installed", tmp_path / "installed"),
        None: None,
    }
    monkeypatch.setattr(_store_claim, "source", lambda: places[place])
    monkeypatch.setattr(_store_claim, "_test_owns", lambda path: test_owned)
    monkeypatch.setattr(_store_claim, "_checkout_store_upgrade", answer)
    conn = seeded(tmp_path / "store.db", 1, owners[claimed])
    ran: list[str] = []

    if allowed:
        assert store.migrate(conn, ["SELECT 1", lambda c: ran.append("step")]) == 2
        assert ran == ["step"]
    else:
        with pytest.raises(store.StoreUpgradeRefused) as caught:
            store.migrate(conn, ["SELECT 1", lambda c: ran.append("step")])
        assert caught.value.exit_code == 3
        assert isinstance(caught.value, store.StoreTooNew)
        assert "Nothing was changed" in str(caught.value)
        assert "MOXI_CHECKOUT_STORE_UPGRADE=1" in str(caught.value)
        assert ran == []
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
    found = owner(conn)
    assert (None if found is None else found[0]) == next_owner
    conn.close()


@pytest.mark.parametrize("kind", ["installed", "checkout", "loose"])
def test_a_new_store_is_not_gated_and_only_an_owner_claims_it(tmp_path, monkeypatch, kind):
    root = tmp_path / kind
    root.mkdir()
    monkeypatch.setattr(_store_claim, "source", lambda: source(kind, root))
    conn = store.connect(tmp_path / "store.db")
    steps = ["CREATE TABLE made (value)", "SELECT 2", "SELECT 3"]

    assert store.migrate(conn, steps) == 3
    assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'made'").fetchone()
    found = owner(conn)
    assert (None if found is None else found[0]) == (
        kind if kind in ("installed", "checkout") else None)
    assert _store_claim._row(conn) == found
    if kind == "loose":
        with pytest.raises(store.StoreUpgradeRefused):
            store.migrate(conn, [*steps, pytest.fail])
    else:
        assert store.migrate(conn, [*steps, "SELECT 4"]) == 4
    conn.close()


def stops(_conn):
    raise RuntimeError("stopped here")


@pytest.mark.parametrize("next_kind", ["loose", "checkout", "installed"])
def test_a_new_store_left_halfway_is_carried_on(tmp_path, monkeypatch, next_kind):
    conn = store.connect(tmp_path / "store.db")
    monkeypatch.setattr(_store_claim, "source", lambda: source("loose"))
    with pytest.raises(RuntimeError):
        store.migrate(conn, ["SELECT 1", "SELECT 2", stops])
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    assert owner(conn) is None

    root = None if next_kind == "loose" else tmp_path / next_kind
    monkeypatch.setattr(_store_claim, "source", lambda: source(next_kind, root))
    steps = ["SELECT 1", "SELECT 2", "SELECT 3"]
    assert store.migrate(conn, steps) == 3
    found = owner(conn)
    assert (None if found is None else found[0]) == (None if root is None else next_kind)
    conn.close()


def test_a_newer_plain_copy_finishes_a_new_store_and_is_then_refused(tmp_path, monkeypatch):
    conn = store.connect(tmp_path / "store.db")
    monkeypatch.setattr(_store_claim, "source", lambda: source("loose"))
    with pytest.raises(RuntimeError):
        store.migrate(conn, ["SELECT 1", stops])

    with pytest.raises(store.StoreUpgradeRefused) as caught:
        store.migrate(conn, ["SELECT 1", "SELECT 2", pytest.fail])
    assert (caught.value.version, caught.value.known) == (2, 3)
    assert _store_claim._row(conn) is None
    conn.close()


@pytest.mark.parametrize("user", ["loose", "checkout"])
def test_an_open_at_the_codes_version_ends_a_half_made_store(tmp_path, monkeypatch, user):
    path = tmp_path / "store.db"
    conn = store.connect(path)
    monkeypatch.setattr(_store_claim, "source", lambda: source("loose"))
    with pytest.raises(RuntimeError):
        store.migrate(conn, ["SELECT 1", "SELECT 2", stops])
    assert _store_claim._row(conn) == ("new", "3")

    monkeypatch.setattr(_store_claim, "core_may_be_installed", lambda: False)
    monkeypatch.setattr(_store_claim, "source", pytest.fail)
    held_conn = sqlite3.connect(path, isolation_level=None)
    held_conn.execute("BEGIN IMMEDIATE")
    assert store.migrate(conn, ["SELECT 1", "SELECT 2"]) == 2
    held_conn.execute("ROLLBACK")
    held_conn.close()
    assert _store_claim._row(conn) == ("new", "3")

    assert store.migrate(conn, ["SELECT 1", "SELECT 2"]) == 2
    assert _store_claim._row(conn) is None
    root = None if user == "loose" else tmp_path / user
    monkeypatch.setattr(_store_claim, "source", lambda: source(user, root))
    with pytest.raises(store.StoreUpgradeRefused):
        store.migrate(conn, ["SELECT 1", "SELECT 2", pytest.fail])
    conn.close()


def test_a_repair_leaves_a_new_store_new(tmp_path, monkeypatch):
    conn = store.connect(tmp_path / "store.db")
    monkeypatch.setattr(_store_claim, "source", lambda: source("loose"))
    with pytest.raises(RuntimeError):
        store.migrate(conn, ["SELECT 1", stops])
    with store.may_change(conn, known=2):
        conn.execute("CREATE TABLE repair (value)")
    assert store.migrate(conn, ["SELECT 1", "SELECT 2"]) == 2
    conn.close()


@pytest.mark.parametrize("version", [1, 2])
def test_a_claim_table_of_another_shape_never_stops_an_installed_copy(
        tmp_path, monkeypatch, version):
    conn = seeded(tmp_path / "store.db", version)
    conn.execute(f"CREATE TABLE {_store_claim.OWNER_TABLE} (owner_kind TEXT, place TEXT)")
    conn.execute(f"INSERT INTO {_store_claim.OWNER_TABLE} VALUES ('installed', 'there')")
    monkeypatch.setattr(_store_claim, "core_may_be_installed", lambda: True)
    monkeypatch.setattr(_store_claim, "source",
                        lambda: source("installed", tmp_path / "venv"))
    assert store.migrate(conn, ["SELECT 1", "SELECT 2"]) == 2
    assert conn.execute(f"SELECT * FROM {_store_claim.OWNER_TABLE}").fetchall() \
        == [("installed", "there")]

    monkeypatch.setattr(_store_claim, "source", lambda: source("checkout", tmp_path))
    with pytest.raises(store.StoreUpgradeRefused):
        store.migrate(conn, ["SELECT 1", "SELECT 2", pytest.fail])
    conn.close()


def test_the_test_fence_is_judged_before_the_lock_and_not_for_an_own_store(
        tmp_path, monkeypatch):
    asked: list[bool] = []
    monkeypatch.setattr(_store_claim, "source", lambda: source("checkout", tmp_path))
    own = seeded(tmp_path / "own.db", 1, source("checkout", tmp_path))
    foreign = seeded(tmp_path / "foreign.db", 1, source("installed", tmp_path / "venv"))
    for conn in (own, foreign):
        monkeypatch.setattr(
            _store_claim, "_test_owns",
            lambda path, at=conn: (asked.append(at.in_transaction), True)[1])
        assert store.migrate(conn, ["SELECT 1", "SELECT 2"]) == 2
        conn.close()
    assert asked == [False]


def test_a_refusal_changes_no_store_byte_and_runs_no_step(tmp_path, monkeypatch):
    path = tmp_path / "store.db"
    conn = seeded(path, 1, source("installed", tmp_path / "venv"))
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    before = path.read_bytes()
    monkeypatch.setattr(_store_claim, "source", lambda: source("checkout", tmp_path))

    with pytest.raises(store.StoreUpgradeRefused):
        store.migrate(conn, ["SELECT 1", pytest.fail])

    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert path.read_bytes() == before
    conn.close()


def test_the_location_look_precedes_the_write_lock(tmp_path, monkeypatch):
    conn = seeded(tmp_path / "store.db", 1, source("checkout", tmp_path))
    looked: list[bool] = []

    def look():
        looked.append(conn.in_transaction)
        return source("checkout", tmp_path)

    monkeypatch.setattr(_store_claim, "source", look)
    store.migrate(conn, ["SELECT 1", "SELECT 2"])
    # A core in a site folder looks once more, for the claim; no look is under the lock.
    assert looked and not any(looked)
    conn.close()


def test_a_current_store_needs_no_location_look_for_a_loose_core(tmp_path, monkeypatch):
    conn = seeded(tmp_path / "store.db", 1)
    monkeypatch.setattr(_store_claim, "core_may_be_installed", lambda: False)
    monkeypatch.setattr(_store_claim, "source", pytest.fail)
    assert store.migrate(conn, ["SELECT 1"]) == 1
    assert owner(conn) is None
    conn.close()


def test_an_installed_copy_claims_a_current_store_without_waiting(tmp_path, monkeypatch):
    path = tmp_path / "store.db"
    conn = seeded(path, 1, source("checkout", tmp_path / "checkout"))
    env = source("installed", tmp_path / "venv")
    monkeypatch.setattr(_store_claim, "core_may_be_installed", lambda: True)
    monkeypatch.setattr(_store_claim, "source", lambda: env)
    held_conn = sqlite3.connect(path, isolation_level=None)
    held_conn.execute("BEGIN IMMEDIATE")

    assert store.migrate(conn, ["SELECT 1"]) == 1
    assert owner(conn)[0] == "checkout"
    held_conn.execute("ROLLBACK")
    assert store.migrate(conn, ["SELECT 1"]) == 1
    assert owner(conn) == ("installed", env.root)
    held_conn.close()
    conn.close()


def test_store_too_new_is_unchanged_and_never_looks_at_code(tmp_path, monkeypatch):
    conn = seeded(tmp_path / "store.db", 3)
    monkeypatch.setattr(_store_claim, "source", pytest.fail)
    with pytest.raises(store.StoreTooNew) as caught:
        store.migrate(conn, ["SELECT 1"])
    assert type(caught.value) is store.StoreTooNew
    assert (caught.value.version, caught.value.known) == (3, 1)
    conn.close()


def test_a_non_numbered_schema_repair_uses_the_same_gate(tmp_path, monkeypatch):
    path = tmp_path / "store.db"
    conn = seeded(path, 1, source("installed", tmp_path / "venv"))
    monkeypatch.setattr(_store_claim, "source", lambda: source("checkout", tmp_path))

    with pytest.raises(store.StoreUpgradeRefused):
        with store.may_change(conn, known=1):
            conn.execute("CREATE TABLE repair (value)")
    assert conn.execute(
        "SELECT name FROM sqlite_master WHERE name = 'repair'"
    ).fetchone() is None

    monkeypatch.setattr(_store_claim, "_checkout_store_upgrade", True)
    with store.may_change(conn, known=1):
        conn.execute("CREATE TABLE repair (value)")
    assert conn.execute(
        "SELECT name FROM sqlite_master WHERE name = 'repair'"
    ).fetchone()
    assert owner(conn)[0] == "checkout"
    conn.close()


def test_an_older_migrate_ignores_the_claim_table(tmp_path):
    conn = seeded(tmp_path / "store.db", 1, source("checkout", tmp_path))

    def old_migrate(connection, steps):
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(steps[version])
        connection.execute(f"PRAGMA user_version = {version + 1}")
        connection.execute("COMMIT")

    old_migrate(conn, ["SELECT 1", "CREATE TABLE old_code (value)"])
    assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'old_code'").fetchone()
    assert owner(conn)[0] == "checkout"
    conn.close()


def test_site_dirs_win_over_repository_and_symlink_shapes(tmp_path, monkeypatch):
    repo = tmp_path / "account-repository"
    repo.mkdir()
    (repo / ".git").mkdir()
    real_site = repo / "venv" / "lib" / "site-packages"
    package = real_site / "moxi_demo"
    package.mkdir(parents=True)
    file = package / "__init__.py"
    file.write_text("")
    linked_site = tmp_path / "linked-site"
    linked_site.symlink_to(real_site, target_is_directory=True)
    monkeypatch.setattr(_store_claim, "_sites", (str(linked_site.resolve()),))

    assert _store_claim._package_source((str(file),)).kind == "installed"


@pytest.mark.parametrize("mark", ["dir", "file"])
def test_a_git_dir_or_file_makes_a_checkout(tmp_path, monkeypatch, mark):
    checkout = tmp_path / "checkout"
    package = checkout / "src" / "moxi_demo"
    package.mkdir(parents=True)
    if mark == "dir":
        (checkout / ".git").mkdir()
    else:
        (checkout / ".git").write_text("gitdir: elsewhere")
    file = package / "__init__.py"
    file.write_text("")
    monkeypatch.setattr(_store_claim, "_sites", ())

    assert _store_claim._package_source((str(file),)) == source("checkout", checkout)


@pytest.mark.parametrize("files", [(None,), ("zip",), ("plain",)])
def test_a_package_without_a_checkout_is_loose(tmp_path, monkeypatch, files):
    monkeypatch.setattr(_store_claim, "_sites", ())
    if files == ("zip",):
        paths = (str(tmp_path / "module.zip" / "moxi_demo" / "__init__.py"),)
    elif files == ("plain",):
        package = tmp_path / "copy" / "moxi_demo"
        package.mkdir(parents=True)
        file = package / "__init__.py"
        file.write_text("")
        paths = (str(file),)
    else:
        paths = files
    assert _store_claim._package_source(paths).kind == "loose"


def test_a_removed_worktree_is_not_the_checkout_around_it(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    worktree = checkout / ".worktrees" / "one"
    file = Path(package_file(worktree))
    (checkout / ".git").mkdir()
    (worktree / ".git").write_text("gitdir: elsewhere")
    monkeypatch.setattr(_store_claim, "_sites", ())
    assert _store_claim._package_source((str(file),)) == source("checkout", worktree)

    shutil.rmtree(worktree)
    assert _store_claim._package_source((str(file),)).kind == "loose"


def test_two_checkouts_make_one_loose_process(tmp_path, monkeypatch):
    grouped = {}
    for name in ("moxi", "moxi_demo"):
        checkout = tmp_path / name
        package = checkout / "src" / name
        package.mkdir(parents=True)
        (checkout / ".git").mkdir()
        file = package / "__init__.py"
        file.write_text("")
        grouped[name] = (str(file),)
    monkeypatch.setattr(_store_claim, "_sites", ())
    monkeypatch.setattr("moxi.code._module_files", lambda **kwargs: grouped)
    assert _store_claim.source().kind == "loose"


def test_a_later_loaded_package_is_judged_on_the_next_pending_store(tmp_path, monkeypatch):
    site = tmp_path / "site"
    checkout = tmp_path / "checkout"
    installed = site / "moxi" / "__init__.py"
    loose = checkout / "moxi_demo" / "__init__.py"
    installed.parent.mkdir(parents=True)
    loose.parent.mkdir(parents=True)
    (checkout / ".git").mkdir()
    installed.write_text("")
    loose.write_text("")
    grouped = {"moxi": (str(installed),)}
    monkeypatch.setattr(_store_claim, "_sites", (str(site.resolve()),))
    monkeypatch.setattr("moxi.code._module_files", lambda **kwargs: dict(grouped))

    assert _store_claim.source().kind == "installed"
    grouped["moxi_demo"] = (str(loose),)
    assert _store_claim.source() == source("checkout", checkout)


def test_the_answer_is_consumed_before_any_child_inherits_it(tmp_path):
    child_code = ("import os; print(os.environ.get("
                  f"{moxi.CHECKOUT_STORE_UPGRADE_ENV!r}, 'absent'))")
    code = textwrap.dedent(f"""
        import os, subprocess, sys
        os.environ[{moxi.CHECKOUT_STORE_UPGRADE_ENV!r}] = '1'
        import moxi
        print(moxi._checkout_store_upgrade)
        print(os.environ.get(moxi.CHECKOUT_STORE_UPGRADE_ENV, 'absent'))
        child = subprocess.run(
            [sys.executable, '-c', {child_code!r}],
            text=True, capture_output=True, check=True)
        print(child.stdout.strip())
    """)
    env = dict(os.environ)
    env.pop(moxi.CHECKOUT_STORE_UPGRADE_ENV, None)
    done = subprocess.run([sys.executable, "-c", code], env=env, text=True,
                          capture_output=True, check=True)
    assert done.stdout.splitlines() == ["True", "absent", "absent"]


EXECS = {
    # An explicit environment: what Python's own os.execve crashes on under Windows, in a
    # process started with an explicit environment, with no Moxi in it.
    "execve": "os.execve(sys.executable, [sys.executable, child], dict(os.environ))",
    # The process's own environment, which the core's import unset the answer in
    # (os.environ.pop unsets it there too).
    "execv": "os.execv(sys.executable, [sys.executable, child])",
}


def exec_child(tmp_path, call: str, *, import_core: bool) -> str:
    """What a process that sets the answer, maybe imports the core, and replaces itself
    by `call` hands its replacement: the answer, or `absent`."""
    # A file, because Windows' exec functions don't quote an argument that holds spaces.
    child = tmp_path / "child.py"
    child.write_text(
        "import os; print(os.environ.get('MOXI_CHECKOUT_STORE_UPGRADE', 'absent'))")
    code = textwrap.dedent(f"""
        import os, sys
        os.environ['MOXI_CHECKOUT_STORE_UPGRADE'] = '1'
        {'import moxi' if import_core else 'pass'}
        child = {str(child)!r}
        {EXECS[call]}
    """)
    env = dict(os.environ)
    env.pop(moxi.CHECKOUT_STORE_UPGRADE_ENV, None)
    done = subprocess.run([sys.executable, "-c", code], env=env, text=True,
                          capture_output=True, check=True)
    return done.stdout.strip()


@pytest.mark.parametrize("call", [
    pytest.param("execve", marks=pytest.mark.skipif(
        os.name != "posix", reason="Python's os.execve crashes on Windows in a process "
                                   "started with an explicit environment; os.execv proves "
                                   "the same there")),
    "execv",
])
def test_execve_gets_no_answer_after_the_core_import(tmp_path, call):
    assert exec_child(tmp_path, call, import_core=True) == "absent"
    # Without the core's import the answer would reach it: the case can tell.
    assert exec_child(tmp_path, call, import_core=False) == "1"


def package_file(parent: Path, name: str = "moxi_demo") -> str:
    """The `__init__.py` of a package made in `parent`."""
    file = parent / name / "__init__.py"
    file.parent.mkdir(parents=True)
    file.write_text("")
    return str(file)


def site_lists(monkeypatch, *, prefix: Path, purelib: Path, platlib: Path,
               shared: list[Path], user: Path) -> None:
    """Give the interpreter these site folders and this environment."""
    monkeypatch.setattr("sysconfig.get_paths", lambda: {"purelib": str(purelib),
                                                        "platlib": str(platlib)})
    monkeypatch.setattr("site.getsitepackages", lambda: [str(p) for p in shared])
    monkeypatch.setattr("site.getusersitepackages", lambda: str(user))
    monkeypatch.setattr(sys, "prefix", str(prefix))
    monkeypatch.setattr(sys, "base_prefix", str(prefix))


@pytest.mark.parametrize("place", ["purelib", "platlib", "shared", "user"])
def test_each_site_dir_is_installed_also_under_a_home_that_is_a_repository(
        tmp_path, monkeypatch, place):
    home = tmp_path / "home"
    (home / ".git").mkdir(parents=True)
    dirs = {name: home / name / "site-packages"
               for name in ("purelib", "platlib", "shared", "user")}
    site_lists(monkeypatch, prefix=home / "venv", purelib=dirs["purelib"],
               platlib=dirs["platlib"], shared=[dirs["shared"]],
               user=dirs["user"])

    assert _store_claim._package_source((package_file(dirs[place]),)).kind == "installed"
    assert _store_claim._package_source((package_file(home / "src"),)) \
        == source("checkout", home)


def test_an_env_at_a_checkouts_root_does_not_make_its_code_installed(
        tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    packages = checkout / "Lib" / "site-packages"
    # Windows lists the environment itself beside its site-packages.
    site_lists(monkeypatch, prefix=checkout, purelib=packages, platlib=packages,
               shared=[checkout, packages], user=tmp_path / "user")

    assert _store_claim._package_source((package_file(checkout / "src"),)) \
        == source("checkout", checkout)
    assert _store_claim._package_source((package_file(packages),)).kind == "installed"


@pytest.mark.parametrize("query", ["mode=ro", "mode=ro&immutable=1"])
def test_a_claim_that_cannot_be_written_fails_no_open(tmp_path, monkeypatch, query):
    path = tmp_path / "store.db"
    checkout = source("checkout", tmp_path / "checkout")
    made = seeded(path, 1, checkout)
    made.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    monkeypatch.setattr(_store_claim, "core_may_be_installed", lambda: True)
    monkeypatch.setattr(_store_claim, "source",
                        lambda: source("installed", tmp_path / "venv"))
    conn = sqlite3.connect(f"{path.as_uri()}?{query}", uri=True, isolation_level=None)
    try:
        conn.execute("PRAGMA busy_timeout = 1234")
        assert store.migrate(conn, ["SELECT 1"]) == 1
        assert owner(conn) == ("checkout", checkout.root)
        assert not conn.in_transaction
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 1234
    finally:
        conn.close()
        made.close()


def test_an_installed_copy_takes_a_checkouts_claim_off_for_good(tmp_path, monkeypatch):
    checkout = source("checkout", tmp_path / "checkout")
    installed = source("installed", tmp_path / "venv")
    conn = seeded(tmp_path / "store.db", 1, checkout)
    monkeypatch.setattr(_store_claim, "core_may_be_installed", lambda: True)
    monkeypatch.setattr(_store_claim, "source", lambda: installed)
    assert store.migrate(conn, ["SELECT 1"]) == 1

    monkeypatch.setattr(_store_claim, "source", lambda: checkout)
    with pytest.raises(store.StoreUpgradeRefused) as caught:
        store.migrate(conn, ["SELECT 1", pytest.fail])
    assert str(installed.root) in str(caught.value)
    assert owner(conn) == ("installed", installed.root)
    conn.close()


@pytest.mark.parametrize("claimed", ["installed", "other", None])
def test_an_answer_lasts_for_a_checkout_and_is_asked_again_of_a_plain_copy(
        tmp_path, monkeypatch, claimed):
    owners = {"installed": source("installed", tmp_path / "venv"),
              "other": source("checkout", tmp_path / "other"), None: None}
    steps = ["SELECT 1", "SELECT 2", "SELECT 3"]
    for kind, root in (("checkout", tmp_path / "checkout"), ("loose", None)):
        monkeypatch.setattr(_store_claim, "source",
                            lambda found=source(kind, root): found)
        conn = seeded(tmp_path / f"{kind}.db", 1, owners[claimed])
        monkeypatch.setattr(_store_claim, "_checkout_store_upgrade", True)
        assert store.migrate(conn, steps[:2]) == 2
        monkeypatch.setattr(_store_claim, "_checkout_store_upgrade", False)
        if kind == "checkout":
            assert store.migrate(conn, steps) == 3
        else:
            with pytest.raises(store.StoreUpgradeRefused):
                store.migrate(conn, steps)
        conn.close()


def test_an_installed_package_stays_installed_when_its_files_are_gone(tmp_path, monkeypatch):
    packages = tmp_path / "site-packages"
    site_lists(monkeypatch, prefix=tmp_path / "venv", purelib=packages, platlib=packages,
               shared=[], user=tmp_path / "user")
    file = Path(package_file(packages))
    file.unlink()
    file.parent.rmdir()
    assert _store_claim._package_source((str(file),)).kind == "installed"

    archive = packages / "moxi_demo.zip"
    archive.write_bytes(b"")
    inside = archive / "moxi_demo" / "__init__.py"
    assert _store_claim._package_source((str(inside),)).kind == "loose"


@pytest.mark.parametrize("made_by", ["checkout", "loose"])
def test_two_processes_run_one_step_once(tmp_path, made_by):
    path = tmp_path / "store.db"
    checkout = source(made_by, tmp_path / "checkout" if made_by == "checkout" else None)
    if made_by == "checkout":
        seeded(path, 1, checkout).close()
    code = textwrap.dedent(f"""
        import sys
        from moxi import _store_claim, store
        _store_claim.source = lambda: _store_claim.Source({made_by!r}, {checkout.root!r})
        _store_claim._test_owns = lambda path: False
        conn = store.connect({str(path)!r})
        print("ready", flush=True)
        sys.stdin.readline()
        def step(conn):
            conn.execute("CREATE TABLE IF NOT EXISTS runs (value)")
            conn.execute("INSERT INTO runs VALUES (1)")
        print(store.migrate(conn, ["SELECT 1", step, "SELECT 3"]), flush=True)
    """)
    both = [subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True) for _ in range(2)]
    try:
        assert [p.stdout.readline().strip() for p in both] == ["ready", "ready"]
        for process in both:
            process.stdin.write("go\n")
            process.stdin.flush()
        assert [p.communicate(timeout=60)[0].strip() for p in both] == ["3", "3"]
    finally:
        for process in both:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()
    conn = store.connect(path)
    assert conn.execute("SELECT count(*) FROM runs").fetchone()[0] == 1
    assert owner(conn) == (None if made_by == "loose" else ("checkout", checkout.root))
    conn.close()


@pytest.mark.parametrize("entry", ["command", "module", "script"])
def test_no_entry_hands_the_answer_to_a_child(tmp_path, entry):
    start = {
        "command": "from importlib.metadata import entry_points\n"
                   "run = next(e for e in entry_points(group='console_scripts')"
                   " if e.name == 'moxi').load()",
        "module": "import runpy\n"
                  "run = lambda: runpy.run_module('moxi', run_name='__main__',"
                  " alter_sys=True)",
        "script": "run = lambda: __import__('moxi.store')",
    }[entry]
    child = "import os; print(os.environ.get('MOXI_CHECKOUT_STORE_UPGRADE', 'absent'))"
    file = tmp_path / "entry.py"
    file.write_text(f"import subprocess, sys\n{start}\n"
                    "sys.argv = ['moxi', '--version']\n"
                    "try:\n    run()\nexcept SystemExit as exc:\n"
                    "    assert not exc.code, exc.code\n"
                    "sys.stdout.flush()\n"
                    f"subprocess.run([sys.executable, '-c', {child!r}], check=True)\n")
    env = {**os.environ, "MOXI_CHECKOUT_STORE_UPGRADE": "1"}
    done = subprocess.run([sys.executable, str(file)], env=env, text=True,
                          capture_output=True)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == "absent"


# -- the doctor's note of a refusal --------------------------------------------------------

def notes() -> list[dict]:
    import json

    notes_dir = Path(_store_claim._notes_dir())
    if not notes_dir.is_dir():
        return []
    return [json.loads(path.read_bytes()) for path in sorted(notes_dir.glob("*.json"))]


def refused_here(path: Path, checkout: Path, monkeypatch, *, version: int = 1,
                 claimed: _store_claim.Source | None = None) -> store.StoreUpgradeRefused:
    """Refuse the checkout `checkout` one pending step of the store at `path`."""
    monkeypatch.setattr(_store_claim, "source", lambda: source("checkout", checkout))
    conn = seeded(path, version, claimed) if not path.exists() else store.connect(path)
    try:
        with pytest.raises(store.StoreUpgradeRefused) as caught:
            store.migrate(conn, ["SELECT 1"] * (version + 1))
        assert not conn.in_transaction
    finally:
        conn.close()
    return caught.value


def test_a_refusal_leaves_one_note_with_what_the_doctor_needs(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    installed = source("installed", tmp_path / "venv")
    path = tmp_path / "store.db"

    refused = refused_here(path, checkout, monkeypatch, claimed=installed)

    [note] = notes()
    assert note["path"] == refused.path
    assert (note["version"], note["known"]) == (1, 2)
    assert (note["owner"], note["owner_root"]) == ("installed", installed.root)
    assert (note["source"], note["code"]) == ("checkout", str(checkout.resolve()))
    assert note["text"] == str(refused)
    assert note["command"] == list(sys.orig_argv) and note["cwd"] == os.getcwd()
    assert note["module"] == "moxi"
    assert [entry["path"] for entry in _store_claim.kept_notes()] == [refused.path]
    if os.name == "posix":
        assert Path(_store_claim._notes_dir()).stat().st_mode & 0o077 == 0
        assert all(p.stat().st_mode & 0o077 == 0
                   for p in Path(_store_claim._notes_dir()).iterdir())


def test_a_note_names_the_module_whose_code_asked(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    path = tmp_path / "store.db"
    seeded(path, 1).close()
    monkeypatch.setattr(_store_claim, "source", lambda: source("checkout", checkout))
    namespace = {"__name__": "moxi_demo.store", "store": store, "path": str(path)}
    exec(textwrap.dedent("""
        def open_store():
            conn = store.connect(path)
            try:
                store.migrate(conn, ["SELECT 1", "SELECT 2"])
            finally:
                conn.close()
    """), namespace)

    with pytest.raises(store.StoreUpgradeRefused):
        namespace["open_store"]()

    assert [note["module"] for note in notes()] == ["demo"]


def test_a_repair_refused_by_may_change_leaves_a_note(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    conn = seeded(tmp_path / "store.db", 2)
    monkeypatch.setattr(_store_claim, "source", lambda: source("checkout", checkout))
    with pytest.raises(store.StoreUpgradeRefused):
        with store.may_change(conn, known=2):
            pytest.fail("the repair ran")
    assert not conn.in_transaction
    conn.close()
    assert [(note["version"], note["known"]) for note in notes()] == [(2, 2)]
    # The store is already at the version the repair's code knows: the note stays for the
    # doctor until the store moves past it.
    assert [entry["path"] for entry in _store_claim.kept_notes()] == [str(tmp_path / "store.db")]
    conn = store.connect(tmp_path / "store.db")
    conn.execute("PRAGMA user_version = 3")
    conn.close()
    assert _store_claim.kept_notes() == []


def note_file(refused: store.StoreUpgradeRefused) -> Path:
    return Path(_store_claim._notes_dir()) / _store_claim._note_name(refused.path)


def age_note(refused: store.StoreUpgradeRefused, days: float) -> None:
    import json

    path = note_file(refused)
    held = json.loads(path.read_bytes())
    held["at"] -= days * 86400
    path.write_text(json.dumps(held))


def test_the_next_refusal_replaces_the_note_and_a_timer_keeps_it(tmp_path, monkeypatch):
    import json
    import time

    checkout = tmp_path / "checkout"
    checkout.mkdir()
    path = tmp_path / "store.db"
    refused = refused_here(path, checkout, monkeypatch)
    age_note(refused, 6)

    refused_here(path, checkout, monkeypatch)  # a timer, refused again six days on

    assert os.listdir(_store_claim._notes_dir()) == [note_file(refused).name]
    at = json.loads(note_file(refused).read_bytes())["at"]
    assert time.time() - at < 600
    assert len(_store_claim.kept_notes(now=at + 2 * 86400)) == 1


@pytest.mark.parametrize("reason", ["store gone", "version reached", "claimed by it",
                                    "code gone", "old", "unreadable"])
def test_a_note_is_removed_once_it_is_no_longer_needed(tmp_path, monkeypatch, reason):
    checkout = tmp_path / "checkout"
    other_checkout = tmp_path / "other-checkout"
    checkout.mkdir()
    other_checkout.mkdir()
    path = tmp_path / "store.db"
    refused = refused_here(path, checkout, monkeypatch)
    kept = refused_here(tmp_path / "other.db", other_checkout, monkeypatch)
    if reason == "store gone":
        path.unlink()
    elif reason == "version reached":
        conn = store.connect(path)
        conn.execute("PRAGMA user_version = 2")
        conn.close()
    elif reason == "claimed by it":
        conn = store.connect(path)
        _store_claim._set_owner(conn, source("checkout", checkout))
        conn.close()
    elif reason == "code gone":
        shutil.rmtree(checkout)
    elif reason == "old":
        age_note(refused, _store_claim.REFUSAL_DAYS + 0.01)
    else:
        note_file(refused).write_text("{not json")

    assert [entry["path"] for entry in _store_claim.kept_notes()] == [kept.path]
    assert not note_file(refused).exists()
    assert note_file(kept).exists()


def test_a_note_stays_while_another_checkout_claims_the_store(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    path = tmp_path / "store.db"
    refused = refused_here(path, checkout, monkeypatch,
                           claimed=source("checkout", tmp_path))
    assert [entry["path"] for entry in _store_claim.kept_notes()] == [refused.path]


def test_a_note_is_kept_while_its_store_cannot_be_opened(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    path = tmp_path / "store.db"
    refused_here(path, checkout, monkeypatch)

    def refuse(*_args, **_kwargs):
        raise store.StoreError("locked away")

    monkeypatch.setattr(store, "connect_read_only", refuse)
    assert len(_store_claim.kept_notes()) == 1


@pytest.mark.parametrize("stores", [1, 2])
def test_two_processes_refused_at_once_leave_whole_notes(tmp_path, stores):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    paths = [tmp_path / f"store{n}.db" for n in range(stores)]
    for path in paths:
        seeded(path, 1).close()
    code = textwrap.dedent(f"""
        import sys
        from moxi import _store_claim, store
        _store_claim.source = lambda: _store_claim.Source("checkout", {str(checkout)!r})
        _store_claim._test_owns = lambda path: False
        conn = store.connect(sys.argv[1])
        print("ready", flush=True)
        sys.stdin.readline()
        try:
            store.migrate(conn, ["SELECT 1", "SELECT 2"])
        except store.StoreUpgradeRefused as exc:
            print(exc.exit_code, flush=True)
    """)
    both = [subprocess.Popen([sys.executable, "-c", code, str(paths[n % stores])],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            for n in range(2)]
    try:
        assert [p.stdout.readline().strip() for p in both] == ["ready", "ready"]
        for process in both:
            process.stdin.write("go\n")
            process.stdin.flush()
        assert [p.communicate(timeout=60)[0].strip() for p in both] == ["3", "3"]
    finally:
        for process in both:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()
    found = notes()
    assert sorted(Path(note["path"]).name for note in found) == sorted(
        path.name for path in paths)
    assert all(note["known"] == 2 and note["code"] == str(checkout) for note in found)
    assert not [name for name in os.listdir(_store_claim._notes_dir())
                if name.endswith(".tmp")]


@pytest.mark.parametrize("fault", ["read-only home", "held file"])
def test_a_note_that_cannot_be_written_changes_neither_the_refusal_nor_its_time(
        tmp_path, monkeypatch, fault):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    path = tmp_path / "store.db"
    seeded(path, 1).close()
    replaced: list[str] = []
    if fault == "read-only home":
        def refuse_dirs(*_args, **_kwargs):
            raise PermissionError("read-only home")

        monkeypatch.setattr(moxi.files, "_make_dirs", refuse_dirs)
    else:
        def held(src, dst):
            replaced.append(str(dst))
            raise PermissionError("another process holds it")

        monkeypatch.setattr(os, "replace", held)

    refused = refused_here(path, checkout, monkeypatch)

    assert refused.exit_code == 3
    assert notes() == []
    assert len(replaced) == (1 if fault == "held file" else 0)  # tried once, never again
    notes_dir = Path(_store_claim._notes_dir())
    assert not notes_dir.exists() or not list(notes_dir.iterdir())


@pytest.mark.skipif(os.name != "posix", reason="a folder's mode bits are POSIX")
def test_a_note_in_a_read_only_state_dir_is_dropped(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    state_dir = Path(_store_claim._notes_dir()).parent
    state_dir.mkdir(parents=True, exist_ok=True)
    state_dir.chmod(0o500)
    try:
        refused = refused_here(tmp_path / "store.db", checkout, monkeypatch)
    finally:
        state_dir.chmod(0o700)
    assert refused.exit_code == 3
    assert notes() == []
