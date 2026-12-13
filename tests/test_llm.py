import pytest
from pydantic import BaseModel

from claimshield import db, llm


class Answer(BaseModel):
    word: str


class ProviderError(Exception):
    def __init__(self, status_code=None):
        super().__init__("secret request content")
        self.status_code = status_code


def fake(monkeypatch, name, *results):
    """Replace a provider; each call returns or raises the next result (last one repeats)."""
    calls = []

    def call(model, prompt, schema, images):
        result = results[min(len(calls), len(results) - 1)]
        calls.append(model)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(llm, f"_call_{name}", call)
    return calls


def audit_rows():
    with db.connect() as conn:
        return conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()


def test_gemini_success_is_cached_and_audited(monkeypatch):
    calls = fake(monkeypatch, "gemini", '{"word": "ok"}')
    for _ in range(2):
        assert llm.generate_json("p", Answer, purpose="extract").word == "ok"
    assert calls == ["gemini-text"]
    assert [(r["action"], r["provider"], r["cached"]) for r in audit_rows()] == [
        ("extract", "gemini", 0), ("extract", "gemini", 1),
    ]


@pytest.mark.parametrize("bad", [ProviderError(429), ProviderError(503), "not json", "{}"])
def test_retryable_failures_retry_then_use_groq(monkeypatch, bad):
    gemini = fake(monkeypatch, "gemini", bad)
    fake(monkeypatch, "groq", '{"word": "groq"}')
    assert llm.generate_json("p", Answer, purpose="extract").word == "groq"
    assert len(gemini) == 3
    assert [r["fallback_used"] for r in audit_rows()] == [0, 0, 0, 1]


def test_retry_can_succeed(monkeypatch):
    fake(monkeypatch, "gemini", ProviderError(503), '{"word": "ok"}')
    assert llm.generate_json("p", Answer, purpose="extract").word == "ok"


def test_timeout_goes_straight_to_groq_and_starts_cooldown(monkeypatch):
    gemini = fake(monkeypatch, "gemini", TimeoutError())
    fake(monkeypatch, "groq", '{"word": "groq"}')
    llm.generate_json("first", Answer, purpose="extract")
    llm.generate_json("second", Answer, purpose="extract")
    assert len(gemini) == 1


def test_model_in_cooldown_is_still_tried_when_the_other_fails(monkeypatch):
    fake(monkeypatch, "gemini", TimeoutError(), '{"word": "recovered"}')
    fake(monkeypatch, "groq", '{"word": "groq"}', ProviderError(413))
    assert llm.generate_json("first", Answer, purpose="extract").word == "groq"
    assert llm.generate_json("second", Answer, purpose="extract").word == "recovered"


def test_all_providers_down_raises_safe_error(monkeypatch):
    fake(monkeypatch, "gemini", ProviderError(401))
    fake(monkeypatch, "groq", ProviderError(500))
    with pytest.raises(llm.LLMError) as caught:
        llm.generate_json("p", Answer, purpose="extract")
    assert "secret" not in str(caught.value)
    assert all("secret" not in r["output_json"] for r in audit_rows())


def test_images_use_vision_model_only_and_transcript_is_not_audited(monkeypatch):
    calls = fake(monkeypatch, "gemini", '{"word": "Patient Name"}')
    llm.generate_json("p", Answer, images=[b"jpeg"], purpose="ocr")
    assert calls == ["gemini-vision"]
    assert "Patient" not in audit_rows()[0]["output_json"]


def test_image_failure_does_not_call_groq(monkeypatch):
    fake(monkeypatch, "gemini", TimeoutError())
    groq_calls = fake(monkeypatch, "groq", '{"word": "x"}')
    with pytest.raises(llm.LLMError):
        llm.generate_json("p", Answer, images=[b"jpeg"], purpose="ocr")
    assert groq_calls == []


def test_missing_configuration_raises_llm_error(monkeypatch):
    for name in ("GEMINI_MODEL", "GROQ_MODEL"):
        monkeypatch.setenv(name, "")
    monkeypatch.setattr("claimshield.config.st.secrets", {})
    with pytest.raises(llm.LLMError, match="configured"):
        llm.generate_json("p", Answer, purpose="extract")
