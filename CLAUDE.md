# Ontwikkelen aan Vör

Dit bestand is voor Claude-sessies die aan deze repo bouwen, op welk apparaat dan ook. Het is niet de
`CLAUDE.md` van Vör zelf; die wordt gegenereerd uit `agent/CLAUDE.md.template`.

## Begin van elke sessie

1. Lees `PROGRESS.md` (waar staan we, wat is de volgende stap).
2. Lees `LESSONS.md` (wat niet opnieuw fout moet gaan).
3. Lees zo nodig `docs/prd.md` en `docs/geheugenspec.md`.

## Afspraken

- Claude bouwt alle code; de eigenaar raakt de code niet aan.
- Eén branch en één PR per onderdeel; nooit direct naar `main` pushen.
- Tests in `server/` moeten slagen (`pytest`) voordat een PR open gaat.
- Claude mag eigen PR's mergen als de tests slagen en de persoonlijke-gegevenscheck schoon is (de eigenaar
  is de enige contributor). Vör zelf merget nooit.
- Uitleg aan de eigenaar: in het Nederlands, kort, stap voor stap (één stap, wachten op "gedaan").
- Lichtgewicht: geen Docker, geen extra services, geen vectordatabase zonder besluit.
- Belangrijke ontwerpkeuzes krijgen een ADR in `docs/adr/`.

## Publieke repo

Deze repo is publiek. Zet er nooit persoonlijke gegevens in: geen namen, werkgever, klanten, adressen,
tokens of links naar privédocumenten. Persoonlijke invulling hoort in `vor.yaml` (gitignored) en in
`vor-brain` (alleen op de LXC). Controleer vóór elke push met een `grep` op persoonlijke termen.

## Einde van elke sessie

- Werk `PROGRESS.md` bij: wat is gedaan, wat is de volgende stap.
- Voeg nieuwe lessen toe aan `LESSONS.md` (nieuwste bovenaan).
- Wijzigt de scope of een eis: werk `docs/prd.md` of `docs/geheugenspec.md` bij in dezelfde PR.
