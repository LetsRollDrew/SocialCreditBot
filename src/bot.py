###########################################################
# File: bot.py
#
# Description: Discord bot entry setup and minimal command sync.
###########################################################

from __future__ import annotations

import asyncio

from dotenv import load_dotenv

import discord
from discord import app_commands
from discord.ext import commands

from src.config import settings
from src.db.indexes import ensure_indexes_on_startup


load_dotenv()

EXTENSIONS = ("src.cogs.credit_cog",)

TOKEN = settings.discord_token()

intents = discord.Intents.default()
intents.message_content = True

DEV_GUILD_ID = settings.dev_guild_id()


class SocialCreditBot(commands.Bot):
    async def setup_hook(self) -> None:
        if settings.app_env() == "development":
            try:
                ensure_indexes_on_startup()
            except Exception as exc:
                print(f"Index init failed: {exc}")

        await self._load_extensions()
        await self._sync_app_commands()

    async def _load_extensions(self) -> None:
        for extension in EXTENSIONS:
            await self.load_extension(extension)
            print(f"[LOAD] Loaded extension {extension}")

    async def _sync_app_commands(self) -> None:
        if DEV_GUILD_ID and settings.app_env() != "production":
            guild = discord.Object(id=DEV_GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            print(
                f"[SYNC] Synced {len(synced)} command(s) to dev guild {DEV_GUILD_ID}"
            )
            return

        synced = await self.tree.sync()
        print(f"[SYNC] Synced {len(synced)} global command(s).")


bot = SocialCreditBot(command_prefix="!", intents=intents)


@bot.tree.command(name="ping", description="Check if the bot is alive")
async def ping(interaction: discord.Interaction) -> None:
    await interaction.response.send_message("Pong.", ephemeral=True)


@bot.event
async def on_ready() -> None:
    print(f"{bot.user} is online.")


@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction, error: Exception
) -> None:
    if isinstance(error, app_commands.CheckFailure):
        return
    print(f"[ERROR] Unhandled command error: {error}")


async def setup_bot() -> None:
    if not TOKEN:
        raise RuntimeError("DISCORD_TOKEN not set in environment variables")
    await bot.start(TOKEN)


if __name__ == "__main__":
    try:
        asyncio.run(setup_bot())
    except KeyboardInterrupt:
        print("\nSocialCreditBot shutting down")
