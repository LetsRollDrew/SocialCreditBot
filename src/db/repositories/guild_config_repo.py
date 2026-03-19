###############################################################
# File: guild_config_repo.py
#
# Description: Helpers for guild_credit_config storage.
###############################################################

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from src.db.mongo import get_db


COLLECTION_NAME = "guild_credit_config"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_collection(db=None):
    database = db if db is not None else get_db()
    return database[COLLECTION_NAME]


def get_config_doc(*, guild_id: int, db=None) -> dict | None:
    col = get_collection(db)
    return col.find_one({"guild_id": int(guild_id)})


def normalize_thresholds(
    thresholds: Iterable[dict[str, Any] | tuple[int, int]],
) -> list[dict[str, int]]:
    by_role_id: dict[int, int] = {}
    for threshold in thresholds:
        if isinstance(threshold, tuple):
            min_score_raw, role_id_raw = threshold
        else:
            min_score_raw = threshold.get("min_score")
            role_id_raw = threshold.get("role_id")

        try:
            min_score = int(min_score_raw)
            role_id = int(role_id_raw)
        except (TypeError, ValueError):
            continue

        if role_id <= 0:
            continue
        by_role_id[role_id] = min_score

    ordered = sorted(by_role_id.items(), key=lambda item: (item[1], item[0]))
    return [
        {"min_score": int(min_score), "role_id": int(role_id)}
        for (role_id, min_score) in ordered
    ]


def get_thresholds(*, guild_id: int, db=None) -> list[dict[str, int]]:
    doc = get_config_doc(guild_id=guild_id, db=db)
    if doc is None:
        return []
    raw = doc.get("thresholds", [])
    if not isinstance(raw, list):
        return []
    return normalize_thresholds(raw)


def set_thresholds(
    *,
    guild_id: int,
    thresholds: Iterable[dict[str, Any] | tuple[int, int]],
    updated_at: datetime | None = None,
    db=None,
) -> list[dict[str, int]]:
    col = get_collection(db)
    ts = updated_at or _utcnow()
    normalized = normalize_thresholds(thresholds)
    col.update_one(
        {"guild_id": int(guild_id)},
        {
            "$set": {
                "thresholds": normalized,
                "updated_at": ts,
            }
        },
        upsert=True,
    )
    return normalized


def upsert_threshold(
    *,
    guild_id: int,
    min_score: int,
    role_id: int,
    updated_at: datetime | None = None,
    db=None,
) -> list[dict[str, int]]:
    existing = get_thresholds(guild_id=guild_id, db=db)
    next_thresholds = [
        threshold for threshold in existing if int(threshold["role_id"]) != int(role_id)
    ]
    next_thresholds.append(
        {"min_score": int(min_score), "role_id": int(role_id)}
    )
    return set_thresholds(
        guild_id=guild_id,
        thresholds=next_thresholds,
        updated_at=updated_at,
        db=db,
    )


def remove_threshold(
    *,
    guild_id: int,
    role_id: int,
    updated_at: datetime | None = None,
    db=None,
) -> bool:
    existing = get_thresholds(guild_id=guild_id, db=db)
    next_thresholds = [
        threshold for threshold in existing if int(threshold["role_id"]) != int(role_id)
    ]
    removed = len(next_thresholds) != len(existing)
    if not removed:
        return False
    set_thresholds(
        guild_id=guild_id,
        thresholds=next_thresholds,
        updated_at=updated_at,
        db=db,
    )
    return True


def get_current_season_id(*, guild_id: int, db=None) -> str | None:
    doc = get_config_doc(guild_id=guild_id, db=db)
    if doc is None:
        return None
    raw = doc.get("current_season_id")
    if raw is None:
        return None
    value = str(raw).strip()
    return value or None


def set_current_season_id(
    *,
    guild_id: int,
    current_season_id: str,
    updated_at: datetime | None = None,
    db=None,
) -> None:
    col = get_collection(db)
    ts = updated_at or _utcnow()
    col.update_one(
        {"guild_id": int(guild_id)},
        {
            "$set": {
                "current_season_id": str(current_season_id),
                "updated_at": ts,
            }
        },
        upsert=True,
    )


def get_manager_role_ids(*, guild_id: int, db=None) -> list[int]:
    doc = get_config_doc(guild_id=guild_id, db=db)
    if doc is None:
        return []
    raw = doc.get("manager_role_ids", [])
    if not isinstance(raw, list):
        return []
    result: list[int] = []
    for r in raw:
        try:
            val = int(r)
            if val > 0:
                result.append(val)
        except (TypeError, ValueError):
            continue
    return result


def set_manager_role_ids(
    *,
    guild_id: int,
    role_ids: list[int],
    updated_at: datetime | None = None,
    db=None,
) -> list[int]:
    col = get_collection(db)
    ts = updated_at or _utcnow()
    normalized = sorted({int(r) for r in role_ids if int(r) > 0})
    col.update_one(
        {"guild_id": int(guild_id)},
        {"$set": {"manager_role_ids": normalized, "updated_at": ts}},
        upsert=True,
    )
    return normalized


def add_manager_role_id(
    *,
    guild_id: int,
    role_id: int,
    updated_at: datetime | None = None,
    db=None,
) -> list[int]:
    existing = get_manager_role_ids(guild_id=guild_id, db=db)
    role_id = int(role_id)
    if role_id not in existing:
        existing.append(role_id)
    return set_manager_role_ids(
        guild_id=guild_id,
        role_ids=existing,
        updated_at=updated_at,
        db=db,
    )


def remove_manager_role_id(
    *,
    guild_id: int,
    role_id: int,
    updated_at: datetime | None = None,
    db=None,
) -> bool:
    existing = get_manager_role_ids(guild_id=guild_id, db=db)
    role_id = int(role_id)
    if role_id not in existing:
        return False
    filtered = [r for r in existing if r != role_id]
    set_manager_role_ids(
        guild_id=guild_id,
        role_ids=filtered,
        updated_at=updated_at,
        db=db,
    )
    return True


def ensure_current_season_id(
    *,
    guild_id: int,
    current_season_id: str,
    updated_at: datetime | None = None,
    db=None,
) -> str:
    existing = get_current_season_id(guild_id=guild_id, db=db)
    if existing is not None:
        return existing
    set_current_season_id(
        guild_id=guild_id,
        current_season_id=current_season_id,
        updated_at=updated_at,
        db=db,
    )
    return str(current_season_id)
