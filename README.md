# ClaimShield: AI Claims Agent

Infinity Hack '26, Health Track.

> Synthetic/anonymized data only. Not medical or billing advice.

## Problem

Hospital insurance claims in Pakistan (Sehat Card and corporate panels) can be rejected for avoidable
reasons such as missing documents, missing pre-approval or stays over the policy limit. ClaimShield
aims to find these problems **before** submission and help staff appeal when a claim is rejected.

## Team

| Member | Role |
|---|---|
| _TODO: name_ | Builder |
| _TODO: name_ | Data, testing, pitch |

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

_TODO: diagram._ The planned design is in [docs/SPEC.md](docs/SPEC.md).
