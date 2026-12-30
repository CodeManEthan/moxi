"""Home's add form with its GitHub box, in a real shell whose page server finds a stand-in
`gh` (`test_github_new.StandIn`) first on its PATH, so nothing reaches GitHub.

The tests verify:
- the box shows only once the account is read, and not at all while `gh` isn't signed in;
- ticked, Private is picked and the line names the repo it makes; Public shows the check's
  line, ticked, while a package offers the check; Private again takes it away;
- a name the account has already says so and holds the add;
- an add with the box ticked asks for the repo after the add, which connects the folder;
  Public with the check ticked marks it, unticked marks nothing; GitHub refusing keeps the
  project.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

import pytest
from playwright.sync_api import expect

import projects_page_kit as kit
from test_browser_home_projects import _add_dialog, _desk_options, _git_name, _row_section
from test_github_new import ACCOUNT, StandIn

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' Home row is checked in a browser on "
                                        "Linux; the Windows and macOS runs are owed")]


@pytest.fixture
def gh_shell(ui_shells, tmp_path):
    """A desk shell with the fixture's link, whose Git has a name, and a stand-in `gh`
    first on its PATH, signed in."""
    gh = StandIn(tmp_path / "gh-bin")
    shell = ui_shells(env={"PATH": os.pathsep.join([str(gh.bin_dir), os.environ["PATH"]])},
                      **_desk_options(tmp_path / "github", with_fixture=True))
    kit.record_terminal(shell)
    _git_name(shell)
    shell.gh = gh
    return shell


def _form(shell, ui_contexts, *, name: str = "robotics"):
    page = ui_contexts(shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    dialog, add = _add_dialog(page)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    add.get_by_label("Name", exact=True).fill(name)
    return page, dialog, add


def _origin(root) -> str | None:
    done = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"],
                          capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


def _marked(shell) -> list:
    path = kit._state(shell) / "marked.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_the_box_shows_once_the_account_is_read_and_not_while_signed_out(gh_shell, ui_contexts):
    gh_shell.gh.plan(login=None)
    page, _dialog, add = _form(gh_shell, ui_contexts)
    expect(add.get_by_label("Lead agent", exact=True)).to_have_value("robotics-lead")
    expect(add.get_by_label("Also make a GitHub repo for it")).to_have_count(0)
    gh_shell.gh.plan(login=ACCOUNT)
    page.reload()
    with page.expect_response(lambda res: res.url.endswith("/api/github-account")):
        _dialog, add = _add_dialog(page)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    add.get_by_label("Name", exact=True).fill("robotics")
    expect(add.get_by_label("Also make a GitHub repo for it")).not_to_be_checked()


def test_ticked_private_is_picked_and_public_shows_the_checks_line(gh_shell, ui_contexts):
    _page, _dialog, add = _form(gh_shell, ui_contexts)
    box = add.get_by_label("Also make a GitHub repo for it")
    box.check()
    expect(add.get_by_role("radio", name="Private", exact=True)).to_be_checked()
    expect(add.locator('[data-line="github-repo"]')).to_have_text(
        "Makes someone/robotics on GitHub and connects the folder.Nothing is uploaded until you push.")
    check = add.get_by_label(re.compile("Check everything for keys and private names"))
    expect(check).to_have_count(0)
    add.get_by_role("radio", name="Public", exact=True).check()
    expect(check).to_be_checked()
    expect(add.locator('[data-part="github-check"]')).to_contain_text(
        "old commits that carry an agent's trace, such as a session link.")
    add.get_by_role("radio", name="Private", exact=True).check()
    expect(check).to_have_count(0)
    box.uncheck()
    expect(add.locator('[data-part="github-pick"]')).to_have_count(0)


def test_a_name_the_account_has_says_so_and_holds_the_add(gh_shell, ui_contexts):
    gh_shell.gh.plan(repos=[f"{ACCOUNT}/robotics"])
    page, _dialog, add = _form(gh_shell, ui_contexts)
    with page.expect_response(lambda res: "/api/github-name?name=robotics" in res.url):
        add.get_by_label("Also make a GitHub repo for it").check()
    expect(add.locator('[data-line="github-taken"]')).to_have_text(
        "You already have a GitHub repo named robotics. Pick another name, or untick this.")
    expect(add.get_by_role("button", name="Add project", exact=True)).to_be_disabled()
    add.get_by_label("Name", exact=True).fill("robotics-two")
    expect(add.locator('[data-line="github-taken"]')).to_have_count(0)
    expect(add.get_by_role("button", name="Add project", exact=True)).to_be_enabled()


@pytest.mark.parametrize("check", [True, False])
def test_an_add_with_the_box_ticked_makes_the_repo_after_the_add(gh_shell, ui_contexts, check):
    page, _dialog, add = _form(gh_shell, ui_contexts)
    add.get_by_label("Also make a GitHub repo for it").check()
    add.get_by_role("radio", name="Public", exact=True).check()
    if not check:
        add.get_by_label(re.compile("Check everything for keys")).uncheck()
    sent = []
    page.on("request", lambda req: sent.append(req.url.rsplit("/", 1)[-1])
            if req.method == "POST" else None)
    with page.expect_response(lambda res: res.url.endswith("/api/github-create")) as created:
        add.get_by_role("button", name="Add project", exact=True).click()
    answer = created.value.json()
    assert sent == ["add", "github-create"]
    assert created.value.request.post_data_json == {
        "key": "robotics", "visibility": "public", "public_check": check}
    assert (answer["state"], answer["marked"]) == ("made", True if check else None)
    root = kit.home(gh_shell) / "code" / "robotics"
    assert _origin(root) == f"https://github.com/{ACCOUNT}/robotics.git"
    assert _marked(gh_shell) == ([["robotics", f"{ACCOUNT}/robotics"]] if check else [])
    assert not any("--push" in call["words"] for call in gh_shell.gh.calls())


def test_github_refusing_keeps_the_project(gh_shell, ui_contexts):
    gh_shell.gh.plan(create="refuse")
    page, _dialog, add = _form(gh_shell, ui_contexts)
    add.get_by_label("Also make a GitHub repo for it").check()
    with page.expect_response(lambda res: res.url.endswith("/api/github-create")) as created:
        add.get_by_role("button", name="Add project", exact=True).click()
    assert created.value.json()["state"] == "refused"
    expect(_row_section(page).locator('[data-project="robotics"]')).to_be_visible()
    assert _origin(kit.home(gh_shell) / "code" / "robotics") is None
