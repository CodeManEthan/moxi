## Fix pass (sas-b8-f1)

Built in a cloud session, on branch claude/cloud-build-sas-b8-f1 from 6df18cd09f (the same files as d1e3514e2a). Nothing outside the scope was found or changed.

### What changed

One file: packages/services/tests/test_browser_page.py, in commit 47928e1b6.

1. `test_the_rows_that_need_him_rise_first_worst_first`: `rank` now follows `risen` and `byName` in packages/services/web/src/list-model.ts, group by group:
   - fails come first, ordered by `ended` (the one that went down first comes first);
   - then the `last-run` rows, oldest `last_run.at` first;
   - then the `unknown` rows, which have no time;
   - within the fail and last-run groups, a missing time goes after the rows that have one, as the page has it;
   - ties go by the shown name (title, else name), compared case aside (`casefold`, then the raw shown name), then by id.

   The whole order of the risen rows is still asserted with `ids(risen) == want`. Before, the test sorted every group by the raw `name`, and the fails ignored `ended` too. The page's fail order by `ended` was not in the old test. Following it is part of "follow them for each group", and it changes nothing for the seeded rows.
2. The file's other orders:
   - `test_moxis_own_rows_are_one_group_by_module` already sorts by `title or name` (plus module and switched-off). It doesn't use the raw name. It is case-sensitive, but rounds/sweep has risen and is not in that group, so this build's row can't turn it red. It is green, and I left it as it is.
   - The other `sorted(...)` calls (lines 521, 1419, 1441) are set or position checks, not name orders. I left them.
3. No source of services or rounds was changed.

### Runs (all in this cloud sandbox: Linux, 4 cores, Chromium 1243 symlinked as the 1248 that Playwright 1.64.1 asks for)

- At the base, `-m browser -k rise_first_worst_first`: 2 failed, both with "At index 5 diff: 'rounds/sweep' != 'launcher/scratch'". The fault is reproduced.
- After the fix, `-m browser -k "rise_first_worst_first or moxis_own_rows"`: 4 passed.
- After the fix, the whole file in Chromium, `uv run --locked python -m pytest packages/services/tests/test_browser_page.py -m browser -n 2`: 120 passed in 201 s.
- Plain services suite, `uv run --locked python -m pytest packages/services/tests -n 2`: 2241 passed, 1 skipped in 78 s. The brief's "no whole suite" and its load rule pull different ways. This run is cheap, so I made it once.
- `moxi-dev check --only names packages/services`: exit 0.
- `moxi-dev check --only lint packages/services`: exit 0.
- `ruff check` on the file: all checks passed.
- `ruff format --check` would reformat the file, but the base file is just as unformatted, and the repo doesn't use ruff format. I left the formatting as it was.
- `moxi-dev check --static` (whole) was not run here (see owed).

## The cloud session

- Notes copy:
  - It was at /home/user/moxi-notes, beside the moxi checkout. Size: 752M, 36242 files. Its clone time can't be told here, since it was cloned before the first command.
  - Read: notes/designs/scratch-age-sweep/cloud-prompt-sas-b8-f1-fix.md and cloud-brief-sas-b8-f1-fix.md. I grepped verify-b8-sas-b8-vb1.md and queue-sas-b8-f1-fix.md for the failing names.
  - Not needed: b8-build.md, since the brief's scope is whole without it.
  - Named but not there: none of the brief's own files. The helper scripts it names (vm-suite.sh, vm-static.sh, mini2-turn.sh) and the comms messages it cites live on the lead's computer. I went on from the brief's text.
- What this session could not do that the lead's computer does, one item each:
  - `moxi rounds` claim, next, check, merge-target, finish and switch: there is no round store here.
  - mac1-vm, mini-1, mini-2 and mac-1 runs.
  - The repo's commit rule (`moxi repo rules`): I committed in the style of git log, with no trailers and [skip ci] last.
  - Skills: CONTRIBUTING.md stood in. Without the skills I decided only the commit subject's `services:` prefix, after git log.
  - Firefox and WebKit runs.
- Installs and workarounds, about 2 minutes in all:
  - uv native-tls (/etc/uv/uv.toml)
  - the checker user, and uv and the CA bundle copied to /usr/local
  - tini from apt
  - a Chromium 1243 symlinked as the 1248 that Playwright asks for
  - chmod a+x /home/user, so that checker can reach the checkout
- Times (UTC):
  - First command: 2026-12-30 04:31:02.
  - Code push: 04:34:59. The last push is this report's commit, just after 04:39.
  - Of about 9 minutes of wall time, about 6 went to test and check runs: browser runs about 4.5 minutes, plain suite 1.3, checks about 0.5.
- Tokens: taken at 04:38:44 UTC from this session's transcript (the newest .jsonl under /root/.claude/projects/-home-user), once per message id:
  - input 34
  - cache read 1,028,856
  - cache creation 39,434
  - output 8,123
  - requests 18

## Hand-in

state: done

owed:
- Static check on mac1-vm: `/home/jpluto/tmp/rl-checks/vm-static.sh`
- Services plain suite on mac1-vm, for its vm-suite lines: `/home/jpluto/tmp/rl-checks/vm-suite.sh services`
- Firefox: `uv run --locked python -m pytest packages/services/tests/test_browser_page.py -m browser --browser firefox`
- WebKit: `uv run --locked python -m pytest packages/services/tests/test_browser_page.py -m browser --browser webkit`
- Windows (mini-2): `/home/jpluto/tmp/queue-keeper/mini2-turn.sh moxi remote run mini-2 uv run --locked python -m pytest packages/services/tests/test_browser_page.py -m browser`
- macOS (mac-1): `flock -w 600 -E 75 /home/jpluto/tmp/moxi-lead/waits/mac-1.lock moxi remote run mac-1 uv run --locked python -m pytest packages/services/tests/test_browser_page.py -m browser`
