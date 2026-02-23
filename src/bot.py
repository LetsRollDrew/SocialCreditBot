###########################################################
# File: bot.py
#
# Description: Discord bot entry setup and cog loader
###########################################################

from __future__ import annotations

import asyncio
import os

from dotenv import load_dotenv

import discord
from discord.ext import commands


load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)


@bot.event
async def on_ready() -> None:
    synced = await bot.tree.sync()
    print(f"{bot.user} is online. Synced {len(synced)} command(s)")


async def setup_bot() -> None:
    if not TOKEN:
        raise RuntimeError("DISCORD_TOKEN not set in environment variables")
    await bot.start(TOKEN)


if __name__ == "__main__":
    try:
        asyncio.run(setup_bot())
    except KeyboardInterrupt:
        print("\nSocialCreditBot shutting down")

