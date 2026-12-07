"""cache's page from two homes of one user at once: two test shells, each with a home and
a runtime directory of its own, each starting cache's real page server. Both servers run
at the same time, each where its own home's runtime file says (a loopback port of its own
on Windows, a socket in its own runtime directory elsewhere), and each page, open in a
browser beside the other, shows only its own home's clock records."""

from __future__ import annotations

import json
import sys

import pytest
from playwright.sync_api import expect

import page_kit
from page_kit import put, record

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

A = "aaaaaaaa-1111-4111-8111-111111111111"
B = "bbbbbbbb-2222-4222-8222-222222222222"
C = "cccccccc-3333-4333-8333-333333333333"


def panel_of(page):
    page.goto("/m/cache/")
    return page.locator("#moxi-panel > moxi-cache-page")


def listener(shell) -> tuple:
    """Where the shell's cache page server listens, from its home's runtime file."""
    info = json.loads((shell.runtime_dir("cache") / "page.json").read_text(encoding="utf-8"))
    return info["transport"], info["address"], info["port"]


def test_two_homes_open_their_pages_at_once_and_each_shows_only_its_own(ui_shells,
                                                                       ui_contexts):
    one, two = ui_shells(), ui_shells()
    assert one.runtime_dir("cache") != two.runtime_dir("cache")
    for shell in (one, two):
        page_kit.clear(shell)
    put(one, record(A))
    put(two, record(B))
    put(two, record(C, age=4000))

    first = panel_of(ui_contexts(one).pages[0])
    second = panel_of(ui_contexts(two).pages[0])
    expect(second.locator("moxi-ui-row")).to_have_count(2)
    expect(second.locator('section[data-group="warm"]').get_by_text("1 warm", exact=True)) \
        .to_be_visible()
    expect(second.locator('section[data-group="cold"]').get_by_text("1 cold", exact=True)) \
        .to_be_visible()
    # The first page, still open beside the second, holds its own one record.
    expect(first.locator("moxi-ui-row")).to_have_count(1)
    expect(first.locator('section[data-group="warm"]').get_by_text("1 warm", exact=True)) \
        .to_be_visible()
    expect(first.locator('section[data-group="cold"]')).to_have_count(0)

    servers = [shell.wait_server("cache", "running") for shell in (one, two)]
    assert servers[0]["pid"] != servers[1]["pid"], servers
    assert servers[0]["server_id"] != servers[1]["server_id"], servers
    places = [listener(shell) for shell in (one, two)]
    assert places[0] != places[1], places
    if sys.platform == "win32":
        assert all(transport == "tcp" for transport, _, _ in places), places
    print(f"page servers: {servers[0]['pid']} at {places[0]}, {servers[1]['pid']} at "
          f"{places[1]}")

    for shell, sessions in ((one, [A]), (two, [B, C])):
        status, data = page_kit.session(shell).get(page_kit.CLOCKS)
        assert status == 200, data
        assert sorted(row["session"] for row in data["clocks"]) == sessions, data
    # Both servers still run: neither home's page stopped the other's.
    for shell, server in zip((one, two), servers):
        assert shell.server("cache")["pid"] == server["pid"]
