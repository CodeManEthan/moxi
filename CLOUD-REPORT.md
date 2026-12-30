# B2 build: a reply that carries words reaches the provider whoever sent it

Stage B2 of reply-marks-need-words, built in a cloud session on branch
`claude/cloud-build-rmw-b2` from b297ffe2cc9d52bcaa0c392c40161df6f6942b09. One slice, one
package: comms.

## S1: the hand-over widens

Commits: d3919cffa (the slice), 76c2e3a9f (a docstring rewrapped, no change in behaviour).

What it built:

- `packages/comms/src/moxi_comms/sending.py`: in `_question_checks`, a reply sets
  `plan.replied_to` when `_sender_is_person(...)` holds **or** the send carries a words
  line (`_carries_words(args)`, new: `bool(args.words)`). `person` itself is unchanged, so
  the gate below still reads the sender's own value: an agent's worded reply that wants an
  answer from a person is still refused for naming no question. Every door puts the
  operator's quotes in `args.words` (the message file's `said` at the terminal, the tools'
  and the API's `words`, the page's send box via `words.quotes`), and `_bodies` refuses any
  words it can't put on the line, so nothing is handed over that isn't posted with its
  words line. `SendPlan.replied_to`, `_question_checks`' and `_after_post`'s docstrings say
  so.
- `packages/comms/src/moxi_comms/asks.py`: the contract's `replied(reply)` paragraph: handed
  over after a reply from a person or one that carries a words line, whoever sent it; an
  agent's reply with neither is not; whether the words count is the provider's to ask
  (`api.operator_words`); `by` is the sender's qualified comms name.
- `packages/comms/README.md` (the asks paragraph) and `packages/comms/CHANGELOG.md` (one
  Unreleased entry).
- `packages/comms/tests/test_asks.py`, new tests, each with the stand-in provider:
  - `test_an_agents_reply_with_words_is_handed_on_once`: `moxi comms reply --message-file`
    with `said`, by an agent: handed over once with `reply_id`, `referent_id`,
    `by: planner`, `cures: cli`; the body ends in the words line; the provider's line
    comes back at the terminal once.
  - `test_an_agents_reply_without_words_by_file_is_not_handed_on` (beside the existing
    `test_an_agents_reply_is_not_handed_on`).
  - `test_a_persons_reply_with_words_is_handed_on_once`: the operator's worded reply is
    handed over once, not twice.
  - `test_an_agents_reply_with_words_is_still_gated`: exit 3, "operator is a person",
    nothing posted, nothing handed over.
  - `test_the_tools_hand_on_an_agents_reply_with_words`: comms' tools' `reply` without
    words is not handed over; with `words`, once, `by: desk`, `cures: tool`; the
    provider's line is in the text once and in `notes`.
  - `test_a_reply_with_words_to_a_message_with_no_question_says_nothing_new`: the provider
    answers nothing; the same worded reply prints the same lines handed over or not
    (`person_answers = "off"`).
  Three of these fail with sending.py at the base (checked by restoring it), as they
  should; the others pin what holds both before and after.

Tests and checks, all on this cloud machine (Linux, 4 cores, Python 3.12), -n 2:

- comms whole suite at 76c2e3a9f's tree (before the rewrap commit, which touches only a
  docstring; the touched files were run again after it): **8918 passed, 76 skipped**,
  777 s. After the rewrap: `test_asks.py` + `test_send_check.py` 292 passed, 2 skipped.
- comms browser tests in Chromium (`-m browser`): **135 passed**, 467 s.
- The new tests five times under -n 2: 9 passed each time (2.9 s to 11.9 s).
- A first baseline whole-suite run at the base gave 77 failed (76 in
  `test_send_check.py`, 1 in `test_operator_stamp.py`): I edited sending.py while it ran,
  and `test_send_check.py` locates refusal sites by reading the source at test time. Both
  files pass at the tip; the failures were of the edit under the run, not of the base.
- `moxi-dev check --only names`: pass. `ruff check` on the touched Python: pass.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads, starts pass).
- `moxi-dev check --only lint`: comms passes (import rules and deptry). The run exits 1 on
  moxi-dev only: `packages/moxi-dev/tests/test_kit.py:960` imports `_wmi`, which deptry
  can't find on Linux. Untouched by this build, so red at the base the same way; on
  Windows the module exists.

For whoever comes next: rounds' `pyproject.toml` comment above its `moxi.comms.asks`
entry point still says comms hands it "a person's reply"; rounds is not this stage's, so
it was left.

## Decisions the design left open

1. **"Carries a words line" is read as `args.words` being non-empty**, not by parsing the
   composed body. Weight: minor. Every door's words arrive there, and a words line typed
   into the text is refused before the post, so the two agree. Forecloses nothing.
2. **The cross-package test is left out.** The lead's call 5 asks for one "if a place for
   such tests exists": none does. comms' tests stand in the provider, and rounds' tests
   stand in comms (`conftest.operator_words`, `real_heard`); no test runs both for real,
   and making such a place would touch rounds, which is not this stage's. Weight: minor;
   B1's own tests cover that a name in `words.from` marks and one outside leaves it open.
   Forecloses nothing.
3. **No switch.** The change is on by default with the provider and follows
   `[asks] person_answers` as the hand-over always did. No deploy step beyond installing.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the moxi checkout; 749M, 36080 files
  (`.git` left out of the count). It was cloned before my first command, so its clone time
  isn't known to me. Files read: `cloud-prompt-b2.md`, `brief-b2-build-1.md`,
  `slices-b2.txt`, `base-b2-1.md`, `note-b2.md`, `design.md`, `lead-notes.md`, and lines
  of `b1-build.md`. Files named and not there: none that I needed (the design's ruling
  sources and comms message ids are records, not files; no picture was named).
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
    no switch was needed;
  - the test machines mini-2 and mac-1, and `moxi remote run`;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: committed in the
    repo's style with no trailers and a last line `[skip ci]`;
  - skills (commit, module-shaping): CONTRIBUTING.md read instead; the one new name is a
    private helper in the package that uses it, a bool-returning function, no public
    surface added.
- Installs and workarounds: `/etc/uv/uv.toml` native-tls, a `checker` user, uv and the CA
  bundle copied, tini from apt (about 1 min together); Chromium 1243 symlinked as the 1248
  Playwright asks for (1 min); the 30-minute rule met with a notes commit (914a88cba).
- Times (UTC, 2026-12-30): first command 02:33:55; last push at the report commit, about
  03:25. Test and check runs took about 45 min of the wall time (the two whole-suite runs
  13 min each, browser 8 min, lint, static and names about 8 min, targeted runs the rest).
- Tokens, taken 03:23:51 UTC from this session's transcript (59 requests):
  input 110, cache read 6,536,748, cache creation 115,587, output 20,330.

## Hand-in

state: done
left: none
owed: Windows run of the changed test file on mini-2: `uv run --locked python -m pytest packages/comms/tests/test_asks.py -n 2` (timeout-bounded), changed test file packages/comms/tests/test_asks.py
owed: macOS run of the same on mac-1: `uv run --locked python -m pytest packages/comms/tests/test_asks.py -n 2`
owed: comms browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/comms -m browser -n 2 --browser firefox` and the same with `--browser webkit` (no page changed; Chromium 135 passed here)
owed: the live check after the install: a reply of personal-assistant's with the operator's words to a message that put a question marks it (`words.from` holds the name, per the lead's call 1)
owed: `moxi rounds check moxi/reply-marks-need-words B2 --wait` by the lead or the queue; no render set (no page changed)

S1 is built in d3919cffa and 76c2e3a9f; nothing is left uncommitted. The builder does not
run finish: the lead queues it.
