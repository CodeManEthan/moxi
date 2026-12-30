# Cloud build report: OpenCode 2 host, stage B2 (in progress)

Branch claude/cloud-build-oc2-b2, base 6cc5d7c64daa3c56f8bf202347b7e057e603a6bd.

Early notes (pushed within 30 minutes of the first command, 23:12:55 UTC):

- Brief, base brief, note-b2.md, slices-b2.txt, design.md and lead-notes.md read.
- The notes copy is at /home/user/moxi-notes: 783M, 37920 files.
- Baseline: turns' OpenCode tests (-k opencode) running at the base in the background.
- S5 first step, from openapi-2.7.0.json: `GET /api/model` answers `data: [Model.Info]`, and
  `Model.Info.cost` is a list of `Model.Cost` (`input`, `output`, `cache.read`,
  `cache.write`, USD per million tokens, an optional context `tier`). So 2.x gives a
  model's price on the host's own server, when the list holds the model. What only a live
  server shows: whether the list fills after the start (it was empty right after it), and
  whether a free model reads as cost 0 or no cost entry.
