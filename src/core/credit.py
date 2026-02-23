#############################################################
# File: credit.py
#
# Description: Core business logic for social credit actions
#############################################################

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


Direction = Literal["give", "take"]


@dataclass(frozen=True, slots=True)
class CreditRules:
    max_per_action: int
    min_score: int


@dataclass(frozen=True, slots=True)
class ValidatedCreditAction:
    actor_user_id: int
    target_user_id: int
    direction: Direction
    amount: int

    @property
    def delta(self) -> int:
        return self.amount if self.direction == "give" else -self.amount


def validate_action(
    *,
    actor_user_id: int,
    target_user_id: int,
    direction: Direction,
    amount: int,
    rules: CreditRules,
) -> ValidatedCreditAction:
    if actor_user_id == target_user_id:
        raise ValueError("You cannot modify your own social credit.")

    if direction not in ("give", "take"):
        raise ValueError("Invalid direction (expected 'give' or 'take').")

    try:
        normalized_amount = int(amount)
    except (TypeError, ValueError):
        raise ValueError("Amount must be an integer.")

    if normalized_amount <= 0:
        raise ValueError("Amount must be greater than 0.")

    max_per_action = int(rules.max_per_action)
    if max_per_action < 1:
        raise ValueError("Rules misconfigured: max_per_action must be >= 1.")

    if normalized_amount > max_per_action:
        raise ValueError(f"Amount cannot exceed {max_per_action}.")

    return ValidatedCreditAction(
        actor_user_id=int(actor_user_id),
        target_user_id=int(target_user_id),
        direction=direction,
        amount=normalized_amount,
    )


def apply_score_delta(*, current_score: int, delta: int, min_score: int) -> int:
    try:
        current = int(current_score)
    except (TypeError, ValueError):
        current = 0

    try:
        delta_value = int(delta)
    except (TypeError, ValueError):
        delta_value = 0

    try:
        floor = int(min_score)
    except (TypeError, ValueError):
        floor = 0

    new_score = current + delta_value
    if new_score < floor:
        return floor
    return new_score

