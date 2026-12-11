import json

from vor_mcp import conversations


def _session(dir_, name, lines):
    (dir_ / f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in lines), encoding="utf-8")


def test_search_finds_gewone_text_en_saves_tool_output_about(tmp_path):
    _session(tmp_path, "s1", [
        {"type": "user", "timestamp": "2026-12-01T10:00:00Z", "message": {"content": "Hoe zat het met de NFS-share?"}},
        {"type": "assistant", "timestamp": "2026-12-01T10:00:05Z",
         "message": {"content": [{"type": "thinking", "thinking": "geheim nfs"},
                                 {"type": "text", "text": "De NFS-share staat op de NAS."}]}},
        {"type": "user", "timestamp": "2026-12-01T10:00:06Z",
         "message": {"content": [{"type": "tool_result", "content": "nfs nfs nfs"}]}},
        {"type": "attachment", "attachment": {"content": "nfs"}},
        "broken",
    ])
    (tmp_path / "s1.jsonl").write_text((tmp_path / "s1.jsonl").read_text().replace('"kapot"', "{kapot"))
    out = conversations.search("NFS share", dir_=tmp_path)
    assert out["status"] == "ok"
    assert {r["role"] for r in out["results"]} == {"user", "assistant"}
    assert all("secret" not in r["fragment"] for r in out["results"])
    assert out["results"][0]["session"] == "s1"


def test_search_without_sessions_of_lege_query(tmp_path):
    assert conversations.search("iets", dir_=tmp_path / "exists-not")["results"] == []
    assert conversations.search("  ", dir_=tmp_path)["status"] == "error"


def test_search_respecteert_max_en_negeert_system_text(tmp_path):
    _session(tmp_path, "s", [
        {"type": "user", "timestamp": f"2026-12-0{i}T00:00:00Z", "message": {"content": f"koffie {i}"}}
        for i in range(1, 6)
    ] + [{"type": "user", "timestamp": "2026-12-09T00:00:00Z",
          "message": {"content": "<system-reminder>koffie</system-reminder>"}}])
    out = conversations.search("coffee", dir_=tmp_path, max_=2)
    assert len(out["results"]) == 2
    assert all("system-reminder" not in r["fragment"] for r in out["results"])


def test_eval_questions_komen_not_in_de_search_results(tmp_path):
    import json
    from vor_mcp import conversations

    lines = [
        {"type": "user", "timestamp": "2026-12-10T10:00:00Z", "message": {"content": "[toets · toets · privé]\nwat is de hondennaam"}},
        {"type": "user", "timestamp": "2026-12-10T11:00:00Z", "message": {"content": "[telegram · Anna · privé]\nde hondennaam is veranderd"}},
    ]
    (tmp_path / "s1.jsonl").write_text("\n".join(json.dumps(r) for r in lines))
    r = conversations.search("dog_name", dir_=tmp_path)
    assert len(r["results"]) == 1 and "modified" in r["results"][0]["fragment"]
