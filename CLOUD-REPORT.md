# Build report: connector's doctor rows, short line and server's words

Branch `claude/cloud-build-dw-b29`, from base `c8606453674171f77c2b6a291c7bbf4991dbc972`.
This is one slice: the whole stage, in one package, `packages/connector`. No page file changed.

## Slice 1: the whole stage

**Commit:** `9bdea706` "connector: give the doctor rows their sentences and words".

**What it built**

- `src/moxi_connector/doctor.py`: each row that can be `warn` or `fail` now passes `problem`
  and gives its remedy in parts, using a small `Fault` (sentence, words, command as a tuple)
  and one helper, `_row`. No row's name, state, order or `detail` changed, and when a row
  warns or fails did not change either. The constants `ADDRESS_FORWARDS`, `NO_ADDRESS`,
  `EDGE_WARN`, `NO_PROVIDER`, `NO_GATE`, `STALE` and `STALE_KEY` keep their text. They are
  still each row's `detail`, and `moxi connector status`, `moxi connector grants`
  (`stale_lines`) and the tests print or read them. Their sentence and remedy now sit
  beside them in parts, as `Fault` constants. `Snapshot` gains `silence` (last field,
  default None), which `take()` fills. The module docstring's table still holds; it gains
  a paragraph on the words.
- `src/moxi_connector/checks.py`: `silence(exc)` names what the control socket did in place
  of answering: `cold` (`NotServing`), `late` (`Timeout`), `odd` (`NotRpc`, `RpcError`, or
  an answer that is no mapping) or `broken` (anything else). `SILENCES` gives each kind its
  sentence, words and command. The health row (`server`) and the doctor's `process` row
  share them. `RESTART` stays as it was, because `cli.py` prints it as the fix of
  `moxi connector check`'s refusal. The new `RESTART_WORDS` holds the words for a restart.
- `src/moxi_connector/daemon.py`: the listen record has `LISTEN_FAULTS`, one entry for each
  `Taken.why` (`port-taken`, `bind-failed`, `supervised`, `failed`), and passes
  `problem`/`fix_words`/`fix_command`. The core's record row then adds the clear command.
- `src/moxi_connector/module.py`: `SHORT_SUMMARY = "an MCP server for the Claude apps"`,
  `ANNOUNCES` goes from 5 to 6, and the `server` daemon gains `title` "Connector door",
  `purpose` "Serves the public MCP door that chat apps reach this computer's tools
  through." and `needed_by` "Chat apps get no answer from the connector's tools until it
  runs again." The module announces no `SHOWN_ON`. A test holds `units.digest` equal with
  and without the words.
- `tests/rows-pending.txt` is removed. `CHANGELOG.md` has two entries under Unreleased.
- `git grep` found no other core `Row(` or `doctor.record(` in the package's `src/`
  (`providers.py` makes `StatusRow`, a different type, and it is left as it is).

**Files changed (9):** `CHANGELOG.md`, `src/moxi_connector/{checks,daemon,doctor,module}.py`,
`tests/rows-pending.txt` (removed), `tests/test_control.py`, `tests/test_doctor.py`,
`tests/test_grants.py`. The note expected 12 to 14. `test_facilitate.py`,
`test_withheld.py`, `test_join_comms.py`, `test_cli.py` and `test_times.py` reach these
rows only through `detail`, `fix` or `state`, all still true, so they stayed unchanged.

### Every changed row

"Restart words" below means `restart the connector's server, which cuts the calls chat
apps have in hand`. `{m}` stands for the module's name. Every command is held as
`pasted_line` makes it.

| row | when | old remedy | sentence (`problem`) | words (`fix_words`) | command |
|---|---|---|---|---|---|
| address (switch off) | tunnel's entry on | `moxi tunnel remove connector/mcp` | A public address forwards to the connector's port, which nothing of yours holds while it is off | Remove the address, so nothing on the internet reaches that port. Chat apps you connected can't reach the connector until you add an address again, or turn the connector on to serve this one | `moxi tunnel remove connector/mcp` |
| process | nothing listens (`NotServing`) | `moxi install connector` | Nothing listens on the connector's control socket, so its door may have stopped | Install the connector again, which starts its door if it has stopped | `moxi install connector` |
| process | no answer in time (`Timeout`) | the same | The connector's control socket gave no answer in time, so its door may be stuck or busy | Check again in a moment. If it still gives no answer, restart words | `moxi doctor connector` |
| process | something else answered (`NotRpc`, `RpcError`, a non-mapping answer) | the same | Something answered on the connector's control socket, but not with the door's status | A door left running from an older version answers this way: restart words | none |
| process | any other failure (other `IpcError`, `OSError`; also a snapshot made without `silence`) | the same | Moxi could not use the connector's control socket, so whether its door serves is not known | Check again in a moment. If it still fails, restart words | `moxi doctor connector` |
| server (HEALTH) | the same four kinds, from the exception | `moxi install connector` | the same four sentences | the same | the same |
| address (on) | no `public_url`, no tunnel entry | `moxi tunnel add connector/mcp` | The connector is on but has no public address, so chat apps cannot reach it | Add its address with tunnel, or set public_url in the connector's settings to an address you run yourself | `moxi tunnel add connector/mcp` |
| address (on) | a tunnel entry that gives no address (not `on`, or not to the internet) | the same | The tunnel entry for the connector gives no public address yet, so chat apps cannot reach it | See tunnel's status, which names the entry's state and where it reaches | `moxi tunnel status` |
| address (on) | `public_url` set but doesn't read | the same | The connector's public_url setting is not an address it can serve, so chat apps cannot reach it | Set public_url to an https address with a host name and no path, or remove it to use tunnel's address. The connector's settings show it | `moxi config connector` |
| port | a port outside `REACHED_PORTS` | none | The connector's address uses a port chat apps are not known to reach | Give the connector an address on a port the detail names, through tunnel or public_url in the connector's settings | none |
| edge | no check run | `moxi connector check` | The connector's address is behind an edge that may turn chat apps away, and no check has tried it | Check the address from outside, as a chat app reaches it | `moxi connector check` |
| edge | last check failed | the same | The last check of the connector's address failed, so chat apps may not get through | Let the apps' user agents through your edge, Claude-User and Google's among them (a Cloudflare quick tunnel can't), then check the address again | `moxi connector check` |
| edge | last check passed | the same | The connector's edge let the last check through, but is not one known to keep letting chat apps in | Check the address again when an app says it can't reach the server, since an edge may change what it lets through | `moxi connector check` |
| providers (`fail`) | one failed start | none | The tools the `{m}` module gives the connector could not start, so they are not served | See the `{m}` module's own checks, which may say why. Once it is mended, restart words, so it starts them again | `moxi doctor {m}` |
| providers (`fail`) | one refused entry | none | The tools offered to the connector as `{m}` were refused, so they are not served | Update the package the detail names, or install it again: the connector cannot take its tools as they are | none |
| providers (`fail`) | one clash, two (more) modules | none | Two (Several) modules declare a tool named `{tool}`, so the connector serves it from none of them | Keep the tool in one of the modules the detail names: update the others, or uninstall them, which takes away their own tools too | none |
| providers (`fail`) | several of those | none | The tools of several modules are not served, for the reasons the detail names | Take the detail's parts one by one: each names a module or a tool and why the connector does not serve it | none |
| providers (`warn`) | no provider entry at all | none | No installed module gives the connector tools, so it serves none | Install a module that gives it tools, such as notes, memory or comms, if chat apps should have them | none |
| providers (`warn`) | entries, none started yet (`loaded`, `stopped`) | none | The modules that give the connector tools have not started them, so it serves none | Check again in a moment, since the door may still be starting them | `moxi doctor connector` |
| mint gate | no gate | `moxi install comms --with connector` | No code or key can be minted, because no running module can tell an agent session from your terminal | Install comms with the connector, which gives that check. If comms is installed, the providers row says why its tools did not start | `moxi install comms --with connector` |
| grants | stale sign-ins only | none | The connector's address changed, so a sign-in made at the old one is refused | In each app that signed in before the change, remove the connector and add it again with the new address. That ends the old sign-in, which works only if the old address comes back | none |
| grants | stale keys only | none | The connector's address changed, so a key minted for the old one is refused | Mint a new key with moxi connector key --identity NAME, putting the identity the old key acted as in place of NAME, and give it to the app in place of the old key | none (`--identity` is required, so the line has a part to fill in) |
| grants | both | none | The connector's address changed, so sign-ins and keys made for the old one are refused | In each app that signed in before the change, remove the connector and add it again with the new address, which ends the old sign-in; for each key, mint a new one with moxi connector key --identity NAME, putting the old key's identity in place of NAME, and give it to the app | none |
| a provider's own status row | its module found among the answer's providers | none | The `{m}` module reports a fault (a warning) about the tools it gives the connector | Read the detail, which the `{m}` module wrote, and see that module's own checks for more | `moxi doctor {m}` |
| a status row with no known module | | none | A module that gives the connector tools reports a fault (a warning) about them | Read the detail, which is that module's own words | none |
| `{m}` (connector's own) | `its status failed` | none | The connector could not read what the `{m}` module reports about its tools | See the `{m}` module's own checks, which may say why | none |
| `{m} identity kind` | declaration refused | none | The `{m}` module's identity declaration is refused, so keys and sign-ins naming one miss its tools | Update the `{m}` module to a release that declares its identity as the connector reads it | none |
| `{m} identity kind` | built before identities | none | The `{m}` module is older than sign-ins that name an identity, so those do not reach its tools | Update the `{m}` module to a release that declares what it does with a grant's identity | none |
| `{m} identities` | `on_identities` raised | none | The `{m}` module could not take the identities the connector handed it, so it may act on an old list | See the `{m}` module's own checks, which may say why | none |
| `{m} section` | section refused | none | The startup section the `{m}` module gives is refused, so chat apps do not see it | Update the `{m}` module to a release whose section the connector takes | none |
| `{m} note` | note refused | none | The note the `{m}` module gives above the startup sections is refused, so chat apps do not see it | Update the `{m}` module to a release whose note the connector takes | none |
| `{m} session` | any of the four uncallable hand-offs | none | The `{m}` module declares a way to take the chat's session id that cannot be called | Update the `{m}` module to a release whose session hand-off the connector can call | none |
| `{m} tool startup` / `{m} tool facilitate` | left out | none | The `{m}` module's tool named startup (facilitate) is left out, since the connector serves its own | Update the `{m}` module to a release that leaves that tool to the connector. Until then the connector's own startup (facilitate) is served in its place | none |
| `{m} reply line` | reply declaration refused | none | The reply line the `{m}` module declares is refused, so the connector adds none from it | Update the `{m}` module to a release whose reply line the connector takes | none |
| startup | withheld | none | The connector's startup tool is withheld, so chat apps get no startup sections | Take startup off tools.withheld in the connector's settings if chat apps should have it, then restart words, since the door reads that list when it starts | none |
| startup | not served | none | No module gives a startup section and layered instructions are off, so startup is not served | Install a module that gives a startup section, such as notes or comms, or turn on layered instructions in the connector's settings, if chat apps should have startup | none |
| startup | one (several) reads past 60 s | none | A startup section's read has run past a minute, so that section shows late (Startup sections' reads have run past a minute, so those sections show late) | Wait for the read (reads) to end. If it does (they do) not, restart words, which ends the read (reads) too | none |
| record `listen` | `port-taken` | `moxi config set connector port <free port>` | Another program holds the door's port, so the connector could not listen for chat apps | Stop the program that holds the port, or set the connector's port to a free one with moxi config set connector port PORT, putting the free port in place of PORT | none (the core's record row adds the clear command) |
| record `listen` | `bind-failed` | the same | The door could not listen on its port, so chat apps cannot reach the connector | If the detail names a listener that is not the connector's own server, set the connector's port … (as above) | none |
| record `listen` | `supervised` | the same | The door was started by hand while its server holds the port, so this start did not listen | Leave the door to its server, which holds the port. If the port changed since the server was written, install the connector again | `moxi install connector` |
| record `listen` | `failed` (an inherited socket it can't use) | the same | The door could not use the socket its server handed it, so the connector could not listen | Install the connector again, which writes its server again where it differs from what it should be | `moxi install connector` |

The `switch` row (`off`, fix `moxi connector enable`) is not `warn` or `fail`, so it stays as
it was.

### Rows no test reaches

None. Each branch in the table above is reached by a test that asserts its sentence, its
whole words and its command. The holding tests cover the two places where a fault is told
apart by matching another file's text:
`test_the_rows_a_provider_s_declarations_raise_get_the_connector_s_own_words` and
`test_the_startup_rows_a_real_registry_raises_get_their_words` (in `test_doctor.py`) build a
real `providers.Registry`, take its `status_rows()` and pass them through `doctor.build`.
If `providers.py`'s words change, those tests turn red.

### Tests and checks

- `packages/connector/tests` in full, `-n 2`: **1098 passed** (29 s) at the commit. The run
  before the last test edit passed 1098 with one contract finding: a test imported the
  core's private `moxi.doctor._run`, so that test was dropped. The base itself is green.
- `-m browser` (Chromium 1243, symlinked to the revision Playwright asks for, 1248):
  **1 passed**.
- `moxi-dev check --only names packages/connector`: pass. `ruff check packages/connector`:
  pass. `moxi-dev check --only lint packages/connector`: import contracts 2 kept, deptry
  clean, exit 0. `moxi-dev check --static`: exit 0, every static part passed (219 s).
- New tests: `test_doctor.py` has the silence of the socket (six snapshot kinds and five
  built), the three address faults, port, edge ×3, providers ×6, mint gate, provider rows,
  startup ×4, the two holding tests, a form test over every `Fault` (a capital, no full
  stop, at most 100 characters, no `;` or backtick; no placeholder, `~` or `$` in a
  command), and the announcement test. `test_control.py` has health ×4 and the listen
  record ×4. `test_grants.py` has sign-in, key and both, and checks that no grant id
  appears in the words.
- Which tests name the server unit by its old name, in every package: `git grep` turned up
  none that read the unit's label or title. `packages/moxi/tests/test_units_schtasks.py`
  names `("connector", "server")` by its declared name, which is unchanged. No test of
  services, ui or any web test names the connector's unit, so no test outside connector
  changed.

### What the next stage must know

- `doctor.status_fault(name, state, text, modules)` is how a provider's status row gets
  its words. A new kind of row in `providers.py` needs an entry in `doctor._DECLARED`.
  Without one it reads as the provider's own row, which is still true but less helpful.
  The holding test should then gain that row.

## Decisions the design left open

1. **`checks.RESTART` (`moxi install connector`) is a command for one silence only.** An
   install of the same version restarts a daemon only when its unit text changes
   (`moxi._settle`: `restart` is false when the version didn't change). So it starts a
   door that has stopped, but it does not restart one that runs and doesn't answer. It is
   the command only for `cold`. For `late` and `broken` the command is a second look,
   `moxi doctor connector`, and the restart is in the words with what it cuts. For `odd`
   there are words alone, because the core offers no restart command that holds on every
   system, and services may not be installed. Weight: medium. It forecloses nothing: once
   there is a portable restart command, it can be the command. `RESTART` itself still
   reads the same for `moxi connector check`'s refusal (`cli.py`, not in this stage).
2. **The silence kind rides on `Snapshot` as a new last field, `silence`, default None.**
   A snapshot made without it reads as `broken`, the one sentence that claims nothing.
   Weight: low.
3. **A provider's own row is sent to `moxi doctor {m}`.** That command does not show the
   provider's status row itself. It runs the module's own checks, which may name the cause,
   and the words say exactly that. A started provider is always a Moxi module
   (`providers.load` refuses any other), so the command exists. When no module can be found
   for a row, there is no command. Weight: low.
4. **The constants stay whole as `detail`, and their parts are new `Fault` constants.**
   Splitting them would have changed what `status`, `grants` and the tests print, which the
   note said to leave. Weight: low.
5. **The sentences for a provider's declarations point to a newer release of that
   module.** These faults are in the other module's code, and the core has no verb that
   updates a module, so those rows have no command. Weight: low.
6. **The grants' key remedy has no command,** because `moxi connector key` refuses to run
   without `--identity NAME`, and the old key's identity is not printed. Weight: low.

No new restriction and no lost capability. There are no switches and no deploy step.

## The cloud session

- **The notes copy:** at `/home/user/moxi-notes`, 737 MB, 35,402 files. It was cloned before
  my first command, so I can't tell how long that took. Files read whole:
  `notes/designs/doctor-words/cloud-prompt-b29.md`, `brief-b29-build-1.md`,
  `base-b29-1.md`, `note-b29.md`, `slices-b29.txt`. Read in part: `design.md` (sections 1 to
  9, the B29 entries), `b28-build.md` (its row table, as the example), and
  `notes/designs/ui-services-facts/design.md` section 7. I grepped `facts.md` and
  `lead-notes.md` for connector and B29. Not read: `b25-build.md`, the three `verify-*`
  files and `lead-notes.md` in full. All are in the copy, and I worked from the note's
  summary of the faults they found. **Files I was sent to that were not there:** none.
- **What this session could not do that a builder on the lead's computer does:**
  - It ran no `moxi rounds` command (claim, next, check, merge-target, finish, switch).
  - It made no Windows (mini-2) or macOS (mac-1) run.
  - It used no `moxi repo rules` commit step and wrote no Commit-Check trailer. The commit
    is under this sandbox's identity and ends with `[skip ci]`.
  - The module-shaping and commit skills aren't here. I read CONTRIBUTING.md's ways in
    their place and kept to the public surface the note names: `__all__` grew in sorted
    order, and `Snapshot`'s new field is last and has a default.
  - It ran no Firefox or WebKit runs and no render set.
- **What I had to install or work around:** uv's native-tls setting, the `checker` user,
  the CA bundle, and tini from apt, about 2 min together with `uv sync`. Playwright's
  Chromium is 1243 symlinked as 1248, under 1 min. `moxi-dev check --static` ran past the
  shell's 2 min and was moved to the background. I waited for it, and it finished with
  exit 0.
- **Times (UTC):** first command 16:13:43. Last push: the report commit, at about 16:40.
  Test and check runs took about 8 min of the wall time: four full suites of about 30 s
  each, small runs, browser, lint and names, and `--static` at 219 s.
- **Tokens,** summed from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`, the newest), once per message id,
  taken at 16:38:15: input_tokens 200, cache_read_input_tokens 16,746,300,
  cache_creation_input_tokens 212,373, output_tokens 76,868, requests 105.

## Hand-in

state: done
left: none
owed: Windows run on mini-2 of the changed tests: `uv run --locked python -m pytest packages/connector/tests/test_doctor.py packages/connector/tests/test_control.py packages/connector/tests/test_grants.py -n 2` (then the whole of `packages/connector/tests` once)
owed: macOS run on mac-1 of the same: `uv run --locked python -m pytest packages/connector/tests/test_doctor.py packages/connector/tests/test_control.py packages/connector/tests/test_grants.py -n 2`
owed: Firefox and WebKit browser runs of connector: `uv run --locked python -m pytest packages/connector/tests -m browser --browser firefox --browser webkit -n 2`
owed: the scoped cloud check by the lead or the queue: `moxi rounds check moxi/doctor-words B29 --wait`

The stage is built in `9bdea706` on `claude/cloud-build-dw-b29`, and this report is the
commit after it. No page file changed, so no render test is owed. The lead queues the
finish.
