// /previous's contract: the one value it keeps in $.state, written by this plugin alone.
// The pane reads it, so each change of page draws the pane again; a /clear empties it, and
// the pane then draws the page the plugin holds.

declare module 'claude-code' {
  interface PluginState {
    'moxi-turns-previous': {
      /** Bumped at each change of the page the pane shows. */
      drawn: number
    }
  }
}
