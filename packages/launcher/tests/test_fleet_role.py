"""The fleet lead's role and paths: whole text for every set of modules, and its size."""

from __future__ import annotations

import itertools
import re

import pytest

from moxi_launcher import fleet_role

TAGGED = ("cache", "comms", "launcher", "memory", "rounds")
PATHS = ("New work", "Round", "Launch", "Decisions", "Status")
#: Lines every install reads, whatever is installed.
RULED = (
    "**Work that doesn't depend on other work runs in parallel.**",
    "Never queue it behind unrelated work, and never ask the operator \"now or later\"",
    "Work the operator approved starts now, with no second go-ahead.",
    "**Never ask the operator whether to wake a cold agent or to type into its terminal.**",
    "Find who owns it first",
    "Record it at once",
    "The operator's word is a directive.",
)
OWNER = "relay-keeper"


def subsets():
    for size in range(len(TAGGED) + 1):
        yield from (frozenset(c) for c in itertools.combinations(TAGGED, size))


def path_line(text: str, name: str) -> str:
    [line] = [ln for ln in text.splitlines() if ln.startswith(f"- **{name}.** ")]
    return line[len(f"- **{name}.** "):]


def stand_in(name: str) -> str:
    [path] = [p for p in fleet_role.data()["path"] if p["name"] == name]
    return path["stand_in"]


def test_the_data_tags_the_five_modules():
    assert fleet_role.tagged() == frozenset(TAGGED)


@pytest.mark.parametrize("present", list(subsets()),
                         ids=lambda s: "+".join(sorted(s)) or "none")
@pytest.mark.parametrize("owner", ["", OWNER])
def test_every_set_of_modules_gives_whole_text(present, owner):
    text = fleet_role.render(present, launcher_owner=owner)
    for line in RULED:
        assert line in text
    assert "Paths:" in text
    for name in PATHS:
        assert path_line(text, name)
    for paragraph in text.split("\n\n"):
        for line in paragraph.splitlines():
            if line != fleet_role.PATHS_HEADING:
                assert line.rstrip().endswith("."), line
    assert "()" not in text and "( " not in text and " )" not in text
    assert not re.search(r"[.,;:!?] *[.,;:!?]", text.replace("...", ""))
    assert "  " not in text and " ." not in text and " ," not in text
    assert "{" not in text and "}" not in text
    for command in re.findall(r"`moxi ([a-z]+)", text):
        assert command in present, command
    # Without rounds the Round path is its stand-in, without the launcher the Launch path
    # and the relaunch sentences are theirs.
    assert (path_line(text, "Round") == stand_in("Round")) is ("rounds" not in present)
    assert (path_line(text, "Launch") == stand_in("Launch")) is ("launcher" not in present)
    cold = "Tell the operator which agent is cold and needs a new session."
    if "launcher" in present:
        assert cold not in text
        owner_line = "When a relaunch is blocked, the block goes to the launcher's owner, "
        assert owner_line + (owner or "the operator") + "." in text
    else:
        assert cold in text and "relaunch" not in text and "launcher's owner" not in text


def test_command_items_are_joined_from_the_present_ones():
    text = fleet_role.render({"comms", "rounds"})
    assert "Find who owns it first (`moxi comms agents`, `moxi rounds list`)." in text
    assert "(`moxi comms cache <name>`)" not in text   # it needs cache as well
    text = fleet_role.render({"comms", "cache", "memory"})
    assert "has expired (`moxi comms cache <name>`)." in text
    assert "check what is already decided (`moxi memory search`)." in text
    assert "Ask only what nothing answers." in text


def test_with_every_module_the_role_and_paths_fit_3000_characters_with_the_longest_owner():
    longest = "o" * fleet_role.OWNER_MAX_CHARS
    text = fleet_role.render(TAGGED, launcher_owner=longest)
    assert longest in text
    assert len(text) <= 3000


def test_an_owner_too_long_or_on_two_lines_is_refused():
    with pytest.raises(ValueError, match="at most 64 characters"):
        fleet_role.render(TAGGED, launcher_owner="o" * (fleet_role.OWNER_MAX_CHARS + 1))
    with pytest.raises(ValueError, match="one line"):
        fleet_role.render(TAGGED, launcher_owner="a\nb")
