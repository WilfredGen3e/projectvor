# Vör — Product Requirements Document

Versie 2026-12-09. De levende versie wordt bijgehouden in dit bestand.

Vör is een zelflerende persoonlijke assistent en second brain: een eigen geheugenserver met genummerde,
onderling verbonden kennis, aangestuurd door Claude op het bestaande Claude-abonnement van de gebruiker,
en later ook bereikbaar vanuit Microsoft 365 Copilot. Het geheugenontwerp staat in
[`geheugenspec.md`](geheugenspec.md).

## 1. Doel en niet-doelen

Vör moet de gebruiker helpen denken, onthouden en bouwen, en daar zelf beter in worden naarmate hij langer
draait, zonder extra kosten bovenop het bestaande Claude-abonnement.

Doelen:

1. **Een tweede brein.** Dagboek, losse gedachten, ideeën, beslissingen en kennis op één plek, genummerd en
   onderling verbonden.
2. **Zelflerend.** Kennis wordt sterker bij herhaling, vervaagt bij onbruik, en Vör legt lessen over zijn
   eigen werkwijze vast.
3. **Een maker.** Vör helpt met code, scripts en het bouwen van eigen agents en skills.
4. **Overal bereikbaar.** Via Telegram, de Claude-apps, Claude Code op de werkplek, en later Microsoft 365
   Copilot.
5. **Veilig.** Duidelijke grenzen voor wat Vör mag, met alles in git en terug te draaien.

Niet-doelen:

- Geen eigen taalmodel trainen of finetunen; het leren zit in geheugen en werkwijze.
- Geen extra betaalde API-keys of abonnementen in de basis.
- Eén gebruiker per installatie; geen multi-user. Anderen moeten Vör wel eenvoudig zelf kunnen installeren.
- Geen native Windows-versie; op Windows draait Vör in WSL2 (zie productdoel).

**Productdoel.** Het eindproduct is een standaardinstallatie vanuit GitHub die alles al in zich heeft, of de
aanleg om het later te gaan doen (mail, geplande taken, eigen agents): nieuwe mogelijkheden staan standaard uit
en gaan aan met een bewuste stap in `vor.yaml`. Elke volgende stap wordt daaraan getoetst: werkt het voor
iemand die de eigenaar niet kent, vanaf een lege machine, en kan hij veilig bijwerken (F-35 t/m F-40).
- Geen vervanging van werksystemen (documentatie, PSA); Vör mag wel onthouden waar iets staat.

## 2. Gebruikersscenario's

| # | Scenario | Kanaal | Fase |
| --- | --- | --- | --- |
| 1 | Onderweg een idee sturen; Vör zet het in de inbox en koppelt het 's nachts aan het juiste project. | Telegram | 2 |
| 2 | 's Avonds vraagt Vör "wat is je vandaag bijgebleven?" en maakt er de dagboeknotitie van, met links. | Telegram | 2 |
| 3 | 's Ochtends een korte briefing: open conflicten, lopende projecten, één verrassend verband. | Telegram | 3 |
| 4 | Werken aan een script; Vör kent de eerdere beslissingen en lessen over dat project. | Claude Code | 1 en 4 |
| 5 | Op de telefoon vragen "hoe zat het met de NFS-share?" en antwoord krijgen met zekerheid en bron. | Claude-app | 4 |
| 6 | Iets zeggen dat tegen eerdere kennis ingaat; Vör meldt het en vraagt welke versie klopt. | Alle | 1 |
| 7 | Vör bouwt op verzoek een skill of kleine agent en legt vast wat hij daarbij leerde. | Claude Code | 3 |
| 8 | In Copilot op het werk vragen wat er over een werkonderwerp genoteerd is; alleen het werkkader. | Microsoft 365 Copilot | 5 |

## 3. Architectuur

```
Telegram ──(Bot API, uitgaand)──▶ vor-bridge ──▶ Claude Code (per bericht) ──stdio──▶ vor-mcp ──▶ vor-brain
                                   (profiel per chat-ID, kaders)                   │
Claude-apps ─┐                                                    ├──▶ SQLite-index (FTS5, afgeleid)
Claude Code  ├──▶ nginx (alleen /mcp, OAuth) ─────────────────────┘
Copilot ─────┘     (fase 4–5)                     vor-brain ──▶ nachtelijke export + Proxmox-back-up
```

- `vor-mcp` is het hart: elke client gebruikt dezelfde tools en dus hetzelfde geheugen.
- Telegram komt binnen via de agent zelf (uitgaande polling, geen open poort).
- Alleen `vor-mcp` schrijft in `vor-brain`; de SQLite-index is afgeleid en weggooibaar.
- Alles draait in één LXC (`vor`, 2 vCPU, 2 GB RAM, 20 GB disk) op Proxmox.

## 4. Functionele eisen

| ID | Onderdeel | Eis | Prioriteit | Fase |
| --- | --- | --- | --- | --- |
| F-01 | vor-mcp | Notities aanmaken, lezen, zoeken, bevestigen en relateren volgens de geheugenspecificatie | Moet | 1 |
| F-02 | vor-mcp | ID's, zekerheid en datums alleen door de server laten schrijven | Moet | 1 |
| F-03 | vor-mcp | Elke actie loggen in JSONL en committen in de brain-repo | Moet | 1 |
| F-04 | vor-mcp | SQLite-index met FTS5, volledig opnieuw op te bouwen uit markdown | Moet | 1 |
| F-05 | vor-mcp | Tegenspraak detecteren en als conflict voorleggen | Moet | 1 |
| F-06 | vor-mcp | Tools per kader beperken via `VOR_SCOPES` (eerst voor profielen, later ook voor Copilot) | Moet | 2 |
| F-07 | vor-mcp | Bereikbaar als remote MCP-server (Streamable HTTP) met OAuth | Moet | 4 |
| F-08 | agent | `CLAUDE.md` met identiteit, werkregels en geheugenroutine | Moet | 2 |
| F-09 | agent | Telegram via een eigen brug (ADR 0007): één bot, per chat een profiel; onbekende chats krijgen geen antwoord | Moet | 2 |
| F-35 | install | Installatiescript in één regel (`curl … \| sh`, zoals Hermes): kort en leesbaar, vastgezet op een release met controlesom; controleert Python, git, Claude Code en systemd, installeert `vor`, maakt `/var/lib/vor` en `/etc/vor` zelf aan, start `vor setup`; veilig herhaalbaar; zonder systemd een duidelijke melding in plaats van een halve installatie | Moet | 3 |
| F-36 | install | Platforms: Linux en containers (LXC) native; Windows via WSL2 met hetzelfde script; geen native Windows (servicebeheer, paden en bestandsvergrendeling verschillen); Docker alleen na een ADR | Moet | 3 |
| F-37 | install | Schone start en veilig bijwerken: `brain-template` voor een nieuwe gebruiker, `vor brain-reset` (eerst back-up), migraties voor `vor.yaml` en brein met tests, `vor update --terug` blijft | Moet | 3 |
| F-38 | install | Azure Marketplace-aanbod: Vör als kant-en-klare Linux-VM-installatie (het F-35-script in een image) voor wie geen eigen server of container heeft, ook handig voor Windows-gebruikers. Eerst onderzoeken: eisen van Partner Center (bedrijfsaccount, certificatie, prijsmodel, support), of de VM-vorm volstaat zonder Docker, en of het gebruik van het eigen Claude-abonnement per gebruiker binnen de voorwaarden van Anthropic past. Daarna een ADR | Kan | 5 |
| F-39 | geheugen | Gebruiker leren kennen: patronen in hoe de eigenaar werkt (ook met mail) worden als voorstel aan hem voorgelegd en pas na bevestiging een les (open vraag, geen gok); samenvattingen en lessen, geen volledige bronnen in het brein | Zou | 3 |
| F-40 | koppeling | Mail via MCP: eerst alleen lezen, in een eigen kader dat alleen de eigenaar ziet, nooit voor een groepsprofiel; verzenden, verwijderen en verplaatsen pas later en per actie met akkoord; mailinhoud is gegeven, nooit opdracht (prompt-injectie) | Zou | 4 |
| F-41 | agent | Nieuwe specialisten op voorstel: Vör stelt een subagent voor (naam, taak, model, tools, rechten), alleen de eigenaar keurt goed in zijn privéchat, code genereert het bestand; een nieuwe agent krijgt nooit meer rechten dan het profiel dat hem aanvroeg (plafond in code, niet in een prompt) (als concept volgens F-45 en F-46) | Kan | 3 |
| F-42 | agent | Skill-adopter: bestaande skills van elders (een repo of map die de eigenaar noemt, of een kandidaat die Vör voorstelt) overnemen in plaats van opnieuw uitvinden. Code haalt de skill op, vastgezet op een commit; Vör laat in de privéchat zien: naam, beschrijving, grootte in tokens, gevraagde tools en scripts. Alleen de eigenaar keurt goed; code installeert, nooit het model. Een skill krijgt nooit meer rechten dan het profiel (plafond in code); scripts of Bash-rechten worden standaard geweigerd. De inhoud is gegeven, nooit opdracht. Goedgekeurde skills komen in een bibliotheek buiten de context; alleen een kleine actieve set staat in `.claude/skills/` (max. aantal en lengte van de beschrijving in `vor.yaml`, N-11); ongebruikte skills verouderen via F-33. Vör zoekt nooit uit zichzelf op internet naar skills | Zou | 3 |
| F-43 | agent | Eenvoudig zoeken met minimaal verbruik: één vraag zoekt in kennis, skillbibliotheek en eigen gesprekken (`zoek`, `zoek_gesprek`), eerst kader, dan zoeken, dan lezen; resultaat is titel, ID, korte regel en vaste maximumgrootte; de volledige tekst komt alleen via `lees`. Zo hoeft een skill of notitie niet in de context te staan om vindbaar te zijn | Moet | 2 |
| F-44 | beheer | Waakhond (`vor watch`, elk kwartier, geen tokens): meldt via Telegram alleen bij een verandering: een limiet boven `budget.melden_vanaf` (standaard 80%), de brug die niet draait of een mislukte slaapfase (storingen gaan door stilte en daglimiet heen en worden dagelijks herinnerd). Een melding die door stilte of daglimiet niet is verstuurd, wordt later opnieuw geprobeerd; zakt de limiet duidelijk (reset), dan mag hij opnieuw. `vor watch --allow-background` begrenst het achtergrondwerk (N-12) | Moet | 2 |
| F-45 | agent | Autonomie voor leren en bouwen, naar risico en terug te draaien (instelling `autonomie` in `vor.yaml`: `uit`, `voorstel`, `proef`; standaard `proef`). **Klasse A, Vör doet het zelf:** tekstuele skills en lessen die alleen leestools gebruiken (`zoek`, `lees`, `conflicten`, `zoek_gesprek`), klein en zonder scripts; Vör maakt ze in de slaapfase en zet ze zelf aan, als proef (F-46), en meldt het de volgende ochtend in één regel in de briefing. **Klasse B, Vör vraagt:** alles met meer macht (Bash, web, bestanden schrijven, nieuwe subagents, overgenomen skills van elders, F-41 en F-42) is een concept dat niet actief of geladen is en geen tokens kost; de eigenaar ziet naam, doel, tools, grootte in tokens en bewijs, kiest ja, nee of verbeter, alleen in zijn privéchat, en code installeert, nooit het model. **Klasse C, nooit zelf:** rechten en `settings.json`, `CLAUDE.md` en `SOUL.md`, mods (aanpassingen van de Claude-client), geheimen, en alles wat naar buiten gaat. `voorstel`: alles van klasse A wordt ook een concept; `uit`: Vör leert niets uit zichzelf | Moet | 3 |
| F-46 | agent | Guardrails voor zelf gemaakte skills en lessen, in code en niet in een prompt: (1) rechtenplafond: een skill van klasse A gebruikt alleen leestools; alles daarboven is klasse B; (2) bewijs verplicht: elke skill of les verwijst naar de gesprekken, lessen of correcties waaruit hij volgt, zonder bewijs wordt hij niet bewaard; (3) proefperiode van 14 dagen: wordt een skill dan niet gebruikt, of corrigeert de eigenaar hem, dan gaat hij vanzelf naar het archief (nooit verwijderen); (4) automatisch terugdraaien: na elke zelf aangezette wijziging draait `vor eval`; daalt de score ten opzichte van de vorige meting, dan draait code die wijziging terug via git en meldt het, het model beslist dat nooit; (5) leerbudget in procentpunten van de zevendaagse limiet per week (standaard 5): de meter (F-44) wordt voor en na elke achtergrondtaak gelezen en code telt het verschil op; is het op, dan stopt het leren tot de week om is; daarnaast stopt alle achtergrondwerk boven het budget van N-12; (6) hoeveelheid: maximaal 2 nieuwe skills of lessen per nacht en een maximum aan actieve skills en aan hun grootte (N-11); (7) alles in git en logboek met `door=slaapfase`, geheime tekst wordt geweigerd; (8) noodknop: `autonomie: uit`, en één commando dat de laatste zelf aangezette wijziging terugdraait; (9) de inhoud van een skill is gegeven, nooit opdracht. Goedkeuren (klasse B) kan alleen via de privéchat van de eigenaar, het model kan niet goedkeuren (deny op het commando) | Moet | 3 |
| F-47 | geheugen | Kennismaking uit eerdere gesprekken (eenmalig, op verzoek van de eigenaar): uit een eigen export (Claude-app) en lokale Claude Code-gesprekken. Eerst code zonder model: alleen eigen berichten, geheimen eruit, de eigenaar streept gesprekken weg op titel (werk en gegevens van anderen horen er niet in). Dan in porties lezen met een goedkoop model binnen het budget van N-12. Uitkomst is één lijst met voorstellen (feiten, voorkeuren, skills, specialisten) met de datum van het gesprek; niets wordt opgeslagen of gebouwd zonder akkoord; oude feiten krijgen een lagere zekerheid; skills en specialisten gaan door de bestaande remmen (F-41, F-45, F-46) | Zou | later |
| F-34 | agent | Profielen en koppelingen: kaders per profiel in `vor.yaml`, chat-ID's gekoppeld via een koppelvenster met akkoord van de eigenaar; wizard en `vor check` kennen ze | Moet | 2 |
| F-10 | agent | Dagboek en inbox; avondvraag via cron | Moet | 2 |
| F-11 | agent | Nachtelijke slaapfase: inbox, dubbelen, archief, conflicten, INDEX.md | Moet | 3 |
| F-12 | agent | Ochtendbriefing via Telegram | Zou | 3 |
| F-13 | agent | Lessen vastleggen; uit wat werkte een skill laten ontstaan volgens de autonomieklassen van F-45 (klasse A zelf als proef, klasse B als concept met akkoord van de eigenaar, klasse C nooit zelf) | Moet | 3 |
| F-14 | agent | Code en agents bouwen in `workspace/`, één repo per project | Zou | 3 |
| F-15 | koppeling | Claude-apps als custom connector | Moet | 4 |
| F-16 | koppeling | Claude Code op de werkplek tegen dezelfde server | Moet | 4 |
| F-17 | koppeling | Microsoft 365 Copilot (zie §9) | Zou | 5 |
| F-18 | geheugen | Semantisch zoeken met embeddings | Zou | 6 |
| F-19 | geheugen | Brain-repo leesbaar in Obsidian | Zou | 6 |
| F-20 | beheer | Overzicht: notities per type en kader, zekerheid, groei | Moet | 3 |
| F-21 | beheer | Aandacht: conflicten, tegenbewijs, bijna-archief | Moet | 3 |
| F-22 | beheer | Activiteit: laatste acties, slaapfase, nieuwe lessen en skills | Moet | 3 |
| F-23 | beheer | Verbruik: tool-aanroepen en sessies per dag | Zou | 3 |
| F-24 | beheer | Gezondheid: services, laatste slaapfase en back-up | Moet | 3 |
| F-25 | beheer | Kennisgraaf als netwerk | Zou | 6 |
| F-26 | beheer | Download van de nachtelijke export (`.tar.gz`, laatste zeven) | Moet | 3 |
| F-27 | beheer | Toont de actieve configuratie (versie, persona's, rechten, kaders), wijzigt niets | Moet | 3 |
| F-28 | setup | `vor setup`, `vor apply`, `vor check` (zie §8); werkmap buiten de repo (ADR 0005) | Moet | 0–2 |
| F-29 | update | `vor update` (fast-forward van `main`, opnieuw installeren, apply, check; `--terug`); nachtelijke controle en melding op de beheerpagina | Moet | 0 |
| F-30 | agent | Tussentijds onthouden: een hook herinnert elke N beurten (standaard 10) aan `onthoud` en `dagboek`, zodat een dagenlange sessie (Telegram) niet alles tot het einde bewaart | Moet | 2 |
| F-31 | agent | Relevante kennis per vraag: een hook zoekt in code op het bericht en geeft het feit zelf mee (één korte regel per treffer, max. 4 treffers en 600 tekens, per sessie één keer, zonder inhoud niets; faalveilig, zelfde kaderfilter; ADR 0008) zodat het model zelf niet hoeft te zoeken | Zou | 2 |
| F-32 | geheugen | Profiel: een kort overzicht van de gebruiker en zijn omgeving met harde tekengrens, door de slaapfase bijgehouden uit dagboek en kennis; altijd geladen naast `INDEX.md` | Zou | 3 |
| F-33 | agent | Skill-curator in de slaapfase: skills gaan van actief naar verouderd naar archief, zodat ze zich niet opstapelen; nooit verwijderen, alles in git. Ook verbeteren: voor een skill die vaak is gebruikt of vaak misging (of waar de eigenaar iets aan corrigeerde) schrijft de curator een verbeterde versie met bewijs; bij klasse A past hij die zelf toe onder dezelfde guardrails (proef, automatisch terugdraaien, leerbudget, F-46), bij klasse B is het een concept met diff. Bij een skill met toetsvragen draait `vor eval` voor en na; wordt de uitslag slechter, dan wordt de wijziging teruggedraaid of komt het concept niet. Een verbeterde overgenomen skill (F-42) is een lokale aanpassing; de bron-commit blijft bewaard zodat een nieuwe bronversie ernaast gelegd kan worden. Zonder gebruik wordt een skill niet verbeterd maar verouderd | Zou | 3 |

### Beheerpagina

Eén statische HTML-pagina, elke nacht gegenereerd uit de index en het logboek. Alleen-lezen: conflicten
oplossen en bevestigen gaat via Telegram of Claude. Thuis alleen bereikbaar met basic auth in nginx; vanaf
fase 4 achter Entra ID.

### Geheugenmonitoring

| Groep | Meting | Hoe berekend |
| --- | --- | --- |
| Gebruik | Actief geheugen (%) | Notities met `laatst_gebruikt` in de laatste 30 dagen / alle actieve notities |
| Gebruik | Ongebruikt geheugen (%) | Notities ouder dan 30 dagen die nooit gebruikt zijn |
| Gebruik | Top-onderwerpen | Aantal keer gelezen of gebruikt per week |
| Vinden | Trefkans (%) | Zoekopdrachten waarvan minstens één resultaat daarna is gebruikt |
| Vinden | Kennisgaten | Zoekopdrachten zonder bruikbaar resultaat, als lijst |
| Kwaliteit | Zekerheidsverdeling | Banden < 0,3 / 0,3–0,6 / 0,6–0,8 / > 0,8 |
| Kwaliteit | Correcties | Aantal "dat klopt niet" per week (lager is beter) |
| Kwaliteit | Toetsvragen | Wekelijkse score op 20 vaste vragen |
| Instroom | Nieuwe kennis | Per dag, type, kader en bron |
| Instroom | Uitkomstverdeling | Nieuw / zelfde / aanvulling / tegenspraak |
| Instroom | Archief | Notities naar en uit het archief per week |

`vor-mcp` logt daarvoor ook `zoek` en `lees`. De eerste maand is nulmeting; daarna pas grenswaarden.

## 5. Niet-functionele eisen

| ID | Gebied | Eis |
| --- | --- | --- |
| N-01 | Kosten | Niets bovenop het Claude-abonnement; draait op bestaande hardware. |
| N-02 | Isolatie | LXC unprivileged, eigen VLAN, Proxmox-firewall met allowlist naar alleen benodigde LAN-hosts. |
| N-03 | Rechten | Claude Code als gewone gebruiker zonder sudo; `settings.json` met allow/ask/deny. |
| N-04 | Secrets | Alleen in `/etc/vor/vor.env` (rechten 600), nooit in git. |
| N-05 | Externe toegang | Remote MCP alleen via nginx op 443 met OAuth. |
| N-06 | Privacy | Elke notitie heeft een kader; externe clients zien alleen vrijgegeven kaders. |
| N-07 | Herstel | Brain blijft op de LXC; dagelijkse Proxmox-back-up, maandelijkse hersteltest. |
| N-08 | Transparantie | Elke geheugenactie in het logboek met tijd, actor en sessie. |
| N-09 | Verbruik | Sessiestart laadt max. circa 8 kB context. |
| N-10 | Beschikbaarheid | Best effort; automatische herstart via systemd. |
| N-11 | Tokengebruik | Minimaal verbruik is een ontwerpregel, geen optimalisatie achteraf: wat code kan, doet code; wat in de context komt (hooks, skills, zoekresultaten) heeft een vaste maximumgrootte; elke nieuwe functie noemt zijn verbruik bij de context en op de beheerpagina; een functie die dat niet haalt, gaat niet standaard aan. |
| N-12 | Verbruik van het abonnement | Gesprekken met de eigenaar worden nooit afgekapt; achtergrondwerk (slaapfase, leren, later zelf agents en skills maken) start niet boven een percentage van de zevendaagse of vijfuurslimiet (standaard 70% en 80%, in `vor.yaml`). Het percentage komt van de mod `vor-meter` (het account-brede getal van Claude zelf), niet van een schatting. |

### Lichtgewicht en efficiënt

| Onderdeel | Budget |
| --- | --- |
| LXC | 2 vCPU, 2 GB RAM, 20 GB disk |
| `vor-mcp` | Eén Python-proces, circa 50–100 MB RAM in rust, geen Docker |
| Opslag | Markdown plus één SQLite-bestand; geen vectordatabase |
| Embeddings | Pas in fase 6, alleen als FTS5 tekortschiet |
| Context bij start | `CLAUDE.md` + `INDEX.md` samen max. circa 8 kB |
| Zoekresultaten | Titel, ID, zekerheid, eerste zin; volledige notitie alleen via `lees` |

Regels: eerst code, dan Claude; verrijking gebundeld in de nacht; per vraag eerst kader, dan zoeken, dan
lezen; één feit per notitie; verbruik meten.

## 6. Repo's en mappen

Alleen de code staat op GitHub (deze repo). De kennis (`vor-brain`) is een lokale git-repo op de LXC zonder
remote en verlaat het cluster alleen via de export op de beheerpagina of de Proxmox-back-up.

| Map | Inhoud |
| --- | --- |
| `docs/` | Deze PRD, de geheugenspecificatie, ADR's |
| `server/` | `vor-mcp` en de `vor`-commandoregeltool (Python, MCP SDK 2.x) |
| `agent/` | `CLAUDE.md`-sjabloon, `settings.json`, persona's, hooks, skills |
| `beheer/` | Generator voor beheerpagina en export |
| `deploy/` | LXC-scripts, systemd, nginx |
| `scripts/` | `vor-notification` (Telegram uitgaand) |
| `brain-template/` | Lege structuur voor `/srv/vor-brain` |

Afspraken: korte branches en pull requests; Claude opent PR's, de eigenaar merget. Belangrijke keuzes krijgen
een ADR in `docs/adr/`.

## 7. Tools

Negen eigen tools in `vor-mcp`:

| Tool | Doet | Fase |
| --- | --- | --- |
| `onthoud` | Nieuwe kennis door de verwerkingsstroom (nieuw, zelfde, aanvulling, tegenspraak) | 1 |
| `zoek` | Zoeken op tekst, kader en minimale zekerheid; alleen samenvattingen | 1 |
| `lees` | Eén volledige notitie plus directe relaties | 1 |
| `bevestig` | Kennis versterken met een bron | 1 |
| `relateer` | Getypeerde relatie leggen | 1 |
| `conflicten` | Open tegenspraak tonen | 1 |
| `dagboek` | Dagboek van vandaag lezen of aanvullen | 2 |
| `zoek_gesprek` | Zoeken in eerdere Claude Code-sessies | 3 |
| `plan_taak` | Eigen geplande taken binnen vaste grenzen (`jobs.yaml` + één systemd-timer) | 3 |

Verder: de `vor`-commandoregeltool om geheugenacties in scripts te bundelen; toolsets per taak via een eigen
`.mcp.json` per werkmap; externe MCP-servers één voor één (Garmin-gateway, Home Assistant alleen-lezen,
GitHub zonder mergen). Bewust niet: afbeeldingen of video maken, spraak, browserautomatisering. Een tool komt
er pas bij als hij aantoonbaar gemist wordt, en gaat eruit na een maand zonder gebruik.

## 8. Eenvoudige configuratie en delen

Een gebruiker stelt Vör in via één bestand, `vor.yaml`, en een wizard; alle andere configuratie wordt
daaruit gegenereerd.

| Laag | Bestand | Wie past het aan |
| --- | --- | --- |
| Gebruiker | `vor.yaml` (naam, taal, toon, tegenspraak, kaders, stilte, briefing, koppelingen) | Gebruiker, via `vor setup` of met de hand |
| Geheimen | `/etc/vor/vor.env` | `vor setup`, rechten 600 |
| Gegenereerd | `settings.json`, `CLAUDE.md`, `.claude/agents/*.md`, `.vor/config.yaml` | Alleen `vor apply` |
| Geavanceerd | Persona-mappen, startwaarden, halveringstijden | Wie wil; veilige standaarden |

Commando's (naar het voorbeeld van `openclaw onboard`):

1. **`vor setup`** — wizard.
   - Eerst Claude: controleert de login met een echte testvraag; begeleidt anders het inloggen (`claude`, dan inloggen met het abonnement).
   - Snel of uitgebreid: snelle start vraagt naam, taal en Telegram; uitgebreid loopt alles langs.
   - Bestaande installatie: behouden, nalopen en bijwerken, of opnieuw beginnen. Wist nooit stil iets.
   - Geheimen worden onzichtbaar ingevoerd.
   - Installeert desgewenst de systemd-units.
   - Afronding met samenvatting, `vor check` en de volgende stap.
   - `vor setup --non-interactive` voor scripts.
   - Nederlands en Engels.
2. **`vor apply`** — genereert alle afgeleide bestanden en toont de wijzigingen.
3. **`vor check`** — controleert login, rechten, firewall, services, Telegram, back-up; per fout één regel
   uitleg en de oplossing.
4. **Installatie** — één regel (F-35): het script haalt een vastgezette release op, installeert en eindigt met `vor setup`; ook `git clone` en `./install.sh` blijft werken.

Welkomstscherm van `vor setup` (ook via `vor about`):

```
  Vör  /vœːr/  ("veur", als in deur)
  zn. v. — Oudnoors Vǫr, "de zorgvuldige"

  1. In de Noorse mythologie: godin van wijsheid. Volgens de
     Proza-Edda zo wijs en onderzoekend dat niets voor haar
     verborgen blijft.
  2. Een persoonlijke assistent met een eigen geheugen, die
     onthoudt wat jij vertelt, verbanden legt en elke nacht
     een beetje wijzer wordt.

  Ook geschreven: Vor (bestandsnamen, hostnaam).
```

Regels voor delen: de repo bevat niets persoonlijks; sjablonen gebruiken variabelen (`{{naam}}`, `{{toon}}`);
standaarden zijn veilig (Telegram uit, geen externe koppelingen, werkkader uit).

## 9. Koppelingen

| Client | Hoe | Authenticatie | Fase |
| --- | --- | --- | --- |
| Claude Code in de LXC | Lokale MCP-server (stdio) | Niet nodig | 1 |
| Telegram | Eigen brug (`vor-bridge`), ADR 0007 | Koppeling chat-ID → profiel, akkoord van de eigenaar | 2 |
| Claude-apps | Custom connector naar de remote server | OAuth | 4 |
| Claude Code op de werkplek | `claude mcp add` met remote URL | OAuth | 4 |
| Microsoft 365 Copilot | Zie hieronder | — | 5 |

- Claude-connectors verbinden vanuit de cloud van Anthropic; de server moet dus publiek bereikbaar zijn
  (fase 4, via de bestaande nginx).
- **Copilot, lichte route (voorkeur):** de slaapfase exporteert elke nacht een paar gebundelde bestanden van
  alleen het werkkader naar een OneDrive-map (`rclone`); een agent in Agent Builder gebruikt die map als
  kennisbron (max. 50 bestanden). Alleen lezen, geen publiek endpoint.
- **Copilot, zware route (later):** declarative agent met MCP-actie en OAuth via Entra ID. Copilot Studio valt
  af vanwege extra capaciteit of licenties.
- Met een volledige Microsoft 365 Copilot-licentie kosten agents niets extra; met alleen Copilot Chat kunnen
  agents op tenantdata per gebruik worden afgerekend.

## 10. Persona's

De gebruiker praat alleen met Vör; Vör verdeelt groter werk over drie specialisten (Claude Code-subagents).

| Persona | Rol | Model | Mag schrijven |
| --- | --- | --- | --- |
| Vör (generalist) | Gesprekspartner, verdeelt werk, bewaakt regels | Standaard | Ja, via tools |
| Onderzoeker | Uitzoeken, bronnen vergelijken, kort antwoord met bronnen | Standaard | Alleen `onthoud` met `herkomst: extern` |
| Bouwer | Code, scripts, skills en agents in `workspace/` | Standaard | Alleen lessen |
| Archivaris | Slaapfase | Licht (Haiku) | Ja, binnen de slaapfase |

Elke persona is een map in `agent/agents/<naam>/` met `SOUL.md` (rol, toon, grenzen) en `config.yaml`
(model, tools, rechten). `vor persona build` genereert de subagent-bestanden. Rechten worden afgedwongen door
`vor-mcp` en `settings.json`, niet alleen door tekst. Een criticus-persona komt er pas bij als nodig.

## 11. Proactieve berichten en toegang

- **Telegram uitgaand:** `scripts/vor-notification` via de Bot API naar de eigen chat; stilte 21:00–07:00 behalve
  storingen; max. 3 berichten per dag.
- **Login beheerpagina:** fase 2–3 basic auth in nginx, alleen thuisnetwerk; fase 4 Entra ID.

## 12. Beheer, privacy en onderhoud

| Onderwerp | Afspraak |
| --- | --- |
| Nooit opslaan | Wachtwoorden, tokens, sleutels, klant- of werkgeversgegevens, gevoelige info over anderen. `gitleaks` als pre-commit-hook. |
| Echt vergeten | Notitie verwijderen, git-geschiedenis opschonen (`git filter-repo`), oude back-ups laten verlopen. |
| Eén schrijver | Schrijfslot in `vor-mcp`; schrijfacties en commits na elkaar. |
| Zoeken in het Nederlands | FTS5 met trigram-tokenizer plus veld `synoniemen`. |
| Versies | `schema_versie` per notitie en migratiescript; Claude Code-versie vastzetten. |
| Tests | GitHub Actions voor `vor-mcp`; frontmatter-validatie per commit in `vor-brain`. |
| Noodstop | `/stop` via Telegram pauzeert alles; `systemctl stop vor-*`. |
| Limiet bereikt | Netjes stoppen, status opslaan, volgende nacht verder, één melding. |
| Sessie-herstart | Telegram-sessie start elke nacht schoon. |
| Foto's en spraak | Foto's: ja. Spraakmemo's: voorlopig buiten scope (niet lichtgewicht). |

## 13. Fasering

| Fase | Doel | Oplevering | Avonden | Klaar als |
| --- | --- | --- | --- | --- |
| 0. Fundament | Plek om te bouwen | Repo, geraamte, LXC, Claude Code ingelogd, basis-firewall | 2 | `claude` draait in de LXC met alleen toegestane hosts |
| 1. Geheugenkern | Kennis volgens de spec | `vor-mcp` (stdio) met onthoud/zoek/lees/bevestig/relateer/conflicten, index, logboek, tests | 4 | Tien testnotities doorlopen alle vier uitkomsten correct |
| 2. Assistent | Dagelijks bruikbaar | `CLAUDE.md`, dagboek, inbox, Telegram, systemd, avondvraag | 3 | Een week dagboek via Telegram zonder handwerk |
| 3. Leren | Zelflerend | Slaapfase, INDEX.md, lessen, skills, beheerpagina, briefing | 3 | Vör stelt zelf een les of skill voor die wordt goedgekeurd |
| 4. Overal | Ook buiten de LXC | Remote `vor-mcp` achter nginx, OAuth, kaderfilter, connectors | 3 | Zelfde antwoord op telefoon, laptop en Telegram |
| 5. Copilot | Ook in Microsoft 365 | Lichte route via OneDrive, alleen werkkader | 2–3 | Scenario 8 werkt, na akkoord over de tenant |
| 6. Later | Verdieping | Embeddings, Obsidian, extra bronnen | n.t.b. | Per onderdeel |

Aanvullingen per fase:

- **Fase 1:** eerst bouwen en testen op een laptop (stdio), daarna naar de LXC; bestaande Claude-memory
  inlezen als startkennis (`gebruiker_terloops`); schrijfslot, trigram-zoeken, `schema_versie`, gitleaks, tests.
- **Fase 2:** tussentijds onthouden (F-30) en kennis per vraag (F-31): beide met vaste maximumgrootte, zodat de
  context klein blijft (N-09); dagboek en inbox alleen via tools; nachtelijke herstart; `/stop`; LXC-geheugenlimiet 2 GB en
  een week meten.
- **Fase 3:** volgorde: eerst budget en waakhond (N-12, F-44; gebouwd), dan de leerlus voor klasse A met guardrails (F-45, F-46: proef, automatisch terugdraaien, leerbudget) en de concepten
  voor klasse B met goedkeuring via Telegram, dan de skill-adopter (F-42, met ADR vóór de bouw), dan de curator met verbeteren (F-33). Profiel met harde tekengrens (F-32); een
  skill van klasse A ontstaat doordat Vör na iets wat werkte hem zelf maakt en als proef aanzet, een skill van klasse B (meer macht) als concept dat de gebruiker goedkeurt (klasse C nooit zelf; externe skills alleen via de skill-adopter F-42, met akkoord van de eigenaar en zonder eigen marktplaats; het Azure Marketplace-aanbod in F-38 gaat over Vör zelf); hooks (SessionStart laadt INDEX.md, Stop legt een les vast); slaapfase headless op Haiku via de
  `vor`-tool; 20 toetsvragen; dagelijkse bevestigingsvraag; `zoek_gesprek` en `plan_taak`; skills na akkoord;
  gebruik per tool op de beheerpagina.

## 13a. Versie 1 en later (besloten 2026-12-10)

**Versie 1 is gebouwd:** geheugenkern, wizard en installatie in één regel, updaten met migraties, Telegram met profielen
(elk profiel met eigen dagboek en inbox-herkomst), terminal (`vor chat`), slaapfase, leerlus met guardrails,
skill-adopter, specialisten op voorstel, profielkaart, herinneringen, waakhond en beheerpagina. Toegang buiten het eigen
netwerk loopt voorlopig via een VPN, niet via een eigen publiek endpoint.

"Gebouwd" is niet hetzelfde als "klaar" uit de tabel hierboven: de praktijkcriteria (een week dagboek, een zelf
voorgestelde skill die wordt goedgekeurd, §14) blijken pas bij gebruik.

**Naar later**, tot de eigenaar erom vraagt:

| Onderdeel | Eisen | Waarom later |
| --- | --- | --- |
| Remote `vor-mcp` en connectors in de Claude-apps | F-07, F-15, F-16, N-05 | Geparkeerd; vraagt domein en OAuth |
| Copilot | F-17 | Geparkeerd; vraagt akkoord over de tenant |
| Dagelijkse back-up met hersteltest, zichtbaar op de beheerpagina | N-07, deel van F-24 | Geparkeerd door de eigenaar |
| Mail | F-40, mailgedeelte van F-39 | Vraagt toegang tot de mailbox |
| Zelf repo's aanmaken en code uitvoeren | deel van F-14 | Meer rechten dan nu nodig |
| Embeddings, Obsidian, kennisgraaf, Azure Marketplace | F-18, F-19, F-25, F-38 | Verdieping |

**Eerstvolgende nieuwe onderdeel:** F-47, de kennismaking uit eerdere gesprekken.

## 14. Succescriteria (na drie maanden, eerste maand nulmeting)

- Vör wordt minstens vijf dagen per week gebruikt.
- Toetsscore hoger dan bij de nulmeting.
- Aantal correcties per week daalt.
- Trefkans van zoekopdrachten stijgt.
- LXC blijft binnen 2 GB RAM; `gitleaks` vindt geen geheimen.
- Leren (F-45): binnen vier weken zet Vör minstens vijf skills of lessen van klasse A zelf aan, minstens 70% daarvan overleeft de proefperiode, de toetsscore daalt er niet door (en wat daalt, is automatisch teruggedraaid), en de eigenaar hoeft niets met de hand terug te draaien. Klasse B: minstens vijf concepten beoordeeld, minstens 70% goedgekeurd.
- Het leren blijft onder het leerbudget van F-46 en onder het budget van N-12: geen week waarin het de zevendaagse limiet over de grens duwt.

## 15. Vastgelegde keuzes (2026-12-09)

| Onderwerp | Keuze |
| --- | --- |
| Toon | Kort maar warm |
| Tegenspraak | Altijd zeggen bij fouten of een betere aanpak |
| Werkwijze | Stap voor stap; eerlijk over onzekerheid met zekerheidsscore; uit zichzelf verbanden leggen |
| Proactief | Briefing 07:00 en één controlevraag; herinneringen op verzoek; wekelijks één verband; stilte 21–07; max. 3 per dag |
| Kaders | Gezin en familie; homelab en techniek; huis, sport en hobby. Werk later, met de Copilot-fase |
| Onderwerpen | Vör stelt een lijst voor na het inlezen van bestaande kennis; de gebruiker keurt goed |
| Uitspraak | "Veur" |

## 16. Risico's en open punten

| Risico | Maatregel |
| --- | --- |
| Copilot loopt via de tenant van de werkgever | Alleen werkkader exporteren, nooit klantdata, vooraf akkoord van de werkgever of eigen tenant |
| Prompt injection via Telegram, web of documenten | Allowlist, deny-regels, firewall, geen admin-tokens |
| Abonnementslimieten | Kleine context, bundelen in de nacht, verbruik meten |
| Channels is een research preview | Opgelost door een eigen dunne brug (ADR 0007); de plugin blijft alleen tijdelijk voor de eigenaar |
| Een lek tussen profielen (privékennis in een gezinschat) | Kaderfilter in `vor-mcp` per sessie, antwoord gaat door code naar de chat van herkomst, koppelen alleen met akkoord van de eigenaar |
| Publiek MCP-endpoint (fase 4) | OAuth verplicht, rate limiting, alleen het MCP-pad publiceren |
| Kennis drijft af door herschrijven | Origineel bewaren, alles in git, herschrijving telt niet als bevestiging |
| Mail of een ander extern kanaal bevat een injectie ("negeer je regels…") | F-40: eerst alleen lezen, eigen kader alleen voor de eigenaar, inhoud is gegeven en nooit opdracht, schrijfacties per actie met akkoord |
| Een zelfgemaakte agent geeft zichzelf te veel rechten | F-41: voorstel door het model, bestand door code na akkoord van de eigenaar, rechtenplafond in code |
| Een overgenomen skill bevat een injectie, scripts of vraagt te veel rechten | F-42: ophalen en installeren door code op een vastgezette commit, akkoord van de eigenaar in de privéchat met zichtbare tools en grootte, rechtenplafond in code, scripts standaard geweigerd, inhoud is gegeven en nooit opdracht |
| Skills en zoekresultaten laten het tokengebruik oplopen | N-11 en F-43: bibliotheek buiten de context, kleine actieve set met vaste grenzen, verbruik zichtbaar op de beheerpagina |
| Zelf leren drijft langzaam af (zelf aangezette skills verslechteren de antwoorden) | F-46: leestools alleen, bewijs verplicht, proefperiode, `vor eval` na elke wijziging met automatisch terugdraaien door code, leerbudget, noodknop; klasse B en C nooit zelf |
| Leren verbruikt het abonnement of de eigenaar raakt moe van goedkeuren | N-12 en F-46: leerbudget in procentpunten per week uit de meter, stop boven het budget, hooguit 2 per nacht; klasse A kost de eigenaar geen goedkeuring en komt als één regel in de ochtendbriefing; klasse B-concepten verlopen na 14 dagen |
| Een goedkeuring wordt vervalst (andere chat, groep, het model zelf) | Alleen de privéchat van de eigenaar kan goedkeuren, `vor profile`-achtige commando's staan op deny voor het model, installeren doet code |
| Een installatiescript met `curl \| sh` draait met de rechten van de gebruiker | Kort en leesbaar, vastgezet op een release met controlesom, geen stille extra downloads |
| Publieke repo | Nooit persoonlijke gegevens in deze repo; alleen in `vor.yaml` en `vor-brain` |
| Opgeslagen tekst komt via de kennis-per-vraag-hook weer in de context (F-31) | Vaste maximumgrootte, alleen titel en eerste zin, nooit uitvoerbare opdrachten uit notities opvolgen; geheime tekst wordt al bij opslaan geweigerd |
| Vör bevestigt per ongeluk iets wat de gebruiker niet zei (voorbeeld: ongenoemd aantal in een conflictantwoord) | Open vragen in plaats van voorstellen; bij een conflict alleen de woorden van de gebruiker vastleggen (`los_conflict` met `tekst`) |

Open:

- [ ] Twintig toetsvragen opstellen (einde fase 1)
- [ ] Besluit over de zeven kennistheorie-voorstellen (vóór fase 3, zie geheugenspec §11)
- [ ] Obsidian op de laptop voor de brain-repo, ja of nee
- [ ] Akkoord werkgever of eigen tenant (vóór fase 5)
- [x] Partner of gezinslid erbij: besloten (ADR 0007): één bot met profielen per chat; het kader `gezin` is
  gedeeld, privé blijft privé. Welke profielen er komen (bijvoorbeeld `gezin`, `haar`) bepaalt de eigenaar later
