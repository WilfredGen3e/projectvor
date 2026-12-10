import asyncio
from pathlib import Path

from vor_mcp import cli
from vor_mcp.server import TOOLS, mcp

REPO = Path(__file__).resolve().parents[2]


def test_alle_negen_tools_geregistreerd():
    namen = {t.name for t in asyncio.run(mcp.list_tools())}
    assert namen == set(TOOLS)
    assert len(namen) == len(TOOLS)


def test_persona_build(tmp_path):
    uit = tmp_path / "agents"
    code = cli.main(["persona", "build", "--agents", str(REPO / "agent" / "agents"), "--uit", str(uit)])
    assert code == 0
    gemaakt = sorted(p.name for p in uit.glob("*.md"))
    assert gemaakt == ["archivaris.md", "bouwer.md", "curator.md", "kaartmaker.md", "leraar.md", "onderzoeker.md"]
    tekst = (uit / "onderzoeker.md").read_text(encoding="utf-8")
    assert tekst.startswith("---\nname: onderzoeker")
    assert "Niet met de hand bewerken" in tekst


def test_cli_conflicten(tmp_path, capsys):
    import shutil
    from pathlib import Path

    from vor_mcp import cli
    from vor_mcp.geheugen import Geheugen

    brain = tmp_path / "brain"
    shutil.copytree(Path(__file__).resolve().parents[2] / "brain-template", brain)
    assert cli.main(["--brain", str(brain), "conflicten"]) == 0
    assert "Geen tegenstrijdige" in capsys.readouterr().out
    g = Geheugen(brain, commit=False)
    g.onthoud("De auto gaat in mei naar de garage.", kader="gezin")
    g.onthoud("De auto gaat in juni naar de garage.", kader="gezin", oordeel="tegenspraak", doel="K-000001")
    g.sluit()
    assert cli.main(["--brain", str(brain), "conflicten"]) == 0
    uit = capsys.readouterr().out
    assert "K-000001" in uit and "mei" in uit and "juni" in uit and "1 open" in uit
