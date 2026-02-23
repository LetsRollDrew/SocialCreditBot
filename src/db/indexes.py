###########################################################
# File: indexes.py
#
# Description: MongoDB index initializer
###########################################################

from __future__ import annotations

from pymongo import ASCENDING, DESCENDING
from src.db.mongo import get_db_optional


def ensure_indexes(db) -> None:
    db["credit_scores"].create_index(
        [("guild_id", ASCENDING), ("user_id", ASCENDING)],
        unique=True,
        name="credit_scores_guild_user_unique",
    )
    db["credit_scores"].create_index(
        [("guild_id", ASCENDING), ("score", DESCENDING)],
        name="credit_scores_guild_score_desc",
    )

    db["credit_daily_allowance"].create_index(
        [("guild_id", ASCENDING), ("user_id", ASCENDING), ("day_key", ASCENDING)],
        unique=True,
        name="credit_daily_allowance_guild_user_day_unique",
    )

    db["credit_transactions"].create_index(
        [("guild_id", ASCENDING), ("created_at", DESCENDING)],
        name="credit_transactions_guild_created_desc",
    )
    db["credit_transactions"].create_index(
        [("guild_id", ASCENDING), ("to_user_id", ASCENDING), ("created_at", DESCENDING)],
        name="credit_transactions_guild_to_created_desc",
    )
    db["credit_transactions"].create_index(
        [("guild_id", ASCENDING), ("season_id", ASCENDING), ("to_user_id", ASCENDING)],
        name="credit_transactions_guild_season_to",
    )

    db["guild_credit_config"].create_index(
        [("guild_id", ASCENDING)],
        unique=True,
        name="guild_credit_config_guild_unique",
    )

    db["season_rollups"].create_index(
        [("guild_id", ASCENDING), ("season_id", ASCENDING), ("delta_score", DESCENDING)],
        name="season_rollups_guild_season_delta_desc",
    )


def ensure_indexes_on_startup() -> None:
    db = get_db_optional()
    if db is None:
        print("[WARN] MONGO_URI not set; skipping index initialization")
        return
    ensure_indexes(db)

