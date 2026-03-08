###############################################################
# File: season_snapshots_repo.py
#
# Description: Helpers for season_snapshots collection
###############################################################

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from src.db.mongo import get_db


COLLECTION_NAME = "season_snapshots"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_collection(db=None):
    database = db if db is not None else get_db()
    return database[COLLECTION_NAME]


def replace_snapshots(
    *,
    guild_id: int,
    season_id: str,
    items: Iterable[tuple[int, int]],
    finalized_at: datetime | None = None,
    db=None,
) -> int:
    col = get_collection(db)
    ts = finalized_at or _utcnow()
    col.delete_many({"guild_id": int(guild_id), "season_id": str(season_id)})

    docs = [
        {
            "guild_id": int(guild_id),
            "season_id": str(season_id),
            "user_id": int(user_id),
            "delta_score": int(delta_score),
            "finalized_at": ts,
        }
        for (user_id, delta_score) in items
    ]
    if not docs:
        return 0
    col.insert_many(docs)
    return len(docs)


def top_snapshots(
    *,
    guild_id: int,
    season_id: str,
    limit: int = 10,
    db=None,
) -> list[dict[str, Any]]:
    col = get_collection(db)
    cursor = (
        col.find({"guild_id": int(guild_id), "season_id": str(season_id)})
        .sort("delta_score", -1)
        .limit(max(1, int(limit)))
    )
    return list(cursor)


def latest_snapshot_season_id(*, guild_id: int, db=None) -> str | None:
    col = get_collection(db)
    doc = col.find_one(
        {"guild_id": int(guild_id)},
        sort=[("finalized_at", -1), ("season_id", -1)],
    )
    if doc is None:
        return None
    raw = doc.get("season_id")
    if raw is None:
        return None
    value = str(raw).strip()
    return value or None
