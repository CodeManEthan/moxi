"""The safety reads and removal steps for an owned folder: who uses it, whether it is
quiet, the trash move with its log and retry, and the tree delete."""

from __future__ import annotations

import os
import random
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from moxi import files, owned

#: A process that says it is up and then waits; its tie to the place is set by the test.
WAITER = "import os, sys, time; print('up', os.getpid(), flush=True); time.sleep(60)"
#: A process that holds the file named on its stdin open, so nothing else names the place.
HOLDER = ("import os, sys, time; held = open(sys.stdin.readline().strip(), 'w'); "
          "print('up', os.getpid(), flush=True); time.sleep(60)")


def _started(argv, *, place: Path, **how) -> tuple[subprocess.Popen, str]:
    process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               text=True, **how)
    process.stdin.write(f"{place / 'held.txt'}\n")
    process.stdin.flush()
    said, pid = process.stdout.readline().split()
    assert said == "up"
    return process, pid


def _users(place: Path, read) -> list[str]:
    return [one.split(" (")[0] for one in owned.Processes(reads=(read,)).using([place])]


@pytest.mark.parametrize("tie", ["cwd", "open file", "argument word", "env value"])
def test_a_process_using_the_place_by_each_field_is_named(tmp_path, tie):
    place = tmp_path / "place"
    place.mkdir()
    code, how, read = WAITER, {}, None
    if tie == "cwd":
        how, read = {"cwd": place}, owned.cwd
    elif tie == "open file":
        code, read = HOLDER, owned.open_files
    elif tie == "argument word":
        how, read = {}, owned.argument_words
    else:
        how = {"env": {**os.environ, "OWNED_TEST_PLACE": str(place)}}
        read = owned.env_values
    argv = [sys.executable, "-c", code]
    if tie == "argument word":
        argv.append(f"--out={place / 'out.log'}")
    process, pid = _started(argv, place=place, **how)
    try:
        users = _users(place, read)
    finally:
        process.kill()
        process.communicate(timeout=30)

    assert f"pid {pid}" in users


@pytest.mark.skipif(sys.platform == "darwin",
                    reason="macOS shows no other process's mapped files")
def test_the_mapped_files_of_a_process_are_named(tmp_path):
    place = tmp_path / "a place"
    place.mkdir()
    (place / "held.txt").write_text("some text", encoding="utf-8")
    code = ("import mmap, os, sys, time; held = open(sys.stdin.readline().strip(), 'rb'); "
            "seen = mmap.mmap(held.fileno(), 0, access=mmap.ACCESS_READ); "
            "print('up', os.getpid(), flush=True); time.sleep(60)")
    process, pid = _started([sys.executable, "-c", code], place=place)
    try:
        users = _users(place, owned.mapped_files)
    finally:
        process.kill()
        process.communicate(timeout=30)

    assert f"pid {pid}" in users


def test_the_maps_of_a_process_give_each_file_once_and_a_deleted_one_by_its_name(tmp_path):
    there = tmp_path / "kept (deleted)"
    there.write_text("", encoding="utf-8")
    line = "7f0000000000-7f0000001000 r--p 00000000 00:1f 257 {}\n"
    text = ("7f0000002000-7f0000003000 rw-p 00000000 00:00 0 \n"
            + line.format("                 [stack]")
            + line.format("/work/a b/lib.so") * 2
            + line.format("/work/gone.so (deleted)")
            + line.format("/work/gone.so")
            + line.format(there))
    assert owned._mapped_in(text.encode()) == ["[stack]", "/work/a b/lib.so",
                                               "/work/gone.so", str(there)]


@pytest.mark.parametrize(("name", "expected"), [
    pytest.param(r"/work/line\012break.so", [r"/work/line\012break.so", "/work/line\nbreak.so"],
                 id="newline or literal escape"),
    pytest.param(r"/work/line\012break.so (deleted)",
                 [r"/work/line\012break.so", "/work/line\nbreak.so"], id="deleted newline"),
    pytest.param("/work/ends.so ", ["/work/ends.so "], id="trailing space"),
    pytest.param("/work/ends.so\t", ["/work/ends.so\t"], id="trailing tab"),
    pytest.param("/work/ends.so\r", ["/work/ends.so\r"], id="trailing carriage return"),
])
def test_the_maps_preserve_ambiguous_escapes_and_trailing_whitespace(name, expected):
    line = f"7f0000000000-7f0000001000 r--p 00000000 00:1f 257   {name}\n"

    assert owned._mapped_in(line.encode()) == expected


def test_maps_match_a_path_with_literal_escapes_and_newlines(tmp_path, monkeypatch):
    place = tmp_path / ("line\nbreak" + r"\012literal")
    spelling = str(place / "lib.so").replace("\n", r"\012")
    line = f"7f0000000000-7f0000001000 r--p 00000000 00:1f 257 {spelling}\n"
    table = [(7, "mapped", tuple(owned._mapped_in(os.fsencode(line)))),
             (9, "other", (spelling,))]
    monkeypatch.setattr(owned, "process_table", lambda **_how: table)

    assert owned.Processes().using([place]) == [f"pid 7 (mapped): {spelling}"]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only Linux has maps")
@pytest.mark.parametrize("filename", [
    pytest.param("line\nbreak.so", id="newline"),
    pytest.param("ends.so ", id="trailing space"),
])
def test_the_mapped_files_of_a_process_keep_unusual_filenames(tmp_path, filename):
    path = tmp_path / filename
    path.write_bytes(b"mapped text")
    code = ("import mmap, sys; "
            "held = open(sys.argv[1], 'rb'); "
            "seen = mmap.mmap(held.fileno(), 0, access=mmap.ACCESS_READ); held.close(); "
            "print('up', flush=True); sys.stdin.read()")
    with subprocess.Popen([sys.executable, "-P", "-c", code, str(path)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as process:
        try:
            assert process.stdout.readline() == "up\n"
            processes = owned.Processes(reads=(owned.mapped_files,))
            assert any(one.startswith(f"pid {process.pid} (")
                       for one in processes.using([tmp_path]))
            assert any(one.startswith(f"pid {process.pid} (") and one.endswith(f": {path}")
                       for one in processes.using([path]))
        finally:
            process.stdin.close()
            process.wait(timeout=10)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only Linux has maps")
def test_the_maps_name_the_files_psutil_does():
    import psutil

    process, _pid = _started([sys.executable, "-c", WAITER], place=Path("/"))
    try:
        seen = psutil.Process(process.pid)
        theirs = {one.path for one in seen.memory_maps() if one.path.startswith("/")}
        ours = {path for path in owned.mapped_files(seen) if path.startswith("/")}
    finally:
        process.kill()
        process.communicate(timeout=30)

    assert theirs and ours == theirs


def test_a_process_with_no_tie_to_the_place_is_not_named(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    process, pid = _started([sys.executable, "-c", WAITER], place=tmp_path)
    try:
        users = [one.split(" (")[0] for one in owned.Processes().using([place])]
    finally:
        process.kill()
        process.communicate(timeout=30)

    assert f"pid {pid}" not in users


def test_a_field_that_can_t_be_read_counts_as_nothing(tmp_path):
    def refused(_process):
        raise PermissionError("refused")

    assert owned.Processes(reads=(refused,)).using([tmp_path]) == []


def _compared_one_by_one(table, at) -> list[str]:
    """What `using` must answer: every path of every process held against every place,
    in the order read, the first that fits named."""
    dirs_at = {os.path.normcase(str(one)).rstrip(os.sep) for one in at}
    found = []
    for pid, name, used in table:
        for one in used:
            path = os.path.normcase(one)
            if any(path == at_dir or path.startswith(at_dir + os.sep)
                   for at_dir in dirs_at):
                found.append(f"pid {pid} ({name}): {one}")
                break
    return found


def _using(monkeypatch, table, at) -> list[str]:
    monkeypatch.setattr(owned, "process_table", lambda **_how: table)
    return owned.Processes().using(at)


#: The root the made-up paths stand under, as this system writes one.
ROOT = "C:\\" if sys.platform == "win32" else "/"


def _path(*parts: str) -> str:
    return ROOT + os.sep.join(parts)


@pytest.mark.parametrize("asked, fits", [
    pytest.param(_path("a", "b"), [_path("a", "b"), _path("a", "b", "c", "d")],
                 id="itself and below"),
    pytest.param(_path("a", "b") + os.sep, [_path("a", "b"), _path("a", "b", "c", "d")],
                 id="asked with a separator at its end"),
    pytest.param(_path("a", "bc"), [_path("a", "bc")], id="a neighbour's longer name"),
    pytest.param(_path("a", "none"), [], id="nothing there"),
])
def test_only_a_path_at_or_under_the_place_counts(monkeypatch, asked, fits):
    paths = [_path("a"), _path("a", "b"), _path("a", "b-c"), _path("a", "b c"),
             _path("a", "b.c"), _path("a", "b", "c", "d"), _path("a", "bc"), _path("z")]
    table = [(at, "one", (path,)) for at, path in enumerate(paths)]

    assert _using(monkeypatch, table, [asked]) == [
        f"pid {paths.index(path)} (one): {path}" for path in fits]


def test_every_path_is_under_the_root(monkeypatch):
    table = [(7, "late", (_path("z"), _path("a"))), (3, "early", (_path("a", "b"),)),
             (5, "idle", ())]

    assert _using(monkeypatch, table, [Path(ROOT)]) == [
        f"pid 7 (late): {_path('z')}", f"pid 3 (early): {_path('a', 'b')}"]


def test_a_process_is_named_once_by_the_first_path_read_in_the_order_read(monkeypatch):
    table = [(9, "two", (_path("else"), _path("b", "z"), _path("a", "a"), _path("b"))),
             (2, "one", (_path("a"),))]

    assert _using(monkeypatch, table, [_path("a"), _path("b")]) == [
        f"pid 9 (two): {_path('b', 'z')}", f"pid 2 (one): {_path('a')}"]


def test_a_doubled_separator_inside_a_path_is_read_as_it_stands(monkeypatch):
    doubled = _path("a", "", "b", "c")
    table = [(1, "one", (doubled,))]

    assert _using(monkeypatch, table, [_path("a")]) == [f"pid 1 (one): {doubled}"]
    assert _using(monkeypatch, table, [_path("a", "b")]) == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows alone folds case and /")
def test_on_windows_case_and_a_forward_slash_make_no_difference(monkeypatch):
    table = [(1, "one", ("c:/Work/PLACE/File.txt",)), (2, "two", ("C:\\work\\placed",))]

    assert _using(monkeypatch, table, [Path("C:\\work\\Place")]) == [
        "pid 1 (one): c:/Work/PLACE/File.txt"]


@pytest.mark.parametrize("seed", range(8))
def test_many_made_up_paths_answer_as_comparing_each_one_by_one(monkeypatch, seed):
    made = random.Random(seed)
    names = ["a", "b", "ab", "a-b", "a b", "a.b", "a0", "A", "B", "é", "\udc80", ""]
    separators = [os.sep] * 4 + [os.sep * 2] + ([os.altsep] if os.altsep else [])

    def path() -> str:
        return ROOT + "".join(made.choice(names) + made.choice(separators)
                              for _ in range(made.randint(0, 4))) + made.choice(names)

    table = [(made.randint(1, 99), f"p{at}", tuple(path() for _ in range(made.randint(0, 9))))
             for at in range(60)]
    monkeypatch.setattr(owned, "process_table", lambda **_how: table)
    processes = owned.Processes()
    asked = [[path() for _ in range(made.randint(0, 3))] for _ in range(300)]
    asked += [[Path(one) for one in places] for places in asked]
    asked += [[ROOT], [Path(ROOT)]]

    answers = [processes.using(places) for places in asked]

    assert answers == [_compared_one_by_one(table, places) for places in asked]
    assert 100 < sum(map(bool, answers)) < len(answers) - 50


def test_a_path_list_value_naming_the_place_counts():
    parts = owned._parts(f"--x=a{os.pathsep}b")

    assert {f"a{os.pathsep}b", "a", "b"} <= set(parts)


def test_changed_since_names_an_entry_written_after_the_moment_and_nothing_before(
        tmp_path):
    place = tmp_path / "place"
    (place / "inner").mkdir(parents=True)
    (place / "inner" / "old.txt").write_text("old")
    later_s = time.time() + 60

    assert owned.changed_since(place, later_s) is None

    before_s = time.time() - 1
    assert owned.changed_since(place, before_s) is not None


def test_changed_since_names_an_entry_that_can_t_be_read(tmp_path):
    assert owned.changed_since(tmp_path / "gone", time.time()) == str(tmp_path / "gone")


def test_a_dir_moved_to_the_trash_is_deleted_there_and_its_lines_written(tmp_path):
    place = tmp_path / "place"
    (place / "deep").mkdir(parents=True)
    (place / "deep" / "file.txt").write_text("x")
    log = owned.TrashLog(tmp_path / "trash", tmp_path / "trash.jsonl")

    moved = owned.move_to_trash(place, log.trash_dir, "job-1",
                                **log.callbacks(place, {"owner": "job-1"}))

    assert moved == tmp_path / "trash" / "job-1"
    assert not place.exists() and not moved.exists()
    lines = files.read_records(log.log_file)
    assert [(one["act"], one["entry"], one["owner"]) for one in lines] == [
        (owned.RENAMED, "job-1", "job-1"), (owned.DELETED, "job-1", "job-1")]
    assert lines[0]["place"] == str(place) and lines[1]["gone"] is True


def test_a_trash_entry_of_the_same_name_keeps_the_dir(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    (tmp_path / "trash" / "job-1").mkdir(parents=True)

    moved = owned.move_to_trash(place, tmp_path / "trash", "job-1")

    assert isinstance(moved, owned.NotMoved)
    assert place.is_dir()


def test_a_rename_line_that_can_t_be_written_keeps_the_dir(tmp_path):
    place = tmp_path / "place"
    place.mkdir()

    def refused(_entry):
        raise OSError("the log can't be written")

    moved = owned.move_to_trash(place, tmp_path / "trash", "job-1", on_rename=refused)

    assert moved == owned.NotMoved("the log can't be written")
    assert place.is_dir()


def test_a_failed_rename_keeps_the_dir(tmp_path, monkeypatch):
    place = tmp_path / "place"
    place.mkdir()

    def across(_src, _dst):
        raise OSError(18, "Invalid cross-device link")

    monkeypatch.setattr(owned.os, "rename", across)
    moved = owned.move_to_trash(place, tmp_path / "trash", "job-1")
    monkeypatch.undo()

    assert moved == owned.NotMoved("Invalid cross-device link")
    assert place.is_dir()


def _log_with(tmp_path, **entries) -> owned.TrashLog:
    log = owned.TrashLog(tmp_path / "trash", tmp_path / "trash.jsonl")
    for name, acts in entries.items():
        (log.trash_dir / name / "inner").mkdir(parents=True)
        for act in acts:
            log.write(act, log.trash_dir / name, {"entry": name, "owner": name})
    return log


def test_the_retry_deletes_only_an_entry_its_log_names_with_no_delete_line(tmp_path):
    log = _log_with(tmp_path, half=[owned.RENAMED], done=[owned.RENAMED, owned.DELETED],
                    foreign=[])

    found, timed_out = log.retry(removing=True, out_of_time=lambda: False, limit_s=60)

    fates = {one.name: one.fate for one in found}
    assert fates == {"half": owned.DELETED, "done": owned.LEFT, "foreign": owned.LEFT}
    assert not timed_out
    assert not (log.trash_dir / "half").exists()
    assert (log.trash_dir / "done").is_dir() and (log.trash_dir / "foreign").is_dir()
    last = files.read_records(log.log_file)[-1]
    assert (last["act"], last["entry"], last["owner"], last["gone"]) == (
        owned.DELETED, "half", "half", True)


def test_the_retry_deletes_again_after_a_delete_left_parts(tmp_path):
    log = _log_with(tmp_path, partial=[owned.RENAMED])
    log.write(owned.DELETED, log.trash_dir / "partial",
              {"entry": "partial", "owner": "partial", "gone": False})

    found, timed_out = log.retry(removing=True, out_of_time=lambda: False, limit_s=60)

    assert [(one.name, one.fate) for one in found] == [("partial", owned.DELETED)]
    assert not timed_out and not (log.trash_dir / "partial").exists()
    assert files.read_records(log.log_file)[-1]["gone"] is True


def test_the_retry_deletes_nothing_when_not_removing_or_out_of_time(tmp_path):
    log = _log_with(tmp_path, half=[owned.RENAMED])

    [dry], _ = log.retry(removing=False, out_of_time=lambda: False, limit_s=60)
    [late], timed_out = log.retry(removing=True, out_of_time=lambda: True, limit_s=120)

    assert dry.fate == owned.WOULD_DELETE
    assert late.fate == owned.LEFT and "the run passed 120 seconds" in late.why
    assert timed_out
    assert (log.trash_dir / "half").is_dir()


def test_the_retry_of_an_absent_trash_finds_nothing(tmp_path):
    log = owned.TrashLog(tmp_path / "trash", tmp_path / "trash.jsonl")

    assert log.retry(removing=True, out_of_time=lambda: False, limit_s=60) == ([], False)


def _link_or_skip(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"this account can't make a link: {exc}")


def test_the_tree_delete_follows_no_link(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    doomed = tmp_path / "doomed"
    (doomed / "inner").mkdir(parents=True)
    (doomed / "inner" / "file.txt").write_text("x")
    _link_or_skip(doomed / "link", outside)

    owned.delete(doomed)

    assert not doomed.exists()
    assert (outside / "keep.txt").read_text() == "keep"


def test_windows_tree_delete_clears_a_read_only_file_and_tries_again(tmp_path, monkeypatch):
    doomed = tmp_path / "doomed"
    doomed.mkdir()
    read_only = doomed / "read-only.txt"
    read_only.write_text("x")
    read_only.chmod(stat.S_IREAD)
    real_unlink = os.unlink
    refused = 0

    def unlink(path):
        nonlocal refused
        if not (os.stat(path).st_mode & stat.S_IWUSR):
            refused += 1
            raise PermissionError(path)
        real_unlink(path)

    monkeypatch.setattr(owned.sys, "platform", "win32")
    monkeypatch.setattr(owned.os, "unlink", unlink)
    owned.delete(doomed)

    assert refused == 1 and not doomed.exists()


def test_the_tree_delete_leaves_a_link_given_as_the_dir(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    _link_or_skip(tmp_path / "link", outside)

    owned.delete(tmp_path / "link")

    assert (outside / "keep.txt").read_text() == "keep"


def test_the_tree_delete_leaves_an_entry_on_another_device(tmp_path, monkeypatch):
    doomed = tmp_path / "doomed"
    (doomed / "mounted").mkdir(parents=True)
    (doomed / "mounted" / "file.txt").write_text("x")
    real_entry_stat = owned.entry_stat

    def entry_stat(entry):
        found = real_entry_stat(entry)
        if entry.name != "mounted":
            return found
        fields = list(found)
        fields[2] = found.st_dev + 1
        return os.stat_result(fields)

    monkeypatch.setattr(owned, "entry_stat", entry_stat)
    owned.delete(doomed)
    monkeypatch.undo()

    assert (doomed / "mounted" / "file.txt").is_file()


def _on_another_device(found: os.stat_result) -> os.stat_result:
    fields = list(found)
    fields[2] = found.st_dev + 1
    shown = set(os.stat_result.__match_args__)
    return os.stat_result(fields, {name: getattr(found, name) for name in dir(found)
                                   if name.startswith("st_") and name not in shown})


def test_tree_problem_names_nested_mount_and_other_device(tmp_path, monkeypatch):
    place = tmp_path / "place"
    nested = place / "nested"
    nested.mkdir(parents=True)
    device = os.lstat(place).st_dev

    monkeypatch.setattr(owned, "_mount_table", lambda: [str(nested)])
    named = f"another filesystem is mounted inside it ({nested})"
    assert owned.tree_problem(place, device) == named
    mounts = owned.mount_table()
    monkeypatch.undo()
    assert owned.tree_problem(place, device, mounts=mounts) == named
    assert owned.tree_problem(place, device) is None

    real_entry_stat = owned.entry_stat

    def entry_stat(entry):
        found = real_entry_stat(entry)
        return _on_another_device(found) if entry.name == "nested" else found

    monkeypatch.setattr(owned, "entry_stat", entry_stat)
    assert owned.tree_problem(place, device) == f"{nested} is on another device"


@pytest.mark.skipif(sys.platform == "win32", reason="the octal mount table is read on Linux")
def test_mount_table_octals_are_read_back(monkeypatch, tmp_path):
    place = tmp_path / "a b"
    monkeypatch.setattr(owned, "_mount_table", lambda: [owned._unescape_mount(
        f"{tmp_path}/a\\040b/inside")])

    assert owned.mount_points(place) == [str(place / "inside")]
