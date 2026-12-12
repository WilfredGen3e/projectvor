"""Brake on growth (N-14): a ceiling on function complexity and module size.

The exceptions below are what was already there when the brake came in. They may only go down: lower the number
when a function gets simpler, and remove the line once it is under the normal ceiling. Never raise one.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]

MAX_COMPLEXITY = 15
COMPLEX = {
    "admin.py:measurements": 18,
    "apply.py:create_plan": 18,
    "bridge.py:_command": 20,
    "check.py:checks": 25,
    "cli/learning.py:cmd_skill": 17,
    "memory.py:forget": 21,
    "settings.py:check": 31,
}

MAX_LINES = 600
LARGE = {
    "memory.py": 685,
}


def test_no_function_gets_more_complex():
    r = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--no-cache", "--select", "C901", "--output-format", "json",
         "--config", f"lint.mccabe.max-complexity={MAX_COMPLEXITY}", "vor_mcp"],
        cwd=SERVER, capture_output=True, text=True)
    assert r.returncode in (0, 1), r.stderr
    found = {}
    for problem in json.loads(r.stdout):
        name, value = re.match(r"`(.+)` is too complex \((\d+)", problem["message"]).groups()
        found[f"{Path(problem['filename']).relative_to(SERVER / 'vor_mcp').as_posix()}:{name}"] = int(value)
    too_complex = {k: v for k, v in found.items() if v > COMPLEX.get(k, MAX_COMPLEXITY)}
    assert not too_complex, f"split these functions up: {too_complex}"
    outdated = {k: v for k, v in COMPLEX.items() if found.get(k, 0) < v}
    assert not outdated, f"got simpler, lower the ceiling: {outdated}"


def test_no_module_gets_too_large():
    sizes = {p.relative_to(SERVER / "vor_mcp").as_posix(): len(p.read_text(encoding="utf-8").splitlines())
             for p in (SERVER / "vor_mcp").rglob("*.py")}
    too_large = {k: v for k, v in sizes.items() if v > LARGE.get(k, MAX_LINES)}
    assert not too_large, f"split these modules up: {too_large}"
    outdated = [k for k in LARGE if sizes.get(k, 0) <= MAX_LINES]
    assert not outdated, f"no longer large, remove from LARGE: {outdated}"
