# ClaimShield: AI Claims Agent

Infinity Hack '26, Health Track.

> Synthetic/anonymized data only. Not medical or billing advice.

## Problem

Hospital insurance claims in Pakistan (Sehat Card and corporate panels) can be rejected for avoidable
reasons such as missing documents, missing pre-approval or stays over the policy limit. ClaimShield
aims to find these problems **before** submission and help staff appeal when a claim is rejected.

**Live app:** https://claimshield-ai.streamlit.app/

**Demo video:** https://www.youtube.com/watch?v=3sahiGIdJRk

## What it does

1. Reads PDFs, scans and phone photos of claim documents.
2. Hides names, CNIC, phone and MR numbers before any text goes to the AI. Scanned images are the
   exception: the image itself is sent for reading, so use only synthetic files.
3. Extracts the claim details, each with a quote that is checked in the document.
4. Suggests an ICD-10-CM code from the official CDC FY2027 list. Staff confirm it.
5. Checks 13 fixed policy rules and scores the risk of rejection. AI does not decide these.
6. Lets a claim be submitted only after a named staff member approves it.
7. Drafts an appeal for a rejected claim, citing document lines, with a Word download.
8. Shows money at risk, an audit log, and patient updates in English, Roman Urdu and Urdu.

## Try it

1. Open **New Claim**, choose sample **B. Pneumonia** and click **Run checks**.
2. Open **Appeals** and write the letter for the rejected knee claim `CS-2026-0003`.
3. Open **Dashboard** and **Audit Log**.

The demo claims A to C are saved results of real runs. The 40 history rows are synthetic.

## Team

- **Tahir Bin Shamim**: application development
- **Abdullah Agha**: architecture, UI design and live app testing

Final-year students, Bachelor of Computer Science, NED University of Engineering and Technology.

## Setup

Requires Python 3.11+. Commands are for Windows PowerShell.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
streamlit run app.py
```

Fill in `.env` with your API keys and model names. Never commit it.

Tesseract is an optional OCR fallback: `winget install UB-Mannheim.TesseractOCR`, then set
`TESSERACT_CMD` in `.env` to the path of `tesseract.exe`.

On Streamlit Community Cloud, add the same names from `.env.example` as app secrets.

Run the tests with `pytest -q`.

## Architecture

```mermaid
flowchart TD
    A[PDF, scan, photo or text] --> B[Read text<br/>PyMuPDF, Gemini vision, Tesseract backup]
    B --> C[Hide personal data]
    C --> D[AI extracts details with quotes<br/>Gemini, Groq backup]
    D --> E[Python checks every quote]
    E --> F[ICD-10 code<br/>from the official CDC list]
    F --> G[Policy rules R01 to R13<br/>policy.yaml]
    G --> H[Risk score and checklist]
    H --> I{Staff approval}
    I --> J[Submitted]
    J --> K[Paid]
    J --> L[Rejected]
    L --> M[Appeal letter with checked citations]
    M --> N{Staff approval}
    N --> O[Word file]
    D -.-> P[(SQLite and audit log)]
    I -.-> P
    N -.-> P
```

More detail: [docs/SPEC.md](docs/SPEC.md). Test results: [docs/TEST_LOG.md](docs/TEST_LOG.md).

## Data

- [MTSamples](https://mtsamples.com/): anonymized medical reports, from Kaggle.
- ICD-10-CM FY2027 code list from the US CDC.
- Claim packs, scans, photos and claims history: synthetic, made for this project.

## Limits

- The app does not send claims, appeals or messages. Staff do that.
- It uses one sample policy from the hackathon. Real panels have their own rules.
- The live app is a shared demo: its claims are visible to every visitor and may be reset.
