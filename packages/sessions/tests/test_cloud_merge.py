"""Which lines of a pull's copy the store keeps, the merge, and how it is written. The
copies are built in the shapes a real pull's copy holds (`cloud_kit.build_copy`),
all text made up."""

from __future__ import annotations

import json
import os

import pytest
from moxi import files
from cloud_kit import CALLER, build_copy, cloud_line, cloud_session, compact_boundary

from moxi_sessions import cloud, cloudmerge

SID = cloud.store_id("session_01AbCdEfGhIjKlMnOpQr")
#: When the pull that made these copies began: after every cloud line, before its own.
SINCE = cloud.stamp_seconds("2026-12-08T12:00:00.000Z")
PULL_DIR = "/home/you/.local/state/moxi/sessions/cloud-pull"


def copy_of(lines: list[dict], *, local_id: str = "11111111-aaaa-4bbb-8ccc-000000000001",
            cwd: str = PULL_DIR, **options) -> list[dict]:
    """A pull's copy of `lines`, parsed as the pull reads it."""
    return cloudmerge.parse_lines(build_copy(lines, cwd=cwd, local_id=local_id,
                                             caller=CALLER, **options))


def stored_form(lines: list[dict], *, local_id: str = "11111111-aaaa-4bbb-8ccc-000000000001",
                cwd: str = PULL_DIR) -> list[dict]:
    """The pull's cloud lines of a copy of `lines`, as the store keeps them."""
    return [cloudmerge.as_stored(line, SID)
            for line in cloudmerge.cloud_lines(copy_of(lines, local_id=local_id, cwd=cwd), SINCE)]


def uuids(lines) -> list[str]:
    return [line["uuid"] for line in lines]


# --- the cloud's lines ------------------------------------------------------------------

def test_only_the_clouds_lines_are_kept_with_the_clouds_stop_hook_summary():
    lines = cloud_session("c", 4)
    copy = copy_of(lines)
    assert any(line.get("type") == "derived-from" for line in copy)
    kept = cloudmerge.cloud_lines(copy, SINCE)
    assert uuids(kept) == ["c-000", "c-001", "c-002", "c-003", "c-stop-0"]
    assert kept[-1]["subtype"] == "stop_hook_summary" and "remoteSourced" not in kept[-1]


def test_every_line_of_the_copys_own_and_every_bookkeeping_line_is_dropped():
    local_id = "22222222-aaaa-4bbb-8ccc-000000000002"
    copy = copy_of(cloud_session("c", 2), local_id=local_id)
    kept = cloudmerge.cloud_lines(copy, SINCE)
    own = [line for line in copy if str(line.get("uuid", "")).startswith(local_id)]
    assert {line["uuid"].removeprefix(local_id) for line in own} == {
        "-meta", "-resumed", "-prompt", "-env", "-model", "-tokens", "-thinking", "-text",
        "-change", "-stop"}
    resumed = next(line for line in own if line["uuid"].endswith("-resumed"))
    assert resumed["parentUuid"] == "c-stop-0"
    assert not any(line["uuid"].startswith(local_id) for line in kept)
    assert all("uuid" in line for line in kept)
    assert not any(line.get("type") in ("derived-from", "session-owner", "last-prompt",
                                        "cost-state", "queue-operation") for line in kept)


def test_a_stop_hook_summary_whose_parent_is_the_copys_own_is_dropped():
    own_parent = {"type": "user", "uuid": "own-1", "parentUuid": "c-001", "message": {}}
    own_stop = {"type": "system", "subtype": "stop_hook_summary", "uuid": "own-stop",
                "parentUuid": "own-1"}
    lines = [*cloud_session("c", 2, summary=False), own_parent, own_stop]
    assert uuids(cloudmerge.cloud_lines(lines, SINCE)) == ["c-000", "c-001"]


def test_a_cut_last_line_is_skipped():
    copy = copy_of(cloud_session("c", 2), own=False, cut_last=True)
    assert uuids(cloudmerge.cloud_lines(copy, SINCE)) == ["c-000", "c-001", "c-stop-0"]


def test_a_kept_line_gets_the_store_id_and_loses_its_cwd_and_entrypoint_and_nothing_else():
    line = cloudmerge.cloud_lines(copy_of(cloud_session("c", 1)), SINCE)[0]
    assert line["entrypoint"] == "sdk-cli" and line["cwd"] == PULL_DIR
    stored = cloudmerge.as_stored(line, SID)
    assert stored["sessionId"] == SID and "cwd" not in stored and "entrypoint" not in stored
    assert {k: v for k, v in stored.items() if k != "sessionId"} == {
        k: v for k, v in line.items() if k not in ("sessionId", "cwd", "entrypoint")}
    assert list(stored) == [k for k in line if k not in ("cwd", "entrypoint")]
    assert "sessionId" not in cloudmerge.as_stored({"uuid": "x", "cwd": "/w"}, SID)


# --- the merge --------------------------------------------------------------------------

def test_a_first_pull_stores_the_pulls_lines():
    pulled = stored_form(cloud_session("c", 4))
    merged = cloudmerge.merge([], pulled)
    assert (merged.lines, merged.new_lines, merged.gap) == (pulled, 5, None)


def test_a_pull_that_covers_the_stored_lines_and_more_appends():
    stored = stored_form(cloud_session("c", 2, summary=False))
    pulled = stored_form(cloud_session("c", 4, summary=False))
    merged = cloudmerge.merge(stored, pulled)
    assert uuids(merged.lines) == ["c-000", "c-001", "c-002", "c-003"]
    assert (merged.new_lines, merged.gap) == (2, None)


def compacted(shape: str) -> list[dict]:
    """A compacted session's copy: the boundary first, or the kept messages before it."""
    boundary = compact_boundary("b-1", "c-005", minute=30)
    after = cloud_session("n", 2, start=40, parent="b-1", summary=False)
    if shape == "boundary-first":
        return stored_form([boundary, *after])
    return stored_form([*cloud_session("c", 2, start=4, parent="c-003", summary=False),
                        boundary, *after])


@pytest.mark.parametrize("shape", ["boundary-first", "kept-first"])
def test_a_compacted_copy_drops_no_stored_line(shape):
    stored = stored_form(cloud_session("c", 6, summary=False))
    merged = cloudmerge.merge(stored, compacted(shape))
    assert uuids(merged.lines) == [*uuids(stored), "b-1", "n-040", "n-041"]
    assert (merged.new_lines, merged.gap) == (3, None)


@pytest.mark.parametrize("shape", ["boundary-first", "kept-first"])
def test_turns_missing_before_a_compacted_copy_are_a_gap_with_both_times(shape):
    stored = stored_form(cloud_session("c", 2, summary=False))
    pulled = compacted(shape)
    merged = cloudmerge.merge(stored, pulled)
    assert uuids(merged.lines) == [*uuids(stored), *uuids(pulled)]
    assert merged.gap == cloudmerge.Gap("2026-12-01T10:01:00.000Z", pulled[0]["timestamp"])
    assert cloudmerge.merge(merged.lines, pulled).gap is None
    assert cloudmerge.merge([], pulled).gap == cloudmerge.Gap(None, pulled[0]["timestamp"])


def test_the_lines_a_copy_makes_up_for_a_running_call_are_dropped():
    made_up = [dict(cloud_line(uid, "c-001"), version="9.9.9",
                    timestamp="2026-12-08T12:00:01.000Z") for uid in ("m-1", "m-2")]
    late = dict(cloud_line("c-late", "c-001"), timestamp="2026-12-08T12:00:01.000Z")
    late.pop("version", None)
    lines = [*cloud_session("c", 2, summary=False), late, *made_up]
    assert uuids(cloudmerge.cloud_lines(copy_of(lines), SINCE)) == ["c-000", "c-001", "c-late"]


def test_a_shorter_version_of_a_stored_line_never_replaces_it():
    first = cloud_session("c", 2, summary=False)
    cut = dict(first[1], message={"role": "assistant", "content": "cut"}, note="x" * 500)
    longer = dict(first[0], message={"role": "user", "content": "made-up text, and more of it"})
    merged = cloudmerge.merge(stored_form(first), stored_form([longer, cut]))
    assert merged.lines == [stored_form([longer])[0], stored_form(first)[1]]
    assert merged.new_lines == 0


def test_an_older_copy_after_a_newer_one_loses_nothing():
    newer = stored_form(cloud_session("c", 6, summary=False))
    merged = cloudmerge.merge(newer, newer[:3])
    assert (merged.lines, merged.new_lines, merged.gap) == (newer, 0, None)


def test_no_uuid_is_kept_twice():
    stored = stored_form(cloud_session("c", 4, summary=False))
    again = cloud_session("n", 1, start=40, parent="b-1", summary=False)
    pulled = stored_form([compact_boundary("b-1", "c-001"), *again, again[0],
                          cloud_line("c-000", None, minute=0)])
    merged = cloudmerge.merge(stored, pulled)
    assert uuids(merged.lines) == [*uuids(stored), "b-1", "n-040"]


# --- writing ----------------------------------------------------------------------------

def written(path) -> list[dict]:
    return [json.loads(raw) for raw in path.read_text(encoding="utf-8").splitlines()]


def test_append_and_rewrite_are_chosen_on_the_rewritten_lines(tmp_path):
    path = tmp_path / "store.jsonl"
    first = stored_form(cloud_session("c", 2, summary=False),
                        local_id="aaaaaaaa-0000-4000-8000-000000000001", cwd="/pull/one")
    assert cloudmerge.write(path, [], first) == "rewrite"
    before = path.read_bytes()
    stored = cloudmerge.read_stored(path)
    second = stored_form(cloud_session("c", 3, summary=False),
                         local_id="bbbbbbbb-0000-4000-8000-000000000002", cwd="/pull/two")
    merged = cloudmerge.merge(stored, second)
    assert cloudmerge.write(path, stored, merged.lines) == "append"
    assert path.read_bytes().startswith(before)
    assert written(path) == second
    stored = cloudmerge.read_stored(path)
    assert cloudmerge.write(path, stored, stored) == "same"
    fewer = stored[:1] + stored[2:]
    assert cloudmerge.write(path, stored, fewer) == "rewrite"
    assert written(path) == fewer


def test_a_failed_replace_leaves_the_stored_file_as_it_was(tmp_path, monkeypatch):
    store_dir = tmp_path / "store"
    path = store_dir / "store.jsonl"
    stored = stored_form(cloud_session("c", 3, summary=False))
    cloudmerge.write(path, [], stored)
    before = path.read_bytes()

    def refuse(src, dst):
        raise PermissionError(13, "made-up: a reader holds the file", str(dst))

    monkeypatch.setattr(files, "replace", refuse)
    with pytest.raises(OSError):
        cloudmerge.write(path, stored, stored[1:])
    assert path.read_bytes() == before
    assert os.listdir(store_dir) == ["store.jsonl"]


def test_the_newest_time_is_the_newest_stored_stamp():
    lines = stored_form(cloud_session("c", 3))
    assert cloudmerge.newest_time(lines) == "2026-12-01T10:03:30.000Z"
    assert cloudmerge.newest_time([{"uuid": "x"}]) is None


def test_a_store_that_ends_in_a_cut_line_is_rewritten_not_appended_to(tmp_path):
    path = tmp_path / "store.jsonl"
    stored = stored_form(cloud_session("c", 2, summary=False))
    cloudmerge.write(path, [], stored)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write('{"uuid":"cut-')
    more = stored_form(cloud_session("c", 3, summary=False))
    assert cloudmerge.write(path, cloudmerge.read_stored(path), more) == "rewrite"
    assert written(path) == more
