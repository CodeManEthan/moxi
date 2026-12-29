# Changelog

## Unreleased

- Doctor warnings and failures say what is wrong in one sentence, and separate the
  instructions from the command. A command only the person may run stays in the
  instructions while no agent's request can reach the person. The module has a short
  summary.
- An agent's `open` that finds an account the profile's pins don't name now also cleans the
  separate display of the open it ends, and writes a `close` line with the reason to the
  audit.
- An agent's person act (`add`, `retire`, `clear`, `open --person`, `close` of another's
  open, `record-network`, `repair-audit`, `shim`) asks the person through the launcher's
  shared approval, when the launcher (interface 12) and comms are installed: the command
  sends the act, its arguments and the state the act depends on, changes nothing, prints
  the request's id and exits 75. Run again with `--request ID` after the person's yes, it
  takes the act's mutexes, reads the state again and does the act once if nothing
  differs; else it exits 3 naming what differs. A no, a request not answered in time, a
  yes past its time or used, and an id that is no browsers request exit 3 with the
  reason; a change refused before it was written gives the yes back. The audit line of
  an act done on a yes keeps the request's id, the person's words, where and when they
  gave them and who answered, and names the agent; a request and a refusal of one are
  refused lines. An approved `open --person` gives the agent no DevTools endpoint.
  Without the launcher, with one too old, or with no door to the person, the refusal is
  the one before, with the reason; a request this call kept untold is ended, and a
  request another call is still sending is left as it is (ask again in a minute, exit
  75). The person's own command at their own terminal is unchanged. A new `launcher`
  extra names
  the launcher; `moxi doctor browsers` gives a `requests` row, and its holds and audit
  rows name the agent's way too while that row is `ok`.
- On Windows an open no longer fails, and ends its ready browser, when it reads the
  supervisor's answer while the supervisor is putting it in place: a read refused then is
  tried again, for up to a second and never past the open's own time limit. An open
  record is read the same way. The profile-open guard tries its reads of the open records
  and `DevToolsActivePort` again for 0.2 seconds in all per call, then once each, as
  before.
- On Windows a profile's hold file and its accepted and pinned accounts are read again,
  for up to a second, when the read is refused while the file is being replaced.
- The command a refused person act prints is the core's `moxi.terminal.pasted_line`, the
  same line as before, except that a word that starts with `=` and holds a `'` is now
  quoted whole for a POSIX shell; before, the line broke at that quote.
- Helper processes start with `-P`, so they run the same from every folder.
- Programs start with the environment the command was given.
- `moxi doctor browsers` gives an `accounts` row: a `warn` when agents' opens are set
  up and this computer has more than one person's account, since an agent's open browser
  has its DevTools port on the loopback address; `ok` when the accounts can't be counted,
  and no row otherwise. The README says not to let agents open a signed-in profile on a
  computer other people have accounts on.
- A profile's `agents` list decides which agents open it: when it names any, an agent's
  open is refused, with a refused `open` line in the audit, unless the comms name comms
  proves for its session is on it; a session with no proven name matches none. An empty
  list lets any agent, and the person's own open isn't held to it. A second open in the
  same session is held to the list as it stands then.
- The profile-open guard covers Muse: its bash, monitor, powershell, write_file and
  edit_file calls, the text bash_input and powershell_input type into a running shell,
  and its MCP `browser_navigate` and `browser_tabs`, a subagent's calls included. An
  agent's open in a Muse session is still refused, naming what is missing: nothing yet
  reads which Muse version a session runs.
- The profile-open guard covers Antigravity: `run_command`, the text `manage_task` types
  into a running shell, `run_workflow`'s script, its file and its arguments, `edit_file`,
  `write_file` and `call_mcp_tool`, for the main agent, its subagents and the agents a
  workflow's `agent()` starts. A `call_mcp_tool` whose `Arguments` is a JSON string is
  judged as the object it holds. An agent on Antigravity may open a profile once turns
  says its session runs the guard.
- The watch of an agent's pages: an agent's browser starts on a blank page, and before
  it is answered ready browsers attaches to it and judges every document it asks for, in
  every tab, popup, browser context and frame, against the deny and challenge lists and,
  for the page itself, the profile's sites. A challenge holds the profile and closes the
  browser; a denied page or one off the sites fails with a refused `navigate` line;
  `navigations_max` and the least gap count, on `open`'s clock. A lost watch closes the
  browser. `websockets` is now a dependency. The doctor's open row names what this
  computer still lacks for an agent's open, with the command for each.
- Account pins: an agent's first signed-in open pins the store's accounts, and a later
  agent open or turns' `stop` that finds an account the pins don't name holds the
  profile and closes its browser. Clearing that hold first shows the accounts signed in
  to the store, and pins those; a missing or empty store shows no account and pins none.
  A store that can't be read refuses the clear before your yes, naming the file and the
  way out. When the store holds others by the time of your yes, or can't be read, the
  clear is refused and nothing changes.
- A hold sends one notice through comms, under `browsers`, to `notify.to`. An agent's
  open record and audit lines carry its comms name, or `unknown` without comms.
- `moxi browsers record-network NAME --label LABEL`, your act, records the network this
  computer is on now for a profile, by the link address of each address family's web
  route's router; an agent's open needs this computer on one of the profile's networks,
  and a browser an agent has open closes when its route goes through another router.
  A profile whose sites are all on this computer isn't checked, and any other is, also
  for an open at `localhost`; a route with no router, as a full-tunnel VPN's, can't be
  recorded and refuses. An agent's browser starts with no proxy (`--no-proxy-server`),
  so the system's own proxy settings don't carry its traffic; yours keeps them. `networks` entries are now checked as
  `{ label, link, routers, at }`. `show` names them, and the doctor gains a `network`
  row.
- The profile-open guard covers Grok: its run_terminal_command and monitor (read in sh,
  and on Windows in PowerShell too), write and search_replace, and an MCP
  `browser_navigate` or `browser_tabs` run through use_tool, the main agent's and each
  subagent's. An agent's open in a Grok session is still refused, naming what is
  missing: turns' Grok hook in place and naming the guard's tools, Grok listing it, and
  the Grok version turns tested come first; with all three, nothing can yet read which
  toolset and which route the session runs. Run `moxi install turns` again after
  installing this version, so that Grok's hook names the guard's tools.
- `moxi browsers shim`, a person act, writes PATH shims for `playwright-cli` and the
  Chrome and Chromium programs on PATH, and prints the line that puts their folder first.
  On Windows each is a copy of the new `moxi-browsers-shim` launcher.
  Each shim judges its run by the profile-open guard's launch and driver rules, through
  the new `guard.judge_program`, which reads the argv, the driver's store, endpoint and
  config variables and its default config files, then runs the real program past the
  shim folder. The doctor gains a `shim` row. In a call too long to check whole, the
  guard now places the files `tee`, `truncate` and `sed -i` write as it does a removal's.
- `open` and the deny list read an address as the browser does: an http or https
  address that could be read two ways (a backslash, a user part, an escape or other
  letters in the host, a space or a control character, no `//` after the scheme) is
  refused, and `.` and `..` path segments are resolved before the lists compare it.
- `moxi browsers open NAME URL --person` opens a profile's browser on your own screen, to
  sign in by hand: your act, checked like every other (the profile, its holds, its sites
  and the challenge list, the copy checks, `extra_args` and the binary). The browser
  starts as the binary itself with browsers' own switches, the automation feature off, no
  proxy variable and no debugging port, and a small process of the open's own stays with
  it, so it outlives the command and its profile is released when it ends. An agent's
  `open` opens a profile on a display of its own, with its pages watched, once the
  person has set it up: the profile-open guard on and covering its session, this
  computer among the profile's machines and on one of its networks, and a separate
  display (none on macOS); until then it is refused, naming each missing piece and the
  command for it. A `--password-store` in `extra_args` that the store can't use is refused at
  open. When an agent's session ends, turns tells browsers, which closes its browser.
  `repair-audit` closes every agent's browser first. The doctor gains an open row.
- The profile-open guard, `browsers.profile-open`, which turns runs while
  `guard.profile_open` is on (it ships off): it refuses an agent's Claude Code, Codex,
  OpenCode or Pi tool call that would change browsers' config or state by hand, launch or
  attach to a registered profile's browser outside `moxi browsers`, copy a signed-in store,
  or send a profile's browser to a denied page or outside its sites. `moxi browsers`
  itself passes, so its own gate decides a person act. `guard.ready` says whether an
  agent's open in a session is covered, and the doctor gains a `guard` row. A removal
  in a call too long to check whole is refused when only running it can say where it
  points; run such a call in parts.
- `moxi browsers`, the module's command: `add` registers a Google Chrome or Chromium store
  as a profile once it passes the copy checks (one `Default` user folder, no account also
  signed in to your own stores or another profile's) and records this computer's id;
  `list`, `show` and `audit` read; `retire`, `clear` (with `--signed-in-by-hand` to accept
  an account you signed in to by hand), `close` and `repair-audit` complete the set. `add`,
  `retire`, `clear` and `repair-audit` are the person's: run at their own terminal they act
  at once, and from anywhere else they change nothing, exit 3 and print the command to run.
  The doctor gains rows for the registered profiles, unregistered signed-in stores and
  moved folders.
- browsers makes the separate display an agent's browser runs on, headed and never on the
  person's screen: on Linux an Xvfb of the open's own, found at its usual places and never
  on the PATH, that only a program holding its private key may use; on Windows a desktop
  of the open's own that is never switched to; on macOS none, so an agent's open there is
  refused, saying why. A display and the programs started on it end when the process that
  made it ends, a start that fails leaves nothing, and a display left behind is ended by
  its recorded process. Its doctor row says whether a display can be made here and which
  are in use.
- browsers keeps each profile's state: a mutex taken before the audit's, a whole open
  record, and the recovery of an open left behind, which ends its recorded processes,
  refuses a store in use or a browser lock it can't explain, and removes a crashed
  browser's stale lock links. Holds are kept in the audit and a hold file read as one, so a
  crash or a lost file opens nothing; a clear names exactly the holds that stand. The
  audit's repair keeps the damaged file, starts a new history and holds every registered
  profile; an unfinished repair keeps opens refused. A damaged hold file keeps its profile
  shut until the same repair keeps the file and holds the profile. It adds the built-in deny and
  challenge URL lists, checks `deny.urls` and `challenge.urls` as patterns, and its
  doctor rows show holds, opens and the audit.
- browsers has the gate every person act goes through: the person's own command at their
  own terminal, by Moxi's terminal test with no agent session found above it, acts at once
  and gives the approval its audit line keeps. Any other caller is refused with exit 3,
  nothing changes, and the exact command for the person to run is printed, quoted for a
  POSIX shell or for PowerShell, which reads it alike in Windows PowerShell 5.1 and in
  PowerShell 7. `moxi browsers add`, `retire`, `clear` and `repair-audit` go through it,
  and so does a `close` of a browser someone else opened.
- browsers works out its config file, state and data folders from the OS account alone,
  never from the environment, and refuses to act while the environment places one of them
  elsewhere, naming the folder, both places and the folder variables that are set. A
  person who moved Moxi's or the XDG folders can't use browsers in this version. It finds
  the agent session above a process through turns, the caller being unplaced without turns
  or a session, and reads its policy from the account's config file at each use.
- browsers declares its settings: the profile-open guard's switch (off), where holds are
  sent, extra deny and challenge pages, the pace, the doctor's extra folders, the engines'
  binaries and one table per profile. Its config check refuses a profile with no site, an
  unknown engine, a store shared with or inside another profile's, and an `extra_args`
  entry that is no switch or that announces automation, sets the debugging, or changes the
  store, the traffic's way or the page. It adds the record types of an open and of an audit line with
  the approval it keeps, and an optional `turns` extra. Nothing acts on these yet.
- The moxi-browsers package is added. It registers the browsers module and offers no
  command or setting.
