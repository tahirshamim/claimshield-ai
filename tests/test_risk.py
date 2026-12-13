import pytest

from claimshield import db, risk
from claimshield.schemas import Finding, PolicyResult


def result(*reasons):
    return PolicyResult(category=None, category_label=None, findings=[
        Finding(rule_id="R", reason_key=r, severity="high", passed=False, message=r) for r in reasons
    ])


@pytest.mark.parametrize(
    ("reasons", "score", "level"),
    [
        ([], 0, "Low"),
        (["missing_field"], 15, "Low"),
        (["stay_over_limit_justified", "missing_field"], 20, "Medium"),
        (["no_preapproval"], 35, "Medium"),
        (["missing_document", "missing_field"], 45, "High"),
        (["missing_document", "missing_document"], 60, "High"),
    ],
)
def test_score_and_thresholds(reasons, score, level):
    scored = risk.score(result(*reasons))
    assert (scored.score, scored.level) == (score, level)


def test_top_reason_has_the_highest_weight():
    assert risk.score(result("missing_field", "late_submission", "missing_document")).top_reason == "late_submission"


def test_passed_findings_add_nothing():
    passed = result("missing_document")
    passed.findings[0].passed = True
    assert risk.score(passed).score == 0


def test_past_rejections():
    with db.connect() as conn:
        conn.executemany(
            "INSERT INTO claims (category, status, rejection_reason, approved_by, approved_at)"
            " VALUES (?,?,?,'x','2026-01-02')",
            [("dka", "paid", None), ("dka", "rejected", "late_submission"),
             ("dialysis", "rejected", "missing_document")],
        )
        conn.execute("INSERT INTO claims (category, status) VALUES ('dka', 'checked')")
    assert risk.past_rejections("dka") == (1, 2, "Late submission (>15 days after discharge)")
    assert risk.past_rejections(None) == (0, 0, None)
