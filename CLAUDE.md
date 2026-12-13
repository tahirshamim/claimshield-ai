# ClaimShield — AI Claims Agent (Infinity Hack '26, Health Track)

ClaimShield checks a Pakistani hospital insurance claim (Sehat Card / corporate panel) BEFORE submission,
auto-codes ICD-10 with evidence, scores rejection risk, and drafts evidence-based appeals when a claim is rejected.
Full spec: `docs/SPEC.md`. Build order + commit plan: `docs/BUILD_PLAN.md`. Policy rules: `data/policy.yaml`.

## Hard rules (disqualification risks — never break)
- NEVER commit API keys. Keys live in `.env` (local) and `.streamlit/secrets.toml` (cloud); both are gitignored. Ship `.env.example` only.
- NEVER use real patient data. Only MTSamples (Kaggle), the CDC ICD-10-CM FY2027 list, and synthetic data we generate.
- Commit after every completed step (small commits, Conventional Commits style). Gaps between commits must stay under 3 hours.
- Final submission by 14 Dec 4:00 PM PKT. No commits after 14 Dec 5:00 PM PKT.

## Engineering rules
- Python 3.11+, single Streamlit app, business logic in `claimshield/` package (UI must stay thin).
- Policy checks are DETERMINISTIC Python driven by `data/policy.yaml`. The LLM only extracts facts and classifies; it never decides pass/fail.
- Dates, length of stay, amounts, limits: computed in Python, never by the LLM.
- The LLM must NEVER invent an ICD-10 code. Codes are only chosen from candidates retrieved from the official CDC list.
- Every extracted fact carries an `evidence` quote from the source text; verify the quote exists in the text (RapidFuzz partial_ratio >= 85) or mark it unverified.
- Mask PII (names, CNIC, phone, MR numbers) BEFORE text is sent to any LLM. Log every AI call to the `audit_log` table.
- LLM access only through `claimshield/llm.py`: Gemini primary, Groq fallback, JSON output validated by Pydantic, retries with backoff, response cache keyed by sha256(prompt+model) in SQLite.
- Model names come from env vars (`GEMINI_MODEL`, `GROQ_MODEL`, `GEMINI_VISION_MODEL`). Use the context7 MCP to check current SDK usage and model names; do not guess.
- A claim can never reach status `submitted` without a staff approval (name + timestamp) — human in the loop.
- Fail soft: if the LLM is down, show the error in the UI and keep deterministic results; never crash the page.
- Write pytest tests for: policy engine, PII masking, ICD lookup, length-of-stay calc. Run `pytest -q` before each commit.

## Dev machine: Windows (PowerShell) — deploy target: Linux (Streamlit Community Cloud)
- Give shell commands in PowerShell syntax (no `&&` chains in Windows PowerShell 5; use `;` or separate lines). Never use `source`.
- Use `pathlib.Path` everywhere; never hardcode `/` or `\` paths. Open every text file with `encoding="utf-8"` (Urdu text!).
- Tesseract: installed via `winget install UB-Mannheim.TesseractOCR`. In `ocr.py`, set `pytesseract.pytesseract.tesseract_cmd` from env `TESSERACT_CMD` if set (local Windows: `C:\Program Files\Tesseract-OCR\tesseract.exe`); on Linux/cloud leave default (installed via `packages.txt`). If Tesseract is missing, skip it gracefully — Gemini vision is the primary OCR.
- Requirements must install on both Windows and Linux (no OS-specific packages; no `python-magic`).

## Commands (PowerShell)
- Setup: `py -3.11 -m venv .venv` → `.\.venv\Scripts\Activate.ps1` → `pip install -r requirements.txt`
- Run: `streamlit run app.py`
- Tests: `pytest -q`
- Seed demo data: `python scripts/seed_demo.py`
- Build ICD index: `python scripts/build_icd_index.py`

## Layout
```
app.py                     # Streamlit entry (home + nav)
pages/                     # 1_New_Claim, 2_Claim_Review, 3_Appeals, 4_Dashboard, 5_Audit_Log
claimshield/
  config.py  llm.py  ingest.py  ocr.py  privacy.py  extract.py  classify.py
  policy.py  icd.py  risk.py  appeal.py  messages.py  db.py  audit.py  schemas.py
data/  policy.yaml  icd10cm/ (CDC files)  claims_history.csv  samples/
scripts/  build_icd_index.py  make_synthetic_data.py  seed_demo.py
tests/
```
