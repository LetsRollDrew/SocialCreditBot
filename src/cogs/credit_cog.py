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
from src.db.repositories import allowance_repo, scores_repo
from src.services import CreditServiceError, InsufficientAllowanceError, apply_credit_action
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
        verb = "Granted" if result.direction == "give" else "Revoked"
        preposition = "to" if result.direction == "give" else "from"
        lines = [
            f"{verb} **{result.amount}** credit {preposition} {member.mention}.",
            f"New score: **{result.new_score}**",
            f"Remaining today: **{result.remaining_allowance}**",
        ]
        if reason:
            lines.append(f"Reason: {reason}")
        return "\n".join(lines)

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

        await safe_send(
            interaction,
            content=self._action_message(result=result, member=member, reason=reason),
            ephemeral=True,
        )

    @credit.command(name="give", description="Award social credit to another member.")
    @app_commands.describe(
        user="Member receiving the credit.",
        amount="How much credit to award.",
        reason="Optional reason for the audit log.",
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
        reason="Optional reason for the audit log.",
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

    @credit.command(name="score", description="View a member's current social credit.")
    @app_commands.describe(user="Member whose score you want to view.")
    async def score(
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
        except Exception as exc:
            print(f"[ERROR] Failed to fetch score: {exc}")
            await safe_send(
                interaction,
                content="Couldn't load that score right now.",
                ephemeral=True,
            )
            return

        await safe_send(
            interaction,
            content=f"{member.mention} currently has **{score_value}** social credit.",
            ephemeral=True,
        )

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
                f"remaining for today (`{day_context.day_key}`).\n"
                f"Next reset: <t:{reset_unix}:F> (<t:{reset_unix}:R>)\n"
                f"Reset timezone: `{day_context.tz_name}`"
            ),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CreditCog(bot))
