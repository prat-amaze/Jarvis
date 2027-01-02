"""Typed configuration, loaded from .env at the repo root."""

from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[1]

# LangSmith reads tracing vars from os.environ directly.
load_dotenv(REPO_ROOT / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    deepgram_api_key: str
    gemini_api_key: str | None = None  # Not used by dictation.
    cf_account_id: str | None = None  # Cloudflare Workers AI, for the act agent's model.
    cf_api_token: str | None = None
    tavily_api_key: str | None = None  # Search, for the web_search tool.

    # Trigger
    hotkey: str = "right ctrl"
    approval_hotkey: str = "right shift"  # Approves an irreversible tool during an act session.
    rejection_hotkey: str = "left shift"
    cancel_hotkey: str = "esc"  # Stops the current task, running or paused.
    max_utterance_seconds: int = 120

    # Deepgram
    model: str = "nova-3"
    language: str = "en-IN"
    target_rate: int = 16000
    keyterms: tuple[str, ...] = (
        "Jarvis",
        "Scribe",
    )

    # Paste
    paste_keystroke: str = "ctrl+v"
    paste_settle_ms: int = 100
    restore_delay_ms: int = 300

    # History
    history_size: int = 20  # The act loop's history window.


def load_settings() -> Settings:
    return Settings()


settings = load_settings()  # The shared settings object.
