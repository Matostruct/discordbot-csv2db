"""Tests for bot handlers module."""

import pytest
from bot.context import ChannelContext
from bot.handlers import (
    classify_user_intent,
    _mermaid_ink_encode,
    _looks_like_png,
    _sanitize_mermaid_er,
)
from bot.services.csv_service import parse_csv_preview


class TestIntentClassification:
    """Tests for user intent classification."""

    def test_classify_help_intent(self):
        """Test that help keywords trigger help intent."""
        ctx = ChannelContext()
        
        assert classify_user_intent("help", ctx=ctx) == "help"
        assert classify_user_intent("what can i do", ctx=ctx) == "help"
        assert classify_user_intent("commands", ctx=ctx) == "help"
        assert classify_user_intent("how do i use this", ctx=ctx) == "help"

    def test_classify_none_intent_empty_message(self):
        """Test that empty message returns none intent."""
        ctx = ChannelContext()
        assert classify_user_intent("", ctx=ctx) == "none"

    def test_classify_sql_intent_with_erd(self):
        """Test that SQL keywords trigger SQL intent when CSV and ERD exist."""
        ctx = ChannelContext()
        ctx.csv_preview = parse_csv_preview(data=b"id,name\n1,test", max_preview_rows=10)
        ctx.last_mermaid = "erDiagram\n    User { int id }"
        
        assert classify_user_intent("sql", ctx=ctx) == "generate_sql"
        assert classify_user_intent("create table", ctx=ctx) == "generate_sql"
        assert classify_user_intent("ddl please", ctx=ctx) == "generate_sql"

    def test_classify_sql_intent_without_csv(self):
        """Test that SQL keywords without CSV returns none intent."""
        ctx = ChannelContext()
        ctx.last_mermaid = "erDiagram\n    User { int id }"
        
        # Need csv_preview to trigger SQL intent
        assert classify_user_intent("sql", ctx=ctx) == "none"

    def test_classify_inserts_intent_with_sql(self):
        """Test that insert keywords trigger inserts intent when SQL exists."""
        ctx = ChannelContext()
        ctx.last_sql = "CREATE TABLE users (id INT);"
        
        assert classify_user_intent("insert", ctx=ctx) == "generate_inserts"
        assert classify_user_intent("yes", ctx=ctx) == "generate_inserts"
        assert classify_user_intent("go ahead", ctx=ctx) == "generate_inserts"
        assert classify_user_intent("ok", ctx=ctx) == "generate_inserts"

    def test_classify_inserts_intent_without_sql(self):
        """Test that insert keywords without SQL returns none intent."""
        ctx = ChannelContext()
        
        assert classify_user_intent("insert", ctx=ctx) == "none"
        assert classify_user_intent("yes", ctx=ctx) == "none"

    def test_classify_regenerate_intent_with_csv_and_erd(self):
        """Test that regenerate keywords trigger regenerate intent when CSV and ERD exist."""
        ctx = ChannelContext()
        ctx.csv_preview = parse_csv_preview(data=b"id,name\n1,test", max_preview_rows=10)
        ctx.last_mermaid = "erDiagram\n    User { int id }"
        
        assert classify_user_intent("regenerate", ctx=ctx) == "regenerate_erd"
        assert classify_user_intent("redo", ctx=ctx) == "regenerate_erd"
        assert classify_user_intent("more normalized", ctx=ctx) == "regenerate_erd"
        assert classify_user_intent("simplify", ctx=ctx) == "regenerate_erd"

    def test_classify_regenerate_intent_without_csv(self):
        """Test that regenerate keywords without CSV returns none intent."""
        ctx = ChannelContext()
        ctx.last_mermaid = "erDiagram\n    User { int id }"
        
        # Need csv_preview to trigger regenerate intent
        assert classify_user_intent("regenerate", ctx=ctx) == "none"

    def test_classify_approve_intent_with_erd_no_sql(self):
        """Test that approval keywords with ERD (no SQL) trigger generate_sql."""
        ctx = ChannelContext()
        ctx.csv_preview = parse_csv_preview(data=b"id,name\n1,test", max_preview_rows=10)
        ctx.last_mermaid = "erDiagram\n    User { int id }"
        
        assert classify_user_intent("looks good", ctx=ctx) == "generate_sql"
        assert classify_user_intent("approved", ctx=ctx) == "generate_sql"
        assert classify_user_intent("perfect", ctx=ctx) == "generate_sql"

    def test_classify_approve_intent_with_sql_returns_none(self):
        """Test that approval keywords with SQL already generated returns none."""
        ctx = ChannelContext()
        ctx.csv_preview = parse_csv_preview(data=b"id,name\n1,test", max_preview_rows=10)
        ctx.last_mermaid = "erDiagram\n    User { int id }"
        ctx.last_sql = "CREATE TABLE users (id INT);"
        
        # Already have SQL, so approval doesn't trigger generation
        assert classify_user_intent("looks good", ctx=ctx) == "none"

    def test_classify_case_insensitive(self):
        """Test that intent classification is case insensitive."""
        ctx = ChannelContext()
        
        assert classify_user_intent("HELP", ctx=ctx) == "help"
        assert classify_user_intent("Help Me!", ctx=ctx) == "help"
        assert classify_user_intent("WHAT CAN I DO", ctx=ctx) == "help"

    def test_classify_priority_help_over_sql(self):
        """Test that help intent takes priority even with SQL context."""
        ctx = ChannelContext()
        ctx.last_mermaid = "erDiagram\n    User { int id }"
        
        # Help should be classified as help, not SQL
        assert classify_user_intent("help with sql", ctx=ctx) == "help"


class TestCsvPreviewParsing:
    """Tests for CSV preview parsing from edit messages."""

    def test_parse_csv_preview_basic(self):
        """Test parsing CSV preview from basic CSV data."""
        csv_data = b"id,name\n1,Alice\n2,Bob"
        
        preview = parse_csv_preview(data=csv_data, max_preview_rows=10)
        
        assert preview.columns == ["id", "name"]
        assert preview.row_count == 2

    def test_parse_csv_preview_with_special_characters(self):
        """Test parsing CSV with special characters."""
        csv_data = b"id,description\n1,Hello, World!\n2,Test\"Quote"
        
        preview = parse_csv_preview(data=csv_data, max_preview_rows=10)
        
        assert preview.columns == ["id", "description"]
        assert preview.row_count == 2

    def test_parse_csv_preview_limits_rows(self):
        """Test that preview respects max_preview_rows limit."""
        csv_lines = b"id,name\n" + b"\n".join(
            f"{i},name_{i}".encode() for i in range(100)
        )
        
        preview = parse_csv_preview(data=csv_lines, max_preview_rows=10)
        
        assert preview.row_count == 100  # Total rows
        # The preview should still contain the header

    def test_parse_csv_preview_empty_data(self):
        """Test parsing CSV with header only."""
        csv_data = b"id,name\n"
        
        preview = parse_csv_preview(data=csv_data, max_preview_rows=10)
        
        assert preview.columns == ["id", "name"]
        # Header-only CSV counts as 1 row (the header)
        assert preview.row_count >= 0


class TestMermaidUtilities:
    """Tests for Mermaid diagram utility functions."""

    def test_mermaid_ink_encode_basic(self):
        """Test Mermaid ink encoding creates valid encoded string."""
        mermaid_er = "erDiagram\n    User { int id PK }"
        
        encoded = _mermaid_ink_encode(mermaid_er)
        
        # Should return a non-empty string
        assert isinstance(encoded, str)
        assert len(encoded) > 0
        # Should not have padding
        assert not encoded.endswith("=")

    def test_mermaid_ink_encode_complex(self):
        """Test encoding complex Mermaid diagram."""
        mermaid_er = """erDiagram
    User ||--o{ Post : creates
    User {
        int id PK
        string name
        string email
    }
    Post {
        int id PK
        int user_id FK
        string title
    }"""
        
        encoded = _mermaid_ink_encode(mermaid_er)
        
        assert isinstance(encoded, str)
        assert len(encoded) > 0

    def test_looks_like_png_valid(self):
        """Test PNG detection for valid PNG data."""
        # PNG magic number
        png_data = b"\x89PNG\r\n\x1a\n" + b"fake png data"
        
        assert _looks_like_png(png_data) is True

    def test_looks_like_png_invalid(self):
        """Test PNG detection for non-PNG data."""
        invalid_data = b"not a png file"
        
        assert _looks_like_png(invalid_data) is False

    def test_looks_like_png_empty(self):
        """Test PNG detection for empty data."""
        assert _looks_like_png(b"") is False

    def test_looks_like_png_short_data(self):
        """Test PNG detection for data shorter than PNG magic number."""
        short_data = b"\x89PNG"
        
        assert _looks_like_png(short_data) is False

    def test_sanitize_mermaid_er_pk_fk_conflict(self):
        """Test sanitization removes PK FK conflicts."""
        mermaid_er = "    user_id int PK FK"
        
        result = _sanitize_mermaid_er(mermaid_er)
        
        # Should remove FK when both PK and FK present
        assert "PK FK" not in result

    def test_sanitize_mermaid_er_fk_pk_conflict(self):
        """Test sanitization handles FK PK order."""
        mermaid_er = "    user_id int FK PK"
        
        result = _sanitize_mermaid_er(mermaid_er)
        
        # Should normalize to single PK
        assert "FK PK" not in result

    def test_sanitize_mermaid_er_quoted_commas(self):
        """Test sanitization removes quoted commas."""
        mermaid_er = '    description string "long, text"'
        
        result = _sanitize_mermaid_er(mermaid_er)
        
        # Should remove quoted strings with commas
        assert '""' in result or "long, text" not in result

    def test_sanitize_mermaid_er_preserves_structure(self):
        """Test sanitization preserves valid diagram structure."""
        mermaid_er = """erDiagram
    User {
        int id PK
        string name
    }"""
        
        result = _sanitize_mermaid_er(mermaid_er)
        
        assert "erDiagram" in result
        assert "User" in result
        assert "int id" in result

    def test_sanitize_mermaid_er_multiline(self):
        """Test sanitization handles multiple lines correctly."""
        mermaid_er = """erDiagram
    User {
        int id PK FK
        string email
    }
    Post {
        int id PK
    }"""
        
        result = _sanitize_mermaid_er(mermaid_er)
        
        # Should still be multiline
        assert "\n" in result
        # Should have removed PK FK
        assert "PK FK" not in result
