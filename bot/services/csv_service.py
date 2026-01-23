from __future__ import annotations

import csv
import io
from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class CsvPreview:
    columns: list[str]
    row_count: int
    inferred_types: dict[str, str]
    sample_table: str


def _decode_csv_bytes(data: bytes) -> str:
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
        return sniffer.sniff(sample, delimiters=[",", ";", "\t", "|"])  # type: ignore
    except csv.Error:
        return csv.get_dialect("excel")  # type: ignore


def _count_rows(text: str, dialect: csv.Dialect) -> int:
    reader = csv.reader(io.StringIO(text), dialect)
    rows = list(reader)
    if not rows:
        return 0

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

    first_non_numeric = sum(1 for v in first_row if not is_number(v))
    second_non_numeric = sum(1 for v in second_row if not is_number(v))
    return first_non_numeric >= second_non_numeric


def _dtype_to_simple(dtype: str) -> str:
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
    """Parse CSV and return preview with columns, row count, and sample."""
    if max_preview_rows <= 0:
        raise ValueError("max_preview_rows must be > 0")

    text = _decode_csv_bytes(data)
    dialect = _detect_dialect(text)

    df = pd.read_csv(
        io.StringIO(text),
        sep=dialect.delimiter,
        engine="python",
        nrows=max_preview_rows,
    )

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
