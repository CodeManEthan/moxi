# Browser tests that word a date by their own clock: build of B1 (cloud notes, in progress)

First command 17:48:26 UTC. Base 09bc31e8c.

So far (S1):
- usage test_browser_overview.py and test_browser_windows.py whole at Jan 2, 2027 12:00 UTC (scratch plugin moving time.time, time.time_ns, the test modules' datetime.now and every new browser context's clock): 44 passed, three runs. The three named tests also green at Dec 31 18:31, Jan 1 00:30, Jan 2 12:00, Nov 2 2026 (page clock only) and at the real time. The first builder's three reds did not repeat.
- sessions test_browser_list.py at Jan 2, 2027: the same 14 red. Every red shows the page's day groups on the real day (Today = Dec 31, "Tue Dec 29") against expectations counted from the moved DAYS ("Thu 2026-12-31"). The page's `today` comes from the shell's page server, a child process (`moxi.proc.spawn` in moxi_ui.testing.shell), whose clock the plugin does not move. The test clock's own, by reading; written up in full in the final report.
