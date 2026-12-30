# Fix pass (oc2-b3-f1), notes in progress

Cloud session, started 13:11:17 UTC on 2026-12-30, branch `claude/cloud-build-oc2-b3-f1` from `6926b48087888bddec545b47731ea9811200a181`.

Found so far:
- L20: the 2.x cursor keeps `m` over every message id; a fork's notice (`msg_fork_notice_<session id>`) and its copies (`msg_<fork session id>_<seq>`, and session ids shrink with time) sort above every ordinary id. Plan: `m` and its count over ordinary ids (`msg_` and no other underscore) only, worked out in Python from one id scan; fork rows grouped per fork and counted apart, read again when a group is new or its count moves.
- L23: `message_records_2` reads `session_part` only. Plan: without parts, read `data.content` items.
- L24: whole-database read gives the copy from both stores. Plan: skip 2.x messages whose id the 1.x `message` table holds.
- L25: usage files a request's `time` as `ts`; a completed compaction has none, so it lands with a NULL `ts` and falls out of every dated report. Plan: take the row's `time_updated`.
- The look at a real 2.7.0 fork's columns can't be made here: this session starts no harness.

state: left
