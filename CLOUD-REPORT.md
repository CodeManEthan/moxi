# Cloud build: launchd-install-again, stage B1 (in progress)

First command 09:36:40 UTC. Base 0ea338773ce6fd3e396a292be76bc690f43bc0fe (the named ci/ ref was gone; fetched the commit itself).

Baseline of packages/moxi at the base: 8102 passed, 12 failed, 205 skipped (279 s, -n 2). The 12 red at the base: test_install_person.py (10) and test_terminal_walk.py (2), both about a person at a terminal and the process tree of this sandbox.

The slice is written and its tests are being run; this file is rewritten whole at the end.
