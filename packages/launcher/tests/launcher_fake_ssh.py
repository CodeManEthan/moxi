"""A stand-in ssh client for the launcher's tests: it reaches no host and runs no ssh.

Run as `python launcher_fake_ssh.py <setup.json> <ssh options> <host> <command>`. It drops
ssh's options, finds the host in the setup and runs the far command for real under that
host's own root (`there`): `HOME`, the XDG roots and `MOXI_HOME` pointed under it, its
folder the session's start folder. Each call is appended to the setup's `log` as one JSON
line of the words after the setup path, with the stdin it was given.

A host's entry holds `there`, and any of: `fail` (`connect` or `key`: ssh's own failure,
exit 255); `hang` (answer nothing until ended); `no_moxi`, `no_launcher` and `old` (a far
side without Moxi, without the launcher, or with a launcher that has no `serve`, and
`old_version` for what its `moxi modules --json` says); `speaks` (answer every request
with a version refusal for that version); `cut` (`ack`: acknowledge, then drop the link
with exit 255; `ack-hang`: acknowledge with a one-second bound, then hang; `quiet`: read
the request and exit 1 with only a line on stderr); `banner` (a line printed first) and
`crlf` (every line of the far side's output ends in CRLF).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
#: The far `serve`. When the test hid the installed turns (`launcher_fake_turns.hide`), it
#: is hidden there too, as in `launcher_child`: a far headless Codex launch is then
#: `codex exec`, not turns' host waiting on a stand-in codex that never readies.
FAR_SERVE = ("import os, sys\nsys.path.insert(0, sys.argv[1])\n"
             "import launcher_fake_turns as fake_turns\n"
             "if os.environ.get(fake_turns.HIDDEN):\n    fake_turns.hide_here()\n"
             "from moxi_launcher import cli\nsys.exit(cli.main(['serve']))")


def far_env(there: str) -> dict[str, str]:
    """The environment the far command runs in: this one's, its roots under `there`."""
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("MOXI_") and k.endswith(("_HOME", "_RUNTIME_DIR")))}
    env.update({"HOME": there, "USERPROFILE": there, "MOXI_HOME": os.path.join(there, "moxi"),
                "XDG_CONFIG_HOME": os.path.join(there, ".config"),
                "XDG_STATE_HOME": os.path.join(there, ".local", "state"),
                "XDG_DATA_HOME": os.path.join(there, ".local", "share"),
                "XDG_CACHE_HOME": os.path.join(there, ".cache"),
                "APPDATA": os.path.join(there, "AppData", "Roaming"),
                "LOCALAPPDATA": os.path.join(there, "AppData", "Local")})
    return env


def main(argv: list[str]) -> int:
    setup_path, words = argv[0], argv[1:]
    with open(setup_path, encoding="utf-8") as fh:
        setup = json.load(fh)
    rest = list(words)
    while rest and rest[0].startswith("-"):
        if rest.pop(0) == "-o":
            rest.pop(0)
    host, command = rest[0], rest[1]
    entry = setup["hosts"].get(host)
    stdin = sys.stdin.buffer.read() if command.endswith(" serve") else b""
    with open(setup["log"], "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"words": words, "stdin": stdin.decode("utf-8")}) + "\n")
    if entry is None:
        sys.stderr.write(f"ssh: Could not resolve hostname {host}: Name or service not "
                         "known\n")
        return 255
    if entry.get("hang"):
        time.sleep(120)
        return 0
    if entry.get("fail"):
        sys.stderr.write({"connect": f"ssh: connect to host {host} port 22: Connection "
                                     "refused",
                          "key": f"tester@{host}: Permission denied (publickey)."}
                         [entry["fail"]] + "\n")
        return 255
    end = "\r\n" if entry.get("crlf") else "\n"
    if entry.get("banner"):
        sys.stdout.write(entry["banner"] + end)
        sys.stdout.flush()
    if entry.get("no_moxi"):
        sys.stderr.write("sh: 1: moxi: not found\n")
        return 127
    if command.endswith(" modules --json"):
        listed = [{"name": "cache", "state": "present", "version": "0.1.8"}]
        if not entry.get("no_launcher"):
            listed.append({"name": "launcher", "state": "present",
                           "version": entry.get("old_version", "0.1.5")})
        sys.stdout.write(json.dumps({"moxi": "0.1.13", "modules": listed}, indent=2)
                         .replace("\n", end) + end)
        return 0
    if entry.get("no_launcher"):
        sys.stderr.write("moxi: no module named launcher is installed\n")
        return 2
    if entry.get("old"):
        sys.stderr.write("moxi launcher: error: argument VERB: invalid choice: 'serve'\n")
        return 2
    if entry.get("speaks"):
        sys.stdout.write(json.dumps({"v": 1, "refused": "version",
                                     "speaks": entry["speaks"], "sent": 1}) + end)
        return 3
    cut = entry.get("cut")
    if cut == "quiet":
        sys.stderr.write("Traceback: something broke there\n")
        return 1
    if cut in ("ack", "ack-hang"):
        rid = json.loads(stdin)["request_id"]
        sys.stdout.write(json.dumps({"v": 1, "ack": rid, "answer_within_s": 1}) + end)
        sys.stdout.flush()
        if cut == "ack-hang":
            time.sleep(120)
            return 0
        return 255
    there = entry["there"]
    os.makedirs(there, exist_ok=True)
    done = subprocess.run([sys.executable, "-c", FAR_SERVE, HERE], input=stdin,
                          capture_output=True, env=far_env(there), cwd=there)
    sys.stdout.write(done.stdout.decode("utf-8").replace("\n", end))
    sys.stderr.write(done.stderr.decode("utf-8", errors="replace"))
    return done.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
