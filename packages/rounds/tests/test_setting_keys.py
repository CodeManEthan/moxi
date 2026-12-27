"""rounds' guard names every setting it reads (`guards.SETTING_KEYS`), and its file loads
where turns knows no such name.

Each sample writes rounds' config with the guard's switch on and one project whose
`watched_paths` watch its `packages/*/pyproject.toml`, and returns a write of a file. The
guard reads rounds' settings through a reader that checks the whole config. That check reads
other keys only to say whether the config is valid, so it is taken out here, and what the
guard itself reads is left."""

from __future__ import annotations

import importlib
import textwrap

import pytest
from moxi import cli
from moxi.paths import home
from moxi_dev.setting_keys import Sample, check_setting_keys

from moxi_rounds import guards, paths, watching
from moxi_rounds import settings as own

turns = pytest.importorskip("moxi_turns")

WATCHED = """\
    [watched_paths_guard]
    enabled = true

    [projects.proj-a]
    watched_paths = [
      { pattern = "packages/*/pyproject.toml", note = "A package's pyproject.", skills = ["layout-review"] },
    ]
    """

#: Why a key the guard reads moves no verdict: it adds a line or none, and never refuses.
NO_VERDICT = ("the guard never refuses, so what a project's watched_paths match moves no "
              "verdict")


def write(where: str, *, tool: str = "Write", harness: str = "claude"):
    """A sample's call: a write of the file at `where`, relative to the project's root, or
    in a folder of no project when it starts with `/`."""
    def make(env):
        watching.forget()
        home_dir = home(env)
        root = home_dir / "roots" / "proj-a"
        (root / "packages" / "core").mkdir(parents=True)
        assert cli.main(["projects", "add", "proj-a", "--root", str(root)]) == 0
        config = paths.LAYOUT.config_file(env)
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(textwrap.dedent(WATCHED), encoding="utf-8")
        target = (home_dir / "elsewhere" / where[1:] if where.startswith("/")
                  else root / where)
        if harness == "codex":
            return turns.ToolCall("codex", "s-1", None, "apply_patch", "t-1", {
                "command": f"*** Begin Patch\n*** Add File: {target.as_posix()}\n+x\n"
                           "*** End Patch\n"}, str(root), None, env)
        field = {"Write": "content", "Edit": "new_string"}[tool]
        return turns.ToolCall("claude", "s-1", None, tool, "t-1",
                              {"file_path": str(target), field: "x"}, str(root), None, env)
    return make


def test_the_guard_names_the_settings_it_reads(monkeypatch):
    monkeypatch.setattr(own, "check", lambda settings: settings)
    check_setting_keys("rounds", guards, {
        watching.NAME: [
            Sample("line", write("packages/core/pyproject.toml")),
            Sample("line", write("packages/new/pyproject.toml", harness="codex")),
            Sample("pass", write("packages/core/README.md", tool="Edit")),
            Sample("pass", write("/pyproject.toml")),
        ],
    }, left_out={watching.NAME: {"projects": NO_VERDICT}})


def test_the_guards_load_with_a_loader_that_knows_only_guards():
    """turns' loader takes the file by its `GUARDS` alone, as the loader of turns 0.2.11,
    the first on PyPI, does: it reads no other name of the file, so one that knows no
    `SETTING_KEYS` takes the same guard."""
    read = []

    class File:
        def __getattr__(self, name):
            read.append(name)
            return getattr(guards, name)

    class Entry:
        name = "rounds"

        def load(self):
            return File()

    guard_id = f"rounds.{watching.NAME}"
    loaded = importlib.import_module("moxi_turns.guards").load(
        on=[guard_id], entries=[Entry()], switches=lambda module, key: (False, None),
        sessions=lambda target: (False, None))
    assert not loaded.problems
    assert [o.id for o in loaded.on] == [guard_id]
    assert set(read) == {"GUARDS"}
