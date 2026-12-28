"""Exercise the memory warning from readings alone."""

from dataclasses import replace

import pytest

from moxi_launcher.memory_rules import Reading, evaluate


def readings(total, points, *, critical=lambda at: False, sessions=lambda at: None):
    """Interpolate the given figures in five-second steps and mark each minute's pass."""
    rows = []
    for (start, before), (end, after) in zip(points, points[1:]):
        for at in range((start + 4) // 5 * 5, end, 5):
            available = before + (after - before) * (at - start) / (end - start)
            rows.append(Reading(at=at, total_mib=total * 1024, available_mib=available * 1024,
                                critical=critical(at), sessions=sessions(at)))
    previous = None
    sampled = []
    for row in rows:
        starts = row.at % 60 == 0
        if starts:
            previous = row
        if starts or (previous is not None
                      and (previous.available_mib < previous.total_mib / 4 or previous.critical)):
            sampled.append(replace(row, starts_pass=starts, ends_pass=False))
    return [
        replace(row, ends_pass=i + 1 == len(sampled) or sampled[i + 1].starts_pass)
        for i, row in enumerate(sampled)
    ]


def kinds(rows):
    return [event.kind for event in evaluate(rows)[1]]


@pytest.mark.parametrize(("total", "before", "after"), [(8, 2.6, 1.4), (31, 12, 7), (31, 9, 6)])
def test_compiles_and_test_runs_do_not_warn(total, before, after):
    points = [(0, before)]
    for start in (120, 480, 840, 1200):
        points.extend([(start, before), (start + 60, after),
                       (start + 180, after), (start + 210, before)])
    assert kinds(readings(total, points)) == []


def test_small_session_stays_flat_after_a_test():
    rows = readings(8, [(0, 4), (600, 4), (660, 3.2), (3000, 3.2)],
                    sessions=lambda at: {"agent": 1024 * (.8 + .8 * min(1, max(0, at - 600) / 60))})
    assert kinds(rows) == []


@pytest.mark.parametrize(("available", "want"), [(6, []), (2.5, ["warning"])])
def test_steady_memory(available, want):
    assert kinds(readings(31, [(0, available), (7200, available)])) == want


def test_leak_with_a_dip_warns_then_gets_worse():
    points = [(at, 20 - at / 60 + (1.5 if 700 < at < 760 else 0))
              for at in range(0, 1201, 5)]
    rows = readings(31, points, sessions=lambda at: {
        "leaking": 1024 * (1 + at / 60 - (1.5 if 700 < at < 760 else 0))
    })
    warning, worse = evaluate(rows)[1]
    assert warning.kind == "warning"
    assert warning.signs.growing == ("leaking",)
    assert not warning.signs.low
    assert worse.kind == "worse"
    assert worse.at - warning.at >= 120
    assert worse.signs.low


def test_fall_warns_on_large_machine():
    assert kinds(readings(128, [(0, 60), (600, 60), (660, 20), (720, 20),
                                (740, 60), (2000, 60)])) == ["warning", "over"]


def test_critical_word_holds_the_shortage_open_with_memory_available():
    rows = readings(16, [(0, 7), (2400, 7)], critical=lambda at: 300 <= at < 1800)
    warning, over = evaluate(rows)[1]
    assert (warning.kind, warning.at) == ("warning", 300)
    assert (over.kind, over.at) == ("over", 2040)
    assert over.last_sign_at == 1795


def test_sleep_forgets_the_old_readings():
    rows = readings(31, [(0, 20), (600, 20)]) + readings(31, [(7800, 6), (9000, 6)])
    assert kinds(rows) == []


def december():
    # Interpolate the five reported readings at 0, 25, 70, 92 and 142 seconds by hand.
    # Keep 9 GiB available after the last of them to exercise recovery.
    return readings(31, [(0, 2), (25, 2.6), (70, 4.5), (92, 3.5), (142, 9), (600, 9)])


def test_december_shortage():
    warning, over = evaluate(december())[1]
    assert (warning.kind, warning.at, warning.signs.growing) == ("warning", 0, ())
    assert (over.kind, over.at) == ("over", 360)


def november():
    # Assume 25 GiB available at the start and an even loss of 24 GiB over 56 seconds.
    # Put the start 10 seconds after a calm pass, so the next pass catches the storm.
    return readings(31, [(0, 25), (10, 25), (66, 1)],
                    sessions=lambda at: {"lead": max(0, at - 10) * 24 / 56 * 1024})


def test_november_crash_warns_without_ten_minutes_of_history():
    warning, = evaluate(november())[1]
    assert (warning.kind, warning.at) == ("warning", 60)
    assert warning.signs.falling


def row(at, available, **fields):
    return Reading(at=at, total_mib=100, available_mib=available, **fields)


def test_every_reading_in_a_recovery_pass_must_clear():
    rows = [row(0, 9), row(60, 20), row(120, 20), row(180, 20), row(240, 20),
            row(300, 16, ends_pass=False),
            row(355, 15, starts_pass=False)]
    assert kinds(rows) == ["warning"]
    assert kinds(rows + [row(at, 16) for at in range(360, 601, 60)]) == ["warning", "over"]


def test_gap_interrupts_recovery_and_new_shortage_can_begin_at_once():
    rows = [row(0, 9), row(60, 20), row(120, 20), row(180, 20), row(240, 20)]
    rows += [row(at, 20) for at in range(7200, 7441, 60)] + [row(7500, 9)]
    assert [(event.kind, event.at) for event in evaluate(rows)[1]] == [
        ("warning", 0), ("over", 7440), ("warning", 7500),
    ]


def test_both_fall_rates_use_elapsed_time():
    assert kinds([row(0, 44), row(65, 42), row(100, 20)]) == []
    assert kinds([row(0, 54), row(65, 32), row(100, 20)]) == ["warning"]


def test_low_percent_and_half_low_have_strict_boundaries():
    rows = [row(0, 14), row(60, 7), row(120, 6), row(180, 5)]
    _, events = evaluate(rows, low_percent=14)
    assert [(event.kind, event.at) for event in events] == [("warning", 60), ("worse", 180)]


def test_incremental_and_batch_readings_agree():
    rows = december()
    first_state, first_events = evaluate(rows[:14])
    state, later_events = evaluate(rows[14:], state=first_state)
    assert (state, first_events + later_events) == evaluate(rows)
