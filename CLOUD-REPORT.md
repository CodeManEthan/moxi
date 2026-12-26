effort: high

# The start count: the person's own instruction files

Start commit: `27a19ac9c8319b834662a35cd20faeccfe4affe7` (Merge branch 'own-sessions-start').
Branch: `claude/cloud-cost-b11-own-files`.

Nothing of this was in the start commit; all of it is built. No point was left out, and no
point stood against what the code does now.

## What was built, file by file

- `packages/turns/src/moxi_turns/own_files.py` (new): `OwnFile`, `OwnFiles`,
  `find_own_files(request, *, deadline)`, and the search for Claude Code 2.1.358, Codex
  0.172.0 and OpenCode 1.19.5 as the module text describes: Claude Code's managed file and
  `claudeMd` text, its own folder's `CLAUDE.md` and rules, the folders from the highest down
  (`CLAUDE.md`, `.claude/CLAUDE.md`, `.claude/rules`, `CLAUDE.local.md`, `AGENTS.md` by the
  `instructionFiles` option), frontmatter `paths`, comments, `@` imports four hops deep,
  approval, `claudeMdExcludes`, the switches, `--setting-sources`, added folders; Codex's
  own `AGENTS.override.md`/`AGENTS.md`, root markers, fallback names, the byte limit, the
  config layers and trust; OpenCode's own `AGENTS.md` or `~/.claude/CLAUDE.md`, the first
  name on the way up, every config place of `instructions`, each kind of entry and the
  switches. One part-by-part pattern matcher (`**`, `*`, `?`, `[...]`, `{a,b}`) serves the
  excludes and OpenCode's entries. Network-safe link following with `os.readlink` before
  each link is followed, `stat` before any open, the four bounds and the deadline, dedupe by
  `normcase(realpath)` plus `samefile` for case. A daemon-thread start and collect for
  `start_parts`.
- `packages/turns/src/moxi_turns/startcost.py`: `StartParts.own_files` and
  `StartCost.own_files` (last field), `as_dict()["own_files"]`; `start_parts` starts the
  search first and collects it under the same wait. The settings reading is split:
  `_settings_places` (by source; `_settings_files` keeps its list), `_settings_data` (one
  file's object), `_env_part`, and `_SettingsReads`, which reads each settings file once for
  both uses across the two threads; `claude_tool_search` goes through `_tool_search` with its
  own reads and answers as before. Module text names the new field.
- `packages/turns/src/moxi_turns/jsonc.py` (new): the JSON-with-comments reader, moved
  whole out of `acp/copilot.py` as `read_object`.
- `packages/turns/src/moxi_turns/acp/copilot.py`: imports `read_object` in place of its own
  `_jsonc`.
- `packages/turns/src/moxi_turns/module.py`: interface 17, with its comment.
- `packages/turns/src/moxi_turns/__init__.py`: `OwnFile`, `OwnFiles` in `_WHERE` and
  `__all__`; the module text shows `own_files` on `StartCost` and its fields.
- `packages/turns/README.md` ("The start count"): what the field holds, a table of the three
  tools, what isn't known, that no text is in it.
- `packages/turns/CHANGELOG.md`: one entry at the top of Unreleased.
- Tests: `tests/test_own_files.py` (new), `tests/test_start_cost.py`,
  `tests/test_contract.py`, `tests/test_doctor.py`.

Source files the text did not foresee: `jsonc.py`, because `acp/copilot.py` imports
`codex_hooks` and the ACP profiles at load, too heavy for the count's thread. `.refs-allow`
was not needed (the refs step passes).

## Tests added or changed

`tests/test_own_files.py` (new; every claim is new, so all are red at the start commit,
where the module doesn't exist):

- Claude Code: each place in order with its scope; a folder under the home lists Claude
  Code's own files once; managed drop-ins (later wins, hidden one not read, an exclude from
  one); `AGENTS.md` alone, beside a `CLAUDE.md` above, an empty `CLAUDE.local.md` or an
  excluded one, and beside only the person's own, the managed one and rules; the option's
  four values from managed, launch and user settings, and from the project's two files,
  which don't count; precedence managed over launch over user, the older plugin name, and
  `enabledPlugins` false.
- Rules: subfolders; `paths` as a string, quoted, a flow list, a block list; `paths: []`,
  nested `paths`, an unclosed frontmatter; other frontmatter taken out; a linked file and a
  linked folder with approval; a folder link that loops.
- Imports: relative, `~/`, `\ `, four hops and not the fifth, two files naming each other,
  one file by two ways, a code span, fenced code, a comment, an e-mail address, a missing
  one, a quoted one, one outside `cwd` (approval); none from a file for every project needs
  approval; an import of a linked rule inherits approval. Comments: each kind, by exact
  count, and a file of a comment alone is not listed.
- Excludes by path and pattern, unreadable patterns, managed text kept, imports of an
  excluded file not followed; through a link by either path.
- Each switch from `env`, a settings file and launch settings, and disagreeing answers not
  known; `--bare`, `--safe-mode`; each source left out (its files and its settings file
  unread); added folders from `add_dir` and `--add-dir` with and without the variable;
  `MEMORY.md` not listed.
- Codex: override first; blank override in its folder and in a project's; one file a folder
  from the root down; fallback names good and bad; markers default, changed, empty, and not
  from a project's file; no repository; a worktree; the limit cut inside a two-byte
  character, a later file cut and dropped, a blank file using nothing, limit 0, a limit of
  the wrong type; each of seven layers of the keys with the later winning; an untrusted
  project by the folder as given, its real path, the repository's top and a worktree's main
  checkout, and `trust_cwd`.
- OpenCode: each name alone up to the repository; the first name deciding over two folders;
  the home's `CLAUDE.md` with `CLAUDE_CONFIG_DIR` elsewhere, an empty and a full own
  `AGENTS.md`; no repository up to the root; each of ten config places with its scope; the
  last global config with the key and comments; each kind of entry (absolute pattern without
  dot names, `~/`, relative up the way, `**` with dot folders, an address with sockets
  refused, `{env:` and `{file:`); each Claude Code switch; the project config switch.
- Every tool: a broken config file and a folder in its place, not known and named; a file
  over the bound, a NUL byte, a folder in a file's place, a dangling link, a pipe (answer in
  under 10 s), a file without read rights; Codex's limit after a file of no size; too many
  folder entries (Claude Code rules, OpenCode pattern); a deadline already past; 1,000 files
  and 32 MiB as bounds; a folder that doesn't exist, an `env` without a home, settings of
  wrong types, and another tool.
- No text: a marked word in every file, setting, address and `env` value shows in no
  `repr`, `as_dict()` or log, and a snapshot of home and project is unchanged.
- Pure path functions through `ntpath` and `posixpath` on every system: network paths,
  imports, folder walks, slashes, Codex's bad names, `_within`; the matcher (each token,
  folding, unreadable patterns, two patterns built to run long, the brace bound); a real
  folder in another spelling where the disk ignores case (skipped here: Linux tells case
  apart).

`tests/test_start_cost.py` (added tests; nothing existing changed): own files stand outside
rows, total, `at_least`, room, `used_chars`, `later_chars`, `unlisted` and `reached` for each
tool, `off` and `reached=False` keep them, `as_dict()` is plain JSON; a second `start_cost`
opens, stats, lists or reads no link; any other tool is not known; a search still late at the
wait is not known; the settings files are read once for both uses.

`tests/test_contract.py`: the public-names test also asserts `OwnFile` and `OwnFiles` are
public and live in `own_files` (the claim that importing `moxi_turns` loads nothing else is
the same test, unchanged). `tests/test_doctor.py`: the pinned interface set now includes 17;
that is the one test whose claim changed.

## Suites run

- `packages/turns`, all 133 test files in 23 parts of up to six files, `-n 4`:
  7402 passed, 40 skipped, 0 failed; wall time 405 s.
- While building: `test_own_files.py` + `test_start_cost.py`: 246 passed, 1 skipped;
  `test_start_cost.py`, `test_contract.py`, `test_doctor.py`: 271 passed;
  `test_acp_copilot.py` with the first two: 286 passed.
- Timing tests, five runs under `-n 2` (the late search, the slow preview, the pipe, the
  past deadline, the matcher): 23 passed each time, 1.32 to 1.89 s.

## Checks

- `moxi-dev check --static`: exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads and starts pass (an
  earlier run found `folder` in my names, MX3; renamed, see Choices 20).
- `moxi-dev check --only lint`: exit 1, from one finding outside this work: deptry's `_wmi` DEP001 in
  `packages/moxi-dev/tests/test_kit.py:960`, known in this sandbox. Every turns step passes.

## The scan

`moxi publishing scan --ci --rev HEAD --from 27a19ac9c8319b834662a35cd20faeccfe4affe7 .`:
exit 0, no output (run over both commits, and again after this report was amended). My own
read of `git diff 27a19ac9c..HEAD` found no home path but the example ones (`/home/you`,
`C:\Users\you`), no machine or user name, no token and no key. Both commits are authored by
the session's own git identity.

## Choices (where the text left a reading open)

1. `instructionFiles = "managed-only"` read as: only the managed text is read (the managed
   `CLAUDE.md` and `claudeMd`); nothing of the person's or the folders'. Major in meaning,
   one branch in code; forecloses nothing.
2. A folder in a file's place and a dangling link are not there (not listed; Codex goes on
   to its next name). A pipe or device is there with no size. A `stat` error other than a
   missing path is "cannot be read". Minor.
3. Exclude patterns match names that start with a dot. Minor.
4. A relative import starts at the folder of the file as reached (a linked file's link
   folder), not its real folder. Minor.
5. An import needs approval when its real path is outside the real `cwd`, from any file of
   this folder, the folders above `cwd` included. Minor.
6. The managed `claudeMd` text has its comments taken out and its imports followed from the
   managed settings' folder; with several managed files holding one, the last by name wins.
   Drop-ins are read after the base, by name, later winning. Minor.
7. The launch's `settings` and `--settings`: text that starts with `{` is JSON, else a path
   from the real `cwd` (`~/` the home); a missing one is absent, an unreadable one not known.
   Minor.
8. The switches compare answers by truth (`1` and `true` agree). A disagreement on
   `CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD` is a gap and lists no added folder. Minor.
9. `--setting-sources`: the last one given counts; managed and launch settings are always
   read; a source left out also takes its files out of the `AGENTS.md` check. Minor.
10. The home folder's `.claude` is Claude Code's own folder: on the walk up its
    `CLAUDE.md` and rules are the person's files, so `--setting-sources` without `user`
    leaves them out too. Minor.
11. In the default mode a folder's `AGENTS.md` goes after its other files, as in
    `claude-md-and-agents-md`. Minor.
12. Rules end in `.md` (case kept) and sort by their path under the rules folder; `paths`
    counts only as a top-level `paths:` line; `[]`, `""` or nothing is no pattern. Minor.
13. Codex: a project file that can't be measured stops the walk with a gap, since the rest
    of the limit is unknown; a file over 4 MiB has no size though Codex reads only the
    limit's bytes of it. Project files are not trimmed; the global one is. Minor.
14. Codex: a `-c` that isn't `key=value` is passed over; a value that isn't TOML is a
    string; a profile name with a separator is passed over; the `projects` keys are compared
    as given strings. Minor.
15. OpenCode: entries from `OPENCODE_CONFIG_CONTENT` and the launch's `instruction_files`
    come from no file, so they are `this-folder`. Both `opencode.json` and `opencode.jsonc`
    are read in the administrator's folder. Folder configs are read from the top down; the
    instruction files of the way up from `cwd` up. Switch values are matched without case.
    Minor.
16. Network: `\\.\UNC\` is a share too; `\\?\C:` and other `\\.\` paths are not; on other
    systems only `//server/...`, `/net` and `/Network`, with case. Minor.
17. Every listed file counts towards the 1,000, one without a size too; the 32 MiB counts
    instruction files; a config file has its own bound (`SETTINGS_MAX_BYTES`). Minor.
18. The settings reader shared with `claude_tool_search` opens only a regular file: a pipe in
    a settings file's place now reads as unknown where the read would have waited on it.
    Every other answer of the tool search is unchanged. Minor.
19. The matcher is new in `own_files.py`: `guards/paths.py` matches one part at a time with
    `fnmatch`, with no `**` across parts, no braces and no refusal of an unclosed class.
    Brace alternatives stop at 64 (`BRACE_MAX`). Minor.
20. Names: CONTRIBUTING forbids `folder` in code names (MX3), so the scope constant is
    `THIS_DIR` (its value stays `this-folder`), the walks are `_dirs_down`/`_dirs_up` and the
    added-folders constant is `ADDED_DIRS_CLAUDE_MD_ENV`. `CLAUDE_CODE_SIMPLE`,
    `CLAUDE_CODE_SAFE_MODE` and `OPENCODE_CONFIG_CONTENT` come from their existing constants
    in `claude_host.py` and `acp/opencode.py`. `find_own_files` is not on the package root;
    only `OwnFile` and `OwnFiles` are. Minor.

## For the lead

- No deploy step: no config key, setting or store changes.
- `StartParts` and `StartCost` each have a new required last field; nothing outside
  `start_parts` and `start_cost` builds them in this repository.
- Not done here, as asked: a real start of each tool against a stand-in model, and the test
  files on Windows and macOS (the Windows paths are covered through `ntpath`; the
  case-insensitive disk test skips on Linux).

## One `as_dict()["own_files"]`, as printed

A made-up home and project under a temp folder (shown as `/tmp/own-example`), Claude Code:
a person's `CLAUDE.md`, a project `CLAUDE.md` with a comment and an import, a rule with
`paths` (not listed) and a pipe as `CLAUDE.local.md`.

```json
{
  "is_known": true,
  "reason": null,
  "files": [
    {
      "path": "/tmp/own-example/home/.claude/CLAUDE.md",
      "scope": "every-project",
      "chars": 16,
      "tokens": 5,
      "reason": null,
      "needs_approval": false
    },
    {
      "path": "/tmp/own-example/home/code/proj/CLAUDE.md",
      "scope": "this-folder",
      "chars": 30,
      "tokens": 10,
      "reason": null,
      "needs_approval": false
    },
    {
      "path": "/tmp/own-example/home/code/proj/docs/style.md",
      "scope": "this-folder",
      "chars": 400,
      "tokens": 100,
      "reason": null,
      "needs_approval": false
    },
    {
      "path": "/tmp/own-example/home/code/proj/CLAUDE.local.md",
      "scope": "this-folder",
      "chars": null,
      "tokens": null,
      "reason": "not a regular file",
      "needs_approval": false
    }
  ],
  "total_chars": 446,
  "total_tokens": 110,
  "at_least": true,
  "gaps": []
}
```
