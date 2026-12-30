## Fix pass (upc-b7-f1)

This fix pass was made in a cloud session on `claude/cloud-build-upc-b7-f1`. It starts at
`2f8f80130b`, which holds the same files as `ba212e770a` on the lead's computer. It has two
code commits and this report. Only connector changes: three web sources, two Node test
files, and the built `page.js` with its stamp. No Python file changed, and no other page or
word changed.

**Merge:** none. The brief says no merge of main, and main was not fetched.

**Commits:**

- `cf9b46a1e`: connector: Refused takes the drawing's words, and an offline roster can't be read.
- `21c06cd49`: connector: Refused's wrong-code line words its registration from a name of its own.
  This fixes what `--static`'s times step found in the first commit. The words are the same.

**Tip:** `21c06cd49` (code), then this report's commit.

### L38 (minor): fixed

- Before, comms' roster answer `offline` was read in `page.ts` as a roster that lists no one.
- Now the roster's parse lives in the Offers model as `parseRoster` in `web/src/offers.ts`,
  and its `Roster` type moved there too. `page.ts` imports both and no longer has a parser
  of its own.
- `parseRoster` reads only an `up` answer. `offline`, `error` and anything else return null.
  The `Reader` then holds an error, and the group draws the dim `ROSTER_UNREADABLE` line it
  already had. The other parts stay, and no `on Comms` name is drawn.
- With comms not installed, the roster is not read and nothing names Comms. That is
  unchanged.
- **Test:** `web/test/offers.test.mjs`, "a roster comms answers offline can't be read, so its
  line is drawn and no name is".
  - It gives a `Reader` the `offline` answer through `parseRoster` and checks that the reader
    has an error and no value.
  - It checks that `page.ts` reads the roster through `parseRoster`, that it draws
    `ROSTER_UNREADABLE` on a read error, and that it has no parser of its own.
  - It is red without the change: with the base's sources, `offers.test.mjs` fails.

### L39 (minor): fixed

`web/src/refused.ts` and `page.ts` now use the drawing's words.

**Closed line:**

- `requests without a sign-in` (`1 request without a sign-in`) and `wrong codes`
  (`1 wrong code`).
- `all refused` comes after the last count with no comma, as the drawing has it:
  `25 requests without a sign-in, 20 wrong codes all refused`.
- `registrations turned away` (`1 registration turned away`).

**Opened:**

- The kind row is `requests with no sign-in` (new `kindRowWords`; the other kinds keep their
  closed words). The first row's dim note is `N of them in one minute at T`.
- `1 registration turned away` and `2 registrations turned away`.
- Wrong codes get one row per app:
  - When one app typed all of the day's codes: `N wrong codes, all typed by X`, or
    `1 wrong code, typed by X`.
  - With more than one app: `N wrong codes typed by X` on each row, with no `all`.
  - The second half is `it registered at T and holds no sign-in` or `… and holds a sign-in`.
    With no registration time it is only `it holds …`.
  - A registration on another day reads its day's word first, for example
    `it registered yesterday at 22:15`, through `times.near`.
- The drawing joins the second half with ` · `. `RefusedLine` gains `joint` (` · ` or ` `)
  so that the page draws it. The new `lineWords` gives a line whole, for the tests.

**Kept:**

- `bad sign-in requests`.
- `slowed`'s words.
- `nothing refused today`, only on a day that holds nothing refused.
- Today's burns never show in Refused.
- The busiest minute goes on the first kind only.
- Every stranger's text is escaped through lit's `${}`.
- Nothing is announced, and no button leads nowhere.

**Tests,** in `web/test/refused.test.mjs`, all red at the base, where the old words or the
missing exports fail:

- "each kind refused has its words, one and many": updated. It covers both no-sign-in forms,
  registrations, and `wrongCodes` in the singular and plural.
- "closed, the kinds are joined and all refused": updated with the drawing's whole closed
  line and the singular.
- "opened, a row per kind, the first with its busiest minute": updated with the drawing's
  `20 requests with no sign-in · 14 of them in one minute at 03:14` and
  `1 registration turned away`.
- "wrong codes by one client: all typed by it, when it registered and whether it holds a
  sign-in": new. It covers the drawing's line whole, the singular, an earlier day's
  registration, no registration time, no client name, and holds a sign-in.
- "wrong codes by several clients: a row for each, none of them all": new.

**Decisions taken without the drawing,** for the lead:

- The comma before `all refused` is dropped, because the brief gives the closed line whole.
- The wrong codes' `from T to T` span is gone, because the drawing's line has none. `first`
  and `last` are still parsed and are no longer shown.
- A registration on another day reads `<day word> at T`.

### L40 (note): no action

Stays as it is. M1 to M4 also stay as built, except for L39's words.

### Runs, all here (Linux, 4 cores)

- Node tests, `npm test` in `packages/connector/web`: 73 of 73 pass. With the base's `src/`
  and the new tests, `offers.test.mjs` and `refused.test.mjs` fail (56 pass, 2 fail).
- `npm ci`, `npm run build`, `npm run check` at the root: only connector's built files
  changed, and the check reads `14 package(s), types and built files match`.
- connector's plain suite, `uv run --locked python -m pytest packages/connector/tests -q -n 2`:
  1433 passed at both code commits.
- connector's browser tests, `-m browser -n 2`, in Chromium: 1 passed at both code commits.
- `tests/test_contract.py` with `tests/test_page.py`: 40 passed.
- `moxi-dev check --only names packages/connector`: pass. `--only lint packages/connector`:
  sync pass, lint pass, exit 0.
- `moxi-dev check --static`, run twice:
  - The first run found a time stamp in text at `refused.ts:241`, which the second commit fixes.
  - The second run passes times, refs, names, ruff, pronouns and starts. It fails tags and
    machine only in the CLOUD-REPORT.md of the first builder, which this report replaces.
  - This report also names finding ids, as the brief asks. The tags step reads that as a
    tag in CLOUD-REPORT.md. It is not in code.
- ruff: no Python file was touched.
- Five repeats of a timed test: none needed. No test I added waits on time, a process or a
  socket.

## The cloud session

**The notes copy:**

- It was at `/home/user/moxi-notes`, beside the checkout: 783M and 37,920 files. Its clone
  time can't be told, since it was cloned before my first command.
- Files I read, in `notes/designs/ui-page-connector/`: `cloud-prompt-upc-b7-f1-fix.md`,
  `cloud-brief-upc-b7-f1-fix.md`, `verify-b7-upc-b7-vb1.md`, `note-b7.md`, `design.md`
  (sections 1, 4.5, 6.4, 6.6 and 7), and the head and Hand-in of `b7-build.md`.
- Files I was sent to that were not there:
  - the drawing `final-open-refused.html`, named by the check report. The brief gave its
    words, so I could go on.
  - the lead's helper scripts and comms logs. I could go on without them.

**What this session could not do that a builder on the lead's computer does:**

- No `moxi rounds` commands (claim, next, check, merge-target, finish, switch). There is no
  round store here.
- No mini-2, mac-1, mini-1 or mac1-vm, and no `moxi remote run`.
- No `moxi repo rules` commit step, so no Commit-Check trailer. Commits end `[skip ci]` and
  use the sandbox's own identity.
- No skills (module-shaping, commit). I followed CONTRIBUTING.md and git log's style
  instead, and kept the Node-testable model files with no drawing.
- No Firefox, WebKit or render set.

**Installs and workarounds:**

- About 1 min: `native-tls` set in `/etc/uv/uv.toml`, the `checker` user made, uv and the CA
  bundle copied, tini installed from apt.
- Under a minute: `npm ci` as checker.
- About 1 min: Chromium 1243 linked as Playwright's 1248 under `~checker/.cache/ms-playwright`.
- About 2 min: `moxi-dev check --static` takes no package and no path. My first lint and
  names calls gave a package name where a path was needed and checked nothing. I ran them
  again with `packages/connector`.

**Times (UTC):** first command 23:12:52; the last code push was at about 23:31, and this
report is pushed after it, at about 23:34. Test and check runs took about 11 minutes of
about 21 minutes of wall time: two `--static` runs at about 3 min each, lint and names, two
connector suites at about 35 s each, the browser tests, and the Node and web build runs.

**Tokens:** summed once per message id from this session's transcript
(`/root/.claude/projects/-home-user/<session>.jsonl`), taken at 23:32:18 UTC:

| Figure | Count |
|---|---|
| input | 109 |
| cache read | 5,730,218 |
| cache creation | 99,862 |
| output | 23,450 |
| requests | 58 |

## Hand-in

state: done
left: none
owed: the Windows run of connector's suite and web tests on mini-2, in the job's own folder: `uv run --locked python -m pytest packages/connector -n 2 -q` and `npm ci; npm run check; npm test --workspace packages/connector/web`. The changed test files are `packages/connector/web/test/offers.test.mjs` and `packages/connector/web/test/refused.test.mjs`.
owed: the macOS run of the same on mac-1: `uv run --locked python -m pytest packages/connector -n 2 -q` and `npm ci; npm run check; npm test --workspace packages/connector/web`. mac-1 had no Node at the check.
owed: the Firefox and WebKit runs of connector's browser test (it passed in Chromium here): `uv run --locked python -m pytest packages/connector -m browser --ui-browser firefox -n 2 -q`, and the same with `--ui-browser webkit`.
owed: a look at Refused drawn with the new words against `final-open-refused`, on the lead's computer, which has the drawing.
owed: the scoped check at the tip, by the lead or the queue: `moxi rounds check moxi/ui-page-connector B7 --wait`.
owed: the lead's call on three decisions: no comma before `all refused`, the wrong codes' time span dropped, and `<day word> at T` for a registration on another day.

Both findings are fixed on `claude/cloud-build-upc-b7-f1`, in `cf9b46a1e` and `21c06cd49`.
The builder does not finish; the lead queues it. Nothing of mine is running. Nothing is
uncommitted except this report, which is the branch's last commit.
