"""Only the test kit imports pytest: every other moxi-dev module, and the names the kit
shares with moxi-dev's commands (`moxi_dev.kit_names`)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from moxi_dev import kit_names, testing

#: Each name the commands take from `kit_names`, which the kit re-exports.
MOVED = ("CHANGED_ENV", "DURATIONS_ENV", "FINDING_ENV", "FINDING_NAME", "IDLE_ENV",
         "KEPT_LOCATOR", "KEPT_MOXI_ENV", "LEAVE_OUT_ENV", "PARENT_PID_ENV",
         "PART_ENV", "RUN_INPUT_ATTR", "SELECTION_ENV", "SHARD_ENV", "STACKS_AT_ENV", "STACKS_ENV",
         "TEST_PREFIX_ENV", "TIERS_ENV", "TIMED_ENV", "TIMED_JOB_ENV",
         "TIMED_LOCK_FD_ENV", "TIMED_LOCK_TOKEN_ENV", "TIMED_SLACK_ENV",
         "durations_journal", "durations_journals", "is_kept_moxi_name",
         "touches_match")

#: Imports each module of moxi_dev but the kit in a fresh interpreter and prints, per
#: module, whether pytest or the kit is loaded after it, or the error its import raised.
PROBE = """
import importlib, json, pkgutil, sys, traceback
import moxi_dev
found = {}
for info in pkgutil.iter_modules(moxi_dev.__path__):
    if info.name in ("testing", "__main__"):
        continue
    try:
        importlib.import_module("moxi_dev." + info.name)
    except BaseException:
        found[info.name] = {"error": traceback.format_exc()}
        continue
    found[info.name] = {"pytest": "pytest" in sys.modules,
                        "kit": "moxi_dev.testing" in sys.modules}
print(json.dumps(found))
"""


def test_no_module_but_the_kit_imports_pytest():
    done = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True,
                          timeout=120, check=False)
    assert done.returncode == 0, done.stderr
    found = json.loads(done.stdout)
    assert {"check", "kit_names", "schedule", "tick", "timed"} <= set(found)
    errors = {name: seen["error"] for name, seen in found.items() if "error" in seen}
    assert not errors, errors
    loaded = sorted(name for name, seen in found.items() if seen["pytest"] or seen["kit"])
    assert not loaded, f"pytest or the kit loaded after importing {loaded}"


@pytest.mark.parametrize("name", MOVED)
def test_the_kit_re_exports_each_moved_name(name):
    assert getattr(testing, name) is getattr(kit_names, name)
