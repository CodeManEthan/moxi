"""The opened project's `GitHub` row in a browser: a root whose `origin` is on GitHub shows
it under `Folder` as a link to the repo in a new tab, the address and its token never on
the page; a root with none has no row; a very long `owner/name` wraps inside a phone's
390 px."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

TOKEN = "ghp_madeUpToken0123456789abcdefABCDEF"


def with_token(user: str, rest: str) -> str:
    """An HTTPS address that carries `user` and `TOKEN` before the host `rest` starts
    with, put together here so that no such address is written out whole."""
    return "@".join([f"https://{user}{TOKEN}", rest])
LONG_OWNER = "o" * 39
LONG_NAME = "a-very-long-repository-name-" + "x" * 72
PHONE_PX = 390


def _repo(root: Path, url: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(root), "remote", "add", "origin", url], check=True,
                   capture_output=True)


@pytest.fixture(scope="module")
def shell(ui_shells):
    shell = ui_shells()
    work = Path(shell.env["HOME"]) / "work"
    _repo(work / "widget", with_token("someone:", "github.com/acme/widget.git"))
    _repo(work / "long", f"git@github.com:{LONG_OWNER}/{LONG_NAME}.git")
    (work / "plain").mkdir(parents=True, exist_ok=True)
    for key in ("widget", "long", "plain"):
        done = shell.moxi("projects", "add", key, "--root", str(work / key))
        assert done.returncode == 0, done.stdout + done.stderr
    return shell


def opened(page, key: str):
    page.goto(f"/m/projects/open/{key}")
    item = page.locator(f'#moxi-panel > moxi-projects-page moxi-ui-row[data-key="{key}"]')
    expect(item).to_have_attribute("open", "")
    return item


def labels(item) -> list[str]:
    return item.locator('[data-part="opened"] .orow').evaluate_all(
        "rows => rows.map(row => row.dataset.label)")


def test_a_github_root_shows_its_repo_as_a_link(shell, ui_contexts):
    page = ui_contexts(shell).pages[0]
    item = opened(page, "widget")
    link = item.locator('[data-part="opened"] [data-label="GitHub"] a')
    expect(link).to_have_text("acme/widget")
    assert labels(item)[:3] == ["Folder", "GitHub", "Agents"]
    expect(link).to_have_attribute("href", "https://github.com/acme/widget")
    expect(link).to_have_attribute("target", "_blank")
    expect(link).to_have_attribute("rel", "noopener noreferrer")
    html = page.locator("#moxi-panel > moxi-projects-page").evaluate("el => el.shadowRoot.innerHTML")
    assert TOKEN not in html and "someone" not in html


def test_a_root_with_no_repo_has_no_github_row(shell, ui_contexts):
    page = ui_contexts(shell).pages[0]
    with page.expect_response(lambda answer: "/api/github" in answer.url) as answered:
        item = opened(page, "plain")
    assert answered.value.json() == {"github": None}
    expect(item.locator('[data-part="opened"] [data-label="Agents"]')).to_be_visible()
    assert labels(item)[:2] == ["Folder", "Agents"] and "GitHub" not in labels(item)


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_a_very_long_repo_wraps_inside_a_phone(shell, ui_contexts, ui_render):
    check_width = pytest.importorskip("moxi_ui.testing.browser",
                                      reason="ui is not installed").check_width
    page = ui_contexts(shell).pages[0]
    page.set_viewport_size({"width": PHONE_PX, "height": 844})
    item = opened(page, "long")
    link = item.locator('[data-part="opened"] [data-label="GitHub"] a')
    expect(link).to_have_text(f"{LONG_OWNER}/{LONG_NAME}")
    check_width(page, width=PHONE_PX, height=844)
    box = link.bounding_box()
    assert box is not None and box["x"] + box["width"] <= PHONE_PX
    ui_render(page, module="projects", route="open/long", fixed_text=True)
