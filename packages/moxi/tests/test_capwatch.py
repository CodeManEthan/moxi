"""The watch, `moxi.capwatch`: its rule on made-up readings, its reading of a process's
memory, and, on a real child tree, the end of a run past its figure and of nothing
else. POSIX: Windows caps a run with a job."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from moxi import _cap, capwatch, proc

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="Windows caps a run with a job, not a watch")

WATCH = _cap.CapPlan(_cap.Cap(128), "watch", "test")


def live(seconds: float = 60) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", f"import time; time.sleep({seconds})"])


def ident(child: subprocess.Popen) -> proc.ProcId:
    deadline = time.monotonic() + 10
    while (found := proc.identity(child.pid)) is None and time.monotonic() < deadline:
        time.sleep(0.01)
    return found


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def pause(self, seconds: float) -> None:
        self.now += seconds


# -- the rule ----------------------------------------------------------------------------

def test_two_samples_past_the_figure_end_the_run_and_say_why():
    root = live()
    try:
        readings = iter([100, 200, 90, 200, 300, 300])
        said, clock = [], Clock()
        why = capwatch.watch(ident(root), None, 128, say=said.append, clock=clock,
                             pause=clock.pause, measure=lambda: next(readings))
        assert why == "memory"
        assert said and "300 MiB, past its 128 MiB cap" in said[0]
        assert root.wait(5) is not None
        assert 4.0 <= clock.now < 5.0  # the fifth and sixth samples, a second apart
    finally:
        root.kill()
        root.wait()


def test_a_gone_waiter_ends_the_run():
    root, waiter = live(), live()
    try:
        waiter_id = ident(waiter)
        waiter.kill()
        waiter.wait()
        why = capwatch.watch(ident(root), waiter_id, 128, say=print, measure=lambda: 0)
        assert why == "waiter"
        assert root.wait(5) is not None
    finally:
        root.kill()
        root.wait()


def test_the_watch_ends_when_the_run_has_ended():
    root = live(0)
    root_id = ident(root)
    root.wait()
    assert capwatch.watch(root_id, None, 128, measure=lambda: 10_000) == "ended"


# -- the measure ---------------------------------------------------------------------------

def test_linux_counts_anonymous_shared_and_swapped_memory_only(tmp_path):
    status = tmp_path / "42" / "status"
    status.parent.mkdir()
    status.write_text("Name:\tx\nVmRSS:\t 900000 kB\nRssAnon:\t  1024 kB\nRssFile:\t"
                      " 800000 kB\nRssShmem:\t  2048 kB\nVmSwap:\t  1024 kB\n")
    assert capwatch._linux_held(42, str(tmp_path)) == 4096 * 1024
    assert capwatch._linux_held(43, str(tmp_path)) == 0


def test_use_mib_sums_the_tree_and_counts_a_gone_process_as_nothing():
    me = os.getpid()
    alone = capwatch.use_mib([me])
    assert alone > 0
    assert capwatch.use_mib([me, me]) >= 2 * alone - 1
    assert capwatch.use_mib([2 ** 22 + 1]) == 0


# -- T6: a real tree --------------------------------------------------------------------------

#: A root that starts a child, which starts a grandchild; each of the two holds 64 MiB it
#: wrote to, and the grandchild touches `ready` once both hold it.
GREEDY = textwrap.dedent("""\
    import os, subprocess, sys, time
    depth, ready = int(sys.argv[1]), sys.argv[2]
    if depth < 2:
        subprocess.Popen([sys.executable, __file__, str(depth + 1), ready])
    if depth:
        held = bytearray(64 << 20)
        held[::4096] = b"x" * (len(held) // 4096)
        if depth == 2:
            time.sleep(0.3)
            open(ready, "w").close()
    time.sleep(60)
    """)

#: A root that reads a 256 MiB file through the page cache, then waits.
READER = textwrap.dedent("""\
    import sys, time
    with open(sys.argv[1], "rb") as fh:
        while fh.read(1 << 20):
            pass
    open(sys.argv[2], "w").close()
    time.sleep(60)
    """)


def wait_for(path: Path, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while not path.exists():
        assert time.monotonic() < deadline, f"{path.name} did not appear"
        time.sleep(0.02)


def test_the_watch_ends_a_tree_past_its_figure_and_leaves_a_sibling(tmp_path):
    script = tmp_path / "greedy.py"
    script.write_text(GREEDY)
    sibling = subprocess.Popen([sys.executable, "-c", "import time\n"
                                "held = bytearray(64 << 20); held[::4096] = b'x' * "
                                "(len(held) // 4096); time.sleep(60)"])
    ready = tmp_path / "ready"
    err = tmp_path / "err"
    try:
        with open(err, "wb") as err_fh:
            child = proc.spawn([sys.executable, str(script), "0", str(ready)], cap=WATCH,
                               stderr=err_fh)
        wait_for(ready, 30)
        held = time.monotonic()
        child.wait(10)
        assert time.monotonic() - held < 3.0
        assert child.returncode < 0
        assert "past its 128 MiB cap" in err.read_text()
        assert sibling.poll() is None
    finally:
        sibling.kill()
        sibling.wait()


def test_the_watch_leaves_a_run_that_only_reads_through_the_page_cache(tmp_path):
    big = tmp_path / "big"
    with open(big, "wb") as fh:
        block = os.urandom(1 << 20)
        for _ in range(256):
            fh.write(block)
    script = tmp_path / "reader.py"
    script.write_text(READER)
    done = tmp_path / "read"
    child = proc.spawn([sys.executable, str(script), str(big), str(done)], cap=WATCH)
    try:
        wait_for(done, 30)
        time.sleep(3.0)
        assert child.poll() is None
    finally:
        child.lifeline.close()
        child.kill()
        child.wait()
        big.unlink()


def test_a_watched_run_reads_its_watch_from_capped_here():
    code = "from moxi import proc; held = proc.capped_here(); print(held.backend, held.max_mib)"
    done = proc.run([sys.executable, "-c", code], timeout_s=60, cap=WATCH)
    assert done.stdout.decode().split() == ["watch", "128"]
