"""Home's add form with both its GitHub box and its packages list in one add, in a real
shell whose page server finds a stand-in `gh` (`test_github_new.StandIn`) first on its
PATH, so nothing reaches GitHub, and whose site holds the packages stand-ins of
`test_browser_packages`.

The tests verify:
- one press of Add project with a package unticked and the GitHub box ticked writes the
  project's packages list and then makes its GitHub repo, in that order, and connects
  the folder.
- if the list write is refused and the repo is made, the dialog stays open and shows
  both outcomes.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest
from playwright.sync_api import expect

import projects_page_kit as kit
from test_browser_home_projects import _add_dialog, _git_name
from test_browser_packages import ROUNDS_QUESTION, _open_more, _options, flag, kept
from test_github_new import ACCOUNT, StandIn

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' Home row is checked in a browser on "
                                        "Linux; the Windows and macOS runs are owed")]


@pytest.fixture(scope="module")
def both_shell(ui_shells, tmp_path_factory):
    """A desk shell with the packages stand-ins and a stand-in `gh` first on its PATH,
    signed in."""
    base = tmp_path_factory.mktemp("github-packages")
    gh = StandIn(base / "gh-bin")
    site = base / "site"
    opts = _options(site)
    opts["env"] = {"PATH": os.pathsep.join([str(gh.bin_dir), os.environ["PATH"]])}
    shell = ui_shells(**opts)
    kit.record_terminal(shell)
    _git_name(shell)
    (kit.home(shell) / "code").mkdir(parents=True, exist_ok=True)
    shell.gh = gh
    shell.site = site
    return shell


def _origin(root) -> str | None:
    done = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"],
                          capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


def test_one_add_writes_the_list_and_makes_the_repo(both_shell, ui_contexts):
    page = ui_contexts(both_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    dialog, add = _add_dialog(page)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    add.get_by_label("Name", exact=True).fill("both-parts")
    expect(add.get_by_label(ROUNDS_QUESTION)).to_be_checked()
    add.get_by_label("Also make a GitHub repo for it").check()
    add.get_by_role("button", name="More settings").click()
    expect(add.locator('[data-part="packages"]')).to_be_visible()
    add.get_by_role("checkbox", name=re.compile(r"^boxes")).uncheck()
    sent = []
    page.on("request", lambda req: sent.append(req.url.rsplit("/", 1)[-1])
            if req.method == "POST" else None)
    with page.expect_response(lambda res: res.url.endswith("/api/github-create")) as created:
        add.get_by_role("button", name="Add project", exact=True).click()
    assert sent == ["add", "packages-set", "github-create"]
    assert created.value.request.post_data_json == {
        "key": "both-parts", "visibility": "private"}
    assert created.value.json()["state"] == "made"
    expect(dialog).to_be_hidden()
    assert kept(both_shell)["both-parts"] == ["boxes"]
    root = kit.home(both_shell) / "code" / "both-parts"
    assert _origin(root) == f"https://github.com/{ACCOUNT}/both-parts.git"
    assert not any("--push" in call["words"] for call in both_shell.gh.calls())


def test_a_refused_list_and_a_made_repo_keep_both_lines(both_shell, ui_contexts):
    page = ui_contexts(both_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    dialog, add = _open_more(page, "list-refused")
    add.get_by_label("Also make a GitHub repo for it").check()
    add.get_by_role("checkbox", name=re.compile(r"^boxes")).uncheck()
    flag(both_shell.site, "refuse-set", enabled=True)
    try:
        add.get_by_role("button", name="Add project", exact=True).click()
        expect(add.get_by_text("Added list-refused and made its GitHub repo.", exact=True)).to_be_visible()
        expect(add.get_by_text("the config file is locked; fix: try again", exact=True)).to_be_visible()
        expect(dialog).to_be_visible()
    finally:
        flag(both_shell.site, "refuse-set", enabled=False)
