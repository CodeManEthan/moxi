# Fix pass (voi-b4-f2)

Branch `claude/cloud-build-voi-b4-f1-voi-b4-f2`, from `232645fb88` (the first fix pass's
tip; the brief's `af830a3be4` names the same files). Fix commit `0b10b03a1`, a change to the
words only. The new tip is the commit of this report, on top.

**Merge:** none. The lead's note says this fix takes no merge, and the cloud prompt forbids
fetching main.

**Citations moved:** none. No code moved: the one source change is `Watch`'s docstring.

## The findings

I read each new sentence against the code. `TurnEnded` in `results.py` has no text field.
The Claude Code runner's `turn.complete` report hands Claude Code's own `e.answer` on as
`answer`. `stepTap` in `register.ts` posts text it gathered for `STEP_EVERY_MS` (100 ms),
with no separator, and `turn.step`'s `finally` makes the last post.

- **L61 (minor): fixed in the words.** Each place now says that a turn's end carries no
  text and that what a turn wrote before the first streaming watch isn't given. Each also
  says that a delivery's `Ended.answer` (`answer` on `ended`) holds only the text after the
  turn's last tool call, while the stream carries the whole turn's text, and that text
  before and after a tool call joins with no space, so a reader puts the break at the
  `ReplyTool` (`reply.tool`). The places:
  - `packages/turns/README.md`, the reply-stream paragraph. "comes only with its end" and
    "with the same final text" are gone.
  - `packages/turns/CHANGELOG.md`, this build's Unreleased entry. "the turn's one end with
    its final text" is gone.
  - `Watch`'s docstring in `src/moxi_turns/client.py`. "only in the turn's end" is gone.
  - `contracts/socket-protocol.md`, the `watch` section. "only in its `turn.ended`" and
    "The final text is the `turn.ended`" are gone. The `answer` line under "Outcomes and
    sources" now adds "the text after the turn's last tool call if it made one".

  I checked README line 13 ("a delivery ... its end carries the turn's final text") and
  left it: a delivery's `ended` does carry `answer`. A search of the package's docs, source
  and tests for "only with its end", "only in the turn's end", "same final text", "one end
  with its final text" and "only in its turn.ended" finds nothing else.
- **L62 (minor): fixed in the words.** The README, the changelog's cancel entry, `Watch`'s
  docstring and the protocol's `watch` section each say that the last tenth of a second of
  a cancelled turn's text can be missing from the stream. The protocol also says why:
  Claude Code aborts the runner's last post along with the turn.

No new field, no change of behaviour, and no test changed: no test holds the old words.
These are words-only findings, so they need no new test. The tests that read the contract
or the README ran green: `test_contract.py`, `test_acp_at_names.py` and
`test_codex_user.py`, 315 passed and 3 skipped.

**Decision taken without the skill:** I read CONTRIBUTING.md in place of the commit and
module-shaping skills. The commit message uses the repo's style: a `turns:` subject and a
plain body, with no round, ruling or finding tag.

## Runs (this cloud machine, Linux, 4 cores, `-n 2`, as the `checker` user)

- `packages/turns/tests` whole, plain: 8276 passed, 45 skipped, **1 failed** in 915.9 s.
  The red was `test_opencode_host_2.py::test_a_fork_made_in_the_window_is_followed_and_takes_mail`:
  `Refused(reason='stale-turn')` where `Started` was expected, under load. It passed alone
  3 times out of 3 and as a whole file (123 passed, 51.8 s). The code it runs is the same at
  the base, since this fix changes only words. The first fix pass saw the same file's timing
  reds in its whole run.
- `packages/turns/tests -m browser` (Chromium 1243, linked as the revision 1248 that
  Playwright asks for): 86 passed in 196.5 s.
- `moxi-dev check --only names|refs|ruff|pronouns|machine packages/turns`: each passed.
- `moxi-dev check --only lint packages/turns`: sync pass, lint pass, exit 0.
- `moxi-dev check --static`: refs, names, ruff, release, pronouns, machine, times, reads
  and starts pass. **Tags fail**, only on 11 lines of the first builder's `CLOUD-REPORT.md`,
  which this report replaces. This report also names finding ids, as every cloud report
  does. It found no package to pick (no main here).

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, 838 MB, 39,817 files. I can't tell how long
  its clone took. Files I read: `notes/designs/voice-package/cloud-prompt-voi-b4-f2-fix.md`,
  `cloud-brief-voi-b4-f2-fix.md` and `lead-finding-b4-l61.md`. I also read `live-b4.md`
  (its headings, and from "What differs from the promised words" to the end) and
  `b4-build.md` (its headings, the voi-b4-f1 fix pass's head and its hand-in). No file I
  was sent to was missing. The comms messages the brief cites aren't here, and I went on
  from the brief's text.
- **Not possible here:** the rounds commands (claim, next, check, merge-target, finish,
  switch); mini-2, mac-1, mini-1 and mac1-vm runs (`vm-suite.sh`, `vm-static.sh`,
  `mini2-turn.sh`); `moxi repo rules` and its Commit-Check trailer; the skills; Firefox and
  WebKit.
- **Installed or worked around:** uv's `native-tls`, the `checker` user, uv and the CA
  bundle copied out, and tini, about 1 min, run in the background. Chromium linked for
  Playwright, about 1 min. My first `--static` call was refused because it can't take
  `--base`; the rerun without it cost about 5 min.
- **Times (UTC):** first command 17:14:47; first push (the fix) 17:32:44. The last push is
  this report's, about 17:50. Test and check runs took about 30 of the roughly 35 minutes.
- **Tokens** (this session's transcript, summed once per message id, at 17:47:26 UTC):
  input 91, cache read 3,792,875, cache creation 68,925, output 14,239, requests 48.

## Hand-in

state: done
left: none
owed:
owed: Windows, on mini-2: `uv run --locked python -m pytest packages/turns/tests/test_contract.py packages/turns/tests/test_acp_at_names.py packages/turns/tests/test_codex_user.py -n 2`
owed: macOS, on mac-1: `uv run --locked python -m pytest packages/turns/tests/test_contract.py packages/turns/tests/test_acp_at_names.py packages/turns/tests/test_codex_user.py -n 2`
owed: `uv run --locked python -m pytest packages/turns/tests -m browser --browser firefox` and `--browser webkit`
owed: `moxi rounds check moxi/voice-package B4 --wait` at the tip, by the lead or the queue

The fix is words alone, all in `packages/turns`. Nothing is uncommitted. Nothing of mine
still runs. The red in `test_opencode_host_2.py` is a timing one, seen only in the loaded
whole run, and is worth watching on the lead's machines.
