# Voortgang

Bijgewerkt: 2026-12-09. Elke werksessie werkt dit bestand bij (wat is gedaan, wat is de volgende stap).

## Werkwijze

- Claude bouwt alle code; de eigenaar raakt de code niet aan en merget alleen pull requests.
- Eén branch en één PR per onderdeel. Tests moeten slagen voordat een PR open gaat.
- Uitleg aan de eigenaar gaat stap voor stap: één stap, wachten op "gedaan", dan de volgende.

## Status per fase

| Fase | Status | Toelichting |
| --- | --- | --- |
| 0. Fundament | Bezig | Geraamte en installatie (wizard) klaar. LXC nog niet aangemaakt. |
| 1. Geheugenkern | Gebouwd, nog te testen | Alle geheugentools werken; toetsvragen en echte test nog niet. |
| 2. Assistent | Niet gestart | |
| 3. Leren | Deels | Slaapfase, beheerpagina en export gebouwd; lessen, skills en briefing nog niet. |
| 4. Overal bereikbaar | Niet gestart | |
| 5. Copilot | Niet gestart | |
| 6. Later | Niet gestart | |

## Gedaan

- 2026-12-08 — PRD en geheugenspecificatie opgesteld; naam Vör gekozen; ADR 0001–0004.
- 2026-12-09 — Persoonlijkheid en kaders vastgelegd (PRD §15).
- 2026-12-09 — Geraamte gepusht naar `main`: `vor-mcp` met negen tool-stubs, zekerheid, ID-teller en
  schrijfslot met tests (12 groen), `vor`-CLI (`status`, `persona build`), vier persona's, sjablonen zonder
  persoonlijke gegevens, `vor.yaml.example`, deploy-scripts, systemd, nginx, brain-template, `vor-melding`.
- 2026-12-09 — PRD, geheugenspecificatie, voortgang en lessen in de repo gezet (PR #1).
- 2026-12-09 — Installatie en instellen (PR #2): `install.sh`, `vor setup` (wizard: Claude-test, snel of
  uitgebreid, behouden/nalopen/opnieuw met back-up, geheimen onzichtbaar, `--non-interactive`),
  `vor apply` (werkmap buiten de repo, `--droog`, `--diff`), `vor check` (`--diep`), `vor over`. Sjablonen
  met `{{variabelen}}` en `{{#als}}`-blokken. ADR 0005. 32 tests groen; installatie getest als gewone gebruiker.
- 2026-12-09 — Claude merget voortaan zelf na groene tests (afspraak met de eigenaar).
- 2026-12-09 — Geheugenkern (PR #3): `onthoud` in twee stappen (ADR 0006) met de vier uitkomsten,
  `zoek` (FTS5-trigram, effectieve zekerheid), `lees`, `bevestig` (bron telt één keer, expliciet ≥ 0,95,
  herstel uit archief), `relateer`, `conflicten`, nieuwe tool `los_conflict`, `dagboek`; tegenbewijs tegen
  sterke kennis; plafond voor inzichten; weigeren van geheimen; logboek (JSONL), git-commit per actie,
  `INDEX.md` (max. 6 kB) na elke schrijfactie; index herbouwt vanzelf na handmatige wijzigingen.
  CLI: `vor zoek`, `vor lees`, `vor herbouw`. 57 tests groen. Ongeveer 80 ms per schrijfactie bij 1000 notities.
- 2026-12-09 — Slaapfase, beheerpagina en export (PR #4): `vor slaapfase` (archiveren, gebruik terugschrijven,
  `INDEX.md`, werklijst), archivaris alleen bij werk (`scripts/vor-nacht`), inbox (MCP-tool `inbox`,
  `vor inbox`), dubbelen en samenvoegen, export `.tar.gz` (laatste zeven, zonder `.git` en index),
  statische beheerpagina met alle meetgroepen uit PRD §4. 68 tests groen.
- 2026-12-09 — Runbook `docs/installatie-lxc.md` (PR #6), uit te voeren door een Claude-sessie op de node.
- 2026-12-09 — `vor update` (PR #7): `--controleer` (elke nacht, getoond op de beheerpagina), bijwerken
  met alleen fast-forward op `main` zonder lokale wijzigingen, pakket opnieuw installeren, `vor apply` en
  `vor check`, melding als systemd of nginx root vraagt, `--terug`. Versie 0.1.0. 74 tests groen.
- 2026-12-09 — LXC staat; inloggen werkt; `claude mcp list` toont `vor` verbonden. Fix (0.1.1): connectors
  van het claude.ai-account uit voor Vör, `Write`-regels vervangen door de bestaande `Edit`-regels.
- 2026-12-09 — Eerste echte test in de LXC: MCP-goedkeuring en SessionStart-hook werken, de vier
  uitkomsten van `onthoud` kloppen, deny-regels op het brein houden (Read/Edit). `zoek_gesprek` gebouwd
  (leest de sessies van Claude Code, zonder tool-uitvoer en denkblokken). 77 tests groen op de LXC.
- 2026-12-09 — Tijdzone in de setup: `tijdzone` in `vor.yaml` (standaard Europe/Amsterdam), gevraagd door
  `vor setup` (`--tijdzone`), `vor apply` maakt de slaapfase-timer daaruit, `vor check` meldt een afwijkende
  systeemtijdzone of timer met het commando om het te herstellen. 82 tests.
- 2026-12-09 — Telegram live: bot, token in `/etc/vor/vor.env`, `vor-melding` en tweerichtingsverkeer via de
  Channels-plugin getest (conflict opgelost via Telegram). Agent-unit met `PATH` voor Bun.
- 2026-12-09 — Conflicten: `los_conflict` kan `tekst` meekrijgen (alleen wat de gebruiker zei); werkregels en
  SOUL: open vragen in plaats van voorstellen. 84 tests (op macOS faalt de `timeout`-test).
- 2026-12-09 — PRD bijgewerkt met ideeën uit een video over een vergelijkbare agent: F-30 t/m F-33 en twee
  risico's; open besluit over partner/gezin.
- 2026-12-09 — Telegram live via de Channels-plugin voor de eigenaar. Besluit (ADR 0007): eigen brug met
  profielen per chat-ID in plaats van de plugin; PRD bijgewerkt (F-06, F-09, F-34).
- 2026-12-09 — Brug, stap 1: kaderfilter in `vor-mcp` (`VOR_KADERS`): zoek, lees, relaties, kandidaten,
  conflicten, index en CLI zien alleen de toegestane kaders; dagboek en bronnen alleen voor de eigenaar;
  `vor index-tekst` en de SessionStart-hook gebruiken het filter. Leeg of fout filter geeft niets. 98 tests.
- 2026-12-09 — Brug, stap 2: profielen in `vor.yaml` (`vor profiel lijst|toevoegen|verwijder`, wizard uitgebreid);
  `vor apply` maakt per profiel een eigen werkmap (`paden.profielen`) met eigen werkregels, alleen de
  toegestane kaders, `VOR_KADERS`, alleen geheugentools, zonder dagboek, specialisten, web of Telegram-plugin.
- 2026-12-09 — Profiel `gezin` getest op de LXC met een echte sessie: alleen dat kader in werkregels en index,
  Bash en dagboek geweigerd, geen tweede Telegram-lezer. De brug moet `--allowedTools` meegeven (zie LESSONS).
- 2026-12-09 — Brug, stap 3: koppelen. `koppelingen.json` in `/var/lib/vor` (rechten 600), koppelvenster van tien
  minuten, wachtende chat met code, akkoord of afwijzen door de eigenaar, `koppel-direct`, `loskoppel`, de
  laatste eigen chat blijft staan; `vor check` toont koppelingen. Het model kan niet koppelen (`vor profiel` staat
  op deny) en leest `/var/lib/vor` en `/etc/vor` niet. 118 tests.
- 2026-12-09 — Brug, stap 4a: de kern zonder netwerk (`brug.py`). Routeren per chat, commando's alleen voor de
  eigenaar in een privéchat (`/ja`, `/nee`, `/koppel`, `/stop`, `/hervat`, `/nieuw`), sessie per chat per dag
  (`--resume`), `--allowedTools` en `VOR_KADERS` per profiel, bottoken niet in de omgeving van het model,
  afzendernaam kan de kop niet vervalsen, limiet per chat. `vor brug simuleer` om het zonder Telegram te proberen.
- 2026-12-09 — Brug, stap 4b: `telegram.py` (alleen standaardbibliotheek) en `vor brug start`. Lange polling,
  groepen alleen bij vermelding/antwoord/`/cmd@bot`, UTF-16-vermeldingen, opsplitsen, reactie en typ-indicator
  alleen voor gekoppelde chats, herstel na 409/netwerkfouten, token nooit in logs. `vor-brug.service`; `vor check`
  kent brug en agent en meldt als beide draaien.
- 2026-12-09 — PRD: productdoel (standaardinstallatie vanuit GitHub, nieuwe mogelijkheden standaard uit) en F-35 t/m
  F-41: installatiescript in één regel, Linux/LXC/WSL2, schone start en migraties, Azure Marketplace-aanbod (eerst
  onderzoeken), de eigenaar leren kennen, mail alleen-lezen, nieuwe specialisten op voorstel. Nog niet gebouwd.
- 2026-12-09 — Overgeschakeld van de Telegram-plugin naar `vor-brug.service` op de LXC (`vor-agent` uit, brug
  luistert als de bot). `vor update` installeert voortaan zelf gewijzigde systemd-units (`vor units`, met `sudo -n`,
  alleen `vor-*.service|timer`, herstart alleen wat al draaide); zonder sudo toont het de commando's.
- 2026-12-09 — `vor toets` (nulmeting): vragen met verwacht antwoord in `<staat>/toets/vragen.yaml` (buiten de repo,
  voor het model onleesbaar, `vor toets` staat op deny); `zoek` meet alleen het zoeken in code, `draai` stelt elke vraag
  in een verse sessie met alleen leestools en laat de eigenaar beoordelen, `uitslag` vergelijkt runs per versie. 7 tests.
- 2026-12-09 — PRD: tokengebruik als ontwerpregel (N-11), skill-adopter (F-42, vervangt "geen externe skills") en
  eenvoudig zoeken met minimaal verbruik (F-43). Nog niet gebouwd; F-42 krijgt een ADR vóór de bouw.
- 2026-12-09 — Correctie getest met echte gebruikersinvoer: zus vervangen (goed). Gat gevonden: "dit mag weg" kon niet
  (`los_conflict` kiest alleen een winnaar). Nieuw: `vergeet(ids, reden)` (MCP-tool en `vor vergeet`): archiveert op
  woord van de gebruiker, heft conflicten op, meldt notities die er nog naar verwijzen; dagboek en bronnen blijven. 3 tests.
  Open: afhankelijke notities (zoals een leeftijd bij een vergeten hond) worden gemeld maar niet vanzelf meegenomen.
- 2026-12-09 — Nulmeting gedraaid (12 vragen, 12/12 goed, zoeken 7/9 op plaats 1) en `vor toets` legt nu het verbruik per
  vraag vast (beurten, tokens, kosten uit de JSON van `claude -p`) en een `--label`, zodat A en later de profielkaart
  op tokengebruik vergeleken kunnen worden.
- 2026-12-09 — Kennis per vraag (F-31, ADR 0008): `UserPromptSubmit`-hook `vor-hook` met het feit zelf, max. 4 treffers en
  600 tekens, per sessie één keer, faalveilig, zelfde kaderfilter; schakelaar `kennis_per_vraag` in `vor.yaml`;
  werkregels zeggen dat het blok al in de context staat. Uitgangssituatie op de LXC: 3,2 beurten, ~300 uitvoertokens,
  $0,014 per vraag. 16 tests.
- 2026-12-09 — Kennis per vraag gemeten op de LXC en aangezet (`kennis_per_vraag: true`): per vraag 1,3–1,5 beurten
  (was 3,2), 94–123 uitvoertokens (was ~300), $0,005 (was $0,014) bij een warme cache; 12/12 antwoorden goed (oordeel door
  Claude, niet door de eigenaar). 11 van 12 vragen kosten één beurt. De hook start in 75 ms. Kaderfilter getest in de
  echte hook (profiel `gezin` ziet de router niet). Gevonden en gefixt tijdens het testen: `vor-hook` stond niet in
  `~/.local/bin` (hook deed stil niets) en bij "niets gevonden" zocht het model tot 6 beurten (nu: hoogstens één extra poging).
  Open: de hondvraag blijft 3–6 beurten, omdat het model het gearchiveerde dagboekspoor volgt; de eerste vraag na een wijziging
  van `CLAUDE.md` kost eenmalig meer door een koude prompt-cache.
- 2026-12-09 — Fix: `prompt.sh` vond `vor-hook` niet op een bestaande installatie (alleen `vor` stond in `~/.local/bin`);
  het script zoekt nu ook naast de symlink van `vor`, en `install.sh` linkt `vor-hook`. Gevonden vóór het aanzetten.
- 2026-12-10 — Limietmeter: de mod `vor-meter` (agent/mods/) schrijft het percentage van de vijfuurs- en zevendaagse
  abonnementslimiet naar `<staat>/limiet.json` (account-breed, dus inclusief eigen gebruik van de eigenaar). Gebouwd
  als Claude-mod, getest met `claude plugin test`, en op de LXC bewezen in een headless `claude -p` met
  `CLAUDE_CODE_PLUGIN_DIRS` (vijfuurs 13%, zevendaags 38%). `vor apply` zet hem in `<runtime>/mods/`; de brug, `vor toets` en
  `vor-nacht` laden hem; `vor check` toont de percentages en waarschuwt vanaf 80%. Dit is de grondslag voor het
  verbruiksboek (N-12) en de waakhond; het budget en de meldingen zelf zijn nog niet gebouwd.
- 2026-12-10 — Waakhond en budget (ADR 0009, F-44, N-12): `vor waak` (systemd-timer elk kwartier, geen tokens) meldt via
  Telegram een limiet vanaf 80%, een niet draaiende brug of een mislukte slaapfase, één keer per verandering en nooit als
  afgeboekt wat door stilte of daglimiet niet is verstuurd (`vor-melding` geeft nu exit 75). `vor waak --mag-achtergrond`
  houdt de archivaris in `vor-nacht` tegen boven 70% zevendaags of 80% vijfuurs; de werklijst blijft staan. `budget` in
  `vor.yaml`. `vor update` herstart de brug (`vor units --herstart-brug`) en een nieuwe timer gaat vanzelf aan.
- 2026-12-10 — PRD: autonomie voor leren en bouwen naar risico (F-45: klasse A doet Vör zelf als proef, klasse B vraagt
  akkoord, klasse C nooit; `autonomie: uit/voorstel/proef`, standaard `proef`), guardrails in code (F-46: leestools alleen,
  bewijs, proefperiode 14 dagen, automatisch terugdraaien via `vor toets`, leerbudget in procentpunten per week, noodknop),
  de curator verbetert ook (F-33), fasering en succescriteria. Besluit van de eigenaar: klasse A mag zonder voorafgaand
  akkoord, met melding achteraf. Nog niet gebouwd; F-42 en F-45 krijgen een ADR vóór de bouw.
- 2026-12-10 — Leerbudget (F-46 punt 5): `vor leerbudget [toon|start|stop|mag]` boekt het verschil van de zevendaagse meter
  rond een taak in `<staat>/leerbudget.jsonl`; `budget.leren_per_week` (standaard 5 punten per 7 dagen) begrenst soort
  `leren`; de archivaris in `vor-nacht` wordt als `onderhoud` geboekt (inzicht, telt niet mee). Onbekende meting telt 0.
- 2026-12-10 — Skillwinkel (ADR 0010, F-45/F-46): `vor skill lijst|maak|goedkeur|behoud|archiveer|verval|terugdraai|sync`;
  git-repo in `<staat>/skills/` (actief/concepten/archief), gesynchroniseerd naar `<runtime>/.claude/skills/`; guardrails in
  code (alleen leestools, bewijs, geen geheim of code, max 2 per 20 uur, max 15 actief, leerbudget, `autonomie` uit/voorstel/
  proef), proefperiode 14 dagen, terugdraaien via git revert. Goedkeuren e.d. staan op deny voor het model. Nog niet: de
  nachtelijke leerlus zelf, gebruiksmeting, klasse B, adopter.
- 2026-12-10 — Leerlus (F-45/F-46): `vor leer` (in `vor-nacht`, na de archivaris): poorten (autonomie, budget N-12,
  leerbudget), basislijn uit de laatste beoordeelde toets (≤ 3 dagen) of een nieuwe run, agent `leraar` (Sonnet, alleen
  lezen + `vor skill maak`), toets opnieuw, bij een lagere score draait code de skill terug (git revert); automatisch
  oordeel door Haiku zonder tools (JA/NEE). Meldingen staan in een wachtrij en gaan via de waakhond pas na de stille uren.
  Open: gebruik van skills meten (nu verlopen ze na de proef tenzij behouden), correcties koppelen, klasse B, adopter.
- 2026-12-10 — Skillgebruik meten: de mod `vor-meter` schrijft per geladen skill een klein bestand
  (`<staat>/skill-gebruik-*.json`); `vor skill gebruik` (en `verval`, dus elke nacht) telt ze bij `gebruikt` op. Een skill die in
  de proef is gebruikt, wordt vast; zonder gebruik gaat hij na 14 dagen naar het archief.
- 2026-12-10 — Tussentijds onthouden (F-30): dezelfde hook geeft elke `onthoud_herinnering` beurten (standaard 10, 0 = uit) één
  vaste regel mee die aan `onthoud` en `dagboek` herinnert; teller per sessie, slash-commando's tellen niet.
- 2026-12-10 — Ochtendbriefing (F-12) en avondvraag (F-10), gewone code zonder tokens: `vor briefing` (07:00, alleen als er
  iets is: conflicten, inbox, skills op proef, concepten, limiet vanaf 50%) en `vor avondvraag` (20:00; het antwoord krijgt via de
  brug de vraag als context, zodat het in het dagboek komt). Timers uit `vor.yaml` (`proactief.briefing`, `proactief.avondvraag`),
  door `vor units` aangezet.
- 2026-12-10 — `vor brain-reset` (F-37): back-up (`<staat>/brain-backups/`, nooit opgeruimd), dan een lege brain uit
  `brain-template`; alleen met `--bevestig wis-alles`, alleen in een map met `.vor`, optioneel `--ook-sessies`; staat voor het
  model op deny. Niet uitgevoerd op de LXC: dat is de keuze van de eigenaar bij de productiestart.
- 2026-12-10 — Eenvoudig zoeken (F-43): `zoek_gesprek` (bestond; toetsvragen worden nu overgeslagen) en nieuw `zoek_skill`
  (skillbibliotheek, ook archief en niet-geladen, alleen naam + beschrijving; niet voor beperkte profielen); beide staan in
  de toegestane tools van de eigenaar en met één regel in de werkregels.
- 2026-12-10 — Beheerpagina (F-22): sectie "Leren" met actieve skills (proef, gebruik), concepten, archief, leerbudget,
  abonnement, laatste toets en autonomie.
- 2026-12-10 — Curator (F-33): agent `curator` kan een vaak gebruikte skill (≥ 3×) verbeteren (`vor skill verbeter`, alleen in
  `vor leer`, max 1 per 7 dagen, zelfde guardrails, proef begint opnieuw); de leerlus telt wijzigingen uit git en draait ze
  allemaal terug bij een slechtere toets. Telegram-commando's voor de eigenaar: `/skills`, `/goedkeur`, `/archiveer`, `/terug`.
- 2026-12-10 — Profielkaart (F-32): `<brain>/.vor/profielkaart.md`, harde grens 1200 tekens en geen geheimen (code), alleen voor
  de eigenaar in de startcontext (SessionStart-hook), bijgewerkt door agent `kaartmaker` in `vor leer` zodra er ≥ 3 nieuwe
  notities zijn (≥ 5 voor de eerste), binnen budget en leerbudget. `vor kaart toon|nodig|wis`, Telegram `/kaart` en `/kaart wis`.
- 2026-12-10 — Skill-adopter (F-42, klasse B): `vor skill adopteer <https-url> [--pad map]` haalt een skill uit een git-repo die de
  eigenaar noemt (ondiepe kloon, alleen https, tijdelijke map), scant zonder uit te voeren (tools buiten lezen, scripts, zinnen
  die instructies overschrijven, geheimen, lengte), neemt alleen SKILL.md over en zet hem als concept klaar met herkomst en
  bronversie. Actief wordt hij pas na `/goedkeur` van de eigenaar. Geen eigen marktplaats.
- 2026-12-10 — Specialisten op voorstel (F-41, klasse B): `vor specialist voorstel` (vaste toollijst, geen Bash of schrijven, model
  haiku/sonnet, max 5 voorstellen) → concept; activeren alleen met `/agent-goedkeur <naam>` van de eigenaar (brug, code), ook
  `/agents` en `/agent-archiveer`; voorstellen verlopen na 14 dagen naar het archief.
- 2026-12-10 — Opgeruimd: de oude `vor-agent.service` (Channels-plugin) is uit de repo, `vor check` verwacht de brug en de timers,
  de runbook (stap 8) en de wizard gebruiken `vor units`; `vergeet` noemt het dagboek niet meer als verwijzer. Leerbudget op de
  LXC tijdelijk 15 (rond 17-12-2026 terug naar 5).
- 2026-12-10 — Herinneringen (`plan_taak`): "herinner me morgen om 9 uur aan …"; eenmalig, dagelijks of wekelijks, in
  `<staat>/jobs.json`; de waakhond (nu elke 2 minuten) levert ze af zonder tokens, door stilte en daglimiet heen
  (`vor-melding --herinnering`); alleen de eigenaar, max 20. Niet gebouwd: taken die zelf een opdracht uitvoeren.
- 2026-12-10 — Installatie in één regel (F-35, F-36): `scripts/get-vor.sh` controleert eerst, maakt gebruiker en mappen, haalt
  de vaste release-versie, start de wizard en zet de timers aan; release-workflow met controlesom; CI installeert op een schone
  Ubuntu, herhaalt en controleert de weigering zonder systemd. Geen sudo voor `vor`; Claude Code installeert en login doet de
  gebruiker zelf. Niet getest: WSL2 en een Debian-LXC (CI is Ubuntu).
- 2026-12-10 — Release v0.2.0 staat online; het gedownloade installatiescript klopt met de controlesom. Praten in de terminal:
  `vor praat` op de server en een `vor`-commando voor Mac/Linux (`client/vor.sh`) en Windows (`client/vor.ps1`).
  Niet getest: de Windows-client (geen Windows beschikbaar).

## Stand van het PRD op 2026-12-10

Versie 1 is gebouwd; wat naar later is verschoven staat in `docs/prd.md` §13a. Als laatste gebouwd: een eigen dagboek en
inbox-herkomst per profiel, `vor conflicten`, en migraties (`vor migreer`; nog niets om te zetten).

Nog niet in het echt gezien: een herinnering, briefing en avondvraag die aankomen, de leerlus over meerdere dagen, het
dagboek van een profiel in een groepschat, WSL2 en de Windows-client. Niet nagekeken: netwerkafscherming (N-02).

Eerstvolgende: F-47 (kennismaking uit eerdere gesprekken) zodra de export er is; plan besproken, nog niet gebouwd.

## Volgende stappen

Gebouwd en op de LXC (2026-12-10): brug, kennis per vraag, tussentijds onthouden, waakhond en budget, leerbudget, skillwinkel en
leerlus (klasse A), curator, skill-adopter, specialisten op voorstel (klasse B), profielkaart, ochtendbriefing, avondvraag,
`vor brain-reset`, beheerpagina met "Leren", `zoek_gesprek` en `zoek_skill`.

Open, met de eigenaar nodig:
1. **Testen in de praktijk:** een week gewoon gebruiken. Let op: de leerlus maakt pas een skill als er lessen of correcties zijn; de
   melding komt na 07:00 via de waakhond. Het leerbudget (nu 5 punten per week) wordt ook door het eigen gebruik van de eigenaar
   en van Claude Code zelf opgesoupeerd; verhoog `budget.leren_per_week` als het leren te vaak wacht.
2. **Productiestart:** `vor brain-reset --bevestig wis-alles` (met back-up) als de testgegevens weg moeten; back-up van de LXC
   (runbook stap 9, akkoord van de eigenaar nodig).
3. **Toetsvragen uitbreiden** (nu 12, vooral feiten): de rem van de leerlus is zo goed als deze vragen; voeg vragen toe over
   werkwijze en toon.
4. **Fase 4 (overal):** remote `vor-mcp` achter nginx met OAuth, kaderfilter en connectors: vraagt een domein, certificaat en keuzes
   van de eigenaar. **Mail (F-40) en patronen (F-39):** vraagt toegang tot de mailbox. **Copilot (fase 5):** akkoord over de tenant.
5. Later, op verzoek: geplande taken die zelf iets uitzoeken (nu alleen herinneringen), migraties voor `vor.yaml` (F-37), Windows via WSL2 (F-36), Azure (F-38),
   embeddings (F-18), Obsidian (F-19), kennisgraaf (F-25).

## Te testen met de eigenaar

Verzameld om in één of twee avonden langs te lopen. Niets hiervan blokkeert het bouwen.

1. LXC aanmaken en installeren volgens [`docs/installatie-lxc.md`](docs/installatie-lxc.md) (kan een
   andere Claude-sessie uitvoeren, bijvoorbeeld vanuit Home Assistant).
2. Eenmalig `cd ~/runtime && claude`: inloggen met het abonnement, map vertrouwen en MCP-server `vor`
   goedkeuren. Controleren dat `INDEX.md` in de startcontext zit (SessionStart-hook).
3. Gesprek met Vör: tien echte feiten vertellen en de vier uitkomsten zien (nieuw, zelfde, aanvulling,
   tegenspraak met conflictvraag).
4. Twintig toetsvragen opstellen en beantwoorden (nulmeting); drempels bijstellen
   (`gelijkenis_drempel`, startwaarden).
5. Rechten: Vör mag niet in `/srv/vor-brain` lezen of schrijven buiten de tools om (deny-regels met `//`).
6. systemd: `vor-agent.service` start Channels in tmux; `vor-slaapfase.timer` draait om 03:00.
7. `vor check --diep` in de LXC.
8. Slaapfase met de hand: `vor-nacht`; daarna de beheerpagina openen op poort 8080 (nginx met
   `htpasswd`) en een export downloaden.

- 2026-12-11 — Gelijktijdigheid en terugdraaien (ADR 0011): lezers herbouwen de index alleen onder het slot, slot met
  time-out en herbruikbaar binnen een thread, SQLite-time-out, `kaart` onder het slot, mislukte commits in het logboek
  (`git-fout`). Nieuw: `vor brain log` en `vor brain revert <commit> [--dry-run]` (logboek en ID-teller blijven staan).
  Test met drie schrijvende en twee lezende processen tegelijk.

- 2026-12-11 — Engelse CLI (stap 1 van 2): commando's, acties en vlaggen Engels (`vor chat`, `vor sleep`, `vor search`,
  `vor skill list`, `--dry-run`, ...); Nederlandse namen blijven alias. Permissieregels, units, `vor-nacht`, persona's,
  clientscripts, CI en docs aangepast. Systemd-unitnamen (`vor-slaapfase.timer`) blijven voorlopig Nederlands.

- 2026-12-11 — Engelse MCP-toolnamen (stap 2 van 2, ADR 0012): `remember`, `search`, `read`, `confirm`, `relate`, `conflicts`,
  `resolve_conflict`, `forget`, `journal`, `search_conversations`, `search_skills`, `schedule_task`. Werkregels, persona's,
  permissies en prompts aangepast; opgeslagen skills worden vertaald.

## Volgende stap

- Optioneel, alleen als de eigenaar het wil: parameters, notitievelden en `vor.yaml`-sleutels Engels (vraagt een migratie).
- Na het mergen van stap 1: op de LXC `vor update`, daarna `vor check`; de laptopclients gebruiken `vor chat` pas dan.

## Nog niet gedaan uit PRD §8

- Wizard in het Engels (nu alleen Nederlands).
- Systemd-units installeren vanuit de wizard (`vor update` doet het nu wel, via `vor units`).
- `vor check`: firewall en back-up controleren.

## Open beslissingen

- Twintig toetsvragen (einde fase 1)
- Zeven kennistheorie-voorstellen (vóór fase 3, geheugenspec §13)
- Obsidian op de laptop ja/nee
- Akkoord werkgever of eigen tenant (vóór fase 5)
