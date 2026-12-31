# B1 build: tunnel-person-yes (cloud session)

Branch `claude/cloud-build-tos-b1`, from `a9c5123697a20a2e1bdf387f41b418dbcc251caa`. The `ci/queue-a9c5123697a2-1186` ref
was gone; the commit was fetched by its id. No slice was on the branch before this session. Every run below was on
Linux (this cloud sandbox, 4 cores, Python 3.12), one pytest run at a time, at most `-n 2`.

## S1: who may say yes

Commit `cc290e25c` (tunnel: only the person's own run may say yes to an act).

Built:
- `packages/tunnel/src/moxi_tunnel/asking.py` (new): the act's command words (`command`), the person test
  (`is_person`, calling the core's `moxi.terminal.person()` when the act first asks), the person's confirm (the lines,
  `Go ahead? [y/N]`, `--yes` answers), and the refusal for any other run (`theirs`: exit 3, nothing changed, fix
  `run at your own terminal: moxi tunnel ...`).
- `cli.py`: `_asker` goes through `asking.asker`; `--yes` is read as nothing for any other run. The command printed for
  the person keeps the verb, the target and `--provider`, `--port`, `--hostname`, `--replace`, `--forget`, and leaves
  out `--yes`, `--json` and `--request`. The no-terminal fix no longer names `--yes`.
- `acts.py`: the not-confirmed refusal's fix is `run it again and answer y` (it named `--yes`). Every plan's lines start
  with the question of section 1's table, built in `confirm.py` (`add_question`, `switch_question`, `remove_question`,
  `forget_question`, `repair_question`).
- `api.py`: `add` and `remove(forget=True)` are refused for a run that isn't the person's, with the command to run;
  `remove` without `forget` is unchanged and open to every caller.
- Tests: tunnel's `conftest.py` gains an autouse `person` stand-in (True unless a test sets it False). New
  `tests/test_person.py`; `test_cli.py` loses the old no-terminal test (moved to test_person.py, where it now says no
  `--yes`); `test_cloudflare_step.py::test_a_switch_from_tailscale_to_cloudflare` checks the switch's question;
  `test_uninstall_build.py` adds through the install's own Python with its own ask, and first shows that the installed
  `moxi tunnel add alpha/gateway --yes` from that run exits 3, names the person's command and changes nothing.
  connector's `tests/test_uipage_address.py` helper `run` stands in for the person while it runs the table's commands
  (without it, 6 of its 16 tests fail: checked).

Tests: test_person.py (new): test_the_person_is_asked_once_and_their_answer_holds[y, n],
test_the_persons_yes_skips_the_question_on_every_verb, test_the_persons_no_to_a_remove_and_a_forget_leaves_the_address,
test_another_runs_add_changes_nothing_and_names_the_persons_command[3 cases],
test_another_runs_remove_forget_and_repair_change_nothing, test_an_add_already_on_needs_nobody,
test_a_refusal_before_the_question_asks_nobody, test_api_add_is_the_persons_alone, test_api_add_asks_the_person_as_before,
test_api_remove_forget_is_the_persons_alone_and_remove_is_anyones, test_every_act_starts_with_a_question,
test_the_questions_words, test_no_terminal_for_the_person_names_no_yes.

Runs: baseline tunnel at the base 378 passed (111 s). After S1: tunnel 393 passed (114 s); connector
test_uipage_address.py 16 passed; ui test_gateway_cli.py 94 passed; tunnel `-m build` test_uninstall_build.py 1 passed.
`moxi-dev check --only names` on tunnel and connector: pass; ruff: pass. The `--yes` help wording and one assertion in
test_cloudflare_step.py changed after that run and before the commit; both are in every later run.

For the next slice: `asking.asker` is the one place the CLI's confirm is chosen; `acts._run` is the one place an act asks.

## S2: the request

Commit `44d772958` (tunnel: a run that isn't the person's asks them through the launcher).

Built:
- `asking.py`: the launcher is loaded only through `moxi.modules.load("launcher", interface=12)`, with every call it
  uses (`ask_approval`, `end_approval`, `free_approval`, `read_approval`, `use_approval`, `words_limit`) or none; no
  import at module level and no new dependency. `request_ask` (another run, no `--request`): prints the lines, refuses
  words longer than `words_limit()` (no request, the person's command, exit 3; never cut), asks with the words = the
  lines joined by newlines and `digest` = sha256 of tunnel's record path, the act's command words and those words;
  `asked`/`again` exit 75 (`Waiting`, with `request`) and print the request's id, the launcher's lines and the command
  with `--request ID`; another call still sending it (the same `no-door` + `later` lines browsers reads) is left alone,
  exit 75; `no-door` with an id is ended (`end_approval`) and refused with the person's command, exit 3, as are no
  launcher, an older one and a launcher that raises. `RequestUse` (`--request ID`): before the locks
  `read_approval`: asked/untold exit 75, refused/expired/ended/used/unknown exit 3, another digest exit 3 ("what the act
  would do has changed since the person said yes"; fix: ask again). Under the locks `take` uses the yes
  (`use_approval` with the plan made there); `give_back` frees it (`free_approval`).
- `acts._run`: a confirm with `take` uses its yes under the locks once the plan there is the one confirmed; a plan
  changed under the locks asks again, which for a request reads the other digest and refuses; an act that raises with
  no record write made gives the yes back.
- `cli.py`: `--request ID` on add, remove and repair; with `--json` a waiting answer carries `request` beside `error`
  and `fix`. Docstring and exit codes updated.
- Tests: conftest's autouse `launcher` stand-in (no launcher unless a test sets one), `tests/fake_launcher.py` (the
  shared approval in memory with each state), new `tests/test_requests.py`.

Tests: test_requests.py (new): test_each_verb_asks_with_the_exact_lines_a_question_first[add, remove, remove --forget,
repair], test_the_words_are_the_lines_the_person_sees, test_the_waiting_json_answer_carries_the_request,
test_asking_again_gives_the_same_request_back, test_another_target_or_option_is_another_request,
test_no_launcher_names_the_persons_command, test_words_longer_than_the_launcher_takes_ask_nothing,
test_nobody_reached_ends_the_request, test_no_door_with_no_row_ends_nothing,
test_a_request_another_call_is_sending_is_left_alone, test_a_launcher_that_fails_names_the_persons_command,
test_a_yes_acts_once, test_a_yes_to_a_remove_and_a_forget[2], test_a_yes_to_a_repair,
test_each_state_the_launcher_gives[asked, untold, refused, expired, ended, used], test_an_unknown_request_is_refused,
test_a_yes_for_another_target_is_refused, test_a_plan_changed_before_the_locks_is_refused,
test_a_plan_changed_under_the_locks_is_refused, test_an_act_refused_before_it_changed_anything_gives_the_yes_back,
test_an_act_that_failed_after_a_change_keeps_the_yes_used, test_the_person_with_a_request_uses_it_too,
test_a_request_with_no_launcher_to_read_it.

Runs: test_requests.py + test_person.py 48 passed (15 s); tunnel whole 425 passed (128 s); ruff, names and refs pass.
One run in this slice gave connector's test_uipage_address.py and ui's test_gateway_cli.py to one pytest (110 passed),
against the rule of one package a run; both were run again apart in S3 (below), green.

For the next slice: B3's caller-only lines (a service that is off) go beside the request in `request_ask`, not into
the words; B3's service time goes into `asking.digest`'s payload.

## S3: what the check is worth, the changelog, the whole suites

Commit `733193da8` (tunnel: the README and the help say who says yes, and what that is worth).

Built: README's verbs table names `--request ID`; a new "Who says yes" section (the person, `--yes` for them alone,
the request and `--request`, the person's command where no request can be made, a module taking its own address off,
and what the check is worth: a slip stopped, no wall; any program of the user can call Tailscale or `cloudflared`, and
`ssh -t` reads as the person); exit codes and the `--json` `request`. The CLI's description says the same in short;
`--yes` help says it is the person's. CHANGELOG `## Unreleased` gains one bullet. The refusals claim no more than
"only the person can say yes to this, at their own terminal".

Runs (Linux, the tip's code):
- tunnel whole: 425 passed (124 s); tunnel `-m build`: 1 passed (8 s), and five more times 1 passed each (7.7 to 9.0 s:
  test_uninstall_build.py starts processes and was changed).
- connector whole: 1439 passed (37 s); connector `-m browser` in Chromium: 65 passed (132 s).
- ui tests/test_gateway_cli.py on its own: 94 passed (0.9 s).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass);
  `moxi-dev check --only lint packages/tunnel packages/connector`: lint pass, sync pass.
No page changed (no web/, page.py or pagehandlers.py), so no render test was due.

## Decisions the design left open

- **The questions for acts the table has no row for** (minor; forecloses nothing): a remove whose live config is
  already gone, and the undo of a replace that has not finished, read `Take away the address of KEY? Nothing of it
  works now; a yes clears it up.`; a repair counts the targets it acts on and the copies it settles (`Put 2 addresses
  right? ...`), and with only the cloudflared step reads `Put tunnel's config right? A yes changes only what is listed
  here.`
- **Own devices or the whole internet** (minor): an add's question goes by the entry's exposure, so a Cloudflare
  `own-devices` target reads "to the whole internet", which is where it is.
- **What the person's command keeps** (minor): the verb, the target, `--provider`, `--port`, `--hostname`,
  `--replace`, `--forget`; not `--yes`, `--json` or `--request`. The command given to `ask_approval` and the digest use
  the same words, so `--json` or `--yes` on the rerun don't change the digest.
- **The digest also binds tunnel's record path** (minor), as tracker's binds its store, so a yes for one Moxi home
  doesn't fit another.
- **Read before the locks, use under them** (minor): `read_approval` (interface 11, inside 12) compares the digest
  before the locks without spending the yes; `use_approval` spends it under the locks. A plan changed under the locks
  refuses through the same digest compare.
- **The person with `--request`** (minor): a `--request` is used whoever runs it; the person isn't asked again.
- **Another run still sees the lines** (minor): they print, on stdout (stderr with `--json`), beside the request or
  the refusal, as the person's run prints them.
- **The person test runs when the act first asks** (minor): an add already on, and a refusal in the plan, need no
  person test and exit as before.
- **No interface bump** (note): tunnel's module interfaces stay {1, 2}; `api.add` and `api.remove(forget=True)`
  refuse more callers but no name or signature changed. The design asked for none.

## Deploy step for the lead

None: no setting, preset or migration. Nothing off by default was added, so no switch to record.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, beside the checkout; 834M, 39610 files (git ls-files and find agree).
  Its clone time can't be told from here. Read: notes/designs/tunnel-own-servers/cloud-prompt-b1.md,
  brief-b1-build-1.md, note-b1.md, slices-b1.txt, lead-notes.md (whole), design.md (section 1 whole, section 7's
  table, tests and live checks, the data block's B1 rows). base-b1-1.md was not read past its line count: the brief's
  own text carried the commission, role, slices and lines. No file I was sent to was missing; no picture was named.
- **Not done here that the lead's computer does**: the `moxi rounds` commands (claim, next, check, merge-target,
  finish, switch); the Windows (mini-2) and macOS (mac-1) runs; the commit step's `moxi repo rules` and its
  Commit-Check trailer (commits carry no trailer and end in `[skip ci]`); the module-shaping and commit skills (I
  followed CONTRIBUTING.md: keyword-only bools, `exc`, sorted additions, the changelog rules, and kept the new public
  surface to what the design names: `--request` and the `request` field); Firefox and WebKit browser runs; render sets.
- **Installed or worked around**: uv's `native-tls` in /etc/uv/uv.toml, a `checker` user, uv and the CA bundle in
  /usr/local, tini from apt (about 1 minute together); the first `uv run` built the workspace (about 1 minute);
  Playwright asked for Chromium revision 1248 and 1243 was installed, linked under
  /home/checker/.cache/ms-playwright (about 1 minute). Runs past 2 minutes went to a background log, waited on.
  One `moxi tunnel --help` ran outside pytest with HOME=/home/checker but without MOXI_HOME, the XDG dirs and
  MOXI_ANCHOR_HOME pointed into the scratch folder; it printed help only.
- **Times (UTC)**: first command 12:50:05; last push 13:19 (the report commit). Test and check runs took about 14
  minutes of the wall time, about half of it.
- **Tokens** (taken 13:17:01 UTC, 86 requests): input 162, cache read 12,514,875, cache creation 188,824, output
  59,864.

## Hand-in

state: done
left: none
owed: tunnel's whole suite on macOS: ssh mac-1, in ~/moxi-work/<job id>: uv run --locked python -m pytest packages/tunnel -n 2 (the -m build test runs on Linux only)
owed: tunnel's whole suite on Windows: ssh mini-2, in $HOME\moxi-work\<job id>: uv run --locked python -m pytest packages/tunnel -n 2
owed: connector's whole suite on macOS and Windows: uv run --locked python -m pytest packages/connector -n 2, then uv run --locked python -m pytest packages/connector -m browser -n 2
owed: connector's browser tests in Firefox: uv run --locked python -m pytest packages/connector -m browser -n 2 --ui-browser firefox (WebKit skips test_browser_signin.py by its own rule)
owed: the live refusals of section 7 on Linux, macOS and Windows, below

The live refusals, each from a run with no terminal (stdin from /dev/null or `$null`), in a throwaway install with no
launcher and its own Moxi home, on a throwaway package's target, never on a public port, with no scheduled task or
service set up. On Linux and macOS (PowerShell's equivalents on Windows, `$env:` for each variable and `Remove-Item
-Recurse` at the end):

```sh
T=$(mktemp -d /tmp/mx-XXXXXX); export HOME=$T/home MOXI_HOME=$T/home/.moxi MOXI_ANCHOR_HOME=$T/home/anchor \
  XDG_CONFIG_HOME=$T/home/.config XDG_STATE_HOME=$T/home/.local/state XDG_DATA_HOME=$T/home/.local/share \
  XDG_CACHE_HOME=$T/home/.cache PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring
unset MOXI_USAGE_STATE_HOME CLAUDE_CONFIG_DIR; mkdir -p $HOME $MOXI_ANCHOR_HOME
uv build --wheel --out-dir $T/dist packages/moxi; uv build --wheel --out-dir $T/dist packages/tunnel
uv venv $T/venv; uv pip install --python $T/venv/bin/python $T/dist/*.whl
# the throwaway package: test_uninstall_build.py's ALPHA, written into $T/venv's purelib as that test does
tailscale serve status --json > $T/before.json
$T/venv/bin/moxi tunnel add alpha/gateway --port 18461 --yes </dev/null; echo "exit $?"   # 3, names the command
$T/venv/bin/python -c "from moxi_tunnel import record; record.commit({'alpha/gateway': record.Entry(reach='own-devices', provider='tailscale', host='$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')', port=18461, target=8461, state='on')})"
$T/venv/bin/moxi tunnel remove alpha/gateway --yes </dev/null; echo "exit $?"             # 3, names the command
$T/venv/bin/moxi tunnel remove alpha/gateway --forget --yes </dev/null; echo "exit $?"    # 3, names the command
$T/venv/bin/moxi tunnel repair --yes </dev/null; echo "exit $?"                           # 3, names the command
tailscale serve status --json > $T/after.json; diff $T/before.json $T/after.json && echo same
rm -rf "$T"
```

The record entry is written into the throwaway home only, on port 18461, which must not be in `before.json`'s `TCP`
(pick another free one if it is): its live config is absent, so remove, forget and repair plan an act, ask, and are
refused, without any Tailscale change. Each install leaves only `$T` (the venv, the wheels, the throwaway home with
tunnel's record) and is removed by `rm -rf "$T"` (Windows: `Remove-Item -Recurse -Force $T`).

Nothing of mine is still running. The scratch folder /home/checker and the sandbox go with the session; the logs in
it are not kept.
