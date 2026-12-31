# moxi/audio B5 build, second cloud session (aud-b5-build-2)

Branch `claude/cloud-build-aud-b5-build-2`, started from 3026c1478d (the first builder's tip). Slices S2 (Codex) and S3 (ACP, README, CHANGELOG).

Notes so far: sandbox set up; base run of test_codex_protocol, test_codex_host and test_acp_host at 3026c1478d: 137 passed. Codex 0.172.0's npm binary read for its strings (never run): `ThreadSettingsUpdatedNotification` has 2 fields (thread id and, it seems, `settings`); the model's place in it stays unproven, so the reader will take both shapes.
