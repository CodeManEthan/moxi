## Fix pass (tos-b3-f1)

Written in a cloud session. Branch `claude/cloud-build-tos-b3-f1`, from the first builder's `f58216a3e` (the
lead's `948c279846`). **No merge**: main was neither fetched nor merged, as the prompt says. Fix commit
`6b4c7d9fa` ("tunnel: an own server's checks and yes hold for what was asked"), with every change inside
packages/tunnel. This report is the last commit, on top of it. Citations moved rows: none.

Each finding, what changed, and its tests (all new). Every test named here is **red at `f58216a3e`'s
source** (the src tree put back by `git stash`, the new tests run against it: 24 failed). The exceptions
are the three guard tests marked *guard*: they pass there as well and are kept so that the fix doesn't
overreach.

- **L1 (blocker).** `acts.add` resolves the name first and asks whether the RESOLVED target is an own server
  once, before any provider is chosen (`_own_options`). Cloudflare is refused whether `--provider` names it
  or the entry's provider is it, and `--loopback-port` is required. `remove` and `--forget` already read the
  resolved key. Tests (test_own.py): `test_the_bare_name_of_an_own_server_is_refused_cloudflare` (bare name,
  Cloudflare set up, `--provider cloudflare --hostname`), `test_an_own_server_whose_entry_is_cloudflares_is_refused_by_its_bare_name`
  (no option, with Cloudflare as the entry's provider; bare and full name), `test_the_bare_name_of_an_own_server_needs_its_loopback_port`.
  Each is refused with nothing asked.
- **L2 (major).** `_Plan.bind` is now set by every plan that acts on an own server's entry (`_binds`, the
  entry's `service_created`). The callers of the asker: cli `add`, `remove` and `repair`, through
  `acts._run`. Their plans: the Tailscale add and a new port (already bound), the remove plans (undo, forget,
  Cloudflare remove and Tailscale remove, all bound now), and repair (bound now), which binds every entry it
  acts on, including an entry that a pending copy names. A Cloudflare add or a switch can't reach an own
  server after L1. `_run` compares (signature, bind) under the locks, so a changed binding asks again.
  Tests (test_own_removal.py): `test_a_yes_for_repair_never_serves_a_later_service_of_the_name` and
  `test_a_yes_for_forget_never_serves_a_later_service_of_the_name` (the service added again under its name,
  with its entry, between the request and the yes: exit 3, "has changed since the person said yes"), plus
  `test_the_same_service_keeps_its_yes_for_repair` (*guard*).
- **L3 (major).** `_Plan.checked` is set on an own add and on a new port. When such a plan changes under
  the locks, `_run` raises `Busy` ("run it again", exit 75) and asks no second question. Test:
  `test_an_add_whose_port_changes_under_the_locks_refuses_and_asks_nothing_more` (a foreign config takes the
  chosen outside port while the person reads: one question, one probe, nothing recorded).
- **L4 (major).** `probe.elsewhere` passes only when check 5 was completed. It raises `probe.Incomplete`
  (a `Refused` with `INCOMPLETE_FIX`) in three cases: `addresses()` raises (it no longer maps `OSError` to
  []), a link-local address has no usable scope, or an address wasn't tried within `ELSEWHERE_S`.
  `sockaddr()` builds the socket address itself: a zone by index, or by name through `socket.if_nametoindex`.
  On Windows, `addresses()` looks up each adapter's IPv6 index by its friendly name (psutil's name) with
  `GetAdaptersAddresses` (`_windows_indexes`, ctypes). The pool has one worker per address, with no cap.
  Skipped addresses are compared as parsed IPs. `_takes` is three-way (`TOOK`, `TRIED` for refused or
  unreachable, None for not tried). Tests (test_own.py): `test_addresses_that_cant_be_listed_refuse_with_the_next_step`,
  `test_a_link_local_address_whose_interface_cant_be_found_refuses[fe80::1, fe80::1%no-such-interface]`,
  `test_on_windows_a_link_local_address_takes_its_interfaces_index` (platform and index lookup stood in for),
  `test_every_address_is_tried_at_once_however_many` (40 addresses, the last one answers, the first 39 held),
  `test_a_refused_or_unreachable_address_counts_as_tried`, `test_tailscales_addresses_are_left_out_as_ips_not_as_text`.
- **L5 (major).** Repair's clash map (`acts._clashes`, used by `_states`, `_do_repair`, repair's Cloudflare
  part and the doctor) holds both ports of an entry that an add is moving. The plan leaves such an entry
  "left as it is", with both ports, when a port of it is also another target's. The do step does the same
  (`_keep_both`, which no longer `keep`s the old port and clears `next_target`). Each acted entry's
  destination is in the plan's data and signature. In the do step, an entry whose destination is no longer
  the approved one ends `failed` (exit 1) and is kept as it is. The plan now places with the same `keep` the
  do step uses. Tests (test_own_new_port.py): `test_repair_keeps_both_ports_when_another_setting_moves_onto_the_new_one`,
  `test_repair_puts_no_other_target_on_the_old_port_of_a_move`, `test_repair_keeps_an_entry_whose_destination_moved_after_the_yes`.
- **L6 (major).** `_do_new_port` tracks `applied` apart from the read after it. `_fail_new_port` goes back
  whole only when the apply itself failed (not on a time-out) and the old config is live. An apply that
  reported success keeps both ports. Test: `test_an_apply_that_said_yes_and_a_read_that_doesnt_show_it_keeps_both`.
- **L7 (major).** `probe.ask_page` is a plain socket exchange, and the whole answer has one bound on
  `time.monotonic()`. The status line and the headers decide. The body is read only when `sample(status)`
  says so (the second request's refusals), at most `BODY_BYTES` (now 8 KiB), inside the same bound, and
  dechunked. An answer whose first line isn't HTTP returns at once. Tests (test_own.py, a local server that
  sends one byte at a time, with the bound the test gives): `test_an_answer_that_comes_a_byte_at_a_time_has_its_wait_in_all`,
  `test_the_status_decides_and_a_body_that_never_ends_isnt_read`, `test_a_refusals_words_are_read_inside_the_same_wait`.
- **L8 (minor).** `removal.on_remove` turns an `OSError` from reading or writing the record into `Kept`.
  The reason names the record's path, and the fix says to make it readable and writable (or free space on
  its disk), then run `moxi services remove NAME` again. Test:
  `test_the_listener_names_the_record_when_it_cant_be_read_or_written[read, commit]`.
- **L9 (minor).** The undo plan of an own server's entry with an unsettled replace is `free` unless
  `--forget` is given. The pending-copy handling is unchanged. Tests:
  `test_an_agent_undoes_its_own_replace_that_has_not_settled_without_asking`, and
  `test_an_agents_forget_of_a_replace_that_has_not_settled_still_asks` (*guard*).
- **L10 (minor).** `test_the_tries_elsewhere_take_a_second_at_most` is rewritten. Its stand-in (`Slow`) waits
  on an event that the test sets at its end, joins every thread it ran on and asserts that none is left. It
  accepts 1.0 s to 1.25 s, and it now expects the `Incomplete` refusal. The L4 test with 40 addresses uses
  the same stand-in.

The README is unchanged. The CHANGELOG's unreleased entry says the same in short.

Decisions (none closes anything off, as far as I can tell; the lead should weigh the first two):
1. L4 on Windows: the index comes from `GetAdaptersAddresses` through ctypes. This can't be run here. If it
   fails on a real Windows machine, every own-server add there with a link-local IPv6 address refuses
   ("interface can't be found"). That would be a lost capability, so it is owed below before landing.
2. L5: the do-time destination check covers every Tailscale entry that repair acts on, package targets
   included. A package setting that moves between the locked plan and the act now ends repair with exit 1
   and the entry kept, where before it applied the new value without a yes. The plan also places a clashing
   `half`/`missing` entry with the record's upstream, as the do step always did.
3. L3: the refusal is `Busy` (exit 75, "run it again"), the same class the runner already uses for a plan
   that changed twice, so that an agent retries.
4. L1: a bare name that resolves to an own server without `--loopback-port` is a usage error (exit 2), as
   for `services/NAME`. `--loopback-port` given for a package's target is still a usage error.
5. L8: an `OSError` from the lock files would also read as the record's I/O error.
6. Without the commit skill (absent here), the commit follows CONTRIBUTING and the log's style: subject
   `tunnel: ...`, a plain body, last line `[skip ci]`, no trailers.

Runs (all Linux, this cloud sandbox, 4 cores, as `checker`, one pytest at a time, `-n 2`, fresh
`PYTEST_DEBUG_TEMPROOT` each run):
- The whole tunnel suite at the fix: **563 passed, 1 skipped** in 159 s (test_contract.py included).
  `-m "slow or build or browser"`: **3 passed**. Tunnel has no browser tests, so no Chromium run was needed.
- The new tests against the base source: 24 failed, 3 passed (the guard tests, and the existing listener
  bare-name test matched by `-k`).
- The timed tests, five times under `-n 2` (`-k "tries_elsewhere or every_address or byte_at_a_time or
  status_decides or refusals_words or changes_under_the_locks or never_answers or refused_or_unreachable"`):
  8 passed, 5 of 5.
- `ruff check packages/tunnel/src packages/tunnel/tests`: pass. `moxi-dev check --only names packages/tunnel`:
  pass. `moxi-dev check --only lint`: pass, exit 0.
- `moxi-dev check --static`: exit 1 on `tags` alone, for this report file (CLOUD-REPORT.md: tag 'L1',
  'L10', from the notes commit). refs, names, ruff, release, pronouns, machine, times, reads and starts pass.
  No code file carries a tag. The report belongs in the round's folder, where the lead moves it.
- No baseline run of the whole suite at the base: the first background try printed nothing (the first
  `uv run` as checker was building the environment; I didn't establish why no output came), and the suite
  was green at the fix, so it was not run again.

## The cloud session

- Notes copy: `/home/user/moxi-notes`, 847 MB, 40,229 files. I can't tell how long its clone took. Files of
  it I read: `notes/designs/tunnel-own-servers/cloud-prompt-tos-b3-f1-fix.md`, `cloud-brief-tos-b3-f1-fix.md`
  and `verify-b3-tos-b3-vb1.md`, each whole, plus the round folder's listing. The first builder's report I
  read as this repo's CLOUD-REPORT.md at `f58216a3e` (its S1 part), not as `b3-build.md` in the notes. I
  didn't read design.md: the findings and the lead's note gave each rule.
- Files named but not in the copy (none was needed to go on): the helper scripts under /home/jpluto/tmp
  (vm-suite.sh, vm-static.sh, mini2-turn.sh), the gate file `rl-checks/gate/no-lane-here`, and the comms
  messages the brief cites. All are named in the brief.
- Not done here that a builder on the lead's computer does: the moxi rounds commands (claim, next, check,
  merge-target, finish, switch); runs on mini-2, mac-1, mini-1 and mac1-vm (vm-suite and vm-static); the
  commit skill and `moxi repo rules` (no Commit-Check line); the module-shaping skill (CONTRIBUTING read in
  its place); Windows and macOS runs.
- Installed or worked around: `/etc/uv/uv.toml` native-tls, the `checker` user, uv and the CA bundle copied,
  tini from apt, and Playwright's Chromium symlinked under /home/checker/.cache/ms-playwright (unused, since
  tunnel has no browser tests). About 1 minute in all. Giving the checkout back to `checker` before each run
  cost nothing.
- Times (UTC, 2027-01-01): first command 05:32:28. Notes push at about 05:37, fix push at 05:58, report push
  at about 06:01. Test and check runs took about 12 of the roughly 29 minutes: the test runs about 8, the
  static check and lint about 4.
- Tokens, at 05:58 UTC, from `/root/.claude/projects/-home-user/8e1e29c6-1c1a-5d0c-ac8b-987dc73bcb54.jsonl`, each
  message id counted once: input 147, cache read 11,652,240, cache creation 186,860, output 60,149;
  78 requests.

## Hand-in

state: done
left: none
owed:
- Windows (mini-2), with the Windows index lookup as the point: `mini2-turn.sh moxi remote run mini-2 -- uv run --locked python -m pytest packages/tunnel/tests/test_own.py packages/tunnel/tests/test_own_new_port.py packages/tunnel/tests/test_own_removal.py -n 2`
- Windows (mini-2), the real lookup: in an isolated home, `uv run --locked python -c "from moxi_tunnel import probe; print(probe.addresses(), probe.elsewhere(9))"` must list each link-local address with `%<index>` and raise no `Incomplete` for a missing interface
- macOS (mac-1): `moxi remote run mac-1 -- uv run --locked python -m pytest packages/tunnel/tests/test_own.py packages/tunnel/tests/test_own_new_port.py packages/tunnel/tests/test_own_removal.py -n 2`
- The package suite and the static check on mac1-vm: `vm-suite.sh tunnel` and `vm-static.sh` (the tag check will name this report until it moves to the round's folder)
- The three-system live round of the done-when line, as before

This pass adds no switch. Firefox and WebKit owe nothing, since tunnel has no browser tests. No process of
this session is still running.
