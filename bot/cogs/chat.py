from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

LOG = logging.getLogger("ai-db-normalizer")


class ChatCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(
        name="ping", description="Health check: bot responds with pong."
    )
    async def ping(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message("pong", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ChatCog(bot))
    LOG.info("ChatCog loaded")
