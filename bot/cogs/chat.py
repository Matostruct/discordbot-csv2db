"""Discord cog for chat session management."""

from __future__ import annotations

import logging
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands

from bot.context import ChannelContext
from bot.handlers import handle_csv_upload, handle_user_message
from bot.services.csv_service import parse_csv_preview

LOG = logging.getLogger("ai-db-normalizer")


class ChatCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._contexts: dict[int, ChannelContext] = {}
        self._settings = getattr(bot, "settings", None)

    async def _recover_session(self, channel: discord.TextChannel, ctx: ChannelContext) -> None:
        """Recover session state from channel history."""
        try:
            async for msg in channel.history(limit=100, oldest_first=False):
                if msg.author != self.bot.user:
                    for att in msg.attachments:
                        if att.filename and att.filename.lower().endswith(".csv"):
                            if ctx.csv_bytes is None:
                                data = await att.read()
                                ctx.csv_bytes = data
                                ctx.csv_filename = att.filename
                                ctx.csv_preview = parse_csv_preview(
                                    data=data,
                                    max_preview_rows=getattr(
                                        self._settings, "csv_preview_rows", 20
                                    ),
                                )
                                LOG.info("Recovered CSV: %s", att.filename)
                            break
                else:
                    for att in msg.attachments:
                        fname = att.filename or ""
                        if fname == "schema.mmd" and ctx.last_mermaid is None:
                            data = await att.read()
                            ctx.last_mermaid = data.decode("utf-8").strip()
                            LOG.info("Recovered Mermaid from schema.mmd")
                        elif fname == "schema.sql" and ctx.last_sql is None:
                            data = await att.read()
                            ctx.last_sql = data.decode("utf-8").strip()
                            LOG.info("Recovered SQL from schema.sql")

                if ctx.csv_bytes and ctx.last_mermaid:
                    break
        except Exception:
            LOG.exception("Session recovery failed")

    @app_commands.command(
        name="newchat",
        description="Create a new channel for a CSV-to-schema session.",
    )
    async def newchat(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "This command only works in servers.", ephemeral=True
            )
            return

        now = datetime.now()
        channel_name = f"chat-{now:%Y-%m-%d-%H-%M}"

        channel = await guild.create_text_channel(
            name=channel_name,
            topic="AI DB Normalizer session",
        )

        self._contexts[channel.id] = ChannelContext()

        await channel.send(
            "👋 **Welcome!** Upload a CSV file to start.\n\n"
            "I'll generate an ERD, then you can refine it with natural language "
            "before generating SQL and INSERT statements."
        )
        await interaction.response.send_message(f"Created {channel.mention}", ephemeral=True)

    @app_commands.command(
        name="cleanup",
        description="Delete all chat-* channels created by the bot.",
    )
    @app_commands.default_permissions(manage_channels=True)
    async def cleanup(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "This command only works in servers.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        deleted = 0
        for channel in guild.text_channels:
            if channel.name.startswith("chat-"):
                try:
                    self._contexts.pop(channel.id, None)
                    await channel.delete()
                    deleted += 1
                except discord.Forbidden:
                    pass
                except discord.HTTPException:
                    pass

        await interaction.followup.send(f"Deleted {deleted} chat channel(s).", ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author == self.bot.user:
            return
        if not isinstance(message.channel, discord.TextChannel):
            return
        if not message.channel.name.startswith("chat-"):
            return

        ctx = self._contexts.get(message.channel.id)
        if ctx is None:
            ctx = ChannelContext()
            self._contexts[message.channel.id] = ctx
            await self._recover_session(message.channel, ctx)

        if message.attachments:
            await handle_csv_upload(
                message=message,
                ctx=ctx,
                csv_preview_rows=getattr(self._settings, "csv_preview_rows", 20),
                openai_model=getattr(self._settings, "openai_model", "gpt-4o"),
            )
        else:
            await handle_user_message(
                message=message,
                ctx=ctx,
                openai_model=getattr(self._settings, "openai_model", "gpt-4o"),
            )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ChatCog(bot))
    LOG.info("ChatCog loaded")
