# B17 tunnel doctor rows

## Slice 1: B17, the whole stage

Commit `2cac7ec2eb78f5ea7d0cfc6e9b3b04eafd8a1924` on `claude/cloud-build-dw-b17`, from base `c8606453674171f77c2b6a291c7bbf4991dbc972`. One package, `packages/tunnel`. No page files.

### What was built

- **`doctor.py`**: every `warn` or `fail` row passes `problem=`, and its remedy as `fix_words` and, where one command alone does it, `fix_command` as a list. The refusals' own fixes stay `fix`, beside the sentence: the record's (`exc.fix`), a declaration's (`bad.fix`), an entry state's (`state.fix`), the Tailscale provider's missing-CLI fix and, in `_guard`, a `TunnelError`'s. A Tailscale read that failed, hung or was skipped gives three different sentences. The row that owns a hung read carries `tailscale status`. The rows behind it name that row, by a new `_Reads.hung_row`: `tailscale CLI`, `logged in`, the first Tailscale entry for `serve`, or the first prefs row that applies. A row the deadline cut says so and has no remedy. The module docstring gained a paragraph saying this.
- **`cloudflare.py`**:
  - `setup_row` now reads a list of `_Fault`s, each with its `Problem` (whose reason and fix are what acts and the detail used before), its sentence, its words and an optional command. One fault gives its own sentence and remedy. Several give "Several things the Cloudflare tunnel needs are missing or wrong", with the words of each joined by `; `, and the detail still names each.
  - `setup_problems` returns the same `Problem`s as before.
  - `_writable` and `credentials_problem` were split, into `_unwritable` and `_credentials_why`, so the row knows which fault it has without matching a phrase. The texts are unchanged.
  - `agreement` now wraps `_agreement`, which also says which way the file, switch and unit disagree (`kind`). `in_step_row` gives `moxi tunnel repair` as the command only where repair fixes the state and loses nothing. Over a file edited by hand, with or without a Cloudflare target, the command stands in the words with what it takes away: repair overwrites or deletes the file, and keeps the old text only in tunnel's event log (`_overwrite` writes it there).
  - The `health()` HEALTH rows have their sentences.
- **`module.py`**:
  - `SHORT_SUMMARY = "an address off the machine for a local service"`. No `SHOWN_ON`.
  - `ANNOUNCES` goes from 1 to 6. Schemas 2 to 5 only allow keys tunnel doesn't use: a switch-form socket `start` (2), a timer's `stop` (3), a daemon's `slice` (4) and `stop_command` (5). So nothing else changes.
  - The daemon's words in `DAEMONS["cloudflared"]`:
    - `title`: "Cloudflare tunnel daemon"
    - `purpose`: "Runs cloudflared on tunnel's own file, so Cloudflare can reach the local services that have a Cloudflare address."
    - `needed_by`: "The Cloudflare addresses stop answering until it runs again." This names no other module and holds on the smallest install.
  - `doc` is unchanged. A test holds `units.digest` of the entry with the words equal to the digest without them.
- **`tests/rows-pending.txt`** is removed, since its list is empty.
- **`CHANGELOG.md`** has an Unreleased entry.

`git grep` for a doctor row or `record()` elsewhere in tunnel's `src/` found none outside `doctor.py` and `cloudflare.py`. tunnel's rows call no `doctor.record()`.

**The unit's title in other packages' tests:** `git grep` across every package's tests for `cloudflared`, `tunnel/cloudflared` and "Cloudflare named tunnel" found only `packages/ui/tests/test_gateway_bridge.py:88`. That line is `shutil.which('cloudflared')`, the program and not the unit's label. No test elsewhere names the unit, so none changed.

### Row table

"ready-made" means the text of another object, given as `fix` beside the sentence. "repair" is the line of `["moxi", "tunnel", "repair"]`.

| Row, case | Old remedy | Problem | Words | Command |
|---|---|---|---|---|
| record, refused | `exc.fix` | Tunnel's record of the addresses it applied can't be read | ready-made `exc.fix` | none |
| record, other format | `upgrade moxi-tunnel` | Tunnel's record is in a format this version doesn't write, so tunnel changes nothing in it | Upgrade moxi-tunnel to a version that writes this format | none |
| Tailscale and Cloudflare rows while the record can't be read | none | Not checked, as tunnel's record of what it applied can't be read | Mend the record first, as the record row says | none |
| declarations, unreadable | none | Tunnel could not read the targets other modules declare | none | none |
| declaration, bad | `bad.fix` | An installed package declares a tunnel target tunnel can't use | ready-made `bad.fix` | none |
| `_guard` (any row that raised) | none | Tunnel could not finish this check, so its state is not known | a `TunnelError`'s own fix, ready-made, else none | none |
| `<key> answers`, nothing on the port | `moxi doctor <module>` | Nothing answers on the local port this address forwards to | See why `<module>` is not serving it | `moxi doctor <module>` |
| `<key> answers`, nothing on the socket | same | Nothing answers on the socket this address forwards to | same | same |
| `<key> answers`, no Unix sockets here | same | Tunnel can't check this target's socket, as this system has no Unix sockets | none | none |
| `<key> answers`, deadline | none | Not checked, as the doctor's time ran out before this check | none | none |
| tailscale CLI, setting names a missing program | provider's fix | The tailscale program that tunnel's settings name is not there | ready-made (install Tailscale, or moxi config set … tailscale.binary <path>) | none |
| tailscale CLI, not found | provider's fix | Tunnel can't find the tailscale program, so it can't use Tailscale | ready-made, the same | none |
| rows behind a missing CLI, entries included | none | Not checked, as the tailscale program is missing | Install Tailscale first, as the tailscale CLI row says | none |
| tailscale CLI, too old | `update Tailscale: <url>` | This Tailscale is too old for the serve and funnel commands tunnel runs | Update Tailscale, from https://tailscale.com/download | none |
| tailscale CLI, version unreadable | same | Tunnel can't tell which version of Tailscale this is | same | none |
| certificate renewal, old | `update Tailscale` | This Tailscale does not renew its HTTPS certificates by itself, so an address can stop working | same | none |
| certificate renewal, version unreadable | same | Tunnel can't tell whether this Tailscale renews its HTTPS certificates by itself | same | none |
| tailscale CLI, version read failed | `check the tailscale CLI` | The tailscale program failed when asked its version | Make sure the tailscale program runs here, as its error says | none |
| logged in, status read failed | `start Tailscale, then tailscale up` | Tailscale could not say whether it is logged in and running | Start Tailscale, then run tailscale up, which logs this machine in to your tailnet and connects it | none (its first step is no command) |
| owner of a hung read (tailscale CLI, logged in, first prefs row, first Tailscale entry) | `tailscale status` | Tailscale did not answer in time, so the doctor stopped asking it | See whether Tailscale answers when asked by hand | `tailscale status` |
| a row on the read that hung, behind its owner | none | Not checked, as Tailscale did not answer in time | Try again once Tailscale answers, as the `<owner>` row says | none |
| a row skipped after the hung read | none | Not checked, as Tailscale did not answer an earlier question | same | none |
| a row behind a read that failed at once | none | Not checked, as Tailscale's version / Tailscale's status / what Tailscale serves could not be read | Mend the `<owner>` row first, which says why (none for `serve`, which no row owns) | none |
| a Tailscale row the deadline cut | none | Not checked, as the doctor's time ran out before this check | none | none |
| logged in, not running | `tailscale up` | Tailscale is not logged in and running, so tunnel can't serve through it | Bring Tailscale up, which logs this machine in to your tailnet and connects it | `tailscale up` |
| HTTPS certificates (any of MagicDNS off, no certificate domain, no https capability) | admin console words | The tailnet gives this machine no HTTPS certificates, which tunnel's Tailscale addresses need | Turn on MagicDNS and HTTPS certificates in the tailnet's admin console, at https://login.tailscale.com/admin/dns | none |
| Funnel allowed | policy-file words | This machine may not use Funnel, which a recorded Funnel address needs | Add the funnel node attribute for this machine to the tailnet policy file, at https://login.tailscale.com/admin/acls/file, which lets the machine serve addresses anyone on the internet can reach | none |
| may change serve config, user known (Linux) | `sudo tailscale set --operator=$USER` | This user is not Tailscale's operator, so tunnel can't change what Tailscale serves | Make `<user>` Tailscale's operator, which lets that user change Tailscale's settings and what it serves without root | `sudo tailscale set --operator=<the user's name>` |
| may change serve config, no user's name | same | same | Make this user Tailscale's operator with sudo tailscale set --operator=$USER, which lets … without root | none |
| shields up | `tailscale set --shields-up=false` | Tailscale's shields are up, so Funnel can't take connections | Lower the shields, which lets other devices on the tailnet, and Funnel, connect to this machine | `tailscale set --shields-up=false` |
| entry, newer | `upgrade moxi-tunnel` (state's) | A newer tunnel recorded this address, so this version can't check it | ready-made | none |
| entry, provider unread | state's | Not checked, as tunnel could not read what `<Tailscale/Cloudflare>` serves now | ready-made | none |
| entry, changed | state's | What `<provider>` serves for this address no longer matches what tunnel applied | ready-made | none |
| entry, orphan / half / renamed / missing / clash / moved | state's | The module that declared this address is gone, but tunnel still keeps it / A change to this address stopped part way / This machine's name changed, so the address still uses the old name / What tunnel applied for this address is no longer live / Another target uses this target's local port, so an address may reach the wrong service / The target moved, so this address still forwards to where it was | ready-made | none |
| entry, raised | none | Tunnel could not check this address against what is live | none | none |
| cloudflare, cloudflared not on PATH | install words | The cloudflared program is not on this system's PATH, so the Cloudflare tunnel can't run | Install cloudflared, from `<INSTALL url>`, or set where it is with moxi config set tunnel cloudflare.binary <path> | none |
| cloudflare, the setting names a missing program | same | The cloudflared program that tunnel's settings name is not there | Install cloudflared at `<setting>`, or set where it is with … | none |
| cloudflare, tunnel id empty | tunnel-id words | No Cloudflare tunnel id is set, so cloudflared can't tell which tunnel to run | Set the id that cloudflared tunnel list shows, with moxi config set tunnel cloudflare.tunnel_id <id> | none |
| cloudflare, tunnel id not a UUID | same | The Cloudflare tunnel id in tunnel's settings is not a tunnel id | same | none |
| cloudflare, credentials unset | credentials words | No Cloudflare credentials file is set, so cloudflared can't run the tunnel | Set the path of the tunnel's credentials file with moxi config set tunnel cloudflare.credentials <path> | none |
| cloudflare, credentials control character | `set the path without it` | The Cloudflare credentials path in tunnel's settings holds a control character | Set the path again without it, with … | none |
| cloudflare, credentials can't be reached | credentials words | The Cloudflare credentials file can't be reached, so cloudflared can't run the tunnel | Put the tunnel's credentials file at `<path>`, where you can reach it, or set where it is with … | none |
| cloudflare, credentials not a file | same | The Cloudflare credentials path is not a file, so cloudflared can't use it | Set the path of the tunnel's credentials file in place of `<path>`, with … | none |
| cloudflare, credentials another user's | same | The Cloudflare credentials file belongs to another user, so tunnel won't use it | Make `<path>` yours, or set the path of a copy you own with … | none |
| cloudflare, cloudflared.yml mode | `chmod 600 <path>, or delete it, then moxi tunnel repair` | Tunnel's cloudflared.yml no longer has mode 0600, so tunnel won't write it | Give the file mode 0600 again, then run moxi tunnel repair | `chmod 600 <path>` (never shown on Windows) |
| cloudflare, cloudflared.yml another user's | same | Tunnel's cloudflared.yml belongs to another user, so tunnel won't write it | Delete `<path>` or make it yours again, then run moxi tunnel repair, which writes it from the record | none |
| cloudflare, cloudflared.yml not a file | same | Tunnel's cloudflared.yml is not a file, so tunnel can't write it | Move `<path>` aside, then run moxi tunnel repair, which writes the file from the record | none |
| cloudflare, several faults | the first fault's fix | Several things the Cloudflare tunnel needs are missing or wrong | each fault's words, joined with `; ` | none |
| cloudflare in step, newer entry | `upgrade moxi-tunnel` | A newer tunnel recorded a Cloudflare address, so this version leaves cloudflared.yml as it is | Upgrade moxi-tunnel to the version that recorded it | none |
| in step, can't render | `moxi tunnel repair` (which fails here) | Tunnel can't write cloudflared.yml from its record and settings as they are | ready-made, the render refusal's own fix | none |
| in step, file missing | repair | Tunnel's cloudflared.yml is gone though a Cloudflare address is recorded | Write the file again from the record and start cloudflared on it | repair |
| in step, edited by hand | repair | Tunnel's cloudflared.yml was edited by hand, so what cloudflared serves may differ from the record | Run moxi tunnel repair to write the file again from the record, which takes the hand edits out of it and keeps its old text only in tunnel's event log | none |
| in step, behind the record | repair | Tunnel's cloudflared.yml was written for an earlier record, so it does not hold what is recorded now | Write the file again from the record and restart cloudflared on it | repair |
| in step, switch off | repair | Tunnel's Cloudflare switch is off though a Cloudflare address is recorded | Turn the switch on, which installs the cloudflared unit and starts it on tunnel's file | repair |
| in step, unit missing | repair | The cloudflared unit is not installed though a Cloudflare address is recorded | Install the unit and start cloudflared on tunnel's file | repair |
| in step, no supervisor | repair (which refuses here) | This system has no unit manager to run cloudflared, which a Cloudflare address needs | Use the Tailscale provider for these targets on this system | none |
| in step, unit state unknown | repair | Tunnel could not tell whether the cloudflared unit is installed | Check again once the user's unit manager answers | none |
| in step, not started on the file | repair | The cloudflared daemon may run on an older cloudflared.yml, as it was not started on this one | Restart cloudflared on the file as it is now | repair |
| in step, file left behind, no target | repair | Tunnel's cloudflared.yml is left over with no Cloudflare address recorded | Delete the file, and turn the switch off if it is on | repair |
| in step, file edited by hand, no target | repair | Tunnel's cloudflared.yml was edited by hand and is still there with no Cloudflare address recorded | Run moxi tunnel repair to delete the file, which takes away the hand edits and keeps its old text only in tunnel's event log | none |
| in step, switch on, no target | repair | Tunnel's Cloudflare switch is still on with no Cloudflare address recorded | Turn the switch off, which stops and removes the cloudflared unit | repair |
| in step, unit still installed, no target | repair | The cloudflared unit is still installed with no Cloudflare address recorded | Remove the unit, which turning the switch off does | repair |
| in step, unit manager did not answer | `moxi doctor tunnel, once the user's unit manager answers` | Not checked, as the user's unit manager did not say in time whether cloudflared is installed | Run moxi doctor tunnel again once the user's unit manager answers | none |
| in step, deadline | none | Not checked, as the doctor's time ran out before this check | none | none |
| cloudflared (HEALTH), no answer | `moxi doctor tunnel, then moxi tunnel repair` | The cloudflared daemon does not answer on its metrics port, so it may not be running | See what tunnel's doctor finds, then run moxi tunnel repair to start cloudflared again | `moxi doctor tunnel` |
| cloudflared (HEALTH), not ready | `check the tunnel in the Cloudflare dashboard` | The cloudflared daemon's metrics port answers, but cloudflared is not ready to serve | Check the tunnel and its connections in the Cloudflare dashboard | none |

**Paths in remedies.** The `chmod 600` command and every set of words that names the credentials path, the `cloudflare.binary` path or the rendered file are tested with a folder named `a dir\b` on POSIX. That name holds a space and a backslash. On Windows it is `a dir`, under a folder path full of backslashes. A test also checks that the command's last word is the path quoted as one word.

### Tests and checks

All runs were in this sandbox: Linux, Python 3.12, as user `checker`, with `-n 2`.

- **Whole tunnel suite**, with slow, build and browser selected (tunnel has no browser tests): **369 passed** in 117 s.
- **Timed and waiting tests I changed** (`-k "hung or unit_state or deadline or ran_out or connects_after"`, the `timed` and `slow` tiers included), five times: 10 passed each run.
- `uv run --locked moxi-dev check --only names packages/tunnel`: pass. Its one finding, a binding named `folder`, was fixed to `creds_dir`.
- `ruff check packages/tunnel`: pass. Its one finding, FBT001 on `_entry_problem`, was fixed by making `unread` keyword-only.
- `moxi-dev check --only ruff|refs|pronouns|machine packages/tunnel`: pass.
- `moxi-dev check --only lint packages/tunnel`: sync pass, lint pass, exit 0.
- `moxi-dev check --static`: exit 0, with every step pass. It was run on the uncommitted tree, so it printed "packages: none".
- The contract test (check 10) passes with no `rows-pending.txt`.
- **Red at the base:** none seen. The 12 reds of the first run were the old remedies pinned by tests, which this change updates.

**Changed test files, for Windows and macOS:** `test_doctor.py`, `test_cloudflared.py`, `test_cloudflare_step.py`, `test_asks.py`, `test_half_switch.py`, `test_uninstall.py`, `test_module.py`.

### Rows no test reaches

- `doctor.py:151`: the `_guard` row.
- `doctor.py:235`: declarations can't be read.
- `doctor.py:255`: the in-step deadline row. The answer rows' deadline row is reached.
- `doctor.py:422`: the version read failed.
- `doctor.py:493`: a row behind a read that failed at once, for `version` and `serve`. The `status` case is reached.
- `doctor.py:561`: prefs not read, which can't be reached while a prefs row applies.
- `doctor.py:633`: an entry whose provider could not be read.
- `doctor.py:638` to `644`: the entry sentences for orphan, missing, clash and moved. The `fix` of these rows is unchanged and is tested in `test_acts.py` through `acts.check`.
- `doctor.py:674`: an entry that raised.
- `doctor.py:690`: Tailscale was not read, which can't be reached: a Tailscale key always gets reads.
- `cloudflare.py:638`: unit state unknown.
- `cloudflare.py:731`: the credentials path holds a control character. tunnel's settings check refuses such a path first.

### What the next stage must know

- B29 (connector) shares no file with this stage.
- `cloudflare.agreement` keeps its two-value return, which `acts.repair` and `uninstall` read. The doctor reads `_agreement`.

## Decisions the design left open

1. **Over a file edited by hand, repair is words, not a command** (weight: minor). Repair keeps the replaced text in `events.jsonl`, so nothing is lost outright, but the hand edits stop being in effect. I read that as "loses something the person wrote". This forecloses nothing: the command can become a `fix_command` later if the lead reads it the other way.
2. **The operator row's command carries the user's name** in place of `$USER` (weight: minor). The design's section 3 says "the row writes the user's name … in its place". Where no name can be read, the `$USER` form stays in the words with no command. This forecloses nothing.
3. **The `cloudflare in step` row's render refusal now gives the refusal's own fix** in place of `moxi tunnel repair` (weight: minor). Repair fails in that state, so the old remedy was wrong. The verbs' texts are unchanged. This forecloses nothing.
4. **Several `cloudflare` faults have no command** (weight: minor). Even when the first fault has one (`chmod`), the joined words carry every step. This forecloses nothing.
5. **Rows with no remedy:**
   - every row the deadline cut;
   - the guard, declaration and entry rows that raised;
   - a serve read that failed at once, which no row owns;
   - no Unix sockets;
   - the entry rows, whose ready-made fix is the only remedy.
6. **Details kept that are not quite true.** These come from the note's rule that `detail` stays:
   - The cloudflared binary's reason says "(not on PATH)" even when `cloudflare.binary` names a missing file.
   - A Unix-socket target on a system without Unix sockets keeps "nothing answers … the address answers 502".

   The sentence above each says what is true. Changing these reasons would change the verbs' texts, which the note forbids, so they are left for the lead.
7. **A small refactor, no new restriction:** `_writable` and `credentials_problem` were each split in two, so the row reads which kind of fault it has from data, not by matching its text. No capability was lost.

Deploy steps for the lead: none. Switches: none added.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the checkout. 737M with `.git` and 35,379 files; 588M and 35,346 files without `.git`. Its clone was done before my first command, so I can't tell how long it took.
- **Files read** (all under `notes/designs/doctor-words/`):
  - `cloud-prompt-b17.md`
  - `brief-b17-build-1.md`
  - `base-b17-1.md`
  - `note-b17.md`
  - `note-b17.md.bak-20261229`, diffed
  - `slices-b17.txt`
  - `design.md`: sections 1 to 9, and the B17 stage entry
  - `lead-notes.md`, in part: the B17/B18 split, and the B25 read
  - `b25-build.md`: its row ledger
  - `verify-b28-dw-b28-vb1.md`: headings only
  - `facts.md`: grep for tunnel

  Outside that folder: section 7 of `notes/designs/ui-services-facts/design.md`.
- **Read in part or not at all:** `verify-b12-dw-b12-vb1.md` and `verify-b13-dw-b13-vb1.md` were not read whole. I worked from the note's list of their faults.
- **Files named but missing from the copy:** none. Every file the brief and the note named was there.
- **What this session could not do that a builder on the lead's computer does:**
  - It ran no `moxi rounds` commands (claim, next, check, merge-target, finish, switch).
  - It made no Windows (mini-2) or macOS (mac-1) runs.
  - It committed without the commit skill's `moxi repo rules` step, its Commit-Check trailer, or any trailers at all.
  - It had none of the skills: no commit skill, and no module-shaping skill. I read CONTRIBUTING.md's rules on names through the names check, and followed the comms declaration on main for the units' words.
  - It made no Firefox or WebKit runs and no render set.
- **Installs and workarounds:**
  - `/etc/uv/uv.toml` with `native-tls`, user `checker`, uv and the CA bundle copied: under 1 minute.
  - tini through apt, in the background: 6 s.
  - Chromium symlinked under `/home/checker/.cache/ms-playwright`: under 1 minute, and unused, since tunnel has no browser tests.
  - The first `uv run` built the workspace venv: about 30 s.
- **Times (UTC):** first command 16:00:43, last push about 16:33. Test and check runs took about 12 minutes of the ~33 of wall time.
- **Tokens,** taken at 16:29:51 UTC from `/root/.claude/projects/-home-user/31bff936-df4b-5192-861c-12ef079dbc87.jsonl`, counting each message id once:

  | | |
  |---|---|
  | input_tokens | 159 |
  | cache_read_input_tokens | 13,513,661 |
  | cache_creation_input_tokens | 221,789 |
  | output_tokens | 85,628 |
  | requests | 85 |

## Hand-in

state: done
left: none
owed: Windows run on mini-2 of the changed tunnel tests: `uv run --locked python -m pytest packages/tunnel/tests/test_doctor.py packages/tunnel/tests/test_cloudflared.py packages/tunnel/tests/test_cloudflare_step.py packages/tunnel/tests/test_asks.py packages/tunnel/tests/test_half_switch.py packages/tunnel/tests/test_uninstall.py packages/tunnel/tests/test_module.py -n 2`
owed: macOS run on mac-1 of the same: `uv run --locked python -m pytest packages/tunnel/tests/test_doctor.py packages/tunnel/tests/test_cloudflared.py packages/tunnel/tests/test_cloudflare_step.py packages/tunnel/tests/test_asks.py packages/tunnel/tests/test_half_switch.py packages/tunnel/tests/test_uninstall.py packages/tunnel/tests/test_module.py -n 2`
owed: the scoped check from the lead's computer: `moxi rounds check moxi/doctor-words B17 --wait`
owed: Firefox and WebKit runs and a render set: none apply, since tunnel has no browser tests and no page. Nothing to run.

B17 is built in one commit, `2cac7ec2eb`, on `claude/cloud-build-dw-b17`, from base `c860645`. The tree is clean apart from this report. The builder does not finish: the lead queues the check and the finish.
