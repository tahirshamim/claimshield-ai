"""One passing and one failing case per rule, using hand-built facts and no LLM."""

from datetime import date

import pytest

from claimshield.policy import check_claim, find_category, load_policy
from claimshield.schemas import ClaimFacts, DocType, Evidence, Fact

D = DocType


def fact(value, verified=True):
    return Fact(value=value, evidence=Evidence(quote=value, doc_id="D1", verified=verified))


def claim(**changes):
    """A complete emergency appendectomy claim that passes every rule."""
    base = dict(
        doc_types={D.discharge_summary, D.itemized_bill, D.operative_note, D.ultrasound_report,
                   D.emergency_note},
        admission_date=date(2026, 11, 2), discharge_date=date(2026, 11, 4),
        submission_date=date(2026, 11, 10), emergency=True, billed_amount=165000,
        patient_age=30, patient_gender="male", icd_codes=["K35.80"],
        diagnoses=[fact("Acute appendicitis")], procedures=[fact("Laparoscopic appendectomy")],
    )
    return ClaimFacts(**(base | changes))


def finding(facts, rule):
    found = [f for f in check_claim(facts).findings if f.rule_id == rule]
    assert len(found) == 1
    return found[0]


def medical(diagnosis, *docs, **changes):
    return claim(
        procedures=[], diagnoses=[fact(diagnosis)], emergency=False,
        doc_types={D.discharge_summary, D.itemized_bill, *docs}, **changes,
    )


def test_complete_claim_is_ready():
    result = check_claim(claim())
    assert result.ready and result.failed == []
    assert [f.rule_id for f in result.findings] == [f"R{n:02}" for n in range(1, 14)]
    assert all(f.checked for f in result.findings)
    assert result.summary == "Ready to submit ✅"


ALL_DOCS = claim().doc_types
KNEE = dict(
    procedures=[fact("Right total knee arthroplasty")], diagnoses=[fact("Osteoarthritis")],
    icd_codes=["M17.11"], emergency=False,
)

FAILING = {
    "R01": (claim(doc_types=ALL_DOCS - {D.itemized_bill}), "missing_document", "Itemized bill"),
    "R02": (claim(icd_codes=[]), "missing_field", "ICD-10 code"),
    "R03": (claim(submission_date=date(2026, 11, 20)), "late_submission", "Late submission"),
    "R04": (claim(procedures=[fact("Inguinal hernia repair")]), "not_covered", "Procedure not covered"),
    "R05": (claim(procedures=[fact("Cosmetic rhinoplasty")]), "excluded_treatment", "Excluded treatment"),
    "R06": (claim(**KNEE), "no_preapproval", "Pre-approval number"),
    "R07": (claim(discharge_date=date(2026, 11, 6)), "stay_over_limit", "Stay over limit without a reason"),
    "R08": (claim(billed_amount=180001), "amount_over_limit", "Amount over limit"),
    "R09": (claim(prior_approved_total=900000), "annual_limit_exceeded", "Annual limit exceeded"),
    "R10": (claim(doc_types=ALL_DOCS - {D.ultrasound_report}), "missing_document",
            "Ultrasound report or CT report"),
    "R11": (claim(icd_codes=["J18.9"]), "diagnosis_mismatch", "Diagnosis does not match the procedure"),
    "R12": (claim(discharge_date=date(2026, 11, 1)), "data_inconsistency", "Inconsistent claim details"),
    "R13": (claim(referenced_reports=[fact("Chest X-ray")]), "referenced_not_attached",
            "Chest X-ray report"),
}


@pytest.mark.parametrize("rule", FAILING)
def test_rule_fails(rule):
    facts, reason, item = FAILING[rule]
    result = finding(facts, rule)
    assert (result.passed, result.reason_key, result.items) == (False, reason, [item])
    summary = check_claim(facts).summary
    assert summary.startswith(("Missing: ", "Problems: ")) and item in summary and summary.endswith("❌")


@pytest.mark.parametrize("rule", [f"R{n:02}" for n in range(1, 14)])
def test_rule_passes(rule):
    assert finding(claim(), rule).passed


# Boundaries and special cases

def test_limits_are_inclusive():
    assert finding(claim(submission_date=date(2026, 11, 19)), "R03").passed
    assert finding(claim(discharge_date=date(2026, 11, 5)), "R07").passed
    assert finding(claim(billed_amount=180000), "R08").passed
    assert finding(claim(prior_approved_total=835000), "R09").passed


def test_dental_exclusion_has_accident_exception():
    dental = dict(procedures=[fact("Dental extraction")])
    assert not finding(claim(**dental, source_text="Caries"), "R05").passed
    assert not finding(claim(**dental, source_text="No history of trauma"), "R05").passed
    assert finding(claim(**dental, source_text="Injured in a road traffic accident"), "R05").passed


def test_removal_of_teeth_is_dental():
    assert not finding(claim(procedures=[fact("Removal of teeth 4 and 13")]), "R05").passed


def test_opd_visit_is_excluded_but_undated_operation_is_not():
    opd = claim(doc_types={D.consultation}, admission_date=None)
    assert "OPD" in finding(opd, "R05").message
    admitted = claim(
        doc_types={D.consultation}, admission_date=None,
        source_text="The patient has been admitted and treated for pneumonia.",
    )
    assert finding(admitted, "R05").passed
    assert finding(claim(admission_date=None), "R05").passed


def test_emergency_needs_note_but_not_preapproval():
    result = finding(claim(doc_types=ALL_DOCS - {D.emergency_note}), "R06")
    assert (result.reason_key, result.severity) == ("no_emergency_note", "medium")


def test_planned_surgery_with_preapproval_passes():
    assert finding(claim(**KNEE, pre_approval_number="PA-1"), "R06").passed


def test_justified_long_stay_is_low_severity_and_does_not_block():
    result = check_claim(claim(
        discharge_date=date(2026, 11, 8), stay_justification=fact("Wound infection needed IV antibiotics"),
    ))
    assert [f.reason_key for f in result.failed] == ["stay_over_limit_justified"]
    assert result.ready


def test_unverified_justification_is_not_accepted():
    facts = claim(discharge_date=date(2026, 11, 8), stay_justification=fact("Made up", verified=False))
    assert finding(facts, "R07").reason_key == "stay_over_limit"


def test_dialysis_limit_is_per_session():
    dialysis = dict(procedures=[fact("Hemodialysis")], billed_amount=24000)
    assert not finding(claim(**dialysis), "R08").passed
    assert finding(claim(**dialysis, sessions=3), "R08").passed


def test_dka_accepts_either_document():
    dka = "Diabetic ketoacidosis"
    assert not finding(medical(dka), "R10").passed
    assert finding(medical(dka, D.abg_report), "R10").passed


def test_delivery_for_male_patient_is_inconsistent():
    assert not finding(claim(procedures=[fact("Cesarean section")]), "R12").passed


def test_missing_data_is_not_checked_instead_of_crashing():
    empty = ClaimFacts(submission_date=date(2026, 11, 10))
    result = check_claim(empty)
    assert len(result.findings) == 13 and not result.ready
    assert not finding(empty, "R07").checked


def test_ai_outage_is_reported_as_unchecked_not_as_failure():
    result = check_claim(ClaimFacts(
        submission_date=date(2026, 11, 10), doc_types={D.discharge_summary, D.itemized_bill},
        details_available=False,
    ))
    assert result.failed == []
    assert not result.ready
    assert result.summary == "Checks are not complete ❌"


def test_attached_report_satisfies_reference():
    assert finding(claim(referenced_reports=[fact("Abdominal ultrasound")]), "R13").passed
    assert finding(claim(referenced_reports=[fact("CT scan")]), "R13").passed  # either is enough


def test_ai_suggested_category_is_used_only_without_a_match_and_is_labelled():
    unusual = claim(procedures=[fact("Removal of vermiform organ")], suggested_category="appendectomy")
    assert "AI suggestion" in finding(unusual, "R04").message
    assert find_category(claim(suggested_category="dialysis"), load_policy()) == "appendectomy"


@pytest.mark.parametrize(
    ("procedures", "diagnoses", "expected"),
    [
        (["Laparoscopic appendicectomy"], [], "appendectomy"),
        (["Laparoscopic cholecystectmy"], [], "cholecystectomy"),
        (["Left knee replacement"], [], "joint_replacement"),
        (["Low transverse cesarean section"], [], "c_section"),
        (["Coronary angiography", "Coronary stent placement"], [], "angioplasty"),
        ([], ["Atypical pneumonia, suspected viral"], "pneumonia"),
        (["Hernia repair"], ["Inguinal hernia", "Pneumonia"], None),
        (["Laparoscopic hernia repair"], [], None),
        (["Laparoscopy"], [], None),
        (["Urinary catheterization"], [], None),
        (["Hysterectomy"], ["Fibroids"], None),
        ([], ["Acute appendicitis"], None),
    ],
)
def test_category_matching(procedures, diagnoses, expected):
    facts = claim(procedures=[fact(p) for p in procedures], diagnoses=[fact(d) for d in diagnoses])
    assert find_category(facts, load_policy()) == expected


def test_every_policy_document_type_exists():
    policy = load_policy()
    names = set(policy["general"]["required_documents"])
    for rules in policy["procedures"].values():
        for needed in rules["extra_documents"]:
            names.update(needed if isinstance(needed, list) else [needed])
    for report in policy["referenced_reports"]:
        names.update(report["documents"])
    assert names <= {d.value for d in DocType}
