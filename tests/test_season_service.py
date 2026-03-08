from __future__ import annotations

from datetime import datetime, timezone

from src.services.season_service import finalize_current_season


class FakeGuildConfigRepo:
    def __init__(self, *, current_season_id: str | None):
        self.current_season_id = current_season_id
        self.calls: list[tuple] = []

    def ensure_current_season_id(
        self,
        *,
        guild_id: int,
        current_season_id: str,
        updated_at=None,
        db=None,
    ) -> str:
        self.calls.append(
            ("ensure_current_season_id", guild_id, current_season_id, updated_at)
        )
        if self.current_season_id is None:
            self.current_season_id = current_season_id
        return self.current_season_id

    def set_current_season_id(
        self,
        *,
        guild_id: int,
        current_season_id: str,
        updated_at=None,
        db=None,
    ) -> None:
        self.calls.append(
            ("set_current_season_id", guild_id, current_season_id, updated_at)
        )
        self.current_season_id = current_season_id


class FakeTransactionsRepo:
    def __init__(self, rows: list[dict]):
        self.rows = rows
        self.calls: list[tuple] = []

    def aggregate_target_deltas_for_season(
        self,
        *,
        guild_id: int,
        season_id: str,
        limit=None,
        db=None,
    ):
        self.calls.append(
            ("aggregate_target_deltas_for_season", guild_id, season_id, limit)
        )
        return list(self.rows)


class FakeSeasonSnapshotsRepo:
    def __init__(self):
        self.calls: list[tuple] = []
        self.items: list[tuple[int, int]] = []

    def replace_snapshots(
        self,
        *,
        guild_id: int,
        season_id: str,
        items,
        finalized_at=None,
        db=None,
    ) -> int:
        items = list(items)
        self.calls.append(("replace_snapshots", guild_id, season_id, items, finalized_at))
        self.items = items
        return len(items)


def test_finalize_current_season_rolls_up_transactions_and_advances_config():
    now = datetime(2026, 3, 8, 12, 0, tzinfo=timezone.utc)
    config_repo = FakeGuildConfigRepo(current_season_id="season-alpha")
    transactions_repo = FakeTransactionsRepo(
        [
            {"_id": 22, "delta_score": 8},
            {"_id": 44, "delta_score": -1},
        ]
    )
    snapshots_repo = FakeSeasonSnapshotsRepo()

    result = finalize_current_season(
        guild_id=123,
        next_season_id="season-beta",
        now=now,
        config_repo_module=config_repo,
        transactions_repo_module=transactions_repo,
        season_snapshots_repo_module=snapshots_repo,
    )

    assert result.closed_season_id == "season-alpha"
    assert result.next_season_id == "season-beta"
    assert result.snapshotted_users == 2
    assert result.finalized_at == now
    assert transactions_repo.calls == [
        ("aggregate_target_deltas_for_season", 123, "season-alpha", None)
    ]
    assert snapshots_repo.items == [(22, 8), (44, -1)]
    assert config_repo.calls == [
        ("ensure_current_season_id", 123, "season-20260308T120000Z", now),
        ("set_current_season_id", 123, "season-beta", now),
    ]


def test_finalize_current_season_auto_generates_next_id_when_not_provided():
    now = datetime(2026, 3, 8, 12, 0, tzinfo=timezone.utc)
    config_repo = FakeGuildConfigRepo(current_season_id="season-20260308T120000Z")
    transactions_repo = FakeTransactionsRepo([])
    snapshots_repo = FakeSeasonSnapshotsRepo()

    result = finalize_current_season(
        guild_id=123,
        now=now,
        config_repo_module=config_repo,
        transactions_repo_module=transactions_repo,
        season_snapshots_repo_module=snapshots_repo,
    )

    assert result.closed_season_id == "season-20260308T120000Z"
    assert result.next_season_id == "season-20260308T120000Z-next"
    assert result.snapshotted_users == 0
