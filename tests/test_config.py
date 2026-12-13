from claimshield import config


def test_environment_value_is_used(monkeypatch):
    monkeypatch.setattr(config.st, "secrets", {"GEMINI_MODEL": "from-secrets"})
    monkeypatch.setenv("GEMINI_MODEL", "from-env")
    assert config.get_setting("GEMINI_MODEL") == "from-env"


def test_blank_environment_falls_back_to_secrets(monkeypatch):
    monkeypatch.setattr(config.st, "secrets", {"GEMINI_MODEL": "from-secrets"})
    monkeypatch.setenv("GEMINI_MODEL", "")
    assert config.get_setting("GEMINI_MODEL") == "from-secrets"


def test_missing_setting_without_secrets_file_is_none():
    assert config.get_setting("CLAIMSHIELD_UNSET_SETTING") is None


def test_keys_are_hidden_from_repr(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-key")
    settings = config.get_settings()
    assert settings.gemini_api_key == "dummy-key"
    assert "dummy-key" not in repr(settings)
