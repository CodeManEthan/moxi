## Fix pass (dw-b14-f1)

Base: `36d6b124d2` (the first builder's tip; the same files as `5589310671` on the lead's computer). No merge of main, as the lead's note says. Code commit: `27f7e389370e`.

- **L1 (fixed):** `_export_fault` in `packages/memory/src/moxi_memory/doctor.py` now counts the `_EXPORT_UNREAD` kind through `_count`, as its neighbours do. With one line the sentence and words read as before ("Git could not say where an export pushes to, so whether that is safe is unknown"; "Check that origin of the export folder the detail names is not the project's own repo before you push"). With several it says "Git could not say where some exports push to, so whether that is safe is unknown" and "Check that origin of each export folder the detail names is not the project's own repo before you push". The detail, state, row name, order, short lines and timer words are unchanged.
  - Test: `packages/memory/tests/test_doctor.py::test_the_export_row_counts_what_git_could_not_say[1]` and `[2]`. Each one builds the row with one unread line or with two, then checks the row's words and the fault's sentence and words. `[2]` fails without the fix and `[1]` passes without it, as it should, since the single-line text stays. There was no earlier single-line test of this kind, so the `[1]` case holds it now.
  - A note on the sentence. An unread line only comes up when repo isn't linked: with repo linked, anything git couldn't say holds the push instead. So the row always has the no-repo fault beside it, and it shows the `several` sentence. The kind's own sentence is read through `_export_fault` directly, and its words through the row.
- L2 to L5 and M1 to M4 stand as built, as the lead's note says.
- Citations moved: none.
- Switches: none.
- New tip: the `cloud report` commit after `27f7e389370e` on `claude/cloud-build-dw-b14-build-2-dw-b14-f1`.

Runs (all here, a 4-core Linux cloud sandbox, at -n 2 at most):
- memory's whole suite, with `tests/test_contract.py`: 2233 passed, 9 skipped, in 234 s.
- New test without the fix: 1 failed (`[2]`), 1 passed. With the fix: both passed.
- memory has no browser tests (none of its test files carries a browser mark), so no `-m browser` run was owed.
- `moxi-dev check --only names packages/memory`: exit 0. `ruff check` on both touched files: passed.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all pass).
- `moxi-dev check --only lint`: exit 1. The one failure is in moxi-dev's tests: `tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing`. This pass didn't touch that file, and it is the same at the base, since the diff from the base holds only memory's two files. memory's own import rules and deptry pass. I didn't fix it: it is outside the scope.

## The cloud session

- The notes copy was at `/home/user/moxi-notes`: 764M, 36,803 files outside `.git`. I couldn't tell how long its clone took, because it was there before my first command. From it I read `notes/designs/doctor-words/cloud-prompt-dw-b14-f1-fix.md`, `cloud-brief-dw-b14-f1-fix.md` and `verify-b14-dw-b14-vb1.md`, all in full, plus a listing of the folder. No file I was sent to was missing. I didn't read `b14-build.md`: the check report and the lead's note pin L1 down fully, and this report replaces that file's section here.
- What this session couldn't do:
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - the test machines (mini-2, mac-1, mini-1, mac1-vm) and `vm-suite.sh` and `vm-static.sh`;
  - the commit step's `moxi repo rules` and its Commit-Check trailer;
  - the skills (commit, module-shaping). In their place I read CONTRIBUTING.md's ways through the repo's commit style and the brief's lines: one fix, one test, the neighbours' helper.
- What I installed or worked around: the uv `native-tls` setting, the `checker` user, uv and the CA bundle copied, and `tini`, together about 1 minute. Chromium wasn't needed, since memory has no browser tests. Two runs went past the tool's 2-minute window and were moved to the background by the harness; I waited for each to finish.
- Times (UTC): first command 11:26:26; code push 11:36:18; last push is the report's, at about 11:42. Test and check runs took about 9 of the roughly 16 minutes.
- Tokens, taken at 11:41:20 UTC: input 55; cache read 1,864,795; cache creation 49,705; output 7,655; 29 requests.

## Hand-in

state: done
left: none
owed: memory's plain suite on Windows: `moxi remote run mini-2 -- uv run --locked python -m pytest packages/memory/tests -n 2`
owed: memory's plain suite on macOS: `moxi remote run mac-1 -- uv run --locked python -m pytest packages/memory/tests -n 2`
owed: the lead's `moxi rounds check moxi/doctor-words B14 --wait` and the finish

L1 is fixed with its test. The fix touches only memory's `doctor.py` and `test_doctor.py`. memory has no browser, Firefox, WebKit or render tests, so none of those runs is owed. The moxi-dev lint red (`_wmi`) is there at the base too, and is the lead's to judge.
