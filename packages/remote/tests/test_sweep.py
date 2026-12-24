"""The hand sweep: which machines a bare sweep reaches, one line per machine naming each
kind of child, a dry run that changes nothing, and the refusals before any far session."""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from moxi import paths

from moxi_remote import cli, settings, sweep

FAKE_SSH = Path(__file__).with_name("fake_ssh.py")
SYSTEM = ("windows" if sys.platform == "win32" else
          "macos" if sys.platform == "darwin" else "linux")
SHELL = "powershell" if SYSTEM == "windows" else "posix"


def write(module: str, text: str) -> Path:
    path = paths.Layout(module).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def machine_table(tmp_path: Path, name: str, *, roles=(), reach: str = "ssh",
                  modes=()) -> str:
    text = (f"[machines.{name}]\nos = {SYSTEM!r}\nreach = {reach!r}\n"
            f"roles = {json.dumps(list(roles))}\n")
    if reach == "none":
        return text
    log = tmp_path / f"{name}.log"
    ssh = json.dumps([sys.executable, str(FAKE_SSH), *modes, str(log)])
    return text + f"shell = {SHELL!r}\nssh = {ssh}\n"


def remote_table(work_dirs: dict[str, Path], extra: str = "") -> str:
    text = "".join(f"[machines.{name}]\nwork_dir = {json.dumps(str(path))}\n"
                   for name, path in work_dirs.items())
    return text + "[sweep]\nage_hours = 1\n" + extra


def calls(tmp_path: Path, name: str) -> int:
    log = tmp_path / f"{name}.log"
    return len(log.read_text().splitlines()) if log.exists() else 0


def stamp(hours: float) -> str:
    value = dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def marker(path: Path, *, made: str | None, tool: str = "moxi remote run",
           by_hand: bool = False) -> None:
    path.mkdir(parents=True)
    made_line = "" if made is None else f"made={made}\n"
    hand = "by=hand\n" if by_hand else ""
    (path / "moxi-work.marker").write_text(
        f"tool={tool}\njob={path.name}\n{made_line}{hand}", encoding="utf-8")


def link_dir(link: Path, target: Path) -> None:
    if SYSTEM != "windows":
        link.symlink_to(target, target_is_directory=True)
    else:
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                       check=True, capture_output=True)


def every_kind(tmp_path: Path, work: Path) -> None:
    """A work_dir holding one child of each kind the sweep names."""
    work.mkdir(parents=True)
    marker(work / "old", made=stamp(2))
    marker(work / "hand-old", made=stamp(2), by_hand=True)
    marker(work / "young", made=stamp(0))
    marker(work / "hand-young", made=stamp(0), by_hand=True)
    marker(work / "unread", made="not-a-time")
    marker(work / "other-tool", made=stamp(2), tool="another tool")
    (work / "unmarked").mkdir()
    (work / "empty.moxi-sweep").mkdir()
    target = tmp_path / "target"
    marker(target, made=stamp(2))
    link_dir(work / "a-link", target)


def snapshot(root: Path) -> dict[str, bytes | None]:
    return {str(path.relative_to(root)): (path.read_bytes() if path.is_file() else None)
            for path in sorted(root.rglob("*"))}


def configure_box(tmp_path: Path, *modes: str) -> Path:
    work = tmp_path / "box-home" / "moxi-work"
    write("machines", machine_table(tmp_path, "box", roles=["test"], modes=modes))
    write("remote", remote_table({"box": work}))
    return work


def test_a_bare_sweep_reaches_the_machines_holding_a_role_of_sweep_roles(tmp_path, capsys):
    work_dirs = {name: tmp_path / f"{name}-home" / "moxi-work"
                 for name in ("tester", "lane", "plain", "offline")}
    write("machines", machine_table(tmp_path, "tester", roles=["test"])
          + machine_table(tmp_path, "lane", roles=["lane"])
          + machine_table(tmp_path, "plain")
          + machine_table(tmp_path, "offline", roles=["test"], reach="none"))
    write("remote", remote_table(work_dirs))
    assert [m.name for m in sweep.targets([])] == ["tester"]
    assert cli.main(["sweep"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [f"tester: nothing to sweep: {work_dirs['tester']} does not exist there"]
    assert [calls(tmp_path, name) for name in work_dirs] == [1, 0, 0, 0]

    write("remote", remote_table(work_dirs, 'roles = ["lane", "test"]\n'))
    assert [m.name for m in sweep.targets([])] == ["tester", "lane"]
    write("remote", remote_table(work_dirs, "roles = []\n"))
    assert sweep.targets([]) == []
    assert cli.main(["sweep"]) == 0
    note, fix = capsys.readouterr().err.split("  fix: ", 1)
    assert note == "moxi remote sweep: no machine reached by ssh holds a role of " \
                   "sweep.roles, which is empty\n"
    assert fix == "name the machines, or give sweep.roles a role: " \
                  "moxi config set remote sweep.roles --add test\n"


def test_the_no_role_fix_names_the_roles_of_sweep_roles(tmp_path, capsys):
    write("machines", machine_table(tmp_path, "tester", roles=["test"]))
    for roles, named, add, which in ((["ci"], "(ci)", "--role ci", "add ci"),
                                     (["ci", "nightly"], "(ci, nightly)", "--role ci",
                                      "add one of ci, nightly")):
        write("remote", remote_table({}, f"roles = {json.dumps(roles)}\n"))
        assert cli.main(["sweep"]) == 0
        note, fix = capsys.readouterr().err.split("  fix: ", 1)
        assert note.endswith(f"holds a role of sweep.roles {named}\n")
        assert fix.startswith(f"name the machines, or {which} to one's roles")
        # machines' --role replaces the list, so the fix keeps the roles a machine holds.
        assert "moxi machines show NAME" in fix
        assert fix.endswith(f"--role ROLE for each one it holds and {add}\n")
        assert "--role test" not in fix


def test_named_machines_are_swept_whatever_their_roles(tmp_path):
    write("machines", machine_table(tmp_path, "tester", roles=["test"])
          + machine_table(tmp_path, "plain"))
    write("remote", "")
    assert [m.name for m in sweep.targets(["PLAIN", "plain", "tester"])] == ["plain",
                                                                              "tester"]


def test_one_line_per_machine_names_each_kind_of_child(tmp_path, capsys):
    work = configure_box(tmp_path)
    every_kind(tmp_path, work)
    held = work / "held"
    marker(held, made=stamp(2))
    holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                              cwd=held)
    try:
        time.sleep(0.5)
        assert cli.main(["sweep", "box"]) == 0
        assert holder.poll() is None
    finally:
        holder.kill()
        holder.wait()
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1
    line = out[0]
    assert line.startswith("box: removed ")
    removed = line.split("; ")[0].removeprefix("box: removed ").split(", ")
    assert sorted(removed) == ["empty.moxi-sweep", "hand-old (made by hand)", "old"]
    assert "; left live held;" in line
    young = next(part for part in line.split("; ") if part.startswith("left young "))
    assert sorted(young.removeprefix("left young ").split(", ")) == [
        "hand-young (made by hand)", "young"]
    assert "; first seen now unread;" in line
    unmarked = next(part for part in line.split("; ") if part.startswith("not marked: left "))
    assert sorted(unmarked.removeprefix("not marked: left ").split(", ")) == [
        "other-tool", "unmarked"]
    assert line.endswith("; a link: left a-link")
    assert sorted(path.name for path in work.iterdir()) == [
        "a-link", "hand-young", "held", "moxi-sweep.seen", "other-tool", "unmarked",
        "unread", "young"]
    assert (tmp_path / "target" / "moxi-work.marker").exists()


def test_a_dry_run_names_what_would_go_and_changes_nothing(tmp_path, capsys):
    work = configure_box(tmp_path)
    every_kind(tmp_path, work)
    (work / "moxi-sweep.seen").write_bytes(b"gone\tx\t0\n")
    before = snapshot(work)
    assert cli.main(["sweep", "box", "--dry-run"]) == 0
    line = capsys.readouterr().out.strip()
    assert line.startswith("box (dry run): would remove ")
    would = line.split("; ")[0].removeprefix("box (dry run): would remove ").split(", ")
    assert sorted(would) == ["empty.moxi-sweep", "hand-old (made by hand)", "old"]
    assert "; first seen now, not recorded (dry run) unread;" in line
    assert snapshot(work) == before
    assert not list(work.glob("moxi-sweep.seen.*new"))


def test_a_run_dir_marked_by_hand_is_named_made_by_hand(tmp_path, capsys):
    work = configure_box(tmp_path)
    work.mkdir(parents=True)
    marker(work / "worker-job", made=stamp(3), by_hand=True)
    assert cli.main(["sweep", "box"]) == 0
    assert capsys.readouterr().out.strip() == "box: removed worker-job (made by hand)"
    assert not (work / "worker-job").exists()


def test_a_machine_not_reached_is_its_line_and_the_sweep_fails(tmp_path, capsys):
    work = tmp_path / "box-home" / "moxi-work"
    write("machines", machine_table(tmp_path, "down", roles=["test"],
                                    modes=["--fake-drop-call=1"])
          + machine_table(tmp_path, "box", roles=["test"]))
    write("remote", remote_table({"box": work, "down": work}))
    work.mkdir(parents=True)
    assert cli.main(["sweep"]) == 1
    down, box = capsys.readouterr().out.splitlines()
    assert down.startswith("down: not swept: ") and "; fix: " in down
    assert box == f"box: nothing in {work}"


def test_the_timed_sweep_records_each_machine_and_does_not_fail_for_one_unreached(
        tmp_path, capsys):
    work = tmp_path / "box-home" / "moxi-work"
    write("machines", machine_table(tmp_path, "down", roles=["test"],
                                    modes=["--fake-drop-call=1", "--fake-drop-call=2"])
          + machine_table(tmp_path, "box", roles=["test"]))
    write("remote", remote_table({"box": work, "down": work}))
    found = sweep.timed(now=123.0)
    assert found.at == 123.0 and found.problem is None
    assert [(entry.name, entry.swept) for entry in found.machines] == [
        ("down", False), ("box", True)]
    assert found.machines[0].line.startswith("down: not swept:")
    assert found.machines[1].line == (
        f"box: nothing to sweep: {work} does not exist there")
    assert sweep.read_timed() == found
    assert capsys.readouterr().out.splitlines()[0].startswith("down: not swept:")
    assert sweep.main([]) == 0


def test_a_refused_work_dir_is_named_and_nothing_is_made(tmp_path, capsys):
    home = tmp_path / "far-home"
    work = home / "moxi-work"
    home.mkdir()
    (tmp_path / "elsewhere").mkdir()
    link_dir(work, tmp_path / "elsewhere")
    write("machines", machine_table(tmp_path, "box", roles=["test"]))
    write("remote", remote_table({"box": work}))
    assert cli.main(["sweep", "box"]) == 1
    line = capsys.readouterr().out.strip()
    assert line.startswith("box: not swept: ") and "work_dir" in line
    assert list((tmp_path / "elsewhere").iterdir()) == []


def test_an_unknown_name_is_refused_before_remote_config_is_read(tmp_path, monkeypatch,
                                                                  capsys):
    write("machines", machine_table(tmp_path, "box", roles=["test"]))
    monkeypatch.setattr(settings, "read", lambda *a, **k: pytest.fail("read remote config"))
    monkeypatch.setattr(settings, "sweep_roles",
                        lambda *a, **k: pytest.fail("read remote config"))
    assert cli.main(["sweep", "box", "missing"]) == 1
    err = capsys.readouterr().err
    assert "there is no recorded machine 'missing'" in err
    assert "moxi machines add missing" in err
    assert calls(tmp_path, "box") == 0


def test_a_named_machine_with_reach_none_is_refused(tmp_path, capsys):
    write("machines", machine_table(tmp_path, "box", roles=["test"], reach="none"))
    assert cli.main(["sweep", "box"]) == 1
    assert "--reach ssh" in capsys.readouterr().err


def test_report_lines_parse_and_other_output_is_skipped():
    out = (b"login banner\nsweep\tremoved\thand\tjob-1\r\n"
           b"sweep\tunknown-kind\t-\tx\nsweep\tyoung\t-\tname\twith tab\n")
    assert sweep.parse(out) == (sweep.Child("removed", "job-1", by_hand=True),
                                sweep.Child("young", "name\twith tab", by_hand=False))


def test_a_seen_line_cut_short_is_dropped_and_its_run_dir_seen_again(tmp_path, capsys):
    work = configure_box(tmp_path)
    work.mkdir(parents=True)
    marker(work / "unread", made=None)
    assert cli.main(["sweep", "box"]) == 0
    assert capsys.readouterr().out.strip() == "box: first seen now unread"
    seen = work / "moxi-sweep.seen"
    name, checksum, when = seen.read_text(encoding="utf-8").splitlines()[0].split("\t")
    # Another sweep's half-written file renamed over the seen file: its time is cut and
    # its newline never came. Read whole, the cut time is decades ago.
    seen.write_bytes(f"{name}\t{checksum}\t{when[:4]}".encode())
    assert cli.main(["sweep", "box"]) == 0
    assert capsys.readouterr().out.strip() == "box: first seen now unread"
    assert (work / "unread").is_dir()
    assert seen.read_text(encoding="utf-8").endswith("\n")


def test_a_sweep_is_given_a_copy_of_this_env(tmp_path, monkeypatch):
    """One machine's sweep gets a copy of this process's env."""
    work = configure_box(tmp_path)
    calls = []
    real_run = subprocess.run

    def run(argv, *args, **kwargs):
        calls.append(kwargs.get("env", None))
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv("MOXI_START_MARK", "from-this-process")
    assert cli.main(["sweep", "box"]) == 0
    assert len(calls) == 1
    env = calls[0]
    assert isinstance(env, dict) and env is not os.environ
    assert env == dict(os.environ)
    assert env["MOXI_START_MARK"] == "from-this-process"
    assert not work.exists()


UV = shutil.which("uv")


@pytest.mark.parametrize(("kind", "detail", "words"), [
    ("cleared", "3 2147483648", "uv's cache: removed 3 editable builds and pruned; "
                                "2.00 GiB came free"),
    ("cleared", "1 -", "uv's cache: removed 1 editable build and pruned; free space not read"),
    ("would-clear", "2", "uv's cache: would remove 2 editable builds and prune"),
    ("live", "a-1 b-2", "uv's cache: left for the next sweep while a run is live: a-1 b-2"),
    ("in-use", "0", "uv's cache: another uv uses it, left for the next sweep"),
    ("in-use", "4", "uv's cache: removed 4 editable builds; another uv uses it, so the "
                    "prune is left for the next sweep"),
    ("failed", "error: disk", "uv's cache: uv cache prune failed: error: disk"),
    ("no-uv", "-", "uv's cache: no uv there"),
    ("link", "/c/uv", "uv's cache: /c/uv is a link: left"),
    ("other", "/c/uv", "uv's cache: no editable builds folder in /c/uv: left"),
])
def test_a_machines_line_says_what_the_sweep_did_with_uvs_cache(kind, detail, words):
    result = sweep.Result("box", "/w/moxi-work", uv=sweep.UvCache(kind, detail))
    assert sweep.line(result) == f"box: {words}"


@pytest.mark.skipif(UV is None, reason="no uv on PATH")
@pytest.mark.parametrize("on", [True, False], ids=["on", "off"])
def test_a_sweep_by_hand_clears_uvs_cache_only_with_its_setting(tmp_path, capsys,
                                                                monkeypatch, on):
    work = configure_box(tmp_path)
    if on:
        write("remote", remote_table({"box": work}, "prune_uv_cache = true\n"))
    work.mkdir(parents=True)
    cache = tmp_path / "uv-cache"
    build = cache / "sdists-v10" / "editable" / "0123abcd" / "rev1"
    build.mkdir(parents=True)
    (build / "built").write_text("x", encoding="utf-8")
    monkeypatch.setenv("UV_CACHE_DIR", str(cache))
    monkeypatch.setenv("UV_OFFLINE", "1")
    assert cli.main(["sweep", "box"]) == 0
    line = capsys.readouterr().out.strip()
    if on:
        assert "uv's cache: removed 1 editable build and pruned; " in line
        assert not build.exists()
    else:
        assert "uv's cache" not in line
        assert build.exists()
