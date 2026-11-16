# Changelog

## Unreleased

- The doctor's `project:<key>` rows, `off` while projects is not installed, now say so
  in a field of their own: `moxi doctor --json` writes `"needs": "projects"` on them.
  With a projects that is installed but won't load they carry none. Their words are
  unchanged. services needs moxi 0.1.10 or later.

- The `adopted` switch table carries page fields, which `moxi config services show
  --json` prints and the settings page draws: a plain label and a line. services needs
  moxi 0.1.9 or later.

## 0.1.2 (2026-11-08)

- `moxi services watch --every` is now `--every-s`, with no alias.
- The process fields `uptime_seconds` and `cpu_seconds` are now `uptime_s` and `cpu_s`.

The first public release.

- One list of every daemon and timer on the machine: each installed module's, commands
  you add, and units already on the system that you adopt, each with one verdict, and
  `moxi services list`, `show`, `add`, `remove`, `start`, `stop`, `restart`, `enable`,
  `disable` and `watch`.
- With the `ui` extra, a page in the browser UI shell and a block on its home; with the
  `projects` extra, rows filed under projects.
- services needs moxi 0.1.6 or later.
- The package metadata gains the README as its long description, keywords and
  classifiers, and the source distribution includes this file.
- The README gains install, dependency and license sections and a line on what Moxi is.
