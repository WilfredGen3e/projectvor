import type { Register } from 'claude-code'

// Vör meter: writes how much of the subscription limits has been used to a small JSON file.
// Read-only apart from that one file; the mod changes nothing about what Claude does.
// Vör's watch and its usage ledger read this file (plain code, no tokens).
// The file is only written where Vör's directory exists (the LXC); on other machines the mod does nothing.

const DIR = '/var/lib/vor'
const FILE = `${DIR}/limit.json`

const USAGE = `${DIR}/skill-usage-`

export const register: Register = on => {
  // A skill that Claude loads: one small file per call. Vör's code counts them in the sleep phase and cleans up.
  on('tool.call', { tool: 'Skill' }, async ($, e, next) => {
    try {
      const name = String((e as { skill?: unknown }).skill ?? '').replace(/[^a-z0-9-]/g, '')
      if (name) {
        await $.fs.stat(DIR)
        const now = await $.clock.now()
        await $.fs.write(`${USAGE}${now}-${name}-${String(e.tool_use_id).replace(/[^A-Za-z0-9_-]/g, '')}.json`,
          JSON.stringify({ skill: name, time: new Date(now).toISOString() }))
      }
    } catch {
      // A meter must never disturb a call.
    }
    return next(e)
  })

  on('session.measure', async ($, e, next) => {
    if (e.changed.includes('rateLimits') && e.rateLimits.length > 0) {
      try {
        await $.fs.stat(DIR)
        const now = await $.clock.now()
        const content = {
          updated: new Date(now).toISOString(),
          windows: e.rateLimits.map(v => ({
            kind: v.kind,
            percent: v.percentUsed,
            reset: v.resetsAt ?? null,
          })),
        }
        await $.fs.write(FILE, JSON.stringify(content))
      } catch {
        // No directory or no write permission: do nothing. A meter must never disturb a session.
      }
    }
    return next(e)
  })
}
