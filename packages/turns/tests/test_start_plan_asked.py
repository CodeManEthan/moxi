"""`start_plan` lists every entry a start asks: the start list's, then what is asked
besides, and what is off stands under `skipped` with a reason of its own."""

from __future__ import annotations

import types

import pytest

import moxi_turns as turns
import start_targets
from conftest import write_config
from moxi import modules
from moxi_turns import listeners, module
from moxi_turns.listeners import StartSaid

NAMES = ("alpha", "beta", "gamma", "delta")


class Package:
    def __init__(self, name, *, listed_only=False):
        self.name = name
        self._options = {"listed_only": True} if listed_only else {}

    def load(self):
        return types.SimpleNamespace(
            LISTENERS=[("start", f"start_targets:answer_{self.name}", self._options)])


@pytest.fixture(autouse=True)
def clear_targets():
    start_targets.ANSWERS.clear()
    start_targets.CALLS.clear()


@pytest.fixture
def installed(monkeypatch, turns_env):
    """Sets the listener group `start_plan` reads, the constant lines the packages
    announce and turns' config."""

    def install(packages, *, order=None, lines=None, limit=0, left_out=()):
        monkeypatch.setattr(modules, "extensions", lambda group: list(packages))
        monkeypatch.setattr(modules, "present",
                            lambda name: name in {p.name for p in packages})
        monkeypatch.setattr(listeners, "announced_lines", lambda: dict(lines or {}))
        text = f"[start]\nlimit_chars = {limit}\n"
        if order is not None:
            text += "order = [" + ", ".join(f'"{name}"' for name in order) + "]\n"
        if left_out:
            text += "left_out = [" + ", ".join(f'"{name}"' for name in left_out) + "]\n"
        write_config(turns_env, text)

    return install


def _names(plan):
    return [(e.name, e.kind, e.is_unlisted) for e in plan.entries]


def test_interface_21_is_the_plan_that_lists_all_that_is_asked():
    assert max(module.INTERFACES) == 21
    modules.reset()
    found = modules.load("turns", interface=21)
    assert found.state == modules.PRESENT, found.reason
    assert found.api.SKIPPED_LEFT_OUT == listeners.SKIPPED_LEFT_OUT
    assert found.api.SKIPPED_LISTED_ONLY == listeners.SKIPPED_LISTED_ONLY
    assert {"SKIPPED_LEFT_OUT", "SKIPPED_LISTED_ONLY"} <= set(turns.__all__)
    assert turns.StartEntry("a", "listener", 1).is_unlisted is False


def test_a_package_off_the_list_is_an_entry_after_the_lists_by_name(installed):
    installed([Package(name) for name in NAMES], order=("delta", "beta"), limit=1000)
    got = turns.start_plan("claude")
    assert got.entries == (turns.StartEntry("delta", "listener", 500),
                           turns.StartEntry("beta", "listener", 498),
                           turns.StartEntry("alpha", "listener", 0, is_unlisted=True),
                           turns.StartEntry("gamma", "listener", 0, is_unlisted=True))
    assert got.skipped == ()
    assert start_targets.CALLS == []


@pytest.mark.parametrize("order", [("delta", "beta"), ("alpha",), ("gamma", "alpha", "delta")])
def test_the_listed_entries_numbers_are_those_of_the_list_alone(installed, order):
    installed([Package(name) for name in order], order=order, limit=1000)
    alone = turns.start_plan("claude", kept_chars={order[0]: 100})
    installed([Package(name) for name in NAMES], order=order, limit=1000,
              lines={"tunnel": "line of tunnel", "zeta": "line of zeta"})
    got = turns.start_plan("claude", kept_chars={order[0]: 100})
    assert tuple(e for e in got.entries if not e.is_unlisted) == alone.entries
    assert [e.name for e in got.entries if e.is_unlisted] == sorted(
        {*NAMES, "tunnel", "zeta"} - set(order))


def test_on_a_list_that_names_no_package_the_unlisted_split_the_total(installed):
    installed([Package("alpha"), Package("beta"), Package("gamma")], order=(), limit=1000)
    got = turns.start_plan("claude")
    # 1000 over three: 333 each, the first takes the remainder, a later one gives up the
    # separator before it.
    assert got.entries == (turns.StartEntry("alpha", "listener", 334, is_unlisted=True),
                           turns.StartEntry("beta", "listener", 331, is_unlisted=True),
                           turns.StartEntry("gamma", "listener", 331, is_unlisted=True))
    # Filled to the plan, the start puts every one in whole and fills the total.
    parts = [StartSaid(e.name, listed=False, plain="z" * e.share) for e in got.entries]
    text = listeners._share_start(parts, got.total)
    assert len(text) == got.total and "[turns: " not in text


def test_the_shipped_list_keeps_its_entries_and_the_rest_follow(installed):
    shipped = listeners.default_order()
    assert shipped, "the shipped start list names packages"
    packages = [Package(name) for name in (*shipped, "aardvark", "zebra")]
    installed(packages, lines={"tunnel": "line of tunnel"})
    got = turns.start_plan("claude")
    assert [e.name for e in got.entries] == [*shipped, "aardvark", "tunnel", "zebra"]
    assert [e.is_unlisted for e in got.entries] == [False] * len(shipped) + [True] * 3
    installed([Package(name) for name in shipped])
    assert turns.start_plan("claude").entries == got.entries[:len(shipped)]
    assert got.skipped == ()


def test_a_package_that_only_announces_a_line_is_an_entry(installed):
    installed([Package("alpha"), Package("beta")], order=("alpha", "tunnel", "beta", "tunnel"),
              limit=1000, lines={"tunnel": "line of tunnel", "browsers": "line of browsers"})
    got = turns.start_plan("claude")
    # The listed line package stands at its place and takes no share from the list's
    # entries; the unlisted one follows by name.
    assert got.entries == (turns.StartEntry("alpha", "listener", 500),
                           turns.StartEntry("tunnel", "line", 0),
                           turns.StartEntry("beta", "listener", 498),
                           turns.StartEntry("browsers", "line", 0, is_unlisted=True))
    assert got.skipped == (("tunnel", "listed twice; the first counts"),)


def test_with_no_listener_entry_the_line_entries_have_the_room(installed):
    installed([], order=("tunnel",), limit=1000,
              lines={"tunnel": "line of tunnel", "browsers": "line of browsers"})
    got = turns.start_plan("claude")
    assert got.entries == (turns.StartEntry("tunnel", "line", 1000),
                           turns.StartEntry("browsers", "line", 1000, is_unlisted=True))


def test_a_package_with_a_row_and_a_constant_is_one_listener_entry(installed):
    installed([Package("alpha")], order=(), limit=1000, lines={"alpha": "line of alpha"})
    assert _names(turns.start_plan("claude")) == [("alpha", "listener", True)]


def test_a_name_in_left_out_stands_under_skipped_with_its_own_reason(installed):
    packages = [Package(name) for name in NAMES]
    installed(packages, order=("delta", "beta"), limit=1000,
              lines={"tunnel": "line of tunnel"},
              left_out=("beta", "gamma", "tunnel", "never"))
    got = turns.start_plan("claude")
    assert got.entries == (turns.StartEntry("delta", "listener", 1000),
                           turns.StartEntry("alpha", "listener", 0, is_unlisted=True))
    assert got.skipped == (("beta", turns.SKIPPED_LEFT_OUT), ("gamma", turns.SKIPPED_LEFT_OUT),
                           ("tunnel", turns.SKIPPED_LEFT_OUT))
    assert turns.SKIPPED_LEFT_OUT != listeners.OFF_FOR_LAUNCH
    # A launch cannot bring such a name back, so the setting's reason stands beside a
    # caller's `off` too; a name only the caller gives keeps the launch's reason.
    got = turns.start_plan("claude", off=["beta", "alpha"])
    assert dict(got.skipped) == {"beta": turns.SKIPPED_LEFT_OUT,
                                 "gamma": turns.SKIPPED_LEFT_OUT,
                                 "tunnel": turns.SKIPPED_LEFT_OUT,
                                 "alpha": listeners.OFF_FOR_LAUNCH}
    assert [e.name for e in got.entries] == ["delta"]
    assert start_targets.CALLS == []


def test_left_out_is_read_from_the_config_the_env_places(installed, turns_env, tmp_path):
    import os

    installed([Package("alpha")], order=("alpha",), left_out=("alpha",))
    other = tmp_path / "other-cfg"
    (other / "turns").mkdir(parents=True)
    (other / "turns" / "config.toml").write_text('[start]\norder = ["alpha"]\n')
    assert turns.start_plan("claude").entries == ()
    got = turns.start_plan("claude", env=dict(os.environ, MOXI_TURNS_CONFIG_HOME=str(other)))
    assert [e.name for e in got.entries] == ["alpha"] and got.skipped == ()


def test_a_listed_only_row_off_the_list_stays_skipped_with_its_reason(installed):
    packages = [Package("alpha"), Package("fleet", listed_only=True),
                Package("turns", listed_only=True)]
    installed(packages, order=("alpha",), limit=1000)
    got = turns.start_plan("claude", off=["alpha"])
    assert got.entries == ()
    assert got.skipped == (("alpha", listeners.OFF_FOR_LAUNCH),
                           ("fleet", turns.SKIPPED_LISTED_ONLY),
                           ("turns", turns.SKIPPED_LISTED_ONLY))
    assert "only while" in turns.SKIPPED_LISTED_ONLY
    installed(packages, order=("turns", "alpha"), limit=1000)
    got = turns.start_plan("claude")
    assert _names(got) == [("turns", "listener", False), ("alpha", "listener", False)]
    assert got.skipped == (("fleet", turns.SKIPPED_LISTED_ONLY),)


def test_an_unlisted_entrys_kept_text_takes_its_room_as_at_a_start(installed):
    installed([Package("alpha"), Package("beta"), Package("launcher")],
              order=("alpha", "beta"), limit=1000)
    got = turns.start_plan("claude", kept_chars={"launcher": 200, "alpha": 100})
    by_name = {e.name: e for e in got.entries}
    assert by_name["launcher"] == turns.StartEntry("launcher", "listener", 0, kept_chars=200,
                                                   is_unlisted=True)
    # The start puts that kept text first and shares the rest over the list's entries:
    # filled to the plan, every listed entry goes in whole and the total is full.
    parts = [StartSaid(e.name, listed=not e.is_unlisted, kept="k" * e.kept_chars,
                       plain="z" * e.share) for e in got.entries]
    text = listeners._share_start(parts, got.total)
    assert len(text) == got.total and "[turns: " not in text
    assert text.startswith("k" * 200 + "\n\n")
    # More kept text than the room after the listed entries' kept text: it holds what is
    # left, as a listed entry's does.
    got = turns.start_plan("claude", kept_chars={"launcher": 5000, "alpha": 100})
    assert {e.name: e.kept_chars for e in got.entries} == {"alpha": 100, "beta": 0,
                                                           "launcher": 898}
    assert [e.share for e in got.entries] == [0, 0, 0]
