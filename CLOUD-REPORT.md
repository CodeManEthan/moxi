## Fix pass (fxu4-b1-f1)

Start 9bcac9ec70 (the first builder's tip, the same files as d8723ab93a). No merge of
main: the brief's note says this fix takes none, and the cloud prompt forbids it.
Commits: baf5d931d (the fix and its test), 0c499e5cb (the new test's name, after the
names check). Built in a cloud session, not on the lead's computer: see "The cloud
session" below.

### L20 (major): fixed, in the test; no product code changes

**The cause.** The account tests' terminal record is written by `record_with` in
packages/sessions/tests/test_cloud_doctor.py. It held `PATH`, `HOME`,
`CLAUDE_CONFIG_DIR`, `PATHEXT`, `USERPROFILE`, `HOMEDRIVE` and `HOMEPATH`, and no other
name of the test's places. On Windows the fence places the core's config by
`WIN_PD_OVERRIDE_APPDATA` (`moxi_dev.testing.WINDOWS_HOMES`); the core reads the roaming
folder from that variable, else from the shell, never from `APPDATA` or the home
(`moxi.paths`, module doc). On its way to the accounts setting that variable is lost
twice:

- `doctor.timer_env` keeps only `WINDOWS_SYSTEM_ENV`, the user's saved variables and
  `units.unit_env` (`MOXI_HOME` for a tagged home); the fence's
  `WIN_PD_OVERRIDE_APPDATA` is none of these;
- `cloudpull.account_envs` takes the record's names over these, and the test's record
  lacked it too.

So `_account_changes` read the core config from the real roaming folder the shell gives,
found no Claude Code row, and gave one environment under no id; the row checked the
record's account alone and said ok while `spare` or `usual` was signed out. The lead's
guess was half of it: `timer_env` does drop the variable, but the record is the road
the names that place a person's folders come by, and the test's record didn't carry it.

The same holds off Windows, unseen: probed here under the fence on Linux,
`timer_env()` gave `TMPDIR` alone, and `Layout("moxi").config_file(timer_env())` was the
account's real `~/.config/moxi/moxi/config.toml`; only the record's `HOME`, whose
default `~/.config` is where the fence's `XDG_CONFIG_HOME` points, put the tests'
setting back. On Windows the home doesn't place the config, so nothing did.

**Which of the two.** Only the test's places were lost; a real pull finds the setting.
The three cases:

- A plain install: no variable places the config; the scheduled task's pull and the row
  both ask the shell for the roaming folder and read the same file.
- A home named by `MOXI_HOME`: `unit_env` writes it into the unit, `timer_env` carries
  it, and the record holds it; `account_envs` keeps every `MOXI_*` name of its base for
  the accounts lookup (`places`).
- Saved variables of the user: a `WIN_PD_OVERRIDE_APPDATA` (or `MOXI_HOME`) saved in
  `HKCU\Environment` reaches the scheduled task and `timer_env` (`_saved_env`); one set
  only in a terminal reaches the record, which holds both overrides (`terminal`'s core
  set), and `account_envs` takes the record's names.

The pull's own road (`account_envs` in the pull's process) reads the same names, so it
has no such fault.

**The fix.** `record_with` now records each name of the test's places that a real
terminal's record holds, as the test has it: `HOMEDRIVE`, `HOMEPATH`, `PATHEXT`,
`USERPROFILE`, `WIN_PD_OVERRIDE_APPDATA`, `WIN_PD_OVERRIDE_LOCAL_APPDATA` and the four XDG
homes (the tuple `PLACES`, sorted, one per line).

**The test.** New: `test_the_accounts_are_read_where_the_terminal_places_the_core_config`.
The terminal names a config place of its own (`XDG_CONFIG_HOME`, on Windows
`WIN_PD_OVERRIDE_APPDATA`), which a timed pull's unit doesn't carry; the accounts are set
there, `spare` is signed out, and the row must warn naming `spare`. Without the fix it
fails on Linux (`assert 'ok' == 'warn'`: the row says ok, the finding's fault), here;
with it, it passes. The four account tests the finding names are the ones that fail on
Windows without the fix; they are unchanged.

**What the row says when the accounts setting can't be read.** Today: `_account_changes`
logs a warning to the log and gives one environment under no id, so the cloud row checks
the default account (the record's `CLAUDE_CONFIG_DIR`) alone and says ok when that one is
signed in. The core's own doctor row `moxi accounts` warns in that case ("Moxi could not
load the configured accounts", doctor/_run.py). Not mended: the row would need
`account_envs` to tell an unreadable setting from one with no row, a change to its
return that `pull_env` and the pull share, more than a few lines. A setting found in
another place than the person's cannot be told from none at all.

**Runs here** (Linux, 4 cores, Chromium; sessions only):

| Run | Result |
| --- | --- |
| test_cloud_doctor.py at the start, 9bcac9ec70 | 34 passed |
| test_cloud_doctor.py with the new test, without the fix | 1 failed (the new test), 34 passed |
| test_cloud_doctor.py with the fix, five times at -n 2 | 35 passed each time |
| sessions' whole plain suite at -n 2, at baf5d931d | 3337 passed, 13 skipped, 67 s |
| sessions' browser tests (-m browser) at -n 2, Chromium, at baf5d931d | 479 passed, 24 skipped, 814 s |
| test_cloud_doctor.py and test_contract.py at -n 2, at 0c499e5cb | 36 passed |
| `moxi-dev check --static` at baf5d931d | exit 1: names (the new test's name: MX3, fixed in 0c499e5cb) and machine (two lines of the first builder's CLOUD-REPORT.md, replaced by this one); all else pass |
| `moxi-dev check --only names`, `--only machine`, `--only ruff` on packages/sessions at 0c499e5cb | pass |
| `moxi-dev check --only lint` (every package) | pass, 44 s |

The tip's second commit renames one test only: the suites were not run again for it.
Windows was not run (none here): owed, below.

CHANGELOG: not changed; what the person sees doesn't change. No switch.

## The cloud session

- The notes copy: beside the moxi checkout, at moxi-notes; 809M, 38,702 files. Its
  clone's time can't be told from here. Read: notes/designs/fixes-usage-4/
  cloud-prompt-fxu4-b1-f1-fix.md, cloud-brief-fxu4-b1-f1-fix.md, lead-finding-b1-win.md
  and the head of b1-build.md (its table and section names). Not there: the Windows log
  the finding names (on the lead's computer); I went on from the finding's text, which
  names the failing tests and the symptom.
- Not done here that a builder on the lead's computer does: the rounds commands (claim,
  next, check, merge-target, finish, switch); runs on mini-2, mac-1, mini-1 and mac1-vm
  (vm-suite.sh, vm-static.sh, mini2-turn.sh); the commit step's `moxi repo rules` and
  Commit-Check trailer; the commit skill (I followed CONTRIBUTING.md's naming and the
  repo's commit style: short subject, plain body, `[skip ci]` last).
- Installed or worked around: uv's native TLS (/etc/uv/uv.toml), a `checker` user, uv,
  the CA bundle, tini (under 1 min together); Chromium linked to the revision Playwright
  asks for, 1248, from the preinstalled 1243 (1 min). The first names run took a path
  filter that matched nothing and passed; the whole static check found the name.
- Times (UTC, 2026-12-31): first command 04:15:02; first push 04:21; the last push is
  this report's commit, 04:49. Test and check runs: about 25 of the 40 minutes.
- Tokens, taken 04:40:49 UTC from this session's transcript (51 requests): input
  96, cache read 4,417,315, cache creation 80,584, output 20,030.

## Hand-in

state: done
left: none
owed: on Windows (mini-2), the changed file green: `~/tmp/queue-keeper/mini2-turn.sh moxi remote run mini-2 -- uv run --locked python -m pytest packages/sessions/tests/test_cloud_doctor.py -n 2`
owed: on macOS (mac-1), the same file: `moxi remote run mac-1 -- uv run --locked python -m pytest packages/sessions/tests/test_cloud_doctor.py -n 2`
owed: sessions' browser tests in Firefox and WebKit: `vm-suite.sh sessions -m browser` on the lead's lanes, as the lead runs them
owed: `moxi rounds check moxi/fixes-usage-4 B1 --wait` at the tip, queued by the lead

The fix is in the test fixture alone: the code reads the accounts setting where a real
terminal places it on every system. The re-check reads the diff against 9bcac9ec70
(d8723ab93a on the lead's computer).
