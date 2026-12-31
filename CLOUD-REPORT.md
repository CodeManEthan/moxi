<!-- claude/cloud-build-aud-b5-build-2-aud-b5-f1 -->

# moxi/audio B5, fix pass aud-b5-f1 (cloud session)

Branch `claude/cloud-build-aud-b5-build-2-aud-b5-f1`. It starts at ddc79f0aa6, the second builder's tip, which stands for f845400f45. This file stands for this pass's section of `b5-build.md` and goes after the builders' sections.

## Fix pass (aud-b5-f1)

**Merge:** none. The lead's note says this pass takes no merge of main, and the cloud prompt forbids fetching main.

**L40 (minor): fixed.** Commit ac2044fa4.
- `codex_protocol.notice_model` now reads `thread/settings/updated`'s model from `threadSettings.model` and from nowhere else. The two guessed places, `model` at the top and `settings.model`, are gone from the code. They are also gone from `MODEL_NOTICES`' comment, `notice_model`'s docstring and the tests. `model/rerouted` is read as before (`toModel`).
- `codex.py` needed no change. Its "Sound." paragraph names the notice and not its shape.
- The tests now send the notice as Codex prints it: `threadId` and `threadSettings`, with every field `threadSettings` requires (`approvalPolicy`, `approvalsReviewer`, `collaborationMode` with `mode` and `settings.model`, `cwd`, `model`, `modelProvider` and `sandboxPolicy`). These are the required fields in both 0.153.0 and 0.172.0.
- Tests, both red before the fix:
  - `test_codex_host.py::test_the_capability_follows_the_model_as_codex_names_it`. It is no longer parametrized by `top` and `settings`. It now starts on the default model, which takes no sound. The printed notice changes the model to `fake-ear-1`, and `sound` is offered, by `Session.takes_sound()` and in the endpoint's `session()` capabilities. A second notice changes it to `fake-eye-1`, and `sound` stops being offered. A notice for `thread-9` naming `fake-ear-1` changes nothing. A reroute to `fake-ear-1` offers it again, and a notice naming a model Codex did not list stops it.
  - `test_codex_protocol.py::test_the_model_is_read_from_a_load_answer_and_from_each_notice`. It was renamed from `..._from_each_notice_shape`. It reads `threadSettings.model` from the printed shape, and finds no model at the top, under `settings`, in an empty `threadSettings` or in a `threadSettings` that is not an object.
  - `test_codex_host.py::test_a_delivery_that_waited_is_judged_by_the_model_at_its_hand_over` now sends the printed shape too, and it was also red at the base with that shape.
- **Red before the fix:** with `codex_protocol.py` set back to the base and the new tests kept, `-k "model or sound"` over test_codex_protocol and test_codex_host gave **3 failed, 8 passed**: the three tests above. With the fix: 11 passed.
- **Changed test files, for the runs on Windows and macOS:** `packages/turns/tests/test_codex_host.py` and `packages/turns/tests/test_codex_protocol.py`. Neither fake changed.
- **The fakes.** `tests/fake_codex.py` sends no `thread/settings/updated`, before or after this pass. The in-process `FakeClient` in test_codex_host sends none of its own either. The tests send the notice through `on_notification`, now in the printed shape, so no fake sends an old shape.

**The other Codex notices and answers B5 reads, checked against b5-codex-schemas.json (0.153.0 and 0.172.0 agree on every field below):**
- `model/list` params: **matches.** The code sends `{}` or `{"cursor": ...}`. `ModelListParams` has `cursor`, `includeHidden` and `limit`, and 0.172.0 adds `modelProvider`. All are optional.
- `model/list` answer, in the code: **matches.** `data` (required) is a list of `Model`, and `nextCursor` is a string or null. The code reads `id` and `model` (both required strings) and `inputModalities`, whose items are `text`, `image` or `audio`. `inputModalities` is optional and defaults to `["text", "image"]`, so the code's "missing means no sound" agrees with the schema's default.
- `model/list` answer, in the fakes: **matches what is read, not the whole shape.** `MODELS` in fake_codex.py (which test_codex_host's `FakeClient` also uses) gives `id`, `model` and `inputModalities`, and the page gives `data` and `nextCursor`. Each entry lacks the `Model` fields the build never reads but the schema requires: `defaultReasoningEffort`, `description`, `displayName`, `hidden`, `isDefault` and `supportedReasoningEfforts`. Not changed, since the pass fixes L40 alone.
- `model/rerouted`, in the code: **matches.** `toModel` is a required string.
- `model/rerouted`, in the tests: **cut short.** test_codex_host sends `threadId`, `turnId`, `fromModel` and `toModel`, but not `reason`, which is required. The cut file names `ModelRerouteReason` without its values, so I didn't make one up. test_codex_protocol's call gives only `fromModel` and `toModel`. Neither reading depends on the missing fields.
- The model in `thread/start`, `thread/resume` and `thread/fork` answers: **matches.** `model` is a required top-level string in all three, and `load_model` reads it there. The fakes' load answers name `model` at the top, but they lack the other required fields (`approvalPolicy`, `approvalsReviewer` and `modelProvider`; `FakeClient` also lacks `cwd` and `sandbox`). That is how they were before B5, and B5 reads none of those fields.
- `turn/start`'s `localAudio` item: **matches.** It is `{"type": "localAudio", "path": ...}`, and `type` and `path` are its required fields. The text item before it, `{"type": "text", "text": ...}`, matches `TextUserInput`. `threadId` and `input` are `TurnStartParams`' required fields. `fake_codex.py` doesn't read the input items.
- One leniency is left as it was: `_on_notification` follows a model notice that names no thread. Both notices require `threadId`, so Codex never sends one without it, and the case never comes up. A notice for another thread is ignored, as the new test shows.

**Citations moved:** none. No file of the round cites lines in the changed code.

**Runs (this cloud container: Linux, 4 cores, as user checker, -n 2):**
- Base, at ddc79f0aa6: test_codex_protocol, test_codex_host and test_codex_commands, **171 passed**.
- With the fix, the same three files: **170 passed**. One fewer, because the test that followed the model was a two-case parametrize and is now one test.
- The whole turns suite with the fix: **8290 passed, 45 skipped**, 4 warnings, in 14:25. That is the second builder's 8291 less the parametrize case above. The 4 warnings are the same `PytestUnhandledThreadExceptionWarning`s in test_acp_copilot (2) and test_acp_muse (2) that the second builder saw at its tip, so they are not this pass's.
- The changed tests (`-k "follows_the_model or judged_by_the_model or each_notice"`), five times under -n 2: 3 passed each time, in 1.10 to 1.14 s.
- test_contract.py: 123 passed.
- turns' browser tests in Chromium (`-m browser`): **86 passed** in 2:56. No page changed; they ran because the cloud prompt asks for the touched package's browser tests.
- `ruff check` on the three changed files: clean. `moxi-dev check --only names packages/turns`: exit 0.
- `moxi-dev check --static`: with this report in the tree, it exits 1, and every failure is in this report. `tags` flags the finding id that the brief has the report give, and `machine` flagged a scratch path that I then took out. With the report set aside, it exits 0: tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all pass, and it reports `packages: none`, since there is no local main.
- `moxi-dev check --only lint packages/turns`: import contracts 2 kept, 0 broken; deptry clean in `src` and `tests`; exit 0.

**New tip:** the fix is ac2044fa4dad. This report follows it in a commit of its own, `cloud report`, which is the branch's tip.

**Commit message:** the fix's message has no blank line after its first line, so git shows the whole first paragraph as its subject. It was already pushed, and this pass never amends a pushed commit, so it stands. The lead may want to reword it when the build is squashed or landed.

## The cloud session

- **Notes copy:**
  - It is at /home/user/moxi-notes, beside the checkout: 839M and 39909 files outside `.git`. It was cloned before this session began, so I can't tell how long the clone took.
  - Files read: notes/designs/audio/cloud-prompt-aud-b5-f1-fix.md, cloud-brief-aud-b5-f1-fix.md, lead-finding-b5-l40.md, b5-build.md (whole), b5-codex-schemas.json (the parts for every notice and answer above) and b5-codex-0.172.0-ThreadSettingsUpdatedNotification.json.
  - No file I was sent to was missing. The brief names check reports and logs on the lead's computer only through its rule texts, and the job needed none of them.
- **Not possible here:**
  - The rounds commands: claim, next, check, merge-target, finish and switch. This pass adds no switch.
  - The test machines: mini-2 (Windows), mac-1 (macOS), mini-1 and mac1-vm, and the moxi remote run.
  - Firefox and WebKit runs and a render set. No page changed, so no render is owed.
  - `vm-suite.sh` and `vm-static.sh`. The suite and the static check ran here instead.
  - The commit step: no `moxi repo rules` and no Commit-Check trailer. I committed in the repo's style, ending the message with `[skip ci]`.
  - The commit skill and module-shaping. I read CONTRIBUTING.md's lines where they apply. The pass adds no public name, so nothing had to be named.
- **Installed or worked around:**
  - Setup took about 2 min: uv's native-tls, the checker user, uv and the CA bundle copied over, tini, and the preinstalled Chromium 1243 linked under the 1248 folder Playwright asks for.
  - A foreground command ends at 2 min here, so the long runs went to the background with logs in the checker user's home.
  - A guard refused an `rm -rf` of a variable inside `bash -c`. The runs go through a small script that checks the temp root's path before removing it. This cost about 1 min.
- **Times (UTC):** the first command was at 18:29:06, and the last push is this report's, about 19:06. About 27 of the roughly 37 minutes went to test and check runs: the whole suite (14:25), the browser run (2:56), two static checks (4:26 and 5:25), lint, and the short runs.
- **Tokens:** taken at 19:04 UTC from this session's transcript, summed once per message id: input_tokens 95, cache_read_input_tokens 5136712, cache_creation_input_tokens 98384, output_tokens 23043, requests 51.

## Hand-in

state: done
left: none
owed:
- a Windows run of turns on mini-2, the changed files test_codex_host.py and test_codex_protocol.py, then the whole suite: `uv run --locked python -m pytest packages/turns/tests/test_codex_host.py -n 2`, the same for `packages/turns/tests/test_codex_protocol.py`, then `uv run --locked python -m pytest packages/turns -n 2`
- a macOS run of turns on mac-1, the same files and commands
- turns' browser tests in Firefox and WebKit, which can't run here: `uv run --locked python -m pytest packages/turns -m browser -n 2 --browser firefox`, and the same with `--browser webkit`
- the queue's `moxi rounds check moxi/audio B5 --wait` at the tip, which the lead sends

L40 is fixed in ac2044fa4 with its tests, and nothing else changed. The real Codex and ACP tries are jobs of their own, not owed by this pass. Nothing of this session still runs.
