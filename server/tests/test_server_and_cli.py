import asyncio
import subprocess
import sys
from pathlib import Path

from vor_mcp import cli
from vor_mcp.server import TOOLS, mcp

REPO = Path(__file__).resolve().parents[2]


def test_alle_nine_tools_registered():
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert names == set(TOOLS)
    assert len(names) == len(TOOLS)


def test_persona_build(tmp_path):
    out = tmp_path / "agents"
    code = cli.main(["persona", "build", "--agents", str(REPO / "agent" / "agents"), "--out", str(out)])
    assert code == 0
    made = sorted(p.name for p in out.glob("*.md"))
    assert made == ["archivist.md", "builder.md", "cardmaker.md", "curator.md", "researcher.md", "scout.md", "teacher.md"]
    text = (out / "researcher.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: researcher")
    assert "Do not edit by hand" in text


def test_cli_conflicts(tmp_path, capsys):
    import shutil
    from pathlib import Path

    from vor_mcp import cli
    from vor_mcp.memory import Memory

    brain = tmp_path / "brain"
    shutil.copytree(Path(__file__).resolve().parents[2] / "brain-template", brain)
    assert cli.main(["--brain", str(brain), "conflicts"]) == 0
    assert "No contradicting" in capsys.readouterr().out
    g = Memory(brain, commit=False)
    g.remember("The car goes to the garage in May.", scope="family")
    g.remember("The car goes to the garage in June.", scope="family", verdict="pushback", target="K-000001")
    g.close()
    assert cli.main(["--brain", str(brain), "conflicts"]) == 0
    out = capsys.readouterr().out
    assert "K-000001" in out and "May" in out and "June" in out and "1 open" in out


def test_cli_runs_as_a_module():
    """`vor update` calls `python -m vor_mcp.cli` in a new process."""
    r = subprocess.run([sys.executable, "-m", "vor_mcp.cli", "--version"], capture_output=True, text=True,
                       cwd=Path(__file__).resolve().parents[1])
    assert r.returncode == 0 and r.stdout.startswith("vor "), r.stderr
