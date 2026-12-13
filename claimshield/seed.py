"""Demo data for an empty database: saved claims A to C and the synthetic claims history.

The saved claims are real results of this app, recorded by `scripts/seed_demo.py --refresh`,
so starting the app makes no AI calls.
"""

import csv
import json
import sqlite3
from datetime import date, timedelta

from claimshield import db, workflow
from claimshield.config import DATA_DIR
from claimshield.pipeline import ClaimForm
from claimshield.samples import list_samples

DEMO_PATH = DATA_DIR / "demo_claims.json"
HISTORY_PATH = DATA_DIR / "claims_history.csv"
DEMO_STAFF = "Demo staff (sample)"
TABLES = ("claims", "documents", "extractions", "findings", "audit_log")


def ensure_seeded() -> bool:
    """Fill the database if it has no claims. Returns True if it did."""
    with db.connect() as conn:
        if conn.execute("SELECT 1 FROM claims LIMIT 1").fetchone():
            return False
        conn.execute("BEGIN IMMEDIATE")  # two visitors may open a new app at the same time
        if conn.execute("SELECT 1 FROM claims LIMIT 1").fetchone():
            return False
        if DEMO_PATH.exists():
            for table, rows in json.loads(DEMO_PATH.read_text(encoding="utf-8")).items():
                for row in rows:
                    _insert(conn, table, row)
        with HISTORY_PATH.open(encoding="utf-8", newline="") as file:
            for row in csv.DictReader(file):
                _insert(conn, "claims", _history_claim(row))
    return True


def _insert(conn: sqlite3.Connection, table: str, row: dict) -> None:
    if table not in TABLES:
        raise ValueError(f"Unexpected table {table}")
    conn.execute(
        f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
        tuple(row.values()),
    )


def _history_claim(row: dict[str, str]) -> dict:
    admitted = date.fromisoformat(row["admission_date"])
    discharged = admitted + timedelta(days=int(row["stay_days"]))
    submitted = discharged + timedelta(days=int(row["submitted_days_after_discharge"]))
    return {
        "claim_no": row["claim_id"], "patient_ref": row["patient_ref"],
        "category": row["procedure"], "admission_date": admitted.isoformat(),
        "discharge_date": discharged.isoformat(), "submission_date": submitted.isoformat(),
        "billed_amount": float(row["amount"]), "status": row["status"],
        "rejection_reason": row["rejection_reason"] or None, "source": "history",
        "approved_by": "Synthetic history", "approved_at": submitted.isoformat(),
    }


def record_demo_claims() -> None:
    """Check samples A to C with live AI and save the rows. Needs an empty database."""
    claim_ids = []
    for title, sample in list_samples().items():
        if title[:2] not in ("A.", "B.", "C."):
            continue
        form = ClaimForm(**sample.form | {
            "submission_date": date.fromisoformat(sample.form["submission_date"])
        })
        claim_id = workflow.check_new_claim(sample.files(), form)
        claim = workflow.load_claim(claim_id)
        if claim.errors or claim.warnings:
            raise RuntimeError(f"{title}: {claim.errors + claim.warnings}")
        print(f"{title}: {claim.policy.summary} Risk {claim.risk.level}")
        claim_ids.append(claim_id)
    rejected = claim_ids[-1]
    workflow.approve_and_submit(rejected, DEMO_STAFF, True, accept_failed_checks=True)
    workflow.mark_rejected(
        rejected, "no_preapproval",
        "Claim rejected: no pre-approval was obtained for the planned knee replacement.",
        actor=DEMO_STAFF,
    )
    with db.connect() as conn:
        conn.execute("UPDATE claims SET source = 'demo'")
        saved = {}
        for table in TABLES:
            rows = [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]
            if table in ("documents", "audit_log"):
                for row in rows:
                    del row["id"]  # given again when the rows are inserted
            saved[table] = rows
    DEMO_PATH.write_text(
        json.dumps(saved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
