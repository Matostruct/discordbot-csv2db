from __future__ import annotations

from datetime import datetime
import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.context import ChannelContext
from bot.handlers import handle_csv_upload

LOG = logging.getLogger("ai-db-normalizer")


class ChatCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._contexts: dict[int, ChannelContext] = {}
        self._settings = getattr(bot, "settings", None)

    @app_commands.command(
        name="ping", description="Health check: bot responds with pong."
    )
    async def ping(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message("pong", ephemeral=True)

    @app_commands.command(
        name="newchat", description="Create a new chat channel for a CSV-to-schema session."
    )
    async def newchat(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "This command only works in servers (not DMs).", ephemeral=True
            )
            return

        now = datetime.now()
        channel_name = f"chat-{now:%Y-%m-%d-%H-%M}"

        channel = await guild.create_text_channel(
            name=channel_name,
            topic="AI DB Normalizer session (upload a CSV)",
        )

        self._contexts[channel.id] = ChannelContext()

        await channel.send(
            "Upload a CSV in this channel to generate a Mermaid ER diagram + SQL DDL."
        )
        await interaction.response.send_message(
            f"Created {channel.mention}", ephemeral=True
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author == self.bot.user:
            return
        if not isinstance(message.channel, discord.TextChannel):
            return
        if not message.channel.name.startswith("chat-"):
            return

        if not message.attachments:
            return

        ctx = self._contexts.setdefault(message.channel.id, ChannelContext())
        await handle_csv_upload(
            message=message,
            ctx=ctx,
            csv_preview_rows=getattr(self._settings, "csv_preview_rows", 20),
            openai_model=getattr(self._settings, "openai_model", "gpt-5.2"),
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ChatCog(bot))
    LOG.info("ChatCog loaded")
