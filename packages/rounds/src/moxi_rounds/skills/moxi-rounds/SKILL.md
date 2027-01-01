---
name: moxi-rounds
description: The judgment a round in moxi rounds leaves to you. When a design needs another pass, whether a decision is major, how to cut a round into builds and a build into slices, how to write a ruling or a question that reads cold, how to ask the user a question and close it, how to search past rulings and judge a design's searches, and what a re-check reads; and, when someone asks what is finished or for an update, reading out moxi rounds finished and marking what they heard with moxi rounds finished --ack ID. Use when you lead or check work in a round, or are asked what is finished. Commands come from moxi rounds next, its refusals and --help, not from here.
---

# Rounds

rounds checks the steps, the gates and the records. This skill holds what a tool can't
check. For commands, run `moxi rounds next`: it prints the step, who does it, what they
read and the command that completes it. Every refusal names its fix; every verb has
`--help`.

A verifier's brief starts with the group `next` prints for its step, as a builder's
starts with the commission block: it names the checklist items marked, their skills
and the project's lines for verifiers. Mark what a design touches in its block's
`checklist` key, `[]` for none; a round with no design step marks at its opening. The
watched-paths guard, off until its switch is on, adds a line after a watched write and
never refuses.

`[[expect]]` names a landing-change `metric` and `way`; `moxi rounds throughput` checks
it after seven days.

## The brake on design passes

A design gets one full pass; every pass after it re-checks what changed. A second full
pass mostly re-reads cleared text, finding things only because a fresh reader always
does. rounds records a second full pass as an extra and counts it.

Publishable is final for the text it read. A later pass on that text that wants more is
recorded, and does not reopen the design; otherwise a design is checked until a checker
runs out of things to say.

A fold that changed a mechanism needs a re-check. A mechanism is anything a command
reads, decides, writes, refuses or accepts. A fold that only writes down what a pass
found, or fixes wording, changes none: fold it as records only, pointing to where you
wrote why, and no pass is owed. When you can't tell whether a change is a mechanism, it
is one.

Two `fold-first` verdicts in a row mean the section is wrong at its root, and folding
more findings into it gives the next pass more to find. Stop. Write the rule the section
must follow in a sentence or two, rewrite the section from it and fold. Then close the
thread, or accept its risk, pointing to where you wrote why.

## Where routing comes from

A flow names a tier for each step, and the `models` setting maps each tier to a model
per harness (`moxi rounds next` prints the one a step takes; `moxi config rounds path`
names the file).

A queued job says its `--work` kind, and the launcher's rotation config (`presets.toml`,
the `[rotation.*]` entries and the work each accepts) decides which harness and lane run
it.

Write the model that ran in a report's `model`; one below its step's tier is
flagged and counted, not refused.

## Is a decision major?

A decision is a choice the build made that the operator would notice: what the operator
gets differs from what was ruled or the design said. The checker weighs it.

- **Major**: it changes what a user sees or types, what a command accepts, refuses or
  writes, a stored format, a default, or what one of the operator's rulings plainly means. The
  operator would want to rule on it, or at least know it shipped.
- **Minor**: the behaviour the operator ruled is intact and only the way there differs. An
  internal name, a function split in two, checks run in another order with the same
  outcome.
- **Forecloses**: it rules something out later, such as a format other tools will read,
  or an option taken away. It is always major, and shown on its own.

When unsure, call it major. A later report can make a decision heavier, never lighter,
so an under-call is the mistake that stays.

A minor decision the close does not put to the operator is the lead's to settle before
the round closes. Accept it when it stands as built; where it promises a follow-up, the
pointer names the task filed for it, and where nothing was filed, reject it, which owes
a fix. A minor decision that names a difference the operator would see was under-called:
raise it to major rather than settle it.

## Cutting a round into builds

Small things in the same round go into one build. On their own, each would cost a
review, a test run and a landing.

## Cutting slices

A builder works the slices in order, and a slice is one mechanism or one group of files,
well under an hour. The project's `slice_minutes` is the limit.

- Its `what` names one thing. A `what` that needs "and" between two mechanisms is two
  slices.
- A slice reads only the slices above it. Order them so each one's tests run when it
  lands.
- Put the reader beside the writer. A slice that adds a kind of record also adds it to
  every place that lists records, so nothing stays invisible until a later slice.
- Guess the minutes honestly: a slice that runs long stops its worker mid-mechanism.

Size each brief with rounds before you hand it out.

## Writing a ruling

A ruling is read cold, by an agent that never saw the conversation. Write one plain
sentence, or a few, saying what is built or not built.

- Name the thing itself. Not "option b" or "what we said about the cache", but "Search
  reads live notes only; archived notes are left out."
- State the rule, not its history: no "as discussed", no review ids, no account of how
  the operator got there.
- One rule per ruling, so each can be corrected alone.
- Add a short reason when the rule looks arbitrary without one.
- Keep the operator's meaning. Point a ruling at the relay that carries the operator's
  words: rounds copies them, and your own account goes in the reason. At another pointer,
  copy them as heard, with the ask; they print marked typed.
- If a ruling's sentence and the operator's words differ, or the words read two ways,
  ask which before recording or acting.
- Show the operator the ruling as printed, with the level the work goes in at.

## Writing a question

A question is one sentence the operator can answer as it stands, read aloud or on a
phone.

- Ask the choice, not the topic: "Should search read archived notes too?", not "Thoughts
  on archived notes?"
- Give two to four options when the answers are known, each line standing on its own. A
  wrong option is retired and replaced under a new key, never edited.
- Say what it holds. Leaving `blocks` out holds every stage, which is the safe default.
  Name stages only when you know the others don't depend on the answer.
- One fork per question. A question that bundles two gets one answer for both.
- Give references to the design section, finding, message or session the question
  rests on, one to four, the ones you just read.

## Asking the user

A question for the user goes to the record the user sees, not the end of your output.

- Ask through comms, `--ask` for a new question, `--asks` for a recorded one. The
  message records it and carries it, so don't repeat it in your own words.
- A question left open in a terminal is recorded with `moxi rounds ask`.
- `--see` goes on the comms send with the `--ask` it belongs to; `moxi rounds ask ROUND
  Q<n> --see PTR` adds references to a question on record.
- Read the rulings made since a question was asked, listed under it, before you put it.
- Told a reply answered a question: word it and record it with `rule`, the reply as the
  pointer, or `--reopen` it if the reply missed it.
- Told a reply may answer several: `rule` each answer it gives, leave the rest.
- Close a question an earlier ruling answers with `--answered-by`.
- Never keep a count of open questions: quote `--summary` when you give one.

## Past rulings and the search

A design follows the rulings its project already holds, in any round. Before you fold,
run `moxi rounds search PROJECT` with the words of the design's subject, once for each
part of it, and with its tags where the project has some. Declare each search in the
block's `[[search]]`, at least one by `words`: rulings no one tagged are found only by
words. Read every hit. One that applies gets a `[[trace]]` row, another round's ruling
cited as `<project>/<slug>:C<n>`; one that doesn't goes in `passed`.

Tag what you record so the next search finds it: `rule --tags`, `ask --tags`, `tags` on
a block's `[[question]]`. Reuse a word `moxi rounds list PROJECT --tags` shows before
you coin one. `search --untagged` lists the rulings that stand with none; `mark --tags`
tags them.

The trace check proves only that searches were declared, one by words, and that every
hit was accounted for. A search for words nothing matches passes it. Whether the
searches cover the subject is the verifier's call: read the version's stored searches
(`show --json`) against what the design changes. A search that misses part of the
subject, or a passed hit that does apply, is a finding.

Name the existing code for each mechanism in an `[[exists]]` row; `new` over found code
argues `why`. A rebuilding option says "rebuild". The checker searches once; a missed
feature is major.

## What a re-check reads

A re-check reads what changed and what depends on it, not the whole.

- A design re-check reads the diff from the last verified version, and the sections
  that use what changed. `next` names the two frozen files.
- A build re-check reads the commits since the head the last verdict read, and the code
  that calls what they changed. `next` prints the range.
- A drift re-check reads the target's change to the paths the build also touched, and
  the build's diff for those paths.

Restate every list in full: each finding still open on the build, with its id, in its
state now. A new finding takes a new id. A re-check that grows into a full pass is the
extra pass the brake counts.

Each open finding of a build report `goes`: `fix` when a fixer can make it plainly;
`design` when it changes the design; `question` when only the operator can say;
`later` for after the build, never a blocker or a major.

## Putting work off

A "later" said in a chat or a report is lost. Before you say that something waits, write
the item (`moxi rounds later add`) and quote its id. A build that waits is named by its
stage, with its brief given ahead. A small fault never goes on the put-off list, also
when it has to wait for a build: put it on the project's small-fix list (`moxi rounds fix
add`, with `--after` for the build), or where the project keeps its small faults. If it
keeps no such list, mend the fault now.

## Finished rounds

Only when someone asks what is finished or for an update, run `moxi rounds finished`
and read its items out; mark one with `moxi rounds finished --ack ID` only after it was
read out and the person has gone on, never in the same turn that printed it, and
`--told` lists the ones already marked.
