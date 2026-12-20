"""A stand-in ssh client for machines' tests: it reaches no host and runs no real ssh.

Run as `python fake_ssh.py <setup.json> <ssh options> <host> <command>`. It drops ssh's
options, finds the host in the setup file and answers the far command as that host's shell
would, with the outputs a real cmd, PowerShell or POSIX shell gives. Each call is appended
to the setup's `log` file as one JSON line holding the words after the setup path.

A host's entry in the setup's `hosts` holds:

- `shell`: `posix`, `fish`, `powershell` or `cmd`;
- `system`: what `uname -s` prints there (`Linux`, `Darwin`, `MINGW64_NT-10.0`);
- `moxi`: the version `moxi --version` gives there, or null for no Moxi;
- `fail`: `key`, `hostkey` or `connect` to fail as ssh does in that way (exit 255), or
  null;
- `hang`: true to answer nothing until it is ended;
- `hup`: a file to append one JSON line to, saying whether SIGHUP is ignored in this
  stand-in (`ssh`) and in a child it starts as ssh starts its ProxyCommand (`proxy`),
  before it answers as usual.

A host the setup doesn't hold fails as an unknown host.
"""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import time

FAILS = {
    "key": "tester@{host}: Permission denied (publickey,password).",
    "hostkey": "Host key verification failed.",
    "connect": "ssh: connect to host {host} port 22: Connection refused",
}
NO_MOXI = {
    "posix": ("sh: 1: moxi: not found", 127),
    "fish": ("fish: Unknown command: moxi", 127),
    "powershell": ("moxi : The term 'moxi' is not recognized as the name of a cmdlet, "
                   "function, script file, or operable program.", 1),
    "cmd": ("'moxi' is not recognized as an internal or external command,", 1),
}
SHELL_ANSWERS = {
    "posix": "%OS% .PSVersion.Major\n",
    "fish": "%OS%\n",
    "powershell": "%OS%\r\n5\r\n",
    "cmd": "Windows_NT $PSVersionTable.PSVersion.Major\r\n",
}
#: A child's program that exits 0 when SIGHUP is ignored in it, and 1 when it isn't.
HUP_CHILD = ("import signal, sys; "
             "sys.exit(signal.getsignal(signal.SIGHUP) != signal.SIG_IGN)")


def log_hup(path: str) -> None:
    ignored = {"ssh": signal.getsignal(signal.SIGHUP) == signal.SIG_IGN,
               "proxy": subprocess.run([sys.executable, "-c", HUP_CHILD]).returncode == 0}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ignored) + "\n")


def main(argv: list[str]) -> int:
    setup_path, words = argv[0], argv[1:]
    with open(setup_path, encoding="utf-8") as fh:
        setup = json.load(fh)
    with open(setup["log"], "a", encoding="utf-8") as fh:
        fh.write(json.dumps(words) + "\n")
    rest = list(words)
    while rest and rest[0].startswith("-"):
        option = rest.pop(0)
        if option == "-o":
            rest.pop(0)
    host, command = rest[0], rest[1]
    entry = setup["hosts"].get(host)
    if entry is None:
        sys.stderr.write(f"ssh: Could not resolve hostname {host}: Name or service not "
                         "known\n")
        return 255
    if entry.get("hup"):
        log_hup(entry["hup"])
    if entry.get("hang"):
        time.sleep(120)
        return 0
    if entry.get("fail"):
        sys.stderr.write(FAILS[entry["fail"]].format(host=host) + "\n")
        return 255
    shell = entry["shell"]
    if command.startswith("echo %OS%"):
        sys.stdout.write(SHELL_ANSWERS[shell])
        return 0
    if command == "uname -s" and shell in ("posix", "fish"):
        sys.stdout.write(entry["system"] + "\n")
        return 0
    if command.endswith(" --version"):
        if entry.get("moxi"):
            sys.stdout.write(f"moxi {entry['moxi']}\ncache 0.1.0 (moxi-cache)\n")
            return 0
        said, code = NO_MOXI[shell]
        sys.stderr.write(said + "\n")
        return code
    sys.stderr.write(f"unknown command {command!r}\n")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
