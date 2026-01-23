"""OpenAI service for generating Mermaid ERD and SQL DDL."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from openai import OpenAI


@dataclass(frozen=True)
class MermaidResult:
    mermaid_er: str
    raw_text: str


@dataclass(frozen=True)
class SqlResult:
    sql_ddl: str
    raw_text: str


_CODE_BLOCK_RE = r"```{lang}[ \t]*\r?\n(?P<body>[\s\S]*?)\r?\n```"

_MERMAID_RULES = """
Mermaid ER diagram rules (MUST follow exactly):
- Use Mermaid ER syntax starting with: erDiagram
- Entity blocks: EntityName { <attributes...> }
- Attribute lines MUST be: <name> <type> [PK|FK]  (PK/FK only at the end)
- Never put both PK and FK on the same attribute line.
- Do NOT include composite key lists like "a,b" or any commas/newlines inside quotes.
- Avoid quotes entirely unless it is a short single-line comment without commas.
- No extra tokens like 'FK' before the type.
"""


def extract_code_block(text: str, *, lang: str) -> str:
    """Extract a fenced Markdown code block by language tag. Raises ValueError if missing."""
    if not lang.strip():
        raise ValueError("lang is required")

    pattern = _CODE_BLOCK_RE.format(lang=re.escape(lang))
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if not match:
        raise ValueError(f"Missing ```{lang} code block")

    return match.group("body").strip("\n\r\t ")


def _get_client(api_key: str | None = None) -> tuple[OpenAI, str]:
    """Get OpenAI client and model name."""
    model = (os.getenv("OPENAI_MODEL") or "gpt-4o").strip()
    key = (api_key or os.getenv("OPENAI_API_KEY") or "").strip()
    if not key:
        raise ValueError("OPENAI_API_KEY is required")
    return OpenAI(api_key=key), model


def generate_mermaid_er(
    *,
    csv_preview_block: str,
    user_requirements: str,
    model: str | None = None,
    api_key: str | None = None,
) -> MermaidResult:
    """Generate Mermaid ER diagram from CSV preview."""
    client, effective_model = _get_client(api_key)
    if model:
        effective_model = model

    requirements = user_requirements.strip() or "(none)"
    prompt = (
        "You are a database designer.\n"
        "Given a CSV preview and requirements, design a normalized relational schema.\n\n"
        "Return EXACTLY ONE code block tagged mermaid and nothing else.\n"
        f"{_MERMAID_RULES}\n"
        f"CSV Preview:\n{csv_preview_block}\n\n"
        f"User requirements:\n{requirements}\n"
    )

    resp = client.responses.create(model=effective_model, input=prompt)
    raw_text = resp.output_text or ""
    mermaid = extract_code_block(raw_text, lang="mermaid")

    return MermaidResult(mermaid_er=mermaid, raw_text=raw_text)


def generate_sql_ddl(
    *,
    csv_preview_block: str,
    approved_mermaid_er: str,
    user_requirements: str,
    model: str | None = None,
    api_key: str | None = None,
) -> SqlResult:
    """Generate SQL DDL from approved Mermaid ERD."""
    client, effective_model = _get_client(api_key)
    if model:
        effective_model = model

    requirements = user_requirements.strip() or "(none)"
    prompt = (
        "You are a database designer.\n"
        "Given a CSV preview, requirements, and an approved Mermaid ER diagram, "
        "produce SQL DDL.\n\n"
        "Return EXACTLY ONE code block tagged sql and nothing else.\n\n"
        "Rules:\n"
        "- Do NOT include INSERT statements.\n"
        "- DDL only (CREATE TABLE, keys, constraints, indexes if needed).\n"
        "- Every CSV column must map to a column or normalized dimension.\n"
        "- Use simple, stable naming derived from CSV headers (snake_case).\n\n"
        f"Approved Mermaid ER diagram:\n```mermaid\n{approved_mermaid_er}\n```\n\n"
        f"CSV Preview:\n{csv_preview_block}\n\n"
        f"User requirements:\n{requirements}\n"
    )

    resp = client.responses.create(model=effective_model, input=prompt)
    raw_text = resp.output_text or ""
    sql = extract_code_block(raw_text, lang="sql")

    return SqlResult(sql_ddl=sql, raw_text=raw_text)


__all__ = [
    "MermaidResult",
    "SqlResult",
    "extract_code_block",
    "generate_mermaid_er",
    "generate_sql_ddl",
]
