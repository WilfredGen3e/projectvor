"""Compute certainty. This is the only place where certainty changes; the model never computes it itself.

All numbers are starting values from the memory specification and come from config.yaml.
"""

from __future__ import annotations

from datetime import date


def start_value(origin: str, settings: dict) -> float:
    try:
        return float(settings["start_values"][origin])
    except KeyError as error:
        raise ValueError(f"Unknown origin: {origin}") from error


def confirm(certainty: float, settings: dict) -> float:
    """Independent confirmation: z + (1 - z) * factor, with diminishing returns."""
    factor = float(settings["reinforcement_factor"])
    return round(min(1.0, certainty + (1.0 - certainty) * factor), 4)


def confirm_explicit(certainty: float, settings: dict) -> float:
    """The user confirms it themselves: at least the explicit floor."""
    return max(certainty, float(settings["explicit_minimum"]))


def effective(certainty: float, last_confirmed: date, type_: str, settings: dict,
              today: date | None = None) -> float:
    """Effective certainty after decay: z * 0.5 ^ (days / half-life).

    The stored certainty never changes with time; this is computed at every use.
    """
    half_life = settings["half_lives"].get(type_)
    if not half_life:
        return certainty
    days = max(0, ((today or date.today()) - last_confirmed).days)
    return round(certainty * 0.5 ** (days / half_life), 4)


def must_to_archive(effective_certainty: float, last_used: date, settings: dict,
                      today: date | None = None) -> bool:
    archive = settings["archive"]
    days = ((today or date.today()) - last_used).days
    return effective_certainty < float(archive["threshold"]) and days > int(archive["days_unused"])
