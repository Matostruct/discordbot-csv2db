"""Tests for context module."""

from bot.context import ChannelContext


def test_channel_context_initialization():
    """Test ChannelContext initializes with correct defaults."""
    ctx = ChannelContext()

    assert ctx.csv_bytes is None
    assert ctx.csv_filename is None
    assert ctx.csv_preview is None
    assert ctx.last_mermaid is None
    assert ctx.last_sql is None
    assert ctx.messages == []


def test_channel_context_can_store_values():
    """Test ChannelContext can store and retrieve values."""
    ctx = ChannelContext()

    # Store values
    ctx.csv_bytes = b"test,data\n1,2"
    ctx.csv_filename = "test.csv"
    ctx.last_mermaid = "erDiagram\n    A ||--o{ B : has"
    ctx.last_sql = "CREATE TABLE test (id INT);"

    # Retrieve and verify
    assert ctx.csv_bytes == b"test,data\n1,2"
    assert ctx.csv_filename == "test.csv"
    assert ctx.last_mermaid == "erDiagram\n    A ||--o{ B : has"
    assert ctx.last_sql == "CREATE TABLE test (id INT);"


def test_channel_context_csv_preview_handling():
    """Test ChannelContext handles CSV preview data."""
    ctx = ChannelContext()

    # Simulate preview data
    preview_data = {"columns": ["id", "name"], "rows": 10}
    ctx.csv_preview = preview_data

    assert ctx.csv_preview == preview_data
    assert ctx.csv_preview["columns"] == ["id", "name"]
    assert ctx.csv_preview["rows"] == 10
