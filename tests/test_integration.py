"""Integration tests for the AI DB Normalizer bot.

These tests verify that the components work together correctly.
"""

from __future__ import annotations

from bot.context import ChannelContext
from bot.services.csv_service import parse_csv_preview, preview_to_prompt_block
from bot.handlers import classify_user_intent


class TestCsvToContextIntegration:
    """Integration tests for CSV parsing and context management."""

    def test_csv_parsing_to_context_flow(self) -> None:
        """Test that a CSV can be parsed and stored in context."""
        # Simulate a CSV upload
        csv_data = b"id,name,email,age\n1,Alice,alice@example.com,30\n2,Bob,bob@example.com,25\n"

        # Parse the CSV
        preview = parse_csv_preview(data=csv_data, max_preview_rows=10)

        # Store in context
        ctx = ChannelContext()
        ctx.csv_preview = preview
        ctx.csv_bytes = csv_data

        # Verify the context is properly populated
        assert ctx.csv_preview is not None
        assert ctx.csv_preview.columns == ["id", "name", "email", "age"]
        assert ctx.csv_preview.row_count == 2
        assert ctx.csv_bytes == csv_data

    def test_csv_preview_to_prompt_block_integration(self) -> None:
        """Test that CSV preview generates valid prompt block."""
        csv_data = (
            b"product_id,product_name,price,category\n"
            b"1,Widget,9.99,Electronics\n2,Gadget,19.99,Electronics\n"
        )

        preview = parse_csv_preview(data=csv_data, max_preview_rows=10)
        prompt_block = preview_to_prompt_block(preview)

        # Verify the prompt block contains expected information
        assert "Columns (4):" in prompt_block
        assert "product_id" in prompt_block
        assert "product_name" in prompt_block
        assert "Row count: 2" in prompt_block
        assert "Sample:" in prompt_block

    def test_intent_classification_with_context_progression(self) -> None:
        """Test that intent classification correctly follows context progression."""
        ctx = ChannelContext()

        # Initially, help should work
        assert classify_user_intent("help me", ctx=ctx) == "help"

        # No context yet, so approval doesn't trigger SQL generation
        assert classify_user_intent("looks good", ctx=ctx) == "none"

        # Add CSV preview (simulating upload)
        ctx.csv_preview = parse_csv_preview(data=b"id,name\n1,Test\n", max_preview_rows=10)

        # Still no ERD, so approval doesn't trigger SQL
        assert classify_user_intent("looks good", ctx=ctx) == "none"

        # Add ERD (simulating AI response)
        ctx.last_mermaid = "erDiagram\n    User { int id PK }"

        # Now approval should trigger SQL generation
        assert classify_user_intent("looks good", ctx=ctx) == "generate_sql"

        # Regenerate request should work
        assert (
            classify_user_intent("regenerate with better normalization", ctx=ctx)
            == "regenerate_erd"
        )

    def test_full_workflow_context_state(self) -> None:
        """Test complete workflow from CSV to SQL context state."""
        csv_data = b"order_id,customer,product,quantity\n1,Alice,Widget,5\n2,Bob,Gadget,3\n"

        ctx = ChannelContext()

        # Step 1: CSV Upload
        preview = parse_csv_preview(data=csv_data, max_preview_rows=10)
        ctx.csv_preview = preview
        ctx.csv_bytes = csv_data
        ctx.csv_filename = "orders.csv"

        assert ctx.csv_preview is not None
        assert ctx.csv_filename == "orders.csv"

        # Step 2: ERD Generation (simulated)
        ctx.last_mermaid = """erDiagram
    Customer {
        int id PK
        string name
    }
    Product {
        int id PK
        string name
    }
    Order {
        int id PK
        int customer_id FK
        int product_id FK
        int quantity
    }
    Customer ||--o{ Order : places
    Product ||--o{ Order : contains
"""

        assert ctx.last_mermaid is not None
        assert "Customer" in ctx.last_mermaid
        assert "Order" in ctx.last_mermaid

        # Step 3: SQL Generation (simulated)
        ctx.last_sql = """CREATE TABLE Customer (
    id INT PRIMARY KEY,
    name VARCHAR(255)
);

CREATE TABLE Product (
    id INT PRIMARY KEY,
    name VARCHAR(255)
);

CREATE TABLE Order (
    id INT PRIMARY KEY,
    customer_id INT REFERENCES Customer(id),
    product_id INT REFERENCES Product(id),
    quantity INT
);"""

        assert ctx.last_sql is not None
        assert "CREATE TABLE" in ctx.last_sql

        # Step 4: Verify intent detection works at each stage
        assert classify_user_intent("generate inserts", ctx=ctx) == "generate_inserts"
        assert classify_user_intent("yes", ctx=ctx) == "generate_inserts"


class TestCsvEncodingIntegration:
    """Integration tests for CSV encoding handling."""

    def test_utf8_csv(self) -> None:
        """Test UTF-8 encoded CSV."""
        csv_data = "id,name,city\n1,Müller,Zürich\n2,García,Madrid\n".encode("utf-8")
        preview = parse_csv_preview(data=csv_data, max_preview_rows=10)
        assert preview.columns == ["id", "name", "city"]
        assert preview.row_count == 2

    def test_utf8_bom_csv(self) -> None:
        """Test UTF-8 with BOM encoded CSV."""
        csv_data = "id,name,city\n1,Test,Berlin\n".encode("utf-8-sig")
        preview = parse_csv_preview(data=csv_data, max_preview_rows=10)
        assert "id" in preview.columns

    def test_cp1252_csv(self) -> None:
        """Test Windows CP1252 encoded CSV."""
        csv_data = "id,name,city\n1,Müller,Köln\n".encode("cp1252")
        preview = parse_csv_preview(data=csv_data, max_preview_rows=10)
        assert preview.columns == ["id", "name", "city"]

    def test_semicolon_delimiter(self) -> None:
        """Test semicolon-delimited CSV (common in European locales)."""
        csv_data = b"id;name;price\n1;Widget;9,99\n2;Gadget;19,99\n"
        preview = parse_csv_preview(data=csv_data, max_preview_rows=10)
        assert preview.columns == ["id", "name", "price"]
        assert preview.row_count == 2


class TestContextMessageHistory:
    """Integration tests for context message history."""

    def test_message_history_accumulation(self) -> None:
        """Test that messages are properly accumulated in context."""
        ctx = ChannelContext()

        # Add messages to history
        ctx.messages.append({"role": "user", "content": "Please analyze my CSV"})
        ctx.messages.append({"role": "assistant", "content": "I've analyzed your CSV..."})
        ctx.messages.append({"role": "user", "content": "Now generate SQL"})

        assert len(ctx.messages) == 3
        assert ctx.messages[0]["role"] == "user"
        assert ctx.messages[1]["role"] == "assistant"

    def test_fresh_context_has_empty_history(self) -> None:
        """Test that a fresh context starts with empty message history."""
        ctx = ChannelContext()
        assert ctx.messages == []
        assert ctx.csv_preview is None
        assert ctx.last_mermaid is None
        assert ctx.last_sql is None
