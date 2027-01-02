"""The events a log holds: each type's name and the fields it carries.

A log line is one JSON object. Five keys are on every line, the envelope: `v` (the format,
`VERSION`), `n` (the line's number, from 1), `at` (when, UTC to the second), `actor` (who
ran the verb) and `type`. The rest are the type's own fields, listed in `TYPES`.

`check(name, fields)` is what an append runs first: it refuses a type that is not in
`TYPES`, a field the type does not list, a field named like an envelope key, and a missing
required field. It looks at no value. A reader does not run it: a line that parses and
numbers in order is an event whatever its type, so a log written by a later version, or
on another machine, is still read.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

#: The log format this code writes and reads.
VERSION = 1
#: The keys every line holds, in the order they are written.
ENVELOPE = ("v", "n", "at", "actor", "type")


@dataclass(frozen=True)
class EventType:
    """One type of event: its `name`, the `fields` it may carry and the ones among them it
    always carries, `required`."""

    name: str
    fields: tuple[str, ...]
    required: tuple[str, ...] = ()


def _types(*types: EventType) -> dict[str, EventType]:
    return {one.name: one for one in types}


#: Every event type, by name.
TYPES = _types(
    # A round begins: what it is for, the flow it follows with that flow's steps as they
    # stood then, the round it is a child of, the register entries it starts from, the
    # pointer to the operator's go, the agent who leads it (`lead`), for a round whose
    # flow has no design step the checklist marks it was opened with (`marked`), and
    # `ruling_search`, true where its design's trace check asks for the ruling search;
    # a round opened without it is never held for one.
    # `small_fixes` lists the projects whose setting was "grouped" at the opening,
    # `fix_group` the names of the small fixes of a group's round, and `broken` (use,
    # data or landings) with `proof`, a pointer, what an opening past the small fixes'
    # list says is broken now, or `asked`, the pointer to where the person asked to
    # have it now; each written only then. An idea's opening holds `idea`, true, and
    # whose idea it is (`whose`, `person` or `agent`); its flow and steps are the
    # project's as they stood then, a stand-in until its go.
    EventType("round.opened",
              ("description", "flow", "steps", "parent", "inherits", "record", "lead",
               "marked", "ruling_search",
               "small_fixes", "fix_group", "broken", "proof", "asked", "idea", "whose",
               "for_round"),
              required=("description", "flow", "steps")),
    # One visit to an idea: the person's words (`said`) and the pointer to where they
    # were said (`record`), `typed` when the words were not read from a message, what
    # the agent asked when the idea is its own (`asked`), how far the talk got
    # (`so_far`) and the next thing to settle (`next`). The newest stands; the older
    # ones stay in the log.
    EventType("idea.noted", ("said", "record", "typed", "asked", "so_far", "next"),
              required=("said", "record")),
    # An idea put off: the date it comes back (`until`), with the person's words.
    EventType("idea.later", ("until", "said", "record", "typed"),
              required=("until", "said", "record")),
    # An idea taken into this round or idea: the source `idea`, the pointer `record`,
    # the taken-in idea's `description`, and any `said` words (`typed` as on a note).
    EventType("idea.taken_in", ("idea", "record", "description", "said", "typed"),
              required=("idea", "record")),
    # The go of an idea: the person's words and their pointer, `typed` as on a note,
    # the id of the ruling that records it (`ruling`), the flow and its steps as the
    # project has them at that moment, `parent` when the idea was opened `--for` an
    # open round, and what the gates left out at the idea took:
    # the checklist marks (`marked`), and as an opening records them, `small_fixes`,
    # `broken` with `proof`, or `asked`. `session` and `identity` name the caller,
    # and `chat` names the connector chat when the go came through it.
    EventType("round.started",
              ("said", "record", "typed", "ruling", "flow", "steps", "parent", "marked",
               "small_fixes", "broken", "proof", "asked", "session", "identity", "chat"),
              required=("said", "record", "flow", "steps")),
    # One asking for a worker after a go: the step, the try's number, how it was asked
    # (`queue`, `here` or `none`), the queue's job, and what the person said when a
    # second go asked.
    EventType("go.tried", ("step", "number", "how", "job", "said"),
              required=("step", "number", "how")),
    # What the look after a go told: `what` (`started`, `late` or `stuck`), to whom
    # (`to`), and the message.
    EventType("go.told", ("what", "to", "message"), required=("what",)),
    # The round's own lead was set or changed: the new name (`lead`) and the round's
    # own lead before, None when it had none (`was`). A lead is a record the leads
    # keep, not the operator's ruling, so it carries no pointer.
    EventType("lead.changed", ("lead", "was"), required=("lead",)),
    # The round's finished line, the sentence that tells the operator what they can use
    # once its work has landed and is installed: the `line` (none with `missing`), who
    # gave it (`by`) and where from (`source`: commission, finished, design or
    # backfill), the design `version` it was read from, and a backfill's `record`.
    # `missing`, with `self_start` where the self-start commissioned, records a first
    # commission that went ahead with none.
    EventType("finished.line", ("line", "by", "source", "version", "record", "missing",
                                "self_start"),
              required=("by",)),
    # The one request for the round's missing finished line went out, to the names
    # `to` (its lead and the queue keeper, each once).
    EventType("finished.asked", ("to",), required=("to",)),
    # In a project's own log, its first use of the list of finished lines: the slugs of
    # the rounds ready then (`historical`), which are not announced.
    EventType("finished.began", ("historical",), required=("historical",)),
    # The round moved to another flow: the name it had, the new name and its steps, and
    # who moved it. The operator's move is a ruling, and that ruling's own event
    # holds the same three. `marked`, the checklist marks a round was opened with, says
    # the move is the step-up those marks made at the opening; `by` still says who.
    EventType("flow.changed", ("was", "flow", "steps", "by", "marked")),
    # The round was marked, after its opening, as a fix for something broken now:
    # `broken` (use, data or landings) and `proof`, a pointer to what shows it.
    EventType("round.broken", ("broken", "proof"), required=("broken", "proof")),
    # A design version was frozen: its number and digest, whether only records changed
    # and the pointer that says so, the trace result, what the design's block declared
    # (`declared`), what of that was new to the record and is added by this event
    # (`added`), what the block took away, which waits for a verdict or a ruling
    # (`pending`), and each ruling search of the block as the freezing ran it, with
    # its hits (`searches`). `declared` holds the block's `exists_at` and `exists` rows,
    # and a question's `rebuilds`, each only where the block gives it.
    EventType("design.frozen",
              ("version", "digest", "records_only", "record", "trace", "declared",
               "added", "pending", "searches"),
              required=("version", "digest")),
    # A report's verdict: what kind of report and pass, the verdict word, what it read
    # (a design version, a stage with its head and merge-base, or for a majors report
    # the `stages` it covers), the step it is for (a report step of the user's own, or
    # `render`), the model and author, the report file and its digest, and what its block
    # listed, a render report's findings with their `page` and `before`. A design report's verdict that finds its version publishable is also the
    # whole of what it applies: `applied` lists what that version's block took away
    # and this event takes out of the record (for a hold, `gone` are the stages taken
    # off it and `blocks` the hold that leaves), and `not_applied` the ones it leaves,
    # each with `why`. `flags` are what is noted of
    # the report and refuses nothing. A build report's `switches` are its `[[switch]]`
    # rows, each `{id, key, what, how, needs}` and the lead's `pick` where given. A build or retro report's `done_when` is
    # its answer to the stage's or the round's done-when line, `{answer, ran, saw}` with
    # `until` and the waiting item's `wait` id for an answer that waits. A design
    # report's `exists` is its word that the code was searched for what the design
    # adds, and a finding of one may carry `missed`, the existing feature the design's
    # `[[exists]]` rows missed. `launch` is the launcher's request id of the run that
    # recorded it, set only when recorded inside a launch. A render report's `set` is the
    # mark of the set its judge read, written only when the report names one. A build
    # report's `looks` are its `[[look]]` entries, each `{page, saw}`, written only when
    # it lists one.
    EventType("verdict.recorded",
              ("kind", "pass", "verdict", "design", "stage", "stages", "head",
               "merge_base", "step", "model", "by", "report", "sha256", "findings",
               "waits", "decisions", "switches", "applied", "not_applied", "flags",
               "done_when", "exists", "launch", "set", "looks")),
    # A question was put: its id, sentence, origin and what it holds up, its state, and
    # who asked it and when, which outlive a move to another log. `record` is the
    # operator's pointer when the question is the operator's own; it is then the origin too.
    # `options` are the choices it offers, each key with its one line. A question
    # brought here from another log also says the record it was there (`moved_from`),
    # what it held up in the round it left (`held`), what a parked one waits for
    # (`until`), the keys that were `retired` from it and every answer `prepared` for
    # it, each with who recorded it there and when. It also keeps a mark that the
    # operator answered it (`answered`) or replied in a way that may answer it
    # (`replied`), and the pointers to the messages that put it (`put`). A question
    # that came up in a build names that build's `builder`, whom the asker asked it for.
    # `see` lists its references, pointers to what bears on it. `tags` are its index
    # words, which an answer or a pick of it takes; written only when it has some.
    # `about` says what one kind of question asks, so a later write can find it: a
    # finish's question for a repo key's render command carries
    # `render.command:<key>`.
    EventType("question.asked",
              ("id", "text", "from", "blocks", "state", "asked_by", "asked_at", "record",
               "options", "prepared", "until", "retired", "moved_from", "held",
               "builder", "answered", "replied", "put", "see", "tags", "about"),
              required=("id", "text", "from", "blocks", "state", "asked_by", "asked_at")),
    # A question changed by something that is no ruling: its state or what it holds
    # up, with who changed it and the operator's pointer when the change needs one;
    # `options` added, each key with its one line, and the keys `retired`; an answer
    # `prepared` for it, the keys of its block less `kind` and `question`; the record
    # it became in another log when it was moved there (`moved_to`); the references
    # it gained (`see`), each a pointer it did not have. A ruling of a question writes none of these: its own event says
    # what the question becomes.
    EventType("question.changed",
              ("id", "state", "blocks", "until", "by", "record", "options",
               "retired", "prepared", "moved_to", "see"),
              required=("id",)),
    # The operator's answer to a question reached it and an agent is to word it: the
    # question's `id`, the pointer to the operator's words (`record`), the `words`
    # themselves when no message carries them, and who was `told` to word it, or None
    # for nobody. The question stays open until the ruling that words it.
    EventType("question.answered", ("id", "record", "words", "told"),
              required=("id", "record")),
    # The operator replied to a message that put several questions, so the reply may
    # answer this one: its `id`, the pointer to the reply (`record`) and who was
    # `told` to pair it. The question stays in the operator's list.
    EventType("question.replied", ("id", "record", "told"), required=("id", "record")),
    # A message put a question to the user: the question's `id`, the pointer to the
    # message (`record`) and, where comms said them, every name the message went to
    # (`to`). The question changes in no other way.
    EventType("question.put", ("id", "record", "to"), required=("id", "record")),
    # A stage joined the plan: its id, the repo and branch it builds on or the child
    # round it stands for, the stages it comes after, the builds of other rounds it
    # needs, its slices, the pages its build's shots always take in (`render_pages`,
    # each `<module>[:<route>]`) and the systems its fix targets (`systems`, each
    # `macos` or `windows`), each of those two written only when it names some; and its
    # done-when line (`done_when`), what outside the package it touches (`touches`) and
    # the command that answers the line (`done_run`), each written only when declared.
    EventType("stage.declared",
              ("id", "repo", "branch", "round", "after", "slices", "why", "render_pages",
               "systems", "needs", "done_when", "touches", "done_run")),
    # A stage changed: it waits for more stages (`after`, the ones added) or needs more
    # builds of other rounds (`needs`, the ones added), which a mark writes. A stage
    # waits for fewer, or leaves the plan, by the operator's ruling or by a verdict that
    # applies it, and each of those is its own event: this one says neither.
    EventType("stage.changed", ("id", "after", "needs"), required=("id",)),
    # What the lead gave ahead for the self-start of a stage: the builder `commission`
    # gets (`builder`), the body of a queued builder's brief (`brief`, its
    # `brief_sha256`, and `harness` as given), and the start kind its build is
    # commissioned with (`kind`), with what it unblocks (`unblocks`), the lead's
    # `reason` and the pointer where that was said (`record`). Each event holds the whole
    # of it, so the newest for a stage is what stands; one with all of it empty takes it
    # back. The four of the kind are written only while a kind stands, each of the
    # other three only when given.
    EventType("stage.start_set",
              ("stage", "builder", "brief", "brief_sha256", "harness", "kind", "unblocks",
               "reason", "record"),
              required=("stage",)),
    # Work waits on purpose, or does so no longer: the `state` the mark gives it (`held`
    # or `released`) and the pointer to the ruling that says so (`record`). In a round's
    # log it names the `stage` it marks; in a project's it names none, and is of every
    # stage of the project. The newest of a stage, or of a project, is what stands.
    EventType("hold.marked", ("stage", "state", "record"), required=("state", "record")),
    # Work is parked, or released: the mark that replaces `hold.marked`, read the same
    # way (`parked` as `held`). The `state` it gives (`parked` or `released`), and why:
    # the pointer to where that was said (`record`), the reason in words (`reason`), or
    # both. In a round's log it names the `stage`; in a project's it names none.
    EventType("stage.parked", ("stage", "state", "record", "reason"), required=("state",)),
    # The small fixes' list, in a project's log: a fix put on it with its `name`,
    # `packages`, `files`, `text`, the pointer `see` and the build it comes `after`;
    # a group's claim of fixes, with the group's round, its `packages`, `branch` and the
    # `names` in it; a fix of a group sent `back` to wait, with the group's round and the
    # `reason`; and a waiting fix taken `off`, with the `reason`.
    EventType("fix.added", ("name", "packages", "files", "text", "see", "after"),
              required=("name", "packages", "files", "text")),
    EventType("fix.back", ("name", "round", "reason"), required=("name", "reason")),
    EventType("fix.grouped", ("round", "packages", "branch", "names"),
              required=("round", "packages", "branch", "names")),
    EventType("fix.off", ("name", "reason"), required=("name", "reason")),
    # The put-off list, in a project's log (`later.py`): an item put on it, with its
    # `id`, what is put off (`text`), what it waits for (`until`), the `round` it came
    # from, its `owner` if one was named, the `machine` it was written on, the
    # pointer to where the user asked for the work (`record`), and either the `stage`
    # to start (`<project>/<slug>:B<n>`) or the `landed_stage` that left a reminder.
    EventType("later.added", ("id", "text", "until", "round", "owner", "machine", "record",
                             "stage", "landed_stage"),
              required=("id", "text", "until", "machine")),
    # A wait of an item can't be read (`read` false), or can again (`read` true), with
    # the `reason`.
    EventType("later.unread", ("id", "wait", "read", "reason"),
              required=("id", "wait", "read")),
    # An item became due: `why` (`come`, `never`, `unread` or `landed`) and the `reason`.
    EventType("later.due", ("id", "why", "reason"), required=("id", "why")),
    # A machine that did not write an item took it over to send its message, and when
    # it first saw the item due (`seen_at`).
    EventType("later.taken", ("id", "machine", "seen_at"), required=("id", "machine")),
    # A message about to go: comms' `key`, the recipient `to`, the `items` in it, each
    # `{id, told}`, the `text`, whether it says it may be a repeat (`again`), and the
    # `machine` that sends it.
    EventType("later.telling", ("key", "to", "items", "text", "again", "machine"),
              required=("key", "to", "items", "text", "machine")),
    # How the send of `key` ended, in comms' words (`outcome`), whether its items go to
    # the next name (`passes`), and what comms said with it (`detail`).
    EventType("later.told", ("key", "outcome", "passes", "detail"),
              required=("key", "outcome")),
    # An item waits again, for `until`, and belongs from now on to `machine`.
    EventType("later.waits", ("id", "until", "machine"),
              required=("id", "until", "machine")),
    # An item ended: `how` (`done`, `removed` or `started`), the pointer that shows it
    # (`record`) and the `reason`.
    EventType("later.ended", ("id", "how", "record", "reason"), required=("id", "how")),
    # A ruling: its id and sentence, the pointer to where the operator said it, a reason,
    # the repos and paths or the stages it applies to, its kind (of substance, or an act
    # on the process) and the item it rules, the key of the option an answer chose, and
    # the ruling it replaces or takes back. A ruling of a question is the whole of the
    # change: it names the `question` and holds what the question becomes, its `state`,
    # what a parked one waits for (`until`) and what it holds up from then on
    # (`blocks`), each only when the ruling changes it; a move of the question to
    # another log names the record it became there, `moved_to`. A skip of the questions
    # step for a stage lists the questions it lets that stage past, `covers`. A ruling
    # of the round's flow holds the name the flow had (`was`), the new name (`flow`)
    # and its `steps`, and is the whole of the move. The operator's credit of a
    # fast-forward names the build by its commission's line (`build`) and holds the
    # head it credits (`head`). A ruling of a decision the lead settled names the
    # settlement's line, `settlement`, which it replaces. An answer that an earlier
    # ruling gives names that ruling, `answered_by`, as `C<n>`, `S<n>` or
    # `<round>:C<n>`. A ruling
    # that replaces an earlier one names it in `supersedes`, and one that takes an
    # earlier one back in `revokes`; the earlier ruling's line is never changed. `said`
    # holds the operator's words, and the ask they answered; `said_from` says where
    # they came from, `message` (copied from the comms message of `record`) or `typed`
    # (by whoever recorded it), and is absent from a line written before it was kept.
    # `tags` are the ruling's index words, written only when it has some. `widens`
    # lists the entries of `widening_words` the sentence holds and neither the
    # operator's words nor the ask hold (`widening`), or that the ruling an answer by
    # `answered_by` copies held; written only when there is one. `build_kind` is the
    # kind a round's ruling gives the round's work, written only when it gives one; the
    # ruling's own `kind` stays substance or process.
    EventType("ruling.recorded",
              ("id", "text", "record", "reason", "scope", "stages", "kind", "rules",
               "chose", "question", "state", "until", "blocks", "covers", "supersedes",
               "revokes", "moved_to", "was", "flow", "steps", "build", "build_kind", "head",
               "settlement", "answered_by", "said", "said_from", "tags", "widens"),
              required=("id", "record", "kind")),
    # A ruling's tags were set: the ruling's `id` and its `tags` from then on, an empty
    # list for none. Tags are an index, not the operator's words, so the event carries
    # no pointer and changes nothing the ruling says, applies to or replaces.
    EventType("ruling.tagged", ("id", "tags"), required=("id", "tags")),
    # An old event kept so logs that recorded it still load. Nothing writes one now.
    EventType("ruling.shown", ("ids", "record"), required=("ids", "record")),
    # A build began: its stage, repo, branch, the commit it was cut from, the branch it
    # is headed for, its worktree and scratch folder, its builder, the go pointer, the
    # machine that made its folders (`host`) and the id their markers carry (`build`),
    # and each private file it copied into the worktree (`brought`: `path`, `from`,
    # `sha256`), written only when it copied one. `started_in` is the session the
    # commission ran in, `{harness, session, act, sole}` as a claim records them,
    # written only when turns found one. `render` is the repo's render settings as they
    # stood then, `{enabled, paths, widths, dark_widths, pages, max_pages,
    # command_set, config_keys}`, `command_set` saying whether the project gave a render
    # command and `config_keys` naming, sorted, the keys the project's own render table
    # set; a build commissioned before `config_keys` was recorded has none.
    # `self_start` is true when the self-start commissioned it, written only then.
    # `project_hold` is the pointer of the project's hold the stage was under, which the
    # commission takes it out of, written only when it was under one. A commission with
    # a kind records it (`kind`), the `level` the build went in at, what that level
    # declared then (`as_set`, as a `build.level` line keeps it), its `rank`, what it
    # unblocks (`unblocks`) and the lead's `reason`, each written only when given; the
    # same append then holds the build's first `build.level` line. A self-start's
    # commission records where its kind came from (`kind_from`: `stage`, `round` or
    # `config`), written only with a kind, and each kind it passed over (`passed_over`,
    # `{kind, from, why}` each), written only when it passed one over, also with no
    # kind given.
    EventType("build.commissioned",
              ("stage", "repo", "branch", "base", "target", "worktree", "scratch",
               "builder", "record", "host", "build", "brought", "started_in", "render",
               "self_start", "project_hold", "kind", "level", "as_set", "rank", "unblocks",
               "reason", "kind_from", "passed_over")),
    # A worker claimed a build: the stage, the build's id (`build`), the `role` it
    # works in, the `harness` and `session` turns found above the command (both None
    # where it found none), the act's id (`act`), the agents gate's answer at the
    # act (`sole`: no subagent of the session was busy, by a complete list), and the
    # launcher's request id (`launch`) when the launcher's stamp is set. A claim for a
    # build sent to a cloud session names that session's link (`cloud`).
    EventType("build.claimed",
              ("stage", "build", "role", "harness", "session", "act", "sole", "launch",
               "cloud"),
              required=("stage", "build", "role", "act")),
    # A build's kind, level or rank was set or changed: the stage, the build's id
    # (`build`, as its commission recorded it), its `kind`, the `level`'s name, what that
    # level declared when it was set (`as_set`: `{runs, lands_while_paused, side}`, and
    # `keeps_urgent_place` true for a build marked urgent before levels raised to a level
    # that asks, which keeps its place in the queue while the operator's answer is out, or
    # given a rank alone, which keeps it),
    # its `rank` within the level (a whole number from -99 to 99, higher first), what the
    # build unblocks for a kind that names it (`unblocks`: `B<n>` or `Q<n>`, either with
    # `<round>:` before it), why in words (`reason`), the pointer to where that was said
    # (`record`), the ruling that agreed to a level that asks (`agreed`), the question
    # put to the operator for a level that asks while the answer is out (`asked`, `Q<n>`)
    # and who set it (`by`). A project's park sets `parked_by` to `project`, which a
    # rank-only mark keeps. The newest after the build's commission is what stands;
    # a later edit of the config changes nothing of it.
    EventType("build.level",
              ("stage", "build", "kind", "level", "as_set", "rank", "unblocks", "reason",
               "record", "agreed", "asked", "by", "parked_by"),
              required=("stage", "level", "as_set", "rank", "by")),
    # A build or fix pass handed in: the `stage`, the queued `job` and its `run` when one
    # was named, the `state` as the block wrote it (`done`, `left`, `blocked: <why>`), what
    # it `left` and what is `owed` (each its text, items joined by `; `, empty for `none`),
    # `owed_lines`, each item owed (left out in a record written before it), `files`, the count at
    # the tip (`{count, generated, one_line, binary, total}`, None when git can't be read,
    # with `uncounted` the reason), `files_typed`, a `files:` line the block held, which
    # is not the count, `block`, where the block was read (`hand-off`, `report`, or
    # `none`), the `base` it was counted from (the merge-base with the target), the `tip`
    # and the `file` read.
    EventType("build.handed_in",
              ("stage", "job", "run", "state", "left", "owed", "owed_lines", "files",
               "files_typed", "block", "base", "tip", "file", "uncounted"),
              required=("stage", "state", "block")),
    # The driver acted on a step of an open build: the `row` that matched, the `stage`
    # and `step`, what it did (`act`, `queued`), the `brief` it wrote (None for a queued
    # finish), the tip guard's `key` (`[stage, step, tip]`, with the target's head for a
    # drift re-check), the `result` (`marked` or `refused`) and the refusal's `code`.
    EventType("drive.did",
              ("row", "stage", "step", "act", "brief", "key", "result", "code"),
              required=("row", "stage", "step", "act", "key", "result")),
    # A queue job that carried a step of an open build ended: the `stage`, `step`, `job`
    # and its `run`, the end `state` (`done`, `failed`, `removed`), the tip guard's
    # `key` read when it ended (None where the tip could not be read), and the
    # launcher's request id of the run that ended (`launch`) where the launcher gave it.
    EventType("drive.ended",
              ("stage", "step", "job", "run", "state", "key", "launch"),
              required=("stage", "step", "job", "run", "state")),
    # A worker claimed a round's own step: the `step`, the `role` it works in, the
    # `harness` and `session` turns found above the command (both None where it found
    # none), the act's id (`act`), the agents gate's answer (`sole`) and the launcher's
    # request id (`launch`) when the launcher's stamp is set.
    EventType("step.claimed",
              ("step", "role", "harness", "session", "act", "sole", "launch"),
              required=("step", "role", "act")),
    # Who works a step of the round or of an open build: the step name, the `stage` for a
    # stage step (None for a round's own step), the step's `role`, the `worker` name
    # (None when queued or withdrawn), whether the step is marked for the queue
    # (`queued`), and when queued the `brief` path, its `brief_sha256` and the `harness`
    # text as given.
    EventType("step.worker",
              ("step", "stage", "role", "worker", "queued", "brief", "brief_sha256",
               "harness"),
              required=("step",)),
    # Where a build is placed, written before its build step is marked for the queue:
    # the `stage`, the `place` (`here` or `cloud`) and `why`; the number of the fit's
    # line that kept it here (`line`), the `brief` read (`slices`, `chars`), the week's
    # words (`week`), the count's row (`branch`, for a cloud placing) and `at_once`; and
    # `here_marked`, set by a placing made by hand: true marks the build to build here,
    # with `record`, the pointer to why.
    EventType("build.placed",
              ("stage", "place", "why", "line", "brief", "week", "branch", "at_once",
               "here_marked", "record"),
              required=("stage", "place", "why")),
    # A build placed in the cloud is about to be sent to a cloud session: the `stage`, its
    # cloud `branch`, the build's `base` and the start commit pushed (`push_commit`).
    # Written before the push, so a send that was cut is on record.
    EventType("build.sending", ("stage", "branch", "base", "push_commit"),
              required=("stage", "branch", "base", "push_commit")),
    # What became of the send before it, the same fields with the `outcome`, `started`,
    # `unclear` or `refused`, the `session`'s link, `why` in a line and `retry`, as for a
    # check's send.
    EventType("build.sent",
              ("stage", "branch", "base", "push_commit", "outcome", "session", "why",
               "retry"),
              required=("stage", "branch", "base", "push_commit", "outcome")),
    # A cloud build's commits were taken in from its `branch`: the `start` commit, the
    # branch's `tip`, the `commits` made here, the build's `report` file in the round's
    # folder, the `state` its hand-in block gives and the `connectors` its report says
    # the session was given (None where it says nothing of them).
    EventType("build.taken_in",
              ("stage", "branch", "start", "tip", "commits", "report", "state",
               "connectors"),
              required=("stage", "branch", "start", "tip", "commits")),
    # A command ran for a build: the step it ran as, the commit, that commit's merge-base
    # with the target, the argv, and how it went: its exit code (None for a run ended at
    # its time limit), its duration and the file its output went to. A check by CI's
    # local part that pushed the tip to CI's own ref names the remote and that ref
    # (`pushed`). A queue member's run of `check.local` at its candidate, which the
    # lander writes, names the candidate commit and the batch. Each run names the place
    # of the machine's check lock it held (`check_lock`), and one started beside others
    # the free memory read then and the need it met (`available_mib`, `need_mib`), and,
    # where it kept room for the running checks to grow, that room (`reserved_mib`): the
    # sum of each running check's expected peak less its use then, and how many places
    # were held then (`places_held`). A run whose need was
    # its own estimate from recorded peaks names it (`estimate_mib`), what it was expected
    # to reach; one admitted on its declared memory_mib names none. Beside either figure, the measure of the peaks it came from (`measure`:
    # `pss` or `rss`). A run whose scoped check read a package pick names its packages (`pick`)
    # and the folder template that places each one in the run's root (`pick_folder`).
    # A run on a lane names the lane (`lane`), the name its machine gave (`lane_host`) and the
    # place of that machine's check lock it held (`lane_check_lock`) in their place.
    # A capped run names its MemoryMax (`cap_mib`) and, when that cap ended it, why
    # (`cap_end`: `memory` or `waiter-gone`). A run whose table (the check, `ci.local`,
    # or the lane's) declares how many test workers it uses names them (`workers`).
    # `first_commit_at` is when the build's first commit past its base was committed,
    # written where git gave it. Where the repo names the pre-check's gate, a run of
    # its check says how the gate let it run (`precheck`): the gate's argv, the tip, the
    # settings fingerprint and how many parts were handed; or that the gate doesn't
    # apply to the build, or that the operator's skip stands. Where the repo's check
    # turns `skip_passed` on, a run here names the settings it read (`settings`, None
    # when they couldn't be read), their `fingerprint`, and the build's line passes it
    # was handed (`passed`). A queue project's check by CI writes one with `by` = `ci`
    # and no argv: the workflows its read named (`workflows`), the ids of the runs it
    # read (`run`), and the exit code its reading gives, 0 for green and 1 for red. A
    # queue project's check in a cloud session writes one with `by` = `cloud` and no
    # argv: the request's `branch`, the commit its result was read from
    # (`result_commit`), the result's own exit code (`result_exit`), the `packages` it
    # checked, its `failed_ids`, `flaky` tests and `environment_failures`, and the exit
    # code 0 for a green result, 1 for any other. Every run names its `place`: `here`, the
    # lane's name, `ci` or `cloud`; a record without one is read by its `lane` and `by`
    # (`checking.place_of`). In a project that names its places in order it names each one
    # it was not run at with the reason (`passed_over`, tables of `place` and `why`),
    # unless a person named the place. A run of the project's full check says so (`full`);
    # one without it is the scoped check, or older than the field. One by the cloud of a
    # request run in two parts names both in `parts` (`cloud_split.outcome_parts`): each
    # part's request line (`request`), `part`, `branch`, `result_commit` (None with none),
    # `status` and `reason`; its own `branch` is the request's, and its `result_commit` a
    # part's that is there. A run of the repo's
    # check here names the words the settings
    # gave for it before any placeholder or figure was filled in (`declared`), which is
    # what the check's gate compares; one without them is compared by its argv.
    EventType("check.ran",
              ("stage", "step", "by", "place", "commit", "merge_base", "argv", "declared",
               "exit_code", "workflows", "run", "branch", "result_commit", "result_exit", "packages",
               "failed_ids", "flaky", "environment_failures", "duration_s",
               "output", "passed_over", "pick", "pick_folder", "pushed", "candidate", "batch",
               "check_lock", "available_mib", "need_mib", "estimate_mib", "reserved_mib",
               "measure", "places_held", "cap_mib", "cap_end", "lane", "lane_host", "lane_check_lock", "workers",
               "first_commit_at", "full", "precheck", "fingerprint", "passed", "settings",
               "parts")),
    # CI was read for a build: the commit, its merge-base with the target, the argvs
    # that ran, each workflow by path with the id it read as, its reading and its
    # run's url, and for one read by its jobs each job's reading and url (with the
    # entry's `matrix` patterns and `pick` job, and the packages that job picked), the
    # whole reading, and the remote and CI's own ref the tip was pushed to (`pushed`). A
    # queue member's read, which the lander writes, also names the candidate commit, the
    # batch, the run ids and the failures excused as the target's own. A carried landing
    # also names `carried`: the head it was carried onto (`onto`), the merge (`commit`)
    # and the check of that merge that decided it, its kind and exit code (`check`). A
    # carried landing recorded before that check names, where `ci.local` ran at the
    # merge, its exit code (`local`). A check by CI
    # names how the pre-check's gate let it run (`precheck`), as `check.ran` does. A
    # queue project's check by CI names the run ids it read too (`run`).
    # A queue project's check in a cloud session was asked for: the stage, the tip
    # (`commit`) and its merge-base with the target, and the branch the check's code and
    # result are pushed to. Nothing else rounds records means a check asked of someone
    # else and not yet run; the `check.ran` by the cloud for that branch answers it, or
    # the `check.unfinished`. `again` is true where a person asked for a fresh session in a
    # project that names its check places: the cloud is then the only place for it.
    EventType("check.requested",
              ("stage", "commit", "merge_base", "branch", "again"),
              required=("stage", "commit", "merge_base", "branch")),
    # A queue project's check in a cloud session was asked for in two parts, each run by
    # a session of its own: what `check.requested` holds, its `branch` the one an ordinary
    # request would take, to which nothing is pushed and which the outcome names; the
    # record's `format` (1), the packages of the build's `pick`, the time by which both
    # parts' results are waited for (`deadline`), and `parts`, two tables of `part`
    # (`1/2`, `2/2`) and the `branch` that part's code and result are pushed to. Whoever
    # asks whether a request stands reads it as one; the `check.ran` by the cloud or the
    # `check.unfinished` for its `branch` answers it, with both parts in its `parts`. A
    # reader that knows no such record keeps it in the history and takes it for no request.
    EventType("check.split-requested",
              ("stage", "commit", "merge_base", "branch", "again", "format", "pick",
               "deadline", "parts"),
              required=("stage", "commit", "merge_base", "branch", "format", "parts")),
    # A check's code is about to be pushed to its request's branch and a cloud session
    # started on it: the request's fields and the commit pushed (`push_commit`). Written
    # before the push, so a send that was cut is on record.
    EventType("check.sending",
              ("stage", "commit", "merge_base", "branch", "push_commit"),
              required=("stage", "commit", "merge_base", "branch", "push_commit")),
    # What became of the send before it, the same fields: its `outcome`, `started` (a
    # session was), `unclear` (one may have been) or `refused` (none was), the `session`'s
    # link (None with none), `why` in a line (None when it started) and `retry`, for a
    # refusal whether rounds tries it again by itself or a person must fix it (None for any
    # other outcome).
    EventType("check.sent",
              ("stage", "commit", "merge_base", "branch", "push_commit", "outcome",
               "session", "why", "retry"),
              required=("stage", "commit", "merge_base", "branch", "push_commit",
                        "outcome")),
    # A place started the whole check and gave no result: the tip (`commit`) and its
    # merge-base, the `place` as `check.ran` names it, the `cause` in a word
    # (`cloud_check`'s `MEMORY` and those beside it) and why in a line (`why`). It is no
    # run of the check. One of a cloud session carries its request's `branch`, the commit
    # its result was read from (`result_commit`) and the result's own exit code
    # (`result_exit`), the last two None where there was none, and ends the request; one
    # without `place` and `cause` is a session whose result said that the check didn't run
    # to its end. For a machine those three are None: it ends no request, and names the
    # run's `output` file, and `full` as `check.ran` does. `pick` and `pick_folder` are as
    # in `check.ran`, on a cut of a check that had read its pick. One of a request run in
    # two parts names both in `parts`, as `check.ran` does.
    EventType("check.unfinished",
              ("stage", "commit", "merge_base", "branch", "result_commit", "result_exit",
               "why", "place", "cause", "output", "full", "pick", "pick_folder", "parts"),
              required=("stage", "commit", "merge_base", "branch", "result_commit", "why")),
    EventType("ci.read",
              ("stage", "commit", "merge_base", "status_argv", "ids_argv", "jobs_argvs",
               "workflows", "reading", "pushed", "candidate", "batch", "run", "excused",
               "carried", "precheck")),
    # The proof run of a stage's target systems was read at its build's tip: the
    # stage, the tip (`commit`) and its merge-base with the target, the target
    # `systems`, the proof run's id (`run`), branch (`ref`) and `url` (each None with no
    # proof run), the reference branch (`reference`) and the reference run's id
    # (`reference_run`, None with none), and for each system its `reading`, its `own`
    # failures and its `excused` ones (`readings`).
    EventType("systems.read",
              ("stage", "commit", "merge_base", "systems", "run", "ref", "url",
               "reference", "reference_run", "readings"),
              required=("stage", "commit", "merge_base", "systems", "readings")),
    # The render command ran for a build: the stage, where the set was shot (`shot_at`:
    # `tip`, or `base` for the pages as they were before the build), the argv run, the
    # tip read before it ran, the exit code, the set's folder, how many pages its index
    # lists (`pages`), the pages it names as missing (`missing`) and the index's
    # problems when it has any (`problems`); of a run of both halves, the merge base the
    # base half was shot at (`merge_base`), what that half did (`base_half`, None where
    # it was not run) and how many pictures read each word of the compare (`compare`,
    # None with no compare). A reader that knows none of these three reads the run as
    # a set at the tip. A run that took a set keeps its mark (`mark`,
    # `render_step.set_mark`), None with no set; an older run's has none.
    EventType("render.ran",
              ("stage", "shot_at", "argv", "tip", "exit_code", "folder", "pages",
               "missing", "problems", "merge_base", "base_half", "compare", "mark"),
              required=("stage", "shot_at", "tip")),
    # A part of a build's pre-check ran and rounds recorded its result: the stage, the
    # build (its commission's line), the tip and its merge-base with the target, the
    # part's id and the run id rounds made for the run, the argv, exit code, duration and
    # output file of the command rounds ran, the settings fingerprint with the settings
    # it was made from, and the part's result as the command printed it (`entry`).
    EventType("precheck.ran",
              ("stage", "build", "commit", "merge_base", "part", "run", "argv",
               "exit_code", "duration_s", "output", "fingerprint", "settings", "entry"),
              required=("stage", "build", "commit", "merge_base", "part", "run",
                        "fingerprint", "entry")),
    # A part of a build's pre-check rounds started runs on detached: the stage, the
    # build, the tip and its merge-base, the part, the settings fingerprint and the run
    # id the part was started with, which its result must carry to be recorded.
    EventType("precheck.started",
              ("stage", "build", "commit", "merge_base", "part", "fingerprint", "run"),
              required=("stage", "build", "commit", "merge_base", "part", "fingerprint",
                        "run")),
    # The agent of an act (a claim, or a commission's `started_in`) was settled: the
    # act's id and the agent whose own record held the act's call result, its id as
    # that record names it, None for the session's main loop.
    EventType("act.agent", ("act", "agent"), required=("act",)),
    # The lead answered a stage's done-when line, where the step that would answer it
    # is skipped or absent: the stage, yes or wait, what was run and seen, the pointer,
    # the tip the answer was given at and its merge-base with the target. A wait also
    # names until and the waiting item's id.
    EventType("done_when.answered",
              ("stage", "answer", "ran", "saw", "until", "wait", "record", "head",
               "merge_base"),
              required=("stage", "answer", "ran", "saw", "record", "head")),
    # A finding or a waiting item moved to a new state.
    EventType("finding.marked", ("id", "state", "commits", "record")),
    EventType("wait.marked", ("id", "state", "commits", "record")),
    # The lead marked a waiting item agents' work, filed wrongly as the operator's: its
    # key (`id`) and the pointer to where the lead wrote why. The item stays open.
    EventType("wait.misfiled", ("id", "record"), required=("id", "record")),
    # The lead settled a minor decision that is not the operator's to rule: its key
    # (`id`), what was chosen of it (`accept` or `reject`), the pointer, and `by`, the
    # role, `lead`. It is never the operator's ruling.
    EventType("decision.settled", ("id", "chose", "record", "by"),
              required=("id", "chose", "record", "by")),
    # The lead made a decision major: its key (`id`), the pointer, and `by`, `lead`.
    EventType("decision.raised", ("id", "record", "by"), required=("id", "record", "by")),
    # A switch was recorded: its id (`N<n>`), the config `key` it sets as
    # `MODULE:KEY` or, with no key, `what` it is, `how` it is turned on, who it `needs`
    # (`lead` or `operator`, or `director` for an install step rounds records at
    # finish), the `stage` it lands with, and `install` when the core read its key as
    # an install question. An install step also carries its `kind` (`install`), the
    # `landing`, the build's `repo`, and the finishing environment's `prefix` and
    # `host`; a `manual` one, for a project deployed outside managed sources, names no
    # environment. `pick` is the lead's recommendation, `on` or `off`, where given.
    EventType("switch.recorded",
              ("id", "key", "what", "how", "needs", "stage", "install", "kind",
               "landing", "repo", "prefix", "host", "manual", "pick"),
              required=("id", "how", "needs")),
    # The install sweep ran the install check a finish runs for a queue landing no
    # finish can follow (its build or its round dropped first): the `stage`, the
    # `landing`, the install step it recorded (`switch`, none when none is owed) and
    # `why` none is.
    EventType("install.checked", ("stage", "landing", "switch", "why"),
              required=("stage", "landing")),
    # A switch was said again: the `stage` attached, `how`, `needs` or the lead's
    # `pick` restated, and `install` when the core read its key as an install question.
    EventType("switch.changed", ("id", "stage", "how", "needs", "install", "pick"),
              required=("id",)),
    # A switch's step was marked: its `state` (`done`), which way it was turned
    # (`turn`, `on` or `off`), the pointer to where (`record`), whether the core `read`
    # the key on the machine the mark ran on (`host`) and the `value` it read, and
    # `install` when the key is an install question.
    EventType("switch.marked",
              ("id", "state", "turn", "record", "read", "value", "host", "install"),
              required=("id", "state", "turn")),
    # The core read a switch's install question answered at the keyboard other than
    # the operator's ruling said: his later word (`chose`), with the `value` read on
    # `host`.
    EventType("switch.answered", ("id", "chose", "value", "host"),
              required=("id", "chose")),
    # A brief was sized: the stage, the one slice or verification it is for, the file,
    # its digest and the result.
    EventType("brief.sized", ("stage", "slice", "verify", "brief", "sha256", "result")),
    # One finish action reached a state at a build's tip; a merge also holds where it
    # landed and the target's head before it, and `kept`, the checkout of the target it
    # added and could not remove, as `{"where", "why"}`.
    EventType("finish.action",
              ("stage", "tip", "id", "kind", "state", "landing", "target_before",
               "kept")),
    # A build's finish completed at this tip; `first_commit_at` is when the build's first
    # commit past its base was committed, written where git gave it.
    EventType("finish.done", ("stage", "tip", "first_commit_at")),
    # A finish at this tip left one thing behind: `what` it is (`worktree`, `scratch`,
    # `shots` or `branch`), `where` (the folder, or the branch's name) and `why`, in the
    # words the finish said it with.
    EventType("finish.kept", ("stage", "tip", "what", "where", "why"),
              required=("stage", "what", "where", "why")),
    # A build of a queue project joined its repo's queue at its tip `tip`, the target's
    # head being `main`; `urgent` puts it ahead of every member that is not. A build
    # with a level on record names the `level` it joined at, with its `as_set` and
    # `rank` as `build.level` holds them; one with none joins without them.
    EventType("queue.join",
              ("stage", "tip", "main", "urgent", "by", "level", "as_set", "rank"),
              required=("stage", "tip")),
    # The build was marked urgent by `by` at `tip`, by a `finish --urgent` from before
    # levels: such a mark stands only in a log from before levels, since finish refuses
    # the flag. Every join of it is urgent from then on, until it lands or is dropped.
    # The mark counts only while the build has no `build.level` on record.
    EventType("queue.urgent", ("stage", "tip", "by"), required=("stage", "by")),
    # A member left the queue: by hand, because its branch moved, or a gate it failed.
    EventType("queue.left", ("stage", "tip", "reason", "by", "batch"),
              required=("stage", "reason")),
    # A member was taken into a batch: the batch's id, the target's head it was built on
    # and its candidate commit; `rebuilt`, every path its merge's rebuild of the
    # generated files, or the project's own commands over its `settled_files`, staged.
    EventType("queue.batch", ("stage", "tip", "batch", "main", "candidate", "rebuilt"),
              required=("stage", "batch")),
    # A member landed in its batch, at its landing commit, with the failures its
    # candidate's run had that were the target's own (`excused`); `left_late` when it
    # left, or joined again, after the candidate reached the target. A carried landing
    # names `carried`: the head it was carried onto (`onto`), the merge (`commit`) and
    # the candidate whose run was read (`candidate`).
    EventType("queue.landed", ("stage", "tip", "batch", "landing", "excused",
                               "left_late", "carried"),
              required=("stage", "batch")),
    # A member was sent back: a conflict with an earlier member (`blocker`), a commit
    # hook's or the publishing scan's refusal, or a new failure in its batch's CI run.
    EventType("queue.ejected", ("stage", "tip", "batch", "reason", "blocker", "run",
                                "failures", "output"), required=("stage", "reason")),
    # A member's batch ended without landing or ejecting it (`why`: paused, absent,
    # split, the target moved, rebuilt without another member), so it waits again in
    # its place.
    EventType("queue.requeued", ("stage", "tip", "batch", "why"),
              required=("stage", "batch")),
    # A presence-rule hold ended the member's batch and set it aside; a release names
    # why it is built again as a source group.
    EventType("queue.held", ("stage", "tip", "batch", "reason"),
              required=("stage", "batch", "reason")),
    EventType("queue.released", ("stage", "tip", "batch", "why", "by"),
              required=("stage", "why")),
    # A dead holder's finish lock was cleared.
    EventType("lock.cleared", ("ref", "holder")),
    # A build or the whole round was withdrawn: by whom, the pointer, each open build's
    # branch and its tip (`tips`, each `{"stage", "repo", "branch", "tip"}`, the tip
    # None for a branch that is not there), and, for a round, where the questions
    # went.
    # A record of the branch a build owns on its project's repo on GitHub (`ci_owned`):
    # the `stage`, the commission line (`build`), the `act` (named, began, pushed,
    # not pushed, removed, absent, left alone or left owed), the branch `name`, the
    # `commit`, the `entry` of the yes it was made under, the commit it was at before
    # (`was`) and what git, a hook or the yes said (`said`). No reader of the ci table's
    # records reads one.
    EventType("owned.branch", ("stage", "build", "act", "name", "commit", "entry", "was", "said"),
              required=("stage", "act", "name", "entry")),
    EventType("build.dropped", ("stage", "by", "record", "tips", "questions")),
    EventType("round.dropped",
              ("by", "record", "tips", "questions", "numbers", "taken_into")),
    # A thread of design verification was closed or its risk accepted.
    EventType("thread.decided", ("thread", "decision", "record")),
    # A record was derived again: what (`base`, the base of the open build of
    # `stage`; `report`, the record of the verdict on line `verdict`; or `digest`, the
    # digest of the design's version `version`, re-stamped from its frozen copy), each
    # field's old and new value, and what was read to derive it: git's answer, the
    # report's file and digest, or the frozen copy's path. A re-stamp also holds
    # `record`, the pointer to where the lead named what edited the design.
    EventType("repair", ("what", "stage", "verdict", "version", "fields", "read",
                         "record"),
              required=("what", "fields")),
    # The round ended, with its numbers.
    EventType("round.closed", ("numbers",)),
)


def check(name: str, fields: Mapping[str, object]) -> None:
    """Refuse, with `ValueError`, an event no log should hold: a `name` that is no type, a
    field the type does not list or one named like an envelope key, or a required field
    left out."""
    kind = TYPES.get(name)
    if kind is None:
        raise ValueError(f"{name!r} is not an event type")
    shadowing = sorted(key for key in fields if key in ENVELOPE)
    if shadowing:
        raise ValueError(f"{name}: {', '.join(shadowing)} is set by the log, not by "
                         "the event")
    unknown = sorted(key for key in fields if key not in kind.fields)
    if unknown:
        raise ValueError(f"{name} holds no field named {', '.join(unknown)}")
    missing = [key for key in kind.required if key not in fields]
    if missing:
        raise ValueError(f"{name} needs {', '.join(missing)}")


__all__ = ["VERSION", "ENVELOPE", "EventType", "TYPES", "check"]
