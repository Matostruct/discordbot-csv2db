from __future__ import annotations

import base64
import io
import logging
import re
import zlib
from dataclasses import dataclass
from typing import Literal

import aiohttp
import discord

from bot.context import ChannelContext
from bot.services.csv_service import parse_csv_preview, preview_to_prompt_block
from bot.services.openai_service import (
    InsertsResult,
    InsertGeneratorScriptResult,
    CsvToDbLoaderScriptResult,
    MermaidResult,
    SqlResult,
    generate_insert_statements,
    generate_insert_generator_script,
    generate_csv_to_db_loader_script,
    generate_mermaid_er,
    generate_sql_ddl,
)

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


UserIntent = Literal[
    "none",
    "help",
    "regenerate_erd",
    "generate_sql",
    "generate_inserts",
    "generate_inserts_script",
    "generate_csv_loader_script",
]


_HELP_RE = re.compile(r"\b(help|what can i do|commands|how do i)\b", re.IGNORECASE)
_SQL_RE = re.compile(r"\b(sql|ddl|create table|tables)\b", re.IGNORECASE)
_INSERTS_RE = re.compile(r"\b(insert|inserts|sample data|seed data|populate|fake data|demo data|test data)\b", re.IGNORECASE)
_FULL_DATA_RE = re.compile(r"\b(full data|a lot of data|many rows|big dataset|generator script|script for inserts|generate script|data generator)\b", re.IGNORECASE)
_ALL_ROWS_RE = re.compile(r"\b(all rows|every row|entire csv|whole csv|full csv|load the csv|from the csv)\b", re.IGNORECASE)
_DB_RE = re.compile(r"\b(db|database|sqlite)\b", re.IGNORECASE)
_GEN_DATA_RE = re.compile(r"\b(generate|give|make|create|produce)\b[\s\S]{0,30}\bdata\b", re.IGNORECASE)
_APPROVE_RE = re.compile(
    r"\b(looks good|approved?|approve|ship it|go ahead|generate|create|make)\b",
    re.IGNORECASE,
)
_REGENERATE_RE = re.compile(r"\b(regenerate|redo|revise|change|update|modify|improve)\b", re.IGNORECASE)


def classify_user_intent(text: str, *, ctx: ChannelContext) -> UserIntent:
    t = (text or "").strip()
    if not t:
        return "none"
    if _HELP_RE.search(t):
        return "help"

    # If user asks to regenerate/change, treat as ERD refinement.
    if _REGENERATE_RE.search(t):
        return "regenerate_erd"

    # If user explicitly mentions SQL/DDL, treat as SQL request.
    if _SQL_RE.search(t) and ctx.csv_preview and ctx.last_mermaid:
        return "generate_sql"

    # If user asks for data/inserts, require approved SQL.
    if ctx.last_sql and ctx.csv_preview and _ALL_ROWS_RE.search(t) and _DB_RE.search(t):
        return "generate_csv_loader_script"

    if ctx.last_sql and ctx.csv_preview and _ALL_ROWS_RE.search(t) and _INSERTS_RE.search(t):
        return "generate_csv_loader_script"

    if ctx.last_sql and ctx.csv_preview and _ALL_ROWS_RE.search(t) and _FULL_DATA_RE.search(t):
        return "generate_csv_loader_script"

    if ctx.last_sql and _FULL_DATA_RE.search(t):
        return "generate_inserts_script"

    if _INSERTS_RE.search(t) and ctx.last_sql:
        return "generate_inserts"

    # Generic "generate data" request: default to script-based generation to avoid huge tokens.
    if ctx.last_sql and _GEN_DATA_RE.search(t):
        return "generate_inserts_script"

    # If user just says it looks good/approve, interpret as SQL request
    # only when we have ERD but no SQL yet.
    if ctx.csv_preview and ctx.last_mermaid and not ctx.last_sql and _APPROVE_RE.search(t):
        return "generate_sql"

    return "none"


def _extract_row_budget(text: str, default: int = 120, *, min_rows: int = 10, max_rows: int = 400) -> int:
    """Heuristic: pick a safe max-row budget from a message like 'give me 50 rows'."""
    numbers = [int(n) for n in re.findall(r"\b(\d{1,4})\b", text or "")]
    if not numbers:
        return default
    # Choose the largest mentioned number as the likely row count request.
    requested = max(numbers)
    return max(min_rows, min(max_rows, requested))


def _mermaid_codeblock_for_discord(mermaid_er: str) -> str:
    wrapper_prefix = "```mermaid\n"
    wrapper_suffix = "\n```"
    max_inner = _DISCORD_MESSAGE_MAX - len(wrapper_prefix) - len(wrapper_suffix)
    return f"{wrapper_prefix}{_truncate(mermaid_er, max_len=max_inner)}{wrapper_suffix}"


def _mermaid_ink_encode(mermaid_er: str) -> str:
    """Encode Mermaid source for mermaid.ink.

    mermaid.ink expects raw DEFLATE-compressed bytes, base64url encoded (no padding).
    """

    raw = mermaid_er.encode("utf-8")
    compressor = zlib.compressobj(level=9, wbits=-15)
    compressed = compressor.compress(raw) + compressor.flush()
    return base64.urlsafe_b64encode(compressed).decode("ascii").rstrip("=")


async def _try_render_mermaid_png(mermaid_er: str) -> bytes | None:
    # mermaid.ink renders Mermaid diagrams as images. No key required.
    payload = _mermaid_ink_encode(mermaid_er)
    url = f"https://mermaid.ink/img/{payload}?type=png"

    timeout = aiohttp.ClientTimeout(total=15)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    LOG.info("Mermaid render HTTP %s", resp.status)
                    return None
                return await resp.read()
    except Exception:
        LOG.info("Mermaid render failed", exc_info=True)
        return None


async def handle_user_message(
    *,
    message: discord.Message,
    ctx: ChannelContext,
    openai_model: str,
) -> None:
    intent = classify_user_intent(message.content, ctx=ctx)
    if intent == "none":
        return

    if intent == "help":
        await message.reply(
            "Upload a CSV first. After I send the ERD you can type e.g. "
            "`looks good, generate SQL` or `regenerate with better normalization` (no slash commands needed)."
        )
        return

    # OpenAI SDK call is sync; offload to a thread executor.
    loop = message.guild._state.loop if message.guild else None
    if loop is None:
        import asyncio

        loop = asyncio.get_running_loop()

    if intent == "regenerate_erd":
        if not ctx.csv_preview:
            await message.reply("Upload a CSV first in this channel.")
            return

        prompt_block = preview_to_prompt_block(ctx.csv_preview)

        await message.reply("Regenerating ERD…")
        try:
            result: MermaidResult = await loop.run_in_executor(
                None,
                lambda: generate_mermaid_er(
                    csv_preview_block=prompt_block,
                    user_requirements=message.content,
                    model=openai_model,
                ),
            )
            ctx.last_mermaid = result.mermaid_er
            ctx.last_sql = None

            png = await _try_render_mermaid_png(result.mermaid_er)

            files: list[discord.File] = [
                discord.File(
                    fp=io.BytesIO((result.mermaid_er + "\n").encode("utf-8")),
                    filename="schema.mmd",
                )
            ]
            if png:
                files.append(discord.File(fp=io.BytesIO(png), filename="erd.png"))

            await message.reply(
                content=(
                    "Updated ERD. If it looks good, reply with `generate SQL`."
                    if png
                    else "Updated ERD (image render failed). Reply with `generate SQL` anyway, or re-upload CSV to retry."
                ),
                files=files,
            )
        except ValueError as exc:
            await message.reply(f"ERD generation failed: {exc}")
        except Exception:
            LOG.exception("ERD regeneration failed")
            await message.reply("ERD regeneration failed (unexpected error).")
        return

    if intent == "generate_sql":
        if not ctx.csv_preview:
            await message.reply("Upload a CSV first in this channel.")
            return
        if not ctx.last_mermaid:
            await message.reply("I don't have an ERD yet. Upload a CSV first.")
            return

        prompt_block = preview_to_prompt_block(ctx.csv_preview)

        await message.reply("Generating SQL DDL…")
        try:
            result: SqlResult = await loop.run_in_executor(
                None,
                lambda: generate_sql_ddl(
                    csv_preview_block=prompt_block,
                    approved_mermaid_er=ctx.last_mermaid or "",
                    user_requirements=message.content,
                    model=openai_model,
                ),
            )
            ctx.last_sql = result.sql_ddl
            await message.reply(
                content="Here is the SQL DDL:",
                file=discord.File(
                    fp=io.BytesIO((result.sql_ddl + "\n").encode("utf-8")),
                    filename="schema.sql",
                ),
            )
        except ValueError as exc:
            await message.reply(f"SQL generation failed: {exc}")
        except Exception:
            LOG.exception("SQL generation failed")
            await message.reply("SQL generation failed (unexpected error).")
        return

    if intent == "generate_inserts":
        if not ctx.last_sql:
            await message.reply("Generate SQL first (reply with `generate SQL`).")
            return

        max_rows = _extract_row_budget(message.content, default=120)
        await message.reply(f"Generating INSERT statements (<= {max_rows} total rows)…")

        try:
            result: InsertsResult = await loop.run_in_executor(
                None,
                lambda: generate_insert_statements(
                    approved_sql_ddl=ctx.last_sql or "",
                    user_request=message.content,
                    max_total_rows=max_rows,
                    model=openai_model,
                ),
            )

            inserts_sql = (result.sql_inserts or "").strip()
            if not inserts_sql:
                await message.reply("No INSERT statements were produced.")
                return

            # Safety cap to avoid huge Discord uploads.
            if len(inserts_sql) > 2_000_000:
                inserts_sql = inserts_sql[:2_000_000] + "\n"
                note = "(Truncated to 2,000,000 chars to keep output small.)"
            else:
                note = ""

            await message.reply(
                content=(
                    "Here is `inserts.sql`. If you need more, say e.g. `more inserts (300 rows)` "
                    "or specify what you want (countries, years, etc). "
                    + note
                ).strip(),
                file=discord.File(
                    fp=io.BytesIO((inserts_sql + "\n").encode("utf-8")),
                    filename="inserts.sql",
                ),
            )

        except ValueError as exc:
            await message.reply(f"INSERT generation failed: {exc}")
        except Exception:
            LOG.exception("INSERT generation failed")
            await message.reply("INSERT generation failed (unexpected error).")
        return

    if intent == "generate_inserts_script":
        if not ctx.last_sql:
            await message.reply("Generate SQL first (reply with `generate SQL`).")
            return

        await message.reply(
            "Generating a local generator script (this avoids huge token-heavy INSERT output)…"
        )

        try:
            result: InsertGeneratorScriptResult = await loop.run_in_executor(
                None,
                lambda: generate_insert_generator_script(
                    approved_sql_ddl=ctx.last_sql or "",
                    user_request=message.content,
                    model=openai_model,
                ),
            )

            script = (result.python_script or "").strip()
            if not script:
                await message.reply("No generator script was produced.")
                return

            await message.reply(
                content=(
                    "Here is `generate_inserts.py`. Run it locally to create `inserts.sql` without spending OpenAI output tokens.\n"
                    "Typical usage: `python generate_inserts.py --out inserts.sql --seed 42 --rows 50000`\n"
                    "(Adjust `--rows` / `--scale` based on what you consider 'full'.)"
                ),
                file=discord.File(
                    fp=io.BytesIO((script + "\n").encode("utf-8")),
                    filename="generate_inserts.py",
                ),
            )
        except ValueError as exc:
            await message.reply(f"Generator script generation failed: {exc}")
        except Exception:
            LOG.exception("Generator script generation failed")
            await message.reply("Generator script generation failed (unexpected error).")
        return

    if intent == "generate_csv_loader_script":
        if not ctx.last_sql:
            await message.reply("Generate SQL first (reply with `generate SQL`).")
            return
        if not ctx.csv_preview:
            await message.reply("Upload the CSV again in this channel so I can infer the mapping.")
            return

        await message.reply(
            "Generating a CSV→DB loader script (loads ALL rows locally, no token-heavy inserts)…"
        )

        try:
            prompt_block = preview_to_prompt_block(ctx.csv_preview)
            result: CsvToDbLoaderScriptResult = await loop.run_in_executor(
                None,
                lambda: generate_csv_to_db_loader_script(
                    approved_sql_ddl=ctx.last_sql or "",
                    csv_preview_block=prompt_block,
                    user_request=message.content,
                    model=openai_model,
                ),
            )

            script = (result.python_script or "").strip()
            if not script:
                await message.reply("No loader script was produced.")
                return

            await message.reply(
                content=(
                    "Here is `load_csv_to_db.py`. Run it locally to load ALL CSV rows into a SQLite DB.\n"
                    "Usage: `python load_csv_to_db.py --csv your.csv --db data.sqlite`\n"
                    "Then you can inspect/query the DB with any SQLite tool."
                ),
                file=discord.File(
                    fp=io.BytesIO((script + "\n").encode("utf-8")),
                    filename="load_csv_to_db.py",
                ),
            )

        except ValueError as exc:
            await message.reply(f"Loader script generation failed: {exc}")
        except Exception:
            LOG.exception("Loader script generation failed")
            await message.reply("Loader script generation failed (unexpected error).")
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

        files: list[discord.File] = [
            discord.File(
                fp=io.BytesIO((result.mermaid_er + "\n").encode("utf-8")),
                filename="schema.mmd",
            )
        ]

        png = await _try_render_mermaid_png(result.mermaid_er)
        if png:
            files.append(discord.File(fp=io.BytesIO(png), filename="erd.png"))

        await message.reply(
            content=(
                "ERD generated. If it looks good, reply with `generate SQL`."
                if png
                else "ERD generated (image render failed). Reply with `generate SQL` anyway, or re-upload CSV to retry."
            ),
            files=files,
        )
    except Exception:
        LOG.exception("Schema generation failed")
        await message.reply("Schema generation failed (unexpected error).")
