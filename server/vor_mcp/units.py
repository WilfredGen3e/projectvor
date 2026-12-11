"""`vor units`: install or update Vör's systemd units (also runs at the end of `vor update`).

Sources: `deploy/systemd/*.service` from the repo and the timers made by `vor apply` in
`<runtime>/systemd/`. Only files that differ from `/etc/systemd/system` are copied. Then a
`daemon-reload` and `try-restart` of the units that were already running (a unit that is off stays off).

Root comes via `sudo -n` (no password prompt). If that is not possible, this does nothing and shows the commands
for the owner. Only files from the repo and the runtime dir named `vor-*.service|timer` are included.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import legacy

SYSTEMD_MAP = Path("/etc/systemd/system")


@dataclass
class Result:
    changed: list[str] = field(default_factory=list)
    restart: list[str] = field(default_factory=list)
    enabled: list[str] = field(default_factory=list)
    retired: list[str] = field(default_factory=list)   # units with a Dutch name from before ADR 0013, removed
    manual: list[str] = field(default_factory=list)  # commands if sudo is not possible
    error: str | None = None


def sources(repo: Path, runtime: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for dir_, pattern in ((repo / "deploy" / "systemd", "vor-*.service"), (repo / "deploy" / "systemd", "vor-*.timer"),
                          (runtime / "systemd", "vor-*.timer")):
        for p in sorted(dir_.glob(pattern)):
            out[p.name] = p
    return out


def deviating(repo: Path, runtime: Path, target: Path = SYSTEMD_MAP) -> dict[str, Path]:
    return {n: p for n, p in sources(repo, runtime).items()
            if not (target / n).exists() or (target / n).read_bytes() != p.read_bytes()}


def _sudo_can(run) -> bool:
    if shutil.which("sudo") is None:
        return False
    return run(["sudo", "-n", "true"], capture_output=True, text=True).returncode == 0


def sync(repo: Path, runtime: Path, *, target: Path = SYSTEMD_MAP, run=subprocess.run,
                  restart_bridge: bool = False) -> Result:
    res = Result()
    if not (Path("/run/systemd/system").exists() or target != SYSTEMD_MAP):
        return res  # no systemd on this system
    deviates = deviating(repo, runtime, target)
    if not deviates:
        _restart_bridge(res, run, restart_bridge)
        return res
    res.changed = sorted(deviates)
    new_for = {n for n in deviates if (target / n).exists()}   # already existed (so it is only updated)
    if not _sudo_can(run):
        duplicate = " ".join(str(p) for p in deviates.values())
        res.manual = [f"sudo cp {duplicate} {target}/ && sudo systemctl daemon-reload"]
        return res
    was_active = _retire_legacy(res, run, target)
    for name, source in deviates.items():
        r = run(["sudo", "-n", "install", "-m", "644", "-o", "root", "-g", "root", str(source), str(target / name)],
                capture_output=True, text=True)
        if r.returncode != 0:
            res.error = f"installing {name} failed: {(r.stderr or r.stdout).strip()}"
            return res
    r = run(["sudo", "-n", "systemctl", "daemon-reload"], capture_output=True, text=True)
    if r.returncode != 0:
        res.error = f"daemon-reload failed: {(r.stderr or r.stdout).strip()}"
        return res
    for name in sorted(deviates):
        # A new timer is enabled (a new service is not: the timer or the owner starts it).
        if name.endswith(".timer") and name not in new_for:
            if run(["sudo", "-n", "systemctl", "enable", "--now", name], capture_output=True, text=True).returncode == 0:
                res.enabled.append(name)
            continue
        active = run(["systemctl", "is-active", name], capture_output=True, text=True).stdout.strip() == "active"
        if active and run(["sudo", "-n", "systemctl", "try-restart", name], capture_output=True, text=True).returncode == 0:
            res.restart.append(name)
    for old in res.retired:   # what ran under a Dutch name keeps running under the new one
        new = legacy.UNITS[old]
        if old in was_active and new.endswith(".service") and (new in deviates or (target / new).exists()):
            if run(["sudo", "-n", "systemctl", "enable", "--now", new], capture_output=True, text=True).returncode == 0:
                res.enabled.append(new)
    _restart_bridge(res, run, restart_bridge)
    return res


def _retire_legacy(res: Result, run, target: Path) -> set[str]:
    """Stop, disable and remove units that still have a Dutch name. Returns which of them were running."""
    was_active: set[str] = set()
    for old in legacy.UNITS:
        if not (target / old).exists():
            continue
        if run(["systemctl", "is-active", old], capture_output=True, text=True).stdout.strip() == "active":
            was_active.add(old)
        run(["sudo", "-n", "systemctl", "disable", "--now", old], capture_output=True, text=True)
        run(["sudo", "-n", "rm", "-f", str(target / old)], capture_output=True, text=True)
        res.retired.append(old)
    if res.retired:
        run(["sudo", "-n", "systemctl", "daemon-reload"], capture_output=True, text=True)
    return was_active


def _restart_bridge(res: Result, run, wish: bool) -> None:
    """After an update the bridge still runs the old code; a restart picks up the new one (only if it is running)."""
    if not wish or "vor-bridge.service" in res.restart:
        return
    active = run(["systemctl", "is-active", "vor-bridge.service"], capture_output=True, text=True).stdout.strip() == "active"
    if active and run(["sudo", "-n", "systemctl", "try-restart", "vor-bridge.service"], capture_output=True, text=True).returncode == 0:
        res.restart.append("vor-bridge.service")
