"""Every command the fleet lead's text names is one its own parser takes, with the flags
the text gives it, when every module the text names is installed."""

from __future__ import annotations

import re

import pytest
from moxi import cli as moxi_cli
from moxi import modules

from moxi_launcher import fleet_role, fleet_tools
from moxi_launcher.fleet_tools import Tool, Tools

#: A flag the text names on its own, after the command that takes it, and that command.
LONE_FLAGS = {
    "--declaration": ("launcher", "run"),
    "--brief": ("launcher", "run"),
    "--brief-file": ("launcher", "run"),
}
#: `moxi launcher run` takes its catalog's flags as well as its own, and its help says
#: `moxi launcher catalog` lists them.
CATALOG_OF = {("launcher", "run"): ("launcher", "catalog")}
#: The commands that wait on `moxi launcher declare` and run's `--declaration`, which this
#: tree doesn't have. The mark is strict: once both are here the case passes, the run
#: fails, and the mark comes off.
WAITING = {("launcher", "declare"), ("launcher", "run")}
WAITING_WHY = "waits on moxi launcher declare and run's --declaration, not in this tree"


def full_text() -> str:
    every = Tools(present=(Tool("alpha", "A made-up module."),), broken=("beta",),
                  missing=("gamma",))
    return fleet_role.render(fleet_role.tagged()) + "\n\n" + fleet_tools.lines(every)


def commands(text: str) -> dict[tuple[str, ...], set[str]]:
    """Each command the text names in backticks, as its words after `moxi`, with the
    flags the text gives it."""
    found: dict[tuple[str, ...], set[str]] = {}
    for span in re.findall(r"`([^`]+)`", text):
        tokens = span.split()
        if tokens[0] == "moxi":
            words = []
            for token in tokens[1:]:
                if not re.fullmatch(r"[a-z][a-z-]*", token):
                    break
                words.append(token)
            flags = {t.split("=", 1)[0] for t in tokens if t.startswith("--")}
            found.setdefault(tuple(words), set()).update(flags)
        elif all(t.startswith("--") for t in tokens):
            for flag in tokens:
                assert flag in LONE_FLAGS, f"{flag} names no command; add it to LONE_FLAGS"
                found.setdefault(LONE_FLAGS[flag], set()).add(flag)
    return found


COMMANDS = commands(full_text())


def output(capsys, argv: list[str]) -> str:
    """What `moxi <argv>` prints, run in this process; it must exit 0."""
    try:
        code = moxi_cli.main(argv)
    except SystemExit as exc:
        code = exc.code
    out = capsys.readouterr()
    assert code in (0, None), f"moxi {' '.join(argv)} exited {code}: {out.err}"
    return out.out


def test_the_text_names_the_commands_it_should():
    assert ("launcher", "declare") in COMMANDS
    assert COMMANDS[("launcher", "run")] == {"--declaration", "--brief", "--brief-file"}
    assert {"--description", "--lead", "--record"} <= COMMANDS[("rounds", "open")]
    assert ("doctor",) in COMMANDS and ("help",) in COMMANDS


@pytest.mark.parametrize("words", [
    pytest.param(w, marks=pytest.mark.xfail(strict=True, reason=WAITING_WHY))
    if w in WAITING else w for w in sorted(COMMANDS)], ids=" ".join)
def test_each_command_takes_help_and_its_flags(words, capsys):
    missing = sorted(m for m in fleet_role.tagged() if not modules.present(m))
    if missing:
        pytest.skip(f"needs every module the text names; missing {', '.join(missing)}")
    shown = output(capsys, [*words, "--help"])
    if words in CATALOG_OF:
        shown += output(capsys, list(CATALOG_OF[words]))
    for flag in COMMANDS[words]:
        assert re.search(rf"{re.escape(flag)}(?![\w-])", shown), \
            f"moxi {' '.join(words)} --help does not name {flag}"
