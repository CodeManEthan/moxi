"""The time settings a page's browser tests run under, set opposite to the browser's own.

A page shows a time in the zone and clock its shell's root carries (`data-time-zone` and
`data-clock`), which the core's `time.zone` and `time.clock` give. A page that formats a
time itself instead, by a `Date` method or by arithmetic on seconds, shows the browser's
zone and the browser locale's clock. So each test that uses the `ui_times` fixture runs
twice, once in each of `ARRANGEMENTS`: the shell's root in `Asia/Kolkata`, and the
browser's own zone `America/St_Johns`, nine hours away; once with the root at `12-hour`
and the browser's locale `en-GB` (a 24-hour one), once with the root at `24-hour` and the
locale `en-US` (a 12-hour one). A time the page formats itself then reads in the wrong
clock in one of the two runs, which `check` refuses, and in the browser's zone in both,
which a test's exact text refuses.

    def test_the_row_shows_when_it_ended(ui_shell, ui_contexts, ui_times):
        page = ui_times.context(ui_shell).pages[0]
        page.goto("/m/ui/")
        row = page.locator("moxi-ui-page")
        expect(row.get_by_test_id("ended")).to_have_text(
            "2026-11-08 7:33 PM" if ui_times.clock == "12-hour" else "2026-11-08 19:33")
        ui_times.check(row)

Dates a test seeds and the words it expects come from `Days(zone=ui_times.zone)`, which
cuts today in the shell's zone (`moxi_ui.testing.days`).
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable
from typing import Any

#: The zone every arrangement sets on the shell's root.
ZONE = "Asia/Kolkata"
#: The browser's own zone in every arrangement: UTC-3:30, nine hours from `ZONE`.
BROWSER_ZONE = "America/St_Johns"
#: Each arrangement by its name: the root's clock and the browser's locale, whose own
#: clock is the other one.
ARRANGEMENTS = {"12-hour": "en-GB", "24-hour": "en-US"}

# The same shapes ui's `noRawTimes` (`times.ts`) and moxi-dev's `assert_no_raw_times`
# refuse; this plugin is installed without moxi-dev.
_ISO_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
_UTC_TIME = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z\b|\s?UTC\b)")
_CLOCK_TIME = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})(?::\d{2})?(?![\d:])(\s*[AaPp][Mm]\b)?")

#: The text of a node and everything under it, through open shadow roots, one line per
#: text node, leaving out style sheets and scripts. Given no node, the document's.
_TEXT = """(node) => {
  const lines = [];
  const walk = (at) => {
    if (at.nodeType === Node.TEXT_NODE) {
      if (at.textContent.trim()) lines.push(at.textContent);
      return;
    }
    if (at.nodeName === "STYLE" || at.nodeName === "SCRIPT") return;
    if (at.shadowRoot) walk(at.shadowRoot);
    for (const child of at.childNodes) walk(child);
  };
  walk(node ?? document.documentElement);
  return lines.join("\\n");
}"""


def no_raw_times(text: str, clock: str) -> None:
    """Raise `AssertionError` for a time in `text` the formatter didn't write under
    `clock`: an ISO stamp, a time with `Z` or ` UTC`, under `12-hour` a 24-hour time (an
    hour from 13 or with a leading zero, no AM or PM after it), under `24-hour` any AM or
    PM."""
    found = _ISO_STAMP.search(text) or _UTC_TIME.search(text)
    if found is not None:
        raise AssertionError(f"a raw time {found.group(0)!r} in {text!r}")
    for found in _CLOCK_TIME.finditer(text):
        hour, half = found.group(1), found.group(3)
        if clock == "24-hour" and half:
            raise AssertionError(f"a 12-hour time {found.group(0)!r} under 24-hour in "
                                 f"{text!r}")
        if clock == "12-hour" and not half and (int(hour) >= 13 or hour.startswith("0")):
            raise AssertionError(f"a 24-hour time {found.group(0)!r} under 12-hour in "
                                 f"{text!r}")


class TimeArrangement:
    """One arrangement: the shell's root at `zone` and `clock`, the browser's own zone
    `timezone_id` and its locale `locale` (see the module doc). `open_context` opens a
    browser context as `ui_contexts` does."""

    def __init__(self, clock: str, open_context: Callable[..., Any] | None = None):
        if clock not in ARRANGEMENTS:
            raise ValueError(f"no arrangement for the clock {clock!r}: "
                             f"{', '.join(ARRANGEMENTS)}")
        self.zone = ZONE
        self.clock = clock
        self.timezone_id = BROWSER_ZONE
        self.locale = ARRANGEMENTS[clock]
        self._open_context = open_context

    def __repr__(self) -> str:
        return (f"TimeArrangement(root {self.zone} {self.clock}, browser {self.timezone_id} "
                f"{self.locale})")

    @property
    def context_args(self) -> dict[str, str]:
        """The browser context's options for the browser's own zone and locale."""
        return {"timezone_id": self.timezone_id, "locale": self.locale}

    def apply(self, shell: Any) -> None:
        """Set `shell`'s core `time.zone` and `time.clock` to this arrangement's, through
        `moxi config set` in its environment, unless they are set so already. The shell
        writes them on the root of each document it serves from then on."""
        path = shell.config_file("moxi")
        held = tomllib.loads(path.read_text()).get("time", {}) if path.exists() else {}
        for key, value in (("zone", self.zone), ("clock", self.clock)):
            if held.get(key) == value:
                continue
            done = shell.moxi("config", "set", "moxi", f"time.{key}", value)
            if done.returncode != 0:
                raise AssertionError(f"moxi config set moxi time.{key} {value} failed:\n"
                                     f"{done.stdout}{done.stderr}")

    def context(self, shell: Any = None, **context_args: Any) -> Any:
        """`apply` this arrangement to `shell` (`ui_shell` when None), then a fresh
        context on it from `ui_contexts`, in the browser's zone and locale; other
        options as `ui_contexts` takes them."""
        if self._open_context is None:
            raise RuntimeError("this arrangement opens no context: it was made without "
                               "the ui_times fixture")
        return self._open_context(shell, self, **context_args)

    def text(self, target: Any) -> str:
        """The text of `target`, a Playwright page or locator, through open shadow
        roots."""
        return target.evaluate(_TEXT)

    def check(self, target: Any) -> None:
        """Raise `AssertionError` for a time in the text of `target` (a page or a locator,
        through open shadow roots) that the formatter didn't write under this clock
        (`no_raw_times`). A test calls it after each drawing it makes."""
        no_raw_times(self.text(target), self.clock)
