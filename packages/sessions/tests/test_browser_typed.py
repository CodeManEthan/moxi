"""Prompt matches from a fixture entry, through the Sessions page server and shell."""

from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from moxi import modules
from playwright.sync_api import expect

from test_browser_list import claude, env_of, open_list, row, sid
from test_browser_running import LauncherStub, launch

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

HINT = "Find by name, id, folder or your prompts"
OLD_HINT = "Find a session by its name, id or folder"
SCOPE = "Searches the sessions in this list, not archived ones"
MARKUP = "Recheck checkout and RÉcho, then save <b> &amp; <script>plain text</script> with the notes."
ROUTES = {
    "both": "?find=checkout",
    "prompts": "?find=%C3%A9cho",
    "running": "?find=preview",
    "no-match": "?find=quartz",
    "empty": "#prompt-find",
    "older": "?find=checkout#older-server",
}


@pytest.fixture(scope="module")
def typed_shell(ui_shells, tmp_path_factory):
    base = tmp_path_factory.mktemp("typed-prompts")
    site = base / "site"
    info = site / "fixture_prompts-0.0.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text("Name: fixture-prompts\nVersion: 0.0.0\n", encoding="utf-8")
    (info / "entry_points.txt").write_text(
        "[moxi.sessions.typed]\nfixture = fixture_prompts:find_typed\n", encoding="utf-8")
    at = time.time()
    prompts = {("claude", sid(1)): (at - 700, "Check the checkout layout before the next preview."),
               ("claude", sid(2)): (at - 1300, MARKUP)}
    (site / "fixture_prompts.py").write_text(
        f"PROMPTS = {prompts!r}\n\n"
        "def find_typed(text, *, timeout_s):\n"
        "    words = text.casefold().split()\n"
        "    return {key: line for key, line in PROMPTS.items()\n"
        "            if words and all(word in line[1].casefold() for word in words)}\n",
        encoding="utf-8")
    other = [found.name for found in modules.scan() if found.name not in ("sessions", "ui", "launcher")]
    shell = ui_shells(**env_of(base), site=[str(site)], leave_out=other)
    root = Path(shell.env["CLAUDE_CONFIG_DIR"]) / "projects"
    claude(root, 1, at - 600, name="Checkout layout", work_dir="storefront")
    claude(root, 2, at - 1200, name="Copy review", work_dir="editor")
    return shell


@pytest.fixture
def ui_contexts(ui_contexts, case):
    """Apply the same route stand-ins to the fresh contexts used for pictures."""
    def seeded(*args, **kwargs):
        context = ui_contexts(*args, **kwargs)
        page = context.pages[0]
        if case == "running":
            LauncherStub(page, [launch("preview", sid(1), "Storefront preview", project="storefront")])
        elif case == "older":
            def old_server(route):
                if "typed" in parse_qs(urlsplit(route.request.url).query):
                    route.fulfill(status=400, json={"error": "unknown key: typed"})
                else:
                    route.continue_()

            page.route(re.compile(r"/m/sessions/api/(list|more|folders)(\?|$)"), old_server)
        return context

    return seeded


@pytest.mark.render
@pytest.mark.parametrize("case", ROUTES)
def test_prompt_find_in_the_list(typed_shell, ui_contexts, ui_render, case):
    if case == "running" and not modules.available("launcher"):
        pytest.skip("moxi-launcher is not installed")
    page = ui_contexts(typed_shell, viewport={"width": 390, "height": 844}).pages[0]
    view = open_list(page, ROUTES[case])
    field = view.get_by_role("textbox", name="Find a session")
    expect(field).to_have_attribute("placeholder", OLD_HINT if case == "older" else HINT)
    scope = view.get_by_text(SCOPE, exact=True)
    expect(scope).to_have_count(0 if case in ("empty", "older") else 1)
    prompts = view.get_by_role("table", name="In your prompts", exact=True)
    expect(prompts).to_have_count(1 if case in ("both", "prompts") else 0)
    expect(view.get_by_text("ended, or started outside Moxi", exact=True)).to_have_count(1 if case == "empty" else 0)
    expect(view.get_by_role("table", name="Sessions found", exact=True)).to_have_count(1 if case in ("both", "older") else 0)
    if case == "no-match":
        expect(view.get_by_text("No sessions match.", exact=True)).to_be_visible()
    elif case == "both":
        expect(view.get_by_text("You typed: Check the checkout layout before the next preview.", exact=True)).to_be_visible()
        expect(prompts.get_by_text(f"You typed: {MARKUP}", exact=True)).to_be_visible()
        with page.expect_response(re.compile(r"/m/sessions/api/folders\?.*typed=1")) as reply:
            view.get_by_role("button", name="Folder: all").click()
        expect(view.get_by_role("menuitemradio", name=re.compile(r"^editor "))).to_be_visible()
        counts = {item["folder"]: item["count"] for item in reply.value.json()["folders"]}
        assert counts == {"/work/editor": 1, "/work/storefront": 1}
        view.get_by_role("button", name="Folder: all").press("Escape")
    elif case == "prompts":
        result = row(view, "claude", sid(2))
        snippet = result.get_by_text(f"You typed: {MARKUP}", exact=True)
        expect(snippet.locator("b")).to_have_text("Écho")
        expect(snippet.locator("script")).to_have_count(0)
        page.wait_for_function("() => document.documentElement.scrollWidth === innerWidth")
        snippet.click()
        expect(result).to_have_attribute("open", "")
        expect(result.get_by_role("link", name="Open", exact=True)).to_be_visible()
        result.get_by_role("button", name="Close Copy review").press("Enter")
        expect(result).not_to_have_attribute("open", "")
    elif case == "running":
        running = view.get_by_role("table", name="Running", exact=True)
        expect(running.get_by_text(re.compile(r"^You typed:"))).to_contain_text("next preview.")
        expect(row(view, "claude", sid(1))).to_have_count(1)
    elif case == "empty":
        hint_px, field_px = field.evaluate("""async (input) => {
            await document.fonts.ready;
            const style = getComputedStyle(input, "::placeholder");
            const context = document.createElement("canvas").getContext("2d");
            context.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
            return [context.measureText(input.placeholder).width, input.clientWidth];
        }""")
        assert hint_px <= field_px
    elif case == "older":
        expect(view.get_by_text(re.compile(r"^You typed:"))).to_have_count(0)
    ui_render(page, module="sessions", route=ROUTES[case], fixed_text=True)
