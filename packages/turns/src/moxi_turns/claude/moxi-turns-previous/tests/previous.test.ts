// /previous's plugin: what it does at a session's start.

import { describe, expect, test } from 'claude-code/testing'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type E = any

describe('the plugin at the start', () => {
  test('a session starts through it untouched', async ($: E, on) => {
    const started: string[] = []
    on('session.start', async ($, e) => {
      started.push(e.cwd)
      return { cwd: e.cwd }
    })
    await $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true })
    expect(started).toEqual(['/work'])
  })
})
