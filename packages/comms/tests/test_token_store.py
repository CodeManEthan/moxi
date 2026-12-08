"""The token store: what may rest, where, at what mode, and who may spend it.

The store's door is the declared pair, `read_secret` and `write_secret`. A file
that is not a flat table of strings holds no comms key: a read misses, a write refuses.
"""

from __future__ import annotations

import os
import stat
import tomllib

import pytest
from conftest import POSIX_MODES, WINDOWS_ACL, widen_to_everyone

from moxi_comms.paths import tokens_dir
from moxi_comms.tokens import (NOT_A_MAP, OPERATOR_SECRET_ID, TOKEN_STORE_ENV, TokenStore,
                               TokenStoreError, owner_for_role)

POSTING_KEY = OPERATOR_SECRET_ID


# --------------------------------------------------------------------- the location

def test_the_default_location_is_the_device_keyed_state_root():
    """STATE, not DATA: a stored credential is a device credential and DATA is the sync
    surface."""
    assert TokenStore(env={}).root == tokens_dir()
    assert "state" in str(tokens_dir())


def test_the_explicit_override_beats_the_default_state_path(tmp_path):
    """`MOXI_COMMS_HOME` collapses every root, so an alternate-home recipe needs a
    deliberate way to still name the operator's real store."""
    store = TokenStore(env={TOKEN_STORE_ENV: str(tmp_path / "elsewhere")})
    assert store.root == tmp_path / "elsewhere"

    store.write_secret(owner_for_role("operator"), POSTING_KEY, "OPERATOR-TOKEN")
    assert (tmp_path / "elsewhere" / "operator").exists()
    assert not tokens_dir().exists()


def test_the_holder_file_names(profile):
    store = TokenStore(profile)
    assert store.path_for(owner_for_role("daemon")) == profile / "daemon"
    assert store.path_for(owner_for_role("reader")) == profile / "daemon"   # one holder
    assert store.path_for(owner_for_role("operator")) == profile / "operator"


def test_a_role_that_is_still_unknown_has_no_store_path_at_all(profile):
    """The role set is closed by construction, not by a list somewhere: an unknown role
    gets an owner with no PARTS, and the refusal happens where the path is computed. The
    message is the generic no-owner one -- there is no role-specific error to extend, and
    a box adding a role names it in `[credentials] roles` (test_roles.py)."""
    store = TokenStore(profile)
    unknown = owner_for_role("stenographer")
    assert unknown.parts == () and unknown.role == "stenographer"
    with pytest.raises(TokenStoreError) as e:
        store.path_for(unknown)
    assert "no owner" in str(e.value)
    assert "stenographer" not in str(e.value)


def test_the_stores_door_is_the_declared_pair():
    assert callable(TokenStore.read_secret) and callable(TokenStore.write_secret)
    assert not hasattr(TokenStore, "read") and not hasattr(TokenStore, "write")


# --------------------------------------------------------------------- permissions

@POSIX_MODES
def test_the_store_is_written_0600_in_a_0700_dir(profile):
    store = TokenStore(profile / "tokens")
    path = store.write_secret(owner_for_role("operator"), POSTING_KEY, "OPERATOR-TOKEN")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(store.root.stat().st_mode) == 0o700


@POSIX_MODES
def test_a_loose_file_is_refused_not_warned_about(profile):
    """Decided here: 0600 is the whole mechanism. A store that reads a
    world-readable credential anyway has a comment where its rule was."""
    store = TokenStore(profile)
    owner = owner_for_role("operator")
    path = store.write_secret(owner, POSTING_KEY, "OPERATOR-TOKEN")
    os.chmod(path, 0o644)
    with pytest.raises(TokenStoreError) as e:
        store.read_secret(owner, POSTING_KEY)
    assert "0600" in str(e.value)
    assert str(path) not in str(e.value)      # the path goes to the log, not to an agent


@POSIX_MODES
def test_a_loose_store_dir_is_refused_too(profile):
    store = TokenStore(profile / "tokens")
    owner = owner_for_role("operator")
    store.write_secret(owner, POSTING_KEY, "OPERATOR-TOKEN")
    os.chmod(store.root, 0o755)
    with pytest.raises(TokenStoreError):
        store.read_secret(owner, POSTING_KEY)


@pytest.fixture
def empty_root(tmp_path):
    """An empty directory of the test's own, for a store that must write nothing:
    `tmp_path` also holds the test fence's HOME."""
    root = tmp_path / "store"
    root.mkdir()
    return root


# --------------------------------------------------------------------- the fences

def test_the_provisioner_role_cannot_even_have_a_file_written_for_it(empty_root):
    with pytest.raises(TokenStoreError) as e:
        TokenStore(empty_root).write_secret(owner_for_role("provisioner"), POSTING_KEY,
                                            "MASTER-ISH")
    assert "crown-jewel" in str(e.value)
    assert not any(empty_root.rglob("*"))


def test_the_provisioner_is_refused_by_the_declared_read_too(empty_root):
    with pytest.raises(TokenStoreError) as e:
        TokenStore(empty_root).read_secret(owner_for_role("provisioner"), POSTING_KEY)
    assert "crown-jewel" in str(e.value)
    assert not any(empty_root.rglob("*"))


# ------------------------------------------------------------ the map and the pair
#
# The holder file is a flat TOML map, and every value goes in and out through
# `read_secret` / `write_secret`.

@POSIX_MODES
def test_read_secret_and_write_secret_round_trip_at_0600_in_0700(profile):
    """The declared pair, both halves, with the 0600/0700 modes."""
    store = TokenStore(profile / "tokens")
    owner = owner_for_role("operator")
    path = store.write_secret(owner, POSTING_KEY, "POSTING-TOKEN-0001")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(store.root.stat().st_mode) == 0o700
    assert store.read_secret(owner, POSTING_KEY) == "POSTING-TOKEN-0001"
    assert tomllib.loads(path.read_text()) == {POSTING_KEY: "POSTING-TOKEN-0001"}
    assert store.secret_ids(owner) == [POSTING_KEY]
    assert store.read_secret(owner, "comms/operator/other") is None


def test_one_key_is_written_without_disturbing_the_others(profile):
    store = TokenStore(profile)
    owner = owner_for_role("operator")
    store.write_secret(owner, "ANTHROPIC_API_KEY", "ROLE-CREDENTIAL")
    store.write_secret(owner, POSTING_KEY, "NAMES-TOKEN")
    store.write_secret(owner, POSTING_KEY, "NAMES-TOKEN-ROTATED")
    assert store.read_secret(owner, "ANTHROPIC_API_KEY") == "ROLE-CREDENTIAL"
    assert store.read_secret(owner, POSTING_KEY) == "NAMES-TOKEN-ROTATED"
    assert store.secret_ids(owner) == ["ANTHROPIC_API_KEY", POSTING_KEY]


def test_the_emitter_escapes_a_value_that_looks_like_toml(profile):
    """The stdlib reads TOML and does not write it, so the emitter is ours: a value with
    a quote, a backslash, an `=` and a newline in it comes back byte for byte."""
    nasty = 'a"b\\c=d\ne\tf'
    store = TokenStore(profile)
    owner = owner_for_role("operator")
    store.write_secret(owner, 'weird"key\\here', nasty)
    assert store.read_secret(owner, 'weird"key\\here') == nasty.strip()
    assert tomllib.loads(store.path_for(owner).read_text()) == {
        'weird"key\\here': nasty.strip()}


def test_the_declared_pair_refuses_an_empty_value_and_an_unprintable_key(empty_root):
    store = TokenStore(empty_root)
    with pytest.raises(TokenStoreError):
        store.write_secret(owner_for_role("operator"), POSTING_KEY, "   ")
    with pytest.raises(TokenStoreError):
        store.write_secret(owner_for_role("operator"), "two\nlines", "TOK")
    with pytest.raises(TokenStoreError):
        store.read_secret(owner_for_role("operator"), "")
    assert not any(empty_root.rglob("*"))


@POSIX_MODES
def test_a_loose_file_is_refused_by_every_half_of_the_boundary(profile):
    """0600 is the whole mechanism, so the pair and the key-level question refuse
    alike."""
    store = TokenStore(profile)
    owner = owner_for_role("operator")
    path = store.write_secret(owner, POSTING_KEY, "POSTING-TOKEN-0001")
    os.chmod(path, 0o644)
    for call in (lambda: store.read_secret(owner, POSTING_KEY),
                 lambda: store.secret_ids(owner),
                 lambda: store.write_secret(owner, POSTING_KEY, "NEXT")):
        with pytest.raises(TokenStoreError) as e:
            call()
        assert "0600" in str(e.value)
        assert str(path) not in str(e.value)


@pytest.mark.parametrize("bare", ["0.credential.machine:token", "0.abc=.def:ghi",
                                  "aGVsbG8=", "a=b", "x = 3"])
def test_a_file_that_is_not_a_flat_table_of_strings_holds_no_key_and_is_left_alone(
        profile, bare):
    """A bare token (what an older install's paste verb wrote) or any other shape is not
    the map this store writes: it holds no comms key, so a read misses; a write
    refuses it with `NOT_A_MAP`, naming no path, and never overwrites
    it."""
    from moxi import files

    store = TokenStore(profile)
    owner = owner_for_role("operator")
    path = profile / "operator"
    files.private_dir(profile)
    path.write_text(bare + "\n")
    os.chmod(path, 0o600)
    assert store.read_secret(owner, POSTING_KEY) is None
    assert store.secret_ids(owner) == []
    with pytest.raises(TokenStoreError) as e:
        store.write_secret(owner, POSTING_KEY, "NEXT")
    assert str(e.value) == NOT_A_MAP and str(path) not in str(e.value)
    assert path.read_text() == bare + "\n"


# --------------------------------------------------------------------- privacy, every system

def test_the_store_makes_its_folders_private_on_every_system(profile):
    """The core's `private_dir` makes the root and the holder's folder: 0700 on POSIX,
    an access list of this user alone on Windows; the file inherits it there."""
    from moxi import files

    store = TokenStore(profile / "tokens")
    path = store.write_secret(owner_for_role("operator"), POSTING_KEY, "OPERATOR-TOKEN")
    assert files.is_private(store.root)
    assert files.is_private(path.parent)
    assert files.is_private(path)
    assert store.read_secret(owner_for_role("operator"), POSTING_KEY) == "OPERATOR-TOKEN"


def test_a_store_outside_the_profile_is_read_when_it_is_private(tmp_path, monkeypatch):
    """Where the store sits is not the rule: who owns it and who its list admits are. A
    store on another drive, or under no profile at all, is read."""
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "elsewhere"))
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    store = TokenStore(tmp_path / "store")
    store.write_secret(owner_for_role("operator"), POSTING_KEY, "OPERATOR-TOKEN")
    assert store.read_secret(owner_for_role("operator"), POSTING_KEY) == "OPERATOR-TOKEN"


def test_a_store_reached_through_a_link_is_made_private_where_it_leads(tmp_path,
                                                                      needs_symlinks):
    from moxi import files

    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "tokens").symlink_to(outside, target_is_directory=True)
    store = TokenStore(tmp_path / "tokens")
    store.write_secret(owner_for_role("operator"), POSTING_KEY, "OPERATOR-TOKEN")
    assert files.is_private(outside)
    assert store.read_secret(owner_for_role("operator"), POSTING_KEY) == "OPERATOR-TOKEN"


@POSIX_MODES
def test_a_store_another_account_owns_is_refused_even_at_0600(profile, monkeypatch):
    """The owner half of the rule, new on Linux and macOS: modes alone don't make a file
    this user's."""
    store = TokenStore(profile / "tokens")
    owner = owner_for_role("operator")
    path = store.write_secret(owner, POSTING_KEY, "OPERATOR-TOKEN")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    uid = os.getuid()
    monkeypatch.setattr(os, "getuid", lambda: uid + 1)
    with pytest.raises(TokenStoreError) as e:
        store.read_secret(owner, POSTING_KEY)
    assert str(path) not in str(e.value)


@WINDOWS_ACL
def test_on_windows_a_widened_file_is_refused_by_every_half_of_the_boundary(profile):
    """The twin of the loose-file tests: a holder file whose own access list admits
    everyone, in a private folder, is refused by the read, the key-level question and
    the write alike, naming no path."""
    from moxi import files

    store = TokenStore(profile / "tokens")
    owner = owner_for_role("operator")
    path = store.write_secret(owner, POSTING_KEY, "POSTING-TOKEN-0001")
    widen_to_everyone(path)
    assert files.is_private(path.parent) and not files.is_private(path)
    for call in (lambda: store.read_secret(owner, POSTING_KEY),
                 lambda: store.secret_ids(owner),
                 lambda: store.write_secret(owner, POSTING_KEY, "NEXT")):
        with pytest.raises(TokenStoreError) as e:
            call()
        assert "another account" in str(e.value)
        assert str(path) not in str(e.value)
    assert tomllib.loads(path.read_text()) == {POSTING_KEY: "POSTING-TOKEN-0001"}


@pytest.mark.skipif(os.name != "nt", reason="the access list is Windows's (icacls)")
def test_on_windows_a_widened_store_folder_is_refused(profile):
    """A folder in the profile whose list is widened to everyone is not private, though
    it sits where the old path rule trusted it."""
    import subprocess

    store = TokenStore(profile / "tokens")
    owner = owner_for_role("operator")
    path = store.write_secret(owner, POSTING_KEY, "OPERATOR-TOKEN")
    subprocess.run(["icacls", str(store.root), "/grant", "*S-1-1-0:(OI)(CI)R"],
                   check=True, capture_output=True)
    with pytest.raises(TokenStoreError) as e:
        store.read_secret(owner, POSTING_KEY)
    assert "another account" in str(e.value) and str(path) not in str(e.value)


def test_no_private_folder_is_made_by_a_mode_or_a_chmod():
    """Every folder comms makes to hold private data goes through the core's
    `private_dir`; a `mkdir(mode=...)` or a folder `chmod` to 0700 would leave Windows
    with whatever list the parent passes down."""
    import re
    from pathlib import Path

    import moxi_comms

    src = Path(moxi_comms.__file__).parent
    bad = re.compile(r"mkdir\([^)]*mode=|chmod\([^)]*(0o700|DIR_MODE)")
    left = [f"{py.relative_to(src)}:{n}" for py in sorted(src.rglob("*.py"))
            for n, line in enumerate(py.read_text(encoding="utf-8").splitlines(), 1)
            if bad.search(line)]
    assert left == []
