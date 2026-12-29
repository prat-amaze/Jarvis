"""Tests for src.config."""

import pytest

from config import Settings, load_settings


def test_load_settings_reads_env_file():
    settings = load_settings()
    assert settings.deepgram_api_key
    assert settings.hotkey == Settings.model_fields["hotkey"].default


def test_defaults_apply_when_env_is_absent(monkeypatch):
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    monkeypatch.delenv("HOTKEY", raising=False)
    settings = Settings(_env_file=None, deepgram_api_key="test-key")
    assert settings.hotkey == Settings.model_fields["hotkey"].default
    assert settings.model == "nova-3"
    assert settings.target_rate == 16000
    assert settings.paste_keystroke == "ctrl+v"


def test_missing_required_key_raises(monkeypatch):
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    with pytest.raises(Exception):
        Settings(_env_file=None)


def test_gemini_key_is_optional(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = Settings(_env_file=None, deepgram_api_key="test-key")
    assert settings.gemini_api_key is None


def test_module_level_settings_is_a_singleton():
    import config

    assert config.settings is config.settings
    assert isinstance(config.settings, Settings)
