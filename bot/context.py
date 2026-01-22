from __future__ import annotations

from dataclasses import dataclass, field

from bot.services.csv_service import CsvPreview


@dataclass
class ChannelContext:
    csv_preview: CsvPreview | None = None
    csv_bytes: bytes | None = None
    csv_filename: str | None = None
    last_mermaid: str | None = None
    last_sql: str | None = None
    messages: list[dict[str, str]] = field(default_factory=list)
