"""Detection: a user's own status line run once with marked input, and what it shows.

Every old line here is a made-up script in the test's tmp, and the throwaway folder is
made in the test's tmp too and checked gone after each run.
"""

from __future__ import annotations

import json
import os
import random
import shlex
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from moxi import git, proc
from moxi_dev.testing import PROC_WAIT_S
from moxi_statusline import detect, offers, shell

SEGMENTS = ["cache", "usage"]
DEFAULT = ["dir", "branch", "model", "effort", "context", "usage", "cache"]

#: Prints every piece on two rows, with colours, labels and separators, in UTF-8 (a pipe's
#: own encoding on Windows can't write the separator).
ALL = r"""
import json, os, subprocess, sys
sys.stdout.reconfigure(encoding="utf-8")
d = json.load(sys.stdin)
try:  # no branch where git isn't on PATH
    b = subprocess.run(["git", "branch", "--show-current"], capture_output=True,
                       text=True).stdout.strip()
except OSError:
    b = ""
r = d["rate_limits"]
print(f"\033[34m{d['workspace']['current_dir']}\033[0m │ {b} │ "
      f"{d['model']['display_name']} {d['effort']['level']} │ "
      f"ctx:{d['context_window']['used_percentage']}% │ "
      f"5h:{r['five_hour']['used_percentage']}% 7d:{r['seven_day']['used_percentage']}%")
print(f"#{d['session_id'][:8]} │ {os.path.basename(d['transcript_path'])} │ "
      f"+{d['cost']['total_lines_added']}/-{d['cost']['total_lines_removed']} "
      f"${d['cost']['total_cost_usd']:.2f}")
"""


class Scripted(detect.Draw):
    """Draws that come from a queue first: `letters` in turn, `numbers` by range."""

    def __init__(self, letters=(), numbers=None):
        super().__init__(random.Random(1234))
        self.queue = list(letters)
        self.numbers = {k: list(v) for k, v in (numbers or {}).items()}
        self.letter_calls = 0
        self.number_calls = []

    def letters(self, n):
        self.letter_calls += 1
        if self.queue:
            text = self.queue.pop(0)
            assert len(text) == n
            return text
        return super().letters(n)

    def number(self, low, high):
        queued = self.numbers.get((low, high))
        if queued:
            value = queued.pop(0)
            self.number_calls.append((low, high, value))
            return value
        value = super().number(low, high)
        self.number_calls.append((low, high, value))
        return value


@pytest.fixture
def throwaway(tmp_path) -> Path:
    """Where detection makes its throwaway folder; checked empty after the test."""
    where = tmp_path / "throwaway"
    where.mkdir()
    yield where
    assert list(where.iterdir()) == [], "the throwaway folder was left behind"


@pytest.fixture
def line(tmp_path):
    """Write a made-up old line as a Python script; returns the command that runs it."""
    lines_dir = tmp_path / "lines"
    lines_dir.mkdir()

    def make(body: str, name: str = "line.py") -> str:
        path = lines_dir / name
        path.write_text(textwrap.dedent(body), encoding="utf-8")
        return f"{shlex.quote(sys.executable)} {shlex.quote(str(path))}"

    return make


def run(command, throwaway, **kw) -> detect.Detection:
    return detect.detect(command, tmp=str(throwaway), **kw)


# -- what the line shows -----------------------------------------------------------------

def test_all_markers_on_two_rows(line, throwaway):
    found = run(line(ALL), throwaway)
    assert found.problem is None
    assert found.rows() == [["dir", "branch", "model", "effort", "context", "limits"],
                            ["session", "transcript", "lines", "cost"]]
    assert found.also == "│ │ │ ctx:% │ 5h:% 7d:% | # │ │ +/- $"
    show, added, needs = offers.preset(found, SEGMENTS, DEFAULT)
    assert show == ["dir", "branch", "model", "effort", "context", "usage", "cache", "row",
                    "session", "transcript", "lines", "cost"]
    assert added == ["cache"] and not needs


def test_colours_and_an_osc8_link_are_stripped(line, throwaway):
    found = run(line(r"""
        import json, os, sys
        d = json.load(sys.stdin)
        cwd = d["cwd"]
        print(f"\033]8;;file://{cwd}\033\\{os.path.basename(cwd)}\033]8;;\033\\ "
              f"\033[1;38;5;208m{d['model']['id']}\033[0m "
              f"\033[33mctx:{d['context_window']['used_percentage']}%\033[m")
    """), throwaway)
    assert found.pieces() == ["dir", "model", "context"]
    assert found.also == "ctx:%"
    assert offers.preset(found, SEGMENTS, DEFAULT)[0] == ["dir", "model", "context",
                                                          "usage", "cache"]


def test_extra_text_is_shown_as_it_is(line, throwaway):
    found = run(line("""
        import json, sys
        sys.stdout.reconfigure(encoding="utf-8")
        d = json.load(sys.stdin)
        print(f"up 3d │ {d['model']['display_name']}")
    """), throwaway)
    assert found.pieces() == ["model"]
    assert found.also == "up 3d │"


def test_a_line_that_shows_only_the_dir_finds_dir_alone(line, throwaway):
    found = run(line("""
        import os
        print(os.getcwd())
    """), throwaway)
    assert found.pieces() == ["dir"]
    assert found.also is None
    assert offers.preset(found, SEGMENTS, DEFAULT)[0] == ["dir", "usage", "cache"]


#: Prints every drawn number inside a longer token, slash-separated, so no part is a
#: piece's whole marker: each two-digit number sits in a word, before digits, between
#: underscores, after a digit and a dot, and before a dot; each lines number after a
#: digit, before a zero, after a letter and before a dot; the cost after a digit and
#: before a digit.
TOKEN_DIGITS = """
    import json, sys
    d = json.load(sys.stdin)
    r = d["rate_limits"]
    c = d["cost"]
    numbers = [d["context_window"]["used_percentage"],
               r["five_hour"]["used_percentage"], r["seven_day"]["used_percentage"]]
    parts = []
    for n in numbers:
        parts += [f"a{n}f", f"141{n}", f"_{n}_", f"1.{n}", f"{n}.5"]
    for n in (c["total_lines_added"], c["total_lines_removed"]):
        parts += [f"9{n}", f"{n}0", f"x{n}", f"{n}.0"]
    parts += [f"1{c['total_cost_usd']}", f"{c['total_cost_usd']}5"]
    print("/x/" + "/".join(parts))
"""


def test_digits_inside_a_longer_token_find_no_number(line, throwaway):
    found = run(line(TOKEN_DIGITS), throwaway)
    assert found.problem is None
    assert found.pieces() == []
    assert offers.preset(found, SEGMENTS, DEFAULT)[0] is None


def test_digits_inside_a_longer_token_find_no_number_when_the_draws_collide(
        line, throwaway, monkeypatch):
    # The held clock's own numbers are read from `clock_numbers`, so the forced values
    # sit outside them in every zone: a two-digit value the clock never shows, whose
    # cost text is no H.MM time and whose 41-prefixed form is no clock four-digit.
    # Made from inside the throwaway folder, the root is `./<letters>`: no pytest temp
    # folder's number (`pytest-12`) can match a forced value and draw again.
    monkeypatch.chdir(throwaway)
    held = _held(2030, 3, 4, 9, 15, 0)
    two, four, hm = detect.clock_numbers(held, held + 60)
    forced = [value for value in range(11, 50)
              if value not in two and value % 10
              and f"8.{value:02d}" not in hm and 4100 + value not in four]
    cost_two, lines_two, other_two = forced[0], forced[1], forced[2]
    added = 4100 + lines_two
    removed = next(value for value in range(1000, 10000)
                   if value not in four and value != added)
    draw = Scripted(numbers={(11, 49): [cost_two, lines_two, other_two],
                             (1000, 9999): [added, removed],
                             (2, 9): [8], (1, 99): [cost_two]})
    found = detect.detect(line(TOKEN_DIGITS), tmp=".", now=lambda: held, draw=draw)
    assert found.problem is None
    assert found.pieces() == []
    # The forced draws were taken, not skipped as clock numbers: every queued value
    # was drawn once, in plan order, so the cost is 8.<cost_two> and lines added is
    # 41<lines_two>, and both collided parts stood in the line.
    assert draw.number_calls == [(11, 49, cost_two), (11, 49, lines_two),
                                 (11, 49, other_two), (1000, 9999, added),
                                 (1000, 9999, removed), (2, 9, 8),
                                 (1, 99, cost_two)]
    assert all(not queued for queued in draw.numbers.values())


def _held(year, month, day, hour, minute, second) -> float:
    return time.mktime((year, month, day, hour, minute, second, 0, 0, -1))


def test_the_resets_clock_time_finds_no_limit(line, throwaway):
    # The limits reset 60 s after the input is built, at 13:37:42 local time; the draws
    # offer those numbers first, and each is skipped.
    held = _held(2030, 3, 4, 13, 36, 42)
    resets = time.localtime(held + 60)
    assert (resets.tm_hour, resets.tm_min, resets.tm_sec) == (13, 37, 42)
    draw = Scripted(numbers={(11, 49): [37, 42, 13, 37, 42, 13]})
    found = run(line("""
        import json, sys, time
        d = json.load(sys.stdin)
        at = d["rate_limits"]["five_hour"]["resets_at"]
        for t in (time.localtime(at), time.gmtime(at)):
            print(f"resets {t.tm_hour:02d}:{t.tm_min:02d}:{t.tm_sec:02d} "
                  f"{t.tm_hour % 12 or 12}:{t.tm_min:02d}")
    """), throwaway, now=lambda: held, draw=draw)
    assert found.problem is None
    assert "limits" not in found.pieces() and "context" not in found.pieces()
    assert found.pieces() == []


def test_the_date_and_hhmm_with_a_held_clock_find_no_lines(line, throwaway):
    held = _held(2030, 3, 4, 14, 52, 30)
    draw = Scripted(numbers={(1000, 9999): [2030, 1452, 1452, 2030]})
    found = run(line("""
        import json, sys, time
        d = json.load(sys.stdin)
        t = time.localtime(d["rate_limits"]["five_hour"]["resets_at"] - 60)
        print(f"{t.tm_year}-{t.tm_mon:02d}-{t.tm_mday:02d} {t.tm_hour:02d}{t.tm_min:02d} "
              f"{t.tm_min:02d}{t.tm_sec:02d} {t.tm_mon:02d}{t.tm_mday:02d}")
    """), throwaway, now=lambda: held, draw=draw)
    assert found.problem is None
    assert found.pieces() == []


def test_a_two_digit_year_with_a_held_clock_finds_no_context(line, throwaway):
    # 8 November 2026: the year's 26 is no other clock number then, and the draw offers
    # it first.
    held = _held(2026, 11, 8, 14, 52, 30)
    draw = Scripted(numbers={(11, 49): [26]})
    found = run(line("""
        import json, sys, time
        d = json.load(sys.stdin)
        t = time.localtime(d["rate_limits"]["five_hour"]["resets_at"] - 60)
        print(time.strftime("%d/%m/%y", t))
    """), throwaway, now=lambda: held, draw=draw)
    assert found.problem is None
    assert found.pieces() == []


def test_the_cost_skips_an_hmm_time_with_a_held_clock(line, throwaway):
    # 14:52 is 2.52 on a twelve-hour clock; the draw offers $2.52 first.
    held = _held(2030, 3, 4, 14, 52, 30)
    draw = Scripted(numbers={(2, 9): [2, 3], (1, 99): [52, 47]})
    found = run(line("""
        import json, sys, time
        d = json.load(sys.stdin)
        t = time.localtime(d["rate_limits"]["five_hour"]["resets_at"] - 60)
        print(f"{t.tm_hour % 12 or 12}.{t.tm_min:02d}")
    """), throwaway, now=lambda: held, draw=draw)
    assert found.problem is None
    assert found.pieces() == []


def test_clock_numbers_hold_the_year_and_both_day_orders():
    # 25 November 2037, 14:52:18: 37 is the year alone, 1125 the month and day alone,
    # and 2511 the day and month alone.
    held = _held(2037, 11, 25, 14, 52, 18)
    two, four, _ = detect.clock_numbers(held, held + 60)
    assert 37 in two
    assert 1125 in four
    assert 2511 in four


def test_clock_numbers_cover_the_span_and_the_resets_in_both_zones():
    held = _held(2030, 3, 4, 14, 52, 30)
    two, four, hm = detect.clock_numbers(held, held + 60)
    for when in (time.localtime(held), time.gmtime(held), time.localtime(held + 10),
                 time.localtime(held + 60)):
        assert {when.tm_min, when.tm_sec, when.tm_hour, when.tm_mday, when.tm_mon,
                when.tm_year % 100} <= two
        assert when.tm_hour * 100 + when.tm_min in four
        assert when.tm_min * 100 + when.tm_sec in four
    assert {1900, 2026, 2100} <= four and 1899 not in four
    assert "2.52" in hm and "14.52" in hm


# -- runs that detect nothing ------------------------------------------------------------

def _gone(pid_file: Path) -> bool:
    """Whether the process whose pid the line wrote to `pid_file` has ended."""
    ident = proc.identity(int(pid_file.read_text()))
    deadline = time.monotonic() + PROC_WAIT_S
    while ident is not None and proc.alive(ident) and time.monotonic() < deadline:
        time.sleep(0.02)
    return ident is None or not proc.alive(ident)


def test_a_line_that_sleeps_past_the_limit_is_killed(line, throwaway, tmp_path):
    # The line starts a child that sleeps and waits for it; the child's pid is its own,
    # the one the system knows, whatever shell ran the line.
    pid_file = tmp_path / "pid"
    start = time.monotonic()
    found = run(line(f"""
        import subprocess, sys
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        with open({str(pid_file)!r}, "w") as fh:
            fh.write(str(child.pid))
        child.wait()
    """), throwaway, limit=3.0)
    assert time.monotonic() - start < 10
    assert found.pieces() == [] and "didn't finish within 3 s" in found.problem
    assert _gone(pid_file), "the line's process outlived the run"


def test_what_a_line_leaves_running_is_killed_when_it_exits(line, throwaway, tmp_path):
    # The line exits at once and leaves a child that would write a second later. The
    # child holds no pipe, so the run ends with the line.
    late, pid_file = tmp_path / "late", tmp_path / "pid"
    found = run(line(f"""
        import subprocess, sys
        child = subprocess.Popen(
            [sys.executable, "-c",
             "import time; time.sleep(1); open({str(late)!r}, 'w').write('x')"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open({str(pid_file)!r}, "w") as fh:
            fh.write(str(child.pid))
        print("hello")
    """), throwaway)
    assert found.problem is None
    assert _gone(pid_file), "what the line left running outlived the run"
    assert not late.exists()


def test_a_non_zero_exit_detects_nothing(throwaway):
    found = run("echo /x; exit 3", throwaway)
    assert found.pieces() == [] and found.problem == (
        "Your status line exited with code 3, so nothing was detected.")


@pytest.mark.parametrize("command", ["true", r"printf '\033[0m\n'"])
def test_a_line_that_prints_nothing_detects_nothing(command, throwaway):
    found = run(command, throwaway)
    assert found.pieces() == [] and found.problem == (
        "Your status line printed nothing, so nothing was detected.")


def test_writes_under_home_land_in_the_throwaway_dir(line, throwaway, tmp_path):
    seen = tmp_path / "seen.json"
    found = run(line(f"""
        import json, os, sys
        d = json.load(sys.stdin)
        home = os.environ["HOME"]
        os.makedirs(os.path.join(home, ".cache", "line"), exist_ok=True)
        with open(os.path.join(home, ".cache", "line", "last.json"), "w") as f:
            json.dump(d, f)
        with open({str(seen)!r}, "w") as f:
            json.dump({{"home": home, "env": dict(os.environ)}}, f)
        print(d["model"]["display_name"])
    """), throwaway)
    assert found.pieces() == ["model"]
    record = json.loads(seen.read_text())
    assert record["home"].startswith(str(throwaway) + os.sep)
    assert not os.path.exists(record["home"])
    assert not (Path(os.environ["HOME"]) / ".cache" / "line").exists()
    names = record["env"]
    assert "CLAUDE_CONFIG_DIR" not in names
    # The core's start mark is the one Moxi variable the run carries. A suite run in one
    # process also hands down the real places its test fence watches; a worker doesn't.
    carried = {n for n in names if n.upper().startswith("MOXI_")}
    assert carried - {"MOXI_REAL_PLACES"} == {"MOXI_STARTED_BY"}
    assert [n for n in names if n.startswith("XDG_") and n.endswith("_HOME")] == []


def test_a_command_naming_home_is_found(throwaway):
    script = Path(os.environ["HOME"]) / "my line.py"
    script.write_text(ALL, encoding="utf-8")
    found = run(f"{shlex.quote(sys.executable)} ~/'my line.py'", throwaway)
    assert found.problem is None and "model" in found.pieces()
    found = run(f'{shlex.quote(sys.executable)} "$HOME/my line.py"', throwaway)
    assert "model" in found.pieces()


#: A home whose name a shell would split or read: a space, a quote and a dollar.
ODD_HOME = "First O'Last $x"


def _odd_home(tmp_path) -> tuple[Path, dict[str, str]]:
    """A home named `ODD_HOME` holding the line script, and an environment that places it."""
    home = tmp_path / ODD_HOME
    home.mkdir()
    (home / "my line.py").write_text(ALL, encoding="utf-8")
    return home, dict(os.environ, HOME=str(home), USERPROFILE=str(home))


@pytest.mark.parametrize("command", ["{exe} ~/'my line.py'", '{exe} "$HOME/my line.py"',
                                     "{exe} '${{HOME}}/my line.py'", "{exe} ~/my\\ line.py"])
def test_a_home_with_a_space_is_found(throwaway, tmp_path, command):
    _home, env = _odd_home(tmp_path)
    if shell.find(env).kind == "powershell":
        pytest.skip("Windows without Git Bash: PowerShell's forms are tested below")
    found = run(command.format(exe=shlex.quote(sys.executable)), throwaway, env=env)
    assert found.problem is None and "model" in found.pieces()


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell runs a line only on Windows")
@pytest.mark.parametrize("command", ["& {exe} ~/'my line.py'", '& {exe} "$HOME/my line.py"',
                                     "& {exe} $HOME/'my line.py'"])
def test_a_home_with_a_space_is_found_under_powershell(throwaway, tmp_path, command):
    _home, env = _odd_home(tmp_path)
    env.pop(shell.GIT_BASH_PATH_ENV, None)
    env["PATH"] = os.pathsep.join(
        part for part in env["PATH"].split(os.pathsep)
        if part and shutil.which("git", path=part) is None)
    assert shell.find(env).kind == "powershell"
    exe = "'" + sys.executable.replace("'", "''") + "'"
    found = run(command.format(exe=exe), throwaway, env=env)
    assert found.problem is None and "model" in found.pieces()


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="no git")


def _said(repo_dir: Path, *args: str) -> str:
    answer = git.run(repo_dir, *args)
    assert answer.ok, answer.said
    return answer.line


@needs_git
def test_the_repository_is_made_in_its_place_whatever_git_dir_names(tmp_path):
    env = dict(os.environ, HOME=str(tmp_path))
    here, other = tmp_path / "here", tmp_path / "other"
    here.mkdir()
    other.mkdir()
    assert detect._git(str(other), "otherone", env)
    named = dict(env, GIT_DIR=str(other / ".git"), GIT_WORK_TREE=str(other))
    assert detect._git(str(here), "branchqq", named)
    assert _said(here, "symbolic-ref", "--short", "HEAD") == "branchqq"
    assert _said(other, "symbolic-ref", "--short", "HEAD") == "otherone"


@needs_git
def test_git_is_the_one_found_on_the_path_it_is_given(tmp_path, monkeypatch):
    seen = []

    def run(argv, **options):
        seen.append((argv, options))
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(proc, "run", run)
    env = dict(os.environ)
    assert detect._git(str(tmp_path), "branchqq", env)
    [(argv, options)] = seen
    assert argv[0] == os.path.abspath(shutil.which("git", path=env["PATH"]))
    assert argv[1:] == ["-C", str(tmp_path), "init", "-q", "-b", "branchqq"]
    assert options["timeout_s"] == detect.LIMIT and options["grace_s"] == 0
    assert not detect._git(str(tmp_path), "branchqq", dict(env, PATH=str(tmp_path)))
    assert len(seen) == 1


@needs_git
@pytest.mark.parametrize("end", [subprocess.TimeoutExpired(["git"], detect.LIMIT),
                                 OSError("not started"), 1, -9])
def test_a_git_that_makes_no_repository_gives_no_branch(tmp_path, monkeypatch, end):
    def run(argv, **_options):
        if isinstance(end, Exception):
            raise end
        return subprocess.CompletedProcess(argv, end, b"", b"")

    monkeypatch.setattr(proc, "run", run)
    assert detect._git(str(tmp_path), "branchqq", dict(os.environ)) is False


def test_a_command_that_cannot_run_detects_nothing(throwaway):
    found = run("/no/such/line.sh", throwaway)
    assert found.pieces() == [] and "exited with code 127" in found.problem


# -- the check before the run ------------------------------------------------------------

def _clashing() -> list[str]:
    """Letters for one draw whose session id starts with the model marker's first 6."""
    return ["folderpp", "branchqq", "ghijklmn", "modelidr", "transcrs",
            "ghijklzz", "wxyz", "wxyz", "wxyz", "wxyzwxyzwxyz"]


#: A throwaway folder's path with no digit in it, and a clock held still: the numbers a
#: draw takes then depend on the scripted draws alone, never on a pytest temp folder's
#: number or on the second the test runs.
ROOT = "/t/rootwxyz"


def _still() -> float:
    return _held(2030, 3, 4, 9, 15, 0)


def test_a_forced_collision_draws_again():
    draw = Scripted(letters=_clashing())
    drawn = detect.plan(ROOT, draw, now=_still)
    assert drawn is not None
    assert draw.letter_calls == 20
    assert drawn.session[:6] != "ghijkl"
    assert drawn.clash() is None


def test_a_collision_every_time_detects_nothing(line, throwaway, monkeypatch):
    # Made from inside the throwaway folder, the root is `./rootwxyz`: no digit in it.
    monkeypatch.chdir(throwaway)
    draw = Scripted(letters=["rootwxyz"] + _clashing() * (detect.REDRAWS + 1))
    found = detect.detect(line(ALL), tmp=".", now=_still, draw=draw)
    assert found.pieces() == []
    assert found.problem.startswith("Moxi couldn't draw test input")
    assert not found.ran


def test_a_temp_path_holding_a_marker_number_draws_again(tmp_path):
    root = tmp_path / "pytest-37" / "rootwxyz"
    draw = Scripted(numbers={(11, 49): [37, 21, 22, 23, 24, 25]})
    drawn = detect.plan(str(root), draw)
    assert drawn is not None and 37 not in (drawn.context, drawn.five_hour,
                                            drawn.seven_day)


def test_every_marker_is_found_by_its_own_rule_only():
    drawn = detect.plan(ROOT, Scripted())
    data = json.dumps(drawn.payload())
    for marker in drawn.markers:
        if marker.piece == "branch":
            continue
        assert marker.find(data), marker
    assert detect.Marker("x", "37", "number").find("4137 a37f _37_ 8.37 37.5") == []
    assert detect.Marker("x", "37", "number").find("ctx:37% (37)") == [4, 9]
    assert detect.Marker("x", "ghijkl", "prefix").find("#ghijklmn xghijkl") == [1]
    assert detect.Marker("x", "xhigh", "word").find("xhighs xhigh_ (xhigh)") == [15]


def test_the_sandbox_unsets_homes_and_moxi_variables():
    env = detect.sandbox({"PATH": "/bin", "HOME": "/h", "MOXI_ROOT": "x",
                          "CLAUDE_CONFIG_DIR": "/c", "XDG_CONFIG_HOME": "/x",
                          "XDG_RUNTIME_DIR": "/r", "TERM": "dumb"}, "/fake")
    assert env == {"PATH": "/bin", "HOME": "/fake", "XDG_RUNTIME_DIR": "/r",
                   "TERM": "dumb"}


def test_home_in_the_command_is_the_real_one():
    assert detect.homed("~/a.sh --x=~/b $HOME/c ${HOME}/d a~b $HOMEY", "/h") == \
        "/h/a.sh --x=/h/b /h/c /h/d a~b $HOMEY"


@pytest.mark.parametrize(("command", "sh", "powershell"), [
    ("~/a", "'/a b'/a", "$HOME/a"),
    ("$HOME/a ${HOME}/b", "'/a b'/a '/a b'/b", "$HOME/a ${HOME}/b"),
    ("--x=~/b", "--x='/a b'/b", "--x=$HOME/b"),
    ('"$HOME/a" "~/b"', '"/a b/a" "/a b/b"', '"$HOME/a" "$HOME/b"'),
    ("'$HOME/a' '~/b'", "'/a b/a' '/a b/b'", "'/a b/a' '/a b/b'"),
    ("\\$HOME/a", "\\$HOME/a", "\\$HOME/a"),
    ("`$HOME/a", "`'/a b'/a", "`$HOME/a"),
])
def test_the_home_is_quoted_where_it_sits(command, sh, powershell):
    assert detect.homed(command, "/a b", "sh") == sh
    assert detect.homed(command, "/a b", "bash") == sh
    assert detect.homed(command, "/a b", "powershell") == powershell


def test_a_quote_and_a_dollar_in_the_home_are_quoted():
    home = "/h O'L $x"
    assert detect.homed("~/a", home) == "'/h O'\"'\"'L $x'/a"
    assert detect.homed('"$HOME/a"', home) == '"/h O\'L \\$x/a"'
    assert detect.homed("'$HOME/a'", home) == "'/h O'\\''L $x/a'"
    assert detect.homed("'~/a'", home, "powershell") == "'/h O''L $x/a'"
