import json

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


def quote(value, text):
    return {"value": value, "confidence": 0.9, "evidence": {"quote": text, "doc_id": None}}


@pytest.fixture
def fake_llm(monkeypatch):
    """Answer like a good LLM would for the appendectomy pack."""
    prompts = []

    def call(model, prompt, schema, images):
        prompts.append(prompt)
        if schema["title"] == "_Classification":
            return '{"documents": []}'  # falls back to headings
        return json.dumps({
            "patient_gender": quote("male", "Sex: Male"),
            "admission_date": quote("2026-11-02", "Date of Admission: 2026-11-02"),
            "discharge_date": quote("2026-11-04", "Date of Discharge: 2026-11-04"),
            "diagnoses": [quote("Acute appendicitis", "Acute appendicitis")],
            "procedures": [quote("Laparoscopic appendectomy", "laparoscopic appendectomy")],
            "billed_amount_pkr": quote("165500", "TOTAL BILLED AMOUNT (PKR) 165,500"),
            "referenced_reports": [quote("Ultrasound", "Ultrasound abdomen showed")],
        })

    monkeypatch.setattr(llm, "_call_gemini", call)
    return prompts
