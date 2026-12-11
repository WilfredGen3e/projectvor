# Vör — Geheugenarchitectuur en opslagspecificatie

Versie 2026-12-09. Hoort bij [`prd.md`](prd.md).


> **Toolnamen.** De MCP-tools heten Engels; deze spec gebruikt in de tekst nog de oude namen. Vertaling: `onthoud` = `remember`,
> `zoek` = `search`, `lees` = `read`, `bevestig` = `confirm`, `relateer` = `relate`, `conflicten` = `conflicts`,
> `los_conflict` = `resolve_conflict`, `vergeet` = `forget`, `dagboek` = `journal`, `zoek_gesprek` = `search_conversations`,
> `zoek_skill` = `search_skills`, `plan_taak` = `schedule_task`; `inbox` blijft. Parameters en waarden zijn nog Nederlands
> (ADR 0012).

## 1. Principes

- **Markdown is de waarheid.** Databases en indexen zijn afgeleid en altijd opnieuw op te bouwen.
- **Eén feit per notitie.** Makkelijker te vergelijken, bevestigen en weerspreken.
- **Code rekent, Claude oordeelt.** Claude beoordeelt of kennis nieuw, gelijk, aanvullend of tegenstrijdig is;
  scores en verval berekent `vor-mcp`.
- **Niets verdwijnt stil.** Tegenspraak wordt voorgelegd; wat vervaagt gaat naar het archief.
- **Klein laden, gericht ophalen.** Bij de start alleen een compacte index.
- **Alles in git.**

## 2. Bestandsformaten

| Wat | Formaat | Bron van waarheid? |
| --- | --- | --- |
| Notities | Markdown + YAML-frontmatter | Ja |
| Configuratie | YAML (`.vor/config.yaml`) | Ja |
| Logboek | JSONL, één bestand per maand | Ja |
| Zoekindex, relatiegraaf, tellers | SQLite met FTS5 (`.vor/index.db`) | Nee |
| Embeddings (fase 6) | Vectortabel in dezelfde SQLite | Nee |

UTF-8, LF, datums ISO 8601, tijden met tijdzone.

## 3. Mappenstructuur (`/srv/vor-brain`)

```
INDEX.md        # gegenereerd
inbox/          # ruwe invoer, nog niet verwerkt
kennis/         # K-  feiten
voorkeuren/     # V-
inzichten/      # I-  patronen en conclusies
beslissingen/   # B-  besluit + reden
lessen/         # L-  wat Vör leerde over zijn eigen werk
mensen/         # P-
projecten/      # J-
dagboek/        # D-  één per dag
bronnen/        # S-  waar kennis vandaan komt
archief/        # vervaagd of vervangen, zelfde ID
.vor/           # config.yaml, counter.json, index.db (gitignored), log/JJJJ-MM.jsonl
```

## 4. ID's

Letter plus zes cijfers (`K-000123`); dagboek op datum (`D-2026-12-09`). Nooit hergebruikt of gewijzigd.
Bestandsnaam = ID + slug (`K-000123-proxmox-vm-disks-nfs.md`). Links verwijzen altijd naar het ID. Nummers
alleen uitgegeven door `vor-mcp` via `.vor/counter.json`. Bij samenvoegen blijft het oudste ID; het andere
krijgt `status: samengevoegd` en `vervangen_door`.

| Voorvoegsel | Type | Vervalt? |
| --- | --- | --- |
| K | Kennis | Ja |
| V | Voorkeur | Ja, langzaam |
| I | Inzicht | Ja, snel |
| B | Beslissing | Nee |
| L | Les | Ja |
| P | Persoon | Nee |
| J | Project | Nee (wel status) |
| S | Bron | Nee |
| D | Dagboek | Nee |

## 5. Notitieformaat

```markdown
---
id: K-000123
schema_versie: 1
type: kennis
titel: VM-disks staan op NFS-share van oude pc
kader: homelab
onderwerpen: [proxmox, opslag]
synoniemen: [NAS, schijf]
zekerheid: 0.72
bevestigingen: 4
herkomst: gebruiker_terloops
status: actief
aangemaakt: 2026-12-08
laatst_bevestigd: 2026-12-20
laatst_gebruikt: 2026-12-22
bronnen: [S-000041, S-000057]
relaties:
  - {soort: hoort_bij, doel: J-000002}
---
De VM-disks van het cluster staan op een NFS-share van een oude pc.

Zie ook [[J-000002]].
```

| Veld | Wie schrijft |
| --- | --- |
| `id`, `zekerheid`, `bevestigingen`, `tegenbewijs`, `status`, datums, `bronnen`, `vervangen_door` | Alleen `vor-mcp` |
| `type`, `titel`, `kader`, `onderwerpen`, `synoniemen`, `herkomst`, `relaties` | Claude, via de tools |

`onderwerpen` komen uit een vaste lijst in `config.yaml` (lege lijst = vrij). Personen, projecten, bronnen en
dagboek hebben geen zekerheidsvelden.

Statussen: `actief`, `tegenbewijs` (telt als tegenbewijs, nog geen conflict), `conflict`, `vervangen` en
`gearchiveerd` (beide in `archief/`), `samengevoegd`.

`laatst_gebruikt` wordt niet bij elke `zoek` of `lees` in het bestand gezet (dat zou elke leesactie een
commit maken). Gebruik staat in het logboek en de index; de slaapfase schrijft het terug.

## 6. Relaties

Getypeerd in de frontmatter (voor de graaf) en als `[[ID]]` in de tekst (voor de lezer). Eén kant opslaan;
de omgekeerde richting berekent de index.

| Soort | Betekenis | Omgekeerd |
| --- | --- | --- |
| `hoort_bij` | Deel van project/onderwerp | `bevat` |
| `over` | Gaat over een persoon | `genoemd_in` |
| `ondersteunt` | Maakt een andere notitie waarschijnlijker | `ondersteund_door` |
| `weerspreekt` | Tegenspraak | `weersproken_door` |
| `volgt_uit` | Afgeleid uit | `leidt_tot` |
| `vult_aan` | Aanvulling op een bestaande notitie | `aangevuld_door` |
| `vervangt` | Nieuwere versie | `vervangen_door` |
| `besloten_op_basis_van` | Reden achter een beslissing | `basis_voor` |
| `bron` | Herkomst | `bron_van` |

Regels: alleen deze soorten (nieuwe via `config.yaml`); `weerspreekt` zet beide op `status: conflict`;
inzichten moeten minstens één `volgt_uit` hebben; dagboeknotities linken naar wat die dag geleerd of besloten is.

## 7. Zekerheid

| Herkomst | Startwaarde |
| --- | --- |
| `gebruiker_expliciet` | 0,90 |
| `gebruiker_terloops` | 0,50 |
| `extern` | 0,40 |
| `afgeleid` | 0,30 |

Bronnen zijn S-ID's, behalve wat de gebruiker zelf zegt (`gesprek:JJJJ-MM-DD`) en eigen conclusies
(`afgeleid:JJJJ-MM-DD`). Zo telt herhaling door de gebruiker op een andere dag als bevestiging, op dezelfde
dag niet. Een URL of documentnaam als bron wordt automatisch een bronnotitie (S-).

Bevestiging uit een nieuwe, onafhankelijke bron: `z_nieuw = z + (1 − z) × 0,3`
(0,50 → 0,65 → 0,76 → 0,83). Dezelfde bron telt één keer. Expliciete bevestiging door de gebruiker: minimaal
0,95. Een inzicht is nooit zekerder dan de zwakste notitie waaruit het volgt (`volgt_uit` is verplicht).

Tegenspraak: beide notities op `conflict`; na de keuze van de gebruiker krijgt de winnaar 0,95 en gaat de
verliezer naar `vervangen`.

## 8. Nieuwe kennis verwerken

Elke invoer gaat via `onthoud`. De server zoekt eerst notities van hetzelfde type die erop lijken
(trigram-Jaccard ≥ `gelijkenis_drempel`, standaard 0,30). Zijn die er, dan antwoordt hij `controleer` met
maximaal drie kandidaten en roept Claude `onthoud` opnieuw aan met een `oordeel` en `doel`. Zo oordeelt
Claude en rekent de server. Zonder kandidaten is de uitkomst direct *nieuw*.

Vier uitkomsten:

1. **Nieuw** → aanmaken met startwaarde per herkomst.
2. **Zelfde feit** → bevestigen, zekerheid omhoog.
3. **Aanvulling** → nieuwe notitie met relatie naar de oude.
4. **Tegenspraak** → bij sterke kennis (effectief > `sterk_drempel`, 0,80) eerst als tegenbewijs tellen
   (status `tegenbewijs`) tot `tegenbewijs_drempel` (2) is bereikt; anders, of als de gebruiker het expliciet
   zegt, direct conflict. De gebruiker kiest; `los_conflict(winnaar, verliezer)` voert het uit. Bevestigen telt voor de hele winnende notitie; noemt de gebruiker minder, dan geeft Vör `tekst` mee met alleen wat hij zei, of vraagt open door.

Bij twijfel tussen zelfde en aanvulling: aanvulling. Daarna altijd loggen en committen.

## 9. Vergeten en slaapfase

De opgeslagen zekerheid verandert niet door tijd. Bij gebruik: `z_effectief = z × 0,5 ^ (d / h)`, met *d*
dagen sinds `laatst_bevestigd` en *h* de halveringstijd.

| Type | Halveringstijd |
| --- | --- |
| Beslissing, persoon, project, bron, dagboek | geen |
| Voorkeur | 540 dagen |
| Kennis | 365 dagen |
| Les | 240 dagen |
| Inzicht | 120 dagen |

Slaapfase, elke nacht 03:00 (`scripts/vor-night`). Stap 1, 3, 4 en 6 rekent `vor sleep` zonder model; de
archivaris (Haiku) doet alleen inbox en dubbelen, en wordt alleen gestart als daar werk voor is:

1. Inbox verwerken.
2. Dubbelen zoeken (gelijkenis ≥ `dubbel_drempel`, 0,60 → Claude oordeelt; samenvoegen houdt het oudste ID,
   zet relaties om en archiveert het andere als `samengevoegd`).
3. Archiveren: effectief < 0,20 én 180 dagen ongebruikt.
4. Conflicten verzamelen voor de briefing.
5. Maximaal drie inzichten voorstellen (`afgeleid`).
6. `laatst_gebruikt` terugschrijven, `INDEX.md`, export (`.tar.gz`, laatste zeven) en beheerpagina maken,
   committen.

Verwerkte inboxberichten gaan naar `inbox/verwerkt/JJJJ-MM/`; niets wordt gewist.

Gearchiveerde notities blijven doorzoekbaar en komen terug bij een nieuwe bevestiging.

## 10. Index en laden

Bij sessiestart alleen `CLAUDE.md` + `INDEX.md` (max. circa 8 kB). `INDEX.md` bevat: kernvoorkeuren en
-feiten, lopende projecten, per onderwerp de drie sterkste notities, open conflicten, recente lessen.

Zoeken: FTS5 met trigram-tokenizer (Nederlands heeft geen stemmer in FTS5), ook over `synoniemen`.
`zoek` geeft max. 10 resultaten met ID, titel, effectieve zekerheid en eerste zin. Elke gebruikte treffer
zet `laatst_gebruikt`. De slaapfase indexeert ook Claude Code-sessies voor `zoek_gesprek`.

## 11. Logboek en git

Logregel (`.vor/log/2026-12.jsonl`):

```json
{"t":"2026-12-20T21:14:03+01:00","actie":"bevestig","id":"K-000123","bron":"S-000057","zekerheid_voor":0.65,"zekerheid_na":0.76,"door":"claude","sessie":"2026-12-20-avond"}
```

Acties: `aanmaak`, `bevestig`, `aanvulling`, `conflict`, `besluit_conflict`, `samenvoeg`, `archiveer`,
`herstel`, `relateer`, plus `zoek` en `lees` voor de monitoring.

Git: één commit per actie of per nachtelijke ronde (`vor: <actie> <ID>`); geen remote; `index.db` in
`.gitignore`; `vor rebuild` maakt de index opnieuw; handmatige wijzigingen worden bij de volgende sessie
ingelezen.

Terugdraaien: `vor brain log` toont de historie (`--zoek slaapfase` voor alleen de nachtelijke rondes);
`vor brain revert <commit>` draait één commit terug als nieuwe commit (`--dry-run` toont eerst wat er gebeurt). Logboek en
ID-teller blijven staan, zodat gebruik niet verloren gaat en ID's nooit hergebruikt worden. Daarna wordt de index herbouwd.
Een conflict met latere wijzigingen of ongecommitte handmatige wijzigingen breekt af zonder iets te veranderen.

## 12. Rechten

| Actie | Claude | vor-mcp | Gebruiker |
| --- | --- | --- | --- |
| Notitie aanmaken | via `onthoud` | ID en startwaarde | ja |
| Inhoud wijzigen | via tool, gelogd | — | ja |
| Zekerheid, bevestigingen, datums | nooit | alleen hier | via bevestigen/corrigeren |
| Conflict beslissen | nooit (alleen `los_conflict` na de keuze) | voert uit | altijd |
| Verwijderen | nooit (wel archiveren); `vergeet(ids, reden)` alleen nadat de gebruiker dat zei | archiveert | ja |
| `CLAUDE.md` / `config.yaml` | voorstel | — | ja |

Tekst die op een wachtwoord, token of sleutel lijkt, weigert `vor-mcp` altijd.

Claude Code heeft geen schrijfrechten op de brain-map; ook dagboek en inbox lopen via `dagboek` en `onthoud`.
`vor-mcp` gebruikt een schrijfslot.

## 13. Kennistheorie — voorstellen (nog te besluiten)

| Denker | Inzicht | Voorstel |
| --- | --- | --- |
| Luhmann | Notitiesysteem als gesprekspartner; gedachtelijnen plus verre verwijzingen | Relatie `volgt_op`; wekelijks één verrassend verband |
| Nonaka | Stille kennis expliciet maken | Doorvragen; verplicht veld `reden` bij beslissingen |
| Granovetter | Nieuwe informatie via zwakke banden | Brugnotities markeren, trager laten vervallen |
| Latour | Kennis verandert bij elke vertaling | Herkomstketen bijhouden; bronnen als notities |
| Bartlett | Herinneringen drijven af naar schema's | Veld `origineel` met letterlijke woorden; herschrijving telt niet als bevestiging |
| Halbwachs | Herinneren binnen sociale kaders | Veld `kader` (al overgenomen) |
| Wegner | Weten wie wat weet | Relatie `weet_waar` naar externe kennis |
| Kuhn | Afwijkingen stapelen zich op tot een kanteling | Tegenbewijs tegen sterke kennis eerst optellen (al opgenomen in §8) |

## 14. Startwaarden om te toetsen

Versterkingsfactor 0,3; startwaarden per herkomst; halveringstijden; archiefdrempel 0,20 / 180 dagen;
FTS5-drempel voor dubbelen (nog te bepalen); max. 8 kB startcontext. Alles staat in `config.yaml` en wordt na
de nulmeting bijgesteld.

## Kaderfilter per sessie (ADR 0007)

`VOR_SCOPES="gezin,homelab"` beperkt een sessie van `vor-mcp` en de `vor`-opdrachtregel tot die kaders. Een
notitie buiten het filter bestaat voor die sessie niet: `zoek`, `lees` (ook relaties), `onthoud` (kandidaten, `doel`,
`volgt_uit`), `bevestig`, `relateer`, `los_conflict`, `vergeet`, `conflicten` en de index negeren haar, met dezelfde melding als
bij een onbekend ID. Dagboek en bronnen kennen geen kader en zijn alleen voor de eigenaar. Niet gezet betekent alles;
gezet maar leeg betekent niets; een onbekend kader is een fout. `vor index-text` maakt de index voor de startcontext
van zo'n sessie; het volledige `INDEX.md` blijft voor de eigenaar en wordt ook na een schrijfactie van een beperkte
sessie volledig bijgewerkt.
