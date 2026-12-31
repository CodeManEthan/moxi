# Fix pass (tos-b6-f1)

Built in a cloud session on branch `claude/cloud-build-tos-b6-f1`, from the first builder's
16521b74751549bab4f79756e58256ec4b3a0e8a (the same files as 3e0099c9bd on the lead's computer).
The brief asks for this section in b6-build.md; here it is CLOUD-REPORT.md, put behind the
first builder's sections by the lead.

**The merge:** none. The brief's note says no merge of main, and the session's prompt
forbids fetching or merging main. Nothing of main is in this pass.

**The fix:** one commit, de8f95766 (`packages/ui/src/moxi_ui/gateway/verbs.py`, its two test
files, README, CHANGELOG). ui alone changes; no tunnel, core or page file.

**New tip:** the commit after de8f95766 on `claude/cloud-build-tos-b6-f1` is this report alone
(`cloud report [skip ci]`); the code tip is de8f95766.

## Each finding

- **L1 (major), fixed by putting back, the second of the lead's two ways.** tunnel can't ask
  first without a change in tunnel: `acts.add`'s plan calls the target's `upstream()`, and ui's
  `upstream()` refuses with `NotReady` until the shell holds the gateway's port (on TCP), so
  tunnel's lines and question can only come after the switch is set and the shell started.
  `enable` now reads, before it changes anything, whether the switch is on (`_switch_on`) and
  whether a shell answers (`_shell_up`). When the person's in-process add ends with no yes
  tunnel acted on (a no, a question cut short by Ctrl-C, or a plan that changed after the
  answer, L4), `_put_back` unsets the switch only if it was off before (`moxi.config.unset`, by
  `moxi ui gateway enable`, and says so) and stops the shell only if none ran before (ui's own
  `stop`). What was on stays on. A tunnel refusal before its question (a port taken, say) and a
  failure after a yes are left as before this pass (tunnel's own rollback; the gateway stays on
  without an address, as it did); the rule is for a no. The child path for a run that isn't the
  person's is unchanged: there the switch was on already (the core refuses the turn-on), and a
  75 needs the shell holding the port for the later yes.
  Tests: `test_on_and_a_no_puts_back_only_what_this_command_turned_on[False-False]` (both off
  before: both put back), `[True-False]` (only the switch on: only the shell stopped),
  `[True-True]` (both on: nothing touched), `test_on_stopped_at_the_question_puts_back_what_it_turned_on_and_stops`
  (the stop in the middle: KeyboardInterrupt at the question, switch put back, the interrupt
  raised), `test_on_with_a_tunnel_refusal_before_its_question_leaves_the_switch_as_before`
  (guard), and `test_on_for_the_person_shows_tunnels_lines_asks_once_and_says_the_address`
  now checks a yes puts nothing back.
- **L2 (major), fixed.** When the child refuses (exit 3), the command follows it with the whole
  command for the person: `To remove it, run this at your own terminal: moxi tunnel remove
  ui/gateway` (`REMOVE_PERSON`) for `disable`, and `To add it, run this at your own terminal:
  moxi ui gateway enable` (`ADD_PERSON`) for an `enable` that reaches the add child. The child's
  code is still the command's. The bridge test now looks for that whole line in stdout, not for
  the child's error name. Tests: `test_off_from_another_run_removes_through_the_child_and_keeps_its_exit_code[0,3,75]`,
  `test_on_from_another_run_adds_through_the_child_and_keeps_its_exit_code[0,3,75]` (the line
  comes on 3 only), `test_gateway_bridge.py::test_on_in_gateway_mode_passes_and_writes_no_unit`.
- **L3 (major), fixed.** `disable` for a run that isn't the person's goes to tunnel's child
  whether or not it has a terminal: ui's own question for that run, and the `_tty` seam, are
  gone. Test: `test_off_from_another_run_removes_through_the_child_and_keeps_its_exit_code`
  (a world with a terminal that would answer no: nothing is asked, the child runs).
- **L4 (major), fixed.** The confirm is now `_Asking`, which asks once. A second call, for a
  plan tunnel changed under its lock, asks nothing and raises `_Changed`; tunnel's `_run` makes
  that call outside its locks, before any change, so nothing was done. The verb refuses: `what
  tunnel would do changed after you answered, so nothing of it was done; run `moxi ui gateway
  enable` again to see it and answer` (or `disable`), exit 75, the same code as tunnel's own
  `Busy`. The old yes is never carried over. For `enable` it also puts back as L1. Test:
  `test_a_plan_that_changed_under_tunnels_lock_is_refused_and_never_asked_twice` (both verbs;
  the stand-in calls `confirm` again with new lines as tunnel's acts do).
- **L5 (minor), fixed.** `_tunnel_api` loads tunnel with `interface=2`; with a tunnel that
  offers only interface 1 it gives None, and the person's `disable` takes the road it had
  before: ui's question, then `moxi tunnel remove ui/gateway` as a child. `enable` already
  refuses a tunnel without interface 2 first. The daemon's own safety removal
  (`listener.remove_entry`, interface 1) is not touched. Test:
  `test_the_person_beside_a_tunnel_without_interface_two_keeps_the_childs_road` (stubs
  `moxi.modules.load` with interface 1 present and 2 absent, and uses the verbs' own
  `_tunnel_api`).
- **L6 (minor), fixed.** tunnel's errors are told by their family, `_family(api)`: the class just
  below `Exception` in the line of `api.NotReady`, which interface 2 exports (`TunnelError`).
  `isinstance` replaces the package of the concrete class. Test:
  `test_tunnels_errors_are_told_by_their_family_wherever_the_class_lives` (a subclass of
  `ApplyError` defined in the test is said as tunnel's; an exception whose class says it lives
  in `moxi_tunnel.acts` but is none of the family is raised unchanged).
- **L7 (minor), fixed as far as ui can; the rest needs tunnel.** A removal done here no longer
  restates the URL of ui's earlier read: tunnel's own lines (its plan, which with L4 is exactly
  the plan it carried out under its lock, so a Cloudflare entry's old Tailscale address and an
  undo of an unsettled replace show) are followed by `ui/gateway: removed, as the lines above
  say` (`REMOVED`). The add says the address tunnel returned with its own exposure; the test
  stand-in now returns `tailnet`, as tunnel does for an own-devices reach. A failure keeps
  tunnel's reason and fix, so the Cloudflare unit failure's `moxi tunnel repair` shows (as one
  line, joined by `; `, the way `api._done` gives it). **What tunnel would have to give for the
  rest:** `api.add` and `api.remove` drop the act's `Outcome.notes` on success, so the note
  after an undo (`its copy stays pending until moxi tunnel repair: …`) and the add's note on a
  kept foreign config can't be shown in process. tunnel would have to return the notes (or
  take a `say` callback for them), and give a failure's notes as a list rather than one
  `; `-joined reason. Tests: `test_off_for_the_person_says_what_tunnel_removed_not_its_own_earlier_read`,
  `test_off_for_the_person_removes_the_entry_here_with_one_question`,
  `test_on_for_the_person_shows_tunnels_lines_asks_once_and_says_the_address`.

**Each new test against the old code:** with the base `verbs.py` put back (and the stand-in's
old `__name__` restored, which the base code reads), 14 tests fail:
`test_on_and_a_no_puts_back_only_what_this_command_turned_on[False-False]` and `[True-False]`,
`test_on_stopped_at_the_question_puts_back_what_it_turned_on_and_stops`,
`test_a_plan_that_changed_under_tunnels_lock_is_refused_and_never_asked_twice`,
`test_on_from_another_run_adds_through_the_child_and_keeps_its_exit_code[0,3,75]`,
`test_off_from_another_run_removes_through_the_child_and_keeps_its_exit_code[0,3,75]`,
`test_the_person_beside_a_tunnel_without_interface_two_keeps_the_childs_road`,
`test_tunnels_errors_are_told_by_their_family_wherever_the_class_lives`,
`test_off_for_the_person_removes_the_entry_here_with_one_question`,
`test_off_for_the_person_says_what_tunnel_removed_not_its_own_earlier_read`; the bridge test
fails there too. `[True-True]` and the refusal-before-the-question test pass there, as guards.

**The decisions of the check:** M1 stays as accepted. M2 goes with L7 as far as ui can (the rest
is above); M4 goes with L5; M6 goes with L3; M7 goes with L1; all in de8f95766. M3's mechanism
is replaced by L6's. No Citations rows moved (this pass cites none). No new switch, setting or
deploy step; no page file changed, so no render test.

**Without the skills:** the module-shaping skill and the commit skill are not here. I read
CONTRIBUTING.md: no public name was added (`__all__` unchanged; the new constants sit beside
`OFF_QUESTION` and `OFF_KEPT`, the new helpers are module-private), comments and README say
what the code does now, and the commit carries no trailer and ends with `[skip ci]`.

### Tests and checks (all Linux, this sandbox, 4 cores, `-n 2`)

| Run | Result |
|---|---|
| `test_gateway_cli.py` at the base | 85 passed |
| ui whole suite (plain) at de8f95766, before the README/CHANGELOG words | 2332 passed, 16 skipped, 204 s |
| `test_contract.py` + every ui test that reads the README, after the words | 290 passed |
| `test_gateway_cli.py` + `test_gateway_bridge.py`, five times | 107 passed each time (about 18 s) |
| ui `-m browser`, Chromium: `-k gateway` | 31 passed, 2 skipped (81 s) |
| ui `-m browser`, Chromium: the first 14 `test_browser_*` files | 349 passed, 2 skipped (343 s) |
| ui `-m browser`, Chromium: the other 14 `test_browser_*` files | 277 passed, 7 skipped (487 s) |
| ui `-m browser`, Chromium: every other test file | 69 passed (89 s) |
| `moxi-dev check --only names packages/ui`; ruff on the touched files | pass |
| `moxi-dev check --only lint packages/ui` | pass (sync, import rules, deptry) |
| `moxi-dev check --static` at de8f95766 | exit 1, only from the first builder's CLOUD-REPORT.md (a stage tag and two sandbox home paths), which this report replaces; names, ruff, refs, pronouns, times, reads, starts pass |
| `moxi-dev check --static` with this report in place | exit 1, only the tags step, and only on this report's finding ids (the brief has each finding named by id); every code file passes, and machine passes. It clears when the lead moves this section into b6-build.md |

No red test in the code. A timed test failing only on its bound: none seen.

## The cloud session

- **The notes copy:** beside the moxi checkout, `moxi-notes`; 809M, 38,702 files (git ls-files
  and find agree). It was cloned before my first command, so its clone time can't be told.
  Read: `notes/designs/tunnel-own-servers/cloud-prompt-tos-b6-f1-fix.md`,
  `cloud-brief-tos-b6-f1-fix.md` (whole), `verify-b6-tos-b6-vb1.md` (whole), `b6-build.md`
  (whole), `design.md` (section 1 whole, section 7).
- **Sent to but not there:** the comms messages the brief cites (fleet-lead's word on the
  findings among them); the brief quotes their substance, so I went on from its text. The lead's
  helper scripts (vm-suite.sh, vm-static.sh, mini2-turn.sh) and the gate file: not needed here,
  replaced by the runs above. The module-shaping and commit skills: see above. None stopped the
  pass.
- **Not possible here:** the rounds commands (claim, next, check, merge-target, finish, switch;
  no switch to record); runs on mini-2, mac-1, mini-1 and mac1-vm and the moxi remote run;
  Firefox and WebKit runs and a render set; the commit skill's `moxi repo rules` and its
  Commit-Check trailer; the module-shaping skill.
- **Installed or worked around:** `/etc/uv/uv.toml` with native-tls, the user `checker`, uv and
  the CA bundle copied, tini from apt (about 1 minute together); Playwright wants Chromium
  revision 1248 and 1243 is preinstalled, so the 1248 names under the checker user's
  `~/.cache/ms-playwright` are symlinks to the 1243 folders (about 1 minute); the base's test
  stand-in read the API's `__name__`, so the run of the new tests against the old code put it
  back for that run only (a few minutes). Long runs went in the background with their logs in
  the checker user's home, and were waited on.
- **Times (UTC, 2026-12-31):** first command 04:15:02; fix pushed 04:29; last push, this
  report, about 04:56. Test and check runs took about 36 of the about 42 minutes of wall time
  (whole suite 3.4 min, browser parts 16.7 min, repeats 1.5 min, static check 3.1 min, twice,
  the rest short).
- **Token count** (taken 04:50 UTC, from this session's transcript under
  `/root/.claude/projects/`, once per message id): input 109, cache read 7,357,057, cache
  creation 144,132, output 42,497, 58 requests.

## Hand-in

state: done
left: none
owed: the changed test files on macOS and Windows, five times: on mac-1 and on mini-2, from the checkout, `uv run --locked python -m pytest packages/ui/tests/test_gateway_cli.py packages/ui/tests/test_gateway_bridge.py -n 2`
owed: the ui suite on macOS and Windows: on mac-1 and on mini-2, `uv run --locked python -m pytest packages/ui/tests -n 2`
owed: ui's browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/ui/tests -m browser -n 2 --browser firefox` and the same with `--browser webkit`
owed: the live runs of section 7 for this stage, on Linux, macOS and Windows, each in a throwaway install with no launcher and its own Moxi home, from a run with no terminal, saving `tailscale serve status --json` before and comparing after: on Linux and macOS `H=$(mktemp -d); env HOME=$H MOXI_HOME=$H/moxi XDG_CONFIG_HOME=$H/c XDG_STATE_HOME=$H/s XDG_DATA_HOME=$H/d XDG_CACHE_HOME=$H/k MOXI_ANCHOR_HOME=$H/anchor setsid moxi ui gateway enable </dev/null; echo $?` and the same with `disable` (with a recorded ui/gateway entry for the removal); on Windows, with the same variables set in the job folder, `Start-Process -Wait -NoNewWindow -PassThru -RedirectStandardInput NUL moxi -ArgumentList 'ui','gateway','enable'` then `disable`, reading `.ExitCode`. Each exits 3 and names the command for the person, and Tailscale's config reads the same.
owed: `moxi rounds check moxi/tunnel-own-servers B6 --wait` on the tip, by the lead or the queue
owed: L7's remainder needs tunnel: `api.add` and `api.remove` would have to give the act's notes on success (and a failure's as a list), for an undo's pending-copy note and a kept foreign config to show in process

All seven findings are fixed in de8f95766, L7 as far as ui can reach without a change in
tunnel; L1 takes the put-back way because tunnel plans the add only once the shell holds the
gateway's port. The ui suite and its Chromium browser tests are green on Linux.
