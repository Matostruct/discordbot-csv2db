"""Tests for OpenAI service functions."""

from unittest.mock import MagicMock, patch

import pytest

from bot.services.openai_service import (
    MermaidResult,
    SqlResult,
    _get_client,
    extract_code_block,
    generate_mermaid_er,
    generate_sql_ddl,
)


def test_generate_mermaid_er_success():
    """Test successful Mermaid ER generation."""
    csv_preview = "id,name,email\n1,Alice,alice@example.com"
    requirements = "Users with posts"

    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.output_text = """
Some intro text...

```mermaid
erDiagram
    USERS ||--o{ POSTS : has
    USERS {
        int id PK
        string name
        string email
    }
    POSTS {
        int id PK
        int user_id FK
        string title
        string content
    }
```

Some conclusion text.
"""
    mock_client.responses.create.return_value = mock_response

    with patch("bot.services.openai_service._get_client", return_value=(mock_client, "gpt-4o")):
        result = generate_mermaid_er(csv_preview_block=csv_preview, user_requirements=requirements)

    assert isinstance(result, MermaidResult)
    assert "erDiagram" in result.mermaid_er
    assert "USERS" in result.mermaid_er


def test_generate_sql_ddl_success():
    """Test successful SQL DDL generation."""
    csv_preview = "id,name\n1,Alice"
    mermaid = "erDiagram\n    USERS { int id PK }"
    requirements = "Create table"

    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.output_text = """
Here are the SQL statements:

```sql
CREATE TABLE users (
    id INT PRIMARY KEY,
    name VARCHAR(100)
);
```

Done!
"""
    mock_client.responses.create.return_value = mock_response

    with patch(
        "bot.services.openai_service._get_client",
        return_value=(mock_client, "gpt-4o"),
    ):
        result = generate_sql_ddl(
            csv_preview_block=csv_preview,
            approved_mermaid_er=mermaid,
            user_requirements=requirements,
        )

    assert isinstance(result, SqlResult)
    assert "CREATE TABLE" in result.sql_ddl


def test_generate_mermaid_er_api_error():
    """Test handling of API errors."""
    csv_preview = "id,name"

    with patch("bot.services.openai_service._get_client", side_effect=ValueError("API Error")):
        with pytest.raises(ValueError):
            generate_mermaid_er(csv_preview_block=csv_preview, user_requirements="test")


def test_generate_sql_ddl_missing_code_block():
    """Test handling when response doesn't contain SQL block."""
    csv_preview = "id,name"
    mermaid = "erDiagram\n    A { int id }"

    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.output_text = "No code block here!"
    mock_client.responses.create.return_value = mock_response

    with patch(
        "bot.services.openai_service._get_client",
        return_value=(mock_client, "gpt-4o"),
    ):
        with pytest.raises(ValueError, match="Missing"):
            generate_sql_ddl(
                csv_preview_block=csv_preview,
                approved_mermaid_er=mermaid,
                user_requirements="test",
            )


def test_extract_code_block_mermaid():
    """Test extracting Mermaid code block."""
    text = """Some text
```mermaid
erDiagram
    A ||--o{ B : has
```
More text"""

    result = extract_code_block(text, lang="mermaid")
    assert "erDiagram" in result
    assert "A ||--o{ B" in result


def test_extract_code_block_sql():
    """Test extracting SQL code block."""
    text = """```sql
SELECT * FROM users;
```"""

    result = extract_code_block(text, lang="sql")
    assert "SELECT" in result
    assert "users" in result


def test_extract_code_block_case_insensitive():
    """Test that code block language is case insensitive."""
    text = "```SQL\nSELECT 1;\n```"

    result = extract_code_block(text, lang="sql")
    assert "SELECT" in result


def test_extract_code_block_empty_lang():
    """Test that empty lang raises ValueError."""
    text = "```python\nprint('hello')\n```"

    with pytest.raises(ValueError, match="lang is required"):
        extract_code_block(text, lang="")


def test_extract_code_block_not_found():
    """Test that missing code block raises ValueError."""
    text = "No code blocks here"

    with pytest.raises(ValueError, match="Missing"):
        extract_code_block(text, lang="sql")


def test_get_client_no_api_key(monkeypatch):
    """Test that missing API key raises ValueError."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(ValueError, match="OPENAI_API_KEY is required"):
        _get_client()


def test_get_client_with_api_key(monkeypatch):
    """Test getting client with valid API key."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4")

    with patch("bot.services.openai_service.OpenAI"):
        client, model = _get_client()
        assert model == "gpt-4"


def test_get_client_with_provided_api_key(monkeypatch):
    """Test getting client with explicitly provided API key."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with patch("bot.services.openai_service.OpenAI"):
        client, model = _get_client(api_key="sk-provided-key")
        assert model == "gpt-4o"  # Default model
