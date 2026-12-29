# Changelog

## Unreleased

- The Status line page keeps "Saved" after a Save. A preview asked just before the Save
  and answered after it no longer puts "The saved config changed since the page read
  it" in its place.

- The doctor gives different fixes for a render that cannot start and one that times
  out, and distinguishes unavailable modules from modules without a status line segment.

- Doctor warnings and failures describe the status line problem in plain words
  and give a fix. Commands that run as shown can be copied on their own.
  The Modules page has a short description of statusline.

- A first install sets Moxi's status line when Claude Code has none. It asks before
  previewing or replacing a line of your own. The install list shows whose line
  Claude Code uses and gives the command to change it. Switching keeps a place for
  any detected usage limits so installing usage makes them visible.

- The Status line page is drawn in ui's kit: a header with the title, a summary line of
  the items on the line and off and the page's sentence, Save and Discard at the header's
  right while the draft has changes, then Preview, The line, Options and Claude Code's
  status line, each a heading over one box. The line's box holds Row 1, Row 2 and Off as
  heading rows with their counts, an item a line. A problem is a failure notice, a saved
  answer carries the done mark and a warning the problem icon. The page root counts the
  first preview as a read out from when the page is placed until it is drawn, so a test's
  press never lands on an empty Preview.

## 0.1.3 (2026-12-24)

- Detection makes its throwaway repository through the core's git call (`moxi.git`). A
  `GIT_DIR` in your environment no longer makes it touch the repository that names.
- The page's sample draws a terminal's cyan in the theme's first chart colour, a blue, as
  the chart colours become blues, violets and a pink.

## 0.1.2 (2026-12-19)

- The module is as it was in 0.1.1, which never reached PyPI: one of its tests was out of
  date and stopped the release. The test is fixed.

## 0.1.1 (2026-12-18)

- Status-line detection takes Claude Code's home-variable name from the core harness
  table when it sanitizes the test script's environment. The sandboxed environment is
  unchanged.


- `moxi statusline status` shows when the saved line was kept in the core's time
  settings, `time.zone` and `time.clock` (`2026-11-08 7:12 PM`), not as the stored UTC
  stamp. `--json` and the stored file keep the stamp. Needs `moxi>=0.1.13`.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- The `effort` field falls back to the `CLAUDE_EFFORT` environment variable, trimmed,
  when Claude Code's input names no effort or a blank one. The input still wins when it
  names one.

The first version.

- `moxi-statusline-render`, the command Claude Code runs for its status line: base fields
  from Claude's input (`dir`, `branch`, `model`, `effort`, `context`, `session`,
  `transcript`, `lines`, `cost`) and installed modules' segments, in the order `show`
  gives, on one or two rows. It runs under the core's render audit hook, so it writes,
  starts and connects nothing, and it exits 0 on every path. Flags `--show`, `--only`,
  `--config` and `--no-color`.
- Config keys `show`, `separator`, `color`, `dir.parts`, `context.warn_at` and
  `context.alert_at`, with a check that refuses an unknown item, more than one `row`, a
  `row` first or last, `warn_at` above `alert_at` and `dir.parts` under 1.
- Claude Code's `statusLine` setting: `moxi statusline use` switches it to Moxi's line,
  keeping the old line, and `moxi statusline restore [--force]` puts it back. Each write
  keeps a backup of `settings.json`, drops itself when the file changed since it was
  read, and keeps the file's mode, key order, indent and link.
- Setup keeps Moxi's line on this environment's render, and with no line asks once
  whether to use it, recording the answer. Uninstall puts the old line back, or removes
  Moxi's.
- Over a status line of your own, setup and `moxi statusline use` offer to run it once
  with marked test input, in a throwaway folder and home, to see which pieces it shows;
  then offer to switch to Moxi's line set up to show the same, or to keep yours and print
  the commands that add Moxi's pieces to it, each with its measured cost.
- The test run and `pieces`' measurements run a command as Claude Code runs a status
  line: `sh -c` on Linux and macOS; on Windows Git Bash (the file
  `CLAUDE_CODE_GIT_BASH_PATH` names when it exists and is named `bash.exe`, `sh.exe`,
  `bash` or `sh`, else Git for Windows' `bin\bash.exe` found from `git` on `PATH`), else
  `powershell.exe -NoProfile -NonInteractive -Command`, flags Claude Code's docs don't
  name. Under PowerShell `pieces` measures nothing and says its commands need Git Bash.
  The test run ends what the line left running once it exits on every system, through
  the core's `run(..., end_tree=True)`.
- The test run puts your own home in for a `~` or `$HOME` in the command quoted by the
  shell's rules where it sits (bare, in double quotes or in single quotes), so a home with
  a space or a quote in its name stays one word. Under PowerShell, whose own `$HOME` is
  your home, a `~` becomes `$HOME`.
- Moxi's line is written for the shell Claude Code runs it with: on Windows, under Git
  Bash with forward slashes and bash's quoting, since bash drops the backslashes of a bare
  Windows path and the line didn't run; under PowerShell as `& '<path>'`. The form written
  before still counts as Moxi's line, so the next switch rewrites it. `pieces`' commands
  use the Git Bash form. The doctor's `command` row warns when the line's form is for the
  other shell, as after Git for Windows is installed or removed, which breaks the line
  with no sign.
- On Windows the test run moves only `HOME`: `USERPROFILE`, `APPDATA` and `LOCALAPPDATA`
  stay your own, so a script that finds its home through them writes into your real
  profile during the run. The README and the module doc say so.
- `moxi statusline status [--json]`.
- `moxi statusline pieces` prints those commands, cache's timer first, with each one's
  measured time.
- `moxi statusline preview` renders a sample input and prints the line and its time.
- With the `ui` extra, a page in the browser UI shell: the line's items in Row 1, Row 2
  and Off lists, each with a switch and up and down buttons; the line's options; a
  preview rendered by the real command over a sample input, with its time; Save and
  Discard, so the config is written only on Save; and "Use Moxi's line" and "Put my old
  line back", disabled while changes are unsaved. The preview is asked for through
  moxi-ui's `readLater` once changes settle, so the page root's `data-reading` mark
  counts it from the change until its lines are drawn; the `ui` extra asks for moxi-ui
  0.2.8 or later.
- An install listener compiles the bytecode a render loads at every module's install.
- Doctor rows: the command Claude Code's setting names resolves, bytecode for what a
  render loads, one sample render against the budget, `show` items with nothing behind
  them, and installed modules named like a base field.
