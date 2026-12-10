import type { Register } from 'claude-code'

// Vör-meter: schrijft hoeveel van de limieten van het abonnement is gebruikt naar een klein JSON-bestand.
// Alleen lezen en één bestand schrijven; het mod verandert niets aan wat Claude doet.
// De waakhond en het verbruiksboek van Vör lezen dit bestand (gewone code, geen tokens).
// Het bestand wordt alleen geschreven waar de map van Vör bestaat (de LXC); op andere machines doet de mod niets.

const MAP = '/var/lib/vor'
const BESTAND = `${MAP}/limiet.json`

const GEBRUIK = `${MAP}/skill-gebruik-`

export const register: Register = on => {
  // Een skill die Claude laadt: één klein bestand per aanroep. De code van Vör telt ze in de slaapfase en ruimt ze op.
  on('tool.call', { tool: 'Skill' }, async ($, e, next) => {
    try {
      const naam = String((e as { skill?: unknown }).skill ?? '').replace(/[^a-z0-9-]/g, '')
      if (naam) {
        await $.fs.stat(MAP)
        const nu = await $.clock.now()
        await $.fs.write(`${GEBRUIK}${nu}-${naam}-${String(e.tool_use_id).replace(/[^A-Za-z0-9_-]/g, '')}.json`,
          JSON.stringify({ skill: naam, tijd: new Date(nu).toISOString() }))
      }
    } catch {
      // Een meter mag een aanroep nooit storen.
    }
    return next(e)
  })

  on('session.measure', async ($, e, next) => {
    if (e.changed.includes('rateLimits') && e.rateLimits.length > 0) {
      try {
        await $.fs.stat(MAP)
        const nu = await $.clock.now()
        const inhoud = {
          bijgewerkt: new Date(nu).toISOString(),
          vensters: e.rateLimits.map(v => ({
            soort: v.kind,
            procent: v.percentUsed,
            reset: v.resetsAt ?? null,
          })),
        }
        await $.fs.write(BESTAND, JSON.stringify(inhoud))
      } catch {
        // Geen map of geen schrijfrecht: niets doen. Een meter mag nooit een sessie storen.
      }
    }
    return next(e)
  })
}
