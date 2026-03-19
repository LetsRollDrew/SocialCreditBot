###########################################################
# File: settings.py
#
# Description: Shared configuration helpers for SocialCreditBot.
###########################################################

from __future__ import annotations

import os
from functools import lru_cache


def _getenv_str(key: str) -> str | None:
    value = os.getenv(key)
    if value is None:
        return None
    value = value.strip()
    return value or None


def _require_env(key: str) -> str:
    value = _getenv_str(key)
    if value is None:
        raise RuntimeError(f"{key} is not set in environment variables")
    return value


def _getenv_int(key: str, default: int) -> int:
    raw = _getenv_str(key)
    if raw is None:
        return int(default)
    try:
        return int(raw)
    except ValueError:
        return int(default)


def _getenv_int_set(key: str) -> set[int]:
    raw = _getenv_str(key)
    if not raw:
        return set()
    values: set[int] = set()
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if chunk.isdigit():
            values.add(int(chunk))
    return values


@lru_cache(maxsize=1)
def app_env() -> str:
    return _require_env("APP_ENV").lower()

@lru_cache(maxsize=1)
def discord_token() -> str | None:
    return _getenv_str("DISCORD_TOKEN")


@lru_cache(maxsize=1)
def mongo_uri() -> str | None:
    return _getenv_str("MONGO_URI")


@lru_cache(maxsize=1)
def database_name() -> str:
    return _require_env("DATABASE_NAME")


@lru_cache(maxsize=1)
def reset_tz() -> str:
    return _require_env("RESET_TZ")


@lru_cache(maxsize=1)
def daily_allowance_default() -> int:
    return max(0, _getenv_int("DAILY_ALLOWANCE_DEFAULT", 3))


@lru_cache(maxsize=1)
def max_per_action_default() -> int:
    return max(1, _getenv_int("MAX_PER_ACTION_DEFAULT", 5))


@lru_cache(maxsize=1)
def min_score_default() -> int:
    return _getenv_int("MIN_SCORE_DEFAULT", -9999)


@lru_cache(maxsize=1)
def dev_guild_id() -> int | None:
    raw = _getenv_str("DEV_GUILD_ID")
    if raw and raw.isdigit():
        value = int(raw)
        return value or None
    return None


@lru_cache(maxsize=1)
def manager_role_ids() -> set[int]:
    return _getenv_int_set("MANAGER_ROLE_IDS")
