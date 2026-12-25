"""notes' guard names every setting it reads (`guards.SETTING_KEYS`), and its guards file
loads with the lowest turns notes' floor admits."""

from __future__ import annotations

import dataclasses
import importlib
from pathlib import Path

import moxi.config
from moxi_dev.setting_keys import Sample, check_setting_keys
from moxi_turns import ToolCall

from moxi_notes import guards

#: The home folder the sample calls name, a made-up one.
HOME = "/home/quillon"


def writing(*, spells_home: bool, under_root: bool = True, prefix: str | None = None):
    """A Claude `Write` of a note that spells the call's home folder (`HOME`) or of a plain
    one, to a file under the notes root or outside it, with notes' `root` set to the new
    home's `notes` folder and `prefix` when given."""
    def make(env):
        home = Path(env["HOME"])
        root = home / "notes"
        root.mkdir(parents=True, exist_ok=True)
        moxi.config.set_value("notes", "root", str(root), by="test")
        if prefix is not None:
            moxi.config.set_value("notes", "prefix", prefix, by="test")
        target = root / "a.md" if under_root else home / "elsewhere.md"
        text = f"see {HOME}/projects/x\n" if spells_home else "a plain note\n"
        return ToolCall(harness="claude", session_id="s1", agent_id=None, tool="Write",
                        input={"file_path": str(target), "content": text},
                        cwd=str(home), env={**env, "HOME": HOME})
    return make


def test_the_guard_names_the_settings_it_reads():
    check_setting_keys("notes", guards, {
        "home-paths": [Sample("line", writing(spells_home=True)),
                       Sample("line", writing(spells_home=True, prefix="work")),
                       Sample("pass", writing(spells_home=False)),
                       Sample("pass", writing(spells_home=True, under_root=False))],
    }, left_out={"home-paths": {
        "root": "the folder of the user's notes, a place on their machine",
        "exclude": "folders on the user's machine; the guard reads it only as notes' "
                   "settings are read as paths",
    }})


#: The fields of turns' `Guard` in moxi-turns 0.2.11, the first turns on PyPI, older
#: than the lowest notes' requirement admits.
FLOOR_FIELDS = ("name", "calls", "who", "match", "match_flags", "judge", "deny", "wants",
                "on_error", "deadline_ms", "switch", "sessions", "doc", "step")


def floor_load(module: str) -> list:
    """The guards of `module` as moxi-turns 0.2.11's loader reads them: it imports the
    module, takes its `GUARDS`, a tuple or list of `Guard`s, and reads no other name. A
    guard that sets a field 0.2.11's `Guard` doesn't have fails, as that turns refuses the
    whole file."""
    space = importlib.import_module(module)
    rows = getattr(space, "GUARDS", None)
    assert isinstance(rows, (tuple, list)), "it defines no GUARDS tuple"
    for row in rows:
        assert dataclasses.is_dataclass(row) and type(row).__name__ == "Guard"
        unknown = [f.name for f in dataclasses.fields(row) if f.name not in FLOOR_FIELDS
                   and getattr(row, f.name) != f.default]
        assert not unknown, f"{row.name} sets {unknown}, which turns 0.2.11 doesn't know"
    return list(rows)


def test_the_guards_load_with_the_floors_turns():
    rows = floor_load("moxi_notes.guards")
    assert [g.name for g in rows] == ["home-paths"]
    assert set(guards.SETTING_KEYS) == {g.name for g in rows}
