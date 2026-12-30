"""The launch log: one SQLite file holding a row per launch, its session ids, its events and
the handoffs given or shown to it.

The store lives at `STATE/launcher.db`. It is opened with `moxi.store.connect`, built and
moved forward with `moxi.store.migrate`, and every write runs in one
`moxi.store.transaction`. A read-only open uses `moxi.store.connect_read_only` and reads
the log's existing schema. Schema version 1 has four tables:

- `launches`, a row per launch, keyed by its request id;
- `session_ids`, every session id a launch is known by (the one minted for it, and those a
  sender or the ready recorder learned), so `resolve` finds a launch from any of them;
- `events`, things that happened to a launch or a session, each a `kind` and a JSON detail;
- `picks`, the handoffs a launch was given or a seat took (`shown` is a pick of an older
  launcher, which recorded a handoff as picked when a seat's start showed it).

Schema version 2 adds the acts on a launched session and changes two things of version 1:

- `runs`, one row per act (a relaunch, an exit, a clear, a compact, a keep-warm ask), and
  `run_events`, what happened during one;
- `pending_compacts`, a compact a crossing asked for while another run was open, from
  when the launcher compacted a session at its context limit. Nothing writes or reads it
  now; `prune` empties it;
- `warm_holds`, the named holds that keep a launch warm;
- `exits`, one row per exit-session run, whatever its verdict;
- `session_ids` is keyed by the pair `(session_id, request_id)`, so a resumed session's id
  can belong to the launch that resumed it beside the one that started it; its rows are
  copied as they were, in the same order;
- `launches` gains `base_env_json`, null on every row made before version 2.

Schema version 3 adds `park_entries`, one row per session park or crash discovery says
belongs back in a slot, with at most one open entry per slot.

Schema version 4 adds `launches.fork_of`, the session id a fork launch (`moxi launcher
fork`) copied, null on every other row and on every row made before version 4.

Schema version 5 rebuilds `picks` so its `how` may also be `taken` (`moxi launcher handoff
take`), keeping every row and its order.

Schema version 6 adds `declarations`, one row per `moxi launcher declare` (`declare`), and
`launches.declaration`, the declaration a launch used, null on every other row and on
every row made before version 6. A declaration names the launch that used it, so one
declaration is used by one launch at most.

Schema version 7 adds the run queue's two tables (`queue_store`): `queue_jobs`, one row
per queued job with its settings, brief, state and runs, at most one job not yet ended per
`job_id`; and `queue_events`, what happened to a job, its notices among them, each notice
kept once by its `once_key`, with `told` recording how it was told, and `step_key` the
round step an event was made for (a JSON list: round, stage, step and the brief's
sha256), empty for every other event; an event of a step whose add was refused has no
job.

Schema version 8 adds a child launch's mark: `launches.child_of`, the session id of the
parent session that launched it as a child (`moxi_launcher.children`), `launches.child`,
the name it runs under, and `launches.lifetime`, when it ends; all three null on every
other row and on every row made before version 8.

Schema version 9 adds `queue_bases`, the run queue's fork-base registry
(`queue_store`): one row per base build, keyed by rotation entry, work and the
repository's canonical Git common directory, with the generation it was built for, why
it was built, its state (`building`, `ready`, `failed`) and the base job and session.

Schema version 10 rebuilds `queue_bases` so a build may also end `expired` (no longer
eligible: cold, unreadable or out of date) or `displaced` (ended for an ordinary job that
needed its lane or place), and adds `queue_base_demand`, one row per fork-base key that a
job sent fresh asked a base for: why (`first`, `expiry`, `generation`, `retry`), the job
that asked and its notify name, and when.

Schema version 11 rebuilds `launches` so its target may also be `acp`, the detached turns
ACP host. Every row and every foreign-key reference to it is kept.

Schema version 12 rebuilds `queue_bases` and `queue_base_demand` so the model written in
a fork-base table, empty when absent, joins each table's key. Existing rows get the empty
model and keep their ids, jobs and state.

Schema version 13 adds `base_file` to the fork-base registry's key, in `queue_bases` and
`queue_base_demand`: the SHA-256 of the base brief file a job named, empty for a table's
own base and on every row made before version 13.

Schema version 14 rebuilds `declarations` so its `kind` may also be `change`, a request to
change the launcher's allow list (`allow`), keeping every row, its order and its
`request_id` link, and adds the allow list's columns, null on every row made before
version 14: `allow`, the request's state (`listed`, `asked`, `untold`, `allowed`,
`refused`, `expired`); `allow_door`, the door it went to; `allow_ask` and `allow_to`, the
request's message id and the name it was sent as; `allow_told`, the id of the notice that
told the user; `allow_reply`, `allow_words`, `allow_by` and `allow_at`, the answer;
`allow_quoted_by` and `allow_quote_check`, a yes an agent quoted, or, with no
`allow_quoted_by`, that a chat relayed the user's words; `allow_why`, why no request
reached the user; and `allow_change`, a change's steps.

Schema version 15 rebuilds `declarations` again so its `kind` may also be `request`, a
module's request for one act of the user's (`approvals`), keeping every row, its order and
its `request_id` link, and adds four columns, null on every row made before version 15:
`allow_module`, the module that asks; `allow_digest`, its digest of the act;
`allow_question`, the module's words the user is asked; and `allow_command`, the act's
command as a JSON list of arguments.

Schema version 18 adds `launches.title`, the title the user gave a launch's session on its
row (`set_title`), shown over the name its tool knows it by; null on every other row and
on every row made before version 18. A resume or a relaunch that goes on with the same
session takes its predecessor's title (`insert`).

Each later version adds through `migrate`; no row of an earlier one is lost.

**A later step never moves a row's state back.** The states go forward in one order,
`spawning`, `started`, `ready`, `sending`, `first-sent`, and `failed` ends any of the first
four. Every state write is one conditional update naming the states it may leave, so a
write that comes late matches no row and changes nothing, whatever order the writes land
in. Facts that are not the state (the pid, the pane, session ids, events, the claim) are
written whatever the state.

**A value is never cut to fit.** A brief, `values_json` or `argv_json` past `CAP` bytes is
refused with `TooLarge`, naming the field.

The caller owns a connection's lifetime: open one with `connect`, use it, close it.
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import os
import secrets
import sqlite3
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, fields
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple

from moxi import exit as exits
from moxi import store
from moxi.paths import Layout

MODULE = "launcher"
FILE = "launcher.db"

#: The largest brief, `values_json` or `argv_json` the store keeps, in bytes.
CAP = 64 * 1024

#: Harnesses the launch command offers.
HARNESSES = (
    "antigravity",
    "claude",
    "codex",
    "copilot",
    "grok",
    "muse",
    "opencode",
    "pi",
)
#: Harnesses whose launches the launcher mints the session id for, before the start: the
#: session takes it (`--session-id`), and the launch is claimed and found by it.
MINTED = ("claude", "pi")
#: Harness-shaped run kinds the launch log can keep in addition to current agent
#: harnesses. `command` is the run queue's headless command process, not a harness the
#: launch command offers.
ROW_ONLY_HARNESSES = ("command",)
TARGETS = (
    "acp",
    "headless",
    "slot",
    "terminal",
)
PRESET_KINDS = ("seat", "project")
#: A launch's kind, as `LaunchRow.kind` decides it: the first that holds, in this order.
KINDS = ("fork", "child", "scratch", "seat", "project", "one-off")
#: The event a claim that moved to a new endpoint records.
RECLAIMED = "reclaimed"
#: The event a launch made from the page records, under its request id, when it is refused
#: before its row is written: no launch row exists to hold the refusal. Its detail is the
#: refusal's `code`, `row`, `problem` and `hint`.
LAUNCH_REFUSED = "launch-refused"
#: A ready changed the session id that stands in a launch.
SESSION_TOOK_OVER = "session-took-over"
#: Every state, in the order a launch moves through them; `failed` may end any but the last
#: of the others.
STATES = ("spawning", "started", "ready", "sending", "first-sent", "failed")
#: The states each state may be written from. Nothing leaves `first-sent` or `failed`.
LEAVES = {
    "started": ("spawning",),
    "ready": ("spawning", "started"),
    "sending": ("spawning", "started", "ready"),
    "first-sent": ("sending",),
    "failed": ("spawning", "started", "ready", "sending"),
}
#: The states a row may still be in when its launch is under way.
UNDER_WAY = ("spawning", "sending")
#: Where a session id came from. `load` is an id first learned when a new endpoint of the
#: session loaded (the session was cleared or compacted while its endpoint was replaced).
SOURCES = (
    "acp",
    "clear",
    "compact",
    "harness",
    "load",
    "minted",
    "resume",
    "sender",
    "startup",
)
#: How a handoff was picked: handed to a launch at insert (`given`), taken by its seat
#: (`taken`), or shown at a seat's start by an older launcher (`shown`, still read).
HOWS = ("given", "shown", "taken")
#: The facts a write may set whatever the state.
FACTS = ("pid", "pid_started", "pane_id", "slot")

#: What a run does.
RUN_KINDS = ("relaunch", "exit", "clear", "compact", "keep-warm")
#: A run's states, in the one order it moves through them.
RUN_STATES = ("armed", "waiting", "acting", "ended")
#: The states each run state may be written from; a run is inserted `armed` or `acting`.
#: A state may be written again from itself, which a job does right before it acts, to
#: learn that its run is still open. Nothing leaves `ended`.
RUN_LEAVES = {
    "waiting": ("armed", "waiting"),
    "acting": ("armed", "waiting", "acting"),
    "ended": ("armed", "waiting", "acting"),
}
#: The fields a run's state write may set beside the state.
RUN_FIELDS = ("job", "slot", "pane_id", "turn_number", "new_request_id", "outcome", "word",
              "detail", "repeats")
#: How long after its insert a run is never read as stale, in seconds: the time its
#: spawner has to start the job and record it.
RUN_GRACE_S = 60.0
#: The outcome and word of a run ended because its job is gone.
JOB_GONE = ("error", "job-gone")
#: The longest detail text a run keeps, in bytes; a longer one loses its front.
DETAIL_CAP = 4 * 1024
#: The most rows of one table `prune` deletes in one call.
PRUNE_LIMIT = 1000
#: How many of the log's newest rows `places` reads.
PLACES_SCAN = 500

SCHEMA_1 = """
CREATE TABLE launches (
  request_id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  actor TEXT NOT NULL,
  harness TEXT NOT NULL,
  preset_kind TEXT CHECK (preset_kind IN ('seat','project') OR preset_kind IS NULL),
  preset_name TEXT,
  target TEXT NOT NULL CHECK (target IN ('terminal','headless','slot')),
  slot TEXT,
  pane_id TEXT,
  cwd TEXT NOT NULL,
  project_key TEXT,
  identity TEXT,
  scope TEXT,
  session_id TEXT,
  values_json TEXT NOT NULL,
  argv_json TEXT NOT NULL,
  env_json TEXT NOT NULL,
  posture TEXT NOT NULL,
  brief TEXT,
  handoff_path TEXT,
  relaunch_of TEXT,
  resume_of TEXT,
  pid INTEGER,
  pid_started REAL,
  endpoint TEXT,
  state TEXT NOT NULL,
  reason TEXT,
  updated_at TEXT NOT NULL
);
CREATE TABLE session_ids (
  session_id TEXT PRIMARY KEY,
  request_id TEXT NOT NULL REFERENCES launches,
  source TEXT NOT NULL,
  seen_at TEXT NOT NULL
);
CREATE TABLE events (
  id INTEGER PRIMARY KEY,
  request_id TEXT,
  session_id TEXT,
  at TEXT NOT NULL,
  kind TEXT NOT NULL,
  detail_json TEXT NOT NULL
);
CREATE TABLE picks (
  path TEXT NOT NULL,
  key TEXT NOT NULL,
  session_id TEXT,
  request_id TEXT,
  how TEXT NOT NULL CHECK (how IN ('given','shown')),
  at TEXT NOT NULL
);
CREATE INDEX launches_session_id ON launches(session_id);
CREATE INDEX launches_created_at ON launches(created_at);
CREATE INDEX events_request_at ON events(request_id, at);
CREATE INDEX events_session_at ON events(session_id, at);
CREATE INDEX picks_key_at ON picks(key, at);
"""

SCHEMA_2 = """
ALTER TABLE launches ADD COLUMN base_env_json TEXT;
CREATE TABLE session_ids_new (
  session_id TEXT NOT NULL,
  request_id TEXT NOT NULL REFERENCES launches,
  source TEXT NOT NULL,
  seen_at TEXT NOT NULL,
  PRIMARY KEY (session_id, request_id)
);
INSERT INTO session_ids_new (rowid, session_id, request_id, source, seen_at)
  SELECT rowid, session_id, request_id, source, seen_at FROM session_ids ORDER BY rowid;
DROP TABLE session_ids;
ALTER TABLE session_ids_new RENAME TO session_ids;
CREATE INDEX session_ids_session_id ON session_ids(session_id);
CREATE TABLE runs (
  run_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('relaunch','exit','clear','compact','keep-warm')),
  mode TEXT NOT NULL,
  request_id TEXT NOT NULL REFERENCES launches,
  session_id TEXT NOT NULL,
  actor TEXT NOT NULL,
  handoff_path TEXT,
  slot TEXT,
  pane_id TEXT,
  turn_number INTEGER,
  new_request_id TEXT,
  repair_of TEXT,
  crossing_key TEXT UNIQUE,
  job TEXT,
  state TEXT NOT NULL CHECK (state IN ('armed','waiting','acting','ended')),
  outcome TEXT,
  word TEXT,
  detail TEXT,
  repeats INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX runs_open ON runs(request_id) WHERE state <> 'ended';
CREATE TABLE run_events (
  id INTEGER PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs,
  at TEXT NOT NULL,
  kind TEXT NOT NULL,
  detail_json TEXT NOT NULL
);
CREATE TABLE pending_compacts (
  request_id TEXT PRIMARY KEY REFERENCES launches,
  crossing_key TEXT NOT NULL,
  at TEXT NOT NULL
);
CREATE TABLE warm_holds (
  request_id TEXT NOT NULL REFERENCES launches,
  name TEXT NOT NULL,
  opened_at TEXT NOT NULL,
  released_at TEXT
);
CREATE UNIQUE INDEX warm_open ON warm_holds(request_id, name) WHERE released_at IS NULL;
CREATE TABLE exits (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  run_id TEXT REFERENCES runs,
  request_id TEXT NOT NULL,
  session_id TEXT NOT NULL,
  verdict TEXT NOT NULL,
  word TEXT,
  detail TEXT,
  slot TEXT,
  pane_id TEXT
);
CREATE INDEX runs_session_at ON runs(session_id, created_at);
CREATE INDEX runs_request_at ON runs(request_id, created_at);
CREATE INDEX run_events_run_at ON run_events(run_id, at);
CREATE INDEX exits_at ON exits(at);
CREATE INDEX launches_relaunch_of ON launches(relaunch_of);
CREATE INDEX launches_resume_of ON launches(resume_of);
"""

SCHEMA_3 = """
CREATE TABLE park_entries (
  entry_id TEXT PRIMARY KEY,
  park_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('park','crash')),
  created_at TEXT NOT NULL,
  actor TEXT NOT NULL,
  slot INTEGER NOT NULL,
  request_id TEXT NOT NULL,
  session_id TEXT NOT NULL,
  harness TEXT NOT NULL,
  holder TEXT NOT NULL,
  outcome TEXT CHECK (outcome IN ('exited','left-running','not-exited','crashed')
                      OR outcome IS NULL),
  detail TEXT,
  state TEXT NOT NULL CHECK (state IN ('open','restored','dropped')),
  restore_request_id TEXT,
  closed_at TEXT
);
CREATE UNIQUE INDEX park_open ON park_entries(slot) WHERE state = 'open';
CREATE INDEX park_entries_session ON park_entries(session_id);
CREATE INDEX park_entries_closed_at ON park_entries(closed_at);
"""

SCHEMA_4 = """
ALTER TABLE launches ADD COLUMN fork_of TEXT;
CREATE INDEX launches_fork_of ON launches(fork_of);
"""

SCHEMA_5 = """
CREATE TABLE picks_new (
  path TEXT NOT NULL,
  key TEXT NOT NULL,
  session_id TEXT,
  request_id TEXT,
  how TEXT NOT NULL CHECK (how IN ('given','shown','taken')),
  at TEXT NOT NULL
);
INSERT INTO picks_new (rowid, path, key, session_id, request_id, how, at)
  SELECT rowid, path, key, session_id, request_id, how, at FROM picks ORDER BY rowid;
DROP TABLE picks;
ALTER TABLE picks_new RENAME TO picks;
CREATE INDEX picks_key_at ON picks(key, at);
"""

SCHEMA_6 = """
CREATE TABLE declarations (
  declaration_id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  actor TEXT NOT NULL,
  actor_request_id TEXT,
  name TEXT NOT NULL,
  comms TEXT,
  seat INTEGER NOT NULL,
  new INTEGER NOT NULL,
  owner TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('lead','one-off')),
  approved TEXT,
  request_id TEXT UNIQUE,
  used_at TEXT
);
CREATE INDEX declarations_created_at ON declarations(created_at);
ALTER TABLE launches ADD COLUMN declaration TEXT;
"""

SCHEMA_7 = """
CREATE TABLE queue_jobs (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id TEXT NOT NULL,
  created_at TEXT NOT NULL,
  actor TEXT NOT NULL,
  work TEXT NOT NULL,
  harness TEXT NOT NULL,
  chain TEXT NOT NULL,
  notify TEXT,
  cwd TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('waiting','held','launching','running','continuing',
                                       'done','failed','removed')),
  reason TEXT,
  brief TEXT NOT NULL,
  settings_json TEXT NOT NULL,
  runs_json TEXT NOT NULL,
  entry TEXT,
  request_id TEXT,
  place TEXT,
  updated_at TEXT NOT NULL,
  ended_at TEXT
);
CREATE UNIQUE INDEX queue_jobs_unended ON queue_jobs(job_id)
  WHERE state NOT IN ('done','failed','removed');
CREATE INDEX queue_jobs_state ON queue_jobs(state, seq);
CREATE INDEX queue_jobs_request ON queue_jobs(request_id);
CREATE TABLE queue_events (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  job_seq INTEGER,
  job_id TEXT,
  kind TEXT NOT NULL,
  detail_json TEXT NOT NULL,
  once_key TEXT UNIQUE,
  told TEXT,
  step_key TEXT
);
CREATE INDEX queue_events_job ON queue_events(job_seq, at);
CREATE INDEX queue_events_step ON queue_events(step_key);
CREATE INDEX queue_events_at ON queue_events(at);
"""

SCHEMA_8 = """
ALTER TABLE launches ADD COLUMN child_of TEXT;
ALTER TABLE launches ADD COLUMN child TEXT;
ALTER TABLE launches ADD COLUMN lifetime TEXT;
CREATE INDEX launches_child_of ON launches(child_of);
"""

SCHEMA_9 = """
CREATE TABLE queue_bases (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry TEXT NOT NULL,
  work TEXT NOT NULL,
  common_dir TEXT NOT NULL,
  generation TEXT NOT NULL,
  oid TEXT NOT NULL,
  inputs_digest TEXT NOT NULL,
  rows_digest TEXT NOT NULL,
  cause TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('building','ready','failed')),
  why TEXT,
  job_seq INTEGER,
  job_id TEXT,
  request_id TEXT,
  session_id TEXT,
  started_at TEXT NOT NULL,
  ended_at TEXT
);
CREATE INDEX queue_bases_key ON queue_bases(entry, work, common_dir, id);
"""

SCHEMA_10 = """
CREATE TABLE queue_bases_new (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry TEXT NOT NULL,
  work TEXT NOT NULL,
  common_dir TEXT NOT NULL,
  generation TEXT NOT NULL,
  oid TEXT NOT NULL,
  inputs_digest TEXT NOT NULL,
  rows_digest TEXT NOT NULL,
  cause TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('building','ready','failed','expired','displaced')),
  why TEXT,
  job_seq INTEGER,
  job_id TEXT,
  request_id TEXT,
  session_id TEXT,
  started_at TEXT NOT NULL,
  ended_at TEXT
);
INSERT INTO queue_bases_new (id, entry, work, common_dir, generation, oid, inputs_digest,
  rows_digest, cause, state, why, job_seq, job_id, request_id, session_id, started_at,
  ended_at)
  SELECT id, entry, work, common_dir, generation, oid, inputs_digest, rows_digest, cause,
  state, why, job_seq, job_id, request_id, session_id, started_at, ended_at
  FROM queue_bases ORDER BY id;
DELETE FROM sqlite_sequence WHERE name = 'queue_bases_new';
INSERT INTO sqlite_sequence (name, seq)
  SELECT 'queue_bases_new', seq FROM sqlite_sequence WHERE name = 'queue_bases';
DROP TABLE queue_bases;
ALTER TABLE queue_bases_new RENAME TO queue_bases;
CREATE INDEX queue_bases_key ON queue_bases(entry, work, common_dir, id);
CREATE TABLE queue_base_demand (
  entry TEXT NOT NULL,
  work TEXT NOT NULL,
  common_dir TEXT NOT NULL,
  cause TEXT NOT NULL,
  job_id TEXT,
  notify TEXT,
  at TEXT NOT NULL,
  PRIMARY KEY (entry, work, common_dir)
);
"""

SCHEMA_11 = """
CREATE TABLE launches_new (
  request_id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  actor TEXT NOT NULL,
  harness TEXT NOT NULL,
  preset_kind TEXT CHECK (preset_kind IN ('seat','project') OR preset_kind IS NULL),
  preset_name TEXT,
  target TEXT NOT NULL CHECK (target IN ('terminal','headless','slot','acp')),
  slot TEXT,
  pane_id TEXT,
  cwd TEXT NOT NULL,
  project_key TEXT,
  identity TEXT,
  scope TEXT,
  session_id TEXT,
  values_json TEXT NOT NULL,
  argv_json TEXT NOT NULL,
  env_json TEXT NOT NULL,
  posture TEXT NOT NULL,
  brief TEXT,
  handoff_path TEXT,
  relaunch_of TEXT,
  resume_of TEXT,
  pid INTEGER,
  pid_started REAL,
  endpoint TEXT,
  state TEXT NOT NULL,
  reason TEXT,
  updated_at TEXT NOT NULL,
  base_env_json TEXT,
  fork_of TEXT,
  declaration TEXT,
  child_of TEXT,
  child TEXT,
  lifetime TEXT
);
INSERT INTO launches_new (
  rowid, request_id, created_at, actor, harness, preset_kind, preset_name, target, slot,
  pane_id, cwd, project_key, identity, scope, session_id, values_json, argv_json, env_json,
  posture, brief, handoff_path, relaunch_of, resume_of, pid, pid_started, endpoint, state,
  reason, updated_at, base_env_json, fork_of, declaration, child_of, child, lifetime)
  SELECT rowid, request_id, created_at, actor, harness, preset_kind, preset_name, target, slot,
  pane_id, cwd, project_key, identity, scope, session_id, values_json, argv_json, env_json,
  posture, brief, handoff_path, relaunch_of, resume_of, pid, pid_started, endpoint, state,
  reason, updated_at, base_env_json, fork_of, declaration, child_of, child, lifetime
  FROM launches ORDER BY rowid;
DROP TABLE launches;
ALTER TABLE launches_new RENAME TO launches;
CREATE INDEX launches_session_id ON launches(session_id);
CREATE INDEX launches_created_at ON launches(created_at);
CREATE INDEX launches_relaunch_of ON launches(relaunch_of);
CREATE INDEX launches_resume_of ON launches(resume_of);
CREATE INDEX launches_fork_of ON launches(fork_of);
CREATE INDEX launches_child_of ON launches(child_of);
"""

SCHEMA_12 = """
CREATE TABLE queue_bases_new (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry TEXT NOT NULL,
  work TEXT NOT NULL,
  common_dir TEXT NOT NULL,
  model TEXT NOT NULL,
  generation TEXT NOT NULL,
  oid TEXT NOT NULL,
  inputs_digest TEXT NOT NULL,
  rows_digest TEXT NOT NULL,
  cause TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('building','ready','failed','expired','displaced')),
  why TEXT,
  job_seq INTEGER,
  job_id TEXT,
  request_id TEXT,
  session_id TEXT,
  started_at TEXT NOT NULL,
  ended_at TEXT
);
INSERT INTO queue_bases_new (id, entry, work, common_dir, model, generation, oid,
  inputs_digest, rows_digest, cause, state, why, job_seq, job_id, request_id, session_id,
  started_at, ended_at)
  SELECT id, entry, work, common_dir, '', generation, oid, inputs_digest, rows_digest,
  cause, state, why, job_seq, job_id, request_id, session_id, started_at, ended_at
  FROM queue_bases ORDER BY id;
DELETE FROM sqlite_sequence WHERE name = 'queue_bases_new';
INSERT INTO sqlite_sequence (name, seq)
  SELECT 'queue_bases_new', seq FROM sqlite_sequence WHERE name = 'queue_bases';
DROP TABLE queue_bases;
ALTER TABLE queue_bases_new RENAME TO queue_bases;
CREATE INDEX queue_bases_key ON queue_bases(entry, work, common_dir, model, id);
CREATE TABLE queue_base_demand_new (
  entry TEXT NOT NULL,
  work TEXT NOT NULL,
  common_dir TEXT NOT NULL,
  model TEXT NOT NULL,
  cause TEXT NOT NULL,
  job_id TEXT,
  notify TEXT,
  at TEXT NOT NULL,
  PRIMARY KEY (entry, work, common_dir, model)
);
INSERT INTO queue_base_demand_new (entry, work, common_dir, model, cause, job_id, notify,
  at)
  SELECT entry, work, common_dir, '', cause, job_id, notify, at
  FROM queue_base_demand;
DROP TABLE queue_base_demand;
ALTER TABLE queue_base_demand_new RENAME TO queue_base_demand;
"""

SCHEMA_13 = """
ALTER TABLE queue_bases ADD COLUMN base_file TEXT NOT NULL DEFAULT '';
DROP INDEX queue_bases_key;
CREATE INDEX queue_bases_key ON queue_bases(entry, work, common_dir, model, base_file, id);
CREATE TABLE queue_base_demand_new (
  entry TEXT NOT NULL,
  work TEXT NOT NULL,
  common_dir TEXT NOT NULL,
  model TEXT NOT NULL,
  base_file TEXT NOT NULL DEFAULT '',
  cause TEXT NOT NULL,
  job_id TEXT,
  notify TEXT,
  at TEXT NOT NULL,
  PRIMARY KEY (entry, work, common_dir, model, base_file)
);
INSERT INTO queue_base_demand_new (entry, work, common_dir, model, cause, job_id, notify,
  at)
  SELECT entry, work, common_dir, model, cause, job_id, notify, at
  FROM queue_base_demand;
DROP TABLE queue_base_demand;
ALTER TABLE queue_base_demand_new RENAME TO queue_base_demand;
"""

SCHEMA_14 = """
CREATE TABLE declarations_new (
  declaration_id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  actor TEXT NOT NULL,
  actor_request_id TEXT,
  name TEXT NOT NULL,
  comms TEXT,
  seat INTEGER NOT NULL,
  new INTEGER NOT NULL,
  owner TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('lead','one-off','change')),
  approved TEXT,
  request_id TEXT UNIQUE,
  used_at TEXT,
  allow TEXT CHECK (allow IN ('listed','asked','untold','allowed','refused','expired')),
  allow_door TEXT,
  allow_ask TEXT,
  allow_to TEXT,
  allow_told TEXT,
  allow_reply TEXT,
  allow_words TEXT,
  allow_by TEXT,
  allow_at TEXT,
  allow_quoted_by TEXT,
  allow_quote_check TEXT,
  allow_why TEXT,
  allow_change TEXT
);
INSERT INTO declarations_new (rowid, declaration_id, created_at, actor, actor_request_id,
  name, comms, seat, new, owner, kind, approved, request_id, used_at)
  SELECT rowid, declaration_id, created_at, actor, actor_request_id, name, comms, seat, new,
  owner, kind, approved, request_id, used_at FROM declarations ORDER BY rowid;
DROP TABLE declarations;
ALTER TABLE declarations_new RENAME TO declarations;
CREATE INDEX declarations_created_at ON declarations(created_at);
"""

SCHEMA_15 = """
CREATE TABLE declarations_new (
  declaration_id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  actor TEXT NOT NULL,
  actor_request_id TEXT,
  name TEXT NOT NULL,
  comms TEXT,
  seat INTEGER NOT NULL,
  new INTEGER NOT NULL,
  owner TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('lead','one-off','change','request')),
  approved TEXT,
  request_id TEXT UNIQUE,
  used_at TEXT,
  allow TEXT CHECK (allow IN ('listed','asked','untold','allowed','refused','expired')),
  allow_door TEXT,
  allow_ask TEXT,
  allow_to TEXT,
  allow_told TEXT,
  allow_reply TEXT,
  allow_words TEXT,
  allow_by TEXT,
  allow_at TEXT,
  allow_quoted_by TEXT,
  allow_quote_check TEXT,
  allow_why TEXT,
  allow_change TEXT,
  allow_module TEXT,
  allow_digest TEXT,
  allow_question TEXT,
  allow_command TEXT
);
INSERT INTO declarations_new (rowid, declaration_id, created_at, actor, actor_request_id,
  name, comms, seat, new, owner, kind, approved, request_id, used_at, allow, allow_door,
  allow_ask, allow_to, allow_told, allow_reply, allow_words, allow_by, allow_at,
  allow_quoted_by, allow_quote_check, allow_why, allow_change)
  SELECT rowid, declaration_id, created_at, actor, actor_request_id, name, comms, seat, new,
  owner, kind, approved, request_id, used_at, allow, allow_door, allow_ask, allow_to,
  allow_told, allow_reply, allow_words, allow_by, allow_at, allow_quoted_by,
  allow_quote_check, allow_why, allow_change FROM declarations ORDER BY rowid;
DROP TABLE declarations;
ALTER TABLE declarations_new RENAME TO declarations;
CREATE INDEX declarations_created_at ON declarations(created_at);
"""

# Version 16: who a module's request tells of its answer (`allow_asker`, None for nobody)
# and which sessions were shown it, since when (`allow_shown`, JSON). A request recorded
# before keeps both NULL and is read as before: its declarer is told, and a typed yes
# counts from when it was asked.
SCHEMA_16 = """
ALTER TABLE declarations ADD COLUMN allow_asker TEXT;
ALTER TABLE declarations ADD COLUMN allow_shown TEXT;
"""

# Version 17: the parts of a module's request whose words go out in several messages
# (`allow_parts`, JSON): the door they went to, how many there are, and the message id
# of each part comms took. NULL on every other row, and on every row made before.
SCHEMA_17 = """
ALTER TABLE declarations ADD COLUMN allow_parts TEXT;
"""

# Version 18: the title the user gave a launch's session (`title`). NULL on every other
# row, and on every row made before.
SCHEMA_18 = """
ALTER TABLE launches ADD COLUMN title TEXT;
"""

#: The schema's steps, one per version; `PRAGMA user_version` counts those run.
STEPS: tuple[str, ...] = (SCHEMA_1, SCHEMA_2, SCHEMA_3, SCHEMA_4, SCHEMA_5, SCHEMA_6,
                          SCHEMA_7, SCHEMA_8, SCHEMA_9, SCHEMA_10, SCHEMA_11, SCHEMA_12,
                          SCHEMA_13, SCHEMA_14, SCHEMA_15, SCHEMA_16, SCHEMA_17,
                          SCHEMA_18)


def _migrate(conn: sqlite3.Connection) -> None:
    """Run `STEPS` with foreign keys off, as table rebuilds need, then restore them and
    check that no reference broke on the way. A reference an older launcher left broken
    stays as it was. A store already at the last step gets only the core's claim
    (`moxi.store.migrate` at the current version): an installed launcher takes the store
    as its own, without waiting for the lock or failing the open."""
    if conn.execute("PRAGMA user_version").fetchone()[0] == len(STEPS):
        store.migrate(conn, STEPS)
        return
    foreign_keys = bool(conn.execute("PRAGMA foreign_keys").fetchone()[0])
    if foreign_keys:
        conn.execute("PRAGMA foreign_keys = OFF")
    broken = set(conn.execute("PRAGMA foreign_key_check"))
    try:
        store.migrate(conn, STEPS)
    finally:
        if foreign_keys:
            conn.execute("PRAGMA foreign_keys = ON")
    for row in conn.execute("PRAGMA foreign_key_check"):
        if row not in broken:
            raise store.StoreError(
                f"the launch log's migration left a broken reference in {row[0]}")


class TooLarge(store.StoreError):
    """A value is past the store's cap. It is refused, never cut."""

    exit_code = exits.REFUSED

    def __init__(self, field: str, size: int, largest: tuple[str, int] | None = None):
        self.field = field
        self.size = size
        self.largest = largest
        part = (f", the largest part {largest[0]} ({largest[1]} bytes)"
                if largest is not None else "")
        super().__init__(f"{field} is {size} bytes, past the launch log's cap of {CAP}"
                         f"{part}; it is refused, not cut")


class Busy(store.StoreError):
    """The store's write lock was held past the busy timeout. Trying again may work."""

    exit_code = exits.TEMPFAIL


class RunOpen(store.StoreError):
    """The launch already has an open run; a second act loses at insert. `run` is the
    open one."""

    exit_code = exits.REFUSED

    def __init__(self, run: Run):
        self.run = run
        super().__init__(f"launch {run.request_id} has an open {run.kind} run, {run.run_id} "
                         f"({run.state})")


class SessionTaken(store.StoreError):
    """The session id given for a launch already belongs to another launch."""

    exit_code = exits.REFUSED

    def __init__(self, session_id: str, request_id: str):
        self.session_id = session_id
        self.request_id = request_id
        super().__init__(f"session id {session_id} already belongs to launch {request_id}")


class DeclarationUsed(store.StoreError):
    """A launch's declaration is unknown or another launch used it."""

    exit_code = exits.REFUSED

    def __init__(self, declaration: str):
        self.declaration = declaration
        super().__init__(f"declaration {declaration} is unknown or another launch used it")


class SessionLive(store.StoreError):
    """A resume met another launch of the same session that is still starting or whose
    process runs: two resumes of one session never both launch. `holder` is that launch's
    row, and `how` is `starting` or `live`."""

    exit_code = exits.REFUSED

    def __init__(self, session_id: str, holder: LaunchRow, how: str):
        self.session_id = session_id
        self.holder = holder
        self.how = how
        said = "is still starting it" if how == "starting" else "runs it"
        super().__init__(f"session {session_id}: launch {holder.request_id} {said}")


@dataclass(frozen=True)
class LaunchRow:
    """One `launches` row, its columns by name.

    `newest_session_id` is set only by `resolve`: the session id this launch was last
    known by, which after a clear or a compaction is not the one it started with.
    `base_env_json` is null on a row made before schema version 2. `fork_of` is the
    session id a fork launch copied, null on any other launch. `declaration` is the id of
    the declaration the launch used (`run --declaration`), null on any other launch.
    `child_of`, `child` and `lifetime` mark a child launch: its parent's session id, the
    name it runs under and when it ends; null on any other launch. `title` is the title
    the user gave the launch's session (`set_title`), null when none was given.
    """

    request_id: str
    created_at: str
    actor: str
    harness: str
    preset_kind: str | None
    preset_name: str | None
    target: str
    slot: str | None
    pane_id: str | None
    cwd: str
    project_key: str | None
    identity: str | None
    scope: str | None
    session_id: str | None
    values_json: str
    argv_json: str
    env_json: str
    posture: str
    brief: str | None
    handoff_path: str | None
    relaunch_of: str | None
    resume_of: str | None
    pid: int | None
    pid_started: float | None
    endpoint: str | None
    state: str
    reason: str | None
    updated_at: str
    base_env_json: str | None = None
    fork_of: str | None = None
    declaration: str | None = None
    child_of: str | None = None
    child: str | None = None
    lifetime: str | None = None
    title: str | None = None
    newest_session_id: str | None = None

    @property
    def values(self) -> dict[str, Any]:
        return json.loads(self.values_json)

    @property
    def argv(self) -> list[str]:
        return json.loads(self.argv_json)

    @property
    def env(self) -> dict[str, str]:
        return json.loads(self.env_json)

    @property
    def kind(self) -> str:
        """The launch's kind, the first of `KINDS` that holds: `fork` for a launch that
        forked another session (`fork_of` set), since it copies that session's whole
        transcript; `child` for a fresh child launch (`child_of` set, or the `child` name
        alone for a child a caller launched with no parent, and no `fork_of`);
        `scratch` when it works in a scratch folder, whatever its preset;
        `seat` for a seat preset; `project` when it names a project, by a project preset
        or a project key; else `one-off`. Scratch comes before the presets so that a seat
        launched in a scratch folder, as a test tool does, reads as scratch."""
        if self.fork_of:
            return "fork"
        if self.child_of or self.child:
            return "child"
        if self.values.get("scratch"):
            return "scratch"
        if self.preset_kind == "seat":
            return "seat"
        if self.preset_kind == "project" or self.project_key:
            return "project"
        return "one-off"

    @property
    def base_env(self) -> dict[str, str | None] | None:
        """The base environment recorded for the launch, or None when none was. A
        credential that was set at launch is there with None in place of its value."""
        return None if self.base_env_json is None else json.loads(self.base_env_json)

    def stale(self, after_s: float, now: datetime | None = None) -> bool:
        """Whether the row is still `spawning` or `sending` more than `after_s` seconds
        after it was made. The row is never rewritten; it only reads as stale."""
        if self.state not in UNDER_WAY:
            return False
        now = now or datetime.now(timezone.utc)
        return (now - parse_time(self.created_at)).total_seconds() > after_s

    def as_json(self, *, stale_after: float | None = None,
                now: datetime | None = None) -> dict[str, Any]:
        """The row as a JSON object: every column, the JSON columns expanded, and `stale`
        when `stale_after` is given."""
        out = {f.name: getattr(self, f.name) for f in fields(self)
               if f.name != "newest_session_id"}
        out["values_json"] = self.values
        out["argv_json"] = self.argv
        out["env_json"] = self.env
        out["base_env_json"] = self.base_env
        if stale_after is not None:
            out["stale"] = self.stale(stale_after, now)
        return out


COLUMNS = tuple(f.name for f in fields(LaunchRow) if f.name != "newest_session_id")
_SELECT = "SELECT " + ", ".join(COLUMNS) + " FROM launches"

#: The launch value that holds the caller's unit while its run was on.
RUN_UNIT = "run_unit"


class Inserted(NamedTuple):
    """What `insert` did: the row now stored, and whether this call made it."""

    row: LaunchRow
    new: bool


@dataclass(frozen=True)
class Event:
    id: int
    request_id: str | None
    session_id: str | None
    at: str
    kind: str
    detail: dict[str, Any]


# -- opening ---------------------------------------------------------------------------


def path(env: Mapping[str, str] | None = None) -> Path:
    """Where the launch log lives: `launcher.db` in the launcher's state directory."""
    return Layout(MODULE).state_dir(env) / FILE


class NoLaunchLog(store.StoreError):
    """`connect(create=False)` found no launch log: the file is missing, or holds no
    launch log yet. Nothing was launched."""


def connect(db: str | Path | None = None, *, env: Mapping[str, str] | None = None,
            create: bool = True, read_only: bool = False,
            timeout: float = 5.0) -> sqlite3.Connection:
    """Open the launch log and bring its schema up to date.

    `db` defaults to `path(env)`. With `create=False` nothing is created: a missing store
    raises `NoLaunchLog`, and so does a file that holds no schema yet (an empty file, or
    one another process has only just created), which is left as it is; both say nothing
    was launched. A store at an older schema version is still moved forward, unless this
    code may not upgrade it (`moxi.store.StoreUpgradeRefused`, a `StoreTooNew` with its
    own words). A store written by a newer launcher raises `moxi.store.StoreTooNew`, and
    any other failure to open one (a lock held past `timeout`, a corrupt file, a
    permission error) its own error. With `read_only`, the connection reads the schema
    as it is and never creates or migrates the log.
    """
    where = path(env) if db is None else db
    if read_only:
        create = False
    try:
        if read_only:
            conn = store.connect_read_only(where, timeout_s=timeout)
        else:
            conn = store.connect(where, create=create, timeout_s=timeout)
    except store.StoreError as exc:
        if not create and not isinstance(exc, store.StoreTooNew) \
                and not os.path.exists(where):
            raise NoLaunchLog(f"{where} does not exist") from exc
        raise
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if not create and version == 0:
            raise NoLaunchLog(f"{where} holds no launch log yet")
        if version > len(STEPS):  # refused before any lock is asked for
            raise store.StoreTooNew(str(where), version, len(STEPS))
        if not read_only:
            _migrate(conn)
    except BaseException:
        conn.close()
        raise
    return conn


# -- writing ---------------------------------------------------------------------------


def now() -> str:
    """The time now, UTC, as the store writes it."""
    return stamp(datetime.now(timezone.utc))


def stamp(moment: datetime) -> str:
    """`moment` as the store writes times: UTC ISO 8601 to the microsecond, with `Z`, so
    times sort as text."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_time(text: str) -> datetime:
    """A time as the store or a caller writes it; one with no zone is read as UTC."""
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


@contextmanager
def _writing(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """One write transaction; a write lock held past the busy timeout raises `Busy`.
    Inside another one (`writing`) the block joins it: the outer one commits or rolls back
    both."""
    if conn.in_transaction:
        yield conn
        return
    try:
        with store.transaction(conn):
            yield conn
    except sqlite3.OperationalError as exc:
        if _busy(exc):
            raise Busy(f"the launch log is busy: {exc}") from exc
        raise


def writing(conn: sqlite3.Connection) -> AbstractContextManager[sqlite3.Connection]:
    """One write transaction over several of this module's writes, which stand or fall
    together. Raises `Busy` when the write lock is held past the busy timeout."""
    return _writing(conn)


def _busy(error: sqlite3.OperationalError) -> bool:
    code = getattr(error, "sqlite_errorcode", None)
    if code is not None:
        return code & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
    text = str(error).lower()
    return "locked" in text or "busy" in text


def _encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _check_size(field: str, text: str | None) -> None:
    if text is not None and (size := len(text.encode("utf-8"))) > CAP:
        raise TooLarge(field, size)


def insert(conn: sqlite3.Connection, *, request_id: str, by: str, harness: str,
           target: str, cwd: str, values: Mapping[str, Any], argv: Sequence[str],
           env: Mapping[str, str], posture: str, session_id: str | None = None,
           preset_kind: str | None = None, preset_name: str | None = None,
           slot: str | None = None, project_key: str | None = None,
           identity: str | None = None, scope: str | None = None,
           brief: str | None = None, handoff_path: str | None = None,
           handoff_key: str | None = None, relaunch_of: str | None = None,
           resume_of: str | None = None, base_env: Mapping[str, str | None] | None = None,
           fork_of: str | None = None, starting_s: float | None = None,
           declaration: str | None = None, child_of: str | None = None,
           child: str | None = None, lifetime: str | None = None,
           declaration_check: Callable[[Declaration | None], BaseException | None]
           | None = None,
           at: str | None = None) -> Inserted:
    """Write a launch's row in state `spawning`, before anything is started.

    One transaction, with `synchronous=FULL` so the row is on disk before the spawn,
    writes the row, the `minted` session id of a Claude launch, and, when a handoff is
    given and `handoff_key` names the key it is filed under, its `given` pick.

    A request id already in the store writes nothing: the stored row comes back with
    `new` false, and the caller starts nothing, since that row's spawn may have run.

    A resume (`resume_of` set) keeps the session id it resumes: that id may already
    belong to the launch it resumes, and joins `session_ids` again for this launch with
    source `resume`, for a Codex thread as for Claude. Any other launch holding it is
    `SessionTaken`. The same transaction refuses the resume, `SessionLive`, while any
    launch holding the id is still starting (`spawning` with no process recorded, made
    less than `starting_s` ago: `stale_after_s()` when None) or its recorded process or
    claimed endpoint runs, so two resumes of one session at once launch it once.

    `fork_of` is the session id a fork launch copies (`moxi launcher fork`); the fork's
    own session id is minted for it, like any new launch's.

    `child_of`, `child` and `lifetime` mark a child launch (`LaunchRow`).

    A resume or a relaunch takes the title of the launch it goes on from (`resume_of`,
    else `relaunch_of`) when it is the same session going on: its fork mark and its child
    mark are the predecessor's, or unset. A fresh child that reuses its parent's session
    is another session, and keeps no title of the parent's.

    `declaration` is the id of the declaration the launch uses (`run --declaration`). The
    same transaction reads it and hands it, or None when there is none, to
    `declaration_check`, which returns the refusal to raise, or None; then it writes the
    row with the declaration and marks the declaration used by this launch. A declaration
    some other launch used, even one that won the race since the check, raises
    `DeclarationUsed`. Nothing is written when either refuses.

    `env` holds the stamped literals only, never a secret; `base_env` the child's values
    for the recorded names (`compose.common.base_env`), recorded so a replay can start
    from them, with None for each credential that was set and never its value. Raises `TooLarge` for a value
    past `CAP`, `SessionTaken` when the session id is another launch's, `Busy` when the
    write lock is held past the timeout, and `ValueError` for a harness, target or preset
    kind the store doesn't know, or a launch of a `MINTED` harness with no session id.
    """
    if harness not in (*HARNESSES, *ROW_ONLY_HARNESSES):
        raise ValueError(f"unknown harness {harness!r}")
    if target not in TARGETS:
        raise ValueError(f"unknown target {target!r}")
    if preset_kind is not None and preset_kind not in PRESET_KINDS:
        raise ValueError(f"unknown preset kind {preset_kind!r}")
    if harness in MINTED and target != "acp" and not session_id:
        raise ValueError(f"a {harness} launch needs the session id minted for it")
    values_json = _encode(dict(values))
    argv_json = _encode(list(argv))
    env_json = _encode(dict(env))
    _check_size("brief", brief)
    _check_size("values_json", values_json)
    _check_size("argv_json", argv_json)
    at = at or now()
    if resume_of is not None and session_id and starting_s is None:
        starting_s = stale_after_s()
    row = {
        "request_id": request_id, "created_at": at, "actor": by, "harness": harness,
        "preset_kind": preset_kind, "preset_name": preset_name, "target": target,
        "slot": slot, "pane_id": None, "cwd": cwd, "project_key": project_key,
        "identity": identity, "scope": scope, "session_id": session_id,
        "values_json": values_json, "argv_json": argv_json, "env_json": env_json,
        "posture": posture, "brief": brief, "handoff_path": handoff_path,
        "relaunch_of": relaunch_of, "resume_of": resume_of, "pid": None,
        "pid_started": None, "endpoint": None, "state": "spawning", "reason": None,
        "updated_at": at,
        "base_env_json": None if base_env is None else _encode(dict(base_env)),
        "fork_of": fork_of, "declaration": declaration,
        "child_of": child_of, "child": child, "lifetime": lifetime, "title": None,
    }
    conn.execute("PRAGMA synchronous = FULL")
    try:
        with _writing(conn):
            if (stored := get(conn, request_id)) is not None:
                return Inserted(stored, new=False)
            if session_id:
                holders = [r[0] for r in conn.execute(
                    "SELECT request_id FROM session_ids WHERE session_id = ?",
                    (session_id,))]
                if holders and not (resume_of is not None and resume_of in holders):
                    raise SessionTaken(session_id, holders[0])
                if resume_of is not None:
                    for holder in holders:
                        held = get(conn, holder)
                        how = _running(held, parse_time(at), starting_s or 0.0)
                        if how is not None:
                            raise SessionLive(session_id, held, how)
            if (before := resume_of or relaunch_of) is not None:
                row["title"] = _carried_title(get(conn, before), row)
            if declaration is not None and declaration_check is not None:
                refused = declaration_check(get_declaration(conn, declaration))
                if refused is not None:
                    raise refused
            conn.execute(f"INSERT INTO launches ({', '.join(COLUMNS)}) "
                         f"VALUES ({', '.join('?' * len(COLUMNS))})",
                         [row[name] for name in COLUMNS])
            if declaration is not None and conn.execute(
                    "UPDATE declarations SET request_id = ?, used_at = ? "
                    "WHERE declaration_id = ? AND request_id IS NULL",
                    (request_id, at, declaration)).rowcount != 1:
                raise DeclarationUsed(declaration)
            if session_id and ((harness in MINTED and target != "acp")
                               or resume_of is not None):
                conn.execute("INSERT INTO session_ids (session_id, request_id, source, "
                             "seen_at) VALUES (?, ?, ?, ?)",
                             (session_id, request_id,
                              "resume" if resume_of is not None else "minted", at))
            if handoff_path and handoff_key:
                conn.execute("INSERT INTO picks (path, key, session_id, request_id, how, at) "
                             "VALUES (?, ?, ?, ?, 'given', ?)",
                             (handoff_path, handoff_key, session_id, request_id, at))
    finally:
        conn.execute("PRAGMA synchronous = NORMAL")
    return Inserted(LaunchRow(**row), new=True)


def _carried_title(before: LaunchRow | None, row: Mapping[str, Any]) -> str | None:
    """The title a resume or relaunch `row` takes from the launch `before` it, or None
    when it is another session: a fork or child mark set and not `before`'s."""
    if before is None or before.title is None:
        return None
    if row["fork_of"] is not None and row["fork_of"] != before.fork_of:
        return None
    if (row["child_of"], row["child"]) not in ((None, None), (before.child_of, before.child)):
        return None
    return before.title


def _running(row: LaunchRow, at: datetime, starting_s: float) -> str | None:
    """`starting` when the launch `row` is still `spawning` with no process recorded,
    made less than `starting_s` before `at`; `live` when its recorded process, or the
    endpoint that claimed it, runs; else None."""
    from moxi import proc

    if row.pid:
        if row.pid_started is None:
            alive = proc.identity(row.pid) is not None
        else:
            alive = proc.alive(proc.ProcId(row.pid, row.pid_started))
        if alive:
            return "live"
    elif row.state == "spawning" and (
            at - parse_time(row.created_at)).total_seconds() < starting_s:
        return "starting"
    if row.endpoint and not endpoint_gone(row.endpoint):
        return "live"
    return None


def set_state(conn: sqlite3.Connection, request_id: str, state: str, *,
              reason: str | None = None, leaving: Iterable[str] | None = None,
              at: str | None = None, **facts: Any) -> bool:
    """Move a launch's row to `state`, and say whether it moved.

    The row moves only from a state `state` may be written from (`LEAVES`), narrowed to
    `leaving` when it is given; a row in any other state is left as it is, so a write that
    comes after a later one changes nothing. `reason`, a short code, is written with the
    state. `facts` (any of `FACTS`) are written in the same transaction whatever the
    state.
    """
    if state not in LEAVES:
        raise ValueError(f"no row is moved to {state!r}")
    allowed = LEAVES[state]
    if leaving is not None:
        leaving = tuple(leaving)
        if bad := [s for s in leaving if s not in allowed]:
            raise ValueError(f"{state} is never written from {', '.join(bad)}")
        allowed = leaving
    at = at or now()
    with _writing(conn):
        return _move_state(conn, request_id, state, reason=reason, leaving=allowed,
                           at=at, **facts)


def _move_state(conn: sqlite3.Connection, request_id: str, state: str, *,
                reason: str | None, leaving: Iterable[str], at: str,
                **facts: Any) -> bool:
    """Move a launch row while the caller holds its store's write transaction."""
    allowed = tuple(leaving)
    _write_facts(conn, request_id, facts, at)
    cursor = conn.execute(
        f"UPDATE launches SET state = ?, reason = ?, updated_at = ? "
        f"WHERE request_id = ? AND state IN ({', '.join('?' * len(allowed))})",
        (state, reason, at, request_id, *allowed))
    return cursor.rowcount == 1


def set_facts(conn: sqlite3.Connection, request_id: str, *, at: str | None = None,
              **facts: Any) -> bool:
    """Write facts (any of `FACTS`) to a launch's row whatever its state, and say whether
    the row exists."""
    with _writing(conn):
        return _write_facts(conn, request_id, facts, at or now())


def set_title(conn: sqlite3.Connection, request_id: str,
              title: str | None) -> LaunchRow | None:
    """Keep `title` as the title of a launch's session, or clear it with None or an empty
    title, and return the row as it now is; None when no launch has `request_id`. Only
    the title is written: the launch's name, identity, state and `updated_at` stay."""
    with _writing(conn):
        cursor = conn.execute("UPDATE launches SET title = ? WHERE request_id = ?",
                              (title or None, request_id))
        if cursor.rowcount != 1:
            return None
        return get(conn, request_id)


def add_values(conn: sqlite3.Connection, request_id: str, *, at: str | None = None,
               **values: Any) -> bool:
    """Set keys of a launch's recorded values (`values_json`), each other key kept, and
    say whether the row exists. The launch's process writes what it learns after the
    insert this way, such as its waiter."""
    with _writing(conn):
        found = conn.execute("SELECT values_json FROM launches WHERE request_id = ?",
                             (request_id,)).fetchone()
        if found is None:
            return False
        merged = _encode({**json.loads(found[0]), **values})
        _check_size("values_json", merged)
        conn.execute("UPDATE launches SET values_json = ?, updated_at = ? "
                     "WHERE request_id = ?", (merged, at or now(), request_id))
        return True


def _write_facts(conn: sqlite3.Connection, request_id: str, facts: Mapping[str, Any],
                 at: str) -> bool:
    if bad := [name for name in facts if name not in FACTS]:
        raise ValueError(f"not a fact of a launch: {', '.join(bad)}")
    if not facts:
        return False
    names = list(facts)
    cursor = conn.execute(
        f"UPDATE launches SET {', '.join(f'{n} = ?' for n in names)}, updated_at = ? "
        "WHERE request_id = ?", (*(facts[n] for n in names), at, request_id))
    return cursor.rowcount == 1


def learn_session(conn: sqlite3.Connection, request_id: str, session_id: str,
                  source: str, *, at: str | None = None, replace_load: bool = False) -> bool:
    """Record a session id a launch is known by, whatever its state, and say whether it is
    new.

    The id joins `session_ids` unless it is there already, and becomes the row's
    `session_id` when the row has none. An id another launch is known by stays that
    launch's: it joins nothing and the row's column is left as it is, so `resolve` and
    the claim read the same owner. The table is keyed by the pair, which would hold the id
    for both; this write keeps it with the launch that has it, except for a resume: a
    launch made to resume (`resume_of` set) learns a `resume` id whoever holds it, and
    `resolve` then finds it, the newest. A pair already there is left as it is, but for
    `replace_load`: a pair learned at `load` then takes `source`, which the ready recorder
    asks for at a `ready` of the id its own endpoint's `load` added. The state is not
    touched.
    """
    if source not in SOURCES:
        raise ValueError(f"unknown session id source {source!r}")
    at = at or now()
    with _writing(conn):
        row = get(conn, request_id)
        if row is None:
            return False
        shared = source == "resume" and row.resume_of is not None
        cursor = conn.execute(
            "INSERT OR IGNORE INTO session_ids (session_id, request_id, source, seen_at) "
            "SELECT ?, ?, ?, ? WHERE ? OR NOT EXISTS (SELECT 1 FROM session_ids "
            "WHERE session_id = ? AND request_id <> ?)",
            (session_id, request_id, source, at, shared, session_id, request_id))
        added = cursor.rowcount == 1
        if replace_load and not added:
            conn.execute("UPDATE session_ids SET source = ? WHERE session_id = ? "
                         "AND request_id = ? AND source = 'load'",
                         (source, session_id, request_id))
        conn.execute("UPDATE launches SET session_id = ?, updated_at = ? "
                     "WHERE request_id = ? AND session_id IS NULL AND EXISTS ("
                     "SELECT 1 FROM session_ids WHERE session_id = ? AND request_id = ?)",
                     (session_id, at, request_id, session_id, request_id))
        return added


def claim(conn: sqlite3.Connection, request_id: str, *, harness: str,
          session_id: str | None, endpoint: str, parent: Any = None,
          at: str | None = None) -> LaunchRow | None:
    """Claim a launch for the turns endpoint `endpoint`, whose parent process is `parent`
    (a `moxi.proc.ProcId`, or None when it is unknown), and return the row when the launch
    is that endpoint's, else None.

    A launch belongs to the one session process the launcher started for it. The first
    endpoint whose event matches the row claims it: the same harness, and for Claude or Pi
    the session id minted for the launch; for Codex a launch composed for turns' host whose id
    is not known yet, or is the id the sender learned. One conditional update writes the
    claim, so of two endpoints only the first wins. Any other endpoint carrying the
    launch's stamp (a session started from inside the launched one) gets None.

    A held launch is claimed again only when the endpoint holding it is gone: its process
    has ended (`endpoint_gone`), never that it did not answer once. Then:

    - **Claude: by parent.** The new endpoint's parent must be the launch's own `claude`,
      the row's `pid` and `pid_started` (`is_launch_parent`). Claude Code starts every
      endpoint of a session as a direct child of that session's `claude`, and starts a new
      one for the same session when its plugins reload, so the launch follows its session
      across a reload, before or after a `/clear`. A session started from inside the
      launched one (an agent's `claude -p`, a `claude --resume` in a subshell) runs in
      another `claude` process, so its endpoint is that process's child and never takes
      the launch, whatever session id it names. No session id moves a Claude claim. A row
      with no `pid_started` never moves.
    - **Codex: by a known id.** The new endpoint's event names a session id the launch is
      known by: the row's own, or any recorded for it in `session_ids`.

    The claim moves in one conditional update on the held endpoint, so of two new
    endpoints only one takes it, and a `reclaimed` event records the move; a Claude move's
    detail says `"by": "parent"`.
    """
    if harness not in HARNESSES:
        return None
    moment = at or now()
    with _writing(conn):
        conn.execute(
            "UPDATE launches SET endpoint = ?, updated_at = ? "
            "WHERE request_id = ? AND harness = ? AND endpoint IS NULL "
            "AND (target = 'acp' OR harness <> 'codex' "
            "     OR json_extract(values_json, '$.mode') = 'host') "
            "AND (target = 'acp' OR session_id = ? "
            "     OR (session_id IS NULL AND harness = 'codex'))",
            (endpoint, moment, request_id, harness, session_id))
        row = get(conn, request_id)
        held = row.endpoint if row is not None else None
        if held is not None and held != endpoint and row.harness == harness:
            if row.target == "acp":
                moves = (session_id is not None and _known_by(conn, row, session_id)
                         and endpoint_gone(held))
                detail = {"endpoint": endpoint, "was": held}
            elif harness == "claude":
                moves = is_launch_parent(row, parent) and endpoint_gone(held)
                detail = {"endpoint": endpoint, "was": held, "by": "parent"}
            else:
                moves = (session_id is not None and _known_by(conn, row, session_id)
                         and endpoint_gone(held))
                detail = {"endpoint": endpoint, "was": held}
            if moves:
                moved = conn.execute(
                    "UPDATE launches SET endpoint = ?, updated_at = ? "
                    "WHERE request_id = ? AND endpoint = ?",
                    (endpoint, moment, request_id, held))
                if moved.rowcount == 1:
                    conn.execute(
                        "INSERT INTO events (request_id, session_id, at, kind, detail_json) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (request_id, session_id, moment, RECLAIMED, _encode(detail)))
                    row = get(conn, request_id)
    return row if row is not None and row.endpoint == endpoint else None


def is_launch_parent(row: LaunchRow, parent: Any) -> bool:
    """Whether the process `parent` (a `moxi.proc.ProcId`) is the launch's own process,
    the row's `pid` and `pid_started`: the same pid, and both name the one live process,
    each start time within `moxi.proc.alive`'s tolerance of its own. Never by pid alone, so
    a pid given to another process since never matches. False for a row with no
    `pid_started` and for an unknown parent."""
    from moxi import proc

    if parent is None or row.pid is None or row.pid_started is None:
        return False
    if parent.pid != row.pid:
        return False
    return proc.alive(proc.ProcId(row.pid, row.pid_started)) and proc.alive(parent)


def held_by_sibling(row: LaunchRow, endpoint: str, parent: Any) -> str | None:
    """The endpoint holding the Claude launch `row` when it is a live sibling of the
    endpoint `endpoint`, whose parent is `parent`: both are children of the launch's own
    `claude` (`is_launch_parent`), and the held one has not ended. That is the moment
    Claude Code replaces a session's endpoint, the new one started before the old one has
    ended. None otherwise, a nested session's endpoint among them."""
    from moxi import proc

    held = row.endpoint
    if (row.harness != "claude" or row.target == "acp" or held is None or held == endpoint
            or not is_launch_parent(row, parent) or endpoint_gone(held)):
        return None
    parsed = parse_endpoint(held)
    if parsed is None or proc.parent(parsed[0]) != row.pid:
        return None
    return held


def _known_by(conn: sqlite3.Connection, row: LaunchRow, session_id: str) -> bool:
    """Whether the launch `row` is known by `session_id`: its own, or one recorded for it."""
    if row.session_id == session_id:
        return True
    return conn.execute("SELECT 1 FROM session_ids WHERE session_id = ? AND request_id = ?",
                        (session_id, row.request_id)).fetchone() is not None


def parse_endpoint(endpoint: str) -> tuple[int, float | None] | None:
    """The pid and start time a claim names, from its text `<pid>@<start time>`
    (`listeners.endpoint_id`); the start time is None for a claim named by its pid alone,
    its start time unread. None for text that is neither."""
    pid_text, sep, started_text = endpoint.partition("@")
    try:
        return int(pid_text), (float(started_text) if sep else None)
    except ValueError:
        return None


def endpoint_gone(endpoint: str) -> bool:
    """Whether the endpoint process a claim names has ended: no process with that pid and
    start time runs (start times within `moxi.proc.alive`'s tolerance), or, for a claim
    named by its pid alone, no process has that pid. A name `parse_endpoint` can't read is
    never gone."""
    from moxi import proc

    parsed = parse_endpoint(endpoint)
    if parsed is None:
        return False
    pid, started = parsed
    if started is None:
        return proc.identity(pid) is None
    return not proc.alive(proc.ProcId(pid, started))


def add_event(conn: sqlite3.Connection, kind: str, detail: Mapping[str, Any] | None = None,
              *, request_id: str | None = None, session_id: str | None = None,
              at: str | None = None) -> int:
    """Add an `events` row and return its id."""
    with _writing(conn):
        cursor = conn.execute(
            "INSERT INTO events (request_id, session_id, at, kind, detail_json) "
            "VALUES (?, ?, ?, ?, ?)",
            (request_id, session_id, at or now(), kind, _encode(dict(detail or {}))))
        return int(cursor.lastrowid)


def record_session_takeover(conn: sqlite3.Connection, request_id: str, session_id: str, *,
                            start: bool) -> None:
    """Record the id a ready named and the id it replaced. A launch's start has no
    predecessor. A later ready that repeats the last id adds no event."""
    with _writing(conn):
        recent = session_takeovers(conn, request_id) if not start else []
        left = recent[0].session_id if recent else None
        if session_id != left:
            add_event(conn, SESSION_TOOK_OVER, {"left": left, "start": start},
                      request_id=request_id, session_id=session_id)


def add_pick(conn: sqlite3.Connection, handoff_path: str, key: str, how: str, *,
             session_id: str | None = None, request_id: str | None = None,
             at: str | None = None) -> None:
    """Record that the handoff at `handoff_path`, filed under `key`, was picked: `how` is
    one of `HOWS`."""
    if how not in HOWS:
        raise ValueError(f"unknown pick {how!r}")
    with _writing(conn):
        conn.execute("INSERT INTO picks (path, key, session_id, request_id, how, at) "
                     "VALUES (?, ?, ?, ?, ?, ?)",
                     (handoff_path, key, session_id, request_id, how, at or now()))


# -- reading ---------------------------------------------------------------------------


def _row(cursor: sqlite3.Cursor, values: Sequence[Any] | None,
         **extra: Any) -> LaunchRow | None:
    if values is None:
        return None
    names = [column[0] for column in cursor.description]
    return LaunchRow(**dict(zip(names, values)), **extra)


def get(conn: sqlite3.Connection, request_id: str) -> LaunchRow | None:
    """The row of one launch, or None."""
    cursor = conn.execute(f"{_SELECT} WHERE request_id = ?", (request_id,))
    return _row(cursor, cursor.fetchone())


#: The columns of `launches` that `newer_process` reads beside `request_id`.
NEWER_COLUMNS = ("pid", "pid_started")


def newer_process(request_id: str, *, env: Mapping[str, str] | None = None,
                  timeout_s: float = 1.0) -> SimpleNamespace | None:
    """The process of one launch (`NEWER_COLUMNS`, as `is_launch_parent` takes them) from
    a log a newer launcher wrote, which `connect` refuses; None for an unknown launch.

    The log is opened read-only: nothing is written and nothing migrates. Raises `Busy`
    when it is held past `timeout_s`, and `sqlite3.OperationalError` when the newer log has
    no such table or column."""
    conn = store.connect_read_only(path(env), timeout_s=timeout_s)
    try:
        values = conn.execute(f"SELECT {', '.join(NEWER_COLUMNS)} FROM launches "
                              "WHERE request_id = ?", (request_id,)).fetchone()
    except sqlite3.OperationalError as exc:
        if _busy(exc):
            raise Busy(f"the launch log is busy: {exc}") from exc
        raise
    finally:
        conn.close()
    return None if values is None else SimpleNamespace(**dict(zip(NEWER_COLUMNS, values)))


def children_of(conn: sqlite3.Connection, session_ids: Iterable[str], *,
                child: str | None = None) -> list[LaunchRow]:
    """The child launches whose parent is any of `session_ids` (`child_of`), oldest first;
    only those running as `child` when it is given."""
    ids = sorted({i for i in session_ids if i})
    if not ids:
        return []
    where = f"child_of IN ({', '.join('?' * len(ids))})"
    params: list[Any] = list(ids)
    if child is not None:
        where += " AND child = ?"
        params.append(child)
    cursor = conn.execute(f"{_SELECT} WHERE {where} ORDER BY created_at, rowid", params)
    return [_row(cursor, values) for values in cursor.fetchall()]


def resolve(conn: sqlite3.Connection, session_id: str) -> LaunchRow | None:
    """The launch a session id belongs to, with `newest_session_id` the id it was last
    known by; None when no launch holds the id.

    A Claude or Pi launch resolves by the id minted for it. A Codex launch resolves only once a
    session id was learned for it, which needs turns' Codex host; a Codex launch made
    without turns, or in `exec` mode, never does.

    An id more than one launch holds (a resumed session's, held by the launch that started
    it and each that resumed it) belongs to the newest of them, skipping one that failed
    before any endpoint claimed it; when every holder did, the newest of those.
    """
    found = conn.execute(
        "SELECT l.request_id FROM session_ids s JOIN launches l USING (request_id) "
        "WHERE s.session_id = ? ORDER BY (l.state = 'failed' AND l.endpoint IS NULL), "
        "l.created_at DESC, l.rowid DESC LIMIT 1", (session_id,)).fetchone()
    if found is None:
        return None
    newest = conn.execute("SELECT session_id FROM session_ids WHERE request_id = ? "
                          "ORDER BY seen_at DESC, rowid DESC LIMIT 1", found).fetchone()
    cursor = conn.execute(f"{_SELECT} WHERE request_id = ?", found)
    return _row(cursor, cursor.fetchone(), newest_session_id=newest[0])


def has_resume_brief_after(conn: sqlite3.Connection, session_id: str, *, after: str) -> bool:
    """Whether a later resume of this session carried a brief, even across more resumes.

    As in `resolve`, a launch that failed before an endpoint claimed it is skipped.
    """
    return any(brief.strip() for (brief,) in conn.execute(
        "SELECT brief FROM launches WHERE session_id = ? AND resume_of IS NOT NULL "
        "AND created_at > ? AND brief IS NOT NULL "
        "AND NOT (state = 'failed' AND endpoint IS NULL)", (session_id, after)))


def launch_of_process(conn: sqlite3.Connection, harness: Any) -> LaunchRow | None:
    """The newest Claude launch whose own process is `harness` (a `moxi.proc.ProcId`):
    its `pid` and `pid_started` name that one live process (`is_launch_parent`), with
    `newest_session_id` the id it was last known by; None when no launch's is. A launch
    that failed before any endpoint claimed it is skipped, as `resolve` skips it."""
    for (request_id,) in conn.execute(
            "SELECT request_id FROM launches WHERE harness = 'claude' AND pid = ? "
            "AND pid_started IS NOT NULL AND NOT (state = 'failed' AND endpoint IS NULL) "
            "ORDER BY created_at DESC, rowid DESC", (harness.pid,)).fetchall():
        row = get(conn, request_id)
        if row is not None and is_launch_parent(row, harness):
            newest = conn.execute("SELECT session_id FROM session_ids WHERE request_id = ? "
                                  "ORDER BY seen_at DESC, rowid DESC LIMIT 1",
                                  (request_id,)).fetchone()
            return dataclasses.replace(row, newest_session_id=newest[0] if newest else
                                       row.session_id)
    return None


def kinds(session_ids: Iterable[str], *, timeout: float = 1.0,
          env: Mapping[str, str] | None = None) -> dict[str, str | None]:
    """Each session id's launch kind (`LaunchRow.kind`) by the launch `resolve` finds for
    it, or None when no launch holds the id.

    No launch holds the id of a session the launcher didn't start: one started by hand or
    by a script, and one started from inside a launched session, whose ids never join
    (only the endpoint that claimed a launch records its ids). A Codex launch is held by
    its id only once that id was learned, so a Codex launch without turns, or in `exec`
    mode, answers None. With no launch log every id answers None.

    Opens the launch log for this call alone and writes nothing to it, except to bring
    an older schema up to date. Raises `Busy` when the log is held past `timeout`
    seconds, `moxi.store.StoreTooNew` when a newer launcher wrote it, and any other error
    as it comes: the caller asks again later.
    """
    ids = list(dict.fromkeys(session_ids))
    if not ids:
        return {}
    with reading(timeout=timeout, env=env) as conn:
        if conn is None:
            return dict.fromkeys(ids)
        return {sid: None if (row := resolve(conn, sid)) is None else row.kind for sid in ids}


@contextmanager
def reading(*, timeout: float = 1.0,
            env: Mapping[str, str] | None = None) -> Iterator[sqlite3.Connection | None]:
    """The launch log opened for one read and closed after it; None when there is no log.

    Writes nothing to it, except to bring an older schema up to date. Raises `Busy` when
    the log is held past `timeout` seconds, `moxi.store.StoreTooNew` when a newer launcher
    wrote it, and any other error as it comes."""
    if not path(env).exists():
        yield None
        return
    try:
        try:
            conn = connect(env=env, create=False, timeout=timeout)
        except store.StoreTooNew:
            raise
        except store.StoreError:
            conn = None  # removed since, or holds no launch log yet
        if conn is None:
            yield None
            return
        try:
            yield conn
        finally:
            conn.close()
    except sqlite3.OperationalError as exc:
        if _busy(exc):
            raise Busy(f"the launch log is busy: {exc}") from exc
        raise


def seen_at(conn: sqlite3.Connection, request_id: str, session_id: str) -> str | None:
    """When the launch first became known by `session_id`, or None when it never was."""
    found = conn.execute("SELECT seen_at FROM session_ids WHERE request_id = ? AND "
                         "session_id = ?", (request_id, session_id)).fetchone()
    return None if found is None else found[0]


def session_ids(conn: sqlite3.Connection, request_id: str) -> list[tuple[str, str]]:
    """Every session id a launch is known by, with its source, oldest first."""
    return [(sid, source) for sid, source in conn.execute(
        "SELECT session_id, source FROM session_ids WHERE request_id = ? "
        "ORDER BY seen_at, rowid", (request_id,))]


def log(conn: sqlite3.Connection, *, limit: int | None = None,
        before: str | datetime | None = None, by: str | None = None,
        with_session: bool = False) -> list[LaunchRow]:
    """Launches newest first, at most `limit`, only those made before `before` when it is
    given (a time; one with no zone is UTC). Page on by passing the last row's
    `created_at`. With `by`, only the launches whose `actor` it is; with `with_session`,
    only those known by a session id, on the row or in `session_ids`."""
    sql, params = _SELECT, []
    where: list[str] = []
    if before is not None:
        moment = before if isinstance(before, datetime) else parse_time(before)
        where.append("created_at < ?")
        params.append(stamp(moment))
    if by is not None:
        where.append("actor = ?")
        params.append(by)
    if with_session:
        where.append("(session_id IS NOT NULL OR EXISTS (SELECT 1 FROM session_ids "
                     "WHERE session_ids.request_id = launches.request_id))")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC, rowid DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    cursor = conn.execute(sql, params)
    return [_row(cursor, values) for values in cursor.fetchall()]


class ActivityCandidate(NamedTuple):
    """A current holder and the newest time its launch log can put activity at."""

    request_id: str
    harness: str
    session_id: str
    created_at: str
    through: str


def activity_candidates(conn: sqlite3.Connection, *, by: str | None,
                        end_kind: str) -> list[ActivityCandidate]:
    """The current holder of each launch's newest session id (as `resolve` picks
    it), optionally filtered by actor. Read only the ids and timestamps across
    history. Activity in an ended launch is bounded by its end, or its last update
    when the log has no end. Ties keep the launch log's newest-first order."""
    return [ActivityCandidate(*values) for values in conn.execute("""
        WITH learned AS (
            SELECT request_id, session_id,
                   row_number() OVER (PARTITION BY request_id ORDER BY seen_at DESC, rowid DESC) AS n
            FROM session_ids
        ),
        known AS (
            SELECT l.request_id, l.harness, l.created_at, l.updated_at, l.rowid AS position,
                   coalesce(s.session_id, l.session_id) AS newest
            FROM launches l LEFT JOIN learned s ON s.request_id = l.request_id AND s.n = 1
            WHERE (? IS NULL OR l.actor = ?)
        )
        SELECT k.request_id, k.harness, k.newest, k.created_at,
               max(k.created_at, coalesce((
                   SELECT at FROM events e WHERE e.request_id = k.request_id AND e.kind = ?
                   ORDER BY e.at DESC, e.id DESC LIMIT 1
               ), k.updated_at))
        FROM known k
        WHERE k.newest IS NOT NULL AND k.request_id = coalesce((
            SELECT l.request_id FROM session_ids s JOIN launches l USING (request_id)
            WHERE s.session_id = k.newest
            ORDER BY (l.state = 'failed' AND l.endpoint IS NULL), l.created_at DESC, l.rowid DESC
            LIMIT 1
        ), k.request_id)
        ORDER BY k.created_at DESC, k.position DESC
    """, (by, by, end_kind))]


def unit_launches(conn: sqlite3.Connection, *, since: datetime,
                  until: datetime) -> Iterator[LaunchRow]:
    """Launches attributed to a unit in the given time window, newest first."""
    cursor = conn.execute(
        f"{_SELECT} WHERE created_at BETWEEN ? AND ? "
        "AND json_type(values_json, ?) = 'text' AND json_extract(values_json, ?) <> '' "
        "ORDER BY created_at DESC, rowid DESC",
        (stamp(since), stamp(until), f"$.{RUN_UNIT}", f"$.{RUN_UNIT}"))
    for values in cursor:
        yield _row(cursor, values)


class Place(NamedTuple):
    """Where a user last launched: a project's key or, with none, a folder, with the
    folder and the time of the newest launch there."""

    project_key: str | None
    cwd: str
    at: str


def launched_by(row: LaunchRow, by: str) -> bool:
    """Whether `row` is a launch `by` made and may make again: one that did not fail,
    that is no relaunch, resume or fork of another, and that did not work in a scratch
    folder."""
    return (row.state != "failed" and row.relaunch_of is None and row.resume_of is None
            and row.fork_of is None and row.actor == by
            and row.values.get("scratch") is not True)


def places(conn: sqlite3.Connection, by: str, limit: int = 5) -> list[Place]:
    """The places `by` last launched in, newest first, at most `limit`: one per
    project key, and one per folder for the launches that name no project, each from its
    newest launch that `launched_by` counts. Only the newest `PLACES_SCAN` rows of the
    log are read; a place older than those is not given."""
    found: dict[tuple[str, str], Place] = {}
    for row in log(conn, limit=PLACES_SCAN):
        if len(found) >= limit:
            break
        if not launched_by(row, by):
            continue
        key = ("project", row.project_key) if row.project_key else ("cwd", row.cwd)
        found.setdefault(key, Place(row.project_key or None, row.cwd, row.created_at))
    return list(found.values())


class Candidate(NamedTuple):
    """A launch that may still run, as `candidates` reads it: the columns a look at its
    process takes (`live.alive`), and those of its comms name and its parent."""

    request_id: str
    pid: int | None
    pid_started: float | None
    endpoint: str | None
    identity: str | None
    scope: str | None
    child_of: str | None


#: The most request ids one statement of `rows_of` or `newest_session_ids` names.
IDS_PER_READ = 500


def candidates(conn: sqlite3.Connection, *, include_child: bool = True) -> list[Candidate]:
    """Agent launches that may still run, newest first: every non-command row not
    `failed` that records a process or endpoint to look at, each as a `Candidate`, its
    other columns not read. Whether that process runs is the caller's look. With
    `include_child` false, `child_of` is always None, including on logs without that
    column. Queue command rows are read through the queue store instead."""
    columns = ", ".join(
        field if include_child or field != "child_of" else "NULL" for field in Candidate._fields)
    return [Candidate(*values) for values in conn.execute(
        f"SELECT {columns} FROM launches "
        "WHERE harness != 'command' AND state != 'failed' "
        "AND (pid IS NOT NULL OR endpoint IS NOT NULL) "
        "ORDER BY created_at DESC, rowid DESC")]


def _chunks(request_ids: Iterable[str]) -> Iterator[list[str]]:
    ids = list(dict.fromkeys(request_ids))
    for start in range(0, len(ids), IDS_PER_READ):
        yield ids[start:start + IDS_PER_READ]


def launch_names(conn: sqlite3.Connection, request_ids: Iterable[str]) -> frozenset[str]:
    """The names set on launches `request_ids`, as stored in `values_json`."""
    names: set[str] = set()
    for chunk in _chunks(request_ids):
        placeholders = ", ".join("?" * len(chunk))
        for (values,) in conn.execute(
                f"SELECT values_json FROM launches WHERE request_id IN ({placeholders})", chunk):
            name = json.loads(values).get("name")
            if name:
                names.add(str(name))
    return frozenset(names)


def rows_of(conn: sqlite3.Connection, request_ids: Iterable[str]) -> list[LaunchRow]:
    """The rows of the launches `request_ids` names, in the order asked, each once; an id
    with no row is left out. At most `IDS_PER_READ` ids go in one statement."""
    asked = list(dict.fromkeys(request_ids))
    found: dict[str, LaunchRow] = {}
    for chunk in _chunks(asked):
        cursor = conn.execute(f"{_SELECT} WHERE request_id IN ({', '.join('?' * len(chunk))})",
                              chunk)
        for values in cursor.fetchall():
            row = _row(cursor, values)
            found[row.request_id] = row
    return [found[request_id] for request_id in asked if request_id in found]


def newest_session_ids(conn: sqlite3.Connection,
                       request_ids: Iterable[str]) -> dict[str, str]:
    """The session id each launch of `request_ids` was last known by (the last of
    `session_ids`), by request id; a launch known by none is left out. At most
    `IDS_PER_READ` ids go in one statement."""
    found: dict[str, str] = {}
    for chunk in _chunks(request_ids):
        for request_id, session_id in conn.execute(
                "SELECT request_id, session_id FROM session_ids WHERE request_id IN "
                f"({', '.join('?' * len(chunk))}) ORDER BY seen_at, rowid", chunk):
            found[request_id] = session_id
    return found


@contextmanager
def read_together(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run the block's reads in one read transaction, so that they all see the log as it
    was at the first: a row the first read found is still there for the next, whatever
    another connection writes meanwhile. Inside a transaction already, the block joins it.
    The connection must be one `connect` opened (no implicit transactions)."""
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN")
    try:
        yield conn
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    if conn.in_transaction:
        conn.execute("COMMIT")


def ended_sessions(conn: sqlite3.Connection, *, since: datetime
                   ) -> tuple[int, list[tuple[LaunchRow, str]]]:
    """Count sessions with an end at or after `since` and return the newest 100 ends.

    An end belongs to its launch row's own session id. Keep the newest end per id
    and skip any id held by a live launch, including ids it learned after starting.
    """
    from . import live

    cutoff = stamp(since)
    with read_together(conn):
        newest: dict[str, tuple[str, str]] = {}
        for request_id, session_id, at in conn.execute(
                "SELECT e.request_id, l.session_id, e.at FROM events AS e "
                "JOIN launches AS l ON l.request_id = e.request_id "
                "WHERE e.kind IN ('ended', 'gone') AND e.at >= ? AND l.session_id IS NOT NULL "
                "ORDER BY e.at DESC, e.id DESC", (cutoff,)):
            newest.setdefault(session_id, (request_id, at))
        if not newest:
            return 0, []
        is_alive = live.alive_now()
        for chunk in _chunks(newest):
            for session_id, *fields in conn.execute(
                    "SELECT s.session_id, l.request_id, l.pid, l.pid_started, l.endpoint, "
                    "l.identity, l.scope, l.child_of FROM session_ids AS s "
                    "JOIN launches AS l ON l.request_id = s.request_id "
                    f"WHERE s.session_id IN ({', '.join('?' * len(chunk))}) "
                    "AND l.state != 'failed' AND (l.pid IS NOT NULL OR l.endpoint IS NOT NULL)",
                    chunk):
                if session_id in newest and is_alive(Candidate(*fields)):
                    del newest[session_id]
        picked = list(itertools.islice(newest.values(), 100))
        rows = {row.request_id: row for row in rows_of(conn, (rid for rid, _ in picked))}
        return len(newest), [(rows[rid], at) for rid, at in picked]


def events(conn: sqlite3.Connection, request_id: str) -> list[Event]:
    """The events of one launch, oldest first."""
    return [Event(event_id, rid, sid, at, kind, json.loads(detail)) for event_id, rid, sid, at, kind,
            detail in conn.execute(
                "SELECT id, request_id, session_id, at, kind, detail_json FROM events "
                "WHERE request_id = ? ORDER BY at, id", (request_id,))]


def last_event(conn: sqlite3.Connection, request_id: str, kind: str) -> Event | None:
    """The newest event of `kind` on one launch, None when it has none."""
    found = conn.execute(
        "SELECT id, request_id, session_id, at, kind, detail_json FROM events "
        "WHERE request_id = ? AND kind = ? ORDER BY at DESC, id DESC LIMIT 1",
        (request_id, kind)).fetchone()
    if found is None:
        return None
    return Event(*found[:5], json.loads(found[5]))


def session_takeovers(conn: sqlite3.Connection, request_id: str) -> list[Event]:
    """The last two session takeovers of a launch, most recently recorded first."""
    return [Event(*row[:5], json.loads(row[5])) for row in conn.execute(
        "SELECT id, request_id, session_id, at, kind, detail_json FROM events "
        "WHERE request_id = ? AND kind = ? ORDER BY id DESC LIMIT 2",
        (request_id, SESSION_TOOK_OVER))]


def has_event_after(conn: sqlite3.Connection, session_id: str, kind: str, *,
                    after: str) -> bool:
    """Whether a session has an event of this kind after the given store stamp."""
    return conn.execute(
        "SELECT 1 FROM events WHERE session_id = ? AND kind = ? AND at > ? LIMIT 1",
        (session_id, kind, after)).fetchone() is not None


def picked(conn: sqlite3.Connection, key: str) -> list[str]:
    """The paths of the handoffs filed under `key` that count as picked, newest first.

    A `taken` or `shown` pick always counts. A `given` pick counts unless its launch ended
    `failed` (a launch refused after its row was written ends there too): a handoff handed
    to a launch that never ran is still waiting for its seat.
    """
    return [p for (p,) in conn.execute(
        "SELECT p.path FROM picks p LEFT JOIN launches l ON l.request_id = p.request_id "
        "WHERE p.key = ? AND NOT (p.how = 'given' AND l.state IS 'failed') "
        "ORDER BY p.at DESC, p.rowid DESC", (key,))]


# -- runs ------------------------------------------------------------------------------
#
# **One open run per launch.** A unique index over the runs not `ended` makes a second
# insert for the same launch fail, and `insert_run` reports the open run; nothing is locked
# across a wait.
#
# **A run's state goes forward only**, `armed`, `waiting`, `acting`, `ended`, by one
# conditional update naming the states it may leave (`RUN_LEAVES`). A job writes its state
# right before each act on the session; a write that matches nothing means the run was
# ended under it, and the job exits without acting.
#
# **A run is stale exactly when its job is gone.** The job is recorded on the run (a slots
# job by name, a spawned job by its process); the caller says how to test it. No clock
# decides it, except that a run is never stale within `RUN_GRACE_S` of its insert, and one
# with no job recorded after that is stale (its spawner died before recording it).


@dataclass(frozen=True)
class Run:
    """One `runs` row, its columns by name."""

    run_id: str
    kind: str
    mode: str
    request_id: str
    session_id: str
    actor: str
    handoff_path: str | None
    slot: str | None
    pane_id: str | None
    turn_number: int | None
    new_request_id: str | None
    repair_of: str | None
    crossing_key: str | None
    job: str | None
    state: str
    outcome: str | None
    word: str | None
    detail: str | None
    repeats: int
    created_at: str
    updated_at: str

    @property
    def open(self) -> bool:
        return self.state != "ended"

    def as_json(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


@dataclass(frozen=True)
class RunEvent:
    id: int
    run_id: str
    at: str
    kind: str
    detail: dict[str, Any]


RUN_COLUMNS = tuple(f.name for f in fields(Run))
_SELECT_RUN = "SELECT " + ", ".join(RUN_COLUMNS) + " FROM runs"


def _run(values: Sequence[Any] | None) -> Run | None:
    return None if values is None else Run(*values)


def cut(text: str | None) -> str | None:
    """`text` cut from the front to `DETAIL_CAP` bytes, so its end, where an error's last
    words are, is kept; shorter text is kept whole."""
    if text is None:
        return None
    data = text.encode("utf-8")
    if len(data) <= DETAIL_CAP:
        return text
    return "..." + data[-(DETAIL_CAP - 3):].decode("utf-8", "ignore")


def new_run_id() -> str:
    """A run id: 16 hex digits from `secrets`."""
    return secrets.token_hex(8)


def get_run(conn: sqlite3.Connection, run_id: str) -> Run | None:
    """One run, or None."""
    return _run(conn.execute(f"{_SELECT_RUN} WHERE run_id = ?", (run_id,)).fetchone())


def open_run(conn: sqlite3.Connection, request_id: str) -> Run | None:
    """The launch's open run, or None."""
    return _run(conn.execute(f"{_SELECT_RUN} WHERE request_id = ? AND state <> 'ended'",
                             (request_id,)).fetchone())


def runs(conn: sqlite3.Connection, *, request_id: str | None = None,
         session_id: str | None = None, limit: int | None = None,
         before: str | datetime | None = None) -> list[Run]:
    """Runs newest first, of one launch or one session id when either is given, only
    those made before `before` when it is given."""
    sql, where, params = _SELECT_RUN, [], []
    if request_id is not None:
        where.append("request_id = ?")
        params.append(request_id)
    elif session_id is not None:
        where.append("session_id = ?")
        params.append(session_id)
    if before is not None:
        moment = before if isinstance(before, datetime) else parse_time(before)
        where.append("created_at < ?")
        params.append(stamp(moment))
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC, rowid DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    return [Run(*values) for values in conn.execute(sql, params)]


def made_by(conn: sqlite3.Connection, request_id: str) -> Run | None:
    """The run that made the launch `request_id` (a relaunch, or a repair of one), or
    None."""
    return _run(conn.execute(f"{_SELECT_RUN} WHERE new_request_id = ? "
                             "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                             (request_id,)).fetchone())


def run_handoff_paths(conn: sqlite3.Connection, *, kind: str, mode: str) -> list[str]:
    """Handoff paths recorded for runs of this kind and mode."""
    return [path for (path,) in conn.execute(
        "SELECT handoff_path FROM runs WHERE kind = ? AND mode = ? "
        "AND handoff_path IS NOT NULL", (kind, mode))]


def run_stale(run: Run, gone: Callable[[str], bool], now: datetime | None = None) -> bool:
    """Whether an open run is stale: past `RUN_GRACE_S` from its insert, with no job
    recorded or with `gone(job)` true. `gone` is given the run's `job` text (`slots:<name>`
    or `proc:<pid>@<start>`); an ended run is never stale."""
    if not run.open:
        return False
    now = now or datetime.now(timezone.utc)
    if (now - parse_time(run.created_at)).total_seconds() <= RUN_GRACE_S:
        return False
    return run.job is None or bool(gone(run.job))


def insert_run(conn: sqlite3.Connection, *, kind: str, mode: str, request_id: str,
               session_id: str, by: str, state: str = "armed", job: str | None = None,
               handoff_path: str | None = None, slot: str | None = None,
               pane_id: str | None = None, turn_number: int | None = None,
               repair_of: str | None = None, crossing_key: str | None = None,
               gone: Callable[[str], bool] | None = None, at: str | None = None,
               run_id: str | None = None) -> Run:
    """Insert a run for a launch and return it, or raise `RunOpen` naming the launch's
    open run.

    With `gone`, an open run met here is tested first (`run_stale`): a stale one is ended
    `error`, word `job-gone`, and this run is inserted in the same transaction. The test
    runs before the write lock is taken, and the end is conditional on the run being as
    it was read, so a job that wrote its run in between is alive and keeps it. `state`
    is where the run starts (`armed`, or `acting` for an act that starts at once).

    `run_id` is the run's id when the caller minted it (`new_run_id`) to name its job
    before the insert, so the run is written with its job; else one is minted here.
    """
    if kind not in RUN_KINDS:
        raise ValueError(f"unknown run kind {kind!r}")
    if state not in RUN_STATES or state == "ended":
        raise ValueError(f"a run does not start {state!r}")
    at = at or now()
    seen = open_run(conn, request_id)
    stale = seen is not None and gone is not None and run_stale(seen, gone, parse_time(at))
    with _writing(conn):
        current = open_run(conn, request_id)
        if current is not None and not (stale and current == seen
                                        and _end_stale(conn, current, at)):
            raise RunOpen(current)
        return _insert_run(conn, kind=kind, mode=mode, request_id=request_id,
                           session_id=session_id, by=by, state=state, job=job,
                           handoff_path=handoff_path, slot=slot, pane_id=pane_id,
                           turn_number=turn_number, repair_of=repair_of,
                           crossing_key=crossing_key, at=at, run_id=run_id)


def _insert_run(conn: sqlite3.Connection, *, kind: str, mode: str, request_id: str,
                session_id: str, by: str, state: str, job: str | None,
                handoff_path: str | None, slot: str | None, pane_id: str | None,
                turn_number: int | None, repair_of: str | None,
                crossing_key: str | None, at: str, run_id: str | None) -> Run:
    if run_id is None:
        run_id = new_run_id()
        while conn.execute("SELECT 1 FROM runs WHERE run_id = ?",
                           (run_id,)).fetchone():
            run_id = new_run_id()
    row = Run(run_id=run_id, kind=kind, mode=mode, request_id=request_id,
              session_id=session_id, actor=by, handoff_path=handoff_path, slot=slot,
              pane_id=pane_id, turn_number=turn_number, new_request_id=None,
              repair_of=repair_of, crossing_key=crossing_key, job=job, state=state,
              outcome=None, word=None, detail=None, repeats=0, created_at=at,
              updated_at=at)
    conn.execute(f"INSERT INTO runs ({', '.join(RUN_COLUMNS)}) "
                 f"VALUES ({', '.join('?' * len(RUN_COLUMNS))})",
                 [getattr(row, name) for name in RUN_COLUMNS])
    return row


def _end_stale(conn: sqlite3.Connection, run: Run, at: str) -> bool:
    outcome, word = JOB_GONE
    ended = conn.execute(
        "UPDATE runs SET state = 'ended', outcome = ?, word = ?, updated_at = ? "
        "WHERE run_id = ? AND state = ? AND updated_at = ?",
        (outcome, word, at, run.run_id, run.state, run.updated_at)).rowcount == 1
    if ended:
        conn.execute("INSERT INTO run_events (run_id, at, kind, detail_json) "
                     "VALUES (?, ?, 'ended', ?)",
                     (run.run_id, at, _encode({"outcome": outcome, "word": word,
                                               "job": run.job})))
    return ended


def advance_run(conn: sqlite3.Connection, run_id: str, state: str, *,
                leaving: Iterable[str] | None = None, at: str | None = None,
                **values: Any) -> bool:
    """Move a run to `state`, with `values` (any of `RUN_FIELDS`), and say whether it
    moved.

    The run moves only from a state `state` may be written from (`RUN_LEAVES`), narrowed
    to `leaving` when given; otherwise nothing is written, so a write that comes after a
    later one, or one for a run ended under its job, changes nothing. `detail` is cut to
    `DETAIL_CAP` from the front.
    """
    if state not in RUN_LEAVES:
        raise ValueError(f"no run is moved to {state!r}")
    allowed = RUN_LEAVES[state]
    if leaving is not None:
        leaving = tuple(leaving)
        if bad := [s for s in leaving if s not in allowed]:
            raise ValueError(f"a run's {state} is never written from {', '.join(bad)}")
        allowed = leaving
    if bad := [name for name in values if name not in RUN_FIELDS]:
        raise ValueError(f"not a field of a run: {', '.join(bad)}")
    if "detail" in values:
        values["detail"] = cut(values["detail"])
    names = list(values)
    sets = "".join(f", {name} = ?" for name in names)
    with _writing(conn):
        cursor = conn.execute(
            f"UPDATE runs SET state = ?, updated_at = ?{sets} "
            f"WHERE run_id = ? AND state IN ({', '.join('?' * len(allowed))})",
            (state, at or now(), *(values[n] for n in names), run_id, *allowed))
        return cursor.rowcount == 1


def end_run(conn: sqlite3.Connection, run_id: str, outcome: str, *, word: str | None = None,
            detail: str | None = None, at: str | None = None, **values: Any) -> bool:
    """End an open run with its `outcome`, and say whether this call ended it; a run
    already ended is left as it was."""
    ended, _kept = _end(conn, run_id, outcome, word=word, detail=detail, at=at,
                        values=values)
    return ended


def end_blocked(conn: sqlite3.Connection, run_id: str, word: str,
                detail: str | None = None, *, at: str | None = None) -> str | None:
    """End an open run `blocked` with its `word`, and return the id of the run that now
    carries the verdict, or None when the run was not open.

    **A repeated `blocked` updates one run**: when the launch's run before this one has
    the same kind, mode and word and ended `blocked`, that run's `repeats` and
    `updated_at` move on and its detail is the new one, and this run is deleted with its
    events, so a block that lasts is one run whose `created_at` is when it began.
    """
    ended, kept = _end(conn, run_id, "blocked", word=word, detail=detail, at=at,
                       values={}, merge=True)
    return kept if ended else None


def drop_run(conn: sqlite3.Connection, run_id: str) -> bool:
    """Delete an open run and its events, for an act that ended with nothing done and
    leaves no row; say whether it was dropped."""
    with _writing(conn):
        run = get_run(conn, run_id)
        if run is None or not run.open:
            return False
        conn.execute("DELETE FROM run_events WHERE run_id = ?", (run_id,))
        return conn.execute("DELETE FROM runs WHERE run_id = ? AND state <> 'ended'",
                            (run_id,)).rowcount == 1


def _end(conn: sqlite3.Connection, run_id: str, outcome: str, *, word: str | None,
         detail: str | None, at: str | None, values: Mapping[str, Any],
         merge: bool = False) -> tuple[bool, str]:
    """The end's one transaction: (whether this call ended the run, the run that carries
    the verdict)."""
    if bad := [name for name in values if name not in RUN_FIELDS]:
        raise ValueError(f"not a field of a run: {', '.join(bad)}")
    at = at or now()
    sets = {"outcome": outcome, "word": word, "detail": cut(detail), **values}
    names = list(sets)
    leaving = RUN_LEAVES["ended"]
    with _writing(conn):
        run = get_run(conn, run_id)
        if run is None:
            return False, run_id
        cursor = conn.execute(
            f"UPDATE runs SET state = 'ended', updated_at = ?"
            f"{''.join(f', {name} = ?' for name in names)} "
            f"WHERE run_id = ? AND state IN ({', '.join('?' * len(leaving))})",
            (at, *(sets[n] for n in names), run_id, *leaving))
        if cursor.rowcount != 1:
            return False, run_id
        kept = _merge_blocked(conn, run, word, cut(detail), at) if merge else run_id
    return True, kept


def _merge_blocked(conn: sqlite3.Connection, run: Run, word: str | None,
                   detail: str | None, at: str) -> str:
    before = _run(conn.execute(
        f"{_SELECT_RUN} WHERE request_id = ? AND run_id <> ? "
        "ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (run.request_id, run.run_id)).fetchone())
    if (before is None or before.open or before.outcome != "blocked"
            or (before.kind, before.mode, before.word) != (run.kind, run.mode, word)):
        return run.run_id
    conn.execute("UPDATE runs SET repeats = repeats + 1, updated_at = ?, detail = ? "
                 "WHERE run_id = ?", (at, detail, before.run_id))
    conn.execute("DELETE FROM run_events WHERE run_id = ?", (run.run_id,))
    conn.execute("DELETE FROM runs WHERE run_id = ?", (run.run_id,))
    return before.run_id


# -- crossings, launch chains and holds -------------------------------------------------

#: The actor of the runs the launcher starts on its own reads.
LAUNCHER = "launcher"
#: Why the launcher no longer compacts a session at its context limit: the detail of a
#: compact run of mode `limit` `prune` or the `compact` job ends, and of a pending compact
#: `prune` drops.
LIMIT_COMPACT_RETIRED = "the launcher no longer compacts a session at a context limit"
#: The word those ends carry.
RETIRED = "retired"


def crossing_key(session_id: str, mark: Any, at: Any) -> str:
    """A crossing's key, `<session id>|<mark>|<at>`: one crossing writes once."""
    return f"{session_id}|{mark}|{at}"  # noqa: MX7 -- a store key


def chain(conn: sqlite3.Connection, request_id: str) -> list[str]:
    """A launch's chain: the launch itself and each launch it replaced, followed back
    through `relaunch_of` and `resume_of`."""
    return [rid for (rid,) in conn.execute(
        "WITH RECURSIVE chain(id) AS (SELECT ? UNION "
        "SELECT CASE n.k WHEN 0 THEN l.relaunch_of ELSE l.resume_of END "
        "FROM launches l JOIN chain c ON l.request_id = c.id "
        "CROSS JOIN (SELECT 0 AS k UNION ALL SELECT 1) n "
        "WHERE (CASE n.k WHEN 0 THEN l.relaunch_of ELSE l.resume_of END) IS NOT NULL) "
        "SELECT id FROM chain", (request_id,))]


def open_holds(conn: sqlite3.Connection, request_id: str) -> list[str]:
    """The names of the open holds of a launch's whole chain, sorted."""
    return sorted({hold.name for hold in holds(conn, request_id)})


@dataclass(frozen=True)
class Hold:
    """One `warm_holds` row: the launch that opened it, its name, when it was opened, and
    when it was released (None while it is open)."""

    request_id: str
    name: str
    opened_at: str
    released_at: str | None

    def as_json(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


def holds(conn: sqlite3.Connection, request_id: str) -> list[Hold]:
    """The open holds of a launch's whole chain, by name, then oldest first."""
    ids = chain(conn, request_id)
    return [Hold(*values) for values in conn.execute(
        f"SELECT request_id, name, opened_at, released_at FROM warm_holds "
        f"WHERE released_at IS NULL AND request_id IN ({', '.join('?' * len(ids))}) "
        f"ORDER BY name, opened_at, rowid", ids)]


def open_hold(conn: sqlite3.Connection, request_id: str, name: str, *,
              at: str | None = None) -> tuple[Hold, bool]:
    """Open the hold `name` on a launch: `(the open hold, whether this call opened it)`.
    A name already open anywhere in the launch's chain is left as it is, and that hold
    is returned."""
    with _writing(conn):
        found = next((hold for hold in holds(conn, request_id) if hold.name == name), None)
        if found is not None:
            return found, False
        opened = Hold(request_id, name, at or now(), None)
        conn.execute("INSERT INTO warm_holds (request_id, name, opened_at) VALUES (?, ?, ?)",
                     (request_id, name, opened.opened_at))
    return opened, True


def release_hold(conn: sqlite3.Connection, request_id: str, name: str, *,
                 at: str | None = None) -> list[Hold]:
    """Release the hold `name` wherever it is open in a launch's chain, and return the
    holds released (none when it was not open)."""
    at = at or now()
    with _writing(conn):
        found = [hold for hold in holds(conn, request_id) if hold.name == name]
        for hold in found:
            conn.execute("UPDATE warm_holds SET released_at = ? WHERE request_id = ? "
                         "AND name = ? AND released_at IS NULL",
                         (at, hold.request_id, hold.name))
    return [Hold(h.request_id, h.name, h.opened_at, at) for h in found]


def holds_log(conn: sqlite3.Connection, *, limit: int | None = None,
              before: str | datetime | None = None) -> list[Hold]:
    """Every hold, open or released, newest opened first, at most `limit`, only those
    opened before `before` when it is given."""
    sql, params = "SELECT request_id, name, opened_at, released_at FROM warm_holds", []
    if before is not None:
        moment = before if isinstance(before, datetime) else parse_time(before)
        sql += " WHERE opened_at < ?"
        params.append(stamp(moment))
    sql += " ORDER BY opened_at DESC, rowid DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    return [Hold(*values) for values in conn.execute(sql, params)]


def add_run_event(conn: sqlite3.Connection, run_id: str, kind: str,
                  detail: Mapping[str, Any] | None = None, *, at: str | None = None) -> int:
    """Add a `run_events` row and return its id."""
    with _writing(conn):
        cursor = conn.execute(
            "INSERT INTO run_events (run_id, at, kind, detail_json) VALUES (?, ?, ?, ?)",
            (run_id, at or now(), kind, _encode(dict(detail or {}))))
        return int(cursor.lastrowid)


def run_events(conn: sqlite3.Connection, run_id: str) -> list[RunEvent]:
    """The events of one run, oldest first."""
    return [RunEvent(event_id, rid, at, kind, json.loads(detail)) for event_id, rid, at, kind, detail
            in conn.execute("SELECT id, run_id, at, kind, detail_json FROM run_events "
                            "WHERE run_id = ? ORDER BY at, id", (run_id,))]


# -- the exit log ------------------------------------------------------------------------

#: The verdicts an exit-session writes: the session exited; it was held (a word says by
#: what); it is at Claude's exit dialog for a person to answer; it did not exit; or the
#: exit was refused before it was tried.
VERDICTS = ("exited", "held", "at-dialog", "not-exited", "refused")


@dataclass(frozen=True)
class ExitRow:
    """One `exits` row. `run_id` is None for an exit refused before its run was written."""

    id: int
    at: str
    run_id: str | None
    request_id: str
    session_id: str
    verdict: str
    word: str | None
    detail: str | None
    slot: str | None
    pane_id: str | None

    def as_json(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


EXIT_COLUMNS = tuple(f.name for f in fields(ExitRow))


def add_exit(conn: sqlite3.Connection, *, request_id: str, session_id: str, verdict: str,
             run_id: str | None = None, word: str | None = None, detail: str | None = None,
             slot: str | None = None, pane_id: str | None = None,
             at: str | None = None) -> ExitRow:
    """Write one `exits` row and return it. `detail` is cut to `DETAIL_CAP` from the
    front."""
    if verdict not in VERDICTS:
        raise ValueError(f"not an exit's verdict: {verdict!r}")
    at, detail = at or now(), cut(detail)
    with _writing(conn):
        cursor = conn.execute(
            "INSERT INTO exits (at, run_id, request_id, session_id, verdict, word, detail, "
            "slot, pane_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (at, run_id, request_id, session_id, verdict, word, detail, slot, pane_id))
        return ExitRow(int(cursor.lastrowid), at, run_id, request_id, session_id, verdict,
                       word, detail, slot, pane_id)


def exits_log(conn: sqlite3.Connection, *, limit: int | None = None,
              before: str | datetime | None = None) -> list[ExitRow]:
    """Exit rows newest first, at most `limit`, only those written before `before` when
    it is given."""
    sql, params = f"SELECT {', '.join(EXIT_COLUMNS)} FROM exits", []
    if before is not None:
        moment = before if isinstance(before, datetime) else parse_time(before)
        sql += " WHERE at < ?"
        params.append(stamp(moment))
    sql += " ORDER BY at DESC, id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    return [ExitRow(*values) for values in conn.execute(sql, params)]


# -- park entries ------------------------------------------------------------------------

#: What made a park entry: `park`, or crash discovery for a session that was running when
#: its server went down.
ENTRY_KINDS = ("park", "crash")
#: What park did with an entry's session, or `crashed` for a crash entry.
ENTRY_OUTCOMES = ("exited", "left-running", "not-exited", "crashed")
#: An entry's states: `open` while its session belongs back in its slot; `restored` once a
#: launch took it up; `dropped` when given up without one.
ENTRY_STATES = ("open", "restored", "dropped")
#: The prefix of a park reservation's holder name in slots.
HOLDER_PREFIX = "park-"


class EntryOpen(store.StoreError):
    """A slot that already has an open park entry was given another."""

    def __init__(self, slot: int):
        super().__init__(f"slot {slot} already has an open park entry")
        self.slot = slot


@dataclass(frozen=True)
class ParkEntry:
    """One `park_entries` row, its columns by name."""

    entry_id: str
    park_id: str
    kind: str
    created_at: str
    actor: str
    slot: int
    request_id: str
    session_id: str
    harness: str
    holder: str
    outcome: str | None
    detail: str | None
    state: str
    restore_request_id: str | None
    closed_at: str | None

    @property
    def open(self) -> bool:
        return self.state == "open"

    def as_json(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


ENTRY_COLUMNS = tuple(f.name for f in fields(ParkEntry))
_SELECT_ENTRY = "SELECT " + ", ".join(ENTRY_COLUMNS) + " FROM park_entries"


def new_park_id() -> str:
    """A park id: 8 hex digits from `secrets`."""
    return secrets.token_hex(4)


def park_holder(park_id: str) -> str:
    """The slots holder name of a park's reservations."""
    return HOLDER_PREFIX + park_id


def add_entry(conn: sqlite3.Connection, *, park_id: str, kind: str, by: str, slot: int,
              request_id: str, session_id: str, harness: str, holder: str | None = None,
              outcome: str | None = None, detail: str | None = None,
              at: str | None = None) -> ParkEntry:
    """Write an open park entry and return it. `holder` defaults to the park's holder
    name. A slot that already has an open entry raises `EntryOpen`."""
    if kind not in ENTRY_KINDS:
        raise ValueError(f"not a park entry's kind: {kind!r}")
    if outcome is not None and outcome not in ENTRY_OUTCOMES:
        raise ValueError(f"not a park entry's outcome: {outcome!r}")
    made = ParkEntry(secrets.token_hex(8), park_id, kind, at or now(), by, int(slot),
                     request_id, session_id, harness, holder or park_holder(park_id),
                     outcome, cut(detail), "open", None, None)
    try:
        with _writing(conn):
            conn.execute(f"INSERT INTO park_entries ({', '.join(ENTRY_COLUMNS)}) "
                         f"VALUES ({', '.join('?' * len(ENTRY_COLUMNS))})",
                         tuple(getattr(made, name) for name in ENTRY_COLUMNS))
    except sqlite3.IntegrityError as exc:
        if open_entry(conn, slot) is not None:
            raise EntryOpen(int(slot)) from exc
        raise
    return made


def get_entry(conn: sqlite3.Connection, entry_id: str) -> ParkEntry | None:
    values = conn.execute(f"{_SELECT_ENTRY} WHERE entry_id = ?", (entry_id,)).fetchone()
    return None if values is None else ParkEntry(*values)


def open_entry(conn: sqlite3.Connection, slot: int) -> ParkEntry | None:
    """The open park entry of a slot, or None."""
    values = conn.execute(f"{_SELECT_ENTRY} WHERE state = 'open' AND slot = ?",
                          (int(slot),)).fetchone()
    return None if values is None else ParkEntry(*values)


def open_entries(conn: sqlite3.Connection,
                 slots: Iterable[int] | None = None) -> list[ParkEntry]:
    """The open park entries in slot order, only those of `slots` when it is given."""
    sql, params = f"{_SELECT_ENTRY} WHERE state = 'open'", []
    if slots is not None:
        wanted = [int(slot) for slot in slots]
        sql += f" AND slot IN ({', '.join('?' * len(wanted))})"
        params.extend(wanted)
    return [ParkEntry(*values) for values in conn.execute(sql + " ORDER BY slot", params)]


def entries_of(conn: sqlite3.Connection, request_ids: Iterable[str] = (),
               session_ids: Iterable[str] = ()) -> list[ParkEntry]:
    """The open park entries whose launch is one of `request_ids` or whose session is one
    of `session_ids`, in slot order."""
    ids, sessions = list(request_ids), list(session_ids)
    if not ids and not sessions:
        return []
    clauses, params = [], []
    if ids:
        clauses.append(f"request_id IN ({', '.join('?' * len(ids))})")
        params.extend(ids)
    if sessions:
        clauses.append(f"session_id IN ({', '.join('?' * len(sessions))})")
        params.extend(sessions)
    return [ParkEntry(*values) for values in conn.execute(
        f"{_SELECT_ENTRY} WHERE state = 'open' AND ({' OR '.join(clauses)}) ORDER BY slot",
        params)]


def set_entry(conn: sqlite3.Connection, entry_id: str, *, outcome: str | None = None,
              detail: str | None = None, request_id: str | None = None) -> bool:
    """Write an open entry's outcome and detail, or the launch now last in its slot
    (`request_id`). True when an open entry was written."""
    if outcome is not None and outcome not in ENTRY_OUTCOMES:
        raise ValueError(f"not a park entry's outcome: {outcome!r}")
    sets, params = [], []
    for name, value in (("outcome", outcome), ("detail", cut(detail)),
                        ("request_id", request_id)):
        if value is not None:
            sets.append(f"{name} = ?")
            params.append(value)
    if not sets:
        return False
    with _writing(conn):
        return conn.execute(f"UPDATE park_entries SET {', '.join(sets)} "
                            "WHERE entry_id = ? AND state = 'open'",
                            (*params, entry_id)).rowcount == 1


def close_entry(conn: sqlite3.Connection, entry_id: str, state: str, *,
                detail: str | None = None, restore_request_id: str | None = None,
                at: str | None = None) -> bool:
    """Close an open entry `restored` or `dropped`. True when this call closed it; an
    entry already closed is left as it is."""
    if state not in ENTRY_STATES or state == "open":
        raise ValueError(f"not a closed park entry's state: {state!r}")
    with _writing(conn):
        return conn.execute(
            "UPDATE park_entries SET state = ?, restore_request_id = ?, closed_at = ?, "
            "detail = coalesce(?, detail) WHERE entry_id = ? AND state = 'open'",
            (state, restore_request_id, at or now(), cut(detail), entry_id)).rowcount == 1


# -- declarations ------------------------------------------------------------------------

#: The kinds a declaration names: a session that leads lasting work, or one for one task.
DECLARE_KINDS = ("lead", "one-off")
#: The kind of a `declarations` row that asks to change the launcher's allow list
#: (`allow`): no launch takes it.
CHANGE_KIND = "change"
#: The kind of a `declarations` row a module made to ask the user for one act
#: (`approvals`): no launch takes it.
REQUEST_KIND = "request"
#: The states of a request the allow list makes (`Declaration.allow`).
ALLOW_STATES = ("listed", "asked", "untold", "allowed", "refused", "expired")


@dataclass(frozen=True)
class Declaration:
    """One `declarations` row: what `moxi launcher declare` recorded before a launch.

    `actor` is who declared (a comms name, else the OS user), `actor_request_id` the
    declaring session's own launch when it has one. `name` is the name the launch takes,
    `comms` the state comms gave of it (None when comms was not asked), `seat` whether a
    seat of that name was in the presets file, `new` whether no launch had used the name.
    `owner` is the owner given (`none` for none), `kind` `lead` or `one-off`, `approved`
    the pointer to where the name was agreed, if one was given. `request_id` is the launch that used it
    and `used_at` when; both None while it is unused.

    The `allow` fields are the allow list's (`allow`), all None while the list asked
    nothing: the state, one of `ALLOW_STATES`; the door the request went to, its message
    id and the name it was sent as; the id of the notice that told the user; the answer's
    message id (or pointer), words, author and time; who quoted a yes and what the check
    of the quote found; why no request reached the user; and, on a row of kind `change`
    (`CHANGE_KIND`), the change's steps as JSON. On a row of kind `request`
    (`REQUEST_KIND`), the module that asks, its digest of the act, the words the user is
    asked and the act's command as JSON; who is told of its answer (`allow_asker`, None
    for nobody) and the sessions shown it, as JSON of `session:ID` and `by:NAME` to the
    time (`allow_shown`), both NULL on a request recorded before they were kept; and, for
    words longer than one message takes, the parts sent (`allow_parts`, JSON of `door`,
    `n` and `taken`, part number to message id), NULL on any other row. A change
    or request row's `request_id` is its own id once the change is made or the request
    used."""

    declaration_id: str
    created_at: str
    actor: str
    actor_request_id: str | None
    name: str
    comms: str | None
    seat: bool
    new: bool
    owner: str
    kind: str
    approved: str | None
    request_id: str | None
    used_at: str | None
    allow: str | None = None
    allow_door: str | None = None
    allow_ask: str | None = None
    allow_to: str | None = None
    allow_told: str | None = None
    allow_reply: str | None = None
    allow_words: str | None = None
    allow_by: str | None = None
    allow_at: str | None = None
    allow_quoted_by: str | None = None
    allow_quote_check: str | None = None
    allow_why: str | None = None
    allow_change: str | None = None
    allow_module: str | None = None
    allow_digest: str | None = None
    allow_question: str | None = None
    allow_command: str | None = None
    allow_asker: str | None = None
    allow_shown: str | None = None
    allow_parts: str | None = None

    def as_json(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


DECLARATION_COLUMNS = tuple(f.name for f in fields(Declaration))
_SELECT_DECLARATION = "SELECT " + ", ".join(DECLARATION_COLUMNS) + " FROM declarations"


def _declaration(values: Sequence[Any] | None) -> Declaration | None:
    if values is None:
        return None
    row = dict(zip(DECLARATION_COLUMNS, values))
    row["seat"], row["new"] = bool(row["seat"]), bool(row["new"])
    return Declaration(**row)


def new_declaration_id() -> str:
    """A fresh declaration id: 12 random hex characters."""
    return secrets.token_hex(6)


def add_declaration(conn: sqlite3.Connection, *, name: str, by: str, owner: str,
                    kind: str, seat: bool, new: bool, comms: str | None = None,
                    actor_request_id: str | None = None, approved: str | None = None,
                    declaration_id: str | None = None, at: str | None = None,
                    allow: Mapping[str, Any] | None = None) -> Declaration:
    """Record one declaration, unused, and return it. `allow` sets its `allow` fields
    (`allow` itself named `allow`). Raises `ValueError` for a kind not in
    `DECLARE_KINDS`, `CHANGE_KIND` or `REQUEST_KIND`, and for a field that is no `allow`
    field."""
    if kind not in DECLARE_KINDS and kind not in (CHANGE_KIND, REQUEST_KIND):
        raise ValueError(f"unknown declaration kind {kind!r}")
    extra = dict(allow or {})
    for field_name in extra:
        if field_name not in ALLOW_FIELDS:
            raise ValueError(f"not an allow field: {field_name!r}")
    row = Declaration(declaration_id or new_declaration_id(), at or now(), by,
                      actor_request_id, name, comms, seat, new, owner, kind, approved,
                      None, None, **extra)
    with _writing(conn):
        conn.execute(f"INSERT INTO declarations ({', '.join(DECLARATION_COLUMNS)}) "
                     f"VALUES ({', '.join('?' * len(DECLARATION_COLUMNS))})",
                     [getattr(row, name) for name in DECLARATION_COLUMNS])
    return row


#: The `allow` fields of a declaration, which `set_allow` writes.
ALLOW_FIELDS = tuple(name for name in DECLARATION_COLUMNS
                     if name == "allow" or name.startswith("allow_"))


def set_allow(conn: sqlite3.Connection, declaration_id: str, *, states: Sequence[str | None],
              **values: Any) -> bool:
    """Write `values` (`allow` fields) to a declaration in one guarded update, only while
    its `allow` is one of `states` (None for none) and no launch has used it; say whether
    this wrote it. Of two writers that race, one writes. Raises `ValueError` for a field
    that is no `allow` field."""
    for field_name in values:
        if field_name not in ALLOW_FIELDS:
            raise ValueError(f"not an allow field: {field_name!r}")
    named = [state for state in states if state is not None]
    where = []
    if named:
        where.append(f"allow IN ({', '.join('?' * len(named))})")
    if None in states:
        where.append("allow IS NULL")
    if not values or not where:
        return False
    sets = ", ".join(f"{name} = ?" for name in values)
    with _writing(conn):
        return conn.execute(
            f"UPDATE declarations SET {sets} WHERE declaration_id = ? "
            f"AND request_id IS NULL AND ({' OR '.join(where)})",
            [*values.values(), declaration_id, *named]).rowcount == 1


def declarations_asked(conn: sqlite3.Connection) -> list[Declaration]:
    """The declarations whose request waits for the user's answer (`allow` `asked`), not
    used, oldest first."""
    return [_declaration(values) for values in conn.execute(
        f"{_SELECT_DECLARATION} WHERE allow = 'asked' AND request_id IS NULL "
        "ORDER BY created_at, rowid")]


def requests_open(conn: sqlite3.Connection, *, module: str,
                  digest: str) -> list[Declaration]:
    """The unused request rows (`REQUEST_KIND`) for `module` and `digest`, whoever asked,
    that wait for an answer or hold a yes (`asked`, `untold` or `allowed`), newest first."""
    return [_declaration(values) for values in conn.execute(
        f"{_SELECT_DECLARATION} WHERE kind = ? AND allow_module = ? "
        "AND allow_digest = ? AND request_id IS NULL "
        "AND allow IN ('asked', 'untold', 'allowed') ORDER BY created_at DESC, rowid DESC",
        (REQUEST_KIND, module, digest))]


def note_once(conn: sqlite3.Connection, kind: str, key: str) -> bool:
    """Add an `events` row of `kind` whose detail is `{"key": key}` unless one is there
    already, in one transaction; say whether this added it. Of two writers that race,
    one adds it."""
    with _writing(conn):
        if conn.execute("SELECT 1 FROM events WHERE kind = ? AND detail_json = ? LIMIT 1",
                        (kind, _encode({"key": key}))).fetchone() is not None:
            return False
        add_event(conn, kind, {"key": key})
        return True


def drop_note(conn: sqlite3.Connection, kind: str, key: str) -> None:
    """Remove the `events` rows `note_once` added for `kind` and `key`."""
    with _writing(conn):
        conn.execute("DELETE FROM events WHERE kind = ? AND detail_json = ?",
                     (kind, _encode({"key": key})))


def use_declaration(conn: sqlite3.Connection, declaration_id: str, request_id: str, *,
                    at: str | None = None) -> bool:
    """Mark a declaration used by launch `request_id`, one made on another machine, which
    writes no row here; say whether this marked it (False when it is unknown or a launch
    already used it)."""
    with _writing(conn):
        return conn.execute("UPDATE declarations SET request_id = ?, used_at = ? "
                            "WHERE declaration_id = ? AND request_id IS NULL",
                            (request_id, at or now(), declaration_id)).rowcount == 1


def use_request(conn: sqlite3.Connection, declaration_id: str, *, module: str,
                digest: str, since: str, at: str | None = None) -> bool:
    """Mark the request row `declaration_id` used, in one guarded write, only while it is
    `module`'s, its digest is `digest`, its answer is yes, it is unused and the yes (its
    `allow_at`, else when it was asked) is no older than `since`; say whether this marked
    it. Of two callers at once, one marks it."""
    with _writing(conn):
        return conn.execute(
            "UPDATE declarations SET request_id = declaration_id, used_at = ? "
            "WHERE declaration_id = ? AND kind = ? AND allow_module = ? "
            "AND allow_digest = ? AND allow = 'allowed' AND request_id IS NULL "
            "AND COALESCE(allow_at, created_at) >= ?",
            (at or now(), declaration_id, REQUEST_KIND, module, digest, since)
        ).rowcount == 1


def release_declaration(conn: sqlite3.Connection, declaration_id: str,
                        request_id: str) -> bool:
    """Mark a declaration that launch `request_id` used unused again, for a launch on
    another machine that made nothing there; say whether it did."""
    with _writing(conn):
        return conn.execute("UPDATE declarations SET request_id = NULL, used_at = NULL "
                            "WHERE declaration_id = ? AND request_id = ?",
                            (declaration_id, request_id)).rowcount == 1


def get_declaration(conn: sqlite3.Connection, declaration_id: str) -> Declaration | None:
    """One declaration, or None."""
    return _declaration(conn.execute(f"{_SELECT_DECLARATION} WHERE declaration_id = ?",
                                     (declaration_id,)).fetchone())


def declarations_log(conn: sqlite3.Connection, *, limit: int | None = None,
                     before: str | datetime | None = None) -> list[Declaration]:
    """Every declaration, newest first, at most `limit`, only those made before `before`
    when it is given."""
    sql, params = _SELECT_DECLARATION, []
    if before is not None:
        moment = before if isinstance(before, datetime) else parse_time(before)
        sql += " WHERE created_at < ?"
        params.append(stamp(moment))
    sql += " ORDER BY created_at DESC, rowid DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    return [_declaration(values) for values in conn.execute(sql, params)]


#: A launch row's name as `identity.shown` writes it: `identity@scope`, or the identity
#: alone when it has no scope or holds its `@` already.
_SHOWN_SQL = ("CASE WHEN scope IS NOT NULL AND scope <> '' AND instr(identity, '@') = 0 "
              "THEN identity || '@' || scope ELSE identity END")


def launched(conn: sqlite3.Connection, name: str) -> bool:
    """Whether some launch row took `name`: its shown identity (`identity@scope`, or the
    identity alone) or its seat's name equals it. Launch rows are never pruned."""
    return conn.execute(
        f"SELECT 1 FROM launches WHERE (identity IS NOT NULL AND {_SHOWN_SQL} = ?) "
        "OR (preset_kind = 'seat' AND preset_name = ?) LIMIT 1", (name, name)
    ).fetchone() is not None


def prune(conn: sqlite3.Connection, keep_days: float, *, at: str | None = None,
          limit: int = PRUNE_LIMIT) -> dict[str, int]:
    """Delete what is older than `keep_days` and say how many rows of each table went:
    ended runs, with their events and `exits` rows, `exits` rows of an exit refused
    before it had a run, released holds, closed park entries, and declarations no launch
    used. At most `limit` rows of each table go in one call; a run whose events or exits
    are not all gone yet is kept for the next. Open runs, open holds, open park entries
    and used declarations are never deleted by age.

    Two steps clear what a compact at the context limit left, whatever its age, since
    the launcher no longer makes one (`_retire_limit_compacts`): each pending compact
    becomes a `pending-compact-dropped` event and is deleted (`pending_compacts` in the
    count), and each open compact run of mode `limit` is ended (`limit_runs_ended`)."""
    moment = parse_time(at) if at else datetime.now(timezone.utc)
    cutoff = stamp(moment - timedelta(days=keep_days))
    with _writing(conn):
        dropped, retired = _retire_limit_compacts(conn, stamp(moment), limit)
        old = [run_id for (run_id,) in conn.execute(
            "SELECT run_id FROM runs WHERE state = 'ended' AND updated_at < ? "
            "ORDER BY updated_at LIMIT ?", (cutoff, limit))]
        marks = ", ".join("?" * len(old))
        gone = {"run_events": 0, "exits": 0, "runs": 0, "warm_holds": 0, "park_entries": 0,
                "declarations": 0}
        if old:
            gone["run_events"] = conn.execute(
                f"DELETE FROM run_events WHERE id IN (SELECT id FROM run_events "
                f"WHERE run_id IN ({marks}) LIMIT ?)", (*old, limit)).rowcount
            gone["exits"] = conn.execute(
                f"DELETE FROM exits WHERE id IN (SELECT id FROM exits "
                f"WHERE run_id IN ({marks}) LIMIT ?)", (*old, limit)).rowcount
            gone["runs"] = conn.execute(
                f"DELETE FROM runs WHERE run_id IN ({marks}) "
                "AND NOT EXISTS (SELECT 1 FROM run_events e WHERE e.run_id = runs.run_id) "
                "AND NOT EXISTS (SELECT 1 FROM exits x WHERE x.run_id = runs.run_id)",
                old).rowcount
        gone["exits"] += conn.execute(
            "DELETE FROM exits WHERE id IN (SELECT id FROM exits WHERE run_id IS NULL "
            "AND at < ? LIMIT ?)", (cutoff, max(limit - gone["exits"], 0))).rowcount
        gone["warm_holds"] = conn.execute(
            "DELETE FROM warm_holds WHERE rowid IN (SELECT rowid FROM warm_holds "
            "WHERE released_at IS NOT NULL AND released_at < ? LIMIT ?)",
            (cutoff, limit)).rowcount
        gone["park_entries"] = conn.execute(
            "DELETE FROM park_entries WHERE entry_id IN (SELECT entry_id FROM park_entries "
            "WHERE state <> 'open' AND closed_at < ? LIMIT ?)", (cutoff, limit)).rowcount
        gone["declarations"] = conn.execute(
            "DELETE FROM declarations WHERE declaration_id IN (SELECT declaration_id FROM "
            "declarations WHERE request_id IS NULL AND created_at < ? LIMIT ?)",
            (cutoff, limit)).rowcount
    gone["pending_compacts"] = dropped
    gone["limit_runs_ended"] = retired
    return gone


def _retire_limit_compacts(conn: sqlite3.Connection, at: str, limit: int) -> tuple[int, int]:
    """Inside `prune`'s transaction: drop each pending compact with a
    `pending-compact-dropped` event, and end each open compact run of mode `limit`, word
    `retired`. A run with no `compact` event sent nothing and ends `failed`; one past its
    `compact` event may have compacted, so it ends `error`, and that event bounds it as a
    compaction whose outcome no one knows. Returns (pending compacts dropped, runs
    ended). A job still waiting on such a run stops at its `guard`."""
    pending = conn.execute("SELECT request_id, crossing_key, at FROM pending_compacts "
                           "ORDER BY at LIMIT ?", (limit,)).fetchall()
    for request_id, key, pended in pending:
        conn.execute("INSERT INTO events (request_id, session_id, at, kind, detail_json) "
                     "VALUES (?, ?, ?, 'pending-compact-dropped', ?)",
                     (request_id, key.split("|", 1)[0] or None, at,
                      _encode({"crossing_key": key, "pended_at": pended, "word": RETIRED,
                               "detail": LIMIT_COMPACT_RETIRED})))
        conn.execute("DELETE FROM pending_compacts WHERE request_id = ?", (request_id,))
    open_runs = conn.execute(
        "SELECT run_id, EXISTS (SELECT 1 FROM run_events e WHERE e.run_id = runs.run_id "
        "AND e.kind = 'compact') FROM runs WHERE kind = 'compact' AND mode = 'limit' "
        "AND state <> 'ended' ORDER BY created_at LIMIT ?", (limit,)).fetchall()
    for run_id, sent in open_runs:
        outcome = "error" if sent else "failed"
        conn.execute("UPDATE runs SET state = 'ended', outcome = ?, word = ?, detail = ?, "
                     "updated_at = ? WHERE run_id = ?",
                     (outcome, RETIRED, LIMIT_COMPACT_RETIRED, at, run_id))
        conn.execute("INSERT INTO run_events (run_id, at, kind, detail_json) "
                     "VALUES (?, ?, 'ended', ?)",
                     (run_id, at, _encode({"outcome": outcome, "word": RETIRED,
                                           "detail": LIMIT_COMPACT_RETIRED})))
    return len(pending), len(open_runs)


# -- the log verb ----------------------------------------------------------------------


def stale_after_s(current: Mapping[str, Any] | None = None) -> float:
    """How long a row may stay `spawning` or `sending` before it reads as stale:
    `ready.wait_s` plus `first.wait_s`."""
    if current is None:
        from . import settings

        current = settings.current()
    return float(current["ready.wait_s"]) + float(current["first.wait_s"])


def log_lines(*, limit: int | None = None, before: str | datetime | None = None,
              db: str | Path | None = None, env: Mapping[str, str] | None = None,
              stale_after: float | None = None,
              when: datetime | None = None) -> list[str]:
    """What `moxi launcher log --json` prints: one JSON line per launch, newest first,
    `values_json`, `argv_json` and `env_json` expanded and `stale` set. `end` is how the
    launch's process ended (`live.end_words`), or null. A store not made yet has no
    launches; nothing is created to say so."""
    from . import live

    try:
        conn = connect(db, env=env, create=False)
    except store.StoreError as exc:
        if isinstance(exc, store.StoreTooNew):
            raise
        return []
    try:
        rows = [(row, live.end_words(conn, row))
                for row in log(conn, limit=limit, before=before)]
    finally:
        conn.close()
    after = stale_after_s() if stale_after is None else stale_after
    moment = when or datetime.now(timezone.utc)
    return [_encode({**row.as_json(stale_after=after, now=moment), "end": end})
            for row, end in rows]


#: The tables `log --table` reads besides the launches.
TABLES = ("runs", "exits", "holds", "declarations", "queue")


def table(conn: sqlite3.Connection, name: str, *, limit: int | None = None,
          before: str | datetime | None = None
          ) -> list[Run | ExitRow | Hold] | list[Declaration]:
    """The rows of one of `TABLES`, newest first, at most `limit`, only those made before
    `before` when it is given."""
    if name == "runs":
        return runs(conn, limit=limit, before=before)
    if name == "exits":
        return exits_log(conn, limit=limit, before=before)
    if name == "holds":
        return holds_log(conn, limit=limit, before=before)
    if name == "declarations":
        return declarations_log(conn, limit=limit, before=before)
    if name == "queue":
        from . import queue_store

        return queue_store.events_log(conn, limit=limit, before=before)
    raise ValueError(f"not a table log reads: {name!r}")


def table_lines(name: str, *, limit: int | None = None, before: str | datetime | None = None,
                db: str | Path | None = None,
                env: Mapping[str, str] | None = None) -> list[str]:
    """What `moxi launcher log --table NAME --json` prints: one JSON line per row, newest
    first; a run carries its events, oldest first. A store not made yet has no rows;
    nothing is created to say so."""
    try:
        conn = connect(db, env=env, create=False)
    except store.StoreError as exc:
        if isinstance(exc, store.StoreTooNew):
            raise
        return []
    try:
        lines = []
        for row in table(conn, name, limit=limit, before=before):
            data = row.as_json()
            if isinstance(row, Run):
                data["events"] = [{"at": e.at, "kind": e.kind, "detail": e.detail}
                                  for e in run_events(conn, row.run_id)]
            lines.append(_encode(data))
        return lines
    finally:
        conn.close()


__all__ = ["CAP", "add_values", "COLUMNS", "DECLARATION_COLUMNS", "DECLARE_KINDS", "DETAIL_CAP",
           "ALLOW_FIELDS", "ALLOW_STATES", "CHANGE_KIND", "declarations_asked", "drop_note",
           "note_once", "REQUEST_KIND", "requests_open", "set_allow", "use_request",
           "Declaration", "DeclarationUsed", "add_declaration", "declarations_log", "get_declaration",
           "launched", "new_declaration_id", "ENTRY_COLUMNS", "ENTRY_KINDS", "ENTRY_OUTCOMES",
           "ENTRY_STATES", "EXIT_COLUMNS", "EntryOpen", "HOLDER_PREFIX", "ParkEntry",
           "add_entry", "close_entry", "entries_of", "get_entry",
           "new_park_id", "open_entries", "open_entry", "park_holder", "set_entry", "FACTS", "HARNESSES", "MINTED",
           "HOWS", "JOB_GONE", "KINDS", "LAUNCHER", "LIMIT_COMPACT_RETIRED", "RETIRED", "LAUNCH_REFUSED", "LEAVES", "PLACES_SCAN",
           "PRUNE_LIMIT", "RECLAIMED",
           "RUN_COLUMNS",
           "RUN_FIELDS", "RUN_GRACE_S", "RUN_KINDS", "RUN_LEAVES", "RUN_STATES", "SOURCES",
           "STATES", "STEPS", "TABLES", "TARGETS", "VERDICTS", "Busy", "Event", "ExitRow",
           "Inserted", "Hold", "LaunchRow", "Place", "Run", "RunEvent", "RunOpen", "SessionLive",
           "SessionTaken", "TooLarge", "add_event", "add_exit", "add_pick", "add_run_event",
           "advance_run", "chain",
           "NoLaunchLog", "claim", "connect", "crossing_key", "cut", "drop_run", "end_blocked",
           "end_run",
           "ended_sessions",
           "endpoint_gone", "events", "exits_log", "get", "get_run",
           "has_event_after",
           "has_resume_brief_after",
           "held_by_sibling",
           "holds", "insert",
           "holds_log", "Candidate", "candidates", "IDS_PER_READ", "insert_run", "is_launch_parent", "kinds", "launch_of_process", "launched_by", "learn_session", "log", "log_lines",
           "made_by", "newest_session_ids", "read_together", "reading", "rows_of",
           "new_run_id",
           "now", "open_hold", "open_holds", "open_run", "parse_endpoint", "parse_time", "path",
           "picked", "places", "prune", "release_hold", "resolve", "children_of",
           "run_events",
           "run_handoff_paths",
           "run_stale", "runs", "seen_at", "session_ids", "set_facts",
           "set_state", "stale_after_s", "stamp", "table", "table_lines"]
