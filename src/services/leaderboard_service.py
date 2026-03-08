###############################################################
# File: leaderboard_service.py
#
# Description: Leaderboard queries for all-time scores and
# active-window transaction deltas
###############################################################

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from importlib import import_module
from typing import Any


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _coerce_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)


def _resolve_repo_module(repo_module, module_path: str):
    if repo_module is not None:
        return repo_module
    return import_module(module_path)


@dataclass(frozen=True, slots=True)
class LeaderboardEntry:
    user_id: int
    score: int


def get_all_time_leaderboard(
    *,
    guild_id: int,
    limit: int = 10,
    scores_repo_module=None,
) -> list[LeaderboardEntry]:
    scores_repo_module = _resolve_repo_module(
        scores_repo_module,
        "src.db.repositories.scores_repo",
    )
    rows = scores_repo_module.top_scores(
        guild_id=guild_id,
        limit=max(1, int(limit)),
    )
    entries: list[LeaderboardEntry] = []
    for row in rows:
        user_id = row.get("user_id")
        if user_id is None:
            continue
        entries.append(
            LeaderboardEntry(
                user_id=_coerce_int(user_id),
                score=_coerce_int(row.get("score")),
            )
        )
    return entries


def get_active_leaderboard(
    *,
    guild_id: int,
    days: int = 30,
    limit: int = 10,
    now: datetime | None = None,
    transactions_repo_module=None,
) -> list[LeaderboardEntry]:
    resolved_days = _coerce_int(days, 30)
    if resolved_days < 1:
        raise ValueError("Days must be at least 1.")

    transactions_repo_module = _resolve_repo_module(
        transactions_repo_module,
        "src.db.repositories.transactions_repo",
    )
    since = (now or _utcnow()) - timedelta(days=resolved_days)
    rows = transactions_repo_module.aggregate_target_deltas_since(
        guild_id=guild_id,
        since=since,
        limit=max(1, int(limit)),
    )
    entries: list[LeaderboardEntry] = []
    for row in rows:
        user_id = row.get("_id")
        if user_id is None:
            continue
        entries.append(
            LeaderboardEntry(
                user_id=_coerce_int(user_id),
                score=_coerce_int(row.get("delta_score")),
            )
        )
    return entries
