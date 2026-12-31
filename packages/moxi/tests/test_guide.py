"""`moxi guide`: a module's own guide, read from its announcement alone."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

import moxi.cli as cli
from moxi import modules, names, strays, terminal

GUIDE = ("Send a row: moxi alpha send ROW\n"
         "Sending to someone else's relay needs the person's yes.\n"
         "Everything else: moxi help alpha\n")


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


# -- the five answers ----------------------------------------------------------------------

def test_a_module_with_a_guide_prints_it_on_stdout(site, capsys):
    site.module("alpha", CLI="'moxi_alpha.cli:main'", GUIDE=repr(GUIDE))
    assert run(capsys, "guide", "alpha") == (0, GUIDE, "")


def test_a_guide_with_no_last_line_break_ends_with_one(site, capsys):
    site.module("alpha", GUIDE=repr("Send a row: moxi alpha send ROW"))
    assert run(capsys, "guide", "alpha") == (0, "Send a row: moxi alpha send ROW\n", "")


def test_a_guide_prints_while_the_module_s_own_code_can_t_be_imported(site, capsys):
    site.module("alpha", API="'moxi_alpha.api'", CLI="'moxi_alpha.cli:main'",
                GUIDE=repr(GUIDE))
    site.write("moxi_alpha/api.py", "raise RuntimeError('imported the API')\n")
    site.write("moxi_alpha/cli.py", "raise RuntimeError('imported the command')\n")
    assert run(capsys, "guide", "alpha") == (0, GUIDE, "")
    assert "moxi_alpha.api" not in sys.modules and "moxi_alpha.cli" not in sys.modules


def test_a_longer_guide_than_the_contract_check_takes_still_prints(site, capsys):
    long = "".join(f"step {n}: moxi alpha step {n}\n" for n in range(1, 41))
    site.module("alpha", GUIDE=repr(long))
    assert run(capsys, "guide", "alpha") == (0, long, "")


def test_a_module_with_no_guide_gives_its_summary_and_names_its_help(site, capsys):
    site.module("alpha", CLI="'moxi_alpha.cli:main'", SUMMARY="'Rows and a relay.'")
    assert run(capsys, "guide", "alpha") == (
        0, "Rows and a relay.\nalpha has no guide; moxi help alpha lists its commands.\n",
        "")


def test_a_module_with_no_guide_and_no_command_says_other_packages_call_it(site, capsys):
    site.module("alpha", SUMMARY="'Keys for the others.'")
    assert run(capsys, "guide", "alpha") == (
        0, "Keys for the others.\n"
           "alpha has no guide and no command of its own; other packages call it.\n", "")


def test_a_module_with_no_guide_and_no_summary_gives_the_line_alone(site, capsys):
    site.module("alpha", CLI="'moxi_alpha.cli:main'", drop=("SUMMARY",))
    assert run(capsys, "guide", "alpha") == (
        0, "alpha has no guide; moxi help alpha lists its commands.\n", "")


def test_a_module_that_isn_t_installed_gives_the_reason_and_install_line(site, capsys):
    code, out, err = run(capsys, "guide", "alpha")
    assert code == 2 and out == ""
    assert err.splitlines() == [
        f"moxi: {modules.announced('alpha').reason}", "install it: moxi install alpha"]
    assert "moxi-alpha is not installed" in err


def test_a_module_whose_announcement_can_t_be_read_answers_as_moxi_name(site, capsys):
    site.module("alpha", GUIDE="''")
    code, out, err = run(capsys, "guide", "alpha")
    assert code == 2 and out == ""
    assert err.splitlines() == [
        f"moxi: {modules.announced('alpha').reason}", "install it: moxi install alpha"]
    assert "has GUIDE = ''; it must be text with something in it" in err
    assert run(capsys, "alpha")[2] == err


def test_a_name_that_is_no_module_name_is_refused(site, capsys):
    code, out, err = run(capsys, "guide", "Not-A-Name")
    assert code == 2 and out == ""
    assert err == "moxi: 'Not-A-Name' is neither a moxi command nor a module name\n"


@pytest.mark.parametrize("verb", sorted(names.VERBS))
def test_a_command_of_the_core_says_so_on_stderr(site, capsys, verb):
    assert run(capsys, "guide", verb) == (
        2, "", f"{verb} is a command of moxi's, not a package; moxi help {verb} shows it.\n")


def test_guide_alone_lists_each_module_with_a_guide(site, capsys):
    site.module("alpha", SHORT_SUMMARY="'rows and a relay'", SUMMARY="'Rows.'",
                GUIDE=repr(GUIDE))
    site.module("beta", SUMMARY="'Beta does it all.'", GUIDE="'Run moxi beta.'")
    site.module("gamma", SUMMARY="'No guide here.'")
    site.module("delta", GUIDE="''")
    assert run(capsys, "guide") == (0, (
        "Packages with a guide:\n"
        "  alpha  rows and a relay\n"
        "  beta   Beta does it all.\n"
        "Print one: moxi guide NAME\n"), "")


def test_guide_alone_with_no_guide_installed_names_moxi_modules(site, capsys):
    site.module("alpha", SUMMARY="'No guide here.'")
    assert run(capsys, "guide") == (
        0, "No installed package has a guide. moxi modules lists the installed ones.\n",
        "")


# -- help, the reserved name ---------------------------------------------------------------

@pytest.mark.parametrize("argv", [("help", "guide"), ("guide", "--help"), ("guide", "-h")])
def test_guide_has_help(capsys, argv):
    code, out, _ = run(capsys, *argv)
    assert code == 0 and out.startswith("usage: moxi guide [-h] [NAME]")
    assert "With no NAME, list the modules that have one." in " ".join(out.split())


def test_the_list_of_commands_names_guide(capsys):
    code, out, _ = run(capsys, "help")
    assert code == 0
    assert "  guide [<module>]                   print a module's guide" in out
    assert "guide" in cli._VERBS


def test_guide_is_a_name_no_module_may_take(site, capsys):
    assert names.is_reserved("guide")
    site.module("guide", CLI="'moxi_guide.cli:main'")
    found = modules.load("guide")
    assert found.state == modules.BROKEN
    assert "'guide' is one of the umbrella's own verbs" in found.reason


# -- it only reads -------------------------------------------------------------------------

def _files(*roots: Path) -> dict[str, int]:
    seen = {}
    for root in roots:
        if root.is_dir():
            for path in root.rglob("*"):
                seen[str(path)] = path.stat().st_mtime_ns if path.is_file() else -1
    return seen


@pytest.mark.parametrize("argv", [("guide",), ("guide", "alpha"), ("guide", "beta"),
                                  ("guide", "install")])
def test_guide_writes_nothing_and_skips_the_stray_check_and_terminal_record(
        site, monkeypatch, capsys, argv):
    site.module("alpha", GUIDE=repr(GUIDE))

    def called(*a, **k):
        raise AssertionError("guide ran a step that writes")

    monkeypatch.setattr(strays, "tell", called)
    monkeypatch.setattr(terminal, "step", called)
    roots = [Path.home(), *(Path(os.environ[key]) for key in sorted(os.environ)
                            if key.startswith(("XDG_", "MOXI_")) and key.endswith("HOME")
                            and os.path.isabs(os.environ[key]))]
    before = _files(*roots)
    monkeypatch.setattr(sys, "argv", ["moxi", *argv])
    code = cli.main()
    capsys.readouterr()
    assert code in (0, 2)
    assert _files(*roots) == before
    assert "guide" in cli._NO_STRAY_CHECK
