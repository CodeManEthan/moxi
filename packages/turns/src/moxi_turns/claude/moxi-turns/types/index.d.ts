// The runner's contract: the values it keeps in $.state, written by the runner alone.
// The gate (moxi-turns-gate) reads `endpoint` and `command`; the runner reads `record` back
// after a reload. A /clear empties $.state; the runner writes the endpoint's path again at
// every SessionStart and before each submit, and the record at every SessionStart.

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

/** The last SessionStart's session id and transcript path, which a runner loaded again in
 *  the same session sends its new endpoint. */
export type MoxiTurnsRecord = {
  session_id: string
  transcript_path: string
}

declare module 'claude-code' {
  interface PluginState {
    'moxi-turns': {
      endpoint: MoxiTurnsEndpoint | null
      command: MoxiTurnsCommand | null
      record: MoxiTurnsRecord
    }
  }
}
