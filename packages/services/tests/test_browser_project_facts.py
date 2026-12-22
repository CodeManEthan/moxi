"""services' `project-facts` in a browser, placed alone in a real shell whose services page
server acts on a fake supervisor (`browser_kit`): given projects and an opened one, it
reports each project's failed services and warnings and the opened one's `Services` row,
from services' own verdicts; past the subscription's first value it follows the `rows`
topic without reading the route again; a store services can't read reports null and the
next good one puts the facts back; and once removed it reports nothing more.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from browser_kit import MARKS, fake_site, forget, python, seed, shown_clock, written

pytestmark = MARKS

#: How long a test waits for the component to report, in seconds: the ui kit's bound.
WAIT_S = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_S
no_raw_times = pytest.importorskip("moxi_ui.testing.times", reason="ui is not installed").no_raw_times
#: How long past the rows poller's period a test waits to see that nothing came.
QUIET_S = 7.0
#: When `preview` was stopped by hand: now, so the stop is after the last boot and holds.
STOPPED = datetime.now(timezone.utc).replace(microsecond=0)

#: The fake supervisor's units, by row name. `api`, which a test adds, has none: missing.
UNITS = {"written": {
    "web": {"kind": "daemon", "enabled": True, "active": True},
    "docs": {"kind": "daemon", "enabled": True, "active": False},
    "preview": {"kind": "daemon", "enabled": True, "active": False},
    "spare": {"kind": "daemon", "enabled": False, "active": False},
    "site": {"kind": "daemon", "enabled": True, "active": True},
    "loose": {"kind": "daemon", "enabled": True, "active": False},
    "other": {"kind": "daemon", "enabled": True, "active": False},
}}
GIVEN = [{"key": "atlas-api", "root": "/home/me/code/atlas-api", "lead": None, "associated": []},
         {"key": "kestrel-web", "root": "/home/me/code/kestrel-web", "lead": "kim",
          "associated": []}]
SECTION_LINK = {"text": "Services", "module": "services", "route": "project/atlas-api"}
DOCS = {"text": "docs down", "heavy": True, "rank": 30}
#: The browser's own words for STOPPED's time of day, as the component's clock gives them.

# Places services' component in a hidden host on the shell's document, through the client
# as the Projects page places it, and keeps every report it sends in `window.__reports`.
_PLACE = """async ([projects, open]) => {
  const client = await import("/m/ui/client.js");
  window.__reports = [];
  const host = document.createElement("div");
  host.hidden = true;
  document.body.append(host);
  host.addEventListener("moxi-project-facts", (event) => window.__reports.push(event.detail));
  const attrs = {projects: JSON.stringify(projects)};
  if (open !== null) attrs.open = open;
  const element = await client.place(host, "services", "project-facts", attrs);
  window.__facts = element;
  return element === null ? null : element.localName;
}"""

_SET = """([name, value]) => value === null ? window.__facts.removeAttribute(name)
                                    : window.__facts.setAttribute(name, value)"""


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    """services' page server acts on the fake supervisor holding `UNITS`."""
    return {"site": [str(fake_site(tmp_path_factory.mktemp("services-units"), UNITS))]}


@pytest.fixture(scope="module")
def seeded(ui_shell) -> None:
    """In atlas-api: `web` running (ok), `docs` on and not running (fail), `preview`
    stopped by hand (warn, stopped) and `spare` off. In kestrel-web: `site` running.
    `loose` names no project and `other` a project the page doesn't give; both fail."""
    seed(ui_shell,
         written("web", project="atlas-api"),
         written("docs", project="atlas-api"),
         written("preview", project="atlas-api",
                 after={"stopped": f"{STOPPED:%Y-%m-%dT%H:%M:%SZ}"}),
         written("spare", project="atlas-api", enabled=False),
         written("site", project="kestrel-web"),
         written("loose"),
         written("other", project="gone"))


#: The rows the test adds, deleted after each arrangement so the next starts from `seeded`.
ADDED = ("api", "late")


@pytest.fixture
def added(seeded, ui_shell):
    """`seeded`, and after the test no row of `ADDED`: the shell lasts the module, and
    the test runs in each time arrangement."""
    yield
    forget(ui_shell, *ADDED)

def _store_version(shell, version: int | None) -> int:
    """Services' store's schema version; with `version`, set to it first."""
    code = ("import sqlite3, sys\n"
            "from moxi_services import store\n"
            "conn = sqlite3.connect(store.path())\n"
            "if sys.argv[1] != '-': conn.execute(f'PRAGMA user_version = {int(sys.argv[1])}')\n"
            "conn.commit()\n"
            "print(conn.execute('PRAGMA user_version').fetchone()[0])\n")
    return int(python(shell, code, "-" if version is None else str(version)))


def _reported(page, check, what: str) -> Any:
    """Wait until the component's last report passes `check`; return it."""
    deadline = time.monotonic() + WAIT_S
    last = None
    while time.monotonic() < deadline:
        reports = page.evaluate("() => window.__reports")
        if reports:
            last = reports[-1]
            if check(last):
                return last
        page.wait_for_timeout(50)
    raise AssertionError(f"the last report is not {what}: {json.dumps(last)}")


def _reads_of_rows(page, asked: list[str], least: int) -> int:
    """Wait until `asked` holds at least `least` reads of `/api/rows`; return how many."""
    deadline = time.monotonic() + WAIT_S
    while True:
        reads = sum(1 for url in asked if "/m/services/api/rows" in url)
        if reads >= least:
            return reads
        if time.monotonic() >= deadline:
            raise AssertionError(f"the component read /api/rows {reads} times, not {least}")
        page.wait_for_timeout(50)


def _atlas_section(report: dict) -> dict:
    return report["projects"]["atlas-api"]["sections"][0]


def test_it_reports_services_verdicts_for_the_given_projects_and_follows_the_topic(
        added, ui_browser, ui_shell, ui_times):
    # ui_browser starts the session's browser before the test's home is fenced.
    page = ui_times.context(ui_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    assert page.evaluate(_PLACE, [GIVEN, None]) == "moxi-services-project-facts"
    # In the root's zone and clock, not the browser's.
    zone = ZoneInfo(ui_times.zone)

    def stopped_now() -> str:
        day = "yesterday " if STOPPED.astimezone(zone).date() < datetime.now(zone).date() else ""
        return (f"preview stopped by hand at {day}"
                f"{shown_clock(STOPPED.timestamp(), ui_times.zone, ui_times.clock)}")

    # Closed: each given project with a row; failed rows first, then the warning.
    preview = {}

    def has_closed_parts(found: dict | None) -> bool:
        expected = {"text": stopped_now(), "warn": True}
        if (found is not None
                and found["projects"]["atlas-api"].get("parts") == [DOCS, expected]):
            preview.update(expected)
            return True
        return False

    report = _reported(page, has_closed_parts, "atlas-api's failed docs and stopped preview")
    assert (report["version"], report["order"], report["gathers"]) == (1, 60, "services")
    assert report["projects"] == {"atlas-api": {"parts": [DOCS, preview]}, "kestrel-web": {}}

    # Opened: the `Services` row, ranked while a row fails, its lines and its quiet line.
    page.evaluate(_SET, ["open", "atlas-api"])
    opened_stopped = ""

    def has_opened_parts(found: dict) -> bool:
        nonlocal opened_stopped
        if "sections" not in found["projects"]["atlas-api"]:
            return False
        expected = stopped_now()
        found_lines = [[part["text"] for part in line["parts"]]
                       for line in _atlas_section(found)["lines"]]
        if found_lines[:3] == [["docs down"], ["not running"], [expected]]:
            opened_stopped = expected
            return True
        return False

    report = _reported(page, has_opened_parts, "opened")
    section = _atlas_section(report)
    assert (section["label"], section["rank"], section["link"]) == ("Services", 30, SECTION_LINK)
    lines = [[part["text"] for part in line["parts"]] for line in section["lines"]]
    # The failed row's reason has a line of its own, so the warning under it isn't drawn dim.
    assert lines[:3] == [["docs down"], ["not running"], [opened_stopped]], lines
    assert len(lines) == 4 and sorted(lines[3])[0] == "spare off", lines
    assert sorted(lines[3])[1].startswith("web running"), lines
    for line in lines:
        for text in line:
            no_raw_times(text, ui_times.clock)
    assert "sections" not in report["projects"]["kestrel-web"]

    # Its first read, then one more for the subscription's first value, the one the server
    # held. A row added under kestrel-web then comes by the topic, with no read of the route.
    reads = _reads_of_rows(page, asked, 2)
    seed(ui_shell, written("api", project="kestrel-web"))
    report = _reported(page, lambda r: r["projects"]["kestrel-web"].get("parts")
                       == [{"text": "api failed", "heavy": True, "rank": 30}], "api failed")
    assert sum(1 for url in asked if "/m/services/api/rows" in url) == reads

    # A store services can't read reports null; the next good one puts the facts back.
    version = _store_version(ui_shell, None)
    _store_version(ui_shell, version + 1)
    try:
        _reported(page, lambda r: r is None, "null")
    finally:
        _store_version(ui_shell, version)
    _reported(page, lambda r: r is not None and _atlas_section(r)["rank"] == 30, "the facts again")

    # Removed, it reports nothing more, whatever changes.
    count = page.evaluate("() => { window.__facts.remove(); return window.__reports.length; }")
    seed(ui_shell, written("late", project="atlas-api"))
    page.wait_for_timeout(QUIET_S * 1000)
    assert page.evaluate("() => window.__reports.length") == count
