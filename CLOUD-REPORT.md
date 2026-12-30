# Fix pass (pbc-b1-f1): notes so far

Cloud session, first command 09:02:56 UTC. Base e6088e8e8 (the first builder's tip,
same files as 9cff496e24). No merge of main.

- L16: plan: `ui_render`'s render takes `fixed_text` (keyword, off by default); every
  render test of Moxi's own packages passes `fixed_text=True`.
- L17: plan: `FIXED_TEMP` becomes one path of exactly 100 characters.
- L18: the session tab's curve labels whole hours of the seeded calls' own times
  (`timeLabels` in packages/usage/web/src/opened-session.ts), so the labels move with the
  seed's phase within the hour, whatever the page clock reads. Plan: the seed and the
  shot's page clock both take one time, the start of the hour the module seeds in.

state: left (work in progress)
