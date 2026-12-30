"""The durations records stay bounded: each write keeps the newest few and removes the
rest, and the record a reader reads is among those kept."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from moxi_dev import durations

RUN = durations.PackageRun(tiers="all", tests={"tests/test_it.py::test_0": {"call": 1.0}})


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", *args],
        cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def written_at(path: Path, seconds: int) -> None:
    os.utime(path, ns=(seconds * 10**9, seconds * 10**9))


def test_a_write_past_the_bound_removes_the_oldest_record(tmp_path):
    records_dir = tmp_path / "durations"
    names = [f"{number:040x}" for number in range(1, durations.KEPT_RECORDS + 1)]
    for at, name in enumerate(names, start=1):
        written_at(durations.keep(records_dir, name, {"cache": RUN}), 1_000 * at)
    assert sorted(path.stem for path in records_dir.glob("*.json")) == names
    newest = durations.keep(records_dir, "f" * 40, {"cache": RUN})
    kept = sorted(path.stem for path in records_dir.glob("*.json"))
    assert len(kept) == durations.KEPT_RECORDS
    assert names[0] not in kept and newest.stem in kept and names[1:] == kept[:-1]
    # A record written again counts as new: the oldest by its last write goes instead.
    durations.keep(records_dir, names[1], {"comms": RUN})
    durations.keep(records_dir, "e" * 40, {"cache": RUN})
    kept = {path.stem for path in records_dir.glob("*.json")}
    assert len(kept) == durations.KEPT_RECORDS
    assert names[1] in kept and names[2] not in kept
    assert set(durations.read_record(records_dir / f"{names[1]}.json")) == {"cache",
                                                                            "comms"}
    assert not list(records_dir.glob("*.part"))


def test_the_record_the_comparison_reads_stays_and_an_older_one_goes(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    shas = []
    for name in ("a", "b"):
        (root / name).write_text(f"{name}\n")
        git(root, "add", name)
        git(root, "commit", "-q", "-m", name)
        shas.append(git(root, "rev-parse", "HEAD"))
    older, newer = shas
    git(root, "switch", "-q", "-c", "work")
    (root / "c").write_text("c\n")
    git(root, "add", "c")
    git(root, "commit", "-q", "-m", "c")
    head = git(root, "rev-parse", "HEAD")
    records_dir = durations.records_dir(root)
    slower = durations.PackageRun(tiers="all",
                                  tests={"tests/test_it.py::test_0": {"call": 3.0}})
    written_at(durations.keep(records_dir, older, {"cache": slower}), 1_000)
    for number in range(durations.KEPT_RECORDS - 2):
        written_at(durations.keep(records_dir, f"{number:040x}", {"cache": RUN}),
                   2_000 + number)
    written_at(durations.keep(records_dir, newer, {"cache": RUN}), 10**6)
    assert (records_dir / f"{older}.json").exists()
    durations.keep(records_dir, head, {"cache": RUN})
    assert not (records_dir / f"{older}.json").exists()
    assert (records_dir / f"{newer}.json").exists()
    delta = durations.against_main(root, records_dir, {"cache": RUN})
    assert delta is not None and delta.commit == newer and delta.seconds == 0.0
