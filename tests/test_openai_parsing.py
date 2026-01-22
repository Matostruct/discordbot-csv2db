import pytest

from bot.services.openai_service import extract_code_block


def test_extract_code_block_mermaid_and_sql() -> None:
    text = (
        "Some intro that should be ignored\n\n"
        "```mermaid\n"
        "erDiagram\n"
        "  A ||--o{ B : has\n"
        "```\n\n"
        "```sql\n"
        "CREATE TABLE a(id INT);\n"
        "```\n"
    )

    assert "erDiagram" in extract_code_block(text, lang="mermaid")
    assert "CREATE TABLE" in extract_code_block(text, lang="sql")


def test_extract_code_block_is_case_insensitive() -> None:
    text = "```SQL\nSELECT 1;\n```"
    assert extract_code_block(text, lang="sql") == "SELECT 1;"


def test_extract_code_block_missing_raises() -> None:
    with pytest.raises(ValueError):
        extract_code_block("no blocks", lang="sql")
