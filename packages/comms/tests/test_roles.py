"""The token store's role holders: comms' own four, and the ones a box names in
`[credentials] roles`.

comms keeps its own roles in code: `reader` and `daemon` (one holder, the daemon
process), `operator` (the local backend's operator lane) and `provisioner` (which exists
only to be refused). A role the box adds is a name in `[credentials] roles`; it keys under
its own name, in the store and as a holder string, and a role the config does not list
is unknown, with no store path, like any name the store has never heard of. The names
below (`calendar`, `mailer`) are placeholders for whatever modules a box keeps
credentials for.
"""

from __future__ import annotations

import stat

import pytest
from conftest import POSIX_MODES, write_config

from moxi_comms import config, secrets, tokens

ADDED = ("calendar", "mailer")


@pytest.fixture
def listed():
    write_config(None, '[credentials]\nroles = ["calendar", "mailer"]\n')


# ------------------------------------------------------------------- unlisted: unknown

@pytest.mark.parametrize("role", ADDED)
def test_an_unlisted_role_is_unknown(role, profile):
    """What any unknown role gets: an owner with no parts, no holder string, no path."""
    assert config.load().credentials.roles == ()
    owner = tokens.owner_for_role(role)
    assert owner == tokens.TokenOwner((), role=role)
    assert not owner.refused
    assert tokens.owner_of_holder(f"comms/{role}") is None
    store = tokens.TokenStore(root=profile / "store")
    with pytest.raises(tokens.TokenStoreError, match="no owner"):
        store.path_for(owner)
    with pytest.raises(tokens.TokenStoreError):
        store.write_secret(owner, f"{role}/key", "value")
    assert not (profile / "store").exists()


def test_listing_one_role_leaves_the_others_unknown(tmp_path):
    write_config(None, '[credentials]\nroles = ["calendar"]\n')
    assert tokens.owner_for_role("calendar").parts == ("calendar",)
    assert tokens.owner_for_role("mailer").parts == ()
    assert tokens.owner_of_holder("comms/mailer") is None


# --------------------------------------------------------------------- listed: a holder

@pytest.mark.parametrize("role", ADDED)
def test_a_listed_role_keys_under_its_own_name(listed, role, profile):
    owner = tokens.owner_for_role(role)
    assert owner == tokens.TokenOwner((role,), role=role)
    assert not owner.refused
    assert tokens.owner_of_holder(f"comms/{role}") == owner
    assert tokens.project_name(owner) == f"comms/{role}"
    assert tokens.holder_of_key(f"comms/{role}/bot-token") == f"comms/{role}"
    assert tokens.TokenStore(root=profile).path_for(owner) == profile / role


def test_role_holders_share_a_class_never_a_file(listed, profile):
    """`reader` and `daemon` collapse to one file because they are one process; an added
    role is a different process holding different credentials, so it gets its own."""
    store = tokens.TokenStore(root=profile)
    paths = {store.path_for(tokens.owner_for_role(r))
             for r in ("daemon", "operator", *ADDED)}
    assert len(paths) == 4
    assert store.path_for(tokens.owner_for_role("reader")) == profile / "daemon"


@POSIX_MODES
def test_a_listed_roles_keys_round_trip_0600_and_a_second_leaves_the_first(listed,
                                                                          profile):
    owner = tokens.owner_for_role("calendar")
    store = tokens.TokenStore(root=profile)
    path = store.write_secret(owner, "calendar/refresh-token", "refresh-1")
    assert store.read_secret(owner, "calendar/refresh-token") == "refresh-1"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700

    store.write_secret(owner, "calendar/client-id", "client-1")
    assert store.read_secret(owner, "calendar/refresh-token") == "refresh-1"
    assert store.read_secret(owner, "calendar/client-id") == "client-1"
    assert store.secret_ids(owner) == ["calendar/client-id", "calendar/refresh-token"]


def test_a_listed_roles_keys_round_trip_private_and_a_second_leaves_the_first(listed,
                                                                             profile):
    """The twin of the 0600 test, on every system: the core's `is_private` (the owner
    and, on Windows, an access list of this user alone)."""
    from moxi import files

    owner = tokens.owner_for_role("calendar")
    store = tokens.TokenStore(root=profile)
    path = store.write_secret(owner, "calendar/refresh-token", "refresh-1")
    assert store.read_secret(owner, "calendar/refresh-token") == "refresh-1"
    assert files.is_private(path) and files.is_private(path.parent)

    store.write_secret(owner, "calendar/client-id", "client-1")
    assert files.is_private(path)
    assert store.read_secret(owner, "calendar/refresh-token") == "refresh-1"
    assert store.read_secret(owner, "calendar/client-id") == "client-1"
    assert store.secret_ids(owner) == ["calendar/client-id", "calendar/refresh-token"]


def test_the_chain_resolves_a_listed_roles_credential(listed, profile):
    """How a module reads its credential: the env step under its key, else the store
    keyed by the role's owner."""
    owner = tokens.owner_for_role("mailer")
    store = tokens.TokenStore(root=profile)
    store.write_secret(owner, "mailer/bot-token", "FROM-THE-STORE")
    chain = secrets.build(["env", "store"], env={}, store=store)
    assert chain.get("mailer/bot-token", owner=owner)["value"] == "FROM-THE-STORE"
    env = {secrets.env_key("mailer/bot-token"): "FROM-THE-ENVIRONMENT"}
    chain = secrets.build(["env", "store"], env=env, store=store)
    assert chain.get("mailer/bot-token", owner=owner)["value"] == \
        "FROM-THE-ENVIRONMENT"


def test_the_roles_are_read_from_the_env_a_caller_passes(tmp_path):
    """`owner_for_role(role, env=...)` reads the config file under the roots that env
    names, as every other reader of the config does."""
    other = {"MOXI_COMMS_CONFIG_HOME": str(tmp_path / "cfg"), "HOME": str(tmp_path)}
    write_config(other, '[credentials]\nroles = ["calendar"]\n')
    assert tokens.owner_for_role("calendar", env=other).parts == ("calendar",)
    assert tokens.owner_of_holder("comms/calendar", env=other).parts == ("calendar",)
    assert tokens.box_roles(other) == ("calendar",)
    assert tokens.owner_for_role("calendar").parts == ()
    assert tokens.box_roles() == ()


# ------------------------------------------------------------------- comms' own roles

def test_comms_own_roles_need_no_listing(tmp_path):
    assert tokens.owner_for_role("reader") == tokens.TokenOwner(("daemon",), role="reader")
    assert tokens.owner_for_role("daemon") == tokens.TokenOwner(("daemon",), role="daemon")
    assert tokens.owner_for_role("operator") == tokens.TokenOwner(("operator",),
                                                                  role="operator")
    assert tokens.owner_of_holder("comms/daemon") == tokens.owner_for_role("daemon")
    assert config.BUILTIN_ROLES == ("reader", "daemon", "provisioner", "operator")


@pytest.mark.parametrize("role", config.BUILTIN_ROLES)
def test_the_config_may_not_list_one_of_comms_own_roles(role):
    write_config(None, f'[credentials]\nroles = ["{role}"]\n')
    with pytest.raises(config.ConfigError) as caught:
        config.load()
    assert caught.value.key == "credentials.roles"
    assert "comms' own" in str(caught.value)


@pytest.mark.parametrize("bad", ["..", ".", "a/b", "with space", ""])
def test_a_listed_role_must_be_a_token_store_name(bad):
    write_config(None, f'[credentials]\nroles = ["{bad}"]\n')
    with pytest.raises(config.ConfigError) as caught:
        config.load()
    assert caught.value.key == "credentials.roles"


def test_the_provisioner_stays_fenced_whatever_the_config_says(listed, profile):
    owner = tokens.owner_for_role("provisioner")
    assert owner.refused and owner.parts == ()
    with pytest.raises(tokens.TokenStoreError, match="crown-jewel"):
        tokens.TokenStore(root=profile / "store").write_secret(owner, "comms/x/y",
                                                                "MASTER-ISH")
    assert not (profile / "store").exists()


def test_comms_names_only_its_own_four_roles_in_code():
    """The roles a box adds live in its config; comms names only its own four in code."""
    assert {n for n in dir(tokens) if n.startswith("ROLE_")} == {
        "ROLE_READER", "ROLE_DAEMON", "ROLE_PROVISIONER", "ROLE_OPERATOR"}
