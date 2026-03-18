from __future__ import annotations

import asyncio

import discord

from src.services.role_service import select_best_threshold, sync_member_threshold_role


class FakeRole:
    def __init__(self, role_id: int, name: str):
        self.id = role_id
        self.name = name
        self.mention = f"<@&{role_id}>"


class FakeGuild:
    def __init__(self, roles: list[FakeRole]):
        self._roles = {role.id: role for role in roles}

    def get_role(self, role_id: int):
        return self._roles.get(role_id)


class FakeMember:
    def __init__(self, *, guild: FakeGuild, roles: list[FakeRole]):
        self.guild = guild
        self.roles = list(roles)
        self.add_calls: list[list[int]] = []
        self.remove_calls: list[list[int]] = []
        self.raise_on_add = False
        self.raise_on_remove = False

    async def add_roles(self, *roles, reason=None):
        if self.raise_on_add:
            raise discord.DiscordException("missing permissions")
        role_ids = [int(role.id) for role in roles]
        self.add_calls.append(role_ids)
        for role in roles:
            if role not in self.roles:
                self.roles.append(role)

    async def remove_roles(self, *roles, reason=None):
        if self.raise_on_remove:
            raise discord.DiscordException("missing permissions")
        role_ids = [int(role.id) for role in roles]
        self.remove_calls.append(role_ids)
        remove_ids = set(role_ids)
        self.roles = [role for role in self.roles if int(role.id) not in remove_ids]


class FakeConfigRepo:
    def __init__(self, thresholds):
        self.thresholds = thresholds
        self.calls: list[int] = []

    def get_thresholds(self, *, guild_id: int, db=None):
        self.calls.append(guild_id)
        return list(self.thresholds)


def test_select_best_threshold_chooses_highest_matching_min_score():
    threshold = select_best_threshold(
        score=15,
        thresholds=[
            {"min_score": 0, "role_id": 1},
            {"min_score": 10, "role_id": 2},
            {"min_score": 20, "role_id": 3},
        ],
    )

    assert threshold is not None
    assert threshold.role_id == 2
    assert threshold.min_score == 10


def test_sync_member_threshold_role_adds_best_role_and_removes_old_roles():
    bronze = FakeRole(1, "Bronze")
    silver = FakeRole(2, "Silver")
    gold = FakeRole(3, "Gold")
    guild = FakeGuild([bronze, silver, gold])
    member = FakeMember(guild=guild, roles=[bronze])
    config_repo = FakeConfigRepo(
        [
            {"min_score": 0, "role_id": 1},
            {"min_score": 10, "role_id": 2},
            {"min_score": 20, "role_id": 3},
        ]
    )

    result = asyncio.run(
        sync_member_threshold_role(
            member,
            guild_id=123,
            score=12,
            config_repo_module=config_repo,
        )
    )

    assert result.target_role_id == 2
    assert result.added_role_id == 2
    assert result.removed_role_ids == (1,)
    assert member.remove_calls == [[1]]
    assert member.add_calls == [[2]]
    assert {role.id for role in member.roles} == {2}
    assert config_repo.calls == [123]


def test_sync_member_threshold_role_logs_permission_errors_without_raising():
    bronze = FakeRole(1, "Bronze")
    gold = FakeRole(3, "Gold")
    guild = FakeGuild([bronze, gold])
    member = FakeMember(guild=guild, roles=[bronze])
    member.raise_on_remove = True
    member.raise_on_add = True
    config_repo = FakeConfigRepo(
        [
            {"min_score": 0, "role_id": 1},
            {"min_score": 20, "role_id": 3},
        ]
    )

    result = asyncio.run(
        sync_member_threshold_role(
            member,
            guild_id=123,
            score=25,
            config_repo_module=config_repo,
        )
    )

    assert result.target_role_id == 3
    assert result.added_role_id is None
    assert result.error_message == "missing permissions"
