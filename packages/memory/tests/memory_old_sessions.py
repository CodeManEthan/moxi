"""A sessions that offers interfaces 2 to 12 only, as its 0.2.12 release does, for the
tests of what memory does beside one: its announcement names no interface 13, its API
lacks interface 13's names, and its `named_under` takes neither `exceptions` nor
`strict`."""

import importlib
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from moxi import modules
from moxi_sessions import api

#: sessions' announcement, where `moxi.modules` reads the interfaces it offers.
announcement = importlib.import_module("moxi_sessions.module")
#: The names interface 13 adds to sessions' API.
ADDED = ("changed_env", "find_loopback")


@contextmanager
def sessions_at_12() -> Iterator[None]:
    """Make the sessions installed offer interfaces 2 to 12 for the block."""
    real = api.named_under

    def named_under(call, roots, *, reach=False, escapes=()):
        return real(call, roots, reach=reach, escapes=escapes)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(announcement, "INTERFACES", frozenset(range(2, 13)))
        for name in ADDED:
            patch.delitem(api._HOMES, name, raising=False)
            patch.delattr(api, name, raising=False)
        patch.setattr(api, "named_under", named_under)
        modules.reset()
        try:
            yield
        finally:
            modules.reset()
    modules.reset()
