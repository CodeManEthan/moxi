## Fix pass (hpf-b7-f1)

Scope: L1 of verify-b7-hpf-b7-vb1.md, nothing else. Nothing outside the scope was changed.

**What changed** (commit f77afb502, one file, comment only, no behaviour change):
- packages/launcher/src/moxi_launcher/presets.py, the comment at EMPTY_LIST_ROW: an empty
  `start_text_off` now reads "the launch itself leaves nothing out, over a list `[defaults]`
  gives. What its project leaves out stays out." in place of "nothing is off".
- Searched the package's other Python comments and docstrings (packages/launcher/src/moxi_launcher,
  for start_text_off, empty list, nothing is off / nothing off, every start text, leaves nothing
  out). No other place holds the old sentence: start_text.py's docstring already says `[]` brings
  none of the project's back; page.py:346 says only that an empty list is saved; start_text.py:13
  and OLD_TURNS describe a turns too old for the stamp, where every start text is indeed given.
  Nothing else changed.
- The two comments in packages/launcher/web/src/sheet-model.ts (lines 23 and 816) are left as
  they are, by the brief: they go on the list of small fixes. For the re-check: L1 fixed in
  presets.py, the rest listed.

**Runs** (all on the cloud sandbox, Linux, 4 cores, as user checker under tini):
- `uv run --locked python -m pytest -n 2 packages/launcher/tests/test_start_text_project.py`:
  31 passed in 3.34s. At the start (before the edit) as well: the edit is a comment.
- `uv run --locked moxi-dev check --only names packages/launcher`: exit 0.
- `uv run --locked moxi-dev check --only lint packages/launcher`: sync pass, lint pass, exit 0.
- `uv run --locked ruff check packages/launcher/src/moxi_launcher/presets.py`: All checks passed.
- No other run, by the brief's Done-when ("No other run"). No browser test was run: the change
  is a Python comment and touches no code the browser tier reaches.

**Decisions without a skill.** The commit message follows the repo's git log style (package:
subject, plain body), ending in [skip ci], with no trailers, as the cloud prompt asks in place
of `moxi repo rules`. CONTRIBUTING.md was not needed for naming: no name was added.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the moxi checkout; 752M, 36230 files (outside
  .git). Its clone time is not known (it was cloned before the session). Files read:
  notes/designs/home-project-form/cloud-prompt-hpf-b7-f1-fix.md (whole),
  cloud-brief-hpf-b7-f1-fix.md (whole), verify-b7-hpf-b7-vb1.md (the L1 finding and its
  verdict, by grep), b7-build.md (its line count only; the first builder's report was not
  needed for a comment fix). No file the brief or design names was missing for this pass; the
  comms messages the brief cites (fleet-lead comms:...) and the helper scripts under the lead's
  tmp folder are not here, and were not needed.
- Not done here that the lead's computer does: the moxi rounds commands (claim, check, finish,
  switch); vm-suite.sh / vm-static.sh on mac1-vm and runs on mini-2, mac-1, mini-1; the commit
  step's `moxi repo rules` and its trailers; the skills the commission names.
- Installed or worked around: /etc/uv/uv.toml native-tls, user checker, uv and CA bundle copies,
  tini from apt: about 7 seconds together. Playwright/Chromium was not set up (no browser run).
- Times (UTC, 2026-12-30): first command 04:46:48; code push 04:49:20; last push (this report)
  about 04:50. Test and check runs took about 1 min 30 s of the wall time (pytest 7 s, names
  check about 1 min, lint about 20 s).
- Token count, taken 04:49:25 UTC from /root/.claude/projects/-home-user/<session>.jsonl, once
  per message id: input_tokens 29, cache_read_input_tokens 773373,
  cache_creation_input_tokens 31328, output_tokens 4028, requests 15 (to that moment).

## Hand-in

owed: whole `moxi-dev check --static` on the lead's machine: `/home/jpluto/tmp/rl-checks/vm-static.sh`
owed: Windows and macOS runs of the file, if the lead wants them: `moxi remote run mini-2 uv run --locked python -m pytest -n 2 packages/launcher/tests/test_start_text_project.py` and the same on mac-1
left: the two sheet-model.ts comments (web/src/sheet-model.ts:23 and :816), on the list of small fixes by the brief

state: done
