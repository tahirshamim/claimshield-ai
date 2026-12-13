# ClaimShield — Technical Spec

## 1. Goal and scoring map
| Judging criterion (marks) | What earns it in ClaimShield |
|---|---|
| Extraction accuracy incl. scanned (20) | Text-layer PDF → PyMuPDF; scanned/image → Gemini vision OCR, Tesseract fallback; Pydantic schema; evidence quote per field, verified against source |
| Policy-check correctness (20) | Deterministic rule engine over `data/policy.yaml`; every rule from the Appendix; unit tests per rule |
| ICD-10 with evidence (10) | Retrieve candidates from official CDC FY2027 list (RapidFuzz) → LLM picks from candidates only → confidence + highlighted evidence |
| Appeal letter (10) | Rejection reason → evidence retrieval from claim documents → letter citing documents by name/line → citation verification → DOCX/PDF download |
| Privacy, safety, HITL (10) | PII masking before LLM, audit log of every AI call, staff approval gate, "AI suggestion" labels, no real data |
| Ease of use & live demo (15) | 3-click flow, sample claims preloaded, fast (cache), never crashes, works on judges' unseen reports |
| Business impact & pitch (15) | Dashboard "money at risk (PKR)", time saved, Urdu/English patient updates; 5-slide deck |

**Strategy:** Level 1 working and deployed by ~23:00 tonight (60 marks banked), Level 2 by ~02:00, Level 3 by ~11:30. A working Level 1 beats a broken Level 3.

## 2. Architecture
```
            ┌──────────────── Streamlit UI (pages/) ────────────────┐
            │ New Claim │ Claim Review │ Appeals │ Dashboard │ Audit │
            └─────┬─────────────────────────────────────────────────┘
                  │ calls only claimshield.* services
 Upload (PDF/img/txt) ─► ingest.py ──► text layer? ─yes─► PyMuPDF text
                                     └─no──► ocr.py: Gemini vision ─fail─► Tesseract
                  ▼
           privacy.py  (mask names / CNIC / phone / MR#, keep mapping locally)
                  ▼
           classify.py (doc type per file)   extract.py (LLM → Pydantic ClaimExtraction + evidence)
                  ▼                                   ▼
           evidence verifier (RapidFuzz: quote exists in source?)
                  ▼
   ┌──────────────┼───────────────────────┬───────────────────────┐
 policy.py      icd.py                   risk.py                 consistency (in policy.py)
 (YAML rules)   (CDC list + RapidFuzz    (weights from YAML →    (dates, sex vs procedure,
                 + LLM rerank)            Low/Med/High + reason)   referenced-not-attached)
   └──────────────┴──────────┬────────────┴───────────────────────┘
                             ▼
             Checklist "Ready ✅ / Missing ❌"  ─► Staff approves (name) ─► status=submitted
                                                         │ rejected
                                                         ▼
                                          appeal.py (evidence → cited letter → verify)
 Every LLM call ─► llm.py (Gemini → Groq fallback, cache, retries) ─► audit.py (SQLite audit_log)
 Storage: SQLite (db.py). messages.py: Urdu/English patient status.
```

## 3. Stack
- UI: Streamlit (multipage). Deploy: Streamlit Community Cloud from the public GitHub repo (`packages.txt` → `tesseract-ocr`). Backup deploy: Hugging Face Spaces.
- LLM: `google-genai` (Gemini, primary, also vision OCR) + `groq` (fallback). JSON mode + Pydantic validation.
- PDF: PyMuPDF (`pymupdf`). OCR fallback: `pytesseract` + Pillow.
- Search: `rapidfuzz` (ICD candidates, evidence verification). No vector DB needed (keeps deploy light; mention as future work).
- Data: pandas, SQLite (stdlib `sqlite3`), PyYAML, Pydantic v2.
- Output: `python-docx` for appeal letters (+ markdown preview).
- Tests: pytest.
- Note: Streamlit Cloud disk is ephemeral → `seed_demo.py` runs on startup if DB is empty.

## 4. Data
- **MTSamples** (Kaggle `tboyle10/medicaltranscriptions`, `mtsamples.csv`): pick ~15 reports covering policy categories (appendectomy, cholecystectomy, C-section, cath/angioplasty, knee/hip, pneumonia, DKA, dialysis) + 3 uncovered/excluded ones (e.g. cosmetic, dental). Keep 5 aside as a "judges' unseen" test set — never tune on them.
- **ICD-10-CM FY2027** (CDC NCHS files page): use the code-descriptions file (`icd10cm-codes-2027.txt` or the order file). `scripts/build_icd_index.py` → `data/icd10cm/codes.parquet` (code, description, is_billable). Only codes from this file may ever be shown.
- **Synthetic** (`scripts/make_synthetic_data.py`, clearly labeled SYNTHETIC): itemized bills (PDF), pre-approval letters, emergency notes, lab reports (CBC, chest X-ray, ultrasound), 40 rows `claims_history.csv` (claim_id, patient_ref, procedure, stay_days, amount, status, rejection_reason, submitted_days_after_discharge). Fake names only (e.g. "Patient A. Khan"), fake CNIC format `00000-0000000-0`.
- **Scanned test docs:** screenshots/phone photos of 3 MTSamples reports → `data/samples/scanned/`.

## 5. Schemas (Pydantic, `claimshield/schemas.py`)
```python
class Evidence(BaseModel): quote: str; doc_id: str | None = None; verified: bool = False
class Fact(BaseModel):     value: str | None; evidence: Evidence | None = None; confidence: float = 0.0  # value None = not found

class ClaimExtraction(BaseModel):
    patient_age: Fact; patient_gender: Fact
    admission_date: Fact; discharge_date: Fact          # ISO yyyy-mm-dd or None
    diagnoses: list[Fact]; procedures: list[Fact]
    procedure_planned_or_emergency: Fact               # "planned" | "emergency" | None
    lab_tests: list[Fact]; imaging: list[Fact]; medicines: list[Fact]
    stay_justification: Fact                           # doctor's reason for longer stay
    pre_approval_number: Fact; billed_amount_pkr: Fact
    referenced_reports: list[Fact]                     # e.g. "CT showed appendicitis" (mentioned, maybe not attached)

class DocType(str, Enum): discharge_summary, itemized_bill, operative_note, ultrasound_report, ct_report,
    xray_report, chest_xray, ecg, cardiologist_note, cath_lab_report, orthopedic_note, implant_invoice,
    antenatal_record, cbc_report, blood_sugar_report, abg_report, nephrologist_prescription,
    renal_function_tests, emergency_note, pre_approval, consultation, other

class Finding(BaseModel):  rule_id: str; reason_key: str; severity: Literal["low","medium","high"]
                           passed: bool; message: str; evidence: list[Evidence] = []
class IcdSuggestion(BaseModel): code: str; description: str; confidence: float; evidence: Evidence; alternatives: list[tuple[str,str]]
class RiskResult(BaseModel): score: int; level: Literal["Low","Medium","High"]; top_reason: str
```
LLM prompts must say: "Return null when the information is not in the text. Copy evidence quotes verbatim."
Length of stay = (discharge − admission).days computed in Python.

## 6. Policy engine rules (`claimshield/policy.py`, all driven by YAML)
| ID | Check | reason_key |
|---|---|---|
| R01 | Discharge summary + itemized bill attached | missing_document |
| R02 | ICD-10 code present (confirmed or suggested), admission + discharge dates present | missing_field |
| R03 | Submission date − discharge date ≤ 15 | late_submission |
| R04 | Procedure maps to a covered category (aliases + RapidFuzz, LLM tie-break) | not_covered |
| R05 | Exclusions (keywords, dental accident exception, OPD without admission) | excluded_treatment |
| R06 | Planned surgery → pre-approval number; emergency → emergency note | no_preapproval / no_emergency_note |
| R07 | LOS ≤ max stay; if over and stay_justification found → low severity | stay_over_limit(_justified) |
| R08 | Billed amount ≤ max amount (dialysis: per session × sessions) | amount_over_limit |
| R09 | Annual limit: patient's prior approved claims this year + this ≤ 1,000,000 | annual_limit_exceeded |
| R10 | Category extra documents present (inner list = any one of) | missing_document |
| R11 | Diagnosis ICD prefix matches category `icd_prefixes` | diagnosis_mismatch |
| R12 | Consistency: discharge ≥ admission; delivery/C-section patient sex = female; age plausible | data_inconsistency |
| R13 | Report referenced in notes (e.g. "CT showed…") but no such document attached | referenced_not_attached |

Output: list of `Finding` + overall `Ready to submit ✅` (no failed high/medium) or `Missing: X, Y ❌` with reasons.
**Decision:** a discharge summary *mentioning* a CT does NOT count as an attached CT report (R13 warns instead). A single MTSamples report with sections (e.g. "OPERATIVE NOTE") may be split: if `classify.py` detects multiple doc types in one file, record all of them.

## 7. ICD-10 coding (`claimshield/icd.py`)
1. LLM extracts the primary diagnosis phrase + evidence (from extraction).
2. RapidFuzz `token_set_ratio` over CDC descriptions → top 15 billable candidates (+ synonym expansion by LLM: 2–3 alternative phrasings).
3. LLM chooses the best code ONLY from the candidate list and returns `{code, confidence, rationale}`; if the code is not in the list → reject, fall back to top fuzzy match with low confidence.
4. Show code, description, confidence bar, alternatives, and the evidence highlighted (`<mark>`) in the document viewer.
5. Staff can accept/override (logged to audit).

## 8. Risk score (`claimshield/risk.py`)
Sum the YAML weights of failed findings → Low/Medium/High via thresholds; top_reason = highest-weight failed finding. Optional bonus: show "similar past claims rejected for X" from `claims_history.csv` (same procedure).

## 9. Appeal writer (`claimshield/appeal.py`)
Input: claim + rejection reason (free text or dropdown of policy reasons).
1. Map reason → reason_key (LLM classify).
2. Retrieve evidence: split documents into numbered lines; RapidFuzz + LLM select up to 6 supporting excerpts (doc name + line numbers).
3. Draft letter (hospital letterhead placeholder, claim no., patient ref (masked), reason, point-by-point rebuttal citing `[Doc: Operative Note, L12–14]`, policy clause cited, request for reconsideration, attachments list).
4. Verify each citation quote exists; drop or flag unverified ones.
5. Staff edits in text area → approve → download DOCX. Status → `appealed`.

## 10. Privacy & safety
- `privacy.py`: regex for CNIC `\d{5}-?\d{7}-?\d`, PK phones `(\+92|0)3\d{2}-?\d{7}`, MR/MRN numbers, emails, dates of birth; names via LLM-free heuristics (lines after "Patient:", "Name:", titles Mr/Mrs/Ms/Dr + capitalized words) → replace with `[PATIENT_1]`, `[ID_1]`. Mapping stays in session/DB, never sent to the LLM. UI toggle "Show masked".
- `audit_log`: ts, actor, claim_id, action (extract/classify/icd/risk/appeal/approve/override/submit), provider, model, input_sha256, output_json, latency_ms, fallback_used.
- HITL: Submit button disabled until staff enters name + ticks "I have reviewed the AI findings". AI outputs labeled "AI suggestion".
- Banner: "Demo with anonymized/synthetic data only. Not medical or billing advice."

## 11. Database (SQLite, `claimshield/db.py`)
`claims(id, claim_no, patient_ref, panel, category, admission_date, discharge_date, submission_date, emergency, pre_approval_no, billed_amount, icd_code, icd_confirmed, status, risk_level, risk_score, top_reason, approved_by, approved_at, created_at)`
`documents(id, claim_id, filename, doc_types, text, masked_text, sha256, ocr_method)`
`extractions(claim_id, json)` · `findings(claim_id, json)` · `appeals(id, claim_id, rejection_reason, letter, status, created_at)`
`audit_log(...)` · `llm_cache(key, response, created_at)`
Status flow: draft → checked → approved → submitted → (rejected → appealed) | paid.
Money at risk (PKR) = sum billed_amount where risk_level in (Medium, High) or status = rejected.

## 12. Patient update (`claimshield/messages.py`)
Templates per status in English, Roman Urdu and Urdu script (deterministic, no LLM needed), e.g.
submitted: "Aap ka claim submit ho gaya hai. Claim No: {no}." / "آپ کا کلیم جمع ہو گیا ہے۔"
missing docs: "Aap ke claim ke liye {doc} chahiye. Baraye meharbani billing counter se rabta karein."
Copy button + optional `https://wa.me/?text=` share link.

## 13. UI pages
1. **New Claim**: panel type, submission date, emergency/planned, billed amount, pre-approval no (optional) + multi-file upload + "Load sample claim" dropdown → "Run checks" (progress steps shown).
2. **Claim Review**: extracted fields table with evidence + verified badge; doc viewer with highlights; ICD card; checklist ✅/❌; risk badge; approve & submit; mark rejected.
3. **Appeals**: pick rejected claim, paste reason, generate, edit, download.
4. **Dashboard**: KPIs (claims, ready %, high risk, money at risk PKR), table with status/risk filters, bar chart by rejection reason.
5. **Audit Log**: filterable table.

## 14. Demo scenarios (seeded)
A. Appendectomy, emergency, 2-day stay, all docs → Ready ✅, Low risk.
B. Pneumonia, 9-day stay, no chest X-ray, no justification → Missing ❌, High risk.
C. Planned knee replacement, scanned image, no pre-approval → OCR + High risk → mark rejected → appeal.
D. Live: upload an unseen MTSamples report → works end-to-end.
