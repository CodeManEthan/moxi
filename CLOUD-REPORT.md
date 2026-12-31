# moxi/audio B5 build (turns-sound), second cloud session (aud-b5-build-2)

Branch `claude/cloud-build-aud-b5-build-2`. It starts from 3026c1478d, the first builder's tip, which stands for f129252dc6. The build's base is f621d796121235551e8f5f9aa79fc283b11cc64b. This file stands for this session's part of `b5-build.md` and goes after the first builder's sections. Its slices are S2 and S3. S1 is the first builder's, in 0bcea9507.

## S2: Codex: inputModalities, the capability following the model, localAudio

Commit 50febf76e.

What it built:
- `codex_protocol.py`:
  - `start_params(thread, text, sound=None)` puts `{"type": "localAudio", "path": ...}` after the text item.
  - `models_params(cursor)` and `model_page(result)` read one `model/list` page. For each model, by its `id` and by its `model`, they record whether it takes sound, which means `inputModalities` holds `audio`. A model that lacks the field takes none. A page of any other shape raises `ValueError`.
  - `load_model(answer)` reads the top-level `model` of a `thread/start`, `thread/resume` or `thread/fork` answer.
  - `notice_model(method, params)` reads the model a notice names: `model/rerouted`'s `toModel`, and `thread/settings/updated`'s `model`, whether it sits at the top level or under `settings`.
  - New constants: `AUDIO_MODALITY` and `MODEL_NOTICES`.
- `codex.py`:
  - Each load (`_connect`) reads `model/list` (`_read_models`, at most 20 pages) after the thread load's answer. A failed or unreadable list leaves an empty map: the session takes no sound and still loads. A lost connection still fails the load, as before.
  - Before publication, under the lock, `_follow_model` stores the model the answer names. The instance's `can` is the class `can` plus `sound` while that model takes sound, and the class `can` otherwise. The class attribute stays without `sound`.
  - `_on_notification` follows `MODEL_NOTICES` that name this session's thread, or name no thread.
  - A clear follows the model its new thread's answer names. `_open_cleared` now returns it as a third value.
  - `_submit` judges a delivery's sound after the only-if-idle checks (`_sound_refusal`). It refuses `no-sound` when the model at hand-over takes none, and `sound-gone` when `check_sound` no longer passes the file. Otherwise `_start_turn` sends the path.
  - The module docstring has a "Sound." paragraph.
- `contracts/socket-protocol.md`: `sound-gone` now also covers Codex, which checks the file again at hand-over. The `deliver` text says so.
- `tests/fake_codex.py` (the process stub):
  - `MODELS` holds two made-up models: `fake-ear-1` takes `audio`, and `fake-eye-1` takes text and images.
  - `DEFAULT_MODEL` is `fake-eye-1`. A thread runs the model its load asked for, else the default.
  - `model/list` answers from `MODELS`. `FAKE_CODEX_NO_MODELS` plays an older Codex without `model/list`.
  - Every load answer names the thread's `model`.
- `tests/test_codex_host.py`: `FakeClient` answers `model/list` from the same `MODELS`, or from a test's `fake_models` (a list, a whole answer, or an error to raise). Its load answers name `fake_model`. `_host` takes `model=` and `models=`. New tests:
  - `test_a_model_that_takes_sound_gets_the_file_as_local_audio`
  - `test_a_model_that_takes_no_sound_refuses_it_and_starts_nothing`
  - `test_a_codex_that_says_nothing_of_sound_takes_none_and_works_as_before[no-model-list|no-modalities|unreadable]`
  - `test_the_capability_follows_the_model_as_codex_names_it[top|settings]`
  - `test_a_delivery_that_waited_is_judged_by_the_model_at_its_hand_over`
  - `test_a_sound_file_gone_at_its_hand_over_refuses_sound_gone`
- `tests/test_codex_protocol.py`: `test_a_turn_start_carries_the_sound_file_by_its_path_after_the_text`, `test_a_model_list_page_says_which_models_take_sound`, `test_the_model_is_read_from_a_load_answer_and_from_each_notice_shape`.
- `tests/test_codex_commands.py` (not among fold-v4's 17 files): `test_a_clear_follows_the_model_its_new_thread_names`. Its `clearing` fixture and `ClearClient` live there, and test_codex_commands already imports test_codex_host, so the test can't go the other way without a circular import.

The protocol names, checked against Codex 0.172.0 (npm `@openai/codex@0.172.0-linux-x64`). I read the binary's strings and never ran it:
- `localAudio`, `model/list`, `inputModalities`, `model/rerouted` with `fromModel` and `toModel`, and `thread/settings/updated` are all in the binary.
- `ThreadSettingsUpdatedNotification` is "struct … with 2 elements", and a `ThreadSettings` struct with 15 elements stands beside it. So the model is most likely under `settings`, beside the thread id. The binary's field names are pooled, so this stays unproven. The reader takes both shapes, a test plays each, and the shape is under owed.
- A load answer's top-level `model` follows the answer shape the host already reads (top-level `sandbox` and `cwd`).

Tests, all in this cloud container (Linux, 4 cores, as user checker, -n 2):
- Base, at 3026c1478d: test_codex_protocol, test_codex_host and test_acp_host, 137 passed.
- S2's files, test_codex_protocol, test_codex_host and test_codex_commands: 171 passed.
- The whole turns suite with S2: **8282 passed, 45 skipped**, 4 warnings, in 14:27. The first builder's S1 run had 8269 passed; the difference is S2's 13 new tests.
  - The 4 warnings are `PytestUnhandledThreadExceptionWarning` ("readline of closed file" in `moxi-acp-reader`), from test_acp_copilot (2) and test_acp_muse (2).
  - S2 touches no ACP code, so they don't come from it. Whether they show at the base too was not run here.
- test_contract after the protocol text change: 123 passed.
- The new tests, five times under -n 2 (`-k "sound or model"`, 10 tests each): all passed. Four runs took about 3 s.
  - One run took 51 s by pytest's own figure. With `--durations`, four more runs showed each test under 0.4 s.
  - The same kind of slow run happened once in the ACP repeats below. That points at the session (worker start or the end of the session) rather than one test. Not mended.
- `ruff check packages/turns`: clean. `moxi-dev check --only names packages/turns`: exit 0.

What the next slice must know: an adapter offers `sound` in its own instance `can`, and judges the sound again in `submit` before a turn starts.

## S3: ACP, the audio block, README and CHANGELOG

Commit f39cce0f5.

What it built:
- `acp/host.py`:
  - `_takes_audio(agentCapabilities)` is true only when `promptCapabilities.audio` is `true`. `_set_capabilities` adds `sound` to the instance's `can` when it is.
  - In `submit`, after `entering` passes, `_audio_block` reads the file. It refuses `no-sound` when `can` lacks `sound`. It refuses `sound-gone` when `check_sound` fails or the read raises. Otherwise it gives `{"type": "audio", "mimeType": "audio/wav", "data": <base64>}`.
  - A refusal comes before any turn state changes, so the agent is sent nothing.
  - `_send_prompt(..., audio=)` appends the block after the text blocks. The block stays in `_blocks` for a busy retry of the same prompt, as the text does.
  - The content goes into no log, error or record.
- `tests/fake_acp_agent.py`:
  - `FAKE_ACP_AUDIO` sets `promptCapabilities.audio` in its `initialize` answer. `FAKE_ACP_NAME` sets the name it reports.
  - A prompt's `audio` blocks are answered `heard:<media type>:<bytes>` ahead of the text.
- `tests/test_acp_host.py`, new tests:
  - `test_an_agent_that_says_it_takes_sound_gets_the_files_content_as_audio` uses an agent named `an-agent-turns-never-heard-of` and a profile without a server-name check. It goes through `Session`. It checks the prompt's blocks, the agent's answer, that the file is unchanged, and that no file under the endpoint's folder holds the content.
  - `test_an_agent_that_says_nothing_of_sound_refuses_it_and_prompts_nothing`: the capability error from `Session`, and `no-sound` from the endpoint with the agent sent nothing.
  - `test_a_sound_file_gone_when_the_agent_is_prompted_refuses_sound_gone`
  - `test_only_an_audio_true_in_prompt_capabilities_offers_sound[...]`, six cases.
- `README.md`: a paragraph after the opening one, on `deliver(sound=)`, `takes_sound()`, what each kind of session does, the refusals, and that the file stays where it is. I placed it away from voice B4's README paragraph, which goes after the second paragraph.
- `CHANGELOG.md`: one entry under Unreleased for the whole stage (S1 to S3). voice B4 adds its entries at the same place, so whichever lands second takes both.

ACP names, checked against `@agentclientprotocol/sdk` 2.16.1, `schema/v1/schema.json`:
- `AgentCapabilities.promptCapabilities.audio` is a boolean that defaults to false.
- The `audio` ContentBlock's `AudioContent` is `{data: base64, mimeType}`, and the schema says it "requires the `audio` prompt capability when included in prompts".
- The repo holds no ACP schema of its own.

Tests (same container):
- test_acp_host: 33 passed. Then test_acp_host, test_keep_sorted, test_acp_at_names and test_contract: 187 passed.
- The whole turns suite with S2 and S3: **8291 passed, 45 skipped**, the same 4 warnings, in 14:34.
- The new ACP tests five times, then six more with `--durations`, under -n 2 (9 tests each): all passed. Ten runs took 1.4 to 2.3 s, and one took 58 s, as above.
- turns' browser tests in Chromium (`-m browser`, the preinstalled Chromium 1243 linked to the 1248 folder Playwright asks for): **86 passed** in 3:17. No page changed. They were run because the cloud prompt asks for the touched package's browser tests.
- `ruff check packages/turns` and `moxi-dev check --only names packages/turns`: clean.
- At the tip f39cce0f5:
  - `moxi-dev check --static` exits 0: tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all pass. It reports `packages: none`, since there is no local main to count from, and main was not fetched.
  - `moxi-dev check --only lint packages/turns`: import contracts 2 kept, 0 broken; deptry clean in `src` and `tests`; exit 0.

## Older and newer peers, when a sound file is asked for

These are as S1 left them; S2 and S3 change neither pair.
- **Newer client, older endpoint:** the older `session` answer has no `capabilities`, and its hello has no `sound`. The client raises the `capability` error and sends nothing.
- **Older client, newer endpoint:** the older client never sends `sound`, ignores `capabilities`, and goes on as today.
- **A Codex older than `model/list` or `inputModalities`:** no sound, and the session works as before. A test holds this.

## Decisions the design left open

- **Codex judges the file again at hand-over (low).** S1's protocol text gave `sound-gone` to ACP alone, which reads the content. Codex reads the file itself, later. Without a check, a file that vanished while the delivery waited would reach Codex as a dead path. A `check_sound` at hand-over refuses it `sound-gone` first. This forecloses nothing.
- **A reroute moves the capability (low).** `model/rerouted` names the model Codex moved the turn to, and the capability follows it until another notice or load. If a reroute holds for one turn only, the capability can read the rerouted model's answer until the next notice or load. That is the conservative way: no file is sent to a model that may not take it.
- **A model is known by `id` or `model` (low).** `model/list` gives both. A load answer names the model, which can be either, so either matches.
- **No includeHidden on `model/list` (low).** `includeHidden` is in the binary's strings, but its owner can't be told there. A model the list hides takes no sound here. Sending the param later would widen this without changing anything else.
- **The model list is read again at every load (low).** It is read once per accepted load, a reconnect included, and not refreshed between loads. A model added to the list while the session runs is heard at the next load.
- **The test for a clear's model sits in test_codex_commands.py (low),** an 18th file, for the reason given under S2.
- **No new size limit (low),** as S1 decided: Codex gets a path, and ACP's stdio lines are unbounded.

## The cloud session

- **Notes copy:**
  - It is at /home/user/moxi-notes, beside the checkout: 837M and 39808 files (by `git ls-files`, and the same by `find` outside `.git`). It was cloned before this session began, so I can't tell how long the clone took.
  - Files read: notes/designs/audio/cloud-prompt-aud-b5-build-2.md, cloud-brief-aud-b5-build-2.md, b5-build.md (whole), design.md (section 3 "Who can hear a file today" and "B5 in one paragraph"), fold-v4.md ("Files by stage" and the B6 to sources text after it), and lead-notes.md (its B5 lines, including "b5-live-capabilities").
  - No file I was sent to was missing.
- **Not possible here:**
  - The rounds commands: claim, next, check, merge-target, finish and switch. No switch was added in this stage.
  - The test machines: mini-2 (Windows), mac-1 (macOS) and the moxi remote run.
  - Firefox and WebKit runs, and a render set. No page changed, so no render is owed.
  - The commit step: I couldn't run `moxi repo rules` or add a Commit-Check trailer. I committed in the repo's style, ending each message with `[skip ci]`.
  - The module-shaping and commit skills. Instead I read CONTRIBUTING.md's naming rules and the first builder's choices. The new public names are protocol helpers in `codex_protocol` (`AUDIO_MODALITY`, `MODEL_NOTICES`, `models_params`, `model_page`, `load_model`, `notice_model`). Nothing new is in `moxi_turns`' own `__all__`.
- **Installed or worked around:**
  - Setup took about 2 min: uv's native-tls, the checker user, uv and the CA bundle copied over, tini, and the Chromium link for Playwright.
  - Downloading Codex 0.172.0's npm tarball (174 MB) and reading its strings took about 1 min.
  - Fetching `@agentclientprotocol/sdk`'s tarball and reading its schema took under 1 min.
  - A foreground command ends at 2 min here, so the long runs went to the background with logs under /home/checker, and I waited on them.
- **Times (UTC):** the first command was at 16:48:04, and the last push is this report's, about 17:47. About 43 of the roughly 60 minutes went to test and check runs: two whole-suite runs of about 14.5 min each, the browser run (3:17), the static check (about 5 min), lint, and the short runs.
- **Tokens:** taken at 17:45 UTC from this session's transcript, summed once per message id: input_tokens 203, cache_read_input_tokens 16045468, cache_creation_input_tokens 182575, output_tokens 51827, requests 107.

## Hand-in

state: done
left: none
owed:
- a Windows run of the turns suite on mini-2, with the changed test files test_client.py, test_contract.py, test_codex_host.py, test_codex_protocol.py, test_codex_commands.py and test_acp_host.py (and the fakes fake_codex.py and fake_acp_agent.py): `uv run --locked python -m pytest packages/turns -n 2`
- a macOS run of the turns suite on mac-1, the same files: `uv run --locked python -m pytest packages/turns -n 2`
- turns' browser tests in Firefox and WebKit, which can't run here (Chromium passed): `uv run --locked python -m pytest packages/turns -m browser -n 2 --browser firefox` and the same with `--browser webkit`, or the repo's own way of choosing the browser
- the shape of `thread/settings/updated` (the model at the top level, or under `settings`), from Codex 0.172.0's own schema printer: `codex app-server generate-json-schema --out DIR`, then read `ThreadSettingsUpdatedNotification`. The reader takes both, so this proves the guess and changes no code unless the model is somewhere else
- a real Codex session on a model that takes sound: launch it with turns' `codex` extra, check that `Session.takes_sound()` is True, `deliver("what do you hear?", sound=WAV)`, and read the answer. Then switch to a model without `audio` in its `inputModalities` (`/model` in the window) and check that `takes_sound()` reads False and that a `deliver` with `sound` raises the `capability` error
- a real ACP agent that sets `promptCapabilities.audio`: the same steps. And one that doesn't: `takes_sound()` False, the `capability` error
- the queue's `moxi rounds check moxi/audio B5 --wait` at the tip, which the lead sends

All three slices of B5 are built and committed: S1 in 0bcea9507 (the first builder's), S2 in 50febf76e and S3 in f39cce0f5. After these come this session's notes and report commits. The README and CHANGELOG entries are in S3. `moxi-dev check --static` and `--only lint` pass at f39cce0f5. Nothing of this session is still running. The cloud prompt has the lead's computer make the Windows, macOS, Firefox, WebKit and live runs before the build lands.
