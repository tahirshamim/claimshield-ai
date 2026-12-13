import json

import pytest

from claimshield import icd, llm
from claimshield.schemas import ClaimExtraction, Evidence, Fact


def extraction(diagnosis, verified=True):
    return ClaimExtraction(diagnoses=[
        Fact(value=diagnosis, evidence=Evidence(quote=diagnosis, doc_id="D1", verified=verified))
    ])


def respond(monkeypatch, phrases, choice):
    def call(model, prompt, schema, images):
        return json.dumps({"phrases": phrases} if schema["title"] == "_Phrases" else choice)

    monkeypatch.setattr(llm, "_call_gemini", call)


def choice(code, **extra):
    return {"code": code, "confidence": 0.9, "rationale": "Fits.", **extra}


@pytest.mark.parametrize(
    ("code", "description"),
    [
        ("K35.80", "Unspecified acute appendicitis"),
        ("k3580", "Unspecified acute appendicitis"),
        ("J18.9", "Pneumonia, unspecified organism"),
        ("Z99.99", None),
        ("", None),
    ],
)
def test_lookup(code, description):
    assert icd.lookup(code) == description


def test_category_headings_are_known_but_not_billable():
    assert icd.lookup("J18") and not icd.is_billable("J18")
    assert icd.is_billable("J18.9")


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("Unspecified acute appendicitis", "K35.80"),
        ("Pneumonia, unspecified organism", "J18.9"),
        ("Unilateral primary osteoarthritis right knee", "M17.11"),
        ("End stage renal disease", "N18.6"),
        ("Type 1 diabetes with ketoacidosis without coma", "E10.10"),
        ("Non-ST elevation myocardial infarction", "I21.4"),
    ],
)
def test_candidates_contain_the_right_code_near_the_top(phrase, expected):
    assert expected in [code for code, _ in icd.find_candidates([phrase])[:5]]


def test_candidates_are_all_billable_and_limited():
    found = icd.find_candidates(["fracture of femur", "pain"], limit=20)
    assert len(found) == 20
    assert all(icd.is_billable(code) for code, _ in found)


def test_gestation_weeks_are_never_offered_as_main_diagnosis():
    found = icd.find_candidates(["38 weeks gestation of pregnancy"])
    assert not [code for code, _ in found if code.startswith(icd.SECONDARY_ONLY)]


def test_llm_choice_from_the_list_is_used(monkeypatch):
    respond(monkeypatch, ["Pneumonia, unspecified organism"],
            choice("J18.9", alternatives=["J18.1", "X99.99"]))
    result, error = icd.suggest_icd(extraction("Pneumonia"))
    assert error is None
    assert (result.code, result.confidence) == ("J18.9", 0.9)
    assert len(result.alternatives) == 3
    assert "X99.99" not in [code for code, _ in result.alternatives]


@pytest.mark.parametrize("invented", ["J99.999", "K35.80"])  # unknown, and real but not offered
def test_code_outside_the_list_is_rejected(monkeypatch, invented):
    respond(monkeypatch, ["Pneumonia, unspecified organism"], choice(invented))
    result, _ = icd.suggest_icd(extraction("Pneumonia, unspecified organism"))
    assert (result.code, result.confidence) == ("J18.9", icd.FALLBACK_CONFIDENCE)


def test_unverified_evidence_lowers_confidence(monkeypatch):
    respond(monkeypatch, [], choice("J18.9"))
    result, _ = icd.suggest_icd(extraction("Pneumonia, unspecified organism", verified=False))
    assert result.confidence == icd.UNVERIFIED_CONFIDENCE


def test_llm_outage_still_gives_a_low_confidence_match(monkeypatch):
    def down(*args, **kwargs):
        raise llm.LLMError("AI down.")

    monkeypatch.setattr(llm, "generate_json", down)
    result, error = icd.suggest_icd(extraction("Unspecified acute appendicitis"))
    assert (result.code, result.confidence, error) == ("K35.80", icd.FALLBACK_CONFIDENCE, "AI down.")


def test_no_diagnosis_gives_no_code():
    assert icd.suggest_icd(ClaimExtraction()) == (None, None)
