import pytest

from claimshield import config, llm


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    """Use a temporary database and fake settings so tests never call a real provider."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    for name in ("GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.setenv(name, "fake-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-text")
    monkeypatch.setenv("GEMINI_VISION_MODEL", "gemini-vision")
    monkeypatch.setenv("GROQ_MODEL", "groq-text")
    monkeypatch.setattr(llm, "BACKOFF_SECONDS", (0, 0))
    monkeypatch.setattr(llm, "_cooldown_until", {})

    def blocked(*args):
        raise AssertionError("test tried to call a real LLM")

    monkeypatch.setattr(llm, "_call_gemini", blocked)
    monkeypatch.setattr(llm, "_call_groq", blocked)
