"""Grok's usage screen read: a made-up screen drawn as raw terminal bytes and read
through the core's `proc.plain_text`, played by a fake terminal run. No test starts a real grok.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import subprocess
import threading
import time

import pytest

from moxi import proc
from moxi_usage import grok_screen as gs
from moxi_usage import cli, limit_commands, readings
from moxi_usage import limits as limits_mod

WIDTH, HEIGHT = 120, 40
EMAIL, TOKEN = "someone@example.com", "tok-1234secret"


def _now_before(month: int, day: int) -> float:
    """A wall time two days before the next `month`/`day` at 06:00 local."""
    year = time.localtime().tm_year
    at = time.mktime((year, month, day, 6, 0, 0, 0, 0, -1))
    if at < time.time():
        at = time.mktime((year + 1, month, day, 6, 0, 0, 0, 0, -1))
    return at - 2 * 86_400


NOW = _now_before(1, 7)

TAB = ["  Context usage  Usage limit  Session info", "─" * 76,
       "  Weekly limit (plan)", "", "  ██████████░░░░░░░░  42%",
       "  Resets: January 7, 06:00", "", "           Tab switch  |  ↑/↓ scroll  |  Esc close"]


def frame(*, agents=False, box="", menu=None, window=None, beside=None, right=None):
    """One screen as rows of text; `window` is the tab's inner rows."""
    rows = [""] * HEIGHT
    rows[0] = "  + New Agent" + " " * 40 + "Resume Session /resume │ Enable Worktree"
    if agents:
        rows[2] = f"  ❯ Tidy {EMAIL} notes   ~/work/app   {TOKEN}"
    else:
        rows[2] = "  No agents yet, type a prompt to start one."
    if window is not None:
        rows[4] = " " * 22 + "╭" + "─" * 76 + "╮"
        for index, inner in enumerate(window):
            close = "│" if right is None or index != right else " "
            rows[5 + index] = " " * 22 + "│" + inner.ljust(76)[:76] + close
        rows[5 + len(window)] = " " * 22 + "╰" + "─" * 76 + "╯"
        if beside is not None:
            rows[5 + beside] = rows[5 + beside].ljust(100) + "  99%  (session)"
    if menu is not None:
        rows[33], rows[34], rows[35] = "─" * 118, menu, "─" * 118
    rows[36] = "╭" + "─" * 100 + "╮"
    rows[37] = ("│ ❯ " + box).ljust(101) + "│"
    rows[38] = "╰" + "─" * 100 + "╯"
    rows[39] = "  Enter:create  │  Tab:list  │  Shift+Tab:mode  │  ?:shortcuts"
    return rows


def draw(rows) -> bytes:
    """The raw bytes a screen program sends to draw `rows`: cursor moves, the text,
    an erase to the line's end."""
    out = []
    for index, row in enumerate(rows):
        out.append(f"\x1b[{index + 1};1H\x1b[1m{row.ljust(WIDTH)}\x1b[0m\x1b[K")
    return "".join(out).encode()


MENU = "   ❯ /usage View usage"
READY = frame()
MENU_UP = frame(box="/usage", menu=MENU)
WINDOW = frame(window=TAB)
CLOSED = frame()
EXIT = "exit"


class FakeTerminal:
    """Plays frames, moving on only on the key each step expects; records the keys."""

    def __init__(self, start, moves, *, clock):
        self.start, self.moves, self.clock = start, moves, clock
        self.typed: list[str] = []
        self.calls: list[dict] = []
        self.shown: list[str] = []

    def __call__(self, argv, *, terminal, timeout_s, env, cwd, on_start, watch, keys):
        self.calls.append({"argv": list(argv), "env": env, "cwd": cwd,
                           "timeout_s": timeout_s, "terminal": terminal})
        current = self.start
        sent = draw(current)
        began = self.clock.at
        while self.clock.at - began < timeout_s:
            text = proc.plain_text(sent)
            self.shown.append(text)
            if watch(text):
                return proc.TerminalRun(-15, text, proc.ENDED_WATCH, 1.0)
            key = keys(text)
            if key:
                self.typed.append(key)
                nxt = self.moves.get((id(current), key))
                if nxt is EXIT:
                    return proc.TerminalRun(0, text, proc.ENDED_EXIT, 1.0)
                if nxt is not None:
                    current = nxt
                    sent += draw(current)
            self.clock.at += 0.25
        return proc.TerminalRun(-15, proc.plain_text(sent), proc.ENDED_DEADLINE, 20.0)


class Clock:
    def __init__(self):
        self.at = 100.0

    def __call__(self):
        return self.at


def moves(*pairs):
    return {(id(a), key): b for a, key, b in pairs}


HAPPY = moves((READY, "/usage", MENU_UP), (MENU_UP, "\r", WINDOW), (WINDOW, "\x1b", CLOSED),
              (CLOSED, "\x03", EXIT))


def no_service(argv, timeout_s):
    return subprocess.CompletedProcess(argv, 0, gs.NO_SERVICE.encode() + b"\n", b"")


def play(start, table, *, captured=no_service, now=NOW):
    clock = Clock()
    fake = FakeTerminal(start, table, clock=clock)
    answer = gs.read("grok", env={"A": "1"}, cwd="/example/commands", now=now,
                     captured=captured, run=fake, clock=clock)
    return answer, fake


def test_the_happy_path_types_only_its_keys_and_reads_the_tab():
    answer, fake = play(READY, HAPPY)
    assert fake.typed == ["/usage", "\r", "\x1b", "\x03"]
    assert answer.outcome == "ok" and answer.reading.used_percent == 42.0
    shown = time.localtime(answer.reading.resets_at)
    assert (shown.tm_mon, shown.tm_mday, shown.tm_hour, shown.tm_min) == (1, 7, 6, 0)
    assert answer.reading.source == "grok-screen" and answer.reading.slot == "weekly"
    assert answer.reading.window_minutes == 10_080 and answer.reading.plan_type is None
    assert fake.calls[0]["argv"] == ["grok", "dashboard"] and fake.calls[0]["timeout_s"] == 20


def test_the_placeholder_counts_as_a_bare_box():
    start = frame(box="Dispatch a new agent")
    answer, fake = play(start, {**HAPPY, (id(start), "/usage"): MENU_UP})
    assert answer.outcome == "ok" and fake.typed[0] == "/usage"


def test_with_agents_one_tab_then_usage_once_the_box_is_bare_again():
    listed = frame(agents=True)
    menu = frame(agents=True, box="/usage", menu=MENU)
    table = {**HAPPY, **moves((listed, "\t", listed), (listed, "/usage", menu),
                              (menu, "\r", WINDOW))}
    answer, fake = play(listed, table)
    assert fake.typed == ["\t", "/usage", "\r", "\x1b", "\x03"]
    assert answer.outcome == "ok"


def test_a_box_drawn_before_the_no_agents_line_gets_no_tab():
    clock = Clock()
    steps = gs.Steps(started_at=NOW, clock=clock)
    half = proc.plain_text(draw([row if "No agents yet" not in row else "" for row in READY]))
    whole = proc.plain_text(draw(READY))
    assert not steps.watch(half) and steps.keys(half) is None
    clock.at += gs.SETTLE_S / 2
    assert not steps.watch(half) and steps.keys(half) is None
    assert not steps.watch(whole) and steps.keys(whole) == "/usage"


def test_with_the_slash_eaten_no_enter_and_screen_changed():
    listed = frame(agents=True)
    eaten = frame(agents=True, box="usage")
    answer, fake = play(listed, moves((listed, "\t", listed), (listed, "/usage", eaten)))
    assert fake.typed == ["\t", "/usage"]
    assert answer.outcome == "screen-changed" and answer.detail == gs.NO_ENTRY


def test_a_box_not_bare_after_tab_types_nothing_more():
    listed = frame(agents=True)
    full = frame(agents=True, box="draft")
    answer, fake = play(listed, moves((listed, "\t", full)))
    assert fake.typed == ["\t"]
    assert answer.outcome == "screen-changed" and answer.detail == gs.NOT_BARE


@pytest.mark.parametrize("menu", ["   ❯ /usage manage Manage usage", "   ❯ /resume Resume",
                                  None])
def test_no_enter_without_the_one_usage_entry(menu):
    wrong = frame(box="/usage", menu=menu)
    answer, fake = play(READY, moves((READY, "/usage", wrong)))
    assert "\r" not in fake.typed and answer.outcome == "screen-changed"


@pytest.mark.parametrize("rows", [
    [""] * 10 + ["  Sign in to Grok", "  Open this link in a browser"] + [""] * 28,
    [""] * 10 + ["  Do you trust the files in this folder?", "  ❯ Yes   No"] + [""] * 28,
])
def test_an_unknown_screen_gets_no_key_and_is_not_ready(rows):
    answer, fake = play(rows, {})
    assert fake.typed == [] and answer.outcome == "not-ready"


def test_exit_before_the_read_is_exited():
    answer, fake = play(READY, moves((READY, "/usage", EXIT)))
    assert answer.outcome == "exited"


def test_a_read_is_kept_when_grok_will_not_quit():
    answer, fake = play(READY, moves((READY, "/usage", MENU_UP), (MENU_UP, "\r", WINDOW),
                                     (WINDOW, "\x1b", CLOSED)))
    assert answer.outcome == "ok"
    assert fake.typed.count("\x03") == 3


def test_no_usage_window_after_enter():
    answer, fake = play(READY, moves((READY, "/usage", MENU_UP), (MENU_UP, "\r", READY)))
    assert answer.outcome == "screen-changed" and answer.detail == gs.NO_WINDOW


def tab_of(window, *, beside=None, right=None, now=NOW):
    rows = frame(window=window, beside=beside, right=right)
    return gs.parse_tab(proc.plain_text(draw(rows)), now=now)


def with_rows(*changes):
    rows = list(TAB)
    for index, text in changes:
        rows[index] = text
    return rows


@pytest.mark.parametrize("reset", ["January 7, 06:00", "January 7, 6:00", "Jan 07, 6:00am",
                                   "Jan 7,  6:00am", "Wed Jan 7 06:00", "January 7, 6:00 AM"])
def test_each_reset_form(reset):
    tab = tab_of(with_rows((5, f"  Resets: {reset}")))
    assert tab.outcome == "ok"
    shown = time.localtime(tab.resets_at)
    assert (shown.tm_mon, shown.tm_mday, shown.tm_hour) == (1, 7, 6)


def test_a_december_read_of_a_january_reset_lands_next_year():
    year = time.localtime().tm_year
    now = time.mktime((year, 12, 31, 12, 0, 0, 0, 0, -1))
    tab = tab_of(with_rows((5, "  Resets: January 2, 06:00")), now=now)
    assert tab.outcome == "ok" and time.localtime(tab.resets_at).tm_year == year + 1


@pytest.mark.parametrize("change, outcome", [
    ((2, "  Monthly limit (plan)"), "no-weekly"),
    ((4, "  ████░░  42%  13%"), "unread"),
    ((5, "  Window ends soon"), "unread"),
    ((5, "  Resets: next week"), "unread"),
    ((4, "  ████░░  (77%)"), "unread"),
    ((4, "  ████░░  [77%]"), "unread"),
])
def test_a_tab_short_of_a_full_match_gives_no_number(change, outcome):
    tab = tab_of(with_rows(change))
    assert tab.outcome == outcome and tab.used_percent is None


def test_a_plan_name_with_a_percent_is_never_the_figure():
    for plan in ("(Pro 50%)", "[Pro 50%]"):
        tab = tab_of(with_rows((2, f"  Weekly limit {plan}")))
        assert tab.outcome == "ok" and tab.used_percent == 42.0


def test_a_reset_past_a_week_is_unread():
    tab = tab_of(TAB, now=NOW - 7 * 86_400)
    assert tab.outcome == "unread"


def test_a_percent_beside_the_window_is_never_read():
    tab = tab_of(with_rows((4, "  ████░░  no figure")), beside=4)
    assert tab.outcome == "unread"
    assert tab_of(TAB, beside=4).used_percent == 42.0


def test_a_row_missing_its_right_border_is_unread():
    assert tab_of(TAB, right=3).outcome == "unread"


def test_another_limit_line_gives_the_note():
    rows = list(TAB)
    rows[6] = "  Monthly limit (plan)"
    tab = tab_of(rows)
    assert tab.outcome == "ok" and tab.other_limit


@pytest.mark.parametrize("out, code, outcome", [
    (b"No background service processes found.\r\n", 0, None),
    (b"PID 1234 (Reachable) -- /example/.grok/leader.sock\n", 0, "grok-service"),
    (b"PID ? (Stale) -- ?\r\nPID 99 (Reachable) -- /example/b.sock\r\n", 0, "grok-service"),
    (b"error: registry unreadable\n", 0, "service-unknown"),
    (b"usage: grok leader <command>\n", 0, "service-unknown"),
    (b"PID 1234 (Reachable) -- /example/a.sock\nsomething new\n", 0, "service-unknown"),
    (b"No background service processes found.\n", 1, "service-unknown"),
    (b"", 0, "service-unknown"),
    (b"No background service processes found.\nPID 9 (Reachable) -- /x\n", 0, "service-unknown"),
    (b"No running background service processes found.\n", 0, "service-unknown"),
])
def test_the_service_check(out, code, outcome):
    seen = []

    def captured(argv, timeout_s):
        seen.append((argv, timeout_s))
        return subprocess.CompletedProcess(argv, code, out, b"")

    assert gs.service_check("grok", captured) == outcome
    assert seen == [(["grok", "leader", "list"], 5.0)]


@pytest.mark.parametrize("exc", [subprocess.TimeoutExpired(["grok"], 5), OSError("no")])
def test_the_service_check_fails_safe(exc):
    def captured(argv, timeout_s):
        raise exc

    assert gs.service_check("grok", captured) == "service-unknown"


def test_a_skip_starts_no_terminal_run():
    def busy(argv, timeout_s):
        return subprocess.CompletedProcess(argv, 0, b"PID 77 (Reachable) -- /tmp/x.sock\n", b"")

    answer, fake = play(READY, HAPPY, captured=busy)
    assert answer.outcome == "grok-service" and fake.calls == [] and fake.typed == []


# --- through the runner ---------------------------------------------------------------

@pytest.fixture
def runner(monkeypatch, tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("grok", "grok.exe"):
        (bin_dir / name).write_text("", encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    calls = []
    script = {"leader": gs.NO_SERVICE.encode(), "version": b"grok 1.0.92 (abc) [stable]\n"}

    def run(argv, *, timeout_s, env=None, cwd=None, leave_tree=False, on_start=None,
            **kw):
        if kw.get("terminal"):
            return fake(argv, timeout_s=timeout_s, env=env, cwd=cwd, on_start=on_start,
                        **kw)
        calls.append({"argv": list(argv), "env": env, "cwd": cwd, "timeout_s": timeout_s})
        out = script["version"] if argv[1] == "--version" else script["leader"]
        return subprocess.CompletedProcess(argv, 0, out, b"")

    clock = Clock()
    fake = FakeTerminal(READY, HAPPY, clock=clock)
    monkeypatch.setattr(proc, "run", run)
    monkeypatch.setattr(proc, "terminal_here", lambda: None)
    monkeypatch.setattr(gs.time, "monotonic", clock)
    grok_home = tmp_path / "grok-home"
    grok_home.mkdir()
    (grok_home / gs.SIGN_IN_FILE).write_text("made up", encoding="utf-8")
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("GROK_HOME", str(grok_home))
    for name in gs.KEY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    env = dict(os.environ)  # the fence's homes, which Windows places the store by
    return {"calls": calls, "fake": fake, "script": script, "env": env}


def run_reader(runner):
    return limit_commands.read_one(limit_commands.GROK_READER, usage_account_id="grok",
                                   source_root="/example/grok", now=NOW, days=8,
                                   env=runner["env"])


def test_the_runner_stores_the_screen_reading(runner):
    result = run_reader(runner)
    assert result.outcome == "ok" and result.added == 1 and result.exit_code is None
    assert [c["argv"][1:] for c in runner["calls"]] == [["--version"], ["leader", "list"]]
    for call in [*runner["calls"], *runner["fake"].calls]:
        assert call["env"]["GROK_DISABLE_AUTOUPDATER"] == "1"
        assert call["env"]["GROK_FOLDER_TRUST"] == "0"
        assert call["env"]["TERM"] == "xterm-256color"
        assert call["cwd"] == limit_commands.commands_dir(runner["env"])
    assert runner["calls"][1]["timeout_s"] == 5.0
    conn = readings.open_store(runner["env"])
    try:
        stored = conn.execute("SELECT * FROM readings").fetchall()
    finally:
        conn.close()
    assert len(stored) == 1 and "plan" not in repr(stored).lower() + repr(result).lower()


def test_the_runner_skips_while_a_service_runs(runner):
    runner["script"]["leader"] = b"PID 4242 (Reachable) -- /tmp/x.sock\n"
    result = run_reader(runner)
    assert result.outcome == "grok-service" and runner["fake"].calls == []
    assert "grok leader list" in result.reason and "4242" not in result.reason


def test_no_terminal_starts_nothing(runner, monkeypatch):
    monkeypatch.setattr(proc, "terminal_here", lambda: "no pseudo-terminals here")
    result = run_reader(runner)
    assert result.outcome == "no-terminal" and runner["calls"] == []
    assert result.reason.endswith("needs a private terminal: no pseudo-terminals here")


def test_too_old_names_the_minimum(runner):
    runner["script"]["version"] = b"grok 1.0.91\n"
    result = run_reader(runner)
    assert result.outcome == "too-old" and "1.0.91 is older than 1.0.92" in result.reason
    assert [c["argv"][1:] for c in runner["calls"]] == [["--version"]]


def test_the_screen_changed_reason_names_its_detail(runner):
    runner["fake"].moves = moves((READY, "/usage", frame(box="usage")))
    result = run_reader(runner)
    assert result.reason == ("Grok's usage screen did not look as Moxi expects (no /usage "
                             "entry); a Grok update may have changed it")


def test_every_outcome_has_its_own_words():
    for outcome in ("exited", "grok-service", "no-weekly", "not-finished", "not-ready",
                    "not-signed-in", "not-started", "other-account", "service-unknown", "unread", "unsupported"):
        words = limit_commands.reason_for(limit_commands.GROK_READER, outcome, env={})
        assert words != outcome and "{" not in words


def test_the_switch_off_starts_nothing(runner, monkeypatch):
    monkeypatch.setattr(limit_commands, "READERS", (limit_commands.GROK_READER,))
    monkeypatch.setattr(limits_mod, "_is_process_root", lambda account, env: True)
    from moxi_usage import settings as settings_mod

    real = settings_mod.current

    class Off:
        def __init__(self, inner):
            self.inner = inner

        def __getitem__(self, key):
            return False if key == "limits.pull_grok" else self.inner[key]

        def __getattr__(self, name):
            return getattr(self.inner, name)

    def current(env=None):
        return Off(real(env))

    monkeypatch.setattr(settings_mod, "current", current)
    result = limits_mod.limits(harness="grok", now=NOW, env=runner["env"])
    assert runner["calls"] == [] and runner["fake"].calls == []
    row = next(r for r in result.rows if r.harness == "grok")
    assert "limits.pull_grok" in (row.reason or row.note or "")


def test_the_claim_and_hold_through_the_runner(runner, monkeypatch):
    monkeypatch.setattr(limit_commands, "READERS", (limit_commands.GROK_READER,))
    monkeypatch.setattr(limits_mod, "_is_process_root", lambda account, env: True)
    first = limits_mod.limits(harness="grok", now=NOW, env=runner["env"])
    row = next(r for r in first.rows if r.harness == "grok")
    assert row.used_percent == 42.0
    limits_mod.limits(harness="grok", now=NOW + 60, env=runner["env"])
    assert len(runner["fake"].calls) == 1


# --- signed in or not -----------------------------------------------------------------

@pytest.mark.parametrize("variable", ["HOME", "USERPROFILE"])
def test_the_sign_in_file_counts_in_groks_own_home(variable, tmp_path, monkeypatch):
    from moxi import paths

    monkeypatch.setattr(paths, "_WINDOWS", variable == "USERPROFILE")
    home, moved = tmp_path / "home", tmp_path / "moved"
    (home / ".grok").mkdir(parents=True)
    moved.mkdir()
    env = {variable: str(home)}
    assert not gs.has_sign_in(env, tmp_path)
    (home / ".grok" / gs.SIGN_IN_FILE).write_text("", encoding="utf-8")
    assert gs.has_sign_in(env, tmp_path)
    assert not gs.has_sign_in({**env, "GROK_HOME": str(moved)}, tmp_path)
    (moved / gs.SIGN_IN_FILE).write_text("", encoding="utf-8")
    assert gs.has_sign_in({**env, "GROK_HOME": str(moved)}, tmp_path)
    assert gs.has_sign_in({**env, "GROK_HOME": "moved"}, tmp_path)


@pytest.mark.parametrize("name", gs.KEY_VARIABLES)
def test_an_api_key_counts_and_an_empty_one_does_not(name, tmp_path):
    env = {"HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    assert gs.has_sign_in({**env, name: TOKEN}, tmp_path)
    assert not gs.has_sign_in({**env, name: ""}, tmp_path)


def test_the_sign_in_file_is_never_opened(runner, monkeypatch):
    import builtins
    import io

    opened = []
    for owner, name in ((builtins, "open"), (io, "open"), (os, "open")):
        real = getattr(owner, name)

        def watched(path, *args, _real=real, **kw):
            opened.append(str(path))
            return _real(path, *args, **kw)

        monkeypatch.setattr(owner, name, watched)
    assert run_reader(runner).outcome == "ok"
    assert not [path for path in opened if path.endswith(gs.SIGN_IN_FILE)]


@pytest.fixture
def only_grok(runner, monkeypatch):
    """The runner fixture, with Grok's row the only one `limits` reads."""
    monkeypatch.setattr(limit_commands, "READERS", (limit_commands.GROK_READER,))
    monkeypatch.setattr(limits_mod, "_is_process_root", lambda account, env: True)
    return runner


def grok_row(runner, now):
    found = limits_mod.limits(harness="grok", now=now, env=runner["env"])
    return next(row for row in found.rows if row.harness == "grok")


def attempt(runner):
    conn = readings.open_store(runner["env"])
    try:
        return conn.execute("SELECT outcome FROM command_reads").fetchall()
    finally:
        conn.close()


def test_a_signed_out_grok_is_never_started_and_the_row_keeps_its_figures(
        only_grok, tmp_path):
    assert grok_row(only_grok, NOW).used_percent == 42.0
    only_grok["calls"].clear()
    only_grok["fake"].calls.clear()
    (tmp_path / "grok-home" / gs.SIGN_IN_FILE).unlink()
    row = grok_row(only_grok, NOW + 3700)
    assert only_grok["calls"] == [] and only_grok["fake"].calls == []
    assert row.used_percent == 42.0 and "Grok isn't signed in" in row.note
    assert attempt(only_grok) == [("not-signed-in",)]


# --- a read that outlasts its caller --------------------------------------------------

def test_a_read_that_never_gets_ready_has_an_outcome_before_it_ends(only_grok, monkeypatch):
    blank = [""] * HEIGHT
    only_grok["fake"].start = blank
    waiting, leave = threading.Event(), threading.Event()
    real = proc.run

    def run(argv, **kw):
        if kw.get("terminal"):
            waiting.set()
            assert leave.wait(30)
        return real(argv, **kw)

    monkeypatch.setattr(proc, "run", run)
    asker = threading.Thread(target=grok_row, args=(only_grok, NOW), daemon=True)
    asker.start()
    try:
        assert waiting.wait(30)
        # what the store holds if the asking process ends here
        assert attempt(only_grok) == [("not-finished",)]
        row = grok_row(only_grok, NOW + 10)
        assert "has not finished" in row.reason
    finally:
        leave.set()
        asker.join(30)
    assert not asker.is_alive()
    assert attempt(only_grok) == [("not-ready",)]
    reason = grok_row(only_grok, NOW + 20).reason
    assert "did not show its dispatch box" in reason
    assert "whether to trust the folder" in reason


# --- nothing of the screen leaves ------------------------------------------------------

SECRET_TAB = [*TAB[:2], f"  Weekly limit ({EMAIL} {TOKEN})", *TAB[3:6],
              f"  {EMAIL} {TOKEN}", TAB[7]]


def secret_screens(tab, *, box="/usage"):
    """The whole run with the email and token in a session row of every screen, and in
    `tab`."""
    listed, closed = frame(agents=True), frame(agents=True)
    menu = frame(agents=True, box=box, menu=MENU)
    window = frame(agents=True, window=tab)
    return listed, moves((listed, "\t", listed), (listed, "/usage", menu),
                         (menu, "\r", window), (window, "\x1b", closed),
                         (closed, "\x03", EXIT))


def everything_said(runner, capsys, caplog):
    """What one read gives out: the text and `--json` of `moxi usage limits`, every log
    record with its exception, and the readings store's files."""
    caplog.set_level(logging.DEBUG)
    assert cli.main(["limits", "--harness", "grok"]) == 0
    assert cli.main(["limits", "--harness", "grok", "--json"]) == 0
    shown = capsys.readouterr()
    formatter = logging.Formatter("%(name)s %(message)s")
    records = [formatter.format(record) + repr(record.__dict__) for record in caplog.records]
    path = readings.path()
    files = [item.read_bytes().decode("utf-8", "replace")
             for item in path.parent.glob(path.name + "*")]
    conn = readings.open_store()
    try:
        tables = [repr(conn.execute(f"SELECT * FROM {name}").fetchall())
                  for name in ("readings", "command_reads")]
    finally:
        conn.close()
    assert "grok" in shown.out and "grok" in tables[1] and files
    return {"text and json": shown.out + shown.err, "log": "".join(records),
            "store files": "".join(files), "tables": "".join(tables)}


def assert_nothing_leaked(said):
    for where, text in said.items():
        for secret in (EMAIL, TOKEN):
            assert secret not in text, f"the screen's text reached the {where}"


@pytest.mark.parametrize("case, outcome", [
    ("read", "ok"), ("unread", "unread"), ("no weekly", "no-weekly"),
    ("box", "screen-changed"), ("service", "grok-service"),
    ("unknown service", "service-unknown"), ("raises", "unsupported"),
])
def test_no_screen_text_leaves_the_read(only_grok, monkeypatch, capsys, caplog, case, outcome):
    monkeypatch.setattr(time, "time", lambda: NOW)
    tab = {"unread": with_rows((4, f"  {EMAIL} {TOKEN}")),
           "no weekly": with_rows((2, f"  {EMAIL} {TOKEN}"))}.get(case, SECRET_TAB)
    box = f"{EMAIL} {TOKEN}" if case == "box" else "/usage"
    fake = only_grok["fake"]
    fake.start, fake.moves = secret_screens(tab, box=box)
    if case == "service":
        only_grok["script"]["leader"] = f"PID 7 (Reachable) -- /{EMAIL}/{TOKEN}".encode()
    elif case == "unknown service":
        only_grok["script"]["leader"] = f"{EMAIL} {TOKEN}".encode()
    elif case == "raises":
        def fail(text, *, now):
            raise RuntimeError(text)

        monkeypatch.setattr(gs, "parse_tab", fail)
    said = everything_said(only_grok, capsys, caplog)
    assert attempt({"env": None}) == [(outcome,)]
    if "service" not in case:  # both were on the screens the reader was shown
        assert EMAIL in fake.shown[0] and TOKEN in fake.shown[0]
        inside = [line for text in fake.shown for line in text.split("\n")
                  if "│" in line and EMAIL in line and TOKEN in line]
        assert inside
    assert_nothing_leaked(said)


@pytest.mark.parametrize("way", ["detail", "note", "log", "exception", "reading"])
def test_the_privacy_check_fails_on_a_reader_that_leaks(
        only_grok, monkeypatch, capsys, caplog, way):
    monkeypatch.setattr(time, "time", lambda: NOW)
    fake = only_grok["fake"]
    fake.start, fake.moves = secret_screens(SECRET_TAB)

    def leaky(program, **kw):
        answer = gs.read(program, **kw)
        screen = fake.shown[0]
        if way == "detail":
            return dataclasses.replace(answer, outcome="screen-changed", detail=screen)
        if way == "note":
            return dataclasses.replace(answer, notes=(screen,))
        if way == "reading":
            return dataclasses.replace(answer,
                                       reading=answer.reading._replace(plan_type=screen))
        log = logging.getLogger("moxi.usage")
        if way == "log":
            log.info("read %s", screen)
        else:
            try:
                raise RuntimeError(screen)
            except RuntimeError:
                log.exception("the read failed")
        return answer

    monkeypatch.setattr(limit_commands, "READERS", (
        dataclasses.replace(limit_commands.GROK_READER, terminal=leaky),))
    with pytest.raises(AssertionError, match="the screen's text reached the"):
        assert_nothing_leaked(everything_said(only_grok, capsys, caplog))
