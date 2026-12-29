# B30 build: browsers' doctor rows and its short line

Round moxi/doctor-words, stage B30, role build. Base `c8606453674171f77c2b6a291c7bbf4991dbc972`, branch `claude/cloud-build-dw-b30` (the commission's branch is `browsers-rows`). Built in a cloud session; this file stands in for the round folder's `b30-build.md`.

## Slice 1: B30, the whole stage

**Commit:** `ff892d5d` browsers: sentence and split fix for each doctor warning.

**What it built.** Every `warn` and `fail` row of `packages/browsers/src/moxi_browsers/doctor.py` now gives `problem`, and its remedy as `fix_words` and `fix_command` (a list from the start, quoted by the core's `pasted_line`), or a ready-made `fix` beside `problem` where the text is a refusal's or another object's own. `module.py` gains `SHORT_SUMMARY = "browser profiles your agents may use"` (facts.md's line); no `SHOWN_ON`. `tests/rows-pending.txt` is removed, so contract check 10 now reads `doctor.py` whole. The changelog has one entry. The module docstring of `doctor.py` is brought in line (holds, profiles, network, and a paragraph on the sentence, the parts and person acts). `git grep` finds no other doctor `Row` or `record()` in the package. Each row's name, state, order, `detail` and the conditions for `warn`/`fail` are unchanged. `off` and `ok` rows are unchanged (the core drops `problem` there, and the check reads only `warn`/`fail`).

Files (14, under the cap of about 15): `doctor.py`, `module.py`, `CHANGELOG.md`, `tests/rows-pending.txt` (removed), and the tests `test_audit.py`, `test_cli_registry.py`, `test_display_linux.py`, `test_display_mac.py`, `test_guard_mcp.py`, `test_lock.py`, `test_network.py`, `test_open.py`, `test_requests.py`, `test_shim.py`. No new test file, no page file, one package.

**How who may act is kept.** `PERSON_RUNS`, `AGENT_ASKS` and `NO_TERMINAL` stay whole in the words, as true as before for each state of `requests.reach()`:

- A new helper `_person_act(words, command)` handles a person act whose command can stand alone (`repair-audit`, `shim`). While `requests.reach()` is true, an agent may run the command to ask the person. So it stands apart as `fix_command`, and the words say `<words>: PERSON_RUNS; AGENT_ASKS`. While reach is false, only the person may run it. So there is no `fix_command`, and the words name the command: `<words> with <line>: PERSON_RUNS`. A command only the person may run is never shown where an agent could take it as its own next step.
- `NO_TERMINAL` is still added by `_shut` on the audit rows while reach is false.
- `clear` always stays in the words, never as a command. It lifts a hold that a person must look at first, so run alone it removes a guard unchecked (section 3's rule).
- With one held profile, the command is `moxi browsers show NAME`. It is safe for anyone and shows why the profile is held. The words then name the clear. With several held profiles, the words give the show and the clear for each, and there is no command.

**Tests.** Each test that reaches a changed row asserts its `problem`, its whole `fix_words` and its `fix_command`. Each test also checks the reach states where the words depend on them. `pasted_line(doctor.REPAIR) == audit.REPAIR_COMMAND` holds the doctor's command list and the package's string together. Kinds covered:

- profiles: one of each kind of fault, two warning kinds at once, three warning kinds at once, and two failing kinds at once.
- network: one of each kind of fault, two kinds at once (a profile with no network recorded together with a network that can't be told, and a profile not on this computer's machines together with a profile with no network recorded), and several profiles of one kind.
- locks: each kind of fault alone, and two kinds at once.
- display, holds, audit, guard, shim, stores, places, accounts, the row `rows()` makes when a check raises, and the `places` fail row of `rows()`.

Runs, all on Linux in this sandbox (4 cores, `-n 2`, one run at a time):

- `uv run --locked python -m pytest packages/browsers/tests -n 2`: **806 passed, 31 skipped, 1 failed**. The failure is `test_network_live.py::test_this_systems_routes_read_cleanly`: this sandbox's IPv6 route can't be read (`[Errno 95] Operation not supported`). It fails the same way at the base (I stashed the change and ran it again: 1 failed). It is the sandbox, not this change.
- Browser tests: `-m browser packages/browsers/tests/test_watch_integration.py`: 1 passed (Chromium).
- `moxi-dev check --only names packages/browsers`: pass. `ruff check packages/browsers`: pass. The three FBT findings and the three MX3 names I added were fixed before the commit.
- `moxi-dev check --static`: exit 0, everything passes.
- `moxi-dev check --only lint packages/browsers packages/moxi-dev`: browsers passes (import contracts and deptry). moxi-dev fails on `tests/test_kit.py:960 DEP001 '_wmi'`. That file is not touched by this build, and the same lint run over the whole tree names only moxi-dev.
- No test I added or changed waits on time, a process or a socket, so the five repeats are not owed.

**What the next slice must know.** None follows. B22 can now count browsers' waiting list as gone.

## Every changed row

PR, AA and NT stand for `PERSON_RUNS`, `AGENT_ASKS` and `NO_TERMINAL`; "reach" is `requests.reach()[0]`. "ready" means the text is someone else's and stays `fix`. In the table, `; ` inside a cell is a literal separator in the words.

| row / fault | old remedy (fix) | problem | fix_words | fix_command |
|---|---|---|---|---|
| places (rows(), NoAccount) | exc.fix | Browsers can't use this account's folders, so it can't read its profiles | none | none; `fix` = exc.fix (ready) |
| any check that raises | none | This check stopped on an error, so what it checks is not known | Run the check again, and report the error the detail names if it comes back | `moxi doctor browsers` |
| holds, one held | `moxi browsers clear N: ` + person_runs | A profile is held, so it opens for no one until the person clears it | See why it is held, then clear it with `moxi browsers clear N`: PR[; AA] | `moxi browsers show N` |
| holds, several held | `clear A or clear B: ` + person_runs | Some profiles are held, so they open for no one until the person clears them | See why each is held, then clear it: for A, show A, then clear A; for B, ...; each clear: PR[; AA] | none |
| holds, hold file unreadable (one fix) | first.fix + `: ` + person_runs | A profile's hold file can't be read, so that profile stays shut / Some profiles' hold files can't be read, so those profiles stay shut | The person runs it at their own terminal, over SSH too[; AA] | none; `fix` = the file's own fix (ready) |
| holds, unreadable files with different fixes | first.fix only | (as above, plural) | Restore this account's access to each hold file that can't be opened, then repair the audit with `moxi browsers repair-audit`: PR[; AA] | none |
| holds, unreadable + others held | first.fix + person_runs | A profile's hold file can't be read and other profiles are held, so none of them opens / Some profiles' hold files ... and others are held, so none of them opens | (unreadable words); after that, see why N is held with show N, then clear it with clear N: PR (or the several form) | none; `fix` ready as above |
| locks, record unreadable | restore access to PATH | A profile's open record can't be read, so whether it is open is not known (plural form for several) | Restore this account's access to PATH | none |
| locks, record damaged (UNCERTAIN) | refused.fix | A profile's open record is damaged, so its next open is refused (plural) | none | none; `fix` = refused.fix (ready) |
| locks, session ended, browser runs (NEEDS_CLOSE) | refused.fix | A session ended while its browser still runs, so the profile can't open until it is closed (plural) | The close: PR[; AA] (Each close: ... for several) | none; `fix` = refused.fix (ready) |
| locks, left behind | the next open of N recovers it | A profile's open was left behind, and its next open recovers it (plural) | Nothing needs doing for N: its next open recovers it | none |
| locks, two kinds | the fixes joined | Some profiles' open records X, and others Y (three or more kinds: ... need settling, in more than one way) | own words joined by `; ` | none; `fix` = the refusals' fixes joined (ready), when any |
| audit, audit unreadable / state folder not writable | restore access to STATE, then repair-audit: person_runs (+NT) | Browsers' audit can't be read, so the profiles stay shut / Browsers' state folder can't be written, so its audit can't take new lines | Restore this account's access to STATE, then repair the audit with `moxi browsers repair-audit`: PR[; AA][; NT] | none |
| audit, repair owed or unfinished | repair-audit: person_runs (+NT) | A repair of browsers' audit is owed or didn't finish, so the profiles stay shut | reach: Repair the audit: PR; AA. No reach: Repair the audit with `moxi browsers repair-audit`: PR; NT | reach: `moxi browsers repair-audit`; no reach: none |
| audit, missing with profiles registered | same | Browsers' audit is missing though profiles are registered, so they stay shut | same | same |
| audit, damaged | same | Browsers' audit is damaged, so the profiles stay shut | same | same |
| audit, a profile with no history | same | A profile has no history in browsers' audit, so it stays shut | same | same |
| audit, hold file unreadable | first.fix: person_runs (+NT) | A profile's hold file can't be read, so that profile stays shut | The person runs it at their own terminal, over SSH too[; AA][; NT] | none; `fix` = first.fix (ready) |
| audit, hold file out of line (warn) | the next open or clear of the profile settles it | A profile's hold file doesn't match what the audit holds | Nothing needs doing: the next open or clear of the profile settles it | none |
| display, no provider | found.fix | This computer can't give an agent's browser a display of its own, so agents can't open a profile | none | none; `fix` = found.fix (ready) |
| display, a recorded display stopped | one joined text | A profile's separate display has stopped or no longer stays separate / Some profiles' separate displays have stopped or no longer stay separate | The next open of N recovers it and its display / The next open of each of them recovers it and its display | none |
| display, folder no open keeps | (same joined text) | A display folder is left that no open keeps / Some display folders are left that no open keeps | Remove PATH by hand once its display has ended, as it holds only a used key / Remove each display folder the detail names by hand ... | none |
| display, both | (same) | A display has stopped or doesn't stay separate, and a display folder is left over (singular or plural per half) | both words joined | none |
| guard, turns not installed | moxi install turns | The profile-open guard is on, but without turns nothing runs it, so agents' opens are refused | Install turns, which runs the guard | `moxi install turns` |
| guard, loader reports a problem | none | Turns can't load the profile-open guard, so agents' opens are refused | Correct what turns' guard loader reports, which the detail names | none |
| guard, turns doesn't run it | none | The profile-open guard is on, but turns doesn't run it, so agents' opens are refused | Write turns' hooks again, which makes it run the guard | `moxi install turns` |
| accounts | don't let agents open a signed-in profile... | Other people have accounts on this computer, and any of them can reach an agent's open browser | On a computer other people have accounts on, don't let agents open a signed-in profile | none |
| network, not among machines | add to N's machines: show N --machine-id prints its id | A profile doesn't list this computer among its machines, so agents can't open it here / Some profiles don't list ... their machines, so agents can't open them here | Print this computer's id, then add it to the machines of A and B in browsers' config | `moxi browsers show A --machine-id` |
| network, this computer's id unreadable | (same as above) | This computer's id can't be read, so agents can't open a profile here | Make this computer's id readable, as the detail says, then add it to each profile's machines in browsers' config | none |
| network, no network recorded / not on one | `record-network N --label LABEL: PR` | A profile doesn't record the network this computer is on, so agents can't open it for the web (plural) | Record the network this computer is on now, giving it a name in place of LABEL: `moxi browsers record-network N --label LABEL`; the record (each record): PR | none (LABEL is to fill in) |
| network, a route with no router or link address | the VPN text | This computer's network can't be told apart, so agents can't open profiles for the web | Turn off a VPN or exit node that carries all traffic while agents use a profile; a router that hasn't answered lately is asked again at the next open | none |
| network, no web route | the VPN text | This computer has no web route, so the network it is on can't be told | Connect this computer to a network, then check again | none |
| network, routes can't be read | the VPN text | This computer's network can't be read, so agents can't open profiles for the web | none (see decisions) | none |
| network, several kinds | fixes joined | Agents can't open some profiles here, for more than one reason (with a machine fault) / Agents can't open some profiles for the web, for more than one reason | each kind's words joined; a record waits for "Once this computer's network can be told" when the network can't be told | none |
| profiles, copy signal | register a store...; or clear NAME --signed-in-by-hand: PR | A profile's store looks like a copy of a signed-in store, so it can't be opened (plural) | Register a store you signed in to by hand in its place, or, for an account you did sign in to by hand, accept it: `moxi browsers clear N --signed-in-by-hand`; ...: PR | none (it vouches for a sign-in) |
| profiles, store unreadable | (same text) | A profile's browser store can't be read, so it can't be opened (plural) | Make the store readable again, as the detail says, or register a store you signed in to by hand in its place | none |
| profiles, accepted-accounts list unreadable | (same text) | A profile's list of the accounts you accepted by hand can't be read, so it can't be opened (plural) | Restore or mend the accepted-accounts file the detail names, or move it aside and accept the accounts again: clear N --signed-in-by-hand: PR | none |
| profiles, several failing kinds | (same text) | Some profiles can't be opened, for more than one reason | each kind's words joined | none |
| profiles, store empty or missing | open N yourself once and sign in by hand | A profile's browser store is empty or missing, so it holds no sign-in yet (plural) | Open A and B yourself once and sign in by hand | none |
| profiles, store not compared | none (fix was None) | A profile's store couldn't be compared with another store, so its copy check is incomplete (plural) | Make the store the detail names readable, so the copy check can compare it | none |
| profiles, browser program not found | exc.fix | A profile's browser program can't be found or used, so it can't be opened (plural) | none | none; `fix` = the refusals' fixes, once each (ready) |
| profiles, several warning kinds | fixes joined | Some profiles have an empty or missing store, an incomplete copy check and no browser program found (the kinds present) | the kinds' words joined | none; `fix` ready when a program is missing |
| stores | a copy ... is never registered; remove a copy ... | A browser store holds a sign-in, but no profile registers it / Some browser stores hold a sign-in, but no profile registers them | Remove a copy you made of a signed-in store, or leave a store of your own as it is: a copy is never registered | none |
| shim, a program gone / another install's Moxi | moxi browsers shim writes them again: PR | A shim finds no browser program to run past its folder / Some shims ... / A shim no longer runs this install's Moxi / Some shims ... / Some shims find no program to run past their folder, and some no longer run this install's Moxi | reach: Write the shims again: PR; AA. No reach: Write the shims again with `moxi browsers shim`: PR. Either way, with a program gone, add: writing them again removes each shim whose program has gone | reach: `moxi browsers shim`; no reach: none |
| shim, folder not first on PATH | add to WHERE: LINE | The shims' folder isn't first on this process's PATH, so the shims check nothing here | Add this line to WHERE, then start a new shell: LINE | none (a line for a file) |
| places (warn, moved folders) | browsers doesn't use moved folders ... | This process's environment moves one of browsers' folders (some of browsers' folders), so its acts and opens are refused | Unset the folder variables (NAMES) and run again: browsers doesn't use moved folders in this version, and unsetting them moves no data | none |

## Decisions the design left open

1. **Person-only commands hide while no request can reach the person** (weight: medium; forecloses nothing). For `repair-audit` and `shim`, `fix_command` is set only while `requests.reach()` is true. Otherwise the command sits in the words. This follows the note's "never shown so that an agent reads it as its own next step". The page shows Copy only in the reach state. `clear` and `record-network` are always words: `clear` lifts a guard, and `record-network` needs LABEL filled in.
2. **Holds' command is `show`, not `clear`** (medium; forecloses nothing). `clear` lifts a hold that a person must look at first, so section 3's rule keeps it in the words. `show` alone leaves nothing worse.
3. **`repair-audit` stands as a command of its own** (medium). Run alone, it keeps the damaged files, holds each profile for review and ends agents' opens. It lifts no guard and loses nothing, so it is a `fix_command` (in the reach state, by decision 1).
4. **Ready-made texts beside the who-words** (low; nothing lost on the page or in JSON). Some rows used to join a ready text with `PERSON_RUNS` in `fix`: holds' and audit's damaged hold file, and locks' `close` refusal. Each now gives the ready text as `fix` and the who-words as `fix_words`. The core keeps a given `fix` as it is, so the text output (`fix: <fix>`) no longer shows the who-words. The page, `--json` and `/api/doctor` carry both. The lead may want the core's text line to show `fix_words` beside a ready-made fix.
5. **Unreadable hold files with different fixes** (low). Before, the row showed only the first file's fix. Now, when the files need different fixes, it gives words naming both steps, so the access fix of every file is covered.
6. **Network: one `show --machine-id` for several profiles** (low). The id is the computer's, the same for every profile. The command names the first profile, and the words name all of them.
7. **Network: the VPN words only where they are true** (low). Before, the VPN remedy was shown for any reading problem. Now:
   - A route with no router or link address gets the VPN and router words.
   - No web route gets "connect".
   - A read that fails (an `Unsupported` system, or an `OSError` on the route or neighbour table) gets **no remedy**, since nothing true can be said to the person. This is a warn row with no fix.
   - When only machine faults are present, a reading problem is no longer added to the words, since no listed profile reached it. It shows once the machine is added.
8. **Profiles: two "can't be read" faults told apart** (low). An unreadable store and an unreadable accepted-accounts list get their own sentences and words. Before, both got the copy remedy, which can't mend either.
9. **"can't be opened" rather than "agents can't open"** for copied or unreadable stores and missing programs. `_open` refuses them for the person too (`cli.py` copy check and `engines.binary`). So the sentence says what the check found, not more.
10. **Network sentences say "for the web"**. A profile whose sites are all on this computer (`network.local_only`) is not checked at open. Its warning is still shown as before, so the sentence claims only opens to sites off this computer.

Restrictions or capabilities removed: none. `off` and `ok` rows are unchanged, among them `requests`, `open`, the guard's `off` row and the shim's `off` row.

## Rows no test reaches

All in `packages/browsers/src/moxi_browsers/doctor.py`. Each is a plural or combined form of a sentence whose singular form is asserted, picked by `len()` or by the set of kinds:

- holds, unreadable files with others held, plural: line 236
- locks, plural of each kind and three or more kinds: lines 265, 268, 272, 275, 292
- network, no network recorded, plural: line 624
- profiles, plural forms: lines 721, 724, 728, 731, 735
- profiles, store not compared alone: line 733
- shim, plural gone and plural stale: lines 927, 930
- places, plural moved: line 959. Which form a run takes depends on the test environment; the test asserts whichever applies.

## Windows and macOS (owed)

Changed test files: `test_audit.py`, `test_cli_registry.py`, `test_display_linux.py`, `test_display_mac.py`, `test_guard_mcp.py`, `test_lock.py`, `test_network.py`, `test_open.py`, `test_requests.py`, `test_shim.py`.

owed (Windows, mini-2):
`moxi remote run --system-temp --env UV_PYTHON=3.12 mini-2 -- uv run --locked --all-packages pytest packages/browsers/tests/test_audit.py packages/browsers/tests/test_cli_registry.py packages/browsers/tests/test_display_linux.py packages/browsers/tests/test_display_mac.py packages/browsers/tests/test_guard_mcp.py packages/browsers/tests/test_lock.py packages/browsers/tests/test_network.py packages/browsers/tests/test_open.py packages/browsers/tests/test_requests.py packages/browsers/tests/test_shim.py packages/browsers/tests/test_contract.py -n 2 -q -p no:cacheprovider`

owed (macOS, mac-1): the same command with `mac-1`.

Points to watch on Windows: the shim test's `path_lines` entry, which is PowerShell's; `pasted_line`'s PowerShell form in the words; and the locks test's damaged record written as `{`.

No deploy step, no switch (no setting added, nothing to run after landing).

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the checkout, 736M, 35,328 files outside `.git`. Its clone time can't be told from here (it was there at the first command).
- **Read from it** (in `notes/designs/doctor-words/`):
  - read whole: `cloud-prompt-b30.md`, `brief-b30-build-1.md`, `base-b30-1.md` (which holds the note's text), `note-b30.md`, `slices-b30.txt`
  - `design.md`: sections 1 to 9 and the B30 stage entry
  - `facts.md`: grep for browsers only
  - `lead-notes.md`: B25's lead read and the B10/B15 split
  - `verify-b12-dw-b12-vb1.md` and `verify-b13-dw-b13-vb1.md`: read whole
  - `verify-b28-dw-b28-vb1.md`: its first findings (L1, L2)
- **Not read:** `b25-build.md`. I read loadout's landed `doctor.py` and commit `b11675fa` in the moxi repo instead.
- **Files sent to but not in the copy:** none. The brief's `CONTRIBUTING.md` is in the moxi repo. I read it after writing the code, not before. Its naming rules were applied through `moxi-dev check --only names`, which passes.
- **What this session could not do:**
  - the rounds commands (claim, next, check, merge-target, finish, switch)
  - mini-2, mac-1 and `moxi remote run`
  - the commit step's `moxi repo rules` and its Commit-Check trailer. The commit has a plain message ending in `[skip ci]`.
  - the commit and module-shaping skills. Without them I followed CONTRIBUTING.md, loadout's landed row stage, and the contract and names checks. The module gains only `SHORT_SUMMARY`, the kind of surface `module-shaping` would weigh, and it matches the other row stages.
  - Firefox and WebKit runs, a render set, and a look at a render's picture. No page file changed, so no render test is owed.
- **Installed or worked around:**
  - uv with native TLS, the `checker` user, the CA bundle and tini: about 1 minute, in the background while I read the brief.
  - uv's first environment build for the tests: about 10 s.
  - Playwright's Chromium needed no link: the one browser test passed as it stood.
  - Two foreground waits were moved to the background by the harness. Both finished, and nothing of mine still runs.
- **Times (UTC):** first command 15:43:42. Last push: the report commit, right after 16:16. Test and check runs took about 14 minutes of the roughly 33-minute wall time. Most of that was `moxi-dev check --static` (183 s) and `--only lint` (about 2 min twice); the browsers suite took about 25 s a run.
- **Tokens,** from `/root/.claude/projects/-home-user/29eb8e25-560e-58cd-8e5e-72498a670083.jsonl`, taken at 16:15:44Z, summed once per message id:

  | input | cache read | cache creation | output | requests |
  |---|---|---|---|---|
  | 219 | 20,417,515 | 241,319 | 103,325 | 116 |

## Hand-in

state: done
left: none
owed: Windows run of the ten changed test files with test_contract.py (the command above, mini-2)
owed: macOS run of the same files (the same command with mac-1)
owed: moxi rounds check moxi/doctor-words B30 --wait at the tip, then the lead queues the finish (the builder does not run finish)
owed: Firefox and WebKit runs: none apply (browsers has no page; its one browser test ran in Chromium and passed)

The stage is built in one commit, `ff892d5d`, on `claude/cloud-build-dw-b30`. Every `warn` and `fail` row of browsers has its sentence and its fix in parts, the waiting list is gone, and the short line is there. The only red test, `test_network_live.py::test_this_systems_routes_read_cleanly`, is red at the base too, because this sandbox has no readable IPv6 route. moxi-dev's lint finding, `_wmi` in `tests/test_kit.py`, was there before this change, in a package this build doesn't touch.
