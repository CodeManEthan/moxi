"""The `fixture` module installed as a real distribution in a site directory, and the
files in its state directory that steer its page server."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import psutil
from moxi_ui.testing.shell import STOP_TIMEOUT

SOURCE = Path(__file__).resolve().parent / "fixture" / "moxi_fixture"


#: What the fixture's doctor row `check` says while it fails, and the fix it gives
#: (fixture/moxi_fixture/doctor.py).
CHECK_DETAIL = "The fixture's check was told to fail"
CHECK_FIX = "moxi fixture mend"

#: What an install with `main` adds to the fixture's announcement: a piece for Home's
#: main spot.
MAIN = '''
COMPONENTS["main"] = {"script": "main.js", "title": "Fixture main", "doc": "Home's main piece",
                      "contract": 1, "place": "block", "home": True, "home_as": "main",
                      "order": 50}
'''

#: What an install with `facts` adds to the fixture's announcement: two facts components
#: for Home about sessions, the first with the lower `order`, and the kind of thing each
#: row takes facts about.
FACTS = '''
COMPONENTS["facts-one"] = {"script": "facts-one.js", "title": "Fixture facts one",
                           "doc": "Session facts for Home", "contract": 1, "place": "block",
                           "home": True, "home_as": "facts", "about": "session", "order": 10}
COMPONENTS["facts-two"] = {"script": "facts-two.js", "title": "Fixture facts two",
                           "doc": "More session facts for Home", "contract": 1, "place": "block",
                           "home": True, "home_as": "facts", "about": "session", "order": 20}
COMPONENTS["row-one"]["about"] = "session"
COMPONENTS["row-two"]["about"] = "harness"
'''

#: What an install with `table` adds to the fixture's announcement: the table of rows it
#: keeps in a file of its own (fixture/moxi_fixture/table.py).
TABLE = '''
CONFIG_TABLES = {"defaults": "moxi_fixture.table:TABLE"}
'''

#: What an install with `questions` adds to the fixture's announcement: three install
#: questions, the first of its two `asks.*` keys suggested on, and `loud`.
QUESTIONS = '''
QUESTIONS = {"loud": "loud reads (shout every line)",
             "asks.guard": "the fixture's guard (refuse what it guards)",
             "asks.watch": "the fixture's watch (say what it sees)"}
QUESTIONS_YES = ("asks.guard",)
'''

#: What a copy of the fixture's schema gains with `install(..., questions=True)`: the two
#: switches its `asks.*` questions set.
ASKS = '''
[asks.guard]
type = "bool"
default = false
doc = "Refuse what the fixture guards."
read = "use"

[asks.watch]
type = "bool"
default = false
doc = "Say what the fixture sees."
read = "use"
'''


#: What a copy of the fixture's schema gains with `install(..., fields=True)`: the page
#: fields the Settings page reads, as lines under each key's table. `ratio` is edited on
#: another page, so the page leaves it out and Find answers with its sentence.
FIELDS = {
    "greeting": ['label = "Greeting"', 'line = "The word the page greets with."', "common = true"],
    "limit": ['label = "Row limit"', 'unit = "rows"', "common = true"],
    "loud": ['label = "Loud"', "common = true",
             'hurts = { when = "on", says = "makes every read shout", '
             'confirm = "From its next read, the page shouts every line." }'],
    "colour": ['label = "Colour"', "pick = true", "common = true",
               'choices = { red = "warm red", green = "leaf green", blue = "sky blue" }'],
    "tags": ['label = "Tags"', "common = true",
             'hurts = { when = "remove", says = "stops marking rows with this tag", '
             'confirm = "From its next read, the page no longer marks a row with this tag." }'],
    "workers": ['label = "Workers"', 'group = "Server"'],
    "ratio": ['label = "Fixture ratio"', 'elsewhere = "The ratio is set on the Fixture page."'],
    "folder": ['label = "Folder"', 'group = "Server"'],
    "extra": ['label = "Extra table"'],
    "rows": ['label = "Rows"', 'group = "Switches"'],
}


def install(site: Path, version: str = "0.1.0", *, main: bool = False, fields: bool = False,
            table: bool = False, questions: bool = False, facts: bool = False) -> Path:
    """Copy the fixture's package into `site` and write its `.dist-info` beside it. With
    `main` the copy also announces a piece for Home's main spot; with `facts` its facts
    components (`FACTS`); with `fields` its schema
    carries `FIELDS`; with `table` it declares its table of rows (`TABLE`); with
    `questions` it asks `QUESTIONS` at install, its schema gaining `ASKS`."""
    site.mkdir(parents=True, exist_ok=True)
    target = site / "moxi_fixture"
    if not target.exists():
        shutil.copytree(SOURCE, target, ignore=shutil.ignore_patterns("__pycache__"))
        if main:
            with (target / "module.py").open("a") as fh:
                fh.write(MAIN)
        if facts:
            with (target / "module.py").open("a") as fh:
                fh.write(FACTS)
        if fields:
            add_fields(target / "settings.toml")
        if table:
            with (target / "module.py").open("a") as fh:
                fh.write(TABLE)
        if questions:
            with (target / "module.py").open("a") as fh:
                fh.write(QUESTIONS)
            with (target / "settings.toml").open("a") as fh:
                fh.write(ASKS)
    set_version(site, version)
    return site


#: The announcement of `plain`, a module with no page whose work shows on the fixture's.
PLAIN = '''"""The announcement of plain, a module the ui module's tests install: it has no page,
and its work shows on the fixture's."""

INTERFACES = frozenset({1})
SUMMARY = "A module the UI's tests install, with no page of its own"
SHORT_SUMMARY = "a module with no page"
SHOWN_ON = {"fixture": "its counts show"}
'''


def install_plain(site: Path) -> Path:
    """Write the module `plain` (`PLAIN`) and its `.dist-info` into `site`."""
    package = site / "moxi_plain"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text("")
    (package / "module.py").write_text(PLAIN)
    info = site / "moxi_plain-0.1.0.dist-info"
    info.mkdir(exist_ok=True)
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: moxi-plain\nVersion: 0.1.0\n")
    (info / "entry_points.txt").write_text("[moxi.modules]\nplain = moxi_plain.module\n")
    return site


def add_fields(schema: Path) -> None:
    """Write `FIELDS` into the fixture's schema at `schema`, each under its key's header."""
    lines = []
    for line in schema.read_text().splitlines():
        lines.append(line)
        if line.startswith("[") and line.endswith("]"):
            lines.extend(FIELDS.get(line[1:-1], []))
    schema.write_text("\n".join(lines) + "\n")


def set_version(site: Path, version: str) -> None:
    """Give the installed fixture `version`, and mark `site` changed, so a shell's next
    snapshot sees the new version and drains a server of the old one."""
    for old in site.glob("moxi_fixture-*.dist-info"):
        shutil.rmtree(old)
    info = site / f"moxi_fixture-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: moxi-fixture\n"
                                   f"Version: {version}\n")
    (info / "entry_points.txt").write_text("[moxi.modules]\nfixture = moxi_fixture.module\n")
    os.utime(site)


def fail_start(shell, *, enabled: bool = True) -> None:
    """While on, the fixture's page server exits 3 at its start."""
    flag = shell.state_dir("fixture") / "fail-start"
    if enabled:
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.write_text("")
    else:
        flag.unlink(missing_ok=True)


class Settled:
    """A `wait_server` check on the fixture's own row: running with a pid, which also
    means no start is in flight (a start reads "starting" whatever server it replaces).
    With `after`, the server must be another one than `after`'s: another pid, and more
    starts than `after` saw. With `idle`, a row with no server and no start in flight
    ("idle" or "failed") also passes. Its repr names that state, for a failed wait to name."""

    def __init__(self, after: dict | None = None, *, idle: bool = False):
        self.after = after
        self.idle = idle

    def __call__(self, row: dict) -> bool:
        if row["state"] == "running" and row["pid"]:
            return self.after is None or (row["pid"] != self.after["pid"]
                                          and row["starts"] > self.after["starts"])
        return self.idle and row["state"] in ("idle", "failed")

    def __repr__(self) -> str:
        wanted = "running with a pid and no start in flight"
        if self.after is not None:
            wanted += (f", a server other than pid {self.after['pid']} after "
                       f"{self.after['starts']} starts")
        if self.idle:
            wanted += ", or idle or failed with no start in flight"
        return wanted


def end(row: dict) -> int:
    """Kill the page server of `row`, a row a `Settled` wait returned, by its pid, as the
    kit's `kill` would: the kill ends the server that wait saw, not whichever server a
    new read of the shell finds. Returns the pid."""
    process = psutil.Process(row["pid"])
    process.kill()
    process.wait(STOP_TIMEOUT)
    return row["pid"]


def fail_check(shell, *, enabled: bool = True) -> None:
    """While on, the fixture's doctor row `check` fails."""
    flag = shell.state_dir("fixture") / "fail-check"
    if enabled:
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.write_text("")
    else:
        flag.unlink(missing_ok=True)


def hold(shell, *, enabled: bool = True) -> None:
    """While on, a read of the fixture's `/api/wait` stays open."""
    flag = shell.state_dir("fixture") / "hold"
    if enabled:
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.write_text("")
    else:
        flag.unlink(missing_ok=True)


def person_ticket(shell) -> str:
    """A one-use sign-in ticket for the test shell `shell`, as `moxi ui open` mints one at
    the person's own terminal: the session it opens carries the person's mark."""
    from moxi_ui.session import TICKETS_DIR, Tickets

    return Tickets(shell.runtime_dir("ui") / TICKETS_DIR).mint(person=True)


def waiting(shell) -> int:
    """How many reads of `/api/wait` the fixture's page servers have begun."""
    try:
        return len((shell.state_dir("fixture") / "waiting").read_text().splitlines())
    except FileNotFoundError:
        return 0


def acts(shell) -> int:
    """How many acts the fixture's page servers have run."""
    try:
        return len((shell.state_dir("fixture") / "acts").read_text().splitlines())
    except FileNotFoundError:
        return 0
