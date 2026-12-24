"""Days a page words against today, all taken from one anchor.

A page groups and words dates by the local day it is when it draws them, while a test
seeds its data and writes the words it expects from its own reading of the clock. When
two of those readings fall on either side of midnight (a module constant taken at import
and a fixture's data seeded later, say), they disagree by a day. `Days` reads the clock
once, the first time it is asked, and gives every date from that anchor, so a module's
data and its expected words agree on which day is "two days ago" whenever each is made.

"Today" is the day in the test's time setting: the zone `zone` names, else the core's
`time.zone` when the test set one (`moxi_dev.testing.time_settings`), read with the
anchor, so the kit, a page server and a page that show times by that setting agree on it
at any hour, on a machine in any zone. With neither, it is the machine's local day, and
every date and time it gives is local and without a zone, as `datetime.now()` gives one;
in a named zone they carry it.

When that first reading falls within `margin_s` seconds before midnight, it waits
midnight out first, so a module that takes less time than that sees the same today as
its page from start to end. The margin a test names none for fits the bound of the test
it is read in (pytest-timeout's, which the kit's plugin notes with `note_bound`): the
wait, `PAST_MIDNIGHT_S` and `TEST_ROOM_S` for the test's own steps all fall within it,
up to `MARGIN_S` (`margin_for`). A 60 s test then waits at most half a minute, and one
of four minutes, whose module reads one anchor for all its tests, keeps the full
`MARGIN_S`.

    DAYS = Days()

    def seed(root):
        write(root, at=DAYS.noon(2).timestamp())

    def test_the_day_is_a_group(page):
        expect(page.locator(f'section[data-group="{DAYS.key(2)}"]')).to_have_count(1)

The `ui_days` fixture gives each test module one.

A test whose own steps must fall on one date, whatever the anchor, calls
`wait_out_midnight()` before them: two walks it compares, say, that each read the page
server's date.
"""

from __future__ import annotations

import threading
import time as clock_time
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, tzinfo

#: Seconds before local midnight within which the anchor waits for the next day, at most.
MARGIN_S = 120.0
#: Seconds the anchor waits past midnight, so the new day has surely begun.
PAST_MIDNIGHT_S = 1.0
#: Seconds of a test's bound kept for its own steps after a wait out of midnight.
TEST_ROOM_S = 30.0

#: The bound in seconds of the test running now, None when it has none (`note_bound`).
_bound_s: float | None = None


def note_bound(bound_s: float | None) -> float | None:
    """Note the bound in seconds of the test that runs now (None for none), and give the
    one noted before. The kit's plugin notes pytest-timeout's bound when it sets the
    test's timer, before the test's fixtures, and None when the test ends."""
    global _bound_s
    before, _bound_s = _bound_s, bound_s
    return before


def margin_for(bound_s: float | None) -> float:
    """The margin a wait takes in a test of `bound_s` seconds: what the bound leaves after
    `PAST_MIDNIGHT_S` and `TEST_ROOM_S`, at most `MARGIN_S`, and `MARGIN_S` with no bound."""
    if bound_s is None:
        return MARGIN_S
    return max(0.0, min(MARGIN_S, bound_s - PAST_MIDNIGHT_S - TEST_ROOM_S))


def setting_zone() -> tzinfo | None:
    """The zone the test's core `time.zone` names, or None when it names none (the
    machine's, `machine`) and no `TZ` run zone is set."""
    from zoneinfo import ZoneInfo

    from moxi import times

    shown = times.read()
    if shown.zone_source in (times.SETTING, times.RUN):
        return ZoneInfo(shown.zone_name)
    return None


def wait_out_midnight(margin_s: float | None = None, *,
                      clock: Callable[[], float] = clock_time.time,
                      sleep: Callable[[float], None] = clock_time.sleep,
                      zone: tzinfo | None = None) -> float:
    """Wait past the next midnight in `zone` (the machine's local one when None) when it
    is at most `margin_s` seconds away, and give the clock's reading after: steps that
    take less than `margin_s` then fall on one date. None takes `margin_for` the running
    test's bound."""
    if margin_s is None:
        margin_s = margin_for(_bound_s)
    at = clock()
    today = datetime.fromtimestamp(at, zone).date()
    midnight = datetime.combine(today + timedelta(days=1), time(), tzinfo=zone).timestamp()
    if midnight - at <= margin_s:
        sleep(midnight - at + PAST_MIDNIGHT_S)
        at = clock()
    return at


class Days:
    """Dates `days_ago` days before one anchored today (see the module doc). `zone` is an
    IANA name to anchor in; None reads the test's time setting with the anchor. A
    `margin_s` of None takes `margin_for` the bound of the test each wait runs in. `clock`
    and `sleep` stand in for `time.time` and `time.sleep`."""

    def __init__(self, *, zone: str | None = None, margin_s: float | None = None,
                 clock: Callable[[], float] = clock_time.time,
                 sleep: Callable[[float], None] = clock_time.sleep):
        self.margin_s = margin_s
        self._zone_name = zone
        self._zone: tzinfo | None = None
        self._clock = clock
        self._sleep = sleep
        self._now: datetime | None = None
        self._lock = threading.Lock()

    @property
    def now(self) -> datetime:
        """The anchor in its zone (local and without one when the test names none): the
        clock at the first read, after waiting out a midnight less than `margin_s`
        seconds away."""
        with self._lock:
            if self._now is None:
                self._now = self._take()
            return self._now

    @property
    def zone(self) -> tzinfo | None:
        """The anchor's zone, None for the machine's local one."""
        return self.now.tzinfo

    def _take(self) -> datetime:
        if self._zone_name is not None:
            from zoneinfo import ZoneInfo

            self._zone = ZoneInfo(self._zone_name)
        else:
            self._zone = setting_zone()
        return datetime.fromtimestamp(self.wait_out_midnight(), self._zone)

    def wait_out_midnight(self) -> float:
        """`wait_out_midnight` with this one's margin, clock and zone; the anchor stays."""
        if self._now is None and self._zone is None and self._zone_name is not None:
            from zoneinfo import ZoneInfo

            self._zone = ZoneInfo(self._zone_name)
        return wait_out_midnight(self.margin_s, clock=self._clock, sleep=self._sleep,
                                 zone=self._zone)

    def today(self) -> date:
        """The anchored local date."""
        return self.now.date()

    def day(self, days_ago: int) -> date:
        """The local date `days_ago` days before the anchored one."""
        return self.today() - timedelta(days=days_ago)

    def noon(self, days_ago: int) -> datetime:
        """Noon of `day(days_ago)` in the anchor's zone: local and without a zone, as
        `datetime.now()` gives one, when the test names none."""
        return datetime.combine(self.day(days_ago), time(12), tzinfo=self.now.tzinfo)

    def key(self, days_ago: int) -> str:
        """`day(days_ago)` as `YYYY-MM-DD`."""
        return self.day(days_ago).isoformat()
