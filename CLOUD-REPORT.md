# Fix pass (voi-b1-f1)

Made in a cloud session on branch `claude/cloud-build-voi-b1-f1`, from the first
builder's tip 90c8b05ec5 (the files of 9c70145574 on the lead's computer). The fix is one
commit, 6cf372911241434672562e885be02cba1ff2ee31 `voice: keep a model another run
installed, and name a missing library`. Every run below was on the cloud machine: Linux
x86_64, 4 cores, Python 3.12, run as an unprivileged user with a scratch home.

**Merge:** none. The brief's note says this pass takes no merge of main, so main was
neither fetched nor merged. No finding's code was touched by anything but the fix.

## The findings

- **L3, fixed.** `download()` in `models.py` now calls `installed()` again as soon as it
  holds the lock. If the model is there by then, it says "The speech model parakeet is
  already installed in ..." and returns it: the opener is not called and the model's
  folder is not touched (no `_clear`, no `os.replace`). Test:
  `test_models.py::test_a_model_another_run_installed_while_this_one_asked_is_kept_as_it_is`.
  The other run puts the model in place while the person answers the question, which is
  after `ensure`'s first look and before the lock. The test then asserts that the
  recording opener was called 0 times, that the stand-in server saw no request, and that
  every file under the model's folder has the same bytes and change time. Without the
  fix it is red: the opener was called once.
- **L4, fixed.** `hear.library_present()` looks for `sherpa_onnx` with
  `importlib.util.find_spec`, which loads nothing. `cli._hear` asks it right after the
  file is read, and before the model is looked up, asked for or downloaded. If the
  library is missing, it prints one line and exits 3 (`moxi.exit.REFUSED`, the code the
  core gives "isn't installed" in `config._schema_of` and `install`). There is no
  traceback, no question and no download. The line is: "moxi voice: the speech library
  sherpa-onnx is missing from voice's environment, so nothing can be heard; reinstall
  voice to bring it back (install it: moxi install voice)". The command comes from the
  core's `moxi.cli.install_hint("voice")`, imported only on that path, the way
  `moxi_services.projects_link` uses it. Two tests:
  - `test_hear.py::test_hear_without_the_speech_library_names_the_reinstall_and_asks_nothing`
    hides the library (`sys.modules["sherpa_onnx"] = None`) and gives a yes. It asserts
    exit 3, exactly that one line, no question, no request and no model. Without the fix
    it is red: the run asked, downloaded, then raised `ModuleNotFoundError`.
  - `test_hear.py::test_importing_the_package_and_looking_for_the_library_loads_no_sherpa_onnx`
    runs a fresh interpreter that imports `moxi_voice`, `.api`, `.cli` and `.hear` and
    calls `library_present()`. It asserts that `sherpa_onnx` is not in `sys.modules`.
    Without the fix it is red, because there is no `library_present`.
- **L5, tests added.** These hold behaviour that already worked, so they pass at the base
  too, as the brief expects.
  - `test_models.py::test_a_second_download_while_one_runs_is_refused_and_sends_nothing`.
    A child process holds `models/.parakeet.lock` through `moxi.files.lock` and keeps it
    until its standard input closes. That works the same on Windows, macOS and Linux,
    with no signal and no kill. While it holds the lock, `models.download` raises
    `LockTimeout`, and `moxi voice models install` after a yes exits 75 with "another
    download of parakeet runs now". The server sees no request, and no model or leftover
    is there.
  - `test_models.py::test_an_archive_with_a_path_out_of_the_unpack_dir_is_refused_and_nothing_is_kept`.
    The test builds a tar.bz2 that holds the model's two files, then `../escaped.txt` and
    `../../escaped.txt`, and pins the row to its SHA-256 and size. The install exits 1
    with "could not be unpacked … outside the destination". Nothing appears in `models/`
    or in its parent, and nothing that `installed()` takes for a model, or any leftover,
    is kept. The two files that were unpacked before the bad path are cleared too.
- **L1, L2: no change** (no-action). One line for L2: decision 8 of the build report says
  `remove` takes the lock file. It doesn't: `.parakeet.lock` stays in `models/` until
  `--purge`.

No Citations rows moved. No switch, no deploy step and no question for the operator.

## Runs (cloud machine, Linux)

- The voice suite, `-n 2`, at the fix: 30 passed in 5.6 s. That is 25 before plus the
  5 new tests. The slow live test is deselected, as it should be. Run five times under
  `-n 2`, because the new tests use a socket and a child process: 30 passed each time
  (5.59, 5.53, 5.64, 5.63, 5.62 s). `tests/test_contract.py` is in that suite and passes.
- The new tests with the source of the base (fix stashed, tests kept): 3 failed, 27
  passed. Red were the test of the model another run installed, the hear test without
  the library and the import test. The lock and archive tests passed, as they should.
- Browser tests: voice has none. No other package was touched.
- `moxi-dev check --only names packages/voice`: exit 0. It first found two MX3 names in
  the new tests (a parameter `folder` and a test name with "folder"), which I renamed
  before the commit. `ruff check packages/voice`: pass. `moxi-dev check --only lint
  packages/voice`: sync pass, lint pass, exit 0.
- `moxi-dev check --static` at 6cf372911, with a local `main` pointed at the round's base
  f621d79 for its comparison (nothing fetched): refs, names, ruff, release, pronouns,
  times, reads and starts passed. tags and machine failed, but only on the first
  builder's CLOUD-REPORT.md: a stage tag on line 195 and a home path on line 253. This
  report replaces that file. Run again with this report in place (13:29 UTC), machine
  passed. tags still fails, on this file alone: its six hits are the finding ids, which
  the re-check reads this section by. No code, test or doc of the commit has a hit. This
  file is the cloud's hand-back and belongs in b1-build.md in the notes, not in the
  tree. It is no part of the fix, and the lead drops it before the finish.

## The cloud session

- The notes copy was at `/home/user/moxi-notes`, beside the moxi checkout: 834 MB and
  39,636 files outside its git folder. It was already cloned when the session started,
  so I can't tell how long the clone took. The files of it I read, all in
  `notes/designs/voice-package/`:
  - `cloud-prompt-voi-b1-f1-fix.md`
  - `cloud-brief-voi-b1-f1-fix.md`
  - `verify-b1-voi-b1-vb1.md`
  - `b1-build.md`

  No file I was sent to was missing. The vm-suite, vm-static and mini2-turn scripts the
  brief names are not here, as the prompt said.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch), since there
    is no round store here; no switch was needed.
  - the test machines: no mini-2, mac-1, mini-1 or mac1-vm, and no `moxi remote run`.
  - the commit step: no `moxi repo rules` and no Commit-Check trailer. I committed under
    this place's identity, with `[skip ci]` as the last line.
  - skills: no commit skill and no module-shaping skill. I read CONTRIBUTING.md's naming
    rules through `moxi-dev check --only names` and followed the package's own ways. The
    helper stays in voice (`hear.library_present`), and the reinstall line is the core's
    `install_hint`, used lazily as services uses it.
  - Firefox, WebKit and a render set, none of which this change needs.
- What I installed or worked around, and what each cost:
  - uv's `native-tls` in `/etc/uv/uv.toml`, the user `checker`, uv and the CA bundle
    copied over, `safe.directory` and tini from apt: about 1 min together.
  - Each `uv run` from a new environment rebuilt the workspace's packages: a few seconds
    each.
  - A local `main` at f621d79, so that `--static` could compare: under 1 min.
  - No Playwright link was needed, since no browser tests were run.
- Times (UTC): first command 13:09:35. The fix was pushed at 13:16:39, and the last push
  was this report's. About 16 of the roughly 21 minutes of wall time went to test and
  check runs, three `--static` runs of about 3.5 min each among them.
- My own token count, from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`, counted once per message id, at
  13:29:49 UTC): input_tokens 98, cache_read_input_tokens 5,352,500,
  cache_creation_input_tokens 108,457, output_tokens 24,334, requests 52.

## Hand-in

state: done
left: none
owed: Windows, the voice suite: `uv run --locked python -m pytest packages/voice/tests -n 2`
owed: macOS, the voice suite: `uv run --locked python -m pytest packages/voice/tests -n 2`
owed: Windows, the lock and archive tests on their own: `uv run --locked python -m pytest packages/voice/tests/test_models.py -n 2 -k "second_download or out_of_the_unpack_dir or another_run_installed"`
owed: the slow test with the real model, a job of its own on Linux, Windows and macOS: `MOXI_TEST_LIVE=1 uv run --locked python -m pytest packages/voice/tests/test_hear.py -m "slow and live"` (on Windows `$env:MOXI_TEST_LIVE = "1"` first)
owed: the scoped check in the cloud, by the lead or the queue: `moxi rounds check moxi/voice-package B1 --wait`

The three findings are fixed or tested in one commit, 6cf372911. Nothing is
uncommitted. The lead queues the finish.
