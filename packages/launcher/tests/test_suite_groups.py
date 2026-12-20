"""What keeps the browser tests' memory within the suite's line: each browser test file
stays whole in one of a few groups, and `--dist loadgroup` runs each group on one worker,
so only that many workers ever hold a browser, its driver and the files' test shells; and
a shell made for one test is stopped when that test ends."""

from __future__ import annotations

import launcher_page_kit as kit
import pytest


class Item:
    """As much of a collected test as the dealing reads and marks."""

    def __init__(self, nodeid: str, *, browser: bool):
        self.nodeid = nodeid
        self.marks = [pytest.mark.browser.mark] if browser else []

    def get_closest_marker(self, name: str):
        return next((mark for mark in self.marks if mark.name == name), None)

    def add_marker(self, mark) -> None:
        self.marks.append(mark.mark)

    def group(self) -> str | None:
        mark = self.get_closest_marker("xdist_group")
        return None if mark is None else mark.args[0]


def suite_conftest(config):
    """The tests' conftest, as pytest loaded it."""
    found = [plugin for plugin in config.pluginmanager.get_plugins()
             if callable(getattr(plugin, "browser_groups", None))]
    assert found, "the tests' conftest deals no browser groups"
    return found[0]


def test_the_suite_runs_each_group_on_one_worker(pytestconfig):
    # Read from the options the suite gives, since xdist sets a worker's own to "no".
    addopts = pytestconfig.getini("addopts")
    assert "--dist" in addopts and addopts[addopts.index("--dist") + 1] == "loadgroup", addopts


def test_browser_files_are_dealt_whole_into_the_fewest_groups_most_tests_first(pytestconfig):
    conftest = suite_conftest(pytestconfig)
    sizes = {"a": 9, "b": 5, "c": 4, "d": 3, "e": 2}
    items = [Item(f"tests/test_browser_{name}.py::test_{n}", browser=True)
             for name, count in sizes.items() for n in range(count)]
    plain = [Item(f"tests/test_plain.py::test_{n}", browser=False) for n in range(6)]
    conftest.browser_groups(plain[:3] + items + plain[3:])
    groups = {}
    for item in items:
        groups.setdefault(item.nodeid.split("::")[0], set()).add(item.group())
    assert all(len(found) == 1 for found in groups.values()), groups
    by_file = {path.removeprefix("tests/test_browser_").removesuffix(".py"): found.pop()
               for path, found in groups.items()}
    assert conftest.BROWSER_GROUPS == 4
    # Most tests first, each to the group with the fewest so far: e joins d's group.
    assert by_file == {"a": "browser-0", "b": "browser-1", "c": "browser-2",
                       "d": "browser-3", "e": "browser-3"}
    assert [item.group() for item in plain] == [None] * 6


class Shell:
    def __init__(self):
        self.stops = 0

    def stop(self):
        self.stops += 1


def test_a_shell_made_for_one_test_is_stopped_when_its_block_ends_even_by_a_failure():
    shell = Shell()
    with kit.for_the_test(shell) as given:
        assert given is shell and shell.stops == 0
    assert shell.stops == 1
    failed = Shell()
    with pytest.raises(RuntimeError), kit.for_the_test(failed):
        raise RuntimeError("the test failed")
    assert failed.stops == 1
