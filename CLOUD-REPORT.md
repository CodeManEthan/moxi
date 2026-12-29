# Tracker B7 build: the address lookup

Branch `claude/cloud-build-trk-b7`, base `2c843f973541eed84acb526decb5f80d15117980`.
One slice, one commit. Built in a cloud sandbox (Linux, 4 cores).

## B7: the whole stage

Commit `d1cc8a86c207dc08d884c47aa0eb2e33d5694057`, tracker package only, 16 files.

### What it built

- **`providers.py` (new).** One GET per call with the point rounded to 5 decimals and
  the key, under `User-Agent: moxi-tracker/<version>`, 3 s, no redirect followed, at
  most 1 MiB read. `geoapify` asks `/v1/geocode/reverse` and, when that answer names no
  place, `/v2/places` for named places within 150 m (the parameters of
  `lookup-service-research.md`). `nominatim` asks the address in `lookup.url`, with
  `key=` only when a key was given. A failure's words name neither key nor address.
- **`lookup.py` (new).** `judge` decides whether a fix shows a stop and says which
  condition failed; `stops` finds the stops of each stay elsewhere for history; the key
  row, the stored answers, and the bounds (one call a second, `lookup.daily_max` in a
  day, 10 minutes' pause after a failed call), all kept in the store.
- **Store schema version 3**: tables `lookup_key`, `lookup_answers`, `lookup_calls`.
  It migrates by itself on the first open.
- **Commands.** `now --address`; `history --address [--lookup]`; `lookup key`
  (`--none`, `--remove`); `lookup list`; `lookup remove ID|--all`. Plain `now` says
  `--address gives its address` when the lookup is on and the place is elsewhere and
  current.
- **`removal.py`** takes stored lookups too, through the same exact-yes approval.
- **`answers.py`**: `replay` gained `on_fix`, and `place_reading` is public inside the
  package.
- **Settings docs** no longer say there is no lookup, and name both sources. README has
  an "Address lookup" section; CHANGELOG has its line.

### Done-when, against the tests

All in `packages/tracker/tests/test_lookup.py` unless named. Every call goes to a
stand-in server the test starts on 127.0.0.1; no test uses a real provider or key.

| Claim | Test |
|---|---|
| address, place, credit; stored and used again | `test_a_stop_gets_its_address_its_place_and_the_credit_and_the_answer_is_used_again` |
| nothing sent without `--address`, or by `add`, `status`, the lists | `test_plain_now_gives_no_address_and_says_how_to_get_it` |
| nothing sent while off | `test_nothing_is_sent_while_the_lookup_is_off` |
| driving, driving unknown, last known, no second fix, still moving | `test_nothing_is_sent_for_a_fix_that_shows_no_stop` (7 cases) |
| named place; fix inside a place after a `leave` | `test_nothing_is_sent_at_a_named_place_or_for_a_fix_inside_one` |
| old fix; fix older than the place's value | `test_an_old_fix_after_a_word_is_never_looked_up` |
| failed call leaves the answer as without the lookup; 10-minute pause | `test_a_failed_call_leaves_the_place_as_without_the_lookup_and_pauses` (500, 401, 302, unreadable), `test_a_service_that_does_not_answer_in_time_is_a_failed_call` |
| daily limit, every call counted, one a second | `test_every_call_counts_toward_the_daily_limit_and_waits_its_turn`, `test_calls_older_than_a_day_no_longer_count` |
| key typed by the person, never printed | `test_the_key_is_typed_by_the_person_present_and_never_shown`, `test_a_key_that_is_no_single_word_is_not_kept`, `test_a_terminal_that_would_show_the_key_gets_none` |
| key only to its provider and server | `test_a_key_goes_only_to_the_provider_and_server_it_was_given_for` |
| "at" and "near" (R13) | `test_a_name_is_at_only_for_a_good_fix_at_its_address`, `test_a_name_from_the_first_answer_is_at_only_within_its_bounds`, `test_a_stored_answer_serves_a_fix_within_30_m_and_its_word_is_worked_out_again` |
| history | `test_history_gives_each_stop_its_stored_address_and_looks_up_only_when_told`, `test_history_stops_asking_after_a_call_that_fails`, `test_one_history_call_asks_about_a_bounded_number_of_stops` |
| the second provider | `test_the_nominatim_provider_asks_the_persons_server_with_or_without_a_key` |
| removing stored answers | `test_only_the_person_or_their_exact_yes_removes_stored_addresses` |
| what is sent and how answers are read | `test_providers.py`, 22 cases |

### Runs (all on the cloud sandbox, Linux, Python 3.12)

- Tracker's whole suite: **151 passed** (base: 85), plain run 22.8 s, and again at
  `-n 2` in 15.1 s. Not red at any point after the last edit.
- `test_lookup.py` and `test_providers.py` five times at `-n 2`: **64 passed** each time
  (11.6 s each). These are the tests that wait on a socket.
- `packages/moxi/tests/test_catalogue.py` (the one test file outside the package that
  reads tracker): 57 passed.
- `moxi-dev check --only names packages/tracker`: pass, after two findings fixed (an
  open answer named `answer_fh`; `lookup.daily_max`'s doc no longer names hours).
- `ruff check packages/tracker`: pass.
- `moxi-dev check --static`: exit 0, 181.7 s (refs, names, ruff, release, pronouns,
  machine, times, reads, starts pass).
- `moxi-dev check --only lint packages/tracker`: import rules kept, deptry clean, exit 0.
- Tracker has no browser tests, no `web/` folder and no page, so there was nothing to
  run in Chromium and no render test to add.
- No red test at the base to report.

### A live run that could not be made here

I tried the installed `moxi tracker` on a pseudo-terminal against a stand-in server,
with HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME in the scratch folder. Every
tracker command was refused: `the process view is blocked. Update the launcher.` That is
the earlier stage's rule for a blocked process view while the launcher installed does
not yet answer for its marks, and this sandbox blocks the view. I left the rule alone.
So the typed key on a real terminal is proven only through the tests, where `getpass`
is stood in. The script is not in the commit; its steps are under `owed` below.
The `moxi config set` tries left three unanswered approval requests in the scratch home
only.

### What the next stage must know

- **The door stage builds from the same base and will most likely also add schema
  version 3.** Whichever lands second must move its tables to version 4.
- `lookup.judge` is the one place that decides whether a fix shows a stop.
- `conftest.py` gained `settle`, `service` and `looking`; `tests/lookup_service.py` is
  the stand-in.

## Decisions the design left open

None forecloses anything unless it says so.

1. **Medium. `lookup.url` must be `https://`, except for a server on this computer.**
   The design says one HTTPS request. I allowed plain http for a loopback address, for a
   Nominatim the person runs on the same computer; the stand-in uses it too. A person
   with a plain-http Nominatim on another box of their network is refused. Say if that
   should be allowed.
2. **Medium. With the lookup off, `--address` gives no stored address either**; the line
   says the lookup is off. `lookup list` still shows what is stored.
3. **Medium. History lists each stop of a stay elsewhere** under that stay's row
   (`stops` in `--json`, a `stop FROM to TO` line in text). A stay elsewhere is one
   change, but a day out can hold several stops. Without `--lookup` a stored answer of
   any age is shown. After one call fails, the same command asks no more.
4. **Medium. A failed second Geoapify call gives no address at all** and stores nothing,
   as the design says for a failed call; the first call's address is not shown alone.
5. **Minor. `lookup.url` is the whole reverse-lookup address**
   (`https://us1.locationiq.com/v1/reverse`), not a server root.
6. **Minor. `lookup key --none` and `lookup key --remove`** are the ways to say a
   Nominatim server needs no key and to remove the key. Both are for the person present
   only. A key must be one printable word.
7. **Minor. "A day" is any 24 hours**, not a calendar day. A call waits at most 5 s for
   its turn behind other callers, else it says others are waiting.
8. **Minor. A stored name's distance for a new fix** is the stored distance plus how far
   the new fix is from the looked-up point. Neither provider gives a place's outline,
   so this is an upper bound: it can say "near" where "at" was true, never the reverse.
9. **Minor. Nominatim gives no distance**, so it is 0 inside the answer's bounding box
   and else the way to the answer's own point. A name of class `highway`, `boundary` or
   `place` is not a place to be at. For Geoapify a name counts only when `result_type`
   is `amenity`, as the research found.
10. **Minor. An empty answer** (the map has nothing there) is stored as an answer with
    no address and reused for 30 days, so the same spot is not asked again each time.
11. **Minor. `lang=en` is not sent** to Geoapify; the research's example had it, the
    design's "nothing else" does not.
12. **Minor. The credit** is `Powered by Geoapify; ` plus the answer's own attribution,
    and the second call's when it differs. For Nominatim it is the answer's `licence`.
13. **Minor. A loopback server is asked without a proxy;** any other goes through the
    system's proxy settings, as Python does by default.
14. **Minor. `status` and the doctor got nothing new for the lookup.** The design asks
    for none; `now --address` says when a key is missing.
15. **Without the module-shaping skill** I kept the new public surface to the commands
    and flags above and exported no API. Names follow CONTRIBUTING.md: `remove`, `list`,
    units on `distance_m`, `accuracy_m`, `age_s`.

Not established: LocationIQ takes `format=jsonv2` and `layer`. The README says the
tracker was not tried against LocationIQ itself.

## Switches and steps for the lead

No rounds store here, so these are written in place of `moxi rounds switch`:

- `tracker:lookup.enabled`, off as shipped. How: the operator runs
  `moxi config set tracker lookup.enabled true`, makes a free key at Geoapify, and runs
  `moxi tracker lookup key` at his own terminal. Needs: operator.
- One real try with his key at a shop and in its parking lot (`moxi tracker now
  --address` at each). Until it is marked done the README calls the second request
  untried. Needs: operator.
- No deploy step: the store moves to version 3 on its first open.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, 731M, 35,090 files outside `.git`
  (35,123 with it). Its clone time is not known to me; its checkout was written between
  12:27:36 and 12:27:39 UTC. Read from `notes/designs/tracker`: `cloud-prompt-b7.md`,
  `brief-b7-build-1.md`, `base-b7-1.md`, `note-b7.md`, `design.md`,
  `lookup-service-research.md`, `b5-build.md`, `lead-notes.md`, and the first 40 lines
  of `b1-build.md` (after the build, not before). No file I was sent to was missing.
- **Could not do here:**
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - Windows and macOS runs: no mini-2, no mac-1;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: not here;
  - the module-shaping and commit skills: not here, CONTRIBUTING.md read in their place;
  - a live run of the installed command: refused by the blocked process view, above.
- **Installed or worked around:** uv's `native-tls`, the `checker` user, the CA bundle
  and safe.directory (under 1 minute); tini by apt (about 1 minute, in the background
  while I read); uv's first sync (5 s). No Chromium link was made, since tracker has no
  browser tests.
- **Times (UTC):** first command 12:27:42; build commit pushed 12:48:00; this report's
  push follows. About 7 minutes of the wall time were test and check runs (static check
  3 min, repeats 1.3 min, suite runs and the live try the rest).
- **Tokens**, taken 12:49:06 UTC from this session's transcript, summed once per message
  id: input 61; cache read 4,989,401; cache creation 203,621; output 78,472; requests 32.
  The session went on after that for this report.

## Hand-in

state: done
left: none
owed: Windows, from the tracker package's checkout on mini-2: `python -P -m pytest -q` and then five times `python -P -m pytest -q -n 2 tests/test_lookup.py tests/test_providers.py`
owed: macOS, from the tracker package's checkout on mac-1: `python -P -m pytest -q` and then five times `python -P -m pytest -q -n 2 tests/test_lookup.py tests/test_providers.py`
owed: a live run at a real terminal on each system, with HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME in the work folder and a stand-in Nominatim on 127.0.0.1: `moxi config set tracker lookup.enabled true`, `moxi config set tracker lookup.provider nominatim`, `moxi config set tracker lookup.url http://127.0.0.1:PORT/reverse`, `moxi tracker lookup key` (type a made-up key; it must not show), `moxi tracker now --address` twice (one request, the second from the store), `moxi tracker lookup list`
owed: the lead's check of the tip, and the round's bookkeeping
owed: the operator's one real try with his own key at a shop and in its parking lot

The stage is built in one commit, `d1cc8a86c207`, and pushed. Tracker's suite passes
(151), with names, ruff, static and lint clean. The door stage and this one both start
from schema version 2: the second to land renumbers. Nothing of mine is still running.
