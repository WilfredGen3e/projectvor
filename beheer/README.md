# Beheerpagina en export (fase 3)

Eén statische HTML-pagina, elke nacht gegenereerd door de slaapfase uit de SQLite-index en het logboek.
Geen webserver of proces van eigen; nginx serveert het bestand.

Inhoud (zie PRD, secties Beheerpagina en Geheugenmonitoring):

- Overzicht: notities per type en kader, zekerheidsverdeling, groei per week
- Gebruik: actief en ongebruikt geheugen (%), top-onderwerpen, trefkans, kennisgaten
- Instroom: nieuwe kennis per bron, uitkomstverdeling, archief in/uit
- Aandacht: open conflicten, tegenbewijs, bijna-archief
- Gezondheid: services, laatste slaapfase, laatste Proxmox-back-up
- Verbruik: tool-aanroepen per dag en per tool
- Export: download van de laatste zeven exports van `vor-brain` (`.tar.gz`)

Uitvoer: `/var/www/vor/index.html` en `/var/www/vor/export/`.
