"""Deterministic policy engine. Every limit and rule value comes from data/policy.yaml."""

import re
from functools import lru_cache

import yaml
from rapidfuzz import fuzz

from claimshield.config import POLICY_PATH
from claimshield.schemas import ClaimFacts, Fact, Finding, PolicyResult

CATEGORY_MATCH = 90

DOC_LABELS = {
    "itemized_bill": "Itemized bill", "ct_report": "CT report", "xray_report": "X-ray report",
    "chest_xray": "Chest X-ray", "ecg": "ECG", "cbc_report": "CBC report",
    "abg_report": "ABG report", "pre_approval": "Pre-approval letter",
}


@lru_cache(maxsize=1)
def load_policy() -> dict:
    with POLICY_PATH.open(encoding="utf-8") as file:
        return yaml.safe_load(file)


def doc_label(doc_type: str) -> str:
    return DOC_LABELS.get(doc_type, doc_type.replace("_", " ").capitalize())


def _norm(text: str | None) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", (text or "").lower()).split())


def _has_phrase(text: str | None, phrases: list[str]) -> bool:
    text = f" {_norm(text)} "
    return any(f" {_norm(p)} " in text for p in phrases)


def _has_unnegated_phrase(text: str, phrases: list[str]) -> bool:
    """Like _has_phrase, but ignores "no trauma", "denies any fall" and similar."""
    options = "|".join(re.escape(_norm(p)) for p in phrases)
    negated = re.compile(r"\b(?:no|not|denies|denied|without|negative)\b(?: \w+){0,3} ?$")
    text = _norm(text)
    return any(
        not negated.search(text[max(0, m.start() - 40) : m.start()])
        for m in re.finditer(rf"\b(?:{options})\b", text)
    )


def _matches_alias(name: str, aliases: list[str]) -> bool:
    if _has_phrase(name, aliases):
        return True
    name = _norm(name)
    for alias in map(_norm, aliases):
        if len(alias) < 6:
            continue  # short forms such as "pci" must match exactly
        # Subset matching ("knee replacement") needs two words, or single words match too much.
        score = fuzz.token_set_ratio if min(len(name.split()), len(alias.split())) > 1 else fuzz.ratio
        if score(name, alias) >= CATEGORY_MATCH:
            return True
    return False


def find_category(facts: ClaimFacts, policy: dict) -> str | None:
    """Match the treatment to a covered category. If several match, the costliest one wins."""
    categories = policy["procedures"]

    def best(items: list[Fact], keys: list[str]) -> str | None:
        hits = [k for k in keys for f in items if _matches_alias(f.value or "", categories[k]["aliases"])]
        return max(hits, key=lambda k: categories[k]["max_amount"]) if hits else None

    by_procedure = best(facts.procedures, list(categories))
    if by_procedure:
        return by_procedure
    # Medical admissions (pneumonia, DKA) have no procedure, so use the diagnosis. If some other
    # procedure was done, only the main diagnosis counts.
    diagnoses = facts.diagnoses[:1] if facts.procedures else facts.diagnoses
    return best(diagnoses, [k for k, c in categories.items() if not c["is_surgery"]])


def check_claim(facts: ClaimFacts, policy: dict | None = None) -> PolicyResult:
    """Run rules R01-R13 and return every finding, passed or failed."""
    policy = policy or load_policy()
    general = policy["general"]
    reasons = policy["rejection_reasons"]
    category = find_category(facts, policy)
    suggested = False
    if category is None and facts.suggested_category in policy["procedures"]:
        category, suggested = facts.suggested_category, True
    rules = policy["procedures"].get(category) if category else None
    attached = {d.value for d in facts.doc_types}
    stay = facts.length_of_stay
    findings: list[Finding] = []

    def ok(rule: str, reason: str, message: str) -> None:
        findings.append(Finding(
            rule_id=rule, reason_key=reason, severity=reasons[reason]["severity"],
            passed=True, message=message,
        ))

    def skip(rule: str, reason: str, message: str) -> None:
        ok(rule, reason, message)
        findings[-1].checked = False

    def fail(rule: str, reason: str, message: str, items: list[str], sources=()) -> None:
        findings.append(Finding(
            rule_id=rule, reason_key=reason, severity=reasons[reason]["severity"], passed=False,
            message=message, items=items, evidence=[f.evidence for f in sources if f.evidence],
        ))

    # R01 documents needed for every claim
    missing = [doc_label(d) for d in general["required_documents"] if d not in attached]
    if missing:
        fail("R01", "missing_document", f"Attach: {', '.join(missing)}.", missing)
    else:
        ok("R01", "missing_document", "Discharge summary and itemized bill are attached.")

    # R02 required fields
    present = {
        "icd10_code": bool(facts.icd_codes),
        "admission_date": facts.admission_date is not None,
        "discharge_date": facts.discharge_date is not None,
    }
    labels = {
        "icd10_code": "ICD-10 code", "admission_date": "Admission date",
        "discharge_date": "Discharge date",
    }
    missing = [labels[name] for name in general["required_fields"] if not present[name]]
    if not facts.details_available:
        skip("R02", "missing_field", "Dates and diagnosis could not be read because the AI is unavailable.")
    elif missing:
        fail("R02", "missing_field", f"Not found: {', '.join(missing)}.", missing)
    else:
        ok("R02", "missing_field", "ICD-10 code, admission date and discharge date are present.")

    # R03 submission window
    window = general["submission_window_days"]
    if facts.discharge_date is None:
        skip("R03", "late_submission", "Discharge date is needed to check the submission window.")
    else:
        days = (facts.submission_date - facts.discharge_date).days
        text = f"Submitted {days} days after discharge (limit {window})."
        if days > window:
            fail("R03", "late_submission", text, ["Late submission"])
        elif days < 0:
            skip("R03", "late_submission", "Submission date is before discharge. See R12.")
        else:
            ok("R03", "late_submission", text)

    # R04 covered category
    names = ", ".join(f.value for f in facts.procedures or facts.diagnoses if f.value)
    if rules:
        how = " (AI suggestion, please confirm)" if suggested else ""
        ok("R04", "not_covered", f"Covered category: {rules['label']}{how}.")
    elif not facts.details_available:
        skip("R04", "not_covered", "The procedure could not be read because the AI is unavailable.")
    elif names:
        fail("R04", "not_covered", f"Not in the covered list: {names}.", ["Procedure not covered"],
             facts.procedures or facts.diagnoses[:1])
    else:
        fail("R04", "not_covered", "No procedure or diagnosis was found in the documents.",
             ["Procedure not covered"])

    # R05 exclusions
    if facts.details_available:
        _check_exclusions(facts, policy, category, attached, ok, fail)
    else:
        skip("R05", "excluded_treatment", "Exclusions could not be checked because the AI is unavailable.")

    # R06 pre-approval or emergency note
    if facts.emergency:
        if general["emergency_requires"] in attached:
            ok("R06", "no_emergency_note", "Emergency note is attached. Pre-approval is not needed.")
        else:
            fail("R06", "no_emergency_note", "Marked as emergency but no emergency note is attached.",
                 ["Emergency note"])
    elif rules is None:
        skip("R06", "no_preapproval", "Needs a covered category to check pre-approval.")
    elif not rules["is_surgery"]:
        ok("R06", "no_preapproval", "Pre-approval is not needed for this category.")
    elif (facts.pre_approval_number or "").strip():
        ok("R06", "no_preapproval", "Pre-approval number is present.")
    else:
        fail("R06", "no_preapproval", "Not marked as an emergency, so this surgery needs a pre-approval number.",
             ["Pre-approval number"])

    # R07 length of stay
    if rules is None or stay is None or stay < 0:
        skip("R07", "stay_over_limit", "Needs a covered category and valid dates to check the stay.")
    else:
        text = f"Stay of {stay} days (limit {rules['max_stay_days']})."
        reason = facts.stay_justification
        if stay <= rules["max_stay_days"]:
            ok("R07", "stay_over_limit", text)
        elif reason.value and reason.evidence and reason.evidence.verified:
            fail("R07", "stay_over_limit_justified", f"{text} The doctor's reason was found.",
                 ["Stay over limit, reason found"], [reason])
        else:
            fail("R07", "stay_over_limit", f"{text} No doctor's justification was found.",
                 ["Stay over limit without a reason"])

    # R08 amount
    if rules is None or facts.billed_amount is None:
        skip("R08", "amount_over_limit", "Needs a covered category and billed amount to check the limit.")
    else:
        sessions = facts.sessions if rules.get("per_session") else 1
        limit = rules["max_amount"] * sessions
        detail = f" for {sessions} session(s)" if rules.get("per_session") else ""
        text = f"Billed PKR {facts.billed_amount:,.0f} (limit PKR {limit:,.0f}{detail})."
        if facts.billed_amount > limit:
            fail("R08", "amount_over_limit", text, ["Amount over limit"])
        else:
            ok("R08", "amount_over_limit", text)

    # R09 annual limit
    if facts.billed_amount is None:
        skip("R09", "annual_limit_exceeded", "Billed amount is needed to check the annual limit.")
    else:
        total = facts.prior_approved_total + facts.billed_amount
        limit = general["annual_limit_per_patient"]
        text = f"Patient total this year would be PKR {total:,.0f} (limit PKR {limit:,.0f})."
        if total > limit:
            fail("R09", "annual_limit_exceeded", text, ["Annual limit exceeded"])
        else:
            ok("R09", "annual_limit_exceeded", text)

    # R10 documents for the category; an inner list means any one of them
    if rules is None:
        skip("R10", "missing_document", "Needs a covered category to check its documents.")
    else:
        missing = []
        for needed in rules["extra_documents"]:
            options = needed if isinstance(needed, list) else [needed]
            if not attached & set(options):
                missing.append(" or ".join(doc_label(d) for d in options))
        if missing:
            fail("R10", "missing_document", f"{rules['label']} also needs: {', '.join(missing)}.", missing)
        else:
            ok("R10", "missing_document", f"All documents for {rules['label']} are attached.")

    # R11 diagnosis supports the procedure
    if rules is None or not facts.icd_codes:
        skip("R11", "diagnosis_mismatch", "Needs a covered category and an ICD-10 code.")
    else:
        prefixes = tuple(p.replace(".", "") for p in rules["icd_prefixes"])
        codes = ", ".join(facts.icd_codes)
        if any(c.upper().replace(".", "").startswith(prefixes) for c in facts.icd_codes):
            ok("R11", "diagnosis_mismatch", f"ICD-10 {codes} supports {rules['label']}.")
        else:
            fail("R11", "diagnosis_mismatch", f"ICD-10 {codes} does not support {rules['label']}.",
                 ["Diagnosis does not match the procedure"], facts.diagnoses[:1])

    # R12 consistency
    problems = []
    if stay is not None and stay < 0:
        problems.append("Discharge date is before admission date")
    if facts.discharge_date and facts.submission_date < facts.discharge_date:
        problems.append("Submission date is before discharge date")
    if rules and rules.get("sex") and facts.patient_gender not in (None, rules["sex"]):
        problems.append(f"{rules['label']} recorded for a {facts.patient_gender} patient")
    if facts.patient_age is not None and not 0 <= facts.patient_age <= 120:
        problems.append(f"Age {facts.patient_age:g} is not plausible")
    if not facts.details_available:
        skip("R12", "data_inconsistency", "Dates, sex and age need AI extraction to check.")
    elif problems:
        fail("R12", "data_inconsistency", f"{'. '.join(problems)}.", ["Inconsistent claim details"])
    else:
        ok("R12", "data_inconsistency", "Dates, sex and age are consistent.")

    if facts.details_available:
        _check_referenced_reports(facts, policy, rules, attached, ok, fail)
    else:
        skip("R13", "referenced_not_attached", "Mentioned reports need AI extraction to check.")
    return PolicyResult(
        category=category, category_label=rules["label"] if rules else None, findings=findings,
        complete=facts.details_available,
    )


def _check_exclusions(facts, policy, category, attached, ok, fail) -> None:
    for exclusion in policy["exclusions"]:
        if "keywords" in exclusion:
            hits = [
                f for f in facts.procedures + facts.diagnoses
                if _has_phrase(f.value, exclusion["keywords"])
            ]
            if not hits:
                continue
            exceptions = exclusion.get("exception_keywords")
            if exceptions and _has_unnegated_phrase(facts.source_text, exceptions):
                continue
            names = ", ".join(f.value for f in hits)
            fail("R05", "excluded_treatment", f"{exclusion['label']} is excluded: {names}.",
                 ["Excluded treatment"], hits)
            return
        if (
            facts.admission_date is None
            and category != "dialysis"
            and not attached & set(exclusion["inpatient_documents"])
            and not _has_phrase(facts.source_text, exclusion["inpatient_phrases"])
        ):
            fail("R05", "excluded_treatment", f"{exclusion['label']} is excluded.",
                 ["OPD visit without admission"])
            return
    ok("R05", "excluded_treatment", "No excluded treatment was found.")


def _check_referenced_reports(facts, policy, rules, attached, ok, fail) -> None:
    """R13: a report quoted in the notes must also be attached."""
    required = set()  # already reported by R10, so do not report twice
    for needed in rules["extra_documents"] if rules else []:
        required.update(needed if isinstance(needed, list) else [needed])
    missing: list[str] = []
    sources: list[Fact] = []
    for fact in facts.referenced_reports:
        kind = next(
            (r for r in policy["referenced_reports"] if _has_phrase(fact.value, r["keywords"])), None
        )
        if kind is None or attached & set(kind["documents"]) or required & set(kind["documents"]):
            continue
        if kind["label"] not in missing:
            missing.append(kind["label"])
            sources.append(fact)
    if missing:
        fail("R13", "referenced_not_attached",
             f"Mentioned in the notes but not attached: {', '.join(missing)}.", missing, sources)
    else:
        ok("R13", "referenced_not_attached", "No mentioned report is missing.")
