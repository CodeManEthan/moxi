"""`moxi._win.Job.end`'s decisions, through stand-in Windows calls, on every system: the
handles it takes before the terminate, the list read again until nothing new is on it,
the bound, a pid that is gone, one that may not be opened, and every handle closed."""

from __future__ import annotations

import pytest

from moxi import _win

GONE, DENIED = "gone", "denied"


class Calls:
    """Stand-in Windows calls for one job. `lists` are the job's pid lists, read in turn,
    the last one for ever after (an `OSError` in it is raised by that read); `opens` says
    of a pid that it is GONE or DENIED (any other opens); `stays` names the pids whose
    handle is never signalled. Every act is written down in `acts`."""

    def __init__(self, *lists, opens=None, stays=(), terminate_fails=False,
                 wait_raises=None):
        self.lists = list(lists)
        self.opens = dict(opens or {})
        self.stays = set(stays)
        self.terminate_fails = terminate_fails
        self.wait_raises = wait_raises
        self.acts: list[tuple] = []
        self.open_handles: dict[int, int] = {}
        self.closed: list[int] = []
        self.terminated = False

    def pids(self):
        self.acts.append(("list",))
        listed = self.lists.pop(0) if len(self.lists) > 1 else self.lists[0]
        if isinstance(listed, OSError):
            raise listed
        return list(listed)

    def open(self, pid):
        self.acts.append(("open", pid))
        how = self.opens.get(pid)
        if how == GONE:
            raise ProcessLookupError(pid)
        if how == DENIED:
            return None
        handle = 1000 + pid
        self.open_handles[handle] = pid
        return handle

    def terminate(self, exit_code):
        self.acts.append(("terminate", exit_code))
        if self.terminate_fails:
            raise OSError("no terminate")
        self.terminated = True

    def wait(self, handle, timeout_ms):
        pid = self.open_handles[handle]
        self.acts.append(("wait", pid, timeout_ms))
        assert self.terminated, "waited on a process before the job was terminated"
        if self.wait_raises is not None:
            raise self.wait_raises
        return pid not in self.stays

    def close(self, handle):
        assert handle in self.open_handles and handle not in self.closed, handle
        self.closed.append(handle)

    def all_closed(self) -> bool:
        return sorted(self.closed) == sorted(self.open_handles)

    def before_terminate(self) -> list[tuple]:
        return self.acts[:self.acts.index(("terminate", 1))]


def test_every_process_is_held_before_the_terminate_and_waited_for_after():
    calls = Calls([7, 8], [7, 8])

    ended = _win._end_listed(calls, 5.0, 1)

    assert ended.gone and ended == ((), (), None)
    assert ("open", 7) in calls.before_terminate()
    assert ("open", 8) in calls.before_terminate()
    assert [act[:2] for act in calls.acts if act[0] == "wait"] == [("wait", 7), ("wait", 8)]
    assert calls.all_closed()


def test_an_empty_job_is_listed_terminated_and_left():
    calls = Calls([])

    ended = _win._end_listed(calls, 5.0, 1)

    assert ended.gone
    assert calls.acts == [("list",), ("terminate", 1), ("list",)]


def test_a_process_that_joins_while_the_list_is_read_is_held_too():
    calls = Calls([7], [7, 9], [7, 9])

    ended = _win._end_listed(calls, 5.0, 1)

    assert ended.gone
    assert calls.before_terminate() == [("list",), ("open", 7), ("list",), ("open", 9),
                                        ("list",)]
    assert {act[1] for act in calls.acts if act[0] == "wait"} == {7, 9}
    assert calls.all_closed()


def test_a_process_listed_only_after_the_terminate_is_waited_for_too():
    calls = Calls([7], [7], [7, 9])

    ended = _win._end_listed(calls, 5.0, 1)

    assert ended.gone
    assert {act[1] for act in calls.acts if act[0] == "wait"} == {7, 9}
    assert calls.all_closed()


def test_a_list_that_keeps_growing_is_read_only_within_the_bound():
    grows = [list(range(1, n + 1)) for n in range(1, 400)]
    calls = Calls(*grows)

    ended = _win._end_listed(calls, 0.0, 1)

    assert calls.before_terminate().count(("list",)) == 1
    assert calls.acts.count(("list",)) == 2
    assert ended.gone
    assert calls.all_closed()


def test_processes_not_gone_within_the_bound_are_named_and_every_wait_kept_within_it():
    calls = Calls([7, 8, 9], stays={7, 9})

    ended = _win._end_listed(calls, 0.25, 1)

    assert ended.left == (7, 9) and not ended.gone
    assert ended.unopened == () and ended.error is None
    waits = [act for act in calls.acts if act[0] == "wait"]
    assert len(waits) == 3 and all(0 <= ms <= 250 for _, _, ms in waits)
    assert calls.all_closed()


def test_a_bound_already_passed_still_looks_at_each_process_once():
    calls = Calls([7, 8], stays={8})

    ended = _win._end_listed(calls, 0.0, 1)

    assert [act for act in calls.acts if act[0] == "wait"] == [("wait", 7, 0), ("wait", 8, 0)]
    assert ended.left == (8,)


def test_a_process_gone_before_its_handle_is_taken_counts_as_gone():
    calls = Calls([7, 8], opens={7: GONE})

    ended = _win._end_listed(calls, 5.0, 1)

    assert ended.gone
    assert [act[1] for act in calls.acts if act[0] == "wait"] == [8]
    assert calls.acts.count(("open", 7)) == 1
    assert calls.all_closed()


def test_a_process_that_may_not_be_opened_is_named_and_not_taken_for_gone():
    calls = Calls([7, 8], opens={7: DENIED})

    ended = _win._end_listed(calls, 5.0, 1)

    assert ended.unopened == (7,) and ended.left == ()
    assert not ended.gone
    assert calls.acts.count(("open", 7)) == 1
    assert calls.all_closed()


def test_a_list_that_cannot_be_read_still_terminates_and_is_named():
    refused = OSError("no list")
    calls = Calls(refused)

    ended = _win._end_listed(calls, 5.0, 1)

    assert ended.error is refused and not ended.gone
    assert calls.acts == [("list",), ("terminate", 1)]


def test_what_was_found_before_the_list_failed_is_still_waited_for():
    refused = OSError("no list")
    calls = Calls([7], refused, stays={7})

    ended = _win._end_listed(calls, 0.0, 1)

    assert ended.error is refused and ended.left == (7,)
    assert ("terminate", 1) in calls.acts
    assert calls.all_closed()


def test_a_terminate_that_fails_raises_with_every_handle_closed():
    calls = Calls([7, 8], terminate_fails=True)

    with pytest.raises(OSError, match="no terminate"):
        _win._end_listed(calls, 5.0, 1)

    assert calls.all_closed() and len(calls.closed) == 2


def test_a_wait_that_fails_leaves_its_process_named_and_its_handle_closed():
    calls = Calls([7], wait_raises=OSError("no wait"))

    ended = _win._end_listed(calls, 5.0, 1)

    assert ended.left == (7,) and str(ended.error) == "no wait"
    assert calls.all_closed()


def test_an_interrupt_while_waiting_is_raised_with_every_handle_closed():
    calls = Calls([7, 8], wait_raises=KeyboardInterrupt())

    with pytest.raises(KeyboardInterrupt):
        _win._end_listed(calls, 5.0, 1)

    assert calls.all_closed() and len(calls.closed) == 2


def test_the_exit_code_reaches_the_terminate():
    calls = Calls([])

    _win._end_listed(calls, 5.0, 9)

    assert ("terminate", 9) in calls.acts


def test_a_closed_job_ends_nothing():
    job = object.__new__(_win.Job)
    job._handle = None

    assert job.end(5.0) == ((), (), None)
