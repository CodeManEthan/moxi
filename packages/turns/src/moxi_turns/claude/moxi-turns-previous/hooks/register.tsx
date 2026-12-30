// moxi-turns-previous, turns' plugin for /previous.
//
// It is a plugin of its own, beside the runner (moxi-turns) and the gate (moxi-turns-gate),
// because Claude Code refuses a whole hooks module that names an event it does not know,
// and the pane it draws in needs a Claude Code that has panes (2.1.351 or newer). turns
// installs and loads it only on such a Claude Code; on an older one it is never loaded,
// and the runner and the gate are loaded the same either way.

import type { Register } from 'claude-code'

export const register: Register = on => {
  on('session.start', async ($, e, next) => next(e))
}
