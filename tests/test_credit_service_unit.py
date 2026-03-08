from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.core.credit import CreditRules
from src.services.credit_service import InsufficientAllowanceError, apply_credit_action


class FakeAllowanceRepo:
    def __init__(self, *, doc=None, calls=None):
        self.doc = None if doc is None else dict(doc)
        self.calls = calls if calls is not None else []

    def ensure_allowance(
        self,
        *,
        guild_id: int,
        user_id: int,
        day_key: str,
        remaining: int,
        updated_at=None,
        db=None,
    ):
        self.calls.append("allowance.ensure")
        created = self.doc is None
        if created:
            self.doc = {
                "guild_id": guild_id,
                "user_id": user_id,
                "day_key": day_key,
                "remaining": int(remaining),
                "updated_at": updated_at,
            }
        return dict(self.doc), created

    def get_allowance_doc(
        self,
        *,
        guild_id: int,
        user_id: int,
        day_key: str,
        db=None,
    ):
        self.calls.append("allowance.get")
        if self.doc is None:
            return None
        return dict(self.doc)

    def try_decrement_remaining(
        self,
        *,
        guild_id: int,
        user_id: int,
        day_key: str,
        amount: int,
        updated_at=None,
        db=None,
    ) -> bool:
        self.calls.append("allowance.try_decrement")
        if self.doc is None:
            return False
        remaining = int(self.doc["remaining"])
        if remaining < int(amount):
            return False
        self.doc["remaining"] = remaining - int(amount)
        self.doc["updated_at"] = updated_at
        return True

    def set_remaining(
        self,
        *,
        guild_id: int,
        user_id: int,
        day_key: str,
        remaining: int,
        updated_at=None,
        db=None,
    ) -> None:
        self.calls.append("allowance.set_remaining")
        if self.doc is None:
            return
        self.doc["remaining"] = int(remaining)
        self.doc["updated_at"] = updated_at

    def delete_allowance(
        self,
        *,
        guild_id: int,
        user_id: int,
        day_key: str,
        db=None,
    ) -> int:
        self.calls.append("allowance.delete")
        existed = self.doc is not None
        self.doc = None
        return int(existed)


class FakeScoresRepo:
    def __init__(self, *, doc=None, fail_on_upsert=False, calls=None):
        self.doc = None if doc is None else dict(doc)
        self.fail_on_upsert = fail_on_upsert
        self.calls = calls if calls is not None else []

    def get_score_doc(self, *, guild_id: int, user_id: int, db=None):
        self.calls.append("scores.get")
        if self.doc is None:
            return None
        return dict(self.doc)

    def upsert_score(
        self,
        *,
        guild_id: int,
        user_id: int,
        score: int,
        updated_at=None,
        db=None,
    ) -> None:
        self.calls.append("scores.upsert")
        if self.fail_on_upsert:
            raise RuntimeError("score write failed")
        self.doc = {
            "guild_id": guild_id,
            "user_id": user_id,
            "score": int(score),
            "updated_at": updated_at,
        }

    def delete_score(self, *, guild_id: int, user_id: int, db=None) -> int:
        self.calls.append("scores.delete")
        existed = self.doc is not None
        self.doc = None
        return int(existed)


class FakeTransactionsRepo:
    def __init__(self, *, fail_on_insert=False, calls=None):
        self.fail_on_insert = fail_on_insert
        self.calls = calls if calls is not None else []
        self.docs: list[dict] = []

    def insert_transaction(
        self,
        *,
        guild_id: int,
        from_user_id: int,
        to_user_id: int,
        direction: str,
        amount: int,
        day_key: str,
        reason: str | None = None,
        season_id: str | None = None,
        created_at=None,
        metadata=None,
        db=None,
    ):
        self.calls.append("transactions.insert")
        if self.fail_on_insert:
            raise RuntimeError("transaction write failed")
        doc = {
            "guild_id": guild_id,
            "from_user_id": from_user_id,
            "to_user_id": to_user_id,
            "direction": direction,
            "amount": int(amount),
            "day_key": day_key,
            "reason": reason,
            "season_id": season_id,
            "created_at": created_at,
            "metadata": metadata,
        }
        self.docs.append(doc)
        return f"txn-{len(self.docs)}"


class FakeGuildConfigRepo:
    def __init__(self, *, current_season_id: str = "season-alpha", calls=None):
        self.current_season_id = current_season_id
        self.calls = calls if calls is not None else []

    def ensure_current_season_id(
        self,
        *,
        guild_id: int,
        current_season_id: str,
        updated_at=None,
        db=None,
    ) -> str:
        self.calls.append("config.ensure_current_season_id")
        return self.current_season_id


def test_apply_credit_action_creates_allowance_updates_score_and_logs_transaction():
    calls: list[str] = []
    allowance = FakeAllowanceRepo(calls=calls)
    scores = FakeScoresRepo(calls=calls)
    transactions = FakeTransactionsRepo(calls=calls)
    now = datetime(2026, 3, 8, 12, 0, tzinfo=timezone.utc)

    result = apply_credit_action(
        guild_id=123,
        actor_user_id=1,
        target_user_id=2,
        direction="give",
        amount=3,
        day_key="2026-03-08",
        reason="fair point",
        metadata={"source": "unit-test"},
        rules=CreditRules(max_per_action=5, min_score=0),
        daily_allowance=10,
        season_id="season-alpha",
        now=now,
        allowance_repo_module=allowance,
        scores_repo_module=scores,
        transactions_repo_module=transactions,
    )

    assert result.new_score == 3
    assert result.previous_score == 0
    assert result.remaining_allowance == 7
    assert result.season_id == "season-alpha"
    assert result.transaction_id == "txn-1"
    assert allowance.doc["remaining"] == 7
    assert scores.doc["score"] == 3
    assert transactions.docs == [
        {
            "guild_id": 123,
            "from_user_id": 1,
            "to_user_id": 2,
            "direction": "give",
            "amount": 3,
            "day_key": "2026-03-08",
            "reason": "fair point",
            "season_id": "season-alpha",
            "created_at": now,
            "metadata": {"source": "unit-test"},
        }
    ]
    assert calls == [
        "allowance.ensure",
        "allowance.try_decrement",
        "scores.get",
        "scores.upsert",
        "transactions.insert",
    ]


def test_apply_credit_action_rejects_overspend_without_score_or_transaction_changes():
    calls: list[str] = []
    allowance = FakeAllowanceRepo(
        doc={"guild_id": 123, "user_id": 1, "day_key": "2026-03-08", "remaining": 2},
        calls=calls,
    )
    scores = FakeScoresRepo(calls=calls)
    transactions = FakeTransactionsRepo(calls=calls)

    with pytest.raises(InsufficientAllowanceError, match="2 remaining"):
        apply_credit_action(
            guild_id=123,
            actor_user_id=1,
            target_user_id=2,
            direction="give",
            amount=3,
            day_key="2026-03-08",
            season_id="season-alpha",
            rules=CreditRules(max_per_action=5, min_score=0),
            daily_allowance=10,
            allowance_repo_module=allowance,
            scores_repo_module=scores,
            transactions_repo_module=transactions,
        )

    assert allowance.doc["remaining"] == 2
    assert scores.doc is None
    assert transactions.docs == []
    assert calls == ["allowance.ensure"]


def test_apply_credit_action_rolls_back_new_allowance_when_score_write_fails():
    calls: list[str] = []
    allowance = FakeAllowanceRepo(calls=calls)
    scores = FakeScoresRepo(fail_on_upsert=True, calls=calls)
    transactions = FakeTransactionsRepo(calls=calls)

    with pytest.raises(RuntimeError, match="score write failed"):
        apply_credit_action(
            guild_id=123,
            actor_user_id=1,
            target_user_id=2,
            direction="give",
            amount=3,
            day_key="2026-03-08",
            season_id="season-alpha",
            rules=CreditRules(max_per_action=5, min_score=0),
            daily_allowance=10,
            allowance_repo_module=allowance,
            scores_repo_module=scores,
            transactions_repo_module=transactions,
        )

    assert allowance.doc is None
    assert scores.doc is None
    assert transactions.docs == []
    assert calls == [
        "allowance.ensure",
        "allowance.try_decrement",
        "scores.get",
        "scores.upsert",
        "scores.delete",
        "allowance.delete",
    ]


def test_apply_credit_action_rolls_back_score_and_allowance_when_transaction_write_fails():
    calls: list[str] = []
    allowance = FakeAllowanceRepo(
        doc={"guild_id": 123, "user_id": 1, "day_key": "2026-03-08", "remaining": 9},
        calls=calls,
    )
    scores = FakeScoresRepo(
        doc={"guild_id": 123, "user_id": 2, "score": 4},
        calls=calls,
    )
    transactions = FakeTransactionsRepo(fail_on_insert=True, calls=calls)

    with pytest.raises(RuntimeError, match="transaction write failed"):
        apply_credit_action(
            guild_id=123,
            actor_user_id=1,
            target_user_id=2,
            direction="take",
            amount=3,
            day_key="2026-03-08",
            season_id="season-alpha",
            rules=CreditRules(max_per_action=5, min_score=0),
            daily_allowance=10,
            allowance_repo_module=allowance,
            scores_repo_module=scores,
            transactions_repo_module=transactions,
        )

    assert allowance.doc["remaining"] == 9
    assert scores.doc["score"] == 4
    assert transactions.docs == []
    assert calls == [
        "allowance.ensure",
        "allowance.try_decrement",
        "scores.get",
        "scores.upsert",
        "transactions.insert",
        "scores.upsert",
        "allowance.set_remaining",
    ]


def test_apply_credit_action_uses_active_season_from_guild_config_when_not_provided():
    calls: list[str] = []
    allowance = FakeAllowanceRepo(calls=calls)
    scores = FakeScoresRepo(calls=calls)
    transactions = FakeTransactionsRepo(calls=calls)
    config = FakeGuildConfigRepo(current_season_id="season-live", calls=calls)

    result = apply_credit_action(
        guild_id=123,
        actor_user_id=1,
        target_user_id=2,
        direction="give",
        amount=2,
        day_key="2026-03-08",
        rules=CreditRules(max_per_action=5, min_score=0),
        daily_allowance=10,
        allowance_repo_module=allowance,
        scores_repo_module=scores,
        transactions_repo_module=transactions,
        config_repo_module=config,
    )

    assert result.season_id == "season-live"
    assert transactions.docs[0]["season_id"] == "season-live"
    assert calls == [
        "config.ensure_current_season_id",
        "allowance.ensure",
        "allowance.try_decrement",
        "scores.get",
        "scores.upsert",
        "transactions.insert",
    ]
