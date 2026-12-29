# B3 build: the Connector page's reads (connector, tunnel)

Branch `claude/cloud-build-upc-b3`, from the base `8f2f81ca51d6f6a94a0ed227e33869878e87007f`
(the lead's branch name for it is `connector-page-reads`). Five slices, each its own commit,
plus one fix commit to slice 3's test. No slice was on the branch before this session. Every
run below was on this cloud sandbox (Linux, 4 cores, as the user `checker`), at most `-n 2`,
one run at a time.

## S1: the ui extra and the declaration — `7aaa96d2`

- `packages/connector/pyproject.toml`: a `ui` extra, `moxi-ui>=0.2.10,<0.3`; `uv.lock`.
- `module.py`: `OPTIONAL["ui"]`, "The page server that answers the connector's local reads".
  It names no page; `PAGE` and `COMPONENTS` are not set.
- `moxi_connector/uipage.py`: loads ui at interface 5 (`ImportError` otherwise), declares
  `PAGE` (no routes at this slice; each read joins with its handler) and `COMMON`
  (`state`, `detail`, `today`).
- `tests/uipage_kit.py`: the page in process through loopback's strict app behind `guard`,
  and a grants seed holding hashes, a client id, a client secret and a code.
- `tests/test_uipage.py`: `test_the_page_is_not_announced`, `test_the_gate_matrix_passes`,
  `test_no_declared_route_is_the_gateways_or_confirmed`,
  `test_no_answer_holds_a_seeded_secret_or_an_exception_text` (seeded and unreadable
  grants file, over every declared route), and
  `test_no_page_module_sets_the_switch_on_adds_an_entry_or_makes_a_code` (every call in
  `uipage*.py`, by its dotted name).
- `tests/test_seam.py::test_loading_the_whole_host_imports_nothing_of_comms` now leaves the
  `uipage*` modules out: they reach ui on purpose and only a page server imports them.
- Tests: connector suite 1036 passed and the seam test red before its update, then green;
  connector `-m browser` 1 passed (Chromium); `moxi-dev check --only names` pass; ruff pass.
- Next slice: add each route to `PAGE.routes` with its handler; the test over every route
  picks it up.

## S2: the strict grants read and `GET /api/signins` — `4387ad7e`

- `grants.listing` gives each row `revoked` (when) and `revoked_by` (null while not
  revoked), so `moxi connector grants --json` carries them too.
- `moxi_connector/uipagehandlers.py`: `read_grants` (bytes through `grants.parse`, missing
  file empty, `OSError` or `ValueError` raise `Unreadable` with `The sign-ins file can't be
  read.`), `read_settings`, `tunnel_read` (tunnel's three answers), `set_origin`, `listed`,
  and `signins`: `{state, detail, today, live, ended}`, each row `{id, label, app,
  client_name, kind, identity, made, used, stale, facilitate, state, revoked, revoked_by}`.
  `facilitate` is `Switches.is_on` with the grant's entry, false while `tools.withheld`
  holds `facilitate`. Labels, apps and client names carry `redact`.
- Tests, `tests/test_uipage_signins.py`: `test_sign_ins_and_keys_are_listed_with_app_and_identity`,
  `test_an_ended_sign_in_says_when_and_by_what`, `test_a_sign_in_made_under_another_address_is_stale`,
  `test_stale_is_null_while_the_address_set_now_cant_be_read`,
  `test_facilitate_is_the_switch_files_and_false_while_withheld`, `test_no_file_is_nobody_signed_in`,
  `test_a_file_that_cant_be_read_is_an_error_never_empty` (5 cases),
  `test_a_grants_path_that_isnt_a_file_is_an_error`,
  `test_the_strict_read_raises_where_the_store_reads_empty`,
  `test_settings_that_cant_be_read_are_an_error`, `test_a_row_holds_no_client_id_or_hash`;
  `tests/test_grants.py::test_the_listing_says_when_a_grant_was_revoked_and_by_what`.
- Runs: connector 1053 passed (28 s); names pass; ruff pass (one FBT001 fixed first).
- Next slice: `tunnel_read` already gives `UNREADABLE` for any raise, so tunnel's change
  shows here without a change to the connector.

## S3: tunnel's `address` and its three answers — `0c2ed0a3`, test fixed in `69ecaa19`

- `moxi_tunnel/api.py`: `address` raises `Refused` with `UPGRADE` (`upgrade moxi-tunnel`)
  for an entry a newer tunnel wrote and for a record of a format this version doesn't read
  that holds no entry for the target; an entry it knows is given whatever the format. The
  interface number stays. Docstring, README and CHANGELOG say so.
- `tests/test_record.py`: the newer-entry test now expects the raise;
  `test_an_address_is_none_only_when_the_record_was_read_and_holds_no_entry`,
  `test_a_newer_format_with_no_entry_it_knows_is_refused_with_the_upgrade` (another entry,
  entries under another key, entries as a list, a text format, no format),
  `test_an_entry_it_knows_is_given_whatever_the_records_format`,
  `test_an_entry_a_newer_tunnel_wrote_is_refused_in_any_format` (formats 1 and 2).
- connector: `tests/test_uipage_tunnel.py` — an entry in each state, a newer format with its
  entries as we know them, none, each raise as `unreadable`, no tunnel `none`, a tunnel
  that doesn't load `unreadable`, and
  `test_uis_gateway_keeps_its_address_on_each_raise` (damaged, newer entry, newer format
  under another key and as a list: `read_tunnel` gives `REFUSED` and `step` keeps the
  profile). `moxi-tunnel` joins connector's dev group (`uv.lock`).
- `69ecaa19`: lint's import rules hold connector's tests to the loader for optional
  modules, so that test finds tunnel through `moxi.modules.load` and its record at
  `Layout("tunnel").state_dir() / "applied.json"`, and imports ui's gateway by name.
- Runs: tunnel suite 365 passed (118.6 s); connector 1067 passed; ui's gateway test files
  (`test_gateway_listener.py`, `_cli`, `_rules`, `_state`) 127 passed, 1 skipped, as the
  other caller of `address`; names pass; ruff pass.
- Next slice: the Door takes `tunnel_read`'s answer as it is.

## S4: `GET /api/door` — `0a9a5217`

- `uipage.py`: `DOOR` (`COMMON` plus `elsewhere, switch, server, served, address, source,
  edge, port, reached_ports, local_port, tunnel, tunnel_state, last_use, tools, withheld,
  gates, faults`), `FAULT` `{kind, one, two, fix}`, `LAST_USE`, `TOOL`.
- `uipagehandlers.py`: `places` (state, config and runtime folders of the connector, the core
  and, when installed, tunnel), `elsewhere` (ui's `api.check(places)`, or a line when it
  can't load or raises), `ask_server` (asked whatever the switch says: `answers`, `nobody`
  on `NotServing`, `unknown` otherwise), `read_door`, `door`, and the faults in the
  design's order: `still-on`, `no-answer`, `unknown`, `tunnel-record`, `no-address`,
  `other-address`, `forwards`, `port`, `provider`, `no-tools`, `no-gate`, `row`. It reads no
  call log and doesn't call `doctor.take`.
- Tests, `tests/test_uipage_door.py`: both switch values against each socket answer (10
  cases), off reads Off only with `nobody`, `still-on` with the pid, `unknown`'s two fixes,
  only the off faults with the switch off, a well door and its parts, a typed address,
  `tunnel-record` told from none (4 cases), `no-address` with each fix (5), it needs none
  served, a server at another address (2, with and without services), none while the
  address can't be read, `forwards` per entry state (3), the port, providers, tools, gates
  and rows, a page server in another Moxi home answering only `elsewhere` (no socket
  asked), the places, unreadable settings, an unreadable grants file, the last use, a
  failure naming only its class, and one over the real control socket with the switch off.
- Runs: connector 1107 passed; the door, page and tunnel test files five times at `-n 2`,
  61 passed each; names pass after one test name was changed (MX3, "folder"); ruff pass.

## S5: the faults `reuse`, `grants` and `stale` — `fc876855`

- `stale`: live sign-ins and keys made under another address while the server answers and
  `served` is `address`; line one counts both, line two says what each asks, and for a key
  the fix is `moxi connector key --label L --identity I` of the newest stale key, made by
  `moxi.terminal.pasted_line` (`--label=L` for a label that starts with `-`).
- `grants`: on, the file can't be read; no fix. With the switch off it shows in Signed in
  alone.
- `reuse`: each grant revoked by `refresh-reuse` with no live sign-in made after the revoke
  of the same label (no label: the same client); named by `named` (label, else `<app>,
  <date made>` through `moxi.times.date`).
- Tests (same file): stale's counts, only sign-ins giving no command, stale only while
  served is the address, a key's command run back through `shlex.split` over a label with a
  space, each quote, `$`, a backslash and a leading `-`; `grants` only while on; reuse named,
  named by app and day, gone once the same label signs in again (4), by the same client
  (2), and absent for another revoke or the switch off.
- Runs: connector 1127 passed (26.6 s); door and page test files five times at `-n 2`, 66
  passed each; names pass; ruff pass.

## Hand-in checks, at the tip

- connector whole suite: 1127 passed (26 s), after `69ecaa19`; tunnel's at S3: 365 passed,
  unchanged since.
- connector `-m browser` (Chromium): 1 passed at the tip.
- `moxi-dev check --static`: exit 0 (186.7 s): names, ruff, tags, refs, release, pronouns,
  machine, times, reads, starts pass.
- `moxi-dev check --only lint`: exit 1, `lint fail (moxi-dev, connector)`, both red at the
  base and in files this build didn't touch: moxi-dev's `tests/test_kit.py:960` imports
  `_wmi` (DEP001), and connector's `tests/test_browser_signin.py:176` imports `moxi_ui`
  (the import rule on optional modules). The one this build added (`test_uipage_tunnel.py`)
  is fixed in `69ecaa19`. connector's deptry passes.

## Decisions the design left open

1. **S1 declares no route** — light, forecloses nothing. Each route joins in the slice that
   adds its handler, so the test over every declared route grows with them.
2. **What `/api/door` leaves out as B4's** — medium, forecloses nothing. `last_check` (the
   field) and the faults `unsigned`, `check`, `edge` and `burned`. `edge` is left out because
   its condition ("the last check didn't fail") and its line two come from the last check.
   The `edge` and `source` fields are in.
3. **A fault has no level** — medium, for B6 and the lead. The table gives no red or amber
   per fault, so a fault is `{kind, one, two, fix}`; the page can choose by `kind`. (A `row`
   fault's own `warn` or `fail` isn't sent.)
4. **Fixes by hand** — light. Where the table's fix isn't a command (`no-address` without
   tunnel or with a typed address it can't use; `reuse`'s "shut the door"), `fix` is null
   and the words end `two`. `no-gate` has no fix, as in the table (the doctor's
   `moxi install comms --with connector` isn't reused).
5. **`stale`'s key command** — light. With several stale keys it names the newest one's
   label and identity.
6. **`reuse`'s "later"** — light: a live grant made after the revoke.
7. **The `port` fault only while on** — light: the table marks only `still-on`, `unknown`,
   `tunnel-record` and `forwards` as off rows.
8. **What reads as unreadable** — light: a grant `grants.listing` can't read (a missing
   `refreshed`) makes the file unreadable; settings that can't be read make both reads
   `error` with their own line; a record whose `format` is missing or not the integer 1
   counts as a newer format. `stale` in `/api/signins` is null while the address set now
   depends on a tunnel record that can't be read.
9. **The provider clash's line two** — light: "`<a>` and `<b>` declare it."
10. **`elsewhere`'s answer** — light: `state` `up`, every other part null and `faults` empty.
11. **Marks** — light: `redact` on labels, app and client names, addresses, a tool's title,
    `elsewhere` and every fault's text and fix, per section 8.
12. **`moxi-tunnel` in connector's dev group** — light: the tunnel test needs it installed.
13. **No render test** — this stage changes no page file and has no web source; none due.

No switch was added and no deploy step is needed: nothing is announced, and the `ui`
extra is new and optional.

## The cloud session

**The notes copy.** `/home/user/moxi-notes`, beside the moxi checkout; 739 MiB, 35,443 files
outside `.git`. It was there before my first command, so I can't tell how long its clone
took. Nothing in it was changed. Read, under `notes/designs/ui-page-connector/`:
`cloud-prompt-b3.md`, `brief-b3-build-1.md`, `base-b3-1.md`, `note-b3.md`, `slices-b3.txt`,
`b2-build.md` (its last section), `lead-notes.md` (the lines naming B3), and of `design.md`
the head, sections 1, 4, 4.1, 4.2, section 5's opening, 6.1, 8, 9 and the data block's
entries that name B3. Sent to and not there:
- the drawing `~/crafts/moxi-ui/pages/connector/` (the design's opening): not in the copy;
  not needed, this stage draws nothing;
- the module-shaping and commit skills (the commission's checklist, the repo's lines): not
  here. I read `CONTRIBUTING.md` instead: names with units and one word per concept (an
  MX3 test name fixed), CHANGELOG bullets at the top of `Unreleased`, no version changed,
  new public surface (`uipage`, `uipagehandlers`, `tunnel.api.UPGRADE`, listing's two
  keys) kept to what the design names.

**What this session could not do.**
- The rounds commands (claim, next, check, merge-target, finish, switch): no round store. No
  switch to record.
- The test machines: no `mini-2`, no `mac-1`, no `moxi remote run`. Owed below.
- The commit step: no `moxi repo rules`, so no Commit-Check line; messages follow the log's
  style, end `[skip ci]`, and were made under the identity this place had.
- Skills: none here; see above.
- Firefox, WebKit, a render set: not tried.

**Installed or worked around.**
- uv's `native-tls`, the `checker` user, uv and the CA bundle copied for it, the checkout
  handed over, `tini` by apt: about 1 minute.
- The first `uv sync --locked`: about 1 minute.
- Playwright asks for Chromium revision 1248 and the place has 1243: three symlinks under
  `/home/checker/.cache/ms-playwright`. Under a minute.
- A foreground command ends at 2 minutes here, so the tunnel suite (2 min) and `--static`
  (3 min) ran in the background and I waited on them. Nothing of mine still runs.

**Times (UTC, 2026-12-29).** First command 17:32:41. Last slice pushed 18:16:14; this report's
push follows within minutes. Of about 44 minutes, test and check runs took about 15: the
connector suite six times (3 min), tunnel's once (2), the repeats (1), names five times
(4), `--static` (3), lint twice (1.5), the browser test, the ui gateway files and single
files (under 1).

**Tokens**, summed from this session's transcript
(`/root/.claude/projects/-home-user/<session>.jsonl`) once per message id, taken at 18:16:14
UTC: input 256; cache read 22,973,868; cache creation 225,274; output 82,117; 136 requests.

## Hand-in

state: done
left: none
owed: Windows run of both packages' suites, on mini-2 in the job's own folder: `uv run --locked python -m pytest packages/connector -n 2 -q` and `uv run --locked python -m pytest packages/tunnel -n 2 -q`
owed: macOS run of the same two, on mac-1: `uv run --locked python -m pytest packages/connector -n 2 -q` and `uv run --locked python -m pytest packages/tunnel -n 2 -q`
owed: Firefox and WebKit runs of connector's browser test (Chromium passed here): `uv run --locked python -m pytest packages/connector -m browser --ui-browser firefox -n 2 -q` and the same with `--ui-browser webkit`
owed: the scoped check at the tip, by the lead or the queue: `moxi rounds check moxi/ui-page-connector B3 --wait`
owed: the lead's call on decisions 2 and 3 (what B4 adds to the Door; whether a fault carries a level)

The stage is built in five slice commits and one test fix: `7aaa96d2`, `4387ad7e`,
`0c2ed0a3`, `0a9a5217`, `fc876855`, `69ecaa19`, on `claude/cloud-build-upc-b3` from the base
`8f2f81ca`. The two lint findings named above are red at the base too. The builder does not
finish: the lead queues it. Nothing of mine is running, and nothing is uncommitted but this
report, which is the branch's last commit.
