# Lessons learned

Korte lessen uit het bouwen van Vör. Nieuwste bovenaan. Per les: wat er gebeurde, en wat we voortaan doen.

## 2026-12-11

- **Sla geen test over omdat hij lokaal faalt; zorg dat hij lokaal kan draaien.** Een test die op macOS stukging (GNU `timeout`
  ontbreekt) liet ik weg, en juist die testte de hernoemde commando's: CI werd rood op `main`. Draai de hele suite voor je
  mergt, desnoods met een shim voor het ontbrekende programma, en kijk na het mergen of CI op `main` groen is.
- **Het slot-register van een proces wordt na een `fork` geërfd, het slot zelf niet.** Het kindproces dacht het slot al te hebben
  en wachtte niet. Het register hoort bij een proces-ID en begint in een kind opnieuw.

- **Een tool hernoemen raakt ook wat het model leest.** Werkregels, persona's, hooks en prompts in Python noemen tools in
  backticks; dat model roept anders een tool aan die niet meer bestaat. Zoek na het hernoemen ook de bare namen in tekst, en laat
  een test de lijst van geregistreerde tools tegen de permissies en de werkregels leggen.

- **Een hernoeming van commando's raakt meer dan de parser.** Permissieregels (`Bash(vor zoek:*)`), systemd-units, `vor-nacht`,
  de persona's, de clientscripts en de CI roepen ze aan op tekst. Pas ze in één keer aan met één vertaaltabel, laat de oude
  namen als alias werken, en werk eerst de LXC bij (`vor update`) vóór je de clientscripts op een laptop gebruikt. Bij
  `add_argument` met twee vlaggen bepaalt de eerste lange vlag `dest`; zet `dest=` expliciet zodat de handlers niet veranderen.
- **Test op gelijktijdige lezers mag niet eisen dat alles gecommit is.** Lezers loggen `zoek` zonder te committen, dus
  `git status` kan terecht een gewijzigd logboek tonen.

- **Een `flock` op een nieuw bestandshandvat blokkeert ook je eigen proces.** Toen lezers (`zoek`) het schrijfslot gingen
  nemen voor het herbouwen van de index, hing `onthoud` zichzelf vast: het houdt het slot en roept intern `zoek` aan. Het slot
  is nu herbruikbaar binnen één thread (teller per slotbestand). Test het slot dus altijd met geneste aanroepen, en laat een
  test het slot vasthouden vanuit een andere thread of ander proces; binnen dezelfde thread slaagt een tweede `schrijfslot` nu.
- **Een lezer die de index "verouderd" vindt, kan een schrijver halverwege betrappen.** De schrijver zet de handtekening pas
  na de notities. Herbouw als lezer daarom alleen onder het slot en controleer na het wachten opnieuw (ADR 0011).
- **Bij een revert horen logboek en ID-teller niet mee terug.** Beide staan in git; een gewone `git revert` van een
  aanmaak-commit zou het ID vrijgeven en het gebruik uit het logboek wissen. `vor brain revert` zet beide terug naar de stand van
  vóór de revert. De allereerste commit en merges worden geweigerd.

## 2026-12-10

- **Een installatiescript is pas getest op een schone machine.** De eerste echte run in CI vond dat `vor` voor de nieuwe
  gebruiker niet op het pad stond. En controleer na een push dat een nieuwe CI-job ook echt in de lijst staat: hij was in een
  verkeerd bestand beland en "alles groen" zei niets.
- **Een zoek-en-vervang in een script die niets vindt, faalt stil.** Vijf lessen van vandaag stonden in geen enkel bestand: het
  eerste script vergat op te slaan, de latere vervingen een kop die er dus niet was, en het bericht en de PR zeiden wel dat de
  les was toegevoegd. Voortaan: bij elke vervanging eerst `assert oud in tekst`, en na het schrijven met `git diff --stat`
  nakijken dat elk genoemd bestand echt is gewijzigd.
- **Een vervangen onderdeel blijft aan staan tot je het uitzet.** De oude Telegram-plugin (van vóór de brug) stond op de LXC nog
  aan op gebruikersniveau. Alleen de brug zette hem per aanroep uit; toets, leerlus, archivaris en handmatige sessies laadden
  hem en konden dezelfde bot gaan lezen. Nu staat hij uit in de werkmap-instellingen en op de LXC. Bij een vervanging: ook het
  oude uitschakelen en op de echte machine nakijken (`claude plugin list`). Gesynchroniseerde plugins van claude.ai laden ook
  mee en kosten context in elke sessie.
- **Wat van buiten komt, kan een snelkoppeling zijn.** De skill-adopter las `SKILL.md` uit een gekloonde repo; een symlink had
  naar het geheimenbestand kunnen wijzen. Bij alles van elders: geen symlinks, bij een geheim weigeren, nooit tools vooraf
  goedkeuren buiten lezen, en namen uit een chat of van het model valideren voordat ze een pad worden.
- **Een automatische rem zonder geheugen draait rondjes.** Na het terugdraaien zou de leraar de volgende nacht dezelfde skill
  maken en weer toetsen. Gevonden door de lus met dummygegevens in een wegwerpomgeving te draaien (`VOR_CONFIG` naar een eigen
  brain, staat en runtime), niet door tests met nepdelen. Een nieuwe lus eerst een keer echt draaien met dummydata.
- **De meter-mod schrijft altijd naar `/var/lib/vor`.** Wijzigt iemand `paden.staat`, dan tellen limiet en skillgebruik niet meer
  mee, zonder foutmelding.
- **Een test die naar de echte staatmap schrijft, wordt vanzelf onbetrouwbaar.** De teller van de herinnering schreef in
  `~/.local/state/vor/`. Tests zetten de staatmap naar `tmp_path` en zetten nieuwe tellers in de testomgeving uit.
- **Terugdraaien met `git revert` mag nooit door een handeling van de eigenaar heen.** `terugdraaien` stopt bij de eerste commit
  die niet van de slaapfase is en breekt een mislukte revert af.
- **Een bericht dat iets belooft, moet een pad hebben.** Een melding noemde een actie die het model niet mag uitvoeren; nu zijn het
  commando's van de brug (code, alleen voor de eigenaar).

## 2026-12-09

- **Een nieuw commando in `pyproject.toml` bestaat nog niet op een bestaande installatie.** `vor update` installeert het
  pakket opnieuw, maar de symlinks in `~/.local/bin` maakt alleen `install.sh`. Een hook die `vor-hook` aanriep, deed dus
  stil niets (en zo hoort het, bij een hook). Voortaan: een nieuw commando in `install.sh` zetten, en in het script dat
  het aanroept ook naast `vor` zoeken. Rooktest op de LXC vóór je iets aanzet.
- **Een hook is een tweede pad dat mislukt zonder dat iemand het ziet.** Daarom: exit 0 bij elke fout, harde
  tijdslimiet, en een meting (`vor toets` met verbruik) die laat zien of het ding écht werkt.

- **Een testlus die alleen geslaagde aanroepen telt, hangt eeuwig.** In de test van de Telegram-lus raakte de
  stop-teller nooit vol omdat een mislukte `getUpdates` (conflict) niet meetelde. Tel pogingen, niet successen,
  en geef lus-tests altijd een harde grens.
- **Eén bot heeft één lezer (`getUpdates`).** Plugin en brug tegelijk geeft 409 bij beide. `vor-brug.service` heeft
  `Conflicts=vor-agent.service` en `vor check` meldt als beide draaien.
- **Een proces dat geheimen heeft, geeft zijn omgeving niet door.** De brug draait met het bottoken in zijn
  omgeving; de Claude-sessie die hij per bericht start krijgt een schone omgeving (zonder `TELEGRAM_*`) en een
  expliciet `VOR_KADERS`, ook als dat in de omgeving van de brug per ongeluk is gezet.
- **Een afzendernaam is invoer.** Hij komt in de prompt; haakjes, regeleinden en het scheidingsteken worden
  verwijderd zodat niemand de kop `[kanaal · naam]` kan vervalsen.
- **Wat de eigenaar moet beslissen, zet je expliciet op `deny` voor het model.** Een koppeling aan een profiel
  (toegang!) mag nooit via een prompt tot stand komen. Daarom staan `vor profiel`, `vor setup`, `vor apply`
  en `vor update` op deny, en lezen sessies `/var/lib/vor` en `/etc/vor` (koppelingen, token) niet.
- **In een niet-vertrouwde map negeert Claude Code de `allow`-regels uit `settings.json`** (de `deny`-regels
  blijven gelden). Een nieuwe profielmap is nooit interactief goedgekeurd, dus in `claude -p` werden de
  geheugentools geweigerd. De brug geeft de toegestane tools daarom mee met `--allowedTools` (getest: werkt
  zonder vertrouwensdialoog) en raakt `~/.claude.json` niet aan.
- **Claude Code laadt `CLAUDE.md` van alle mappen boven de werkmap.** Een profielmap in of onder de werkmap van
  de eigenaar zou diens werkregels (met alle kaders) erven. Profielmappen staan daarom los ervan
  (`paden.profielen`) en `vor apply` weigert een pad erbinnen.
- **Een plugin op gebruikersniveau draait in elke sessie mee.** De Telegram-plugin hoort alleen in de agent van
  de eigenaar; in beperkte profielen staat hij uitgezet (`enabledPlugins`), anders lezen twee sessies één bot.
- **Een filter moet elke leesroute dekken, niet alleen `zoek`.** Bij het kaderfilter lekte kennis eerst langs
  vijf andere wegen: de kandidaten van `onthoud`, relaties in `lees`, `conflicten`, het dagboek en `INDEX.md`
  (dat de SessionStart-hook inlas). En een beperkte sessie die schrijft herschrijft `INDEX.md`; dat moet
  de volledige index blijven. Zoek bij zo'n slot eerst alle plekken waar een notitie of titel de uitvoer
  haalt, en test per plek.
- **Een filter mag niet verraden wat er achter zit.** Een notitie buiten het filter geeft dezelfde melding
  als een notitie die niet bestaat, en foutmeldingen noemen alleen de toegestane kaders.
- **Een vraag met een voorstel krijgt "ja", en dan weet je niets.** Bij een conflict zei de gebruiker "suiker
  en melk graag"; Vör bevestigde de hele notitie, inclusief "twee suikers" dat uit een testfeit kwam en niet
  van de gebruiker. `los_conflict` bevestigt een notitie als geheel. Nu: Vör vraagt open ("hoeveel suiker?"), en
  bevestigt alleen wat de gebruiker zei (`tekst` bij `los_conflict`; de oude tekst blijft in git).
- **Grijze voorgestelde invoer in tmux is geen getypte invoer.** Claude Code toont een voorstel voor de
  volgende vraag in de invoerregel; `tmux capture-pane` laat dat zien alsof het getypt is. Controleer het
  logboek en de sessie voordat je zegt dat de gebruiker iets heeft gezegd.
- **Telegram-plugin (Channels) werkt, met drie punten.** (1) Hij draait op Bun; de systemd-unit heeft een eigen
  `PATH` nodig. (2) Zet je numerieke ID direct in `~/.claude/channels/telegram/access.json` met `dmPolicy:
  allowlist`; koppelcode is dan niet nodig. (3) De allowlist wordt bij elk bericht opnieuw gelezen. Berichten
  van vóór het starten worden alsnog afgeleverd (de eerste "hoi" kwam binnen).
- **De LXC draait in UTC.** `OnCalendar=03:00` was dus 04:00 Nederlandse tijd. Zet de tijdzone in de timer
  zelf (`03:00:00 Europe/Amsterdam`); dat blijft kloppen bij zomertijd. Controle: `systemd-analyze calendar`.
- **Tests voor het beheerwerk draaien op Linux, niet op macOS.** `vor-nacht` gebruikt `timeout`, dat op een Mac
  ontbreekt (één test faalt lokaal). Draai de suite op de LXC met de hele repo in de map (de tests zoeken
  `agent/` en `scripts/` via de repo-root), en zet geen testvenv in de repo.
- **Headless (`claude -p`) weigert elk Bash-commando buiten de allow-lijst**, dus een geweigerde `cat` bewijst
  de deny-regels niet. Alleen de Read/Edit-weigering van het brein is een echte deny-regel.
- **Eerste echte test: `vor` verbonden in Claude Code.** Maar de connectors van het claude.ai-account
  (Microsoft 365, Drive, Garmin, Docs) laadden ook mee in Vör. Dat botst met "werk later" en het akkoord van de
  werkgever. Nu uit met `disableClaudeAiConnectors` en `ENABLE_CLAUDEAI_MCP_SERVERS=false` (settings én
  systemd). Koppelingen voor Vör komen alleen via `.mcp.json`, per besluit.
- **`Write(...)`-regels doen niets in Claude Code**; alleen `Edit(...)` geldt voor alle bestandsbewerkingen.
  Claude Code waarschuwt er zelf voor bij het starten.
- **`git fetch origin main` werkt niet in elke clone.** Zonder fetch-refspec (zoals in de Claude-sessie) komt
  er geen `origin/main`. Altijd met expliciete refspec: `+refs/heads/main:refs/remotes/origin/main`.
- **Na een update draait het proces nog de oude code.** `vor update` start `vor apply` en `vor check` daarom
  in een nieuw proces.
- **`claude setup-token` logt niet in.** Het geeft een langlevend token voor `CLAUDE_CODE_OAUTH_TOKEN` (CI,
  headless). Gewoon inloggen met het abonnement gaat door `claude` te starten; dat bewaart de login voor
  dezelfde gebruiker, ook voor `claude -p` en de systemd-units.
- **Bij het schrijven van het runbook kwamen drie fouten boven:** `htpasswd` in `/etc/vor` (700, alleen
  vor) was onleesbaar voor nginx; `systemctl restart` na de slaapfase zou `vor-agent` starten terwijl die nog
  niet ingericht is, en kan als User=vor niet eens (nu `+…try-restart`). Een runbook stap voor stap uitschrijven
  is een goede review.
- **Wat code kan, hoort niet bij het model.** De slaapfase was eerst één grote opdracht aan de archivaris.
  Nu rekent `vor slaapfase` alles uit en start de archivaris alleen als er inbox of dubbelen zijn. Scheelt
  elke nacht een sessie op het abonnement.
- **`.gitignore` bevat ".git".** Een filter op de tekst "/.git" gooit ook `.gitignore` en `.gitkeep` weg;
  vergelijk op padonderdelen.
- **Bronnotities horen niet in zoekresultaten.** Ze leken op kennis ("printer" in een URL); `zoek` slaat
  type `bron` nu over.
- **Grote bewerkscripts met veel losse vervangingen falen halverwege** en dan is de helft al gecommit.
  Voortaan eerst `git diff --stat` bekijken vóór de commit.
- **Tests gingen lokaal goed en in CI fout:** `vor check` vond in CI geen Claude Code. Voortaan in tests nooit
  afhangen van wat er op de machine staat (monkeypatch), en vóór het mergen de CI-uitslag afwachten.
- **Een attribuut en een methode met dezelfde naam (`Index.pad`) botsen stil.** Pas bij gebruik viel het op
  ("PosixPath is not callable"). Voortaan unieke namen en eerst een rooktest met het echte pad.
- **MCP SDK 2.x: `call_tool` geeft een `CallToolResult`**; de tekst staat in `.content[0].text`.
- **Een lees-tool moet ook de index verversen.** Handmatige wijzigingen werden pas na een schrijfactie gezien.
  Nu controleert elke leesactie de handtekening (aantal, grootte, nieuwste mtime; goedkoop).
- **Elke dag een bronnotitie voor "gesprek" was rommel.** Wat de gebruiker zegt telt nu als bron
  `gesprek:JJJJ-MM-DD` zonder aparte notitie.
- **Absolute paden in Claude Code-rechten beginnen met `//`.** `Read(/srv/x/**)` is relatief aan de map van
  het settings-bestand; voor een absoluut pad is het `Read(//srv/x/**)`.
- **Een `.mcp.json` in de projectmap vraagt eenmalig goedkeuring.** Ook met `enabledMcpjsonServers` toont
  `claude mcp list` "Pending approval" tot de map in een interactieve sessie vertrouwd is. Hoort bij de
  installatiestappen.
- **Standaardargument `uit=sys.stdout` wordt bij import vastgelegd.** Daardoor ving pytest de uitvoer niet.
  Voortaan `uit=None` en binnen de functie `uit = uit or sys.stdout`.
- **Tijden in YAML altijd tussen aanhalingstekens.** YAML 1.1 leest `21:00` zonder aanhalingstekens als
  getal (1260). De controle van `vor.yaml` zegt dat er nu bij.
- **Mergen door Claude mag, als de eigenaar het zegt.** Zonder expliciete opdracht wordt mergen geblokkeerd;
  sinds 2026-12-09 merget Claude eigen PR's na groene tests (via `gh api -X PUT .../pulls/<n>/merge`).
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
