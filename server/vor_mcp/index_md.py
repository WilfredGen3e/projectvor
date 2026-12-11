"""INDEX.md: de compacte startcontext van Vör (spec §10). Gegenereerd, nooit met de hand bewerken."""

from __future__ import annotations

from typing import TYPE_CHECKING, Iterable

if TYPE_CHECKING:
    from .geheugen import Geheugen

KOP = "# Geheugenindex\n\n<!-- Gegenereerd door vor-mcp. Niet met de hand bewerken. -->\n"


def _regel(rij, eff) -> str:
    z = f" ({eff:.2f})" if eff is not None else ""
    return f"- [[{rij['id']}]] {rij['titel']}{z}"


def maak_index_md(g: "Geheugen", kaders: "Iterable[str] | None" = None) -> str:
    """De index. Zonder `kaders` de volledige (voor de eigenaar); met `kaders` alleen die kaders, zonder
    dagboek en bronnen, voor een beperkte sessie."""
    toegestaan = None if kaders is None else frozenset(kaders)

    def mag(r) -> bool:
        if toegestaan is None:
            return True
        return r["type"] not in ("dagboek", "bron") and r["kader"] in toegestaan

    rijen = [r for r in g.index.alle() if r["status"] in ("actief", "conflict") and mag(r)]
    eff = {r["id"]: g.effectief(r) for r in rijen}

    def sterkste(filter_, n):
        kies = [r for r in rijen if filter_(r)]
        kies.sort(key=lambda r: (-(eff[r["id"]] or 0), r["id"]))
        return kies[:n]

    delen: list[tuple[str, list[str]]] = []
    conflicten = [c for c in g.conflicten(alle=True)["conflicten"]
                  if toegestaan is None or all(
                      (r := g.index.rij(c[k]["id"])) and mag(r) for k in ("nieuw", "oud"))]
    if conflicten:
        delen.append(("Open conflicten (voorleggen aan de gebruiker)", [
            f"- [[{c['nieuw']['id']}]] weerspreekt [[{c['oud']['id']}]]: {c['oud']['titel']}" for c in conflicten
        ]))
    delen.append(("Voorkeuren", [_regel(r, eff[r["id"]]) for r in sterkste(lambda r: r["type"] == "voorkeur", 10)]))
    delen.append(("Lopende projecten", [_regel(r, None) for r in sterkste(lambda r: r["type"] == "project", 10)]))
    for kader in g.inst["kaders"]:
        if toegestaan is not None and kader not in toegestaan:
            continue
        delen.append((f"Kader {kader}", [
            _regel(r, eff[r["id"]])
            for r in sterkste(lambda r, k=kader: r["kader"] == k and r["type"] in ("kennis", "beslissing", "inzicht"), 3)
        ]))
    lessen = sorted((r for r in rijen if r["type"] == "les"), key=lambda r: r["aangemaakt"] or "", reverse=True)[:5]
    delen.append(("Recente lessen", [_regel(r, eff[r["id"]]) for r in lessen]))
    delen.append(("Mensen", [_regel(r, None) for r in sterkste(lambda r: r["type"] == "persoon", 15)]))

    tekst = KOP
    budget = int(g.inst["index_max_bytes"])
    for titel, regels in delen:
        if not regels:
            continue
        blok = f"\n## {titel}\n\n" + "\n".join(regels) + "\n"
        if len((tekst + blok).encode()) > budget:
            tekst += "\n_(ingekort; gebruik search voor meer)_\n"
            break
        tekst += blok
    if tekst == KOP:
        tekst += "\nNog leeg. Vör vult dit vanzelf.\n"
    return tekst


def schrijf_index_md(g: "Geheugen") -> None:
    pad = g.brain / "INDEX.md"
    tekst = maak_index_md(g)
    if not pad.exists() or pad.read_text(encoding="utf-8") != tekst:
        pad.write_text(tekst, encoding="utf-8")
