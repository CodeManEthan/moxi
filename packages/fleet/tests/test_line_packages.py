"""The tool list at a lead's start beside turns' block of package lines: a package that
announces a line is left out and the list says so, one that is off for the session stays
listed, and `moxi fleet show` lists every module."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import moxi_turns as turns
import pytest
from moxi import cli as moxi_cli
from moxi import modules
from moxi.modules import Entry, Found
from moxi.paths import Layout

from moxi_fleet import api, belt, cli, start
from moxi_fleet.belt import Tool, Tools

#: Two packages the tests announce themselves: one with a constant line, one whose
#: start row gives its line.
CONSTANT = "lineconstant"
ROW = "linerow"
ANNOUNCED = {
    CONSTANT: Found(name=CONSTANT, state="present", summary="Does the constant thing",
                    start_line="Reach for it when the thing never changes."),
    ROW: Found(name=ROW, state="present", summary="Does the session's thing.",
               start_line="row"),
}
LISTED = {CONSTANT: f"- {CONSTANT}: Does the constant thing.",
          ROW: f"- {ROW}: Does the session's thing."}


def installed_with(monkeypatch, *names):
    """Add the tests' own packages `names` to the installed modules."""
    real_installed, real_announced = modules.installed, modules.announced
    added = [Entry(name=name, distribution=f"moxi-{name}", version="1", target="x")
             for name in names]
    monkeypatch.setattr(modules, "installed", lambda: [*real_installed(), *added])
    monkeypatch.setattr(modules, "announced", lambda name: ANNOUNCED[name]
                        if name in names else real_announced(name))


@pytest.fixture
def today():
    """The lead's text and its launch instructions before any package announces a line."""
    assert not [tool.name for tool in belt.read().present if tool.has_line]
    return api.text(), api.instructions()


@pytest.fixture
def line_packages(monkeypatch, today):
    installed_with(monkeypatch, CONSTANT, ROW)
    return today


def leave_out(*names):
    """Name `names` in turns' setting `start.left_out`."""
    path = Layout("turns").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"[start]\nleft_out = {json.dumps(list(names))}\n")


def stamped(*names):
    """This test's environment with a launch's stamp that takes `names` off."""
    return {**os.environ, turns.START_TEXT_OFF_ENV: json.dumps(list(names))}


def listed(text):
    """The names of the modules a lead's text lists, in order."""
    lines = text[text.index("Moxi here"):].splitlines()[1:]
    return [line[2:].split(":")[0] for line in lines if line.startswith("- ")]


# -- the list a start gives ---------------------------------------------------------------


def test_a_start_leaves_out_both_kinds_of_line_package_and_says_so(line_packages):
    before, _ = line_packages
    got = api.text()

    assert not {CONSTANT, ROW} & set(listed(got))
    assert listed(got) == listed(before)
    assert got.count(belt.LEFT_OUT) == 1
    assert belt.LEFT_OUT == ("Packages with a line of their own above aren't repeated; "
                             "moxi modules lists all.")
    # The sentence stands right under the last module's line, and nothing else moved.
    assert got.replace(f"\n{belt.LEFT_OUT}", "", 1) == before
    last = max(i for i, line in enumerate(got.splitlines()) if line.startswith("- "))
    assert got.splitlines()[last + 1] == belt.LEFT_OUT


def test_the_parts_the_start_row_and_the_preview_give_the_same_list(line_packages):
    lead = {**os.environ, api.LEAD_ENV: "1"}
    got = api.text()

    assert api.parts().text() == got and belt.LEFT_OUT in api.parts().tools
    assert belt.LEFT_OUT not in api.parts().role
    assert start.answer(turns.SessionEvent("start", "claude", "s1", env=lead)) == got
    [part] = start.preview(turns.PreviewRequest("claude", "/work", None, {}, lead))
    assert part.text == got


def test_the_launchs_instructions_leave_them_out_too(line_packages):
    _, before = line_packages
    got = api.instructions()

    assert not {CONSTANT, ROW} & set(listed(got))
    assert got.replace(f"\n{belt.LEFT_OUT}", "", 1) == before
    assert "as of this launch" in got and belt.HEADER not in got


def test_with_no_line_package_the_text_is_todays_and_turns_is_not_asked(monkeypatch, today):
    before, launch_before = today
    real = modules.load

    def no_turns(name, *, interface=None):
        assert name != "turns", "the list asks turns with no line package installed"
        return real(name, interface=interface)

    monkeypatch.setattr(modules, "load", no_turns)

    assert api.text() == before and belt.LEFT_OUT not in before
    assert api.instructions() == launch_before and belt.LEFT_OUT not in launch_before
    assert api.parts().tools == belt.text()


def test_the_role_and_the_task_paths_are_built_for_every_module(line_packages):
    whole = belt.read()
    assert {CONSTANT, ROW} <= {tool.name for tool in whole.present}
    assert api.parts().role == api._parts(None, whole=True).role


# -- a package that is off for the session ------------------------------------------------


def test_a_line_package_named_in_the_setting_stays_listed_with_its_summary(line_packages):
    leave_out(ROW)
    got = api.text()

    assert LISTED[ROW] in got.splitlines() and CONSTANT not in listed(got)
    assert listed(got) == sorted(listed(got)) and got.count(belt.LEFT_OUT) == 1
    assert LISTED[ROW] in api.instructions().splitlines()


def test_a_line_package_named_in_the_launchs_stamp_stays_listed(line_packages):
    env = stamped(CONSTANT)
    got = api.text(env)

    assert LISTED[CONSTANT] in got.splitlines() and ROW not in listed(got)
    assert got.count(belt.LEFT_OUT) == 1
    assert LISTED[CONSTANT] in api.instructions(env).splitlines()
    # Another session, with no stamp, goes without both.
    assert not {CONSTANT, ROW} & set(listed(api.text()))


def test_the_setting_and_the_stamp_add_up_and_with_all_off_nothing_is_said(line_packages):
    before, _ = line_packages
    leave_out(ROW)
    got = api.text(stamped(CONSTANT))

    assert belt.LEFT_OUT not in got
    assert [line for line in got.splitlines() if line not in before.splitlines()] == [
        LISTED[CONSTANT], LISTED[ROW]]
    assert got == api._parts(None, whole=True).text()


def test_a_name_that_is_off_and_announces_no_line_changes_nothing(line_packages):
    leave_out("fleet", "comms")
    got = api.text()

    assert "fleet" in listed(got) and not {CONSTANT, ROW} & set(listed(got))


# -- without turns' reader ----------------------------------------------------------------


@pytest.mark.parametrize("why", ["not installed", "it offers no interface 15"])
def test_without_turns_or_with_one_that_cant_say_what_is_off_all_are_listed(
        monkeypatch, line_packages, why):
    before, _ = line_packages
    real, asked = modules.load, []

    def load(name, *, interface=None):
        if name != "turns":
            return real(name, interface=interface)
        asked.append(interface)
        return SimpleNamespace(ok=False, api=None, reason=why)

    monkeypatch.setattr(modules, "load", load)
    got = api.text()

    assert asked == [belt.OFF_INTERFACE]
    assert {CONSTANT, ROW} <= set(listed(got)) and belt.LEFT_OUT not in got
    assert LISTED[CONSTANT] in got.splitlines() and LISTED[ROW] in got.splitlines()
    assert [line for line in got.splitlines() if line not in before.splitlines()] == [
        LISTED[CONSTANT], LISTED[ROW]]


def test_turns_offers_its_reader_from_the_interface_the_list_asks_for():
    assert modules.load("turns", interface=belt.OFF_INTERFACE).api.start_text_off({}) == set()
    assert belt.OFF_INTERFACE == 15


# -- the list itself ----------------------------------------------------------------------


def test_read_marks_a_module_that_announces_a_line(line_packages):
    marked = {tool.name for tool in belt.read().present if tool.has_line}
    assert marked == {CONSTANT, ROW}


def test_at_start_keeps_the_broken_and_the_not_installed_lines():
    tools = Tools(present=(Tool("alpha", "Does a thing."),
                           Tool("beta", "Has a line.", has_line=True),
                           Tool("gamma", "Has a line and is off.", has_line=True)),
                  broken=("delta",), missing=("epsilon",))
    got = belt.at_start(tools, {turns.START_TEXT_OFF_ENV: '["gamma"]', **config_free()})

    assert got == Tools(present=(tools.present[0], tools.present[2]), broken=("delta",),
                        missing=("epsilon",), left_out=True)
    assert belt.lines(got).splitlines() == [
        "Broken: delta (`moxi doctor`).",
        belt.HEADER,
        "- alpha: Does a thing.",
        "- gamma: Has a line and is off.",
        belt.LEFT_OUT,
        "Not installed: epsilon (`moxi modules --available` says what each adds).",
    ]
    assert belt.lines(tools) == belt.lines(got).replace(
        f"{belt.LEFT_OUT}\n", "").replace("- alpha: Does a thing.\n",
                                           "- alpha: Does a thing.\n- beta: Has a line.\n")


def test_a_list_whose_every_module_has_a_line_still_says_so():
    only = Tools(present=(Tool("beta", "Has a line.", has_line=True),), broken=(),
                 missing=())
    got = belt.at_start(only, config_free())

    assert got.present == () and belt.lines(got) == belt.LEFT_OUT


def config_free():
    """This test's environment, where turns' config is found from."""
    return dict(os.environ)


# -- `moxi fleet show` --------------------------------------------------------------------


def test_show_lists_every_module(capsys, line_packages):
    before, _ = line_packages

    assert cli.main(["show"]) == 0
    shown = capsys.readouterr().out

    assert shown == api._parts(None, whole=True).text() + "\n"
    assert LISTED[CONSTANT] in shown.splitlines() and LISTED[ROW] in shown.splitlines()
    assert belt.LEFT_OUT not in shown and shown != api.text() + "\n"
    assert listed(shown) == sorted([*listed(before), CONSTANT, ROW])
    assert moxi_cli.main(["fleet", "show"]) == 0
    assert capsys.readouterr().out == shown


def test_show_json_lists_every_module(capsys, line_packages):
    assert cli.main(["show", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)

    assert shown["tools"] == belt.text() and belt.LEFT_OUT not in shown["text"]
    assert LISTED[CONSTANT] in shown["tools"].splitlines()
    assert LISTED[ROW] in shown["tools"].splitlines()
    assert shown["text"] == f"{shown['role']}\n\n{shown['tools']}"


def test_show_lists_all_whatever_is_off(capsys, line_packages):
    leave_out(ROW)
    assert cli.main(["show"]) == 0
    with_one_off = capsys.readouterr().out
    leave_out()
    assert cli.main(["show"]) == 0

    assert capsys.readouterr().out == with_one_off
