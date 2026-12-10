import type { Register } from 'claude-code'

// Vör-meter: schrijft hoeveel van de limieten van het abonnement is gebruikt naar een klein JSON-bestand.
// Alleen lezen en één bestand schrijven; het mod verandert niets aan wat Claude doet.
// De waakhond en het verbruiksboek van Vör lezen dit bestand (gewone code, geen tokens).
// Het bestand wordt alleen geschreven waar de map van Vör bestaat (de LXC); op andere machines doet de mod niets.

const MAP = '/var/lib/vor'
const BESTAND = `${MAP}/limiet.json`

export const register: Register = on => {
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
