# Build report: connector status off the loop (cloud session)

Notes in progress; the full report replaces this.

- First command: 2026-12-31 03:15:50 UTC.
- Branch claude/cloud-build-cnls-b1 at base 37e9325fad49866a9392a11d4d711753af851240.
- Connector suite at the base, Linux (this container, 4 cores), -n 2: 1433 passed in 35 s.

## The measurement (before any build)

A throwaway `moxi-connector-server` of this session's own, in a scratch home, with every
provider of the `moxi.connector.providers` group started (comms, launcher, memory, notes,
projects, rounds, sessions, usage; comms without its daemon). memory's index filled by its
own writer (`moxi_memory.index.writer`) with 400,000 rows over 4,000 sessions and 4,000
agents, 8,000 of them with no writer (the file about 1 GB). The other stores empty.

Each provider's `status()` alone, in-process, seconds (first read, then a second):

| provider | warm | cold page cache | cold, a disk writer running |
|---|---|---|---|
| memory | 0.012-0.029 | 0.424, 0.585 | 1.529, 1.569 |
| notes | 0.010 | 0.010 | - |
| every other provider | <= 0.002 | <= 0.002 | - |
| `instructions.status()` | 0.001 | 0.001 | - |
| the rest of `status_rows` | about 0.015 | about 0.016 | 0.016-0.025 |

Against the server's control socket (`checks.ask("status")`): 0.015-0.032 s warm, 0.368 s
cold, 1.720 s cold with the disk writer. The server's own loop guard logged "the loop was
blocked for 0.34 s" and "the loop was blocked for 1.66 s" at those two asks, and nothing
at all over six full `moxi doctor --json` runs on a warm cache (three of them with 12 CPU
hogs and a disk writer running).

What holds the loop: `Control.status`, run on the loop, and in it memory's `search` row
(`moxi_memory.connector.search_row`): `count(*)` over the whole `rows` table and the scan
for rows with no writer, which read the whole index from disk when it isn't cached. It
grows with the index and with a busy disk; a store larger than this one on a machine at
load 21 gives the seconds the server's log shows. A full doctor asks `status` twice (the
`process` row's snapshot and the `server` HEALTH row). The lead is right; comms' status,
untimed before, takes 1 ms here (its store holds no names).
