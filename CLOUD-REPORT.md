# Build report: connector status off the loop (cloud session)

Notes in progress; the full report replaces this.

- First command: 2026-12-31 03:15:50 UTC.
- Branch claude/cloud-build-cnls-b1 at base 37e9325fad49866a9392a11d4d711753af851240.
- Connector suite at the base, Linux (this container), -n 2: 1433 passed in 35 s.
- Measurement under way: real providers from the `moxi.connector.providers` group in a
  scratch home. With empty stores every provider's `status()` takes under 25 ms (memory
  the slowest, 23 ms on its first read). memory's `search` row counts its whole `rows`
  table and scans it for rows with no writer, so it grows with the index; a filled index
  is being timed next.
