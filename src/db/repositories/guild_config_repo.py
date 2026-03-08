###############################################################
# File: guild_config_repo.py
#
# Description: Helpers for guild_credit_config storag
###############################################################

from __future__ import annotations

from datetime import datetime, timezone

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
