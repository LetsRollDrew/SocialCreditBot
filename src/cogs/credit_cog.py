###############################################################
# File: credit_cog.py
#
# Description: Slash commands for awarding, revoking, and
# viewing social credit.
###############################################################

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from discord import app_commands
from discord.ext import commands

from src.config import settings
from src.db.repositories import allowance_repo, guild_config_repo, scores_repo
from src.services import (
    CreditServiceError,
    InsufficientAllowanceError,
    LeaderboardEntry,
    RoleThreshold,
    SeasonLeaderboardResult,
    apply_credit_action,
    finalize_current_season,
    get_all_time_leaderboard,
    get_season_leaderboard,
    normalize_role_thresholds,
    select_best_threshold,
    sync_member_threshold_role,
)
from src.utils.safe_send import safe_send


@dataclass(frozen=True, slots=True)
class DayContext:
    day_key: str
    next_reset_at: datetime
    tz_name: str


def _int_or_default(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)




class CreditCog(commands.Cog):
    credit = app_commands.Group(
        name="credit",
        description="Award, revoke, and check social credit.",
        guild_only=True,
    )
    season = app_commands.Group(
        name="season",
        description="Manage social credit seasons.",
        parent=credit,
        guild_only=True,
    )
    ranks = app_commands.Group(
        name="ranks",
        description="Manage score rank roles.",
        parent=credit,
        guild_only=True,
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        print("CreditCog loaded.")

    @staticmethod
    def _reset_zone() -> ZoneInfo:
        tz_name = settings.reset_tz()
        try:
            return ZoneInfo(tz_name)
        except ZoneInfoNotFoundError as exc:
            raise RuntimeError(f"Invalid RESET_TZ configured: {tz_name}") from exc

    @classmethod
    def _day_context(cls, *, now: datetime | None = None) -> DayContext:
        utc_now = now or datetime.now(timezone.utc)
        zone = cls._reset_zone()
        local_now = utc_now.astimezone(zone)
        next_reset_local = datetime.combine(
            local_now.date() + timedelta(days=1),
            time.min,
            tzinfo=zone,
        )
        return DayContext(
            day_key=local_now.date().isoformat(),
            next_reset_at=next_reset_local.astimezone(timezone.utc),
            tz_name=settings.reset_tz(),
        )

    @staticmethod
    async def _fetch_score(*, guild_id: int, user_id: int) -> int:
        score_doc = await asyncio.to_thread(
            scores_repo.get_score_doc,
            guild_id=guild_id,
            user_id=user_id,
        )
        if score_doc is None:
            return 0
        return _int_or_default(score_doc.get("score"), 0)

    @staticmethod
    async def _ensure_daily_allowance(*, guild_id: int, user_id: int, day_key: str) -> int:
        allowance_doc, _created = await asyncio.to_thread(
            allowance_repo.ensure_allowance,
            guild_id=guild_id,
            user_id=user_id,
            day_key=day_key,
            remaining=settings.daily_allowance_default(),
        )
        return _int_or_default(
            allowance_doc.get("remaining"),
            settings.daily_allowance_default(),
        )

    @staticmethod
    def _action_message(
        *,
        result,
        member: discord.Member,
        reason: str | None,
    ) -> str:
        verb = "Raised" if result.direction == "give" else "Lowered"
        lines = [
            f"{verb} {member.display_name}'s Social Credit by **{result.amount}**.",
            f"New score: **{result.new_score}**",
            f"Remaining today: **{result.remaining_allowance}**",
        ]
        if reason:
            lines.append(f"Reason: {reason}")
        return "\n".join(lines)

    @staticmethod
    def _format_threshold_label(
        *,
        guild: discord.Guild,
        threshold: RoleThreshold,
    ) -> str:
        role = guild.get_role(threshold.role_id)
        if role is None:
            role_label = f"Deleted role `{threshold.role_id}`"
        else:
            role_label = role.mention
        return f"`{threshold.min_score:+d}`: {role_label}"

    @staticmethod
    async def _load_thresholds(*, guild_id: int) -> list[RoleThreshold]:
        raw = await asyncio.to_thread(
            guild_config_repo.get_thresholds,
            guild_id=guild_id,
        )
        return normalize_role_thresholds(raw)

    @staticmethod
    async def _upsert_threshold(
        *,
        guild_id: int,
        min_score: int,
        role_id: int,
    ) -> list[RoleThreshold]:
        raw = await asyncio.to_thread(
            guild_config_repo.upsert_threshold,
            guild_id=guild_id,
            min_score=min_score,
            role_id=role_id,
        )
        return normalize_role_thresholds(raw)

    @staticmethod
    async def _remove_threshold(*, guild_id: int, role_id: int) -> bool:
        return await asyncio.to_thread(
            guild_config_repo.remove_threshold,
            guild_id=guild_id,
            role_id=role_id,
        )

    @staticmethod
    async def _require_admin(interaction: discord.Interaction) -> bool:
        user = interaction.user
        if not isinstance(user, discord.Member):
            await safe_send(
                interaction,
                content="You need a manager role or Manage Server permission to use that command.",
                ephemeral=True,
            )
            return False
        if user.guild_permissions.manage_guild:
            return True
        user_role_ids = {role.id for role in user.roles}
        env_ids = settings.manager_role_ids()
        if env_ids and (user_role_ids & env_ids):
            return True
        guild = interaction.guild
        if guild is not None:
            guild_ids = await asyncio.to_thread(
                guild_config_repo.get_manager_role_ids,
                guild_id=guild.id,
            )
            if guild_ids and (user_role_ids & set(guild_ids)):
                return True
        await safe_send(
            interaction,
            content="You need a manager role or Manage Server permission to use that command.",
            ephemeral=True,
        )
        return False

    async def _sync_threshold_role_for_member(
        self,
        *,
        guild_id: int,
        member: discord.Member,
        score: int,
    ) -> None:
        try:
            await sync_member_threshold_role(
                member,
                guild_id=guild_id,
                score=score,
            )
        except Exception as exc:
            print(f"[ERROR] Failed to sync threshold roles: {exc}")

    async def _resolve_member_name(
        self,
        guild: discord.Guild,
        user_id: int,
        *,
        cache: dict[int, discord.Member | None],
    ) -> str:
        if user_id in cache:
            cached = cache[user_id]
            if cached is None:
                return f"User {user_id}"
            return cached.display_name

        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except (discord.Forbidden, discord.HTTPException, discord.NotFound):
                cache[user_id] = None
                return f"User {user_id}"

        cache[user_id] = member
        return member.display_name

    async def _build_display_entries(
        self,
        guild: discord.Guild,
        entries: list[LeaderboardEntry],
        *,
        signed: bool = False,
        cache: dict[int, discord.Member | None],
    ) -> list[dict[str, str]]:
        result: list[dict[str, str]] = []
        for entry in entries:
            name = await self._resolve_member_name(
                guild, entry.user_id, cache=cache
            )
            value = (
                f"{entry.score:+d} credit" if signed else f"{entry.score} credit"
            )
            result.append({"name": name, "value": value})
        return result

    async def _apply_credit_change(
        self,
        interaction: discord.Interaction,
        *,
        direction: str,
        member: discord.Member,
        amount: int,
        reason: str | None,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await safe_send(
                interaction,
                content="This command can only be used in a server.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)

        try:
            day_context = self._day_context()
            result = await asyncio.to_thread(
                apply_credit_action,
                guild_id=guild.id,
                actor_user_id=interaction.user.id,
                target_user_id=member.id,
                direction=direction,
                amount=amount,
                day_key=day_context.day_key,
                reason=reason,
                metadata={
                    "channel_id": interaction.channel_id,
                    "command": f"credit.{direction}",
                },
            )
        except InsufficientAllowanceError as exc:
            await safe_send(interaction, content=str(exc), ephemeral=True)
            return
        except ValueError as exc:
            await safe_send(interaction, content=str(exc), ephemeral=True)
            return
        except CreditServiceError as exc:
            print(f"[ERROR] Credit service failed: {exc}")
            await safe_send(
                interaction,
                content="Credit action failed because rollback did not complete cleanly.",
                ephemeral=True,
            )
            return
        except RuntimeError as exc:
            print(f"[ERROR] Credit command failed: {exc}")
            await safe_send(interaction, content=str(exc), ephemeral=True)
            return
        except Exception as exc:
            print(f"[ERROR] Unexpected credit command failure: {exc}")
            await safe_send(
                interaction,
                content="Something went wrong while processing that credit action.",
                ephemeral=True,
            )
            return

        await self._sync_threshold_role_for_member(
            guild_id=guild.id,
            member=member,
            score=result.new_score,
        )

        await safe_send(
            interaction,
            content=self._action_message(result=result, member=member, reason=reason),
            ephemeral=True,
        )

    @credit.command(name="give", description="Award social credit to another member.")
    @app_commands.describe(
        user="Member receiving the credit.",
        amount="How much credit to award.",
        reason="To reminisce on social behavior",
    )
    async def give(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        amount: int,
        reason: str | None = None,
    ) -> None:
        await self._apply_credit_change(
            interaction,
            direction="give",
            member=user,
            amount=amount,
            reason=reason,
        )

    @credit.command(name="take", description="Revoke social credit from another member.")
    @app_commands.describe(
        user="Member losing the credit.",
        amount="How much credit to revoke.",
        reason="To reminisce on social behavior",
    )
    async def take(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        amount: int,
        reason: str | None = None,
    ) -> None:
        await self._apply_credit_change(
            interaction,
            direction="take",
            member=user,
            amount=amount,
            reason=reason,
        )

    @credit.command(name="score", description="View your own social credit profile.")
    async def score(self, interaction: discord.Interaction) -> None:
        await self.profile(interaction, user=None)

    @credit.command(name="profile", description="View a member's social credit profile.")
    @app_commands.describe(user="Member whose profile you want to view.")
    async def profile(
        self,
        interaction: discord.Interaction,
        user: discord.Member | None = None,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await safe_send(
                interaction,
                content="This command can only be used in a server.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        member = user or interaction.user

        try:
            score_value = await self._fetch_score(guild_id=guild.id, user_id=member.id)
            thresholds = await self._load_thresholds(guild_id=guild.id)
            best = select_best_threshold(score=score_value, thresholds=thresholds)
        except Exception as exc:
            print(f"[ERROR] Failed to load profile: {exc}")
            await safe_send(
                interaction,
                content="Couldn't load that profile right now.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title=f"{member.display_name}'s Social Credit Profile",
            color=discord.Color.gold(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(
            name="Social Credit Score",
            value=f"**{score_value}**",
            inline=True,
        )

        if best is not None:
            role = guild.get_role(best.role_id)
            role_text = role.mention if role else f"Role `{best.role_id}`"
        else:
            role_text = "None"
        embed.add_field(name="Rank", value=role_text, inline=True)

        await safe_send(interaction, embed=embed, ephemeral=True)

    @credit.command(
        name="daily",
        description="View your remaining daily credit allowance and next reset time.",
    )
    async def daily(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            await safe_send(
                interaction,
                content="This command can only be used in a server.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)

        try:
            day_context = self._day_context()
            remaining = await self._ensure_daily_allowance(
                guild_id=guild.id,
                user_id=interaction.user.id,
                day_key=day_context.day_key,
            )
        except RuntimeError as exc:
            print(f"[ERROR] Failed to load daily allowance: {exc}")
            await safe_send(interaction, content=str(exc), ephemeral=True)
            return
        except Exception as exc:
            print(f"[ERROR] Failed to load daily allowance: {exc}")
            await safe_send(
                interaction,
                content="Couldn't load your daily allowance right now.",
                ephemeral=True,
            )
            return

        reset_unix = int(day_context.next_reset_at.timestamp())
        await safe_send(
            interaction,
            content=(
                f"You have **{remaining} / {settings.daily_allowance_default()}** credit "
                f"Next reset: <t:{reset_unix}:F> (<t:{reset_unix}:R>)\n"
            ),
            ephemeral=True,
        )

    @credit.command(
        name="leaderboard",
        description="Show the social credit leaderboard.",
    )
    async def leaderboard(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            await safe_send(
                interaction,
                content="This command can only be used in a server.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)

        try:
            all_time_entries = await asyncio.to_thread(
                get_all_time_leaderboard, guild_id=guild.id
            )
            season_result: SeasonLeaderboardResult = await asyncio.to_thread(
                get_season_leaderboard, guild_id=guild.id
            )
        except Exception as exc:
            print(f"[ERROR] Failed to load leaderboard: {exc}")
            await safe_send(
                interaction,
                content="Couldn't load the leaderboard right now.",
                ephemeral=True,
            )
            return

        member_cache: dict[int, discord.Member | None] = {}
        season_label = (
            f"Top 10 members from season `{season_result.season_id}`."
            if season_result.season_id
            else "No active season data yet."
        )

        datasets = {
            "all-time": {
                "label": "Top 10 members by current social credit score.",
                "entries": await self._build_display_entries(
                    guild, all_time_entries, cache=member_cache
                ),
                "select_label": "All Time",
            },
            "season": {
                "label": season_label,
                "entries": await self._build_display_entries(
                    guild, season_result.entries, signed=True, cache=member_cache
                ),
                "select_label": "Active Season",
            },
        }

        view = CreditLeaderboardView(
            datasets,
            initial_key="all-time",
            requester=interaction.user,
            title="Social Credit Leaderboard",
            thumbnail_url=guild.icon.url if guild.icon else None,
        )
        embed = view.build_embed()
        await safe_send(interaction, embed=embed, view=view, ephemeral=True)

    @ranks.command(
        name="add",
        description="Add or update a score rank role.",
    )
    @app_commands.describe(
        min_score="Minimum score required for the rank.",
        role="Role to assign when the rank is reached.",
    )
    async def ranks_add(
        self,
        interaction: discord.Interaction,
        min_score: int,
        role: discord.Role,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await safe_send(
                interaction,
                content="This command can only be used in a server.",
                ephemeral=True,
            )
            return

        if not await self._require_admin(interaction):
            return

        await interaction.response.defer(ephemeral=True)

        try:
            thresholds = await self._upsert_threshold(
                guild_id=guild.id,
                min_score=min_score,
                role_id=role.id,
            )
        except Exception as exc:
            print(f"[ERROR] Failed to save rank: {exc}")
            await safe_send(
                interaction,
                content="Couldn't save that rank right now.",
                ephemeral=True,
            )
            return

        lines = [
            self._format_threshold_label(guild=guild, threshold=threshold)
            for threshold in thresholds
        ]
        await safe_send(
            interaction,
            content=(
                f"Saved rank `{min_score:+d}` for {role.mention}.\n"
                f"Current ranks:\n{chr(10).join(lines)}"
            ),
            ephemeral=True,
        )

    @ranks.command(
        name="remove",
        description="Remove a score rank role.",
    )
    @app_commands.describe(role="Rank role to remove.")
    async def ranks_remove(
        self,
        interaction: discord.Interaction,
        role: discord.Role,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await safe_send(
                interaction,
                content="This command can only be used in a server.",
                ephemeral=True,
            )
            return

        if not await self._require_admin(interaction):
            return

        await interaction.response.defer(ephemeral=True)

        try:
            removed = await self._remove_threshold(
                guild_id=guild.id,
                role_id=role.id,
            )
        except Exception as exc:
            print(f"[ERROR] Failed to remove rank: {exc}")
            await safe_send(
                interaction,
                content="Couldn't remove that rank right now.",
                ephemeral=True,
            )
            return

        if not removed:
            await safe_send(
                interaction,
                content=f"{role.mention} is not configured as a rank role.",
                ephemeral=True,
            )
            return

        await safe_send(
            interaction,
            content=f"Removed rank role {role.mention}.",
            ephemeral=True,
        )

    @ranks.command(
        name="list",
        description="List the configured score rank roles.",
    )
    async def ranks_list(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            await safe_send(
                interaction,
                content="This command can only be used in a server.",
                ephemeral=True,
            )
            return

        if not await self._require_admin(interaction):
            return

        await interaction.response.defer(ephemeral=True)

        try:
            thresholds = await self._load_thresholds(guild_id=guild.id)
        except Exception as exc:
            print(f"[ERROR] Failed to load ranks: {exc}")
            await safe_send(
                interaction,
                content="Couldn't load rank roles right now.",
                ephemeral=True,
            )
            return

        if not thresholds:
            await safe_send(
                interaction,
                content="No rank roles are configured for this server.",
                ephemeral=True,
            )
            return

        lines = [
            self._format_threshold_label(guild=guild, threshold=threshold)
            for threshold in thresholds
        ]
        await safe_send(
            interaction,
            content="Configured ranks:\n" + "\n".join(lines),
            ephemeral=True,
        )

    @season.command(
        name="end",
        description="Snapshot the current season and start a new one.",
    )
    @app_commands.describe(
        next_season_id="Optional id to use for the next active season.",
    )
    async def season_end(
        self,
        interaction: discord.Interaction,
        next_season_id: str | None = None,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await safe_send(
                interaction,
                content="This command can only be used in a server.",
                ephemeral=True,
            )
            return

        if not await self._require_admin(interaction):
            return

        await interaction.response.defer(ephemeral=True)

        try:
            result = await asyncio.to_thread(
                finalize_current_season,
                guild_id=guild.id,
                next_season_id=next_season_id,
            )
        except ValueError as exc:
            await safe_send(interaction, content=str(exc), ephemeral=True)
            return
        except Exception as exc:
            print(f"[ERROR] Failed to finalize season: {exc}")
            await safe_send(
                interaction,
                content="Couldn't finalize the current season right now.",
                ephemeral=True,
            )
            return

        finalized_unix = int(result.finalized_at.timestamp())
        await safe_send(
            interaction,
            content=(
                f"Snapshotted season `{result.closed_season_id}` with "
                f"**{result.snapshotted_users}** snapshot record(s).\n"
                f"New active season: `{result.next_season_id}`\n"
                f"Finalized at: <t:{finalized_unix}:F>"
            ),
            ephemeral=True,
        )


class LeaderboardCategorySelect(discord.ui.Select):
    def __init__(self, parent: "CreditLeaderboardView"):
        options = [
            discord.SelectOption(
                label=data["select_label"],
                value=key,
                default=(key == parent.current_key),
            )
            for key, data in parent.datasets.items()
        ]
        super().__init__(placeholder="Choose a leaderboard", options=options)
        self.parent_view = parent

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.parent_view.requester_id:
            await interaction.response.send_message(
                "Not your leaderboard!", ephemeral=True
            )
            return
        selected = self.values[0]
        self.parent_view.current_key = selected
        for option in self.options:
            option.default = option.value == selected
        await interaction.response.edit_message(
            embed=self.parent_view.build_embed(),
            view=self.parent_view,
        )


class CreditLeaderboardView(discord.ui.View):
    def __init__(
        self,
        datasets: dict[str, dict],
        initial_key: str,
        requester: discord.User | discord.Member,
        *,
        title: str | None = None,
        thumbnail_url: str | None = None,
    ):
        super().__init__(timeout=480)
        self.datasets = datasets
        self.current_key = initial_key
        self.requester_id = requester.id
        self.custom_title = title
        self.thumbnail_url = thumbnail_url
        self.add_item(LeaderboardCategorySelect(self))

    def build_embed(self) -> discord.Embed:
        data = self.datasets[self.current_key]
        embed = discord.Embed(
            title=self.custom_title or "Social Credit Leaderboard",
            description=data["label"],
            color=discord.Color.gold(),
        )
        if self.thumbnail_url:
            embed.set_thumbnail(url=self.thumbnail_url)
        entries = data.get("entries", [])
        if entries:
            lines = []
            for i, entry in enumerate(entries, start=1):
                lines.append(f"**#{i}** {entry['name']} - {entry['value']}")
            embed.add_field(name="\u200b", value="\n".join(lines), inline=False)
        else:
            embed.add_field(
                name="No entries yet",
                value="No social credit data is available for this leaderboard yet.",
                inline=False,
            )
        embed.set_footer(text="Use the selector below to change the leaderboard.")
        return embed

    async def on_timeout(self) -> None:
        self.clear_items()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CreditCog(bot))
