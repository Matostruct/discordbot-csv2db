"""Message handlers for AI DB Normalizer."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import logging
import re
import zlib
from typing import Literal

import aiohttp
import discord

from bot.context import ChannelContext
from bot.services.csv_service import parse_csv_preview, preview_to_prompt_block
from bot.services.image_service import force_white_background_png
from bot.services.insert_from_csv_service import generate_all_inserts_from_csv
from bot.services.openai_service import (
    MermaidResult,
    SqlResult,
    generate_mermaid_er,
    generate_sql_ddl,
)

LOG = logging.getLogger("ai-db-normalizer")

_CSV_MAX_BYTES = 25 * 1024 * 1024
_MERMAID_CACHE: dict[str, bytes] = {}
_MERMAID_CACHE_MAX = 50

UserIntent = Literal[
    "none",
    "help",
    "regenerate_erd",
    "generate_sql",
    "generate_inserts",
]

_HELP_RE = re.compile(r"\b(help|what can i do|commands|how do i)\b", re.IGNORECASE)
_SQL_RE = re.compile(r"\b(sql|ddl|create table|schema)\b", re.IGNORECASE)
_INSERTS_RE = re.compile(
    r"\b(insert|inserts|data|populate|yes|ok|sure|go ahead)\b",
    re.IGNORECASE,
)
_APPROVE_RE = re.compile(
    r"\b(looks good|approved?|approve|ship it|go ahead|perfect|great|yes|ok)\b",
    re.IGNORECASE,
)
_REGENERATE_RE = re.compile(
    r"("
    r"\b(regenerate|redo|revise|change|update|modify|improve|different)\b|"
    r"\b(less|more)\s+normaliz\w*|"
    r"\bnormaliz\w*|\bdenormaliz\w*|"
    r"\b(simplif\w*|simpler|complex)\b|"
    r"\b(split|merge|combine|separate)\b|"
    r"\b(flatten|consolidate|expand|refactor)\b|"
    r"\bbreak\s*(it\s*)?down\b|"
    r"\b(fewer|more)\s+tables?"
    r")",
    re.IGNORECASE,
)


def classify_user_intent(text: str, *, ctx: ChannelContext) -> UserIntent:
    """Classify user intent from message text."""
    t = (text or "").strip()
    if not t:
        return "none"

    if _HELP_RE.search(t):
        return "help"

    if _REGENERATE_RE.search(t) and ctx.csv_preview:
        return "regenerate_erd"

    if _SQL_RE.search(t) and ctx.csv_preview and ctx.last_mermaid:
        return "generate_sql"

    if ctx.csv_preview and ctx.last_mermaid and not ctx.last_sql and _APPROVE_RE.search(t):
        return "generate_sql"

    if ctx.last_sql and _INSERTS_RE.search(t):
        return "generate_inserts"

    return "none"


def _mermaid_ink_encode(mermaid_er: str) -> str:
    payload_obj = {"code": mermaid_er, "mermaid": {"theme": "default"}}
    raw = json.dumps(payload_obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    compressor = zlib.compressobj(level=9, wbits=-15)
    compressed = compressor.compress(raw) + compressor.flush()
    return base64.urlsafe_b64encode(compressed).decode("ascii").rstrip("=")


def _looks_like_png(data: bytes) -> bool:
    return data[:8] == b"\x89PNG\r\n\x1a\n"


def _sanitize_mermaid_er(mermaid_er: str) -> str:
    lines = []
    for line in mermaid_er.splitlines():
        line = re.sub(r"\bPK\s+FK\b", "PK", line)
        line = re.sub(r"\bFK\s+PK\b", "PK", line)
        line = re.sub(r'"[^"]*,[^"]*"', '""', line)
        lines.append(line)
    return "\n".join(lines)


async def _try_render_mermaid_png(mermaid_er: str) -> bytes | None:
    """Render Mermaid diagram to PNG via external API, with caching."""
    cache_key = hashlib.md5(mermaid_er.encode(), usedforsecurity=False).hexdigest()
    if cache_key in _MERMAID_CACHE:
        return _MERMAID_CACHE[cache_key]

    timeout = aiohttp.ClientTimeout(total=20, connect=5)
    connector = aiohttp.TCPConnector(limit=10, ttl_dns_cache=300)
    candidates = [mermaid_er, _sanitize_mermaid_er(mermaid_er)]

    try:
        async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
            for candidate in candidates:
                payload = _mermaid_ink_encode(candidate)
                url = f"https://mermaid.ink/img/{payload}?type=png&theme=default&bgColor=FFFFFF"

                try:
                    async with session.get(url) as resp:
                        if resp.status == 200:
                            data = await resp.read()
                            if _looks_like_png(data):
                                result = force_white_background_png(data)
                                if len(_MERMAID_CACHE) >= _MERMAID_CACHE_MAX:
                                    _MERMAID_CACHE.pop(next(iter(_MERMAID_CACHE)))
                                _MERMAID_CACHE[cache_key] = result
                                return result
                except Exception:
                    LOG.debug("mermaid.ink render failed, trying fallback")

                try:
                    async with session.post(
                        "https://kroki.io/mermaid/png?background=white",
                        data=candidate.encode("utf-8"),
                        headers={"Content-Type": "text/plain; charset=utf-8"},
                    ) as resp:
                        if resp.status == 200:
                            data = await resp.read()
                            if _looks_like_png(data):
                                result = force_white_background_png(data)
                                if len(_MERMAID_CACHE) >= _MERMAID_CACHE_MAX:
                                    _MERMAID_CACHE.pop(next(iter(_MERMAID_CACHE)))
                                _MERMAID_CACHE[cache_key] = result
                                return result
                except Exception:
                    LOG.debug("kroki.io render failed")
    except Exception:
        LOG.info("Mermaid render failed", exc_info=True)

    return None


async def _update_channel_topic(
    channel: discord.abc.Messageable,
    ctx: ChannelContext,
    completion: str,
) -> None:
    if not isinstance(channel, discord.TextChannel):
        return

    parts = []
    if ctx.csv_filename:
        parts.append(f"📄 {ctx.csv_filename}")
    if ctx.csv_preview:
        parts.append(f"📊 {ctx.csv_preview.row_count} rows")
    if ctx.last_mermaid:
        table_count = len(
            re.findall(r"^\s*[A-Za-z_][A-Za-z0-9_]*\s*\{", ctx.last_mermaid, re.MULTILINE)
        )
        parts.append(f"🗂️ {table_count} tables")
    if ctx.last_sql:
        parts.append("✅ DDL")
    parts.append(f"📦 {completion}")

    summary = " | ".join(parts)

    try:
        await channel.edit(topic=summary[:1024])
        LOG.info("Updated channel topic: %s", summary[:80])
    except discord.Forbidden:
        pass
    except discord.HTTPException:
        pass


async def handle_user_message(
    *,
    message: discord.Message,
    ctx: ChannelContext,
    openai_model: str,
) -> None:
    intent = classify_user_intent(message.content, ctx=ctx)

    if intent == "none":
        if ctx.csv_preview and ctx.last_mermaid:
            intent = "regenerate_erd"
        else:
            return

    if intent == "help":
        await message.reply(
            "**How to use:**\n"
            "1. Upload a CSV file\n"
            "2. Review the ERD diagram\n"
            "3. Request changes or say 'generate sql'\n"
            "4. Get your INSERT statements"
        )
        return

    loop = message.guild._state.loop if message.guild else None
    if loop is None:
        loop = asyncio.get_running_loop()

    if intent == "regenerate_erd":
        if not ctx.csv_preview:
            await message.reply("Please upload a CSV file first.")
            return

        await message.reply("🔄 Regenerating ERD with your feedback...")

        try:
            prompt_block = preview_to_prompt_block(ctx.csv_preview)
            erd_result: MermaidResult = await loop.run_in_executor(
                None,
                lambda: generate_mermaid_er(
                    csv_preview_block=prompt_block,
                    user_requirements=message.content,
                    model=openai_model,
                ),
            )
            ctx.last_mermaid = erd_result.mermaid_er
            ctx.last_sql = None

            png = await _try_render_mermaid_png(erd_result.mermaid_er)

            files = [
                discord.File(
                    fp=io.BytesIO((erd_result.mermaid_er + "\n").encode("utf-8")),
                    filename="schema.mmd",
                )
            ]
            if png:
                files.append(discord.File(fp=io.BytesIO(png), filename="erd.png"))

            await message.reply(
                content='ERD updated! Say "generate sql" when ready, or describe more changes.',
                files=files,
            )
        except Exception:
            LOG.exception("ERD regeneration failed")
            await message.reply("❌ Failed to regenerate ERD. Please try again.")
        return

    if intent == "generate_sql":
        if not ctx.csv_preview or not ctx.last_mermaid:
            await message.reply("Please upload a CSV and generate an ERD first.")
            return

        await message.reply("📝 Generating SQL DDL...")

        try:
            prompt_block = preview_to_prompt_block(ctx.csv_preview)
            sql_result: SqlResult = await loop.run_in_executor(
                None,
                lambda: generate_sql_ddl(
                    csv_preview_block=prompt_block,
                    approved_mermaid_er=ctx.last_mermaid or "",
                    user_requirements=message.content,
                    model=openai_model,
                ),
            )
            ctx.last_sql = sql_result.sql_ddl

            await message.reply(
                content=(
                    "✅ SQL DDL generated!\n\n"
                    '**Next:** Say "generate inserts" to create INSERT '
                    "statements for all your CSV data."
                ),
                file=discord.File(
                    fp=io.BytesIO((sql_result.sql_ddl + "\n").encode("utf-8")),
                    filename="schema.sql",
                ),
            )
        except Exception:
            LOG.exception("SQL generation failed")
            await message.reply("❌ Failed to generate SQL. Please try again.")
        return

    if intent == "generate_inserts":
        if not ctx.last_sql:
            await message.reply('Please generate SQL first by saying "generate sql".')
            return
        if not ctx.csv_bytes:
            await message.reply("I need the CSV file to generate inserts. Please re-upload it.")
            return

        await message.reply(
            "⏳ Generating INSERT statements for all CSV rows (this may take a moment)..."
        )

        try:
            generated = await loop.run_in_executor(
                None,
                lambda: generate_all_inserts_from_csv(
                    sql_ddl=ctx.last_sql or "",
                    csv_bytes=ctx.csv_bytes or b"",
                    max_workers=8,
                ),
            )

            sql_content = generated.sql_bytes

            if len(sql_content) > 5_000_000:
                await message.reply(
                    content=(
                        "✅ **Complete!** Here are all your INSERT statements.\n"
                        "File is compressed (gzip). Decompress with:\n"
                        "```\ngzip -d inserts.sql.gz\n```"
                    ),
                    file=discord.File(
                        fp=io.BytesIO(generated.gzip_bytes),
                        filename="inserts.sql.gz",
                    ),
                )
            else:
                await message.reply(
                    content="✅ **Complete!** Here are all your INSERT statements.",
                    file=discord.File(
                        fp=io.BytesIO(sql_content),
                        filename="inserts.sql",
                    ),
                )

            await _update_channel_topic(
                message.channel,
                ctx,
                f"inserts.sql ({ctx.csv_preview.row_count if ctx.csv_preview else '?'} rows)",
            )

        except Exception:
            LOG.exception("Insert generation failed")
            await message.reply("❌ Failed to generate inserts. Please try again.")
        return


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
        await message.reply("Please upload a `.csv` file.")
        return

    if attachment.size is not None and attachment.size > _CSV_MAX_BYTES:
        await message.reply("CSV file too large (max 25MB).")
        return

    status = await message.reply("📥 Processing CSV...")

    try:
        data = await attachment.read()
        ctx.csv_bytes = data
        ctx.csv_filename = attachment.filename
        preview = parse_csv_preview(data=data, max_preview_rows=csv_preview_rows)
        ctx.csv_preview = preview

        embed = discord.Embed(
            title="CSV Loaded",
            description=f"**{preview.row_count}** rows | **{len(preview.columns)}** columns",
            color=discord.Color.green(),
        )

        await status.edit(content="", embed=embed)

    except Exception:
        LOG.exception("Failed to process CSV")
        await status.edit(content="❌ Failed to process CSV. Check the file format.")
        return

    await message.reply("🔄 Generating ER diagram...")

    try:
        prompt_block = preview_to_prompt_block(ctx.csv_preview)

        loop = message.guild._state.loop if message.guild else None
        if loop is None:
            loop = asyncio.get_running_loop()

        erd_result: MermaidResult = await loop.run_in_executor(
            None,
            lambda: generate_mermaid_er(
                csv_preview_block=prompt_block,
                user_requirements="Generate a well-normalized relational schema.",
                model=openai_model,
            ),
        )

        ctx.last_mermaid = erd_result.mermaid_er

        files = [
            discord.File(
                fp=io.BytesIO((erd_result.mermaid_er + "\n").encode("utf-8")),
                filename="schema.mmd",
            )
        ]

        png = await _try_render_mermaid_png(erd_result.mermaid_er)
        if png:
            files.append(discord.File(fp=io.BytesIO(png), filename="erd.png"))

        await message.reply(
            content=(
                "📊 **ERD Generated!**\n\n"
                "Review the diagram above. You can:\n"
                "• Request changes (e.g., 'less normalized', 'merge these tables')\n"
                '• Say "**generate sql**" when you\'re happy with the design'
            ),
            files=files,
        )
    except Exception:
        LOG.exception("ERD generation failed")
        await message.reply(
            "❌ Failed to generate ERD. Please try again or upload a different CSV."
        )
