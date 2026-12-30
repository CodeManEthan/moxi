"""Builders that write harness records in the shapes the harnesses write, for tests.

Other Moxi modules' tests use them too, so they ship in the wheel. They use the standard
library and the core's file writer, and import no test framework. Every builder takes the root it writes under
as an argument and reads no environment variable, so a test decides where its files go.
No line a builder writes is cut from a real record; `research_pair` writes two real
files' figures in lines of its own.

* `ChatExport`: a Claude web `conversations.json` or a zip with its other members.
* `ClaudeTranscript`: a Claude Code session's transcript, its subagent files with their
  sidecars, and workflow agent files.
* `CodexRollout`: a Codex rollout, legacy versions, imported threads and spawned threads
  included, with `write_imports` for the imports file beside the sessions root and
  `spawn_meta` for a spawned thread's line 1.
* `OpenCodeDb`: an OpenCode database with the columns OpenCode writes, written in one
  transaction; `OpenCode2Db` the same for OpenCode 2's store, alone or beside the first.
* `PiSession`: a Pi session file, with `fork` for a fork's file and `research_pair`, a
  parent and its fork rebuilt with the figures of two real Pi files (their ids, times and
  usage; the prompt shortened and the folder a made-up one).
* `CopilotSession`: a GitHub Copilot CLI session's `events.jsonl`, every agent's lines in
  the one file, and its `workspace.yaml`; `helper_run` writes one with a helper and a
  helper's helper.
* `MuseSession`: a Muse Code session folder (`YYYY/MM/DD/<id>/session.jsonl`) of
  envelopes.
* `CoworkAudit`: a Cowork `audit.jsonl` stream-json log written under a `local_*` session
  folder.
* `today_at`: a time for a record a test means to be today that stays on today's local
  date, or a given zone's, in the first minutes after midnight.
* `archive_tests` and `forget_archive_answers`: how sessions tests archive folders, held
  by a test for a block (never answering, a keep time, a callback as each test starts, a
  stand-in answer), and forgetting the answers this process kept.
"""

from .chat import ChatExport
from .claude import ClaudeRequest, ClaudeTranscript, usage
from .codex import CodexRollout, rate_limits, spawn_meta, token_usage, write_imports
from .copilot import CopilotSession, helper_run
from .cowork import CoworkAudit
from .grok import GrokSession, grok_usage
from .muse import MuseSession, muse_usage
from .archives import NEVER_ANSWERS, archive_tests, forget_archive_answers
from .opencode import OpenCode2Db, OpenCodeDb
from .pi import PiSession, fork, pi_usage, research_pair
from .today import today_at

__all__ = ["ChatExport", "ClaudeTranscript", "ClaudeRequest", "usage"]
__all__ += ["CodexRollout", "token_usage", "rate_limits", "write_imports", "spawn_meta"]
__all__ += ["CopilotSession", "helper_run"]
__all__ += ["GrokSession", "grok_usage"]
__all__ += ["MuseSession", "muse_usage"]
__all__ += ["CoworkAudit", "OpenCode2Db", "OpenCodeDb", "today_at"]
__all__ += ["PiSession", "fork", "pi_usage", "research_pair"]
__all__ += ["archive_tests", "forget_archive_answers", "NEVER_ANSWERS"]
