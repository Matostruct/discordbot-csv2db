from __future__ import annotations

import os
import re
from dataclasses import dataclass

import openai
from openai import OpenAI


@dataclass(frozen=True)
class SchemaResult:
    mermaid_er: str
    sql_ddl: str
    raw_text: str


@dataclass(frozen=True)
class MermaidResult:
    mermaid_er: str
    raw_text: str


@dataclass(frozen=True)
class SqlResult:
    sql_ddl: str
    raw_text: str


_CODE_BLOCK_RE_TEMPLATE = r"```{lang}[ \t]*\r?\n(?P<body>[\s\S]*?)\r?\n```"


def extract_code_block(text: str, *, lang: str) -> str:
    """Extract a fenced Markdown code block by language tag.

    Deterministic parsing (no AI). Raises ValueError if missing.

    Expected format:

    ```<lang>
    ...
    ```
    """

    if not lang.strip():
        raise ValueError("lang is required")

    pattern = _CODE_BLOCK_RE_TEMPLATE.format(lang=re.escape(lang))
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if not match:
        raise ValueError(f"Missing ```{lang} code block")

    body = match.group("body")
    return body.strip("\n\r\t ")


def _build_prompt(*, csv_preview_block: str, user_requirements: str) -> str:
    requirements = user_requirements.strip() or "(none)"
    return (
        "You are a database designer.\n"
        "Given a CSV preview and requirements, generate a normalized relational schema.\n\n"
        "Return EXACTLY TWO code blocks and nothing else:\n"
        "1) Mermaid ER diagram in a code block tagged mermaid\n"
        "2) SQL DDL (CREATE TABLE...) in a code block tagged sql\n\n"
        "CSV Preview:\n"
        f"{csv_preview_block}\n\n"
        "User requirements:\n"
        f"{requirements}\n"
    )


def _build_er_prompt(*, csv_preview_block: str, user_requirements: str) -> str:
    requirements = user_requirements.strip() or "(none)"
    return (
        "You are a database designer.\n"
        "Given a CSV preview and requirements, design a normalized relational schema.\n\n"
        "Return EXACTLY ONE code block and nothing else:\n"
        "- Mermaid ER diagram in a code block tagged mermaid\n\n"
        "CSV Preview:\n"
        f"{csv_preview_block}\n\n"
        "User requirements:\n"
        f"{requirements}\n"
    )


def _build_sql_prompt(*, csv_preview_block: str, mermaid_er: str, user_requirements: str) -> str:
    requirements = user_requirements.strip() or "(none)"
    return (
        "You are a database designer.\n"
        "Given a CSV preview, requirements, and an approved Mermaid ER diagram, produce SQL DDL.\n\n"
        "Return EXACTLY ONE code block and nothing else:\n"
        "- SQL DDL in a code block tagged sql\n\n"
        "Rules:\n"
        "- Do NOT include INSERT statements.\n"
        "- DDL only (CREATE TABLE, keys, constraints, indexes if needed).\n\n"
        "Approved Mermaid ER diagram:\n"
        f"```mermaid\n{mermaid_er}\n```\n\n"
        "CSV Preview:\n"
        f"{csv_preview_block}\n\n"
        "User requirements:\n"
        f"{requirements}\n"
    )


def generate_schema_and_sql(
    *,
    csv_preview_block: str,
    user_requirements: str,
    model: str | None = None,
    api_key: str | None = None,
) -> SchemaResult:
    """Call OpenAI Responses API and return Mermaid ER + SQL DDL.

    This is synchronous; Discord handlers will call it in an executor.
    """

    effective_model = (model or os.getenv("OPENAI_MODEL") or "gpt-5.2").strip() or "gpt-5.2"
    effective_key = (api_key or os.getenv("OPENAI_API_KEY") or "").strip()
    if not effective_key:
        raise ValueError("OPENAI_API_KEY is required for schema generation")

    client = OpenAI(api_key=effective_key)

    prompt = _build_prompt(csv_preview_block=csv_preview_block, user_requirements=user_requirements)

    resp = client.responses.create(
        model=effective_model,
        input=prompt,
    )

    raw_text = resp.output_text or ""
    mermaid = extract_code_block(raw_text, lang="mermaid")
    sql = extract_code_block(raw_text, lang="sql")

    return SchemaResult(mermaid_er=mermaid, sql_ddl=sql, raw_text=raw_text)


def generate_mermaid_er(
    *,
    csv_preview_block: str,
    user_requirements: str,
    model: str | None = None,
    api_key: str | None = None,
) -> MermaidResult:
    """Call OpenAI Responses API and return only Mermaid ER.

    This is synchronous; Discord handlers will call it in an executor.
    """

    effective_model = (model or os.getenv("OPENAI_MODEL") or "gpt-5.2").strip() or "gpt-5.2"
    effective_key = (api_key or os.getenv("OPENAI_API_KEY") or "").strip()
    if not effective_key:
        raise ValueError("OPENAI_API_KEY is required for schema generation")

    client = OpenAI(api_key=effective_key)
    prompt = _build_er_prompt(csv_preview_block=csv_preview_block, user_requirements=user_requirements)

    resp = client.responses.create(
        model=effective_model,
        input=prompt,
    )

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
    """Call OpenAI Responses API and return only SQL DDL.

    Intended to be invoked only after the user approves the ERD.
    """

    effective_model = (model or os.getenv("OPENAI_MODEL") or "gpt-5.2").strip() or "gpt-5.2"
    effective_key = (api_key or os.getenv("OPENAI_API_KEY") or "").strip()
    if not effective_key:
        raise ValueError("OPENAI_API_KEY is required for SQL generation")

    client = OpenAI(api_key=effective_key)
    prompt = _build_sql_prompt(
        csv_preview_block=csv_preview_block,
        mermaid_er=approved_mermaid_er,
        user_requirements=user_requirements,
    )

    resp = client.responses.create(
        model=effective_model,
        input=prompt,
    )

    raw_text = resp.output_text or ""
    sql = extract_code_block(raw_text, lang="sql")
    return SqlResult(sql_ddl=sql, raw_text=raw_text)


__all__ = [
    "MermaidResult",
    "SqlResult",
    "SchemaResult",
    "extract_code_block",
    "generate_mermaid_er",
    "generate_sql_ddl",
    "generate_schema_and_sql",
]
