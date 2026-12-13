from datetime import date

import pytest

from claimshield import llm
from claimshield.classify import classify_by_heading, classify_documents, suggest_category
from claimshield.extract import (
    extract_claim, parse_age, parse_amount, parse_date, quote_matches, verify_extraction,
)
from claimshield.schemas import ClaimExtraction, ClaimFacts, DocType, Evidence, Fact

TEXTS = {
    "D1": "Admitted on 02/11/2026 with acute appendicitis.\nDischarged 04/11/2026.",
    "D2": "ITEMIZED BILL\nTotal: PKR 165,500",
}


def fact(value, quote, doc_id="D1"):
    return Fact(value=value, confidence=0.9, evidence=Evidence(quote=quote, doc_id=doc_id, verified=True))


def test_verbatim_quote_is_verified_and_wrong_document_is_corrected():
    result = verify_extraction(
        ClaimExtraction(diagnoses=[fact("Acute appendicitis", "acute  Appendicitis", "D2")]), TEXTS
    )
    assert result.diagnoses[0].evidence.verified
    assert result.diagnoses[0].evidence.doc_id == "D1"


def test_invented_quote_is_not_verified_even_if_llm_says_so():
    result = verify_extraction(
        ClaimExtraction(diagnoses=[fact("Pneumonia", "patient has lobar pneumonia")]), TEXTS
    )
    assert not result.diagnoses[0].evidence.verified


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("Discharged 04/11/2026", True),
        ("Admited on 02/11/2026 with acute apendicitis", True),  # OCR typos
        ("Discharged 05/11/2026", False),  # different number
        ("", False),
    ],
)
def test_quote_matching(quote, expected):
    assert quote_matches(quote, TEXTS["D1"]) is expected


def test_long_quote_does_not_match_short_document():
    assert not quote_matches("Total: PKR 165,500 for a very long invented sentence", "PKR 165,500")


def test_value_must_agree_with_its_quote():
    result = verify_extraction(
        ClaimExtraction(
            admission_date=fact("2026-11-02", "Admitted on 02/11/2026"),
            discharge_date=fact("2026-11-09", "Discharged 04/11/2026"),
            billed_amount_pkr=fact("999999", "Total: PKR 165,500", "D2"),
        ),
        TEXTS,
    )
    assert result.admission_date.evidence.verified
    assert not result.discharge_date.evidence.verified
    assert not result.billed_amount_pkr.evidence.verified


def test_empty_values_become_not_found():
    result = verify_extraction(
        ClaimExtraction(patient_age=Fact(value="null"), procedures=[Fact(value=""), Fact()]), TEXTS
    )
    assert result.patient_age.value is None
    assert result.procedures == []


def test_parsers():
    assert parse_date("2026-11-02") == date(2026, 11, 2)
    assert parse_date("sometime") is None
    assert parse_amount("PKR 1,65,500.50") == 165500.5
    assert parse_amount(None) is None
    assert parse_age("45 years") == 45
    assert parse_age("6 months") == 0.5


@pytest.mark.parametrize(
    ("admitted", "discharged", "days"),
    [
        (date(2026, 11, 2), date(2026, 11, 4), 2),
        (date(2026, 2, 27), date(2026, 3, 1), 2),
        (date(2026, 11, 2), date(2026, 11, 2), 0),
        (None, date(2026, 11, 2), None),
    ],
)
def test_length_of_stay(admitted, discharged, days):
    facts = ClaimFacts(
        submission_date=date(2026, 12, 1), admission_date=admitted, discharge_date=discharged
    )
    assert facts.length_of_stay == days


def respond(monkeypatch, answer):
    monkeypatch.setattr(llm, "_call_gemini", lambda *args: answer)


def test_extract_claim_verifies_llm_answer(monkeypatch):
    respond(monkeypatch, '{"diagnoses": [{"value": "Appendicitis", "confidence": 1, "evidence":'
                         ' {"quote": "acute appendicitis", "doc_id": "D1"}}]}')
    result = extract_claim(TEXTS)
    assert result.diagnoses[0].evidence.verified
    assert result.admission_date.value is None


def test_classify_fills_documents_the_llm_forgot(monkeypatch):
    respond(monkeypatch, '{"documents": [{"doc_id": "D1", "types": ["discharge_summary"]},'
                         ' {"doc_id": "D9", "types": ["ecg"]}]}')
    assert classify_documents(TEXTS) == {
        "D1": {DocType.discharge_summary}, "D2": {DocType.itemized_bill},
    }


def test_heading_classifier():
    assert classify_by_heading("CHEST X-RAY REPORT\nClear") == {DocType.chest_xray}
    assert classify_by_heading("Hello") == {DocType.other}


def test_category_suggestion_only_accepts_policy_keys(monkeypatch):
    policy = {"procedures": {"dialysis": {"label": "Dialysis"}}}
    respond(monkeypatch, '{"category": "brain_surgery"}')
    assert suggest_category([Fact(value="x")], [], policy) is None
