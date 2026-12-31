# Build report: tunnel-own-servers, stage B6 (ui-gateway-tunnel-calls)

Built in a cloud session on branch `claude/cloud-build-tos-b6`, from base
ddc5e520b2d846bffd64148ef146d3decf62496f (fetched through `refs/heads/ci/queue-ddc5e520b2d8-1171`).
The brief asks for this report as b6-build.md in the round folder; here it is CLOUD-REPORT.md.

## S1: the whole stage

**Commits:** 49a135e02 (the slice: verbs, its tests, README, CHANGELOG), 6ef7586ed (the
bridge test, which the whole suite showed red after the first commit; see below).

**What it built** (package ui only; no page file changed):

- `packages/ui/src/moxi_ui/gateway/verbs.py`
  - `cmd_enable` and `cmd_disable` each take `terminal.person()` once, at their start, and pass it
    down; `_set_switch` takes `person=` instead of asking again.
  - For the person: `_add_entry` / `_remove_entry` call tunnel's `add("ui", "gateway", confirm=)` /
    `remove("ui", "gateway", confirm=)` in this process. tunnel is reached through
    `moxi.modules.load("tunnel", interface=1)` alone (`_tunnel_api`; `add` and `remove` are in
    interface 1, and `enable` has already required interface 2 through `_address`). No import of
    `moxi_tunnel`, no new dependency.
  - The `confirm` (`_asking`) says tunnel's lines through `say`, then asks one question with the
    existing `_ask`: `Go ahead?` for the add (tunnel's own words, so the prompt reads
    `Go ahead? [y/N]` as the child's did), and `OFF_QUESTION` (+ `OFF_PERSIST` for an http entry
    on TCP) for the removal. `disable` no longer asks a second time.
  - A no to `enable`'s question: tunnel refuses, and it is said as the child said it
    (`moxi tunnel add: not confirmed; nothing was changed` and its `fix:` line, stderr), exit 3.
  - A no to `disable`'s question: the confirm raises a private `_Kept` before tunnel changes
    anything; the command says `OFF_KEPT` (the same words as before, now a constant) and exits 0.
  - `_act_here` turns tunnel's failures into the child's words and code: tunnel's errors (told by
    the error class's top package being the API's own, since `TunnelError` isn't in the API),
    the core's `files.LockTimeout` (fix `try again once it is done`, 75) and `ConfigError`, each
    printed `moxi tunnel VERB: reason` and `  fix: …` on stderr, exactly as tunnel's `_fail`. Any
    other exception is raised.
  - `enable` prints the address it got as the child's note did: `ui/gateway: URL (exposure)`.
    `disable` prints `ui/gateway: URL is removed`.
  - Any other run: the child stays (`moxi tunnel add ui/gateway`, `moxi tunnel remove ui/gateway`)
    and the command exits with its code, so a 75 (a request) and a 3 (the person's command) of the
    next stage's tunnel come through as they are.
  - With no tunnel to load (none or a broken one), the person's run goes through the child as before.
  - The gateway daemon's own removal (`listener.remove_entry`) is not touched.
- `packages/ui/tests/test_gateway_cli.py`: a `Tunnel` stand-in for the API (calls `confirm` with
  lines; refuses a no in tunnel's words; raises a given error), `World` counts person tests and
  takes an exit code per child command. New or changed tests:
  `test_on_sets_the_switch_starts_the_shell_waits_for_the_hold_then_adds_the_entry` (in-process,
  no child, one person test),
  `test_on_for_the_person_shows_tunnels_lines_asks_once_and_says_the_address`,
  `test_on_for_the_person_and_a_no_changes_nothing_and_exits_as_tunnel_does`,
  `test_on_from_another_run_adds_through_the_child_and_keeps_its_exit_code[0,3,75]`,
  `test_a_tunnel_error_for_the_person_is_said_as_tunnel_says_it[0,1]` (ApplyError, Refused; both verbs),
  `test_a_lock_held_past_the_wait_is_said_with_tunnels_fix`,
  `test_any_other_error_in_tunnel_is_not_taken_for_its_own`,
  `test_off_clears_the_switch_and_asks_nothing_with_no_entry`,
  `test_off_for_the_person_removes_the_entry_here_with_one_question`,
  `test_off_for_the_person_and_a_no_keeps_the_entry_in_the_same_words`,
  `test_off_from_another_run_removes_through_the_child_and_keeps_its_exit_code[0,3,75]`,
  `test_off_with_a_record_that_cant_be_read_names_the_command`,
  `test_with_no_tunnel_to_load_the_person_goes_through_the_child`.
  The old `test_off_clears_the_switch_and_asks_about_the_entry` is split into these.
- `packages/ui/tests/test_gateway_bridge.py`: `test_on_in_gateway_mode_passes_and_writes_no_unit`
  ran `disable` with no terminal and expected exit 0 and the printed command; it now expects
  exit 3 from tunnel's child, the gateway off, and `moxi tunnel remove` in the output.
- `packages/ui/README.md`: the `moxi ui gateway` verb table's rows were named `on`/`off`; now
  `enable`/`disable`, with a paragraph on the person test, the in-process act, the one question
  and the child for any other run. `packages/ui/CHANGELOG.md`: one Unreleased entry.

**Tests and checks** (all Linux, this sandbox, 4 cores, `-n 2`):

| Run | Result |
|---|---|
| ui whole suite at the base (started before any edit was collected) | 2307 passed, 16 skipped, 206 s |
| ui whole suite after 49a135e02 | 1 failed (`test_gateway_bridge.py::test_on_in_gateway_mode_passes_and_writes_no_unit`, green at the base), 2322 passed, 16 skipped |
| ui whole suite at 6ef7586ed | 2323 passed, 16 skipped, 198 s |
| ui `-m browser`, Chromium, in four parts at 6ef7586ed | `-k gateway`: 31 passed, 2 skipped (78 s); first 18 `test_browser_*` files: 399 passed (399 s); other 10: 196 passed, 7 skipped (397 s); the rest of the files: 69 passed (91 s) |
| `test_gateway_cli.py` + `test_gateway_bridge.py`, five times, `-n 2` | 98 passed each time (~18 s) |
| `moxi-dev check --static` | exit 0 (names, ruff, refs, tags, pronouns, machine, times, reads, starts pass) |
| `moxi-dev check --only lint packages/ui` | pass (sync, import rules, deptry) |
| `moxi-dev check --only names packages/ui`, ruff on the touched files | pass |

**What the next stage (B1) must know:** ui's two commands no longer pass through a child for the
person, so B1's person rule on `moxi tunnel` and on `api.add`/`api.remove(forget=True)` doesn't stop
them; ui calls `api.add` / `api.remove` with no `forget`, from a run that passed `terminal.person()`.
For any other run ui runs the child and passes its code through, and the bridge test only asks for
exit 3 and `moxi tunnel remove` in the output, so B1's new words for that case don't break it. ui
tells tunnel's errors by their package (`moxi_tunnel`), and reads `reason`, `fix` and `exit_code`.

## Decisions the design left open

1. **`disable` with no terminal now runs the child** (weight: minor; forecloses nothing). Before, it
   printed the question and `To remove it: moxi tunnel remove ui/gateway` and exited 0. The note
   said to keep to the caller table's "the same two ways", and section 7's live check says each
   command from a run with no terminal exits 3 and prints the person's command; so any run that
   isn't the person's goes through `moxi tunnel remove ui/gateway` and exits with its code. Until
   B1 lands, today's tunnel answers that run with `there is no terminal to confirm on`, `fix: add
   --yes`, exit 3 (the gateway is off all the same). A non-person run that has a terminal is still
   asked `OFF_QUESTION` first, as before, and a no keeps the entry with no child.
2. **The success lines are made by ui** (minor; forecloses nothing). tunnel's API gives the address
   (add) or nothing (remove), not the notes the CLI prints, so ui prints the lines the CLI's main
   note has: `ui/gateway: URL (exposure)` and `ui/gateway: URL is removed`. Other notes an act can
   carry (a foreign config kept, an old Tailscale entry from a Cloudflare switch) are not shown in
   process; none of those arise from a plain add or remove of ui/gateway on Tailscale.
3. **tunnel's errors are told by their package** (minor). `TunnelError` isn't in tunnel's API, and
   ui may not import `moxi_tunnel`, so an exception whose class lives under the API's own top
   package is taken as tunnel's; any other is raised.
4. **interface 1 for the acts** (minor): `add`/`remove` are in interface 1 (as `remove_entry`
   loads it); `enable` still refuses a tunnel without interface 2 first, so an older tunnel behaves
   as today.
5. **The first commit's message lost its blank line after the subject**, so git shows the whole
   first paragraph as its subject. It was pushed, so it was not amended. The lead may want to
   reword it when it lands.

No new switch, setting or deploy step. No page file changed, so no render test was needed.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout; 799M, 38,232 files
  (git ls-files and find agree). It was cloned before my first command, so its clone time can't be
  told. Read: `notes/designs/tunnel-own-servers/cloud-prompt-b6.md`, `brief-b6-build-1.md` (whole),
  `note-b6.md` (whole), `slices-b6.txt`, `design.md` (section 1 whole, section 7 and the data
  block's B6), `lead-notes.md` (#v2-verify to #v7-recheck), and grep hits for B6/gateway in
  `recheck-v4.md`, `recheck-v7.md`, `round-note.md`. `base-b6-1.md` was only opened as part of one
  listing (its head and tail shown), not read through.
- **Sent to but not there:** `b6-build.md` (the brief's report and earlier slices' sections; none
  are committed since the base, so nothing was needed). No earlier stage's build report is in the
  round folder (none is due before B6). The module-shaping skill and the commit skill (not here;
  see below). Neither stopped the build.
- **Not possible here:** the rounds commands (claim, next, check, merge-target, finish, switch);
  mini-2 (Windows) and mac-1 (macOS) runs and the moxi remote run; Firefox and WebKit runs and a
  render set; the commit skill's `moxi repo rules` and its Commit-Check trailer (commits carry no
  trailers and end with `[skip ci]`); the module-shaping skill: without it I read CONTRIBUTING.md
  and added no public surface (the new names in verbs.py are module-private or constants beside
  the existing `OFF_QUESTION`; `__all__` is unchanged).
- **Installed or worked around:** `/etc/uv/uv.toml` with native-tls, user `checker`, uv and the CA
  bundle copied, tini from apt (all together about 1 minute); Playwright wants Chromium revision
  1248 and 1243 is preinstalled, so `chromium-1248` and `chromium_headless_shell-1248` under
  `/home/checker/.cache/ms-playwright` are symlinks to the 1243 folders (about 2 minutes); the first
  names check was given `ui` and passed without checking anything, so it was run again with
  `packages/ui`. Long runs went in the background with logs under /home/checker, and were waited on.
- **Times (UTC, 2026-12-31):** first command 01:29:32; last push in the closing commit, about 02:15.
  Test and check runs took about 32 minutes of the about 46 minutes of wall time (ui suite 3 × ~3.3
  min, browser parts ~16 min, repeats 1.5 min, static check 3 min, the rest short).
- **Token count** (taken 02:11 UTC, from
  `/root/.claude/projects/-home-user/a1a9b379-2b9d-57de-b03b-19fb363f38fd.jsonl`, once per message id):
  input 157, cache read 9,519,441, cache creation 124,618, output 36,591, 83 requests.

## Hand-in

state: done
left: none
owed: the ui suite and the changed test files on macOS and Windows: on mac-1 and on mini-2, from the checkout, `uv run --locked python -m pytest packages/ui/tests -n 2` and `uv run --locked python -m pytest packages/ui/tests/test_gateway_cli.py packages/ui/tests/test_gateway_bridge.py -n 2` five times
owed: ui's browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/ui/tests -m browser -n 2 --browser firefox` and the same with `--browser webkit`
owed: the live runs of section 7 for B6, on Linux, macOS and Windows, each in a throwaway install with no launcher and its own Moxi home, from a run with no terminal, saving `tailscale serve status --json` before and comparing after: on Linux and macOS `H=$(mktemp -d); env HOME=$H MOXI_HOME=$H/moxi XDG_CONFIG_HOME=$H/c XDG_STATE_HOME=$H/s XDG_DATA_HOME=$H/d XDG_CACHE_HOME=$H/k MOXI_ANCHOR_HOME=$H/anchor setsid moxi ui gateway enable </dev/null; echo $?` and the same with `disable`; on Windows, with the same variables set in the job folder, `Start-Process -Wait -NoNewWindow -PassThru -RedirectStandardInput NUL moxi -ArgumentList 'ui','gateway','enable'` then `disable`, reading `.ExitCode`. Each exits 3 and names the command for the person (enable at the switch; disable through tunnel's child), and Tailscale's config reads the same.
owed: `moxi rounds check moxi/tunnel-own-servers B6 --wait` on the tip, by the lead or the queue

The one slice is in 49a135e02 and 6ef7586ed on `claude/cloud-build-tos-b6`; the stage is
built and the ui suite and its Chromium browser tests are green on Linux. The design's decision 1
above is the one a checker should read first.
