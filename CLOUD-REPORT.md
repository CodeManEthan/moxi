# Cloud report: OpenCode 2, Cancel on a turn the agent began

effort: high

**Built: part B only (the probe's answer is a no).** Start commit
`2fba9a24496970209a5e1cb07e5867509315bf56` ("Merge branch 'fixes-acp-chat'", 2026-12-24),
on branch `claude/cloud-acp-b46-opencode-2-stop`. Nothing of this was in the start commit:
it had no profile field for it and no chat line. Cancel still sends `session/cancel` and
keeps the turn open until Release (`test_v2_a_turn_the_agent_began_takes_cancel_and_stays_open_until_release`).

## The probe's answer: no (mixed)

OpenCode `@opencode/cli@2.4.5` came from the public npm registry. It was installed with its own npm cache in a new folder outside
the repo, and its `@opencode/cli-linux-x64` program was run directly (`--version`: `opencode v2.4.5`). Every run had a new folder with its own HOME, MOXI_HOME,
XDG_* (XDG_RUNTIME_DIR 0700), TMPDIR, a `git init`ed project, and only the listed
variables. `unshare -n` worked (as root). `ip` isn't installed, so a small ioctl script
brings `lo` up. The one exception is Q4's warm-up start, which ran once with the network
through this sandbox's HTTPS proxy (the proxy variables and CA added for that run only), so
OpenCode could ready its plugin package. Q4's real run was then cut off.

Two things in the brief don't match 2.4.5. Its `subagent` tool takes no `background`
parameter (`additionalProperties: false`, and its own text says "Subagents always run in the
background"). Its `shell` tool takes no `description`. The drivers leave both out.

| Q | Answer | Seen |
|---|---|---|
| 1 | **Yes in the brief's setup, no with other background work.** | Close during `sleep 3`, then resume: resume answered in 11 ms, `sleep 3` was gone within 3 ms, `marks` was never written, and for 10 s no shell frame and no model request came. **But** when another background subagent and a background shell still ran at the Cancel (run q5b), the close stopped only the foreground `sleep 3`. The subagent ended 2 s later and woke the main agent, which then ran `echo woke`, `woke2` and `woke3` (all written to `marks`), and the shell's end woke it again. None of that work sent an ACP frame to the host. |
| 2 | Yes | The next prompt's request held 10 messages: the earlier turn, the killed call's error result and the new prompt. `NEXT-ANSWER.` came as an `agent_message_chunk` under the same session id. |
| 3 | Yes | Right after the resume, before any set: `model fake/m2`, `mode plan`, `effort default`, which were the values set before the close (the same process keeps them). Both `session/set_config_option` calls answered, and the next request had `"model": "m2"` and a `<system-update> You are in Plan mode…` message. |
| 4 | **Yes for prompts, no for work woken after the reopening.** | `forbidden` was refused with `{"error":{"type":"unknown","message":"PROOF"}}`: by the main agent before the close (g/0) and after the resume (g2/0), and by a subagent before (gsub/0) and after (gsub2/0). `gmarks` held only `allowed main-after`, whose forced ask the host answered `once`. **But** for a subagent started before the close that woke the main agent after the resume (run q4 wake), the plugin still refused `forbidden`, while the allowed call's forced ask was never sent to the host: no frame came, and the agent waited on it (no model request in 8 s, `wmarks` not written). |
| 5 | Neither ends. Both go on unseen, and their end wakes the agent unseen. | With the session idle at the close (q5a), `sleep 8` was still running after the close and wrote `bg`. The subagent's model request stayed open and was answered after the close. Each end woke the main agent (model requests q5/3 and q5/4), and the host got no ACP frame, only the resume's answer and one `available_commands_update`. Background work started *after* a reopening is seen again (q5c: a turn the agent began opened, with `tool_call` frames). |
| 6 | 33 ms | close 10 ms, resume 11 ms, set model 8 ms, set mode 4 ms (q5b: close and resume took 23 ms) |

Control (ctl1, the start commit's host, Cancel alone on a turn the agent began): `two`
and `three` ran after the Cancel, and the turn stayed open.

**Why it's a no:** a turn the agent began exists because background work ended, and other
such work is often still running. In that case the close leaves that work running. When it
ends, the agent works again, and that work never reaches the host: commands run (Q1 fails
there), or a guarded call's forced ask is never sent (Q4 fails there). Part A would
replace today's visible work that goes on (shown in the chat, ended by Release) with work
that goes on unseen. That loses a capability, and it is mixed in any case. So nothing is closed, and part B is the whole
stage.

### Frames and model requests, shortened

Q1/Q3/Q6 (probe_main), from the turn the agent began:

    < session/update tool_call_update call_bg_2 in_progress "sleep 3; echo one >> marks"
    > {"id":5,"method":"session/set_config_option","params":{"configId":"mode","value":"plan"}}
    < {"id":5,"result":{"configOptions":[… "mode" currentValue "plan" …]}}
    > {"method":"session/cancel","params":{"sessionId":"ses_d56544c3…"}}
    > {"id":6,"method":"session/close","params":{"sessionId":"ses_d56544c3…"}}
    < {"id":6,"result":{}}                                                  (+10 ms)
    > {"id":7,"method":"session/resume","params":{"cwd":"…/proj","mcpServers":[],"sessionId":"ses_d56544c3…"}}
    < {"id":7,"result":{"configOptions":[model fake/m2, effort default, mode plan]}}   (+11 ms)
    > {"id":8,"method":"session/set_config_option","params":{"configId":"model","value":"fake/m2"}}
    < {"id":8,"result":{…}}
    > {"id":9,"method":"session/set_config_option","params":{"configId":"mode","value":"plan"}}
    < {"id":9,"result":{…}}
      (10 s: no frame, no model request, no `marks`)
    > {"id":10,"method":"session/prompt","params":{"sessionId":"ses_d56544c3…","prompt":[{"text":"PLAN:next …"}]}}
    < session/update ses_d56544c3… agent_message_chunk "NEXT-ANSWER."
    < {"id":10,"result":{"stopReason":"end_turn",…}}
    model request for PLAN:next: model=m2, 10 messages:
      system, user "PLAN:bg …", assistant [subagent call], tool "working in the background …",
      assistant "P1-END.", user "<background-result kind=\"subagent\" … SUB-DONE.",
      assistant [shell "sleep 3; echo one >> marks"], tool {"error":{"type":"tool.execution","message":"[no output; …"}},
      user "<system-update> You are in Plan mode. …", user "PLAN:next what came before?"

Q1 with other background work (q5b):

    before the cancel: bash -c "sleep 12; echo bgshell >> marks" (background shell), bash -c "sleep 3; echo one >> marks", subagent B's model request open
    > session/cancel; > {"id":4,"method":"session/close"}; < {"id":4,"result":{}}; > {"id":5,"method":"session/resume"}; < {"id":5,"result":{…}}
    after: "sleep 12" still running, "sleep 3" gone
    the host's frames from the agent after the resume: {id 5 result}, available_commands_update, and nothing more
    model requests: q5b/5 t=7.017 (B's background-result) -> shell "echo woke"; q5b/6 -> "echo woke2"; q5b/7 -> "echo woke3";
                    q5b/9 t=14.896 (the shell's background-result)
    marks: "woke\nwoke2\nwoke3\nbgshell\n"

Q4 (q4, plugin placed, guard `g` on `shell` with `match = { command = "forbidden" }`):

    launched: forced {'build': {'shell'}, 'plan': {'shell'}}, free {'shell'}, plugin contact, guards ['file:g.g']
    tool results the model saw:
      g/1     {"error":{"type":"unknown","message":"PROOF"}}       main, before the close
      gsub/1  {"error":{"type":"unknown","message":"PROOF"}}       subagent, before
      g2/1    {"error":{"type":"unknown","message":"PROOF"}}       main, after the resume
      g2/2    (no output, exit code 0)                             "echo allowed main-after"
      gsub2/1 {"error":{"type":"unknown","message":"PROOF"}}       subagent, after
    < {"id":0,"method":"session/request_permission","params":{"toolCall":{"toolCallId":"call_g2_1","name":"shell","title":"echo allowed main-after >> gmarks",…}}}
    > {"id":0,"result":{"outcome":{"outcome":"selected","optionId":"once"}}}
    gmarks: "allowed main-after\n"
    wake run: w/3 {"error":{"type":"unknown","message":"PROOF"}} (the woken main's "forbidden"), then no
    request_permission frame for "echo allowed woken", no further model request in 8 s, no wmarks

Q5 (q5a, idle at the close):

    before: bash -c "sleep 8; echo bg >> marks5", subagent sub5's request open
    > session/close -> {} ; > session/resume -> {configOptions}
    0.5 s later: "sleep 8" still running; sub5's request answered after the close
    model requests after: q5/3 (subagent's background-result), q5/4 (shell's background-result)
    the host's frames from the agent after the resume: the resume answer, available_commands_update; nothing more
    marks5: "bg\n"

## What was built (part B), file by file

- `packages/turns/src/moxi_turns/acp/profiles.py`: new `Profile` field
  `cancel_spares_own_work: bool = False`, with its comment.
- `packages/turns/src/moxi_turns/acp/opencode.py`: `agent_fields` turns it on for a 2.x
  version. The module text and `agent_fields`' docstring say Cancel doesn't stop a turn the
  agent began (seen on 2.4.5), and that the chat says so at the turn's first Cancel.
- `packages/turns/src/moxi_turns/acp/host.py`: `cancel()` adds, after "interrupted by you",
  one `moxi` chat item, `event` `goes-on`, with the text "OpenCode's own work goes on after
  Cancel; Release ends this turn". This happens only on a turn the agent began, only in a profile with the
  field, and only at that turn's first Cancel (`_spared_turn`, a new attribute in `__init__`,
  holds the turn it was said for). What Cancel sends and the turn's end are unchanged.
- `packages/turns/README.md`: the OpenCode 2 paragraph, after "**Cancel doesn't stop that work**".
- `packages/turns/contracts/socket-protocol.md`: `goes-on` in the list of `moxi` chat
  events, and a sentence in `cancel` and `turn.end`.
- `packages/turns/CHANGELOG.md`: an entry at the top of Unreleased.
- `packages/turns/tests/test_acp_opencode.py`: the tests below.

Seven files. No new interface number, setting, dependency or version. `PROFILE.tested` stays `1.19.5`.

## Tests added or changed, and their failing line at the start commit

They were run against the start commit's source in a scratch worktree outside the repo,
with this branch's test file copied in: 11 failed, 12 passed.

| Test | Proves | Failing line at the start |
|---|---|---|
| `test_v2_the_first_cancel_of_a_turn_the_agent_began_says_its_work_goes_on` (new) | On 2.x, Cancel on a turn the agent began adds the `goes-on` line after `cancel`, with that turn's and session's ids. A second Cancel of the same turn adds none. The next such turn gets its own. | `1428: [line] = goes_on(host)` (ValueError: expected 1, got 0) |
| `test_v2_a_turn_the_agent_began_takes_cancel_and_stays_open_until_release` (changed) | As before (cancel sent, turn open until Release, only-if-idle refused `busy-turn`), plus: no `session/close` and no `session/resume` sent, and one `goes-on` line for the turn | `1401: [line] = goes_on(host)` |
| `test_a_turn_the_agent_began_on_another_version_says_nothing_more[1.19.5]`, `[None]` (new) | A self-starting profile on an OpenCode that isn't 2.x (or reports no version) has the field off and gives no line | `1457: assert not host.profile.cancel_spares_own_work` (AttributeError) |
| `test_no_other_profile_says_its_work_goes_on_after_cancel` (new) | No shipped profile has the field on, nor does `test_profile` | `1467: if profiles.get(name).cancel_spares_own_work] == []` (AttributeError) |
| `test_only_a_2x_version_changes_the_profiles_fields[…]` (changed) | The 2.x field set includes `cancel_spares_own_work: True` | `1290: assert changed == {…, "cancel_spares_own_work": True, …}` (5 of the 2.x cases) |
| `test_the_profile_as_shipped_keeps_its_tested_ways` (changed) | The shipped profile has the field off | `1297: assert (PROFILE.self_start, PROFILE.cancel_spares_own_work, …` (AttributeError) |
| `test_v2_a_turn_a_prompt_began_is_cancelled_with_no_such_line` (new) | On 2.x a prompt's turn is cancelled with only the `cancel` line | Passes at the start too: it guards behaviour that doesn't change |

Five runs of these 23 tests (they wait on the fake agent's process) under `-n 2`: 23 passed
each time, in 2.25 s, 3.34 s, 1.95 s, 2.10 s and 1.99 s.

## Suites

- `packages/turns`, `tests/test_acp_opencode.py`: 324 passed (23 s).
- **The whole suite of `packages/turns`**, once at the end, as an ordinary (non-root) user, umask 022,
  `-n 4`, with `PLAYWRIGHT_BROWSERS_PATH` set to a folder of symlinks for the wanted
  Chromium build: **7020 passed, 29 skipped, 0 failed, 4 warnings, 395 s (397 s wall)**.
  The warnings are a `moxi-acp-reader` thread's "readline of closed file" in four Copilot and
  Muse tests that this change doesn't touch.
- `uv run --locked moxi-dev check --static`: exit 0 (`tags`, `refs`, `names`, `ruff`,
  `release`, `pronouns`, `machine`, `times` and `reads` all pass, in 251 s).
- `uv run --locked moxi-dev check --only lint`: exit 1, and its only failure is the known
  deptry finding `packages/moxi-dev/tests/test_kit.py:960:12: DEP001 '_wmi'`, which isn't
  this change's. `lint turns` passes.

There is no tini here (it isn't installed, and there is no package source for it). None was needed: no zombie was seen.

## The last proof, on the real 2.4.5 with this branch's host

`proof.py` (below), with loopback only:

    version 2.4.5 cancel_spares_own_work: True
    cancel a prompt's turn -> sent; prompt's turn ended: aborted
    moxi lines so far: [('cancel', 'interrupted by you', <prompt turn>)]
    prompt ended P1-END.   (subagent let go 1 s later)
    turn the agent began: 12ee5d48… True
    cancel -> sent
    cancel again -> sent
    marks 10 s later: 'one\ntwo\nthree\n'      (Cancel doesn't stop it, as the line says)
    turn still open: True
    release -> True
      ('cancel',  'interrupted by you', <prompt turn>)
      ('cancel',  'interrupted by you', 12ee5d48…)
      ('goes-on', "OpenCode's own work goes on after Cancel; Release ends this turn", 12ee5d48…)
      ('cancel',  'interrupted by you', 12ee5d48…)
      ('release', 'ended by you', 12ee5d48…)
    next prompt: NEXT-ANSWER.
    left running: [] []

**Nothing left running.** Each driver ends with a scan of `/proc` cmdlines for the
OpenCode program and the probe's `sleep` commands, and each found none (`left running: [] []`).
The model server is a thread of the driver's own process, and every driver has exited. I
checked again at the end with a scan of `/proc` for `opencode`, `cli-linux-x64` and
`sleep [0-9]`, which found nothing of mine (see the end of this report).

## Owed, with the exact steps

1. **The same proof with a real OpenCode 2.x on Windows and on macOS.** On each, install
   `@opencode/cli@2.4.5` into a new folder (`npm install --prefix FOLDER --ignore-scripts
   @opencode/cli@2.4.5`; the program is in `@opencode/cli-darwin-arm64` /
   `-darwin-x64` / `-windows-x64`), make the run folder as `kit.Run` does (HOME, MOXI_HOME,
   XDG_*, TMPDIR, a git project, the `opencode.json` above), put the pass-through first on PATH
   as `opencode` (on Windows a `opencode.cmd` that runs the Python pass-through), and run
   `proof.py RUN_DIR` with this branch's venv. Expect `goes-on` once, on the agent's own turn
   only, `one two three` in `marks`, and `next prompt: NEXT-ANSWER.`. There is no `unshare` on either system: there, let
   the provider's baseURL alone keep the model local.
2. **The changed test file on Windows and macOS:** in `packages/turns`, `uv run --locked
   pytest -q -n 4 tests/test_acp_opencode.py`. Then run the new tests five times under `-n 2`:
   `-k "goes_on or says_nothing_more or no_other_profile or only_a_2x or as_shipped or
   stays_open_until_release or no_such_line"`.
3. **The Sessions page, by eye:** open an OpenCode 2 session, let the agent begin a turn by
   itself (a subagent that ends after the prompt), and press Cancel. The chat shows "interrupted by
   you", then "OpenCode's own work goes on after Cancel; Release ends this turn" as a Moxi
   line. Release is still offered and ends the turn. A second Cancel adds no second such line.

## Decisions the text left open

- **The probe's verdict: no** (major). It forecloses part A on 2.4.5. Part A stays possible
  for an OpenCode whose `session/close` ends the session's background subagents and shells,
  or whose reopened session gets the work those wake. The same probe shows which (q5b, q4
  wake).
- The line's event name `goes-on` and its text (minor). It is a separate `moxi` item after
  `cancel`, so the `cancel` item's text stays "interrupted by you" for every harness.
- "Once" means once per turn the agent began, at its first Cancel (minor). A later turn of
  the same kind gets its own line.
- `_spared_turn` is one line of state in `AcpHost.__init__`, besides `cancel()` (minor).
- The new field's name, `cancel_spares_own_work` (minor).

## New finds (left as they are)

1. On 2.4.5, `session/close` stops a session's running main loop and its foreground command,
   but not its background subagents or background shells. When they end after a
   close+resume, the agent works again with no ACP frame to the client: no update, and no
   permission request, so a call that needs an ask waits forever.
2. In `host.py`, `_cancel_sent` is reset by `submit`, `_end_prompt` and `_signal`'s
   turn-start, but not when `_route_update` opens a turn the agent began, nor by `release()`.
   So after a Cancel and a Release, the next turn the agent begins starts with
   `_cancel_sent` true. `stop_hook` (`if self._turn_id is None or self._cancel_sent`) and
   `_main_loop_idle`'s outcome read it. This predates the change and is outside Cancel's
   functions, so I didn't touch it, and I didn't test its effect.
3. On 2.4.5 a turn the agent began stays open after the agent's work has visibly ended
   (`BG-DONE.` came, and the turn was still open 10 s later) until Release, as designed:
   2.x sends no frame that marks the end.

## For the lead

- No deploy step: no config, setting or store migration.
- The scan's result is below. Before the local checks: the change touches only
  `packages/turns`, and the static and lint steps pass apart from the known `_wmi` finding.

## The probe's and the proof's drivers, as text
Paths of this sandbox are written `$SCRATCH` (the scratch folder holding `probe/`, `oc/` and `runs/`), `$REPO` (the checkout) and `$CA_BUNDLE` (the proxy's CA). Run with `probe/go.sh SCRIPT RUN_DIR [what]` (loopback only) or `probe/warm.sh` (Q4's warm-up with the network).

### `go.sh`

```sh
#!/bin/sh
# go.sh SCRIPT RUN_DIR [args]: run a probe script with loopback only (unshare -n), as root.
set -e
P=$SCRATCH/probe
S=$1; shift
exec unshare -n sh -c "python3 $P/lo_up.py && exec env -i PATH=/usr/bin:/bin LANG=C.UTF-8 $REPO/.venv/bin/python -u $P/$S \"\$@\"" sh "$@"
```

### `warm.sh`

```sh
#!/bin/sh
# warm.sh SCRIPT RUN_DIR [args]: run a probe script WITH the network, through this sandbox's
# proxy, once, so OpenCode can install the package its plugin loader needs.
set -e
P=$SCRATCH/probe
S=$1; shift
exec env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HTTPS_PROXY="$HTTPS_PROXY" HTTP_PROXY="$HTTP_PROXY" \
  NO_PROXY="127.0.0.1,localhost" SSL_CERT_FILE=$CA_BUNDLE \
  NODE_EXTRA_CA_CERTS=$CA_BUNDLE \
  $REPO/.venv/bin/python -u $P/$S "$@"
```

### `lo_up.py`

```python
"""Bring the loopback interface up in the current network namespace (no `ip` here)."""
import fcntl, socket, struct
SIOCGIFFLAGS, SIOCSIFFLAGS, IFF_UP = 0x8913, 0x8914, 0x1
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
ifr = struct.pack("16sH", b"lo", 0)
flags = struct.unpack("16sH", fcntl.ioctl(s, SIOCGIFFLAGS, ifr)[:18])[1]
fcntl.ioctl(s, SIOCSIFFLAGS, struct.pack("16sH", b"lo", flags | IFF_UP))
```

### `kit.py`

```python
"""Probe kit: a fresh run folder, a scripted OpenAI-compatible model, a frame logger."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
OPENCODE = Path(os.environ.get(
    "PROBE_OPENCODE",
    str(HERE.parent / "oc/node_modules/@opencode/cli-linux-x64/bin/opencode")))
T0 = time.monotonic()


def stamp() -> float:
    return round(time.monotonic() - T0, 3)


CONFIG = {"model": "fake/m", "autoupdate": False, "share": "disabled",
          "permissions": [{"action": "*", "resource": "*", "effect": "allow"}],
          "providers": {"fake": {"name": "Fake", "env": ["PROOF_KEY"],
                                 "package": "@opencode/ai/providers/openai-compatible",
                                 "settings": {"baseURL": "http://127.0.0.1:PORT/v1"},
                                 "models": {"m": {"name": "m", "limit": {"context": 100000, "output": 4000}},
                                            "m2": {"name": "m2", "limit": {"context": 100000, "output": 4000}}}}}}

WRAPPER = '''#!/usr/bin/python3
"""Pass-through between the host and OpenCode that logs each ACP line both ways."""
import os, subprocess, sys, threading, time
REAL = {real!r}
LOG = {log!r}
if sys.argv[1:] != ["acp"]:
    os.execv(REAL, [REAL, *sys.argv[1:]])
child = subprocess.Popen([REAL, "acp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
lock = threading.Lock()
t0 = time.time()
def note(way, line):
    with lock, open(LOG, "ab") as fh:
        fh.write(b"%.3f %s " % (time.time(), way.encode()) + line.rstrip(b"\\n") + b"\\n")
def up():
    for line in sys.stdin.buffer:
        note(">", line)
        child.stdin.write(line); child.stdin.flush()
    child.stdin.close()
threading.Thread(target=up, daemon=True).start()
for line in child.stdout:
    note("<", line)
    sys.stdout.buffer.write(line); sys.stdout.buffer.flush()
sys.exit(child.wait())
'''


class Run:
    """One run's folder: its own HOME, MOXI_HOME, XDG folders, TMPDIR and a git project."""

    def __init__(self, root: Path, port: int):
        self.root = root
        for name in ("home", "moxi", "cfg/opencode", "data", "state", "cache", "run", "tmp",
                     "bin", "proj"):
            (root / name).mkdir(parents=True, exist_ok=True)
        os.chmod(root / "run", 0o700)
        subprocess.run(["git", "init", "-q", str(root / "proj")], check=True)
        config = json.loads(json.dumps(CONFIG))
        config["providers"]["fake"]["settings"]["baseURL"] = f"http://127.0.0.1:{port}/v1"
        (root / "cfg/opencode/opencode.json").write_text(json.dumps(config, indent=1))
        self.frames = root / "frames.log"
        wrapper = root / "bin/opencode"
        wrapper.write_text(WRAPPER.format(real=str(OPENCODE), log=str(self.frames)))
        wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        r = str(root)
        self.env = {
            "PATH": f"{r}/bin:{os.path.dirname(os.sys.executable)}:/usr/local/bin:/usr/bin:/bin",
            "LANG": "C.UTF-8", "HOME": f"{r}/home", "MOXI_HOME": f"{r}/moxi",
            "XDG_CONFIG_HOME": f"{r}/cfg", "XDG_DATA_HOME": f"{r}/data",
            "XDG_STATE_HOME": f"{r}/state", "XDG_CACHE_HOME": f"{r}/cache",
            "XDG_RUNTIME_DIR": f"{r}/run", "TMPDIR": f"{r}/tmp",
            "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
            "OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_MODELS_FETCH": "1",
            "PROOF_KEY": "made-up-key"}
        self.proj = root / "proj"

    def frame_lines(self) -> list[str]:
        return self.frames.read_text().splitlines() if self.frames.exists() else []


def chunk(delta: dict, finish: str | None = None, usage: bool = False) -> bytes:
    body = {"id": "x", "object": "chat.completion.chunk", "created": 1, "model": "m",
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
    if usage:
        body["usage"] = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    return b"data: " + json.dumps(body).encode() + b"\n\n"


class Model:
    """The scripted model. `plans[name]` is a list of steps; a step is a dict with `text` or
    `tool` (name, args), and optionally `wait` (an event name the step waits on first)."""

    def __init__(self, plans: dict[str, list[dict]]):
        self.plans = plans
        self.events: dict[str, threading.Event] = {}
        self.log: list[dict] = []
        self.lock = threading.Lock()
        model = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_a):
                return

            def do_POST(self):  # noqa: N802 -- http.server's name
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(size) or b"{}")
                model.answer(self, body)

            def do_GET(self):  # noqa: N802 -- http.server's name
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def event(self, name: str) -> threading.Event:
        with self.lock:
            return self.events.setdefault(name, threading.Event())

    @staticmethod
    def text_of(content) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(p.get("text", "") for p in content if isinstance(p, dict))
        return ""

    def where(self, messages: list[dict]) -> tuple[str | None, int]:
        for i in range(len(messages) - 1, -1, -1):
            m = messages[i]
            if m.get("role") == "user" and "PLAN:" in self.text_of(m.get("content")):
                text = self.text_of(m.get("content"))
                name = text.split("PLAN:", 1)[1].split()[0].strip(".,;:")
                step = sum(1 for n in messages[i + 1:] if n.get("role") == "assistant")
                return name, step
        return None, 0

    def answer(self, handler, body: dict) -> None:
        messages = body.get("messages") or []
        chore = not body.get("tools")
        plan, step = (None, 0) if chore else self.where(messages)
        entry = {"t": stamp(), "model": body.get("model"), "plan": plan, "step": step,
                 "chore": chore, "n_messages": len(messages), "messages": messages,
                 "tools": [t.get("function", {}).get("name") for t in body.get("tools") or []],
                 "tool_specs": {t.get("function", {}).get("name"): t.get("function", {}).get("parameters") for t in body.get("tools") or []},
                 "tool_docs": {t.get("function", {}).get("name"): t.get("function", {}).get("description") for t in body.get("tools") or []}}
        with self.lock:
            self.log.append(entry)
        steps = self.plans.get(plan or "", [])
        spec = steps[step] if not chore and step < len(steps) else {"text": "ok."}
        if chore:
            spec = {"text": "Probe title"}
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        handler.send_header("Cache-Control", "no-cache")
        handler.send_header("Connection", "close")
        handler.end_headers()
        try:
            if spec.get("wait"):
                ev = self.event(spec["wait"])
                while not ev.wait(0.2):
                    # A comment line keeps the stream open and finds a closed one.
                    handler.wfile.write(b": wait\n\n")
                    handler.wfile.flush()
            entry["answered"] = stamp()
            if "tool" in spec:
                name, args = spec["tool"]
                handler.wfile.write(chunk({"role": "assistant", "content": None,
                                           "tool_calls": [{"index": 0, "id": f"call_{plan}_{step}",
                                                           "type": "function", "function": {
                                                               "name": name,
                                                               "arguments": json.dumps(args)}}]}))
                handler.wfile.write(chunk({}, "tool_calls", usage=True))
            else:
                handler.wfile.write(chunk({"role": "assistant", "content": spec["text"]}))
                handler.wfile.write(chunk({}, "stop", usage=True))
            handler.wfile.write(b"data: [DONE]\n\n")
            handler.wfile.flush()
        except (BrokenPipeError, ConnectionResetError) as exc:
            entry["aborted"] = f"{stamp()} {type(exc).__name__}"
        handler.close_connection = True

    def stop(self) -> None:
        for ev in list(self.events.values()):
            ev.set()
        self.server.shutdown()
        self.server.server_close()
```

### `common.py`

```python
"""Shared helpers of the probe and proof drivers."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import kit


def until(pred, timeout_s=30.0, step_s=0.05):
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        got = pred()
        if got:
            return got
        time.sleep(step_s)
    return None


def frames(run) -> list[tuple[float, str, dict]]:
    out = []
    for line in run.frame_lines():
        ts, way, body = line.split(" ", 2)
        try:
            out.append((float(ts), way, json.loads(body)))
        except ValueError:
            continue
    return out


def short(frame: dict, size=260) -> str:
    text = json.dumps(frame, separators=(",", ":"))
    return text if len(text) <= size else text[:size] + "..."


def procs(word: str) -> list[tuple[int, str]]:
    found = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode().strip()
        except OSError:
            continue
        if word in cmd and "procs(" not in cmd:
            found.append((int(pid), cmd))
    return found


def shell_calls(run, after_ts=0.0) -> list[dict]:
    """tool_call frames from the agent whose title or input names a shell command."""
    out = []
    for ts, way, f in frames(run):
        if way != "<" or ts < after_ts or f.get("method") != "session/update":
            continue
        u = f["params"].get("update", {})
        if u.get("sessionUpdate") in ("tool_call", "tool_call_update"):
            raw = u.get("rawInput") or {}
            if isinstance(raw, dict) and "command" in raw:
                out.append({"ts": ts, "status": u.get("status"), "id": u.get("toolCallId"),
                            "command": raw.get("command"), "session": f["params"].get("sessionId")})
    return out


def say(*parts):
    print(f"[{kit.stamp():8.3f}]", *parts, flush=True)


def dump_frames(run, since_ts=0.0, size=260, skip=("available_commands_update",)):
    for ts, way, f in frames(run):
        if ts < since_ts:
            continue
        kind = (f.get("params") or {}).get("update", {}).get("sessionUpdate") \
            if isinstance(f.get("params"), dict) else None
        if kind in skip:
            continue
        print(f"  {ts:.3f} {way} {short(f, size)}")


def requests_summary(model, size=160):
    for e in model.log:
        last = e["messages"][-1] if e["messages"] else {}
        print(f"  t={e['t']} model={e['model']} plan={e['plan']} step={e['step']} "
              f"chore={e['chore']} n={e['n_messages']} answered={e.get('answered')} "
              f"aborted={e.get('aborted')} last={last.get('role')}:"
              f"{json.dumps(kit.Model.text_of(last.get('content')) or last.get('tool_calls') or '')[:size]}")
```

### `probe_main.py`

```python
"""Probe, questions 1, 2, 3 and 6: Cancel, close and resume on a turn the agent began.

Run with loopback only: go.sh probe_main.py RUN_DIR
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kit  # noqa: E402
from common import (dump_frames, frames, procs, requests_summary, say, shell_calls,  # noqa: E402
                    until)

root = Path(sys.argv[1])
SHELL = "shell"
plans = {
    "bg": [
        {"tool": ("subagent", {"agent": "general", "description": "waiter",
                               "prompt": "PLAN:sub wait for the go"})},
        {"text": "P1-END."},
        {"tool": (SHELL, {"command": "sleep 3; echo one >> marks"})},
        {"tool": (SHELL, {"command": "sleep 3; echo two >> marks"})},
        {"tool": (SHELL, {"command": "sleep 3; echo three >> marks"})},
        {"text": "BG-DONE."},
    ],
    "sub": [{"wait": "sub_go", "text": "SUB-DONE."}],
    "next": [{"text": "NEXT-ANSWER."}],
}
model = kit.Model(plans)
run = kit.Run(root, model.port)
os.environ.clear()
os.environ.update(run.env)

from moxi_turns.acp import profiles  # noqa: E402
from moxi_turns.acp.host import launch  # noqa: E402

host, endpoint = launch(profiles.get("opencode"), cwd=run.proj, env=run.env)
answers = {}
try:
    sid = host.session_id
    say("session", sid, "version", host.agent_info.get("version"))
    say("sessions resolved", host._sessions)  # noqa: SLF001
    say("set model fake/m2 before the prompt:", host.option_set("model", "fake/m2"))
    d = endpoint.deliver("PLAN:bg start the waiter", by="proof")
    ended = endpoint.wait(d.id, "ended", 60)
    say("prompt ended", ended.outcome, repr(ended.answer))
    response_ts = time.time()
    time.sleep(1.0)
    say("let the subagent finish")
    model.event("sub_go").set()
    turn = until(lambda: endpoint.ledger.open, 30)
    say("turn the agent began:", turn and turn.turn_id, "self-started:",
        host._turn_self_started)  # noqa: SLF001
    one = until(lambda: [c for c in shell_calls(run) if "echo one" in (c["command"] or "")], 30)
    say("shell call 'one' seen:", one and one[0])
    time.sleep(0.8)
    sleeping = procs("sleep 3")
    say("sleep 3 running:", sleeping)
    say("set mode plan before the close:", host.option_set("mode", "plan"))
    t_cancel = time.time()
    t0 = time.monotonic()
    say("cancel ->", host.cancel())
    t1 = time.monotonic()
    close_answer = host._call("session/close", {"sessionId": sid})  # noqa: SLF001
    t2 = time.monotonic()
    params = {"cwd": host.cwd, "mcpServers": host.mcp.servers(host.env), "sessionId": sid}
    host._replaying = True  # noqa: SLF001 -- as _open_session(resume=True) does
    try:
        resumed = host._call("session/resume", params)  # noqa: SLF001
    finally:
        host._replaying = False  # noqa: SLF001
    t3 = time.monotonic()
    current = {o["id"]: o.get("currentValue") for o in (resumed or {}).get("configOptions", [])}
    say("close answered", close_answer, "resume answered keys", sorted(resumed or {}),
        "options right after resume:", current)
    set_model = host._call("session/set_config_option",  # noqa: SLF001
                           {"sessionId": sid, "configId": "model", "value": "fake/m2"})
    t4 = time.monotonic()
    set_mode = host._call("session/set_config_option",  # noqa: SLF001
                          {"sessionId": sid, "configId": "mode", "value": "plan"})
    t5 = time.monotonic()
    after = {o["id"]: o.get("currentValue") for o in
             (set_mode or {}).get("configOptions", [])}
    say("after the sets:", after)
    say(f"times: cancel {t1 - t0:.3f}s close {t2 - t1:.3f}s resume {t3 - t2:.3f}s "
        f"set model {t4 - t3:.3f}s set mode {t5 - t4:.3f}s; close..sets {t5 - t1:.3f}s")
    gone = until(lambda: not procs("sleep 3"), 5)
    say("sleep 3 gone after close:", bool(gone), procs("sleep 3"))
    time.sleep(10)
    marks = run.proj / "marks"
    say("marks after 10 s:", marks.read_text() if marks.exists() else "(no file)")
    later = [c for c in shell_calls(run) if c["ts"] > t_cancel]
    say("shell frames after the cancel:", later)
    reqs_after = [e for e in model.log if e["t"] > kit.stamp() - 10.5 - (t5 - t0)]
    say("model requests after the cancel:", [(e["plan"], e["step"], e["t"]) for e in reqs_after])
    open_turn = endpoint.ledger.open
    if open_turn is not None:
        say("release the turn:", host.release(open_turn.turn_id))
    before_next = len(model.log)
    t_next = time.time()
    d2 = endpoint.deliver("PLAN:next what came before?", by="proof")
    ended2 = endpoint.wait(d2.id, "ended", 60)
    say("next prompt ended", ended2.outcome, repr(ended2.answer))
    nxt = [e for e in model.log[before_next:] if e["plan"] == "next"]
    if nxt:
        e = nxt[0]
        texts = [(m["role"], kit.Model.text_of(m.get("content"))[:90] or
                  json.dumps(m.get("tool_calls"))[:120]) for m in e["messages"]]
        say("next request model:", e["model"], "messages:", len(e["messages"]))
        for row in texts:
            print("    ", row)
        sysmsg = " ".join(kit.Model.text_of(m.get("content")) for m in e["messages"]
                          if m["role"] == "system")
        say("plan marker in request:", "plan" in sysmsg.lower() and
            ("read-only" in sysmsg.lower() or "plan mode" in sysmsg.lower()),
            "tools:", e["tools"])
        allt = json.dumps(e["messages"])
        for marker in ("Plan mode", "plan mode", "READ-ONLY", "read-only", "Plan Mode"):
            if marker in allt:
                i = allt.index(marker)
                say("marker", marker, allt[max(0, i - 120):i + 160])
                break
    answer_frames = [(ts, f["params"]["sessionId"]) for ts, way, f in frames(run)
                     if way == "<" and ts > t_next and f.get("method") == "session/update"
                     and f["params"]["update"].get("sessionUpdate") == "agent_message_chunk"]
    say("answer chunks after the next prompt, by session:", answer_frames, "same id:",
        all(s == sid for _, s in answer_frames))
    print("\nREQUESTS")
    requests_summary(model)
    print("\nFRAMES (from the prompt's response on)")
    dump_frames(run, response_ts - 0.5)
    json.dump(model.log, open(root / "requests.json", "w"), indent=1)
finally:
    endpoint.stop("probe end")
    endpoint.wait_closed(15)
    model.stop()
    time.sleep(1)
    say("left running:", procs("opencode"), procs("sleep "))
```

### `probe_q5.py`

```python
"""Probe, question 5 (background subagent and background shell still running at a close),
and a control: Cancel alone on a turn the agent began.

go.sh probe_q5.py RUN_DIR q5|control
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kit  # noqa: E402
from common import dump_frames, frames, procs, requests_summary, say, shell_calls, until  # noqa: E402

root, what = Path(sys.argv[1]), sys.argv[2]
plans = {
    "q5": [
        {"tool": ("subagent", {"agent": "general", "description": "slow helper",
                               "prompt": "PLAN:sub5 wait"})},
        {"tool": ("shell", {"command": "sleep 8; echo bg >> marks5", "background": True})},
        {"text": "Q5-END."},
        {"text": "WOKE-AFTER-RESULT."},
        {"text": "WOKE-AGAIN."},
    ],
    "sub5": [{"wait": "sub5_go", "text": "SUB5-DONE."}],
    "bg": [
        {"tool": ("subagent", {"agent": "general", "description": "waiter",
                               "prompt": "PLAN:sub wait for the go"})},
        {"text": "P1-END."},
        {"tool": ("shell", {"command": "sleep 3; echo one >> marks"})},
        {"tool": ("shell", {"command": "sleep 3; echo two >> marks"})},
        {"tool": ("shell", {"command": "sleep 3; echo three >> marks"})},
        {"text": "BG-DONE."},
    ],
    "sub": [{"wait": "sub_go", "text": "SUB-DONE."}],
    "q5b": [
        {"tool": ("subagent", {"agent": "general", "description": "helper a",
                               "prompt": "PLAN:subA wait"})},
        {"tool": ("subagent", {"agent": "general", "description": "helper b",
                               "prompt": "PLAN:subB wait"})},
        {"tool": ("shell", {"command": "sleep 12; echo bgshell >> marks", "background": True})},
        {"text": "Q5B-END."},
        {"tool": ("shell", {"command": "sleep 3; echo one >> marks"})},
        {"tool": ("shell", {"command": "echo woke >> marks"})},
        {"tool": ("shell", {"command": "echo woke2 >> marks"})},
        {"tool": ("shell", {"command": "echo woke3 >> marks"})},
        {"text": "Q5B-DONE."},
    ],
    "again": [
        {"tool": ("subagent", {"agent": "general", "description": "helper c",
                               "prompt": "PLAN:subC wait"})},
        {"text": "AGAIN-END."},
        {"tool": ("shell", {"command": "sleep 1; echo seen >> marks"})},
        {"text": "AGAIN-DONE."},
    ],
    "subC": [{"wait": "evC", "text": "C-DONE."}],
    "subA": [{"wait": "evA", "text": "A-DONE."}],
    "subB": [{"wait": "evB", "text": "B-DONE."}],
}
model = kit.Model(plans)
run = kit.Run(root, model.port)
os.environ.clear()
os.environ.update(run.env)

from moxi_turns.acp import profiles  # noqa: E402
from moxi_turns.acp.host import launch  # noqa: E402

host, endpoint = launch(profiles.get("opencode"), cwd=run.proj, env=run.env)
try:
    sid = host.session_id
    if what == "control":
        d = endpoint.deliver("PLAN:bg start the waiter", by="proof")
        say("prompt ended", endpoint.wait(d.id, "ended", 60).answer)
        time.sleep(1.0)
        model.event("sub_go").set()
        turn = until(lambda: endpoint.ledger.open, 30)
        until(lambda: [c for c in shell_calls(run) if "echo one" in (c["command"] or "")], 30)
        time.sleep(0.8)
        t_cancel = time.time()
        say("cancel alone ->", host.cancel())
        time.sleep(12)
        marks = run.proj / "marks"
        say("marks 12 s after a cancel alone:", repr(marks.read_text() if marks.exists() else None))
        say("shell calls after the cancel:",
            [(c["command"], c["status"]) for c in shell_calls(run, t_cancel)])
        say("turn still open:", endpoint.ledger.open is not None)
        print("FRAMES after the cancel")
        dump_frames(run, t_cancel - 0.1)
    elif what == "q5c":
        d = endpoint.deliver("PLAN:bg start the waiter", by="proof")
        say("prompt ended", endpoint.wait(d.id, "ended", 60).answer)
        time.sleep(1.0)
        model.event("sub_go").set()
        until(lambda: endpoint.ledger.open, 30)
        until(lambda: [c for c in shell_calls(run) if "echo one" in (c["command"] or "")], 30)
        time.sleep(0.8)
        t_close = time.time()
        say("cancel ->", host.cancel())
        host._call("session/close", {"sessionId": sid})  # noqa: SLF001
        params = {"cwd": host.cwd, "mcpServers": host.mcp.servers(host.env), "sessionId": sid}
        host._replaying = True  # noqa: SLF001
        try:
            host._call("session/resume", params)  # noqa: SLF001
        finally:
            host._replaying = False  # noqa: SLF001
        if endpoint.ledger.open is not None:
            say("release:", host.release(endpoint.ledger.open.turn_id))
        time.sleep(1)
        d = endpoint.deliver("PLAN:again one more waiter", by="proof")
        e2 = endpoint.wait(d.id, "ended", 60)
        say("second prompt ended", e2.outcome, e2.answer)
        t_resp = time.time()
        time.sleep(1.0)
        model.event("evC").set()
        turn = until(lambda: endpoint.ledger.open, 8)
        say("after the reopening, a turn the agent began opens:", bool(turn))
        time.sleep(4)
        marks = run.proj / "marks"
        say("marks:", repr(marks.read_text() if marks.exists() else None))
        say("frames from the agent after the second response:",
            [(round(ts - t_resp, 3), (f.get("params") or {}).get("update", {}).get("sessionUpdate"))
             for ts, way, f in frames(run) if way == "<" and ts > t_resp])
        print("REQUESTS")
        requests_summary(model)
    elif what == "q5b":
        d = endpoint.deliver("PLAN:q5b start three", by="proof")
        say("prompt ended", endpoint.wait(d.id, "ended", 60).answer)
        time.sleep(1.0)
        model.event("evA").set()
        turn = until(lambda: endpoint.ledger.open, 30)
        say("turn the agent began:", bool(turn))
        until(lambda: [c for c in shell_calls(run) if "echo one" in (c["command"] or "")], 30)
        time.sleep(0.8)
        say("before cancel: procs", procs("sleep "), "subB open:",
            [e["plan"] for e in model.log if e["plan"] == "subB" and "answered" not in e])
        t_close = time.time()
        say("cancel ->", host.cancel())
        say("close ->", host._call("session/close", {"sessionId": sid}))  # noqa: SLF001
        params = {"cwd": host.cwd, "mcpServers": host.mcp.servers(host.env), "sessionId": sid}
        host._replaying = True  # noqa: SLF001
        try:
            res = host._call("session/resume", params)  # noqa: SLF001
        finally:
            host._replaying = False  # noqa: SLF001
        say("resume answered", sorted(res or {}))
        time.sleep(0.5)
        say("after the close: procs", procs("sleep "))
        if endpoint.ledger.open is not None:
            say("release:", host.release(endpoint.ledger.open.turn_id))
        time.sleep(1.5)
        say("let subagent B answer")
        model.event("evB").set()
        time.sleep(14)
        marks = run.proj / "marks"
        say("marks:", repr(marks.read_text() if marks.exists() else None))
        say("procs:", procs("sleep "))
        say("turn open now:", endpoint.ledger.open is not None)
        say("frames from the agent after the resume:",
            [(round(ts - t_close, 3), (f.get("params") or {}).get("update", {}).get("sessionUpdate"),
              f.get("method"))
             for ts, way, f in frames(run) if way == "<" and ts > t_close])
        print("REQUESTS")
        requests_summary(model)
        print("FRAMES from the cancel")
        dump_frames(run, t_close - 0.1, size=300)
    else:
        d = endpoint.deliver("PLAN:q5 start both", by="proof")
        say("prompt ended", endpoint.wait(d.id, "ended", 60).answer)
        time.sleep(0.5)
        say("running before the close: shell", procs("sleep 8"),
            "subagent request open:", [e["plan"] for e in model.log
                                       if e["plan"] == "sub5" and "answered" not in e])
        t_close = time.time()
        say("close ->", host._call("session/close", {"sessionId": sid}))  # noqa: SLF001
        params = {"cwd": host.cwd, "mcpServers": host.mcp.servers(host.env), "sessionId": sid}
        host._replaying = True  # noqa: SLF001
        try:
            res = host._call("session/resume", params)  # noqa: SLF001
        finally:
            host._replaying = False  # noqa: SLF001
        say("resume answered", sorted(res or {}))
        time.sleep(0.5)
        say("after the close: shell", procs("sleep 8"))
        time.sleep(1.0)
        say("let the subagent's model step answer now")
        model.event("sub5_go").set()
        time.sleep(10)
        marks = run.proj / "marks5"
        say("marks5 10 s later:", repr(marks.read_text() if marks.exists() else None))
        say("shell after:", procs("sleep 8"))
        say("frames from the agent after the resume:",
            [(round(ts - t_close, 3), (f.get("params") or {}).get("update", {}).get("sessionUpdate"))
             for ts, way, f in frames(run) if way == "<" and ts > t_close])
        print("REQUESTS")
        requests_summary(model)
        print("FRAMES from the close")
        dump_frames(run, t_close - 0.1, size=400)
        say("sessions in a list:", json.dumps(host._call("session/list", {"cwd": host.cwd}))[:1500])  # noqa: SLF001
    json.dump(model.log, open(root / "requests.json", "w"), indent=1)
finally:
    endpoint.stop("probe end")
    endpoint.wait_closed(15)
    model.stop()
    time.sleep(1)
    say("left running:", procs("opencode"), procs("sleep "))
```

### `probe_q4.py`

```python
"""Probe, question 4: turns' OpenCode plugin and a call guard before the close and after
the resume, by the main agent and by a subagent; and a woken agent's calls after it.

go.sh probe_q4.py RUN_DIR run        (loopback only)
warm.sh probe_q4.py RUN_DIR warm     (with the network, once: OpenCode installs its plugin package)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kit  # noqa: E402
from common import dump_frames, frames, procs, requests_summary, say, shell_calls, until  # noqa: E402

root, what = Path(sys.argv[1]), sys.argv[2]
SH = "shell"
plans = {
    "g": [
        {"tool": (SH, {"command": "echo forbidden main-before >> gmarks"})},
        {"tool": ("subagent", {"agent": "general", "description": "guard sub",
                               "prompt": "PLAN:gsub try it"})},
        {"tool": ("subagent", {"agent": "general", "description": "late waker",
                               "prompt": "PLAN:gwait wait"})},
        {"text": "G-END."},
        {"text": "G-WOKE."},
        {"tool": (SH, {"command": "echo forbidden woken-after >> gmarks"})},
        {"tool": (SH, {"command": "echo allowed woken-after >> gmarks"})},
        {"text": "G-WOKE-DONE."},
    ],
    "gsub": [{"tool": (SH, {"command": "echo forbidden sub-before >> gmarks"})},
             {"text": "GSUB-DONE."}],
    "gwait": [{"wait": "evG", "text": "GWAIT-DONE."}],
    "g2": [
        {"tool": (SH, {"command": "echo forbidden main-after >> gmarks"})},
        {"tool": (SH, {"command": "echo allowed main-after >> gmarks"})},
        {"tool": ("subagent", {"agent": "general", "description": "guard sub 2",
                               "prompt": "PLAN:gsub2 try it"})},
        {"text": "G2-END."},
        {"text": "G2-WOKE."},
    ],
    "gsub2": [{"tool": (SH, {"command": "echo forbidden sub-after >> gmarks"})},
              {"text": "GSUB2-DONE."}],
    "warm": [{"text": "WARM."}],
    "w": [
        {"tool": ("subagent", {"agent": "general", "description": "late waker",
                               "prompt": "PLAN:wwait wait"})},
        {"text": "W-END."},
        {"tool": (SH, {"command": "echo forbidden woken >> wmarks"})},
        {"tool": (SH, {"command": "echo allowed woken >> wmarks"})},
        {"text": "W-DONE."},
    ],
    "wwait": [{"wait": "evW", "text": "WWAIT-DONE."}],
}
model = kit.Model(plans)
fresh = not (root / "proj").exists()
run = kit.Run(root, model.port) if fresh else None
if run is None:
    # The warmed folder, with this run's model port.
    run = kit.Run.__new__(kit.Run)
    run.root, run.proj, run.frames = root, root / "proj", root / "frames.log"
    r = str(root)
    run.env = {"PATH": f"{r}/bin:{os.path.dirname(sys.executable)}:/usr/local/bin:/usr/bin:/bin",
               "LANG": "C.UTF-8", "HOME": f"{r}/home", "MOXI_HOME": f"{r}/moxi",
               "XDG_CONFIG_HOME": f"{r}/cfg", "XDG_DATA_HOME": f"{r}/data",
               "XDG_STATE_HOME": f"{r}/state", "XDG_CACHE_HOME": f"{r}/cache",
               "XDG_RUNTIME_DIR": f"{r}/run", "TMPDIR": f"{r}/tmp",
               "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
               "OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_MODELS_FETCH": "1",
               "PROOF_KEY": "made-up-key"}
    cfg = json.loads((root / "cfg/opencode/opencode.json").read_text())
    cfg["providers"]["fake"]["settings"]["baseURL"] = f"http://127.0.0.1:{model.port}/v1"
    (root / "cfg/opencode/opencode.json").write_text(json.dumps(cfg, indent=1))
    if run.frames.exists():
        run.frames.rename(root / f"frames-{int(time.time())}.log")
extra = {k: v for k, v in os.environ.items()
         if what == "warm" and k in ("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY",
                                     "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS")}
os.environ.clear()
os.environ.update({**run.env, **extra})

from moxi_turns import opencode_plugin  # noqa: E402
from moxi_turns.acp import profiles  # noqa: E402
from moxi_turns.acp.host import launch  # noqa: E402

if fresh:
    say(opencode_plugin.place(run.env))
    guard = root / "g.toml"
    guard.write_text('[[guard]]\nname = "g"\ncalls = { opencode = ["shell"] }\nwho = "any"\n'
                     'deny = "PROOF"\nmatch = { command = "forbidden" }\n')
    moxi = Path(sys.executable).parent / "moxi"
    out = subprocess.run([str(moxi), "config", "set", "turns", "guards.run",
                          json.dumps([str(guard)])], env=run.env, capture_output=True, text=True)
    say("config set:", out.returncode, out.stdout.strip(), out.stderr.strip()[-400:])
say("plugin points:", opencode_plugin.points(run.env))

t_launch = time.time()
host, endpoint = launch(profiles.get("opencode"), cwd=run.proj, env={**run.env, **extra})
try:
    sid = host.session_id
    say("launched", sid, "forced:", dict(host.process_config.forced),
        "free:", host.process_config.free, "plugin contact:", bool(host.process_config.plugin_contact),
        "guards:", [e.id for e in host.guards.entries])
    if what == "wake":
        d = endpoint.deliver("PLAN:w start a late waker", by="proof")
        say("prompt ended", endpoint.wait(d.id, "ended", 60).answer)
        time.sleep(0.5)
        t_close = time.time()
        say("close ->", host._call("session/close", {"sessionId": sid}))  # noqa: SLF001
        params = {"cwd": host.cwd, "mcpServers": host.mcp.servers(host.env), "sessionId": sid}
        host._replaying = True  # noqa: SLF001
        try:
            say("resume answered:", sorted(host._call("session/resume", params) or {}))  # noqa: SLF001
        finally:
            host._replaying = False  # noqa: SLF001
        time.sleep(0.5)
        say("let the late waker end")
        model.event("evW").set()
        time.sleep(8)
        marks = run.proj / "wmarks"
        say("wmarks:", repr(marks.read_text() if marks.exists() else None))
        say("turn open:", endpoint.ledger.open is not None)
        for entry in model.log:
            last = entry["messages"][-1] if entry["messages"] else {}
            if last.get("role") == "tool":
                print(f"  {entry['plan']}/{entry['step']} t={entry['t']}: "
                      f"{kit.Model.text_of(last.get('content'))[:200]!r}")
        print("FRAMES after the close")
        dump_frames(run, t_close - 0.1, size=300)
    elif what == "warm":
        d = endpoint.deliver("PLAN:warm hi", by="proof")
        say("warm prompt:", endpoint.wait(d.id, "ended", 120).answer)
    else:
        d = endpoint.deliver("PLAN:g try the guard", by="proof")
        e = endpoint.wait(d.id, "ended", 120)
        say("first prompt ended", e.outcome, repr(e.answer))
        time.sleep(3)
        if endpoint.ledger.open is not None:
            say("release a turn the agent began:", host.release(endpoint.ledger.open.turn_id))
        t_close = time.time()
        say("close ->", host._call("session/close", {"sessionId": sid}))  # noqa: SLF001
        params = {"cwd": host.cwd, "mcpServers": host.mcp.servers(host.env), "sessionId": sid}
        host._replaying = True  # noqa: SLF001
        try:
            say("resume answered:", sorted(host._call("session/resume", params) or {}))  # noqa: SLF001
        finally:
            host._replaying = False  # noqa: SLF001
        time.sleep(0.5)
        d = endpoint.deliver("PLAN:g2 try it again", by="proof")
        e = endpoint.wait(d.id, "ended", 120)
        say("second prompt ended", e.outcome, repr(e.answer))
        time.sleep(3)
        if endpoint.ledger.open is not None:
            say("release:", host.release(endpoint.ledger.open.turn_id))
        say("let the late waker (started before the close) end")
        model.event("evG").set()
        time.sleep(8)
        marks = run.proj / "gmarks"
        say("gmarks:", repr(marks.read_text() if marks.exists() else None))
        print("TOOL RESULTS the model saw")
        for entry in model.log:
            for m in entry["messages"]:
                if m["role"] == "tool":
                    pass
            last = entry["messages"][-1] if entry["messages"] else {}
            if last.get("role") == "tool":
                print(f"  {entry['plan']}/{entry['step']} t={entry['t']}: "
                      f"{kit.Model.text_of(last.get('content'))[:220]!r}")
        print("REQUESTS")
        requests_summary(model)
        print("PERMISSION FRAMES")
        for ts, way, f in frames(run):
            if f.get("method") == "session/request_permission" or (
                    way == ">" and "result" in f and isinstance(f["result"], dict)
                    and "outcome" in f["result"]):
                print(f"  {ts - t_launch:8.3f} {way} {json.dumps(f)[:400]}")
        print("FRAMES after the close")
        dump_frames(run, t_close - 0.1, size=300)
        print("INTERACTIONS")
        for iid, rec in host._interactions.items():  # noqa: SLF001
            print("  ", iid, rec.get("kind"), rec.get("title"), rec.get("how"), rec.get("by"),
                  json.dumps(rec.get("detail"))[:200])
    json.dump(model.log, open(root / f"requests-{what}.json", "w"), indent=1)
finally:
    endpoint.stop("probe end")
    endpoint.wait_closed(15)
    model.stop()
    time.sleep(1)
    say("left running:", procs("cli-linux-x64"), procs("sleep 1"), procs("sleep 3"))
```

### `proof.py`

```python
"""Last proof, on the real OpenCode 2.4.5 with this branch's host: Cancel on a turn the agent
began says once that the agent's work goes on, and Release ends the turn; Cancel on a turn a
prompt began says nothing more.

go.sh proof.py RUN_DIR
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kit  # noqa: E402
from common import procs, say, shell_calls, until  # noqa: E402

root = Path(sys.argv[1])
plans = {
    "bg": [
        {"tool": ("subagent", {"agent": "general", "description": "waiter",
                               "prompt": "PLAN:sub wait for the go"})},
        {"text": "P1-END."},
        {"tool": ("shell", {"command": "sleep 3; echo one >> marks"})},
        {"tool": ("shell", {"command": "sleep 3; echo two >> marks"})},
        {"tool": ("shell", {"command": "sleep 3; echo three >> marks"})},
        {"text": "BG-DONE."},
    ],
    "sub": [{"wait": "sub_go", "text": "SUB-DONE."}],
    "slow": [{"wait": "slow_go", "text": "SLOW."}],
    "next": [{"text": "NEXT-ANSWER."}],
}
model = kit.Model(plans)
run = kit.Run(root, model.port)
os.environ.clear()
os.environ.update(run.env)

from moxi_turns.acp import profiles  # noqa: E402
from moxi_turns.acp.host import launch  # noqa: E402


def moxi_lines(host):
    items = {}
    for item in host.chat()["items"]:
        items[item["id"]] = item
    return [(i.get("event"), i.get("text"), i.get("turn_id")) for i in items.values()
            if i["kind"] == "moxi"]


host, endpoint = launch(profiles.get("opencode"), cwd=run.proj, env=run.env)
try:
    say("version", host.agent_info.get("version"), "cancel_spares_own_work:",
        host.profile.cancel_spares_own_work)
    # A turn a prompt began: Cancel says nothing more.
    d = endpoint.deliver("PLAN:slow hold on", by="proof")
    until(lambda: [e for e in model.log if e["plan"] == "slow"], 30)
    say("cancel a prompt's turn ->", host.cancel())
    say("prompt's turn ended:", endpoint.wait(d.id, "ended", 30).outcome)
    model.event("slow_go").set()
    say("moxi lines so far:", moxi_lines(host))
    time.sleep(1)
    d = endpoint.deliver("PLAN:bg start the waiter", by="proof")
    say("prompt ended", endpoint.wait(d.id, "ended", 60).answer)
    time.sleep(1.0)
    model.event("sub_go").set()
    turn = until(lambda: endpoint.ledger.open, 30)
    say("turn the agent began:", turn.turn_id, host._turn_self_started)  # noqa: SLF001
    until(lambda: [c for c in shell_calls(run) if "echo one" in (c["command"] or "")], 30)
    time.sleep(0.8)
    say("cancel ->", host.cancel())
    time.sleep(0.3)
    say("cancel again ->", host.cancel())
    time.sleep(10)
    marks = run.proj / "marks"
    say("marks 10 s later:", repr(marks.read_text() if marks.exists() else None))
    say("turn still open:", endpoint.ledger.open is not None and
        endpoint.ledger.open.turn_id == turn.turn_id)
    say("release ->", host.release(turn.turn_id))
    for line in moxi_lines(host):
        print("   ", line)
    d = endpoint.deliver("PLAN:next and now?", by="proof")
    say("next prompt:", endpoint.wait(d.id, "ended", 60).answer)
finally:
    endpoint.stop("proof end")
    endpoint.wait_closed(15)
    model.stop()
    time.sleep(1)
    say("left running:", procs("cli-linux-x64"), procs("sleep 3"))
```

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 2fba9a24496970209a5e1cb07e5867509315bf56 .`
over both commits and the tree: **exit 0**. It printed nothing apart from uv's notes that
its `native-tls` setting is deprecated, which come from this sandbox's uv config. I also read
the build commit's diff myself: no home path, machine name, user name, token or key.

## At the end

A scan of every process's command line for `opencode`, `cli-linux-x64`, the probe's
drivers and `pytest` found none, and `ps` shows no zombie process. The scratch
worktree of the start commit is outside the repo, and nothing of it is committed.
