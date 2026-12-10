import { expect, test } from 'claude-code/testing'

const MEET = {
  context: { window: 200000 },
  rateLimits: [
    { kind: 'five_hour', percentUsed: 41.5, resetsAt: '2026-12-10T12:00:00Z' },
    { kind: 'seven_day', percentUsed: 18, resetsAt: '2026-12-14T00:00:00Z' },
  ],
  changed: ['rateLimits'],
} as never

test('schrijft de percentages weg waar de map van Vör bestaat', async ($, on) => {
  on('session.measure', (_, e) => ({ changed: (e as { changed: never }).changed }) as never)
  const geschreven: Record<string, string> = {}
  on('fs.stat', () => ({ value: { size: 0 } }) as never)
  on('fs.write', (_, e) => {
    geschreven[(e as { path: string }).path] = (e as { text: string }).text
    return { value: undefined } as never
  })
  on('clock.now', () => ({ value: Date.UTC(2026, 11, 10, 9, 0, 0) }) as never)

  await $.session.measure(MEET)

  const inhoud = JSON.parse(geschreven['/var/lib/vor/limiet.json'])
  expect(inhoud.bijgewerkt).toBe('2026-12-10T09:00:00.000Z')
  expect(inhoud.vensters).toEqual([
    { soort: 'five_hour', procent: 41.5, reset: '2026-12-10T12:00:00Z' },
    { soort: 'seven_day', procent: 18, reset: '2026-12-14T00:00:00Z' },
  ])
})

test('doet niets zonder map en laat een sessie nooit stuklopen', async ($, on) => {
  on('session.measure', (_, e) => ({ changed: (e as { changed: never }).changed }) as never)
  let isGeschreven = false
  on('fs.stat', () => {
    throw new Error('ENOENT')
  })
  on('fs.write', () => {
    isGeschreven = true
    return { value: undefined } as never
  })

  await $.session.measure(MEET)
  expect(isGeschreven).toBe(false)
})

test('schrijft niets als de limieten niet bewogen zijn', async ($, on) => {
  on('session.measure', (_, e) => ({ changed: (e as { changed: never }).changed }) as never)
  let isGeschreven = false
  on('fs.stat', () => ({ value: { size: 0 } }) as never)
  on('fs.write', () => {
    isGeschreven = true
    return { value: undefined } as never
  })

  await $.session.measure({ ...(MEET as object), changed: ['context'] } as never)
  expect(isGeschreven).toBe(false)
})

test('schrijft per geladen skill een klein bestand weg', async ($, on) => {
  const geschreven: Record<string, string> = {}
  on('tool.call', () => ({ result: 'ok' }) as never)
  on('fs.stat', () => ({ value: { size: 0 } }) as never)
  on('fs.write', (_, e) => {
    geschreven[(e as { path: string }).path] = (e as { text: string }).text
    return { value: undefined } as never
  })
  on('clock.now', () => ({ value: Date.UTC(2026, 11, 10, 9, 0, 0) }) as never)

  await $.tool.call({ tool: 'Skill', skill: 'afspraken', tool_use_id: 'toolu_1' } as never)

  const sleutel = Object.keys(geschreven).find(k => k.startsWith('/var/lib/vor/skill-gebruik-'))
  expect(sleutel).toContain('-afspraken-toolu_1.json')
  expect(JSON.parse(geschreven[sleutel as string]).skill).toBe('afspraken')
})
