import pytest

from src.core.credit import CreditRules, apply_score_delta, validate_action


def test_validate_action_rejects_self_target():
    rules = CreditRules(max_per_action=5, min_score=0)
    with pytest.raises(ValueError, match="own social credit"):
        validate_action(
            actor_user_id=1,
            target_user_id=1,
            direction="give",
            amount=1,
            rules=rules,
        )


@pytest.mark.parametrize("amount", [0, -1, -999])
def test_validate_action_rejects_non_positive_amount(amount: int):
    rules = CreditRules(max_per_action=5, min_score=0)
    with pytest.raises(ValueError, match="greater than 0"):
        validate_action(
            actor_user_id=1,
            target_user_id=2,
            direction="give",
            amount=amount,
            rules=rules,
        )


def test_validate_action_rejects_over_max_per_action():
    rules = CreditRules(max_per_action=5, min_score=0)
    with pytest.raises(ValueError, match="cannot exceed 5"):
        validate_action(
            actor_user_id=1,
            target_user_id=2,
            direction="give",
            amount=6,
            rules=rules,
        )


def test_validate_action_accepts_give_and_take_and_delta_sign():
    rules = CreditRules(max_per_action=5, min_score=0)
    give = validate_action(
        actor_user_id=1,
        target_user_id=2,
        direction="give",
        amount=3,
        rules=rules,
    )
    take = validate_action(
        actor_user_id=1,
        target_user_id=2,
        direction="take",
        amount=3,
        rules=rules,
    )
    assert give.delta == 3
    assert take.delta == -3


def test_apply_score_delta_clamps_to_min_score():
    assert apply_score_delta(current_score=1, delta=-5, min_score=0) == 0
    assert apply_score_delta(current_score=-10, delta=0, min_score=0) == 0
    assert apply_score_delta(current_score=10, delta=-3, min_score=0) == 7
