"""Log: one JSONL line per action, one file per month (spec §11). It is the source of truth."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


def now() -> datetime:
    return datetime.now().astimezone()


def write(brain: Path, action: str, *, time: datetime | None = None, **fields) -> dict:
    time = time or now()
    line = {"t": time.isoformat(timespec="seconds"), "action": action}
    line.update({k: v for k, v in fields.items() if v is not None})
    log_dir = brain / ".vor" / "log"
    log_dir.mkdir(parents=True, exist_ok=True)
    with open(log_dir / f"{time:%Y-%m}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return line


def read(brain: Path, month: str | None = None) -> list[dict]:
    log_dir = brain / ".vor" / "log"
    files = [log_dir / f"{month}.jsonl"] if month else sorted(log_dir.glob("*.jsonl"))
    out: list[dict] = []
    for b in files:
        if b.exists():
            out += [json.loads(r) for r in b.read_text(encoding="utf-8").splitlines() if r.strip()]
    return out
