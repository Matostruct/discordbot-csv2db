from __future__ import annotations

import io
import logging
from dataclasses import dataclass

import discord

from bot.context import ChannelContext
from bot.services.csv_service import parse_csv_preview, preview_to_prompt_block
from bot.services.openai_service import SchemaResult, generate_schema_and_sql

LOG = logging.getLogger("ai-db-normalizer")

_DISCORD_EMBED_FIELD_VALUE_MAX = 1024
_CODEBLOCK_WRAP_LEN = len("```\n") + len("\n```")
_CODEBLOCK_INNER_MAX = _DISCORD_EMBED_FIELD_VALUE_MAX - _CODEBLOCK_WRAP_LEN


@dataclass(frozen=True)
class CsvLimits:
    max_bytes: int = 25 * 1024 * 1024


def _truncate(text: str, *, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


async def handle_csv_upload(
    *,
    message: discord.Message,
    ctx: ChannelContext,
    csv_preview_rows: int,
    openai_model: str,
) -> None:
    if not message.attachments:
        return

    attachment = message.attachments[0]
    filename = (attachment.filename or "").lower()
    if not filename.endswith(".csv"):
        await message.reply("Only `.csv` files are supported.")
        return

    limits = CsvLimits()
    if attachment.size is not None and attachment.size > limits.max_bytes:
        await message.reply("CSV too large (max 25MB).")
        return

    status = await message.reply("Processing CSV…")

    try:
        data = await attachment.read()
        preview = parse_csv_preview(data=data, max_preview_rows=csv_preview_rows)
        ctx.csv_preview = preview

        embed = discord.Embed(
            title="CSV loaded",
            description=f"Rows: {preview.row_count} | Columns: {len(preview.columns)}",
            color=discord.Color.green(),
        )

        types_lines = [f"- {c}: {preview.inferred_types.get(c, 'string')}" for c in preview.columns]
        embed.add_field(
            name="Inferred types",
            value=_truncate("\n".join(types_lines), max_len=1000) or "(none)",
            inline=False,
        )

        preview_inner = _truncate(preview.sample_table, max_len=_CODEBLOCK_INNER_MAX)
        embed.add_field(
            name="Preview",
            value=f"```\n{preview_inner}\n```",
            inline=False,
        )

        await status.edit(content="", embed=embed)

    except Exception:
        LOG.exception("Failed to process CSV upload")
        await status.edit(content="Failed to process CSV. Please check delimiter/format.")
        return

    # Generate schema right away.
    await message.reply("Generating schema + SQL…")

    try:
        prompt_block = preview_to_prompt_block(ctx.csv_preview)

        # OpenAI SDK call is sync; offload to a thread executor.
        loop = message.guild._state.loop if message.guild else None
        if loop is None:
            import asyncio

            loop = asyncio.get_running_loop()

        result: SchemaResult = await loop.run_in_executor(
            None,
            lambda: generate_schema_and_sql(
                csv_preview_block=prompt_block,
                user_requirements="Generate a good normalized schema.",
                model=openai_model,
            ),
        )

        ctx.last_mermaid = result.mermaid_er
        ctx.last_sql = result.sql_ddl

        mermaid_bytes = io.BytesIO((result.mermaid_er + "\n").encode("utf-8"))
        sql_bytes = io.BytesIO((result.sql_ddl + "\n").encode("utf-8"))

        files = [
            discord.File(fp=mermaid_bytes, filename="schema.mmd"),
            discord.File(fp=sql_bytes, filename="schema.sql"),
        ]

        await message.reply(content="Here are the generated files:", files=files)

    except ValueError as exc:
        # includes missing OPENAI_API_KEY or missing code blocks
        await message.reply(f"Schema generation failed: {exc}")
    except Exception:
        LOG.exception("Schema generation failed")
        await message.reply("Schema generation failed (unexpected error).")
