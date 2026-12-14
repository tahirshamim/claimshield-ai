"""Saved claims and their status: draft, checked, approved, submitted, then paid or rejected.

Every status change goes through this module, is checked against TRANSITIONS and is logged.
"""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, datetime, timezone

from claimshield import audit, db, pipeline
from claimshield.ingest import Document, IngestError
from claimshield.pipeline import ClaimForm, ClaimResult
from claimshield.policy import load_policy
from claimshield.privacy import Masker
from claimshield.schemas import (
    ClaimExtraction, ClaimFacts, DocType, IcdSuggestion, PolicyResult, RiskResult,
)

TRANSITIONS = {
    "draft": {"checked"},
    "checked": {"approved"},
    "approved": {"submitted"},
    "submitted": {"rejected", "paid"},
    "rejected": {"appealed"},
}


class WorkflowError(ValueError):
    """The step is not allowed. The message is safe to show in the UI."""


def check_new_claim(
    files: list[tuple[str, bytes]], form: ClaimForm, on_step: Callable[[str], None] = lambda _: None
) -> int:
    """Run all checks, save the claim and return its id. Raises IngestError like run_checks."""
    with db.connect() as conn:
        claim_id = conn.execute("INSERT INTO claims (status) VALUES ('draft')").lastrowid
        claim_no = f"CS-{form.submission_date.year}-{claim_id:04d}"
        conn.execute("UPDATE claims SET claim_no = ? WHERE id = ?", (claim_no, claim_id))
    try:
        claim = pipeline.run_checks(files, form, on_step, claim_id)
    except IngestError:
        with db.connect() as conn:
            conn.execute("DELETE FROM claims WHERE id = ?", (claim_id,))
        raise
    with db.connect() as conn:
        conn.executemany(
            "INSERT INTO documents (claim_id, filename, doc_types, text, masked_text, sha256,"
            " ocr_method) VALUES (?,?,?,?,?,?,?)",
            [
                (
                    claim_id, doc.filename, json.dumps(sorted(claim.doc_types[doc_id])), doc.text,
                    claim.masked_texts[doc_id], doc.sha256, doc.ocr_method,
                )
                for doc_id, doc in claim.documents.items()
            ],
        )
        _save_results(conn, claim_id, claim)
        _move(conn, claim_id, "checked")
    audit.log_event("checked", claim_id=claim_id, output_json=json.dumps({
        "summary": claim.policy.summary, "risk": claim.risk.level, "score": claim.risk.score,
    }, ensure_ascii=False))
    return claim_id


def _save_results(conn: sqlite3.Connection, claim_id: int, claim: ClaimResult) -> None:
    facts, form = claim.facts, claim.form
    conn.execute(
        "UPDATE claims SET patient_ref=?, panel=?, category=?, admission_date=?, discharge_date=?,"
        " submission_date=?, emergency=?, pre_approval_no=?, billed_amount=?, icd_code=?,"
        " icd_confirmed=?, risk_level=?, risk_score=?, top_reason=?, ready=? WHERE id=?",
        (
            form.patient_ref.strip(), form.panel, claim.policy.category,
            facts.admission_date and facts.admission_date.isoformat(),
            facts.discharge_date and facts.discharge_date.isoformat(),
            form.submission_date.isoformat(), facts.emergency, facts.pre_approval_number,
            facts.billed_amount, facts.icd_codes[0] if facts.icd_codes else None,
            claim.icd_confirmed,
            # An incomplete check has no meaningful risk level.
            claim.risk.level if claim.policy.complete else None,
            claim.risk.score if claim.policy.complete else None,
            claim.risk.top_reason, claim.policy.ready, claim_id,
        ),
    )
    saved = {
        "form": asdict(form) | {"submission_date": form.submission_date.isoformat()},
        "extraction": claim.extraction.model_dump(mode="json"),
        "facts": facts.model_dump(mode="json"),
        "icd": claim.icd and claim.icd.model_dump(mode="json"),
        "warnings": claim.warnings,
        "errors": claim.errors,
    }
    results = {
        "policy": claim.policy.model_dump(mode="json"), "risk": claim.risk.model_dump(mode="json"),
    }
    for table, value in (("extractions", saved), ("findings", results)):
        conn.execute(
            f"INSERT OR REPLACE INTO {table} (claim_id, json) VALUES (?, ?)",
            (claim_id, json.dumps(value, ensure_ascii=False)),
        )


def get_row(claim_id: int) -> sqlite3.Row | None:
    with db.connect() as conn:
        return conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()


def load_claim(claim_id: int) -> ClaimResult | None:
    """Rebuild a saved claim. None if it does not exist or has no saved checks (history rows)."""
    with db.connect() as conn:
        row = conn.execute(
            "SELECT e.json AS saved, f.json AS results, c.icd_confirmed FROM claims c"
            " JOIN extractions e ON e.claim_id = c.id JOIN findings f ON f.claim_id = c.id"
            " WHERE c.id = ?", (claim_id,),
        ).fetchone()
        docs = conn.execute(
            "SELECT * FROM documents WHERE claim_id = ? ORDER BY id", (claim_id,)
        ).fetchall()
    if row is None:
        return None
    saved, results = json.loads(row["saved"]), json.loads(row["results"])
    form = saved["form"] | {"submission_date": date.fromisoformat(saved["form"]["submission_date"])}
    masker = Masker()
    masker.mask_all([d["text"] for d in docs])  # gives the same placeholders as the first time
    ids = [f"D{number}" for number in range(1, len(docs) + 1)]
    return ClaimResult(
        form=ClaimForm(**form),
        documents={
            i: Document(d["filename"], d["text"], d["sha256"], d["ocr_method"])
            for i, d in zip(ids, docs)
        },
        masked_texts={i: d["masked_text"] for i, d in zip(ids, docs)},
        doc_types={i: {DocType(t) for t in json.loads(d["doc_types"])} for i, d in zip(ids, docs)},
        extraction=ClaimExtraction.model_validate(saved["extraction"]),
        facts=ClaimFacts.model_validate(saved["facts"]),
        policy=PolicyResult.model_validate(results["policy"]),
        risk=RiskResult.model_validate(results["risk"]),
        masker=masker,
        icd=IcdSuggestion.model_validate(saved["icd"]) if saved["icd"] else None,
        icd_confirmed=bool(row["icd_confirmed"]),
        warnings=saved["warnings"],
        errors=saved["errors"],
    )


def confirm_code(claim_id: int, code: str, actor: str = "staff") -> None:
    """Staff set the ICD-10 code. Only possible before the claim is submitted."""
    row, claim = get_row(claim_id), load_claim(claim_id)
    if claim is None or row["status"] != "checked":
        raise WorkflowError("The code can only be changed before the claim is submitted.")
    pipeline.confirm_icd(claim, code, actor, claim_id)
    with db.connect() as conn:
        _save_results(conn, claim_id, claim)


def approve_and_submit(
    claim_id: int, name: str, reviewed: bool, accept_failed_checks: bool = False
) -> None:
    """The human-in-the-loop gate: a named person must have reviewed the AI findings."""
    name = " ".join(name.split())
    if not name or not reviewed:
        raise WorkflowError("Enter your name and confirm that you reviewed the AI findings.")
    claim = load_claim(claim_id)
    if claim is None:
        raise WorkflowError("This claim was not found.")
    if not claim.policy.ready and not accept_failed_checks:
        raise WorkflowError("Some checks failed. Confirm that you still want to submit.")
    with db.connect() as conn:
        _move(conn, claim_id, "approved", approved_by=name, approved_at=_now())
        _move(conn, claim_id, "submitted")
    audit.log_event("approve", actor=name, claim_id=claim_id, output_json=json.dumps({
        "reviewed_ai_findings": True, "ready": claim.policy.ready, "risk": claim.risk.level,
        "failed_checks_accepted": [f.rule_id for f in claim.policy.blocking],
    }))
    audit.log_event("submit", actor=name, claim_id=claim_id)


def mark_rejected(claim_id: int, reason_key: str, note: str = "", actor: str = "staff") -> None:
    if reason_key not in load_policy()["rejection_reasons"]:
        raise WorkflowError("Choose the rejection reason.")
    with db.connect() as conn:
        _move(
            conn, claim_id, "rejected", rejection_reason=reason_key, rejection_note=note.strip()
        )
    audit.log_event("rejected", actor=actor, claim_id=claim_id, output_json=json.dumps(
        {"reason": reason_key, "note": note.strip()}, ensure_ascii=False
    ))


def mark_paid(claim_id: int, actor: str = "staff") -> None:
    with db.connect() as conn:
        _move(conn, claim_id, "paid")
    audit.log_event("paid", actor=actor, claim_id=claim_id)


def get_appeal(claim_id: int) -> sqlite3.Row | None:
    with db.connect() as conn:
        return conn.execute(
            "SELECT * FROM appeals WHERE claim_id = ? ORDER BY id DESC LIMIT 1", (claim_id,)
        ).fetchone()


def save_appeal_draft(claim_id: int, letter: str) -> None:
    """Keep one draft for a rejected claim. A new draft replaces the old one."""
    row = get_row(claim_id)
    if row is None or row["status"] != "rejected":
        raise WorkflowError("Only a rejected claim can be appealed.")
    with db.connect() as conn:
        conn.execute("DELETE FROM appeals WHERE claim_id = ? AND status = 'draft'", (claim_id,))
        conn.execute(
            "INSERT INTO appeals (claim_id, rejection_reason, letter, status)"
            " VALUES (?, ?, ?, 'draft')", (claim_id, row["rejection_reason"], letter),
        )


def approve_appeal(claim_id: int, letter: str, name: str, reviewed: bool) -> None:
    """A named person approves the final letter. The claim then becomes `appealed`."""
    name, letter = " ".join(name.split()), letter.strip()
    if not name or not reviewed or not letter:
        raise WorkflowError("Enter your name and confirm that you reviewed the letter.")
    save_appeal_draft(claim_id, letter)
    with db.connect() as conn:
        _move(conn, claim_id, "appealed")
        conn.execute(
            "UPDATE appeals SET status = 'approved' WHERE claim_id = ? AND status = 'draft'",
            (claim_id,),
        )
    audit.log_event("approve_appeal", actor=name, claim_id=claim_id, output_json=json.dumps(
        {"reviewed_letter": True, "letter": letter}, ensure_ascii=False
    ))


def _move(conn: sqlite3.Connection, claim_id: int, status: str, **columns: str) -> None:
    """Change the status if the step is allowed. `columns` are set in the same update."""
    allowed_from = [old for old, new in TRANSITIONS.items() if status in new]
    assignments = "".join(f", {name} = ?" for name in columns)
    marks = ",".join("?" * len(allowed_from))
    changed = conn.execute(
        f"UPDATE claims SET status = ?{assignments} WHERE id = ? AND status IN ({marks})",
        (status, *columns.values(), claim_id, *allowed_from),
    ).rowcount
    if not changed:
        raise WorkflowError(f"This claim cannot be changed to “{status}” from its current status.")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
