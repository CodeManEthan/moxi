high

# Cloud report: launcher, what a launch takes by harness and target

`printenv CLAUDE_EFFORT` printed `high` (first line above).

Start commit: `28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f` (on `origin/ci/queue-28bfe4fa1e45-760`), branch
`claude/cloud-agy-b6-launcher-mode-traits`. Nothing of this was at the start commit: `linked` took no target,
no mode table took `links`, and every reader asked with no target. Built in full.

Note: this session's standing preferences ask to call a "Moxi startup tool" first; no such tool exists in this
session, so none was called.

## What was built, file by file

- `catalog.py`: `Mode.links` and the field in `MODE_FIELDS` (sorted); `_mode_tables` checks a mode's `links` as the
  file's (a list of distinct module names) and refuses an empty one, naming the mode's table; a harness with its
  own composer still takes only `compaction_off, words`. `linked(harness, target=None)`: the links of the mode
  that takes the target when it names its own, else the file's (also for None, a target no mode takes, a value
  that is no target). `launch_targets(harness)`: a plain harness's modes' targets, else every `target` value, in
  that row's order. `Row.offered/unoffered`, `Catalog.offered`, `offered`, `not_offered` take `target` and pass it
  on. The "some target" question, named on its own: `Row.taken_on` (the targets that take the row),
  `Row.untaken` (why none does; when a target's links name every module the row needs, that target's reason, so
  a missing module reads "needs X / install ..."), `Catalog.offered_somewhere` and `offered_somewhere`.
  `build_parser`/`parse`/`_refuse_unoffered` take a row some target takes. `offered_on` and `describe`: a row only
  some targets take is offered with `targets`; one every target takes is described as before. Docstrings updated.
- `presets.py`: `layered` settles the target from its layers (typed, preset, `[defaults]`, shipped; a left-out
  target is out of the layers first) before it lays rows, checks the preset and the typed rows on it, and takes
  `target` (lay for this target; the `target` row keeps the layers' value) and `some_target` (rows some target
  takes, preset checked as `check` does). `target_of(request)` (public, in `__all__`): the layers' target.
  `_check_preset`/`_row_problem` take `target`: the launch's, else the preset's own, else "some target".
  `_value_rules`, `_effective_roots` and `_bare_launch` use the launch's target (`_bare_target`: preset's, else
  `[defaults]`', else `terminal`).
- `compose/__init__.py`: `context` cuts the installed modules by `linked(harness, target)`; values with no target
  are a terminal launch.
- `compose/plain.py`: `not_carried(harness, name, target=None)`, `refuse_not_carried(..., target=None)` (same answer
  for every target), `launch_values(harness, values, target=None)`; `compose` passes the launch's target to both.
- `api.py`: `_unoffered_option` asks on the replayed launch's target.
- `pagehandlers.py`: `tokens` takes `target`; `launch_request` asks on the request's target (its own value, else
  `presets.target_of`), refuses a parsed row that target doesn't take, and lays for it; `request_of` uses
  `offered_somewhere`.
- `cli.py`: the catalog text puts the targets after the option (`--director on acp`); `_left_out` docstring.
- `README.md`, `CHANGELOG.md`: one paragraph, one bullet.
- Tests: `test_catalog_fields.py`, `test_presets.py`, `test_compose_env.py`, `test_launch.py`,
  `test_page_launch.py`, each in a block of its own (plus two one-line edits named below). No other file;
  `tests/launcher_plain_kit.py` unchanged (the toy's extra mode goes through `meta`; the second catalog patches
  `kit.META` in the test). `tests/test_traits.py` unchanged: no new `catalog.plain` site outside `catalog.py`.

Edits to existing test expectations: `test_catalog_fields.py`'s list of a mode table's fields now includes
`links` (allowed); `test_page_launch.py::test_the_presets_file_is_written_only_through_the_preset_api` pins the
`presets` names the page may reach: `target_of` added to its `readers` set (a pinned allowlist, per CONTRIBUTING's
rule on sets; not a behaviour expectation). See decision 10.

## Tests added and what each proves

On toy with an `acp` mode whose links add comms (`ACP_MODE`):
- `test_a_modes_links_replace_the_files_for_the_targets_it_takes`: `linked` per target, no target, a bad target
  (string and int) -> the file's; `launch_targets`; director offered on acp only, refused on slot in today's words.
- `test_the_parser_takes_a_row_some_target_takes`: `--director` with acp, slot or no target and `--identity` pass the
  parser; `--notes-dir` still refused in today's words.
- `test_a_row_no_target_takes_for_want_of_its_module_says_so`: reading 7, "director needs comms / install ...".
- `test_an_acp_launch_takes_a_row_its_modes_links_take` (director, identity): parser + resolver pass on acp.
- `test_a_slot_launch_is_refused_a_row_only_acp_takes_in_todays_words`: resolver refuses `--target slot --director`;
  `--identity` passes the resolver.
- `test_the_target_a_preset_or_defaults_sets_decides_the_rows` (preset, `[defaults]`): slot refuses, acp takes,
  typed target wins both ways.
- `test_with_no_target_anywhere_a_launch_is_a_terminal_one`: refused; a left-out target leaves `[defaults]`' acp.
- `test_a_presets_row_is_refused_on_a_target_that_doesnt_take_it`: preset with `target = "acp"` + director passes;
  `--target slot` refused (`BadPreset`, today's words).
- `test_presets_check_reads_a_row_on_the_target_the_preset_sets`: acp passes, slot fails, none passes while its
  terminal launch is refused; a bad target meets today's refusal.
- `test_a_save_checks_a_row_on_the_target_the_preset_sets`: the same through `presets.save` (`Unsaved`).
- `test_layered_lays_the_rows_some_target_takes_for_a_reader_that_launches_nothing`: `some_target=True` gives a
  preset's director with no target settled; `target=` lays for it while the row keeps the layers' value;
  `target_of`.
- `test_a_bare_launch_of_defaults_is_checked_on_the_target_they_set`: `[defaults]` bare launch on acp meets the
  relaunch rule (toy takes `recycle_at_limit` there); on none (terminal) and slot it doesn't take the row.
- `test_the_catalog_command_names_the_targets_that_take_a_row`: text `--director on acp`, JSON `targets: ["acp"]`,
  notes_dir in today's words, `_left_out` names notes_dir not director, `/api/catalog`'s field still marks director
  absent with today's note.
- `test_context_cuts_the_installed_modules_by_the_links_of_the_launchs_target`: comms kept for acp only.
- `test_a_preview_refuses_a_slot_launch_the_rows_its_target_doesnt_take` (test_launch): in `api.preview`, slot +
  director refused by the resolver, slot + identity by the plain composer, both in today's words; nothing written.
- `test_a_replayed_option_row_is_judged_on_the_replayed_launchs_target`: `keep_warm` kept on acp, dropped on slot.
- `test_a_page_launch_takes_a_row_its_own_target_takes`, `test_a_page_launch_reads_the_target_its_layers_set`
  (preset, `[defaults]`): `launch_request` passes on acp, refuses slot; request's own target wins.
- `test_a_launch_made_again_keeps_a_row_its_acp_launch_took`: `request_of` keeps director of an acp launch.

On the second catalog (terminal/slot mode links with comms, headless none):
- `test_without_a_modes_links_the_harness_and_its_targets_answer_alike`: offered on terminal/slot, headless refused
  in today's words, no target = the file's.
- `test_a_terminal_modes_links_reach_the_composer_and_the_headless_mode_keeps_the_files`: `compose.context` and
  `plain.launch_values` follow; no target = the file's.
- `test_the_harness_and_the_target_both_reach_the_answer_to_not_carried`: `plain.not_carried` replaced by one that
  says yes for toy on terminal and slot only: a named toy launch composes there, is refused headless; grok is
  refused everywhere.

Catalog check: `test_a_modes_links_are_checked_as_the_files_are` (empty, a non-module word, a repeat, a string:
each fails naming `[catalog.modes.one]`; the file's own `links = []` still loads),
`test_a_harness_with_its_own_composer_takes_no_links_in_a_mode`.

H1 in the suite: `test_a_target_whose_mode_names_no_links_answers_as_no_target` (every shipped harness): for each
target whose mode names no links of its own, `linked`, `offered`, every `unoffered`, `not_offered` and
`not_carried` equal the no-target answers, with every module and with none; the parser offers every row some target
takes (and exactly the no-target rows when no mode names links); `compose.context`'s modules equal the file's cut.
Written per target and skipping a target whose mode names links, so it stays true when one mode gets its own.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

- launcher, whole suite: `pytest -q -n 4` -> **10875 passed, 2 skipped, 0 failed, 270.6 s** (browser tests ran,
  with PLAYWRIGHT_BROWSERS_PATH pointing at a folder of symlinks named for build 1248 onto the installed 1243).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads all
  pass).
- `moxi-dev check --only lint`: launcher clean (contracts kept, deptry clean, `ruff check packages/launcher` clean);
  the run exits 1 on the known moxi-dev finding `tests/test_kit.py:868 DEP001 '_wmi'`, which is this sandbox's
  known one and not mine.
- No test I added waits on time, a process or a socket, so no five-times run applies.
- Failures during the work, all fixed: the mode-field list test (expected, updated), the page's presets-reader
  allowlist (updated), and my own early test slips (wrong row name, a preset refusal's `seat.s:` prefix).

## Test files to run on Windows and macOS

`packages/launcher/tests/test_catalog_fields.py`, `test_presets.py`, `test_compose_env.py`, `test_launch.py`,
`test_page_launch.py`, and for the readers that changed: `test_cli.py`, `test_compose_plain.py`,
`test_plain_acts.py`, `test_compose_acp.py`, `test_target_acp.py`, `test_traits.py`.

## Decisions where the design was silent

1. (major) `target=None` keeps today's answer (the file's links); "some target" is its own question
   (`Row.taken_on`/`untaken`, `offered_somewhere`) asked by the parser, `_check_preset` when the preset sets no
   target, the catalog command and `request_of`. tick, doctor, keepwarm, parent_refuse and run_limit are
   untouched. Forecloses nothing.
2. (minor) `linked` with a target no mode takes, or a non-target value (any type), gives the file's links; a bad
   target in a preset or `[defaults]` meets today's refusal (tested).
3. (minor) A mode's `links = []` fails ("links names no module; leave it out for the file's links"); the file's
   own `links = []` stays allowed.
4. (minor) `_value_rules`, `_effective_roots` and `_bare_launch` use the launch's target (preset's, else
   `[defaults]`', else `terminal`); only `_check_preset`'s own question uses "some target".
5. (minor) `layered(target=...)` lays for that target and keeps the layers' value in the `target` row;
   `some_target=True` lays `offered_somewhere` and checks the preset as `check` does.
6. (major) `moxi launcher catalog H --json`: each row gains `targets` (last key), set only when some but not all of
   the harness's targets take it, else null; `offered` is true when some target takes it. "Takes" is read as the
   parser reads it (links), so a row only some targets take is listed as offered there **without** folding in the
   plain composer's `NOT_CARRIED`: toy's `director` shows `--director on acp` although an `acp` launch of a plain
   harness with a director is still refused at compose (compose/acp.py's `PLAIN_REFUSES`). A row every target takes
   is described exactly as before (H1). The later change that lifts rows for `acp` makes the listing exact.
7. (minor) Reading 7: `Row.untaken` returns the reason on the first target whose links name every module the row
   needs ("director needs comms", "install ..."), else the no-target reason.
8. (minor) `compose.context` reads the launch's target from `values`, `terminal` when absent (as the plain composer
   does); `plain.launch_values(..., target=None)` keeps the file's links.
9. (minor) `presets.target_of` treats a preset that can't be named as none (so `launch_request` keeps today's error
   order: `layered` still raises `UnknownPreset`).
10. (minor) `launch_request` needed a reader for the layers' target: added `presets.target_of` and listed it in the
   page's pinned presets-readers set in `test_page_launch.py`.
11. (minor) `pagehandlers.form` still calls `layered` without a target, so it now lays for the layers' target; for a
   shipped harness that is the same answer. The form is the next stage's (it will use `some_target`).

Reading 8 (places that decide by harness alone what a launch takes, that an `acp` launch meets, named neither in
the design's list nor under "not yours"): none outside those named. For the record, `compose/acp.py`
(`PLAIN_REFUSES` -> `plain.not_carried(harness, name)` with no target) is the one an acp launch meets, and it is
under "not yours"; `pagehandlers.field`/`fields` (`not_offered` with no target) are named as staying.

## Deploy steps

None: no config, setting, store migration or interface number. No shipped catalog changed.

## For the lead before the local checks

- The comparison's script runs outside the repo; see below. Expect `moxi launcher catalog --json` consumers to see
  one more key per row.
- Shared files were edited in place, small; `catalog.py` holds every new question.

## H1 comparison (start commit vs tip)

Method: a second `git worktree` of the start commit; the script below run twice with the repo's venv Python, once
with `<start worktree>/packages/launcher/src` first on `PYTHONPATH` and once with this checkout's (each run prints
which launcher it loaded on stderr: the start worktree's, then this checkout's), each time in a freshly made
throwaway folder (same path both runs) holding HOME, MOXI_HOME and the XDG folders. Fake harness commands on PATH
(each `exit 0`, never run: a preview starts nothing), every module answered present by `slots.links`, and turns'
ACP profile, host, command and checks stood in for so `acp` launches of every harness reach their composer. The
session id is pinned and a launch's default name has its minute masked.

Line counts: script 175 lines; output 12677 lines (start) and 13106 lines (tip); `diff start tip` 2145 lines, exit
1. Every hunk (429 of them, one per catalog row described, 9 harnesses) is the JSON row's `"unoffered": X` gaining a
comma and a new `"targets": null` line; no shipped row has a non-null `targets`. With those `targets` lines taken
out (and the comma before them), the two outputs are byte-identical (same md5, `diff` empty). All 429 hunks have
this shape:

```
83c83,84
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
```

The distinct lines of the whole diff, counted (`sort | uniq -c`): 429 `>  "targets": null`, 429 `---`, and 429
`<`/`>` pairs of the same `"unoffered"` value (349 null, the rest each harness's own words, unchanged).

### The script

```python
"""Print what every shipped harness's launch takes on every target, for a before/after
diff: the rows offered, the refusal of each launcher row (typed, by a preset, by
[defaults]), two composed previews, and `moxi launcher catalog H` in text and JSON.

Run with the launcher's src of the tree under test first on PYTHONPATH. Starts no
harness: the harness commands on PATH are fakes that exit 0, and a preview starts
nothing."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1])  # a fresh, empty folder; the same path for both runs
for name, sub in (("HOME", "home"), ("MOXI_HOME", "moxi-home"),
                  ("XDG_CONFIG_HOME", "xdg/config"), ("XDG_STATE_HOME", "xdg/state"),
                  ("XDG_DATA_HOME", "xdg/data"), ("XDG_CACHE_HOME", "xdg/cache"),
                  ("XDG_RUNTIME_DIR", "xdg/runtime")):
    path = ROOT / sub
    path.mkdir(parents=True, exist_ok=True)
    os.environ[name] = str(path)
os.chmod(ROOT / "xdg/runtime", 0o700)
WORK = ROOT / "work"
WORK.mkdir()
BIN = ROOT / "bin"
BIN.mkdir()

from moxi_launcher import api, catalog, cli, presets, slots  # noqa: E402

print("# launcher from", Path(catalog.__file__).parent, file=sys.stderr)

# Fake harness commands: each just exits 0 (never run by a preview).
commands = set()
for harness in catalog.HARNESSES:
    cat = catalog.load(harness)
    commands.add(cat.command or harness)
commands |= {"claude", "codex", "opencode", "pi", "copilot", "grok", "muse", "agy",
             "codex-acp", "claude-agent-acp"}
for command in sorted(commands):
    fake = BIN / command
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
os.environ["PATH"] = f"{BIN}{os.pathsep}{os.environ.get('PATH', '')}"

EVERY = lambda module: True  # noqa: E731
NONE = lambda module: False  # noqa: E731
TARGETS = ("acp", "headless", "slot", "terminal")
PRESETS = presets.path()
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


def sample(row):
    """A value for `row`: (command-line words after its option, TOML text)."""
    if row.type == "bool":
        return [], "true"
    if row.type == "enum":
        value = next((v for v in row.values if v != row.default), row.default)
        return [str(value)], json.dumps(value)
    if row.type == "int":
        return ["1"], "1"
    if row.type == "float":
        return ["1.5"], "1.5"
    if row.type == "list":
        item = str(WORK) if row.items == "path" else "x"
        return [item], json.dumps([item])
    if row.type == "path":
        return [str(WORK)], json.dumps(str(WORK))
    return ["x"], json.dumps("x")


def said(fn):
    try:
        got = fn()
    except BaseException as exc:  # noqa: BLE001 -- every outcome is printed
        problem = getattr(exc, "problem", None)
        hint = getattr(exc, "hint", None)
        if problem is not None:
            return f"{type(exc).__name__}: {problem} | {hint}"
        return f"{type(exc).__name__}: {exc}"
    return got


def write_presets(text: str) -> None:
    PRESETS.parent.mkdir(parents=True, exist_ok=True)
    PRESETS.write_text(text, encoding="utf-8")


def outcome(request):
    def run():
        comp = api.preview(request)
        return "ok"
    return said(run)


def launch(harness, target, argv=(), **request):
    def run():
        parsed = catalog.parse(["--harness", harness, "--target", target, *argv], harness)
        return api.LaunchRequest(typed=dict(parsed.values), extra=tuple(parsed.extra),
                                 cwd=str(WORK), request_id="r1", actor="ann",
                                 session_id=SID, **request)
    return said(run)


def composed(request):
    def run():
        comp = api.preview(request)
        return {"argv": list(comp.argv), "env": dict(sorted(comp.env.items())),
                "unset_env": list(comp.unset_env), "warnings": list(comp.warnings),
                "mode": comp.mode, "target": comp.target}
    return said(run)


def main() -> None:
    slots.links = EVERY
    # turns' ACP host and profile stood in for, so an acp launch of every harness
    # reaches its composer.
    presets.acp_profile = lambda harness: object()
    presets.acp_host = lambda: str(BIN / "moxi-turns-acp-host")
    presets.acp_command = lambda harness, env: (str(BIN / harness),)
    presets.check_posture_files = lambda harness, cwd, env: None
    presets.check_acp_guards = lambda harness, cwd, env: ()
    for harness in catalog.HARNESSES:
        print(f"== {harness}")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["catalog", harness])
        print("-- catalog text\n" + out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["catalog", harness, "--json"])
        print("-- catalog json\n" + out.getvalue())
        for target in TARGETS:
            print(f"== {harness} {target}")
            write_presets("")
            for name, avail in (("every", EVERY), ("none", NONE)):
                laid = said(lambda: sorted(presets.layered(
                    presets.Request(typed={"harness": harness, "target": target}),
                    available=avail).values))
                print(f"-- offered with {name} module:", laid)
            for label, more in (("plain", {}), ("model and brief",
                                                {"argv": ["--model", "m1", "--brief",
                                                          "do it"]})):
                request = launch(harness, target, more.get("argv", ()))
                got = composed(request) if not isinstance(request, str) else request
                text = json.dumps(got, sort_keys=True, default=str)
                # A launch's default name carries the minute it was composed in.
                print(f"-- composed {label}:", re.sub(r"\b\d{8}-\d{4}-", "<minute>-", text))
            for row in catalog.launcher():
                if not row.settable or row.name in (catalog.EXTRA, "harness", "target"):
                    continue
                words, toml = sample(row)
                write_presets("")
                request = launch(harness, target, [row.option, *words]
                                 if row.type != "bool" else [row.option])
                typed = outcome(request) if not isinstance(request, str) else request
                write_presets(f'[seat.s]\nharness = "{harness}"\ntarget = "{target}"\n'
                              f"{row.name} = {toml}\n")
                request = api.LaunchRequest(seat="s", cwd=str(WORK), request_id="r1",
                                            actor="ann")
                by_preset = outcome(request)
                write_presets(f'[defaults]\nharness = "{harness}"\ntarget = "{target}"\n'
                              f"{row.name} = {toml}\n")
                request = api.LaunchRequest(cwd=str(WORK), request_id="r1", actor="ann")
                by_defaults = outcome(request)
                print(f"-- row {row.name}: typed: {typed}")
                print(f"   preset: {by_preset}")
                print(f"   defaults: {by_defaults}")


main()
```

Run as: `rm -rf <scratch root>; mkdir <scratch root>; PYTHONPATH=<launcher src> <venv python> h1_compare.py <scratch root> > out.txt`.

### The diff (complete)

<details><summary>2145 lines</summary>

```diff
83c83,84
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
101c102,103
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
119c121,122
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
137c140,141
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
155c159,160
<       "unoffered": "inbox is not taken by antigravity launches"
---
>       "unoffered": "inbox is not taken by antigravity launches",
>       "targets": null
173c178,179
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
191c197,198
<       "unoffered": "profile_dir needs antigravity to publish a profile variable"
---
>       "unoffered": "profile_dir needs antigravity to publish a profile variable",
>       "targets": null
209c216,217
<       "unoffered": "usage_state_home is not taken by antigravity launches"
---
>       "unoffered": "usage_state_home is not taken by antigravity launches",
>       "targets": null
227c235,236
<       "unoffered": "antigravity launches take no comms name: comms reaches Claude and Codex sessions only"
---
>       "unoffered": "antigravity launches take no comms name: comms reaches Claude and Codex sessions only",
>       "targets": null
245c254,255
<       "unoffered": "antigravity launches take no comms scope: comms reaches Claude and Codex sessions only"
---
>       "unoffered": "antigravity launches take no comms scope: comms reaches Claude and Codex sessions only",
>       "targets": null
263c273,274
<       "unoffered": "director is not taken by antigravity launches"
---
>       "unoffered": "director is not taken by antigravity launches",
>       "targets": null
281c292,293
<       "unoffered": "takes_policy_directors is not taken by antigravity launches"
---
>       "unoffered": "takes_policy_directors is not taken by antigravity launches",
>       "targets": null
299c311,312
<       "unoffered": "antigravity launches take no standing instructions: the launcher gives them to Claude and Codex sessions only"
---
>       "unoffered": "antigravity launches take no standing instructions: the launcher gives them to Claude and Codex sessions only",
>       "targets": null
317c330,331
<       "unoffered": "antigravity launches take no standing instructions: the launcher gives them to Claude and Codex sessions only"
---
>       "unoffered": "antigravity launches take no standing instructions: the launcher gives them to Claude and Codex sessions only",
>       "targets": null
335c349,350
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
353c368,369
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
371c387,388
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
389c406,407
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
410c428,429
<       "unoffered": "antigravity launches take no start posture: the launcher gives it to Claude and Codex sessions only"
---
>       "unoffered": "antigravity launches take no start posture: the launcher gives it to Claude and Codex sessions only",
>       "targets": null
433c452,453
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
451c471,472
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
469c490,491
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
491c513,514
<       "unoffered": "tool_limit is not taken by antigravity launches"
---
>       "unoffered": "tool_limit is not taken by antigravity launches",
>       "targets": null
509c532,533
<       "unoffered": "tool_limit_list is not taken by antigravity launches"
---
>       "unoffered": "tool_limit_list is not taken by antigravity launches",
>       "targets": null
531c555,556
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
549c574,575
<       "unoffered": "antigravity launches take no skills kept by name: the launcher switches skills off for Claude, Codex and OpenCode sessions only"
---
>       "unoffered": "antigravity launches take no skills kept by name: the launcher switches skills off for Claude, Codex and OpenCode sessions only",
>       "targets": null
567c593,594
<       "unoffered": "run_limit_s is not taken by antigravity launches"
---
>       "unoffered": "run_limit_s is not taken by antigravity launches",
>       "targets": null
585c612,613
<       "unoffered": "run_limit_calls is not taken by antigravity launches"
---
>       "unoffered": "run_limit_calls is not taken by antigravity launches",
>       "targets": null
603c631,632
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
621c650,651
<       "unoffered": "notes_dir is not taken by antigravity launches"
---
>       "unoffered": "notes_dir is not taken by antigravity launches",
>       "targets": null
639c669,670
<       "unoffered": "warn_at is not taken by antigravity launches"
---
>       "unoffered": "warn_at is not taken by antigravity launches",
>       "targets": null
663c694,695
<       "unoffered": "keep_warm is not taken by antigravity launches"
---
>       "unoffered": "keep_warm is not taken by antigravity launches",
>       "targets": null
688c720,721
<       "unoffered": "recycle_on_expiry is not taken by antigravity launches"
---
>       "unoffered": "recycle_on_expiry is not taken by antigravity launches",
>       "targets": null
712c745,746
<       "unoffered": "recycle_at_limit is not taken by antigravity launches"
---
>       "unoffered": "recycle_at_limit is not taken by antigravity launches",
>       "targets": null
730c764,765
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
751c786,787
<       "unoffered": "stop_at is not taken by antigravity launches"
---
>       "unoffered": "stop_at is not taken by antigravity launches",
>       "targets": null
772c808,809
<       "unoffered": "stop_at_commit is not taken by antigravity launches"
---
>       "unoffered": "stop_at_commit is not taken by antigravity launches",
>       "targets": null
793c830,831
<       "unoffered": "hand_in_root is not taken by antigravity launches"
---
>       "unoffered": "hand_in_root is not taken by antigravity launches",
>       "targets": null
811c849,850
<       "unoffered": "headless_exit is not taken by antigravity launches"
---
>       "unoffered": "headless_exit is not taken by antigravity launches",
>       "targets": null
832c871,872
<       "unoffered": "lead_fleet is not taken by antigravity launches"
---
>       "unoffered": "lead_fleet is not taken by antigravity launches",
>       "targets": null
850c890,891
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
868c909,910
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
890c932,933
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
916c959,960
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
940c984,985
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
960c1005,1006
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
980c1026,1027
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1000c1047,1048
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1020c1068,1069
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1570c1619,1620
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1588c1638,1639
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1606c1657,1658
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1624c1676,1677
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1642c1695,1696
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1660c1714,1715
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1678c1733,1734
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1696c1752,1753
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1714c1771,1772
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1732c1790,1791
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1750c1809,1810
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1768c1828,1829
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1786c1847,1848
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1804c1866,1867
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1822c1885,1886
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1840c1904,1905
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1858c1923,1924
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1876c1942,1943
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1897c1964,1965
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1920c1988,1989
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1938c2007,2008
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1956c2026,2027
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1978c2049,2050
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
1996c2068,2069
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2018c2091,2092
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2036c2110,2111
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2054c2129,2130
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2072c2148,2149
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2090c2167,2168
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2108c2186,2187
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2126c2205,2206
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2150c2230,2231
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2175c2256,2257
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2199c2281,2282
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2217c2300,2301
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2238c2322,2323
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2259c2344,2345
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2280c2366,2367
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2298c2385,2386
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2319c2407,2408
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2337c2426,2427
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2355c2445,2446
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2382c2473,2474
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2409c2501,2502
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2430c2523,2524
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2451c2545,2546
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2472c2567,2568
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2493c2589,2590
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2522c2619,2620
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2543c2641,2642
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2563c2662,2663
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2584c2684,2685
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2605c2706,2707
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2626c2728,2729
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2647c2750,2751
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2668c2772,2773
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2689c2794,2795
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2710c2816,2817
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2731c2838,2839
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
2751c2859,2860
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3297c3406,3407
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3315c3425,3426
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3333c3444,3445
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3351c3463,3464
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3369c3482,3483
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3387c3501,3502
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3405c3520,3521
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3423c3539,3540
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3441c3558,3559
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3459c3577,3578
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3477c3596,3597
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3495c3615,3616
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3513c3634,3635
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3531c3653,3654
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3549c3672,3673
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3567c3691,3692
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3585c3710,3711
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3603c3729,3730
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3624c3751,3752
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3647c3775,3776
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3665c3794,3795
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3683c3813,3814
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3705c3836,3837
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3723c3855,3856
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3745c3878,3879
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3763c3897,3898
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3781c3916,3917
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3799c3935,3936
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3817c3954,3955
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3835c3973,3974
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3853c3992,3993
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3877c4017,4018
<       "unoffered": "keep_warm needs cache to time codex sessions, and cache times only claude, opencode sessions"
---
>       "unoffered": "keep_warm needs cache to time codex sessions, and cache times only claude, opencode sessions",
>       "targets": null
3902c4043,4044
<       "unoffered": "recycle_on_expiry needs cache to time codex sessions, and cache times only claude, opencode sessions"
---
>       "unoffered": "recycle_on_expiry needs cache to time codex sessions, and cache times only claude, opencode sessions",
>       "targets": null
3926c4068,4069
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3944c4087,4088
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3965c4109,4110
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
3986c4131,4132
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4007c4153,4154
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4025c4172,4173
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4046c4194,4195
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4064c4213,4214
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4082c4232,4233
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4106c4257,4258
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4132c4284,4285
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4155c4308,4309
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4180c4334,4335
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4201c4356,4357
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4222c4378,4379
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4244c4401,4402
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4266c4424,4425
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4289c4448,4449
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4311c4471,4472
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4333c4494,4495
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4355c4517,4518
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4375c4538,4539
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4397c4561,4562
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4932c5097,5098
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4950c5116,5117
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4968c5135,5136
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
4986c5154,5155
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5004c5173,5174
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5022c5192,5193
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5040c5211,5212
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5058c5230,5231
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5076c5249,5250
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5094c5268,5269
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5112c5287,5288
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5130c5306,5307
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5148c5325,5326
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5166c5344,5345
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5184c5363,5364
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5202c5382,5383
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5220c5401,5402
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5238c5420,5421
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5259c5442,5443
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5282c5466,5467
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5300c5485,5486
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5318c5504,5505
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5340c5527,5528
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5358c5546,5547
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5380c5569,5570
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5398c5588,5589
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5416c5607,5608
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5434c5626,5627
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5452c5645,5646
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5470c5664,5665
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5488c5683,5684
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5512c5708,5709
<       "unoffered": "keep_warm needs cache to time copilot sessions, and cache times only claude, opencode sessions"
---
>       "unoffered": "keep_warm needs cache to time copilot sessions, and cache times only claude, opencode sessions",
>       "targets": null
5537c5734,5735
<       "unoffered": "recycle_on_expiry needs cache to time copilot sessions, and cache times only claude, opencode sessions"
---
>       "unoffered": "recycle_on_expiry needs cache to time copilot sessions, and cache times only claude, opencode sessions",
>       "targets": null
5561c5759,5760
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5579c5778,5779
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5600c5800,5801
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5621c5822,5823
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5642c5844,5845
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5660c5863,5864
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5681c5885,5886
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5699c5904,5905
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5717c5923,5924
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5739c5946,5947
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5767c5975,5976
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
5792c6001,6002
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6335c6545,6546
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6353c6564,6565
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6371c6583,6584
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6389c6602,6603
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6407c6621,6622
<       "unoffered": "inbox is not taken by grok launches"
---
>       "unoffered": "inbox is not taken by grok launches",
>       "targets": null
6425c6640,6641
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6443c6659,6660
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6461c6678,6679
<       "unoffered": "usage_state_home is not taken by grok launches"
---
>       "unoffered": "usage_state_home is not taken by grok launches",
>       "targets": null
6479c6697,6698
<       "unoffered": "grok launches take no comms name: comms reaches Claude and Codex sessions only"
---
>       "unoffered": "grok launches take no comms name: comms reaches Claude and Codex sessions only",
>       "targets": null
6497c6716,6717
<       "unoffered": "grok launches take no comms scope: comms reaches Claude and Codex sessions only"
---
>       "unoffered": "grok launches take no comms scope: comms reaches Claude and Codex sessions only",
>       "targets": null
6515c6735,6736
<       "unoffered": "director is not taken by grok launches"
---
>       "unoffered": "director is not taken by grok launches",
>       "targets": null
6533c6754,6755
<       "unoffered": "takes_policy_directors is not taken by grok launches"
---
>       "unoffered": "takes_policy_directors is not taken by grok launches",
>       "targets": null
6551c6773,6774
<       "unoffered": "grok launches take no standing instructions: the launcher gives them to Claude and Codex sessions only"
---
>       "unoffered": "grok launches take no standing instructions: the launcher gives them to Claude and Codex sessions only",
>       "targets": null
6569c6792,6793
<       "unoffered": "grok launches take no standing instructions: the launcher gives them to Claude and Codex sessions only"
---
>       "unoffered": "grok launches take no standing instructions: the launcher gives them to Claude and Codex sessions only",
>       "targets": null
6587c6811,6812
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6605c6830,6831
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6623c6849,6850
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6641c6868,6869
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6662c6890,6891
<       "unoffered": "grok launches take no start posture: the launcher gives it to Claude and Codex sessions only"
---
>       "unoffered": "grok launches take no start posture: the launcher gives it to Claude and Codex sessions only",
>       "targets": null
6685c6914,6915
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6703c6933,6934
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6721c6952,6953
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6743c6975,6976
<       "unoffered": "tool_limit is not taken by grok launches"
---
>       "unoffered": "tool_limit is not taken by grok launches",
>       "targets": null
6761c6994,6995
<       "unoffered": "tool_limit_list is not taken by grok launches"
---
>       "unoffered": "tool_limit_list is not taken by grok launches",
>       "targets": null
6783c7017,7018
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6801c7036,7037
<       "unoffered": "grok launches take no skills kept by name: the launcher switches skills off for Claude, Codex and OpenCode sessions only"
---
>       "unoffered": "grok launches take no skills kept by name: the launcher switches skills off for Claude, Codex and OpenCode sessions only",
>       "targets": null
6819c7055,7056
<       "unoffered": "run_limit_s is not taken by grok launches"
---
>       "unoffered": "run_limit_s is not taken by grok launches",
>       "targets": null
6837c7074,7075
<       "unoffered": "run_limit_calls is not taken by grok launches"
---
>       "unoffered": "run_limit_calls is not taken by grok launches",
>       "targets": null
6855c7093,7094
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
6873c7112,7113
<       "unoffered": "notes_dir is not taken by grok launches"
---
>       "unoffered": "notes_dir is not taken by grok launches",
>       "targets": null
6891c7131,7132
<       "unoffered": "warn_at is not taken by grok launches"
---
>       "unoffered": "warn_at is not taken by grok launches",
>       "targets": null
6915c7156,7157
<       "unoffered": "keep_warm is not taken by grok launches"
---
>       "unoffered": "keep_warm is not taken by grok launches",
>       "targets": null
6940c7182,7183
<       "unoffered": "recycle_on_expiry is not taken by grok launches"
---
>       "unoffered": "recycle_on_expiry is not taken by grok launches",
>       "targets": null
6964c7207,7208
<       "unoffered": "recycle_at_limit is not taken by grok launches"
---
>       "unoffered": "recycle_at_limit is not taken by grok launches",
>       "targets": null
6982c7226,7227
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7003c7248,7249
<       "unoffered": "stop_at is not taken by grok launches"
---
>       "unoffered": "stop_at is not taken by grok launches",
>       "targets": null
7024c7270,7271
<       "unoffered": "stop_at_commit is not taken by grok launches"
---
>       "unoffered": "stop_at_commit is not taken by grok launches",
>       "targets": null
7045c7292,7293
<       "unoffered": "hand_in_root is not taken by grok launches"
---
>       "unoffered": "hand_in_root is not taken by grok launches",
>       "targets": null
7063c7311,7312
<       "unoffered": "headless_exit is not taken by grok launches"
---
>       "unoffered": "headless_exit is not taken by grok launches",
>       "targets": null
7084c7333,7334
<       "unoffered": "lead_fleet is not taken by grok launches"
---
>       "unoffered": "lead_fleet is not taken by grok launches",
>       "targets": null
7102c7352,7353
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7120c7371,7372
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7143c7395,7396
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7166c7419,7420
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7191c7445,7446
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7219c7474,7475
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7240c7496,7497
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7261c7518,7519
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7282c7540,7541
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7303c7562,7563
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7324c7584,7585
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7345c7606,7607
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7370c7632,7633
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7916c8179,8180
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7934c8198,8199
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7952c8217,8218
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7970c8236,8237
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
7988c8255,8256
<       "unoffered": "inbox is not taken by muse launches"
---
>       "unoffered": "inbox is not taken by muse launches",
>       "targets": null
8006c8274,8275
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8024c8293,8294
<       "unoffered": "profile_dir needs muse to publish a profile variable"
---
>       "unoffered": "profile_dir needs muse to publish a profile variable",
>       "targets": null
8042c8312,8313
<       "unoffered": "usage_state_home is not taken by muse launches"
---
>       "unoffered": "usage_state_home is not taken by muse launches",
>       "targets": null
8060c8331,8332
<       "unoffered": "muse launches take no comms name: comms reaches Claude and Codex sessions only"
---
>       "unoffered": "muse launches take no comms name: comms reaches Claude and Codex sessions only",
>       "targets": null
8078c8350,8351
<       "unoffered": "muse launches take no comms scope: comms reaches Claude and Codex sessions only"
---
>       "unoffered": "muse launches take no comms scope: comms reaches Claude and Codex sessions only",
>       "targets": null
8096c8369,8370
<       "unoffered": "director is not taken by muse launches"
---
>       "unoffered": "director is not taken by muse launches",
>       "targets": null
8114c8388,8389
<       "unoffered": "takes_policy_directors is not taken by muse launches"
---
>       "unoffered": "takes_policy_directors is not taken by muse launches",
>       "targets": null
8132c8407,8408
<       "unoffered": "muse launches take no standing instructions: the launcher gives them to Claude and Codex sessions only"
---
>       "unoffered": "muse launches take no standing instructions: the launcher gives them to Claude and Codex sessions only",
>       "targets": null
8150c8426,8427
<       "unoffered": "muse launches take no standing instructions: the launcher gives them to Claude and Codex sessions only"
---
>       "unoffered": "muse launches take no standing instructions: the launcher gives them to Claude and Codex sessions only",
>       "targets": null
8168c8445,8446
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8186c8464,8465
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8204c8483,8484
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8222c8502,8503
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8243c8524,8525
<       "unoffered": "muse launches take no start posture: the launcher gives it to Claude and Codex sessions only"
---
>       "unoffered": "muse launches take no start posture: the launcher gives it to Claude and Codex sessions only",
>       "targets": null
8266c8548,8549
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8284c8567,8568
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8302c8586,8587
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8324c8609,8610
<       "unoffered": "tool_limit is not taken by muse launches"
---
>       "unoffered": "tool_limit is not taken by muse launches",
>       "targets": null
8342c8628,8629
<       "unoffered": "tool_limit_list is not taken by muse launches"
---
>       "unoffered": "tool_limit_list is not taken by muse launches",
>       "targets": null
8364c8651,8652
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8382c8670,8671
<       "unoffered": "muse launches take no skills kept by name: the launcher switches skills off for Claude, Codex and OpenCode sessions only"
---
>       "unoffered": "muse launches take no skills kept by name: the launcher switches skills off for Claude, Codex and OpenCode sessions only",
>       "targets": null
8400c8689,8690
<       "unoffered": "run_limit_s is not taken by muse launches"
---
>       "unoffered": "run_limit_s is not taken by muse launches",
>       "targets": null
8418c8708,8709
<       "unoffered": "run_limit_calls is not taken by muse launches"
---
>       "unoffered": "run_limit_calls is not taken by muse launches",
>       "targets": null
8436c8727,8728
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8454c8746,8747
<       "unoffered": "notes_dir is not taken by muse launches"
---
>       "unoffered": "notes_dir is not taken by muse launches",
>       "targets": null
8472c8765,8766
<       "unoffered": "warn_at is not taken by muse launches"
---
>       "unoffered": "warn_at is not taken by muse launches",
>       "targets": null
8496c8790,8791
<       "unoffered": "keep_warm is not taken by muse launches"
---
>       "unoffered": "keep_warm is not taken by muse launches",
>       "targets": null
8521c8816,8817
<       "unoffered": "recycle_on_expiry is not taken by muse launches"
---
>       "unoffered": "recycle_on_expiry is not taken by muse launches",
>       "targets": null
8545c8841,8842
<       "unoffered": "recycle_at_limit is not taken by muse launches"
---
>       "unoffered": "recycle_at_limit is not taken by muse launches",
>       "targets": null
8563c8860,8861
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8584c8882,8883
<       "unoffered": "stop_at is not taken by muse launches"
---
>       "unoffered": "stop_at is not taken by muse launches",
>       "targets": null
8605c8904,8905
<       "unoffered": "stop_at_commit is not taken by muse launches"
---
>       "unoffered": "stop_at_commit is not taken by muse launches",
>       "targets": null
8626c8926,8927
<       "unoffered": "hand_in_root is not taken by muse launches"
---
>       "unoffered": "hand_in_root is not taken by muse launches",
>       "targets": null
8644c8945,8946
<       "unoffered": "headless_exit is not taken by muse launches"
---
>       "unoffered": "headless_exit is not taken by muse launches",
>       "targets": null
8665c8967,8968
<       "unoffered": "lead_fleet is not taken by muse launches"
---
>       "unoffered": "lead_fleet is not taken by muse launches",
>       "targets": null
8683c8986,8987
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8701c9005,9006
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8726c9031,9032
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8756c9062,9063
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8781c9088,9089
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8806c9114,9115
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8830c9139,9140
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8851c9161,9162
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8872c9183,9184
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8893c9205,9206
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8918c9231,9232
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8940c9254,9255
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8961c9276,9277
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
8983c9299,9300
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9003c9320,9321
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9023c9341,9342
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9570c9889,9890
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9588c9908,9909
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9606c9927,9928
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9624c9946,9947
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9642c9965,9966
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9660c9984,9985
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9678c10003,10004
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9696c10022,10023
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9714c10041,10042
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9732c10060,10061
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9750c10079,10080
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9768c10098,10099
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9786c10117,10118
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9804c10136,10137
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9822c10155,10156
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9840c10174,10175
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9858c10193,10194
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9876c10212,10213
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9897c10234,10235
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9920c10258,10259
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9938c10277,10278
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9956c10296,10297
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9978c10319,10320
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
9996c10338,10339
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10018c10361,10362
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10036c10380,10381
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10054c10399,10400
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10072c10418,10419
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10090c10437,10438
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10108c10456,10457
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10126c10475,10476
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10150c10500,10501
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10175c10526,10527
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10199c10551,10552
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10217c10570,10571
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10238c10592,10593
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10259c10614,10615
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10280c10636,10637
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10298c10655,10656
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10319c10677,10678
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10337c10696,10697
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10355c10715,10716
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10379c10740,10741
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10399c10761,10762
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10421c10784,10785
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10443c10807,10808
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10463c10828,10829
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10486c10852,10853
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10508c10875,10876
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10526c10894,10895
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10544c10913,10914
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10562c10932,10933
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10580c10951,10952
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10598c10970,10971
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10616c10989,10990
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10634c11008,11009
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
10652c11027,11028
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11195c11571,11572
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11213c11590,11591
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11231c11609,11610
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11249c11628,11629
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11267c11647,11648
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11285c11666,11667
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11303c11685,11686
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11321c11704,11705
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11339c11723,11724
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11357c11742,11743
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11375c11761,11762
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11393c11780,11781
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11411c11799,11800
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11429c11818,11819
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11447c11837,11838
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11465c11856,11857
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11483c11875,11876
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11501c11894,11895
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11522c11916,11917
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11545c11940,11941
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11563c11959,11960
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11581c11978,11979
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11603c12001,12002
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11621c12020,12021
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11643c12043,12044
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11661c12062,12063
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11679c12081,12082
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11697c12100,12101
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11715c12119,12120
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11733c12138,12139
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11751c12157,12158
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11775c12182,12183
<       "unoffered": "keep_warm needs cache to time pi sessions, and cache times only claude, opencode sessions"
---
>       "unoffered": "keep_warm needs cache to time pi sessions, and cache times only claude, opencode sessions",
>       "targets": null
11800c12208,12209
<       "unoffered": "recycle_on_expiry needs cache to time pi sessions, and cache times only claude, opencode sessions"
---
>       "unoffered": "recycle_on_expiry needs cache to time pi sessions, and cache times only claude, opencode sessions",
>       "targets": null
11824c12233,12234
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11842c12252,12253
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11863c12274,12275
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11884c12296,12297
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11905c12318,12319
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11923c12337,12338
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11944c12359,12360
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11962c12378,12379
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
11980c12397,12398
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
12003c12421,12422
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
12032c12451,12452
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
12053c12473,12474
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
12074c12495,12496
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
12095c12517,12518
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
12116c12539,12540
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
12137c12561,12562
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
12158c12583,12584
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
12179c12605,12606
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
12200c12627,12628
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
12221c12649,12650
<       "unoffered": null
---
>       "unoffered": null,
>       "targets": null
```

</details>

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f .` over both
commits and the tree: **exit 0**, no findings; its whole output was uv's two deprecation warnings about the
`native-tls` setting used in this sandbox. Re-run after this report was amended in: exit 0 again (see the final
message). My own read of `git diff 28bfe4fa1..HEAD` found no home path, machine name, user name, token or key.
