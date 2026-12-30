"""A message file as a shell writes it: each way out of bash, zsh, Windows PowerShell and
PowerShell 7 that an agent might use comes out exact or is refused, and none is sent
changed.

A shell that isn't on this machine is skipped. Some ways are exact on one shell and
changed on another (Windows PowerShell 5.1's `Set-Content` writes the system's code
page and its `Out-File` and `>` write UTF-16; PowerShell 7 writes UTF-8 with each):
the test holds only that a changed file is never sent."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from moxi_dev.testing import PROC_WAIT_S

from moxi_comms import message_file, words

PLANNER = {"name": "planner", "scope": "proj-a"}
REVIEWER = "reviewer@proj-a"
SAID = ['He said "no", it\'s $5 & up', "`make` %PATH% C:\\new\\table !x! ^",
        "naïve “curly” Привет 日本語 😀"]
ASKED = "Which lands first, “A” or 'B'?"
TEXT = "They said yes to B; see `notes` at $HOME."
HELD = {"mark": message_file.MARK, "text": TEXT, "said": SAID, "asked": ASKED}
EXACT = json.dumps(HELD, ensure_ascii=False, indent=1)
SPOILED = EXACT.replace(json.dumps(message_file.MARK, ensure_ascii=False)[1:-1],
                        json.dumps(message_file.MARK.replace("ж", "x"),
                                   ensure_ascii=False)[1:-1])

POSIX = ("bash", "zsh")
POWERSHELL = ("powershell", "pwsh")


def _here(body: str, *, quoted: bool) -> str:
    end = "'EOF'" if quoted else "EOF"
    return f"cat > message.json <<{end}\n{body}\nEOF\n"


def _ps(body: str, write: str) -> str:
    return f"$t = @'\n{body}\n'@\n{write}\n"


#: (shell family, id, the script given the file's body, whether it must come out exact).
WAYS = [
    (POSIX, "here-document-quoted", lambda b: _here(b, quoted=True), True),
    (POSIX, "here-document-unquoted", lambda b: _here(b, quoted=False), False),
    (POWERSHELL, "set-content", lambda b: _ps(b, "$t | Set-Content -Path message.json"),
     False),
    (POWERSHELL, "set-content-utf8",
     lambda b: _ps(b, "$t | Set-Content -Path message.json -Encoding utf8"), False),
    (POWERSHELL, "out-file", lambda b: _ps(b, "$t | Out-File -FilePath message.json"),
     False),
    (POWERSHELL, "redirect", lambda b: _ps(b, "$t > message.json"), False),
]


def _written(shell, script, body, tmp_path):
    found = shutil.which(shell)
    if found is None:
        pytest.skip(f"{shell} is not on this machine")
    source = script(body)
    if shell in POWERSHELL:
        command = [found, "-NoProfile", "-NonInteractive", "-Command", source]
        stdin = None
    else:
        # Git Bash on Windows can change quotes in a script passed as an argument.
        command = [found, "-s"]
        stdin = source.encode("utf-8")
    done = subprocess.run(command, input=stdin, cwd=tmp_path, capture_output=True,
                          timeout=PROC_WAIT_S * 6, check=False)
    path = tmp_path / "message.json"
    assert path.exists(), done.stderr
    return path


def _cases():
    for family, way, script, exact in WAYS:
        for shell in family:
            yield pytest.param(shell, script, exact, id=f"{shell}-{way}")


@pytest.fixture
def reviewer(rig):
    return rig.shim(name="reviewer", scope="proj-a")


def _sent_or_refused(rig, path, *, exact: bool):
    """Send from `path`: exact in the record, or refused with nothing sent."""
    before = len(rig.record.history(rig.names_channel))
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file",
                         str(path)], **PLANNER)
    after = rig.record.history(rig.names_channel)
    if code != 0:
        assert code == 2 and "Nothing was sent." in out, out
        assert len(after) == before
        assert not exact, f"this way must come out exact: {out}"
        return None
    mid = [line for line in out.splitlines() if line.startswith("sent ")][0].split()[1]
    content = rig.record.get_message(mid).content
    assert words.parse(content) == words.Words(tuple(SAID), ASKED)
    assert content.split("\n")[1:-1] == [TEXT]
    assert [line for line in out.splitlines() if line.startswith(("said: ", "asked: "))] \
        == [*(f"said: {s}" for s in SAID), f"asked: {ASKED}"]
    return mid


@pytest.mark.parametrize(("shell", "script", "exact"), list(_cases()))
def test_a_file_a_shell_writes_is_exact_or_refused(rig, reviewer, tmp_path, shell, script,
                                                   exact):
    path = _written(shell, script, EXACT, tmp_path)
    _sent_or_refused(rig, path, exact=exact)


@pytest.mark.parametrize(("shell", "script", "exact"), list(_cases()))
def test_a_file_whose_mark_was_spoiled_is_refused(rig, reviewer, tmp_path, shell, script,
                                                  exact):
    path = _written(shell, script, SPOILED, tmp_path)
    before = len(rig.record.history(rig.names_channel))
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file",
                         str(path)], **PLANNER)
    assert code == 2 and "Nothing was sent." in out, out
    assert len(rig.record.history(rig.names_channel)) == before
