"""notes' interface 3: interface 2 and the tree at a moment."""

from __future__ import annotations

import moxi.modules

from moxi_notes import api, module


def test_notes_offers_interface_3_with_the_tree_at_a_moment():
    assert 3 in module.INTERFACES
    for name in ("tree_at", "TreeAt"):
        assert hasattr(api, name), name
        assert name in api.__all__, name


def test_a_caller_loading_interface_3_reaches_tree_at():
    found = moxi.modules.load("notes", interface=3)

    assert found.ok, found
    assert found.api.tree_at is api.tree_at
