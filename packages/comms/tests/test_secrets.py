"""The resolver chain: one door to a credential, two places to look behind it.

What this file pins is the chain's whole contract: the declared order, a miss falling
through and a break staying loud, the KEY the env step looks under, the holder the store
step is keyed by, the one sentence an agent reads when nothing holds the secret, and the
config that declares all of it.

Moxi's comms has three steps, `env`, `keychain` and `store`, and no other. The keychain
step runs from the account's default comms home or the moved home named in config. A
chain that asks for another step is refused at config load, with the steps there are.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from types import SimpleNamespace

import keyring.backend
import keyring.errors
import pytest
from conftest import POSIX_MODES, WINDOWS_ACL, widen_to_everyone, write_config

from moxi_comms import config, paths, secrets
from moxi_comms.record import RecordError
from moxi_comms.sender import operator_credential
from moxi_comms.tokens import OPERATOR_SECRET_ID, TokenStore, owner_for_role

SECRET_ID = OPERATOR_SECRET_ID
OWNER = owner_for_role("operator")


# --------------------------------------------------------------------------- the order

def test_env_beats_store_and_a_miss_falls_through_to_the_next(profile):
    """The declared order, proved by taking one step away. A step that does not hold the
    secret is a MISS and the next one answers; nothing is retried and nothing is
    reordered."""
    store = TokenStore(profile / "tokens")
    store.write_secret(OWNER, SECRET_ID, "FROM-THE-STORE")
    env = {secrets.env_key(SECRET_ID): "FROM-THE-ENVIRONMENT"}

    chain = secrets.build(secrets.DEFAULT_CHAIN, env=env, store=store)
    assert chain.names == ("env", "keychain", "store")
    assert chain.get(SECRET_ID, owner=OWNER)["value"] == "FROM-THE-ENVIRONMENT"

    fell = secrets.build(secrets.DEFAULT_CHAIN, env={}, store=store)
    assert fell.get(SECRET_ID, owner=OWNER)["value"] == "FROM-THE-STORE"

    reordered = secrets.build(["store", "env"], env=env, store=store)
    assert reordered.get(SECRET_ID, owner=OWNER)["value"] == "FROM-THE-STORE"


def test_the_env_step_looks_under_the_stated_key(tmp_path):
    """The env step: `MOXI_COMMS_SECRET_<KEY>`, the id upper-cased with every run of
    non-alphanumerics folded to one underscore. Stated in `env_key` and pinned here, so a
    box's config and its shell agree about the name."""
    assert secrets.env_key(SECRET_ID) == "MOXI_COMMS_SECRET_COMMS_OPERATOR_TOKEN"
    assert secrets.env_key("ANTHROPIC_API_KEY") == "MOXI_COMMS_SECRET_ANTHROPIC_API_KEY"
    assert secrets.env_key("1a2b3c4d-5e6f") == "MOXI_COMMS_SECRET_1A2B3C4D_5E6F"

    chain = secrets.build(["env"], env={"MOXI_COMMS_SECRET_ANTHROPIC_API_KEY": "sk-x"})
    got = chain.get("ANTHROPIC_API_KEY")
    assert got == {"value": "sk-x", "note": ""}


def test_a_store_hit_is_keyed_by_the_holder_and_carries_no_note(profile):
    """The store step is the custody store's DECLARED READ and the store is a flat map,
    so a hit has an empty note. A lookup with no holder cannot be keyed at all and is a
    miss, never another holder's file."""
    store = TokenStore(profile / "tokens")
    store.write_secret(OWNER, SECRET_ID, "STORED-TOKEN")
    chain = secrets.build(["store"], env={}, store=store)

    assert chain.get(SECRET_ID, owner=OWNER) == {"value": "STORED-TOKEN", "note": ""}
    with pytest.raises(secrets.SecretNotFound):
        chain.get(SECRET_ID)                         # no owner: nothing to key on
    with pytest.raises(secrets.SecretNotFound):
        chain.get(SECRET_ID, owner=owner_for_role("daemon"))


# --------------------------------------------------------------- a break is not a miss

@POSIX_MODES
def test_a_store_that_cannot_be_read_is_loud_and_names_the_step(profile):
    """"the credential is not here" and "I could not tell whether it is here" are
    different sentences, and only one of them may be answered by the next step. A holder
    file the rest of the box can read is the store's own refusal (0600 is the whole
    mechanism), so the chain stops on it instead of shrugging and asking the next step."""
    store = TokenStore(profile / "tokens")
    path = store.write_secret(OWNER, SECRET_ID, "STORED-TOKEN")
    os.chmod(path, 0o644)
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    env = {secrets.env_key(SECRET_ID): "FROM-THE-ENVIRONMENT"}

    chain = secrets.build(["store", "env"], env=env, store=store)
    with pytest.raises(secrets.SecretStepFailed) as e:
        chain.get(SECRET_ID, owner=OWNER)
    assert "token store step failed" in str(e.value)
    assert "FROM-THE-ENVIRONMENT" not in str(e.value)


@WINDOWS_ACL
def test_on_windows_a_widened_holder_file_is_loud_and_names_the_step(profile):
    """The twin of the 0644 test: a holder file whose access list admits everyone is
    the store's own refusal, so the chain stops on it."""
    from moxi import files

    store = TokenStore(profile / "tokens")
    path = store.write_secret(OWNER, SECRET_ID, "STORED-TOKEN")
    widen_to_everyone(path)
    assert not files.is_private(path)
    env = {secrets.env_key(SECRET_ID): "FROM-THE-ENVIRONMENT"}

    chain = secrets.build(["store", "env"], env=env, store=store)
    with pytest.raises(secrets.SecretStepFailed) as e:
        chain.get(SECRET_ID, owner=OWNER)
    assert "token store step failed" in str(e.value)
    assert "FROM-THE-ENVIRONMENT" not in str(e.value)


# --------------------------------------------------------------------------- the miss

def test_the_all_miss_error_names_the_steps_tried_and_the_holder(profile):
    """One sentence, in the caller's language (the send verb prints it): which steps were
    tried, in order, and WHOSE credential was being looked for. No path, no key, no
    value."""
    chain = secrets.build(["env", "store"], env={}, store=profile / "tokens")
    with pytest.raises(RecordError) as e:            # SecretNotFound IS a RecordError
        chain.get(SECRET_ID, owner=OWNER)
    said = str(e.value)
    assert f"cannot resolve the posting credential {SECRET_ID}" in said
    assert "the environment (MOXI_COMMS_SECRET_COMMS_OPERATOR_TOKEN)" in said
    assert "the holder's token store" in said
    assert "operator" in said                              # the holder
    assert "ask the operator" in said


def test_an_env_only_chain_says_nothing_beyond_its_steps_was_tried():
    chain = secrets.build(["env"], env={})
    with pytest.raises(secrets.SecretNotFound) as e:
        chain.get(SECRET_ID, owner=OWNER)
    assert "Nothing was attempted beyond those steps." in str(e.value)
    assert "token store" not in str(e.value)


# --------------------------------------------------------- the steps are env and store

def test_the_steps_are_exactly_env_keychain_and_store():
    """The package has three steps; a chain naming any other is refused."""
    assert secrets.STEPS == ("env", "keychain", "store")
    with pytest.raises(secrets.SecretError, match="unknown secret resolver 'vault'"):
        secrets.build(["env", "store", "vault"])


CHILD_DEFAULT = """
import sys

from moxi_comms import config, secrets, tokens

store_root, secret_id = sys.argv[1:3]
cfg = config.load()
assert list(cfg.credentials.chain) == ["env", "keychain", "store"], cfg.credentials.chain
got = secrets.from_config(cfg, env={}, store=store_root).get(
    secret_id, owner=tokens.owner_for_role("operator"))
assert got == {"value": "STORED-TOKEN", "note": ""}, got
print("ok")
"""


def test_a_box_with_no_table_resolves_env_then_store_in_a_fresh_process(profile):
    """In a fresh interpreter under the test's tmp roots, with no usable keychain: a box
    with no config file loads its defaults, builds `env, keychain, store` and resolves a
    real credential from the store."""
    TokenStore(profile / "tokens").write_secret(OWNER, SECRET_ID, "STORED-TOKEN")
    out = subprocess.run([sys.executable, "-c", CHILD_DEFAULT, str(profile / "tokens"),
                          SECRET_ID], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"


# --------------------------------------------------------------------------- the config

def test_the_chain_is_declared_in_the_config_and_defaults_to_env_then_store():
    """Absent means `env, store`; a box that wants one step writes the line."""
    assert secrets.default_chain() == ("env", "keychain", "store")
    assert config.load().credentials.chain == ("env", "keychain", "store")
    assert config.CredentialsConfig().chain == ("env", "keychain", "store")
    assert secrets.build(env={}).names == ("env", "keychain", "store")

    write_config(None, '[credentials]\nchain = ["store"]\n')
    assert config.load().credentials.chain == ("store",)
    assert secrets.from_config(config.load()).names == ("store",)


def test_config_refuses_a_step_name_that_is_not_a_resolver():
    """A typo fails the box's first read of its own config, not the first send of the
    day; so does a step this package does not have."""
    for step in ("vault", "keyring", "secrets"):
        write_config(None, f'[credentials]\nchain = ["env", "{step}"]\n')
        with pytest.raises(config.ConfigError) as e:
            config.load()
        assert f"'{step}'" in str(e.value)
        assert "env, keychain, store" in str(e.value)

    write_config(None, '[credentials]\nchain = []\n')
    with pytest.raises(config.ConfigError, match="empty"):
        config.load()

    write_config(None, '[credentials]\nchain = "env"\n')
    with pytest.raises(config.ConfigError):
        config.load()

    with pytest.raises(secrets.SecretError, match="unknown secret resolver"):
        secrets.build(["env", "vault"])


def test_the_secrets_table_may_not_hold_a_token_like_every_other_table():
    """`refuse_secrets` walks `[secrets]` with the rest of the file: the table declares
    WHERE credentials come from and never what they are."""
    write_config(None, '[credentials]\nchain = ["store"]\nwebhook_url = "https://example/x/y"\n')
    with pytest.raises(config.ConfigError, match="looks like a secret"):
        config.load()

    write_config(None, '[credentials]\naccess_token = "T"\n')
    with pytest.raises(config.ConfigError, match="looks like a secret"):
        config.load()


# ------------------------------------------------------------------- through the backends

def test_the_operator_credential_reads_the_store_through_the_default_chain(profile):
    from moxi_comms import directory

    db = directory.init(profile / "directory.db")
    db.execute("INSERT INTO rooms VALUES ('names', '#names', 'names', '2026-01-01')")
    db.commit()
    store = TokenStore(profile / "tokens")
    store.write_secret(OWNER, SECRET_ID, "STORED-TOKEN")
    try:
        assert operator_credential(db, store=store, env=os.environ) == \
            ("STORED-TOKEN", "names")
    finally:
        db.close()


def test_the_operator_credential_takes_the_env_step_first(profile):
    from moxi_comms import directory

    db = directory.init(profile / "directory.db")
    db.execute("INSERT INTO rooms VALUES ('names', '#names', 'names', '2026-01-01')")
    db.commit()
    env = dict(os.environ, **{secrets.env_key(SECRET_ID): "ENV-TOKEN"})
    try:
        assert operator_credential(db, store=TokenStore(profile / "tokens"), env=env) == \
            ("ENV-TOKEN", "names")
    finally:
        db.close()


def test_the_operator_credential_store_only_chain_ignores_the_env(profile):
    from moxi_comms import directory

    write_config(None, '[credentials]\nchain = ["store"]\n')
    db = directory.init(profile / "directory.db")
    db.execute("INSERT INTO rooms VALUES ('names', '#names', 'names', '2026-01-01')")
    db.commit()
    store = TokenStore(profile / "tokens")
    store.write_secret(OWNER, SECRET_ID, "STORED-TOKEN")
    env = dict(os.environ, **{secrets.env_key(SECRET_ID): "ENV-TOKEN"})
    try:
        assert operator_credential(db, store=store, env=env) == ("STORED-TOKEN", "names")
    finally:
        db.close()


def test_every_step_returns_one_json_shape(profile):
    """One shape for every step: `{"value", "note"}`. Pinned so a later step (a keyring,
    a client's own store) cannot quietly return something else and break the poster's
    rebuild."""
    store = TokenStore(profile / "tokens")
    store.write_secret(OWNER, SECRET_ID, "STORED-TOKEN")
    for chain in (secrets.build(["env"], env={secrets.env_key(SECRET_ID): "E"}),
                  secrets.build(["store"], env={}, store=store)):
        got = chain.get(SECRET_ID, owner=OWNER)
        assert sorted(got) == ["note", "value"], got
        assert isinstance(json.dumps(got), str)


# --------------------------------------------------------------------------- the keychain

class FakeKeychain(keyring.backend.KeyringBackend):
    """A keyring backend held in memory: never the user's own keychain."""

    priority = 1

    def __init__(self):
        super().__init__()
        self.kept = {}

    def get_password(self, service, username):
        return self.kept.get((service, username))

    def set_password(self, service, username, password):
        self.kept[(service, username)] = password

    def delete_password(self, service, username):
        self.kept.pop((service, username))


class BrokenKeychain(FakeKeychain):
    def get_password(self, service, username):
        raise keyring.errors.KeyringError("the keychain is locked")


class LockedKeychain(FakeKeychain):
    def get_password(self, service, username):
        raise keyring.errors.KeyringLocked("the collection is locked")


class ObservedKeychain(FakeKeychain):
    """The fake backend with each attempted operation counted."""

    def __init__(self):
        super().__init__()
        self.reads = self.writes = self.removes = 0

    def get_password(self, service, username):
        self.reads += 1
        return super().get_password(service, username)

    def set_password(self, service, username, password):
        self.writes += 1
        return super().set_password(service, username, password)

    def delete_password(self, service, username):
        self.removes += 1
        return super().delete_password(service, username)


def account_env(monkeypatch, tmp_path):
    """An explicit environment placed at the patched account home."""
    home = tmp_path / "account"
    if os.name == "nt":
        return {"USERPROFILE": str(home)}
    monkeypatch.setattr(secrets, "_account_home", lambda: str(home))
    return {"HOME": str(home)}


def test_the_account_default_home_keeps_the_keychain(profile, monkeypatch, tmp_path):
    env = account_env(monkeypatch, tmp_path)
    fake = ObservedKeychain()
    chain = secrets.build(secrets.DEFAULT_CHAIN, env=env, store=profile / "tokens",
                          keychain=fake)

    assert secrets.is_default_comms_home(env)
    assert chain.names == ("env", "keychain", "store")
    assert chain.skipped == ()
    assert chain.put(SECRET_ID, "DEFAULT", owner=OWNER) == "keychain"
    assert chain.get(SECRET_ID, owner=OWNER)["value"] == "DEFAULT"
    assert (fake.writes, fake.reads) == (1, 1)


def test_the_account_default_home_ignores_another_keychain_home(
        profile, monkeypatch, tmp_path):
    env = account_env(monkeypatch, tmp_path)
    fake = ObservedKeychain()
    chain = secrets.build(
        secrets.DEFAULT_CHAIN, env=env, store=profile / "tokens", keychain=fake,
        keychain_home=str(tmp_path / "another-home"))

    assert secrets.is_default_comms_home(env)
    assert chain.names == ("env", "keychain", "store")
    assert chain.skipped == ()
    assert chain.put(SECRET_ID, "DEFAULT", owner=OWNER) == "keychain"
    assert fake.writes == 1


@pytest.mark.parametrize("variable", [
    "MOXI_COMMS_HOME",
    "MOXI_HOME",
    pytest.param("XDG_STATE_HOME", marks=pytest.mark.skipif(
        os.name == "nt", reason="XDG_STATE_HOME does not place Windows roots")),
    pytest.param("HOME", marks=pytest.mark.skipif(
        os.name == "nt", reason="HOME does not place Windows roots")),
    pytest.param("WIN_PD_OVERRIDE_LOCAL_APPDATA", marks=pytest.mark.skipif(
        os.name != "nt", reason="WIN_PD_OVERRIDE_LOCAL_APPDATA is Windows-only")),
])
def test_a_moved_comms_home_skips_the_keychain(
        variable, profile, monkeypatch, tmp_path):
    env = account_env(monkeypatch, tmp_path)
    env[variable] = str(tmp_path / variable.lower())
    fake = ObservedKeychain()
    fake.kept[(secrets.KEYCHAIN_SERVICE, f"{OWNER}:{SECRET_ID}")] = "KEYCHAIN"
    store = TokenStore(profile / "tokens")
    chain = secrets.build(secrets.DEFAULT_CHAIN, env=env, store=store, keychain=fake)

    assert not secrets.is_default_comms_home(env)
    assert chain.names == ("env", "store")
    assert len(chain.skipped) == 1 and chain.skipped[0].name == "keychain"
    reason = f"this comms home is not the account's default: {paths.state_dir(env)}"
    assert chain.skipped[0].reason == reason
    assert chain.describe_steps() == f"env, keychain (skipped: {reason}), store"
    assert chain.put(SECRET_ID, "STORE", owner=OWNER) == "store"
    assert chain.get(SECRET_ID, owner=OWNER)["value"] == "STORE"
    assert chain.delete(SECRET_ID, owner=OWNER) == ["store"]
    assert (fake.reads, fake.writes, fake.removes) == (0, 0, 0)


def test_a_moved_comms_home_named_by_keychain_home_keeps_the_keychain(
        profile, monkeypatch, tmp_path):
    env = account_env(monkeypatch, tmp_path)
    env["MOXI_COMMS_HOME"] = str(tmp_path / "moved")
    fake = ObservedKeychain()
    state_dir = paths.state_dir(env)
    chain = secrets.build(
        secrets.DEFAULT_CHAIN, env=env, store=profile / "tokens", keychain=fake,
        keychain_home=str(state_dir))

    assert not secrets.is_default_comms_home(env)
    assert chain.names == ("env", "keychain", "store")
    assert chain.skipped == ()
    assert chain.put(SECRET_ID, "MOVED", owner=OWNER) == "keychain"
    assert fake.writes == 1


def test_a_moved_comms_home_skips_a_keychain_home_that_names_another_dir(
        profile, monkeypatch, tmp_path):
    env = account_env(monkeypatch, tmp_path)
    env["MOXI_COMMS_HOME"] = str(tmp_path / "moved")
    fake = ObservedKeychain()
    another_home = tmp_path / "another-home"
    chain = secrets.build(
        secrets.DEFAULT_CHAIN, env=env, store=profile / "tokens", keychain=fake,
        keychain_home=str(another_home))

    assert chain.names == ("env", "store")
    assert len(chain.skipped) == 1 and chain.skipped[0].name == "keychain"
    reason = chain.skipped[0].reason
    assert str(paths.state_dir(env).resolve()) in reason
    assert str(another_home.resolve()) in reason
    assert "keychain_home names another folder" in reason
    assert chain.put(SECRET_ID, "STORE", owner=OWNER) == "store"
    assert fake.writes == 0


def test_from_config_passes_keychain_home(monkeypatch, tmp_path):
    keychain_home = tmp_path / "moved" / "state" / "comms"
    write_config(None, f"[credentials]\nkeychain_home = {json.dumps(str(keychain_home))}\n")
    seen = {}
    sentinel = object()

    def capture(names, **kwargs):
        seen["names"] = names
        seen.update(kwargs)
        return sentinel

    monkeypatch.setattr(secrets, "build", capture)
    assert secrets.from_config(config.load(), env={}) is sentinel
    assert seen["keychain_home"] == str(keychain_home)


@pytest.mark.skipif(os.name == "nt", reason="Windows does not use the POSIX user database")
def test_no_user_database_entry_trusts_only_an_unmoved_env(monkeypatch, tmp_path):
    monkeypatch.setattr(secrets, "_account_home", lambda: None)
    assert secrets.is_default_comms_home({})
    assert not secrets.is_default_comms_home({"MOXI_HOME": str(tmp_path / "scratch")})


def test_the_keychain_step_reads_and_writes_the_keychain_before_the_store(profile):
    store = TokenStore(profile / "tokens")
    fake = FakeKeychain()
    chain = secrets.build(secrets.DEFAULT_CHAIN, env={}, store=store, keychain=fake)
    assert chain.put(SECRET_ID, "IN-THE-KEYCHAIN", owner=OWNER) == "keychain"
    assert fake.kept == {(secrets.KEYCHAIN_SERVICE, f"{OWNER}:{SECRET_ID}"):
                         "IN-THE-KEYCHAIN"}
    assert store.read_secret(OWNER, SECRET_ID) is None
    assert chain.get(SECRET_ID, owner=OWNER)["value"] == "IN-THE-KEYCHAIN"
    assert chain.delete(SECRET_ID, owner=OWNER) == ["keychain"]
    assert fake.kept == {}


def test_a_keychain_with_no_usable_backend_is_a_miss_and_writes_go_to_the_store(profile):
    import keyring.backends.fail
    import keyring.backends.null

    store = TokenStore(profile / "tokens")
    for backend in (None, keyring.backends.null.Keyring(), keyring.backends.fail.Keyring()):
        chain = secrets.build(secrets.DEFAULT_CHAIN, env={}, store=store, keychain=backend)
        assert chain.put(SECRET_ID, "IN-THE-STORE", owner=OWNER) == "store"
        assert chain.get(SECRET_ID, owner=OWNER)["value"] == "IN-THE-STORE"
        assert chain.delete(SECRET_ID, owner=OWNER) == ["store"]


def test_a_keychain_backend_that_raises_is_a_failure_naming_the_step(profile):
    store = TokenStore(profile / "tokens")
    store.write_secret(OWNER, SECRET_ID, "IN-THE-STORE")
    chain = secrets.build(secrets.DEFAULT_CHAIN, env={}, store=store,
                          keychain=BrokenKeychain())
    with pytest.raises(secrets.SecretStepFailed, match="the keychain step failed"):
        chain.get(SECRET_ID, owner=OWNER)


@pytest.mark.parametrize(("platform", "hint"), [
    ("darwin", "run `security unlock-keychain`"),
    ("linux", "unlock the desktop keyring that holds the Secret Service collection"),
])
def test_a_locked_keychain_says_how_to_unlock_it(profile, monkeypatch, platform, hint):
    monkeypatch.setattr(secrets.sys, "platform", platform)
    chain = secrets.build(secrets.DEFAULT_CHAIN, env={}, store=TokenStore(profile / "tokens"),
                          keychain=LockedKeychain())
    with pytest.raises(secrets.SecretStepFailed) as raised:
        chain.get(SECRET_ID, owner=OWNER)
    assert "the keychain step failed (KeyringLocked: the collection is locked)." in str(
        raised.value)
    assert hint in str(raised.value)


@pytest.mark.parametrize(("platform", "hinted"), [("darwin", True), ("linux", False)])
def test_a_write_macos_refuses_over_ssh_says_how_to_unlock_the_keychain(
        monkeypatch, platform, hinted):
    """macOS answers a write to a locked login keychain in an SSH session with -25308,
    which keyring raises as a `PasswordSetError`, not as `KeyringLocked`."""
    import keyring.errors

    class OverSsh(LockedKeychain):
        def set_password(self, service, user, value):
            raise keyring.errors.PasswordSetError(
                "Can't store password on keychain: (-25308, 'Unknown Error')")

    monkeypatch.setattr(secrets.sys, "platform", platform)
    with pytest.raises(secrets.SecretStepFailed) as raised:
        secrets.KeychainResolver(OverSsh()).put(SECRET_ID, "x", owner=OWNER)
    assert ("run `security unlock-keychain`" in str(raised.value)) is hinted


def test_only_a_locked_keychain_gets_the_unlock_line(profile, monkeypatch):
    monkeypatch.setattr(secrets.sys, "platform", "darwin")
    chain = secrets.build(secrets.DEFAULT_CHAIN, env={}, store=TokenStore(profile / "tokens"),
                          keychain=BrokenKeychain())
    with pytest.raises(secrets.SecretStepFailed) as raised:
        chain.get(SECRET_ID, owner=OWNER)
    assert "unlock" not in str(raised.value)
    monkeypatch.setattr(secrets.sys, "platform", "win32")
    chain = secrets.build(secrets.DEFAULT_CHAIN, env={}, store=TokenStore(profile / "tokens"),
                          keychain=LockedKeychain())
    with pytest.raises(secrets.SecretStepFailed) as raised:
        chain.get(SECRET_ID, owner=OWNER)
    assert "unlock" not in str(raised.value)


@pytest.mark.parametrize("act", ["get", "put", "delete"])
@pytest.mark.parametrize("locked_part", ["collection", "item", "race"])
def test_secret_service_checks_collection_item_and_race_without_unlock(
        monkeypatch, act, locked_part):
    from keyring.backends import SecretService

    from moxi_comms import _keychain

    class LockedByService(Exception):
        name = "org.freedesktop.Secret.Error.IsLocked"

    def reject_race():
        assert locked_part == "race"
        raise LockedByService()

    def prompt(*_args):
        pytest.fail("the keyring must not request an unlock")

    item = SimpleNamespace(is_locked=lambda: locked_part == "item", unlock=prompt,
                           get_secret=reject_race, delete=reject_race)
    conn = SimpleNamespace(close=lambda: None)
    collection = SimpleNamespace(connection=conn, is_locked=lambda: locked_part == "collection",
                                 search_items=lambda _attrs: iter((item,)), unlock=prompt,
                                 create_item=lambda *_args, **_kwargs: reject_race())
    storage = SimpleNamespace(dbus_init=lambda: conn, Collection=lambda _conn: collection,
                              collection=SimpleNamespace(exec_prompt=prompt),
                              item=SimpleNamespace(exec_prompt=prompt),
                              util=SimpleNamespace(exec_prompt=prompt),
                              ItemNotFoundException=LookupError)
    keyring_type = SecretService.Keyring
    monkeypatch.setattr(keyring_type, "get_preferred_collection",
                        keyring_type.get_preferred_collection)
    monkeypatch.setattr(keyring_type, "unlock", keyring_type.unlock)
    monkeypatch.setattr(SecretService, "secretstorage", storage, raising=False)
    monkeypatch.setattr(_keychain, "_backend", lambda _backend: keyring_type())
    monkeypatch.setattr(_keychain.sys, "platform", "linux")

    status, _detail = _keychain._operate(act, "test", "user", "value", allow_prompt=False)
    assert status == ("item-locked" if locked_part == "item" else "locked")


@pytest.mark.parametrize(("act", "outcome", "allow_prompt"), [
    ("get", "unlocked", True),
    ("put", "unlocked", True),
    ("delete", "unlocked", True),
    ("delete", "relocked", True),
    ("get", "dismissed", True),
    ("get", "waiting", True),
    ("get", "unlocked", False),
])
@pytest.mark.parametrize("locked_part", ["collection", "item"])
def test_secret_service_offers_one_terminal_unlock(
        monkeypatch, act, outcome, allow_prompt, locked_part):
    from keyring.backends import SecretService

    from moxi_comms import _keychain

    locked = True
    seen = []

    def prompt(_conn, _path):
        nonlocal locked
        seen.append("prompt")
        if outcome == "waiting":
            raise TimeoutError
        locked = outcome == "dismissed"
        return locked, ("ao", [])

    def unlock():
        seen.append("unlock")
        dismissed, _result = storage.util.exec_prompt(conn, "/prompt")
        return dismissed

    def get_secret():
        nonlocal locked
        assert not locked
        seen.append("get")
        locked = outcome == "relocked"
        return b"stored"

    def put(_label, _attrs, value, *, replace):
        assert not locked and value == "test-value" and replace
        seen.append("put")

    def delete():
        if locked:
            raise storage.LockedException
        seen.append("delete")

    item = SimpleNamespace(is_locked=lambda: locked and locked_part == "item", unlock=unlock,
                           get_secret=get_secret, delete=delete)
    conn = SimpleNamespace(close=lambda: None)
    collection = SimpleNamespace(
        connection=conn, is_locked=lambda: locked and locked_part == "collection",
        search_items=lambda _attrs: iter((item,)), unlock=unlock, create_item=put)
    class LockedException(Exception):
        pass

    storage = SimpleNamespace(dbus_init=lambda: conn, Collection=lambda _conn: collection,
                              collection=SimpleNamespace(exec_prompt=prompt),
                              item=SimpleNamespace(exec_prompt=prompt),
                              util=SimpleNamespace(exec_prompt=prompt),
                              ItemNotFoundException=LookupError, LockedException=LockedException)
    keyring_type = SecretService.Keyring
    monkeypatch.setattr(keyring_type, "get_preferred_collection",
                        keyring_type.get_preferred_collection)
    monkeypatch.setattr(keyring_type, "unlock", keyring_type.unlock)
    monkeypatch.setattr(SecretService, "secretstorage", storage, raising=False)
    monkeypatch.setattr(_keychain, "_backend", lambda _backend: keyring_type())
    monkeypatch.setattr(_keychain.sys, "platform", "linux")

    status, answer = _keychain._operate(
        act, "test", "user", "test-value", allow_prompt=allow_prompt)
    expected_lock = "locked" if locked_part == "collection" else "item-locked"
    if not allow_prompt:
        assert status == expected_lock
        assert seen == []
    elif outcome == "unlocked":
        assert (status, answer) == ("ok", "stored" if act == "get" else True)
        assert seen == ["unlock", "prompt", *(["get"] if act == "delete" else []), act]
    else:
        assert status == ("locked" if outcome == "relocked" else expected_lock)
        assert seen == ["unlock", "prompt", *(["get"] if outcome == "relocked" else [])]


@pytest.mark.parametrize(("act", "outcome", "allow_prompt"), [
    ("get", "unlocked", True),
    ("put", "unlocked", True),
    ("delete", "unlocked", True),
    ("get", "dismissed", True),
    ("get", "waiting", True),
    ("get", "unlocked", False),
])
def test_macos_offers_one_terminal_unlock(monkeypatch, act, outcome, allow_prompt):
    import ctypes
    import ctypes.util

    from keyring.backends import macOS

    from moxi_comms import _keychain

    locked = True
    seen = []

    def copy_default(result):
        result._obj.value = 12
        return 0

    def status(keychain, result):
        assert keychain.value == 12
        result._obj.value = 0 if locked else 1
        return 0

    def unlock(keychain, length, password, use_password):
        nonlocal locked
        assert keychain.value == 12 and length == 0 and password is None and use_password == 0
        assert "forbid" not in seen
        seen.append("unlock")
        if outcome == "waiting":
            raise TimeoutError
        locked = outcome == "dismissed"
        return -128 if locked else 0

    def forbid(allowed):
        assert allowed == 0
        seen.append("forbid")
        return 0

    def release(keychain):
        assert keychain.value == 12
        seen.append("release")

    class Keyring:
        def get_password(self, _service, _user):
            assert not locked
            seen.append("get")
            return "stored"

        def set_password(self, _service, _user, value):
            assert not locked and value == "test-value"
            seen.append("put")

        def delete_password(self, _service, _user):
            assert not locked
            seen.append("delete")

    security = SimpleNamespace(SecKeychainCopyDefault=copy_default, SecKeychainGetStatus=status,
                               SecKeychainUnlock=unlock, SecKeychainSetUserInteractionAllowed=forbid,
                               CFRelease=release)
    monkeypatch.setattr(ctypes.util, "find_library", lambda _name: "fake-security")
    monkeypatch.setattr(ctypes, "CDLL", lambda _name: security)
    monkeypatch.setattr(macOS, "Keyring", Keyring)
    monkeypatch.setattr(_keychain, "_backend", lambda _backend: Keyring())
    monkeypatch.setattr(_keychain.sys, "platform", "darwin")

    result = _keychain._operate(act, "test", "user", "test-value", allow_prompt=allow_prompt)
    if not allow_prompt:
        assert result[0] == "locked"
        assert seen == ["forbid", "release"]
    elif outcome == "unlocked":
        assert result == ("ok", "stored" if act == "get" else True)
        assert seen == ["unlock", "forbid", "release", *(["get"] if act == "delete" else []), act]
    else:
        assert result[0] == "locked"
        assert seen == ["unlock", "release"]


@pytest.mark.parametrize(("status", "words"), [
    ("locked", "unlock the desktop keyring"),
    ("timeout", "did not answer in time"),
])
def test_send_check_and_teller_dry_run_report_the_keyring(rig, monkeypatch, status, words):
    from moxi_comms import _keychain, api, reserved

    reserved.register("ticker", chain=secrets.from_config())
    reserved.reconcile(declared={"launcher": ["console"]})
    to = "main@proj-a"
    before = len(rig.record.history(rig.names_channel))
    chain = secrets.build(["keychain"], env={}, keychain=object())
    monkeypatch.setattr(secrets, "from_config", lambda **_kwargs: chain)
    monkeypatch.setattr(secrets, "_recent_failure", None)
    monkeypatch.setattr(secrets, "sys", SimpleNamespace(platform="linux"))
    checked = []

    def request(act, service, user, value, *, allow_prompt, backend):
        assert not allow_prompt
        checked.append((act, user))
        return status, None

    monkeypatch.setattr(_keychain, "request", request)
    code, out = rig.cli(["send", "--as", "ticker", to, "notice", "--check"])
    assert code != 0 and words in out, out
    told = api.tell("launcher", "console", ("notice",), to, "notice", dry_run=True)
    assert told.state == "would-send"
    (send,) = told.sends
    assert send.state == "trying" and words in send.why
    assert [act for act, _user in checked] == ["get", "get"]
    assert len(rig.record.history(rig.names_channel)) == before


def test_silent_keyring_helper_is_terminated_at_the_deadline(monkeypatch):
    from moxi_comms import _keychain

    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "fake")
    monkeypatch.setattr(secrets, "_recent_failure", None)
    monkeypatch.setattr(_keychain, "_HELPER_WORDS",
                        (sys.executable, "-P", "-c", "import time; time.sleep(20)"))
    monkeypatch.setattr(_keychain, "TIMEOUT_S", 0.2)
    with pytest.raises(secrets.KeyringUnavailable, match="did not answer in time") as raised:
        with secrets.keyring_pass():
            secrets.KeychainResolver().get(SECRET_ID, owner=OWNER)
    assert raised.value.code == "keyring-timeout"


@pytest.mark.parametrize(("phase", "code", "words"), [
    ("waiting", "keyring-locked", "unlock the desktop keyring"),
    ("stalled", "keyring-timeout", "did not answer in time"),
    ("done", None, None),
])
def test_terminal_keyring_deadline_distinguishes_a_pending_unlock(
        monkeypatch, phase, code, words):
    from moxi_comms import _keychain

    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "fake")
    monkeypatch.setattr(secrets.terminal, "person", lambda: True)
    monkeypatch.setattr(secrets, "sys", SimpleNamespace(platform="linux"))
    helper = f"""
import time
from moxi_comms import _keychain

def operate(*args, on_unlock, **kwargs):
    on_unlock(waiting=True)
    if {phase!r} != 'waiting':
        on_unlock(waiting=False)
    if {phase!r} != 'done':
        time.sleep(20)
    return 'ok', 'stored'

_keychain._operate = operate
_keychain._main()
"""
    monkeypatch.setattr(_keychain, "_HELPER_WORDS", (sys.executable, "-P", "-c", helper))
    monkeypatch.setattr(_keychain, "PROMPT_TIMEOUT_S", 1.5)
    chain = secrets.KeychainResolver()
    if code is None:
        assert chain.get(SECRET_ID, owner=OWNER) == {"value": "stored", "note": ""}
        return
    with pytest.raises(secrets.KeyringUnavailable, match=words) as raised:
        chain.get(SECRET_ID, owner=OWNER)
    assert raised.value.code == code


def test_no_comms_test_reaches_the_real_keychain():
    # A test that reached the real backend would write the box's own keychain (on a
    # Windows runner, its Credential Manager). The suite's fence hands every test, and
    # every child it starts, keyring's null backend, which the step reads as no keychain.
    import keyring.backends.null

    assert isinstance(keyring.get_keyring(), keyring.backends.null.Keyring)
    assert not secrets.KeychainResolver().available()
    assert os.environ["PYTHON_KEYRING_BACKEND"] == "keyring.backends.null.Keyring"
    child = subprocess.run(
        [sys.executable, "-c", "import keyring; print(type(keyring.get_keyring()).__module__)"],
        capture_output=True, text=True, timeout=60, check=True)
    assert child.stdout.strip() == "keyring.backends.null"


def test_the_old_secrets_table_is_refused_naming_the_new_one():
    write_config(None, '[secrets]\nchain = ["store"]\n')
    with pytest.raises(config.ConfigError, match=r"rename the table \[credentials\]"):
        config.load()
    with pytest.raises(config.ConfigError, match=r"\[credentials\]"):
        config.check_text('[secrets]\nroles = ["calendar"]\n')
