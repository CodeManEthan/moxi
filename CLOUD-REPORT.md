# B3 build: tunnel-own-servers (b3-build.md, written in a cloud session)

Branch `claude/cloud-build-tos-b3`, from base `cb0340c76`. Three slices, each committed and pushed with its tests
green. All runs: Linux, this cloud sandbox (4 cores), as user `checker`, `-n 2` at most, one pytest at a time.

## S1: `moxi tunnel add services/NAME --loopback-port PORT`

Commit `244f31753`.

Built:
- `own.py` (new): the target `services/<name>`; services reached only through
  `moxi.modules.load("services", interface=1)` (`services_api`), none or too old a normal case; checks 1 to 3 in order
  (`service`: a daemon, of this system, not being removed; `port_taken`: no declared target's setting names the port,
  recorded or not, and no other recorded target forwards to it; `not_ready`: Tailscale's first missing step, "the
  person's to do"); checks 4 to 6 (`probe_server`); section 2's words (`request_lines`); the line on a service that is
  off (`off_line`, beside the request, in neither its words nor its digest); `declared`: each recorded own entry is its
  own declaration (port from the record, reach own devices).
- `probe.py` (new): check 4 (`answers`), check 5 (`elsewhere`: every non-loopback address of the computer from
  `psutil.net_if_addrs`, all tried at once, 1 s at most; Tailscale's own `Self.TailscaleIPs` left out only where the
  serve config holds that port number), check 6 (`name_refused`: section 4's two `GET /` on 127.0.0.1, as
  `127.0.0.1:PORT` and as `HOST:OUTSIDE` (443 left out), no redirect followed, 30 s for the answer; refusals for no
  page in 30 s, HTTPS only (a completed handshake or a TLS alert), not a web server, and the name refused with
  `It said`, at most 300 characters, tags and control characters out, to the caller only).
- `acts.add`: `loopback_port`; `--provider cloudflare` refused for `services/...`; `--loopback-port` required there and
  refused for a module's target; the plan takes the core lock before `tunnel.lock` and reads the service again under
  it; checks 4 to 6 run once per run, in the first plan, with no lock held, before the question; the entry keeps
  `service_created`; an entry of another `created` time refuses the add; the address is printed on a line of its own.
  `_Plan.bind` (the service's `created`, into the digest) and `_Plan.aside` (caller-only lines).
- `asking.py`: `digest(words, text, bind)`; `asker` returns `_Asker` (with `bind` and `aside`); `RequestUse` binds too;
  `command(..., loopback_port=)`. `cli.py`: `--loopback-port PORT`.
- `declare.Target.port` (a target with its own port); `record.Entry.service_created`, `next_target`, `targets`,
  `with_extra` (both keys live among `extra`, which an older tunnel keeps).
- `pyproject.toml`: `psutil>=5.9` in the dependencies; the extra `services = ["moxi-services>=0.1.4,<0.2"]`;
  `module.OPTIONAL` says what it enables (the contract test asked for it). `uv.lock` updated by `uv lock`.
- Tests: `tests/test_own.py` (new), `tests/fake_services.py`, `tests/local_servers.py` (small real servers on
  127.0.0.1: any, vite-like, drop, 401, 404-then-403, TLS alert, not HTTP, silent); conftest gains autouse `services`
  (no services unless a test sets one) and `addresses` (no non-loopback address unless a test sets one).

Tests (test_own.py): test_cloudflare_is_refused_for_an_own_server,
test_the_loopback_port_is_required_for_an_own_server_and_refused_for_a_package,
test_no_services_or_one_too_old_refuses_only_an_own_add[2], test_a_service_that_cant_have_an_address_is_refused[4],
test_a_port_a_declared_target_names_is_refused_recorded_or_not, test_a_port_another_recorded_target_forwards_to_is_refused,
test_tailscale_not_ready_names_the_persons_step, test_no_tailscale_is_refused, test_nothing_answering_names_the_start,
test_a_server_on_ipv6_loopback_alone_answers_nothing, test_a_server_on_a_lan_address_too_is_refused,
test_a_server_on_every_interface_is_refused, test_a_port_number_tailscale_serves_leaves_out_only_its_own_addresses,
test_tailscales_addresses_count_where_it_doesnt_serve_the_port, test_the_computers_addresses_leave_out_loopback,
test_the_tries_elsewhere_take_a_second_at_most, test_a_server_on_127_0_0_1_alone_passes,
test_a_server_that_refuses_the_name_is_refused_with_what_it_said, test_it_said_is_at_most_300_characters,
test_a_server_that_drops_the_name_reads_as_no_answer, test_a_server_that_answers_both_alike_passes[any, 401],
test_a_404_then_a_403_is_refused, test_a_server_that_speaks_only_https_is_refused, test_a_port_that_speaks_no_http_is_refused,
test_a_server_that_never_answers_is_refused_after_its_wait, test_the_second_request_names_the_address_as_a_browser_would,
test_no_redirect_is_followed, test_the_request_holds_section_twos_words_and_the_off_line_beside_it,
test_the_digest_holds_the_services_created_time, test_turning_the_service_on_between_the_request_and_the_yes_keeps_the_yes,
test_the_checks_run_again_in_a_run_with_request, test_words_longer_than_the_launcher_takes_ask_nothing,
test_the_checks_run_once_before_the_question_with_no_lock_held, test_the_service_is_read_again_under_the_core_lock,
test_the_entry_keeps_the_services_time_and_is_its_own_declaration,
test_an_add_again_on_the_same_port_asks_nothing_and_prints_the_address, test_an_entry_of_another_created_time_refuses_an_add,
test_the_outside_port_skips_the_public_ports[443, 8443, 10000], test_the_public_ports_are_never_taken_without_port[8443, 10000],
test_the_person_asks_through_the_cli_with_the_command_words.

Runs: baseline tunnel at the base: 432 passed (116 s). test_own.py: 42 passed, 3 skipped (::1 can't be listened on in
this sandbox; 8443 and 10000 in use here). Tunnel whole after S1: 479 passed, 1 skipped (124 s). `moxi-dev check --only
names packages/tunnel`: pass; ruff: pass.

No older assertion changed. For the next slice: own entries are in `decls` through `acts._declared`; `own.orphan` is
where services is read for a recorded entry.

## S2: when the server changes

Commit `65cdb2fdb`.

Built:
- `removal.py` (new), declared as `[project.entry-points."moxi.services.removals"] tunnel = "moxi_tunnel.removal"`:
  `on_remove(service_id)` reads the record only and returns when it holds no entry; else under the core lock and
  `tunnel.lock` (20 s each) it takes the entry off as `uninstall` takes a module's (`_plan`, `_take_out`), so an entry
  left half done by an ended call is finished at the next; it raises `Kept` (`reason`, `fix`: `moxi tunnel remove
  services/NAME`, then the services remove again, and the hand command where there is one) when it can't.
- An agent's own removal: `_Plan.free`, set for `remove services/NAME` without `--forget`; `_Asker.free` asks the
  person as ever and lets any other run go ahead with the lines printed. `--forget` and a package's address still ask.
  The remove's lines leave out "Paired devices lose this address." for own servers.
- `orphan` with its reasons, in `acts._state` through `own.orphan`: services not installed, too old (the design's
  words), no such service (or its removal not finished), another `created` time; when services can't be read the row
  is `changed`, "not checked", with services' own fix, and the entry is left. `repair` leaves orphans; it takes the
  other own entries up, since they are declared through `own.declared`.
- `doctor.py`: own entries are declared in the entry rows; an own orphan's problem sentence; an own server that doesn't
  answer reads "isn't running", fix `moxi services start NAME`.
- `module.OPTIONAL` names the removal. `test_older_tunnel.py` gains an own entry shape with `service_created`.
- services: `tests/test_lifecycle.py` gains an autouse `no_listeners` (decision 1 below).

Tests (test_own_removal.py, new): test_the_listener_with_no_entry_does_nothing_and_reads_only_the_record,
test_the_listener_takes_the_address_off, test_the_listener_takes_the_bare_name_too,
test_the_listener_refuses_with_a_reason_and_a_fix_when_tailscale_cant_be_read,
test_the_listener_refuses_when_the_live_config_is_no_longer_moxis, test_the_listener_refuses_when_the_lock_stays_held,
test_a_call_ended_half_way_is_finished_at_the_next[commit-removing, after-the-removal],
test_a_removal_marked_before_the_add_leaves_nothing_to_add,
test_a_removal_marked_between_the_question_and_the_locks_refuses_the_add,
test_a_removal_after_an_add_stopped_at_each_step_takes_it_off[add-applying, add-applied],
test_a_removal_that_waits_on_the_add_finds_its_entry, test_an_agent_takes_its_own_servers_address_off_without_asking,
test_an_agents_forget_of_its_own_address_still_asks, test_a_packages_address_still_asks_an_agent,
test_the_person_is_asked_as_ever_for_an_own_server, test_an_agents_remove_that_fails_says_so,
test_an_entry_reads_orphan_for_each_reason[none, too-old, gone, again],
test_an_entry_whose_services_cant_be_read_is_left_and_says_so,
test_repair_leaves_an_orphan_and_remove_takes_it_off_without_services, test_an_add_refuses_an_orphan_until_it_is_removed,
test_the_doctor_shows_an_orphan_with_the_command, test_the_doctor_warns_when_nothing_answers_for_an_own_server,
test_repair_puts_a_lost_address_of_an_own_server_back, test_repair_finishes_a_half_add_of_an_own_server,
test_an_uninstall_of_services_past_its_teardown_takes_the_address_off, test_tunnels_teardown_takes_an_own_servers_address_off,
test_without_services_every_other_target_works, test_the_listener_is_declared_in_services_group; with S1's
test_the_service_is_read_again_under_the_core_lock for the crossing under the locks.

Runs: test_own_removal.py + test_older_tunnel.py: 34 passed, 1 failed (my assertion on the half state was wrong; fixed:
the entry is `removing` after either stop), then green in the whole run. Tunnel whole: 512 passed, 1 skipped (133 s).
services whole: 4 failed, 2325 passed, 1 skipped (test_lifecycle.py's teardown tests, red only because tunnel now
declares a listener in the environment; not red at the base); after the fixture test_lifecycle.py 13 passed. names and
ruff on tunnel and services: pass.

Older assertion changed: none in tunnel. services' four teardown tests are unchanged; the fixture gives them the
listing they assumed.

## S3: a new port; README, help, changelog

Commit `a2af6f995`.

Built:
- `acts._plan_new_port`, `_do_new_port`, `_fail_new_port`: an add with another `--loopback-port` on an own entry that
  is on and live as recorded (and no other `--port`) checks the new port (4 to 6, with the entry's outside port in the
  Host), asks in new words (`own.new_port_lines`: "Send the address of services/web to another port? A yes keeps URL
  and sends it to 127.0.0.1:NEW in place of 127.0.0.1:OLD.", then section 2's lines), commits `applying` with
  `next_target`, applies over Moxi's own only, reads back, commits `on` with the new port alone. Steps
  `new-port-applying`, `new-port-applied`, `new-port-read` lie between the calls. Back whole only when Tailscale
  answered that it failed and shows the old config; a timeout (`ApplyError.timeout`, set in `Tailscale._change`) keeps
  both.
- Either port is Moxi's: `tailscale.matches` takes `entry.targets` when no target is given (so `remove`,
  `_finish_remove`, `Tailscale.remove`, `check`/`live_state`, `uninstall._plan` and the listener read either);
  `only_ours` in `_settle` and `_reapply` takes `entry.targets`; `own.declared` gives the new port, so `repair` finishes
  toward it, names it in its line, and `_reapply` drops `next_target`. No other target takes either port (`port_taken`,
  and a module's add). Readers looked for beyond the lead's list: `Tailscale.remove` and the removal listener; both go
  through `matches`.
- README: "An agent's own web server" (the commands, the checks, the words asked, the limits, each row of section 3's
  table that is tunnel's), the verbs table, "Who says yes" (any run may take an own server's address off), Install
  (services needed for it), Uninstall (after `--skip-teardown` a later service of that name would answer; services'
  uninstall past its teardown takes the addresses off). Help: the module docstring, `add` and `remove` descriptions.
  CHANGELOG: one bullet at the top of Unreleased.

Tests (test_own_new_port.py, new): test_a_new_port_keeps_the_address_after_a_new_yes,
test_an_agent_asks_for_a_new_port_and_the_yes_is_the_persons, test_the_new_port_is_checked_before_anyone_is_asked,
test_while_an_entry_holds_both_ports_no_other_target_takes_either, and for each stop (new-port-applying, -applied, -read):
test_a_stopped_new_port_reads_half_and_repair_finishes_toward_the_new_port, test_a_stopped_new_port_is_taken_off_by_remove,
test_a_stopped_new_port_is_taken_off_by_the_services_removal, test_a_stopped_new_port_is_taken_off_by_tunnels_uninstall,
test_a_stopped_new_port_is_taken_off_by_the_uninstall_of_services,
test_with_tailscale_unreadable_each_changes_nothing_and_says_so; then
test_an_apply_tailscale_refused_with_the_old_config_still_there_goes_back_whole,
test_an_apply_that_failed_after_its_change_keeps_both, test_an_apply_that_timed_out_keeps_both,
test_the_record_keeps_next_target_for_an_older_tunnel.

Runs: test_own_new_port.py 26 passed (14 s). Tunnel whole at the S3 tree: 538 passed, 1 skipped (150 s).
`moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass);
`moxi-dev check --only lint packages/tunnel packages/services`: exit 0. The repeats and the last runs are below.

The three new test files start servers, threads and processes: five repeats of them together under `-n 2` gave
106 passed, 1 skipped; 104/3; 104/3; 106/1; 104/3 (about 26 s each; the skips are 8443 and 10000 being in use, or
not, at that moment, and ::1, which this sandbox can't listen on). `-m build` (test_uninstall_build.py, since the
pyproject changed): 1 passed. `-m browser`: none in tunnel. services whole after S3: 2329 passed, 1 skipped.

No page changed (no web/, page.py or pagehandlers.py): no render test was due. tunnel has no browser tests.

### The live round (owed, not run here)

On each of katana (Linux), mac-1 (macOS, in `~/moxi-work/<job id>`) and mini-2 (Windows, PowerShell, in
`$HOME\moxi-work\<job id>`), with a throwaway Moxi home per the brief's live-state rule and this branch's tip
installed, never a public port (no `funnel`, no 443/8443/10000):

```sh
tailscale serve status --json > serve-before.json
mkdir site-a site-b && echo A > site-a/index.html && echo B > site-b/index.html
moxi services add b3web --cwd "$PWD/site-a" -- python -m http.server 8765 --bind 127.0.0.1
moxi services start b3web            # katana: left off; mac-1 and mini-2: moxi services enable b3web (the person's yes)
moxi tunnel add services/b3web --loopback-port 8765            # exit 75, request ID; the person says yes (once on the phone)
moxi tunnel add services/b3web --loopback-port 8765 --request ID   # prints https://HOST:8765/
# from another tailnet computer: curl -s https://HOST:8765/ -> A
moxi services stop b3web;  curl -s -o /dev/null -w '%{http_code}' https://HOST:8765/  # 502; moxi doctor tunnel warns
moxi services start b3web; curl -s https://HOST:8765/          # A
python -m http.server 8766 --bind 127.0.0.1 --directory site-b &   # the server on another port
moxi tunnel add services/b3web --loopback-port 8766            # asks again; after the yes, --request ID2
curl -s https://HOST:8765/                                     # B, the same address
moxi services remove b3web                                     # the address goes first
curl -s https://HOST:8765/                                     # fails
moxi services add b3all --cwd "$PWD/site-a" -- python -m http.server 8767 --bind 0.0.0.0
moxi services start b3all
moxi tunnel add services/b3all --loopback-port 8767            # exit 3: "Port 8767 also answers on ..."
moxi services remove b3all; kill %1
tailscale serve status --json > serve-after.json; diff serve-before.json serve-after.json   # no difference
```

Taken away after: both services (`moxi services remove`), the hand server (`kill`), the work folder and the Moxi home;
on mini-2 the service is the one small test service C3 allows, removed the same way.

## Decisions the design left open

1. **services' teardown tests** (major for the lead; forecloses nothing): tunnel now declares a listener in
   `moxi.services.removals`, so in the workspace's one environment services' teardown refuses while any user service
   exists, and 4 tests of `packages/services/tests/test_lifecycle.py` went red. I added one autouse fixture there that
   stands in a listing with no listener, as those tests assume; services' code is unchanged. This is a second package
   in a stage the design gave tunnel alone. The merge queue's batch CI would have shown it first.
2. **A LAN address in tests is 127.0.0.2** (minor): the test fence refuses a connect to any non-loopback address, so
   "a LAN address" and "every interface" stand the probe's list of the computer's addresses in with `127.0.0.2`, which
   the server binds as it would a LAN address; skipped with its reason where it can't be bound (macOS by default). The
   real `probe.addresses()` is tested only for leaving loopback out. The live round covers a real LAN address.
3. **psutil for the computer's addresses** (minor): the core offers no list of them; tunnel now depends on
   `psutil>=5.9`, as the core does already.
4. **"Give that one"** (minor): the refusal for a port that isn't a web server's reads `port N answers, but isn't a web
   server's`, fix `give that one`, as the design words it.
5. **HTTPS only** is a completed TLS handshake or a TLS alert in answer to the client's hello (minor).
6. **The new port's words** (minor): the design gives none; see S3. **The done line** prints the bare address for an
   own server, the new port too.
7. **`api.targets()`** lists modules' declared targets only, not own servers (minor; `status` lists both).
8. **The listener's lock wait** is 20 s each, inside services' 60 s (minor).
9. **A remove of an own server is `free` for any run but the person**, who is still asked (`[y/N]`, `--yes`), as
   section 1's first row says (minor).
10. **`--replace` and `--port`** work for own servers as for any own-devices target (minor; no restriction added).
11. **The removal listener's refusal fix** names `moxi tunnel remove services/NAME` and then the services remove again
    (minor).

No switch was added; no deploy step.

## The cloud session

- The notes copy: `/home/user/moxi-notes` (beside the checkout), 845M, 40176 files; its clone time can't be told from
  here. Read: `notes/designs/tunnel-own-servers/cloud-prompt-b3.md`, `brief-b3-build-1.md`, `base-b3-1.md`,
  `note-b3.md`, `design.md` (sections 1 to 4, section 7 and the data block), `lead-notes.md` from `#v4-recheck` on,
  `b1-build.md` (S1 to the decisions), `b2-build.md` (its decisions), `slices-b3.txt`. Files named and not there: none
  (no picture is named for B3).
- Not done here that a builder on the lead's computer does: the rounds commands (claim, next, check, merge-target,
  finish, switch); mini-2 and mac-1 runs and the live round; the commit skill's `moxi repo rules` step and its
  Commit-Check line; the module-shaping skill (I read CONTRIBUTING.md for names, lists and the changelog instead, and
  kept the new public surface to one option, one extra, one entry point and two entry keys); the render step.
- Installed or worked around: `/etc/uv/uv.toml` native-tls, user `checker`, uv and the CA bundle copied, tini
  (about 1 minute together); runs detached with logs under `/home/checker` (no cost). The brief's LAN-address tests
  needed the stand-in of decision 2 (about 3 minutes).
- Times (UTC, 2027-01-01): first command 04:32:18; last push about 05:14 (this report). Test and check runs took about 20 of the
  minutes, most in the background while I wrote.
- Tokens, from `/root/.claude/projects/-home-user/8ab29fcc-362a-5651-b621-d317edb997a6.jsonl`, taken 05:14 UTC: {'input_tokens': 246, 'cache_read_input_tokens': 28275849, 'cache_creation_input_tokens': 303452, 'output_tokens': 122993} requests 131 (input, cache read, cache creation, output; requests).

## Hand-in

state: done
owed: the live round of design section 7 for B3 on Linux (katana), macOS (mac-1) and Windows (mini-2), the commands above, with the person's yes
owed: tunnel's suite on macOS: uv run --locked python -m pytest packages/tunnel -n 2
owed: tunnel's suite on Windows: uv run --locked python -m pytest packages/tunnel -n 2
owed: services' tests/test_lifecycle.py on macOS and Windows: uv run --locked python -m pytest packages/services/tests/test_lifecycle.py
owed: the lead's word on decision 1 (a test fixture in services, a second package)

All three slices are built, in `244f31753`, `65cdb2fdb` and `a2af6f995`. Firefox, WebKit and a render set are not due:
tunnel has no page and no browser test. The cloud check of the tip is the queue's.
