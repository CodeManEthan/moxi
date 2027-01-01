"""rounds' page: the routes its page server answers, declared as data.

    GET /api/rounds   the board: every open round as lines of its steps and overdue
                      stalls, what waits on the operator and what of it is counted
                      (`counted`), unresolved queue notices, the build events of the
                      last day (`acts`), the builds last acted on and the closed
                      rounds, how long building usually takes in each repo
                      (`usual`), how much a build usually uses in each repo and
                      the range saved for each open build and how each landed build
                      held against its own, for people only and in this route alone
                      (`usual_usage`, `build_usage`, `landed_usage`), what each
                      session and lead works on (`work`),
                      what each started build and unfinished design is doing (`doing`),
                      with the server's `now` and the board's `mark`; `behind` true
                      for the last whole board while a newer one is made, and before
                      the first whole board only `mark` and `reading`, how far it is,
                      and `so_far`, what is read so far: what waits on the operator,
                      what of it is counted, the closed rounds, the queue notices and
                      the rows made so far
    GET /api/feed     what Home's right side reads of the board: its state, the build
                      events of the last day (`acts`), the counted open questions and
                      decisions with their words and times, and how many lines have an
                      open build (`live`), with `now` and the mark's keys as the board
                      route gives them; before the first whole board, those alone
    GET /api/record   `?what=&round=&column=&stage=&id=`: one marker's record, one waiting
                      item's or one round's card, from the last gather; `gone` is true,
                      and `record` null, for a round no longer open or an item no longer
                      waiting; `reading` true, before the first whole board. A
                      question is answered in every state, with the ruling that put it
                      there; a ruling (`what=ruling`) with the newest ruling that
                      replaces it
    GET /api/events   the stream; its one topic, `rounds`, says that the board changed,
                      not what it is: its `mark`, when its files were read (`read_at`)
                      and how far the first reading is (`reading`)
    GET /api/name     `?name=&since=&until=`: the rounds one agent's name leads or
                      builds in, their step, their events from `since` to `until` (left
                      out: to now) and the operator's open questions asked in that span
                      that the name asked or that its rounds hold
    GET /api/agents   the names comms gives as bound, for the To picker; none, with
                      comms' reason, when comms is not installed or can't be read; and
                      whether comms is installed
    GET /api/drop     `?round=&stage=`: what the drop's confirm says of one open build,
                      read now
    POST /api/answers     the tray's drafts sent: a receipt per draft and the messages
    POST /api/drop/build  the operator's drop of one open build: its receipt

The reads write nothing; the two acts are the operator's, at the desk. None is the
gateway's. A path is marked `path` and free text that may hold one is marked `scrub`,
so a later gateway route is a change of flags alone.

`/api/record` answers 200 with `gone` for a round it holds no part of: loopback has no
handler-level 404, and the page says the round is no longer open.

The browser UI shell starts the page server on the first request for rounds' page, and
loopback stops it when it has been idle. Only that server and loopback's export command
import this module, each in a process of its own: nothing in rounds' announcement, API,
CLI or listeners does. rounds' distribution doesn't require ui, which comes with the
`ui` extra, so this module reaches loopback, ui's page-server base, only through
`moxi.modules.load("ui", ...)` and raises `ImportError` when that fails.
"""

from __future__ import annotations

from typing import Any

from moxi import modules

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"rounds' page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback


def _s(mark: str | None = None) -> Any:
    return lb.Out("string", mark=mark, nullable=True)


def _list(items: Any) -> Any:
    return lb.Out("list", items=items)


TEXT = lb.Out("string")
INT = lb.Out("int")
BOOL = lb.Out("bool")
WORDS = _list(TEXT)

#: One step's cell: its state (one of the board's eight), its short word, the count of
#: the operator's items, whether it is settled or where its line is, rounds' own state
#: word for the step, who does it and, when known, that one's name, and when the step
#: last became due (`from_at`) and settled (`done_at`), each null where not known. A
#: null cell is a column the round has no step in.
CELL = lb.Out("table", nullable=True, items={
    "state": TEXT, "word": _s(), "count": lb.Out("int", nullable=True),
    "settled": BOOL, "here": BOOL, "step_state": _s(), "by": _s(), "who": _s(),
    "from_at": _s(), "done_at": _s(),
})

#: A "where it is" phrase: its parts in order, each with its words, short code and
#: weight (`yours`, `bad`, `waits`, `moves` or `quiet`).
PHRASE = _list(lb.Out("table", items={"text": lb.Out("string", mark="scrub"),
                                       "code": TEXT,
                                       "weight": TEXT}))

COLUMN = lb.Out("table", items={"id": TEXT, "label": TEXT, "part": TEXT})

OPTION = lb.Out("table", items={"key": TEXT, "text": lb.Out("string", mark="scrub")})

#: A round's lead, its own or its project's (`from`: `round` or `project`).
LEAD = lb.Out("table", nullable=True, items={"name": TEXT, "from": TEXT})

#: The newest answer prepared for a question: who prepared it with which model, the
#: option it recommends, how sure it is and why, what would flip it, what it read, each
#: option's costs and what it forecloses, who recorded it and when, and whether it is
#: `current` (prepared for the options the question offers now).
PREPARED = lb.Out("table", nullable=True, items={
    "by": _s(), "model": _s(), "recommend": _s(), "sure": _s(), "why": _s("scrub"),
    "flips": _s("scrub"), "read": _list(lb.Out("string", mark="scrub")),
    "options": _list(lb.Out("table", items={"key": TEXT, "text": _s("scrub"),
                                            "costs": _s("scrub"),
                                            "forecloses": _s("scrub")})),
    "actor": _s(), "at": _s(), "current": BOOL,
})

#: The rulings made since an open question was asked that might answer it: how many,
#: and the newest few, each with its holder, its id and its sentence.
SINCE = lb.Out("table", nullable=True, items={
    "count": INT,
    "newest": _list(lb.Out("table", items={"holder": TEXT, "id": TEXT,
                                           "text": _s("scrub")})),
})

#: A mark on an open question: the operator answered it (`answered`), or replied in a
#: way that may answer it, not yet paired (`replied`). The pointer to the operator's
#: words, the words when no message carries them, who was told, and who wrote the mark
#: and when.
MARK = lb.Out("table", nullable=True, items={
    "record": _s("scrub"), "words": _s("scrub"), "told": _s(), "by": _s(), "at": _s(),
})

#: A question or a decision as what waits on the operator gives it. `blocks` is the
#: stages it holds; `blocks_word` is `all` or `none` where the item says that in place of
#: a list; `prepared` is a question's newest prepared answer, null when it has none;
#: `since` an open question's rulings made since it was asked, `replied` a reply of
#: the operator's not yet paired with it, and `see` a question's references. The keys
#: after `at` are present only where the item has them.
ENTRY = lb.Out("table", items={
    "holder": TEXT, "id": TEXT, "text": _s("scrub"), "from": _s("scrub"),
    "blocks": WORDS, "blocks_word": _s(), "state": _s(), "by": _s(), "at": _s(),
    "builder": _s(), "left_as": _s(), "until": _s(), "options": _list(OPTION),
    "moved_from": _s(), "stage": _s(), "weight": _s(),
    "forecloses": lb.Out("bool", nullable=True), "alone": lb.Out("bool", nullable=True),
    "not_put": _s(), "prepared": PREPARED, "since": SINCE, "answered": MARK,
    "replied": MARK, "see": _list(lb.Out("string", mark="scrub")),
})

#: A job for the operator: the round that holds it, its id (`B<n>.W<k>`), its stage and
#: text, the report that asked for it, who wrote that and when.
WAIT = lb.Out("table", items={
    "round": TEXT, "id": TEXT, "stage": _s(), "text": _s("scrub"),
    "report": _s("scrub"), "by": _s(), "at": _s(),
})

#: A switch of the operator's: the round that holds it, its id (`N<n>`), its key or
#: what it is, how it is turned on, who it needs, its stage, the answer on record, the
#: way its step turns it, whether it is due, who recorded it and when, what it waits on
#: (`asks`: `answer` for the operator's on or off, `step` for a due step only the
#: operator does, `mark` for an answered-off install question) and the command that
#: answers it (`once_done`).
SWITCH = lb.Out("table", items={
    "round": TEXT, "id": TEXT, "key": _s(), "what": _s("scrub"), "how": _s("scrub"),
    "needs": _s(), "stage": _s(), "answer": _s(), "step": _s(),
    "due": lb.Out("bool", nullable=True), "by": _s(), "at": _s(), "asks": _s(),
    "once_done": _s("scrub"),
})

#: What a ruling answers: the question's or decision's id and sentence, the key or
#: `accept` or `reject` it chose, and that option's line; null for a ruling that answers
#: none.
ANSWERED = lb.Out("table", nullable=True, items={
    "id": TEXT, "text": _s("scrub"), "chose": _s(), "line": _s("scrub"),
})

#: What waits on the operator, the operator's switches among it. Parked questions are
#: not put to the operator: they are listed apart, in `parked_questions`, and counted in
#: `parked`.
WAITING = lb.Out("table", items={
    "questions": _list(ENTRY), "parked_questions": _list(ENTRY), "decisions": _list(ENTRY),
    "later": _list(lb.Out("table", items={
        "holder": TEXT, "id": TEXT, "text": _s("scrub"), "actions": _list(TEXT),
    })),
    "waits": _list(WAIT), "switches": _list(SWITCH), "parked": INT,
})

#: Where a build was started: the harness and session its commission ran in, its agent
#: (null for the main loop) and whether that is `known`, and when. Null where the
#: commission found no session.
STARTED_IN = lb.Out("table", nullable=True, items={
    "harness": _s(), "session": _s(), "agent": _s(), "known": BOOL, "at": _s(),
})

#: One worker of a build, from its claim: the role, the harness and session the claim
#: found, its agent (null for the main loop, and while not `known`), when it claimed,
#: and how its record `ended` (`why`: `superseded`, `yielded`, `moved` or `build`, and
#: when), null while it is open.
WORKER = lb.Out("table", items={
    "role": TEXT, "harness": _s(), "session": _s(), "agent": _s(), "known": BOOL,
    "at": _s(),
    "ended": lb.Out("table", nullable=True, items={"why": TEXT, "at": _s()}),
})

#: One build of the strip: its round and stage, the line of its commission, whether the
#: round has closed, its act in words and when, the step it is on and that step's state,
#: its builder and branch, its workers, and its stage's steps with their cells.
RECENT = lb.Out("table", items={
    "round": TEXT, "project": TEXT, "stage": TEXT, "build": INT, "closed": BOOL,
    "act_at": _s(),
    "act": lb.Out("string", mark="scrub"), "builder": _s(), "branch": _s(),
    "on": lb.Out("table", items={"step": TEXT, "state": TEXT}),
    "workers": _list(WORKER),
    "steps": WORDS, "cells": _list(CELL),
})

#: One build event of the last day: its round and project, its stage, its line in the
#: round's log (`n`), when it was written, its kind (`build`, or `landing` for what the
#: merge queue did) and the act in words.
ACT = lb.Out("table", items={
    "round": TEXT, "project": TEXT, "stage": TEXT, "n": INT, "at": TEXT, "kind": TEXT,
    "act": lb.Out("string", mark="scrub"),
})

#: A wait of a stage's commission, as `moxi rounds next` gives it: where it comes from
#: (`kind`, null for one rounds gives none), what it waits on (`subject`: a stage, a
#: question, a need or a ruling id, null where it names none), and rounds' own words.
COMMISSION_WAIT = lb.Out("table", items={
    "kind": _s(), "subject": _s(), "reason": lb.Out("string", mark="scrub"),
    "fix": _s("scrub"),
})

#: One stretch of a build's time: its part, a step or a name for what is known
#: (`stretches.UNSURE`), and its two ends, `to_at` null for the one going on.
STRETCH = lb.Out("table", items={"part": TEXT, "from_at": TEXT, "to_at": _s()})

#: A line: its kind, stage, branch and fold, its phrase and cells, and its stage's
#: current build's workers, newest first, and where that build was started; its stage's
#: open build's `building`, when its builder started and when it was handed over, each
#: null where no record shows it, the whole null with no open build; and of its
#: stage the repo, the stages it waits for (`after`), the builds of other rounds it
#: needs, each with how it reads (`finished`, `waiting` or `gone`), the child round it
#: stands for and what its commission waits for (`waits`, empty once it has
#: a build). A line with no stage has no repo, round, after, needs or waits. Its
#: `times` are its stage's newest build's stretches, oldest first, empty with none.
LINE = lb.Out("table", items={
    "kind": TEXT, "stage": _s(), "branch": _s(), "fold": _s(), "phrase": PHRASE,
    "cells": _list(CELL), "workers": _list(WORKER), "started_in": STARTED_IN,
    "repo": _s(), "round": _s(), "after": WORDS,
    "needs": _list(lb.Out("table", items={"need": TEXT, "state": TEXT})),
    "waits": _list(COMMISSION_WAIT),
    "building": lb.Out("table", nullable=True, items={"started_at": _s(),
                                                      "handed_over_at": _s()}),
    "times": _list(STRETCH),
})

FOLDS = lb.Out("table", items={
    "more": INT, "landed": INT,
    "not_started": lb.Out("table", items={"n": INT, "ready": INT, "held": INT,
                                          "child": INT}),
})

#: One open round: what its show says of it, its lead, the step `next` reads for it and the
#: rounds listing's counts, its group, phrase, how many of the operator's items it holds,
#: its newest event, a short hash of the whole (`rev`), its lines and its folds,
#: where its newest build was started, when it opened (`opened_at`) and its frozen
#: versions, oldest first, each with its number and when it was frozen; its `spans`,
#: the design's, then each ask's by when it began, each with what it is of (`design`,
#: `question` or `decision`), its id (null for the design), its two ends (`to_at` null
#: while it goes on) and the stages it holds up (`["all"]` for every one).
ROUND = lb.Out("table", items={
    "name": TEXT, "project": TEXT, "slug": TEXT, "description": _s("scrub"),
    "flow": _s(), "standing": _s(), "version": lb.Out("int", nullable=True),
    "step": lb.Out("table", nullable=True, items={"step": TEXT, "stage": _s(),
                                                  "state": TEXT}),
    "counts": lb.Out("table", items={"open": lb.Out("int", nullable=True),
                                     "parked": lb.Out("int", nullable=True)}),
    "on_hold": _list(lb.Out("table", items={"stage": TEXT, "whose": TEXT, "record": _s(),
                                            "by": _s(), "at": _s(), "said": TEXT})),
    "stalls": _list(lb.Out("table", items={"name": TEXT, "scope": TEXT, "step": TEXT,
                                             "since": _s(), "delivery": _list(
                                                 lb.Out("table", items={
                                                     "to": _s(), "delivery": TEXT,
                                                     "owner": BOOL, "why": _s("scrub"),
                                                     "message_id": _s()}))})),
    "lead": LEAD, "group": TEXT, "phrase": PHRASE, "mine": INT, "last_at": _s(), "rev": TEXT,
    "lines": _list(LINE), "folds": FOLDS, "started_in": STARTED_IN,
    "opened_at": _s(), "versions": _list(lb.Out("table", items={"n": INT, "at": _s()})),
    "spans": _list(lb.Out("table", items={"part": TEXT, "id": _s(), "from_at": _s(),
                                          "to_at": _s(), "blocks": WORDS})),
})

#: An ended round: its name, project and flow, when and how it ended, and its bar's
#: ends: when it opened and its last landing, or its end where nothing landed.
CLOSED = lb.Out("table", items={"name": TEXT, "project": TEXT, "flow": _s(),
                                "ended_at": _s(), "how": _s(), "from_at": _s(),
                                "to_at": _s()})

UNREADABLE = lb.Out("table", items={"name": TEXT, "reason": lb.Out("string", mark="scrub"),
                                    "fix": _s("scrub")})

UNRESOLVED_NOTICE = lb.Out("table", items={
    "repo": TEXT, "line": INT, "key": TEXT, "to": _s(), "about": _s("scrub"),
    "delivery": TEXT, "owner": BOOL, "why": _s("scrub"), "at": _s(),
    "text": _s("scrub"),
})

#: How long building usually takes in one repo: the range's ends in whole seconds, each
#: null until `builds`, the number of build times it is made from, reaches `needed`,
#: unless `guess` is true: then they hold the guess for a small project with too few.
USUAL = lb.Out("table", items={
    "low_s": lb.Out("int", nullable=True), "high_s": lb.Out("int", nullable=True),
    "builds": INT, "needed": INT, "guess": BOOL,
})

#: What the summary of what waits on the operator counts (`listing.counted_rows`): each
#: question and each decision put to the operator, by its holder and id, in the
#: listing's order, and how many jobs, put-off items and switches. Their words are
#: under `waiting`.
COUNTED = lb.Out("table", items={
    "questions": _list(lb.Out("table", items={"holder": TEXT, "id": TEXT})),
    "decisions": _list(lb.Out("table", items={"holder": TEXT, "id": TEXT})),
    "jobs": INT, "later": INT, "switches": INT,
})

#: What a session or a lead works on (`session_work`): its key, a session's claim
#: `<harness>/<session id>` or a lead's `@<name>`, its line, and the round, the step
#: (`column`) and the stage it is about, each null where it doesn't apply.
WORK = lb.Out("table", items={
    "key": TEXT, "text": TEXT, "round": _s(), "column": _s(), "stage": _s(),
})

#: What a started build or an unfinished design is doing now (`right_now`): its round and
#: stage, null for a design; the one place it stands in, `running`, `parked`, `ask` or
#: `stuck`; its step (`stretches.STEPS`) and since when; when something last happened to
#: it; what last sent it back, `check` or `merge`, while it is to be fixed or being
#: fixed; and the questions that stop its step.
DOING = lb.Out("table", items={
    "round": TEXT, "stage": _s(), "place": TEXT, "step": TEXT, "since_at": TEXT,
    "last_at": TEXT, "failed": _s(), "held_by": WORDS,
})

#: How long a build usually takes, from the newest landed builds: how many it is made
#: from and how many a value needs, the middle of their times (`took_s`) and of each
#: part in the order of its steps, with how many builds went through it; a value is
#: null below `needed`.
USUAL_PARTS = lb.Out("table", items={
    "builds": INT, "needed": INT, "took_s": lb.Out("int", nullable=True),
    "parts": _list(lb.Out("table", items={"part": TEXT, "s": lb.Out("int", nullable=True),
                                          "builds": INT})),
})

#: A usual usage range as the page shows it, for people only: its words, in points of
#: each account's week or a reason, and their longer form, what it rests on and what it
#: leaves out (`title`); never usage's internal size.
USAGE = lb.Out("table", items={"text": TEXT, "title": TEXT})

#: The board, as the route carries it. `state` is `up`, or `error` when the
#: reads every row needs failed, with the failure whole in `detail`. `usual` holds each
#: repo's usual building time by its key, `usual_parts` a build's and its parts' by
#: project and for all together, `usual_usage` each repo's usual usage as it stands
#: today by its key, `build_usage` the range saved for each open build by its group
#: (`<round>:<stage>`), and `landed_usage` how each landed build among the `recent` ones
#: held against the range saved for it, by `<round>:<stage>:<line>`, `line` its `build`;
#: `counted`, `work` and `doing` are empty, and the three usages too, in state `error`.
BOARD = {
    "today": TEXT, "home": _s("path"), "read_at": TEXT, "state": TEXT,
    "detail": _s("scrub"), "columns": _list(COLUMN), "waiting": WAITING,
    "counted": COUNTED,
    "acts": _list(ACT),
    "recent": _list(RECENT), "rounds": _list(ROUND), "closed": _list(CLOSED),
    "unreadable": _list(UNREADABLE), "notices": _list(UNRESOLVED_NOTICE),
    "work": _list(WORK), "doing": _list(DOING),
    "usual": lb.Out("table", items=USUAL),
    "usual_parts": lb.Out("table", items={
        "all": USUAL_PARTS, "by_project": lb.Out("table", items=USUAL_PARTS)}),
    "usual_usage": lb.Out("table", items=USAGE),
    "build_usage": lb.Out("table", items=USAGE),
    "landed_usage": lb.Out("table", items=USAGE),
}

#: How far the first reading is: the open rounds read and how many there are.
READING = lb.Out("table", nullable=True, items={"done": INT, "of": INT})

#: What the first reading has read so far, while no board is whole: what every row
#: shares, whole (the day, what waits on the operator and what of it is counted, the
#: closed rounds and the queue notices), and the rows made so far with their columns.
SO_FAR = lb.Out("table", items={
    "today": TEXT, "columns": _list(COLUMN), "waiting": WAITING, "counted": COUNTED,
    "closed": _list(CLOSED), "notices": _list(UNRESOLVED_NOTICE),
    "rounds": _list(ROUND)})

#: What the board route adds to the board: its mark (`<start>.<n>`, `n` counting the
#: boards that differ), whether it is the last whole board while a newer one is made,
#: and how far the first reading is. Before the first whole board the route gives these
#: and `now` alone, with `so_far` once what every row shares is read.
MARKED = {"mark": TEXT, "behind": BOOL, "reading": READING, "so_far": SO_FAR}

#: The topic: the board's mark, when its files were last read, and how far the first
#: reading is.
TOPIC = {"mark": TEXT, "read_at": _s(), "reading": READING}

EVENT = lb.Out("table", items={"n": lb.Out("int", nullable=True), "at": _s(), "by": _s(),
                               "type": _s(), "words": _s(), "of": _s("scrub")})

FINDINGS = lb.Out("table", items={"blocker": INT, "major": INT, "minor": INT,
                                  "note": INT})

#: A ruling as a record gives it: its sentence, its pointer, who recorded it and when,
#: the operator's words kept with it (`said`), and what it answers.
RULING = lb.Out("table", nullable=True, items={
    "id": TEXT, "text": _s("scrub"), "record": _s("scrub"), "actor": _s(), "at": _s(),
    "said": _s("scrub"), "answers": ANSWERED})

#: A step's record: its head (round, column, stage, the cell's state and word) and each
#: section, empty or null when it has nothing. Keys of a card and of a waiting item's
#: record follow; a record holds only its own kind's.
RECORD = lb.Out("table", nullable=True, items={
    # a step's record
    "round": TEXT, "column": TEXT, "stage": _s(), "state": _s(), "word": _s(),
    "next": lb.Out("table", nullable=True, items={
        "state": TEXT, "by": _s(), "who": _s(),
        "waits": _list(lb.Out("table", items={"reason": lb.Out("string", mark="scrub"),
                                              "fix": _s("scrub")})),
        "then": _list(lb.Out("string", mark="scrub")),
        "reads": _list(lb.Out("string", mark="scrub")), "write": _s("scrub"),
        "questions": WORDS}),
    "facts": _list(lb.Out("table", items={"key": TEXT,
                                          "value": lb.Out("string", mark="scrub")})),
    "verdicts": _list(lb.Out("table", items={
        "version": lb.Out("int", nullable=True), "verdict": _s(), "pass": _s(),
        "at": _s(), "by": _s(), "model": _s(), "report": _s("scrub"),
        "findings": FINDINGS, "open": lb.Out("int", nullable=True)})),
    "findings": lb.Out("table", nullable=True, items={
        "open": _list(lb.Out("table", items={
            "id": TEXT, "severity": _s(), "state": _s(), "text": _s("scrub"),
            "step": _s(), "raised": lb.Out("int", nullable=True),
            "set_by": lb.Out("int", nullable=True)})),
        "rest": INT}),
    "ci": lb.Out("table", nullable=True, items={
        "commit": _s(), "at": _s(), "reading": _s(),
        "jobs": _list(lb.Out("table", items={"name": _s(), "reading": _s(), "url": _s(),
                                             "workflow": _s()}))}),
    "runs": _list(lb.Out("table", items={
        "step": _s(), "exit_code": lb.Out("int", nullable=True),
        "duration_s": lb.Out("float", nullable=True), "commit": _s(), "at": _s(),
        "output": _s("path"), "lane": _s()})),
    "drift": lb.Out("table", nullable=True, items={
        "why": _s("scrub"), "owed": BOOL, "moved": lb.Out("int", nullable=True),
        "meeting": _list(lb.Out("string", mark="path")),
        "shared": _list(lb.Out("string", mark="path")),
        "ignored": _list(lb.Out("string", mark="path"))}),
    "gates": lb.Out("table", nullable=True, items={
        "unmet": _list(lb.Out("table", items={"number": lb.Out("int", nullable=True),
                                              "reason": lb.Out("string", mark="scrub"),
                                              "fix": _s("scrub")})),
        "actions": _list(lb.Out("table", items={"id": TEXT, "kind": _s(), "state": _s(),
                                                "landing": _s(), "n": INT, "at": _s()}))}),
    "decisions": lb.Out("table", nullable=True, items={"n": INT, "majors": INT,
                                                       "unruled": INT}),
    "items": WORDS,
    "settled": _list(lb.Out("table", items={"id": TEXT, "text": _s("scrub"),
                                            "chose": _s(), "ruling": _s("scrub")})),
    "close": _list(lb.Out("string", mark="scrub")),
    "fixes": _list(lb.Out("table", items={"id": TEXT, "since": _s()})),
    "events": _list(EVENT),
    # a stage's step: its build's workers and where it was started
    "workers": _list(WORKER), "started_in": STARTED_IN,
    "rev": _s(),
    # a round's card
    "name": TEXT, "project": TEXT, "lead": LEAD, "description": _s("scrub"), "flow": _s(),
    "opened": _s(), "standing": _s(),
    "stages": lb.Out("table", items={"finished": INT, "building": INT,
                                     "not_started": INT}),
    # what the finishes of its builds left behind, counted
    "kept": INT,
    "rulings": INT,
    "newest_rulings": _list(lb.Out("table", items={"id": TEXT, "text": _s("scrub"),
                                                   "at": _s(), "said": _s("scrub"),
                                                   "answers": ANSWERED})),
    "phrase": PHRASE,
    "ended": lb.Out("table", nullable=True, items={"how": _s(), "at": _s()}),
    "ends": _list(lb.Out("table", items={"stage": TEXT, "how": TEXT})),
    # a waiting item's record: the item as what waits on the operator has it, the command
    # that records an answer today, and a question's passage; a question's record is
    # answered in every state, with the ruling that put it there (`ruling`, null when
    # none did)
    "what": TEXT,
    "item": lb.Out("table", items={
        **ENTRY.items, **WAIT.items, **SWITCH.items, "project": _s(),
        "ruling": _s("scrub"),
        "chose": _s(), "holder": _s(), "round": _s(), "id": TEXT}),
    "answer": lb.Out("string", mark="scrub"),
    "passage": _s("scrub"),
    "ruling": RULING,
    # a ruling's record, read from its log: the log that holds it (`holder`), the ruling
    # (`ruling`), and the newest ruling that replaces it
    # (`replaced_by`, null while none has)
    "holder": TEXT,
    "replaced_by": RULING,
})

#: The longest value the record route's query takes, in characters.
QUERY_MAX = 200

#: What one act did: the draft it answers, its state (`recorded`,
#: `recorded-not-told`, `sent`, `refused` or `kept`), why it was refused or kept (or,
#: for a correction sent with no command, how it can still count), what
#: rounds holds after it, the message that told of it, the question words marked
#: answered and why nobody was told of it, and for a drop what the drop removed and
#: kept.
RECEIPT = lb.Out("table", items={
    "act": TEXT, "tell": _s(), "holder": TEXT, "item": TEXT, "kind": TEXT, "state": TEXT,
    "reason": _s("scrub"), "fix": _s("scrub"), "busy": BOOL, "to": _s(),
    "record": _s(), "at": _s(),
    "ruling": lb.Out("table", nullable=True, items={"id": _s(), "text": _s("scrub")}),
    "already": BOOL, "done": _s(), "closed": BOOL, "dropped": _s(),
    "again": BOOL, "repeat": BOOL, "left": lb.Out("int", nullable=True), "freed": WORDS,
    "message": lb.Out("table", nullable=True, items={"to": _s(), "at": _s(), "id": _s(),
                                                     "delivery": _s()}),
    "not_told": _s("scrub"), "command": _s("scrub"), "answered": _s(),
    "nobody": _s("scrub"),
    "branch": _s(), "tip": _s(), "removed": _list(lb.Out("string", mark="path")),
    "kept": _list(lb.Out("table", items={"path": lb.Out("string", mark="path"),
                                         "why": _s("scrub")})),
    "refs": _list(lb.Out("string", mark="scrub")),
    "unscanned": _list(lb.Out("string", mark="scrub"))})

#: One message a send made, or comms' refusal of it.
MESSAGE = lb.Out("table", items={"to": TEXT, "at": _s(), "id": _s(), "delivery": _s(),
                                 "refused": _s("scrub")})

#: What the drop's confirm says of one open build.
DROP_FACTS = {
    "round": TEXT, "stage": TEXT, "open": BOOL, "reason": _s("scrub"), "branch": _s(),
    "builder": _s(), "at": _s(), "tip": _s(),
    "folders": _list(lb.Out("table", items={"kind": TEXT, "path": lb.Out("string",
                                                                         mark="path"),
                                            "goes": BOOL, "why": _s("scrub")})),
    "refs": _list(lb.Out("string", mark="scrub")),
}

#: One round an agent's name is on: whether the name leads it, the stages whose build
#: the name holds, the step it is at (null once it has ended) and how and when it ended.
NAMED_ROUND = lb.Out("table", items={
    "round": TEXT, "project": TEXT, "leads": BOOL, "stages": WORDS,
    "step": lb.Out("table", nullable=True, items={"step": _s("scrub"), "stage": _s(),
                                                  "state": _s("scrub")}),
    "ended": lb.Out("table", nullable=True, items={"how": _s(), "at": _s()}),
})

#: One event of such a round in the span: its round, stage and step, its line in the
#: log, when, and what it did in words.
NAMED_EVENT = lb.Out("table", items={
    "round": TEXT, "stage": _s(), "step": _s(), "n": lb.Out("int", nullable=True),
    "at": _s(), "words": lb.Out("string", mark="scrub"),
})

#: The name read's answer: the name and span asked, the rounds the name is on, their
#: events in the span (the newest, oldest first, with `older` counting those left
#: out) and the operator's open questions asked in the span that are the name's.
#: `state` is `up`, or `error` with the failure in `detail` and nothing listed.
NAMED = {
    "name": TEXT, "since": TEXT, "until": _s(), "state": TEXT, "detail": _s("scrub"),
    "rounds": _list(NAMED_ROUND), "events": _list(NAMED_EVENT), "older": INT,
    "questions": _list(ENTRY),
}

#: The name read's query: a name as comms qualifies it (`name@scope`, bare for a
#: global name), and the span, `since` to `until` (left out: to now), each an ISO time,
#: read as UTC when it names no zone.
NAMED_QUERY = {"name": lb.Field("string", max=QUERY_MAX),
               "since": lb.Field("string", max=QUERY_MAX),
               "until": lb.Field("string", required=False, max=QUERY_MAX)}

#: The most drafts one send carries.
DRAFTS_MAX = 200
#: The longest words one draft carries, in characters.
DRAFT_TEXT_MAX = 20000


def _drafts(*, required: bool = True, max_chars: int = QUERY_MAX) -> Any:
    return lb.Field("list", required=required, max=DRAFTS_MAX,
                    items=lb.Field("string", max=max_chars))


#: The answers route's body: the drafts as lists of one length, a draft per place (an
#: empty string for none), and the To choice, `each` or one agent's name.
ANSWERS_BODY = {
    "act": _drafts(), "holder": _drafts(), "item": _drafts(),
    "kind": _drafts(), "chose": _drafts(required=False),
    "text": _drafts(required=False, max_chars=DRAFT_TEXT_MAX),
    "tell": _drafts(required=False),
    "ruling": _drafts(required=False),
    "to": lb.Field("string", max=QUERY_MAX),
}


#: An open question or a decision the summary counts, as the feed route gives it: its
#: holder and id, its text and when it was asked or raised.
FEED_ENTRY = lb.Out("table", items={
    "holder": TEXT, "id": TEXT, "text": _s("scrub"), "at": _s(),
})

#: What the feed route gives of the board: its state, the day's build events (`acts`),
#: the counted open questions and decisions, and how many lines have an open build
#: (`live`). Before the first whole board only `now` and the mark's keys.
FEED = {
    "read_at": TEXT, "state": TEXT, "acts": _list(ACT),
    "questions": _list(FEED_ENTRY), "decisions": _list(FEED_ENTRY), "live": INT,
}

#: The record route's query: what the record is of (`step`, `card`, `question`,
#: `decision`, `wait`, `ruling` or `switch`), the round (`<project>/<slug>`, or the project alone
#: for a project-level item), and the column and stage of a step or the id of an item.
#: The handler checks which of these `what` needs.
RECORD_QUERY = {key: lb.Field("string", required=False, max=QUERY_MAX)
                for key in ("what", "round", "column", "stage", "id")}

PAGE = lb.Page(
    routes=(
        lb.Route("/api/rounds", "read", "moxi_rounds.pagehandlers:rounds",
                 returns={"now": lb.Out("float"), **BOARD, **MARKED}),
        lb.Route("/api/feed", "read", "moxi_rounds.pagehandlers:feed",
                 returns={"now": lb.Out("float"), **FEED, **MARKED}),
        lb.Route("/api/record", "read", "moxi_rounds.pagehandlers:record",
                 query=RECORD_QUERY, returns={"gone": BOOL, "reading": BOOL, "record": RECORD}),
        lb.Route("/api/events", "read", "moxi_rounds.pagehandlers:events", stream=True,
                 topics={"rounds": lb.Out("table", items=TOPIC)}),
        lb.Route("/api/name", "read", "moxi_rounds.pagehandlers:name",
                 query=NAMED_QUERY, returns=NAMED),
        lb.Route("/api/agents", "read", "moxi_rounds.pagehandlers:agents",
                 returns={"agents": WORDS, "reason": _s("scrub"), "comms": BOOL}),
        lb.Route("/api/drop", "read", "moxi_rounds.pagehandlers:drop_confirm",
                 query={key: lb.Field("string", max=QUERY_MAX) for key in ("round", "stage")},
                 returns=DROP_FACTS),
        lb.Route("/api/answers", "act", "moxi_rounds.pagehandlers:answers",
                 body=ANSWERS_BODY, body_cap=1024 * 1024,
                 returns={"receipts": _list(RECEIPT), "messages": _list(MESSAGE)}),
        lb.Route("/api/drop/build", "act", "moxi_rounds.pagehandlers:drop",
                 body={key: lb.Field("string", max=QUERY_MAX)
                       for key in ("round", "stage", "act")},
                 returns=RECEIPT.items),
    ),
    assets="web",
)

__all__ = ["ACT", "ANSWERS_BODY", "BOARD", "CELL", "DRAFTS_MAX", "DRAFT_TEXT_MAX",
           "DROP_FACTS", "FEED", "FEED_ENTRY", "MARKED", "MESSAGE", "NAMED", "NAMED_QUERY",
           "PAGE", "QUERY_MAX", "READING", "RECEIPT", "RECORD", "RECORD_QUERY", "SO_FAR", "TOPIC"]
