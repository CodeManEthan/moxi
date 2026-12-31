# B1 build: a hosted session holds its mail while its model fails

Stage B1, two slices, built in order on `claude/cloud-build-mhl-b1` from the base
f621d796121235551e8f5f9aa79fc283b11cc64b. One package: packages/comms. packages/turns
and packages/moxi are not touched. No slice was on the branch before this build.

All runs below: this cloud sandbox, Linux, 4 cores, Python 3.12, as an unprivileged
user, pytest at -n 2, one run at a time.

## S1: the hold moves into a module of its own

Commit 6a37277bc (`comms: the limit hold is a module of its own`). Its subject and body
went out on one line: the message lacks the blank line after the subject. It was pushed
before I saw it, and a pushed commit is not amended; the text is right, only the line
break is missing.

What it built:

- `packages/comms/src/moxi_comms/adapters/limit_hold.py`, new: `LimitHold`, with the
  state and steps the Claude adapter had in `_set_limit_hold`, `_end_limit_episode`,
  `_notify_limit_hold` and its part of `_hold_expired`: the deadline (a stated reset in
  the future, else the backoff step), the steps from `FIRST_S` (60 s) doubling to
  `MAX_S` (1800 s), the episode, the one notice to the directors or the queue owner on a
  worker thread, and `clear()` for a passed deadline (the episode stays open). It takes
  the adapter's logger, so the log lines (`limit hold for %s: kind %s, %s`, the notice
  line, `telling the limit hold for %s failed`) come from the same logger
  (`comms.claude.adapter`) with the same words. The thread name `comms-limit-hold` is
  kept.
- `claude_adapter.py`: the adapter makes one `LimitHold` in its constructor, on its own
  `clock`, with `on_change` setting the shim's `delivery_hold`. `_set_limit_hold`,
  `_end_limit_episode`, `_notify_limit_hold` and `_hold_expired` stay, as thin callers,
  with the same steps and guards; the tick reads `self._hold.standing` and
  `self._hold.passed()`.

The names `test_claude_adapter.py` reads are kept working, so that file is not changed:
`limit_hold` (property), `_hold_deadline` and `_hold_step` (read-only properties over the
hold), `LIMIT_HOLD_FIRST_S` and `LIMIT_HOLD_MAX_S` (module constants of
`claude_adapter`, read when an adapter is made, which is when the tests have patched
them), `_moment` (now `limit_hold.moment`), and `claude_adapter.teller` (still imported
there, marked `noqa: F401` with its reason, since the tests patch `teller.tell` through
it). No older assertion changed.

Tests, before the commit: `test_claude_adapter.py` and `test_claude_headless.py`, 151
passed in 36 s. Checks: `moxi-dev check --only names`, `refs`, `ruff`, `times`,
`pronouns`, `machine` on packages/comms: clean after one fix (ruff FBT003, the hold's
`on_change(True)` became `on_change(standing=True)`).

What the next slice must know: the hold's clock and wall clock are injectable; `arm`
takes `tells` (whether the notice goes now), and S2 adds `why`.

## S2: a hosted session uses the hold

Commit c422d596e (`comms: a hosted session holds its mail while its model fails`).

What it built, in `hosted.py` (`HostedAdapter`, the body of the Codex, OpenCode and ACP
adapters):

- The watch's `TurnEnded` now passes `synthetic`, `error_kind` and `resets_at` (read
  with `getattr`, so an older event without them reads as before) to `_turn_ended`.
- `_judge_hold`, under the lock and before the turn's `turn_ended` frame goes (so the
  release point that frame makes meets the hold already standing): `answer` ends the
  hold and its episode and clears the count; a turn that took mail (any message id among
  the digests it names) and ended `error` counts; the second in a row arms the hold, and
  an end marked synthetic arms it at once, whoever began the turn; `aborted` and
  `refusal` arm nothing and change no count; a turn that took no mail and ended `error`
  neither counts nor clears the count. A hand-in refused or lost (no turn) never reaches
  `_turn_ended`, so it arms and counts nothing, as before.
- `_hold_stands`, at the top of `flush`, under the lock: while the hold stands nothing is
  handed in, plain or sent to steer (it runs before the steer branch). Once its deadline
  has passed, with no turn open, nothing in hand, no reply block and a session to hand
  to, it clears (the episode stays open) and this flush is the one probe: the queue goes
  in as one digest through the ordinary path, or, with nothing queued, a `look` (a
  release point of its own) brings the waiting rows, which then go as one digest. A
  further error takes the next step, since the count is still at two or more.
- The hold's deadline is read on `watch_clock`, the monotonic clock the constructor
  already takes (and every subclass already passes through), so acp.py, codex.py and
  opencode_hosted.py are not changed. Its notice goes to `_directors()` (the
  launch-declared directors), else the queue owner.
- `limit_hold.py`: `arm` takes `why`, what the notice says of the turn's end; its
  default `NO_REQUEST` ("with no model request") is the Claude adapter's words, so its
  notice is unchanged. A hosted hold armed by two errors in a row says "in a second turn
  in a row that took mail" instead, since a model that refuses has made a request.
- `hosted.py`'s module docstring: its table of turn ends gains `error` and `synthetic`,
  and a paragraph says the hold's rule.
- `docs/protocol.md`, beside what it says of a turn that ended any other way under
  `turn_ended`: the hold, for hosted adapters and the Claude Code adapter.
- `CHANGELOG.md`: one bullet at the top of Unreleased.
- `tests/fake_turns.py`: its `TurnEnded` carries `synthetic`, `error_kind` and
  `resets_at` (defaults as turns' own), and `end_turn` takes them.

### The tests (tests/test_hosted_hold.py, new)

Each test runs for each hosted adapter (`acp`, `codex`, `opencode`), on the real daemon
rig over `fake_turns.FakeSession`. The hold's clock is moved by hand; no test waits on
time (a test looks for a hand-in that must not come for 0.4 s). The daemon's back-off
for an unhandled hand is set to 0, the worst case: each release point hands the waiting
rows at once.

| Test | Red at S1 (old hosted.py) | Green |
|---|---|---|
| `test_two_mails_and_a_model_that_fails_for_an_hour_hand_in_at_most_eight_times` | red: 63 hand-ins in the hour | 7 hand-ins; one notice, to the directors, without the mails' text |
| `test_one_failure_holds_nothing_and_the_mail_comes_again` | green (as today, by design: it asserts today's behaviour) | green |
| `test_a_turn_the_person_typed_ends_the_hold` | red: the mail went in again at once | green |
| `test_a_stated_reset_in_the_future_is_the_deadline` | red (no hold) | green |
| `test_a_stated_reset_in_the_past_takes_the_first_step` | red (no hold) | green |
| `test_esc_twice_holds_nothing` | red only on `limit_hold` being absent; the hand-ins it counts are today's | green |
| `test_an_end_marked_synthetic_holds_at_once` | red (no hold) | green; also the next step after a probe that fails, and one notice an episode |
| `test_mail_sent_to_steer_waits_while_the_hold_stands` | red (no hold) | green |
| `test_only_mail_turns_count_and_an_answer_breaks_the_row` | red (no hold) | green |
| `test_a_mail_held_across_a_daemon_restart_still_waits` | red (no hold) | green |

Red run: the final test file against S1's `hosted.py` (Codex adapter, before the file
was parametrized over the three adapters): 9 failed, 1 passed (the single failure) in
3 s. Green runs of the final file: 30 passed in 52.6 s; the Codex-only version passed
five times in a row (10 passed, 18.5 s each). The five repeats of the parametrized
file are below under the whole suite.

The scope's tests, each named: two mails failing for an hour (at most 8 hand-ins: 7);
one single failure (no hold, the mail comes again at the next release point, as
today: a single failed mail is not handed again by its own turn's end, since the daemon
leaves a turn's unhandled rows out of that turn's release, so the test makes the next
release point with a turn the person typed); recovery by a turn the person typed; a
stated reset in the future, and one in the past; Esc twice; an end marked synthetic;
mail that asks to steer while the hold stands.

How "nothing may lose a mail" was checked: `test_a_mail_held_across_a_daemon_restart_still_waits`
arms the hold with two mails, stops and starts the daemon, and checks that the new
binding hands both rows again, that they wait in the adapter's queue under the hold,
that both rows are still in the daemon's queue (none acked), and that the deadline lets
them in as one digest. Under the hold the rows are only ever handed to the binding or
waiting at the daemon; the hold acks nothing, and the adapter's queue is memory only, so
a host restart (a new launch, a new adapter, no hold) finds the rows waiting at the
daemon, as any binding's end leaves them. That last case has no test of its own: it is
the daemon's existing rule for a binding's end, which the hold does not touch.

Other runs before the commit: test_hosted.py, test_hosted_hold.py,
test_claude_adapter.py, test_claude_headless.py, test_codex_adapter.py,
test_acp_comms.py, test_opencode_hosted.py, test_reconnect_mail.py,
test_steered_acp.py and test_codex_turns_host.py in one run: 503 passed in 157 s.
Checks on packages/comms: names, refs, ruff, times, pronouns, machine, starts: clean.

### What `ExitWatch` does with errors (scope term 4)

`ExitWatch` (adapters/headless.py) does not count errors. A brief turn that ends `error`,
`aborted` or `refusal` ends the session, cause `brief-failed`, after its wait for
background work, and a brief turns refused or lost ends it at once. A later turn's end,
`error` included, only resets the clocks the rule counts from (`idle=`, the `unknown`
span) and drops a cause that waited for background work; the adapter records a later
turn that ended `answer` or `error` for the launcher (`_record_turn_result`). This build
changes none of it. The brief is not mail: it is handed in by `_deliver_brief`, not by
`flush`, so the hold never holds it, and its turn took no message id, so it never counts
toward the hold (a synthetic brief end arms the hold, and the brief's failure ends the
session anyway). `done` reads the daemon's count of rows handed to the binding and
unacked: mail the hold keeps in the queue is handed and unacked, so a held session does
not end `done` while that mail waits, which is what it does today for mail queued behind
a running turn.

### The ACP adapter (scope term 5)

It loops the same way, and uses the hold with no change to acp.py: `AcpAdapter` is a
`HostedAdapter` (acp.py line 34, `from .hosted import FIND_STEP, WAIT_RETRY,
HostedAdapter`; line 223, `class AcpAdapter(HostedAdapter):`) and overrides none of
`_on_event`, `_turn_ended`, `flush` or `_on_result` (its own methods are
`_find_host_pid`, `find_session`, `cache_source`, `session_report` and `_record_write`).
The hosted body's change reaches it, the Codex adapter and the OpenCode adapter alike,
and `test_hosted_hold.py` runs every test on each of the three.

## Decisions the scope left open

1. **What breaks "in a row".** Only a turn that ended `answer`. An `aborted` or `refusal`
   turn between two failed mail turns neither counts nor breaks the row (the scope's own
   words: "with no turn that ended `answer` between them"). Light; it forecloses
   nothing: making Esc break the row is one line in `_judge_hold`.
2. **A synthetic `aborted` or `refusal` end arms nothing.** The scope says those arm
   nothing; synthetic arms at once only for the other outcomes. The Claude adapter is
   unchanged (it arms on any synthetic end that is not `answer`). Light.
3. **The hold's clock is `watch_clock`**, the constructor's existing monotonic clock, not
   a new parameter, so no subclass (acp.py, codex.py, opencode_hosted.py) changes. Light;
   a separate clock can be added later.
4. **The notice's words for a hosted hold armed by two errors** say "in a second turn in
   a row that took mail" in place of "with no model request", which would be untrue
   there. The Claude adapter's words are unchanged. Light.
5. **The probe after the deadline** is the queue as one digest, or, with an empty queue,
   a `look`, as the Claude adapter does. Once the hold has cleared, mail sent to steer
   may join the probe's turn, as in the Claude adapter. Light; forecloses nothing.
6. **A hold in a headless launch** is armed the same way; its brief is never held, and
   its exit rule is unchanged (above). Light.
7. **The single-failure test** asserts today's behaviour and is green on the old code
   too; the scope asks for it as the "as today" case. The Esc-twice test is red on the
   old code only because `limit_hold` did not exist there.

No switch, no deploy step, no config key: the hold is on for every hosted session as
soon as the package is installed.

## Older assertions changed

None. `test_claude_adapter.py` is not changed. `fake_turns.py`, a test kit, gains three
fields with defaults and three keyword arguments; no test that uses it changed.

## The whole suite and the checks, at S2's tip (c422d596e)

- packages/comms, every test file, in four runs of about a quarter of the files each
  (sorted by name), -n 2: 1809 passed, 20 skipped (199 s); 2137 passed, 11 skipped
  (171 s); 2436 passed, 34 skipped (273 s); 2667 passed, 11 skipped (232 s). In all
  9049 passed, 76 skipped, none failed. Run detached, so no test was skipped for a
  claude process above it.
- packages/comms browser tests (`-m browser`), Chromium: 135 passed (513 s).
- `test_hosted_hold.py` five times in a row, -n 2: 30 passed each time (53 to 56 s).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns,
  machine, times, reads, starts pass); `moxi-dev check --only lint packages/comms`:
  3 contracts kept, no dependency issue, exit 0.
- No timed test failed on its bound.

## The cloud session

- The notes copy was at /home/user/moxi-notes, beside the moxi checkout: 827 MB, 39,260
  files (its commit e0ab0aa5). It was in place before my first command; how long its
  clone took I can't tell. Files of it I read: the round folder's
  cloud-prompt-b1.md, brief-b1-build-1.md, note-b1.md, scope.md, base-b1-1.md,
  lead-notes.md, round-note.md and slices-b1.txt. Not read: queue-mhl-b1-vb1.md (the
  verifier's brief). The design.md the brief names does not exist (scope.md is the
  whole scope, as the prompt says). scope.md cites
  designs/opencode-2-host/live-b1-oc2-b1-live-lin.md (F4); it is in the copy and I did
  not need it. No file I was sent to was missing.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round
    store here; no switch was needed;
  - Windows and macOS runs (mini-2, mac-1) and Firefox and WebKit runs: owed, below;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: commits carry no
    trailers and end with `[skip ci]`, as this prompt says;
  - the commit and module-shaping skills: none here. Without them I followed
    CONTRIBUTING.md: units in names (`FIRST_S`, `MAX_S`), a bool keyword at its call
    (`on_change(standing=...)`), a CHANGELOG bullet at the top of Unreleased, no version
    change; the new public module is `adapters/limit_hold.py` with an `__all__`, in the
    package that uses it (comms), not in the core.
- What I installed or worked around, each with its time: `/etc/uv/uv.toml` with
  native-tls, the checker user, uv and the CA bundle copied, the checkout chowned and
  safe.directory set, and tini from apt: under a minute together. Playwright asks for
  Chromium revision 1248; the sandbox has 1243, linked under that name in checker's
  cache: under a minute, and the browser suite ran on it. A first whole-suite run in
  one piece was going to pass the 55-minute bound I gave it, so I stopped it (my own
  process, by its pid) after 6 minutes and ran the suite in four parts instead: about
  6 minutes lost. `uv` warns that native-tls is deprecated; it works.
- Times (UTC): first command 09:52:18; last push: the report's own push, at the end of
  this session (about 10:56). Of the wall time, about 48 minutes went to test and check
  runs.
- My own token count, from this session's transcript
  (/root/.claude/projects/-home-user/<session>.jsonl), summed once per message id at
  10:54:26: input_tokens 209, cache_read_input_tokens 18,559,779,
  cache_creation_input_tokens 210,921, output_tokens 66,960, over 109 requests.

## Hand-in

state: done
left: none
owed: the changed test files on Windows (mini-2), from packages/comms: `uv run --locked python -m pytest -n 2 tests/test_hosted_hold.py tests/test_claude_adapter.py tests/test_claude_headless.py tests/test_hosted.py`
owed: the changed test files on macOS (mac-1), from packages/comms: `uv run --locked python -m pytest -n 2 tests/test_hosted_hold.py tests/test_claude_adapter.py tests/test_claude_headless.py tests/test_hosted.py`
owed: packages/comms browser tests in Firefox and WebKit, from the repository's root: `uv run --locked python -m pytest -n 2 -m browser --browser firefox --browser webkit packages/comms/tests` (no page changed in this build)
owed: the scoped check at the tip: `moxi rounds check moxi/mail-waits-while-model-fails B1 --wait`

Both slices are in: S1 in 6a37277bc, S2 in c422d596e, on claude/cloud-build-mhl-b1.
No page changed, so no render test was added and no render set is owed. The lead
queues the finish; nothing here ran `moxi rounds finish`.
