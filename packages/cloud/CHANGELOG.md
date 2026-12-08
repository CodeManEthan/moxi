# Changelog

## Unreleased

The first version.

- `moxi cloud script [--env]` prints the setup script and the environment variable lines
  for a Claude Code cloud environment, the same for every project.
- `moxi cloud setup`, inside a cloud session, places loadout, names the data repos still
  to attach, and hands the project's memory export to memory. It is safe to run again.
- `moxi cloud start [KEY] [--task TEXT] [--open | --cli]` checks the loadout folder is
  current on GitHub, has memory export the project, and prints the session link. With
  `--cli` it runs `claude --cloud` instead: on your own terminal when you are at one and
  no agent session started the run, else on a private terminal that stops at Claude
  Code's folder trust question and at `cli_wait_s`.
- Interface 1, `moxi_cloud.api`, gives the start as data: `start(...) -> Started`.
- `moxi doctor cloud` checks the settings and repos rows, the loadout folder and its
  push, notes, memory's export folders, what `start --cli` needs here, and
  `install_from`.
