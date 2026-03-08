###############################################################
# File: season_service.py
#
# Description: Finalizes credit seasons into snapshots and
# advances the active season id
###############################################################

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import import_module
from typing import Any

from src.domain.season import build_season_transition, generate_season_id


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
class SeasonEndResult:
    guild_id: int
    closed_season_id: str
    next_season_id: str
    snapshotted_users: int
    finalized_at: datetime


def finalize_current_season(
    *,
    guild_id: int,
    next_season_id: str | None = None,
    now: datetime | None = None,
    db=None,
    config_repo_module=None,
    transactions_repo_module=None,
    season_snapshots_repo_module=None,
) -> SeasonEndResult:
    ts = now or _utcnow()
    config_repo_module = _resolve_repo_module(
        config_repo_module,
        "src.db.repositories.guild_config_repo",
    )
    transactions_repo_module = _resolve_repo_module(
        transactions_repo_module,
        "src.db.repositories.transactions_repo",
    )
    season_snapshots_repo_module = _resolve_repo_module(
        season_snapshots_repo_module,
        "src.db.repositories.season_snapshots_repo",
    )

    current_season_id = config_repo_module.ensure_current_season_id(
        guild_id=guild_id,
        current_season_id=generate_season_id(now=ts),
        updated_at=ts,
        db=db,
    )
    transition = build_season_transition(
        current_season_id=current_season_id,
        next_season_id=next_season_id,
        now=ts,
    )

    rows = transactions_repo_module.aggregate_target_deltas_for_season(
        guild_id=guild_id,
        season_id=transition.current_season_id,
        db=db,
    )
    items = [
        (_coerce_int(row.get("_id")), _coerce_int(row.get("delta_score")))
        for row in rows
        if row.get("_id") is not None
    ]
    snapshotted_users = season_snapshots_repo_module.replace_snapshots(
        guild_id=guild_id,
        season_id=transition.current_season_id,
        items=items,
        finalized_at=ts,
        db=db,
    )
    config_repo_module.set_current_season_id(
        guild_id=guild_id,
        current_season_id=transition.next_season_id,
        updated_at=ts,
        db=db,
    )

    return SeasonEndResult(
        guild_id=int(guild_id),
        closed_season_id=transition.current_season_id,
        next_season_id=transition.next_season_id,
        snapshotted_users=int(snapshotted_users),
        finalized_at=ts,
    )
