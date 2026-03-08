###############################################################
# File: season.py
#
# Description: Season id helpers and transition rules
###############################################################

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_season_id(season_id: str) -> str:
    value = str(season_id).strip()
    if not value:
        raise ValueError("Season id cannot be empty.")
    return value


def generate_season_id(*, now: datetime | None = None) -> str:
    ts = (now or _utcnow()).astimezone(timezone.utc)
    return f"season-{ts.strftime('%Y%m%dT%H%M%SZ')}"


@dataclass(frozen=True, slots=True)
class SeasonTransition:
    current_season_id: str
    next_season_id: str


def build_season_transition(
    *,
    current_season_id: str,
    next_season_id: str | None = None,
    now: datetime | None = None,
) -> SeasonTransition:
    current = normalize_season_id(current_season_id)
    if next_season_id is None:
        candidate = generate_season_id(now=now)
        if candidate == current:
            candidate = f"{candidate}-next"
        return SeasonTransition(
            current_season_id=current,
            next_season_id=candidate,
        )

    resolved_next = normalize_season_id(next_season_id)
    if resolved_next == current:
        raise ValueError("Next season id must differ from the current season id.")
    return SeasonTransition(
        current_season_id=current,
        next_season_id=resolved_next,
    )
