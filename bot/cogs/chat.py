from __future__ import annotations

from datetime import datetime
import io
import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.context import ChannelContext
from bot.handlers import handle_csv_upload, handle_user_message
from bot.services.csv_service import preview_to_prompt_block
from bot.services.openai_service import generate_sql_ddl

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
            "Upload a CSV in this channel to generate an ERD first (Mermaid). "
            "If you like it, run `/gensql` to generate SQL."
        )
        await interaction.response.send_message(
            f"Created {channel.mention}", ephemeral=True
        )

    @app_commands.command(
        name="gensql",
        description="Generate SQL DDL for the last uploaded CSV (only after you approve the ERD).",
    )
    async def gensql(self, interaction: discord.Interaction) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("Run this in a server text channel.", ephemeral=True)
            return
        if not interaction.channel.name.startswith("chat-"):
            await interaction.response.send_message(
                "Run this inside a `chat-*` channel.",
                ephemeral=True,
            )
            return

        ctx = self._contexts.get(interaction.channel.id)
        if not ctx or not ctx.csv_preview or not ctx.last_mermaid:
            await interaction.response.send_message(
                "Upload a CSV first so I can generate an ERD.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message("Generating SQL DDL…")

        try:
            prompt_block = preview_to_prompt_block(ctx.csv_preview)
            loop = interaction.client.loop
            result = await loop.run_in_executor(
                None,
                lambda: generate_sql_ddl(
                    csv_preview_block=prompt_block,
                    approved_mermaid_er=ctx.last_mermaid or "",
                    user_requirements="Generate SQL DDL for the approved schema.",
                    model=getattr(self._settings, "openai_model", "gpt-5.2"),
                ),
            )

            ctx.last_sql = result.sql_ddl

            sql_bytes = io.BytesIO((result.sql_ddl + "\n").encode("utf-8"))
            await interaction.followup.send(
                content="Here is the SQL DDL:",
                file=discord.File(fp=sql_bytes, filename="schema.sql"),
            )

        except ValueError as exc:
            await interaction.followup.send(f"SQL generation failed: {exc}")
        except Exception:
            LOG.exception("SQL generation failed")
            await interaction.followup.send("SQL generation failed (unexpected error).")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author == self.bot.user:
            return
        if not isinstance(message.channel, discord.TextChannel):
            return
        if not message.channel.name.startswith("chat-"):
            return

        ctx = self._contexts.setdefault(message.channel.id, ChannelContext())
        if message.attachments:
            await handle_csv_upload(
                message=message,
                ctx=ctx,
                csv_preview_rows=getattr(self._settings, "csv_preview_rows", 20),
                openai_model=getattr(self._settings, "openai_model", "gpt-5.2"),
            )
        else:
            await handle_user_message(
                message=message,
                ctx=ctx,
                openai_model=getattr(self._settings, "openai_model", "gpt-5.2"),
            )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ChatCog(bot))
    LOG.info("ChatCog loaded")
