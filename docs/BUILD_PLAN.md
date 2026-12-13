# ClaimShield — Build Plan (PKT)

**Hard times:** submit form by **14 Dec 4:00 PM** · last commit before **5:00 PM** · commit at least every 3 hours (incl. overnight).
**Roles:** You = builder (drives Claude Code). Teammate = data + testing + deck/video + owns explaining `policy.yaml`, the data and the tests (rules say every member must explain their part).

## How to use with Claude Code (VS Code)
1. Put `CLAUDE.md` at the repo root, `docs/SPEC.md`, `docs/BUILD_PLAN.md`, `data/policy.yaml` in place. First commit.
2. For each phase, paste the prompt below. Start the first one with `/superpowers:brainstorming`-style planning only if time allows — the spec is already decided, so prefer `/superpowers:executing-plans` (or just paste the prompt).
3. After each step: run the app, run `pytest -q`, then commit with the given message. Push every commit.
4. Use **context7** for current docs of `google-genai`, `groq`, `streamlit`, `pymupdf`. Use **claudemem** to save decisions at the end of each phase.

---

## Phase 0 · Setup (18:45 – 19:30)
**You (Windows, PowerShell):**
```powershell
winget install UB-Mannheim.TesseractOCR      # then reopen the terminal
git config --global core.autocrlf true
git clone https://github.com/<your-username>/claimshield-ai.git
cd claimshield-ai
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1                 # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```
Create the public repo `claimshield-ai` on GitHub first (no README, so the first commit is yours), copy in the 4 handoff files, open the folder in VS Code.
**Prompt:**
> Read CLAUDE.md and docs/SPEC.md. Scaffold the project exactly per the Layout section: requirements.txt (streamlit, google-genai, groq, pymupdf, pytesseract, pillow, rapidfuzz, pandas, pyarrow, pydantic, pyyaml, python-docx, python-dotenv, pytest), .gitignore (.env, .streamlit/secrets.toml, .venv, __pycache__, *.db, data/raw/), .env.example (GEMINI_API_KEY, GROQ_API_KEY, GEMINI_MODEL, GEMINI_VISION_MODEL, GROQ_MODEL, TESSERACT_CMD), .gitattributes (`* text=auto eol=lf`), packages.txt (tesseract-ocr), .streamlit/config.toml (theme), claimshield/config.py (loads env or st.secrets), a Streamlit app.py home page with sidebar nav and the "synthetic data only" banner, empty pages, README skeleton (title, problem, team, setup, architecture placeholder). Don't build features yet.

Commits: `chore: scaffold project structure and config` → `docs: add spec, build plan and panel policy`
**Then:** deploy to Streamlit Community Cloud now (add secrets in the dashboard). A live link early removes end-of-day risk.

**Teammate (parallel, 18:45–21:00):** download MTSamples CSV + ICD-10-CM FY2027 zip; pick 15 reports per SPEC §4 into `data/samples/mtsamples/*.txt` (+ 5 held-out in `data/samples/holdout/`); take 3 phone photos/screenshots → `data/samples/scanned/`. Raw zips go in `data/raw/` (gitignored); commit only the selected files. Commit: `data: add selected MTSamples reports and scanned test images`.

## Phase 1 · LLM client, ingestion, privacy (19:30 – 21:00)
> Implement claimshield/llm.py per CLAUDE.md: `generate_json(prompt, schema: type[BaseModel], images=None, purpose, claim_id)` with Gemini primary, Groq fallback on 429/5xx/timeout/invalid JSON, 2 retries with backoff, Pydantic validation, SQLite cache (llm_cache), and an audit_log row per call (claimshield/audit.py, claimshield/db.py with the tables from SPEC §11). Use context7 for current google-genai and groq SDK usage. Then claimshield/ingest.py (PDF via PyMuPDF; pages with <50 chars of text are treated as scanned; images; .txt) returning a Document with numbered lines and ocr_method; claimshield/ocr.py (Gemini vision transcription → Tesseract fallback); claimshield/privacy.py per SPEC §10 with tests in tests/test_privacy.py.

Commits: `feat(llm): gemini+groq client with fallback, cache and audit log` · `feat(ingest): pdf/image/text ingestion with OCR fallback` · `feat(privacy): PII masking before LLM calls`

## Phase 2 · Extraction + policy checklist = LEVEL 1 (21:00 – 23:30)
> Implement claimshield/schemas.py and claimshield/extract.py + claimshield/classify.py per SPEC §5: masked text → ClaimExtraction with verbatim evidence quotes; verify quotes with RapidFuzz (partial_ratio >= 85). Compute length of stay in Python. Then claimshield/policy.py: load data/policy.yaml and implement rules R01–R13 from SPEC §6 deterministically, returning Findings and an overall "Ready to submit ✅" or "Missing: X, Y ❌". Write tests/test_policy.py with one passing and one failing case per rule using hand-built ClaimExtraction objects (no LLM). Then build pages/1_New_Claim.py and pages/2_Claim_Review.py (extracted fields with evidence + verified badge, checklist).

Commits: `feat(extract): structured claim extraction with verified evidence` · `feat(policy): deterministic panel-policy engine with R01-R13` · `test(policy): unit tests for every policy rule` · `feat(ui): new-claim upload and review checklist`
**23:30 checkpoint:** run all 15 samples, fix the worst extraction misses, redeploy. **Level 1 done (60 marks).**

**Teammate (21:00–23:30):** with Claude Code / prompt from SPEC §4, write `scripts/make_synthetic_data.py` (bills, pre-approvals, emergency notes, lab reports as PDFs + `claims_history.csv`). Commit: `data: synthetic bills, pre-approvals and claims history`. Then test each sample in the live app and log results in `docs/TEST_LOG.md`.

## Phase 3 · LEVEL 2: ICD-10, consistency, risk (23:30 – 02:30)
> Implement scripts/build_icd_index.py (CDC FY2027 codes file → data/icd10cm/codes.parquet; commit the parquet if < 20 MB) and claimshield/icd.py per SPEC §7 (fuzzy candidates → LLM picks only from candidates → confidence + evidence; reject codes not in list). Add a document viewer component that highlights evidence quotes with <mark>. Implement claimshield/risk.py per SPEC §8 and show a Low/Medium/High badge with top reason. Add tests for icd lookup and risk thresholds.

Commits: `feat(icd): ICD-10 auto-coding from official CDC list with evidence` · `feat(ui): evidence highlighting in document viewer` · `feat(risk): rejection-risk score with top reason`
**~02:30:** redeploy, commit, push. **Level 2 done (85 marks).**

## Overnight (02:30 – 06:30)
You sleep. **Teammate is awake 02:30–05:30** and must commit at least once (keeps the 3-hour rule): run the 5 holdout reports, fill `docs/TEST_LOG.md` (field accuracy, false alarms), write README sections (problem, data sources, policy table). Commit ~04:30: `docs: holdout test results and README data section`. Then teammate sleeps; you wake ~06:30 and commit by 07:30.

## Phase 4 · LEVEL 3: persistence, approval, dashboard (06:30 – 09:00)
> Persist claims/documents/findings in SQLite (claimshield/db.py), add the status flow from SPEC §11, the human-in-the-loop approval gate (name + checkbox, Submit disabled until done, logged), pages/4_Dashboard.py (KPIs incl. money at risk PKR, filters, rejection-reason chart), pages/5_Audit_Log.py, and scripts/seed_demo.py that seeds demo scenarios A–C from SPEC §14 plus claims_history rows; run it on startup if DB is empty. Add claimshield/messages.py (English / Roman Urdu / Urdu templates, copy + wa.me link) on the review page.

Commits: `feat(db): persist claims with status workflow` · `feat(hitl): staff approval gate before submission` · `feat(dashboard): claims dashboard with money at risk` · `feat(audit): audit log viewer` · `feat(messages): Urdu/English patient status updates`

## Phase 5 · Appeal writer (09:00 – 11:00)
> Implement claimshield/appeal.py per SPEC §9 and pages/3_Appeals.py: reason → evidence retrieval with line citations → letter draft → citation verification → editable text → DOCX download → status appealed, all audited.

Commits: `feat(appeal): evidence-cited appeal letter generator` · `feat(ui): appeals page with DOCX export`
**11:00 – 11:30:** redeploy. **FEATURE FREEZE 11:30.**

## Phase 6 · Hardening (11:30 – 13:00)
- Run `/code-review` then `/code-simplifier` on the repo; fix only real bugs.
- `webapp-testing` skill: Playwright smoke test (load sample → run checks → approve → appeal) against local app.
- Test the 5 holdout + 2 brand-new MTSamples + 1 scanned image on the LIVE link (simulates judges). Fix crashes, not polish.
- Use `frontend-design` / `ui-ux-pro-max` for a 30-minute polish only: consistent colors, status badges, clear empty/error states.
Commits: `fix: ...` (each fix separately) · `test: e2e smoke test` · `style: ui polish`

## Phase 7 · Pitch + video + submit (13:00 – 15:30)
- **Deck (pptx skill), exactly 5 slides:** Problem (rejections, manual checking, write-offs) → Solution (ClaimShield flow) → Demo (screenshots A/B/C) → Tech (architecture diagram, Gemini+Groq, deterministic rules, CDC ICD list, privacy) → Impact (money at risk on dashboard, time per file, appeals no longer written off, Urdu updates; label any estimates as estimates).
- **Video ≈3:00**, both members on camera at start: 0:00 hook + problem (20s) → scenario B upload & checklist (45s) → ICD with highlight + risk (30s) → scenario C scanned + reject + appeal letter (45s) → dashboard + audit + approval (30s) → impact close (10s). Upload unlisted YouTube/Drive.
- **README final:** live link, video link, deck link, setup, architecture diagram, team + who built what, data sources, "AI coding assistants used (Claude Code)", limitations.
Commit: `docs: final README with links and architecture`

**15:30 submit the form.** 15:30–16:00 buffer. Tag `v1.0`. **Touch nothing after 16:55.**

## If behind schedule (cut in this order)
1. WhatsApp link → 2. Audit log page (keep the table, drop the page) → 3. risk history bonus → 4. DOCX export (keep text) → never cut: extraction, policy engine, ICD, appeal text, approval gate, live link.

## Demo-day safety
- Cache makes repeat runs instant; pre-run scenarios A–C after the final deploy.
- If Gemini quota dies: Groq fallback; keep a 2nd Gemini key in secrets if you have one.
- Keep the local app running during judging as a backup to the live link.
