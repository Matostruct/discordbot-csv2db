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


@dataclass(frozen=True)
class InsertsResult:
    sql_inserts: str
    raw_text: str


@dataclass(frozen=True)
class InsertGeneratorScriptResult:
    python_script: str
    raw_text: str


@dataclass(frozen=True)
class CsvToDbLoaderScriptResult:
    python_script: str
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
        "Mermaid ER diagram rules (MUST follow exactly):\n"
        "- Use Mermaid ER syntax starting with: erDiagram\n"
        "- Entity blocks: EntityName { <attributes...> }\n"
        "- Attribute lines MUST be: <name> <type> [PK|FK]  (PK/FK only at the end)\n"
        "- Never put both PK and FK on the same attribute line.\n"
        "- Do NOT include composite key lists like \"a,b\" or any commas/newlines inside quotes.\n"
        "- Avoid quotes entirely unless it is a short single-line comment without commas.\n"
        "- No extra tokens like 'FK' before the type.\n\n"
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
        "Mermaid ER diagram rules (MUST follow exactly):\n"
        "- Use Mermaid ER syntax starting with: erDiagram\n"
        "- Entity blocks: EntityName { <attributes...> }\n"
        "- Attribute lines MUST be: <name> <type> [PK|FK]  (PK/FK only at the end)\n"
        "- Never put both PK and FK on the same attribute line.\n"
        "- Do NOT include composite key lists like \"a,b\" or any commas/newlines inside quotes.\n"
        "- Avoid quotes entirely unless it is a short single-line comment without commas.\n"
        "- No extra tokens like 'FK' before the type.\n\n"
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
        "IMPORTANT (loadability): The schema MUST be directly loadable from the provided CSV.\n"
        "- Every CSV column must map to either a column in a table OR a clear normalized dimension/junction mapping.\n"
        "- Do NOT invent columns that are not present in the CSV preview (unless it's a surrogate *_id key).\n"
        "- Prefer simple, stable naming derived from CSV headers (snake_case).\n"
        "- Avoid complex constraints/defaults that make bulk loading hard.\n\n"
        "Approved Mermaid ER diagram:\n"
        f"```mermaid\n{mermaid_er}\n```\n\n"
        "CSV Preview:\n"
        f"{csv_preview_block}\n\n"
        "User requirements:\n"
        f"{requirements}\n"
    )


def _build_inserts_prompt(
    *,
    sql_ddl: str,
    user_request: str,
    max_total_rows: int,
) -> str:
    req = user_request.strip() or "(none)"
    max_total_rows = max(1, int(max_total_rows))
    return (
        "You generate sample data for SQL schemas.\n\n"
        "Return EXACTLY ONE code block tagged sql and nothing else.\n"
        "The sql block must contain ONLY INSERT statements (no CREATE/DROP/ALTER).\n\n"
        f"Hard limits:\n- Total inserted rows across all tables: <= {max_total_rows}\n"
        "- Prefer multi-row INSERTs (INSERT INTO t(c1,c2) VALUES (...), (...);) to reduce tokens.\n"
        "- Respect foreign keys: insert parent rows first, then children.\n"
        "- Use realistic values and keep strings short.\n"
        "- Do not include comments.\n\n"
        "Schema (SQL DDL):\n"
        f"```sql\n{sql_ddl}\n```\n\n"
        "User data request:\n"
        f"{req}\n"
    )


def _build_inserts_generator_prompt(*, sql_ddl: str, user_request: str) -> str:
    req = user_request.strip() or "(none)"
    return (
        "You write small, practical developer utilities.\n\n"
        "Task: Write a Python 3 script that generates a large inserts.sql file locally "
        "based on the provided SQL DDL and the user's data request.\n\n"
        "Return EXACTLY ONE code block tagged python and nothing else.\n\n"
        "Requirements for the script:\n"
        "- Must write an output file named inserts.sql by default (configurable via CLI arg --out).\n"
        "- Must generate ONLY INSERT statements (no CREATE/DROP/ALTER).\n"
        "- Must be deterministic with a --seed argument (default 42).\n"
        "- Must support scaling via --rows or --scale arguments (reasonable defaults).\n"
        "- Must respect foreign keys: generate parent rows first, then child rows.\n"
        "- Must prefer multi-row INSERTs to reduce file size and speed up inserts.\n"
        "- Keep strings short and realistic.\n"
        "- If you use external libraries (e.g., faker), handle missing imports by printing a clear message.\n\n"
        "SQL DDL:\n"
        f"```sql\n{sql_ddl}\n```\n\n"
        "User data request:\n"
        f"{req}\n"
    )


def _build_csv_to_db_loader_prompt(*, sql_ddl: str, csv_preview_block: str, user_request: str) -> str:
    req = user_request.strip() or "(none)"
    return (
        "You write small, robust data ingestion scripts.\n\n"
        "Task: Write a Python 3 script that loads ALL rows from a given CSV file into a local SQLite database "
        "that follows the provided SQL DDL (normalized schema).\n\n"
        "Return EXACTLY ONE code block tagged python and nothing else.\n\n"
        "Script requirements:\n"
        "- Stdlib only (no external deps).\n"
        "- CLI args: --csv <path> (required), --db <path> (default data.sqlite), --seed <int> (default 42).\n"
        "- Detect delimiter via csv.Sniffer (fallback to comma).\n"
        "- Handle common encodings: utf-8, utf-8-sig, cp1252, latin-1.\n"
        "- Create schema by executing the provided DDL in SQLite (skip statements SQLite can't run if needed).\n"
        "- Populate the normalized tables so that EVERY input CSV row is represented in the DB.\n"
        "- Respect foreign keys: insert parent rows first, then child rows.\n"
        "- Deduplicate dimension/lookup rows using in-memory maps so you don't explode table size.\n"
        "- Be defensive: if mapping is ambiguous, log what was skipped and still load the main fact table.\n\n"
        "SQL DDL:\n"
        f"```sql\n{sql_ddl}\n```\n\n"
        "CSV Preview:\n"
        f"{csv_preview_block}\n\n"
        "User request / constraints:\n"
        f"{req}\n"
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


def generate_insert_statements(
    *,
    approved_sql_ddl: str,
    user_request: str,
    max_total_rows: int = 150,
    model: str | None = None,
    api_key: str | None = None,
) -> InsertsResult:
    """Generate token-efficient INSERT statements based on approved SQL DDL.

    Intended to be invoked only after the user approves schema + SQL.
    """

    effective_model = (model or os.getenv("OPENAI_MODEL") or "gpt-5.2").strip() or "gpt-5.2"
    effective_key = (api_key or os.getenv("OPENAI_API_KEY") or "").strip()
    if not effective_key:
        raise ValueError("OPENAI_API_KEY is required for INSERT generation")

    client = OpenAI(api_key=effective_key)
    prompt = _build_inserts_prompt(
        sql_ddl=approved_sql_ddl,
        user_request=user_request,
        max_total_rows=max_total_rows,
    )

    resp = client.responses.create(
        model=effective_model,
        input=prompt,
    )

    raw_text = resp.output_text or ""
    inserts = extract_code_block(raw_text, lang="sql")
    return InsertsResult(sql_inserts=inserts, raw_text=raw_text)


def generate_insert_generator_script(
    *,
    approved_sql_ddl: str,
    user_request: str,
    model: str | None = None,
    api_key: str | None = None,
) -> InsertGeneratorScriptResult:
    """Generate a Python script that produces inserts.sql locally.

    This avoids huge token-heavy INSERT outputs from the model.
    """

    effective_model = (model or os.getenv("OPENAI_MODEL") or "gpt-5.2").strip() or "gpt-5.2"
    effective_key = (api_key or os.getenv("OPENAI_API_KEY") or "").strip()
    if not effective_key:
        raise ValueError("OPENAI_API_KEY is required for generator script generation")

    client = OpenAI(api_key=effective_key)
    prompt = _build_inserts_generator_prompt(sql_ddl=approved_sql_ddl, user_request=user_request)

    resp = client.responses.create(
        model=effective_model,
        input=prompt,
    )

    raw_text = resp.output_text or ""
    py = extract_code_block(raw_text, lang="python")
    return InsertGeneratorScriptResult(python_script=py, raw_text=raw_text)


def generate_csv_to_db_loader_script(
    *,
    approved_sql_ddl: str,
    csv_preview_block: str,
    user_request: str,
    model: str | None = None,
    api_key: str | None = None,
) -> CsvToDbLoaderScriptResult:
    """Generate a Python script that loads ALL rows from a CSV into a SQLite DB.

    This avoids token-heavy INSERT output and ensures the DB contains the full dataset.
    """

    effective_model = (model or os.getenv("OPENAI_MODEL") or "gpt-5.2").strip() or "gpt-5.2"
    effective_key = (api_key or os.getenv("OPENAI_API_KEY") or "").strip()
    if not effective_key:
        raise ValueError("OPENAI_API_KEY is required for loader script generation")

    client = OpenAI(api_key=effective_key)
    prompt = _build_csv_to_db_loader_prompt(
        sql_ddl=approved_sql_ddl,
        csv_preview_block=csv_preview_block,
        user_request=user_request,
    )

    resp = client.responses.create(
        model=effective_model,
        input=prompt,
    )

    raw_text = resp.output_text or ""
    py = extract_code_block(raw_text, lang="python")
    return CsvToDbLoaderScriptResult(python_script=py, raw_text=raw_text)


__all__ = [
    "MermaidResult",
    "SqlResult",
    "InsertsResult",
    "InsertGeneratorScriptResult",
    "CsvToDbLoaderScriptResult",
    "SchemaResult",
    "extract_code_block",
    "generate_mermaid_er",
    "generate_insert_statements",
    "generate_insert_generator_script",
    "generate_csv_to_db_loader_script",
    "generate_sql_ddl",
    "generate_schema_and_sql",
]
