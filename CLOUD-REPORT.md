# B7 build: the Connector page's Today, Refused and Offers

Stage B7 of the Connector page, built in a cloud session on `claude/cloud-build-upc-b7`
from the base `e4bf3f4798d29b41a80f431d9f21f2c1c57ba917`. There are three slice commits,
each with its tests green, a fourth commit fixing what `--static` found, an early notes commit and this report. Only the connector
package changes: its `web/` sources and tests, the built page, and the CHANGELOG. No
Python file changes. The server's reads are left as they are, and no field was added.

No slice was on the branch before its base, so none was already done.

## S1: Today, closed and opened, with its earlier days

Commit `4b51b7fa0`.

- `web/src/today.ts` is a new model file with no drawing. It holds:
  - `parseCalls`: `/api/calls`, read field by field.
  - `failed`: true when `ending` isn't `ok` or `sent` is `maybe`. This one function serves both the closed line and the rows.
  - `callerName`: section 1's name, or `a sign-in since removed` for a grant the file no longer holds.
  - `closedLine`: `<n> calls, all from <name>` or `<n> calls: <name> <k>, …`, counted by grant, then ` · <f> failed, last at <time>`.
  - `didWords`: a send is worded from `sent` alone. `yes` gives `sent to NAMES`, plus `and waited: replied in N s` or `no reply in N s`. `no` gives `a send was refused; nothing was sent`. `maybe` gives `a send that may have gone out`. The other cases are `listed your agents`; `read N new messages, M more waiting` or `…, none waiting`, with `cleared N`; `turned facilitate mode on` or `off`; and `used TITLE` or the tool's name.
  - `endingWords`: `refused · <why>`, `failed in the connector`, `cut by a restart` or `the app hung up before the answer`. `REFUSALS` gives a plain word per code, and an unknown code is shown as itself.
  - `callRows`: time, name, what it did, ending, `as <identity>` and the mark.
  - `dayMark`, `TODAY_FOOT`, `EARLIER_DAYS` and `dayWords`.
- `page.ts` gets a third read, `/api/calls`, read with the others. Today goes after the Door. It is a row with its closed line, a mark and `Open`/`Close`. Opened, it shows a boxed table of calls, the foot and `Earlier days`. Each earlier day is a link to `today/<day>` and is read on its own reader while open, together with the others. The route waits for all reads. A day must be in `earlier` or it opens nothing.
- Node tests in `web/test/today.test.mjs` (12):
  - parsing;
  - `failed` over every `ending` × `sent`;
  - each ending's words and every refusal word;
  - send and send_and_wait under each of the five endings and three `sent` values, with the cut and hung-up sends reading as may-have-gone-out;
  - the send's recipients and wait;
  - comms' reads and facilitate, and that a non-ok one is worded by title or name;
  - any other tool under each ending;
  - a row in both clocks;
  - the names, the since-removed one and markup kept as text;
  - the closed line, including two sign-ins with one name;
  - the mark;
  - the foot and day words.
- Runs on the cloud sandbox (Linux, 4 cores): Node 56/56. `npm run build` passed. Connector pytest passed 1433 (-n 2, 34 s). `moxi-dev check --only names packages/connector` exited 0.
- Fault: `npm run check` passed before the test file was added. The stamp covers the test files, so **S1's committed `build-stamp.txt` doesn't match S1's own tree**. S2's rebuild fixed this, and every later commit, including the tip, matches. Commits can't be amended here.
- The next slice must know: the second day reader is shared. `#day` holds `{kind, day, reader}`, and one thing is open at a time.

## S2: Refused, closed and opened, with its earlier days

Commit `8d130ffc3`.

- `web/src/refused.ts` is a new model file with no drawing:
  - `parseRefused`: a part that wasn't read is null.
  - `kindWords` for the four kinds, singular and plural.
  - `closedLine`: the kinds joined, then the wrong codes, then `, all refused`. With nothing else it shows the ended calls. With nothing at all it shows `nothing refused today`.
  - `droppedWords`: the labels first, then the codes without one, joined as #v7-minors L27 does. It gives `L's code was`, `the codes of K and L were`, `a code without a label was`, `… and 2 codes without a label were`, each followed by `dropped after many wrong codes`.
  - `refusedLines`, in this order:
    1. a row per kind, the first with `the most in one minute: N, at T`;
    2. wrong codes by client (`<app> typed N wrong sign-in codes from T to T`, dim `signed up …` and `holds a sign-in` or `holds no sign-in`);
    3. a burn line per burn (`<time> · …`), on an earlier day only;
    4. `<n> calls from sign-ins that had ended`;
    5. callbacks (`<time> · an app that calls itself <name> asked to be sent to <address>, which isn't on your list`, dim `Add it in Settings › connector only if …`).
  - `holdsAny`, `isEarlier` and `REFUSED_FOOT`.
- `page.ts` gets a fourth read, `/api/refused`. Refused goes after Signed in. Opened, it shows its lines, the foot and `Earlier days` (`refused/<day>`). `Security notes` is left out of the foot because it belongs to B8.
- Node tests in `web/test/refused.test.mjs` (10):
  - parsing;
  - each kind's words;
  - the closed line;
  - the busiest minute on the first kind only;
  - wrong codes by client;
  - a burn with one label, several, a null, two nulls, and labels with nulls;
  - burns on an earlier day only, and none today;
  - ended calls (0, 1, many, not read);
  - callbacks with markup in the name and the address, and without a name;
  - the lines' order and the foot.
- Runs: Node 66/66. `npm run check` passed after a rebuild. Connector pytest passed 1433 (32 s). Names check exited 0.
- A Chromium probe drove the built page over a shim of ui's client with stubbed answers, from the scratch folder only, nothing committed. It covered `today`, `today/<day>`, `refused` and `refused/<day>`. Each was drawn as designed: each address set, the day read only once opened, and markup drawn as text.
- The next slice must know: Offers reads the Door's answer, and comms' roster only when comms is installed.

## S3: Offers, with the names of the connector's own on Comms, and the CHANGELOG line

Commit `28bc6bef5`.

- `web/src/offers.ts` is a new model file with no drawing:
  - `offered`: the server answers and serves a tool.
  - `byModule`, and `closedLine` (`<n> tools from <k> modules`).
  - `identities`: each live sign-in's own identity. For a live sign-in with none, it takes the `identity` its calls logged, from today's list and an open earlier day.
  - `parseRosterNames`: comms' `/api/roster` `qualified` names.
  - `onComms`: `<name> on Comms`, opening `agent/<name>`.
  - `OWN_NAME` and `ROSTER_UNREADABLE`.
- `page.ts` adds Offers last. Opened, it shows a heading per module and each tool's title with its name dim. With comms installed it also shows `Messages go out under a name of the connector's own, never yours.` and the `on Comms` links (`navigate("comms", "agent/<name>")`). Comms' roster is read only while comms is installed, along with the others. Without comms nothing is read from it and nothing names it.
- `CHANGELOG.md` gets one line for Today, Refused and Offers. It says the page is still not shown in the UI shell.
- Node tests in `web/test/offers.test.mjs` (5):
  - when Offers shows;
  - the closed line and the modules;
  - the identities, own and from calls, with ended ones left out;
  - the roster names and links;
  - without comms, nothing names Comms.
- Runs: Node 71/71. `npm run check` passed: 14 packages, types and built files match. Connector pytest passed 1433 (35 s). Names check exited 0. The Chromium probe at `offers` drew `claude-app on Comms` with comms installed, and with no module installed it drew no comms line and made no request to comms.

## Fix: the times check

Commit `b2861543f`. `moxi-dev check --static` at `28bc6bef5` failed `times` on
`refused.ts:196`, reading `labels.at(-1)` as a time stamp in text. That line now takes the
last label by index, and the words don't change. Node passed 71/71. `npm run check`
passed after a rebuild. `moxi-dev check --only times` exited 0.

## Hand-in checks, at the tip

- Connector pytest: 1433 passed (-n 2, 35 s). Connector browser tests (Chromium, `-m browser`): 1 passed (4 s).
- Node: 71 passed. `npm run check`: 14 packages, types and built files match.
- `moxi-dev check --static` at `b2861543f`: every package and code check passes (tags, refs, names, ruff, release, pronouns, machine, times, reads, starts). It exits 1 only for this report, which was uncommitted in the tree during the run: `CLOUD-REPORT.md:50: tag 'L27'`, and `machine text: home folder` for the sandbox paths it cites. The report is a cloud hand-in and not one of the repo's own files, so I left it as written. The run before the fix, at `28bc6bef5`, failed `times` (see the fix).
- `uv run --locked moxi-dev check --only lint`: exit 0 (run at `28bc6bef5`; the fix changes one TypeScript line, which lint doesn't read).
- `moxi-dev check --only names packages/connector`: exit 0. No Python was touched, so ruff has nothing new.

## Decisions the design left open

1. **Refused's kind words** (medium, forecloses nothing; a question for queue-keeper). 6.4 gives only `bad sign-in requests`, and the drawing isn't in the notes copy. I used `calls without a sign-in`, `bad sign-in requests`, `apps turned away when they asked to sign up` and `requests slowed for asking too often`. Each is one constant in `kindWords`.
2. **Refused's closed line also counts wrong codes, and with nothing else, ended calls** (medium). "The kinds joined" alone would leave a day of only wrong codes, which `bad-sign-in` excludes, or only ended calls, with no line. With nothing at all the line is `nothing refused today`. This only shows when an earlier day holds something.
3. **A non-ok call of comms' `agents` or `check_messages` is worded by its title or name** (medium). `listed your agents` or `read N new messages` would claim a refused or failed read happened. Sends always follow `sent` alone, and facilitate follows the saved `facilitate` field.
4. **`check_messages` words** (light): `read no new messages` for 0, `read 1 new message`, `, none waiting` for `more_waiting` 0, `cleared N` after them, and `read new messages` when no count was logged.
5. **`send_and_wait`'s wait** (light): `sent to NAMES and waited: replied in N s` or `no reply in N s`, with whole seconds. `sent` alone when no recipients were logged.
6. **Refusal words** (light): a plain word for the codes the connector and comms give (`REFUSALS`). An unknown code is shown as itself. A refused call with no code reads `refused`. `other_unread` and `took_ms` are not worded, since 6.2 gives them no words.
7. **Marks** (light). A call row is amber (`waiting`) for `sent` `maybe`, red (`failed`) for any other failed call, and `idle` otherwise. Today's closed row uses the same rule over the day. Refused and Offers rows are `idle`.
8. **Today's closed line** (light): `1 call, from X` in the singular, names with the most calls first, the failed part after ` · `, and the time as `near` with words. With no call today but an earlier one, it reads `no call today`.
9. **A grant no longer kept** (light) is one whose `label`, `app`, `client_name` and `kind` are all null, as `/api/calls` sends it.
10. **`as <identity>`** (light) stands dim after a call's ending, in the same cell.
11. **Earlier days** (light) are a line of day links (`yesterday`, a weekday, a date) in the opened group, with the day open marked. Today's closed line stays today's.
12. **Offers' roster** (medium). The page reads comms' own `/api/roster`, the read comms already offers its pages, and matches a name by its `qualified` form, since the connector's identities are global names. An offline comms lists no one. A roster that can't be read gives a dim `Comms' list of agents can't be read, so the names the connector sends under aren't shown.` (rule 3). The own-name line shows whenever comms is installed.
13. **The places left out** (light): `Security notes` in Refused's foot (B8's, with its text), and no link on the callbacks' `Settings › connector` words.
14. **No render test** (light), as in B6: the page isn't announced, so ui's test shell has no entry for it. That is left to B8's browser tests.
15. **S1's stamp** (light): see S1. The tip is right.

No switch was added and no deploy step is needed, since nothing is announced.

## The cloud session

- **The notes copy** is at `/home/user/moxi-notes`, beside the moxi checkout. It is 782 MiB with 37,871 files, `.git` included (`find -type f`). The clone time can't be told from here.
  - Read: `notes/designs/ui-page-connector/cloud-prompt-b7.md`, `brief-b7-build-2.md`, `base-b7-2.md`, `note-b7.md`, `slices-b7.txt`, and `b6-build.md` whole.
  - Read in part: `design.md` (sections 1, 2.5, 4 to 4.5, 6 to 8, 9 and the data block), and `lead-notes.md` (#b4-burns, #v7-minors, #b6-edge).
  - Searched: `design-records.md`, `b4-build.md`.
  - Not there: the drawing (`~/crafts/moxi-ui/pages/connector/`, named in the design's opening and needed for decision 1's words); I went on from the text. No skill (module-shaping, the commit skill) is here.
- **What this session could not do:**
  - the rounds commands (claim, next, check, merge-target, finish, switch), since there is no round store;
  - the test machines: no mini-2 (Windows) or mac-1 (macOS) runs;
  - the commit step: no `moxi repo rules`, so no Commit-Check trailer. Commits end `[skip ci]` and are made under the sandbox's own identity;
  - the skills: without module-shaping I followed CONTRIBUTING.md and B6's shape (model files with no drawing), and without the commit skill I followed git log's style;
  - Firefox and WebKit runs, a render set, and a look at a render test's picture.
- **Installs and workarounds:**
  - about 1 min, in the background: uv's `native-tls` in `/etc/uv/uv.toml`, the `checker` user, uv and the CA bundle copied, and tini from apt;
  - under a minute: `npm ci` with `NODE_EXTRA_CA_CERTS`;
  - a minute: Chromium 1243 linked as Playwright's 1248 under `/home/checker/.cache/ms-playwright`;
  - about 5 minutes: a probe shim of ui's client (stubbed `api`, `installed`, `setAddress`) served from the scratch folder to look at the built page.
- **Times (UTC):** first command 21:57:11, last push is this report's, at about 22:30. Test and check runs took about 14 minutes of the 33 minutes of wall time: two `--static` runs (about 3 min each), lint (about 3 min), four connector suites (about 35 s each), the browser test, and the Node and web build runs.
- **Tokens**, summed once per message id from this session's transcript (`/root/.claude/projects/-home-user/<session>.jsonl`), taken at 22:24:53 UTC: input 179; cache read 15,496,483; cache creation 206,509; output 74,690; 95 requests.

## Hand-in

state: done
left: none
owed: Windows run of connector's suite and web tests on mini-2, in the job's own folder: `uv run --locked python -m pytest packages/connector -n 2 -q` and `npm ci; npm run check; npm test --workspace packages/connector/web` (changed test files: `packages/connector/web/test/today.test.mjs`, `refused.test.mjs`, `offers.test.mjs`)
owed: macOS run of the same on mac-1: `uv run --locked python -m pytest packages/connector -n 2 -q` and `npm ci; npm run check; npm test --workspace packages/connector/web`
owed: Firefox and WebKit runs of connector's browser test (Chromium passed here): `uv run --locked python -m pytest packages/connector -m browser --ui-browser firefox -n 2 -q` and the same with `--ui-browser webkit`
owed: the scoped check at the tip, by the lead or the queue: `moxi rounds check moxi/ui-page-connector B7 --wait`
owed: the lead's call on decisions 1, 2, 3 and 12 (Refused's kind words, what its closed line counts, a refused read's words, how Offers reads comms' roster)

The stage is built in three slice commits and one fix on `claude/cloud-build-upc-b7` from the base
`e4bf3f47`: `4b51b7fa`, `8d130ffc`, `28bc6bef` and `b2861543`. The builder does not finish; the lead
queues it. Nothing of mine is running, and nothing is uncommitted except this report,
which is the branch's last commit.
