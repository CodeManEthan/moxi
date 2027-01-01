"""repo's page in a browser, through a real shell that starts repo's real page server: the
contract check, a repo with notes' git hook pieces and a saved spec whose push failed drawn
as a row, the empty page, a failed read, and the 360 px width check.

The repos are made with the shell's own environment, so repo's index and records are
under the shell's home. The shell is given a global git config of the test's own and no
system config, so the test's git commands and the page server's read the same config, and
none of the machine's.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest
import repo_page_kit as kit
from playwright.sync_api import expect

pytestmark = kit.MARKS

REPOS = "/m/repo/api/repos"
SPEC = "notes/snapshot"
NOTES = importlib.util.find_spec("moxi_notes") is not None
#: notes' two gates when notes is installed beside repo, and repo's own piece always.
PIECES = (["notes/secret-gate", "notes/push-gate"] if NOTES else []) + ["repo/commit-rules"]
SAVE = """import sys, moxi_repo
moxi_repo.save_spec(moxi_repo.Spec(root=sys.argv[1], name=sys.argv[2], paths=("notes",),
                                   author=("snap-bot", "snap@example.invalid"), push="origin"))
"""


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    """Every shell here runs git, its page servers included, with the test's own global
    config and no system config."""
    gitconfig = tmp_path_factory.mktemp("git") / "gitconfig"
    gitconfig.write_text("[user]\n\tname = sample-bot\n\temail = bot@example.invalid\n"
                         "[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    return {"env": {"GIT_CONFIG_GLOBAL": str(gitconfig), "GIT_CONFIG_NOSYSTEM": "1"}}


def run(shell, *argv: str, cwd: Path | None = None, check: bool = True):
    assert shell.env["GIT_CONFIG_NOSYSTEM"] == "1" and "GIT_CONFIG_GLOBAL" in shell.env
    done = subprocess.run(list(argv), cwd=cwd, env=shell.env, capture_output=True,
                          text=True, timeout=120)
    if check and done.returncode != 0:
        raise AssertionError(f"{argv} failed ({done.returncode}):\n{done.stdout}{done.stderr}")
    return done


def moxi(shell, *args: str, check: bool = True):
    return run(shell, sys.executable, "-m", "moxi", "repo", *args, check=check)


@pytest.fixture(scope="module")
def notes_repo(ui_shell) -> Path:
    """A repo with notes' pieces and repo's own registered, and the saved spec
    `notes/snapshot`, which has committed once and failed to push: no remote is set."""
    repo = Path(ui_shell.env["HOME"]) / "alpha-notes"
    run(ui_shell, "git", "init", "-q", str(repo))
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    run(ui_shell, "git", "add", "README.md", cwd=repo)
    run(ui_shell, "git", "commit", "-q", "-m", "start", cwd=repo)
    moxi(ui_shell, "git-hooks", "add", str(repo), *PIECES)
    run(ui_shell, sys.executable, "-c", SAVE, str(repo), SPEC)
    (repo / "notes").mkdir()
    (repo / "notes" / "a.md").write_text("a note\n", encoding="utf-8")
    assert moxi(ui_shell, "commit", str(repo), "--spec", SPEC, check=False).returncode == 1
    return repo


def open_panel(page):
    page.goto("/m/repo/")
    return page.locator("#moxi-panel > moxi-repo-page")


def test_the_page_keeps_the_contract(notes_repo, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    check = ui_component_check(page, "repo", "page")
    assert check.element == "moxi-repo-page"
    assert any(REPOS in url for url in check.requests), check.requests
    ui_times.check(page)


def test_a_repo_is_a_row_named_in_the_home_form(notes_repo, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    panel = open_panel(page)
    expect(panel.locator("section[data-part=page]")).to_have_attribute("data-state", "up")
    row = panel.locator(f'[data-group=repos] moxi-ui-row[data-key="{notes_repo}"]')
    expect(row).to_have_attribute("name", "~/alpha-notes")
    expect(row.locator("[slot=cell].c-pieces")).to_have_text(re.compile("commit-rules"))
    row.get_by_role("button", name="Open ~/alpha-notes").click()
    expect(row).to_have_attribute("open", "")
    page.wait_for_url("**/m/repo/repo/~!2Falpha-notes")
    ui_times.check(panel)


@pytest.mark.parametrize("status", [500, 401])
def test_a_failed_read_says_git_hooks_cant_be_read(notes_repo, ui_page, status):
    ui_page.route("**" + REPOS, lambda route: route.fulfill(status=status, json={"error": "no"}))
    panel = open_panel(ui_page)
    page = panel.locator("section[data-part=page]")
    expect(page).to_have_attribute("data-state", "down")
    expect(page.locator("[data-line=failed] moxi-ui-notice")).to_have_attribute(
        "summary", "Git hooks can't be read right now.")
    expect(panel.locator("[data-group]")).to_have_count(0)


def test_with_no_repo_the_verdict_says_so(ui_shells, ui_shell_options, ui_contexts, ui_times):
    shell = ui_shells(**ui_shell_options)
    page = ui_times.context(shell).pages[0]
    panel = open_panel(page)
    expect(panel.locator("[data-line=summary]")).to_contain_text("No repo has a hook yet.")
    expect(panel.locator("[data-group=repos] moxi-ui-empty")).to_have_attribute("line", "No repo has a hook yet.")
    expect(panel.locator("[data-group=repos] moxi-ui-row")).to_have_count(0)
    ui_times.check(panel)


def test_the_page_fits_a_phone(notes_repo, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context().pages[0]
    ui_width_check(page, module="repo")
    panel = page.locator("#moxi-panel > moxi-repo-page")
    expect(panel.locator("[data-group=repos] moxi-ui-row")).to_have_count(1)
    for show in panel.locator("button[data-action^=show]").all():
        show.click()
    ui_width_check(page)
    ui_times.check(panel)


# -- the page on the kit ----------------------------------------------------------------------

#: A repo whose folder's name is long, so its name, its pieces and its problem line wrap.
LONG = "a-repo-whose-folder-name-runs-on-and-on-past-any-column-the-table-could-give-it"
#: Seven projects whose repos have no hooks: five are shown, and a line says how many more.
BARE = [f"bare-project-{n}" for n in range(1, 8)]


@pytest.fixture(scope="module")
def whole(ui_shells, hook_env, tmp_path_factory) -> dict:
    """A shell of its own with the five repos of `repo_page_kit.seed`, the long-named repo
    (commit-rules, and a closed piece no module declares, which refuses every commit),
    atlas-api a project's repo, and the seven projects with no hooks; the user's terminal
    is recorded, so the page offers its acts."""
    shell = ui_shells(**kit.shell_options(tmp_path_factory, hook_env))
    old = kit.old_site(tmp_path_factory)
    repos = kit.seed(shell, hook_env, old)
    repos[LONG] = kit.make_repo(shell, f"code/{LONG}")
    sites = [p for p in shell.env.get("PYTHONPATH", "").split(":") if p]
    kit.moxi(shell, "repo", "git-hooks", "add", str(repos[LONG]), "repo/commit-rules")
    kit.moxi(shell, "repo", "git-hooks", "add", str(repos[LONG]), kit.OLD_PIECE,
             env={"PYTHONPATH": ":".join([*sites, str(old)])})
    kit.moxi(shell, "projects", "add", "atlas-api", "--root", str(repos["atlas-api"]))
    for key in BARE:
        repos[key] = kit.make_repo(shell, f"code/{key}")
        kit.moxi(shell, "projects", "add", key, "--root", str(repos[key]))
    kit.typed(shell)
    return {"shell": shell, "repos": repos}


@pytest.fixture
def whole_page(whole, ui_contexts):
    return ui_contexts(whole["shell"], viewport={"width": 1280, "height": 900}).pages[0]


def test_the_page_stands_in_the_kits_frame_with_its_header_and_one_table(whole, whole_page):
    panel = kit.open_page(whole_page)
    frame = panel.locator("section.moxi-page[data-part=page]")
    assert frame.evaluate("(el) => el.getBoundingClientRect().width") <= 1200
    header = frame.locator("header.moxi-header")
    expect(header.get_by_role("heading", level=1)).to_have_text("Git hooks")
    expect(header.locator("[data-line=summary]")).to_have_text(re.compile(
        r"^\d+ repos · \d+ pieces · read .+$"))
    expect(header.get_by_role("button", name="Add a repo")).to_be_visible()
    # One table for Repos, by its section's heading, with its column labels and its rows.
    table = panel.get_by_role("table", name="Repos")
    expect(table).to_have_count(1)
    expect(table.get_by_role("columnheader")).to_have_text(
        ["Repo", "Pieces", "State", "Latest", "Act", "Open"])
    rows = table.locator("moxi-ui-row")
    expect(rows).to_have_count(6 + 5)
    for one in rows.all():
        expect(one.locator("[slot=cell][role=cell]")).to_have_count(5)
    # The projects with no hooks: a heading row with their count, five rows, and the rest
    # behind Show.
    group = table.locator("[data-line=no-hooks]")
    expect(group).to_contain_text("No hooks")
    expect(group.locator(".moxi-count")).to_have_text("7")
    more = table.locator("[data-line=no-hooks-more]")
    expect(more).to_contain_text("2 more")
    more.get_by_role("button", name="Show").click()
    expect(rows).to_have_count(6 + 7)
    expect(kit.cell(kit.row(panel, whole["repos"]["bare-project-7"]), "state")).to_have_text("no hooks")


def with_a_warning(page, root: Path) -> None:
    """`/api/repos` as the page server answers it, with a warning added to the repo at
    `root`: the git hook moved aside is still there."""
    def answer(route):
        body = route.fetch().json()
        for one in body["repos"]:
            if one["root"] == str(root):
                one["problems"].append({
                    "state": "warn", "code": "left-hook", "piece": None, "event": "pre-commit",
                    "detail": f"pre-commit: the git hook repo moved aside is still {root}/.git/hooks/"
                              "pre-commit.moxi-old, which nothing runs",
                    "fix": f"moxi repo git-hooks refresh {root}", "refresh": True,
                    "uninstalled_at": None})
        route.fulfill(json=body)
    page.route("**" + REPOS, answer)


def test_two_needs_and_a_warning_are_one_box_with_one_diamond_and_every_fix_shown(whole, whole_page):
    with_a_warning(whole_page, whole["repos"]["harbor-infra"])
    panel = kit.open_page(whole_page)
    box = panel.locator("[data-group=hooks]")
    expect(box).to_have_count(1)
    needs = box.locator(".prob[data-weight=need]")
    assert needs.count() >= 2, needs.count()
    expect(box.locator(".prob[data-weight=warn]")).not_to_have_count(0)
    expect(box.locator("moxi-ui-mark[state=yours]")).to_have_count(1)
    expect(box.locator("[data-line=verdict] .moxi-need").first).to_be_visible()
    for one in needs.all():
        expect(one.locator("[data-line=fix]")).to_be_visible()


def test_the_chevron_opens_the_row_in_place_and_an_act_does_not(whole, whole_page):
    with_a_warning(whole_page, whole["repos"]["harbor-infra"])
    panel = kit.open_page(whole_page)
    lumen = kit.row(panel, whole["repos"]["lumen-docs"])
    chevron = kit.chevron(lumen)
    expect(chevron).to_have_attribute("aria-expanded", "false")
    expect(chevron).to_have_accessible_name("Open ~/code/lumen-docs")
    chevron.click()
    expect(lumen).to_have_attribute("open", "")
    expect(chevron).to_have_attribute("aria-expanded", "true")
    expect(chevron).to_have_accessible_name("Close ~/code/lumen-docs")
    expect(lumen.locator("[data-part=opened]")).to_be_visible()
    chevron.click()
    expect(lumen).not_to_have_attribute("open", "")
    # A press on the line opens it too.
    kit.cell(lumen, "latest").click()
    expect(lumen).to_have_attribute("open", "")
    chevron.click()
    # An act in a cell: Refresh runs, and the row stays closed.
    harbor = kit.row(panel, whole["repos"]["harbor-infra"])
    kit.cell(harbor, "act").get_by_role("button", name="Refresh").click()
    expect(harbor).not_to_have_attribute("open", "")
    expect(kit.chevron(harbor)).to_have_attribute("aria-expanded", "false")
    # A project's Add opens the add panel, not the row, which has nothing to open.
    bare = kit.row(panel, whole["repos"]["bare-project-1"])
    expect(kit.chevron(bare)).to_have_count(0)
    kit.cell(bare, "act").get_by_role("button", name="Add").click()
    expect(panel.locator("[data-part=add-repo]")).to_be_visible()
    expect(bare).not_to_have_attribute("open", "")


def test_at_a_phones_width_a_row_is_a_card_with_its_labels_and_every_fact(whole, whole_page):
    whole_page.set_viewport_size({"width": 390, "height": 844})
    panel = kit.open_page(whole_page)
    lumen = kit.row(panel, whole["repos"]["lumen-docs"])
    # Every column's cell is there; Latest, with nothing to say, shows nothing.
    expect(kit.cell(lumen, "latest")).to_have_count(1)
    cells = [kit.cell(lumen, column) for column in ("repo", "pieces", "state")]
    for one in cells:
        expect(one).to_be_visible()
    boxes = [one.bounding_box() for one in cells]
    assert all(b is not None for b in boxes)
    tops = [b["y"] for b in boxes]
    assert tops == sorted(tops) and len(set(tops)) == len(tops), tops
    lefts = {round(b["x"]) for b in boxes}
    assert len(lefts) == 1, lefts
    labels = [one.evaluate("(el) => getComputedStyle(el, '::before').content") for one in cells[1:]]
    assert labels == ['"Pieces"', '"State"'], labels
    expect(lumen).to_have_attribute("note", re.compile("lint broke"))
    expect(cells[1]).to_contain_text("lint")
    assert whole_page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_no_text_is_cut_with_long_names_and_a_row_open(whole, whole_page, ui_clip_check):
    panel = kit.open_page(whole_page)
    long = kit.row(panel, whole["repos"][LONG])
    kit.chevron(long).click()
    expect(long).to_have_attribute("open", "")
    ui_clip_check(whole_page)
    expect(long).to_have_attribute("open", "")


# The Git hooks page's render test: rows of every kind and state, closed, then with the
# long-named repo open by its address.
@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_rows_of_every_kind_and_state_cut_off_no_text(whole, whole_page, ui_render):
    panel = kit.open_page(whole_page)
    expect(panel.locator("[data-group=repos] moxi-ui-row")).to_have_count(6 + 5)
    ui_render(whole_page, module="repo", fixed_text=True)
    ui_render(whole_page, module="repo", route=f"repo/~!2Fcode!2F{LONG}", fixed_text=True)
