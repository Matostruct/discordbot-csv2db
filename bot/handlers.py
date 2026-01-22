from __future__ import annotations

import base64
import io
import json
import logging
import re
import zlib
from dataclasses import dataclass
from typing import Literal

import aiohttp
import discord

from bot.context import ChannelContext
from bot.services.csv_service import parse_csv_preview, preview_to_prompt_block
from bot.services.image_service import force_white_background_png
from bot.services.insert_from_csv_service import generate_all_inserts_from_csv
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
    "generate_all_inserts",
]


_HELP_RE = re.compile(r"\b(help|what can i do|commands|how do i)\b", re.IGNORECASE)
_SQL_RE = re.compile(r"\b(sql|ddl|create table|tables)\b", re.IGNORECASE)
_INSERTS_RE = re.compile(r"\b(insert|inserts|sample data|seed data|populate|fake data|demo data|test data)\b", re.IGNORECASE)
_FULL_DATA_RE = re.compile(r"\b(full data|a lot of data|many rows|big dataset|generator script|script for inserts|generate script|data generator)\b", re.IGNORECASE)
_ALL_ROWS_RE = re.compile(r"\b(all rows|every row|entire csv|whole csv|full csv|load the csv|from the csv)\b", re.IGNORECASE)
_DB_RE = re.compile(r"\b(db|database|sqlite)\b", re.IGNORECASE)
_GEN_DATA_RE = re.compile(r"\b(generate|give|make|create|produce)\b[\s\S]{0,30}\bdata\b", re.IGNORECASE)
_ALL_INSERTS_RE = re.compile(
    r"\b(all|full|entire|every)\b[\s\S]{0,40}\b(insert(?:s)?|insert\s+statements?|insert\s+states?)\b",
    re.IGNORECASE,
)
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

    # Full inserts: generate locally from the uploaded CSV (no model output tokens).
    # Don't require csv_bytes here because the bot might have restarted; handler will ask for re-upload.
    if ctx.last_sql and (_ALL_INSERTS_RE.search(t) or ("all" in t.lower() and "insert" in t.lower())):
        return "generate_all_inserts"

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

    payload_obj = {"code": mermaid_er, "mermaid": {"theme": "default"}}
    raw = json.dumps(payload_obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    compressor = zlib.compressobj(level=9, wbits=-15)
    compressed = compressor.compress(raw) + compressor.flush()
    return base64.urlsafe_b64encode(compressed).decode("ascii").rstrip("=")


def _sanitize_mermaid_er_for_rendering(mermaid_er: str) -> tuple[str, list[str]]:
    """Best-effort cleanup of Mermaid ER output for strict renderers.

    The LLM sometimes emits invalid ER attribute lines (PK/FK before type, both PK+FK,
    unclosed quotes, or composite-key descriptions inside quotes). This sanitizer aims
    to make the diagram parseable so we can reliably render an image.

    Returns (sanitized_text, applied_fixes).
    """

    fixes: list[str] = []
    lines_in = (mermaid_er or "").replace("\t", "    ").splitlines()
    lines_out: list[str] = []

    def _strip_unclosed_quote(s: str) -> str:
        if '"' not in s:
            return s
        # Mermaid ER supports quoted comments, but renderers choke on unclosed / multiline quotes.
        first = s.find('"')
        last = s.rfind('"')
        if first == last:
            fixes.append("dropped unclosed quote tail")
            return s[:first].rstrip()
        # Quotes exist; still avoid commas/newlines in quoted comments.
        quoted = s[first + 1 : last]
        if "," in quoted or "\n" in quoted or "\r" in quoted:
            fixes.append("removed problematic quoted comment")
            return (s[:first].rstrip() + " " + s[last + 1 :].lstrip()).rstrip()
        return s

    def _fix_attribute_line(line: str) -> str:
        # Only try on likely attribute lines (indented, not relationships, not braces-only).
        if not line.startswith(" "):
            return line
        stripped = line.strip()
        if not stripped or stripped in ("{", "}"):
            return line
        if "--" in stripped or "||" in stripped or "o{" in stripped or "}" in stripped or "{" in stripped:
            return line

        original = line
        line = _strip_unclosed_quote(line)
        tokens = line.strip().split()
        if len(tokens) < 2:
            return line

        col = tokens[0]
        rest = tokens[1:]

        keys = [t.upper() for t in rest if t.upper() in ("PK", "FK")]
        non_keys = [t for t in rest if t.upper() not in ("PK", "FK")]
        if not non_keys:
            # If we lost the type somehow, leave as-is.
            return line
        col_type = non_keys[0]

        # If the model put PK/FK before the type (e.g., "id FK string"), normalize.
        if rest and rest[0].upper() in ("PK", "FK"):
            fixes.append("moved PK/FK after type")

        # Mermaid ER doesn't accept both PK and FK on the same attribute.
        key_suffix = ""
        if "PK" in keys and "FK" in keys:
            # Heuristic: keep FK for *_id columns, otherwise keep PK.
            keep = "FK" if col.lower().endswith("_id") else "PK"
            fixes.append(f"dropped {('PK' if keep=='FK' else 'FK')} to avoid PK+FK")
            key_suffix = f" {keep}"
        elif "PK" in keys:
            key_suffix = " PK"
        elif "FK" in keys:
            key_suffix = " FK"

        fixed = (" " * (len(original) - len(original.lstrip(" "))) + f"{col} {col_type}{key_suffix}").rstrip()
        if fixed != original.rstrip():
            fixes.append("normalized attribute line")
        return fixed

    for line in lines_in:
        out = _fix_attribute_line(line)
        lines_out.append(out)

    sanitized = "\n".join(lines_out).strip() + "\n"
    original_norm = (mermaid_er or "").strip() + "\n"
    if sanitized != original_norm:
        fixes.insert(0, "sanitized mermaid for rendering")
    return sanitized, fixes


async def _try_render_mermaid_png(mermaid_er: str) -> bytes | None:
    def _looks_like_png(data: bytes) -> bool:
        return data.startswith(b"\x89PNG\r\n\x1a\n")

    async def _log_failed_response(*, provider: str, resp: aiohttp.ClientResponse) -> None:
        content_type = resp.headers.get("content-type", "")
        body_preview = ""
        try:
            # Error responses are usually short; keep logs bounded.
            text = await resp.text(errors="replace")
            body_preview = (text or "").replace("\r", "")[:600]
        except Exception:
            body_preview = "<failed to read response body>"

        LOG.info(
            "%s render HTTP %s content-type=%r body=%r",
            provider,
            resp.status,
            content_type,
            body_preview,
        )

    # Retry with a sanitized diagram if the original fails to parse.
    candidates: list[tuple[str, str]] = [(mermaid_er, "original")]
    sanitized, fixes = _sanitize_mermaid_er_for_rendering(mermaid_er)
    if sanitized.strip() and sanitized != (mermaid_er.strip() + "\n"):
        candidates.append((sanitized, "sanitized"))
        LOG.info("Mermaid sanitize fixes=%s", sorted(set(fixes))[:12])

    timeout = aiohttp.ClientTimeout(total=25)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            # Discord is almost always dark-mode; render with an explicit white background for readability.
            # Use hex here (more reliable than named colors across proxies/parsers).
            bg_color = "FFFFFF"

            for candidate_er, label in candidates:
                # 1) Try mermaid.ink (GET with deflate+base64url payload)
                payload = _mermaid_ink_encode(candidate_er)
                url = f"https://mermaid.ink/img/{payload}?type=png&theme=default&bgColor={bg_color}"

                try:
                    async with session.get(url) as resp:
                        if resp.status == 200:
                            data = await resp.read()
                            if _looks_like_png(data):
                                if label != "original":
                                    LOG.info("Rendered via mermaid.ink using %s diagram", label)
                                return force_white_background_png(data)
                            LOG.info(
                                "mermaid.ink returned 200 but not a PNG (len=%s, content-type=%r, label=%s)",
                                len(data),
                                resp.headers.get("content-type", ""),
                                label,
                            )
                        else:
                            await _log_failed_response(provider=f"mermaid.ink[{label}]", resp=resp)
                except Exception:
                    LOG.info("mermaid.ink render failed (%s)", label, exc_info=True)

                # 2) Fallback to Kroki (POST raw Mermaid; avoids URL/encoding pitfalls)
                # Kroki doesn't document background params prominently; this is a best-effort hint.
                kroki_url = "https://kroki.io/mermaid/png?background=white"
                headers = {"Content-Type": "text/plain; charset=utf-8"}
                try:
                    async with session.post(kroki_url, data=candidate_er.encode("utf-8"), headers=headers) as resp:
                        if resp.status == 200:
                            data = await resp.read()
                            if _looks_like_png(data):
                                if label != "original":
                                    LOG.info("Rendered via kroki using %s diagram", label)
                                return force_white_background_png(data)
                            LOG.info(
                                "kroki returned 200 but not a PNG (len=%s, content-type=%r, label=%s)",
                                len(data),
                                resp.headers.get("content-type", ""),
                                label,
                            )
                        else:
                            await _log_failed_response(provider=f"kroki[{label}]", resp=resp)
                except Exception:
                    LOG.info("kroki render failed (%s)", label, exc_info=True)

        return None
    except Exception:
        LOG.info("Mermaid render failed (session)", exc_info=True)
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

            files: list[discord.File] = [
                discord.File(
                    fp=io.BytesIO((erd_result.mermaid_er + "\n").encode("utf-8")),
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
                content="Here is the SQL DDL:",
                file=discord.File(
                    fp=io.BytesIO((sql_result.sql_ddl + "\n").encode("utf-8")),
                    filename="schema.sql",
                ),
            )
        except ValueError as exc:
            await message.reply(f"SQL generation failed: {exc}")
        except Exception:
            LOG.exception("SQL generation failed")
            await message.reply("SQL generation failed (unexpected error).")
        return

    if intent == "generate_all_inserts":
        if not ctx.last_sql:
            await message.reply("Generate SQL first (reply with `generate SQL`).")
            return
        if not ctx.csv_bytes:
            await message.reply(
                "I can generate inserts for *every* CSV row, but I need the original CSV file uploaded in this channel. "
                "If I was restarted, I lose the cached file bytes — please re-upload the CSV here and then say `generate all inserts` again."
            )
            return

        await message.reply("Generating INSERT statements for ALL CSV rows (this can take a while)…")

        try:
            generated = await loop.run_in_executor(
                None,
                lambda: generate_all_inserts_from_csv(
                    sql_ddl=ctx.last_sql or "",
                    csv_bytes=ctx.csv_bytes or b"",
                    max_workers=8,
                ),
            )

            await message.reply(
                content=(
                    "Generated inserts for the full CSV. Download `inserts.sql.gz` and decompress it. "
                    "On Windows PowerShell: `gzip -d inserts.sql.gz` (or use 7-Zip)."
                ),
                file=discord.File(fp=io.BytesIO(generated.gzip_bytes), filename="inserts.sql.gz"),
            )

        except ValueError as exc:
            await message.reply(f"Full INSERT generation failed: {exc}")
        except Exception:
            LOG.exception("Full INSERT generation failed")
            await message.reply("Full INSERT generation failed (unexpected error).")
        return

    if intent == "generate_inserts":
        if not ctx.last_sql:
            await message.reply("Generate SQL first (reply with `generate SQL`).")
            return

        max_rows = _extract_row_budget(message.content, default=120)
        await message.reply(f"Generating INSERT statements (<= {max_rows} total rows)…")

        try:
            inserts_result: InsertsResult = await loop.run_in_executor(
                None,
                lambda: generate_insert_statements(
                    approved_sql_ddl=ctx.last_sql or "",
                    user_request=message.content,
                    max_total_rows=max_rows,
                    model=openai_model,
                ),
            )

            inserts_sql = (inserts_result.sql_inserts or "").strip()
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
            script_result: InsertGeneratorScriptResult = await loop.run_in_executor(
                None,
                lambda: generate_insert_generator_script(
                    approved_sql_ddl=ctx.last_sql or "",
                    user_request=message.content,
                    model=openai_model,
                ),
            )

            script = (script_result.python_script or "").strip()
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
            loader_result: CsvToDbLoaderScriptResult = await loop.run_in_executor(
                None,
                lambda: generate_csv_to_db_loader_script(
                    approved_sql_ddl=ctx.last_sql or "",
                    csv_preview_block=prompt_block,
                    user_request=message.content,
                    model=openai_model,
                ),
            )

            script = (loader_result.python_script or "").strip()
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
        ctx.csv_bytes = data
        ctx.csv_filename = attachment.filename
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

        erd_result: MermaidResult = await loop.run_in_executor(
            None,
            lambda: generate_mermaid_er(
                csv_preview_block=prompt_block,
                user_requirements="Generate a good normalized schema.",
                model=openai_model,
            ),
        )

        ctx.last_mermaid = erd_result.mermaid_er

        files: list[discord.File] = [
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
                "ERD generated. If it looks good, reply with `generate SQL`."
                if png
                else "ERD generated (image render failed). Reply with `generate SQL` anyway, or re-upload CSV to retry."
            ),
            files=files,
        )
    except Exception:
        LOG.exception("Schema generation failed")
        await message.reply("Schema generation failed (unexpected error).")
