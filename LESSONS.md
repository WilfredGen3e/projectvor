# Lessons learned

Korte lessen uit het bouwen van Vör. Nieuwste bovenaan. Per les: wat er gebeurde, en wat we voortaan doen.

## 2026-12-09

- **`gh pr create` werkt niet vanuit Claude-sessies (GraphQL geblokkeerd).** Voortaan PR's openen via de
  REST API: `gh api repos/<owner>/<repo>/pulls -f title=… -f head=… -f base=main -f body=…`.
- **MCP SDK 2.x heeft FastMCP hernoemd.** `from mcp.server.fastmcp import FastMCP` bestaat niet meer; het is
  `from mcp.server.mcpserver import MCPServer`. Voortaan: versie vastzetten (`mcp>=2.3,<3`) en bij een
  nieuwe major eerst de API controleren.
- **Shell-ketens met `;` lopen door na een fout.** Een `rsync` ontbrak; door een `;` in de keten werd daarna
  in de verkeerde map gecommit. Voortaan: alleen `&&` in ketens die schrijven of committen, en het doelpad
  controleren vóór `git commit`.
- **GitHub-toegang voor Claude vraagt de GitHub-app.** Een gekoppeld account geeft niet automatisch toegang
  tot nieuwe repo's; de app (github.com/apps/claude) moet op de repo geïnstalleerd zijn.
- **Publieke repo betekent: niets persoonlijks.** Namen, werkgever en links naar privédocs zijn uit het
  geraamte gehaald vóór de eerste push. Persoonlijke invulling hoort in `vor.yaml` (gitignored) en
  `vor-brain` (alleen op de LXC). Voortaan: vóór elke push `grep` op persoonlijke termen.
- **Commits op het GitHub-alias.** Auteur is `WilfredGen3e` met het noreply-adres, niet de echte naam.

## 2026-12-08

- **Een abonnement werkt alleen in de tools van Anthropic.** Harnesses van derden (zoals Hermes Agent) vragen
  een API-key; vandaar Claude Code als basis (ADR 0001).
- **Lichtgewicht is een ontwerpkeuze, geen afterthought.** Markdown + SQLite, geen Docker, geen vectordatabase;
  het echte knelpunt is de abonnementslimiet, niet de hardware.
