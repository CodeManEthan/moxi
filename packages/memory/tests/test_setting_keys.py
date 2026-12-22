"""memory's guard names every setting it reads (`guards.SETTING_KEYS`), and its file loads
where turns knows no such name.

Each sample is a call in a snapshot seat: a run folder whose protected paths name a live
notes folder, stamped into the call's environment as a launch stamps it. `in_seat` reads
memory's settings through its whole check, so the keys that check reads are read too; they
stay out, each with its reason."""

from __future__ import annotations

import importlib
import os
from pathlib import Path

from moxi import modules
from moxi.paths import Layout, home
from moxi_dev.setting_keys import Sample, check_setting_keys

from moxi_memory import guards, settings, snapshot_guard, snapshot_seat

turns = modules.load("turns").api


#: Why a key that only memory's own check of its config reads stays out: the check says
#: whether the config is valid, and the guard is on where it isn't, whichever key is wrong.
CHECKED = ("read by memory's config check only, to say whether the config is valid; one "
           "that isn't turns the guard on")
#: The same for a key that names places.
PLACE = "a place on this machine, read by memory's config check only"

#: The keys the guard reads that it doesn't name, with the reason.
LEFT_OUT = {
    **{key: PLACE for key in ("export.dirs", *settings.PATH_LISTS)},
    **{key: CHECKED for key in (
        # keep-sorted start
        "export.sets",
        "harnesses",
        "index.tail_chars",
        "prompt_note.wait_ms",
        "recall.chat.drop_after_s",
        "recall.chat.running_max",
        "recall.max_points",
        "recall.prefetch_hits",
        "redact.sets",
        "snapshot.flag_share",
        "snapshot.marker_min_words",
        "snapshot.near_hours",
        "snapshot.review_days",
        "snapshot.review_shown",
        # keep-sorted end
    )},
}


def seat(env: dict[str, str], *, guard_on: bool = True
         ) -> tuple[dict[str, str], Path, Path]:
    """A seat in the home `env` names: the call's environment, with the stamp, its live
    notes folder and its work folder. With `guard_on` false, memory's config turns the
    guard off."""
    snapshot_guard.reset()
    home_dir = home(env)
    notes_dir = home_dir / "notes"
    work_dir = home_dir / "snapshot" / "runs" / "r1" / "work"
    run_dir = work_dir.parent
    for made_dir in (notes_dir, work_dir):
        made_dir.mkdir(parents=True)
    snapshot_seat.write_protected(run_dir, snapshot_seat.Protected(
        str(home_dir / "snapshot"), str(run_dir),
        (snapshot_seat.ProtectedPath(snapshot_seat.KIND_NOTES, str(notes_dir),
                                     os.path.realpath(notes_dir)),),
        str(work_dir)))
    if not guard_on:
        config = Layout("memory").config_file(env)
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text("[guard]\nsnapshot_read = false\n", encoding="utf-8")
    return {**env, snapshot_guard.SNAPSHOT_ENV: str(run_dir)}, notes_dir, work_dir


def claude(tool: str, field: str, where: str, *, guard_on: bool = True):
    def make(env):
        env, notes_dir, work_dir = seat(env, guard_on=guard_on)
        file = (notes_dir if where == "notes" else work_dir) / "a.md"
        tool_input = {"file_path": str(file)}
        if field:
            tool_input[field] = "x"
        return turns.ToolCall("claude", "s-1", None, tool, "t-1", tool_input,
                              str(work_dir), None, env)
    return make


def codex(command: str):
    def make(env):
        env, _, work_dir = seat(env)
        return turns.ToolCall("codex", "s-1", None, "Bash", "t-1", {"command": command},
                              str(work_dir), None, env)
    return make


def test_the_guard_names_the_settings_it_reads():
    check_setting_keys("memory", guards, {
        snapshot_guard.GUARD_NAME: [
            Sample("pass", claude("Read", "", "work")),
            Sample("refuse", claude("Write", "content", "notes")),
            Sample("pass", codex("ls")),
            Sample("refuse", codex("curl http://127.0.0.1:8080/")),
            Sample("pass", claude("Read", "", "work", guard_on=False)),
        ],
    }, left_out={snapshot_guard.GUARD_NAME: LEFT_OUT})


def test_the_guards_load_with_a_loader_that_knows_only_guards():
    """turns' loader takes the file by its `GUARDS` alone, as the loader of turns 0.2.11,
    the floor, does: it reads no other name of the file, so one that knows no
    `SETTING_KEYS` takes the same guard."""
    read = []

    class File:
        def __getattr__(self, name):
            read.append(name)
            return getattr(guards, name)

    class Entry:
        name = "memory"

        def load(self):
            return File()

    loaded = importlib.import_module("moxi_turns.guards").load(
        on=[snapshot_guard.GUARD_ID], entries=[Entry()],
        switches=lambda module, key: (False, None), sessions=lambda target: (True, None))
    assert not loaded.problems
    assert [o.id for o in loaded.on] == [snapshot_guard.GUARD_ID]
    assert set(read) == {"GUARDS"}
