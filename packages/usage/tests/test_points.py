"""The fixed usage-point bundle, provenance, profiles, and public interface."""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from conftest import write_config
from moxi import modules
from moxi import times
from moxi.config import ConfigError
from moxi_usage import accounts, api, cli, module, points, readings, spend, store


def test_bundle_v1_is_fixed_and_one_whole_bundle_is_one_point():
    assert points.BUNDLE_VERSION == 1
    assert points.BUNDLE_QUANTITIES == {
        "cache_read": 10_000,
        "cache_write": 800,
        "fresh_input": 1_000,
        "output": 200,
    }
    assert points.BUNDLE_FINGERPRINT == (
        "11f4856ca81cdda6ab5ace0ceafff8c54a10bb55be39ba08806697a8f197fa3a")
    vector = points.NormalizedTokenVector(
        fresh_input=1_000, cache_read=10_000, cache_write=800, output=200)
    converted = points.job_usage_points(tokens=vector)
    assert converted.points.value == 1
    assert converted.points.provenance_labels == ("measured",)
    assert converted.points.absent_classes == ()
    assert converted.bundle_fingerprint == points.BUNDLE_FINGERPRINT


def test_partial_and_empty_vectors_keep_absent_classes_out_of_the_sum():
    partial = points.job_usage_points(tokens=points.NormalizedTokenVector(
        fresh_input=1_000, cache_read=None, cache_write=None, output=200))
    assert partial.points.value == 0.5
    assert partial.points.provenance_labels == ("estimate",)
    assert partial.points.absent_classes == ("cache_read", "cache_write")
    empty = points.job_usage_points(tokens=points.NormalizedTokenVector())
    assert empty.points.value is None
    assert empty.points.absent_classes == tuple(sorted(points.TOKEN_CLASSES))
    assert empty.as_dict()["usage_points"]["unknown"] == ["value"]


@pytest.mark.parametrize(
    ("harness", "row", "fresh", "absent"),
    [
        ("claude", {"input": 11_800, "cache_read": 10_000,
                    "cache_write": 800, "output": 200}, 1_000, ()),
        ("antigravity", {"input": 11_000, "cache_read": 10_000,
                         "cache_write": None, "output": 200}, 1_000,
         ("cache_write",)),
        ("antigravity", {"input": 1_000, "cache_read": None,
                         "cache_write": None, "output": 200}, 1_000,
         ("cache_read", "cache_write")),
    ],
)
def test_reader_identities(harness, row, fresh, absent):
    vector = points.NormalizedTokenVector.from_request(row, harness)
    assert vector.fresh_input == fresh
    assert vector.absent_classes == absent


def test_negative_reader_identity_is_a_contract_error_and_other_classes_count():
    vector = points.NormalizedTokenVector.from_request(
        {"input": 5, "cache_read": 7, "cache_write": 3, "output": 200}, "claude")
    assert vector.fresh_input is None
    assert vector.contract_errors == ("contract-error",)
    converted = points.job_usage_points(tokens=vector)
    assert converted.points.value == pytest.approx(0.2511125)
    assert converted.points.absent_classes == ("fresh_input",)


def test_provenance_rules_refuse_empty_or_mixed_measured_labels():
    with pytest.raises(ValueError, match="provenance_labels"):
        points.ProvenancedNumber(value=1, provenance_labels=())
    with pytest.raises(ValueError, match="exclusive"):
        points.ProvenancedNumber(
            value=1, provenance_labels=("measured", "local-only"))


def test_plan_allowance_keeps_period_and_reset_anchor():
    write_config(
        '[[usage_account]]\n'
        'id = "muse"\nname = "Muse"\nharness = "muse"\nhome = "default"\n'
        'plan = { tier = "Team", windows = [{ id = "plan", name = "7d", '
        'minutes = 10080, allowance = 900, unit = "usage_point", period = "7d", '
        'reset_anchor = 1000 }] }\n')
    account = accounts.by_id("muse")
    window = account.plan.windows[0]
    assert window.allowance == 900 and window.period == "7d"
    assert window.reset_anchor == 1000
    assert window.effective()["period"] == "7d"


def test_usage_point_allowance_without_reset_anchor_does_not_invent_used_flow():
    write_config(
        '[[usage_account]]\n'
        'id = "muse"\nname = "Muse"\nharness = "muse"\nhome = "default"\n'
        'plan = { tier = "Team", windows = [{ id = "plan", name = "7d", '
        'minutes = 10080, allowance = 900, unit = "usage_point" }] }\n')
    result = points.usage_points(fresh=False, pull=False, now=1_000)
    window = result.accounts[0].windows[0]
    assert window.capacity.value == 900
    assert window.capacity.provenance_labels == ("configured",)
    assert window.usage_points_left.value is None


def test_provider_unit_allowance_stays_unknown_without_a_documented_counter():
    write_config(
        '[[usage_account]]\n'
        'id = "muse"\nname = "Muse"\nharness = "muse"\nhome = "default"\n'
        'plan = { tier = "Team", windows = [{ id = "plan", name = "7d", '
        'minutes = 10080, allowance = 900, unit = "credit", period = "7d", '
        'reset_anchor = 100 }] }\n')
    result = points.usage_points(fresh=False, pull=False, now=1_000)
    window = result.accounts[0].windows[0]
    assert window.calibration.state == "unsupported-counter"
    assert window.capacity.value is None
    assert window.usage_points_left.value is None
    assert "no documented muse provider counter" in window.calibration.reasons[0]


def _seed_calibration(interval_points, *, window_extra="", harness="codex",
                      limit_id="codex", label="5h", minutes=300):
    write_config(
        '[[usage_account]]\n'
        f'id = "{harness}"\nname = "{harness.title()}"\nharness = "{harness}"\n'
        'home = "default"\n'
        f'plan = {{ tier = "Team", windows = [{{ id = "{limit_id}", name = "{label}", '
        f'minutes = {minutes}{window_extra} }}] }}\n')
    account = accounts.by_id(harness)
    conn = readings.open_store()
    try:
        epoch_id, mismatch = readings.sync_plan_epoch(
            conn, account, observed_at=100)
        assert epoch_id is not None and not mismatch
        for position in range(len(interval_points) + 1):
            conn.execute(
                "INSERT INTO readings (harness, limit_id, window_minutes, slot, "
                "used_percent, resets_at, observed_at, source, source_root, "
                "usage_account_id, plan_epoch_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (harness, limit_id, minutes, "primary", position * 3, 5_000,
                 100 + position * 100, "rollout", account.source_root, account.id,
                 epoch_id))
        conn.commit()
    finally:
        conn.close()
    conn = store.open_index()
    try:
        file_id = conn.execute(
            "INSERT INTO files (lane, harness, path, part, rank, kind, first_ts, size, "
            "read_at, source_root, usage_account_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (harness, harness, "calibration", "", 0, "rollout", 150, 1, 1_000,
             account.source_root, account.id)).lastrowid
        for position, amount in enumerate(interval_points):
            conn.execute(
                "INSERT INTO requests (file_id, key, seq, ts, input, cache_read, "
                "cache_write, output, sidechain, synthetic, won) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 1)",
                (file_id, position + 1, position + 1, 150 + position * 100,
                 11_800 * amount, 10_000 * amount, 800 * amount, 200 * amount))
        conn.commit()
    finally:
        conn.close()
    return 100 + len(interval_points) * 100 + 50


def _seed_vector_calibration(vectors, percent_deltas, *, reset_offsets=None,
                             plan_epoch_ids=None):
    write_config(
        '[[usage_account]]\n'
        'id = "codex"\nname = "Codex"\nharness = "codex"\nhome = "default"\n'
        'plan = { tier = "Team", windows = [{ id = "codex", name = "5h", '
        'minutes = 300 }] }\n')
    account = accounts.by_id("codex")
    conn = readings.open_store()
    try:
        epoch_id, mismatch = readings.sync_plan_epoch(conn, account, observed_at=100)
        assert epoch_id is not None and not mismatch
        percents = [0.0]
        for delta in percent_deltas:
            percents.append(percents[-1] + delta)
        offsets = reset_offsets or [0] * len(percents)
        epochs = plan_epoch_ids or [epoch_id] * len(percents)
        for position, percent in enumerate(percents):
            conn.execute(
                "INSERT INTO readings (harness, limit_id, window_minutes, slot, "
                "used_percent, resets_at, observed_at, source, source_root, "
                "usage_account_id, plan_epoch_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("codex", "codex", 300, "primary", percent,
                 5_000 + offsets[position], 100 + position * 100, "rollout",
                 account.source_root, account.id, epochs[position]))
        conn.commit()
    finally:
        conn.close()
    conn = store.open_index()
    try:
        file_id = conn.execute(
            "INSERT INTO files (lane, harness, path, part, rank, kind, first_ts, size, "
            "read_at, source_root, usage_account_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("codex", "codex", "vectors", "", 0, "rollout", 150, 1, 1_000,
             account.source_root, account.id)).lastrowid
        for position, vector_rows in enumerate(vectors):
            for row_position, vector in enumerate(vector_rows):
                fresh, cache_read, cache_write, output = vector
                inclusive = None if fresh is None else fresh + (cache_read or 0) + (
                    cache_write or 0)
                conn.execute(
                    "INSERT INTO requests (file_id, key, seq, ts, input, cache_read, "
                    "cache_write, output, sidechain, synthetic, won) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 1)",
                    (file_id, position * 10 + row_position + 1,
                     position * 10 + row_position + 1, 150 + position * 100,
                     inclusive, cache_read, cache_write, output))
        conn.commit()
    finally:
        conn.close()
    return 100 + len(percent_deltas) * 100 + 50


def test_public_usage_points_calibrates_five_same_epoch_climbs_from_whole_account_flow():
    now = _seed_calibration([1, 1, 1, 1, 1])
    result = points.usage_points(fresh=False, pull=False, now=now)
    account = result.accounts[0]
    window = account.windows[0]
    assert window.calibration.state == "ready"
    assert window.calibration.method == "single-rate"
    assert window.calibration.intervals == 5
    assert window.calibration.usage_points_per_percent.value == pytest.approx(1 / 3)
    assert window.capacity.value == pytest.approx(100 / 3)
    assert window.capacity_conservative.value == pytest.approx(25)
    assert window.capacity_optimistic.value == pytest.approx(50)
    assert window.usage_points_left.value == pytest.approx(85 / 3)
    assert window.usage_points_left_conservative.value == pytest.approx(21.25)
    assert window.usage_points_left_optimistic.value == pytest.approx(42.5)
    assert account.usage_points_left.value == pytest.approx(21.25)


def test_class_fit_publishes_scaled_per_class_rates():
    vectors = [
        [(1_000, 0, 0, 0)],
        [(0, 10_000, 0, 0)],
        [(0, 0, 800, 0)],
        [(0, 0, 0, 200)],
        [(1_000, 10_000, 800, 200)],
    ]
    now = _seed_vector_calibration(vectors, [3, 3, 3, 3, 12])
    calibration = points.usage_points(
        fresh=False, pull=False, now=now).accounts[0].windows[0].calibration
    assert calibration.method == "class-fit"
    assert {name: value.value for name, value in
            calibration.class_percent_per_token.items()} == pytest.approx({
                "fresh_input": 0.003,
                "cache_read": 0.0003,
                "cache_write": 0.00375,
                "output": 0.015,
            })
    assert calibration.class_tokens_per_percent["fresh_input"].value == pytest.approx(
        1 / 0.003)


def test_ill_conditioned_class_mix_falls_back_to_pooled_single_rate():
    vectors = [[(1_000 * amount, 10_000 * amount + noise, 800 * amount, 200 * amount)]
               for amount, noise in ((31, 0), (57, 1), (44, 0), (83, 1), (62, 0))]
    now = _seed_vector_calibration(vectors, [31, 57, 44, 83, 62])
    calibration = points.usage_points(
        fresh=False, pull=False, now=now).accounts[0].windows[0].calibration
    assert calibration.method == "single-rate"
    assert calibration.class_percent_per_token == {}
    assert calibration.usage_points_per_percent.value == pytest.approx(1)


def test_partial_interval_stays_evidence_but_does_not_enter_fit():
    full = [(1_000, 10_000, 800, 200)]
    mixed = [(1_000, 10_000, 800, 200), (1_000, 10_000, 800, None)]
    now = _seed_vector_calibration([mixed, full, full, full, full, full], [3] * 6)
    calibration = points.usage_points(
        fresh=False, pull=False, now=now).accounts[0].windows[0].calibration
    assert calibration.state == "ready"
    assert calibration.intervals == 5
    assert calibration.partial_intervals == 1


def test_climbs_keep_usage_page_behavior_and_planner_partitions_real_resets():
    jittered = [SimpleNamespace(used_percent=percent, resets_at=5_000 + percent % 2)
                for percent in range(16)]
    assert len(spend.climb_pairs(jittered)) == 5
    delayed = [SimpleNamespace(used_percent=percent, resets_at=5_000)
               for percent in (50, 47, 50, 47, 50, 47, 50)]
    assert spend.climb_pairs(delayed) == []

    rows = [
        {"used_percent": 0, "resets_at": 5_000, "plan_epoch_id": 1},
        {"used_percent": 3, "resets_at": 5_001, "plan_epoch_id": 1},
        {"used_percent": 6, "resets_at": 23_000, "plan_epoch_id": 1},
        {"used_percent": 9, "resets_at": 23_000, "plan_epoch_id": 2},
        {"used_percent": 12, "resets_at": 23_000, "plan_epoch_id": 2},
    ]
    assert points._calibration_pairs(rows, 300) == [(rows[0], rows[1]),
                                                     (rows[3], rows[4])]


def test_unindexed_climbs_widen_bounds_and_count_in_the_pooled_rate():
    now = _seed_vector_calibration(
        [[(1_000, 10_000, 800, 200)]] * 5 + [[], []], [3] * 7)
    calibration = points.usage_points(
        fresh=False, pull=False, now=now).accounts[0].windows[0].calibration
    assert calibration.intervals == 7
    assert calibration.partial_intervals == 0
    assert calibration.usage_points_per_percent.value == pytest.approx(5 / 21)
    # Seven climbs of 3 points, each read to 1: work elsewhere lowers the bound, and
    # doesn't make it zero.
    assert calibration.conservative.value == pytest.approx(5 / 28)
    assert calibration.optimistic.value > calibration.usage_points_per_percent.value


def test_a_climb_from_another_machine_leaves_the_account_points():
    now = _seed_vector_calibration(
        [[(1_000, 10_000, 800, 200)]] * 5 + [[]], [3] * 6)
    account = points.usage_points(fresh=False, pull=False, now=now).accounts[0]
    assert account.windows[0].capacity_conservative.value == pytest.approx(500 / 24)
    assert 0 < account.usage_points_left.value < account.windows[0].usage_points_left.value


def test_detected_plan_from_open_epoch_calibrates_without_configured_plan():
    account = accounts.by_id("codex")
    detected = accounts.Plan(
        tier="Pro", windows=(accounts.PlanWindow("codex", "5h", 300),),
        provider_plan_id="pro", source="detected", observed_at=100)
    conn = readings.open_store()
    try:
        epoch_id, mismatch = readings.sync_plan_epoch(
            conn, account, detected=detected, observed_at=100)
        assert epoch_id is not None and not mismatch
        for position in range(6):
            conn.execute(
                "INSERT INTO readings (harness, limit_id, window_minutes, slot, "
                "used_percent, resets_at, observed_at, source, source_root, "
                "usage_account_id, plan_epoch_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("codex", "codex", 300, "primary", position * 3, 5_000,
                 100 + position * 100, "rollout", account.source_root, account.id,
                 epoch_id))
        conn.commit()
    finally:
        conn.close()
    conn = store.open_index()
    try:
        file_id = conn.execute(
            "INSERT INTO files (lane, harness, path, part, rank, kind, first_ts, size, "
            "read_at, source_root, usage_account_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("codex", "codex", "detected", "", 0, "rollout", 150, 1, 1_000,
             account.source_root, account.id)).lastrowid
        for position in range(5):
            conn.execute(
                "INSERT INTO requests (file_id, key, seq, ts, input, cache_read, "
                "cache_write, output, sidechain, synthetic, won) "
                "VALUES (?, ?, ?, ?, 11800, 10000, 800, 200, 0, 0, 1)",
                (file_id, position + 1, position + 1, 150 + position * 100))
        conn.commit()
    finally:
        conn.close()
    result = points.usage_points(
        usage_account="codex", fresh=False, pull=False, now=650)
    assert result.accounts[0].plan["source"] == "detected"
    assert result.accounts[0].windows[0].calibration.state == "ready"


def test_stale_provider_percent_does_not_publish_point_headroom():
    now = _seed_calibration([1, 1, 1, 1, 1])
    result = points.usage_points(fresh=False, pull=False, now=now + 1_000)
    window = result.accounts[0].windows[0]
    assert window.calibration.state == "ready"
    assert window.used_percent is None
    assert window.usage_points_left.value is None


def test_public_usage_points_withholds_a_rate_after_three_disjoint_new_climbs():
    now = _seed_calibration([1, 1, 1, 1, 1, 10, 10, 10])
    result = points.usage_points(fresh=False, pull=False, now=now)
    window = result.accounts[0].windows[0]
    assert window.calibration.state == "changed"
    assert window.calibration.usage_points_per_percent.value is None
    assert window.usage_points_left.value is None


def _points_before_and_after_a_reading_with_no_length(harness, limit_id, extra_limit):
    now = _seed_calibration([1, 1, 1, 1, 1], harness=harness, limit_id=limit_id,
                            label="7d", minutes=10_080)
    before = points.usage_points(fresh=False, pull=False, now=now)
    assert before.accounts[0].usage_points_left.value is not None
    assert not any("no length" in note for note in before.notes)
    account = accounts.by_id(harness)
    conn = readings.open_store()
    try:
        conn.execute(
            "INSERT INTO readings (harness, limit_id, window_minutes, slot, "
            "used_percent, resets_at, observed_at, source, source_root, "
            "usage_account_id, plan_epoch_id) VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?)",
            (harness, extra_limit, "secondary", 95, now + 5_000, now, "rollout",
             account.source_root, account.id, before.accounts[0].plan_epoch_id))
        conn.commit()
    finally:
        conn.close()
    result = points.usage_points(fresh=False, pull=False, now=now)
    assert result.accounts[0].windows[0].usage_points_left.value is not None
    return before.accounts[0], result.accounts[0], result.notes


def test_a_read_window_with_no_length_makes_the_account_figure_unknown():
    _, after, notes = _points_before_and_after_a_reading_with_no_length(
        "muse", "allowance", "allowance")
    assert after.usage_points_left.value is None
    assert after.deciding_window is None
    assert any("Muse" in note and "no length" in note for note in notes)


def test_a_spend_limit_with_no_length_leaves_the_account_figure_as_it_was():
    before, after, notes = _points_before_and_after_a_reading_with_no_length(
        "claude", "plan", "spend_limit")
    assert after.usage_points_left == before.usage_points_left
    assert after.deciding_window == before.deciding_window
    assert not any("no length" in note for note in notes)


def test_scalar_uses_every_windows_conservative_left_even_when_output_is_filtered():
    write_config(
        '[[usage_account]]\n'
        'id = "codex"\nname = "Codex"\nharness = "codex"\nhome = "default"\n'
        'plan = { tier = "Team", windows = ['
        '{ id = "codex", name = "5h", minutes = 300 }, '
        '{ id = "codex", name = "7d", minutes = 10080 }] }\n')
    account = accounts.by_id("codex")
    conn = readings.open_store()
    try:
        epoch_id, mismatch = readings.sync_plan_epoch(conn, account, observed_at=100)
        assert epoch_id is not None and not mismatch
        for minutes, step, reset in ((300, 3, 5_000), (10_080, 6, 20_000)):
            for position in range(6):
                conn.execute(
                    "INSERT INTO readings (harness, limit_id, window_minutes, slot, "
                    "used_percent, resets_at, observed_at, source, source_root, "
                    "usage_account_id, plan_epoch_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    ("codex", "codex", minutes, "primary", position * step, reset,
                     100 + position * 100, "rollout", account.source_root, account.id,
                     epoch_id))
        conn.commit()
    finally:
        conn.close()
    conn = store.open_index()
    try:
        file_id = conn.execute(
            "INSERT INTO files (lane, harness, path, part, rank, kind, first_ts, size, "
            "read_at, source_root, usage_account_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("codex", "codex", "two-windows", "", 0, "rollout", 150, 1, 1_000,
             account.source_root, account.id)).lastrowid
        for position in range(5):
            conn.execute(
                "INSERT INTO requests (file_id, key, seq, ts, input, cache_read, "
                "cache_write, output, sidechain, synthetic, won) "
                "VALUES (?, ?, ?, ?, 11800, 10000, 800, 200, 0, 0, 1)",
                (file_id, position + 1, position + 1, 150 + position * 100))
        conn.commit()
    finally:
        conn.close()
    result = points.usage_points(
        window="5h", fresh=False, pull=False, now=650)
    account_points = result.accounts[0]
    assert [window.name for window in account_points.windows] == ["5h"]
    assert account_points.deciding_window == "7d"
    assert account_points.usage_points_left.value == pytest.approx(10)


def test_no_index_leaves_burn_and_allowance_use_unknown():
    write_config(
        '[[usage_account]]\n'
        'id = "muse"\nname = "Muse"\nharness = "muse"\nhome = "default"\n'
        'plan = { tier = "Team", windows = [{ id = "plan", name = "7d", '
        'minutes = 10080, allowance = 900, unit = "usage_point", period = "7d", '
        'reset_anchor = 1000 }] }\n')
    window = points.usage_points(
        usage_account="muse", fresh=False, pull=False, now=700_100
    ).accounts[0].windows[0]
    assert window.capacity.value == 900
    assert window.burn_per_hour.value is None
    assert window.usage_points_left.value is None
    assert window.fill_reason == "usage points left are unknown"


def test_allowance_period_must_match_and_future_anchor_rolls_back():
    write_config(
        '[[usage_account]]\n'
        'id = "muse"\nname = "Muse"\nharness = "muse"\nhome = "default"\n'
        'plan = { tier = "Team", windows = [{ id = "plan", name = "7d", '
        'minutes = 10080, allowance = 900, unit = "usage_point", period = "30d", '
        'reset_anchor = 900000 }] }\n')
    with pytest.raises(ConfigError, match="does not match"):
        accounts.by_id("muse")

    write_config(
        '[[usage_account]]\n'
        'id = "muse"\nname = "Muse"\nharness = "muse"\nhome = "default"\n'
        'plan = { tier = "Team", windows = [{ id = "plan", name = "7d", '
        'minutes = 10080, allowance = 900, unit = "usage_point", period = "7d", '
        'reset_anchor = 900000 }] }\n')
    account = accounts.by_id("muse")
    conn = store.open_index()
    try:
        file_id = conn.execute(
            "INSERT INTO files (lane, harness, path, part, rank, kind, first_ts, size, "
            "read_at, source_root, usage_account_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("muse", "muse", "allowance", "", 0, "session", 700_000, 1,
             700_100, account.source_root, account.id)).lastrowid
        conn.execute(
            "INSERT INTO requests (file_id, key, seq, ts, input, cache_read, cache_write, "
            "output, sidechain, synthetic, won) VALUES (?, 1, 1, 700000, 11800, 10000, "
            "800, 200, 0, 0, 1)", (file_id,))
        conn.commit()
    finally:
        conn.close()
    window = points.usage_points(
        usage_account="muse", fresh=False, pull=False, now=700_100
    ).accounts[0].windows[0]
    assert window.usage_points_left.value == 899
    assert window.resets_at == 900_000


def test_provider_allowance_does_not_hide_percent_calibration_state():
    now = _seed_calibration(
        [1, 1], window_extra=', allowance = 900, unit = "credit", period = "5h"')
    window = points.usage_points(
        fresh=False, pull=False, now=now).accounts[0].windows[0]
    assert window.calibration.state == "collecting"


def test_fill_pace_age_bounds_and_reasons_are_in_json_and_real_text():
    now = _seed_calibration([1, 1, 1, 1, 1])
    result = points.usage_points(fresh=False, pull=False, now=now)
    window = result.accounts[0].windows[0]
    assert window.reading_age_s == 50
    assert window.provider_percent_per_hour.value is not None
    assert window.fills_at.value == 5_000
    assert window.fills_at.provenance_labels == ("estimate", "local-only")
    assert window.fills_at.uncertainty == ("model-blind",)
    assert window.fill_reason == "resets first"
    payload = window.as_dict()
    assert payload["capacity_conservative"]["value"] == 25
    assert payload["usage_points_left_optimistic"]["value"] == 42.5
    assert payload["fills_at"]["value"] == 5_000
    text = "\n".join(cli.point_lines(result))
    assert "capacity typical" in text
    assert "conservative 25.00 usage points" in text
    assert "provider pace" in text and "age <1m" in text
    assert "reset " in text and "fills " in text and "resets first" in text
    capacity, _, rest = text.partition("  burn ")
    assert capacity.count("[estimate, local-only, model-blind]") == 6
    burn, _, fills = rest.partition("  fills ")
    assert "[local-only]/h" in burn and "model-blind" not in burn
    assert "[estimate, local-only, model-blind]" in fills


def test_climbs_from_another_machine_alone_give_no_rate():
    now = _seed_vector_calibration([[]] * 6, [3] * 6)
    account = points.usage_points(fresh=False, pull=False, now=now).accounts[0]
    window = account.windows[0]
    assert (window.calibration.state, window.calibration.intervals) == ("collecting", 6)
    assert window.calibration.reasons == ("no climb holds a request this index has read",)
    assert window.capacity.value is window.capacity_conservative.value is None
    assert window.capacity_optimistic.value is None
    assert window.usage_points_left.value is account.usage_points_left.value is None


def test_the_text_table_names_the_absent_classes():
    value = points.ProvenancedNumber(
        value=2, provenance_labels=("estimate", "local-only"),
        uncertainty=("model-blind",), absent_classes=("cache_write", "cache_read"))
    assert cli._point_cell(value) == (
        "2.00 usage points [estimate, local-only, model-blind, "
        "absent cache_read and cache_write]")


def test_points_since_uses_the_historical_local_offset():
    times.use_run_zone("America/Chicago")
    try:
        expected = datetime(2026, 10, 20, tzinfo=ZoneInfo("America/Chicago")).timestamp()
        assert cli._point_since("2026-10-20") == expected
    finally:
        times.use_run_zone(None)


def test_recent_jobs_are_summed_by_rows_and_profiled_as_local_only():
    conn = readings.open_store()
    try:
        conn.execute(
            "INSERT INTO usage_jobs (run_id, kind, usage_account_id, harness, "
            "source_root_key, started_at, ended_at, work, model, session_state, "
            "telemetry_state) "
            "VALUES ('one', 'run', 'claude', 'claude', 'root', 1, 2, 'check', 'opus', "
            "'matched', 'complete')")
        conn.execute(
            "INSERT INTO usage_jobs (run_id, kind, usage_account_id, harness, "
            "source_root_key, started_at, ended_at, work, model, session_state, "
            "telemetry_state) VALUES ('empty', 'run', 'claude', 'claude', 'root', "
            "1, 2, 'check', 'sonnet', 'matched', 'empty')")
        for key in ("a", "b"):
            conn.execute(
                "INSERT INTO usage_job_tokens (run_id, source_request_key, "
                "source_generation, requested_at, model, service_tier, speed, "
                "inclusive_input, fresh_input, cache_read, cache_write, output, "
                "completeness, provenance) VALUES ('one', ?, 'g', 1.5, 'opus', "
                "'priority', 'fast', 11800, 1000, 10000, 800, 200, 'complete', '{}')",
                (key,))
        conn.commit()
    finally:
        conn.close()
    result = points.usage_point_jobs(since=0)
    assert len(result.profiles) == 1
    profile = result.profiles[0]
    assert profile.work == "check" and profile.jobs == 1
    assert profile.typical.value == profile.low.value == profile.high.value == 2
    assert profile.typical.provenance_labels == ("local-only",)
    assert len(result.observations) == 2
    one = next(item for item in result.observations if item["run_id"] == "one")
    assert one["model"] == "opus"
    assert one["source_observations"][0]["model"] == "opus"
    assert one["source_observations"][0]["service_tier"] == "priority"
    assert one["bundle_fingerprint"] == points.BUNDLE_FINGERPRINT


def test_interface_14_exports_the_bundle_and_planner_names():
    assert 14 in module.INTERFACES
    found = modules.load("usage", interface=14)
    assert found.ok, found.state
    assert found.api.BUNDLE_FINGERPRINT == points.BUNDLE_FINGERPRINT
    assert found.api.usage_points is points.usage_points
    assert found.api.job_usage_points is points.job_usage_points
    assert {"NormalizedTokenVector", "ProvenancedNumber", "UsagePoints",
            "usage_point_jobs"} <= set(api.__all__)


def test_points_cli_text_and_json(monkeypatch, capsys):
    value = points.JobUsagePoints(points=points.ProvenancedNumber(
        value=1, provenance_labels=("measured",)))
    jobs = points.UsagePointJobs(
        since=0,
        profiles=(points.UsagePointProfile(
            work="check", typical=value.points, low=value.points, high=value.points,
            jobs=2),),
    )
    monkeypatch.setattr(points, "usage_point_jobs", lambda **_kwargs: jobs)
    assert cli.main(["points", "jobs", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["profiles"][0]["typical"]["value"] == 1
    assert cli.main(["points", "jobs"]) == 0
    assert "check: typical 1.00 usage points [measured], 2 jobs" in capsys.readouterr().out
