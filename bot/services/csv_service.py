from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Iterable

import pandas as pd


@dataclass(frozen=True)
class CsvPreview:
    columns: list[str]
    row_count: int
    inferred_types: dict[str, str]
    sample_table: str


def _decode_csv_bytes(data: bytes) -> str:
    """Decode CSV bytes using common encodings.

    Discord uploads are typically UTF-8, but Windows-generated CSVs are often
    cp1252/latin1.
    """

    for encoding in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    # As a last resort, replace invalid characters.
    return data.decode("utf-8", errors="replace")


def _detect_dialect(text: str) -> csv.Dialect:
    sample = text[:50_000]
    sniffer = csv.Sniffer()

    try:
        return sniffer.sniff(sample, delimiters=[",", ";", "\t", "|"])
    except csv.Error:
        # Fallback to comma.
        dialect = csv.get_dialect("excel")
        return dialect


def _count_rows(text: str, dialect: csv.Dialect) -> int:
    reader = csv.reader(io.StringIO(text), dialect)
    # Assume first row is header if it contains non-numeric values.
    rows = list(reader)
    if not rows:
        return 0

    # Heuristic header detection: if first row has any non-numeric and second row is present.
    if len(rows) >= 2 and _looks_like_header(rows[0], rows[1]):
        return max(len(rows) - 1, 0)

    return len(rows)


def _looks_like_header(first_row: list[str], second_row: list[str]) -> bool:
    def is_number(value: str) -> bool:
        v = value.strip()
        if v == "":
            return False
        try:
            float(v)
            return True
        except ValueError:
            return False

    if not first_row:
        return False

    # If header row contains many non-numeric values and second row is more numeric, treat as header.
    first_non_numeric = sum(1 for v in first_row if not is_number(v))
    second_non_numeric = sum(1 for v in second_row if not is_number(v))
    return first_non_numeric >= second_non_numeric


def _dtype_to_simple(dtype: str) -> str:
    # pandas dtype strings: Int64, Float64, boolean, string, datetime64[ns], etc.
    dt = dtype.lower()
    if "int" in dt:
        return "int"
    if "float" in dt:
        return "float"
    if "bool" in dt:
        return "bool"
    if "datetime" in dt or "date" in dt or "time" in dt:
        return "datetime"
    return "string"


def parse_csv_preview(
    *,
    data: bytes,
    max_preview_rows: int = 20,
) -> CsvPreview:
    """Parse a CSV file and return a deterministic preview.

    - Decodes common encodings
    - Detects delimiter
    - Infers simple column types
    - Produces a small table string for prompting / display
    """

    if max_preview_rows <= 0:
        raise ValueError("max_preview_rows must be > 0")

    text = _decode_csv_bytes(data)
    dialect = _detect_dialect(text)

    # Read a small sample for preview + type inference.
    df = pd.read_csv(
        io.StringIO(text),
        sep=dialect.delimiter,
        engine="python",
        nrows=max_preview_rows,
    )

    # Best-effort row counting for small/medium files.
    row_count = _count_rows(text, dialect)

    typed = df.convert_dtypes()
    inferred_types = {col: _dtype_to_simple(str(typed[col].dtype)) for col in typed.columns}

    sample_table = df.to_string(index=False, max_cols=30)

    return CsvPreview(
        columns=[str(c) for c in df.columns.tolist()],
        row_count=row_count,
        inferred_types=inferred_types,
        sample_table=sample_table,
    )


def preview_to_prompt_block(preview: CsvPreview) -> str:
    lines: list[str] = []
    lines.append(f"Columns ({len(preview.columns)}):")
    for c in preview.columns:
        lines.append(f"- {c}: {preview.inferred_types.get(c, 'string')}")

    lines.append("")
    lines.append(f"Row count: {preview.row_count}")
    lines.append("")
    lines.append("Sample:")
    lines.append(preview.sample_table)

    return "\n".join(lines)


def iter_csv_rows(*, text: str, dialect: csv.Dialect) -> Iterable[list[str]]:
    """Utility generator used by tests / future handlers."""
    reader = csv.reader(io.StringIO(text), dialect)
    yield from reader
