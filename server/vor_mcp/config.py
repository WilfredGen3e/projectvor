"""Configuration: path to the brain repo and the settings from .vor/config.yaml."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT = {
    "start_values": {
        "user_explicit": 0.90,
        "user_casual": 0.50,
        "external": 0.40,
        "derived": 0.30,
    },
    "reinforcement_factor": 0.3,
    "explicit_minimum": 0.95,
    # Half-life in days; None = no decay.
    "half_lives": {
        "knowledge": 365,
        "preference": 540,
        "lesson": 240,
        "insight": 120,
        "decision": None,
        "person": None,
        "project": None,
        "source": None,
        "journal": None,
    },
    "archive": {"threshold": 0.20, "days_unused": 180},
    # Counter-evidence against strong knowledge counts as evidence first (spec §8, Kuhn).
    "strong_threshold": 0.80,
    "counter_evidence_threshold": 2,
    # From this similarity (trigram Jaccard, 0-1) remember first asks for a verdict.
    "similarity_threshold": 0.30,
    # From this similarity the sleep phase puts two notes forward as possible duplicates.
    "duplicate_threshold": 0.60,
    "relation_kinds": [
        "belongs_to", "about", "supports", "contradicts", "follows_from", "complements",
        "replaces", "decided_based_on", "source",
    ],
    # Maximum size of INDEX.md in bytes (keep the start context small, spec §10).
    "index_max_bytes": 6000,
    "scopes": ["family", "homelab", "home_sport_hobby"],
    "topics": [],
}


@dataclass
class Config:
    brain: Path
    settings: dict = field(default_factory=lambda: dict(DEFAULT))

    @property
    def vor_dir(self) -> Path:
        return self.brain / ".vor"


def load(brain: str | Path | None = None) -> Config:
    """Load the configuration. The brain path comes from the argument or VOR_BRAIN."""
    path = Path(brain or os.environ.get("VOR_BRAIN", "/srv/vor-brain"))
    settings = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULT.items()}
    # First the memory settings, then what `vor apply` derives from vor.yaml (scopes, proactive).
    for name in ("config.yaml", "generated.yaml"):
        file = path / ".vor" / name
        if not file.exists():
            continue
        own = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
        for key, value in own.items():
            if isinstance(value, dict) and isinstance(settings.get(key), dict):
                settings[key].update(value)
            else:
                settings[key] = value
    return Config(brain=path, settings=settings)
