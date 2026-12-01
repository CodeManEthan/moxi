"""The lead's text as a session reads it passes moxi-dev check's pronoun and machine-text
steps: it names the operator neutrally, and names no one's home folder, private name or
package-manager command."""

from __future__ import annotations

import pytest
from moxi_dev import machine_text, pronouns

from moxi_fleet import role

#: Where the text ships from, as the steps name a file of this package.
SHIPPED = "packages/fleet/src/moxi_fleet/role.toml"


@pytest.mark.parametrize("present", [role.tagged(), frozenset()], ids=["every", "none"])
@pytest.mark.parametrize("owner", ["", "relay-keeper"])
def test_the_rendered_text_passes_the_pronoun_and_machine_text_steps(present, owner):
    text = role.render(present, launcher_owner=owner)
    assert pronouns.check_text(SHIPPED, text, "doc") == []
    assert machine_text.check_text(SHIPPED, text) == []


def test_the_data_file_itself_passes_both_steps():
    from importlib.resources import files

    text = files("moxi_fleet").joinpath(role.DATA).read_text(encoding="utf-8")
    assert pronouns.check_text(SHIPPED, text, "doc") == []
    assert machine_text.check_text(SHIPPED, text) == []


def test_the_steps_would_catch_a_pronoun_in_the_text():
    assert pronouns.check_text(SHIPPED, "Ask the operator what he wants.", "doc")
