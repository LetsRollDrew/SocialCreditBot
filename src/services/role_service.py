###############################################################
# File: role_service.py
#
# Description: Applies threshold roles based on a member's
# current social credit score.
###############################################################

from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from typing import Any, Iterable

import discord


def _resolve_repo_module(repo_module, module_path: str):
    if repo_module is not None:
        return repo_module
    return import_module(module_path)


@dataclass(frozen=True, slots=True)
class RoleThreshold:
    min_score: int
    role_id: int


@dataclass(frozen=True, slots=True)
class ThresholdRoleSyncResult:
    score: int
    target_role_id: int | None
    added_role_id: int | None
    removed_role_ids: tuple[int, ...]
    missing_target_role_id: int | None
    error_message: str | None


def normalize_role_thresholds(
    thresholds: Iterable[dict[str, Any] | tuple[int, int] | RoleThreshold],
) -> list[RoleThreshold]:
    by_role_id: dict[int, int] = {}
    for threshold in thresholds:
        if isinstance(threshold, RoleThreshold):
            min_score_raw = threshold.min_score
            role_id_raw = threshold.role_id
        elif isinstance(threshold, tuple):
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
        RoleThreshold(min_score=int(min_score), role_id=int(role_id))
        for (role_id, min_score) in ordered
    ]


def select_best_threshold(
    *,
    score: int,
    thresholds: Iterable[dict[str, Any] | tuple[int, int] | RoleThreshold],
) -> RoleThreshold | None:
    normalized = normalize_role_thresholds(thresholds)
    match: RoleThreshold | None = None
    for threshold in normalized:
        if int(score) >= threshold.min_score:
            match = threshold
    return match


async def sync_member_threshold_role(
    member: discord.Member,
    *,
    guild_id: int,
    score: int,
    config_repo_module=None,
) -> ThresholdRoleSyncResult:
    config_repo_module = _resolve_repo_module(
        config_repo_module,
        "src.db.repositories.guild_config_repo",
    )
    thresholds = normalize_role_thresholds(
        config_repo_module.get_thresholds(guild_id=guild_id)
    )
    threshold_role_ids = {threshold.role_id for threshold in thresholds}
    target_threshold = select_best_threshold(score=score, thresholds=thresholds)
    target_role_id = None if target_threshold is None else target_threshold.role_id

    current_threshold_roles = [
        role for role in member.roles if int(role.id) in threshold_role_ids
    ]
    roles_to_remove = [
        role for role in current_threshold_roles if int(role.id) != target_role_id
    ]

    removed_role_ids: list[int] = []
    error_message: str | None = None

    if roles_to_remove:
        try:
            await member.remove_roles(
                *roles_to_remove,
                reason="Social credit threshold update",
            )
            removed_role_ids = [int(role.id) for role in roles_to_remove]
        except discord.DiscordException as exc:
            error_message = str(exc)
            print(f"[ERROR] Failed to remove threshold roles: {exc}")

    added_role_id: int | None = None
    missing_target_role_id: int | None = None
    if target_role_id is not None and target_role_id not in {
        int(role.id) for role in current_threshold_roles
    }:
        target_role = member.guild.get_role(target_role_id)
        if target_role is None:
            missing_target_role_id = int(target_role_id)
            print(f"[WARN] Threshold role {target_role_id} not found in guild {guild_id}")
        else:
            try:
                await member.add_roles(
                    target_role,
                    reason="Social credit threshold update",
                )
                added_role_id = int(target_role.id)
            except discord.DiscordException as exc:
                error_message = str(exc)
                print(f"[ERROR] Failed to add threshold role: {exc}")

    return ThresholdRoleSyncResult(
        score=int(score),
        target_role_id=target_role_id,
        added_role_id=added_role_id,
        removed_role_ids=tuple(removed_role_ids),
        missing_target_role_id=missing_target_role_id,
        error_message=error_message,
    )
