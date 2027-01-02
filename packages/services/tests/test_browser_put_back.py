"""services' page putting a module daemon back whole in a browser, on the desk: a shell
whose services page server acts on a fake supervisor (`browser_kit.fake_site`) with a
fake core's `differs`, for a fake module `sched` whose two daemons each have a switch of
their own, on.

A daemon approved as Moxi wrote it, then given a drop-in of the operator's own with an
environment line, reads changed since approved: the opened row shows each line that goes
and Put it back beside Approve. A press on a row that changed since it was drawn is
refused and the row is drawn again; the next one puts it back, the copy is kept at the
path the row names, and the row reads approved again with the approval that stood and
no message. Where the approval held a line of the operator's own, the row marks that line
"you approved this" before the press, and after it reads changed since approved, with
Approve.
"""

from __future__ import annotations

import json
import os
import re
import textwrap
from pathlib import Path

import pytest
from playwright.sync_api import expect

from browser_kit import MARKS, acted, fake_site, get, python

press = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").press

pytestmark = MARKS

MODULE = "sched"
NAMES = ("relay", "spool")
UNITS = {"modules": {f"{MODULE}/{name}": {"kind": "daemon", "enabled": True, "active": True}
                     for name in NAMES}}
CHANGED = "changed since approved"

ANNOUNCEMENT = '''\
SUMMARY = "sched"
SETTINGS = "settings.toml"
DAEMONS = {"relay": {"command": "moxi-sched-relay", "switch": "relay.enabled", "doc": "relay"},
           "spool": {"command": "moxi-sched-spool", "switch": "spool.enabled", "doc": "spool"}}
'''

SETTINGS = "".join(f'''\
[{name}.enabled]
type = "bool"
default = true
doc = "Run the {name}."
read = "use"
label = "Run the {name}"
line = "The {name} daemon."

''' for name in NAMES)

#: Run in services' page server: the fake core's `differs`, each daemon's write record,
#: and from `change.json`, when a test writes it, a drop-in of the operator's own as the
#: core reads it and the supervisor loads it.
SETUP = textwrap.dedent('''\
    import json, os
    from pathlib import Path

    import moxi.units
    from moxi_services import approvals, daemons, doctor, watch

    for _module in (approvals, daemons, doctor, watch):
        _module.units = fake
    fake.with_differs()
    CHANGE = {change!r}

    def _ref(name):
        return fake.ids("sched", name, "daemon")[-1]

    for _name in ("relay", "spool"):
        _entry = moxi.units.declarations("sched").daemons[_name]
        _program = (f"/opt/moxi/bin/moxi-sched-{{_name}}",)
        fake.records[("sched", _name)] = moxi.units.Written(
            "sched", _name, "daemon", "", moxi.units.digest(_entry), _program,
            "2026-11-08T12:00:00Z", files=((Path(_ref(_name)),
            f"[Service]\\nExecStart={{_program[0]}}\\nEnvironment=PATH=/usr/bin\\n"),))
        fake.programs[_ref(_name)] = _program

    def _apply():
        try:
            with open(CHANGE, encoding="utf-8") as file:
                said = json.load(file)
        except FileNotFoundError:
            return
        os.remove(CHANGE)
        for name, (path, path_value, lines) in said.items():
            ref, program = _ref(name), f"/opt/moxi/bin/moxi-sched-{{name}}"
            fake.definitions[ref] = tuple((ref, key, value) for key, value in {{
                "ExecStart": f"{{{{ path={{program}} ; argv[]={{program}} ; flags= }}}}",
                "WorkingDirectory": f"!{{daemons._manager_home()}}",
                "Environment": f"PATH={{path_value}}", "EnvironmentFiles": "",
                "PassEnvironment": "", "UnsetEnvironment": "",
                "NeedDaemonReload": "no"}}.items())
            fake.differences[("sched", name)] = moxi.units.Difference(
                "sched", name, "systemd",
                files=(moxi.units.DiffFile(Path(path), tuple(lines), None),))

    _differs, _definition = fake.differs, fake.definition

    def _read_differs(module, name, *, runner=None):
        _apply()
        return _differs(module, name, runner=runner)

    def _read_definition(ref, *, runner=None):
        _apply()
        return _definition(ref, runner=runner)

    fake.differs, fake.definition = _read_differs, _read_definition
''')

_LEDGER = """\
import json, sys
from moxi_services import daemons, store

ledger = store.read_ledger()
standing = ledger.standing(sys.argv[1])
print(json.dumps({"approval": None if standing is None else [standing.id, standing.digest],
                  "block": None if standing is None else standing.block,
                  "messages": [m.subject for m in store.read_messages()],
                  "copies": str(daemons.copies_dir())}))
"""


@pytest.fixture(scope="module")
def putting(ui_shells, tmp_path_factory):
    """The shell, with `sched` in its site, and the file a change is written to."""
    base = tmp_path_factory.mktemp("units")
    change = base / "change.json"
    setup = base / "setup.py"
    setup.write_text(SETUP.format(change=str(change)), encoding="utf-8")
    site = fake_site(base, {**UNITS, "setup": str(setup)})
    package = site / f"moxi_{MODULE}"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "module.py").write_text(ANNOUNCEMENT, encoding="utf-8")
    (package / "settings.toml").write_text(SETTINGS, encoding="utf-8")
    info = site / f"moxi_{MODULE}-0.1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: moxi-{MODULE}\nVersion: 0.1.0\n", encoding="utf-8")
    (info / "entry_points.txt").write_text(
        f"[moxi.modules]\n{MODULE} = moxi_{MODULE}.module\n", encoding="utf-8")
    return ui_shells(site=[str(site)]), change


@pytest.fixture
def desk(putting, ui_contexts):
    return ui_contexts(putting[0]).pages[0]


def drop_in(name: str) -> str:
    return f"/home/you/.config/systemd/user/moxi-{MODULE}-{name}.service.d/mine.conf"


def changed(change: Path, name: str, path_value: str, *extra: str) -> None:
    """From the next read on, `name` has a drop-in of the operator's own that sets PATH
    to `path_value`, with `extra` lines after it."""
    lines = ["[Service]", f'Environment="PATH={path_value}"', *extra]
    part = change.with_suffix(".part")
    part.write_text(json.dumps({name: [drop_in(name), path_value, lines]}), encoding="utf-8")
    os.replace(part, change)


def read(shell, name: str) -> dict:
    return json.loads(python(shell, _LEDGER, f"{MODULE}/{name}"))


def approved_as_it_stands(shell, name: str) -> None:
    """The operator's Approve of `name` as it reads now, through the page server."""
    shown = get(shell, f"api/row?id={MODULE}/{name}")["approve"]
    assert shown["digest"] and shown["why"] is None, shown
    end = acted(shell, "approve", f"{MODULE}/{name}", digest=shown["digest"])
    assert end["state"] == "done", end


def panel_of(page):
    page.goto("/m/services/")
    panel = page.locator("#moxi-panel > moxi-services-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    return panel


def item(panel, name: str):
    return panel.locator(f'.item[data-id="{MODULE}/{name}"]')


def opened(panel, name: str):
    found = item(panel, name)
    press(found.get_by_role("button", name=f"Open {name}", exact=True))
    part = found.locator('[data-part="opened"]')
    expect(part.locator('[data-part="foot"]')).to_be_visible()
    return part


def approval_of(shell, name: str) -> str:
    row = next(r for r in get(shell, "api/rows")["rows"] if r["id"] == f"{MODULE}/{name}")
    return row["approval"]["state"]


#: One frame and the next: the page has drawn what the last answer gave it.
NEXT_FRAMES = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"
ROWS_READ = re.compile(r"/m/services/api/rows$")
#: Counts the clicks that reach the shell's Pages button.
COUNT_CLICKS = """() => {
    window.pagesClicks = 0;
    document.querySelector("#moxi-pages-button").addEventListener("click", () => { window.pagesClicks += 1; });
}"""


def held_rows(page) -> list:
    """Holds every read of the rows list at the network until the test lets it go: the
    held routes, in order."""
    held = []
    page.route(ROWS_READ, lambda route: held.append(route))
    return held


def addressed(page, held: list):
    """Opens the Services page at `row/sched/relay` on a window short enough that the row
    lies below it, and returns its panel once the rows read is held."""
    page.set_viewport_size({"width": 390, "height": 500})
    page.goto(f"/m/services/row/{MODULE}/relay")
    # Playwright hands a held route over while the test waits in one of its calls.
    for _ in range(400):
        if held:
            return page.locator("#moxi-panel > moxi-services-page")
        page.wait_for_timeout(25)
    raise AssertionError("the page did not ask for its rows")


def let_go(page, held: list) -> None:
    """Lets the held rows reads through, and every later one go as it comes."""
    for route in held:
        route.continue_()
    page.unroute(ROWS_READ)


def test_a_press_held_while_the_rows_arrive_keeps_the_pages_button_under_it(putting, desk):
    held = held_rows(desk)
    panel = addressed(desk, held)
    desk.evaluate(COUNT_CLICKS)
    button = desk.locator("#moxi-pages-button")
    box = button.bounding_box()
    desk.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    desk.mouse.down()
    let_go(desk, held)
    # The row opens as its address asks, but the page stays where the press began.
    expect(item(panel, "relay").locator('[data-part="opened"]')).to_be_attached()
    desk.evaluate(NEXT_FRAMES)
    assert button.bounding_box() == box
    assert desk.evaluate("() => window.scrollY") == 0
    desk.mouse.up()
    assert desk.evaluate("() => window.pagesClicks") == 1
    expect(item(panel, "relay")).not_to_be_in_viewport()


def test_with_no_act_of_the_persons_the_addressed_row_is_scrolled_into_view(putting, desk):
    held = held_rows(desk)
    panel = addressed(desk, held)
    let_go(desk, held)
    expect(item(panel, "relay").locator('[data-part="opened"]')).to_be_attached()
    expect(item(panel, "relay")).to_be_in_viewport()
    assert desk.evaluate("() => window.scrollY") > 0


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_put_it_back_puts_a_changed_env_line_back_and_the_approval_holds(
        putting, desk, ui_render):
    shell, change = putting
    approved_as_it_stands(shell, "relay")
    given = read(shell, "relay")["approval"]
    changed(change, "relay", "/home/you/bin")
    assert approval_of(shell, "relay") == CHANGED
    panel = panel_of(desk)
    part = opened(panel, "relay")
    back = part.locator('[data-part="put-back"]')
    expect(back.locator('[data-line="path"]')).to_have_text([str(Path(drop_in("relay")))])
    expect(back.locator('[data-line="goes"]')).to_contain_text(['Environment="PATH=/home/you/bin"'])
    expect(back.locator('[data-line="you-approved"]')).to_have_count(0)
    buttons = part.locator('[data-part="approve-acts"] button')
    expect(buttons.filter(has_text="Put it back")).to_have_count(1)
    expect(buttons.filter(has_text="Approve")).to_have_count(1)
    ui_render(desk, module="services", route=f"row/{MODULE}/relay", fixed_text=True)

    # The row changes after it was drawn: the press does nothing, and the row is drawn
    # again with what it shows now.
    panel = panel_of(desk)
    part = opened(panel, "relay")
    changed(change, "relay", "/home/you/elsewhere")
    press(part.locator('[data-part="approve-acts"] button').filter(has_text="Put it back"))
    expect(part.locator('[data-line="heavy"]')).to_have_text("Not put back.")
    assert read(shell, "relay")["approval"] == given
    expect(part.locator('[data-part="put-back"] [data-line="goes"]')).to_contain_text(
        ['Environment="PATH=/home/you/elsewhere"'])

    press(part.locator('[data-part="approve-acts"] button').filter(has_text="Put it back"))
    expect(item(panel, "relay")).to_have_attribute("data-approval", "approved")
    expect(part.locator('[data-line="heavy"]')).to_have_text("Put back.")
    said = read(shell, "relay")
    kept_dir = Path(said["copies"]) / MODULE / "relay"
    [copy] = [path for path in kept_dir.glob("*-whole/mine.conf")]
    assert 'Environment="PATH=/home/you/elsewhere"' in copy.read_text(encoding="utf-8")
    expect(part.locator('[data-line="job-line"]').filter(has_text=str(copy))).to_have_count(1)
    # No new approval and no message: the approval that stood holds, and the unit is as
    # recorded, with nothing left to put back.
    assert said["approval"] == given and said["messages"] == []
    assert get(shell, f"api/row?id={MODULE}/relay")["put_back"] is None
    expect(part.locator('[data-part="put-back"]')).to_have_count(0)


def test_a_line_the_approval_held_is_marked_and_the_row_then_asks_its_approve(putting, desk):
    shell, change = putting
    changed(change, "spool", "/home/you/bin")
    assert approval_of(shell, "spool") == "running without approval"
    approved_as_it_stands(shell, "spool")
    held = read(shell, "spool")
    given = held["approval"]
    assert "PATH=/home/you/bin" in held["block"], held["block"]
    changed(change, "spool", "/home/you/bin", "MemoryMax=1G")
    panel = panel_of(desk)
    expect(item(panel, "spool")).to_have_attribute("data-approval", CHANGED)
    part = opened(panel, "spool")
    goes = part.locator('[data-part="put-back"] [data-line="goes"]')
    expect(goes.filter(has_text="PATH=/home/you/bin")).to_have_attribute("data-approved", "true")
    expect(goes.filter(has_text="PATH=/home/you/bin").locator('[data-line="you-approved"]')
           ).to_have_text(" · you approved this")
    expect(goes.filter(has_text="MemoryMax=1G")).to_have_attribute("data-approved", "false")
    press(part.locator('[data-part="approve-acts"] button').filter(has_text="Put it back"))
    expect(part.locator('[data-line="heavy"]')).to_have_text("Put back.")
    expect(part.locator('[data-line="job-line"]').filter(
        has_text="You approved another version.")).to_have_count(1)
    # Nothing approved in its place: the row reads changed since approved, with Approve.
    expect(item(panel, "spool")).to_have_attribute("data-approval", CHANGED)
    buttons = part.locator('[data-part="approve-acts"] button')
    expect(buttons.filter(has_text="Approve")).to_have_count(1)
    expect(buttons.filter(has_text="Put it back")).to_have_count(0)
    said = read(shell, "spool")
    assert said["approval"] == given and said["messages"] == []
