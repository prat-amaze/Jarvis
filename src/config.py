"""Typed configuration, loaded from .env at the repo root."""

from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[1]

# pydantic-settings reads .env into the object only, but LangSmith reads
# os.environ, so the tracing vars have to be put there explicitly.
load_dotenv(REPO_ROOT / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    deepgram_api_key: str
    # Not used by dictation. Kept so the rewrite slice does not need to touch
    # the config module.
    gemini_api_key: str | None = None

    # Trigger
    hotkey: str = "right alt"
    # One-shot key that approves an irreversible command during an act session.
    approval_hotkey: str = "right shift"
    max_utterance_seconds: int = 120

    # Deepgram
    model: str = "nova-3"
    language: str = "en"
    target_rate: int = 16000
    keyterms: tuple[str, ...] = (
        "Jarvis",
        "LangGraph",
        "LangChain",
        "ChromaDB",
        "FastAPI",
        "Databricks",
        "RAG",
    )

    # Paste
    paste_keystroke: str = "ctrl+v"
    paste_settle_ms: int = 100
    restore_delay_ms: int = 300
 
    # History
    # The router's window. The router only needs enough to tell an elliptical
    # follow-up apart, so this is deliberately much smaller than the executor's.
    router_history_turns: int = 2
    # The executor's window: the act loop's session context.
    history_size: int = 20

    # Path to the exported memory folder to import from on first run.
    external_memory: Path = Path(r"C:\Users\praty\Downloads\Memory")


def load_settings() -> Settings:
    return Settings()


# The one shared settings object, read from .env at import time.
settings = load_settings()
