###############################################################
# File: credit_service.py
#
# Description: Orchestrates allowance spend, score update, and
# transaction logging for credit actions.
###############################################################

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import import_module
from typing import Any

from src.config import settings
from src.core.credit import CreditRules, Direction, apply_score_delta, validate_action
from src.domain.season import generate_season_id, normalize_season_id


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _coerce_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)


def _resolve_rules(rules: CreditRules | None) -> CreditRules:
    if rules is None:
        return CreditRules(
            max_per_action=settings.max_per_action_default(),
            min_score=settings.min_score_default(),
        )
    return CreditRules(
        max_per_action=_coerce_int(rules.max_per_action, 1),
        min_score=_coerce_int(rules.min_score, 0),
    )


def _resolve_daily_allowance(daily_allowance: int | None) -> int:
    if daily_allowance is None:
        return settings.daily_allowance_default()
    return max(0, _coerce_int(daily_allowance, settings.daily_allowance_default()))


def _resolve_repo_module(repo_module, module_path: str):
    if repo_module is not None:
        return repo_module
    return import_module(module_path)


@dataclass(frozen=True, slots=True)
class CreditActionResult:
    guild_id: int
    actor_user_id: int
    target_user_id: int
    direction: Direction
    amount: int
    previous_score: int
    new_score: int
    remaining_allowance: int
    day_key: str
    season_id: str
    transaction_id: Any


class CreditServiceError(RuntimeError):
    pass


class InsufficientAllowanceError(CreditServiceError):
    pass


def _resolve_season_id(
    *,
    guild_id: int,
    season_id: str | None,
    updated_at: datetime,
    db,
    config_repo_module,
) -> str:
    if season_id is not None:
        return normalize_season_id(season_id)

    config_repo_module = _resolve_repo_module(
        config_repo_module,
        "src.db.repositories.guild_config_repo",
    )
    return config_repo_module.ensure_current_season_id(
        guild_id=guild_id,
        current_season_id=generate_season_id(now=updated_at),
        updated_at=updated_at,
        db=db,
    )


def _restore_score(
    *,
    guild_id: int,
    target_user_id: int,
    previous_score_doc: dict[str, Any] | None,
    previous_score: int,
    updated_at: datetime,
    db,
    scores_repo_module,
) -> None:
    if previous_score_doc is None:
        scores_repo_module.delete_score(
            guild_id=guild_id,
            user_id=target_user_id,
            db=db,
        )
        return

    scores_repo_module.upsert_score(
        guild_id=guild_id,
        user_id=target_user_id,
        score=previous_score,
        updated_at=updated_at,
        db=db,
    )


def _restore_allowance(
    *,
    guild_id: int,
    actor_user_id: int,
    day_key: str,
    allowance_created: bool,
    previous_remaining: int,
    updated_at: datetime,
    db,
    allowance_repo_module,
) -> None:
    if allowance_created:
        allowance_repo_module.delete_allowance(
            guild_id=guild_id,
            user_id=actor_user_id,
            day_key=day_key,
            db=db,
        )
        return

    allowance_repo_module.set_remaining(
        guild_id=guild_id,
        user_id=actor_user_id,
        day_key=day_key,
        remaining=previous_remaining,
        updated_at=updated_at,
        db=db,
    )


def apply_credit_action(
    *,
    guild_id: int,
    actor_user_id: int,
    target_user_id: int,
    direction: Direction,
    amount: int,
    day_key: str,
    reason: str | None = None,
    season_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    rules: CreditRules | None = None,
    daily_allowance: int | None = None,
    now: datetime | None = None,
    db=None,
    allowance_repo_module=None,
    scores_repo_module=None,
    transactions_repo_module=None,
    config_repo_module=None,
) -> CreditActionResult:
    resolved_rules = _resolve_rules(rules)
    resolved_daily_allowance = _resolve_daily_allowance(daily_allowance)
    allowance_repo_module = _resolve_repo_module(
        allowance_repo_module,
        "src.db.repositories.allowance_repo",
    )
    scores_repo_module = _resolve_repo_module(
        scores_repo_module,
        "src.db.repositories.scores_repo",
    )
    transactions_repo_module = _resolve_repo_module(
        transactions_repo_module,
        "src.db.repositories.transactions_repo",
    )
    action = validate_action(
        actor_user_id=actor_user_id,
        target_user_id=target_user_id,
        direction=direction,
        amount=amount,
        rules=resolved_rules,
    )
    ts = now or _utcnow()
    resolved_season_id = _resolve_season_id(
        guild_id=guild_id,
        season_id=season_id,
        updated_at=ts,
        db=db,
        config_repo_module=config_repo_module,
    )

    allowance_doc, allowance_created = allowance_repo_module.ensure_allowance(
        guild_id=guild_id,
        user_id=actor_user_id,
        day_key=day_key,
        remaining=resolved_daily_allowance,
        updated_at=ts,
        db=db,
    )
    previous_remaining = _coerce_int(
        allowance_doc.get("remaining"),
        resolved_daily_allowance,
    )
    if previous_remaining < action.amount:
        raise InsufficientAllowanceError(
            f"Insufficient daily allowance: {previous_remaining} remaining."
        )

    spent = allowance_repo_module.try_decrement_remaining(
        guild_id=guild_id,
        user_id=actor_user_id,
        day_key=day_key,
        amount=action.amount,
        updated_at=ts,
        db=db,
    )
    if not spent:
        latest_allowance_doc = allowance_repo_module.get_allowance_doc(
            guild_id=guild_id,
            user_id=actor_user_id,
            day_key=day_key,
            db=db,
        )
        latest_remaining = _coerce_int(
            None if latest_allowance_doc is None else latest_allowance_doc.get("remaining"),
            0,
        )
        raise InsufficientAllowanceError(
            f"Insufficient daily allowance: {latest_remaining} remaining."
        )

    previous_score_doc = scores_repo_module.get_score_doc(
        guild_id=guild_id,
        user_id=target_user_id,
        db=db,
    )
    previous_score = _coerce_int(
        None if previous_score_doc is None else previous_score_doc.get("score"),
        0,
    )
    new_score = apply_score_delta(
        current_score=previous_score,
        delta=action.delta,
        min_score=resolved_rules.min_score,
    )

    try:
        scores_repo_module.upsert_score(
            guild_id=guild_id,
            user_id=target_user_id,
            score=new_score,
            updated_at=ts,
            db=db,
        )
        transaction_id = transactions_repo_module.insert_transaction(
            guild_id=guild_id,
            from_user_id=actor_user_id,
            to_user_id=target_user_id,
            direction=action.direction,
            amount=action.amount,
            day_key=day_key,
            reason=reason,
            season_id=resolved_season_id,
            created_at=ts,
            metadata=metadata,
            db=db,
        )
    except Exception as exc:
        rollback_error: Exception | None = None
        try:
            _restore_score(
                guild_id=guild_id,
                target_user_id=target_user_id,
                previous_score_doc=previous_score_doc,
                previous_score=previous_score,
                updated_at=ts,
                db=db,
                scores_repo_module=scores_repo_module,
            )
        except Exception as restore_exc:
            rollback_error = restore_exc

        try:
            _restore_allowance(
                guild_id=guild_id,
                actor_user_id=actor_user_id,
                day_key=day_key,
                allowance_created=allowance_created,
                previous_remaining=previous_remaining,
                updated_at=ts,
                db=db,
                allowance_repo_module=allowance_repo_module,
            )
        except Exception as restore_exc:
            if rollback_error is None:
                rollback_error = restore_exc

        if rollback_error is not None:
            raise CreditServiceError(
                "Credit action failed and rollback did not complete cleanly."
            ) from exc
        raise

    return CreditActionResult(
        guild_id=int(guild_id),
        actor_user_id=action.actor_user_id,
        target_user_id=action.target_user_id,
        direction=action.direction,
        amount=action.amount,
        previous_score=previous_score,
        new_score=new_score,
        remaining_allowance=previous_remaining - action.amount,
        day_key=str(day_key),
        season_id=resolved_season_id,
        transaction_id=transaction_id,
    )
