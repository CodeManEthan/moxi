"""The line of runs that wait for the machine's check lock, and the record of who holds it.

`files.lock` alone lets whichever waiter tries first after a release win. So a run that
must wait takes a ticket in the line (`take`), a file `<n>.json` in
`STATE/rounds/locks/check.line/` (`line_dir`), `n` one above the highest there and
zero-padded to twelve digits, holding the waiting process's `pid` and `created` (its
start time, so a pid given to another process since never matches), its `round`,
`stage`, `step` and `repo`, the run's `memory_mib` and `workers` (how many test workers it
uses) when it declares them, `alone` when it must run alone, `cwd`, the run's root, when
its caller names one, and `since`, when it was taken; `memory_stand_in` (`STAND_IN`) when
its `memory_mib` is the machine's `need_mib` standing in for a declaration (`StandIn`).
At each poll of its own a waiter writes into it the reason that held it, `waiting_on`
(`WAITING_ON`: a `Decision` reason; `order` when it made no decision of its own, `window`
while the window after a whole check holds it), and `waiting_since`, when that reason
began, the file rewritten only when the reason changes (`_note_waiting`); neither reaches
the holder record, nor stays on a ticket placed on a lane and restored, nor moves the
stall clock. Every change to the line is made under `check.line.lock` beside it, held
only while files are listed, written or removed (`changing`). A signal that would end the
main thread during a change, a Ctrl-C included, is held back until the change has let that
lock go, so it never leaves the lock taken; a wait for the lock still ends on one.

Each poll (`LINE_POLL_S`) a waiter removes every dead ticket (no live process has its
`pid` and `created`, as `moxi.proc.alive` reads it on every system) and touches its own
(`remove_dead`). It is first when no ticket ahead of it is live and fresh: a ticket not
touched for `TICKET_STALE_S` belongs to a waiter that lives but does not run, and is
passed over, not removed, until it is touched again. The first tries the check lock,
which stays what keeps two runs apart and still dies with its process; a later ticket
tries only as a whole check passing those ahead of it (below). A run removes its own
ticket under the line's lock too (`leave`), so no waiter reads it then.

**A run's own ticket.** A ticket's number is given again once its file is gone, so a
ticket holds `ticket_tag` (`TICKET_TAG`), a random tag its wait gives it and keeps
through a rewrite, a step out of the line and back (`take_again`), and a lane that ran
nothing (`restore`). A wait removes, rewrites, renames, touches or gives up the ticket at
its file only when that file holds its tag, read in the same hold of the line's lock as
the act (`own_ticket`); a ticket of another run that stands there, one with no tag
included, stays as it is, and the wait counts as having no ticket. A ticket with no tag,
as an older rounds writes it, is waited behind, and removed when dead, as any other. At
each poll a wait looks for its own ticket (`keep_place`); one it finds gone, while it
neither has its place nor has stepped out of the line, takes a new one where the old
stood, with what the old held when the wait read it last: its level, rank and priority,
its wait identity, and its place in line as `line_n`, so it stands ahead of what came
after it (but for a ticket taken at its own number once that was free, which stands just
ahead of it), and says so in a line of its own (`lost_words`).

A lander's ticket holds `first`: it is ahead of every ticket without it. Within either
group a build's ticket stands by its build's urgency level, `level_order` (the level's
order less the plain level's, so the plain level is 0, lower first; a level no longer
configured may stand half a step from it), then by its `rank` within that level, higher
first; then a higher `priority`, the line's hand-raised order, goes first, and the rest
keep the order they came in (`order`). A ticket with no `level_order` or `rank`, or one
that doesn't read as a number (a lander's, a held command's, one an older rounds wrote,
a build's at the plain level and rank 0), stands at the plain level, rank 0. So `--first`
raises a ticket only among the tickets of its own level and rank. A waiter already
running code that does not read `priority` keeps its old order until it ends; the lock
still prevents two runs at once.

A waiting ticket whose build's level or rank changes is rewritten where it lies
(`restand`), under the line's lock, keeping what others wrote on it and ending its lanes'
stored ownership, as `prioritize` does. A run whose build no longer runs at all leaves the
line (`step_out`, its lanes' ownership ended) and later takes a new ticket at the end of
its level and rank (`take_again`), keeping a hand-raised `priority` and the place its
run's first ticket gave it.

**A run of several tickets.** A pre-check runs its parts one after another, each under a
ticket and a place of its own (step `precheck`, `part`), and then the check. A later
ticket brings the run's `line_n`, so it stands where the run's first did, or behind a
whole check already waiting at its level, rank and priority, whichever is later
(`take`): nothing of the run starts ahead of a whole check that is first. It brings
the run's `priority` too. A
ticket raised while it waits hands both on through its holder record, and a raise made
while the part runs, with no ticket to write on, is written into that record by
`prioritize` from whatever process; the run reads it as its place is let go
(`Taken.left`). A part whose command takes no ticket after it says so (`last_ticket`), and
such a raise is refused.

A coordinated check ticket opts in with `lanes`, a random `wait` identity, its first
number `line_n` and a `turn`. Each lane has one stored owner in `lane-owners.json`; a
live owner stays its head until a stored change ends that ownership. Placement renames
the active record to `<wait>.away`, which is not waiting and older readers ignore.
A definite no-run answer rewrites it fresh and restores it under a new number while
`line_n` keeps its order. Every state change and owner write holds `check.line.lock`.

**The places a ticket takes.** A ticket may name in `takes` (`TAKES`) the places its run
would start at now: `TAKES_HERE`, this machine, and lanes. Its waiter rewrites the field
as that changes (`rewrite_takes`), the ticket keeping its number. This machine's line is
the tickets that take this machine (`takes_here`): any other is ahead of nobody in it,
is not first, opens no window, moves no run behind it and holds no gate open. A lane's
line is the tickets that take that lane (`lane_names`). A ticket without the field takes
this machine and each of its `lanes`.

**Waiting for a place in the cloud.** While a project's cloud is full, takes no check, or
an earlier check waits for it, one that may go there says so on its ticket (`FOR_CLOUD`),
whatever machines it takes meanwhile, none included. Those of one project go back to the cloud in the line's order,
and a check with no such ticket ahead of it alone may go there (`ahead_for_cloud`).

**The check lock is a counting lock** (`slot`): up to `check_lock.at_once` runs hold it
at once, each holding one of its places, a lock file of its own, `check.lock` for the
first and `check-<k>.lock` for the k-th (`slot_path`), each with its holder record beside
it, `check.holder.json` and `check-<k>.holder.json` (`holder_file`). The first live
ticket decides under `check.line.lock`, reading every place there is (`places`): 1 to
the higher of `at_once` and the highest `check-<k>.lock` in the folder. A place is held
when its lock can't be taken, or when its holder record names a run that still lives
though the rounds process that took it is gone (an orphan, `run_alive`). With no place
held the run takes the first at once and reads no memory. With some held, fewer than
`at_once`, it starts beside them only when it and every held place declare
`memory_mib` and the available memory, read then, covers the need (`decide`): the
`need_mib` given when above 0 (with `by_package`, the run's own need in its place,
below), else its own `memory_mib` plus theirs. With
`reserve_growth` and `need_mib` above 0, the room each held place's run may still grow
into comes off the available memory first (`growth_mib`): what it is expected to reach
(`held_expect_mib`: its record's `expect_mib`, else its declared `memory_mib`, read
whatever measure the record is in, else `need_mib`) less what it uses now (its
`use_mib`, else 0, and 0 for an orphan's). Then it takes the lowest free place from 1
to `at_once`.
Every held place counts, whatever `at_once` says now, so lowering it starts nothing
beside a running check. A lock file is never removed.

**With `check_lock.by_memory`** and `need_mib` above 0 no number of places is fixed:
`at_once` is not read, the places read are 1 to the highest `check-<k>.lock` and one
more (`places` given no `at_once`), and a run beside others takes the lowest free one
when the room kept for the running checks to grow, always taken off, leaves its need
free: every held check's expected peak, its own need included, fits the memory there is.
A run with no place held still takes the first and reads nothing. A look opens only the
lock files there are: a missing one is a free place with no holder, and its file is made
only by the run that takes it, so the files never number more than the most places held
at once, however often a waiter looks.

**The test-worker budget.** With `check_lock.workers_max` above 0, whether places follow
`at_once` or memory, a run starts beside others only when its own `workers` and those of
every held place come to at most `workers_max`; a run or a place that declares none
counts as every logical CPU (`cpu_count`).

**A run that must run alone** (`alone`, from its table) takes a place only when none is
held, and while it holds one nothing starts beside it.

**A whole check Moxi started by itself** (`SELF_STARTED` on its ticket: the check a
launcher's queue job runs with `--if-due`) takes no place here while another whole check
(`Held.is_whole_check`: a run of the step `check` that is no lander's), of any build,
holds one, an orphan's too, and says so (`checks`). While it waits so it stands ahead of
nobody (`_remove_dead`, `front`): every other ticket goes on as though it weren't there.
It keeps its ticket, its number and its turn, and once no whole check holds a place it is
first again where its number stands. A check asked for by hand, a lander's run, a
pre-check part, a plain pre-check, a held command and a picture set start as they would
without it, and none of them waits for it; nor does one such check wait for another that
only waits. **Free disk.** With
`check_lock.disk_need_mib` above 0, a run starts beside others only when the filesystem
that holds its root (`cwd`, else the check lock's own folder) has that much free
(`disk_free_mib`). Both are read whenever more than one run may hold the lock, at
`at_once` above 1 or by memory, whatever `need_mib` says.

**Memory pressure.** With places following memory and the core memory gate's pressure
figure above 0 (the core's `memory_gate.psi_some_avg60_max`, which the caller reads into
`Limits.pressure_max`; rounds has no key of its own), a run starts beside others only
while the gate's pressure reading (`pressure_now`, `moxi.memgate.pressure`, some avg60) is
at or under it. Where the gate reads none (off Linux, or a kernel with no pressure file)
the limit passes; a reading that fails holds the run, as it holds the gate's launches,
and so does a figure the caller couldn't read with none read before
(`Limits.pressure_problem`), as the gate refuses its launches while the core's config
can't be read.
Each reading (the memory, the pressure, then the free disk) is taken once per poll, before
any limit is tested, and the first limit that fails, alone, then memory, then workers, then
pressure, then disk, names the wait.

**Before any start**, with no place held too, the line reads its gate (`Gate`), each
limit off unless set: the free memory there must be (`check_lock.start_free_mib`), and by
the machine's 1-minute load (`load_now`) the seconds since the line's last start
(`check_lock.start_spacing_s`: the figure of the lowest load the machine is under). **The
spacing counts only while the run started last still holds its place**
(`since_last_start`), an orphan's included: `check.last-start.json` keeps when it started,
its place and its `run_tag`, and once it has let that place go the next start waits for no
spacing. At or above the highest load nothing starts until a live ticket has waited
`check_lock.load_wait_max_s`; then the first in line starts whatever the load, the highest
load's seconds after the last start while that run holds its place. A command held a place
by hand (step `hold`, `name` in place of a round) keeps the spacing, at most
`check_lock.hold_spacing_max_s` of it when that is above 0, and is never held by the load
itself, so it reads no wait limit. These are tested after the limits above.

**The window after a whole check.** With `check_lock.between_checks_s` above 0, a whole
check (any run but a lander's, a pre-check part's, a plain pre-check's or a held
command's) that lets its place go while another whole check waits, live and fresh, opens
a window for that many seconds, written in the same hold of the line's lock as its record
is removed (`check.window.json`, `window_now`); a whole check that dies holding its place
opens none. While it is open the line is in `window_order`: at one level, rank and
priority the runs that are not whole checks stand ahead of the whole checks, each where its
run's first ticket stood (`kept_n`, which `take` keeps from the `line_n` given before it
moves the ticket behind the whole checks waiting), and a whole check tries no place but
waits, saying so (on a lane, refused with the reason `window`). A whole check that stands,
by level, rank and priority, before every live ticket and place of those runs and before
the plain level at rank 0 and priority 0 (`_raised`) does not wait, and a whole check's
start ends the window.
It ends early, `ended_at_s` written, when the first of those runs is refused with none
of them holding a place for a reason that would not hold the first whole check waiting
(its own `alone`, `memory_mib`, memory need, workers or disk, by the figures on that
whole check's ticket, a figure it lacks ending nothing), and when a waiting whole check
reads none of them waiting or holding a place and the line's state unchanged for at
least `LINE_POLL_S` since it first read it so. A place held with no record that can be
read counts as theirs. A lander passes it by.

**A lander** waits for whole checks and other landers alone. The places of pre-check
parts and held commands, orphans of them too, are neither held nor free to it: it takes
the lowest place no run holds, above `at_once` when parts have the rest, its waiting
lines leave them out, and it passes the gate and writes no last start. It is one way: to
a part, a held command or a check, a lander's place, workers, use and room count like
any run's.

**A picture run** (the render verb's, `PICTURES` on its ticket and holder record,
`pictures_level`) carries its build's level as a check does, and stands
`PICTURES_BEHIND` after it: behind every check of that level and ahead of the next one,
by `order` as it stands, so an older rounds, which reads `level_order` alone, orders the
line as this one does. While it holds a place, its run reads the line at each poll
(`gives_way_to`): when the first live, fresh ticket here of its build's level or a more
urgent one, no lander's and no picture run's, waits for something it may hold
(`GIVES_WAY_FOR`), it gives way: its command is ended with the stop a timeout ends it
with, its place is let go once nothing of the run lives (`run_left`), and it takes a new
ticket. It does so at most `GIVE_WAY_MAX` times (`GAVE_WAY`, carried on its next
ticket); then it keeps its place to the end. A ticket that names no reason, as one an
older rounds wrote may, is given way to by nothing, and an older picture run, which has
no `PICTURES`, stands and runs as any ticket does. To every check the picture run's
ticket and place count as any other's.

A waiter whose caller gives a reader of the figures (`limits`, giving a `Limits`) calls
it at every poll, and decides by what it gives then: a lowered `need_mib` or a raised
`at_once` reaches a run already waiting. Its waiting line is said again when the figures
in it change. While the reader names a problem (the settings can't be read) the waiter
keeps the last good figures, says so once, and says once when they read again
(`FiguresSaid`); neither line touches its stall clock.

The run that holds a place writes its holder record (`write_holder`): the ticket's
fields less `since`, with the priority it was raised to and the level and rank its ticket
had last, `check_lock` (which place), its
`memory_mib`, `workers` and `alone` when declared, the run's `run_tag`, the `measure` its memory figures are in (below),
`expect_mib` when its repo and step have enough peaks, or its own need's figure when it
was admitted on one (below; for a pre-check part or a held command with neither, the
`need_mib` it was admitted on), then `since`, the time it
took the place; it adds `output` (the run's output file) and `cwd` (the working directory it starts in, the root its ticket named when one
was given) through `update_holder`, and `run_pid` and
`run_started` once its command has started (`name_first`), and removes the record when
it releases. A reader trusts it as the holder's only while its `pid` and `created` name a
live process (`holder`). The doctor's
check lock row reads all of this without taking any lock (`tickets`, `holder`,
`lock_pid`, `orphan`), and who is first in line and what holds it through `front`, which
orders the line and decides as a waiter's own poll does (`line_order`, `window_holds`,
and the decision `_try` makes once it has read the places), from the places as the
doctor read them, writing and removing nothing.

While its command runs, the holder samples the run's memory every `SAMPLE_S`
(`sampling`): the memory of its first process and every descendant (`tree_mib`), written
into the record as `use_mib`, with the highest so far as `peak_mib`. **The measure**
(`system_measure`) counts each page once where the system can say so: `PSS`, each
process's proportional set size, where psutil gives it (Linux); else `RSS`, the resident
set size, which counts a shared page once per process (macOS, Windows). Every figure of
one record, one peaks file and one admission is in one measure, never two mixed. A
process that refuses its PSS read makes the sample give no figure: `use_mib` is written
null and the run records no peak, and the holder's error stream says so once. When the run ends,
however it ends, its peak is added to its measure's peaks file beside the check lock
(`peaks_file`: `check.peaks.json`, `PEAKS_FILE`, for RSS; `check.peaks.pss.json` for
PSS; `remember_peak`), under the record's repo and step (`precheck:<part>` for a part,
`hold:<name>` for a held command: `peaks_key`), the newest
`check_lock.peak_runs` kept (`Limits.peak_runs`). What a run is expected to reach
(`expected_mib`) is the highest of those in the system's measure, once there are
`peak_min_runs`. A held place whose record is in another measure (one with no `measure`
is RSS) reads as one with no `expect_mib` and no `use_mib`. The stall clock reads no
sample.

**A run's parts.** When the holder record names the packages the run picked (`pick`,
with `pick_folder`, the folder of each relative to the run's root with `{name}` filled),
each sample also reads each process's working directory (`tree_parts`). The run's root
is the working directory recorded when it starts, or its first process's when none was
recorded. A process belongs to the picked package whose folder holds its working
directory, else to its parent's package, else to the run's own part, `""`. The
sample's whole figure is credited to each package with a process in it, or to `""` when
none has, and each part's peak for the run is the highest credited to it. When the run
ends those peaks are added to its measure's package peaks file
(`package_peaks_file`: `check.package-peaks.json`, `PACKAGE_PEAKS_FILE`, for RSS;
`check.package-peaks.pss.json` for PSS; `remember_parts`) under its repo, step and part, the newest `peak_runs` kept, whatever
`by_package` says. A run's estimate (`estimate_mib`) is the highest figure among its
pick's packages and its own part, a part with fewer than `peak_min_runs` peaks reading
as its repo's `expected_mib`; a run with no pick's is its repo's. With
`check_lock.by_package` and `need_mib` above 0, a run's need (`own_need`, a `Need`) is
that estimate plus `reserve_mib` and `growth_mib`, and is what it needs free to start
beside others in place of `need_mib`; with no estimate, its own declared `memory_mib`
plus both (`Need.by_declared`); a run that declares none, or whose figure is a stand-in,
needs `need_mib`. Its holder record's `expect_mib` is then that estimate or declared
figure, so the room kept for it to grow is.

**The pass.** With `check_lock.pass` (`Limits.passing`), read only while more than one
run may hold the lock, a whole check that is not first may try for a place at a poll when
every live, fresh ticket ahead of it can be passed (`_passable`): its `waiting_on` is a
limit of its own figures (`PASSABLE`: `memory`, `workers`, `disk` or `pressure`; no
other reason, no `waiting_on` and none unknown), or it only waits its turn
(`_waits_its_turn`: a part's, a plain pre-check's or a held command's ticket, which never
passes, with `order` written and a ticket ahead of it); it is no lander's; and with
`check_lock.pass_max_s` above 0 it has waited less than that since its own `since`. Under
the line's lock the passer reads the places, the free memory, the pressure and the load
once (`_Readings`, the disk once per root) and first decides for each ticket it would
pass by that ticket's own figures, but for one that waits its turn, which can't start at
this poll whatever is free; when any of them would start now it takes nothing,
writes `order`, and leaves that ticket the place at its own next poll. Else it decides
for itself, every limit and the gate held to its own figures, the `load_wait_max_s` of
its gate counting only its own wait. The passed ticket keeps its place. A part, a plain
pre-check, a held command and a lander never pass, and a whole check the window after a
whole check holds tries nothing.

**Whether a run lives** once its rounds process is gone (`run_alive`) is read from its
holder record: its first process by `run_pid` and `run_started` (`moxi.proc.alive`),
not the run when its environment can be read and carries another `MOXI_RUN_TAG` (one
that reads empty, as in the instant of an exec, carries none); and, on Linux and macOS,
any process whose environment carries the record's `run_tag`, those that read empty read
once more before none is said to. On
Windows the first process alone decides, since the run's job ended the rest with its
rounds process. A pid given to another process since never matches: it has another
start time, and no tag.

A removal never ends the run (`remove`). Where another process has the file open, as
the doctor may, Windows refuses to remove it for a moment: it is tried again for
`REMOVE_RETRY_S`, then left. A ticket left is removed by the next poll of any waiter
once its process has ended, and a holder record left is trusted only while its
process lives, and is replaced by the next run's.

A read of a holder record (`holder`, `read_holder`) gives the record whenever its file
is there. Windows refuses an open for the moment a new record is renamed over the file,
so there a refused open is made again for `HOLDER_READ_RETRY_S`; the read says there is
none when the file is not there, can't be parsed, or is still refused then.
"""

from __future__ import annotations

import calendar
import functools
import json
import math
import os
import re
import secrets
import signal
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi import files, proc

from . import log, write
from .errors import UnfencedTest

_WINDOWS = sys.platform == "win32"

#: The line's folder, the lock its changes are made under, and the first place's holder
#: record, all beside the check lock in rounds' folder of lock files.
LINE_DIR = "check.line"
LINE_LOCK = "check.line.lock"
HOLDER_FILE = "check.holder.json"
LANE_OWNERS_FILE = "lane-owners.json"
#: The k-th place's lock file, for k from 2.
SLOT_FILE = "check-{k}.lock"
#: How often a waiter reads the line, in seconds.
LINE_POLL_S = 0.5
#: How long a ticket may go untouched before it is passed over, in seconds.
TICKET_STALE_S = 60.0
#: How long the holder's output may go unwritten before the doctor warns it may be hung,
#: in seconds.
QUIET_S = 1800.0
#: How long a line may show no ticket, holder or run progress before its waiter refuses,
#: in seconds. Six hours is eight times a 45-minute check, leaving room for several
#: healthy checks ahead while still ending a wait on a silent holder.
STALL_S = 6 * 3600.0
#: How long a removal another process's open handle refuses is tried again, in seconds.
REMOVE_RETRY_S = 1.0
#: How long, in all, a read of a holder record Windows refuses is made again, in seconds:
#: a rename over the record (`files.atomic_write`) refuses an open for a moment there. A
#: record that stays refused costs each read this whole wait.
HOLDER_READ_RETRY_S = 0.2
#: The wait between two tries of a refused read of a holder record, in seconds.
HOLDER_READ_STEP_S = 0.005
#: How many digits a ticket's number is padded to.
_DIGITS = 12
#: How often the holder of a place samples its run's memory, in seconds.
SAMPLE_S = 2.0
#: The measures a run's memory is read in: each process's proportional set size, which
#: counts each page once, its share of a page others map too; and its resident set
#: size, which counts a page once per process that maps it.
PSS = "pss"
RSS = "rss"
#: The peaks the holders' runs reached, beside the check lock, in RSS; in PSS the name
#: carries the measure (`peaks_file`).
PEAKS_FILE = "check.peaks.json"
#: The peaks each part of the holders' runs reached (each package a run picked, and the
#: run's own part), beside the check lock, in RSS; in PSS the name carries the measure
#: (`package_peaks_file`).
PACKAGE_PEAKS_FILE = "check.package-peaks.json"
#: When the line last started a run, the place it took and its `run_tag`, beside the
#: check lock (`start_spacing_s`).
LAST_START_FILE = "check.last-start.json"
#: When the window after a whole check opened and, once it ended before its time, when it
#: ended, beside the check lock (`between_checks_s`).
WINDOW_FILE = "check.window.json"
#: A ticket's or holder record's `step` when it is one part of a build's pre-check, and
#: when it is a command held a place by hand (`moxi rounds line --hold`). A lander's run
#: leaves the places of both out of its reading.
PRECHECK_STEP = "precheck"
HOLD_STEP = "hold"
#: The step of a whole check's ticket and holder record.
CHECK_STEP = "check"
#: The field, true, of the ticket and holder record of a whole check Moxi started by
#: itself, which takes no place here beside another whole check.
SELF_STARTED = "self_started"
#: The field, true, of a pre-check part's ticket and holder record when its command takes
#: no ticket after it, so a raise made while it holds its place would reach nothing.
LAST_TICKET = "last_ticket"
#: A build's ticket's urgency level, as its level's order less the plain level's, and its
#: rank within that level (`order`).
LEVEL_ORDER = "level_order"
RANK = "rank"
#: The field of a picture run's ticket and holder record that holds its build's own
#: level (`pictures_level`), its `level_order` standing `PICTURES_BEHIND` after it, and
#: the field that counts how often the run gave way (`GAVE_WAY`), at most
#: `GIVE_WAY_MAX` times.
PICTURES = "pictures"
PICTURES_BEHIND = 0.25
GAVE_WAY = "gave_way"
GIVE_WAY_MAX = 2
#: The reasons a check waits for that a running picture run gives way to (`gives_way_to`):
#: a place, memory or test workers it may hold.
GIVES_WAY_FOR = ("alone", "held", "memory", "unknown", "workers")
#: The field of a ticket that names the places its run would start at now, and the name
#: this machine has there; every other name is a lane's.
TAKES = "takes"
TAKES_HERE = "here"
#: The field, true, of a ticket whose check waits for a place in its project's cloud.
FOR_CLOUD = "for_cloud"
#: The field of a ticket that holds the random tag its wait gave it (`take`), by which the
#: wait knows the ticket at its file is its own and not one taken at that number since
#: (`own_ticket`).
TICKET_TAG = "ticket_tag"
#: This process's threads take the line's lock file one at a time behind this lock, and
#: `_line_thread` is the thread that holds it, so a sampler waits for the run's own
#: change instead of being refused as a second taker of the file.
_LINE_GATE = threading.Lock()
_line_thread: int | None = None
#: The signals a change to the line keeps from their handlers in the main thread
#: (`_hold_signals`); one this system doesn't have is passed over.
HELD_SIGNALS = ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK")
#: Whether the main thread is inside `changing` and not in one of its waits, so a signal is
#: kept from its handler (`_Waits`); and each one kept, as its handler and what the
#: handler gets once the main thread has left (`_let_signals_go`).
_holding_signals = False
_held_signals: list[tuple[Callable, int, object]] = []
#: The clock and the sleep this module's waiting and retry loops use. A test that fakes
#: them patches these, never the `time` module every thread in the process shares.
_monotonic = time.monotonic
_sleep = time.sleep
#: The clock the window after a whole check is dated by, patched the same way.
_wall = time.time


def order(ticket: Ticket) -> tuple[int, float, int, int, int, int]:
    """Where `ticket` stands: landers first, then its build's level (`level_order`,
    lower first), then its rank (higher first), then higher priority, then the wait's
    first number and its current number. A ticket with no level or rank stands at the
    plain level, rank 0. Older tickets have no `line_n`, so their own number supplies
    both final fields."""
    try:
        priority = int(ticket.fields.get("priority", 0))
    except (TypeError, ValueError):
        priority = 0
    line_n = ticket.fields.get("line_n")
    if isinstance(line_n, bool) or not isinstance(line_n, int) or line_n < 1:
        line_n = ticket.n
    return (0 if ticket.fields.get("first") else 1, _level_order(ticket.fields),
            -_rank(ticket.fields), -priority, line_n, ticket.n)


def _level_order(fields: Mapping) -> float:
    """A ticket's or holder record's `level_order`: a whole number or a fraction; 0, the
    plain level's, when it is missing or doesn't read as a finite number."""
    found = fields.get(LEVEL_ORDER)
    if isinstance(found, bool) or not isinstance(found, (int, float)) \
            or not math.isfinite(found):
        return 0
    return found


def _rank(fields: Mapping) -> int:
    """A ticket's or holder record's `rank`: a whole number, 0 when missing or not one."""
    found = fields.get(RANK)
    return found if isinstance(found, int) and not isinstance(found, bool) else 0


def _stands(record: Ticket | Mapping) -> tuple[float, int, int]:
    """Where a ticket or record stands before its line number: its level, rank and
    priority, as `order` compares them (lower first)."""
    fields = record.fields if isinstance(record, Ticket) else record
    return _level_order(fields), -_rank(fields), -_priority(fields)


def window_order(ticket: Ticket) -> tuple[int, float, int, int, int, int, int]:
    """Where `ticket` stands while the window after a whole check is open: as `order` has
    it, but at one level, rank and priority the runs that are not whole checks come first,
    and a run's
    later ticket stands where its first did (`kept_n`), not behind the whole checks that
    waited when it was taken."""
    first, level, rank, priority, line_n, n = order(ticket)
    kept = ticket.fields.get("kept_n")
    if isinstance(kept, int) and not isinstance(kept, bool) and kept >= 1:
        line_n = kept
    return first, level, rank, priority, 0 if _fills_window(ticket.fields) else 1, line_n, n


def _fills_window(record: Mapping) -> bool:
    """Whether a ticket or holder record is a run the window after a whole check is for:
    a pre-check part's, a plain pre-check's or a held command's."""
    return record.get("step") in (PRECHECK_STEP, HOLD_STEP)


def _whole_check(fields: Mapping) -> bool:
    """Whether a ticket is a whole check's: not a lander's, nor a run the window is for."""
    return not fields.get("first") and not _fills_window(fields)


@dataclass(frozen=True)
class Ticket:
    """A ticket in the line: its number `n`, its file `path`, what it holds (`fields`)
    and when it was last touched (`touched_s`, seconds since the epoch)."""

    n: int
    path: Path
    fields: Mapping
    touched_s: float

    @property
    def dead(self) -> bool:
        """Whether no live process has the ticket's pid and start time."""
        return not _alive(self.fields)

    def stale(self, now_s: float) -> bool:
        """Whether the ticket has gone untouched for `TICKET_STALE_S` at `now_s`."""
        return now_s - self.touched_s >= TICKET_STALE_S


def line_dir(lock_path: Path) -> Path:
    """The line's folder beside the check lock `lock_path`."""
    return lock_path.with_name(LINE_DIR)


def lane_owners_file(lock_path: Path) -> Path:
    """The stored owners of automatic lanes, in the line folder."""
    return line_dir(lock_path) / LANE_OWNERS_FILE


def holder_file(lock_path: Path) -> Path:
    """The holder record of the check lock's place whose lock file is `lock_path`:
    `check.holder.json` for `check.lock`, `check-<k>.holder.json` for `check-<k>.lock`."""
    return lock_path.with_name(f"{lock_path.stem}.holder.json")


def slot_path(lock_path: Path, k: int) -> Path:
    """The lock file of the check lock's `k`-th place, beside the first, `lock_path`."""
    return lock_path if k == 1 else lock_path.with_name(SLOT_FILE.format(k=k))


_SLOT_NAME = re.compile(r"check-([0-9]+)\.lock")
def places(lock_path: Path, at_once: int | None) -> list[int]:
    """Every place of the check lock to read: 1 to the higher of `at_once` and the
    highest `check-<k>.lock` beside `lock_path`; with `at_once` None (no number of places
    fixed), 1 to the highest there is and one more."""
    try:
        names = [entry.name for entry in lock_path.parent.iterdir()]
    except FileNotFoundError:
        names = []
    found = [int(match.group(1)) for name in names if (match := _SLOT_NAME.fullmatch(name))]
    if at_once is None:
        return list(range(1, max([1, *found]) + 2))
    return list(range(1, max([at_once, *found]) + 1))


def _alive(fields: Mapping) -> bool:
    try:
        found = proc.ProcId(int(fields["pid"]), float(fields["created"]))
    except (KeyError, TypeError, ValueError):
        return False
    return proc.alive(found)


def me() -> dict:
    """This process's `pid` and `created`, as a ticket or the holder record holds them."""
    found = proc.identity(os.getpid())
    return {"pid": os.getpid(), "created": None if found is None else found.started}


@contextmanager
def changing(lock_path: Path) -> Iterator[None]:
    """Hold the line's own lock for a change to it. Threads of one process wait for each
    other; a thread that already holds it gets `RuntimeError` at once.

    In the main thread a signal with a handler in Python (`HELD_SIGNALS`), whoever set it,
    is held back from the moment the change begins until it has let everything go, and
    its handler gets it then: its
    mark (`_line_thread`), `_LINE_GATE` and the lock file, whose core lock keeps a mark of
    its own. So a signal that comes as the lock is taken or let go, or as the context
    manager enters or exits, leaves nothing held, and `leave` works right after it. The
    waits stay open to a signal: the gate and the lock file are each tried for at most
    `files.POLL` at a time, with the signals held back, and between tries a signal held
    back is raised, and one that comes is raised at once (`_let_signals_through`)."""
    global _line_thread
    me = threading.get_ident()
    if _line_thread == me:
        raise RuntimeError("the check line's lock is already held by this thread")
    line_dir(lock_path).mkdir(parents=True, exist_ok=True)
    holds = _hold_signals()
    try:
        while not _LINE_GATE.acquire(timeout=files.POLL):
            _let_signals_through(lambda: None)
        try:
            _line_thread = me
            with ExitStack() as locked:
                while True:
                    try:
                        locked.enter_context(files.lock(lock_path.with_name(LINE_LOCK),
                                                        timeout_s=0))
                        break
                    except files.LockTimeout:
                        _let_signals_through(lambda: _sleep(files.POLL))
                yield
        finally:
            _line_thread = None
            _LINE_GATE.release()
    finally:
        if holds:
            _let_signals_go()


class _Waits:
    """The handler `changing` puts before a signal's own, `handler`: during a change the
    signal is kept (`_held_signals`), else `handler` gets it at once. So one left standing
    by a signal that came as the handlers were put back changes nothing."""

    def __init__(self, handler: Callable):
        self.handler = handler

    def __call__(self, signum: int, frame) -> None:
        if _holding_signals:
            _held_signals.append((self.handler, signum, frame))
        else:
            self.handler(signum, frame)


def _hold_signals() -> bool:
    """In the main thread, keep each of `HELD_SIGNALS` that has a handler in Python from
    it, Python's own for Ctrl-C included; whether this is the main thread. A signal with
    no such handler stays as it is: ignored, or it ends the process and every lock with
    it."""
    global _holding_signals
    if threading.current_thread() is not threading.main_thread():
        return False
    for name in HELD_SIGNALS:
        signum = getattr(signal, name, None)
        handler = None if signum is None else signal.getsignal(signum)
        if callable(handler) and not isinstance(handler, _Waits):
            signal.signal(signum, _Waits(handler))
    _holding_signals = True
    return True


def _let_signals_go() -> None:
    """Put the signals' own handlers back, and give them what was kept, in order. Once one
    raises, the rest is dropped: the thread is on its way out, and a later one would cut
    short what it still removes."""
    global _holding_signals
    _holding_signals = False
    try:
        for name in HELD_SIGNALS:
            signum = getattr(signal, name, None)
            handler = None if signum is None else signal.getsignal(signum)
            if isinstance(handler, _Waits):
                signal.signal(signum, handler.handler)
        while _held_signals:
            handler, signum, frame = _held_signals.pop(0)
            handler(signum, frame)
    finally:
        _held_signals.clear()


def _let_signals_through(wait: Callable[[], object]) -> None:
    """Run `wait` with the main thread's signals let through: what was kept is given to
    its handler first, and a signal that comes during `wait` goes to its own at once.
    Anywhere else `wait` just runs."""
    if threading.current_thread() is not threading.main_thread():
        wait()
        return
    try:
        _let_signals_go()
        wait()
    finally:
        _hold_signals()


def _ticket(path: Path, n: int) -> Ticket:
    """Read one ticket record. An unreadable record reads dead."""
    try:
        fields = json.loads(path.read_text(encoding="utf-8"))
        touched_s = path.stat().st_mtime
    except FileNotFoundError:
        raise
    except (OSError, ValueError):
        fields, touched_s = {}, 0.0
    return Ticket(n, path, fields if isinstance(fields, dict) else {}, touched_s)


def tickets(lock_path: Path) -> list[Ticket]:
    """Every ticket in the line, in order; one that can't be read holds no fields, so
    it reads dead."""
    found = []
    try:
        entries = list(line_dir(lock_path).iterdir())
    except FileNotFoundError:
        return []
    for path in entries:
        if path.suffix != ".json" or not path.stem.isdigit():
            continue
        try:
            found.append(_ticket(path, int(path.stem)))
        except FileNotFoundError:
            continue
    return sorted(found, key=lambda one: one.n)


_AWAY_NAME = re.compile(r"([0-9a-f]{32})\.away")


def away_tickets(lock_path: Path) -> list[Ticket]:
    """Every away ticket. Its `n` is its `line_n`, used only to give readers a stable
    number; away tickets never enter active line order."""
    found = []
    try:
        entries = list(line_dir(lock_path).iterdir())
    except FileNotFoundError:
        return []
    for path in entries:
        if _AWAY_NAME.fullmatch(path.name) is None:
            continue
        try:
            one = _ticket(path, -1)
        except FileNotFoundError:
            continue
        line_n = one.fields.get("line_n")
        n = line_n if isinstance(line_n, int) and not isinstance(line_n, bool) else -1
        found.append(Ticket(n, path, one.fields, one.touched_s))
    return found


def records(lock_path: Path) -> list[Ticket]:
    """Every active and away ticket record."""
    return [*tickets(lock_path), *away_tickets(lock_path)]


def _names_in(fields: Mapping, key: str) -> tuple[str, ...] | None:
    """The names the list `key` of `fields` holds, in order, each once; None when it is
    missing or malformed."""
    found = fields.get(key)
    if (not isinstance(found, list)
            or not all(isinstance(one, str) and one for one in found)):
        return None
    return tuple(dict.fromkeys(found))


def takes_here(ticket: Ticket | Mapping) -> bool:
    """Whether a ticket stands in this machine's line: its `takes` names this machine, or
    it has none that can be read."""
    fields = ticket.fields if isinstance(ticket, Ticket) else ticket
    found = _names_in(fields, TAKES)
    return found is None or TAKES_HERE in found


def lane_names(ticket: Ticket | Mapping) -> tuple[str, ...]:
    """The lanes a ticket or fields mapping takes now, in order: the valid names in its
    `lanes`, less those its `takes` leaves out; empty when `lanes` is missing or
    malformed."""
    fields = ticket.fields if isinstance(ticket, Ticket) else ticket
    takes = _names_in(fields, TAKES)
    return tuple(one for one in _names_in(fields, "lanes") or ()
                 if takes is None or one in takes)


def share_a_place(one: Ticket, other: Ticket) -> bool:
    """Whether two tickets stand in one line: both take this machine, or one lane."""
    return (takes_here(one) and takes_here(other)
            or not set(lane_names(one)).isdisjoint(lane_names(other)))


def tickets_here(lock_path: Path) -> list[Ticket]:
    """The tickets of this machine's line (`takes_here`), in order."""
    return [one for one in tickets(lock_path) if takes_here(one)]


def rewrite_takes(lock_path: Path, own: Path, takes: Iterable[str], *,
                  for_cloud: bool | None = None, tag: str | None = None) -> bool:
    """Under the line's lock, write the places the waiter whose ticket is `own` would
    start at now, the ticket keeping its number and all else it holds, and end its
    ownership of each lane left out. `for_cloud` says whether it waits for a place in its
    project's cloud (`FOR_CLOUD`); None leaves that as it is. Written only when they
    change. Whether the ticket says so now: False when it is gone, is not the waiter's
    own (`own_ticket` with `tag`), or the write was refused."""
    wanted = list(dict.fromkeys(takes))
    with changing(lock_path):
        current = own_ticket(own, tag)
        if current is None or not current.fields:
            return False
        waits = current.fields.get(FOR_CLOUD) is True
        if current.fields.get(TAKES) == wanted and for_cloud in (None, waits):
            return True
        fields = {**dict(current.fields), TAKES: wanted}
        if for_cloud is not None:
            fields[FOR_CLOUD] = for_cloud
        if not _retry_change(lambda: files.atomic_write(own, json.dumps(fields))):
            return False
        identity = _identity(fields)
        if identity is not None:
            owners = lane_owners(lock_path)
            kept = {lane: owner for lane, owner in owners.items()
                    if lane in wanted or _identity(owner) != identity}
            if kept != owners:
                write_lane_owners(lock_path, kept)
        return True


def ahead_for_cloud(lock_path: Path, repo: str, own: Path | None = None, *,
                    standing: Mapping | None = None) -> Ticket | None:
    """The first ticket in the line's order (`order`) of a check of the project `repo` that
    waits for a place in its project's cloud (`FOR_CLOUD`), live and fresh, and stands
    ahead of the ticket `own`; None with none. A check with no ticket stands behind
    every one but those that its `standing` goes before by level, rank and priority."""
    now_s = time.time()
    every = tickets(lock_path)
    mine = next((one for one in every if one.path == own), None)
    if mine is None:
        last = 1 + max((max(order(one)[-2:]) for one in every), default=0)
        mine = Ticket(last, line_dir(lock_path), dict(standing or {}), now_s)
    ahead = [one for one in every
             if one.fields.get(FOR_CLOUD) is True and one.fields.get("repo") == repo
             and order(one) < order(mine) and not one.dead and not one.stale(now_s)]
    return min(ahead, key=order, default=None)


def _next_n(lock_path: Path) -> int:
    """The number a new ticket takes: one above every ticket's number and every record's
    `line_n`. The caller holds the line's lock."""
    line_numbers = [one.fields.get("line_n") for one in records(lock_path)]
    return max([0, *(one.n for one in tickets(lock_path)),
                *(one for one in line_numbers
                  if isinstance(one, int) and not isinstance(one, bool) and one > 0)]) + 1


def take(lock_path: Path, fields: Mapping) -> Path:
    """Take a ticket at the end of the line, holding `fields`, `since` and the wait's tag
    (`TICKET_TAG`: the one in `fields`, else a new one); its file.

    A `line_n` in `fields` is the place in line a run kept from its first ticket: the
    ticket stands there, or behind the last live whole check (step `check`) already
    waiting for this machine at its level, rank and priority when that came later, and
    still ahead of what
    came after. The
    place it kept stays on the ticket as `kept_n`, which `window_order` reads."""
    with changing(lock_path):
        n = _next_n(lock_path)
        path = line_dir(lock_path) / f"{n:0{_DIGITS}d}.json"
        record = {**fields, "since": log.stamp(),
                  TICKET_TAG: fields.get(TICKET_TAG) or new_tag()}
        kept = record.get("line_n")
        if isinstance(kept, int) and not isinstance(kept, bool):
            mine = _stands(record)
            record["kept_n"] = kept
            record["line_n"] = max([kept, *(
                order(one)[-2] for one in tickets_here(lock_path)
                if one.fields.get("step") == "check" and not one.fields.get("first")
                and _stands(one) == mine and not one.dead)])
        if _names_in(record, "lanes"):
            record.update(wait=secrets.token_hex(16), turn=1)
            record.setdefault("line_n", n)
        files.atomic_write(path, json.dumps(record))
    return path


def _live_places(lock_path: Path) -> list[Held]:
    """The places whose holder record names a live holder."""
    found = [Held(k, holder(slot_path(lock_path, k))) for k in places(lock_path, None)]
    return [one for one in found if one.record is not None]


def _part_places(lock_path: Path) -> list[Held]:
    """The places live runs of a pre-check part hold."""
    return [one for one in _live_places(lock_path)
            if one.record.get("step") == PRECHECK_STEP]


def _highest_priority(lock_path: Path) -> int:
    """The highest priority waiting in the line, or kept by a run whose part holds a
    place and whose next ticket takes it."""
    return max([_priority(one) for one in records(lock_path)]
               + [_priority(one.record) for one in _part_places(lock_path)], default=0)


def _takes_another(one: Held) -> bool:
    """Whether the run of the part that holds `one` takes a ticket after it."""
    return one.record.get(LAST_TICKET) is not True


def above_all(lock_path: Path) -> int:
    """The priority that puts a run ahead of every other now, as `prioritize` gives it."""
    with changing(lock_path):
        _remove_dead(lock_path)
        return _highest_priority(lock_path) + 1


def prioritize(lock_path: Path, round_name: str, stage: str, *, by: str) -> Ticket | Held:
    """Raise one live ticket's priority above its peers and record who set it. With no
    ticket, while a pre-check part of `round_name` and `stage` holds a place, write the
    priority into that place's holder record, whose process gives it to the run's next
    ticket: the `Held` place comes back, with its record as written. A part whose run
    takes no ticket after it (`LAST_TICKET`) has nothing to give it to.

    The ticket remains in the line and the log is not rewritten. A waiter already
    running code that does not read `priority` keeps its old order until it ends.
    Raises `ValueError` when neither names `round_name` and `stage`, or only such a part
    does.
    """
    def names(record: Mapping) -> bool:
        return record.get(write.ROUND) == round_name and record.get("stage") == stage

    with changing(lock_path):
        _remove_dead(lock_path)
        raised = {"priority": _highest_priority(lock_path) + 1, "priority_by": by}
        found = next((one for one in records(lock_path) if names(one.fields)), None)
        if found is None:
            mine = [one for one in _part_places(lock_path) if names(one.record)]
            place = next((one for one in mine if _takes_another(one)), None)
            if place is None:
                last = "".join(f": it holds place {one.k}, and its command takes no "
                               "ticket after that" for one in mine[:1])
                raise ValueError(f"no live ticket for {round_name} {stage}{last}")
            place = Held(place.k, {**place.record, **raised})
            files.atomic_write(holder_file(slot_path(lock_path, place.k)),
                               json.dumps(place.record))
            return place
        fields = {**dict(found.fields), **raised}
        files.atomic_write(found.path, json.dumps(fields))
        changed = Ticket(found.n, found.path, fields, found.touched_s)
        owners = lane_owners(lock_path)
        for lane in lane_names(changed):
            owners.pop(lane, None)
        write_lane_owners(lock_path, owners)
        return changed


def _priority(ticket: Ticket | Mapping) -> int:
    """The integer priority in a ticket or a record, defaulting malformed old records to
    zero."""
    fields = ticket.fields if isinstance(ticket, Ticket) else ticket
    try:
        return int(fields.get("priority", 0))
    except (TypeError, ValueError):
        return 0


def ticket_level(level_order: float, rank: int) -> dict:
    """What a build's ticket names of its level: `level_order` and `rank`; nothing at the
    plain level and rank 0, where a ticket stands without them."""
    return {} if level_order == 0 and rank == 0 else {LEVEL_ORDER: level_order, RANK: rank}


def pictures_level(level_order: float, rank: int, gave_way: int = 0) -> dict:
    """What a picture run's ticket and holder record name of its build's level: its own
    `level_order` under `PICTURES`, and `PICTURES_BEHIND` after it as the `level_order`
    the line orders by, so it stands behind every check of that level and ahead of the
    next, by `order` as an older rounds reads it too; its `rank`, and how often it gave
    way so far (`GAVE_WAY`)."""
    return {LEVEL_ORDER: level_order + PICTURES_BEHIND, RANK: rank, PICTURES: level_order,
            GAVE_WAY: gave_way}


def is_pictures(fields: Mapping) -> bool:
    """Whether a ticket's or holder record's fields are a picture run's (`PICTURES`)."""
    found = fields.get(PICTURES)
    return (not isinstance(found, bool) and isinstance(found, (int, float))
            and math.isfinite(found))


def gave_way(fields: Mapping) -> int:
    """How often the picture run of a ticket or holder record gave way: 0 when it says
    nothing that reads as a whole number."""
    found = fields.get(GAVE_WAY)
    return found if isinstance(found, int) and not isinstance(found, bool) and found > 0 else 0


def gives_way_to(lock_path: Path, record: Mapping, *,
                 now_s: float | None = None) -> Ticket | None:
    """The ticket a picture run that holds a place, its holder record `record`, gives way
    to now, or None. It gives way only while it has given way fewer than `GIVE_WAY_MAX`
    times, to the first live, fresh ticket of this machine's line of its build's level or
    a more urgent one (`order`; no lander's, no other picture run's, none that only
    waits for a whole check, `checks`), when that ticket waits for something the run
    may hold (`GIVES_WAY_FOR`). A ticket that says no reason, as one of an older rounds
    may, is given nothing. Reads the line without its lock and changes nothing."""
    if not is_pictures(record) or gave_way(record) >= GIVE_WAY_MAX:
        return None
    own = record[PICTURES]
    now_s = _wall() if now_s is None else now_s
    line = sorted((one for one in tickets_here(lock_path)
                   if not one.dead and not one.stale(now_s) and not one.fields.get("first")
                   and not is_pictures(one.fields)
                   and one.fields.get(WAITING_ON) != "checks"), key=order)
    if not line or _level_order(line[0].fields) > own:
        return None
    return line[0] if line[0].fields.get(WAITING_ON) in GIVES_WAY_FOR else None


def run_left(record: Mapping) -> list[str]:
    """What still runs of the run a holder record names, by process name and pid: its
    first process (`run_pid`, `run_started`) while it lives, and, on Linux and macOS,
    every live process whose environment carries the record's `run_tag`; on Windows the
    first process alone, as `run_alive` reads it."""
    import psutil

    found: dict[int, str] = {}

    def name(process) -> None:
        try:
            if process.status() != psutil.STATUS_ZOMBIE:
                found[process.pid] = f"{process.name()} ({process.pid})"
        except psutil.Error:
            pass

    try:
        first = proc.ProcId(int(record["run_pid"]), float(record["run_started"]))
    except (KeyError, TypeError, ValueError):
        first = None
    if first is not None and proc.alive(first):
        try:
            name(psutil.Process(first.pid))
        except psutil.Error:
            pass
    tag = record.get("run_tag")
    if not _WINDOWS and isinstance(tag, str) and tag:
        for process in psutil.process_iter():
            if _carries(process, proc.process_env(process.pid), tag):
                name(process)
    return [found[pid] for pid in sorted(found)]


def restand(lock_path: Path, own: Path, level_order: float, rank: int, *,
            tag: str | None = None) -> Ticket | None:
    """Under the line's lock, rewrite the waiting ticket `own` at its build's level and
    rank now, read fresh so every other field others wrote on it stays (`priority`,
    `waiting_on`), and end the stored ownership of its lanes, as `prioritize` does: the
    ticket as rewritten. None when it is gone or not the waiter's own (`own_ticket` with
    `tag`), already stands there, or its rewrite was refused."""
    with changing(lock_path):
        found = own_ticket(own, tag)
        if found is None or (_level_order(found.fields), _rank(found.fields)) \
                == (level_order, rank):
            return None
        fields = {**dict(found.fields), LEVEL_ORDER: level_order, RANK: rank}
        if not _retry_change(lambda: files.atomic_write(own, json.dumps(fields))):
            return None
        changed = Ticket(found.n, found.path, fields, found.touched_s)
        if lane_names(changed):
            owners = lane_owners(lock_path)
            for lane in lane_names(changed):
                owners.pop(lane, None)
            write_lane_owners(lock_path, owners)
        return changed


def step_out(lock_path: Path, own: Path, *, tag: str | None = None) -> dict | None:
    """Under the line's lock, take the waiting ticket `own` out of the line, the stored
    ownership that names it ended: the fields it held, which `take_again` takes; None when
    it was gone or not the waiter's own (`own_ticket` with `tag`)."""
    with changing(lock_path):
        found = own_ticket(own, tag)
        if found is None:
            return None
        identity = _identity(found)
        owners = lane_owners(lock_path)
        kept = {lane: owner for lane, owner in owners.items()
                if identity is None or _identity(owner) != identity}
        if kept != owners:
            write_lane_owners(lock_path, kept)
        remove(own)
        return dict(found.fields)


def take_again(lock_path: Path, fields: Mapping, level_order: float, rank: int) -> Path:
    """Take a new ticket for a run that left the line, from the `fields` its ticket held
    (`step_out`), at its build's level and rank now and at the end of them (`take`): it
    keeps a hand-raised `priority` and `priority_by`, its wait's tag (`TICKET_TAG`), and
    the place in line its run's first ticket gave it (`kept_n`, given as `line_n`) only
    where it was given one. What its waiter wrote of its wait, its time, number, wait
    identity and turn are not kept. Its file."""
    left = ("since", "kept_n", "line_n", "wait", "turn", "restoring_turn", "accepted_lane",
            WAITING_ON, WAITING_SINCE, LEVEL_ORDER, RANK)
    again = {key: value for key, value in fields.items() if key not in left}
    kept = fields.get("kept_n")
    if isinstance(kept, int) and not isinstance(kept, bool) and kept >= 1:
        again["line_n"] = kept
    return take(lock_path, {**again, **ticket_level(level_order, rank)})


def _identity(ticket: Ticket | Mapping) -> tuple[str, int] | None:
    """A coordinated ticket's wait identity and turn, or None."""
    fields = ticket.fields if isinstance(ticket, Ticket) else ticket
    wait = fields.get("wait")
    turn = fields.get("turn")
    if (_AWAY_NAME.fullmatch(f"{wait}.away") is None
            or isinstance(turn, bool) or not isinstance(turn, int) or turn < 1):
        return None
    return wait, turn


def lane_owners(lock_path: Path) -> dict[str, dict]:
    """The well-formed stored lane owners. A missing or unreadable file is empty."""
    try:
        found = json.loads(lane_owners_file(lock_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(found, dict):
        return {}
    owners = {}
    for lane, owner in found.items():
        if not isinstance(lane, str) or not lane or not isinstance(owner, dict):
            continue
        identity = _identity(owner)
        if identity is not None:
            owners[lane] = {"wait": identity[0], "turn": identity[1]}
    return owners


def _retry_change(change: Callable[[], None]) -> bool:
    """Run a replace or rename Windows may briefly refuse. Whether it succeeded."""
    deadline = _monotonic() + REMOVE_RETRY_S
    while True:
        try:
            change()
            return True
        except PermissionError:
            if _monotonic() >= deadline:
                return False
            _sleep(files.POLL)
        except OSError:
            return False


def write_lane_owners(lock_path: Path, owners: Mapping) -> bool:
    """Replace the lane-owner record, retrying a refused replacement. The caller
    holds the line lock."""
    path = lane_owners_file(lock_path)
    kept = {str(lane): {"wait": owner["wait"], "turn": owner["turn"]}
            for lane, owner in owners.items() if isinstance(owner, Mapping)
            and _identity(owner) is not None}
    return _retry_change(lambda: files.atomic_write(path, json.dumps(kept)))


def _live_candidates(lock_path: Path, *, now_s: float | None = None) -> list[Ticket]:
    """The active coordinated tickets that are live and fresh, in line order."""
    now_s = time.time() if now_s is None else now_s
    return sorted((one for one in tickets(lock_path)
                   if _identity(one) is not None and lane_names(one)
                   and not one.dead and not one.stale(now_s)), key=order)


def lane_heads(lock_path: Path, *, now_s: float | None = None) -> dict[str, Ticket]:
    """Each automatic lane's head from active candidates and stored ownership. This
    read does not change ownership."""
    candidates = _live_candidates(lock_path, now_s=now_s)
    by_lane: dict[str, list[Ticket]] = {}
    for one in candidates:
        for lane in lane_names(one):
            by_lane.setdefault(lane, []).append(one)
    owners = lane_owners(lock_path)
    found = {}
    for lane, eligible in by_lane.items():
        owner = owners.get(lane)
        kept = next((one for one in eligible if _identity(one) == _identity(owner or {})),
                    None)
        found[lane] = kept or eligible[0]
    return found


def own_lanes(lock_path: Path, own: Path, lanes: Iterable[str] | None = None, *,
              tag: str | None = None) -> tuple[str, ...]:
    """Under the line lock, touch `own`, remove dead records, retire entries whose
    owner is no candidate, store this ticket as owner where it is head, and return the
    lanes it owns. A refused owner-file replacement claims nothing new. A ticket at `own`
    that is not the waiter's own (`own_ticket` with `tag`) owns nothing and is not
    touched."""
    with changing(lock_path):
        _remove_dead(lock_path, own=own, tag=tag)
        current = own_ticket(own, tag)
        if current is None or _identity(current) is None:
            return ()
        owners = lane_owners(lock_path)
        heads = lane_heads(lock_path)
        changed = False
        candidates = _live_candidates(lock_path)
        for lane, owner in tuple(owners.items()):
            if not any(lane in lane_names(one) and _identity(one) == _identity(owner)
                       for one in candidates):
                owners.pop(lane)
                changed = True
        asked = set(lane_names(current) if lanes is None else lanes)
        for lane in lane_names(current):
            if lane not in asked:
                continue
            head = heads.get(lane)
            if head is not None and head.path == own and _identity(owners.get(lane, {})) \
                    != _identity(current):
                owners[lane] = {"wait": _identity(current)[0],
                                "turn": _identity(current)[1]}
                changed = True
        before = lane_owners(lock_path)
        if changed and not write_lane_owners(lock_path, owners):
            owners = before
        identity = _identity(current)
        return tuple(lane for lane in lane_names(current) if lane in asked
                     if _identity(owners.get(lane, {})) == identity)


def release_lanes(lock_path: Path, own: Ticket | Mapping) -> bool:
    """Under the line lock, remove every owner entry naming `own`."""
    identity = _identity(own)
    if identity is None:
        return True
    with changing(lock_path):
        return _release_lanes(lock_path, identity)


def _release_lanes(lock_path: Path, identity: tuple[str, int]) -> bool:
    """`release_lanes` of the wait identity `identity`, the line's lock held by the
    caller."""
    owners = lane_owners(lock_path)
    kept = {lane: owner for lane, owner in owners.items() if _identity(owner) != identity}
    return kept == owners or write_lane_owners(lock_path, kept)


def release_own_lanes(lock_path: Path, own: Path, tag: str | None) -> bool:
    """Under the line lock, remove every owner entry naming the ticket at `own` when it
    is the waiter's own (`own_ticket` with `tag`), read in the same hold; True when there
    is nothing to remove."""
    with changing(lock_path):
        found = own_ticket(own, tag)
        identity = None if found is None else _identity(found)
        return identity is None or _release_lanes(lock_path, identity)


def place_away(lock_path: Path, own: Path, lane: str, tag: str | None = None) -> Path | None:
    """If `own` is the waiter's own ticket (`own_ticket` with `tag`) and still owns
    `lane`, rename it to its wait's away record, add the lane, and end all of its
    ownership. None means the rename or owner write was refused, or it is not the
    waiter's own, or no longer owns the lane."""
    with changing(lock_path):
        ticket = own_ticket(own, tag)
        identity = None if ticket is None else _identity(ticket)
        if identity is None or _identity(lane_owners(lock_path).get(lane, {})) != identity:
            return None
        away = line_dir(lock_path) / f"{identity[0]}.away"
        if away.exists():
            return None
        fields = {**_without_waiting(ticket.fields), "accepted_lane": lane}
        if not _retry_change(lambda: files.atomic_write(ticket.path, json.dumps(fields))):
            return None
        if not _retry_change(lambda: ticket.path.rename(away)):
            return None
        owners = {name: owner for name, owner in lane_owners(lock_path).items()
                  if _identity(owner) != identity}
        write_lane_owners(lock_path, owners)
        return away


def restore(lock_path: Path, away: Path, failed_lane: str) -> Path | None:
    """Restore `away` after a definite no-run answer, with a fresh number and turn,
    excluding `failed_lane`. None means its rewrite or rename was refused."""
    with changing(lock_path):
        try:
            ticket = _ticket(away, -1)
        except FileNotFoundError:
            return None
        identity = _identity(ticket)
        if identity is None:
            return None
        fields = _without_waiting(ticket.fields)
        restoring_turn = fields.get("restoring_turn")
        if (isinstance(restoring_turn, bool) or not isinstance(restoring_turn, int)
                or restoring_turn < identity[1]):
            restoring_turn = identity[1] + 1
        lanes = [one for one in _names_in(fields, "lanes") or () if one != failed_lane]
        tried = fields.get("tried_no_run")
        tried = [str(one) for one in tried] if isinstance(tried, list) else []
        if failed_lane not in tried:
            tried.append(failed_lane)
        fields.update(lanes=lanes, tried_no_run=tried, turn=restoring_turn,
                      restoring_turn=restoring_turn)
        fields.pop("accepted_lane", None)
        takes = _names_in(fields, TAKES)
        if takes is not None:
            fields[TAKES] = [one for one in takes if one != failed_lane]
        if not _retry_change(lambda: files.atomic_write(away, json.dumps(fields))):
            return None
        every = records(lock_path)
        line_numbers = [one.fields.get("line_n") for one in every]
        n = max([0, *(one.n for one in tickets(lock_path)),
                 *(one for one in line_numbers
                   if isinstance(one, int) and not isinstance(one, bool) and one > 0)]) + 1
        active = line_dir(lock_path) / f"{n:0{_DIGITS}d}.json"
        final_fields = dict(fields)
        final_fields.pop("restoring_turn", None)
        if not _retry_change(lambda: away.rename(active)):
            return None
        _retry_change(lambda: files.atomic_write(active, json.dumps(final_fields)))
        return active


def remove(path: Path) -> bool:
    """Remove a ticket or the holder record; whether it is gone. One already gone is no
    matter. A removal refused (Windows refuses one while another process has the file
    open) is tried again for `REMOVE_RETRY_S`, then left where it is: it never raises."""
    deadline = _monotonic() + REMOVE_RETRY_S
    while True:
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return True
        except PermissionError:
            if _monotonic() >= deadline:
                return False
            _sleep(files.POLL)
        except OSError:
            return False


def leave(lock_path: Path, own: Path, tag: str | None = None) -> None:
    """Under the line's lock, remove this run's own ticket `own`: with `tag`, only while
    the ticket there holds it (`own_ticket`), so another run's ticket at that number stays
    as it is."""
    with changing(lock_path):
        if tag is None or own_ticket(own, tag) is not None:
            remove(own)


def ticket_at(path: Path) -> Ticket | None:
    """The active or away ticket at `path`, or None when it is gone."""
    try:
        if path.suffix == ".json" and path.stem.isdigit():
            return _ticket(path, int(path.stem))
        if _AWAY_NAME.fullmatch(path.name):
            one = _ticket(path, -1)
            line_n = one.fields.get("line_n")
            n = line_n if isinstance(line_n, int) and not isinstance(line_n, bool) else -1
            return Ticket(n, path, one.fields, one.touched_s)
    except FileNotFoundError:
        pass
    return None


def _holds_tag(ticket: Ticket, tag: str | None) -> bool:
    """Whether `ticket` holds the wait's tag `tag` (`TICKET_TAG`); any ticket does for
    None."""
    return tag is None or ticket.fields.get(TICKET_TAG) == tag


def own_ticket(own: Path, tag: str | None) -> Ticket | None:
    """The ticket at `own` when it is the wait's own: it holds `tag` (`TICKET_TAG`), or
    `tag` is None and any ticket is there; None when none is, or another run's is. Read
    it in the hold of the line's lock that acts on it."""
    found = ticket_at(own)
    return found if found is not None and _holds_tag(found, tag) else None


def lost_words(old: Path) -> str:
    """What a wait says as it takes a new ticket for its own, `old`, found gone."""
    return (f"this run's ticket {old.name} is gone from the check line, so it takes a new "
            "one where that stood")


def keep_place(lock_path: Path, own: Path, tag: str, last: Ticket | None) -> Ticket | None:
    """Under the line's lock, at a poll of the wait whose ticket is `own` and whose tag is
    `tag`: its own ticket as it stands now (`own_ticket`); or, where that is gone or
    another run's stands there, a new one where the old stood (`_take_back`) from `last`,
    the ticket as the wait read it last, its file not `own`. None when it is gone and the
    wait never read it, or when a file is there that can't be read now (Windows, for a
    moment): that doesn't say it is gone, and the next poll looks again."""
    with changing(lock_path):
        return _keep_place(lock_path, own, tag, last)


def _keep_place(lock_path: Path, own: Path, tag: str, last: Ticket | None) -> Ticket | None:
    """`keep_place`, with the line's lock held by the caller."""
    found = own_ticket(own, tag)
    if found is not None or last is None:
        return found
    there = ticket_at(own)
    if there is not None and not there.fields:
        return None
    return _take_back(lock_path, last, tag)


def _take_back(lock_path: Path, last: Ticket, tag: str) -> Ticket:
    """Write a new ticket for the wait whose ticket `last` is gone, with all it held but
    what its waiter wrote of its wait, its tag `tag`, and its place in line (`order`) as
    `line_n`, so it stands where `last` stood, ahead of what came after but a ticket taken
    at `last`'s number since, which keeps the lower number; a ticket with
    `lanes` and no wait identity gets one, as `take` gives it. Its number is above
    `last`'s too, so its file is never the one the wait lost. Under the line's lock."""
    fields = {**_without_waiting(last.fields), TICKET_TAG: tag, "line_n": order(last)[-2]}
    if _names_in(fields, "lanes") and _identity(fields) is None:
        fields.update(wait=secrets.token_hex(16), turn=1)
    n = max(_next_n(lock_path), last.n + 1)
    path = line_dir(lock_path) / f"{n:0{_DIGITS}d}.json"
    files.atomic_write(path, json.dumps(fields))
    return Ticket(n, path, fields, time.time())


def remove_dead(lock_path: Path, *, own: Path | None = None,
                tag: str | None = None) -> list[Ticket]:
    """Under the line's lock: remove each dead ticket, touch `own` when it is the
    waiter's own (`own_ticket` with `tag`), and give the live, fresh tickets of this
    machine's line (`takes_here`) ahead of it (every one, with `own` None or not the
    waiter's), in order."""
    with changing(lock_path):
        return _remove_dead(lock_path, own=own, tag=tag)


def _remove_dead(lock_path: Path, *, own: Path | None = None, tag: str | None = None,
                 by: Callable[[Ticket], tuple] = order) -> list[Ticket]:
    """`remove_dead`, with the line's lock held by the caller and the line in the order
    `by` gives."""
    if own is not None and own_ticket(own, tag) is not None:
        try:
            os.utime(own)
        except FileNotFoundError:
            pass
    now_s = time.time()
    found = []
    every = tickets(lock_path)
    for one in away_tickets(lock_path):
        if one.dead:
            remove(one.path)

    def is_own(one: Ticket) -> bool:
        return one.path == own and _holds_tag(one, tag)
    mine = next((by(one) for one in every if is_own(one)), None)
    held_back = own is not None and _checks_hold_back(lock_path, every)
    for one in every:
        if is_own(one):
            continue
        if one.dead:
            remove(one.path)
        elif (takes_here(one) and (own is None or mine is None or by(one) < mine)
                and not one.stale(now_s) and not (held_back and is_self_started(one))):
            found.append(one)
    return sorted(found, key=by)


def is_self_started(ticket: Ticket | Mapping) -> bool:
    """Whether a ticket or fields mapping is a whole check's that Moxi started by itself
    (`SELF_STARTED`)."""
    fields = ticket.fields if isinstance(ticket, Ticket) else ticket
    return fields.get(SELF_STARTED) is True and _whole_check(fields)


def whole_checks_held(lock_path: Path) -> list[Held]:
    """The places a whole check holds now (`Held.is_whole_check`), an orphan's run too,
    read without taking any lock."""
    found = []
    for k in places(lock_path, None):
        place = slot_path(lock_path, k)
        one = Held(k, holder(place) or orphan(place))
        if one.is_whole_check:
            found.append(one)
    return found


def _checks_hold_back(lock_path: Path, every: Iterable[Ticket]) -> bool:
    """Whether a whole check holds a place now while a ticket of `every` is one Moxi
    started by itself: that ticket then stands ahead of nobody. The places are read only
    when such a ticket waits."""
    return (any(is_self_started(one) for one in every)
            and bool(whole_checks_held(lock_path)))


def write_holder(lock_path: Path, fields: Mapping) -> None:
    """Record that this process holds the check lock, with `fields` and `since`."""
    files.atomic_write(holder_file(lock_path),
                       json.dumps({**fields, "since": log.stamp()}))


def update_holder(lock_path: Path, **fields) -> None:
    """Add `fields` to this process's holder record, read and written under the line's
    lock, so it never drops a field another thread or process wrote (`prioritize`)."""
    with changing(lock_path):
        found = holder(lock_path)
        if found is not None and found.get("pid") == os.getpid():
            files.atomic_write(holder_file(lock_path), json.dumps({**found, **fields}))


def name_first(lock_path: Path, first: proc.ProcId) -> None:
    """Name the run's first process, `first`, in this process's holder record of the
    place whose lock file is `lock_path` (`run_pid`, `run_started`): a run's `on_start`
    for `moxi.proc.run`."""
    update_holder(lock_path, run_pid=first.pid, run_started=first.started)


def remove_holder(lock_path: Path, *, between_checks_s: int = 0,
                  lander: bool = False) -> dict | None:
    """Remove the holder record, when it is this process's, and give it as it stood,
    read and removed in one hold of the line's lock; None when it is not. When it is a
    whole check's (not a `lander`'s) and another whole check waits, the window after it
    opens in that same hold, for `between_checks_s` seconds, none with 0."""
    with changing(lock_path):
        found = holder(lock_path)
        if found is None or found.get("pid") != os.getpid():
            return None
        remove(holder_file(lock_path))
        if (between_checks_s > 0 and not lander and _whole_check(found)
                and _first_whole_check(lock_path) is not None):
            _write_window(lock_path, {"at_s": _wall()})
        return found


def window_file(lock_path: Path) -> Path:
    """The record of the window after a whole check, beside the check lock: when it
    opened (`at_s`) and, once it ended before its time, when (`ended_at_s`)."""
    return lock_path.with_name(WINDOW_FILE)


@dataclass(frozen=True)
class Window:
    """The open window after a whole check: when it opened (`at_s`, seconds since the
    epoch) and the seconds it has left (`left_s`)."""

    at_s: float
    left_s: float


def window_now(lock_path: Path, between_checks_s: int) -> Window | None:
    """The window after a whole check, while it is open: for `between_checks_s` seconds
    from when it opened, unless it was ended before. None otherwise, with 0 (the record
    is then not read), and where the record is missing, can't be read, has no `at_s` or
    is ahead of the clock."""
    if between_checks_s <= 0:
        return None
    try:
        found = json.loads(window_file(lock_path).read_text(encoding="utf-8"))
        at_s, ended = float(found["at_s"]), "ended_at_s" in found
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return None
    since = _wall() - at_s
    if ended or not 0 <= since < between_checks_s:
        return None
    return Window(at_s, between_checks_s - since)


def _write_window(lock_path: Path, record: Mapping) -> None:
    """Replace the window's record. The caller holds the line's lock."""
    _retry_change(lambda: files.atomic_write(window_file(lock_path), json.dumps(record)))


def _end_window(lock_path: Path, between_checks_s: int) -> None:
    """End the window after a whole check, when it is open. The caller holds the line's
    lock."""
    window = window_now(lock_path, between_checks_s)
    if window is not None:
        _write_window(lock_path, {"at_s": window.at_s, "ended_at_s": _wall()})


def _first_whole_check(lock_path: Path) -> Ticket | None:
    """The first whole check waiting in the line, live and fresh, by `window_order`."""
    now_s = time.time()
    return min((one for one in tickets_here(lock_path)
                if _whole_check(one.fields) and not one.dead and not one.stale(now_s)),
               key=window_order, default=None)


def _raised(lock_path: Path, ticket: Ticket) -> bool:
    """Whether the whole check `ticket` stands, by level, rank and priority, before every
    live ticket and place of the runs the window is for, and before the plain level at
    rank 0 and priority 0, so the window does not hold it."""
    mine = _stands(ticket)
    others = [one.fields for one in tickets(lock_path) if not one.dead]
    others += [one.record for one in _live_places(lock_path)]
    return mine < (0, 0, 0) and all(mine < _stands(one) for one in others
                                    if _fills_window(one))


def line_order(lock_path: Path, between_checks_s: int
               ) -> tuple[Callable[[Ticket], tuple], Window | None]:
    """The order the line stands in now, and the window after a whole check while it is
    open: `window_order` then, with that window; else `order`, with None."""
    window = window_now(lock_path, between_checks_s)
    return (order if window is None else window_order), window


def window_holds(lock_path: Path, ticket: Ticket) -> bool:
    """Whether the open window after a whole check holds `ticket` back: it is a whole
    check's, not raised above the runs the window is for (`_raised`)."""
    return _whole_check(ticket.fields) and not _raised(lock_path, ticket)


def _ahead(lock_path: Path, own: Path, between_checks_s: int, *, tag: str | None = None
           ) -> tuple[list[Ticket], Window | None]:
    """Under the line's lock, at a poll of the waiter whose ticket is `own` and whose tag
    is `tag`: the live, fresh tickets ahead of it (`remove_dead`), in the line's order
    (`line_order`: `window_order` while the window after a whole check is open); and that
    window, when it holds `own` back (`window_holds`)."""
    by, window = line_order(lock_path, between_checks_s)
    ahead = _remove_dead(lock_path, own=own, tag=tag, by=by)
    if window is None:
        return ahead, None
    mine = own_ticket(own, tag)
    return ahead, window if mine is not None and window_holds(lock_path, mine) else None


@functools.cache
def system_measure() -> str:
    """The measure this system reads a run's memory in, by what its first read gives:
    `PSS` where psutil's `memory_full_info` of this process carries a `pss` figure (on
    Linux, from `/proc/<pid>/smaps_rollup`), else `RSS` (macOS and Windows, whose
    figures that count shared pages, the footprint and the USS, give them nothing)."""
    import psutil

    try:
        found = psutil.Process().memory_full_info()
    except (psutil.Error, OSError):
        return RSS
    figure = getattr(found, PSS, None)
    return PSS if isinstance(figure, int) and not isinstance(figure, bool) else RSS


@dataclass(frozen=True)
class Reading:
    """One read of a run's memory: its figure in MiB (`mib`) in its `measure`; `mib`
    None when a process of the run refused the read in that measure, `refused` naming
    it (`<pid> <name>`)."""

    mib: int | None
    measure: str
    refused: str | None = None


def _members(first: proc.ProcId):
    """A run's processes: its first, `first`, and every descendant; None when that
    process is gone or its pid now names another."""
    import psutil

    if not proc.alive(first):
        return None
    try:
        top = psutil.Process(first.pid)
        return [top, *top.children(recursive=True)]
    except psutil.Error:
        return None


def _process_bytes(one, measure: str) -> int | None:
    """One process's memory in `measure`, in bytes; None when it reads as ended right
    after its read (gone, or a zombie), so the figure read is no process's. A
    `psutil.Error` of the read itself passes through. On Windows, where psutil reports
    no zombie and its `status()` reads the whole system's process list, only
    `is_running()` is asked."""
    import psutil

    found = one.memory_full_info().pss if measure == PSS else one.memory_info().rss
    try:
        if one.is_running() and (psutil.WINDOWS or one.status() != psutil.STATUS_ZOMBIE):
            return found
    except psutil.AccessDenied:
        return found
    except psutil.Error:
        pass
    return None


def _refused_name(one) -> str:
    import psutil

    try:
        return f"{one.pid} {one.name()}"
    except psutil.Error:
        return str(one.pid)


def tree_mib(first: proc.ProcId) -> Reading | None:
    """The memory of a run: its first process, `first`, and every descendant, summed
    in the system's measure (`system_measure`: psutil's `pss`, else its `rss`). None when that process
    is gone or its pid now names another, and when no process of the run yields a
    reading (each gone, unreadable, or read as ended), whatever `proc.alive` answered.
    A process that ends while it is read is left out; one that refuses its PSS read
    (`psutil.AccessDenied`) makes the reading give no figure, since its RSS in its place
    would mix two measures and leaving it out would read low."""
    import psutil

    members = _members(first)
    if members is None:
        return None
    measure = system_measure()
    total = read = 0
    for one in members:
        try:
            found = _process_bytes(one, measure)
        except psutil.AccessDenied:
            if measure == PSS:
                return Reading(None, measure, _refused_name(one))
            continue
        except psutil.Error:
            continue
        if found is not None:
            total += found
            read += 1
    return Reading(total // (1024 * 1024), measure) if read else None


def _resolved(path: str) -> str:
    """A path as its parts are compared: resolved, and in the system's case."""
    return os.path.normcase(os.path.realpath(path))


def _holds(dir_path: str, path: str) -> bool:
    return path == dir_path or path.startswith(dir_path.rstrip(os.sep) + os.sep)


def tree_parts(first: proc.ProcId, names: Iterable[str], template: str,
               *, root: str | None = None) -> tuple[Reading, dict[int, str]] | None:
    """A run's memory as `tree_mib` reads it, and the part each of its processes
    belongs to, by pid: the package of `names` whose folder (the run's root, `root` when
    given, else its first process's working directory, then `template` with `{name}`
    filled) holds its working directory, the deepest where two do; else its parent's
    part; else the run's own, `""`. A process whose working directory can't be read is
    placed by its parent. None when the first process is gone or its pid now names
    another, and when no process of the run yields a reading, as for `tree_mib`; a
    process that yields none has no part."""
    import psutil

    members = _members(first)
    if members is None:
        return None
    top = members[0]
    measure = system_measure()
    refused = None

    def cwd(one) -> str | None:
        try:
            return _resolved(one.cwd())
        except (psutil.Error, OSError, ValueError):
            return None

    root = cwd(top) if root is None else _resolved(root)
    dirs = sorted(((_resolved(os.path.join(root, template.replace("{name}", name))), name)
                   for name in names), key=lambda one: len(one[0]), reverse=True
                  ) if root is not None else []
    parents: dict[int, int | None] = {}
    own: dict[int, str | None] = {}
    total = read = 0
    for one in members:
        try:
            found = _process_bytes(one, measure)
        except psutil.AccessDenied:
            if measure != PSS:
                continue
            refused = refused or _refused_name(one)
        except psutil.Error:
            continue
        else:
            if found is None:
                continue
            total += found
            read += 1
        try:
            parents[one.pid] = one.ppid()
        except psutil.Error:
            continue
        where = cwd(one)
        own[one.pid] = (None if where is None else
                        next((name for dir_path, name in dirs if _holds(dir_path, where)),
                             None))
    parts: dict[int, str] = {}

    def part(pid: int) -> str:
        seen = []
        while pid in own and pid not in parts and own[pid] is None and pid not in seen:
            seen.append(pid)
            pid = parents.get(pid)
        found = parts.get(pid, own.get(pid)) or ""
        for one in seen:
            parts[one] = found
        if pid in own:
            parts[pid] = found
        return found

    for pid in own:
        part(pid)
    if refused is not None:
        return Reading(None, measure, refused), parts
    if not read:
        return None
    return Reading(total // (1024 * 1024), measure), parts


@dataclass(frozen=True)
class Limits:
    """The check lock's figures as one read of the settings gives them: how many runs
    may hold it `at_once`, the free memory a run beside others needs (`need_mib`, 0 for
    the sum of every run's memory_mib), and whether admission keeps room for the running
    checks to grow (`reserve_growth`); whether a run's need is its pick's estimate
    (`by_package`) plus the memory available memory counts that a check can't be given
    (`reserve_mib`) and the room kept for the rest of the machine to grow (`growth_mib`);
    how many of the newest peaks are kept and read (`peak_runs`) and how many are
    needed before they are read (`peak_min_runs`); whether the number of places follows
    memory rather than `at_once` (`by_memory`, with `need_mib` above 0); how many test
    workers the runs holding places may use together (`workers_max`, 0 for no budget);
    the free disk a run beside others needs where it runs (`disk_need_mib`, 0 for no
    such limit); and the memory pressure above which no run starts beside others while
    places follow memory (`pressure_max`, the core's `memory_gate.psi_some_avg60_max` as
    the caller read it, not a rounds setting; 0 reads no pressure); and what is read
    before every start but a lander's: the seconds between starts by the load, while the
    run started last holds its place (`start_spacing_s`, pairs of a load and its seconds,
    the lowest load first; none reads no load), how long a ticket may wait before the load alone holds nothing
    (`load_wait_max_s`, 0 for never), the free memory there must be
    (`start_free_mib`, 0 for no floor) and the most seconds the spacing holds a held
    command (`hold_spacing_max_s`, 0 for all of it); and the seconds after a whole check
    ends in which runs that are not whole checks may start ahead of a waiting one
    (`between_checks_s`, 0 for none); and, read only while more than one run may hold the
    lock, whether a whole check may start ahead of tickets that wait only on their own
    figures or their turn (`_passable`; `passing`, the key `check_lock.pass`) and the
    seconds a ticket may wait before nothing passes it (`pass_max_s`, 0 for no bound).
    `problem` is set while the settings can't be read: the figures are then the last
    good ones.
    `pressure_problem` is why the core's config can't be read while no figure read from
    it before stands: while places follow memory no run then starts beside others."""

    at_once: int
    need_mib: int
    reserve_growth: bool = False
    by_package: bool = False
    reserve_mib: int = 0
    growth_mib: int = 0
    peak_runs: int = 20
    peak_min_runs: int = 5
    by_memory: bool = False
    workers_max: int = 0
    disk_need_mib: int = 0
    start_spacing_s: tuple[tuple[float, float], ...] = ()
    load_wait_max_s: int = 0
    start_free_mib: int = 0
    hold_spacing_max_s: int = 0
    between_checks_s: int = 0
    passing: bool = True
    pass_max_s: int = 0
    pressure_max: float = 0.0
    problem: str | None = None
    pressure_problem: str | None = None

    @property
    def follows_memory(self) -> bool:
        """Whether no number of places is fixed: `by_memory`, with `need_mib` above 0."""
        return self.by_memory and self.need_mib > 0

    @property
    def fixed_places(self) -> int | None:
        """How many places there are: `at_once`; None when they follow memory."""
        return None if self.follows_memory else self.at_once

    @property
    def passes(self) -> bool:
        """Whether a whole check may pass the tickets ahead of it (`_passable`):
        `passing`, read only while more than one run may hold the lock (`at_once` above
        1, or places following memory)."""
        return self.passing and (self.follows_memory or self.at_once > 1)


def _measured(name: str, measure: str) -> str:
    """A peaks file's name for `measure`: `name` itself for `RSS`, else with
    the measure before its suffix (`check.peaks.pss.json`)."""
    if measure not in (PSS, RSS):
        raise ValueError(f"no such measure: {measure!r}")
    return name if measure == RSS else name.removesuffix(".json") + f".{measure}.json"


def peaks_file(lock_path: Path, measure: str) -> Path:
    """The record of the peaks runs reached in `measure`, beside the check lock
    `lock_path`: `PEAKS_FILE` for `RSS`, `check.peaks.pss.json` for `PSS`."""
    return lock_path.with_name(_measured(PEAKS_FILE, measure))


def _peaks(lock_path: Path, measure: str) -> dict:
    """The peaks file of `measure` as it reads: `{repo: {step: [peak_mib,
    ...]}}`, oldest first. One that can't be read or isn't that shape reads empty."""
    try:
        found = json.loads(peaks_file(lock_path, measure).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(found, dict) or not all(
            isinstance(steps, dict) and all(
                isinstance(runs, list) and all(
                    isinstance(one, int) and not isinstance(one, bool) for one in runs)
                for runs in steps.values())
            for steps in found.values()):
        return {}
    return found


def remember_peak(lock_path: Path, repo: str | None, step: str | None,
                  peak_mib: int, *, measure: str, peak_runs: int = Limits.peak_runs) -> None:
    """Under the line's lock, add `peak_mib`, read in `measure`, to the peaks
    of `repo` and `step` (each `""` when None) in that measure's peaks file beside the
    check lock `lock_path`, keeping the newest `peak_runs`. A file that can't be read or
    isn't that shape starts afresh; a write that fails is let go."""
    try:
        with changing(lock_path):
            found = _peaks(lock_path, measure)
            runs = found.setdefault(repo or "", {}).setdefault(step or "", [])
            runs.append(int(peak_mib))
            del runs[:-peak_runs]
            _retry_change(lambda: files.atomic_write(peaks_file(lock_path, measure),
                                                     json.dumps(found)))
    except OSError:
        pass


def _highest(runs: list, *, peak_runs: int, peak_min_runs: int) -> int | None:
    """The highest of the newest `peak_runs` of `runs`; None with fewer than
    `peak_min_runs`."""
    runs = runs[-peak_runs:]
    return max(runs) if len(runs) >= peak_min_runs else None


def expected_mib(lock_path: Path, repo: str | None, step: str | None, *, measure: str,
                 peak_runs: int = Limits.peak_runs,
                 peak_min_runs: int = Limits.peak_min_runs) -> int | None:
    """What a run of `repo` and `step` is expected to reach in `measure`: the
    highest of their newest `peak_runs` peaks in that measure's file; None with fewer
    than `peak_min_runs`."""
    return _highest(_peaks(lock_path, measure).get(repo or "", {}).get(step or "", []),
                    peak_runs=peak_runs, peak_min_runs=peak_min_runs)


def package_peaks_file(lock_path: Path, measure: str) -> Path:
    """The record of the peaks each part of a run reached in `measure`, beside
    the check lock `lock_path`: `PACKAGE_PEAKS_FILE` for `RSS`,
    `check.package-peaks.pss.json` for `PSS`."""
    return lock_path.with_name(_measured(PACKAGE_PEAKS_FILE, measure))


def _peak_list(runs) -> bool:
    return isinstance(runs, list) and all(
        isinstance(one, int) and not isinstance(one, bool) for one in runs)


def _package_peaks(lock_path: Path, measure: str) -> dict:
    """The package peaks file of `measure` as it reads: `{repo: {step: {part:
    [peak_mib, ...]}}}`, oldest first, the run's own part `""`. One that can't be read or
    isn't that shape reads empty."""
    try:
        found = json.loads(package_peaks_file(lock_path, measure).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(found, dict) or not all(
            isinstance(steps, dict) and all(
                isinstance(parts, dict) and all(_peak_list(runs) for runs in parts.values())
                for parts in steps.values())
            for steps in found.values()):
        return {}
    return found


def remember_parts(lock_path: Path, repo: str | None, step: str | None,
                   peaks: Mapping[str, int], *, measure: str,
                   peak_runs: int = Limits.peak_runs) -> None:
    """Under the line's lock, add each part's peak in `peaks` (a picked package's name,
    or `""` for the run's own part), read in `measure`, to that part's peaks
    under `repo` and `step` (each `""` when None) in that measure's package peaks file
    beside the check lock `lock_path`, keeping the newest `peak_runs`. A file that can't
    be read or isn't that shape starts afresh; a write that fails is let go."""
    if not peaks:
        return
    try:
        with changing(lock_path):
            found = _package_peaks(lock_path, measure)
            parts = found.setdefault(repo or "", {}).setdefault(step or "", {})
            for part, peak_mib in peaks.items():
                runs = parts.setdefault(part, [])
                runs.append(int(peak_mib))
                del runs[:-peak_runs]
            _retry_change(lambda: files.atomic_write(package_peaks_file(lock_path, measure),
                                                     json.dumps(found)))
    except OSError:
        pass


def peaks_key(record: Mapping) -> str | None:
    """What a run's peaks are kept under beside its repo: `precheck:<part>` for one part
    of a pre-check, `hold:<name>` for a held command, else its record's `step`."""
    step = record.get("step")
    named = {PRECHECK_STEP: "part", HOLD_STEP: "name"}.get(step)
    name = None if named is None else record.get(named)
    return f"{step}:{name}" if isinstance(name, str) and name else step


def picked(record: Mapping | None) -> tuple[list[str], str] | None:
    """The packages a ticket or holder record names as its run's pick, and the folder
    template that places each in the run's root (`pick_folder`, `{name}` when absent);
    None when it names no pick, or one that isn't a list of names."""
    found = None if record is None else record.get("pick")
    if not isinstance(found, list) or not all(isinstance(one, str) for one in found):
        return None
    template = record.get("pick_folder")
    return list(found), template if isinstance(template, str) else "{name}"


def estimate_mib(lock_path: Path, record: Mapping, *, measure: str,
                 peak_runs: int = Limits.peak_runs,
                 peak_min_runs: int = Limits.peak_min_runs) -> int | None:
    """What the run a ticket or holder `record` names is expected to reach in the
    measure `measure`, from that measure's files alone: the highest figure among its pick's
    packages and its own part (`""`), each the highest of its newest `peak_runs` peaks
    once it has `peak_min_runs`; a part with fewer reads as its repo's `expected_mib`.
    None when a part reads none. A run with no pick is expected to reach its repo's
    figure."""
    repo, step = record.get("repo"), peaks_key(record)
    figures = {"peak_runs": peak_runs, "peak_min_runs": peak_min_runs}
    whole = expected_mib(lock_path, repo, step, measure=measure, **figures)
    pick = picked(record)
    if pick is None:
        return whole
    parts = _package_peaks(lock_path, measure).get(repo or "", {}).get(step or "", {})
    found = []
    for part in ("", *pick[0]):
        one = _highest(parts.get(part, []), **figures)
        one = whole if one is None else one
        if one is None:
            return None
        found.append(one)
    return max(found)


class Sampled:
    """What `sampling` read of a run, in its `measure` (`system_measure`): the highest
    of its samples (`peak_mib`), None while none was read, each part's peak (`parts`), by
    part, when the run names a pick, and why its peak is not recorded (`unrecorded`),
    None while it is."""

    def __init__(self, measure: str):
        self.measure = measure
        self.peak_mib: int | None = None
        self.parts: dict[str, int] = {}
        self.unrecorded: str | None = None


def _say_of_run(line: str) -> None:
    """Say `line` of the run being sampled on this process's error stream, its log."""
    print(line, file=sys.stderr, flush=True)


@contextmanager
def sampling(lock_path: Path, *, peak_runs: int = Limits.peak_runs) -> Iterator[Sampled]:
    """Sample the run of the place whose lock file is `lock_path`, which this process
    holds, for the block: every `SAMPLE_S` after the last read ended, once its holder
    record names the run's first process, a thread reads the run's memory in the
    system's measure (`tree_mib`) and writes it into the record (`use_mib`) with the
    highest read so far (`peak_mib`). When the record names a pick, each sample also
    places each process in its part (`tree_parts`) and credits the sample's figure to
    each package present, or to the run's own part, `""`, when none is. After the block,
    however it ends, the peak is added to the measure's peaks file under the record's
    repo and step (`peaks_key`, `remember_peak`), and each part's to its package peaks
    file (`remember_parts`), each keeping the newest `peak_runs`. The block may set the
    yielded `unrecorded` to say why its run's peak is not one to keep.

    A sample that gives no figure, since a process refused the read (`Reading.refused`),
    writes `use_mib` as null, and the run's peak is then recorded in no file, since it
    may have fallen in that sample; this process's error stream, the run's log, says so
    once. A sampler that fails says so there once, stops, and records no peak either.
    Samples never count as line progress: the stall clock does not read them."""
    record = read_holder(lock_path) or {}
    repo, step = record.get("repo"), peaks_key(record)
    pick = picked(record)
    root = record.get("cwd")
    root = root if isinstance(root, str) else None
    found = Sampled(system_measure())
    stop = threading.Event()

    def read(first: proc.ProcId) -> Reading | None:
        if pick is None:
            return tree_mib(first)
        got = tree_parts(first, *pick, root=root)
        if got is None:
            return None
        use, parts = got
        if use.mib is not None:
            for part in set(parts.values()) - {""} or {""}:
                found.parts[part] = max(use.mib, found.parts.get(part, 0))
        return use

    def write(use: int | None) -> tuple | None:
        try:
            update_holder(lock_path, use_mib=use, peak_mib=found.peak_mib)
            return use, found.peak_mib
        except OSError:
            return None

    def sample() -> None:
        written = None
        while not stop.wait(SAMPLE_S):
            now = read_holder(lock_path)
            if now is None or now.get("pid") != os.getpid():
                continue
            try:
                first = proc.ProcId(int(now["run_pid"]), float(now["run_started"]))
            except (KeyError, TypeError, ValueError):
                continue
            use = read(first)
            if use is None:
                continue
            if use.mib is None:
                if found.unrecorded is None:
                    found.unrecorded = (f"the run's memory could not be read page by page "
                                        f"({use.refused} refused); its peak is not "
                                        "recorded")
                    _say_of_run(found.unrecorded)
            else:
                found.peak_mib = max(use.mib, found.peak_mib or 0)
            if (use.mib, found.peak_mib) != written:
                written = write(use.mib) or written

    def run() -> None:
        try:
            sample()
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- a sampler never ends silently
            if found.unrecorded is None:
                found.unrecorded = (f"the run's memory sampler stopped ({exc!r}); its "
                                    "peak is not recorded")
                _say_of_run(found.unrecorded)
            else:
                _say_of_run(f"the run's memory sampler stopped ({exc!r})")

    thread = threading.Thread(target=run, name="check-lock-sampler", daemon=True)
    thread.start()
    try:
        yield found
    finally:
        stop.set()
        thread.join()
        if found.unrecorded is None:
            if found.peak_mib is not None:
                remember_peak(lock_path, repo, step, found.peak_mib,
                              measure=found.measure, peak_runs=peak_runs)
            remember_parts(lock_path, repo, step, found.parts, measure=found.measure,
                           peak_runs=peak_runs)


def holder(lock_path: Path) -> dict | None:
    """The holder record, while a live process has its pid and start time; else None."""
    found = _holder_record(lock_path)
    return found if found is not None and _alive(found) else None


def lock_pid(lock_path: Path) -> int | None:
    """The pid the check lock's file holds, written by the process that holds it or
    last died holding it; None when it holds none."""
    try:
        with open(lock_path, "rb") as fh:
            first = fh.readline(32).strip()
    except OSError:
        return None
    return int(first) if first.isdigit() else None


def read_holder(lock_path: Path) -> dict | None:
    """The holder record of the place whose lock file is `lock_path` as the file holds
    it, whether or not its process lives; None when there is none or it can't be read."""
    return _holder_record(lock_path)


def _holder_record(lock_path: Path) -> dict | None:
    """The holder record beside `lock_path` as its file holds it; None when the file is
    not there, can't be parsed or holds no mapping, or can't be opened. On Windows an
    open refused with `PermissionError`, as one is while `files.atomic_write` renames a
    new record over the file, is made again every `HOLDER_READ_STEP_S` for
    `HOLDER_READ_RETRY_S` in all before it gives None; elsewhere one read."""
    path = holder_file(lock_path)
    deadline = _monotonic() + HOLDER_READ_RETRY_S
    while True:
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
            break
        except PermissionError:
            if not _WINDOWS or _monotonic() >= deadline:
                return None
            _sleep(HOLDER_READ_STEP_S)
        except (OSError, ValueError):
            return None
    return found if isinstance(found, dict) else None


def run_alive(record: Mapping) -> bool:
    """Whether the run a holder record names still runs, read from the record alone:
    its first process (`run_pid`, `run_started`) is alive, and is not shown carrying
    another `MOXI_RUN_TAG`; or, on Linux and macOS, a process whose environment carries
    the record's `run_tag` runs (`_tagged`). The first process's environment that can't
    be read, or reads empty, as it can in the instant of its exec, says nothing of its
    tag: its pid and start time decide alone. A record that names no run reads as not
    alive."""
    tag = record.get("run_tag")
    tag = tag if isinstance(tag, str) and tag else None
    try:
        first = proc.ProcId(int(record["run_pid"]), float(record["run_started"]))
    except (KeyError, TypeError, ValueError):
        first = None
    if first is not None and proc.alive(first):
        if _WINDOWS:
            return True
        env = proc.process_env(first.pid)
        if not env or env.get(proc.RUN_TAG_ENV) == tag:
            return True
    if _WINDOWS or tag is None:
        return False
    return _tagged(tag)


#: How long `_tagged` waits before it reads once more the processes whose environment
#: read empty, in seconds: long enough for an exec under way to set its environment up.
_EXEC_READ_S = 0.05


def _tagged(tag: str) -> bool:
    """Whether any live process's environment carries `tag` as its `MOXI_RUN_TAG`. An
    environment that can't be read, or reads empty, carries no tag. A process caught in
    the instant of its exec reads empty, so when no process carries the tag, those that
    read empty are read once more after `_EXEC_READ_S`; one that still reads empty (a
    kernel thread reads so always) carries none."""
    import psutil

    empty = []
    for process in psutil.process_iter():
        env = proc.process_env(process.pid)
        if env == {}:
            empty.append(process)
        if _carries(process, env, tag):
            return True
    if not empty:
        return False
    _sleep(_EXEC_READ_S)
    return any(_carries(process, proc.process_env(process.pid), tag) for process in empty)


def _carries(process, env: Mapping | None, tag: str) -> bool:
    """Whether `process`, whose environment read `env`, carries `tag` and is no
    zombie."""
    import psutil

    if not env or env.get(proc.RUN_TAG_ENV) != tag:
        return False
    try:
        return process.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def orphan(lock_path: Path) -> dict | None:
    """The holder record of the place whose lock file is `lock_path` when the rounds
    process that wrote it is gone and its run still runs (`run_alive`); else None."""
    found = read_holder(lock_path)
    if found is None or _alive(found) or not run_alive(found):
        return None
    return found


def inside(lock_path: Path, *, env: Mapping[str, str] | None = None) -> bool:
    """Whether the caller runs in a place of the line already: its environment (`env`,
    else this process's) carries the tag of a run whose holder record still stands. What
    it starts is then counted by that place, and must not wait for a second."""
    tag = (os.environ if env is None else env).get(proc.RUN_TAG_ENV)
    if not tag:
        return False
    found = (read_holder(slot_path(lock_path, k)) for k in places(lock_path, None))
    return any(one is not None and one.get("run_tag") == tag
               and (_alive(one) or run_alive(one)) for one in found)


def new_tag() -> str:
    """A run's tag: 32 random hex digits, made for that run alone."""
    return secrets.token_hex(16)


def available_mib() -> int:
    """The memory the system can give without swapping, in MiB: psutil's
    `virtual_memory().available`."""
    import psutil

    return int(psutil.virtual_memory().available // (1024 * 1024))


def cpu_count() -> int:
    """How many logical CPUs the machine has: psutil's `cpu_count()`; 1 where it reads
    none."""
    import psutil

    return psutil.cpu_count() or 1


def load_now() -> float:
    """The machine's 1-minute load average: psutil's `getloadavg`, on every system (on
    Windows 0 until its own sampler has run); 0 where it can't be read."""
    import psutil

    try:
        return float(psutil.getloadavg()[0])
    except OSError:
        return 0.0


def last_start_file(lock_path: Path) -> Path:
    """The record of the run the line started last, beside the check lock: when
    (`at_s`), its place (`k`) and its `run_tag`."""
    return lock_path.with_name(LAST_START_FILE)


def since_last_start(lock_path: Path, held: Iterable[Held], *,
                     now_s: float | None = None) -> float | None:
    """The seconds since the line last started a run, while that run still holds its place
    among those `held`: the place its record names is held under its `run_tag`, an
    orphan's too. None once it has let the place go, and where the record is missing,
    can't be read, names no place or no tag, or is ahead of the clock."""
    try:
        found = json.loads(last_start_file(lock_path).read_text(encoding="utf-8"))
        at_s, k, tag = float(found["at_s"]), found["k"], found["run_tag"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not tag or not any(one.k == k and one.record is not None
                          and one.record.get("run_tag") == tag for one in held):
        return None
    since = (time.time() if now_s is None else now_s) - at_s
    return since if since >= 0 else None


def disk_free_mib(path: Path) -> int:
    """The free space, in MiB, of the filesystem that holds `path`: psutil's
    `disk_usage(...).free`, read at `path` or, where it is not there yet, at its nearest
    folder that is."""
    import psutil

    path = Path(path).absolute()
    for one in (path, *path.parents):
        try:
            return int(psutil.disk_usage(str(one)).free // (1024 * 1024))
        except OSError:
            continue
    raise OSError(f"no folder of {path} can be read for its free disk")


def pressure_now() -> float | None:
    """Memory pressure now as the core memory gate reads it (`moxi.memgate.pressure`:
    some avg60, a percent); None where the gate reads none, off Linux or on a kernel with
    no pressure file. OSError or ValueError when the file is there and can't be read."""
    if not sys.platform.startswith("linux"):
        return None
    from moxi import memgate

    try:
        # The gate's reader reads only the pressure file its Machine names, by default
        # the kernel's; it reads none of the rest of the machine.
        return memgate.pressure(memgate.Machine(system=None))
    except FileNotFoundError:
        return None


@dataclass(frozen=True)
class Held:
    """A held place of the check lock: its number `k`, its holder `record` (None when
    the lock is held with none, or by a process that is gone), and whether it is an
    `orphan`'s, a run whose rounds process is gone."""

    k: int
    record: Mapping | None
    orphan: bool = False

    def _whole(self, key: str) -> int | None:
        found = None if self.record is None else self.record.get(key)
        return found if isinstance(found, int) and not isinstance(found, bool) else None

    @property
    def memory_mib(self) -> int | None:
        return self._whole("memory_mib")

    @property
    def measure(self) -> str:
        """The measure its record's figures are in: its `measure`, `RSS` when it names
        none (a record older code wrote)."""
        found = None if self.record is None else self.record.get("measure")
        return found if isinstance(found, str) else RSS

    def _measured(self, key: str) -> int | None:
        return self._whole(key) if self.measure == system_measure() else None

    @property
    def expect_mib(self) -> int | None:
        """What its run is expected to reach, as its record says; None when unknown, or
        when its record is in another measure than this system's."""
        return self._measured("expect_mib")

    @property
    def use_mib(self) -> int | None:
        """What its run used at its last sample, as its record says; None when unread,
        or when its record is in another measure than this system's."""
        return self._measured("use_mib")

    @property
    def workers(self) -> int | None:
        """The test workers its run declares, as its record says; None when it declares
        none."""
        return self._whole("workers")

    @property
    def alone(self) -> bool:
        """Whether its run must run alone, as its record says."""
        return self.record is not None and self.record.get("alone") is True

    @property
    def is_whole_check(self) -> bool:
        """Whether its run is a whole check, as its record says: of the step `check`, and
        no lander's."""
        return (self.record is not None and self.record.get("step") == CHECK_STEP
                and not self.record.get("first"))

    @property
    def unseen_by_lander(self) -> bool:
        """Whether a lander leaves the place out of its reading: a pre-check part's or a
        held command's, an orphan of either too."""
        return self.record is not None and _fills_window(self.record)

    @property
    def name(self) -> str:
        """Who holds it, in words."""
        if self.record is None:
            return f"check lock {self.k}'s holder"
        return run_name(self.record)


def run_name(record: Mapping) -> str:
    """The run a ticket or holder record names, in words: its round and stage, or
    `hold NAME` for a command held a place by hand, whose record has neither."""
    if record.get("step") == HOLD_STEP:
        return f"hold {record.get('name')}"
    return f"{record.get(write.ROUND)} {record.get('stage')}"


@dataclass(frozen=True)
class Need:
    """A run's own need: its figure (`estimate_mib`), the memory available memory counts
    that a check can't be given (`reserve_mib`) and the room kept for the rest of the
    machine to grow (`growth_mib`); whether the figure is its declared `memory_mib`
    (`by_declared`), no estimate, or else its pick's estimate (`by_pick`) or its repo's."""

    estimate_mib: int
    reserve_mib: int
    growth_mib: int
    by_pick: bool = True
    by_declared: bool = False

    @property
    def mib(self) -> int:
        """The whole need: the figure and both headroom figures."""
        return self.estimate_mib + self.reserve_mib + self.growth_mib


class StandIn(int):
    """A run's memory figure that is the machine's `check_lock.need_mib` put on its
    ticket in place of a declaration (a pre-check part's or a held command's whose table
    declares no `memory_mib`): `_declared` marks it on the ticket and holder record
    (`STAND_IN`), and `own_need` reads no declared figure there."""


#: The field, true, of a ticket and holder record whose `memory_mib` is a `StandIn`.
STAND_IN = "memory_stand_in"


def _declared_figure(record: Mapping) -> int | None:
    """The `memory_mib` a ticket or holder record declares; None when it declares none,
    or when its figure is a stand-in (`STAND_IN`)."""
    found = record.get("memory_mib")
    if record.get(STAND_IN) is True or isinstance(found, bool) or not isinstance(found, int):
        return None
    return found


def own_need(lock_path: Path, record: Mapping, limits: Limits) -> Need | None:
    """The need of the run a ticket or holder `record` names, by the figures `limits`:
    with `by_package` and `need_mib` above 0, its estimate (`estimate_mib`) plus
    `reserve_mib` and `growth_mib`; with no estimate, its declared `memory_mib` plus
    both (`Need.by_declared`). None otherwise: with `by_package` off or `need_mib` 0,
    and for a run that declares no `memory_mib` (a stand-in, `STAND_IN`, is none), which
    needs `need_mib`."""
    if not limits.by_package or limits.need_mib <= 0:
        return None
    estimate = estimate_mib(lock_path, record, measure=system_measure(),
                            peak_runs=limits.peak_runs, peak_min_runs=limits.peak_min_runs)
    if estimate is not None:
        return Need(estimate, limits.reserve_mib, limits.growth_mib,
                    by_pick=picked(record) is not None)
    declared = _declared_figure(record)
    if declared is None:
        return None
    return Need(declared, limits.reserve_mib, limits.growth_mib, by_pick=False,
                by_declared=True)


@dataclass(frozen=True)
class Decision:
    """What a run in line does at one poll, the first or a whole check passing those
    ahead (or what one of those would do, decided for it): take place `k`, or wait (`k`
    None), and
    why (`reason`: `alone` when it takes the first place with none held, or, waiting,
    when it or a held place's run must run alone; `checks` when a whole check Moxi
    started by itself waits for another whole check that holds a place; `beside`, `held` when every place it
    may take is held, `memory`, `workers` when the test-worker budget is spent,
    `pressure` while the memory pressure reading is above its figure, or it or the figure
    can't be read, `disk` when the free disk where it runs is short, `floor` when the
    free memory is under what any start needs, `load` while the machine's load is at or
    above every figure, `spacing` too soon after the line's last start, `unknown` when a
    holder declares no memory_mib, `own` when the run declares none); the places `held`;
    the memory reading and need, when read; the room kept for the running checks to grow
    (`reserved_mib`), when reserving; the run's own need (`own_need`), when
    it has one; when a test-worker budget is read, the run's own workers as counted
    (`workers`), those of the held places together (`workers_held`) and the budget
    (`workers_max`); when a pressure limit is read, its figure (`pressure_max`), the
    reading (`pressure`, None where the gate reads none) or why it failed
    (`pressure_problem`; with no `pressure_max`, why the figure can't be read); and when
    the free disk is read, that reading (`disk_mib`) and its figure (`disk_need_mib`);
    the free memory any start needs (`start_free_mib`), when read; when the load is
    read, that reading (`load`), the highest load a start is given at (`load_max`), the
    seconds kept between starts at it (`spacing_s`) and those since the last one
    (`since_start_s`, None when its run holds no place now); and for a lander that waits, the lowest
    place it could take (`free_k`), since some it doesn't read are held."""

    k: int | None
    reason: str
    held: tuple[Held, ...] = ()
    available_mib: int | None = None
    need_mib: int | None = None
    reserved_mib: int | None = None
    own_need: Need | None = None
    workers: int | None = None
    workers_held: int | None = None
    workers_max: int | None = None
    pressure: float | None = None
    pressure_max: float | None = None
    pressure_problem: str | None = None
    disk_mib: int | None = None
    disk_need_mib: int | None = None
    start_free_mib: int | None = None
    load: float | None = None
    load_max: float | None = None
    spacing_s: float | None = None
    since_start_s: float | None = None
    free_k: int | None = None


@dataclass(frozen=True)
class Gate:
    """What a start is held to whether or not another run holds a place: the free memory
    there must be (`free_mib`, 0 for no floor), and the seconds between starts by the
    load (`spacing_s`, as `Limits.start_spacing_s`), counted from the last one
    (`since_start_s`, None when its run holds no place now). With `any_load` a load at or above the
    highest figure holds nothing: that figure's seconds are then the spacing. No spacing
    is more than `spacing_max_s`, when that is above 0."""

    free_mib: int = 0
    spacing_s: tuple[tuple[float, float], ...] = ()
    since_start_s: float | None = None
    any_load: bool = False
    spacing_max_s: float = 0

    def why_not(self, load: Callable[[], float], free_mib: int | None
                ) -> tuple[str | None, dict]:
        """What holds a start now (`floor`, `load` or `spacing`; None for nothing), with
        the `Decision` fields of what was read: `load()` only with a spacing set."""
        figures: dict = {}
        if self.free_mib > 0:
            figures.update(available_mib=free_mib, start_free_mib=self.free_mib)
        if self.spacing_s:
            now = load()
            top, top_s = self.spacing_s[-1]
            apart_s = next((one_s for under, one_s in self.spacing_s if now < under), top_s)
            if self.spacing_max_s > 0:
                apart_s = min(apart_s, self.spacing_max_s)
            figures.update(load=now, load_max=top, since_start_s=self.since_start_s,
                           spacing_s=apart_s)
        if self.free_mib > 0 and free_mib is not None and free_mib < self.free_mib:
            return "floor", figures
        if self.spacing_s:
            if now >= top and not self.any_load:
                return "load", figures
            if self.since_start_s is not None and self.since_start_s < figures["spacing_s"]:
                return "spacing", figures
        return None, figures


def held_expect_mib(one: Held, need_mib: int) -> int | None:
    """What a held place's run is expected to reach: its record's `expect_mib` (in this
    system's measure), else its declared `memory_mib`, read whatever measure the record
    is in since a declaration is no measurement, else `need_mib` when above 0; else
    None."""
    if one.expect_mib is not None:
        return one.expect_mib
    if one.memory_mib is not None:
        return one.memory_mib
    return need_mib if need_mib > 0 else None


def growth_mib(one: Held, need_mib: int) -> int:
    """The room a held place's run may still grow into: what it is expected to reach
    (`held_expect_mib`: its `expect_mib`, else its `memory_mib`, else `need_mib`) less
    what it uses now (its `use_mib`, else 0; 0 for an orphan's, whose samples have
    stopped), never below 0."""
    expect = held_expect_mib(one, need_mib) or 0
    use = 0 if one.orphan else (one.use_mib or 0)
    return max(0, expect - use)


def _need_mib(own_mib: int, held: Iterable[Held], *, need_mib: int,
              own_need: Need | None) -> int:
    """The memory a run needs free to start beside the places `held`, each of which
    declares its own: with `need_mib` above 0 its own need (`own_need`), else
    `need_mib`; with 0, its own `own_mib` and theirs together."""
    if need_mib <= 0:
        return own_mib + sum(one.memory_mib for one in held)
    return need_mib if own_need is None else own_need.mib


def decide(own_mib: int | None, held: list[Held], free: list[int], *, at_once: int,
           need_mib: int, available: Callable[[], int],
           reserve_growth: bool = False, own_need: Need | None = None,
           by_memory: bool = False, workers_max: int = 0, own_workers: int | None = None,
           cpus: Callable[[], int] | None = None, pressure_max: float = 0.0,
           pressure: Callable[[], float | None] | None = None,
           pressure_unread: str | None = None, alone: bool = False,
           disk_need_mib: int = 0, disk: Callable[[], int] | None = None,
           gate: Gate | None = None, load: Callable[[], float] | None = None,
           beside_checks: bool = True) -> Decision:
    """Whether the first in line takes a place now, from the places `held` and `free`
    (the free ones from 1 to `at_once`, or every free one read with `by_memory`). With
    none held it takes the lowest free one, reading nothing but what `gate` sets. Beside
    others, fewer than `at_once` held (any
    number with `by_memory` and `need_mib` above 0), it waits while a held place's run is
    a whole check and `beside_checks` is false (`checks`: a whole check Moxi started by
    itself), and while it must run alone
    (`alone`) or a held place's run must; else it takes the lowest free one when it and
    every held place declare memory_mib and every limit holds at one reading of
    `available()`, when its limit is read of `pressure()`, and with `disk_need_mib` above
    0 of `disk()`, each taken before any limit is tested. The first that fails names the
    wait:

    - memory: `available()` is at least the need: `need_mib` when above 0, else its own
      memory_mib plus every held place's; with `need_mib` above 0 and the run's own need
      (`own_need`, its estimate or its declared figure), that need in its place. With `reserve_growth` or
      `by_memory`, and `need_mib` above 0, the room each held place's run may still grow
      into (`growth_mib`) comes off the available memory first.
    - workers: with `workers_max` above 0, the run's own test workers (`own_workers`)
      and every held place's come to at most `workers_max`; one that declares none
      counts as every logical CPU (`cpus()`, `cpu_count` when None), read only then.
    - pressure: with `by_memory`, `need_mib` above 0 and `pressure_max` above 0, the
      memory pressure (`pressure()`, `pressure_now` when None) is at most `pressure_max`;
      a reading of None passes, and one that raises OSError or ValueError holds. With
      `by_memory` and `need_mib` above 0, a figure that can't be read (`pressure_unread`,
      why) holds too, the reading not taken.
    - disk: with `disk_need_mib` above 0, the free disk where the run runs (`disk()`,
      which every caller gives; none given reads no disk) is at least `disk_need_mib`.
    - the gate, read with no place held too: `available()` is at least its floor, the
      load (`load()`, `load_now` when None) is under its highest figure, and the seconds
      it gives have passed since the line's last start, where its run still holds its
      place (`Gate`); None holds nothing."""
    held_t = tuple(held)
    gate = gate or Gate()
    if not held:
        why, figures = gate.why_not(load or load_now,
                                    available() if gate.free_mib > 0 else None)
        return Decision(None if why else min(free, default=1), why or "alone",
                        own_need=own_need, **figures)
    by_memory = by_memory and need_mib > 0
    if not beside_checks and any(one.is_whole_check for one in held):
        return Decision(None, "checks", held_t, own_need=own_need)
    if (not by_memory and len(held) >= at_once) or not free:
        return Decision(None, "held", held_t, own_need=own_need)
    if alone or any(one.alone for one in held):
        return Decision(None, "alone", held_t, own_need=own_need)
    if own_mib is None:
        return Decision(None, "own", held_t, own_need=own_need)
    if any(one.memory_mib is None for one in held):
        return Decision(None, "unknown", held_t, own_need=own_need)
    found = available()
    unread = pressure_unread if by_memory else None
    read_pressure = by_memory and pressure_max > 0 and unread is None
    pressure_found, pressure_problem = None, None
    if read_pressure:
        try:
            pressure_found = (pressure or pressure_now)()
        except (OSError, ValueError) as exc:
            pressure_problem = str(exc) or type(exc).__name__
    disk_mib = disk() if disk_need_mib > 0 and disk is not None else None
    gated, gate_figures = gate.why_not(load or load_now, found)
    need = _need_mib(own_mib, held, need_mib=need_mib, own_need=own_need)
    kept = (sum(growth_mib(one, need_mib) for one in held)
            if (reserve_growth or by_memory) and need_mib > 0 else None)
    figures = {**gate_figures, "held": held_t, "available_mib": found, "need_mib": need,
               "reserved_mib": kept, "own_need": own_need}
    if workers_max > 0:
        declared = [own_workers, *(one.workers for one in held)]
        every = (cpus or cpu_count)() if None in declared else 0
        figures.update(workers=every if own_workers is None else own_workers,
                       workers_held=sum(every if one is None else one
                                        for one in declared[1:]),
                       workers_max=workers_max)
    if read_pressure:
        figures.update(pressure=pressure_found, pressure_max=pressure_max,
                       pressure_problem=pressure_problem)
    elif unread is not None:
        figures.update(pressure_problem=unread)
    if disk_mib is not None:
        figures.update(disk_mib=disk_mib, disk_need_mib=disk_need_mib)
    if found - (kept or 0) < need:
        return Decision(None, "memory", **figures)
    if workers_max > 0 and figures["workers"] + figures["workers_held"] > workers_max:
        return Decision(None, "workers", **figures)
    if unread is not None or (read_pressure and (pressure_problem is not None or (
            pressure_found is not None and pressure_found > pressure_max))):
        return Decision(None, "pressure", **figures)
    if disk_mib is not None and disk_mib < disk_need_mib:
        return Decision(None, "disk", **figures)
    if gated is not None:
        return Decision(None, gated, **figures)
    return Decision(min(free), "beside", **figures)


@dataclass(frozen=True)
class Taken:
    """A place a run holds: its number `k` of `at_once`, its lock file `path`, the run's
    `tag`, how it was taken (`decision`), the check lock's figures it was taken by
    (`limits`), and the test workers the run declares (`workers`, None for none). Once
    the place is let go, `left` is its holder record as it then stood, with what others
    wrote there (`prioritize`)."""

    k: int
    at_once: int
    path: Path
    tag: str
    decision: Decision
    limits: Limits
    workers: int | None = None
    left: dict = field(default_factory=dict, compare=False)

    @property
    def beside(self) -> bool:
        """Whether the run started beside others."""
        return self.decision.reason == "beside"


class NotFree(Exception):
    """No place of the check lock can be taken now, and the run does not wait: `words`
    says who holds it, how many wait, and the memory reading when it is short.
    `timed_out` says a wait reached its time limit rather than refusing immediately.
    `reason` is the stable admission reason when the caller will keep trying, and
    `need` the run's own need at that try (None when it has none). `window`
    is the window after a whole check that held it, with the reason `window`, and `state`
    the line as that try read it, for the next one (`coordinated_place`)."""

    def __init__(self, words: str, *, timed_out: bool = False,
                 reason: str | None = None, need: Need | None = None,
                 window: Window | None = None, state: LineState | None = None):
        super().__init__(words)
        self.words = words
        self.timed_out = timed_out
        self.reason = reason
        self.need = need
        self.window = window
        self.state = state


def _look(lock_path: Path, stack: ExitStack, *,
          at_once: int | None) -> tuple[list[Held], dict[int, ExitStack | None]]:
    """Read every place under the line's lock: the held ones, and the free ones from 1
    to `at_once` (every free one read when `at_once` is None), each with its lock taken
    in a stack of its own. A free place's record whose run has ended is removed. With
    `at_once` None a place whose lock file is missing is not opened: unless an orphan's
    record is there it is free, as None, no lock taken, so a look creates no lock file."""
    held: list[Held] = []
    free: dict[int, ExitStack | None] = {}
    for k in places(lock_path, at_once):
        path = slot_path(lock_path, k)
        missing = at_once is None and not path.exists()
        one = ExitStack()
        if not missing:
            try:
                one.enter_context(files.lock(path, timeout_s=0))
            except files.LockTimeout:
                held.append(Held(k, holder(path)))
                continue
        found = read_holder(path)
        if found is not None and run_alive(found):
            one.close()
            held.append(Held(k, found, orphan=True))
            continue
        if found is not None:
            remove(holder_file(path))
        if _may_take(k, at_once):
            free[k] = None if missing else stack.enter_context(one)
        else:
            one.close()
    return held, free


def _may_take(k: int, at_once: int | None) -> bool:
    """Whether a run may take place `k` when it is free: one from 1 to `at_once`, any with
    `at_once` None (every place read)."""
    return at_once is None or k <= at_once


def _places_read(limits: Limits, *, first: bool = False) -> int | None:
    """The `at_once` a run reads the places by (`places`, `_may_take`): the figures'
    fixed number of places, or None, every one read, while places follow memory and
    for a lander (`first`)."""
    return None if first else limits.fixed_places


def disk_reader(lock_path: Path, record: Mapping) -> Callable[[], int]:
    """The reader of the free disk where the run `record` names runs: the filesystem of
    its root (`cwd`), else of the check lock `lock_path`'s folder, which is also read
    where the root's can't be."""
    root = record.get("cwd")

    def read() -> int:
        if isinstance(root, str) and root:
            try:
                return disk_free_mib(Path(root))
            except OSError:
                pass
        return disk_free_mib(lock_path.parent)
    return read


def _gate(lock_path: Path, record: Mapping, limits: Limits, held: list[Held], *,
          waited_out: bool | None = None) -> Gate:
    """What holds the start of the run `record` names, now, beside the places `held`. The
    load alone holds no held command (step `hold`), whose spacing is at most
    `hold_spacing_max_s`, and no one once a live ticket has waited `load_wait_max_s`; or,
    given `waited_out`, once that says so (a passer's own wait, `_own_waited_out`)."""
    if not limits.start_spacing_s:
        return Gate(free_mib=limits.start_free_mib)
    by_hand = record.get("step") == HOLD_STEP
    if waited_out is None:
        waited_out = _waited_out(lock_path, limits.load_wait_max_s)
    return Gate(free_mib=limits.start_free_mib, spacing_s=limits.start_spacing_s,
                since_start_s=since_last_start(lock_path, held),
                any_load=by_hand or waited_out,
                spacing_max_s=limits.hold_spacing_max_s if by_hand else 0)


def _waited_out(lock_path: Path, max_s: int) -> bool:
    """Whether a live, fresh ticket of this machine's line has waited `max_s` seconds since it was taken."""
    now_s = time.time()
    return max_s > 0 and any(
        (since := seconds(one.fields.get("since"))) is not None and now_s - since >= max_s
        for one in tickets_here(lock_path) if not one.dead and not one.stale(now_s))


def _own_waited_out(since: object, max_s: int) -> bool:
    """Whether a ticket taken at the stamp `since` has waited `max_s` seconds."""
    then = seconds(since)
    return max_s > 0 and then is not None and time.time() - then >= max_s


def _once(read: Callable[[], object]) -> Callable[[], object]:
    """`read`, called at most once: every later call gives what the first gave, or
    raises the OSError or ValueError it raised (a reading that fails, as `decide` reads
    one); anything else it raises passes through and ends the poll."""
    got: list = []

    def again():
        if not got:
            try:
                got.append((True, read()))
            except (OSError, ValueError) as exc:
                got.append((False, exc))
        done, value = got[0]
        if done:
            return value
        raise value
    return again


class _Readings:
    """One poll's readings, each taken at most once however many tickets are decided:
    the free memory (`available`), the memory pressure, the load and the logical CPUs;
    the free disk once per root (`disk`)."""

    def __init__(self, lock_path: Path, available: Callable[[], int]):
        self.lock_path = lock_path
        self.available = _once(available)
        self.pressure = _once(lambda: pressure_now())
        self.load = _once(lambda: load_now())
        self.cpus = _once(lambda: cpu_count())
        self._disks: dict = {}

    def disk(self, record: Mapping) -> Callable[[], int]:
        """The reader of the free disk where the run `record` names runs, read once for
        its root (`disk_reader`)."""
        root = record.get("cwd")
        key = root if isinstance(root, str) and root else None
        if key not in self._disks:
            self._disks[key] = _once(disk_reader(self.lock_path, record))
        return self._disks[key]


def _decide_for(lock_path: Path, record: Mapping, own_mib: int | None, held: list[Held],
                free: list[int], limits: Limits, readings: _Readings, *,
                first: bool = False, waited_out: bool | None = None) -> Decision:
    """`decide` for the run a ticket or its `record` names, by its own figures (its need,
    workers, `alone`, its root's disk and its gate) and this poll's `readings`."""
    workers = record.get("workers")
    return decide(own_mib, held, free, at_once=limits.at_once,
                  need_mib=limits.need_mib, available=readings.available,
                  reserve_growth=limits.reserve_growth,
                  own_need=own_need(lock_path, record, limits),
                  by_memory=limits.by_memory, workers_max=limits.workers_max,
                  own_workers=(workers if isinstance(workers, int)
                               and not isinstance(workers, bool) else None),
                  cpus=readings.cpus,
                  pressure_max=limits.pressure_max, pressure=readings.pressure,
                  pressure_unread=limits.pressure_problem,
                  alone=record.get("alone") is True,
                  beside_checks=not is_self_started(record),
                  disk_need_mib=limits.disk_need_mib, disk=readings.disk(record),
                  gate=None if first else _gate(lock_path, record, limits, held,
                                                waited_out=waited_out),
                  load=readings.load)


def _try(lock_path: Path, stack: ExitStack, *, own_mib: int | None, record: Mapping,
         limits: Limits, available: Callable[[], int], first: bool = False,
         passing: Iterable[Ticket] = (), since: object = None) -> Decision | None:
    """Under the line's lock: read the places once and the free memory, the pressure and
    the load at most once (`_Readings`), and decide by the figures `limits`, with the
    run's own need (`own_need`), its test workers, whether it runs alone and where it
    runs as `record` names them; the place decided on is left held in `stack`, every
    other free one let go. A place decided on whose lock file is missing has it created
    and locked now; when that lock can't be taken the place reads as held and the run
    waits for the next poll.

    A whole check that would pass tickets is given as `passing` those of them that wait
    on their own figures (`_passing`), the first in line first. It decides for each of
    them before itself, by that ticket's figures and these readings, the first in line
    as its own try would (`load_wait_max_s` by every ticket's wait), the rest by their
    own; when any of them would start now, it decides nothing for itself and gives None,
    leaving that ticket the place at its own next poll. A passer's gate counts only its
    own wait (`since`, its ticket's stamp) for `load_wait_max_s`. No place is locked for a decision made for another ticket.

    For a lander (`first`) the places of pre-check parts and held commands are neither
    held nor free, every other place there is may be taken, one above `at_once` too, and
    no gate is read: it is admitted as though none of them held a place."""
    readings = _Readings(lock_path, available)
    with ExitStack() as tried:
        held, free = _look(lock_path, tried, at_once=_places_read(limits, first=first))
        decision = _admit(lock_path, held, sorted(free), own_mib=own_mib, record=record,
                          limits=limits, readings=readings, first=first, passing=passing,
                          since=since)
        if decision is None:
            return None
        if decision.k is not None:
            locked = free.pop(decision.k)
            if locked is not None:
                stack.enter_context(locked.pop_all())
            else:
                path = slot_path(lock_path, decision.k)
                try:
                    stack.enter_context(files.lock(path, timeout_s=0))
                except files.LockTimeout:
                    decision = Decision(None, "held",
                                        held=(*decision.held, Held(decision.k, holder(path))),
                                        own_need=decision.own_need)
    return decision


def _admit(lock_path: Path, held: list[Held], free: list[int], *, own_mib: int | None,
           record: Mapping, limits: Limits, readings: _Readings, first: bool = False,
           passing: Iterable[Ticket] = (), since: object = None) -> Decision | None:
    """What `_try` decides from the places as read, `held` and the numbers of the free
    ones (`free`, in order), and this poll's `readings`, with no place taken: for a
    lander (`first`) the places of pre-check parts and held commands left out of `held`;
    None when a ticket it would pass (`passing`) would start now; else the run's own
    decision, a lander's naming the lowest free place when it waits (`free_k`)."""
    passing = list(passing)
    if first:
        held = [one for one in held if not one.unseen_by_lander]
    for n, one in enumerate(passing):
        theirs = _decide_for(
            lock_path, one.fields, _whole_figure(one.fields.get("memory_mib")), held,
            free, limits, readings,
            waited_out=None if n == 0 else _own_waited_out(
                one.fields.get("since"), limits.load_wait_max_s))
        if theirs.k is not None:
            return None
    decision = _decide_for(
        lock_path, record, own_mib, held, free, limits, readings, first=first,
        waited_out=_own_waited_out(since, limits.load_wait_max_s) if passing else None)
    if first and decision.k is None:
        decision = replace(decision, free_k=min(free, default=None))
    return decision


@dataclass(frozen=True)
class Front:
    """Who is first in line now and what decides its start (`front`): its ticket
    (`ticket`, None when no live, fresh ticket waits); the window after a whole check,
    when that holds it back (`window`, and then no decision); else its decision
    (`decision`), as its own poll would make it."""

    ticket: Ticket | None = None
    window: Window | None = None
    decision: Decision | None = None


def front(lock_path: Path, held: list[Held], limits: Limits, *,
          available: Callable[[], int] | None = None) -> Front:
    """Who is first in line now and what decides its start, by the figures `limits`, as
    the line's own poll decides it, read without taking any lock: the first live, fresh
    ticket that takes this machine, in the line's order (`line_order`); the window after a whole check when it
    holds that ticket back (`window_holds`); else what `_admit` decides for it, by its
    own fields and one set of readings (`available` reads the free memory,
    `available_mib` when None), beside the places `held`, as the caller read them. Its
    free places are those of `places` no one holds that it may take (`_may_take`); a
    lander's ticket is decided as a lander. No ticket, record or window is written or
    removed, and no place is taken."""
    by, window = line_order(lock_path, limits.between_checks_s)
    now_s = time.time()
    live = [one for one in tickets_here(lock_path) if not one.dead and not one.stale(now_s)]
    if _checks_hold_back(lock_path, live):
        live = [one for one in live if not is_self_started(one)]
    first = min(live, key=by, default=None)
    if first is None:
        return Front()
    if window is not None and window_holds(lock_path, first):
        return Front(first, window=window)
    lander = bool(first.fields.get("first"))
    at_once = _places_read(limits, first=lander)
    taken = {one.k for one in held}
    free = [k for k in places(lock_path, at_once) if k not in taken and _may_take(k, at_once)]
    record = {key: value for key, value in first.fields.items() if key != "first"}
    decision = _admit(lock_path, list(held), free,
                      own_mib=_whole_figure(first.fields.get("memory_mib")), record=record,
                      limits=limits, readings=_Readings(lock_path, available or available_mib),
                      first=lander)
    return Front(first, decision=decision)


def _whole_figure(found: object) -> int | None:
    """`found` when it is a whole number (not a bool); else None."""
    return found if isinstance(found, int) and not isinstance(found, bool) else None


#: The reasons any ticket but a lander's may be passed for: each a limit of its own
#: figures. One that never passes may be passed while it waits its turn too
#: (`_waits_its_turn`).
PASSABLE = ("disk", "memory", "pressure", "workers")
#: The fields a waiting ticket writes at each poll of its own: the reason that held it
#: (a `Decision.reason`; `order` when it made no decision of its own, `window` while the
#: window after a whole check holds it) and when that reason began.
WAITING_ON = "waiting_on"
WAITING_SINCE = "waiting_since"


def _waits_its_turn(one: Ticket) -> bool:
    """Whether the ticket `one`, with another ahead of it, is held by its turn alone: a
    part's, a plain pre-check's or a held command's, none of which ever passes, that made
    no decision of its own at its last poll (`order`). It can't start before it is first,
    whatever is free."""
    return _fills_window(one.fields) and one.fields.get(WAITING_ON) == "order"


def _passable(one: Ticket, pass_max_s: int, now_s: float, *, leads: bool) -> bool:
    """Whether a whole check may pass the live, fresh ticket `one` ahead of it: it is no
    lander's, its last decision (`WAITING_ON`) is a limit of its own figures
    (`PASSABLE`) or it waits its turn (`_waits_its_turn`), and with `pass_max_s` above 0
    it has waited less than that since its own `since`. One that `leads` the line has its
    turn: with `order` still written it has yet to decide, and is not passed."""
    if one.fields.get("first") or not (one.fields.get(WAITING_ON) in PASSABLE
                                       or (not leads and _waits_its_turn(one))):
        return False
    if pass_max_s <= 0:
        return True
    then = seconds(one.fields.get("since"))
    return then is not None and now_s - then < pass_max_s


def _passing(record: Mapping, ahead: list[Ticket], limits: Limits, *,
             first: bool = False) -> list[Ticket] | None:
    """When the run `record` names may pass every ticket `ahead` (it is a whole check,
    `limits` let whole checks pass, and each is passable, `_passable`): those it first
    decides for, all but the ones that only wait their turn (`_waits_its_turn`), so never
    empty, as the first in line is one. None when it may not; empty with none ahead."""
    if not ahead:
        return []
    if first or not _whole_check(record) or not limits.passes:
        return None
    now_s = time.time()
    if all(_passable(one, limits.pass_max_s, now_s, leads=n == 0)
           for n, one in enumerate(ahead)):
        return [one for one in ahead if not _waits_its_turn(one)]
    return None


def _note_waiting(own: Path, reason: str, *, tag: str | None = None) -> None:
    """Under the line's lock, at a poll of the waiter whose ticket is `own`: write the
    reason that held it (`WAITING_ON`) and, when that changed, when it began
    (`WAITING_SINCE`), read fresh so what others wrote (`prioritize`) stays. Written only
    when the reason changes, and only on the waiter's own ticket (`own_ticket` with
    `tag`); a write refused (Windows, for a moment) is let go."""
    current = own_ticket(own, tag)
    if current is None or current.fields.get(WAITING_ON) == reason:
        return
    fields = {**dict(current.fields), WAITING_ON: reason, WAITING_SINCE: log.stamp()}
    _retry_change(lambda: files.atomic_write(own, json.dumps(fields)))


def _without_waiting(fields: Mapping) -> dict:
    """A ticket's fields less what its waiter writes of its wait."""
    return {key: value for key, value in fields.items()
            if key not in (WAITING_ON, WAITING_SINCE)}


def _window_run_held(held: Iterable[Held]) -> bool:
    """Whether one of the runs the window after a whole check is for holds one of the
    places `held`, an orphan's aside. A place held with no record that can be read may
    be such a run's, so it counts."""
    return any(one.record is None or (_fills_window(one.record) and not one.orphan)
               for one in held)


def _end_unused_window(lock_path: Path, record: Mapping, decision: Decision,
                       limits: Limits) -> None:
    """Under the line's lock, once the first in line, the run `record` names, was refused
    by `decision`: end the window after a whole check when that run is one it is for,
    none of them holds a place, so nothing of theirs that ends can let it start, and what
    refused it would not hold the first whole check waiting (`_passes_where_refused`)."""
    if (limits.between_checks_s <= 0 or not _fills_window(record)
            or _window_run_held(decision.held)):
        return
    check = _first_whole_check(lock_path)
    if check is not None and _passes_where_refused(lock_path, check.fields, record,
                                                   decision, limits):
        _end_window(lock_path, limits.between_checks_s)


def _passes_where_refused(lock_path: Path, check: Mapping, record: Mapping,
                          decision: Decision, limits: Limits) -> bool:
    """Whether the whole check whose ticket holds `check` passes the one test that
    refused the run `record` names, by the figures `decision` read and the ticket's own.
    What holds every run alike (every place held, a held place that must run alone or
    declares no memory, the pressure, the gate) it doesn't pass, nor a test a figure of
    the ticket is missing for. No place is tried for it."""
    own_mib, workers, root = (check.get(key) for key in ("memory_mib", "workers", "cwd"))
    declares = isinstance(own_mib, int) and not isinstance(own_mib, bool)
    if decision.reason == "alone":
        return (not any(one.alone for one in decision.held)
                and check.get("alone") is not True)
    if decision.reason == "own":
        return declares
    if decision.reason == "memory":
        return declares and _need_mib(
            own_mib, decision.held, need_mib=limits.need_mib,
            own_need=own_need(lock_path, check, limits)
        ) <= decision.available_mib - (decision.reserved_mib or 0)
    if decision.reason == "workers":
        return (isinstance(workers, int) and not isinstance(workers, bool)
                and workers + decision.workers_held <= decision.workers_max)
    if decision.reason == "disk":
        return (isinstance(root, str) and root != record.get("cwd")
                and disk_reader(lock_path, check)() >= decision.disk_need_mib)
    return False


def gib(mib: int | None) -> str:
    """A figure in MiB as GiB, one decimal: `7.9G`."""
    return "?" if mib is None else f"{mib / 1024:.1f}G"


def _names(held) -> str:
    return ", ".join(f"{one.name} for {age(one.record.get('since'))}"
                     if one.record is not None and one.record.get("since")
                     else one.name for one in held)


def _one_lock(lock_path: Path, at_once: int | None) -> bool:
    """Whether the lines read as a single lock's: `at_once` is 1 and no place above the
    first is held, whatever lock files are on disk."""
    return at_once == 1 and all(_free_now(slot_path(lock_path, k))
                                for k in places(lock_path, at_once)[1:])


def _held_words(lock_path: Path, at_once: int | None, ahead: int, *,
                first: bool = False) -> str:
    """The line a waiter says while every place it may take is held, or a run ahead of
    it waits. With one place it reads as a single lock's; with `at_once` None (places
    follow memory) it names no number of places. A lander's (`first`) names only the
    places it waits for."""
    if _one_lock(lock_path, at_once) and not (
            first and _landers_skip(lock_path, Held(1, holder(lock_path)))):
        who = held_by(holder(lock_path), lock_pid(lock_path))
        return f"waiting for the machine's check lock, held by {who}; {ahead} ahead of you"
    held = [Held(k, holder(slot_path(lock_path, k))) for k in places(lock_path, at_once)
            if not _free_now(slot_path(lock_path, k))]
    if first:
        held = [one for one in held if not _landers_skip(lock_path, one)]
    names = f" ({_names(held)})" if held else ""
    count = f"{len(held)}" if at_once is None else f"{len(held)} of {at_once}"
    return f"waiting for the check lock: {count} held{names}; {ahead} ahead of you"


def window_words(window: Window) -> str:
    """What the window after a whole check holds a whole check for, in words."""
    return ("waiting for the window after a whole check (check_lock.between_checks_s): "
            f"runs that are not whole checks may start first for {window.left_s:.0f} s "
            "more")


def _window_words(window: Window, ahead: int) -> str:
    """The line a whole check says while the window after a whole check holds it."""
    return f"{window_words(window)}; {ahead} ahead of you"


def _landers_skip(lock_path: Path, one: Held) -> bool:
    """Whether a lander leaves out the held place `one`, read without its lock: its
    record is an orphan's when no live process wrote it."""
    return one.unseen_by_lander or Held(
        one.k, orphan(slot_path(lock_path, one.k))).unseen_by_lander


def _free_now(path: Path) -> bool:
    """Whether a place reads free without its lock being taken: no live holder record,
    no orphan's run, and no live process under the pid its file holds (a holder killed
    outright leaves its pid there)."""
    pid = lock_pid(path)
    return (holder(path) is None and (pid is None or proc.identity(pid) is None)
            and orphan(path) is None)


def _why_words(decision: Decision, *, at_once: int | None,
               own_mib: int | None = None) -> str:
    """The line a first in line says for a wait other than a held lock; the memory line
    names the run's own figure (`own_mib`) first, then each holder's. With `at_once`
    None (places follow memory) it names no number of places."""
    taken = {one.k for one in decision.held}
    if decision.free_k is not None:
        of = ("" if at_once is None else f" of {at_once}" if decision.free_k <= at_once
              else f", above check_lock.at_once {at_once},")
        place = f"check lock {decision.free_k}{of} is free"
    elif at_once is None:
        free_k = next(k for k in range(1, len(taken) + 2) if k not in taken)
        place = f"check lock {free_k} is free"
    else:
        free_k = next((k for k in range(1, at_once + 1) if k not in taken), at_once)
        place = f"check lock {free_k} of {at_once} is free"
    if decision.reason == "alone":
        return f"{place}; waiting: {alone_words(decision)}"
    if decision.reason == "checks":
        return f"{place}; waiting: {checks_words(decision)}"
    if decision.reason == "workers":
        return (f"{place}; waiting for test workers: {workers_words(decision)}; "
                f"read every {LINE_POLL_S:g} s")
    if decision.reason == "pressure":
        return (f"{place}; waiting for memory pressure: {pressure_words(decision)}; "
                f"read every {LINE_POLL_S:g} s")
    if decision.reason == "disk":
        return (f"{place}; waiting for disk: {disk_words(decision)}; "
                f"read every {LINE_POLL_S:g} s")
    if decision.reason in ("floor", "load", "spacing"):
        return f"{place}; {gate_words(decision)}; read every {LINE_POLL_S:g} s"
    if decision.reason == "memory":
        kept = ("" if decision.reserved_mib is None else
                f"{gib(decision.reserved_mib)} kept for the running checks to grow, ")
        if decision.own_need is not None:
            needs = f"a check needs {gib(decision.need_mib)} ({_need_words(decision.own_need)})"
        elif at_once is None:
            needs = f"a check needs {gib(decision.need_mib)}"
        else:
            figures = [] if own_mib is None else [f"yours {gib(own_mib)}"]
            figures += [f"{one.name}'s {gib(one.memory_mib)}" for one in decision.held]
            needs = f"a second check needs {gib(decision.need_mib)} ({', '.join(figures)})"
        return (f"{place}; waiting for memory: {gib(decision.available_mib)} available, "
                f"{kept}{needs}; read every {LINE_POLL_S:g} s")
    if decision.reason == "unknown":
        who = next(one for one in decision.held if one.memory_mib is None)
        return (f"{place}, but {who.name} runs with no memory_mib, so nothing starts "
                "beside it")
    return f"{place}, but this check declares no memory_mib, so it runs only alone"


def _figures_words(limits: Limits) -> str:
    """The check lock's figures in words: how many at once, or that memory decides,
    and the need."""
    need = (f"{gib(limits.need_mib)} needed" if limits.need_mib > 0
            else "the runs' memory_mib summed")
    places = "places by memory" if limits.follows_memory else f"{limits.at_once} at once"
    return f"{places}, {need}"


class FiguresSaid:
    """What a waiter has said of the settings it reads at each poll: `note(limits)`
    gives the lines to say now. Once when the settings stop reading (`limits.problem`
    set), again when the problem changes, and once when they read again."""

    def __init__(self):
        self._problem: str | None = None

    def note(self, limits: Limits) -> list[str]:
        if limits.problem is not None:
            if limits.problem == self._problem:
                return []
            self._problem = limits.problem
            return [f"rounds' settings can't be read now ({limits.problem}); waiting with "
                    f"the check lock's figures read last: {_figures_words(limits)}"]
        if self._problem is None:
            return []
        self._problem = None
        return [f"rounds' settings read again: {_figures_words(limits)}"]


def _need_words(need: Need) -> str:
    """A run's own need, in its parts: its declared figure, or its pick's or its repo's
    estimate, then both headroom figures."""
    if need.by_declared:
        whose = f"declared {gib(need.estimate_mib)}"
    else:
        whose = (f"{'its pick' if need.by_pick else 'its repo'}'s estimate "
                 f"{gib(need.estimate_mib)}")
    return (f"{whose}, {gib(need.reserve_mib)} reserve "
            f"and {gib(need.growth_mib)} for the rest of the machine")


def memory_words(decision: Decision) -> str:
    """The reading, the room kept for growth when reserving, and the need, with its
    parts when it is the run's own need, in words."""
    kept = ("" if decision.reserved_mib is None else
            f"{gib(decision.reserved_mib)} kept for the running checks to grow, ")
    parts = "" if decision.own_need is None else f" ({_need_words(decision.own_need)})"
    return (f"{gib(decision.available_mib)} available, {kept}{gib(decision.need_mib)} "
            f"needed{parts}")


def workers_words(decision: Decision, *, whose: str = "yours") -> str:
    """The test workers the held places use against the budget, and the run's own named
    `whose`, in words: `16 of 16 in use, yours 8`."""
    return (f"{decision.workers_held} of {decision.workers_max} in use, "
            f"{whose} {decision.workers}")


def checks_words(decision: Decision) -> str:
    """Why a whole check Moxi started by itself waits, in words: the whole checks that
    hold a place, each by its round and stage."""
    names = ", ".join(one.name for one in decision.held if one.is_whole_check)
    return (f"{names or 'another whole check'} holds a place, and a check Moxi started by "
            "itself runs beside no other whole check on this machine; it keeps its turn")


def alone_words(decision: Decision, *, whose: str = "this check") -> str:
    """Who must run alone, in words: the first held place whose run must (`moxi/x B1
    runs alone`), else the run itself, named `whose`."""
    who = next((one for one in decision.held if one.alone), None)
    if who is not None:
        return f"{who.name} runs alone"
    return f"{whose} runs alone, so it starts once no place is held"


def disk_words(decision: Decision) -> str:
    """The free disk where the run runs against its figure, in words: `1.5G free where
    it runs, a check needs 2.0G`."""
    return (f"{gib(decision.disk_mib)} free where it runs, a check needs "
            f"{gib(decision.disk_need_mib)}")


def gate_words(decision: Decision) -> str:
    """What holds every start now, in words: the free memory under its floor, the load
    at or above the highest figure, or the seconds between starts."""
    if decision.reason == "floor":
        return (f"waiting for free memory: {gib(decision.available_mib)} available, any "
                f"start needs {gib(decision.start_free_mib)}")
    if decision.reason == "load":
        return (f"waiting for the machine's load: {decision.load:.1f}, a start needs it "
                f"under {decision.load_max:g}")
    return (f"waiting between starts: {decision.spacing_s:g} s apart at load "
            f"{decision.load:.1f}, the last {decision.since_start_s:.0f} s ago")


def pressure_words(decision: Decision) -> str:
    """The memory pressure reading against its figure, in words: `14.0 over 10.0`, `9.0,
    at most 10.0`, that the core gate reads none here, or that it or its figure (the
    core's config, when no figure is given) can't be read."""
    if decision.pressure_problem is not None and decision.pressure_max is None:
        return (f"its limit, the core's memory_gate.psi_some_avg60_max, can't be read "
                f"({decision.pressure_problem})")
    if decision.pressure_problem is not None:
        return f"it can't be read ({decision.pressure_problem})"
    if decision.pressure is None:
        return ("not read here (the core memory gate reads none), at most "
                f"{decision.pressure_max:.1f}")
    if decision.pressure > decision.pressure_max:
        return f"{decision.pressure:.1f} over {decision.pressure_max:.1f}"
    return f"{decision.pressure:.1f}, at most {decision.pressure_max:.1f}"


def _orphan_words(one: Held) -> str:
    record = one.record or {}
    return (f"check lock {one.k}'s holder (pid {record.get('pid')}) is gone but its run "
            f"(pid {record.get('run_pid')}) still runs, so it stays taken until that ends")


def _got_words(taken: Taken, waited_s: float) -> str:
    follows = taken.limits.follows_memory
    if not follows and taken.at_once == 1 and taken.k == 1:
        return f"got the check lock after {waited_s:.1f} s"
    of = ("" if follows else f" of {taken.at_once}" if taken.k <= taken.at_once
          else f", above check_lock.at_once {taken.at_once},")
    where = f"got check lock {taken.k}{of} after {waited_s:.1f} s"
    decision = taken.decision
    if decision.reason != "beside":
        return f"{where}, alone"
    kept = ("" if decision.reserved_mib is None
            else f"{gib(decision.reserved_mib)} kept for growth, ")
    workers = ("" if decision.workers_max is None else
               f"; {decision.workers_held + decision.workers} of {decision.workers_max} "
               "workers")
    if decision.pressure_max is not None:
        workers += f"; memory pressure {pressure_words(decision)}"
    need = decision.own_need
    parts = "" if need is None or not need.by_declared else f" ({_need_words(need)})"
    return (f"{where}, beside {', '.join(one.name for one in decision.held)} "
            f"({gib(decision.available_mib)} available, {kept}"
            f"{gib(decision.need_mib)} needed{parts}{workers})")


def _refusal(lock_path: Path, decision: Decision | None, waiting: int,
             at_once: int | None, *, first: bool = False) -> str:
    """Why `--no-wait` takes no place: who holds the lock, how many wait, and the
    reading and the need when memory is short. A lander's (`first`) names only the
    places it waits for."""
    if _one_lock(lock_path, at_once) and not (
            first and _landers_skip(lock_path, Held(1, holder(lock_path)))):
        who = held_by(holder(lock_path), lock_pid(lock_path))
    else:
        held = decision.held if decision is not None else ()
        who = _names(held) or "no one"
    words = (f"another check holds or waits for the machine's check lock {lock_path}: "
             f"held by {who}; {waiting} waiting")
    if decision is not None and decision.reason == "memory":
        words += f"; {memory_words(decision)}"
    elif decision is not None and decision.reason == "workers":
        words += f"; test workers {workers_words(decision)}"
    elif decision is not None and decision.reason == "pressure":
        words += f"; memory pressure {pressure_words(decision)}"
    elif decision is not None and decision.reason == "disk":
        words += f"; disk {disk_words(decision)}"
    elif decision is not None and decision.reason == "alone":
        words += f"; {alone_words(decision)}"
    elif decision is not None and decision.reason == "checks":
        words += f"; {checks_words(decision)}"
    elif decision is not None and decision.reason in ("floor", "load", "spacing"):
        words += f"; {gate_words(decision)}"
    elif decision is not None and decision.reason in ("own", "unknown"):
        words += "; " + _why_words(decision, at_once=at_once)
    return words


def _timeout_words(lock_path: Path, decision: Decision | None, waiting: int,
                   at_once: int | None, stall_s: float, *, word: str = "stalled for",
                   first: bool = False, window: Window | None = None) -> str:
    """Why a wait ended at its time limit, naming the lock, the memory or the window
    after a whole check it waited for."""
    if window is not None:
        return f"check line {word} {stall_s:g} s while {_window_words(window, waiting)}"
    if decision is None or decision.reason == "held":
        words = _held_words(lock_path, at_once, waiting, first=first)
        return f"check line {word} {stall_s:g} s while {words}"
    words = _why_words(decision, at_once=at_once)
    return f"check line {word} {stall_s:g} s: {words}"


def _shared_state(lock_path: Path, live_tickets: frozenset[int],
                  at_once: int | None) -> tuple:
    """The shared line state a waiter's stall clock reads at one poll: every live
    ticket, and each place's holder and run record."""
    held = []
    for k in places(lock_path, at_once):
        path = slot_path(lock_path, k)
        record = read_holder(path) or {}
        held.append((k, lock_pid(path), record.get("pid"), record.get("since"),
                     record.get("run_pid"), record.get("run_started"),
                     record.get("run_tag")))
    return live_tickets, tuple(held)


@dataclass(frozen=True)
class LineState:
    """The line's shared state (`_shared_state`) as a waiting whole check read it, and
    when it first read it so (`since_s`, by `_monotonic`)."""

    shared: tuple
    since_s: float


def _end_idle_window(lock_path: Path, before: LineState | None,
                     limits: Limits) -> LineState:
    """Under the line's lock, at a poll of a whole check the window after another holds:
    end the window when none of the runs it is for waits or holds a place and the line
    has stood unchanged for at least `LINE_POLL_S` since `before`, what this returned at
    the poll before (None at the first, which ends nothing). That time covers the moment
    between two parts of one run, with no place held and the next ticket not yet taken."""
    live = [one for one in tickets_here(lock_path) if not one.dead]
    shared = _shared_state(lock_path, frozenset(one.n for one in live),
                           limits.fixed_places)
    now = _monotonic()
    if before is None or before.shared != shared:
        return LineState(shared, now)
    if (now - before.since_s >= LINE_POLL_S
            and not any(_fills_window(one.fields) for one in live)):
        with ExitStack() as probe:
            held, _free = _look(lock_path, probe, at_once=None)
        if not _window_run_held(held):
            _end_window(lock_path, limits.between_checks_s)
    return before


@contextmanager
def coordinated_place(lock_path: Path, own: Path, fields: Mapping, *,
                      memory_mib: int | None = None, workers: int | None = None,
                      alone: bool = False, root: Path | None = None,
                      at_once: int = 1,
                      need_mib: int = 0, reserve_growth: bool = False,
                      limits: Callable[[], Limits] | None = None,
                      available: Callable[[], int] = available_mib,
                      previous_state: LineState | None = None,
                      tag: str | None = None) -> Iterator[Taken]:
    """Take a local place for the active coordinated ticket `own`, only when it is the
    waiter's own (`own_ticket` with `tag`), first, the window after a whole check does not
    hold it and a place is free now. The
    ticket and its lane ownership end in the same line-lock hold. Raise `NotFree` without changing either when it cannot run now.
    `memory_mib`, `workers`, `alone` and `root` go into the holder record as `slot` puts
    them. `limits`,
    when given, is called once and its figures stand for `at_once`, `need_mib`,
    `reserve_growth` and the rest of `Limits`. `previous_state` is the `state` of the
    `NotFree` this wait's last try raised, None at the first: by it a window that no run
    uses is ended (`_end_idle_window`)."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    now = (limits or (lambda: Limits(at_once, need_mib, reserve_growth=reserve_growth)))()
    at_once = now.fixed_places
    run_tag = new_tag()
    record = {**fields, **_declared(memory_mib, workers, alone=alone, root=root),
              "run_tag": run_tag}
    with ExitStack() as stack:
        with changing(lock_path):
            ahead, window = _ahead(lock_path, own, now.between_checks_s, tag=tag)
            if window is not None:
                _note_waiting(own, "window", tag=tag)
                raise NotFree(_window_words(window, len(ahead)), reason="window",
                              window=window,
                              state=_end_idle_window(lock_path, previous_state, now))
            ticket = own_ticket(own, tag)
            passing = None if ticket is None else _passing(record, ahead, now)
            decision = None if passing is None else _try(
                lock_path, stack, own_mib=memory_mib, record=record, limits=now,
                available=available, first=False, passing=passing,
                since=ticket.fields.get("since"))
            if decision is None or decision.k is None:
                _note_waiting(own, "order" if decision is None else decision.reason,
                              tag=tag)
                reason = "held" if decision is None else decision.reason
                words = (_held_words(lock_path, at_once, len(ahead))
                         if reason == "held" else
                         _why_words(decision, at_once=at_once, own_mib=memory_mib))
                raise NotFree(words, reason=reason,
                              need=None if decision is None else decision.own_need)
            taken = _hold(lock_path, decision, record, now, run_tag)
            identity = _identity(ticket)
            owners = {lane: owner for lane, owner in lane_owners(lock_path).items()
                      if _identity(owner) != identity}
            write_lane_owners(lock_path, owners)
            remove(own)
        try:
            yield taken
        finally:
            taken.left.update(remove_holder(
                taken.path, between_checks_s=now.between_checks_s) or {})


@contextmanager
def slot(lock_path: Path, fields: Mapping, *, memory_mib: int | None = None,
         workers: int | None = None, alone: bool = False, root: Path | None = None,
         at_once: int = 1, need_mib: int = 0, reserve_growth: bool = False,
         limits: Callable[[], Limits] | None = None, wait: bool = True,
         first: bool = False, stall_s: float = STALL_S, limit_s: float | None = None,
         say: Callable[[str], None] | None = None,
         on_poll: Callable[[Path], None] | None = None,
         available: Callable[[], int] = available_mib,
         tag: str | None = None, ticket_tag: str | None = None) -> Iterator[Taken]:
    """Hold a place of the check lock whose first place's lock file is `lock_path` for
    the block, taken in the line's order (`first` for a lander), by the rules above.

    `fields` are what the ticket and the holder record name (the process, round, stage,
    step and repo); `memory_mib` is what the run holds at most, and `workers` how many
    test workers it uses, each None when it declares none; `alone` says it must run alone
    (its table's `alone`), and `root` is the folder it runs in, whose filesystem's free
    disk `check_lock.disk_need_mib` reads (as `cwd`; the check lock's folder when None).
    Each goes into the ticket and the holder record when given, and `workers` into the
    place taken. With `wait` false it takes a place only when no live ticket waits (no
    other lander's, for a lander) and one can be taken now, and raises `NotFree` otherwise. `say` gets the waiting lines, each once
    and again only when its reason or the figures in it change. `on_poll` gets the run's
    ticket at each poll of a wait, with no lock held, and may give a new ticket's file
    (`_wait`). `available` reads the free memory,
    in MiB. `limits`, when given, is called at every poll of the wait (once without
    `wait`) and its figures stand for `at_once`, `need_mib`, `reserve_growth`,
    `by_package`, `reserve_mib`, `growth_mib`, `peak_runs`, `peak_min_runs`, `by_memory`,
    `workers_max`, `disk_need_mib`, `between_checks_s`, `passing`, `pass_max_s` and what is
    read before every start
    at that poll; while its `problem` is set the waiter
    says so once and keeps waiting.
    A waiting run ends with `NotFree(timed_out=True)` after `stall_s` seconds with no
    live ticket added or removed, no holder changed, and no run started or ended.
    Progress restarts that clock, so a moving line has no total wait limit unless
    `limit_s` is given: then the wait also ends with `NotFree(timed_out=True)` once
    `limit_s` seconds have passed since it began, however the line moves.
    The holder record is written before the block, with the run's tag (`tag`, a new one
    when None), and removed after it, however it ends. A wait's ticket holds
    `ticket_tag` (`TICKET_TAG`, a new one when None), which an `on_poll` that acts on the
    ticket names as its own."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    say = say or (lambda _line: None)
    tag = tag or new_tag()
    record = {**{key: value for key, value in fields.items() if key != "first"},
              **_declared(memory_mib, workers, alone=alone, root=root), "run_tag": tag}
    limits = limits or (lambda: Limits(at_once, need_mib, reserve_growth=reserve_growth))
    with ExitStack() as stack:
        if not wait:
            now = limits()
            with changing(lock_path):
                ahead = [one for one in _remove_dead(lock_path)
                         if not first or one.fields.get("first")]
                decision = None if ahead else _try(lock_path, stack, own_mib=memory_mib,
                                                   record=record, limits=now,
                                                   available=available, first=first)
                if decision is None or decision.k is None:
                    raise NotFree(_refusal(lock_path, decision, len(ahead),
                                           now.fixed_places, first=first))
                taken = _hold(lock_path, decision, record, now, tag, first=first)
        else:
            taken = _wait(lock_path, stack, record, first=first, say=say, tag=tag,
                          stall_s=stall_s, limit_s=limit_s, own_mib=memory_mib,
                          limits=limits, available=available, on_poll=on_poll,
                          ticket_tag=ticket_tag or new_tag())
        try:
            yield taken
        finally:
            taken.left.update(remove_holder(
                taken.path, between_checks_s=taken.limits.between_checks_s,
                lander=first) or {})


def _declared(memory_mib: int | None, workers: int | None, *, alone: bool = False,
              root: Path | None = None) -> dict:
    """What a run declares, as its ticket and holder record name it: `memory_mib` and
    `workers`, each left out when None, `STAND_IN` beside a `memory_mib` that is a
    `StandIn`, `alone` only when true, and its root as `cwd` when given."""
    return {**({} if memory_mib is None else {"memory_mib": int(memory_mib)}),
            **({STAND_IN: True} if isinstance(memory_mib, StandIn) else {}),
            **({} if workers is None else {"workers": workers}),
            **({"alone": True} if alone else {}),
            **({} if root is None else {"cwd": str(root)})}


def _hold(lock_path: Path, decision: Decision, record: Mapping, limits: Limits,
          tag: str, *, first: bool = False) -> Taken:
    """Write the holder record of the place decided on, with the system's `measure`
    and what its run is expected to reach in it (`expect_mib`): its own need's figure
    when it has one (its estimate, or the `memory_mib` it declared when it was admitted
    on that), else its repo's figure when that measure's peaks file gives it, and
    for a pre-check part or a held command the `need_mib` it was admitted on; and, where
    starts are spaced and but for a lander (`first`), that this run is the line's last
    start (`last_start_file`). A whole check's start ends the window after the one before
    it. Under the line's lock."""
    path = slot_path(lock_path, decision.k)
    measure = system_measure()
    if decision.own_need is not None:
        expect = decision.own_need.estimate_mib
    elif record.get("step") in (PRECHECK_STEP, HOLD_STEP):
        expect = limits.need_mib or None
    else:
        expect = expected_mib(lock_path, record.get("repo"), peaks_key(record),
                              measure=measure, peak_runs=limits.peak_runs,
                              peak_min_runs=limits.peak_min_runs)
    if limits.start_spacing_s and not first:
        _retry_change(lambda: files.atomic_write(last_start_file(lock_path), json.dumps(
            {"at_s": time.time(), "k": decision.k, "run_tag": tag})))
    if not first and _whole_check(record):
        _end_window(lock_path, limits.between_checks_s)
    write_holder(path, {**record, "check_lock": decision.k, "measure": measure,
                        **({} if expect is None else {"expect_mib": expect})})
    workers = record.get("workers")
    return Taken(decision.k, limits.at_once, path, tag, decision, limits,
                 workers=(workers if isinstance(workers, int)
                          and not isinstance(workers, bool) else None))


def _standing(ticket: Ticket | None) -> dict:
    """What a ticket's holder record keeps of where it stood: the priority it was given
    last and by whom, the level and rank it had last, and for a pre-check part its place
    in line, which its run's next ticket takes."""
    if ticket is None:
        return {}
    kept = {key: ticket.fields[key] for key in ("priority", "priority_by", LEVEL_ORDER, RANK)
            if key in ticket.fields}
    if ticket.fields.get("step") == PRECHECK_STEP:
        kept["line_n"] = order(ticket)[-2]
    return kept


def _wait(lock_path: Path, stack: ExitStack, record: Mapping, *, first: bool, say, tag: str,
          stall_s: float, own_mib: int | None, limits: Callable[[], Limits],
          available: Callable[[], int], limit_s: float | None = None,
          on_poll: Callable[[Path], None] | None = None,
          ticket_tag: str | None = None) -> Taken:
    """The line has made progress whenever anything a waiter can read from the line's
    shared state has changed since its last poll: the set of live tickets (one removed
    or added), any lock place's holder (its pid or its since), or any run's start or end
    record. Every waiter, first in line or not, reads all of these on every poll, and
    any change resets its stall clock. A waiter is refused only when none of them has
    changed for the stall limit. Waiting behind a moving line is never refused.

    Take a ticket and wait until it is first and a place can be taken, then take it into
    `stack`. The check lock's figures are read at every poll (`limits`); what the waiter
    says of a settings problem is said apart from its waiting line (`FiguresSaid`), and
    touches no stall clock. The ticket is removed however the wait ends; one a killed
    waiter leaves is removed by the next poll of another. An `on_poll` that gives a new
    ticket's file has taken the run out of the line and back in (`step_out`,
    `take_again`): the wait goes on with that ticket, its clocks started again, since the
    time out of the line was no wait in it. The ticket holds `ticket_tag` (a new one when
    None), and at each poll the wait looks for it (`keep_place`): one found gone is taken
    again where it stood, said in a line of its own.
    """
    ticket_tag = ticket_tag or new_tag()
    ticket = take(lock_path, {**record, **({"first": True} if first else {}),
                              TICKET_TAG: ticket_tag})
    last: Ticket | None = None
    started = _monotonic()
    last_progress = started
    previous_state: tuple | None = None
    in_window: LineState | None = None
    said: tuple | None = None
    figures = FiguresSaid()
    orphans: set = set()
    taken = None
    try:
        while True:
            decision = None
            read = limits()
            at_once = read.fixed_places
            for line in figures.note(read):
                say(line)
            lost: Path | None = None
            with changing(lock_path):
                mine = _keep_place(lock_path, ticket, ticket_tag, last)
                if mine is not None and mine.path != ticket:
                    lost, ticket = ticket, mine.path
                last = mine or last
                ahead, window = _ahead(lock_path, ticket, read.between_checks_s,
                                       tag=ticket_tag)
                live_tickets = frozenset(one.n for one in tickets_here(lock_path)
                                         if not one.dead)
                passing = None if window is not None else _passing(
                    record, ahead, read, first=first)
                if passing is not None:
                    mine = own_ticket(ticket, ticket_tag)
                    decision = _try(lock_path, stack, own_mib=own_mib, record=record,
                                    limits=read, available=available, first=first,
                                    passing=passing,
                                    since=None if mine is None else mine.fields.get("since"))
                    if decision is not None and decision.k is not None:
                        taken = _hold(lock_path, decision,
                                      {**record, **_standing(mine)}, read,
                                      tag, first=first)
                        remove(ticket)
                        break
                    if decision is not None and not ahead:
                        _end_unused_window(lock_path, record, decision, read)
                _note_waiting(ticket, "window" if window is not None
                              else "order" if decision is None else decision.reason,
                              tag=ticket_tag)
                in_window = None if window is None else _end_idle_window(
                    lock_path, in_window, read)
            if lost is not None:
                say(lost_words(lost))
            now = _monotonic()
            state = _shared_state(lock_path, live_tickets, at_once)
            if previous_state is not None and state != previous_state:
                last_progress = now
            previous_state = state
            for one in () if decision is None else decision.held:
                if one.orphan and (one.k, (one.record or {}).get("run_pid")) not in orphans:
                    orphans.add((one.k, (one.record or {}).get("run_pid")))
                    say(_orphan_words(one))
            reason = "held" if decision is None else decision.reason
            key = (reason, None if window is None else window.at_s, at_once, read.need_mib, read.reserve_growth, read.workers_max,
                   read.pressure_max, read.disk_need_mib, read.start_free_mib,
                   read.start_spacing_s, read.hold_spacing_max_s,
                   None if decision is None else decision.own_need)
            if key != said:
                say(_window_words(window, len(ahead)) if window is not None
                    else _held_words(lock_path, at_once, len(ahead), first=first)
                    if reason == "held"
                    else _why_words(decision, at_once=at_once, own_mib=own_mib))
                said = key
            if now - last_progress >= stall_s:
                raise NotFree(_timeout_words(lock_path, decision, len(ahead), at_once,
                                             stall_s, first=first, window=window),
                              timed_out=True)
            if limit_s is not None and now - started >= limit_s:
                raise NotFree(_timeout_words(lock_path, decision, len(ahead), at_once,
                                             limit_s, word="still busy after",
                                             first=first, window=window),
                              timed_out=True)
            if on_poll is not None:
                again = on_poll(ticket)
                if isinstance(again, Path):
                    ticket, started = again, _monotonic()
                    last_progress, previous_state, in_window, said = started, None, None, None
            _sleep(LINE_POLL_S)
    finally:
        if taken is None:
            leave(lock_path, ticket, ticket_tag)
    if said is not None:
        say(_got_words(taken, _monotonic() - started))
    return taken


def quiet(record: Mapping, now_s: float) -> bool:
    """Whether a holder record's run has written no output for `QUIET_S` at `now_s`: an
    output that is empty or not there counts from when its place was taken (`since`). A
    held command's record names no output, which goes where its caller's does, so nothing
    says it is quiet."""
    if record.get("step") == HOLD_STEP and record.get("output") is None:
        return False
    try:
        seen = os.stat(record["output"])
    except (KeyError, TypeError, OSError):
        seen = None
    if seen is not None and seen.st_size > 0:
        last_s = seen.st_mtime
    else:
        last_s = seconds(record.get("since"))
        if last_s is None:
            return False
    return now_s - last_s >= QUIET_S


def seconds(since: object) -> int | None:
    """The stamp `since` as seconds since the epoch; None for one that doesn't read."""
    try:
        return calendar.timegm(time.strptime(str(since), "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        return None


def age(since: object, now_s: float | None = None) -> str:
    """How long before `now_s` (now, with none) the stamp `since` was, in whole minutes,
    as words."""
    then = seconds(since)
    if then is None:
        return "an unknown time"
    now_s = time.time() if now_s is None else now_s
    return f"{max(int((now_s - then) // 60), 0)} min"


def held_by(found: Mapping | None, pid: int | None) -> str:
    """Who holds the check lock, in words: from its holder record `found`, else the
    `pid` its file holds, else "no one"."""
    if found is not None:
        return (f"pid {found.get('pid')} ({run_name(found)}, for "
                f"{age(found.get('since'))})")
    return f"pid {pid}" if pid else "no one"


__all__ = ["LINE_DIR", "LINE_LOCK", "HOLDER_FILE", "LANE_OWNERS_FILE", "SLOT_FILE", "LINE_POLL_S",
           "TICKET_STALE_S", "QUIET_S", "STALL_S", "REMOVE_RETRY_S", "SAMPLE_S", "PSS", "RSS",
           "PEAKS_FILE", "LAST_START_FILE", "WINDOW_FILE", "PRECHECK_STEP", "HOLD_STEP", "LAST_TICKET",
           "FOR_CLOUD", "TAKES", "TAKES_HERE", "ahead_for_cloud", "takes_here", "tickets_here",
           "rewrite_takes", "share_a_place",
           "PACKAGE_PEAKS_FILE", "Ticket", "line_dir",
           "lane_owners_file", "holder_file", "slot_path", "places", "order", "window_order",
           "line_order", "window_holds",
           "LEVEL_ORDER", "RANK", "ticket_level", "restand", "step_out", "take_again",
           "GAVE_WAY",
           "GIVES_WAY_FOR",
           "GIVE_WAY_MAX",
           "PICTURES",
           "PICTURES_BEHIND",
           "gave_way",
           "gives_way_to",
           "is_pictures",
           "pictures_level",
           "run_left",
           "me", "read_holder", "run_alive",
           "orphan", "inside", "new_tag", "available_mib", "cpu_count", "pressure_now", "load_now",
           "last_start_file", "since_last_start", "window_file", "Window", "window_now", "disk_free_mib",
           "Limits", "Gate", "Held", "run_name", "Need", "StandIn", "STAND_IN", "own_need", "Decision",
           "PASSABLE", "WAITING_ON", "WAITING_SINCE", "held_expect_mib", "growth_mib", "disk_reader", "decide", "Front", "front",
           "memory_words", "workers_words", "pressure_words", "alone_words", "checks_words", "disk_words", "gate_words", "window_words", "Taken",
           "NotFree", "FiguresSaid", "slot", "coordinated_place", "gib",
           "changing", "above_all", "tickets", "away_tickets", "records", "ticket_at", "lane_names",
           "lane_owners", "write_lane_owners", "lane_heads", "own_lanes", "release_lanes",
           "place_away", "restore", "take", "prioritize", "remove", "leave", "remove_dead",
           "write_holder", "update_holder", "name_first", "remove_holder", "holder", "lock_pid",
           "quiet", "system_measure", "Reading", "tree_mib", "tree_parts", "peaks_file", "remember_peak", "expected_mib",
           "package_peaks_file", "remember_parts", "peaks_key", "picked", "estimate_mib", "Sampled",
           "sampling",
           "seconds", "age", "held_by"]
