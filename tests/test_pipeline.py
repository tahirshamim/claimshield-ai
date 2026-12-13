import json
from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from claimshield import db, llm, pipeline
from claimshield.config import ROOT
from claimshield.ingest import IngestError
from claimshield.pipeline import ClaimForm, find_icd_codes, prior_approved_total, run_checks
from claimshield.samples import list_samples
from claimshield.schemas import Evidence, IcdSuggestion
from claimshield.ui import plain

FORM = ClaimForm(submission_date=date(2026, 11, 12), emergency=True)
PACK_A = "A. Emergency appendectomy, complete file"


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


def test_complete_sample_is_ready_and_no_personal_data_is_sent(fake_llm):
    result = run_checks(list_samples()[PACK_A].files(), FORM)
    assert result.policy.summary == "Ready to submit ✅"
    assert result.facts.billed_amount == 165500
    assert result.facts.icd_codes == ["K35.80"]
    for secret in ("Ahmed", "Khan", "Omar", "10021", "0000000"):
        assert all(secret not in prompt for prompt in fake_llm)


def test_llm_outage_keeps_deterministic_checks(monkeypatch):
    def down(*args, **kwargs):
        raise llm.LLMError("AI down.")

    monkeypatch.setattr(llm, "generate_json", down)
    result = run_checks(list_samples()[PACK_A].files(), FORM)
    assert len(result.errors) == 2
    assert next(f for f in result.policy.findings if f.rule_id == "R01").passed
    assert not result.policy.ready


def test_unverified_facts_do_not_decide_checks(monkeypatch):
    answer = json.dumps({"pre_approval_number": quote("PA-99", "Approval PA-99 granted")})
    monkeypatch.setattr(
        llm, "_call_gemini",
        lambda m, p, schema, i: '{"documents": []}' if schema["title"] == "_Classification" else answer,
    )
    result = run_checks([("a.txt", b"DISCHARGE SUMMARY")], FORM)
    assert result.facts.pre_approval_number is None


def test_bad_file_is_skipped_but_all_bad_files_raise(fake_llm):
    result = run_checks([("a.exe", b"x"), ("b.txt", b"DISCHARGE SUMMARY")], FORM)
    assert list(result.documents) == ["D1"] and "a.exe" in result.warnings[0]
    with pytest.raises(IngestError):
        run_checks([("a.exe", b"x")], FORM)


def test_icd_codes_are_read_only_next_to_the_word_icd():
    assert find_icd_codes(["ICD-10 Code: K35.80", "Vitamin B12 and ICD 10 CM: E10.10"]) == ["K35.80", "E10.10"]
    assert find_icd_codes(["Vitamin B12, T10 fracture"]) == []


def test_prior_total_counts_paid_claims_of_the_year(tmp_path, monkeypatch):
    path = tmp_path / "history.csv"
    path.write_text(
        "patient_ref,amount,status,admission_date\nPT-1,100,paid,2026-01-01\n"
        "PT-1,50,rejected,2026-01-01\nPT-1,70,paid,2025-01-01\nPT-2,9,paid,2026-01-01\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(pipeline, "HISTORY_PATH", path)
    assert prior_approved_total("pt-1", 2026) == 100
    assert prior_approved_total("", 2026) == 0


def test_document_text_is_escaped():
    assert plain("<b>*x*</b> $1") == r"\<b\>\*x\*\</b\> \$1"


def test_user_can_run_a_sample_from_the_page(fake_llm):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.switch_page("pages/1_New_Claim.py").run()
    app.selectbox(key="sample").select(PACK_A).run()
    app.button[0].click().run()
    assert not app.exception
    assert app.title[0].value == "Claim Review"
    assert "Ready to submit" in app.success[0].value


def test_run_without_files_shows_message():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.switch_page("pages/1_New_Claim.py").run()
    app.button[0].click().run()
    assert not app.exception
    assert "Add at least one document" in app.error[0].value


def test_confirming_a_code_rechecks_the_claim_and_is_logged(fake_llm):
    claim = run_checks(list_samples()[PACK_A].files(), FORM)
    assert claim.risk.level == "Low"
    pipeline.confirm_icd(claim, "J18.9")
    assert claim.icd_confirmed
    assert [f.rule_id for f in claim.policy.failed] == ["R11"]
    assert claim.risk.level == "Medium"
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM audit_log WHERE action = 'icd_override'").fetchone()
    assert json.loads(row["output_json"])["confirmed"] == "J18.9"


@pytest.mark.parametrize("code", ["Z99.99", "J18", ""])
def test_unknown_or_unbillable_codes_cannot_be_confirmed(fake_llm, code):
    claim = run_checks(list_samples()[PACK_A].files(), FORM)
    with pytest.raises(ValueError):
        pipeline.confirm_icd(claim, code)
    assert not claim.icd_confirmed


def test_code_outside_the_official_list_is_ignored_with_a_warning(fake_llm):
    form = ClaimForm(submission_date=date(2026, 11, 12), emergency=True, icd_code="K99.99")
    claim = run_checks(list_samples()[PACK_A].files(), form)
    assert claim.facts.icd_codes == ["K35.80"]
    assert any("K99.99" in w for w in claim.warnings)


def test_review_page_confirms_a_typed_code(fake_llm):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.session_state["claim"] = run_checks(list_samples()[PACK_A].files(), FORM)
    app.switch_page("pages/2_Claim_Review.py").run()
    assert not app.exception
    app.text_input[0].set_value("K35.890")
    app.button[0].click().run()
    assert not app.exception
    assert app.session_state["claim"].facts.icd_codes == ["K35.890"]


@pytest.mark.parametrize(("confidence", "used"), [(0.9, ["J18.9"]), (0.2, [])])
def test_low_confidence_code_waits_for_staff(fake_llm, monkeypatch, confidence, used):
    suggestion = IcdSuggestion(
        code="J18.9", description="Pneumonia", confidence=confidence, evidence=Evidence(quote="x")
    )
    monkeypatch.setattr(pipeline.icd, "suggest_icd", lambda extraction: (suggestion, None))
    claim = run_checks([("a.txt", b"DISCHARGE SUMMARY")], FORM)
    assert claim.facts.icd_codes == used
    assert claim.icd is suggestion
