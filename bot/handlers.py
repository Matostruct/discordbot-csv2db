from __future__ import annotations

import base64
import io
import logging
from dataclasses import dataclass

import aiohttp
import discord

from bot.context import ChannelContext
from bot.services.csv_service import parse_csv_preview, preview_to_prompt_block
from bot.services.openai_service import MermaidResult, generate_mermaid_er

LOG = logging.getLogger("ai-db-normalizer")

_DISCORD_EMBED_FIELD_VALUE_MAX = 1024
_CODEBLOCK_WRAP_LEN = len("```\n") + len("\n```")
_CODEBLOCK_INNER_MAX = _DISCORD_EMBED_FIELD_VALUE_MAX - _CODEBLOCK_WRAP_LEN

_DISCORD_MESSAGE_MAX = 2000


@dataclass(frozen=True)
class CsvLimits:
    max_bytes: int = 25 * 1024 * 1024


def _truncate(text: str, *, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


def _mermaid_codeblock_for_discord(mermaid_er: str) -> str:
    wrapper_prefix = "```mermaid\n"
    wrapper_suffix = "\n```"
    max_inner = _DISCORD_MESSAGE_MAX - len(wrapper_prefix) - len(wrapper_suffix)
    return f"{wrapper_prefix}{_truncate(mermaid_er, max_len=max_inner)}{wrapper_suffix}"


async def _try_render_mermaid_png(mermaid_er: str) -> bytes | None:
    # mermaid.ink renders Mermaid diagrams as images. No key required.
    # URL uses URL-safe base64 without padding.
    payload = base64.urlsafe_b64encode(mermaid_er.encode("utf-8")).decode("ascii").rstrip("=")
    url = f"https://mermaid.ink/img/{payload}"

    timeout = aiohttp.ClientTimeout(total=15)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return None
                return await resp.read()
    except Exception:
        LOG.info("Mermaid render failed", exc_info=True)
        return None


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

    # Generate ERD first. SQL is generated only on explicit request.
    await message.reply("Generating ER diagram (ERD)…")

    try:
        prompt_block = preview_to_prompt_block(ctx.csv_preview)

        # OpenAI SDK call is sync; offload to a thread executor.
        loop = message.guild._state.loop if message.guild else None
        if loop is None:
            import asyncio

            loop = asyncio.get_running_loop()

        result: MermaidResult = await loop.run_in_executor(
            None,
            lambda: generate_mermaid_er(
                csv_preview_block=prompt_block,
                user_requirements="Generate a good normalized schema.",
                model=openai_model,
            ),
        )

        ctx.last_mermaid = result.mermaid_er

        # Send a readable preview (no download needed) + the .mmd file.
        await message.reply(content=_mermaid_codeblock_for_discord(result.mermaid_er))

        mermaid_bytes = io.BytesIO((result.mermaid_er + "\n").encode("utf-8"))
        files: list[discord.File] = [discord.File(fp=mermaid_bytes, filename="schema.mmd")]

        png = await _try_render_mermaid_png(result.mermaid_er)
        if png:
            files.append(discord.File(fp=io.BytesIO(png), filename="erd.png"))

        await message.reply(
            content="ERD generated. If it looks good, run `/gensql` to generate SQL.",
            files=files,
        )

    except ValueError as exc:
        # includes missing OPENAI_API_KEY or missing code blocks
        await message.reply(f"Schema generation failed: {exc}")
    except Exception:
        LOG.exception("Schema generation failed")
        await message.reply("Schema generation failed (unexpected error).")
