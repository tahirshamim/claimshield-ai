"""SQLite storage. Tables follow docs/SPEC.md section 11."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from claimshield import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY, claim_no TEXT UNIQUE, patient_ref TEXT, panel TEXT, category TEXT,
    admission_date TEXT, discharge_date TEXT, submission_date TEXT, emergency INTEGER,
    pre_approval_no TEXT, billed_amount REAL, icd_code TEXT, icd_confirmed INTEGER DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft', risk_level TEXT, risk_score INTEGER, top_reason TEXT,
    approved_by TEXT, approved_at TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY, claim_id INTEGER REFERENCES claims(id), filename TEXT, doc_types TEXT,
    text TEXT, masked_text TEXT, sha256 TEXT, ocr_method TEXT
);
CREATE TABLE IF NOT EXISTS extractions (claim_id INTEGER PRIMARY KEY REFERENCES claims(id), json TEXT);
CREATE TABLE IF NOT EXISTS findings (claim_id INTEGER PRIMARY KEY REFERENCES claims(id), json TEXT);
CREATE TABLE IF NOT EXISTS appeals (
    id INTEGER PRIMARY KEY, claim_id INTEGER REFERENCES claims(id), rejection_reason TEXT,
    letter TEXT, status TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY, ts TEXT NOT NULL, actor TEXT NOT NULL, claim_id INTEGER,
    action TEXT NOT NULL, provider TEXT, model TEXT, input_sha256 TEXT, output_json TEXT,
    latency_ms INTEGER, fallback_used INTEGER NOT NULL DEFAULT 0, cached INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS llm_cache (
    key TEXT PRIMARY KEY, response TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Open the database, creating tables if needed; commit on success, always close."""
    conn = sqlite3.connect(config.DB_PATH, timeout=10)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA)
        with conn:
            yield conn
    finally:
        conn.close()


def cache_get(key: str) -> str | None:
    with connect() as conn:
        row = conn.execute("SELECT response FROM llm_cache WHERE key = ?", (key,)).fetchone()
    return row["response"] if row else None


def cache_put(key: str, response: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO llm_cache (key, response) VALUES (?, ?)", (key, response)
        )
