# B19 publishing and secrets doctor rows

## Slice

Commit `26137832b3ab5e402d546c6330eaf371a8fba337` on `claude/cloud-build-dw-b19` (the
commission's branch is `publishing-secrets-rows`), from base
`236aa494cafedd43f5c8199bbb1876299e8bec41`. No slice was committed on the branch before
this one. Main was not merged in: there is no `moxi rounds merge-target` here.

Every warning and failure that publishing and secrets show the doctor now has a sentence.
The remedy is instructions, plus a command only where one command is safe to run alone.
Each command is a list of words from the start, quoted by `moxi.terminal.pasted_line`, so a
path with a space or with backslashes stays one word. A command written inside the words
(an alternative, a second step, a line with a value to fill in) is also quoted by
`pasted_line`, never by hand. Publishing's doctor no longer uses `quote_arg` for a row's
fix. The only place it still does is the ok row about an owed full scan, whose detail
names a command.

- `SHORT_SUMMARY`: publishing `keeps private text out of public repos` (38 characters),
  secrets `pattern sets that find credentials in text` (42).
- `SHOWN_ON` in publishing's `module.py`: `{"repo": "its git hook pieces show"}`. A test
  holds it next to the short line, read both from the module and through
  `moxi.modules.load`. Secrets announces none, and a test holds that too. Neither
  `ANNOUNCES` changed: an older core ignores both names.
- Both `tests/rows-pending.txt` files are removed, and contract check 10 now reads both
  `doctor.py` files.
- `git grep` found no other doctor row or `doctor.record()` call in either package's `src`.
  `approval.py` and `push.py` have functions named `_record` and `record`, but those write
  the push log, not doctor records.
- Rows that stay quiet are unchanged: ok and off rows have no sentence, and their old fix
  stays as it was. That covers secrets' empty list (`off`, still `moxi config set secrets
  private_names.words --add NAME`), its personal-data extra being absent (`off`, still
  `moxi install secrets --with personal-data`), and publishing's ok rows: left out of
  project add, full scan owed, and a repo that is clean or public with nothing wrong.
- `detail`, each row's name, state and order, and when a row warns or fails are unchanged.
- No page file changed, so this stage adds no render test. No switch, migration or deploy
  step.

### Row ledger

`R` is the repo's root as the row names it. `none` means the field is absent. In the
words, a command is shown as written. The row quotes it with `pasted_line` for this
system's shell.

**secrets** (`packages/secrets/src/moxi_secrets/doctor.py`)

| Row or case | Old remedy | Problem | Words | Command |
| --- | --- | --- | --- | --- |
| rules: sets.json will not load | `reinstall moxi-secrets` | Secrets' rule sets will not load, so no text can be scanned with them | Reinstall the moxi-secrets package so its rule files are whole again | none |
| rules: pinned upstream file unreadable | `reinstall moxi-secrets` | The pinned copy of the gitleaks rules cannot be read, so the rule sets cannot be checked against it | the same | none |
| rules: pin differs from the upstream bytes | `reinstall moxi-secrets` | The rule sets do not match the gitleaks rules they were built from | the same | none |
| rules: one rule dropped | none | A rule is left out of this release's sets, so no scan runs it | none | none |
| rules: several dropped | none | Some rules are left out of this release's sets, so no scan runs them | none | none |
| engine fail, a wheel fits, google-re2 not installed | `moxi install secrets --with re2` | The fallback engine's worker failed a test scan, so texts come back unscanned | Install the RE2 engine so secrets scans without the worker | `moxi install secrets --with re2` |
| engine fail, a wheel fits, google-re2 installed but will not import | `moxi install secrets --with re2` | the same | Reinstall google-re2, which is installed but will not import, so secrets scans without the worker | none |
| engine fail, no wheel fits | none | the same | Mend what stops the worker, as the detail says, then run the doctor again | none |
| engine warn, fallback where a wheel fits, google-re2 not installed | `moxi install secrets --with re2` | Secrets scans with the slower fallback engine, so large or unusual texts may go unscanned | Install the RE2 engine so every text is scanned | `moxi install secrets --with re2` |
| engine warn, google-re2 installed but will not import | `moxi install secrets --with re2` | the same | Reinstall google-re2, which is installed but will not import, so every text is scanned | none |
| private-names fail: the list will not load | `moxi config secrets check` | The private names list cannot be read, so no scan can look for private names | Check the secrets settings to see which entry is wrong, then correct it | `moxi config secrets check` |
| private-names warn: one short entry | `moxi config secrets` | A private names entry is under three characters, so it may match more than meant | See the secrets settings, then lengthen or remove each entry the detail names by its key and position | `moxi config secrets` |
| private-names warn: several short entries | `moxi config secrets` | Some private names entries are under three characters, so they may match more than meant | the same | the same |
| private-names warn: one empty entry | `moxi config secrets` | A private names entry is empty once trimmed, so it finds nothing | the same | the same |
| private-names warn: several empty entries | `moxi config secrets` | Some private names entries are empty once trimmed, so they find nothing | the same | the same |
| private-names warn: short and empty together | `moxi config secrets` | Private names entries under three characters may match more than meant, and empty ones find nothing | the same | the same |
| private-names-location warn | `move the config root outside every work tree with MOXI_SECRETS_CONFIG_HOME or MOXI_HOME, and move the file `moxi config secrets path` names there` | The secrets settings are inside a git work tree, where a repo could publish your private names | Move the config root outside every git work tree with MOXI_SECRETS_CONFIG_HOME or MOXI_HOME, then move the file moxi config secrets path names there | none |
| personal-data fail: installed but will not import | `moxi install secrets --with personal-data` | The python-stdnum library is installed but will not load, so the personal-data set cannot run | Reinstall python-stdnum by hand, since installing the personal-data extra again skips a library already installed | none |

**publishing** (`packages/publishing/src/moxi_publishing/doctor.py`)

| Row or case | Old remedy | Problem | Words | Command |
| --- | --- | --- | --- | --- |
| repos: repo's index unreadable | none | Publishing cannot read repo's list of repos, so it checks none of them | See why in repo's own rows of the doctor | none |
| repo: its git config unreadable (`flag.Failure`) | none | Publishing cannot read this repo's git config, so it cannot tell which guards run here | Check that git runs here and can read the repo's config, as the detail says | none |
| pieces without a flag, the push piece among them | `moxi publishing clean-history enable R, or moxi publishing enable R (or: moxi publishing disable R)` | The repo is marked neither clean nor public, so publishing's git hook pieces here refuse every commit and push (or `every push` when only the push piece is registered) | Mark the repo public, which the push piece needs, or remove publishing's pieces and the guards they keep with `moxi publishing disable R` | `moxi publishing enable R` |
| pieces without a flag, message or content only | the same | …refuse every commit | Keep a clean history here, which the pieces need, or mark the repo public with `moxi publishing enable R`, or remove publishing's pieces and the guards they keep with `moxi publishing disable R` | `moxi publishing clean-history enable R` |
| public: one piece switched off | `moxi repo git-hooks enable R <first off>` | The repo is marked public, but a git hook piece it needs is switched off | Turn that piece back on | `moxi repo git-hooks enable R <piece>` |
| public: several switched off | the same | The repo is marked public, but some git hook pieces it needs are switched off | Turn the first piece back on, then each other one the detail names the same way | `moxi repo git-hooks enable R <first piece>` |
| public: one piece missing | `moxi publishing enable R` | The repo is marked public, but a git hook piece it needs is missing | Enable publishing again, which registers the missing pieces | `moxi publishing enable R` |
| public: several missing | the same | The repo is marked public, but some git hook pieces it needs are missing | the same | the same |
| public: missing and switched off | `moxi publishing enable R` | The repo is marked public, but some of its git hook pieces are missing or switched off | Enable publishing again, which registers the missing pieces, then turn each piece still switched off back on with `moxi repo git-hooks enable R PIECE` | `moxi publishing enable R` |
| clean, not public: push piece registered | `moxi repo git-hooks remove R publishing/push (or: moxi publishing enable R)` | The push piece is registered, but the repo is not marked public, so it refuses every push | Remove the push piece and the guard it keeps, which only a public repo uses, or mark the repo public with `moxi publishing enable R` | `moxi repo git-hooks remove R publishing/push` |
| clean: pieces missing or switched off | `moxi publishing clean-history enable R`, or `git-hooks enable R <first off>` | The five public sentences, opening `The repo keeps a clean history` | The public words, opening `Turn clean history on again` for the missing case | `moxi publishing clean-history enable R`, or `git-hooks enable R <first off>` |
| word-required = true (fail) | `moxi publishing approval enable R --branch PATTERN, then moxi publishing enable R --set word-required=` | The push piece still holds a retired setting that makes it refuse every push | Ask for the word through push approval on each branch that needs it with `moxi publishing approval enable R --branch PATTERN`, then remove the retired setting with `moxi publishing enable R --set word-required=` | none |
| word-required, another value (warn) | `moxi publishing enable R --set word-required=` | The push piece still holds a retired setting that nothing reads | Remove the retired setting | `moxi publishing enable R --set word-required=` |
| standing: one bad pattern | `moxi publishing enable R --set 'standing-branch=ci/*' (or --set standing-branch= to remove it)` | A standing branch pattern is not valid, so the push piece refuses every push | Set the patterns again, each a fixed prefix the detail allows, as `moxi publishing enable R --set 'standing-branch=ci/*'` does for one, which replaces the list; or remove the setting, which stops pushes of main from waiting for CI, with `moxi publishing enable R --set standing-branch=` | none |
| standing: several bad patterns | the same | Some standing branch patterns are not valid, so the push piece refuses every push | the same | none |
| standing: GitHub repo unset | `moxi publishing enable R --github OWNER/REPO` | Standing branches are set, but not the repo's GitHub name, so no push of main waits for CI | Name the repo's GitHub repo with `moxi publishing enable R --github OWNER/REPO` | none |
| standing: no origin | `git -C R remote add origin git@github.com:<github>.git` | The repo has no origin remote, so no push of main waits for CI on a standing branch | Add the GitHub repo publishing names as the origin remote | `git -C R remote add origin git@github.com:<github>.git` |
| standing: no push URL reduces | `git -C R remote set-url --push origin git@github.com:<github>.git` | Origin does not push to the repo's GitHub repo, so no push of main waits for CI on a standing branch | Point origin's push URL at the GitHub repo publishing names | `git -C R remote set-url --push origin git@github.com:<github>.git` |
| interpreter unset | `moxi publishing enable R` (clean: `clean-history enable R`) | Publishing has no record of the Python its pieces run with, so it cannot check them | Enable publishing again, which records it (clean: Turn clean history on again, which records it) | `moxi publishing enable R` (clean: `moxi publishing clean-history enable R`) |
| hook commands run another interpreter, one | `moxi repo git-hooks refresh R, from that interpreter's environment; or, to take this one: <enable>` | A git hook command does not run the Python publishing recorded for its pieces | Enable publishing again to take the Python Moxi runs with now, or keep the recorded one by running `moxi repo git-hooks refresh R` from its environment (clean: Turn clean history on again …) | `moxi publishing enable R` (clean: `clean-history enable R`) |
| hook commands run another interpreter, several | the same | Some git hook commands do not run the Python publishing recorded for its pieces | the same | the same |
| later commit-msg hook, another drop key to keep | `moxi publishing enable R --set drop-trailer=… --set pass-trailer=…` (clean: `moxi repo git-hooks add R publishing/message --set …`) | A commit-msg hook of the repo's own runs after the pieces, which drop the Commit-Check line it may check | Stop dropping the Commit-Check line and let it pass, keeping the other trailers dropped | the same enable, or `git-hooks add`, as a list of words |
| later commit-msg hook, no other drop key anywhere | `name a key other than Commit-Check on drop-trailer, since a list with none reads as the seed: <enable> --set drop-trailer=KEY` | the same | Name a trailer other than Commit-Check for the message piece to drop, since a list with none reads as the seed, and let Commit-Check pass: `<enable> --set pass-trailer=Commit-Check --set drop-trailer=KEY` | none |
| committer is not secrets' author | `git -C R config user.<key> <author> (or set secrets' author.<key> to the repo's)` | The repo commits as someone other than secrets' author, so the push piece refuses no leftover key | Commit here as secrets' author, or set secrets' author.<key> to the repo's instead | `git -C R config user.<key> <author's value>` |
| GitHub repo unset (warn) | `moxi publishing enable R --github OWNER/REPO` | The repo's GitHub name is not set, so publishing cannot check its tags or its state on GitHub | Name the repo's GitHub repo with `moxi publishing enable R --github OWNER/REPO` | none |
| publishing.yml missing | `moxi publishing workflows write R, then commit it` | The repo lacks the workflow that has GitHub scan each push for what the pieces refuse | Write publishing's workflow files, which replaces any edit of yours in them, then commit them | `moxi publishing workflows write R` |
| workflow file unreadable | none | A GitHub workflow file publishing writes cannot be read, so publishing cannot check it | Make the workflow file the detail names readable | none |
| workflow file differs from its template | `moxi publishing workflows write R, then commit it` | A GitHub workflow file differs from the one publishing writes, so its checks may not run as meant | Write publishing's workflow files, which replaces any edit of yours in them, then commit them | `moxi publishing workflows write R` |
| private names: list empty | none (the detail names `moxi config secrets`) | Secrets' private names list is empty, so no private name is refused | Add your private names to the list with moxi config set secrets private_names.words --add NAME | none |
| private names: list unreadable | none | Secrets' private names list cannot be read, so the pieces refuse every commit | Check the secrets settings to see what is wrong, then correct it | `moxi config secrets check` |
| push log not writable | `make <dir> writable` | Publishing cannot write its push log, so the push piece refuses every push | Make `<dir>` writable | none |

The longest fixed sentence is the secrets pinned-copy line at 100 characters. The contract
rejects only those past 100, and it read every one of these.

### Coverage

Each warning and failure call has a test that asserts the sentence, the whole words and
the command, or that there is no command. These branches have no assertion of their own
text:

- `packages/publishing/src/moxi_publishing/doctor.py` line 407: one hook command that runs
  another interpreter, `A git hook command does not run the Python publishing recorded for
  its pieces`. A test asserts the plural, where all three events are wrong. Making
  exactly one event's command wrong needs a hand-edited hook in shim mode, which no test
  builds.
- `doctor.py` `_guards_problem` and `_guards_fix` for a clean repo with several pieces
  missing, several switched off, or some of each. The public repo's tests assert all five
  sentences, and the clean repo's tests assert one missing piece and one switched off.
  Both repos go through the same helper, with only the opening and the command changed.
- `doctor.py` `_later_hook_fix` with no other drop key in a clean repo that isn't public:
  the words carry `git-hooks add` in place of `enable`. Each half is asserted on its own.
- `doctor.py` `_unflagged_row` sentence `…refuse every commit and push`: asserted. With
  only the push piece registered, `…every push` is asserted too.

Every row in secrets is reached by a test. Secrets' tests also hold that no row's
problem, words, detail or command carries an entry of the private names list (`text_of`
now reads all five fields).

### What the checks of earlier row stages taught, as applied here

- **Words that fit every state that reaches the row.** The engine row's install command
  only fixes a google-re2 that isn't installed. `moxi install` passes over an extra whose
  distributions are installed (`extra_installed` reads metadata, not imports), so for a
  google-re2 that won't import the words say to reinstall it and there is no command.
  `_re2_installed` reads the distribution, and tests patch it to reach both states. For
  the missing-and-switched-off piece row, a test shows that `moxi publishing enable`
  registers the missing piece and leaves the switched-off ones off, which is what the
  words say. The `publishing.yml`-missing row's words name the replace, because the same
  write also replaces an edited `release.yml`.
- **Two faults behind one row.** Private-names entries that are too short and entries
  that are empty each have their own sentence, plus one for both together. Pieces that
  are missing, switched off, or both have three sentences. Pieces registered without a
  flag name what they refuse: commit, push, or both.
- **No command made by splitting a finished string.** The later-hook command is built
  as a list (`later_hook_command`). The test that applies the fix runs that list through
  `flag.enable` and asserts that the row's command is `pasted_line` of it. The old
  helper that parsed the fix string back with `shlex` is gone.
- **A path with a space and one with backslashes.**
  `test_a_path_with_a_space_or_backslashes_stays_one_word_of_each_command` runs
  `/home/you/my repo` and `C:\Users\you\my repo` through the switched-off piece's
  command, the unflagged row's command and words, the later-hook command, and the GitHub
  words.
- **No "that path" without a path.** The push-log words name the folder. The workflow
  words say "the workflow file the detail names".
- **No fault found by matching another file's phrase.** The once row on private names
  tells an unreadable list from an empty one by calling `private_names()` again, not by
  reading `flag._names_empty()`'s text.

## Decisions

The design's done line left no choice open. These are the calls made while applying the
sentence rules. None of them changes when a row warns or fails, and none forecloses a
later stage.

- **Reinstall by hand, no command (minor).** Secrets' rules rows used to say `reinstall
  moxi-secrets`. They now say to reinstall the package, with no command. `moxi install
  secrets` only runs setup again when the module is installed, and the remedy for damaged
  package files is the package manager, whose command depends on the platform. For the
  same reason, a google-re2 or python-stdnum that is installed but won't import now gets
  words and no command. The old command did nothing in that state. A person loses a
  `Copy` button that never fixed this.
- **The interpreter row's command (minor).** The old fix named `git-hooks refresh` first,
  "from that interpreter's environment". A pasted line can't run in another Python's
  environment, so the command is now the other way: enable again, which takes the Python
  Moxi runs with now. The words name the refresh as the alternative.
- **A value of the person's own (minor).** `OWNER/REPO`, `PATTERN`, `KEY`, `NAME` and an
  example pattern (`ci/*`, which replaces the whole list) are in the words, with no
  command. That covers the standing-pattern fail, both GitHub-unset rows, the no-other-key
  later hook, and the empty names list.
- **Two steps in order (minor).** The `word-required = true` fail puts both commands in
  the words with no command. Removing the setting alone would stop asking for the word
  before push approval asks for it, which leaves a guard off.
- **A remedy that removes a guard says so (minor).** `moxi publishing disable`, removing
  the push piece, and removing the standing-branch setting each say what they take away.
- **The author's value in the identity command (minor).** The command `git -C R config
  user.email <author>` holds secrets' `author.email` or `author.name`. That is the public
  identity the person commits as (settings: "never a hit"), not an entry of the private
  names list, so it stays in the command.
- **Dropped rules have no remedy (minor).** The warning is about the release's own rule
  sets, and a person can do nothing about it, so the row has a sentence and no fix, as
  before.

The worker-fail row where no wheel fits now gets words (mend what stops the worker), where
before it had no fix at all. That adds no restriction.

## Test runs

Linux, in this sandbox (4 cores), from the repository root, as user `checker`, with the
packages' own conftest fence. No `--basetemp`, one pytest run at a time, `-n 2`.

- Base `236aa49`, publishing default suite: 1374 passed, 1 skipped, in 71.8 s.
- At the slice's tree:
  - publishing default suite: 1388 passed, 1 skipped, in 69.7 s.
  - secrets default suite: 1069 passed, 2 skipped, in 23.8 s.
  - publishing slow, browser, build and live tiers (`-o addopts= -m "slow or browser or
    build or live"`): 10 passed, in 91.8 s.
  - secrets, the same tiers: 54 passed, 3 skipped, in 77.2 s.
  - Neither package has browser tests, so there is no Chromium run to make.
- After the suites, one test was added to `test_clean.py` (the later hook in a clean
  repo) with no source change. `test_doctor.py` and `test_clean.py` together passed 79 of
  79, five times in a row under `-n 2`.
- Secrets' engine tests, which start and time out a worker process, passed 14 of 14 five
  times in a row under `-n 2`.
- `moxi-dev check --only names` on both packages: passed (exit 0). Ruff on the touched
  files: passed.
- `moxi-dev check --only lint packages/publishing packages/secrets`: `packages: secrets,
  publishing | sync pass | lint pass | exit 0`. Import contracts: 4 kept, 0 broken.
  Deptry found no issue.
- `moxi-dev check --static`: see below.

`moxi-dev check --static`, run from the repository root on the committed tip. It takes no
`--base`, and it measures from `main`, which here is the old GitHub main `1395e2aa`.
For the run, the local `main` ref was pointed at the base `236aa49`, then put back
(local only, never pushed). It printed `commit 26137832b3ab | packages: none | lock not
run | tags pass | refs pass | names pass | ruff pass | release pass | pronouns pass |
machine pass | times pass | reads pass | ... | starts pass | ... | total 209.3s | exit
0`. The operating-system classifier note for slots and the "unread" reads notes fail
nothing.

Nothing was red at the base or at the tip.

### Native test files

- `packages/publishing/tests/test_doctor.py`
- `packages/publishing/tests/test_clean.py`
- `packages/secrets/tests/test_doctor.py`

### Native commands still owed

Windows and macOS have not run these. Run each package's line from the repository root
of an isolated checkout. On Windows, `$timebound` is Git for Windows'
`usr/bin/timeout.exe`.

```powershell
$env:PYTHON_KEYRING_BACKEND = 'keyring.backends.null.Keyring'
Remove-Item Env:MOXI_USAGE_STATE_HOME -ErrorAction SilentlyContinue
Remove-Item Env:CLAUDE_CONFIG_DIR -ErrorAction SilentlyContinue
& $timebound -s INT -k 30 300 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/publishing/tests/test_doctor.py packages/publishing/tests/test_clean.py
& $timebound -s INT -k 30 300 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/secrets/tests/test_doctor.py
```

```sh
env -u MOXI_USAGE_STATE_HOME -u CLAUDE_CONFIG_DIR PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring timeout -s INT -k 30 300 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/publishing/tests/test_doctor.py packages/publishing/tests/test_clean.py
env -u MOXI_USAGE_STATE_HOME -u CLAUDE_CONFIG_DIR PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring timeout -s INT -k 30 300 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/secrets/tests/test_doctor.py
```

### Deploy

No switch, migration or manual deploy step.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout. Size 735M
  (`du -sh`), 35,280 files outside `.git`. It was already cloned when the session
  started, so how long the clone took can't be told from here.
- **Files of the copy I read**, all in `notes/designs/doctor-words/`:
  - read whole: `cloud-prompt-b19.md`, `brief-b19-build-1.md`, `base-b19-1.md`,
    `note-b19.md` and `slices-b19.txt`;
  - compared with `note-b19.md`: `note-b19.md.bak-20261229`, by diff only;
  - in part: `design.md` (sections 1 to 9, and B19's stage entry), `b25-build.md` (its
    first 150 lines: the slice, the ledger, coverage, decisions, tests), and
    `lead-notes.md` (its headings, and the lines on loadout, B25, `{#shown-on}`,
    publishing and secrets);
  - searched for their findings only: `verify-b12-dw-b12-vb1.md`,
    `verify-b13-dw-b13-vb1.md` and `verify-b28-dw-b28-vb1.md`. Their kinds of fault are
    also listed in the note, and I checked my rows against that list.
  - not read: `facts.md`. The note gives both short lines from it word for word.
- **Files I was sent to that were not there:** none. The commission's module-shaping
  skill and the commit skill aren't here (see below), and those are skills, not notes.
- **What this session could not do that a builder on the lead's computer does:**
  - It ran no rounds command: no `claim`, `next`, `check`, `merge-target`, `switch` or
    `finish`. Main is not merged into the branch.
  - It had no mini-2 or mac-1, so the Windows and macOS runs are owed (commands above).
  - It had no Firefox, WebKit or render set. Neither package has browser tests or a page,
    so none is owed for this stage.
  - It had no `moxi repo rules`, so there is no Commit-Check line. The commits are in the
    repo's style, with no trailers, and their last line is `[skip ci]`.
  - It had no skills. In place of the commit skill and module-shaping, I followed
    CONTRIBUTING.md (changelog bullets at the top of `## Unreleased`, no version
    changes), and I followed how loadout's landed stage gave its short line. The only
    public surface added is `SHORT_SUMMARY` in both modules and `SHOWN_ON` in
    publishing, which the core has read since B2. One helper is new and public,
    `moxi_publishing.doctor.later_hook_command`, which a test uses. It stays in
    publishing, which uses it.
- **What I installed or worked around, with the time each cost:**
  - `native-tls` in `/etc/uv/uv.toml`, the user `checker`, uv and the CA bundle copied
    into place, the checkout given to `checker`, and `safe.directory`: about 1 minute.
  - tini from apt: about 1 minute, in the background while I read.
  - Chromium for Playwright: not needed, since there are no browser tests.
  - `moxi-dev check --static` refuses `--base` and measures from local `main`, which is
    older than the base. I pointed local `main` at the base for the run and put it back:
    about 1 minute, plus the run itself.
- **Times (UTC):**
  - first command: 15:08:41 on 2026-12-29;
  - slice pushed: 15:33;
  - last push: the report commit, right after 15:38.
  - Test and check runs took about 16 minutes of the roughly 30-minute wall time:
    - the base suite: 1.2 min;
    - the two default suites: 1.6 min;
    - the slow tiers: 2.8 min;
    - the repeats: 1 min;
    - names, twice: 2.6 min;
    - static and lint: 3.6 min;
    - focused runs while writing: about 3 min.
- **Tokens**, taken at 15:37:26 UTC from
  `/root/.claude/projects/-home-user/c7f9900b-4e52-517e-bfb8-31296e4fe606.jsonl`, the
  newest transcript, summed once per message id over its assistant records:
  - input_tokens 203;
  - cache_read_input_tokens 17,070,086;
  - cache_creation_input_tokens 219,747;
  - output_tokens 89,011;
  - 106 requests.

## Hand-in

state: done
left: none
owed: Windows and macOS runs of the three changed test files (the commands under "Native commands still owed"); the lead's cloud check, `moxi rounds check moxi/doctor-words B19 --wait`, and the finish after it
owed: Firefox and WebKit runs: none needed, since neither package has browser tests; no render set, since no page file changed

The slice is `26137832b3ab5e402d546c6330eaf371a8fba337` on `claude/cloud-build-dw-b19`,
from base `236aa494cafedd43f5c8199bbb1876299e8bec41`. Main is not merged. Both
packages' suites passed on Linux at the slice's tree, and so did their other tiers, the
names check, ruff and lint. This session ran no rounds command and does not finish.
