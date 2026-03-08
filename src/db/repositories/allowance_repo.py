############################################################
# File: allowance_repo.py
#
# Description: helpers for credit_daily_allowance collection
############################################################

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from src.db.mongo import get_db


COLLECTION_NAME = "credit_daily_allowance"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_collection(db=None):
    database = db if db is not None else get_db()
    return database[COLLECTION_NAME]


def get_allowance_doc(
    *,
    guild_id: int,
    user_id: int,
    day_key: str,
    db=None,
) -> dict | None:
    col = get_collection(db)
    return col.find_one(
        {"guild_id": int(guild_id), "user_id": int(user_id), "day_key": str(day_key)}
    )


def ensure_allowance(
    *,
    guild_id: int,
    user_id: int,
    day_key: str,
    remaining: int,
    updated_at: datetime | None = None,
    db=None,
) -> tuple[dict[str, Any], bool]:
    """
    Ensure a daily allowance document exists without resetting an existing balance.

    Returns the current document and whether this call inserted it.
    """
    col = get_collection(db)
    ts = updated_at or _utcnow()
    result = col.update_one(
        {"guild_id": int(guild_id), "user_id": int(user_id), "day_key": str(day_key)},
        {"$setOnInsert": {"remaining": int(remaining), "updated_at": ts}},
        upsert=True,
    )
    doc = get_allowance_doc(
        guild_id=guild_id,
        user_id=user_id,
        day_key=day_key,
        db=db,
    )
    if doc is None:
        raise RuntimeError("Failed to ensure daily allowance document.")
    return doc, bool(result.upserted_id)


def upsert_allowance(
    *,
    guild_id: int,
    user_id: int,
    day_key: str,
    remaining: int,
    updated_at: datetime | None = None,
    db=None,
) -> None:
    col = get_collection(db)
    ts = updated_at or _utcnow()
    col.update_one(
        {"guild_id": int(guild_id), "user_id": int(user_id), "day_key": str(day_key)},
        {"$set": {"remaining": int(remaining), "updated_at": ts}},
        upsert=True,
    )


def delete_allowance(
    *,
    guild_id: int,
    user_id: int,
    day_key: str,
    db=None,
) -> int:
    col = get_collection(db)
    result = col.delete_one(
        {"guild_id": int(guild_id), "user_id": int(user_id), "day_key": str(day_key)}
    )
    return int(result.deleted_count)


def try_decrement_remaining(
    *,
    guild_id: int,
    user_id: int,
    day_key: str,
    amount: int,
    updated_at: datetime | None = None,
    db=None,
) -> bool:
    """
    Atomic spend helper:
    - succeeds only if remaining >= amount
    - decrements remaining by amount
    """
    col = get_collection(db)
    ts = updated_at or _utcnow()
    result = col.update_one(
        {
            "guild_id": int(guild_id),
            "user_id": int(user_id),
            "day_key": str(day_key),
            "remaining": {"$gte": int(amount)},
        },
        {"$inc": {"remaining": -int(amount)}, "$set": {"updated_at": ts}},
    )
    return bool(result.modified_count)


def set_remaining(
    *,
    guild_id: int,
    user_id: int,
    day_key: str,
    remaining: int,
    updated_at: datetime | None = None,
    db=None,
) -> None:
    col = get_collection(db)
    ts = updated_at or _utcnow()
    col.update_one(
        {"guild_id": int(guild_id), "user_id": int(user_id), "day_key": str(day_key)},
        {"$set": {"remaining": int(remaining), "updated_at": ts}},
        upsert=False,
    )


def list_allowances_for_day(
    *,
    guild_id: int,
    day_key: str,
    db=None,
) -> list[dict[str, Any]]:
    col = get_collection(db)
    return list(col.find({"guild_id": int(guild_id), "day_key": str(day_key)}))
