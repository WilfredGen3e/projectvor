# ADR 0002 — Kennis blijft op de LXC

- **Status:** aangenomen
- **Datum:** 2026-12-08

## Context

`vor-brain` bevat dagboek, gezinsinformatie en persoonlijke kennis. Een privé-repo op GitHub is niet
versleuteld en vergroot het aantal plekken waar die data staat.

## Besluit

`vor-brain` is een lokale git-repo op de LXC zonder remote. Back-up gaat via de Proxmox-back-up van de
LXC (dagelijks, naar een andere node of de NAS, maandelijkse hersteltest). Een nachtelijke export als
`.tar.gz` staat op de beheerpagina, achter een login. Alleen de code (`vor`) staat op GitHub.

## Gevolgen

- De Proxmox-back-up is de enige kopie buiten de LXC en moet dus werken én getest worden.
- Echt vergeten betekent: git-geschiedenis opschonen en wachten tot oude back-ups verlopen.
