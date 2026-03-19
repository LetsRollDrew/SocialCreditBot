#############################################################
# File: scores_repo.py
#
# Description: Data helpers for credit_scores collection
###########################################################

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from src.db.mongo import get_db


COLLECTION_NAME = "credit_scores"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_collection(db=None):
    database = db if db is not None else get_db()
    return database[COLLECTION_NAME]


def get_score_doc(*, guild_id: int, user_id: int, db=None) -> dict | None:
    col = get_collection(db)
    return col.find_one({"guild_id": int(guild_id), "user_id": int(user_id)})


def upsert_score(
    *,
    guild_id: int,
    user_id: int,
    score: int,
    updated_at: datetime | None = None,
    db=None,
) -> None:
    col = get_collection(db)
    ts = updated_at or _utcnow()
    col.update_one(
        {"guild_id": int(guild_id), "user_id": int(user_id)},
        {"$set": {"score": int(score), "updated_at": ts}},
        upsert=True,
    )


def delete_score(*, guild_id: int, user_id: int, db=None) -> int:
    col = get_collection(db)
    result = col.delete_one({"guild_id": int(guild_id), "user_id": int(user_id)})
    return int(result.deleted_count)


def top_scores(
    *,
    guild_id: int,
    limit: int = 10,
    db=None,
) -> list[dict[str, Any]]:
    col = get_collection(db)
    cursor = (
        col.find({"guild_id": int(guild_id)})
        .sort("score", -1)
        .limit(max(1, int(limit)))
    )
    return list(cursor)


def get_rank(*, guild_id: int, user_id: int, db=None) -> int | None:
    col = get_collection(db)
    doc = col.find_one({"guild_id": int(guild_id), "user_id": int(user_id)})
    if doc is None:
        return None
    score = doc.get("score", 0)
    higher_count = col.count_documents(
        {"guild_id": int(guild_id), "score": {"$gt": score}}
    )
    return higher_count + 1


# probably going to use for resetting, future features like court cases where
# some get awarded and some lose
def bulk_upsert_scores(
    *,
    guild_id: int,
    items: Iterable[tuple[int, int]],
    updated_at: datetime | None = None,
    db=None,
) -> int:
    """
    Upsert many (user_id, score) pairs

    Returns number of operations executed
    """
    col = get_collection(db)
    ts = updated_at or _utcnow()

    from pymongo import UpdateOne
    ops = [
        UpdateOne(
            {"guild_id": int(guild_id), "user_id": int(user_id)},
            {"$set": {"score": int(score), "updated_at": ts}},
            upsert=True,
        )
        for (user_id, score) in items
    ]
    if not ops:
        return 0
    result = col.bulk_write(ops, ordered=False)
    return int(result.bulk_api_result.get("nModified", 0)) + int(
        result.bulk_api_result.get("nUpserted", 0)
    )

