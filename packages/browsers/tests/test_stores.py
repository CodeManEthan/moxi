"""A store read from its files, and the copy checks."""

from __future__ import annotations

import json

import pytest

from moxi_browsers import stores


def test_a_store_of_default_alone_passes_and_its_accounts_are_read(store_root, make_store):
    store = make_store(store_root / "work", {"Default": ["111"]})
    check = stores.copy_check(store, own=[], others={})
    assert check.passed
    assert check.read.state == stores.READABLE
    assert [one.gaia for one in check.read.accounts] == ["111"]


def test_the_service_dirs_alone_make_no_multi_profile_store(store_root, make_store):
    store = make_store(store_root / "work", {"Default": [], "System Profile": [],
                                             "Guest Profile": []})
    assert stores.read(store).profile_dirs == ("Default",)
    assert stores.copy_check(store, own=[], others={}).passed


def test_a_second_user_dir_or_another_dir_refuses(store_root, make_store):
    two = make_store(store_root / "two", {"Default": [], "Profile 1": []})
    other = make_store(store_root / "other", {"Profile 3": []})
    for store in (two, other):
        check = stores.copy_check(store, own=[], others={})
        assert [one.kind for one in check.signals] == [stores.WHOLE_STORE]


def test_a_dir_info_cache_names_counts_once_and_only_when_it_exists(store_root, make_store):
    store = make_store(store_root / "work", {"Default": []},
                       info=["Default", "./Default", "Gone"])
    assert stores.read(store).profile_dirs == ("Default",)


def test_a_missing_or_empty_store_is_new(store_root):
    (store_root / "empty").mkdir()
    for store in (store_root / "missing", store_root / "empty"):
        check = stores.copy_check(store, own=[], others={})
        assert check.read.state == stores.NEW and check.passed


@pytest.mark.parametrize("damage", ["no-local-state", "not-json", "no-cache", "prefs"])
def test_unreadable_metadata_refuses_and_is_never_taken_as_no_copy(store_root, damage, make_store):
    store = make_store(store_root / "work", {"Default": ["1"]},
                       local_state=damage != "no-local-state")
    if damage == "not-json":
        (store / "Local State").write_text("{not json", encoding="utf-8")
    elif damage == "no-cache":
        (store / "Local State").write_text(json.dumps({"profile": {}}), encoding="utf-8")
    elif damage == "prefs":
        (store / "Default" / "Preferences").write_text("[", encoding="utf-8")
    check = stores.copy_check(store, own=[], others={})
    assert check.read.state == stores.UNREADABLE
    assert [one.kind for one in check.signals] == [stores.UNREADABLE]
    assert str(store) in check.signals[0].detail


def test_an_account_of_the_persons_own_store_refuses_unless_accepted(store_root, make_store):
    own = make_store(store_root / "own", {"Default": ["9"], "Profile 2": ["111"]})
    store = make_store(store_root / "work", {"Default": ["111"]})
    check = stores.copy_check(store, own=[own], others={})
    assert [one.kind for one in check.signals] == [stores.SHARED_ACCOUNT]
    assert [one.gaia for one in check.shared()] == ["111"]
    assert stores.copy_check(store, own=[own], others={}, accepted=["111"]).passed


def test_an_account_of_another_profile_refuses_even_when_accepted(store_root, make_store):
    other = make_store(store_root / "other", {"Default": ["111"]})
    store = make_store(store_root / "work", {"Default": ["111"]})
    check = stores.copy_check(store, own=[], others={"other": other}, accepted=["111"])
    assert [one.kind for one in check.signals] == [stores.REGISTERED_ACCOUNT]
    assert "other" in check.signals[0].detail


def test_a_store_that_cant_be_compared_is_named_not_refused(store_root, make_store):
    own = make_store(store_root / "own", {"Default": ["1"]})
    (own / "Local State").write_text("{", encoding="utf-8")
    store = make_store(store_root / "work", {"Default": ["111"]})
    check = stores.copy_check(store, own=[own], others={})
    assert check.passed and len(check.unchecked) == 1


def test_accepted_accounts_are_kept_and_a_damaged_file_is_never_none(account_places):
    assert stores.accepted(account_places, "work") == ()
    stores.accept(account_places, "work", [stores.Account("1", "a@example.test")])
    stores.accept(account_places, "work", [stores.Account("1"), stores.Account("2")])
    assert [one.gaia for one in stores.accepted(account_places, "work")] == ["1", "2"]
    stores.accounts_path(account_places, "work").write_text("[]", encoding="utf-8")
    with pytest.raises(stores.StoreUnreadable):
        stores.accepted(account_places, "work")


def test_pins_are_none_until_written_and_a_damaged_file_is_never_none(account_places):
    assert stores.pinned(account_places, "work") is None
    pinned = stores.pin(account_places, "work", [stores.Account("1", "a@example.test"),
                                                stores.Account("1"), stores.Account("2")])
    assert [one.gaia for one in pinned] == ["1", "2"]
    assert [one.gaia for one in stores.pinned(account_places, "work")] == ["1", "2"]
    stores.pin(account_places, "work", [stores.Account("3")])
    assert [one.gaia for one in stores.pinned(account_places, "work")] == ["3"]
    assert stores.pinned(account_places, "other") is None
    for damaged in ("{", "[]", json.dumps({"v": 2, "pinned": []}),
                    json.dumps({"v": 1, "pinned": [{"email": "x"}]})):
        stores.pins_path(account_places, "work").write_text(damaged, encoding="utf-8")
        with pytest.raises(stores.StoreUnreadable):
            stores.pinned(account_places, "work")


def test_pins_are_apart_from_accepted_accounts(account_places):
    stores.pin(account_places, "work", [stores.Account("1")])
    assert stores.accepted(account_places, "work") == ()
    stores.accept(account_places, "work", [stores.Account("2")])
    assert [one.gaia for one in stores.pinned(account_places, "work")] == ["1"]


def test_the_first_signed_in_store_is_pinned_and_a_signed_out_one_is_not(
        account_places, store_root, make_store):
    store = make_store(store_root / "work", {"Default": []})
    assert stores.account_change(account_places, "work", store) == ""
    assert stores.pinned(account_places, "work") is None
    make_store(store, {"Default": ["111"]})
    assert stores.account_change(account_places, "work", store) == ""
    assert [one.gaia for one in stores.pinned(account_places, "work")] == ["111"]
    assert stores.account_change(account_places, "work", store) == ""


def test_an_added_or_replaced_account_is_a_change_and_a_sign_out_is_not(
        account_places, store_root, make_store):
    store = make_store(store_root / "work", {"Default": ["111"]})
    stores.account_change(account_places, "work", store)
    make_store(store, {"Default": ["111", "222"]})
    added = stores.account_change(account_places, "work", store)
    assert added.startswith(stores.ACCOUNT_REASON)
    assert "222@example.test" in added and "111@example.test" in added
    make_store(store, {"Default": ["333"]})
    assert "333@example.test" in stores.account_change(account_places, "work", store)
    make_store(store, {"Default": []})
    assert stores.account_change(account_places, "work", store) == ""
    assert [one.gaia for one in stores.pinned(account_places, "work")] == ["111"]


def test_an_unreadable_store_changes_nothing_and_unreadable_pins_raise(
        account_places, store_root, make_store):
    store = make_store(store_root / "work", {"Default": ["111"]})
    (store / "Default" / "Preferences").write_text("[", encoding="utf-8")
    assert stores.account_change(account_places, "work", store) == ""
    assert stores.pinned(account_places, "work") is None
    make_store(store, {"Default": ["111"]})
    stores.pin(account_places, "work", [])
    stores.pins_path(account_places, "work").write_text("{", encoding="utf-8")
    with pytest.raises(stores.StoreUnreadable):
        stores.account_change(account_places, "work", store)


def test_the_names_stores_offers_are_in_sorted_order():
    assert stores.__all__ == sorted(stores.__all__)
