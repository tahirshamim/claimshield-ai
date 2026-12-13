import pytest

from claimshield import llm
from claimshield.privacy import Masker
from tests.test_llm import Answer


def mask(text):
    return Masker().mask(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CNIC 00000-0000000-0", "CNIC [ID_1]"),
        ("CNIC 0000000000000", "CNIC [ID_1]"),
        ("Call 0300-0000000", "Call [PHONE_1]"),
        ("Call +92 300 0000000", "Call [PHONE_1]"),
        ("Mail test.user@example.com now", "Mail [EMAIL_1] now"),
        ("MR No: MR-00123", "MR No: [ID_1]"),
        ("MRN 445566", "MRN [ID_1]"),
        ("Medical Record Number: A-9981", "Medical Record Number: [ID_1]"),
        ("DOB: 01/02/1980", "DOB: [DOB_1]"),
        ("Date of Birth: 1 March 1980", "Date of Birth: [DOB_1]"),
    ],
)
def test_identifiers_are_masked(text, expected):
    assert mask(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Patient Name: Ahmed Khan", "Patient Name: [PATIENT_1]"),
        ("PATIENT NAME: AHMED KHAN", "PATIENT NAME: [PATIENT_1]"),
        ("patient name: ahmed khan", "patient name: [PATIENT_1]"),
        ("Patient Name:\nAhmed Khan", "Patient Name:\n[PATIENT_1]"),
        ("Name: Ahmed Khan Age: 45", "Name: [PATIENT_1] Age: 45"),
        ("Patient: A. Khan", "Patient: [PATIENT_1]"),
        ("Mrs. Sara Ali was admitted", "Mrs. [PATIENT_1] was admitted"),
        ("Ahmed S/O Bilal Khan", "Ahmed S/O [PATIENT_1]"),
        ("Seen by Dr. Omar Farooq. The patient", "Seen by Dr. [DOCTOR_1]. The patient"),
        ("مریض کا نام: احمد خان", "مریض کا نام: [PATIENT_1]"),
    ],
)
def test_names_are_masked(text, expected):
    assert mask(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Patient: 45-year-old male with fever",
        "Patient Name:\nChief Complaint: pain",
        "Procedure Name: Laparoscopic Appendectomy",
        "MR angiography of the brain",
        "Admitted to hospital 2026-11-02",
        "MRI 2026-11-02 showed no lesion",
        "Admission: 2026-11-02 Discharge: 2026-11-04",
        "Billed amount: PKR 165,500",
        "WBC 14.2 x10^9/L, BP 120/80",
    ],
)
def test_clinical_text_is_unchanged(text):
    assert mask(text) == text


def test_later_mentions_use_the_same_placeholder():
    masked = mask("Patient Name: Ahmed Khan\nMr. Khan is stable.\nAhmed was discharged.")
    assert masked == (
        "Patient Name: [PATIENT_1]\nMr. [PATIENT_1] is stable.\n[PATIENT_1] was discharged."
    )


def test_names_found_in_one_document_are_masked_in_the_others():
    masker = Masker()
    masked = masker.mask_all(["AHMED KHAN, ward 3", "Patient Name: Ahmed Khan"])
    assert masked[0] == "[PATIENT_1], ward 3"


def test_no_personal_data_is_left_in_a_full_record():
    record = """DISCHARGE SUMMARY
Patient Name: Ahmed Khan    MR No: MR-00123
S/O: Bilal Khan  CNIC: 00000-0000000-0
Phone: 0300-0000000  DOB: 01/02/1980
Mr. Khan, 46 year old male, was admitted 2026-11-02 under Dr. Omar Farooq.
Diagnosis: Acute appendicitis"""
    masked = mask(record)
    secrets = ["Ahmed", "Khan", "Bilal", "00123", "0000000", "0300", "1980", "Omar", "Farooq"]
    assert [word for word in secrets if word in masked] == []
    for kept in ("46 year old male", "2026-11-02", "Acute appendicitis"):
        assert kept in masked
    assert masked.count("\n") == record.count("\n")


def test_masking_is_repeatable_and_reversible():
    text = "Name: Ahmed Khan\nCNIC: 00000-0000000-0\nPhone: 0300-0000000"
    masker = Masker()
    masked = masker.mask(text)
    assert masker.mask(masked) == masked
    assert masker.unmask(masked) == text


def test_llm_client_removes_identifiers_even_if_caller_forgot(monkeypatch):
    sent = []

    def call(model, prompt, schema, images):
        sent.append(prompt)
        return '{"word": "ok"}'

    monkeypatch.setattr(llm, "_call_gemini", call)
    llm.generate_json("CNIC 00000-0000000-0, 0300-0000000", Answer, purpose="extract")
    assert sent == ["CNIC [ID], [PHONE]"]
