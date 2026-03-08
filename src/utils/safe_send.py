###########################################################
# File: safe_send.py
#
# Description: Safely sends an interaction response whether
# the interaction has already been acknowledged or not
###########################################################

from __future__ import annotations

import discord


async def safe_send(
    interaction: discord.Interaction,
    *,
    ephemeral: bool = False,
    **kwargs,
) -> None:
    try:
        if interaction.response.is_done():
            await interaction.followup.send(ephemeral=ephemeral, **kwargs)
        else:
            await interaction.response.send_message(ephemeral=ephemeral, **kwargs)
    except Exception as exc:
        print(f"[ERROR] safe_send failed: {exc}")
