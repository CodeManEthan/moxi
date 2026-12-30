---
name: moxi-handoff
description: Write a handoff, the short file the next session of your seat reads first. Use when you are asked to write a handoff or hand off, when you stop with work left for the next session of the same seat, when the context warning says this launch lets you recycle yourself and you are mid-work, when Moxi says it was updated while your session ran and asks you to restart, when Moxi says the person typed /relaunch, and when your posture reads relaunched.
---

# Handoff

A handoff is a short file for the next session of the same seat. It says where the work
is and points to everything else by path. When the next session starts, the launcher
shows it a line naming the handoff, and the session reads it before other work.

## Reading one

When your start shows "Handoff waiting: <path>", read that file before other work, then
run the command the line names, `moxi launcher handoff take <path>`. Until you take it,
every start of your seat shows the same handoff again.

## What goes in it

- Right under the title, one line that says what your session was about, in this form:

      About this session: Moved the checkout form to the new layout; tests pass, copy is still open.

  Keep it to about 120 characters and leave private things out. It is kept as the
  description of your session, so a later session can tell your past sessions apart and
  find the one it needs.
- Where the work is, in two or three lines.
- Pointers by path to everything else: designs, notes, reports, branches, worktrees.
- What the next session does first.
- Messages that still owe an answer, either way, by their id.
- Sessions or workers you started, by name.

Leave out what a file already holds, such as decisions, evidence or a queue's contents.
Point to the file instead. Aim for 100 lines at most, and never go past 200.

## Where it goes

Find your handoff folder:

1. The `handoff dir:` line of your launch identity block, if it has one.
2. Else run `moxi launcher handoff dir` in your session's shell. It prints the folder,
   or says your session has no handoff folder.

If neither gives a folder, your session has none, and a handoff written anywhere would
not be shown to your next session. `moxi launcher handoff dir` says which reason holds:

- the session has no key (no comms name, seat or project);
- or notes is installed and gives the launch no notes directory (no `notes_dir` is set,
  and notes keeps none for the folder it works in).

Say so and stop.

## The file name

Name the file `<YYYY-MM-DD>-<key>.md`, with today's date. The key is, in this order:

- your comms name, without any `@` part;
- else the name of the seat you were launched as;
- else your launch's project key.

If today's name is taken, add `-2`, then `-3`, and so on, before `.md`. The launcher
shows your next session the newest handoff of your key not yet taken or given to a launch,
so a new handoff never overwrites an old one.

`moxi launcher handoffs --key <key>` lists the handoffs of a key and which are waiting.

## Recycling yourself

Recycle for one of three reasons:

- the context warning has said this launch lets you recycle yourself;
- Moxi was updated while your session ran, and a line says part of it still runs the old
  version. Finish what you're doing first, and if the person is talking with you, finish
  that with them. If you've just been given a long piece of work, and not by the person,
  put it in the handoff and recycle before you start it.
- Moxi says the person typed /relaunch. Recycle now, at the end of a task too: write the
  handoff and run the command as your last act. If you are already doing that, carry on
  and write nothing twice; if you have run the command since your handoff was written,
  there is nothing to do. The restart then doesn't wait for the person to leave the
  terminal, but a line half typed in the prompt box or the pane in scroll mode still
  holds it, and a line the person sends takes the request back.

For the first two, recycle only when you are mid-work with more to do: if the work is
nearly done, finish it and stop as usual; don't recycle at the end of a task.

1. Reach a pause point, let your subagents finish, and start nothing new.
2. Write the handoff, as above.
3. Stop your background shells. One that should keep running is registered with moxi services first.
4. Run `moxi launcher relaunch --self --handoff <file>` in your session's shell.
5. End your turn and make no further tool call. The launcher exits the session once it is
   idle and starts it again in the same place, with your handoff as its first turn.

If the verb refuses `no-self-recycle`, your launch doesn't let you recycle: carry on with
the work.

A turn that comes before the exit calls the relaunch off. Answer it, bring the handoff up
to date, then run the command again. If a note from the launcher says the relaunch did not
run for another reason, carry on with your work.

After a recycle the `start posture:` line of your launch identity (under "THIS LAUNCH")
reads `relaunched`: read the handoff it names before anything else.
