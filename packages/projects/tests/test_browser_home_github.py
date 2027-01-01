"""Home's add form with its GitHub box, in a real shell whose page server finds a stand-in
`gh` (`test_github_new.StandIn`) first on its PATH, so nothing reaches GitHub.

The tests verify:
- the box shows only once the account is read, and not at all while `gh` isn't signed in;
- ticked, Private is picked and the line names the repo it makes; Public shows the check's
  line, ticked, while a package offers the check; Private again takes it away;
- a name the account has already says so and holds the add;
- an add with the box ticked asks for the repo after the add, which connects the folder;
  Public with the check ticked marks it, unticked marks nothing; GitHub refusing keeps the
  project;
- the window stays at the hand-over, saying the repo is being made with its fields off and
  Close for Cancel, and closes at the end; it stays with a line to read; each add ends once;
- closed early by Escape, a click outside or Close, the repo is still made, the hand-over
  still reaches the page and Home shows the outcome under its Projects heading; an add or a
  GitHub request that gets no answer ends with its line to read;
- render tests shoot the form with the box ticked on Private, on Public with the check's
  line, and with GitHub's refusal on the screen.
"""

from __future__ import annotations

import itertools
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
    opts = _desk_options(tmp_path / "github", with_fixture=True)
    opts["env"] = {"PATH": os.pathsep.join([str(gh.bin_dir), os.environ["PATH"]])}
    shell = ui_shells(**opts)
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


@pytest.mark.parametrize("choice", ["github", "public"])
def test_a_form_update_during_a_press_keeps_the_github_click(gh_shell, ui_contexts, choice):
    page, _dialog, add = _form(gh_shell, ui_contexts)
    add.get_by_label("Where it goes", exact=True).fill("~/missing-project-parent")
    expect(add.locator('[data-line="parent"]')).to_have_text(
        "That folder doesn't exist yet. It will be made too.")
    control = add.get_by_label("Also make a GitHub repo for it")
    if choice == "public":
        control.press("Space")
        control = add.get_by_role("radio", name="Public", exact=True)
    expect(control).to_be_in_viewport()
    box = control.bounding_box()
    assert box is not None
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    # Deliver the state from a refused default-folder save while the pointer is down.
    # The extra lines shift controls below the parent field when the form redraws.
    add.evaluate("""async form => {
      form.defaultSaid = {
        parent: form.form.parent.trim(),
        tone: "error",
        line: "Could not save the default folder. " + "The configuration is unavailable. ".repeat(8),
      };
      await new Promise(resolve => requestAnimationFrame(resolve));
    }""")
    page.mouse.up()
    expect(control).to_be_checked()
    expect(add.locator('[data-line="default"]')).to_contain_text("Could not save the default folder.")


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


#: Collects every hand-over and end of an add that reaches the document.
_HEAR = """() => {
  window.__heard = [];
  for (const name of ["moxi-projects-added", "moxi-projects-add-ended"]) {
    document.addEventListener(name, (event) => window.__heard.push([name, event.detail]));
  }
}"""


def _heard(page) -> list:
    return page.evaluate("() => window.__heard")


def _ended(page) -> list:
    return [detail for name, detail in _heard(page) if name == "moxi-projects-add-ended"]


def _hold_create(page) -> list:
    """Holds `POST /api/github-create` until the test lets it go; gives the held routes."""
    held = []
    page.route("**/api/github-create", lambda route: held.append(route))
    return held


def _wait_held(page, held) -> None:
    """Waits until the held GitHub request has reached its route: each round trip to the
    page lets the route's handler run."""
    for _ in range(1000):
        if held:
            return
        page.evaluate("() => 0")
    raise AssertionError("the GitHub request never reached its route")


def test_the_window_stays_at_the_hand_over_and_closes_at_the_end(gh_shell, ui_contexts):
    page, dialog, add = _form(gh_shell, ui_contexts)
    page.evaluate(_HEAR)
    add.get_by_label("Also make a GitHub repo for it").check()
    held = _hold_create(page)
    with page.expect_request(lambda req: req.url.endswith("/api/github-create")):
        add.get_by_role("button", name="Add project", exact=True).click()
    _wait_held(page, held)
    expect(add.locator('[data-line="said"]')).to_have_text("Added robotics. Making its GitHub repo…")
    expect(dialog).to_be_visible()
    expect(add.get_by_label("Name", exact=True)).to_be_disabled()
    expect(add.get_by_role("button", name="Close", exact=True)).to_be_enabled()
    assert [name for name, _ in _heard(page)] == ["moxi-projects-added"]
    held[0].continue_()
    expect(dialog).to_be_hidden()
    [ended] = _ended(page)
    assert (ended["hasNotices"], ended["key"], ended["github"]) == (False, "robotics", True)
    assert ended["lines"][0] == "Added robotics and made its GitHub repo."
    expect(_row_section(page).locator('[data-part="outcome"]')).to_have_count(0)


def test_the_window_stays_with_a_line_to_read(gh_shell, ui_contexts):
    gh_shell.gh.plan(create="refuse")
    page, dialog, add = _form(gh_shell, ui_contexts)
    page.evaluate(_HEAR)
    add.get_by_label("Also make a GitHub repo for it").check()
    with page.expect_response(lambda res: res.url.endswith("/api/github-create")):
        add.get_by_role("button", name="Add project", exact=True).click()
    expect(add.locator('[data-line="said"]')).to_contain_text(
        "Added robotics. Its GitHub repo wasn't made: GraphQL: Name already exists on this account")
    expect(add.locator('[data-line="said"]')).to_contain_text("To try again: gh repo create someone/robotics")
    expect(dialog).to_be_visible()
    [ended] = _ended(page)
    assert ended["hasNotices"] is True
    expect(add.get_by_role("button", name="Cancel", exact=True)).to_be_enabled()


def test_without_the_box_the_add_ends_right_after_the_hand_over(gh_shell, ui_contexts):
    page, dialog, add = _form(gh_shell, ui_contexts)
    page.evaluate(_HEAR)
    add.get_by_role("button", name="Add project", exact=True).click()
    expect(dialog).to_be_hidden()
    assert [name for name, _ in _heard(page)] == ["moxi-projects-added", "moxi-projects-add-ended"]
    assert _ended(page)[0]["hasNotices"] is False
    assert not any(c["words"][:2] == ["repo", "create"] for c in gh_shell.gh.calls())


@pytest.mark.parametrize("how", ["escape", "outside", "close"])
def test_closed_early_the_repo_is_still_made_and_home_shows_the_outcome(gh_shell, ui_contexts, how):
    page, dialog, add = _form(gh_shell, ui_contexts)
    page.evaluate(_HEAR)
    add.get_by_label("Also make a GitHub repo for it").check()
    held = _hold_create(page)
    with page.expect_request(lambda req: req.url.endswith("/api/github-create")):
        add.get_by_role("button", name="Add project", exact=True).click()
    _wait_held(page, held)
    if how == "escape":
        page.keyboard.press("Escape")
    elif how == "outside":
        page.mouse.click(4, 4)
    else:
        add.get_by_role("button", name="Close", exact=True).click()
    expect(dialog).to_be_hidden()
    assert [name for name, _ in _heard(page)] == ["moxi-projects-added"]
    held[0].continue_()
    outcome = _row_section(page).locator('[data-part="outcome"]')
    expect(outcome).to_have_text(re.compile(r"^\s*Added robotics and made its GitHub repo\.\s*Close\s*$"))
    assert _origin(kit.home(gh_shell) / "code" / "robotics") == f"https://github.com/{ACCOUNT}/robotics.git"
    assert len(_ended(page)) == 1
    outcome.get_by_role("button", name="Close", exact=True).click()
    expect(outcome).to_have_count(0)


def test_closed_early_a_refusal_shows_under_the_heading_and_add_project_opens_the_window_again(
        gh_shell, ui_contexts):
    gh_shell.gh.plan(create="refuse")
    page, dialog, add = _form(gh_shell, ui_contexts)
    add.get_by_label("Also make a GitHub repo for it").check()
    held = _hold_create(page)
    with page.expect_request(lambda req: req.url.endswith("/api/github-create")):
        add.get_by_role("button", name="Add project", exact=True).click()
    _wait_held(page, held)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    _row_section(page).get_by_role("button", name="Add project", exact=True).click()
    expect(dialog).to_be_visible()
    expect(add.locator('[data-line="said"]')).to_have_text("Added robotics. Making its GitHub repo…")
    page.keyboard.press("Escape")
    held[0].continue_()
    expect(_row_section(page).locator('[data-part="outcome"]')).to_contain_text(
        "Added robotics. Its GitHub repo wasn't made:")


@pytest.mark.parametrize("which", ["add", "github-create"])
def test_an_answer_that_never_comes_ends_with_its_line(gh_shell, ui_contexts, which):
    page, dialog, add = _form(gh_shell, ui_contexts)
    page.evaluate(_HEAR)
    add.get_by_label("Also make a GitHub repo for it").check()
    page.route(f"**/api/{which}", lambda route: route.fulfill(status=500, body="{}"))
    add.get_by_role("button", name="Add project", exact=True).click()
    expect(dialog).to_be_visible()
    said = add.locator('[data-line="said"]')
    if which == "add":
        expect(said).to_have_text(re.compile("No answer came back, so projects may have acted"))
    else:
        expect(said).to_contain_text(
            "Added robotics. GitHub didn't answer in time, so its repo may or may not be there.")
    [ended] = _ended(page)
    assert ended["hasNotices"] is True


_COUNT = itertools.count()


def _render(gh_shell, ui_contexts, ui_render, monkeypatch, route: str, ready) -> None:
    browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

    def open_form(page, _module, _route):
        page.goto("/m/ui/")
        _dialog, add = _add_dialog(page)
        add.get_by_label("Where it goes", exact=True).fill("~/code")
        add.get_by_label("Name", exact=True).fill(f"robotics-{next(_COUNT)}")
        add.get_by_label("Also make a GitHub repo for it").check()
        ready(page, add)

    monkeypatch.setattr(browser, "_open_page", open_form)
    monkeypatch.setattr(browser, "_flip_band", lambda _page, *, show: None)
    page = ui_contexts(gh_shell, viewport={"width": 1280, "height": 900}).pages[0]
    ui_render(page, module="ui", route=route)


@pytest.mark.render
def test_home_add_with_the_github_box_on_private_renders(gh_shell, ui_contexts, ui_render, monkeypatch):
    def ready(_page, add):
        expect(add.get_by_role("radio", name="Private", exact=True)).to_be_checked()
        expect(add.locator('[data-line="github-repo"]')).to_be_visible()

    _render(gh_shell, ui_contexts, ui_render, monkeypatch, "#projects-add-github-private", ready)


@pytest.mark.render
def test_home_add_with_the_github_box_on_public_and_its_check_renders(
        gh_shell, ui_contexts, ui_render, monkeypatch):
    def ready(_page, add):
        add.get_by_role("radio", name="Public", exact=True).check()
        expect(add.get_by_label(re.compile("Check everything for keys"))).to_be_checked()

    _render(gh_shell, ui_contexts, ui_render, monkeypatch, "#projects-add-github-public", ready)


@pytest.mark.render
def test_home_add_with_githubs_refusal_on_the_screen_renders(gh_shell, ui_contexts, ui_render, monkeypatch):
    gh_shell.gh.plan(create="refuse")

    def ready(page, add):
        with page.expect_response(lambda res: res.url.endswith("/api/github-create")):
            add.get_by_role("button", name="Add project", exact=True).click()
        expect(add.locator('[data-line="said"]')).to_contain_text("Its GitHub repo wasn't made")

    _render(gh_shell, ui_contexts, ui_render, monkeypatch, "#projects-add-github-refused", ready)
