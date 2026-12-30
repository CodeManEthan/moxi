"""Reserved send-only names: reserving and freeing them, the `moxi.installs` listener,
conflicts, adoption of an older comms' send-only rows, and the token in the credential
chain."""

from __future__ import annotations

import sqlite3

import pytest

from moxi import modules
from moxi.store import transaction
from moxi_comms import reserved, scoped, secrets
from moxi_comms.paths import comms_db
from moxi_comms.store import open_write
from moxi_comms.tokens import TokenStore

LAUNCHER = {"launcher": ["console"]}


@pytest.fixture
def store(profile):
    return TokenStore(profile / "tokens")


@pytest.fixture
def chain(store):
    return secrets.build(["env", "store"], store=store)


def row(name):
    conn = sqlite3.connect(comms_db())
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM reserved WHERE name = ?", (name,)).fetchone()
    finally:
        conn.close()


def intervals(name):
    conn = sqlite3.connect(comms_db())
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM bindings WHERE qualified = ? ORDER BY id",
                            (name,)).fetchall()
    finally:
        conn.close()


def write(sql, params=()):
    conn = open_write()
    try:
        with transaction(conn) as c:
            c.execute(sql, params)
    finally:
        conn.close()


def token_of(store, module, name):
    return store.read_secret(reserved.owner(module), reserved.secret_id(name))


def test_a_declared_name_is_reserved_with_a_token_in_the_chain(chain, store):
    result = reserved.reconcile(declared=LAUNCHER, chain=chain)
    assert result.reserved == [("console", "launcher")]
    assert result.lines == ["launcher: console reserved"]
    r = row("console")
    assert (r["state"], r["module"], r["freed_at"]) == ("active", "launcher", None)
    token = token_of(store, "launcher", "console")
    assert token and r["token_hash"] == reserved.token_hash(token)
    (interval,) = intervals("console")
    assert (interval["kind"], interval["released_at"]) == ("reserved", None)
    assert interval["bound_at"] == r["reserved_at"]


def test_a_second_reconcile_changes_nothing(chain, store):
    reserved.reconcile(declared=LAUNCHER, chain=chain)
    before = (row("console")["token_hash"], token_of(store, "launcher", "console"))
    result = reserved.reconcile(declared=LAUNCHER, chain=chain)
    assert result.lines == []
    assert (row("console")["token_hash"], token_of(store, "launcher", "console")) == before
    assert len(intervals("console")) == 1


def test_uninstall_frees_the_name_while_the_package_is_still_present(chain, store,
                                                                     monkeypatch):
    # The core calls the listener after the module's teardown and before its package
    # goes: the module still reads as installed.
    monkeypatch.setattr(reserved, "declared_names",
                        lambda gone=None: {m: n for m, n in LAUNCHER.items() if m != gone})
    monkeypatch.setattr(reserved, "_chain", lambda c, env: chain)
    reserved.on_install("launcher")
    assert row("console")["state"] == "active"
    reserved.on_uninstall("launcher")
    r = row("console")
    assert r["freed_at"] is not None and r["token_hash"] is None
    assert token_of(store, "launcher", "console") is None
    assert intervals("console")[-1]["released_at"] == r["freed_at"]
    assert reserved.lookup(sqlite3.connect(comms_db()), "console") is None


def test_a_name_no_longer_declared_is_freed_and_reserved_again_with_a_fresh_token(
        chain, store):
    reserved.reconcile(declared=LAUNCHER, chain=chain)
    first = token_of(store, "launcher", "console")
    assert reserved.reconcile(declared={}, chain=chain).freed == [("console", "launcher")]
    reserved.reconcile(declared=LAUNCHER, chain=chain)
    second = token_of(store, "launcher", "console")
    assert second and second != first
    assert row("console")["token_hash"] == reserved.token_hash(second)
    assert [i["released_at"] is None for i in intervals("console")] == [False, True]


def test_comms_own_uninstall_leaves_no_reserved_token(chain, store, monkeypatch):
    reserved.reconcile(declared={"launcher": ["console"], "pager": ["pager"]}, chain=chain)
    monkeypatch.setattr(reserved, "_chain", lambda c, env: chain)
    reserved.on_uninstall("comms")
    for module, name in (("launcher", "console"), ("pager", "pager")):
        assert token_of(store, module, name) is None
        assert row(name)["freed_at"] is not None
    assert not [k for o in store.owners_present()
                for k in store.secret_ids(reserved.owner(o))
                if k.startswith(reserved.SECRET_PREFIX)]


def test_comms_own_uninstall_removes_tokens_no_active_row_holds(chain, store, monkeypatch):
    """A token left behind (a freed name whose token couldn't be removed, a mint whose
    commit failed) goes with comms too."""
    reserved.reconcile(declared=LAUNCHER, chain=chain)
    reserved.reconcile(declared={}, chain=chain)
    assert row("console")["freed_at"] is not None
    store.write_secret(reserved.owner("launcher"), reserved.secret_id("console"), "left")
    store.write_secret(reserved.owner("pager"), reserved.secret_id("pager"), "orphan")
    monkeypatch.setattr(reserved, "_chain", lambda c, env: chain)
    monkeypatch.setattr(reserved, "declared_names", lambda gone=None: {})
    reserved.on_uninstall("comms")
    assert token_of(store, "launcher", "console") is None
    assert token_of(store, "pager", "pager") is None


def test_a_standing_identity_is_a_conflict_not_a_reservation(chain, capsys):
    write("INSERT INTO identities(name, scope, created_at) VALUES ('console', 'global', "
          "'2026-01-01T00:00:00Z')")
    result = reserved.reconcile(declared=LAUNCHER, chain=chain)
    assert result.conflicts == [("console", "launcher", "it is a standing identity")]
    assert result.lines == ["launcher: console isn't reserved: it is a standing identity"]
    r = row("console")
    assert (r["state"], r["token_hash"], r["note"]) == ("conflict", None,
                                                        "it is a standing identity")


def test_a_live_binding_is_a_conflict_and_the_next_reconcile_reserves_it(chain):
    write("INSERT INTO bindings(qualified, name, scope, tier, adapter, bound_at) VALUES "
          "('console', 'console', 'global', 'chosen', 'claude-shim', "
          "'2026-01-01T00:00:00Z')")
    assert reserved.reconcile(declared=LAUNCHER, chain=chain).conflicts == [
        ("console", "launcher", "a live session holds it")]
    write("UPDATE bindings SET released_at = '2026-01-01T00:01:00Z'")
    assert reserved.reconcile(declared=LAUNCHER, chain=chain).reserved == [
        ("console", "launcher")]
    assert row("console")["state"] == "active"


def test_two_modules_declaring_one_name_is_a_conflict(chain):
    result = reserved.reconcile(declared={"a": ["console"], "b": ["console"]}, chain=chain)
    assert result.conflicts == [("console", None, "a and b each declare it")]
    assert row("console")["state"] == "conflict"
    # One of them gone: the other gets it.
    assert reserved.reconcile(declared={"a": ["console"], "b": ["console"]}, gone="b",
                              chain=chain).reserved == [("console", "a")]


def test_a_second_declarer_of_a_reserved_name_leaves_it_with_its_owner(chain):
    reserved.reconcile(declared={"a": ["console"]}, chain=chain)
    result = reserved.reconcile(declared={"a": ["console"], "b": ["console"]}, chain=chain)
    assert result.conflicts == [("console", "b", "a has it")]
    assert (row("console")["state"], row("console")["module"]) == ("active", "a")


@pytest.mark.parametrize("name", ["console@proj-a", "two words", "agent-3"])
def test_a_scoped_or_malformed_declaration_is_refused(chain, name):
    result = reserved.reconcile(declared={"launcher": [name]}, chain=chain)
    assert [c[0] for c in result.conflicts] == [name]
    assert row(name)["state"] == "conflict"
    assert result.reserved == []


class Found:
    """A stand-in for one module the core's scan finds."""

    def __init__(self, name, state, names=()):
        self.name, self.state, self.reserved_names = name, state, names


def scanning(monkeypatch, installs, *found):
    """The core's scan finds `found` and nothing else; the test installed them."""
    monkeypatch.setattr(modules, "scan", lambda: list(found))
    installs.update(f.name for f in found)


def test_a_broken_module_keeps_its_names_and_tokens(chain, store, monkeypatch, installs):
    scanning(monkeypatch, installs, Found("launcher", modules.PRESENT, ("console",)))
    reserved.reconcile(chain=chain)
    before = (row("console")["token_hash"], token_of(store, "launcher", "console"))
    # The launcher is still installed, but its announcement no longer imports.
    scanning(monkeypatch, installs, Found("launcher", modules.BROKEN))
    result = reserved.reconcile(chain=chain)
    assert (result.freed, result.lines) == ([], [])
    r = row("console")
    assert (r["state"], r["module"], r["freed_at"]) == ("active", "launcher", None)
    assert (r["token_hash"], token_of(store, "launcher", "console")) == before
    assert intervals("console")[-1]["released_at"] is None


def test_a_broken_module_keeps_its_names_from_a_second_declarer(chain, monkeypatch, installs):
    scanning(monkeypatch, installs, Found("launcher", modules.PRESENT, ("console",)))
    reserved.reconcile(chain=chain)
    scanning(monkeypatch, installs, Found("launcher", modules.BROKEN),
             Found("pager", modules.PRESENT, ("console",)))
    result = reserved.reconcile(chain=chain)
    assert result.conflicts == [("console", "pager", "launcher has it")]
    assert (row("console")["state"], row("console")["module"]) == ("active", "launcher")


def test_an_absent_or_uninstalled_module_loses_its_names(chain, store, monkeypatch, installs):
    scanning(monkeypatch, installs, Found("launcher", modules.PRESENT, ("console",)))
    reserved.reconcile(chain=chain)
    scanning(monkeypatch, installs, Found("launcher", modules.BROKEN))
    assert reserved.reconcile(gone="launcher", chain=chain).freed == [
        ("console", "launcher")]
    assert token_of(store, "launcher", "console") is None
    scanning(monkeypatch, installs, Found("launcher", modules.PRESENT, ("console",)))
    reserved.reconcile(chain=chain)
    scanning(monkeypatch, installs, Found("launcher", modules.ABSENT))
    assert reserved.reconcile(chain=chain).freed == [("console", "launcher")]
    assert row("console")["freed_at"] is not None


@pytest.mark.parametrize("name", ["operator", "auto"])
def test_a_name_the_daemon_keeps_is_never_reserved_and_gets_no_row(chain, store, name):
    result = reserved.reconcile(declared={"pager": [name]}, chain=chain)
    assert [c[:2] for c in result.conflicts] == [(name, "pager")]
    assert result.lines == [f"pager: {name} isn't reserved: {result.conflicts[0][2]}"]
    assert result.reserved == []
    assert row(name) is None
    assert token_of(store, "pager", name) is None
    (warning,) = reserved.doctor_rows(declared={"pager": [name]}, words={}, chain=chain)
    assert warning.problem == "A module asked to reserve a name that Comms keeps"
    assert warning.fix_command == "moxi doctor"


def test_an_unowned_row_is_adopted_by_the_first_module_that_declares_it(chain, store):
    write("INSERT INTO reserved(name, state, note) VALUES ('console', 'unowned', 'old')")
    assert reserved.reconcile(declared={}, chain=chain).lines == []
    assert row("console")["state"] == "unowned"
    result = reserved.reconcile(declared=LAUNCHER, chain=chain)
    assert result.adopted == [("console", "launcher")]
    r = row("console")
    assert (r["state"], r["module"], r["note"]) == ("active", "launcher", None)
    assert r["token_hash"] == reserved.token_hash(token_of(store, "launcher", "console"))


@pytest.mark.parametrize("stale,problem", [
    (False, "Comms could not read a reserved sender token"),
    (True, "Comms read a stale token for a reserved sender"),
])
def test_a_token_the_chain_cant_read_is_reported_and_never_minted_again(
        chain, store, *, stale, problem):
    reserved.reconcile(declared=LAUNCHER, chain=chain)
    digest = row("console")["token_hash"]
    owner, sid = reserved.owner("launcher"), reserved.secret_id("console")
    if stale:
        store.write_secret(owner, sid, "an-old-token")
    else:
        store.delete_secret(owner, sid)
    (warning,) = reserved.doctor_rows(declared=LAUNCHER, chain=chain)
    assert warning.state == "warn"
    assert warning.detail == "comms can't read the token for console from this process's environment"
    assert warning.problem == problem
    assert warning.fix_command == "moxi comms reserved renew console"
    assert row("console")["token_hash"] == digest
    reserved.renew("console", chain=chain)
    token = token_of(store, "launcher", "console")
    assert row("console")["token_hash"] == reserved.token_hash(token)
    assert reserved.token_rows(chain=chain) == []


def test_renew_removes_a_stale_copy_from_a_later_step(store):
    from test_secrets import FakeKeychain

    fake = FakeKeychain()
    chain = secrets.build(["env", "keychain", "store"], env={}, store=store,
                          keychain=fake)
    reserved.reconcile(declared=LAUNCHER, chain=chain)
    ((service, user), old), = fake.kept.items()
    store.write_secret(reserved.owner("launcher"), reserved.secret_id("console"), "stale")

    result = reserved.renew("console", chain=chain)
    new = fake.kept[(service, user)]
    assert new != old
    assert token_of(store, "launcher", "console") is None
    assert chain.get(reserved.secret_id("console"),
                     owner=reserved.owner("launcher"))["value"] == new
    assert row("console")["token_hash"] == reserved.token_hash(new)
    assert not [line for line in result.lines if "couldn't be reached" in line]


def test_renew_word_removes_a_stale_copy_from_a_later_step(store):
    from test_secrets import FakeKeychain

    fake = FakeKeychain()
    chain = secrets.build(["env", "keychain", "store"], env={}, store=store,
                          keychain=fake)
    words = {"pager": {"digest": "the nightly digest"}}
    reserved.reconcile(declared={}, words=words, chain=chain)
    ((service, user), old), = fake.kept.items()
    store.write_secret(reserved.owner("pager"), scoped.secret_id("digest"), "stale")

    result = reserved.renew_word("digest", chain=chain)
    new = fake.kept[(service, user)]
    assert new != old
    assert store.read_secret(reserved.owner("pager"), scoped.secret_id("digest")) is None
    assert chain.get(scoped.secret_id("digest"),
                     owner=reserved.owner("pager"))["value"] == new
    assert not [line for line in result.lines if "couldn't be reached" in line]


def test_renew_reports_a_step_it_cannot_reach(store):
    import keyring.backends.null

    chain = secrets.build(["env", "keychain", "store"], env={}, store=store,
                          keychain=keyring.backends.null.Keyring())
    reserved.reconcile(declared=LAUNCHER, chain=chain)

    result = reserved.renew("console", chain=chain)
    assert any("console: the keychain step couldn't be reached from here" in line
               for line in result.lines)
    token = token_of(store, "launcher", "console")
    assert token and row("console")["token_hash"] == reserved.token_hash(token)


def test_a_chain_write_that_fails_commits_nothing(store):
    chain = secrets.build(["env"])                  # nothing in it can be written
    result = reserved.reconcile(declared=LAUNCHER, chain=chain)
    assert [f[:2] for f in result.failed] == [("console", "launcher")]
    assert row("console") is None


def test_the_boot_fence_leaves_a_reserved_interval_open(chain):
    from moxi_comms.bindings import BindingHistory

    reserved.reconcile(declared=LAUNCHER, chain=chain)
    history = BindingHistory()
    history.open()
    try:
        assert history.fence() == 0
    finally:
        history.close()
    assert intervals("console")[0]["released_at"] is None


def test_the_listener_is_declared_in_the_core_group():
    from importlib.metadata import entry_points

    (ep,) = [e for e in entry_points(group="moxi.installs") if e.name == "comms"]
    module = ep.load()
    assert module.on_install is reserved.on_install
    assert module.on_uninstall is reserved.on_uninstall


def test_a_real_install_reserves_every_installed_modules_names(whole_workspace, chain,
                                                               monkeypatch, capsys):
    """The listener as a real install runs it, against every module this environment
    installs: each name a module declares is reserved for it, the launcher's `console`
    among them wherever the launcher is installed."""
    wanted = {(name, found.name) for found in modules.scan()
              if found.state == modules.PRESENT for name in found.reserved_names or ()}
    if modules.available("launcher"):
        assert ("console", "launcher") in wanted
    monkeypatch.setattr(reserved, "_chain", lambda c, env: chain)
    reserved.on_install("comms")
    conn = sqlite3.connect(comms_db())
    try:
        active = set(conn.execute("SELECT name, module FROM reserved "
                                  "WHERE state = 'active' AND freed_at IS NULL"))
    finally:
        conn.close()
    assert active == wanted
    words = [f"{module}: the scoped sender word {word} declared"
             for module, declared in scoped.load().words.items() for word in declared]
    assert sorted(capsys.readouterr().out.splitlines()) == sorted(
        [f"{module}: {name} reserved" for name, module in wanted] + words)


def test_reserved_renew_on_the_cli_mints_into_this_process_chain(capsys):
    from moxi import exit as moxi_exit
    from moxi_comms import cli

    store = TokenStore()                    # the configured store, under the tmp home
    reserved.reconcile(declared=LAUNCHER, chain=secrets.from_config())
    old = token_of(store, "launcher", "console")
    write("UPDATE reserved SET token_hash = 'stale' WHERE name = 'console'")
    assert cli.main(["reserved", "renew", "console"]) == moxi_exit.OK
    new = token_of(store, "launcher", "console")
    assert new != old and row("console")["token_hash"] == reserved.token_hash(new)
    assert "a new token for launcher" in capsys.readouterr().out
    assert cli.main(["reserved", "renew", "pager"]) == moxi_exit.REFUSED


def test_the_token_rests_in_the_keychain_when_there_is_one(store):
    from test_secrets import FakeKeychain

    fake = FakeKeychain()
    chain = secrets.build(["env", "keychain", "store"], env={}, store=store,
                          keychain=fake)
    reserved.reconcile(declared=LAUNCHER, chain=chain)
    ((_service, user), token), = fake.kept.items()
    assert user == "launcher:comms/reserved/console"
    assert row("console")["token_hash"] == reserved.token_hash(token)
    assert token_of(store, "launcher", "console") is None
    reserved.reconcile(declared={}, chain=chain)
    assert fake.kept == {}


def test_comms_own_uninstall_revokes_every_tool_token(chain, monkeypatch):
    """A session's token for comms' tools never outlives comms: the uninstall revokes
    every active row in the same store, and leaves a revoked one as it was."""
    reserved.reconcile(declared=LAUNCHER, chain=chain)
    for token_hash, why in (("a" * 64, None), ("b" * 64, None), ("c" * 64, "superseded")):
        write("INSERT INTO mcp_tokens (token_hash, claim_key, identity, adapter, "
              "created_at, revoked_at, revoked_why) VALUES (?, ?, ?, 'codex', "
              "'2026-10-31T00:00:00Z', ?, ?)",
              (token_hash, f"1-{token_hash[0]}", f"{token_hash[0]}@proj-a",
               "2026-10-31T00:00:00Z" if why else None, why))
    monkeypatch.setattr(reserved, "_chain", lambda c, env: chain)
    result = reserved.release_all()
    conn = sqlite3.connect(comms_db())
    try:
        whys = dict(conn.execute("SELECT token_hash, revoked_why FROM mcp_tokens"))
    finally:
        conn.close()
    assert whys == {"a" * 64: "uninstall", "b" * 64: "uninstall", "c" * 64: "superseded"}
    assert "comms: 2 session token(s) for comms' tools revoked" in result.lines
    assert not [line for line in reserved.release_all().lines if "comms' tools" in line]


# --------------------------------------------------------------------------- a program's names

def program_row(chain, name="ticker"):
    reserved.register(name, chain=chain)
    return row(name)


def test_every_row_a_module_declaration_writes_says_module(chain):
    reserved.reconcile(declared={"launcher": ["console", "operator"], "pager": ["pager"],
                                 "herald": ["pager"]}, chain=chain)
    assert (row("console")["state"], row("console")["holder"]) == ("active", "module")
    assert (row("pager")["state"], row("pager")["holder"]) == ("conflict", "module")


def test_reconcile_leaves_a_name_a_program_registered_alone(chain, store):
    before = program_row(chain)
    result = reserved.reconcile(declared=LAUNCHER, chain=chain)
    assert result.freed == [] and "ticker" not in " ".join(result.lines)
    after = row("ticker")
    assert tuple(after) == tuple(before)
    assert (after["state"], after["holder"], after["module"]) == ("active", "program", None)
    assert store.read_secret(reserved.program_owner(), reserved.program_secret_id("ticker"))


@pytest.mark.parametrize("declared", [
    {"launcher": ["ticker"]},
    {"launcher": ["ticker"], "pager": ["ticker"]},
])
def test_a_module_declaring_a_programs_name_gets_a_conflict_line_and_no_write(chain,
                                                                             declared):
    """Each module that declares it gets the line, two at once included, and the row
    stays the program's: active, with its hash, and still refusing mail."""
    before = tuple(program_row(chain))
    result = reserved.reconcile(declared=declared, chain=chain)
    assert sorted(result.lines) == sorted(
        f"{module}: ticker isn't reserved: a program registered it" for module in declared)
    assert tuple(row("ticker")) == before


def test_a_module_declaring_a_programs_name_is_a_doctor_warning(chain):
    program_row(chain)
    rows_ = reserved.doctor_rows(declared={"launcher": ["ticker"]}, chain=chain)
    assert [(r.state, r.detail) for r in rows_] == [
        ("warn", "launcher: ticker isn't reserved: a program registered it")]
    assert rows_[0].problem == "A module asked to reserve a name that is already in use"
    assert rows_[0].fix_command == "moxi doctor"


def test_the_doctor_reports_a_malformed_reserved_name(chain):
    (warning,) = reserved.doctor_rows(declared={"pager": ["two words"]}, words={},
                                      chain=chain)

    assert warning.problem == "A module declared a name that cannot be used as a reserved name"
    assert (warning.name, warning.state) == ("reserved", "warn")
    assert warning.detail == "pager: two words isn't reserved: it isn't a comms name"
    assert warning.fix_words == ("Correct the name in the module's declaration, "
                                 "then run the doctor again")
    assert warning.fix_command == "moxi doctor"


def test_the_doctor_reports_a_reserved_name_declared_by_two_modules(chain):
    declared = {"ledger": ["console"], "pager": ["console"]}
    (warning,) = reserved.doctor_rows(declared=declared, words={}, chain=chain)

    assert warning.problem == "More than one module asked to reserve the same name"
    assert (warning.name, warning.state) == ("reserved", "warn")
    assert warning.detail == "a module: console isn't reserved: ledger and pager each declare it"
    assert warning.fix_words == ("Leave the name in only one module's declaration, "
                                 "then run the doctor again")
    assert warning.fix_command == "moxi doctor"


def test_reserved_names_cannot_be_checked_when_the_store_refuses(monkeypatch):
    from moxi_comms.store import StoreRefused

    def refused(**kwargs):
        raise StoreRefused(comms_db(), "the store could not be opened")

    monkeypatch.setattr(reserved, "reconcile", refused)
    (row,) = reserved.doctor_rows(declared={}, words={})
    assert row.state == "warn"
    assert row.detail == "reserved names weren't checked: the store could not be opened"
    assert row.problem == "Comms could not open its store to check reserved names"
    assert row.fix_command is None


def test_reserving_names_and_words_reports_tokens_it_could_not_write(chain, monkeypatch):
    def refuse_write(*args, **kwargs):
        raise secrets.SecretError("credential storage refused the write")

    monkeypatch.setattr(chain, "put", refuse_write)
    name, word = reserved.doctor_rows(declared=LAUNCHER, words={"pager": {"digest": "x"}},
                                       chain=chain)
    assert (name.state, word.state) == ("fail", "fail")
    assert (
        name.problem == "Comms could not save the token needed to reserve a sender name"
    )
    assert (
        word.problem == "Comms could not save the token needed to set up a scoped sender"
    )
    assert name.fix_command == word.fix_command == "moxi doctor"


def test_comms_own_uninstall_frees_a_programs_name_and_every_send_only_token(
        chain, store, monkeypatch):
    program_row(chain)
    store.write_secret(reserved.program_owner(), reserved.program_secret_id("left"), "x")
    monkeypatch.setattr(reserved, "_chain", lambda c, env: chain)
    monkeypatch.setattr(reserved, "declared_names", lambda gone=None: {})
    result = reserved.release_all()
    assert row("ticker")["freed_at"] is not None and row("ticker")["token_hash"] is None
    assert intervals("ticker")[-1]["released_at"] is not None
    assert store.secret_ids(reserved.program_owner()) == []
    assert "send-only: ticker freed" in result.lines
    assert "send-only: left's leftover token removed" in result.lines


def test_reserved_renew_refuses_a_programs_name(chain, capsys):
    from moxi import exit as moxi_exit
    from moxi_comms import cli

    reserved.register("ticker", chain=secrets.from_config())
    before = row("ticker")["token_hash"]
    with pytest.raises(reserved.Refused, match="moxi comms send-only renew ticker"):
        reserved.renew("ticker", chain=chain)
    assert cli.main(["reserved", "renew", "ticker"]) == moxi_exit.REFUSED
    assert "moxi comms send-only renew ticker" in capsys.readouterr().out
    assert row("ticker")["token_hash"] == before
