from __future__ import annotations

from bot.context import ChannelContext
from bot.handlers import _extract_row_budget, classify_user_intent


def test_intent_help() -> None:
    ctx = ChannelContext()
    assert classify_user_intent("help", ctx=ctx) == "help"


def test_intent_none_when_empty() -> None:
    ctx = ChannelContext()
    assert classify_user_intent("", ctx=ctx) == "none"


def test_intent_generate_sql_when_approved_and_context_exists() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    ctx.last_mermaid = "erDiagram\n A ||--o{ B : rel"
    assert classify_user_intent("looks good", ctx=ctx) == "generate_sql"


def test_intent_regenerate_erd() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    ctx.last_mermaid = "erDiagram\n A ||--o{ B : rel"
    assert classify_user_intent("regenerate with better normalization", ctx=ctx) == "regenerate_erd"


def test_intent_generate_sql_when_sql_mentioned() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    ctx.last_mermaid = "erDiagram\n A ||--o{ B : rel"
    assert classify_user_intent("generate sql please", ctx=ctx) == "generate_sql"


def test_intent_generate_inserts_requires_sql() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    ctx.last_mermaid = "erDiagram\n A ||--o{ B : rel"
    ctx.last_sql = "CREATE TABLE x(id INT);"
    assert classify_user_intent("give me sample data inserts", ctx=ctx) == "generate_inserts"


def test_intent_generate_inserts_script_for_full_data() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    ctx.last_mermaid = "erDiagram\n A ||--o{ B : rel"
    ctx.last_sql = "CREATE TABLE x(id INT);"
    assert classify_user_intent("generate a generator script for full data", ctx=ctx) == "generate_inserts_script"


def test_intent_generate_csv_loader_script_for_all_rows() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    ctx.last_mermaid = "erDiagram\n A ||--o{ B : rel"
    ctx.last_sql = "CREATE TABLE x(id INT);"
    assert (
        classify_user_intent("i want all rows from the csv in the db", ctx=ctx)
        == "generate_csv_loader_script"
    )


def test_intent_generate_data_defaults_to_script() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    ctx.last_mermaid = "erDiagram\n A ||--o{ B : rel"
    ctx.last_sql = "CREATE TABLE x(id INT);"
    assert classify_user_intent("generate data", ctx=ctx) == "generate_inserts_script"


def test_intent_generate_all_inserts() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    ctx.last_mermaid = "erDiagram\n A ||--o{ B : rel"
    ctx.last_sql = "CREATE TABLE x(id INT);"
    assert classify_user_intent("generate all inserts", ctx=ctx) == "generate_all_inserts"


def test_intent_generate_all_inserts_tolerates_typos() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    ctx.last_mermaid = "erDiagram\n A ||--o{ B : rel"
    ctx.last_sql = "CREATE TABLE x(id INT);"
    assert classify_user_intent("generate all insert states", ctx=ctx) == "generate_all_inserts"


def test_row_budget_defaults_and_extracts_number() -> None:
    assert _extract_row_budget("give me inserts", default=120) == 120
    assert _extract_row_budget("give me 50 rows", default=120) == 50
    assert _extract_row_budget("make 9999 rows", default=120) == 400
