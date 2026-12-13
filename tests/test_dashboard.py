from streamlit.testing.v1 import AppTest

from claimshield import db, seed, workflow
from claimshield.config import ROOT
from claimshield.dashboard import kpis, load_claims, rejections_by_reason
from claimshield.pipeline import prior_approved_total
from claimshield.policy import check_claim
from claimshield.risk import score


def add(status, risk, amount, ready=None, reason=None):
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO claims (status, risk_level, billed_amount, ready, rejection_reason,"
            " approved_by, approved_at) VALUES (?,?,?,?,?,'x','2026-01-01')",
            (status, risk, amount, ready, reason),
        )


def test_kpis_follow_the_money_at_risk_rule():
    add("checked", "Low", 1, ready=1)
    add("checked", "High", 10, ready=0)
    add("submitted", "Medium", 100, ready=0)
    add("paid", "High", 1000, ready=0)
    add("rejected", None, 10000, reason="late_submission")
    add("draft", None, 100000)
    assert kpis(load_claims()) == {
        "claims": 5, "ready_percent": 25, "high_risk": 1, "money_at_risk": 10110,
    }


def test_rejections_are_counted_by_reason():
    for _ in range(2):
        add("rejected", None, 5, reason="late_submission")
    add("appealed", None, 7, reason="no_preapproval")
    counts = rejections_by_reason(load_claims())
    assert list(counts["claims"]) == [2, 1] and list(counts["amount"]) == [10, 7]


def test_seeding_fills_an_empty_database_once():
    assert seed.ensure_seeded()
    assert not seed.ensure_seeded()
    claims = load_claims()
    assert len(claims) == 43
    assert claims["source"].value_counts().to_dict() == {"Synthetic history": 40, "Demo claims": 3}
    with db.connect() as conn:
        ref = conn.execute("SELECT patient_ref FROM claims WHERE status = 'paid'").fetchone()[0]
    assert prior_approved_total(ref, 2026) > 0
    assert workflow.load_claim(10) is None  # a history row has nothing to open


def test_saved_demo_claims_match_the_current_policy():
    """Fails if rules or schemas change: run `python scripts/seed_demo.py --refresh`."""
    seed.ensure_seeded()
    expected = {1: ("checked", "Low", True), 2: ("checked", "High", False), 3: ("rejected", "High", False)}
    for claim_id, (status, risk, ready) in expected.items():
        claim, row = workflow.load_claim(claim_id), workflow.get_row(claim_id)
        assert (row["status"], claim.risk.level, claim.policy.ready) == (status, risk, ready)
        again = check_claim(claim.facts)
        assert again == claim.policy and score(again) == claim.risk


def open_page(name):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    return app.switch_page(f"pages/{name}").run()


def test_dashboard_page_filters():
    app = open_page("4_Dashboard.py")
    assert not app.exception
    assert app.metric[0].value == "43"
    app.multiselect[2].select("Demo claims").run()
    assert not app.exception
    assert app.metric[0].value == "3" and app.metric[1].value == "33%"
    assert app.button(key="open").disabled
    app.multiselect[0].select("paid").run()
    assert "No claims match" in app.info[0].value
