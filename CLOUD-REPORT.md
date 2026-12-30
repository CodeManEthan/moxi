# B6 build: the Connector page's web build, frame, Door and Signed in

Stage B6 of the Connector page, built in a cloud session on `claude/cloud-build-upc-b6`, from
the base `4deba3e786c73e6bd26651a0b2cd5288feddd501`. Four slice commits, each with its tests
green, then this report. One package changes: connector (its new `web/`, the built page, the
page server's `assets`, the sdist and the CHANGELOG). The root `package-lock.json` gains the
new workspace, which moves every page package's build stamp (see decision 1).

No commits on this branch came before the base, so no slice was already done.

## S1: the web build, its check and stamp, and the words

Commit `a84903770cda68583af0bcd151a5f3323615410e`.

- `packages/connector/web/`: `build.json` (`page.js` from `src/page.ts`), `package.json`
  (Lit 3.3.3, `node --test`), `tsconfig.json`, copied from services' shape.
- `web/src/words.ts`, the one model file with no drawing: `appName` (rule 1: Claude,
  ChatGPT, Gemini, Grok, else the client's own name, else `an app`), `signinName` (label;
  else `<app>, <date made>` or `key, <date made>`), `parseDoor` (each part read on its own;
  a part the answer lacks is `undefined` for `last_use` and `last_check` and draws nothing),
  `stateLine` (every row of 6.1's table, first that holds, `heavy` for the bold ones),
  `proofLine` (`last call <time>, from <name>` or `no call yet`; `checked <time>` with
  `from outside` for a Cloudflare address, or `not checked yet`; each only with its fact),
  `faultViews` (each fault as the answer words it, red, `copy` only when `fix` is a command).
- `web/src/page.ts`: the element with only its title and state line (filled in S2 to S4).
- The built `src/moxi_connector/web/page.js` and `build-stamp.txt`, from `npm run build`.
- `uipage.PAGE` gains `assets="web"`; the sdist includes `web`; a CHANGELOG line.
- Node tests, `web/test/words.test.mjs` (11): app names; sign-in names; every state line in
  order with its exact words; an earlier fault wins; no line from a Door not read; the Off
  state; the proof line with each fact, an older answer without `last_check`, an unreadable
  grants file, a key; no proof line while off; each of 21 faults (all 19 kinds of 4.1, two
  wordings each for `edge` and `provider`) three lines, red, Copy only with a command,
  `unsigned`, `check`, `edge` and `burned` among them with made-up answers; a fault missing
  its words; markup kept as text.
- Runs (cloud sandbox, 4 cores, Linux): Node 11/11; `npm run check` types and built files
  match for 14 packages; connector's pytest 1130 passed (-n 2, 28 s); connector browser
  (Chromium) 1 passed; `moxi-dev check --only names packages/connector` pass; ruff pass;
  `moxi-dev check --static` exit 0.
- The next slice must know: the page's words come from `words.ts`; faults' words come from
  the server, the page only places them.

## S2: the frame

Commit `f6e2e20a9c158be99bd2c3f1cc0538fbedaf79f2`.

- `web/src/frame.ts` (no DOM): the groups in their order (Door, Today, Signed in, Refused,
  Offers); the addresses `door`, `shut`, `today`, `today/<day>`, `signed-in`, `add`,
  `refused`, `refused/<day>`, `offers`, each round-tripping; `resolve` opens nothing for an
  address it can't read, a thing not drawn now or a day not kept; `toggled` keeps one thing
  open; `readOf` and `Reader` (a read that fails keeps the last value and shows its error;
  an answer with `state: error` shows its `detail`; a read asked for while one runs makes
  one more); `groupState` (nothing for 400 ms, then `Reading…`, else the error or value);
  `shownGroups` (the Door alone while `elsewhere`, or off with nobody answering and nothing
  ever signed in).
- `web/src/signins.ts`: `parseSignins`.
- `page.ts`: `<moxi-connector-page>`, its title with the state line as its summary, the
  sections Door and Signed in in order, reads on opening, when the tab shows and every 30 s
  while shown, a read's error as one failure notice in its own group, the address written
  with `setAddress` once the reads are in.
- Node tests, `web/test/frame.test.mjs` (10) and `web/test/signins.test.mjs` (1). Runs:
  Node 22/22, `npm run check` pass. No Python file changed, so the Python suites were not run
  again for this slice.

## S3: Door, closed and opened, with the steps to turn it on

Commit `72d7f455518c9daa39b0e069086f0811f293a582`.

- `words.ts` gains `turnOnSteps` (`moxi connector enable`; with tunnel `moxi tunnel add
  connector/mcp`, without it `Set its address in Settings › connector`; `moxi connector
  check`), `TURN_ON_FIRST`, `doorLines` (Switch; Server, with a `Services` link to
  `row/connector/server` when services is installed; Address in full with Copy and `this is
  what you paste into the app`; Port; Checked; Tools `<n>, from <modules>` counting only
  modules that serve one; `Kept from every app: <names>` with `Settings › connector`; Codes;
  `Settings › connector`), `mcpAddress` and `stateMark`.
- `page.ts`: the Door's `<moxi-ui-row>` with the state line, the proof line, `Open`/`Close`
  at the right, the opened lines, then each fault as a `<moxi-ui-notice kind="failure">`
  with its fix and Copy, then, off with nobody answering, the steps to turn it on.
- Node tests, `web/test/door.test.mjs` (6). Runs: Node 28/28, `npm run check` pass. A
  Chromium probe of the built page over stubbed answers (scratch only, not committed) drew
  the Off state with its steps, and the Door opened at `door` with two faults, markup in a
  fault drawn as text.

## S4: Signed in with the ended ones folded, and Add a sign-in

Commit `59f29a9552f478d8adc0bfde100dfaf33b2fc5e3`.

- `signins.ts` gains `liveRows` (name; the app, `signed in <date>` or `key · made <date>`,
  `acts as <identity>`, `facilitate mode on`, `made under an old address`; `last used
  <time>` or `not used yet`; amber mark for a stale one; newest use first, one never used by
  when it was made), `foldLine` (`<n> revoked, <m> expired`, each only when there is one),
  `endedRows` (when and by what: at the terminal, when the connector was turned off, by the
  app, because its token was used twice, on this page), `addOffered` (switch on, an address
  read, a gate loaded) and `addWays` (both ways' steps), `SHOWN_ONCE`.
- `page.ts`: Signed in as one boxed table of `<moxi-ui-row layout="table">` with the status
  mark before each name, the fold with `Show`/`Hide` at the address `signed-in`, and `Add a
  sign-in` in the section head, opening both ways at the address `add`.
- Node tests added to `web/test/signins.test.mjs` (8): a sign-in, a key, a stale one, the
  order, an app name holding markup, the fold with every `revoked_by`, when Add shows, both
  ways' words. Runs: Node 36/36, `npm run check` pass; a Chromium probe drew `add` and
  `signed-in` as designed.

## Hand-in checks, at the tip

- connector pytest: 1130 passed (-n 2). connector browser (Chromium): 1 passed.
- `moxi-dev check --package connector`: lock, tags, refs, names, ruff, release, pronouns,
  machine, times, reads, stamps, web, sync, starts, lint pass; suite 1130 passed; timed held 1;
  exit 0.
- `moxi-dev check --static`: exit 0.
- `uv run --locked moxi-dev check --only lint`: exit 1, from moxi-dev alone:
  `tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing`. It is red at the base as
  well (run in a throwaway worktree of the base, since removed). Not mine to fix.
- `npm run check`: 14 packages, types and built files match.

## Decisions the design left open

1. **Every page package's build stamp moves** — medium, forecloses nothing. The new workspace
   enters the root `package-lock.json`, a stamp input of every page package, so `npm run
   build` rewrote 13 other `build-stamp.txt` files (their built files are unchanged). That
   is the toolchain's rule; a merge with main that moves the lock again needs a rebuild,
   which `moxi rounds merge-target` does.
2. **The acts' places are left out** — light. No `Shut off` (6.1), no `Check again` on the
   Checked line (6.1), no `Revoke` on a row (6.3): B8 builds them. No `Security notes` link
   (6.1's opened Door): the security text is 5.1, in B8; `Read the security notes first`
   stays as words. No link to the README's per-app part from Add's first step: that part is
   B8's.
3. **The opened Door's address is `<address>/mcp`** — light. "Address in full … this is
   what you paste into the app" read with 6.3's step 1 (`paste <address>/mcp`); `address` is
   the origin.
4. **`signed-in` opens the ended ones' fold** — medium. The design lists the address but not
   what it opens; the fold's `Show` is the one thing in Signed in that opens. `add` opens Add
   a sign-in. With nothing ended, `signed-in` opens the page as it is.
5. **`last call …, from <name>`** — light. `last_use` carries no `made`, so the name is its
   label, else its app, else `a key`, without a date.
6. **`checked <time>` for any last check**, failed too, and `from outside` for every
   Cloudflare address — light. A failed check also has its `check` fault.
7. **`no call yet` is left out while the grants file can't be read** (a `grants` fault) —
   light: a missing `last_use` then isn't known to mean no call (rule 3).
8. **State mark** before the state line: `failed` with any fault, `waiting` on a bold state,
   `running` while on and well, `off` otherwise — light. A row's mark in Signed in: amber
   (`waiting`) for stale, `idle` otherwise.
9. **No line for a Signed in with no live sign-in** — light: the design gives no words; the
   fold and `Add a sign-in` stand alone. Off and never set up shows the Door alone (6.6).
10. **Read failures' words** — light: `The connector's page server isn't answering.` (no
    answer, 502, 504), `… answered with status N.`, `… gave an answer this page can't read.`
11. **No render test** — light. The page is not announced, so ui's test shell has no entry
    to place it with; the browser tests over the real shell are B8's. A render test is left
    to B8, with them.
12. **The Door's server `unknown` words**: `didn't answer in time`; Codes: `a sign-in code can
    be made at your terminal here` / `no sign-in code can be made on this machine` — light,
    worded from 4.1's faults.

No switch was added and no deploy step is needed: nothing is announced.

## The cloud session

- **The notes copy.** `/home/user/moxi-notes`, beside the moxi checkout; 746 MiB with its
  git folder, 35,858 files outside `.git`; its clone time can't be told from here. Read:
  `notes/designs/ui-page-connector/cloud-prompt-b6.md`, `brief-b6-build-1.md`,
  `base-b6-1.md`, `note-b6.md`, `slices-b6.txt`, `design.md` (sections 1, 2.4, 4, 4.1, 4.2,
  4.4, 6, 6.1, 6.3, 6.5, 6.6, 7, 8, 9 and the data block), `b3-build.md` (its decisions and
  hand-in); searched, not read whole: `lead-notes.md`, `design-records.md`. Not there: the
  drawing (`~/crafts/moxi-ui/pages/connector/`, named in the design's opening; I went on
  from the text, which rules), and the build reports of B4 and B5, which run beside this
  stage (`b4-build.md`, `b5-build.md`; named by the brief's line on earlier stages' reports;
  not needed). No skill (module-shaping, the commit skill) is here.
- **What this session could not do.**
  - The rounds commands (claim, next, check, merge-target, finish, switch): no round store.
  - The test machines: no mini-2 (Windows) or mac-1 (macOS) runs.
  - The commit step: no `moxi repo rules`, so no Commit-Check trailer; commits end `[skip ci]`.
  - Skills: without module-shaping I followed CONTRIBUTING.md and the shape of services'
    and usage's `web/`; without the commit skill, git log's style.
  - Firefox and WebKit runs, a render set, a look at a render test's picture.
- **Installs and workarounds.** uv's `native-tls` in `/etc/uv/uv.toml`, the `checker` user,
  uv and the CA bundle copied, tini from apt (about 2 min, in the background); `npm ci` with
  `NODE_EXTRA_CA_CERTS` (under a minute); Chromium 1243 linked as Playwright's 1248 under
  `/home/checker/.cache/ms-playwright` (a minute); the client's key set in the probe's
  localStorage so `api` would send (a few minutes); the throwaway base worktree needed its
  folders handed to `checker` before git would run there (a minute).
- **Times (UTC).** First command 23:31:30; first push 23:45:28; last push: this report's.
  Test and check runs took about 15 minutes of the wall time, most of it two `--static` runs
  (3 min each), the package check (3.5 min) and the lint runs.
- **Tokens**, summed once per message id from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`) at 00:02:26 UTC: input 209; cache
  read 17,652,295; cache creation 223,092; output 78,531; 110 requests.

## Hand-in

state: done
left: none
owed: Windows run of connector's suite and web tests, on mini-2 in the job's own folder: `uv run --locked python -m pytest packages/connector -n 2 -q` and `npm ci; npm run check; npm test --workspace packages/connector/web` (changed test files: `packages/connector/web/test/words.test.mjs`, `frame.test.mjs`, `door.test.mjs`, `signins.test.mjs`)
owed: macOS run of the same, on mac-1: `uv run --locked python -m pytest packages/connector -n 2 -q` and `npm ci; npm run check; npm test --workspace packages/connector/web`
owed: Firefox and WebKit runs of connector's browser test (Chromium passed here): `uv run --locked python -m pytest packages/connector -m browser --ui-browser firefox -n 2 -q` and the same with `--ui-browser webkit`
owed: the scoped check at the tip, by the lead or the queue: `moxi rounds check moxi/ui-page-connector B6 --wait`
owed: the lead's call on decisions 1 and 4 (every page package's stamp moving with the lock; what `signed-in` opens)

The stage is built in four slice commits on `claude/cloud-build-upc-b6` from the base
`4deba3e7`: `a8490377`, `f6e2e20a`, `72d7f455`, `59f29a95`. The one lint finding is red at
the base too. The builder does not finish: the lead queues it. Nothing of mine is running,
and nothing is uncommitted but this report, which is the branch's last commit.
