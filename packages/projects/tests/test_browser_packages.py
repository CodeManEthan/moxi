"""The packages list in a browser: which packages a project's agents are told about, under
More settings on Home's add form and in Edit on the Projects page.

The shell's site holds stand-in packages, each with a text at an agent's start by the
site's stand-in start plan (`start.json`): `boxes`, whose long summary is all it has,
`recall`, with a short summary, `lyre`, installed but in no plan until a test puts it
there, and a `rounds` whose link with projects asks its own question at an add. The
person mark of the shell's page servers is a stand-in too, taken away while `unmarked`
is in the site, and `refuse-set` makes the list's write refused.

The tests verify:
- each package stands in the form's list with the words ui's page shows for it, rounds,
  which asks its own question, is not repeated there, and More settings' line names it;
- an unticked box at the add writes the project's list after its row; an add with all
  ticked leaves no entry; an unticked rounds box writes `rounds` into it and a ticked one
  doesn't; a page without the mark draws the boxes off with the note and writes nothing,
  rounds included; a list that can't be written leaves the project and says so;
- a package installed later is ticked;
- the longest summary stands whole at 390 px, under the name and over the whole width;
- Edit on the project's page lists every package, rounds among them, ticked and unticked
  as the project's list holds them, with its two lines below; a save sends the whole list
  back, the names the page doesn't show among them; two Edit pages saved one after the
  other each keep their own tick, as Save reads the list again; a list Save can't read
  again it doesn't write, and says so; without the mark the boxes are off;
- a remove that can't let go of what a package keeps draws its warning;
- render tests shoot the form with More settings open and the project's Edit, each with
  a ticked and an unticked package and the longest summary.
"""

from __future__ import annotations

import json
import re
import sys
import textwrap
import tomllib
from pathlib import Path

import pytest
from playwright.sync_api import expect

import projects_page_kit as kit
from moxi import paths
from test_browser_home_projects import _add_dialog, _desk_options, _git_name, _seed_timed

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' packages list is checked in a browser on "
                                        "Linux; the Windows and macOS runs are owed")]

PHONE_PX = 390
#: The stand-in packages: name, summary, short summary.
LONG = ("A record of your machines: how to reach each over ssh, its system and what it is "
        "for, checked over ssh and shown to every session at its start")
STAND_INS = (
    ("boxes", LONG, None),
    ("recall", "Search past sessions: a stemmed keyword index of every transcript.",
     "searches your past sessions"),
    ("lyre", "Audio for sessions: a voice in and a voice out.", None),
)
ROUNDS_QUESTION = "Keep track of this project's work with rounds?"

_MODULE = '''INTERFACES = frozenset()
SUMMARY = {summary!r}
{short}COMPONENTS = {{}}
'''

_ROUNDS_LINK = '''"""A stand-in rounds link: it asks one question at an add, yes or no."""

INTERFACE = 3


def questions(fields):
    if "changed" in fields:
        return []
    return [{{"key": "track", "text": {question!r}, "choices": ["yes", "no"],
              "suggested": "yes", "later": "moxi config set rounds tracked_projects --add KEY"}}]


def answer(project, key, value):
    return None


def on_removed(project):
    import os
    site = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.exists(os.path.join(site, "keeps")):
        return (f"rounds still tracks {{project.key}}; fix: moxi config set rounds "
                f"tracked_projects --remove {{project.key}}")
    return None
'''

#: Appended to the kit's `sitecustomize.py`: the person mark, the start plan and a list
#: write that is refused, each set by a file in this directory.
_STAND_INS = '''

import importlib.abc as _abc
import importlib.util as _util
import json as _json
import os as _os
import sys as _sys

_HERE = _os.path.dirname(_os.path.abspath(__file__))


def _marked():
    return not _os.path.exists(_os.path.join(_HERE, "unmarked"))


def _plan():
    try:
        with open(_os.path.join(_HERE, "start.json"), encoding="utf-8") as fh:
            return sorted(_json.load(fh))
    except FileNotFoundError:
        return []


class _Patch(_abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name not in ("moxi_projects.pagehandlers", "moxi_ui.api"):
            return None
        _sys.meta_path.remove(self)
        try:
            spec = _util.find_spec(name)
        finally:
            _sys.meta_path.insert(0, self)
        run = spec.loader.exec_module

        def exec_module(module):
            run(module)
            if name == "moxi_ui.api":
                module.person = _marked
                return
            module.start_packages = _plan
            write = module.set_left_out

            def set_left_out(call):
                if _os.path.exists(_os.path.join(_HERE, "refuse-set")):
                    raise module.lb.Refused("the config file is locked; fix: try again")
                return write(call)

            module.set_left_out = set_left_out

        spec.loader.exec_module = exec_module
        return spec


_sys.meta_path.insert(0, _Patch())
'''


def _install(site: Path, name: str, module: str, *, link: str | None = None,
             dist: str | None = None) -> None:
    package = site / f"standin_{name}"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "module.py").write_text(module, encoding="utf-8")
    points = f"[moxi.modules]\n{name} = standin_{name}.module\n"
    if link is not None:
        (package / "projects_link.py").write_text(link, encoding="utf-8")
        points += f"\n[moxi.projects]\n{name} = standin_{name}.projects_link\n"
    dist = dist or f"moxi-{name}"
    info = site / f"{dist.replace('-', '_')}-0.1.0.dist-info"
    info.mkdir(exist_ok=True)
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {dist}\nVersion: 0.1.0\n",
                                   encoding="utf-8")
    (info / "entry_points.txt").write_text(points, encoding="utf-8")


def _options(site: Path) -> dict:
    opts = _desk_options(site)
    for name, summary, short in STAND_INS:
        _install(site, name, _MODULE.format(
            summary=summary, short=f"SHORT_SUMMARY = {short!r}\n" if short else ""))
    # The environment's own rounds stays hidden; the stand-in, under another
    # distribution's name, is found.
    _install(site, "rounds", _MODULE.format(summary="A piece of work tracked from design to "
                                                    "landing.", short="SHORT_SUMMARY = 'work tracked'\n"),
             link=_ROUNDS_LINK.format(question=ROUNDS_QUESTION), dist="moxi-rounds-standin")
    opts["leave_out"] = [name for name in opts["leave_out"] if name != "rounds"]
    hide = site / "sitecustomize.py"
    hide.write_text(hide.read_text(encoding="utf-8") + _STAND_INS, encoding="utf-8")
    plan(site, "boxes", "recall", "rounds")
    return opts


def plan(site: Path, *names: str) -> None:
    """From the next read on, the packages that have a text at an agent's start."""
    (site / "start.json").write_text(json.dumps(list(names)), encoding="utf-8")


def flag(site: Path, name: str, *, enabled: bool) -> None:
    path = site / name
    if enabled:
        path.write_text("", encoding="utf-8")
    else:
        path.unlink(missing_ok=True)


def kept(shell) -> dict[str, list[str]]:
    """projects' `packages.left_out_by_project` as the shell's config holds it."""
    path = paths.Layout("projects").config_dir(shell.env) / "config.toml"
    if not path.exists():
        return {}
    return tomllib.loads(path.read_text(encoding="utf-8")).get("packages", {}).get(
        "left_out_by_project", {})


@pytest.fixture(scope="module")
def site(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("packages-site")


@pytest.fixture(scope="module")
def shell(ui_shells, site):
    shell = ui_shells(**_options(site))
    kit.record_terminal(shell)
    _git_name(shell)
    _seed_timed(shell)
    (kit.home(shell) / "code").mkdir(parents=True, exist_ok=True)
    return shell


@pytest.fixture
def page(shell, site, ui_contexts):
    plan(site, "boxes", "recall", "rounds")
    for name in ("unmarked", "refuse-set", "keeps"):
        flag(site, name, enabled=False)
    page = ui_contexts(shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    return page


def _open_more(page, name: str):
    """The add dialog on a new folder `name` in ~/code, More settings open, rounds'
    question shown."""
    dialog, add = _add_dialog(page)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    add.get_by_label("Name", exact=True).fill(name)
    expect(add.get_by_label(ROUNDS_QUESTION)).to_be_checked()
    add.get_by_role("button", name="More settings").click()
    expect(add.locator('[data-part="packages"]')).to_be_visible()
    return dialog, add


def _rows(add) -> list[list[str]]:
    return add.locator('[data-part="packages"] label.pkg').evaluate_all(
        "rows => rows.map(row => [row.dataset.package, row.querySelector('[data-line=words]').textContent])")


def test_each_package_shows_ui_pages_words_and_rounds_is_not_repeated(shell, page):
    _dialog, add = _open_more(page, "words-here")
    assert _rows(add) == [["boxes", LONG], ["recall", "searches your past sessions"]]
    expect(add.locator('[data-part="packages"]')).to_contain_text("What its agents are told about")
    expect(add.locator('[data-part="packages"]')).to_contain_text(
        "Each of these adds a few lines when an agent starts here.")
    expect(add.get_by_role("checkbox", name=re.compile(r"^boxes"))).to_be_checked()
    expect(add.get_by_role("checkbox", name=re.compile(r"^recall"))).to_be_checked()
    expect(add.locator('[data-part="packages"] [data-package="rounds"]')).to_have_count(0)
    expect(add.locator('button[data-action="more"]')).to_contain_text(
        "Kind, a different name, what its agents are told about")
    # Edit's own lines are not the form's.
    expect(add.locator('[data-line="next-start"]')).to_have_count(0)


def test_an_unticked_box_at_the_add_writes_the_projects_list(shell, page, ui_press):
    dialog, add = _open_more(page, "unticked")
    add.get_by_role("checkbox", name=re.compile(r"^boxes")).uncheck()
    with page.expect_request(lambda asked: asked.url.endswith("/api/packages-set")) as sent:
        ui_press(add.get_by_role("button", name="Add project", exact=True))
    assert sent.value.post_data_json == {"key": "unticked", "left_out": ["boxes"]}
    expect(dialog).to_have_count(0)
    assert kept(shell)["unticked"] == ["boxes"]


def test_an_add_with_all_ticked_leaves_no_entry(shell, page, ui_press):
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    dialog, add = _open_more(page, "all-ticked")
    ui_press(add.get_by_role("button", name="Add project", exact=True))
    expect(dialog).to_have_count(0)
    assert "all-ticked" not in kept(shell)
    assert not [url for url in asked if url.endswith("/api/packages-set")]


@pytest.mark.parametrize(("tick", "written"), [(False, ["rounds"]), (True, None)],
                         ids=["unticked", "ticked"])
def test_the_rounds_box_writes_rounds_into_the_list_only_when_unticked(
        shell, page, tick, written, ui_press):
    name = f"rounds-{'yes' if tick else 'no'}"
    dialog, add = _open_more(page, name)
    add.get_by_label(ROUNDS_QUESTION).set_checked(tick)
    ui_press(add.get_by_role("button", name="Add project", exact=True))
    expect(dialog).to_have_count(0)
    assert kept(shell).get(name) == written


def test_a_page_without_the_mark_draws_the_boxes_off_and_writes_nothing(shell, site, page, ui_press):
    flag(site, "unmarked", enabled=True)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    dialog, add = _open_more(page, "no-mark")
    for name in ("boxes", "recall"):
        expect(add.get_by_role("checkbox", name=re.compile(f"^{name}"))).to_be_disabled()
    expect(add.locator('[data-line="packages-note"]')).to_contain_text("moxi ui open")
    add.get_by_label(ROUNDS_QUESTION).uncheck()
    ui_press(add.get_by_role("button", name="Add project", exact=True))
    expect(dialog).to_have_count(0)
    assert "no-mark" not in kept(shell)
    assert not [url for url in asked if url.endswith("/api/packages-set")]


def test_a_list_that_cant_be_written_leaves_the_project_and_says_so(shell, site, page, ui_press):
    flag(site, "refuse-set", enabled=True)
    dialog, add = _open_more(page, "list-refused")
    add.get_by_role("checkbox", name=re.compile(r"^recall")).uncheck()
    ui_press(add.get_by_role("button", name="Add project", exact=True))
    warning = add.locator('[data-line="warning"]')
    expect(warning).to_contain_text(
        "list-refused was added, but which packages its agents are told about wasn't saved.")
    expect(warning).to_contain_text("the config file is locked; fix: try again")
    expect(warning).to_contain_text("Change it in Edit on the Projects page.")
    expect(dialog).to_be_visible()
    expect(add.locator('[data-line="said"]')).to_contain_text("Added list-refused at")
    assert "list-refused" not in kept(shell)


def test_a_package_installed_later_is_ticked(shell, site, page):
    plan(site, "boxes", "lyre", "recall", "rounds")
    _dialog, add = _open_more(page, "later-one")
    assert [name for name, _words in _rows(add)] == ["boxes", "lyre", "recall"]
    expect(add.get_by_role("checkbox", name=re.compile(r"^lyre"))).to_be_checked()


def test_the_longest_summary_stands_whole_at_390_px_under_the_name(shell, page, ui_clip_check):
    page.set_viewport_size({"width": PHONE_PX, "height": 844})
    _dialog, add = _open_more(page, "phone-words")
    row = add.locator('[data-package="boxes"]')
    words = row.locator('[data-line="words"]')
    expect(words).to_have_text(LONG)
    box, tick, name = (part.bounding_box() for part in (
        words, row.locator("input"), row.locator(".pkn")))
    assert box["y"] >= name["y"] + name["height"] - 1
    assert abs(box["x"] - tick["x"]) <= 1
    assert box["x"] + box["width"] <= PHONE_PX
    assert box["height"] > name["height"] * 1.5
    assert words.evaluate("el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight")
    ui_clip_check(page, widths=(PHONE_PX,), height=844, toggle_band=False)


# --- Edit on the project's page ------------------------------------------------------------

def write_kept(shell, text: str) -> None:
    path = paths.Layout("projects").config_dir(shell.env) / "config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def edit_of(page, key: str):
    page.goto(f"/m/projects/open/{key}")
    item = page.locator(f'#moxi-panel > moxi-projects-page moxi-ui-row[data-key="{key}"]')
    expect(item).to_have_attribute("open", "")
    item.locator('[data-part="foot"]').get_by_role("button", name="Edit").click()
    aside = page.locator('#moxi-panel > moxi-projects-page moxi-projects-panel [data-part="panel"]')
    expect(aside).to_have_attribute("data-panel", "edit")
    expect(aside.locator('[data-part="packages"]')).to_be_visible()
    return aside


def test_edit_lists_every_package_as_the_list_holds_it_and_saves_it_whole(shell, page):
    write_kept(shell, '[packages.left_out_by_project]\nzebra-mid = ["recall", "audio"]\n')
    aside = edit_of(page, "zebra-mid")
    rows = _rows(aside)
    assert [name for name, _words in rows] == ["boxes", "recall", "rounds"]
    assert rows[:2] == [["boxes", LONG], ["recall", "searches your past sessions"]] and rows[2][1]
    expect(aside.get_by_role("checkbox", name=re.compile(r"^boxes"))).to_be_checked()
    expect(aside.get_by_role("checkbox", name=re.compile(r"^recall"))).not_to_be_checked()
    expect(aside.get_by_role("checkbox", name=re.compile(r"^rounds"))).to_be_checked()
    expect(aside.locator('[data-line="next-start"]')).to_have_text("It counts from an agent's next start.")
    expect(aside.locator('[data-line="not-launched"]')).to_have_text(
        "An agent you start without Moxi's launcher is still told about all of them.")
    save = aside.get_by_role("button", name="Save")
    expect(save).to_be_disabled()
    aside.get_by_role("checkbox", name=re.compile(r"^recall")).check()
    aside.get_by_role("checkbox", name=re.compile(r"^rounds")).uncheck()
    expect(save).to_be_enabled()
    with page.expect_request(lambda asked: asked.url.endswith("/api/packages-set")) as sent:
        save.click()
    assert sent.value.post_data_json == {"key": "zebra-mid", "left_out": ["rounds", "audio"]}
    expect(aside).to_have_count(0)
    assert kept(shell)["zebra-mid"] == ["rounds", "audio"]
    # Opened again, it shows the list as kept now.
    aside = edit_of(page, "zebra-mid")
    expect(aside.get_by_role("checkbox", name=re.compile(r"^rounds"))).not_to_be_checked()
    expect(aside.get_by_role("checkbox", name=re.compile(r"^recall"))).to_be_checked()


def test_two_edits_saved_one_after_the_other_both_stand(shell, page, ui_contexts):
    write_kept(shell, '[packages.left_out_by_project]\n"delta.web" = ["audio"]\n')
    first = edit_of(page, "delta.web")
    other = ui_contexts(shell, viewport={"width": 1440, "height": 900}).pages[0]
    other.goto("/m/ui/")
    second = edit_of(other, "delta.web")
    second.get_by_role("checkbox", name=re.compile(r"^recall")).uncheck()
    second.get_by_role("button", name="Save").click()
    expect(second).to_have_count(0)
    assert kept(shell)["delta.web"] == ["recall", "audio"]
    # The first page still shows recall ticked, as it read it; its own tick is boxes.
    expect(first.get_by_role("checkbox", name=re.compile(r"^recall"))).to_be_checked()
    first.get_by_role("checkbox", name=re.compile(r"^boxes")).uncheck()
    with page.expect_request(lambda asked: asked.url.endswith("/api/packages-set")) as sent:
        first.get_by_role("button", name="Save").click()
    assert sent.value.post_data_json == {"key": "delta.web", "left_out": ["boxes", "recall", "audio"]}
    expect(first).to_have_count(0)
    assert kept(shell)["delta.web"] == ["boxes", "recall", "audio"]


def test_a_save_that_cant_read_the_list_again_writes_nothing_and_says_so(shell, page):
    write_kept(shell, '[packages.left_out_by_project]\nzebra-mid = ["audio"]\n')
    aside = edit_of(page, "zebra-mid")
    page.route(re.compile(r"/api/packages\?key="), lambda route: route.fulfill(
        status=500, content_type="application/json", body='{"error": "stand-in"}'))
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    aside.get_by_role("checkbox", name=re.compile(r"^boxes")).uncheck()
    aside.get_by_role("button", name="Save").click()
    said = aside.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-outcome", "refused")
    expect(said).to_have_text("the list of what its agents are told about couldn't be read again, so it "
                              "wasn't written; try Save again")
    assert [url for url in asked if re.search(r"/api/packages\?key=", url)]
    assert not [url for url in asked if url.endswith("/api/packages-set")]
    expect(aside).to_be_visible()
    assert kept(shell)["zebra-mid"] == ["audio"]


def test_edit_without_the_mark_draws_the_boxes_off(shell, site, page):
    flag(site, "unmarked", enabled=True)
    aside = edit_of(page, "delta.web")
    for name in ("boxes", "recall", "rounds"):
        expect(aside.get_by_role("checkbox", name=re.compile(f"^{name}"))).to_be_disabled()
    expect(aside.locator('[data-line="packages-note"]')).to_contain_text("moxi ui open")
    expect(aside.get_by_role("button", name="Save")).to_be_disabled()


def test_a_remove_that_cant_let_go_draws_its_warning(shell, site, page):
    flag(site, "keeps", enabled=True)
    page.goto("/m/projects/remove/alpha-old")
    panel = page.locator("#moxi-panel > moxi-projects-page")
    step = panel.locator('moxi-ui-row[data-key="alpha-old"] [data-part="remove"]')
    expect(step).to_have_attribute("data-state", "ask")
    step.get_by_role("button", name="Remove from Moxi").click()
    gone = panel.locator('[data-part="removed"]')
    expect(gone.locator('[data-line="removed"]')).to_contain_text("alpha-old was removed from Moxi.")
    expect(gone.locator('[data-line="remove-warning"]')).to_have_text(
        "Warning: rounds still tracks alpha-old; fix: moxi config set rounds tracked_projects "
        "--remove alpha-old")


# --- the pictures --------------------------------------------------------------------------

@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_the_form_with_more_settings_open_renders_at_phone_and_desktop_widths(
        shell, page, ui_contexts, ui_render, monkeypatch):
    browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

    def open_more(page, _module, _route):
        page.goto("/m/ui/")
        _dialog, add = _open_more(page, "pictured")
        add.get_by_role("checkbox", name=re.compile(r"^recall")).uncheck()
        expect(add.locator('[data-package="boxes"] [data-line="words"]')).to_have_text(LONG)
        add.locator('[data-part="packages"]').scroll_into_view_if_needed()

    monkeypatch.setattr(browser, "_open_page", open_more)
    # The open modal makes the shell's band button inert.
    monkeypatch.setattr(browser, "_flip_band", lambda _page, *, show: None)
    open_more(page, "ui", "")
    ui_render(page, module="ui", route="#projects-add-packages")


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_edit_with_the_list_renders_at_phone_and_desktop_widths(shell, page, ui_render, monkeypatch):
    browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
    write_kept(shell, '[packages.left_out_by_project]\n"Beta_1.2" = ["recall"]\n')
    flip_band = browser._flip_band

    def open_edit(page, _module, _route):
        aside = edit_of(page, "Beta_1.2")
        expect(aside.get_by_role("checkbox", name=re.compile(r"^recall"))).not_to_be_checked()
        expect(aside.locator('[data-package="boxes"] [data-line="words"]')).to_have_text(LONG)
        aside.locator('[data-part="packages"]').scroll_into_view_if_needed()

    def flip_band_beside_panel(page, *, show):
        # The panel covers the band's button when it fills the screen.
        if page.viewport_size["width"] > 400:
            flip_band(page, show=show)

    monkeypatch.setattr(browser, "_open_page", open_edit)
    monkeypatch.setattr(browser, "_flip_band", flip_band_beside_panel)
    open_edit(page, "projects", "")
    ui_render(page, module="projects", route="edit/Beta_1.2")
