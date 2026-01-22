from bot.services.csv_service import parse_csv_preview, preview_to_prompt_block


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
    data = "name;age;city\nAlice;30;NYC\nBob;25;LA\n".encode("utf-8")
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
