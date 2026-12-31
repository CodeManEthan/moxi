## Fix pass (mhl-b1-f1)

Fix pass of stage B1, on `claude/cloud-build-mhl-b1-f1`, from the first builder's tip
6b5416afd78f315d1b4ad298c7f50290971d6f20 (the same files as 245c3f6062 on the lead's
computer). One package: packages/comms.

**The merge:** none. The brief's lead note says this fix takes no merge of main, and the
cloud prompt forbids one; main was neither fetched nor merged.

**Finding L1 (major), fixed** in commit 94f8dcae2 (`comms: an open hold episode holds
again on the next mail error`).

- The cause, as the checker said: `HostedAdapter._judge_hold` counted a failed turn only
  when it took mail, and armed the hold on that count reaching two; a synthetic end on a
  turn that took no mail armed the hold with the count at zero, so after the deadline's
  one digest the digest's own `error` counted to one and armed nothing.
- The fix, read from the open episode and not from a second count: `_judge_hold` now
  arms the hold for a turn that took mail and ended `error` when the count reaches two
  **or** the hold's episode is open (`self._hold.started is not None`). The episode
  opens at the first arming, however it came, and closes only when a turn ends
  `answer`, so every further mail-bearing `error` in it arms the hold at the next step
  (LimitHold already doubles the step within an episode and tells once per episode). The
  first arming (scope term 2), the Claude adapter, and the notice's words are unchanged.
  A turn that took no mail and ended `error` still arms nothing unless it is synthetic,
  as before.
- Words: `_judge_hold`'s docstring, the hold paragraph of `hosted.py`'s module docstring
  and the hold sentence of `docs/protocol.md` under `turn_ended` say that the open
  episode arms again at the next step, however the hold first came. No CHANGELOG change:
  the Unreleased bullet the build added already says a further error takes the next step.
- Tests, in `tests/test_hosted_hold.py`, each run for the acp, codex and opencode
  adapters, on the hold's clock moved by hand:
  - `test_an_error_after_a_synthetic_hold_takes_the_next_step`: a person's turn ends
    synthetic while one mail waits (no mail taken); the first step passes and the one
    digest goes in; its turn ends an ordinary `error`; the hold stands again, nothing
    goes in after one more first step, the digest goes in after the second (the next
    step, 120 s), and only one notice was told. **Red before the fix** (3 failed, one per
    adapter, on `assert run.adapter.limit_hold, "the open episode holds again"`), green
    after.
  - `test_an_answer_after_a_synthetic_hold_closes_the_episode`, its neighbour: the same
    start, the digest's turn ends `answer`; the hold and episode end, a new mail's single
    `error` holds nothing, and it is handed again at the next release point. Green before
    and after, as a neighbour that guards the closing rule (it asserts behaviour the old
    code already had).
  - A shared helper `synthetic_end_with_no_mail` makes the start of both.
- No Citations moved rows: no older assertion or test changed.
- **The new tip:** 94f8dcae2 for the code; this report is the commit after it.

### Runs (this cloud sandbox, Linux, 4 cores, Python 3.12, unprivileged user, -n 2, one run at a time)

- The new tests against the unfixed `hosted.py` (the base's file put back for the run):
  3 failed, 3 passed. With the fix: 6 passed.
- `test_hosted_hold.py` five times in a row: 36 passed each time (53.4 to 53.8 s).
- `test_hosted.py`, `test_claude_adapter.py`, `test_claude_headless.py`,
  `test_codex_adapter.py`, `test_acp_comms.py`, `test_opencode_hosted.py`,
  `test_contract.py`: 307 passed (73 s). The Claude adapter's tests are unchanged and
  green.
- packages/comms, every test file, in four runs of a quarter of the files each, sorted by
  name, run detached (no test skipped for a claude process above it): 1872 passed,
  21 skipped (265 s); 2080 passed, 10 skipped (197 s); 2460 passed, 34 skipped (300 s);
  2643 passed, 11 skipped (249 s). In all 9055 passed, 76 skipped, none failed (the
  first build's 9049 and the six new).
- packages/comms browser tests, `-m browser`, Chromium: 135 passed (537 s).
- `moxi-dev check --only names packages/comms`: exit 0. `ruff check` on the two touched
  Python files: clean. (`ruff format --check` would reformat both files at the base as
  well; the repo does not run it, and I left the format as it was.)
- `moxi-dev check --static`: exit 1, on `tags` alone, for one tag the check found at
  line 223 of `CLOUD-REPORT.md` as it was: the first builder's report, which this file
  replaces. Run again with this report in place, it flags only a finding's id in this
  report itself, which the report must name; no code or test file has a tag. Every other part passed
  (refs, names, ruff, release, pronouns, machine, times, reads, starts). It is re-run on
  this report below in the Hand-in note.
- `moxi-dev check --only lint packages/comms`: exit 0 (sync pass, lint pass).
- No timed test failed on its bound.

### Decisions

- The fix reads the open episode, as the lead's note allows, and keeps `_failed_turns`
  as the count of the first arming only; no new state.
- A synthetic end that arms the hold within an open episode still says the no-request
  words, and an ordinary one says the in-a-row words; since the notice goes once per
  episode, a re-arming tells nothing new. Light; forecloses nothing.
- Without the commit skill, I followed CONTRIBUTING.md and the log's style: a
  `comms:` subject, a plain body, no trailers, `[skip ci]` last.

## The cloud session

- The notes copy was at /home/user/moxi-notes, beside the moxi checkout: 832 MB, 39,532
  files. It was in place before my first command; how long its clone took I can't tell.
  Files of it I read: the round folder's cloud-prompt-mhl-b1-f1-fix.md,
  cloud-brief-mhl-b1-f1-fix.md, verify-b1-mhl-b1-vb1.md, b1-build.md and scope.md. No
  file I was sent to was missing; the comms messages and the helper scripts the brief
  names are on the lead's computer only, and I went on from the brief's text.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round
    store here; no switch was needed (the fix adds no setting and no step after landing);
  - Windows (mini-2) and macOS (mac-1) runs, mac1-vm and mini-1: owed, below;
  - Firefox and WebKit runs: owed, below;
  - the commit step's `moxi repo rules` and its Commit-Check trailer;
  - the skills the brief names: none here; CONTRIBUTING.md and the git log instead.
- What I installed or worked around, each with its time: `/etc/uv/uv.toml` with
  native-tls (uv calls it deprecated; it works), the checker user, uv and the CA bundle
  copied, the checkout chowned and safe.directory set, tini from apt: under a minute
  together. Playwright asks for Chromium revision 1248; the sandbox has 1243, linked
  under that name in checker's cache: under a minute.
- Times (UTC): first command 11:32:14; the fix pushed 11:45:37; the last push is this
  report's own, at about 12:20. Of the wall time, about 41 minutes went to test and
  check runs.
- My own token count, from this session's transcript
  (/root/.claude/projects/-home-user/<session>.jsonl), summed once per message id at
  12:17:03: input_tokens 57, cache_read_input_tokens 2,274,407,
  cache_creation_input_tokens 63,893, output_tokens 11,019, over 30 requests.

## Hand-in

state: done
left: none
owed: the changed test file on Windows (mini-2), from packages/comms: `uv run --locked python -m pytest -n 2 tests/test_hosted_hold.py tests/test_hosted.py tests/test_claude_adapter.py`
owed: the changed test file on macOS (mac-1), from packages/comms: `uv run --locked python -m pytest -n 2 tests/test_hosted_hold.py tests/test_hosted.py tests/test_claude_adapter.py`
owed: packages/comms browser tests in Firefox and WebKit, from the repository's root: `uv run --locked python -m pytest -n 2 -m browser --browser firefox --browser webkit packages/comms/tests` (no page changed)
owed: the scoped check at the tip: `moxi rounds check moxi/mail-waits-while-model-fails B1 --wait`

The finding is fixed in 94f8dcae2 with a test that is red before it; nothing else
changed. No page changed, so no render set is owed. The lead queues the finish.
