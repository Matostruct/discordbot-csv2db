from __future__ import annotations

import csv
import gzip
import io
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, cast


@dataclass(frozen=True)
class GeneratedInserts:
    sql_bytes: bytes
    gzip_bytes: bytes


def _decode_csv_bytes(data: bytes) -> str:
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _detect_dialect(sample: str) -> csv.Dialect:
    sniffer = csv.Sniffer()
    try:
        # `delimiters` expects a string of possible delimiters.
        return cast(csv.Dialect, sniffer.sniff(sample, delimiters=",;\t|"))
    except Exception:
        return cast(csv.Dialect, csv.get_dialect("excel"))


def _split_sql_items(inner: str) -> list[str]:
    items: list[str] = []
    buf: list[str] = []
    depth = 0
    in_string = False
    string_char = ""

    for ch in inner:
        if in_string:
            buf.append(ch)
            if ch == string_char:
                in_string = False
            continue

        if ch in ("'", '"'):
            in_string = True
            string_char = ch
            buf.append(ch)
            continue

        if ch == "(":
            depth += 1
            buf.append(ch)
            continue
        if ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
            continue

        if ch == "," and depth == 0:
            item = "".join(buf).strip()
            if item:
                items.append(item)
            buf = []
        else:
            buf.append(ch)

    tail = "".join(buf).strip()
    if tail:
        items.append(tail)

    return items


_CREATE_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?"
    r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*\((?P<body>[\s\S]*?)\)\s*;",
    re.IGNORECASE,
)


@dataclass
class TableDef:
    name: str
    columns: list[str]
    pk: str | None
    fks: dict[str, str]  # col -> referenced_table
    col_types: dict[str, str]  # col -> sql type token (best-effort)
    not_null: set[str]


_FK_INLINE_RE = re.compile(r"REFERENCES\s+(?P<table>[A-Za-z_][A-Za-z0-9_]*)\s*\(", re.IGNORECASE)
_PK_INLINE_RE = re.compile(r"\bPRIMARY\s+KEY\b", re.IGNORECASE)


def parse_table_defs(sql_ddl: str) -> dict[str, TableDef]:
    tables: dict[str, TableDef] = {}

    for m in _CREATE_TABLE_RE.finditer(sql_ddl or ""):
        name = m.group("name")
        body = m.group("body")
        items = _split_sql_items(body)

        cols: list[str] = []
        pk: str | None = None
        fks: dict[str, str] = {}
        col_types: dict[str, str] = {}
        not_null: set[str] = set()

        for item in items:
            s = item.strip()
            upper = s.upper()

            # table-level constraints
            if upper.startswith("PRIMARY KEY"):
                # PRIMARY KEY (col)
                m2 = re.search(r"\((?P<col>[A-Za-z_][A-Za-z0-9_]*)\)", s)
                if m2:
                    pk = m2.group("col")
                continue

            if upper.startswith("FOREIGN KEY"):
                # FOREIGN KEY (col) REFERENCES other(col)
                m2 = re.search(
                    r"FOREIGN\s+KEY\s*\((?P<col>[A-Za-z_][A-Za-z0-9_]*)\)", s, re.IGNORECASE
                )
                m3 = re.search(
                    r"REFERENCES\s+(?P<table>[A-Za-z_][A-Za-z0-9_]*)\s*\(", s, re.IGNORECASE
                )
                if m2 and m3:
                    fks[m2.group("col")] = m3.group("table")
                continue

            # column definition: <col> <type> ...
            parts = s.split()
            if not parts:
                continue
            col = parts[0].strip('"`[]')
            cols.append(col)

            # best-effort type token (may be "VARCHAR(50)", "INTEGER", etc.)
            if len(parts) >= 2:
                col_types[col] = parts[1].strip()

            if "NOT NULL" in upper:
                not_null.add(col)

            if pk is None and _PK_INLINE_RE.search(s):
                pk = col

            fk_match = _FK_INLINE_RE.search(s)
            if fk_match:
                fks[col] = fk_match.group("table")

        if pk is None:
            # heuristic
            candidate = f"{name.lower()}_id"
            for c in cols:
                if c.lower() == candidate:
                    pk = c
                    break
            if pk is None:
                for c in cols:
                    if c.lower().endswith("_id"):
                        pk = c
                        break

        tables[name] = TableDef(
            name=name,
            columns=cols,
            pk=pk,
            fks=fks,
            col_types=col_types,
            not_null=not_null,
        )

    return tables


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _sql_value(v: Any) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, str):
        vv = v.strip()
        if vv == "":
            return "NULL"
        vv = vv.replace("'", "''")
        return f"'{vv}'"
    return str(v)


def _sql_default_for_type(sql_type: str) -> Any:
    t = (sql_type or "").lower()
    if "int" in t:
        return 0
    if any(x in t for x in ("real", "float", "double", "numeric", "decimal")):
        return 0
    if "date" in t:
        return "1970-01-01"
    if "bool" in t:
        return 0
    return ""


def _coerce_csv_value(raw: str | None, *, sql_type: str) -> Any:
    if raw is None:
        return None
    s = str(raw).strip()
    if s == "":
        return None

    t = (sql_type or "").lower()
    if any(x in t for x in ("int", "integer", "smallint", "bigint")):
        try:
            return int(float(s))
        except Exception:
            return None
    if any(x in t for x in ("real", "float", "double", "numeric", "decimal")):
        try:
            return float(s)
        except Exception:
            return None
    # otherwise keep as string
    return s


def _is_junction_table(t: TableDef) -> bool:
    # A junction table is typically all-FK (plus maybe a surrogate PK)
    non_key = [c for c in t.columns if c != t.pk and c not in t.fks]
    return len(t.fks) >= 2 and len(non_key) == 0


def _score_table_against_csv(t: TableDef, csv_fields_norm: dict[str, str]) -> int:
    score = 0
    for col in t.columns:
        if col == t.pk or col in t.fks:
            continue
        n = _norm(col)
        if not n:
            continue
        if n in csv_fields_norm:
            score += 3
            continue
        for k in csv_fields_norm.keys():
            if n in k or k in n:
                score += 1
                break
    return score


def generate_all_inserts_from_csv(
    *, sql_ddl: str, csv_bytes: bytes, max_workers: int = 4
) -> GeneratedInserts:
    """Best-effort: load ALL CSV rows into the normalized schema using heuristics.

    This is deterministic and runs locally (no model output tokens).
    """

    tables = parse_table_defs(sql_ddl)
    if not tables:
        raise ValueError("Could not parse any CREATE TABLE statements from SQL DDL")

    text = _decode_csv_bytes(csv_bytes)
    sample = text[:4096]
    dialect = _detect_dialect(sample)
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise ValueError("CSV has no header")

    csv_fields = list(reader.fieldnames)
    csv_fields_norm = {_norm(c): c for c in csv_fields}

    # Identify simple dimension tables: no FKs, and exactly one non-PK column.
    dim_tables: dict[str, tuple[str, str]] = {}  # table -> (pk, value_col)
    for t in tables.values():
        if t.fks:
            continue
        if not t.pk:
            continue
        candidates = [c for c in t.columns if c != t.pk]
        if len(candidates) != 1:
            continue
        dim_tables[t.name] = (t.pk, candidates[0])

    # Map each dimension table to a CSV column by name similarity.
    dim_csv_col: dict[str, str] = {}
    for table_name, (_pk, value_col) in dim_tables.items():
        tn = _norm(table_name)
        vc = _norm(value_col)
        chosen = None
        # exact match on table name
        for key, original in csv_fields_norm.items():
            if key == tn or key == vc:
                chosen = original
                break
        if chosen is None:
            # contains match
            for key, original in csv_fields_norm.items():
                if tn and tn in key:
                    chosen = original
                    break
        if chosen is not None:
            dim_csv_col[table_name] = chosen

    # Pick the primary table by overlap with CSV headers (avoids choosing a junction table).
    primary_table = max(tables.values(), key=lambda t: _score_table_against_csv(t, csv_fields_norm))
    if _score_table_against_csv(primary_table, csv_fields_norm) == 0:
        # fallback
        primary_table = max(tables.values(), key=lambda t: len(t.fks))

    junction_tables = [t for t in tables.values() if _is_junction_table(t)]

    # Prepare ID maps.
    dim_value_to_id: dict[str, dict[str, int]] = {t: {} for t in dim_tables}
    dim_next_id: dict[str, int] = {t: 1 for t in dim_tables}

    primary_rows: list[dict[str, Any]] = []
    junction_rows: dict[str, list[dict[str, Any]]] = {t.name: [] for t in junction_tables}

    # Map primary table non-FK columns to CSV columns.
    primary_csv_map: dict[str, str] = {}
    for col in primary_table.columns:
        if col == primary_table.pk or col in primary_table.fks:
            continue
        ncol = _norm(col)
        src = csv_fields_norm.get(ncol)
        if not src:
            for key, original in csv_fields_norm.items():
                if ncol and (ncol in key or key in ncol):
                    src = original
                    break
        if src:
            primary_csv_map[col] = src

    # Helper: allocate IDs for tables with integer-ish PKs.
    next_pk: dict[str, int] = {t.name: 1 for t in tables.values() if t.pk}

    # First pass: build dim maps + primary rows + junction rows
    for row in reader:
        # dims
        dim_ids_for_table: dict[str, int] = {}
        for dim_table, (_pk, _val_col) in dim_tables.items():
            if dim_table not in dim_csv_col:
                continue
            csv_col = dim_csv_col[dim_table]
            raw_val = (row.get(csv_col) or "").strip()
            if raw_val == "":
                continue
            m = dim_value_to_id[dim_table]
            if raw_val not in m:
                m[raw_val] = dim_next_id[dim_table]
                dim_next_id[dim_table] += 1
            dim_ids_for_table[dim_table] = m[raw_val]

        out: dict[str, Any] = {}

        # set PK
        if primary_table.pk:
            pk_col = primary_table.pk
            # map PK from CSV if possible (e.g., show_id)
            pk_src = csv_fields_norm.get(_norm(pk_col))
            if pk_src:
                out[pk_col] = _coerce_csv_value(
                    row.get(pk_src), sql_type=primary_table.col_types.get(pk_col, "")
                )
            else:
                out[pk_col] = next_pk[primary_table.name]
                next_pk[primary_table.name] += 1

        # fill columns
        for col in primary_table.columns:
            if col == primary_table.pk:
                continue
            if col in primary_table.fks:
                ref_table = primary_table.fks[col]
                out[col] = dim_ids_for_table.get(ref_table)
                if out[col] is None and col in primary_table.not_null:
                    # create/assign an Unknown for that dim if possible
                    if ref_table in dim_tables:
                        m = dim_value_to_id[ref_table]
                        if "Unknown" not in m:
                            m["Unknown"] = dim_next_id[ref_table]
                            dim_next_id[ref_table] += 1
                        out[col] = m["Unknown"]
                continue

            src = primary_csv_map.get(col)
            if src:
                out[col] = _coerce_csv_value(
                    row.get(src), sql_type=primary_table.col_types.get(col, "")
                )

            if col not in out or out[col] is None:
                if col in primary_table.not_null:
                    out[col] = _sql_default_for_type(primary_table.col_types.get(col, ""))

        primary_rows.append(out)

        # junction tables
        primary_pk_val = out.get(primary_table.pk) if primary_table.pk else None
        for jt in junction_tables:
            # only handle junctions that connect to primary and/or dims
            fk_items = list(jt.fks.items())
            if not fk_items:
                continue

            row_out: dict[str, Any] = {}
            if jt.pk:
                row_out[jt.pk] = next_pk[jt.name]
                next_pk[jt.name] += 1

            ok = False
            for fk_col, ref_table in fk_items:
                if ref_table == primary_table.name and primary_pk_val is not None:
                    row_out[fk_col] = primary_pk_val
                    ok = True
                    continue
                if ref_table in dim_ids_for_table:
                    row_out[fk_col] = dim_ids_for_table[ref_table]
                    ok = True
                    continue

            if ok:
                junction_rows[jt.name].append(row_out)

    # Build inserts SQL.
    chunks: list[str] = []

    def emit_multi_insert(
        table: str, cols: list[str], rows: list[dict[str, Any]], batch: int = 500
    ) -> list[str]:
        if not rows:
            return []
        stmts: list[str] = []
        for i in range(0, len(rows), batch):
            part = rows[i : i + batch]
            values_sql = []
            for r in part:
                values_sql.append("(" + ",".join(_sql_value(r.get(c)) for c in cols) + ")")
            stmt = (
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES\n"  # nosec B608
                + ",\n".join(values_sql)
                + ";\n"
            )
            stmts.append(stmt)
        return stmts

    # emit dimension tables
    dim_inserts: list[tuple[str, list[str], list[dict[str, Any]]]] = []
    for table_name, (pk, value_col) in dim_tables.items():
        m = dim_value_to_id.get(table_name, {})
        if not m:
            continue
        rows = [{pk: _id, value_col: val} for val, _id in m.items()]
        dim_inserts.append((table_name, [pk, value_col], rows))

    # Do formatting in parallel (string building can be heavy).
    with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as ex:
        futures = []
        for table, cols, rows in dim_inserts:
            futures.append(ex.submit(emit_multi_insert, table, cols, rows))
        futures.append(
            ex.submit(emit_multi_insert, primary_table.name, primary_table.columns, primary_rows)
        )
        for jt in junction_tables:
            futures.append(
                ex.submit(emit_multi_insert, jt.name, jt.columns, junction_rows.get(jt.name, []))
            )

        for f in futures:
            for stmt in f.result():
                chunks.append(stmt)

    sql_text = "\n".join(chunks).encode("utf-8")
    gz_buf = io.BytesIO()
    with gzip.GzipFile(fileobj=gz_buf, mode="wb") as gz:
        gz.write(sql_text)

    return GeneratedInserts(sql_bytes=sql_text, gzip_bytes=gz_buf.getvalue())
