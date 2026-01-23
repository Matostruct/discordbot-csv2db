"""Tests for user intent classification."""

from __future__ import annotations

from bot.context import ChannelContext
from bot.handlers import classify_user_intent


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
    assert classify_user_intent("generate inserts", ctx=ctx) == "generate_inserts"


def test_intent_generate_inserts_yes_triggers() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    ctx.last_mermaid = "erDiagram\n A ||--o{ B : rel"
    ctx.last_sql = "CREATE TABLE x(id INT);"
    assert classify_user_intent("yes", ctx=ctx) == "generate_inserts"


def test_intent_generate_inserts_go_ahead() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    ctx.last_mermaid = "erDiagram\n A ||--o{ B : rel"
    ctx.last_sql = "CREATE TABLE x(id INT);"
    assert classify_user_intent("go ahead", ctx=ctx) == "generate_inserts"


def test_intent_none_without_context() -> None:
    ctx = ChannelContext()
    assert classify_user_intent("generate sql", ctx=ctx) == "none"


def test_intent_sql_not_matched_without_mermaid() -> None:
    ctx = ChannelContext()
    ctx.csv_preview = object()  # type: ignore[assignment]
    assert classify_user_intent("generate sql", ctx=ctx) == "none"
