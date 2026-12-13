"""Numbers for the dashboard and the audit page. No Streamlit code here."""

import pandas as pd

from claimshield import db
from claimshield.policy import load_policy

SOURCES = {"staff": "New claims", "demo": "Demo claims", "history": "Synthetic history"}
NOT_CHECKED = "Not scored"


def load_claims() -> pd.DataFrame:
    """All checked claims, newest first, with the synthetic history at the end."""
    policy = load_policy()
    with db.connect() as conn:
        frame = pd.read_sql_query(
            "SELECT id, claim_no, patient_ref, category, billed_amount, status, risk_level, ready,"
            " top_reason, rejection_reason, submission_date, source FROM claims"
            " WHERE status != 'draft' ORDER BY source = 'history', id DESC", conn,
        )
    labels = {key: value["label"] for key, value in policy["procedures"].items()}
    frame["category"] = frame["category"].map(labels).fillna("Unknown")
    reasons = {key: value["label"] for key, value in policy["rejection_reasons"].items()}
    frame["rejection_reason"] = frame["rejection_reason"].map(reasons)
    frame["risk_level"] = frame["risk_level"].fillna(NOT_CHECKED)
    frame["source"] = frame["source"].map(SOURCES)
    frame["billed_amount"] = frame["billed_amount"].astype(float)
    return frame


def at_risk(claims: pd.DataFrame) -> pd.Series:
    """Claims whose money may be lost: rejected, or unpaid with a Medium or High risk."""
    rejected = claims["status"].isin(["rejected", "appealed"])
    risky = claims["risk_level"].isin(["Medium", "High"]) & (claims["status"] != "paid")
    return rejected | risky


def kpis(claims: pd.DataFrame) -> dict[str, float | None]:
    """`ready_percent` covers claims checked in ClaimShield; history rows have no checks."""
    checked = claims["ready"].dropna()
    return {
        "claims": len(claims),
        "ready_percent": None if checked.empty else 100 * checked.astype(float).mean(),
        "high_risk": int(((claims["risk_level"] == "High") & (claims["status"] != "paid")).sum()),
        "money_at_risk": float(claims.loc[at_risk(claims), "billed_amount"].sum()),
    }


def rejections_by_reason(claims: pd.DataFrame) -> pd.DataFrame:
    """Columns reason, claims, amount. Most frequent first."""
    rejected = claims[claims["rejection_reason"].notna()]
    grouped = rejected.groupby("rejection_reason", as_index=False).agg(
        claims=("id", "size"), amount=("billed_amount", "sum")
    )
    return grouped.rename(columns={"rejection_reason": "reason"}).sort_values(
        ["claims", "amount"], ascending=False, ignore_index=True
    )


def load_audit_log(limit: int = 2000) -> pd.DataFrame:
    """Newest events first. Empty text fields are ""."""
    with db.connect() as conn:
        frame = pd.read_sql_query(
            "SELECT a.id, a.ts, a.actor, c.claim_no, a.action, a.provider, a.model, a.latency_ms,"
            " a.fallback_used, a.cached, a.input_sha256, a.output_json FROM audit_log a"
            " LEFT JOIN claims c ON c.id = a.claim_id ORDER BY a.ts DESC, a.id DESC LIMIT ?",
            conn, params=(limit,),
        )
    text = ["claim_no", "provider", "model", "input_sha256", "output_json"]
    frame[text] = frame[text].astype(object).fillna("")
    return frame
