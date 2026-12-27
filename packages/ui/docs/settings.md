# The Settings page

The Settings page, at `/m/ui/settings`, is the shell's own. It shows one module's settings
at a time and writes them only through `moxi config`, run in a fresh process, so a value
the page saves is checked exactly as one typed at a terminal. This file says how a
module's settings show on it, what a save does, and the routes the page uses.

## How a module's settings show

The page reads `moxi config <module> show --json` for each module and draws its keys in
schema order. A schema with no page fields still shows: each key by its dotted name, its
`doc` as the line under it, and every key at once. The page fields, which the core checks
when it reads the schema, change only how a key looks on the page, never how it is read:

| field | on the page |
|---|---|
| `label` | the row's words; the dotted key follows, dim, and a click copies it |
| `line` | the one dim sentence under a labelled row (an unlabelled row shows its `doc`) |
| `common` | the key shows before `More`; the rest wait behind it. A schema with no `common` key has no `More` |
| `group` | the sub-head the key sits under; `More` names the groups it holds |
| `unit` | the word after a number's field |
| `choices` | the words shown for each value of an enum |
| `pick` | an enum is a pick list whatever its number of values |
| `hurts` | the change it names (`on`, `off`, `add`, `remove`) is drawn in the danger colour and asked about before it is saved; with `stays`, the row stays in that colour while the value held is `when` |
| `terminal` | the value shows as a word, with no control, and the line `Turned off at the terminal: <off>` (or `on`) with `Copy`. The shell refuses to write the key from any page |
| `elsewhere` | the key is not drawn, counted or shown changed; Find answers with this sentence |

A key whose `needs` names a module that is not installed is left out the same way.
ui's `gateway.*` keys show only in the Phone group (below).

**Controls, by type.** A `bool` is a switch. An `enum` of two to four values shows them
side by side, the current one boxed; five or more, or `pick`, a pick list. An `int` or
`float` is a short field. A `string` or `path` is a field; one over 80 characters, or one
holding a line break, shows its first line and `Edit`. A `list` of short items (none over
24 characters, none holding a space) shows each as a box with `Add`; a list of longer items
shows `<n> lines · Edit`; a list of tables is a table with a row per item. A switch table
has a switch per entry, and any other `table` its TOML text behind `Edit`.

**Under a row**, dim: the line; when a change does not apply at once, the key's mark as a
sentence (`Applies at the next start.`); `Set by <variable> in the shell's environment,
which wins over the file.` when the environment sets it; `Locked for this run of the
shell.` when `MOXI_UI_LOCKED_SETTINGS` locks it, with the control off. A key whose value is
not its default shows `default <value>`, and `· Reset` after it when a write would change
the value read: the file holds it, it is not locked and it is not changed at the terminal.

## Install choices

A module's pane opens with its install choices, the questions `moxi install` asks once per
machine, under `Install choices`, in schema order; its other rows leave them out, and Find
and the changed view reach them as any key. Each shows its question. One answered, by an
install or because the config file sets it, is the key's own row under its question, changed
through Save like any key. One no one has answered shows On and Off with the suggested
answer selected (on for the module's suggested-yes questions, off for every other), the
value now and `Not answered yet`, and `Confirm`, which answers it at once with `moxi config
answer` and reads the module again. Picking On or Off writes nothing. An answer that is a
change the key's `hurts` names asks first, in the Save line's place, with the confirm Save
shows for the same change; `Go back` writes nothing.

While any module has an unanswered choice, the shell shows one line before every page at
the desk: `N install choices to review`, linking to the Settings page's first module
holding one. The line follows the pages band when it is shown. It counts again after an
answer or a save on the page, when the modules change and when the browser signs in again,
and goes when none is left. A page opened
while a count is out (at the start, from a link, Back or Forward), or drawn again at
sign-in or because the modules changed, is drawn once that count is in, with the line or
without it, so the line's arrival never moves the page. A
key set in the config file by hand counts as answered, so it never shows a suggestion and
isn't counted.

## A module's table

A module may keep a table of rows in a file of its own (its announcement's
`CONFIG_TABLES`; the core's README has the hook). `show --json` lists its rows after the
module's own keys, each named `<table>.<row>`, and each carries these fields besides a
key's:

| field | on the page |
|---|---|
| `table_title` | the section's title. The section, its rows in a box of their own, is drawn open after the box of the module's other keys and their `More`, never behind it, its rows under their `group` sub-heads |
| `table_line` | one dim line under the title |
| `table_file` | the foot adds `<title> are kept in <file>`, the home folder written `~` |
| `applies` | the row's mark, as a sentence |
| `refused` | a dim line under the row: the module's words for a value every use refuses |
| `warning` | a dim line under the row: the module's words for a value some uses refuse or leave out |
| `clear_only` | the value shows as a word, with `Reset` as the row's only control |

An enum row whose value is not among its `values` keeps that value as the chosen one, so
choosing it again is no change; its `refused` or `warning` line says why. A row saves,
locks, shows in Find and the changed view and counts as any key does:
`MOXI_UI_LOCKED_SETTINGS=<module>.<table>` locks the whole block.

**A file that can't be read** locks only its own rows. A table whose file can't be read is
one item, named for the table, holding `table_error` and `table_fix`: the block shows its
title, line, the error and the fix with `Copy`, and no row, and the item is not counted.
When the module's own config file can't be read, `show --json` prints its error object
with `keys`, the tables' rows: the pane says what is wrong, the module's own keys are
read-only, and the block stays editable.

## Changing and saving

Nothing is written until Save, except `Confirm` on an unanswered install choice, which
answers it at once. A changed row says `not saved · was <value> · Undo`, and the page
holds each module's changes while you move between modules or search. Save sends the shown
module's changes, and only those, in schema order. Each runs as one `moxi config set` or
`unset` in its own process; one refused does not stop the next, and nothing is rolled
back. The Save line then says what was saved and when each change applies, or `<k> of <n>
saved`, with each change that was not saved saying why beside its row.

For a session opened from the operator's own terminal, every write child carries
`MOXI_UI_PERSON=1`. An unmarked session's child carries no value, even if the shell
inherited one. Settings adds the hand-off only to `set`, `unset` and `answer` children;
the schema reads that precede them keep the shell's ordinary child environment.

A change is not written when the key's value moved since the page read it (another tab, a
hand edit, an item added to a list elsewhere): the row says so, keeps what was typed, and a
second Save writes it. A list is sent whole and never merged.

While any change is held, leaving the page asks first, in the Save line's place, and
closing the tab gets the browser's own prompt. The page does this with `holdLeave` from
`/m/ui/client.js`, which any page may use (the README's "A page that holds changes").

## Find and the changed view

Find filters every drawn key of every listed module, by its label, key, line and value, and
each result can be changed in place, with a section and a Save line per module.
`All changed`, at the list's foot with its count, shows every key not at its default, with `default <value>` and Reset by the rule
above.

## The Phone group

While the gateway extra is installed, ui's settings end with the Phone group: `Phone
access` as a word (it is changed at the terminal, `moxi ui gateway enable`), where phones
reach the gateway or why they can't, `Phone port`, each paired phone with `Revoke`, `Pair a
phone` while the gateway serves, and `Activity`, the audit log. Revoke acts at once; it is
not a setting and waits for no Save.

## Addresses

After `/m/ui/`: `settings` opens the core, `settings/<module>` a module,
`settings/<module>/more` the module with `More` shown, `settings/ui/pair` ui with `Pair a
phone` open, and `settings/changed` the changed view (a listed module named `changed` wins).
An address naming a module that isn't listed opens the core with `<name> has no settings
here.` The page rewrites its address as things open, without a new history entry, so Back
leaves the page. On a phone, Settings is not shown, and its addresses say settings are
changed at the desk.

## The routes

The page's routes are ui's, served by the shell under `/m/ui/`, desk only: each takes the
desk session's cookie and key, and none is the gateway's, so a phone reaches none of them.

**`GET /api/settings[?module=<m>]`** answers `{sections, listed, error}`. `listed` names the
core and every present module with settings, from the shell's module listing alone; with
`module`, the answer holds that module's section only, and a module not in `listed` gets no
section and runs no command. A section is `{module, keys, error, fix, readonly, file,
count}`: `file` is the module's config file with the home folder written `~`, `count` its
drawn keys (not counting ui's `gateway.*`). Each key carries its field descriptor, its page
fields as `show --json` prints them, and:

- `json` and `default_json`: its value and its default as JSON text, so a page never reads
  TOML;
- `changed`: true when the value is not the default (a switch table: when any entry is on).
- `install`: on a key that is one of the module's install questions, `{question, answered,
  suggested}` as `show --json` gives it; null on every other key.

When the module's config file can't be read, the section holds `error`, `fix` and
`readonly` true, and its `keys` are the tables' rows alone; a save or write of one of them
runs, and of any other key is `failed` (a 422 on `set` and `unset`) with the error.

**`POST /api/settings/answer`** answers one install question: its body is `module`, `key`
and `answer` (`on` or `off`), and it runs `moxi config answer` with `--by ui`, answering as
`set` does. A locked key, a key the module's read doesn't mark as an install question and
one changed at the terminal are a 422 before any command; a key the read marks answered is
a 409, so an answer given elsewhere since the page read it is never overwritten.

**`GET /api/settings/review`** answers `{count, module}`: how many drawn install choices are
unanswered across the listed modules that declare install questions, read from those
modules alone, and the first module in the list's order holding one (null when none does).
The shell reads it for its line.

**`POST /api/settings/save`** writes one module's changes. Its body is `module` and four
lists of equal length, at most 64 items each: `keys`; `values`, each new value as JSON text
(at most 64 KiB, `""` for a reset); `resets`, true to unset the key; and `was`, the value
the page read, as JSON text. The body is at most 256 KiB. Lists of unequal length are a 400
naming `keys`.

The shell reads the module's schema once, with its own `show --json`, and takes from that
read alone whether a key is a setting of the module, its type, its value now and whether it
is changed at the terminal; nothing the request carries decides them. It answers `{saved_at,
results}`: `saved_at` the shell's time in epoch seconds, and per change `{key, outcome,
problem, fix, mark, warning, lines, finished}`, where `outcome` is one of:

- `saved`, or `unchanged` (an unset of a key the file did not hold);
- `refused`: not a setting of the module, locked, changed at the terminal, or refused by
  `moxi config`, with its `problem` and `fix`;
- `moved`: the value now is not `was`; `problem` holds the value now, as JSON text;
- `busy`: the settings file stayed locked; nothing was written;
- `failed`: with `warning`, the value was written and applying the module's units failed
  (`lines` are theirs, `fix` is `moxi install <module>`); with `finished` false, the command
  was stopped before it ended and may or may not have written; else `problem` says why
  nothing was written. When the schema read itself fails, every change is `failed` with its
  error and nothing runs.

`mark` is when the change applies, as the read marks the key. A save may take a while: each
command may run 20 s, and the handler holds none of the shell's worker threads meanwhile.

**`POST /api/settings/set` and `/unset`** keep their shapes. Each reads the module's schema
first, as a save does, and refuses a key that is not a setting of the module or that is
changed at the terminal with a 422; a read that fails is a 422 with its text and fix, and
one that does not end a 409. As with a save, the handler holds none of the shell's worker
threads while the read and the command run.

**`GET /api/gateway/state`** answers `{installed, switch, on, host, port, exposure,
reads_only, problem}` from the shell's gateway, with no new read of the tunnel: whether the
`gateway` extra is installed, `gateway.enabled` as the shell last read it, whether the
gateway serves, its address and `exposure` (`internet` or `tailnet`) when one is read,
`reads_only` unless the phone's confirmed acts are mounted, and, when the switch is on and
the gateway does not serve, `problem`, the first reason the shell has, or null.

**`POST /api/gateway/pair`** answers `until` beside `url`: when the pairing code ends, in
epoch seconds.
