"""Names handed out by `moxi_repo.api` for other modules.

Each is its home module's own object and loads only when requested.
"""

from __future__ import annotations

import functools
import importlib
import json
import subprocess
import sys

import pytest

import moxi_repo
from moxi_repo import api

#: Every name the API re-exports from other modules.
NAMES = (
    "Added",
    "BlobReadError",
    "Change",
    "CommitProof",
    "CommitResult",
    "FileChange",
    "HookContext",
    "NotARepo",
    "Outgoing",
    "Outcome",
    "OversizedBlob",
    "PATHSPEC_VARS",
    "PrepareContext",
    "Prepared",
    "ProjectUnavailable",
    "Proof",
    "PushFinding",
    "PushScan",
    "ReadError",
    "Scan",
    "ScanError",
    "ScanMatch",
    "ScanPlace",
    "Spec",
    "SpecError",
    "Unanswered",
    "blob_contents",
    "blob_sizes",
    "changes",
    "comment_prefix",
    "commit",
    "commit_rules_problems",
    "commit_saved",
    "git",
    "identity",
    "in_parts",
    "interpreter",
    "last_commit_time",
    "literal_pathspec",
    "outgoing",
    "parse_patch",
    "quote_arg",
    "read_added",
    "read_blobs",
    "reads_anonymously",
    "redacted",
    "remove_spec",
    "resolve_project",
    "resolve_repo",
    "save_spec",
    "saved_spec",
    "scan_push",
    "shown_url",
)

#: The package's own modules that `import moxi_repo.api` loaded before the API handed out
#: any of these names. It loads no other module outside the standard library.
API_LOADS = {"moxi_repo", "moxi_repo._records", "moxi_repo.api", "moxi_repo.gitconf",
             "moxi_repo.gitrun", "moxi_repo.pieces", "moxi_repo.run", "moxi_repo.shim"}


def _loaded(code: str) -> set[str]:
    """What a fresh, isolated interpreter has loaded after running `code`."""
    script = ("import json, sys\n" + code +
              "\nprint(json.dumps(sorted(sys.modules)))")
    done = subprocess.run([sys.executable, "-I", "-c", script], capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return set(json.loads(done.stdout.splitlines()[-1]))


def _not_stdlib(names: set[str]) -> set[str]:
    """`names` outside the standard library, less what an interpreter loads at its start
    (a `.pth` file's imports: pywin32's on Windows, for one)."""
    return {n for n in names if n.split(".")[0] not in sys.stdlib_module_names} - {
        "__main__", "_virtualenv", "site", "sitecustomize", "usercustomize"} - _at_start()


@functools.cache
def _at_start() -> frozenset[str]:
    """What a bare interpreter has loaded before it runs any code."""
    return frozenset(_loaded(""))


@pytest.mark.parametrize("name", NAMES)
def test_each_name_is_its_home_modules_own_object(name):
    home = importlib.import_module(api.REEXPORTS[name])
    assert getattr(api, name) is getattr(home, name)
    if name in moxi_repo.EXPORTS:
        assert getattr(api, name) is getattr(moxi_repo, name)
    assert name in api.__all__ and name in dir(api)


def test_the_api_hands_out_every_package_export_and_nothing_unasked():
    assert set(moxi_repo.EXPORTS) <= set(api.REEXPORTS)
    assert set(api.REEXPORTS) == set(NAMES)
    with pytest.raises(AttributeError):
        api.no_such_name


def test_the_names_import_with_from():
    done = subprocess.run([sys.executable, "-I", "-c",
                           f"from moxi_repo.api import {', '.join(NAMES)}"],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


def test_importing_the_api_loads_no_module_it_did_not_load_before():
    assert _not_stdlib(_loaded("import moxi_repo.api")) == API_LOADS


def test_a_name_loads_its_home_module_only_when_first_asked_for():
    loaded = _loaded("import moxi_repo.api")
    assert "moxi_repo.committer" not in loaded
    assert "moxi.proc" not in loaded
    asked = _loaded("import moxi_repo.api\nmoxi_repo.api.Spec")
    assert "moxi_repo.committer" in asked
