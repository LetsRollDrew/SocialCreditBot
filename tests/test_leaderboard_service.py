from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.services.leaderboard_service import (
    get_active_leaderboard,
    get_all_time_leaderboard,
    get_season_leaderboard,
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


class FakeSeasonSnapshotsRepo:
    def __init__(self, rows: list[dict], latest_season_id: str | None = None):
        self.rows = rows
        self.latest_season_id_value = latest_season_id
        self.calls: list[tuple] = []

    def latest_snapshot_season_id(self, *, guild_id: int, db=None) -> str | None:
        self.calls.append(("latest_snapshot_season_id", guild_id))
        return self.latest_season_id_value

    def top_snapshots(
        self,
        *,
        guild_id: int,
        season_id: str,
        limit: int = 10,
        db=None,
    ):
        self.calls.append(("top_snapshots", guild_id, season_id, limit))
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


def test_get_season_leaderboard_uses_latest_finalized_season_by_default():
    repo = FakeSeasonSnapshotsRepo(
        [
            {"user_id": 22, "delta_score": 12},
            {"user_id": 33, "delta_score": 5},
        ],
        latest_season_id="season-beta",
    )

    result = get_season_leaderboard(
        guild_id=123,
        season_snapshots_repo_module=repo,
    )

    assert result.season_id == "season-beta"
    assert [(entry.user_id, entry.score) for entry in result.entries] == [(22, 12), (33, 5)]
    assert repo.calls == [
        ("latest_snapshot_season_id", 123),
        ("top_snapshots", 123, "season-beta", 10),
    ]


def test_get_season_leaderboard_returns_empty_when_no_finalized_season_exists():
    repo = FakeSeasonSnapshotsRepo([], latest_season_id=None)

    result = get_season_leaderboard(
        guild_id=123,
        season_snapshots_repo_module=repo,
    )

    assert result.season_id is None
    assert result.entries == []
    assert repo.calls == [("latest_snapshot_season_id", 123)]
