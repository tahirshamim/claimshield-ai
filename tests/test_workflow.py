import sqlite3
from datetime import date

import pytest

from claimshield import audit, db, workflow
from claimshield.ingest import IngestError
from claimshield.pipeline import ClaimForm, run_checks
from claimshield.samples import list_samples
from claimshield.workflow import WorkflowError

FORM = ClaimForm(submission_date=date(2026, 11, 12), emergency=True, patient_ref="PT-9")
FILES = list_samples()["A. Emergency appendectomy, complete file"].files()


def actions(claim_id):
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM audit_log WHERE claim_id = ?", (claim_id,)).fetchall()
    return {row["action"]: row for row in rows}


def status(claim_id):
    return workflow.get_row(claim_id)["status"]


@pytest.fixture
def claim_id(fake_llm):
    return workflow.check_new_claim(FILES, FORM)


def test_saved_claim_loads_unchanged(claim_id):
    fresh, loaded = run_checks(FILES, FORM), workflow.load_claim(claim_id)
    for name in ("form", "masked_texts", "doc_types", "extraction", "facts", "policy", "risk", "icd"):
        assert getattr(loaded, name) == getattr(fresh, name), name
    assert loaded.masker.mapping == fresh.masker.mapping
    row = workflow.get_row(claim_id)
    assert (row["status"], row["claim_no"], row["ready"]) == ("checked", f"CS-2026-{claim_id:04d}", 1)
    assert {"extract", "checked"} <= set(actions(claim_id))


def test_unreadable_files_leave_no_claim():
    with pytest.raises(IngestError):
        workflow.check_new_claim([("a.exe", b"x")], FORM)
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0] == 0


@pytest.mark.parametrize(("name", "reviewed"), [("", True), ("   ", True), ("Ayesha", False)])
def test_submit_needs_a_name_and_a_review(claim_id, name, reviewed):
    with pytest.raises(WorkflowError):
        workflow.approve_and_submit(claim_id, name, reviewed)
    assert status(claim_id) == "checked"


def test_approval_is_saved_and_logged(claim_id):
    workflow.approve_and_submit(claim_id, " Ayesha  Noor ", True)
    row = workflow.get_row(claim_id)
    assert (row["status"], row["approved_by"]) == ("submitted", "Ayesha Noor")
    assert row["approved_at"]
    assert actions(claim_id)["approve"]["actor"] == "Ayesha Noor"
    with pytest.raises(WorkflowError):  # a second click cannot submit twice
        workflow.approve_and_submit(claim_id, "Ayesha Noor", True)


def test_failed_checks_need_a_second_confirmation(claim_id):
    workflow.confirm_code(claim_id, "J18.9")  # does not match the appendectomy
    assert not workflow.load_claim(claim_id).policy.ready
    with pytest.raises(WorkflowError, match="checks failed"):
        workflow.approve_and_submit(claim_id, "Ayesha", True)
    workflow.approve_and_submit(claim_id, "Ayesha", True, accept_failed_checks=True)
    assert "R11" in actions(claim_id)["approve"]["output_json"]


def test_code_is_locked_after_submission(claim_id):
    workflow.approve_and_submit(claim_id, "Ayesha", True)
    with pytest.raises(WorkflowError):
        workflow.confirm_code(claim_id, "K35.890")


def test_rejection_needs_a_submitted_claim_and_a_known_reason(claim_id):
    with pytest.raises(WorkflowError):
        workflow.mark_rejected(claim_id, "late_submission")
    workflow.approve_and_submit(claim_id, "Ayesha", True)
    with pytest.raises(WorkflowError):
        workflow.mark_rejected(claim_id, "not_a_reason")
    workflow.mark_rejected(claim_id, "late_submission", "Received late")
    assert status(claim_id) == "rejected"
    with pytest.raises(WorkflowError):
        workflow.mark_paid(claim_id)


@pytest.mark.parametrize("new", ["approved", "submitted", "rejected", "appealed", "paid"])
def test_database_refuses_status_without_approval(claim_id, new):
    with pytest.raises(sqlite3.IntegrityError), db.connect() as conn:
        conn.execute("UPDATE claims SET status = ? WHERE id = ?", (new, claim_id))
    with pytest.raises(sqlite3.IntegrityError), db.connect() as conn:
        conn.execute("INSERT INTO claims (status, approved_by) VALUES (?, 'x')", (new,))


def test_audit_log_cannot_be_edited():
    audit.log_event("test")
    for statement in ("DELETE FROM audit_log", "UPDATE audit_log SET actor = 'x'"):
        with pytest.raises(sqlite3.IntegrityError), db.connect() as conn:
            conn.execute(statement)


def test_old_database_is_upgraded_and_keeps_the_audit_log():
    with db.connect() as conn:
        conn.executescript(
            "DROP TABLE claims; CREATE TABLE claims (id INTEGER PRIMARY KEY, status TEXT);"
            "PRAGMA user_version = 0;"
        )
    audit.log_event("old_event")  # opening the database upgrades it
    with db.connect() as conn:
        assert "ready" in {row["name"] for row in conn.execute("PRAGMA table_info(claims)")}
        assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 1
