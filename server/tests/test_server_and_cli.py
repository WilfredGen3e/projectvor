import asyncio
from pathlib import Path

from vor_mcp import cli
from vor_mcp.server import TOOLS, mcp

REPO = Path(__file__).resolve().parents[2]


def test_alle_negen_tools_geregistreerd():
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert names == set(TOOLS)
    assert len(names) == len(TOOLS)


def test_persona_build(tmp_path):
    out = tmp_path / "agents"
    code = cli.main(["persona", "build", "--agents", str(REPO / "agent" / "agents"), "--uit", str(out)])
    assert code == 0
    made = sorted(p.name for p in out.glob("*.md"))
    assert made == ["archivist.md", "builder.md", "curator.md", "cardmaker.md", "teacher.md", "researcher.md"]
    text = (out / "researcher.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: onderzoeker")
    assert "Niet met de hand bewerken" in text


def test_cli_conflicten(tmp_path, capsys):
    import shutil
    from pathlib import Path

    from vor_mcp import cli
    from vor_mcp.memory import Memory

    brain = tmp_path / "brain"
    shutil.copytree(Path(__file__).resolve().parents[2] / "brain-template", brain)
    assert cli.main(["--brain", str(brain), "conflicts"]) == 0
    assert "Geen tegenstrijdige" in capsys.readouterr().out
    g = Memory(brain, commit=False)
    g.remember("De auto gaat in mei naar de garage.", scope="family")
    g.remember("De auto gaat in juni naar de garage.", scope="family", verdict="pushback", target="K-000001")
    g.close()
    assert cli.main(["--brain", str(brain), "conflicts"]) == 0
    out = capsys.readouterr().out
    assert "K-000001" in out and "mei" in out and "juni" in out and "1 open" in out
