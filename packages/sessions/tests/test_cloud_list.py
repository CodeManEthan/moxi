"""The list of cloud Claude Code sessions: the forms an id comes in, the list's entries,
when a session is due and the states it turns, the `cloud.*` settings, `moxi sessions
cloud`'s exit codes and `cloud.keep_days`. Nothing here runs `claude`."""

from __future__ import annotations

import json
import logging
import os

import pytest
from conftest import write_config
from moxi.config import ConfigError

from moxi_sessions import cli, cloud, cloudcli, cloudpull, settings

SUFFIX = "01AbCdEfGhIjKlMnOpQr"
KEY = f"session_{SUFFIX}"
KEY_B = "session_01ZyXwVuTsRqPoNmLkJi"
DAY_S = 86400
T0 = 1_796_000_000.0


@pytest.fixture(autouse=True)
def _sessions_logger():
    """Leave the `moxi.sessions` logger as the test found it (the timer's run sets it up)."""
    logger = logging.getLogger("moxi.sessions")
    kept = (list(logger.handlers), logger.level, logger.propagate)
    yield
    logger.handlers[:] = kept[0]
    logger.setLevel(kept[1])
    logger.propagate = kept[2]


@pytest.fixture
def enabled(own_config):
    return write_config(own_config, "[cloud]\nenabled = true\n")


# --- forms ------------------------------------------------------------------------------

@pytest.mark.parametrize(("given", "form"), [
    (KEY, "session"),
    (f"cse_{SUFFIX}", "cse"),
    (f"https://claude.ai/code/{KEY}", "link"),
    (f"https://claude.ai/code/{KEY}?utm_source=made-up&x=1", "link"),
    (f"https://claude.ai/code/{KEY}#made-up", "link"),
    (f"  {KEY}\n", "session"),
    ("session_" + "a" * 16, "session"),
    ("cse_" + "Z9" * 32, "cse"),
])
def test_each_form_maps_to_one_key(given, form):
    key, got = cloud.parse(given)
    assert got == form
    assert key == ("session_" + given.strip().split("_", 1)[1] if form != "link" else KEY)
    assert key.startswith("session_")


@pytest.mark.parametrize("given", [
    "https://claude.ai/share/5f1c2d3e-made-up-share",
    f"https://claude.ai/code/cse_{SUFFIX}",
    f"http://claude.ai/code/{KEY}",
    f"https://claude.ai/code/{KEY}/",
    f"https://example.com/code/{KEY}",
    "session_" + "a" * 15,
    "session_" + "a" * 65,
    "session_01AbCdEfGh-jKlMnOp",
    f"ses_{SUFFIX}",
    f"SESSION_{SUFFIX}",
    SUFFIX,
    "",
    "made-up junk",
])
def test_a_share_link_and_junk_are_refused_and_nothing_is_kept(given):
    with pytest.raises(cloud.Refused, match="not a cloud session id Moxi can pull"):
        cloud.parse(given)
    with pytest.raises(cloud.CloudRefused):
        cloud.cloud_add(given, source="hand")
    assert cloud.entries() == []
    assert not cloud.list_path().exists()


def test_the_list_keeps_the_form_given_and_one_entry_per_session(enabled):
    entry = cloud.cloud_add(f"cse_{SUFFIX}", source="startup", now=T0)
    assert (entry["key"], entry["form"], entry["sources"]) == (KEY, "cse", ["startup"])
    assert entry["store_id"] == cloud.store_id(KEY)
    assert entry["recorded_at"] == cloud.now_stamp(T0)
    again = cloud.cloud_add(f"https://claude.ai/code/{KEY}?x=1", source="hand", now=T0 + 5)
    assert (again["form"], again["sources"]) == ("cse", ["startup", "hand"])
    cloud.cloud_add(KEY, source="hand")
    assert [e["key"] for e in cloud.entries()] == [KEY]
    assert cloud.entry_for(f"cse_{SUFFIX}") == cloud.entry_for(KEY)
    assert cloud.by_store_id() == {cloud.store_id(KEY): cloud.entry_for(KEY)}
    assert cloud.cloud_sessions() == cloud.entries()


def test_an_unknown_source_is_refused():
    with pytest.raises(ValueError):
        cloud.cloud_add(KEY, source="made-up")
    assert cloud.entries() == []


def test_the_store_id_is_a_uuid_from_the_key_alone():
    import uuid

    sid = cloud.store_id(KEY)
    assert uuid.UUID(sid).version == 5
    assert sid == str(uuid.uuid5(cloud.NAMESPACE, f"claude:{KEY}"))
    assert sid != cloud.store_id(KEY_B)
    assert cloud.store_path(sid) == cloud.store_root() / "sessions" / f"{sid}.jsonl"
    assert cloud.link(KEY) == f"https://claude.ai/code/{KEY}"


# --- due and states ---------------------------------------------------------------------

def fresh(now: float = T0) -> dict:
    return cloud.new_entry(KEY, "session", "hand", now)


def test_a_new_session_is_due_at_once():
    assert cloud.is_due(fresh(), now=T0)


def test_the_interval_doubles_to_2_hours_and_goes_back_after_a_new_line():
    entry = fresh()
    now = T0
    cloud.after_pull(entry, cloud.OK, now=now, new_lines=4, lines_stored=4)
    seen = [entry["interval_s"]]
    for _ in range(5):
        assert not cloud.is_due(entry, now=now + entry["interval_s"] - 1)
        now += entry["interval_s"]
        assert cloud.is_due(entry, now=now)
        cloud.after_pull(entry, cloud.OK, now=now, new_lines=0)
        seen.append(entry["interval_s"])
    assert seen == [300, 600, 1200, 2400, 4800, 7200]
    cloud.after_pull(entry, cloud.OK, now=now, new_lines=1)
    assert entry["interval_s"] == cloud.INTERVAL_MIN_S == 300
    assert entry["new_line_at"] == cloud.now_stamp(now)


def test_three_misses_in_a_row_make_a_session_unpullable():
    entry = fresh()
    cloud.after_pull(entry, cloud.NOT_FOUND, now=T0)
    cloud.after_pull(entry, cloud.NO_HISTORY, now=T0 + 1)
    assert entry["state"] == cloud.NEW and entry["misses"] == 2
    cloud.after_pull(entry, cloud.NOT_FOUND, now=T0 + 2)
    assert entry["state"] == cloud.UNPULLABLE
    assert not cloud.is_due(entry, now=T0 + 365 * DAY_S)


def test_misses_and_failures_count_only_in_a_row():
    entry = fresh()
    cloud.after_pull(entry, cloud.NOT_FOUND, now=T0)
    cloud.after_pull(entry, cloud.NOT_FOUND, now=T0)
    cloud.after_pull(entry, cloud.FAILED, now=T0, line="made-up")
    cloud.after_pull(entry, cloud.NOT_FOUND, now=T0)
    assert (entry["misses"], entry["failures"], entry["state"]) == (1, 0, cloud.NEW)
    cloud.after_pull(entry, cloud.FAILED, now=T0)
    cloud.after_pull(entry, cloud.FAILED, now=T0)
    cloud.after_pull(entry, cloud.OK, now=T0, new_lines=1)
    assert (entry["misses"], entry["failures"], entry["state"]) == (0, 0, cloud.LIVE)


def test_three_failures_in_a_row_make_a_session_failing_tried_at_the_longest_interval():
    entry = fresh()
    for n in range(3):
        cloud.after_pull(entry, cloud.FAILED, now=T0,
                         line=f"made-up failure {n}")
    assert entry["state"] == cloud.FAILING
    assert entry["last_answer_line"] == "made-up failure 2"
    assert entry["interval_s"] == cloud.INTERVAL_MAX_S
    assert not cloud.is_due(entry, now=T0 + cloud.INTERVAL_MAX_S - 1)
    assert cloud.is_due(entry, now=T0 + cloud.INTERVAL_MAX_S)


def test_an_ok_pull_brings_an_unpullable_or_failing_session_back():
    for answer in (cloud.NOT_FOUND, cloud.FAILED):
        entry = fresh()
        for _ in range(3):
            cloud.after_pull(entry, answer, now=T0)
        cloud.after_pull(entry, cloud.OK, now=T0, new_lines=2, lines_stored=2)
        assert (entry["state"], entry["misses"], entry["failures"]) == (cloud.LIVE, 0, 0)
        assert entry["interval_s"] == cloud.INTERVAL_MIN_S


def test_any_refusal_repeated_for_one_session_sets_it_aside():
    for answer, times in ((cloud.NO_CHECKOUT, cloud.IN_A_ROW),
                          (cloud.REFUSED, cloud.REFUSED_IN_A_ROW)):
        entry = fresh()
        for n in range(times):
            assert entry["state"] != cloud.UNPULLABLE, (answer, n)
            cloud.after_pull(entry, answer, now=T0)
        assert entry["state"] == cloud.UNPULLABLE
        assert not cloud.is_due(entry, now=T0 + 10 * DAY_S)


def test_what_a_copy_lacks_is_said_in_words():
    entry = cloud.new_entry(KEY, "session", "hand", T0)
    assert cloud.lacks(entry) == [cloud.NO_SUBAGENTS]
    entry["gaps"] = [{"since": None, "until": "2026-12-01T10:00:00Z",
                      "found_at": "2026-12-01T11:00:00Z"}]
    assert cloud.lacks(entry)[0].startswith("Copied from the cloud without its start")
    entry["gaps"] = [{"since": "2026-12-01T10:00:00Z", "until": "2026-12-01T10:05:00Z",
                      "found_at": "2026-12-01T11:00:00Z"}] * 2
    said = cloud.lacks(entry)[0]
    assert said.startswith("Turns between ") and "2 such gaps" in said
    assert cloud.link(KEY) in said


def set_fields(key: str, **fields) -> None:
    def apply(doc):
        doc["sessions"][cloud.HARNESS][key].update(fields)

    cloud.change(apply)


def test_a_session_quiet_past_settle_days_turns_settled_and_isnt_due():
    cloud.cloud_add(KEY, source="hand", now=T0)
    cloud.cloud_add(KEY_B, source="hand", now=T0)
    pulled_at = cloud.now_stamp(T0 - DAY_S)
    set_fields(KEY, state=cloud.LIVE, newest_line_at=cloud.now_stamp(T0 - 8 * DAY_S),
               lines_stored=3, last_pull_at=pulled_at)
    set_fields(KEY_B, state=cloud.LIVE, newest_line_at=cloud.now_stamp(T0 - 6 * DAY_S),
               lines_stored=3, last_pull_at=pulled_at)
    due = cloudpull.settle_due(settle_days=7, now=T0)
    assert [entry["key"] for entry in due] == [KEY_B]
    assert cloud.entry_for(KEY)["state"] == cloud.SETTLED
    assert cloud.entry_for(KEY_B)["state"] == cloud.LIVE
    assert [e["key"] for e in cloudpull.settle_due(settle_days=10, now=T0)] == [KEY_B]


def test_a_new_add_makes_a_settled_or_unpullable_session_one_the_timer_pulls(enabled):
    cloud.cloud_add(KEY, source="startup", now=T0)
    cloud.cloud_add(KEY_B, source="startup", now=T0)
    set_fields(KEY, state=cloud.SETTLED, lines_stored=4, last_pull_at=cloud.now_stamp(T0),
               newest_line_at=cloud.now_stamp(T0 - 30 * DAY_S))
    set_fields(KEY_B, state=cloud.UNPULLABLE, misses=3, last_pull_at=cloud.now_stamp(T0))
    assert cloudpull.settle_due(settle_days=7, now=T0 + DAY_S) == []
    revived = cloud.cloud_add(KEY, source="startup", now=T0 + DAY_S)
    assert revived["state"] == cloud.LIVE
    assert cloud.cloud_add(KEY_B, source="hand", now=T0 + DAY_S)["state"] == cloud.NEW
    assert cloud.entry_for(KEY_B)["misses"] == 0
    due = cloudpull.settle_due(settle_days=7, now=T0 + DAY_S)
    assert sorted(entry["key"] for entry in due) == sorted([KEY, KEY_B])


# --- settings ---------------------------------------------------------------------------

def test_check_text_refuses_a_negative_keep_days_and_takes_0_and_3():
    with pytest.raises(ConfigError) as refused:
        settings.check_text("[cloud]\nkeep_days = -1\n")
    assert refused.value.key == "cloud.keep_days"
    settings.check_text("[cloud]\nkeep_days = 0\n")
    settings.check_text("[cloud]\nkeep_days = 3\n")
    settings.check_text("")


def test_the_cloud_settings_and_their_defaults(own_config):
    assert settings.cloud_enabled() is False
    assert settings.cloud_limits() == (120, 7, 0)
    write_config(own_config, "[cloud]\nenabled = true\npull_wait_s = 9\nsettle_days = 2\n"
                             "keep_days = 5\n")
    assert settings.cloud_enabled() is True
    assert settings.cloud_limits() == (9, 2, 5)
    write_config(own_config, "[cloud]\nkeep_days = -4\n")
    assert settings.cloud_limits()[2] == 0


# --- the commands -----------------------------------------------------------------------

@pytest.mark.parametrize("argv", [["add", KEY], ["pull", KEY], ["pull"]])
def test_with_cloud_pulls_off_every_command_but_list_and_remove_exits_3(argv, capsys):
    assert cli.main(["cloud", *argv]) == 3
    assert cloudpull.OFF_LINE in capsys.readouterr().err
    assert cloud.entries() == []


def test_with_cloud_pulls_off_list_and_remove_still_run(capsys):
    cloud.cloud_add(KEY, source="hand")
    assert cli.main(["cloud", "list"]) == 0
    assert KEY in capsys.readouterr().out
    assert cli.main(["cloud", "remove", KEY]) == 0
    assert "moxi memory reindex" in capsys.readouterr().out
    assert cloud.entries() == []


def test_with_cloud_pulls_off_the_timers_run_exits_3_and_pulls_nothing(capsys):
    cloud.cloud_add(KEY, source="hand")
    assert cloudcli.timer_main(["--due"]) == 3
    assert cloudpull.OFF_LINE in capsys.readouterr().err
    assert cloud.entry_for(KEY)["last_pull_at"] is None
    with pytest.raises(cloudpull.Off):
        cloudpull.cloud_pull(KEY)


@pytest.mark.parametrize("argv", [["add", "made-up junk"], ["pull", "https://claude.ai/share/x"],
                                  ["remove", "session_short"]])
def test_a_bad_form_exits_2(argv, enabled, capsys):
    assert cli.main(["cloud", *argv]) == 2
    assert "not a cloud session id Moxi can pull" in capsys.readouterr().err
    assert cloud.entries() == []


def test_add_records_and_list_shows_it(enabled, capsys):
    assert cli.main(["cloud", "add", f"cse_{SUFFIX}"]) == 0
    sid = cloud.store_id(KEY)
    assert sid in capsys.readouterr().out
    set_fields(KEY, lines_stored=7,
               gaps=[{"at": cloud.now_stamp(T0), "note": "made-up"}])
    assert cli.main(["cloud", "list"]) == 0
    out = capsys.readouterr().out
    for shown in (KEY, sid, "new", "from hand", "7 lines", "1 gaps"):
        assert shown in out
    assert cli.main(["cloud", "list", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert [(e["key"], e["form"], e["store_id"]) for e in doc["sessions"]] == [
        (KEY, "cse", sid)]
    assert doc["leftover"] is None


def test_an_entrys_name_is_kept_by_a_hand_over_shown_by_json_and_not_by_list(enabled, capsys):
    from datetime import UTC, datetime

    entry = cloud.cloud_add(KEY, source="hand")
    assert cloud.IDENTITY not in entry and cloud.identity_of(entry) is None
    assert cloud.IDENTITY not in cloud.new_entry(KEY, "session", "hand", T0)
    assert cli.main(["cloud", "list"]) == 0
    plain = capsys.readouterr().out
    at = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    named, previous, is_renamed = cloud.record_handover(KEY, at=at, identity="alpha")
    assert (named[cloud.IDENTITY], previous, is_renamed) == ("alpha", None, True)
    assert cloud.identity_of(cloud.entry_for(KEY)) == "alpha"
    assert cli.main(["cloud", "list"]) == 0
    assert capsys.readouterr().out.replace("from hand,startup", "from hand") == plain
    assert cli.main(["cloud", "list", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert [e.get(cloud.IDENTITY) for e in doc["sessions"]] == ["alpha"]
    assert [e.get(cloud.IDENTITY) for e in cloud.cloud_sessions()] == ["alpha"]


def test_an_empty_list_says_so(capsys):
    assert cli.main(["cloud", "list"]) == 0
    assert "no cloud sessions recorded" in capsys.readouterr().out


def test_remove_forgets_the_session_and_its_copy_and_says_its_rows_stay(capsys):
    cloud.cloud_add(KEY, source="hand")
    cloud.cloud_add(KEY_B, source="hand")
    path = cloud.store_path(cloud.store_id(KEY))
    other = cloud.store_path(cloud.store_id(KEY_B))
    cloud.store_dir(make=True)
    path.write_text('{"uuid":"made-up"}\n', encoding="utf-8")
    other.write_text('{"uuid":"made-up"}\n', encoding="utf-8")
    assert cli.main(["cloud", "remove", f"https://claude.ai/code/{KEY}"]) == 0
    out = capsys.readouterr().out
    assert cloudcli.REMOVED_LINE in out
    assert "its rows stay in memory's search until moxi memory reindex" in out
    assert not path.exists() and other.exists()
    assert [e["key"] for e in cloud.entries()] == [KEY_B]
    assert cloud.store_dir().is_dir()
    assert cli.main(["cloud", "remove", KEY]) == 1
    assert "is not recorded" in capsys.readouterr().err


# --- keep_days --------------------------------------------------------------------------

def stored_session(key: str, *, newest_days_ago: float | None, now: float) -> object:
    """A listed session with a stored copy whose newest line is `newest_days_ago` old."""
    cloud.cloud_add(key, source="hand", now=now)
    newest = None if newest_days_ago is None else cloud.now_stamp(now - newest_days_ago * DAY_S)
    set_fields(key, state=cloud.LIVE, lines_stored=1, newest_line_at=newest,
               last_pull_at=cloud.now_stamp(now))
    cloud.store_dir(make=True)
    path = cloud.store_path(cloud.store_id(key))
    path.write_text('{"uuid":"made-up"}\n', encoding="utf-8")
    return path


def test_keep_days_0_removes_nothing_however_old(enabled, own_config):
    import time

    now = time.time()
    old = stored_session(KEY, newest_days_ago=4000, now=now)
    assert cloudcli.timer_main(["--due"]) == 0
    assert old.exists() and cloud.entry_for(KEY) is not None
    assert cloudpull.remove_old(keep_days=0, now=now) == []
    write_config(own_config, "[cloud]\nenabled = true\nkeep_days = -1\n")
    assert cloudcli.timer_main(["--due"]) == 0
    assert old.exists()


def test_keep_days_removes_only_the_copies_older_than_it(own_config):
    import time

    write_config(own_config, "[cloud]\nenabled = true\nkeep_days = 3\n")
    now = time.time()
    old = stored_session(KEY, newest_days_ago=3.5, now=now)
    young = stored_session(KEY_B, newest_days_ago=2.5, now=now)
    undated = stored_session("session_01UndatedUndatedXy", newest_days_ago=None, now=now)
    assert cloudcli.timer_main(["--due"]) == 0
    assert not old.exists() and cloud.entry_for(KEY) is None
    assert young.exists() and undated.exists()
    assert sorted(e["key"] for e in cloud.entries()) == sorted(
        [KEY_B, "session_01UndatedUndatedXy"])


# --- the pull folder --------------------------------------------------------------------

def copy_heading(path, cwd: str, *, before: int = 3) -> None:
    lines = [json.dumps({"type": "queue-operation", "n": n}) for n in range(before)]
    lines.append(json.dumps({"type": "user", "uuid": "u-1", "cwd": cwd}))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_a_transcript_whose_head_names_the_pull_dir_is_a_pull_copy(tmp_path):
    pull_dir = cloud.pull_dir()
    pull_dir.mkdir(parents=True)
    copy = tmp_path / "copy.jsonl"
    copy_heading(copy, str(pull_dir))
    assert cloud.is_pull_copy(copy)
    other = tmp_path / "other.jsonl"
    copy_heading(other, str(tmp_path))
    assert not cloud.is_pull_copy(other)
    far = tmp_path / "far.jsonl"
    copy_heading(far, str(pull_dir), before=60)
    assert not cloud.is_pull_copy(far)
    assert not cloud.is_pull_copy(tmp_path / "missing.jsonl")


def test_the_pull_dir_test_resolves_a_symlinked_spelling(tmp_path):
    from moxi_dev.testing import NO_SYMLINKS, can_symlink

    if not can_symlink():
        pytest.skip(NO_SYMLINKS)
    pull_dir = cloud.pull_dir()
    pull_dir.mkdir(parents=True)
    link = tmp_path / "linked-state"
    link.symlink_to(pull_dir.parent, target_is_directory=True)
    copy = tmp_path / "copy.jsonl"
    copy_heading(copy, str(link / pull_dir.name))
    assert cloud.is_pull_copy(copy)


@pytest.mark.skipif(os.path.normcase("A") != "a", reason="names fold case only "
                    "on Windows")
def test_the_pull_dir_test_folds_case_on_windows(tmp_path):
    pull_dir = cloud.pull_dir()
    pull_dir.mkdir(parents=True)
    copy = tmp_path / "copy.jsonl"
    copy_heading(copy, str(pull_dir).upper())
    assert cloud.is_pull_copy(copy)
