# b1-build: gateway-unread-devices, B1 (built in a cloud session)

Branch `claude/cloud-build-gud-b1`, from f621d796121235551e8f5f9aa79fc283b11cc64b. One slice, one
package: packages/ui.

## S1: an unread devices file is told apart from a missing one

Commit: 0e48f4501 (`ui: a devices file that can't be read no longer signs every phone out`).

### What changed

- `gateway/devices.py`: `Devices.read` tells the three cases apart. A missing file answers
  `([], [])` as before. A file that is there and can't be read, by a refused read or by
  content that isn't a devices file, raises the new `Unread` (message names the file and
  why; the cause is the error met). The read goes through `moxi.files.windows_retry`, so on
  Windows a refused read is tried again for up to a second. `all`, `get`, `by_credential`
  and `mark_stale` raise it too. A change (`add`, `revoke`, `used`, `mark_stale`) raises
  `Unread`, writing nothing, for broken content (it raised `ValueError`), and the whole
  locked update is tried again on Windows for a refused read, as the read is.
- `gateway/access.py`: new constant `UNREAD_KEEP_S = 10.0`. The tick, on `Unread`, keeps
  every session; it notes the first failed look of the spell, looks again each 2 s tick,
  and once `UNREAD_KEEP_S` have passed ends every session (none noted as removed) and logs
  one warning for the spell (`every phone's session ends: <file> can't be read (<why>) for
  10 s`). A good read ends the spell. The stale-marking step stays quiet on `Unread` (the
  read after it meets it). A pairing's begin (before the code is spent) and finish (before
  the pairing state is taken) and a sign-in's finish (before the challenge is spent)
  answer `503 {"reason": "unread"}` on an unread file, so the phone can try again with the
  same code, state or assertion. `Access.revoke` ends the device's sessions at once, noted
  as removed, even when the file can't be read; it then raises, and the file keeps the
  device. All runs off the event loop, as before (the tick in its thread, the routes in
  `asyncio.to_thread`).
- Every caller of `read`, `all`, `get`, `by_credential`:
  - the tick and the sign-in/pairing routes: above;
  - the desk's list of phones (`desk.devices`) and revoke (`desk.revoke`): refused with
    `the list of paired phones can't be read right now; try again in a moment (<why>)`;
    no empty list;
  - the CLI `moxi ui gateway devices` and `revoke`: refused (exit as any `Refused`) with
    the file, why, and `try again in a moment` (revoke adds `nothing was revoked`);
  - `GET /gw/phone` (`router._phone`): 503 with no body instead of the 403 of a gone
    device;
  - the doctor (`read_facts`): `devices_problem`; the gateway row warns `The phone gateway
    can't read its list of paired devices` and says `the devices unknown` in place of a
    count;
  - the tunnel's change listener (`tunnel.on_change`, `stale_unless`): leaves the file as
    it is and logs a warning; the shell's tick marks the devices once it can read.
  - push: the push stream holds no device list and keeps no subscriptions file; it reads
    only sessions, which the tick keeps or ends as above. Nothing to change.
- The pages (`web/src/gate-model.ts`, `pair.ts`, `signin.ts`, built `pair.js`,
  `signin.js`, `sw.js`, `build-stamp.txt`): a 503 whose `reason` is `"unread"` says
  `Moxi on <computer> can't read its list of phones right now.` (heavy) over `Try again in
  a moment.`; the button stays. Any other 503 keeps its words. (`sw.js` changed only by
  the minifier's names, from the shared gate-model.)
- README (the gateway section: the unread file, and `/gw/phone`'s 503) and CHANGELOG (one
  entry at the top of Unreleased).

### Tests, red at the base and green after

Red run at the base: the base's code with only the two new names added as shims
(`UNREAD_KEEP_S = 10.0` in access.py, an empty `class Unread(Exception)` in devices.py), so
the test modules import. Machine: this cloud sandbox (Linux, 4 cores). Each refused read is
played by a `PermissionError` from `Path.read_bytes` on every system (fixture `refuse`).

| test | base | after |
|---|---|---|
| test_gateway_access.py::test_a_device_file_read_refused_once_keeps_the_sessions | red | green |
| test_gateway_access.py::test_a_read_refused_through_several_looks_keeps_the_sessions_and_a_revoke_ends_its_own | red | green |
| test_gateway_access.py::test_a_broken_device_file_keeps_the_sessions_until_the_bound_and_says_so_once | red | green |
| test_gateway_access.py::test_no_pairing_or_sign_in_is_accepted_on_an_unread_device_file[refused] | red | green |
| test_gateway_access.py::test_no_pairing_or_sign_in_is_accepted_on_an_unread_device_file[broken] | red | green |
| test_gateway_access.py::test_a_missing_file_gives_no_devices_and_one_that_cant_be_read_raises (was ..._missing_or_cant_be_read_gives_no_devices_and_no_list) | red | green |
| test_gateway_access.py::test_a_device_file_that_cant_be_read_is_never_written_over | red | green |
| test_gateway_access.py::test_begin_says_nothing_when_the_device_file_cant_be_read (moved past the bound) | green | green |
| test_gateway_cli.py::test_devices_and_revoke_refuse_while_the_device_file_cant_be_read | red | green |
| test_gateway_cli.py::test_a_new_address_leaves_a_device_file_that_cant_be_read_as_it_is | red | green |
| test_gateway_cli.py::test_a_device_file_that_cant_be_read_is_a_warning_and_counts_no_devices | red | green |
| test_gateway_cli.py::test_the_facts_hold_the_device_files_problem | red | green |
| test_gateway_redact.py::test_a_phone_is_told_its_name_cant_be_read_while_the_device_file_cant_be | red | green |
| test_gateway_phone.py::test_the_desktop_is_told_the_device_file_cant_be_read_and_its_revoke_still_ends | red | green |
| test_browser_gate_unread.py (new, 4: pairing and sign-in, 390 and 1280) | not run at base | green |
| web/test/passkey.test.mjs: no answer, a 503 and any other status... (extended) | not run at base | green |

On Windows `windows_retry` would clear the played refusals inside one look; the tests
assert only what holds either way (the sessions kept), so they pass there too.

### Older assertions that changed

- `test_begin_says_nothing_when_the_device_file_cant_be_read`: old: one `tick()`, then the
  read is 403 and `ended` is None. New: `tick()`, the clock moves `UNREAD_KEEP_S`, `tick()`,
  then the same two assertions. The session still there before the bound is shown by
  `test_a_broken_device_file_keeps_the_sessions_until_the_bound_and_says_so_once`.
- `test_a_file_that_is_missing_or_cant_be_read_gives_no_devices_and_no_list` became
  `test_a_missing_file_gives_no_devices_and_one_that_cant_be_read_raises`. Old: `"not json"`
  gives `devices.read() == ([], []) and devices.all() == []`. New: four broken contents
  each make `read`, `all`, `get` and `by_credential` raise `Unread`; a refused read raises
  `Unread` with the `PermissionError` as cause and the next read gives the device.
- `test_a_device_file_that_cant_be_read_is_never_written_over`: old `pytest.raises(ValueError)`
  and `Devices(path).all() == []`; new `pytest.raises(Unread)` for both.
- `test_every_other_refused_sign_in_has_no_body`, its last step: old "A file that can't be
  read says nothing either": `unreadable.status == 403 and unreadable.body == b""`. New "A
  file that can't be read is no refusal: the sign-in can be tried again":
  `unreadable.status == 503 and unreadable.json() == {"reason": "unread"}`; the audit's last
  code is still `credential` (the earlier refusal: the 503 writes no row).
- web/test/passkey.test.mjs: only added lines.

### Runs (all on this cloud sandbox, Linux, Chromium only)

- Baseline, at the base, ui without browser tests, -n 2: 2323 passed, 16 skipped (259 s).
- After, ui without browser tests, -n 2: 2335 passed, 15 skipped (241 s).
- After, ui browser tests (-m browser, Chromium, -n 2), part A (gate_pages, gate_unread,
  gateway, phone_band, push): 161 passed, 2 skipped (193 s). Part B (the other 25 browser
  files): 513 passed, 7 skipped (997 s).
- The new browser file five times under -n 2 (it waits on a shell process and a socket):
  4 passed each time, five runs (7.5 to 8.7 s).
- Node: `npm run check` (types and built files match, 14 packages); `npm test` in
  packages/ui/web: 641 passed.
- `moxi-dev check --only names packages/ui`: clean. ruff on the touched files: clean.
  `moxi-dev check --static` and `--only lint`: `--static`: exit 0 (names, ruff, pronouns, machine, times, reads, starts pass); `moxi-dev stamp`: pass; `--only lint`: sync pass, lint pass, exit 0.

### Looked at

The two new sentences were looked at in Chromium at 390 and 1280 px (screenshots taken in
a throwaway copy of the browser test, not kept): the heavy line wraps to two lines at 390
and at 1280 inside the 400 px column, the plain line under it, the button above enabled,
nothing clipped (`check_clipped` passes at both widths). On the pairing page the lines sit
between `Continue` and the dim lines; on the sign-in page between the button and the dim
lines.

### The same pattern elsewhere in the gateway's folder (named, not built)

- Pairing tickets (`session.py`, `Tickets`, `_ticket_record`): a ticket file whose read is
  refused reads as "no ticket": `is_live` says not live (the page shows the expired
  screen), `redeem_with_person` refuses, and `sweep` deletes the file as unreadable, so a
  live code is lost. A ticket is written once, so a refused read needs a scanner or its
  own write's moment.
- The shell's session store (`session.py`, `_load` via `_read_store`): an unreadable
  `sessions.json` at the shell's start is written over empty, so every desk session ends.
- The audit log's reader (`gateway/audit.py`, `read_rows`): a day file it can't open is
  skipped, so the desk's log and each phone's last sign-in miss that day without a word.
- `gateway/mount.py`, `read_acts`: a refused read reads as "missing"; only the doctor
  reads it.
- The kept address (`tunnel.py`, `read_retired`) raises for an unreadable file: not the
  pattern. There is no push subscriptions file.
- In the core, `moxi.files.update` reads without `windows_retry`; the devices file now
  wraps its whole update, other users of `update` don't.

### What the next slice must know

There is no next slice. The tests-red-by-chance branch changes
tests/test_browser_gate_pages.py; this build leaves that file alone and puts its browser
test in tests/test_browser_gate_unread.py.

## Decisions the scope did not make

- **`Devices.read` keeps its shape and raises `Unread` for an unread file** (weight:
  medium). A caller can't forget the unread case by accident: it can't get an empty list
  for one, and an uncaught `Unread` is a loud error, not a silent sign-out. `Unread` is
  its own class, not an `OSError` or `ValueError`, so the older broad `except (OSError,
  ValueError)` don't swallow it unseen. Forecloses nothing; a three-way result type could
  replace it later.
- **The tick keeps ending sessions on every look past the bound**, not only once (light):
  a session can't be made on an unread file anyway.
- **A revoke at the desk on an unread file ends the sessions and still answers refused**
  (medium): the sessions end at once, noted as removed (the phone reads "removed"), but the
  file can't be written, so it keeps the device and the desk is told the list can't be
  read. When the file reads again the device is listed and its passkey can sign in; the
  desk revokes again. Forecloses nothing.
- **A pairing's begin refuses too**, before the code is spent, and finish refuses before
  the pairing state is taken (light): the scope says no pairing is accepted; refusing
  early keeps the code good for a retry. A sign-in's begin stays as it is (it reads no
  file and stores nothing); its finish refuses before the challenge is spent.
- **The phone's words are new** (medium): the only 503 words there ("has no address for
  phones right now") would be untrue, and a bare "The computer answered 503." says
  nothing, so the smallest plain sentence was added, chosen by the answer's `reason`, as
  the gate pages choose all their words.
- **The `/gw/phone` answer is a 503**, not the 403 of a gone device (light): the page shows
  no name and does not take it for a sign-out.
- **A change on Windows is tried again as a whole** (`windows_retry` around the locked
  `files.update` in `Devices._change`) (light): the scope asked for the read; the update
  reads the same file and met the same refusal.
- **The doctor warns** (light) and the CLI refuses: neither shows "0 devices".
- No setting was added: `UNREAD_KEEP_S` is a constant. No switch, no deploy step.

## Runs owed elsewhere

- The probe on Windows, three times, in a job folder on the Windows machine, from the
  repository at this branch's tip: `uv run --locked --all-packages --all-extras python probe.py`,
  with probe.py:

```python
import tempfile, threading
from moxi_ui.gateway.devices import Devices, Unread

devices = Devices.of(tempfile.mkdtemp())
made = devices.add(name="a", credential=None, public_key=None, sign_count=0,
                   host="h", provider="p", change="c")
stop = threading.Event()
def write():
    while not stop.is_set():
        devices.used(made.id)
writer = threading.Thread(target=write)
writer.start()
empty = unread = 0
try:
    for _ in range(20000):
        try:
            if not devices.read()[0]:
                empty += 1
        except Unread:
            unread += 1
finally:
    stop.set()
    writer.join()
print("reads that found no device:", empty, "of 20000; reads that raised Unread:", unread)
```

  Done when both counts are 0, three times. (`empty` must be 0 by construction now; a
  non-zero `unread` would mean a refusal outlasted `windows_retry`'s second, which the
  tick would ride out but the probe reports.)
- ui's tests on Windows and macOS:
  `uv run --locked python -m pytest packages/ui -n 2` on each.
- ui's browser tests in Firefox and WebKit:
  `uv run --locked python -m pytest packages/ui -m browser -n 2 --browser firefox` and
  `... --browser webkit` (the new browser file skips outside Chromium: passkeys run only
  against Chromium's virtual authenticator).
- The render step at the tip (`moxi rounds render`), and the look at its pictures of the
  pairing and sign-in pages.
- The scoped check: `moxi rounds check moxi/gateway-unread-devices B1 --wait`.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the moxi checkout; 822M, 39196 files. Its
  clone was made before the session started; its time can't be told from here. Read:
  notes/designs/gateway-unread-devices/cloud-prompt-b1.md, brief-b1-build-1.md,
  base-b1-1.md, note-b1.md, scope.md, reading.md, lead-notes.md, slices-b1.txt,
  round-note.md, and the head of queue-gud-b1-vb1.md (the checker's brief, glanced at
  only). Files sent to that weren't there: none (there is no design.md, as the prompt
  says; scope.md is the whole scope; no picture was named).
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): none run; no
    switch to record;
  - the test machines (Windows over ssh, macOS): runs owed above;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: commits carry no
    trailers and end in `[skip ci]`;
  - the skills (commit, module-shaping): CONTRIBUTING.md read instead; decided by it: the
    CHANGELOG entry at the top of Unreleased, no version change, units in the new
    constant's name (`UNREAD_KEEP_S`), `exc` names, the new `__all__` entries in sorted
    place, no new public module;
  - a render set and Firefox/WebKit runs.
- Installed or worked around, with time: uv's native-tls in /etc/uv/uv.toml, the user
  `checker`, uv and the CA bundle copied, the safe.directory (about 1 min together); tini
  from apt (under 1 min); Chromium 1243 linked as the 1248 Playwright 1.64.1 asks for,
  under /home/checker/.cache/ms-playwright (1 min); `npm ci` at the root for the web build
  (seconds). The test fence refuses a screenshot outside the test's tmp: the look at the
  pages was taken through `tmp_path` in a throwaway copy of the test (3 min).
- Times (UTC): first command 09:17:46; first push (notes) 09:20; slice pushed 10:08;
  last push: the report commit right after this was written, about 10:10. Of the wall time
  (about 52 min), test and check runs took about 40 min, most of it in the background
  while code and the report were written: baseline 4.3 min, after-run 4 min, browser
  parts 3.2 + 16.6 min, repeats 1 min, static 4.4 min, lint about 2 min, smaller runs a
  few minutes.
- Token count, taken 10:08:17 UTC from /root/.claude/projects/-home-user/<session>.jsonl,
  each assistant message counted once by its id: input_tokens 199,
  cache_read_input_tokens 17494822, cache_creation_input_tokens 212194, output_tokens
  66665, requests 105.
- Logs of this session's runs (under /home/checker in the container) are lost with it;
  their counts are above.

## Hand-in

state: done
left: none
owed: the Windows probe, three runs, as in "Runs owed elsewhere" (`uv run --locked --all-packages --all-extras python probe.py`)
owed: ui's tests on Windows: `uv run --locked python -m pytest packages/ui -n 2`
owed: ui's tests on macOS: `uv run --locked python -m pytest packages/ui -n 2`
owed: ui's browser tests in Firefox: `uv run --locked python -m pytest packages/ui -m browser -n 2 --browser firefox`
owed: ui's browser tests in WebKit: `uv run --locked python -m pytest packages/ui -m browser -n 2 --browser webkit`
owed: the render step at the tip and the look at its pictures: `moxi rounds render`
owed: the scoped check: `moxi rounds check moxi/gateway-unread-devices B1 --wait`

S1 is built and pushed in one commit on claude/cloud-build-gud-b1 (the slice's commit is
named in its section above), with its tests red at the base and green after on Linux,
the whole ui suite and its Chromium browser tests green, and the static, stamp and lint
checks passing. The builder's commission names a finish by the builder: it is handed in
instead, and the lead queues the finish. No switch, no deploy step.
