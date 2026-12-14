// The runner's contract: the values it keeps in $.state, written by the runner alone.
// The gate (moxi-turns-gate) reads `endpoint` and `command`; the runner reads `session`
// back after a reload. A /clear empties $.state; the runner writes the endpoint's path
// again at every SessionStart and before each submit, and the session record's
// `transcript_path` at every SessionStart.

/** Where the gate asks: the endpoint's mod.sock, or null with no endpoint. A runner prompt
 *  carries its window nonce on its first line; the gate asks the endpoint with it. */
export type MoxiTurnsEndpoint = {
  sock: string
}

/** The session command the runner queued (one at most), or null. */
export type MoxiTurnsCommand = {
  /** The request id the endpoint minted. */
  request: string
  name: 'clear' | 'exit' | 'compact'
  sock: string
}

/** The session record: what the runner keeps of one session across a reload of its
 *  module, which a runner loaded again in the same session sends its new endpoint. Each
 *  writer replaces only its own fields; a write for another session id starts it over. */
export type MoxiTurnsSession = {
  session_id: string
  /** The last SessionStart's transcript path. */
  transcript_path?: string
  /** The open main-loop turn's id, or null once it completed. */
  turn_id?: string | null
}

declare module 'claude-code' {
  interface PluginState {
    'moxi-turns': {
      endpoint: MoxiTurnsEndpoint | null
      command: MoxiTurnsCommand | null
      session: MoxiTurnsSession
    }
  }
}
