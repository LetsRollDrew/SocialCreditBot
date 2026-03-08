###############################################################
# File: transactions_repo.py
#
# Description: helpers for the credit_transactions collection
##############################################################

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from src.db.mongo import get_db


COLLECTION_NAME = "credit_transactions"
Direction = Literal["give", "take"]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_collection(db=None):
    database = db if db is not None else get_db()
    return database[COLLECTION_NAME]


def insert_transaction(
    *,
    guild_id: int,
    from_user_id: int,
    to_user_id: int,
    direction: Direction,
    amount: int,
    day_key: str,
    reason: str | None = None,
    season_id: str | None = None,
    created_at: datetime | None = None,
    metadata: dict[str, Any] | None = None,
    db=None,
):
    col = get_collection(db)
    ts = created_at or _utcnow()
    doc: dict[str, Any] = {
        "guild_id": int(guild_id),
        "from_user_id": int(from_user_id),
        "to_user_id": int(to_user_id),
        "direction": str(direction),
        "amount": int(amount),
        "day_key": str(day_key),
        "created_at": ts,
    }
    if reason:
        doc["reason"] = str(reason)
    if season_id:
        doc["season_id"] = str(season_id)
    if metadata:
        doc["metadata"] = dict(metadata)

    result = col.insert_one(doc)
    return result.inserted_id


def get_transaction(*, transaction_id: Any, db=None) -> dict | None:
    col = get_collection(db)
    return col.find_one({"_id": transaction_id})


def list_recent_transactions(
    *,
    guild_id: int,
    limit: int = 25,
    db=None,
) -> list[dict[str, Any]]:
    col = get_collection(db)
    cursor = (
        col.find({"guild_id": int(guild_id)})
        .sort("created_at", -1)
        .limit(max(1, int(limit)))
    )
    return list(cursor)


def list_transactions_for_target(
    *,
    guild_id: int,
    to_user_id: int,
    limit: int = 50,
    db=None,
) -> list[dict[str, Any]]:
    col = get_collection(db)
    cursor = (
        col.find({"guild_id": int(guild_id), "to_user_id": int(to_user_id)})
        .sort("created_at", -1)
        .limit(max(1, int(limit)))
    )
    return list(cursor)


def _aggregate_target_deltas(
    *,
    match_filter: dict[str, Any],
    limit: int | None,
    db=None,
) -> list[dict[str, Any]]:
    col = get_collection(db)
    pipeline = [
        {"$match": dict(match_filter)},
        {
            "$project": {
                "to_user_id": 1,
                "delta": {
                    "$cond": [
                        {"$eq": ["$direction", "give"]},
                        "$amount",
                        {"$multiply": ["$amount", -1]},
                    ]
                },
            }
        },
        {
            "$group": {
                "_id": "$to_user_id",
                "delta_score": {"$sum": "$delta"},
            }
        },
        {"$sort": {"delta_score": -1, "_id": 1}},
    ]
    if limit is not None:
        pipeline.append({"$limit": max(1, int(limit))})
    return list(col.aggregate(pipeline))


def aggregate_target_deltas_since(
    *,
    guild_id: int,
    since: datetime,
    limit: int = 10,
    db=None,
) -> list[dict[str, Any]]:
    return _aggregate_target_deltas(
        match_filter={
            "guild_id": int(guild_id),
            "created_at": {"$gte": since},
        },
        limit=limit,
        db=db,
    )


def aggregate_target_deltas_for_season(
    *,
    guild_id: int,
    season_id: str,
    limit: int | None = None,
    db=None,
) -> list[dict[str, Any]]:
    return _aggregate_target_deltas(
        match_filter={
            "guild_id": int(guild_id),
            "season_id": str(season_id),
        },
        limit=limit,
        db=db,
    )


def delete_transaction(*, transaction_id: Any, db=None) -> int:
    col = get_collection(db)
    result = col.delete_one({"_id": transaction_id})
    return int(result.deleted_count)
