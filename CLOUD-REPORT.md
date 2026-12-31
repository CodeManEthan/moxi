# moxi/audio B5 build (turns-sound), cloud session

Branch `claude/cloud-build-aud-b5`, base f621d796121235551e8f5f9aa79fc283b11cc64b. This file stands for the brief's `b5-build.md`.

## S1: the protocol text and both ends of it

Commit 0bcea95078ace031507576bf6074b0cd8f966658.

What it built:
- `results.py`: the capability `sound` (sorted, between `shells` and `stale-agents`); two delivery refusals, `no-sound` and `sound-gone`; `SOUND_TYPE` (`audio/wav`); `check_sound(path)`, which reads the file's first 12 bytes and refuses a non-absolute path, a missing file, a folder, an empty file and anything that is not a WAV (`RIFF`…`WAVE`). Each refusal has its own sentence. The sentence names the path and never the file's content.
- `client.py`: `Session.deliver(..., sound=PATH)` checks the file first (a `ValueError`, nothing sent, no connection made). It then asks `takes_sound()`, which reads `session` anew. If `sound` is not offered it raises the `capability` error, and nothing is handed in, the text neither. `Session.capabilities` now reads the latest `session` answer's `capabilities` when it has them, and the hello's otherwise.
- `rpc.py`: the `sound` param needs `sound` as the session offers it now. The endpoint checks the file itself before it records anything (invalid params, with the sentence). `sound` beside `report` is invalid.
- `endpoint.py`: `deliver(sound=)` carries the path on the `Delivery`. A sound recorded where `can` lacks `sound` (only possible in-process) is refused early with `no-sound`. `session()` now carries `capabilities`, read live from the adapter's `can`.
- `harness.py`: `Delivery.sound`, plus the adapter's duty to judge the sound again at hand-over (`no-sound` or `sound-gone`). It also states that the file is never copied, moved or removed and that its content goes into no log.
- `contracts/socket-protocol.md`: the `sound` row (Claude Code, OpenCode: no; Codex: `model`; ACP columns: `agent`), the rule text, `deliver`'s `sound`, the two refusals, the -32602 cases and `session`'s `capabilities`.
- `tests/test_client.py`, with 13 new tests: `test_a_session_that_takes_sound_gets_the_path_beside_the_text`, `test_a_session_that_takes_no_sound_refuses_it_and_delivers_nothing`, `test_a_sound_file_that_fails_its_check_sends_nothing[missing|folder|empty|not-wav|cut-short]`, `test_a_bad_sound_file_is_checked_before_the_session_is_asked`, `test_an_older_endpoint_is_never_sent_a_sound_it_would_drop`, `test_the_endpoint_checks_the_file_itself_and_names_the_trouble`, `test_an_endpoint_whose_session_takes_none_refuses_the_param`, `test_what_the_session_takes_is_read_anew_before_each_sound`, `test_a_sound_recorded_where_the_session_takes_none_settles_no_sound`.
- `tests/test_contract.py` is not among fold-v4's 17 files. It pins the capability table and the optional `session` fields, so it takes the `sound` row (both tables) and `capabilities`. The repo's line says to update every test that pins a set the code keeps.

Tests, all in this cloud container (Linux, 4 cores, run as user checker, -n 2):
- Baseline at f621d79, whole turns suite: 8256 passed, 45 skipped (13:38).
- Whole turns suite with S1: 8269 passed, 45 skipped (13:33).
- After the last small change (adding `sound-gone`), these were run again: test_contract, test_client, test_wire and test_keep_sorted, 218 passed, 1 skipped.
- `ruff check packages/turns`: clean. `moxi-dev check --only names packages/turns`: clean. `--only refs` was clean before the last change; it was not run again after it.
- No browser test was touched or run: S1 changes no page.

Older and newer peers, when a sound file is asked for:
- **Newer client, older endpoint:** the older `session` answer has no `capabilities`, and its hello has no `sound`. The client raises the `capability` error and sends nothing. Without this check, an older endpoint would ignore the unknown param and deliver the text alone.
- **Older client, newer endpoint:** an older client never sends `sound`. It ignores the new `capabilities` field and goes on as today.

What the next slice must know:
- `can` is what offers `sound`. An adapter adds it to its own instance `can`: the class attribute stays without it, and test_contract checks the class attribute.
- In `submit`, the adapter judges the sound again and refuses `no-sound` or `sound-gone` before it starts a turn.

## S2 and S3: left

S2 (Codex) and S3 (ACP, README and CHANGELOG) were not committed: the session's context passed its mark after S1. Drafts of both were written and not run. They were in this container's scratch folder and are lost with it. Their design, so a fresh builder can start fast:
- **S2.** In `codex_protocol.py`: `start_params(thread, text, sound)` adds `{"type": "localAudio", "path": ...}` after the text, plus readers for `model/list` pages (`inputModalities` holding `audio`) and for the model a load answer names (`model`). It also reads the model a notice names: `model/rerouted`'s `toModel` and `thread/settings/updated`'s `model`. In `codex.py`, the load reads `model/list` (a Codex without it takes no sound and still loads), and `self.can` gets `sound` while the current model takes it, following those two notices. `_submit` refuses `no-sound` when the model at hand-over takes none. `fake_codex.py` gets `MODELS` (made-up `fake-ear-1` takes audio, `fake-eye-1` does not), plus `model/list` and `model` on its load answers. `FakeClient` in test_codex_host answers from the same list.
- **S3.** In `acp/host.py`, `_set_capabilities` adds `sound` when `agentCapabilities.promptCapabilities.audio` is true. `submit` reads the file then and appends `{"type": "audio", "mimeType": "audio/wav", "data": base64}` after the text blocks; a file it can't read refuses `sound-gone`. `fake_acp_agent.py` takes `FAKE_ACP_AUDIO` to say it takes sound and answers what it heard. The tests use a profile of a made-up name with no server-name check.
- **Protocol names.** I could not run Codex's own schema printer here: the rules start no harness. The names were read as strings from the 0.172.0 linux-x64 binary (npm `@openai/codex@0.172.0-linux-x64`): `localAudio`, `inputModalities`, `model/list`, `model/rerouted` (`fromModel`, `toModel`) and `thread/settings/updated`. The shape of `thread/settings/updated` (top-level `model`, or under `settings`) is a guess to check. The ACP `audio` block (`data`, `mimeType`) and `promptCapabilities.audio` come from ACP v1. No ACP schema is held in the repo.

## Decisions the design left open

- **The hello can't follow a model (a gap for the lead; medium weight).** `moxi.ipc` keeps one hello for the server's whole life, and a Codex host opens its endpoint before its app server names a model. So the hello can't say `sound` for Codex truly, and a model change can't show in it. I added an optional `capabilities` field to the `session` answer, read live. The client reads it before each sound, and the endpoint judges `sound` live as well. This forecloses nothing: if `moxi.ipc` later lets a server change its hello (a change in packages/moxi, outside this stage), the field can stay or go. voice B4 (`cancel` and `reply-stream` offered once the runner reports) has the same stale-hello issue.
- **No size limit (low).** Neither wire that carries the file has a cap in turns: Codex gets a path, its websocket runs with `max_size=None`, and ACP's stdio lines are unbounded. Following the note, I added none. A file too large for the harness is the harness's own refusal.
- **Two new refusal reasons (low).** `no-sound` covers a session that takes no sound at hand-over. `sound-gone` covers ACP finding the file gone when it reads it. Both are appended to the unmarked `DELIVERY_REFUSALS`. An older client never sees them, because it never sends `sound`.
- **File checks are invalid params (low).** A bad file is answered -32602 with its sentence, not a settled value: sent again unchanged, it gets the same answer, which is the contract's own rule for an error.
- **Overlap with voice B4.** I read the diff on claude/cloud-build-voi-b4-f1 (232645fb8). It touches the same files in other places. Our only shared list is `CAPABILITIES` (`reply-stream` against `sound`, different gaps). The capability table rows are in different gaps too. Both builds edit test_contract.py.

## The cloud session

- **Notes copy:** /home/user/moxi-notes, 837M, 39809 files. It was cloned before this session began, so I can't say how long the clone took. Files read: notes/designs/audio/cloud-prompt-b5.md, brief-b5-build-1.md, note-b5.md, base-b5-1.md, fold-v4.md (Files by stage), fold-v5.md, slices-b5.txt, and design.md sections 3 and 11–12. Not read: earlier stages' build reports and lead-notes.md (B5 is the first turns stage). No file I was sent to was missing.
- **Not possible here:** the moxi rounds commands (claim, next, check, merge-target, finish, switch); the test machines mini-2 (Windows), mac-1 (macOS) and the moxi remote run; the commit skill and `moxi repo rules` (I committed in the repo's style, with `[skip ci]`); the module-shaping skill (I read CONTRIBUTING.md instead and kept public names to `sound`, `capabilities`, `takes_sound`, `check_sound`, `SOUND_TYPE`).
- **Installed or worked around:**
  - uv native-tls, the checker user, copies of uv and the CA bundle, and tini: about 1 min.
  - Codex 0.172.0's npm tarball (174 MB), downloaded only to read its strings, never run: about 1 min.
  - A foreground command ends at 2 min here, so long runs went to the background with a log.
- **Times (UTC):** first command 15:55:25. Last push is the push of this report, about 16:35. About 30 of the roughly 40 minutes went to test and check runs (two whole-suite runs of about 14 min each).
- **Tokens,** taken 16:32 UTC from this session's transcript, summed once per message id: input_tokens 272, cache_read_input_tokens 26456550, cache_creation_input_tokens 244745, output_tokens 70295, requests 143.

## Hand-in

state: left
left: S2 (Codex: inputModalities, the capability following the model, localAudio; the fake Codex per model)
left: S3 (ACP: promptCapabilities.audio, the audio block; the fake ACP agent with and without it; README and CHANGELOG)
left: packages/turns/CHANGELOG.md and README.md entries (S3's), and `moxi-dev check --static` and `--only lint` before hand-in
owed:
- a Windows run of the turns suite on mini-2: `uv run --locked python -m pytest packages/turns -n 2`
- a macOS run of the turns suite on mac-1: `uv run --locked python -m pytest packages/turns -n 2`
- after S2 and S3, a real Codex session on a model that takes sound: launch it with turns' codex extra, check that `Session.takes_sound()` is True, `deliver("what do you hear?", sound=WAV)`, and read the answer
- after S3, a real ACP agent that sets promptCapabilities.audio: the same steps
- confirm `thread/settings/updated`'s shape with `codex app-server generate-json-schema` (0.172.0)

S1 is built and committed in 0bcea9507, and its tests are green. No file of S2 or S3 is in the tree. A fresh builder starts S2 from this branch's tip with the design above. Nothing else of this session runs.
