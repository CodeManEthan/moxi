"""Reads of a file another process replaces, as Windows refuses them for a moment: the
supervisor's answer, the open record, `DevToolsActivePort`, the hold file and the accepted
and pinned accounts. The refusal is made here by a `read_text` that raises
`PermissionError`, with `lock._WINDOWS` or `files._WINDOWS` set; mini-2 runs the real
one."""

from __future__ import annotations

import json
import pathlib
import time
import types

import pytest

from moxi import files

from moxi_browsers import guard, holds, launch, lock, stores

pytestmark = pytest.mark.usefixtures("windows")

_REAL_READ = pathlib.Path.read_text


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(lock, "_WINDOWS", True)


@pytest.fixture
def refuse(monkeypatch):
    """`refuse(match, times)`: a read of a path whose name `match` accepts raises
    `PermissionError` its first `times` times (every time for None); returns the count of
    refusals so far, by name."""
    counts: dict[str, int] = {}
    rules = []

    def read_text(self, *args, **kwargs):
        for match, times in rules:
            if match(self):
                done = counts.get(self.name, 0)
                if times is None or done < times:
                    counts[self.name] = done + 1
                    raise PermissionError(13, "Permission denied", str(self))
        return _REAL_READ(self, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "read_text", read_text)

    def add(match, times=None):
        rules.append((match, times))
        return counts
    return add


class _Reads:
    """A path whose `read_text` raises each of `errors` in turn, then answers `text`."""

    def __init__(self, *errors, text="text"):
        self.errors, self.text, self.calls = list(errors), text, 0

    def read_text(self, encoding):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return self.text


def _refused():
    return PermissionError(13, "Permission denied")


def test_a_refused_read_is_tried_again_on_windows_until_it_reads():
    path = _Reads(_refused(), _refused())
    assert lock.read_text(path, time.monotonic() + 5) == "text"
    assert path.calls == 3


def test_a_read_refused_past_its_bound_raises_after_the_bound():
    path = _Reads(*[_refused() for _ in range(1000)])
    start = time.monotonic()
    with pytest.raises(PermissionError):
        lock.read_text(path, start + 0.2)
    assert time.monotonic() - start >= 0.2
    assert path.calls > 1


def test_with_no_bound_a_refusal_waits_replace_retry():
    path = _Reads(*[_refused() for _ in range(1000)])
    start = time.monotonic()
    with pytest.raises(PermissionError):
        lock.read_text(path)
    assert time.monotonic() - start >= files.REPLACE_RETRY


def test_a_bound_already_past_tries_once():
    path = _Reads(_refused())
    with pytest.raises(PermissionError):
        lock.read_text(path, time.monotonic())
    assert path.calls == 1


def test_elsewhere_and_for_other_errors_a_read_fails_at_once(monkeypatch):
    path = _Reads(FileNotFoundError(2, "gone"))
    with pytest.raises(FileNotFoundError):
        lock.read_text(path, time.monotonic() + 5)
    assert path.calls == 1
    monkeypatch.setattr(lock, "_WINDOWS", False)
    path = _Reads(_refused())
    with pytest.raises(PermissionError):
        lock.read_text(path, time.monotonic() + 5)
    assert path.calls == 1


# --- the supervisor's answer --------------------------------------------------------------

def _answer(tmp_path):
    (tmp_path / launch.ANSWER_FILE).write_text(json.dumps({"ready": {}}), encoding="utf-8")
    return tmp_path


def test_an_answer_refused_while_it_is_replaced_is_read(tmp_path, refuse):
    counts = refuse(lambda path: path.name == launch.ANSWER_FILE, 2)
    assert launch._read_answer(_answer(tmp_path)) == {"ready": {}}
    assert counts == {launch.ANSWER_FILE: 2}


def test_an_answer_that_stays_refused_fails_as_before_after_the_wait(tmp_path, refuse):
    refuse(lambda path: path.name == launch.ANSWER_FILE)
    start = time.monotonic()
    assert launch._read_answer(_answer(tmp_path)) == {
        "failed": "the supervisor's answer can't be read"}
    assert time.monotonic() - start >= files.REPLACE_RETRY


def test_an_answer_s_retry_ends_at_the_open_s_deadline(tmp_path, refuse):
    refuse(lambda path: path.name == launch.ANSWER_FILE)
    start = time.monotonic()
    assert "failed" in launch._read_answer(_answer(tmp_path), start + 0.1)
    assert time.monotonic() - start < files.REPLACE_RETRY - 0.3


# --- the guard's endpoints ----------------------------------------------------------------

def _record(places, name, port, session):
    from moxi.proc import ProcId

    from moxi_browsers import records

    record = records.OpenRecord(
        profile=name, generation="g1", phase="live", command=ProcId(1, 1.0),
        owner=records.Owner(kind="agent", session=session, harness="claude",
                            session_proc=ProcId(2, 2.0)),
        opened_at="2026-12-23T00:00:00Z", live_at="2026-12-23T00:00:01Z",
        endpoint=f"ws://127.0.0.1:{port}/devtools/browser/x")
    lock.record_path(places, name).parent.mkdir(parents=True, exist_ok=True)
    lock.record_path(places, name).write_text(json.dumps(record.to_dict()), encoding="utf-8")


def _held(guarded, make_store, ports):
    """Profiles `work`, `p1`, `p2`..., each with an open record of another session at its
    port of `ports` and a `DevToolsActivePort` naming it."""
    names = ["work", *(f"p{i}" for i in range(1, len(ports)))]
    for name, port in zip(names, ports, strict=True):
        store = guarded.store if name == "work" else make_store(
            guarded.home / "stores" / name, {"Default": []})
        if name != "work":
            guarded.register(name, store)
        _record(guarded.places, name, port, "s-other")
        (store / "DevToolsActivePort").write_text(f"{port}\n/devtools/browser/x\n",
                                                  encoding="utf-8")


def _endpoint_file(path):
    return path.name == "DevToolsActivePort" or path.parent.name == lock.LOCKS_DIR


def test_a_record_refused_while_it_is_replaced_still_names_its_holder(
        guarded, make_store, refuse):
    _held(guarded, make_store, [9333])
    counts = refuse(_endpoint_file, 1)
    assert "session s-other" in guarded("playwright-cli attach --cdp http://127.0.0.1:9333")
    assert counts == {"work.json": 1, "DevToolsActivePort": 1}


def test_the_guard_s_reads_share_one_bound(guarded, make_store, refuse):
    _held(guarded, make_store, [9333, 9334, 9335])
    counts = refuse(_endpoint_file)
    start = time.monotonic()
    assert guarded("playwright-cli attach --cdp http://127.0.0.1:9333") is None
    took = time.monotonic() - start
    assert set(counts) == {"work.json", "p1.json", "p2.json", "DevToolsActivePort"}
    assert guard.ENDPOINT_READS_S <= took < 4 * guard.ENDPOINT_READS_S


# --- the hold file, the accepted and the pinned accounts ----------------------------------

_KEPT = [
    (holds.holds_path, {"holds": [{"hold": "h1", "at": "2026-01-01T00:00:00Z"}]},
     lambda places: [one.hold for one in holds.read_file(places, "work")], ["h1"],
     holds.HoldFileDamaged),
    (stores.accounts_path, {"v": 1, "accepted": [{"gaia": "g1"}]},
     lambda places: [one.gaia for one in stores.accepted(places, "work")], ["g1"],
     stores.StoreUnreadable),
    (stores.pins_path, {"v": 1, "pinned": [{"gaia": "g1"}]},
     lambda places: [one.gaia for one in stores.pinned(places, "work")], ["g1"],
     stores.StoreUnreadable),
]


@pytest.mark.parametrize("path_of, held, read, want, error", _KEPT,
                         ids=["holds", "accepted", "pinned"])
def test_a_kept_file_refused_while_it_is_replaced_is_read(
        tmp_path, refuse, monkeypatch, path_of, held, read, want, error):
    monkeypatch.setattr(files, "_WINDOWS", True)
    places = types.SimpleNamespace(state_dir=tmp_path)
    path = path_of(places, "work")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(held), encoding="utf-8")
    counts = refuse(lambda one: one == path, 2)
    assert read(places) == want
    assert counts == {path.name: 2}


@pytest.mark.parametrize("path_of, held, read, want, error", _KEPT,
                         ids=["holds", "accepted", "pinned"])
def test_a_kept_file_that_stays_refused_is_never_read_as_empty(
        tmp_path, refuse, monkeypatch, path_of, held, read, want, error):
    monkeypatch.setattr(files, "_WINDOWS", True)
    monkeypatch.setattr(files, "REPLACE_RETRY", 0.05)
    places = types.SimpleNamespace(state_dir=tmp_path)
    path = path_of(places, "work")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(held), encoding="utf-8")
    refuse(lambda one: one == path)
    with pytest.raises(error):
        read(places)
