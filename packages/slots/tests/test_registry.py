"""The registry file and the module lock."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import pytest

from moxi_dev.testing import PROC_WAIT_S
from moxi_slots import places, registry
from moxi_slots.errors import Refused, RegistryError, TryAgain
from moxi_slots.model import Hold, Last
from moxi_slots.registry import BackendRow, JobRecord, ProcRef, Registry, Row

pytestmark = pytest.mark.touches("packages/slots/src/moxi_slots/registry.py")


def test_no_file_is_an_empty_registry():
    assert registry.read().rows == {}


def test_a_registry_reads_back_as_written():
    later = time.time() + 600
    reg = Registry({3: Row(100.0, "review", Hold("run-1", later),
                           Last(200.0, "agent", {"session": "s1"})),
                    12: Row(150.0)})
    registry.write(reg)
    if sys.platform != "win32":
        assert oct(os.stat(places.registry()).st_mode & 0o777) == "0o600"
    back = registry.read()
    assert back.rows == reg.rows
    assert back.by_name("review") == 3 and back.by_name("other") is None
    data = json.loads(places.registry().read_text())
    assert data["version"] == 2 and set(data["slots"]) == {"3", "12"}


def test_a_hold_until_released_is_kept_by_every_write():
    reg = Registry({4: Row(1.0, hold=Hold("park-1", None))})
    registry.write(reg)
    data = json.loads(places.registry().read_text())
    assert data["slots"]["4"]["hold"] == {"holder": "park-1", "until": None}
    assert registry.expired_holds(registry.read()) == []
    registry.write(registry.read())
    assert registry.read().rows[4].hold == Hold("park-1", None)


def test_a_version_1_registry_is_read_and_written_back_as_version_2():
    places.registry().parent.mkdir(parents=True, exist_ok=True)
    later = time.time() + 600
    places.registry().write_text(json.dumps(
        {"version": 1, "slots": {"2": {"created": 5.0, "name": None,
                                       "hold": {"holder": "run-1", "until": later},
                                       "last": {"at": 6.0, "label": "agent",
                                                "meta": {"request_id": "r1"}}}}}))
    back = registry.read()
    assert back.rows[2] == Row(5.0, None, Hold("run-1", later),
                               Last(6.0, "agent", {"request_id": "r1"}))
    registry.write(back)
    assert json.loads(places.registry().read_text())["version"] == 2


def test_a_write_drops_holds_that_ran_out():
    reg = Registry({1: Row(1.0, hold=Hold("old", time.time() - 1)),
                    2: Row(1.0, hold=Hold("new", time.time() + 60))})
    assert [n for n, _ in registry.expired_holds(reg)] == [1]
    registry.write(reg)
    back = registry.read()
    assert back.rows[1].hold is None and back.rows[2].hold.holder == "new"


@pytest.mark.parametrize("text", ["not json", "[]", '{"version": 4, "slots": {}}',
                                  '{"version": true, "slots": {}}',
                                  '{"version": 1}', '{"version": 1, "slots": {"0": {}}}',
                                  '{"version": 1, "slots": {"x": {"created": 1}}}',
                                  '{"version": 1, "slots": {"1": {"name": "a"}}}',
                                  '{"version": 1, "slots": {"1": {"created": 1, '
                                  '"hold": {"holder": "h"}}}}',
                                  '{"version": 2, "slots": {"1": {"created": 1, '
                                  '"hold": {"holder": "h", "until": "x"}}}}',
                                  '{"version": 2, "slots": {"1": {"created": 1, '
                                  '"backend": {"kind": "wezterm", "server": "s"}}}}',
                                  '{"version": 2, "slots": {}, "jobs": {}}',
                                  '{"version": 3, "slots": {"1": {"created": 1, '
                                  '"backend": {"kind": "wezterm"}}}}',
                                  '{"version": 3, "slots": {"1": {"created": 1, '
                                  '"backend": {"kind": "wezterm", "server": "s", '
                                  '"worker_proc": {"pid": true, "started": 1.0}}}}}',
                                  '{"version": 3, "slots": {}, "jobs": {"j": {"kind": "w"}}}'])
def test_a_registry_slots_cannot_read_raises_naming_the_file(text):
    places.registry().parent.mkdir(parents=True, exist_ok=True)
    places.registry().write_text(text)
    with pytest.raises(RegistryError, match="slots.json"):
        registry.read()


def test_registry_v3_writes_v3_only_while_a_backend_record_or_job_is_present():
    reg = Registry({1: Row(10.0)})
    registry.write(reg)
    data = json.loads(places.registry().read_text())
    assert data["version"] == 2 and "jobs" not in data and "backend" not in data["slots"]["1"]

    backend_row = BackendRow(
        kind="wezterm",
        server="1700000000:42@1700000100000",
        window_id="1",
        home_tab_id="2",
        home_pane_id="3",
        run_tab_id="4",
        run_pane_id="5",
        worker_endpoint="run-abc",
        worker_token="tok-1",
        worker_proc=ProcRef(100, 1700000105.5),
        child_proc=ProcRef(200, 1700000106.25),
        exec_outcome="started",
        exec_line="started",
    )
    job_rec = JobRecord(
        kind="wezterm",
        server="1700000000:42@1700000100000",
        window_id="9",
        tab_id="10",
        pane_id="11",
        worker_endpoint="job-xyz",
        worker_token="jtok-1",
        worker_proc=ProcRef(300, 1700000200.0),
        child_proc=ProcRef(301, 1700000201.0),
        placed_at=1700000199.5,
    )
    reg.rows[1].backend = backend_row
    reg.jobs["build"] = job_rec
    registry.write(reg)
    data = json.loads(places.registry().read_text())
    assert data["version"] == 3
    back = registry.read()
    assert back.rows[1].backend == backend_row
    assert back.jobs == {"build": job_rec}
    assert data["jobs"]["build"]["placed_at"] == 1700000199.5

    # A job record written before `placed_at` existed reads with None.
    del data["jobs"]["build"]["placed_at"]
    places.registry().write_text(json.dumps(data))
    assert registry.read().jobs["build"].placed_at is None

    # Dropping the slot backend record keeps v3 while a job record remains.
    back.rows[1].backend = None
    registry.write(back)
    assert json.loads(places.registry().read_text())["version"] == 3

    # Dropping the last job record returns the file to v2.
    back.jobs.clear()
    registry.write(back)
    data = json.loads(places.registry().read_text())
    assert data["version"] == 2 and "jobs" not in data and "backend" not in data["slots"]["1"]


def test_batch_argv_is_a_valid_refusal_reason():
    err = Refused("batch-argv", "tool.cmd cannot take batch special characters")
    assert err.reason == "batch-argv"


def test_the_lock_not_had_in_its_wait_is_try_again():
    places.module_lock().parent.mkdir(parents=True, exist_ok=True)
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import sys, time\n"
         "from moxi import files\n"
         f"with files.lock({str(places.module_lock())!r}):\n"
         "    print('held', flush=True)\n"
         "    time.sleep(30)\n"],
        stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        with pytest.raises(TryAgain, match="try again"):
            with registry.locked(timeout=0.2):
                pass
    finally:
        holder.kill()
        holder.wait(timeout=PROC_WAIT_S)
    with registry.locked(timeout=5):
        pass
