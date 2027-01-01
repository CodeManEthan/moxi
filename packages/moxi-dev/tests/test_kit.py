"""The kit's helpers: served, wait_for, param ids, the timed slack, the fsync and port
seams, the SQLite writer, the symlink probe, the markers, and the contract module's
public names."""

from __future__ import annotations

import contextlib
import enum
import hashlib
import json
import os
import socket
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

import moxi_dev.contract
from moxi import proc
from moxi_dev import check, testing
from moxi_dev.testing import param_id, served, short_dir, wait_for, write_sqlite


# --- shard selection -------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 2, 4, 8])
def test_shards_are_disjoint_cover_the_suite_and_record_their_selection(
        pytester, monkeypatch, n):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_shards="\n".join(
        ["import os", *[f"def test_{number:03d}():\n"
                        f"    assert {testing.SHARD_ENV!r} not in os.environ"
                        for number in range(256)]]))
    every: list[set[str]] = []
    for k in range(1, n + 1):
        out = pytester.path / f"durations-{k}.json"
        monkeypatch.setenv(testing.SHARD_ENV, f"{k}/{n}")
        monkeypatch.setenv(testing.DURATIONS_ENV, str(out))
        result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-q")
        assert result.ret == pytest.ExitCode.OK
        body = json.loads(out.read_text())
        assert body["shard"] == f"{k}/{n}" and body["selected"] == len(body["tests"])
        every.append(set(body["tests"]))
    assert set.union(*every) == {f"test_shards.py::test_{number:03d}"
                                 for number in range(256)}
    assert all(not left & right for at, left in enumerate(every) for right in every[at + 1:])


def test_a_shard_counts_the_tests_it_runs_after_every_selection(pytester, monkeypatch):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_some="\n".join([
        "import pytest",
        "def test_one(): pass",
        "def test_two(): pass",
        "@pytest.mark.slow\ndef test_slow(): pass",
        "@pytest.mark.timed\ndef test_timed(): pass",
    ]))
    out = pytester.path / "durations.json"
    monkeypatch.setenv(testing.SHARD_ENV, "1/1")
    monkeypatch.setenv(testing.DURATIONS_ENV, str(out))
    monkeypatch.setenv(testing.TIMED_ENV, "hold")
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-q", "-m", "not slow")
    assert result.ret == pytest.ExitCode.OK
    body = json.loads(out.read_text())
    assert body["selected"] == 2 and sorted(body["tests"]) == [
        "test_some.py::test_one", "test_some.py::test_two"]


@pytest.mark.parametrize("workers", [None, "1"])
def test_a_shard_run_ended_early_still_says_how_many_tests_it_held(pytester, workers):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_hang="\n".join([
        "import time",
        "def test_quick(): pass",
        "def test_hang(): time.sleep(600)",
    ]))
    out = pytester.path / "durations.json"
    env = {**os.environ, testing.SHARD_ENV: "1/1", testing.DURATIONS_ENV: str(out)}
    argv = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q"]
    if workers:
        argv += ["-n", workers]
    child = subprocess.Popen(argv, cwd=pytester.path, env=env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
    try:
        wait_for(out.exists, timeout=120, what="the shard's early count")
    finally:
        found = proc.identity(child.pid)
        if found is not None:
            proc.end_tree(found)
        child.wait()
    assert json.loads(out.read_text()) == {"format": 1, "selected": 2, "shard": "1/1"}


def test_every_selection_variable_the_kit_reads_is_in_selection_env(tmp_path):
    class Recording(dict):
        def __init__(self, given):
            super().__init__(given)
            self.read: set[str] = set()

        def get(self, key, default=None):
            self.read.add(key)
            return super().get(key, default)

        def __getitem__(self, key):
            self.read.add(key)
            return super().__getitem__(key)

        def __contains__(self, key):
            self.read.add(key)
            return super().__contains__(key)

    changed = tmp_path / "changed"
    changed.write_text("packages/x/a.py\0", encoding="utf-8")
    env = Recording({testing.TIERS_ENV: "all", testing.CHANGED_ENV: str(changed),
                     testing.TIMED_ENV: "hold",
                     testing.LEAVE_OUT_ENV: "browser", testing.SHARD_ENV: "1/2",
                     testing.PART_ENV: "1/3"})
    testing.selection(env)
    # Each variable is read whether or not it is set, a finding's name included.
    read = {name for name in env.read if name.startswith("MOXI_TEST_")}
    assert read == set(testing.SELECTION_ENV)


@pytest.mark.parametrize("value", ["3/6", "0/4", "5/4"])
def test_a_bad_shard_is_a_usage_error(value):
    with pytest.raises(pytest.UsageError, match="power of two"):
        testing.selection({testing.SHARD_ENV: value})


def test_selection_env_names_every_collection_choice():
    assert testing.SELECTION_ENV == tuple(sorted((
        testing.CHANGED_ENV,
        testing.FINDING_ENV,
        testing.LEAVE_OUT_ENV,
        testing.PART_ENV,
        testing.SHARD_ENV,
        testing.TIERS_ENV,
        testing.TIMED_ENV,
    )))


# --- parts: every nth test of what the selection leaves --------------------------------

def _part_ids(result) -> list[str]:
    return [line for line in result.outlines if "::" in line]


@pytest.mark.parametrize("n", [1, 2, 3, 5, 7, 9, 12])
def test_the_parts_of_a_collection_hold_each_test_once_in_collected_order(
        pytester, monkeypatch, n):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(
        test_a="\n".join(f"def test_{number}(): pass" for number in range(5)),
        test_b="\n".join(f"def test_{number}(): pass" for number in range(4)))
    every = [f"test_a.py::test_{number}" for number in range(5)] + [
        f"test_b.py::test_{number}" for number in range(4)]
    parts = []
    for k in range(1, n + 1):
        monkeypatch.setenv(testing.PART_ENV, f"{k}/{n}")
        result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-q",
                                               "--collect-only")
        parts.append(_part_ids(result))
        assert result.ret == (pytest.ExitCode.OK if parts[-1]
                              else pytest.ExitCode.NO_TESTS_COLLECTED)
    assert parts == [every[k::n] for k in range(n)]
    # More parts than tests leaves the last ones empty.
    assert sum(not part for part in parts) == max(0, n - len(every))


def test_a_part_splits_what_the_run_s_own_marks_and_keywords_leave(pytester, monkeypatch):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_marked="\n".join([
        "import pytest",
        *(f"@pytest.mark.browser\ndef test_page_{number}(): pass" for number in range(6)),
        *(f"def test_plain_{number}(): pass" for number in range(6)),
    ]))
    monkeypatch.setenv(testing.PART_ENV, "2/3")
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-q", "--collect-only",
                                           "-m", "browser", "-k", "not page_0")
    assert _part_ids(result) == ["test_marked.py::test_page_2",
                                 "test_marked.py::test_page_5"]


@pytest.mark.parametrize("workers", [None, "2"])
def test_a_part_with_no_test_fails_the_run(pytester, monkeypatch, workers):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_two="def test_one(): pass\ndef test_two(): pass\n")
    monkeypatch.setenv(testing.PART_ENV, "3/3")
    args = ["-p", "no:cacheprovider", "-q", *(["-n", workers] if workers else [])]
    assert pytester.runpytest_subprocess(*args).ret == pytest.ExitCode.NO_TESTS_COLLECTED
    monkeypatch.setenv(testing.PART_ENV, "2/3")
    result = pytester.runpytest_subprocess(*args)
    assert result.ret == pytest.ExitCode.OK
    result.assert_outcomes(passed=1)


@pytest.mark.parametrize("value", ["0/3", "4/3", "1/0", "3", "a/b", "-1/3", "1/3/5"])
def test_a_bad_part_is_a_usage_error(value):
    with pytest.raises(pytest.UsageError, match="k from 1 to n"):
        testing.selection({testing.PART_ENV: value})


def test_an_empty_part_is_no_part():
    assert testing.selection({testing.PART_ENV: ""}).part is None
    assert testing.selection({testing.PART_ENV: "2/3"}).part == (2, 3)


# --- a part's collection: what the receipt of a check's part reads ---------------------

def _part_run(pytester, monkeypatch, part, *args, durations=None):
    """Run the pytester tree under `part`, its durations to a file of its own; the
    run's result and its durations file's `part` entry."""
    where = durations or pytester.path / f"durations-{part.replace('/', '-')}.json"
    monkeypatch.setenv(testing.PART_ENV, part)
    monkeypatch.setenv(testing.DURATIONS_ENV, str(where))
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-q", *args)
    body = json.loads(where.read_text(encoding="utf-8"))
    return result, body


def _two_files(pytester, a=5, b=4):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(
        test_a="\n".join(f"def test_{number}(): pass" for number in range(a)),
        test_b="\n".join(f"def test_{number}(): pass" for number in range(b)))
    return [f"test_a.py::test_{number}" for number in range(a)] + [
        f"test_b.py::test_{number}" for number in range(b)]


@pytest.mark.parametrize("workers", [None, "2"])
def test_each_part_of_an_odd_count_names_the_whole_collection_and_its_own_half(
        pytester, monkeypatch, workers):
    """The odd count, alone and under xdist: one count however many workers."""
    every = _two_files(pytester)
    extra = ["-n", workers] if workers else []
    halves = []
    for k in (1, 2):
        result, body = _part_run(pytester, monkeypatch, f"{k}/2", *extra)
        assert result.ret == pytest.ExitCode.OK
        found = body["part"]
        assert found == {"part": f"{k}/2", "collected": 9,
                         "digest": testing.collection_digest(every),
                         "selected": len(every[k - 1::2]), "ran": len(every[k - 1::2]),
                         "omitted": {}, "agree": True}
        halves.append(set(body["tests"]))
    assert [len(half) for half in halves] == [5, 4]
    assert not halves[0] & halves[1] and halves[0] | halves[1] == set(every)


def test_the_digest_is_of_the_ordered_ids_as_compact_utf8_json():
    ids = ["test_a.py::test_ü", "test_a.py::test_1"]
    want = hashlib.sha256('["test_a.py::test_ü","test_a.py::test_1"]'.encode("utf-8"))
    assert testing.collection_digest(ids) == want.hexdigest()
    assert testing.collection_digest(ids[::-1]) != want.hexdigest()


def test_a_collection_that_changed_between_the_parts_reads_another_digest(pytester,
                                                                         monkeypatch):
    every = _two_files(pytester)
    _, first = _part_run(pytester, monkeypatch, "1/2")
    pytester.makepyfile(test_b="\n".join(f"def test_{number}(): pass" for number in range(5)))
    _, second = _part_run(pytester, monkeypatch, "2/2")
    assert first["part"]["digest"] == testing.collection_digest(every)
    assert second["part"]["digest"] != first["part"]["digest"]
    assert (first["part"]["collected"], second["part"]["collected"]) == (9, 10)
    # The same count in another order is another digest too: equal counts prove nothing.
    pytester.makepyfile(test_b="\n".join(f"def test_{number}(): pass"
                                          for number in reversed(range(4))))
    _, moved = _part_run(pytester, monkeypatch, "1/2")
    assert moved["part"]["collected"] == 9
    assert moved["part"]["digest"] != first["part"]["digest"]


@pytest.mark.parametrize("workers", [None, "2"])
def test_an_empty_half_ends_with_exit_5_and_says_what_it_collected(pytester, monkeypatch,
                                                                   workers):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_one="def test_it(): pass\n")
    extra = ["-n", workers] if workers else []
    result, body = _part_run(pytester, monkeypatch, "2/2", *extra)
    assert result.ret == pytest.ExitCode.NO_TESTS_COLLECTED
    assert body["part"] == {"part": "2/2", "collected": 1,
                            "digest": testing.collection_digest(["test_one.py::test_it"]),
                            "selected": 0, "ran": 0, "omitted": {}, "agree": True}
    result, body = _part_run(pytester, monkeypatch, "1/2", *extra)
    assert result.ret == pytest.ExitCode.OK and body["part"]["ran"] == 1


def _timed_files(pytester, timed):
    """Two files of tests, those at the places `timed` names (counted over both files,
    from 0) marked `timed`; the ids of the timed tests and of the rest."""
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    names = {"test_a": range(0, 5), "test_b": range(5, 9)}
    pytester.makepyfile(**{
        name: "\n".join(["import pytest", *(
            ("@pytest.mark.timed\n" if place in timed else "") + f"def test_{place}(): pass"
            for place in places)])
        for name, places in names.items()})
    every = [f"{name}.py::test_{place}" for name, places in names.items()
             for place in places]
    return ([one for at, one in enumerate(every) if at in timed],
            [one for at, one in enumerate(every) if at not in timed])


@pytest.mark.parametrize("workers", [None, "2"])
def test_a_part_is_cut_from_what_the_timed_hold_leaves(pytester, monkeypatch, workers):
    """Timed tests at places of both halves of the whole collection: the parts split what
    the hold leaves, each ran count is its selected count, and each part holds back the
    same timed tests."""
    timed, rest = _timed_files(pytester, {0, 2, 3, 7})
    monkeypatch.setenv(testing.TIMED_ENV, "hold")
    extra = ["-n", workers] if workers else []
    halves = []
    for k in (1, 2):
        result, body = _part_run(pytester, monkeypatch, f"{k}/2", *extra)
        assert result.ret == pytest.ExitCode.OK
        assert body["part"] == {"part": f"{k}/2", "collected": len(rest),
                                "digest": testing.collection_digest(rest),
                                "selected": len(rest[k - 1::2]),
                                "ran": len(rest[k - 1::2]), "omitted": {}, "agree": True}
        assert sorted(body["held"]) == sorted(timed)
        halves.append(set(body["tests"]))
    assert halves == [set(rest[0::2]), set(rest[1::2])]


@pytest.mark.parametrize("workers", [None, "2"])
def test_a_part_of_timed_tests_alone_is_cut_from_what_only_keeps(pytester, monkeypatch,
                                                                  workers):
    timed, _ = _timed_files(pytester, {0, 2, 3, 7})
    monkeypatch.setenv(testing.TIMED_ENV, "only")
    extra = ["-n", workers] if workers else []
    for k in (1, 2):
        result, body = _part_run(pytester, monkeypatch, f"{k}/2", *extra)
        assert result.ret == pytest.ExitCode.OK
        assert body["part"]["collected"] == len(timed)
        assert body["part"]["digest"] == testing.collection_digest(timed)
        assert set(body["tests"]) == set(timed[k - 1::2])
        assert body["part"]["selected"] == body["part"]["ran"] == len(timed[k - 1::2])


@pytest.mark.parametrize("workers", [None, "2"])
def test_a_session_of_timed_tests_alone_proves_an_empty_half_in_each_part(
        pytester, monkeypatch, workers):
    """Every test timed and held: each part collects none, runs none, holds them all, and
    proves its half empty to the check."""
    timed, rest = _timed_files(pytester, set(range(9)))
    assert not rest
    monkeypatch.setenv(testing.TIMED_ENV, "hold")
    extra = ["-n", workers] if workers else []
    for k in (1, 2):
        result, body = _part_run(pytester, monkeypatch, f"{k}/2", *extra)
        assert result.ret == pytest.ExitCode.NO_TESTS_COLLECTED
        assert body["part"] == {"part": f"{k}/2", "collected": 0,
                                "digest": testing.collection_digest([]),
                                "selected": 0, "ran": 0, "omitted": {}, "agree": True}
        assert sorted(body["held"]) == sorted(timed)
        assert check.empty_half(body["part"], (k, 2), body["held"]) is True
        assert check.empty_half(body["part"], (k, 2)) is False


def test_a_skip_counts_as_ran_and_a_rerun_counts_once(pytester, monkeypatch):
    pytester.makeconftest(
        'import pytest\n'
        'from _pytest.runner import runtestprotocol\n'
        'pytest_plugins = ["moxi_dev.testing"]\n'
        '\n'
        '@pytest.hookimpl(tryfirst=True)\n'
        'def pytest_runtest_protocol(item, nextitem):\n'
        '    # As a rerun plugin does: each phase runs and reports twice.\n'
        '    item.ihook.pytest_runtest_logstart(nodeid=item.nodeid, location=item.location)\n'
        '    runtestprotocol(item, nextitem=nextitem, log=True)\n'
        '    runtestprotocol(item, nextitem=nextitem, log=True)\n'
        '    item.ihook.pytest_runtest_logfinish(nodeid=item.nodeid, location=item.location)\n'
        '    return True\n')
    pytester.makepyfile(test_it="import pytest\n"
                                "def test_plain(): pass\n"
                                "def test_other(): pass\n"
                                "@pytest.mark.skip(reason='not here')\n"
                                "def test_skipped(): pass\n")
    result, body = _part_run(pytester, monkeypatch, "1/2")
    assert result.ret == pytest.ExitCode.OK
    # test_plain and test_skipped: two tests, each reported twice, counted once.
    assert body["part"]["selected"] == body["part"]["ran"] == 2
    assert body["tests"]["test_it.py::test_skipped"]["outcome"] == "skipped"


def test_a_part_names_the_tests_of_a_tier_left_out_the_same_in_each_part(pytester,
                                                                         monkeypatch):
    """The browser omission: Chromium can't start, so the check leaves the tier out."""
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_page="\n".join([
        "import pytest",
        *(f"@pytest.mark.browser\ndef test_page_{number}(): pass" for number in range(3)),
        *(f"def test_plain_{number}(): pass" for number in range(3)),
    ]))
    monkeypatch.setenv(testing.LEAVE_OUT_ENV, "browser")
    found = []
    for k in (1, 2):
        _, body = _part_run(pytester, monkeypatch, f"{k}/2", "-m", "not browser")
        found.append(body["part"])
    assert [one["omitted"] for one in found] == [{"browser": 3}, {"browser": 3}]
    assert found[0]["digest"] == found[1]["digest"] and found[0]["collected"] == 3
    assert found[0]["selected"] + found[1]["selected"] == 3


@pytest.mark.parametrize("workers", [None, "2"])
def test_a_run_cut_in_the_middle_has_already_said_what_it_collected(pytester, monkeypatch,
                                                                    workers):
    """The cut: the entry is written at the cut, before the first test runs, by a run
    alone and by each xdist worker."""
    seen = pytester.path / "seen.json"
    where = pytester.path / "durations.json"
    # Read once collection is done and before the first test runs, outside the fence; under
    # xdist in a worker, since the controller collects nothing.
    pytester.makeconftest(
        "import pathlib\n"
        "import pytest\n"
        'pytest_plugins = ["moxi_dev.testing"]\n'
        "\n"
        "@pytest.hookimpl(wrapper=True)\n"
        "def pytest_runtestloop(session):\n"
        "    if not session.config.pluginmanager.has_plugin('dsession'):\n"
        f"        pathlib.Path({str(seen)!r}).write_text(\n"
        f"            pathlib.Path({str(where)!r}).read_text())\n"
        "    return (yield)\n")
    pytester.makepyfile(test_it="def test_one(): pass\ndef test_other(): pass\n")
    extra = ["-n", workers] if workers else []
    result, body = _part_run(pytester, monkeypatch, "1/2", *extra, durations=where)
    assert result.ret == pytest.ExitCode.OK
    early = json.loads(seen.read_text())
    assert early["part"]["ran"] is None and early["part"]["selected"] == 1
    assert early["part"]["digest"] == body["part"]["digest"]
    assert "tests" not in early and body["part"]["ran"] == 1


@pytest.mark.parametrize("workers", [None, "2"])
def test_an_early_write_the_system_refuses_ends_no_collection(pytester, monkeypatch,
                                                              workers):
    """Windows can refuse xdist's workers replacing the same file at once: the refused
    write at the cut passes, and the run's end writes the entry whole."""
    where = pytester.path / "durations.json"
    pytester.makeconftest(
        "import os\n"
        "import pytest\n"
        'pytest_plugins = ["moxi_dev.testing"]\n'
        "real = os.replace\n"
        "refusing = False\n"
        "\n"
        "def replace(src, dst, **kw):\n"
        "    if refusing:\n"
        "        raise PermissionError(13, 'Access is denied', str(dst))\n"
        "    return real(src, dst, **kw)\n"
        "\n"
        "os.replace = replace\n"
        "\n"
        "@pytest.hookimpl(wrapper=True)\n"
        "def pytest_collection_modifyitems(config, items):\n"
        "    global refusing\n"
        "    refusing = True\n"
        "    try:\n"
        "        return (yield)\n"
        "    finally:\n"
        "        refusing = False\n")
    pytester.makepyfile(test_it="def test_one(): pass\ndef test_other(): pass\n"
                                "def test_third(): pass\n")
    extra = ["-n", workers] if workers else []
    result, body = _part_run(pytester, monkeypatch, "1/2", *extra, durations=where)
    assert result.ret == pytest.ExitCode.OK, result.stdout.str()
    assert body["part"]["selected"] == body["part"]["ran"] == 2
    assert body["part"]["agree"] is True and body["part"]["collected"] == 3
    assert not [path.name for path in pytester.path.iterdir() if path.suffix == ".part"]


def test_workers_whose_collections_differ_do_not_agree(pytester):
    config = pytester.parseconfig("-p", "no:cacheprovider")
    durations = testing._Durations(config)
    one = {"part": "1/2", "collected": 3, "digest": "a", "selected": 2, "omitted": {}}
    for found in (one, {**one, "digest": "b"}):
        durations.pytest_testnodedown(type("Node", (), {"workeroutput": {
            testing._PART_KEY: found}})(), None)
    assert durations.part_found()["agree"] is False
    durations.parts = [one, dict(one)]
    assert durations.part_found() == {**one, "ran": 0, "agree": True}


def test_a_run_with_no_part_writes_no_part_entry(pytester, monkeypatch):
    _two_files(pytester)
    where = pytester.path / "durations.json"
    monkeypatch.delenv(testing.PART_ENV, raising=False)
    monkeypatch.setenv(testing.DURATIONS_ENV, str(where))
    assert pytester.runpytest_subprocess("-p", "no:cacheprovider", "-q").ret == 0
    assert "part" not in json.loads(where.read_text(encoding="utf-8"))


# --- served and wait_for ---------------------------------------------------------------

def test_the_arming_fixture_precedes_every_unrelated_function_fixture(request):
    item = request.node
    names = item.fixturenames
    dependencies = testing._fixture_dependencies(item, testing._ARMING_FIXTURE)
    armed_at = names.index(testing._ARMING_FIXTURE)
    definitions = getattr(item, "_fixtureinfo").name2fixturedefs
    too_early = [name for name in names[:armed_at] if name not in dependencies
                 and (definitions.get(name) or ())
                 and definitions[name][-1].scope == "function"]
    assert too_early == []

class _Echo(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.sendall(self.request.recv(64))


class _Watched:
    """A server that keeps the poll it is served with and whether its serving had ended
    when it was closed."""

    poll = None
    serving = False
    serving_when_closed = None

    def serve_forever(self, poll_interval=0.5):
        self.poll = poll_interval
        self.serving = True
        try:
            super().serve_forever(poll_interval)
        finally:
            self.serving = False

    def server_close(self):
        self.serving_when_closed = self.serving
        super().server_close()


# Windows has no Unix-socket server class: the name stands on a plain base there, and the
# row that serves one is skipped.
class _Unix(_Watched, getattr(socketserver, "UnixStreamServer", object)):
    pass


class _Tcp(_Watched, socketserver.TCPServer):
    allow_reuse_address = True


def _make(kind):
    if kind is _Unix:
        return lambda path: _Unix(str(path), _Echo)
    return lambda path: _Tcp(("127.0.0.1", 0), _Echo)


def _connect(server):
    address = server.server_address
    if isinstance(address, str):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(5)
        s.connect(address)
        return s
    return socket.create_connection(address, timeout=5)


@pytest.mark.parametrize("kind", [
    pytest.param(_Unix, marks=pytest.mark.skipif(sys.platform == "win32",
                                                 reason="Unix sockets")),
    _Tcp], ids=param_id)
def test_served_serves_and_stops_within_its_poll(kind):
    """Leaving the block stops the serving loop at its next poll, which is the short one,
    and closes the server after the loop has ended. Checked by the poll and the order,
    not by a clock: a loaded runner may take longer than a few polls to switch threads."""
    with served(_make(kind)) as server:
        with _connect(server) as c:
            c.sendall(b"ping")
            assert c.recv(64) == b"ping"
        where = None
        if kind is _Unix:
            where = Path(server.server_address).parent
            # macOS resolves /tmp to /private/tmp: 26 bytes for
            # /private/tmp/mx-<6>/<1>/<1>, plus 18 for /mxs-<8>/sock.
            assert len(server.server_address) <= 44
            assert where.is_dir()
        assert server.serving is True
    assert server.poll == testing.SHUTDOWN_POLL
    assert server.serving_when_closed is False, "closed while its loop still served"
    if where is not None:
        assert not where.exists()


def test_the_served_ids_are_the_class_names(request):
    """A split run may hold one served row and not the other, so each id the run holds
    is checked, not the pair."""
    ids = [item.name for item in request.session.items
           if item.originalname == "test_served_serves_and_stops_within_its_poll"]
    if not ids:
        pytest.skip("the served test is not in this run")
    assert set(ids) <= {"test_served_serves_and_stops_within_its_poll[_Tcp]",
                        "test_served_serves_and_stops_within_its_poll[_Unix]"}, ids


def test_short_dir_is_short_and_goes():
    with short_dir() as where:
        assert where.is_dir()
        if hasattr(socket, "AF_UNIX"):
            # <root>/mx-<6>/<1>/<1>/mx-<8>: the process dir, the run's short directory,
            # the test's, then this one: 26 bytes past the temp root, however the system
            # spells the root (macOS's /tmp is /private/tmp).
            root = where.parents[3]
            assert len(str(where)) - len(str(root)) == 26, where
        else:
            # The bound is for a Unix socket's path, and Python has no Unix sockets here
            # (Windows): the directory is a short name right in the short root.
            assert where.parent == Path(testing.short_root()) and len(where.name) < 16
    assert not where.exists()


def test_short_dir_is_made_in_the_root_it_is_given(tmp_path):
    with short_dir("m", root=tmp_path) as where:
        assert where.is_dir() and where.parent == tmp_path and where.name.startswith("m")
    assert not where.exists()


def test_wait_for_returns_the_value_and_times_out():
    calls = []
    assert wait_for(lambda: calls.append(1) or (len(calls) >= 3 and "done")) == "done"
    with pytest.raises(AssertionError, match="timed out after 0.05s waiting for the flag"):
        wait_for(lambda: False, timeout=0.05, what="the flag")


class _Colour(enum.Enum):
    RED = 1


@pytest.mark.parametrize("value, expected", [
    (None, "None"), (True, "True"), (3, "3"), (0.5, "0.5"), ("", "empty"), ("a b", "a b"),
    (b"x", "x"), (_Colour.RED, "RED"), (Path("/x/y.toml"), "y.toml"), ((1, "a"), "1-a"),
    (len, "len"), (_Echo, "_Echo"), (object(), "object")],
    ids=["none", "bool", "int", "float", "empty", "str", "bytes", "enum", "path",
         "tuple", "builtin", "class", "object"])
def test_param_id_is_the_same_every_run(value, expected):
    assert param_id(value) == expected
    assert "0x" not in param_id(value)


# --- shown times -----------------------------------------------------------------------

@pytest.mark.parametrize("zone, clock, fell_back, source", [
    ("Asia/Kolkata", "12-hour", False, "machine"),
    ("Etc/GMT+6", "24-hour", True, "fallback"),
])
def test_pin_machine_time_has_the_core_read_the_pinned_zone_and_clock(zone, clock,
                                                                       fell_back, source):
    from moxi import times

    before = times.read()
    with pytest.MonkeyPatch.context() as patch:
        testing.pin_machine_time(patch, zone, clock, fell_back=fell_back)
        shown = times.read()
        assert (shown.zone_name, shown.clock) == (zone, clock)
        assert (shown.zone_source, shown.clock_source) == (source, "machine")
    after = times.read()
    assert (after.zone_name, after.clock, after.zone_source) == (
        before.zone_name, before.clock, before.zone_source)


def test_pin_machine_time_gives_back_the_cores_once_a_process_zone_decision():
    from moxi import times

    kept = list(times._loaded)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(times, "_tzset", None)
        testing.pin_machine_time(patch, "Asia/Kolkata")
        times.clock(0)
    assert times._loaded == kept


# --- the fsync seam --------------------------------------------------------------------

# --- timed_slack -------------------------------------------------------------------------

SLACK_PROBE = """
import os

from moxi_dev.testing import TIMED_SLACK_ENV, timed_slack


def test_the_factor(fence):
    assert TIMED_SLACK_ENV not in os.environ
    print(f"slack={timed_slack()!r}")
"""


@pytest.fixture
def slack_probe(pytester):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_slack=SLACK_PROBE)
    return pytester


@pytest.mark.parametrize(("value", "factor"), [(None, 1.0), ("2", 2.0), (" 1.5 ", 1.5)])
def test_a_fenced_test_sees_the_slack_its_run_started_with(slack_probe, monkeypatch,
                                                          value, factor):
    if value is not None:
        monkeypatch.setenv(testing.TIMED_SLACK_ENV, value)
    result = slack_probe.runpytest_subprocess("-p", "no:cacheprovider", "-s")
    result.assert_outcomes(passed=1)
    assert f"slack={factor!r}" in result.stdout.str()


@pytest.mark.parametrize("value", ["0.5", "0", "x", "nan", "inf"])
def test_a_slack_that_is_not_a_factor_of_at_least_one_stops_the_run(slack_probe,
                                                                    monkeypatch, value):
    monkeypatch.setenv(testing.TIMED_SLACK_ENV, value)
    result = slack_probe.runpytest_subprocess("-p", "no:cacheprovider")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert testing.TIMED_SLACK_ENV in result.stderr.str()
    assert repr(value) in result.stderr.str()


# --- a bench module's corpus -------------------------------------------------------------

BENCH_MODULE = """
import shutil

import pytest


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    corpus_dir = tmp_path_factory.mktemp("bench")
    (corpus_dir / "transcript.jsonl").write_text("{}\\n" * 1000)
    yield corpus_dir
    shutil.rmtree(corpus_dir, ignore_errors=True)


def test_one(corpus):
    assert (corpus / "transcript.jsonl").exists()


def test_two(corpus):
    assert (corpus / "transcript.jsonl").exists()
"""

AFTER_MODULE = """
def test_the_bench_modules_corpus_is_gone_when_the_next_module_runs(tmp_path_factory):
    base = tmp_path_factory.getbasetemp()
    assert not [path for path in base.iterdir()
                if path.name.startswith("bench") and path.is_dir()]
"""

KEPT_MODULE = """
import pytest


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    return tmp_path_factory.mktemp("kept")


def test_one(corpus):
    assert corpus.is_dir()
"""


def corpora(base: Path, prefix: str) -> list[Path]:
    """The directories under `base` named `prefix...`, leaving out pytest's
    `<prefix>current` link to the newest one."""
    return [path for path in base.rglob(f"{prefix}*")
            if path.is_dir() and not path.is_symlink()]


def test_a_bench_module_leaves_no_corpus_behind_in_the_base_temp(pytester):
    pytester.makepyfile(test_a_bench=BENCH_MODULE, test_b_after=AFTER_MODULE,
                        test_c_kept=KEPT_MODULE)
    base = pytester.path / "basetemp"
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-p", "no:randomly",
                                           f"--basetemp={base}")
    result.assert_outcomes(passed=4)
    assert corpora(base, "bench") == []
    assert len(corpora(base, "kept")) == 1          # the listing sees a corpus left behind


def test_fsync_is_a_no_op_in_a_plain_test(tmp_path):
    assert os.fsync is not testing._REAL_FSYNC
    fd = os.open(tmp_path / "f", os.O_WRONLY | os.O_CREAT, 0o600)
    os.write(fd, b"x")
    assert os.fsync(fd) is None
    with open(tmp_path / "f", "rb+") as fh:
        os.fsync(fh)                               # a file object, as os.fsync takes
    os.close(fd)
    with pytest.raises(OSError):
        os.fsync(fd)                              # still refuses a closed descriptor


#: Filesystems that keep files in memory only: an fsync there reaches no disk.
MEMORY_FILESYSTEMS = {"tmpfs", "ramfs"}


def filesystem_type(path: Path) -> str | None:
    """The type of the filesystem `path` is on, from /proc/self/mountinfo (Linux)."""
    try:
        lines = Path("/proc/self/mountinfo").read_text().splitlines()
    except OSError:
        return None
    real, best, kind = os.path.realpath(path), "", None
    for line in lines:
        fields = line.split()
        point = fields[4].replace("\\040", " ")
        fstype = fields[fields.index("-") + 1]
        if (real == point or real.startswith(point.rstrip("/") + "/")) \
                and len(point) >= len(best):
            best, kind = point, fstype
    return kind


@pytest.mark.honest_fsync
def test_an_honest_fsync_reaches_the_disk(tmp_path):
    """What it proves: in a test marked honest_fsync the seam hands over the real
    os.fsync; the kernel accepts it on the file and on its directory; then the file's
    cached pages are dropped (POSIX_FADV_DONTNEED drops clean pages only, so they had
    been written back) and a fresh descriptor reads every byte back. The file is in
    tmp_path, so it is skipped when pytest's temp root is in memory (tmpfs, as a
    MOXI_TEST_TEMP=ram run's is): there a pass would show nothing reached a disk. Run
    with the temp on disk (MOXI_TEST_TEMP=disk, the default) and the read comes from the
    device. It does not prove the bytes survive a power cut: the drive's own cache is
    beyond what a test can see. On Windows a directory can't be opened as a file, so its fsync is left out,
    and there is no call that drops the file's cached pages."""
    kind = filesystem_type(tmp_path)
    if kind in MEMORY_FILESYSTEMS:
        pytest.skip(f"tmp_path is on {kind}, which has no disk; set {testing.TEMP_ENV}=disk "
                    "to keep the run's temp on disk")
    assert os.fsync is testing._REAL_FSYNC
    data = os.urandom(256 * 1024)
    path = tmp_path / "durable"
    binary = getattr(os, "O_BINARY", 0)     # Windows opens in text mode without it
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | binary, 0o600)
    try:
        assert os.write(fd, data) == len(data)
        os.fsync(fd)
    finally:
        os.close(fd)
    if os.name != "nt":
        dir_fd = os.open(tmp_path, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    fd = os.open(path, os.O_RDONLY | binary)
    try:
        if hasattr(os, "posix_fadvise"):
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        got = b""
        while chunk := os.read(fd, 65536):
            got += chunk
    finally:
        os.close(fd)
    assert got == data


# --- the port seam ---------------------------------------------------------------------

@pytest.fixture
def listener():
    """A socket of this process listening on a free loopback port."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        yield sock.getsockname()[1]


def test_the_plans_connect_finds_nothing_in_a_plain_test(listener):
    from moxi.units import _plan

    assert _plan.answers is testing._nothing_answers
    assert _plan.answers("127.0.0.1", listener) is False


@pytest.mark.honest_ports
def test_an_honest_ports_test_has_the_plans_real_connect(listener):
    from moxi.units import _plan

    assert _plan.answers is not testing._nothing_answers
    assert _plan.answers("127.0.0.1", listener) is True


# --- the SQLite writer -----------------------------------------------------------------

SCHEMA = """
CREATE TABLE item (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE tag (item INTEGER, tag TEXT);  -- a comment; and a ; inside 'a;b' text
"""


def test_write_sqlite_writes_an_ordinary_database(tmp_path):
    rows = {"item": [(i, f"n{i}") for i in range(5000)], "tag": [(1, "a;b")]}
    path = write_sqlite(tmp_path / "f.db", SCHEMA, rows)
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT count(*) FROM item").fetchone() == (5000,)
        assert conn.execute("SELECT tag FROM tag").fetchall() == [("a;b",)]
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)


def test_write_sqlite_is_one_transaction(tmp_path):
    rows = {"item": [(1, "a"), (2, "b"), (1, "again")]}            # the last one clashes
    with pytest.raises(sqlite3.IntegrityError):
        write_sqlite(tmp_path / "f.db", SCHEMA, rows)
    with sqlite3.connect(tmp_path / "f.db") as conn:
        assert conn.execute("SELECT name FROM sqlite_master").fetchall() == []


# --- the symlink probe -----------------------------------------------------------------

@pytest.fixture
def fresh_probe():
    """`can_symlink` with no answer kept, before the test and after it."""
    testing.can_symlink.cache_clear()
    yield
    testing.can_symlink.cache_clear()


def refusing(error):
    """An `os.symlink` that raises `error`."""
    def symlink(*_args, **_kwargs):
        raise error
    return symlink


def with_winerror(error, winerror):
    """`error` with the Windows error code `winerror`, on any system."""
    error.winerror = winerror
    return error


def test_the_symlink_probe_tries_a_real_link_once_and_leaves_nothing(tmp_path, monkeypatch,
                                                                      fresh_probe):
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    tried = []
    real = os.symlink

    def symlink(target, link, *args, **kwargs):
        tried.append(Path(link))
        return real(target, link, *args, **kwargs)

    monkeypatch.setattr(os, "symlink", symlink)
    first = testing.can_symlink()
    assert testing.can_symlink() is first and len(tried) == 1, "the answer is kept"
    assert tried[0].parent.parent == temp, "tried in a temp directory of its own"
    assert list(temp.iterdir()) == []
    if not testing.WINDOWS:
        assert first is True


def test_only_a_missing_privilege_reads_as_no_and_the_skip_says_why(monkeypatch,
                                                                     fresh_probe):
    monkeypatch.setattr(os, "symlink", refusing(with_winerror(OSError(1, "no"), 1314)))
    assert testing.can_symlink() is False
    with pytest.raises(pytest.skip.Exception) as skipped:
        testing.need_symlinks()
    assert skipped.value.msg == testing.NO_SYMLINKS


@pytest.mark.parametrize("error", [
    testing.FenceError("refused by the fence"),
    with_winerror(OSError(1, "access is denied"), 5),
    OSError(1, "no winerror"),
], ids=["fence", "another-windows-error", "posix"])
def test_any_other_error_is_raised_not_taken_for_no(monkeypatch, fresh_probe, error):
    monkeypatch.setattr(os, "symlink", refusing(error))
    with pytest.raises(type(error)) as raised:
        testing.can_symlink()
    assert raised.value is error


# --- markers ---------------------------------------------------------------------------

def test_the_kit_registers_its_markers(pytestconfig):
    registered = {line.split(":", 1)[0].split("(", 1)[0]
                  for line in pytestconfig.getini("markers")}
    assert {"browser", "live", "slow", "build", "touches", "finding",
            "honest_fsync", "honest_ports"} <= registered
    assert set(testing.TIERS) <= registered


def test_a_package_deselects_the_tiers():
    import tomllib

    data = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    addopts = data["tool"]["pytest"]["ini_options"]["addopts"]
    assert addopts == "-m 'not browser and not slow and not build and not live'"


# --- moxi_dev.contract -----------------------------------------------------------------

def test_the_contract_offers_the_check_and_nothing_more():
    assert sorted(moxi_dev.contract.__all__) == ["CheckError", "Finding", "check"]
    from moxi_dev.contract import CheckError, Finding, check
    assert callable(check) and issubclass(CheckError, Exception)
    assert str(Finding("src/a.py", 3, "1", "imports x")) == "src/a.py:3: check 1: imports x"


def test_the_core_no_longer_holds_the_check():
    import importlib.util

    assert importlib.util.find_spec("moxi.contract") is None


# --- stacks ----------------------------------------------------------------------------

#: Imports the kit, says so with its own pid (on Windows a venv's python is a launcher
#: whose pid is not the interpreter's), reads the stacks time from stdin, arms, prints
#: the file it armed, and sleeps.
ARMED = """\
import os, sys, time
from moxi_dev import testing
original_write_stacks = testing._write_stacks
def write_stacks_slowly(fh, at):
    while (left_s := at - time.time()) > 0:
        time.sleep(min(left_s, 1.0))
    fh.write("Thread 0x0 (most recent call first):\\n")
    fh.flush()
    time.sleep(0.2)
    original_write_stacks(fh, time.time())
testing._write_stacks = write_stacks_slowly
print("ready", os.getpid(), flush=True)
at = sys.stdin.readline().strip()
print(testing.arm_stacks({**os.environ, testing.STACKS_AT_ENV: at}), flush=True)
time.sleep(60)
"""


def test_a_process_still_running_at_the_stacks_time_writes_every_threads_stack(tmp_path):
    import subprocess

    stacks_dir = tmp_path / "stacks"
    env = {**os.environ, testing.STACKS_ENV: str(stacks_dir), "PYTEST_XDIST_WORKER": "gw3"}
    child = subprocess.Popen([sys.executable, "-c", ARMED], env=env, text=True,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        said, own_pid = child.stdout.readline().split()
        assert said == "ready"
        child.stdin.write(f"{time.time() + 0.5}\n")
        child.stdin.flush()
        path = Path(child.stdout.readline().strip())
        assert path == stacks_dir / f"gw3-{own_pid}.txt"
        sleep_line = next(number for number, line in enumerate(ARMED.splitlines(), 1)
                          if line == "time.sleep(60)")
        frame = f'File "<string>", line {sleep_line} in <module>'
        wait_for(lambda: frame in path.read_text(), testing.PROC_WAIT_S,
                 what="the armed process to write its stacks")
        text = path.read_text()
        assert frame in text
        # Written by a Python thread holding the GIL, not faulthandler's own timer thread,
        # whose read of running frames crashes CPython 3.12: that one has no current thread.
        assert "Current thread" in text and "in _write_stacks" in text
        assert child.poll() is None
    finally:
        child.kill()
        child.communicate()


def test_the_stacks_thread_waits_on_its_own_clock_whatever_a_test_patches(
        monkeypatch, tmp_path):
    """A test's patch of `time.sleep` or `time.time` holds for every thread of its process;
    the stacks thread waits on the kit's own (module doc, Stacks), so it never calls the
    test's stand-in."""
    real_sleep, real_time = time.sleep, time.time
    path = tmp_path / "stacks.txt"
    fh = open(path, "w", encoding="utf-8")
    thread = threading.Thread(target=testing._write_stacks, args=(fh, real_time() + 0.05),
                              daemon=True)
    called: list[str] = []

    # Only the stacks thread's calls are kept: other threads of this process (xdist's own)
    # may sleep or read the clock meanwhile.
    def sleep(seconds: float) -> None:
        if threading.current_thread() is thread:
            called.append("time.sleep")
        real_sleep(seconds)

    def clock() -> float:
        if threading.current_thread() is thread:
            called.append("time.time")
        return real_time()

    monkeypatch.setattr(time, "sleep", sleep)
    monkeypatch.setattr(time, "time", clock)
    try:
        thread.start()
        thread.join()
    finally:
        fh.close()
    assert called == []
    assert "most recent call first" in path.read_text(encoding="utf-8")


#: A run whose first test fails and second errors in setup, so pytest's faulthandler
#: plugin cancels the process's dump twice, and whose third outlives the dump time: it
#: finds its file still empty, then waits for the stacks to land in it. The fence keeps
#: the run's variables from the tests, so the folder is written into the module.
FAILS_THEN_HANGS = """\
import os
import time
from pathlib import Path

import pytest

STACKS = Path(STACKS_DIR)


@pytest.fixture
def broken():
    raise RuntimeError("a setup that errors")


def test_a_fails():
    assert False, "a test that fails"


def test_b_errors(broken):
    pass


def test_c_hangs_past_the_dump_time():
    name = os.environ.get("PYTEST_XDIST_WORKER") or "main"
    path = STACKS / f"{name}-{os.getpid()}.txt"
    assert path.read_text() == "", "the dump came before the failures"
    end = time.monotonic() + 30
    while "most recent call first" not in path.read_text() and time.monotonic() < end:
        time.sleep(0.05)
    print(f"stacks={path}")
"""


@pytest.mark.parametrize("workers", [(), ("-n", "1")], ids=["serial", "xdist"])
def test_a_process_that_saw_a_failure_still_writes_its_stacks_at_the_time(
        pytester, monkeypatch, tmp_path, workers):
    stacks_dir = tmp_path / "stacks"
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_hangs=FAILS_THEN_HANGS.replace(
        "STACKS_DIR", repr(str(stacks_dir))))
    monkeypatch.setenv(testing.STACKS_ENV, str(stacks_dir))
    monkeypatch.setenv(testing.STACKS_AT_ENV, f"{time.time() + 8:.3f}")
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)    # this run's own
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-p", "no:randomly",
                                           "-s", *workers)
    result.assert_outcomes(passed=1, failed=1, errors=1)
    written = {path.name: path.read_text() for path in stacks_dir.iterdir()}
    hung = [name for name, text in written.items()
            if "test_c_hangs_past_the_dump_time" in text]
    assert hung, written
    assert hung[0].startswith("gw0-" if workers else "main-")
    assert "most recent call first" in written[hung[0]]


#: A test that starts a child that sleeps, notes its own pid and the child's in `pids`
#: in its tmp_path, and sleeps.
SLEEPS = """\
import os
import subprocess
import sys
import time


def test_sleeps(tmp_path):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    (tmp_path / "pids").write_text(f"{os.getpid()} {child.pid}")
    time.sleep(120)
"""

#: Starts the pytest run its arguments give, with this process as the run's parent, notes
#: the run's pid and sleeps.
STARTER = """\
import os, subprocess, sys, time
from moxi_dev import testing
run = subprocess.Popen(sys.argv[2:], cwd=sys.argv[1],
                       env={**os.environ, testing.PARENT_PID_ENV: str(os.getpid())},
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(run.pid, flush=True)
time.sleep(120)
"""


def _running(pid: int) -> bool:
    from moxi import proc

    found = proc.identity(pid)
    return found is not None and proc.alive(found)


def test_a_run_whose_parent_is_killed_ends_with_every_process_under_it(pytester, tmp_path):
    from moxi import proc

    base = tmp_path / "base"
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_sleeps=SLEEPS)
    starter = subprocess.Popen(
        [sys.executable, "-c", STARTER, str(pytester.path), sys.executable, "-m", "pytest",
         "-p", "no:cacheprovider", "-p", "no:randomly", "-n", "1", f"--basetemp={base}"],
        stdout=subprocess.PIPE, text=True)

    def noted() -> list[int]:
        for path in base.rglob("pids"):
            said = path.read_text().split()
            if len(said) == 2:
                return [int(one) for one in said]
        return []

    pids: list[int] = []
    try:
        pids.append(int(starter.stdout.readline()))
        pids.extend(wait_for(noted, testing.PROC_WAIT_S,
                             what="the run's test to start its child"))
        assert all(_running(pid) for pid in pids)
        starter.kill()                      # SIGKILL, TerminateProcess: nothing it can catch
        starter.wait()
        wait_for(lambda: not any(_running(pid) for pid in pids), testing.PROC_WAIT_S,
                 what="the run, its worker and the worker's child to end")
    finally:
        starter.kill()
        starter.wait()
        for pid in pids:
            found = proc.identity(pid)
            if found is not None and proc.alive(found):
                with contextlib.suppress(OSError):
                    os.kill(pid, 9)


@pytest.mark.parametrize("given", [
    {},
    {testing.STACKS_AT_ENV: "9999999999"},
    {testing.STACKS_ENV: "{stacks}"},
    {testing.STACKS_ENV: "{stacks}", testing.STACKS_AT_ENV: "{past}"},
    {testing.STACKS_ENV: "{stacks}", testing.STACKS_AT_ENV: "soon"},
])
def test_without_a_stacks_dir_and_a_time_to_come_nothing_is_armed(tmp_path, given):
    stacks_dir = tmp_path / "stacks"
    env = {key: value.format(stacks=stacks_dir, past=time.time() - 1)
           for key, value in given.items()}
    assert testing.arm_stacks(env) is None
    assert not stacks_dir.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="platform asks WMI on Windows only")
def test_a_test_process_makes_no_wmi_query_through_platform(monkeypatch):
    """xdist's workers read `platform.platform()` as they start; on Windows that and
    `win32_ver()` ask WMI on every call unless the kit refuses the query."""
    import platform

    # A module of Windows' own Python alone, so no dependency declares it.
    _wmi = pytest.importorskip("_wmi")

    asked = []

    def query(text):
        asked.append(text)
        raise OSError("timed out")

    monkeypatch.setattr(_wmi, "exec_query", query)
    monkeypatch.setattr(platform, "_uname_cache", None)
    monkeypatch.setattr(platform, "_platform_cache", {})
    assert platform.platform() and platform.win32_ver()
    assert asked == []
