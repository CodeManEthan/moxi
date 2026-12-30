"""The lazy store and the commands that show its privacy."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing

import pytest

from moxi import files
from moxi_tracker import cli, doctor, store


def test_status_and_doctor_leave_a_missing_store_absent(capsys):
    path = store.store_path()
    assert cli.main(["status"]) == 0
    output = capsys.readouterr().out
    assert str(path) in output
    assert "Not created yet" in output
    assert "Reports: 0" in output
    assert "Places:  0" in output

    assert cli.main(["status", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["store"] == {"path": str(path), "exists": False, "private": None}
    assert result["reports"] == result["places"] == 0
    row, door_row = doctor.rows()
    assert row.state == "ok"
    assert "not created yet" in row.detail
    assert (door_row.name, door_row.state, door_row.detail) == ("door", "ok", "off")
    assert not path.parent.exists()


def test_the_empty_store_is_versioned_and_private(capsys):
    path = store.store_path()
    with closing(store.open_store()) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (5,)
    with closing(store.open_store()) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (5,)
    assert files.is_private(path.parent)
    assert files.is_private(path)

    before = sorted(path.parent.iterdir())
    assert cli.main(["status"]) == 0
    assert "Private" in capsys.readouterr().out
    assert cli.main(["status", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["store"] == {"path": str(path), "exists": True, "private": True}
    assert result["reports"] == result["places"] == 0
    row, _ = doctor.rows()
    assert row.state == "ok"
    assert row.detail == f"{path}: private"
    assert sorted(path.parent.iterdir()) == before


@pytest.mark.parametrize("steps", [1, 2])
def test_a_store_at_an_older_schema_reaches_the_newest(steps):
    path = store.store_path()
    files.private_dir(path.parent)
    with closing(sqlite3.connect(path)) as conn:
        for step in store._SCHEMA[1:steps + 1]:
            conn.executescript(step)
        conn.execute(f"PRAGMA user_version = {steps + 1}")
        conn.commit()
    path.chmod(0o600)
    with closing(store.open_store()) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (len(store._SCHEMA),)
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"door_keys", "door_refusals", "lookup_key", "lookup_answers",
            "lookup_calls", "asks"} <= tables


@pytest.mark.parametrize("target", ["file", "directory"])
def test_doctor_names_the_path_with_loose_permissions_and_gives_a_repair(target, capsys):
    with closing(store.open_store()):
        pass
    path = store.store_path()
    if target == "directory":
        path = path.parent
    if sys.platform == "win32":
        subprocess.run(["icacls", str(path), "/grant", "*S-1-1-0:R"], check=True)
        fix = "powershell.exe"
    else:
        mode = "700" if target == "directory" else "600"
        path.chmod(int(mode, 8) | 0o044)
        fix = f"chmod {mode}"
    assert not files.is_private(path)

    row, = doctor.rows()
    assert row.state == "fail"
    assert str(path) in row.detail
    assert row.fix_command.startswith(fix)
    assert cli.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["store"]["private"] is False
    assert not files.is_private(path)
