from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.services.leaderboard_service import (
    get_active_leaderboard,
    get_all_time_leaderboard,
)


class FakeScoresRepo:
    def __init__(self, rows: list[dict]):
        self.rows = rows
        self.calls: list[tuple[str, int, int]] = []

    def top_scores(self, *, guild_id: int, limit: int = 10, db=None):
        self.calls.append(("top_scores", guild_id, limit))
        return list(self.rows)


class FakeTransactionsRepo:
    def __init__(self, rows: list[dict]):
        self.rows = rows
        self.calls: list[tuple[str, int, datetime, int]] = []

    def aggregate_target_deltas_since(
        self,
        *,
        guild_id: int,
        since: datetime,
        limit: int = 10,
        db=None,
    ):
        self.calls.append(("aggregate_target_deltas_since", guild_id, since, limit))
        return list(self.rows)


def test_get_all_time_leaderboard_maps_score_rows_to_entries():
    repo = FakeScoresRepo(
        [
            {"user_id": 22, "score": 11},
            {"user_id": 33, "score": 7},
        ]
    )

    entries = get_all_time_leaderboard(
        guild_id=123,
        limit=5,
        scores_repo_module=repo,
    )

    assert [(entry.user_id, entry.score) for entry in entries] == [(22, 11), (33, 7)]
    assert repo.calls == [("top_scores", 123, 5)]


def test_get_active_leaderboard_maps_aggregated_deltas_to_entries():
    repo = FakeTransactionsRepo(
        [
            {"_id": 22, "delta_score": 9},
            {"_id": 44, "delta_score": -2},
        ]
    )
    now = datetime(2026, 3, 8, 12, 0, tzinfo=timezone.utc)

    entries = get_active_leaderboard(
        guild_id=123,
        days=14,
        limit=5,
        now=now,
        transactions_repo_module=repo,
    )

    assert [(entry.user_id, entry.score) for entry in entries] == [(22, 9), (44, -2)]
    assert repo.calls == [
        (
            "aggregate_target_deltas_since",
            123,
            datetime(2026, 2, 22, 12, 0, tzinfo=timezone.utc),
            5,
        )
    ]


def test_get_active_leaderboard_rejects_non_positive_days():
    repo = FakeTransactionsRepo([])

    with pytest.raises(ValueError, match="at least 1"):
        get_active_leaderboard(
            guild_id=123,
            days=0,
            transactions_repo_module=repo,
        )
