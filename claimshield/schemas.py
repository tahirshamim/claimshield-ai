"""Pydantic schemas shared by extraction, the policy engine and the UI."""

from datetime import date
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class Evidence(BaseModel):
    quote: str
    doc_id: str | None = None
    verified: bool = False  # set by extract.py only, never trusted from the LLM


class Fact(BaseModel):
    value: str | None = None  # None = not found
    evidence: Evidence | None = None
    confidence: float = 0.0


class ClaimExtraction(BaseModel):
    patient_age: Fact = Field(default_factory=Fact)
    patient_gender: Fact = Field(default_factory=Fact)
    admission_date: Fact = Field(default_factory=Fact)
    discharge_date: Fact = Field(default_factory=Fact)
    diagnoses: list[Fact] = []
    procedures: list[Fact] = []
    procedure_planned_or_emergency: Fact = Field(default_factory=Fact)
    lab_tests: list[Fact] = []
    imaging: list[Fact] = []
    medicines: list[Fact] = []
    stay_justification: Fact = Field(default_factory=Fact)
    pre_approval_number: Fact = Field(default_factory=Fact)
    billed_amount_pkr: Fact = Field(default_factory=Fact)
    referenced_reports: list[Fact] = []


class DocType(str, Enum):
    discharge_summary = "discharge_summary"
    itemized_bill = "itemized_bill"
    operative_note = "operative_note"
    ultrasound_report = "ultrasound_report"
    ct_report = "ct_report"
    xray_report = "xray_report"
    chest_xray = "chest_xray"
    ecg = "ecg"
    cardiologist_note = "cardiologist_note"
    cath_lab_report = "cath_lab_report"
    orthopedic_note = "orthopedic_note"
    implant_invoice = "implant_invoice"
    antenatal_record = "antenatal_record"
    cbc_report = "cbc_report"
    blood_sugar_report = "blood_sugar_report"
    abg_report = "abg_report"
    nephrologist_prescription = "nephrologist_prescription"
    renal_function_tests = "renal_function_tests"
    emergency_note = "emergency_note"
    pre_approval = "pre_approval"
    consultation = "consultation"
    other = "other"


class ClaimFacts(BaseModel):
    """Everything the policy engine needs, already typed. No LLM output is parsed there."""

    doc_types: set[DocType] = set()
    submission_date: date
    admission_date: date | None = None
    discharge_date: date | None = None
    emergency: bool = False
    pre_approval_number: str | None = None
    billed_amount: float | None = None
    sessions: int = 1
    patient_age: float | None = None
    patient_gender: Literal["male", "female"] | None = None
    icd_codes: list[str] = []
    diagnoses: list[Fact] = []
    procedures: list[Fact] = []
    stay_justification: Fact = Field(default_factory=Fact)
    referenced_reports: list[Fact] = []
    suggested_category: str | None = None  # LLM tie-break, used only when no rule matches
    prior_approved_total: float = 0.0
    source_text: str = ""

    @property
    def length_of_stay(self) -> int | None:
        if self.admission_date is None or self.discharge_date is None:
            return None
        return (self.discharge_date - self.admission_date).days


class Finding(BaseModel):
    rule_id: str
    reason_key: str
    severity: Literal["low", "medium", "high"]
    passed: bool
    message: str
    evidence: list[Evidence] = []
    items: list[str] = []  # short labels of what is missing or wrong
    checked: bool = True  # False = the rule does not apply or lacks data


class PolicyResult(BaseModel):
    category: str | None
    category_label: str | None
    findings: list[Finding]

    @property
    def failed(self) -> list[Finding]:
        return [f for f in self.findings if not f.passed]

    @property
    def blocking(self) -> list[Finding]:
        return [f for f in self.failed if f.severity != "low"]

    @property
    def ready(self) -> bool:
        return not self.blocking

    @property
    def summary(self) -> str:
        if self.ready:
            return "Ready to submit ✅"
        items = [item for f in self.blocking for item in f.items]
        return f"Missing: {', '.join(dict.fromkeys(items))} ❌"
