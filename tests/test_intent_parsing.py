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
