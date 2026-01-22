from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    discord_token: str
    openai_api_key: str
    openai_model: str
    csv_preview_rows: int


def load_settings() -> Settings:
    load_dotenv()

    discord_token = os.getenv("DISCORD_TOKEN", "").strip()
    openai_api_key = os.getenv("OPENAI_API_KEY", "").strip()
    openai_model = os.getenv("OPENAI_MODEL", "gpt-5.2").strip() or "gpt-5.2"

    csv_preview_rows_raw = os.getenv("CSV_PREVIEW_ROWS", "20").strip() or "20"
    try:
        csv_preview_rows = int(csv_preview_rows_raw)
    except ValueError as exc:
        raise ValueError("CSV_PREVIEW_ROWS must be an integer") from exc

    if not discord_token:
        raise ValueError("DISCORD_TOKEN is required")

    # OpenAI is used for schema generation; we allow boot without it for early stages.
    # Later stages will require it.

    return Settings(
        discord_token=discord_token,
        openai_api_key=openai_api_key,
        openai_model=openai_model,
        csv_preview_rows=csv_preview_rows,
    )
