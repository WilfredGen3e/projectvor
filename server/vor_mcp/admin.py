"""Beheerpagina: één statische HTML-pagina uit de index en het logboek (PRD §4, F-20 t/m F-27).

Alleen-lezen. Geen JavaScript, geen externe bestanden: werkt achter nginx met basic auth.
"""

from __future__ import annotations

import html
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from . import __version__, log
from .export import exports
from .memory import Memory
from .maintenance import last_sleep_phase
from .update import last_status

ACTIVE = ("active", "conflict", "counter_evidence")
BANDS = [("< 0,3", 0.0, 0.3), ("0,3–0,6", 0.3, 0.6), ("0,6–0,8", 0.6, 0.8), ("> 0,8", 0.8, 1.01)]


def _time(line: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(line["t"])
    except (KeyError, ValueError):
        return None


def _day(value) -> date | None:
    return date.fromisoformat(value[:10]) if isinstance(value, str) and value else None


def measurements(g: Memory, *, today: date | None = None) -> dict:
    today = today or g.today()
    rows = g.index.all_notes()
    active = [r for r in rows if r["status"] in ACTIVE and r["type"] != "journal"]
    entries = log.read(g.brain)

    # Overzicht
    per_type_scope: dict[str, Counter] = defaultdict(Counter)
    for r in active:
        per_type_scope[r["type"]][r["scope"] or "-"] += 1
    with_z = [(r, g.effective(r)) for r in active if r["certainty"] is not None]
    bands = {name: sum(1 for _, z in with_z if layer <= z < high) for name, layer, high in BANDS}
    weeks = []
    for w in range(7, -1, -1):
        start = today - timedelta(days=today.weekday() + 7 * w)
        end = start + timedelta(days=7)
        weeks.append((f"{start:%d-%m}", sum(1 for r in rows if (d := _day(r["created"])) and start <= d < end)))

    # Aandacht
    counter_evidence = [r for r in rows if r["status"] == "counter_evidence"]
    almost = sorted(((r, z) for r, z in with_z if r["status"] == "active" and z < 0.3), key=lambda x: x[1])[:15]

    # Gebruik
    bound = today - timedelta(days=30)
    recent = sum(1 for r in active if (d := _day(r["last_used"])) and d >= bound)
    never = sum(1 for r in active if not r["last_used"] and (d := _day(r["created"])) and d < bound)
    week = today - timedelta(days=7)
    used = Counter()
    for line in entries:
        t = _time(line)
        if not t or t.date() < week:
            continue
        if line.get("action") == "read" and line.get("id"):
            used[line["id"]] += 1
        elif line.get("action") == "search":
            for id_ in line.get("ids") or []:
                used[id_] += 1
    titles = {r["id"]: r["title"] for r in rows}
    top = [(i, titles.get(i, i), n) for i, n in used.most_common(10)]

    # Vinden: trefkans = zoekopdracht met treffers waarvan er binnen 30 minuten één gelezen is.
    searching = [r for r in entries if r.get("action") == "search" and (t := _time(r)) and t.date() >= bound]
    reading = [(r["id"], _time(r)) for r in entries if r.get("action") == "read" and _time(r)]
    touch = 0
    for z in searching:
        t0 = _time(z)
        ids = set(z.get("ids") or [])
        if ids and any(i in ids and t0 <= t <= t0 + timedelta(minutes=30) for i, t in reading):
            touch += 1
    gaps = list(dict.fromkeys(z.get("query", "") for z in reversed(searching) if not z.get("ids")))[:20]

    # Instroom en kwaliteit
    inflow_actions = {"creation": "new", "confirm": "confirmed", "addition": "addition",
                       "pushback": "pushback"}
    outcomes = Counter()
    per_day = Counter()
    corrections = Counter()
    archive = Counter()
    consumption = Counter()
    for line in entries:
        t = _time(line)
        if not t:
            continue
        d = t.date()
        if d >= today - timedelta(days=14) and line.get("by") in ("claude", "archivist"):
            consumption[d.isoformat()] += 1
        if d < bound:
            continue
        action = line.get("action")
        if action in inflow_actions and not str(line.get("id", "")).startswith("S-"):
            outcomes[inflow_actions[action]] += 1
            if action != "confirm":
                per_day[d.isoformat()] += 1
        if action in ("decision_conflict", "pushback"):
            corrections[f"week {d.isocalendar().week}"] += 1
        if action in ("archive", "restore"):
            archive[("naar archief" if action == "archive" else "uit archief")] += 1

    return {
        "today": today.isoformat(),
        "total": len(active),
        "per_type_scope": {t: dict(c) for t, c in sorted(per_type_scope.items())},
        "scopes": list(g.inst["scopes"]),
        "bands": bands,
        "growth": weeks,
        "conflicts": g.conflicts()["conflicts"],
        "counter_evidence": [(r["id"], r["title"]) for r in counter_evidence],
        "almost_archive": [(r["id"], r["title"], z) for r, z in almost],
        "usage_active_pct": round(100 * recent / len(active)) if active else 0,
        "usage_never_pct": round(100 * never / len(active)) if active else 0,
        "top": top,
        "searches": len(searching),
        "hit_rate_pct": round(100 * touch / len(searching)) if searching else None,
        "knowledge_gaps": gaps,
        "outcomes": dict(outcomes),
        "inflow_per_day": sorted(per_day.items()),
        "corrections": dict(corrections),
        "archive": dict(archive),
        "consumption_per_day": sorted(consumption.items()),
        "activity": entries[-15:][::-1],
        "sleep_phase": last_sleep_phase(g.brain),
        "update": last_status(),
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


def _bars(pairs: list[tuple[str, int]]) -> str:
    highest = max([n for _, n in pairs] + [1])
    return "".join(
        f'<div class="balk"><span>{_e(k)}</span><i style="width:{round(160 * n / highest) if n else 0}px"></i>'
        f"<span>{n}</span></div>" for k, n in pairs
    )


def _items(items: list[str], empty: str = "Niets.") -> str:
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>" if items else f'<p class="sub">{empty}</p>'


def create_html(m: dict, *, export_list: list[Path], config: dict, learning: dict | None = None) -> str:
    scopes = m["scopes"]
    header = "".join(f'<th class="n">{_e(k)}</th>' for k in scopes)
    rows = "".join(
        f"<tr><td>{_e(t)}</td>" + "".join(f'<td class="n">{c.get(k, 0)}</td>' for k in scopes)
        + f'<td class="n">{sum(c.values())}</td></tr>'
        for t, c in m["per_type_scope"].items()
    )
    sf = m["sleep_phase"]
    sleep = (f"{_e(sf['date'])}: {len(sf['archived'])} gearchiveerd, werk: "
             + ", ".join(f"{_e(k)} {v}" for k, v in sf["work"].items())) if sf else "Nog niet gedraaid."
    hit_rate = f"{m['hit_rate_pct']}%" if m["hit_rate_pct"] is not None else "–"
    activity = [
        f"<code>{_e(r.get('t', '')[:16].replace('T', ' '))}</code> {_e(r.get('action'))} {_e(r.get('id', ''))}"
        f" <span class='sub'>{_e(r.get('by', ''))}</span>" for r in m["activity"]
    ]
    downloads = [f'<a href="export/{_e(p.name)}">{_e(p.name)}</a> <span class="sub">'
                 f'{p.stat().st_size // 1024} kB</span>' for p in export_list]
    conf = "".join(f"<tr><td>{_e(k)}</td><td>{_e(v)}</td></tr>" for k, v in config.items())
    updated = datetime.now().astimezone().strftime("%d-%m-%Y %H:%M")
    up = m.get("update")
    if not up:
        update_line = '<p class="sub">Update: nog niet gecontroleerd (<code>vor update --check</code>).</p>'
        update_header = ""
    elif up.get("error"):
        update_line = f'<p class="let">Update-controle mislukt: {_e(up["error"])}</p>'
        update_header = ""
    elif up.get("behind"):
        titles = "".join(f"<li>{_e(t)}</li>" for t in up.get("new", [])[:5])
        update_line = (f'<p><b class="let">Update beschikbaar</b> ({up["behind"]} wijziging(en)). '
                       f'Bijwerken: <code>vor update</code></p><ul>{titles}</ul>')
        update_header = ' · <b class="let">update beschikbaar</b>'
    else:
        update_line = f'<p>Nieuwste versie <span class="sub">(gecontroleerd {_e(up.get("checked", "")[:16].replace("T", " "))})</span></p>'
        update_header = ""
    version = _e(up["version"]) if up else __version__
    learning_html = ""
    if learning:
        sk = learning["skills"]
        lines = [f"<code>{_e(x['name'])}</code> <span class='sub'>{'proef tot ' + _e(x['trial_until'][:10]) if x.get('trial_until') else 'fixed'}"
                  f" · {x.get('used', 0)}× gebruikt</span>" for x in sk["active"]]
        lines += [f"<code>{_e(x['name'])}</code> <span class='sub'>concept, wacht op jou</span>" for x in sk["drafts"]]
        windows = _e(learning["limits"]) if learning["limits"] else "nog geen meting"
        learning_html = (f'<section><h2>Leren</h2><p><span class="groot">{len(sk["active"])}</span> actieve skills · '
                      f'{len(sk["drafts"])} concept(en) · {len(sk["archive"])} in het archief</p>'
                      f'{_items(lines, "Nog geen zelf gemaakte skills.")}'
                      f'<p class="sub">Leerbudget: {_e(learning["learn_budget"])}<br>Abonnement: {windows}<br>'
                      f'Laatste toets: {_e(learning["evals"])}<br>Autonomie: {_e(learning["autonomy"])}</p></section>')

    return f"""<!DOCTYPE html>
<html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vör — beheer</title><style>{CSS}</style></head><body><main>
<header><h1>Vör — beheer</h1><span class="sub">Bijgewerkt {updated} · vor {version}{update_header}</span></header>
<div class="raster">
<section><h2>Overzicht</h2><div class="groot">{m['total']}</div><p class="sub">actieve notities</p>
<div style="overflow-x:auto"><table><tr><th>type</th>{header}<th class="n">totaal</th></tr>{rows}</table></div></section>
<section><h2>Zekerheid</h2>{_bars(list(m['bands'].items()))}<h2 style="margin-top:14px">Groei per week</h2>{_bars(m['growth'])}</section>
<section><h2>Aandacht</h2>
<p><b class="{'let' if m['conflicts'] else ''}">{len(m['conflicts'])}</b> conflict(en) · <b>{len(m['counter_evidence'])}</b> met tegenbewijs · <b>{len(m['almost_archive'])}</b> bijna archief</p>
{_items([f"[{_e(c['new']['id'])}] weerspreekt [{_e(c['old']['id'])}] {_e(c['old']['title'])}" for c in m['conflicts']], 'Geen conflicten.')}
{_items([f"[{_e(i)}] {_e(t)} <span class='sub'>{z:.2f}</span>" for i, t, z in m['almost_archive']], 'Niets bijna in het archief.')}</section>
<section><h2>Gebruik</h2><p><span class="groot">{m['usage_active_pct']}%</span> gebruikt in 30 dagen · {m['usage_never_pct']}% nooit gebruikt</p>
<h2>Meest gebruikt (7 dagen)</h2>{_items([f"[{_e(i)}] {_e(t)} <span class='sub'>{n}×</span>" for i, t, n in m['top']])}</section>
<section><h2>Vinden</h2><p><span class="groot">{hit_rate}</span> trefkans · {m['searches']} zoekopdrachten (30 dagen)</p>
<h2>Kennisgaten</h2>{_items([_e(v) for v in m['knowledge_gaps']], 'Geen zoekopdrachten zonder resultaat.')}</section>
<section><h2>Instroom (30 dagen)</h2>{_bars(list(m['outcomes'].items()))}
<h2 style="margin-top:14px">Correcties</h2>{_bars(list(m['corrections'].items())) or '<p class="sub">Geen.</p>'}
<h2 style="margin-top:14px">Archief</h2>{_bars(list(m['archive'].items())) or '<p class="sub">Geen bewegingen.</p>'}
<p class="sub">Toetsvragen: nog niet ingesteld.</p></section>
<section><h2>Verbruik (tool-aanroepen per dag)</h2>{_bars([(d[5:], n) for d, n in m['consumption_per_day']]) or '<p class="sub">Nog niets.</p>'}</section>
{learning_html}<section><h2>Gezondheid</h2>{update_line}<p>Slaapfase: {sleep}</p><p class="sub">Back-up: via Proxmox, niet zichtbaar vanuit de LXC.</p>
<h2>Export</h2>{_items(downloads, 'Nog geen export.')}</section>
<section><h2>Activiteit</h2>{_items(activity)}</section>
<section><h2>Configuratie</h2><table>{conf}</table></section>
</div></main></body></html>
"""


def write_admin(g: Memory, target_dir: Path, *, extra_config: dict | None = None, learning: dict | None = None) -> Path:
    m = measurements(g)
    config = {
        "version": (m["update"] or {}).get("version", __version__),
        "brain": str(g.brain),
        "scopes": ", ".join(g.inst["scopes"]),
        "start_values": ", ".join(f"{k} {v}" for k, v in g.inst["start_values"].items()),
        "half_lives": ", ".join(f"{k} {v}" for k, v in g.inst["half_lives"].items() if v),
        "archive": f"< {g.inst['archive']['threshold']} en {g.inst['archive']['days_unused']} dagen ongebruikt",
        **(extra_config or {}),
    }
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / "index.html"
    temporary = path.with_name("index.html.tmp")
    temporary.write_text(create_html(m, export_list=exports(target_dir / "export"), config=config, learning=learning), encoding="utf-8")
    temporary.chmod(0o640)
    temporary.replace(path)
    return path
