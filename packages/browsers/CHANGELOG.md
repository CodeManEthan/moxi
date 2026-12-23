# Changelog

## Unreleased

- browsers has the gate every person act goes through: the person's own command at their
  own terminal, by Moxi's terminal test with no agent session found above it, acts at once
  and gives the approval its audit line keeps. Any other caller is refused with exit 3,
  nothing changes, and the exact command for the person to run is printed, quoted for a
  POSIX shell or for PowerShell. No command uses it yet.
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
