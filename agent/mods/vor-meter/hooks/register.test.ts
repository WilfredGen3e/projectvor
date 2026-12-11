import { expect, test } from 'claude-code/testing'

const MEASUREMENT = {
  context: { window: 200000 },
  rateLimits: [
    { kind: 'five_hour', percentUsed: 41.5, resetsAt: '2026-12-10T12:00:00Z' },
    { kind: 'seven_day', percentUsed: 18, resetsAt: '2026-12-14T00:00:00Z' },
  ],
  changed: ['rateLimits'],
} as never

test('writes the percentages where Vör\'s directory exists', async ($, on) => {
  on('session.measure', (_, e) => ({ changed: (e as { changed: never }).changed }) as never)
  const written: Record<string, string> = {}
  on('fs.stat', () => ({ value: { size: 0 } }) as never)
  on('fs.write', (_, e) => {
    written[(e as { path: string }).path] = (e as { text: string }).text
    return { value: undefined } as never
  })
  on('clock.now', () => ({ value: Date.UTC(2026, 11, 10, 9, 0, 0) }) as never)

  await $.session.measure(MEASUREMENT)

  const content = JSON.parse(written['/var/lib/vor/limit.json'])
  expect(content.updated).toBe('2026-12-10T09:00:00.000Z')
  expect(content.windows).toEqual([
    { kind: 'five_hour', percent: 41.5, reset: '2026-12-10T12:00:00Z' },
    { kind: 'seven_day', percent: 18, reset: '2026-12-14T00:00:00Z' },
  ])
})

test('does nothing without a directory and never breaks a session', async ($, on) => {
  on('session.measure', (_, e) => ({ changed: (e as { changed: never }).changed }) as never)
  let isWritten = false
  on('fs.stat', () => {
    throw new Error('ENOENT')
  })
  on('fs.write', () => {
    isWritten = true
    return { value: undefined } as never
  })

  await $.session.measure(MEASUREMENT)
  expect(isWritten).toBe(false)
})

test('writes nothing when the limits did not move', async ($, on) => {
  on('session.measure', (_, e) => ({ changed: (e as { changed: never }).changed }) as never)
  let isWritten = false
  on('fs.stat', () => ({ value: { size: 0 } }) as never)
  on('fs.write', () => {
    isWritten = true
    return { value: undefined } as never
  })

  await $.session.measure({ ...(MEASUREMENT as object), changed: ['context'] } as never)
  expect(isWritten).toBe(false)
})

test('writes a small file per loaded skill', async ($, on) => {
  const written: Record<string, string> = {}
  on('tool.call', () => ({ result: 'ok' }) as never)
  on('fs.stat', () => ({ value: { size: 0 } }) as never)
  on('fs.write', (_, e) => {
    written[(e as { path: string }).path] = (e as { text: string }).text
    return { value: undefined } as never
  })
  on('clock.now', () => ({ value: Date.UTC(2026, 11, 10, 9, 0, 0) }) as never)

  await $.tool.call({ tool: 'Skill', skill: 'agreements', tool_use_id: 'toolu_1' } as never)

  const key = Object.keys(written).find(k => k.startsWith('/var/lib/vor/skill-usage-'))
  expect(key).toContain('-agreements-toolu_1.json')
  expect(JSON.parse(written[key as string]).skill).toBe('agreements')
})
