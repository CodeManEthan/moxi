"""memory's interfaces 2, 3 and 4, the module other Moxi modules reach
(`moxi_memory.api`). Interface 3 is interface 2 and `export`. Interface 4 is interface 3
and `weigh`, `note` and `Weighing`.

* `search(query, *, project=None, since=None, harness=None, results=False,
  subagents=False, scratch=False, forks=False, limit=10) -> Result`: search past
  sessions. A `Result` holds `hits` (each a `Hit`; the hits holding every word come
  first), `rows` (how many rows were searched), `filling` (a `Filling` while the first
  full read hasn't finished, else None), `rebuilding` (the start time of a running
  rebuild, else None), `unread` (the archive folders no walk has listed whole yet, whose
  sessions are not in the results) and `widened` (whether hits holding only some of the
  words were added to fill the list; each such hit's `every_word` is False).
* `status() -> Status`: the index, its reads, a running rebuild, the session table, and
  each folder of each harness as the last run found it.
* `IndexMissing` and `IndexUnreadable`: what `search` raises when there is no index to
  read, or one that can't be read. A search never answers those with an empty list.
  `StateUnreadable`, a kind of `IndexUnreadable`, says the index reads but memory's
  state store, which holds the session table, doesn't.
* `cut(query)`: the tokens a query is searched for.
* `export(root=None, *, to=None, push=True, cwd=None, env=None) -> Exported`: write one
  project's past sessions, redacted again, to its export folder, and commit and push it
  through repo's committer when repo is installed (`moxi_memory.export`). It never
  raises for a case it refuses: `Exported.ok` is false, `refused` says why, and `lines`
  holds every line the CLI prints.
* `weigh(text, *, project=None, session_id=None, scratch=False, forks=False,
  subagents=False, timeout_s=None, env=None) -> Weighing`: which parts of a prompt past
  sessions hold, in how many and when last, which units none or one holds, and the two
  past sessions closest to it (`moxi_memory.weigh`). With `timeout_s` it returns what
  it counted in that time, `partial` true, and never raises for lateness; a missing or
  unreadable index or state store raises as `search` does. `note(weighing)` is the
  short text a session reads, or None when there was nothing to weigh.

Reading a session is sessions' (`moxi sessions read`), not memory's: a hit names its
harness, session and time for that.
"""

from __future__ import annotations

from .export import Exported, export
from .index import IndexMissing, IndexUnreadable, StateUnreadable
from .search import Filling, Hit, Result, cut, search
from .status import Status, status
from .weigh import Weighing, note, weigh

__all__ = ["search", "Result", "Hit", "Filling", "status", "Status", "IndexMissing",
           "IndexUnreadable", "StateUnreadable", "cut", "export", "Exported", "weigh",
           "Weighing", "note"]
