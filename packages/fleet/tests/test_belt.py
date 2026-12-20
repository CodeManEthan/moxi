"""The fleet lead's tool list: broken first, each present module in its own words, the
catalogue's names not installed last, and no module's API imported."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest
from moxi import catalogue, modules
from moxi.modules import Entry, Found

from moxi_fleet import belt
from moxi_fleet.belt import Tool, Tools


def test_the_broken_line_comes_first_and_the_not_installed_line_last():
    tools = Tools(present=(Tool("alpha", "Does the first thing.", ("moxi-alpha",)),
                           Tool("beta", "Does a second thing", ("moxi-b1", "moxi-b2")),
                           Tool("gamma", "Does a third.")),
                  broken=("delta",), missing=("epsilon", "zeta"))
    assert belt.lines(tools).splitlines() == [
        "Broken: delta (`moxi doctor`).",
        belt.HEADER,
        "- alpha: Does the first thing. Skill: moxi-alpha.",
        "- beta: Does a second thing. Skills: moxi-b1, moxi-b2.",
        "- gamma: Does a third.",
        "Not installed: epsilon, zeta (`moxi modules --available` says what each adds).",
    ]


def test_a_part_with_nothing_to_say_is_left_out():
    only = Tools(present=(Tool("alpha", "Does a thing."),), broken=(), missing=())
    assert belt.lines(only) == f"{belt.HEADER}\n- alpha: Does a thing."
    assert belt.lines(Tools((), (), ())) == ""


def test_read_takes_each_announcement_and_the_catalogue_and_never_loads(monkeypatch):
    def entry(name):
        return Entry(name=name, distribution=f"moxi-{name}", version="1", target="x")

    announced = {
        "alpha": Found(name="alpha", state="present", summary="Alpha's\n  own line."),
        "delta": Found(name="delta", state="broken", reason="it raised"),
    }
    monkeypatch.setattr(modules, "installed", lambda: [entry("delta"), entry("alpha")])
    monkeypatch.setattr(modules, "announced", lambda name: announced[name])

    def no_load(*args, **kwargs):
        raise AssertionError("the tool list loads a module")

    monkeypatch.setattr(modules, "load", no_load)
    listed = catalogue.Catalogue(1, tuple(
        catalogue.Entry(n, f"moxi-{n}", f"{n} line") for n in ("zeta", "alpha", "delta",
                                                               "epsilon")), "shipped")
    monkeypatch.setattr(catalogue, "load", lambda env=None: listed)
    assert belt.read() == Tools(present=(Tool("alpha", "Alpha's own line."),),
                                       broken=("delta",), missing=("epsilon", "zeta"))


@pytest.mark.skipif(not modules.available("launcher"), reason="launcher is not installed")
def test_the_real_list_names_each_present_module_by_its_summary_and_skills():
    tools = belt.read()
    names = [t.name for t in tools.present]
    assert names == sorted(names)
    for tool in tools.present:
        assert tool.summary == " ".join(modules.announced(tool.name).summary.split())
    launcher = next(t for t in tools.present if t.name == "launcher")
    assert "moxi-handoff" in launcher.skills
    assert not set(tools.missing) & {e.name for e in modules.installed()}


def test_building_the_list_imports_no_module_api():
    # A module whose API is its own package is left out: importing its announcement,
    # as any read of it does, imports that package.
    code = (
        "import json, sys\n"
        "from moxi import modules\n"
        "from moxi_fleet import belt\n"
        "belt.text()\n"
        "found = [modules.announced(e.name) for e in modules.installed()]\n"
        "print(json.dumps(sorted(f.name for f in found if f.api_name in sys.modules\n"
        "                        and f.api_name != f.package)))\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         check=True, timeout=60)
    assert json.loads(out.stdout.splitlines()[-1]) == []
