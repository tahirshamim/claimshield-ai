"""Run one claim end to end: read, mask, classify, extract, code, check the policy, score risk."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from claimshield import audit, db, icd, llm, risk
from claimshield.classify import classify_by_heading, classify_documents, suggest_category
from claimshield.extract import (
    extract_claim, parse_age, parse_amount, parse_date, parse_gender,
)
from claimshield.ingest import Document, IngestError, ingest
from claimshield.policy import check_claim, find_category, load_policy
from claimshield.privacy import Masker
from claimshield.schemas import (
    ClaimExtraction, ClaimFacts, DocType, Fact, IcdSuggestion, PolicyResult, RiskResult,
)

ICD_IN_TEXT = re.compile(
    r"\bICD(?:[- ]?10)?(?:[- ]?CM)?\b[^\n]{0,20}?\b([A-TV-Z]\d[0-9A-Z](?:\.[0-9A-Z]{1,4})?)\b"
)


@dataclass
class ClaimForm:
    """Values staff enter. Empty ones are filled from verified facts in the documents."""

    submission_date: date
    panel: str = ""
    patient_ref: str = ""
    emergency: bool | None = None  # None = detect from the documents
    billed_amount: float | None = None
    pre_approval_number: str = ""
    icd_code: str = ""
    sessions: int = 1


@dataclass
class ClaimResult:
    form: ClaimForm
    documents: dict[str, Document]
    masked_texts: dict[str, str]
    doc_types: dict[str, set[DocType]]
    extraction: ClaimExtraction
    facts: ClaimFacts
    policy: PolicyResult
    risk: RiskResult
    masker: Masker  # holds the original names and numbers; local use only
    icd: IcdSuggestion | None = None
    icd_confirmed: bool = False
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def prior_approved_total(patient_ref: str, year: int) -> float:
    """Sum of this patient's paid claims in the year."""
    if not patient_ref.strip():
        return 0.0
    with db.connect() as conn:
        row = conn.execute(
            "SELECT TOTAL(billed_amount) FROM claims WHERE patient_ref = ? COLLATE NOCASE"
            " AND status = 'paid' AND substr(admission_date, 1, 4) = ?",
            (patient_ref.strip(), str(year)),
        ).fetchone()
    return row[0]


def find_icd_codes(texts: list[str]) -> list[str]:
    """Official ICD-10 codes that are written next to the word ICD in the documents."""
    found = dict.fromkeys(code for text in texts for code in ICD_IN_TEXT.findall(text))
    return [code for code in found if icd.lookup(code)]


def _verified(fact: Fact) -> str | None:
    """Only facts whose quote was found in a document may decide a policy check."""
    return fact.value if fact.evidence and fact.evidence.verified else None


def build_facts(
    form: ClaimForm, extraction: ClaimExtraction, doc_types: dict[str, set[DocType]],
    masked_texts: dict[str, str],
) -> ClaimFacts:
    texts = list(masked_texts.values())
    emergency = form.emergency
    if emergency is None:
        emergency = _verified(extraction.procedure_planned_or_emergency) == "emergency"
    admission = parse_date(_verified(extraction.admission_date))
    discharge = parse_date(_verified(extraction.discharge_date))
    amount = form.billed_amount
    if not amount:
        amount = parse_amount(_verified(extraction.billed_amount_pkr))
    typed_code = icd.normalize_code(form.icd_code)
    return ClaimFacts(
        doc_types=set().union(*doc_types.values()),
        submission_date=form.submission_date,
        admission_date=admission,
        discharge_date=discharge,
        emergency=emergency,
        pre_approval_number=form.pre_approval_number.strip()
        or _verified(extraction.pre_approval_number),
        billed_amount=amount,
        sessions=form.sessions,
        patient_age=parse_age(_verified(extraction.patient_age)),
        patient_gender=parse_gender(_verified(extraction.patient_gender)),
        icd_codes=[typed_code] if icd.lookup(typed_code) else find_icd_codes(texts),
        diagnoses=extraction.diagnoses,
        procedures=extraction.procedures,
        stay_justification=extraction.stay_justification,
        referenced_reports=extraction.referenced_reports,
        prior_approved_total=prior_approved_total(
            form.patient_ref, (admission or discharge or form.submission_date).year
        ),
        source_text="\n".join(texts),
    )


def run_checks(
    files: list[tuple[str, bytes]], form: ClaimForm,
    on_step: Callable[[str], None] = lambda _: None, claim_id: int | None = None,
) -> ClaimResult:
    """Raises IngestError only if no file could be read. LLM failures are reported in `errors`."""
    warnings: list[str] = []
    errors: list[str] = []

    on_step("Reading documents")
    documents: dict[str, Document] = {}
    for name, data in files:
        try:
            doc = ingest(name, data, claim_id)
        except IngestError as error:
            warnings.append(str(error))
            continue
        documents[f"D{len(documents) + 1}"] = doc
        warnings += [f"{name}: {text}" for text in doc.warnings]
    if not documents:
        raise IngestError(" ".join(warnings) or "Add at least one document.")

    on_step("Masking personal data")
    masker = Masker()
    masked = dict(zip(documents, masker.mask_all([d.text for d in documents.values()])))
    readable = {doc_id: text for doc_id, text in masked.items() if text}

    on_step("Detecting document types")
    doc_types = {
        doc_id: classify_by_heading(masked[doc_id], doc.filename)
        for doc_id, doc in documents.items()
    }
    extraction = ClaimExtraction()
    details_available = bool(readable)
    if readable:
        try:
            doc_types |= classify_documents(readable, claim_id)
        except llm.LLMError as error:
            errors.append(f"Document types were detected from headings only. {error}")

        on_step("Extracting claim details with evidence")
        try:
            extraction = extract_claim(readable, claim_id)
        except llm.LLMError as error:
            errors.append(f"Claim details could not be extracted. {error}")
            details_available = False

    on_step("Finding the ICD-10 code")
    suggestion, problem = icd.suggest_icd(extraction, claim_id)
    if problem:
        errors.append(f"The ICD-10 code is only a text match. {problem}")
    if form.icd_code.strip() and not icd.lookup(form.icd_code):
        warnings.append(f"{form.icd_code} is not in the ICD-10-CM FY2027 list, so it was not used.")

    on_step("Checking the panel policy")
    facts = build_facts(form, extraction, doc_types, masked)
    if not facts.icd_codes and suggestion and suggestion.confidence >= icd.MIN_AUTO_CONFIDENCE:
        facts.icd_codes = [suggestion.code]
    facts.details_available = details_available
    policy = load_policy()
    if facts.procedures and find_category(facts, policy) is None:
        try:
            facts.suggested_category = suggest_category(
                facts.procedures, facts.diagnoses, policy, claim_id
            )
        except llm.LLMError as error:
            errors.append(f"The procedure could not be matched by AI. {error}")
    result = check_claim(facts, policy)
    return ClaimResult(
        form, documents, masked, doc_types, extraction, facts, result, risk.score(result, policy),
        masker, suggestion, warnings=warnings, errors=errors,
    )


def confirm_icd(claim: ClaimResult, code: str, actor: str = "staff", claim_id: int | None = None) -> None:
    """Staff accept or change the code. Policy and risk are checked again, and it is logged."""
    code = icd.normalize_code(code)
    if not icd.is_billable(code):
        raise ValueError(f"{code} is not a billable ICD-10-CM FY2027 main diagnosis code.")
    suggested = claim.icd.code if claim.icd else None
    claim.facts.icd_codes = [code]
    claim.icd_confirmed = True
    claim.policy = check_claim(claim.facts)
    claim.risk = risk.score(claim.policy)
    audit.log_event(
        "icd_confirm" if code == suggested else "icd_override", actor=actor,
        claim_id=claim_id, output_json=json.dumps({"suggested": suggested, "confirmed": code}),
    )
