"""The connector's page drawn for a look, on seeded data over a full install: with
`--ui-shots`, the render test shoots each group closed and opened and both confirms; without,
it runs the clipped-text check on each. The reports of Shut off live only in the page,
which no address opens, so their running, done and failed forms get the clipped-text check
where the test leaves them.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
import time

import pytest
from playwright.sync_api import expect

from browser_kit import MARKS, fake_site, fresh, seed
from test_browser_page import GRANTS, LOG, group, open_page

pytestmark = MARKS

#: Each address the page can open with the data seeded, and the page with nothing open.
ROUTES = ["", "door", "shut", "today", "signed-in", "signed-in/b2b2b2b2", "add", "refused", "offers"]


@pytest.fixture(scope="module")
def full(ui_shells, tmp_path_factory):
    site, world = fake_site(tmp_path_factory.mktemp("door"))
    return ui_shells(site=[str(site)]), world


class Seeded:
    def __init__(self, shell, world):
        self.shell, self.world, self.full = shell, world, True


@pytest.fixture
def door(full):
    shell, world = full
    world.write()
    seed(shell, grants=GRANTS, log=LOG, tunnel=True)
    fresh(shell)
    return Seeded(shell, world)


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
@pytest.mark.parametrize("route", ROUTES)
def test_each_group_closed_and_opened_and_both_confirms(door, ui_contexts, ui_render, route):
    page, root = open_page(door, ui_contexts, route)
    if route == "shut":
        expect(root.locator('[data-part="shut-confirm"]')).to_be_visible()
    if route.startswith("signed-in/"):
        expect(root.locator('[data-part="revoke-confirm"]')).to_be_visible()
    ui_render(page, module="connector", route=route)


_HOLD = textwrap.dedent('''\
    import os, sys, time
    from moxi_connector import grants
    held, flag = sys.argv[1], sys.argv[2]

    def change(data):
        open(held, "w").close()
        while os.path.exists(flag):
            time.sleep(0.05)

    grants.Store().change(change)
''')


def test_the_running_done_and_failed_reports_fit(door, ui_contexts, ui_clip_check, tmp_path):
    page, root = open_page(door, ui_contexts, "shut")
    held, flag = tmp_path / "held", tmp_path / "flag"
    flag.write_text("", encoding="utf-8")
    holder = subprocess.Popen([sys.executable, "-c", _HOLD, str(held), str(flag)], env=door.shell.env,
                              cwd=door.shell.env["HOME"], stdin=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 30
        while not held.exists():
            assert time.monotonic() < deadline and holder.poll() is None
            time.sleep(0.05)  # waiting for the holder process, not for a page
        group(root, "door").get_by_role("button", name="Shut it off", exact=True).click()
        report = group(root, "door").locator('[data-part="shut-report"]')
        running = report.locator('li[data-step="revoke"][data-state="running"]')
        expect(running.locator('[data-line="said"]')).to_have_text("Revoking every sign-in…")
        ui_clip_check(page)
    finally:
        flag.unlink()
        holder.wait(timeout=60)
    expect(report).to_have_attribute("data-state", "ended")
    expect(report.locator('li[data-state="done"]')).to_have_count(3)
    ui_clip_check(page)
    # A failed report: a fresh server whose Tailscale won't let the address go, over a
    # grants file that can't be read.
    door.world.write(tailscale={"remove_fails": "ApplyError"})
    seed(door.shell, grants=GRANTS, log=LOG, tunnel=True, unreadable=True)
    fresh(door.shell)
    page, root = open_page(door, ui_contexts, "shut")
    group(root, "door").get_by_role("button", name="Shut it off", exact=True).click()
    report = group(root, "door").locator('[data-part="shut-report"]')
    expect(report).to_have_attribute("data-state", "ended")
    expect(report.locator('li[data-state="failed"]')).to_have_count(2)
    ui_clip_check(page)
