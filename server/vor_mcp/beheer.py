"""Beheerpagina: één statische HTML-pagina uit de index en het logboek (PRD §4, F-20 t/m F-27).

Alleen-lezen. Geen JavaScript, geen externe bestanden: werkt achter nginx met basic auth.
"""

from __future__ import annotations

import html
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from . import __version__, logboek
from .export import exports
from .geheugen import Geheugen
from .onderhoud import laatste_slaapfase
from .update import laatste_status

ACTIEF = ("actief", "conflict", "tegenbewijs")
BANDEN = [("< 0,3", 0.0, 0.3), ("0,3–0,6", 0.3, 0.6), ("0,6–0,8", 0.6, 0.8), ("> 0,8", 0.8, 1.01)]


def _tijd(regel: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(regel["t"])
    except (KeyError, ValueError):
        return None


def _dag(waarde) -> date | None:
    return date.fromisoformat(waarde[:10]) if isinstance(waarde, str) and waarde else None


def metingen(g: Geheugen, *, vandaag: date | None = None) -> dict:
    vandaag = vandaag or g.vandaag()
    rijen = g.index.alle()
    actief = [r for r in rijen if r["status"] in ACTIEF and r["type"] != "dagboek"]
    log = logboek.lees(g.brain)

    # Overzicht
    per_type_kader: dict[str, Counter] = defaultdict(Counter)
    for r in actief:
        per_type_kader[r["type"]][r["kader"] or "-"] += 1
    met_z = [(r, g.effectief(r)) for r in actief if r["zekerheid"] is not None]
    banden = {naam: sum(1 for _, z in met_z if laag <= z < hoog) for naam, laag, hoog in BANDEN}
    weken = []
    for w in range(7, -1, -1):
        start = vandaag - timedelta(days=vandaag.weekday() + 7 * w)
        eind = start + timedelta(days=7)
        weken.append((f"{start:%d-%m}", sum(1 for r in rijen if (d := _dag(r["aangemaakt"])) and start <= d < eind)))

    # Aandacht
    tegenbewijs = [r for r in rijen if r["status"] == "tegenbewijs"]
    bijna = sorted(((r, z) for r, z in met_z if r["status"] == "actief" and z < 0.3), key=lambda x: x[1])[:15]

    # Gebruik
    grens = vandaag - timedelta(days=30)
    recent = sum(1 for r in actief if (d := _dag(r["laatst_gebruikt"])) and d >= grens)
    nooit = sum(1 for r in actief if not r["laatst_gebruikt"] and (d := _dag(r["aangemaakt"])) and d < grens)
    week = vandaag - timedelta(days=7)
    gebruikt = Counter()
    for regel in log:
        t = _tijd(regel)
        if not t or t.date() < week:
            continue
        if regel.get("actie") == "lees" and regel.get("id"):
            gebruikt[regel["id"]] += 1
        elif regel.get("actie") == "zoek":
            for id_ in regel.get("ids") or []:
                gebruikt[id_] += 1
    titels = {r["id"]: r["titel"] for r in rijen}
    top = [(i, titels.get(i, i), n) for i, n in gebruikt.most_common(10)]

    # Vinden: trefkans = zoekopdracht met treffers waarvan er binnen 30 minuten één gelezen is.
    zoeken = [r for r in log if r.get("actie") == "zoek" and (t := _tijd(r)) and t.date() >= grens]
    lezen = [(r["id"], _tijd(r)) for r in log if r.get("actie") == "lees" and _tijd(r)]
    raak = 0
    for z in zoeken:
        t0 = _tijd(z)
        ids = set(z.get("ids") or [])
        if ids and any(i in ids and t0 <= t <= t0 + timedelta(minutes=30) for i, t in lezen):
            raak += 1
    gaten = list(dict.fromkeys(z.get("vraag", "") for z in reversed(zoeken) if not z.get("ids")))[:20]

    # Instroom en kwaliteit
    instroom_acties = {"aanmaak": "nieuw", "bevestig": "bevestigd", "aanvulling": "aanvulling",
                       "tegenspraak": "tegenspraak"}
    uitkomsten = Counter()
    per_dag = Counter()
    correcties = Counter()
    archief = Counter()
    verbruik = Counter()
    for regel in log:
        t = _tijd(regel)
        if not t:
            continue
        d = t.date()
        if d >= vandaag - timedelta(days=14) and regel.get("door") in ("claude", "archivaris"):
            verbruik[d.isoformat()] += 1
        if d < grens:
            continue
        actie = regel.get("actie")
        if actie in instroom_acties and not str(regel.get("id", "")).startswith("S-"):
            uitkomsten[instroom_acties[actie]] += 1
            if actie != "bevestig":
                per_dag[d.isoformat()] += 1
        if actie in ("besluit_conflict", "tegenspraak"):
            correcties[f"week {d.isocalendar().week}"] += 1
        if actie in ("archiveer", "herstel"):
            archief[("naar archief" if actie == "archiveer" else "uit archief")] += 1

    return {
        "vandaag": vandaag.isoformat(),
        "totaal": len(actief),
        "per_type_kader": {t: dict(c) for t, c in sorted(per_type_kader.items())},
        "kaders": list(g.inst["kaders"]),
        "banden": banden,
        "groei": weken,
        "conflicten": g.conflicten()["conflicten"],
        "tegenbewijs": [(r["id"], r["titel"]) for r in tegenbewijs],
        "bijna_archief": [(r["id"], r["titel"], z) for r, z in bijna],
        "gebruik_actief_pct": round(100 * recent / len(actief)) if actief else 0,
        "gebruik_nooit_pct": round(100 * nooit / len(actief)) if actief else 0,
        "top": top,
        "zoekopdrachten": len(zoeken),
        "trefkans_pct": round(100 * raak / len(zoeken)) if zoeken else None,
        "kennisgaten": gaten,
        "uitkomsten": dict(uitkomsten),
        "instroom_per_dag": sorted(per_dag.items()),
        "correcties": dict(correcties),
        "archief": dict(archief),
        "verbruik_per_dag": sorted(verbruik.items()),
        "activiteit": log[-15:][::-1],
        "slaapfase": laatste_slaapfase(g.brain),
        "update": laatste_status(),
    }


# ---------------------------------------------------------------- HTML

CSS = """
:root{--bg:#fbfaf7;--fg:#1f1d1a;--sub:#6b665e;--lijn:#e4e0d8;--accent:#3d5a80;--let:#b5542c}
@media(prefers-color-scheme:dark){:root{--bg:#191817;--fg:#ece8e1;--sub:#a39d93;--lijn:#34312d;--accent:#8fb3dd;--let:#e08a63}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}
main{max-width:1080px;margin:0 auto;padding:24px 16px 48px}
h1{font-size:22px;margin:0}h2{font-size:15px;margin:0 0 10px;color:var(--sub);font-weight:600;text-transform:uppercase;letter-spacing:.04em}
header{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:20px}
.sub{color:var(--sub);font-size:13px}
.raster{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}
section{border:1px solid var(--lijn);border-radius:10px;padding:14px 16px}
.groot{font-size:28px;font-weight:650}
table{border-collapse:collapse;width:100%;font-size:13px}td,th{padding:3px 6px;border-bottom:1px solid var(--lijn);text-align:left}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.balk{display:flex;align-items:center;gap:8px;font-size:13px}.balk span:first-child{width:90px;color:var(--sub)}
.balk i{display:block;height:10px;background:var(--accent);border-radius:3px}
.let{color:var(--let)}ul{margin:0;padding-left:18px;font-size:13px}code{font-size:12px}
"""


def _e(x) -> str:
    return html.escape(str(x))


def _balken(paren: list[tuple[str, int]]) -> str:
    hoogste = max([n for _, n in paren] + [1])
    return "".join(
        f'<div class="balk"><span>{_e(k)}</span><i style="width:{round(160 * n / hoogste) if n else 0}px"></i>'
        f"<span>{n}</span></div>" for k, n in paren
    )


def _lijst(items: list[str], leeg: str = "Niets.") -> str:
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>" if items else f'<p class="sub">{leeg}</p>'


def maak_html(m: dict, *, exportlijst: list[Path], config: dict, leren: dict | None = None) -> str:
    kaders = m["kaders"]
    kop = "".join(f'<th class="n">{_e(k)}</th>' for k in kaders)
    rijen = "".join(
        f"<tr><td>{_e(t)}</td>" + "".join(f'<td class="n">{c.get(k, 0)}</td>' for k in kaders)
        + f'<td class="n">{sum(c.values())}</td></tr>'
        for t, c in m["per_type_kader"].items()
    )
    sf = m["slaapfase"]
    slaap = (f"{_e(sf['datum'])}: {len(sf['gearchiveerd'])} gearchiveerd, werk: "
             + ", ".join(f"{_e(k)} {v}" for k, v in sf["werk"].items())) if sf else "Nog niet gedraaid."
    trefkans = f"{m['trefkans_pct']}%" if m["trefkans_pct"] is not None else "–"
    activiteit = [
        f"<code>{_e(r.get('t', '')[:16].replace('T', ' '))}</code> {_e(r.get('actie'))} {_e(r.get('id', ''))}"
        f" <span class='sub'>{_e(r.get('door', ''))}</span>" for r in m["activiteit"]
    ]
    downloads = [f'<a href="export/{_e(p.name)}">{_e(p.name)}</a> <span class="sub">'
                 f'{p.stat().st_size // 1024} kB</span>' for p in exportlijst]
    conf = "".join(f"<tr><td>{_e(k)}</td><td>{_e(v)}</td></tr>" for k, v in config.items())
    bijgewerkt = datetime.now().astimezone().strftime("%d-%m-%Y %H:%M")
    up = m.get("update")
    if not up:
        updateregel = '<p class="sub">Update: nog niet gecontroleerd (<code>vor update --controleer</code>).</p>'
        updatekop = ""
    elif up.get("fout"):
        updateregel = f'<p class="let">Update-controle mislukt: {_e(up["fout"])}</p>'
        updatekop = ""
    elif up.get("achter"):
        titels = "".join(f"<li>{_e(t)}</li>" for t in up.get("nieuw", [])[:5])
        updateregel = (f'<p><b class="let">Update beschikbaar</b> ({up["achter"]} wijziging(en)). '
                       f'Bijwerken: <code>vor update</code></p><ul>{titels}</ul>')
        updatekop = ' · <b class="let">update beschikbaar</b>'
    else:
        updateregel = f'<p>Nieuwste versie <span class="sub">(gecontroleerd {_e(up.get("gecontroleerd", "")[:16].replace("T", " "))})</span></p>'
        updatekop = ""
    versie = _e(up["versie"]) if up else __version__
    leren_html = ""
    if leren:
        sk = leren["skills"]
        regels = [f"<code>{_e(x['naam'])}</code> <span class='sub'>{'proef tot ' + _e(x['proef_tot'][:10]) if x.get('proef_tot') else 'vast'}"
                  f" · {x.get('gebruikt', 0)}× gebruikt</span>" for x in sk["actief"]]
        regels += [f"<code>{_e(x['naam'])}</code> <span class='sub'>concept, wacht op jou</span>" for x in sk["concepten"]]
        vensters = _e(leren["limieten"]) if leren["limieten"] else "nog geen meting"
        leren_html = (f'<section><h2>Leren</h2><p><span class="groot">{len(sk["actief"])}</span> actieve skills · '
                      f'{len(sk["concepten"])} concept(en) · {len(sk["archief"])} in het archief</p>'
                      f'{_lijst(regels, "Nog geen zelf gemaakte skills.")}'
                      f'<p class="sub">Leerbudget: {_e(leren["leerbudget"])}<br>Abonnement: {vensters}<br>'
                      f'Laatste toets: {_e(leren["toets"])}<br>Autonomie: {_e(leren["autonomie"])}</p></section>')

    return f"""<!DOCTYPE html>
<html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vör — beheer</title><style>{CSS}</style></head><body><main>
<header><h1>Vör — beheer</h1><span class="sub">Bijgewerkt {bijgewerkt} · vor {versie}{updatekop}</span></header>
<div class="raster">
<section><h2>Overzicht</h2><div class="groot">{m['totaal']}</div><p class="sub">actieve notities</p>
<div style="overflow-x:auto"><table><tr><th>type</th>{kop}<th class="n">totaal</th></tr>{rijen}</table></div></section>
<section><h2>Zekerheid</h2>{_balken(list(m['banden'].items()))}<h2 style="margin-top:14px">Groei per week</h2>{_balken(m['groei'])}</section>
<section><h2>Aandacht</h2>
<p><b class="{'let' if m['conflicten'] else ''}">{len(m['conflicten'])}</b> conflict(en) · <b>{len(m['tegenbewijs'])}</b> met tegenbewijs · <b>{len(m['bijna_archief'])}</b> bijna archief</p>
{_lijst([f"[{_e(c['nieuw']['id'])}] weerspreekt [{_e(c['oud']['id'])}] {_e(c['oud']['titel'])}" for c in m['conflicten']], 'Geen conflicten.')}
{_lijst([f"[{_e(i)}] {_e(t)} <span class='sub'>{z:.2f}</span>" for i, t, z in m['bijna_archief']], 'Niets bijna in het archief.')}</section>
<section><h2>Gebruik</h2><p><span class="groot">{m['gebruik_actief_pct']}%</span> gebruikt in 30 dagen · {m['gebruik_nooit_pct']}% nooit gebruikt</p>
<h2>Meest gebruikt (7 dagen)</h2>{_lijst([f"[{_e(i)}] {_e(t)} <span class='sub'>{n}×</span>" for i, t, n in m['top']])}</section>
<section><h2>Vinden</h2><p><span class="groot">{trefkans}</span> trefkans · {m['zoekopdrachten']} zoekopdrachten (30 dagen)</p>
<h2>Kennisgaten</h2>{_lijst([_e(v) for v in m['kennisgaten']], 'Geen zoekopdrachten zonder resultaat.')}</section>
<section><h2>Instroom (30 dagen)</h2>{_balken(list(m['uitkomsten'].items()))}
<h2 style="margin-top:14px">Correcties</h2>{_balken(list(m['correcties'].items())) or '<p class="sub">Geen.</p>'}
<h2 style="margin-top:14px">Archief</h2>{_balken(list(m['archief'].items())) or '<p class="sub">Geen bewegingen.</p>'}
<p class="sub">Toetsvragen: nog niet ingesteld.</p></section>
<section><h2>Verbruik (tool-aanroepen per dag)</h2>{_balken([(d[5:], n) for d, n in m['verbruik_per_dag']]) or '<p class="sub">Nog niets.</p>'}</section>
{leren_html}<section><h2>Gezondheid</h2>{updateregel}<p>Slaapfase: {slaap}</p><p class="sub">Back-up: via Proxmox, niet zichtbaar vanuit de LXC.</p>
<h2>Export</h2>{_lijst(downloads, 'Nog geen export.')}</section>
<section><h2>Activiteit</h2>{_lijst(activiteit)}</section>
<section><h2>Configuratie</h2><table>{conf}</table></section>
</div></main></body></html>
"""


def schrijf_beheer(g: Geheugen, doelmap: Path, *, extra_config: dict | None = None, leren: dict | None = None) -> Path:
    m = metingen(g)
    config = {
        "versie": (m["update"] or {}).get("versie", __version__),
        "brain": str(g.brain),
        "kaders": ", ".join(g.inst["kaders"]),
        "startwaarden": ", ".join(f"{k} {v}" for k, v in g.inst["startwaarden"].items()),
        "halveringstijden": ", ".join(f"{k} {v}" for k, v in g.inst["halveringstijden"].items() if v),
        "archief": f"< {g.inst['archief']['drempel']} en {g.inst['archief']['dagen_onbruik']} dagen ongebruikt",
        **(extra_config or {}),
    }
    doelmap.mkdir(parents=True, exist_ok=True)
    pad = doelmap / "index.html"
    tijdelijk = pad.with_name("index.html.tmp")
    tijdelijk.write_text(maak_html(m, exportlijst=exports(doelmap / "export"), config=config, leren=leren), encoding="utf-8")
    tijdelijk.chmod(0o640)
    tijdelijk.replace(pad)
    return pad
