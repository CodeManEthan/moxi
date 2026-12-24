"""The line a person pastes into this system's shell (`moxi.terminal.pasted_line`): the
form for a POSIX shell and for PowerShell, and each line run for real through every shell
of this system's kind on PATH, the program printing back the words it was given."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys

import pytest
from conftest import WINDOWS
from moxi_dev.testing import PROC_WAIT_S

from moxi.terminal import pasted_line

LEGACY = "& { $PSNativeCommandArgumentPassing = 'Legacy'; "


@pytest.mark.parametrize(("words", "windows", "line"), [
    (["moxi", "browsers", "clear", "work"], False, "moxi browsers clear work"),
    (["moxi", "browsers", "clear", "it's"], False, "moxi browsers clear 'it'\"'\"'s'"),
    (["moxi", "browsers", "shim", "=x"], False, "moxi browsers shim '=x'"),
    (["moxi", "browsers", "shim", "=it's"], False, "moxi browsers shim '=it'\"'\"'s'"),
    (["moxi", "config", "set", "demo", "name", "it's \"q\" $HOME"], False,
     "moxi config set demo name 'it'\"'\"'s \"q\" $HOME'"),
    (["moxi", "browsers", "clear", "work"], True, "moxi browsers clear work"),
    (["moxi", "browsers", "clear", "it's mine"], True, "moxi browsers clear 'it''s mine'"),
    (["moxi", "config", "set", "demo", "name", "it's $HOME", "--add=a b"], True,
     "moxi config set demo name 'it''s $HOME' '--add=a b'"),
    (["moxi", "browsers", "clear", "caf\u2019s"], True,
     "moxi browsers clear 'caf\u2019\u2019s'"),
    (["moxi", "browsers", "clear", "-a.b"], True, "moxi browsers clear '-a.b'"),
    (["moxi", "browsers", "clear", 'say "hi"'], True,
     LEGACY + "moxi browsers clear '\"say \"\"hi\"\"\"' }"),
    (["moxi", "browsers", "clear", ""], True, LEGACY + "moxi browsers clear '\"\"' }"),
    (["moxi", "browsers", "clear", "a b\\"], True,
     LEGACY + "moxi browsers clear '\"a b\\\\\"' }"),
    (["moxi", "browsers", "clear", 'a|"b"'], True,
     LEGACY + "moxi browsers clear '\"a|\"\"b\"\"\"' }"),
    (["C:\\Program Files\\moxi.exe", "x y"], True, "& 'C:\\Program Files\\moxi.exe' 'x y'"),
    (["moxi", "browsers", "clear", "--%", "50%"], True,
     LEGACY + "moxi browsers clear '\"--%\"' '\"50%\"' }"),
    (["moxi", "browsers", "clear", '"', "%PATH%"], True,
     LEGACY + "moxi browsers clear '\"\"\"\"' '\"%PATH%\"' }"),
    (["moxi", "browsers", "clear", "it's \"x\""], True,
     LEGACY + "moxi browsers clear '\"it''s \"\"x\"\"\"' }"),
    (["moxi", "browsers", "clear", 'a\\"b'], True,
     LEGACY + "moxi browsers clear '\"a\\\\\\\"b\"' }"),
    # A program PowerShell would read as a number or an operator is called with `&`.
    (["1", "x"], True, "& '1' x"),
    (["-x"], True, "& '-x'"),
    (["C:\\tools\\moxi.exe", "x"], True, "& 'C:\\tools\\moxi.exe' x"),
    (["moxi.exe", "x"], True, "moxi.exe x"),
])
def test_pasted_line_quotes_for_each_shell(words, windows, line):
    assert pasted_line(words, windows=windows) == line


@pytest.mark.parametrize("windows", [False, True])
def test_an_empty_list_of_words_has_no_line(windows):
    with pytest.raises(ValueError, match="the program's word"):
        pasted_line([], windows=windows)


def test_by_default_the_line_is_this_systems():
    assert pasted_line(["moxi", "a b"]) == pasted_line(["moxi", "a b"], windows=WINDOWS)


# -- each line runs as printed ----------------------------------------------------------

#: Whole commands a refusal prints, after the program's word.
ARGVS = [
    ["clear", "work"],
    ["add", "work", "--dir", "/srv/stores/my store", "--engine", "chrome",
     "--site", "example.com"],
    ["record-network", "work", "--label", "Ada's \"main\" Wi-Fi"],
    ["record-network", "work", "--label", "cafe\u2019s caf\u00e9 50%"],
    ["record-network", "work", "--label", "a|b \"c\""],
    ["record-network", "work", "--label", "%PATH% \"x\""],
    ["add", "work", "--dir", "C:\\Users\\Ada Lovelace\\stores\\"],
    ["shim", "$HOME", "`id`", "$(id)", "!", "*", "~", "=x", "=it's", "-a.b", "a,b", "@x",
     "{a,b}", "--%", ""],
    ["open", "work", "--person", "it's a 'test'; echo no & echo no"],
    ["clear", 'a\\"x\\" b\\\\', 'x\\\\"y', "\"", '""', "-x", '5" screen "x'],
    ["clear", 'a\\" b'],
]
#: Words a line has to pass on whole, each given alone and as `--add=WORD`.
WORDS = ['"b c"', 'x"y z', 'x"y\tz', 'x\\"y z', 'a "b c" d "e f"', '"', '" ', ' "', '"a" "b"',
         '\\"', 'a\\\\" b\\', 'say "hi" \\', '{"a": {"b c": [1, "d e"]}}', "it's \"q r\"",
         "$HOME `\"b c\"`; x", "a b\\", "", "caf\u00e9\u2019s \"b c\"", "plain", "two words",
         "a b\\\\", 'a\\" b\\" c', 'a\\"\\" b', '\\" x']
#: What the random words are made of: quotes straight and curly, backslashes, spaces,
#: tabs, `$`, backticks, `%`, non-ASCII letters and a shell's operators.
ALPHABET = "ab \t\"\\'$`%\u2018\u2019\u201c\u201d\u00e9\u00df\u4e2d-=.;&|"
#: 300 random words from a fixed seed, ten to a line.
RANDOM = (lambda rng: ["".join(rng.choice(ALPHABET) for _ in range(rng.randint(0, 9)))
                       for _ in range(300)])(random.Random(7))
STUB = "import json, sys\nprint(json.dumps(sys.argv[1:]))\n"


def _shells():
    names = ("powershell", "pwsh") if WINDOWS else ("sh", "bash", "zsh", "dash")
    return [found for found in dict.fromkeys(shutil.which(name) for name in names) if found]


def _run(shell, argv, work_dir, timeout=PROC_WAIT_S):
    if WINDOWS:
        argv = [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                "Bypass", "-File", *argv]
    else:
        argv = [shell, *argv]
    return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                          timeout=timeout, cwd=work_dir, check=False)


def _powershell_major(shell, work_dir):
    script = work_dir / "version.ps1"
    script.write_text("$PSVersionTable.PSVersion.Major\n", encoding="utf-8-sig")
    return int(_run(shell, [str(script)], work_dir).stdout.strip())


def _legacy_miss(word):
    """The one word Windows PowerShell 5.1 quotes again (`moxi.terminal._pasted`): a space
    after an odd number of double quotes that each come right after a backslash."""
    escaped = 0
    for before, char in zip(" " + word, word):
        escaped += char == '"' and before == "\\"
        if char.isspace() and escaped % 2:
            return True
    return False


@pytest.mark.parametrize("shell", _shells() or [None])
def test_each_line_runs_as_the_words_it_was_made_of(tmp_path, shell):
    if shell is None:
        pytest.skip("no shell of this system's kind on PATH")
    stub = tmp_path / "stub.py"
    stub.write_text(STUB, encoding="utf-8")
    legacy = WINDOWS and _powershell_major(shell, tmp_path) < 6
    kept = [one for one in RANDOM if not (legacy and _legacy_miss(one))]
    commands = [*ARGVS, *([word, f"--add={word}", 'the "end"'] for word in WORDS),
                *(kept[at:at + 10] for at in range(0, len(kept), 10))]
    if legacy:  # the named miss
        commands = [one for one in commands if not any(_legacy_miss(word) for word in one)]
    lines = [pasted_line([sys.executable, "-I", str(stub), *one]) for one in commands]
    script = tmp_path / ("lines.ps1" if WINDOWS else "lines.sh")
    script.write_text("\n".join(lines) + "\n", encoding="utf-8-sig" if WINDOWS else "utf-8")
    done = _run(shell, [str(script)], tmp_path, timeout=PROC_WAIT_S * 6)
    assert done.returncode == 0, done.stderr
    got = [json.loads(line) for line in done.stdout.splitlines()]
    wrong = [(line, one, back) for line, one, back in zip(lines, commands, got) if back != one]
    assert not wrong and len(got) == len(commands), (wrong, done.stderr)
