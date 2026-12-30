# Fix pass (opq-b7-f2)

Builder opq-b7-f2-fix, in a cloud session. Base 4057cc7c66 (the first cloud builder's
tip, the same files as dddc33180f). Scope: one test,
`packages/comms/tests/test_question_delivery.py::test_a_generation_taken_by_another_or_removed_before_its_lock_takes_a_new_name`.
No shipped code changed. Nothing outside the scope was changed or found.

## The reading

The brief's cause holds. `files.lock` (through `_acquire`) opens the lock file with a
plain `os.open(path, O_RDWR | O_CREAT | _BINARY)` and keeps that descriptor open for
the whole hold; on Windows CPython opens it without delete sharing, so the file can't
be removed while it is held. `_remove_idle` in chat_activity.py says the same thing
itself, and so tries the removal under the hold, then once more after letting it go.
The test's stand-in for `files.lock` unlinked "bbbb" inside the real lock's hold, so
on Windows that `unlink` raises `PermissionError` out of the stand-in and the test
fails: the state it made can't come about on Windows in that way.

`_take_generation` itself is sound on Windows: it takes the lock with `timeout_s=0`,
then checks `path.exists()`; a generation file another write removed can only have
gone while no one held it, that is between its making and the lock, which is exactly
what `path.exists()` catches. No fault in chat_activity.py on Windows was found.

## What changed

The test is parametrized over `removed`:

- `held`: as before, the "bbbb" file is removed while the lock just taken holds it.
  Skipped on Windows, with the reason in the skip (Windows refuses to remove a file
  held open; the `let go` case runs in its place).
- `let go`: the stand-in takes the real lock on "bbbb", lets it go, removes the file
  and yields, so `_take_generation` finds the file gone with no open file removed.
  Runs on all three systems.

Both cases keep the "aaaa" half (a name another process holds, given up), so it is
proven on all three systems; both assert `generation() == "cccc"`, that "cccc" is
alive and "bbbb" is not, and now also that the "bbbb" file is gone. No assertion is
lost on Linux or macOS.

Commit c65c7e057 `comms: the removed-generation test runs on Windows with the lock let go`.

## Runs (all on a Linux cloud sandbox, 4 cores, Python 3.12)

- the test itself, `-v`: 2 passed (`[held]`, `[let go]`), 0.54 s.
- ruff on the file: all checks passed.
- `moxi-dev check --only names` on the file: exit 0.
- `moxi-dev check --only lint` on the file: `packages: comms | sync pass | lint pass | exit 0`.
- comms suite, `-n 2`: **8948 passed, 76 skipped**, 13:07, exit 0.
- comms browser tests in Chromium, `-m browser -n 2`: **135 passed**, 7:48, exit 0.

No red was seen, so no base comparison was needed. The whole `moxi-dev check --static`
was not run here (the brief's static helper is the lead's); it is owed below.

Without the skills the commission names, I followed CONTRIBUTING.md and git log for
the commit's form: a `comms:` subject and a plain body, ending in `[skip ci]`.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the moxi checkout; 765M, 36889 files.
  Its clone time can't be told (it was there at the first command). Read:
  `notes/designs/operator-questions/cloud-prompt-opq-b7-f2-fix.md`,
  `cloud-brief-opq-b7-f2-fix.md`, the start of `recheck-b7-opq-b7-f1.md` (findings
  L67 to L71), and the lines of `b7-build.md` about browser runs. Every file the brief
  named was in the copy; the comms messages it cites are not, and none was needed.
- Could not do here: the moxi rounds commands (claim, next, check, merge-target,
  finish, switch); runs on mini-2, mac-1, mini-1 and mac1-vm (vm-suite.sh,
  vm-static.sh, mini2-turn.sh); the repo's commit rule (`moxi repo rules`); the skills;
  Windows, macOS, Firefox and WebKit runs.
- Installed or worked around: uv native-tls in /etc/uv/uv.toml, a `checker` user, uv
  and the CA bundle copied, tini from apt (together under 1 min); Playwright's
  Chromium revision 1248 symlinked to the preinstalled 1243 under
  /home/checker/.cache/ms-playwright (under 1 min).
- Times (UTC): first command 12:14:56; first push 12:18:32; last push see the
  report commit, about 12:41. Test and check runs took about 23 of the 26 minutes.
- Tokens, taken 12:39:35 UTC from this session's transcript (26 requests):
  input 49, cache read 1,597,209, cache creation 44,487, output 9,168.

## Hand-in

owed: the test on Windows, where `[held]` skips and `[let go]` passes: `moxi remote run mini-2 uv run --locked python -m pytest "packages/comms/tests/test_question_delivery.py::test_a_generation_taken_by_another_or_removed_before_its_lock_takes_a_new_name" -v` (behind mini2-turn.sh), then the comms suite there: `uv run --locked python -m pytest packages/comms -n 2`
owed: the same test and the comms suite on macOS: `moxi remote run mac-1 uv run --locked python -m pytest packages/comms -n 2`
owed: `moxi-dev check --static` from the worktree (vm-static.sh on mac1-vm)
owed: comms' browser tests in Firefox and WebKit, as the lead's computer runs them (`moxi-dev check --package comms` with its browser matrix); no page file changed, so no render set is owed

state: done
