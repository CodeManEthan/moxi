# B3 fix pass (pbc-b3-f1): cloud notes so far

Branch `claude/cloud-build-pbc-b3-build-2-pbc-b3-f1` from a8d05bd279 (the second
builder's tip; the brief's 9db4e401d3). Fix pass of the seven findings L1 to L7 of
`verify-b3-pbc-b3-vb1.md`, under way.

- Read: the cloud prompt, the brief, the verification report, b3-build.md.
- Plan: L1 and L2 by one owner in the core's `proc.run` (a new optional `stop`
  argument): the run's own thread decides between "finished" and "stopped" under one
  lock and is the only one that signals, while the first process is not yet reaped;
  what still runs of the run is read from the members it has seen (and, on Windows,
  from the job it keeps open) until nothing is left. The rounds watch only asks.
- L3 to L7 follow in rounds.

## Hand-in

state: left
left: all of L1 to L7, under way in this session
owed: none yet
