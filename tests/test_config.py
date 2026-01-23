"""Tests for bot configuration loading."""

import os
import pytest
from unittest.mock import patch

from bot.config import Settings, load_settings


def test_load_settings_success(monkeypatch):
    """Test loading settings with all required env vars."""
    monkeypatch.setenv("DISCORD_TOKEN", "test-token-123")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-456")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4")
    monkeypatch.setenv("CSV_PREVIEW_ROWS", "30")

    settings = load_settings()

    assert settings.discord_token == "test-token-123"
    assert settings.openai_api_key == "test-key-456"
    assert settings.openai_model == "gpt-4"
    assert settings.csv_preview_rows == 30


def test_load_settings_missing_discord_token(monkeypatch):
    """Test that missing DISCORD_TOKEN raises ValueError."""
    # Clear all relevant env vars
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.delenv("CSV_PREVIEW_ROWS", raising=False)
    
    # Mock load_dotenv to prevent loading from .env file
    with patch("bot.config.load_dotenv"):
        with pytest.raises(ValueError, match="DISCORD_TOKEN is required"):
            load_settings()


def test_load_settings_defaults(monkeypatch):
    """Test that default values are applied."""
    monkeypatch.setenv("DISCORD_TOKEN", "test-token")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.delenv("CSV_PREVIEW_ROWS", raising=False)
    
    # Mock load_dotenv to prevent loading from .env file
    with patch("bot.config.load_dotenv"):
        settings = load_settings()
        
        assert settings.discord_token == "test-token"
        assert settings.openai_api_key == ""  # Optional, defaults to empty
        assert settings.openai_model == "gpt-5.2"  # Default model
        assert settings.csv_preview_rows == 20  # Default preview rows


def test_load_settings_invalid_csv_preview_rows(monkeypatch):
    """Test that invalid CSV_PREVIEW_ROWS raises ValueError."""
    monkeypatch.setenv("DISCORD_TOKEN", "test-token")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("CSV_PREVIEW_ROWS", "not-a-number")

    with patch("bot.config.load_dotenv"):
        with pytest.raises(ValueError, match="CSV_PREVIEW_ROWS must be an integer"):
            load_settings()


def test_settings_is_frozen():
    """Test that Settings dataclass is immutable."""
    settings = Settings(
        discord_token="token",
        openai_api_key="key",
        openai_model="gpt-4",
        csv_preview_rows=20,
    )

    with pytest.raises(AttributeError):
        settings.discord_token = "new-token"  # type: ignore
