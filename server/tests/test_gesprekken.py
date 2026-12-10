import json

from vor_mcp import gesprekken


def _sessie(map_, naam, regels):
    (map_ / f"{naam}.jsonl").write_text("\n".join(json.dumps(r) for r in regels), encoding="utf-8")


def test_zoek_vindt_gewone_tekst_en_slaat_tooluitvoer_over(tmp_path):
    _sessie(tmp_path, "s1", [
        {"type": "user", "timestamp": "2026-12-01T10:00:00Z", "message": {"content": "Hoe zat het met de NFS-share?"}},
        {"type": "assistant", "timestamp": "2026-12-01T10:00:05Z",
         "message": {"content": [{"type": "thinking", "thinking": "geheim nfs"},
                                 {"type": "text", "text": "De NFS-share staat op de NAS."}]}},
        {"type": "user", "timestamp": "2026-12-01T10:00:06Z",
         "message": {"content": [{"type": "tool_result", "content": "nfs nfs nfs"}]}},
        {"type": "attachment", "attachment": {"content": "nfs"}},
        "kapot",
    ])
    (tmp_path / "s1.jsonl").write_text((tmp_path / "s1.jsonl").read_text().replace('"kapot"', "{kapot"))
    uit = gesprekken.zoek("NFS share", map_=tmp_path)
    assert uit["status"] == "ok"
    assert {r["rol"] for r in uit["resultaten"]} == {"user", "assistant"}
    assert all("geheim" not in r["fragment"] for r in uit["resultaten"])
    assert uit["resultaten"][0]["sessie"] == "s1"


def test_zoek_zonder_sessies_of_lege_vraag(tmp_path):
    assert gesprekken.zoek("iets", map_=tmp_path / "bestaat-niet")["resultaten"] == []
    assert gesprekken.zoek("  ", map_=tmp_path)["status"] == "fout"


def test_zoek_respecteert_max_en_negeert_systeemtekst(tmp_path):
    _sessie(tmp_path, "s", [
        {"type": "user", "timestamp": f"2026-12-0{i}T00:00:00Z", "message": {"content": f"koffie {i}"}}
        for i in range(1, 6)
    ] + [{"type": "user", "timestamp": "2026-12-09T00:00:00Z",
          "message": {"content": "<system-reminder>koffie</system-reminder>"}}])
    uit = gesprekken.zoek("koffie", map_=tmp_path, max_=2)
    assert len(uit["resultaten"]) == 2
    assert all("system-reminder" not in r["fragment"] for r in uit["resultaten"])


def test_toetsvragen_komen_niet_in_de_zoekresultaten(tmp_path):
    import json
    from vor_mcp import gesprekken

    regels = [
        {"type": "user", "timestamp": "2026-12-10T10:00:00Z", "message": {"content": "[toets · toets · privé]\nwat is de hondennaam"}},
        {"type": "user", "timestamp": "2026-12-10T11:00:00Z", "message": {"content": "[telegram · Stef · privé]\nde hondennaam is veranderd"}},
    ]
    (tmp_path / "s1.jsonl").write_text("\n".join(json.dumps(r) for r in regels))
    r = gesprekken.zoek("hondennaam", map_=tmp_path)
    assert len(r["resultaten"]) == 1 and "veranderd" in r["resultaten"][0]["fragment"]
