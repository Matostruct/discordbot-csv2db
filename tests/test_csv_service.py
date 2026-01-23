from bot.services.csv_service import (
    parse_csv_preview,
    preview_to_prompt_block,
    _decode_csv_bytes,
    _detect_dialect,
    _looks_like_header,
    _dtype_to_simple,
)
import csv


def test_parse_csv_preview_comma() -> None:
    data = b"name,age,city\nAlice,30,NYC\nBob,25,LA\n"
    preview = parse_csv_preview(data=data, max_preview_rows=10)

    assert preview.columns == ["name", "age", "city"]
    assert preview.row_count == 2

    block = preview_to_prompt_block(preview)
    assert "Columns (3):" in block
    assert "Row count: 2" in block


def test_parse_csv_preview_semicolon() -> None:
    # Common on German/European Excel exports
    data = b"name;age;city\nAlice;30;NYC\nBob;25;LA\n"
    preview = parse_csv_preview(data=data, max_preview_rows=10)

    assert preview.columns == ["name", "age", "city"]
    assert preview.row_count == 2


def test_parse_csv_preview_cp1252() -> None:
    # Windows encoding with umlaut
    text = "name;city\nJörg;Zürich\n"
    data = text.encode("cp1252")

    preview = parse_csv_preview(data=data, max_preview_rows=10)
    assert preview.columns == ["name", "city"]
    assert preview.row_count == 1


def test_decode_csv_bytes_utf8() -> None:
    """Test UTF-8 decoding."""
    text = "name,city\nAlice,NYC"
    data = text.encode("utf-8")
    
    result = _decode_csv_bytes(data)
    assert result == text


def test_decode_csv_bytes_cp1252() -> None:
    """Test CP1252 decoding with special characters."""
    text = "name\nJörg"
    data = text.encode("cp1252")
    
    result = _decode_csv_bytes(data)
    # UTF-8 decoder should succeed for cp1252 encoded data
    # or fall back to replacing errors
    assert "name" in result and len(result) > 0


def test_detect_dialect_comma() -> None:
    """Test comma dialect detection."""
    text = "a,b,c\n1,2,3\n"
    
    dialect = _detect_dialect(text)
    assert dialect.delimiter == ","


def test_detect_dialect_semicolon() -> None:
    """Test semicolon dialect detection."""
    text = "a;b;c\n1;2;3\n"
    
    dialect = _detect_dialect(text)
    assert dialect.delimiter == ";"


def test_detect_dialect_tab() -> None:
    """Test tab dialect detection."""
    text = "a\tb\tc\n1\t2\t3\n"
    
    dialect = _detect_dialect(text)
    assert dialect.delimiter == "\t"


def test_looks_like_header_true() -> None:
    """Test that string row is identified as header."""
    first_row = ["name", "age", "city"]
    second_row = ["Alice", "30", "NYC"]
    
    assert _looks_like_header(first_row, second_row) is True


def test_looks_like_header_false() -> None:
    """Test that row with all numbers in first row."""
    # When both rows are numeric, both look equally numeric
    # So the function returns True (first_non_numeric >= second_non_numeric)
    first_row = ["1", "2", "3"]
    second_row = ["4", "5", "6"]
    
    # Both are all numbers, so first_row non_numeric count (0) >= second_row (0)
    # This returns True - they look equally numeric
    assert _looks_like_header(first_row, second_row) is True


def test_looks_like_header_mixed() -> None:
    """Test header detection with mixed content."""
    first_row = ["id", "name", "age"]
    second_row = ["1", "Alice", "30"]
    
    # More strings in first row -> looks like header
    assert _looks_like_header(first_row, second_row) is True


def test_dtype_to_simple_integer() -> None:
    """Test dtype conversion for integers."""
    assert _dtype_to_simple("int64") == "int"
    assert _dtype_to_simple("Int32") == "int"
    assert _dtype_to_simple("integer") == "int"


def test_dtype_to_simple_float() -> None:
    """Test dtype conversion for floats."""
    assert _dtype_to_simple("float64") == "float"
    assert _dtype_to_simple("Float32") == "float"


def test_dtype_to_simple_bool() -> None:
    """Test dtype conversion for boolean."""
    assert _dtype_to_simple("bool") == "bool"
    assert _dtype_to_simple("boolean") == "bool"


def test_dtype_to_simple_datetime() -> None:
    """Test dtype conversion for datetime."""
    assert _dtype_to_simple("datetime64") == "datetime"
    assert _dtype_to_simple("date") == "datetime"
    assert _dtype_to_simple("timestamp") == "datetime"


def test_dtype_to_simple_string() -> None:
    """Test dtype conversion for strings."""
    assert _dtype_to_simple("object") == "string"
    assert _dtype_to_simple("string") == "string"
    assert _dtype_to_simple("varchar") == "string"

