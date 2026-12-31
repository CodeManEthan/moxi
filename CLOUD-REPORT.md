# Cloud build of moxi/audio B5 (turns-sound): notes so far

First command 15:55:25 UTC. Branch claude/cloud-build-aud-b5 at base f621d796121235551e8f5f9aa79fc283b11cc64b.

- Notes copy at /home/user/moxi-notes: 837M, 39809 files. Brief, base, note, fold-v4, fold-v5 and design sections 3 and 12 read.
- voice B4's newer branch is claude/cloud-build-voi-b4-f1 (232645fb8); its diff of packages/turns read.
- Found so far: the endpoint's hello is fixed when the endpoint opens (moxi.ipc keeps one Hello for the server), and a Codex host opens its endpoint before its app server names the model. A Codex session's `sound` can't follow the model through the hello alone; how this build handles it goes in the slice section.
- Baseline turns suite running.
