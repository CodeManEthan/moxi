"""A limit rule's usage-point floor, as the launcher passes it to usage and shows the
answer: the work label goes with a floor only, the deciding window is kept, and an
unlisted account is told that the floor doesn't apply there."""

from __future__ import annotations

from moxi_launcher import room, rotation


class Usage:
    """usage's room call, recording what it was given."""

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def room(self, harness, rule, **given):
        self.calls.append((harness, rule, given))
        return self.answer


FLOOR_WINDOW = {"window": "5h", "state": "short", "floor": 5.0,
                "usage_points_left": {"value": 8.0}, "predicted": {"value": 4.5},
                "after": {"value": 3.5}}


def test_a_floor_is_a_rule_and_passes_the_work_label():
    usage = Usage({"has_room": False, "wrap": False, "reason": "usage-points",
                   "why": "codex 5h has 8.0 usage points left", "window": "5h",
                   "floor_window": FLOOR_WINDOW})
    limit = {"min_usage_points_left": 5}
    assert room.has_rule(limit) and room.has_floor(limit)
    answer = room.ask("codex", limit, usage_account="work", work="build", api=usage)
    assert usage.calls == [("codex", limit, {"usage_account": "work", "work": "build"})]
    assert not answer.has_room and answer.reason == "usage-points"
    assert answer.as_json()["floor_window"] == FLOOR_WINDOW


def test_a_rule_without_a_floor_asks_as_before_and_shows_no_floor_window():
    usage = Usage({"has_room": True, "wrap": False, "reason": "under", "why": "room"})
    limit = {"marks": [{"window": "5h", "percent": 90}]}
    answer = room.ask("codex", limit, work="build", api=usage)
    assert usage.calls == [("codex", limit, {})]
    assert "floor_window" not in answer.as_json()
    assert not room.has_floor(limit)


def test_the_floor_keys_are_limit_keys_and_take_a_bare_word():
    assert "min_usage_points_left" in rotation.LIMIT_KEYS
    assert "when_usage_points_unknown" in rotation.LIMIT_KEYS
    assert list(rotation.LIMIT_KEYS) == sorted(rotation.LIMIT_KEYS)
    assert rotation.parse_value("limit.when_usage_points_unknown", "go") == "go"
    assert rotation.parse_value("limit.min_usage_points_left", "5") == 5


def test_a_floor_alone_on_an_unlisted_account_has_room_and_says_why_it_does_not_apply():
    answer = room.no_readings("claude", {"min_usage_points_left": 5}, account="unlisted")
    assert (answer.has_room, answer.wrap, answer.reason) == (True, False, "no-rate")
    assert answer.why == (
        "The usage-point floor doesn't apply: claude account unlisted has no readings, so "
        "no rate was ever known.")
    plain = room.no_readings("claude", {}, account="unlisted")
    assert (plain.has_room, plain.wrap, plain.reason) == (True, False, "no-rule")
    assert plain.why == "claude account unlisted has no marks to hold it"


def test_marks_beside_a_floor_still_hold_an_unlisted_account():
    marks = {"marks": [{"window": "5h", "percent": 90}]}
    alone = room.no_readings("claude", marks, account="unlisted")
    beside = room.no_readings("claude", {**marks, "min_usage_points_left": 5},
                              account="unlisted")
    assert beside == alone and not beside.has_room
